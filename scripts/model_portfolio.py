#!/usr/bin/env python3
"""
model_portfolio.py — the mechanical book of research/results/flip_book_v2_prereg.md.

Phase 1 of that registration: the forward record. It takes every published BUY
flip, holds while the published state stays long, and is judged once at 6 months
or 150 flips per market. Nothing here is discretionary.

Why it is split into orders and fills
-------------------------------------
The collector runs after the close, and the registered fill is the NEXT
session's open — a price that does not exist yet when the decision is made. So
each run does three things in this order:

  1. FILL   any pending order whose effective session has opened, at that open
  2. MARK   the book to the latest close
  3. DECIDE from the latest published state, writing new PENDING orders

An order is therefore written to the ledger before its fill price is knowable.
That ordering is the whole point: a book that decided and filled in one step
could quietly drift into hindsight, and nobody reading the table afterwards
could tell.

Rules (locked in the pre-registration, not here):
  entry     BUY flip -> next session open
  exit      published state no longer long; 5 sessions with no snapshot; delisting
  capacity  60 slots per market, size NAV/60, random-seed tiebreak
  costs     exec_costs (commission + per-market tax + slippage)

  python3 scripts/model_portfolio.py --market US
  python3 scripts/model_portfolio.py --market US --dry-run
"""

from __future__ import annotations

import argparse
import os
import sys
import warnings
from datetime import datetime, timedelta, timezone

warnings.filterwarnings("ignore")

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import numpy as np  # noqa: E402

from lib.turso_db import execute  # noqa: E402
from lib.signal_pro import ENGINE_VERSION  # noqa: E402
from lib.collect_session import next_session_open, sessions_between  # noqa: E402
import exec_costs as EC  # noqa: E402

N_SLOTS = 60                 # the measured p95 of concurrent demand
COVERAGE_GAP = 5             # sessions without a snapshot before forced exit
SEED = 20260925              # tiebreak seed, fixed at Phase 1 start
# Phase 1 of the registration is the FORWARD record on v2-engine flips. Flips
# published before this date came out of the v1 engine (cutover 2026-09-23,
# engine_v1_v2.md) and belong to the Phase 0 population, which cannot pass the
# gate. The book ignores them rather than quietly mixing two bases.
PHASE1_START = "2026-09-25"
START_NAV_USD = EC.CAPITAL_USD
# When a session counts as complete enough to decide on. Since 2026-09-27 the
# collector writes a session in more than one pass — a ticker whose close Yahoo
# has not published yet is left pending and written by the next run, with its
# flip — so the newest session can be partial when the book runs. Deciding on
# it then would advance the cursor past it, and the flips written later that
# day would never be acted on: a standing bias against late-published names.
COMPLETE_SLACK = 2           # rows a session may lack against its recent norm
# Stop waiting for a partial session this close to the next session's open. It was
# 6 h while the book ran twice a day (02:00 and 13:00 UTC); since 2026-10-13 it runs
# every hour, so 2.5 h still leaves two or three runs before the open and waits for
# the late-published names (the US 05:23 UTC collect) far longer than 6 h would.
WAIT_BEFORE_OPEN_H = 2.5
REFERENCE = {"US": "SPY", "KR": "^KS11", "TW": "^TWII"}   # "did the market trade?"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def ensure_tables() -> None:
    execute("""
        CREATE TABLE IF NOT EXISTS mp_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            market TEXT NOT NULL, ticker TEXT NOT NULL, side TEXT NOT NULL,
            decided_date TEXT NOT NULL,      -- session whose close produced it
            effective_date TEXT,             -- session it may fill at the open
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            filled_date TEXT, fill_px REAL, shares REAL, notional_local REAL,
            engine_version TEXT, created_at TEXT NOT NULL,
            UNIQUE(market, ticker, side, decided_date))
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS mp_positions (
            market TEXT NOT NULL, ticker TEXT NOT NULL,
            shares REAL NOT NULL, entry_px REAL NOT NULL, entry_date TEXT NOT NULL,
            notional_local REAL, last_seen_date TEXT,
            engine_version TEXT,
            UNIQUE(market, ticker))
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS mp_cursor (
            market TEXT NOT NULL, last_decided_date TEXT,
            UNIQUE(market))
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS mp_lock (
            market TEXT NOT NULL, holder TEXT NOT NULL, expires_at TEXT NOT NULL,
            UNIQUE(market))
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS mp_nav (
            market TEXT NOT NULL, date TEXT NOT NULL,
            nav_local REAL NOT NULL, cash_local REAL NOT NULL,
            n_positions INTEGER NOT NULL, invested_frac REAL,
            engine_version TEXT, created_at TEXT NOT NULL,
            UNIQUE(market, date))
    """)


# ── one writer per market ────────────────────────────────────────────────────
# Since 2026-10-13 the book runs in the cloud at the end of each collect job and,
# as a backup, hourly on the Mac. Two runs at once would both read the same cash
# (the latest mp_nav row) and fill the same pending orders, so a run first takes
# the market's lock; a run that cannot get it skips — the other one is doing the
# same work. The lock expires on its own, so a crashed run cannot hold it.
LOCK_TTL_MIN = 20


def _holder() -> str:
    import socket
    import uuid
    where = "gha-" + os.environ["GITHUB_RUN_ID"] if os.environ.get("GITHUB_RUN_ID") else socket.gethostname()
    return f"{where}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


def take_lock(market: str, holder: str) -> bool:
    now = _now_utc()
    exp = (now + timedelta(minutes=LOCK_TTL_MIN)).strftime("%Y-%m-%d %H:%M:%S")
    execute("INSERT INTO mp_lock (market, holder, expires_at) VALUES (?,?,?) "
            "ON CONFLICT(market) DO UPDATE SET holder=excluded.holder, expires_at=excluded.expires_at "
            "WHERE mp_lock.expires_at < ?", [market, holder, exp, now.strftime("%Y-%m-%d %H:%M:%S")])
    r = execute("SELECT holder FROM mp_lock WHERE market=?", [market])
    return bool(r.rows) and r.rows[0][0] == holder


def release_lock(market: str, holder: str) -> None:
    execute("DELETE FROM mp_lock WHERE market=? AND holder=?", [market, holder])


# ── state ────────────────────────────────────────────────────────────────────

def book(market: str) -> tuple[dict, float]:
    r = execute("SELECT ticker, shares, entry_px, entry_date, notional_local, last_seen_date "
                "FROM mp_positions WHERE market=?", [market])
    pos = {row[0]: dict(zip(["ticker", "shares", "entry_px", "entry_date",
                             "notional_local", "last_seen_date"], row)) for row in r.rows}
    r = execute("SELECT cash_local FROM mp_nav WHERE market=? ORDER BY date DESC LIMIT 1", [market])
    cash = float(r.rows[0][0]) if r.rows else START_NAV_USD / EC.FX_TO_USD[market]
    return pos, cash


def sessions(market: str, limit: int = 40) -> list[str]:
    """Recent sessions, newest first, as the collector saw them."""
    r = execute("SELECT DISTINCT date FROM daily_snapshots WHERE market=? "
                "ORDER BY date DESC LIMIT ?", [market, limit])
    return [row[0] for row in r.rows]


def states(market: str, date: str) -> dict:
    r = execute("SELECT ticker, signal FROM daily_snapshots WHERE market=? AND date=?",
                [market, date])
    return {row[0]: row[1] for row in r.rows}


def is_long(signal: str | None) -> bool:
    s = (signal or "").lower()
    if "in position" in s:
        return True
    if "no position" in s:
        return False
    return s.startswith("buy")


def buy_flips(market: str, date: str) -> list[str]:
    r = execute("SELECT ticker FROM inflection_events WHERE market=? AND date=? "
                "AND to_signal LIKE 'BUY%'", [market, date])
    return [row[0] for row in r.rows]


# ── prices ───────────────────────────────────────────────────────────────────

def open_and_close(ticker: str, date: str) -> tuple[float, float]:
    """(open, close) for `date`, or (nan, nan). Refuses a locked or corrupt bar."""
    import yfinance as yf
    import pandas as pd
    try:
        d = pd.Timestamp(date)
        df = yf.Ticker(ticker).history(start=(d - pd.Timedelta(days=7)).strftime("%Y-%m-%d"),
                                       end=(d + pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                                       auto_adjust=True)
        if df is None or not len(df):
            return np.nan, np.nan
        df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
        if d not in df.index:
            return np.nan, np.nan
        row = df.loc[d]
        o, h, l, c = float(row["Open"]), float(row["High"]), float(row["Low"]), float(row["Close"])
        if not np.isfinite(o) or o <= 0 or h == l:      # locked / no-trade bar
            return np.nan, c if np.isfinite(c) else np.nan
        return o, c
    except Exception:
        return np.nan, np.nan


# ── the daily loop ───────────────────────────────────────────────────────────

def fill_pending(market: str, latest: str, pos: dict, cash: float, dry: bool) -> tuple[dict, float, list]:
    r = execute("SELECT id, ticker, side, effective_date, reason FROM mp_orders "
                "WHERE market=? AND status='pending' ORDER BY id", [market])
    log = []
    for oid, ticker, side, eff, reason in r.rows:
        if eff is None or eff > latest:
            continue                       # its session has not opened yet
        px, _ = open_and_close(ticker, eff)
        if not np.isfinite(px):
            if not dry:
                execute("UPDATE mp_orders SET status='expired', filled_date=? WHERE id=?",
                        [latest, oid])
            log.append(f"expired {side} {ticker} ({eff}: no fillable open)")
            continue
        c = EC.per_side_commission(market)
        if side == "BUY":
            nav = cash + sum(p["shares"] * p.get("mark", p["entry_px"]) for p in pos.values())
            slot = nav / N_SLOTS
            slip = EC.HALF_SPREAD[market]          # conservative default
            fill = EC.entry_fill(px, slip)
            shares = slot / (fill * (1 + c))
            if slot > cash:
                if not dry:
                    execute("UPDATE mp_orders SET status='expired', filled_date=? WHERE id=?",
                            [latest, oid])
                log.append(f"expired BUY {ticker} (cash short)")
                continue
            cash -= shares * fill * (1 + c)
            pos[ticker] = dict(ticker=ticker, shares=shares, entry_px=fill,
                               entry_date=eff, notional_local=slot, last_seen_date=eff)
            if not dry:
                execute("""INSERT OR REPLACE INTO mp_positions
                           (market,ticker,shares,entry_px,entry_date,notional_local,
                            last_seen_date,engine_version) VALUES (?,?,?,?,?,?,?,?)""",
                        [market, ticker, shares, fill, eff, slot, eff, ENGINE_VERSION])
        else:
            p = pos.pop(ticker, None)
            if p is None:
                if not dry:
                    execute("UPDATE mp_orders SET status='expired' WHERE id=?", [oid])
                continue
            slip = EC.HALF_SPREAD[market]
            fill = EC.exit_fill(px, slip)
            cash += p["shares"] * fill * (1 - c)
            shares = p["shares"]
            if not dry:
                execute("DELETE FROM mp_positions WHERE market=? AND ticker=?", [market, ticker])
        if not dry:
            execute("""UPDATE mp_orders SET status='filled', filled_date=?, fill_px=?,
                       shares=? WHERE id=?""", [eff, fill, shares, oid])
        log.append(f"filled {side} {ticker} @ {fill:.2f} ({eff}, {reason})")
    return pos, cash, log


def _cursor(market: str) -> str | None:
    r = execute("SELECT last_decided_date FROM mp_cursor WHERE market=?", [market])
    return r.rows[0][0] if r.rows else None


def ready(market: str, day: str) -> tuple[bool, str]:
    """May the flips of `day` be decided now?

    Yes when the session is complete — no more than COMPLETE_SLACK rows short of
    the median of the ten stored sessions before it. Otherwise wait for the
    collector's next pass, but only until WAIT_BEFORE_OPEN_H before the next
    session opens: the order must be written before its fill price exists, so
    past that point the book decides on what is there. A session that already
    has a successor is past its next open and is always decided (the catch-up
    path).
    """
    r = execute("SELECT date, COUNT(*) FROM daily_snapshots WHERE market=? AND date<=? "
                "GROUP BY date ORDER BY date DESC LIMIT 11", [market, day])
    counts = {d: n for d, n in r.rows}
    n = counts.pop(day, 0)
    if not counts:
        return True, "no history to compare"
    norm = float(np.median(list(counts.values())))
    if n >= norm - COMPLETE_SLACK:
        return True, f"{n}/{norm:.0f} rows"
    hours = (next_session_open(market, day).to_pydatetime() - _now_utc()).total_seconds() / 3600
    if hours <= WAIT_BEFORE_OPEN_H:
        return True, (f"only {n}/{norm:.0f} rows, but the next open is "
                      f"{hours:.1f}h away — deciding on what is published")
    return False, f"{n}/{norm:.0f} rows; next open in {hours:.1f}h, waiting for the rest"


def hours_past_open(market: str, day: str) -> float | None:
    """How long ago the session after `day` opened, or None if it has not opened.
    An order for `day` decided now fills at that open: a positive value means the
    order is being written after its fill price exists — the one thing this book
    is built to prevent. It happened to 16 of the first 25 fills (2026-09-29 ..
    10-08) while the book ran at fixed times that the delayed collectors missed."""
    h = (_now_utc() - next_session_open(market, day).to_pydatetime()).total_seconds() / 3600
    return h if h > 0 else None


def first_unopened_session(market: str, after: str) -> str | None:
    """The first calendar session after `after` whose open is still in the future."""
    from datetime import date as _date, timedelta as _td
    start = (_date.fromisoformat(after) + _td(days=1)).isoformat()
    end = (_date.fromisoformat(after) + _td(days=21)).isoformat()
    prev = after
    for c in sessions_between(market, start, end):
        if next_session_open(market, prev).to_pydatetime() > _now_utc():
            return c
        prev = c
    return None


def _flag_late(market: str, late: list[tuple[str, float]], on_time: bool) -> None:
    """Page a decision written after its fill session opened; clear the page once a
    session is decided in time again. Monitoring only: the order itself is kept
    exactly as the registered rule writes it."""
    try:
        from lib.alerts import ensure_tables as ea, raise_alert, resolve_alert
        ea()
        if late:
            worst = max(h for _, h in late)
            raise_alert("flip_book", "LATE_DECISION",
                        f"{market}: {', '.join(d for d, _ in late)} reached the book {worst:.1f}h after "
                        f"the next open — its BUY flips are recorded as missed and its SELLs fill at "
                        f"the next open still ahead (rule (b), 2026-11-04)", market=market)
        elif on_time:
            resolve_alert("flip_book", "LATE_DECISION", market=market)
    except Exception as e:  # noqa: BLE001
        print(f"  late-decision alert failed: {e}")


def undecided_sessions(market: str, sess: list[str]) -> list[str]:
    """Every session after the last one we decided on, oldest first.

    Not just the newest: if this does not run for a day — a sleeping Mac, a
    weekend, a failed job — the flips published in between must still be acted
    on rather than silently skipped. Skipping them quietly is the failure mode
    this whole program keeps rediscovering.
    """
    last = _cursor(market)
    todo = [d for d in sess if last is None or d > last]
    return sorted(todo)[-10:]          # a bounded catch-up, oldest first


def decide(market: str, latest: str, sess: list[str], pos: dict, dry: bool) -> list:
    """Write pending orders from the published state. No prices involved."""
    st = states(market, latest)
    log, late, on_time = [], [], False

    for ticker, p in list(pos.items()):
        sig = st.get(ticker)
        reason = None
        if sig is not None and not is_long(sig):
            reason = "state not long"
        elif sig is None:
            # how many consecutive recent sessions lacked a snapshot?
            gap = 0
            for d in sess:                      # newest first
                if ticker in states(market, d):
                    break
                gap += 1
            if gap >= COVERAGE_GAP:
                reason = f"coverage gap {gap} sessions"
        if reason and not _has_pending(market, ticker, "SELL"):
            h = hours_past_open(market, latest)
            # Rule (b), 2026-11-04: a session that reached the book after the next open
            # cannot be exited at that open — its price was already known. The SELL
            # fills at the next open still ahead instead.
            eff = first_unopened_session(market, latest) if h is not None else None
            if not dry:
                _order(market, ticker, "SELL", latest, reason, effective=eff)
            log.append(f"SELL {ticker} ({reason})" + (f" — session late, fills {eff}" if eff else ""))
            if h is None:
                on_time = True
            elif (latest, h) not in late:
                late.append((latest, h))

    for day in undecided_sessions(market, sess):
        if day < PHASE1_START:
            if not dry:
                execute("INSERT INTO mp_cursor (market,last_decided_date) VALUES (?,?) "
                        "ON CONFLICT(market) DO UPDATE SET last_decided_date=excluded.last_decided_date",
                        [market, day])
            continue
        ok, why = ready(market, day)
        if not ok:
            log.append(f"{day}: not decided yet — {why}")
            break                       # the cursor stays; later sessions wait behind it
        free = N_SLOTS - len(pos) - _pending_count(market, "BUY")
        cands = [t for t in buy_flips(market, day)
                 if t not in pos and not _has_pending(market, t, "BUY")]
        if len(cands) > max(free, 0):
            rng = np.random.default_rng(SEED + int(day.replace("-", "")))
            cands = list(rng.permutation(cands))[:max(free, 0)]   # exogenous tiebreak
            log.append(f"{day}: capacity {N_SLOTS} binds, {len(cands)} flips taken at random")
        h = hours_past_open(market, day)
        if h is not None and cands:
            # Rule (b), 2026-11-04: the session reached the book after the open its BUYs
            # would fill at, so they could not have been placed in time. They are written
            # as 'missed' (never filled, no slot taken) and counted in the Phase 1 report.
            for t in cands:
                if not dry:
                    _order(market, t, "BUY", day, "BUY flip — session stored after the next open",
                           status="missed")
                log.append(f"MISSED BUY {t} (flip {day}, session {h:.1f}h late)")
            if (day, h) not in late:
                late.append((day, h))
        else:
            for t in cands[:max(free, 0)]:
                if not dry:
                    _order(market, t, "BUY", day, "BUY flip")
                log.append(f"BUY {t} (flip {day})")
            if h is None:
                on_time = True
        if not dry:
            execute("INSERT INTO mp_cursor (market,last_decided_date) VALUES (?,?) "
                    "ON CONFLICT(market) DO UPDATE SET last_decided_date=excluded.last_decided_date",
                    [market, day])
    if not dry:
        _flag_late(market, late, on_time)
    return log


def _held_on(market: str, ticker: str, day: str) -> bool:
    """Was `ticker` held by the book at the close of `day`? From the filled orders:
    the last filled BUY on or before `day` with no filled SELL after it up to `day`."""
    r = execute("SELECT side, filled_date FROM mp_orders WHERE market=? AND ticker=? "
                "AND status='filled' AND filled_date<=? ORDER BY filled_date, id",
                [market, ticker, day])
    held = False
    for side, _ in r.rows:
        held = side == "BUY"
    return held


def late_flips(market: str, cursor: str | None) -> list[tuple[str, str, str, float]]:
    """BUY flips the book never saw: dated a session it has already decided, and
    written to inflection_events after that session's next open.

    How they arise. fill_gaps stores a late session without flips (it writes no
    inflection_events), the book decides it with nothing to buy and moves its cursor
    on, and the next collector run re-derives the last `lookback` sessions and writes
    the session's flips back-dated. decide() only reads flips of sessions after the
    cursor, so these were neither ordered nor recorded: from 2026-11-02 most KR and
    many TW sessions went this way, and the Phase 1 record could not count them.

    Under rule (b) such a flip is a missed BUY: it could not have been acted on at the
    open it would fill at. A flip written BEFORE that open but not ordered is not one
    of these (capacity tiebreak, a name already held or pending) and is left alone.
    Returns (date, ticker, collected_at, hours after the next open), oldest first."""
    if not cursor:
        return []
    r = execute("SELECT i.date, i.ticker, MIN(i.collected_at) FROM inflection_events i "
                "WHERE i.market=? AND i.to_signal LIKE 'BUY%' AND i.date>=? AND i.date<=? "
                "AND i.collected_at IS NOT NULL "
                "AND NOT EXISTS (SELECT 1 FROM mp_orders o WHERE o.market=i.market "
                "  AND o.ticker=i.ticker AND o.side='BUY' AND o.decided_date=i.date) "
                "GROUP BY i.date, i.ticker ORDER BY i.date, i.ticker",
                [market, PHASE1_START, cursor])
    out = []
    for day, ticker, seen in r.rows:
        try:
            seen_at = datetime.strptime(seen[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        h = (seen_at - next_session_open(market, day).to_pydatetime()).total_seconds() / 3600
        if h <= 0 or _held_on(market, ticker, day):
            continue
        out.append((day, ticker, seen, h))
    return out


def published_flip(market: str, ticker: str, day: str) -> bool:
    """Did the STORED state of `ticker` turn long on `day`? Long on `day`, not long on
    its previous stored session.

    A back-dated flip is one of two things. Either the session was stored late (by
    fill_gaps, or a second collector pass) and its stored state does say BUY: the
    signal was real and the book could not act on it in time — a missed BUY. Or the
    collector, re-deriving the last `lookback` sessions with newer data, now reads a
    past day differently from what was published on it: a repaint. The stored state
    of that day is not long, nobody could ever have traded it, and counting it as
    missed would put signals into the record that were never published. The audit of
    2026-12-06 found 48 such candidates in US, a market with no late sessions that
    month, which is what prompted this check."""
    r = execute("SELECT signal FROM daily_snapshots WHERE market=? AND ticker=? AND date=?",
                [market, ticker, day])
    if not r.rows or not is_long(r.rows[0][0]):
        return False
    r = execute("SELECT signal FROM daily_snapshots WHERE market=? AND ticker=? AND date<? "
                "ORDER BY date DESC LIMIT 1", [market, ticker, day])
    return not (r.rows and is_long(r.rows[0][0]))


def record_late_flips(market: str, dry: bool) -> list:
    """Write every late flip (see late_flips) as a 'missed' BUY order — never armed,
    never filled, no slot taken — so the Phase 1 report counts it. Idempotent: the
    order's UNIQUE key is (market, ticker, side, decided_date)."""
    log = []
    for day, ticker, seen, h in late_flips(market, _cursor(market)):
        if not published_flip(market, ticker, day):
            continue                    # a repaint: never the published state; not a signal
        if not dry:
            _order(market, ticker, "BUY", day,
                   f"BUY flip — written {seen} UTC, after the session was decided", status="missed")
        log.append(f"MISSED BUY {ticker} (flip {day}, written {h:.1f}h after the next open)")
    return log


def _order(market: str, ticker: str, side: str, decided: str, reason: str,
           status: str = "pending", effective: str | None = None) -> None:
    execute("""INSERT OR IGNORE INTO mp_orders
               (market,ticker,side,decided_date,effective_date,reason,status,
                engine_version,created_at)
               VALUES (?,?,?,?,?,?,?, ?, ?)""",
            [market, ticker, side, decided, effective, reason, status, ENGINE_VERSION, _now()])


def _has_pending(market: str, ticker: str, side: str) -> bool:
    r = execute("SELECT 1 FROM mp_orders WHERE market=? AND ticker=? AND side=? "
                "AND status='pending' LIMIT 1", [market, ticker, side])
    return bool(r.rows)


def _pending_count(market: str, side: str) -> int:
    r = execute("SELECT COUNT(*) FROM mp_orders WHERE market=? AND side=? AND status='pending'",
                [market, side])
    return int(r.rows[0][0]) if r.rows else 0


def market_traded(market: str, day: str) -> bool | None:
    """Did the exchange trade on `day`? From the reference index's daily bar.
    None when it cannot be told (network), so the caller waits a run instead of
    guessing."""
    import yfinance as yf
    import pandas as pd
    try:
        d = pd.Timestamp(day)
        df = yf.Ticker(REFERENCE[market]).history(
            start=day, end=(d + pd.Timedelta(days=1)).strftime("%Y-%m-%d"), auto_adjust=True)
        if df is None:
            return None
        idx = pd.to_datetime(df.index).tz_localize(None).normalize()
        return bool((idx == d).any())
    except Exception:
        return None


def next_session(market: str, decided: str, latest: str, stored: set) -> str | None:
    """The session after `decided` that the order fills in: the exchange
    calendar's next session — also when the store is missing it (a collection
    outage must not push the fill a day later) — skipping a calendar session the
    market did not actually trade (holidays the calendar lacks). None = cannot
    tell yet."""
    from datetime import date as _date, timedelta as _td
    first = (_date.fromisoformat(decided) + _td(days=1)).isoformat()
    for c in sessions_between(market, first, latest):
        if c in stored:
            return c
        traded = market_traded(market, c)
        if traded is None:
            return None
        if traded:
            return c
    return None


def arm_orders(market: str, latest: str, dry: bool) -> int:
    """Give every pending order an effective date: the session after it was decided.

    Done as its own step so the effective date is written once, from the
    calendar, and never inferred at fill time. It used to be the next STORED
    session, so a day missing from the store moved the fill a session later.
    """
    r = execute("SELECT id, decided_date FROM mp_orders WHERE market=? AND status='pending' "
                "AND effective_date IS NULL", [market])
    if not r.rows:
        return 0
    stored = {row[0] for row in execute(
        "SELECT DISTINCT date FROM daily_snapshots WHERE market=? AND date>?",
        [market, min(d for _, d in r.rows)]).rows}
    n = 0
    for oid, decided in r.rows:
        if decided >= latest:
            continue                      # the next session has not happened yet
        nxt = next_session(market, decided, latest, stored)
        if nxt and not dry:
            execute("UPDATE mp_orders SET effective_date=? WHERE id=?", [nxt, oid])
            n += 1
    return n


def mark(market: str, latest: str, pos: dict, cash: float, dry: bool) -> float:
    mtm = 0.0
    for ticker, p in pos.items():
        _, c = open_and_close(ticker, latest)
        px = c if np.isfinite(c) else p["entry_px"]
        p["mark"] = px
        mtm += p["shares"] * px
    nav = cash + mtm
    if not dry:
        execute("""INSERT OR REPLACE INTO mp_nav
                   (market,date,nav_local,cash_local,n_positions,invested_frac,
                    engine_version,created_at) VALUES (?,?,?,?,?,?,?,?)""",
                [market, latest, nav, cash, len(pos),
                 (mtm / nav if nav else 0.0), ENGINE_VERSION, _now()])
    return nav


def run(market: str, dry: bool = False) -> int:
    ensure_tables()
    if dry:
        return _run(market, dry)
    holder = _holder()
    if not take_lock(market, holder):
        print(f"[{market}] another run holds the book — skipping (it is doing the same work)")
        return 0
    try:
        return _run(market, dry)
    finally:
        release_lock(market, holder)


def _run(market: str, dry: bool) -> int:
    sess = sessions(market)
    if not sess:
        print(f"[{market}] no sessions in daily_snapshots — nothing to do")
        return 1
    latest = sess[0]
    pos, cash = book(market)
    print(f"[{market}] latest session {latest}, {len(pos)} positions, cash {cash:,.0f}")

    armed = arm_orders(market, latest, dry)
    pos, cash, fills = fill_pending(market, latest, pos, cash, dry)
    nav = mark(market, latest, pos, cash, dry)
    decisions = decide(market, latest, sess, pos, dry)
    decisions += record_late_flips(market, dry)

    for line in fills + decisions:
        print(f"  {line}")
    print(f"[{market}] armed {armed}, filled {len(fills)}, decided {len(decisions)}, "
          f"NAV {nav:,.0f} ({len(pos)} positions)")

    if not dry:
        try:
            from lib.alerts import ensure_tables as ea, heartbeat
            ea(); heartbeat("flip_book", market, rows=len(pos),
                            note=f"NAV {nav:,.0f}, {len(fills)} fills")
        except Exception as e:
            print(f"  heartbeat failed: {e}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", required=True, choices=["US", "KR", "TW"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--audit-missed", action="store_true",
                    help="read only: list the BUY flips written after their session was decided "
                         "and not yet in mp_orders, by session, then exit")
    args = ap.parse_args()
    if args.audit_missed:
        return audit_missed(args.market)
    from lib.flip_switch import flips_enabled
    if not flips_enabled():
        # TY 2026-12-09: flips stopped, so the Phase 1 book is frozen as it stands.
        print(f"[{args.market}] flips are off (lib/flip_switch.py): Phase 1 book not run")
        return 0
    return run(args.market, dry=args.dry_run)


def audit_missed(market: str) -> int:
    """Read-only count of what record_late_flips would write. No table is created."""
    from collections import Counter
    rows = late_flips(market, _cursor(market))
    real = [r for r in rows if published_flip(market, r[1], r[0])]
    paint = [r for r in rows if r not in real]
    print(f"[{market}] {len(rows)} BUY flips written after their session was decided, "
          f"not in mp_orders (since {PHASE1_START}):")
    for label, group in (("published state turned long — recorded as MISSED", real),
                         ("repaint — the stored state that day was not a BUY; ignored", paint)):
        print(f"  {len(group)} {label}")
        by_day = Counter(d for d, *_ in group)
        for d in sorted(by_day):
            names = [t for dd, t, *_ in group if dd == d]
            print(f"    {d}: {by_day[d]:3d}  {' '.join(names)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

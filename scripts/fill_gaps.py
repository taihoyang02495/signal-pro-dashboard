#!/usr/bin/env python3
"""
fill_gaps.py — point-in-time, insert-only gap fill for daily_snapshots in Turso.

Recomputes the rows the daily collector would have written on sessions it missed
or lost, and INSERTs only (date, ticker) pairs that are not stored. Nothing
stored is ever replaced: every statement is INSERT OR IGNORE, and the tool
refuses to send anything else.

It follows the daily collector's own rules (lib/collect_session.py), so the two
cannot disagree about what a session's row is:
  * session S is computed on the window [S - years, S + 1) — the window the
    collector used when it ran on the session day — so every input is data up
    to S's close;
  * a row is written for S only if the ticker's last complete bar IS S;
  * S is struck under the engine production ran that day (v1 before the
    market's cutover, v2 after) and tagged with it. Sessions that need the
    other engine run in a child process with SIGNAL_PRO_ENGINE_VERSION set; a
    process refuses any session whose engine is not its own.

Written: daily_snapshots and strategy_results, and one gap_fills row per
inserted snapshot — the exact list of what was filled, so research can exclude
it and any fill can be undone. Not written: inflection events (nobody observed
them at the time, and the model portfolio buys on them), trades, heartbeats,
collection_runs (the dashboard reads the last one as "the last collection").

Only gaps INSIDE a market's series are filled: nothing before its first stored
session (that would be a backfill, not a gap). A session Yahoo has no traded
bar for — an exchange holiday the calendar does not know, a phantom zero-volume
bar — gets no rows: a ticker needs a bar with volume on the session, and a
session where most tickers have none is skipped whole.

Which tickers a session should have:
  * a past gap (--since, --sessions): the names production held on BOTH sides
    of it — its nearest stored session before and after (rows this tool filled
    do not count). A name on only one side joined or left the top-N around
    then; whether it belonged on the gap is unknown, so it is not added (the
    union would mark every complete session at a weekly universe refresh as
    thin). Not today's top-N: until 2026-09-21 the US top-250 was built from a
    truncated market-cap list (#52); filling an old gap with today's names
    would leave 82 of the names on both sides of it still missing.
  * the heal (--recent): the collector's universe today (top N of the market-
    cap cache when fresh, else the fullest of the last 10 stored sessions).
A session is filled only when it is thin — fewer than --min-coverage of its
universe stored — so a ticker that joined the top-N since is not sprinkled over
complete sessions. market_cap on a filled row comes from the nearest stored
session, not today's cache.

Ported from Signal Pro Batch's fill_gaps.py (634/634 on --verify there).

Usage:
  python3 scripts/fill_gaps.py --market US --since 2026-06-29 --dry-run
  python3 scripts/fill_gaps.py --market US --since 2026-06-29
  python3 scripts/fill_gaps.py --market US --recent 3        # heal, after each collection
  python3 scripts/fill_gaps.py --market US --verify 2026-09-14,2026-09-15   # no writes
"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lib.collect_session import (  # noqa: E402
    closed_session, collect_window, is_for_session, last_bar, previous_sessions,
    required_engine, sessions_between, trim_to_session,
)
from lib.turso_db import (  # noqa: E402
    acquire_collection_lock, build_snapshot_multi, build_strategy_stmts, execute,
    execute_batch, load_cached_market_caps, release_collection_lock,
)

log = logging.getLogger("fill_gaps")

TOP_N = {"US": 250, "KR": 150, "TW": 100}      # the collector's --n per market

GAP_FILLS_DDL = """CREATE TABLE IF NOT EXISTS gap_fills (
    market TEXT NOT NULL, date TEXT NOT NULL, ticker TEXT NOT NULL,
    filled_at TEXT NOT NULL, engine_version TEXT, tool TEXT,
    PRIMARY KEY (market, date, ticker))"""


# ── pure planning ────────────────────────────────────────────────────────────
def plan(sessions, have, universe, min_coverage, produced=None):
    """[(session, [missing tickers])] for the sessions where production wrote
    fewer than min_coverage x |universe| rows — a gap is a session production
    failed to write, not one it wrote with a different universe. `have` maps
    session -> set of stored tickers; `produced` session -> how many of them
    production wrote (default: all); `universe` is a list for every session, or
    a function session -> list."""
    universe_of = universe if callable(universe) else (lambda s: universe)
    out = []
    for s in sessions:
        u = universe_of(s)
        got = have.get(s, set())
        n = produced[s] if produced is not None else len(got)
        if n < min_coverage * len(u):
            missing = [t for t in u if t not in got]
            if missing:
                out.append((s, missing))
    return out


def by_engine(sessions, market):
    """{engine: [sessions]} — the engine each session must be struck under."""
    g = defaultdict(list)
    for s in sessions:
        g[required_engine(s, market)].append(s)
    return dict(g)


def insert_only(stmts):
    """The collector's INSERT OR REPLACE statements, as INSERT OR IGNORE.
    Refuses anything else, so a future builder change cannot slip a REPLACE,
    UPDATE or DELETE into a fill."""
    head = "INSERT OR REPLACE INTO "
    out = []
    for sql, args in stmts:
        body = sql.lstrip()
        if not body.startswith(head):
            raise ValueError(f"fill_gaps writes inserts only, got: {body[:60]!r}")
        out.append(("INSERT OR IGNORE INTO " + body[len(head):], args))
    return out


# ── database reads ───────────────────────────────────────────────────────────
def current_universe(market, n=None, look=10):
    """The collector's universe today: the top `n` of the market-cap cache when
    it is fresh (what collect_signals.py uses). Otherwise the tickers of the
    fullest of the last `look` stored sessions (the newest one may be partial —
    pending tickers — and must not shrink the universe)."""
    if n:
        caps, _ = load_cached_market_caps(market, max_age_days=7)
        if caps:
            return sorted(t for t, _ in sorted(caps.items(), key=lambda x: x[1], reverse=True)[:n])
    r = execute("SELECT date, COUNT(*) FROM daily_snapshots WHERE market=? "
                "GROUP BY date ORDER BY date DESC LIMIT ?", [market, look])
    if not r.rows:
        return []
    best = max(r.rows, key=lambda row: (row[1], row[0]))[0]   # most rows, then newest
    r = execute("SELECT ticker FROM daily_snapshots WHERE market=? AND date=? ORDER BY ticker",
                [market, best])
    return [row[0] for row in r.rows]


def _has_gap_fills():
    return bool(execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gap_fills'").rows)


def production_sessions(market):
    """{date: set(tickers)} of every row production stored — rows this tool
    filled (gap_fills) excluded. One query, so neighbours are found in memory."""
    rows = execute("SELECT date, ticker FROM daily_snapshots WHERE market=?", [market]).rows
    filled = set()
    if _has_gap_fills():
        filled = {(d, t) for d, t in execute(
            "SELECT date, ticker FROM gap_fills WHERE market=?", [market]).rows}
    out = defaultdict(set)
    for d, t in rows:
        if (d, t) not in filled:
            out[d].add(t)
    return out


def neighbour_universe(prod, session):
    """The tickers production stored on both its nearest session before and
    after `session` (one side only at the ends of the series). `prod` is
    production_sessions()."""
    before = [d for d in prod if d < session]
    after = [d for d in prod if d > session]
    sides = ([prod[max(before)]] if before else []) + ([prod[min(after)]] if after else [])
    return sorted(set.intersection(*sides)) if sides else []


def stored_tickers(market, sessions):
    have = defaultdict(set)
    if not sessions:
        return have
    ph = ",".join("?" * len(sessions))
    r = execute(f"SELECT date, ticker FROM daily_snapshots WHERE market=? AND date IN ({ph})",
                [market] + list(sessions))
    for d, t in r.rows:
        have[d].add(t)
    return have


def neighbour_fields(market, session):
    """{ticker: (company_name, market_cap)} from the stored sessions either side
    of `session` (earlier one preferred)."""
    out = {}
    for q in ("SELECT MIN(date) FROM daily_snapshots WHERE market=? AND date>?",
              "SELECT MAX(date) FROM daily_snapshots WHERE market=? AND date<?"):
        d = execute(q, [market, session]).rows[0][0]
        if d:
            for t, name, cap in execute(
                    "SELECT ticker, company_name, market_cap FROM daily_snapshots "
                    "WHERE market=? AND date=?", [market, d]).rows:
                out[t] = (name, cap)          # the earlier session, read last, wins
    return out


# ── computation: the collector's own per-ticker function ────────────────────
def _collector():
    scripts = os.path.join(ROOT, "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import collect_signals            # importable by name, so worker processes can unpickle
    return collect_signals


def compute(jobs, years, lookback, workers, collector=None):
    """jobs: [(session, ticker, market_cap)]. Yields (session, ticker, status, payload),
    status 'ok' (payload = the collector's 6-tuple), 'no_bar' (the ticker has no
    complete bar on the session; payload = its last bar) or 'failed' (payload = reason)."""
    import pandas as pd
    C = collector or _collector()
    if not jobs:
        return
    sessions = sorted({s for s, _, _ in jobs})
    tickers = sorted({t for _, t, _ in jobs})
    frames = C._bulk_download_ohlcv(tickers, collect_window(sessions[0], years)[0],
                                    collect_window(sessions[-1], years)[1], logger=log)
    work = []
    for s, t, mcap in jobs:
        ws, we = collect_window(s, years)
        df = frames.get(t)
        if df is not None:
            idx = df.index.tz_localize(None) if getattr(df.index, "tz", None) is not None else df.index
            df = trim_to_session(df[idx >= pd.Timestamp(ws)], s)
            if last_bar(df) != s or not df["Volume"].iloc[-1] > 0:
                yield s, t, "no_bar", last_bar(df)
                continue
        work.append((s, t, mcap, ws, we, df))

    pool = getattr(C, "ProcessPoolExecutor", ProcessPoolExecutor)
    with pool(max_workers=workers) as ex:
        futs = {ex.submit(C._process_one_ticker, t, ws, we, 100_000, lookback,
                          market_cap=mcap, df=df): (s, t)
                for s, t, mcap, ws, we, df in work}
        for f in as_completed(futs):
            s, t = futs[f]
            try:
                res = f.result()
            except Exception as e:                  # noqa: BLE001
                yield s, t, "failed", f"{type(e).__name__}: {e}"[:120]
                continue
            if res[1] is None:
                yield s, t, "failed", str(res[2])[:120]
            elif not is_for_session(res[1], s):
                yield s, t, "no_bar", res[1].get("date")
            else:
                yield s, t, "ok", res


def _engine():
    from lib.signal_pro import ENGINE_VERSION
    return ENGINE_VERSION


# ── fill ─────────────────────────────────────────────────────────────────────
def fill(market, sessions, universe=None, *, years=3, lookback=10, workers=4, dry_run=False,
         min_coverage=0.9, collector=None):
    """Insert the missing rows of every thin session in `sessions`. `universe`
    is a list for every session, or None: each session's production neighbours
    (neighbour_universe). Returns {session: rows inserted}."""
    engine = _engine()
    have = stored_tickers(market, sessions)
    prod = production_sessions(market)
    if universe is None:
        per = {s: neighbour_universe(prod, s) for s in sessions}
        universe = per.get
    produced = {s: len(prod.get(s, ())) for s in sessions}
    todo = plan(sessions, have, universe, min_coverage, produced)
    log.info(f"[{market}] {len(sessions)} sessions checked; {len(todo)} hold fewer than "
             f"{min_coverage:.0%} of their universe")
    for s, missing in todo:
        log.info(f"[{market}]   {s}: {len(have.get(s, ()))} stored, {len(missing)} missing "
                 f"(engine {required_engine(s, market)})")
    if dry_run or not todo:
        return {}
    wrong = [s for s, _ in todo if required_engine(s, market) != engine]
    if wrong:
        raise SystemExit(f"[{market}] refusing: {wrong} must be struck under another "
                         f"engine than this process's {engine}")

    t0 = time.time()
    now_iso = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
    cached, _ = load_cached_market_caps(market, max_age_days=3650)
    jobs, fields = [], {}
    for s, missing in todo:
        near = neighbour_fields(market, s)
        for t in missing:
            name, cap = near.get(t, (None, None))
            fields[(s, t)] = name
            jobs.append((s, t, cap if cap is not None else (cached or {}).get(t)))

    results = defaultdict(list)
    counts, reasons = defaultdict(Counter), Counter()
    for s, t, status, res in compute(jobs, years, lookback, workers, collector):
        counts[s][status] += 1
        if status == "failed":
            reasons[res] += 1
        if status == "ok":
            results[s].append(res)

    snaps, strats = [], []
    for s, missing in todo:
        c = counts[s]
        if len(missing) >= 10 and c["no_bar"] > len(missing) / 2:
            log.info(f"[{market}]   {s}: {c['no_bar']} of {len(missing)} tickers have no traded "
                     f"bar — the exchange looks closed that day; skipping the session")
            results.pop(s, None)
            continue
        for _, snap, _infl, strategy_rows, bh_row, _trades in results.get(s, []):
            t = snap["ticker"]
            snap.update(market=market, company_name=fields.get((s, t)),
                        collected_at=now_iso, engine_version=engine)
            snaps.append(snap)
            if strategy_rows:
                strats.append((s, t, strategy_rows, bh_row))

    stmts = build_snapshot_multi(snaps) if snaps else []
    for s, t, rows, bh in strats:
        stmts.extend(build_strategy_stmts(s, t, rows, bh, engine_version=engine))
    before = stored_tickers(market, [s for s, _ in todo])
    if stmts:
        execute_batch(insert_only(stmts))
    after = stored_tickers(market, [s for s, _ in todo])
    audit = [(s, t) for s, _ in todo for t in sorted(after.get(s, set()) - before.get(s, set()))]
    if audit:
        execute(GAP_FILLS_DDL)
        execute_batch([("INSERT OR IGNORE INTO gap_fills (market, date, ticker, filled_at, "
                        "engine_version, tool) VALUES (?,?,?,?,?,?)",
                        [market, s, t, now_iso, engine, "scripts/fill_gaps.py"]) for s, t in audit])
        # Point-in-time flip record: a filled session is published now, usually
        # after its next open, so its flips are stored as late (lib/pit_flips.py).
        try:
            from lib import pit_flips
            pit_flips.record(market, sorted({s for s, _ in audit}),
                             time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), "fill_gaps")
        except Exception as _e:
            log.warning(f"[{market}] published_flips failed: {_e}")

    added = {}
    for s, missing in todo:
        added[s] = len(after.get(s, ())) - len(before.get(s, ()))
        c = counts[s]
        log.info(f"[{market}]   {s}: inserted {added[s]} of {len(missing)} missing"
                 + (f"; no bar on {s}: {c['no_bar']}" if c["no_bar"] else "")
                 + (f"; failed: {c['failed']}" if c["failed"] else ""))
    for msg, n in reasons.most_common(5):
        log.info(f"[{market}]   failure x{n}: {msg}")
    log.info(f"[{market}] Gap fill: {sum(added.values())} rows on {len(todo)} sessions, "
             f"engine {engine}, {time.time() - t0:.0f}s")
    return added


# ── verify: recompute what is stored, write nothing ─────────────────────────
def verify(market, sessions, *, years=3, lookback=10, workers=4, collector=None):
    """Recompute the stored rows of `sessions` that were struck under this
    process's engine and compare. The gate before any fill: if the tool cannot
    reproduce what the collector wrote on time, it must not write on its behalf."""
    engine = _engine()
    ph = ",".join("?" * len(sessions))
    r = execute(f"SELECT date, ticker, signal, best_strategy, score, close_price, "
                f"COALESCE(engine_version,'v1') FROM daily_snapshots "
                f"WHERE market=? AND date IN ({ph})", [market] + list(sessions))
    stored = {(d, t): (sig, strat, sc, cl) for d, t, sig, strat, sc, cl, ev in r.rows
              if ev == engine}
    other = len(r.rows) - len(stored)
    if other:
        log.info(f"[{market}] verify: {other} stored rows are from another engine — not compared")
    stats, diffs = defaultdict(Counter), []
    for s, t, status, res in compute([(d, t, None) for d, t in stored],
                                     years, lookback, workers, collector):
        st = stats[s]
        st["rows"] += 1
        if status != "ok":
            st[status] += 1
            diffs.append((s, t, status, res, ""))
            continue
        snap = res[1]
        sig, strat, sc, cl = stored[(s, t)]
        st["signal"] += sig == snap.get("signal")
        st["best_strategy"] += strat == snap.get("best_strategy")
        st["score"] += (sc is not None and snap.get("score") is not None
                        and abs(sc - snap["score"]) < 0.05)
        st["close"] += bool(cl and snap.get("close_price")
                            and abs(snap["close_price"] / cl - 1) < 0.005)
        for key, old, new in (("signal", sig, snap.get("signal")),
                              ("best_strategy", strat, snap.get("best_strategy"))):
            if old != new:
                diffs.append((s, t, key, old, new))
    for s in sessions:
        st = stats.get(s)
        if st:
            log.info(f"[{market}] verify {s} ({engine}): {st['rows']} rows — signal "
                     f"{st['signal']}, best_strategy {st['best_strategy']}, score±0.05 "
                     f"{st['score']}, close±0.5% {st['close']}; no bar {st['no_bar']}, "
                     f"failed {st['failed']}")
    for s, t, key, old, new in sorted(diffs, key=str)[:40]:
        log.info(f"[{market}]   {s} {t} {key}: stored={old!r} recomputed={new!r}")
    return stats


# ── entry point ──────────────────────────────────────────────────────────────
def _child(engine, argv):
    """Run this script for sessions that need the other engine."""
    log.info(f"sessions for engine {engine}: running a child process")
    env = dict(os.environ, SIGNAL_PRO_ENGINE_VERSION=engine)
    return subprocess.run([sys.executable, os.path.abspath(__file__)] + argv,
                          env=env).returncode


def main(argv=None):
    p = argparse.ArgumentParser(description="Point-in-time, insert-only gap fill")
    p.add_argument("--market", required=True, type=str.upper, choices=["US", "KR", "TW"])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--since", help="every session from this date to the last closed one")
    g.add_argument("--recent", type=int, help="the last N closed sessions (routine healing)")
    g.add_argument("--sessions", help="comma-separated sessions")
    g.add_argument("--verify", help="comma-separated sessions: recompute stored rows, no writes")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--min-coverage", type=float,
                   help="fill a session holding fewer rows than this share of the "
                        "universe (default 0.9; 1.0 with --recent)")
    p.add_argument("--universe", choices=["current", "neighbours"],
                   help="which tickers a session should have: the collector's today "
                        "(default with --recent) or production's around the session "
                        "(default otherwise)")
    p.add_argument("--n", type=int, help="universe size (default: the collector's, "
                                         "US 250 / KR 150 / TW 100)")
    p.add_argument("--years", type=float, default=3)
    p.add_argument("--lookback", type=int, default=10)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    m, engine = a.market, _engine()
    common = ["--market", m, "--years", str(a.years), "--lookback", str(a.lookback),
              "--workers", str(a.workers)]

    if a.verify:
        rc = 0
        for eng, group in sorted(by_engine(a.verify.split(","), m).items()):
            if eng == engine:
                verify(m, group, years=a.years, lookback=a.lookback, workers=a.workers)
            else:
                rc |= _child(eng, common + ["--verify", ",".join(group)])
        return rc

    if a.since:
        sessions = sessions_between(m, a.since, closed_session(m))
    elif a.recent:
        last = closed_session(m)
        sessions = previous_sessions(m, last, a.recent - 1) + [last]
    else:
        sessions = sorted(a.sessions.split(","))
    cov = a.min_coverage if a.min_coverage is not None else (1.0 if a.recent else 0.9)

    # the heal fills toward today's universe; a past gap toward the one
    # production had around it
    rule = a.universe or ("current" if a.recent else "neighbours")
    universe = current_universe(m, a.n or TOP_N[m]) if rule == "current" else None
    if rule == "current" and not universe:
        log.error(f"[{m}] no stored universe; run collect_signals.py first")
        return 1
    first = execute("SELECT MIN(date) FROM daily_snapshots WHERE market=?", [m]).rows[0][0]
    early = [s for s in sessions if s < first]
    if early:
        log.info(f"[{m}] {len(early)} sessions before the first stored one ({first}) are "
                 f"history, not gaps — not filled")
    sessions = [s for s in sessions if s >= first]

    rc = 0
    groups = by_engine(sessions, m)
    mine = groups.pop(engine, [])
    for eng, group in sorted(groups.items()):
        rc |= _child(eng, common + ["--sessions", ",".join(group), "--min-coverage", str(cov),
                                    "--universe", rule] + (["--n", str(a.n)] if a.n else [])
                     + (["--dry-run"] if a.dry_run else []))
    if mine:
        locked = not a.dry_run
        if locked and not acquire_collection_lock(m, locked_by="fill_gaps", ttl_minutes=60):
            log.error(f"[{m}] a collection holds the lock; not filling now")
            return rc | 75
        try:
            fill(m, mine, universe, years=a.years, lookback=a.lookback, workers=a.workers,
                 dry_run=a.dry_run, min_coverage=cov)
        finally:
            if locked:
                release_collection_lock(m)
    return rc


if __name__ == "__main__":
    sys.exit(main())

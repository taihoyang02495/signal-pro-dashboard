"""
Point-in-time record of published signal flips: what the dashboard actually
showed, and when.

Why: inflection_events is not point-in-time. The collector re-derives the last
`lookback` sessions on every run, and a later run can read a past day
differently from what was published on it (a repaint). The 2026-12-06 audit
found 94 back-dated BUY flips since 09-25, of which 56 were repaints (#85).
Any research that counts flips from inflection_events by `date` therefore
overstates them, and the technical-signal redesign will be scored on flips.

This module keeps a second, insert-only table, `published_flips`:

  * one row per (market, ticker, session) on which the STORED state changed
    between long and not long, compared with that ticker's previous stored
    session AT THE TIME OF WRITING;
  * written right after the collector (or the gap filler) stores the session,
    with the time it was written and whether that was after the next session
    opened (`late` = 1: nobody could have acted on it at that open);
  * INSERT OR IGNORE: the first record of a session stands. A later re-derivation
    cannot change it.

Read it with `query()`. Research that scores live signals should use rows with
late = 0 (or treat late rows as missed), never inflection_events.

`backfill()` derives rows for history from daily_snapshots, stamped with each
row's collected_at. That is the best evidence available for the past, not a
true point-in-time record: rows written before this table existed are tagged
source='backfill' so a reader can tell them apart.
"""

from __future__ import annotations

from datetime import datetime, timezone

from lib.collect_session import next_session_open
from lib.turso_db import execute, execute_batch

DDL = """
CREATE TABLE IF NOT EXISTS published_flips (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    market        TEXT NOT NULL,
    ticker        TEXT NOT NULL,
    session       TEXT NOT NULL,
    direction     TEXT NOT NULL,          -- 'BUY' (turned long) or 'SELL' (left long)
    signal        TEXT,                   -- the stored signal text on the session
    prev_session  TEXT,                   -- the ticker's previous stored session
    published_at  TEXT NOT NULL,          -- UTC, when the session's row was written
    next_open     TEXT NOT NULL,          -- UTC open of the following session
    late          INTEGER NOT NULL,       -- 1 if published_at >= next_open
    source        TEXT NOT NULL,          -- 'collect' | 'fill_gaps' | 'backfill'
    UNIQUE(market, ticker, session)
)
"""


def is_long(signal: str | None) -> bool:
    """Same rule as scripts/model_portfolio.is_long (tests pin the two together)."""
    s = (signal or "").lower()
    if "in position" in s:
        return True
    if "no position" in s:
        return False
    return s.startswith("buy")


def ensure_table() -> None:
    execute(DDL)


def _utc(ts: str) -> datetime:
    return datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


def flips_on(market: str, session: str) -> list[dict]:
    """State changes stored for `session`, against each ticker's previous stored
    session as the table stands now."""
    rows = execute(
        "SELECT s.ticker, s.signal, s.collected_at, "
        "  (SELECT p.date FROM daily_snapshots p WHERE p.market=s.market AND p.ticker=s.ticker "
        "     AND p.date < s.date ORDER BY p.date DESC LIMIT 1) AS prev_date, "
        "  (SELECT p.signal FROM daily_snapshots p WHERE p.market=s.market AND p.ticker=s.ticker "
        "     AND p.date < s.date ORDER BY p.date DESC LIMIT 1) AS prev_signal "
        "FROM daily_snapshots s WHERE s.market=? AND s.date=?", [market, session]).rows
    out = []
    for ticker, signal, collected_at, prev_date, prev_signal in rows:
        if prev_date is None:
            continue                       # first stored session: no flip to speak of
        now_long, was_long = is_long(signal), is_long(prev_signal)
        if now_long == was_long:
            continue
        out.append({"ticker": ticker, "signal": signal, "collected_at": collected_at,
                    "prev_session": prev_date, "direction": "BUY" if now_long else "SELL"})
    return out


def record(market: str, sessions, published_at: str | None, source: str) -> int:
    """Insert the published flips of each session in `sessions`. `published_at`
    is the UTC write time ('%Y-%m-%d %H:%M:%S'); None = use each row's
    collected_at (backfill). Returns the number of rows offered (duplicates of an
    existing record are ignored by the table)."""
    ensure_table()
    stmts = []
    for session in sessions:
        nxt = next_session_open(market, session).to_pydatetime()
        for f in flips_on(market, session):
            at = published_at or f["collected_at"]
            late = int(_utc(at) >= nxt)
            stmts.append((
                "INSERT OR IGNORE INTO published_flips (market, ticker, session, direction, "
                "signal, prev_session, published_at, next_open, late, source) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                [market, f["ticker"], session, f["direction"], f["signal"], f["prev_session"],
                 at[:19], nxt.strftime("%Y-%m-%d %H:%M:%S"), late, source]))
    if stmts:
        execute_batch(stmts)
    return len(stmts)


def backfill(market: str, since: str) -> int:
    """Rows for every stored session from `since`, stamped with collected_at."""
    days = [r[0] for r in execute("SELECT DISTINCT date FROM daily_snapshots WHERE market=? "
                                  "AND date>=? ORDER BY date", [market, since]).rows]
    return record(market, days, None, "backfill")


def query(market: str, start: str, end: str, *, timely_only: bool = False,
          direction: str | None = None) -> list[dict]:
    """Published flips with session in [start, end]. timely_only drops late rows."""
    sql = ("SELECT market, ticker, session, direction, signal, prev_session, published_at, "
           "next_open, late, source FROM published_flips WHERE market=? AND session>=? AND session<=?")
    args = [market, start, end]
    if timely_only:
        sql += " AND late=0"
    if direction:
        sql += " AND direction=?"
        args.append(direction)
    rs = execute(sql + " ORDER BY session, ticker", args)
    return [dict(zip(rs.columns, r)) for r in rs.rows]


def main(argv=None) -> int:
    """python -m lib.pit_flips backfill --since 2026-09-25 [--market US KR TW]"""
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("cmd", choices=["backfill"])
    ap.add_argument("--since", required=True)
    ap.add_argument("--market", nargs="+", default=["US", "KR", "TW"])
    a = ap.parse_args(argv)
    for m in a.market:
        print(f"{m}: {backfill(m, a.since)} flip(s) offered since {a.since}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())

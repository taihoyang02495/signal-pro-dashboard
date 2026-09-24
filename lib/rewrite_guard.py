"""
rewrite_guard.py — notice when a stored row is about to be replaced by a
different one, and say so before it happens.

Why
---
`daily_snapshots` is written with INSERT OR REPLACE, so re-collecting a session
overwrites whatever was there. Re-collecting *today* is ordinary: the collector
is allowed to run twice. Re-writing a PAST session is not, and it has already
happened once without anyone noticing — on 2026-09-24 a re-run of the US
collector replaced the 2026-09-21 rows, which had been struck under engine v1,
with v2 values (engine_v1_v2.md). The table still looked perfectly healthy
afterwards. Point-in-time claims do not survive that: every study that splits on
`engine_version` was reading a date whose basis had quietly moved.

This does not block anything yet, on purpose. First measure how often a past
date is rewritten and by what; a rule written before that evidence would be a
guess, and the legitimate paths (a same-day re-run, a forced re-collection)
would be the first casualties. What it does do is make the event impossible to
miss: recorded in `data_rewrites`, and paged when the date is not the session
being collected.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib.turso_db import execute  # noqa: E402

# Fields whose change makes a stored row a DIFFERENT observation, not a
# refreshed one. Timestamps and bookkeeping columns are deliberately absent.
WATCHED = ("signal", "best_strategy", "score", "close_price", "engine_version")
_ROUND = {"score": 4, "close_price": 4}


def ensure_tables() -> None:
    execute("""
        CREATE TABLE IF NOT EXISTS data_rewrites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            table_name TEXT NOT NULL, market TEXT, date TEXT NOT NULL,
            ticker TEXT NOT NULL, field TEXT NOT NULL,
            old_value TEXT, new_value TEXT,
            is_past INTEGER NOT NULL,        -- 1 = not the session being collected
            detected_at TEXT NOT NULL, run_id TEXT)
    """)
    execute("CREATE INDEX IF NOT EXISTS idx_rewrites_date ON data_rewrites(detected_at, is_past)")


def _norm(field: str, v):
    if v is None:
        return None
    if field in _ROUND:
        try:
            return round(float(v), _ROUND[field])
        except (TypeError, ValueError):
            return str(v)
    return str(v)


def check_snapshots(market: str, snapshots: list[dict], current_session: str | None,
                    record: bool = True) -> list[dict]:
    """Compare pending snapshot rows against what is stored. Returns the diffs.

    `current_session` is the session this collection is for; a rewrite of any
    other date is flagged `is_past`.
    """
    if not snapshots:
        return []
    ensure_tables()
    by_date: dict[str, dict] = {}
    for s in snapshots:
        by_date.setdefault(s["date"], {})[s["ticker"]] = s

    diffs = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    run_id = os.environ.get("GITHUB_RUN_ID")
    cols = ", ".join(WATCHED)
    for date, rows in by_date.items():
        r = execute(f"SELECT ticker, {cols} FROM daily_snapshots WHERE market=? AND date=?",
                    [market, date])
        for stored in r.rows:
            ticker, old = stored[0], stored[1:]
            new = rows.get(ticker)
            if new is None:
                continue
            for field, old_v in zip(WATCHED, old):
                o, n = _norm(field, old_v), _norm(field, new.get(field))
                if o != n and not (o is None and n is None):
                    diffs.append(dict(table="daily_snapshots", market=market, date=date,
                                      ticker=ticker, field=field, old=o, new=n,
                                      is_past=int(date != current_session)))
    if record and diffs:
        for d in diffs:
            execute("""INSERT INTO data_rewrites (table_name, market, date, ticker, field,
                       old_value, new_value, is_past, detected_at, run_id)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    ["daily_snapshots", market, d["date"], d["ticker"], d["field"],
                     str(d["old"]), str(d["new"]), d["is_past"], now, run_id])
    return diffs


def recent(hours: int = 24) -> list[dict]:
    from datetime import timedelta
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    r = execute("""SELECT date, market, field, COUNT(*), SUM(is_past)
                   FROM data_rewrites WHERE detected_at >= ?
                   GROUP BY date, market, field ORDER BY date DESC""", [since])
    return [dict(zip(["date", "market", "field", "n", "n_past"], row)) for row in r.rows]

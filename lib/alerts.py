"""
alerts.py — one place where the pipeline says "I ran" and "this is wrong".

Why this exists
---------------
Every failure this system has had was silent. The local collector returned
exit 0 while every ticker failed, for weeks. `local_db()` returned None after a
path change and the harness quietly used the cloud instead. `market_of()` and
the per-market cost table sat unreachable for a week. `daily_snapshots.
engine_version` shipped in a migration and nothing ever wrote it. `kr_flows` has
been empty since 2026-02-11. And `daily_bars` — the point-in-time OHLCV stream a
whole research program depends on — has **zero rows**, because its writer runs in
a `continue-on-error` step and the freshness rule for it can only fire once a
first row exists.

That last one is the shape of the problem: a check on *stale data* cannot fire
for a producer that never produced. So the pager watches **heartbeats**, not
data. A step that has not said "I ran and wrote N rows" within its expected
window is an alert, whether or not anyone ever saw a row from it.

Two tables:
  pipeline_heartbeat  one row per (step, market): when it last succeeded, how
                      many rows it wrote, which run
  alerts              one row per (source, code, market) while open, with a
                      counter — a check failing every six hours updates one row
                      instead of writing 100

Alert-fatigue rules, learned the hard way (GitHub emailed a failure every six
hours from 2026-09-16 and nothing happened for six days):
  - an alert that is already open is updated, never re-notified;
  - the local notification fires on state CHANGE only (open, or resolve);
  - the daily digest reports state, not events.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib.turso_db import execute  # noqa: E402

# How long a step may stay silent before it is an alert. Generous on purpose:
# the point is catching a producer that stopped, not paging on a slow morning.
# step -> (hours of silence allowed, markets it is expected to run for).
# The markets matter: a step CONFIGURED here but with no heartbeat row at all is
# reported as missing. That is the daily_bars case — xsection has never written
# a heartbeat because it has never run to completion, and a rule that only
# examines rows that exist can never say so.
EXPECTED = {
    "collect": (30, ("US", "KR", "TW")),
    "xsection": (30, ("US", "KR", "TW")),   # rides collect; writes daily_bars
    "kr_altdata": (30, ("KR",)),            # rides collect-kr
    # Every 6 h by cron, but GitHub starts scheduled runs late: 2026-11-28..12-05
    # it paged itself at 12.2-13.1 h of silence on four of 23 runs. 18 h still
    # catches a day without a check (24.4 h and 28.8 h were seen 12-02/12-03).
    "freshness": (18, ("-",)),
    # The screening handoff to INVESTMENTS (scripts/handoff_push.sh). It rode
    # the hosted collect jobs only, so when they were blocked on 2026-09-16 it
    # stopped for 12 days and nothing here could say so.
    "handoff": (30, ("US", "KR", "TW")),
    # Phase 1 of flip_book_v2_prereg.md. A book that stops updating silently
    # would be discovered six months later, when the record was supposed to be
    # the evidence.
    "flip_book": (30, ("US", "KR", "TW")),
}

# Steps that run once per weekday session, after that market's close. The cloud
# crons are Mon-Fri, so a wall-clock window (30 h) goes red every weekend: Friday's
# run is 30 h old by Saturday evening. For these, silence is measured against the
# last weekday run that was DUE — the latest weekday whose run time (UTC, below)
# is SESSION_GRACE_H in the past — and a heartbeat counts if it is no earlier than
# SESSION_EARLY_H before that run time. Exchange holidays need no calendar: the
# crons still fire on them and a no-op run beats (#49).
# flip_book is one too: it runs at the end of each collect job (and hourly on the
# Mac backup, which beats only when it has work). Against the 30 h window it paged
# every weekend (2026-11-29/30: KR/TW 35-60 h, US 41-71 h, all Friday's run).
SESSION_STEPS = {"collect", "xsection", "kr_altdata", "handoff", "flip_book"}
SESSION_RUN_UTC = {"US": (21, 0), "KR": (7, 30), "TW": (7, 30)}
SESSION_GRACE_H = 12
SESSION_EARLY_H = 3

SEVERITIES = ("info", "warn", "page")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def ensure_tables() -> None:
    """Idempotent; safe to call from any entry point."""
    execute("""
        CREATE TABLE IF NOT EXISTS pipeline_heartbeat (
            step TEXT NOT NULL, market TEXT NOT NULL DEFAULT '-',
            last_ok_at TEXT NOT NULL, rows_written INTEGER,
            run_id TEXT, note TEXT, session TEXT,
            UNIQUE(step, market))
    """)
    _add_session_column()
    execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL, code TEXT NOT NULL,
            market TEXT NOT NULL DEFAULT '-',
            severity TEXT NOT NULL DEFAULT 'page',
            message TEXT, context TEXT,
            opened_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
            resolved_at TEXT, seen_count INTEGER NOT NULL DEFAULT 1)
    """)
    # The real invariant is "at most one OPEN alert per (source, code, market)",
    # and a partial index says exactly that. A plain UNIQUE including opened_at
    # said something else: it allowed two open alerts a second apart and then
    # collided when a resolved alert was re-raised inside the same second, which
    # is precisely what a flapping check does.
    execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_alerts_one_open
               ON alerts(source, code, market) WHERE resolved_at IS NULL""")
    execute("CREATE INDEX IF NOT EXISTS idx_alerts_seen ON alerts(resolved_at, last_seen_at)")


_SESSION_COLUMN = [False]


def _add_session_column() -> None:
    """pipeline_heartbeat.session was added 2026-09-28; tables made before it
    get the column once per process. Harmless when it already exists."""
    if _SESSION_COLUMN[0]:
        return
    try:
        execute("ALTER TABLE pipeline_heartbeat ADD COLUMN session TEXT")
    except Exception:
        pass                                   # already there
    _SESSION_COLUMN[0] = True


def heartbeat(step: str, market: str = "-", rows: int | None = None,
              run_id: str | None = None, note: str | None = None,
              session: str | None = None) -> None:
    """Record that `step` ran to completion. Call it ONLY on success.
    `session`: the market session the run was about (the collector passes it,
    so the freshness check can tell "no new data" from "exchange closed")."""
    execute("""
        INSERT INTO pipeline_heartbeat (step, market, last_ok_at, rows_written, run_id, note, session)
        VALUES (?,?,?,?,?,?,?)
        ON CONFLICT(step, market) DO UPDATE SET
            last_ok_at=excluded.last_ok_at, rows_written=excluded.rows_written,
            run_id=excluded.run_id, note=excluded.note, session=excluded.session
    """, [step, market or "-", _now(), rows, run_id or os.environ.get("GITHUB_RUN_ID"), note,
          session])


def last_due_run(market: str, now: datetime) -> datetime | None:
    """The latest weekday run of a SESSION_STEPS step for `market` that should
    have happened by `now` (its run time is at least SESSION_GRACE_H past)."""
    h, m = SESSION_RUN_UTC[market]
    for back in range(8):
        day = (now - timedelta(days=back)).date()
        if day.weekday() >= 5:
            continue
        due = datetime(day.year, day.month, day.day, h, m, tzinfo=timezone.utc)
        if due + timedelta(hours=SESSION_GRACE_H) <= now:
            return due
    return None


def _open_row(source: str, code: str, market: str):
    r = execute("""SELECT id, seen_count FROM alerts
                   WHERE source=? AND code=? AND market=? AND resolved_at IS NULL
                   ORDER BY id DESC LIMIT 1""", [source, code, market or "-"])
    return (r.rows[0] if r.rows else None)


def raise_alert(source: str, code: str, message: str, market: str = "-",
                severity: str = "page", context: dict | None = None) -> bool:
    """Open an alert, or touch the open one. Returns True if it is NEW.

    Only a new alert notifies: an open one that fails again is the same fact.
    """
    market = market or "-"
    row = _open_row(source, code, market)
    if row:
        execute("UPDATE alerts SET last_seen_at=?, seen_count=seen_count+1, message=? WHERE id=?",
                [_now(), message, row[0]])
        return False
    now = _now()
    execute("""INSERT INTO alerts (source, code, market, severity, message, context,
                                   opened_at, last_seen_at) VALUES (?,?,?,?,?,?,?,?)""",
            [source, code, market, severity if severity in SEVERITIES else "page",
             message, json.dumps(context or {}), now, now])
    notify(f"{source}: {code}", message)
    return True


def resolve_alert(source: str, code: str, market: str = "-") -> bool:
    """Close an open alert. Returns True if one was actually open."""
    market = market or "-"
    row = _open_row(source, code, market)
    if not row:
        return False
    execute("UPDATE alerts SET resolved_at=? WHERE id=?", [_now(), row[0]])
    notify(f"resolved — {source}: {code}", "back to normal")
    return True


def stale_steps(now: datetime | None = None) -> list[dict]:
    """Steps whose heartbeat is older than their window, or missing entirely.

    A step with NO heartbeat row at all is reported once it is configured in
    EXPECTED_HOURS — that is the daily_bars case, where waiting for a first row
    means waiting forever.
    """
    now = now or datetime.now(timezone.utc)
    seen = {}
    r = execute("SELECT step, market, last_ok_at, rows_written FROM pipeline_heartbeat")
    for step, market, last_ok, rows in r.rows:
        seen[(step, market)] = (last_ok, rows)

    out = []
    for step, (limit, markets) in EXPECTED.items():
        for market in markets:
            hit = seen.get((step, market))
            if hit is None:
                out.append(dict(step=step, market=market, age_h=None,
                                limit_h=limit, rows=None, missing=True))
                continue
            last_ok, rows = hit
            try:
                age = (now - datetime.strptime(last_ok, "%Y-%m-%d %H:%M:%S").replace(
                    tzinfo=timezone.utc)).total_seconds() / 3600
            except ValueError:
                age = float("inf")
            if step in SESSION_STEPS and market in SESSION_RUN_UTC:
                due = last_due_run(market, now)
                silent = due is not None and age > (
                    (now - due).total_seconds() / 3600 + SESSION_EARLY_H)
            else:
                silent = age > limit
            if silent:
                out.append(dict(step=step, market=market, age_h=round(age, 1),
                                limit_h=limit, rows=rows, missing=False))
    return out


def open_alerts() -> list[dict]:
    r = execute("""SELECT source, code, market, severity, message, opened_at,
                          last_seen_at, seen_count
                   FROM alerts WHERE resolved_at IS NULL ORDER BY severity, opened_at""")
    keys = ["source", "code", "market", "severity", "message", "opened_at",
            "last_seen_at", "seen_count"]
    return [dict(zip(keys, row)) for row in r.rows]


def heartbeats() -> list[dict]:
    r = execute("SELECT step, market, last_ok_at, rows_written FROM pipeline_heartbeat "
                "ORDER BY step, market")
    return [dict(zip(["step", "market", "last_ok_at", "rows"], row)) for row in r.rows]


def notify(title: str, message: str) -> None:
    """Best-effort macOS notification. Never raises: a pager that can break the
    thing it watches is worse than no pager."""
    if sys.platform != "darwin" or os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
        return
    try:
        subprocess.run(
            ["osascript", "-e",
             f'display notification {json.dumps(message[:200])} with title {json.dumps(title[:80])}'],
            check=False, capture_output=True, timeout=5)
    except Exception:
        pass

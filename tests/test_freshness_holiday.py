"""
Tests for the freshness check's holiday rule (scripts/freshness_check.py,
collector_covers) — SQLite behind the Turso HTTP layer, no network.

The case (2026-09-27): KR's latest session was 09-23, followed by Chuseok
(09-24..26) and a weekend. The data was as current as the exchange allowed, but
"5 days old > 4" paged. The collector knows the calendar and records the
session each run was about; when it ran on time and found the stored date to be
the latest session, old data is not stale. A collector stuck waiting on a close
records a newer session, so that is still caught.
"""

import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sqlite_turso  # noqa: E402
from lib import alerts as A  # noqa: E402
from lib import turso_db as T  # noqa: E402
from scripts import freshness_check as F  # noqa: E402

NOW = datetime(2026, 9, 27, 21, 19, tzinfo=timezone.utc)      # the run that paged


def _setup(session, beat_at="2026-09-27 14:47:05"):
    sqlite_turso.attach(T)
    A.notify = lambda *a, **k: None
    A._SESSION_COLUMN[0] = False
    A.ensure_tables()
    T.execute("INSERT INTO pipeline_heartbeat (step, market, last_ok_at, rows_written, session) "
              "VALUES ('collect','KR',?,0,?)", [beat_at, session])


def test_a_long_holiday_is_not_stale():
    _setup(session="2026-09-23")
    why = F.collector_covers("KR", "2026-09-23", NOW)
    assert why and "latest session" in why, why
    print("  ok    Chuseok: 5-day-old data the collector confirms as latest is current")


def test_a_collector_waiting_on_a_newer_session_is_still_stale():
    _setup(session="2026-09-28")        # it wanted 09-28 and could not write it
    assert F.collector_covers("KR", "2026-09-23", NOW) is None
    print("  ok    a collector waiting on a newer session does not excuse old data")


def test_a_silent_collector_excuses_nothing():
    _setup(session="2026-09-23", beat_at="2026-09-21 07:41:00")   # Monday; nothing since
    assert F.collector_covers("KR", "2026-09-23", NOW) is None
    print("  ok    a silent collector cannot vouch for anything")


def test_no_session_recorded_excuses_nothing():
    _setup(session=None)
    assert F.collector_covers("KR", "2026-09-23", NOW) is None
    print("  ok    a heartbeat without a session (older collectors) changes nothing")


def _waiting(opened_at):
    A.raise_alert("collect", "UNPUBLISHED", market="TW", severity="warn", message="no bar")
    T.execute("UPDATE alerts SET opened_at=? WHERE code='UNPUBLISHED'", [opened_at])


def test_waiting_on_a_closed_day_is_current_for_a_while():
    """TWSE 2026-09-28: closed (Teachers' Day) but a session to the calendar.
    The collector waited on it with every ticker pending; TW's stored latest
    stayed 09-24 — 5 days old the next morning, and fully current."""
    sqlite_turso.attach(T)
    A.notify = lambda *a, **k: None
    A._SESSION_COLUMN[0] = False
    A.ensure_tables()
    T.execute("INSERT INTO pipeline_heartbeat (step, market, last_ok_at, rows_written, session) "
              "VALUES ('collect','TW','2026-09-28 07:31:45',0,'2026-09-28')")
    _waiting("2026-09-28 07:31:46")
    next_morning = datetime(2026, 9, 29, 0, 17, tzinfo=timezone.utc)
    why = F.collector_covers("TW", "2026-09-24", next_morning)
    assert why and why.startswith("waiting"), why
    two_days_on = datetime(2026, 9, 30, 12, 17, tzinfo=timezone.utc)
    T.execute("UPDATE pipeline_heartbeat SET last_ok_at='2026-09-30 07:31:00'")   # still waiting
    assert F.collector_covers("TW", "2026-09-24", two_days_on) is None, \
        "a wait past WAITING_MAX_H is stale again"
    T.execute("UPDATE alerts SET resolved_at='2026-09-29 07:31:00'")               # it wrote
    assert F.collector_covers("TW", "2026-09-24", next_morning) is None, \
        "without an open wait, a newer session excuses nothing"
    print("  ok    waiting on a session with no bar is current for 30h, then stale")


def main():
    tests = [test_a_long_holiday_is_not_stale,
             test_a_collector_waiting_on_a_newer_session_is_still_stale,
             test_a_silent_collector_excuses_nothing,
             test_no_session_recorded_excuses_nothing,
             test_waiting_on_a_closed_day_is_current_for_a_while]
    print("freshness holiday rule:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} FRESHNESS-HOLIDAY TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

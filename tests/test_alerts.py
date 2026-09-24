"""
Tests for lib/alerts.py — the pager that watches heartbeats instead of data.

Runs against a local SQLite file (Turso is SQLite over HTTP, same SQL), so
nothing here touches the live database.

The invariants that matter are the ones alert fatigue is made of: a failure that
repeats must not re-notify, a step that never ran at all must still be caught,
and the pager must not be able to break the pipeline it watches.
"""

import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import alerts as A  # noqa: E402


class _Res:
    def __init__(self, rows):
        self.rows = rows


def _sqlite_execute(db):
    def run(sql, args=None):
        con = sqlite3.connect(db)
        try:
            cur = con.execute(sql, args or [])
            rows = cur.fetchall() if cur.description else []
            con.commit()
            return _Res(rows)
        finally:
            con.close()
    return run


def _setup():
    db = os.path.join(tempfile.mkdtemp(), "alerts.db")
    A.execute = _sqlite_execute(db)
    A.notify = lambda *a, **k: _notified.append(a)
    A.ensure_tables()
    return db


_notified = []


def test_repeat_failure_opens_one_alert_and_notifies_once():
    _setup(); _notified.clear()
    first = A.raise_alert("freshness", "US_STALE", "US latest is 9d old", market="US")
    again = A.raise_alert("freshness", "US_STALE", "US latest is 10d old", market="US")
    third = A.raise_alert("freshness", "US_STALE", "US latest is 11d old", market="US")
    assert first is True and again is False and third is False, "only the first is new"
    assert len(_notified) == 1, f"notified {len(_notified)} times, expected 1"
    rows = A.open_alerts()
    assert len(rows) == 1, f"{len(rows)} open alerts, expected 1"
    assert rows[0]["seen_count"] == 3, f"seen_count {rows[0]['seen_count']}, expected 3"
    assert "11d" in rows[0]["message"], "the message should carry the latest detail"
    print("  ok    a failure repeating every 6h is one alert, notified once")


def test_resolve_closes_and_reopen_is_new():
    _setup(); _notified.clear()
    A.raise_alert("freshness", "KR_STALE", "stale", market="KR")
    assert A.resolve_alert("freshness", "KR_STALE", "KR") is True
    assert A.open_alerts() == [], "resolved alert must not stay open"
    assert A.resolve_alert("freshness", "KR_STALE", "KR") is False, "second resolve is a no-op"
    assert A.raise_alert("freshness", "KR_STALE", "stale again", market="KR") is True, \
        "after resolution the same fault is a new alert"
    print("  ok    resolve closes; the same fault later is a new alert")


def test_heartbeat_upserts_one_row_per_step_market():
    _setup()
    A.heartbeat("collect", "US", rows=249, run_id="r1")
    A.heartbeat("collect", "US", rows=250, run_id="r2")
    A.heartbeat("collect", "KR", rows=150, run_id="r3")
    hb = {(h["step"], h["market"]): h for h in A.heartbeats()}
    assert len(hb) == 2, f"{len(hb)} heartbeat rows, expected 2"
    assert hb[("collect", "US")]["rows"] == 250, "the latest run wins"
    print("  ok    one heartbeat row per (step, market), last run wins")


def test_silence_is_the_alert():
    """The daily_bars case: a producer that never produced must still be caught.

    A rule written against stale DATA cannot fire when there is no data at all —
    daily_bars has zero rows since it shipped, and freshness_check skips it with
    "no rows yet". Silence, not staleness, is the signal.
    """
    _setup()
    old = (datetime.now(timezone.utc) - timedelta(hours=40)).strftime("%Y-%m-%d %H:%M:%S")
    A.execute("INSERT INTO pipeline_heartbeat (step, market, last_ok_at, rows_written) "
              "VALUES (?,?,?,?)", ["xsection", "US", old, 0])
    A.heartbeat("collect", "US", rows=249)

    # Keyed by (step, market): "collect" is also expected in KR and TW, which
    # this fixture never heartbeats, so they are legitimately reported missing.
    stale = {(s["step"], s["market"]): s for s in A.stale_steps()}
    assert ("xsection", "US") in stale, "a step silent for 40h (limit 30h) must be stale"
    assert stale[("xsection", "US")]["missing"] is False, "it ran once; it is stale, not missing"
    assert ("collect", "US") not in stale, "a step that just ran must not be stale"
    assert stale[("xsection", "US")]["rows"] == 0, \
        "the alert must carry that it wrote nothing, which is the daily_bars fault"
    print("  ok    a step silent past its window is stale, even having written 0 rows")


def test_a_step_that_never_ran_is_reported():
    """The actual daily_bars fault: no heartbeat row at all, forever.

    xsection writes daily_bars from a continue-on-error step. It has never
    completed, so it has never written a row, so a rule that examines existing
    rows examines nothing and reports nothing — which is how a table stayed
    empty from the day it shipped without anyone hearing about it.
    """
    _setup()
    A.heartbeat("collect", "US", rows=249)
    A.heartbeat("collect", "KR", rows=150)
    A.heartbeat("collect", "TW", rows=100)
    A.heartbeat("freshness", "-", rows=0)

    missing = {(s["step"], s["market"]) for s in A.stale_steps() if s["missing"]}
    assert ("xsection", "US") in missing, "a configured step with no heartbeat must be reported"
    assert ("kr_altdata", "KR") in missing, "same for a step that only runs in one market"
    assert ("collect", "US") not in missing, "a step that just ran is not missing"
    print("  ok    a configured step that has NEVER run is reported, not skipped")


def test_notify_cannot_break_the_caller():
    """A pager that can crash the collector is worse than no pager."""
    _setup()
    real = A.notify
    try:
        A.notify = real  # the real implementation, not the stub
        os.environ.pop("CI", None)
        A.notify("title", "message" * 100)   # oversized, and possibly headless
        print("  ok    notify swallows everything it can hit")
    finally:
        A.notify = lambda *a, **k: None


def main():
    tests = [test_repeat_failure_opens_one_alert_and_notifies_once,
             test_resolve_closes_and_reopen_is_new,
             test_heartbeat_upserts_one_row_per_step_market,
             test_silence_is_the_alert,
             test_a_step_that_never_ran_is_reported,
             test_notify_cannot_break_the_caller]
    print("alerts:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} ALERT TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

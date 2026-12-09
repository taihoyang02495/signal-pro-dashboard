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

# The session-step tests below use flip_book as their example step, so they run
# with the flip switch on. test_flip_book_not_expected_when_flips_off covers off.
os.environ["FLIPS_ENABLED"] = "true"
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


def _beat(step, market, at, rows=0, session=None):
    A.execute("INSERT INTO pipeline_heartbeat (step, market, last_ok_at, rows_written, session) "
              "VALUES (?,?,?,?,?) ON CONFLICT(step, market) DO UPDATE SET "
              "last_ok_at=excluded.last_ok_at, rows_written=excluded.rows_written, "
              "session=excluded.session",
              [step, market, at.strftime("%Y-%m-%d %H:%M:%S"), rows, session])


def _silent(now, step="collect"):
    return sorted(s["market"] for s in A.stale_steps(now) if s["step"] == step)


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
    # a fixed Thursday midday: the last US run due was Wednesday 21:00 UTC
    now = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
    _beat("flip_book", "US", now - timedelta(hours=40), rows=0)     # Tuesday 20:00
    _beat("collect", "US", now - timedelta(hours=14), rows=249)     # Wednesday's run

    # Keyed by (step, market): "collect" is also expected in KR and TW, which
    # this fixture never heartbeats, so they are legitimately reported missing.
    stale = {(s["step"], s["market"]): s for s in A.stale_steps(now)}
    assert ("flip_book", "US") in stale, "a step that missed Wednesday's run must be stale"
    assert stale[("flip_book", "US")]["missing"] is False, "it ran once; it is stale, not missing"
    assert ("collect", "US") not in stale, "a step that just ran must not be stale"
    assert stale[("flip_book", "US")]["rows"] == 0, \
        "the alert must carry that it wrote nothing, which is the daily_bars fault"
    print("  ok    a step silent past its window is stale, even having written 0 rows")


def test_weekday_crons_do_not_page_on_weekends():
    """The cloud collect crons are Mon-Fri. Against a 30-hour window Friday's
    run is 'silent' from Saturday evening until Monday's run — every weekend."""
    _setup()
    fri = {"US": datetime(2026, 10, 2, 21, 7, tzinfo=timezone.utc),
           "KR": datetime(2026, 10, 2, 7, 41, tzinfo=timezone.utc),
           "TW": datetime(2026, 10, 2, 7, 23, tzinfo=timezone.utc)}
    for m, at in fri.items():
        _beat("collect", m, at, rows=100)
    for check in ("2026-10-03 18:17", "2026-10-04 12:17", "2026-10-05 06:17", "2026-10-05 18:17"):
        now = datetime.strptime(check, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        assert _silent(now) == [], f"{check}: nothing was due since Friday's runs: {_silent(now)}"
    # The book rides the collect jobs, so the same weekend must not page it either
    # (2026-11-29/30: flip_book paged KR/TW at 35-60 h, US at 41-71 h).
    for m, at in fri.items():
        _beat("flip_book", m, at + timedelta(minutes=5), rows=3)
    for check in ("2026-10-03 18:17", "2026-10-04 12:17", "2026-10-05 06:17"):
        now = datetime.strptime(check, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        assert _silent(now, "flip_book") == [], f"{check}: {_silent(now, 'flip_book')}"
    tue = datetime(2026, 10, 6, 12, 17, tzinfo=timezone.utc)   # Monday's runs never came
    assert _silent(tue, "flip_book") == ["KR", "TW", "US"], _silent(tue, "flip_book")
    print("  ok    Friday's runs keep the collectors and the book quiet all weekend; Monday's absence pages")


def test_a_missed_weekday_run_still_pages():
    _setup()
    for m, at in {"US": "2026-10-02 21:07", "KR": "2026-10-02 07:41", "TW": "2026-10-02 07:23"}.items():
        _beat("collect", m, datetime.strptime(at, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc))
    # Monday: KR and TW run, US does not
    _beat("collect", "KR", datetime(2026, 10, 5, 7, 41, tzinfo=timezone.utc))
    _beat("collect", "TW", datetime(2026, 10, 5, 7, 23, tzinfo=timezone.utc))
    tue = datetime(2026, 10, 6, 12, 17, tzinfo=timezone.utc)      # Mon 21:00 + 15h
    assert _silent(tue) == ["US"], _silent(tue)
    early = datetime(2026, 10, 6, 6, 17, tzinfo=timezone.utc)     # inside the grace
    assert _silent(early) == [], "not before the grace period has passed"
    print("  ok    a missed weekday run pages once its grace period has passed")


def test_heartbeat_records_the_session():
    _setup()
    A.heartbeat("collect", "KR", rows=0, session="2026-09-23")
    r = A.execute("SELECT session FROM pipeline_heartbeat WHERE step='collect' AND market='KR'").rows
    assert r == [("2026-09-23",)], r
    # a table made before the column existed gets it
    db = os.path.join(tempfile.mkdtemp(), "old.db")
    A.execute = _sqlite_execute(db)
    A.execute("CREATE TABLE pipeline_heartbeat (step TEXT NOT NULL, market TEXT NOT NULL "
              "DEFAULT '-', last_ok_at TEXT NOT NULL, rows_written INTEGER, run_id TEXT, "
              "note TEXT, UNIQUE(step, market))")
    A._SESSION_COLUMN[0] = False
    A.ensure_tables()
    A.heartbeat("collect", "US", rows=1, session="2026-09-25")
    assert A.execute("SELECT session FROM pipeline_heartbeat").rows == [("2026-09-25",)]
    print("  ok    a heartbeat carries its session; an old table gains the column")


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
    assert ("flip_book", "US") in missing, "a configured step with no heartbeat must be reported"
    assert ("flip_book", "KR") in missing, "same for another configured step and market"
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


def test_flip_book_not_expected_when_flips_off():
    # TY 2026-12-09: flips stopped. With the switch off, the stopped flip book must not page.
    import importlib
    os.environ["FLIPS_ENABLED"] = "false"
    try:
        off = importlib.reload(A)
        assert "flip_book" not in off.EXPECTED, off.EXPECTED
        assert "collect" in off.EXPECTED
    finally:
        os.environ["FLIPS_ENABLED"] = "true"
        importlib.reload(A)
    print("  ✓ flip_book is not expected while flips are off")


def main():
    tests = [test_repeat_failure_opens_one_alert_and_notifies_once,
             test_resolve_closes_and_reopen_is_new,
             test_heartbeat_upserts_one_row_per_step_market,
             test_silence_is_the_alert,
             test_a_step_that_never_ran_is_reported,
             test_weekday_crons_do_not_page_on_weekends,
             test_a_missed_weekday_run_still_pages,
             test_heartbeat_records_the_session,
             test_notify_cannot_break_the_caller,
             test_flip_book_not_expected_when_flips_off]
    print("alerts:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} ALERT TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

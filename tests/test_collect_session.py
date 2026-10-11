"""
Tests for lib/collect_session.py — which session a run is about, and what may be
written for it.

Pure functions against the real exchange calendars; no network, no database.

What they defend:
  * a scheduled run targets the session it always did (no silent change to the
    cloud cron's behaviour, including after US daylight saving ends);
  * a run during market hours targets the previous, closed session;
  * the window is anchored to the session, so a late re-computation gets the
    same inputs as an on-time one;
  * a ticker whose data stops before the session is pending, never back-dated.
"""

import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402

from lib import collect_session as CS  # noqa: E402


def _utc(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)


def test_scheduled_runs_keep_their_session():
    cases = [
        # (market, now UTC, expected, why)
        ("US", "2026-09-24 21:07", "2026-09-24", "cloud cron, 17:07 EDT"),
        ("US", "2026-12-02 21:07", "2026-12-02", "cloud cron after DST ends, 16:07 EST"),
        ("US", "2026-09-25 01:30", "2026-09-24", "Mac stopgap, 21:30 EDT"),
        ("KR", "2026-09-22 07:41", "2026-09-22", "cloud cron, 16:41 KST"),
        ("TW", "2026-09-23 07:23", "2026-09-23", "cloud cron, 15:23 Taipei"),
    ]
    for m, now, want, why in cases:
        got = CS.closed_session(m, _utc(now))
        assert got == want, f"{m} {now} ({why}): {got} != {want}"
    print("  ok    every scheduled run keeps the session it always had (incl. post-DST)")


def test_intraday_run_targets_the_closed_session():
    cases = [
        ("US", "2026-09-24 14:00", "2026-09-23", "10:00 EDT, market open"),
        ("US", "2026-09-24 12:00", "2026-09-23", "08:00 EDT, before the open"),
        ("KR", "2026-09-22 03:00", "2026-09-21", "12:00 KST, market open"),
        ("TW", "2026-09-23 03:00", "2026-09-22", "11:00 Taipei, market open"),
    ]
    for m, now, want, why in cases:
        got = CS.closed_session(m, _utc(now))
        assert got == want, f"{m} {now} ({why}): {got} != {want}"
    print("  ok    a run during or before market hours never targets the open session")


def test_holidays_and_weekends_walk_back():
    cases = [
        ("KR", "2026-09-24 07:30", "2026-09-23", "Chuseok"),
        ("KR", "2026-09-28 03:00", "2026-09-23", "Monday before the open, after Chuseok"),
        ("TW", "2026-09-27 14:08", "2026-09-24", "Sunday; 09-25 Mid-Autumn holiday"),
        ("US", "2026-09-27 01:30", "2026-09-25", "Saturday evening"),
    ]
    for m, now, want, why in cases:
        got = CS.closed_session(m, _utc(now))
        assert got == want, f"{m} {now} ({why}): {got} != {want}"
    print("  ok    weekends and exchange holidays walk back to the last closed session")


def test_window_is_anchored_to_the_session():
    # start uses the collector's own formula, int(years * 365.25) days back —
    # 1,095 days, so across a leap year it lands on 09-25, not 09-24
    assert CS.collect_window("2026-09-24", 3) == ("2023-09-25", "2026-09-25"), \
        CS.collect_window("2026-09-24", 3)
    # the same session computed on different days gets the same window
    assert CS.collect_window("2026-09-24", 3) == CS.collect_window("2026-09-24", 3.0)
    print("  ok    the window is [session - years, session + 1), whatever the clock says")


def _frame(last):
    idx = pd.date_range(end=last, periods=5, freq="B")
    return pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0,
                         "Volume": 1.0}, index=idx)


def test_unpublished_bar_is_pending_not_backdated():
    """The 2026-09-25 case: the run was for 09-24 but Yahoo's latest complete
    bar was 09-23. That ticker must wait, not re-write 09-23."""
    frames = {"NVDA": _frame("2026-09-23"), "CVS": _frame("2026-09-24"), "NEW": None}
    ready, pending = CS.split_published(frames, ["NVDA", "CVS", "NEW"], "2026-09-24")
    assert pending == ["NVDA"], pending
    assert ready == ["CVS", "NEW"], ready          # NEW: no frame -> fallback download gets a chance
    assert not CS.is_for_session({"date": "2026-09-23"}, "2026-09-24")
    assert CS.is_for_session({"date": "2026-09-24"}, "2026-09-24")
    assert not CS.is_for_session(None, "2026-09-24")
    print("  ok    a ticker without the session's bar is pending, never back-dated")


def test_partial_bar_of_a_later_session_is_trimmed():
    df = _frame("2026-09-25")
    t = CS.trim_to_session(df, "2026-09-24")
    assert CS.last_bar(t) == "2026-09-24", CS.last_bar(t)
    print("  ok    a bar after the session (an open session's partial bar) is trimmed")


def test_engine_follows_the_cutover():
    """v2 became the default at 2026-09-23 09:00 UTC. The US close that day came
    after it; the KR and TW closes (and their stored rows) came before it."""
    assert CS.required_engine("2026-09-22", "US") == "v1"
    assert CS.required_engine("2026-09-23", "US") == "v2"
    assert CS.required_engine("2026-09-23", "KR") == "v1"
    assert CS.required_engine("2026-09-23", "TW") == "v1"
    assert CS.required_engine("2026-09-24", "TW") == "v2"
    assert CS.required_engine("2026-10-05", "KR") == "v2"
    print("  ok    each market's sessions are struck under the engine production ran that day")


def test_session_helpers():
    assert CS.sessions_between("KR", "2026-09-21", "2026-09-28") == \
        ["2026-09-21", "2026-09-22", "2026-09-23", "2026-09-28"], \
        CS.sessions_between("KR", "2026-09-21", "2026-09-28")
    # TW 2026-09-25 (Mid-Autumn) and 09-28 (Teacher's Day) are holidays: from the session after them, and from
    # the holiday itself, the three sessions before are the same
    assert CS.previous_sessions("TW", "2026-09-29", 3) == \
        ["2026-09-22", "2026-09-23", "2026-09-24"], CS.previous_sessions("TW", "2026-09-29", 3)
    assert CS.previous_sessions("TW", "2026-09-28", 3) == \
        ["2026-09-22", "2026-09-23", "2026-09-24"], CS.previous_sessions("TW", "2026-09-28", 3)
    assert CS.previous_sessions("TW", "2026-09-24", 1) == ["2026-09-23"], CS.previous_sessions("TW", "2026-09-24", 1)
    assert CS.previous_sessions("TW", "2026-09-24", 0) == []
    try:
        CS.closed_session("JP")
        raise AssertionError("an unknown market must raise")
    except ValueError:
        pass
    print("  ok    session ranges honour holidays; an unknown market raises")


def main():
    tests = [test_scheduled_runs_keep_their_session,
             test_intraday_run_targets_the_closed_session,
             test_holidays_and_weekends_walk_back,
             test_window_is_anchored_to_the_session,
             test_unpublished_bar_is_pending_not_backdated,
             test_partial_bar_of_a_later_session_is_trimmed,
             test_engine_follows_the_cutover,
             test_session_helpers]
    print("collect session:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} COLLECT-SESSION TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

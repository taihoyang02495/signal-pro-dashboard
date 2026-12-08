"""
Tests for the point-in-time flip record (lib/pit_flips.py) — SQLite behind the
Turso HTTP layer, no network.

The case it pins (audit 2026-12-06, #85): 56 of 94 back-dated BUY flips in
inflection_events were repaints, days whose published state was never long.
published_flips keeps what was stored when the session was written, and a later
re-derivation cannot change it.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sqlite_turso  # noqa: E402
from lib import pit_flips as P  # noqa: E402
from lib import turso_db as T  # noqa: E402


def _fresh():
    sqlite_turso.attach(T)
    T.init_db()


def _snap(market, ticker, day, signal, at):
    T.execute("INSERT OR REPLACE INTO daily_snapshots (date, ticker, market, signal, collected_at) "
              "VALUES (?,?,?,?,?)", [day, ticker, market, signal, at])


def test_on_time_flips_are_recorded_both_ways():
    _fresh()
    # US 2026-12-03 (Thu) -> 12-04 (Fri); next open Mon 12-07 14:30 UTC
    _snap("US", "AAA", "2026-12-03", "SELL (No Position)", "2026-12-03 21:10:00")
    _snap("US", "BBB", "2026-12-03", "BUY (In Position)", "2026-12-03 21:10:00")
    _snap("US", "CCC", "2026-12-03", "BUY (In Position)", "2026-12-03 21:10:00")
    _snap("US", "AAA", "2026-12-04", "BUY (In Position)", "2026-12-04 21:10:00")
    _snap("US", "BBB", "2026-12-04", "SELL (No Position)", "2026-12-04 21:10:00")
    _snap("US", "CCC", "2026-12-04", "BUY (In Position)", "2026-12-04 21:10:00")
    n = P.record("US", ["2026-12-04"], "2026-12-04 21:12:00", "collect")
    assert n == 2, n
    rows = {r["ticker"]: r for r in P.query("US", "2026-12-01", "2026-12-31")}
    assert set(rows) == {"AAA", "BBB"}, rows
    assert rows["AAA"]["direction"] == "BUY" and rows["AAA"]["late"] == 0
    assert rows["BBB"]["direction"] == "SELL" and rows["BBB"]["prev_session"] == "2026-12-03"
    assert rows["AAA"]["next_open"] == "2026-12-07 14:30:00", rows["AAA"]["next_open"]
    print("  ok    on-time BUY and SELL flips recorded; no flip, no row")


def test_a_repaint_cannot_change_the_record():
    _fresh()
    _snap("KR", "005930.KS", "2026-12-02", "SELL (No Position)", "2026-12-02 08:12:00")
    _snap("KR", "005930.KS", "2026-12-03", "BUY (In Position)", "2026-12-03 08:12:00")
    P.record("KR", ["2026-12-03"], "2026-12-03 08:12:00", "collect")
    # a later run re-derives 12-03 differently and the snapshot row is replaced
    # (both days re-derived: 12-02 now long, 12-03 not -- a SELL flip on 12-03)
    _snap("KR", "005930.KS", "2026-12-02", "BUY (In Position)", "2026-12-08 08:12:00")
    _snap("KR", "005930.KS", "2026-12-03", "SELL (No Position)", "2026-12-08 08:12:00")
    assert [f["direction"] for f in P.flips_on("KR", "2026-12-03")] == ["SELL"]
    P.record("KR", ["2026-12-03"], "2026-12-08 08:12:00", "collect")
    rows = P.query("KR", "2026-12-03", "2026-12-03")
    assert len(rows) == 1 and rows[0]["direction"] == "BUY", rows
    assert rows[0]["published_at"] == "2026-12-03 08:12:00" and rows[0]["late"] == 0
    # and a day that was never published as a flip does not appear by itself
    _snap("KR", "005930.KS", "2026-12-04", "BUY (In Position)", "2026-12-08 08:12:00")
    assert P.query("KR", "2026-12-04", "2026-12-04") == []
    print("  ok    insert-only: a re-derived past day keeps its published record")


def test_a_late_session_is_marked_late():
    _fresh()
    _snap("TW", "2330.TW", "2026-12-03", "SELL (No Position)", "2026-12-03 07:30:00")
    _snap("TW", "2330.TW", "2026-12-04", "BUY (In Position)", "2026-12-07 08:00:00")
    # filled Mon 12-07 08:00 UTC; TW Mon open was 01:00 UTC -> late
    P.record("TW", ["2026-12-04"], "2026-12-07 08:00:00", "fill_gaps")
    rows = P.query("TW", "2026-12-01", "2026-12-31")
    assert len(rows) == 1 and rows[0]["late"] == 1 and rows[0]["source"] == "fill_gaps", rows
    assert P.query("TW", "2026-12-01", "2026-12-31", timely_only=True) == []
    print("  ok    a session written after the next open is late; timely_only drops it")


def test_backfill_uses_collected_at():
    _fresh()
    _snap("US", "AAA", "2026-11-27", "SELL (No Position)", "2026-11-27 18:10:00")
    _snap("US", "AAA", "2026-11-30", "BUY (In Position)", "2026-12-01 15:00:00")   # after 12-01 open
    _snap("US", "AAA", "2026-12-01", "SELL (No Position)", "2026-12-01 21:10:00")
    n = P.backfill("US", "2026-11-01")
    rows = P.query("US", "2026-11-01", "2026-12-31")
    assert n == 2 and [r["session"] for r in rows] == ["2026-11-30", "2026-12-01"], rows
    assert rows[0]["late"] == 1 and rows[1]["late"] == 0 and rows[0]["source"] == "backfill"
    print("  ok    backfill stamps each session with its collected_at")


def test_is_long_matches_the_book():
    from scripts.model_portfolio import is_long as book_is_long
    for s in [None, "", "BUY", "BUY (In Position)", "SELL", "SELL (No Position)",
              "HOLD (In Position)", "WAIT (No Position)", "buy", "Strong Buy"]:
        assert P.is_long(s) == book_is_long(s), s
    print("  ok    is_long matches scripts/model_portfolio.is_long")


def main():
    tests = [test_on_time_flips_are_recorded_both_ways,
             test_a_repaint_cannot_change_the_record,
             test_a_late_session_is_marked_late,
             test_backfill_uses_collected_at,
             test_is_long_matches_the_book]
    print("point-in-time flips:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} PIT-FLIPS TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

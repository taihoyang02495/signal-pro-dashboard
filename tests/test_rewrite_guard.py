"""
Tests for lib/rewrite_guard.py — noticing when a stored observation is replaced.

Against SQLite, so the live database is never touched.

The distinction being defended: re-collecting the session currently being
collected is ordinary and must stay quiet, while replacing a value on an
EARLIER session is a point-in-time fault and must be recorded and paged. That
fault is not hypothetical — on 2026-09-24 a re-run replaced the 2026-09-21 US
rows, struck under engine v1, with v2 values, and nothing said so.
"""

import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import rewrite_guard as RG  # noqa: E402


class _Res:
    def __init__(self, rows):
        self.rows = rows


def _sqlite(db):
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


def _setup(stored=()):
    db = os.path.join(tempfile.mkdtemp(), "rg.db")
    RG.execute = _sqlite(db)
    RG.execute("""CREATE TABLE daily_snapshots (date TEXT, ticker TEXT, market TEXT,
                  signal TEXT, best_strategy TEXT, score REAL, close_price REAL,
                  engine_version TEXT)""")
    for row in stored:
        RG.execute("INSERT INTO daily_snapshots VALUES (?,?,?,?,?,?,?,?)", list(row))
    RG.ensure_tables()
    return db


def _snap(date, ticker, **over):
    s = dict(date=date, ticker=ticker, signal="BUY (in position)",
             best_strategy="S1", score=100.0, close_price=50.0, engine_version="v2")
    s.update(over)
    return s


def test_unchanged_values_are_not_a_rewrite():
    _setup([("2026-09-21", "AAA", "US", "BUY (in position)", "S1", 100.0, 50.0, "v2")])
    diffs = RG.check_snapshots("US", [_snap("2026-09-21", "AAA")], current_session="2026-09-21")
    assert diffs == [], f"identical values must not register: {diffs}"
    print("  ok    re-writing identical values is not a rewrite")


def test_same_session_recollection_is_recorded_but_not_past():
    _setup([("2026-09-24", "AAA", "US", "SELL (no position)", "S1", 100.0, 50.0, "v2")])
    diffs = RG.check_snapshots("US", [_snap("2026-09-24", "AAA")], current_session="2026-09-24")
    assert diffs, "a changed value must be seen"
    assert all(d["is_past"] == 0 for d in diffs), \
        "the session being collected is not a past rewrite"
    print("  ok    a same-session re-collection is recorded, not flagged as past")


def test_past_session_rewrite_is_flagged():
    """The real incident: 09-21 rows restruck under a different engine."""
    _setup([("2026-09-21", "AAA", "US", "BUY (in position)", "S7 OBV+MACD", 144.2, 50.0, "v1")])
    diffs = RG.check_snapshots(
        "US", [_snap("2026-09-21", "AAA", best_strategy="S11 VolManaged Mom",
                     score=121.9, engine_version="v2")],
        current_session="2026-09-24")
    fields = {d["field"] for d in diffs}
    assert {"best_strategy", "score", "engine_version"} <= fields, fields
    assert all(d["is_past"] == 1 for d in diffs), "09-21 is not the session being collected"
    stored = RG.execute("SELECT field, old_value, new_value, is_past FROM data_rewrites").rows
    assert len(stored) == len(diffs), "every diff must be recorded, not just counted"
    assert ("engine_version", "v1", "v2", 1) in stored, stored
    print("  ok    a past-session rewrite is flagged and recorded field by field")


def test_float_noise_is_not_a_rewrite():
    _setup([("2026-09-21", "AAA", "US", "BUY (in position)", "S1", 100.000000001, 50.0, "v2")])
    diffs = RG.check_snapshots("US", [_snap("2026-09-21", "AAA", score=100.0)],
                               current_session="2026-09-21")
    assert diffs == [], f"float noise must not page anyone: {diffs}"
    print("  ok    float noise below the rounding threshold is ignored")


def test_new_rows_are_not_rewrites():
    _setup([("2026-09-21", "AAA", "US", "BUY (in position)", "S1", 100.0, 50.0, "v2")])
    diffs = RG.check_snapshots("US", [_snap("2026-09-21", "BBB")], current_session="2026-09-21")
    assert diffs == [], "a ticker with no stored row is an insert, not a rewrite"
    print("  ok    a first-time row is an insert, not a rewrite")


def main():
    tests = [test_unchanged_values_are_not_a_rewrite,
             test_same_session_recollection_is_recorded_but_not_past,
             test_past_session_rewrite_is_flagged,
             test_float_noise_is_not_a_rewrite,
             test_new_rows_are_not_rewrites]
    print("rewrite guard:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} REWRITE-GUARD TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

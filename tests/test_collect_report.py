"""
Tests for lib/collect_report.py — how a collection run reports itself.

Against SQLite, so the live database is never touched.

The case that motivated it (2026-09-27): a run that found every ticker already
stored returned before the heartbeat, so weekends and holidays read as silence
and SILENT_collect stayed open for ordinary reasons. A no-op run must beat; a run
that wrote nothing and had nothing stored must still page; and the reporter must
not be able to break the collector.
"""

import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import alerts as A  # noqa: E402
from lib import collect_report as CR  # noqa: E402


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


def _setup():
    db = os.path.join(tempfile.mkdtemp(), "cr.db")
    A.execute = _sqlite(db)
    A.notify = lambda *a, **k: None
    A.ensure_tables()
    return db


def _beat(market):
    r = A.execute("SELECT rows_written, note FROM pipeline_heartbeat "
                  "WHERE step='collect' AND market=?", [market]).rows
    return r[0] if r else None


def _open(code, market):
    return A.execute("SELECT COUNT(*) FROM alerts WHERE code=? AND market=? "
                     "AND resolved_at IS NULL", [code, market]).rows[0][0]


def test_noop_run_beats():
    """The bug: 'all already collected' used to return with no heartbeat."""
    _setup()
    out = CR.report_run("KR", processed=0, skipped=150, session="2026-09-23")
    assert out == "noop", out
    beat = _beat("KR")
    assert beat is not None, "a no-op run must leave a heartbeat"
    assert beat[0] == 0, f"it wrote nothing, so rows_written is 0: {beat}"
    assert "2026-09-23" in beat[1] and "150" in beat[1], beat
    sess = A.execute("SELECT session FROM pipeline_heartbeat WHERE step='collect' "
                     "AND market='KR'").rows
    assert sess == [("2026-09-23",)], f"the heartbeat names the session it covered: {sess}"
    assert _open("ZERO_PROCESSED", "KR") == 0, "a no-op is not a failure"
    print("  ok    a run with nothing new still reports that it ran")


def test_noop_clears_silence_but_not_a_real_failure():
    """A holiday no-op keeps SILENT_collect quiet, but must not paper over a
    ZERO_PROCESSED raised by an earlier run that actually failed."""
    _setup()
    CR.report_run("TW", processed=0, failed=100)            # a real failure
    assert _open("ZERO_PROCESSED", "TW") == 1
    CR.report_run("TW", processed=0, skipped=100)           # later no-op
    assert _open("ZERO_PROCESSED", "TW") == 1, \
        "only a run that writes may clear ZERO_PROCESSED"
    silent = [s for s in A.stale_steps() if s["step"] == "collect" and s["market"] == "TW"]
    assert not silent, f"a fresh no-op heartbeat must satisfy the silence rule: {silent}"
    CR.report_run("TW", processed=100)
    assert _open("ZERO_PROCESSED", "TW") == 0, "a writing run clears it"
    print("  ok    a no-op beats but cannot clear a real failure; a writing run can")


def test_holiday_no_op_keeps_the_silence_rule_quiet():
    """End to end with the silence rule, on a fixed clock: Tuesday 12:00 UTC, the
    KR run due Monday 07:30 has not reported (the last heartbeat is last week's),
    so collect/KR is silent. On a holiday the collector writes nothing — without
    the no-op beat it would stay silent; with it, the rule is quiet."""
    _setup()
    tue = datetime(2026, 10, 6, 12, 0, tzinfo=timezone.utc)
    A.execute("INSERT INTO pipeline_heartbeat (step, market, last_ok_at, rows_written) "
              "VALUES ('collect','KR','2026-10-01 07:41:00',150)")
    assert any(s["step"] == "collect" and s["market"] == "KR" for s in A.stale_steps(tue)), \
        "precondition: Monday's run is missing"
    real_now = A._now
    A._now = lambda: "2026-10-06 07:45:00"                          # Tuesday's run: a holiday no-op
    try:
        CR.report_run("KR", processed=0, skipped=150, session="2026-10-02")
    finally:
        A._now = real_now
    assert not any(s["step"] == "collect" and s["market"] == "KR" for s in A.stale_steps(tue)), \
        "the holiday no-op run must refresh the heartbeat"
    print("  ok    a holiday no-op keeps the silence rule quiet (fixed clock)")


def test_nothing_stored_and_nothing_written_pages():
    _setup()
    out = CR.report_run("US", processed=0, failed=250)
    assert out == "page", out
    assert _beat("US") is None, "a run that wrote nothing and had nothing stored must not beat"
    assert _open("ZERO_PROCESSED", "US") == 1
    print("  ok    zero processed with nothing stored still pages")


def test_empty_universe_pages():
    """processed=0, skipped=0, failed=0: the universe came back empty."""
    _setup()
    assert CR.report_run("US", processed=0) == "page"
    print("  ok    an empty universe is a failure, not a no-op")


def test_writing_run_beats_with_counts():
    _setup()
    assert CR.report_run("US", processed=249, failed=1, inflections=31) == "heartbeat"
    rows, note = _beat("US")
    assert rows == 249 and "1 failed" in note and "31 inflections" in note, (rows, note)
    print("  ok    a writing run records rows and counts")


def test_reporter_cannot_break_the_collector():
    _setup()
    def boom(*a, **k):
        raise RuntimeError("turso down")
    A.execute = boom
    assert CR.report_run("US", processed=10) == "error"
    assert CR.report_run("US", processed=0, skipped=10) == "error"
    print("  ok    a pager failure is logged, never raised")


def test_unpublished_session_warns_not_pages():
    """2026-09-25: Yahoo had no complete bar for the session yet. The run did its
    job by writing nothing; that is a warning and a heartbeat, not a page."""
    _setup()
    out = CR.report_run("US", processed=0, pending=248, session="2026-09-24")
    assert out == "pending", out
    rows, note = _beat("US")
    assert rows == 0 and "not published" in note and "248" in note, (rows, note)
    assert _open("ZERO_PROCESSED", "US") == 0, "waiting for Yahoo is not a failure"
    sev = A.execute("SELECT severity FROM alerts WHERE code='UNPUBLISHED' AND market='US' "
                    "AND resolved_at IS NULL").rows
    assert sev == [("warn",)], sev
    CR.report_run("US", processed=248, session="2026-09-24")          # the retry writes
    assert _open("UNPUBLISHED", "US") == 0, "the run that writes the session clears it"
    print("  ok    an unpublished session warns and beats; the writing retry clears it")


def test_pending_does_not_mask_a_failure():
    """Pending tickers plus failures and nothing written is still only a
    warning — but a run with failures and NO pending tickers pages as before."""
    _setup()
    assert CR.report_run("KR", processed=0, failed=3, pending=147) == "pending"
    assert CR.report_run("TW", processed=0, failed=100, pending=0) == "page"
    print("  ok    pending only softens a run that was actually waiting on Yahoo")


def main():
    tests = [test_noop_run_beats,
             test_noop_clears_silence_but_not_a_real_failure,
             test_holiday_no_op_keeps_the_silence_rule_quiet,
             test_nothing_stored_and_nothing_written_pages,
             test_empty_universe_pages,
             test_writing_run_beats_with_counts,
             test_reporter_cannot_break_the_collector,
             test_unpublished_session_warns_not_pages,
             test_pending_does_not_mask_a_failure]
    print("collect report:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} COLLECT-REPORT TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

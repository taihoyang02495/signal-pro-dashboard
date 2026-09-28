"""
Tests for scripts/actions_usage.py — hosted Actions minutes and the research
budget gate. A fake GitHub API and SQLite behind the Turso HTTP layer; no network.

What they defend:
  * minutes are counted the way GitHub bills them: per hosted job, rounded up,
    OS multiplier; self-hosted and never-started jobs are free;
  * a sync fetches only runs it has not stored, and never an unfinished one;
  * the gate refuses a research run whose worst case would eat into the minutes
    kept for production, and the level warns at 75% and pages at 95%.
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
from scripts import actions_usage as U  # noqa: E402


def _job(start, end, labels=("ubuntu-latest",), runner="GitHub Actions 3"):
    return {"started_at": start, "completed_at": end, "labels": list(labels), "runner_name": runner}


class FakeGitHub:
    def __init__(self, runs):
        self.runs, self.job_calls = runs, []

    def __call__(self, path, token):
        if "/jobs" in path:
            rid = int(path.split("/runs/")[1].split("/")[0])
            self.job_calls.append(rid)
            return {"jobs": self.runs[rid]["jobs"]}
        return {"workflow_runs": [dict(id=rid, name=r["name"], created_at=r["created_at"],
                                       status=r.get("status", "completed"), conclusion="success")
                                  for rid, r in self.runs.items()]}


def _fresh():
    sqlite_turso.attach(T)
    A.notify = lambda *a, **k: None
    A.ensure_tables()


def test_minutes_are_counted_as_billed():
    assert U.job_minutes(_job("2026-09-10T00:00:00Z", "2026-09-10T00:01:01Z")) == 2, "rounded up per job"
    assert U.job_minutes(_job("2026-09-10T00:00:00Z", "2026-09-10T00:00:05Z")) == 1
    assert U.job_minutes(_job("2026-09-10T00:00:00Z", "2026-09-10T00:03:00Z",
                              labels=("self-hosted", "macOS", "macos-local"), runner="ty-mac")) == 0
    assert U.job_minutes(_job(None, None, runner=None)) == 0, "a job the billing block never started"
    assert U.job_minutes(_job("2026-09-10T00:00:00Z", "2026-09-10T00:02:00Z", labels=("macos-14",))) == 20
    print("  ok    per hosted job, rounded up, OS multiplier; self-hosted and unstarted are free")


def test_sync_fetches_only_new_finished_runs():
    _fresh()
    gh = FakeGitHub({
        1: dict(name="Collect US", created_at="2026-09-02T21:07:00Z",
                jobs=[_job("2026-09-02T21:08:00Z", "2026-09-02T21:10:30Z")]),
        2: dict(name="KR backfill", created_at="2026-09-03T01:00:00Z",
                jobs=[_job("2026-09-03T01:00:00Z", "2026-09-03T06:30:00Z")] * 4),
        3: dict(name="Engine tests", created_at="2026-09-03T02:00:00Z", status="in_progress", jobs=[]),
    })
    assert U.sync("o/r", "t", "2026-09-01", get=gh) == 2
    assert U.used_since("2026-09-01T00:00:00Z") == 3 + 4 * 330
    gh.job_calls.clear()
    assert U.sync("o/r", "t", "2026-09-01", get=gh) == 0 and gh.job_calls == [], \
        "stored runs are not fetched again"
    print("  ok    a sync stores each finished run once and skips unfinished ones")


def test_cycle_start():
    assert U.cycle_start(datetime(2026, 9, 28, 4, tzinfo=timezone.utc)).date().isoformat() == "2026-09-01"
    assert U.cycle_start(datetime(2026, 1, 5, tzinfo=timezone.utc), day=16).date().isoformat() == "2025-12-16"
    print("  ok    the cycle starts on its day, rolling back across a year end")


def _used(minutes):
    T.execute("INSERT INTO actions_usage VALUES (?,?,?,?,?,?)",
              [len(T.execute("SELECT * FROM actions_usage").rows) + 1000, "x",
               "2026-10-02T00:00:00Z", minutes, 1, "success"])


def test_gate_keeps_production_reserve():
    _fresh(); U.ensure_table()
    now = datetime(2026, 10, 10, tzinfo=timezone.utc)
    _used(1000)
    ok, msg = U.gate(350, now)
    assert ok, msg                                   # 1000 + 350 <= 2000 - 500
    _used(300)
    ok, msg = U.gate(350, now)
    assert not ok and "500 kept for production" in msg, msg
    print("  ok    a research run is refused when its worst case reaches production's reserve")


def test_quota_level_warns_then_pages():
    _fresh(); U.ensure_table()
    now = datetime(2026, 10, 10, tzinfo=timezone.utc)
    _used(1600)
    U.report_level(U.status(now))
    open_ = lambda: sorted((r[0], r[1]) for r in A.execute(
        "SELECT code, severity FROM alerts WHERE resolved_at IS NULL").rows)
    assert open_() == [("QUOTA_75", "warn")], open_()
    _used(350)
    U.report_level(U.status(now))
    assert open_() == [("QUOTA_75", "warn"), ("QUOTA_95", "page")], open_()
    U.report_level(dict(U.status(now), used=100, share=0.05))   # the new cycle
    assert open_() == [], open_()
    print("  ok    75% warns, 95% pages (its own alert), a fresh cycle clears both")


def main():
    tests = [test_minutes_are_counted_as_billed, test_sync_fetches_only_new_finished_runs,
             test_cycle_start, test_gate_keeps_production_reserve,
             test_quota_level_warns_then_pages]
    print("actions usage:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} ACTIONS-USAGE TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

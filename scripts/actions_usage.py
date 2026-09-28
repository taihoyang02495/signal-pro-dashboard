#!/usr/bin/env python3
"""
actions_usage.py — GitHub-hosted Actions minutes this billing cycle, and a
budget gate that keeps research from spending production's minutes.

The private repo gets GitHub Free's included minutes; on 2026-09-16 research
workloads (a KR alt-data backfill, bake-offs, engine tests on every push) used
them up and every hosted job — the collectors, the watchdog, the screening
handoff — stopped until the monthly reset. Nothing measured the spend, so the
block was the first sign.

Minutes are counted the way GitHub bills them (the billing API needs a token
scope we do not have): per job on a GitHub-hosted runner, wall-clock rounded up
to the whole minute, times the OS multiplier (Linux 1, Windows 2, macOS 10).
Self-hosted jobs are free and not counted; a job that never started (the
billing block) is 0. Completed runs are stored in Turso (actions_usage), so a
sync only fetches runs it has not seen.

  python3 scripts/actions_usage.py --sync                 # store new runs, alert on the level
  python3 scripts/actions_usage.py --report [--since D]   # minutes per month and workflow
  python3 scripts/actions_usage.py --gate 350             # exit 1 unless 350 more minutes
                                                          # leave the production reserve intact

Token: GITHUB_TOKEN (needs actions: read) or GH_TOKEN; repo: GITHUB_REPOSITORY.
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib.turso_db import execute, execute_batch  # noqa: E402

ALLOWANCE = int(os.environ.get("ACTIONS_ALLOWANCE_MIN", "2000"))   # GitHub Free, private repos
# What production (collectors, watchdog, freshness, purge, audit, tests) needs
# for the rest of a cycle, measured at ~300-400 min/month in Aug-Sep 2026.
RESERVE = int(os.environ.get("ACTIONS_RESERVE_MIN", "500"))
CYCLE_DAY = int(os.environ.get("ACTIONS_CYCLE_DAY", "1"))           # see cycle_start()
MULTIPLIER = {"linux": 1, "ubuntu": 1, "windows": 2, "macos": 10}
API = "https://api.github.com"


def _get(path: str, token: str):
    req = urllib.request.Request(API + path, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "signal-pro-actions-usage"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _ts(s: str | None) -> datetime | None:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if s else None


def job_minutes(job: dict) -> int:
    """Billable minutes of one job: 0 on a self-hosted runner or if it never ran."""
    labels = [l.lower() for l in job.get("labels") or []]
    if "self-hosted" in labels:
        return 0
    start, end = _ts(job.get("started_at")), _ts(job.get("completed_at"))
    if not start or not end or end <= start or not job.get("runner_name"):
        return 0
    mult = next((v for k, v in MULTIPLIER.items() if any(l.startswith(k) for l in labels)), 1)
    return math.ceil((end - start).total_seconds() / 60) * mult


def cycle_start(now: datetime, day: int = CYCLE_DAY) -> datetime:
    """Start of the current billing cycle. Default: the 1st of the month (UTC).
    Inferred, not read from billing: the hosted jobs stopped on 09-16 after
    ~2,000 counted minutes since 09-01 and ~370 in all of August."""
    start = now.replace(day=day, hour=0, minute=0, second=0, microsecond=0)
    if now < start:
        month, year = (start.month - 1 or 12), start.year - (start.month == 1)
        start = start.replace(year=year, month=month)
    return start


def ensure_table() -> None:
    execute("""CREATE TABLE IF NOT EXISTS actions_usage (
                 run_id INTEGER PRIMARY KEY, workflow TEXT, created_at TEXT,
                 billable_min INTEGER NOT NULL, hosted_jobs INTEGER, conclusion TEXT)""")


def sync(repo: str, token: str, since: str, get=_get) -> int:
    """Store every completed run created since `since` that is not stored yet.
    Returns how many were added."""
    ensure_table()
    known = {r[0] for r in execute("SELECT run_id FROM actions_usage WHERE created_at >= ?",
                                   [since]).rows}
    rows, page = [], 1
    while True:
        data = get(f"/repos/{repo}/actions/runs?created=%3E%3D{since}&per_page=100&page={page}", token)
        runs = data.get("workflow_runs", [])
        for run in runs:
            if run["id"] in known or run.get("status") != "completed":
                continue
            jobs = get(f"/repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100", token).get("jobs", [])
            mins = [job_minutes(j) for j in jobs]
            rows.append((run["id"], run.get("name"), run["created_at"], sum(mins),
                         sum(1 for m in mins if m), run.get("conclusion")))
        if len(runs) < 100:
            break
        page += 1
    if rows:
        execute_batch([("INSERT OR IGNORE INTO actions_usage VALUES (?,?,?,?,?,?)", list(r))
                       for r in rows])
    return len(rows)


def used_since(since: str) -> int:
    ensure_table()
    r = execute("SELECT COALESCE(SUM(billable_min), 0) FROM actions_usage WHERE created_at >= ?",
                [since])
    return int(r.rows[0][0])


def status(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    start = cycle_start(now)
    used = used_since(start.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return dict(cycle_start=start.strftime("%Y-%m-%d"), used=used, allowance=ALLOWANCE,
                reserve=RESERVE, share=used / ALLOWANCE if ALLOWANCE else 0.0)


def gate(need: int, now: datetime | None = None) -> tuple[bool, str]:
    """May a job that could use `need` hosted minutes run now?"""
    s = status(now)
    room = s["allowance"] - s["reserve"] - s["used"]
    msg = (f"hosted minutes since {s['cycle_start']}: {s['used']} of {s['allowance']}; "
           f"{s['reserve']} kept for production; this job may use up to {need}")
    return need <= room, msg


def report_level(s: dict) -> None:
    """Warn at 75% of the allowance, page at 95%. Two codes, because an open
    alert keeps its severity: the page must be its own alert."""
    from lib.alerts import raise_alert, resolve_alert
    msg = (f"GitHub-hosted Actions: {s['used']} of {s['allowance']} minutes used since "
           f"{s['cycle_start']} — at the allowance every hosted job stops until the reset")
    for code, level, sev in (("QUOTA_75", 0.75, "warn"), ("QUOTA_95", 0.95, "page")):
        if s["share"] >= level:
            raise_alert("actions", code, message=msg, severity=sev, context=s)
        else:
            resolve_alert("actions", code)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--sync", action="store_true")
    g.add_argument("--report", action="store_true")
    g.add_argument("--gate", type=int, metavar="MINUTES")
    ap.add_argument("--since", help="report from this date (default: the cycle start)")
    a = ap.parse_args(argv)
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY", "taihoyang02495/signal-pro-dashboard")
    now = datetime.now(timezone.utc)

    if a.gate is not None:
        if token:
            try:
                sync(repo, token, cycle_start(now).strftime("%Y-%m-%d"))
            except Exception as e:                  # noqa: BLE001 — judge on what is stored
                print(f"actions_usage: sync failed ({e}); judging on stored runs")
        ok, msg = gate(a.gate, now)
        print(("OK — " if ok else "REFUSED — ") + msg)
        return 0 if ok else 1

    if not token:
        print("actions_usage: no GITHUB_TOKEN / GH_TOKEN — nothing synced")
        return 0
    since = a.since or cycle_start(now).strftime("%Y-%m-%d")
    added = sync(repo, token, since)

    if a.report:
        rows = execute("SELECT substr(created_at,1,7), workflow, SUM(billable_min), COUNT(*) "
                       "FROM actions_usage WHERE created_at >= ? GROUP BY 1, 2 ORDER BY 1, 3 DESC",
                       [since]).rows
        by_month = defaultdict(list)
        for month, wf, mins, n in rows:
            by_month[month].append((wf, int(mins), n))
        for month, items in by_month.items():
            print(f"{month}: {sum(m for _, m, _ in items)} hosted minutes")
            for wf, mins, n in items:
                if mins:
                    print(f"    {mins:6d}  {wf} ({n} runs)")
        return 0

    s = status(now)
    print(f"actions_usage: +{added} runs; {s['used']} of {s['allowance']} hosted minutes "
          f"since {s['cycle_start']} ({s['share']:.0%})")
    try:
        report_level(s)
    except Exception as e:                          # noqa: BLE001
        print(f"actions_usage: alert store unavailable: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

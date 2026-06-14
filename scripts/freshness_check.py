#!/usr/bin/env python3
"""
Data-freshness dead-man's-switch. Verifies each market's daily_snapshots are
recent and complete; exits 1 (→ GitHub Action fails → failure email) if any
market has gone stale or thin. Catches the silent-outage case where collectors
stop writing but their own runs look green.

Weekend/holiday safe: "stale" = latest snapshot date older than MAX_AGE_DAYS
calendar days (default 4, spanning a Fri→Mon weekend + one holiday).
"""

from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib.turso_db import execute  # noqa: E402

MARKETS = ["US", "KR", "TW"]
MAX_AGE_DAYS = int(os.environ.get("FRESHNESS_MAX_AGE_DAYS", "4"))
MIN_COUNT = int(os.environ.get("FRESHNESS_MIN_COUNT", "80"))


def main() -> int:
    today = date.today()
    problems = []
    for m in MARKETS:
        try:
            r = execute(
                "SELECT MAX(date) FROM daily_snapshots WHERE market = ?", [m])
            latest = r.rows[0][0] if r.rows and r.rows[0][0] else None
            if latest is None:
                problems.append(f"{m}: NO snapshots at all")
                continue
            cnt = execute(
                "SELECT COUNT(*) FROM daily_snapshots WHERE market = ? AND date = ?",
                [m, latest]).rows[0][0]
            age = (today - datetime.strptime(latest, "%Y-%m-%d").date()).days
            status = "ok"
            if age > MAX_AGE_DAYS:
                problems.append(f"{m}: STALE — latest {latest} is {age}d old (> {MAX_AGE_DAYS})")
                status = "STALE"
            elif cnt < MIN_COUNT:
                problems.append(f"{m}: THIN — only {cnt} rows on {latest} (< {MIN_COUNT})")
                status = "THIN"
            print(f"  {m}: latest {latest} ({age}d old), {cnt} rows — {status}")
        except Exception as e:
            problems.append(f"{m}: query error — {e}")
    if problems:
        print("\nFRESHNESS CHECK FAILED:")
        for p in problems:
            print(f"  ✗ {p}")
        return 1
    print("\nAll markets fresh ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())

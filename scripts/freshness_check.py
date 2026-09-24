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
# daily_bars is a shadow table written by a continue-on-error step, so a
# silent producer failure would otherwise surface only in a weekly scorecard.
# One extra day of slack over the snapshot rule: a single transient yfinance
# failure should not page anyone, two consecutive ones should.
BARS_MAX_AGE_DAYS = int(os.environ.get("FRESHNESS_BARS_MAX_AGE_DAYS", str(MAX_AGE_DAYS + 1)))
BARS_MIN_COUNT = int(os.environ.get("FRESHNESS_BARS_MIN_COUNT", "60"))
KR_ALT_MIN_COUNT = int(os.environ.get("FRESHNESS_KR_ALT_MIN_COUNT", "300"))
# The kr_* feed is appended by one step of collect-kr, so it goes stale whenever
# that collector is down — as it is while Actions is billing-blocked (quota
# resets 2026-10-01). A dead man's switch that is red every six hours for a
# known reason trains everyone to ignore it, so the kr_* rules can be paused
# until a date. Self-expiring on purpose: set the date, and the check comes back
# by itself whether or not anyone remembers. Empty = never paused.
KR_ALT_PAUSED_UNTIL = os.environ.get("FRESHNESS_KR_ALT_PAUSED_UNTIL", "").strip()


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
    print("daily_bars (shadow, point-in-time OHLCV):")
    for m in MARKETS:
        try:
            r = execute("SELECT MAX(date) FROM daily_bars WHERE market = ?", [m])
            latest = r.rows[0][0] if r.rows and r.rows[0][0] else None
            if latest is None:
                # Not an error before the first write; visible, not fatal.
                print(f"  {m}: no bars yet")
                continue
            cnt = execute(
                "SELECT COUNT(*) FROM daily_bars WHERE market = ? AND date = ?",
                [m, latest]).rows[0][0]
            age = (today - datetime.strptime(latest, "%Y-%m-%d").date()).days
            status = "ok"
            if age > BARS_MAX_AGE_DAYS:
                problems.append(f"{m} bars: STALE — latest {latest} is {age}d old (> {BARS_MAX_AGE_DAYS})")
                status = "STALE"
            elif cnt < BARS_MIN_COUNT:
                problems.append(f"{m} bars: THIN — only {cnt} rows on {latest} (< {BARS_MIN_COUNT})")
                status = "THIN"
            print(f"  {m}: latest {latest} ({age}d old), {cnt} rows — {status}")
        except Exception as e:
            problems.append(f"{m} bars: query error — {e}")

    kr_alt_paused = False
    if KR_ALT_PAUSED_UNTIL:
        try:
            kr_alt_paused = today < datetime.strptime(KR_ALT_PAUSED_UNTIL, "%Y-%m-%d").date()
        except ValueError:
            problems.append(f"FRESHNESS_KR_ALT_PAUSED_UNTIL is not YYYY-MM-DD: {KR_ALT_PAUSED_UNTIL!r}")

    header = "kr_* (shadow, point-in-time KRX cross-sections)"
    print(f"{header} — REPORTED ONLY until {KR_ALT_PAUSED_UNTIL}:"
          if kr_alt_paused else f"{header}:")
    for table in ("kr_ohlcv", "kr_flows", "kr_mcap", "kr_fundamentals_daily"):
        try:
            r = execute(f"SELECT MAX(date) FROM {table}")
            latest = r.rows[0][0] if r.rows and r.rows[0][0] else None
            if latest is None:
                print(f"  {table}: no rows yet")
                continue
            cnt = execute(f"SELECT COUNT(*) FROM {table} WHERE date = ?", [latest]).rows[0][0]
            age = (today - datetime.strptime(latest, "%Y-%m-%d").date()).days
            status = "ok"
            if age > BARS_MAX_AGE_DAYS:
                status = "STALE"
                if not kr_alt_paused:
                    problems.append(f"{table}: STALE — latest {latest} is {age}d old (> {BARS_MAX_AGE_DAYS})")
            elif cnt < KR_ALT_MIN_COUNT:
                status = "THIN"
                if not kr_alt_paused:
                    problems.append(f"{table}: THIN — only {cnt} rows on {latest} (< {KR_ALT_MIN_COUNT})")
            print(f"  {table}: latest {latest} ({age}d old), {cnt} rows — {status}"
                  + ("  [paused]" if kr_alt_paused and status != "ok" else ""))
        except Exception as e:
            # A query error is a real fault (missing table, broken DB), not the
            # known-offline producer the pause covers, so it always pages.
            problems.append(f"{table}: query error — {e}")

    if problems:
        print("\nFRESHNESS CHECK FAILED:")
        for p in problems:
            print(f"  ✗ {p}")
        return 1
    print("\nAll markets fresh ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())

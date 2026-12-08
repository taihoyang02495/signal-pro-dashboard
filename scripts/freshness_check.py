#!/usr/bin/env python3
"""
Data-freshness dead-man's-switch. Verifies each market's daily_snapshots are
recent and complete; exits 1 (→ GitHub Action fails → failure email) if any
market has gone stale or thin. Catches the silent-outage case where collectors
stop writing but their own runs look green.

Weekend/holiday safe: "stale" = latest snapshot date older than MAX_AGE_DAYS
calendar days (default 4, spanning a Fri→Mon weekend + one holiday) — unless
the collector, which knows the exchange calendar, ran on time and found that
same date to be the latest closed session (a long holiday: KR Chuseok
2026-09-24..26 paged "5d old" on 09-27 with the data fully current).
"""

from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib.turso_db import execute  # noqa: E402


def _EXPECTED_ITEMS():
    from lib.alerts import EXPECTED
    return EXPECTED.items()

MARKETS = ["US", "KR", "TW"]
MAX_AGE_DAYS = int(os.environ.get("FRESHNESS_MAX_AGE_DAYS", "4"))
MIN_COUNT = int(os.environ.get("FRESHNESS_MIN_COUNT", "80"))
# daily_bars (xsection) and the kr_* feed (kr_altdata) were retired from the
# collect jobs 2026-12-08 (Actions minutes); they are no longer checked here.
# Same self-expiring pause for heartbeats of steps that can only run in the
# cloud. Empty = never paused.
HEARTBEAT_PAUSED_UNTIL = os.environ.get("FRESHNESS_HEARTBEAT_PAUSED_UNTIL", "").strip()


# How long a collector may wait on a session with no bar before old data is
# stale again. A close Yahoo is late with shows up within a day; an exchange
# holiday the calendar lacks is replaced by the next real session within a day.
WAITING_MAX_H = float(os.environ.get("FRESHNESS_WAITING_MAX_H", "30"))


def collector_covers(market: str, latest: str, now=None) -> str | None:
    """Why `latest` is current although it is old, or None.

    The collector records the session each run was about (the latest session
    that had closed, per the exchange calendar). If it is not silent:
      * and that session IS `latest`, the exchange has not traded since
        (a holiday the calendar knows — KR Chuseok 2026-09-24..26);
      * and it is a NEWER session for which no ticker had a bar yet — its open
        UNPUBLISHED alert says so — the collector is waiting: on a close Yahoo
        has not published, or on a day the exchange was closed but the calendar
        says otherwise (TWSE 2026-09-28, Teachers' Day). That counts as current
        for WAITING_MAX_H after the wait began, then pages as stale, so a feed
        stuck on a close that never comes is still caught."""
    try:
        from datetime import timezone
        from lib.alerts import stale_steps
        r = execute("SELECT last_ok_at, session FROM pipeline_heartbeat "
                    "WHERE step='collect' AND market=?", [market])
        if not r.rows or not r.rows[0][1]:
            return None
        beat, session = r.rows[0]
        if any(s["step"] == "collect" and s["market"] == market for s in stale_steps(now)):
            return None
        if session == latest:
            return (f"exchange closed since — the collector's run at {beat} UTC "
                    f"found {latest} to be the latest session")
        if session > latest:
            w = execute("SELECT opened_at FROM alerts WHERE source='collect' AND code='UNPUBLISHED' "
                        "AND market=? AND resolved_at IS NULL", [market]).rows
            if w:
                since = datetime.strptime(w[0][0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                waited = ((now or datetime.now(timezone.utc)) - since).total_seconds() / 3600
                if waited <= WAITING_MAX_H:
                    return (f"waiting — no ticker has a bar for {session} yet (unpublished close "
                            f"or exchange holiday), {waited:.0f}h of {WAITING_MAX_H:.0f}h")
        return None
    except Exception:
        return None


def main(now=None) -> int:
    today = now.date() if now else date.today()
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
            covered = collector_covers(m, latest, now) if age > MAX_AGE_DAYS else None
            if covered:
                status = f"ok ({covered})"
            elif age > MAX_AGE_DAYS:
                problems.append(f"{m}: STALE — latest {latest} is {age}d old (> {MAX_AGE_DAYS})")
                status = "STALE"
            elif cnt < MIN_COUNT:
                problems.append(f"{m}: THIN — only {cnt} rows on {latest} (< {MIN_COUNT})")
                status = "THIN"
            print(f"  {m}: latest {latest} ({age}d old), {cnt} rows — {status}")
        except Exception as e:
            problems.append(f"{m}: query error — {e}")
    # ── silence, not just staleness ──────────────────────────────────────
    # A rule about old DATA cannot fire for a producer that never produced:
    # daily_bars has been empty since it shipped and this check skips it with
    # "no rows yet". Heartbeats invert that — a step that has not reported
    # within its window is a problem whether or not a row ever existed.
    # Steps that only ride the cloud collect jobs may be paused (reported, not
    # paged) while Actions is blocked. xsection and kr_altdata, the two such
    # steps, were retired 2026-12-08, so the set is empty for now.
    CLOUD_ONLY = set()
    hb_paused = False
    if HEARTBEAT_PAUSED_UNTIL:
        try:
            hb_paused = today < datetime.strptime(HEARTBEAT_PAUSED_UNTIL, "%Y-%m-%d").date()
        except ValueError:
            problems.append(f"FRESHNESS_HEARTBEAT_PAUSED_UNTIL is not YYYY-MM-DD: {HEARTBEAT_PAUSED_UNTIL!r}")

    print("\npipeline heartbeats"
          + (f" — cloud-only steps REPORTED ONLY until {HEARTBEAT_PAUSED_UNTIL}:" if hb_paused else ":"))
    silent = []
    try:
        from lib.alerts import (ensure_tables, heartbeat, open_alerts,
                                raise_alert, resolve_alert, stale_steps)
        ensure_tables()
        silent = stale_steps(now)
        for s in silent:
            where = f"{s['step']}/{s['market']}"
            if s["missing"]:
                msg = f"{where}: has NEVER reported (limit {s['limit_h']}h)"
            else:
                msg = (f"{where}: silent for {s['age_h']}h (limit {s['limit_h']}h), "
                       f"last wrote {s['rows']} rows")
            paused = hb_paused and s["step"] in CLOUD_ONLY
            print(f"  ✗ {msg}" + ("  [paused]" if paused else ""))
            if not paused:
                problems.append(msg)
        for step, (_, markets) in _EXPECTED_ITEMS():
            for mk in markets:
                if not any(x["step"] == step and x["market"] == mk for x in silent):
                    resolve_alert("heartbeat", f"SILENT_{step}", mk)
        if not silent:
            print("  all configured steps reported within their window")
    except Exception as e:
        problems.append(f"heartbeat check failed: {e}")
        print(f"  ✗ heartbeat check failed: {e}")

    # ── record state, then report ────────────────────────────────────────
    # A paused step is still WRITTEN to the alert store: the daily digest should
    # show it, the pager should not fire for it.
    try:
        for s in silent:
            raise_alert("heartbeat", f"SILENT_{s['step']}", market=s["market"],
                        severity="warn" if (hb_paused and s["step"] in CLOUD_ONLY) else "page",
                        message=(f"{s['step']}/{s['market']} "
                                 + ("never reported" if s["missing"]
                                    else f"silent {s['age_h']}h")),
                        context=s)
        if problems:
            raise_alert("freshness", "CHECK_FAILED",
                        message="; ".join(problems)[:400],
                        context={"n": len(problems)})
        else:
            resolve_alert("freshness", "CHECK_FAILED")
        heartbeat("freshness", "-", rows=len(problems),
                  note="clean" if not problems else "problems recorded")
    except Exception as e:
        print(f"  (alert store unavailable: {e})")

    if problems:
        print("\nFRESHNESS CHECK FAILED:")
        for p in problems:
            print(f"  ✗ {p}")
        return 1
    print("\nAll markets fresh ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())

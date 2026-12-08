#!/usr/bin/env python3
"""launchd.py install|uninstall|status — the Mac schedule that stands in for the
GitHub Actions crons while Actions is billing-blocked.

Times are written in UTC below (same reasoning as the workflows) and converted to
the Mac's local time zone when the plists are written: launchd's
StartCalendarInterval is local time. Re-run `install` after a time-zone change.

Extra fires replace watchdog.yml: each market runs three times; the collector's
skip-gate and closed-session rule make a repeat a no-op once the session is in.
If the Mac is asleep at a fire time, launchd runs the job once on wake.

Labels are com.signalpro.local.* so they never collide with the older Mac jobs
(com.signalpro.model-portfolio etc.); `status` lists both.
"""
import datetime as dt
import os
import plistlib
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
AGENTS = Path.home() / "Library" / "LaunchAgents"
LOGS = Path.home() / "Library" / "Logs" / "signalpro"
PREFIX = "com.signalpro.local."

MON_FRI = [1, 2, 3, 4, 5]          # UTC weekdays, cron numbering (0=Sun)
TUE_SAT = [2, 3, 4, 5, 6]
# job -> (script args, [(utc weekdays, hh, mm), ...])
JOBS = {
    # US close 21:00 UTC (EST); Yahoo posts the daily bars ~4-6 h later.
    "us": (["run_market.sh", "US"], [(MON_FRI, 21, 37), (TUE_SAT, 0, 37), (TUE_SAT, 3, 37)]),
    # TW close 05:30 UTC, KR 06:30 UTC. All runs before Seoul/Taipei midnight
    # (15:00/16:00 UTC): after it Yahoo has no bar for the closed session until ~00:00 UTC.
    "tw": (["run_market.sh", "TW"], [(MON_FRI, 8, 5), (MON_FRI, 10, 35), (MON_FRI, 13, 5)]),
    "kr": (["run_market.sh", "KR"], [(MON_FRI, 8, 20), (MON_FRI, 10, 50), (MON_FRI, 13, 20)]),
    # cmp-book.yml: 09:23 and 23:47 UTC; one more after the late US bars.
    "cmp": (["run_cmp.sh"], [(MON_FRI, 9, 53), (MON_FRI, 13, 53), (TUE_SAT, 1, 7), (TUE_SAT, 4, 37)]),
    # Hourly book backup at :20 UTC-minute (replaces com.signalpro.model-portfolio).
    "book": (["run_book.sh"], [(list(range(7)), h, 20) for h in range(24)]),
    # freshness-check.yml: every 6 h.
    "freshness": (["run_freshness.sh"], [(list(range(7)), h, 17) for h in (0, 6, 12, 18)]),
}


def to_local(weekdays, hh, mm):
    """UTC (cron weekday, hh, mm) -> local launchd dicts (Weekday 0=Sun)."""
    out = []
    tz = dt.datetime.now().astimezone().tzinfo
    base = dt.date(2026, 12, 6)  # a Sunday (cron 0)
    for wd in weekdays:
        u = dt.datetime.combine(base + dt.timedelta(days=wd), dt.time(hh, mm), dt.timezone.utc)
        loc = u.astimezone(tz)
        out.append({"Weekday": (loc.weekday() + 1) % 7, "Hour": loc.hour, "Minute": loc.minute})
    return out


def plist(job, args, times):
    cal = [d for t in times for d in to_local(*t)]
    return {
        "Label": PREFIX + job,
        # caffeinate -i: the Mac idle-sleeps after 1 min; keep it awake while a run is going.
        "ProgramArguments": ["/usr/bin/caffeinate", "-i", "/bin/bash", str(HERE / args[0]), *args[1:]],
        "WorkingDirectory": str(REPO),
        "StartCalendarInterval": cal,
        "StandardOutPath": str(LOGS / f"{job}.log"),
        "StandardErrorPath": str(LOGS / f"{job}.log"),
        "EnvironmentVariables": {"PATH": "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
        "ProcessType": "Background",
    }


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def install(only=None):
    LOGS.mkdir(parents=True, exist_ok=True)
    AGENTS.mkdir(parents=True, exist_ok=True)
    uid = os.getuid()
    for job, (args, times) in JOBS.items():
        if only and job not in only:
            continue
        path = AGENTS / f"{PREFIX}{job}.plist"
        sh("launchctl", "bootout", f"gui/{uid}", str(path))
        with open(path, "wb") as fh:
            plistlib.dump(plist(job, args, times), fh)
        r = sh("launchctl", "bootstrap", f"gui/{uid}", str(path))
        local = ", ".join(f"wd{d['Weekday']} {d['Hour']:02d}:{d['Minute']:02d}" for d in plist(job, args, times)["StartCalendarInterval"][:3])
        print(f"{job:10s} {'loaded' if r.returncode == 0 else 'LOAD FAILED: ' + r.stderr.strip()}  (local: {local} ...)")


def uninstall():
    uid = os.getuid()
    for job in JOBS:
        path = AGENTS / f"{PREFIX}{job}.plist"
        if path.exists():
            sh("launchctl", "bootout", f"gui/{uid}", str(path))
            path.unlink()
            print(f"removed {path.name}")


def status():
    r = sh("launchctl", "list")
    for line in r.stdout.splitlines():
        if "signalpro" in line or "screening" in line:
            print(line)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    {"install": lambda: install(sys.argv[2:] or None), "uninstall": uninstall, "status": status}[cmd]()

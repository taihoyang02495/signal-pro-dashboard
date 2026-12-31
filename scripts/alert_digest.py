#!/usr/bin/env python3
"""
alert_digest.py — the daily state of the pipeline, in one screen.

State, not events. GitHub emailed a workflow failure every six hours from
2026-09-16 and nothing happened for six days, because a stream of identical
events is indistinguishable from noise. This prints what is open now, what
changed since yesterday, and when each step last said it ran — so a quiet
pipeline looks quiet on the page instead of looking like nothing.

  python3 scripts/alert_digest.py            # text, for mail or a terminal
  python3 scripts/alert_digest.py --json     # same content, machine-readable

Exit code is 0 unless something is open at `page` severity, so a caller can
branch on it.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib.alerts import EXPECTED, ensure_tables, heartbeats, open_alerts, stale_steps  # noqa: E402
from lib.rewrite_guard import recent as recent_rewrites  # noqa: E402
from lib.turso_db import execute  # noqa: E402

MARKETS = ("US", "KR", "TW")
ENV_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "research", "data", ".env.turso")


def load_env(path: str = ENV_FILE) -> None:
    """Read NAME=value lines from the gitignored dotfile into os.environ.

    Replaces `set -a && . research/data/.env.turso` in the scheduled task: Claude
    Code cannot pre-approve `set -a`, so every unattended run stopped there.
    As with that command, the file wins over a value already set. No file
    (CI, cloud): nothing happens. Never prints a value.
    """
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8-sig") as fh:
        for line in fh:
            m = re.match(r"\s*(?:export\s+)?([A-Za-z_]\w*)=(.*)", line)
            if not m:
                continue
            value = m.group(2).strip()
            if value[:1] in ("'", '"') and value.find(value[0], 1) > 0:
                value = value[1:value.find(value[0], 1)]
            else:
                value = re.split(r"(?:^|\s)#", value, maxsplit=1)[0].strip()
            os.environ[m.group(1)] = value


def _age_h(ts: str, now: datetime) -> float | None:
    try:
        return (now - datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
                .replace(tzinfo=timezone.utc)).total_seconds() / 3600
    except (ValueError, TypeError):
        return None


def collect(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    ensure_tables()
    alerts = open_alerts()
    hb = {(h["step"], h["market"]): h for h in heartbeats()}

    silent = {(x["step"], x["market"]) for x in stale_steps(now)}
    steps = []
    for step, (limit, markets) in EXPECTED.items():
        for market in markets:
            h = hb.get((step, market))
            steps.append(dict(step=step, market=market, limit_h=limit,
                              last_ok=h["last_ok_at"] if h else None,
                              rows=h["rows"] if h else None,
                              age_h=_age_h(h["last_ok_at"], now) if h else None,
                              silent=(step, market) in silent))

    data = []
    for m in MARKETS:
        r = execute("SELECT MAX(date), COUNT(*) FROM daily_snapshots WHERE market=? "
                    "AND date=(SELECT MAX(date) FROM daily_snapshots WHERE market=?)", [m, m])
        latest, n = (r.rows[0] if r.rows else (None, 0))
        data.append(dict(market=m, latest=latest, rows=n))

    since = (now - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    r = execute("SELECT source, code, market, opened_at FROM alerts WHERE opened_at >= ?", [since])
    opened = [dict(zip(["source", "code", "market", "at"], row)) for row in r.rows]
    r = execute("SELECT source, code, market, resolved_at FROM alerts "
                "WHERE resolved_at IS NOT NULL AND resolved_at >= ?", [since])
    resolved = [dict(zip(["source", "code", "market", "at"], row)) for row in r.rows]

    try:
        rewrites = recent_rewrites(24)
    except Exception:
        rewrites = []
    try:
        from scripts.actions_usage import status as actions_status
        actions = actions_status(now)
    except Exception:
        actions = None
    return dict(generated_at=now.strftime("%Y-%m-%d %H:%M UTC"), alerts=alerts,
                steps=steps, data=data, opened_24h=opened, resolved_24h=resolved,
                rewrites_24h=rewrites, actions=actions)


def render(d: dict) -> str:
    pages = [a for a in d["alerts"] if a["severity"] == "page"]
    warns = [a for a in d["alerts"] if a["severity"] != "page"]
    head = ("ALL CLEAR" if not pages else f"{len(pages)} OPEN")
    out = [f"Signal Pro — pipeline digest {d['generated_at']}  [{head}]", ""]

    out.append("DATA")
    for x in d["data"]:
        out.append(f"  {x['market']:3} latest {x['latest'] or '—'}  ({x['rows']} rows)")

    a = d.get("actions")
    if a:
        out.append("")
        out.append(f"ACTIONS  {a['used']} of {a['allowance']} GitHub-hosted minutes since "
                   f"{a['cycle_start']} ({a['share']:.0%}; {a['reserve']} kept for production)")

    out.append("")
    out.append("STEPS (when each last said it ran)")
    for s in sorted(d["steps"], key=lambda s: (s["step"], s["market"])):
        if s["last_ok"] is None:
            state = "NEVER REPORTED"
        elif s.get("silent"):
            state = f"SILENT {s['age_h']:.0f}h"
        else:
            state = f"ok {s['age_h']:.0f}h ago, {s['rows']} rows"
        out.append(f"  {s['step']}/{s['market']:3} {state}")

    out.append("")
    if pages:
        out.append(f"OPEN — needs action ({len(pages)})")
        for a in pages:
            out.append(f"  {a['source']}/{a['code']} [{a['market']}] since {a['opened_at']}"
                       f" (seen {a['seen_count']}x)")
            out.append(f"      {a['message'][:160]}")
    else:
        out.append("OPEN — needs action: none")

    if warns:
        out.append("")
        out.append(f"KNOWN / PAUSED ({len(warns)}) — reported, not paging")
        for a in warns:
            out.append(f"  {a['source']}/{a['code']} [{a['market']}] since {a['opened_at']}")

    rw = d.get("rewrites_24h") or []
    past = [r for r in rw if (r.get("n_past") or 0) > 0]
    if rw:
        out.append("")
        out.append(f"STORED VALUES CHANGED ({len(rw)} groups"
                   + (f", {len(past)} on a PAST session)" if past else ")"))
        for r in rw[:8]:
            tag = "  PAST" if (r.get("n_past") or 0) > 0 else ""
            out.append(f"  {r['date']} {r['market']} {r['field']}: {r['n']} values{tag}")

    out.append("")
    out.append(f"LAST 24H  opened {len(d['opened_24h'])}, resolved {len(d['resolved_24h'])}")
    for x in d["opened_24h"][:8]:
        out.append(f"  + {x['source']}/{x['code']} [{x['market']}] {x['at']}")
    for x in d["resolved_24h"][:8]:
        out.append(f"  - {x['source']}/{x['code']} [{x['market']}] {x['at']}")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    load_env()
    if not (os.environ.get("TURSO_DATABASE_URL") and os.environ.get("TURSO_AUTH_TOKEN")):
        print(f"alert_digest: TURSO_DATABASE_URL / TURSO_AUTH_TOKEN not set, looked in {ENV_FILE}",
              file=sys.stderr)
        return 2
    d = collect()
    print(json.dumps(d, indent=2, default=str) if args.json else render(d))
    return 1 if any(a["severity"] == "page" for a in d["alerts"]) else 0


if __name__ == "__main__":
    sys.exit(main())

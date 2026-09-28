#!/usr/bin/env python3
"""
alert_issue.py — the pipeline's state as one GitHub issue, so it reaches mail
without anyone having to approve a send.

The 08:00 digest mail is sent by a Claude session through the Gmail connector,
and every send waits for the user to approve it: the 2026-09-26 digest waited
31 hours and went out the next afternoon. A channel that depends on someone
being at the keyboard is not a pager. This one needs no approval and no new
credential: it runs inside the freshness-check workflow, as the workflow's own
bot (GITHUB_TOKEN, issues: write), and GitHub mails the repository owner about
the bot's issue activity.

One issue, kept open, titled TITLE, is the state board:
  * its body is always the current digest (scripts/alert_digest.py) — edited
    in place, which sends no mail;
  * the first run of each UTC day adds the digest as a comment: one mail a
    day, the digest itself. "First run", not "the 00:17 run": GitHub fires
    these schedules 3-6 hours late (the 06:17, 12:17 and 18:17 slots of
    2026-09-27 ran at 11:59, 16:56 and 21:19), so a rule on the hour posted
    nothing on 09-28. Whether today's is posted is read from the issue itself
    (a comment, or the issue's creation, dated today), so it is posted once;
    --daily is kept for the workflow and means the same;
  * any other run comments only when the set of open page alerts changed —
    what opened, what cleared — so a new failure is mailed within six hours and
    an unchanged one is not mailed again (a stream of identical failure mails
    is what got ignored for six days in September).

Standard library only (it runs on the self-hosted runner's system python3).
Never fails the workflow: any error is printed and the exit code is 0.

  GITHUB_TOKEN=... GITHUB_REPOSITORY=owner/repo python3 scripts/alert_issue.py [--daily]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TITLE = "Signal Pro pipeline state"
API = "https://api.github.com"
_FP = re.compile(r"<!-- page-alerts: (.*?) -->")


def fingerprint(digest: dict) -> list[str]:
    """The open page-severity alerts, as sorted 'source/code[market]' keys."""
    return sorted(f"{a['source']}/{a['code']}[{a.get('market') or '-'}]"
                  for a in digest.get("alerts", []) if a.get("severity") == "page")


def body_for(text: str, fp: list[str]) -> str:
    return ("Updated by the freshness-check workflow every six hours. The body is "
            "always the current state; comments are the daily digest and every "
            "change in the open page alerts.\n\n```\n" + text + "\n```\n"
            f"<!-- page-alerts: {json.dumps(fp)} -->\n")


def old_fingerprint(body: str | None) -> list[str] | None:
    m = _FP.search(body or "")
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


def http(method: str, path: str, token: str, payload: dict | None = None):
    req = urllib.request.Request(
        API + path, method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Authorization": f"Bearer {token}",
                 "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28",
                 "User-Agent": "signal-pro-alert-issue"})
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def find_issue(repo: str, token: str, api=None):
    api = api or http
    for page in (1, 2, 3):
        issues = api("GET", f"/repos/{repo}/issues?state=open&per_page=100&page={page}", token)
        for i in issues or []:
            if i.get("title") == TITLE and "pull_request" not in i:
                return i
        if not issues or len(issues) < 100:
            return None
    return None


def daily_posted(issue: dict, repo: str, token: str, today: str, api) -> bool:
    """Has today's (UTC) digest gone out — a daily comment dated today, or the
    issue itself created today?"""
    if (issue.get("created_at") or "")[:10] == today:
        return True
    comments = api("GET", f"/repos/{repo}/issues/{issue['number']}/comments"
                          f"?since={today}T00:00:00Z&per_page=100", token) or []
    return any((c.get("created_at") or "")[:10] == today
               and (c.get("body") or "").startswith("**Daily digest") for c in comments)


def post(digest: dict, text: str, repo: str, token: str, daily: bool = False, api=None,
         today: str | None = None) -> str:
    """Bring the state issue up to date. Returns what was done: 'created',
    'daily', 'changed' or 'updated' (edited silently). The first run of a UTC
    day posts the daily digest whether or not `daily` is set."""
    api = api or http
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    fp = fingerprint(digest)
    head = f"{len(fp)} page alert(s) open" if fp else "no page alerts open"
    issue = find_issue(repo, token, api)
    if issue is None:
        api("POST", f"/repos/{repo}/issues", token, {"title": TITLE, "body": body_for(text, fp)})
        return "created"
    before = old_fingerprint(issue.get("body"))
    n = issue["number"]
    api("PATCH", f"/repos/{repo}/issues/{n}", token, {"body": body_for(text, fp)})
    changed = before is not None and before != fp
    lines = []
    if changed:
        lines += [f"- opened: `{k}`" for k in fp if k not in before]
        lines += [f"- cleared: `{k}`" for k in before if k not in fp]
    if not daily_posted(issue, repo, token, today, api):
        body = f"**Daily digest — {head}**\n\n" + ("\n".join(lines) + "\n\n" if lines else "")
        api("POST", f"/repos/{repo}/issues/{n}/comments", token,
            {"body": body + f"```\n{text}\n```"})
        return "daily"
    if changed:
        api("POST", f"/repos/{repo}/issues/{n}/comments", token,
            {"body": f"**Page alerts changed — {head}**\n\n" + "\n".join(lines)
                     + f"\n\n```\n{text}\n```"})
        return "changed"
    return "updated"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--daily", action="store_true",
                    help="kept for the workflow; the first run of each UTC day posts the digest anyway")
    a = ap.parse_args(argv)
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        print("alert_issue: GITHUB_TOKEN / GITHUB_REPOSITORY not set — nothing posted")
        return 0
    try:
        from scripts.alert_digest import collect, render
        digest = collect()
        text = render(digest)
    except Exception as e:                        # noqa: BLE001
        digest = {"alerts": [{"source": "digest", "code": "FAILED", "market": "-",
                              "severity": "page"}]}
        text = f"The digest itself failed: {type(e).__name__}: {e}"
    try:
        print(f"alert_issue: {post(digest, text, repo, token, a.daily)}")
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        print(f"alert_issue: could not update the issue: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

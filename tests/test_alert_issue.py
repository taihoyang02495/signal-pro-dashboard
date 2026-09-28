"""
Tests for scripts/alert_issue.py — the pipeline state as one GitHub issue.

A fake GitHub API in memory; no network. What they defend:
  * one issue, found again by title, never a new one per run;
  * the body always holds the current state, and an unchanged state sends no
    comment (a comment is a mail — identical mails get ignored);
  * a change in the open page alerts is commented, naming what opened and what
    cleared; the daily run always comments the digest;
  * a broken API never fails the workflow.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import alert_issue as AI  # noqa: E402


DAY = ["2026-09-27"]          # the fake GitHub's clock (UTC date)


class FakeGitHub:
    def __init__(self):
        self.issues, self.comments, self.dated, self.calls = [], [], [], []

    def __call__(self, method, path, token, payload=None):
        self.calls.append((method, path))
        if method == "GET" and "/issues?" in path:
            return [dict(i) for i in self.issues if i["state"] == "open"]
        if method == "GET" and "/comments?since=" in path:
            since = path.split("since=")[1][:10]
            return [{"created_at": d + "T05:00:00Z", "body": b}
                    for d, b in self.dated if d >= since]
        if method == "POST" and path.endswith("/issues"):
            self.issues.append({"number": len(self.issues) + 1, "state": "open",
                                "created_at": DAY[0] + "T01:00:00Z", **payload})
            return self.issues[-1]
        if method == "PATCH":
            n = int(path.rsplit("/", 1)[1])
            self.issues[n - 1].update(payload)
            return self.issues[n - 1]
        if method == "POST" and path.endswith("/comments"):
            self.comments.append(payload["body"])
            self.dated.append((DAY[0], payload["body"]))
            return {}
        raise AssertionError(f"unexpected call {method} {path}")


def _post(digest, text, gh, daily=False):
    return AI.post(digest, text, "o/r", "t", daily, gh, today=DAY[0])


def _digest(*keys, warn=()):
    alerts = [{"source": k.split("/")[0], "code": k.split("/")[1], "market": "US",
               "severity": "page"} for k in keys]
    alerts += [{"source": "heartbeat", "code": w, "market": "KR", "severity": "warn"} for w in warn]
    return {"alerts": alerts}


def test_one_issue_and_quiet_when_nothing_changes():
    gh = FakeGitHub()
    assert _post(_digest("data/PAST_REWRITE"), "state A", gh) == "created"
    assert _post(_digest("data/PAST_REWRITE"), "state A2", gh) == "updated"
    assert _post(_digest("data/PAST_REWRITE", warn=["SILENT_xsection"]), "state A3", gh) == "updated", "a warning is not a page change"
    assert len(gh.issues) == 1 and gh.comments == [], (gh.issues, gh.comments)
    assert "state A3" in gh.issues[0]["body"], "the body is the current state"
    print("  ok    one issue; its body follows the state; no mail while nothing changes")


def test_a_change_is_mailed_with_what_opened_and_cleared():
    gh = FakeGitHub()
    _post(_digest("data/PAST_REWRITE"), "s1", gh)
    out = _post(_digest("heartbeat/SILENT_collect"), "s2", gh)
    assert out == "changed" and len(gh.comments) == 1, (out, gh.comments)
    c = gh.comments[0]
    assert "opened: `heartbeat/SILENT_collect[US]`" in c and "cleared: `data/PAST_REWRITE[US]`" in c, c
    assert _post(_digest(), "s3", gh) == "changed"
    assert "no page alerts open" in gh.comments[-1]
    print("  ok    a change in the page alerts is commented: what opened, what cleared")


def test_first_run_of_each_day_posts_the_digest_once():
    """GitHub fires the schedule hours late; the first run of the UTC day posts
    the digest whenever it comes, and only once."""
    DAY[0] = "2026-09-27"
    gh = FakeGitHub()
    _post(_digest(), "s0", gh)                                   # created: that is day one's mail
    assert _post(_digest(), "s0b", gh) == "updated"
    DAY[0] = "2026-09-28"
    assert _post(_digest(), "the digest text", gh) == "daily", "03:40 UTC, no --daily: still the first run"
    assert _post(_digest(), "again", gh, daily=True) == "updated", "--daily does not post twice"
    assert len(gh.comments) == 1 and "the digest text" in gh.comments[0]
    DAY[0] = "2026-09-29"
    assert _post(_digest("data/X"), "s2", gh) == "daily"
    assert "opened: `data/X[US]`" in gh.comments[-1], "a change on the first run rides in the digest"
    DAY[0] = "2026-09-27"
    print("  ok    the first run of each UTC day posts the digest once, however late it runs")


def test_found_again_by_title_even_among_others():
    gh = FakeGitHub()
    gh.issues.append({"number": 1, "state": "open", "title": "something else", "body": ""})
    _post(_digest(), "s", gh)
    _post(_digest(), "s", gh)
    assert [i["title"] for i in gh.issues] == ["something else", AI.TITLE]
    print("  ok    the state issue is found again by its title")


def test_never_fails_the_workflow():
    os.environ.pop("GITHUB_TOKEN", None)
    assert AI.main([]) == 0, "no token: nothing to do, still exit 0"
    os.environ.update(GITHUB_TOKEN="t", GITHUB_REPOSITORY="o/r")

    def down(*a, **k):
        raise AI.urllib.error.URLError("github down")
    real = AI.http
    AI.http = down
    import scripts.alert_digest as D
    real_collect = D.collect
    D.collect = lambda: {"alerts": []}
    try:
        assert AI.main([]) == 0
    finally:
        AI.http, D.collect = real, real_collect
        os.environ.pop("GITHUB_TOKEN", None)
    print("  ok    missing token or GitHub down: printed, exit 0")


def main():
    tests = [test_one_issue_and_quiet_when_nothing_changes,
             test_a_change_is_mailed_with_what_opened_and_cleared,
             test_first_run_of_each_day_posts_the_digest_once,
             test_found_again_by_title_even_among_others,
             test_never_fails_the_workflow]
    print("alert issue:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} ALERT-ISSUE TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

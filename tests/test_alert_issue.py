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


class FakeGitHub:
    def __init__(self):
        self.issues, self.comments, self.calls = [], [], []

    def __call__(self, method, path, token, payload=None):
        self.calls.append((method, path))
        if method == "GET" and "/issues?" in path:
            return [dict(i) for i in self.issues if i["state"] == "open"]
        if method == "POST" and path.endswith("/issues"):
            self.issues.append({"number": len(self.issues) + 1, "state": "open", **payload})
            return self.issues[-1]
        if method == "PATCH":
            n = int(path.rsplit("/", 1)[1])
            self.issues[n - 1].update(payload)
            return self.issues[n - 1]
        if method == "POST" and path.endswith("/comments"):
            self.comments.append(payload["body"])
            return {}
        raise AssertionError(f"unexpected call {method} {path}")


def _digest(*keys, warn=()):
    alerts = [{"source": k.split("/")[0], "code": k.split("/")[1], "market": "US",
               "severity": "page"} for k in keys]
    alerts += [{"source": "heartbeat", "code": w, "market": "KR", "severity": "warn"} for w in warn]
    return {"alerts": alerts}


def test_one_issue_and_quiet_when_nothing_changes():
    gh = FakeGitHub()
    assert AI.post(_digest("data/PAST_REWRITE"), "state A", "o/r", "t", False, gh) == "created"
    assert AI.post(_digest("data/PAST_REWRITE"), "state A2", "o/r", "t", False, gh) == "updated"
    assert AI.post(_digest("data/PAST_REWRITE", warn=["SILENT_xsection"]), "state A3",
                   "o/r", "t", False, gh) == "updated", "a warning is not a page change"
    assert len(gh.issues) == 1 and gh.comments == [], (gh.issues, gh.comments)
    assert "state A3" in gh.issues[0]["body"], "the body is the current state"
    print("  ok    one issue; its body follows the state; no mail while nothing changes")


def test_a_change_is_mailed_with_what_opened_and_cleared():
    gh = FakeGitHub()
    AI.post(_digest("data/PAST_REWRITE"), "s1", "o/r", "t", False, gh)
    out = AI.post(_digest("heartbeat/SILENT_collect"), "s2", "o/r", "t", False, gh)
    assert out == "changed" and len(gh.comments) == 1, (out, gh.comments)
    c = gh.comments[0]
    assert "opened: `heartbeat/SILENT_collect[US]`" in c and "cleared: `data/PAST_REWRITE[US]`" in c, c
    assert AI.post(_digest(), "s3", "o/r", "t", False, gh) == "changed"
    assert "no page alerts open" in gh.comments[-1]
    print("  ok    a change in the page alerts is commented: what opened, what cleared")


def test_daily_run_always_comments_the_digest():
    gh = FakeGitHub()
    AI.post(_digest(), "s0", "o/r", "t", False, gh)
    assert AI.post(_digest(), "the digest text", "o/r", "t", True, gh) == "daily"
    assert len(gh.comments) == 1 and "the digest text" in gh.comments[0]
    print("  ok    the daily run posts the digest itself, even when nothing changed")


def test_found_again_by_title_even_among_others():
    gh = FakeGitHub()
    gh.issues.append({"number": 1, "state": "open", "title": "something else", "body": ""})
    AI.post(_digest(), "s", "o/r", "t", False, gh)
    AI.post(_digest(), "s", "o/r", "t", False, gh)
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
             test_daily_run_always_comments_the_digest,
             test_found_again_by_title_even_among_others,
             test_never_fails_the_workflow]
    print("alert issue:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} ALERT-ISSUE TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

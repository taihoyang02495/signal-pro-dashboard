"""Tests for research/harness/tech_v3_trend_us.py."""
import os
import sys
import tempfile

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research", "harness"))
import test_tech_v3_daily_us as TD  # noqa: E402
import tech_v3_daily_us as D  # noqa: E402
import tech_v3_trend_us as G  # noqa: E402


def test_rules_no_lookahead():
    c = TD.daily().iloc[:600, :5]
    a = G.trend_rules(c, c * 1.01, c * 0.99)
    c2 = c.copy(); c2.iloc[-1] *= 3
    b = G.trend_rules(c2, c2 * 1.01, c2 * 0.99)
    assert set(a) == set(G.CANDIDATES)
    for k in G.CANDIDATES:
        for i in (0, 1):
            pd.testing.assert_frame_equal(a[k][i].iloc[:-1], b[k][i].iloc[:-1])


def test_end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        TD.build(tmp)
        out = os.path.join(tmp, "C1")
        D.SEEDS = 2
        D.main(["--bbg", tmp, "--out", out], downloader=TD.fake_download)
        G.SEEDS = 2
        s = G.main(["--bbg", tmp, "--out", out])
        assert s["chosen"] in G.CANDIDATES and len(s["all_VAL"]) == len(G.CANDIDATES)
        assert s["timing_chosen"] in G.CANDIDATES and "sharpe_diff_ci_lo" in s["timing_TEST"]


if __name__ == "__main__":
    test_rules_no_lookahead()
    test_end_to_end()
    print("ok")

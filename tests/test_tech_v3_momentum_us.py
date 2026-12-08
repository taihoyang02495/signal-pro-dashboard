"""Tests for research/harness/tech_v3_momentum_us.py."""
import os
import sys
import tempfile

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research", "harness"))
import test_tech_v3_daily_us as TD  # noqa: E402
import tech_v3_daily_us as D  # noqa: E402
import tech_v3_momentum_us as F  # noqa: E402


def test_indicators_no_lookahead():
    c = TD.daily().iloc[:600, :5]
    h, lo = c * 1.01, c * 0.99
    a = F.indicators(c, h, lo)
    c2 = c.copy(); c2.iloc[-1] *= 3              # change only the last day
    b = F.indicators(c2, c2 * 1.01, c2 * 0.99)
    for k in F.CANDIDATES:
        pd.testing.assert_frame_equal(a[k].iloc[:-1], b[k].iloc[:-1], check_names=False)
        assert a[k].iloc[-1].notna().all(), k


def test_end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        TD.build(tmp)
        out = os.path.join(tmp, "C1")
        D.SEEDS = 2
        D.main(["--bbg", tmp, "--out", out], downloader=TD.fake_download)
        F.SEEDS = 2
        s = F.main(["--bbg", tmp, "--out", out])
        assert s["chosen"] in F.CANDIDATES and len(s["all_VAL"]) == len(F.CANDIDATES)
        assert s["chosen_TEST"]["trades"] > 0


if __name__ == "__main__":
    test_indicators_no_lookahead()
    test_end_to_end()
    print("ok")

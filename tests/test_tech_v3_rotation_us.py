"""Smoke + no-lookahead tests for research/harness/tech_v3_rotation_us.py."""
import os
import sys
import tempfile

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research", "harness"))
import test_tech_v3_daily_us as TD  # noqa: E402
import tech_v3_daily_us as D  # noqa: E402
import tech_v3_rotation_us as R  # noqa: E402


def test_switch_uses_only_past():
    idx = pd.date_range("2020-01-03", periods=30, freq="W-FRI")
    cols = ["A", "B"]
    tr = pd.DataFrame(100.0, index=idx, columns=cols)
    tr["B"] = 100 * 1.05 ** np.arange(30)          # B goes up every week
    hA = pd.DataFrame({"A": True, "B": False}, index=idx)
    hB = pd.DataFrame({"A": False, "B": True}, index=idx)
    books = {"common": R.T.book_returns(hA, tr, "US"), "x": R.T.book_returns(hB, tr, "US")}
    held, use = R.rotation({"common": hA, "x": hB}, books, tr, "ret")
    first_me = use.index[(use.index.to_period("M") != pd.Series(use.index).shift(-1).dt.to_period("M").values)][0]
    assert use.loc[:first_me].eq("common").all()      # nothing is switched before the first month-end decision applies
    assert use.iloc[-1] == "x" and held.iloc[-1]["B"]


def test_end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        TD.build(tmp)
        out = os.path.join(tmp, "C1")
        D.SEEDS = 2
        D.main(["--bbg", tmp, "--out", out], downloader=TD.fake_download)
        R.SEEDS = 2
        R.MIN_TRADES = 3
        s = R.main(["--bbg", tmp, "--out", out])
        for k in ("D1_hit", "D1_ret"):
            assert s[k]["TEST"]["weeks"] > 150 and "gates" in s[k]
            assert abs(sum(s[k]["choice_share"].values()) - 1) < 0.01
        assert s["mix"]["TEST"]["avg_names"] > 0


if __name__ == "__main__":
    test_switch_uses_only_past()
    test_end_to_end()
    print("ok")

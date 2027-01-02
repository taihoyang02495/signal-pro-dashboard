"""quality_core.py: grouping, the sell rule and the statistics, on synthetic data."""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research", "harness"))
import quality_core as qc  # noqa: E402


def test_classify():
    c = qc.classify([15] * 20, 10)
    assert c["grp"] == "C" and c["share"] == 1 and not c["broken"]
    assert qc.classify([15] * 11, 10)["grp"] is None              # too short
    assert qc.classify([15] * 19 + [5], 10)["grp"] == "W"         # latest below the hurdle
    assert qc.classify([40] * 10 + [2] * 10, 10) == {"grp": "W", "share": 0.5, "broken": True}
    assert qc.classify([5] * 20, 10)["grp"] == "R"
    assert qc.classify([1] * 30 + [15] * 20, 10)["grp"] == "C"    # only the last 20 count


def test_book_sells_only_when_reason_breaks():
    rows = []
    for i, dt in enumerate(pd.to_datetime(["2020-01-31", "2020-02-29", "2020-03-31"])):
        for t, sc in (("A", 1 - 5 * i), ("B", 0.5), ("X", 0.1 + i / 10)):
            share = 0.5 if (t == "B" and i == 2) else 0.9
            rows.append(dict(date=dt, ticker=t, grp="C" if share > 0.8 else "R", share=share, broken=False,
                             score=sc, fwd_ret=0.0, adv=1e12, vol_m=0.05, inv=True, ew=0.0))
    bk, spells = qc.core_book(pd.DataFrame(rows), 2, "US")
    # A's score collapses but it is kept; B's quality breaks in month 3 and X replaces it
    assert bk["k_new"].tolist() == [2, 0, 1] and len(spells) == 1


def test_stats():
    x = pd.Series(np.r_[np.ones(20), np.zeros(20)])
    assert qc.nw(x, 1)["mean"] == 0.5 and qc.nw(x, 12)["t"] < qc.nw(x, 1)["t"]
    assert abs(qc.mdd(pd.Series([0.1, -0.5, 0.2])) + 0.5) < 1e-12
    assert qc.bh([0.001, 0.9, 0.04]) == [True, False, True]


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
            print("ok", k)

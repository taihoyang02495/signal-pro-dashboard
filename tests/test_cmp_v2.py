"""Tests for research/harness/fs_v2.py — regime style weights (cmp-v2). No data needed."""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "research", "harness"))

import fs_v2 as v2  # noqa: E402


def test_one_vote_gives_best_point4_worst_zero():
    w = v2.style_weights("Expansion", "Flat")
    assert abs(sum(w.values()) - 1) < 1e-12
    assert w["momentum"] == 0.4 and w["lowvol"] == 0.0
    assert w["growth"] == w["quality"] == w["value"] == 0.2


def test_votes_add_and_clip():
    # Expansion (+momentum, -lowvol) and Rising (+value, -lowvol): lowvol clipped at 0
    w = v2.style_weights("Expansion", "Rising")
    assert w["lowvol"] == 0.0
    assert abs(w["momentum"] - w["value"]) < 1e-12 and w["momentum"] > w["growth"]
    assert abs(sum(w.values()) - 1) < 1e-12
    # opposite votes cancel: Slowdown (+lowvol, -value) and Rising (+value, -lowvol)
    w = v2.style_weights("Slowdown", "Rising")
    assert all(abs(x - 0.2) < 1e-12 for x in w.values())


def test_no_regime_is_equal_weight():
    w = v2.style_weights(None, None)
    assert all(abs(x - 0.2) < 1e-12 for x in w.values())


def test_confirmation_needs_two_months():
    raw = pd.Series(["A", "A", "B", "A", "B", "B", "B"])
    out = v2._confirm(raw, 2).tolist()
    assert out == ["A", "A", "A", "A", "A", "B", "B"]


def test_smooth_is_trailing_per_name():
    P = pd.DataFrame({"ticker": ["x", "x", "x", "y"], "date": pd.to_datetime(["2020-01-31", "2020-02-29", "2020-03-31", "2020-03-31"])})
    s = pd.Series([3.0, 0.0, 0.0, 1.0])
    m = v2.smooth(P, s, 3)
    assert np.allclose(m.values, [3.0, 1.5, 1.0, 1.0])


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_") and callable(v):
            v()
            print("ok", k)

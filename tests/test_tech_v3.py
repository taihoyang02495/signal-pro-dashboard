"""Synthetic checks for research/harness/tech_v3.py (run as a script, like CI)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
import pandas as pd
from research.harness import tech_v3 as t


def panel(n_w=600, n_t=60, seed=1, drift_top=0.0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2010-01-08", periods=n_w, freq="W-FRI")
    cols = [f"T{i:03d}" for i in range(n_t)]
    mu = np.zeros(n_t); mu[: n_t // 5] = drift_top          # first 20% have persistent drift
    r = rng.normal(mu, 0.04, size=(n_w, n_t))
    px = pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), idx, cols)
    high = px * (1 + np.abs(rng.normal(0, 0.01, px.shape)))
    return {"px": px, "high": high, "tr": px.copy(), "turn": px * 1e6,
            "member": pd.DataFrame(True, idx, cols), "flow": pd.DataFrame(1.0, idx, cols)}


def test_grid_sizes():
    assert [len(t.grid(m)) for m in ("US", "KR", "TW")] == [16, 64, 32]
    assert len({c.name() for c in t.grid("KR")}) == 64


def test_states_hysteresis():
    b = pd.DataFrame({"A": [1, 0, 0, 0, 1]}, dtype=bool)
    s = pd.DataFrame({"A": [0, 0, 1, 0, 0]}, dtype=bool)
    assert t.states(b, s)["A"].tolist() == [True, True, False, False, True]


def test_no_lookahead():
    d = panel()
    cfg = t.common_baseline("US")
    buy1, _, _ = t.conditions(cfg, d)
    d2 = {k: v.copy() for k, v in d.items()}
    d2["px"].iloc[400:] *= 3.0; d2["high"].iloc[400:] *= 3.0
    buy2, _, _ = t.conditions(cfg, d2)
    assert buy1.iloc[:400].equals(buy2.iloc[:400])


def test_random_null_and_signal():
    null = t.evaluate(t.common_baseline("US"), panel(seed=2), seeds=10)
    sig = t.evaluate(t.common_baseline("US"), panel(seed=2, drift_top=0.004), seeds=10)
    assert abs(null["excess_ann"]) < 0.08, null["excess_ann"]
    assert sig["excess_ann"] > null["excess_ann"] + 0.03, (sig["excess_ann"], null["excess_ann"])


def test_random_book_matches_size():
    d = panel(seed=3)
    buy, sell, _ = t.conditions(t.common_baseline("US"), d)
    h = t.states(buy, sell)
    rh = t.random_held(h, d["member"], 0)
    assert abs(rh.sum().sum() - h.sum().sum()) / max(h.sum().sum(), 1) < 0.05


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)

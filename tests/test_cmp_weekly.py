"""Tests for the weekly CMP pieces (2026-12-08): decision schedule, momentum/low-vol rebuild,
and the live vs monthly-shadow decision folders. No Bloomberg data needed."""
import json
import os
import sys
import tempfile

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "research", "harness", "v2_research"))
sys.path.insert(0, os.path.join(ROOT, "research", "harness"))
sys.path.insert(0, ROOT)

import weekly_bt as W  # noqa: E402


def _closes(days=400):
    idx = pd.bdate_range("2025-01-01", periods=days)
    rng = np.random.default_rng(0)
    return pd.DataFrame({"AAA": 100 * np.exp(np.cumsum(rng.normal(0.001, 0.01, days))),
                         "BBB": 50 * np.exp(np.cumsum(rng.normal(0, 0.02, days)))}, index=idx)


def test_weekly_schedule_is_last_session_of_each_week():
    C = _closes()
    C = C.drop(pd.Timestamp("2025-01-17"))          # a Friday holiday: Thursday ends that week
    d = W.schedule(C, "weekly")
    assert pd.Timestamp("2025-01-16") in d and pd.Timestamp("2025-01-17") not in d
    assert all(x.dayofweek == 4 for x in d if x != pd.Timestamp("2025-01-16") and x != d[-1])
    m = W.schedule(C, "monthly")
    assert pd.Timestamp("2025-01-31") in m and len(m) == len(set(x.to_period("M") for x in m))


def test_build_recomputes_momentum_from_daily_closes():
    C = _closes()
    dates = W.schedule(C, "weekly")[-3:]
    P = pd.DataFrame({"date": pd.Timestamp("2026-01-31"), "ticker": ["A US", "B US"],
                      "sector": "X", "mom12_1": [9.0, 9.0], "neg_vol12": [9.0, 9.0],
                      "adv": 1e9, "vol_m": 0.05})
    out = W.build(P, C, {"A US": "AAA", "B US": "BBB"}, dates)
    last = out[out["date"] == dates[-1]].set_index("ticker")
    k = C.index.get_loc(dates[-1])
    exp = C["AAA"].iloc[k - 21] / C["AAA"].iloc[k - 252] - 1
    assert abs(last.loc["A US", "mom12_1"] - exp) < 1e-12
    assert (out["src"] == pd.Timestamp("2026-01-31")).all()
    assert last["fwd_missing"].all()                 # last date has no forward return


def test_shadow_book_reads_its_own_folder():
    import importlib.util
    spec = importlib.util.spec_from_file_location("cmp_decide", os.path.join(ROOT, "scripts", "cmp_decide.py"))
    D = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(D)
    with tempfile.TemporaryDirectory() as td:
        for i, kind in (("2026-12-06", "inception"), ("2026-12-12", "monitor")):
            json.dump({"id": i, "kind": kind}, open(os.path.join(td, f"{i}.json"), "w"))
        assert D.last_decision("2026-12-19", td)["id"] == "2026-12-06"
        assert D.last_decision("2026-12-06", td) is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)

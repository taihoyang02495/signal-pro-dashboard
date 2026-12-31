"""cmp_lens.py: point-in-time quality status, book risk and cycle readings; lens.json shape."""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import cmp_lens as L  # noqa: E402


def test_quality_uses_only_published_quarters():
    d = pd.date_range("2021-03-31", periods=20, freq="QE")          # last = 2025-12-31
    roe = pd.DataFrame({"ticker": "A UN Equity", "date": d, "value": [15.0] * 19 + [1.0]})
    t = {"A": "A UN Equity", "B": "B UN Equity"}
    before = L.quality(t, roe, pd.Timestamp("2026-03-30"), 10.0)     # December quarter not out yet
    after = L.quality(t, roe, pd.Timestamp("2026-03-31"), 10.0)      # 90 days later it is
    assert before["A"] == {"grp": "C", "share": 1.0}
    assert after["A"] == {"grp": "W", "share": 0.95}
    assert before["B"] == {"grp": None, "share": None}


def test_risk_beta():
    d = pd.date_range("2018-01-31", "2026-11-30", freq="ME")
    m = pd.Series(np.random.default_rng(1).normal(0.01, 0.04, len(d)), index=d)
    idx, two = (1 + m).cumprod(), (1 + 2 * m).cumprod()
    short = two.where(d >= "2025-06-30")                              # too short: left out of beta
    r = L.risk(pd.DataFrame({"X": two, "Y": two, "S": short}), idx, ["X", "Y", "S"])
    assert r["beta"] == 2.0 and r["avg_corr"] == 1.0 and r["n"] == 2
    assert r["stress"][0]["n"] == 2 and abs(r["stress"][0]["index"] - ((1 + m["2018-10":"2018-12"]).prod() - 1)) < 1e-4


def test_cycles():
    d = pd.date_range("2020-01-31", periods=24, freq="ME")
    c = L.cycles(pd.DataFrame({s[0]: np.arange(24.0) for s in L.SERIES}, index=d))
    assert c[0]["pctile"] == 1.0 and c[0]["chg6m"] == 6.0 and len(c) == len(L.SERIES)


def test_committed_file_matches_a_decision():
    j = json.load(open(L.OUT))
    dec = json.load(open(os.path.join(ROOT, "portfolio", "decisions", j["decision_id"] + ".json")))
    for m, v in j["markets"].items():
        assert set(dec["markets"][m]["targets"]) <= set(v["names"])
        assert abs(sum(v["universe"].values()) - 1) < 0.01


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
            print("ok", k)

"""Smoke test for research/harness/tech_v3_monthly.py on a synthetic month-end panel
in the Mac file layout (long-format {M}_M.csv, members, TW top150, flows, macro)."""
import gzip
import json
import os
import sys
import tempfile

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research", "harness"))
import tech_v3_monthly as M  # noqa: E402


def _panel(tmp, m, suffix, n=40, seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2008-12-31", "2026-11-30", freq="BME")
    mu = rng.normal(0.008, 0.004, n)
    r = rng.normal(mu, 0.07, (len(dates), n))
    tr = 100 * np.cumprod(1 + r, axis=0)
    tick = [f"{i:06d}{suffix}" if suffix == " KP Equity" else f"{1000 + i}{suffix}" for i in range(n)]
    rows = []
    for j, t in enumerate(tick):
        for i, d in enumerate(dates):
            ds = d.strftime("%Y-%m-%d")
            rows += [(t, ds, "PX_LAST", tr[i, j]), (t, ds, "TOT_RETURN_INDEX_GROSS_DVDS", tr[i, j]),
                     (t, ds, "TURNOVER", abs(rng.normal(1e9, 2e8))), (t, ds, "CUR_MKT_CAP", 1e10)]
    pd.DataFrame(rows, columns=["ticker", "date", "field", "value"]).to_csv(os.path.join(tmp, f"{m}_M.csv"), index=False)
    return dates, tick


def build(tmp):
    os.makedirs(os.path.join(tmp, "flows", "kr"))
    os.makedirs(os.path.join(tmp, "flows", "tw", "tw-flows-a"))
    mem = []
    for k, (m, suf, ix) in enumerate((("US", " UN Equity", "SPX"), ("KR", " KP Equity", "KOSPI2"), ("TW", " TT Equity", None))):
        dates, tick = _panel(tmp, m, suf, seed=k)
        if ix:
            for d in dates:
                mem += [(ix, d.strftime("%Y%m%d"), t.replace(" Equity", ""), -2.4e-14) for t in tick[:35]]
        else:
            pd.DataFrame([(d.strftime("%Y%m%d"), i + 1, t, 1e9) for d in dates for i, t in enumerate(tick[:35])],
                         columns=["date", "rank", "ticker", "mcap"]).to_csv(os.path.join(tmp, "tw_top150_monthly.csv"), index=False)
        days = pd.bdate_range("2010-01-04", "2026-12-07")
        rng = np.random.default_rng(10 + k)
        if m == "KR":
            for t in tick[:10]:
                code = t.split()[0]
                pd.DataFrame({"code": code, "date": days.strftime("%Y%m%d"), "close": 1000.0,
                              "foreign_net_qty": rng.normal(0, 100, len(days)), "organ_net_qty": rng.normal(0, 100, len(days)),
                              "individual_net_qty": 0, "foreign_hold_pct": 10.0, "volume": 1000}).to_csv(
                    os.path.join(tmp, "flows", "kr", f"{code}.csv"), index=False)
        if m == "TW":
            d = pd.DataFrame([(dd, t.split()[0], "x", rng.normal(), rng.normal(), 0, 0)
                              for dd in days.strftime("%Y%m%d")[::3] for t in tick[:10]],
                             columns=["date", "code", "name", "foreign_net", "trust_net", "dealer_net", "total_net"])
            with gzip.open(os.path.join(tmp, "flows", "tw", "tw-flows-a", "tw_flows_a.csv.gz"), "wt") as f:
                d.to_csv(f, index=False)
    pd.DataFrame(mem, columns=["index", "date", "ticker", "weight"]).to_csv(os.path.join(tmp, "members_monthly.csv"), index=False)
    md = pd.date_range("2005-01-31", "2026-11-30", freq="ME")
    y = 3 + np.cumsum(np.random.default_rng(9).normal(0, 0.2, len(md)))
    pd.DataFrame({"series": "USGG10YR Index", "field": "PX_LAST", "date": md.strftime("%Y-%m-%d"), "value": y}).to_csv(
        os.path.join(tmp, "macro_monthly.csv"), index=False)


def test_grid_sizes():
    assert [len(M.grid(m)) for m in ("US", "KR", "TW")] == [16, 64, 32]


def test_end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        build(tmp)
        out = os.path.join(tmp, "out")
        sys.argv = ["x", "--bbg", tmp, "--flows", os.path.join(tmp, "flows"), "--out", out]
        M.SEEDS = 5
        M.main()
        s = json.load(open(os.path.join(out, "summary.json")))
        assert set(s) == {"US", "KR", "TW"}
        for m in s:
            assert s[m]["coverage"]["avg_members"] == 35
            assert s[m]["chosen_TEST"]["months"] > 30
            assert set(s[m]["gates"]) >= {"1_ci_lo_gt_0", "3_dsr_gt_0.95", "5_cmp_no_harm"}
        assert s["KR"]["coverage"]["flow_nonnull_share"] > 0.2
        assert s["TW"]["coverage"]["flow_nonnull_share"] > 0.2


def test_us_b1():
    assert len(M.grid_us_b1()) == 10
    with tempfile.TemporaryDirectory() as tmp:
        build(tmp)
        out = os.path.join(tmp, "out")
        sys.argv = ["x", "--bbg", tmp, "--flows", os.path.join(tmp, "flows"), "--out", out, "--markets", "US", "--grid", "B1"]
        M.SEEDS = 5
        M.main()
        s = json.load(open(os.path.join(out, "summary_B1.json")))
        assert list(s) == ["US"] and s["US"]["chosen_TEST"]["months"] > 30
        assert os.path.exists(os.path.join(out, "US_B1_train_grid.csv"))
    M.N_TRIALS = 152


def test_flow_lag_no_lookahead():
    with tempfile.TemporaryDirectory() as tmp:
        build(tmp)
        d = M.load_market("KR", tmp, os.path.join(tmp, "flows"))
        f = d["flow"]["000000 KP Equity"].dropna()
        assert f.index.max() <= pd.Timestamp("2026-11-30")


if __name__ == "__main__":
    test_grid_sizes()
    test_flow_lag_no_lookahead()
    test_end_to_end()
    test_us_b1()
    print("ok")

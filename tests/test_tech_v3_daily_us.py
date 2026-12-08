"""Smoke test for research/harness/tech_v3_daily_us.py with a fake Yahoo downloader."""
import json
import os
import string
import sys
import tempfile

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research", "harness"))
import tech_v3_daily_us as D  # noqa: E402

N = 30
SYMS = ["AZ"] + [a + b for a in "BCD" for b in string.ascii_uppercase][:N - 2] + ["BRK-B"]
DAYS = pd.bdate_range("2008-06-02", "2026-12-04")


def daily():
    rng = np.random.default_rng(1)
    r = rng.normal(0.0004, 0.02, (len(DAYS), N))
    c = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=DAYS, columns=SYMS)
    c["ZZ"] = 50.0  # a symbol absent from the panel
    return c


def fake_download(symbols):
    c = daily()[symbols] if all(s in daily().columns for s in symbols) else daily().reindex(columns=symbols)
    return {"Open": c * 0.999, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": c * 0 + 1e6}


def build(tmp):
    c = daily()
    bbg = {s: s.replace("-", "/") + " UN Equity" for s in SYMS}
    me = c.resample("BME").last().loc["2008-12-31":"2026-11-30"]
    rows = []
    for s, t in bbg.items():
        tr = me[s] if s != "AZ" else me["BRK-B"]   # AZ: a re-used ticker, Yahoo != Bloomberg -> dropped
        for d, v in tr.items():
            ds = d.strftime("%Y-%m-%d")
            rows += [(t, ds, "PX_LAST", v), (t, ds, "TOT_RETURN_INDEX_GROSS_DVDS", v), (t, ds, "TURNOVER", 1e9), (t, ds, "CUR_MKT_CAP", 1e10)]
    pd.DataFrame(rows, columns=["ticker", "date", "field", "value"]).to_csv(os.path.join(tmp, "US_M.csv"), index=False)
    mem = [("SPX", d.strftime("%Y%m%d"), t.replace(" Equity", ""), -2.4e-14) for d in me.index for t in bbg.values()]
    pd.DataFrame(mem, columns=["index", "date", "ticker", "weight"]).to_csv(os.path.join(tmp, "members_monthly.csv"), index=False)
    md = pd.date_range("2005-01-31", "2026-11-30", freq="ME")
    y = 3 + np.cumsum(np.random.default_rng(9).normal(0, 0.2, len(md)))
    pd.DataFrame({"series": "USGG10YR Index", "field": "PX_LAST", "date": md.strftime("%Y-%m-%d"), "value": y}).to_csv(
        os.path.join(tmp, "macro_monthly.csv"), index=False)


def test_symbol_map():
    assert D.yahoo_symbol("BRK/B UN Equity") == "BRK-B"
    assert D.yahoo_symbol("AAPL UW Equity") == "AAPL"
    assert D.yahoo_symbol("0111145D UN Equity") is None


def test_end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        build(tmp)
        out = os.path.join(tmp, "out")
        D.SEEDS = 3
        s = D.main(["--bbg", tmp, "--out", out], downloader=fake_download)
        v = pd.read_csv(os.path.join(out, "yahoo_validation.csv"))
        assert not v.set_index("yahoo").loc["AZ", "ok"] and v["ok"].sum() == N - 1
        assert s["coverage"]["validated"] == N - 1
        assert s["chosen"] in D.CANDIDATES
        t = s["chosen_TEST"]
        assert t["weeks"] > 150 and 0 <= t["hit"] <= 1 and t["trades"] > 0
        assert len(s["all_VAL"]) == len(D.CANDIDATES)
        # cache reuse: second call must not download
        D.main(["--bbg", tmp, "--out", out], downloader=lambda syms: (_ for _ in ()).throw(AssertionError("downloaded")))


def test_trade_on_next_open():
    idx = pd.date_range("2020-01-03", periods=6, freq="W-FRI")
    held = pd.DataFrame({"A": [0, 1, 1, 0, 0, 0]}, index=idx).astype(bool)
    tr = pd.DataFrame({"A": [100, 100, 110, 121, 121, 121.0]}, index=idx)
    st = D.trade_stats(held, tr, held | True, ("2020-01-01", "2020-12-31"))
    assert st["trades"] == 1 and abs(st["expectancy"] - (1.21 - 1 - 0.004)) < 1e-9


if __name__ == "__main__":
    test_symbol_map()
    test_trade_on_next_open()
    test_end_to_end()
    print("ok")

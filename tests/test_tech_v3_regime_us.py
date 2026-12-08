"""Tests for research/harness/tech_v3_regime_us.py."""
import os
import sys
import tempfile

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "research", "harness"))
import test_tech_v3_daily_us as TD  # noqa: E402
import tech_v3_daily_us as D  # noqa: E402
import tech_v3_regime_us as E  # noqa: E402


def test_confirm():
    s = pd.Series(["A", "A", "B", "A", "B", "B", "B"])
    assert list(E._confirm(s)) == ["A", "A", "A", "A", "A", "B", "B"]


def test_weekly_mapping_no_lookahead():
    m = pd.Series(["X", "Y"], index=pd.to_datetime(["2020-01-31", "2020-02-29"]))
    w = E.to_weekly(m, pd.DatetimeIndex(["2020-01-24", "2020-01-31", "2020-02-28", "2020-03-06"]))
    assert pd.isna(w.iloc[0]) and list(w.iloc[1:]) == ["X", "X", "Y"]


def test_end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        TD.build(tmp)
        md = pd.date_range("2005-01-31", "2026-11-30", freq="ME")
        mac = pd.read_csv(os.path.join(tmp, "macro_monthly.csv"))
        pmi = pd.DataFrame({"series": "NAPMPMI Index", "field": "PX_LAST", "date": md.strftime("%Y-%m-%d"),
                            "value": 50 + 5 * np.sin(np.arange(len(md)) / 6)})
        pd.concat([mac, pmi]).to_csv(os.path.join(tmp, "macro_monthly.csv"), index=False)
        out = os.path.join(tmp, "C1")
        D.SEEDS = 2
        D.main(["--bbg", tmp, "--out", out], downloader=TD.fake_download)
        E.SEEDS = 2
        s = E.main(["--bbg", tmp, "--out", out])
        assert set(s["weeks_by_regime"]["pmi"]) == {"Expansion", "Slowdown", "Recovery", "Contraction"}
        for k in ("E1_lit", "E1_pmi", "E1_rate"):
            assert 0 <= s[k]["TEST"]["on_share"] <= 1 and "gates" in s[k]


if __name__ == "__main__":
    test_confirm()
    test_weekly_mapping_no_lookahead()
    test_end_to_end()
    print("ok")

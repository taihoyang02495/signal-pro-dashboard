"""Tests for scripts/trend_extra.py — which names get an extra trend row (no network)."""
import json
import os
import sys
import tempfile

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts import trend_extra as TE  # noqa: E402

DEC = {"markets": {"KR": {"targets": ["A.KS", "B.KS"],
                          "checklist": [{"ticker": "B.KS", "rank": 1}, {"ticker": "C.KS", "rank": 2},
                                        {"ticker": "D.KS", "rank": 50}, {"ticker": None, "rank": 3}]}}}


def test_wanted_targets_top_and_extra_no_duplicates():
    got = TE.wanted_tickers("KR", DEC, {"KR": ["E.KS", "A.KS"]}, top=40)
    assert got == ["A.KS", "B.KS", "C.KS", "E.KS"]


def test_wanted_other_market_and_missing_inputs():
    assert TE.wanted_tickers("TW", DEC, {"US": ["DRAM"]}, top=40) == []
    assert TE.wanted_tickers("US", None, {"US": ["DRAM", "SOXX"]}, top=40) == ["DRAM", "SOXX"]
    assert TE.wanted_tickers("US", None, None, top=40) == []


def test_latest_decision_picks_newest_file():
    with tempfile.TemporaryDirectory() as d:
        for name, kind in (("2026-12-06.json", "inception"), ("2026-12-12.json", "monitor")):
            json.dump({"id": name[:-5], "kind": kind}, open(os.path.join(d, name), "w"))
        assert TE.latest_decision(d)["id"] == "2026-12-12"
        assert TE.latest_decision(os.path.join(d, "none")) is None


def test_extra_file_is_valid():
    extra = json.load(open(TE.EXTRA_FILE))
    for m in ("US", "KR", "TW"):
        assert isinstance(extra.get(m), list)


def test_compute_requires_target_session(monkeypatch=None):
    """A ticker whose last bar is not the target session is skipped, never written."""
    import types
    idx = pd.bdate_range("2025-01-01", periods=300)
    df = pd.concat({"Close": pd.DataFrame({"X": np.linspace(100, 200, 300), "Y": np.linspace(100, 200, 300)},
                                          index=idx)}, axis=1)
    df.loc[idx[-1], ("Close", "Y")] = np.nan          # Y has no bar on the target session
    fake = types.SimpleNamespace(download=lambda *a, **k: df)
    sys.modules["yfinance"] = fake
    rows, skipped = TE.compute(["X", "Y", "Z"], idx[-1].strftime("%Y-%m-%d"), "US")
    assert [r["ticker"] for r in rows] == ["X"] and rows[0]["market"] == "US"
    assert skipped["Z"] == "no data" and skipped["Y"].startswith("last bar")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)

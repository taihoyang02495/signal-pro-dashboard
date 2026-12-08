"""Tests for research/harness/tech_v3_ma_compare.py (G1, display-signal comparison)."""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "research", "harness"))
import tech_v3_ma_compare as G  # noqa: E402


def panel():
    idx = pd.bdate_range("2009-01-01", "2026-11-30")
    n = len(idx)
    t = np.arange(n)
    rng = np.random.default_rng(0)
    up = 100 * np.exp(0.0004 * t + np.cumsum(rng.normal(0, 0.01, n)))
    crash = up.copy()
    k = n // 2
    crash[k:k + 120] = crash[k] * np.linspace(1, 0.5, 120)       # a 50% fall in ~6 months
    crash[k + 120:] = crash[k + 119] * up[k + 120:] / up[k + 120]
    c = pd.DataFrame({"UP": up, "CR": crash}, index=idx)
    mm = pd.DataFrame(True, index=pd.date_range("2008-12-31", "2026-11-30", freq="ME"), columns=c.columns)
    m = G.daily_members(mm, idx, c.columns)
    return c, m


def test_symbols():
    assert G.yahoo_symbol_any("005930 KP Equity") == "005930.KS"
    assert G.yahoo_symbol_any("2330 TT Equity") == "2330.TW"
    assert G.yahoo_symbol_any("AAPL UW Equity") == "AAPL"


def test_signals_need_ma200_and_flag_the_crash():
    c, m = panel()
    S = G.signals(c)
    assert S["below120"].iloc[:199].isna().all().all()
    k = len(c) // 2
    assert bool(S["below200"]["CR"].iloc[k + 100]) and bool(S["dead20_120"]["CR"].iloc[k + 110])


def test_episode_found_and_warned_before_trough():
    c, m = panel()
    S = G.signals(c)
    per = ("2009-01-01", "2026-12-31")
    e = G.drawdown_episodes(S["below120"], c, m, per)
    assert e["episodes"] >= 1 and e["warned_before_trough"] == 1.0
    e2 = G.drawdown_episodes(S["dead50_200"], c, m, per)
    assert e2["median_drop_at_warning"] <= e["median_drop_at_warning"]   # slower signal warns later


def test_evaluate_runs_and_picks_one_per_question():
    c, m = panel()
    r = G.evaluate(c, m, "US")
    for q, (a, b) in G.QUESTIONS.items():
        assert r["verdict"][q]["pick"] in (a, b)
    t = r["signals"]["below200"]["TEST"]["timing"]
    assert 0 < t["invested_share"] <= 1.0


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_") and callable(v):
            v()
            print("ok", k)

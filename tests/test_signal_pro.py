"""
Engine regression test for lib/signal_pro.py — deterministic, no network/data deps,
runnable as `python tests/test_signal_pro.py` (CI-friendly) or under pytest.

Guards the things that silently break signals if the engine is refactored:
  - score() composite weights (drives champion selection),
  - realized_vol_percentile bounds/correctness (drives S11/S12),
  - backtest() returns finite metrics with the expected keys.
Cross-mirror parity (root/dashboard/vercel agree) is measured separately by
research/harness/engine_parity.py (the mirrors live in separate repos).
"""

import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib.signal_pro import backtest, realized_vol_percentile, score  # noqa: E402


def test_score_formula():
    """score() v1 must match the documented composite (specs): 2·CAGR + 18·Sharpe +
    12·Sortino + 8·min(Calmar,5) + 0.4·win − 0.3·maxDD + log1p(min(PF,50))·10.

    NOTE the max_dd=20.0 below is POSITIVE, which backtest() can never produce
    (max_dd is ((eq-cummax)/cummax).min()*100, always <= 0). That is exactly why
    this test never caught the sign-inversion bug — see test_score_v2_fixes_drawdown_sign.
    """
    r = dict(cagr=0.10, sharpe=1.0, sortino=1.2, calmar=2.0, win_rate=55.0,
             max_dd=20.0, profit_factor=1.8, n_trades=10)
    expected = (0.10 * 2.0 + 1.0 * 18.0 + 1.2 * 12.0 + min(2.0, 5.0) * 8.0
                + 55.0 * 0.4 + 20.0 * (-0.3) + math.log1p(min(1.8, 50)) * 10)
    got = score(r, version="v1")
    assert abs(got - expected) < 1e-6, f"score formula drift: {got} vs {expected}"
    # Calmar cap at 5.0
    r2 = {**r, "calmar": 99.0}
    assert abs(score(r2, version="v1") - (expected + (5.0 - 2.0) * 8.0)) < 1e-6, \
        "calmar cap broken"
    # < 3 trades halves the score
    r3 = {**r, "n_trades": 2}
    assert abs(score(r3, version="v1") - expected * 0.5) < 1e-6, "low-trade penalty broken"
    print("  ✓ test_score_formula")


def test_score_v2_fixes_drawdown_sign():
    """v1 rewards deeper drawdowns; v2 penalises them.

    max_dd as produced by backtest() is always <= 0, so the v1 term
    `max_dd * (-0.3)` ADDS to the score and adds MORE the worse the drawdown.
    Since `best` is an argmax over score(), the selector actively preferred
    deeper-drawdown strategies.
    """
    base = dict(cagr=10.0, sharpe=1.0, sortino=1.5, calmar=1.0, win_rate=50.0,
                profit_factor=2.0, n_trades=10)
    deep = {**base, "max_dd": -30.0}
    shallow = {**base, "max_dd": -10.0}

    # v1: the bug, preserved so published numbers stay reproducible.
    assert score(deep, "v1") > score(shallow, "v1"), "v1 must reproduce the bug"
    assert abs((score(deep, "v1") - score(shallow, "v1")) - 6.0) < 1e-9, \
        "v1 drawdown delta must be exactly 0.3*20"

    # v2: the fix.
    assert score(deep, "v2") < score(shallow, "v2"), "v2 must penalise drawdown"
    assert abs((score(shallow, "v2") - score(deep, "v2")) - 6.0) < 1e-9, \
        "v2 drawdown delta must be exactly 0.3*20, opposite sign"
    print("  ✓ test_score_v2_fixes_drawdown_sign")


def test_score_v2_clips_cagr():
    """One in-sample blow-up must not be able to dominate the composite."""
    from lib.signal_pro import CAGR_CAP
    base = dict(sharpe=1.0, sortino=1.5, calmar=1.0, win_rate=50.0,
                max_dd=-20.0, profit_factor=2.0, n_trades=10)
    sane = {**base, "cagr": 50.0}
    blowup = {**base, "cagr": 50_000.0}

    assert score(blowup, "v1") > 10_000, "v1 must reproduce the unbounded term"
    # v2: everything above the cap collapses to the same contribution.
    capped = {**base, "cagr": CAGR_CAP}
    assert abs(score(blowup, "v2") - score(capped, "v2")) < 1e-9, "CAGR not clipped"
    assert score(blowup, "v2") < 1000, "v2 score still unbounded"
    assert score(sane, "v2") < score(capped, "v2"), "clip must stay monotone below cap"
    print("  ✓ test_score_v2_clips_cagr")


def test_backtest_execution_lag():
    """lag shifts the SIGNAL bar while the fill stays at bar i.

    lag=0 reproduces v1 (fill at the very close that generated the signal — a
    one-bar look-ahead, since every indicator is built from that close).
    """
    from lib.signal_pro import backtest as bt
    n = 120
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    close = np.linspace(100, 200, n)          # deterministic ramp
    df = pd.DataFrame({"Open": close, "High": close * 1.01, "Low": close * 0.99,
                       "Close": close, "Volume": 1e6}, index=idx)
    sig = pd.DataFrame({"buy": False, "sell": False}, index=idx)
    sig.iloc[10, 0] = True
    sig.iloc[50, 1] = True

    r0 = bt(df, sig, "t", 100_000.0, lag=0, commission=0.0, sell_extra=0.0)
    r1 = bt(df, sig, "t", 100_000.0, lag=1, commission=0.0, sell_extra=0.0)
    b0 = r0["trades"].iloc[0]["price"]
    b1 = r1["trades"].iloc[0]["price"]
    assert abs(b0 - close[10]) < 1e-6, "lag=0 must fill on the signal bar"
    assert abs(b1 - close[11]) < 1e-6, "lag=1 must fill on the NEXT bar"
    # On a rising ramp the delayed entry is strictly worse — the free bar of
    # edge the v1 engine was collecting.
    assert r1["final_equity"] <= r0["final_equity"], "lag must not help on a ramp"
    print("  ✓ test_backtest_execution_lag")


def test_backtest_per_market_costs():
    """Sell-side tax reduces proceeds; KR/TW must cost more than US."""
    from lib.signal_pro import SELL_TAX_BY_MARKET, backtest as bt, costs_for
    n = 120
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    close = np.linspace(100, 160, n)
    df = pd.DataFrame({"Open": close, "High": close * 1.01, "Low": close * 0.99,
                       "Close": close, "Volume": 1e6}, index=idx)
    sig = pd.DataFrame({"buy": False, "sell": False}, index=idx)
    sig.iloc[5, 0] = True
    sig.iloc[80, 1] = True

    eq = {}
    for m in ("US", "KR", "TW"):
        c, se = costs_for(m)
        eq[m] = bt(df, sig, "t", 100_000.0, lag=0, commission=c,
                   sell_extra=se)["final_equity"]
    assert eq["US"] > eq["KR"] > eq["TW"], f"cost ordering wrong: {eq}"
    assert SELL_TAX_BY_MARKET["US"] == 0.0
    assert SELL_TAX_BY_MARKET["TW"] > SELL_TAX_BY_MARKET["KR"] > 0
    print("  ✓ test_backtest_per_market_costs")


def test_atr():
    """ATR is positive, finite, and tracks range width."""
    from lib.signal_pro import atr
    n = 200
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    close = pd.Series(np.linspace(100, 120, n), index=idx)
    narrow = atr(close * 1.001, close * 0.999, close, n=14).dropna()
    wide = atr(close * 1.05, close * 0.95, close, n=14).dropna()
    assert (narrow > 0).all() and np.isfinite(narrow).all(), "ATR must be positive/finite"
    assert wide.iloc[-1] > narrow.iloc[-1], "ATR must widen with range"
    print("  ✓ test_atr")


def test_realized_vol_percentile():
    rng = np.random.default_rng(0)
    s = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.01, 400)))
    rvp = realized_vol_percentile(s, 21, 252)
    valid = rvp.dropna()
    assert len(valid) > 0, "rvol_pct all-NaN"
    assert valid.between(0, 1).all(), "rvol_pct out of [0,1]"
    # last value = rank of current 21d-vol within trailing 252 (pandas reference)
    from lib.signal_pro import realized_vol
    vol = realized_vol(s, 21)
    ref = vol.rolling(252).apply(lambda x: pd.Series(x).rank(pct=True).iloc[-1], raw=False)
    diff = (rvp - ref).abs().dropna()
    assert diff.max() < 0.01, f"rvol_pct diverged from pandas reference: max {diff.max()}"
    print("  ✓ test_realized_vol_percentile")


def test_backtest_basic():
    rng = np.random.default_rng(1)
    n = 300
    close = 100 * np.cumprod(1 + rng.normal(0.0003, 0.01, n))
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    df = pd.DataFrame({"Open": close, "High": close * 1.01, "Low": close * 0.99,
                       "Close": close, "Volume": rng.integers(1e6, 5e6, n)}, index=idx)
    sig = pd.DataFrame(index=idx)
    sig["buy"] = pd.Series(close, index=idx) > pd.Series(close, index=idx).rolling(20).mean()
    sig["sell"] = ~sig["buy"]
    r = backtest(df, sig, "test", 100000)
    assert isinstance(r, dict), "backtest must return a dict"
    for k in ("cagr", "sharpe", "sortino", "calmar", "max_dd", "win_rate",
              "profit_factor", "n_trades"):
        assert k in r, f"backtest missing metric {k}"
        v = r[k]
        assert v is None or np.isfinite(v) or v == float("inf"), f"{k} not finite: {v}"
    assert np.isfinite(score(r)), "score(backtest result) not finite"
    print("  ✓ test_backtest_basic")


def main():
    test_score_formula()
    test_score_v2_fixes_drawdown_sign()
    test_score_v2_clips_cagr()
    test_realized_vol_percentile()
    test_backtest_basic()
    test_backtest_execution_lag()
    test_backtest_per_market_costs()
    test_atr()
    print("ALL ENGINE TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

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
    """score() must match the documented composite (specs): 2·CAGR + 18·Sharpe +
    12·Sortino + 8·min(Calmar,5) + 0.4·win − 0.3·maxDD + log1p(min(PF,50))·10."""
    r = dict(cagr=0.10, sharpe=1.0, sortino=1.2, calmar=2.0, win_rate=55.0,
             max_dd=20.0, profit_factor=1.8, n_trades=10)
    expected = (0.10 * 2.0 + 1.0 * 18.0 + 1.2 * 12.0 + min(2.0, 5.0) * 8.0
                + 55.0 * 0.4 + 20.0 * (-0.3) + math.log1p(min(1.8, 50)) * 10)
    got = score(r)
    assert abs(got - expected) < 1e-6, f"score formula drift: {got} vs {expected}"
    # Calmar cap at 5.0
    r2 = {**r, "calmar": 99.0}
    assert abs(score(r2) - (expected + (5.0 - 2.0) * 8.0)) < 1e-6, "calmar cap broken"
    # < 3 trades halves the score
    r3 = {**r, "n_trades": 2}
    assert abs(score(r3) - expected * 0.5) < 1e-6, "low-trade penalty broken"
    print("  ✓ test_score_formula")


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
    test_realized_vol_percentile()
    test_backtest_basic()
    print("ALL ENGINE TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

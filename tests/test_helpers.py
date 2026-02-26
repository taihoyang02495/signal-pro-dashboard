"""
Tests for lib/helpers.py — JSON serialization utilities.
"""
import numpy as np
import pandas as pd
import pytest

from lib.helpers import _safe, serialize_result


class TestSafe:
    def test_none(self):
        assert _safe(None) is None

    def test_python_int(self):
        assert _safe(42) == 42

    def test_python_float(self):
        assert _safe(3.14) == 3.14

    def test_numpy_float64(self):
        result = _safe(np.float64(2.5))
        assert isinstance(result, float)
        assert result == 2.5

    def test_numpy_float32(self):
        result = _safe(np.float32(1.5))
        assert isinstance(result, float)
        assert result == pytest.approx(1.5)

    def test_numpy_int64(self):
        result = _safe(np.int64(99))
        assert isinstance(result, int)
        assert result == 99

    def test_numpy_int32(self):
        result = _safe(np.int32(7))
        assert isinstance(result, int)
        assert result == 7

    def test_nan_returns_none(self):
        assert _safe(float("nan")) is None

    def test_inf_returns_none(self):
        assert _safe(float("inf")) is None

    def test_neg_inf_returns_none(self):
        assert _safe(float("-inf")) is None

    def test_numpy_nan_returns_none(self):
        assert _safe(np.float64("nan")) is None

    def test_string_passthrough(self):
        assert _safe("hello") == "hello"


class TestSerializeResult:
    def _make_result(self, n_points=10, n_trades=2):
        dates = pd.bdate_range("2023-01-02", periods=n_points)
        equity = pd.Series(
            np.linspace(100_000, 110_000, n_points), index=dates
        )
        trades_data = []
        if n_trades >= 2:
            trades_data = [
                {"date": dates[1], "action": "BUY", "price": 100.0,
                 "shares": 100, "pnl": None},
                {"date": dates[5], "action": "SELL", "price": 110.0,
                 "shares": 100, "pnl": 990.0},
            ]
        trade_df = pd.DataFrame(trades_data)

        return {
            "label": "TestStrategy",
            "equity": equity,
            "trades": trade_df,
            "cagr": 15.5,
            "sharpe": 1.2,
            "sortino": 1.8,
            "calmar": 0.9,
            "max_dd": -12.5,
            "win_rate": 60.0,
            "n_trades": n_trades,
            "profit_factor": 2.1,
            "expectancy": 150.0,
            "total_ret": 10.0,
            "final_equity": 110_000.0,
            "score": 85.3,
        }

    def test_basic_serialization(self):
        r = self._make_result()
        s = serialize_result(r)
        assert s["label"] == "TestStrategy"
        assert s["cagr"] == 15.5
        assert s["sharpe"] == 1.2
        assert isinstance(s["equity_dates"], list)
        assert isinstance(s["equity_values"], list)
        assert len(s["equity_dates"]) == 10

    def test_trades_serialized(self):
        r = self._make_result()
        s = serialize_result(r)
        assert len(s["trades"]) == 2
        assert s["trades"][0]["action"] == "BUY"
        assert s["trades"][1]["action"] == "SELL"

    def test_equity_downsampled_over_2000(self):
        r = self._make_result(n_points=4000, n_trades=0)
        s = serialize_result(r)
        # Downsampling kicks in at >2000 points
        assert len(s["equity_dates"]) <= 2000

    def test_no_trades(self):
        r = self._make_result(n_trades=0)
        s = serialize_result(r)
        assert s["trades"] == []

    def test_all_json_safe(self):
        """Ensure no numpy types leak into serialized output."""
        r = self._make_result()
        r["cagr"] = np.float64(15.5)
        r["n_trades"] = np.int64(2)
        s = serialize_result(r)
        assert isinstance(s["cagr"], (int, float, type(None)))
        assert isinstance(s["n_trades"], int)

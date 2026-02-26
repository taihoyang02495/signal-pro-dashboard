"""
Tests for lib/signal_pro.py — indicator helpers, backtest engine, scoring.
"""
import numpy as np
import pandas as pd
import pytest

from lib.signal_pro import (
    sma, ema, rsi, macd_lines, bollinger, realized_vol,
    backtest, buy_and_hold, score, process_ticker,
)


# ═══════════════════════════════════════════════════════════════════════════════
#  INDICATOR HELPER TESTS
# ═══════════════════════════════════════════════════════════════════════════════

class TestSMA:
    def test_basic(self):
        s = pd.Series([1, 2, 3, 4, 5], dtype=float)
        result = sma(s, 3)
        assert np.isnan(result.iloc[0])
        assert np.isnan(result.iloc[1])
        assert result.iloc[2] == pytest.approx(2.0)
        assert result.iloc[3] == pytest.approx(3.0)
        assert result.iloc[4] == pytest.approx(4.0)

    def test_window_1_is_identity(self):
        s = pd.Series([10, 20, 30], dtype=float)
        result = sma(s, 1)
        pd.testing.assert_series_equal(result, s)

    def test_constant_series(self):
        s = pd.Series([5.0] * 10)
        result = sma(s, 5)
        for v in result.dropna():
            assert v == pytest.approx(5.0)


class TestEMA:
    def test_basic_shape(self):
        s = pd.Series(range(20), dtype=float)
        result = ema(s, 10)
        assert len(result) == len(s)
        # EMA should not have NaN at the beginning (ewm doesn't require warm-up)
        assert not np.isnan(result.iloc[0])

    def test_ema_lags_sma(self):
        """EMA gives more weight to recent data, so for a rising series
        EMA > SMA at the end."""
        s = pd.Series(range(50), dtype=float)
        e = ema(s, 10)
        m = sma(s, 10)
        # At the last point, EMA should be closer to current value
        assert e.iloc[-1] > m.iloc[-1]

    def test_constant_series(self):
        s = pd.Series([7.0] * 20)
        result = ema(s, 5)
        for v in result:
            assert v == pytest.approx(7.0)


class TestRSI:
    def test_overbought_after_mostly_gains(self):
        """A series with strong uptrend and occasional dips should have high RSI."""
        # Build a series that trends strongly up but has some down days
        # (RSI requires nonzero losses to avoid NaN from 0-division)
        vals = [100.0]
        for i in range(99):
            if i % 7 == 0:
                vals.append(vals[-1] - 0.1)  # tiny dip every 7th day
            else:
                vals.append(vals[-1] + 1.5)  # strong gain otherwise
        s = pd.Series(vals)
        r = rsi(s, 14)
        last_valid = r.dropna().iloc[-1]
        assert last_valid > 85

    def test_oversold_after_only_losses(self):
        """A pure downtrend should produce RSI near 0."""
        s = pd.Series(range(200, 100, -1), dtype=float)
        r = rsi(s, 14)
        assert r.iloc[-1] < 10

    def test_rsi_range(self):
        """RSI should always be between 0 and 100."""
        np.random.seed(1)
        s = pd.Series(100 + np.cumsum(np.random.randn(200)))
        r = rsi(s, 14).dropna()
        assert (r >= 0).all()
        assert (r <= 100).all()


class TestMACDLines:
    def test_output_shape(self):
        s = pd.Series(np.random.randn(100).cumsum() + 100)
        mac, mac_sig, mac_hist = macd_lines(s)
        assert len(mac) == len(s)
        assert len(mac_sig) == len(s)
        assert len(mac_hist) == len(s)

    def test_histogram_is_diff(self):
        s = pd.Series(np.random.randn(100).cumsum() + 100)
        mac, mac_sig, mac_hist = macd_lines(s)
        # Histogram = MACD - Signal
        diff = mac - mac_sig
        pd.testing.assert_series_equal(mac_hist, diff)


class TestBollinger:
    def test_band_ordering(self):
        """Lower < mid < upper."""
        s = pd.Series(100 + np.random.randn(50))
        lo, mid, hi = bollinger(s, 20, 2)
        valid = lo.dropna().index
        assert (lo[valid] <= mid[valid]).all()
        assert (mid[valid] <= hi[valid]).all()

    def test_constant_series_zero_width(self):
        """Constant series should have zero-width bands."""
        s = pd.Series([42.0] * 30)
        lo, mid, hi = bollinger(s, 20, 2)
        for idx in lo.dropna().index:
            assert lo[idx] == pytest.approx(42.0)
            assert hi[idx] == pytest.approx(42.0)


class TestRealizedVol:
    def test_constant_price_zero_vol(self):
        s = pd.Series([100.0] * 30)
        rv = realized_vol(s, 20)
        # Zero returns → zero volatility
        assert rv.dropna().iloc[-1] == pytest.approx(0.0)

    def test_positive(self):
        np.random.seed(5)
        s = pd.Series(100 + np.cumsum(np.random.randn(100)))
        rv = realized_vol(s, 20)
        assert rv.dropna().iloc[-1] > 0


# ═══════════════════════════════════════════════════════════════════════════════
#  BACKTEST ENGINE TESTS
# ═══════════════════════════════════════════════════════════════════════════════

class TestBacktest:
    def test_no_signals_returns_initial_cash(self, sample_ohlcv):
        """With no buy/sell signals, equity stays at initial cash."""
        df = sample_ohlcv
        sigs = pd.DataFrame(
            {"buy": False, "sell": False}, index=df.index, dtype=bool
        )
        result = backtest(df, sigs, "NoSignal", 100_000)
        assert result["final_equity"] == pytest.approx(100_000)
        assert result["n_trades"] == 0
        assert result["cagr"] == pytest.approx(0.0, abs=0.01)

    def test_buy_and_never_sell(self, sample_ohlcv):
        """Buy on first day, no sell signal → force-closed at end."""
        df = sample_ohlcv
        sigs = pd.DataFrame(
            {"buy": False, "sell": False}, index=df.index, dtype=bool
        )
        sigs.iloc[0, 0] = True  # buy on first day
        result = backtest(df, sigs, "BuyOnce", 100_000)
        assert result["n_trades"] == 1  # The forced SELL(final)
        assert result["final_equity"] != 100_000

    def test_immediate_buy_sell(self, sample_ohlcv):
        """Buy day 0, sell day 1 → should have exactly 1 round-trip."""
        df = sample_ohlcv
        sigs = pd.DataFrame(
            {"buy": False, "sell": False}, index=df.index, dtype=bool
        )
        sigs.iloc[0, 0] = True  # buy
        sigs.iloc[1, 1] = True  # sell
        result = backtest(df, sigs, "QuickFlip", 100_000)
        assert result["n_trades"] == 1
        assert len(result["trades"]) == 2  # BUY + SELL rows

    def test_result_dict_keys(self, sample_ohlcv):
        df = sample_ohlcv
        sigs = pd.DataFrame(
            {"buy": False, "sell": False}, index=df.index, dtype=bool
        )
        result = backtest(df, sigs, "Test", 100_000)
        expected_keys = {
            "label", "equity", "trades", "total_ret", "cagr", "sharpe",
            "sortino", "calmar", "max_dd", "win_rate", "n_trades",
            "avg_win", "avg_loss", "profit_factor", "expectancy",
            "final_equity",
        }
        assert expected_keys.issubset(result.keys())

    def test_equity_length_matches_data(self, sample_ohlcv):
        df = sample_ohlcv
        sigs = pd.DataFrame(
            {"buy": False, "sell": False}, index=df.index, dtype=bool
        )
        result = backtest(df, sigs, "Test", 100_000)
        assert len(result["equity"]) == len(df)


class TestBuyAndHold:
    def test_returns_positive_for_rising_market(self):
        dates = pd.bdate_range("2022-01-03", periods=300)
        prices = pd.Series(np.linspace(100, 200, 300), index=dates)
        df = pd.DataFrame({
            "Open": prices, "High": prices * 1.01,
            "Low": prices * 0.99, "Close": prices,
            "Volume": [1_000_000] * 300,
        }, index=dates)
        result = buy_and_hold(df, 100_000)
        assert result["cagr"] > 0
        assert result["total_ret"] > 0
        assert result["label"] == "Buy & Hold"

    def test_result_keys(self, sample_ohlcv):
        result = buy_and_hold(sample_ohlcv, 100_000)
        assert "equity" in result
        assert "cagr" in result
        assert "sharpe" in result
        assert "max_dd" in result


# ═══════════════════════════════════════════════════════════════════════════════
#  SCORING TESTS
# ═══════════════════════════════════════════════════════════════════════════════

class TestScore:
    def _make_result(self, **overrides):
        base = {
            "cagr": 15.0, "sharpe": 1.2, "sortino": 1.8, "calmar": 1.0,
            "win_rate": 55.0, "max_dd": -15.0, "profit_factor": 2.0,
            "n_trades": 10,
        }
        base.update(overrides)
        return base

    def test_positive_score_for_good_strategy(self):
        r = self._make_result()
        assert score(r) > 0

    def test_penalty_for_few_trades(self):
        """Strategies with < 3 trades get a 50% penalty."""
        r_many = self._make_result(n_trades=10)
        r_few = self._make_result(n_trades=2)
        assert score(r_few) < score(r_many)
        assert score(r_few) == pytest.approx(score(r_many) * 0.5)

    def test_higher_sharpe_gives_higher_score(self):
        r_low = self._make_result(sharpe=0.5)
        r_high = self._make_result(sharpe=2.0)
        assert score(r_high) > score(r_low)

    def test_calmar_capped_at_5(self):
        """Extreme calmar ratios should be capped to prevent score explosion."""
        r_normal = self._make_result(calmar=5.0)
        r_extreme = self._make_result(calmar=100.0)
        # Both should yield the same calmar contribution
        assert score(r_normal) == pytest.approx(score(r_extreme))

    def test_infinite_profit_factor_handled(self):
        r = self._make_result(profit_factor=np.inf)
        s = score(r)
        assert np.isfinite(s)


# ═══════════════════════════════════════════════════════════════════════════════
#  PROCESS_TICKER TESTS
# ═══════════════════════════════════════════════════════════════════════════════

class TestProcessTicker:
    def test_with_supplied_df(self, sample_ohlcv):
        """process_ticker with a pre-supplied DataFrame (no yfinance download)."""
        result = process_ticker(
            ticker="TEST",
            initial_cash=100_000,
            start_date="2022-01-01",
            end_date="2024-01-01",
            output_dir="/tmp",
            verbose=False,
            generate_charts=False,
            df=sample_ohlcv,
        )
        assert result is not None
        assert result["ticker"] == "TEST"
        assert "best" in result
        assert "results" in result
        assert "bh" in result
        assert "signal" in result
        assert len(result["results"]) == 12  # 12 strategies
        assert "sigs" in result
        assert result["best"]["label"] in [r["label"] for r in result["results"]]

    def test_insufficient_data_returns_none(self, small_ohlcv):
        """DataFrame with < 252 rows should return None."""
        result = process_ticker(
            ticker="TEST",
            initial_cash=100_000,
            start_date="2023-01-01",
            end_date="2024-01-01",
            output_dir="/tmp",
            verbose=False,
            generate_charts=False,
            df=small_ohlcv,
        )
        assert result is None

    def test_result_has_indicator_snapshot(self, sample_ohlcv):
        result = process_ticker(
            ticker="TEST",
            initial_cash=100_000,
            start_date="2022-01-01",
            end_date="2024-01-01",
            output_dir="/tmp",
            verbose=False,
            generate_charts=False,
            df=sample_ohlcv,
        )
        snap = result.get("indicator_snapshot", {})
        assert "rsi" in snap
        assert "adx" in snap
        assert "macd" in snap
        assert "ema20" in snap

    def test_result_has_signal_duration(self, sample_ohlcv):
        result = process_ticker(
            ticker="TEST",
            initial_cash=100_000,
            start_date="2022-01-01",
            end_date="2024-01-01",
            output_dir="/tmp",
            verbose=False,
            generate_charts=False,
            df=sample_ohlcv,
        )
        sd = result.get("signal_duration", {})
        assert "avg_hold_days" in sd
        assert "current_signal_days" in sd

    def test_strategies_ranked_by_score(self, sample_ohlcv):
        result = process_ticker(
            ticker="TEST",
            initial_cash=100_000,
            start_date="2022-01-01",
            end_date="2024-01-01",
            output_dir="/tmp",
            verbose=False,
            generate_charts=False,
            df=sample_ohlcv,
        )
        scores = [r["score"] for r in result["results"]]
        # Results should be sorted descending by score
        assert scores == sorted(scores, reverse=True)

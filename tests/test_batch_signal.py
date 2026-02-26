"""
Tests for lib/batch_signal.py — signal mapping, transitions, signal series.
"""
import numpy as np
import pandas as pd
import pytest

from lib.batch_signal import (
    _map_signal, _signal_color, _signal_badge,
    _fmt, _fmt_price,
    compute_signal_series, detect_transitions,
)


class TestMapSignal:
    def test_hold_in_position_maps_to_buy(self):
        assert _map_signal("HOLD (in position)") == "BUY (in position)"

    def test_hold_no_position_maps_to_sell(self):
        assert _map_signal("HOLD (no position)") == "SELL (no position)"

    def test_buy_passes_through(self):
        assert _map_signal("BUY") == "BUY"

    def test_sell_passes_through(self):
        assert _map_signal("SELL") == "SELL"

    def test_unknown_passes_through(self):
        assert _map_signal("UNKNOWN") == "UNKNOWN"


class TestSignalColor:
    def test_buy_is_green(self):
        color = _signal_color("BUY")
        assert color == "#00e676"

    def test_sell_is_red(self):
        color = _signal_color("SELL")
        assert color == "#ff1744"

    def test_hold_returns_grey(self):
        color = _signal_color("HOLD")
        assert color == "#9e9e9e"

    def test_buy_in_position_is_green(self):
        assert _signal_color("BUY (in position)") == "#00e676"


class TestSignalBadge:
    def test_returns_html_span(self):
        badge = _signal_badge("BUY")
        assert "<span" in badge
        assert "BUY" in badge
        assert "</span>" in badge


class TestFmt:
    def test_none(self):
        assert _fmt(None) == "—"

    def test_nan(self):
        assert _fmt(float("nan")) == "—"

    def test_inf(self):
        assert _fmt(float("inf")) == "—"

    def test_normal(self):
        assert _fmt(3.14159, 2) == "3.14"

    def test_default_decimals(self):
        assert _fmt(2.5) == "2.5"


class TestFmtPrice:
    def test_us_price(self):
        assert _fmt_price(123.456, "US") == "$123.46"

    def test_kr_price(self):
        result = _fmt_price(75000, "KR")
        assert "75,000" in result

    def test_none_price(self):
        assert _fmt_price(None) == "—"

    def test_nan_price(self):
        assert _fmt_price(float("nan")) == "—"


class TestDetectTransitions:
    def test_no_transitions(self):
        series = [
            (pd.Timestamp("2024-01-01"), "BUY"),
            (pd.Timestamp("2024-01-02"), "BUY"),
            (pd.Timestamp("2024-01-03"), "BUY"),
        ]
        assert detect_transitions(series) == []

    def test_single_transition(self):
        series = [
            (pd.Timestamp("2024-01-01"), "BUY"),
            (pd.Timestamp("2024-01-02"), "SELL"),
        ]
        transitions = detect_transitions(series)
        assert len(transitions) == 1
        assert transitions[0][1] == "BUY"
        assert transitions[0][2] == "SELL"

    def test_multiple_transitions(self):
        series = [
            (pd.Timestamp("2024-01-01"), "BUY"),
            (pd.Timestamp("2024-01-02"), "SELL"),
            (pd.Timestamp("2024-01-03"), "SELL"),
            (pd.Timestamp("2024-01-04"), "BUY"),
        ]
        transitions = detect_transitions(series)
        assert len(transitions) == 2
        assert transitions[0][2] == "SELL"
        assert transitions[1][2] == "BUY"

    def test_empty_series(self):
        assert detect_transitions([]) == []

    def test_single_entry(self):
        series = [(pd.Timestamp("2024-01-01"), "BUY")]
        assert detect_transitions(series) == []


class TestComputeSignalSeries:
    def test_returns_list_of_tuples(self, sample_ohlcv):
        from lib.signal_pro import process_ticker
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
        series = compute_signal_series(result, lookback_days=10)
        assert isinstance(series, list)
        assert len(series) > 0
        # Each entry is (date, signal_str)
        for entry in series:
            assert len(entry) == 2
            assert entry[1] in ("BUY", "SELL")

    def test_lookback_limits_length(self, sample_ohlcv):
        from lib.signal_pro import process_ticker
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
        series = compute_signal_series(result, lookback_days=5)
        # Should be lookback + 1 (extra day for boundary detection)
        assert len(series) <= 7

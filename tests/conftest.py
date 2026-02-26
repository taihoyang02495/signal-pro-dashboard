"""
Shared fixtures for Signal Pro Dashboard tests.
"""
import sys
import os
import pytest
import numpy as np
import pandas as pd

# Ensure lib/ and api/ are importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture
def sample_ohlcv():
    """Generate a synthetic OHLCV DataFrame for testing (500 trading days)."""
    np.random.seed(42)
    n = 500
    dates = pd.bdate_range("2022-01-03", periods=n)
    # Random walk for close prices starting at $100
    returns = np.random.normal(0.0005, 0.02, n)
    close = 100 * np.cumprod(1 + returns)
    high = close * (1 + np.abs(np.random.normal(0, 0.01, n)))
    low = close * (1 - np.abs(np.random.normal(0, 0.01, n)))
    open_ = close * (1 + np.random.normal(0, 0.005, n))
    volume = np.random.randint(1_000_000, 50_000_000, n).astype(float)

    df = pd.DataFrame({
        "Open": open_,
        "High": high,
        "Low": low,
        "Close": close,
        "Volume": volume,
    }, index=dates)
    return df


@pytest.fixture
def small_ohlcv():
    """Small OHLCV DataFrame (100 days) — too short for process_ticker (needs 252)."""
    np.random.seed(99)
    n = 100
    dates = pd.bdate_range("2023-01-02", periods=n)
    close = 50 + np.cumsum(np.random.normal(0, 0.5, n))
    close = np.maximum(close, 1)  # keep positive
    df = pd.DataFrame({
        "Open": close * 0.99,
        "High": close * 1.01,
        "Low": close * 0.98,
        "Close": close,
        "Volume": np.random.randint(100_000, 5_000_000, n).astype(float),
    }, index=dates)
    return df


@pytest.fixture
def api_client():
    """Flask test client for the unified API app."""
    from api.api import app
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


@pytest.fixture
def dashboard_client():
    """Flask test client for the dashboard page app."""
    from api.dashboard_index import app
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client

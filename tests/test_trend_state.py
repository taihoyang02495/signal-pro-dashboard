"""Tests for lib/trend_state.py — the v3 trend display (SMA120 position + SMA20/120 alignment)."""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import trend_state as TS  # noqa: E402


def series(vals, start="2025-01-01"):
    return pd.Series(vals, index=pd.bdate_range(start, periods=len(vals)), dtype=float)


def test_needs_120_sessions():
    assert TS.trend_state(series(np.linspace(100, 110, 119))) is None
    assert TS.trend_state(series(np.linspace(100, 110, 120))) is not None


def test_four_states():
    up = np.linspace(100, 200, 300)
    r = TS.trend_state(series(up))
    assert (r["state"], r["align"], r["above120"]) == ("uptrend", "up", 1)
    # sharp drop after a long rise: close below SMA120, SMA20 still above -> short break
    r = TS.trend_state(series(np.r_[up, [150.0] * 3]))
    assert r["state"] == "short_break" and r["align"] == "up" and r["above120"] == 0
    down = np.linspace(200, 100, 300)
    assert TS.trend_state(series(down))["state"] == "weak"
    # bounce after a long fall: close above SMA120, SMA20 still below -> rebound
    r = TS.trend_state(series(np.r_[down, [160.0] * 3]))
    assert r["state"] == "rebound"


def test_since_and_new_tag():
    up = np.linspace(100, 200, 300)
    s = series(np.r_[up, [150.0] * 3])
    r = TS.trend_state(s)
    dates = [d.strftime("%Y-%m-%d") for d in s.index]
    assert r["state_since"] == dates[-3]
    assert TS.sessions_in_state(r["state_since"], dates) == 3 and TS.is_new(r["state_since"], dates)
    assert r["align_since"] <= dates[0] or r["align_since"] == dates[119]


def test_mom_and_shadow_fields():
    s = series(np.linspace(100, 200, 300))
    r = TS.trend_state(s)
    assert abs(r["mom12_1"] - (s.iloc[-22] / s.iloc[-253] - 1)) < 1e-12
    assert r["above200"] == 1 and r["align50_200"] == "up"
    assert TS.trend_state(series(np.linspace(100, 200, 150)))["above200"] is None


def test_review_onset_only_on_up_to_down():
    assert TS.review_onset("up", "down")
    assert not TS.review_onset("down", "down") and not TS.review_onset(None, "down")


def test_store_and_query_with_mom_percentile():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import sqlite_turso
    from lib import turso_db as T
    sqlite_turso.attach(T)
    T.init_db()
    rows = []
    for i, (t, m) in enumerate([("A", 0.1), ("B", 0.3), ("C", -0.2)]):
        r = TS.trend_state(series(np.linspace(100, 200 - 60 * i, 300)))
        r.update(ticker=t, market="US", mom12_1=m)
        rows.append(r)
    old = dict(rows[0], date="2020-01-02", state="weak")
    T.execute_batch(T.build_trend_multi(rows + [old]))
    got = T.query_trend_states("2099-01-01", "US")
    assert set(got) == {"A", "B", "C"}
    assert (got["C"]["mom_pct"], got["A"]["mom_pct"], got["B"]["mom_pct"]) == (0.0, 50.0, 100.0)
    assert got["A"]["state"] == "uptrend" and got["A"]["state_sessions"] >= 1
    assert T.query_trend_states("2020-01-05", "US")["A"]["state"] == "weak"   # as of a past date


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_") and callable(v):
            v()
            print("ok", k)

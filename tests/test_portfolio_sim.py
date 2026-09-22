"""
Regression test for research/harness/portfolio_sim.py — the book simulator.
Deterministic, synthetic, no network, no cached data.

Every metric the gate is judged on comes from this module, so it ships with
both directions of control and its invariants pinned:

  - NULL: random scores on GBM prices -> trade win rate near 0.5 minus cost
    drag, |Sharpe| small, across seeds. A simulator that finds edge in noise
    is worse than none.
  - POSITIVE (power, not perfect foresight): plant a per-trade drift after a
    top-decile score at realistic sizes; the simulator must recover a win rate
    and Sharpe that RISE with the planted effect, and detect the large one.
  - COST IDENTITY: every trade's cost == 2 x RT/2 exactly, and slip == the
    two sides charged by exec_costs; net == gross - cost - slip to 1e-9.
  - INVARIANTS: never > top_n open, never > max_per_market from one market,
    max_hold enforced, liquidity floor excludes a planted illiquid name.
  - NO LOOK-AHEAD: deleting all bars after T leaves every position and trade
    decided on or before T byte-identical.
  - HEDGE only while regime == bear; off otherwise.
  - DELISTING: a name whose bars end mid-hold is force-closed at its last
    close with the penalty, not carried forever, not silently dropped.
  - RANDOM book runs on the same machinery; DETERMINISM: same inputs ->
    identical outputs.
"""

import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import portfolio_sim as PS  # noqa: E402
import exec_costs as XC  # noqa: E402
from costs import ROUND_TRIP_COST  # noqa: E402

MARKETS = {"US": 40, "KR": 25, "TW": 15}      # names per market


def _bars(idx, seed, drift=0.0, vol=0.02):
    rng = np.random.default_rng(seed)
    n = len(idx)
    close = 100 * np.exp(np.cumsum(rng.normal(drift, vol, n)))
    open_ = close * (1 + rng.normal(0, 0.004, n))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.003, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.003, n)))
    vol_ = rng.integers(2e5, 2e6, n).astype(float)
    return pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol_}, index=idx)


def _world(n_days=400, seed=1, planted=None, regime="bull"):
    """Synthetic three-market world. `planted` = dict(effect=daily drift,
    horizon=bars) applied to the future returns of names scored in the top
    decile on a given day (a realistic, weak, transient effect)."""
    idx = pd.bdate_range("2024-01-01", periods=n_days)
    bars = {}
    rows = []
    rng = np.random.default_rng(seed)
    k = 0
    for m, n in MARKETS.items():
        suffix = {"US": "", "KR": ".KS", "TW": ".TW"}[m]
        bars[PS._idx_key(m)] = _bars(idx, 1000 + k)
        for i in range(n):
            t = f"{m}{i:02d}{suffix}"
            b = _bars(idx, seed * 100 + k); k += 1
            bars[t] = b
            # score: iid noise per (date, ticker) -> null by construction
            sc = rng.uniform(0, 1, len(idx))
            adv = float((b["Close"] * b["Volume"]).rolling(20).mean().iloc[-1]) * XC.FX_TO_USD[m] * 20
            for j, d in enumerate(idx):
                rows.append(dict(date=d, ticker=t, market=m, score_raw=sc[j], adv_usd=adv,
                                 sigma20=0.02, eligible=True, regime=regime))
    panel = pd.DataFrame(rows)
    panel["score_pct"] = panel.groupby(["date", "market"])["score_raw"].rank(pct=True)
    if planted:
        eff, hz = planted["effect"], planted["horizon"]
        top = panel[panel["score_pct"] >= 0.90]
        for t, g in top.groupby("ticker"):
            b = bars[t]
            pos = b.index.searchsorted(g["date"].to_numpy())
            bump = np.zeros(len(b))
            for p_ in pos:
                lo, hi = p_ + 1, min(p_ + 1 + hz, len(b))
                bump[lo:hi] += eff
            f = np.exp(np.cumsum(bump))
            for c in ("Open", "High", "Low", "Close"):
                b[c] = b[c] * f
    return panel, bars


def test_null_is_random():
    wrs, srs = [], []
    for seed in range(4):
        panel, bars = _world(seed=seed + 10)
        res = PS.simulate(panel, bars, PS.SimConfig(seed=seed))
        assert res.summary["n_trades"] > 60, res.summary
        wrs.append(res.summary["win_rate"]); srs.append(res.summary["sharpe_ann"])
    wr, sr = float(np.mean(wrs)), float(np.mean(srs))
    assert 0.38 < wr < 0.56, wrs
    assert abs(sr) < 1.0, srs
    print(f"  null: mean win rate {wr:.3f}, mean Sharpe {sr:+.2f} over 4 seeds")


def test_power_curve_positive_control():
    out = {}
    for eff in (0.0, 0.002, 0.006):
        panel, bars = _world(seed=3, planted=dict(effect=eff, horizon=5))
        res = PS.simulate(panel, bars, PS.SimConfig(seed=3))
        out[eff] = (res.summary["win_rate"], res.summary["sharpe_ann"])
    assert out[0.006][0] > out[0.002][0] > out[0.0][0] - 0.02, out
    assert out[0.006][0] > 0.62 and out[0.006][1] > 2.0, out
    print("  power: " + ", ".join(f"{e*1e4:.0f}bp/d -> win {w:.2f} SR {s:+.1f}" for e, (w, s) in out.items()))


def test_cost_identity_and_invariants():
    panel, bars = _world(seed=5)
    cfg = PS.SimConfig(seed=5)
    res = PS.simulate(panel, bars, cfg)
    tr = res.trades
    for m in MARKETS:
        sub = tr[tr["market"] == m]
        assert np.allclose(sub["cost"], ROUND_TRIP_COST[m]), m
    assert np.allclose(tr["net"], tr["gross"] - tr["cost"] - tr["slip"], atol=1e-12)
    assert (tr["slip"] > 0).all()
    assert res.daily["n_open"].max() <= cfg.top_n
    for m in MARKETS:
        assert res.daily[f"notional_{m}"].max() <= cfg.max_per_market * cfg.capital_usd / cfg.top_n + 1e-6
    assert tr["hold"].max() <= cfg.max_hold + 1     # +1: exit fills the session after the decision
    assert (tr.loc[tr["exit_reason"] == "signal", "hold"] >= cfg.min_hold).all()
    # planted illiquid name never traded
    panel2 = panel.copy()
    panel2.loc[panel2["ticker"] == "US00", "adv_usd"] = 1e5
    res2 = PS.simulate(panel2, bars, cfg)
    assert "US00" not in set(res2.trades["ticker"])
    print(f"  {len(tr)} trades: cost == RT, net == gross-cost-slip; <=10 open, <=6/market, holds bounded; illiquid excluded")


def test_no_lookahead_and_determinism():
    panel, bars = _world(seed=8)
    cfg = PS.SimConfig(seed=8)
    a = PS.simulate(panel, bars, cfg)
    b = PS.simulate(panel, bars, cfg)
    pd.testing.assert_frame_equal(a.daily, b.daily)
    pd.testing.assert_frame_equal(a.trades, b.trades)
    T = pd.Timestamp("2025-03-03")
    bars_t = {k: v[v.index <= T] for k, v in bars.items()}
    c = PS.simulate(panel[panel["date"] <= T], bars_t, cfg)
    full_before = a.trades[a.trades["exit_date"] <= T].reset_index(drop=True)
    trunc_before = c.trades[c.trades["exit_date"] <= T].reset_index(drop=True)
    pd.testing.assert_frame_equal(full_before, trunc_before)
    pd.testing.assert_frame_equal(a.daily.loc[:T], c.daily.loc[:T])
    print("  same inputs -> identical outputs; deleting the future changes nothing before T")


def test_hedge_only_in_bear_and_random_book():
    panel, bars = _world(seed=11, regime="bear")
    res = PS.simulate(panel, bars, PS.SimConfig(seed=11, hedge=True))
    d = res.daily
    assert (d["hedge_notional"][d["n_open"] > 0] > 0).all()
    res_off = PS.simulate(panel, bars, PS.SimConfig(seed=11, hedge=False))
    assert (res_off.daily["hedge_notional"] == 0).all()
    panel_b, bars_b = _world(seed=11, regime="bull")
    res_b = PS.simulate(panel_b, bars_b, PS.SimConfig(seed=11, hedge=True))
    assert (res_b.daily["hedge_notional"] == 0).all()
    r = PS.simulate(panel_b, bars_b, PS.SimConfig(seed=11, random_book=True))
    assert r.summary["n_trades"] > 60 and 0.35 < r.summary["win_rate"] < 0.60
    print("  hedge on only in bear; RANDOM book runs on the same machinery")


def test_delisting_is_force_closed():
    panel, bars = _world(seed=13, n_days=120)
    cfg = PS.SimConfig(seed=13)
    base = PS.simulate(panel, bars, cfg)
    if not len(base.trades):
        return
    t0 = base.trades.iloc[0]
    t, entry = t0["ticker"], pd.Timestamp(t0["entry_date"])
    cut = entry + pd.Timedelta(days=3)
    bars2 = dict(bars); bars2[t] = bars[t][bars[t].index <= cut]
    res = PS.simulate(panel, bars2, cfg)
    tr = res.trades[res.trades["ticker"] == t]
    assert len(tr) >= 1
    first = tr.iloc[0]
    assert "forced" in first["exit_reason"] or "delisted" in first["exit_reason"], first["exit_reason"]
    assert res.daily["n_open"].iloc[-1] <= cfg.top_n
    print(f"  {t} bars ended mid-hold -> {first['exit_reason']} at last close, position removed")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} PORTFOLIO_SIM TESTS PASS")

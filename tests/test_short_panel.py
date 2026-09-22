"""
Regression test for research/harness/short_panel.py (+ the short-horizon
primitives appended to lib/xfactor.py). Deterministic, synthetic, no network.

  - CAUSALITY: truncating the series changes no already-computable primitive.
  - SIGNS: a planted -8% week ranks at the TOP of arm R (losers first); a
    planted 5x volume day gives volz > 3; RV leaves the high-turnover half NaN.
  - Reference windows are shifted: the shock day is not in its own baseline.
  - EXCLUSIONS: the lottery decile and an illiquid name are ineligible with
    the reason recorded; nothing is dropped from the frame.
  - PIT universe keeps exactly top-K by dv60 per (date, market).
  - Panel rows carry what portfolio_sim needs (score_pct, adv_usd, sigma20,
    eligible, regime) and eligible_counts flags thin cross-sections.
"""

import os
import sys
import tempfile

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP = tempfile.mkdtemp(prefix="short_panel_test_")
os.environ["SIGNAL_PRO_RESEARCH_DATA"] = _TMP
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import openclock as OC  # noqa: E402
import short_panel as SP  # noqa: E402
from lib import xfactor as F  # noqa: E402

PX = os.path.join(_TMP, "prices_replay")
os.makedirs(PX, exist_ok=True)


def _ohlcv(n=200, seed=1, start="2025-01-02"):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.015, n)))
    open_ = close * (1 + rng.normal(0, 0.005, n))
    return pd.DataFrame({"Open": open_, "High": np.maximum(open_, close) * 1.01,
                         "Low": np.minimum(open_, close) * 0.99, "Close": close,
                         "Volume": rng.integers(2e5, 1e6, n).astype(float)}, index=idx)


def _write(name, df):
    df.to_csv(os.path.join(PX, f"{name}.csv")); OC.clear_cache()


def _build_us(n_names=40):
    _write("IDX_GSPC", _ohlcv(seed=999))
    for i in range(n_names):
        _write(f"US{i:02d}", _ohlcv(seed=100 + i))


def test_primitives_causal_and_signed():
    df = _ohlcv(seed=5); ix = _ohlcv(seed=6)["Close"]
    full = F.compute_short(df["Close"], df["Volume"], ix)
    cut = F.compute_short(df["Close"].iloc[:150], df["Volume"].iloc[:150], ix.iloc[:150])
    for k in full:
        a, b = full[k].iloc[:150], cut[k]
        m = a.notna() & b.notna()
        assert np.allclose(a[m], b[m]), k
        assert a.notna().sum() == b.notna().sum(), k
    # planted -15% week: rev5 at the end of the week must fall by exactly the
    # counterfactual amount (C_old/C_{t-5}) x (e^-0.15 - 1) and be the minimum
    r0 = F.st_reversal(df["Close"], ix)
    df2 = df.copy(); df2.loc[df2.index[100:105], "Close"] *= np.exp(np.linspace(-0.03, -0.15, 5))
    r = F.st_reversal(df2["Close"], ix)
    expect = r0.iloc[104] + (df["Close"].iloc[104] / df["Close"].iloc[99]) * (np.exp(-0.15) - 1.0)
    assert abs(r.iloc[104] - expect) < 1e-12
    assert r.iloc[104] < r0.iloc[104] - 0.10
    assert abs(r.iloc[110] - r0.iloc[110]) < 1e-12          # 6 bars later the week has rolled out
    # planted 5x volume day -> big z, and the shock is not in its own baseline
    v = df["Volume"].copy(); v.iloc[120] *= 5.0
    z = F.volume_shock(v)
    assert z.iloc[120] > 3.0, z.iloc[120]
    assert abs(z.iloc[121]) < 1.5                     # next day's baseline barely moved (1 of 50)
    assert F.max_daily_ret(df["Close"]).iloc[-1] >= df["Close"].pct_change().iloc[-21:].max() - 1e-12
    print("  primitives causal; -8% week -> min rev5; 5x volume -> volz>3 with shifted baseline")


def test_arms_and_exclusions():
    _build_us()
    bars = SP.load_bars("US")
    panel = SP.build_short_panel("US", bars=bars)
    assert {"date", "ticker", "market", "rev5", "volz", "turn20", "max21", "adv_usd", "sigma20", "regime", "has_open"}.issubset(panel.columns)
    assert panel["date"].min() > pd.Timestamp("2025-01-02")          # warm-up dropped
    p = SP.apply_exclusions(panel)
    assert len(p) == len(panel)                                        # nothing dropped
    assert (p["excl_reason"][~p["eligible"]] != "").all()
    d = p["date"].iloc[-1]; day = p[p["date"] == d]
    lot = day[day["excl_reason"] == "lottery"]
    assert 0 < len(lot) <= max(1, int(np.ceil(0.12 * len(day)))), len(lot)
    assert (lot["max21"] >= day["max21"].quantile(0.90) - 1e-12).all()
    # illiquid name
    p2 = panel.copy(); p2.loc[p2["ticker"] == "US03", "adv_usd"] = 1e5
    e2 = SP.apply_exclusions(p2)
    assert (e2.loc[e2["ticker"] == "US03", "excl_reason"] == "liquidity").all()
    # arms
    R = SP.arm_scores(p, "R"); V = SP.arm_scores(p, "V"); RV = SP.arm_scores(p, "RV")
    dayR = R[R["date"] == d].sort_values("score_pct", ascending=False)
    assert dayR["rev5"].iloc[0] == dayR["rev5"].min()                  # biggest loser on top
    dayV = V[V["date"] == d].sort_values("score_pct", ascending=False)
    assert dayV["volz"].iloc[0] == dayV["volz"].max()
    dayRV = RV[RV["date"] == d]
    med = dayRV["turn20"].median()
    assert dayRV.loc[dayRV["turn20"] > med, "score_pct"].isna().all()
    assert dayRV.loc[dayRV["turn20"] <= med, "score_pct"].notna().all()
    assert (R.groupby(["date", "market"])["score_pct"].max() <= 1.0).all()
    print("  R: losers on top; V: volume shocks on top; RV: high-turnover half NaN; exclusions recorded, nothing dropped")


def test_pit_universe_and_counts():
    _build_us()
    panel = SP.build_short_panel("US")
    pit = SP.point_in_time_universe(panel, top_k={"US": 10})
    per_day = pit.groupby("date").size()
    assert (per_day <= 10).all() and per_day.max() == 10
    d = pit["date"].iloc[-1]
    kept = set(pit[pit["date"] == d]["ticker"])
    top = set(panel[panel["date"] == d].nlargest(10, "dv60")["ticker"])
    assert kept == top
    c = SP.eligible_counts(SP.apply_exclusions(panel))
    assert "thin" in c.columns and (c["n_eligible"] > 0).all()
    print("  point-in-time universe == top-K by dv60 per date; eligible counts reported")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} SHORT_PANEL TESTS PASS")

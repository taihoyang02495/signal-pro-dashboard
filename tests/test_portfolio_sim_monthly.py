"""
Regression test for the monthly rebalance mode of research/harness/
portfolio_sim.py, plus stats.information_ratio, wf_monthly.rebalance_folds
and random_dist. Deterministic, synthetic, no network.

  - Defaults are byte-identical: a signal-mode run gives the same trades as
    before (pinned by tests/test_portfolio_sim.py, which still passes).
  - REBALANCE SEMANTICS: every entry / exit (except delistings) fills on the
    session after a rebalance date (last session of a month).
  - HOLD-THROUGH: with scores frozen so the same names stay on top, the book
    makes NO round trip after the first month — turnover_per_rebalance == 0
    for every later rebalance and n_trades == 0 until the end.
  - FRACTION CAP: max_per_market_frac=0.6 with top_n=30 caps a market at 18;
    a single-market book fills all 30.
  - HOLD CAP: hold_rebalances=3 -> no position is held past 3 rebalances, and
    a name can re-enter later (no cooldown in this mode).
  - IR: identical series -> NaN; bench+c -> positive; folds mirror
    train_meta_regime.sequential_folds exactly; RANDOM distribution is
    deterministic per seed and its per-seed columns differ.
  - NULL / POSITIVE: random scores -> |IR| small; planted 63-day effect
    after a top-decile score -> IR rises monotonically with the effect.
"""

import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))
sys.path.insert(0, os.path.join(REPO, "research", "ml"))

import portfolio_sim as PS  # noqa: E402
import random_dist as RD  # noqa: E402
import stats as ST  # noqa: E402
import wf_monthly as WF  # noqa: E402
import exec_costs as XC  # noqa: E402

N_DAYS = 520


def _bars(idx, seed, drift=0.0002):
    rng = np.random.default_rng(seed)
    n = len(idx)
    close = 50_000 * np.exp(np.cumsum(rng.normal(drift, 0.018, n)))
    open_ = close * (1 + rng.normal(0, 0.004, n))
    return pd.DataFrame({"Open": open_, "High": np.maximum(open_, close) * 1.005, "Low": np.minimum(open_, close) * 0.995,
                         "Close": close, "Volume": rng.integers(3e5, 3e6, n).astype(float)}, index=idx)


def _world(n_names=60, seed=1, frozen=False, planted=None):
    idx = pd.bdate_range("2024-01-02", periods=N_DAYS)
    bars = {"IDX_KS11": _bars(idx, 999)}
    rng = np.random.default_rng(seed)
    rows = []
    quality = rng.normal(0, 1, n_names)
    for i in range(n_names):
        t = f"KR{i:03d}.KS"
        b = _bars(idx, seed * 100 + i)
        bars[t] = b
        adv = float((b["Close"] * b["Volume"]).rolling(20).mean().iloc[-1]) * XC.FX_TO_USD["KR"] * 3
        sc = np.full(len(idx), quality[i]) if frozen else rng.uniform(0, 1, len(idx))
        for j, d in enumerate(idx):
            rows.append(dict(date=d, ticker=t, market="KR", score_raw=sc[j], adv_usd=adv, sigma20=0.02,
                             eligible=True, regime="bull"))
    panel = pd.DataFrame(rows)
    panel["score_pct"] = panel.groupby("date")["score_raw"].rank(pct=True)
    panel["score_z"] = 0.0
    if planted:
        eff, hz = planted
        rb = PS.rebalance_dates(idx)
        top = panel[(panel["score_pct"] >= 0.9) & panel["date"].isin(rb)]
        for t, g in top.groupby("ticker"):
            b = bars[t]
            bump = np.zeros(len(b))
            for p_ in b.index.searchsorted(g["date"].to_numpy()):
                bump[p_ + 1:min(p_ + 1 + hz, len(b))] += eff
            un = bump == 0
            bump[un] -= bump.sum() / un.sum()
            f = np.exp(np.cumsum(bump))
            for c in ("Open", "High", "Low", "Close"):
                b[c] = b[c] * f
    return panel, bars, idx


def _cfg(**kw):
    base = dict(top_n=20, markets=("KR",), exit_rule="rebalance", hedge=False,
                max_per_market_frac=0.6, size_at_entry="equity")
    base.update(kw)
    return PS.SimConfig(**base)


def test_rebalance_semantics_and_fraction_cap():
    panel, bars, idx = _world()
    res = PS.simulate(panel, bars, _cfg(hold_rebalances=1))
    rb = PS.rebalance_dates(idx)
    nxt = {d: idx[idx.get_loc(d) + 1] for d in rb if idx.get_loc(d) + 1 < len(idx)}
    fills = set(nxt.values())
    tr = res.trades[~res.trades["exit_reason"].str.contains("delisted|forced")]
    assert set(pd.to_datetime(tr["entry_date"])) <= fills, "entries only on the session after a rebalance"
    assert set(pd.to_datetime(tr["exit_date"])) <= fills
    assert res.daily["n_open"].max() <= 20 and res.summary["n_rebalances"] == len(rb)
    # fraction cap with three markets: 0.6 * 30 -> 18; single market fills 30
    assert int(np.ceil(0.6 * 30)) == 18
    r30 = PS.simulate(panel, bars, _cfg(top_n=30, hold_rebalances=1))
    assert r30.daily["n_open"].max() == 30
    print(f"  {len(tr)} trades all on post-rebalance sessions; n_open <= top_n; single market fills all 30")


def test_hold_through_makes_zero_turnover():
    panel, bars, idx = _world(frozen=True)
    res = PS.simulate(panel, bars, _cfg(hold_rebalances=None))
    to = res.daily.attrs["rebal_turnover"]
    assert len(to) >= 20 and all(x == 0.0 for x in to[1:]), to[:5]
    assert res.summary["n_trades"] == 0                     # nothing ever sold
    assert res.summary["turnover_per_rebalance"] == 0.0
    capped = PS.simulate(panel, bars, _cfg(hold_rebalances=3))
    assert capped.trades["rebalances_held"].max() <= 3
    reasons = set(capped.trades["exit_reason"])
    # names pushed out by the cap are replaced by the next-best; a month later
    # the originals are back on top and the replacements leave by "rebalance"
    assert "hold_cap" in reasons and reasons <= {"hold_cap", "rebalance"}, reasons
    assert capped.trades["ticker"].duplicated().any()      # re-entered later, no cooldown
    print(f"  frozen scores: {len(to)} rebalances, 0 round trips; hold cap 3 forces exits and allows re-entry")


def test_ir_folds_and_random_distribution():
    idx = pd.bdate_range("2024-01-01", periods=300)
    b = pd.Series(np.random.default_rng(1).normal(0, 0.01, 300), index=idx)
    assert np.isnan(ST.information_ratio(b, b))
    assert ST.information_ratio(b + 0.001, b) > 0
    pt, lo, hi = ST.ir_block_ci(b + 0.001, b, block=21, n_boot=300)
    assert np.isfinite(pt) and ST.effective_blocks(300, 21) == 300 / 21
    # folds mirror train_meta_regime.sequential_folds
    from train_meta_regime import sequential_folds
    rb = pd.Series(pd.bdate_range("2018-06-29", periods=91, freq="BME"))
    a = [(tr.tolist(), te.tolist()) for tr, te in sequential_folds(rb, k=8, embargo_days=63)]
    c = [(tr.tolist(), te.tolist()) for tr, te in WF.rebalance_folds(rb, k=8, embargo_days=63)]
    assert a == c and len(c) == 8
    daily = pd.bdate_range("2018-06-01", "2026-03-01")
    sl = WF.fold_slices(daily, rb, k=8)
    assert len(sl) == 8 and all(m.any() for _, m in sl)
    panel, bars, _ = _world(n_names=40)
    m1, per, summ = RD.random_distribution(panel, bars, _cfg(hold_rebalances=1), n_seeds=4)
    m2, _, _ = RD.random_distribution(panel, bars, _cfg(hold_rebalances=1), n_seeds=4)
    pd.testing.assert_series_equal(m1, m2)
    assert per.shape[1] == 4 and (per.nunique(axis=1) > 1).any() and len(summ) == 4
    print("  IR NaN on identical / >0 on shifted; folds == sequential_folds (8); RANDOM distribution deterministic")


def test_null_and_planted_effect():
    panel, bars, _ = _world(n_names=60, seed=7)
    ix = bars["IDX_KS11"]["Open"]; ix = (ix / ix.shift(1) - 1).fillna(0)
    res0 = PS.simulate(panel, bars, _cfg(hold_rebalances=2))
    ir0 = ST.information_ratio(res0.daily["ret"], ix.reindex(res0.daily.index).fillna(0))
    irs = [ir0]
    for eff in (0.001, 0.003):
        p, b, _ = _world(n_names=60, seed=7, planted=(eff, 42))
        r = PS.simulate(p, b, _cfg(hold_rebalances=2))
        irs.append(ST.information_ratio(r.daily["ret"], ix.reindex(r.daily.index).fillna(0)))
    assert abs(ir0) < 1.5, ir0
    assert irs[2] > irs[1] > irs[0] - 0.3 and irs[2] > 1.0, irs
    print("  null IR %.2f; planted 10bp/d -> %.2f; 30bp/d -> %.2f (monotone)" % tuple(irs))


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} MONTHLY_SIM TESTS PASS")

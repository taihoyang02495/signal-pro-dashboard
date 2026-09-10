"""
Regression test for lib/xfactor.py + research/harness/panel.py — the Stage 1
cross-sectional screen. Deterministic, synthetic, no network or cached data.

Runnable as `python tests/test_xfactor.py` (CI-friendly) or under pytest.

What it guards, and why each matters:
  - market_residuals RECOVERS A KNOWN BETA and strips market correlation.
    If beta estimation drifts, "residual momentum" silently becomes ordinary
    momentum and the whole Stage 1 premise evaporates.
  - residual_momentum has the RIGHT SIGN against a constructed idiosyncratic
    drift, in both directions.
  - CAUSALITY: no factor may be computable before its window has elapsed, and
    appending future bars must not change past values. This is the single most
    important property — a look-ahead here would manufacture edge from nothing.
  - the panel composite is rank-based, bounded, and equal-weight.
  - membership_flips emits the exact evaluator contract.
"""

import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

from lib import xfactor as X  # noqa: E402

TRUE_BETA = 1.6
N = 1400


def _synth(seed=5, beta=TRUE_BETA, idio_mu=0.0004, n=N):
    """A stock built as beta*market + idiosyncratic drift, so both the beta and
    the sign of the residual momentum are known ground truth."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2019-01-01", periods=n)
    rm = rng.normal(0.0003, 0.010, n)
    eps = rng.normal(idio_mu, 0.008, n)
    ix = pd.Series(100 * np.cumprod(1 + rm), index=idx)
    px = pd.Series(100 * np.cumprod(1 + beta * rm + eps), index=idx)
    vol = pd.Series(rng.uniform(1e6, 5e6, n), index=idx)
    return px, ix, vol, pd.Series(rm, index=idx)


def test_beta_recovery():
    px, ix, _, rm = _synth()
    resid, beta = X.market_residuals(px, ix)
    b = beta.dropna().iloc[-1]
    assert abs(b - TRUE_BETA) < 0.05, f"beta {b:.3f} != {TRUE_BETA}"

    raw_corr = abs(px.pct_change().corr(rm))
    res_corr = abs(resid.corr(rm))
    assert raw_corr > 0.8, "synthetic stock should be market-driven"
    assert res_corr < 0.15, f"residual still market-correlated: {res_corr:.3f}"
    assert res_corr < raw_corr / 5, "residualization barely reduced market exposure"
    print("  ✓ test_beta_recovery")


def _synth_regime(recent_mu, seed=5, beta=TRUE_BETA, n=N, recent=260):
    """Flat idiosyncratic drift for the bulk of history, then `recent_mu` over
    the last `recent` bars — i.e. a change in idiosyncratic performance."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2019-01-01", periods=n)
    rm = rng.normal(0.0003, 0.010, n)
    eps = rng.normal(0.0, 0.008, n)
    eps[-recent:] += recent_mu
    ix = pd.Series(100 * np.cumprod(1 + rm), index=idx)
    px = pd.Series(100 * np.cumprod(1 + beta * rm + eps), index=idx)
    return px, ix


def test_residual_momentum_is_relative_not_absolute():
    """A CONSTANT idiosyncratic drift must NOT register as residual momentum.

    The rolling market-model intercept absorbs constant alpha by construction,
    which is correct per Blitz/Huij/Martens: the 36-month estimation window
    includes an intercept, so residual momentum measures RECENT idiosyncratic
    performance relative to that long-run norm — not the level of alpha itself.

    This is a real and easily-misread property, so it is pinned by a test: if
    someone "fixes" it by dropping the intercept, the factor silently becomes a
    long-run alpha ranking and stops being momentum.
    """
    px_up, ix = _synth(idio_mu=+0.0006)[0], _synth(idio_mu=+0.0006)[1]
    px_dn = _synth(idio_mu=-0.0006)[0]
    up = X.residual_momentum(X.market_residuals(px_up, ix)[0]).dropna().iloc[-1]
    dn = X.residual_momentum(X.market_residuals(px_dn, ix)[0]).dropna().iloc[-1]
    assert abs(up - dn) < 1e-6, (
        "constant alpha leaked into residual momentum — the intercept is not "
        f"absorbing it ({up:.4f} vs {dn:.4f})")
    print("  ✓ test_residual_momentum_is_relative_not_absolute")


def test_residual_momentum_sign():
    """A CHANGE in idiosyncratic performance must register with the right sign."""
    px_up, ix = _synth_regime(+0.0015)
    px_dn, _ = _synth_regime(-0.0015)
    up = X.residual_momentum(X.market_residuals(px_up, ix)[0]).dropna().iloc[-1]
    dn = X.residual_momentum(X.market_residuals(px_dn, ix)[0]).dropna().iloc[-1]
    assert up > 0, f"recent idio outperformance gave rmom {up:.3f}"
    assert dn < 0, f"recent idio underperformance gave rmom {dn:.3f}"
    assert up > dn, "residual momentum must order the two regimes"
    print("  ✓ test_residual_momentum_sign")


def test_causality_no_lookahead():
    """Truncating the series must not change any value that was already
    computable. If it does, the factor is reading the future."""
    px, ix, vol, _ = _synth()
    cut = 1200
    full = X.compute_all(px, vol, ix)
    trunc = X.compute_all(px.iloc[:cut], vol.iloc[:cut], ix.iloc[:cut])
    for key in ("f1", "f2_raw", "f3", "s21_raw"):
        a = full[key].iloc[:cut].dropna()
        b = trunc[key].dropna()
        common = a.index.intersection(b.index)
        assert len(common) > 50, f"{key}: too few comparable points ({len(common)})"
        diff = (a.loc[common] - b.loc[common]).abs().max()
        assert diff < 1e-8, f"{key} changed when future bars were added: {diff}"
    print("  ✓ test_causality_no_lookahead")


def test_warmup_window():
    """Nothing may be computable before its window has elapsed."""
    px, ix, vol, _ = _synth()
    f = X.compute_all(px, vol, ix)
    assert f["f1"].iloc[:X.BETA_WINDOW].isna().all(), "f1 leaks before beta window"
    assert f["s21_raw"].iloc[:X.FORM].isna().all(), "s21_raw leaks before formation"
    assert f["dv60"].iloc[:X.DV_WINDOW - 1].isna().all(), "dv60 leaks before window"
    print("  ✓ test_warmup_window")


def test_consistency_bounded():
    px, ix, _, _ = _synth()
    c = X.residual_consistency(X.market_residuals(px, ix)[0]).dropna()
    assert len(c) > 0 and c.between(0, 1).all(), "consistency must lie in [0,1]"
    print("  ✓ test_consistency_bounded")


def test_rank_helpers():
    s = pd.Series([1.0, 2.0, 3.0, 4.0, np.nan])
    r = X.pct_rank(s)
    assert r.dropna().between(0, 1).all(), "pct_rank out of [0,1]"
    assert r.isna().iloc[-1], "pct_rank must preserve NaN"
    assert r.iloc[0] < r.iloc[-2], "pct_rank must be monotone"
    # constant series must not explode
    z = X.zscore(pd.Series([5.0] * 4))
    assert np.isfinite(z).all() and (z == 0).all(), "zscore of a constant must be 0"
    print("  ✓ test_rank_helpers")


def _panel_frame(n_names=40, n_days=6, seed=3):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2026-02-02", periods=n_days)
    rows = []
    for d in dates:
        for i in range(n_names):
            rows.append({"date": d, "ticker": f"T{i:03d}", "market": "US",
                         "f1": rng.normal(), "f2": rng.normal(),
                         "f3": rng.uniform(0, 1),
                         "dv60": float(rng.lognormal(18, 1.5)),
                         "s21_raw": rng.normal()})
    return pd.DataFrame(rows)


def test_panel_composite_and_flips():
    import panel as PN

    pan = _panel_frame()
    neu = PN.neutralize(pan)
    assert len(neu) == len(pan), "neutralize must not drop rows"
    assert "size_bucket" in neu.columns, "size terciles missing"
    assert neu["size_bucket"].nunique() <= PN.SIZE_BUCKETS

    comp = PN.composite(neu)
    xp = comp["xs_pct"].dropna()
    assert xp.between(0, 1).all(), "xs_pct out of [0,1]"
    assert comp["xs_decile"].dropna().between(1, 10).all(), "decile out of 1..10"
    # Composite is computed WITHIN each cross-section, so every date must span
    # the full range — a global rank would be a subtle, invisible bug.
    for _, g in comp.groupby("date"):
        assert g["xs_pct"].max() > 0.9 and g["xs_pct"].min() < 0.1, \
            "composite not ranked within (date, market)"

    fl = PN.membership_flips(comp)
    assert set(["date", "ticker", "market", "to_signal"]).issubset(fl.columns), \
        "membership_flips must emit the evaluator contract"
    if len(fl):
        assert (fl["to_signal"] == "BUY").all(), "membership flips are entries"
        assert fl["date"].astype(str).str.match(r"\d{4}-\d{2}-\d{2}").all(), \
            "date must be YYYY-MM-DD"
    print("  ✓ test_panel_composite_and_flips")


def test_equal_weight_no_hidden_params():
    """The composite must be a plain equal-weight mean of leg ranks — the repo's
    own history is that tuned weights win TRAIN and die TEST."""
    import panel as PN

    pan = _panel_frame(n_names=30, n_days=2)
    c3 = PN.composite(pan, legs=("f1", "f2", "f3"))
    manual = pd.concat(
        [pan.groupby(["date", "market"])[leg].transform(X.pct_rank)
         for leg in ("f1", "f2", "f3")], axis=1).mean(axis=1)
    assert np.allclose(c3["xs_score"].to_numpy(), manual.to_numpy(),
                       equal_nan=True), "composite is not an equal-weight mean"
    print("  ✓ test_equal_weight_no_hidden_params")


def test_scramble_canary_semantics():
    """A leakage canary must permute the SCORE, not the date labels.

    This pins a bug found by actually running panel_bakeoff: permuting `date`
    only reshuffles which rows are grouped together, while every row keeps its
    own matched (score, return) pair — so the association survives and the
    canary cheerfully reports the real IC back at you (observed +0.203 against
    a real +0.207). Only breaking the score/return correspondence tests
    anything. If this test ever fails, the canary has stopped being a canary.
    """
    import signal_eval as SE

    rng = np.random.default_rng(2)
    n_days, n_names = 12, 40
    rows = []
    for d in pd.bdate_range("2026-01-05", periods=n_days):
        s = rng.normal(size=n_names)
        rows += [{"date": d, "market": "US", "ticker": f"T{i}",
                  "_score": s[i],
                  # return correlated with score -> a real, detectable IC
                  "fwd_10d_rel": 0.8 * s[i] + rng.normal(0, 0.5),
                  "label": int(s[i] > 0)} for i in range(n_names)]
    df = pd.DataFrame(rows)
    score = df["_score"].to_numpy(float)

    real = SE.relative_metrics(df, score, min_flips=10)["rank_ic"]
    assert real > 0.4, f"fixture should have a strong real IC, got {real:.3f}"

    # WRONG canary — permuting date labels leaves the pairing intact.
    bad = df.copy()
    bad["date"] = rng.permutation(bad["date"].to_numpy())
    bad_ic = SE.relative_metrics(bad, score, min_flips=10)["rank_ic"]
    assert bad_ic > 0.3, (
        "permuting dates should NOT destroy the signal — if it does, this "
        "test's premise is wrong")

    # RIGHT canary — permute the score within each cross-section.
    shuf = score.copy()
    for _, gi in df.groupby(["date", "market"]).indices.items():
        gi = np.asarray(gi)
        shuf[gi] = rng.permutation(score[gi])
    good_ic = SE.relative_metrics(df, shuf, min_flips=10)["rank_ic"]
    assert abs(good_ic) < 0.15, f"scrambled IC should collapse, got {good_ic:+.3f}"
    assert abs(good_ic) < abs(real) / 3, "scramble barely reduced the IC"
    print("  ✓ test_scramble_canary_semantics")


def main():
    test_beta_recovery()
    test_residual_momentum_is_relative_not_absolute()
    test_residual_momentum_sign()
    test_causality_no_lookahead()
    test_warmup_window()
    test_consistency_bounded()
    test_rank_helpers()
    test_panel_composite_and_flips()
    test_equal_weight_no_hidden_params()
    test_scramble_canary_semantics()
    print("ALL XFACTOR TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

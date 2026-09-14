"""
xfactor.py — cross-sectional factor math. Pure functions, no I/O, no DB.

Canonical home for the Stage 1 factor definitions. `research/harness/factors.py`
imports FROM here rather than reimplementing, matching the convention
`research/harness/candidates.py` already uses for the indicator helpers
("reuses the production helpers so there is zero indicator drift"). Drift is
then impossible by construction rather than something a parity test has to
catch after the fact.

House style follows lib/selection.py: pure logic, importable from both the
Vercel bundle and the GitHub Action, no side effects at import.

The factors
-----------
Everything in this repo is a TIME-SERIES signal on one ticker, scored against a
raw index subtraction. There is no cross-sectional ranking and no risk
neutralization anywhere. These three legs supply both.

  F1  residual momentum       Blitz, Huij & Martens (2011); Blitz, Hanauer &
                              Vidojevic (2017). Momentum on the return left
                              after regressing out market exposure — roughly
                              2x the risk-adjusted profit of total-return
                              momentum with about half the crash risk, and it
                              subsumes total-return momentum in spanning tests.
                              Distinct from S2/S12, which use roc_12_1 only as
                              a binary time-series gate, never a
                              cross-sectional rank and never beta-adjusted.
  F2  low idiosyncratic vol   the defensive leg. Bear power is this program's
                              binding constraint, and this is the one leg with
                              a documented bear tilt. Free — reuses F1's
                              residual series.
  F3  residual consistency    path quality, orthogonal to F1's level
                              (Da, Gurun & Warachka 2014). Also free.

Every constant is a LITERATURE DEFAULT, never fitted on this data:
    BETA_WINDOW 756   3y rolling beta estimation
    FORM        252   12-month formation
    SKIP         21   skip the most recent month (short-term reversal)

All windows END at t and formation windows are shift(SKIP)-ed, so every value
is causal.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

BETA_WINDOW = 756
FORM = 252
SKIP = 21
IDIO_VOL_WINDOW = 252
DV_WINDOW = 60


def market_residuals(px: pd.Series, ix: pd.Series,
                     window: int = BETA_WINDOW) -> tuple[pd.Series, pd.Series]:
    """Rolling market-model residuals and betas.

        beta_t  = rollcov(r_i, r_m) / rollvar(r_m)      (window ending at t)
        alpha_t = rollmean(r_i) - beta_t * rollmean(r_m)
        resid_t = r_i,t - alpha_t - beta_t * r_m,t

    Vectorized through rolling moments rather than a per-bar regression: on a
    500-name x 2000-bar panel the loop form is minutes, this is milliseconds.

    Returns (resid, beta); both NaN until `window` joint observations exist.
    """
    r_i = px.astype(float).pct_change()
    r_m = ix.astype(float).pct_change().reindex(r_i.index)

    joint = pd.DataFrame({"i": r_i, "m": r_m}).dropna()
    if len(joint) < window + 1:
        nan = pd.Series(np.nan, index=px.index)
        return nan, nan.copy()

    mi = joint["i"].rolling(window).mean()
    mm = joint["m"].rolling(window).mean()
    cov = (joint["i"] * joint["m"]).rolling(window).mean() - mi * mm
    var = (joint["m"] ** 2).rolling(window).mean() - mm ** 2

    beta = cov / var.replace(0.0, np.nan)
    alpha = mi - beta * mm
    resid = joint["i"] - alpha - beta * joint["m"]

    return resid.reindex(px.index), beta.reindex(px.index)


def residual_momentum(resid: pd.Series, form: int = FORM,
                      skip: int = SKIP) -> pd.Series:
    """Formation-window residual sum scaled by its own std, skipping the most
    recent month.

    The std scaling is what makes names comparable — it is effectively a
    t-statistic, so cross-sectional volatility differences are already divided
    out. That is why the panel does NOT add a separate vol neutralization: it
    would double-count against the F2 leg.
    """
    w = form - skip
    num = resid.rolling(w).sum().shift(skip)
    den = resid.rolling(w).std().shift(skip)
    return num / den.replace(0.0, np.nan)


def idio_vol(resid: pd.Series, window: int = IDIO_VOL_WINDOW) -> pd.Series:
    """Annualized idiosyncratic volatility (F2's input, negated at panel level).

    The shelved S22 used TOTAL volatility; on residuals this is the correct
    construction and it costs nothing extra.
    """
    return resid.rolling(window).std() * np.sqrt(252)


def residual_consistency(resid: pd.Series, form: int = FORM,
                         skip: int = SKIP) -> pd.Series:
    """Share of formation-window months with a positive cumulative residual.

    Information-discreteness proxy: a path that grinds up steadily is a
    different object from one that gapped once, even at identical total
    momentum.
    """
    w = form - skip
    monthly = resid.rolling(21).sum()
    return (monthly > 0).astype(float).rolling(w).mean().shift(skip)


def dollar_volume(close: pd.Series, volume: pd.Series,
                  window: int = DV_WINDOW) -> pd.Series:
    """Median daily dollar volume — the size / liquidity proxy.

    Deliberately not market_cap: daily_snapshots.market_cap only starts
    2026-03-13 while the research panel spans 2022-2026, and no share-count
    column exists to reconstruct point-in-time cap. This is computable for the
    whole window from prices alone. The proxy is VALIDATED against market_cap
    on the overlap (panel.validate_size_proxy), not assumed.
    """
    return (close.astype(float) * volume.astype(float)).rolling(window).median()


def zscore(s: pd.Series) -> pd.Series:
    """Cross-sectional z-score, NaN-safe and constant-safe."""
    mu, sd = s.mean(), s.std(ddof=0)
    if not np.isfinite(sd) or sd == 0:
        return pd.Series(0.0, index=s.index).where(s.notna())
    return (s - mu) / sd


def pct_rank(s: pd.Series) -> pd.Series:
    """Cross-sectional percentile rank in [0,1].

    Rank rather than raw z so the distribution is stable across dates and
    markets and a single outlier cannot dominate the composite — the failure
    mode that unbounded CAGR caused in score().
    """
    return s.rank(pct=True, na_option="keep")


def compute_all(close: pd.Series, volume: pd.Series,
                index_close: pd.Series) -> dict[str, pd.Series]:
    """All per-ticker factor series for one name."""
    resid, beta = market_residuals(close, index_close)
    return {
        "f1": residual_momentum(resid),
        "f2_raw": idio_vol(resid),
        "f3": residual_consistency(resid),
        "beta": beta,
        "dv60": dollar_volume(close, volume),
        # Reference arm: the shelved S21's raw 12-1 total-return momentum,
        # carried so F1-vs-S21_raw tests Blitz's subsumption claim on THIS
        # data instead of assuming it.
        "s21_raw": (close.shift(SKIP) / close.shift(FORM) - 1.0),
    }

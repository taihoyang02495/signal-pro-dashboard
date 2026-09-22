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


# ── Short-horizon primitives (weekly technical screen, step 6) ───────────────
#
# Pure, causal, no I/O. Every constant is a literature default or a
# data-sufficiency rail; none is chosen from this data.
#
#   REV_N   5   one trading week — Lehmann (1990) weekly reversal; Jegadeesh
#               (1990) is the monthly version
#   VOL_REF 50  Gervais, Kaniel & Mingelgrin (2001) reference window for the
#               high-volume return premium
#   MAX_N   21  Bali, Cakici & Whitelaw (2011) one-month MAX
#   ADV_N   20  20-day dollar ADV for the liquidity floor (mean, not median:
#               participation is against average traded value)
#   TURN_N  20  turnover reference for the Medhat-Schmeling (2022) split
#
# The reference windows are SHIFTED BY ONE BAR so day t's own value never sits
# in its own baseline (a volume shock measured against a window that contains
# the shock is understated by construction).

REV_N = 5
VOL_REF = 50
MAX_N = 21
ADV_N = 20
TURN_N = 20


def st_reversal(close: pd.Series, index_close: pd.Series, n: int = REV_N) -> pd.Series:
    """Index-adjusted n-day return: (C_t/C_{t-n} - 1) - (I_t/I_{t-n} - 1).

    The reversal SIGNAL is the negative of this (ranked ascending, losers on
    top). Index subtraction instead of a rolling beta: no estimation window,
    so the panel starts after n bars, and no fitted parameter.
    """
    c = close.astype(float)
    ix = index_close.astype(float).reindex(c.index)
    return (c / c.shift(n) - 1.0) - (ix / ix.shift(n) - 1.0)


def volume_shock(volume: pd.Series, ref: int = VOL_REF) -> pd.Series:
    """z-score of log volume against the PRIOR ref-day window (shift(1))."""
    lv = np.log(volume.astype(float).clip(lower=1.0))
    base = lv.shift(1).rolling(ref)
    mu, sd = base.mean(), base.std(ddof=0)
    out = (lv - mu) / sd
    return out.where(sd > 0)


def turnover_ratio(volume: pd.Series, n: int = TURN_N) -> pd.Series:
    """Today's volume relative to its prior n-day mean — the low/high-turnover
    split for the RV arm. Shifted reference, like volume_shock."""
    v = volume.astype(float)
    base = v.shift(1).rolling(n).mean()
    return (v / base).where(base > 0)


def max_daily_ret(close: pd.Series, n: int = MAX_N) -> pd.Series:
    """Max single-day return over the trailing n bars (inclusive of t)."""
    r = close.astype(float).pct_change()
    return r.rolling(n).max()


def adv(close: pd.Series, volume: pd.Series, n: int = ADV_N) -> pd.Series:
    """Mean daily dollar volume over the trailing n bars, in local currency."""
    return (close.astype(float) * volume.astype(float)).rolling(n).mean()


def realized_sigma(close: pd.Series, n: int = ADV_N) -> pd.Series:
    """Std of daily returns over the trailing n bars (for the impact term)."""
    return close.astype(float).pct_change().rolling(n).std(ddof=0)


def compute_short(close: pd.Series, volume: pd.Series,
                  index_close: pd.Series) -> dict:
    """All short-horizon primitives for one name, aligned on close.index."""
    return {
        "rev5": st_reversal(close, index_close),
        "volz": volume_shock(volume),
        "turn20": turnover_ratio(volume),
        "max21": max_daily_ret(close),
        "adv20": adv(close, volume),
        "sigma20": realized_sigma(close),
    }


# ── KR monthly-book legs (research/results/monthly_kr_prereg.md) ─────────────
#
# Pure, causal, literature defaults. Inputs are per-name daily Series
# aligned on the same index; KRX-stamped fundamentals (BPS/EPS/DPS) are
# point-in-time as published (annual-basis, stale-but-PIT — see the prereg).
#
#   FLOW_N  (20, 60)  foreign / institutional net buy summed over 1 and 3
#                     months, scaled by market cap
#   VOL_N   252       one-year realized vol (Blitz–van Vliet use 3y; data
#                     starts 2017, so 1y — stated, not tuned)
#   HIGH_N  252       George–Hwang 52-week high

FLOW_N = (20, 60)
VOL_N = 252
HIGH_N = 252


def book_to_price(bps: pd.Series, close: pd.Series) -> pd.Series:
    """B/P = BPS / close; non-positive book -> NaN (not a 'cheap' name)."""
    b = bps.astype(float).where(bps.astype(float) > 0)
    return b / close.astype(float)


def earnings_yield(eps: pd.Series, close: pd.Series) -> pd.Series:
    """E/P = EPS / close, SIGN KEPT: loss-makers rank at the bottom."""
    return eps.astype(float) / close.astype(float)


def div_yield(dps: pd.Series, close: pd.Series) -> pd.Series:
    return dps.astype(float).clip(lower=0) / close.astype(float)


def flow_ratio(net_krw: pd.Series, mcap: pd.Series, n: int) -> pd.Series:
    """Rolling n-day sum of net buy (KRW) / market cap (KRW)."""
    return net_krw.astype(float).rolling(n, min_periods=n).sum() / mcap.astype(float)


def total_vol(close: pd.Series, n: int = VOL_N) -> pd.Series:
    """Annualised std of daily returns over n bars (the LOWVOL leg is −this)."""
    return close.astype(float).pct_change().rolling(n, min_periods=int(n * 0.8)).std(ddof=0) * np.sqrt(252)


def high52(close: pd.Series, high: pd.Series, n: int = HIGH_N) -> pd.Series:
    """close / rolling max(high, n) — proximity to the 52-week high."""
    return close.astype(float) / high.astype(float).rolling(n, min_periods=int(n * 0.8)).max()


def log_mcap(mcap: pd.Series) -> pd.Series:
    return np.log(mcap.astype(float).where(mcap.astype(float) > 0))


def compute_kr(close: pd.Series, high: pd.Series, volume: pd.Series, mcap: pd.Series,
               bps: pd.Series, eps: pd.Series, dps: pd.Series,
               foreign_net: pd.Series, inst_net: pd.Series) -> dict:
    """All KR legs for one name, aligned on close.index. Raw values only;
    ranking happens within the date cross-section in kr_panel."""
    f = {
        "bp": book_to_price(bps, close),
        "ep": earnings_yield(eps, close),
        "dy": div_yield(dps, close),
        "flow_f20": flow_ratio(foreign_net, mcap, FLOW_N[0]),
        "flow_f60": flow_ratio(foreign_net, mcap, FLOW_N[1]),
        "flow_i60": flow_ratio(inst_net, mcap, FLOW_N[1]),
        "vol252": total_vol(close),
        "high52": high52(close, high),
        "mom": close.astype(float).shift(SKIP) / close.astype(float).shift(FORM) - 1.0,
        "log_mcap": log_mcap(mcap),
        "adv20": adv(close, volume),
        "sigma20": realized_sigma(close),
        "max21": max_daily_ret(close),
    }
    return f

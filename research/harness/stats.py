"""
stats.py — the statistics the weekly screen is judged with, each shipped with
a correctly specified null.

Why this module exists: the harness's existing tools were wrong in three
places that matter for a portfolio-level test. signal_eval._boot_mean_ci
resamples overlapping forward windows iid (too narrow); evaluator.compare
resamples candidate and baseline INDEPENDENTLY despite the module docstring
calling it paired; panel_bakeoff fed deflated_sharpe the variance of returns
where the estimator wants the variance of Sharpes ACROSS trials. And
Benjamini-Hochberg was promised in three docstrings and implemented nowhere.

Conventions:
  - Inputs that are time series must be ordered; block bootstraps resample
    contiguous blocks (circular) so serial dependence from overlapping holds
    survives into the CI.
  - Paired comparisons resample the aligned DIFFERENCE series.
  - Sharpe helpers are per-period; annualise explicitly.
  - dsr_from_arms takes the list of arm Sharpes, so passing a return variance
    is impossible by signature.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

_Z95 = 1.959963984540054


# ── bootstraps ────────────────────────────────────────────────────────────────

def _blocks(n: int, block: int, n_boot: int, rng) -> np.ndarray:
    """(n_boot, n) index matrix of circular block-bootstrap resamples."""
    block = max(1, min(int(block), n))
    n_blocks = int(np.ceil(n / block))
    starts = rng.integers(0, n, size=(n_boot, n_blocks))
    offs = np.arange(block)
    idx = (starts[:, :, None] + offs[None, None, :]) % n
    return idx.reshape(n_boot, -1)[:, :n]


def block_boot_ci(x, stat=np.mean, block: int = 10, n_boot: int = 2000,
                  seed: int = 7, alpha: float = 0.05):
    """Circular block bootstrap CI of stat(x) over an ORDERED series.

    Returns (point, lo, hi, dist). block = the longest dependence you expect
    (the max hold, for a book of overlapping trades). Requires >= 2*block obs;
    below that returns NaNs rather than a CI that would be fiction.
    """
    a = np.asarray(pd.Series(x).dropna(), dtype=float)
    n = len(a)
    if n < 2 * max(1, block) or n < 5:
        return (float(stat(a)) if n else np.nan, np.nan, np.nan, np.array([]))
    rng = np.random.default_rng(seed)
    idx = _blocks(n, block, n_boot, rng)
    dist = np.array([stat(a[i]) for i in idx])
    return (float(stat(a)), float(np.percentile(dist, 100 * alpha / 2)),
            float(np.percentile(dist, 100 * (1 - alpha / 2))), dist)


def iid_boot_ci(x, stat=np.mean, n_boot: int = 2000, seed: int = 7, alpha: float = 0.05):
    """Plain iid bootstrap — here only so tests can show block > iid on AR(1)."""
    a = np.asarray(pd.Series(x).dropna(), dtype=float)
    n = len(a)
    if n < 5:
        return (float(stat(a)) if n else np.nan, np.nan, np.nan, np.array([]))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    dist = np.array([stat(a[i]) for i in idx])
    return (float(stat(a)), float(np.percentile(dist, 100 * alpha / 2)),
            float(np.percentile(dist, 100 * (1 - alpha / 2))), dist)


def paired_block_delta(a, b, block: int = 10, n_boot: int = 2000, seed: int = 7):
    """Mean of (a - b) on the shared index with a block-bootstrap CI.

    a and b are Series indexed by date (or equal-length arrays). Alignment is
    inner: only dates both have. Resampling the DIFFERENCE is what makes this
    paired — identical inputs give exactly (0, 0, 0).
    """
    sa, sb = pd.Series(a), pd.Series(b)
    if isinstance(a, pd.Series) and isinstance(b, pd.Series):
        sa, sb = sa.align(sb, join="inner")
    d = (sa.to_numpy(float) - sb.to_numpy(float))
    d = d[np.isfinite(d)]
    if len(d) == 0:
        return (np.nan, np.nan, np.nan)
    if np.all(d == 0):
        return (0.0, 0.0, 0.0)
    pt, lo, hi, _ = block_boot_ci(d, np.mean, block=block, n_boot=n_boot, seed=seed)
    return (pt, lo, hi)


def boot_pvalue(dist, null: float = 0.0) -> float:
    """Two-sided bootstrap p-value of a statistic's resampling distribution vs null."""
    d = np.asarray(dist, dtype=float)
    if len(d) == 0:
        return np.nan
    p_lo = float(np.mean(d <= null))
    p_hi = float(np.mean(d >= null))
    return float(min(1.0, 2.0 * min(p_lo, p_hi)))


# ── proportions & multiplicity ────────────────────────────────────────────────

def wilson_ci(k: int, n: int, z: float = _Z95):
    """Wilson score interval for a proportion. Returns (p, lo, hi)."""
    if n <= 0:
        return (np.nan, np.nan, np.nan)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (p, max(0.0, c - h), min(1.0, c + h))


def bh_reject(pvals, q: float = 0.10) -> np.ndarray:
    """Benjamini-Hochberg: boolean mask of rejections at FDR q (NaN p -> False)."""
    p = np.asarray(pvals, dtype=float)
    out = np.zeros(len(p), dtype=bool)
    ok = np.isfinite(p)
    m = int(ok.sum())
    if m == 0:
        return out
    order = np.argsort(p[ok])
    ps = p[ok][order]
    thresh = q * (np.arange(1, m + 1) / m)
    below = np.where(ps <= thresh)[0]
    if len(below):
        kmax = below.max()
        rej = np.zeros(m, dtype=bool)
        rej[order[:kmax + 1]] = True
        out[np.where(ok)[0]] = rej
    return out


# ── portfolio series ──────────────────────────────────────────────────────────

def sharpe(daily) -> float:
    """Per-period Sharpe (mean/std, ddof=1). NaN if < 2 obs or zero variance."""
    a = np.asarray(pd.Series(daily).dropna(), dtype=float)
    if len(a) < 2:
        return np.nan
    s = a.std(ddof=1)
    return float(a.mean() / s) if s > 0 else np.nan


def sharpe_annualized(daily, periods: int = 252) -> float:
    s = sharpe(daily)
    return float(s * np.sqrt(periods)) if np.isfinite(s) else np.nan


def max_drawdown(daily) -> float:
    """Max peak-to-trough drawdown of the compounded equity curve (<= 0)."""
    a = np.asarray(pd.Series(daily).fillna(0.0), dtype=float)
    if len(a) == 0:
        return np.nan
    eq = np.cumprod(1.0 + a)
    peak = np.maximum.accumulate(eq)
    return float(np.min(eq / peak - 1.0))


# ── deflated Sharpe ───────────────────────────────────────────────────────────

def _norm_ppf(p: float) -> float:
    from scipy.stats import norm
    return float(norm.ppf(p))


def _norm_cdf(x: float) -> float:
    from scipy.stats import norm
    return float(norm.cdf(x))


def dsr_from_arms(sr: float, n: int, arm_sharpes, skew: float = 0.0,
                  kurt: float = 3.0) -> float:
    """Deflated Sharpe Ratio (Bailey & Lopez de Prado 2014): P(true SR > 0)
    after deflating for the number of arms tried.

    sr           per-period Sharpe of the arm being judged (e.g. daily)
    n            number of return observations behind sr
    arm_sharpes  per-period Sharpes of ALL arms tried (same period as sr);
                 their count and variance set the expected max under the null
    skew, kurt   of the arm's returns (defaults: Gaussian)

    The expected-maximum term uses the variance ACROSS arms — passing a return
    variance here is the mistake panel_bakeoff.py made, and this signature
    makes it impossible.
    """
    arms = np.asarray([x for x in np.atleast_1d(arm_sharpes) if np.isfinite(x)], dtype=float)
    N = len(arms)
    if not np.isfinite(sr) or n < 10 or N < 2:
        return np.nan
    var_arms = float(np.var(arms, ddof=1))
    if var_arms <= 0:
        return np.nan
    gamma = 0.5772156649015329
    sr0 = np.sqrt(var_arms) * ((1 - gamma) * _norm_ppf(1 - 1.0 / N)
                               + gamma * _norm_ppf(1 - 1.0 / (N * np.e)))
    denom = np.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4.0 * sr * sr))
    z = (sr - sr0) * np.sqrt(n - 1) / denom
    return _norm_cdf(z)


# ── information ratio & effective sample (monthly KR book) ───────────────────

def information_ratio(port, bench, periods: int = 252) -> float:
    """Annualised mean/std of (port − bench) on the shared index. NaN if the
    difference has no variance or fewer than 2 observations."""
    sa, sb = pd.Series(port), pd.Series(bench)
    if isinstance(port, pd.Series) and isinstance(bench, pd.Series):
        sa, sb = sa.align(sb, join="inner")
    d = (sa.to_numpy(float) - sb.to_numpy(float))
    d = d[np.isfinite(d)]
    if len(d) < 2:
        return np.nan
    sd = d.std(ddof=1)
    return float(d.mean() / sd * np.sqrt(periods)) if sd > 0 else np.nan


def ir_block_ci(port, bench, block: int = 21, n_boot: int = 2000, seed: int = 7, periods: int = 252):
    """(IR, lo, hi) by circular block bootstrap over the DIFFERENCE series."""
    sa, sb = pd.Series(port), pd.Series(bench)
    if isinstance(port, pd.Series) and isinstance(bench, pd.Series):
        sa, sb = sa.align(sb, join="inner")
    d = (sa.to_numpy(float) - sb.to_numpy(float))
    d = d[np.isfinite(d)]
    stat = lambda x: (x.mean() / x.std(ddof=1) * np.sqrt(periods)) if len(x) > 1 and x.std(ddof=1) > 0 else np.nan
    pt, lo, hi, _ = block_boot_ci(d, stat, block=block, n_boot=n_boot, seed=seed)
    return (pt, lo, hi)


def effective_blocks(n: int, block: int) -> float:
    """n / block — the honest count of independent pieces behind a block CI.
    Printed on every CI so an 8-block interval cannot pose as an 8,000-obs one."""
    return float(n) / max(1, int(block))

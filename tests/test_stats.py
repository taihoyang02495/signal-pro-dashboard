"""
Regression test for research/harness/stats.py. Each statistic ships with a
correctly SPECIFIED null — the old harness's controls were mis-stated in ways
that would have been loosened until they passed:

  - Block vs iid on an AR(1) series: assert the ORDERING (block wider), never
    a fixed number.
  - Paired delta on identical inputs is exactly (0, 0, 0).
  - BH under a global null: P(any rejection) ~ q across seeds. (The realised
    false-discovery proportion is 0 or 1 per seed; only that probability is
    testable.)
  - DSR under a null: the MAX arm's DSR is centred near 0.5 across seeds
    (it exceeds sr0 about half the time by construction); planted signal -> high.
  - Wilson CI known values; max_drawdown from the equity curve.
"""

import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import stats as S  # noqa: E402


def _ar1(n, phi, seed, sd=1.0):
    rng = np.random.default_rng(seed)
    e = rng.normal(0, sd, n)
    x = np.zeros(n)
    for i in range(1, n):
        x[i] = phi * x[i - 1] + e[i]
    return x


def test_block_wider_than_iid_on_ar1_and_equal_on_iid():
    wins = 0
    for seed in range(20):
        x = _ar1(500, 0.6, seed)
        _, blo, bhi, _ = S.block_boot_ci(x, block=10, n_boot=600, seed=seed)
        _, ilo, ihi, _ = S.iid_boot_ci(x, n_boot=600, seed=seed)
        wins += (bhi - blo) > (ihi - ilo)
    assert wins >= 18, f"block CI wider than iid in only {wins}/20 AR(1) seeds"
    # on iid noise the two must be comparable (block not absurdly wide)
    x = np.random.default_rng(3).normal(0, 1, 500)
    _, blo, bhi, _ = S.block_boot_ci(x, block=10, n_boot=600, seed=3)
    _, ilo, ihi, _ = S.iid_boot_ci(x, n_boot=600, seed=3)
    assert 0.6 < (bhi - blo) / (ihi - ilo) < 1.6
    print(f"  block > iid on AR(1) in {wins}/20 seeds; comparable on iid noise")


def test_block_ci_coverage_on_ar1():
    """95% block CI on an AR(1) with known mean 0 should cover 0 close to 95%
    of the time; iid under-covers. Assert ordering and a loose floor."""
    cov_b = cov_i = 0
    N = 120
    for seed in range(N):
        x = _ar1(400, 0.6, seed)
        _, blo, bhi, _ = S.block_boot_ci(x, block=10, n_boot=300, seed=seed)
        _, ilo, ihi, _ = S.iid_boot_ci(x, n_boot=300, seed=seed)
        cov_b += (blo <= 0 <= bhi)
        cov_i += (ilo <= 0 <= ihi)
    assert cov_b > cov_i, (cov_b, cov_i)
    assert cov_b / N >= 0.80, cov_b / N
    print(f"  coverage of the true mean: block {cov_b/N:.2f} > iid {cov_i/N:.2f}")


def test_paired_delta_identical_is_exactly_zero_and_planted_detected():
    idx = pd.bdate_range("2025-01-01", periods=300)
    a = pd.Series(np.random.default_rng(1).normal(0, 0.01, 300), index=idx)
    assert S.paired_block_delta(a, a) == (0.0, 0.0, 0.0)
    b = a - 0.002 + pd.Series(np.random.default_rng(2).normal(0, 0.001, 300), index=idx)
    pt, lo, hi = S.paired_block_delta(a, b, block=10, n_boot=800)
    assert lo > 0 and abs(pt - 0.002) < 0.0005, (pt, lo, hi)
    # inner alignment: dropping dates from b must not corrupt the pairing
    pt2, lo2, hi2 = S.paired_block_delta(a, b.iloc[::2], block=5, n_boot=400)
    assert lo2 > 0
    print(f"  identical -> (0,0,0); planted +0.2% -> {pt:+.4f} [{lo:+.4f},{hi:+.4f}]")


def test_bh_null_any_rejection_rate_and_positive_kept():
    q, seeds, m = 0.10, 600, 20
    any_rej = 0
    for seed in range(seeds):
        p = np.random.default_rng(seed).uniform(0, 1, m)
        any_rej += S.bh_reject(p, q).any()
    rate = any_rej / seeds
    assert 0.04 <= rate <= 0.17, f"P(any BH rejection) under global null = {rate:.3f}, expected ~{q}"
    p = np.concatenate([np.full(10, 1e-4), np.random.default_rng(9).uniform(0.2, 1, 20)])
    rej = S.bh_reject(p, q)
    assert rej[:10].all() and not rej[10:].any()
    assert not S.bh_reject([np.nan, np.nan]).any()
    print(f"  global null: P(any rejection) = {rate:.3f} (~q); 10 planted p=1e-4 all kept")


def test_wilson_and_drawdown_known_values():
    p, lo, hi = S.wilson_ci(60, 100)
    assert abs(p - 0.6) < 1e-12 and 0.50 < lo < 0.51 and 0.69 < hi < 0.70, (lo, hi)
    assert S.wilson_ci(0, 0) == (np.nan, np.nan, np.nan) or np.isnan(S.wilson_ci(0, 0)[0])
    r = np.array([0.1, -0.5, 0.2, 0.0])       # equity 1.1, 0.55, 0.66, 0.66 -> DD = 0.55/1.1-1 = -0.5
    assert abs(S.max_drawdown(r) + 0.5) < 1e-12
    assert abs(S.sharpe_annualized(np.array([0.01] * 5 + [-0.01] * 5)) - S.sharpe(np.array([0.01] * 5 + [-0.01] * 5)) * np.sqrt(252)) < 1e-12
    print("  Wilson(60/100) = 0.60 [0.502, 0.691]; max DD from the equity curve = -50%")


def test_dsr_null_centred_and_positive_high():
    n, N = 500, 30
    maxdsr = []
    for seed in range(40):
        rng = np.random.default_rng(seed)
        arms = rng.normal(0, 1, (N, n))
        srs = arms.mean(1) / arms.std(1, ddof=1)
        k = int(np.argmax(srs))
        maxdsr.append(S.dsr_from_arms(srs[k], n, srs))
    med = float(np.median(maxdsr))
    assert 0.25 <= med <= 0.75, f"median DSR of the best-of-{N} noise arm = {med:.2f}; expected ~0.5"
    def planted(ann_sr, seed=99):
        rng = np.random.default_rng(seed)
        arms = rng.normal(0, 1, (N, n))
        arms[0] += ann_sr / np.sqrt(252)
        srs = arms.mean(1) / arms.std(1, ddof=1)
        return S.dsr_from_arms(srs[0], n, srs)
    # SR 2.0 annualised found among 30 tries over ~2 years is NOT proof: the
    # expected best-of-30 noise Sharpe (sr0) is ~0.09/day vs the planted 0.126,
    # so the deflated probability must sit well below 0.95 — that is the point.
    d2 = planted(2.0)
    assert 0.55 < d2 < 0.95, d2
    d3 = planted(3.0)
    assert d3 > 0.9, d3
    assert np.isnan(S.dsr_from_arms(0.1, n, [0.1]))      # one arm: no cross-arm variance
    print(f"  best-of-{N} noise arm: median DSR {med:.2f}; planted SR2.0 -> {d2:.2f} (deflated), SR3.0 -> {d3:.2f}")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} STATS TESTS PASS")

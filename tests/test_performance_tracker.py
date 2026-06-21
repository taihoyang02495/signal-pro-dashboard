"""
Regression test for scripts/performance_tracker.py — asserts the analytics
reproduce the one-off PA baseline (Performance_Analysis_TY_2026-06-21.xlsx) on
its own DailyData returns (tests/fixtures/perf_daily_ref.csv, 195 days).

If this passes, the recurring tracker is methodology-identical to the baseline
Cowork measured — TWR, Dimson beta, Jensen alpha + t(alpha), R², capture, etc.
Deterministic, offline (no yfinance): uses the fixture, not fetch_benchmarks.
Runnable as `python tests/test_performance_tracker.py` or under pytest.
"""

import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.performance_tracker import compute_metrics  # noqa: E402

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "perf_daily_ref.csv")
RF_ANNUAL = 0.0365777157  # ^IRX avg used by the PA model

# PA baseline targets (from the xlsx Returns&Risk + Beta-Alpha sheets).
PORT_TARGETS = {"cum_twr": 0.9550, "ann_vol": 0.4044, "max_drawdown": -0.2209,
                "downside_dev": 0.2624, "sharpe": 3.3294, "sortino": 5.1315,
                "calmar": 6.2600}
BENCH_TARGETS = {
    "SPY": {"beta": 2.1909, "beta_dimson": 2.2710, "beta_weekly": 2.3250,
            "t_beta": 14.2, "t_alpha": 1.70, "r2": 0.5107, "alpha_annual": 0.7342,
            "correlation": 0.7147, "tracking_error": 0.3235, "info_ratio": 3.6151,
            "bench_cum": 0.1610, "up_capture": 2.46, "down_capture": 1.88},
    "QQQ": {"beta": 1.6142, "beta_dimson": 1.7290, "t_alpha": 1.42, "r2": 0.5785,
            "alpha_annual": 0.5312, "correlation": 0.7606, "up_capture": 1.81,
            "down_capture": 1.51},
    "ACWI": {"beta": 2.0321, "beta_dimson": 2.2310, "t_alpha": 1.63, "r2": 0.5317,
             "alpha_annual": 0.6732, "correlation": 0.7292, "up_capture": 2.31,
             "down_capture": 1.90},
}
# Per-field tolerance: t-stats/captures are shown to 1-2 dp in the xlsx, so allow
# a slightly looser band; betas/alphas/ratios should match tightly.
TOL = {"t_beta": 0.15, "t_alpha": 0.05, "up_capture": 0.02, "down_capture": 0.02,
       "info_ratio": 0.02, "beta_weekly": 0.01, "sharpe": 0.02, "sortino": 0.02,
       "calmar": 0.02}
DEFAULT_TOL = 0.005


def _load():
    dates, port, benches = [], [], {"SPY": [], "QQQ": [], "ACWI": []}
    with open(FIXTURE, newline="") as f:
        for r in csv.DictReader(f):
            dates.append(r["date"])
            port.append(float(r["port"]))
            for k in benches:
                benches[k].append(float(r[k.lower()]))
    return dates, port, benches


def test_reproduces_pa_baseline():
    dates, port, benches = _load()
    assert len(dates) == 195, f"fixture should be 195 days, got {len(dates)}"
    m = compute_metrics(dates, port, benches, RF_ANNUAL)

    for k, want in PORT_TARGETS.items():
        got = m["portfolio"][k]
        tol = TOL.get(k, DEFAULT_TOL)
        assert abs(got - want) <= tol, f"portfolio.{k}: {got:.4f} vs PA {want} (tol {tol})"

    for bench, targets in BENCH_TARGETS.items():
        for k, want in targets.items():
            got = m["benchmarks"][bench][k]
            tol = TOL.get(k, DEFAULT_TOL)
            assert got is not None and abs(got - want) <= tol, \
                f"{bench}.{k}: {got} vs PA {want} (tol {tol})"
    print("  ✓ test_reproduces_pa_baseline (all PA metrics reproduced)")


def test_alpha_insignificance_held():
    """The whole point of the tracker: confirm the baseline's headline finding —
    alpha is NOT statistically significant (t < 2) on this single-regime window."""
    dates, port, benches = _load()
    m = compute_metrics(dates, port, benches, RF_ANNUAL)
    for b in ("SPY", "QQQ", "ACWI"):
        assert abs(m["benchmarks"][b]["t_alpha"]) < 2.0, f"{b} t(alpha) unexpectedly >= 2"
    print("  ✓ test_alpha_insignificance_held")


def test_twr_from_nav_flow():
    """load_series computes daily TWR from nav + net_external_flow when the
    port_twr_ret column is blank (the ongoing Cowork-appended rows)."""
    import tempfile
    from scripts.performance_tracker import load_series
    from pathlib import Path
    rows = ["date,port_twr_ret,nav,net_external_flow",
            "2026-06-01,,1000000,",          # seed nav, no return (no prev)
            "2026-06-02,,1010000,",          # +1.0% (no flow)
            "2026-06-03,,1030100,10000"]     # nav 1030100, +10000 deposit → (1030100-10000)/1010000-1 = +1.0%
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "s.csv"
        p.write_text("\n".join(rows) + "\n")
        dd, rr = load_series(p)
    assert dd == ["2026-06-02", "2026-06-03"], dd
    assert abs(rr[0] - 0.01) < 1e-9 and abs(rr[1] - 0.01) < 1e-9, rr
    print("  ✓ test_twr_from_nav_flow (flow-adjusted TWR correct)")


def test_degenerate_inputs_safe():
    """Guards added after the adversarial review — the unattended weekly job must
    not crash or emit garbage on degenerate inputs."""
    import math
    import numpy as np
    from scripts.performance_tracker import _ols, _dimson_beta, compute_metrics
    # zero-variance regressor → NaN dict, not a divide-by-zero crash
    r = _ols([0.01] * 30, [0.005] * 30)
    assert math.isnan(r["beta"]) and r["n"] == 30
    # tiny series → Dimson returns None instead of an lstsq crash
    assert _dimson_beta([0.01, 0.02], [0.01, 0.02]) is None
    # a short (10-day) full run produces finite full-window stats; trailing β (w<20)
    # is None, and nothing raises
    dates = ["2026-06-%02d" % i for i in range(1, 11)]
    rng = np.random.default_rng(0)
    m = compute_metrics(dates, list(rng.normal(0.001, 0.01, 10)),
                        {"SPY": list(rng.normal(0.0005, 0.008, 10))}, 0.0366)
    assert m["benchmarks"]["SPY"]["beta_trailing"] is None
    assert np.isfinite(m["portfolio"]["cum_twr"])
    print("  ✓ test_degenerate_inputs_safe")


def main():
    test_reproduces_pa_baseline()
    test_alpha_insignificance_held()
    test_twr_from_nav_flow()
    test_degenerate_inputs_safe()
    print("ALL PERFORMANCE-TRACKER TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

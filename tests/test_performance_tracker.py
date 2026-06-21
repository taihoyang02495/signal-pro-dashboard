"""
Regression tests for scripts/performance_tracker.py.

PRIVACY: the portfolio-return fixture and the baseline target metrics are PRIVATE
and live LOCALLY only (~/Documents/INVESTMENTS/performance_history/) — never in
this repo. CI runs the synthetic + degenerate tests (no private data). The exact
baseline-reproduction test runs LOCALLY where the private fixture + targets exist
and is SKIPPED otherwise. Deterministic, offline (no yfinance).
Runnable as `python tests/test_performance_tracker.py` or under pytest.
"""

import csv
import datetime as dt
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.performance_tracker import (  # noqa: E402
    _dimson_beta, _ols, compute_metrics, load_series)

# Private, local-only (NOT in the repo):
_LOCAL = os.path.expanduser("~/Documents/INVESTMENTS/performance_history")
_FIXTURE = os.path.join(_LOCAL, "perf_daily_ref.csv")
_TARGETS = os.path.join(_LOCAL, "perf_pa_targets.json")


def test_synthetic_recovers_known_beta():
    """CI-safe (no private data): build a portfolio = β·(bench−rf) + α + noise and
    confirm the tracker recovers β/α and a sane R²."""
    rng = np.random.default_rng(7)
    n = 250
    rf_d = 0.0366 / 252
    bench = rng.normal(0.0004, 0.009, n)
    true_beta, true_alpha = 1.80, 0.0003
    port = true_alpha + rf_d + true_beta * (bench - rf_d) + rng.normal(0, 0.004, n)
    base = dt.date(2025, 1, 2)
    dates = [(base + dt.timedelta(days=i)).isoformat() for i in range(n)]
    m = compute_metrics(dates, list(port), {"BENCH": list(bench)}, 0.0366)
    b = m["benchmarks"]["BENCH"]
    assert abs(b["beta"] - true_beta) < 0.10, f"beta {b['beta']} vs {true_beta}"
    assert b["r2"] > 0.5 and np.isfinite(m["portfolio"]["cum_twr"])
    print("  ✓ test_synthetic_recovers_known_beta")


def test_twr_from_nav_flow():
    """load_series computes daily TWR from nav + net_external_flow when the
    port_twr_ret column is blank (the ongoing Cowork-appended rows)."""
    import tempfile
    from pathlib import Path
    rows = ["date,port_twr_ret,nav,net_external_flow",
            "2026-06-01,,1000000,",       # seed nav (no prev → no return)
            "2026-06-02,,1010000,",       # +1.0% (no flow)
            "2026-06-03,,1030100,10000"]  # (1030100-10000)/1010000-1 = +1.0% (deposit removed)
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "s.csv"
        p.write_text("\n".join(rows) + "\n")
        dd, rr = load_series(p)
    assert dd == ["2026-06-02", "2026-06-03"], dd
    assert abs(rr[0] - 0.01) < 1e-9 and abs(rr[1] - 0.01) < 1e-9, rr
    print("  ✓ test_twr_from_nav_flow")


def test_degenerate_inputs_safe():
    """Guards from the adversarial review — the unattended weekly job must not
    crash or emit garbage on degenerate inputs."""
    r = _ols([0.01] * 30, [0.005] * 30)          # zero-variance regressor → NaN, no crash
    assert math.isnan(r["beta"]) and r["n"] == 30
    assert _dimson_beta([0.01, 0.02], [0.01, 0.02]) is None  # tiny n → None, no lstsq crash
    dates = ["2026-06-%02d" % i for i in range(1, 11)]
    rng = np.random.default_rng(0)
    m = compute_metrics(dates, list(rng.normal(0.001, 0.01, 10)),
                        {"SPY": list(rng.normal(0.0005, 0.008, 10))}, 0.0366)
    assert m["benchmarks"]["SPY"]["beta_trailing"] is None  # w<20 → None
    assert np.isfinite(m["portfolio"]["cum_twr"])
    print("  ✓ test_degenerate_inputs_safe")


def test_reproduces_baseline_local_only():
    """Exact reproduction of the internal baseline — runs LOCALLY where the PRIVATE
    fixture + targets live; SKIPPED in CI so no portfolio data enters the repo."""
    if not (os.path.exists(_FIXTURE) and os.path.exists(_TARGETS)):
        print("  ⊘ SKIP reproduce-baseline (private fixture/targets are local-only)")
        return
    dates, port, benches = [], [], {"SPY": [], "QQQ": [], "ACWI": []}
    with open(_FIXTURE, newline="") as f:
        for r in csv.DictReader(f):
            dates.append(r["date"])
            port.append(float(r["port"]))
            for k in benches:
                benches[k].append(float(r[k.lower()]))
    t = json.load(open(_TARGETS))
    m = compute_metrics(dates, port, benches, t["rf_annual"])
    tol = t.get("tol", {})
    for k, want in t["portfolio"].items():
        assert abs(m["portfolio"][k] - want) <= tol.get(k, 0.005), f"portfolio.{k}"
    for bench, targets in t["benchmarks"].items():
        for k, want in targets.items():
            got = m["benchmarks"][bench][k]
            assert got is not None and abs(got - want) <= tol.get(k, 0.005), f"{bench}.{k}"
        assert abs(m["benchmarks"][bench]["t_alpha"]) < 2.0  # baseline: alpha not signif.
    print("  ✓ test_reproduces_baseline_local_only (PRIVATE fixture)")


def main():
    test_synthetic_recovers_known_beta()
    test_twr_from_nav_flow()
    test_degenerate_inputs_safe()
    test_reproduces_baseline_local_only()
    print("ALL PERFORMANCE-TRACKER TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

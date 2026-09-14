"""
Regression test for research/harness/exec_costs.py.

  - One pinned capital figure ($1M / 10 slots), slot notional per market in
    local currency via the fixed FX table.
  - Slippage: zero participation -> half-spread only; monotone in notional;
    US < KR < TW at equal inputs; NaN/zero ADV can never be charged as free.
  - The pinned worked example: $100k in a $20M-ADV, 2%-sigma US name ~ 9.6 bp/side.
  - liquidity_ok rejects ADV < 50x the position (2% participation).
  - round_trip_cost == commission+tax RT + 2 x slippage_side (the cost identity
    the simulator will be checked against).
"""

import os
import sys

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import exec_costs as C  # noqa: E402
from costs import ROUND_TRIP_COST  # noqa: E402


def test_capital_is_one_figure():
    assert C.CAPITAL_USD == 1_000_000 and C.N_SLOTS == 10 and C.SLOT_USD == 100_000
    assert abs(C.slot_notional_local("US") - 100_000) < 1e-9
    assert abs(C.slot_notional_local("KR") - 135_000_000) < 1e-3
    assert abs(C.slot_notional_local("TW") - 3_200_000) < 1e-3
    print("  $1M / 10 slots -> US $100k, KR 1.35억, TW NT$3.2M")


def test_slippage_shape_and_pinned_example():
    s0 = C.slippage_side(0.0, 20e6, 0.02, "US")
    assert abs(s0 - C.HALF_SPREAD["US"]) < 1e-15
    s1 = C.slippage_side(100e3, 20e6, 0.02, "US")
    s2 = C.slippage_side(400e3, 20e6, 0.02, "US")
    assert s0 < s1 < s2
    assert abs(s1 * 1e4 - 9.571) < 0.01, s1 * 1e4        # 2.5 + 0.5*200*sqrt(0.005) bp
    assert abs(C.slippage_side(100e3, 20e6, 0.02, "US", mult=2.0) - 2 * s1) < 1e-15
    assert C.slippage_side(100e3, 5e6, 0.02, "US") < C.slippage_side(100e3, 5e6, 0.02, "KR") < C.slippage_side(100e3, 5e6, 0.02, "TW")
    for bad in ((100e3, np.nan, 0.02), (100e3, 0.0, 0.02), (100e3, 5e6, np.nan)):
        assert np.isnan(C.slippage_side(*bad, "US"))
    print(f"  $100k in $20M ADV, 2% sigma: {s1*1e4:.2f} bp/side; monotone; US<KR<TW; NaN never free")


def test_liquidity_floor_and_cost_identity():
    assert C.liquidity_ok(100e3, 5e6)          # exactly 2%
    assert not C.liquidity_ok(100e3, 4.9e6)
    assert not C.liquidity_ok(100e3, np.nan)
    assert not C.liquidity_ok(100e3, 0.0)
    for m in ("US", "KR", "TW"):
        rt = C.round_trip_cost(m, 100e3, 20e6, 0.02)
        s = C.slippage_side(100e3, 20e6, 0.02, m)
        assert abs(rt - (ROUND_TRIP_COST[m] + 2 * s)) < 1e-15
        assert abs(C.per_side_commission(m) * 2 - ROUND_TRIP_COST[m]) < 1e-15
    assert abs(C.entry_fill(100.0, 0.001) - 100.1) < 1e-12
    assert abs(C.exit_fill(100.0, 0.001) - 99.9) < 1e-12
    print("  floor at 2% of ADV; RT == commission+tax + 2*slip; fills lean against the trader")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} EXEC_COSTS TESTS PASS")

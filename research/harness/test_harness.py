"""
Gate-2 acceptance tests for the harness. Plain script, no pytest dependency.

  1. REPRODUCTION — the harness baseline (champion rule over the replay grid,
     full window) must reproduce Study A2's flip hit rates within tolerance.
  2. LOOK-AHEAD CANARY — flips moved to random dates for the same ticker
     must collapse the index-relative edge toward zero/chance; if a scrambled
     stream still shows "edge", the evaluator leaks future information.

Run:  /usr/bin/python3 research/harness/test_harness.py
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from evaluator import closes, enrich, evaluate  # noqa: E402
from walkforward import load_grid, rule_champion, run_rule  # noqa: E402

REPO = os.path.dirname(os.path.dirname(HERE))
TOL = 0.03  # 3pp tolerance vs A2 (same data, independent implementation)


def test_reproduction() -> None:
    grid = load_grid()
    flips = run_rule(grid, rule_champion, split="all")
    ev = evaluate(enrich(flips), "baseline")

    a2 = pd.read_csv(os.path.join(REPO, "research", "results", "a2_q3_flips.csv"))
    failures = []
    for _, r in a2[a2["horizon"] == "10d"].iterrows():
        ours = ev[(ev["market"] == r["market"]) & (ev["horizon"] == 10)]
        got = float(ours["buy_hit"].iloc[0])
        want = float(r["buy_hit"])
        ok = abs(got - want) <= TOL
        print(f"  reproduction {r['market']} BUY@10d: harness {got:.1%} "
              f"vs A2 {want:.1%}  {'OK' if ok else 'FAIL'}")
        if not ok:
            failures.append(r["market"])
    assert not failures, f"reproduction out of tolerance: {failures}"


def test_canary() -> None:
    grid = load_grid()
    flips = run_rule(grid, rule_champion, split="all")
    buys = flips[flips["to_signal"] == "BUY"].copy()

    rng = np.random.default_rng(42)
    scrambled = buys.copy()
    # move each flip to a random cursor date drawn from the SAME ticker's
    # grid (preserves per-ticker drift; destroys signal timing)
    date_pool = grid.groupby("ticker")["date"].apply(list).to_dict()
    scrambled["date"] = [
        str(rng.choice(date_pool[t])) for t in scrambled["ticker"]
    ]

    real = enrich(buys)
    fake = enrich(scrambled)
    for m in sorted(set(buys["market"])):
        r_edge = real[real["market"] == m]["rel_10d"].mean()
        f_edge = fake[fake["market"] == m]["rel_10d"].mean()
        f_hit = (fake[fake["market"] == m]["rel_10d"].dropna() > 0).mean()
        print(f"  canary {m}: real rel-edge {r_edge:+.2%} → scrambled "
              f"{f_edge:+.2%} (scrambled rel-hit {f_hit:.1%})")
        # scrambled timing must show ~no relative edge
        assert abs(f_edge) < 0.01, f"canary FAIL {m}: scrambled edge {f_edge:+.2%}"
        assert 0.40 <= f_hit <= 0.60, f"canary FAIL {m}: scrambled hit {f_hit:.1%}"
    print("  canary: scrambled streams show no edge — no look-ahead leak")


if __name__ == "__main__":
    print("Gate-2 test 1: A2 reproduction")
    test_reproduction()
    print("Gate-2 test 2: look-ahead canary")
    test_canary()
    print("\nGATE 2: ALL TESTS PASS")

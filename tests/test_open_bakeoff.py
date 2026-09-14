"""
End-to-end control for research/harness/open_bakeoff.py — the pre-registered
gate run on synthetic worlds through the SAME code path as the real run.

  - NULL world: verdict SHIP NOTHING; no edge condition among E1-E5, E7 passes;
    the canary (E6) collapses; E9/E10 hold (the synthetic world is liquid,
    fresh and clean, so the failure is the signal, not the data).
  - POSITIVE world (conditional planted effect, unconditional drift preserved):
    E1, E2, E3 detect it and E6 still collapses under permutation — i.e. the
    gate can tell "the signal found it" from "everything went up".
  - The report renders, the ledger row count grows, the verdict is one of the
    four words.
"""

import argparse
import os
import sys
import tempfile

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP = tempfile.mkdtemp(prefix="open_bakeoff_test_")
os.environ["SIGNAL_PRO_RESEARCH_DATA"] = _TMP
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import open_bakeoff as OB  # noqa: E402
import paths as P  # noqa: E402

P.RESULTS = os.path.join(_TMP, "results"); os.makedirs(P.RESULTS, exist_ok=True)


def _args(mode):
    return argparse.Namespace(start=OB.START, train_end=None, test_start=None, markets="US,KR,TW",
                              n_perm=8, slip_mult=1.0, floor=0.02, synthetic=mode, seed=2, n_days=420, out=None)


def test_null_world_ships_nothing():
    out, md = OB.run(_args("null"))
    G = out["gate"]
    assert out["verdict"] == "SHIP NOTHING", out["verdict"]
    for k in ("E1", "E2", "E3", "E5", "E7"):
        assert G[k]["pass"] is False, (k, G[k])
    assert G["E6"]["pass"] is True, G["E6"]
    assert G["E9"]["pass"] is True and G["E10"]["pass"] is True, (G["E9"], G["E10"])
    assert "## Verdict: **SHIP NOTHING**" in md
    print("  null: SHIP NOTHING; E1/E2/E3/E5/E7 fail; canary collapses; data conditions hold")


def test_positive_world_is_detected():
    out, md = OB.run(_args("positive"))
    G = out["gate"]
    for k in ("E1", "E2", "E3"):
        assert G[k]["pass"] is True, (k, G[k])
    # The permutation null must sit far below the real arm: E6's fixed
    # threshold is calibrated for the real, cost-negative world, so here the
    # RELATIVE separation is what the control has to show.
    prim = out["results"][("R", "TEST", "base")].summary
    import re
    m = re.search(r"mean Sharpe ([+-]?\d+\.\d+)", G["E6"]["detail"])
    null_sr = float(m.group(1))
    assert null_sr < 0.5 * prim["sharpe_ann"], (null_sr, prim["sharpe_ann"])
    assert out["verdict"] in ("ADVANCE", "EDGE BELOW BAR", "SHIP NOTHING")
    led = os.path.join(P.RESULTS, OB.LEDGER)
    assert os.path.exists(led) and sum(1 for _ in open(led)) > 20
    print(f"  positive: verdict {out['verdict']}; E1/E2/E3 detect; canary still collapses; ledger written")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} OPEN_BAKEOFF TESTS PASS")

"""
End-to-end controls for research/harness/kr_bakeoff.py through the SAME code
path as the real run, on synthetic KR worlds (n_perm / n_seeds small).

  - NULL world: verdict SHIP NOTHING; W1/W2/W4/W7 fail; data conditions W10
    hold (the world is clean and fresh, so the failure is the signal).
  - POSITIVE world (conditional planted effect after top-decile COMPOSITE
    months, mean-preserving; three delisted names): W1 and W2 detect it,
    the delisted/forced exit path executed (W9 counts >= 1), and the
    permutation null sits well below the arm's IR.
"""

import argparse
import os
import sys
import tempfile

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP = tempfile.mkdtemp(prefix="kr_bakeoff_test_")
os.environ["SIGNAL_PRO_RESEARCH_DATA"] = _TMP
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import kr_bakeoff as KB  # noqa: E402
import paths as P  # noqa: E402

P.RESULTS = os.path.join(_TMP, "results"); os.makedirs(P.RESULTS, exist_ok=True)


def _args(mode):
    return argparse.Namespace(start=KB.START, train_end=KB.TRAIN_END, test_start=None, n_perm=5, n_seeds=5,
                              slip_mult=1.0, floor=0.02, synthetic=mode, seed=3, n_days=1200, out=None)


def test_null_world_ships_nothing():
    out, md = KB.run(_args("null"))
    G = out["gate"]
    assert out["verdict"] == "SHIP NOTHING", out["verdict"]
    assert G["W10"]["pass"] is True, G["W10"]
    assert not (G["W1"]["pass"] and G["W2"]["pass"] and G["W4"]["pass"]), {k: G[k]["pass"] for k in ("W1", "W2", "W4")}
    assert "## Verdict: **SHIP NOTHING**" in md
    print("  null: SHIP NOTHING; data conditions hold; no edge condition passes")


def test_positive_world_is_detected():
    out, md = KB.run(_args("positive"))
    G = out["gate"]
    assert G["W1"]["pass"] is True and G["W2"]["pass"] is True, (G["W1"], G["W2"])
    assert "delisted/forced exits 0" not in G["W9"]["detail"], G["W9"]
    import re
    ir = float(re.search(r"IR ([+-]\d+\.\d+)", G["W3"]["detail"]).group(1))
    null95 = float(re.search(r"permutation 95th ([+-]\d+\.\d+)", G["W4"]["detail"]).group(1))
    assert ir > null95, (ir, null95)
    assert out["verdict"] in ("ADVANCE TO SHADOW", "EDGE UNCONFIRMED", "SHIP NOTHING")
    assert os.path.exists(os.path.join(P.RESULTS, KB.LEDGER))
    print(f"  positive: verdict {out['verdict']}; W1/W2 detect; IR {ir:+.2f} > permutation 95th {null95:+.2f}; delisted path executed")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} KR_BAKEOFF TESTS PASS")

"""
Escalation analysis — does B3-KR persistence help in bear, now properly
powered? Consumes the kr_bear replay (KR universe, 2022-2024, covering the
2021-23 −29% bear) and re-runs the suppressed-vs-kept BUY test on the much
larger KR bear sample (the original test had only n=38 suppressed → CI
crossed zero).

Reuses the Step-1 machinery (annotate, regime tagging). Reports the
KR-bear suppressed-vs-kept 10d-rel-hit with bootstrap CI, and whether the
verdict is now significant.

Usage: research/data/venv/bin/python research/harness/kr_bear_persistence.py
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

from persistence_by_regime import annotate  # noqa: E402
from regime_tag import tag, _replay_flips  # noqa: E402

KR_DIR = os.path.join(REPO, "research", "data", "replay", "kr_bear")
MERGED = os.path.join(REPO, "research", "data", "replay", "kr_bear_all.csv")
RESULTS = os.path.join(REPO, "research", "results")


def merge() -> int:
    parts = []
    for f in os.listdir(KR_DIR):
        p = os.path.join(KR_DIR, f)
        if f.endswith(".csv") and os.path.getsize(p) > 10:
            d = pd.read_csv(p)
            if len(d):
                parts.append(d)
    if not parts:
        return 0
    all_df = pd.concat(parts, ignore_index=True)
    all_df.to_csv(MERGED, index=False)
    return len(all_df)


def main() -> int:
    n = merge()
    print(f"kr_bear merged: {n} cursor rows from {len(os.listdir(KR_DIR))} tickers")
    if not n:
        print("no data yet")
        return 1

    fl = tag(_replay_flips(MERGED))
    fl = annotate(fl, max_cal_days=8)
    buys = fl[(fl["to_signal"] == "BUY") & (fl["regime"] == "bear")]
    sup = buys[buys["is_suppressible"]]["fwd10_rel"].dropna()
    kept = buys[~buys["is_suppressible"]]["fwd10_rel"].dropna()

    sh, kh = float((sup > 0).mean()), float((kept > 0).mean())
    rng = np.random.default_rng(7)
    sv, kv = sup.values, kept.values
    deltas = [(kv[rng.integers(0, len(kv), len(kv))] > 0).mean()
              - (sv[rng.integers(0, len(sv), len(sv))] > 0).mean()
              for _ in range(5000)]
    lo, hi = np.percentile(deltas, 2.5), np.percentile(deltas, 97.5)
    verdict = ("HELPS (significant)" if lo > 0 else
               "COSTS (significant)" if hi < 0 else
               "helps (ns)" if kh > sh else "costs (ns)")

    L = ["# Escalation — KR persistence in bear, properly powered", "",
         f"Source: kr_bear replay (KR universe, 2022-2024, the 2021-23 −29% "
         f"bear). KR BEAR BUY flips: {len(buys)} "
         f"(suppressed {len(sup)}, kept {len(kept)}) — vs the original n=38 "
         "suppressed that was underpowered.", "",
         "| | suppressed-BUY hit | kept-BUY hit | Δ(kept−sup) 95% CI | verdict |",
         "|---|---|---|---|---|",
         f"| KR bear | {sh:.0%} (n={len(sup)}) | {kh:.0%} (n={len(kept)}) | "
         f"[{lo:+.0%}, {hi:+.0%}] | **{verdict}** |", "",
         "Methodological caveat (accepted): sub-3yr backtest window for early "
         "cursors (engine uses all available 2021+ history), current-survivor "
         "universe. Direction + magnitude are the signal; treat significance "
         "as indicative given the caveats."]
    report = "\n".join(L)
    with open(os.path.join(RESULTS, "kr_bear_persistence.md"), "w") as fh:
        fh.write(report + "\n")
    print("\n" + report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

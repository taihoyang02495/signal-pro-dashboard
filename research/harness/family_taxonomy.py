"""
Is the current 5-family grouping the most effective for Confidence? Test it
against alternatives by the same leave-one-out AUC used in Phase 1.

Groupings compared (each conditions the predicted P(BUY beats index@10d)):
  market-only          baseline
  + family (current)   trend/meanrev/volmom/volume/multi (by construction)
  + strategy (12)      finest — each strategy its own bucket
  + stance (4)         buy-strength / buy-weakness / confirm / mixed
  + qual-tier (3)      data-clustered by each strategy's own hit (overfit-prone
                       — shown only as an upper-bound reference)

Higher LOO-AUC = better separation of forward outcomes. Output:
research/results/family_taxonomy.md
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

from confidence_granularity import load_live, load_replay, loo_auc  # noqa: E402

RESULTS = os.path.join(REPO, "research", "results")

STANCE = {"trend": "strength", "volmom": "strength",
          "meanrev": "weakness", "volume": "confirm", "multi": "mixed"}


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["strategy"] = df["best_strategy"].astype(str).str.split().str[0] \
        if "best_strategy" in df.columns else df["champion"].astype(str).str.split().str[0]
    df["stance"] = df["family"].map(STANCE).fillna("mixed")
    # quality tier: cluster strategies by their OWN hit into 3 tiers (HIGH/MID/
    # LOW). Overfit-prone (uses the label to form groups) — reported as an
    # optimistic ceiling only, not a recommendation.
    sh = df.groupby("strategy")["label"].mean()
    df["qual_tier"] = df["strategy"].map(
        pd.qcut(sh, 3, labels=["low", "mid", "high"], duplicates="drop").to_dict())
    return df


def compare(df: pd.DataFrame, label: str) -> list[str]:
    df = enrich(df)
    L = [f"### {label} (n={len(df)})", "",
         "| grouping | LOO-AUC | # groups |", "|---|---|---|"]
    for name, keys in [("market-only", ["market"]),
                       ("+ family (current)", ["market", "family"]),
                       ("+ strategy (12)", ["market", "strategy"]),
                       ("+ stance (4)", ["market", "stance"]),
                       ("+ qual-tier (3, ceiling)", ["market", "qual_tier"])]:
        ng = df.groupby(keys[1:]).ngroups if len(keys) > 1 else 1
        L.append(f"| {name} | {loo_auc(df, keys):.3f} | {ng} |")
    L.append("")
    # per-strategy hit (shows within-family spread)
    L.append("Per-strategy hit (within-family spread):")
    s = df.groupby(["family", "strategy"])["label"].agg(["mean", "count"])
    L += ["| family | strategy | hit | n |", "|---|---|---|---|"]
    for (fam, st), r in s.iterrows():
        if r["count"] >= 8:
            L.append(f"| {fam} | {st} | {r['mean']:.0%} | {int(r['count'])} |")
    L.append("")
    return L


def main() -> int:
    L = ["# Family taxonomy — is the 5-family grouping optimal?", "",
         "Same leave-one-out AUC as Phase 1. Compares the current "
         "construction-based families to per-strategy, behavioral stance, and "
         "a (overfit) quality-tier ceiling.", ""]
    L += compare(load_live(), "LIVE flips (primary)")
    try:
        L += compare(load_replay(), "REPLAY flips (corroboration)")
    except Exception as e:
        L.append(f"_(replay skipped: {e})_")
    report = "\n".join(L)
    with open(os.path.join(RESULTS, "family_taxonomy.md"), "w") as fh:
        fh.write(report + "\n")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

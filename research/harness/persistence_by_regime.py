"""
Step 1 — does B3 persistence help in BEAR regimes? (the regime-conditional test)

The cutover question is a SELECTION effect: persistence DROPS fast-reversal
flips. In a bull tape those dropped flips turned out to be winners (so
persistence costs precision — measured live: suppressed-BUY 37% > kept 32%).
The thesis is that in a BEAR tape the fast-reversal flips are LOSERS, so
dropping them helps both whipsaw AND precision.

We can't get daily-granularity KR bear flips from existing data (daily_all is
all-bull for KR), so the primary measurement is on the WEEKLY extend_all grid
(which has 303 KR + 342 US bear flips), with "suppressible" = a same-ticker
opposite flip within a short window. The weekly cadence blurs the exact
N=2-daily mechanic but correctly captures the selection direction. We
CROSS-CHECK on daily_all for US (121 daily bear flips, proper fast-reversal)
to confirm the weekly proxy agrees where both exist.

Anchor: the bull cells must reproduce the live finding (suppressed > kept).

Output: research/results/persistence_by_regime.md
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

from costs import INDEX_PROXY  # noqa: E402
from evaluator import fwd_ret, _boot_ci  # noqa: E402
from regime_tag import tag, _replay_flips  # noqa: E402

RESULTS = os.path.join(REPO, "research", "results")


def annotate(fl: pd.DataFrame, max_cal_days: int) -> pd.DataFrame:
    """Add is_suppressible (same-ticker opposite flip within max_cal_days)
    and fwd10_rel (10d index-relative forward return from the flip date)."""
    fl = fl.sort_values(["ticker", "date"]).reset_index(drop=True)
    fl["_d"] = pd.to_datetime(fl["date"])
    sup = np.zeros(len(fl), dtype=bool)
    for t, g in fl.groupby("ticker"):
        idx = list(g.index)
        for k, i in enumerate(idx):
            for j in idx[k + 1:]:
                if fl.at[j, "to_signal"] != fl.at[i, "to_signal"]:
                    gap = (fl.at[j, "_d"] - fl.at[i, "_d"]).days
                    if gap <= max_cal_days:
                        sup[i] = True
                    break
    fl["is_suppressible"] = sup
    rel = []
    for _, r in fl.iterrows():
        x = fwd_ret(r["ticker"], r["date"], 10)
        ix = fwd_ret(INDEX_PROXY[r["market"]], r["date"], 10)
        rel.append(x - ix if not (np.isnan(x) or np.isnan(ix)) else np.nan)
    fl["fwd10_rel"] = rel
    return fl.drop(columns="_d")


def cells(fl: pd.DataFrame, label: str) -> list[str]:
    out = [f"### {label}", "",
           "| Market | Regime | n flips | suppress% | suppressed-BUY hit | "
           "kept-BUY hit | Δ(kept−sup) 95% CI | persistence verdict |",
           "|---|---|---|---|---|---|---|---|"]
    buys = fl[fl["to_signal"] == "BUY"]
    for (m, rg), g in buys.groupby(["market", "regime"]):
        ga = fl[(fl["market"] == m) & (fl["regime"] == rg)]
        sup = g[g["is_suppressible"]]["fwd10_rel"].dropna()
        kept = g[~g["is_suppressible"]]["fwd10_rel"].dropna()
        if len(sup) < 5 or len(kept) < 5:
            continue
        sh, kh = float((sup > 0).mean()), float((kept > 0).mean())
        # bootstrap CI on (kept_hit - sup_hit): >0 means persistence helps
        rng = np.random.default_rng(7)
        sv, kv = sup.values, kept.values
        deltas = [(kv[rng.integers(0, len(kv), len(kv))] > 0).mean()
                  - (sv[rng.integers(0, len(sv), len(sv))] > 0).mean()
                  for _ in range(2000)]
        lo, hi = np.percentile(deltas, 2.5), np.percentile(deltas, 97.5)
        if lo > 0:
            verdict = "HELPS (sig)"
        elif hi < 0:
            verdict = "COSTS (sig)"
        elif kh > sh:
            verdict = "helps (ns)"
        else:
            verdict = "costs (ns)"
        out.append(f"| {m} | {rg} | {len(ga)} | "
                   f"{g['is_suppressible'].mean():.0%} | "
                   f"{sh:.0%} (n={len(sup)}) | {kh:.0%} (n={len(kept)}) | "
                   f"[{lo:+.0%}, {hi:+.0%}] | {verdict} |")
    out.append("")
    return out


def main() -> int:
    L = ["# Step 1 — persistence value by regime (does B3 help in bear?)", "",
         "Suppressible = same-ticker opposite flip within the window (weekly: "
         "≤8 cal days ≈ next cursor; daily: ≤4 cal days ≈ 3 trading days). "
         "'helps' = kept-BUY 10d-rel-hit > suppressed-BUY (dropping the "
         "fast-reversal flips improves precision). Anchor: bull cells should "
         "reproduce the live tracker (suppressed > kept → 'costs').", ""]

    ext = tag(_replay_flips(os.path.join(REPO, "research", "data", "replay", "extend_all.csv")))
    L += cells(annotate(ext, max_cal_days=8), "WEEKLY extend_all (primary — has KR+US bear)")

    dly = tag(_replay_flips(os.path.join(REPO, "research", "data", "replay", "daily_all.csv")))
    L += cells(annotate(dly, max_cal_days=4), "DAILY daily_all (US cross-check — proper fast-reversal; KR all-bull)")

    L += ["**Reading**: if bull cells say 'costs' (matching live) and bear "
          "cells flip to 'helps', the regime-conditional thesis holds — "
          "persistence should engage in bear, not bull. Weekly granularity "
          "blurs the exact N; the US daily cross-check validates the weekly "
          "proxy where both exist. Daily-replay whipsaw is artifact-inflated "
          "(specs 04) but the suppressed-vs-kept SELECTION comparison is "
          "robust to that (both buckets share the artifact)."]
    report = "\n".join(L)
    with open(os.path.join(RESULTS, "persistence_by_regime.md"), "w") as fh:
        fh.write(report + "\n")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

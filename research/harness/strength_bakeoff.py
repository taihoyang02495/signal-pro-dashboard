"""
Signal Strength — bake-off + PRE-REGISTERED gate (Phase A4).

Compares approach A (consensus) vs B (logistic) against the EXISTING Confidence@10d
baseline, out-of-fold, on LIVE (headline) + REPLAY (robustness), per-market and
per-regime. The gate below is frozen BEFORE looking at results.

SHIP the winner only if ALL hold (else ship NOTHING — a valid, pre-registered outcome):
  G1. OOF AUC ≥ baseline (loo_auc market+strategy) + 0.02 on LIVE, and not negative-vs-baseline on REPLAY.
  G2. Top-quartile-by-score forward 10d rel-hit ≥ base + 8pp, with bootstrap 95% CI lower bound > base.
  G3. No strong negative reversal: top-quartile lift not significantly negative in any market or the bear slice.
  G4. A-vs-B chosen on LIVE by G1–G3; the winner is reported ONCE on REPLAY (no config search there).
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "research", "ml"))

from confidence_granularity import loo_auc  # noqa: E402
from evaluator import _boot_ci  # noqa: E402
from strength_consensus import consensus_score  # noqa: E402
from strength_features import build_features, permutation_canary  # noqa: E402
from strength_logistic import logistic_score  # noqa: E402

RESULTS = os.path.join(REPO, "research", "results")
AUC_MARGIN = 0.02      # G1
LIFT_MIN = 0.08        # G2 (8pp)


def _auc(y, s):
    m = ~np.isnan(s)
    return roc_auc_score(y[m], s[m]) if len(set(y[m])) > 1 else float("nan")


def _topq(y, s, q=0.75):
    """(hit, n, ci_lo, ci_hi) for flips in the top quartile by score."""
    m = ~np.isnan(s)
    y2, s2 = y[m], s[m]
    if len(s2) < 8:
        return (float("nan"), 0, float("nan"), float("nan"))
    thr = np.quantile(s2, q)
    top = y2[s2 >= thr].astype(float)
    lo, hi = _boot_ci(top) if len(top) >= 10 else (float("nan"), float("nan"))
    return (top.mean() if len(top) else float("nan"), len(top), lo, hi)


def evaluate(df, score, name):
    y = df["label"].to_numpy(int)
    base = y.mean()
    auc = _auc(y, score)
    hit, n, lo, hi = _topq(y, score)
    rows = {"name": name, "auc": auc, "base": base,
            "topq_hit": hit, "topq_n": n, "topq_lo": lo, "topq_hi": hi,
            "lift": hit - base if not np.isnan(hit) else float("nan")}
    # per-market + per-regime top-quartile lift (G3)
    seg = {}
    for col in ("market", "regime"):
        for v, g in df.groupby(col):
            s = score[g.index.to_numpy()]
            yy = g["label"].to_numpy(int)
            h, nn, l2, h2 = _topq(yy, s)
            seg[f"{col}:{v}"] = (h - yy.mean() if not np.isnan(h) else float("nan"), nn, l2, yy.mean())
    rows["seg"] = seg
    return rows


def _fmt(r):
    L = [f"- **{r['name']}**: OOF AUC **{r['auc']:.3f}** · base {r['base']:.1%} · "
         f"top-quartile hit {r['topq_hit']:.1%} (n={r['topq_n']}, 95%CI [{r['topq_lo']:.1%},{r['topq_hi']:.1%}]) "
         f"→ lift **{r['lift']:+.1%}**"]
    seg = " · ".join(f"{k} {v[0]:+.0%}(n{v[1]})" for k, v in r["seg"].items())
    L.append(f"  - segments: {seg}")
    return "\n".join(L)


def run(which):
    df = build_features(which)
    base_auc = loo_auc(df, ["market", "strategy"])           # Confidence@10d baseline
    fam_auc = loo_auc(df, ["market", "family"])
    cons = consensus_score(df)
    logi = logistic_score(df)
    rc = evaluate(df, cons, "Consensus (A)")
    rl = evaluate(df, logi, "Logistic (B)")
    canary = permutation_canary(df, cons)
    return df, base_auc, fam_auc, rc, rl, canary


def gate(r, base_auc):
    """Return (passes, reasons[]) for a result row vs the Confidence@10d baseline."""
    reasons = []
    g1 = (not np.isnan(r["auc"])) and r["auc"] >= base_auc + AUC_MARGIN
    reasons.append(f"G1 AUC {r['auc']:.3f} ≥ {base_auc:.3f}+{AUC_MARGIN} → {'PASS' if g1 else 'FAIL'}")
    g2 = (not np.isnan(r["lift"])) and r["lift"] >= LIFT_MIN and r["topq_lo"] > r["base"]
    reasons.append(f"G2 top-q lift {r['lift']:+.1%} ≥ +8% & CI-lo {r['topq_lo']:.1%} > base {r['base']:.1%} → {'PASS' if g2 else 'FAIL'}")
    neg = [k for k, v in r["seg"].items() if (not np.isnan(v[0])) and v[0] <= -0.10 and v[1] >= 15]
    g3 = len(neg) == 0
    reasons.append(f"G3 no strong negative segment (≤−10%, n≥15) → {'PASS' if g3 else 'FAIL ' + str(neg)}")
    return (g1 and g2 and g3), reasons


def main():
    L = ["# Signal Strength — consensus vs logistic bake-off + gate", "",
         "Per-flip Strength score (0–100) ranking BUY flips by out-of-fold forward-hit "
         "precision. Two methods compared vs the existing **Confidence@10d** baseline "
         "(`loo_auc(market+strategy)`). Gate pre-registered in the module docstring "
         "(G1 AUC≥base+0.02 · G2 top-quartile hit≥base+8pp w/ CI · G3 no negative segment · "
         "G4 winner picked on LIVE, confirmed once on REPLAY).", ""]

    df, base_auc, fam_auc, rc, rl, canary = run("live")
    # reference granularity ladder — does ANY simple combination beat the baseline?
    ladder = [("market-only", ["market"]), ("+family", ["market", "family"]),
              ("+strategy", ["market", "strategy"]), ("+strategy+RS", ["market", "strategy", "rs"]),
              ("+family+RS (M3)", ["market", "family", "rs"])]
    lad = " · ".join(f"{nm} {loo_auc(df, ks):.3f}" for nm, ks in ladder)
    L += [f"## LIVE (n={len(df)}, base hit {df.label.mean():.1%}, "
          f"bull {int((df.regime=='bull').sum())}/bear {int((df.regime=='bear').sum())})", "",
          f"Baseline Confidence@10d: `loo_auc(market+strategy)` = **{base_auc:.3f}** "
          f"(family {fam_auc:.3f}). Permutation canary (shuffled label) AUC = **{canary:.3f}** "
          f"(must be ≈0.5 — no leakage).", "",
          f"Reference granularity ladder (LOO-AUC): {lad}", "", _fmt(rc), _fmt(rl), ""]
    pc, rc_reasons = gate(rc, base_auc)
    pl, rl_reasons = gate(rl, base_auc)
    L += ["**Gate — Consensus (A):** " + ("✅ PASS" if pc else "❌ FAIL")]
    L += ["  - " + x for x in rc_reasons]
    L += ["**Gate — Logistic (B):** " + ("✅ PASS" if pl else "❌ FAIL")]
    L += ["  - " + x for x in rl_reasons]

    # G4: winner on LIVE → confirm on REPLAY
    winner = None
    if pc or pl:
        winner = rc if (pc and (not pl or rc["auc"] >= rl["auc"])) else rl
    L += ["", "## Winner selection (G4)"]
    if winner is None:
        L += ["**No method clears the gate on LIVE → SHIP NOTHING.** "
              "The Strength score adds no incremental out-of-fold lift over Confidence@10d. "
              "Recommendation: keep Confidence as the per-flip signal; do not build a Strength column."]
    else:
        L.append(f"LIVE winner: **{winner['name']}** (AUC {winner['auc']:.3f}). Confirming once on REPLAY…")
        try:
            dfr, base_r, fam_r, rcr, rlr, canr = run("replay")
            wr = rcr if winner["name"].startswith("Consensus") else rlr
            L += ["", f"## REPLAY (n={len(dfr)}, base {dfr.label.mean():.1%}) — single-shot confirmation",
                  f"Baseline `loo_auc(market+strategy)` = **{base_r:.3f}**. Canary {canr:.3f}.",
                  _fmt(wr)]
            ok = (not np.isnan(wr["auc"])) and wr["auc"] >= base_r and wr["lift"] >= 0
            L.append(f"**REPLAY confirmation:** {'✅ holds (AUC≥baseline, lift≥0)' if ok else '❌ does NOT replicate — downgrade to SHIP NOTHING'}")
        except Exception as e:
            L.append(f"_(replay confirmation errored: {e})_")

    report = "\n".join(L) + "\n"
    with open(os.path.join(RESULTS, "strength_bakeoff.md"), "w") as fh:
        fh.write(report)
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

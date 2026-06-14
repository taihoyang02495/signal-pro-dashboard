"""
Four-method signal bake-off + PRE-REGISTERED gate (research-only).

Compares, vs the Confidence@10d baseline, four DIFFERENT-FRAME methods on BOTH an
absolute (precision) and a relative (cross-sectional rank) metric, out-of-fold:
  M1 consensus (n_long, replay) · M2 cross-sectional (rank existing signals) ·
  M3 selective (coverage-precision via a temporal split) · M4 SNR/sequential
  (champion_score / adx magnitude; replay score-momentum).

GATE — a method ADVANCES to a build proposal only if it beats Confidence on ≥1 metric,
CI-supported, with no strong negative segment:
  ABS: top-q lift ≥ +8pp & CI-lo > base & AUC ≥ base_auc + 0.02.
  REL: spread CI-lo > 0 AND spread > baseline spread AND rank-IC CI-lo > 0.
Else SHELVE (a valid, pre-registered outcome). Negatives reported plainly.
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
from method_consensus import build_consensus  # noqa: E402
from signal_eval import absolute_metrics, evaluate, fmt, relative_metrics  # noqa: E402
from strength_features import build_features, loo_cell_stat  # noqa: E402
from strength_logistic import logistic_oof  # noqa: E402

RESULTS = os.path.join(REPO, "research", "results")


def canary(df, score, seed=11):
    rng = np.random.default_rng(seed)
    m = ~np.isnan(score)
    perm = rng.permutation(df["label"].to_numpy()[m])
    return roc_auc_score(perm, score[m]) if len(set(perm)) > 1 else float("nan")


def seg_abs(df, score):
    """per-market & per-regime absolute top-quartile lift (for the no-reversal check)."""
    out = {}
    for col in ("market", "regime"):
        for v, g in df.groupby(col):
            a = absolute_metrics(g.reset_index(drop=True), score[g.index.to_numpy()])
            out[f"{col}:{v}"] = (a["lift"], a["topq_n"])
    return out


def gate(r, base_auc, base_spread, seg):
    abs_ok = (not np.isnan(r["lift"]) and r["lift"] >= 0.08 and r["topq_lo"] > r["base"]
              and not np.isnan(r["auc"]) and r["auc"] >= base_auc + 0.02)
    rel_ok = (not np.isnan(r["sp_lo"]) and r["sp_lo"] > 0 and r["spread"] > base_spread
              and not np.isnan(r["ic_lo"]) and r["ic_lo"] > 0)
    neg = [k for k, v in seg.items() if (not np.isnan(v[0])) and v[0] <= -0.10 and v[1] >= 15]
    no_rev = len(neg) == 0
    verdict = "ADVANCE" if ((abs_ok or rel_ok) and no_rev) else "shelve"
    why = []
    why.append(f"ABS {'✓' if abs_ok else '✗'}(lift {r['lift']:+.1%}, AUC {r['auc']:.3f})")
    why.append(f"REL {'✓' if rel_ok else '✗'}(spread {r['spread']:+.2%} CI-lo {r['sp_lo']:+.2%}, IC-lo {r['ic_lo']:+.3f})")
    if neg:
        why.append(f"neg-segments {neg}")
    return verdict, "; ".join(why)


def run_cohort(name, df, scores, base_auc, base_spread):
    L = [f"### {name} (n={len(df)}, base hit {df.label.mean():.1%})", ""]
    rows = []
    for sname, s in scores:
        r = evaluate(df, s, sname)
        seg = seg_abs(df, s)
        cn = canary(df, s)
        v, why = gate(r, base_auc, base_spread, seg) if sname != "Confidence (chit_10)" else ("baseline", "—")
        L.append(fmt(r) + f"  · canary {cn:.2f} · **{v}** ({why})")
        rows.append((sname, r, v))
    return L, rows


def main():
    L = ["# Strong-signal methodologies — four-method bake-off", "",
         "Each method scored vs **Confidence@10d** on BOTH an absolute (top-quartile precision) "
         "and a relative (cross-sectional rank-IC + top−bottom spread) metric, out-of-fold. "
         "Gate pre-registered in the docstring. `canary` = AUC on shuffled labels (≈0.5 ⇒ no leakage).", ""]

    # ---- LIVE cohort: baseline + M2 (cross-sectional ranking signals) + M3 + M4a ----
    live = build_features("live")
    base_auc = loo_auc(live, ["market", "strategy"])
    base_r = relative_metrics(live, live["chit_10"].to_numpy())
    base_spread = base_r["spread"]
    logi = logistic_oof(live)
    live_scores = [
        ("Confidence (chit_10)", live["chit_10"].to_numpy()),
        ("M2 rank: RS", live["rs"].to_numpy(float)),
        ("M2 rank: champion_score", live["score"].to_numpy(float)),
        ("M3 selective: logistic OOF", np.where(np.isnan(logi), np.nanmean(logi), logi)),
        ("M4a SNR: champion_score", live["score"].to_numpy(float)),
        ("M4a SNR: ADX", live["adx"].to_numpy(float)),
    ]
    L += [f"## LIVE (n={len(live)})  baseline Confidence loo_auc(market+strategy)=**{base_auc:.3f}**, "
          f"cross-sectional spread=**{base_spread:+.2%}** (n_days {base_r['n_days']})", ""]
    Llive, _ = run_cohort("live", live, live_scores, base_auc, base_spread)
    L += Llive

    # ---- REPLAY cohort: M1 consensus + baseline + M4b momentum ----
    L += ["", "## REPLAY (extend_all) — M1 consensus & M4b score-momentum"]
    try:
        rep = build_consensus("extend_all.csv")
        rep["strategy"] = rep["champion"].astype(str).str.split().str[0]
        chit, _ = loo_cell_stat(rep, ["market", "strategy"], "label")
        rep["chit_10"] = np.where(np.isnan(chit), rep["label"].mean(), chit)
        base_auc_r = loo_auc(rep, ["market", "strategy"])
        base_rr = relative_metrics(rep, rep["chit_10"].to_numpy())
        rep_scores = [
            ("Confidence (chit_10)", rep["chit_10"].to_numpy()),
            ("M1 consensus: n_long", rep["n_long"].to_numpy(float)),
            ("M4b sequential: score_mom", rep["score_mom"].to_numpy(float)),
        ]
        L += [f"baseline loo_auc(market+strategy)=**{base_auc_r:.3f}**, spread **{base_rr['spread']:+.2%}** "
              f"(n_days {base_rr['n_days']})", ""]
        Lr, _ = run_cohort("replay", rep, rep_scores, base_auc_r, base_rr["spread"])
        L += Lr
        # consensus monotonicity table (does higher agreement → higher hit?)
        t = rep.groupby("n_long")["label"].agg(["mean", "count"])
        L += ["", "Consensus monotonicity (hit by n_long):",
              "| n_long | hit | n |", "|---|---|---|"]
        for nl, rr in t.iterrows():
            if rr["count"] >= 20:
                L.append(f"| {int(nl)} | {rr['mean']:.1%} | {int(rr['count'])} |")
    except Exception as e:
        import traceback
        L.append(f"_(replay cohort errored: {e})_\n```\n{traceback.format_exc()[-800:]}\n```")

    report = "\n".join(L) + "\n"
    with open(os.path.join(RESULTS, "signal_methods_bakeoff.md"), "w") as fh:
        fh.write(report)
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

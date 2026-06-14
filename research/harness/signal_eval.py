"""
Shared dual-metric evaluator for the four-method signal bake-off.

Every method emits a per-flip SCORE (higher = stronger). We judge each on BOTH
framings, against the Confidence baseline scored identically:

  ABSOLUTE (precision): top-quartile-by-score forward 10d rel-hit vs base + boot CI,
                        plus roc_auc on the binary win label.
  RELATIVE (rank):      within each (date, market) cross-section (≥ min_flips), the
                        rank-IC = Spearman(score, rel_10d), and the top-minus-bottom
                        tercile spread of rel_10d. Bootstrap CI over DAYS (the
                        independent unit — handles overlapping forward windows).

Reuses evaluator._boot_ci semantics; cohort df must carry: date, market, label,
fwd_10d_rel.
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from evaluator import _boot_ci  # noqa: E402  (kept for parity / reuse)


def absolute_metrics(df: pd.DataFrame, score: np.ndarray, q: float = 0.75) -> dict:
    from sklearn.metrics import roc_auc_score
    y = df["label"].to_numpy(int)
    m = ~np.isnan(score)
    base = y.mean()
    auc = roc_auc_score(y[m], score[m]) if len(set(y[m])) > 1 else float("nan")
    s, yy = score[m], y[m]
    thr = np.quantile(s, q)
    top = yy[s >= thr].astype(float)
    lo, hi = _boot_ci(top) if len(top) >= 10 else (float("nan"), float("nan"))
    return {"auc": auc, "base": base, "topq_hit": top.mean() if len(top) else float("nan"),
            "topq_n": int(len(top)), "topq_lo": lo, "topq_hi": hi,
            "lift": (top.mean() - base) if len(top) else float("nan")}


def _boot_mean_ci(arr: np.ndarray, n_boot: int = 2000, seed: int = 7) -> tuple[float, float]:
    arr = arr[~np.isnan(arr)]
    if len(arr) < 5:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    bs = [arr[rng.integers(0, len(arr), len(arr))].mean() for _ in range(n_boot)]
    return (float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5)))


def relative_metrics(df: pd.DataFrame, score: np.ndarray, min_flips: int = 3) -> dict:
    from scipy.stats import spearmanr
    g = df.copy()
    g["_s"] = score
    g["_r"] = g["fwd_10d_rel"].to_numpy(float)
    g = g[~g["_s"].isna() & ~g["_r"].isna()]
    ics, spreads = [], []
    for _, grp in g.groupby(["date", "market"]):
        if len(grp) < min_flips or grp["_s"].nunique() < 2:
            continue
        ic = spearmanr(grp["_s"], grp["_r"]).correlation
        if not np.isnan(ic):
            ics.append(ic)
        thi = grp["_s"].quantile(2 / 3)
        tlo = grp["_s"].quantile(1 / 3)
        hi = grp.loc[grp["_s"] >= thi, "_r"].mean()
        lo = grp.loc[grp["_s"] <= tlo, "_r"].mean()
        if not (np.isnan(hi) or np.isnan(lo)):
            spreads.append(hi - lo)
    ics = np.array(ics, float)
    spreads = np.array(spreads, float)
    ic_lo, ic_hi = _boot_mean_ci(ics)
    sp_lo, sp_hi = _boot_mean_ci(spreads)
    return {"rank_ic": float(np.nanmean(ics)) if len(ics) else float("nan"),
            "ic_lo": ic_lo, "ic_hi": ic_hi,
            "spread": float(np.nanmean(spreads)) if len(spreads) else float("nan"),
            "sp_lo": sp_lo, "sp_hi": sp_hi, "n_days": int(len(spreads))}


def evaluate(df: pd.DataFrame, score: np.ndarray, name: str, min_flips: int = 3) -> dict:
    a = absolute_metrics(df, score)
    r = relative_metrics(df, score, min_flips=min_flips)
    return {"name": name, **a, **r}


def fmt(r: dict) -> str:
    return (f"- **{r['name']}** · ABS: AUC {r['auc']:.3f}, top-q hit {r['topq_hit']:.1%} "
            f"(lift {r['lift']:+.1%}, CI[{r['topq_lo']:.1%},{r['topq_hi']:.1%}], n{r['topq_n']}) "
            f"· REL: rank-IC {r['rank_ic']:+.3f} (CI[{r['ic_lo']:+.3f},{r['ic_hi']:+.3f}]), "
            f"spread {r['spread']:+.2%} (CI[{r['sp_lo']:+.2%},{r['sp_hi']:+.2%}], {r['n_days']}d)")

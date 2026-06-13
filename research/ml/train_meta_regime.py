"""
Step 2 — does meta-labeling GENERALIZE across regimes?

Phase 4 failed (CV spread -12.2%) on n=533 single-regime (bull) live flips —
the model learned bull noise that anti-generalized. The question: with a
regime-DIVERSE dataset, does a confidence model's top-half beat its
bottom-half out-of-sample in BOTH bull and bear?

Design choice (deviation from plan, better-grounded): use the REPLAY grids
for BOTH regimes rather than mixing bull-live + bear-replay. Rationale —
uniform feature set, regime-balanced, far larger n (8.5k flips vs 533), and
no live-vs-replay fidelity mismatch. The flip EVENTS are reconstructed but
the FEATURES (score, consensus, price-derived rs/vol/roc) and LABEL (10d
index-relative forward return) are clean.

Features (all available for every replay flip): log champion_score,
consensus (mean S1..S12 position), rs_20d, vol_20d, roc_20d, dow, market,
family, regime. Label: fwd_10d_rel > 0.

Honesty rails: replay flips ≈ but ≠ live emissions; this tests feature→
forward-return predictability across regimes, not a production-ready model.
A negative result ("doesn't generalize even across regimes") keeps rules;
a positive result is suggestive, not a cutover green light.

Output: research/results/p4_meta_regime.md
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "research", "harness"))
sys.path.insert(0, os.path.join(REPO, "research", "ml"))

from costs import INDEX_PROXY  # noqa: E402
from evaluator import closes, fwd_ret  # noqa: E402
from regime_tag import tag  # noqa: E402
from train_meta import FAMILY, hist_feats  # noqa: E402

RESULTS = os.path.join(REPO, "research", "results")
STRATS = [f"S{i}" for i in range(1, 13)]
EMBARGO_DAYS = 28  # ~20 trading days


def sequential_folds(dates: pd.Series, k: int = 5, embargo_days: int = EMBARGO_DAYS):
    """Strictly-causal anchored walk-forward (fixes the purged_folds leak the
    verification found: train ONLY on data before the test block, minus an
    embargo). Test blocks are the last k contiguous time-slices; training is
    the expanding history that precedes each."""
    d = pd.to_datetime(dates).reset_index(drop=True)
    order = d.sort_values().index.values
    qs = np.quantile(np.arange(len(order)), np.linspace(0, 1, k + 2))
    bounds = [order[int(q)] for q in qs]
    emb = pd.Timedelta(days=embargo_days)
    for i in range(1, k + 1):  # skip the first slice (pure training seed)
        te = order[(np.arange(len(order)) >= qs[i]) & (np.arange(len(order)) < qs[i + 1])]
        if len(te) == 0:
            continue
        te_start = d.iloc[te].min()
        tr = d.index[d <= (te_start - emb)].values
        yield tr, te


def rs20(ticker: str, market: str, d: str) -> float:
    s, ix = closes(ticker), closes(INDEX_PROXY[market])
    if s is None or ix is None:
        return np.nan
    try:
        p = s.index.normalize().searchsorted(pd.Timestamp(d))
        q = ix.index.normalize().searchsorted(pd.Timestamp(d))
        if p < 20 or q < 20 or p >= len(s) or q >= len(ix):
            return np.nan
        return float(s.iloc[p] / s.iloc[p - 20] - 1 - (ix.iloc[q] / ix.iloc[q - 20] - 1))
    except Exception:
        return np.nan


def build_from_grid(path: str) -> pd.DataFrame:
    """Reconstruct BUY flips from a replay grid, keeping features at the flip
    cursor (champion_score, consensus, champion family) + price-derived rs/
    vol/roc + regime + label."""
    cols = ["ticker", "market", "date", "champion", "champion_score", "state"] \
        + [f"{s}_pos" for s in STRATS]
    g = pd.read_csv(path, usecols=cols).sort_values(["ticker", "date"])
    g["consensus"] = g[[f"{s}_pos" for s in STRATS]].mean(axis=1)
    g["prev"] = g.groupby("ticker")["state"].shift(1)
    fl = g[g["prev"].notna() & (g["state"] != g["prev"]) & (g["state"] == "BUY")].copy()
    fl = tag(fl)  # regime
    rows = []
    for _, r in fl.iterrows():
        x = fwd_ret(r["ticker"], r["date"], 10)
        ix = fwd_ret(INDEX_PROXY[r["market"]], r["date"], 10)
        if np.isnan(x) or np.isnan(ix) or r["regime"] not in ("bull", "bear"):
            continue
        vol, roc = hist_feats(r["ticker"], r["date"])
        rows.append(dict(
            date=r["date"], ticker=r["ticker"], market=r["market"],
            regime=r["regime"],
            log_score=np.log1p(min(float(r["champion_score"]), 1000)),
            consensus=float(r["consensus"]),
            family=FAMILY.get(str(r["champion"]).split()[0], "multi"),
            rs_20d=rs20(r["ticker"], r["market"], r["date"]),
            vol_20d=vol, roc_20d=roc,
            dow=pd.Timestamp(r["date"]).dayofweek,
            label=int((x - ix) > 0),
        ))
    return pd.DataFrame(rows)


FEATS_NUM = ["log_score", "consensus", "rs_20d", "vol_20d", "roc_20d", "dow"]
FEATS_CAT = ["market", "family", "regime"]


def main() -> int:
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.metrics import roc_auc_score

    parts = []
    for f in ("extend_all.csv", "daily_all.csv"):
        p = os.path.join(REPO, "research", "data", "replay", f)
        if os.path.exists(p):
            parts.append(build_from_grid(p))
    df = pd.concat(parts, ignore_index=True).dropna(subset=["label"])
    df = df.sort_values("date").reset_index(drop=True)
    print(f"dataset: {len(df)} BUY flips | "
          f"regime: {df.regime.value_counts().to_dict()} | "
          f"base rate {df.label.mean():.1%}")

    X = pd.get_dummies(df[FEATS_NUM + FEATS_CAT], columns=FEATS_CAT)
    y = df["label"].values
    oof = pd.Series(np.nan, index=df.index)
    rows = []
    for fold, (tr, te) in enumerate(sequential_folds(df["date"]), 1):
        if len(tr) < 200 or len(te) < 50:
            continue
        clf = HistGradientBoostingClassifier(
            max_depth=3, max_iter=200, learning_rate=0.06,
            min_samples_leaf=30, l2_regularization=1.0, random_state=7)
        clf.fit(X.iloc[tr], y[tr])
        p = clf.predict_proba(X.iloc[te])[:, 1]
        oof.iloc[te] = p
        auc = roc_auc_score(y[te], p) if len(set(y[te])) > 1 else np.nan
        rows.append(dict(fold=fold, n=len(te), auc=auc))

    ok = oof.notna()
    def spread(mask):
        g = df[mask & ok]
        if len(g) < 40:
            return None, 0
        med = oof[g.index].median()
        top = g[oof[g.index] >= med]["label"].mean()
        bot = g[oof[g.index] < med]["label"].mean()
        return top - bot, len(g)

    pooled, npool = spread(pd.Series(True, index=df.index))
    bull_s, nbull = spread(df.regime == "bull")
    bear_s, nbear = spread(df.regime == "bear")

    L = ["# Step 2 — meta-labeling across regimes (causal walk-forward CV)", "",
         f"Replay-only, regime-diverse: {len(df)} BUY flips "
         f"({df.regime.value_counts().to_dict()}), {X.shape[1]} features, "
         "STRICTLY-CAUSAL anchored walk-forward CV (train only on data before "
         "each test block minus a 28d embargo — fixes the leak the "
         "verification panel found). Tests whether confidence top-half beats "
         "bottom-half OOS in EACH regime.", "",
         f"Mean fold AUC: {np.nanmean([r['auc'] for r in rows]):.3f} "
         f"({len(rows)} folds)", "",
         "| Slice | top-vs-bottom spread | n |",
         "|---|---|---|",
         f"| pooled | {pooled:+.1%} | {npool} |" if pooled is not None else "| pooled | n/a | |",
         f"| **bull** | {bull_s:+.1%} | {nbull} |" if bull_s is not None else "| bull | n/a | |",
         f"| **bear** | {bear_s:+.1%} | {nbear} |" if bear_s is not None else "| bear | n/a | |",
         "",
         "Target: ≥ +10pp and POSITIVE IN BOTH regimes (generalizes). "
         "Negative/regime-flipping spread → still doesn't generalize → keep "
         "rules. Caveat: replay flips reconstructed; features/labels clean."]
    report = "\n".join(L)
    with open(os.path.join(RESULTS, "p4_meta_regime.md"), "w") as fh:
        fh.write(report + "\n")
    print("\n" + report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

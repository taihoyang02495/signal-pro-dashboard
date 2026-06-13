"""
Phase 4 — meta-labeling: a secondary model that decides which BUY flips to
trust (López de Prado, AFML ch.3). The rule layer is exhausted (Phase 3
verdict); this is the remaining credible path to the precision targets.

Dataset: pooled LIVE BUY flips (A1 US/KR + TW extension — artifact-free,
unlike the daily replay). Label: 10d index-relative forward return > 0.
Features (all available at flip time, ≤12 per the decision doc):
  rsi, adx, macd_sign, log-bounded score, market, strategy family,
  rs_20d (B4), vol_20d, roc_20d, day-of-week
  + consensus level joined from the daily replay grid where available.

Model: HistGradientBoostingClassifier (sklearn; dependency-light stand-in
for LightGBM — same family).
Validation: PURGED sequential 5-fold CV with a 20-trading-day embargo
between folds (no shuffling, no leakage), per AFML ch.7.
Success criteria (decision doc): top-half-confidence flips beat bottom-half
by ≥10pp on 10d rel-hit, stable sign across folds.

Run:  research/data/venv/bin/python research/ml/train_meta.py
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

from evaluator import closes  # noqa: E402
from walkforward import rs_20d  # noqa: E402

RESULTS = os.path.join(REPO, "research", "results")
DATA = os.path.join(REPO, "research", "data")

FAMILY = {  # strategy → family (A3 clusters are weak; use design families)
    "S1": "trend", "S2": "trend", "S3": "trend",
    "S4": "meanrev", "S5": "meanrev", "S6": "meanrev",
    "S7": "volume", "S8": "volume",
    "S9": "multi", "S10": "multi", "S11": "volmom", "S12": "volmom",
}
EMBARGO_DAYS = 28   # calendar ≈ 20 trading days


def hist_feats(ticker: str, d: str) -> tuple[float, float]:
    """vol_20d (ann.) and roc_20d at flip date from cached prices."""
    s = closes(ticker)
    if s is None:
        return np.nan, np.nan
    idx = s.index.normalize()
    p = idx.searchsorted(pd.Timestamp(d))
    if p < 21 or p >= len(s):
        return np.nan, np.nan
    w = s.iloc[p - 20:p + 1]
    ret = w.pct_change().dropna()
    return float(ret.std() * np.sqrt(252)), float(w.iloc[-1] / w.iloc[0] - 1)


def build() -> pd.DataFrame:
    a1 = pd.read_csv(os.path.join(DATA, "audit", "flips_enriched.csv"))
    tw = pd.read_csv(os.path.join(DATA, "audit", "flips_enriched_tw.csv"))
    df = pd.concat([a1, tw], ignore_index=True)
    df = df[(df["to_signal"] == "BUY") & df["fwd_10d_rel"].notna()].copy()
    df["label"] = (df["fwd_10d_rel"] > 0).astype(int)
    df["family"] = df["best_strategy"].str.split().str[0].map(FAMILY)
    df["log_score"] = np.log1p(df["score"].clip(0, 1000))   # B5 bounding
    df["macd_sign"] = np.sign(df["macd"].fillna(0))
    df["dow"] = pd.to_datetime(df["date"]).dt.dayofweek

    rs, vol, roc = [], [], []
    for r in df.itertuples():
        rs.append(rs_20d(r.ticker, r.market, r.date))
        v, rr = hist_feats(r.ticker, r.date)
        vol.append(v)
        roc.append(rr)
    df["rs_20d"], df["vol_20d"], df["roc_20d"] = rs, vol, roc

    # consensus level from the daily replay grid where the date overlaps
    g = pd.read_csv(os.path.join(DATA, "replay", "daily_all.csv"),
                    usecols=["ticker", "date"] + [f"S{i}_pos" for i in range(1, 13)])
    g["consensus"] = g[[f"S{i}_pos" for i in range(1, 13)]].mean(axis=1)
    df = df.merge(g[["ticker", "date", "consensus"]], on=["ticker", "date"],
                  how="left")
    return df


FEATS_NUM = ["rsi", "adx", "macd_sign", "log_score", "rs_20d", "vol_20d",
             "roc_20d", "consensus", "dow"]
FEATS_CAT = ["market", "family"]


def purged_folds(dates: pd.Series, k: int = 5):
    """Sequential folds with an embargo gap around each test block."""
    d = pd.to_datetime(dates)
    qs = d.quantile(np.linspace(0, 1, k + 1)).values
    for i in range(k):
        lo, hi = qs[i], qs[i + 1]
        test = (d >= lo) & (d <= hi)
        emb = pd.Timedelta(days=EMBARGO_DAYS)
        train = (d < lo - emb) | (d > hi + emb)
        yield np.where(train)[0], np.where(test)[0]


def main() -> int:
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.metrics import roc_auc_score

    df = build()
    print(f"dataset: {len(df)} BUY flips with matured labels "
          f"({df.label.mean():.1%} positive) | markets: "
          f"{df.market.value_counts().to_dict()}")

    X = pd.get_dummies(df[FEATS_NUM + FEATS_CAT], columns=FEATS_CAT)
    y = df["label"].values

    rows, oof = [], pd.Series(np.nan, index=df.index)
    for fold, (tr, te) in enumerate(purged_folds(df["date"]), 1):
        if len(tr) < 100 or len(te) < 30:
            continue
        clf = HistGradientBoostingClassifier(
            max_depth=3, max_iter=150, learning_rate=0.08,
            min_samples_leaf=25, l2_regularization=1.0, random_state=7)
        clf.fit(X.iloc[tr], y[tr])
        p = clf.predict_proba(X.iloc[te])[:, 1]
        oof.iloc[te] = p
        auc = roc_auc_score(y[te], p) if len(set(y[te])) > 1 else np.nan
        top = df.iloc[te][p >= np.median(p)]
        bot = df.iloc[te][p < np.median(p)]
        spread = top.label.mean() - bot.label.mean()
        rows.append(dict(fold=fold, n_test=len(te), auc=auc,
                         top_hit=top.label.mean(), bot_hit=bot.label.mean(),
                         spread=spread))
        print(f"  fold {fold}: n={len(te)} AUC={auc:.3f} "
              f"top-half {top.label.mean():.1%} vs bottom-half "
              f"{bot.label.mean():.1%} (spread {spread:+.1%})")

    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(RESULTS, "p4_meta_cv.csv"), index=False)

    ok = df.dropna(subset=["label"]).index[oof.notna()]
    pooled_top = df.loc[ok][oof[ok] >= oof[ok].median()]
    pooled_bot = df.loc[ok][oof[ok] < oof[ok].median()]
    spread = pooled_top.label.mean() - pooled_bot.label.mean()

    L = ["# Phase 4 — meta-labeling purged-CV results", "",
         f"Dataset: {len(df)} live BUY flips (US/KR/TW), label = 10d "
         f"index-relative > 0 ({df.label.mean():.1%} base rate).",
         f"Model: HistGradientBoosting, {X.shape[1]} features, purged "
         f"sequential 5-fold CV, {EMBARGO_DAYS}-day embargo.", "",
         res.round(3).to_string(index=False), "",
         f"**Pooled out-of-fold: top-half {pooled_top.label.mean():.1%} vs "
         f"bottom-half {pooled_bot.label.mean():.1%} → spread "
         f"{spread:+.1%}** (target ≥ +10pp; folds with positive spread: "
         f"{(res.spread > 0).sum()}/{len(res)})", "",
         "By market (pooled OOF, top vs bottom half within market):"]
    for m, g in df.loc[ok].assign(p=oof[ok]).groupby("market"):
        t = g[g.p >= g.p.median()]
        b = g[g.p < g.p.median()]
        L.append(f"- {m}: top {t.label.mean():.1%} vs bottom "
                 f"{b.label.mean():.1%} (n={len(g)})")
    report = "\n".join(L)
    with open(os.path.join(RESULTS, "p4_meta_cv.md"), "w") as fh:
        fh.write(report + "\n")
    print("\n" + report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""
Phase 1 — does conditioning Confidence on champion-strategy and RS beat the
market-only number? Validated OUT-OF-FOLD before any dashboard change.

Today's Confidence = the flip's MARKET trailing hit-rate (same for every flip
in a market). Candidate granularity (each already shown to differ in A1):
  - champion strategy FAMILY (trend/meanrev/volume/multi/volmom)
  - RS sign (20d relative strength > 0 vs <= 0)

We compare leave-one-out AUC of the predicted P(BUY beats index @10d) under:
  M0 market-only · M1 +family · M2 +RS · M3 +both
Cell estimates use empirical-Bayes shrinkage toward the market mean (thin
cells → trust the market base). LOO = each flip predicted from all OTHERS,
so AUC is honest (no fitting on self).

Primary data: live BUY flips (clean). Replay BUY flips corroborate at scale.
Output: research/results/confidence_granularity.md
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "research", "ml"))

from costs import INDEX_PROXY  # noqa: E402
from evaluator import closes  # noqa: E402
from regime_tag import tag, _replay_flips  # noqa: E402
from train_meta import FAMILY  # noqa: E402

RESULTS = os.path.join(REPO, "research", "results")
K = 12.0  # EB shrinkage strength


def rs_sign(ticker: str, market: str, d: str) -> int:
    s, ix = closes(ticker), closes(INDEX_PROXY[market])
    if s is None or ix is None:
        return 0
    try:
        p = s.index.normalize().searchsorted(pd.Timestamp(str(d)))
        q = ix.index.normalize().searchsorted(pd.Timestamp(str(d)))
        if p < 20 or q < 20 or p >= len(s) or q >= len(ix):
            return 0
        rs = s.iloc[p] / s.iloc[p - 20] - 1 - (ix.iloc[q] / ix.iloc[q - 20] - 1)
        return 1 if rs > 0 else -1
    except Exception:
        return 0


def load_live() -> pd.DataFrame:
    a = pd.read_csv(os.path.join(REPO, "research", "data", "audit", "flips_enriched.csv"))
    tw = pd.read_csv(os.path.join(REPO, "research", "data", "audit", "flips_enriched_tw.csv"))
    df = pd.concat([a, tw], ignore_index=True)
    df = df[(df.to_signal == "BUY") & df.fwd_10d_rel.notna()].copy()
    df["label"] = (df.fwd_10d_rel > 0).astype(int)
    df["family"] = df.best_strategy.str.split().str[0].map(FAMILY).fillna("multi")
    df["rs"] = [rs_sign(r.ticker, r.market, r.date) for r in df.itertuples()]
    return df.reset_index(drop=True)


def load_replay() -> pd.DataFrame:
    from evaluator import fwd_ret
    parts = []
    for f in ("extend_all.csv", "daily_all.csv", "kr_bear_all.csv"):
        p = os.path.join(REPO, "research", "data", "replay", f)
        if not os.path.exists(p):
            continue
        g = pd.read_csv(p, usecols=["ticker", "market", "date", "champion", "state"]).sort_values(["ticker", "date"])
        g["prev"] = g.groupby("ticker")["state"].shift(1)
        fl = g[g.prev.notna() & (g.state != g.prev) & (g.state == "BUY")].copy()
        parts.append(fl)
    df = pd.concat(parts, ignore_index=True)
    rel = []
    for r in df.itertuples():
        x = fwd_ret(r.ticker, r.date, 10); ix = fwd_ret(INDEX_PROXY[r.market], r.date, 10)
        rel.append(x - ix if not (np.isnan(x) or np.isnan(ix)) else np.nan)
    df["fwd_10d_rel"] = rel
    df = df[df.fwd_10d_rel.notna()].copy()
    df["label"] = (df.fwd_10d_rel > 0).astype(int)
    df["family"] = df.champion.astype(str).str.split().str[0].map(FAMILY).fillna("multi")
    df["rs"] = [rs_sign(r.ticker, r.market, r.date) for r in df.itertuples()]
    return df.reset_index(drop=True)


def loo_auc(df: pd.DataFrame, keys: list[str]) -> float:
    """Leave-one-out predicted P(win) by shrunk cell mean over `keys`, AUC vs
    actual label. keys=[] → global; ['market'] → market-only; etc."""
    from sklearn.metrics import roc_auc_score
    y = df["label"].values
    n = len(df)
    gmean = y.mean()
    preds = np.empty(n)
    # market base for shrinkage target
    mkt_sum = df.groupby("market")["label"].transform("sum").values
    mkt_cnt = df.groupby("market")["label"].transform("count").values
    if keys:
        csum = df.groupby(keys)["label"].transform("sum").values
        ccnt = df.groupby(keys)["label"].transform("count").values
    for i in range(n):
        base = (mkt_sum[i] - y[i]) / (mkt_cnt[i] - 1) if mkt_cnt[i] > 1 else gmean
        if not keys:
            preds[i] = base
        else:
            cs, cc = csum[i] - y[i], ccnt[i] - 1
            preds[i] = (cs + K * base) / (cc + K) if cc >= 0 else base
    return roc_auc_score(y, preds) if len(set(y)) > 1 else float("nan")


def marginal_tables(df: pd.DataFrame, label: str) -> list[str]:
    L = [f"### {label} (n={len(df)} BUY flips, base hit {df.label.mean():.0%})", ""]
    L.append("By champion family:")
    fam = df.groupby("family")["label"].agg(["mean", "count"])
    L += ["| family | hit | n |", "|---|---|---|"]
    for f, r in fam.iterrows():
        L.append(f"| {f} | {r['mean']:.0%} | {int(r['count'])} |")
    L.append("")
    L.append("By RS sign:")
    rsg = df[df.rs != 0].groupby("rs")["label"].agg(["mean", "count"])
    L += ["| RS | hit | n |", "|---|---|---|"]
    for s, r in rsg.iterrows():
        L.append(f"| {'>0' if s == 1 else '<=0'} | {r['mean']:.0%} | {int(r['count'])} |")
    L.append("")
    L.append("LOO-AUC (higher = better ranking of forward outcomes):")
    L += ["| model | AUC |", "|---|---|"]
    for name, keys in [("M0 market-only", ["market"]),
                       ("M1 +family", ["market", "family"]),
                       ("M2 +RS", ["market", "rs"]),
                       ("M3 +family +RS", ["market", "family", "rs"])]:
        L.append(f"| {name} | {loo_auc(df, keys):.3f} |")
    L.append("")
    return L


def main() -> int:
    L = ["# Phase 1 — Confidence granularity validation", "",
         "Out-of-fold (leave-one-out) AUC of shrunk cell-mean P(win) vs "
         "actual. If M1/M2/M3 beat M0 (market-only), the granularity is "
         "validated and worth shipping. Marginal tables show the raw "
         "differentiators.", ""]
    live = load_live()
    L += marginal_tables(live, "LIVE flips (primary)")
    try:
        rep = load_replay()
        L += marginal_tables(rep, "REPLAY flips (corroboration, reconstructed)")
    except Exception as e:
        L.append(f"_(replay corroboration skipped: {e})_")
    report = "\n".join(L)
    with open(os.path.join(RESULTS, "confidence_granularity.md"), "w") as fh:
        fh.write(report + "\n")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

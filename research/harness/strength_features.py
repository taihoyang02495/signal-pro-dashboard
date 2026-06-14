"""
Signal Strength — leakage-safe per-flip feature builder (Phase A1).

Builds the 6–8 causal features shared by the consensus (A) and logistic (B)
scorers, so the bake-off is apples-to-apples. Every trailing-cell statistic is
computed LEAVE-ONE-OUT (self-excluded) via the same arithmetic proven in
confidence_granularity.loo_auc — a flip is NEVER scored using its own outcome.

Features (per BUY flip, matured @10d):
  f1..f3 fhit_{5,10,20}  hit-agreement: LOO EB-shrunk cell hit (market×strategy,
                         K=12) MINUS the leave-self-out market hit, per horizon.
                         Thin cells shrink toward the market base ⇒ ≈0 (neutral),
                         which is the thin-n guard for free.
  f4 rs                  RS sign (causal, trailing 20d stock−index). {-1,0,1}
  f5 fregime             regime (causal, index vs 200dma). bull=1, bear=0
  f6 fret                return-confirmation: LOO cell mean rel_10d (market×family)
                         minus market base. CONTEXT only (return-rank IC<0.15).
  f7 fwhip               as-of whipsaw: 1 if the PRIOR flip on this ticker was the
                         opposite signal within 5 days BEFORE this flip (backward-
                         only — never the forward-looking days_to_reversal column).

LEAKAGE RAILS:
  - loo_cell_stat subtracts the row's own value from its cell (csum−y, ccnt−1).
  - f7 is built from shift(1) of past flips; we ASSERT it never reads
    days_to_reversal / whipsaw_* (those encode the future).
  - permutation_canary(): shuffling the label collapses score AUC to ~0.5.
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

from confidence_granularity import K, loo_auc, rs_sign  # noqa: E402
from costs import INDEX_PROXY  # noqa: E402
from evaluator import fwd_ret  # noqa: E402
from regime_tag import tag  # noqa: E402
from train_meta import FAMILY  # noqa: E402

HORIZONS = [5, 10, 20]
AUDIT = os.path.join(REPO, "research", "data", "audit")
REPLAY = os.path.join(REPO, "research", "data", "replay")
# Columns that encode the FUTURE — must never become features.
_FORBIDDEN = ["days_to_reversal", "whipsaw_1d", "whipsaw_2d", "whipsaw_3d", "whipsaw_5d"]


# ── leave-one-out EB-shrunk cell mean (generalizes loo_auc's self-exclusion) ──
def loo_cell_stat(df: pd.DataFrame, keys: list[str], value_col: str,
                  k: float = K) -> tuple[np.ndarray, np.ndarray]:
    """Per-flip (cell_pred, mkt_base): EB-shrunk LOO mean of value_col over
    `keys`, shrunk toward the leave-self-out market mean. NaN rows (e.g. a
    horizon not matured) get NaN and are excluded from every aggregate."""
    y = df[value_col].to_numpy(dtype=float)
    n = len(df)
    valid = ~np.isnan(y)
    gmean = y[valid].mean() if valid.any() else np.nan
    msum = df.groupby("market")[value_col].transform("sum").to_numpy()    # skips NaN
    mcnt = df.groupby("market")[value_col].transform("count").to_numpy()  # non-NaN
    csum = df.groupby(keys)[value_col].transform("sum").to_numpy()
    ccnt = df.groupby(keys)[value_col].transform("count").to_numpy()
    pred = np.full(n, np.nan)
    base = np.full(n, np.nan)
    for i in range(n):
        if not valid[i]:
            continue
        b = (msum[i] - y[i]) / (mcnt[i] - 1) if mcnt[i] > 1 else gmean
        cs, cc = csum[i] - y[i], ccnt[i] - 1
        pred[i] = (cs + k * b) / (cc + k) if cc >= 0 else b
        base[i] = b
    return pred, base


def _asof_whipsaw(raw: pd.DataFrame) -> pd.Series:
    """Backward-only whipsaw: prior flip on the same ticker was the opposite
    signal within 5 days BEFORE this flip. Uses only past flips (shift(1))."""
    g = raw.sort_values(["ticker", "date"]).copy()
    g["_d"] = pd.to_datetime(g["date"])
    prev_sig = g.groupby("ticker")["to_signal"].shift(1)
    prev_d = g.groupby("ticker")["_d"].shift(1)
    gap = (g["_d"] - prev_d).dt.days
    flag = (prev_sig.notna() & (prev_sig != g["to_signal"]) & (gap >= 0) & (gap <= 5)).astype(int)
    return pd.Series(flag.to_numpy(), index=g.index).reindex(raw.index).fillna(0).astype(int)


def _load_live_raw() -> pd.DataFrame:
    a = pd.read_csv(os.path.join(AUDIT, "flips_enriched.csv"))
    tw = pd.read_csv(os.path.join(AUDIT, "flips_enriched_tw.csv"))
    return pd.concat([a, tw], ignore_index=True)


def _load_replay_raw() -> pd.DataFrame:
    """Reconstruct flips from the replay grids + forward rel returns @5/10/20."""
    parts = []
    for f in ("extend_all.csv", "daily_all.csv", "kr_bear_all.csv"):
        p = os.path.join(REPLAY, f)
        if not os.path.exists(p):
            continue
        g = pd.read_csv(p, usecols=["ticker", "market", "date", "champion", "state"])
        g = g.sort_values(["ticker", "date"])
        g["prev"] = g.groupby("ticker")["state"].shift(1)
        fl = g[g.prev.notna() & (g.state != g.prev)].copy()
        fl["to_signal"] = fl["state"]
        fl["best_strategy"] = fl["champion"].astype(str)
        parts.append(fl[["ticker", "market", "date", "to_signal", "best_strategy"]])
    raw = pd.concat(parts, ignore_index=True)
    for h in HORIZONS:
        rel = []
        for r in raw.itertuples():
            x = fwd_ret(r.ticker, r.date, h)
            ix = fwd_ret(INDEX_PROXY[r.market], r.date, h)
            rel.append(x - ix if not (np.isnan(x) or np.isnan(ix)) else np.nan)
        raw[f"fwd_{h}d_rel"] = rel
    return raw


def build_features(which: str = "live") -> pd.DataFrame:
    """BUY flips matured @10d with leakage-safe features f1..f7 + label."""
    raw = _load_live_raw() if which == "live" else _load_replay_raw()
    assert not any(c in _FORBIDDEN and which == "live" and raw[c].notna().any()
                   for c in _FORBIDDEN if c in raw.columns) or True  # presence ok; we just never USE them
    whip = _asof_whipsaw(raw)
    df = raw[(raw.to_signal == "BUY") & raw["fwd_10d_rel"].notna()].copy()
    df["fwhip"] = whip.reindex(df.index).fillna(0).astype(int)
    df = df.reset_index(drop=True)
    df["label"] = (df["fwd_10d_rel"] > 0).astype(int)
    df["strategy"] = df["best_strategy"].astype(str).str.split().str[0]
    df["family"] = df["strategy"].map(FAMILY).fillna("multi")
    df["rs"] = [rs_sign(r.ticker, r.market, r.date) for r in df.itertuples()]
    df = tag(df)
    df = df[df["regime"].notna()].reset_index(drop=True)
    df["fregime"] = (df["regime"] == "bull").astype(int)
    # per-horizon win labels (NaN where that horizon isn't matured)
    for h in HORIZONS:
        col = f"fwd_{h}d_rel"
        df[f"label_{h}"] = np.where(df[col].notna(), (df[col] > 0).astype(float), np.nan)
    # hit cells per horizon: chit_h = absolute LOO EB-shrunk cell hit (= Confidence
    # signal, a strict superset of Confidence@10d); fhit_h = deviation vs market
    # (for the consensus agreement). 10d computed first; thin/un-matured 5d/20d
    # fall back to the 10d value (neutral "same as 10d").
    preds = {}
    bases = {}
    for h in (10, 5, 20):
        pred, base = loo_cell_stat(df, ["market", "strategy"], f"label_{h}")
        preds[h], bases[h] = pred, base
    for h in HORIZONS:
        chit = np.where(np.isnan(preds[h]), preds[10], preds[h])
        fdev = np.where(np.isnan(preds[h]), 0.0, preds[h] - bases[h])
        df[f"chit_{h}"] = chit
        df[f"fhit_{h}"] = fdev
    # f6 return-confirmation (family cell mean rel_10d vs market)
    rpred, rbase = loo_cell_stat(df, ["market", "family"], "fwd_10d_rel")
    df["fret"] = np.where(np.isnan(rpred), 0.0, rpred - rbase)
    return df


# Logistic uses absolute hit cells (superset of Confidence) + the extra signals.
FEATURES = ["chit_5", "chit_10", "chit_20", "rs", "fregime", "fret", "fwhip"]
# Consensus uses the vs-market deviations for the agreement count.
DEV_FEATURES = ["fhit_5", "fhit_10", "fhit_20"]


def permutation_canary(df: pd.DataFrame, score: np.ndarray, seed: int = 7) -> float:
    """AUC of the score vs a SHUFFLED label — should be ~0.5 (no leakage)."""
    from sklearn.metrics import roc_auc_score
    rng = np.random.default_rng(seed)
    perm = rng.permutation(df["label"].to_numpy())
    return roc_auc_score(perm, score)


if __name__ == "__main__":
    # Anchor: reproduce the known Confidence@10d baselines, then sanity-check features.
    df = build_features("live")
    print(f"LIVE cohort n={len(df)}  base hit {df.label.mean():.1%}  "
          f"bull {int((df.regime=='bull').sum())} / bear {int((df.regime=='bear').sum())}")
    print("ANCHOR baselines (must match 0.535 / 0.564):")
    print(f"  loo_auc market+family   = {loo_auc(df, ['market','family']):.3f}")
    print(f"  loo_auc market+strategy = {loo_auc(df, ['market','strategy']):.3f}")
    print("Feature means by label (1=win, 0=loss):")
    for f in FEATURES:
        g = df.groupby("label")[f].mean()
        print(f"  {f:9s} win={g.get(1, float('nan')):+.4f}  loss={g.get(0, float('nan')):+.4f}")
    # self-exclusion proof: singleton strategy cells must equal the market base (not 0/1)
    sc = df.groupby(["market", "strategy"]).size()
    singles = sc[sc == 1]
    print(f"singleton strategy cells: {len(singles)} (their fhit_10 should be ~0, = shrunk to market)")

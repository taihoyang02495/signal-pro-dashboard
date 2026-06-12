"""
Walk-forward harness over the A2 replay grid.

The replay (research/data/replay/extend_all.csv) gives, per ticker × weekly
cursor, all 12 strategies' in-sample scores + in-position states and the
production champion's state. A *selection rule* turns each row (or rolling
window of rows) into an exposure/state; this module turns rule outputs into
flip streams on TRAIN/TEST splits so the evaluator can score them
out-of-sample.

Selection rules implemented (per the approved Gate-1 portfolio):
  rule_champion          — production baseline (winner-take-all)
  rule_consensus         — B1: weighted mean of the 12 position states with
                           two-threshold hysteresis (θ_hi enter / θ_lo exit)
  rs_qualifier           — B4 wrapper: BUY flips demoted unless trailing
                           20d relative strength vs market index > 0

Split convention (anchored, embargoed):
  TRAIN: cursors < 2026-01-01    TEST: cursors ≥ 2026-01-22
  (3-week embargo ≈ the 20-trading-day max forward horizon)

Daily-granularity rules (B3 persistence) need the daily replay — queued
separately; this module is cursor-granularity.
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)

from costs import INDEX_PROXY  # noqa: E402
from evaluator import closes  # noqa: E402

STRATS = [f"S{i}" for i in range(1, 13)]
TRAIN_END = "2026-01-01"
TEST_START = "2026-01-22"   # 3-week embargo


def load_grid() -> pd.DataFrame:
    df = pd.read_csv(os.path.join(REPO, "research", "data", "replay",
                                  "extend_all.csv"))
    return df.sort_values(["ticker", "date"]).reset_index(drop=True)


# ── selection rules: grid → per-row binary state ────────────────────────────

def rule_champion(g: pd.DataFrame, **_) -> pd.Series:
    """Production baseline: the champion strategy's state."""
    return (g["state"] == "BUY").astype(int)


def rule_consensus(g: pd.DataFrame, theta_hi: float = 0.4,
                   theta_lo: float = 0.25, weights: str = "equal") -> pd.Series:
    """B1: consensus exposure with two-threshold hysteresis, stateful in time.

    weights: 'equal' or 'rank' (softmax over per-row score ranks — mild tilt
    toward currently-better-scoring strategies, bounded by Phase-1a evidence
    that scores carry little forward signal).
    """
    pos = g[[f"{s}_pos" for s in STRATS]].values.astype(float)
    if weights == "rank":
        sc = g[[f"{s}_score" for s in STRATS]].values
        rk = pd.DataFrame(sc).rank(axis=1).values
        w = np.exp(rk / 4.0)
        w = w / w.sum(axis=1, keepdims=True)
        consensus = (pos * w).sum(axis=1)
    else:
        consensus = pos.mean(axis=1)
    state = np.zeros(len(g), dtype=int)
    cur = 0
    for i, c in enumerate(consensus):
        if cur == 0 and c >= theta_hi:
            cur = 1
        elif cur == 1 and c <= theta_lo:
            cur = 0
        state[i] = cur
    return pd.Series(state, index=g.index)


# ── B4 wrapper ──────────────────────────────────────────────────────────────

def rs_20d(ticker: str, market: str, d: str) -> float:
    s, ix = closes(ticker), closes(INDEX_PROXY[market])
    if s is None or ix is None:
        return np.nan
    try:
        p1 = s.index.normalize().searchsorted(pd.Timestamp(d))
        q1 = ix.index.normalize().searchsorted(pd.Timestamp(d))
        if p1 < 20 or q1 < 20 or p1 >= len(s) or q1 >= len(ix):
            return np.nan
        return float(s.iloc[p1] / s.iloc[p1 - 20] - ix.iloc[q1] / ix.iloc[q1 - 20])
    except Exception:
        return np.nan


def apply_rs_qualifier(flips: pd.DataFrame) -> pd.DataFrame:
    """B4: keep only BUY flips with positive trailing 20d relative strength
    (SELL flips pass through untouched)."""
    keep = []
    for _, r in flips.iterrows():
        if r["to_signal"] != "BUY":
            keep.append(True)
            continue
        rs = rs_20d(r["ticker"], r["market"], r["date"])
        keep.append(bool(rs > 0) if not np.isnan(rs) else True)
    return flips[pd.Series(keep, index=flips.index)].reset_index(drop=True)


# ── state stream → flip stream ──────────────────────────────────────────────

def flips_from_states(g: pd.DataFrame, states: pd.Series) -> pd.DataFrame:
    s = states.values
    prev = np.roll(s, 1)
    prev[0] = s[0]
    chg = s != prev
    out = g.loc[g.index[chg], ["date", "ticker", "market"]].copy()
    out["to_signal"] = np.where(s[chg] == 1, "BUY", "SELL")
    return out


def run_rule(grid: pd.DataFrame, rule, split: str = "test",
             **params) -> pd.DataFrame:
    """Apply a rule per ticker over the full grid (states need history),
    then keep only flips inside the requested split window."""
    streams = []
    for _, g in grid.groupby("ticker"):
        st = rule(g, **params)
        streams.append(flips_from_states(g, st))
    flips = pd.concat(streams, ignore_index=True)
    if split == "train":
        return flips[flips["date"] < TRAIN_END].reset_index(drop=True)
    if split == "test":
        return flips[flips["date"] >= TEST_START].reset_index(drop=True)
    return flips

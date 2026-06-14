"""
M1 multi-strategy consensus (+ M4b score-momentum) — replay cohort builder.

From the replay grid (Sx_pos = per-strategy long flag, causal as-of date), at each
BUY flip compute:
  n_long      = Σ Sx_pos over the 12 strategies (0–12) — how many INDEPENDENT
                strategies are simultaneously long (Condorcet / signal-stacking).
  score_mom   = champion_score − champion_score(prev row, same ticker) — the
                trigger's momentum at the flip (lag-only, causal) for M4b.
Plus forward rel_10d / label for evaluation. Replay-only (live stores only the champion).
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
from evaluator import fwd_ret  # noqa: E402
from regime_tag import tag  # noqa: E402
from train_meta import FAMILY  # noqa: E402

REPLAY = os.path.join(REPO, "research", "data", "replay")
POS_COLS = [f"S{i}_pos" for i in range(1, 13)]


def build_consensus(grid_file: str = "extend_all.csv") -> pd.DataFrame:
    p = os.path.join(REPLAY, grid_file)
    cols = ["ticker", "market", "date", "champion", "champion_score", "state"] + POS_COLS
    g = pd.read_csv(p, usecols=lambda c: c in cols)
    g = g.sort_values(["ticker", "date"]).reset_index(drop=True)
    g["prev_state"] = g.groupby("ticker")["state"].shift(1)
    g["prev_score"] = g.groupby("ticker")["champion_score"].shift(1)
    have = [c for c in POS_COLS if c in g.columns]
    g["n_long"] = g[have].sum(axis=1)
    fl = g[g["prev_state"].notna() & (g["state"] != g["prev_state"]) & (g["state"] == "BUY")].copy()
    fl["score_mom"] = fl["champion_score"] - fl["prev_score"]
    # forward 10d index-relative return
    rel = []
    for r in fl.itertuples():
        x = fwd_ret(r.ticker, r.date, 10)
        ix = fwd_ret(INDEX_PROXY[r.market], r.date, 10)
        rel.append(x - ix if not (np.isnan(x) or np.isnan(ix)) else np.nan)
    fl["fwd_10d_rel"] = rel
    fl = fl[fl["fwd_10d_rel"].notna()].copy()
    fl["label"] = (fl["fwd_10d_rel"] > 0).astype(int)
    fl["family"] = fl["champion"].astype(str).str.split().str[0].map(FAMILY).fillna("multi")
    fl = tag(fl)
    fl = fl[fl["regime"].notna()].reset_index(drop=True)
    return fl

"""
Signal Strength — approach (A): transparent consensus (Phase A2).

A single PRE-REGISTERED formulation with EQUAL, FROZEN weights and ZERO in-sample
tuning (the θ-sweep, p3_theta_sweep.md, proved tuning wins TRAIN and dies TEST).
Inherently out-of-fold: every component uses the leave-one-out cell statistics
from strength_features.build_features.

  hit_agree   = (# of {5,10,20}d where the strategy cell out-hits its market)/3
  rs_bonus    = RS sign mapped {-1,0,1} → {0, 0.5, 1}
  ret_confirm = 1 if the family cell's mean rel-α beats market (context only)
  regime_fit  = 1 if bull regime else 0
  whip_pen    = 1 if as-of whipsawed (recent opposite flip)

  raw = hit_agree + rs_bonus + ret_confirm + regime_fit − whip_pen   (equal weights)
  score0_100 = rank-percentile(raw) × 100
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# Frozen, equal weights — pre-registered in plan iridescent-foraging-flurry.md.
WEIGHTS = {"hit_agree": 1.0, "rs_bonus": 1.0, "ret_confirm": 1.0,
           "regime_fit": 1.0, "whip_pen": 1.0}


def consensus_components(df: pd.DataFrame) -> pd.DataFrame:
    c = pd.DataFrame(index=df.index)
    c["hit_agree"] = ((df["fhit_5"] > 0).astype(int)
                      + (df["fhit_10"] > 0).astype(int)
                      + (df["fhit_20"] > 0).astype(int)) / 3.0
    c["rs_bonus"] = df["rs"].map({-1: 0.0, 0: 0.5, 1: 1.0}).fillna(0.5)
    c["ret_confirm"] = (df["fret"] > 0).astype(float)
    c["regime_fit"] = df["fregime"].astype(float)
    c["whip_pen"] = df["fwhip"].astype(float)
    return c


def consensus_raw(df: pd.DataFrame) -> np.ndarray:
    c = consensus_components(df)
    raw = (WEIGHTS["hit_agree"] * c["hit_agree"]
           + WEIGHTS["rs_bonus"] * c["rs_bonus"]
           + WEIGHTS["ret_confirm"] * c["ret_confirm"]
           + WEIGHTS["regime_fit"] * c["regime_fit"]
           - WEIGHTS["whip_pen"] * c["whip_pen"])
    return raw.to_numpy(dtype=float)


def consensus_score(df: pd.DataFrame) -> np.ndarray:
    """0–100 rank-percentile of the raw consensus (monotone — AUC-invariant)."""
    raw = consensus_raw(df)
    order = pd.Series(raw).rank(method="average", pct=True)
    return (order.to_numpy() * 100.0)

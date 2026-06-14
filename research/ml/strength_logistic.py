"""
Signal Strength — approach (B): small L2-logistic, OOF (Phase A3).

A light, regularized linear model on the SAME leakage-safe features as the
consensus, fit out-of-fold with strictly-causal sequential folds (embargo ≥ the
10d horizon, fixing the leak the earlier purged-CV had). Single PRE-REGISTERED
C=1.0 — NOT searched (the GBM meta-labeler with a tuned/rich model failed and
anti-generalized, p4_meta*.md). Output = OOF P(win) → ×100 strength score.
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "research", "harness"))
sys.path.insert(0, HERE)

from strength_features import FEATURES  # noqa: E402
from train_meta_regime import sequential_folds  # noqa: E402

C_PREREG = 1.0          # frozen, not searched
EMBARGO_DAYS = 28       # ≥ 20d horizon


def logistic_oof(df: pd.DataFrame, features: list[str] = FEATURES,
                 c: float = C_PREREG, embargo_days: int = EMBARGO_DAYS) -> np.ndarray:
    """Out-of-fold P(win) per flip via strictly-causal walk-forward folds.
    Rows never in a test block (the first time-slice seed) stay NaN."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    X = df[features].to_numpy(dtype=float)
    y = df["label"].to_numpy(dtype=int)
    oof = np.full(len(df), np.nan)
    for tr, te in sequential_folds(df["date"], k=5, embargo_days=embargo_days):
        if len(tr) < 30 or len(set(y[tr])) < 2:
            continue
        sc = StandardScaler().fit(X[tr])
        clf = LogisticRegression(C=c, max_iter=1000)  # l2 is the default penalty
        clf.fit(sc.transform(X[tr]), y[tr])
        oof[te] = clf.predict_proba(sc.transform(X[te]))[:, 1]
    return oof


def logistic_score(df: pd.DataFrame, **kw) -> np.ndarray:
    """0–100 OOF strength (NaN where untested)."""
    return logistic_oof(df, **kw) * 100.0

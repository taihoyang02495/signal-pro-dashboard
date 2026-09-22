"""
wf_monthly.py — anchored walk-forward folds over monthly rebalance dates.

A copy of research/ml/train_meta_regime.sequential_folds (which imports the
ML stack); kept identical in semantics and pinned by a parity test so the
two cannot drift. Test blocks are the last k contiguous slices of the date
axis; each fold's training set is everything ending `embargo_days` before
its test block starts — strictly causal, no leak. The embargo here defaults
to 63 calendar days, the maximum hold of the monthly book (train_meta_regime
uses 28 for a 20-day horizon).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

EMBARGO_DAYS = 63


def rebalance_folds(dates, k: int = 8, embargo_days: int = EMBARGO_DAYS):
    """Yield (train_idx, test_idx) integer arrays over `dates` (positions in
    the sorted order) — the same slicing as train_meta_regime.sequential_folds:
    quantile cuts of the position axis into k+1 slices, slice 0 is the seed."""
    d = pd.to_datetime(pd.Series(list(dates))).reset_index(drop=True)
    order = d.sort_values().index.values
    qs = np.quantile(np.arange(len(order)), np.linspace(0, 1, k + 2))
    emb = pd.Timedelta(days=embargo_days)
    for i in range(1, k + 1):
        te = order[(np.arange(len(order)) >= qs[i]) & (np.arange(len(order)) < qs[i + 1])]
        if len(te) == 0:
            continue
        te_start = d.iloc[te].min()
        tr = d.index[d <= (te_start - emb)].values
        yield tr, te


def fold_slices(daily_index: pd.DatetimeIndex, rebal_dates, k: int = 8, embargo_days: int = EMBARGO_DAYS):
    """Map each fold's test block of REBALANCE dates to a mask over a DAILY
    index: from the first test rebalance (exclusive) through the rebalance
    after the last one (inclusive), so the final decision's holding month is
    scored. Returns list of (fold_no, daily_mask)."""
    rb = pd.DatetimeIndex(sorted(pd.to_datetime(list(rebal_dates))))
    out = []
    for i, (_, te) in enumerate(rebalance_folds(rb, k, embargo_days), 1):
        if len(te) == 0:
            continue
        start, last = rb[te.min()], rb[te.max()]
        pos = rb.get_loc(last)
        end = rb[pos + 1] if pos + 1 < len(rb) else daily_index[-1]
        out.append((i, (daily_index > start) & (daily_index <= end)))
    return out

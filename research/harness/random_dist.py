"""
random_dist.py — the RANDOM control as a DISTRIBUTION, not one book.

In rebalance mode a RANDOM book draws only ~12 times a year, so a single seed
is one lucky or unlucky draw. The pre-registered comparisons (W1, W4) are
against the MEAN daily series of n_seeds random books and against the
distribution of their information ratios.
"""

from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd

import portfolio_sim as PS


def random_distribution(panel: pd.DataFrame, bars: dict, cfg: PS.SimConfig, n_seeds: int = 50,
                        bench: pd.Series | None = None):
    """Returns (mean_daily: Series, per_seed: DataFrame[date x seed], summaries: DataFrame)."""
    import stats as ST
    cols, rows = {}, []
    for s in range(n_seeds):
        c = dataclasses.replace(cfg, random_book=True, seed=1000 + s)
        res = PS.simulate(panel, bars, c)
        cols[s] = res.daily["ret"]
        summ = dict(seed=s, **res.summary)
        if bench is not None:
            summ["ir"] = ST.information_ratio(res.daily["ret"], bench)
        rows.append(summ)
    per_seed = pd.DataFrame(cols)
    return per_seed.mean(axis=1), per_seed, pd.DataFrame(rows)

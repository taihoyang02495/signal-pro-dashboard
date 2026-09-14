"""
factors.py — research-side surface for the cross-sectional factor primitives.

The math lives in `lib/xfactor.py` and is imported here rather than
reimplemented, exactly as `research/harness/candidates.py` imports the
indicator helpers from `lib.signal_pro` "so there is zero indicator drift".
One implementation, one place to fix, no parity test needed because there is
nothing to diverge.

See lib/xfactor.py for the factor definitions, the literature provenance of
every constant, and the causality argument. This module adds only the
DataFrame-shaped convenience wrapper the panel builder wants.
"""

from __future__ import annotations

import os
import sys

import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, REPO)

from lib.xfactor import (  # noqa: E402,F401  (re-exported for the harness)
    BETA_WINDOW,
    DV_WINDOW,
    FORM,
    IDIO_VOL_WINDOW,
    SKIP,
    dollar_volume,
    idio_vol,
    market_residuals,
    pct_rank,
    residual_consistency,
    residual_momentum,
    zscore,
)
from lib.xfactor import compute_all as _compute_all  # noqa: E402


def compute_all(df: pd.DataFrame, ix: pd.Series) -> dict[str, pd.Series]:
    """Factor series for one name from an OHLCV frame + aligned index closes."""
    return _compute_all(df["Close"], df["Volume"], ix)

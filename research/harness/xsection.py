"""
Cross-sectional candidates S21/S22 — per (date, market) universe ranks.
S21: top-decile 12-1 momentum (Cl.shift21/Cl.shift252-1).
S22: bottom-decile 60d realized-vol with above-median momentum (defensive, bear-tilted).
"BUY flip" = ticker ENTERS the selected set. All inputs lagged (causal); the panel
rank at date d uses only closes ≤ d.
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

from candidate_replay import load_ohlcv, market_of, universe  # noqa: E402


def _panel(tickers, field_fn):
    cols = {}
    for t in tickers:
        df = load_ohlcv(t)
        if df is None or len(df) < 260:
            continue
        cols[t] = field_fn(df)
    return pd.DataFrame(cols)


def xsection_flips(name: str) -> pd.DataFrame:
    rows = []
    for mkt in ("US", "KR", "TW"):
        ts = [t for t in universe() if market_of(t) == mkt]
        if name == "S21":
            sig = _panel(ts, lambda d: d["Close"].shift(21) / d["Close"].shift(252) - 1)
            sel = sig.rank(axis=1, pct=True) >= 0.90               # top decile momentum
        else:  # S22 defensive low-vol + above-median momentum
            vol = _panel(ts, lambda d: d["Close"].pct_change().rolling(60).std())
            mom = _panel(ts, lambda d: d["Close"].shift(21) / d["Close"].shift(252) - 1).reindex_like(vol)
            lowvol = vol.rank(axis=1, pct=True) <= 0.10
            abovemed = mom.gt(mom.median(axis=1), axis=0)
            sel = lowvol & abovemed
        sel = sel.fillna(False)
        entered = sel & (~sel.shift(1).fillna(False))             # 0→1 membership
        for t in sel.columns:
            for d in entered.index[entered[t].to_numpy()]:
                rows.append({"date": pd.Timestamp(d).strftime("%Y-%m-%d"),
                             "ticker": t, "market": mkt, "to_signal": "BUY"})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    for nm in ("S21", "S22"):
        fl = xsection_flips(nm)
        print(f"{nm}: {len(fl)} entry flips")

"""
Step 0 of the regime-stratified simulation — locate + tag bull/bear regimes.

Regime = market index close vs its trailing 200-day SMA (matches
lib.selection.regime). The SMA at date d uses only closes ≤ d, so tagging a
flip on date d with that day's regime introduces NO look-ahead.

Provides:
  regime_series(market)        -> pd.Series(date -> 'bull'|'bear')
  tag(df, market_col, date_col)-> df + 'regime' column
  bear_stretches(market)       -> list of (start, end, n_days, max_dd)

As a script: prints the per-market bear-stretch table and the
per-(market, regime) flip counts for the replay grids + live flips —
the feasibility gate for Steps 1-2.

Usage: research/data/venv/bin/python research/harness/regime_tag.py
"""

from __future__ import annotations

import os
import sqlite3
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

from costs import INDEX_PROXY  # noqa: E402
from evaluator import closes  # noqa: E402

SMA = 200
LOCAL_DB = "/Users/taehoyang/ClaudeTY/Signal Pro Batch/data/signals.db"

_regime_cache: dict[str, pd.Series] = {}


def regime_series(market: str) -> pd.Series:
    """date(normalized) -> 'bull'/'bear' for a market's index, vectorized.
    bull where close >= rolling-200 SMA (min_periods=200), else bear; the
    first 199 bars (no SMA yet) are dropped."""
    if market in _regime_cache:
        return _regime_cache[market]
    s = closes(INDEX_PROXY[market])
    if s is None:
        _regime_cache[market] = pd.Series(dtype=object)
        return _regime_cache[market]
    sma = s.rolling(SMA, min_periods=SMA).mean()
    reg = pd.Series(np.where(s >= sma, "bull", "bear"), index=s.index.normalize())
    reg = reg[sma.notna().values]
    _regime_cache[market] = reg
    return reg


def tag(df: pd.DataFrame, market_col: str = "market",
        date_col: str = "date") -> pd.DataFrame:
    """Add 'regime' = regime of the row's market index on the row's date.
    Exact-date match (a flip date is always a trading day for its index);
    rows whose date predates the 200-bar warmup get regime NaN."""
    out = df.copy()
    out["_d"] = pd.to_datetime(out[date_col]).dt.normalize()
    reg = np.full(len(out), None, dtype=object)
    for m, idx in out.groupby(market_col).groups.items():
        rs = regime_series(m)
        if not len(rs):
            continue
        sub = out.loc[idx, "_d"]
        reg_vals = rs.reindex(sub.values).values
        reg[[out.index.get_loc(i) for i in idx]] = reg_vals
    out["regime"] = reg
    return out.drop(columns="_d")


def bear_stretches(market: str):
    rs = regime_series(market)
    s = closes(INDEX_PROXY[market])
    out, start = [], None
    for d, r in rs.items():
        if r == "bear" and start is None:
            start = d
        elif r != "bear" and start is not None:
            seg = s[(s.index.normalize() >= start) & (s.index.normalize() < d)]
            dd = float(seg.min() / seg.cummax().max() - 1) if len(seg) else np.nan
            out.append((start.date(), d.date(), len(seg), round(dd * 100, 1)))
            start = None
    if start is not None:
        seg = s[s.index.normalize() >= start]
        dd = float(seg.min() / seg.cummax().max() - 1) if len(seg) else np.nan
        out.append((start.date(), rs.index[-1].date(), len(seg), round(dd * 100, 1)))
    return out


def _replay_flips(path: str) -> pd.DataFrame:
    """Reconstruct flips (state transitions) from a replay grid."""
    df = pd.read_csv(path, usecols=["ticker", "market", "date", "state"])
    df = df.sort_values(["ticker", "date"])
    df["prev"] = df.groupby("ticker")["state"].shift(1)
    fl = df[df["prev"].notna() & (df["state"] != df["prev"])].copy()
    fl["to_signal"] = fl["state"]
    return fl[["date", "ticker", "market", "to_signal"]]


def _live_flips() -> pd.DataFrame:
    con = sqlite3.connect(LOCAL_DB)
    fl = pd.read_sql_query(
        "SELECT date, ticker, market, to_signal FROM inflection_events", con)
    con.close()
    return fl


def main() -> int:
    print("=== Bear-regime stretches (200dma) ===")
    for m in ("US", "KR", "TW"):
        st = bear_stretches(m)
        rs = regime_series(m)
        bear_frac = (rs == "bear").mean() if len(rs) else float("nan")
        span = f"{rs.index[0].date()}..{rs.index[-1].date()}" if len(rs) else "n/a"
        print(f"\n{m}  [{span}]  bear={bear_frac:.0%} of days, {len(st)} stretches")
        for s, e, n, dd in st:
            if n >= 5:
                print(f"   {s} -> {e}  {n}d  maxDD {dd}%")

    print("\n=== Flip coverage by (market, regime) ===")
    sources = {
        "extend_all (weekly)": os.path.join(REPO, "research", "data", "replay", "extend_all.csv"),
        "daily_all (daily)": os.path.join(REPO, "research", "data", "replay", "daily_all.csv"),
    }
    for label, path in sources.items():
        if not os.path.exists(path):
            continue
        fl = tag(_replay_flips(path))
        print(f"\n{label}: {len(fl)} flips")
        print(fl.groupby(["market", "regime"]).size().to_string())
    live = tag(_live_flips())
    print(f"\nlive inflection_events: {len(live)} flips")
    print(live.groupby(["market", "regime"]).size().to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())

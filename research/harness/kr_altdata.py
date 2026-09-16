"""
kr_altdata.py — research-side loader for the KR point-in-time dataset.

Reads the per-(family, year) CSVs the backfill writes under
paths.ALTDATA/kr/ (all names), and can top up from Turso (kr_* tables,
universe names only) for dates past the CSV cache. Returns wide frames
indexed by date with KRX 6-digit tickers as columns, plus the OHLCV dict
portfolio_sim consumes (tickers in the repo's .KS/.KQ spelling, index under
IDX_KS11).

Adjusted prices come from KRX's own daily change via kr_data.adjust_factor —
no yfinance, no survivors-only listing.
"""

from __future__ import annotations

import glob
import os
import sys

import numpy as np
import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)
sys.path.insert(0, REPO)

import paths as P  # noqa: E402
from lib import kr_data as K  # noqa: E402

ALT = os.path.join(P.ALTDATA, "kr")
FAMILY_COLS = {
    "ohlcv": ("open", "high", "low", "close", "volume", "value_krw", "chg_pct"),
    "mcap": ("close", "mcap", "volume", "value_krw", "shares"),
    "fund": ("bps", "per", "pbr", "eps", "div", "dps"),
    "flows": ("foreign_net", "inst_net", "pension_net", "indiv_net", "other_corp_net"),
}


def load_long(family: str, start: str | None = None, end: str | None = None,
              turso_topup: bool = False) -> pd.DataFrame:
    """Long frame: date | ticker | board | <family cols>. CSV cache first."""
    frames = []
    for p in sorted(glob.glob(os.path.join(ALT, f"{family}_*.csv"))):
        try:
            frames.append(pd.read_csv(p, dtype={"ticker": str}))
        except Exception:
            continue
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["date", "ticker", "board", *FAMILY_COLS[family]])
    if turso_topup:
        try:
            from lib.turso_db import query_kr
            last = df["date"].max() if len(df) else None
            rows = query_kr(family, start=(pd.Timestamp(last) + pd.Timedelta(days=1)).strftime("%Y-%m-%d") if last else start, end=end)
            if rows:
                df = pd.concat([df, pd.DataFrame(rows)[["date", "ticker", "board", *FAMILY_COLS[family]]]], ignore_index=True)
        except Exception as e:                       # cache-only is a valid state
            print(f"[kr_altdata] turso top-up skipped: {type(e).__name__}: {e}")
    if not len(df):
        return df
    df["ticker"] = df["ticker"].astype(str).str.zfill(6)
    # A resumed backfill can re-append one board of a date whose other board
    # had failed; keep the last write per (date, ticker).
    df = df.drop_duplicates(subset=["date", "ticker"], keep="last")
    if "volume" in df.columns:
        # Holidays the exchange calendar does not know come back from KRX as
        # the previous session's prices with zero volume everywhere; they are
        # not sessions and must not become bars or decision dates.
        vol = df.groupby("date")["volume"].sum()
        phantom = set(vol[vol == 0].index)
        if phantom:
            print(f"[kr_altdata] dropping {len(phantom)} phantom session(s): {sorted(phantom)[:5]}")
            df = df[~df["date"].isin(phantom)]
    df["date"] = pd.to_datetime(df["date"])
    if start:
        df = df[df["date"] >= pd.Timestamp(start)]
    if end:
        df = df[df["date"] <= pd.Timestamp(end)]
    return df.drop_duplicates(["date", "ticker"]).sort_values(["date", "ticker"]).reset_index(drop=True)


def wide(df_long: pd.DataFrame, col: str) -> pd.DataFrame:
    """date x ticker matrix of one column."""
    if not len(df_long):
        return pd.DataFrame()
    return df_long.pivot(index="date", columns="ticker", values=col).sort_index()


def universe_pit() -> pd.DataFrame:
    p = os.path.join(ALT, "universe_pit.csv")
    if not os.path.exists(p):
        return pd.DataFrame(columns=["date", "ticker", "board", "in_kospi200", "in_kosdaq150", "mcap_rank"])
    u = pd.read_csv(p, dtype={"ticker": str})
    u["ticker"] = u["ticker"].str.zfill(6)
    u["date"] = pd.to_datetime(u["date"])
    return u


def board_of(df_long: pd.DataFrame) -> dict:
    """Last known board per ticker (KOSPI/KOSDAQ) for the yf suffix."""
    if not len(df_long):
        return {}
    return df_long.dropna(subset=["board"]).groupby("ticker")["board"].last().to_dict()


def kr_bars(ohlcv_long: pd.DataFrame, index_ohlcv: pd.DataFrame | None = None) -> dict:
    """{ '005930.KS': OHLCV(adjusted), ..., 'IDX_KS11': index OHLCV } for portfolio_sim.

    Adjusted via kr_data.adjust_factor per name. Open/High/Low/Close are the
    ADJUSTED series so fills and returns are split-consistent; raw close is
    kept as `close_raw`. Volume is raw shares.
    """
    out = {}
    if not len(ohlcv_long):
        return out
    boards = board_of(ohlcv_long)
    for t, g in ohlcv_long.groupby("ticker"):
        g = g.sort_values("date").set_index("date")
        if len(g) < 30:
            continue
        adj = K.adjusted_ohlcv(g[["open", "high", "low", "close", "chg_pct"]])
        df = pd.DataFrame({
            "Open": adj["adj_open"], "High": adj["adj_high"], "Low": adj["adj_low"], "Close": adj["adj_close"],
            "Volume": g["volume"].astype(float), "close_raw": g["close"].astype(float),
        })
        df.index = pd.DatetimeIndex(df.index).normalize()
        out[K.to_yf(t, boards.get(t, "KOSPI"))] = df
    if index_ohlcv is not None and len(index_ohlcv):
        ix = index_ohlcv.copy()
        ix.index = pd.DatetimeIndex(ix.index).normalize()
        out["IDX_KS11"] = ix
    return out


def rebalance_dates(sessions: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Last session of each month (decision dates)."""
    s = pd.Series(sessions, index=sessions)
    return pd.DatetimeIndex(sorted(s.groupby(sessions.to_period("M")).max()))

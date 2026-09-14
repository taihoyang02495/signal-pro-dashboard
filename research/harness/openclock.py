"""
openclock.py — forward returns on the clock the user actually trades.

Every number this program ever published was close-to-close, struck at the
signal's own close (entry_lag=0). The user places reservation orders that fill
at the next OPEN. Those are different returns: the first overnight gap after a
signal is precisely the part a close-signal / open-fill trader cannot capture,
and for counter-trend signals it is where most of the documented profit sits.

One function, three clocks, so the legacy numbers stay reproducible on the
same code path as the new ones:

    c2c_lag0   Close[pos]   -> Close[pos+k]       what the repo has always done
    c2c_lag1   Close[pos+1] -> Close[pos+1+k]     Stage 0's convention
    o2o        Open[pos+1]  -> Open[pos+1+k]      the user's execution

pos is the first bar on or after the signal date (7-calendar-day tolerance,
identical to evaluator.fwd_ret). An open that cannot be filled — missing,
non-positive, outside [Low, High], a locked High==Low bar, or a KR/TW bar that
gapped at or beyond the daily price limit — is NaN. Open and Close are never
forward-filled: a NaN means "unfillable", and fabricating a fill from the
previous day's open is how a backtest buys stock on a day the market was shut.

The row-wise function is the reference; enrich_clock() is the vectorised
form for panels and is tested equal to it.
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HARNESS)

import paths as P  # noqa: E402
from costs import INDEX_PROXY  # noqa: E402

CLOCKS = ("c2c_lag0", "c2c_lag1", "o2o")

# Daily price limits. A bar that opens at or beyond the limit against the
# previous close is treated as unfillable at the open (the auction is one-sided).
LIMIT_MOVE = {"US": None, "KR": 0.30, "TW": 0.10}

# Same tolerance as evaluator.fwd_ret: a signal date that is not a bar for the
# ticker (cursor grids, holidays) maps to the first bar on or after it, but only
# within a week — otherwise the series simply does not cover the date.
MAX_GAP_DAYS = 7

_cache: dict[str, pd.DataFrame | None] = {}


def _market_of(t: str) -> str:
    t = t.upper()
    if t.endswith((".KS", ".KQ")):
        return "KR"
    if t.endswith((".TW", ".TWO")):
        return "TW"
    return "US"


def load_ohlcv(ticker: str) -> pd.DataFrame | None:
    """OHLCV from the research price cache, cached per process. NaNs kept."""
    if ticker in _cache:
        return _cache[ticker]
    df = None
    for d in (P.PRICES_REPLAY, P.PRICES):
        for name in (ticker, ticker.replace("^", "IDX_")):
            p = os.path.join(d, f"{name}.csv")
            if os.path.exists(p) and os.path.getsize(p) > 10:
                try:
                    x = pd.read_csv(p, index_col=0, parse_dates=True).sort_index()
                except Exception:
                    continue
                if "Close" in x.columns and len(x):
                    x.index = x.index.normalize()
                    df = x
                    break
        if df is not None:
            break
    _cache[ticker] = df
    return df


def clear_cache() -> None:
    _cache.clear()


# ── fills ─────────────────────────────────────────────────────────────────────

def fill_price(df: pd.DataFrame, pos: int, market: str | None = None) -> float:
    """Open price at bar `pos` if an order could plausibly fill there, else NaN."""
    if pos < 0 or pos >= len(df) or "Open" not in df.columns:
        return np.nan
    o = df["Open"].iloc[pos]
    if not np.isfinite(o) or o <= 0:
        return np.nan
    hi = df["High"].iloc[pos] if "High" in df.columns else np.nan
    lo = df["Low"].iloc[pos] if "Low" in df.columns else np.nan
    if np.isfinite(hi) and np.isfinite(lo):
        if hi == lo:                       # locked / no-trade bar
            return np.nan
        if o > hi * (1 + 1e-9) or o < lo * (1 - 1e-9):
            return np.nan                  # corrupt bar
    lim = LIMIT_MOVE.get(market or "US")
    if lim is not None and pos > 0:
        pc = df["Close"].iloc[pos - 1]
        if np.isfinite(pc) and pc > 0 and abs(o / pc - 1.0) >= lim - 1e-9:
            return np.nan                  # opened at the limit
    return float(o)


def _pos_for(df: pd.DataFrame, d) -> int | None:
    ts = pd.Timestamp(str(d)).normalize()
    idx = df.index
    pos = int(idx.searchsorted(ts))
    if pos >= len(idx) or (idx[pos] - ts).days > MAX_GAP_DAYS:
        return None
    return pos


def fwd_ret_clock(ticker: str, d, k: int, clock: str,
                  market: str | None = None) -> float:
    """Forward return over k bars on the given clock. Reference implementation."""
    if clock not in CLOCKS:
        raise ValueError(f"clock must be one of {CLOCKS}, got {clock!r}")
    df = load_ohlcv(ticker)
    if df is None:
        return np.nan
    pos = _pos_for(df, d)
    if pos is None:
        return np.nan
    m = market or _market_of(ticker)
    if clock == "c2c_lag0":
        a, b = pos, pos + k
        if b >= len(df):
            return np.nan
        p0, p1 = df["Close"].iloc[a], df["Close"].iloc[b]
    elif clock == "c2c_lag1":
        a, b = pos + 1, pos + 1 + k
        if b >= len(df):
            return np.nan
        p0, p1 = df["Close"].iloc[a], df["Close"].iloc[b]
    else:
        a, b = pos + 1, pos + 1 + k
        if b >= len(df):
            return np.nan
        p0, p1 = fill_price(df, a, m), fill_price(df, b, m)
    if not (np.isfinite(p0) and np.isfinite(p1)) or p0 <= 0:
        return np.nan
    return float(p1 / p0 - 1.0)


def gap0(ticker: str, d, market: str | None = None) -> float:
    """Close[pos] -> Open[pos+1]: the first overnight, which a close-signal /
    open-fill trader cannot capture. Diagnostic, never a gate."""
    df = load_ohlcv(ticker)
    if df is None:
        return np.nan
    pos = _pos_for(df, d)
    if pos is None or pos + 1 >= len(df):
        return np.nan
    c = df["Close"].iloc[pos]
    o = fill_price(df, pos + 1, market or _market_of(ticker))
    if not (np.isfinite(c) and np.isfinite(o)) or c <= 0:
        return np.nan
    return float(o / c - 1.0)


# ── data quality ──────────────────────────────────────────────────────────────

def open_quality(df: pd.DataFrame) -> dict:
    """Share of bars whose Open is unusable. A feed that backfills Open with
    Close would otherwise be measured as 'no overnight effect'."""
    n = len(df)
    if n == 0 or "Open" not in df.columns:
        return {"n": n, "open_eq_close": np.nan, "open_le0": np.nan,
                "open_outside_hl": np.nan, "high_eq_low": np.nan, "bad": np.nan}
    o, c = df["Open"].to_numpy(float), df["Close"].to_numpy(float)
    hi = df["High"].to_numpy(float) if "High" in df.columns else np.full(n, np.nan)
    lo = df["Low"].to_numpy(float) if "Low" in df.columns else np.full(n, np.nan)
    eq = np.isfinite(o) & np.isfinite(c) & (o == c)
    le0 = ~np.isfinite(o) | (o <= 0)
    out = np.isfinite(hi) & np.isfinite(lo) & np.isfinite(o) & ((o > hi * (1 + 1e-9)) | (o < lo * (1 - 1e-9)))
    lock = np.isfinite(hi) & np.isfinite(lo) & (hi == lo)
    bad = eq | le0 | out | lock
    return {"n": n, "open_eq_close": float(eq.mean()), "open_le0": float(le0.mean()),
            "open_outside_hl": float(out.mean()), "high_eq_low": float(lock.mean()),
            "bad": float(bad.mean())}


def overnight_intraday(df: pd.DataFrame) -> pd.DataFrame:
    """c2o = Open_t / Close_{t-1} - 1 ; o2c = Close_t / Open_t - 1. No ffill."""
    o, c = df["Open"], df["Close"]
    return pd.DataFrame({"c2o": o / c.shift(1) - 1.0, "o2c": c / o - 1.0}, index=df.index)


# ── vectorised panel enrichment ───────────────────────────────────────────────

def _fills(df: pd.DataFrame, market: str) -> np.ndarray:
    """Per-bar fill price array (NaN where unfillable). Vectorised fill_price."""
    n = len(df)
    o = df["Open"].to_numpy(float) if "Open" in df.columns else np.full(n, np.nan)
    f = o.copy()
    f[~np.isfinite(f) | (f <= 0)] = np.nan
    if "High" in df.columns and "Low" in df.columns:
        hi, lo = df["High"].to_numpy(float), df["Low"].to_numpy(float)
        okhl = np.isfinite(hi) & np.isfinite(lo)
        f[okhl & (hi == lo)] = np.nan
        f[okhl & ((o > hi * (1 + 1e-9)) | (o < lo * (1 - 1e-9)))] = np.nan
    lim = LIMIT_MOVE.get(market)
    if lim is not None and n > 1:
        pc = np.concatenate([[np.nan], df["Close"].to_numpy(float)[:-1]])
        hit = np.isfinite(pc) & (pc > 0) & np.isfinite(o) & (np.abs(o / pc - 1.0) >= lim - 1e-9)
        f[hit] = np.nan
    return f


def enrich_clock(stream: pd.DataFrame, horizons=(5, 10), clock: str = "o2o",
                 with_index: bool = True) -> pd.DataFrame:
    """Add fwd_{h}d (and rel_{h}d vs the market index on the same clock, and
    gap0 for o2o) to a flip/score stream with columns date, ticker, market.

    Vectorised per ticker: one searchsorted over the stream's dates, all
    horizons in one pass. Rows whose date the series does not cover get NaN.
    """
    if clock not in CLOCKS:
        raise ValueError(f"clock must be one of {CLOCKS}, got {clock!r}")
    out = stream.copy().reset_index(drop=True)
    n = len(out)
    cols = {f"fwd_{h}d": np.full(n, np.nan) for h in horizons}
    if with_index:
        cols.update({f"rel_{h}d": np.full(n, np.nan) for h in horizons})
    if clock == "o2o":
        cols["gap0"] = np.full(n, np.nan)

    dates_all = pd.to_datetime(out["date"]).dt.normalize()

    def _series_rets(df: pd.DataFrame, market: str, rows: np.ndarray):
        """Return {h: array} and gap array for the given row positions."""
        idx = df.index
        ts = dates_all.iloc[rows].to_numpy()
        pos = idx.searchsorted(ts)
        L = len(idx)
        valid = pos < L
        gapd = np.full(len(rows), np.inf)
        gapd[valid] = (idx.values[pos[valid]] - ts[valid]) / np.timedelta64(1, "D")
        valid &= gapd <= MAX_GAP_DAYS
        close = df["Close"].to_numpy(float)
        fills = _fills(df, market) if clock == "o2o" else None
        res = {}
        if clock == "c2c_lag0":
            base = pos
            p0 = np.where(valid & (base < L), close[np.minimum(base, L - 1)], np.nan)
        elif clock == "c2c_lag1":
            base = pos + 1
            p0 = np.where(valid & (base < L), close[np.minimum(base, L - 1)], np.nan)
        else:
            base = pos + 1
            p0 = np.where(valid & (base < L), fills[np.minimum(base, L - 1)], np.nan)
        for h in horizons:
            b = base + h
            ok = valid & (b < L)
            src = close if clock != "o2o" else fills
            p1 = np.where(ok, src[np.minimum(b, L - 1)], np.nan)
            with np.errstate(invalid="ignore", divide="ignore"):
                r = np.where(ok & np.isfinite(p0) & (p0 > 0) & np.isfinite(p1), p1 / p0 - 1.0, np.nan)
            res[h] = r
        g = None
        if clock == "o2o":
            ok = valid & (pos + 1 < L)
            c = np.where(ok, close[np.minimum(pos, L - 1)], np.nan)
            o = np.where(ok, fills[np.minimum(pos + 1, L - 1)], np.nan)
            with np.errstate(invalid="ignore", divide="ignore"):
                g = np.where(ok & np.isfinite(c) & (c > 0) & np.isfinite(o), o / c - 1.0, np.nan)
        return res, g

    for t, rows_df in out.groupby("ticker", sort=False):
        rows = rows_df.index.to_numpy()
        df = load_ohlcv(t)
        if df is None:
            continue
        m = str(rows_df["market"].iloc[0]) if "market" in rows_df.columns else _market_of(t)
        res, g = _series_rets(df, m, rows)
        for h in horizons:
            cols[f"fwd_{h}d"][rows] = res[h]
        if g is not None:
            cols["gap0"][rows] = g
        if with_index:
            ix = load_ohlcv(INDEX_PROXY.get(m, "^GSPC"))
            if ix is not None:
                ires, _ = _series_rets(ix, "US", rows)   # index has no limit move
                for h in horizons:
                    cols[f"rel_{h}d"][rows] = res[h] - ires[h]
    for k, v in cols.items():
        out[k] = v
    return out

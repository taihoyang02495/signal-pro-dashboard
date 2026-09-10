"""
Replay candidate signals → per-ticker BUY-flip streams (+ daily positions for the
orthogonality test), reusing the engine's exact entry/exit timing.

State machine mirrors lib.signal_pro backtest core (same-bar; flat→buy, in_pos→sell)
and ADDS research-only exits: entry-relative `stop` and `max_hold` (time-box). A
candidate that wins WITH a stop would need a small engine extension (flagged).

ANCHOR (__main__): reproduce the engine's S1 position on a spot ticker from our
imported indicators + state machine and diff vs the replay grid's S1_pos — proves
zero indicator/state drift before any candidate is trusted.
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, REPO)

import candidates as C  # noqa: E402
from costs import INDEX_PROXY  # noqa: E402

PRICES = os.path.join(REPO, "research", "data", "prices_replay")
REPLAY = os.path.join(REPO, "research", "data", "replay")
_idx_cache: dict[str, pd.Series] = {}


def market_of(ticker: str) -> str:
    if ticker.endswith((".KS", ".KQ")):
        return "KR"
    if ticker.endswith(".TW"):
        return "TW"
    return "US"


def load_ohlcv(ticker: str) -> pd.DataFrame | None:
    p = os.path.join(PRICES, f"{ticker}.csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, index_col=0, parse_dates=True)
    cols = {c.lower(): c for c in df.columns}
    need = ["open", "high", "low", "close", "volume"]
    if not all(n in cols for n in need):
        return None
    df = df.rename(columns={cols[n]: n.capitalize() for n in need})
    return df[["Open", "High", "Low", "Close", "Volume"]].dropna()


def bear_series(market: str) -> pd.Series:
    """True where the market index < its 200d SMA (causal)."""
    if market in _idx_cache:
        return _idx_cache[market]
    proxy = INDEX_PROXY[market]                      # ^GSPC / ^KS11 / ^TWII
    fn = "IDX_" + proxy.replace("^", "")
    p = os.path.join(PRICES, f"{fn}.csv")
    if not os.path.exists(p):
        _idx_cache[market] = pd.Series(dtype=bool)
        return _idx_cache[market]
    s = pd.read_csv(p, index_col=0, parse_dates=True).iloc[:, 0]
    bear = s < s.rolling(200).mean()
    _idx_cache[market] = bear
    return bear


def run_states(df: pd.DataFrame, buy: pd.Series, sell: pd.Series,
               stop: float | None, max_hold: int | None,
               trail_atr: float | None = None, atr_n: int = 22,
               lag: int = 0) -> tuple[np.ndarray, list]:
    """Return (position array 0/1 per bar, list of entry dates). Engine timing +
    research stop/max_hold (OR'd into the exit when in position).

    trail_atr — Chandelier exit (Le Beau): exit when
        Close < (highest High since entry) - trail_atr * ATR(atr_n)
    The peak is tracked from the entry bar forward, so the stop ratchets up
    with the trade and never loosens. None disables it, which reproduces the
    previous behaviour exactly.

    lag — bars between signal and action, matching the Stage 0 engine's `lag`.
    0 keeps the historical same-bar convention this module documented; pass 1
    to line research up with a v2 (lagged) engine. Both must agree or the
    anchor() drift check silently stops meaning anything.

    Defaults leave every existing caller (candidate_bakeoff) byte-identical.
    """
    idx = df.index
    p = df["Close"].to_numpy(float)
    hi = df["High"].to_numpy(float) if "High" in df.columns else p
    b = buy.reindex(idx).fillna(False).to_numpy(bool)
    sl = sell.reindex(idx).fillna(False).to_numpy(bool)

    atr_arr = None
    if trail_atr is not None:
        from lib.signal_pro import atr as _atr
        atr_arr = _atr(df["High"], df["Low"], df["Close"], n=atr_n).to_numpy(float)

    n = len(p)
    pos = np.zeros(n, dtype=np.int8)
    in_pos = False
    entry_p = 0.0
    held = 0
    peak = -np.inf
    entries = []
    for i in range(n):
        if np.isnan(p[i]):
            pos[i] = 1 if in_pos else 0
            continue
        j = i - lag
        if j < 0:
            pos[i] = 0
            continue
        if not in_pos and b[j]:
            in_pos, entry_p, held = True, p[i], 0
            peak = hi[i] if not np.isnan(hi[i]) else p[i]
            entries.append(idx[i])
        elif in_pos:
            held += 1
            if not np.isnan(hi[i]):
                peak = max(peak, hi[i])
            exit_now = sl[j]
            if stop is not None and p[i] <= entry_p * (1.0 + stop):
                exit_now = True
            if max_hold is not None and held >= max_hold:
                exit_now = True
            if (atr_arr is not None and not np.isnan(atr_arr[i])
                    and p[i] < peak - trail_atr * atr_arr[i]):
                exit_now = True
            if exit_now:
                in_pos = False
                peak = -np.inf
        pos[i] = 1 if in_pos else 0
    return pos, entries


def candidate_flips(name: str, tickers: list[str]) -> pd.DataFrame:
    """All BUY entry flips for a per-ticker candidate across the universe."""
    fn = C.PER_TICKER[name]
    rows = []
    for t in tickers:
        df = load_ohlcv(t)
        if df is None or len(df) < 260:
            continue
        mkt = market_of(t)
        bear = bear_series(mkt) if name == "S14" else None
        sig = fn(df, bear=bear)
        _, entries = run_states(df, sig["buy"], sig["sell"], sig["stop"], sig["max_hold"])
        for d in entries:
            rows.append({"date": d.strftime("%Y-%m-%d"), "ticker": t, "market": mkt, "to_signal": "BUY"})
    return pd.DataFrame(rows)


def universe() -> list[str]:
    return sorted(f[:-4] for f in os.listdir(PRICES)
                  if f.endswith(".csv") and not f.startswith("IDX_"))


# ── ANCHOR: reproduce engine S1 vs grid S1_pos ──
def _engine_s1(df):
    from lib.signal_pro import bollinger, ema, rsi  # noqa
    import ta
    Cl, Hi, Lo = df["Close"], df["High"], df["Low"]
    e20, e50, e200 = ema(Cl, 20), ema(Cl, 50), ema(Cl, 200)
    r14 = rsi(Cl, 14)
    adx = ta.trend.ADXIndicator(Hi, Lo, Cl, window=14, fillna=False).adx()
    cu = (e20 > e50) & (e20.shift(1) <= e50.shift(1))
    cd = (e20 < e50) & (e20.shift(1) >= e50.shift(1))
    buy = (cu & (adx > 25) & (Cl > e200) & (r14 < 65)).fillna(False)
    sell = (cd | (adx < 18) | (r14 > 78)).fillna(False)
    return buy, sell


def anchor(ticker="NVDA"):
    df = load_ohlcv(ticker)
    if df is None:
        return f"anchor: no prices for {ticker}"
    buy, sell = _engine_s1(df)
    pos, _ = run_states(df, buy, sell, None, None)
    posS = pd.Series(pos, index=df.index)
    grid = pd.read_csv(os.path.join(REPLAY, "daily_all.csv"),
                       usecols=["ticker", "date", "S1_pos"])
    g = grid[grid.ticker == ticker].copy()
    if not len(g):
        g = pd.read_csv(os.path.join(REPLAY, "extend_all.csv"),
                        usecols=["ticker", "date", "S1_pos"])
        g = g[g.ticker == ticker].copy()
    g["date"] = pd.to_datetime(g["date"])
    g = g.set_index("date")
    common = posS.index.intersection(g.index)
    if not len(common):
        return f"anchor: no overlapping dates for {ticker}"
    mine = posS.reindex(common).to_numpy()
    eng = g["S1_pos"].reindex(common).to_numpy()
    match = (mine == eng).mean()
    return f"anchor {ticker}: S1 position match vs grid = {match:.1%} over {len(common)} cursor dates"


if __name__ == "__main__":
    print(anchor("NVDA"))
    us = [t for t in universe() if market_of(t) == "US"][:5]
    fl = candidate_flips("S13", us)
    print(f"S13 sample flips on 5 US tickers: {len(fl)}")
    print(fl.head().to_string() if len(fl) else "(none)")

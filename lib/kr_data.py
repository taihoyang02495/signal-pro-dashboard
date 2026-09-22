"""
kr_data.py — KRX daily cross-sections via pykrx, with the failure semantics
pykrx itself lacks.

pykrx swallows every error into an EMPTY DataFrame (pykrx/website/comm/util.py
dataframe_empty_handler). A KRX block, a bad date, or an HTML error page all
look like "no data". A collector that writes whatever it gets will therefore
write GAPS into a point-in-time table and never know. This module makes
"empty on a trading day" an exception, and "empty on a non-trading day" a
clean None.

Families (one KRX cross-section per (date, board), whole market in one call):
    ohlcv   get_market_ohlcv_by_ticker      open high low close volume value_krw chg_pct
    mcap    get_market_cap_by_ticker        close mcap volume value_krw shares
    fund    get_market_fundamental_by_ticker bps per pbr eps div dps  (KRX-stamped, PIT)
    flows   get_market_net_purchases_of_equities_by_ticker x investors -> *_net (KRW)

Tickers are stored as KRX's bare 6-digit codes. to_yf()/from_yf() map to the
repo's yfinance spelling (NNNNNN.KS / .KQ).

Everything network-facing takes an injectable `fetch` so the parsing, rails
and adjustment logic are testable without KRX.
"""

from __future__ import annotations

import time
from datetime import date as _date, datetime

import numpy as np
import pandas as pd

FAMILIES = ("ohlcv", "mcap", "fund", "flows")
BOARDS = ("KOSPI", "KOSDAQ")
INVESTORS = {                        # column stem -> pykrx investor label
    "foreign": "외국인",
    "inst": "기관합계",
    "pension": "연기금",
    "indiv": "개인",
    "other_corp": "기타법인",
}
INDEX_CODES = {"KOSPI": "1001", "KOSPI200": "1028", "KOSDAQ150": "2203"}

# Data-sufficiency rails: a real KRX cross-section has far more rows than
# this; fewer means a partial or error page, not a thin day.
# Rails for "a cross-section came back": below this the frame is treated as
# a failed fetch (pykrx swallows errors into empty/short frames). KOSDAQ had
# 1,212 listed names in Jan 2017 and the fundamentals table carries ~1,194
# of them (no PER/PBR row for some), so 1,200 flagged every early-2017
# session; 1,000 keeps a true empty/partial reply (0 or a few hundred rows)
# distinguishable from a full one.
MIN_ROWS = {"KOSPI": 700, "KOSDAQ": 1000}
POLITE_SLEEP = 0.4
RETRIES = 3

COLS = {
    "ohlcv": {"시가": "open", "고가": "high", "저가": "low", "종가": "close",
              "거래량": "volume", "거래대금": "value_krw", "등락률": "chg_pct"},
    "mcap": {"종가": "close", "시가총액": "mcap", "거래량": "volume",
             "거래대금": "value_krw", "상장주식수": "shares"},
    "fund": {"BPS": "bps", "PER": "per", "PBR": "pbr", "EPS": "eps", "DIV": "div", "DPS": "dps"},
}


class KRXEmptyError(RuntimeError):
    """KRX returned nothing (or too little) for a trading day."""


# ── calendar & mapping ────────────────────────────────────────────────────────

def is_krx_session(d) -> bool:
    ts = pd.Timestamp(d).normalize()
    try:
        import exchange_calendars as xc
        cal = xc.get_calendar("XKRX")
        return bool(cal.is_session(ts.strftime("%Y-%m-%d")))
    except Exception:
        return ts.weekday() < 5


def ymd(d) -> str:
    return pd.Timestamp(d).strftime("%Y%m%d")


def to_yf(code: str, board: str) -> str:
    return f"{str(code).zfill(6)}.{'KS' if board.upper() == 'KOSPI' else 'KQ'}"


def from_yf(ticker: str) -> tuple[str, str | None]:
    t = ticker.strip().upper()
    if "." in t:
        code, suf = t.split(".", 1)
        return code.zfill(6), {"KS": "KOSPI", "KQ": "KOSDAQ"}.get(suf)
    return t.zfill(6), None


# ── fetch ─────────────────────────────────────────────────────────────────────

def _pykrx():
    from pykrx import stock  # imported lazily: pulls matplotlib at import
    return stock


def _default_fetch(family: str, d: str, board: str, investor: str | None = None) -> pd.DataFrame:
    s = _pykrx()
    if family == "ohlcv":
        return s.get_market_ohlcv_by_ticker(d, board)
    if family == "mcap":
        return s.get_market_cap_by_ticker(d, board)
    if family == "fund":
        return s.get_market_fundamental_by_ticker(d, board)
    if family == "flows":
        return s.get_market_net_purchases_of_equities_by_ticker(d, d, board, investor)
    raise ValueError(family)


def _normalize(family: str, raw: pd.DataFrame, d: str, board: str, investor: str | None = None) -> pd.DataFrame:
    if raw is None or not len(raw):
        return pd.DataFrame()
    df = raw.copy()
    df.index = df.index.astype(str).str.zfill(6)
    df.index.name = "ticker"
    if family == "flows":
        col = "순매수거래대금"
        if col not in df.columns:
            return pd.DataFrame()
        out = df[[col]].rename(columns={col: f"{investor}_net"})
    else:
        keep = {k: v for k, v in COLS[family].items() if k in df.columns}
        if len(keep) < len(COLS[family]) - 1:      # tolerate one missing column at most
            return pd.DataFrame()
        out = df[list(keep)].rename(columns=keep)
    out = out.apply(pd.to_numeric, errors="coerce")
    out["date"] = pd.Timestamp(d).strftime("%Y-%m-%d")
    out["board"] = board
    return out


def fetch_xs(family: str, d, board: str, fetch=None, retries: int = RETRIES,
             sleep: float = POLITE_SLEEP) -> pd.DataFrame | None:
    """One (date, board) cross-section for a family. Empty on a session -> raise.

    Returns None on a non-session (nothing to fetch, not an error), a frame
    indexed by 6-digit ticker with `date` and `board` columns otherwise.
    """
    if family not in FAMILIES:
        raise ValueError(f"unknown family {family!r}")
    ds = ymd(d)
    if not is_krx_session(ds):
        return None
    fetch = fetch or _default_fetch
    last_err = None
    for attempt in range(retries):
        try:
            if family == "flows":
                parts = []
                for stem, label in INVESTORS.items():
                    raw = fetch("flows", ds, board, label)
                    part = _normalize("flows", raw, ds, board, stem)
                    if not len(part):
                        parts = []
                        break
                    parts.append(part.drop(columns=["date", "board"]))
                    time.sleep(sleep)
                df = pd.concat(parts, axis=1) if parts else pd.DataFrame()
                if len(df):
                    df["date"] = pd.Timestamp(ds).strftime("%Y-%m-%d")
                    df["board"] = board
            else:
                df = _normalize(family, fetch(family, ds, board), ds, board)
            n_ok = int(df.dropna(how="all", subset=[c for c in df.columns if c not in ("date", "board")]).shape[0]) if len(df) else 0
            if n_ok >= MIN_ROWS[board]:
                return df
            last_err = f"{family}/{board}/{ds}: {n_ok} rows < {MIN_ROWS[board]}"
        except Exception as e:                      # pykrx normally swallows; be defensive anyway
            last_err = f"{family}/{board}/{ds}: {type(e).__name__}: {e}"
        time.sleep(sleep * (2 ** attempt))
    raise KRXEmptyError(last_err or f"{family}/{board}/{ds}: empty")


def is_phantom_session(ohlcv_xs: pd.DataFrame) -> bool:
    """True when an OHLCV cross-section is a market holiday the calendar does
    not know: KRX answers such a date with the previous session's prices,
    zero volume everywhere and no investor flows (2026-06-03, the local-
    election day, and 2026-07-17 were both missing from exchange_calendars
    4.13). A genuine session has non-zero volume in almost every name."""
    if ohlcv_xs is None or not len(ohlcv_xs) or "volume" not in ohlcv_xs.columns:
        return False
    v = pd.to_numeric(ohlcv_xs["volume"], errors="coerce").fillna(0.0)
    return bool(v.sum() == 0)


# ── point-in-time universe ────────────────────────────────────────────────────

def pit_universe(mcap_xs: pd.DataFrame, kospi200: list | set, kosdaq150: list | set,
                 top_k: int = 300) -> set[str]:
    """Names in the top-k by market cap on the given cross-section ∪ index
    members. mcap_xs: concatenated KOSPI+KOSDAQ `mcap` frames for ONE date."""
    if mcap_xs is None or not len(mcap_xs):
        return set(map(str, kospi200)) | set(map(str, kosdaq150))
    top = mcap_xs["mcap"].sort_values(ascending=False).head(top_k).index
    return set(map(str, top)) | {str(t).zfill(6) for t in kospi200} | {str(t).zfill(6) for t in kosdaq150}


# ── adjustment from KRX's own daily change ───────────────────────────────────

def adjust_factor(close: pd.Series, chg_pct: pd.Series, tol: float = 0.005) -> pd.Series:
    """Backward adjustment factor from KRX's published daily % change.

    KRX's 등락률 on day t is computed against the ADJUSTED previous close
    (기준가), so close_t / (1 + chg_t/100) is what yesterday's close is worth
    in today's share terms. Where that differs from the raw previous close
    by more than `tol`, a corporate action happened overnight and every
    earlier bar is scaled by the ratio. Returns factor_t such that
    adj_close_t = close_t * factor_t (factor == 1 on the last bar).
    """
    c = close.astype(float)
    g = chg_pct.astype(float) / 100.0
    implied_prev = c / (1.0 + g)
    ratio = implied_prev / c.shift(1)
    ratio = ratio.where(np.isfinite(ratio), 1.0)
    ratio = ratio.where((ratio - 1.0).abs() > tol, 1.0)
    # factor_t = product of ratio_s for all s > t
    rev = ratio.iloc[::-1].cumprod().iloc[::-1]
    factor = rev.shift(-1).fillna(1.0)
    return factor


def adjusted_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Add adj_open/high/low/close columns to a per-ticker daily frame that
    has open/high/low/close/chg_pct."""
    f = adjust_factor(df["close"], df["chg_pct"])
    out = df.copy()
    for c in ("open", "high", "low", "close"):
        out[f"adj_{c}"] = out[c].astype(float) * f
    return out


# ── Turso rows ────────────────────────────────────────────────────────────────

def rows_for_turso(family: str, df: pd.DataFrame, tickers: set[str] | None = None) -> list[dict]:
    """Long rows for lib.turso_db.kr_statements. Restrict to `tickers` if given."""
    if df is None or not len(df):
        return []
    sub = df if tickers is None else df[df.index.isin(tickers)]
    out = []
    for t, r in sub.iterrows():
        d = {"date": r["date"], "ticker": str(t), "board": r["board"]}
        for c in sub.columns:
            if c in ("date", "board"):
                continue
            v = r[c]
            d[c] = None if (v is None or (isinstance(v, float) and not np.isfinite(v))) else v
        out.append(d)
    return out

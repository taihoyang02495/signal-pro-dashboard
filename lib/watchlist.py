"""
watchlist.py — TY's own tickers on the Signals DB page (TY 2026-12-14: "내가 직접 티커를 넣어서,
그 종목 시그널 변화를 보고 싶다", e.g. ETFs such as SOXX, QQQ). Display only.

One shared list in Turso (table `watchlist`, behind the site login), at most MAX names.
Market from the Yahoo suffix: .KS/.KQ = KR, .TW/.TWO = TW, anything else = US.

A name is scored like a default-scope name, with three differences:
  * tag "관심종목": it shows in the change timeline, but not in the state-count cards
    (those stay the CMP scope) and its hit cells form their own Benjamini-Hochberg family;
  * the market benchmark itself (SPY / 069500.KS / 0050.TW) is scored on the absolute
    20-session return, since its excess return is always 0;
  * transitions before the day it was added are "재계산" (rebuilt from today's closes);
    from then on the daily collect logs them as published (trend_states -> trend_events).

On add, compute_one() scores it at once from 6 years of Yahoo closes (the page calls it through
POST /api/signals/watchlist); the daily collects (scripts/trend_extra.py, scripts/signaldb_daily.py)
keep it current. If the instant compute fails, the name waits for the next collect.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

TAG = "관심종목"
MAX = 30
BENCH = {"US": "SPY", "KR": "069500.KS", "TW": "0050.TW"}
_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-^=]{0,14}$")

DDL = ["""CREATE TABLE IF NOT EXISTS watchlist (ticker TEXT PRIMARY KEY, market TEXT NOT NULL,
          added_at TEXT NOT NULL, name TEXT)"""]


def normalize(t) -> str | None:
    t = str(t or "").strip().upper()
    return t if _RE.match(t) else None


def market_of(t: str) -> str:
    if t.endswith((".KS", ".KQ")):
        return "KR"
    if t.endswith((".TW", ".TWO")):
        return "TW"
    return "US"


def rows(q, market: str | None = None) -> list[dict]:
    """Stored names (oldest first); [] while the table does not exist yet."""
    try:
        if market:
            return q("SELECT * FROM watchlist WHERE market=? ORDER BY added_at, ticker", [market])
        return q("SELECT * FROM watchlist ORDER BY added_at, ticker")
    except Exception as e:  # noqa: BLE001
        if "no such table" in str(e).lower():
            return []
        raise


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def score(close, bench_close, ticker: str, market: str, added: str, name: str | None = None):
    """(stats payload, rebuilt events before `added`) for one name; (None, []) if too short."""
    from lib.signaldb_stats import compute
    is_bench = ticker == BENCH[market]
    r = compute(close.dropna(), None if is_bench else bench_close)
    if not r:
        return None, []
    ev = [e for e in r.pop("events") if e["date"] < added[:10]]
    r.update({"bench": None if is_bench else BENCH[market], "bh_q": None, "bh_cells": None, "name": name})
    return r, ev


def statements(ticker: str, market: str, payload: dict, events: list[dict], trend: dict | None) -> list:
    """Turso writes for one scored name: stats (never over a CMP-scope row), rebuilt events, trend row."""
    from lib.turso_db import build_trend_multi
    now = _now()
    st = [("INSERT INTO signaldb_stats VALUES (?,?,?,?,?,?) ON CONFLICT(market, ticker) DO UPDATE SET "
           "asof=excluded.asof, payload=excluded.payload, updated_at=excluded.updated_at WHERE tag=?",
           [market, ticker, payload["asof"], TAG, json.dumps(payload, ensure_ascii=False), now, TAG])]
    st += [("INSERT OR IGNORE INTO trend_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [e["date"], ticker, market, e["from_state"], e["to_state"], e["close"], e["sma20"],
             e["sma120"], e["prev_sessions"], e["why"], "rebuilt", now]) for e in events]
    if trend:
        st += build_trend_multi([{**trend, "ticker": ticker, "market": market}])
    return st


def compute_one(ticker: str, market: str, added: str) -> dict:
    """Instant score on add: Yahoo 6y closes -> stats, rebuilt events, today's trend row."""
    import pandas as pd
    import yfinance as yf
    from lib.trend_state import trend_state
    from lib.turso_db import execute_batch

    bench = BENCH[market]
    tick = [ticker] if ticker == bench else [ticker, bench]
    df = yf.download(tick, period="6y", auto_adjust=True, progress=False, group_by="column", threads=True)
    if df is None or df.empty:
        return {"ok": False, "why": "Yahoo에 데이터 없음"}
    close = df["Close"] if isinstance(df.columns, pd.MultiIndex) else df[["Close"]].set_axis(tick[:1], axis=1)
    close.index = pd.to_datetime(close.index).tz_localize(None)
    if ticker not in close or close[ticker].dropna().empty:
        return {"ok": False, "why": "Yahoo에 데이터 없음"}
    name = None
    try:
        name = (yf.Ticker(ticker).info or {}).get("shortName")
    except Exception:  # noqa: BLE001 — a name is nice to have
        pass
    payload, ev = score(close[ticker], close[bench] if bench in close else None, ticker, market, added, name)
    if not payload:
        return {"ok": False, "why": "종가 이력이 140거래일 미만"}
    tr = trend_state(close[ticker].dropna())
    execute_batch(statements(ticker, market, payload, ev, tr)
                  + [("UPDATE watchlist SET name=COALESCE(?, name) WHERE ticker=?", [name, ticker])])
    return {"ok": True, "asof": payload["asof"], "name": name, "events": len(ev)}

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

On add, a name the daily collect already scores (a CMP-scope stats row) is reused as it is, with no
download: its tab row and detail read that row. Otherwise compute_one() scores it at once from 6 years of Yahoo closes (the page calls it through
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


# ── reuse and English-name search (TY 2026-12-17: "기존 db 데이타 사용", "영어이름으로 추가") ──
def stored_stats(q, ticker: str) -> dict | None:
    """The stats row the daily collect already keeps for this ticker (any tag), or None."""
    try:
        r = q("SELECT market, tag, asof FROM signaldb_stats WHERE ticker=?", [ticker])
    except Exception as e:  # noqa: BLE001
        if "no such table" in str(e).lower():
            return None
        raise
    return r[0] if r else None


_SUFFIX = {"KSC": ".KS", "KOE": ".KQ", "TAI": ".TW", "TWO": ".TWO"}
_US_EX = {"NMS", "NGM", "NCM", "NYQ", "ASE", "PCX", "BTS", "NAS", "NYS", "PNK"}
_KINDS = {"EQUITY", "ETF", "INDEX", "MUTUALFUND"}


def _clean(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def db_names(q) -> dict[str, dict]:
    """{ticker: {name, market}} from the latest collector snapshot of each market and the latest
    CMP checklists. English names only (Yahoo shortName / Bloomberg); tables missing -> {}."""
    out: dict[str, dict] = {}

    def safe(sql, args=None):
        try:
            return q(sql, args or [])
        except Exception as e:  # noqa: BLE001
            if "no such table" in str(e).lower():
                return []
            raise
    for m in ("US", "KR", "TW"):
        for r in safe("SELECT ticker, company_name, market_cap FROM daily_snapshots WHERE market=? AND date="
                      "(SELECT MAX(date) FROM daily_snapshots WHERE market=?)", [m, m]):
            if r.get("company_name"):
                out[r["ticker"]] = {"name": _clean(r["company_name"]), "market": m, "cap": r.get("market_cap")}
        for r in safe("SELECT payload FROM cmp_checklist WHERE market=? ORDER BY decision_id DESC LIMIT 1", [m]):
            try:
                rows = json.loads(r["payload"]).get("checklist", [])
            except (TypeError, ValueError):
                rows = []
            for c in rows:
                if c.get("ticker") and c.get("name") and c["ticker"] not in out:
                    out[c["ticker"]] = {"name": _clean(c["name"]), "market": m}
    return out


def match_names(names: dict[str, dict], text: str, limit: int = 8) -> list[dict]:
    """Rank DB names for a query: exact ticker, ticker prefix, name prefix, word prefix, substring;
    within a rank, bigger market cap first (so "samsung" shows Samsung Electronics before Samsung Card)."""
    t = _clean(text).upper()
    if len(t) < 2:
        return []
    scored = []
    for tk, v in names.items():
        nm = v["name"].upper()
        base = tk.split(".")[0]
        if tk == t or base == t:
            s = 0
        elif tk.startswith(t):
            s = 1
        elif nm.startswith(t):
            s = 2
        elif any(w.startswith(t) for w in re.split(r"[^A-Z0-9&]+", nm)):
            s = 3
        elif t in nm:
            s = 4
        else:
            continue
        try:
            cap = -float(v.get("cap") or 0)
        except (TypeError, ValueError):
            cap = 0.0
        scored.append((s, cap, len(nm), tk, v))
    scored.sort(key=lambda x: x[:4])
    return [{"ticker": tk, "name": v["name"], "market": v["market"], "source": "db"} for _, _, _, tk, v in scored[:limit]]


def yahoo_quotes(quotes: list, limit: int = 8) -> list[dict]:
    """Yahoo search quotes -> US / KR / TW listings only, Yahoo symbols, English names."""
    out = []
    for x in quotes or []:
        sym, ex, kind = str(x.get("symbol") or ""), x.get("exchange"), str(x.get("quoteType") or "").upper()
        if not sym or kind not in _KINDS:
            continue
        if ex in _SUFFIX:
            if not sym.endswith(_SUFFIX[ex]):
                continue
        elif ex not in _US_EX or "." in sym:
            continue
        name = _clean(x.get("longname") or x.get("shortname"))
        out.append({"ticker": sym.upper(), "name": name, "market": market_of(sym.upper()),
                    "kind": kind, "source": "yahoo"})
        if len(out) >= limit:
            break
    return out


def search(q, text: str, limit: int = 8, yahoo=True) -> list[dict]:
    """English name or ticker -> candidates: DB names first, then Yahoo search (ETFs, names the
    collectors don't cover). Each carries `stored`: the daily collect already scores it."""
    names = db_names(q)
    res = match_names(names, text, limit)
    if yahoo and len(_clean(text)) >= 2:
        try:
            import yfinance as yf
            got = yahoo_quotes(yf.Search(_clean(text), max_results=10, news_count=0, lists_count=0,
                                         recommended=0, timeout=8, raise_errors=False).quotes, limit)
        except Exception:  # noqa: BLE001 — DB matches still answer
            got = []
        have = {r["ticker"] for r in res}
        res += [r for r in got if r["ticker"] not in have]
    res = res[:limit]
    try:
        tk = [r["ticker"] for r in res]
        st = {r["ticker"] for r in q(f"SELECT ticker FROM signaldb_stats WHERE ticker IN ({','.join('?' * len(tk))})", tk)} if tk else set()
    except Exception:  # noqa: BLE001
        st = set()
    for r in res:
        r["stored"] = r["ticker"] in st
    return res

"""
signaldb_inputs.py — pure helpers for scripts/signaldb_daily.py (testable without a DB or network).

  scope()             default scope = CMP holdings + top-30 non-held of the latest checklist
  live_events()       state changes between consecutive stored trend_states rows (point-in-time)
  kr_flow_summary()   Naver trend rows -> foreign / institution 5d & 20d net buy, % of market cap
  tw_flow_summary()   TWSE T86 rows -> foreign / investment-trust 5d & 20d net buy x close, % of cap
  parse_news()        yfinance Ticker.news (old and new layouts) -> [{title, publisher, date, link}]

Flows are lagged one session: the session being scored (ref) is excluded, since KR/TW
flows are only final in the evening and the collectors run right after the close.
"""
from __future__ import annotations

from datetime import datetime, timezone

from lib.signaldb_stats import why_text

TOP_N = 30


def scope(positions: list[str], checklist: list[dict], top_n: int = TOP_N) -> dict[str, str]:
    """{ticker: tag}; holdings first, then the best-ranked non-held names."""
    out = {t: "CMP 보유" for t in positions}
    by_rank = sorted((r for r in checklist if r.get("ticker") and r.get("rank") is not None),
                     key=lambda r: r["rank"])
    rank_of = {r["ticker"]: r["rank"] for r in by_rank}
    for t in list(out):
        if t in rank_of:
            out[t] = f"CMP 보유 · 순위 {rank_of[t]}"
    n = 0
    for r in by_rank:
        if r["ticker"] in out:
            continue
        if n >= top_n:
            break
        out[r["ticker"]] = f"체크리스트 #{r['rank']}"
        n += 1
    return out


def live_events(rows: list[dict]) -> list[dict]:
    """rows = trend_states rows (any order) -> one event per consecutive change per ticker."""
    by_t: dict[str, list[dict]] = {}
    for r in rows:
        by_t.setdefault(r["ticker"], []).append(r)
    out = []
    for t, rs in by_t.items():
        rs.sort(key=lambda r: r["date"])
        for a, b in zip(rs, rs[1:]):
            if not a.get("state") or not b.get("state") or a["state"] == b["state"]:
                continue
            pa = {"above120": bool(a.get("above120")), "align_up": a.get("align") == "up"}
            pb = {"above120": bool(b.get("above120")), "align_up": b.get("align") == "up",
                  "close": b.get("close"), "sma20": b.get("sma20"), "sma120": b.get("sma120")}
            out.append({"date": b["date"], "ticker": t, "market": b.get("market"),
                        "from_state": a["state"], "to_state": b["state"], "close": b.get("close"),
                        "sma20": b.get("sma20"), "sma120": b.get("sma120"),
                        "prev_sessions": a.get("state_sessions"), "why": why_text(pa, pb)})
    return out


def _num(s):
    try:
        return float(str(s).replace(",", "").replace("+", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def _sums(daily: list[tuple[str, float | None, float | None]], mcap: float | None) -> dict:
    """daily = [(date, a_value, b_value)] newest first -> 5/20-session sums as % of cap."""
    def pct(vals):
        vals = [v for v in vals if v is not None]
        return round(100 * sum(vals) / mcap, 3) if (vals and mcap) else None
    def amt(vals):   # money terms, for names without a market cap (ETFs on the watchlist)
        vals = [v for v in vals if v is not None]
        return round(sum(vals)) if vals else None
    return {"a5": pct([d[1] for d in daily[:5]]), "a20": pct([d[1] for d in daily[:20]]),
            "b5": pct([d[2] for d in daily[:5]]), "b20": pct([d[2] for d in daily[:20]]),
            "a20_amt": amt([d[1] for d in daily[:20]]), "b20_amt": amt([d[2] for d in daily[:20]]),
            "n_days": min(len(daily), 20), "through": daily[0][0] if daily else None}


def kr_flow_summary(naver_rows: list[dict], ref: str, mcap: float | None) -> dict | None:
    """naver_rows = m.stock.naver.com trend JSON; ref = session being scored (YYYY-MM-DD), excluded."""
    refc = ref.replace("-", "")
    daily = []
    for d in naver_rows or []:
        biz = str(d.get("bizdate") or "")
        if not biz or biz >= refc:
            continue
        c = _num(d.get("closePrice"))
        f, o = _num(d.get("foreignerPureBuyQuant")), _num(d.get("organPureBuyQuant"))
        daily.append((f"{biz[:4]}-{biz[4:6]}-{biz[6:]}", f * c if (f is not None and c) else None,
                      o * c if (o is not None and c) else None))
    if not daily:
        return None
    daily.sort(key=lambda x: x[0], reverse=True)
    s = _sums(daily, mcap)
    return {"foreign5": s["a5"], "foreign20": s["a20"], "inst5": s["b5"], "inst20": s["b20"],
            "foreign20_amt": s["a20_amt"], "inst20_amt": s["b20_amt"], "currency": "KRW",
            "through": s["through"], "n_days": s["n_days"], "source": "Naver",
            "note": "순매수 수량 x 종가 / 시총 (근사)"}


def tw_flow_summary(t86: list[dict], closes: dict[str, float], ref: str, mcap: float | None) -> dict | None:
    """t86 = [{date, foreign_net, trust_net}] for one code; closes = {date: close}."""
    daily = []
    for r in t86:
        if r["date"] >= ref:
            continue
        c = closes.get(r["date"])
        daily.append((r["date"], r["foreign_net"] * c if (r.get("foreign_net") is not None and c) else None,
                      r["trust_net"] * c if (r.get("trust_net") is not None and c) else None))
    if not daily:
        return None
    daily.sort(key=lambda x: x[0], reverse=True)
    s = _sums(daily, mcap)
    return {"foreign5": s["a5"], "foreign20": s["a20"], "trust5": s["b5"], "trust20": s["b20"],
            "foreign20_amt": s["a20_amt"], "trust20_amt": s["b20_amt"], "currency": "TWD",
            "through": s["through"], "n_days": s["n_days"], "source": "TWSE T86",
            "note": "순매수 주식수 x 종가 / 시총 (근사)"}


def parse_news(items: list, limit: int = 3) -> list[dict]:
    out = []
    for it in items or []:
        c = it.get("content") if isinstance(it, dict) and isinstance(it.get("content"), dict) else it
        if not isinstance(c, dict):
            continue
        title = c.get("title")
        if not title:
            continue
        pub = c.get("provider", {}).get("displayName") if isinstance(c.get("provider"), dict) else c.get("publisher")
        link = (c.get("canonicalUrl") or {}).get("url") if isinstance(c.get("canonicalUrl"), dict) else c.get("link")
        when = c.get("pubDate") or c.get("displayTime")
        if not when and c.get("providerPublishTime"):
            when = datetime.fromtimestamp(int(c["providerPublishTime"]), tz=timezone.utc).isoformat()
        if link and not str(link).startswith(("https://", "http://")):
            link = None
        out.append({"title": str(title)[:300], "publisher": pub, "date": (when or "")[:10], "link": link})
    out.sort(key=lambda x: x["date"] or "", reverse=True)
    return out[:limit]


RSS_URL = "https://feeds.finance.yahoo.com/rss/2.0/headline?s={t}&region=US&lang=en-US"


def parse_rss(xml_text: str, limit: int = 3) -> list[dict]:
    """Yahoo Finance headline RSS -> same shape as parse_news. Fallback for when the
    yfinance news endpoint answers with Yahoo's 'Will be right back' page (seen from GitHub
    runners 2026-12-08: 0/50 names in every market). Malformed XML -> []."""
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        if not title:
            continue
        link = (it.findtext("link") or "").strip() or None
        if link and not link.startswith(("https://", "http://")):
            link = None
        when = ""
        try:
            when = parsedate_to_datetime(it.findtext("pubDate") or "").astimezone(timezone.utc).date().isoformat()
        except (TypeError, ValueError):
            pass
        items.append({"title": title[:300], "publisher": (it.findtext("source") or "Yahoo Finance").strip(),
                      "date": when, "link": link})
    items.sort(key=lambda x: x["date"] or "", reverse=True)
    return items[:limit]

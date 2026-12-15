"""
signaldb_api.py — read side of the Signals DB change page (phase 1). Display only.

  timeline(q, market, days, scope)   merged change feed: technical transitions (phase 1) and
                                     fundamental/style/rank/regime changes (phase 2)
  detail(q, ticker)                  one ticker: chart, durations, hits (BH-labelled), P&L,
                                     recent transitions, flows, news, fund/style history

`q(sql, args) -> list[dict]` is injected so this module is testable without Turso.
Written by scripts/signaldb_daily.py (signaldb_stats / _flows / _news, trend_events).
"""
from __future__ import annotations

import json

from lib import bbg_store, watchlist
from lib.signaldb_fs import contributions
from lib.trend_state import STATES

FS_NOTE = ("펀더멘털·스타일 행: 주간 CMP 체크리스트 비교 (토요일 날짜). 기준값은 사전등록 연구 "
           "(research/results/signaldb_fs_prereg.md); 연구 전에는 순위권·레짐 행만 표시. "
           "점수 자체가 below bar (3층 TEST 기준 미달).")

MARKETS = ("US", "KR", "TW")
DAYS = (1, 5, 20)


def _load(s):
    try:
        return json.loads(s) if s else None
    except (TypeError, ValueError):
        return None


def _markets(market):
    m = (market or "ALL").upper()
    return MARKETS if m == "ALL" else ((m,) if m in MARKETS else ())


def _pct_rank(x, lengths):
    if x is None or not lengths:
        return None
    return round(100 * sum(1 for v in lengths if v <= x) / len(lengths))


def timeline(q, market="ALL", days=5, scope="default"):
    days = days if days in DAYS else 5
    out, breadth, asof = [], {k: {"n": 0, "prev": 0, "members": []} for k in STATES}, {}
    no_state = []
    for m in _markets(market):
        sess = [r["date"] for r in q("SELECT DISTINCT date FROM daily_snapshots WHERE market=? "
                                     "ORDER BY date DESC LIMIT ?", [m, max(days, 6)])]
        if not sess:
            continue
        asof[m] = sess[0]
        since = sess[min(days, len(sess)) - 1]
        stats = {r["ticker"]: r for r in q("SELECT ticker, tag, payload FROM signaldb_stats WHERE market=?", [m])}
        info = {t: _load(r["payload"]) or {} for t, r in stats.items()}
        flows = {r["ticker"]: _load(r["payload"]) for r in q("SELECT ticker, payload FROM signaldb_flows WHERE market=?", [m])}
        news = {r["ticker"]: _load(r["payload"]) for r in q("SELECT ticker, payload FROM signaldb_news WHERE market=?", [m])}
        names = {r["ticker"]: r["company_name"] for r in q(
            "SELECT ticker, company_name FROM daily_snapshots WHERE market=? AND date=?", [m, sess[0]])}
        ev = q("SELECT * FROM trend_events WHERE market=? AND date>=? ORDER BY date DESC", [m, since])
        for e in ev:
            t = e["ticker"]
            in_scope = t in stats
            if scope != "all" and not in_scope:
                continue
            p = info.get(t, {})
            d = ((p.get("durations") or {}).get("by_state") or {}).get(e["from_state"]) or {}
            nw = (news.get(t) or [])[:1]
            out.append({
                "kind": "tech", "market": m, "date": e["date"], "ticker": t,
                "name": p.get("name") or names.get(t), "tag": stats[t]["tag"] if in_scope else "범위 밖",
                "held": in_scope and str(stats[t]["tag"]).startswith("CMP 보유"),
                "from_state": e["from_state"], "to_state": e["to_state"],
                "from_label": STATES.get(e["from_state"]), "to_label": STATES.get(e["to_state"]),
                "why": e["why"], "prev_sessions": e["prev_sessions"], "source": e["source"],
                "prev_median": d.get("km_median"), "prev_pct": _pct_rank(e["prev_sessions"], d.get("lengths")),
                "flows": flows.get(t), "news": nw,
            })
        # breadth over the default scope (CMP holdings + top 30, not the watchlist): now vs `days` ago
        bscope = [t for t in stats if stats[t]["tag"] != watchlist.TAG]
        if bscope:
            ph = ",".join("?" * len(bscope))
            seen = set()
            for col, dt in (("n", sess[0]), ("prev", since)):
                for r in q("SELECT ticker, state, state_since, state_sessions, close, dist120, gap20_120 "
                           f"FROM trend_states WHERE market=? AND date=? AND ticker IN ({ph})",
                           [m, dt, *bscope]):
                    if r["state"] not in breadth:
                        continue
                    breadth[r["state"]][col] += 1
                    if col == "n":
                        t = r["ticker"]
                        seen.add(t)
                        breadth[r["state"]]["members"].append({
                            "ticker": t, "market": m, "name": info.get(t, {}).get("name") or names.get(t),
                            "tag": stats[t]["tag"], "held": str(stats[t]["tag"]).startswith("CMP 보유"),
                            "since": r["state_since"], "sessions": r["state_sessions"], "close": r["close"],
                            "dist120": r["dist120"], "gap20_120": r["gap20_120"], "date": sess[0]})
            no_state += [{"ticker": t, "market": m, "name": info.get(t, {}).get("name") or names.get(t),
                          "tag": stats[t]["tag"]} for t in bscope if t not in seen]
        # phase 2: weekly fund/style rows; window at least 5 sessions so a weekly batch stays visible
        since_f = sess[min(max(days, 5), len(sess)) - 1]
        for e in q("SELECT * FROM fund_events WHERE market=? AND date>=? ORDER BY date DESC", [m, since_f]):
            t = e["ticker"]
            in_scope = t in stats
            if t != "_MKT" and scope != "all" and not in_scope:
                continue
            p = info.get(t, {})
            out.append({
                "kind": e["kind"], "market": m, "date": e["date"], "ticker": t,
                "name": "시장" if t == "_MKT" else (p.get("name") or names.get(t)),
                "tag": "레짐" if t == "_MKT" else (stats[t]["tag"] if in_scope else "범위 밖"),
                "held": in_scope and str(stats[t]["tag"]).startswith("CMP 보유"),
                "type": e["type"], "label": e["label"], "from_val": e["from_val"], "to_val": e["to_val"],
                "delta": e["delta"], "direction": e["direction"], "why": e["why"], "verdict": e["verdict"],
                "source": e["source"], "rank": e["rank"], "flows": flows.get(t), "news": (news.get(t) or [])[:1],
            })
    out.sort(key=lambda r: (r["date"], r["held"]), reverse=True)
    return {"rows": out, "asof": asof, "days": days, "scope": scope,
            "breadth": {k: dict(v, label=STATES[k], members=sorted(
                v["members"], key=lambda x: (not x["held"], x["market"], x["sessions"] or 0)))
                for k, v in breadth.items()},
            "no_state": no_state,
            "fund_style": FS_NOTE}


def detail(q, ticker):
    st = q("SELECT market, tag, asof, payload FROM signaldb_stats WHERE ticker=?", [ticker])
    tr = q("SELECT * FROM trend_states WHERE ticker=? ORDER BY date DESC LIMIT 1", [ticker])
    if not st and not tr:
        return None
    market = (st[0]["market"] if st else tr[0]["market"])
    p = _load(st[0]["payload"]) if st else None
    if p:
        cells = p.get("hits") or {}
        for k, h in cells.items():
            h["verdict"] = _verdict(h)
    fl = q("SELECT payload FROM signaldb_flows WHERE ticker=?", [ticker])
    nw = q("SELECT payload FROM signaldb_news WHERE ticker=?", [ticker])
    ev = q("SELECT * FROM trend_events WHERE ticker=? ORDER BY date DESC LIMIT 12", [ticker])
    for e in ev:
        e["from_label"], e["to_label"] = STATES.get(e["from_state"]), STATES.get(e["to_state"])
    trend = tr[0] if tr else None
    if trend:
        trend["label"] = STATES.get(trend.get("state"))
    return {"ticker": ticker, "market": market, "tag": st[0]["tag"] if st else "범위 밖 (통계 없음)",
            "name": (p or {}).get("name"), "stats": p, "trend": trend, "events": ev,
            "flows": _load(fl[0]["payload"]) if fl else None, "news": _load(nw[0]["payload"]) if nw else [],
            "fund_style": fund_block(q, ticker, market),
            "valuation": _valuation(q, ticker),
            "caveat": "below bar · 기술 누적 시행 216회 · DSR ≈ 0 · 상태는 예측 신호가 아닌 위치 표시 (G1)"}


def watchlist_view(q):
    """The 관심종목 tab: each stored name with its latest trend row, the hit cell of its current
    state (BH-labelled within the watchlist family), the running spell's percentile and the last
    transition. status 'pending' = added, but not scored yet (instant compute failed)."""
    out = []
    for w in watchlist.rows(q):
        t, m = w["ticker"], w["market"]
        st = q("SELECT tag, asof, payload FROM signaldb_stats WHERE ticker=?", [t])
        p = _load(st[0]["payload"]) if st else None
        tr = q("SELECT date, state, state_since, state_sessions, close, dist120, gap20_120 "
               "FROM trend_states WHERE ticker=? ORDER BY date DESC LIMIT 1", [t])
        ev = q("SELECT date, from_state, to_state, source FROM trend_events WHERE ticker=? "
               "ORDER BY date DESC LIMIT 1", [t])
        trend = tr[0] if tr else None
        hit = None
        if p and trend and trend.get("state"):
            h = dict((p.get("hits") or {}).get(trend["state"]) or {})
            if h:
                h["verdict"] = _verdict(h)
                hit = h
        cur = ((p or {}).get("durations") or {}).get("current") or {}
        out.append({"ticker": t, "market": m, "added_at": w["added_at"],
                    "name": (p or {}).get("name") or w.get("name"),
                    "tag": st[0]["tag"] if st else watchlist.TAG, "bench": watchlist.BENCH[m],
                    "absolute": bool((p or {}).get("absolute")), "asof": (p or {}).get("asof"),
                    "trend": trend, "hit": hit, "cur_pct": cur.get("pct"),
                    "last_event": ev[0] if ev else None,
                    "status": "ok" if (p and trend) else "pending"})
    return {"items": out, "max": watchlist.MAX, "bench": watchlist.BENCH}


def _verdict(h):
    if not h.get("n"):
        return "표본 없음"
    if h.get("bh_reject"):
        return "기준률보다 높음" if (h.get("rate") or 0) > (h.get("base") or 0) else "기준률보다 낮음"
    return "기준률과 구분 불가"


def _valuation(q, ticker):
    try:
        return bbg_store.valuation(q, ticker)
    except Exception:                    # table not created yet on this database
        return None


def fund_block(q, ticker, market):
    """Fund/style history for the detail panel: rank path, factor z heatmap rows,
    contributions of the latest week, recent fund/style change rows, thresholds used."""
    hist = q("SELECT * FROM fund_scores WHERE ticker=? ORDER BY date DESC LIMIT 260", [ticker])
    hist = list(reversed(hist))
    ev = q("SELECT * FROM fund_events WHERE ticker=? ORDER BY date DESC LIMIT 12", [ticker])
    meta = q("SELECT thresholds, regime, regime_date FROM signaldb_fs_meta WHERE market=?", [market])
    thr = _load(meta[0]["thresholds"]) if meta else None
    regime = _load(meta[0]["regime"]) if meta else None
    last = hist[-1] if hist else None
    return {"history": hist, "events": ev, "thresholds": thr or {}, "regime": regime,
            "contrib": contributions(last, (regime or {}).get("weights")) if last else [],
            "asof": last["date"] if last else None, "note": FS_NOTE}

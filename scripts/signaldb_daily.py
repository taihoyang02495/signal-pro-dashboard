"""
signaldb_daily.py — daily inputs for the Signals DB change page (TY 2026-12-08, phase 1).

Runs in collect-{us,kr,tw}.yml after the session is stored (failure-isolated there):
  1. live transitions: consecutive trend_states rows -> trend_events (source='live', point-in-time)
  2. default scope = CMP holdings + top-30 non-held of the latest checklist (cmp_* tables),
     plus TY's watchlist names (lib/watchlist.py, tag "관심종목", own BH family)
  3. 6y Yahoo adjusted closes for the scope + benchmark (SPY / 069500.KS / 0050.TW)
     -> lib.signaldb_stats.compute (durations KM, 4-state hit vs benchmark, P&L, chart)
     -> Benjamini-Hochberg (q=0.10) across every (ticker, state) cell of the market's scope
     -> signaldb_stats; rebuilt transitions before LIVE_START -> trend_events (source='rebuilt')
  4. flows, lagged one session: KR Naver mobile API (TY's choice; robots.txt disallows),
     TW TWSE T86 (stored per day in tw_t86) -> signaldb_flows
  5. Yahoo news, 3 headlines per scope name -> signaldb_news
  6. phase 2: fundamental/style change rows from the stored CMP checklists
     (scripts/signaldb_fs_store.py -> fund_scores, fund_events, signaldb_fs_meta)

  python scripts/signaldb_daily.py --market KR [--skip-flows] [--skip-news] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "flows"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd  # noqa: E402

from lib.signaldb_inputs import RSS_URL, kr_flow_summary, live_events, parse_news, parse_rss, scope, tw_flow_summary  # noqa: E402
from lib.signaldb_stats import LIVE_START, ORDER, bh, compute  # noqa: E402
import signaldb_fs_store as FSS  # noqa: E402
from lib import watchlist as WL  # noqa: E402

BENCH = {"US": "SPY", "KR": "069500.KS", "TW": "0050.TW"}
Q = 0.10

DDL = [
    """CREATE TABLE IF NOT EXISTS trend_events (date TEXT NOT NULL, ticker TEXT NOT NULL, market TEXT NOT NULL,
       from_state TEXT, to_state TEXT, close REAL, sma20 REAL, sma120 REAL, prev_sessions INTEGER, why TEXT,
       source TEXT NOT NULL, logged_at TEXT, PRIMARY KEY (date, ticker))""",
    "CREATE INDEX IF NOT EXISTS idx_trend_events_mkt ON trend_events(market, date)",
    """CREATE TABLE IF NOT EXISTS signaldb_stats (market TEXT NOT NULL, ticker TEXT NOT NULL, asof TEXT,
       tag TEXT, payload TEXT, updated_at TEXT, PRIMARY KEY (market, ticker))""",
    """CREATE TABLE IF NOT EXISTS signaldb_flows (market TEXT NOT NULL, ticker TEXT NOT NULL, through TEXT,
       payload TEXT, updated_at TEXT, PRIMARY KEY (market, ticker))""",
    """CREATE TABLE IF NOT EXISTS signaldb_news (market TEXT NOT NULL, ticker TEXT NOT NULL, payload TEXT,
       updated_at TEXT, PRIMARY KEY (market, ticker))""",
    """CREATE TABLE IF NOT EXISTS tw_t86 (date TEXT NOT NULL, code TEXT NOT NULL, foreign_net REAL,
       trust_net REAL, PRIMARY KEY (date, code))""",
]


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def rows(sql, args=None):
    from lib.turso_db import execute
    r = execute(sql, args or [])
    return [dict(zip(r.columns, x)) for x in r.rows]


def batch(stmts, dry):
    if dry:
        print(f"  [dry-run] {len(stmts)} statements")
        return
    from lib.turso_db import execute_batch
    for i in range(0, len(stmts), 200):
        for attempt in range(4):         # Turso read timeouts seen 2026-12-09 under heavy concurrent load
            try:
                execute_batch(stmts[i:i + 200])
                break
            except (TimeoutError, OSError) as e:
                if attempt == 3:
                    raise
                print(f"  batch {i // 200}: {type(e).__name__}, retry {attempt + 1}/3")
                time.sleep(10 * (attempt + 1))


def step_live_events(m, dry):
    dates = [r["date"] for r in rows("SELECT DISTINCT date FROM trend_states WHERE market=? ORDER BY date DESC LIMIT 10", [m])]
    if len(dates) < 2:
        print(f"live events: {len(dates)} stored date(s), nothing to compare")
        return dates[0] if dates else None
    rs = rows("SELECT date, ticker, market, state, align, above120, close, sma20, sma120, state_sessions "
              "FROM trend_states WHERE market=? AND date>=?", [m, dates[-1]])
    ev = [e for e in live_events(rs) if e["date"] >= LIVE_START]
    stmts = [("INSERT OR REPLACE INTO trend_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
              [e["date"], e["ticker"], m, e["from_state"], e["to_state"], e["close"], e["sma20"], e["sma120"],
               e["prev_sessions"], e["why"], "live", now()]) for e in ev]
    batch(stmts, dry)
    print(f"live events: {len(ev)} over {dates[-1]}..{dates[0]}")
    return dates[0]


def get_scope(m):
    pos = [r["ticker"] for r in rows("SELECT ticker FROM cmp_positions WHERE market=?", [m])]
    cl = rows("SELECT payload FROM cmp_checklist WHERE market=? ORDER BY decision_id DESC LIMIT 1", [m])
    checklist = json.loads(cl[0]["payload"]).get("checklist", []) if cl else []
    names = {r["ticker"]: r.get("name") for r in checklist if r.get("ticker")}
    sc = scope(pos, checklist)
    added = {}
    for w in WL.rows(rows, m):
        added[w["ticker"]] = w["added_at"][:10]
        names.setdefault(w["ticker"], w.get("name"))
        sc.setdefault(w["ticker"], WL.TAG)    # a CMP-scope name keeps its CMP tag
    return sc, names, added


def download(tickers, period="6y"):
    import yfinance as yf
    df = yf.download(tickers, period=period, auto_adjust=True, progress=False, group_by="column", threads=True)
    close = df["Close"] if isinstance(df.columns, pd.MultiIndex) else df[["Close"]].rename(columns={"Close": tickers[0]})
    close.index = pd.to_datetime(close.index).tz_localize(None)
    return close


def mcaps(m):
    return {r["ticker"]: r["market_cap"] for r in rows(
        "SELECT ticker, market_cap FROM daily_snapshots WHERE market=? AND date="
        "(SELECT MAX(date) FROM daily_snapshots WHERE market=?)", [m, m])}


def step_stats(m, sc, close, dry, names=None, added=None):
    bench = close[BENCH[m]].dropna() if BENCH[m] in close else None
    if bench is None or bench.empty:
        print(f"stats: benchmark {BENCH[m]} missing, skipped")
        return
    res = {}
    for t in sc:
        if t not in close:
            continue
        try:   # the benchmark itself is scored on its absolute return (excess vs itself is always 0)
            r = compute(close[t].dropna(), None if t == BENCH[m] else bench)
        except Exception as e:  # noqa: BLE001
            print(f"  {t}: {e}")
            r = None
        if r:
            res[t] = r
    # two Benjamini-Hochberg families: the CMP default scope, and TY's watchlist names
    fam = {}
    for t in res:
        fam.setdefault(sc[t] == WL.TAG, []).extend((t, k) for k in ORDER)
    n_rej = 0
    for cells in fam.values():
        rej = bh([res[t]["hits"][k]["p"] for t, k in cells], Q)
        n_rej += sum(rej)
        for (t, k), x in zip(cells, rej):
            res[t]["hits"][k]["bh_reject"] = x
            res[t]["bh_cells"] = len(cells)
    stmts = [("DELETE FROM signaldb_stats WHERE market=?", [m])]
    ev_stmts = []
    for t, r in res.items():
        r.update({"bench": None if t == BENCH[m] else BENCH[m], "bh_q": Q, "name": (names or {}).get(t)})
        ev = r.pop("events")
        stmts.append(("INSERT OR REPLACE INTO signaldb_stats VALUES (?,?,?,?,?,?)",
                      [m, t, r["asof"], sc[t], json.dumps(r, ensure_ascii=False), now()]))
        cut = max(LIVE_START, (added or {}).get(t, ""))   # a watchlist name: rebuilt up to the day it was added
        for e in ev:
            if e["date"] < cut:
                ev_stmts.append(("INSERT OR IGNORE INTO trend_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                                 [e["date"], t, m, e["from_state"], e["to_state"], e["close"], e["sma20"],
                                  e["sma120"], e["prev_sessions"], e["why"], "rebuilt", now()]))
    batch(stmts + ev_stmts, dry)
    print(f"stats: {len(res)}/{len(sc)} names, {sum(len(c) for c in fam.values())} BH cells "
          f"in {len(fam)} family(ies), {n_rej} survive q={Q}; "
          f"rebuilt events {len(ev_stmts)}")


def step_flows_kr(sc, ref, dry):
    from naver_kr_flows import fetch
    caps = mcaps("KR")
    stmts = []
    for t in sc:
        code = t.split(".")[0]
        data = fetch(code, 60, None, retries=2)
        time.sleep(0.7)
        s = kr_flow_summary(data or [], ref, caps.get(t))
        if s:
            stmts.append(("INSERT OR REPLACE INTO signaldb_flows VALUES (?,?,?,?,?)",
                          ["KR", t, s["through"], json.dumps(s, ensure_ascii=False), now()]))
    batch(stmts, dry)
    print(f"flows KR: {len(stmts)}/{len(sc)}")


def step_flows_tw(sc, ref, close, dry):
    from twse_t86_flows import FOREIGN, TRUST, fetch, first
    have = {r["date"] for r in rows("SELECT DISTINCT date FROM tw_t86 WHERE date >= ?",
                                    [(date.fromisoformat(ref) - timedelta(days=45)).isoformat()])}
    want = [d.strftime("%Y-%m-%d") for d in pd.bdate_range(end=date.fromisoformat(ref) - timedelta(days=1),
                                                            periods=30)]
    # store the whole TW universe, so a name entering the scope already has its 20 days
    uni = {r["ticker"] for r in rows("SELECT DISTINCT ticker FROM trend_states WHERE market='TW'")}
    codes = {t.split(".")[0] for t in set(sc) | uni}
    nz = lambda v: None if v == "" else v  # noqa: E731
    fetched = 0
    for d in sorted(set(want) - have, reverse=True)[:25]:
        j = fetch(d.replace("-", ""), retries=2)
        time.sleep(2.5)
        fetched += 1
        stmts = [("INSERT OR IGNORE INTO tw_t86 VALUES (?,?,?,?)", [d, "_NONE", None, None])]
        if j and j.get("stat") == "OK" and j.get("data"):
            fl = j["fields"]
            stmts = [("INSERT OR REPLACE INTO tw_t86 VALUES (?,?,?,?)",
                      [d, row[0].strip(), nz(first(fl, row, FOREIGN)), nz(first(fl, row, TRUST))])
                     for row in j["data"] if row[0].strip() in codes]
            stmts = stmts or [("INSERT OR IGNORE INTO tw_t86 VALUES (?,?,?,?)", [d, "_NONE", None, None])]
        batch(stmts, dry)
    caps = mcaps("TW")
    out = []
    for t in sc:
        code = t.split(".")[0]
        t86 = rows("SELECT date, foreign_net, trust_net FROM tw_t86 WHERE code=? AND date<? ORDER BY date DESC LIMIT 20",
                   [code, ref])
        cl = close[t].dropna() if t in close else pd.Series(dtype=float)
        closes = {d.strftime("%Y-%m-%d"): float(v) for d, v in cl.tail(40).items()}
        s = tw_flow_summary(t86, closes, ref, caps.get(t))
        if s:
            out.append(("INSERT OR REPLACE INTO signaldb_flows VALUES (?,?,?,?,?)",
                        ["TW", t, s["through"], json.dumps(s, ensure_ascii=False), now()]))
    batch(out, dry)
    print(f"flows TW: fetched {fetched} T86 day(s); {len(out)}/{len(sc)} names")


def step_news(m, sc, dry):
    import yfinance as yf
    stmts = []
    import requests
    via_rss = 0
    for t in sc:
        err = None
        try:
            items = parse_news(yf.Ticker(t).news, 3)
        except Exception as e:  # noqa: BLE001 — Yahoo's "Will be right back" page; try the RSS feed
            items = []
            err = e
        if not items:
            try:
                r = requests.get(RSS_URL.format(t=t), timeout=15, headers={"User-Agent": "Mozilla/5.0"})
                items = parse_rss(r.text, 3) if r.ok else []
                via_rss += bool(items)
            except Exception as e:  # noqa: BLE001
                err = e
        if not items:
            print(f"  news {t}: {err or 'no headlines'}")
            continue
        stmts.append(("INSERT OR REPLACE INTO signaldb_news VALUES (?,?,?,?)",
                      [m, t, json.dumps(items, ensure_ascii=False), now()]))
    batch(stmts, dry)
    print(f"news: {len(stmts)}/{len(sc)} ({via_rss} via RSS)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", required=True, choices=["US", "KR", "TW"])
    ap.add_argument("--skip-flows", action="store_true")
    ap.add_argument("--skip-news", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    m = a.market
    t0 = time.time()
    if not a.dry_run:
        from lib.turso_db import execute_batch
        execute_batch([(s, None) for s in DDL + FSS.DDL + WL.DDL])
    ref = step_live_events(m, a.dry_run) or date.today().isoformat()
    try:
        FSS.live_step(m, rows, batch, a.dry_run)
    except Exception as e:  # noqa: BLE001 — phase 2 must never stop the phase 1 steps
        print(f"fund/style failed: {e}")
    sc, names, added = get_scope(m)
    print(f"{m}: scope {len(sc)} names ({sum(v == WL.TAG for v in sc.values())} watchlist only), ref session {ref}")
    if not sc:
        return
    close = download(sorted(set(sc) | {BENCH[m]}))
    try:
        step_stats(m, sc, close, a.dry_run, names, added)
    except Exception as e:  # noqa: BLE001 — a stats failure must not skip flows and news
        print(f"stats failed: {type(e).__name__}: {e}")
        failed = True
    else:
        failed = False
    if not a.skip_flows:
        try:
            if m == "KR":
                step_flows_kr(sc, ref, a.dry_run)
            elif m == "TW":
                step_flows_tw(sc, ref, close, a.dry_run)
        except Exception as e:  # noqa: BLE001
            print(f"flows failed: {e}")
    if not a.skip_news:
        step_news(m, sc, a.dry_run)
    print(f"done in {time.time() - t0:.0f}s")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()

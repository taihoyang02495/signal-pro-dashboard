"""관심종목 (TY's own tickers): lib/watchlist.py, its read side, and how the daily steps treat it."""
import importlib
import json
import os
import sqlite3
import sys
import types

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from lib import watchlist as W  # noqa: E402
from lib import signaldb_api as sa  # noqa: E402
from lib.signaldb_stats import compute, excess_fwd  # noqa: E402


def closes(n=900, seed=1, drift=0.0004):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2023-01-02", periods=n)
    return pd.Series(100 * np.exp(np.cumsum(rng.normal(drift, 0.015, n))), index=idx)


def test_normalize_and_market():
    assert W.normalize(" soxx ") == "SOXX"
    assert W.normalize("091160.ks") == "091160.KS"
    assert W.normalize("BRK-B") == "BRK-B" and W.normalize("^GSPC") is None    # must start alnum
    assert W.normalize("") is None and W.normalize("A B") is None and W.normalize("<x>") is None
    assert W.normalize("X" * 16) is None
    assert [W.market_of(t) for t in ("QQQ", "091160.KS", "035720.KQ", "0050.TW", "6488.TWO")] == ["US", "KR", "KR", "TW", "TW"]


def test_benchmark_scores_absolute_return():
    c = closes()
    assert (excess_fwd(c, c).dropna().abs() < 1e-12).all()          # vs itself: always 0
    fwd = excess_fwd(c, None)
    assert abs(fwd.iloc[0] - (c.iloc[20] / c.iloc[0] - 1)) < 1e-12
    r = compute(c, None)
    assert r["absolute"] is True
    assert any(h["n"] for h in r["hits"].values())
    assert compute(c, closes(seed=2))["absolute"] is False


def test_score_cuts_rebuilt_events_at_added_day():
    c, b = closes(), closes(seed=3)
    added = c.index[-60].strftime("%Y-%m-%d") + " 03:00:00"
    p, ev = W.score(c, b, "SOXX", "US", added, "iShares Semi")
    assert p["bench"] == "SPY" and p["name"] == "iShares Semi" and "events" not in p
    assert ev and all(e["date"] < added[:10] for e in ev)
    p2, _ = W.score(c, b, "SPY", "US", added)
    assert p2["absolute"] is True and p2["bench"] is None
    assert W.score(c.tail(50), b, "NEW", "US", added) == (None, [])


def _fake_turso():
    fake = types.ModuleType("lib.turso_db")
    fake.build_trend_multi = lambda rows: [("INSERT OR REPLACE INTO trend_states", [r["ticker"] for r in rows])]
    return fake


def test_statements_never_overwrite_a_cmp_row():
    sys.modules["lib.turso_db"] = _fake_turso()
    try:
        st = W.statements("QQQ", "US", {"asof": "2026-12-11", "hits": {}}, [
            {"date": "2026-11-04", "from_state": "short_break", "to_state": "weak", "close": 1, "sma20": 1,
             "sma120": 1, "prev_sessions": 2, "why": "x"}], {"state": "weak"})
    finally:
        sys.modules.pop("lib.turso_db", None)
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE signaldb_stats (market TEXT, ticker TEXT, asof TEXT, tag TEXT, payload TEXT, "
              "updated_at TEXT, PRIMARY KEY (market, ticker))")
    c.execute("INSERT INTO signaldb_stats VALUES ('US','QQQ','2026-12-10','CMP 보유','{\"keep\":1}','')")
    c.execute(st[0][0], st[0][1])
    assert c.execute("SELECT tag, payload FROM signaldb_stats").fetchone() == ("CMP 보유", '{"keep":1}')
    c.execute("DELETE FROM signaldb_stats")
    c.execute(st[0][0], st[0][1])
    c.execute(st[0][0], st[0][1])                                    # second add updates in place
    assert c.execute("SELECT tag, asof FROM signaldb_stats").fetchone() == (W.TAG, "2026-12-11")
    assert "trend_events" in st[1][0] and st[1][1][-2] == "rebuilt"
    assert st[2] == ("INSERT OR REPLACE INTO trend_states", ["QQQ"])


def db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE daily_snapshots (date TEXT, ticker TEXT, market TEXT, company_name TEXT, market_cap REAL);
    CREATE TABLE trend_states (date TEXT, ticker TEXT, market TEXT, state TEXT, close REAL, state_since TEXT,
                               state_sessions INTEGER, dist120 REAL, gap20_120 REAL);
    CREATE TABLE trend_events (date TEXT, ticker TEXT, market TEXT, from_state TEXT, to_state TEXT, close REAL,
      sma20 REAL, sma120 REAL, prev_sessions INTEGER, why TEXT, source TEXT, logged_at TEXT);
    CREATE TABLE signaldb_stats (market TEXT, ticker TEXT, asof TEXT, tag TEXT, payload TEXT, updated_at TEXT);
    CREATE TABLE signaldb_flows (market TEXT, ticker TEXT, through TEXT, payload TEXT, updated_at TEXT);
    CREATE TABLE signaldb_news (market TEXT, ticker TEXT, payload TEXT, updated_at TEXT);
    """)
    import signaldb_fs_store as FSS
    for s in W.DDL + FSS.DDL:
        c.execute(s)
    for d in ("2026-12-10", "2026-12-11"):
        c.execute("INSERT INTO daily_snapshots VALUES (?,?,?,?,?)", (d, "AAA", "US", "AAA Inc", 1e9))
        for t, st in (("AAA", "uptrend"), ("SOXX", "weak"), ("SPY", "weak")):
            c.execute("INSERT INTO trend_states VALUES (?,?,?,?,?,?,?,?,?)", (d, t, "US", st, 1.0, "2026-10-23", 35, -0.21, -0.19))
    hits = {"weak": {"n": 27, "h": 18, "rate": 0.67, "base": 0.48, "bh_reject": False}}
    c.execute("INSERT INTO signaldb_stats VALUES ('US','AAA','2026-12-11','CMP 보유','{}','')")
    c.execute("INSERT INTO signaldb_stats VALUES ('US','SOXX','2026-12-11',?,?,'')",
              (W.TAG, json.dumps({"name": "iShares Semi", "hits": hits, "durations": {"current": {"pct": 88}}})))
    c.execute("INSERT INTO signaldb_stats VALUES ('US','SPY','2026-12-11',?,?,'')", (W.TAG, json.dumps({"absolute": True, "hits": hits})))
    for t, a in (("SOXX", "2026-12-15 06:00:00"), ("SPY", "2026-12-15 06:01:00"), ("QQQ", "2026-12-15 06:02:00")):
        c.execute("INSERT INTO watchlist VALUES (?,?,?,?)", (t, "US", a, None))
    c.execute("INSERT INTO trend_events VALUES ('2026-12-11','SOXX','US','short_break','weak',1,1,1,7,'why','live','')")
    c.execute("INSERT INTO trend_events VALUES ('2026-10-23','SOXX','US','uptrend','short_break',1,1,1,7,'why','rebuilt','')")
    return lambda sql, args=None: [dict(r) for r in c.execute(sql, args or [])]


def test_watchlist_view():
    v = sa.watchlist_view(db())
    assert v["max"] == W.MAX and [i["ticker"] for i in v["items"]] == ["SOXX", "SPY", "QQQ"]
    soxx, spy, qqq = v["items"]
    assert soxx["status"] == "ok" and soxx["trend"]["state"] == "weak" and soxx["cur_pct"] == 88
    assert soxx["hit"]["verdict"] == "기준률과 구분 불가" and soxx["name"] == "iShares Semi"
    assert soxx["last_event"]["date"] == "2026-12-11" and soxx["last_event"]["source"] == "live"
    assert spy["absolute"] is True
    assert qqq["status"] == "pending" and qqq["trend"] is None and qqq["hit"] is None


def test_watchlist_view_without_table():
    def q(sql, args=None):
        raise RuntimeError("no such table: watchlist")
    assert sa.watchlist_view(q)["items"] == []


def test_timeline_breadth_excludes_watchlist_but_feed_keeps_it():
    q = db()
    d = sa.timeline(q, "US", 1, "default")
    assert d["breadth"]["uptrend"]["n"] == 1 and d["breadth"]["weak"]["n"] == 0    # AAA only
    assert all(m["ticker"] == "AAA" for k in d["breadth"] for m in d["breadth"][k]["members"])
    assert [(r["ticker"], r["tag"]) for r in d["rows"] if r["kind"] == "tech"] == [("SOXX", W.TAG)]
    assert d["no_state"] == []


def test_trend_extra_adds_watchlist():
    te = importlib.import_module("trend_extra")
    dec = {"markets": {"US": {"targets": ["AAA"], "checklist": []}}}
    assert te.wanted_tickers("US", dec, {"US": ["QQQ"]}, 40, ["QQQ", "SOXX"]) == ["AAA", "QQQ", "SOXX"]
    assert te.wanted_tickers("US", dec, None, 40) == ["AAA"]


def test_daily_scope_and_bh_families():
    calls = []
    fake = _fake_turso()
    fake.execute_batch = lambda st: calls.append(st)
    sys.modules["lib.turso_db"] = fake
    try:
        d = importlib.import_module("signaldb_daily")
        q = db()
        d.rows = lambda sql, args=None: [] if "cmp_" in sql else q(sql, args)
        sc, names, added = d.get_scope("US")
        assert sc == {"SOXX": W.TAG, "SPY": W.TAG, "QQQ": W.TAG} and added["SOXX"] == "2026-12-15"
        close = pd.DataFrame({"SPY": closes(seed=5), "SOXX": closes(seed=6), "AAA": closes(seed=7)})
        sc = {"AAA": "CMP 보유", "SOXX": W.TAG, "SPY": W.TAG}
        d.step_stats("US", sc, close, False, {}, {"SOXX": "2026-12-15"})
    finally:
        sys.modules.pop("lib.turso_db", None)
    stmts = [s for batch in calls for s in batch]
    pays = {a[1]: (a[3], json.loads(a[4])) for s, a in stmts if s.startswith("INSERT OR REPLACE INTO signaldb_stats")}
    assert pays["AAA"][1]["bh_cells"] == 4 and pays["SOXX"][1]["bh_cells"] == 8      # two families
    assert pays["SPY"][1]["absolute"] is True and pays["SPY"][1]["bench"] is None
    assert pays["SOXX"][1]["bench"] == "SPY" and pays["SOXX"][0] == W.TAG
    ev = [a for s, a in stmts if "trend_events" in s]
    assert max(a[0] for a in ev if a[1] == "SOXX") < "2026-12-15"
    assert max(a[0] for a in ev if a[1] == "AAA") < "2026-12-09"                   # LIVE_START


def test_flow_amounts_for_names_without_cap():
    from lib.signaldb_inputs import kr_flow_summary
    rows = [{"bizdate": "20261210", "closePrice": "10,000", "foreignerPureBuyQuant": "+1,000", "organPureBuyQuant": "-500"},
            {"bizdate": "20261211", "closePrice": "10,000", "foreignerPureBuyQuant": "2,000", "organPureBuyQuant": "0"}]
    s = kr_flow_summary(rows, "2026-12-14", None)
    assert s["foreign20"] is None and s["foreign20_amt"] == 30_000_000 and s["inst20_amt"] == -5_000_000
    assert s["currency"] == "KRW"


def test_stored_stats_and_db_names():
    q = db()
    assert W.stored_stats(q, "AAA")["tag"] == "CMP 보유" and W.stored_stats(q, "NOPE") is None
    names = W.db_names(q)
    assert names["AAA"] == {"name": "AAA Inc", "market": "US", "cap": 1e9}
    assert W.stored_stats(lambda s, a=None: (_ for _ in ()).throw(RuntimeError("no such table: x")), "A") is None


def test_match_names_ranking():
    names = {"2330.TW": {"name": "TAIWAN SEMICONDUCTOR MANUFACTURING", "market": "TW"},
             "TSM": {"name": "Taiwan Semiconductor Manufacturing", "market": "US"},
             "ON": {"name": "ON Semiconductor", "market": "US"},
             "005930.KS": {"name": "Samsung Electronics", "market": "KR"}}
    assert {r["ticker"] for r in W.match_names(names, "taiwan semi")} == {"TSM", "2330.TW"}
    assert W.match_names(names, "2330")[0]["ticker"] == "2330.TW"                # bare code
    assert [r["ticker"] for r in W.match_names(names, "semicon")][0] == "ON"     # word prefix, shortest name first
    assert W.match_names(names, "on semi")[0]["ticker"] == "ON"
    assert W.match_names(names, "samsung")[0]["market"] == "KR"
    assert W.match_names(names, "s") == []
    many = {f"{i:06d}.KS": {"name": f"Samsung Unit {i}", "market": "KR", "cap": i} for i in range(20)}
    many["005930.KS"] = {"name": "Samsung Electronics", "market": "KR", "cap": 900}
    assert W.match_names(many, "samsung")[0]["ticker"] == "005930.KS"                # cap breaks ties


def test_yahoo_quotes_filter():
    qs = [{"symbol": "2330.TW", "exchange": "TAI", "quoteType": "EQUITY", "longname": "Taiwan Semiconductor Manufacturing Company Limited"},
          {"symbol": "TSM", "exchange": "NYQ", "quoteType": "EQUITY", "shortname": "Taiwan Semiconductor"},
          {"symbol": "TSFA.F", "exchange": "FRA", "quoteType": "EQUITY", "shortname": "x"},
          {"symbol": "SOXX", "exchange": "NGM", "quoteType": "ETF", "longname": "iShares Semiconductor ETF"},
          {"symbol": "091160.KS", "exchange": "KSC", "quoteType": "ETF", "shortname": "KODEX  Semicon"},
          {"symbol": "ESZ26.CME", "exchange": "CME", "quoteType": "FUTURE"}]
    out = W.yahoo_quotes(qs)
    assert [(r["ticker"], r["market"]) for r in out] == [("2330.TW", "TW"), ("TSM", "US"), ("SOXX", "US"), ("091160.KS", "KR")]
    assert out[2]["kind"] == "ETF" and out[3]["name"] == "KODEX Semicon"


def test_search_without_yahoo_marks_stored():
    r = W.search(db(), "aaa", yahoo=False)
    assert r == [{"ticker": "AAA", "name": "AAA Inc", "market": "US", "source": "db", "stored": True}]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)

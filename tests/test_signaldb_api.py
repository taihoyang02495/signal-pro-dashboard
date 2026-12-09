"""Signals DB read side (lib/signaldb_api.py) against an in-memory SQLite with the same tables."""
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from lib import signaldb_api as sa  # noqa: E402
import signaldb_fs_store as FSS  # noqa: E402

DDL = """
CREATE TABLE daily_snapshots (date TEXT, ticker TEXT, market TEXT, company_name TEXT);
CREATE TABLE trend_states (date TEXT, ticker TEXT, market TEXT, state TEXT, close REAL, state_since TEXT,
                           state_sessions INTEGER, dist120 REAL, gap20_120 REAL);
CREATE TABLE trend_events (date TEXT, ticker TEXT, market TEXT, from_state TEXT, to_state TEXT, close REAL,
  sma20 REAL, sma120 REAL, prev_sessions INTEGER, why TEXT, source TEXT, logged_at TEXT);
CREATE TABLE signaldb_stats (market TEXT, ticker TEXT, asof TEXT, tag TEXT, payload TEXT, updated_at TEXT);
CREATE TABLE signaldb_flows (market TEXT, ticker TEXT, through TEXT, payload TEXT, updated_at TEXT);
CREATE TABLE signaldb_news (market TEXT, ticker TEXT, payload TEXT, updated_at TEXT);
"""


def db(fund=False):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(DDL)
    for s in FSS.DDL:
        c.execute(s)
    dates = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]
    for d in dates:
        for t in ("AAA", "BBB", "CCC"):
            c.execute("INSERT INTO daily_snapshots VALUES (?,?,?,?)", (d, t, "US", t + " Inc"))
    for t, s in (("AAA", "short_break"), ("BBB", "uptrend"), ("CCC", "weak")):
        c.execute("INSERT INTO trend_states VALUES (?,?,?,?,?,?,?,?,?)",
                  ("2026-12-08", t, "US", s, 1.0, "2026-12-01", 5, 0.01, -0.02))
    pay = {"name": "Alpha", "durations": {"by_state": {"uptrend": {"km_median": 40, "lengths": [10, 30, 50, 70]}}},
           "hits": {"uptrend": {"n": 10, "h": 9, "rate": 0.9, "base": 0.5, "bh_reject": True},
                    "weak": {"n": 8, "h": 4, "rate": 0.5, "base": 0.5, "bh_reject": False},
                    "rebound": {"n": 0, "h": 0}}}
    c.execute("INSERT INTO signaldb_stats VALUES (?,?,?,?,?,?)", ("US", "AAA", "2026-12-08", "CMP 보유", json.dumps(pay), ""))
    c.execute("INSERT INTO signaldb_stats VALUES (?,?,?,?,?,?)", ("US", "BBB", "2026-12-08", "체크리스트 #3", "{}", ""))
    ev = [("2026-12-08", "AAA", "uptrend", "short_break", 41, "live"),
          ("2026-12-08", "BBB", "rebound", "uptrend", 5, "live"),
          ("2026-12-08", "CCC", "short_break", "weak", 3, "live"),
          ("2026-12-02", "BBB", "weak", "rebound", 9, "rebuilt"),
          ("2026-11-02", "AAA", "weak", "rebound", 9, "rebuilt")]
    for d, t, f, to, n, src in ev:
        c.execute("INSERT INTO trend_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (d, t, "US", f, to, 1, 1, 1, n, "why", src, ""))
    c.execute("INSERT INTO signaldb_news VALUES (?,?,?,?)", ("US", "AAA", json.dumps([{"title": "n1"}, {"title": "n2"}]), ""))

    if fund:
        cl0 = [{"ticker": "AAA", "rank": 25, "score_raw": 0.1, "revision": 0.0, "value": 1.0},
               {"ticker": "CCC", "rank": 50, "score_raw": 0.0, "revision": 0.0}]
        cl1 = [{"ticker": "AAA", "rank": 8, "score_raw": 0.3, "revision": 1.2, "value": 1.1, "growth": 0.5},
               {"ticker": "CCC", "rank": 15, "score_raw": 0.0, "revision": 0.0}]
        reg0 = {"pmi": "Expansion", "rate": "Rising", "weights": {"value": .333, "momentum": .333}}
        reg1 = {"pmi": "Slowdown", "rate": "Rising", "weights": {"value": .2, "momentum": .2, "lowvol": .2,
                                                                 "growth": .2, "quality": .2}}
        c.execute("CREATE TABLE cmp_checklist (market TEXT, decision_id TEXT, kind TEXT, asof TEXT, tech_asof TEXT, "
                  "effective_session TEXT, payload TEXT)")
        for did, asof, cl, rg in (("d1", "2026-11-27", cl0, reg0), ("d2", "2026-12-04", cl1, reg1)):
            c.execute("INSERT INTO cmp_checklist VALUES (?,?,?,?,?,?,?)",
                      ("US", did, "decision", asof, None, None,
                       json.dumps({"checklist": cl, "regime": rg, "rule_version": "cmp-v2.1"})))
        thr = {"US": {"revision": {"k": 1.0, "informative": False, "verdict": "큰 변화 (예측 신호 아님)"}}}

        def rows_fn(sql, args=None):
            return [dict(r) for r in c.execute(sql, args or [])]

        def batch_fn(stmts, dry):
            for sql, a in stmts:
                c.execute(sql, a or [])
        FSS.live_step("US", rows_fn, batch_fn, thr=thr)
        FSS.live_step("US", rows_fn, batch_fn, thr=thr)          # a re-run must not duplicate rows

    def q(sql, args=None):
        return [dict(r) for r in c.execute(sql, args or [])]
    return q


def test_fund_rows_live_step_and_timeline():
    q = db(fund=True)
    ev = q("SELECT date, ticker, type, source FROM fund_events ORDER BY ticker, type")
    assert ev == [{"date": "2026-12-05", "ticker": "AAA", "type": "band", "source": "live"},
                  {"date": "2026-12-05", "ticker": "AAA", "type": "revision", "source": "live"},
                  {"date": "2026-12-05", "ticker": "CCC", "type": "band", "source": "live"},
                  {"date": "2026-12-05", "ticker": "_MKT", "type": "regime", "source": "live"}], ev
    assert len(q("SELECT * FROM fund_scores")) == 4
    r = sa.timeline(q, "US", 1)
    fr = [x for x in r["rows"] if x["kind"] != "tech"]
    assert {(x["ticker"], x["type"]) for x in fr} == {("AAA", "band"), ("AAA", "revision"), ("_MKT", "regime")}, fr
    assert all(x["verdict"] for x in fr)
    d = sa.detail(q, "AAA")["fund_style"]
    assert [h["rank"] for h in d["history"]] == [25, 8] and d["asof"] == "2026-12-05"
    c = {x["factor"]: x for x in d["contrib"]}
    assert abs(c["revision"]["contrib"] - 0.4) < 1e-9 and d["regime"]["pmi"] == "Slowdown"
    assert d["thresholds"]["revision"]["k"] == 1.0


def test_timeline_default_scope_held_first_and_window():
    r = sa.timeline(db(), "US", 5)
    rows = r["rows"]
    assert [x["ticker"] for x in rows] == ["AAA", "BBB", "BBB"]      # CCC out of scope, 11-02 outside 5 sessions
    assert rows[0]["held"] and rows[0]["prev_median"] == 40 and rows[0]["prev_pct"] == 50
    assert rows[0]["news"] == [{"title": "n1"}] and rows[0]["name"] == "Alpha"
    assert r["asof"]["US"] == "2026-12-08" and r["breadth"]["uptrend"]["n"] == 1


def test_breadth_members_lists_scope_names_per_state():
    b = sa.timeline(db(), "US", 5)["breadth"]
    assert [x["ticker"] for x in b["uptrend"]["members"]] == ["BBB"]
    m = b["short_break"]["members"][0]
    assert m["ticker"] == "AAA" and m["held"] and m["name"] == "Alpha" and m["sessions"] == 5 and m["since"] == "2026-12-01"
    assert b["weak"]["members"] == []                                # CCC is outside the default scope
    assert sum(v["n"] for v in b.values()) == sum(len(v["members"]) for v in b.values())


def test_timeline_all_scope_and_days():
    r = sa.timeline(db(), "ALL", 1, "all")
    assert {x["ticker"] for x in r["rows"]} == {"AAA", "BBB", "CCC"}
    assert [x for x in r["rows"] if x["ticker"] == "CCC"][0]["tag"] == "범위 밖"
    assert sa.timeline(db(), "US", 7)["days"] == 5                    # only 1/5/20 allowed


def test_detail_verdicts_from_bh():
    d = sa.detail(db(), "AAA")
    h = d["stats"]["hits"]
    assert h["uptrend"]["verdict"] == "기준률보다 높음"
    assert h["weak"]["verdict"] == "기준률과 구분 불가" and h["rebound"]["verdict"] == "표본 없음"
    assert d["trend"]["label"] == "단기 이탈" and len(d["events"]) == 2
    assert sa.detail(db(), "CCC")["stats"] is None
    assert sa.detail(db(), "ZZZ") is None


def test_first_weekly_diff_uses_rebuilt_weekly_baseline():
    """monthly cmp-v2 -> weekly cmp-v2.1: compare against the latest rebuilt weekly rows, not the
    monthly checklist (different lowvol/momentum inputs), and say so in the row."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    for sql in FSS.DDL:
        c.execute(sql)
    c.execute("CREATE TABLE cmp_checklist (market TEXT, decision_id TEXT, kind TEXT, asof TEXT, "
              "effective_session TEXT, decided_at TEXT, payload TEXT)")
    mon = [{"ticker": "AAA", "rank": 5, "score_raw": 1.0, "lowvol": 0.0}]
    wk = [{"ticker": "AAA", "rank": 5, "score_raw": 1.0, "lowvol": -1.0}]
    for did, asof, cl, rv in (("m", "2026-11-30", mon, "cmp-v2"), ("w", "2026-12-11", wk, "cmp-v2.1")):
        c.execute("INSERT INTO cmp_checklist VALUES (?,?,?,?,?,?,?)",
                  ("US", did, "decision", asof, None, None, json.dumps({"checklist": cl, "rule_version": rv})))

    def rows_fn(sql, args=None):
        return [dict(r) for r in c.execute(sql, args or [])]

    def batch_fn(stmts, dry):
        for sql, a in stmts:
            c.execute(sql, a or [])
    thr = {"US": {"lowvol": {"k": 0.5, "informative": False, "verdict": "큰 변화 (예측 신호 아님)"}}}
    batch_fn(FSS.score_stmts("US", "2026-11-28", [{"ticker": "AAA", "rank": 5, "score_raw": 1.0,
                                                   "lowvol": -0.9}], "rebuilt"), False)
    FSS.live_step("US", rows_fn, batch_fn, thr=thr)
    ev = rows_fn("SELECT date, type, why FROM fund_events WHERE source='live'")
    assert ev == [], ev                   # -0.9 -> -1.0 is no change; monthly 0.0 -> -1.0 would have been
    assert FSS.weekly_baseline("US", "2026-12-12", rows_fn)["date"] == "2026-11-28"
    assert FSS.weekly_baseline("US", "2026-11-28", rows_fn) is None
    c.execute("DELETE FROM fund_scores WHERE source='rebuilt'")
    c.execute("DELETE FROM fund_events")
    FSS.live_step("US", rows_fn, batch_fn, thr=thr)          # no rebuilt rows: falls back to monthly
    ev = rows_fn("SELECT type, why FROM fund_events WHERE source='live'")
    assert [e["type"] for e in ev] == ["lowvol"], ev


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)

"""Signals DB read side (lib/signaldb_api.py) against an in-memory SQLite with the same tables."""
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import signaldb_api as sa  # noqa: E402

DDL = """
CREATE TABLE daily_snapshots (date TEXT, ticker TEXT, market TEXT, company_name TEXT);
CREATE TABLE trend_states (date TEXT, ticker TEXT, market TEXT, state TEXT, close REAL);
CREATE TABLE trend_events (date TEXT, ticker TEXT, market TEXT, from_state TEXT, to_state TEXT, close REAL,
  sma20 REAL, sma120 REAL, prev_sessions INTEGER, why TEXT, source TEXT, logged_at TEXT);
CREATE TABLE signaldb_stats (market TEXT, ticker TEXT, asof TEXT, tag TEXT, payload TEXT, updated_at TEXT);
CREATE TABLE signaldb_flows (market TEXT, ticker TEXT, through TEXT, payload TEXT, updated_at TEXT);
CREATE TABLE signaldb_news (market TEXT, ticker TEXT, payload TEXT, updated_at TEXT);
"""


def db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(DDL)
    dates = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]
    for d in dates:
        for t in ("AAA", "BBB", "CCC"):
            c.execute("INSERT INTO daily_snapshots VALUES (?,?,?,?)", (d, t, "US", t + " Inc"))
    for t, s in (("AAA", "short_break"), ("BBB", "uptrend"), ("CCC", "weak")):
        c.execute("INSERT INTO trend_states VALUES (?,?,?,?,?)", ("2026-12-08", t, "US", s, 1.0))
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

    def q(sql, args=None):
        return [dict(r) for r in c.execute(sql, args or [])]
    return q


def test_timeline_default_scope_held_first_and_window():
    r = sa.timeline(db(), "US", 5)
    rows = r["rows"]
    assert [x["ticker"] for x in rows] == ["AAA", "BBB", "BBB"]      # CCC out of scope, 11-02 outside 5 sessions
    assert rows[0]["held"] and rows[0]["prev_median"] == 40 and rows[0]["prev_pct"] == 50
    assert rows[0]["news"] == [{"title": "n1"}] and rows[0]["name"] == "Alpha"
    assert r["asof"]["US"] == "2026-12-08" and r["breadth"]["uptrend"]["n"] == 1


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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)

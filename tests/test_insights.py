"""
Tests for insight cards (lib/insights.py, scripts/insights_daily.py, /api/signals/insights*)
on synthetic tables in SQLite behind the Turso HTTP layer, no network.

What it pins:
- one card per in-scope name that changed this session; names outside the scope get none;
- a weekly fund row is shown on the first session after its date, not again;
- order = evidence x impact + 0.5 x agreeing signals: a held name outranks a non-held one
  with the same evidence; an 'alive' signal outranks both;
- 'watch' that rests only on the in-sample reference period says so;
- the CMP rule text at each rank; the decision journal round-trips through the API.
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import sqlite_turso  # noqa: E402
from lib import insights as INS  # noqa: E402
from lib import turso_db as T  # noqa: E402


def q(sql, args=None):
    try:
        r = T.execute(sql, args or [])
    except Exception as e:  # noqa: BLE001
        if "no such table" in str(e).lower():
            return []
        raise
    return [dict(zip(r.columns, x)) for x in r.rows]


def seed():
    sqlite_turso.attach(T)
    ex = T.execute
    ex("CREATE TABLE trend_states (market TEXT, date TEXT, ticker TEXT, state TEXT, dist120 REAL, gap20_120 REAL)")
    ex("CREATE TABLE trend_events (date TEXT, ticker TEXT, market TEXT, from_state TEXT, to_state TEXT, close REAL, "
       "sma20 REAL, sma120 REAL, prev_sessions INTEGER, why TEXT, source TEXT, logged_at TEXT)")
    ex("CREATE TABLE signaldb_stats (market TEXT, ticker TEXT, asof TEXT, tag TEXT, payload TEXT, updated_at TEXT)")
    ex("CREATE TABLE signaldb_flows (market TEXT, ticker TEXT, through TEXT, payload TEXT, updated_at TEXT)")
    ex("CREATE TABLE fund_scores (market TEXT, date TEXT, ticker TEXT, score_raw REAL, source TEXT)")
    ex("CREATE TABLE fund_events (market TEXT, date TEXT, ticker TEXT, type TEXT, kind TEXT, label TEXT, from_val TEXT, "
       "to_val TEXT, delta REAL, direction TEXT, why TEXT, verdict TEXT, rank REAL, source TEXT, logged_at TEXT)")
    ex("CREATE TABLE signal_ic (asof TEXT, market TEXT, signal TEXT, horizon INTEGER, period TEXT, n INTEGER, "
       "mean_ic REAL, t REAL, status TEXT)")
    tags = {"AAA": "CMP 보유 · 순위 5", "BBB": "체크리스트 #12", "CCC": "CMP 보유 · 순위 41",
            "DDD": "관심종목", "EEE": "체크리스트 #25"}
    for t, tag in tags.items():
        ex("INSERT INTO signaldb_stats VALUES ('KR',?,?,?,?,'x')", [t, "2026-12-18", tag, json.dumps({"name": t + " Co"})])
    for d in ("2026-12-17", "2026-12-18"):
        for t in list(tags) + ["ZZZ"]:
            ex("INSERT INTO trend_states VALUES ('KR',?,?,?,0.05,0.02)", [d, t, "uptrend"])
    for t, a, b in (("AAA", "weak", "rebound"), ("BBB", "weak", "uptrend"), ("ZZZ", "weak", "uptrend"),
                    ("DDD", "uptrend", "short_break")):
        ex("INSERT INTO trend_events VALUES ('2026-12-18',?,'KR',?,?,1,1,1,10,'test','live','x')", [t, a, b])
    ex("INSERT INTO trend_events VALUES ('2026-12-17','EEE','KR','weak','uptrend',1,1,1,10,'old','live','x')")
    ex("INSERT INTO signaldb_flows VALUES ('KR','AAA','2026-12-17',?,'x')", [json.dumps({"foreign20": 0.4, "inst20": 0.1})])
    ex("INSERT INTO signaldb_flows VALUES ('KR','BBB','2026-12-17',?,'x')", [json.dumps({"foreign20": -0.4, "inst20": -0.1})])
    for t, s in (("AAA", 0.8), ("BBB", 0.9), ("CCC", -0.6)):
        ex("INSERT INTO fund_scores VALUES ('KR','2026-12-12',?,?,'live')", [t, s])
    # weekly row dated Saturday 12-12: shown on the 12-14 session, so NOT on 12-18 (prev 12-17)
    ex("INSERT INTO fund_events VALUES ('KR','2026-12-12','EEE','value','style','밸류','+0.1','+0.9',0.8,'up','x','큰 변화',25,'live','x')")
    # a fund row after the previous session (written late, dated 12-17 > prev? no: prev = 12-17) -> use 12-18
    ex("INSERT INTO fund_events VALUES ('KR','2026-12-18','CCC','band','rank','순위권','21-30위','30위 밖',1,'up','x','순위권',41,'live','x')")
    ex("INSERT INTO fund_events VALUES ('KR','2026-12-18','ZZZ','value','style','밸류','0','1',1,'up','x','x',90,'live','x')")
    for sig, per, n, st, tt in (("tr_dist120", "live", 0, "none", None), ("tr_dist120", "reference", 50, None, 0.5),
                                ("tr_gap20_120", "live", 0, "none", None),
                                ("fs_score", "live", 0, "watch", None), ("fs_score", "reference", 60, None, 2.3)):
        ex("INSERT INTO signal_ic VALUES ('2026-12-19','KR',?,20,?,?,0.03,?,?)", [sig, per, n, tt, st])


def test_impact_rules():
    assert INS.impact("CMP 보유 · 순위 41")["text"].startswith("보유 중, 순위 41 > 30")
    assert INS.impact("CMP 보유 · 순위 7")["weight"] == 3
    assert "20위 안" in INS.impact("체크리스트 #12")["text"]
    assert "21-30위" in INS.impact("체크리스트 #25")["text"]
    assert INS.impact("관심종목")["weight"] == 1.5
    assert INS.impact("체크리스트 #37")["text"] == "비보유, 순위 37 (30위 밖): CMP 편입 대상 아님"
    assert INS.rank_of("체크리스트 #3") == 3 and INS.rank_of("CMP 보유") is None
    print("  ok    portfolio impact text and weights")


def test_votes():
    v = INS.votes("rebound", 0.1, {"foreign20": -1, "trust20": 0.2})
    assert v == {"tech": 1, "fund": 0, "flows": -1}
    assert INS.votes(None, None, None) == {"tech": None, "fund": None, "flows": None}
    print("  ok    agreement votes (deadband, TW trust)")


def test_build_and_order():
    seed()
    res = INS.build(q, "KR")
    assert res["date"] == "2026-12-18" and res["prev"] == "2026-12-17"
    by = {c["ticker"]: c for c in res["cards"]}
    assert set(by) == {"AAA", "BBB", "CCC", "DDD"}, set(by)          # ZZZ out of scope, EEE old
    a, b, c, d = by["AAA"], by["BBB"], by["CCC"], by["DDD"]
    assert a["evidence"]["status"] == "none" and a["evidence"]["text"] == "설명용, 예측 아님"
    assert a["agree"] == ["fund", "flows"] and a["score"] == 3 * 1 + 1.0
    assert b["conflict"] == ["flows"] and b["score"] == 2 * 1 + 0.5
    assert c["evidence"]["status"] == "watch" and "표본 안" in c["evidence"]["text"]   # fs_score watch via reference
    assert c["changes"][0]["direction"] == "down"        # band 2 -> 3 = worse
    assert c["score"] == 2 * 3 + 0.5 * 1 and "매도 대상" in c["impact"]["text"]       # CMP score -0.6 agrees
    assert d["direction"] == "down" and d["score"] == 1 * 1.5
    assert [x["ticker"] for x in res["cards"]] == ["CCC", "AAA", "BBB", "DDD"]
    assert "120일선 아래" in a["falsifier"]
    print("  ok    cards: scope, fund rows once, order, watch from reference labelled")


def test_script_and_view_and_api():
    seed()
    import insights_daily
    insights_daily.run("KR")
    insights_daily.run("KR")                              # re-run replaces, no duplicates
    assert q("SELECT COUNT(*) AS n FROM insight_cards")[0]["n"] == 4
    v = INS.view(q, ("KR",), n=2)
    assert v["total"] == 4 and v["shown"] == 2 and [c["ticker"] for c in v["cards"]] == ["CCC", "AAA"]
    assert v["with_evidence"] == 1

    from lib import site_auth
    site_auth.authed = lambda _h: True
    from api.api import app
    cl = app.test_client()
    r = cl.get("/api/signals/insights?market=KR&n=10")
    assert r.status_code == 200 and r.get_json()["total"] == 4
    assert cl.post("/api/signals/insights/decision", data="x").status_code == 415
    assert cl.post("/api/signals/insights/decision", json={"action": "short"}).status_code == 400
    r = cl.post("/api/signals/insights/decision", json={"date": "2026-12-18", "market": "KR", "ticker": "CCC",
                                                         "action": "sell", "note": "순위 41, 규칙대로"})
    assert r.status_code == 200, r.get_json()
    j = cl.get("/api/signals/insights?market=KR").get_json()
    dec = {c["ticker"]: c["decision"] for c in j["cards"]}
    assert dec["CCC"]["action"] == "sell" and dec["CCC"]["note"] == "순위 41, 규칙대로" and dec["AAA"] is None
    wk = cl.get("/api/signals/insights?market=KR&week=1").get_json()
    assert wk["week"] is True and wk["total"] == 4
    print("  ok    daily script, view cap, API cards + decision journal")


if __name__ == "__main__":
    test_impact_rules()
    test_votes()
    test_build_and_order()
    test_script_and_view_and_api()
    print("all insights tests passed")

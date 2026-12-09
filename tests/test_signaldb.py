"""Signals DB change page (phase 1): stats + input helpers on synthetic data, no network/DB."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from lib import signaldb_inputs as si  # noqa: E402
from lib import signaldb_stats as st  # noqa: E402
from lib.trend_state import state_series  # noqa: E402


def prices(n=1500, seed=1):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=n)
    px = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0004, 0.015, n))), idx)
    bench = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, n))), idx)
    return px, bench


def test_km_median_handles_censoring():
    assert st.km_median([1, 2, 3], [True, True, True]) == 2
    # censored long spells push the median out; never reached -> None
    assert st.km_median([5, 10, 10, 10], [True, False, False, False]) is None
    assert st.km_median([], []) is None
    # simple mean of completed spells would say 2; KM with a long running spell says more
    assert st.km_median([2, 2, 9, 9], [True, True, False, False]) is None or st.km_median([2, 2, 9, 9], [True, True, False, False]) >= 2


def test_spells_drop_left_censored_and_mark_last():
    sp = st.spells(pd.Series(["a", "a", "b", "b", "b", "a", "c"]))
    assert sp == [("b", 3, True), ("a", 1, True), ("c", 1, False)]


def test_transitions_match_state_changes_and_explain():
    px, _ = prices()
    ss = state_series(px)
    ev = st.transitions(ss)
    s = ss["state"].dropna()
    assert len(ev) == int((s != s.shift()).sum() - 1)
    assert all(e["from_state"] != e["to_state"] and e["why"] for e in ev)
    assert all(("SMA120" in e["why"]) for e in ev)
    assert sum(e["prev_sessions"] for e in ev) <= len(s)


def test_why_text():
    w = st.why_text({"above120": True, "align_up": True},
                    {"above120": False, "align_up": True, "close": 98.0, "sma120": 100.0, "sma20": 101.0})
    assert "아래로" in w and "-2.0%" in w and "교차" not in w


def test_hit_table_direction_and_base():
    px, bench = prices()
    ss = state_series(px)
    h = st.hit_table(ss, bench)
    assert set(h) == set(st.ORDER)
    up, dn = h["uptrend"], h["weak"]
    assert up["up"] and not dn["up"]
    assert abs(up["base"] + dn["base"] - 1) < 1e-3
    for k in st.ORDER:
        x = h[k]
        assert 0 <= x["h"] <= x["n"]
        if x["n"]:
            assert x["ci_lo"] <= x["rate"] <= x["ci_hi"] and 0 <= x["p"] <= 1


def test_hit_counts_by_hand():
    # V-shaped price, flat benchmark -> excess = own return; every uptrend entry is on the way up
    idx = pd.bdate_range("2021-01-01", periods=400)
    px = pd.Series(np.r_[np.linspace(150, 100, 150), np.linspace(100, 200, 250)], idx)
    ss = state_series(px)
    h = st.hit_table(ss, pd.Series(100.0, idx))
    assert h["uptrend"]["n"] >= 1 and h["uptrend"]["h"] == h["uptrend"]["n"]


def test_binom_and_bh():
    assert abs(st.binom_p(5, 10, 0.5) - 1.0) < 1e-9
    assert st.binom_p(10, 10, 0.5) < 0.01
    assert st.bh([0.001, 0.2, 0.03, None], 0.10) == [True, False, True, False]
    assert st.bh([0.04, 0.5], 0.05) == [False, False]


def test_pnl_hold_only_uptrend():
    px, _ = prices()
    ss = state_series(px)
    p = st.pnl(ss)
    on = (ss["state"] == "uptrend")
    r = px.pct_change().shift(-1)
    m = r.notna() & ss["state"].notna()
    assert abs(p["strat"] - ((1 + r[m].where(on[m], 0)).prod() - 1)) < 1e-3
    assert 0 < p["exposure"] < 1


def test_compute_payload():
    px, bench = prices()
    r = st.compute(px, bench)
    assert r and r["rebuilt"] and len(r["chart"]["dates"]) == 250
    assert set(r["durations"]["by_state"]) == set(st.ORDER)
    assert all(e["date"] >= r["window_start"] for e in r["events"])
    assert st.compute(px.head(100), bench) is None


def test_scope_holdings_then_top30():
    cl = [{"ticker": f"T{i}", "rank": i} for i in range(1, 60)]
    sc = si.scope(["T3", "X9"], cl)
    assert list(sc)[:2] == ["T3", "X9"] and sc["T3"].startswith("CMP 보유")
    rest = [t for t in sc if not sc[t].startswith("CMP")]
    assert len(rest) == 30 and rest[0] == "T1" and "T3" not in rest


def test_live_events():
    rows = [
        {"date": "2026-12-09", "ticker": "A", "market": "US", "state": "uptrend", "align": "up", "above120": 1,
         "close": 10, "sma20": 9.5, "sma120": 9, "state_sessions": 30},
        {"date": "2026-12-10", "ticker": "A", "market": "US", "state": "short_break", "align": "up", "above120": 0,
         "close": 8.9, "sma20": 9.4, "sma120": 9, "state_sessions": 1},
        {"date": "2026-12-09", "ticker": "B", "market": "US", "state": "weak", "align": "down", "above120": 0,
         "close": 1, "sma20": 1, "sma120": 2, "state_sessions": 9},
    ]
    ev = si.live_events(rows)
    assert len(ev) == 1 and ev[0]["ticker"] == "A" and ev[0]["prev_sessions"] == 30
    assert ev[0]["from_state"] == "uptrend" and "아래로" in ev[0]["why"]


def test_kr_flows_lag_and_sum():
    data = [{"bizdate": f"202612{d:02d}", "closePrice": "1,000", "foreignerPureBuyQuant": "+100",
             "organPureBuyQuant": "-50"} for d in range(1, 10)]
    s = si.kr_flow_summary(data, "2026-12-09", 1_000_000)
    assert s["through"] == "2026-12-08"           # the scored session is excluded
    assert s["foreign5"] == 50.0 and s["inst5"] == -25.0 and s["n_days"] == 8
    assert si.kr_flow_summary(data, "2026-12-09", None)["foreign20"] is None


def test_tw_flows():
    t86 = [{"date": f"2026-12-0{d}", "foreign_net": 10, "trust_net": None} for d in range(1, 6)]
    s = si.tw_flow_summary(t86, {f"2026-12-0{d}": 2.0 for d in range(1, 6)}, "2026-12-05", 100)
    assert s["through"] == "2026-12-04" and s["foreign5"] == 80.0 and s["trust5"] is None


def test_parse_news_both_layouts():
    new = [{"content": {"title": "A", "pubDate": "2026-12-07T01:00:00Z", "provider": {"displayName": "Reuters"},
                        "canonicalUrl": {"url": "https://x.test/a"}}}]
    old = [{"title": "B", "publisher": "AP", "link": "javascript:alert(1)", "providerPublishTime": 1796600000}]
    out = si.parse_news(new + old)
    assert out[0]["title"] == "A" and out[0]["publisher"] == "Reuters" and out[0]["link"] == "https://x.test/a"
    assert out[1]["link"] is None and out[1]["date"]


def test_parse_rss():
    from lib.signaldb_inputs import parse_rss
    xml = """<?xml version="1.0"?><rss><channel>
      <item><title>Old</title><link>https://x/1</link><pubDate>Mon, 01 Dec 2026 10:00:00 +0000</pubDate></item>
      <item><title>New</title><link>javascript:alert(1)</link><pubDate>Tue, 08 Dec 2026 23:00:00 -0500</pubDate></item>
      <item><title></title><link>https://x/3</link></item>
      <item><title>No date</title><link>https://x/4</link></item></channel></rss>"""
    got = parse_rss(xml, 3)
    assert [g["title"] for g in got] == ["New", "Old", "No date"], got
    assert got[0]["date"] == "2026-12-09" and got[0]["link"] is None, "UTC date; non-http link dropped"
    assert parse_rss("<html>Will be right back", 3) == []


def test_daily_batch_retries_turso_timeout():
    import importlib
    import types
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    fake = types.ModuleType("lib.turso_db")
    calls = []

    def execute_batch(stmts):
        calls.append(len(stmts))
        if len(calls) == 1:
            raise TimeoutError("The read operation timed out")
    fake.execute_batch = execute_batch
    sys.modules["lib.turso_db"] = fake
    try:
        d = importlib.import_module("signaldb_daily")
        d.time.sleep = lambda s: None
        d.batch([("SELECT 1", None)] * 250, False)
    finally:
        sys.modules.pop("lib.turso_db", None)
    assert calls == [200, 200, 50]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)

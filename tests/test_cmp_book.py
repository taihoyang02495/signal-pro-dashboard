"""Tests for lib/cmp_book.py — the checklist model portfolio rule and book engine."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import cmp_book as B  # noqa: E402


def row(t, rank, tech=None):
    return {"ticker": t, "rank": rank, "tech": tech}


def test_fill_by_rank_only_ignores_technical_state():
    # cmp-v2.1: BUY state at ranks 25 and 3 gives no priority
    cl = [row(f"T{i}", i, "BUY (in position)" if i in (3, 25) else "SELL (no position)") for i in range(1, 41)]
    tg, tr = B.select(cl, [], n=20, buffer=30)
    names = [t["ticker"] for t in tg]
    assert names == [f"T{i}" for i in range(1, 21)]  # top 20 by rank
    assert "T25" not in names
    assert all(t["reason"] == B.REASON_ENTER_RANK for t in tg)
    assert all(t["side"] == "BUY" for t in tr)
    assert B.RULE_VERSION == "cmp-v2.1"


def test_hold_while_rank_within_buffer_and_exit_beyond():
    cl = [row(f"T{i}", i) for i in range(1, 41)]
    held = ["T5", "T29", "T31", "GONE"]
    tg, tr = B.select(cl, held, n=20, buffer=30)
    names = {t["ticker"] for t in tg}
    assert {"T5", "T29"} <= names
    sells = {t["ticker"]: t["reason"] for t in tr if t["side"] == "SELL"}
    assert sells == {"T31": B.REASON_EXIT_RANK, "GONE": B.REASON_EXIT_GONE}
    assert len(tg) == 20


def test_no_tech_counts_as_not_buy():
    assert not B.is_buy(None)
    assert not B.is_buy("SELL (no position)")
    assert B.is_buy("BUY (in position)") and B.is_buy("BUY")


def test_book_equal_weight_costs_and_mark():
    d = ["2026-12-07", "2026-12-08"]
    opens = {"A": {d[0]: 10.0, d[1]: 11.0}, "B": {d[0]: 20.0, d[1]: 20.0}}
    closes = {"A": {d[0]: 11.0, d[1]: 11.0}, "B": {d[0]: 20.0, d[1]: 22.0}}
    r = B.run_book("US", [{"id": "x", "effective_session": d[0], "targets": ["A", "B"]}], d, opens, closes)
    c = B.cost_side("US")
    # 50 each, bought net of cost: units = 50/(1+c)/px
    nav0 = 50 / (1 + c) / 10 * 11 + 50 / (1 + c) / 20 * 20
    assert math.isclose(r.nav[0]["nav"], nav0, rel_tol=1e-9)
    assert len([f for f in r.fills if f["side"] == "BUY"]) == 2
    assert r.nav[0]["n"] == 2


def test_missing_open_defers_buy_then_fills():
    d = ["2026-12-07", "2026-12-08"]
    opens = {"A": {d[1]: 10.0}}
    closes = {"A": {d[0]: 10.0, d[1]: 10.0}}
    r = B.run_book("KR", [{"id": "x", "effective_session": d[0], "targets": ["A"]}], d, opens, closes)
    assert r.nav[0]["n"] == 0 and r.nav[1]["n"] == 1
    assert r.fills[0]["date"] == d[1]


def test_rebalance_sells_exit_and_rebuys():
    d = ["s1", "s2"]
    opens = {"A": {"s1": 10, "s2": 10}, "B": {"s1": 10, "s2": 10}, "C": {"s2": 10}}
    closes = {"A": {"s1": 10, "s2": 10}, "B": {"s1": 10, "s2": 10}, "C": {"s2": 10}}
    decs = [{"id": "1", "effective_session": "s1", "targets": ["A", "B"]},
            {"id": "2", "effective_session": "s2", "targets": ["A", "C"]}]
    r = B.run_book("US", decs, d, opens, closes)
    assert set(r.positions) == {"A", "C"}
    assert any(f["side"] == "SELL" and f["ticker"] == "B" for f in r.fills)


def test_stats_basic():
    s = B.stats([100, 101, 102, 101], [100, 100, 101, 101])
    assert math.isclose(s["cum"], 0.01) and math.isclose(s["bench_cum"], 0.01)
    assert s["mdd"] < 0 and 0 <= s["hit"] <= 1
    assert math.isnan(s["ann"])          # under a year: not annualised



def test_runner_replays_inception_decision_offline():
    """scripts/cmp_book.build_market on the committed inception decision, fake prices."""
    import importlib.util
    import random
    spec = importlib.util.spec_from_file_location(
        "cmp_runner", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "cmp_book.py"))
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    decs = R.load_decisions()
    if not decs:
        return
    rnd = random.Random(1)

    def fake(tickers, start):
        days = ["2026-12-07", "2026-12-08", "2026-12-09"]
        ao, ac = {}, {}
        for t in tickers:
            p = 100.0
            ao[t], ac[t] = {}, {}
            for d in days:
                ao[t][d] = p
                p *= 1 + rnd.uniform(-0.02, 0.02)
                ac[t][d] = p
        return ao, ac, ao, ac
    R.prices = fake
    out = R.build_market("KR", decs, today="2026-12-09")
    assert len(out["positions"]) == 20
    assert abs(sum(p["weight"] for p in out["positions"]) + out["nav"][-1]["cash"] / out["nav"][-1]["nav"] - 1) < 1e-9
    assert out["nav"][0]["nav"] == 100.0 and len(out["nav"]) == 4
    assert all(f["side"] == "BUY" for f in out["fills"])
    # the monthly shadow publishes under KR_M but reads the decision files' KR entry
    sent = []
    R.publish("KR_M", out, None, sent.extend, src="KR")
    assert sent and all("KR" not in (a or [None])[0:1] for _, a in sent if a)
    assert {a[0] for _, a in sent if a} == {"KR_M"}


def test_per_name_cost_and_carried_names():
    d = ["2026-12-07"]
    opens = {"A": {d[0]: 10.0}, "B": {d[0]: 10.0}}
    closes = {"A": {d[0]: 10.0}, "B": {d[0]: 10.0}}
    dec = {"id": "x", "effective_session": d[0], "targets": ["A", "B"],
           "cost_side": {"B": 0.01}, "carried": ["A"]}
    r = B.run_book("KR", [dec], d, opens, closes)
    cost = {f["ticker"]: f["cost_frac"] for f in r.fills}
    assert cost["A"] == 0.0                                   # carried from the backfill
    assert math.isclose(cost["B"], 50 / 1.01 * 0.01 / 100, rel_tol=1e-9)
    assert math.isclose(r.nav[0]["nav"], 50 + 50 / 1.01, rel_tol=1e-9)


def test_carried_is_free_only_in_the_first_decision():
    d = ["s1", "s2"]
    px = {"A": {"s1": 10, "s2": 10}, "B": {"s1": 10, "s2": 10}}
    decs = [{"id": "1", "effective_session": "s1", "targets": ["A"], "carried": ["A"]},
            {"id": "2", "effective_session": "s2", "targets": ["B"], "carried": ["B"]}]
    r = B.run_book("US", decs, d, px, px)
    fb = [f for f in r.fills if f["ticker"] == "B"][0]
    assert fb["cost_frac"] > 0


def test_review_warnings_from_trend_both_kinds():
    import importlib.util
    spec = importlib.util.spec_from_file_location("cmp_runner", os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "scripts", "cmp_book.py"))
    R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)
    trend = {"A": {"align": "down", "align_since": "2026-12-01", "above120": 0, "above120_since": "2026-11-20",
                   "state": "weak"},
             "B": {"align": "up", "align_since": "2026-06-01", "above120": 1, "above120_since": "2026-06-01",
                   "state": "uptrend"},
             "C": {"align": "up", "align_since": "2026-06-01", "above120": 0, "above120_since": "2026-12-03",
                   "state": "short_break"}}
    w = R.review_warnings({"A", "B", "C", "NOTREND"}, trend)
    got = {(x["ticker"], x["kind"], x["onset_date"]) for x in w}
    assert got == {("A", "align_down", "2026-12-01"), ("A", "below120", "2026-11-20"), ("C", "below120", "2026-12-03")}
    sess = [f"d{i:03d}" for i in range(100)]
    ac = {"A": {d: 100.0 - (10 if d == "d030" else 0) + (5 if d == "d063" else 0) for d in sess},
          "SPY": {d: 50.0 for d in sess}}
    o = R.warning_outcome({"ticker": "A", "onset_date": "d000"}, ac, "SPY", sess)
    assert abs(o["ret63"] - 0.05) < 1e-12 and abs(o["worst63"] + 0.10) < 1e-12 and o["bench63"] == 0.0
    assert R.warning_outcome({"ticker": "A", "onset_date": "d050"}, ac, "SPY", sess) is None   # not 63 sessions yet


def test_runner_retries_then_refuses_to_publish_without_prices():
    """2026-12-09: one ticker's download failed (yfinance cache locked) and the book showed it
    unfilled. Retry it alone; if still missing, raise instead of publishing a wrong book."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "cmp_runner2", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "cmp_book.py"))
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    calls = []

    def fake_download(tickers, start, threads, ao, ac, ro, rc):
        calls.append(list(tickers))
        for t in tickers:
            if t == "BAD" or (t == "FLAKY" and len(calls) == 1):
                continue
            ao[t] = ac[t] = ro[t] = rc[t] = {"2026-12-07": 1.0}
    R._download = fake_download
    ao, ac, ro, rc = R.prices(["A", "FLAKY", "BAD"], "2026-12-01")
    assert "FLAKY" in ac and "BAD" not in ac
    assert ["FLAKY"] in calls[1:] and calls[1:].count(["BAD"]) == 2
    decs = R.load_decisions()
    if not decs:
        return
    R.prices = lambda tick, start: ({}, {}, {}, {})
    try:
        R.build_market("KR", decs, today="2026-12-09")
    except R.MissingPrices:
        pass
    else:
        raise AssertionError("expected MissingPrices")


def test_fill_at_close_uses_that_sessions_close():
    d = ["2026-12-10", "2026-12-11", "2026-12-14"]
    opens = {"A": {x: 10.0 for x in d}, "B": {x: 20.0 for x in d}}
    closes = {"A": {"2026-12-10": 10.0, "2026-12-11": 12.0, "2026-12-14": 12.0},
              "B": {"2026-12-10": 20.0, "2026-12-11": 25.0, "2026-12-14": 25.0}}
    decs = [{"id": "i", "effective_session": d[0], "targets": ["A"]},
            {"id": "w", "effective_session": d[1], "targets": ["B"], "fill_at": "close"}]
    r = B.run_book("KR", decs, d, opens, closes)
    w = [f for f in r.fills if f["decision_id"] == "w"]
    assert {f["side"] for f in w} == {"SELL", "BUY"} and all(f["date"] == d[1] for f in w)
    assert {f["ticker"]: f["px"] for f in w} == {"A": 12.0, "B": 25.0}
    # the next session trades nothing and later decisions go back to opens
    assert r.nav[2]["turnover"] == 0.0


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_") and callable(v):
            v()
            print("ok", k)

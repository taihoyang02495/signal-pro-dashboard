"""
Tests for scripts/fill_gaps.py — the point-in-time, insert-only gap filler.

Against SQLite behind the Turso HTTP layer (tests/sqlite_turso.py); downloads
and the per-ticker engine are stubbed, the planning, windows, engine routing and
every SQL statement are the real ones.

What they defend:
  * nothing stored is ever replaced — not a snapshot, not a strategy row;
  * each session is computed on its own window and on data that ends at its
    close (a frame downloaded through a later day is cut back to the session);
  * a ticker with no bar on the session gets no row, and nothing is back-dated;
  * a session is struck only under the engine production ran that day;
  * --verify writes nothing.
"""

import importlib.util
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd  # noqa: E402

import sqlite_turso  # noqa: E402
from lib import turso_db as T  # noqa: E402
from lib.collect_session import collect_window  # noqa: E402

_spec = importlib.util.spec_from_file_location("fill_gaps", os.path.join(ROOT, "scripts", "fill_gaps.py"))
F = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(F)

UNIVERSE = ["AAA", "BBB", "CCC", "DDD", "EEE"]


def _frame(last, n=40):
    idx = pd.bdate_range(end=last, periods=n)
    return pd.DataFrame({"Open": 10.0, "High": 11.0, "Low": 9.0, "Close": 10.5,
                         "Volume": 1000.0}, index=idx)


def _world(frames, engine="v1", signal_for=None):
    """A stub collector: bulk download returns `frames`; the engine stamps the
    snapshot with the frame's last bar and records what it was given."""
    calls = []

    def bulk(tickers, start, end, batch_size=50, logger=None):
        calls.append(("bulk", start, end))
        return {t: frames[t] for t in tickers if frames.get(t) is not None}

    def process(ticker, start, end, cash, lookback, market_cap=None, df=None):
        if df is None or len(df) == 0:
            return (ticker, None, "Insufficient data", None, None, None)
        day = df.index[-1].strftime("%Y-%m-%d")
        calls.append((ticker, start, end, day))
        sig = (signal_for or {}).get((day, ticker), "BUY (in position)")
        snap = {"date": day, "ticker": ticker, "signal": sig, "close_price": 10.5,
                "best_strategy": "S1", "score": 100.0, "market_cap": market_cap}
        return (ticker, snap, [{"date": day, "ticker": ticker}],       # an inflection: must not be written
                [{"strategy_label": "S1", "strategy_rank": 1, "score": 100.0}], None, [])

    F._engine = lambda: engine
    F.load_cached_market_caps = lambda market, max_age_days=7: ({t: 1e12 for t in UNIVERSE}, 1.0)
    return SimpleNamespace(_bulk_download_ohlcv=bulk, _process_one_ticker=process,
                           ProcessPoolExecutor=ThreadPoolExecutor), calls


def _fresh():
    sqlite_turso.attach(T)
    T.init_db()


def _store(date, tickers, market="US", signal="SELL (no position)", score=50.0, ev="v1"):
    T.execute_batch(T.build_snapshot_multi([
        {"date": date, "ticker": t, "market": market, "signal": signal, "best_strategy": "S7",
         "score": score, "close_price": 10.0, "company_name": f"{t} Inc",
         "market_cap": 5e11, "collected_at": f"{date} 21:10:00", "engine_version": ev}
        for t in tickers]))


def _rows(date, market="US"):
    return {r[0]: r[1:] for r in T.execute(
        "SELECT ticker, signal, score, collected_at, engine_version, company_name, market_cap "
        "FROM daily_snapshots WHERE market=? AND date=?", [market, date]).rows}


def _dump():
    return [T.execute(f"SELECT * FROM {t} ORDER BY 1").rows
            for t in ("daily_snapshots", "strategy_results", "inflection_events")]


# ── tests ─────────────────────────────────────────────────────────────────────
def test_fills_what_is_missing_and_replaces_nothing():
    _fresh()
    _store("2026-09-15", UNIVERSE)                                  # complete
    _store("2026-09-16", ["AAA"])                                   # thin: 1 of 5
    _store("2026-09-17", UNIVERSE)                                  # neighbour, for names/caps
    # an orphan strategy row with no snapshot (a half-written session)
    T.execute_batch(T.build_strategy_stmts("2026-09-16", "BBB",
                                           [{"strategy_label": "S1", "score": 999.0}], None, "v1"))
    before_15 = _rows("2026-09-15")
    stub, _ = _world({t: _frame("2026-09-18") for t in UNIVERSE})
    added = F.fill("US", ["2026-09-15", "2026-09-16"], UNIVERSE, collector=stub)

    assert added == {"2026-09-16": 4}, added
    assert _rows("2026-09-15") == before_15, "a complete session is not touched"
    rows = _rows("2026-09-16")
    assert rows["AAA"][:2] == ("SELL (no position)", 50.0), "a stored row is never replaced"
    for t in ("BBB", "CCC", "DDD", "EEE"):
        sig, score, collected, ev, name, cap = rows[t]
        assert ev == "v1" and collected[:10] != "2026-09-16", rows[t]   # tagged; visibly late
        assert name == f"{t} Inc" and cap == 5e11, "name and cap come from the neighbour session"
    orphan = T.execute("SELECT score FROM strategy_results WHERE date='2026-09-16' "
                       "AND ticker='BBB' AND strategy_label='S1'").rows
    assert orphan == [(999.0,)], f"a stored strategy row is never replaced: {orphan}"
    assert T.execute("SELECT COUNT(*) FROM inflection_events").rows[0][0] == 0, \
        "inflections are not back-filled"
    audit = T.execute("SELECT date, ticker, engine_version FROM gap_fills ORDER BY ticker").rows
    assert audit == [("2026-09-16", t, "v1") for t in ("BBB", "CCC", "DDD", "EEE")], \
        f"gap_fills lists exactly the inserted rows: {audit}"
    print("  ok    fills the missing rows of a thin session; replaces nothing; audits each insert")


def test_each_session_sees_only_its_own_past():
    """Downloaded through 09-18, the 09-16 row must be computed on data that
    ends at 09-16's close, with 09-16's window."""
    _fresh()
    _store("2026-09-15", UNIVERSE)
    stub, calls = _world({t: _frame("2026-09-18") for t in UNIVERSE})
    F.fill("US", ["2026-09-16", "2026-09-17"], UNIVERSE, collector=stub)
    per = [c for c in calls if c[0] != "bulk"]
    assert len(per) == 10, per
    for ticker, start, end, last in per:
        s = "2026-09-16" if end == collect_window("2026-09-16", 3)[1] else "2026-09-17"
        assert (start, end) == collect_window(s, 3), (ticker, start, end)
        assert last == s, f"{ticker}: data for session {s} ends {last} — look-ahead"
    assert set(_rows("2026-09-16")) == set(UNIVERSE) and set(_rows("2026-09-17")) == set(UNIVERSE)
    print("  ok    each session is computed on its own window, ending at its own close")


def test_no_bar_on_the_session_is_not_written():
    _fresh()
    frames = {t: _frame("2026-09-18") for t in UNIVERSE}
    frames["EEE"] = _frame("2026-09-15")                           # halted after 09-15
    _store("2026-09-15", UNIVERSE)
    stub, _ = _world(frames)
    F.fill("US", ["2026-09-16"], UNIVERSE, collector=stub)
    assert set(_rows("2026-09-16")) == {"AAA", "BBB", "CCC", "DDD"}, _rows("2026-09-16")
    assert _rows("2026-09-15")["EEE"][:2] == ("SELL (no position)", 50.0), "nothing back-dated"
    print("  ok    a ticker without a bar on the session gets no row, and nothing is back-dated")


def test_closed_day_gets_no_rows():
    """An exchange holiday the calendar does not know: Yahoo has no bar, or a
    zero-volume phantom bar. No rows for that day; a lone zero-volume ticker on
    a real session is skipped too."""
    _fresh()
    _store("2026-09-15", UNIVERSE)
    many = UNIVERSE + [f"Z{i:02d}" for i in range(10)]
    frames = {}
    for t in many:
        f = _frame("2026-09-17")
        f.loc[pd.Timestamp("2026-09-16"), "Volume"] = 0.0          # the phantom holiday bar
        frames[t] = f
    frames["AAA"].loc[pd.Timestamp("2026-09-17"), "Volume"] = 0.0  # one halted ticker on a real day
    for t in ("BBB", "CCC", "DDD"):                                # a few odd bars with volume
        frames[t].loc[pd.Timestamp("2026-09-16"), "Volume"] = 5.0
    stub, _ = _world(frames)
    F.fill("US", ["2026-09-16", "2026-09-17"], many, collector=stub)
    assert _rows("2026-09-16") == {}, f"a closed day gets no rows: {sorted(_rows('2026-09-16'))}"
    assert "AAA" not in _rows("2026-09-17") and len(_rows("2026-09-17")) == len(many) - 1
    print("  ok    a day Yahoo shows no traded bar for gets no rows (holidays, phantom bars)")


def test_only_gaps_inside_the_series():
    _fresh()
    _store("2026-09-15", UNIVERSE)
    seen = []
    real_fill = F.fill
    F.fill = lambda m, sessions, universe, **k: seen.append(list(sessions)) or {}
    F._engine = lambda: "v1"
    F.load_cached_market_caps = lambda market, max_age_days=7: (None, None)
    try:
        F.main(["--market", "US", "--sessions", "2026-09-10,2026-09-14,2026-09-16"])
    finally:
        F.fill = real_fill
    assert seen == [["2026-09-16"]], f"nothing before the first stored session: {seen}"
    print("  ok    sessions before a market's first stored one are history, not gaps")


def test_past_gap_takes_production_universe_around_it():
    """A past gap is filled toward the tickers production stored either side of
    it, not today's top-N (the US universe changed on 2026-09-21, #52). Rows
    this tool filled earlier are not production's; tickers stored on the gap
    that are outside that universe do not make it look complete."""
    _fresh()
    _store("2026-09-15", ["AAA", "BBB", "CCC", "OLD1", "OLD2"])
    _store("2026-09-15", ["FILLED"])
    T.execute(F.GAP_FILLS_DDL)
    T.execute("INSERT INTO gap_fills VALUES ('US','2026-09-15','FILLED','x','v1','t')")
    _store("2026-09-17", ["AAA", "BBB", "CCC", "NEW1"])
    _store("2026-09-16", ["X0", "X1", "X2"])                        # rows an earlier fill wrote:
    T.execute("INSERT INTO gap_fills VALUES ('US','2026-09-16','X0','x','v1','t'),"
              "('US','2026-09-16','X1','x','v1','t'),('US','2026-09-16','X2','x','v1','t')")
    everyone = ["AAA", "BBB", "CCC", "OLD1", "OLD2", "NEW1", "FILLED", "X0", "X1", "X2"]
    stub, _ = _world({t: _frame("2026-09-18") for t in everyone})
    F.fill("US", ["2026-09-16"], None, collector=stub)                # they do not make it complete
    got = set(_rows("2026-09-16")) - {"X0", "X1", "X2"}
    assert got == {"AAA", "BBB", "CCC"}, f"only names production held on both sides: {sorted(got)}"
    # a complete session at a universe change is not a gap, nor is one that
    # production wrote with a one-day different universe
    _store("2026-09-18", ["AAA", "BBB", "CCC", "NEW1"])
    _store("2026-09-21", ["AAA", "BBB", "NEW1", "NEW2"])
    _store("2026-09-22", ["DDD", "EEE", "FFF", "GGG"])
    _store("2026-09-23", ["AAA", "BBB", "NEW1", "NEW2", "NEW3"])
    assert F.fill("US", ["2026-09-18", "2026-09-21", "2026-09-22"], None, collector=stub) == {}
    print("  ok    a past gap gets the names production held on both sides of it, not today's")


def test_session_is_struck_only_under_its_engine():
    _fresh()
    stub, _ = _world({t: _frame("2026-09-18") for t in UNIVERSE}, engine="v2")
    try:
        F.fill("US", ["2026-09-16"], UNIVERSE, collector=stub)
        raise AssertionError("a v2 process must refuse a v1 session")
    except SystemExit as e:
        assert "refusing" in str(e), e
    assert _rows("2026-09-16") == {}
    assert F.by_engine(["2026-09-22", "2026-09-23"], "US") == {"v1": ["2026-09-22"], "v2": ["2026-09-23"]}
    assert F.by_engine(["2026-09-23", "2026-09-24"], "KR") == {"v1": ["2026-09-23"], "v2": ["2026-09-24"]}
    print("  ok    a session is struck only under the engine production ran that day")


def test_only_inserts_leave_the_tool():
    out = F.insert_only([("INSERT OR REPLACE INTO daily_snapshots (a) VALUES (?)", [1])])
    assert out == [("INSERT OR IGNORE INTO daily_snapshots (a) VALUES (?)", [1])], out
    for bad in ("DELETE FROM daily_snapshots", "UPDATE daily_snapshots SET a=1",
                "INSERT INTO daily_snapshots (a) VALUES (1)"):
        try:
            F.insert_only([(bad, [])])
            raise AssertionError(f"must refuse: {bad}")
        except ValueError:
            pass
    print("  ok    REPLACE becomes IGNORE; DELETE / UPDATE / plain INSERT are refused")


def test_plan_and_universe():
    have = {"A": set(UNIVERSE), "B": set(UNIVERSE[:4]), "C": set()}
    assert [s for s, _ in F.plan(["A", "B", "C"], have, UNIVERSE, 0.9)] == ["B", "C"]
    assert [s for s, _ in F.plan(["A", "B", "C"], have, UNIVERSE, 0.8)] == ["C"]
    _fresh()
    _store("2026-09-15", UNIVERSE)
    _store("2026-09-16", UNIVERSE[:2])                              # newest is partial
    F.load_cached_market_caps = lambda market, max_age_days=7: (None, None)   # cache stale
    assert F.current_universe("US", 5) == UNIVERSE, F.current_universe("US", 5)
    caps = {"AAA": 5.0, "BBB": 4.0, "NEW": 3.0, "CCC": 2.0, "GONE": 1.0}
    F.load_cached_market_caps = lambda market, max_age_days=7: (caps, 1.0)   # fresh cache
    assert F.current_universe("US", 4) == ["AAA", "BBB", "CCC", "NEW"], F.current_universe("US", 4)
    print("  ok    only thin sessions are filled; the universe is the collector's top-N "
          "(or, cache stale, the fullest recent session)")


def test_verify_compares_and_writes_nothing():
    _fresh()
    _store("2026-09-15", UNIVERSE, signal="BUY (in position)", score=100.0)
    _store("2026-09-16", UNIVERSE, ev="v2")                         # other engine: not compared
    stub, _ = _world({t: _frame("2026-09-18") for t in UNIVERSE},
                     signal_for={("2026-09-15", "EEE"): "SELL (no position)"})
    before = _dump()
    stats = F.verify("US", ["2026-09-15", "2026-09-16"], collector=stub)
    assert _dump() == before, "verify must not write"
    st = stats["2026-09-15"]
    assert st["rows"] == 5 and st["signal"] == 4 and st["score"] == 5, dict(st)
    assert "2026-09-16" not in stats, "rows from another engine are not compared"
    print("  ok    verify recomputes the stored rows of its engine, reports, writes nothing")


def main():
    tests = [test_fills_what_is_missing_and_replaces_nothing,
             test_each_session_sees_only_its_own_past,
             test_no_bar_on_the_session_is_not_written,
             test_closed_day_gets_no_rows,
             test_only_gaps_inside_the_series,
             test_past_gap_takes_production_universe_around_it,
             test_session_is_struck_only_under_its_engine,
             test_only_inserts_leave_the_tool,
             test_plan_and_universe,
             test_verify_compares_and_writes_nothing]
    print("fill_gaps:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} FILL-GAPS TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

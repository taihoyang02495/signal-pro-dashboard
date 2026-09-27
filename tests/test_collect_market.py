"""
End-to-end tests for collect_market() — the real function, against SQLite.

Only the lowest layer is replaced: lib.turso_db._execute_pipeline (the one HTTP
call) runs each statement on a local SQLite file, so the collector, the pager and
the rewrite guard all run their own SQL unchanged. Price downloads and the
per-ticker engine are stubbed; the engine is not what these tests are about.

What they defend — each a failure that happened in production:
  * US 2026-09-04: the run the day after Labor Day walked back to 09-04, found
    247 tickers already stored, processed 20 new ones, then its cleanup deleted
    the 247 it had skipped. Same pattern: KR 06-30, US 07-02, KR 08-14.
  * US 2026-09-23..25: Yahoo had not published the session's close; the run
    wrote yesterday again (window shifted a day, 248 scores and a signal changed).
"""

import importlib.util
import os
import sqlite3
import sys
import tempfile
import time as _time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pandas as pd  # noqa: E402

from lib import turso_db as T  # noqa: E402
from lib import alerts as A  # noqa: E402
from lib.collect_session import collect_window  # noqa: E402


# ── SQLite behind the Turso HTTP layer ────────────────────────────────────────
def _from_arg(a):
    t = a.get("type")
    if t == "null":
        return None
    if t == "integer":
        return int(a["value"])
    if t == "float":
        return float(a["value"])
    return a.get("value")


def _to_cell(v):
    if v is None:
        return {"type": "null"}
    if isinstance(v, int):
        return {"type": "integer", "value": str(v)}
    if isinstance(v, float):
        return {"type": "float", "value": v}
    return {"type": "text", "value": str(v)}


def _pipeline(db):
    def run(requests_list):
        con = sqlite3.connect(db)
        out = []
        try:
            for req in requests_list:
                if req["type"] == "close":
                    out.append({"type": "ok", "response": {"type": "close"}})
                    continue
                stmt = req["stmt"]
                try:
                    cur = con.execute(stmt["sql"], [_from_arg(a) for a in stmt.get("args", [])])
                    rows = cur.fetchall() if cur.description else []
                    con.commit()
                    out.append({"type": "ok", "response": {"type": "execute", "result": {
                        "cols": [{"name": d[0]} for d in (cur.description or [])],
                        "rows": [[_to_cell(v) for v in r] for r in rows],
                        "affected_row_count": max(cur.rowcount, 0),
                        "last_insert_rowid": str(cur.lastrowid) if cur.lastrowid else None}}})
                except sqlite3.Error as e:
                    out.append({"type": "error", "error": {"message": str(e)}})
        finally:
            con.close()
        return {"results": out}
    return run


# ── the collector, with downloads and the engine stubbed ──────────────────────
def _load_collector():
    spec = importlib.util.spec_from_file_location(
        "collect_signals_under_test", os.path.join(ROOT, "scripts", "collect_signals.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = _load_collector()


def _frame(last, n=30):
    idx = pd.bdate_range(end=last, periods=n)
    return pd.DataFrame({"Open": 10.0, "High": 11.0, "Low": 9.0, "Close": 10.5,
                         "Volume": 1000.0}, index=idx)


class _World:
    def __init__(self, session, universe, frames, fallback=None):
        self.session, self.universe = session, universe
        self.frames, self.fallback = frames, fallback or {}
        self.windows = []


def _setup(world):
    db = os.path.join(tempfile.mkdtemp(), "collect.db")
    T._execute_pipeline = _pipeline(db)
    A.notify = lambda *a, **k: None
    T.init_db()
    A.ensure_tables()
    from lib import rewrite_guard as RG
    RG.ensure_tables()

    n = len(world.universe)
    C.load_cached_market_caps = lambda market, max_age_days=7: (
        {t: float(10 ** 12 - i) for i, t in enumerate(world.universe)}, 1.0)
    C.closed_session = lambda market: world.session

    def bulk(tickers, start, end, batch_size=50, logger=None):
        world.windows.append((start, end))
        return {t: world.frames[t] for t in tickers if world.frames.get(t) is not None}
    C._bulk_download_ohlcv = bulk

    def process(ticker, start, end, cash, lookback, market_cap=None, df=None):
        if df is None:
            df = world.fallback.get(ticker)      # the per-ticker fallback download
        if df is None or len(df) == 0:
            return (ticker, None, "Insufficient data", None, None, None)
        snap = {"date": df.index[-1].strftime("%Y-%m-%d"), "ticker": ticker,
                "signal": "BUY (in position)", "close_price": float(df["Close"].iloc[-1]),
                "best_strategy": "S1", "score": 100.0}
        return (ticker, snap, [], [], None, [])
    C._process_one_ticker = process
    C.ProcessPoolExecutor = ThreadPoolExecutor
    C.time.sleep = lambda *_: None
    return n


def _store(date, tickers, signal="SELL (no position)", score=50.0):
    T.execute_batch(T.build_snapshot_multi([
        {"date": date, "ticker": t, "market": "US", "signal": signal,
         "best_strategy": "S7", "score": score, "close_price": 10.0}
        for t in tickers]))


def _rows(date):
    return {r[0]: (r[1], r[2]) for r in T.execute(
        "SELECT ticker, signal, score FROM daily_snapshots WHERE market='US' AND date=?",
        [date]).rows}


def _run(world):
    n = _setup(world) if not getattr(world, "_ready", False) else len(world.universe)
    world._ready = True
    return C.collect_market("US", n, years=3, workers=2)


# ── tests ─────────────────────────────────────────────────────────────────────
def test_holiday_rerun_keeps_what_it_skipped():
    """US 2026-09-04: a partial re-run must not delete the rows it skipped."""
    S = "2026-09-04"
    world = _World(S, ["AAA", "BBB", "CCC", "DDD", "EEE", "NEW"],
                   frames={"NEW": _frame(S)})
    _setup(world); world._ready = True
    _store(S, ["AAA", "BBB", "CCC", "DDD", "EEE"])             # the original run
    _run(world)                                                # the day-after-holiday run
    rows = _rows(S)
    assert set(rows) == {"AAA", "BBB", "CCC", "DDD", "EEE", "NEW"}, \
        f"the skipped rows must survive the re-run: {sorted(rows)}"
    assert rows["AAA"] == ("SELL (no position)", 50.0), "a skipped row must not be rewritten"
    print("  ok    a re-run the day after a holiday keeps every row it skipped (US 09-04)")


def test_unpublished_session_is_not_backdated():
    """US 2026-09-25: Yahoo's newest bar was the day before. Nothing may be
    written for yesterday, and nothing for the session either."""
    world = _World("2026-09-24", ["AAA", "BBB", "CCC"],
                   frames={t: _frame("2026-09-23") for t in ("AAA", "BBB", "CCC")})
    _setup(world); world._ready = True
    _store("2026-09-23", ["AAA", "BBB", "CCC"])
    _run(world)
    assert _rows("2026-09-24") == {}, "no row may be written for an unpublished session"
    assert all(v == ("SELL (no position)", 50.0) for v in _rows("2026-09-23").values()), \
        f"yesterday must be untouched: {_rows('2026-09-23')}"
    past = T.execute("SELECT COUNT(*) FROM data_rewrites WHERE is_past=1").rows[0][0]
    assert past == 0, "no past-session rewrite"
    beat = T.execute("SELECT rows_written, note FROM pipeline_heartbeat "
                     "WHERE step='collect' AND market='US'").rows
    assert beat and beat[0][0] == 0 and "not published" in beat[0][1], beat
    warn = T.execute("SELECT severity FROM alerts WHERE code='UNPUBLISHED' "
                     "AND resolved_at IS NULL").rows
    assert warn == [("warn",)], warn
    zero = T.execute("SELECT COUNT(*) FROM alerts WHERE code='ZERO_PROCESSED' "
                     "AND resolved_at IS NULL").rows[0][0]
    assert zero == 0, "waiting for Yahoo is not a failure"
    print("  ok    an unpublished session writes nothing, back-dates nothing, and warns")


def test_late_close_is_picked_up_by_the_next_run():
    """Partly published: AAA now, BBB later. The retry writes BBB and keeps AAA."""
    S = "2026-09-24"
    world = _World(S, ["AAA", "BBB"],
                   frames={"AAA": _frame(S), "BBB": _frame("2026-09-23")})
    _setup(world); world._ready = True
    _store("2026-09-23", ["AAA", "BBB"])
    _run(world)
    assert set(_rows(S)) == {"AAA"}, _rows(S)
    assert _rows("2026-09-23")["BBB"] == ("SELL (no position)", 50.0), "BBB's yesterday untouched"
    world.frames["BBB"] = _frame(S)                            # Yahoo publishes
    _run(world)
    assert set(_rows(S)) == {"AAA", "BBB"}, _rows(S)
    open_warn = T.execute("SELECT COUNT(*) FROM alerts WHERE code='UNPUBLISHED' "
                          "AND resolved_at IS NULL").rows[0][0]
    assert open_warn == 0
    print("  ok    a late close is written by the next run; nothing already stored is lost")


def test_window_is_anchored_to_the_session():
    S = "2026-09-24"
    world = _World(S, ["AAA"], frames={"AAA": _frame(S)})
    _run(world)
    assert world.windows == [collect_window(S, 3)], world.windows
    print("  ok    the download window is anchored to the session, not to the clock")


def test_fallback_download_of_another_day_is_pending():
    """No bulk frame; the per-ticker fallback finds only yesterday."""
    S = "2026-09-24"
    world = _World(S, ["AAA", "GGG"], frames={"AAA": _frame(S)},
                   fallback={"GGG": _frame("2026-09-23")})
    _setup(world); world._ready = True
    _store("2026-09-23", ["GGG"])
    _run(world)
    assert set(_rows(S)) == {"AAA"}, _rows(S)
    assert _rows("2026-09-23")["GGG"] == ("SELL (no position)", 50.0)
    print("  ok    a fallback download that stops short of the session is pending too")


def main():
    tests = [test_holiday_rerun_keeps_what_it_skipped,
             test_unpublished_session_is_not_backdated,
             test_late_close_is_picked_up_by_the_next_run,
             test_window_is_anchored_to_the_session,
             test_fallback_download_of_another_day_is_pending]
    print("collect_market (end to end, SQLite):")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} COLLECT-MARKET TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

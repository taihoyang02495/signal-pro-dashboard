"""
Regression test for the raw-bar persistence (weekly-screen plan, step 9).
Deterministic, synthetic, no network, no DB.

What it guards:
  - INSERT OR IGNORE, never REPLACE. daily_bars is point-in-time: a bar once
    written is never revised. A REPLACE would let yfinance's later revisions
    overwrite the as-of values the table exists to preserve.
  - Strict ref_date equality in bar_rows(). A name whose last bar is older
    than ref_date is stale; one whose last bar is NEWER is a mid-session
    partial print. Neither is the session's bar.
  - The index proxy is written under its IDX_ spelling (matches the research
    price cache), and a row with no open/close is never written.
"""

import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "scripts"))

import xsection_score as XS  # noqa: E402
from lib.turso_db import BAR_COLS, daily_bar_statements  # noqa: E402


def _frame(dates, seed=1):
    rng = np.random.default_rng(seed)
    close = 100 + np.cumsum(rng.normal(0, 1, len(dates)))
    return pd.DataFrame({
        "Open": close + rng.normal(0, .3, len(dates)),
        "High": close + 1, "Low": close - 1, "Close": close,
        "Volume": rng.integers(1e5, 1e6, len(dates)).astype(float),
    }, index=pd.DatetimeIndex(dates))


class _Raw(dict):
    """Mimics yf.download(group_by='ticker'): raw[ticker] -> OHLCV frame."""


def test_statements_are_insert_or_ignore():
    rows = [{"date": "2026-09-14", "ticker": "AAPL", "market": "US",
             "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 10.0}]
    stmts = daily_bar_statements(rows, now="T")
    assert len(stmts) == 1
    sql, args = stmts[0]
    assert sql.startswith("INSERT OR IGNORE INTO daily_bars"), sql
    assert "REPLACE" not in sql.upper()
    assert args[:len(BAR_COLS)] == ["2026-09-14", "AAPL", "US", 1.0, 2.0, 0.5, 1.5, 10.0]
    assert args[-1] == "T"
    print("  INSERT OR IGNORE pinned; column order == BAR_COLS + created_at")


def test_priceless_rows_are_never_written():
    rows = [
        {"date": "2026-09-14", "ticker": "X", "market": "US", "open": None, "close": 1.0},
        {"date": "2026-09-14", "ticker": "Y", "market": "US", "open": 1.0, "close": None},
        {"date": None, "ticker": "Z", "market": "US", "open": 1.0, "close": 1.0},
        {"date": "2026-09-14", "ticker": "", "market": "US", "open": 1.0, "close": 1.0},
    ]
    assert daily_bar_statements(rows, now="T") == []
    print("  rows without open/close/date/ticker are dropped")


def test_ref_date_is_the_last_closed_session():
    """Before the open the bars belong to the last CLOSED session, not today's."""
    from datetime import datetime, timezone
    import lib.collect_session as CS
    real = CS.datetime
    class Clock(real):
        @classmethod
        def now(cls, tz=None):
            return real(2026, 10, 12, 8, 43, tzinfo=timezone.utc)   # Mon, 04:43 New York
    CS.datetime = Clock
    try:
        assert XS._resolve_ref_date("US", None) == "2026-10-09", XS._resolve_ref_date("US", None)
        assert XS._resolve_ref_date("US", "2026-10-08") == "2026-10-08"
    finally:
        CS.datetime = real
    print("  ok    bars are dated the last closed session, not a session that has not opened")


def _geo(dates, seed):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(dates))))
    return pd.DataFrame({"Open": close * 0.999, "High": close * 1.01, "Low": close * 0.99,
                         "Close": close, "Volume": rng.integers(1e5, 1e6, len(dates)).astype(float)},
                        index=pd.DatetimeIndex(dates))


def test_a_past_ref_date_writes_that_session_not_today():
    """--ref-date for a past session: bars and scores are dated that session. It used
    to write no bars (each name's last bar was later) and to score today's data under
    today's date — on 2026-10-15 a TW run for 10-12 wrote 101 rows dated 10-15."""
    import lib.alerts as A
    import lib.turso_db as TD
    names = [f"T{i}" for i in range(35)]
    d = pd.bdate_range(end="2026-09-14", periods=1300)       # the factors need ~1,010 bars
    raw = pd.concat({t: _geo(d, i) for i, t in enumerate(names + ["^GSPC"])}, axis=1)
    assert XS.bar_rows(raw, names, "^GSPC", "US", "2026-09-10") == [], "the old failure: last bar is 09-14"
    got, saved = {}, {}
    patches = [(XS, "_universe", lambda m: names), (XS, "_fetch", lambda tickers, ix: raw),
               (TD, "upsert_daily_bars", lambda rows: got.setdefault("bars", rows) and len(rows)),
               (TD, "upsert_xsection_scores", lambda rows: got.setdefault("scores", rows)),
               (A, "ensure_tables", lambda: None), (A, "heartbeat", lambda *a, **k: None)]
    for mod, k, v in patches:
        saved[(mod, k)] = getattr(mod, k); setattr(mod, k, v)
    argv = sys.argv
    try:
        sys.argv = ["x", "--market", "US", "--ref-date", "2026-09-10"]
        XS.main()
    finally:
        sys.argv = argv
        for (mod, k), v in saved.items():
            setattr(mod, k, v)
    assert {r["date"] for r in got.get("bars", [])} == {"2026-09-10"} and len(got["bars"]) == 36, got.get("bars", [])[:2]
    assert {r["date"] for r in got.get("scores", [])} == {"2026-09-10"}, {r["date"] for r in got.get("scores", [])}
    full = XS.cut_to(raw, "2026-09-14")
    assert len(full) == len(raw), "a run after the close loses nothing"
    print("  ok    a past --ref-date writes bars and scores for that session; after the close nothing is cut")


def _run_main(argv, raw, names, counts):
    """Run xsection_score.main() on synthetic data; returns (bar dates written, score dates, beats)."""
    import lib.alerts as A
    import lib.turso_db as TD
    bars, scores, beats, saved = [], [], [], {}
    patches = [(XS, "_universe", lambda m: names), (XS, "_fetch", lambda tickers, ix: raw),
               (XS, "_bar_counts", lambda m, ss: {s: counts.get(s, 0) for s in ss}),
               (TD, "upsert_daily_bars", lambda rows: bars.append(sorted({r["date"] for r in rows})) or len(rows)),
               (TD, "upsert_xsection_scores", lambda rows: scores.append(sorted({r["date"] for r in rows}))),
               (A, "ensure_tables", lambda: None),
               (A, "heartbeat", lambda step, market, rows=None, note=None, **k: beats.append((rows, note)))]
    for mod, k, v in patches:
        saved[(mod, k)] = getattr(mod, k); setattr(mod, k, v)
    old = sys.argv
    try:
        sys.argv = ["x"] + argv
        XS.main()
    finally:
        sys.argv = old
        for (mod, k), v in saved.items():
            setattr(mod, k, v)
    return bars, scores, beats


def test_earlier_thin_sessions_are_healed():
    """A session Yahoo had not published at its own run is filled by a later run; a
    complete one is left alone, and the heartbeat says what was healed."""
    names = [f"T{i}" for i in range(35)]
    d = pd.bdate_range(end="2026-09-14", periods=1300)
    raw = pd.concat({t: _geo(d, i) for i, t in enumerate(names + ["^GSPC"])}, axis=1)
    # the three US sessions before 09-10 (09-07 was Labor Day): 09-04, 09-08, 09-09
    bars, scores, beats = _run_main(["--market", "US", "--ref-date", "2026-09-10"], raw, names,
                                    {"2026-09-04": 0, "2026-09-08": 36, "2026-09-09": 3})
    assert bars == [["2026-09-10"], ["2026-09-04"], ["2026-09-09"]], bars
    assert scores == [["2026-09-10"]], scores
    assert beats and beats[-1][0] == 36 * 3 and "healed 2026-09-04 (36), 2026-09-09 (36)" in beats[-1][1], beats
    bars, scores, beats = _run_main(["--market", "US", "--ref-date", "2026-09-10", "--heal-bars-since", "2026-09-01"],
                                    raw, names, {"2026-09-01": 36, "2026-09-02": 36, "2026-09-03": 36,
                                                 "2026-09-08": 36, "2026-09-10": 36})
    assert bars == [["2026-09-04"], ["2026-09-09"]] and scores == [] and beats == [], (bars, scores, beats)
    print("  ok    thin earlier sessions are healed from the same download; --heal-bars-since writes bars only")


def test_bar_rows_strict_ref_date():
    d = pd.bdate_range("2026-09-01", "2026-09-14")
    raw = _Raw()
    raw["FRESH"] = _frame(d)                       # last bar == ref_date
    raw["STALE"] = _frame(d[:-1])                  # last bar one session old
    raw["AHEAD"] = _frame(d.append(pd.DatetimeIndex(["2026-09-15"])))  # mid-session next bar
    raw["^GSPC"] = _frame(d, seed=2)
    raw["EMPTY"] = raw["FRESH"].iloc[0:0]
    rows = XS.bar_rows(raw, ["FRESH", "STALE", "AHEAD", "EMPTY", "MISSING"],
                       "^GSPC", "US", "2026-09-14")
    names = sorted(r["ticker"] for r in rows)
    assert names == ["FRESH", "IDX_GSPC"], names
    fresh = next(r for r in rows if r["ticker"] == "FRESH")
    assert fresh["date"] == "2026-09-14" and fresh["market"] == "US"
    assert abs(fresh["close"] - float(raw["FRESH"]["Close"].iloc[-1])) < 1e-12
    assert abs(fresh["open"] - float(raw["FRESH"]["Open"].iloc[-1])) < 1e-12
    print("  stale, ahead, empty and missing names dropped; index written as IDX_GSPC")


def test_bar_rows_ignore_trailing_nan_bar():
    """yfinance sometimes appends an all-NaN row for today before the close.
    That row must not make a stale name look fresh, and must not be written."""
    d = pd.bdate_range("2026-09-01", "2026-09-14")
    f = _frame(d)
    f.loc[pd.Timestamp("2026-09-14"), ["Open", "Close"]] = np.nan
    raw = _Raw(); raw["N"] = f; raw["^GSPC"] = _frame(d)
    rows = XS.bar_rows(raw, ["N"], "^GSPC", "US", "2026-09-14")
    assert [r["ticker"] for r in rows] == ["IDX_GSPC"]
    print("  trailing NaN bar does not count as today's bar")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} DAILY_BARS TESTS PASS")

"""
Regression test for lib/kr_data.py + the kr_* statement builder in
lib/turso_db.py. Deterministic, synthetic, no network (fetch is injected).

  - EMPTY IS FAILURE: on an XKRX session, an empty or too-thin cross-section
    raises KRXEmptyError after retries; on a non-session fetch_xs returns
    None without calling anything. pykrx swallows errors into empty frames,
    so a collector that treated empty as "no data" would write gaps.
  - INSERT OR IGNORE only; rows missing date/ticker or every key value skipped;
    tickers zero-padded to 6 digits.
  - adjust_factor recovers a 2:1 split from KRX's own daily change: adjusted
    closes are continuous across the split, the last bar's factor is 1.
  - to_yf / from_yf round-trip; pit_universe = top-k by mcap ∪ index members.
"""

import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from lib import kr_data as K  # noqa: E402
from lib.turso_db import kr_statements  # noqa: E402

K.POLITE_SLEEP = 0.0


def _xs(n, family, seed=1):
    rng = np.random.default_rng(seed)
    idx = [f"{i:06d}" for i in range(n)]
    if family == "ohlcv":
        c = rng.uniform(1000, 100000, n)
        return pd.DataFrame({"시가": c, "고가": c * 1.02, "저가": c * 0.98, "종가": c,
                             "거래량": rng.integers(1e3, 1e6, n), "거래대금": c * 1e5, "등락률": rng.normal(0, 1, n)}, index=idx)
    if family == "mcap":
        return pd.DataFrame({"종가": rng.uniform(1e3, 1e5, n), "시가총액": rng.uniform(1e10, 1e14, n),
                             "거래량": rng.integers(1e3, 1e6, n), "거래대금": rng.uniform(1e8, 1e12, n), "상장주식수": rng.integers(1e6, 1e9, n)}, index=idx)
    if family == "fund":
        return pd.DataFrame({"BPS": rng.uniform(100, 1e5, n), "PER": rng.uniform(1, 50, n), "PBR": rng.uniform(.2, 5, n),
                             "EPS": rng.normal(1000, 3000, n), "DIV": rng.uniform(0, 5, n), "DPS": rng.uniform(0, 3000, n)}, index=idx)
    return pd.DataFrame({"종목명": "x", "순매수거래대금": rng.normal(0, 1e9, n)}, index=idx)


def test_empty_is_failure_and_nonsession_is_none():
    calls = []
    def fetch_empty(fam, d, board, inv=None):
        calls.append((fam, d, board, inv)); return pd.DataFrame()
    try:
        K.fetch_xs("ohlcv", "2024-03-15", "KOSPI", fetch=fetch_empty, retries=2, sleep=0)
        assert False, "empty on a session must raise"
    except K.KRXEmptyError:
        pass
    assert len(calls) == 2                                        # retried, then raised
    thin = lambda fam, d, board, inv=None: _xs(50, fam)           # below MIN_ROWS
    try:
        K.fetch_xs("mcap", "2024-03-15", "KOSDAQ", fetch=thin, retries=1, sleep=0)
        assert False
    except K.KRXEmptyError as e:
        assert "50 rows" in str(e)
    calls.clear()
    assert K.fetch_xs("ohlcv", "2024-03-17", "KOSPI", fetch=fetch_empty) is None   # Sunday
    assert calls == []
    print("  empty / thin on a session -> KRXEmptyError after retries; non-session -> None, no call")


def test_normalized_frames_and_flows_join():
    ok = lambda fam, d, board, inv=None: _xs(800 if board == "KOSPI" else 1300, fam)
    for fam, cols in (("ohlcv", K.COLS["ohlcv"].values()), ("mcap", K.COLS["mcap"].values()), ("fund", K.COLS["fund"].values())):
        df = K.fetch_xs(fam, "2024-03-15", "KOSPI", fetch=ok, sleep=0)
        assert set(cols).issubset(df.columns) and {"date", "board"}.issubset(df.columns)
        assert df["date"].iloc[0] == "2024-03-15" and df.index.name == "ticker"
        assert (df.index.str.len() == 6).all()
    fl = K.fetch_xs("flows", "2024-03-15", "KOSDAQ", fetch=ok, sleep=0)
    assert {f"{s}_net" for s in K.INVESTORS} <= set(fl.columns)
    rows = K.rows_for_turso("flows", fl, tickers={"000001", "000002"})
    assert len(rows) == 2 and rows[0]["ticker"] in ("000001", "000002")
    print("  ohlcv/mcap/fund normalized; flows joined over 5 investors; ticker filter works")


def test_statements_insert_or_ignore_and_skips():
    rows = [
        {"date": "2024-03-15", "ticker": "5930", "board": "KOSPI", "open": 1.0, "close": 2.0, "high": 2, "low": 1, "volume": 1, "value_krw": 1, "chg_pct": 0.5},
        {"date": "2024-03-15", "ticker": "000660", "board": "KOSPI", "open": None, "close": None},   # no price -> skipped
        {"date": None, "ticker": "000001", "open": 1.0, "close": 1.0},                             # no date -> skipped
    ]
    st = kr_statements("ohlcv", rows, now="T")
    assert len(st) == 1
    sql, args = st[0]
    assert sql.startswith("INSERT OR IGNORE INTO kr_ohlcv") and "REPLACE" not in sql.upper()
    assert args[1] == "005930" and args[-1] == "T"
    st2 = kr_statements("fund", [{"date": "2024-03-15", "ticker": "000001", "bps": 100.0}], now="T")
    assert len(st2) == 1 and st2[0][0].startswith("INSERT OR IGNORE INTO kr_fundamentals_daily")
    print("  INSERT OR IGNORE pinned; priceless / dateless rows skipped; ticker zero-padded")


def test_adjust_factor_recovers_split():
    idx = pd.bdate_range("2024-01-02", periods=10)
    raw = np.array([100, 102, 101, 103, 104, 52, 53, 51, 54, 55], dtype=float)   # 2:1 split before bar 5
    chg = np.full(10, np.nan)
    chg[1:] = raw[1:] / raw[:-1] - 1
    chg[5] = 52 / (104 / 2) - 1                                                  # KRX reports vs the ADJUSTED prior close
    chg = chg * 100
    close = pd.Series(raw, index=idx)
    f = K.adjust_factor(close, pd.Series(chg, index=idx))
    assert abs(f.iloc[-1] - 1.0) < 1e-12
    assert np.allclose(f.iloc[:5], 0.5) and np.allclose(f.iloc[5:], 1.0)
    adj = close * f
    assert abs(adj.iloc[4] - 52.0) < 1e-9                                        # continuous across the split
    df = K.adjusted_ohlcv(pd.DataFrame({"open": raw, "high": raw, "low": raw, "close": raw, "chg_pct": chg}, index=idx))
    assert abs(df["adj_close"].iloc[0] - 50.0) < 1e-9
    print("  2:1 split recovered from KRX 등락률: factor 0.5 before, 1 after, last bar 1")


def test_mapping_and_pit_universe():
    assert K.to_yf("5930", "KOSPI") == "005930.KS" and K.to_yf("035720", "KOSDAQ") == "035720.KQ"
    assert K.from_yf("005930.KS") == ("005930", "KOSPI") and K.from_yf("35720.kq") == ("035720", "KOSDAQ")
    assert K.from_yf("005930") == ("005930", None)
    mc = pd.DataFrame({"mcap": [5, 4, 3, 2, 1], "board": "KOSPI"}, index=["000001", "000002", "000003", "000004", "000005"])
    u = K.pit_universe(mc, kospi200=["000005"], kosdaq150=["999999"], top_k=2)
    assert u == {"000001", "000002", "000005", "999999"}
    print("  yf <-> KRX mapping round-trips; pit_universe = top-k ∪ index members")


def test_phantom_session_detected():
    """A holiday the calendar does not know: KRX echoes stale prices with zero
    volume everywhere. Real sessions have volume; empty/None are not phantoms."""
    real = _xs(800, "ohlcv")
    assert K.is_phantom_session(K._normalize("ohlcv", real, "20260602", "KOSPI")) is False
    ph = real.copy(); ph["거래량"] = 0
    assert K.is_phantom_session(K._normalize("ohlcv", ph, "20260603", "KOSPI")) is True
    assert K.is_phantom_session(None) is False and K.is_phantom_session(pd.DataFrame()) is False
    print("  phantom session: zero-volume cross-section flagged; real / empty not")


def test_altdata_step_beats_when_it_ran():
    """scripts/kr_altdata_daily.py beats on a session (rows written) and on a day
    with nothing to do, and never after an exception or in a dry run — the step
    never beat before 2026-10-12, so the pager said "NEVER REPORTED" for weeks."""
    import importlib
    import lib.alerts as A
    import lib.turso_db as TD
    sys.path.insert(0, os.path.join(REPO, "scripts"))
    D = importlib.import_module("kr_altdata_daily")
    beats, saved = [], {}

    def patch(mod, **kw):
        for k, v in kw.items():
            saved.setdefault((mod, k), getattr(mod, k, None))   # keep the real one on a second patch
            setattr(mod, k, v)

    class Empty(Exception):
        pass

    def fetch(fam, ref, board):
        if fam == "flows" and board == "KOSDAQ":
            raise Empty("no rows")
        return pd.DataFrame({"x": [1, 2, 3]})

    patch(A, ensure_tables=lambda: None,
          heartbeat=lambda step, market, rows=None, note=None, session=None, **k: beats.append((step, market, rows, session, note)))
    patch(TD, init_db=lambda: None, log_kr_ingest=lambda *a, **k: None, upsert_kr=lambda fam, rows: len(rows))
    patch(K, is_krx_session=lambda d: d != "2026-10-09", is_phantom_session=lambda df: False, fetch_xs=fetch,
          FAMILIES=["ohlcv", "flows"], BOARDS=["KOSPI", "KOSDAQ"], KRXEmptyError=Empty,
          rows_for_turso=lambda fam, df: list(range(len(df))))
    argv = sys.argv
    try:
        sys.argv = ["x", "--ref-date", "2026-10-08"]; D.main()
        assert beats[-1][:4] == ("kr_altdata", "KR", 9, "2026-10-08"), beats
        assert "EMPTY: flows/KOSDAQ" in beats[-1][4], beats[-1]
        sys.argv = ["x", "--ref-date", "2026-10-09"]; D.main()
        assert beats[-1][:3] == ("kr_altdata", "KR", 0) and len(beats) == 2, beats
        sys.argv = ["x", "--ref-date", "2026-10-08", "--dry-run"]; D.main()
        assert len(beats) == 2, "a dry run must not beat"
        patch(K, fetch_xs=lambda *a: (_ for _ in ()).throw(RuntimeError("KRX down")))
        sys.argv = ["x", "--ref-date", "2026-10-08"]; assert D.main() == 0
        assert len(beats) == 2, "a failed run must not beat"
    finally:
        sys.argv = argv
        for (mod, k), v in saved.items():
            setattr(mod, k, v)
    print("  kr_altdata beats on a session and on a holiday; not after a failure or a dry run")


def test_altdata_takes_the_closed_session_and_heals_missing_days():
    """Without --ref-date the step takes the last CLOSED session — not "today" in Seoul,
    which after midnight KST is a session that has not traded (2026-11-02/03 were lost
    that way) — and re-reads the two before it if kr_ingest_log does not show them."""
    import importlib
    import lib.alerts as A
    import lib.turso_db as TD
    sys.path.insert(0, os.path.join(REPO, "scripts"))
    D = importlib.import_module("kr_altdata_daily")
    fetched, beats, saved = [], [], {}

    def patch(mod, **kw):
        for k, v in kw.items():
            saved.setdefault((mod, k), getattr(mod, k, None))
            setattr(mod, k, v)

    def fetch(fam, ref, board):
        fetched.append(ref)
        return pd.DataFrame({"x": [1, 2]})

    patch(A, ensure_tables=lambda: None,
          heartbeat=lambda step, market, rows=None, note=None, session=None, **k: beats.append((rows, session, note)))
    patch(TD, init_db=lambda: None, log_kr_ingest=lambda *a, **k: None, upsert_kr=lambda fam, rows: len(rows))
    patch(K, is_krx_session=lambda d: True, is_phantom_session=lambda df: False, fetch_xs=fetch,
          FAMILIES=["ohlcv"], BOARDS=["KOSPI"], rows_for_turso=lambda fam, df: list(range(len(df))))
    patch(D, closed_session=lambda m: "2026-11-03",
          previous_sessions=lambda m, s, n: ["2026-10-30", "2026-11-02"][-n:],
          _logged_ok=lambda s: s == "2026-10-30")
    argv = sys.argv
    try:
        sys.argv = ["x"]; D.main()
        assert sorted(set(fetched)) == ["2026-11-02", "2026-11-03"], fetched   # 10-30 complete, skipped
        assert beats[-1][0] == 4 and beats[-1][1] == "2026-11-03", beats
        fetched.clear()
        patch(D, _logged_ok=lambda s: True)
        D.main()
        assert fetched == [] and beats[-1][:2] == (0, "2026-11-03"), (fetched, beats)
    finally:
        sys.argv = argv
        for (mod, k), v in saved.items():
            setattr(mod, k, v)
    print("  kr_altdata takes the closed session, heals the two before it, beats when all is complete")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} KR_DATA TESTS PASS")

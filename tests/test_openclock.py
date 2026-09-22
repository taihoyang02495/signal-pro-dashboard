"""
Regression test for research/harness/openclock.py — the open-execution ruler.
Deterministic, synthetic, no network.

What it guards:
  - PARITY: c2c_lag0 reproduces evaluator.fwd_ret to 1e-12 on random rows, so
    every legacy number stays reproducible on the same code path as the new.
  - o2o uses OPEN, not Close (fixture with Open != Close, hand-computed answer),
    and the entry is the bar AFTER the signal date.
  - CAUSALITY: truncating the series after date T changes nothing computed
    at or before T (for horizons that fit).
  - An unfillable open (locked High==Low, Open outside [Low,High], Open<=0, a
    KR bar at the daily limit) is NaN. Open is NEVER forward-filled: a signal
    dated on a holiday maps to the next real bar, never to a fabricated one.
  - open_quality flags a feed that backfills Open with Close.
  - enrich_clock (vectorised) == fwd_ret_clock (row-wise) on random rows,
    including rel_ vs the index and gap0.
"""

import os
import sys
import tempfile

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP = tempfile.mkdtemp(prefix="openclock_test_")
os.environ["SIGNAL_PRO_RESEARCH_DATA"] = _TMP          # before any harness import
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import openclock as OC  # noqa: E402
import evaluator as EV  # noqa: E402

PX = os.path.join(_TMP, "prices_replay")
os.makedirs(PX, exist_ok=True)


def _write(ticker, df):
    df.to_csv(os.path.join(PX, f"{ticker}.csv"))
    OC.clear_cache()
    EV._price_cache.clear()


def _ohlcv(n=300, seed=1, start="2025-01-02"):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.015, n)))
    open_ = close * (1 + rng.normal(0, 0.006, n))          # Open != Close
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.004, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.004, n)))
    vol = rng.integers(1e5, 1e6, n).astype(float)
    return pd.DataFrame({"Open": open_, "High": high, "Low": low,
                         "Close": close, "Volume": vol}, index=idx)


def test_parity_c2c_lag0_with_evaluator():
    df = _ohlcv(seed=3); _write("PAR", df)
    rng = np.random.default_rng(0)
    worst = 0.0
    for _ in range(200):
        pos = int(rng.integers(0, len(df) - 25))
        h = int(rng.choice([1, 5, 10, 20]))
        d = str(df.index[pos].date())
        a = OC.fwd_ret_clock("PAR", d, h, "c2c_lag0")
        b = EV.fwd_ret("PAR", d, h, entry_lag=0)
        assert np.isfinite(a) == np.isfinite(b)
        if np.isfinite(a):
            worst = max(worst, abs(a - b))
        c = OC.fwd_ret_clock("PAR", d, h, "c2c_lag1")
        e = EV.fwd_ret("PAR", d, h, entry_lag=1)
        if np.isfinite(c):
            worst = max(worst, abs(c - e))
    assert worst < 1e-12, worst
    print(f"  c2c_lag0/lag1 reproduce evaluator.fwd_ret (max |diff| {worst:.1e})")


def test_o2o_uses_open_and_next_bar():
    df = _ohlcv(seed=4); _write("OPN", df)
    pos, h = 50, 5
    d = str(df.index[pos].date())
    want = df["Open"].iloc[pos + 1 + h] / df["Open"].iloc[pos + 1] - 1
    got = OC.fwd_ret_clock("OPN", d, h, "o2o")
    assert abs(got - want) < 1e-12
    c2c = OC.fwd_ret_clock("OPN", d, h, "c2c_lag0")
    assert abs(got - c2c) > 1e-6, "o2o must not equal close-to-close on a fixture where Open != Close"
    g = OC.gap0("OPN", d)
    assert abs(g - (df["Open"].iloc[pos + 1] / df["Close"].iloc[pos] - 1)) < 1e-12
    print("  o2o = Open[pos+1] -> Open[pos+1+h]; gap0 = Close[pos] -> Open[pos+1]")


def test_causality_truncation_invariance():
    df = _ohlcv(seed=5); _write("CAU", df)
    d = str(df.index[100].date())
    full = {c: OC.fwd_ret_clock("CAU", d, 5, c) for c in OC.CLOCKS}
    _write("CAU", df.iloc[:120])                   # everything after bar 119 gone
    trunc = {c: OC.fwd_ret_clock("CAU", d, 5, c) for c in OC.CLOCKS}
    for c in OC.CLOCKS:
        assert abs(full[c] - trunc[c]) < 1e-12, c
    _write("CAU", df.iloc[:104])                   # horizon no longer fits -> NaN, not a guess
    assert np.isnan(OC.fwd_ret_clock("CAU", d, 5, "o2o"))
    print("  truncating the future changes nothing; an unfittable horizon is NaN")


def test_unfillable_opens_are_nan_and_never_ffilled():
    df = _ohlcv(seed=6)
    df.loc[df.index[31], ["High", "Low"]] = df["Open"].iloc[31]      # locked bar at pos+1
    df.loc[df.index[41], "Open"] = df["High"].iloc[41] * 1.05        # corrupt: Open > High
    df.loc[df.index[51], "Open"] = 0.0                               # zero open
    _write("BAD", df)
    for pos in (30, 40, 50):
        assert np.isnan(OC.fwd_ret_clock("BAD", str(df.index[pos].date()), 5, "o2o")), pos
        assert np.isfinite(OC.fwd_ret_clock("BAD", str(df.index[pos].date()), 5, "c2c_lag0"))
    # KR limit move: open at +30% vs prior close is unfillable
    kr = _ohlcv(seed=7); kr.loc[kr.index[61], "Open"] = kr["Close"].iloc[60] * 1.30
    kr.loc[kr.index[61], "High"] = kr["Open"].iloc[61] * 1.01
    _write("LIM.KS", kr)
    assert np.isnan(OC.fwd_ret_clock("LIM.KS", str(kr.index[60].date()), 5, "o2o"))
    assert np.isfinite(OC.fwd_ret_clock("LIM.KS", str(kr.index[60].date()), 5, "o2o", market="US"))
    # holiday-dated signal maps to the NEXT real bar; nothing is fabricated
    hol = _ohlcv(seed=8).drop(index=[pd.Timestamp("2025-03-05")], errors="ignore")
    _write("HOL", hol)
    pos = hol.index.searchsorted(pd.Timestamp("2025-03-05"))
    want = hol["Open"].iloc[pos + 1 + 5] / hol["Open"].iloc[pos + 1] - 1
    assert abs(OC.fwd_ret_clock("HOL", "2025-03-05", 5, "o2o") - want) < 1e-12
    assert np.isnan(OC.fwd_ret_clock("HOL", "2027-01-01", 5, "o2o"))   # > 7 days past the end
    print("  locked / corrupt / zero / limit opens -> NaN; holiday signal uses the next real bar")


def test_open_quality_flags_backfilled_opens():
    good = _ohlcv(seed=9)
    q = OC.open_quality(good)
    assert q["bad"] < 0.02, q
    bad = good.copy()
    k = int(len(bad) * 0.3)
    bad.loc[bad.index[:k], "Open"] = bad["Close"].iloc[:k]
    q2 = OC.open_quality(bad)
    assert 0.28 < q2["open_eq_close"] < 0.32 and q2["bad"] >= 0.28, q2
    print(f"  clean feed bad={q['bad']:.3f}; 30% backfilled feed flagged open_eq_close={q2['open_eq_close']:.2f}")


def test_enrich_clock_matches_rowwise():
    idx_df = _ohlcv(seed=10, n=320)
    _write("IDX_GSPC", idx_df)
    frames = {}
    for i in range(6):
        t = f"T{i}"
        frames[t] = _ohlcv(seed=20 + i, n=300 + i)
        _write(t, frames[t])
    rng = np.random.default_rng(1)
    rows = []
    for _ in range(300):
        t = f"T{int(rng.integers(0, 6))}"
        pos = int(rng.integers(0, 290))
        rows.append({"date": str(frames[t].index[pos].date()), "ticker": t, "market": "US"})
    stream = pd.DataFrame(rows)
    for clock in OC.CLOCKS:
        e = OC.enrich_clock(stream, horizons=(5, 10), clock=clock)
        for h in (5, 10):
            for i, r in e.iterrows():
                ref = OC.fwd_ret_clock(r["ticker"], r["date"], h, clock)
                got = r[f"fwd_{h}d"]
                assert (np.isnan(ref) and np.isnan(got)) or abs(ref - got) < 1e-12, (clock, h, i)
                iref = OC.fwd_ret_clock("^GSPC", r["date"], h, clock)
                rel = r[f"rel_{h}d"]
                if np.isfinite(ref) and np.isfinite(iref):
                    assert abs(rel - (ref - iref)) < 1e-12
        if clock == "o2o":
            for i, r in e.iterrows():
                g = OC.gap0(r["ticker"], r["date"])
                assert (np.isnan(g) and np.isnan(r["gap0"])) or abs(g - r["gap0"]) < 1e-12
    print("  enrich_clock == row-wise fwd_ret_clock on 300 random rows x 3 clocks (fwd, rel, gap0)")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} OPENCLOCK TESTS PASS")

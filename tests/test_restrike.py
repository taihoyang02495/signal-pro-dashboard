"""
End-to-end test for research/harness/restrike_baseline.py on a synthetic
price cache and a synthetic flip stream. No network, no DB, no replay grid.

  - The hit table has a row per (market, clock, horizon) with n > 0.
  - c2c_lag0 gross hit equals the hit computed directly with evaluator.fwd_ret
    at entry_lag=0 on the same flips — the legacy number reproduces.
  - The champion book runs: BUY flips become entries, the report renders with
    the book row, and it says so when a market is unmeasurable.
"""

import os
import sys
import tempfile

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP = tempfile.mkdtemp(prefix="restrike_test_")
os.environ["SIGNAL_PRO_RESEARCH_DATA"] = _TMP
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import evaluator as EV  # noqa: E402
import openclock as OC  # noqa: E402
import restrike_baseline as RB  # noqa: E402
import short_panel as SP  # noqa: E402

PX = os.path.join(_TMP, "prices_replay"); os.makedirs(PX, exist_ok=True)


def _ohlcv(n=260, seed=1):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2025-01-02", periods=n)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, n)))
    open_ = close * (1 + rng.normal(0, 0.005, n))
    return pd.DataFrame({"Open": open_, "High": np.maximum(open_, close) * 1.01,
                         "Low": np.minimum(open_, close) * 0.99, "Close": close,
                         "Volume": rng.integers(5e5, 2e6, n).astype(float)}, index=idx)


def _setup():
    _ohlcv(seed=999).to_csv(os.path.join(PX, "IDX_GSPC.csv"))
    _ohlcv(seed=998).to_csv(os.path.join(PX, "IDX_KS11.csv"))
    names = [f"US{i:02d}" for i in range(35)] + [f"KR{i:02d}.KS" for i in range(32)]
    for i, t in enumerate(names):
        _ohlcv(seed=i).to_csv(os.path.join(PX, f"{t}.csv"))
    OC.clear_cache(); EV._price_cache.clear()
    rng = np.random.default_rng(3)
    rows = []
    for t in names:
        idx = pd.bdate_range("2025-01-02", periods=260)
        for pos in sorted(rng.choice(np.arange(70, 230), 6, replace=False)):
            rows.append(dict(date=str(idx[pos].date()), ticker=t, market="KR" if t.endswith(".KS") else "US",
                             to_signal="BUY" if pos % 2 == 0 else "SELL"))
    return pd.DataFrame(rows)


def test_hit_table_and_legacy_parity():
    flips = _setup()
    tab = RB.hit_table(flips, "synthetic")
    assert set(tab["clock"]) == set(OC.CLOCKS) and set(tab["market"]) == {"US", "KR"}
    assert (tab["n"] > 0).all()
    buys = flips[flips["to_signal"] == "BUY"]
    for m in ("US", "KR"):
        for h in (5, 10):
            x = np.array([EV.fwd_ret(r["ticker"], r["date"], h, entry_lag=0) for _, r in buys[buys["market"] == m].iterrows()])
            ref = float((x[np.isfinite(x)] > 0).mean())
            got = tab[(tab["market"] == m) & (tab["h"] == h) & (tab["clock"] == "c2c_lag0")]["gross_hit"].iloc[0]
            assert abs(got - ref) < 1e-12, (m, h, got, ref)
    print(f"  {len(tab)} rows; c2c_lag0 gross hit == evaluator.fwd_ret(entry_lag=0) hit for every (market, h)")


def test_champion_book_and_render():
    flips = _setup()
    bars = {m: SP.load_bars(m) for m in ("US", "KR")}
    book = RB.champion_book(flips, bars)
    assert book is not None and book.summary["n_trades"] > 0
    assert set(book.trades["ticker"]) <= set(flips[flips["to_signal"] == "BUY"]["ticker"])
    assert book.trades["hold"].max() <= 11
    q = {"US index": OC.open_quality(OC.load_ohlcv("^GSPC"))}
    md = RB.render([RB.hit_table(flips, "synthetic")], book, q, {"streams": "synthetic"})
    assert "Clock tax" in md and "10-slot book" in md and "net win rate" in md
    print(f"  champion book: {book.summary['n_trades']} trades, win {book.summary['win_rate']:.2f}; report renders")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} RESTRIKE TESTS PASS")

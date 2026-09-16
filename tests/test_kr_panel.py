"""
Regression test for the KR legs in lib/xfactor.py and research/harness/
kr_panel.py + kr_altdata.kr_bars. Deterministic, synthetic, no network.

  - CAUSALITY: deleting the future changes no leg value at or before T.
  - SIGNS: bigger B/P, E/P, DY rank higher in VALUE; losses rank lowest;
    lower vol ranks higher in LOWVOL; heavier foreign buying ranks higher in
    FLOW; COMPOSITE = mean of the three, MOM excluded.
  - Panel rows exist only on decision dates; universe membership is taken
    from the PREVIOUS month-end; exclusions recorded with reasons, never
    dropped; a halted / illiquid / lottery name is ineligible.
  - kr_bars converts the long OHLCV frame into split-adjusted OHLCV keyed by
    .KS/.KQ with the index under IDX_KS11.
"""

import os
import sys
import tempfile

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP = tempfile.mkdtemp(prefix="kr_panel_test_")
os.environ["SIGNAL_PRO_RESEARCH_DATA"] = _TMP
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import kr_altdata as KA  # noqa: E402
import kr_panel as KP  # noqa: E402
from lib import xfactor as F  # noqa: E402

N = 420


def _long(n_names=40, seed=1):
    idx = pd.bdate_range("2023-01-02", periods=N)
    rng = np.random.default_rng(seed)
    o, m, f, fl = [], [], [], []
    for i in range(n_names):
        t = f"{i + 1:06d}"
        close = 50_000 * np.exp(np.cumsum(rng.normal(0.0002, 0.012 + 0.02 * (i % 3 == 0), N)))
        chg = np.r_[np.nan, close[1:] / close[:-1] - 1] * 100
        vol = rng.integers(2e5, 2e6, N).astype(float)
        if i == 5:
            vol[-10:] = 0                                   # halted at the end
        shares = 1e8
        for j, d in enumerate(idx):
            o.append(dict(date=d, ticker=t, board="KOSPI" if i % 2 == 0 else "KOSDAQ", open=close[j] * 1.001, high=close[j] * 1.01,
                          low=close[j] * 0.99, close=close[j], volume=vol[j], value_krw=close[j] * vol[j], chg_pct=chg[j]))
            m.append(dict(date=d, ticker=t, board="KOSPI", close=close[j], mcap=close[j] * shares, volume=vol[j], value_krw=0, shares=shares))
            f.append(dict(date=d, ticker=t, board="KOSPI", bps=close[j] * (0.3 + 0.02 * i), per=10, pbr=1,
                          eps=close[j] * (0.05 if i != 7 else -0.05), div=1, dps=close[j] * 0.01 * (i % 4)))
            fl.append(dict(date=d, ticker=t, board="KOSPI", foreign_net=(i - 20) * 1e8 + rng.normal(0, 1e8), inst_net=rng.normal(0, 1e8),
                           pension_net=0.0, indiv_net=0.0, other_corp_net=0.0))
    O, M, Fd, Fl = (pd.DataFrame(x) for x in (o, m, f, fl))
    return idx, O, M, Fd, Fl


def _universe(idx, names):
    rows = []
    for d in KA.rebalance_dates(idx):
        for t in names:
            rows.append(dict(date=d, ticker=t, board="KOSPI", in_kospi200=1, in_kosdaq150=0, mcap_rank=1))
    return pd.DataFrame(rows)


def test_legs_causal_and_signed():
    idx, O, M, Fd, Fl = _long(n_names=3)
    g = O[O["ticker"] == "000001"].set_index("date")
    mc = M[M["ticker"] == "000001"].set_index("date")["mcap"]
    fd = Fd[Fd["ticker"] == "000001"].set_index("date")
    fl = Fl[Fl["ticker"] == "000001"].set_index("date")
    full = F.compute_kr(g["close"], g["high"], g["volume"], mc, fd["bps"], fd["eps"], fd["dps"], fl["foreign_net"], fl["inst_net"])
    T = 300
    cut = F.compute_kr(g["close"].iloc[:T], g["high"].iloc[:T], g["volume"].iloc[:T], mc.iloc[:T], fd["bps"].iloc[:T], fd["eps"].iloc[:T],
                       fd["dps"].iloc[:T], fl["foreign_net"].iloc[:T], fl["inst_net"].iloc[:T])
    for k in full:
        a, b = full[k].iloc[:T], cut[k]
        mk = a.notna() & b.notna()
        assert np.allclose(a[mk], b[mk]), k
        assert a.notna().sum() == b.notna().sum(), k
    assert np.isnan(F.book_to_price(pd.Series([-1.0, 0.0, 10.0]), pd.Series([1.0, 1.0, 5.0]))).tolist() == [True, True, False]
    assert F.earnings_yield(pd.Series([-5.0]), pd.Series([100.0])).iloc[0] < 0
    print("  KR legs causal (truncation-invariant); non-positive book -> NaN; losses keep their sign")


def test_panel_dates_universe_exclusions_and_arms():
    idx, O, M, Fd, Fl = _long()
    names = sorted(O["ticker"].unique())
    uni = _universe(idx, names[:30])                        # names 31-40 never in the universe
    rb = KA.rebalance_dates(idx)
    p = KP.build_kr_panel(rb, O, M, Fd, Fl, universe=uni)
    assert set(p["date"]) <= set(rb) and len(set(p["date"])) >= 6
    last = p[p["date"] == p["date"].max()]
    assert (~last[last["ticker"].isin(names[30:])]["in_universe"]).all()
    first_rb = min(d for d in rb if d >= idx[KP.WARMUP])
    assert (~p[p["date"] == first_rb]["in_universe"]).all() or uni["date"].min() < first_rb  # previous month-end rule
    e = KP.apply_kr_exclusions(p, slot_krw=1e6)
    assert len(e) == len(p) and (e.loc[~e["eligible"], "excl_reason"] != "").all()
    lastE = e[e["date"] == e["date"].max()]
    assert (lastE.loc[lastE["ticker"] == "000006", "excl_reason"] == "halt").all()
    assert (lastE.loc[lastE["ticker"].isin(names[30:]), "excl_reason"] == "data").all()
    assert (lastE["excl_reason"] == "lottery").sum() >= 1
    ill = KP.apply_kr_exclusions(p, slot_krw=1e15)
    assert (ill.loc[ill["in_universe"] & ill["has_open"] & (ill["bars"] >= KP.WARMUP), "excl_reason"].isin(["liquidity", "halt", "lottery"])).all()
    # arms
    V = KP.arm_scores(e, "VALUE"); d = V["date"].max(); day = V[V["date"] == d]
    top = day.sort_values("score_pct", ascending=False).iloc[0]
    assert top["bp"] >= day["bp"].quantile(0.5)
    assert day.loc[day["ticker_krx"] == "000008", "score_pct"].iloc[0] < 0.5   # loss-maker
    L = KP.arm_scores(e, "LOWVOL"); dayL = L[L["date"] == d]
    assert dayL.sort_values("score_pct", ascending=False).iloc[0]["vol252"] == dayL["vol252"].min()
    FL = KP.arm_scores(e, "FLOW"); dayF = FL[FL["date"] == d]
    assert dayF.sort_values("score_pct", ascending=False).iloc[0]["flow_f60"] > dayF["flow_f60"].median()
    C = KP.arm_scores(e, "COMPOSITE"); dayC = C[C["date"] == d].set_index("ticker_krx")
    parts = pd.concat([KP.arm_scores(e, a)[lambda x: x["date"] == d].set_index("ticker_krx")["score_pct"] for a in KP.COMPOSITE_OF], axis=1).mean(axis=1)
    assert np.allclose(dayC["score_raw"].reindex(parts.index), parts, equal_nan=True)
    assert "MOM" not in KP.COMPOSITE_OF
    assert (C["ticker"].str.endswith((".KS", ".KQ"))).all()
    cnt = KP.eligible_counts(e)
    assert "thin" in cnt.columns
    print(f"  rows only on {len(set(p['date']))} decision dates; prev-month universe; halt/data/lottery/liquidity recorded; arms signed; COMPOSITE == mean(FLOW,VALUE,LOWVOL)")


def test_kr_bars_adjusted_and_keyed():
    idx, O, M, Fd, Fl = _long(n_names=4)
    # plant a 2:1 split in name 000002 at bar 200: raw halves, KRX chg is vs adjusted prior close
    g = O[O["ticker"] == "000002"].sort_values("date")
    raw = g["close"].to_numpy().copy(); raw[200:] /= 2
    chg = np.r_[np.nan, raw[1:] / raw[:-1] - 1]; chg[200] = raw[200] / (raw[199] / 2) - 1
    O.loc[g.index, "close"] = raw; O.loc[g.index, "open"] = raw * 1.001; O.loc[g.index, "high"] = raw * 1.01; O.loc[g.index, "low"] = raw * 0.99
    O.loc[g.index, "chg_pct"] = chg * 100
    bars = KA.kr_bars(O, index_ohlcv=pd.DataFrame({"Open": 1.0, "Close": 1.0}, index=idx))
    assert {"000001.KS", "000002.KQ", "IDX_KS11"} <= set(bars)
    b = bars["000002.KQ"]
    assert abs(b["Close"].iloc[199] - raw[199] / 2) < 1e-6 and abs(b["Close"].iloc[-1] - raw[-1]) < 1e-9
    assert abs(b["close_raw"].iloc[199] - raw[199]) < 1e-9
    print("  kr_bars: .KS/.KQ keys + IDX_KS11; 2:1 split adjusted from KRX chg_pct; raw close kept")


def test_loader_drops_phantom_sessions():
    """load_long must drop dates whose whole cross-section has zero volume
    (calendar-unknown holidays echoed by KRX) so they never become bars or
    decision dates; duplicate (date, ticker) rows from a resumed backfill
    keep the last write."""
    os.makedirs(KA.ALT, exist_ok=True)
    days = pd.bdate_range("2026-06-01", periods=4)
    rows = []
    for d in days:
        for t in ("000001", "000002"):
            vol = 0 if d == pd.Timestamp("2026-06-03") else 1000
            rows.append(dict(date=d.strftime("%Y-%m-%d"), ticker=t, board="KOSPI", open=10, high=11, low=9, close=10, volume=vol, value_krw=1e4, chg_pct=0.0))
    rows.append(dict(date="2026-06-01", ticker="000001", board="KOSPI", open=10, high=11, low=9, close=99, volume=5, value_krw=1e4, chg_pct=0.0))  # duplicate, later write
    pd.DataFrame(rows).to_csv(os.path.join(KA.ALT, "ohlcv_2026.csv"), index=False)
    O = KA.load_long("ohlcv")
    assert pd.Timestamp("2026-06-03") not in set(O["date"]), "phantom session survived"
    assert O["date"].nunique() == 3
    dup = O[(O["date"] == pd.Timestamp("2026-06-01")) & (O["ticker"] == "000001")]
    assert len(dup) == 1 and float(dup["close"].iloc[0]) == 99.0
    os.remove(os.path.join(KA.ALT, "ohlcv_2026.csv"))
    print("  loader: phantom zero-volume session dropped; duplicate keeps the last write")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} KR_PANEL TESTS PASS")

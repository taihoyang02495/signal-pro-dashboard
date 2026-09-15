"""
kr_panel.py — the monthly KR book's panel: one row per (decision date,
ticker) with the pre-registered legs, exclusions, regime and arm scores, in
the shape portfolio_sim.simulate() consumes.

Decision dates are the last KRX session of each month; rows exist ONLY on
those dates (≈ 100 dates × ≈ 400 names), which keeps the 50-seed RANDOM
distribution and the 200-permutation null cheap.

Arms (research/results/monthly_kr_prereg.md):
  FLOW      mean(rank flow_f20, rank flow_f60, rank flow_i60)
  VALUE     mean(rank bp, rank ep [sign kept], rank dy)
  LOWVOL    rank(−vol252)
  MOM       rank(mom 12-1)                — reported only, never in the composite
  COMPOSITE mean(FLOW, VALUE, LOWVOL) re-ranked  — the primary arm
volume_shock is not a leg (closed by the weekly screen).

Universe: previous month-end's point-in-time set (top-300 by cap ∪ KOSPI200
∪ KOSDAQ150, delisted names included until delisting). Exclusions recorded
as a reason, never dropped: liquidity (slot ≤ 2% of 20d KRW ADV), lottery
(top decile of 21d max daily return), halt (≥ 3 zero-volume days in the
last 21), data (open present, ≥ WARMUP bars). Rail MIN_NAMES_KR = 100.
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)
sys.path.insert(0, REPO)

import exec_costs as XC  # noqa: E402
from lib import kr_data as K  # noqa: E402
from lib import xfactor as F  # noqa: E402

ARMS = ("FLOW", "VALUE", "LOWVOL", "MOM", "COMPOSITE")
LEGS = {
    "FLOW": (("flow_f20", 1), ("flow_f60", 1), ("flow_i60", 1)),
    "VALUE": (("bp", 1), ("ep", 1), ("dy", 1)),
    "LOWVOL": (("vol252", -1),),
    "MOM": (("mom", 1),),
}
COMPOSITE_OF = ("FLOW", "VALUE", "LOWVOL")
WARMUP = 260                 # bars before a name is scoreable (vol252 + slack)
MIN_NAMES_KR = 100
LOTTERY_Q = 0.90
HALT_ZERO_DAYS = 3
SLOT_KRW_DEFAULT = XC.CAPITAL_USD / 25 / XC.FX_TO_USD["KR"]   # ≈ ₩54M per name


def build_kr_panel(dates, ohlcv_long: pd.DataFrame, mcap_long: pd.DataFrame, fund_long: pd.DataFrame,
                   flows_long: pd.DataFrame, universe: pd.DataFrame | None = None,
                   regime: pd.Series | None = None) -> pd.DataFrame:
    """Rows on `dates` only. Inputs are long frames from kr_altdata.load_long."""
    dates = pd.DatetimeIndex(sorted(pd.to_datetime(list(dates))))
    px = ohlcv_long.sort_values(["ticker", "date"])
    mc = mcap_long.set_index(["date", "ticker"]) if len(mcap_long) else None
    fd = fund_long.set_index(["date", "ticker"]) if len(fund_long) else None
    fl = flows_long.set_index(["date", "ticker"]) if len(flows_long) else None
    uni_by_month = None
    if universe is not None and len(universe):
        u = universe.copy(); u["date"] = pd.to_datetime(u["date"])
        uni_by_month = {d: set(g["ticker"]) for d, g in u.groupby("date")}
        uni_dates = pd.DatetimeIndex(sorted(uni_by_month))
    rows = []
    for t, g in px.groupby("ticker"):
        g = g.set_index("date").sort_index()
        if len(g) < WARMUP + 5:
            continue
        adj = K.adjusted_ohlcv(g[["open", "high", "low", "close", "chg_pct"]])
        close, high = adj["adj_close"], adj["adj_high"]
        vol = g["volume"].astype(float)
        def col(src, name):
            if src is None:
                return pd.Series(np.nan, index=g.index)
            try:
                s = src.xs(t, level="ticker")[name]
                return s.reindex(g.index)
            except KeyError:
                return pd.Series(np.nan, index=g.index)
        mcap = col(mc, "mcap")
        f = F.compute_kr(close, high, vol, mcap, col(fd, "bps"), col(fd, "eps"), col(fd, "dps"),
                         col(fl, "foreign_net").fillna(0.0), col(fl, "inst_net").fillna(0.0))
        zero_days = (vol == 0).rolling(21, min_periods=1).sum()
        has_open = np.isfinite(g["open"].to_numpy(float)) & (g["open"].to_numpy(float) > 0)
        sub = pd.DataFrame({k: v for k, v in f.items()}, index=g.index)
        sub["adv_usd"] = f["adv20"] * XC.FX_TO_USD["KR"]
        sub["halt"] = zero_days >= HALT_ZERO_DAYS
        sub["has_open"] = has_open
        sub["bars"] = np.arange(1, len(g) + 1)
        sub = sub.reindex(dates.intersection(sub.index))
        if not len(sub):
            continue
        sub["ticker"] = t
        sub["board"] = g["board"].iloc[-1] if "board" in g else "KOSPI"
        rows.append(sub.reset_index().rename(columns={"index": "date"}))
    if not rows:
        return pd.DataFrame()
    p = pd.concat(rows, ignore_index=True)
    p["date"] = pd.to_datetime(p["date"])
    p["market"] = "KR"
    p["yf"] = [K.to_yf(t, b) for t, b in zip(p["ticker"], p["board"])]
    if uni_by_month is not None:
        def in_uni(d, t):
            prev = uni_dates[uni_dates < d]
            return t in uni_by_month[prev[-1]] if len(prev) else False
        p["in_universe"] = [in_uni(d, t) for d, t in zip(p["date"], p["ticker"])]
    else:
        p["in_universe"] = True
    p["regime"] = p["date"].map(regime).fillna("bull") if regime is not None else "bull"
    return p.sort_values(["date", "ticker"]).reset_index(drop=True)


def apply_kr_exclusions(panel: pd.DataFrame, slot_krw: float = SLOT_KRW_DEFAULT,
                        max_participation: float = XC.MAX_PARTICIPATION,
                        lottery: bool = True) -> pd.DataFrame:
    p = panel.copy()
    reason = np.array([""] * len(p), dtype=object)
    ok = p["in_universe"].to_numpy(bool) & p["has_open"].to_numpy(bool) & (p["bars"].to_numpy() >= WARMUP)
    reason[~ok] = "data"
    liq = np.isfinite(p["adv20"].to_numpy(float)) & (slot_krw <= max_participation * p["adv20"].to_numpy(float))
    reason[ok & ~liq] = "liquidity"; ok &= liq
    halt = p["halt"].to_numpy(bool)
    reason[ok & halt] = "halt"; ok &= ~halt
    if lottery:
        thr = p.groupby("date")["max21"].transform(lambda s: s.quantile(LOTTERY_Q))
        lot = p["max21"].to_numpy(float) >= thr.to_numpy(float)
        reason[ok & lot] = "lottery"; ok &= ~lot
    p["eligible"] = ok
    p["excl_reason"] = reason
    return p


def _rank(p: pd.DataFrame, col: str, sign: int) -> pd.Series:
    return p.groupby("date")[col].transform(lambda s: (sign * s).rank(pct=True, na_option="keep"))


def arm_scores(panel: pd.DataFrame, arm: str) -> pd.DataFrame:
    """Adds score_pct (within-date percentile, higher = buy) and score_z."""
    p = panel.copy()
    if arm == "COMPOSITE":
        parts = [arm_scores(p, a)["score_pct"] for a in COMPOSITE_OF]
        raw = pd.concat(parts, axis=1).mean(axis=1, skipna=True)
    elif arm in LEGS:
        raw = pd.concat([_rank(p, c, s) for c, s in LEGS[arm]], axis=1).mean(axis=1, skipna=True)
    else:
        raise ValueError(f"unknown arm {arm!r}")
    p["score_raw"] = raw
    p["score_pct"] = p.groupby("date")["score_raw"].transform(lambda s: s.rank(pct=True, na_option="keep"))
    p["score_z"] = p.groupby("date")["score_raw"].transform(F.zscore)
    # ticker in the repo's spelling for the simulator
    p["ticker_krx"] = p["ticker"]
    p["ticker"] = p["yf"]
    return p


def eligible_counts(panel: pd.DataFrame) -> pd.DataFrame:
    c = panel[panel["eligible"]].groupby("date").size().rename("n_eligible").reset_index()
    c["thin"] = c["n_eligible"] < MIN_NAMES_KR
    return c


def prescreen(panel: pd.DataFrame, fwd: pd.Series, legs=None) -> pd.DataFrame:
    """Per-decision-date Spearman rank-IC of each leg vs `fwd` (a Series
    indexed like the panel rows, e.g. next-month o2o excess return), with a
    block CI over dates. Sign report only; never feeds the composite."""
    import stats as ST
    from scipy.stats import spearmanr
    legs = legs or [c for a in LEGS.values() for c, _ in a]
    out = []
    p = panel.assign(_fwd=fwd.to_numpy() if hasattr(fwd, "to_numpy") else fwd)
    for leg in legs:
        ics = []
        for d, g in p[p["eligible"]].groupby("date"):
            g = g.dropna(subset=[leg, "_fwd"])
            if len(g) >= 30:
                ics.append(spearmanr(g[leg], g["_fwd"]).correlation)
        ics = np.array([x for x in ics if np.isfinite(x)])
        pt, lo, hi, _ = ST.block_boot_ci(ics, np.mean, block=3, n_boot=1000) if len(ics) >= 6 else (np.nan, np.nan, np.nan, None)
        out.append(dict(leg=leg, n_dates=len(ics), ic=pt, ic_lo=lo, ic_hi=hi))
    return pd.DataFrame(out)

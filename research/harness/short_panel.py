"""
short_panel.py — the weekly screen's panel: one row per (date, ticker) with
the short-horizon primitives, the exclusions, the regime tag, and the arm
scores, in the shape portfolio_sim.simulate() consumes.

Arms (pre-registered in research/results/weekly_screen_prereg.md):
  R    1-week cross-sectional index-adjusted reversal — rank ASCENDING on
       rev5 within (date, market): last week's biggest relative losers on top.
  V    volume shock — rank DESCENDING on volz. Reported, never composited
       with R (loser-on-volume is the PEAD-negative half; see the prereg).
  RV   R restricted to the LOW-turnover half of the cross-section
       (Medhat & Schmeling 2022: low-turnover losers revert, high-turnover
       losers continue). One extra trial, not the headline.

Exclusions (applied to every arm, reported on/off as a sensitivity):
  lottery   top within-market decile of max21 dropped
  liquidity slot notional <= max_participation x adv20 (USD)
  data      Open present on the day and >= WARMUP bars of history

Universe modes (both reported; the delta is the growth-into-universe flatter):
  seed      every name in the price cache (today's seed list, survivors)
  pit_dv60  per date, the top-K names by trailing 60d dollar volume — a
            point-in-time approximation, since market_cap history does not
            exist before 2026-03-13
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
import openclock as OC  # noqa: E402
from costs import INDEX_PROXY  # noqa: E402
from lib import xfactor as F  # noqa: E402

ARMS = ("R", "V", "RV")
WARMUP = 60                 # bars before a name is scoreable (VOL_REF + slack)
MIN_NAMES = 30              # data-sufficiency rail per (date, market)
PIT_TOP_K = {"US": 200, "KR": 100, "TW": 60}
LOTTERY_Q = 0.90
FLAG_MOVE = 0.08            # |1-day move| in the signal week -> flagged (earnings proxy, display only)


def _market_of(t: str) -> str:
    return OC._market_of(t)


def universe(market: str) -> list[str]:
    """Names with a cached price series (survivors — stated, not hidden)."""
    seen = set()
    for d in (OC.P.PRICES_REPLAY, OC.P.PRICES):
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if f.endswith(".csv") and not f.startswith("IDX_"):
                seen.add(f[:-4])
    return sorted(t for t in seen if _market_of(t) == market)


def load_bars(market: str, tickers: list[str] | None = None) -> dict:
    """{ticker: OHLCV} for the market plus its index under the IDX_ key."""
    out = {}
    for t in (tickers if tickers is not None else universe(market)):
        df = OC.load_ohlcv(t)
        if df is not None and {"Open", "Close", "Volume"}.issubset(df.columns):
            out[t] = df
    ix = OC.load_ohlcv(INDEX_PROXY[market])
    if ix is None:
        raise SystemExit(f"short_panel: no index cache for {INDEX_PROXY[market]}")
    out[INDEX_PROXY[market].replace("^", "IDX_")] = ix
    return out


def regime_for(market: str) -> pd.Series | None:
    try:
        import regime_tag as RT
        return RT.regime_series(market)
    except Exception:
        return None


def build_short_panel(market: str, bars: dict | None = None,
                      start: str | None = None, end: str | None = None,
                      tickers: list[str] | None = None,
                      formation: str = "close") -> pd.DataFrame:
    """Long panel: date|ticker|market|rev5|volz|turn20|max21|adv_usd|sigma20|
    dv60|has_open|flagged|regime. No scores yet — see arm_scores().

    formation="mid" computes rev5 on (High+Low)/2 instead of Close — the
    microstructure control: if the reversal edge vanishes when the formation
    return is measured on midpoints, it was closing-print / bid-ask bounce
    (Conrad-Gultekin-Kaul 1997), not a tradeable effect."""
    bars = bars if bars is not None else load_bars(market, tickers)
    ixk = INDEX_PROXY[market].replace("^", "IDX_")
    ix = bars[ixk]["Close"]
    reg = regime_for(market)
    fx = XC.FX_TO_USD[market]
    frames = []
    for t, df in bars.items():
        if t == ixk or _market_of(t) != market:
            continue
        if len(df) < WARMUP + 5:
            continue
        ixa = ix.reindex(df.index)               # index aligned to the name's bars; NO ffill
        f = F.compute_short(df["Close"], df["Volume"], ixa)
        if formation == "mid" and {"High", "Low"}.issubset(df.columns):
            mid = (df["High"].astype(float) + df["Low"].astype(float)) / 2.0
            f["rev5"] = F.st_reversal(mid, ixa)
        dv60 = F.dollar_volume(df["Close"], df["Volume"])
        r1 = df["Close"].pct_change().abs()
        sub = pd.DataFrame({
            "date": df.index, "ticker": t, "market": market,
            "rev5": f["rev5"].to_numpy(), "volz": f["volz"].to_numpy(),
            "turn20": f["turn20"].to_numpy(), "max21": f["max21"].to_numpy(),
            "adv_usd": (f["adv20"] * fx).to_numpy(), "sigma20": f["sigma20"].to_numpy(),
            "dv60": dv60.to_numpy(),
            "has_open": np.isfinite(df["Open"].to_numpy(float)) & (df["Open"].to_numpy(float) > 0),
            "flagged": (r1.rolling(F.REV_N).max() > FLAG_MOVE).to_numpy(),
        })
        sub = sub.iloc[WARMUP:]
        frames.append(sub)
    if not frames:
        return pd.DataFrame()
    p = pd.concat(frames, ignore_index=True)
    p["date"] = pd.to_datetime(p["date"]).dt.normalize()
    if start:
        p = p[p["date"] >= pd.Timestamp(start)]
    if end:
        p = p[p["date"] <= pd.Timestamp(end)]
    if reg is not None:
        p["regime"] = p["date"].map(reg).fillna("bull")
    else:
        p["regime"] = "bull"
    return p.sort_values(["date", "ticker"]).reset_index(drop=True)


# ── universe modes & exclusions ───────────────────────────────────────────────

def point_in_time_universe(panel: pd.DataFrame, top_k: dict = PIT_TOP_K) -> pd.DataFrame:
    """Keep, per (date, market), the top-K names by trailing dv60."""
    p = panel.copy()
    rank = p.groupby(["date", "market"])["dv60"].rank(ascending=False, method="first")
    k = p["market"].map(top_k)
    return p[rank <= k].reset_index(drop=True)


def apply_exclusions(panel: pd.DataFrame, lottery: bool = True, liquidity: bool = True,
                     max_participation: float = XC.MAX_PARTICIPATION,
                     slot_usd: float = XC.SLOT_USD) -> pd.DataFrame:
    """Adds `eligible` (bool) and `excl_reason`. Nothing is dropped, so the
    sim sees every name for exits and the report can count exclusions."""
    p = panel.copy()
    reason = np.array([""] * len(p), dtype=object)
    ok = p["has_open"].to_numpy(bool) & np.isfinite(p["rev5"].to_numpy(float))
    reason[~ok] = "data"
    if liquidity:
        liq = np.isfinite(p["adv_usd"].to_numpy(float)) & (slot_usd <= max_participation * p["adv_usd"].to_numpy(float))
        reason[ok & ~liq] = "liquidity"
        ok &= liq
    if lottery:
        thr = p.groupby(["date", "market"])["max21"].transform(lambda s: s.quantile(LOTTERY_Q))
        lot = p["max21"].to_numpy(float) >= thr.to_numpy(float)
        reason[ok & lot] = "lottery"
        ok &= ~lot
    p["eligible"] = ok
    p["excl_reason"] = reason
    return p


# ── arms ──────────────────────────────────────────────────────────────────────

def arm_scores(panel: pd.DataFrame, arm: str) -> pd.DataFrame:
    """Adds score_pct (within-(date, market) percentile, higher = better
    candidate) and score_z for the requested arm. RV leaves the high-turnover
    half NaN so it can never be bought."""
    p = panel.copy()
    g = p.groupby(["date", "market"], sort=False)
    if arm == "R":
        raw = -p["rev5"]
    elif arm == "V":
        raw = p["volz"]
    elif arm == "RV":
        med = g["turn20"].transform("median")
        raw = (-p["rev5"]).where(p["turn20"] <= med)
    else:
        raise ValueError(f"unknown arm {arm!r}; expected one of {ARMS}")
    p["score_raw"] = raw
    p["score_pct"] = p.groupby(["date", "market"], sort=False)["score_raw"].transform(F.pct_rank)
    p["score_z"] = p.groupby(["date", "market"], sort=False)["score_raw"].transform(F.zscore)
    return p


def eligible_counts(panel: pd.DataFrame) -> pd.DataFrame:
    """Per (date, market): eligible names. The rail is MIN_NAMES; dates below
    it are counted and reported, never padded."""
    c = panel[panel["eligible"]].groupby(["date", "market"]).size().rename("n_eligible").reset_index()
    c["thin"] = c["n_eligible"] < MIN_NAMES
    return c

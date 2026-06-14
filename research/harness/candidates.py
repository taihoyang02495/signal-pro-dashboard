"""
S13+ candidate strategies (research prototypes) — curated, orthogonal to the 12.

Each candidate is `sNN(df, bear=None) -> dict` with:
  buy, sell : bool Series (engine-style, series-based)
  stop      : float|None   entry-relative stop (e.g. -0.07) — research state machine
  max_hold  : int|None     time-boxed exit in trading days

Indicators reuse the PRODUCTION engine helpers (ema/rsi/bollinger/sma/realized_vol)
imported from lib.signal_pro, so the math is identical (zero drift); only the NEW
bits (Donchian extremes, roc3, turn-of-month, gap) are added here.

The 12 existing strategies ALL gate on Cl>e200 (uptrend) — these candidates either
do NOT (Gap-1 bear, Gap-2 breakout) or use a different mechanism/timeframe.
Cross-sectional candidates (S21/S22) live in xsection.py (they need the panel).
`bear` (optional) = bool Series, True where the market index < its 200d SMA.
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)  # import the production engine helpers

from lib.signal_pro import bollinger, ema, realized_vol, rsi, sma  # noqa: E402


def indicators(df: pd.DataFrame) -> dict:
    Cl, Hi, Lo, Op, Vo = (df["Close"], df["High"], df["Low"], df["Open"], df["Volume"].astype(float))
    bb_lo, bb_mid, bb_hi = bollinger(Cl, 20, 2)
    I = dict(Cl=Cl, Hi=Hi, Lo=Lo, Op=Op, Vo=Vo,
             e20=ema(Cl, 20), e50=ema(Cl, 50), e200=ema(Cl, 200),
             r14=rsi(Cl, 14), bb_lo=bb_lo, bb_mid=bb_mid, bb_hi=bb_hi,
             va20=sma(Vo, 20), rvol_20=realized_vol(Cl, 20), rvol_60=realized_vol(Cl, 60),
             roc63=Cl.pct_change(63) * 100, roc3=Cl.pct_change(3) * 100,
             hi55=Hi.rolling(55).max().shift(1), lo20=Lo.rolling(20).min().shift(1),
             min60=Cl.rolling(60).min().shift(1))
    # rolling 252d quantiles of rvol_20 (low/high vol regime)
    I["rvolq30"] = I["rvol_20"].rolling(252).quantile(0.30)
    I["rvolq70"] = I["rvol_20"].rolling(252).quantile(0.70)
    I["roc3q10"] = I["roc3"].rolling(252).quantile(0.10)
    # turn-of-month flag: last trading day of month .. first 3 of next
    idx = df.index
    tom = pd.Series(False, index=idx)
    ym = idx.to_period("M")
    last_of_month = pd.Series(idx, index=idx).groupby(ym).transform("max") == pd.Series(idx, index=idx)
    # rank within month (1-based) to catch first 3
    rank_in_month = pd.Series(idx, index=idx).groupby(ym).cumcount() + 1
    tom = last_of_month | (rank_in_month <= 3)
    I["tom"] = pd.Series(tom.to_numpy(), index=idx)
    return I


def _empty(df):
    return pd.Series(False, index=df.index)


# ── Gap 1 — regime-agnostic / bear (NO Cl>e200 gate) ──
def s13(df, bear=None):  # downtrend mean-reversion (deep oversold bounce, bear-permitted)
    I = indicators(df)
    buy = (I["Cl"] < I["bb_lo"]) & (I["r14"] < 25) & (I["Cl"] > I["min60"]) & (I["rvol_20"] < 2.0 * I["rvol_60"])
    sell = (I["Cl"] > I["bb_mid"]) | (I["r14"] > 55)
    return {"buy": buy.fillna(False), "sell": sell.fillna(False), "stop": -0.07, "max_hold": 20}


def s14(df, bear=None):  # bear-regime relief rally (entry REQUIRES index<sma200)
    I = indicators(df)
    b = bear.reindex(df.index).fillna(False) if bear is not None else _empty(df)
    cross_up = (I["Cl"] > I["e20"]) & (I["Cl"].shift(1) <= I["e20"].shift(1))
    buy = b & cross_up & I["r14"].between(40, 60)
    sell = (I["Cl"] < I["e20"])
    return {"buy": buy.fillna(False), "sell": sell.fillna(False), "stop": -0.07, "max_hold": 15}


def s15(df, bear=None):  # defensive low-volatility trend (vol regime + e50, NOT e200)
    I = indicators(df)
    buy = (I["rvol_20"] < I["rvolq30"]) & (I["roc63"] > -5) & (I["Cl"] > I["e50"])
    sell = (I["rvol_20"] > I["rvolq70"]) | (I["roc63"] < -10)
    return {"buy": buy.fillna(False), "sell": sell.fillna(False), "stop": None, "max_hold": None}


# ── Gap 2 — new mechanisms ──
def s16(df, bear=None):  # Donchian / Turtle 55d-high breakout, 20d-low trailing stop
    I = indicators(df)
    buy = (I["Cl"] > I["hi55"]) & (I["Vo"] > 1.3 * I["va20"])
    sell = (I["Cl"] < I["lo20"])
    return {"buy": buy.fillna(False), "sell": sell.fillna(False), "stop": None, "max_hold": None}


def s17(df, bear=None):  # 3-day short-term reversal (time-boxed)
    I = indicators(df)
    buy = (I["roc3"] < I["roc3q10"]) & (I["Cl"] > I["e200"])
    sell = (I["roc3"] > 0)
    return {"buy": buy.fillna(False), "sell": sell.fillna(False), "stop": None, "max_hold": 5}


def s18(df, bear=None):  # overnight gap continuation (only candidate using Open)
    I = indicators(df)
    buy = (I["Op"] > I["Cl"].shift(1) * 1.02) & (I["Cl"] > I["Op"]) & (I["Vo"] > 1.5 * I["va20"]) & (I["Cl"] > I["e50"])
    sell = _empty(df)  # exit purely by stop / max_hold
    return {"buy": buy.fillna(False), "sell": sell, "stop": -0.05, "max_hold": 3}


# ── Gap 3 — seasonality ──
def s19(df, bear=None):  # turn-of-month (date predicate + light trend filter)
    I = indicators(df)
    buy = I["tom"] & (I["Cl"] > I["e50"])
    sell = ~I["tom"]
    return {"buy": buy.fillna(False), "sell": sell.fillna(False), "stop": None, "max_hold": 5}


def s20(df, bear=None):  # earnings-drift PROXY (vol+range spike up) — low priority
    I = indicators(df)
    spike = (I["Vo"] > 3 * I["va20"]) & ((I["Cl"] / I["Cl"].shift(1) - 1).abs() > 0.05) & (I["Cl"] > I["Op"])
    buy = spike.shift(1).fillna(False)  # buy the day AFTER the spike
    sell = _empty(df)
    return {"buy": buy, "sell": sell, "stop": -0.05, "max_hold": 10}


PER_TICKER = {"S13": s13, "S14": s14, "S15": s15, "S16": s16,
              "S17": s17, "S18": s18, "S19": s19, "S20": s20}

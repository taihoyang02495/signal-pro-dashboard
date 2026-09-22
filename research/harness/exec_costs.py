"""
exec_costs.py — execution costs for a $1M / 10-slot book filled at the open.

A NEW module rather than an extension of research/harness/costs.py, because
costs.py is hashed into the research.yml price-cache key (research.yml:122):
editing it would silently refetch ~500 symbols and move the TEST window's end
date — a change of ruler nobody asked for.

Everything here is pre-registered. None of it is fitted to this data:

  CAPITAL_USD      1,000,000 — ONE figure for the whole book (the user's
                   "$1M+ / 10억+"), not per market. Slot notional follows.
  N_SLOTS          10 (the user's "<= 10 names")
  FX_TO_USD        fixed conversion used ONLY for the liquidity floor and slot
                   sizing; P&L stays in local currency
  MAX_PARTICIPATION 0.02 — position <= 2% of 20-day dollar ADV. Reported at
                   1% and 0.5% too, because the OPENING AUCTION's volume is a
                   fraction of the day's and cannot be measured from daily bars
  HALF_SPREAD      per side, bp, conservative large-cap defaults
  IMPACT_K         0.5 on the square-root law (Almgren, Thum, Hauptmann & Li
                   2005 report ~0.31 for the temporary term; 0.5 is a
                   deliberate conservative rounding). Sensitivity at x2 / x4.

Commission + tax are taken from costs.ROUND_TRIP_COST and charged as RT/2 per
side, exactly as exit_bakeoff.position_pnl does, so one in-and-out pays one
round trip. (KR/TW tax is sell-side only; the symmetric split is the same over
a round trip and is what every other module in this repo does.)
"""

from __future__ import annotations

import os
import sys

import numpy as np

HARNESS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HARNESS)

from costs import ROUND_TRIP_COST  # noqa: E402

CAPITAL_USD = 1_000_000.0
N_SLOTS = 10
SLOT_USD = CAPITAL_USD / N_SLOTS

FX_TO_USD = {"US": 1.0, "KR": 1.0 / 1350.0, "TW": 1.0 / 32.0}

ADV_WINDOW = 20
MAX_PARTICIPATION = 0.02
HALF_SPREAD = {"US": 0.00025, "KR": 0.00075, "TW": 0.00100}   # per side
IMPACT_K = 0.5

INVERSE_ETF = {"US": "SH", "KR": "114800.KS", "TW": "00632R.TW"}   # -1x only


def slot_notional_local(market: str, capital_usd: float = CAPITAL_USD,
                        n_slots: int = N_SLOTS) -> float:
    """Per-slot notional in the market's own currency."""
    return (capital_usd / n_slots) / FX_TO_USD[market]


def per_side_commission(market: str) -> float:
    return ROUND_TRIP_COST[market] / 2.0


def slippage_side(notional_usd: float, adv_usd: float, sigma_daily: float,
                  market: str, k: float = IMPACT_K, mult: float = 1.0) -> float:
    """Per-side slippage as a fraction: half-spread + k * sigma * sqrt(participation).

    mult scales the whole term (x2 / x4 sensitivity rows). NaN inputs -> NaN,
    so an unknown ADV can never be charged as free.
    """
    if not (np.isfinite(notional_usd) and np.isfinite(adv_usd) and np.isfinite(sigma_daily)):
        return np.nan
    if adv_usd <= 0 or notional_usd < 0 or sigma_daily < 0:
        return np.nan
    part = notional_usd / adv_usd
    return float(mult * (HALF_SPREAD[market] + k * sigma_daily * np.sqrt(part)))


def liquidity_ok(notional_usd: float, adv_usd: float,
                 max_participation: float = MAX_PARTICIPATION) -> bool:
    if not (np.isfinite(notional_usd) and np.isfinite(adv_usd)) or adv_usd <= 0:
        return False
    return bool(notional_usd <= max_participation * adv_usd)


def round_trip_cost(market: str, notional_usd: float, adv_usd: float,
                    sigma_daily: float, mult: float = 1.0) -> float:
    """Commission+tax round trip plus slippage on both sides, as a fraction."""
    s = slippage_side(notional_usd, adv_usd, sigma_daily, market, mult=mult)
    if not np.isfinite(s):
        return np.nan
    return float(ROUND_TRIP_COST[market] + 2.0 * s)


def entry_fill(open_px: float, slip: float) -> float:
    """Buy at open, paying slippage: fill = open * (1 + slip)."""
    return float(open_px * (1.0 + slip))


def exit_fill(open_px: float, slip: float) -> float:
    """Sell at open, paying slippage: fill = open * (1 - slip)."""
    return float(open_px * (1.0 - slip))

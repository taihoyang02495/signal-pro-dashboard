"""
exits.py — exit-rule arms for the Stage 2 diversification study.

The gap this closes
-------------------
ELEVEN of the twelve production strategies exit on the same condition,
`r14 > 78` (only S5 does not). research/methods/BRIEFS.md B11 names this "a
structural single point of failure" and queues an ATR/trailing-exit study as
"the first post-cutover experiment" — which was never run. Every strategy
carrying the same exit means their failures are correlated precisely when
diversification is supposed to help, and nobody has measured whether that exit
earns its place at all.

BUY RULES ARE HELD COMPLETELY FIXED across every arm. Only the exit varies, so
any difference is attributable to the exit and nothing else.

Arms
----
  E0_production  unchanged sell rule                            (baseline)
  E1_no_rsi      the sell rule with the (r14 > 78) term REMOVED
  E2_chandelier  trailing stop ONLY, no rule-based sell
  E3_replace     E1's sell OR the trailing stop (swap RSI for trailing)
  E4_union       production sell OR the trailing stop

E1 is the cheapest and most informative arm, and it is the one nobody has run:
it answers "does the shared RSI exit help AT ALL, or is it just correlated
failure?" If E1 beats E0, the exit is actively costing money. If E1 is WORSE,
the exit is load-bearing, the "single point of failure" framing was wrong, and
that is a genuinely valuable negative result. Either way the study pays for
itself before any trailing stop is considered.

k=3 / ATR(22) are Le Beau's published Chandelier defaults, NOT fitted here.
exit_bakeoff.py reports k in {2.5, 3, 3.5} as robustness only, never to select.

DEPENDS ON STAGE 0: a trailing stop's primary effect is reducing drawdown, and
under the shipped v1 score() a smaller drawdown LOWERS the score. Run on the
unfixed engine, this study returns exactly the wrong verdict.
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

import ta  # noqa: E402

from lib.signal_pro import (  # noqa: E402
    bollinger,
    ema,
    macd_lines,
    realized_vol,
    realized_vol_percentile,
    rsi,
    sma,
)

CHANDELIER_K = 3.0
CHANDELIER_ATR_N = 22
RSI_EXIT = 78.0

ARM_NAMES = ("E0_production", "E1_no_rsi", "E2_chandelier",
             "E3_replace", "E4_union")


def indicators(df: pd.DataFrame) -> dict:
    """Every indicator the 12 production strategies use, computed once.

    Imported from lib.signal_pro (not reimplemented) so the math cannot drift
    from production — the same convention candidates.py uses.
    """
    Cl, Hi, Lo = df["Close"], df["High"], df["Low"]
    Vo = df["Volume"].astype(float)
    mac, mac_sig, _ = macd_lines(Cl)
    bb_lo, bb_mid, bb_hi = bollinger(Cl, 20, 2)
    adx_i = ta.trend.ADXIndicator(Hi, Lo, Cl, window=14, fillna=False)
    obv = ta.volume.OnBalanceVolumeIndicator(Cl, Vo).on_balance_volume()
    srsi = ta.momentum.StochRSIIndicator(Cl, window=14, smooth1=3, smooth2=3)
    return {
        "Cl": Cl, "Hi": Hi, "Lo": Lo, "Vo": Vo,
        "e20": ema(Cl, 20), "e50": ema(Cl, 50), "e200": ema(Cl, 200),
        "r14": rsi(Cl, 14), "mac": mac, "mac_sig": mac_sig,
        "bb_lo": bb_lo, "bb_mid": bb_mid, "bb_hi": bb_hi,
        "va20": sma(Vo, 20), "adx": adx_i.adx(),
        "obv": obv, "obv_e20": ema(obv, 20),
        "wr": ta.momentum.WilliamsRIndicator(Hi, Lo, Cl, lbp=14).williams_r(),
        "sk": srsi.stochrsi_k() * 100, "sd": srsi.stochrsi_d() * 100,
        "roc21": ta.momentum.ROCIndicator(Cl, window=21).roc(),
        "roc63": ta.momentum.ROCIndicator(Cl, window=63).roc(),
        "roc_12_1": (Cl.shift(21) / Cl.shift(252) - 1) * 100,
        "rvol_20": realized_vol(Cl, 20), "rvol_60": realized_vol(Cl, 60),
        "rvol_pct": realized_vol_percentile(Cl, 21, 252),
        "vol_e10": ema(Vo, 10), "vol_e20": ema(Vo, 20),
    }


def _rules(I: dict, sname: str) -> tuple[pd.Series, pd.Series, pd.Series]:
    """(buy, sell_without_rsi_term, rsi_exit_term) for one production strategy.

    Splitting the sell rule into its non-RSI part and the shared `r14 > 78`
    term is the whole point: E1 drops the term, everything else keeps it.
    Transcribed from lib/signal_pro.py's strategy block.
    """
    Cl, Vo = I["Cl"], I["Vo"]
    e20, e50, e200 = I["e20"], I["e50"], I["e200"]
    r14, adx, mac, mac_sig = I["r14"], I["adx"], I["mac"], I["mac_sig"]
    bb_lo, bb_mid, bb_hi = I["bb_lo"], I["bb_mid"], I["bb_hi"]
    va20, obv, obv_e20 = I["va20"], I["obv"], I["obv_e20"]
    wr, sk, sd = I["wr"], I["sk"], I["sd"]
    roc21, roc63, roc_12_1 = I["roc21"], I["roc63"], I["roc_12_1"]
    rvol_20, rvol_60, rvol_pct = I["rvol_20"], I["rvol_60"], I["rvol_pct"]

    rsi_exit = r14 > RSI_EXIT
    x_up = (e20 > e50) & (e20.shift(1) <= e50.shift(1))
    x_dn = (e20 < e50) & (e20.shift(1) >= e50.shift(1))
    m_up = (mac > mac_sig) & (mac.shift(1) <= mac_sig.shift(1))
    m_dn = (mac < mac_sig) & (mac.shift(1) >= mac_sig.shift(1))

    if sname == "S1":
        return (x_up & (adx > 25) & (Cl > e200) & (r14 < 65),
                x_dn | (adx < 18), rsi_exit)
    if sname == "S2":
        return ((roc_12_1 > 0) & (roc63 > roc21) & (Cl > e200) & (r14 < 65),
                (roc_12_1 < 0) | (e50 < e200), rsi_exit)
    if sname == "S3":
        return (((e20 > e50) & (e50 > e200)
                 & (Cl > e20) & (Cl.shift(1) <= e20.shift(1))
                 & (Vo >= 1.2 * va20) & r14.between(38, 65)),
                (e20 < e50), rsi_exit)
    if sname == "S4":
        return ((Cl < bb_lo) & (r14 < 35) & (Cl > e200),
                ((Cl > bb_hi) & (r14 > 65)), rsi_exit)
    if sname == "S5":
        # S5 is the one strategy WITHOUT the shared RSI exit — its rsi term is
        # empty, so E0 and E1 coincide for it. Kept in the study as a natural
        # control rather than dropped.
        return (((wr > -80) & (wr.shift(1) <= -80)
                 & (sk > sd) & (sk.shift(1) <= sd.shift(1)) & (sk < 25)
                 & (Cl > e200) & (adx > 15)),
                (((wr > -20) & (r14 > 65))
                 | ((sk < sd) & (sk.shift(1) >= sd.shift(1)) & (sk > 80))),
                pd.Series(False, index=Cl.index))
    if sname == "S6":
        dev = (Cl - e200) / e200
        return (((dev < -0.08) & (dev > -0.30)
                 & (r14 > r14.shift(5)) & (Cl < Cl.shift(5)) & (e50 > e200)),
                (Cl > e200 * 1.10) | (e50 < e200), rsi_exit)
    if sname == "S7":
        return ((obv > obv_e20) & (obv >= obv.rolling(20).max())
                & m_up & (Cl > e200) & (r14 < 65),
                ((obv < obv_e20) & m_dn), rsi_exit)
    if sname == "S8":
        return (((Vo >= 2.0 * va20) & (Cl > Cl.rolling(20).max().shift(1))
                 & (e20 > e50) & (e50 > e200) & r14.between(45, 70)),
                ((Cl < e20) & (Vo >= 1.5 * va20)), rsi_exit)
    if sname == "S9":
        trending, ranging = adx > 25, adx < 20
        return ((trending & (e20 > e50) & (mac > mac_sig) & (r14 < 65) & (Cl > e200))
                | (ranging & (r14 < 35) & (Cl < bb_lo) & (Cl > e200)),
                (trending & ((e20 < e50) | (adx < 18)))
                | (ranging & ((r14 > 68) | (Cl > bb_hi)))
                | (Cl < e200 * 0.92), rsi_exit)
    if sname == "S10":
        return (((mac > mac_sig) & r14.between(35, 60) & (Cl > bb_mid)
                 & (Vo >= 1.2 * va20) & (Cl > e200)),
                (m_dn & (r14 > 65)), rsi_exit)
    if sname == "S11":
        return (((roc63 > 0) & (rvol_20 < 1.5 * rvol_60)
                 & (I["vol_e10"] > I["vol_e20"]) & (Cl > e200) & (r14 < 65)),
                (roc63 < 0) | (rvol_20 > 2.0 * rvol_60), rsi_exit)
    if sname == "S12":
        return (((roc_12_1 > 0) & (rvol_pct < 0.50)
                 & (roc21 > 0) & (roc21.shift(1) <= 0) & (Cl > e200)),
                (roc_12_1 < 0) | (rvol_pct > 0.90), rsi_exit)
    raise KeyError(sname)


def strategy_signals(df: pd.DataFrame, sname: str, arm: str,
                     I: dict | None = None,
                     k: float = CHANDELIER_K) -> dict:
    """Signals for one (strategy, exit-arm) pair.

    Returns the candidates.py contract: {buy, sell, stop, max_hold, trail_atr}.
    `buy` is identical across arms by construction.
    """
    if arm not in ARM_NAMES:
        raise KeyError(arm)
    I = I or indicators(df)
    buy, sell_norsi, rsi_exit = _rules(I, sname)
    buy = buy.fillna(False)
    sell_norsi = sell_norsi.fillna(False)
    rsi_exit = rsi_exit.fillna(False)

    if arm == "E0_production":
        sell, trail = sell_norsi | rsi_exit, None
    elif arm == "E1_no_rsi":
        sell, trail = sell_norsi, None
    elif arm == "E2_chandelier":
        sell, trail = pd.Series(False, index=df.index), k
    elif arm == "E3_replace":
        sell, trail = sell_norsi, k
    else:  # E4_union
        sell, trail = sell_norsi | rsi_exit, k

    return {"buy": buy, "sell": sell, "stop": None, "max_hold": None,
            "trail_atr": trail, "atr_n": CHANDELIER_ATR_N}

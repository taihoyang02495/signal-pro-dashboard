"""
trend_state.py — the dashboard's technical display (v3, TY 2026-12-08).

Display and review warnings only: never a score, rank, weight or entry rule
(research/results/technical_v3_A1_results.md, G1 and the owner decision).

From daily adjusted closes (simple moving averages, as validated in G1):
  above120   close >= SMA120
  align      "up"   SMA20 >= SMA120  (정배열)
             "down" SMA20 <  SMA120  (역배열)
  state      up   + above  -> "uptrend"      추세 유지   (green)
             up   + below  -> "short_break"  단기 이탈   (yellow)
             down + above  -> "rebound"      반등 시도   (gray)
             down + below  -> "weak"         추세 약화·검토 (red)
  *_since    the session the current value began (so "days in state" and the
             "new" tag (< NEW_SESSIONS) need no history table)
  mom12_1    close 21 sessions ago / close 252 sessions ago - 1 (percentile is
             taken across the market at read time)
SMA50 / SMA200 are stored beside them only for the monthly comparison with the
pre-registered pick (MA200, 50/200); they are not displayed.
"""
from __future__ import annotations

import math

import pandas as pd

STATES = {
    "uptrend": "추세 유지",
    "short_break": "단기 이탈",
    "rebound": "반등 시도",
    "weak": "추세 약화 · 검토",
}
NEW_SESSIONS = 5
MIN_SESSIONS = 120


def _state(align_up: bool, above: bool) -> str:
    if align_up:
        return "uptrend" if above else "short_break"
    return "rebound" if above else "weak"


def _f(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


def _since(flags: pd.Series) -> str | None:
    """Date the last run of equal values in `flags` began."""
    f = flags.dropna()
    if f.empty:
        return None
    last = f.iloc[-1]
    change = f.ne(last)
    if not change.any():
        return f.index[0].strftime("%Y-%m-%d")
    start = change[change].index[-1]
    pos = f.index.get_loc(start) + 1
    return f.index[pos].strftime("%Y-%m-%d")


def state_series(close: pd.Series) -> pd.DataFrame:
    """Per-session columns: sma20, sma50, sma120, sma200, above120, align_up, state (NaN before 120 sessions)."""
    c = pd.to_numeric(close, errors="coerce").dropna()
    c = c[c > 0]
    out = pd.DataFrame(index=c.index)
    out["close"] = c
    for n in (20, 50, 120, 200):
        out[f"sma{n}"] = c.rolling(n, min_periods=n).mean()
    ok = out["sma120"].notna()
    out["above120"] = (c >= out["sma120"]).where(ok)
    out["align_up"] = (out["sma20"] >= out["sma120"]).where(ok)
    out["state"] = [(_state(bool(a), bool(b)) if k else None)
                    for a, b, k in zip(out["align_up"], out["above120"], ok)]
    return out


def trend_state(close: pd.Series) -> dict | None:
    """The latest trend record for one ticker, or None when there are < MIN_SESSIONS closes."""
    s = state_series(close)
    if len(s) < MIN_SESSIONS or s["state"].iloc[-1] is None:
        return None
    last = s.iloc[-1]
    c = s["close"]
    mom = _f(c.iloc[-22] / c.iloc[-253] - 1) if len(c) >= 253 else None
    sma120, sma20 = _f(last["sma120"]), _f(last["sma20"])
    st = s["state"].dropna()
    al = s["align_up"].dropna().astype(bool)
    state_since, align_since = _since(st), _since(al)
    return {
        "date": s.index[-1].strftime("%Y-%m-%d"),
        "close": _f(last["close"]),
        "sma20": sma20, "sma50": _f(last["sma50"]), "sma120": sma120, "sma200": _f(last["sma200"]),
        "above120": int(bool(last["above120"])),
        "align": "up" if bool(last["align_up"]) else "down",
        "state": last["state"],
        "state_since": state_since,
        "align_since": align_since,
        # sessions counted on the ticker's own bars (the data's calendar)
        "state_sessions": int((st.index >= pd.Timestamp(state_since)).sum()),
        "align_sessions": int((al.index >= pd.Timestamp(align_since)).sum()),
        "above120_since": _since(s["above120"].dropna().astype(bool)),
        "dist120": _f(last["close"] / sma120 - 1) if sma120 else None,
        "gap20_120": _f(sma20 / sma120 - 1) if sma120 and sma20 else None,
        "mom12_1": mom,
        # shadow fields for the monthly comparison with the pre-registered pick
        "above200": None if pd.isna(last["sma200"]) else int(last["close"] >= last["sma200"]),
        "align50_200": None if pd.isna(last["sma200"]) else ("up" if last["sma50"] >= last["sma200"] else "down"),
    }


def sessions_in_state(since: str | None, dates: list[str]) -> int | None:
    """Sessions from `since` to the last of `dates` (inclusive), dates = the market's session list."""
    if not since or not dates:
        return None
    return sum(1 for d in dates if d >= since)


def is_new(since: str | None, dates: list[str]) -> bool:
    n = sessions_in_state(since, dates)
    return n is not None and n < NEW_SESSIONS


def review_onset(prev_align: str | None, align: str | None) -> bool:
    """The review warning fires on the day SMA20/120 turns from up to down (alert scope pending TY)."""
    return prev_align == "up" and align == "down"

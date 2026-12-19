"""
ic_monitor.py — rank information coefficient of stored signals (pure functions, no I/O).

Rules are fixed in research/results/ic_monitor_prereg.md. Display only: nothing here feeds a
rank, weight, warning or trade.

  forward_returns(closes, h)          wide date x ticker closes -> h-session forward return
  entry_rows(sig_dates, sessions)     each signal date -> first session strictly after it
  rank_ic(sig, fwd, min_names)        per-date Spearman IC between two wide frames
  thin(ic, step)                      every step-th date (non-overlapping sample)
  summarize(ic)                       n, mean, sd, t, p, CI
  bh(pvals, q)                        Benjamini-Hochberg pass flags
  status(live, ref, bh_pass)          alive / watch / none
  overlap(frames)                     mean cross-sectional rank corr between signal pairs
"""
from __future__ import annotations

import math

import pandas as pd

MIN_NAMES = 20
MIN_LIVE_N = 12
BH_Q = 0.10
STEP = {20: 4, 60: 12}            # weekly signal dates kept per non-overlapping sample


def forward_returns(closes: pd.DataFrame, h: int) -> pd.DataFrame:
    """closes: index = session dates (sorted), columns = tickers. Return at row t = close[t+h]/close[t]-1."""
    c = closes.sort_index()
    return c.shift(-h) / c - 1


def entry_session(d: str, sessions: list[str]) -> str | None:
    """First session strictly after date d (ISO strings), or None."""
    for s in sessions:
        if s > d:
            return s
    return None


def rank_ic(sig: pd.DataFrame, fwd: pd.DataFrame, min_names: int = MIN_NAMES) -> pd.Series:
    """sig and fwd share index (signal dates) and columns (tickers). Spearman per row."""
    out = {}
    for d in sig.index:
        if d not in fwd.index:
            continue
        a, b = sig.loc[d], fwd.loc[d]
        ok = a.notna() & b.notna()
        if ok.sum() < min_names:
            continue
        ra, rb = a[ok].rank(), b[ok].rank()
        if ra.std() == 0 or rb.std() == 0:
            continue
        out[d] = float(ra.corr(rb))
    return pd.Series(out, dtype=float).sort_index()


def thin(ic: pd.Series, step: int) -> pd.Series:
    """Keep every step-th date counting back from the latest, so the newest date is always in."""
    ic = ic.dropna().sort_index()
    if step <= 1 or ic.empty:
        return ic
    return ic.iloc[::-1].iloc[::step].iloc[::-1]


def _p_two_sided(t: float) -> float:
    return math.erfc(abs(t) / math.sqrt(2))


def summarize(ic: pd.Series) -> dict:
    ic = ic.dropna()
    n = int(len(ic))
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "t": None, "p": None, "ci_lo": None, "ci_hi": None}
    mean = float(ic.mean())
    sd = float(ic.std(ddof=1)) if n > 1 else None
    if not sd:
        return {"n": n, "mean": mean, "sd": sd, "t": None, "p": None, "ci_lo": None, "ci_hi": None}
    se = sd / math.sqrt(n)
    t = mean / se
    return {"n": n, "mean": mean, "sd": sd, "t": t, "p": _p_two_sided(t),
            "ci_lo": mean - 1.96 * se, "ci_hi": mean + 1.96 * se}


def bh(pvals: list, q: float = BH_Q) -> list[bool]:
    """Benjamini-Hochberg: True where the test passes. None p-values never pass and are not counted."""
    idx = [i for i, p in enumerate(pvals) if p is not None]
    m = len(idx)
    out = [False] * len(pvals)
    if m == 0:
        return out
    order = sorted(idx, key=lambda i: pvals[i])
    k_max = 0
    for k, i in enumerate(order, start=1):
        if pvals[i] <= q * k / m:
            k_max = k
    for i in order[:k_max]:
        out[i] = True
    return out


def status(live: dict, ref: dict | None, bh_pass: bool) -> str:
    if live.get("n", 0) >= MIN_LIVE_N and (live.get("ci_lo") or 0) > 0 and bh_pass:
        return "alive"
    if ref and ref.get("t") is not None and ref["t"] >= 2.0 and (ref.get("mean") or 0) > 0:
        return "watch"
    if 0 < live.get("n", 0) < MIN_LIVE_N and (live.get("mean") or 0) > 0:
        return "watch"
    return "none"


LABEL = {"alive": "살아 있음", "watch": "관찰", "none": "정보 없음"}


def overlap(frames: dict[str, pd.DataFrame], min_names: int = MIN_NAMES) -> dict[tuple, float]:
    """frames: signal id -> wide date x ticker. Mean per-date rank corr for each pair on common dates."""
    ids = sorted(frames)
    out = {}
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            fa, fb = frames[a], frames[b]
            dates = fa.index.intersection(fb.index)
            cols = fa.columns.intersection(fb.columns)
            if len(dates) == 0 or len(cols) < min_names:
                continue
            ic = rank_ic(fa.loc[dates, cols], fb.loc[dates, cols], min_names)
            if len(ic):
                out[(a, b)] = float(ic.mean())
    return out

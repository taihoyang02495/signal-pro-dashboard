"""
signaldb_stats.py — per-ticker change statistics for the Signals DB page (TY 2026-12-08).

Display only. Nothing here is a score, rank, weight or entry rule: G1 found the
trend states carry ~no forward information (onset 32-33% vs 31% base), and the
technical work is below its pre-registered bar (216 cumulative trials, DSR ~0).

From daily adjusted closes (lib/trend_state.state_series: SMA20/SMA120, 4 states):
  transitions()     every state change with "why" (which line crossed, at what price)
  durations()       spells per state; Kaplan-Meier median with the running spell censored
  hit_table()       entry into each state -> 20-session excess return vs the benchmark;
                    up states (uptrend, rebound) hit if excess > 0, down states
                    (short_break, weak) hit if excess < 0; Wilson CI; base rate; exact
                    binomial p-value vs the base rate (for Benjamini-Hochberg across the scope)
  pnl()             hold only while uptrend (state at t's close -> return t..t+1) vs hold always
  bh()              Benjamini-Hochberg rejections at q

History is rebuilt from today's adjusted closes (Yahoo back-adjusts dividends/splits),
so it is NOT point-in-time: the page labels it "재계산". Live transitions from
2026-12-09 on are logged as published (trend_events, source='live').
"""
from __future__ import annotations

import math

import pandas as pd

from lib.trend_state import STATES, state_series

ORDER = ("uptrend", "short_break", "rebound", "weak")
UP = {"uptrend": True, "rebound": True, "short_break": False, "weak": False}
HORIZON = 20
LIVE_START = "2026-12-09"   # trend_states starts 12-08, so the first comparable transition is 12-09


def _f(x, nd=4):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else round(x, nd)


def why_text(prev: dict, cur: dict) -> str:
    """Korean one-liner: which condition flipped, at what level."""
    parts = []
    c, s120, s20 = cur.get("close"), cur.get("sma120"), cur.get("sma20")
    if bool(prev.get("above120")) != bool(cur.get("above120")) and c and s120:
        d = c / s120 - 1
        parts.append(f"종가 {c:,.2f}가 SMA120 {s120:,.2f} {'위로' if cur['above120'] else '아래로'} ({d:+.1%})")
    if bool(prev.get("align_up")) != bool(cur.get("align_up")) and s20 and s120:
        g = s20 / s120 - 1
        parts.append(f"SMA20이 SMA120 {'위로' if cur['align_up'] else '아래로'} 교차 (간격 {g:+.1%})")
    return " · ".join(parts) or "상태 재분류"


def transitions(ss: pd.DataFrame) -> list[dict]:
    """Every state change in a state_series frame, oldest first."""
    s = ss.dropna(subset=["state"])
    s = s[s["state"].notna()]
    out, prev, run = [], None, 0
    for dt, row in s.iterrows():
        cur = {"close": row["close"], "sma20": row["sma20"], "sma120": row["sma120"],
               "above120": bool(row["above120"]), "align_up": bool(row["align_up"]), "state": row["state"]}
        if prev is not None and cur["state"] != prev["state"]:
            out.append({"date": dt.strftime("%Y-%m-%d"), "from_state": prev["state"], "to_state": cur["state"],
                        "close": _f(cur["close"]), "sma20": _f(cur["sma20"]), "sma120": _f(cur["sma120"]),
                        "prev_sessions": run, "why": why_text(prev, cur)})
            run = 0
        run += 1
        prev = cur
    return out


def spells(states: pd.Series) -> list[tuple[str, int, bool]]:
    """(state, length in sessions, completed?) for each run; the last run is censored."""
    st = [x for x in states.tolist() if isinstance(x, str)]
    out, i = [], 0
    while i < len(st):
        j = i
        while j < len(st) and st[j] == st[i]:
            j += 1
        out.append((st[i], j - i, j < len(st)))
        i = j
    # the first run started before the window (left-censored): drop it
    return out[1:] if len(out) > 1 else []


def km_median(lengths: list[int], completed: list[bool]):
    """Kaplan-Meier median survival time; None if the curve never reaches 0.5."""
    if not lengths:
        return None
    s, at_risk = 1.0, len(lengths)
    pairs = sorted(zip(lengths, completed))
    i = 0
    while i < len(pairs):
        t = pairs[i][0]
        d = c = 0
        while i < len(pairs) and pairs[i][0] == t:
            d += pairs[i][1]
            c += not pairs[i][1]
            i += 1
        if d:
            s *= 1 - d / at_risk
            if s <= 0.5:
                return t
        at_risk -= d + c
    return None


def durations(ss: pd.DataFrame) -> dict:
    sp = spells(ss["state"])
    cur_state = ss["state"].dropna().iloc[-1] if ss["state"].notna().any() else None
    cur_len = sp[-1][1] if sp and not sp[-1][2] else None
    out = {}
    for k in ORDER:
        runs = [(n, done) for st, n, done in sp if st == k]
        done = [n for n, d in runs if d]
        out[k] = {"label": STATES[k], "n": len(done), "lengths": sorted(done),
                  "km_median": km_median([n for n, _ in runs], [d for _, d in runs]),
                  "mean": _f(sum(done) / len(done), 1) if done else None}
    pct = None
    if cur_state and cur_len is not None:
        same = [n for st, n, d in sp if st == cur_state and d]
        pct = round(100 * sum(1 for n in same if n <= cur_len) / len(same)) if same else None
    return {"by_state": out, "current": {"state": cur_state, "sessions": cur_len, "pct": pct}}


def wilson(h: int, n: int, z: float = 1.96):
    if not n:
        return None, None
    p = h / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    w = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, c - w), min(1.0, c + w)


def binom_p(h: int, n: int, p0: float) -> float:
    """Exact two-sided binomial p-value (sum of outcomes no more likely than h)."""
    if not n or p0 <= 0 or p0 >= 1:
        return 1.0
    pm = [math.comb(n, k) * p0 ** k * (1 - p0) ** (n - k) for k in range(n + 1)]
    ph = pm[h] * (1 + 1e-9)
    return min(1.0, sum(p for p in pm if p <= ph))


def excess_fwd(close: pd.Series, bench: pd.Series | None, horizon: int = HORIZON) -> pd.Series:
    """Forward `horizon`-session return minus the benchmark's over the same dates (stock's sessions).
    bench=None: the plain forward return (a benchmark scored against itself always has excess 0)."""
    fwd = close.shift(-horizon) / close - 1
    if bench is None:
        return fwd
    b = bench.reindex(close.index).ffill()
    return fwd - (b.shift(-horizon) / b - 1)


def hit_table(ss: pd.DataFrame, bench: pd.Series | None, start=None, horizon: int = HORIZON) -> dict:
    ex = excess_fwd(ss["close"], bench, horizon)
    st = ss["state"]
    prev = st.shift(1)
    mask = ex.notna() & st.notna()
    if start is not None:
        mask &= ss.index >= pd.Timestamp(start)
    up_base = float((ex[mask] > 0).mean()) if mask.any() else None
    out = {}
    for k in ORDER:
        entry = mask & (st == k) & prev.notna() & (prev != k)
        e = ex[entry]
        n = int(len(e))
        h = int((e > 0).sum()) if UP[k] else int((e < 0).sum())
        base = None if up_base is None else (up_base if UP[k] else 1 - up_base)
        lo, hi = wilson(h, n)
        out[k] = {"label": STATES[k], "up": UP[k], "h": h, "n": n,
                  "rate": _f(h / n) if n else None, "ci_lo": _f(lo), "ci_hi": _f(hi), "base": _f(base),
                  "mean_excess": _f(e.mean()) if n else None,
                  "p": _f(binom_p(h, n, base), 6) if (n and base is not None) else None}
    return out


def pnl(ss: pd.DataFrame, start=None) -> dict:
    c = ss["close"]
    r = c.pct_change().shift(-1)            # return from t's close to t+1's close
    on = ss["state"] == "uptrend"           # decided on t's close
    m = r.notna() & ss["state"].notna()
    if start is not None:
        m &= ss.index >= pd.Timestamp(start)
    if not m.any():
        return {"strat": None, "hold": None, "exposure": None}
    rs, ro = r[m], on[m]
    strat = float((1 + rs.where(ro, 0.0)).prod() - 1)
    hold = float((1 + rs).prod() - 1)
    return {"strat": _f(strat), "hold": _f(hold), "exposure": _f(ro.mean()),
            "note": "추세 유지일 때만 보유, 나머지 현금 0%, 거래비용 미차감"}


def bh(pvals: list, q: float = 0.10) -> list[bool]:
    """Benjamini-Hochberg: which hypotheses are rejected at FDR q (None p -> not rejected)."""
    idx = [(p, i) for i, p in enumerate(pvals) if p is not None]
    m = len(idx)
    rej = [False] * len(pvals)
    if not m:
        return rej
    idx.sort()
    kmax = 0
    for rank, (p, _) in enumerate(idx, 1):
        if p <= q * rank / m:
            kmax = rank
    for rank, (p, i) in enumerate(idx, 1):
        if rank <= kmax:
            rej[i] = True
    return rej


def chart(ss: pd.DataFrame, n: int = 250) -> dict:
    s = ss.tail(n)
    code = {k: i for i, k in enumerate(ORDER)}
    return {"dates": [d.strftime("%Y-%m-%d") for d in s.index],
            "close": [_f(x) for x in s["close"]], "sma20": [_f(x) for x in s["sma20"]],
            "sma120": [_f(x) for x in s["sma120"]],
            "state": [code.get(x, -1) if isinstance(x, str) else -1 for x in s["state"]]}


def compute(close: pd.Series, bench: pd.Series | None, years: int = 5) -> dict | None:
    """Everything the detail panel needs for one ticker, from adjusted daily closes.
    bench=None scores hits on the absolute 20-session return (used for the benchmark itself)."""
    ss = state_series(close)
    if len(ss) < 140 or ss["state"].notna().sum() < 20:
        return None
    start = ss.index[-1] - pd.DateOffset(years=years)
    win = ss[ss.index >= start]
    ev = [e for e in transitions(ss) if e["date"] >= start.strftime("%Y-%m-%d")]
    return {"asof": ss.index[-1].strftime("%Y-%m-%d"),
            "window_start": win.index[0].strftime("%Y-%m-%d"),
            "durations": durations(win), "hits": hit_table(ss, bench, start=start),
            "pnl": pnl(ss, start=start), "chart": chart(ss), "events": ev,
            "absolute": bench is None, "rebuilt": True}

"""
cmp_book.py — the checklist model portfolio (CMP): selection rule and book engine.

Design: Claude Doc "Signal Pro 체크리스트 모델 포트폴리오 설계 (v2)", approved by TY
2026-12-06, and the regime-style revision of the same day (cmp-v2,
research/harness/fs_v2.py). One rule for US, KR and TW:

  checklist  revision (1/3) and five styles (2/3: growth, quality, value,
             momentum, low vol), sector-neutral z-scores from the Bloomberg pull;
             the "regime" variant (live) tilts the styles by PMI phase and US 10Y
             change, "static" (shadow) does not; ranked on the 3-month average;
             technical = Signal Pro state.
  hold       a held name stays while its composite rank <= BUFFER (30)
  fill       empty slots come from the top BUFFER names not held, in rank order
             only, until N (20) names are held. cmp-v2.1 (TY 2026-12-08): the
             technical state no longer gives priority (it was option C in cmp-v2);
             technical signals are display and review warnings only
  weights    equal, reset to 1/N at every rebalance; fills at the next session open
  costs      per side = commission+tax (half of costs.ROUND_TRIP_COST) + slippage
             + square-root market impact, estimated per name at the decision
             (decision "cost_side"); the flat rate is the fallback
  carried    the first live decision continues the 5-year backfill: names it
             already held ("carried") are bought at the first open without cost

Pure logic, no I/O: scripts/cmp_book.py feeds it decisions and prices and
writes what it returns. The decisions themselves are files under
portfolio/decisions/, committed before the session they fill at, so the git
history is the audit trail of what was decided when.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

N_NAMES = 20
BUFFER = 30
RULE_VERSION = "cmp-v2.1"   # v2.1: fill by rank only (no technical BUY priority)

ROUND_TRIP_COST = {"US": 0.0020, "KR": 0.0040, "TW": 0.0050}   # research/harness/costs.py
SLIPPAGE_SIDE = {"US": 0.0010, "KR": 0.0015, "TW": 0.0015}     # fs prereg, per side
BENCHMARK = {"US": "SPY", "KR": "069500.KS", "TW": "0050.TW"}  # total-return ETF proxies
BENCHMARK_NAME = {"US": "S&P 500 (SPY)", "KR": "KOSPI200 (KODEX 200)", "TW": "Taiwan 50 (0050)"}
FX_TICKER = {"KR": "KRW=X", "TW": "TWD=X"}                      # local units per USD

REASON_HOLD = "hold: rank <= %d" % BUFFER
REASON_EXIT_RANK = "exit: rank > %d" % BUFFER
REASON_EXIT_GONE = "exit: left universe / not investable"
REASON_ENTER_BUY = "enter: top %d, technical BUY (priority)" % BUFFER   # cmp-v2 decisions only
REASON_ENTER_RANK = "enter: top %d by rank" % BUFFER


def cost_side(market: str) -> float:
    return ROUND_TRIP_COST[market] / 2.0 + SLIPPAGE_SIDE[market]


def is_buy(tech: str | None) -> bool:
    """Signal Pro state string -> long? ('BUY (in position)', 'BUY', 'SELL (no position)')."""
    s = (tech or "").lower()
    if "no position" in s:
        return False
    return s.startswith("buy") or "in position" in s


def select(checklist: list[dict], held: list[str], n: int = N_NAMES,
           buffer: int = BUFFER) -> tuple[list[dict], list[dict]]:
    """Apply the CMP rule.

    checklist: rows with at least ticker, rank (1 = best, investable names only,
               None/absent = not rankable) and tech (state string or None).
    held:      tickers held before this rebalance.
    Returns (targets, trades). targets: [{ticker, rank, reason}] (n names or fewer
    if the list is short); trades: [{ticker, side, reason}] sells first.
    """
    by_t = {r["ticker"]: r for r in checklist}
    ranked = sorted((r for r in checklist if r.get("rank") is not None), key=lambda r: r["rank"])
    keep, trades = [], []
    for t in held:
        r = by_t.get(t)
        if r is not None and r.get("rank") is not None and r["rank"] <= buffer:
            keep.append({"ticker": t, "rank": r["rank"], "reason": REASON_HOLD})
        else:
            why = REASON_EXIT_RANK if (r is not None and r.get("rank") is not None) else REASON_EXIT_GONE
            trades.append({"ticker": t, "side": "SELL", "reason": why})
    keep.sort(key=lambda x: x["rank"])
    keep = keep[:n]                          # cannot exceed n unless n shrank
    pool = [r for r in ranked if r["rank"] <= buffer and r["ticker"] not in {k["ticker"] for k in keep}]
    adds = []
    for r in pool:                           # rank order only; technical state is not used
        if len(keep) + len(adds) >= n:
            break
        adds.append({"ticker": r["ticker"], "rank": r["rank"], "reason": REASON_ENTER_RANK})
    for a in adds:
        trades.append({"ticker": a["ticker"], "side": "BUY", "reason": a["reason"]})
    return keep + adds, trades


# ── book engine ──────────────────────────────────────────────────────────────

@dataclass
class BookResult:
    nav: list[dict] = field(default_factory=list)        # date, nav, cash, n, turnover
    fills: list[dict] = field(default_factory=list)      # decision_id, ticker, side, date, px, weight, cost
    positions: dict = field(default_factory=dict)        # ticker -> {units, entry_date, entry_px}
    pending: list[dict] = field(default_factory=list)    # decisions not yet effective
    notes: list[str] = field(default_factory=list)


def _px(table: dict, t: str, d: str) -> float:
    v = table.get(t, {}).get(d)
    return float(v) if v is not None and math.isfinite(float(v)) and float(v) > 0 else float("nan")


def run_book(market: str, decisions: list[dict], sessions: list[str],
             opens: dict, closes: dict, start_nav: float = 100.0) -> BookResult:
    """Replay the book from its decisions.

    decisions: [{id, effective_session, targets:[ticker,...], cost_side?: {ticker: c},
               carried?: [ticker,...]}] in order; each is a full rebalance to equal
               weight at that session's open. cost_side overrides the flat per-side
               cost for a name; carried names of the FIRST decision cost nothing
               (they were already held in the backfill the live book continues).
               fill_at="close" fills that decision at its session's close instead of
               the open (owner override, e.g. a back-dated fill).
    sessions:  the market's sessions from the first effective session to the
               latest closed one, in order.
    opens/closes: {ticker: {date: price}} on one adjustment basis (total return).
    A target with no open price on its session is bought at the first later
    session that has one (cash meanwhile); a holding with no close is marked at
    its last close.
    """
    res = BookResult()
    cash = start_nav
    units: dict[str, float] = {}
    last_close: dict[str, float] = {}
    entry: dict[str, tuple[str, float]] = {}
    queue = sorted(decisions, key=lambda d: d["effective_session"])
    want: dict[str, float] | None = None       # ticker -> target weight still to buy
    dec_id = None
    dec_nav = start_nav
    deferred: set[str] = set()                 # exits whose open was missing
    c0 = cost_side(market)
    first_id = queue[0]["id"] if queue else None
    costs: dict[str, float] = {}
    carried: set[str] = set()

    def cst(t: str) -> float:
        if dec_id == first_id and t in carried:
            return 0.0
        return costs.get(t, c0)

    for d in sessions:
        traded = 0.0
        px = opens                              # fill prices for this session
        while queue and queue[0]["effective_session"] <= d:
            dec = queue.pop(0)
            dec_id = dec["id"]
            if dec.get("fill_at") == "close":
                px = closes
            costs = {**costs, **(dec.get("cost_side") or {})}
            carried = set(dec.get("carried") or []) if dec_id == first_id else set()
            tgt = list(dict.fromkeys(dec["targets"]))
            w = 1.0 / len(tgt) if tgt else 0.0
            want = {t: w for t in tgt}
            # mark to the open for sizing (fallback: last close)
            mk = {t: (_px(px, t, d) if math.isfinite(_px(px, t, d)) else last_close.get(t, float("nan")))
                  for t in units}
            nav_open = cash + sum(units[t] * mk[t] for t in units if math.isfinite(mk[t]))
            dec_nav = nav_open
            # sells: names not in the new target, and trims of held targets
            for t in list(units):
                p = _px(px, t, d)
                if not math.isfinite(p):
                    res.notes.append(f"{d} {t}: no open, sell/trim deferred")
                    if t not in want:
                        deferred.add(t)
                    continue
                tgt_val = want.get(t, 0.0) * nav_open
                cur = units[t] * p
                if cur > tgt_val + 1e-12:
                    sell_val = cur - tgt_val
                    c = cst(t)
                    cash += sell_val * (1 - c)
                    units[t] -= sell_val / p
                    traded += sell_val
                    res.fills.append({"decision_id": dec_id, "ticker": t, "side": "SELL" if t not in want else "TRIM",
                                      "date": d, "px": p, "value_frac": sell_val / nav_open, "cost_frac": sell_val * c / nav_open})
                    if units[t] <= 1e-12:
                        del units[t]
                        entry.pop(t, None)
            want = {t: wt * nav_open for t, wt in want.items()}   # convert to target values
            deferred -= set(want)
        for t in list(deferred):
            p = _px(px, t, d)
            if t in units and math.isfinite(p):
                val = units.pop(t) * p
                c = cst(t)
                cash += val * (1 - c)
                traded += val
                entry.pop(t, None)
                res.fills.append({"decision_id": dec_id, "ticker": t, "side": "SELL", "date": d, "px": p,
                                  "value_frac": val / dec_nav, "cost_frac": val * c / dec_nav})
                deferred.discard(t)
            elif t not in units:
                deferred.discard(t)
        if want:
            for t in list(want):
                p = _px(px, t, d)
                if not math.isfinite(p):
                    continue
                cur = units.get(t, 0.0) * p
                c = cst(t)
                buy_val = (want[t] - cur) / (1 + c)        # spend incl. cost = shortfall
                if buy_val > 1e-12:
                    buy_val = min(buy_val, cash / (1 + c)) if cash > 0 else 0.0
                    if buy_val > 0:
                        cash -= buy_val * (1 + c)
                        units[t] = units.get(t, 0.0) + buy_val / p
                        traded += buy_val
                        res.fills.append({"decision_id": dec_id, "ticker": t, "side": "BUY" if t not in entry else "ADD",
                                          "date": d, "px": p, "value_frac": buy_val / dec_nav,
                                          "cost_frac": buy_val * c / dec_nav})
                        entry.setdefault(t, (d, p))
                del want[t]
            if not want:
                want = None
        for t in units:
            p = _px(closes, t, d)
            if math.isfinite(p):
                last_close[t] = p
        nav = cash + sum(units[t] * last_close.get(t, 0.0) for t in units)
        res.nav.append({"date": d, "nav": nav, "cash": cash, "n": len(units),
                        "turnover": traded / nav if nav else 0.0, "decision_id": dec_id})
    if want:
        res.notes.append("unfilled targets: " + ",".join(sorted(want)))
    res.positions = {t: {"units": units[t], "entry_date": entry.get(t, ("", float("nan")))[0],
                         "entry_px": entry.get(t, ("", float("nan")))[1],
                         "last_close": last_close.get(t, float("nan"))} for t in units}
    res.pending = [{"id": q["id"], "effective_session": q["effective_session"]} for q in queue]
    return res


# ── statistics (industry-standard set) ───────────────────────────────────────

def stats(nav: list[float], bench: list[float], periods_per_year: int = 252) -> dict:
    """Cumulative/annualised return, excess, tracking error, information ratio,
    Sharpe (rf = 0), max drawdown, beta, daily hit rate vs benchmark."""
    n = min(len(nav), len(bench))
    if n < 2:
        return {}
    r = [nav[i] / nav[i - 1] - 1 for i in range(1, n)]
    b = [bench[i] / bench[i - 1] - 1 for i in range(1, n)]
    a = [x - y for x, y in zip(r, b)]
    k = len(r)

    def mean(x):
        return sum(x) / len(x)

    def sd(x):
        m = mean(x)
        return math.sqrt(sum((v - m) ** 2 for v in x) / (len(x) - 1)) if len(x) > 1 else float("nan")

    cum, bcum = nav[n - 1] / nav[0] - 1, bench[n - 1] / bench[0] - 1
    yrs = k / periods_per_year
    ann = (1 + cum) ** (1 / yrs) - 1 if yrs >= 1 else float("nan")   # not annualised under a year (GIPS)
    bann = (1 + bcum) ** (1 / yrs) - 1 if yrs >= 1 else float("nan")
    te = sd(a) * math.sqrt(periods_per_year) if k > 2 else float("nan")
    vol = sd(r) * math.sqrt(periods_per_year) if k > 2 else float("nan")
    peak, mdd = nav[0], 0.0
    for v in nav[:n]:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    vb = sd(b) ** 2 if k > 2 else float("nan")
    cov = (sum((x - mean(r)) * (y - mean(b)) for x, y in zip(r, b)) / (k - 1)) if k > 2 else float("nan")
    return {
        "days": k, "cum": cum, "bench_cum": bcum, "excess_cum": cum - bcum,
        "ann": ann, "bench_ann": bann,
        "vol": vol, "te": te,
        "ir": (mean(a) * periods_per_year / te) if te and math.isfinite(te) and te > 0 else float("nan"),
        "sharpe": (mean(r) * periods_per_year / vol) if vol and math.isfinite(vol) and vol > 0 else float("nan"),
        "mdd": mdd,
        "beta": cov / vb if vb and math.isfinite(vb) and vb > 0 else float("nan"),
        "hit": sum(1 for x in a if x > 0) / k,
    }


def factor_exposure(holdings: list[dict], factors: list[str]) -> dict:
    """Mean factor z of the holdings. The universe mean of each z is 0 by
    construction (cross-sectional standardisation), so this is the active
    exposure against an equal-weight universe."""
    out = {}
    for f in factors:
        v = [h[f] for h in holdings if h.get(f) is not None and math.isfinite(h[f])]
        out[f] = sum(v) / len(v) if v else float("nan")
    return out

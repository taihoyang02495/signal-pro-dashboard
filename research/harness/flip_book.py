"""
flip_book.py — the model portfolio of research/results/model_portfolio_prereg.md.

A mechanical long-only book that takes every published flip: 10 equal-weight
slots per market, entry at the next session's open, exit on the opposite flip,
costs from exec_costs. It answers one question — was the signal the system
actually published worth money — and it answers it against controls, because
both previous programs cleared the operator's absolute bar and failed against a
random book.

Inputs (all produced outside this module, so a run is reproducible):
  research/data/flipbook_inputs/flips.csv     published flips (inflection_events)
  research/data/flipbook_inputs/eligible.csv  daily universe + market cap
  research/data/prices_flipbook/<t>.csv       OHLCV, adjusted

Arms:
  MODEL      the flips as published
  RANDOM     same dates, same count, names drawn from that date's eligible
             universe, N seeds — the control that decides G1
  BH         equal-weight buy & hold of the names the model ever held
  INDEX      ^GSPC / ^KS11 / ^TWII

Usage:
  python3 research/harness/flip_book.py --markets US,KR,TW --seeds 50
  python3 research/harness/flip_book.py --slip-mult 2      # G4 sensitivity
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)
sys.path.insert(0, REPO)

import exec_costs as EC  # noqa: E402
import stats as ST  # noqa: E402
from openclock import fill_price  # noqa: E402

PRICES = os.path.join(REPO, "research", "data", "prices_flipbook")
INPUTS = os.path.join(REPO, "research", "data", "flipbook_inputs")
INDEX_OF = {"US": "IDX_GSPC", "KR": "IDX_KS11", "TW": "IDX_TWII"}

N_SLOTS = 10
START_NAV = EC.CAPITAL_USD          # in USD; per-market books keep their own NAV
_px_cache: dict[str, pd.DataFrame | None] = {}


# ── data ─────────────────────────────────────────────────────────────────────

_OHLCV = ["Open", "High", "Low", "Close", "Volume"]


def prices(ticker: str) -> pd.DataFrame | None:
    """OHLCV for one ticker, or None when the file is absent.

    A malformed file RAISES instead of returning None. yf.download() shares
    state through yfinance's module-level cache, so fetching in a thread pool
    merged other tickers' columns into the frame: 219 of 676 files came back
    with Open,Open,Open,... and a Close belonging to whoever won the race, and
    all three index files then read back as the same series — a study-wide wrong
    answer that no assertion would have caught, because every number still
    looked plausible. Skipping such a file quietly would be the same failure in
    a politer form.
    """
    if ticker not in _px_cache:
        p = os.path.join(PRICES, f"{ticker}.csv")
        df = None
        if os.path.exists(p):
            head = open(p).readline().strip().split(",")[1:]
            if head != _OHLCV:
                raise ValueError(
                    f"{p}: expected columns {_OHLCV}, found {head[:8]}"
                    f"{'...' if len(head) > 8 else ''} — refetch it (process "
                    "isolation, not threads) before trusting any run")
            df = pd.read_csv(p, index_col=0, parse_dates=True).sort_index()
            df.index = df.index.tz_localize(None).normalize()
            if len(df) < 60:
                df = None
        _px_cache[ticker] = df
    return _px_cache[ticker]


def load_inputs():
    flips = pd.read_csv(os.path.join(INPUTS, "flips.csv"), parse_dates=["date"])
    elig = pd.read_csv(os.path.join(INPUTS, "eligible.csv"), parse_dates=["date"])
    flips["date"] = flips["date"].dt.normalize()
    elig["date"] = elig["date"].dt.normalize()
    return flips, elig


def adv_sigma(df: pd.DataFrame, pos: int, market: str) -> tuple[float, float]:
    """20-day ADV in USD and daily sigma, both as of the bar BEFORE the fill."""
    lo = max(0, pos - EC.ADV_WINDOW)
    win = df.iloc[lo:pos]
    if len(win) < 5:
        return np.nan, np.nan
    adv_local = float((win["Close"] * win["Volume"]).mean())
    sigma = float(win["Close"].pct_change().std())
    return adv_local * EC.FX_TO_USD[market], sigma


# ── the book ─────────────────────────────────────────────────────────────────

@dataclass
class Position:
    ticker: str
    shares: float
    entry_px: float          # fill, after slippage
    entry_date: pd.Timestamp
    notional_usd: float


@dataclass
class BookResult:
    market: str
    arm: str
    nav: pd.Series                       # daily NAV in local currency
    trades: pd.DataFrame
    skipped: list = field(default_factory=list)   # (date, ticker, why)

    @property
    def daily(self) -> pd.Series:
        return self.nav.pct_change().dropna()


def _calendar(tickers, market) -> pd.DatetimeIndex:
    idx = None
    for t in list(tickers)[:80]:
        df = prices(t)
        if df is None:
            continue
        idx = df.index if idx is None else idx.union(df.index)
    if idx is None:
        idx = pd.DatetimeIndex([])
    ix = prices(INDEX_OF[market])
    if ix is not None:
        idx = idx.union(ix.index)
    return idx.sort_values()


def run_book(market: str, entries: pd.DataFrame, exits: pd.DataFrame,
             cal: pd.DatetimeIndex, slip_mult: float = 1.0,
             arm: str = "MODEL") -> BookResult:
    """entries/exits: columns date, ticker (already the arm's own selection)."""
    fx = EC.FX_TO_USD[market]
    nav_local = START_NAV / fx
    cash = nav_local
    held: dict[str, Position] = {}
    trades, skipped, nav_hist = [], [], []

    ent_by_date = {d: g for d, g in entries.groupby("date")}
    exi_by_date = {d: g for d, g in exits.groupby("date")}

    for i, t in enumerate(cal):
        # ── exits first: a slot freed today can be refilled today ──
        for _, row in exi_by_date.get(t, pd.DataFrame(columns=["ticker"])).iterrows():
            pos = held.get(row["ticker"])
            if pos is None:
                continue
            df = prices(row["ticker"])
            p = _pos_at(df, t)
            px = fill_price(df, p, market) if p is not None else np.nan
            if not np.isfinite(px):
                skipped.append((str(t.date()), row["ticker"], "no exit fill"))
                continue
            adv, sig = adv_sigma(df, p, market)
            slip = EC.slippage_side(pos.notional_usd, adv, sig, market, mult=slip_mult)
            if not np.isfinite(slip):
                slip = EC.HALF_SPREAD[market] * slip_mult
            fill = EC.exit_fill(px, slip)
            proceeds = pos.shares * fill * (1 - EC.per_side_commission(market))
            cash += proceeds
            trades.append(dict(date=t, ticker=row["ticker"], action="SELL",
                               px=fill, shares=pos.shares,
                               pnl=proceeds - pos.shares * pos.entry_px,
                               held_days=(t - pos.entry_date).days))
            del held[row["ticker"]]

        # ── entries: fill free slots, largest market cap first ──
        cands = ent_by_date.get(t)
        if cands is not None and len(cands):
            cands = cands.sort_values("market_cap", ascending=False)
            for _, row in cands.iterrows():
                if len(held) >= N_SLOTS:
                    skipped.append((str(t.date()), row["ticker"], "no free slot"))
                    continue
                if row["ticker"] in held:
                    continue
                df = prices(row["ticker"])
                p = _pos_at(df, t)
                px = fill_price(df, p, market) if p is not None else np.nan
                if not np.isfinite(px):
                    skipped.append((str(t.date()), row["ticker"], "no entry fill"))
                    continue
                # NAV/10 at entry, as pre-registered
                nav_now = cash + sum(
                    h.shares * _last_close(prices(h.ticker), t) for h in held.values())
                slot_local = nav_now / N_SLOTS
                if slot_local > cash:
                    skipped.append((str(t.date()), row["ticker"], "cash short"))
                    continue
                notional_usd = slot_local * fx
                adv, sig = adv_sigma(df, p, market)
                if not EC.liquidity_ok(notional_usd, adv):
                    skipped.append((str(t.date()), row["ticker"], "illiquid (>2% ADV)"))
                    continue
                slip = EC.slippage_side(notional_usd, adv, sig, market, mult=slip_mult)
                fill = EC.entry_fill(px, slip)
                cost = fill * (1 + EC.per_side_commission(market))
                shares = slot_local / cost
                cash -= shares * cost
                held[row["ticker"]] = Position(row["ticker"], shares, fill, t, notional_usd)
                trades.append(dict(date=t, ticker=row["ticker"], action="BUY",
                                   px=fill, shares=shares, pnl=np.nan, held_days=np.nan))

        mtm = sum(h.shares * _last_close(prices(h.ticker), t) for h in held.values())
        nav_hist.append((t, cash + mtm))

    nav = pd.Series({d: v for d, v in nav_hist}).sort_index()
    return BookResult(market, arm, nav, pd.DataFrame(trades), skipped)


def _pos_at(df, t) -> int | None:
    if df is None:
        return None
    p = df.index.searchsorted(t, side="left")
    return int(p) if p < len(df.index) and df.index[p] == t else None


def _last_close(df, t) -> float:
    if df is None:
        return 0.0
    p = df.index.searchsorted(t, side="right") - 1
    if p < 0:
        return 0.0
    c = df["Close"].iloc[p]
    return float(c) if np.isfinite(c) else 0.0


# ── arms ─────────────────────────────────────────────────────────────────────

def next_session(cal: pd.DatetimeIndex, d) -> pd.Timestamp | None:
    """The first session strictly after d — the earliest price a flip can trade at.

    A flip is struck on its own close and published after it, so filling on that
    same session's open would book a price that did not exist yet.
    """
    p = cal.searchsorted(d, side="right")
    return cal[p] if p < len(cal) else None


def model_arm(flips: pd.DataFrame, elig: pd.DataFrame, market: str,
              cal: pd.DatetimeIndex):
    f = flips[flips["market"] == market]
    mcap = elig.set_index(["date", "ticker"])["market_cap"]
    ent = f[f["to_signal"] == "BUY"][["date", "ticker"]].copy()
    ent["signal_date"] = ent["date"]
    ent["date"] = [next_session(cal, d) for d in ent["date"]]
    ent = ent[ent["date"].notna()]
    ent["market_cap"] = [mcap.get((d, t), 0.0)
                         for d, t in zip(ent["signal_date"], ent["ticker"])]
    exi = f[f["to_signal"] == "SELL"][["date", "ticker"]].copy()
    exi["signal_date"] = exi["date"]
    exi["date"] = [next_session(cal, d) for d in exi["date"]]
    exi = exi[exi["date"].notna()]
    return ent, exi


def random_arm(ent: pd.DataFrame, exi: pd.DataFrame, elig: pd.DataFrame,
               market: str, seed: int, cal: pd.DatetimeIndex = None):
    """Same dates and counts; each name replaced by a SIZE-MATCHED random one.

    Matching on market-cap decile is not decoration. Slot contention is resolved
    largest-cap-first, so an unmatched draw from the whole universe hands the
    control a mega-cap book while the model holds the largest among flippers —
    in a mega-cap-led tape that difference alone decides the comparison. The
    control has to differ from the model in one thing only: which names flipped.

    Exits follow the drawn names, held for the same number of sessions the model
    held the name they replaced, so turnover matches too.
    """
    rng = np.random.default_rng(seed)
    pool, deciles, mcap = _pools(elig, market)
    hold_days = _hold_map(ent, exi, cal)
    pos_of = {d: i for i, d in enumerate(cal)}
    rows_e, rows_x = [], []
    for _, r in ent.iterrows():
        sd = r["signal_date"]
        names, dec = pool.get(sd), deciles.get(sd)
        if not names:
            continue
        try:
            i = names.index(r["ticker"])
        except ValueError:
            i = None
        same = ([n for n, dd in zip(names, dec) if dd == dec[i] and n != r["ticker"]]
                if i is not None else names)
        if not same:
            same = names
        pick = same[int(rng.integers(len(same)))]
        rows_e.append(dict(date=r["date"], signal_date=sd, ticker=pick,
                           market_cap=mcap.get((sd, pick), 0.0)))
        h = hold_days.get((r["date"], r["ticker"]))
        i0 = pos_of.get(r["date"])
        if h is not None and i0 is not None and i0 + h < len(cal):
            rows_x.append(dict(date=cal[i0 + h], ticker=pick))
    return pd.DataFrame(rows_e), pd.DataFrame(rows_x)


_pool_cache: dict = {}


def _pools(elig: pd.DataFrame, market: str):
    """Per-date eligible names, their market-cap deciles, and the cap lookup."""
    if market in _pool_cache:
        return _pool_cache[market]
    em = elig[elig["market"] == market]
    pool, deciles = {}, {}
    for d, g in em.groupby("date"):
        g = g.dropna(subset=["market_cap"])
        pool[d] = g["ticker"].tolist()
        deciles[d] = (pd.qcut(g["market_cap"].rank(method="first"), 10, labels=False).to_numpy()
                      if len(g) >= 10 else np.zeros(len(g), dtype=int))
    out = (pool, deciles, em.set_index(["date", "ticker"])["market_cap"])
    _pool_cache[market] = out
    return out


def _hold_map(ent, exi, cal: pd.DatetimeIndex):
    """(entry_date, ticker) -> holding period in SESSIONS.

    Sessions, not calendar days: a control whose exit is placed h calendar days
    later silently never exits when that day is a holiday or a weekend, and a
    book that cannot exit is buy & hold wearing a control's name. That defect
    made the first run's control return +21.7% against the model's +5.7%.
    """
    out, open_at = {}, {}
    pos_of = {d: i for i, d in enumerate(cal)}
    for _, r in ent.sort_values("date").iterrows():
        open_at.setdefault(r["ticker"], []).append(r["date"])
    for _, r in exi.sort_values("date").iterrows():
        q = open_at.get(r["ticker"])
        if q:
            d0 = q.pop(0)
            i0, i1 = pos_of.get(d0), pos_of.get(r["date"])
            if i0 is not None and i1 is not None and i1 > i0:
                out[(d0, r["ticker"])] = i1 - i0
    return out


def bh_arm(ent: pd.DataFrame, cal: pd.DatetimeIndex, market: str) -> pd.Series:
    """Equal-weight buy & hold of every name the model ever entered."""
    names = sorted(set(ent["ticker"]))
    start = cal[0]
    w, series = 1.0 / max(len(names), 1), []
    for t in cal:
        v = 0.0
        for n in names:
            df = prices(n)
            p0, p1 = _last_close(df, start), _last_close(df, t)
            v += w * (p1 / p0 if p0 > 0 else 1.0)
        series.append((t, START_NAV / EC.FX_TO_USD[market] * v))
    return pd.Series({d: v for d, v in series}).sort_index()


def index_arm(cal: pd.DatetimeIndex, market: str) -> pd.Series:
    df = prices(INDEX_OF[market])
    base = _last_close(df, cal[0])
    return pd.Series({t: START_NAV / EC.FX_TO_USD[market] *
                      (_last_close(df, t) / base if base > 0 else 1.0) for t in cal})


# ── trade level (reported only) ───────────────────────────────────────────────

def trade_returns(ent: pd.DataFrame, exi: pd.DataFrame, market: str,
                  cal: pd.DatetimeIndex, slip_mult: float = 1.0) -> pd.DataFrame:
    """Net return of every flip pair, unconstrained by slots.

    The 10-slot book answers "what would this portfolio have earned". It cannot
    answer "is a flip worth anything", because slot contention rejects ~90 % of
    entries and the tiebreak — not the signal — decides which survive. This does:
    every BUY flip is entered at the next open and exited at the next open after
    its opposite flip, one slot notional each, costs charged both sides.
    """
    holds = _hold_map(ent, exi, cal)
    rows = []
    for _, r in ent.iterrows():
        h = holds.get((r["date"], r["ticker"]))
        if h is None:
            continue
        df = prices(r["ticker"])
        if df is None:
            continue
        p0 = _pos_at(df, r["date"])
        i0 = cal.searchsorted(r["date"])
        t1 = cal[min(i0 + h, len(cal) - 1)]
        p1 = df.index.searchsorted(t1, side="left")
        if p0 is None or p1 >= len(df.index) or p1 <= p0:
            continue
        px0, px1 = fill_price(df, p0, market), fill_price(df, int(p1), market)
        if not (np.isfinite(px0) and np.isfinite(px1)):
            continue
        notional = EC.SLOT_USD
        a0, s0 = adv_sigma(df, p0, market)
        a1, s1 = adv_sigma(df, int(p1), market)
        sl0 = EC.slippage_side(notional, a0, s0, market, mult=slip_mult)
        sl1 = EC.slippage_side(notional, a1, s1, market, mult=slip_mult)
        if not (np.isfinite(sl0) and np.isfinite(sl1)):
            continue
        c = EC.per_side_commission(market)
        buy = EC.entry_fill(px0, sl0) * (1 + c)
        sell = EC.exit_fill(px1, sl1) * (1 - c)
        rows.append(dict(date=r["date"], ticker=r["ticker"], days=h,
                         net_ret=(sell / buy - 1) * 100))
    return pd.DataFrame(rows)


# ── reporting ────────────────────────────────────────────────────────────────

def ann_return(nav: pd.Series) -> float:
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    return float((nav.iloc[-1] / nav.iloc[0]) ** (1 / yrs) - 1) * 100 if yrs > 0 else np.nan


def summarize(name: str, nav: pd.Series) -> dict:
    d = nav.pct_change().dropna()
    return dict(arm=name, total_ret=float(nav.iloc[-1] / nav.iloc[0] - 1) * 100,
                ann=ann_return(nav), sharpe=ST.sharpe_annualized(d),
                max_dd=ST.max_drawdown(d) * 100)


def gate(market: str, model: BookResult, rnd_navs: list[pd.Series],
         bh: pd.Series, idx: pd.Series, model_nocost: BookResult,
         model_slip2: BookResult, rnd_slip2: list[pd.Series],
         tr_model: pd.DataFrame = None, tr_rand: list = None) -> dict:
    """The pre-registered conditions, computed the same way for every market."""
    md = model.daily
    rnd_mean = pd.concat([r.pct_change() for r in rnd_navs], axis=1).mean(axis=1).dropna()

    g1_pt, g1_lo, g1_hi = ST.paired_block_delta(md, rnd_mean, block=10, n_boot=4000)
    seed_tot = np.array([float(r.iloc[-1] / r.iloc[0] - 1) * 100 for r in rnd_navs])
    model_tot = float(model.nav.iloc[-1] / model.nav.iloc[0] - 1) * 100

    ex = (md - idx.pct_change().reindex(md.index)).replace([np.inf, -np.inf], np.nan).dropna()
    sd_ex = float(ex.std())
    ir = float(ex.mean() / sd_ex * np.sqrt(252)) if np.isfinite(sd_ex) and sd_ex > 0 else np.nan

    drag = ann_return(model_nocost.nav) - ann_return(model.nav)

    d2 = model_slip2.daily
    r2 = pd.concat([r.pct_change() for r in rnd_slip2], axis=1).mean(axis=1).dropna()
    g4_pt, g4_lo, _ = ST.paired_block_delta(d2, r2, block=10, n_boot=4000)

    half = len(md) // 2
    h1 = ST.paired_block_delta(md.iloc[:half], rnd_mean.iloc[:half], block=10, n_boot=2000)[0]
    h2 = ST.paired_block_delta(md.iloc[half:], rnd_mean.iloc[half:], block=10, n_boot=2000)[0]

    why = pd.Series([w for _, _, w in model.skipped]).value_counts().to_dict()
    return dict(
        market=market, n_trades=int((model.trades["action"] == "BUY").sum()),
        model_tot=model_tot, rnd_tot_mean=float(seed_tot.mean()),
        rnd_pctile=float((seed_tot < model_tot).mean() * 100),
        bh_tot=float(bh.iloc[-1] / bh.iloc[0] - 1) * 100,
        idx_tot=float(idx.iloc[-1] / idx.iloc[0] - 1) * 100,
        g1=(g1_pt * 1e4, g1_lo * 1e4, g1_hi * 1e4), g1_pass=bool(g1_lo > 0),
        g2_ir=ir, g2_pass=bool(ir > 0.5),
        g3_drag=drag, g3_pass=bool(drag <= 10.0),
        g4=(g4_pt * 1e4, g4_lo * 1e4), g4_pass=bool(g4_lo > 0),
        g5=(h1 * 1e4, h2 * 1e4), g5_pass=bool(h1 > 0 and h2 > 0),
        skipped=why, exposure=float((model.trades["action"] == "BUY").sum()),
        # Trade level: 10 slots reject ~90 % of entries, so the book is decided
        # by a handful of names (seed spread ran +11 % to +36 % on five draws).
        # Per-flip returns use every signal and are the powered comparison.
        tl_n=int(len(tr_model)) if tr_model is not None else 0,
        tl_model=float(tr_model["net_ret"].mean()) if tr_model is not None and len(tr_model) else np.nan,
        tl_model_med=float(tr_model["net_ret"].median()) if tr_model is not None and len(tr_model) else np.nan,
        tl_rand=float(np.mean([t["net_ret"].mean() for t in tr_rand if len(t)])) if tr_rand else np.nan,
        tl_rand_sd=float(np.std([t["net_ret"].mean() for t in tr_rand if len(t)])) if tr_rand else np.nan,
        tl_win=float((tr_model["net_ret"] > 0).mean() * 100) if tr_model is not None and len(tr_model) else np.nan,
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--markets", default="US,KR,TW")
    ap.add_argument("--seeds", type=int, default=50)
    ap.add_argument("--out", default=os.path.join(REPO, "research", "results", "flip_book.md"))
    args = ap.parse_args()

    flips, elig = load_inputs()
    rows = []
    for market in args.markets.split(","):
        uni = sorted(set(elig[elig["market"] == market]["ticker"]))
        cal = _calendar(uni, market)
        cal = cal[(cal >= flips["date"].min()) & (cal <= flips["date"].max())]
        ent, exi = model_arm(flips, elig, market, cal)
        print(f"[{market}] {len(ent)} entries, {len(exi)} exits, {len(cal)} sessions", flush=True)

        model = run_book(market, ent, exi, cal)
        nocost = run_book(market, ent, exi, cal, slip_mult=0.0, arm="MODEL_NOCOST")
        slip2 = run_book(market, ent, exi, cal, slip_mult=2.0, arm="MODEL_SLIP2")
        rnd, rnd2 = [], []
        for s in range(args.seeds):
            re_, rx_ = random_arm(ent, exi, elig, market, seed=s, cal=cal)
            rnd.append(run_book(market, re_, rx_, cal, arm=f"RANDOM{s}").nav)
            if s < max(10, args.seeds // 5):
                rnd2.append(run_book(market, re_, rx_, cal, slip_mult=2.0, arm=f"R2_{s}").nav)
            if (s + 1) % 10 == 0:
                print(f"  seeds {s+1}/{args.seeds}", flush=True)
        bh = bh_arm(ent, cal, market)
        idx = index_arm(cal, market)
        tr_model = trade_returns(ent, exi, market, cal)
        tr_rand = []
        for s_ in range(min(args.seeds, 20)):
            re_, rx_ = random_arm(ent, exi, elig, market, seed=1000 + s_, cal=cal)
            tr_rand.append(trade_returns(re_, rx_, market, cal))
        g = gate(market, model, rnd, bh, idx, nocost, slip2, rnd2, tr_model, tr_rand)
        rows.append(g)
        print(f"  model {g['model_tot']:+.2f}%  random {g['rnd_tot_mean']:+.2f}% "
              f"(pctile {g['rnd_pctile']:.0f})  B&H {g['bh_tot']:+.2f}%  idx {g['idx_tot']:+.2f}%",
              flush=True)

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(REPO, "research", "results", "flip_book_ledger.csv"), index=False)
    print("\n=== book level (10 slots) ===")
    print(df[["market", "n_trades", "model_tot", "rnd_tot_mean", "rnd_pctile",
              "bh_tot", "idx_tot", "g1_pass", "g2_ir", "g3_drag", "g4_pass",
              "g5_pass"]].to_string(index=False))
    print("\n=== trade level (every flip, one slot notional) ===")
    print(df[["market", "tl_n", "tl_model", "tl_model_med", "tl_rand", "tl_rand_sd",
              "tl_win"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

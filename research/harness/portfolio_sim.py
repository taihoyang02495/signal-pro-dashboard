"""
portfolio_sim.py — the missing instrument: a 10-slot, three-market book
filled at the OPEN, with turnover-linked costs, fixed exits, a bear hedge, a
RANDOM control book and a within-cross-section permutation null.

Nothing in the harness could do this. Every prior study scored a pooled
per-row forward-return vector; no top-N selection, no rebalance calendar, no
cost charged per transition, no portfolio Sharpe or drawdown existed. The
user's bar is stated on a book — net trade win rate, annualised Sharpe of the
book's daily series, max drawdown — so the book is what gets simulated.

CONVENTIONS (all pre-registered in research/results/weekly_screen_prereg.md)

  Decision at close t on the panel row (date=t, ticker): score_pct is the
  within-market percentile (higher = better candidate), eligible is the
  liquidity/lottery/data-quality mask, regime is bull|bear for the market.
  Entry at the ticker's NEXT bar's open, price x (1 + slippage_side), paying
  RT/2 commission. Exit at the next open after the first close where
  hold >= min_hold and score_pct < exit_pct, or after hold == max_hold
  ("signal" rule), or after exactly `fixed_hold` bars ("fixed" rule).
  Unfillable open (see openclock.fill_price) -> the order is carried one
  session, then dropped (entry) or forced at that bar's close with the
  slippage charged twice (exit). A ticker whose bars END while held
  (delisting, halt without return) is closed at its last available close
  with the same penalty — the path the live book WILL hit.
  Equity is marked at each session's open on a master calendar (union of the
  markets' calendars); on a day a market is closed its positions carry.
  Bear hedge: while regime(t)=='bear' for a market, that market's long
  notional is hedged 1:1 with the index's open-to-open return, minus 0.5%/yr
  expense, with RT/2 charged on notional changes (a -index proxy; real
  inverse-ETF prices are deferred).
  RANDOM book: same everything, but candidates are shuffled with a seed
  derived from the date instead of ranked. It is the live null.
  Per-market cap: at most max_per_market of top_n slots (60%).
  Cross-market ranking: pooled within-market percentile, ties by z if given.

The simulator is deterministic: same inputs -> byte-identical outputs.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HARNESS)

import exec_costs as XC  # noqa: E402
import stats as ST  # noqa: E402
from costs import INDEX_PROXY, ROUND_TRIP_COST  # noqa: E402
from openclock import fill_price  # noqa: E402

HEDGE_EXPENSE_ANNUAL = 0.005
MAX_CARRY = 1            # sessions an unfillable order is carried before it is dropped/forced


@dataclass
class SimConfig:
    top_n: int = 10
    max_per_market: int = 6
    capital_usd: float = XC.CAPITAL_USD
    exit_rule: str = "signal"        # "signal" | "fixed"
    min_hold: int = 5
    max_hold: int = 10
    exit_pct: float = 0.50
    fixed_hold: int = 5
    hedge: bool = True
    slip_mult: float = 1.0
    max_participation: float = XC.MAX_PARTICIPATION
    cooldown: int = 5
    entry_delay: int = 1             # sessions between the decision close and the fill; 2 = skip a day (microstructure control)
    random_book: bool = False
    seed: int = 7
    markets: tuple = ("US", "KR", "TW")
    # ── rebalance mode (monthly KR book; research/results/monthly_kr_prereg.md) ──
    # exit_rule="rebalance": decisions ONLY on rebalance dates (last session of
    # each month on the master calendar). A held name still in the target set
    # is KEPT — no round trip. Sells = held − target (once min_hold_rebalances
    # is met) ∪ names at hold_rebalances. Buys = target − held into the freed
    # slots. cooldown is ignored in this mode.
    rebalance: str = "monthly"
    hold_rebalances: int | None = None      # None = hold while in the target set
    min_hold_rebalances: int = 1
    max_per_market_frac: float | None = None  # fraction of top_n; overrides max_per_market when set
    size_at_entry: str = "fixed"            # "fixed" (capital/top_n) | "equity" (equity at decision / top_n)


@dataclass
class SimResult:
    daily: pd.DataFrame
    trades: pd.DataFrame
    summary: dict
    cfg: SimConfig = field(repr=False, default=None)


# ── helpers ───────────────────────────────────────────────────────────────────

def _idx_key(market: str) -> str:
    return INDEX_PROXY[market].replace("^", "IDX_")


def market_calendars(bars: dict, markets) -> dict:
    """Per-market session calendar = the index proxy's bar dates."""
    cal = {}
    for m in markets:
        k = _idx_key(m)
        if k not in bars and INDEX_PROXY[m] in bars:
            k = INDEX_PROXY[m]
        if k not in bars:
            raise SystemExit(f"portfolio_sim: no index bars for {m} ({_idx_key(m)})")
        cal[m] = pd.DatetimeIndex(bars[k].index).normalize().unique().sort_values()
    return cal


def next_session(cal: pd.DatetimeIndex, t) -> pd.Timestamp | None:
    pos = cal.searchsorted(pd.Timestamp(t), side="right")
    return cal[pos] if pos < len(cal) else None


def rebalance_dates(master: pd.DatetimeIndex, rule: str = "monthly") -> set:
    """Decision dates: the last session of each calendar month (or quarter)."""
    if rule not in ("monthly", "quarterly"):
        raise ValueError(rule)
    s = master.to_series()
    key = master.to_period("M" if rule == "monthly" else "Q")
    return set(s.groupby(key).max())


def permute_scores_within_xs(panel: pd.DataFrame, seed: int) -> pd.DataFrame:
    """The leakage canary / permutation null: shuffle score_pct WITHIN each
    (date, market) cross-section. Permuting date labels would preserve each
    row's (score, return) pairing and test nothing."""
    out = panel.copy()
    rng = np.random.default_rng(seed)
    out["score_pct"] = out.groupby(["date", "market"], sort=False)["score_pct"] \
        .transform(lambda s: s.to_numpy()[rng.permutation(len(s))])
    return out


def _date_seed(seed: int, t: pd.Timestamp) -> int:
    return (seed * 1_000_003 + int(t.strftime("%Y%m%d"))) % (2 ** 32)


# ── core ──────────────────────────────────────────────────────────────────────

def simulate(panel: pd.DataFrame, bars: dict, cfg: SimConfig | None = None) -> SimResult:
    cfg = cfg or SimConfig()
    markets = tuple(m for m in cfg.markets if m in set(panel["market"].unique()) or _idx_key(m) in bars)
    cal = market_calendars(bars, markets)
    master = pd.DatetimeIndex(sorted(set().union(*[set(c) for c in cal.values()])))

    p = panel.copy()
    p["date"] = pd.to_datetime(p["date"]).dt.normalize()
    if "eligible" not in p.columns:
        p["eligible"] = True
    if "regime" not in p.columns:
        p["regime"] = "bull"
    if "adv_usd" not in p.columns:
        p["adv_usd"] = np.nan
    if "sigma20" not in p.columns:
        p["sigma20"] = np.nan
    if "score_z" not in p.columns:
        p["score_z"] = 0.0
    p = p.sort_values(["date", "market", "ticker"])
    by_date = {d: g for d, g in p.groupby("date", sort=False)}
    pct_lookup = p.set_index(["date", "ticker"])["score_pct"].to_dict()
    regime_by_dm = p.drop_duplicates(["date", "market"]).set_index(["date", "market"])["regime"].to_dict()

    # bar arrays per ticker for fast lookup
    bar_idx = {t: pd.DatetimeIndex(df.index).normalize() for t, df in bars.items()}

    def bar_pos(t, d):
        idx = bar_idx.get(t)
        if idx is None:
            return None
        pos = idx.searchsorted(pd.Timestamp(d))
        return int(pos) if pos < len(idx) and idx[pos] == pd.Timestamp(d) else None

    def open_at(t, d, market):
        pos = bar_pos(t, d)
        return np.nan if pos is None else fill_price(bars[t], pos, market)

    def close_at(t, d):
        pos = bar_pos(t, d)
        return np.nan if pos is None else float(bars[t]["Close"].iloc[pos])

    def last_close_before(t, d):
        idx = bar_idx[t]
        pos = idx.searchsorted(pd.Timestamp(d), side="right") - 1
        while pos >= 0:
            c = bars[t]["Close"].iloc[pos]
            if np.isfinite(c):
                return float(c), idx[pos]
            pos -= 1
        return np.nan, None

    def bars_ended_before(t, d):
        idx = bar_idx[t]
        return len(idx) == 0 or idx[-1] < pd.Timestamp(d)

    slot_usd = cfg.capital_usd / cfg.top_n
    cap_per_m = cfg.max_per_market
    if cfg.max_per_market_frac is not None:
        cap_per_m = cfg.top_n if len(markets) == 1 else int(np.ceil(cfg.max_per_market_frac * cfg.top_n))
    rebal = rebalance_dates(master, cfg.rebalance) if cfg.exit_rule == "rebalance" else set()
    rebal_turnover: list[float] = []
    cash = cfg.capital_usd
    positions: dict[str, dict] = {}         # ticker -> position
    pending_entries: list[dict] = []
    pending_exits: list[dict] = []
    cooldown_until: dict[str, pd.Timestamp] = {}
    hedge_notional = {m: 0.0 for m in markets}
    hedge_regime = {m: "bull" for m in markets}
    trades: list[dict] = []
    daily: list[dict] = []
    prev_equity = cfg.capital_usd
    prev_idx_open = {m: np.nan for m in markets}

    def mark(d):
        val = 0.0
        for t, pos in positions.items():
            o = open_at(t, d, pos["market"])
            if np.isfinite(o):
                pos["last_mark"] = o
            val += pos["shares_usd"] * (pos["last_mark"] / pos["entry_px"])
        return val

    def fx(market):
        return XC.FX_TO_USD[market]

    for d in master:
        # ── 1. settle orders whose exec date is d (fills at the OPEN) ──────
        still_pending = []
        for o in pending_entries:
            if o["exec_date"] != d:
                still_pending.append(o); continue
            t, m = o["ticker"], o["market"]
            px = open_at(t, d, m)
            if not np.isfinite(px):
                o["carried"] += 1
                if o["carried"] <= MAX_CARRY:
                    nxt = next_session(cal[m], d)
                    if nxt is not None:
                        o["exec_date"] = nxt; still_pending.append(o)
                continue
            size = float(o.get("slot_usd", slot_usd))
            slip = XC.slippage_side(size, o["adv_usd"], o["sigma20"], m, mult=cfg.slip_mult)
            if not np.isfinite(slip):
                slip = XC.HALF_SPREAD[m] * cfg.slip_mult
            fill = XC.entry_fill(px, slip)
            comm = XC.per_side_commission(m) * size
            cash -= size + comm
            positions[t] = dict(ticker=t, market=m, signal_date=o["signal_date"], entry_date=d,
                                entry_px=fill, raw_open=px, shares_usd=size, last_mark=fill,
                                slip_in=slip * size, comm_in=comm, hold=0, rebalances_held=0,
                                participation=(size / o["adv_usd"]) if np.isfinite(o["adv_usd"]) and o["adv_usd"] > 0 else np.nan,
                                regime_at_entry=o["regime"], flagged=o.get("flagged", False),
                                exit_pending=False)
        pending_entries = still_pending

        still_pending = []
        for o in pending_exits:
            if o["exec_date"] != d:
                still_pending.append(o); continue
            t = o["ticker"]; pos = positions.get(t)
            if pos is None:
                continue
            m = pos["market"]
            px = open_at(t, d, m)
            forced = False
            if not np.isfinite(px):
                o["carried"] += 1
                if o["carried"] <= MAX_CARRY and not bars_ended_before(t, d):
                    nxt = next_session(cal[m], d)
                    if nxt is not None:
                        o["exec_date"] = nxt; still_pending.append(o)
                        continue
                px, _ = last_close_before(t, d)
                forced = True
                if not np.isfinite(px):
                    px = pos["last_mark"]
            slip = XC.slippage_side(pos["shares_usd"], o["adv_usd"], o["sigma20"], m, mult=cfg.slip_mult)
            if not np.isfinite(slip):
                slip = XC.HALF_SPREAD[m] * cfg.slip_mult
            if forced:
                slip *= 2.0
            fill = XC.exit_fill(px, slip)
            gross_ret = fill / pos["raw_open"] - 1.0 if np.isfinite(pos["raw_open"]) else np.nan
            proceeds = pos["shares_usd"] * (fill / pos["entry_px"])
            comm = XC.per_side_commission(m) * pos["shares_usd"]
            cash += proceeds - comm
            # Returns per unit notional. gross is the unslipped open-to-open
            # move; slip is what slippage ACTUALLY cost (fills are multiplicative,
            # so this is the exact gap between the raw and the filled ratio, not
            # the sum of the two per-side rates); cost is commission+tax. The
            # identity net == gross - cost - slip then holds to machine precision.
            gross_ratio = px / pos["raw_open"] if np.isfinite(pos["raw_open"]) else np.nan
            net_ratio = fill / pos["entry_px"]
            gross_r = gross_ratio - 1.0
            slip_r = gross_ratio - net_ratio
            cost_r = (pos["comm_in"] + comm) / pos["shares_usd"]
            net_r = net_ratio - 1.0 - cost_r
            trades.append(dict(
                ticker=t, market=m, signal_date=pos["signal_date"], entry_date=pos["entry_date"],
                entry_px=pos["entry_px"], exit_signal_date=o["signal_date"], exit_date=d,
                exit_px=fill, hold=pos["hold"], rebalances_held=pos.get("rebalances_held", 0),
                gross=gross_r, cost=cost_r, slip=slip_r,
                net=net_r, exit_reason=o["reason"] + ("+forced" if forced else ""),
                participation=pos["participation"], regime_at_entry=pos["regime_at_entry"],
                flagged=pos["flagged"]))
            del positions[t]
            cooldown_until[t] = d + pd.Timedelta(days=cfg.cooldown * 2)   # calendar proxy for sessions
        pending_exits = still_pending

        # ── 2. mark to market at the open + hedge P&L ─────────────────────
        long_val = mark(d)
        hedge_pnl = 0.0
        for m in markets:
            k = _idx_key(m) if _idx_key(m) in bars else INDEX_PROXY[m]
            io = open_at(k, d, "US")
            if np.isfinite(io) and np.isfinite(prev_idx_open[m]) and hedge_notional[m] > 0:
                hedge_pnl += -hedge_notional[m] * (io / prev_idx_open[m] - 1.0)
                hedge_pnl -= hedge_notional[m] * HEDGE_EXPENSE_ANNUAL / 252.0
            if np.isfinite(io):
                prev_idx_open[m] = io
        cash += hedge_pnl
        equity = cash + long_val
        ret = equity / prev_equity - 1.0 if prev_equity > 0 else 0.0
        prev_equity = equity

        # ── 3. decisions at the close of d ────────────────────────────────
        g = by_date.get(d)
        # 3a. positions that trade today age by one session
        for t, pos in positions.items():
            if bar_pos(t, d) is not None:
                pos["hold"] += 1
        # 3r. rebalance mode: decisions only on rebalance dates; hold-through
        if cfg.exit_rule == "rebalance":
            is_rb = d in rebal
            pending_tickers = {o["ticker"] for o in pending_exits}
            # delisting can happen any day
            for t, pos in list(positions.items()):
                if t in pending_tickers:
                    continue
                m = pos["market"]
                nxt = next_session(cal[m], d)
                if bar_pos(t, d) is None and bars_ended_before(t, nxt or d):
                    if nxt is None:
                        continue
                    pending_exits.append(dict(ticker=t, signal_date=d, exec_date=nxt, reason="delisted",
                                              carried=0, adv_usd=np.nan, sigma20=np.nan))
                    pos["exit_pending"] = True
                    pending_tickers.add(t)
            if is_rb and g is not None:
                for pos in positions.values():
                    pos["rebalances_held"] = pos.get("rebalances_held", 0) + 1
                held_ok = {t for t, pos in positions.items() if t not in pending_tickers}
                book_notional = sum(positions[t]["shares_usd"] for t in held_ok)
                # forced sells first: hold cap
                sells = {t for t in held_ok if cfg.hold_rebalances is not None
                         and positions[t]["rebalances_held"] >= cfg.hold_rebalances}
                # target set from today's cross-section, held names kept in place
                c = g[g["eligible"].astype(bool) & g["score_pct"].notna()]
                if cfg.random_book:
                    rng = np.random.default_rng(_date_seed(cfg.seed, d))
                    c = c.iloc[rng.permutation(len(c))]
                else:
                    c = c.sort_values(["score_pct", "score_z", "ticker"], ascending=[False, False, True])
                target, per_m = [], {m: 0 for m in markets}
                size_now = (prev_equity / cfg.top_n) if cfg.size_at_entry == "equity" else slot_usd
                for _, r in c.iterrows():
                    if len(target) >= cfg.top_n:
                        break
                    t, m = r["ticker"], r["market"]
                    if t in sells:
                        continue
                    if per_m.get(m, 0) >= cap_per_m:
                        continue
                    if t not in held_ok and not XC.liquidity_ok(size_now, r["adv_usd"], cfg.max_participation):
                        continue
                    target.append(t); per_m[m] = per_m.get(m, 0) + 1
                tset = set(target)
                for t in held_ok:
                    if t in tset or t in sells:
                        continue
                    if positions[t]["rebalances_held"] >= cfg.min_hold_rebalances:
                        sells.add(t)
                sold_notional = 0.0
                for t in sells:
                    m = positions[t]["market"]
                    nxt = next_session(cal[m], d)
                    if nxt is None:
                        continue
                    row = g[g["ticker"] == t]
                    adv = float(row["adv_usd"].iloc[0]) if len(row) else np.nan
                    sig = float(row["sigma20"].iloc[0]) if len(row) else np.nan
                    reason = "hold_cap" if (cfg.hold_rebalances is not None and positions[t]["rebalances_held"] >= cfg.hold_rebalances) else "rebalance"
                    pending_exits.append(dict(ticker=t, signal_date=d, exec_date=nxt, reason=reason,
                                              carried=0, adv_usd=adv, sigma20=sig))
                    positions[t]["exit_pending"] = True
                    sold_notional += positions[t]["shares_usd"]
                rebal_turnover.append(sold_notional / book_notional if book_notional > 0 else np.nan)
                keep = (held_ok - sells)
                free = cfg.top_n - len(keep)
                for t in target:
                    if free <= 0:
                        break
                    if t in keep:
                        continue
                    r = c[c["ticker"] == t].iloc[0]
                    m = r["market"]
                    nxt = d
                    for _ in range(max(1, int(cfg.entry_delay))):
                        nxt = next_session(cal[m], nxt)
                        if nxt is None:
                            break
                    if nxt is None:
                        continue
                    pending_entries.append(dict(ticker=t, market=m, signal_date=d, exec_date=nxt, carried=0,
                                                adv_usd=float(r["adv_usd"]), sigma20=float(r["sigma20"]),
                                                regime=str(r["regime"]), flagged=bool(r.get("flagged", False)),
                                                slot_usd=size_now))
                    free -= 1
            g = None                          # skip the rolling 3b/3c below
        # 3b. exits
        pending_tickers = {o["ticker"] for o in pending_exits}
        for t, pos in (list(positions.items()) if cfg.exit_rule != "rebalance" else []):
            if t in pending_tickers:
                continue
            m = pos["market"]
            if bar_pos(t, d) is None and not bars_ended_before(t, next_session(cal[m], d) or d):
                continue                      # market closed today for this name
            reason = None
            if bars_ended_before(t, next_session(cal[m], d) or d) and bar_pos(t, d) is None:
                reason = "delisted"
            elif cfg.exit_rule == "fixed":
                if pos["hold"] >= cfg.fixed_hold:
                    reason = f"fixed{cfg.fixed_hold}"
            else:
                pct = pct_lookup.get((d, t), np.nan)
                if pos["hold"] >= cfg.max_hold:
                    reason = "max_hold"
                elif pos["hold"] >= cfg.min_hold and np.isfinite(pct) and pct < cfg.exit_pct:
                    reason = "signal"
            if reason:
                nxt = next_session(cal[m], d)
                if nxt is None:
                    continue
                row = g[g["ticker"] == t] if g is not None else None
                adv = float(row["adv_usd"].iloc[0]) if row is not None and len(row) else np.nan
                sig = float(row["sigma20"].iloc[0]) if row is not None and len(row) else np.nan
                pending_exits.append(dict(ticker=t, signal_date=d, exec_date=nxt, reason=reason,
                                          carried=0, adv_usd=adv, sigma20=sig))
                pos["exit_pending"] = True
        # 3c. entries into free slots
        n_open = len(positions) + len(pending_entries)
        free = cfg.top_n - n_open
        if g is not None and free > 0:
            held = set(positions) | {o["ticker"] for o in pending_entries}
            per_m = {m: 0 for m in markets}
            for t, pos in positions.items():
                per_m[pos["market"]] = per_m.get(pos["market"], 0) + 1
            for o in pending_entries:
                per_m[o["market"]] = per_m.get(o["market"], 0) + 1
            c = g[g["eligible"].astype(bool) & ~g["ticker"].isin(held)]
            c = c[c["score_pct"].notna()]
            c = c[[not (cooldown_until.get(t) is not None and cooldown_until[t] > d) for t in c["ticker"]]]
            if len(c):
                if cfg.random_book:
                    rng = np.random.default_rng(_date_seed(cfg.seed, d))
                    order = rng.permutation(len(c))
                    c = c.iloc[order]
                else:
                    c = c.sort_values(["score_pct", "score_z", "ticker"], ascending=[False, False, True])
                for _, r in c.iterrows():
                    if free <= 0:
                        break
                    m = r["market"]
                    if per_m.get(m, 0) >= cap_per_m:
                        continue
                    if not XC.liquidity_ok(slot_usd, r["adv_usd"], cfg.max_participation):
                        continue
                    nxt = d
                    for _ in range(max(1, int(cfg.entry_delay))):
                        nxt = next_session(cal[m], nxt)
                        if nxt is None:
                            break
                    if nxt is None:
                        continue
                    pending_entries.append(dict(ticker=r["ticker"], market=m, signal_date=d, exec_date=nxt,
                                                carried=0, adv_usd=float(r["adv_usd"]),
                                                sigma20=float(r["sigma20"]), regime=str(r["regime"]),
                                                flagged=bool(r.get("flagged", False))))
                    per_m[m] = per_m.get(m, 0) + 1
                    free -= 1
        # 3d. hedge rebalance on regime / sleeve change
        if cfg.hedge:
            for m in markets:
                reg = regime_by_dm.get((d, m), hedge_regime[m])
                hedge_regime[m] = reg
                target = sum(pos["shares_usd"] for pos in positions.values() if pos["market"] == m) if reg == "bear" else 0.0
                delta = abs(target - hedge_notional[m])
                if delta > 1e-9:
                    cash -= XC.per_side_commission(m) * delta
                    hedge_notional[m] = target

        daily.append(dict(date=d, equity=equity, ret=ret, cash=cash, n_open=len(positions),
                          hedge_notional=sum(hedge_notional.values()),
                          **{f"notional_{m}": sum(pos["shares_usd"] for pos in positions.values() if pos["market"] == m) for m in markets}))

    if not daily:
        daily_df = pd.DataFrame(columns=["equity", "ret", "cash", "n_open", "hedge_notional"]).rename_axis("date")
        daily_df.attrs["rebal_turnover"] = rebal_turnover
    else:
        daily_df = pd.DataFrame(daily).set_index("date")
    daily_df.attrs["rebal_turnover"] = rebal_turnover
    trades_df = pd.DataFrame(trades, columns=["ticker", "market", "signal_date", "entry_date", "entry_px",
                                              "exit_signal_date", "exit_date", "exit_px", "hold", "rebalances_held", "gross",
                                              "cost", "slip", "net", "exit_reason", "participation",
                                              "regime_at_entry", "flagged"]) if not trades else pd.DataFrame(trades)
    summary = summarize(daily_df, trades_df, cfg)
    return SimResult(daily=daily_df, trades=trades_df, summary=summary, cfg=cfg)


def summarize(daily: pd.DataFrame, trades: pd.DataFrame, cfg: SimConfig) -> dict:
    r = daily["ret"].to_numpy(float) if len(daily) else np.array([])
    n_tr = len(trades)
    wins = int((trades["net"] > 0).sum()) if n_tr else 0
    wr, wlo, whi = ST.wilson_ci(wins, n_tr) if n_tr else (np.nan, np.nan, np.nan)
    years = max(len(daily) / 252.0, 1e-9)
    gross_turnover = (n_tr * (cfg.capital_usd / cfg.top_n)) / cfg.capital_usd / years if n_tr else 0.0
    return dict(
        n_trades=n_tr, win_rate=wr, win_lo=wlo, win_hi=whi,
        mean_net=float(trades["net"].mean()) if n_tr else np.nan,
        sharpe_ann=ST.sharpe_annualized(r), max_dd=ST.max_drawdown(r),
        cagr=float((daily["equity"].iloc[-1] / daily["equity"].iloc[0]) ** (1 / years) - 1) if len(daily) > 1 else np.nan,
        exposure=float((daily["n_open"] / cfg.top_n).mean()) if len(daily) else np.nan,
        trades_per_year=n_tr / years,
        cost_drag_per_year=float((trades["cost"] + trades["slip"]).sum() / cfg.top_n / years) if n_tr else 0.0,
        round_trips_per_slot_year=gross_turnover,
        forced_exits=int(trades["exit_reason"].str.contains("forced|delisted").sum()) if n_tr else 0,
        avg_hold=float(trades["hold"].mean()) if n_tr else np.nan,
        n_rebalances=len(daily.attrs.get("rebal_turnover", [])),
        turnover_per_rebalance=float(np.nanmean(daily.attrs["rebal_turnover"])) if daily.attrs.get("rebal_turnover") else np.nan,
        avg_hold_rebalances=float(trades["rebalances_held"].mean()) if n_tr and "rebalances_held" in trades else np.nan,
    )

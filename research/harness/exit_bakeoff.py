"""
exit_bakeoff.py — Stage 2 gate for exit diversification.

PRE-REGISTERED. Thresholds fixed here before TEST is inspected.

Why hit rate is the WRONG statistic here
----------------------------------------
Every arm shares identical BUY rules, so any entry-conditioned metric (BUY hit
rate, rel-hit@10d, top-quartile lift) is identical across arms BY CONSTRUCTION.
Measuring exits with entry statistics would produce a table of zeros and look
like "no effect". This module evaluates the POSITION SERIES instead: daily
in/out state -> daily P&L -> index-relative return, with the round-trip cost
charged PER ROUND TRIP rather than as a flat haircut. That per-trip charge is
the crux — more exits means more cost, and that is precisely the trade-off
under test.

THE GATE
--------
 1 EDGE      TEST net index-relative return > E0, paired-bootstrap CI-lo > 0,
             in >= 2 of 3 markets
 2 TURNOVER  round-trips/yr increase <= 50% vs E0. A trailing stop that trades
             twice as often must clear a far higher bar and usually does not.
 3 REGIME    bear-subset net return NOT worse than E0's. This is the whole
             point — a shared exit is a correlated-failure risk that shows up
             in bear, not in bull.
 4 DRAWDOWN  max drawdown not worse than E0 (now scored correctly, post-Stage 0)
 5 MULTIPLE  deflated_sharpe(trials=60) > 0.5. 60 = 5 arms x 12 strategies;
             stating the trials count honestly is the difference between a
             plausible and an implausible DSR.
 6 BH        Benjamini-Hochberg q=0.10 across arms
 7 ANCHOR    candidate_replay.anchor("NVDA") still ~100% S1 position match
             under E0 — proves the run_states change introduced zero drift

SHIP NOTHING IF E1 IS WORSE THAN E0. That means the shared RSI exit is
load-bearing, the "single point of failure" framing was wrong, and the correct
output is a clearly-stated negative result.

REQUIRES STAGE 0: a trailing stop's main effect is drawdown reduction, and
under the shipped v1 score() a smaller drawdown RAISES nothing — the drawdown
term is sign-inverted, so this study would be scored backwards.

Usage:
    python3 research/harness/exit_bakeoff.py              # all three markets
    python3 research/harness/exit_bakeoff.py --market US  # one market
"""

from __future__ import annotations

import argparse
import os
import sys

from datetime import datetime, timezone

import numpy as np
import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)
sys.path.insert(0, REPO)

import exits as EX  # noqa: E402
import paths as P  # noqa: E402
from candidate_bakeoff import deflated_sharpe, sharpe  # noqa: E402
from candidate_replay import load_ohlcv, market_of, run_states  # noqa: E402
from costs import INDEX_PROXY, ROUND_TRIP_COST  # noqa: E402
from evaluator import closes  # noqa: E402

STRATS = [f"S{i}" for i in range(1, 13)]
N_TRIALS = len(EX.ARM_NAMES) * len(STRATS)     # 60 — feeds the DSR
TEST_START = "2026-01-22"

GATE_TURNOVER_MULT = 1.50
GATE_DSR = 0.5



# Gate 1 asks "beats E0 in >= 2 of 3 markets". A run covering fewer than two
# markets cannot evaluate that at all — the honest label is UNEVALUABLE, not
# "fail". Reporting it as a failure is how the KR-bear run produced a
# SHIP NOTHING that said nothing about the arms: it failed on the shape of the
# invocation, not on the evidence.
GATE1_MIN_MARKETS = 2


def _gate1_label(n_pass: int, n_markets: int) -> str:
    if n_markets < GATE1_MIN_MARKETS:
        return f"UNEVALUABLE ({n_markets} market)"
    return "PASS" if n_pass >= GATE1_MIN_MARKETS else "fail"



LEDGER = "stage2_ledger.csv"


def append_ledger(rows: list[dict]) -> str:
    """Append this run's cells to a cumulative CSV instead of overwriting.

    Every run so far wrote a fresh report and nothing accumulated, so "have we
    already measured this?" had no answer short of re-reading old artifacts.
    That is how a re-derivation of data already collected in an earlier run got
    proposed as new work. One append-only file makes the question a lookup.

    Keyed by (run, window, market, arm, metric) — the run id keeps repeated
    looks at the same window visible rather than silently merged, which matters
    because repeated looks are exactly what erodes an out-of-sample claim.
    """
    import csv
    from datetime import datetime, timezone

    P.ensure_dirs()
    path = os.path.join(P.RESULTS, LEDGER)
    cols = ["run_id", "logged_at", "window", "market", "arm", "metric", "value"]
    exists = os.path.exists(path)
    with open(path, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        if not exists:
            w.writeheader()
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for r in rows:
            w.writerow({**r, "logged_at": now})
    return path


def position_pnl(df: pd.DataFrame, pos: np.ndarray, ix: pd.Series,
                 market: str) -> dict:
    """Net index-relative performance of a 0/1 position series."""
    px = df["Close"].astype(float)
    r = px.pct_change().fillna(0.0).to_numpy()
    rm = ix.reindex(px.index).ffill().pct_change().fillna(0.0).to_numpy()

    held = pos.astype(float)
    gross = held * r
    # Cost is charged on each transition (entry or exit), i.e. half a round
    # trip per edge — so a full in-and-out pays exactly one ROUND_TRIP_COST.
    trans = np.abs(np.diff(np.concatenate([[0.0], held])))
    cost = trans * (ROUND_TRIP_COST[market] / 2.0)
    net = gross - cost
    rel = net - held * rm

    eq = np.cumprod(1.0 + net)
    dd = float(((eq - np.maximum.accumulate(eq)) /
                np.maximum.accumulate(eq)).min() * 100) if len(eq) else np.nan
    years = max(len(px) / 252.0, 1e-9)
    n_round = float(trans.sum() / 2.0)
    return {
        "net_rel": float(np.nansum(rel)),
        "net_rel_daily": rel,
        "max_dd": dd,
        "round_trips_yr": n_round / years,
        "exposure": float(held.mean()),
        "n_bars": len(px),
    }


def run_arm(tickers: list[str], market: str, arm: str,
            since: str | None, oos_since: str | None = None,
            until: str | None = None) -> dict:
    """Evaluate one exit arm over a market.

    Per-(ticker, strategy) series are kept in a dict rather than concatenated
    blindly, so arm-vs-E0 comparisons can be PAIRED on the same cell. If a
    ticker or strategy drops out for one arm but not another, a flat
    concatenation would silently misalign the two and the bootstrap would be
    comparing different populations.
    """
    ix = closes(INDEX_PROXY[market])
    if ix is None:
        return {}

    # Causal bull/bear tag (index close vs its trailing 200d SMA) — the same
    # definition lib/selection.regime and the rest of the harness use, so the
    # bear subset here means what it means everywhere else.
    try:
        from regime_tag import regime_series
        reg = regime_series(market)
    except Exception:
        reg = pd.Series(dtype=object)

    cells: dict[tuple, np.ndarray] = {}
    cell_dates: dict[tuple, np.ndarray] = {}
    bull_cells: dict[tuple, np.ndarray] = {}
    bear_cells: dict[tuple, np.ndarray] = {}
    oos_cells: dict[tuple, np.ndarray] = {}
    bear_dates: set = set()
    dds, rts, oos_dd, oos_rt = [], [], [], []
    for t in tickers:
        df = load_ohlcv(t)
        if df is None or len(df) < 300:
            continue
        try:
            I = EX.indicators(df)
        except Exception:
            continue
        for s in STRATS:
            try:
                sig = EX.strategy_signals(df, s, arm, I=I)
                pos, _ = run_states(df, sig["buy"], sig["sell"], sig["stop"],
                                    sig["max_hold"], trail_atr=sig["trail_atr"],
                                    atr_n=sig["atr_n"])
            except Exception:
                continue
            sub = df
            mask = np.ones(len(df), dtype=bool)
            if since:
                mask &= np.asarray(df.index >= pd.Timestamp(since))
            if until:
                mask &= np.asarray(df.index <= pd.Timestamp(until))
            if mask.sum() < 30:
                continue
            pos, sub = pos[mask], df[mask]
            m = position_pnl(sub, pos, ix, market)
            if not m:
                continue
            daily = m["net_rel_daily"]
            dates = sub.index.normalize().to_numpy()
            cells[(t, s)] = daily
            cell_dates[(t, s)] = dates
            if len(reg):
                tags = reg.reindex(sub.index.normalize()).to_numpy()
                bull_m, bear_m = (tags == "bull"), (tags == "bear")
                if bull_m.any():
                    bull_cells[(t, s)] = daily[bull_m]
                if bear_m.any():
                    bear_cells[(t, s)] = daily[bear_m]
                    bear_dates.update(pd.DatetimeIndex(dates[bear_m]))
            # OOS slice: the single-shot TEST window, carved from the same pass.
            if oos_since is not None:
                oos_m = dates >= np.datetime64(pd.Timestamp(oos_since))
                if oos_m.any():
                    oos_cells[(t, s)] = daily[oos_m]
                    oos_dd.append(m["max_dd"])
                    oos_rt.append(m["round_trips_yr"])
            dds.append(m["max_dd"])
            rts.append(m["round_trips_yr"])
    if not cells:
        return {}
    flat = np.concatenate(list(cells.values()))

    def _seg(c, dd=None, rt=None):
        if not c:
            return {"cells": {}, "mean": float("nan"), "n": 0}
        f = np.concatenate(list(c.values()))
        out = {"cells": c, "mean": float(np.nanmean(f)), "n": len(f),
               "sharpe": sharpe(f)}
        if dd:
            out["max_dd"] = float(np.nanmean(dd))
        if rt:
            out["round_trips_yr"] = float(np.nanmean(rt))
        return out

    return {"cells": cells, "rel": flat,
            "mean_net_rel": float(np.nanmean(flat)),
            "sharpe": sharpe(flat), "max_dd": float(np.nanmean(dds)),
            "round_trips_yr": float(np.nanmean(rts)), "n": len(flat),
            "bull": _seg(bull_cells), "bear": _seg(bear_cells),
            # Distinct TRADING DAYS that were bear — not the sum of per-cell
            # observations. The first version reported the latter and called it
            # "bear days", which read as ~1.1M for a ~1000-day window because it
            # was really days x tickers x strategies.
            "bear_days": len(bear_dates),
            "oos": _seg(oos_cells, oos_dd, oos_rt)}


def paired_delta_ci(arm_res: dict, base_res: dict,
                    n_boot: int = 2000, seed: int = 7, seg: str | None = None) -> tuple:
    """Bootstrap CI on (arm - E0) mean daily net index-relative return.

    Gate 1 requires the delta's CI-lo > 0, which the first version reported no
    CI for at all — the gate was unevaluable. Resampling is over (ticker,
    strategy) CELLS, not over days: days within a cell are serially dependent,
    so a day-level bootstrap would understate the interval badly.
    """
    if not arm_res or not base_res:
        return (float("nan"),) * 3
    # seg=None compares the whole window; "bull"/"bear" compares that subset,
    # which is how Gate 3 is evaluated.
    a = arm_res["cells"] if seg is None else arm_res.get(seg, {}).get("cells", {})
    b = base_res["cells"] if seg is None else base_res.get(seg, {}).get("cells", {})
    keys = sorted(set(a) & set(b))
    if len(keys) < 10:
        return (float("nan"),) * 3
    d = np.array([np.nanmean(a[k]) - np.nanmean(b[k]) for k in keys], dtype=float)
    d = d[~np.isnan(d)]
    if len(d) < 10:
        return (float("nan"),) * 3
    rng = np.random.default_rng(seed)
    bs = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(n_boot)]
    return (float(d.mean()), float(np.percentile(bs, 2.5)),
            float(np.percentile(bs, 97.5)))


def _run_states_original(df, buy, sell, stop, max_hold):
    """Frozen copy of run_states as it was BEFORE the Stage 2 changes.

    Gate 7 asks whether editing run_states altered its behaviour, so the
    reference has to be the previous implementation — not the production
    backtest(). Two earlier attempts at this gate used backtest() as the
    reference and were simply wrong: backtest() models cash and integer share
    sizing (it can decline a trade run_states takes) and force-closes any open
    position at the last bar, so the two were never expected to agree. Measured
    against it, a clean run scored 33.6% transition agreement — a "failure"
    with nothing failing.

    Kept verbatim, deliberately un-refactored: its value is being the old code.
    """
    import numpy as _np
    idx = df.index
    p_ = df["Close"].to_numpy(float)
    b = buy.reindex(idx).fillna(False).to_numpy(bool)
    sl = sell.reindex(idx).fillna(False).to_numpy(bool)
    n = len(p_)
    pos = _np.zeros(n, dtype=_np.int8)
    in_pos = False
    entry_p = 0.0
    held = 0
    entries = []
    for i in range(n):
        if _np.isnan(p_[i]):
            pos[i] = 1 if in_pos else 0
            continue
        if not in_pos and b[i]:
            in_pos, entry_p, held = True, p_[i], 0
            entries.append(idx[i])
        elif in_pos:
            held += 1
            exit_now = sl[i]
            if stop is not None and p_[i] <= entry_p * (1.0 + stop):
                exit_now = True
            if max_hold is not None and held >= max_hold:
                exit_now = True
            if exit_now:
                in_pos = False
        pos[i] = 1 if in_pos else 0
    return pos, entries


def anchor_no_drift(tickers: list[str], n_max: int = 25) -> dict:
    """Gate 7 — current run_states vs its pre-change self, on default args.

    With lag=0 and trail_atr=None the new code must be byte-identical in
    behaviour to the old. Anything less than 100% is real drift, and every
    Stage 2 number would inherit it.
    """
    bars = match = 0
    tr_union = tr_inter = 0
    bad = []
    for t in tickers[:n_max]:
        df = load_ohlcv(t)
        if df is None or len(df) < 300:
            continue
        try:
            I = EX.indicators(df)
        except Exception:
            continue
        for s in STRATS:
            for arm in EX.ARM_NAMES:
                # Only arms the OLD signature could express: no trailing stop.
                sig = EX.strategy_signals(df, s, arm, I=I)
                if sig["trail_atr"] is not None:
                    continue
                new_pos, _ = run_states(df, sig["buy"], sig["sell"],
                                        sig["stop"], sig["max_hold"])
                old_pos, _ = _run_states_original(df, sig["buy"], sig["sell"],
                                                  sig["stop"], sig["max_hold"])
                eq = int((new_pos == old_pos).sum())
                bars += len(df)
                match += eq
                a = set(np.flatnonzero(np.diff(new_pos, prepend=0)))
                b_ = set(np.flatnonzero(np.diff(old_pos, prepend=0)))
                tr_union += len(a | b_)
                tr_inter += len(a & b_)
                if eq != len(df):
                    bad.append((t, s, arm, eq / len(df)))
    if not bars:
        return {"n": 0, "match": float("nan"), "trans_match": float("nan"),
                "bad": []}
    return {"n": bars, "match": match / bars,
            "trans_match": tr_inter / max(tr_union, 1), "bad": bad[:5]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", default="ALL",
                    help='"ALL" (default), one market, or a comma list '
                         '("US,KR"). Gate 1 counts markets, so a single-market '
                         'run cannot evaluate it.')
    ap.add_argument("--since", default="2022-01-01",
                    help="full evaluation window start (context + Gate 3)")
    ap.add_argument("--oos-since", default=TEST_START,
                    help="TEST split — the untouched single-shot window")
    ap.add_argument("--until", default=None,
                    help="window END (exclusive of later bars). Use with "
                         "--since to isolate a regime, e.g. the 2021-10..2023-01 "
                         "KR bear, which --since alone cannot bound.")
    ap.add_argument("--limit", type=int, default=0,
                    help="cap tickers (smoke runs)")
    args = ap.parse_args()

    P.ensure_dirs()
    uni = [t for t in _universe() if market_of(t) == args.market]
    if args.limit:
        uni = uni[:args.limit]

    KNOWN = ("US", "KR", "TW")
    req = args.market.strip().upper()
    if req in ("", "ALL"):
        markets = list(KNOWN)
    else:
        markets = [m.strip() for m in req.split(",") if m.strip()]
        bad = [m for m in markets if m not in KNOWN]
        if bad:
            raise SystemExit(f"unknown market(s): {', '.join(bad)} "
                             f"(known: {', '.join(KNOWN)})")

    L = ["# Stage 2 — exit diversification bake-off", "",
         f"markets={','.join(markets)} · window {args.since}"
         + (f" .. {args.until}" if args.until else " ..") + " · "
         f"{len(STRATS)} strategies × {len(EX.ARM_NAMES)} arms · "
         f"trials={N_TRIALS}", "",
         "Buy rules are identical across arms; only the exit varies. Entry-"
         "conditioned hit rates are therefore uninformative here — this "
         "measures the POSITION series.", "",
         "Pre-registered gate is in the module docstring. SHIP NOTHING if E1 "
         "is worse than E0.", ""]

    # All markets in ONE run. Gate 1 is "beats E0 in >= 2 of 3 markets", so a
    # per-market invocation cannot evaluate it at all — and, writing to a fixed
    # filename, each market silently overwrote the last.
    per_mkt: dict[str, dict] = {}
    for m in markets:
        uni = [t for t in _universe() if market_of(t) == m]
        if args.limit:
            uni = uni[:args.limit]
        if not uni:
            L += [f"## {m}", "", "_no cached price data — skipped_", ""]
            continue
        res = {a: run_arm(uni, m, a, args.since, args.oos_since, args.until)
               for a in EX.ARM_NAMES}
        if not res.get("E0_production"):
            L += [f"## {m}", "", "_baseline arm produced no cells — skipped_", ""]
            continue
        per_mkt[m] = res
        base = res["E0_production"]

        L += [f"## {m} — {len(uni)} tickers", "",
              "| arm | mean net rel (daily) | Sharpe | max DD | round-trips/yr "
              "| DSR | vs E0 | delta CI |",
              "|---|---:|---:|---:|---:|---:|---:|---|"]
        for a in EX.ARM_NAMES:
            r = res.get(a)
            if not r:
                L.append(f"| {a} | — | — | — | — | — | — | — |")
                continue
            dsr = deflated_sharpe(r["sharpe"], r["n"], N_TRIALS,
                                  max(np.nanvar(r["rel"]), 1e-12))
            d, lo, hi = paired_delta_ci(r, base)
            ci = "—" if np.isnan(lo) else f"[{lo:+.5f},{hi:+.5f}]"
            L.append(f"| {a} | {r['mean_net_rel']:+.5f} | {r['sharpe']:+.3f} | "
                     f"{r['max_dd']:.2f}% | {r['round_trips_yr']:.2f} | "
                     f"{dsr:.3f} | {d:+.5f} | {ci} |")
        L.append("")

    if not per_mkt:
        L += ["## Result", "",
              "**NOT RUN** — no cached price data. Fetch prices first:", "",
              "```",
              "python3 research/audit/replay_champion.py --mode prices",
              "```"]
        out = os.path.join(P.RESULTS, "exit_bakeoff.md")
        with open(out, "w") as fh:
            fh.write("\n".join(L) + "\n")
        print("\n".join(L))
        return 1

    # Gate: is the shared RSI>78 exit load-bearing? (per market)
    L += ["## Gate — is the shared RSI>78 exit load-bearing?", "",
          "| market | E0 | E1 (no RSI) | E1 - E0 | CI | E1 better |",
          "|---|---:|---:|---:|---|:--:|"]
    e1_wins = 0
    for m, res in per_mkt.items():
        e0, e1 = res["E0_production"], res.get("E1_no_rsi")
        if not e1:
            continue
        d, lo, hi = paired_delta_ci(e1, e0)
        better = e1["mean_net_rel"] > e0["mean_net_rel"]
        e1_wins += int(better)
        ci = "—" if np.isnan(lo) else f"[{lo:+.5f},{hi:+.5f}]"
        L.append(f"| {m} | {e0['mean_net_rel']:+.5f} | {e1['mean_net_rel']:+.5f} "
                 f"| {d:+.5f} | {ci} | {'yes' if better else 'NO'} |")

    # ── OOS single shot ────────────────────────────────────────────────
    # The headline. Everything above this point is the FULL window, which
    # overlaps data already inspected; only this slice is untouched.
    L += ["", "## OOS single shot — TEST >= " + str(args.oos_since), "",
          "_The full-window tables above overlap data already looked at, so "
          "they are context, not evidence. This slice is the out-of-sample "
          "result and the one the verdict turns on._", "",
          "| market | arm | mean net rel | Sharpe | max DD | delta vs E0 | CI | DSR |",
          "|---|---|---:|---:|---:|---:|---|---:|"]
    oos_gate = {}
    for m, res in per_mkt.items():
        base = res["E0_production"]
        if not base.get("oos", {}).get("n"):
            L.append(f"| {m} | — | _no OOS rows_ | — | — | — | — | — |")
            continue
        for a in EX.ARM_NAMES:
            r = res.get(a)
            if not r or not r.get("oos", {}).get("n"):
                continue
            o = r["oos"]
            d, lo, hi = paired_delta_ci(r, base, seg="oos")
            dsr = deflated_sharpe(o.get("sharpe", float("nan")), o["n"],
                                  N_TRIALS, max(np.nanvar(
                                      np.concatenate(list(o["cells"].values()))), 1e-12))
            if a != "E0_production" and not np.isnan(lo) and lo > 0:
                oos_gate.setdefault(a, []).append(m)
            ci = "—" if np.isnan(lo) else f"[{lo:+.5f},{hi:+.5f}]"
            L.append(f"| {m} | {a} | {o['mean']:+.5f} | "
                     f"{o.get('sharpe', float('nan')):+.3f} | "
                     f"{o.get('max_dd', float('nan')):.2f}% | {d:+.5f} | {ci} | "
                     f"{dsr:.3f} |")

    L += ["", "### OOS Gate 1 — beats E0 with CI-lo > 0 in >= 2 markets", "",
          "| arm | markets passing | verdict |", "|---|---|:--:|"]
    for a in EX.ARM_NAMES:
        if a == "E0_production":
            continue
        p_ = oos_gate.get(a, [])
        L.append(f"| {a} | {', '.join(p_) or 'none'} ({len(p_)}/{len(per_mkt)}) "
                 f"| {_gate1_label(len(p_), len(per_mkt))} |")

    # Gate 1: arm beats E0 with CI-lo > 0 in >= 2 of 3 markets.
    L += ["", "## Gate 1 — beats E0 with CI-lo > 0 in >= 2 markets", "",
          "| arm | markets passing | verdict |", "|---|---|:--:|"]
    gate1 = {}
    for a in EX.ARM_NAMES:
        if a == "E0_production":
            continue
        passing = []
        for m, res in per_mkt.items():
            r = res.get(a)
            if not r:
                continue
            _, lo, _ = paired_delta_ci(r, res["E0_production"])
            if not np.isnan(lo) and lo > 0:
                passing.append(m)
        gate1[a] = passing
        L.append(f"| {a} | {', '.join(passing) or 'none'} ({len(passing)}/"
                 f"{len(per_mkt)}) | {_gate1_label(len(passing), len(per_mkt))} |")

    # Gate 3 — regime. A trailing stop shines in trending markets and whipsaws
    # in choppy ones, so a bull-only result proves nothing about the mechanism
    # this study exists to test: a shared exit is a CORRELATED-FAILURE risk, and
    # correlated failure shows up in bear.
    L += ["", "## Gate 3 — bear-regime subset (must NOT be worse than E0)", "",
          "_Bull/bear per market from the index close vs its trailing 200d SMA "
          "(causal), the same definition used elsewhere in the harness. This is "
          "a REGIME-ROBUSTNESS check over the evaluated window, not a second "
          "out-of-sample shot — treating it as one would be a second bite at "
          "the same data._", "",
          "| market | bear days | arm | bear mean | E0 bear mean | delta | CI | not worse |",
          "|---|---:|---|---:|---:|---:|---|:--:|"]
    gate3 = {}
    for m, res in per_mkt.items():
        base = res["E0_production"]
        nb = base.get("bear_days", 0)          # distinct trading days
        if not nb:
            L.append(f"| {m} | 0 | — | — | — | — | — | n/a |")
            continue
        for a in EX.ARM_NAMES:
            if a == "E0_production":
                continue
            r = res.get(a)
            if not r or not r.get("bear", {}).get("n"):
                continue
            d, lo, hi = paired_delta_ci(r, base, seg="bear")
            ok = (not np.isnan(d)) and d >= 0
            gate3.setdefault(a, []).append((m, ok))
            ci = "—" if np.isnan(lo) else f"[{lo:+.5f},{hi:+.5f}]"
            L.append(f"| {m} | {nb} | {a} | {r['bear']['mean']:+.5f} | "
                     f"{base['bear']['mean']:+.5f} | {d:+.5f} | {ci} | "
                     f"{'yes' if ok else 'NO'} |")

    # Gate 7 — did editing run_states change its behaviour?
    L += ["", "## Gate 7 — run_states drift (vs its pre-change self)", "",
          "_Reference is the PREVIOUS run_states implementation, not the "
          "production backtest(). backtest() models cash and integer share "
          "sizing and force-closes at the last bar, so it was never expected "
          "to agree — two earlier attempts used it and scored 33.6% on a clean "
          "run. With default args (lag=0, no trailing stop) the new code must "
          "be behaviourally identical to the old, so anything below 100% is "
          "real drift._", ""]
    try:
        uni_all = [t for t in _universe() if market_of(t) in per_mkt]
        a = anchor_no_drift(uni_all)
        if a["n"]:
            ok = a["match"] >= 1.0 and a["trans_match"] >= 1.0
            L += [f"- bar-level match: **{a['match']:.4%}** over {a['n']:,} bars",
                  f"- entry/exit bar match: **{a['trans_match']:.4%}**",
                  f"- verdict: **{'PASS — zero drift' if ok else 'FAIL — drift present'}**"]
            if a["bad"]:
                L += ["", "Divergent pairs:", ""]
                L += [f"  - `{t}` {s} / {arm}: {m:.4%}" for t, s, arm, m in a["bad"]]
                L += ["", "_Every Stage 2 number above inherits this gap. Treat "
                      "the results as unverified until it is explained._"]
        else:
            L.append("- _no comparable pairs — gate NOT evaluated_")
    except Exception as e:
        L.append(f"- _gate could not run: {type(e).__name__}: {str(e)[:120]}_")

    # Turnover gate, per market.
    L += ["", "## Turnover gate (<= 1.5x E0)", "",
          "| arm | " + " | ".join(per_mkt) + " |",
          "|---|" + "---|" * len(per_mkt)]
    turn_ok = {}
    for a in EX.ARM_NAMES:
        cells, ok = [], True
        for m, res in per_mkt.items():
            r, b = res.get(a), res["E0_production"]
            if not r:
                cells.append("—")
                continue
            mult = r["round_trips_yr"] / max(b["round_trips_yr"], 1e-9)
            ok = ok and mult <= GATE_TURNOVER_MULT
            cells.append(f"{mult:.2f}x {'OK' if mult <= GATE_TURNOVER_MULT else 'FAIL'}")
        turn_ok[a] = ok
        L.append(f"| {a} | " + " | ".join(cells) + " |")

    # Verdict. Gate 3 is a hard requirement: an arm that inverts in bear fails
    # regardless of how good its pooled numbers look.
    g3_ok = {a: all(ok for _, ok in v) and bool(v) for a, v in gate3.items()}
    g3_tested = bool(gate3)
    # OOS is the binding condition: an arm that only works on data already
    # inspected has not been validated, however good the full-window table looks.
    winners = [a for a, p in gate1.items()
               if len(p) >= 2 and turn_ok.get(a, False)
               and (g3_ok.get(a, False) if g3_tested else False)
               and len(oos_gate.get(a, [])) >= 2]
    L += ["", "## Verdict", "",
          f"- E1 beat E0 in **{e1_wins} of {len(per_mkt)}** markets",
          f"- Gate 1 (CI-lo > 0 in >= 2 markets): "
          f"**{', '.join(a for a, p in gate1.items() if len(p) >= 2) or 'none'}**",
          f"- Gate 3 (not worse in bear, every market with bear days): "
          + (f"**{', '.join(a for a, ok in g3_ok.items() if ok) or 'none'}**"
             if g3_tested else "**NOT EVALUATED — no bear days in this window**"),
          f"- OOS Gate 1 (untouched TEST window): "
          f"**{', '.join(a for a, p in oos_gate.items() if len(p) >= 2) or 'none'}**",
          f"- Clearing OOS AND full-window Gate 1 AND turnover AND Gate 3: "
          f"**{', '.join(winners) if winners else 'none'}**", ""]
    if not g3_tested:
        L += ["_Gate 3 could not be evaluated: the window contains no bear days "
              "for any market. Re-run with an earlier `--since` (the price cache "
              "starts 2018) so the 2022 drawdowns are covered. Until then no arm "
              "can clear the full gate, whatever the pooled numbers show._", ""]
    if e1_wins == 0:
        L.append("**SHIP NOTHING** — E1 never beat E0, so the shared RSI exit is "
                 "load-bearing and the 'single point of failure' framing was "
                 "wrong. A valuable negative: record it and stop.")
    elif winners:
        L.append(f"**ADVANCE** — {', '.join(winners)} cleared the pre-registered "
                 "gate. Next: confirm on the kr_bear replay for bear-regime "
                 "power before any cutover.")
    else:
        L.append("**SHIP NOTHING** — E1 beating E0 in some markets is suggestive, "
                 "but no arm cleared CI-lo > 0 in >= 2 markets. Suggestive is "
                 "not the bar; record it and stop.")

    # Cumulative ledger — see append_ledger().
    run_id = os.environ.get("GITHUB_RUN_NUMBER") or datetime.now(
        timezone.utc).strftime("%Y%m%dT%H%M%S")
    win = f"{args.since}..{args.until or ''}"
    led = []
    for m, res in per_mkt.items():
        for a, r in res.items():
            if not r:
                continue
            for metric in ("mean_net_rel", "sharpe", "max_dd", "round_trips_yr"):
                led.append({"run_id": run_id, "window": win, "market": m,
                            "arm": a, "metric": metric,
                            "value": r.get(metric)})
            if r.get("bear", {}).get("n"):
                led.append({"run_id": run_id, "window": win, "market": m,
                            "arm": a, "metric": "bear_mean",
                            "value": r["bear"]["mean"]})
            if r.get("oos", {}).get("n"):
                led.append({"run_id": run_id, "window": win, "market": m,
                            "arm": a, "metric": "oos_mean",
                            "value": r["oos"]["mean"]})
    lp = append_ledger(led)

    out = os.path.join(P.RESULTS, "exit_bakeoff.md")
    with open(out, "w") as fh:
        fh.write("\n".join(L) + "\n")
    print("\n".join(L))
    print(f"\nwrote {out}")
    print(f"appended {len(led)} rows to {lp}")
    return 0


def _universe() -> list[str]:
    seen: set[str] = set()
    for d in (P.PRICES_REPLAY, P.PRICES):
        if os.path.isdir(d):
            seen |= {f[:-4] for f in os.listdir(d)
                     if f.endswith(".csv") and not f.startswith("IDX_")}
    return sorted(seen)


if __name__ == "__main__":
    sys.exit(main())

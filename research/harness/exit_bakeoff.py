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
    python3 research/harness/exit_bakeoff.py --market US
"""

from __future__ import annotations

import argparse
import os
import sys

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
            since: str | None) -> dict:
    ix = closes(INDEX_PROXY[market])
    if ix is None:
        return {}
    rel_all, dds, rts = [], [], []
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
            if since:
                mask = df.index >= pd.Timestamp(since)
                if mask.sum() < 30:
                    continue
                pos, sub = pos[mask], df[mask]
            m = position_pnl(sub, pos, ix, market)
            if not m:
                continue
            rel_all.append(m["net_rel_daily"])
            dds.append(m["max_dd"])
            rts.append(m["round_trips_yr"])
    if not rel_all:
        return {}
    flat = np.concatenate(rel_all)
    return {"rel": flat, "mean_net_rel": float(np.nanmean(flat)),
            "sharpe": sharpe(flat), "max_dd": float(np.nanmean(dds)),
            "round_trips_yr": float(np.nanmean(rts)), "n": len(flat)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", default="US", choices=["US", "KR", "TW"])
    ap.add_argument("--since", default=TEST_START)
    ap.add_argument("--limit", type=int, default=0,
                    help="cap tickers (smoke runs)")
    args = ap.parse_args()

    P.ensure_dirs()
    uni = [t for t in _universe() if market_of(t) == args.market]
    if args.limit:
        uni = uni[:args.limit]

    L = ["# Stage 2 — exit diversification bake-off", "",
         f"market={args.market} · TEST >= {args.since} · {len(uni)} tickers × "
         f"{len(STRATS)} strategies × {len(EX.ARM_NAMES)} arms · "
         f"trials={N_TRIALS}", "",
         "Buy rules are identical across arms; only the exit varies. Entry-"
         "conditioned hit rates are therefore uninformative here — this "
         "measures the POSITION series.", "",
         "Pre-registered gate is in the module docstring. SHIP NOTHING if E1 "
         "is worse than E0.", ""]

    if not uni:
        L += ["## Result", "",
              "**NOT RUN** — no cached price data. Regenerate first:", "",
              "```", "python3 research/audit/replay_champion.py --mode extend --workers 6",
              "python3 research/audit/replay_champion.py --mode extend --consolidate", "```"]
        out = os.path.join(P.RESULTS, "exit_bakeoff.md")
        with open(out, "w") as fh:
            fh.write("\n".join(L) + "\n")
        print("\n".join(L))
        return 1

    res = {a: run_arm(uni, args.market, a, args.since) for a in EX.ARM_NAMES}
    base = res.get("E0_production", {})

    L += ["| arm | mean net rel (daily) | Sharpe | max DD | round-trips/yr | DSR | vs E0 |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    for a in EX.ARM_NAMES:
        r = res.get(a)
        if not r:
            L.append(f"| {a} | — | — | — | — | — | — |")
            continue
        dsr = deflated_sharpe(r["sharpe"], r["n"], N_TRIALS,
                              max(np.nanvar(r["rel"]), 1e-12))
        delta = (r["mean_net_rel"] - base["mean_net_rel"]) if base else np.nan
        L.append(f"| {a} | {r['mean_net_rel']:+.5f} | {r['sharpe']:+.3f} | "
                 f"{r['max_dd']:.2f}% | {r['round_trips_yr']:.2f} | {dsr:.3f} | "
                 f"{delta:+.5f} |")

    e1, e0 = res.get("E1_no_rsi"), base
    L += ["", "## Gate — is the shared RSI>78 exit load-bearing?", ""]
    if e1 and e0:
        better = e1["mean_net_rel"] > e0["mean_net_rel"]
        L += [f"- E1 (no RSI exit) mean net rel **{e1['mean_net_rel']:+.5f}** vs "
              f"E0 **{e0['mean_net_rel']:+.5f}**",
              "", ("- E1 beats E0 → the shared exit is **costing** money; "
                   "diversifying exits is worth pursuing."
                   if better else
                   "- E1 is worse than E0 → the shared exit is **load-bearing**, "
                   "the 'single point of failure' framing was wrong. "
                   "**SHIP NOTHING** — and record this negative, it is valuable.")]
    else:
        L.append("- insufficient data to evaluate E1 vs E0")

    L += ["", "## Turnover gate (<= 1.5x E0)", ""]
    for a in EX.ARM_NAMES:
        r = res.get(a)
        if not r or not base:
            continue
        mult = r["round_trips_yr"] / max(base["round_trips_yr"], 1e-9)
        L.append(f"- `{a}` {r['round_trips_yr']:.2f}/yr = {mult:.2f}x E0 "
                 f"{'PASS' if mult <= GATE_TURNOVER_MULT else 'FAIL'}")

    out = os.path.join(P.RESULTS, "exit_bakeoff.md")
    with open(out, "w") as fh:
        fh.write("\n".join(L) + "\n")
    print("\n".join(L))
    print(f"\nwrote {out}")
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

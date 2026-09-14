"""
score_ab.py — is the selection layer random, or is the OBJECTIVE just broken?

The program's central structural finding is that champion selection is ~random:
realized forward rank 6.2 of 12 against a 6.5 random baseline, and in-sample
score -> next-quarter Spearman rho = 0.064. That argmax runs on
`lib.signal_pro.score()`, which has two defects (see the score() docstring):
the drawdown term is sign-inverted, so the selector PREFERS deeper drawdowns,
and CAGR is unbounded, so one in-sample blow-up turns the composite into
"highest CAGR". So "selection is random" has never actually been measured
against a coherent objective. This module measures it.

PRE-REGISTERED VERDICT RULE (fixed before TEST is inspected)
------------------------------------------------------------
  OBJECTIVE WAS THE PROBLEM
      V2 TEST champ_realized_rank <= 5.70
      AND score->forward-rank rho >= 0.15
      AND compare(V2, V0) rel-hit@10d CI-lo > 0 in >= 2 of 3 markets
  STRUCTURAL, CONFIRMED
      V2 TEST rank in [6.00, 6.50] AND no market with CI-lo > 0
      -> the finding survives a clean objective, which is the strongest
         available justification for the Stage 1 cross-sectional work
  AMBIGUOUS
      anything else — report the numbers, claim nothing, do not gate Stage 1

THE BUG FIXES SHIP REGARDLESS OF THE VERDICT. Correctness is not contingent on
whether it improves a metric. This module decides what we believe about the
selection layer, not whether to fix the engine.

V3_sharpe / V4_calmar are the decisive controls: if a clean single-metric
objective ALSO lands at ~6.5, the composite's brokenness is not the
explanation and the structural finding stands on its own.

Runs entirely offline off the replay grid's persisted score components
(replay_champion.SCORE_COMPONENTS) — no engine re-run, seconds not hours.

Usage:
    python3 research/harness/score_ab.py [--grid extend_all.csv]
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

import paths as P  # noqa: E402
from walkforward import TEST_START, TRAIN_END  # noqa: E402

from lib.signal_pro import CAGR_CAP, score  # noqa: E402

STRATS = [f"S{i}" for i in range(1, 13)]
COMPONENTS = ("cagr", "sharpe", "sortino", "calmar", "max_dd",
              "win_rate", "profit_factor", "n_trades")

# Pre-registered thresholds — see the module docstring.
GATE_RANK_BETTER = 5.70
GATE_RHO = 0.15
GATE_RANK_STRUCTURAL = (6.00, 6.50)


# ── score variants ───────────────────────────────────────────────────────────

def _row_to_r(row: pd.Series, s: str) -> dict:
    return {k: row.get(f"{s}_{k}", np.nan) for k in COMPONENTS}


def v0_shipped(r: dict) -> float:
    return score(r, version="v1")


def v1_dd_fixed(r: dict) -> float:
    """Drawdown sign only — isolates defect #1."""
    return score(r, version="v1") - r["max_dd"] * (-0.3) - 0.3 * abs(r["max_dd"])


def v2_dd_cagr(r: dict) -> float:
    """Both fixes. The pre-registered primary."""
    return score(r, version="v2")


def v3_sharpe(r: dict) -> float:
    """Zero-parameter control."""
    return float(r["sharpe"])


def v4_calmar(r: dict) -> float:
    """Zero-parameter control."""
    return float(min(r["calmar"], 5.0))


VARIANTS = {
    "V0_shipped": v0_shipped,
    "V1_dd_fixed": v1_dd_fixed,
    "V2_dd_cagr": v2_dd_cagr,
    "V3_sharpe": v3_sharpe,
    "V4_calmar": v4_calmar,
}


# ── grid handling ────────────────────────────────────────────────────────────

def load_grid(fname: str = "extend_all.csv") -> pd.DataFrame:
    path = os.path.join(P.REPLAY, fname)
    if not os.path.exists(path):
        raise SystemExit(
            f"missing {path}\n"
            "Regenerate + consolidate first:\n"
            "  python3 research/audit/replay_champion.py --mode extend --workers 6\n"
            "  python3 research/audit/replay_champion.py --mode extend --consolidate")
    g = pd.read_csv(path, dtype={"ticker": str})
    missing = [f"S1_{k}" for k in COMPONENTS if f"S1_{k}" not in g.columns]
    if missing:
        raise SystemExit(
            f"grid lacks persisted score components (e.g. {missing[0]}).\n"
            "This grid predates the component-persistence change in "
            "research/audit/replay_champion.py — regenerate it.")
    return g


def rescore(grid: pd.DataFrame, variant: str) -> pd.DataFrame:
    """Recompute champion / champion_score / state under a score variant."""
    fn = VARIANTS[variant]
    out = grid.copy()
    mat = np.full((len(out), len(STRATS)), np.nan)
    for k, s in enumerate(STRATS):
        if f"{s}_cagr" not in out.columns:
            continue
        sub = out[[f"{s}_{c}" for c in COMPONENTS]].rename(
            columns={f"{s}_{c}": c for c in COMPONENTS})
        mat[:, k] = [fn(rec) if pd.notna(rec.get("sharpe")) else np.nan
                     for rec in sub.to_dict("records")]

    best_k = np.nanargmax(np.where(np.isnan(mat), -np.inf, mat), axis=1)
    out["champion"] = [STRATS[k] for k in best_k]
    out["champion_score"] = mat[np.arange(len(out)), best_k]
    pos = np.column_stack([out[f"{s}_pos"].to_numpy() if f"{s}_pos" in out.columns
                           else np.zeros(len(out)) for s in STRATS])
    out["state"] = np.where(pos[np.arange(len(out)), best_k] == 1, "BUY", "SELL")
    out["_score_mat"] = list(mat)
    return out


# ── metrics ──────────────────────────────────────────────────────────────────

def realized_rank(grid: pd.DataFrame, variant: str) -> dict:
    """Where the chosen champion actually lands in the NEXT cursor's ranking.

    Mirrors replay_analysis.q1_snooping: pick by in-sample score at cursor t,
    then rank all 12 by their realized score at t+1. Random = 6.5 of 12.
    """
    g = rescore(grid, variant).sort_values(["ticker", "date"])
    ranks, ins, fwd = [], [], []
    for _, tg in g.groupby("ticker", sort=False):
        mats = list(tg["_score_mat"])
        champs = list(tg["champion"])
        cscore = list(tg["champion_score"])
        for i in range(len(mats) - 1):
            nxt = np.asarray(mats[i + 1], dtype=float)
            if np.all(np.isnan(nxt)):
                continue
            k = STRATS.index(champs[i])
            if np.isnan(nxt[k]):
                continue
            order = pd.Series(nxt).rank(ascending=False, na_option="bottom")
            ranks.append(float(order.iloc[k]))
            ins.append(cscore[i])
            fwd.append(float(nxt[k]))
    if not ranks:
        return {"n": 0, "mean_rank": np.nan, "rho": np.nan,
                "top3": np.nan, "bot3": np.nan}
    r = np.array(ranks)
    rho = pd.Series(ins).corr(pd.Series(fwd), method="spearman")
    return {"n": len(r), "mean_rank": float(r.mean()), "rho": float(rho),
            "top3": float((r <= 3).mean()), "bot3": float((r >= 10).mean())}


def split(grid: pd.DataFrame, which: str) -> pd.DataFrame:
    d = pd.to_datetime(grid["date"], errors="coerce")
    if which == "train":
        return grid[d < pd.Timestamp(TRAIN_END)]
    if which == "test":
        return grid[d >= pd.Timestamp(TEST_START)]
    return grid


def flip_stream(grid: pd.DataFrame, variant: str) -> pd.DataFrame:
    """Variant's state changes as an evaluator-contract flip stream."""
    g = rescore(grid, variant).sort_values(["ticker", "date"])
    g["prev"] = g.groupby("ticker")["state"].shift(1)
    fl = g[g["prev"].notna() & (g["state"] != g["prev"])].copy()
    fl["to_signal"] = fl["state"]
    return fl[["date", "ticker", "market", "to_signal"]].reset_index(drop=True)


# ── report ───────────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", default="extend_all.csv")
    ap.add_argument("--entry-lag", type=int, default=1,
                    help="evaluator entry lag; 1 is the realistic convention")
    ap.add_argument("--skip-flips", action="store_true",
                    help="rank metrics only (skips price-dependent evaluation)")
    args = ap.parse_args()

    grid = load_grid(args.grid)
    L = ["# Stage 0 — score-variant A/B", "",
         f"grid `{args.grid}` — {len(grid)} rows, {grid.ticker.nunique()} tickers",
         f"TRAIN < {TRAIN_END} · TEST >= {TEST_START} · entry_lag={args.entry_lag} "
         f"· CAGR_CAP={CAGR_CAP}", "",
         "Baselines to beat: champion realized forward rank **6.2** of 12 "
         "(random 6.5); in-sample score -> forward rank rho **0.064**.", "",
         "## Realized forward rank (lower is better; random = 6.50)", "",
         "| variant | split | n | mean rank | rho | top3 | bottom3 |",
         "|---|---|---:|---:|---:|---:|---:|"]

    res: dict[str, dict] = {}
    for v in VARIANTS:
        for sp_name in ("train", "test"):
            m = realized_rank(split(grid, sp_name), v)
            res[f"{v}:{sp_name}"] = m
            L.append(f"| {v} | {sp_name} | {m['n']} | {m['mean_rank']:.3f} | "
                     f"{m['rho']:.4f} | {m['top3']:.1%} | {m['bot3']:.1%} |")

    if not args.skip_flips:
        try:
            from evaluator import compare, enrich
            L += ["", "## BUY index-relative hit @10d vs V0 (paired bootstrap)", "",
                  "| variant | market | delta | CI-lo | CI-hi |", "|---|---|---:|---:|---:|"]
            base = enrich(flip_stream(split(grid, "test"), "V0_shipped"),
                          entry_lag=args.entry_lag)
            for v in VARIANTS:
                if v == "V0_shipped":
                    continue
                cand = enrich(flip_stream(split(grid, "test"), v),
                              entry_lag=args.entry_lag)
                for mkt, d in (compare(cand, base, horizon=10) or {}).items():
                    L.append(f"| {v} | {mkt} | {d.get('delta', float('nan')):+.4f} | "
                             f"{d.get('lo', float('nan')):+.4f} | "
                             f"{d.get('hi', float('nan')):+.4f} |")
        except Exception as e:  # price caches absent -> rank table still stands
            L += ["", f"_flip-stream evaluation skipped: {type(e).__name__}: "
                      f"{str(e)[:160]}_"]

    v2 = res.get("V2_dd_cagr:test", {})
    rank, rho = v2.get("mean_rank", np.nan), v2.get("rho", np.nan)
    if rank <= GATE_RANK_BETTER and rho >= GATE_RHO:
        verdict = ("**OBJECTIVE WAS THE PROBLEM** (pending the >=2-of-3-market "
                   "CI condition) — the selection layer is not random under a "
                   "coherent objective.")
    elif GATE_RANK_STRUCTURAL[0] <= rank <= GATE_RANK_STRUCTURAL[1]:
        verdict = ("**STRUCTURAL, CONFIRMED** — the finding survives a clean "
                   "objective. Quote this in the Stage 1 brief.")
    else:
        verdict = "**AMBIGUOUS** — report, claim nothing, do not gate Stage 1."

    L += ["", "## Verdict", "",
          f"V2 TEST mean rank **{rank:.3f}**, rho **{rho:.4f}**.", "", verdict, "",
          "_The engine bug fixes ship regardless of this verdict; correctness is "
          "not contingent on improving a metric._"]

    P.ensure_dirs()
    out = os.path.join(P.RESULTS, "score_ab.md")
    with open(out, "w") as fh:
        fh.write("\n".join(L) + "\n")
    print("\n".join(L))
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

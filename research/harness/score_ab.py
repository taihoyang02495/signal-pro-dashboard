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

WHAT "REALIZED FORWARD RANK" MEANS HERE
---------------------------------------
At each cursor, pick a champion by in-sample score, then rank all 12 strategies
by the return each would ACTUALLY have earned over the next ~quarter (its
in-position flag times the ticker's realized returns), and report where the
pick landed. Random = 6.5 of 12. This is a port of
`replay_analysis.q1_snooping`, which is where the 6.2 baseline came from, so
the two are directly comparable.

It is deliberately not score persistence. Ranking by the score vector at the
next cursor — which an earlier version of this module did — is close to
tautological: cursors are 5 trading days apart while the backtest window is
three years, so consecutive rankings share ~99% of their input and every
variant scores near rank 1. That number looks like a result and answers
nothing.

Recomputes score variants offline from the replay grid's persisted components
(replay_champion.SCORE_COMPONENTS) — no engine re-run. The realized-return
ranking additionally reads research/data/prices_replay/, and the run aborts
rather than reporting ranks computed over whatever few tickers happen to be
cached.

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

# Forward-evaluation window, matching replay_analysis.q1_snooping so the 6.2 /
# 0.064 baselines are comparable: 13 weekly cursors ~ one quarter, sampled
# every 4th cursor so the windows barely overlap.
QTR = 13
DE_OVERLAP = 4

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

def attach_forward_returns(grid: pd.DataFrame) -> pd.DataFrame:
    """Add `fwd_r`: the ticker's return from cursor i to cursor i+1.

    Same construction as replay_analysis.load(), so the realized-performance
    numbers below are computed on the same footing as the 6.2 / 0.064
    baselines they are compared against.
    """
    g = grid.copy()
    g["date"] = pd.to_datetime(g["date"])
    g = g.sort_values(["ticker", "date"]).reset_index(drop=True)
    out = pd.Series(np.nan, index=g.index)
    for t, tg in g.groupby("ticker", sort=False):
        path = os.path.join(P.PRICES_REPLAY, f"{t}.csv")
        if not os.path.exists(path):
            continue
        px = pd.read_csv(path, index_col=0, parse_dates=True)
        close = px["Close"] if "Close" in px.columns else px.iloc[:, 0]
        c = close.reindex(tg["date"]).to_numpy(dtype=float)
        r = np.full(len(tg), np.nan)
        if len(c) > 1:
            r[:-1] = c[1:] / c[:-1] - 1.0
        out.loc[tg.index] = r
    g["fwd_r"] = out
    return g


def realized_rank(grid: pd.DataFrame, variant: str) -> dict:
    """Where the variant's champion lands in the REALIZED forward ranking.

    A faithful port of replay_analysis.q1_snooping, which is what produced the
    6.2-of-12 baseline: at cursor i, pick by in-sample score; rank all 12 by
    the return each would actually have earned over the next QTR cursors
    (its in-position flag times the ticker's realized returns); report where
    the pick landed. Random = 6.5 of 12.

    This is NOT score persistence. An earlier version of this function ranked
    by the score vector at cursor i+1, which is close to tautological —
    consecutive cursors are 5 trading days apart while the backtest window is
    three years, so ~99% of the window is shared and the ranking barely moves.
    It would have scored every variant near rank 1 and answered a question
    nobody asked. The pre-registered thresholds were written against the
    q1_snooping semantics, so matching it here restores the pre-registration
    rather than bending it.

    `rho` likewise mirrors the baseline: the WITHIN-(ticker, cursor) Spearman
    across the 12 strategies, averaged. A pooled correlation of champion score
    against champion forward return is a different and much weaker statistic,
    dominated by level differences between tickers.
    """
    from scipy.stats import spearmanr

    if "fwd_r" not in grid.columns:
        raise SystemExit("realized_rank needs fwd_r — call attach_forward_returns first")

    g = rescore(grid, variant).sort_values(["ticker", "date"])
    ranks, rhos = [], []
    for _, tg in g.groupby("ticker", sort=False):
        tg = tg.reset_index(drop=True)
        n = len(tg)
        if n < QTR + 1:
            continue
        fr = np.nan_to_num(tg["fwd_r"].to_numpy(dtype=float))
        mats = np.asarray(list(tg["_score_mat"]), dtype=float)
        pos = np.column_stack([
            tg[f"{s}_pos"].to_numpy(dtype=float) if f"{s}_pos" in tg.columns
            else np.zeros(n) for s in STRATS])
        for i in range(0, n - QTR, DE_OVERLAP):
            w = slice(i, i + QTR)
            scores = mats[i]
            if np.isnan(scores).any():
                continue
            # What each strategy would actually have earned over the window.
            realized = np.prod(1.0 + pos[w] * fr[w, None], axis=0) - 1.0
            rho = spearmanr(scores, realized).correlation
            if not np.isnan(rho):
                rhos.append(float(rho))
            order = pd.Series(realized).rank(ascending=False)
            ranks.append(float(order.iloc[int(np.argmax(scores))]))
    if not ranks:
        return {"n": 0, "mean_rank": np.nan, "rho": np.nan,
                "top3": np.nan, "bot3": np.nan}
    r = np.array(ranks)
    return {"n": len(r), "mean_rank": float(r.mean()),
            "rho": float(np.mean(rhos)) if rhos else np.nan,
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
    out = fl[["date", "ticker", "market", "to_signal"]].reset_index(drop=True)
    # attach_forward_returns parses `date`; the evaluator's flip contract is
    # ISO strings everywhere else, so hand back the same shape it always had.
    out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    return out


# ── report ───────────────────────────────────────────────────────────────────

def verdict_for(rank: float, rho: float, ci_pass: int, ci_eval: int) -> str:
    """Apply the pre-registered rule. Separated from main() so it is testable.

    The rule has THREE conditions, and "two of three" is not a verdict. When
    the third cannot be evaluated — too few flips in too few markets — the
    honest answer is INCOMPLETE, not a pass on the strength of the other two.
    An earlier version could never evaluate it at all (it read compare()'s
    interval under the wrong keys, so every CI was NaN) and printed
    "OBJECTIVE WAS THE PROBLEM (pending ...)", which reads as a result.
    """
    ranks_ok = rank <= GATE_RANK_BETTER and rho >= GATE_RHO
    if ranks_ok and ci_eval < 2:
        return (f"**INCOMPLETE** — V2 clears the rank and rho conditions, but "
                f"the third (CI-lo > 0 in >= 2 of 3 markets) could be evaluated "
                f"in only {ci_eval} market(s). Not enough flips to judge. The "
                f"pre-registered rule is not satisfied, and 'two of three "
                f"conditions' is not a verdict.")
    if ranks_ok and ci_pass >= 2:
        return ("**OBJECTIVE WAS THE PROBLEM** — all three pre-registered "
                "conditions met; the selection layer is not random under a "
                "coherent objective.")
    if ranks_ok:
        return (f"**AMBIGUOUS** — V2 clears rank and rho but the CI condition "
                f"passed in only {ci_pass} of {ci_eval} evaluable markets "
                f"(needs 2). Report, claim nothing, do not gate Stage 1.")
    if GATE_RANK_STRUCTURAL[0] <= rank <= GATE_RANK_STRUCTURAL[1]:
        # The written rule is "rank in band AND no market with CI-lo > 0".
        # With unevaluable CIs the second clause is unverified, not satisfied.
        if ci_eval < 2:
            return (f"**STRUCTURAL, PARTIAL** — rank {rank:.3f} is in the "
                    f"pre-registered band, but the clause 'no market with "
                    f"CI-lo > 0' could be checked in only {ci_eval} market(s).")
        if ci_pass == 0:
            return ("**STRUCTURAL, CONFIRMED** — the finding survives a clean "
                    "objective. Quote this in the Stage 1 brief.")
        return (f"**AMBIGUOUS** — rank is in the structural band but {ci_pass} "
                f"market(s) show CI-lo > 0, which the structural branch "
                f"excludes.")
    return "**AMBIGUOUS** — report, claim nothing, do not gate Stage 1."



def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", default="extend_all.csv")
    ap.add_argument("--entry-lag", type=int, default=1,
                    help="evaluator entry lag; 1 is the realistic convention")
    ap.add_argument("--skip-flips", action="store_true",
                    help="rank metrics only (skips the flip-stream comparison)")
    ap.add_argument("--min-price-coverage", type=float, default=0.80,
                    help="fail if fewer than this fraction of grid rows get a "
                         "forward return; a silently empty fwd_r would make "
                         "every realized rank meaningless rather than absent")
    args = ap.parse_args()

    grid = attach_forward_returns(load_grid(args.grid))
    cov = float(grid["fwd_r"].notna().mean())
    if cov < args.min_price_coverage:
        raise SystemExit(
            f"forward-return coverage {cov:.1%} < {args.min_price_coverage:.0%} — "
            f"price cache at {P.PRICES_REPLAY} is incomplete. The realized-rank "
            f"metric is computed from prices; running without them would report "
            f"ranks over a handful of tickers as though they were the panel.")

    L = ["# Stage 0 — score-variant A/B", "",
         f"grid `{args.grid}` — {len(grid)} rows, {grid.ticker.nunique()} tickers",
         f"TRAIN < {TRAIN_END} · TEST >= {TEST_START} · entry_lag={args.entry_lag} "
         f"· CAGR_CAP={CAGR_CAP} · forward-return coverage {cov:.1%}", "",
         f"Ranking is by REALIZED return over the next {QTR} cursors (~1 quarter), "
         f"sampled every {DE_OVERLAP}th cursor — the same construction as "
         "`replay_analysis.q1_snooping`, which is what the baselines below "
         "came from.", "",
         "Baselines to beat: champion realized forward rank **6.2** of 12 "
         "(random 6.5); within-(ticker,cursor) score-vs-realized rho **0.064**.", "",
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

    # Third pre-registered condition: compare(V2, V0) CI-lo > 0 in >= 2 of 3
    # markets. Tracked as (markets passing, markets that could be judged at
    # all) so an unevaluable condition is never silently scored as a failure —
    # the same trap Stage 2's Gate 1 fell into.
    ci_pass = ci_eval = 0
    if not args.skip_flips:
        try:
            from evaluator import compare, enrich
            L += ["", "## BUY index-relative hit @10d vs V0 (paired bootstrap)", "",
                  "`n<10` on either side is reported as UNEVALUABLE rather than "
                  "as a failure: too few flips is an absence of evidence.", "",
                  "| variant | market | delta | CI-lo | CI-hi | n cand | n base |",
                  "|---|---|---:|---:|---:|---:|---:|"]
            base = enrich(flip_stream(split(grid, "test"), "V0_shipped"),
                          entry_lag=args.entry_lag)
            for v in VARIANTS:
                if v == "V0_shipped":
                    continue
                cand = enrich(flip_stream(split(grid, "test"), v),
                              entry_lag=args.entry_lag)
                for mkt, d in sorted((compare(cand, base, horizon=10) or {}).items()):
                    # compare() returns the interval as a ("ci") TUPLE. Reading
                    # d["lo"]/d["hi"] — which is what this did — silently yields
                    # NaN for every market, so the condition below could never
                    # be met and the verdict always read "pending".
                    lo, hi = d.get("ci", (np.nan, np.nan))
                    ok = np.isfinite(lo) and np.isfinite(hi)
                    if v == "V2_dd_cagr":
                        ci_eval += int(ok)
                        ci_pass += int(ok and lo > 0)
                    cell = (f"{lo:+.4f} | {hi:+.4f}" if ok
                            else "UNEVALUABLE | UNEVALUABLE")
                    L.append(f"| {v} | {mkt} | {d.get('delta', np.nan):+.4f} | "
                             f"{cell} | {d.get('n_c', 0)} | {d.get('n_b', 0)} |")
        except Exception as e:  # price caches absent -> rank table still stands
            L += ["", f"_flip-stream evaluation skipped: {type(e).__name__}: "
                      f"{str(e)[:160]}_"]

    v2 = res.get("V2_dd_cagr:test", {})
    rank, rho = v2.get("mean_rank", np.nan), v2.get("rho", np.nan)
    verdict = verdict_for(rank, rho, ci_pass, ci_eval)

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

"""
Phase 3 — daily-granularity B3 sweep + the stacked v2 single TEST shot.

Data: research/data/replay/daily_all.csv (1y daily cursors, full universe).

Steps:
  1. TRAIN (<2026-01-01): sweep persistence N ∈ {0,1,2,3} per market on the
     B1 consensus stream (pre-registered θ from the weekly sweep:
     θ_hi=0.45, θ_lo=0.40, weights=rank). Metrics: whipsaw≤3d (emission to
     opposite emission), BUY rel-hit@10d from EMISSION date, volume.
     Choose N* per market (max rel-hit subject to whipsaw target & volume).
  2. TEST (≥2026-01-22), SINGLE SHOT: stacked v2 = consensus(θ*) + N* + B4
     RS-qualifier vs raw champion baseline. Report Δ rel-hit@10d with
     bootstrap CI, whipsaw, volume vs guardrail.

Emission semantics (no look-ahead): a state change at bar t is emitted at
bar t+N only if the state persisted through bars t..t+N; forward returns
measured from the emission bar's date.
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

from evaluator import enrich, compare  # noqa: E402
from walkforward import (STRATS, TRAIN_END, TEST_START,  # noqa: E402
                         rule_champion, rule_consensus, apply_rs_qualifier)

RESULTS = os.path.join(REPO, "research", "results")
THETA = dict(theta_hi=0.45, theta_lo=0.40, weights="rank")  # pre-registered
N_GRID = [0, 1, 2, 3]
WHIPSAW_TARGETS = {"KR": 0.13, "US": 0.04, "TW": 0.08}  # decision doc §4


def load_daily() -> pd.DataFrame:
    df = pd.read_csv(os.path.join(REPO, "research", "data", "replay",
                                  "daily_all.csv"))
    return df.sort_values(["ticker", "date"]).reset_index(drop=True)


def emitted_flips(g: pd.DataFrame, states: np.ndarray, n_confirm: int) -> pd.DataFrame:
    """State changes emitted after surviving n_confirm additional bars."""
    rows = []
    prev = states[0]
    i = 1
    while i < len(states):
        if states[i] != prev:
            j = i + n_confirm
            if j < len(states) and np.all(states[i:j + 1] == states[i]):
                rows.append((g["date"].iloc[j], g["ticker"].iloc[0],
                             g["market"].iloc[0],
                             "BUY" if states[i] == 1 else "SELL"))
                prev = states[i]
                i = j + 1
                continue
            elif j >= len(states):
                break  # unconfirmed tail
            else:
                # state reversed during confirmation window → flip suppressed
                i = j
                prev = states[i] if states[i] == prev else prev
                # re-sync: treat current actual state as prev to catch next change
                prev = states[i]
                i += 1
                continue
        i += 1
    return pd.DataFrame(rows, columns=["date", "ticker", "market", "to_signal"])


def stream(grid: pd.DataFrame, rule, n_confirm_by_mkt: dict | None = None,
           **params) -> pd.DataFrame:
    parts = []
    for _, g in grid.groupby("ticker"):
        st = rule(g, **params).values
        n = (n_confirm_by_mkt or {}).get(g["market"].iloc[0], 0)
        parts.append(emitted_flips(g, st, n))
    return pd.concat(parts, ignore_index=True)


def whipsaw3(flips: pd.DataFrame, grid_dates: dict) -> pd.Series:
    """Share of emitted flips reversed by an opposite emission ≤3 bars later."""
    out = {}
    for m, g in flips.groupby("market"):
        n_rev, n_tot = 0, 0
        for t, gt in g.groupby("ticker"):
            gt = gt.sort_values("date").reset_index(drop=True)
            dates = grid_dates[t]
            for i in range(len(gt) - 1):
                if gt.to_signal.iloc[i + 1] != gt.to_signal.iloc[i]:
                    d0 = dates.searchsorted(gt.date.iloc[i])
                    d1 = dates.searchsorted(gt.date.iloc[i + 1])
                    n_tot += 1
                    if d1 - d0 <= 3:
                        n_rev += 1
            if len(gt):
                n_tot += 0
        out[m] = n_rev / n_tot if n_tot else np.nan
    return pd.Series(out)


def main() -> int:
    grid = load_daily()
    grid_dates = {t: np.array(sorted(g["date"])) for t, g in grid.groupby("ticker")}
    train = grid[grid["date"] < TRAIN_END]
    L = ["# Phase 3 — daily B3 sweep + stacked v2 TEST shot", ""]

    # ── 1. B3 N-sweep on TRAIN (consensus stream) ──────────────────────────
    L += ["## 1. B3 persistence sweep (TRAIN, consensus θ*=0.45/0.40 rank)", "",
          "| Market | N | BUY rel-hit@10d | whipsaw≤3d | n BUY |",
          "|---|---|---|---|---|"]
    best_n = {}
    for n in N_GRID:
        fl = stream(train, rule_consensus,
                    n_confirm_by_mkt={"US": n, "KR": n}, **THETA)
        if not len(fl):
            continue
        en = enrich(fl[fl.to_signal == "BUY"])
        ws = whipsaw3(fl, grid_dates)
        for m, g in en.groupby("market"):
            rel = g["rel_10d"].dropna()
            hit = (rel > 0).mean() if len(rel) else np.nan
            L.append(f"| {m} | {n} | {hit:.1%} | {ws.get(m, np.nan):.1%} | {len(rel)} |")
            rec = best_n.setdefault(m, [])
            rec.append((n, hit, ws.get(m, np.nan), len(rel)))
    L.append("")

    nstar = {}
    for m, recs in best_n.items():
        target = WHIPSAW_TARGETS.get(m, 0.08)
        ok = [r for r in recs if not np.isnan(r[2]) and r[2] <= target] or recs
        nstar[m] = max(ok, key=lambda r: (r[1] if not np.isnan(r[1]) else -1))[0]
    L += [f"**Chosen N\\*** (max rel-hit subject to whipsaw target): {nstar}", ""]

    # ── 2. Single-shot TEST: stacked v2 vs raw champion ───────────────────
    v2 = stream(grid, rule_consensus, n_confirm_by_mkt=nstar, **THETA)
    v2 = v2[v2["date"] >= TEST_START].reset_index(drop=True)
    v2 = apply_rs_qualifier(v2)                      # B4 on BUY emissions
    base = stream(grid, rule_champion, n_confirm_by_mkt=None)
    base = base[base["date"] >= TEST_START].reset_index(drop=True)

    v2_en, base_en = enrich(v2), enrich(base)
    ws_v2, ws_base = whipsaw3(v2, grid_dates), whipsaw3(base, grid_dates)

    L += ["## 2. STACKED v2 vs champion — single-shot TEST verdict", "",
          "| Market | stream | BUY rel-hit@10d | whipsaw≤3d | n BUY |",
          "|---|---|---|---|---|"]
    for lbl, en, ws in (("champion", base_en, ws_base), ("v2 stack", v2_en, ws_v2)):
        for m, g in en[en.to_signal == "BUY"].groupby("market"):
            rel = g["rel_10d"].dropna()
            L.append(f"| {m} | {lbl} | {(rel > 0).mean():.1%} | "
                     f"{ws.get(m, np.nan):.1%} | {len(rel)} |")
    L.append("")
    cmp10 = compare(v2_en, base_en, horizon=10)
    for m, d in cmp10.items():
        sig = "SIGNIFICANT" if (d["ci"][0] > 0 or d["ci"][1] < 0) else "not significant"
        L.append(f"- **{m}**: Δ rel-hit@10d = {d['delta']:+.1%}  "
                 f"95% CI [{d['ci'][0]:+.1%}, {d['ci'][1]:+.1%}]  "
                 f"(n {d['n_c']} vs {d['n_b']}) — {sig}")
    L += ["", "Volume guardrail: v2 BUY emissions vs champion: "
          + ", ".join(
              f"{m}: {len(v2_en[(v2_en.market == m) & (v2_en.to_signal == 'BUY')])}"
              f"/{len(base_en[(base_en.market == m) & (base_en.to_signal == 'BUY')])}"
              for m in sorted(set(base_en.market)))]

    report = "\n".join(L)
    with open(os.path.join(RESULTS, "p3_daily_stack.md"), "w") as fh:
        fh.write(report + "\n")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

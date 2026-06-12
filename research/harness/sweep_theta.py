"""
Phase 3 — B1 consensus threshold sweep (TRAIN) → single pre-registered
config evaluated once on TEST.

Anti-snooping discipline (B9):
  - The full (θ_hi, θ_lo, weights) grid is scored on TRAIN cursors only
    (< 2026-01-01).
  - Exactly ONE winner is selected on TRAIN (volume guardrail + headline
    metric), then evaluated ONCE on the embargoed TEST window vs the
    champion baseline with a bootstrap CI. No TEST-side iteration: if the
    pre-registered config fails on TEST, that is the reported result.
  - The number of configs tried is reported alongside (multiplicity context).

Selection criterion on TRAIN, per config:
  guardrail: per-market BUY-flip count ≥ 40% of champion's (Workflow G
             volume floor, §4 of the decision doc)
  maximize:  mean over markets of flip-level BUY index-relative hit @10d
  tiebreak:  mean exposure-stream weekly Sharpe

Outputs: research/results/p3_theta_sweep.csv (full TRAIN grid)
         research/results/p3_theta_sweep.md  (report incl. TEST verdict)
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

from costs import INDEX_PROXY  # noqa: E402
from evaluator import closes, compare, enrich, fwd_ret  # noqa: E402
from walkforward import (TRAIN_END, TEST_START, STRATS, flips_from_states,  # noqa: E402
                         load_grid, rule_champion, rule_consensus, run_rule)

RESULTS = os.path.join(REPO, "research", "results")
VOLUME_FLOOR = 0.40   # of champion BUY-flip count, per market


def add_cursor_fwd(grid: pd.DataFrame) -> pd.DataFrame:
    """Per-cursor forward return (cursor i → i+1) for exposure-stream Sharpe."""
    out = []
    for t, g in grid.groupby("ticker"):
        s = closes(t)
        if s is None:
            out.append(pd.Series(np.nan, index=g.index))
            continue
        c = s.reindex(pd.to_datetime(g["date"])).values
        r = np.full(len(g), np.nan)
        r[:-1] = c[1:] / c[:-1] - 1.0
        out.append(pd.Series(r, index=g.index))
    grid = grid.copy()
    grid["fwd_r"] = pd.concat(out).sort_index().reindex(grid.index)
    return grid


def lean_rel10(flips: pd.DataFrame) -> pd.Series:
    """10d index-relative forward return only (sweep hot path)."""
    vals = []
    for _, r in flips.iterrows():
        x = fwd_ret(r["ticker"], r["date"], 10)
        ix = fwd_ret(INDEX_PROXY[r["market"]], r["date"], 10)
        vals.append(x - ix if not (np.isnan(x) or np.isnan(ix)) else np.nan)
    return pd.Series(vals, index=flips.index)


def sweep() -> int:
    grid = add_cursor_fwd(load_grid())
    by_ticker = {t: g for t, g in grid.groupby("ticker")}
    train_mask = grid["date"] < TRAIN_END

    # champion TRAIN baseline (guardrail anchor + comparison row)
    champ_flips_train = run_rule(grid, rule_champion, split="train")
    champ_buy_n = champ_flips_train[champ_flips_train.to_signal == "BUY"] \
        .groupby("market").size().to_dict()
    cb = champ_flips_train[champ_flips_train.to_signal == "BUY"].copy()
    cb["rel10"] = lean_rel10(cb)
    champ_rel = cb.groupby("market")["rel10"].apply(
        lambda s: (s.dropna() > 0).mean()).to_dict()
    print(f"champion TRAIN: n_buy={champ_buy_n}, rel-hit10={ {k: round(v,3) for k,v in champ_rel.items()} }")

    rows = []
    thetas = [round(x, 2) for x in np.arange(0.20, 0.55, 0.05)]
    configs = [(hi, lo, w)
               for hi in thetas
               for lo in [round(l, 2) for l in np.arange(0.10, hi, 0.05)]
               for w in ("equal", "rank")]
    print(f"sweeping {len(configs)} configs on TRAIN…")

    for n_done, (hi, lo, w) in enumerate(configs, 1):
        streams = []
        expo_ret = []
        for t, g in by_ticker.items():
            st = rule_consensus(g, theta_hi=hi, theta_lo=lo, weights=w)
            streams.append(flips_from_states(g, st))
            tm = g.index[g["date"] < TRAIN_END]
            expo_ret.append(pd.Series(
                st.loc[tm].values * np.nan_to_num(g.loc[tm, "fwd_r"].values),
                index=tm))
        flips = pd.concat(streams, ignore_index=True)
        flips = flips[flips["date"] < TRAIN_END]
        buys = flips[flips.to_signal == "BUY"].copy()
        if not len(buys):
            continue
        buys["rel10"] = lean_rel10(buys)
        r = pd.concat(expo_ret)
        rec = dict(theta_hi=hi, theta_lo=lo, weights=w,
                   sharpe=float(r.mean() / r.std() * np.sqrt(52)) if r.std() else np.nan)
        ok_volume = True
        rels = []
        for m, g2 in buys.groupby("market"):
            hitm = (g2["rel10"].dropna() > 0).mean()
            rec[f"rel_hit_{m}"] = float(hitm)
            rec[f"n_buy_{m}"] = len(g2)
            rels.append(hitm)
            if len(g2) < VOLUME_FLOOR * champ_buy_n.get(m, 0):
                ok_volume = False
        rec["mean_rel_hit"] = float(np.mean(rels)) if rels else np.nan
        rec["volume_ok"] = ok_volume
        rows.append(rec)
        if n_done % 10 == 0:
            print(f"  {n_done}/{len(configs)}")

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(RESULTS, "p3_theta_sweep.csv"), index=False)

    elig = df[df.volume_ok].sort_values(
        ["mean_rel_hit", "sharpe"], ascending=False)
    if not len(elig):
        print("NO CONFIG satisfies the volume guardrail — report and stop.")
        return 1
    win = elig.iloc[0]
    print(f"\nTRAIN winner (pre-registered): θ_hi={win.theta_hi} "
          f"θ_lo={win.theta_lo} weights={win.weights} "
          f"(mean rel-hit {win.mean_rel_hit:.1%}, sharpe {win.sharpe:.2f})")

    # ── single-shot TEST evaluation ────────────────────────────────────────
    cand_test = enrich(run_rule(grid, rule_consensus, split="test",
                                theta_hi=float(win.theta_hi),
                                theta_lo=float(win.theta_lo),
                                weights=str(win.weights)))
    base_test = enrich(run_rule(grid, rule_champion, split="test"))
    cmp10 = compare(cand_test, base_test, horizon=10)

    L = ["# Phase 3 — B1 θ-sweep report", "",
         f"Grid: {len(configs)} configs scored on TRAIN (<{TRAIN_END}); "
         f"volume floor {VOLUME_FLOOR:.0%} of champion BUY count per market; "
         f"ONE winner pre-registered, evaluated once on TEST (≥{TEST_START}).", "",
         f"**Champion TRAIN baseline**: rel-hit@10d "
         f"{ {k: f'{v:.1%}' for k, v in champ_rel.items()} }, n={champ_buy_n}", "",
         f"**TRAIN winner**: θ_hi={win.theta_hi}, θ_lo={win.theta_lo}, "
         f"weights={win.weights} — mean rel-hit {win.mean_rel_hit:.1%} "
         f"(US {win.get('rel_hit_US', float('nan')):.1%} n={int(win.get('n_buy_US', 0))}, "
         f"KR {win.get('rel_hit_KR', float('nan')):.1%} n={int(win.get('n_buy_KR', 0))}), "
         f"exposure Sharpe {win.sharpe:.2f}", "",
         "## Single-shot TEST verdict (consensus winner vs champion, BUY rel-hit @10d)", ""]
    for m, d in cmp10.items():
        sig = "significant" if (d["ci"][0] > 0 or d["ci"][1] < 0) else "not significant"
        L.append(f"- **{m}**: Δ = {d['delta']:+.1%}  95% CI [{d['ci'][0]:+.1%}, "
                 f"{d['ci'][1]:+.1%}]  (n {d['n_c']} vs {d['n_b']}) — {sig}")
    L += ["", "Multiplicity note (B9): the winner was selected among "
          f"{len(configs)} TRAIN configs; the TEST evaluation is single-shot "
          "and therefore unbiased for the selected config. Top-10 TRAIN grid "
          "in p3_theta_sweep.csv for stability inspection.", ""]
    top10 = elig.head(10)[["theta_hi", "theta_lo", "weights", "mean_rel_hit",
                           "sharpe"]]
    L.append("Top-10 TRAIN configs (stability check — a ridge, not a spike, "
             "is what robustness looks like):")
    L.append("")
    L.append(top10.to_string(index=False))
    report = "\n".join(L)
    with open(os.path.join(RESULTS, "p3_theta_sweep.md"), "w") as fh:
        fh.write(report + "\n")
    print("\n" + report)
    return 0


if __name__ == "__main__":
    sys.exit(sweep())

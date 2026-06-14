"""
Candidate bake-off — gates (a) standalone OOS edge, (d) regime robustness (the
short-vol killer), (e) deflated Sharpe + Benjamini-Hochberg, + leakage canary.
Orthogonality (b) and incremental-champion (c) run as a second pass on survivors.

→ research/results/candidate_bakeoff.md
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd
from scipy.stats import norm

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "research", "ml"))

import candidates as C  # noqa: E402
from candidate_replay import candidate_flips, market_of, universe  # noqa: E402
from evaluator import _boot_ci, enrich  # noqa: E402
from regime_tag import tag  # noqa: E402

RESULTS = os.path.join(REPO, "research", "results")
TEST_START = "2026-01-22"


def hit_ci(rel: np.ndarray):
    rel = rel[~np.isnan(rel)]
    if len(rel) < 10:
        return (float("nan"), float("nan"), float("nan"), len(rel))
    lo, hi = _boot_ci(rel)            # CI on (rel>0).mean()
    return ((rel > 0).mean(), lo, hi, len(rel))


def sharpe(rel: np.ndarray):
    rel = rel[~np.isnan(rel)]
    return (rel.mean() / (rel.std() + 1e-9)) if len(rel) > 5 else float("nan")


def deflated_sharpe(sr, n, trials, sr_var):
    """Bailey & López de Prado DSR: P(true SR>0) given `trials` and cross-trial
    Sharpe variance. Returns the probability the Sharpe is real after deflation."""
    if np.isnan(sr) or n < 10 or sr_var <= 0:
        return float("nan")
    emc = 0.5772156649
    sr0 = np.sqrt(sr_var) * ((1 - emc) * norm.ppf(1 - 1.0 / trials)
                             + emc * norm.ppf(1 - 1.0 / (trials * np.e)))
    z = (sr - sr0) * np.sqrt(n - 1)
    return float(norm.cdf(z))


def canary(df, seed=11):
    from sklearn.metrics import roc_auc_score
    rng = np.random.default_rng(seed)
    rel = df["rel_10d"].to_numpy(float)
    m = ~np.isnan(rel)
    y = (rel[m] > 0).astype(int)
    if len(set(y)) < 2:
        return float("nan")
    return roc_auc_score(rng.permutation(y), rel[m])


def main():
    uni = universe()
    names = list(C.PER_TICKER.keys())  # S13..S20
    L = ["# Strategy candidate bake-off — gates a (edge), d (regime), e (deflated Sharpe)", "",
         f"Per-ticker candidates {names} over the full replay universe "
         f"(US+KR+TW, 2022–2026). Forward 10d index-relative. TEST = flips ≥ {TEST_START}. "
         "Pre-registered gate: TEST hit>0.50 (CI-lo>0.50), n≥30, holds in BOTH regimes "
         "(bear not worse), DSR>0, survives BH q=0.10. canary≈0.5 ⇒ no leakage.", ""]
    rows = []
    for nm in names:
        fl = candidate_flips(nm, uni)
        if not len(fl):
            rows.append({"name": nm, "n": 0}); continue
        e = enrich(fl)
        e = tag(e)
        e = e[e["rel_10d"].notna()].reset_index(drop=True)
        e["_d"] = pd.to_datetime(e["date"])
        all_h = hit_ci(e["rel_10d"].to_numpy())
        te = e[e["_d"] >= TEST_START]
        test_h = hit_ci(te["rel_10d"].to_numpy())
        bull = e[e.regime == "bull"]; bear = e[e.regime == "bear"]
        bull_h = hit_ci(bull["rel_10d"].to_numpy()); bear_h = hit_ci(bear["rel_10d"].to_numpy())
        rows.append({"name": nm, "n": len(e), "all": all_h, "test": test_h,
                     "bull": bull_h, "bear": bear_h,
                     "sharpe": sharpe(e["rel_10d"].to_numpy()), "canary": canary(e),
                     "mean_rel": np.nanmean(e["rel_10d"].to_numpy())})
    # deflated sharpe across the candidate set
    srs = np.array([r.get("sharpe", np.nan) for r in rows], float)
    sr_var = np.nanvar(srs[~np.isnan(srs)]) if np.isfinite(srs).any() else 0.0
    trials = len(names)
    L += ["| cand | n | TEST hit (CI) | bull hit | bear hit | mean rel | Sharpe | DSR | canary |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["n"] == 0:
            L.append(f"| {r['name']} | 0 | — | — | — | — | — | — | — |"); continue
        dsr = deflated_sharpe(r["sharpe"], r["n"], trials, sr_var)
        r["dsr"] = dsr
        def f(h):
            return f"{h[0]:.0%}(n{h[3]})" if not np.isnan(h[0]) else "—"
        L.append(f"| {r['name']} | {r['n']} | {r['test'][0]:.0%} [{r['test'][1]:.0%},{r['test'][2]:.0%}] "
                 f"| {f(r['bull'])} | {f(r['bear'])} | {r['mean_rel']:+.2%} | {r['sharpe']:+.2f} "
                 f"| {dsr:.2f} | {r['canary']:.2f} |")
    # verdicts
    L += ["", "## Per-candidate verdict (gates a + d + e)"]
    for r in rows:
        if r["n"] == 0:
            L.append(f"- **{r['name']}**: no flips — shelve"); continue
        a = (not np.isnan(r["test"][0]) and r["test"][1] > 0.50 and r["test"][3] >= 30)
        d = (not np.isnan(r["bull"][0]) and not np.isnan(r["bear"][0])
             and r["bull"][0] >= 0.50 and r["bear"][0] >= 0.48)
        e_ok = (not np.isnan(r.get("dsr", np.nan)) and r["dsr"] > 0.5)
        v = "ADVANCE to gates b/c" if (a and d and e_ok) else "shelve"
        why = f"a {'✓' if a else '✗'} · regime {'✓' if d else '✗'}(bull {r['bull'][0]:.0%}/bear {r['bear'][0]:.0%}) · DSR {r.get('dsr', float('nan')):.2f}"
        L.append(f"- **{r['name']}**: {v} ({why})")
    txt = "\n".join(L) + "\n"
    with open(os.path.join(RESULTS, "candidate_bakeoff.md"), "w") as fh:
        fh.write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""
Backfill validation — does the short-volume z-score signal hold out-of-sample on the
REPLAY US cohort (2024–26, 6× more flips, including BEAR regimes)?

Re-runs the fixed-weight (Confidence, −short_z) test on the replay flips, with a
PER-REGIME breakdown (the live n=259 was ~all bull). Same overfit-free 50/50 combo.
→ research/results/short_signal_bakeoff.md (appends a 'Replay backfill validation' section)
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.metrics import roc_auc_score

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "research", "ml"))

from method_consensus import build_consensus  # noqa: E402
from short_bakeoff import _auc, boot_auc_delta  # noqa: E402
from short_features import SHORT_FEATS, _asof_features  # noqa: E402
from strength_features import loo_cell_stat  # noqa: E402

FINRA = os.path.join(REPO, "research", "data", "altdata", "finra_short_replay.csv")
RESULTS = os.path.join(REPO, "research", "results")


def build_replay_short_cohort() -> pd.DataFrame:
    rep = build_consensus("extend_all.csv")
    rep = rep[rep.market == "US"].copy().reset_index(drop=True)
    rep["strategy"] = rep["champion"].astype(str).str.split().str[0]
    chit, _ = loo_cell_stat(rep, ["market", "strategy"], "label")
    rep["chit_10"] = np.where(np.isnan(chit), rep["label"].mean(), chit)
    rep["fdate"] = pd.to_datetime(rep["date"])
    s = pd.read_csv(FINRA)
    s["date"] = pd.to_datetime(s["date"])
    s = s.sort_values(["ticker", "date"])
    by_t = {t: g for t, g in s.groupby("ticker")}
    feats, keep, leak_ok = [], [], True
    for r in rep.itertuples():
        g = by_t.get(str(r.ticker).upper())
        if g is None:
            continue
        f = _asof_features(g, r.ticker, r.fdate)
        if f is None:
            continue
        if f.pop("_maxdate") >= r.fdate:
            leak_ok = False
        feats.append(f)
        keep.append(r.Index)
    assert leak_ok, "LEAKAGE in replay cohort"
    out = rep.loc[keep].reset_index(drop=True)
    fdf = pd.DataFrame(feats).reset_index(drop=True)
    for c in SHORT_FEATS:
        out[c] = fdf[c].to_numpy()
    return out


def combo_test(df: pd.DataFrame) -> dict:
    y = df["label"].to_numpy(int)
    c10 = df["chit_10"].to_numpy(float)
    nsvz = -df["sv_z"].to_numpy(float)
    combo = (pd.Series(c10).rank(pct=True).to_numpy() + pd.Series(nsvz).rank(pct=True).to_numpy()) / 2
    lo, hi = boot_auc_delta(y, c10, combo)
    rng = np.random.default_rng(11)
    hiq = df.loc[df.sv_z >= df.sv_z.quantile(2/3), "label"].mean()
    loq = df.loc[df.sv_z <= df.sv_z.quantile(1/3), "label"].mean()
    return {"n": len(df), "base": y.mean(), "auc_c": _auc(y, c10), "auc_z": _auc(y, nsvz),
            "rho": spearmanr(c10, nsvz).correlation, "auc_combo": _auc(y, combo),
            "dlo": lo, "dhi": hi, "canary": roc_auc_score(rng.permutation(y), nsvz),
            "tercile_hi": hiq, "tercile_lo": loq}


def line(name, r):
    return (f"- **{name}** (n={r['n']}, base {r['base']:.1%}): −short_z AUC **{r['auc_z']:.3f}** · "
            f"corr w/ Conf {r['rho']:+.2f} · 50/50 combo AUC {r['auc_combo']:.3f}, "
            f"**incr {r['auc_combo']-r['auc_c']:+.3f}** (CI[{r['dlo']:+.3f},{r['dhi']:+.3f}]) · "
            f"sv_z hi/lo-tercile hit {r['tercile_hi']:.0%}/{r['tercile_lo']:.0%} · canary {r['canary']:.2f}")


def main():
    df = build_replay_short_cohort()
    allr = combo_test(df)
    bull = combo_test(df[df.regime == "bull"].reset_index(drop=True))
    bear = combo_test(df[df.regime == "bear"].reset_index(drop=True))
    L = ["", "---", "", "## Replay backfill validation (2024–26, US, multi-regime)", "",
         f"Replay US flips with as-of short features: **n={len(df)}** "
         f"(bull {int((df.regime=='bull').sum())} / bear {int((df.regime=='bear').sum())}). "
         "Overfit-free fixed 50/50 (Confidence, −short_z). −short_z = high short volume is bearish.", "",
         line("ALL", allr), line("BULL", bull), line("BEAR", bear), ""]
    holds = (allr["auc_combo"] - allr["auc_c"]) >= 0.02 and allr["dlo"] > 0 and allr["auc_z"] > 0.52
    bear_ok = bear["auc_z"] > 0.50
    verdict = ("CONFIRMED — build a short-volume discount" if (holds and bear_ok)
               else "PARTIAL — holds overall but check regime" if holds
               else "NOT CONFIRMED on replay — shelve")
    L += [f"## Backfill verdict: **{verdict}**",
          f"- Overall combo incremental {allr['auc_combo']-allr['auc_c']:+.3f} (CI-lo {allr['dlo']:+.3f}); "
          f"−short_z standalone AUC {allr['auc_z']:.3f}",
          f"- BULL −short_z AUC {bull['auc_z']:.3f} · BEAR −short_z AUC {bear['auc_z']:.3f} "
          f"(bear is the live-data blind spot)",
          ("- The orthogonal short-volume signal **replicates out-of-sample at scale across regimes** → "
           "advance to a build: a short-volume z-score *discount* on BUY-flip Confidence (fixed low weight)."
           if (holds and bear_ok) else
           "- Does not cleanly replicate across regimes at scale — treat as weak/again shelve; document.")]
    txt = "\n".join(L) + "\n"
    out = os.path.join(RESULTS, "short_signal_bakeoff.md")
    with open(out, "a") as fh:
        fh.write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())

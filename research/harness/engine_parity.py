"""
P2 measure — quantify divergence across the three signal_pro.py mirrors.

The confirmed split is `realized_vol_percentile` (dashboard: numba self-count loop;
root/vercel: pandas .rank(pct=True)) and the `backtest` core refactor. Only S11/S12
consume rvol_pct (thresholds 0.50 / 0.90), and champion selection consumes score().
So we measure, on identical inputs across ~30 cached tickers:
  1. realized_vol_percentile: max abs diff + how often the 0.50/0.90 thresholds that
     drive S11/S12 land on DIFFERENT sides (i.e. would flip a signal).
  2. backtest+score: same df+signals through each engine → do the metrics/score differ
     enough to change champion ordering?
→ research/results/engine_parity.md
"""

from __future__ import annotations

import importlib.util
import os
import sys

os.environ.setdefault("MPLBACKEND", "Agg")
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
CLAUDE = os.path.dirname(REPO)
sys.path.insert(0, HERE)
from candidate_replay import load_ohlcv, market_of, universe  # noqa: E402

RESULTS = os.path.join(REPO, "research", "results")
PATHS = {
    "root": os.path.join(CLAUDE, "signal_pro.py"),
    "dashboard": os.path.join(CLAUDE, "signal-pro-dashboard", "lib", "signal_pro.py"),
    "vercel": os.path.join(CLAUDE, "signal-pro-vercel", "lib", "signal_pro.py"),
}


def load_engine(name, path):
    spec = importlib.util.spec_from_file_location(f"eng_{name}", path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[f"eng_{name}"] = m
    spec.loader.exec_module(m)
    return m


def main():
    eng = {}
    for n, p in PATHS.items():
        try:
            eng[n] = load_engine(n, p)
        except Exception as e:
            print(f"FAILED to load {n}: {e}")
    names = list(eng)
    tickers = [t for t in universe() if market_of(t) in ("US", "KR")][:30]

    rvp_maxdiff = []        # per-ticker max abs diff dashboard-vs-root rvol_pct
    thr_disagree = 0        # count of (ticker,date) where 0.50/0.90 side differs
    thr_total = 0
    score_diffs = []        # per-(ticker, strategy) abs score diff
    sig_examined = 0

    for t in tickers:
        df = load_ohlcv(t)
        if df is None or len(df) < 300:
            continue
        Cl = df["Close"]
        # 1. realized_vol_percentile parity
        rvps = {}
        for n in names:
            try:
                rvps[n] = eng[n].realized_vol_percentile(Cl, 21, 252)
            except Exception:
                pass
        if "dashboard" in rvps and "root" in rvps:
            a = rvps["dashboard"].to_numpy(float)
            b = rvps["root"].reindex(rvps["dashboard"].index).to_numpy(float)
            m = ~(np.isnan(a) | np.isnan(b))
            if m.any():
                rvp_maxdiff.append(np.nanmax(np.abs(a[m] - b[m])))
                for thr in (0.50, 0.90):
                    da = (a[m] < thr)
                    db = (b[m] < thr)
                    thr_disagree += int((da != db).sum())
                    thr_total += int(m.sum())
        # 2. backtest+score parity on a fixed signal (EMA20>EMA50)
        try:
            e20 = eng[names[0]].ema(Cl, 20)
            e50 = eng[names[0]].ema(Cl, 50)
            sig = pd.DataFrame(index=df.index)
            sig["buy"] = (e20 > e50) & (e20.shift(1) <= e50.shift(1))
            sig["sell"] = (e20 < e50) & (e20.shift(1) >= e50.shift(1))
            scores = {}
            for n in names:
                r = eng[n].backtest(df, sig, "x", 100000)
                scores[n] = eng[n].score(r) if isinstance(r, dict) else None
            if scores.get("dashboard") is not None and scores.get("root") is not None:
                score_diffs.append(abs(scores["dashboard"] - scores["root"]))
                sig_examined += 1
        except Exception:
            pass

    L = ["# Engine parity — three signal_pro.py mirrors", "",
         f"Loaded: {', '.join(names)}. Tickers examined: {len(tickers)} (US+KR cached).", ""]
    L += ["## realized_vol_percentile (the S11/S12 driver) — dashboard vs root/vercel"]
    if rvp_maxdiff:
        L += [f"- per-ticker max |Δ rvol_pct| (dashboard−root): median {np.median(rvp_maxdiff):.4f}, "
              f"max {np.max(rvp_maxdiff):.4f} over {len(rvp_maxdiff)} tickers",
              f"- **0.50/0.90 threshold-side disagreement: {thr_disagree}/{thr_total} "
              f"({100*thr_disagree/max(thr_total,1):.3f}%)** ← these are the bars that flip S11/S12"]
    else:
        L.append("- (no comparable rvol_pct data)")
    L += ["", "## backtest score parity (champion driver) — EMA20/50 signal"]
    if score_diffs:
        L += [f"- per-ticker |Δ score| (dashboard−root): median {np.median(score_diffs):.4f}, "
              f"max {np.max(score_diffs):.4f} over {sig_examined} tickers"]
    else:
        L.append("- (backtest signatures differ or errored — see note)")
    material = (thr_total and thr_disagree / thr_total > 0.01) or (score_diffs and np.max(score_diffs) > 0.5)
    L += ["", "## Verdict",
          ("**MATERIAL divergence** — the mirrors can produce different S11/S12 signals or champion "
           "scores → consolidate to one shared engine source." if material else
           "**Immaterial numerically** — threshold-side disagreement and score deltas are tiny; the "
           "mirrors agree on signals/champion in practice → sync the three byte-identical + add a CI "
           "guard (cheaper than full consolidation). The drift is a maintainability risk regardless.")]
    txt = "\n".join(L) + "\n"
    with open(os.path.join(RESULTS, "engine_parity.md"), "w") as fh:
        fh.write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())

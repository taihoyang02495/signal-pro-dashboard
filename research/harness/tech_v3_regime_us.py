"""Technical v3 — amendment E1: technical weight by macro regime (US daily, Yahoo cache from C1).

Pre-registration: research/results/technical_v3_prereg_E1_regime.md.
The technical rule is COMMON (12-1 top 20% + close > MA200; the simplest, no rule search here).
Its weekly excess over random books ex_t is switched on (w=1) or off (w=0) by regime:
  E1_lit : on only in ISM PMI "Expansion" (the 3-layer literature map: momentum favoured in Expansion). Nothing fitted.
  E1_pmi : on in each PMI phase whose TRAIN mean ex was > 0.
  E1_rate: on in each US10Y 6m-change state (rising/falling/flat) whose TRAIN mean ex was > 0.
Off means the screen ignores the technical signal for that period (contribution 0 vs random).

  /usr/bin/python3 tech_v3_regime_us.py --bbg .../bbg-hist/panel --out .../tech_v3_results/C1
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tech_v3 as T  # noqa: E402
import tech_v3_daily_us as D  # noqa: E402
import tech_v3_monthly as M  # noqa: E402

T.PPY = 52
N_TRIALS = 177            # 174 + 3
SEEDS = 50
CONFIRM = 2


def _confirm(raw: pd.Series, k: int = CONFIRM) -> pd.Series:
    out, cur, cand, n = [], None, None, 0
    for v in raw:
        if v is None or (isinstance(v, float) and np.isnan(v)):
            out.append(cur); continue
        if cur is None:
            cur = v
        elif v != cur:
            n = n + 1 if v == cand else 1
            cand = v
            if n >= k:
                cur, n = v, 0
        else:
            n = 0
        out.append(cur)
    return pd.Series(out, index=raw.index)


def pmi_phase(bbg: str) -> pd.Series:
    """Month-end PMI phase, point in time: PMI lagged one month (release), 3m vs 12m average, 2-month confirm
    (as research/harness/fs_v2.py)."""
    mac = pd.read_csv(os.path.join(bbg, "macro_monthly.csv"))
    p = mac[(mac["series"] == "NAPMPMI Index") & (mac["field"] == "PX_LAST")].copy()
    p["date"] = pd.to_datetime(p["date"])
    p = p.set_index("date")["value"].sort_index()
    p.index = p.index.to_period("M").to_timestamp("M")
    p = p.groupby(level=0).last().shift(1)
    up, lvl = p.rolling(3).mean() > p.rolling(12).mean(), p > 50
    raw = pd.Series(np.where(lvl & up, "Expansion", np.where(lvl, "Slowdown", np.where(up, "Recovery", "Contraction"))),
                    index=p.index).where(p.rolling(12).mean().notna())
    return _confirm(raw)


def to_weekly(monthly: pd.Series, widx: pd.DatetimeIndex) -> pd.Series:
    m = monthly.dropna()
    m.index = m.index.to_period("M").to_timestamp("M")
    pos = m.index.searchsorted(widx, side="right") - 1      # last month-end on or before the week's close
    return pd.Series([m.iloc[i] if i >= 0 else None for i in pos], index=widx)


def stats(y: pd.Series, period) -> dict:
    s = y.loc[period[0]:period[1]]
    lo, hi = T.block_bootstrap_ci(s, block=12, ppy=52)
    return {"weeks": len(s), "on_share": None, "excess_ann": T.ann_excess(s, 52), "ci_lo": lo, "ci_hi": hi,
            "ir": T.ir(s, 52), "dsr": T.deflated_sharpe(s, N_TRIALS)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbg", required=True)
    ap.add_argument("--out", required=True, help="the C1 folder (Yahoo cache + validation)")
    a = ap.parse_args(argv)
    dm = M.load_market("US", a.bbg, os.path.join(a.out, "_noflows"))
    val = pd.read_csv(os.path.join(a.out, "yahoo_validation.csv"))
    keep = dict(zip(val.loc[val.ok, "bbg"], val.loc[val.ok, "yahoo"]))
    d = D.load_daily(a.out, [], downloader=lambda s: (_ for _ in ()).throw(SystemExit("Yahoo cache missing: run C1 first")))
    W = D.weekly_panels(d, dm["member"], keep)
    b, s = D.rules("common", W)
    held = T.states(b, s)
    model = T.book_returns(held, W["tr"], "US")
    rnd = pd.concat([T.book_returns(T.random_held(held, W["member"], k), W["tr"], "US") for k in range(SEEDS)], axis=1)
    ex = (model - rnd.mean(axis=1)).dropna()
    reg = {"pmi": to_weekly(pmi_phase(a.bbg), ex.index), "rate": to_weekly(M.regime_series(a.bbg), ex.index)}
    tr0, tr1 = T.SPLITS["TRAIN"]
    weights, train_means = {}, {}
    train_means["pmi"] = ex.loc[tr0:tr1].groupby(reg["pmi"].loc[tr0:tr1]).mean().mul(52).to_dict()
    train_means["rate"] = ex.loc[tr0:tr1].groupby(reg["rate"].loc[tr0:tr1]).mean().mul(52).to_dict()
    weights["E1_lit"] = ("pmi", {"Expansion": 1.0})
    weights["E1_pmi"] = ("pmi", {k: float(v > 0) for k, v in train_means["pmi"].items()})
    weights["E1_rate"] = ("rate", {k: float(v > 0) for k, v in train_means["rate"].items()})
    summ = {"n_trials": N_TRIALS, "rule": "common", "train_means_by_regime": train_means,
            "weeks_by_regime": {k: reg[k].value_counts().to_dict() for k in reg}}
    always = {sp: stats(ex, T.SPLITS[sp]) for sp in ("TRAIN", "VAL", "TEST")}
    summ["always_on"] = always
    for name, (kind, wmap) in weights.items():
        w = reg[kind].map(lambda r: wmap.get(r, 0.0)).astype(float)
        y = w * ex
        res = {"regime": kind, "weights": wmap}
        for sp in ("TRAIN", "VAL", "TEST"):
            r = stats(y, T.SPLITS[sp]); r["on_share"] = float(w.loc[T.SPLITS[sp][0]:T.SPLITS[sp][1]].mean())
            res[sp] = r
        t0, t1 = T.SPLITS["TEST"]
        diff = (y - ex).loc[t0:t1]
        se = diff.std(ddof=1) * math.sqrt(52) / math.sqrt(max(len(diff), 1) / 52) if diff.std() > 0 else float("inf")
        res["gates"] = {"ci_lo_gt_0": bool(res["TEST"]["ci_lo"] > 0), "dsr_gt_0.95": bool(res["TEST"]["dsr"] > 0.95),
                        "beats_always_on_1se": bool(diff.mean() * 52 > se), "cmp_no_harm": "not run"}
        res["adopt"] = all(v is True for k, v in res["gates"].items() if k != "cmp_no_harm")
        summ[name] = res
        print(name, json.dumps({"weights": wmap, "gates": res["gates"], "adopt": res["adopt"]}), flush=True)
    pd.DataFrame({"ex": ex, **{f"reg_{k}": v for k, v in reg.items()}}).to_csv(os.path.join(a.out, "US_E1_weekly.csv"))
    with open(os.path.join(a.out, "summary_E1.json"), "w") as f:
        json.dump(summ, f, indent=1, default=str)
    print("wrote", os.path.join(a.out, "summary_E1.json"))
    return summ


if __name__ == "__main__":
    main()

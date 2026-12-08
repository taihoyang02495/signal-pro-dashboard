"""Technical v3 — amendment D1: monthly strategy rotation (US daily, Yahoo cache from C1).

Pre-registration: research/results/technical_v3_prereg_D1_rotation.md.
Pool = the 8 C1 rules + COMMON. At each month's last week, pick the pool rule with the highest
past-2-month score; hold that rule's current book for the next month; repeat.
  D1-hit: score = hit ratio (after costs) of trades that closed in the last 2 months (TY's rule)
  D1-ret: score = the rule's book return over the last 2 months
Only information realised by the decision close is used.

  /usr/bin/python3 tech_v3_rotation_us.py --bbg .../bbg-hist/panel --out .../tech_v3_results/C1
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
N_TRIALS = 172            # 170 + 2 rotation variants
SEEDS = 50
POOL = D.CANDIDATES + ("common",)
LOOKBACK_DAYS = 61        # "past 2 months"
MIN_TRADES = 10           # fewer closed trades in the window -> keep the previous rule
RT = None


def trades_with_returns(held: pd.DataFrame, tr: pd.DataFrame):
    """(exit_known_pos, ret) per trade. A trade held through week b-1 earns fwd[b-1] = tr[b]/tr[b-1];
    tr[b] is the open of week b+1, so the result is known at the close of week b+1 -> position b+1."""
    rt = T.ROUND_TRIP_COST["US"] + 2 * T.SLIPPAGE_PER_SIDE["US"]
    F = np.nan_to_num((tr.shift(-1) / tr - 1).to_numpy())
    h = held.to_numpy().astype(np.int8)
    out = []
    for j in range(h.shape[1]):
        col = h[:, j]
        starts = np.flatnonzero(np.diff(np.r_[0, col]) == 1)
        ends = np.flatnonzero(np.diff(np.r_[col, 0]) == -1) + 1
        for a, b in zip(starts, ends):
            if b >= h.shape[0]:
                continue                       # still open at the end of data
            out.append((b + 1, float(np.prod(1 + F[a:b, j]) - 1 - rt)))
    return out


def rotation(helds: dict, books: dict, tr: pd.DataFrame, metric: str):
    idx = tr.index
    month_end = pd.Series(idx, index=idx).groupby(idx.to_period("M")).transform("max") == idx
    known = {k: trades_with_returns(h, tr) for k, h in helds.items()} if metric == "hit" else None
    choice = pd.Series(index=idx, dtype=object)
    cur = "common"
    for i, d in enumerate(idx):
        if month_end.iloc[i]:
            lo = d - pd.Timedelta(days=LOOKBACK_DAYS)
            scores = {}
            for k in helds:
                if metric == "hit":
                    rs = [r for p, r in known[k] if p <= i and lo < idx[min(p, len(idx) - 1)] <= d]
                    if len(rs) >= MIN_TRADES:
                        scores[k] = float(np.mean(np.array(rs) > 0))
                else:
                    # book return for weeks t with fwd realised by d: t <= i-2
                    w = books[k].loc[(books[k].index > lo) & (books[k].index <= idx[max(i - 2, 0)])]
                    if len(w) >= 4:
                        scores[k] = float(np.prod(1 + w) - 1)
            if scores:
                best = max(scores.values())
                if scores.get(cur, -np.inf) < best:
                    cur = max(scores, key=scores.get)
        choice.iloc[i] = cur
    # the rule chosen at month-end d is used from the next week: shift by one week
    use = choice.shift(1).fillna("common")
    held = pd.DataFrame(False, index=idx, columns=tr.columns)
    for k, h in helds.items():
        m = (use == k).to_numpy()
        held.loc[m] = h.loc[m].to_numpy()
    return held, use


def evaluate(weights, W, reg, period, seeds):
    held = weights > 0                         # names held; weights may be counts (the equal mix)
    model = T.book_returns(weights, W["tr"], "US")
    rnd = pd.concat([T.book_returns(T.random_held(held, W["member"], s), W["tr"], "US") for s in range(seeds)], axis=1)
    sl = slice(period[0], period[1])
    ex = (model - rnd.mean(axis=1)).loc[sl]
    lo, hi = T.block_bootstrap_ci(ex, block=12, ppy=52)
    r = {"weeks": len(ex), "avg_names": float(held.loc[ex.index].sum(axis=1).mean()),
         "model_ann": T.ann_excess(model.loc[sl], 52), "excess_ann": T.ann_excess(ex, 52),
         "ci_lo": lo, "ci_hi": hi, "ir": T.ir(ex, 52), "dsr": T.deflated_sharpe(ex, N_TRIALS),
         "pct_vs_random": float((rnd.loc[sl].mean() < model.loc[sl].mean()).mean()),
         "regimes": T.regime_excess(ex, reg, ppy=52)}
    r.update(D.trade_stats(held, W["tr"], W["member"], period))
    return r, ex


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbg", required=True)
    ap.add_argument("--out", required=True, help="the C1 folder (Yahoo cache + validation live there)")
    a = ap.parse_args(argv)
    dm = M.load_market("US", a.bbg, os.path.join(a.out, "_noflows"))
    val = pd.read_csv(os.path.join(a.out, "yahoo_validation.csv"))
    keep = dict(zip(val.loc[val.ok, "bbg"], val.loc[val.ok, "yahoo"]))
    d = D.load_daily(a.out, [], downloader=lambda s: (_ for _ in ()).throw(SystemExit("Yahoo cache missing: run C1 first")))
    W = D.weekly_panels(d, dm["member"], keep)
    reg = M.regime_series(a.bbg)
    helds, books = {}, {}
    for k in POOL:
        b, s = D.rules(k, W)
        helds[k] = T.states(b, s)
        books[k] = T.book_returns(helds[k], W["tr"], "US")
    summ = {"n_trials": N_TRIALS, "pool": list(POOL), "lookback_days": LOOKBACK_DAYS}
    # benchmark: equal mix of all pool books (no switching), as a held weight count
    mix = sum(h.astype(int) for h in helds.values())
    exs = {}
    for name, metric in (("D1_hit", "hit"), ("D1_ret", "ret")):
        held, use = rotation(helds, books, W["tr"], metric)
        use.to_csv(os.path.join(a.out, f"US_{name}_choice.csv"))
        summ[name] = {"switches_per_year": float((use != use.shift()).sum() / (len(use) / 52)),
                      "choice_share": use.value_counts(normalize=True).round(3).to_dict()}
        for split in ("TRAIN", "VAL", "TEST"):
            r, ex = evaluate(held, W, reg, T.SPLITS[split], SEEDS)
            summ[name][split] = r
            exs[(name, split)] = ex
    for name, h in (("common", helds["common"]), ("mix", mix)):
        summ[name] = {}
        for split in ("TRAIN", "VAL", "TEST"):
            r, ex = evaluate(h, W, reg, T.SPLITS[split], SEEDS)
            summ[name][split] = r
            exs[(name, split)] = ex
    for name in ("D1_hit", "D1_ret"):
        t = summ[name]["TEST"]
        gates = {}
        for base in ("common", "mix"):
            diff = (exs[(name, "TEST")] - exs[(base, "TEST")]).dropna()
            se = diff.std(ddof=1) * math.sqrt(52) / math.sqrt(max(len(diff), 1) / 52)
            gates[f"beats_{base}_1se"] = bool(diff.mean() * 52 > se)
        gates.update({"ci_lo_gt_0": bool(t["ci_lo"] > 0),
                      "regimes_2of3": bool(sum(v > 0 for v in t["regimes"].values()) >= 2),
                      "dsr_gt_0.95": bool(t["dsr"] > 0.95), "cmp_no_harm": "not run"})
        summ[name]["gates"] = gates
        summ[name]["adopt"] = all(v is True for k, v in gates.items() if k != "cmp_no_harm")
        print(name, json.dumps({"gates": gates, "adopt": summ[name]["adopt"]}), flush=True)
    with open(os.path.join(a.out, "summary_D1.json"), "w") as f:
        json.dump(summ, f, indent=1, default=str)
    print("wrote", os.path.join(a.out, "summary_D1.json"))
    return summ


if __name__ == "__main__":
    main()

"""Technical v3 — amendment F2: US trend-only rules (daily Yahoo cache from C1).

Pre-registration: research/results/technical_v3_prereg_F2_trend.md.
Each rule is an absolute (time-series) trend rule per stock: BUY / SELL conditions on daily data,
sampled at each week's last close; trade at the next week's first open; index members only.

  /usr/bin/python3 tech_v3_trend_us.py --bbg .../bbg-hist/panel --out .../tech_v3_results/C1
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
import tech_v3_momentum_us as F  # noqa: E402

T.PPY = 52
N_TRIALS = 204            # 186 + 9 rules x 2 questions (selection, timing)
SEEDS = 50
CANDIDATES = ("ma50_200", "gc50_200", "above200", "ma50_slope", "turtle55", "tsmom12", "chandelier", "boll_break",
              "mkt_filter")


def trend_rules(c: pd.DataFrame, h: pd.DataFrame, lo: pd.DataFrame) -> dict:
    ma = {n: c.rolling(n, min_periods=n).mean() for n in (20, 50, 100, 200)}
    up = ma[50] > ma[200]
    fresh = up & (~up).astype(float).rolling(5, min_periods=1).max().astype(bool)
    slope = ma[50] > ma[50].shift(20)
    hi55 = h.shift(1).rolling(55, min_periods=55).max()
    hi20 = h.shift(1).rolling(20, min_periods=20).max()
    lo20 = lo.shift(1).rolling(20, min_periods=20).min()
    tsm = c.shift(21) / c.shift(252) - 1
    trng = pd.concat([h - lo, (h - c.shift()).abs(), (lo - c.shift()).abs()]).groupby(level=0).max().reindex(c.index)
    atr22 = trng.rolling(22, min_periods=22).mean()
    chand = c.rolling(22, min_periods=22).max() - 3 * atr22
    sd20 = c.rolling(20, min_periods=20).std()
    return {
        "ma50_200": ((c > ma[50]) & up, ~up),
        "gc50_200": (fresh & (c > ma[50]), ~up),
        "above200": (c > ma[200], c < ma[200]),
        "ma50_slope": (slope & (c > ma[50]), ~slope | (c < ma[50])),
        "turtle55": (c > hi55, c < lo20),
        "tsmom12": (tsm > 0, tsm <= 0),
        "chandelier": ((c > hi20) & (c > ma[100]), c < chand),
        "boll_break": (c > ma[20] + 2 * sd20, c < ma[20]),
        "mkt_filter": _market_filter(c),
    }


def _market_filter(c: pd.DataFrame):
    """Hold every name while the equal-weight universe index is above its 200-day average."""
    ew = (1 + c.pct_change(fill_method=None).mean(axis=1).fillna(0)).cumprod()
    on = ew > ew.rolling(200, min_periods=200).mean()
    b = pd.DataFrame(np.repeat(on.to_numpy()[:, None], c.shape[1], axis=1), index=c.index, columns=c.columns)
    return b, ~b


def timing_book(held: pd.DataFrame, W: dict) -> pd.Series:
    """Each held name gets 1/(number of index members); the rest sits in cash (0%). Costs on turnover."""
    n = W["member"].sum(axis=1).replace(0, np.nan)
    w = held.astype(float).div(n, axis=0).fillna(0.0)
    fwd = (W["tr"].shift(-1) / W["tr"] - 1).fillna(0.0)
    side = T.ROUND_TRIP_COST["US"] / 2 + T.SLIPPAGE_PER_SIDE["US"]
    return ((w * fwd).sum(axis=1) - w.diff().abs().sum(axis=1).fillna(w.sum(axis=1)) * side).iloc[:-1]


def ew_book(W: dict) -> pd.Series:
    fwd = (W["tr"].shift(-1) / W["tr"] - 1)
    return fwd.where(W["member"]).mean(axis=1).fillna(0.0).iloc[:-1]


def risk_stats(x: pd.Series, bench: pd.Series, period, n_boot=2000, block=12, seed=0) -> dict:
    a, b = x.loc[period[0]:period[1]], bench.loc[period[0]:period[1]]
    def sr(v):
        return float(v.mean() / v.std(ddof=1) * math.sqrt(52)) if v.std(ddof=1) > 0 else float("nan")
    def mdd(v):
        eq = (1 + v).cumprod(); return float((eq / eq.cummax() - 1).min())
    rng = np.random.default_rng(seed)
    n, diffs = len(a), []
    A, B = a.to_numpy(), b.to_numpy()
    for _ in range(n_boot):
        idx = np.concatenate([np.arange(s, s + block) % n for s in rng.integers(0, n, n // block + 1)])[:n]
        sa, sb = A[idx].std(ddof=1), B[idx].std(ddof=1)
        if sa > 0 and sb > 0:
            diffs.append(A[idx].mean() / sa - B[idx].mean() / sb)
    lo = float(np.percentile(diffs, 2.5) * math.sqrt(52)) if diffs else float("nan")
    return {"ann_ret": float((1 + a).prod() ** (52 / max(n, 1)) - 1), "ew_ann_ret": float((1 + b).prod() ** (52 / max(n, 1)) - 1),
            "sharpe": sr(a), "ew_sharpe": sr(b), "sharpe_diff_ci_lo": lo, "mdd": mdd(a), "ew_mdd": mdd(b),
            "invested_share": None}


def run(buy_w, sell_w, W, seeds, period, name):
    buy = (buy_w & W["member"]).fillna(False)
    sell = (sell_w | ~W["member"]).fillna(True)
    held = T.states(buy, sell)
    model = T.book_returns(held, W["tr"], "US")
    rnd = pd.concat([T.book_returns(T.random_held(held, W["member"], s), W["tr"], "US") for s in range(seeds)], axis=1)
    sl = slice(period[0], period[1])
    ex = (model - rnd.mean(axis=1)).loc[sl]
    lo, hi = T.block_bootstrap_ci(ex, block=12, ppy=52)
    out = {"rule": name, "weeks": len(ex), "avg_names": float(held.loc[ex.index].sum(axis=1).mean()) if len(ex) else 0.0,
           "model_ann": T.ann_excess(model.loc[sl], 52), "excess_ann": T.ann_excess(ex, 52), "ci_lo": lo, "ci_hi": hi,
           "ir": T.ir(ex, 52), "dsr": T.deflated_sharpe(ex, N_TRIALS),
           "pct_vs_random": float((rnd.loc[sl].mean() < model.loc[sl].mean()).mean())}
    out.update(D.trade_stats(held, W["tr"], W["member"], period))
    tb = timing_book(held, W)
    rs = risk_stats(tb, ew_book(W), period)
    n = W["member"].sum(axis=1).replace(0, np.nan)
    rs["invested_share"] = float((held.sum(axis=1) / n).loc[period[0]:period[1]].mean())
    out["timing"] = rs
    return out, ex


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
    inv = {v: k for k, v in keep.items()}
    cols = [s for s in keep.values() if s in d["Close"].columns]
    c, h, lo = (d[k][cols].rename(columns=inv) for k in ("Close", "High", "Low"))
    c = c.where(c > 0)
    widx, wcols = W["c"].index, W["c"].columns
    R = {k: tuple(F.sample_weekly(x.astype(float), c, widx).reindex(columns=wcols).fillna(0).astype(bool) for x in bs)
         for k, bs in trend_rules(c, h, lo).items()}
    reg = M.regime_series(a.bbg)
    rows = [run(*R[k], W, 20, T.SPLITS["TRAIN"], k)[0] for k in CANDIDATES]
    grid = pd.DataFrame(rows).sort_values("ir", ascending=False)
    grid.to_csv(os.path.join(a.out, "US_F2_train_grid.csv"), index=False)
    pick = grid.iloc[0]["rule"]
    summ = {"n_trials": N_TRIALS, "chosen": pick, "train_best_ir": float(grid.iloc[0]["ir"])}
    cb, cs = D.rules("common", W)
    exs = {}
    for label in ("chosen", "common"):
        for sp in ("TRAIN", "VAL", "TEST"):
            args = R[pick] if label == "chosen" else (cb, cs)
            r, ex = run(*args, W, SEEDS, T.SPLITS[sp], pick if label == "chosen" else "common")
            r["regimes"] = T.regime_excess(ex, reg, ppy=52)
            summ[f"{label}_{sp}"] = r
            exs[(label, sp)] = ex
    summ["all_VAL"] = [run(*R[k], W, 20, T.SPLITS["VAL"], k)[0] for k in CANDIDATES]
    ch = summ["chosen_TEST"]
    diff = (exs[("chosen", "TEST")] - exs[("common", "TEST")]).dropna()
    se = diff.std(ddof=1) * math.sqrt(52) / math.sqrt(max(len(diff), 1) / 52)
    gates = {"1_ci_lo_gt_0": bool(ch["ci_lo"] > 0),
             "2_regimes_2of3": bool(sum(v > 0 for v in ch["regimes"].values()) >= 2),
             "3_dsr_gt_0.95": bool(ch["dsr"] > 0.95),
             "4_beats_common_1se": bool(diff.mean() * 52 > se), "5_cmp_no_harm": "not run"}
    summ["gates"] = gates
    summ["adopt"] = all(v is True for k, v in gates.items() if k != "5_cmp_no_harm")
    # second question (risk filter vs equal-weight buy-and-hold), chosen on TRAIN Sharpe difference
    tsel = max(rows, key=lambda r: (r["timing"]["sharpe"] - r["timing"]["ew_sharpe"]))["rule"]
    summ["timing_chosen"] = tsel
    for sp in ("TRAIN", "VAL", "TEST"):
        summ[f"timing_{sp}"] = run(*R[tsel], W, 2, T.SPLITS[sp], tsel)[0]["timing"]
    tt = summ["timing_TEST"]
    summ["timing_gates"] = {"sharpe_diff_ci_lo_gt_0": bool(tt["sharpe_diff_ci_lo"] > 0),
                            "mdd_shallower": bool(tt["mdd"] > tt["ew_mdd"])}
    summ["timing_adopt"] = all(summ["timing_gates"].values())
    with open(os.path.join(a.out, "summary_F2.json"), "w") as f:
        json.dump(summ, f, indent=1, default=str)
    print("US F2", json.dumps({"chosen": pick, "gates": gates, "adopt": summ["adopt"], "timing_chosen": tsel,
                               "timing_gates": summ["timing_gates"]}), flush=True)
    print("wrote", os.path.join(a.out, "summary_F2.json"))
    return summ


if __name__ == "__main__":
    main()

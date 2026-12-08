"""Technical v3 — amendment F1: US momentum-indicator search (daily Yahoo cache from C1).

Pre-registration: research/results/technical_v3_prereg_F1_momentum.md.
Each candidate = one momentum indicator, computed daily, sampled at each week's last close, ranked across
index members: BUY top 20%, SELL below the median or not a member; trade at the next week's first open.

  /usr/bin/python3 tech_v3_momentum_us.py --bbg .../bbg-hist/panel --out .../tech_v3_results/C1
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
N_TRIALS = 186            # 177 + 9
SEEDS = 50
CANDIDATES = ("roc63", "rsi14", "macd_hist", "stoch14", "adx14", "tsi", "accel", "resid_mom", "voladj_mom")


def _ema(x, n):
    return x.ewm(span=n, adjust=False, min_periods=n).mean()


def indicators(c: pd.DataFrame, h: pd.DataFrame, lo: pd.DataFrame) -> dict:
    r = c.pct_change(fill_method=None)
    dc = c.diff()
    out = {}
    out["roc63"] = c / c.shift(63) - 1
    gain, loss = dc.clip(lower=0), (-dc).clip(lower=0)
    rs = gain.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean() / loss.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    out["rsi14"] = 100 - 100 / (1 + rs)
    macd = _ema(c, 12) - _ema(c, 26)
    out["macd_hist"] = (macd - _ema(macd, 9)) / c
    hh, ll = h.rolling(14, min_periods=14).max(), lo.rolling(14, min_periods=14).min()
    out["stoch14"] = (c - ll) / (hh - ll).replace(0, np.nan)
    up, dn = h.diff(), -lo.diff()
    pdm = up.where((up > dn) & (up > 0), 0.0)
    mdm = dn.where((dn > up) & (dn > 0), 0.0)
    trng = pd.concat([h - lo, (h - c.shift()).abs(), (lo - c.shift()).abs()]).groupby(level=0).max()
    trng = trng.reindex(c.index)
    atr = trng.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    pdi = 100 * pdm.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean() / atr
    mdi = 100 * mdm.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean() / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    out["adx14"] = dx.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean() * np.sign(pdi - mdi)
    out["tsi"] = 100 * _ema(_ema(dc, 25), 13) / _ema(_ema(dc.abs(), 25), 13)
    m6 = c.shift(21) / c.shift(126) - 1
    out["accel"] = m6 - (c.shift(126) / c.shift(231) - 1)
    mkt = r.mean(axis=1)
    beta = r.rolling(252, min_periods=200).cov(mkt).div(mkt.rolling(252, min_periods=200).var(), axis=0)
    e = r - beta.mul(mkt, axis=0)
    out["resid_mom"] = e.rolling(231, min_periods=180).sum().shift(21) / e.rolling(231, min_periods=180).std().shift(21)
    vol126 = r.rolling(126, min_periods=100).std() * math.sqrt(252)
    out["voladj_mom"] = (c.shift(21) / c.shift(252) - 1) / vol126
    return out


def sample_weekly(x: pd.DataFrame, c: pd.DataFrame, widx: pd.DatetimeIndex) -> pd.DataFrame:
    wk = c.index.to_period("W-FRI")
    last = c.groupby(wk).tail(1).index
    s = x.loc[last]
    s.index = s.index.to_period("W-FRI").end_time.normalize()
    return s.reindex(widx)


def run(score_w: pd.DataFrame, W: dict, seeds: int, period, name: str):
    pr = T.pct_rank(score_w, W["member"])
    buy = (pr >= 0.8) & W["member"]
    sell = (pr < 0.5) | ~W["member"]
    held = T.states(buy.fillna(False), sell.fillna(True))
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
    ind = indicators(c, h, lo)
    S = {k: sample_weekly(v, c, W["c"].index).reindex(columns=W["c"].columns) for k, v in ind.items()}
    reg = M.regime_series(a.bbg)
    rows = [run(S[k], W, 20, T.SPLITS["TRAIN"], k)[0] for k in CANDIDATES]
    grid = pd.DataFrame(rows).sort_values("ir", ascending=False)
    grid.to_csv(os.path.join(a.out, "US_F1_train_grid.csv"), index=False)
    pick = grid.iloc[0]["rule"]                          # all candidates have one indicator: best TRAIN IR
    summ = {"n_trials": N_TRIALS, "chosen": pick, "train_best_ir": float(grid.iloc[0]["ir"])}
    exs = {}
    W_common_b, W_common_s = D.rules("common", W)
    for label in ("chosen", "common"):
        for sp in ("TRAIN", "VAL", "TEST"):
            if label == "chosen":
                r, ex = run(S[pick], W, SEEDS, T.SPLITS[sp], pick)
            else:
                held = T.states(W_common_b, W_common_s)
                model = T.book_returns(held, W["tr"], "US")
                rnd = pd.concat([T.book_returns(T.random_held(held, W["member"], s), W["tr"], "US") for s in range(SEEDS)], axis=1)
                ex = (model - rnd.mean(axis=1)).loc[T.SPLITS[sp][0]:T.SPLITS[sp][1]]
                lo_, hi_ = T.block_bootstrap_ci(ex, block=12, ppy=52)
                r = {"rule": "common", "excess_ann": T.ann_excess(ex, 52), "ci_lo": lo_, "ci_hi": hi_, "ir": T.ir(ex, 52)}
            r["regimes"] = T.regime_excess(ex, reg, ppy=52)
            summ[f"{label}_{sp}"] = r
            exs[(label, sp)] = ex
    summ["all_VAL"] = [run(S[k], W, 20, T.SPLITS["VAL"], k)[0] for k in CANDIDATES]
    ch = summ["chosen_TEST"]
    diff = (exs[("chosen", "TEST")] - exs[("common", "TEST")]).dropna()
    se = diff.std(ddof=1) * math.sqrt(52) / math.sqrt(max(len(diff), 1) / 52)
    gates = {"1_ci_lo_gt_0": bool(ch["ci_lo"] > 0),
             "2_regimes_2of3": bool(sum(v > 0 for v in ch["regimes"].values()) >= 2),
             "3_dsr_gt_0.95": bool(ch["dsr"] > 0.95),
             "4_beats_common_1se": bool(diff.mean() * 52 > se), "5_cmp_no_harm": "not run"}
    summ["gates"] = gates
    summ["adopt"] = all(v is True for k, v in gates.items() if k != "5_cmp_no_harm")
    with open(os.path.join(a.out, "summary_F1.json"), "w") as f:
        json.dump(summ, f, indent=1, default=str)
    print("US F1", json.dumps({"chosen": pick, "gates": gates, "adopt": summ["adopt"]}), flush=True)
    print("wrote", os.path.join(a.out, "summary_F1.json"))
    return summ


if __name__ == "__main__":
    main()

"""Technical v3 — amendment C1: US daily (Yahoo) momentum / trend candidates.

Pre-registration: research/results/technical_v3_prereg_C1_us_daily.md (commit before running).

  /usr/bin/python3 tech_v3_daily_us.py --bbg ~/Documents/INVESTMENTS/signal-pro/bbg-hist/panel \
      --out ~/Documents/INVESTMENTS/signal-pro/tech_v3_results/C1

Universe: S&P 500 historical members (Bloomberg members_monthly) that Yahoo still serves and whose
Yahoo monthly returns match Bloomberg total-return months (guards against re-used tickers).
Signals at each week's last close; trade at the next week's first open; weekly rebalance.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tech_v3 as T  # noqa: E402
import tech_v3_monthly as M  # noqa: E402

T.PPY = 52
N_TRIALS = 170          # 162 earlier + 8 here
SEEDS = 50
SPLITS = T.SPLITS
CANDIDATES = ("ma20_120", "gcross", "hi52", "donchian", "dual_mom", "ma_vol", "pullback", "mom_hi52")
N_IND = {"ma20_120": 2, "gcross": 2, "hi52": 2, "donchian": 2, "dual_mom": 3, "ma_vol": 3,
         "pullback": 3, "mom_hi52": 3, "common": 2}


# ------------------------------------------------------------------ data
def yahoo_symbol(bbg: str) -> str | None:
    t = bbg.split()[0].replace("/", "-")
    return t if re.fullmatch(r"[A-Z]{1,5}(-[A-Z])?", t) else None


def download(symbols, start="2008-06-01", end="2026-12-05", chunk=100):
    import yfinance as yf
    out = {k: [] for k in ("Open", "High", "Low", "Close", "Volume")}
    for i in range(0, len(symbols), chunk):
        part = symbols[i:i + chunk]
        df = yf.download(part, start=start, end=end, auto_adjust=True, group_by="column",
                         threads=True, progress=False)
        for k in out:
            x = df[k] if isinstance(df.columns, pd.MultiIndex) else df[[k]].rename(columns={k: part[0]})
            out[k].append(x)
        print(f"downloaded {min(i + chunk, len(symbols))}/{len(symbols)}", flush=True)
    return {k: pd.concat(v, axis=1).sort_index() for k, v in out.items()}


def load_daily(cache: str, symbols, downloader=download):
    paths = {k: os.path.join(cache, f"yahoo_{k}.csv.gz") for k in ("Open", "High", "Low", "Close", "Volume")}
    if all(os.path.exists(p) for p in paths.values()):
        return {k: pd.read_csv(p, index_col=0, parse_dates=True) for k, p in paths.items()}
    d = downloader(symbols)
    for k, p in paths.items():
        d[k].to_csv(p, compression="gzip")
    return d


def validate(close: pd.DataFrame, tr_m: pd.DataFrame, sym_of: dict) -> pd.DataFrame:
    """Yahoo adjusted monthly return vs Bloomberg TR monthly return per ticker."""
    ym = close.resample("ME").last().pct_change(fill_method=None)
    bm = tr_m.pct_change(fill_method=None)
    bm.index = bm.index.to_period("M").to_timestamp("M")
    ym.index = ym.index.to_period("M").to_timestamp("M")
    rows = []
    for bbg, s in sym_of.items():
        if s not in ym.columns or bbg not in bm.columns:
            rows.append((bbg, s, 0, np.nan, np.nan, False)); continue
        j = pd.concat([ym[s], bm[bbg]], axis=1, keys=["y", "b"]).dropna()
        if len(j) < 24:
            rows.append((bbg, s, len(j), np.nan, np.nan, False)); continue
        c = j["y"].corr(j["b"]); mad = (j["y"] - j["b"]).abs().median()
        rows.append((bbg, s, len(j), c, mad, bool(c >= 0.90 and mad <= 0.01)))
    return pd.DataFrame(rows, columns=["bbg", "yahoo", "months", "corr", "med_abs_diff", "ok"])


def weekly_panels(d: dict, member_m: pd.DataFrame, keep: dict) -> dict:
    """keep: bbg ticker -> yahoo symbol (validated). Columns are bbg tickers."""
    inv = {v: k for k, v in keep.items()}
    D = {k: d[k][[s for s in keep.values() if s in d[k].columns]].rename(columns=inv) for k in d}
    c, h, lo, o, v = D["Close"], D["High"], D["Low"], D["Open"], D["Volume"]
    c = c.where(c > 0)
    wk = c.index.to_period("W-FRI")
    last = c.groupby(wk).tail(1).index            # each week's last session
    first_open = o.groupby(wk).head(1)
    first_open.index = first_open.index.to_period("W-FRI")
    ma = {n: c.rolling(n, min_periods=n).mean() for n in (20, 60, 120, 200)}
    hi252 = h.rolling(252, min_periods=200).max()
    brk = c > h.shift(1).rolling(20, min_periods=20).max()
    low20 = c < lo.shift(1).rolling(20, min_periods=20).min()
    up = (ma[20] > ma[120])
    fresh = up & (~up).astype(float).rolling(5, min_periods=1).max().astype(bool)
    f = {"c": c, "ma20": ma[20], "ma60": ma[60], "ma120": ma[120], "ma200": ma[200], "hi252": hi252,
         "brk": brk, "low20": low20, "fresh": fresh,
         "mom": c.shift(21) / c.shift(252) - 1, "r20": c / c.shift(20) - 1, "r5": c / c.shift(5) - 1,
         "vr": (c * v).rolling(20, min_periods=15).mean() / (c * v).rolling(60, min_periods=45).mean()}
    W = {k: x.loc[last] for k, x in f.items()}
    pi = W["c"].index.to_period("W-FRI")
    widx = pi.end_time.normalize()
    for k in W:
        W[k].index = widx
    # trade price: open of the NEXT week's first session, aligned to the signal week
    nxt = first_open.reindex(pi + 1)
    nxt.index = widx
    mem = member_m.reindex(columns=W["c"].columns).astype(float)
    mem.index = mem.index.to_period("M")
    member = mem.reindex(widx.to_period("M") - 1).fillna(0).astype(bool)   # last completed month-end list
    member.index = widx
    member &= W["c"].notna()
    W["member"], W["tr"] = member, nxt
    return W


# ------------------------------------------------------------------ rules
def rules(name: str, W: dict):
    c, m = W["c"], W["member"]
    trend120 = (c > W["ma120"]) & (W["ma20"] > W["ma120"])
    mom = T.pct_rank(W["mom"], m)
    if name == "common":
        buy, sell = (mom >= 0.8) & (c > W["ma200"]), (mom < 0.5) | (c < W["ma200"])
    elif name == "ma20_120":
        buy, sell = (c > W["ma20"]) & (W["ma20"] > W["ma120"]), (c < W["ma120"]) | (W["ma20"] < W["ma120"])
    elif name == "gcross":
        buy, sell = W["fresh"] & (c > W["ma20"]), W["ma20"] < W["ma120"]
    elif name == "hi52":
        buy, sell = (c >= 0.95 * W["hi252"]) & (c > W["ma120"]), (c < 0.85 * W["hi252"]) | (c < W["ma120"])
    elif name == "donchian":
        buy, sell = W["brk"] & (W["ma20"] > W["ma120"]), W["low20"] | (W["ma20"] < W["ma120"])
    elif name == "dual_mom":
        buy, sell = (mom >= 0.8) & (W["r20"] > 0) & (c > W["ma120"]), (mom < 0.5) | (c < W["ma120"])
    elif name == "ma_vol":
        buy = (c > W["ma20"]) & (W["ma20"] > W["ma120"]) & (W["vr"] > 1.0)
        sell = (c < W["ma120"]) | (W["ma20"] < W["ma120"])
    elif name == "pullback":
        buy, sell = trend120 & (T.pct_rank(W["r5"], m) <= 0.2), (c < W["ma120"]) | (W["ma20"] < W["ma120"])
    elif name == "mom_hi52":
        buy, sell = (mom >= 0.8) & (c >= 0.90 * W["hi252"]), (mom < 0.5) | (c < W["ma120"])
    else:
        raise ValueError(name)
    return (buy & m).fillna(False), (sell | ~m).fillna(True)


def trade_stats(held: pd.DataFrame, tr: pd.DataFrame, member: pd.DataFrame, period) -> dict:
    """Per-trade hit ratio after costs, absolute and vs equal-weight members over the same weeks."""
    fwd = (tr.shift(-1) / tr - 1)
    ew = fwd.where(member).mean(axis=1)
    rt = T.ROUND_TRIP_COST["US"] + 2 * T.SLIPPAGE_PER_SIDE["US"]
    lo, hi = pd.Timestamp(period[0]), pd.Timestamp(period[1])
    h = held.to_numpy(); F = fwd.to_numpy(); E = ew.to_numpy(); idx = held.index
    rets, rel = [], []
    for j in range(h.shape[1]):
        col = h[:, j].astype(np.int8)
        starts = np.flatnonzero(np.diff(np.r_[0, col]) == 1)
        ends = np.flatnonzero(np.diff(np.r_[col, 0]) == -1) + 1
        for a, b in zip(starts, ends):
            if not (lo <= idx[a] <= hi):
                continue
            fr = np.nan_to_num(F[a:b, j]); er = np.nan_to_num(E[a:b])
            r = np.prod(1 + fr) - 1 - rt
            rets.append(r); rel.append(r - (np.prod(1 + er) - 1))
    r, x = np.array(rets), np.array(rel)
    if not len(r):
        return {"trades": 0}
    w, l = r[r > 0], r[r <= 0]
    return {"trades": int(len(r)), "hit": float((r > 0).mean()), "hit_vs_ew": float((x > 0).mean()),
            "avg_win": float(w.mean()) if len(w) else 0.0, "avg_loss": float(l.mean()) if len(l) else 0.0,
            "payoff": float(w.mean() / -l.mean()) if len(w) and len(l) and l.mean() < 0 else float("nan"),
            "expectancy": float(r.mean()), "expectancy_vs_ew": float(x.mean())}


def run(name, W, seeds, period):
    buy, sell = rules(name, W)
    held = T.states(buy, sell)
    model = T.book_returns(held, W["tr"], "US")
    rnd = pd.concat([T.book_returns(T.random_held(held, W["member"], s), W["tr"], "US") for s in range(seeds)], axis=1)
    sl = slice(period[0], period[1])
    ex = (model - rnd.mean(axis=1)).loc[sl]
    pct = float((rnd.loc[sl].mean() < model.loc[sl].mean()).mean())
    lo, hi = T.block_bootstrap_ci(ex, block=12, ppy=52)
    out = {"rule": name, "n_ind": N_IND[name], "weeks": len(ex),
           "avg_names": float(held.loc[ex.index].sum(axis=1).mean()) if len(ex) else 0.0,
           "model_ann": T.ann_excess(model.loc[sl], 52), "excess_ann": T.ann_excess(ex, 52),
           "ci_lo": lo, "ci_hi": hi, "ir": T.ir(ex, 52), "dsr": T.deflated_sharpe(ex, N_TRIALS), "pct_vs_random": pct}
    out.update(trade_stats(held, W["tr"], W["member"], period))
    return out, ex


def main(argv=None, downloader=download):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbg", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    dm = M.load_market("US", a.bbg, os.path.join(a.out, "_noflows"))
    tickers = [t for t in dm["member"].columns if dm["member"][t].any()]
    sym_of = {t: yahoo_symbol(t) for t in tickers}
    sym_of = {k: v for k, v in sym_of.items() if v}
    d = load_daily(a.out, sorted(set(sym_of.values())), downloader)
    val = validate(d["Close"], dm["tr"], sym_of)
    val.to_csv(os.path.join(a.out, "yahoo_validation.csv"), index=False)
    keep = dict(zip(val.loc[val.ok, "bbg"], val.loc[val.ok, "yahoo"]))
    W = weekly_panels(d, dm["member"], keep)
    mem_all = dm["member"].sum(axis=1)
    cov = W["member"].sum(axis=1)
    coverage = {"members_ever": len(tickers), "yahoo_symbol": len(sym_of), "validated": len(keep),
                "avg_members_in_panel": float(cov.replace(0, np.nan).mean()),
                "avg_index_members": float(mem_all.replace(0, np.nan).mean())}
    print("coverage", coverage, flush=True)
    reg = M.regime_series(a.bbg)
    rows = [run(n, W, 20, SPLITS["TRAIN"])[0] for n in CANDIDATES]
    grid = pd.DataFrame(rows).sort_values("ir", ascending=False)
    grid.to_csv(os.path.join(a.out, "US_C1_train_grid.csv"), index=False)
    best = grid["ir"].max()
    se = 1 / math.sqrt(max(grid["weeks"].iloc[0] / 52, 1))
    pick = grid[grid["ir"] >= best - se].sort_values(["n_ind", "ir"], ascending=[True, False]).iloc[0]["rule"]
    summ = {"coverage": coverage, "chosen": pick, "train_best_ir": float(best), "n_trials": N_TRIALS}
    exs = {}
    for label, n in (("chosen", pick), ("common", "common")):
        for split in ("TRAIN", "VAL", "TEST"):
            r, ex = run(n, W, SEEDS, SPLITS[split])
            r["regimes"] = T.regime_excess(ex, reg, ppy=52)
            summ[f"{label}_{split}"] = r
            exs[(label, split)] = ex
            ex.to_csv(os.path.join(a.out, f"US_C1_{label}_{split}_excess.csv"))
    # every candidate on VAL too (descriptive; choice was made on TRAIN only)
    summ["all_VAL"] = [run(n, W, 20, SPLITS["VAL"])[0] for n in CANDIDATES]
    ch = summ["chosen_TEST"]
    diff = (exs[("chosen", "TEST")] - exs[("common", "TEST")]).dropna()
    se_d = diff.std(ddof=1) * math.sqrt(52) / math.sqrt(max(len(diff), 1) / 52) if len(diff) > 2 else float("nan")
    gates = {"1_ci_lo_gt_0": bool(ch["ci_lo"] > 0),
             "2_regimes_2of3": bool(sum(v > 0 for v in ch["regimes"].values()) >= 2),
             "3_dsr_gt_0.95": bool(ch["dsr"] > 0.95),
             "4_beats_common_1se": bool(pick != "common" and diff.mean() * 52 > se_d),
             "5_cmp_no_harm": "not run (separate step)"}
    summ["gates"] = gates
    summ["adopt"] = all(v is True for k, v in gates.items() if k != "5_cmp_no_harm")
    with open(os.path.join(a.out, "summary_C1.json"), "w") as f:
        json.dump(summ, f, indent=1, default=str)
    print("US C1", json.dumps({k: summ[k] for k in ("chosen", "gates", "adopt")}, default=str), flush=True)
    print("wrote", os.path.join(a.out, "summary_C1.json"))
    return summ


if __name__ == "__main__":
    main()

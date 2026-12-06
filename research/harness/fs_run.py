"""Run the pre-registered fundamental + style screen research in stages.

    FS_DATA=/path python research/harness/fs_run.py train     # choose coarse parameters on TRAIN
    FS_DATA=/path python research/harness/fs_run.py val       # VALIDATION with the TRAIN choices
    FS_DATA=/path python research/harness/fs_run.py test      # TEST, once, after the bar is in the prereg

Outputs JSON under research/results/fs/ (numbers only, no Bloomberg values per stock).
"""
from __future__ import annotations

import itertools
import json
import math
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import fs_panel  # noqa: E402
import fs_screen as fs  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "..", "results", "fs")
MKTS = ["US", "KR", "TW"]
NS = [10, 20, 30]
CACHE = os.environ.get("FS_CACHE", "/tmp/fs_cache")


def panels() -> dict[str, pd.DataFrame]:
    os.makedirs(CACHE, exist_ok=True)
    out = {}
    for m in MKTS:
        pk = os.path.join(CACHE, f"{m}.pkl")
        if os.path.exists(pk):
            out[m] = pd.read_pickle(pk)
        else:
            out[m] = fs_panel.build(m)
            out[m].to_pickle(pk)
    return out


def zcache(P: pd.DataFrame, m: str, p: dict) -> pd.DataFrame:
    key = f"{m}_z_{p['winsor']}_{p['scoring']}_{p['min_sector']}.pkl"
    pk = os.path.join(CACHE, key)
    if os.path.exists(pk):
        return pd.read_pickle(pk)
    Z = fs.zscore_all(P, p)
    Z.to_pickle(pk)
    return Z


def ic_table(P: pd.DataFrame, X: pd.DataFrame, start: str, end: str) -> pd.Series:
    """mean monthly Spearman IC of each column of X vs forward 1m return (>= 20 names a month)."""
    m = ((P["date"] >= start) & (P["date"] <= end)).values
    d = P.loc[m, "date"]
    R = X.loc[m].groupby(d).rank()
    y = P.loc[m, "fwd_ret"].groupby(d).rank()
    out = {}
    for c in X.columns:
        ok = R[c].notna()
        df = pd.DataFrame({"d": d[ok], "x": R[c][ok], "y": y[ok]})
        df["x"] = df.groupby("d")["x"].rank(); df["y"] = df.groupby("d")["y"].rank()
        g = df.groupby("d")
        cnt = g.size()
        ic = g.apply(lambda q: np.corrcoef(q["x"], q["y"])[0, 1] if len(q) >= 20 else np.nan)
        out[c] = float(ic.mean()) if len(ic) else np.nan
    return pd.Series(out)


def save(name: str, obj) -> None:
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w") as f:
        json.dump(obj, f, indent=1, default=lambda o: o if not isinstance(o, float) or o == o else None)


# ------------------------------------------------------------------ TRAIN
def stage_train() -> dict:
    t0 = time.time()
    a, b = fs.SPLITS["train"]
    Ps = panels()
    macro = fs_panel.macro()
    trials = 0
    log = {}

    # 1) scoring grid: winsor x scoring x min_sector, judged by mean factor IC across markets
    grid = []
    for w, sc, ms in itertools.product([0.01, 0.025, 0.05], ["z", "rank"], [5, 10, 15]):
        if sc == "rank" and w != 0.025:
            continue   # winsorising does not change ranks
        p = dict(fs.DEFAULT, winsor=w, scoring=sc, min_sector=ms)
        ics = []
        for m in MKTS:
            F = fs.factors_from_z(Ps[m], zcache(Ps[m], m, p), p)
            ics.append(ic_table(Ps[m], F, a, b))
        mean_ic = float(pd.concat(ics, axis=1).mean(axis=1).mean())
        grid.append({"winsor": w, "scoring": sc, "min_sector": ms, "mean_factor_ic": mean_ic})
        trials += 1
    g = pd.DataFrame(grid).sort_values("mean_factor_ic", ascending=False)
    best = g.iloc[0]
    # simpler wins within error: prefer the literature default (z, 2.5/97.5, 10) unless clearly worse
    default_row = g[(g.winsor == 0.025) & (g.scoring == "z") & (g.min_sector == 10)].iloc[0]
    p = dict(fs.DEFAULT)
    if best["mean_factor_ic"] - default_row["mean_factor_ic"] > 0.002:
        p.update(winsor=float(best["winsor"]), scoring=str(best["scoring"]), min_sector=int(best["min_sector"]))
    log["scoring_grid"] = grid

    # 2) metric-variant choices by the IC of the factor they feed
    Z = {m: zcache(Ps[m], m, p) for m in MKTS}
    met_ic = pd.concat([ic_table(Ps[m], Z[m], a, b) for m in MKTS], axis=1, keys=MKTS)
    log["metric_ic_train"] = met_ic.round(4).to_dict()
    mic = met_ic.mean(axis=1)
    p["mom"] = "mom12_1" if mic["mom12_1"] >= mic["mom6_1"] else "mom6_1"
    p["vol"] = "neg_vol12" if mic["neg_vol12"] >= mic["neg_vol6"] else "neg_vol6"
    rev = {"1m": (mic["rev_eps_1m"] + mic["rev_tp_1m"]) / 2, "3m": (mic["rev_eps_3m"] + mic["rev_tp_3m"]) / 2,
           "6m": (mic["rev_eps_6m"] + mic["rev_tp_6m"]) / 2, "accel": (mic["rev_eps_3m"] + mic["rev_eps_accel"]) / 2}
    p["rev"] = max(rev, key=rev.get)
    log["revision_variant_ic"] = rev
    trials += 2 + 4

    F = {m: fs.factors_from_z(Ps[m], Z[m], p) for m in MKTS}

    # 3) buffer, by the FS N=20 book vs turnover-matched null, pooled over markets
    buf = {}
    for bu in (1.5, 2.0, 3.0):
        ex = []
        for m in MKTS:
            sc = fs.composite(Ps[m], F[m], fs.CANDIDATES["FS"], None, None)
            bk = fs.run_book(Ps[m], sc, 20, m, bu, a, b)
            nul = fs.random_null(Ps[m], 20, m, a, b, bk["k_new"], n_books=300)
            ex.append(fs.evaluate(bk, nul, pd.Series(dtype=object))["excess_pp"])
        buf[bu] = float(np.mean(ex))
        trials += 1
    log["buffer_excess_pp"] = buf
    best_bu = max(buf, key=buf.get)
    p["buffer"] = 2.0 if buf[best_bu] - buf[2.0] < 1.0 else best_bu   # TY's "exit at rank > 2N" unless 1%p+ better

    # 4) regime definition and tilt from style-factor ICs by regime
    reg_grid = []
    best_reg = None
    for win, band in itertools.product([1, 3, 6, 12], [0.25, 0.5, 0.75]):
        reg = fs.regime_series(macro, win, band)
        tw = tilt_weights(Ps, F, reg, a, b)
        for tilt in (0.0, 0.5, 1.0):
            w = {r: {f: max(0.0, 1 + tilt * v) for f, v in d.items()} for r, d in tw.items()}
            ex = []
            for m in MKTS:
                sc = fs.composite(Ps[m], F[m], fs.CANDIDATES["S_tilt"], w, reg)
                bk = fs.run_book(Ps[m], sc, 20, m, p["buffer"], a, b)
                nul = fs.random_null(Ps[m], 20, m, a, b, bk["k_new"], n_books=200)
                ex.append(fs.evaluate(bk, nul, reg)["excess_pp"])
            row = {"window": win, "band": band, "tilt": tilt, "excess_pp": float(np.mean(ex))}
            reg_grid.append(row)
            trials += 1
            if best_reg is None or row["excess_pp"] > best_reg["excess_pp"]:
                best_reg = dict(row, weights=w)
    log["regime_grid"] = reg_grid
    zero = [r for r in reg_grid if r["tilt"] == 0.0]
    p["rate_window"], p["flat_band"], p["tilt"] = best_reg["window"], best_reg["band"], best_reg["tilt"]
    p["tilt_weights"] = best_reg["weights"]
    log["regime_best_vs_no_tilt_pp"] = best_reg["excess_pp"] - max(r["excess_pp"] for r in zero)
    log["trials"] = trials
    log["params"] = {k: v for k, v in p.items()}
    log["seconds"] = time.time() - t0
    save("train_choices.json", log)
    return p


def tilt_weights(Ps, F, reg, a, b) -> dict:
    """Per regime, each style factor's TRAIN IC scaled by the mean |IC| (pooled over markets)."""
    out = {}
    for r in ("rising", "falling", "flat"):
        ics = []
        for m in MKTS:
            P = Ps[m]
            mask = P["date"].map(reg) == r
            if mask.sum() == 0:
                continue
            ics.append(ic_table(P[mask], F[m].loc[mask, fs.LAYERS["style"]], a, b))
        s = pd.concat(ics, axis=1).mean(axis=1) if ics else pd.Series(0.0, index=fs.LAYERS["style"])
        scale = s.abs().mean() or 1.0
        out[r] = (s / scale).fillna(0.0).to_dict()
    return out


# ------------------------------------------------------------------ VAL / TEST
def stage_eval(split: str, p: dict, n_books: int = 1000) -> dict:
    a, b = fs.SPLITS[split]
    Ps = panels()
    macro = fs_panel.macro()
    reg = fs.regime_series(macro, p["rate_window"], p["flat_band"])
    res = {"split": split, "params": {k: v for k, v in p.items() if k != "tilt_weights"}, "rows": []}
    for m in MKTS:
        Z = zcache(Ps[m], m, p)
        F = fs.factors_from_z(Ps[m], Z, p)
        ew = Ps[m][(Ps[m]["date"] >= a) & (Ps[m]["date"] <= b)].groupby("date")["fwd_ret"].mean()
        for cname, cand in fs.CANDIDATES.items():
            sc = fs.composite(Ps[m], F, cand, p.get("tilt_weights"), reg)
            for n in NS:
                bk = fs.run_book(Ps[m], sc, n, m, p["buffer"], a, b)
                nul = fs.random_null(Ps[m], n, m, a, b, bk["k_new"], n_books=n_books)
                ev = fs.evaluate(bk, nul, reg)
                bk2 = fs.run_book(Ps[m], sc, n, m, p["buffer"], a, b, slip_mult=2.0)
                nul2 = fs.random_null(Ps[m], n, m, a, b, bk2["k_new"], n_books=300, slip_mult=2.0)
                ev2 = fs.evaluate(bk2, nul2, reg)
                ex = bk["net"] - nul.mean(axis=1).reindex(bk.index)
                res["rows"].append(dict(ev, mkt=m, cand=cname, n=n, ew_universe_cagr=fs.cagr(ew),
                                        excess_pp_x2slip=ev2["excess_pp"], pctile_x2slip=ev2["pctile_vs_null"],
                                        ex_sr_m=float(ex.mean() / ex.std()) if ex.std() > 0 else None,
                                        ex_skew=float(ex.skew()), ex_kurt=float(ex.kurt() + 3)))
                print(split, m, cname, n, round(ev["excess_pp"], 2), round(ev["pctile_vs_null"], 3), flush=True)
    # Deflated Sharpe on the full candidate family of this split
    srs = [r["ex_sr_m"] for r in res["rows"] if r["ex_sr_m"] is not None]
    var = float(np.var(srs)) if len(srs) > 1 else 0.0
    n_trials = len(res["rows"]) + int(json.load(open(os.path.join(OUT, "train_choices.json")))["trials"])
    for r in res["rows"]:
        if r["ex_sr_m"] is not None:
            r["dsr"] = fs.deflated_sharpe(r["ex_sr_m"], r["months"], n_trials, r["ex_skew"], r["ex_kurt"], var)
    res["n_trials_for_dsr"] = n_trials
    save(f"{split}_results.json", res)
    return res


def load_params() -> dict:
    d = json.load(open(os.path.join(OUT, "train_choices.json")))
    p = d["params"]
    return p


if __name__ == "__main__":
    stage = sys.argv[1]
    if stage == "train":
        print(json.dumps({k: v for k, v in stage_train().items() if k != "tilt_weights"}, indent=1))
    elif stage in ("val", "test"):
        if stage == "test" and os.environ.get("FS_TEST_OK") != "1":
            sys.exit("TEST is run once, after the adoption bar is committed to the prereg (set FS_TEST_OK=1).")
        stage_eval(stage, load_params())

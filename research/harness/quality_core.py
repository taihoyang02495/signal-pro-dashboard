"""Quality-core test. Pre-registration: research/results/quality_core_prereg.md.

    FS_DATA=/path/to/panel python research/harness/quality_core.py OUT.json
"""
from __future__ import annotations

import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import fs_panel  # noqa: E402
import fs_screen as fs  # noqa: E402
import fs_v2  # noqa: E402
from costs import ROUND_TRIP_COST  # noqa: E402

ERP, HIST, MIN_HIST = 5.0, 20, 12
ENTER, KEEP, BROKEN_Q = 0.80, 0.60, 4
SUB = {"2012-18": ("2012-01-01", "2018-12-31"), "2019-22": ("2019-01-01", "2022-12-31"),
       "2023-26": ("2023-01-01", "2026-10-31")}
N_TRIALS = 185
IDX = {"US": "SPX Index", "KR": "KOSPI2 Index", "TW": "TWSE Index"}


def classify(hist, hurdle: float) -> dict:
    """One name, one date. hist = known ROE observations, oldest first."""
    h = np.asarray(hist, float)
    h = h[~np.isnan(h)][-HIST:]
    if len(h) < MIN_HIST or not np.isfinite(hurdle):
        return {"grp": None, "share": np.nan, "broken": False}
    share = float((h > hurdle).mean())
    if share >= ENTER and h[-1] > hurdle:
        g = "C"
    elif np.clip(h, -50, 100).mean() > hurdle:
        g = "W"
    else:
        g = "R"
    return {"grp": g, "share": share, "broken": bool((h[-BROKEN_Q:] <= hurdle).all())}


def quality_table(mkt: str, P: pd.DataFrame, macro: pd.DataFrame) -> pd.DataFrame:
    """grp / share / broken for every (date, ticker) row of P, point in time."""
    q = fs_panel._read_long(os.path.join(fs_panel.DATA, f"{mkt}_Q.csv"))
    q = q[q["field"] == "RETURN_COM_EQY"].copy()
    lag = np.where(q["date"].dt.month == 12, 90, 60)
    q["avail"] = q["date"] + pd.to_timedelta(lag, unit="D")
    by = {t: (g["avail"].cummax().values.astype("datetime64[ns]"), g["value"].values)
          for t, g in q.sort_values(["ticker", "date"]).groupby("ticker")}
    hurdle = macro["USGG10YR Index"] + ERP
    out = []
    for d, t in zip(P["date"], P["ticker"]):
        known = []
        if t in by:
            av, v = by[t]
            known = v[: np.searchsorted(av, np.datetime64(d, "ns"), side="right")]
        out.append(classify(known, hurdle.get(d, np.nan)))
    return pd.DataFrame(out, index=P.index)


def nw(x: pd.Series, lag: int) -> dict:
    """Mean with a Newey-West t."""
    x = x.dropna()
    n = len(x)
    if n < 24:
        return {"n": n, "mean": None, "t": None, "p": None}
    e = (x - x.mean()).values
    s = e @ e / n
    for k in range(1, min(lag, n - 1) + 1):
        s += 2 * (1 - k / (lag + 1)) * (e[k:] @ e[:-k]) / n
    t = float(x.mean() / math.sqrt(max(s, 1e-12) / n))
    return {"n": n, "mean": float(x.mean()), "t": t, "p": math.erfc(abs(t) / math.sqrt(2))}


def by_sub(x: pd.Series) -> dict:
    return {k: (float(x[a:b].mean()) if x[a:b].notna().any() else None) for k, (a, b) in SUB.items()}


def core_book(D: pd.DataFrame, n: int, mkt: str) -> tuple[pd.DataFrame, list]:
    """D: rows with date, ticker, grp, share, broken, score, fwd_ret, adv, vol_m, inv, ew."""
    pos = fs.AUM_USD * fs.FX[mkt] / n
    held: dict = {}
    out, spells = [], []
    for dt, g in D.groupby("date", sort=True):
        g = g.set_index("ticker")
        ok = g["inv"] & (g["share"] >= KEEP) & ~g["broken"]
        keep = [t for t in held if t in g.index and ok[t]]
        el = g[g["inv"] & (g["grp"] == "C") & g["score"].notna()].sort_values("score", ascending=False)
        new = [t for t in el.index if t not in keep][: max(0, n - len(keep))]
        sold = [t for t in held if t not in keep]
        cost = 0.0
        for t in new + sold:
            adv, vm = g["adv"].get(t, np.nan), g["vol_m"].get(t, np.nan)
            sd = vm / math.sqrt(21) if pd.notna(vm) else 0.02
            imp = fs.IMPACT_K * sd * math.sqrt(pos / adv) if pd.notna(adv) and adv > 0 else 0.0
            cost += (ROUND_TRIP_COST[mkt] / 2 + fs.SLIP[mkt] + imp) / n
        for t in sold:
            spells.append((dt - held.pop(t)).days / 30.44)
        for t in new:
            held[t] = dt
        book = keep + new
        gross = (g.loc[book, "fwd_ret"].sum() + (n - len(book)) * g["ew"].iloc[0]) / n
        out.append({"date": dt, "gross": gross, "cost": cost, "net": gross - cost, "n": len(book),
                    "turnover": len(new) / n, "k_new": len(new)})
    return pd.DataFrame(out).set_index("date"), spells


def mdd(r: pd.Series) -> float:
    c = np.concatenate([[1.0], (1 + r).cumprod().values])
    return float((c / np.maximum.accumulate(c) - 1).min())


def run(mkt: str, macro: pd.DataFrame) -> dict:
    P = fs_panel.build(mkt)
    P = pd.concat([P, quality_table(mkt, P, macro)], axis=1)
    F = fs_v2.factors(P)
    P["score"] = F[["quality", "value", "revision"]].mean(axis=1, skipna=False)
    P["inv"] = fs.investable(P, 20, mkt)
    tri = fs_panel.monthly_wide(mkt)["TOT_RETURN_INDEX_GROSS_DVDS"].sort_index()
    last = tri.index[-1]
    filled = tri.ffill()                                   # delisted: last value kept
    res: dict = {}
    G = P[P["grp"].notna()].copy()
    cnt = G.groupby("date").size()
    G = G[G["date"].isin(cnt[cnt >= 50].index)]
    res["start"] = str(G["date"].min().date())
    res["share_of_universe"] = G.groupby("date")["grp"].value_counts(normalize=True).unstack().mean().to_dict()
    now = G[G["date"] == last]
    res["now_counts"] = now["grp"].value_counts().to_dict()
    res["leverage_median"] = (-G.groupby("grp")["neg_lev"].median()).to_dict()
    res["now"] = now.set_index("ticker")[["grp", "share", "broken"]].to_dict("index")

    tests = []
    for h in (1, 12, 36):
        fw = (filled.shift(-h) / filled - 1).iloc[:-h]
        s = fw.stack(future_stack=True).rename("f")
        X = G.merge(s, left_on=["date", "ticker"], right_index=True, how="inner").dropna(subset=["f"])
        u = X.groupby("date")["f"].mean()
        for g in ("C", "W"):
            ex = X[X["grp"] == g].groupby("date")["f"].mean() - u
            tests.append(dict(nw(ex, h), q="Q1", grp=g, h=h, sub=by_sub(ex)))
        if h == 12:
            C = X[(X["grp"] == "C") & X["ep_fwd"].notna()]
            cheap = C["ep_fwd"] > C.groupby("date")["ep_fwd"].transform("median")
            d = C[cheap].groupby("date")["f"].mean() - C[~cheap].groupby("date")["f"].mean()
            tests.append(dict(nw(d, 12), q="Q3", grp="C", h=12, sub=by_sub(d)))
        if h == 1:
            C = X[(X["grp"] == "C") & X["rev_eps_3m"].notna() & (X["rev_eps_3m"] != 0)]
            d = (C[C["rev_eps_3m"] > 0].groupby("date")["f"].mean()
                 - C[C["rev_eps_3m"] < 0].groupby("date")["f"].mean())
            tests.append(dict(nw(d, 1), q="Q4", grp="C", h=1, sub=by_sub(d)))
            cap = {}
            worst = u <= u.quantile(0.10)
            for g in ("C", "W"):
                r = X[X["grp"] == g].groupby("date")["f"].mean().reindex(u.index)
                cap[g] = {"up": float(r[u > 0].sum() / u[u > 0].sum()),
                          "down": float(r[u < 0].sum() / u[u < 0].sum()),
                          "worst_decile": float(r[worst].mean()),
                          "universe_worst_decile": float(u[worst].mean()), "n_worst": int(worst.sum())}
            res["capture"] = cap
    res["tests"] = tests

    # candidate book
    D = P[(P["date"] >= G["date"].min()) & (P["date"] < last)].copy()
    ew = G.groupby("date")["fwd_ret"].mean()
    D["ew"] = D["date"].map(ew)
    bk, spells = core_book(D, 20, mkt)
    a, b = str(bk.index[0].date()), str(bk.index[-1].date())
    nul = fs.random_null(P, 20, mkt, a, b, bk["k_new"], n_books=1000)
    ix = pd.read_csv(os.path.join(fs_panel.DATA, "index_tri.csv"), parse_dates=["date"])
    ix = ix[ix["index"] == IDX[mkt]].set_index("date")["tri"]
    ix.index = ix.index.to_period("M").to_timestamp("M")
    idx = (ix.shift(-1) / ix - 1).reindex(bk.index)
    ex = bk["net"] - nul.mean(axis=1)

    def per(lo, hi):
        s = slice(lo, hi)
        nc = nul.loc[s].apply(fs.cagr, axis=0)
        net = fs.cagr(bk["net"].loc[s])
        return {"months": len(bk.loc[s]), "net": net, "gross": fs.cagr(bk["gross"].loc[s]),
                "random_median": float(nc.median()), "pctile": float((nc < net).mean()),
                "index": fs.cagr(idx.loc[s]), "ew": fs.cagr(ew.loc[a:b].loc[s]),
                "mdd": mdd(bk["net"].loc[s]), "index_mdd": mdd(idx.loc[s])}
    res["book"] = {
        "full": per(a, b), **{k: per(*v) for k, v in SUB.items()}, "5y": per("2021-11-30", b),
        "turnover_yr": float(bk["turnover"].iloc[1:].mean() * 12),
        "cost_yr": float(bk["cost"].iloc[1:].mean() * 12),
        "avg_names": float(bk["n"].mean()), "min_names": int(bk["n"].min()),
        "spell_median_m": float(np.median(spells)) if spells else None, "n_spells": len(spells),
        "ex_sr_m": float(ex.mean() / ex.std()), "ex_skew": float(ex.skew()),
        "ex_kurt": float(ex.kurt() + 3), "n_obs": len(ex)}
    # what it would pick today (last month-end; no forward return)
    L = P[P["date"] == last]
    e = L[L["inv"] & (L["grp"] == "C") & L["score"].notna()].sort_values("score", ascending=False)
    res["top_now"], res["eligible_now"] = e["ticker"].head(20).tolist(), len(e)
    return res


def bh(ps: list, q: float = 0.10) -> list[bool]:
    m = len(ps)
    o = np.argsort(ps)
    k = max([i + 1 for i, j in enumerate(o) if ps[j] <= q * (i + 1) / m], default=0)
    out = [False] * m
    for j in o[:k]:
        out[j] = True
    return out


def main(out: str) -> None:
    macro = fs_panel.macro().sort_index()
    macro["USGG10YR Index"] = macro["USGG10YR Index"].ffill()
    R: dict = {m: run(m, macro) for m in ("US", "KR", "TW")}
    T = [t for m in R for t in R[m]["tests"]]
    for t, ok in zip(T, bh([1.0 if t["p"] is None else t["p"] for t in T])):
        t["bh_pass"] = ok
    var = float(np.var([R[m]["book"]["ex_sr_m"] for m in R], ddof=1))
    for m in R:
        b = R[m]["book"]
        b["dsr"] = fs.deflated_sharpe(b["ex_sr_m"], b["n_obs"], N_TRIALS, b["ex_skew"], b["ex_kurt"], var)
        b["bar"] = {"full": b["full"]["net"] > b["full"]["random_median"],
                    "subs": sum(b[k]["net"] > b[k]["random_median"] for k in SUB),
                    "mdd": b["full"]["mdd"] >= b["full"]["index_mdd"]}
        b["pass"] = b["bar"]["full"] and b["bar"]["subs"] >= 2 and b["bar"]["mdd"]
    R["paper_track_bar_passed"] = sum(R[m]["book"]["pass"] for m in ("US", "KR", "TW")) >= 2
    json.dump(R, open(out, "w"), indent=1, default=float)


if __name__ == "__main__":
    main(sys.argv[1])

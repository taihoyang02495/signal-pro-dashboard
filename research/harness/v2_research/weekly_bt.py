"""CMP weekly vs monthly rebalance (pre-registration research/results/cmp_weekly_prereg.md).

    FS_DATA=panel FS_CACHE=cache python research/harness/v2_research/weekly_bt.py \
        --px-dir DIR_WITH_{C1,G1_KR,G1_TW} OUT.json

Both books are run by the same code on the same data:
  * prices: daily Yahoo adjusted closes validated against Bloomberg TR (ok=True only);
    names without a validated Yahoo series are dropped from the universe of BOTH books;
  * momentum (12-1) and low volatility (12m) recomputed from daily closes at each
    decision date; every other metric is the latest monthly Bloomberg panel row
    available at that date (month-end data counts from the month's last session);
  * score = cmp-v2 regime composite; ranking = trailing average of the last k scores
    (weekly k=13, monthly k=3, i.e. ~3 months each);
  * rule = lib/cmp_book.select (hold rank <= 30, fill to 20 by rank, no tech priority);
  * fill at the decision-date close (both cadences); costs as cmp_backfill.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", ".."))
import fs_screen as fs  # noqa: E402
import fs_v2 as v2  # noqa: E402
from lib import cmp_book as B  # noqa: E402

PXDIR = {"US": "C1", "KR": "G1_KR", "TW": "G1_TW"}
N, BUF = 20, 30


def load_px(pxdir: str, mkt: str):
    d = os.path.join(pxdir, PXDIR[mkt])
    C = pd.read_csv(os.path.join(d, "yahoo_Close.csv.gz"), index_col=0, parse_dates=True).sort_index()
    v = pd.read_csv(os.path.join(d, "yahoo_validation.csv"))
    v = v[v["ok"]]
    return C, dict(zip(v["bbg"], v["yahoo"]))


def schedule(C: pd.DataFrame, cadence: str) -> pd.DatetimeIndex:
    s = C.dropna(how="all").index
    key = s.to_period("W-FRI") if cadence == "weekly" else s.to_period("M")
    return pd.DatetimeIndex(pd.Series(s, index=s).groupby(key).max().values)


def build(P: pd.DataFrame, C: pd.DataFrame, ymap: dict, dates: pd.DatetimeIndex) -> pd.DataFrame:
    P = P[P["ticker"].isin(ymap)].copy()
    pdates = np.array(sorted(P["date"].unique()), dtype="datetime64[ns]")
    sess = C.dropna(how="all").index
    month_last = pd.Series(sess, index=sess).groupby(sess.to_period("M")).max()
    lr = np.log(C).diff()
    vol = lr.rolling(252, min_periods=200).std() * math.sqrt(21)
    pos = {d: i for i, d in enumerate(C.index)}
    rows = []
    for i, d in enumerate(dates):
        key = d + pd.offsets.MonthEnd(0) if d == month_last.get(d.to_period("M")) else d
        j = np.searchsorted(pdates, np.datetime64(key), side="right") - 1
        if j < 0:
            continue
        m = pd.Timestamp(pdates[j])
        g = P[P["date"] == m].copy()
        yt = g["ticker"].map(ymap)
        k = pos[d]
        if k < 252:
            continue
        c_now, c21, c252 = C.iloc[k], C.iloc[k - 21], C.iloc[k - 252]
        g["mom12_1"] = (c21 / c252 - 1).reindex(yt).values
        g["neg_vol12"] = (-vol.iloc[k]).reindex(yt).values
        if i + 1 < len(dates):
            fwd = C.loc[dates[i + 1]] / c_now - 1
            g["fwd_ret"] = fwd.reindex(yt).values
        else:
            g["fwd_ret"] = np.nan
        g["fwd_missing"] = g["fwd_ret"].isna()
        g["src"], g["date"] = m, d
        rows.append(g)
    return pd.concat(rows, ignore_index=True)


def run(P: pd.DataFrame, R: pd.DataFrame, mkt: str, k: int, start: str) -> list[dict]:
    Z = fs.zscore_all(P, v2.PARAMS)
    F = v2.factors(P, Z)
    Rw = R.reindex(pd.to_datetime(P.groupby("date")["src"].first())).set_axis(sorted(P["date"].unique()))
    S = v2.scores(P, F, Rw, "sum")
    sc = v2.smooth(P, S["score"], k)
    D = P[["date", "ticker", "fwd_ret", "fwd_missing", "adv", "vol_m"]].assign(score=sc.values)
    D["investable"] = fs.investable(P, N, mkt).values
    D = D[D["date"] >= start]
    rt, slip = fs.ROUND_TRIP_COST[mkt], fs.SLIP[mkt]
    pos_local = fs.AUM_USD * fs.FX[mkt] / N
    held, out = [], []
    for dt, g in D.groupby("date", sort=True):
        ok = g["investable"] & g["score"].notna()
        g = g.assign(rank=np.nan)
        g.loc[ok, "rank"] = g.loc[ok, "score"].rank(ascending=False, method="first")
        cl = [{"ticker": t, "rank": (int(r) if pd.notna(r) else None), "tech": None}
              for t, r in zip(g["ticker"], g["rank"])]
        targets, trades = B.select(cl, held, N, BUF)
        gi = g.set_index("ticker")
        cost = 0.0
        for tr in trades:
            t = tr["ticker"]
            adv = gi["adv"].get(t, np.nan) if t in gi.index else np.nan
            volm = gi["vol_m"].get(t, np.nan) if t in gi.index else np.nan
            sig_d = (volm / math.sqrt(21)) if pd.notna(volm) else 0.02
            imp = fs.IMPACT_K * sig_d * math.sqrt(pos_local / adv) if pd.notna(adv) and adv > 0 else 0.0
            cost += (rt / 2 + slip + imp) / N
        book = [x["ticker"] for x in targets]
        fr = gi.reindex(book)["fwd_ret"]
        out.append({"date": dt, "n": len(book), "trades": len(trades), "cost": cost,
                    "gross": float(fr.fillna(0).mean()) if book else 0.0,
                    "missing": int(fr.isna().sum()),
                    "ew": float(g.loc[g["investable"], "fwd_ret"].mean())})
        held = book
    for a, b in zip(out, out[1:]):
        a["end"] = b["date"]
    return out[:-1]   # last decision has no forward return


def stats(rows: list[dict], start: str, end: str) -> dict:
    r = [x for x in rows if pd.Timestamp(start) <= x["date"] < pd.Timestamp(end)]
    if len(r) < 2:
        return {}
    yrs = (r[-1]["date"] - r[0]["date"]).days / 365.25 + (r[1]["date"] - r[0]["date"]).days / 365.25
    net = np.array([x["gross"] - x["cost"] for x in r])
    gross = np.array([x["gross"] for x in r])
    nav = np.cumprod(1 + net)
    dd = float((nav / np.maximum.accumulate(nav) - 1).min())
    cagr = lambda a: float(np.prod(1 + a) ** (1 / yrs) - 1)
    return {"periods": len(r), "years": round(yrs, 2), "cagr_net": cagr(net), "cagr_gross": cagr(gross),
            "cost_pa": float(sum(x["cost"] for x in r) / yrs), "trades_pa": sum(x["trades"] for x in r) / yrs,
            "one_way_turnover_pa": sum(x["trades"] for x in r) / 2 / N / yrs, "mdd": dd,
            "missing_name_periods": sum(x["missing"] for x in r), "ew_cagr": cagr(np.array([x["ew"] for x in r]))}


def diff_se(w: list[dict], m: list[dict], start: str, end: str) -> dict:
    """Monthly net-return difference (weekly compounded within each month) and its SE."""
    def monthly(rows):
        # each return is assigned to the month in which its holding period ends
        s = pd.Series({x["end"]: x["gross"] - x["cost"] for x in rows
                       if pd.Timestamp(start) <= x["date"] < pd.Timestamp(end)})
        return (1 + s).groupby(s.index.to_period("M")).prod() - 1
    a, b = monthly(w), monthly(m)
    j = a.index.intersection(b.index)
    d = a[j] - b[j]
    return {"months": len(d), "mean_diff_pm": float(d.mean()), "se_pm": float(d.std() / math.sqrt(len(d))),
            "t": float(d.mean() / (d.std() / math.sqrt(len(d)))) if d.std() > 0 else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--px-dir", required=True)
    ap.add_argument("--markets", default="US,KR,TW")
    a = ap.parse_args()
    R = v2.regimes()
    res = {}
    periods = {"5y": ("2021-11-30", "2026-12-01"), "2011-26": ("2011-01-01", "2026-12-01")}
    for mkt in a.markets.split(","):
        P0 = pd.read_pickle(os.path.join(os.environ["FS_CACHE"], f"{mkt}.pkl")).reset_index(drop=True)
        C, ymap = load_px(a.px_dir, mkt)
        books = {}
        for cad, k in (("weekly", 13), ("monthly", 3)):
            dates = schedule(C, cad)
            dates = dates[(dates >= "2010-06-01") & (dates <= "2026-11-30")]
            P = build(P0, C, ymap, dates)
            books[cad] = run(P, R, mkt, k, "2010-09-01")
            print(mkt, cad, len(books[cad]), flush=True)
        res[mkt] = {p: {cad: stats(books[cad], *rng) for cad in books} | {"diff": diff_se(books["weekly"], books["monthly"], *rng)}
                    for p, rng in periods.items()}
        print(json.dumps(res[mkt], indent=1, default=str), flush=True)
    json.dump(res, open(a.out, "w"), indent=1, default=str)


if __name__ == "__main__":
    main()

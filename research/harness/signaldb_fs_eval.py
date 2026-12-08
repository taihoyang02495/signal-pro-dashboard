"""Signals DB phase 2: which fundamental/style changes to show.
Pre-registration: research/results/signaldb_fs_prereg.md (read it first; nothing here is tuned).

    FS_DATA=panel FS_CACHE=cache python research/harness/signaldb_fs_eval.py OUTDIR \
        --px-dir DIR_WITH_{C1,G1_KR,G1_TW} [--markets US,KR,TW]

Scores every weekly decision date 2010-06..2026-11 with the live checklist path
(cmp_weekly.checklist, inlined for all dates: same panel, same factors, same 13-week
average rank), then for each change type compares hit rates over the next 20 sessions
with the base rate, TRAIN/VAL/TEST, BH q=10%.

Writes OUTDIR/signaldb_fs_thresholds.json (read by lib/signaldb_fs.py via the loader),
OUTDIR/signaldb_fs_eval.json (all cells) and OUTDIR/fs_weekly_{M}.csv.gz (the scored
weekly panel, last 5 years, for scripts/signaldb_fs_load.py).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "v2_research"))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import fs_screen as fs  # noqa: E402
import fs_v2 as v2  # noqa: E402
import weekly_bt as W  # noqa: E402
from fs_live import yahoo  # noqa: E402
from lib.signaldb_fs import band  # noqa: E402
from lib.signaldb_stats import bh  # noqa: E402

H = 20
SPLITS = {"TRAIN": ("2011-01-01", "2018-12-31"), "VAL": ("2019-01-01", "2022-12-31"),
          "TEST": ("2023-01-01", "2026-11-30")}
PCTS = (90, 95, 99)
CONT = ["score_raw"] + v2.FACTORS
Q = 0.10


def binom_p(h: int, n: int, p0: float) -> float:
    """Two-sided exact binomial p (scipy); normal approximation if scipy is missing.
    lib.signaldb_stats.binom_p sums the pmf directly and overflows at these n."""
    try:
        from scipy.stats import binomtest
        return float(binomtest(h, n, p0).pvalue)
    except ImportError:
        import math
        sd = math.sqrt(n * p0 * (1 - p0)) or 1e-12
        z = abs(h - n * p0) / sd
        return math.erfc(z / math.sqrt(2))


def scored_panel(mkt: str, px_dir: str) -> pd.DataFrame:
    P0 = pd.read_pickle(os.path.join(os.environ["FS_CACHE"], f"{mkt}.pkl")).reset_index(drop=True)
    C, ymap = W.load_px(px_dir, mkt)
    dates = W.schedule(C, "weekly")
    dates = dates[(dates >= "2010-06-01") & (dates <= "2026-11-30")]
    P = W.build(P0, C, ymap, dates)
    R = v2.regimes()
    Z = fs.zscore_all(P, v2.PARAMS)
    F = v2.factors(P, Z)
    src = P.groupby("date")["src"].first()
    Rw = R.reindex(pd.to_datetime(src.values)).set_axis(src.index)
    S = v2.scores(P, F, Rw, "sum")
    S["score_raw"] = S["score"]
    S["score"] = v2.smooth(P, S["score_raw"], 13)
    D = pd.concat([P[["date", "ticker", "sector", "adv"]], F, S], axis=1)
    D["investable"] = fs.investable(P, W.N, mkt).values
    ok = D["investable"] & D["score"].notna()
    D["rank"] = np.nan
    D.loc[ok, "rank"] = D[ok].groupby("date")["score"].rank(ascending=False, method="first")
    # 20-session forward return from the decision-date close, excess vs EW investable universe
    pos = {d: i for i, d in enumerate(C.index)}
    fwd = {}
    for d in D["date"].unique():
        k = pos[pd.Timestamp(d)]
        if k + H < len(C.index):
            fwd[pd.Timestamp(d)] = C.iloc[k + H] / C.iloc[k] - 1
    yt = D["ticker"].map(ymap)
    D["fwd20"] = [fwd[d].get(y, np.nan) if d in fwd else np.nan for d, y in zip(D["date"], yt)]
    ew = D[D["investable"]].groupby("date")["fwd20"].mean()
    D["ex20"] = D["fwd20"] - D["date"].map(ew)
    D["yticker"] = [yahoo(t, mkt) for t in D["ticker"]]
    return D.sort_values(["ticker", "date"]).reset_index(drop=True)


def changes(D: pd.DataFrame) -> pd.DataFrame:
    g = D.groupby("ticker")
    out = D[["date", "ticker", "ex20"]].copy()
    out["prev_date"] = g["date"].shift(1)
    for c in CONT:
        out[c] = D[c] - g[c].shift(1)
    b = D["rank"].map(band)
    out["band"] = (g["rank"].shift(1).map(band) - b).where(out["prev_date"].notna())
    # only consecutive weeks count as a week-over-week change
    dates = np.array(sorted(D["date"].unique()))
    nxt = {dates[i]: dates[i + 1] for i in range(len(dates) - 1)}
    out = out[out["prev_date"].map(nxt) == out["date"]]
    wk = {d: i for i, d in enumerate(dates)}
    out["wk"] = out["date"].map(wk)
    return out


def in_split(s: pd.Series, name: str) -> pd.Series:
    a, b = SPLITS[name]
    return (s >= a) & (s <= b)


def cell(X: pd.DataFrame, mask: pd.Series, up: bool) -> dict:
    ev = X[mask & X["ex20"].notna()]
    allx = X[X["ex20"].notna() & X["date"].isin(ev["date"].unique())] if len(ev) else X.iloc[0:0]
    n = len(ev)
    h = int((ev["ex20"] > 0).sum() if up else (ev["ex20"] < 0).sum())
    base = float(((allx["ex20"] > 0) if up else (allx["ex20"] < 0)).mean()) if len(allx) else None
    p = binom_p(h, n, base) if (n and base is not None) else None
    return {"n": n, "h": h, "rate": h / n if n else None, "base": base, "p": p}


def evaluate(D: pd.DataFrame, X: pd.DataFrame) -> dict:
    res = {"types": {}}
    tr = X[in_split(X["date"], "TRAIN")]
    specs = [("band", None)] + [(c, p) for c in CONT for p in PCTS]
    cells = {}
    for typ, pct in specs:
        k = None if pct is None else float(np.nanpercentile(tr[typ].abs(), pct))
        for d_up in (True, False):
            mag = X[typ] if pct is None else X[typ]
            m = (mag > 0) if d_up else (mag < 0)
            if k is not None:
                m = m & (mag.abs() >= k)
            m = m.fillna(False)
            r = {}
            for sp in SPLITS:
                r[sp] = {f"off{o}": cell(X, m & in_split(X["date"], sp) & (X["wk"] % 4 == o), d_up) for o in range(4)}
            cells[(typ, pct, d_up)] = {"k": k, **r}
    for sp in SPLITS:
        keys = [key for key in cells if cells[key][sp]["off0"]["p"] is not None]
        rej = bh([cells[key][sp]["off0"]["p"] for key in keys], Q)
        for key, rj in zip(keys, rej):
            cells[key][sp]["bh_reject"] = bool(rj)
    for typ in ["band"] + CONT:
        best = None
        for pct in ((None,) if typ == "band" else PCTS):
            for d_up in (True, False):
                c = cells[(typ, pct, d_up)]
                t0, v0 = c["TRAIN"]["off0"], c["VAL"]["off0"]
                if not c["TRAIN"].get("bh_reject") or t0["rate"] is None or v0["rate"] is None:
                    continue
                sgn = np.sign(t0["rate"] - t0["base"])
                v_ok = np.sign(v0["rate"] - v0["base"]) == sgn and v0["p"] is not None and v0["p"] / 2 < 0.10
                offs = all(c["TRAIN"][f"off{o}"]["rate"] is not None and
                           np.sign(c["TRAIN"][f"off{o}"]["rate"] - c["TRAIN"][f"off{o}"]["base"]) == sgn
                           for o in (1, 2, 3))
                if v_ok and offs:
                    gap = abs(v0["rate"] - v0["base"])
                    if best is None or gap > best[0]:
                        best = (gap, pct, d_up, sgn)
        if best:
            _, pct, d_up, sgn = best
            k = cells[(typ, pct, d_up)]["k"]
            verdict = "기준률보다 높음" if sgn > 0 else "기준률보다 낮음"
            res["types"][typ] = {"k": k, "pct": pct, "informative": True, "direction": "up" if d_up else "down",
                                 "verdict": verdict}
        else:
            k = None if typ == "band" else cells[(typ, 95, True)]["k"]
            res["types"][typ] = {"k": k, "pct": None if typ == "band" else 95, "informative": False,
                                 "verdict": "큰 변화 (예측 신호 아님)"}
    res["cells"] = [{"type": t, "pct": p, "dir": "up" if u else "down", **c} for (t, p, u), c in cells.items()]
    # morning-scan load: changes per week at the chosen k among top-50 ranked names (proxy for the default scope)
    rk = D.set_index(["date", "ticker"])["rank"]
    Xr = X.assign(rank=rk.reindex(pd.MultiIndex.from_frame(X[["date", "ticker"]])).values)
    scope = Xr["rank"] <= 50
    load = {}
    for typ, spec in res["types"].items():
        m = (Xr[typ] != 0) if typ == "band" else (Xr[typ].abs() >= (spec["k"] or np.inf))
        sel = Xr[m.fillna(False) & scope & in_split(Xr["date"], "TEST")]
        load[typ] = round(len(sel) / max(1, Xr.loc[in_split(Xr["date"], "TEST"), "date"].nunique()), 2)
    res["per_week_top50_TEST"] = load
    res["per_week_total"] = round(sum(load.values()), 2)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--px-dir", required=True)
    ap.add_argument("--markets", default="US,KR,TW")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    thr, full = {}, {}
    for m in a.markets.split(","):
        D = scored_panel(m, a.px_dir)
        X = changes(D)
        r = evaluate(D, X)
        thr[m] = r["types"]
        full[m] = r
        keep = D[D["date"] >= "2021-11-01"][["date", "ticker", "yticker", "sector", "rank", "score", "score_raw",
                                               "F", "S"] + v2.FACTORS]
        keep.to_csv(os.path.join(a.outdir, f"fs_weekly_{m}.csv.gz"), index=False, float_format="%.4f")
        print(m, json.dumps(r["types"], ensure_ascii=False), "per week:", r["per_week_total"], flush=True)
    meta = {"prereg": "research/results/signaldb_fs_prereg.md", "trials_per_market": 22, "horizon": H, "q": Q}
    json.dump({"meta": meta, "markets": thr}, open(os.path.join(a.outdir, "signaldb_fs_thresholds.json"), "w"),
              ensure_ascii=False, indent=1, default=float)
    json.dump(full, open(os.path.join(a.outdir, "signaldb_fs_eval.json"), "w"), ensure_ascii=False, indent=1,
              default=lambda o: None if o is None else float(o) if isinstance(o, (np.floating, np.integer)) else str(o))


if __name__ == "__main__":
    main()

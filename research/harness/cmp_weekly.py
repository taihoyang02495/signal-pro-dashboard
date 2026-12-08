"""Live checklist for the weekly CMP decision (TY 2026-12-08: trade weekly, below bar).

    FS_DATA=panel [FS_CACHE=cache] python research/harness/cmp_weekly.py OUTDIR --asof 2026-12-11 \
        (--px-dir DIR_WITH_{C1,G1_KR,G1_TW} | --tri-csv daily_tri.csv) [--cadence weekly|monthly]

Scores the universe exactly as the weekly backtest did (v2_research/weekly_bt.py,
pre-registration research/results/cmp_weekly_prereg.md):
  * every Bloomberg metric = the latest monthly panel row available at the decision date
    (month-end data counts from the month's last session);
  * momentum (12-1) and low volatility (12m) recomputed from daily closes at each date;
  * score = cmp-v2 regime composite, ranked on the average of the last 13 weekly scores
    (--cadence monthly: last 3 month-end scores; this is the monthly shadow book).

Output: OUTDIR/backfill_regime_{M}.json in the format scripts/cmp_decide.py reads
(months[-1] = the decision date with the full checklist and per-name cost estimates).

--tri-csv: tidy daily total-return index from Bloomberg (columns date, ticker, tri; ticker
as in the panel, e.g. "MU UW Equity"), at least 13 months plus the smoothing window.
--px-dir: Yahoo adjusted closes validated against Bloomberg (tech_v3_results layout).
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
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "v2_research"))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import fs_panel  # noqa: E402
import fs_screen as fs  # noqa: E402
import fs_v2 as v2  # noqa: E402
import weekly_bt as W  # noqa: E402
from cmp_backfill import clean, _r  # noqa: E402
from fs_live import yahoo  # noqa: E402

K = {"weekly": 13, "monthly": 3}
HISTORY = {"weekly": 20, "monthly": 4}       # decision dates scored (smoothing window + slack)


def load_panel(mkt: str) -> pd.DataFrame:
    cache = os.environ.get("FS_CACHE")
    if cache and os.path.exists(os.path.join(cache, f"{mkt}.pkl")):
        return pd.read_pickle(os.path.join(cache, f"{mkt}.pkl")).reset_index(drop=True)
    return fs_panel.build(mkt).reset_index(drop=True)


def load_tri(path: str, mkt: str, tickers) -> tuple[pd.DataFrame, dict]:
    t = pd.read_csv(path, parse_dates=["date"])
    t = t[t["ticker"].isin(set(tickers))]
    C = t.pivot_table(index="date", columns="ticker", values="tri").sort_index()
    return C, {c: c for c in C.columns}


def checklist(mkt: str, asof: str, cadence: str, C: pd.DataFrame, ymap: dict, names: dict) -> dict:
    P0 = load_panel(mkt)
    dates = W.schedule(C, cadence)
    dates = dates[dates <= pd.Timestamp(asof)][-HISTORY[cadence]:]
    if len(dates) == 0 or dates[-1] != pd.Timestamp(asof):
        raise SystemExit(f"{mkt}: no {cadence} decision date at {asof} in the price file "
                         f"(last {dates[-1].date() if len(dates) else None})")
    P = W.build(P0, C, ymap, dates)
    R = v2.regimes()
    Z = fs.zscore_all(P, v2.PARAMS)
    F = v2.factors(P, Z)
    src = P.groupby("date")["src"].first()
    Rw = R.reindex(pd.to_datetime(src.values)).set_axis(src.index)
    S = v2.scores(P, F, Rw, "sum")
    S["score_raw"] = S["score"]
    S["score"] = v2.smooth(P, S["score_raw"], K[cadence])
    D = pd.concat([P[["date", "ticker", "sector", "adv", "vol_m", "src"]], F, S], axis=1)
    D["investable"] = fs.investable(P, W.N, mkt).values
    g = D[D["date"] == pd.Timestamp(asof)].copy()
    ok = g["investable"] & g["score"].notna()
    g["rank"] = np.nan
    g.loc[ok, "rank"] = g.loc[ok, "score"].rank(ascending=False, method="first")
    g["F_pct"] = g.groupby("sector")["F"].rank(pct=True) * 100
    g["S_pct"] = g.groupby("sector")["S"].rank(pct=True) * 100
    rt, slip = fs.ROUND_TRIP_COST[mkt], fs.SLIP[mkt]
    pos_local = fs.AUM_USD * fs.FX[mkt] / W.N
    rows = []
    for _, r in g.iterrows():
        sig_d = (r["vol_m"] / math.sqrt(21)) if pd.notna(r["vol_m"]) else 0.02
        imp = fs.IMPACT_K * sig_d * math.sqrt(pos_local / r["adv"]) if pd.notna(r["adv"]) and r["adv"] > 0 else 0.0
        rows.append({"ticker": yahoo(r["ticker"], mkt), "bbg": r["ticker"], "name": names.get(r["ticker"]),
                     "sector": r["sector"] if isinstance(r["sector"], str) else None,
                     "rank": int(r["rank"]) if pd.notna(r["rank"]) else None,
                     "score": _r(r["score"], 4), "score_raw": _r(r["score_raw"], 4),
                     "F": _r(r["F"], 4), "S": _r(r["S"], 4),
                     "F_pct": _r(r["F_pct"], 1), "S_pct": _r(r["S_pct"], 1),
                     **{f: _r(r[f], 4) for f in v2.FACTORS},
                     "tech": None, "investable": bool(r["investable"]),
                     "cost_side": _r(rt / 2 + slip + imp, 5)})
    rows.sort(key=lambda x: (x["rank"] is None, x["rank"] or 0))
    m_src = pd.Timestamp(g["src"].iloc[0])
    reg = R.loc[m_src] if m_src in R.index else None
    month = {"date": asof, "checklist": rows, "held_before": [], "tech_asof": None,
             "panel_asof": str(m_src.date()), "prices_asof": str(C.dropna(how="all").index.max().date()),
             "regime": None if reg is None else {
                 "pmi": reg["pmi"], "rate": reg["rate"], "pmi_raw": reg["pmi_raw"], "rate_raw": reg["rate_raw"],
                 "weights": {f: _r(reg[f"w_{f}"], 3) for f in v2.STYLES}},
             "note": (f"{cadence} decision; Bloomberg metrics as of {m_src.date()} (monthly panel), "
                      f"momentum/low-vol from daily closes; rank = average of last {K[cadence]} scores")}
    return {"market": mkt, "variant": "regime", "cadence": cadence, "rule_version": "cmp-v2.1",
            "below_bar": cadence == "weekly", "prereg": "research/results/cmp_weekly_prereg.md",
            "months": [month]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--asof", required=True, help="decision date = last session of the week (or month)")
    ap.add_argument("--cadence", default="weekly", choices=list(K))
    ap.add_argument("--px-dir")
    ap.add_argument("--tri-csv")
    ap.add_argument("--markets", default="US,KR,TW")
    a = ap.parse_args()
    if not (a.px_dir or a.tri_csv):
        raise SystemExit("give --px-dir or --tri-csv")
    st = pd.read_csv(os.path.join(fs_panel.DATA, "static.csv"))
    names = dict(zip(st["ticker"], st["NAME"]))
    os.makedirs(a.outdir, exist_ok=True)
    for m in a.markets.split(","):
        if a.tri_csv:
            C, ymap = load_tri(a.tri_csv, m, load_panel(m)["ticker"].unique())
        else:
            # live: every panel name with a Yahoo series (the backtest kept only names whose
            # series was validated over its full history; new listings such as SNDK lack that)
            C, ymap = W.load_px(a.px_dir, m)
            ymap = {t: yahoo(t, m) for t in load_panel(m)["ticker"].unique() if yahoo(t, m) in C.columns} | ymap
        out = checklist(m, a.asof, a.cadence, C, ymap, names)
        p = os.path.join(a.outdir, f"backfill_regime_{m}.json")
        json.dump(clean(out), open(p, "w"), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        top = [r["bbg"] for r in out["months"][0]["checklist"][:5]]
        print(m, a.cadence, a.asof, "ranked", sum(r["rank"] is not None for r in out["months"][0]["checklist"]),
              "top5", top, "->", p)


if __name__ == "__main__":
    main()

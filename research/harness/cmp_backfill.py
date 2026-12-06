"""Five-year backfill of the checklist model portfolio under cmp-v2 (fs_v2.py).

    FS_DATA=/path/to/panel [FS_CACHE=/path/to/cache] \
      python research/harness/cmp_backfill.py OUTDIR [--start 2021-11-30] [--variant regime|static] \
      [--tech tech.json]

For each market, month by month from --start through the last panel month-end:
score the universe (fs_v2, 3-month average composite), apply the CMP rule (lib/cmp_book.select: hold while
rank <= 30, fill to 20 from the top 30), hold equal weight for the next month.

Hypothetical, built after the fact, on data already used in the research (no
out-of-sample claim). Simplifications vs the live book, stated in the output:
  * fills at the month-end close (the live book fills at the next open);
  * no technical-state priority before the last decision (no point-in-time flip
    history for 2021-2026); the last decision uses --tech when given;
  * returns are Bloomberg total returns in local currency (delisted names included);
  * costs = round trip / 2 + slippage + square-root impact, as in fs_screen.run_book.

Writes OUTDIR/backfill_{variant}_{M}.json (with the last month's full checklist,
input to scripts/cmp_decide.py) and, with --static-dir, a slim copy for the
/portfolio page (static/cmp/). Bloomberg-derived; the page is private by TY's
decision of 2026-12-06.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(__file__)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import fs_panel  # noqa: E402
import fs_screen as fs  # noqa: E402
import fs_v2 as v2  # noqa: E402
from fs_live import yahoo  # noqa: E402
from lib import cmp_book as B  # noqa: E402

INDEX = {"US": "SPX Index", "KR": "KOSPI2 Index", "TW": "TWSE Index"}
N, BUF = 20, 30


def _r(x, k=4):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), k)


def clean(o):
    """NaN/inf -> None, recursively, so the files are strict JSON."""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, float) and not math.isfinite(o):
        return None
    return o


def load(mkt: str):
    cache = os.environ.get("FS_CACHE")
    if cache and os.path.exists(os.path.join(cache, f"{mkt}.pkl")):
        P = pd.read_pickle(os.path.join(cache, f"{mkt}.pkl"))
        zf = os.path.join(cache, f"{mkt}_z_{v2.PARAMS['winsor']}_{v2.PARAMS['scoring']}_{v2.PARAMS['min_sector']}.pkl")
        Z = pd.read_pickle(zf) if os.path.exists(zf) else None
    else:
        P, Z = fs_panel.build(mkt), None
    return P.reset_index(drop=True) if Z is None else P, Z


def index_returns(mkt: str) -> pd.Series:
    t = pd.read_csv(os.path.join(fs_panel.DATA, "index_tri.csv"), parse_dates=["date"])
    t = t[t["index"] == INDEX[mkt]].assign(date=lambda x: x.date + pd.offsets.MonthEnd(0))
    s = t.set_index("date")["tri"].sort_index()
    return s.shift(-1) / s - 1                      # return over the month after each month-end


def run(mkt: str, start: str, variant: str, tech: dict | None, names: dict) -> dict:
    P, Z = load(mkt)
    F = v2.factors(P, Z)
    R = v2.regimes()
    S = v2.scores(P, F, R if variant == "regime" else None, "sum")
    S["score_raw"] = S["score"]
    S["score"] = v2.smooth(P, S["score_raw"])           # ranking score (3-month average)
    D = pd.concat([P[["date", "ticker", "sector", "fwd_ret", "fwd_missing", "adv", "vol_m"]], F, S], axis=1)
    D["investable"] = fs.investable(P, N, mkt).values
    D = D[D["date"] >= start]
    idx = index_returns(mkt)
    rt, slip = fs.ROUND_TRIP_COST[mkt], fs.SLIP[mkt]
    pos_local = fs.AUM_USD * fs.FX[mkt] / N
    dates = sorted(D["date"].unique())
    held: list[str] = []
    months, nav, bench, ew_nav = [], 1.0, 1.0, 1.0
    series = []
    for i, dt in enumerate(dates):
        g = D[D["date"] == dt].copy()
        ok = g["investable"] & g["score"].notna()
        g.loc[ok, "rank"] = g.loc[ok, "score"].rank(ascending=False, method="first")
        g["yt"] = g["ticker"].map(lambda t: yahoo(t, mkt))
        last = i == len(dates) - 1
        tstates = (tech or {}).get("states", {}) if last else {}
        cl = [{"ticker": r.ticker, "rank": (int(r["rank"]) if pd.notna(r["rank"]) else None),
               "tech": tstates.get(r.yt)} for _, r in g.iterrows()]
        targets, trades = B.select(cl, held, N, BUF)
        gi = g.set_index("ticker")
        book = [x["ticker"] for x in targets]
        cost = 0.0
        for tr in trades:
            t = tr["ticker"]
            adv = gi["adv"].get(t, np.nan) if t in gi.index else np.nan
            volm = gi["vol_m"].get(t, np.nan) if t in gi.index else np.nan
            sig_d = (volm / math.sqrt(21)) if pd.notna(volm) else 0.02
            imp = fs.IMPACT_K * sig_d * math.sqrt(pos_local / adv) if pd.notna(adv) and adv > 0 else 0.0
            cost += (rt / 2 + slip + imp) / N
        reg = R.loc[pd.Timestamp(dt)] if pd.Timestamp(dt) in R.index else None

        def row(t, extra=None):
            r = gi.loc[t] if t in gi.index else None
            o = {"ticker": t, "yticker": yahoo(t, mkt), "name": names.get(t)}
            if r is not None:
                o.update({"sector": r["sector"], "rank": _r(r["rank"], 0), "score": _r(r["score"], 3), "score_raw": _r(r["score_raw"], 3),
                          "F": _r(r["F"], 3), "S": _r(r["S"], 3),
                          **{f: _r(r[f], 3) for f in v2.FACTORS}})
            if extra:
                o.update(extra)
            return o

        hold_rows = [row(x["ticker"], {"reason": x["reason"]}) for x in targets]
        trade_rows = [row(t["ticker"], {"side": t["side"], "reason": t["reason"]}) for t in trades]
        m = {"date": str(pd.Timestamp(dt).date()),
             "regime": None if reg is None else {"pmi": reg["pmi"], "rate": reg["rate"],
                                                 "pmi_raw": reg["pmi_raw"], "rate_raw": reg["rate_raw"],
                                                 "weights": {f: _r(reg[f"w_{f}"], 3) for f in v2.STYLES}}
             if variant == "regime" else None,
             "holdings": hold_rows, "trades": trade_rows, "cost": _r(cost, 5),
             "universe": int(ok.sum())}
        if not last:
            fr = gi.loc[book, "fwd_ret"].astype(float)
            missing = [t for t in book if bool(gi.loc[t, "fwd_missing"])]
            gross = float(fr.mean())
            ew = float(g.loc[g["investable"] & ~g["fwd_missing"], "fwd_ret"].mean())
            ir = float(idx.get(pd.Timestamp(dt), np.nan))
            net = gross - cost
            nav *= 1 + net
            bench *= 1 + (ir if math.isfinite(ir) else 0.0)
            ew_nav *= 1 + ew
            end = (pd.Timestamp(dt) + pd.offsets.MonthEnd(1)).date()
            m.update({"ret_gross": _r(gross, 5), "ret_net": _r(net, 5), "index_ret": _r(ir, 5),
                      "ew_ret": _r(ew, 5), "missing_return": missing,
                      "contrib": {t: _r(float(gi.loc[t, "fwd_ret"]) / N, 5) for t in book}})
            series.append({"date": str(end), "nav": _r(nav, 5), "index": _r(bench, 5), "ew": _r(ew_nav, 5)})
        else:
            # full checklist of the live decision (every universe name), with each name's
            # one-way cost estimate so the live book charges the same cost model
            g["F_pct"] = g.groupby("sector")["F"].rank(pct=True) * 100
            g["S_pct"] = g.groupby("sector")["S"].rank(pct=True) * 100
            cl_rows = []
            for _, r in g.iterrows():
                volm, adv = r["vol_m"], r["adv"]
                sig_d = (volm / math.sqrt(21)) if pd.notna(volm) else 0.02
                imp = fs.IMPACT_K * sig_d * math.sqrt(pos_local / adv) if pd.notna(adv) and adv > 0 else 0.0
                cl_rows.append({"ticker": r["yt"], "bbg": r["ticker"], "name": names.get(r["ticker"]),
                                "sector": r["sector"] if isinstance(r["sector"], str) else None,
                                "rank": int(r["rank"]) if pd.notna(r["rank"]) else None,
                                "score": _r(r["score"], 4), "score_raw": _r(r["score_raw"], 4),
                                "F": _r(r["F"], 4), "S": _r(r["S"], 4),
                                "F_pct": _r(r["F_pct"], 1), "S_pct": _r(r["S_pct"], 1),
                                **{f: _r(r[f], 4) for f in v2.FACTORS},
                                "tech": tstates.get(r["yt"]), "investable": bool(r["investable"]),
                                "cost_side": _r(rt / 2 + slip + imp, 5)})
            m["checklist"] = sorted(cl_rows, key=lambda x: (x["rank"] is None, x["rank"] or 0))
            m["held_before"] = held
            m["tech_asof"] = (tech or {}).get("asof")
            m["note"] = ("last decision: fills at the next live session; tech priority applied "
                         f"(tech as of {tech.get('asof')})" if tech else "last decision: no tech states given")
        months.append(m)
        held = book
    start_pt = {"date": str(pd.Timestamp(dates[0]).date()), "nav": 1.0, "index": 1.0, "ew": 1.0}
    return {"market": mkt, "variant": variant, "rule_version": "cmp-v2", "hypothetical": True,
            "benchmark": INDEX[mkt] + " (total return)",
            "simplifications": ["fills at month-end close", "no tech-state priority before the last decision",
                                "Bloomberg local-currency total returns", "costs: RT/2 + slippage + sqrt impact"],
            "series": [start_pt] + series, "months": months}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--start", default="2021-11-30")
    ap.add_argument("--variant", default="regime", choices=["regime", "static"])
    ap.add_argument("--tech")
    ap.add_argument("--markets", default="US,KR,TW")
    ap.add_argument("--static-dir", help="also write a slim copy (no full checklist) for the page, "
                                         "e.g. static/cmp of the repo")
    a = ap.parse_args()
    st = pd.read_csv(os.path.join(fs_panel.DATA, "static.csv"))
    names = dict(zip(st["ticker"], st["NAME"]))
    tech = json.load(open(a.tech)) if a.tech else {}
    os.makedirs(a.outdir, exist_ok=True)
    for m in a.markets.split(","):
        out = run(m, a.start, a.variant, tech.get(m), names)
        p = os.path.join(a.outdir, f"backfill_{a.variant}_{m}.json")
        json.dump(clean(out), open(p, "w"), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        if a.static_dir:
            slim = {**out, "months": [{k: v for k, v in mo.items() if k != "checklist"} for mo in out["months"]]}
            json.dump(clean(slim), open(os.path.join(a.static_dir, f"backfill_{a.variant}_{m}.json"), "w"),
                      ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        s = out["series"][-1]
        print(m, a.variant, "months", len(out["months"]), "nav", s["nav"], "index", s["index"], "ew", s["ew"], "->", p)


if __name__ == "__main__":
    main()

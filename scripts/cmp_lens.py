#!/usr/bin/env python3
"""cmp_lens.py: the owner's investment-philosophy checks on the model portfolio (display only).

Writes cmp_data/lens.json, read by /api/portfolio/lens and shown on /portfolio. Nothing here
feeds a rank, weight, warning or trade: the matching book failed its pre-registered paper-track
bar (research/results/quality_core_result.md).

Per market, for the latest decision in portfolio/decisions/:
  names      ticker -> {grp, share}: how often trailing-12-month ROE beat the hurdle (US 10Y + 5%p)
             over the last 20 known quarters. C = lasting, W = cyclical, R = short of it, null = too
             little history. Rules: research/harness/quality_core.py classify().
  universe   share of C / W / R among checklist names with enough history
  risk       36-month beta, volatility and average pair correlation of today's targets, plus what
             the same names did in past stress windows. Today's names were picked partly on past
             returns, so recent windows flatter them.
cycles       macro series with their percentile since 2009-12 and the change over six months.

Run monthly, after the Bloomberg panel refresh:
    FS_DATA=/path/to/panel python scripts/cmp_lens.py
"""
from __future__ import annotations

import glob
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "research", "harness"))
import fs_panel  # noqa: E402
import quality_core as qc  # noqa: E402

OUT = os.path.join(ROOT, "cmp_data", "lens.json")
WINDOWS = [("2018년 4분기", "2018-10", "2018-12"), ("2020년 2~3월", "2020-02", "2020-03"),
           ("2022년 1~9월", "2022-01", "2022-09")]
# id, series, cycle, label, unit
SERIES = [("NAPMPMI Index", "경기", "ISM 제조업 PMI", ""), ("LF98OAS Index", "신용", "미국 하이일드 스프레드", "%"),
          ("USYC2Y10 Index", "신용", "미국 2년-10년 금리차", "bp"), ("USGG10YR Index", "신용", "미국 10년물 금리", "%"),
          ("USGGT10Y Index", "신용", "미국 10년물 실질금리", "%"), ("DXY Curncy", "신용", "달러지수", "")]
MISSING = [{"cycle": "기술", "why": "측정 지표를 아직 정하지 않았습니다"},
           {"cycle": "심리", "why": "측정 지표를 아직 정하지 않았습니다"}]
WINDOW_M, MIN_M = 36, 24


def latest_decision() -> dict:
    return json.load(open(sorted(glob.glob(os.path.join(ROOT, "portfolio", "decisions", "*.json")))[-1]))


def quality(tickers: dict[str, str], roe: pd.DataFrame, asof: pd.Timestamp, hurdle: float) -> dict:
    """tickers: yahoo -> Bloomberg. roe: long ticker/date/value, one row per fiscal quarter."""
    q = roe.copy()
    q["avail"] = q["date"] + pd.to_timedelta(np.where(q["date"].dt.month == 12, 90, 60), unit="D")
    q = q[q["avail"] <= asof].sort_values("date")
    by = {t: g["value"].values for t, g in q.groupby("ticker")}
    out = {}
    for y, b in tickers.items():
        c = qc.classify(by.get(b, []), hurdle)
        out[y] = {"grp": c["grp"], "share": None if c["grp"] is None else round(c["share"], 2)}
    return out


def risk(tri: pd.DataFrame, index: pd.Series, held: list[str]) -> dict:
    """tri: month-end total-return index, wide. index: same dates. held: Bloomberg tickers."""
    r = tri.pct_change(fill_method=None).reindex(columns=held)
    ix = index.pct_change(fill_method=None)
    a = r.iloc[-WINDOW_M:]
    ok = [t for t in held if a[t].notna().sum() >= MIN_M]
    p, b = a[ok].mean(axis=1), ix.reindex(a.index)
    c = a[ok].corr(min_periods=MIN_M).values
    stress = []
    for name, s, e in WINDOWS:
        w = r.loc[s:e]
        full = [t for t in held if len(w) and w[t].notna().all()]
        stress.append({"name": name, "n": len(full),
                       "book": round(float(((1 + w[full]).prod() - 1).mean()), 4) if full else None,
                       "index": round(float((1 + ix.loc[s:e]).prod() - 1), 4)})
    return {"months": len(a), "n": len(ok), "beta": round(float(p.cov(b) / b.var()), 2),
            "vol": round(float(p.std() * 12 ** 0.5), 3), "index_vol": round(float(b.std() * 12 ** 0.5), 3),
            "avg_corr": round(float(np.nanmean(c[np.triu_indices(len(ok), 1)])), 2), "stress": stress}


def cycles(macro: pd.DataFrame) -> list[dict]:
    m = macro.sort_index().ffill()
    out = []
    for sid, cyc, label, unit in SERIES:
        s = m[sid].dropna()
        out.append({"cycle": cyc, "label": label, "unit": unit, "value": round(float(s.iloc[-1]), 2),
                    "chg6m": round(float(s.iloc[-1] - s.iloc[-7]), 2),
                    "pctile": round(float((s <= s.iloc[-1]).mean()), 2)})
    return out


def main() -> None:
    dec, macro = latest_decision(), fs_panel.macro().sort_index()
    asof = macro.index[-1]
    hurdle = float(macro["USGG10YR Index"].ffill().iloc[-1]) + qc.ERP
    ix = pd.read_csv(os.path.join(fs_panel.DATA, "index_tri.csv"), parse_dates=["date"])
    out = {"asof": str(asof.date()), "decision_id": dec["id"], "hurdle": round(hurdle, 2),
           "cycles": cycles(macro), "cycles_missing": MISSING, "markets": {}}
    for mkt, d in dec["markets"].items():
        bbg = {r["ticker"]: r["bbg"] for r in d["checklist"]}
        roe = fs_panel._read_long(os.path.join(fs_panel.DATA, f"{mkt}_Q.csv"))
        names = quality(bbg, roe[roe["field"] == "RETURN_COM_EQY"], asof, hurdle)
        g = pd.Series([v["grp"] for v in names.values()]).dropna()
        tri = fs_panel.monthly_wide(mkt)["TOT_RETURN_INDEX_GROSS_DVDS"].sort_index()
        i = ix[ix["index"] == qc.IDX[mkt]].set_index("date")["tri"]
        i.index = i.index.to_period("M").to_timestamp("M")
        out["markets"][mkt] = {"names": names, "universe": {k: round(float((g == k).mean()), 3) for k in "CWR"},
                               "risk": risk(tri, i.reindex(tri.index), [bbg[t] for t in d["targets"]])}
    json.dump(out, open(OUT, "w"), ensure_ascii=False, indent=1)
    print(out["asof"], out["decision_id"], {m: v["risk"]["beta"] for m, v in out["markets"].items()})


if __name__ == "__main__":
    main()

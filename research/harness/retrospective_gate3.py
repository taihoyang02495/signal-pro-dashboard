"""
Retrospective Gate-3 — "what would the 6-week shadow have shown, run over the
past 5 months instead of the next 6 weeks?"

This is NOT the live shadow. It applies the v2 emission logic (lib.selection)
to the REAL historical inflection_events — the artifact-free production engine
output (US/KR local SQLite Jan 12–Jun 11; TW from the cloud dump) — and
computes the exact Gate-3 metrics v2-vs-v1 per market.

Honesty rails baked in:
  - Source is real emitted flips, NOT the daily replay (whose window-boundary
    blips inflate whipsaw ~9x; see specs 04). So the v1 baseline here equals
    the live A1 baseline.
  - v2 forward returns are measured from the EMISSION date (flip_date + N
    confirmed closes for KR), not the flip date — the 2-day persistence delay
    means a different entry price, and ignoring it would flatter v2.
  - Whipsaw / hit definitions mirror scripts/weekly_audit.py exactly so the
    numbers are comparable to the live Gate-3 targets.

What it canNOT do (the caveats the answer must state):
  - It is IN-SAMPLE on the v2 parameters (N=2 was informed by this period).
  - It does not test operational integrity (daily CI runs, table growth).
  - It is the SAME regime as the design data.

Usage:
  research/data/venv/bin/python research/harness/retrospective_gate3.py
"""

from __future__ import annotations

import os
import sqlite3
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)

from lib.selection import N_CONFIRM, binary_state, classify_flip  # noqa: E402
from costs import INDEX_PROXY  # noqa: E402
from evaluator import closes, fwd_ret  # noqa: E402

LOCAL_DB = "/Users/taehoyang/ClaudeTY/Signal Pro Batch/data/signals.db"
TURSO_DIR = os.path.join(REPO, "research", "data", "turso")
RESULTS = os.path.join(REPO, "research", "results")

# Gate-3 targets (decision doc §4)
WHIPSAW_TARGET = {"KR": 0.13, "TW": 0.08, "US": 0.04}
RELHIT_BASELINE = {"US": 0.591, "KR": 0.401, "TW": 0.596}


def load_local(market: str):
    con = sqlite3.connect(LOCAL_DB)
    fl = pd.read_sql_query(
        "SELECT date, ticker, from_signal, to_signal FROM inflection_events "
        "WHERE market=? ORDER BY ticker, date", con, params=[market])
    sn = pd.read_sql_query(
        "SELECT date, ticker, signal, current_signal_type FROM daily_snapshots "
        "WHERE market=? ORDER BY ticker, date", con, params=[market])
    con.close()
    return fl, sn


def load_tw():
    fl = pd.read_csv(os.path.join(TURSO_DIR, "inflections_tw.csv"))
    sn = pd.read_csv(os.path.join(TURSO_DIR, "snapshots_tw.csv"))
    sn["signal"], sn["current_signal_type"] = None, None  # tw snapshot dump
    return fl[["date", "ticker", "from_signal", "to_signal"]], sn


def states_after(sn_t: pd.DataFrame, flip_date: str):
    g = sn_t[sn_t["date"] > flip_date].sort_values("date")
    return [binary_state(r["signal"], r["current_signal_type"])
            for _, r in g.iterrows()], list(g["date"])


def trading_gap(ticker: str, d0: str, d1: str) -> int | None:
    """Trading-day distance using the ticker's own price index."""
    s = closes(ticker)
    if s is None:
        return None
    idx = s.index.normalize()
    p0 = idx.searchsorted(pd.Timestamp(d0))
    p1 = idx.searchsorted(pd.Timestamp(d1))
    return int(p1 - p0)


def evaluate_market(market: str, fl: pd.DataFrame, sn: pd.DataFrame) -> dict:
    sn_by = {t: g for t, g in sn.groupby("ticker")}
    fl = fl.sort_values(["ticker", "date"]).reset_index(drop=True)

    # classify each flip with the real v2 logic
    recs = []
    for t, g in fl.groupby("ticker"):
        g = g.sort_values("date").reset_index(drop=True)
        sn_t = sn_by.get(t, pd.DataFrame(columns=sn.columns))
        for i, r in g.iterrows():
            # passthrough markets (no persistence rule) never inspect the
            # post-flip state sequence — skip the lookup (also sidesteps the
            # TW cloud snapshot dump lacking the signal column).
            if market in N_CONFIRM:
                after, after_dates = states_after(sn_t, r["date"])
            else:
                after, after_dates = [], []
            status, offset = classify_flip(r["to_signal"], market, after)
            emission_date = r["date"]
            if status == "confirmed" and len(after_dates) >= offset:
                emission_date = after_dates[offset - 1]
            # next opposite flip on same ticker (whipsaw measure)
            later = g[(g["date"] > r["date"]) & (g["to_signal"] == r["from_signal"])]
            rev_gap = None
            if len(later):
                rev_gap = trading_gap(t, r["date"], later.iloc[0]["date"])
            recs.append(dict(
                ticker=t, flip_date=r["date"], to_signal=r["to_signal"],
                status=status, emission_date=emission_date, rev_gap=rev_gap))
    d = pd.DataFrame(recs)

    v2 = d[d["status"].isin(["passthrough", "confirmed"])]
    suppressed = d[d["status"] == "suppressed"]

    def whipsaw3(df):
        rev = df["rev_gap"].dropna()
        return float((rev <= 3).mean()) if len(rev) else np.nan

    def relhit(df, date_col):
        # v1 acts at flip_date (it has no delay); v2 acts at emission_date
        # (flip+2 for confirmed KR). Verified-bugfix 2026-06-13: the v1
        # baseline must use flip_date for ALL flips — measuring v1's
        # confirmed-KR subset at emission_date contaminated the control and
        # understated the true regression (40.1% not 38.7%).
        b = df[df["to_signal"] == "BUY"]
        vals = []
        for _, r in b.iterrows():
            x = fwd_ret(r["ticker"], r[date_col], 10)
            ix = fwd_ret(INDEX_PROXY[market], r[date_col], 10)
            if not (np.isnan(x) or np.isnan(ix)):
                vals.append(x - ix)
        return (float((np.array(vals) > 0).mean()) if vals else np.nan), len(vals)

    v1_hit, v1_n = relhit(d, "flip_date")      # control: no delay
    v2_hit, v2_n = relhit(v2, "emission_date")  # treatment: as actually emitted
    return dict(
        market=market,
        v1_flips=len(d), v2_flips=len(v2), suppressed=len(suppressed),
        volume_retained=len(v2) / len(d) if len(d) else np.nan,
        v1_whipsaw3=whipsaw3(d), v2_whipsaw3=whipsaw3(v2),
        v1_relhit10=v1_hit, v1_relhit_n=v1_n,
        v2_relhit10=v2_hit, v2_relhit_n=v2_n,
        whipsaw_target=WHIPSAW_TARGET[market],
    )


def main() -> int:
    rows = []
    for m in ("US", "KR"):
        fl, sn = load_local(m)
        rows.append(evaluate_market(m, fl, sn))
    fl, sn = load_tw()
    rows.append(evaluate_market("TW", fl, sn))

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(RESULTS, "retrospective_gate3.csv"), index=False)

    L = ["# Retrospective Gate-3 — v2 vs v1 on historical flips (NOT the live shadow)", "",
         "Source: real inflection_events (US/KR local Jan-Jun, TW cloud). v2 forward",
         "returns measured from EMISSION date (KR +2 trading-day persistence delay).",
         "IN-SAMPLE on v2 params; same regime as design data. See caveats in answer.", "",
         "| Market | v1 flips | v2 flips | volume kept | v1 whipsaw≤3d | v2 whipsaw≤3d | target | v1 BUY rel-hit | v2 BUY rel-hit |",
         "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(
            f"| {r['market']} | {r['v1_flips']} | {r['v2_flips']} | "
            f"{r['volume_retained']:.0%} | {r['v1_whipsaw3']:.1%} | "
            f"{r['v2_whipsaw3']:.1%} | ≤{r['whipsaw_target']:.0%} | "
            f"{r['v1_relhit10']:.1%} (n={r['v1_relhit_n']}) | "
            f"{r['v2_relhit10']:.1%} (n={r['v2_relhit_n']}) |")
    L.append("")
    # verdict per Gate-3 logic
    L.append("## Retrospective verdict (per §4 targets)")
    for r in rows:
        if r["market"] == "KR":
            ws_ok = r["v2_whipsaw3"] <= r["whipsaw_target"]
            vol_ok = r["volume_retained"] >= 0.40
            prec_ok = (r["v2_relhit10"] >= r["v1_relhit10"] - 0.03
                       if not np.isnan(r["v2_relhit10"]) else False)
            L.append(f"- **KR**: whipsaw {r['v1_whipsaw3']:.0%}→{r['v2_whipsaw3']:.0%} "
                     f"(target ≤{r['whipsaw_target']:.0%}: {'PASS' if ws_ok else 'FAIL'}) · "
                     f"volume {r['volume_retained']:.0%} ({'PASS' if vol_ok else 'FAIL'}) · "
                     f"precision {r['v1_relhit10']:.0%}→{r['v2_relhit10']:.0%} "
                     f"({'OK' if prec_ok else 'REGRESSED'})")
        else:
            L.append(f"- **{r['market']}** (passthrough): v2≡v1 by construction "
                     f"(volume {r['volume_retained']:.0%}, whipsaw {r['v2_whipsaw3']:.1%}) "
                     f"— confirms the no-regression guarantee holds.")
    report = "\n".join(L)
    with open(os.path.join(RESULTS, "retrospective_gate3.md"), "w") as fh:
        fh.write(report + "\n")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

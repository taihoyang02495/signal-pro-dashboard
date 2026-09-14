#!/usr/bin/env python3
"""
xsection_score.py — compute the Stage 1 cross-sectional panel and store it.

Runs AFTER collection in each collect-*.yml, with `continue-on-error: true`,
exactly like scripts/shadow_emit.py. It must never be able to break collection
or alter the existing digest: everything it writes goes to its own table
(`xsection_scores`) and it exits 0 on any internal failure.

What it computes, per (date, market) cross-section:
    f1  residual momentum        (Blitz — the anchor)
    f2  -idiosyncratic vol       (the defensive/bear leg)
    f3  residual consistency     (path quality)
    xs_score / xs_pct / xs_decile   equal-weight composite of the legs'
                                    percentile ranks, re-ranked

Status: SHADOW ONLY. Nothing reads this table for a trading decision until
research/harness/panel_bakeoff.py clears its pre-registered gate and >= 6 weeks
of shadow history exist. Even then the wiring is an overlay — a separate
"Cross-sectional leaders" digest section and a displayed column — never a gate,
because RS-as-a-gate already failed OOS (lib/selection.py).

Usage:
    python3 scripts/xsection_score.py --market US
    python3 scripts/xsection_score.py --market US --ref-date 2026-09-09 --dry-run
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

LOOKBACK_BARS = 1100      # >= BETA_WINDOW(756) + FORM(252) + slack
MIN_NAMES = 30            # data-sufficiency rail, matches panel.MIN_NAMES
INDEX_PROXY = {"US": "^GSPC", "KR": "^KS11", "TW": "^TWII"}


def _universe(market: str) -> list[str]:
    from lib.turso_db import execute, _rows_to_dicts
    rows = _rows_to_dicts(execute(
        "SELECT DISTINCT ticker FROM daily_snapshots WHERE market = ?", [market]))
    return sorted(r["ticker"] for r in rows if r.get("ticker"))


def _fetch(tickers: list[str], index_sym: str):
    """Bulk-download closes+volumes. One call, not N."""
    import yfinance as yf

    data = yf.download(tickers + [index_sym], period="6y", interval="1d",
                       auto_adjust=True, progress=False, group_by="ticker",
                       threads=True)
    return data


def build_rows(market: str, ref_date: str | None = None) -> list[dict]:
    import numpy as np
    import pandas as pd

    from lib.xfactor import compute_all, pct_rank, zscore

    tickers = _universe(market)
    if len(tickers) < MIN_NAMES:
        print(f"[xsection] {market}: only {len(tickers)} tickers, need "
              f"{MIN_NAMES} — skipping")
        return []

    ix_sym = INDEX_PROXY[market]
    raw = _fetch(tickers, ix_sym)

    def _col(t, field):
        try:
            s = raw[t][field]
        except Exception:
            return None
        return s.dropna() if s is not None and len(s.dropna()) else None

    ix = _col(ix_sym, "Close")
    if ix is None:
        print(f"[xsection] {market}: no index data for {ix_sym} — skipping")
        return []

    recs = []
    for t in tickers:
        close, vol = _col(t, "Close"), _col(t, "Volume")
        if close is None or vol is None or len(close) < LOOKBACK_BARS * 0.6:
            continue
        f = compute_all(close, vol.reindex(close.index).ffill(),
                        ix.reindex(close.index).ffill())
        last = close.index[-1]
        if ref_date and str(last.date()) != ref_date:
            # Panel must be a single as-of cross-section; a stale tail would
            # silently mix dates across names.
            if str(last.date()) < ref_date:
                continue
        recs.append({
            "date": str(last.date()), "ticker": t, "market": market,
            "f1": f["f1"].iloc[-1], "f2": -f["f2_raw"].iloc[-1],
            "f3": f["f3"].iloc[-1], "beta": f["beta"].iloc[-1],
            "dv60": f["dv60"].iloc[-1],
        })

    df = pd.DataFrame(recs).dropna(subset=["f1"])
    if len(df) < MIN_NAMES:
        print(f"[xsection] {market}: only {len(df)} scorable names — skipping")
        return []

    # Size-tercile neutralization, then the equal-weight composite.
    df["bucket"] = pd.qcut(df["dv60"].rank(method="first"), 3,
                           labels=False, duplicates="drop")
    for leg in ("f1", "f2", "f3"):
        z = zscore(df[leg])
        df[leg] = z - z.groupby(df["bucket"]).transform("mean")
    df["xs_score"] = pd.concat([pct_rank(df[c]) for c in ("f1", "f2", "f3")],
                               axis=1).mean(axis=1, skipna=True)
    df["xs_pct"] = pct_rank(df["xs_score"])
    df["xs_decile"] = (df["xs_pct"] * 10).clip(upper=9.999).astype(int) + 1
    df["n_panel"] = len(df)

    cols = ["date", "ticker", "market", "f1", "f2", "f3", "beta", "dv60",
            "xs_score", "xs_pct", "xs_decile", "n_panel"]
    return df[cols].replace({np.nan: None}).to_dict("records")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", required=True, choices=["US", "KR", "TW"])
    ap.add_argument("--ref-date", default=None)
    ap.add_argument("--dry-run", action="store_true",
                    help="compute and print, do not write to the DB")
    args = ap.parse_args()

    try:
        rows = build_rows(args.market, args.ref_date)
        if not rows:
            return 0
        top = sorted(rows, key=lambda r: r["xs_pct"] or 0, reverse=True)[:10]
        print(f"[xsection] {args.market} {rows[0]['date']}: {len(rows)} names")
        print("  top decile: " + ", ".join(
            f"{r['ticker']}({r['xs_decile']})" for r in top))
        if args.dry_run:
            print("[xsection] dry-run — nothing written")
            return 0
        from lib.turso_db import upsert_xsection_scores
        upsert_xsection_scores(rows)
        print(f"[xsection] wrote {len(rows)} rows")
        return 0
    except Exception:
        # Failure-isolated by design: this is a shadow feed appended to the
        # collection job, and it must never fail the job that produces the
        # actual signals.
        print("[xsection] FAILED (non-fatal):", file=sys.stderr)
        traceback.print_exc()
        return 0


if __name__ == "__main__":
    sys.exit(main())

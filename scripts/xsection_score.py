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


def cut_to(raw, ref_date: str):
    """Drop every bar after `ref_date`, so a run sees the market as of the session it
    is about. Without it a past --ref-date wrote nothing (bar_rows takes each name's
    last bar) and scored today's data under today's date — on 2026-10-15 a TW run for
    10-12 wrote 101 xsection_scores rows dated 10-15 from a session still trading.
    For the scheduled runs, which come after the close, it removes nothing."""
    import pandas as pd
    if raw is None or not len(raw):
        return raw
    idx = raw.index.tz_localize(None) if getattr(raw.index, "tz", None) is not None else raw.index
    return raw[idx.normalize() <= pd.Timestamp(ref_date)]


HEAL_SESSIONS = 3          # earlier sessions re-checked for missing bars on every run
THIN_FRACTION = 0.8        # a session with fewer bars than this share of the universe is healed


def _bar_counts(market: str, sessions: list[str]) -> dict:
    from lib.turso_db import execute
    if not sessions:
        return {}
    q = ",".join("?" * len(sessions))
    r = execute(f"SELECT date, COUNT(*) FROM daily_bars WHERE market=? AND date IN ({q}) GROUP BY date",
                [market] + list(sessions))
    return {d: int(n) for d, n in r.rows}


def heal_bars(raw, tickers: list[str], market: str, sessions: list[str], dry: bool) -> dict:
    """Write the bars of earlier sessions that daily_bars lacks, from the same download cut
    at each session. A session is written only once Yahoo has published it, so a day that
    was late at its own run (KR/TW 2026-11-02, US 10-21 ...) is filled by a later one
    instead of staying empty — and the step stops reporting itself SILENT for it.
    INSERT OR IGNORE: an existing row is never changed. Returns {session: rows written}."""
    if raw is None or not sessions:
        return {}
    have = _bar_counts(market, sessions)
    need = int(THIN_FRACTION * (len(tickers) + 1))
    out = {}
    for s in sessions:
        if have.get(s, 0) >= need:
            continue
        rows = bar_rows(cut_to(raw, s), tickers, INDEX_PROXY[market], market, s)
        if len(rows) < need:
            print(f"[bars] {market} {s}: still only {len(rows)} bars published — left for a later run")
            continue
        if not dry:
            from lib.turso_db import upsert_daily_bars
            upsert_daily_bars(rows)
        out[s] = len(rows)
        print(f"[bars] {market} {s}: healed {len(rows)} bars (had {have.get(s, 0)})")
    return out


def bar_rows(raw, tickers: list[str], index_sym: str, market: str,
             ref_date: str) -> list[dict]:
    """Last OHLCV bar per symbol, ONLY where that bar is dated exactly ref_date.

    Strict equality on purpose. A name whose last bar is older than ref_date
    was not traded / not updated today; a name whose last bar is NEWER means
    this run fired mid-session and the "close" is a partial print. Either way
    the bar is not the session's bar and must not enter a point-in-time table.
    The index proxy is written under its IDX_ spelling so it matches the
    research price cache.
    """
    out = []
    for t in list(tickers) + [index_sym]:
        try:
            df = raw[t]
        except Exception:
            continue
        if df is None or not len(df):
            continue
        df = df.dropna(subset=[c for c in ("Open", "Close") if c in df.columns])
        if not len(df):
            continue
        last = df.index[-1]
        if str(last.date()) != ref_date:
            continue
        r = df.iloc[-1]
        name = t.replace("^", "IDX_") if t.startswith("^") else t
        out.append({
            "date": ref_date, "ticker": name, "market": market,
            "open": float(r["Open"]), "high": float(r.get("High", float("nan"))),
            "low": float(r.get("Low", float("nan"))), "close": float(r["Close"]),
            "volume": float(r.get("Volume", float("nan"))),
        })
    return out


def _resolve_ref_date(market: str, ref_date: str | None) -> str:
    """The session whose bars this run persists: the most recent session that has
    CLOSED, as the collector targets (lib/collect_session.closed_session).
    resolve_for_market() answers "today's trading day" in the exchange's own
    date, which before the open is a session with no bars yet: the 2026-10-12
    08:43 UTC US run asked for 10-12 and wrote "0 of 380" while 10-09 sat at 2
    rows, and the 05:23 UTC US fire (01:23 New York) would always have done so."""
    if ref_date:
        return ref_date
    from lib.collect_session import closed_session
    return closed_session(market)


def build_rows(market: str, ref_date: str | None = None, raw=None,
               tickers: list[str] | None = None) -> list[dict]:
    import numpy as np
    import pandas as pd

    from lib.xfactor import compute_all, pct_rank, zscore

    tickers = tickers if tickers is not None else _universe(market)
    if len(tickers) < MIN_NAMES:
        print(f"[xsection] {market}: only {len(tickers)} tickers, need "
              f"{MIN_NAMES} — skipping")
        return []

    ix_sym = INDEX_PROXY[market]
    if raw is None:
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
    ap.add_argument("--heal-bars-since", default=None, metavar="YYYY-MM-DD",
                    help="only fill missing daily_bars for every session from this date to the "
                         "last closed one, then exit (no scores, no heartbeat)")
    args = ap.parse_args()

    try:
        tickers = _universe(args.market)
        raw = _fetch(tickers, INDEX_PROXY[args.market]) if tickers else None
        ref = _resolve_ref_date(args.market, args.ref_date)
        raw = cut_to(raw, ref)        # nothing after the session this run is about
        from lib.collect_session import previous_sessions, sessions_between
        if args.heal_bars_since:
            done = heal_bars(raw, tickers, args.market,
                             [s for s in sessions_between(args.market, args.heal_bars_since, ref)],
                             args.dry_run)
            print(f"[bars] {args.market}: healed {len(done)} sessions since {args.heal_bars_since}")
            return 0

        # Step 9 of the weekly-screen plan: persist today's raw bars BEFORE
        # the panel rail can skip the run. This rides the same yfinance pull
        # (no fourth download per collect job) and writes only to daily_bars,
        # INSERT OR IGNORE, so it can never alter an existing row.
        if raw is not None:
            bars = bar_rows(raw, tickers, INDEX_PROXY[args.market],
                            args.market, ref)
            print(f"[bars] {args.market} {ref}: {len(bars)} of {len(tickers)} "
                  f"names have a bar dated {ref}")
            if bars and not args.dry_run:
                from lib.turso_db import upsert_daily_bars
                n = upsert_daily_bars(bars)
                print(f"[bars] wrote {n} statements (INSERT OR IGNORE)")
            try:   # a failed heal must never cost today's bars or scores
                healed = heal_bars(raw, tickers, args.market,
                                   previous_sessions(args.market, ref, HEAL_SESSIONS), args.dry_run)
            except Exception as _e:
                print(f"[bars] heal failed (non-fatal): {type(_e).__name__}: {_e}")
                healed = {}
            if (bars or healed) and not args.dry_run:
                # This step runs continue-on-error, so a failure here is
                # invisible in the workflow. daily_bars sat at zero rows from
                # the day it shipped for exactly that reason: say so out loud.
                try:
                    from lib.alerts import ensure_tables, heartbeat
                    ensure_tables()
                    note = f"daily_bars {ref}" + (f" ({len(bars)})" if not bars else "")
                    if healed:
                        note += "; healed " + ", ".join(f"{d} ({n})" for d, n in healed.items())
                    heartbeat("xsection", args.market, rows=len(bars) + sum(healed.values()),
                              note=note)
                except Exception as _e:
                    print(f"[bars] heartbeat failed: {_e}")

        rows = build_rows(args.market, args.ref_date, raw=raw, tickers=tickers)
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

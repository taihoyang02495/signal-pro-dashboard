#!/usr/bin/env python3
"""
trend_extra.py — v3 trend states for names outside the collector universe (display only).

scripts/collect_signals.py writes trend_states only for the tickers it collects (US ~248, KR 150,
TW 100). The checklist model portfolio and the Holdings page also show names outside that set:
on 2026-12-08, 26 of the 60 CMP targets had no trend row, so their review warnings could not fire.

This fills the gap for one market and one session:
  * the targets and checklist ranks <= --top of the latest portfolio/decisions/*.json, and
  * portfolio/trend_extra.json (names held in the real account that no collector covers, e.g. ETFs),
  * TY's watchlist on the Signals DB page (Turso table `watchlist`, lib/watchlist.py),
  minus the tickers that already have a trend_states row for that session.
Bars: Yahoo daily (auto_adjust), same lib/trend_state.trend_state as the collector. A row is written
only when the ticker's last bar is the target session (never a stale or partial bar).
The target session is the market's latest daily_snapshots date (the collector's calendar-checked
session) unless --date is given. Insert-or-replace on (date, ticker); never touches other tables.

    python scripts/trend_extra.py --market KR            # write
    python scripts/trend_extra.py --market KR --dry-run  # print, no writes
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

DEC_DIR = os.path.join(REPO, "portfolio", "decisions")
EXTRA_FILE = os.path.join(REPO, "portfolio", "trend_extra.json")


def latest_decision(dec_dir: str = DEC_DIR) -> dict | None:
    files = sorted(glob.glob(os.path.join(dec_dir, "*.json")))
    return json.load(open(files[-1])) if files else None


def wanted_tickers(market: str, decision: dict | None, extra: dict | None, top: int,
                   watch: list[str] | None = None) -> list[str]:
    """Targets + checklist ranks <= top of the decision, plus the market's extra list and watchlist;
    order kept, no duplicates."""
    out: list[str] = []
    m = ((decision or {}).get("markets") or {}).get(market) or {}
    out += list(m.get("targets") or [])
    for r in m.get("checklist") or []:
        if r.get("ticker") and r.get("rank") is not None and r["rank"] <= top:
            out.append(r["ticker"])
    out += list((extra or {}).get(market) or [])
    out += list(watch or [])
    seen, res = set(), []
    for t in out:
        if t and t not in seen:
            seen.add(t)
            res.append(t)
    return res


def compute(tickers: list[str], target_date: str, market: str) -> tuple[list[dict], dict]:
    """trend_state rows for tickers whose last Yahoo bar on/before target_date IS target_date."""
    import pandas as pd
    import yfinance as yf
    from lib.trend_state import trend_state

    rows, skipped = [], {}
    if not tickers:
        return rows, skipped
    end = (pd.Timestamp(target_date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    df = yf.download(tickers, period="2y", end=end, auto_adjust=True, progress=False,
                     group_by="column", threads=False)
    if df is None or df.empty:
        return rows, {t: "no data" for t in tickers}
    close = df["Close"] if isinstance(df.columns, pd.MultiIndex) else df[["Close"]].set_axis(tickers[:1], axis=1)
    close = close[close.index <= pd.Timestamp(target_date)]
    for t in tickers:
        if t not in close.columns:
            skipped[t] = "no data"
            continue
        tr = trend_state(close[t].dropna())
        if tr is None:
            skipped[t] = "< 120 sessions"
        elif tr["date"] != target_date:
            skipped[t] = f"last bar {tr['date']}"
        else:
            rows.append({**tr, "ticker": t, "market": market})
    return rows, skipped


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--market", required=True, choices=["US", "KR", "TW"])
    ap.add_argument("--date", help="session (YYYY-MM-DD); default = latest daily_snapshots date of the market")
    ap.add_argument("--top", type=int, default=40, help="checklist ranks to cover (default 40)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    from lib.turso_db import build_trend_multi, execute, execute_batch

    date = a.date or (execute("SELECT MAX(date) FROM daily_snapshots WHERE market = ?", [a.market]).rows[0][0])
    if not date:
        print(f"[{a.market}] no daily_snapshots session; nothing to do")
        return 0
    extra = json.load(open(EXTRA_FILE)) if os.path.exists(EXTRA_FILE) else {}
    from lib import watchlist

    def q(sql, args=None):
        r = execute(sql, args or [])
        return [dict(zip(r.columns, x)) for x in r.rows]
    watch = [w["ticker"] for w in watchlist.rows(q, a.market)]
    want = wanted_tickers(a.market, latest_decision(), extra, a.top, watch)
    if want:
        ph = ",".join("?" * len(want))
        have = {r[0] for r in execute(f"SELECT ticker FROM trend_states WHERE date = ? AND ticker IN ({ph})",
                                      [date] + want).rows}
    else:
        have = set()
    todo = [t for t in want if t not in have]
    print(f"[{a.market}] session {date}: wanted {len(want)}, already stored {len(have)}, to compute {len(todo)}")
    rows, skipped = compute(todo, date, a.market)
    for t, why in skipped.items():
        print(f"[{a.market}]   skip {t}: {why}")
    if a.dry_run:
        for r in rows:
            print(f"[{a.market}]   {r['ticker']}: {r['state']} since {r['state_since']}, dist120 {r['dist120']:+.3f}")
        print(f"[{a.market}] dry-run: {len(rows)} row(s) not written")
        return 0
    if rows:
        execute_batch(build_trend_multi(rows))
    print(f"[{a.market}] wrote {len(rows)} trend_states row(s) for {date}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

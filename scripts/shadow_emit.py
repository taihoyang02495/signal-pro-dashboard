"""
shadow_emit.py — v2 shadow emission pass (narrowed Phase 3, 2026-06-12).

Runs AFTER collection in each collect-*.yml workflow (continue-on-error;
failure here can never affect collection or the v1 digest). For every flip
detected in the trailing window it records the v2 emission decision in
`shadow_inflections`:

  - B3-KR persistence: KR flips must survive N_CONFIRM=2 daily closes after
    the flip before v2 would emit them; US/TW pass through (N=0).
  - B4 metadata: trailing 20d relative strength vs the market index.

During the ≥6-week shadow window this table is compared against
`inflection_events` (v1) by the weekly audit; at Gate-3 cutover the digest
switches to v2-emitted flips.

Usage:
  python scripts/shadow_emit.py --market KR [--lookback-days 15] [--dry-run]
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib.selection import (INDEX_PROXY, N_CONFIRM, binary_state,  # noqa: E402
                           classify_flip, rs_20d)
from lib.turso_db import execute, init_db, upsert_shadow_inflections  # noqa: E402

log = logging.getLogger("shadow_emit")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def fetch_flips(market: str, since: str):
    r = execute(
        "SELECT date, ticker, from_signal, to_signal FROM inflection_events "
        "WHERE market = ? AND date >= ? ORDER BY ticker, date",
        [market, since])
    return [dict(zip(["date", "ticker", "from_signal", "to_signal"], row))
            for row in r.rows]


def fetch_states(market: str, tickers: list, since: str):
    """{ticker: [(date, binary_state), ...]} from daily_snapshots."""
    out = {t: [] for t in tickers}
    chunk = 80
    for i in range(0, len(tickers), chunk):
        qs = ",".join("?" * len(tickers[i:i + chunk]))
        r = execute(
            f"SELECT date, ticker, signal, current_signal_type "
            f"FROM daily_snapshots WHERE market = ? AND date >= ? "
            f"AND ticker IN ({qs}) ORDER BY ticker, date",
            [market, since] + tickers[i:i + chunk])
        for d, t, sig, cst in r.rows:
            out[t].append((d, binary_state(sig, cst)))
    return out


def fetch_closes(tickers: list, market: str):
    """{symbol: [closes oldest→newest]} for flipped tickers + the market
    index, trailing ~60 calendar days, via one bulk yfinance call."""
    import yfinance as yf

    symbols = sorted(set(tickers)) + [INDEX_PROXY[market]]
    start = (date.today() - timedelta(days=70)).isoformat()
    data = yf.download(symbols, start=start, auto_adjust=True,
                       progress=False, group_by="ticker")
    out = {}
    for s in symbols:
        try:
            series = data[s]["Close"] if len(symbols) > 1 else data["Close"]
            out[s] = [float(v) for v in series.dropna().values]
        except Exception:
            out[s] = []
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", required=True, choices=["US", "KR", "TW"])
    ap.add_argument("--lookback-days", type=int, default=15,
                    help="calendar days of flips to (re)classify — pending "
                         "rows from prior runs get re-evaluated")
    ap.add_argument("--dry-run", action="store_true",
                    help="print rows, write nothing (local validation)")
    args = ap.parse_args()
    market = args.market

    if not args.dry_run:
        init_db()  # idempotent — ensures shadow_inflections exists

    since = (date.today() - timedelta(days=args.lookback_days)).isoformat()
    flips = fetch_flips(market, since)
    if not flips:
        log.info(f"[{market}] no flips since {since} — nothing to classify")
        return 0
    tickers = sorted({f["ticker"] for f in flips})
    log.info(f"[{market}] {len(flips)} flips / {len(tickers)} tickers since {since}")

    states = fetch_states(market, tickers, since)
    closes = fetch_closes(tickers, market)
    idx_closes = closes.get(INDEX_PROXY[market], [])

    rows = []
    for f in flips:
        t = f["ticker"]
        after = [s for (d, s) in states.get(t, []) if d > f["date"]]
        status, offset = classify_flip(f["to_signal"], market, after)
        emission = None
        if status == "passthrough":
            emission = f["date"]
        elif status == "confirmed":
            dates_after = [d for (d, _) in states.get(t, []) if d > f["date"]]
            emission = dates_after[offset - 1] if len(dates_after) >= offset else None
        rows.append(dict(
            flip_date=f["date"], ticker=t, market=market,
            from_signal=f["from_signal"], to_signal=f["to_signal"],
            status=status, emission_date=emission,
            confirm_n=N_CONFIRM.get(market, 0),
            rs_20d=rs_20d(closes.get(t, []), idx_closes),
        ))

    by_status = {}
    for r in rows:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    log.info(f"[{market}] classification: {by_status}")

    if args.dry_run:
        for r in rows:
            log.info(f"  {r}")
        log.info("[dry-run] nothing written")
        return 0
    upsert_shadow_inflections(rows)
    log.info(f"[{market}] wrote {len(rows)} shadow rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())

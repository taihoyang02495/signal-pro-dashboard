#!/usr/bin/env python3
"""Load Bloomberg month-end values into Turso bbg_values (lib/bbg_store.py).

    # monthly panel (BDH, BEST_* pulled on BF) from TY's Mac
    python scripts/bbg_values_load.py --panel INVESTMENTS/signal-pro/bbg-hist/panel --since 2021-11 [--markets US,KR,TW]
    # month-end valuation snapshot (FY1/FY2/0FY overrides), long CSV:
    #   market,bbg,yahoo,field,period,asof,value
    python scripts/bbg_values_load.py --valuation .../valuation_2026-11-30.csv
    add --dry-run to count rows without writing.

Idempotent: INSERT OR REPLACE on (bbg, field, period, date). Needs TURSO_* env.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from lib import bbg_store as BS  # noqa: E402

BATCH = 200


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def panel_rows(path, market, since, now, freq="M"):
    """{MKT}_M.csv / _Q.csv long ticker,date,field,value. BEST_* in _M were pulled on BF."""
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            if since and r["date"][:7] < since:
                continue
            fld = r["field"]
            per = "BF" if (freq == "M" and fld.startswith("BEST_")) else ""
            yield BS.row(r["ticker"], market, fld, per, r["date"], r["value"], f"bbg-hist {freq}", now, freq=freq)


def valuation_rows(path, now):
    """The month-end snapshot. Fiscal-year label rows come back from Bloomberg dated the pull
    day (no history): store them under the file's month-end. Any other row dated off the
    month-end (e.g. a pull-day EPS used only to check the labels) is skipped, so the
    month-end stays the latest date per name."""
    from collections import Counter
    with open(path, newline="") as f:
        rs = list(csv.DictReader(f))
    me = Counter(r["asof"][:10] for r in rs if r["field"] not in BS.LABEL_FIELDS).most_common(1)
    me = me[0][0] if me else None
    for r in rs:
        d = r["asof"][:10]
        if r["field"] in BS.LABEL_FIELDS:
            d = me
        elif d != me:
            continue
        yield BS.row(r["bbg"], r["market"], r["field"], r.get("period") or "", d, r["value"],
                     "bbg-valuation", now, yahoo=r.get("yahoo") or None)


def write(rows, dry):
    n, buf = 0, []
    execute_batch = None
    if not dry:
        from lib.turso_db import execute, execute_batch
        for sql in BS.DDL:
            execute(sql)
    for r in rows:
        buf.append((BS.UPSERT, r))
        n += 1
        if len(buf) >= BATCH and not dry:
            execute_batch(buf)
            buf = []
        elif len(buf) >= BATCH:
            buf = []
    if buf and not dry:
        execute_batch(buf)
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel")
    ap.add_argument("--valuation")
    ap.add_argument("--since", default="2021-11", help="YYYY-MM; panel rows before it are skipped")
    ap.add_argument("--markets", default="US,KR,TW")
    ap.add_argument("--quarterly", action="store_true", help="also load {MKT}_Q.csv")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    now = _now()
    if a.panel:
        for m in a.markets.split(","):
            for freq in (["M", "Q"] if a.quarterly else ["M"]):
                p = os.path.join(a.panel, f"{m}_{freq}.csv")
                if not os.path.exists(p):
                    print(f"{m}: {p} missing, skipped")
                    continue
                print(f"{m} {freq}: {write(panel_rows(p, m, a.since, now, freq), a.dry_run)} rows"
                      + (" (dry-run)" if a.dry_run else ""))
    if a.valuation:
        print(f"valuation: {write(valuation_rows(a.valuation, now), a.dry_run)} rows"
              + (" (dry-run)" if a.dry_run else ""))


if __name__ == "__main__":
    main()

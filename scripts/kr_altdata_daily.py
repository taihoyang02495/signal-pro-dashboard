#!/usr/bin/env python3
"""
kr_altdata_daily.py — append today's KRX cross-sections (ohlcv, mcap, fund,
flows; both boards) to the kr_* tables. Runs after collection in
collect-kr.yml with continue-on-error, exactly like xsection_score.py:
failure-isolated, INSERT OR IGNORE, exits 0 always. An empty cross-section on
a session is logged as FAIL in kr_ingest_log so freshness_check pages.

It records a `kr_altdata` heartbeat whenever it runs to the end — also on a day
with nothing to do — and never after an exception, so a step that stops is paged.
It wrote its tables from the start but never beat, so the alert "kr_altdata/KR
has NEVER reported" stood from 2026-09-24 and kept the freshness check red.

Usage: python3 scripts/kr_altdata_daily.py [--ref-date YYYY-MM-DD] [--dry-run]
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from lib import kr_data as K  # noqa: E402


def _beat(rows: int, note: str, session: str | None) -> None:
    """Say that the step ran (lib.alerts). A failure to beat is printed, not raised."""
    try:
        from lib.alerts import ensure_tables, heartbeat
        ensure_tables()
        heartbeat("kr_altdata", "KR", rows=rows, note=note, session=session)
    except Exception as e:  # noqa: BLE001
        print(f"[kr_alt] heartbeat failed: {e}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref-date", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    try:
        ref = args.ref_date
        if not ref:
            from lib.digest_renderer import resolve_kr_trading_day
            ref = resolve_kr_trading_day()
        if not K.is_krx_session(ref):
            print(f"[kr_alt] {ref} is not an XKRX session — nothing to do")
            if not args.dry_run:
                _beat(0, f"{ref} is not an XKRX session", None)
            return 0
        if not args.dry_run:
            from lib.turso_db import init_db, log_kr_ingest, upsert_kr
            init_db()                               # idempotent; the kr_* tables are new
        total, empty = 0, []
        probe = K.fetch_xs("ohlcv", ref, "KOSPI")
        if K.is_phantom_session(probe):
            print(f"[kr_alt] {ref}: zero volume across KOSPI — a holiday the calendar does not know; nothing to do")
            if not args.dry_run:
                _beat(0, f"{ref}: zero KOSPI volume, treated as a holiday", None)
            return 0
        for fam in K.FAMILIES:
            for board in K.BOARDS:
                try:
                    df = K.fetch_xs(fam, ref, board)
                except K.KRXEmptyError as e:
                    print(f"[kr_alt] {fam}/{board} EMPTY: {e}")
                    empty.append(f"{fam}/{board}")
                    if not args.dry_run:
                        log_kr_ingest(ref, fam, board, 0, "FAIL", str(e))
                    continue
                if df is None:
                    continue
                rows = K.rows_for_turso(fam, df)
                print(f"[kr_alt] {fam}/{board} {ref}: {len(rows)} rows")
                if not args.dry_run:
                    n = upsert_kr(fam, rows)
                    log_kr_ingest(ref, fam, board, n, "ok")
                    total += n
        print(f"[kr_alt] wrote {total} statements" if not args.dry_run else "[kr_alt] dry-run")
        if not args.dry_run:   # an EMPTY family pages through kr_ingest_log, not through a missing beat
            _beat(total, f"kr_* {ref}" + (f"; EMPTY: {', '.join(empty)}" if empty else ""), ref)
        return 0
    except Exception:
        print("[kr_alt] FAILED (non-fatal):", file=sys.stderr)
        traceback.print_exc()
        return 0


if __name__ == "__main__":
    sys.exit(main())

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
from lib.collect_session import closed_session, previous_sessions  # noqa: E402


def _beat(rows: int, note: str, session: str | None) -> None:
    """Say that the step ran (lib.alerts). A failure to beat is printed, not raised."""
    try:
        from lib.alerts import ensure_tables, heartbeat
        ensure_tables()
        heartbeat("kr_altdata", "KR", rows=rows, note=note, session=session)
    except Exception as e:  # noqa: BLE001
        print(f"[kr_alt] heartbeat failed: {e}")


RECENT = 3   # sessions looked at each run: the last closed one and the two before it


def _logged_ok(ref: str) -> bool:
    """Every family/board of `ref` is in kr_ingest_log as ok."""
    from lib.turso_db import execute
    r = execute("SELECT COUNT(*) FROM kr_ingest_log WHERE date=? AND status='ok'", [ref])
    return int(r.rows[0][0]) >= len(K.FAMILIES) * len(K.BOARDS)


def _append(ref: str, dry: bool) -> tuple[int, list[str], str | None]:
    """Append one session's cross-sections. Returns (statements, EMPTY families, reason it was skipped)."""
    if not K.is_krx_session(ref):
        return 0, [], f"{ref} is not an XKRX session"
    probe = K.fetch_xs("ohlcv", ref, "KOSPI")
    if K.is_phantom_session(probe):
        return 0, [], f"{ref}: zero KOSPI volume, treated as a holiday"
    if not dry:
        from lib.turso_db import log_kr_ingest, upsert_kr
    total, empty = 0, []
    for fam in K.FAMILIES:
        for board in K.BOARDS:
            try:
                df = K.fetch_xs(fam, ref, board)
            except K.KRXEmptyError as e:
                print(f"[kr_alt] {fam}/{board} EMPTY: {e}")
                empty.append(f"{fam}/{board}")
                if not dry:
                    log_kr_ingest(ref, fam, board, 0, "FAIL", str(e))
                continue
            if df is None:
                continue
            rows = K.rows_for_turso(fam, df)
            print(f"[kr_alt] {fam}/{board} {ref}: {len(rows)} rows")
            if not dry:
                n = upsert_kr(fam, rows)
                log_kr_ingest(ref, fam, board, n, "ok")
                total += n
    return total, empty, None


def main() -> int:
    """Without --ref-date: the last CLOSED KR session (lib.collect_session), plus any of the
    two before it that kr_ingest_log does not show as complete. It used to take "today" in
    Seoul; GitHub now starts the KR job after midnight KST (15:27, 17:25 UTC in Nov 2026), so
    on 11-02 and 11-03 it asked for the next day, found zero volume, and wrote nothing."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref-date", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    try:
        if not args.dry_run:
            from lib.turso_db import init_db
            init_db()                               # idempotent; the kr_* tables are new
        if args.ref_date:
            sessions = [args.ref_date]
        else:
            last = closed_session("KR")
            sessions = [s for s in previous_sessions("KR", last, RECENT - 1) + [last] if not _logged_ok(s)]
            if not sessions:
                print(f"[kr_alt] kr_* complete through {last} — nothing to do")
                if not args.dry_run:
                    _beat(0, f"kr_* complete through {last}", last)
                return 0
        total, notes = 0, []
        for ref in sessions:
            n, empty, skipped = _append(ref, args.dry_run)
            if skipped:
                print(f"[kr_alt] {skipped} — nothing to do")
                notes.append(skipped)
                continue
            total += n
            notes.append(f"kr_* {ref}" + (f"; EMPTY: {', '.join(empty)}" if empty else ""))
        print(f"[kr_alt] wrote {total} statements" if not args.dry_run else "[kr_alt] dry-run")
        if not args.dry_run:   # an EMPTY family pages through kr_ingest_log, not through a missing beat
            done = [r for r, nt in zip(sessions, notes) if nt.startswith("kr_* ")]
            _beat(total, " | ".join(notes), done[-1] if done else None)
        return 0
    except Exception:
        print("[kr_alt] FAILED (non-fatal):", file=sys.stderr)
        traceback.print_exc()
        return 0


if __name__ == "__main__":
    sys.exit(main())

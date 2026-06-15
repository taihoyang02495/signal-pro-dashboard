#!/usr/bin/env python3
"""
render_digest.py — screening_v3 / Path I server-side digest renderer.

Reads merged daily_snapshots + enriched_snapshots + inflection_events from
Turso, renders the canonical screening digest (frontmatter + markdown body)
via lib.digest_renderer, and writes it to stdout (or --out FILE).

Used by .github/workflows/collect-us.yml after the enrichment step. The
output is byte-for-byte identical to /api/signals/daily-digest's response
body (both call lib.digest_renderer.render_digest).

Environment variables:
  TURSO_DATABASE_URL   required
  TURSO_AUTH_TOKEN     required

CLI:
  python3 scripts/render_digest.py --market US > /tmp/digest.md
  python3 scripts/render_digest.py --market US --ref-date 2026-04-25
  python3 scripts/render_digest.py --market US --out /tmp/digest.md

Exit codes:
  0  success (always — even on no-flip days, frontmatter + "no flips" body)
  2  missing Turso credentials
  1  other unexpected failure (Turso unreachable, etc.)
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
# Note: `date.today()` was previously used to default ref_date when --ref-date
# was not given. As of the 2026-04-27 NY-tz fix, that default lives in
# lib.digest_renderer.resolve_us_trading_day (which uses NY local date, not
# UTC). The `date` import is no longer needed here.
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from lib.digest_renderer import render_digest, resolve_for_market  # noqa: E402
from lib.turso_db import query_snapshots_with_research  # noqa: E402

logger = logging.getLogger("render_digest")
if not logger.handlers:
    h = logging.StreamHandler(sys.stderr)
    h.setFormatter(logging.Formatter("[%(name)s] %(levelname)s: %(message)s"))
    logger.addHandler(h)
    logger.setLevel(logging.INFO)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render daily screening digest from Turso.")
    parser.add_argument("--market", default="US", help="Market (default US).")
    parser.add_argument("--ref-date", help="ref_date (YYYY-MM-DD). Default: today.")
    parser.add_argument(
        "--flip-days",
        type=int,
        default=10,
        help="Lookback days for flip context (matches endpoint default).",
    )
    parser.add_argument("--out", help="Write to FILE instead of stdout.")
    args = parser.parse_args()

    if not os.environ.get("TURSO_DATABASE_URL") or not os.environ.get("TURSO_AUTH_TOKEN"):
        logger.error("TURSO_DATABASE_URL / TURSO_AUTH_TOKEN must be set")
        return 2

    market = args.market.upper()

    # Bug 2 fix (2026-04-27; market-aware 2026-05-01 TW expansion): when
    # --ref-date isn't given, let the helper default to the market's local
    # date (NOT the runner's UTC date — that mis-fires on workflow_dispatch
    # at unusual UTC times like NY-evening-Sunday, where UTC has rolled to
    # Mon but market is still closed). When --ref-date IS given, walk back
    # if it's a non-session for that market.
    raw_ref_date = args.ref_date  # None or explicit YYYY-MM-DD
    try:
        ref_date = resolve_for_market(market, raw_ref_date)
    except Exception as e:  # noqa: BLE001
        logger.error(f"trading-day resolution failed for '{raw_ref_date}' (market={market}): {e}")
        return 1
    if raw_ref_date is None:
        logger.info(f"ref_date defaulted to most recent {market} trading session: {ref_date}")
    elif ref_date != raw_ref_date:
        logger.info(f"ref_date {raw_ref_date} not a {market} trading day; resolved to {ref_date}")

    try:
        rows = query_snapshots_with_research(
            ref_date=ref_date,
            market=market,
            lookback_biz_days=args.flip_days,
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"Turso query failed: {e}")
        return 1

    # Zero rows means the snapshots simply aren't there — a collection/write
    # failure, NOT a quiet no-flip day (a real trading day always has snapshot
    # rows, just possibly zero flips). Fail loud so it isn't mistaken for "ok".
    if not rows:
        logger.error(f"[{market}] 0 snapshot rows for {ref_date} — collection/write "
                     f"failure (a real day has rows). Exiting 1.")
        return 1

    # v2 display extras (signal-pro-program, 2026-06-12): trailing hit-rate
    # confidence (B5), regime for the B12 SELL exception, per-flip RS
    # metadata (B4). Failure-isolated — a missing/erroring extras fetch
    # renders the legacy digest, never an empty one.
    extras = {}
    try:
        from lib.turso_db import (query_latest_signal_audit,
                                  query_latest_signal_confidence,
                                  query_recent_reversed_flips, query_shadow_rs)
        extras["signal_audit"] = query_latest_signal_audit(market)
        # Per-flip signal-quality stats block (2026-06-14): the per-market
        # confidence model (hit rates, return matrix, n) the digest_renderer
        # reads to emit family/hit/n/alpha per flip. Key present (even if None)
        # → renderer emits an explicit availability status, never a blank.
        extras["signal_confidence"] = query_latest_signal_confidence(market)
        extras["shadow_rs"] = query_shadow_rs(ref_date, market)
        # Persistence callout: only markets with a real whipsaw problem get
        # it (US ~5% rarely triggers; KR/TW do the work). Render-time
        # self-join, no future data.
        extras["recent_reversed"] = query_recent_reversed_flips(market, ref_date)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"v2 extras unavailable (rendering legacy digest): {e}")

    digest = render_digest(rows, ref_date=ref_date, market=market, extras=extras)

    if args.out:
        Path(args.out).write_text(digest, encoding="utf-8")
        logger.info(f"wrote digest to {args.out} ({len(digest)} bytes)")
    else:
        sys.stdout.write(digest)

    return 0


if __name__ == "__main__":
    sys.exit(main())

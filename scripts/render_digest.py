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
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from lib.digest_renderer import render_digest, resolve_us_trading_day  # noqa: E402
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

    raw_ref_date = args.ref_date or date.today().strftime("%Y-%m-%d")
    market = args.market.upper()

    # Bug 2 fix (2026-04-27): walk back non-trading-day inputs to the most
    # recent prior NYSE session. Pure passthrough for trading-day inputs.
    # The Sun-UTC cron (Mon HKT morning) used to render an empty digest
    # against Sunday's "data"; now it renders Friday's close, which is
    # exactly what the user wants on Monday morning.
    try:
        ref_date = resolve_us_trading_day(raw_ref_date)
    except Exception as e:  # noqa: BLE001
        logger.error(f"trading-day resolution failed for '{raw_ref_date}': {e}")
        return 1
    if ref_date != raw_ref_date:
        logger.info(f"ref_date {raw_ref_date} not a US trading day; resolved to {ref_date}")

    try:
        rows = query_snapshots_with_research(
            ref_date=ref_date,
            market=market,
            lookback_biz_days=args.flip_days,
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"Turso query failed: {e}")
        return 1

    digest = render_digest(rows, ref_date=ref_date, market=market)

    if args.out:
        Path(args.out).write_text(digest, encoding="utf-8")
        logger.info(f"wrote digest to {args.out} ({len(digest)} bytes)")
    else:
        sys.stdout.write(digest)

    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
preliminary_research_enrichment.py — screening_v3 / Path G server-side step.

Runs after collect_signals.py inside the daily GitHub Actions workflow
(.github/workflows/collect-us.yml). Reads today's flipped tickers from
Turso `daily_snapshots` + `inflection_events`, enriches each one via the
existing `preliminary_research.fetch_research()` logic, and writes one row
per (ticker, ref_date) into `enriched_snapshots`.

Why this script exists separately from preliminary_research.py:
  - preliminary_research.py is the reusable enrichment library (vendor-
    agnostic interface). This script is the production glue: Turso in →
    enrichment → Turso out. Keeping the wrapper thin lets us reuse the
    library for ad-hoc local runs (daily_screening.py) too.
  - Idempotent: re-running same ref_date = INSERT OR REPLACE upserts.
  - Failure isolation: a single ticker enrichment failure logs and continues.
    The collect step's success/failure is independent of this step.

Environment variables:
  TURSO_DATABASE_URL   required
  TURSO_AUTH_TOKEN     required
  ANTHROPIC_API_KEY    optional (when empty: moats fall back to hardcoded
                       portfolio dict; new-name moats stay None per spec)

CLI:
  python3 scripts/preliminary_research_enrichment.py --market US
  python3 scripts/preliminary_research_enrichment.py --market US --ref-date 2026-04-25
  python3 scripts/preliminary_research_enrichment.py --market US --dry-run

Cost / latency budget (per spec): ≤$0.50/day, <5 min for ~15 flipped
tickers. Sequential per-ticker fetch is fine at this scale; parallel
yfinance calls trigger Yahoo rate limits faster than they save time.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from lib.digest_renderer import resolve_us_trading_day  # noqa: E402
from lib.turso_db import (  # noqa: E402
    init_db,
    query_snapshots_with_flips,
    upsert_enriched_snapshot,
)
from scripts.preliminary_research import fetch_research  # noqa: E402

logger = logging.getLogger("enrichment")
if not logger.handlers:
    h = logging.StreamHandler(sys.stderr)
    h.setFormatter(logging.Formatter("[%(name)s] %(levelname)s: %(message)s"))
    logger.addHandler(h)
    logger.setLevel(logging.INFO)


def _research_to_row(research: dict, ref_date: str) -> dict:
    """Map the fetch_research() output dict to enriched_snapshots row schema."""
    val = research.get("valuation") or {}
    catalysts = research.get("catalysts") or []
    return {
        "ticker": research["ticker"],
        "ref_date": ref_date,
        "moat": research.get("moat"),
        "growth_driver": research.get("growth_driver"),
        "fwd_pe": val.get("fwd_pe"),
        "peer_pe_median": val.get("peer_pe_median"),
        # yfinance gap: 5yr fwd P/E history isn't exposed; trailing P/E
        # rendered as proxy per preliminary_research.py header note.
        "fwd_pe_5y_median": val.get("trailing_pe"),
        "pb": val.get("pb"),
        "fcf_yield": val.get("fcf_yield"),
        "peg": val.get("peg"),
        "catalysts_json": json.dumps(catalysts) if catalysts else None,
        "confidence_flag": research.get("confidence"),
    }


def _select_flipped_tickers(market: str, ref_date: str) -> list[dict]:
    """Find tickers with a flip on ref_date for the given market.

    Uses the same query that powers the dashboard's daily-with-flips view,
    then filters down to rows where flip_date == ref_date (i.e. flipped
    today, not just historical context).
    """
    snapshots = query_snapshots_with_flips(
        ref_date=ref_date,
        market=market,
        lookback_biz_days=1,  # only today's flips for enrichment
    )
    return [
        s for s in snapshots
        if s.get("flip_date") == ref_date and s.get("flip_from") is not None
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily research enrichment for flipped tickers.")
    parser.add_argument(
        "--market",
        default="US",
        help="Market to enrich (default US).",
    )
    parser.add_argument(
        "--ref-date",
        help="Override ref_date (YYYY-MM-DD). Default: today.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch research but skip Turso writes; print summary.",
    )
    parser.add_argument(
        "--ensure-schema",
        action="store_true",
        help="Run init_db() before enrichment (safe to call repeatedly).",
    )
    args = parser.parse_args()

    if not os.environ.get("TURSO_DATABASE_URL") or not os.environ.get("TURSO_AUTH_TOKEN"):
        logger.error("TURSO_DATABASE_URL / TURSO_AUTH_TOKEN must be set")
        return 2

    # Path I' Bug 5 fix (2026-04-30): use NY-tz-aware default and walk back
    # non-trading-day inputs to the most recent prior NYSE session. Same
    # pattern as render_digest.py — keeps enrichment's ref_date in lockstep
    # with what the digest renders for. Without this, enrichment used UTC
    # date.today() while render used NY today, so on manual fires near
    # UTC midnight enrichment ran for the wrong day → render found
    # RESEARCH_UNAVAILABLE on every flipped ticker.
    raw_ref_date = args.ref_date  # None or explicit YYYY-MM-DD
    ref_date = resolve_us_trading_day(raw_ref_date)
    if raw_ref_date is None:
        logger.info(f"ref_date defaulted to most recent NYSE session: {ref_date}")
    elif ref_date != raw_ref_date:
        logger.info(f"ref_date {raw_ref_date} not a US trading day; resolved to {ref_date}")
    market = args.market.upper()

    if args.ensure_schema:
        logger.info("ensuring schema (init_db)...")
        init_db()

    started = time.time()
    logger.info(f"selecting flipped tickers for {market} @ {ref_date}...")
    flips = _select_flipped_tickers(market, ref_date)

    if not flips:
        logger.info(f"no flips on {ref_date} for {market}; nothing to enrich")
        return 0

    logger.info(f"enriching {len(flips)} flipped ticker(s): "
                f"{[f['ticker'] for f in flips]}")

    # Counter buckets for the run summary
    counts = {"OK": 0, "PARTIAL": 0, "UNAVAILABLE": 0, "WRITE_FAIL": 0}

    for flip in flips:
        ticker = flip["ticker"]
        hint = flip.get("company_name")
        try:
            research = fetch_research(ticker, ref_date, hint)
        except Exception as e:  # noqa: BLE001
            logger.error(f"[{ticker}] fetch_research raised: {e}")
            counts["UNAVAILABLE"] += 1
            continue

        flag = research.get("confidence", "RESEARCH_UNAVAILABLE")
        if flag == "RESEARCH_OK":
            counts["OK"] += 1
        elif flag == "RESEARCH_PARTIAL":
            counts["PARTIAL"] += 1
        else:
            counts["UNAVAILABLE"] += 1

        if args.dry_run:
            logger.info(f"[{ticker}] dry-run; flag={flag}, "
                        f"fwd_pe={research.get('valuation', {}).get('fwd_pe')}")
            continue

        try:
            row = _research_to_row(research, ref_date)
            upsert_enriched_snapshot(row)
            logger.info(f"[{ticker}] upserted ({flag})")
        except Exception as e:  # noqa: BLE001
            logger.error(f"[{ticker}] upsert failed: {e}")
            counts["WRITE_FAIL"] += 1

    elapsed = time.time() - started
    logger.info(
        f"done in {elapsed:.1f}s — {counts['OK']} OK · {counts['PARTIAL']} partial · "
        f"{counts['UNAVAILABLE']} unavailable · {counts['WRITE_FAIL']} write_fail"
    )
    # Non-zero exit if every ticker failed to write (catastrophic); otherwise
    # treat partial failures as success so collect-us.yml doesn't red-flag
    # the workflow when 1-2 tickers had transient yfinance issues.
    if counts["WRITE_FAIL"] == len(flips) > 0:
        logger.error("all enrichment writes failed; aborting non-zero")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

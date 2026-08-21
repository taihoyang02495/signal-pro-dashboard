#!/usr/bin/env python3
"""
render_flips_history.py — write `flips_history/flips_<REF>.md` from a feed file.

The Code half of the zero-latency flip trigger requested in
`MESSAGE_to_code_flip_presenter_trigger.md` (Cowork → Code, 2026-06-16),
mechanism **(a) mechanical-in-fetcher**.

Today the Cowork `daily-flip-presenter` task polls at 07:30/08:30/09:30 HKT, so
a flip can sit unseen for up to ~90 minutes and the job emits 1-2 no-op
notifications a day. Call this script from `screening_fetch.py` at the moment a
NEW ref_date is copied and both problems go away: the tables exist as soon as
the data lands, on whichever fetch actually lands it (so Mac-sleep days are
handled by construction rather than by a wall-clock guess).

Hook (Mac-side, one call at the end of a successful new copy):

    python3 scripts/render_flips_history.py \\
        --feed  "$INVESTMENTS/staging/proposal_${REF}_0500_screening.md" \\
        --market US

Contract with the bridge — both write the SAME path in the SAME format and both
key idempotency off that file's existence, so they can run side by side while
the trigger is being verified. Whichever fires first wins; the other no-ops.
Once this has been verified for >=1 week, Cowork disables `daily-flip-presenter`
so there is a single producer.

Exit codes: 0 = wrote (or a correct no-op), 1 = the feed could not be read,
2 = the feed parsed but carried no ref_date to key on.

Read-only with respect to the book: this touches `flips_history/` and the
per-market research log and nothing else. It never places a trade, never loads
an IBKR write tool, and never opens a master xlsx.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.flips_history import (  # noqa: E402
    parse_flip_feed, render_flips_history, render_research_log_entries)

logger = logging.getLogger("render_flips_history")
if not logger.handlers:
    _h = logging.StreamHandler(sys.stderr)
    _h.setFormatter(logging.Formatter("[%(name)s] %(levelname)s: %(message)s"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)

DEFAULT_INVESTMENTS_DIR = Path.home() / "Documents" / "INVESTMENTS"


def _investments_dir(override: str | None) -> Path:
    if override:
        return Path(override).expanduser()
    env = os.environ.get("INVESTMENTS_DIR")
    return Path(env).expanduser() if env else DEFAULT_INVESTMENTS_DIR


def output_path(base: Path, ref_date: str, market: str) -> Path:
    """`flips_<REF>.md` for US (the bridge's path), suffixed for KR/TW.

    US keeps the unsuffixed name so this file and the Cowork bridge's are
    literally interchangeable. KR/TW get their own so a later multi-market
    rollout (requirement 5) cannot clobber the US file.
    """
    m = (market or "US").upper()
    stem = f"flips_{ref_date}" if m == "US" else f"flips_{ref_date}_{m.lower()}"
    return base / "flips_history" / f"{stem}.md"


def research_log_path(base: Path, market: str) -> Path:
    return base / f"{(market or 'US').upper()}_research_log.md"


def main() -> int:
    p = argparse.ArgumentParser(
        description="Render flips_<REF>.md from a screening feed (idempotent).")
    p.add_argument("--feed", required=True,
                   help="Path to the digest / staging proposal markdown.")
    p.add_argument("--market", default="US",
                   help="Market label (US/KR/TW). Overridden by the feed's own "
                        "frontmatter when that is present.")
    p.add_argument("--investments-dir",
                   help="INVESTMENTS root (default $INVESTMENTS_DIR or "
                        "~/Documents/INVESTMENTS).")
    p.add_argument("--ref-date",
                   help="Override the ref_date parsed from the feed.")
    p.add_argument("--no-research-log", action="store_true",
                   help="Skip the thin research-log append.")
    p.add_argument("--force", action="store_true",
                   help="Rewrite even if the output already exists. Off by "
                        "default so the bridge and this trigger never "
                        "double-write.")
    p.add_argument("--dry-run", action="store_true",
                   help="Print what would be written; touch nothing.")
    args = p.parse_args()

    feed_path = Path(args.feed).expanduser()
    try:
        md = feed_path.read_text()
    except OSError as e:
        logger.error(f"cannot read feed {feed_path}: {e}")
        return 1

    feed = parse_flip_feed(md)
    if args.ref_date:
        feed["ref_date"] = args.ref_date
    if not feed.get("ref_date"):
        logger.error(f"no ref_date found in {feed_path} and none supplied")
        return 2
    # The feed's own frontmatter is authoritative; --market is the fallback for
    # feeds that carry none (the local 0700 proposal).
    if not md.lstrip().startswith("---"):
        feed["market"] = (args.market or feed.get("market") or "US").upper()

    ref_date, market = feed["ref_date"], feed["market"]
    base = _investments_dir(args.investments_dir)
    out = output_path(base, ref_date, market)

    if out.exists() and not args.force:
        # Requirement 1: present each ref_date exactly once. The bridge may
        # have got here first — that is a correct outcome, not an error.
        logger.info(f"{out.name} already exists — no-op (use --force to rewrite)")
        return 0

    note = (f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')} by "
            f"render_flips_history.py at fetch time from {feed_path.name}")
    body = render_flips_history(feed, generated_note=note)
    log_entries = "" if args.no_research_log else render_research_log_entries(feed)

    n = len(feed["flips"])
    if args.dry_run:
        print(f"[dry-run] would write {out} ({n} flip(s))")
        print(body)
        if log_entries:
            print(f"[dry-run] would append to {research_log_path(base, market)}:")
            print(log_entries)
        return 0

    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(body)
    except OSError as e:
        logger.error(f"cannot write {out}: {e}")
        return 1
    logger.info(f"wrote {out} ({n} flip(s))")

    if log_entries:
        log = research_log_path(base, market)
        marker = f"## Flips — {ref_date} ({market}, mechanical entry)"
        try:
            existing = log.read_text() if log.exists() else ""
            if marker in existing:
                logger.info(f"{log.name} already has a {ref_date} block — skipped")
            else:
                with log.open("a") as fh:
                    if existing and not existing.endswith("\n"):
                        fh.write("\n")
                    fh.write("\n" + log_entries)
                logger.info(f"appended {n} entr(ies) to {log}")
        except OSError as e:
            # A research-log failure must not lose the flips file we just wrote.
            logger.warning(f"research-log append failed ({e}); flips file is intact")

    return 0


if __name__ == "__main__":
    sys.exit(main())

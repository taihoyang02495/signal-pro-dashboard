#!/usr/bin/env python3
"""
daily_screening.py — Daily US signal-screening digest + actionable proposal.

Pulls fresh flips from Turso (direct DB access, no Vercel API round-trip),
cross-references against ~/Documents/INVESTMENTS/SHARED_CONTEXT.md
(current positions + previously-held tickers), writes two markdown files:

  1. ~/Documents/INVESTMENTS/Investments Talks/screening/screening_YYYY-MM-DD.md
     Full digest with three tables: Your positions / Previously held / New names.
     screening_v2: also includes per-ticker preliminary research block
     (moat / growth driver / valuation / catalysts) below each table.

  2. ~/Documents/INVESTMENTS/staging/proposal_YYYY-MM-DD_0700_screening.md
     Actionable proposal, picked up by Cowork's session-start staging check.
     Only written if at least one flip row exists. Inherits research blocks
     automatically (proposal builds on top of the digest content).

Filters:
  - US market only
  - Flips within the last 1 business day (uses most-recent available date in DB)
  - "New names" section: top 10 by score, market cap >= $1B, excluding any
    ticker already in Your positions or Previously held

Usage:
  python3 scripts/daily_screening.py                # writes both files (v2)
  python3 scripts/daily_screening.py --no-research  # v1 fallback (no enrichment)
  python3 scripts/daily_screening.py --dry-run      # print to stdout, no writes
  python3 scripts/daily_screening.py --ref-date 2026-04-22   # override ref date

screening_v2 (preliminary research enrichment) — vendor + design choices:

  Vendor (fundamentals): yfinance (free; chosen 2026-04-25 after evaluating
    FMP $29/mo, Polygon $29-79/mo, Fiscal.ai opaque pricing, IBKR TWS-API
    fragile, IBKR Web-API data-thin). Trade-off: yfinance is unofficial
    Yahoo scraping — rate-limit and breakage risk. Mitigated by:
      (a) per-day JSON cache (idempotent re-runs = zero re-fetches)
      (b) failure isolation per ticker (RESEARCH_PARTIAL / UNAVAILABLE flag)
      (c) hardcoded peer cohorts (~8 large-caps per GICS sector) so peer
          median is computed once/day not per-ticker
      (d) hardcoded moat fallbacks for the 8 portfolio tickers if LLM fails
    Known limitation: yfinance does NOT expose 5-yr forward-P/E history;
    we render trailing P/E (TTM) alongside forward P/E as the closest
    comparable proxy and flag it explicitly in the output.

  Vendor (material events): SEC EDGAR submissions API (data.sec.gov; free,
    no key, officially supported), added 2026-08-21 — closes the standing
    "catalyst enrichment = yfinance only, EDGAR 8-K parser is a future
    upgrade" item. yfinance only knows SCHEDULED events (next earnings, next
    dividend); EDGAR supplies the UNSCHEDULED ones (8-K item codes: results
    of operations, officer departure, material agreement, impairment...),
    which are usually the actual reason a ticker flipped. Design:
      (a) metadata only — the submissions JSON already carries 8-K `items`
          codes, so there is no filing-document HTML to scrape or break
      (b) stdlib urllib — no new requirements pin, no Vercel bundle growth
      (c) US-routed tickers only (EDGAR has no KR/TW coverage); ADRs use 6-K
      (d) OFF unless SEC_EDGAR_USER_AGENT is set — SEC blocks undeclared
          crawlers, and we never fabricate a contact string
      (e) fail-soft like everything else here: any error → yfinance-only
    Implementation + contract tests: lib/edgar_catalysts.py,
    tests/test_edgar_catalysts.py.

  Moat reads: Anthropic Claude Sonnet 4.5 (claude-sonnet-4-5) with prompt
    caching on the system prompt. Estimated ~$0.04/day for 15 tickers;
    documented under Cost cap in SPEC. Falls back to HARDCODED_MOATS dict
    in preliminary_research.py for portfolio tickers if API call fails or
    ANTHROPIC_API_KEY is unset.

  Caching: per-day JSON file at ~/Documents/INVESTMENTS/.research_cache/
    YYYY-MM-DD.json. TTL is by date (next day = new cache). Cache hit on
    same-day rerun = digest is byte-identical (idempotency requirement).
    Add this dir to .gitignore.

  Staging-proposal trigger: UNCHANGED from v1. Research informs human
    triage, never filters the proposal. Signal flip system stays a pure
    technical trigger; analyst-style overlay is review-only.

  v1 fallback: pass --no-research to skip all research enrichment and
    produce a v1-shape digest (same as before research module shipped).
    Use when the research path is broken and the digest must still ship.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))


def _load_env() -> None:
    """Load Turso creds from .vercel/.env.*.local files.

    Production env holds TURSO_DATABASE_URL/TURSO_AUTH_TOKEN; development env
    is loaded first as a fallback. First-writer-wins via os.environ.setdefault,
    so shell env always wins if the user exports explicitly.
    """
    for name in (".env.development.local", ".env.production.local"):
        env_file = REPO_ROOT / ".vercel" / name
        if not env_file.exists():
            continue
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                os.environ.setdefault(k, v.strip('"').strip("'"))


_load_env()

from lib.turso_db import (  # noqa: E402
    query_available_dates,
    query_latest_signal_audit,
    query_latest_signal_confidence,
    query_snapshots_with_flips,
)

# Per-flip signal-quality stats (Confidence / hit 5-10-20d / n / median alpha)
# — the SAME block the cloud staging proposal emits (lib.digest_renderer), so
# the local digest/proposal reach parity. Optional import (pure stdlib +
# lib.selection, no yfinance) wrapped defensively so it can never abort the
# digest; when unavailable the per-flip stats block is simply omitted.
try:
    from lib.digest_renderer import (  # noqa: E402
        compute_flip_stats,
        parse_signal_confidence,
        render_signal_stats_block,
    )

    _STATS_AVAILABLE = True
    _STATS_IMPORT_ERROR = None
except Exception as _se:  # noqa: BLE001
    _STATS_AVAILABLE = False
    _STATS_IMPORT_ERROR = str(_se)

# Research module (screening_v2). Lazy/optional import: a missing yfinance
# or anthropic package, or a broken cache dir, must NOT abort the digest.
# When unavailable, we degrade to v1 output gracefully.
try:
    from scripts.preliminary_research import (  # noqa: E402
        fetch_research,
        render_block,
    )

    _RESEARCH_AVAILABLE = True
    _RESEARCH_IMPORT_ERROR = None
except Exception as _e:  # noqa: BLE001
    _RESEARCH_AVAILABLE = False
    _RESEARCH_IMPORT_ERROR = str(_e)

    def fetch_research(*_args, **_kwargs):  # type: ignore[no-redef]
        return {"confidence": "RESEARCH_UNAVAILABLE"}

    def render_block(_research):  # type: ignore[no-redef]
        return "**Preliminary research**: RESEARCH_UNAVAILABLE — research module failed to import"


# ── Paths ──────────────────────────────────────────────────────────────
INVESTMENTS = Path.home() / "Documents" / "INVESTMENTS"
SHARED_CONTEXT = INVESTMENTS / "SHARED_CONTEXT.md"
SCREENING_DIR = INVESTMENTS / "Investments Talks" / "screening"
STAGING_DIR = INVESTMENTS / "staging"

# ── Config ─────────────────────────────────────────────────────────────
MARKET = "US"
FLIP_WINDOW_BIZ_DAYS = 1
NEW_NAMES_TOP_N = 10
NEW_NAMES_MIN_MCAP = 1_000_000_000  # $1B


# ── SHARED_CONTEXT.md parsing ──────────────────────────────────────────
def parse_shared_context(path: Path) -> tuple[set[str], set[str]]:
    """Extract current positions and previously-held tickers.

    Returns (current, previously_held). HK tickers are filtered out since
    the dashboard only tracks US + KR.
    """
    if not path.exists():
        print(f"[warn] SHARED_CONTEXT.md not found at {path}", file=sys.stderr)
        return set(), set()

    text = path.read_text()

    # Current positions: rows of the "### Positions" markdown table
    current: set[str] = set()
    m = re.search(r"### Positions[^\n]*\n(.+?)(?=\n###|\n##|\Z)", text, re.DOTALL)
    if m:
        for line in m.group(1).splitlines():
            line = line.strip()
            if not line.startswith("|") or line.startswith("|---"):
                continue
            cols = [c.strip() for c in line.split("|")[1:-1]]
            if not cols:
                continue
            tkr = cols[0]
            if re.fullmatch(r"[A-Z][A-Z0-9.]{0,7}", tkr):
                current.add(tkr)

    # Previously-held: comma-separated prose before em-dash in the section
    prev: set[str] = set()
    m = re.search(
        r"### Previously-held tickers[^\n]*\n+(.+?)(?=\n###|\n##|\Z)",
        text,
        re.DOTALL,
    )
    if m:
        first_para = m.group(1).split("\n\n")[0]
        ticker_part = first_para.split("—")[0]
        for t in ticker_part.split(","):
            t = t.strip()
            if re.fullmatch(r"[A-Z][A-Z0-9.]{0,7}", t) and not t.endswith(".HK"):
                prev.add(t)

    prev -= current  # don't double-count
    return current, prev


# ── Flip classification ────────────────────────────────────────────────
def classify(
    flips: list[dict], current: set[str], prev: set[str]
) -> dict[str, list[dict]]:
    """Partition flips into current / previously-held / new, apply new-names filter."""
    buckets: dict[str, list[dict]] = {"current": [], "prev": [], "new": []}
    for r in flips:
        t = r["ticker"]
        if t in current:
            buckets["current"].append(r)
        elif t in prev:
            buckets["prev"].append(r)
        else:
            mcap = r.get("market_cap") or 0
            if mcap >= NEW_NAMES_MIN_MCAP:
                buckets["new"].append(r)

    # Sort each bucket by score desc; truncate new-names to top N
    for k in buckets:
        buckets[k].sort(key=lambda r: (r.get("score") or 0), reverse=True)
    buckets["new"] = buckets["new"][:NEW_NAMES_TOP_N]
    return buckets


# ── Formatting helpers ─────────────────────────────────────────────────
def _fmt_mcap(v) -> str:
    if not v:
        return "—"
    if v >= 1e12:
        return f"${v/1e12:.1f}T"
    if v >= 1e9:
        return f"${v/1e9:.1f}B"
    if v >= 1e6:
        return f"${v/1e6:.0f}M"
    return f"${v:.0f}"


def _fmt_num(v, digits: int = 2) -> str:
    if v is None:
        return "—"
    return f"{v:.{digits}f}"


def render_table(rows: list[dict]) -> str:
    """Terse markdown table — top-of-section scan view."""
    if not rows:
        return "_No flips._"
    lines = [
        "| Ticker | Name | Flip | Date | Price | Mkt Cap | Strategy | Score |",
        "|---|---|---|---|---:|---:|---|---:|",
    ]
    for r in rows:
        ticker = r["ticker"]
        name = (r.get("company_name") or "")[:28]
        flip = f"{r.get('flip_from') or '?'} → {r.get('flip_to') or '?'}"
        flip_date = r.get("flip_date") or "—"
        price = f"${r['close_price']:.2f}" if r.get("close_price") else "—"
        mcap = _fmt_mcap(r.get("market_cap"))
        strat = r.get("best_strategy") or "—"
        score = _fmt_num(r.get("score"), 1)
        lines.append(
            f"| **{ticker}** | {name} | {flip} | {flip_date} | "
            f"{price} | {mcap} | {strat} | {score} |"
        )
    return "\n".join(lines)


def render_section(
    rows: list[dict],
    research_by_ticker: dict[str, dict],
    stats_ctx: dict | None = None,
) -> str:
    """Render one bucket's section: scan table + per-flip blocks.

    The scan table goes first (5-second triage). Below it, each flip gets a
    subsection with its preliminary research block (when available) AND the
    per-flip Signal stats block (Confidence / hit 5-10-20d / n / median alpha
    — the same block the cloud staging proposal emits), when the
    signal_confidence model is available via stats_ctx. The stats block is
    independent of research, so it shows even when research is unavailable.
    Falls back to just the table when neither is available.
    """
    table = render_table(rows)
    have_research = bool(research_by_ticker)
    have_stats = bool(stats_ctx and stats_ctx.get("conf") is not None)
    if not rows or (not have_research and not have_stats):
        return table

    parts = [table, ""]
    for r in rows:
        ticker = r["ticker"]
        flip = f"{r.get('flip_from') or '?'} → {r.get('flip_to') or '?'}"
        parts.append("")
        parts.append(f"#### {ticker} — {flip}")
        parts.append("")
        research = research_by_ticker.get(ticker) if have_research else None
        if research:
            parts.append(render_block(research))
        if have_stats:
            try:
                st = compute_flip_stats(
                    r, stats_ctx["conf"], stats_ctx["market"], stats_ctx.get("base")
                )
                if research:
                    parts.append("")
                parts.append(render_signal_stats_block(st, stats_ctx["market"]))
            except Exception:  # noqa: BLE001 — stats must never break the digest
                pass
    return "\n".join(parts)


def _research_summary_line(research_by_ticker: dict[str, dict]) -> str:
    """One-line summary of research enrichment quality (for the digest header)."""
    if not research_by_ticker:
        return "_(research disabled — v1 output)_"
    n = len(research_by_ticker)
    ok = sum(1 for r in research_by_ticker.values() if r.get("confidence") == "RESEARCH_OK")
    partial = sum(1 for r in research_by_ticker.values() if r.get("confidence") == "RESEARCH_PARTIAL")
    unavail = sum(1 for r in research_by_ticker.values() if r.get("confidence") == "RESEARCH_UNAVAILABLE")
    return f"_Research coverage: {ok}/{n} OK · {partial}/{n} partial · {unavail}/{n} unavailable (vendor: yfinance + Claude moat reads)_"


def render_digest(
    ref_date: str,
    run_date: str,
    buckets: dict,
    total_flips: int,
    research_by_ticker: dict[str, dict],
    stats_ctx: dict | None = None,
) -> str:
    return f"""# Daily Screening — {ref_date}

_Generated {run_date} by signal-pro-dashboard · market: US · flip window: 1 business day_

**{total_flips} US flip(s)** in scope: **{len(buckets['current'])}** on current positions · **{len(buckets['prev'])}** on previously held · **{len(buckets['new'])}** new name(s) (top {NEW_NAMES_TOP_N} by score, mcap ≥ $1B)

{_research_summary_line(research_by_ticker)}

---

## Your positions

{render_section(buckets['current'], research_by_ticker, stats_ctx)}

## Previously held

{render_section(buckets['prev'], research_by_ticker, stats_ctx)}

## New names to consider

{render_section(buckets['new'], research_by_ticker, stats_ctx)}
"""


def render_proposal(
    ref_date: str,
    run_date: str,
    buckets: dict,
    total_flips: int,
    research_by_ticker: dict[str, dict],
    stats_ctx: dict | None = None,
) -> str:
    n_current = len(buckets["current"])
    n_prev = len(buckets["prev"])
    n_new = len(buckets["new"])
    return f"""# Proposal

**Ticker**: SCREENING
**Target Sheet**: none (research briefing)
**Target Action**: note_only
**Created**: signal-pro-dashboard daily_screening.py
**Created at**: {run_date} HKT

## Rationale

Daily signal-screening digest for US market, ref_date {ref_date}. {total_flips} ticker flip(s) within the last 1 business day: {n_current} on current positions, {n_prev} on previously-held names, {n_new} new name(s) (top {NEW_NAMES_TOP_N} by score, market cap ≥ $1B).

This is **read-only research** — no auto-edits to the Pre-Trade Checklist. Review and decide whether any flip warrants manual investigation or a trade proposal.

{_research_summary_line(research_by_ticker)}

## Content

### Your positions

{render_section(buckets['current'], research_by_ticker, stats_ctx)}

### Previously held

{render_section(buckets['prev'], research_by_ticker, stats_ctx)}

### New names to consider

{render_section(buckets['new'], research_by_ticker, stats_ctx)}

## Hardest interpretation

Signal flips are a **single-strategy technical trigger** (the best-fitting strategy per ticker). They are NOT thesis-level signals. A flip on one of your positions does not by itself justify action — weigh against the original thesis, earnings calendar, and concentration limits. A cluster of flips across correlated names (memory, mega-cap tech) may be market noise rather than a regime change.

## Open questions / data I don't have

- Underlying news / earnings context for any of these flips
- Whether the best-strategy score has degraded over the last 30 days
- Whether any flip coincides with corporate actions (splits, spin-offs)

Review in the dashboard detail view if any flip looks interesting:
https://signal-pro-dashboard.vercel.app
"""


# ── Main ───────────────────────────────────────────────────────────────
def main() -> int:
    parser = argparse.ArgumentParser(
        description="Daily US signal-screening digest + proposal."
    )
    parser.add_argument(
        "--ref-date",
        help="Override ref_date (YYYY-MM-DD). Default: most recent in DB.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print to stdout; do not write files.",
    )
    parser.add_argument(
        "--no-research",
        action="store_true",
        help="Skip preliminary research enrichment (v1 fallback shape).",
    )
    args = parser.parse_args()

    # Resolve ref_date
    if args.ref_date:
        ref_date = args.ref_date
    else:
        avail = query_available_dates(market=MARKET, limit=1)
        if not avail:
            print("[error] no available dates in DB", file=sys.stderr)
            return 2
        ref_date = avail[0]

    # Pull snapshots with flips in last 1 business day
    snapshots = query_snapshots_with_flips(
        ref_date=ref_date,
        market=MARKET,
        lookback_biz_days=FLIP_WINDOW_BIZ_DAYS,
    )
    flips = [s for s in snapshots if s.get("flip_date") is not None]
    total_flips = len(flips)

    # Classify against SHARED_CONTEXT
    current, prev = parse_shared_context(SHARED_CONTEXT)
    buckets = classify(flips, current, prev)

    run_date = datetime.now().strftime("%Y-%m-%d %H:%M")
    today_str = date.today().strftime("%Y-%m-%d")

    # screening_v2: preliminary research enrichment per ticker.
    # Fetch is best-effort; failures degrade individual tickers (RESEARCH_PARTIAL
    # / RESEARCH_UNAVAILABLE) but never abort the digest. Cached per-day so
    # idempotent re-runs skip vendor calls entirely.
    research_by_ticker: dict[str, dict] = {}
    if not args.no_research and _RESEARCH_AVAILABLE:
        all_tickers: list[str] = []
        for bucket in (buckets["current"], buckets["prev"], buckets["new"]):
            for r in bucket:
                t = r["ticker"]
                if t not in research_by_ticker and t not in all_tickers:
                    all_tickers.append(t)
        for tkr in all_tickers:
            try:
                # Pass company name hint when available — saves a yfinance round trip.
                hint = next(
                    (
                        r.get("company_name")
                        for bucket in (buckets["current"], buckets["prev"], buckets["new"])
                        for r in bucket
                        if r["ticker"] == tkr and r.get("company_name")
                    ),
                    None,
                )
                research_by_ticker[tkr] = fetch_research(tkr, today_str, hint)
            except Exception as e:  # noqa: BLE001
                print(f"[warn] research failed for {tkr}: {e}", file=sys.stderr)
                research_by_ticker[tkr] = {
                    "ticker": tkr,
                    "confidence": "RESEARCH_UNAVAILABLE",
                }
    elif not args.no_research and not _RESEARCH_AVAILABLE:
        print(
            f"[warn] research module unavailable ({_RESEARCH_IMPORT_ERROR}); "
            f"falling back to v1 digest shape",
            file=sys.stderr,
        )

    # Per-flip signal-quality stats context (parity with the cloud staging
    # proposal): the per-market signal_confidence model + the market-base
    # fallback, fetched once and reused for every flip. Best-effort — a fetch
    # failure leaves stats_ctx None and the digest renders without the block.
    stats_ctx = None
    if _STATS_AVAILABLE:
        try:
            sig_conf = parse_signal_confidence(query_latest_signal_confidence(MARKET))
            if sig_conf is not None:
                audit = query_latest_signal_audit(MARKET) or {}
                stats_ctx = {
                    "conf": sig_conf,
                    "market": MARKET,
                    "base": audit.get("buy_rel_hit_10d"),
                }
        except Exception as e:  # noqa: BLE001
            print(f"[warn] signal-stats fetch failed: {e}", file=sys.stderr)
    elif not _STATS_AVAILABLE:
        print(
            f"[warn] signal-stats renderer unavailable ({_STATS_IMPORT_ERROR}); "
            f"digest renders without the per-flip stats block",
            file=sys.stderr,
        )

    digest_md = render_digest(
        ref_date, run_date, buckets, total_flips, research_by_ticker, stats_ctx
    )
    actionable = buckets["current"] or buckets["prev"] or buckets["new"]
    proposal_md = (
        render_proposal(
            ref_date, run_date, buckets, total_flips, research_by_ticker, stats_ctx
        )
        if actionable
        else None
    )

    if args.dry_run:
        print("=" * 70)
        print("DIGEST:")
        print("=" * 70)
        print(digest_md)
        if proposal_md:
            print("\n" + "=" * 70)
            print("PROPOSAL:")
            print("=" * 70)
            print(proposal_md)
        else:
            print("\n[no actionable flips — proposal would be skipped]")
        print(f"\n[info] parsed current positions: {sorted(current)}")
        print(f"[info] parsed previously-held: {sorted(prev)}")
        return 0

    SCREENING_DIR.mkdir(parents=True, exist_ok=True)
    STAGING_DIR.mkdir(parents=True, exist_ok=True)

    digest_path = SCREENING_DIR / f"screening_{today_str}.md"
    digest_path.write_text(digest_md)
    print(f"[ok] digest   → {digest_path}")

    if proposal_md:
        prop_path = STAGING_DIR / f"proposal_{today_str}_0700_screening.md"
        prop_path.write_text(proposal_md)
        print(f"[ok] proposal → {prop_path}")
    else:
        print("[info] no actionable flips — proposal skipped")

    return 0


if __name__ == "__main__":
    sys.exit(main())

"""
digest_renderer.py — single source of truth for the daily screening digest.

Used by:
  • /api/signals/daily-digest        (Vercel endpoint, kept as Path G fallback)
  • scripts/render_digest.py         (Path I — GitHub Action writes to Drive)

Output format (stable across both callers):

    ---
    ref_date: YYYY-MM-DD
    market: US
    flip_count: N
    ok_count: N
    partial_count: N
    unavailable_count: N
    actionable: true|false
    generated_at: ISO-8601 Z
    ---

    # Daily Screening — YYYY-MM-DD
    ... markdown body ...

The frontmatter is machine-parseable so downstream callers (Cowork session-start
staging check, GitHub Action's actionable-gating grep) can detect actionability
without parsing the body.

History:
  - Path G (2026-04-26): rendering lived inline in api.py (signals_daily_digest).
  - Path I (2026-04-26): factored out so the GitHub Action can render server-
    side and upload to Drive without depending on the Vercel endpoint.
  - Path I' bugfix (2026-04-27): added resolve_us_trading_day() so weekend
    or holiday inputs walk back to the most recent prior NYSE session.
    Previously the workflow shell used `date +%Y-%m-%d` which is calendar-
    naive — Sun-UTC cron fires (Mon HKT mornings) produced empty digests
    for non-trading "today". Walk-back lives here (in the renderer, not in
    the workflow shell) so both the GitHub Action and the Vercel endpoint
    inherit the same behavior automatically.
"""

from __future__ import annotations

from datetime import datetime
from typing import Iterable


def resolve_us_trading_day(input_date_str: "str | None" = None) -> str:
    """Resolve to the most recent NYSE trading session.

    If `input_date_str` is None: uses NY's local date as the basis. This avoids
    a class of bug where the runner's UTC date is used: e.g. cron fires at
    01:00 UTC Mon (= 21:00 EDT Sun) and the UTC `date.today()` returns Mon
    even though NY is still in Sunday — without NY-tz logic, the helper sees
    "Mon, a session" and skips the walk-back, producing a stale render.

    If `input_date_str` is given: uses that date as the basis (caller-explicit).

    In both cases, walks back if the basis isn't an NYSE session — uses
    `exchange_calendars` (XNYS calendar) so weekends, US federal holidays,
    Good Friday, and NYSE-specific early closes all behave correctly.
    Pure passthrough on trading days.

    Lazy-imported here so callers that don't need this don't pay the cost.

    Examples (all verified against XNYS):
      "2026-04-26" (Sun)        → "2026-04-24" (Fri)
      "2026-04-25" (Sat)        → "2026-04-24" (Fri)
      "2026-04-24" (Fri)        → "2026-04-24" (unchanged)
      "2026-04-03" (Good Fri)   → "2026-04-02" (Thu)
      "2026-11-26" (Thanksgiving) → "2026-11-25" (Wed)
      "2026-12-25" (Christmas)  → "2026-12-24" (Thu)
      None at NY-Sun-evening    → most recent Friday

    Raises ValueError if input_date_str isn't a parseable YYYY-MM-DD string.
    """
    import exchange_calendars as xcals  # noqa: WPS433
    import pandas as pd                  # noqa: WPS433
    from datetime import datetime        # noqa: WPS433
    from zoneinfo import ZoneInfo        # noqa: WPS433

    cal = xcals.get_calendar("XNYS")
    if input_date_str is None:
        ny_today = datetime.now(ZoneInfo("America/New_York")).date()
        ts = pd.Timestamp(ny_today)
    else:
        ts = pd.Timestamp(input_date_str)
    resolved = cal.date_to_session(ts, direction="previous")
    return resolved.strftime("%Y-%m-%d")


def resolve_kr_trading_day(input_date_str: "str | None" = None) -> str:
    """Resolve to the most recent KOSPI/KOSDAQ (XKRX) trading session.

    Korean parallel to resolve_us_trading_day. Same shape:
      - None input → uses Asia/Seoul local date as the basis
      - explicit YYYY-MM-DD input → uses that date
      - walks back if the basis isn't an XKRX session (handles Korean
        weekends + Children's Day + Lunar New Year + other KR holidays
        via exchange_calendars' XKRX calendar).

    Used by collect_signals.py's skip-gate (Bug 6 fix 2026-05-01) so a
    KR backfill run near UTC midnight doesn't poison the next natural
    cron's "already collected today" check.
    """
    import exchange_calendars as xcals  # noqa: WPS433
    import pandas as pd                  # noqa: WPS433
    from datetime import datetime        # noqa: WPS433
    from zoneinfo import ZoneInfo        # noqa: WPS433

    cal = xcals.get_calendar("XKRX")
    if input_date_str is None:
        kr_today = datetime.now(ZoneInfo("Asia/Seoul")).date()
        ts = pd.Timestamp(kr_today)
    else:
        ts = pd.Timestamp(input_date_str)
    resolved = cal.date_to_session(ts, direction="previous")
    return resolved.strftime("%Y-%m-%d")


def resolve_tw_trading_day(input_date_str: "str | None" = None) -> str:
    """Resolve to the most recent TWSE (XTAI) trading session.

    Taiwan parallel to resolve_us_trading_day / resolve_kr_trading_day.
      - None input → uses Asia/Taipei local date as the basis
      - explicit YYYY-MM-DD input → uses that date
      - walks back if the basis isn't an XTAI session (handles Taiwan
        weekends + Labor Day + Chinese New Year + Dragon Boat + other
        TWSE holidays via exchange_calendars' XTAI calendar).

    Used by collect_signals.py's skip-gate (Bug 6 fix) and by
    render_digest.py / preliminary_research_enrichment.py for default
    ref_date when --ref-date isn't given. Taiwan added 2026-05-01.
    """
    import exchange_calendars as xcals  # noqa: WPS433
    import pandas as pd                  # noqa: WPS433
    from datetime import datetime        # noqa: WPS433
    from zoneinfo import ZoneInfo        # noqa: WPS433

    cal = xcals.get_calendar("XTAI")
    if input_date_str is None:
        tw_today = datetime.now(ZoneInfo("Asia/Taipei")).date()
        ts = pd.Timestamp(tw_today)
    else:
        ts = pd.Timestamp(input_date_str)
    resolved = cal.date_to_session(ts, direction="previous")
    return resolved.strftime("%Y-%m-%d")


# ── Currency formatting (per-market) ──
# Display prices/mcaps in each market's native currency.
# `mcap_dec` is decimal places for the human-readable suffix (T/B/M).
# `price_dec` is decimal places for the price column.
_MARKET_CURRENCY = {
    "US": {"symbol": "$",   "price_dec": 2, "mcap_dec": 1},
    "KR": {"symbol": "₩",   "price_dec": 0, "mcap_dec": 1},
    "TW": {"symbol": "NT$", "price_dec": 1, "mcap_dec": 1},
}


def _market_currency(market: str) -> dict:
    """Look up currency formatting for a market. Defaults to US conventions
    so unknown markets still render (won't crash on a typo)."""
    return _MARKET_CURRENCY.get((market or "US").upper(), _MARKET_CURRENCY["US"])


def resolve_for_market(market: str, input_date_str: "str | None" = None) -> str:
    """Dispatch to the right trading-day resolver based on market.

    Used by render_digest.py / preliminary_research_enrichment.py / api.py
    so a single call site doesn't need a per-market if-tree.
    """
    m = (market or "US").upper()
    if m == "KR":
        return resolve_kr_trading_day(input_date_str)
    if m == "TW":
        return resolve_tw_trading_day(input_date_str)
    return resolve_us_trading_day(input_date_str)


def _fmt_mcap(v, market: str = "US") -> str:
    if not v:
        return "—"
    cur = _market_currency(market)
    sym = cur["symbol"]
    dec = cur["mcap_dec"]
    if v >= 1e12:
        return f"{sym}{v/1e12:.{dec}f}T"
    if v >= 1e9:
        return f"{sym}{v/1e9:.{dec}f}B"
    if v >= 1e6:
        return f"{sym}{v/1e6:.0f}M"
    return f"{sym}{v:.0f}"


def _fmt_price(v, market: str = "US") -> str:
    if v is None:
        return "—"
    cur = _market_currency(market)
    return f"{cur['symbol']}{v:,.{cur['price_dec']}f}"


def _fmt_num(v, digits: int = 2) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def render_research_block(row: dict) -> str:
    """Render one ticker's research block from a merged snapshot+enrichment row.

    Mirrors scripts/preliminary_research.py::render_block() shape so the
    digest stays format-stable with screening_v2's local renderer. Fields
    here are denormalized (already merged into the row) rather than nested
    under "valuation".
    """
    flag = row.get("confidence_flag")
    if not flag or flag == "RESEARCH_UNAVAILABLE":
        return "**Preliminary research**: RESEARCH_UNAVAILABLE — manual research required"

    lines = [f"**Preliminary research** ({flag})", ""]
    lines.append(f"- *Moat*: {row.get('moat') or '—'}")
    lines.append(f"- *Growth driver*: {row.get('growth_driver') or '—'}")

    val_parts = []
    fwd_pe = row.get("fwd_pe")
    if fwd_pe is not None:
        peer = (
            f" (peers {row['peer_pe_median']:.1f}x)"
            if row.get("peer_pe_median") is not None else ""
        )
        # fwd_pe_5y_median column actually carries trailing P/E (yfinance
        # gap documented in preliminary_research_enrichment._research_to_row).
        ttm = (
            f", TTM {row['fwd_pe_5y_median']:.1f}x"
            if row.get("fwd_pe_5y_median") is not None else ""
        )
        val_parts.append(f"fwd P/E {fwd_pe:.1f}x{peer}{ttm}")
    if row.get("pb") is not None:
        val_parts.append(f"P/B {row['pb']:.1f}")
    if row.get("fcf_yield") is not None:
        val_parts.append(f"FCF yield {row['fcf_yield'] * 100:.1f}%")
    if row.get("peg") is not None:
        val_parts.append(f"PEG {row['peg']:.1f}")
    lines.append(f"- *Valuation*: {'; '.join(val_parts) if val_parts else '—'}")

    cats = row.get("catalysts") or []
    lines.append(f"- *Catalysts (3–6 mo)*: {'; '.join(cats) if cats else '—'}")
    return "\n".join(lines)


def render_digest(rows: Iterable[dict], ref_date: str, market: str,
                  extras: "dict | None" = None) -> str:
    """Render the full digest (frontmatter + body) for the given snapshot rows.

    `rows` is the output of lib.turso_db.query_snapshots_with_research — a
    list of merged daily_snapshots+enriched_snapshots+inflection_events
    rows. This function filters for flips on `ref_date` and renders only
    those (matches the screening_v2 "1-business-day window" semantics).

    `extras` (optional, signal-pro-program v2 display fields, 2026-06-12 —
    all keys optional; the digest renders identically minus the new lines
    when absent, so a failed extras fetch can never break the digest):
        signal_audit: dict from lib.turso_db.query_latest_signal_audit —
            drives the B5 trailing-hit-rate confidence line and the B12
            regime exception.
        shadow_rs: {ticker: rs_20d} from lib.turso_db.query_shadow_rs —
            B4 relative-strength metadata per flip.

    B12 (approved 2026-06-12): SELL flips are labeled "momentum cooling
    (informational)" — measured saved-loss 24-49% means they do not predict
    declines — and no longer make a digest `actionable` on their own unless
    the market regime is bearish (index < 200dma per signal_audit).
    """
    extras = extras or {}
    sig_audit = extras.get("signal_audit") or {}
    shadow_rs = extras.get("shadow_rs") or {}

    flips = [
        r for r in rows
        if r.get("flip_date") == ref_date and r.get("flip_from") is not None
    ]
    flips.sort(key=lambda r: (r.get("score") or 0), reverse=True)

    ok = sum(1 for r in flips if r.get("confidence_flag") == "RESEARCH_OK")
    partial = sum(1 for r in flips if r.get("confidence_flag") == "RESEARCH_PARTIAL")
    unavail = len(flips) - ok - partial
    n_buy = sum(1 for r in flips if r.get("flip_to") == "BUY")
    n_sell = len(flips) - n_buy
    bear = (sig_audit.get("regime") == "bear")
    # B12 actionability: BUY flips always actionable; SELL flips only in a
    # bear regime. Falls back to legacy any-flip semantics only in the
    # impossible case of flips that are neither BUY nor SELL.
    actionable = (n_buy > 0) or (n_sell > 0 and bear)
    generated_at = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")

    # ── YAML frontmatter (new keys are ADDITIVE — consumers grep existing
    #    keys positionally-independently) ──
    conf = sig_audit.get("buy_rel_hit_10d")
    frontmatter = (
        "---\n"
        f"ref_date: {ref_date}\n"
        f"market: {market}\n"
        f"flip_count: {len(flips)}\n"
        f"buy_flip_count: {n_buy}\n"
        f"sell_flip_count: {n_sell}\n"
        f"ok_count: {ok}\n"
        f"partial_count: {partial}\n"
        f"unavailable_count: {unavail}\n"
        f"actionable: {'true' if actionable else 'false'}\n"
        + (f"trailing_buy_rel_hit_10d: {conf:.3f}\n" if conf is not None else "")
        + (f"regime: {sig_audit['regime']}\n" if sig_audit.get("regime") else "")
        + f"generated_at: {generated_at}\n"
        "---\n\n"
    )

    # ── Body ──
    if not flips:
        body = (
            f"# Daily Screening — {ref_date}\n\n"
            f"_Generated {generated_at} by signal-pro-dashboard · market: {market}_\n\n"
            f"**No flips on {ref_date}.** Nothing actionable today.\n"
        )
        return frontmatter + body

    # B5 confidence line: trailing live hit rates from the weekly audit —
    # the calibration granularity the data supports (per-flip confidence
    # failed validation; see specs/signal-pro-program/05-phase4-verdict.md).
    conf_line = ""
    if sig_audit.get("buy_rel_hit_10d") is not None:
        conf_line = (
            f"_Signal confidence (trailing {sig_audit.get('window_days', 90)}d "
            f"live, vs index): BUY hit {sig_audit['buy_rel_hit_10d']:.0%} "
            f"(n={sig_audit.get('n_buy', '?')}) · SELL saved-loss "
            + (f"{sig_audit['sell_saved_10d']:.0%}"
               if sig_audit.get("sell_saved_10d") is not None else "—")
            + f" · regime: {sig_audit.get('regime') or '—'}_\n\n"
        )

    header = (
        f"# Daily Screening — {ref_date}\n\n"
        f"_Generated {generated_at} by signal-pro-dashboard · "
        f"market: {market} · flip window: 1 business day_\n\n"
        f"**{len(flips)} {market} flip(s)** on {ref_date} "
        f"({n_buy} BUY · {n_sell} momentum-cooling), sorted by score desc.\n\n"
        + conf_line +
        f"_Research coverage: {ok}/{len(flips)} OK · "
        f"{partial}/{len(flips)} partial · "
        f"{unavail}/{len(flips)} unavailable "
        f"(vendor: yfinance + Claude moat reads when ANTHROPIC_API_KEY is set)_\n\n"
        "---\n\n"
        "## Flips\n\n"
    )
    table_lines = [
        "| Ticker | Name | Flip | Date | Price | Mkt Cap | Strategy | Score |",
        "|---|---|---|---|---:|---:|---|---:|",
    ]
    for r in flips:
        ticker = r["ticker"]
        name = (r.get("company_name") or "")[:28]
        flip = f"{r.get('flip_from') or '?'} → {r.get('flip_to') or '?'}"
        fdate = r.get("flip_date") or "—"
        price = _fmt_price(r.get("close_price"), market)
        mcap = _fmt_mcap(r.get("market_cap"), market)
        strat = r.get("best_strategy") or "—"
        score = _fmt_num(r.get("score"), 1)
        table_lines.append(
            f"| **{ticker}** | {name} | {flip} | {fdate} | "
            f"{price} | {mcap} | {strat} | {score} |"
        )
    blocks = []
    for r in flips:
        ticker = r["ticker"]
        flip = f"{r.get('flip_from') or '?'} → {r.get('flip_to') or '?'}"
        # B12: SELL flips are momentum-exhaustion exits, not decline
        # predictors (measured saved-loss 24-49%) — label them as such.
        cooling = (" — momentum cooling (informational)"
                   if r.get("flip_to") == "SELL" else "")
        # B4: relative-strength metadata where the shadow pass computed it.
        rs = shadow_rs.get(ticker)
        rs_line = (f"\n- *RS vs index (20d)*: {rs:+.1%}"
                   if isinstance(rs, (int, float)) else "")
        blocks.append(f"\n#### {ticker} — {flip}{cooling}\n\n"
                      f"{render_research_block(r)}{rs_line}")
    body = header + "\n".join(table_lines) + "\n" + "\n".join(blocks) + "\n"

    # Persistence check (signal-pro-program B3, surfaced live 2026-06-13):
    # recent flips that ALREADY reversed within ~3 trading days as of
    # ref_date — validated noise (the measured 27% KR whipsaw), shown so the
    # human can DEPRIORITIZE them before spending Stage 2-4 research. Uses no
    # future data (every reversal is on/before ref_date). Display-only —
    # changes nothing about which flips are emitted or actionable.
    reversed_flips = extras.get("recent_reversed") or []
    if reversed_flips:
        rl = ["\n---\n", "## ⚠ Persistence check — recent reversals", "",
              f"_{len(reversed_flips)} recent {market} flip(s) reversed within "
              "~3 trading days (validated whipsaw noise) — deprioritize for "
              "Stage 2-4; the signal did not persist._", "",
              "| Ticker | Recent flip | Reversed |", "|---|---|---|"]
        for rv in reversed_flips:
            name = (rv.get("company_name") or "")[:22]
            tk = f"{rv['ticker']}" + (f" ({name})" if name else "")
            rl.append(f"| **{tk}** | {rv.get('from_signal') or '?'} → "
                      f"{rv.get('to_signal') or '?'} {rv.get('flip_date')} | "
                      f"{rv.get('reversal_date')} |")
        body = body + "\n".join(rl) + "\n"

    return frontmatter + body

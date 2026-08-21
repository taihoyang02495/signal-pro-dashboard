#!/usr/bin/env python3
"""
preliminary_research.py — screening_v2 research enrichment module.

Fetches per-ticker preliminary research (moat / growth driver / valuation /
catalysts) for use in `daily_screening.py`. See SPEC at
~/Documents/INVESTMENTS/SPEC_screening_v2_preliminary_research.md.

Vendor choice: **yfinance** (free, partial coverage). Vendor evaluation
matrix in `daily_screening.py` header. Trade-offs:
  - ✅ $0/day, no API key, no subscription
  - ✅ Forward P/E, P/B, PEG, FCF yield, market cap, sector all available
  - ⚠️ 5-yr forward-P/E history not exposed → use trailing P/E history as
        proxy and flag the substitution explicitly
  - ⚠️ Peer median computed from a hardcoded GICS-sector universe (~8
        tickers per sector) → cohort is fixed not sliced-on-demand
  - ⚠️ Yahoo scrape can rate-limit or break; failures degrade to
        RESEARCH_PARTIAL or RESEARCH_UNAVAILABLE — never abort digest

Moat reads via Anthropic Claude Sonnet 4.5 (claude-sonnet-4-5) with prompt
caching. ~$0.04/day for 15 tickers. Falls back to a hardcoded moat blurb
for current-portfolio tickers if the API call fails. (The header previously
said "Sonnet 4.7 / claude-sonnet-4-7", which is not a model that exists and
did not match the `model=` argument below; daily_screening.py's header had
the code's actual value all along. Note the path is dormant anyway —
ANTHROPIC_API_KEY is intentionally unset, so flips ship RESEARCH_PARTIAL.)

Caching: per-day JSON file at ~/Documents/INVESTMENTS/.research_cache/
YYYY-MM-DD.json. Same-day rerun = cache hit = zero API calls. Idempotent.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any

logger = logging.getLogger("preliminary_research")
if not logger.handlers:
    h = logging.StreamHandler(sys.stderr)
    h.setFormatter(logging.Formatter("[%(name)s] %(levelname)s: %(message)s"))
    logger.addHandler(h)
    logger.setLevel(logging.INFO)

# ── EDGAR material events (optional) ───────────────────────────────────
# yfinance only knows *scheduled* events (next earnings, next dividend). The
# unscheduled ones — an 8-K announcing a CEO exit, a material agreement, an
# impairment — are usually the actual reason a ticker flipped, so we fold in
# SEC EDGAR filings for US-routed tickers. Optional exactly like the anthropic
# import below: a missing module, a blocked network or an unset
# SEC_EDGAR_USER_AGENT degrades to yfinance-only catalysts, never an abort.
try:
    if str(Path(__file__).resolve().parents[1]) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from lib.edgar_catalysts import is_enabled as _edgar_enabled
    from lib.edgar_catalysts import is_us_ticker as _edgar_is_us
    from lib.edgar_catalysts import material_events as _edgar_material_events

    _EDGAR_AVAILABLE = True
except Exception as _ee:  # noqa: BLE001
    _EDGAR_AVAILABLE = False
    logger.info(f"EDGAR enrichment unavailable ({_ee}); catalysts stay yfinance-only")


# ── Cache ──────────────────────────────────────────────────────────────
CACHE_DIR = Path.home() / "Documents" / "INVESTMENTS" / ".research_cache"


def _cache_path(run_date_str: str) -> Path:
    return CACHE_DIR / f"{run_date_str}.json"


def _load_cache(run_date_str: str) -> dict:
    p = _cache_path(run_date_str)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError:
        logger.warning(f"corrupt cache {p}; ignoring")
        return {}


def _save_cache(run_date_str: str, data: dict) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    _cache_path(run_date_str).write_text(json.dumps(data, indent=2, default=str))


# ── Hardcoded peer cohorts (GICS-ish; ~8 names per sector) ─────────────
# yfinance's sector field is fairly stable; we map it to a fixed cohort and
# compute fwd-P/E median once per day. Tickers chosen to be liquid and
# index-representative within each sector (S&P 500 large caps).
PEER_COHORTS: dict[str, list[str]] = {
    "Technology": ["AAPL", "MSFT", "NVDA", "AVGO", "ORCL", "CRM", "ADBE", "CSCO"],
    "Communication Services": ["GOOGL", "META", "NFLX", "DIS", "CMCSA", "TMUS", "VZ", "T"],
    "Consumer Cyclical": ["AMZN", "TSLA", "HD", "MCD", "NKE", "LOW", "BKNG", "TJX"],
    "Consumer Defensive": ["WMT", "PG", "KO", "PEP", "COST", "MDLZ", "PM", "CL"],
    "Healthcare": ["LLY", "JNJ", "UNH", "ABBV", "MRK", "PFE", "TMO", "ABT"],
    "Financial Services": ["JPM", "V", "MA", "BAC", "WFC", "GS", "MS", "AXP"],
    "Industrials": ["CAT", "BA", "HON", "UNP", "GE", "RTX", "DE", "LMT"],
    "Energy": ["XOM", "CVX", "COP", "EOG", "SLB", "PSX", "MPC", "OXY"],
    "Basic Materials": ["LIN", "SHW", "FCX", "APD", "ECL", "NUE", "DOW", "DD"],
    "Real Estate": ["PLD", "AMT", "EQIX", "PSA", "CCI", "WELL", "SPG", "O"],
    "Utilities": ["NEE", "SO", "DUK", "SRE", "AEP", "D", "EXC", "XEL"],
}

# Hardcoded moat blurbs for current portfolio tickers — fallback if the
# Anthropic API is unreachable or no key is configured. Keep these terse;
# the LLM read is preferred when available.
HARDCODED_MOATS: dict[str, str] = {
    "MU": "Memory oligopoly (MU + Hynix + Samsung control >90% DRAM/NAND); high capex barrier. Cyclical, not durable.",
    "GOOG": "Search distribution + Android dominance; YouTube network effects; Cloud + AI infrastructure scale. Wide and durable.",
    "GOOGL": "Same as GOOG (voting share class).",
    "SNDK": "NAND flash; commoditized pricing, capacity discipline-dependent. No durable moat.",
    "LLY": "Drug patents (GLP-1 / Mounjaro / Zepbound); manufacturing scale-up barrier; brand. Time-bounded by patent cliff.",
    "PFE": "Drug pipeline + global distribution; brand + regulatory moat per drug. Mostly post-COVID-trough; pipeline-dependent.",
    "GRAB": "Network effects; >70% SE Asia ride-hail share; multi-product superapp lock-in. Durable but margin-thin.",
    "APP": "Mobile-ad demand-side platform + AppDiscovery; data flywheel from advertiser/publisher cohort. Narrow but real.",
}


# ── yfinance fundamentals fetch (best-effort, never raises) ────────────
def _yf_info(ticker: str, retries: int = 2) -> dict[str, Any]:
    """Fetch yfinance .info dict. Returns {} on failure."""
    try:
        import yfinance as yf
    except ImportError:
        logger.warning("yfinance not installed; research will be UNAVAILABLE")
        return {}

    for attempt in range(retries + 1):
        try:
            t = yf.Ticker(ticker)
            info = t.info  # may raise / return empty / be rate-limited
            if info and len(info) > 5:
                return info
            time.sleep(0.5 * (attempt + 1))
        except Exception as e:  # noqa: BLE001
            logger.warning(f"yfinance .info({ticker}) attempt {attempt + 1}: {e}")
            time.sleep(1.0 * (attempt + 1))
    return {}


def _yf_calendar(ticker: str) -> dict[str, Any]:
    """Fetch yfinance calendar (next earnings date). Returns {} on failure."""
    try:
        import yfinance as yf
    except ImportError:
        return {}

    try:
        t = yf.Ticker(ticker)
        cal = t.calendar
        if cal is None:
            return {}
        if hasattr(cal, "to_dict"):  # DataFrame
            return cal.to_dict()
        if isinstance(cal, dict):
            return cal
        return {}
    except Exception as e:  # noqa: BLE001
        logger.debug(f"yfinance .calendar({ticker}): {e}")
        return {}


def _format_earnings_date(cal: dict[str, Any]) -> str | None:
    """Extract next earnings date from yfinance calendar dict."""
    if not cal:
        return None
    candidates = []
    for key in ("Earnings Date", "earningsDate"):
        v = cal.get(key)
        if v is None:
            continue
        if isinstance(v, list) and v:
            candidates.extend(v)
        elif isinstance(v, dict):
            candidates.extend(v.values())
        else:
            candidates.append(v)
    today = datetime.now().date()
    for c in candidates:
        try:
            if hasattr(c, "date"):
                d = c.date()
            elif isinstance(c, str):
                d = datetime.fromisoformat(c[:10]).date()
            else:
                continue
            if today <= d <= today + timedelta(days=180):
                return d.isoformat()
        except Exception:  # noqa: BLE001
            continue
    return None


# ── Peer-median fwd P/E (cached for the run) ───────────────────────────
_peer_median_cache: dict[str, float] = {}


def _peer_median_fwd_pe(sector: str) -> float | None:
    """Compute median forward P/E across the hardcoded sector cohort.
    Cached in-process for the run."""
    if sector in _peer_median_cache:
        return _peer_median_cache[sector]

    cohort = PEER_COHORTS.get(sector)
    if not cohort:
        return None

    values: list[float] = []
    for peer in cohort:
        info = _yf_info(peer, retries=0)
        fwd = info.get("forwardPE")
        if isinstance(fwd, (int, float)) and 0 < fwd < 200:
            values.append(float(fwd))

    result = median(values) if len(values) >= 3 else None
    _peer_median_cache[sector] = result
    return result


# ── Moat read via Anthropic Claude (Sonnet 4.7 with prompt cache) ──────
_anthropic_client = None
_anthropic_unavailable_reason: str | None = None


def _anthropic_available() -> bool:
    global _anthropic_client, _anthropic_unavailable_reason
    if _anthropic_client is not None:
        return True
    if _anthropic_unavailable_reason is not None:
        return False
    try:
        import anthropic
    except ImportError:
        _anthropic_unavailable_reason = "anthropic SDK not installed"
        return False
    if not os.environ.get("ANTHROPIC_API_KEY"):
        _anthropic_unavailable_reason = "ANTHROPIC_API_KEY not set"
        return False
    try:
        _anthropic_client = anthropic.Anthropic()
        return True
    except Exception as e:  # noqa: BLE001
        _anthropic_unavailable_reason = f"client init failed: {e}"
        return False


_MOAT_SYSTEM = """You are an investment research assistant generating preliminary moat reads for a daily signal-screening digest.

Your job: produce a 1-2 sentence abstract moat description for a given ticker. Identify the durable competitive advantage (or note its absence). Examples of good answers:
- "Network effects; >70% SE Asia ride-hail share." (GRAB)
- "Memory oligopoly with Hynix and Samsung; cyclical not durable." (MU)
- "Drug patents and manufacturing scale-up barrier; time-bounded by patent cliff." (LLY)
- "No clear moat; commodity NAND pricing." (SNDK)

Rules:
- 1-2 sentences only. Plain prose. No bullets, no preamble.
- State the moat type AND its durability. Mention if there's no moat.
- Do not editorialize on price, valuation, or investment merit.
- Use the company name and sector context the user provides.
"""


def _moat_via_llm(ticker: str, company_name: str, sector: str) -> str | None:
    """Generate a 1-2 sentence moat read via Claude. Returns None on any failure."""
    if not _anthropic_available():
        return None

    try:
        msg = _anthropic_client.messages.create(
            model="claude-sonnet-4-5",
            max_tokens=150,
            system=[
                {
                    "type": "text",
                    "text": _MOAT_SYSTEM,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[
                {
                    "role": "user",
                    "content": (
                        f"Ticker: {ticker}\n"
                        f"Company: {company_name or 'Unknown'}\n"
                        f"Sector: {sector or 'Unknown'}\n\n"
                        "Write the 1-2 sentence moat read."
                    ),
                }
            ],
        )
        text = "".join(
            b.text for b in msg.content if hasattr(b, "text")
        ).strip()
        return text if text else None
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Anthropic moat call failed for {ticker}: {e}")
        return None


# ── Public API ─────────────────────────────────────────────────────────
def fetch_research(
    ticker: str,
    run_date_str: str,
    company_name_hint: str | None = None,
) -> dict[str, Any]:
    """Return a research dict for one ticker.

    Schema:
    {
        "ticker": "MU",
        "confidence": "RESEARCH_OK" | "RESEARCH_PARTIAL" | "RESEARCH_UNAVAILABLE",
        "moat": str | None,
        "growth_driver": str | None,
        "valuation": {
            "fwd_pe": float | None,
            "peer_pe_median": float | None,
            "trailing_pe": float | None,    # used as proxy for "5yr median" - flagged
            "pb": float | None,
            "fcf_yield": float | None,      # FCF / market_cap
            "peg": float | None,
        },
        "catalysts": [str, ...],
        "missing_fields": [str, ...],   # field names that came back None
        "sector": str | None,
    }
    """
    cache = _load_cache(run_date_str)
    if ticker in cache:
        logger.info(f"[{ticker}] cache hit")
        return cache[ticker]

    out: dict[str, Any] = {
        "ticker": ticker,
        "confidence": "RESEARCH_UNAVAILABLE",
        "moat": None,
        "growth_driver": None,
        "valuation": {
            "fwd_pe": None,
            "peer_pe_median": None,
            "trailing_pe": None,
            "pb": None,
            "fcf_yield": None,
            "peg": None,
        },
        "catalysts": [],
        "missing_fields": [],
        "sector": None,
    }

    info = _yf_info(ticker)
    if not info:
        # All fundamentals failed — try moat-only via LLM fallback / hardcoded.
        moat = HARDCODED_MOATS.get(ticker) or _moat_via_llm(
            ticker, company_name_hint or "", ""
        )
        if moat:
            out["moat"] = moat
            out["confidence"] = "RESEARCH_PARTIAL"
        cache[ticker] = out
        _save_cache(run_date_str, cache)
        return out

    sector = info.get("sector")
    out["sector"] = sector
    company_name = info.get("longName") or info.get("shortName") or company_name_hint

    # Valuation block
    val = out["valuation"]
    val["fwd_pe"] = _safe_float(info.get("forwardPE"))
    val["trailing_pe"] = _safe_float(info.get("trailingPE"))
    val["pb"] = _safe_float(info.get("priceToBook"))
    val["peg"] = _safe_float(info.get("trailingPegRatio") or info.get("pegRatio"))

    # FCF yield = free cash flow / market cap (TTM proxy).
    fcf = _safe_float(info.get("freeCashflow"))
    mcap = _safe_float(info.get("marketCap"))
    if fcf is not None and mcap and mcap > 0:
        val["fcf_yield"] = fcf / mcap

    if sector:
        val["peer_pe_median"] = _peer_median_fwd_pe(sector)

    # Growth driver — yfinance has revenueGrowth and earningsGrowth as
    # numeric proxies. Build a one-line narrative.
    rg = _safe_float(info.get("revenueGrowth"))
    eg = _safe_float(info.get("earningsGrowth"))
    if rg is not None or eg is not None:
        parts = []
        if rg is not None:
            parts.append(f"revenue growth {rg * 100:+.1f}% YoY")
        if eg is not None:
            parts.append(f"earnings growth {eg * 100:+.1f}% YoY")
        out["growth_driver"] = "; ".join(parts).capitalize()
    else:
        out["missing_fields"].append("growth_driver")

    # Catalysts
    cat = _yf_calendar(ticker)
    next_earn = _format_earnings_date(cat)
    if next_earn:
        out["catalysts"].append(f"next earnings {next_earn}")
    # yfinance .info has dividendDate, exDividendDate as additional events
    div_date = info.get("dividendDate")
    if div_date:
        try:
            d = datetime.fromtimestamp(int(div_date)).date()
            today = datetime.now().date()
            if today <= d <= today + timedelta(days=180):
                out["catalysts"].append(f"dividend {d.isoformat()}")
        except Exception:  # noqa: BLE001
            pass

    # EDGAR material events (US-routed tickers only — no KR/TW coverage).
    # Appended after the scheduled yfinance events so the forward-looking
    # catalysts stay first in the rendered line.
    if _EDGAR_AVAILABLE and _edgar_is_us(ticker) and _edgar_enabled():
        out["catalysts"].extend(_edgar_material_events(ticker))

    if not out["catalysts"]:
        out["missing_fields"].append("catalysts")

    # Moat — LLM-preferred, hardcoded fallback for portfolio tickers
    moat = _moat_via_llm(ticker, company_name or ticker, sector or "")
    if not moat:
        moat = HARDCODED_MOATS.get(ticker)
    if moat:
        out["moat"] = moat
    else:
        out["missing_fields"].append("moat")

    # Confidence flag
    have_fwd_pe = val["fwd_pe"] is not None
    have_moat = bool(out["moat"])
    have_growth = bool(out["growth_driver"])
    have_catalyst = bool(out["catalysts"])
    score = sum([have_fwd_pe, have_moat, have_growth, have_catalyst])
    if score == 4 and not out["missing_fields"]:
        out["confidence"] = "RESEARCH_OK"
    elif score >= 2:
        out["confidence"] = "RESEARCH_PARTIAL"
    else:
        out["confidence"] = "RESEARCH_UNAVAILABLE"

    cache[ticker] = out
    _save_cache(run_date_str, cache)
    return out


# ── Render helpers ─────────────────────────────────────────────────────
def render_block(research: dict[str, Any]) -> str:
    """Render one ticker's research block as markdown lines (joined with \\n)."""
    if research["confidence"] == "RESEARCH_UNAVAILABLE":
        return "**Preliminary research**: RESEARCH_UNAVAILABLE — manual research required"

    lines = [f"**Preliminary research** ({research['confidence']})", ""]

    moat = research.get("moat") or "—"
    lines.append(f"- *Moat*: {moat}")

    growth = research.get("growth_driver") or "—"
    lines.append(f"- *Growth driver*: {growth}")

    val = research["valuation"]
    val_parts = []
    if val.get("fwd_pe") is not None:
        peer = (
            f" (peers {val['peer_pe_median']:.1f}x)"
            if val.get("peer_pe_median") is not None
            else ""
        )
        ttm = (
            f", TTM {val['trailing_pe']:.1f}x"
            if val.get("trailing_pe") is not None
            else ""
        )
        val_parts.append(f"fwd P/E {val['fwd_pe']:.1f}x{peer}{ttm}")
    if val.get("pb") is not None:
        val_parts.append(f"P/B {val['pb']:.1f}")
    if val.get("fcf_yield") is not None:
        val_parts.append(f"FCF yield {val['fcf_yield'] * 100:.1f}%")
    if val.get("peg") is not None:
        val_parts.append(f"PEG {val['peg']:.1f}")
    val_line = "; ".join(val_parts) if val_parts else "—"
    lines.append(f"- *Valuation*: {val_line}")

    cats = research.get("catalysts") or []
    cat_line = "; ".join(cats) if cats else "—"
    lines.append(f"- *Catalysts / recent filings*: {cat_line}")

    return "\n".join(lines)


def _safe_float(v) -> float | None:
    """Coerce yfinance's possibly-None / NaN / string fields to float-or-None."""
    if v is None:
        return None
    try:
        f = float(v)
        if f != f or f == float("inf") or f == float("-inf"):
            return None
        return f
    except (TypeError, ValueError):
        return None


# ── CLI for ad-hoc testing ─────────────────────────────────────────────
def _cli():
    import argparse

    p = argparse.ArgumentParser(description="Test preliminary_research for one ticker.")
    p.add_argument("ticker")
    p.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    args = p.parse_args()

    r = fetch_research(args.ticker, args.date)
    print(json.dumps(r, indent=2, default=str))
    print("\n--- rendered ---\n")
    print(render_block(r))


if __name__ == "__main__":
    _cli()

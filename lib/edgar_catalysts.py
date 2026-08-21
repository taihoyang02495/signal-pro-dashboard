#!/usr/bin/env python3
"""
edgar_catalysts.py — SEC EDGAR material-event catalysts for the research block.

Closes the long-standing "catalyst enrichment = yfinance only; EDGAR 8-K parser
is a future upgrade" open item (SHARED_CONTEXT.md → Enrichment posture).

What it adds: yfinance only knows *scheduled* events (next earnings date, next
dividend). It has no idea a company just filed an 8-K announcing a CEO
departure, a material agreement, or a restructuring — which is very often the
actual reason a ticker flipped today. This module reads those filings straight
from SEC EDGAR and turns them into one-line catalyst strings.

Vendor choice: **SEC EDGAR submissions API** (`data.sec.gov`) — free, no key,
no subscription, officially supported. We deliberately do NOT parse filing
documents: the submissions JSON already exposes an `items` array carrying the
8-K item codes (e.g. "2.02,9.01"), which is exactly the signal we want. That
keeps this a metadata read, not an HTML scrape, so there is nothing to break
when EDGAR reformats a document.

Design constraints inherited from preliminary_research.py:
  - **stdlib only** (urllib) — no new pin in requirements.txt, no Vercel
    Lambda bundle growth.
  - **fail-soft, always** — every entry point returns [] on any error. A dead
    EDGAR, a rate-limit, a proxy hiccup or an unknown ticker must never abort
    a digest. This mirrors the yfinance posture in preliminary_research.py.
  - **US only** — EDGAR has no KR/TW coverage. Routing follows the rule in
    SHARED_CONTEXT.md: .KS/.KQ → KR, .TW/.TWO → TW, everything else → US.
    US-listed foreign private issuers (ADRs such as TSM) file 6-K rather than
    8-K, so both forms are accepted.

Identification: the SEC requires a declaring User-Agent on every request and
rate-limits to 10 req/s. We read the UA from `SEC_EDGAR_USER_AGENT` and, when
it is unset, **disable the module entirely** rather than invent a contact
string — an undeclared crawler is what gets an IP blocked. Set it to something
like "TY Research ty@example.com" in the Action secrets / launchd plist.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("edgar_catalysts")
if not logger.handlers:
    _h = logging.StreamHandler(sys.stderr)
    _h.setFormatter(logging.Formatter("[%(name)s] %(levelname)s: %(message)s"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)

TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"

# Forms that carry unscheduled material events. 8-K = domestic issuer,
# 6-K = foreign private issuer (ADRs); /A = amendment to either.
MATERIAL_FORMS = {"8-K", "8-K/A", "6-K", "6-K/A"}

DEFAULT_LOOKBACK_DAYS = 30
DEFAULT_LIMIT = 3

# SEC allows 10 req/s. We stay an order of magnitude under it — enrichment
# touches a handful of tickers a day, so there is no reason to run hot.
_MIN_REQUEST_INTERVAL_S = 0.2

# Ticker→CIK is a ~1MB download that changes only when a company lists or
# renames, so it is cached on disk next to the research cache.
CACHE_DIR = Path.home() / "Documents" / "INVESTMENTS" / ".research_cache"
_TICKER_MAP_CACHE = CACHE_DIR / "edgar_company_tickers.json"
_TICKER_MAP_TTL_DAYS = 7

# 8-K item codes → short human labels. Source: SEC Form 8-K, General
# Instructions. Only the codes a screening reader actually cares about are
# spelled out; anything else degrades to a bare "item N.NN" rather than being
# dropped, so a new/unknown code still surfaces as a signal.
ITEM_LABELS = {
    "1.01": "material agreement entered",
    "1.02": "material agreement terminated",
    "1.03": "bankruptcy or receivership",
    "1.05": "material cybersecurity incident",
    "2.01": "completed acquisition or disposition",
    "2.02": "results of operations",
    "2.03": "material direct financial obligation",
    "2.04": "triggering event accelerating an obligation",
    "2.05": "costs of exit or disposal",
    "2.06": "material impairment",
    "3.01": "delisting or listing-rule failure",
    "3.02": "unregistered equity sale",
    "3.03": "material modification to security holder rights",
    "4.01": "auditor changed",
    "4.02": "prior financials no longer reliable",
    "5.01": "change in control",
    "5.02": "director/officer departure or appointment",
    "5.03": "fiscal year or bylaw change",
    "5.07": "shareholder vote results",
    "7.01": "Reg FD disclosure",
    "8.01": "other material event",
}

# Item 9.01 is "Financial Statements and Exhibits" — it rides along on most
# 8-Ks as boilerplate and carries no information on its own, so it is dropped
# unless it is the *only* item on the filing.
_BOILERPLATE_ITEMS = {"9.01"}

_KR_SUFFIXES = (".KS", ".KQ")
_TW_SUFFIXES = (".TW", ".TWO")

_rate_lock = threading.Lock()
_last_request_at = 0.0


# ── Routing ────────────────────────────────────────────────────────────
def is_us_ticker(ticker: str) -> bool:
    """True when a ticker routes to the US market (and so may have EDGAR data).

    Mirrors the routing rule recorded in SHARED_CONTEXT.md: .KS/.KQ → KR,
    .TW/.TWO → TW, everything else (including ADRs like TSM) → US.
    """
    t = (ticker or "").strip().upper()
    if not t:
        return False
    return not t.endswith(_KR_SUFFIXES + _TW_SUFFIXES)


def user_agent() -> str | None:
    """The declared SEC User-Agent, or None when the module is disabled.

    Returning None is the documented "off" switch: no contact string, no
    requests. We never fabricate one — an undeclared crawler gets blocked.
    """
    ua = (os.environ.get("SEC_EDGAR_USER_AGENT") or "").strip()
    return ua or None


def is_enabled() -> bool:
    return user_agent() is not None


# ── HTTP ───────────────────────────────────────────────────────────────
def _throttle() -> None:
    """Space requests out so we stay far under the SEC's 10 req/s ceiling."""
    global _last_request_at
    with _rate_lock:
        delta = time.monotonic() - _last_request_at
        if delta < _MIN_REQUEST_INTERVAL_S:
            time.sleep(_MIN_REQUEST_INTERVAL_S - delta)
        _last_request_at = time.monotonic()


def _get_json(url: str, timeout: float = 10.0) -> Any | None:
    """GET a JSON document from SEC, or None on any failure.

    urllib picks up HTTPS_PROXY from the environment via its default
    ProxyHandler, which is what the CI/agent proxy needs.
    """
    ua = user_agent()
    if not ua:
        return None
    _throttle()
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": ua,
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                import gzip

                raw = gzip.decompress(raw)
            return json.loads(raw.decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, OSError,
            ValueError, json.JSONDecodeError) as e:
        logger.warning(f"EDGAR fetch failed for {url}: {e}")
        return None


# ── Ticker → CIK ───────────────────────────────────────────────────────
def _load_ticker_map_cache() -> dict[str, int] | None:
    p = _TICKER_MAP_CACHE
    try:
        if not p.exists():
            return None
        age = time.time() - p.stat().st_mtime
        if age > _TICKER_MAP_TTL_DAYS * 86400:
            return None
        return {k: int(v) for k, v in json.loads(p.read_text()).items()}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"EDGAR ticker-map cache unreadable: {e}")
        return None


def _save_ticker_map_cache(mapping: dict[str, int]) -> None:
    try:
        _TICKER_MAP_CACHE.parent.mkdir(parents=True, exist_ok=True)
        _TICKER_MAP_CACHE.write_text(json.dumps(mapping))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"EDGAR ticker-map cache unwritable: {e}")


def _parse_ticker_map(payload: Any) -> dict[str, int]:
    """company_tickers.json is {"0": {"cik_str": 320193, "ticker": "AAPL", ...}}."""
    out: dict[str, int] = {}
    if not isinstance(payload, dict):
        return out
    for row in payload.values():
        if not isinstance(row, dict):
            continue
        tkr = row.get("ticker")
        cik = row.get("cik_str")
        if not tkr or cik is None:
            continue
        try:
            out[str(tkr).strip().upper()] = int(cik)
        except (TypeError, ValueError):
            continue
    return out


def cik_for_ticker(ticker: str, *, fetch: Callable[[str], Any] | None = None) -> int | None:
    """Resolve a ticker to its SEC CIK, or None if EDGAR doesn't list it."""
    t = (ticker or "").strip().upper()
    if not t:
        return None
    mapping = _load_ticker_map_cache()
    if mapping is None:
        payload = (fetch or _get_json)(TICKER_MAP_URL)
        if payload is None:
            return None
        mapping = _parse_ticker_map(payload)
        if mapping:
            _save_ticker_map_cache(mapping)
    return mapping.get(t)


# ── Filing → catalyst string ───────────────────────────────────────────
def _label_items(items_field: str, form: str) -> str:
    """Turn an 8-K `items` field ("2.02,9.01") into a readable clause.

    9.01 (exhibits) is boilerplate on most filings, so it is dropped unless
    nothing else is present. Unknown codes are kept as "item N.NN" so a newly
    introduced code still shows up instead of vanishing.
    """
    codes = [c.strip() for c in (items_field or "").split(",") if c.strip()]
    # EDGAR sometimes writes the full "Item 2.02" prose rather than the bare
    # code; normalise both shapes to the code.
    norm: list[str] = []
    for c in codes:
        c = c.replace("Item", "").strip()
        c = c.split(":")[0].strip()
        if c and c not in norm:
            norm.append(c)
    meaningful = [c for c in norm if c not in _BOILERPLATE_ITEMS]
    use = meaningful or norm
    if not use:
        # A 6-K carries no item codes at all — the form itself is the signal.
        return "foreign issuer material report" if form.startswith("6-K") else "material event"
    return "; ".join(f"{ITEM_LABELS[c]} ({c})" if c in ITEM_LABELS else f"item {c}"
                     for c in use)


def _recent_slice(payload: Any) -> list[dict[str, str]]:
    """Flatten `filings.recent`'s parallel arrays into per-filing dicts."""
    try:
        recent = payload["filings"]["recent"]
    except (TypeError, KeyError):
        return []
    forms = recent.get("form") or []
    dates = recent.get("filingDate") or []
    items = recent.get("items") or []
    n = min(len(forms), len(dates))
    out = []
    for i in range(n):
        out.append({
            "form": str(forms[i] or ""),
            "filingDate": str(dates[i] or ""),
            "items": str(items[i] or "") if i < len(items) else "",
        })
    return out


def material_events(
    ticker: str,
    *,
    as_of: date | None = None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    limit: int = DEFAULT_LIMIT,
    fetch: Callable[[str], Any] | None = None,
) -> list[str]:
    """Recent 8-K/6-K material events for `ticker` as catalyst strings.

    Returns e.g. ["8-K 2026-08-14: results of operations (2.02)"], newest
    first, capped at `limit`. Returns [] for non-US tickers, when the module
    is disabled (no SEC_EDGAR_USER_AGENT), or on ANY fetch/parse failure —
    this never raises.

    `fetch` is injectable so the regression test runs with no network.
    """
    try:
        if not is_us_ticker(ticker):
            return []
        getter = fetch or _get_json
        if fetch is None and not is_enabled():
            return []
        cik = cik_for_ticker(ticker, fetch=getter)
        if cik is None:
            return []
        payload = getter(SUBMISSIONS_URL.format(cik=cik))
        if payload is None:
            return []

        today = as_of or datetime.now().date()
        floor = today - timedelta(days=lookback_days)
        out: list[str] = []
        for f in _recent_slice(payload):
            if f["form"] not in MATERIAL_FORMS:
                continue
            try:
                filed = date.fromisoformat(f["filingDate"])
            except ValueError:
                continue
            # Guard against a future-dated row as well as a stale one.
            if filed < floor or filed > today:
                continue
            out.append(f"{f['form']} {filed.isoformat()}: {_label_items(f['items'], f['form'])}")
            if len(out) >= limit:
                break
        return out
    except Exception as e:  # noqa: BLE001 — fail-soft is the contract
        logger.warning(f"EDGAR material_events failed for {ticker}: {e}")
        return []


# ── CLI for ad-hoc testing ─────────────────────────────────────────────
def _cli() -> int:
    import argparse

    p = argparse.ArgumentParser(description="Show recent EDGAR material events for a ticker.")
    p.add_argument("ticker")
    p.add_argument("--lookback-days", type=int, default=DEFAULT_LOOKBACK_DAYS)
    p.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    args = p.parse_args()

    if not is_enabled():
        print("SEC_EDGAR_USER_AGENT is unset — EDGAR enrichment is disabled.", file=sys.stderr)
        print('Set it e.g. export SEC_EDGAR_USER_AGENT="Your Name you@example.com"', file=sys.stderr)
        return 2
    events = material_events(args.ticker, lookback_days=args.lookback_days, limit=args.limit)
    if not events:
        print(f"[{args.ticker}] no material events in the last {args.lookback_days}d")
        return 0
    for e in events:
        print(f"- {e}")
    return 0


if __name__ == "__main__":
    sys.exit(_cli())

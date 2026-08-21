"""
Regression test for lib/edgar_catalysts.py — the SEC EDGAR material-event
catalyst source added to the research block (closes the "catalyst enrichment =
yfinance only; EDGAR 8-K parser is a future upgrade" open item).

Deterministic and NETWORK-FREE: every test injects a fake `fetch` callable, so
this never touches data.sec.gov. Runnable as
`python tests/test_edgar_catalysts.py` or under pytest.

Guards the contract the digest depends on:
  - US-only routing (.KS/.KQ → KR, .TW/.TWO → TW are skipped; ADRs are not),
  - 8-K item codes → readable labels, 9.01 boilerplate suppressed,
  - unknown item codes survive rather than vanishing,
  - lookback window + newest-first + limit,
  - non-material forms ignored,
  - fail-soft: a dead fetch, a malformed payload or a raising fetch all
    return [] instead of propagating,
  - the module is OFF when SEC_EDGAR_USER_AGENT is unset.
"""

import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import edgar_catalysts as ec  # noqa: E402

TODAY = date(2026, 8, 21)


def _ticker_map_payload():
    """Shape of https://www.sec.gov/files/company_tickers.json."""
    return {
        "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
        "1": {"cik_str": 723125, "ticker": "MU", "title": "MICRON TECHNOLOGY INC"},
        "2": {"cik_str": 1046179, "ticker": "TSM", "title": "TAIWAN SEMICONDUCTOR"},
        "3": "not-a-dict",  # tolerated junk row
    }


def _submissions_payload(rows):
    """Shape of https://data.sec.gov/submissions/CIK##########.json."""
    return {
        "cik": "0000723125",
        "filings": {
            "recent": {
                "form": [r[0] for r in rows],
                "filingDate": [r[1] for r in rows],
                "items": [r[2] for r in rows],
            }
        },
    }


def _fetcher(submissions_rows, *, tickers=None):
    """Fake _get_json: serves the ticker map and one submissions doc."""
    calls = []

    def fetch(url):
        calls.append(url)
        if url == ec.TICKER_MAP_URL:
            return tickers if tickers is not None else _ticker_map_payload()
        return _submissions_payload(submissions_rows)

    fetch.calls = calls
    return fetch


def _isolate_ticker_cache(tmpdir):
    """Point the on-disk CIK cache at a temp file — never the user's Drive."""
    ec._TICKER_MAP_CACHE = Path(tmpdir) / "edgar_company_tickers.json"


# ── Routing ────────────────────────────────────────────────────────────
def test_us_routing_matches_shared_context_rule():
    assert ec.is_us_ticker("MU")
    assert ec.is_us_ticker("TSM"), "ADRs route to US per the SHARED_CONTEXT rule"
    assert ec.is_us_ticker("brk-b"), "case/format insensitive"
    assert not ec.is_us_ticker("005930.KS")
    assert not ec.is_us_ticker("263750.KQ")
    assert not ec.is_us_ticker("2317.TW")
    assert not ec.is_us_ticker("6488.TWO")
    assert not ec.is_us_ticker("")
    print("  ✓ test_us_routing_matches_shared_context_rule")


def test_non_us_ticker_never_calls_edgar():
    fetch = _fetcher([("8-K", "2026-08-20", "2.02")])
    assert ec.material_events("005930.KS", as_of=TODAY, fetch=fetch) == []
    assert fetch.calls == [], "KR ticker must not generate an EDGAR request"
    print("  ✓ test_non_us_ticker_never_calls_edgar")


# ── Item labelling ─────────────────────────────────────────────────────
def test_item_codes_render_as_labels():
    assert ec._label_items("2.02", "8-K") == "results of operations (2.02)"
    assert ec._label_items("5.02", "8-K") == "director/officer departure or appointment (5.02)"
    print("  ✓ test_item_codes_render_as_labels")


def test_exhibit_boilerplate_dropped_unless_alone():
    # 9.01 rides along on most 8-Ks and carries no information.
    assert ec._label_items("2.02,9.01", "8-K") == "results of operations (2.02)"
    # ...but if it is all we have, surface it rather than rendering nothing.
    assert ec._label_items("9.01", "8-K") == "item 9.01"
    print("  ✓ test_exhibit_boilerplate_dropped_unless_alone")


def test_unknown_item_code_survives():
    out = ec._label_items("2.02,1.99", "8-K")
    assert "item 1.99" in out, "a new SEC code must not be silently dropped"
    print("  ✓ test_unknown_item_code_survives")


def test_item_prose_form_normalised():
    # EDGAR sometimes writes "Item 2.02" rather than the bare code.
    assert ec._label_items("Item 2.02", "8-K") == "results of operations (2.02)"
    print("  ✓ test_item_prose_form_normalised")


def test_six_k_without_items_is_labelled():
    # Foreign private issuers file 6-K, which carries no item codes at all.
    assert ec._label_items("", "6-K") == "foreign issuer material report"
    print("  ✓ test_six_k_without_items_is_labelled")


# ── material_events ────────────────────────────────────────────────────
def test_recent_filings_newest_first_within_lookback():
    with tempfile.TemporaryDirectory() as td:
        _isolate_ticker_cache(td)
        fetch = _fetcher([
            ("8-K", "2026-08-19", "2.02,9.01"),
            ("10-Q", "2026-08-18", ""),           # not a material-event form
            ("8-K", "2026-08-05", "5.02"),
            ("8-K", "2026-01-04", "1.01"),         # outside the 30d lookback
        ])
        out = ec.material_events("MU", as_of=TODAY, fetch=fetch)
        assert out == [
            "8-K 2026-08-19: results of operations (2.02)",
            "8-K 2026-08-05: director/officer departure or appointment (5.02)",
        ], out
    print("  ✓ test_recent_filings_newest_first_within_lookback")


def test_limit_caps_the_list():
    with tempfile.TemporaryDirectory() as td:
        _isolate_ticker_cache(td)
        fetch = _fetcher([
            ("8-K", "2026-08-19", "2.02"),
            ("8-K", "2026-08-18", "8.01"),
            ("8-K", "2026-08-17", "7.01"),
            ("8-K", "2026-08-16", "1.01"),
        ])
        out = ec.material_events("MU", as_of=TODAY, limit=2, fetch=fetch)
        assert len(out) == 2, out
        assert out[0].startswith("8-K 2026-08-19")
    print("  ✓ test_limit_caps_the_list")


def test_future_dated_and_malformed_rows_skipped():
    with tempfile.TemporaryDirectory() as td:
        _isolate_ticker_cache(td)
        fetch = _fetcher([
            ("8-K", "2026-12-01", "2.02"),   # future — clock skew guard
            ("8-K", "not-a-date", "2.02"),   # unparseable
            ("8-K", "2026-08-20", "8.01"),
        ])
        out = ec.material_events("MU", as_of=TODAY, fetch=fetch)
        assert out == ["8-K 2026-08-20: other material event (8.01)"], out
    print("  ✓ test_future_dated_and_malformed_rows_skipped")


def test_unlisted_ticker_returns_empty():
    with tempfile.TemporaryDirectory() as td:
        _isolate_ticker_cache(td)
        fetch = _fetcher([("8-K", "2026-08-20", "2.02")])
        assert ec.material_events("NOTREAL", as_of=TODAY, fetch=fetch) == []
    print("  ✓ test_unlisted_ticker_returns_empty")


# ── Fail-soft contract ─────────────────────────────────────────────────
def test_dead_fetch_returns_empty_not_raise():
    with tempfile.TemporaryDirectory() as td:
        _isolate_ticker_cache(td)
        assert ec.material_events("MU", as_of=TODAY, fetch=lambda _u: None) == []
    print("  ✓ test_dead_fetch_returns_empty_not_raise")


def test_raising_fetch_returns_empty_not_raise():
    with tempfile.TemporaryDirectory() as td:
        _isolate_ticker_cache(td)

        def boom(_url):
            raise RuntimeError("EDGAR is down")

        assert ec.material_events("MU", as_of=TODAY, fetch=boom) == []
    print("  ✓ test_raising_fetch_returns_empty_not_raise")


def test_malformed_submissions_payload_returns_empty():
    with tempfile.TemporaryDirectory() as td:
        _isolate_ticker_cache(td)

        def fetch(url):
            if url == ec.TICKER_MAP_URL:
                return _ticker_map_payload()
            return {"filings": "unexpected-shape"}

        assert ec.material_events("MU", as_of=TODAY, fetch=fetch) == []
    print("  ✓ test_malformed_submissions_payload_returns_empty")


# ── Enablement + cache ─────────────────────────────────────────────────
def test_disabled_without_user_agent():
    saved = os.environ.pop("SEC_EDGAR_USER_AGENT", None)
    try:
        assert ec.user_agent() is None
        assert not ec.is_enabled()
        # No injected fetch + no UA → module stays off, no request attempted.
        assert ec.material_events("MU", as_of=TODAY) == []
        os.environ["SEC_EDGAR_USER_AGENT"] = "TY Research ty@example.com"
        assert ec.is_enabled()
    finally:
        os.environ.pop("SEC_EDGAR_USER_AGENT", None)
        if saved is not None:
            os.environ["SEC_EDGAR_USER_AGENT"] = saved
    print("  ✓ test_disabled_without_user_agent")


def test_ticker_map_cache_round_trips():
    with tempfile.TemporaryDirectory() as td:
        _isolate_ticker_cache(td)
        fetch = _fetcher([("8-K", "2026-08-20", "2.02")])
        assert ec.cik_for_ticker("MU", fetch=fetch) == 723125
        first = len(fetch.calls)
        # Second resolve must be served from disk, not refetched.
        assert ec.cik_for_ticker("AAPL", fetch=fetch) == 320193
        assert len(fetch.calls) == first, "ticker map should be cached on disk"
        assert json.loads(ec._TICKER_MAP_CACHE.read_text())["TSM"] == 1046179
    print("  ✓ test_ticker_map_cache_round_trips")


def main():
    test_us_routing_matches_shared_context_rule()
    test_non_us_ticker_never_calls_edgar()
    test_item_codes_render_as_labels()
    test_exhibit_boilerplate_dropped_unless_alone()
    test_unknown_item_code_survives()
    test_item_prose_form_normalised()
    test_six_k_without_items_is_labelled()
    test_recent_filings_newest_first_within_lookback()
    test_limit_caps_the_list()
    test_future_dated_and_malformed_rows_skipped()
    test_unlisted_ticker_returns_empty()
    test_dead_fetch_returns_empty_not_raise()
    test_raising_fetch_returns_empty_not_raise()
    test_malformed_submissions_payload_returns_empty()
    test_disabled_without_user_agent()
    test_ticker_map_cache_round_trips()
    print("ALL EDGAR CATALYST TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

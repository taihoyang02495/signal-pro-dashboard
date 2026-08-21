"""
Regression test for lib/flips_history.py — the mechanical `flips_<REF>.md`
generator behind the zero-latency flip trigger
(MESSAGE_to_code_flip_presenter_trigger.md, mechanism (a)).

The strong guarantee here is a ROUND TRIP: the fixtures are rendered by the
real producers — lib.digest_renderer.render_digest (cloud digest / staging
proposal) and the same shared stats block the local 0700 proposal emits — then
parsed back. So if a renderer's format ever drifts, this test fails rather than
the fetch-path silently producing em-dashes in production.

Deterministic, no network. Runnable as `python tests/test_flips_history.py` or
under pytest.

Guards:
  - Block A / Block B carry the 16-column default format, Fit never surfaced,
  - cooling (SELL) flips render "—" across the BUY-only stats,
  - values survive the round trip (score, confidence, hit 5/10/20d, n/total n,
    median alpha, Rev/EPS YoY, fwd P/E, peers P/E),
  - the local multi-table feed (one table per bucket, no frontmatter) parses,
  - malformed / empty input degrades instead of raising.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib.digest_renderer import render_digest  # noqa: E402
from lib.flips_history import (  # noqa: E402
    parse_flip_feed, render_flips_history, render_research_log_entries)

REF = "2026-08-20"


def _cell(h, n, m):
    return {"n": n["10d"], "nh": n, "hit": h, "median": m, "mean": m}


def _model():
    """Synthetic signal_confidence row, same shape weekly_audit writes."""
    return {
        "market_base": 0.50, "n_buy": 312,
        "family_json": json.dumps({"volmom": [0.59, 88]}),
        "strategy_json": json.dumps({"S11": [0.61, 47]}),
        "return_json": json.dumps({
            "horizons": ["5d", "10d", "20d"],
            "market_avg": _cell({"5d": 0.51, "10d": 0.50, "20d": 0.49},
                                {"5d": 300, "10d": 312, "20d": 250},
                                {"5d": 0.001, "10d": 0.002, "20d": 0.003}),
            "family": {"volmom": _cell({"5d": 0.57, "10d": 0.59, "20d": 0.55},
                                       {"5d": 85, "10d": 88, "20d": 80},
                                       {"5d": 0.008, "10d": 0.011, "20d": 0.014})},
            "strategy": {"S11": _cell({"5d": 0.60, "10d": 0.63, "20d": 0.58},
                                      {"5d": 45, "10d": 47, "20d": 41},
                                      {"5d": 0.010, "10d": 0.017, "20d": 0.020})},
        }),
    }


def _rows():
    """Two flips: one BUY with full enrichment, one momentum-cooling SELL."""
    return [
        {
            "ticker": "MU", "company_name": "Micron Technology",
            "flip_date": REF, "flip_from": "HOLD", "flip_to": "BUY",
            "close_price": 1012.40, "market_cap": 1_130_000_000_000,
            "best_strategy": "S11 VolManaged Mom", "score": 128.3,
            "confidence_flag": "RESEARCH_OK",
            "moat": "Memory oligopoly.", 
            "growth_driver": "Revenue growth +21.3% YoY; earnings growth +45.0% YoY",
            "fwd_pe": 12.3, "peer_pe_median": 18.4, "fwd_pe_5y_median": 9.1,
            "catalysts": ["next earnings 2026-09-24",
                          "8-K 2026-08-19: results of operations (2.02)"],
        },
        {
            "ticker": "INTC", "company_name": "Intel Corp",
            "flip_date": REF, "flip_from": "BUY", "flip_to": "SELL",
            "close_price": 31.05, "market_cap": 134_000_000_000,
            "best_strategy": "S11 VolManaged Mom", "score": 44.0,
            "confidence_flag": "RESEARCH_PARTIAL",
            "growth_driver": "Revenue growth -3.2% YoY",
        },
        {
            # SELL -> BUY: the word SELL appears on the LEFT of the arrow, but
            # this is a BUY flip and the most actionable kind there is. The
            # original fixture set had only BUY->SELL and HOLD->BUY, which is
            # why the substring-matching bug in _is_cooling survived the suite
            # and was caught by live data instead (JPM, 2026-08-19).
            "ticker": "JPM", "company_name": "JPMorgan Chase",
            "flip_date": REF, "flip_from": "SELL", "flip_to": "BUY",
            "close_price": 357.26, "market_cap": 964_500_000_000,
            "best_strategy": "S11 VolManaged Mom", "score": 152.6,
            "confidence_flag": "RESEARCH_PARTIAL",
            "growth_driver": "Revenue growth +30.4% YoY; earnings growth +46.9% YoY",
            "fwd_pe": 14.3, "peer_pe_median": 15.0,
        },
    ]


def _digest():
    return render_digest(_rows(), REF, "US",
                         extras={"signal_confidence": _model()})


# ── Round trip ─────────────────────────────────────────────────────────
def test_parses_ref_date_and_market():
    feed = parse_flip_feed(_digest())
    assert feed["ref_date"] == REF, feed["ref_date"]
    assert feed["market"] == "US"
    # render_digest sorts by score desc: JPM 152.6 > MU 128.3 > INTC 44.0.
    assert [f["ticker"] for f in feed["flips"]] == ["JPM", "MU", "INTC"], feed["flips"]
    print("  ✓ test_parses_ref_date_and_market")


def test_block_a_carries_the_signal_columns():
    md = render_flips_history(parse_flip_feed(_digest()))
    assert "| Ticker | Company | Signal | Date | Price | Mkt Cap | Family | Strategy | Score | Confidence |" in md
    mu = [ln for ln in md.splitlines() if ln.startswith("| **MU**")][0]
    assert "Micron Technology" in mu
    assert "HOLD → BUY ▲" in mu, mu
    assert "$1,012.40" in mu, mu
    assert "$1.1T" in mu, mu
    assert "128.3" in mu, mu
    assert "volmom" in mu, mu
    assert "S11 VolManaged Mom" in mu, mu
    print("  ✓ test_block_a_carries_the_signal_columns")


def _block_b_row(md, ticker):
    """The ticker's row from Block B (Block A also has %-bearing cells)."""
    tail = md.split("## Block B")[1]
    return [ln for ln in tail.splitlines() if ln.startswith(f"| **{ticker}**")][0]


def test_block_b_round_trips_the_stats():
    md = render_flips_history(parse_flip_feed(_digest()))
    assert "| Ticker | Hit 5d | Hit 10d | Hit 20d | n / total n | Median α10d | Rev/EPS YoY | Fwd P/E | Peers Fwd P/E |" in md
    mu = _block_b_row(md, "MU")
    # Strategy-level S11 is the most specific level with data → headline stats.
    assert "60%" in mu and "63%" in mu and "58%" in mu, mu   # hit 5/10/20d
    assert "47 / 312" in mu, mu                              # n / total n
    assert "+1.7%" in mu, mu                                 # median alpha 10d
    assert "+21.3% / +45.0%" in mu, mu                       # Rev/EPS YoY
    assert "12.3x" in mu and "18.4x" in mu, mu               # fwd P/E, peers
    print("  ✓ test_block_b_round_trips_the_stats")


def test_confidence_round_trips():
    md = render_flips_history(parse_flip_feed(_digest()))
    mu_a = [ln for ln in md.splitlines() if ln.startswith("| **MU**")][0]
    # EB composite: strategy S11 (0.61, n=47) shrunk through family volmom
    # (0.59, n=88) toward the market base 0.50, K=12 → 60%.
    assert mu_a.rstrip().endswith("60% |"), mu_a
    print("  ✓ test_confidence_round_trips")


def test_cooling_flip_is_dashed_not_fabricated():
    feed = parse_flip_feed(_digest())
    intc = [f for f in feed["flips"] if f["ticker"] == "INTC"][0]
    assert intc["cooling"] is True
    md = render_flips_history(feed)
    block_a = [ln for ln in md.split("## Block B")[0].splitlines()
               if ln.startswith("| **INTC**")][0]
    block_b = _block_b_row(md, "INTC")
    # The five BUY-only cells (hit 5/10/20d, sample, median alpha) must be
    # em-dashes — never a number borrowed from the BUY population.
    cells = [c.strip() for c in block_b.strip().strip("|").split("|")]
    assert cells[1:6] == ["—"] * 5, cells
    assert "▼" in block_a, block_a
    print("  ✓ test_cooling_flip_is_dashed_not_fabricated")


def test_sell_to_buy_is_not_cooling():
    """Regression: "SELL -> BUY" is a BUY flip, not momentum cooling.

    _is_cooling used to substring-match SELL across the whole flip string, so
    a SELL->BUY read as cooling and every BUY-only stat got dashed out —
    silently hiding the numbers on the most actionable flips. Found on live
    data (JPM 2026-08-19), not by the original suite, whose fixtures never
    put SELL on the left of the arrow.
    """
    feed = parse_flip_feed(_digest())
    jpm = [f for f in feed["flips"] if f["ticker"] == "JPM"][0]
    assert jpm["cooling"] is False, "SELL -> BUY must not be classified as cooling"

    md = render_flips_history(feed)
    block_a = [ln for ln in md.split("## Block B")[0].splitlines()
               if ln.startswith("| **JPM**")][0]
    assert "▲" in block_a and "▼" not in block_a, block_a
    assert block_a.rstrip().endswith("60% |"), "confidence must survive, not be dashed"

    # The BUY-only stats must be real numbers, not em-dashes.
    cells = [c.strip() for c in _block_b_row(md, "JPM").strip().strip("|").split("|")]
    assert cells[1:6] != ["—"] * 5, cells
    assert "47 / 312" in cells[4], cells
    assert "+30.4% / +46.9%" in cells[6], cells
    print("  ✓ test_sell_to_buy_is_not_cooling")


def test_buy_count_in_header_is_right():
    """The header tally must count SELL -> BUY on the BUY side."""
    md = render_flips_history(parse_flip_feed(_digest()))
    assert "2 BUY▲ / 1 cooling▼" in md, md.splitlines()[2]
    print("  ✓ test_buy_count_in_header_is_right")


def test_fit_is_never_surfaced():
    md = render_flips_history(parse_flip_feed(_digest()))
    tables = md.split("_hit = forward alpha")[0]
    assert "Fit" not in tables, tables
    assert "Fit is intentionally omitted" in md, "the omission stays documented"
    print("  ✓ test_fit_is_never_surfaced")


def test_score_display_cap_survives():
    rows = _rows()
    rows[0]["score"] = 126824.0  # the observed KR/TW in-sample blow-up
    feed = parse_flip_feed(render_digest(rows, REF, "US",
                                         extras={"signal_confidence": _model()}))
    md = render_flips_history(feed)
    assert "500+" in md, md
    assert "126824" not in md, md
    print("  ✓ test_score_display_cap_survives")


# ── Local (0700 proposal) feed shape ───────────────────────────────────
def test_local_multi_table_feed_without_frontmatter():
    """The local digest emits one table per bucket and no YAML frontmatter."""
    local = f"""# Daily Screening — {REF}

_Generated 2026-08-21 07:00 by signal-pro-dashboard · market: US_

## Your positions

| Ticker | Name | Flip | Date | Price | Mkt Cap | Strategy | Score |
|---|---|---|---|---:|---:|---|---:|
| **MU** | Micron Technology | HOLD → BUY | {REF} | $1012.40 | $1.13T | S11 VolManaged Mom | 128.3 |

## New names to consider

| Ticker | Name | Flip | Date | Price | Mkt Cap | Strategy | Score |
|---|---|---|---|---:|---:|---|---:|
| **AMD** | Advanced Micro Devices | HOLD → BUY | {REF} | $210.11 | $340.0B | S1 EMA Cross+ADX | 88.0 |
"""
    feed = parse_flip_feed(local)
    assert feed["ref_date"] == REF
    assert [f["ticker"] for f in feed["flips"]] == ["MU", "AMD"], feed["flips"]
    md = render_flips_history(feed)
    assert "Advanced Micro Devices" in md
    assert "$340.0B" in md
    print("  ✓ test_local_multi_table_feed_without_frontmatter")


# ── Degradation ────────────────────────────────────────────────────────
def test_no_flip_day_renders_an_explicit_empty_file():
    feed = parse_flip_feed(render_digest([], REF, "US",
                                         extras={"signal_confidence": _model()}))
    assert feed["flips"] == []
    md = render_flips_history(feed)
    assert f"**No flips on {REF}.**" in md, md
    assert render_research_log_entries(feed) == ""
    print("  ✓ test_no_flip_day_renders_an_explicit_empty_file")


def test_garbage_input_does_not_raise():
    for junk in ["", "not markdown at all", "---\nbroken", "| | |\n|-|-|"]:
        feed = parse_flip_feed(junk)
        render_flips_history(feed)
        render_research_log_entries(feed)
    print("  ✓ test_garbage_input_does_not_raise")


def test_research_log_entries_are_signal_only():
    log = render_research_log_entries(parse_flip_feed(_digest()))
    assert "**MU**" in log and "**INTC**" in log
    assert "[INFORMATIONAL]" in log, "cooling flips must be marked per B12"
    assert "Memory oligopoly" not in log, "no fundamental analysis in the log"
    assert "hit10d 63%" in log, log
    print("  ✓ test_research_log_entries_are_signal_only")


def main():
    test_parses_ref_date_and_market()
    test_block_a_carries_the_signal_columns()
    test_block_b_round_trips_the_stats()
    test_confidence_round_trips()
    test_cooling_flip_is_dashed_not_fabricated()
    test_sell_to_buy_is_not_cooling()
    test_buy_count_in_header_is_right()
    test_fit_is_never_surfaced()
    test_score_display_cap_survives()
    test_local_multi_table_feed_without_frontmatter()
    test_no_flip_day_renders_an_explicit_empty_file()
    test_garbage_input_does_not_raise()
    test_research_log_entries_are_signal_only()
    print("ALL FLIPS-HISTORY TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

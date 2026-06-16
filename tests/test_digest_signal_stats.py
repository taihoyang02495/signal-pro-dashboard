"""
Regression test for the per-flip "Signal stats" block in lib/digest_renderer.py
(MESSAGE_to_code_flip_stats_columns, 2026-06-14). Deterministic, no network —
runnable as `python tests/test_digest_signal_stats.py` or under pytest.

Guards the contract Cowork parses:
  - composite Confidence == the dashboard's compositeConf EB blend (strat→fam→mkt, K=12),
  - hit 5/10/20d + median 10d alpha read from the right return_json keys,
  - n / total_n labelling, alpha benchmark per market (^GSPC/^KS11/^TWII),
  - SELL → "computed for BUY signals only", no model → CONFIDENCE_UNAVAILABLE,
  - backward compatibility: with no signal_confidence key, the digest is the
    original 8-column table with NO stats block (Path-G fallback unaffected),
  - Fit is never surfaced.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib.digest_renderer import (  # noqa: E402
    compute_flip_stats, parse_signal_confidence, render_digest,
    render_signal_stats_block)


def _cell(h, n, m):
    """A return_json level cell: per-horizon hit, count, median (=mean here)."""
    return {"n": n["10d"], "nh": n, "hit": h, "median": m, "mean": m}


def _model():
    """Synthetic per-market signal_confidence row (weekly_audit output shape)."""
    return {
        "market_base": 0.50, "n_buy": 312,
        "family_json": json.dumps({"volmom": [0.59, 88], "meanrev": [0.47, 65]}),
        "strategy_json": json.dumps({"S11": [0.61, 47], "S1": [0.52, 80]}),
        "return_json": json.dumps({
            "horizons": ["5d", "10d", "20d"],
            "market_avg": _cell({"5d": 0.51, "10d": 0.50, "20d": 0.49},
                                {"5d": 300, "10d": 312, "20d": 250},
                                {"5d": 0.005, "10d": 0.004, "20d": 0.002}),
            "family": {
                "volmom": _cell({"5d": 0.56, "10d": 0.59, "20d": 0.54},
                                {"5d": 80, "10d": 88, "20d": 70},
                                {"5d": 0.012, "10d": 0.015, "20d": 0.011}),
                "meanrev": _cell({"5d": 0.48, "10d": 0.47, "20d": 0.46},
                                 {"5d": 60, "10d": 65, "20d": 50},
                                 {"5d": -0.004, "10d": -0.006, "20d": -0.003})},
            "strategy": {
                "S11": _cell({"5d": 0.58, "10d": 0.61, "20d": 0.55},
                             {"5d": 44, "10d": 47, "20d": 38},
                             {"5d": 0.016, "10d": 0.018, "20d": 0.013})},
        }),
        "rs_hi_hit": 0.55, "rs_lo_hit": 0.45,
    }


def _row(ticker, to_sig, strat, score, frm="SELL"):
    return {"ticker": ticker, "flip_date": "2026-06-12", "flip_from": frm,
            "flip_to": to_sig, "best_strategy": strat, "score": score,
            "close_price": 180.0, "market_cap": 2.5e12, "company_name": "Test Co",
            "confidence_flag": "RESEARCH_OK", "moat": "wide",
            "growth_driver": "AI", "fwd_pe": 28.0, "catalysts": ["earnings"]}


def test_composite_matches_dashboard_formula():
    conf = parse_signal_confidence(_model())
    st = compute_flip_stats(_row("NVDA", "BUY", "S11 VolManaged Mom", 176.8),
                            conf, "US")
    # Reproduce compositeConf by hand: fam_shrunk then strat_shrunk, K=12.
    fam = (88 * 0.59 + 12 * 0.50) / (88 + 12)
    comp = (47 * 0.61 + 12 * fam) / (47 + 12)
    assert abs(st["composite"] - comp) < 1e-9, st["composite"]
    assert st["status"] == "CONFIDENCE_OK"
    assert st["fam"] == "volmom" and st["sn"] == "S11"
    print("  ✓ test_composite_matches_dashboard_formula")


def test_block_has_horizons_n_alpha_and_benchmark():
    conf = parse_signal_confidence(_model())
    st = compute_flip_stats(_row("NVDA", "BUY", "S11 VolManaged Mom", 176.8),
                            conf, "US")
    b = render_signal_stats_block(st, "US")
    # 5/10/20d hit, the strategy n/total_n, median alpha vs the US index.
    assert "5d 58% · 10d 61% · 20d 55%" in b, b
    assert "n 47 / total n 312" in b, b
    assert "+1.8% (vs ^GSPC)" in b, b
    assert "Signal strength (score)*: 176.8" in b
    # Family-context line present when headline is strategy-level.
    assert "Family (volmom) context" in b, b
    # No bare 4d anywhere; the disclaimer states 5d.
    assert "4d" not in b.replace("(5d, not 4d)", "")
    # Fit value must never be surfaced — only the explicit omission note.
    assert "intentionally omitted" in b
    print("  ✓ test_block_has_horizons_n_alpha_and_benchmark")


def test_benchmark_per_market():
    conf = parse_signal_confidence(_model())
    for mkt, bench in (("US", "^GSPC"), ("KR", "^KS11"), ("TW", "^TWII")):
        st = compute_flip_stats(_row("X", "BUY", "S11 VolManaged Mom", 1.0),
                                conf, mkt)
        assert st["bench"] == bench
        assert bench in render_signal_stats_block(st, mkt)
    print("  ✓ test_benchmark_per_market")


def test_partial_when_strategy_thin():
    """Strategy absent from strategy_json → PARTIAL, composite falls to family."""
    conf = parse_signal_confidence(_model())
    st = compute_flip_stats(_row("AMD", "BUY", "S5 WillR+StochRSI", 120.3),
                            conf, "US")
    assert st["status"] == "CONFIDENCE_PARTIAL"
    fam = (65 * 0.47 + 12 * 0.50) / (65 + 12)  # meanrev shrunk to base
    assert abs(st["composite"] - fam) < 1e-9, st["composite"]
    b = render_signal_stats_block(st, "US")
    assert "family meanrev" in b and "strategy S5" not in b
    print("  ✓ test_partial_when_strategy_thin")


def test_base_fallback_matches_dashboard():
    """market_base None + audit buy_rel_hit_10d present → base prior falls back to
    the audit hit (mirrors compositeConf `cm.market_base ?? d.buy_rel_hit_10d`),
    so it is PARTIAL/usable, not UNAVAILABLE."""
    m = _model()
    m["market_base"] = None              # model has no market base
    m["strategy_json"] = json.dumps({})  # and no strategy cell for this flip
    m["family_json"] = json.dumps({})    # and no family cell
    conf = parse_signal_confidence(m)
    row = _row("X", "BUY", "S11 VolManaged Mom", 1.0)
    # Without fallback → UNAVAILABLE.
    assert compute_flip_stats(row, conf, "US")["status"] == "CONFIDENCE_UNAVAILABLE"
    # With the audit fallback (0.44) → base prior = 0.44, composite = 0.44.
    st = compute_flip_stats(row, conf, "US", base_fallback=0.44)
    assert st["status"] == "CONFIDENCE_PARTIAL"
    assert abs(st["composite"] - 0.44) < 1e-9, st["composite"]
    # And render_digest threads signal_audit's buy_rel_hit_10d through.
    out = render_digest([row], ref_date="2026-06-12", market="US",
                        extras={"signal_audit": {"buy_rel_hit_10d": 0.44},
                                "signal_confidence": m})
    assert "CONFIDENCE_PARTIAL" in out and "44%" in out
    print("  ✓ test_base_fallback_matches_dashboard")


def test_score_display_bounded():
    """Engine score is capped for DISPLAY at 500 — KR/TW small-cap backtests
    blow up the in-sample-CAGR term (observed 126,824); the raw score is
    unchanged but the block must not show a misleading value."""
    conf = parse_signal_confidence(_model())
    normal = compute_flip_stats(_row("X", "BUY", "S11 VolManaged Mom", 176.8), conf, "US")
    assert "Signal strength (score)*: 176.8" in render_signal_stats_block(normal, "US")
    blow = compute_flip_stats(_row("Y", "BUY", "S11 VolManaged Mom", 126824.3), conf, "TW")
    b = render_signal_stats_block(blow, "TW")
    assert "126824" not in b and "500+" in b, b
    print("  ✓ test_score_display_bounded")


def test_sell_is_buy_only_note():
    conf = parse_signal_confidence(_model())
    st = compute_flip_stats(_row("INTC", "SELL", "S1 EMA Cross+ADX", 90.1, frm="BUY"),
                            conf, "US")
    assert st["status"] == "MOMENTUM_COOLING"
    b = render_signal_stats_block(st, "US")
    assert "computed for BUY signals only" in b
    assert "momentum-cooling" in b
    print("  ✓ test_sell_is_buy_only_note")


def test_no_model_is_explicit_unavailable_never_blank():
    st = compute_flip_stats(_row("NVDA", "BUY", "S11 VolManaged Mom", 176.8),
                            None, "US")
    assert st["status"] == "CONFIDENCE_UNAVAILABLE"
    b = render_signal_stats_block(st, "US")
    assert "CONFIDENCE_UNAVAILABLE" in b
    assert "n/a" in b  # never a blank cell
    print("  ✓ test_no_model_is_explicit_unavailable_never_blank")


def test_backward_compatible_fallback_no_key():
    """No signal_confidence key (Path-G fallback) → original 8-col table, no block."""
    rows = [_row("NVDA", "BUY", "S11 VolManaged Mom", 176.8)]
    out = render_digest(rows, ref_date="2026-06-12", market="US",
                        extras={"signal_audit": {}})
    hdr = [l for l in out.splitlines() if l.startswith("| Ticker")][0]
    assert hdr.count("|") == 9, hdr            # 8 columns → 9 pipes
    assert "Family |" not in hdr and "Conf |" not in hdr
    assert "Signal stats" not in out
    print("  ✓ test_backward_compatible_fallback_no_key")


def test_canonical_path_adds_family_conf_columns():
    rows = [_row("NVDA", "BUY", "S11 VolManaged Mom", 176.8)]
    out = render_digest(rows, ref_date="2026-06-12", market="US",
                        extras={"signal_audit": {}, "signal_confidence": _model()})
    hdr = [l for l in out.splitlines() if l.startswith("| Ticker")][0]
    assert "Family |" in hdr and "Conf |" in hdr
    assert "**Signal stats** (CONFIDENCE_OK)" in out
    print("  ✓ test_canonical_path_adds_family_conf_columns")


def main():
    test_composite_matches_dashboard_formula()
    test_block_has_horizons_n_alpha_and_benchmark()
    test_benchmark_per_market()
    test_partial_when_strategy_thin()
    test_base_fallback_matches_dashboard()
    test_score_display_bounded()
    test_sell_is_buy_only_note()
    test_no_model_is_explicit_unavailable_never_blank()
    test_backward_compatible_fallback_no_key()
    test_canonical_path_adds_family_conf_columns()
    print("ALL DIGEST SIGNAL-STATS TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

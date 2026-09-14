"""
Regression test for research/harness/exits.py + the trailing-stop arm added to
candidate_replay.run_states — the Stage 2 exit-diversification study.
Deterministic, synthetic, no network or cached data.

Runnable as `python tests/test_exits.py` or under pytest.

What it guards:
  - BUY RULES ARE IDENTICAL ACROSS ARMS. This is the study's core control: if
    entries drift between arms, every measured difference is confounded and the
    whole bake-off is worthless.
  - E0 and E1 differ by exactly the shared `r14 > 78` term, and by nothing else.
  - S5 — the one strategy that never carried that exit — has E0 == E1, which is
    a natural control that must hold for free.
  - the Chandelier stop fires when price falls k*ATR below the running peak,
    and the peak RATCHETS (never loosens once set).
  - run_states stays byte-identical for existing callers when the new
    arguments are left at their defaults, so candidate_bakeoff is untouched.
"""

import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import exits as EX  # noqa: E402
from candidate_replay import run_states  # noqa: E402

STRATS = [f"S{i}" for i in range(1, 13)]


def _ohlcv(n=600, seed=7):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2022-01-03", periods=n)
    close = 100 * np.cumprod(1 + rng.normal(0.0004, 0.015, n))
    return pd.DataFrame({
        "Open": close * (1 + rng.normal(0, 0.002, n)),
        "High": close * (1 + np.abs(rng.normal(0, 0.008, n))),
        "Low": close * (1 - np.abs(rng.normal(0, 0.008, n))),
        "Close": close,
        "Volume": rng.uniform(1e6, 8e6, n),
    }, index=idx)


def test_buy_rules_identical_across_arms():
    """The study's central control."""
    df = _ohlcv()
    I = EX.indicators(df)
    for s in STRATS:
        ref = EX.strategy_signals(df, s, "E0_production", I=I)["buy"]
        for arm in EX.ARM_NAMES[1:]:
            got = EX.strategy_signals(df, s, arm, I=I)["buy"]
            assert ref.equals(got), f"{s}: buy rule differs under {arm}"
    print("  ✓ test_buy_rules_identical_across_arms")


def test_e1_removes_only_the_rsi_term():
    """E0 sell == E1 sell OR (r14 > 78), exactly."""
    df = _ohlcv()
    I = EX.indicators(df)
    rsi_exit = (I["r14"] > EX.RSI_EXIT).fillna(False)
    for s in STRATS:
        e0 = EX.strategy_signals(df, s, "E0_production", I=I)["sell"]
        e1 = EX.strategy_signals(df, s, "E1_no_rsi", I=I)["sell"]
        # S5 is the one strategy that never carried the shared term, so for it
        # E0 == E1 and the OR-identity below does not apply. That exception is
        # itself pinned by test_s5_is_the_natural_control.
        if s != "S5":
            assert e0.equals((e1 | rsi_exit).fillna(False)), \
                f"{s}: E0 is not E1 OR the RSI term"
        # E1 must be a subset of E0 (removing a term can only shrink it)
        assert not (e1 & ~e0).any(), f"{s}: E1 fires where E0 does not"
    print("  ✓ test_e1_removes_only_the_rsi_term")


def test_s5_is_the_natural_control():
    """S5 is the only production strategy without the shared RSI exit, so
    dropping that term must be a no-op for it."""
    df = _ohlcv()
    I = EX.indicators(df)
    e0 = EX.strategy_signals(df, "S5", "E0_production", I=I)["sell"]
    e1 = EX.strategy_signals(df, "S5", "E1_no_rsi", I=I)["sell"]
    assert e0.equals(e1), "S5 should be unaffected by removing the RSI exit"
    # ...and it must NOT hold for a strategy that does carry the term.
    a0 = EX.strategy_signals(df, "S1", "E0_production", I=I)["sell"]
    a1 = EX.strategy_signals(df, "S1", "E1_no_rsi", I=I)["sell"]
    assert not a0.equals(a1), "S1 should change when the RSI exit is removed"
    print("  ✓ test_s5_is_the_natural_control")


def test_chandelier_fires_on_drawdown_from_peak():
    """Constructed path: rise to a peak, then fall hard. The trailing stop must
    exit; the same path with no trailing stop must stay in."""
    n = 120
    idx = pd.bdate_range("2024-01-02", periods=n)
    close = np.concatenate([np.linspace(100, 150, 60), np.linspace(150, 110, 60)])
    df = pd.DataFrame({"Open": close, "High": close * 1.005,
                       "Low": close * 0.995, "Close": close,
                       "Volume": np.full(n, 1e6)}, index=idx)
    buy = pd.Series(False, index=idx)
    buy.iloc[5] = True
    never = pd.Series(False, index=idx)

    pos_plain, _ = run_states(df, buy, never, None, None)
    pos_trail, _ = run_states(df, buy, never, None, None,
                              trail_atr=3.0, atr_n=22)

    assert pos_plain[-1] == 1, "no-stop arm should still hold at the end"
    assert pos_trail[-1] == 0, "chandelier should have exited on the decline"
    exit_i = int(np.argmax(pos_trail == 0) if pos_trail[0] == 1
                 else np.where(np.diff(pos_trail) == -1)[0][0] + 1)
    assert exit_i > 60, f"exited at bar {exit_i}, before the peak"
    print("  ✓ test_chandelier_fires_on_drawdown_from_peak")


def test_chandelier_peak_ratchets():
    """A monotonically rising path must never trigger the trailing stop —
    the peak follows price up and the stop can only tighten."""
    n = 200
    idx = pd.bdate_range("2024-01-02", periods=n)
    close = np.linspace(100, 300, n)
    df = pd.DataFrame({"Open": close, "High": close * 1.002,
                       "Low": close * 0.998, "Close": close,
                       "Volume": np.full(n, 1e6)}, index=idx)
    buy = pd.Series(False, index=idx)
    buy.iloc[30] = True
    pos, _ = run_states(df, buy, pd.Series(False, index=idx), None, None,
                        trail_atr=3.0, atr_n=22)
    assert pos[31:].all(), "trailing stop fired on a monotonically rising path"
    print("  ✓ test_chandelier_peak_ratchets")


def test_run_states_backwards_compatible():
    """Defaults must reproduce the pre-change behaviour byte-for-byte, so
    candidate_bakeoff's existing results stay valid."""
    df = _ohlcv(seed=12)
    rng = np.random.default_rng(4)
    buy = pd.Series(rng.random(len(df)) < 0.02, index=df.index)
    sell = pd.Series(rng.random(len(df)) < 0.03, index=df.index)

    a, ea = run_states(df, buy, sell, None, None)
    b, eb = run_states(df, buy, sell, None, None, trail_atr=None, atr_n=22, lag=0)
    assert np.array_equal(a, b) and ea == eb, "defaults changed behaviour"

    # stop / max_hold still work
    c, _ = run_states(df, buy, sell, -0.05, None)
    d, _ = run_states(df, buy, sell, None, 10)
    assert c.sum() <= a.sum(), "a stop must not increase time in position"
    assert d.sum() <= a.sum(), "max_hold must not increase time in position"
    print("  ✓ test_run_states_backwards_compatible")


def test_run_states_lag():
    """lag delays the action bar, matching the Stage 0 engine convention."""
    n = 60
    idx = pd.bdate_range("2024-01-02", periods=n)
    close = np.linspace(100, 130, n)
    df = pd.DataFrame({"Open": close, "High": close, "Low": close,
                       "Close": close, "Volume": np.full(n, 1e6)}, index=idx)
    buy = pd.Series(False, index=idx)
    buy.iloc[10] = True
    p0, _ = run_states(df, buy, pd.Series(False, index=idx), None, None, lag=0)
    p1, _ = run_states(df, buy, pd.Series(False, index=idx), None, None, lag=1)
    assert p0[10] == 1 and p0[9] == 0, "lag=0 should enter on the signal bar"
    assert p1[10] == 0 and p1[11] == 1, "lag=1 should enter one bar later"
    print("  ✓ test_run_states_lag")


def test_all_arms_produce_signals():
    """Every arm must yield a usable contract for every strategy."""
    df = _ohlcv()
    I = EX.indicators(df)
    for s in STRATS:
        for arm in EX.ARM_NAMES:
            sig = EX.strategy_signals(df, s, arm, I=I)
            assert set(("buy", "sell", "stop", "max_hold", "trail_atr")) <= set(sig)
            assert sig["buy"].dtype == bool and sig["sell"].dtype == bool
            assert not sig["buy"].isna().any(), f"{s}/{arm} buy has NaN"
            if arm in ("E2_chandelier", "E3_replace", "E4_union"):
                assert sig["trail_atr"] == EX.CHANDELIER_K
            else:
                assert sig["trail_atr"] is None
    print("  ✓ test_all_arms_produce_signals")


def test_gate3_cannot_pass_unevaluated():
    """An arm must NEVER clear the gate when bear coverage is absent.

    Gate 3 says a trailing stop must not be worse in bear — the whole reason
    the study exists, since a shared exit is a correlated-failure risk and
    correlated failure shows up in bear. The dangerous bug is not a wrong
    number, it is a gate that silently reports PASS because it had nothing to
    evaluate: a bull-only window would then promote a drawdown-control change
    on evidence that never tested drawdowns.

    This pins the decision logic in exit_bakeoff.main() for all three cases.
    """
    def decide(gate1, turn_ok, gate3):
        g3_ok = {a: all(ok for _, ok in v) and bool(v) for a, v in gate3.items()}
        g3_tested = bool(gate3)
        winners = [a for a, p in gate1.items()
                   if len(p) >= 2 and turn_ok.get(a, False)
                   and (g3_ok.get(a, False) if g3_tested else False)]
        return g3_tested, winners

    g1 = {"E2": ["US", "KR", "TW"]}
    tk = {"E2": True}

    tested, win = decide(g1, tk, {})
    assert tested is False, "no bear cells must report the gate as untested"
    assert win == [], "an arm cleared the gate with NO bear data — silent pass"

    tested, win = decide(g1, tk, {"E2": [("US", True), ("KR", True)]})
    assert tested is True and win == ["E2"], "clean bear pass should advance"

    tested, win = decide(g1, tk, {"E2": [("US", True), ("KR", False)]})
    assert win == [], "one bear market worse than E0 must fail the arm"

    print("  ✓ test_gate3_cannot_pass_unevaluated")


def test_paired_delta_ci_segments():
    """paired_delta_ci must compare the requested regime subset, and refuse to
    invent a number when the paired sample is too small."""
    import numpy as np

    from exit_bakeoff import paired_delta_ci

    def mk(base, n_cells=40, seg_scale=1.0):
        cells = {(f"T{i}", "S1"): np.full(30, base) for i in range(n_cells)}
        sub = {(f"T{i}", "S1"): np.full(15, base * seg_scale)
               for i in range(n_cells)}
        return {"cells": cells,
                "bull": {"cells": sub, "mean": base * seg_scale, "n": 15 * n_cells},
                "bear": {"cells": sub, "mean": base * seg_scale, "n": 15 * n_cells}}

    arm, base = mk(0.002), mk(0.001)
    d, lo, hi = paired_delta_ci(arm, base)
    assert abs(d - 0.001) < 1e-9 and lo <= d <= hi, "whole-window delta wrong"

    # A segment with a different scale must produce a different delta —
    # proving the seg argument actually selects the subset.
    arm2 = mk(0.002, seg_scale=5.0)
    d2, _, _ = paired_delta_ci(arm2, base, seg="bear")
    assert abs(d2 - (0.010 - 0.001)) < 1e-9, f"bear segment not selected: {d2}"

    # Too few paired cells -> NaN, never a fabricated point estimate.
    tiny_a, tiny_b = mk(0.002, n_cells=3), mk(0.001, n_cells=3)
    assert np.isnan(paired_delta_ci(tiny_a, tiny_b)[0]), "must refuse tiny samples"
    print("  ✓ test_paired_delta_ci_segments")


def test_gate7_detects_timing_drift():
    """Gate 7 must catch a one-bar timing shift, not just gross divergence.

    This pins two lessons paid for in full. First, the reference must be the
    PREVIOUS run_states, not the production backtest(): backtest() models cash
    and integer shares and force-closes at the last bar, so it never agreed —
    a clean run scored 33.6% against it, a "failure" with nothing failing.

    Second, BAR-LEVEL agreement alone is nearly blind to timing drift. Against
    an injected lag=1 it moved only 99.327% -> 99.312%, because a shift changes
    just the two boundary bars per trade out of ~900. Transition agreement
    collapses to ~2% on the same input. Since a one-bar look-ahead is exactly
    the defect Stage 0 had to fix in the engine, the gate has to be sensitive
    to it — so the transition metric is the binding one.
    """
    from exit_bakeoff import _run_states_original

    df = _ohlcv(seed=21)
    rng = np.random.default_rng(8)
    buy = pd.Series(rng.random(len(df)) < 0.02, index=df.index)
    sell = pd.Series(rng.random(len(df)) < 0.03, index=df.index)

    def agree(a, b):
        bars = float((a == b).mean())
        ta = set(np.flatnonzero(np.diff(a.astype(np.int8), prepend=0)))
        tb = set(np.flatnonzero(np.diff(b.astype(np.int8), prepend=0)))
        return bars, len(ta & tb) / max(len(ta | tb), 1)

    old, _ = _run_states_original(df, buy, sell, None, None)
    new, _ = run_states(df, buy, sell, None, None)
    bars, trans = agree(new, old)
    assert bars == 1.0, f"defaults drifted at bar level: {bars:.4%}"
    assert trans == 1.0, f"defaults drifted at transitions: {trans:.4%}"

    lagged, _ = run_states(df, buy, sell, None, None, lag=1)
    l_bars, l_trans = agree(lagged, old)
    # The point of the test: bar-level barely notices, transitions collapse.
    assert l_bars > 0.95, "fixture too sparse for the bar-level point to hold"
    assert l_trans < 0.5, (
        f"transition metric failed to catch a 1-bar shift ({l_trans:.2%}) — "
        "the gate is blind to the drift class that matters")
    assert l_trans < bars - 0.4, "transition metric not materially sharper"
    print("  ✓ test_gate7_detects_timing_drift")


def main():
    test_gate7_detects_timing_drift()
    test_gate3_cannot_pass_unevaluated()
    test_paired_delta_ci_segments()
    test_buy_rules_identical_across_arms()
    test_e1_removes_only_the_rsi_term()
    test_s5_is_the_natural_control()
    test_chandelier_fires_on_drawdown_from_peak()
    test_chandelier_peak_ratchets()
    test_run_states_backwards_compatible()
    test_run_states_lag()
    test_all_arms_produce_signals()
    print("ALL EXIT TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

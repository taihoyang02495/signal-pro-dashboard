"""
selection.py — v2 emission layer (narrowed scope per Gate-1 + Phase-3/4
evidence, 2026-06-12).

What survived the validation program (see INVESTMENTS/specs/signal-pro-program/):
  B3-KR  — persistence filter: a KR flip is only *emitted* after the new
           state survives N_CONFIRM additional daily closes. Kills the
           measured 27% ≤3-day KR whipsaw at ~30% volume cost. US/TW pass
           through unchanged (their live whipsaw is 5-12%).
  B4     — rs_20d (trailing 20-day relative strength vs the market index)
           computed per flip and DISPLAYED as metadata — not a gate.
  B5     — digest confidence = trailing 90-day per-market live hit rates
           (signal_audit table, refreshed by scripts/weekly_audit.py).
  B12    — SELL flips relabeled "momentum cooling (informational)" and
           excluded from `actionable` gating unless the market regime is
           bearish (index below 200dma).

Explicitly NOT here (failed OOS validation): consensus/ensemble emission,
RS as a hard gate, champion hysteresis, ML gating. See 04/05 spec docs.

Pure logic — no I/O. Callers: scripts/shadow_emit.py (shadow phase),
later the cutover path.
"""

from __future__ import annotations

# Persistence depth per market (daily closes the new state must survive
# AFTER the flip before emission). Tuned on the daily replay TRAIN window
# (research/results/p3_daily_stack.md): KR=2 hits the ≤13% whipsaw target.
# US/TW = 0 (passthrough): their live whipsaw doesn't justify entry latency.
#
# LIVE STATUS (updated 2026-06-13, specs 09): the hard-drop cutover is
# RETIRED — never wired to live emission, and the regime simulation closed
# the question: persistence COSTS precision in bull (suppressed fast-reversal
# flips are winners; live tracker 37% vs 32%) and is NEUTRAL in bear (powered
# KR-bear replay over the 2021-23 −29% bear: suppressed 45% vs kept 46%,
# n=89). No regime makes dropping KR flips a precision win, so we do NOT drop
# them. The whipsaw-noise value is delivered instead by the digest reversal
# callout (lib.turso_db.query_recent_reversed_flips), which surfaces the noise
# without discarding any flip. N_CONFIRM is retained only so shadow_emit + the
# weekly tracker keep recording the live suppressed-vs-kept comparison as a
# backstop; it never touches live emission.
N_CONFIRM = {"KR": 2}

INDEX_PROXY = {"US": "^GSPC", "KR": "^KS11", "TW": "^TWII"}

# Champion-strategy → family. Phase-1 confidence-granularity validation
# (2026-06-13, specs 10) showed family + RS sign rank forward outcomes far
# better than the market-only confidence (LOO-AUC 0.35 → 0.57). Used to
# compute per-(market, family) trailing hit rates that feed the composite
# Confidence column.
STRATEGY_FAMILY = {
    "S1": "trend", "S2": "trend", "S3": "trend",
    "S4": "meanrev", "S5": "meanrev", "S6": "meanrev",
    "S7": "volume", "S8": "volume",
    "S9": "multi", "S10": "multi",
    "S11": "volmom", "S12": "volmom",
}


def family_of(best_strategy) -> str:
    """Map a 'S11 VolManaged Mom' label to its family; 'multi' fallback."""
    if not best_strategy:
        return "multi"
    return STRATEGY_FAMILY.get(str(best_strategy).split()[0], "multi")

# Regime threshold for B12's bearish exception: index below its 200dma.
REGIME_SMA_DAYS = 200


def classify_flip(to_signal: str, market: str,
                  states_after: "list[str]") -> tuple[str, int]:
    """Classify one detected flip for v2 emission.

    Args:
        to_signal: "BUY" or "SELL" — the state the flip moved INTO.
        market: "US" | "KR" | "TW".
        states_after: the ticker's binary signal states ("BUY"/"SELL") on the
            trading days strictly AFTER the flip date, oldest first.

    Returns (status, emission_offset):
        ("passthrough", 0)        market has no persistence requirement
        ("confirmed",  n)         state survived n closes; emit at day +n
        ("pending",    -1)        not enough post-flip days yet to decide
        ("suppressed", -1)        state reversed inside the window — never emit
    """
    n = N_CONFIRM.get((market or "").upper(), 0)
    if n == 0:
        return "passthrough", 0
    window = states_after[:n]
    if any(s != to_signal for s in window):
        return "suppressed", -1
    if len(window) < n:
        return "pending", -1
    return "confirmed", n


def rs_20d(stock_closes, index_closes) -> "float | None":
    """Trailing 20-bar relative strength: stock return minus index return.

    Both args are sequences of closes ENDING at the flip date (most recent
    last), each with at least 21 values. Returns None if insufficient data.
    """
    try:
        s = [float(x) for x in stock_closes if x == x]   # drop NaN
        ix = [float(x) for x in index_closes if x == x]
        if len(s) < 21 or len(ix) < 21:
            return None
        return (s[-1] / s[-21] - 1.0) - (ix[-1] / ix[-21] - 1.0)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def regime(index_closes) -> "str | None":
    """'bull' if the index's last close is at/above its 200-bar SMA else
    'bear'. None if insufficient history."""
    try:
        c = [float(x) for x in index_closes if x == x]
        if len(c) < REGIME_SMA_DAYS:
            return None
        sma = sum(c[-REGIME_SMA_DAYS:]) / REGIME_SMA_DAYS
        return "bull" if c[-1] >= sma else "bear"
    except (TypeError, ValueError):
        return None


def binary_state(signal: "str | None", current_signal_type: "str | None") -> str:
    """Map a daily_snapshots row to the digest's binary state convention
    (same mapping the A2 validation used: in-position → BUY side)."""
    s = signal or ""
    if "BUY" in s:
        return "BUY"
    if "HOLD" in s and (current_signal_type or "") == "BUY":
        return "BUY"
    return "SELL"

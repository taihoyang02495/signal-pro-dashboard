"""
Semantic invariants for lib/signal_pro.py — and proof that each one bites.

Why this file exists
--------------------
Three engine defects survived for months with a green suite: the score's
drawdown term was sign-inverted (it rewarded deeper drawdowns), CAGR was
unbounded, and backtest() filled on the very bar that produced the signal. The
test that should have caught the first one passed `max_dd=20.0` — a value
backtest() cannot produce — so it pinned the formula, not its meaning.

The lesson is not "add more tests". It is that a test which cannot fail on the
defect it names is decoration. So every invariant below is paired with a
MUTATION PROOF: the same assertion is run against ENGINE_VERSION="v1", which is
each historical defect preserved in code. An invariant that also passes under v1
is not detecting anything, and this file fails loudly when that happens.

Deterministic, no network. Run: python tests/test_engine_invariants.py
"""

import os
import sys
import tempfile

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import signal_pro as sp  # noqa: E402


# ── helpers ──────────────────────────────────────────────────────────────────

def _ohlcv(n=420, seed=7):
    """A deterministic OHLCV frame long enough for EMA200-gated strategies."""
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.012, n)))
    idx = pd.bdate_range("2023-01-02", periods=n)
    high = close * (1 + abs(rng.normal(0, 0.004, n)))
    low = close * (1 - abs(rng.normal(0, 0.004, n)))
    open_ = np.concatenate([[close[0]], close[:-1]])
    vol = rng.integers(1_000_000, 5_000_000, n).astype(float)
    return pd.DataFrame({"Open": open_, "High": high, "Low": low,
                         "Close": close, "Volume": vol}, index=idx)


def _signals(df, buy_bar, sell_bar):
    buy = pd.Series(False, index=df.index)
    sell = pd.Series(False, index=df.index)
    buy.iloc[buy_bar] = True
    sell.iloc[sell_bar] = True
    return {"buy": buy, "sell": sell}


def _result(cagr=10.0, max_dd=-10.0, **over):
    """A backtest()-shaped dict for scoring. Defaults are plausible values."""
    r = dict(cagr=cagr, sharpe=1.0, sortino=1.2, calmar=1.0, win_rate=55.0,
             max_dd=max_dd, n_trades=10, profit_factor=1.5)
    r.update(over)
    return r


class _Version:
    """Run a block under a given ENGINE_VERSION, then restore."""

    def __init__(self, version):
        self.version = version

    def __enter__(self):
        self.prev = sp.ENGINE_VERSION
        sp.ENGINE_VERSION = self.version

    def __exit__(self, *exc):
        sp.ENGINE_VERSION = self.prev
        return False


# ── invariants ───────────────────────────────────────────────────────────────

def inv_max_dd_is_never_positive():
    """backtest() defines max_dd as a drop from a running peak, so it is <= 0.

    Universal: it holds in both versions. It is here because the original test
    asserted score() with max_dd=+20.0, and that impossible input is exactly
    what let the sign defect through. Pin the domain, and the next person
    cannot write that test again.
    """
    df = _ohlcv()
    r = sp.backtest(df, _signals(df, 30, 300), "probe", 100_000)
    assert r["max_dd"] <= 0, f"max_dd must be <= 0, got {r['max_dd']}"


def inv_deeper_drawdown_scores_lower():
    """The selector must prefer the shallower drawdown, all else equal."""
    shallow = sp.score(_result(max_dd=-5.0))
    deep = sp.score(_result(max_dd=-40.0))
    assert deep < shallow, (
        f"a -40% drawdown scored {deep:.2f}, a -5% one {shallow:.2f}: "
        "the selector is rewarding drawdown")


def inv_cagr_cannot_dominate():
    """One in-sample blow-up must not turn the composite into 'highest CAGR'."""
    capped = sp.score(_result(cagr=sp.CAGR_CAP))
    absurd = sp.score(_result(cagr=1_000_000.0))
    assert absurd == capped, (
        f"CAGR 1e6 scored {absurd:.2f} vs {capped:.2f} at the cap: unbounded")


def inv_fill_comes_after_the_signal():
    """A signal read from bar i must be filled at bar i+1, never at bar i.

    Filling on the signal's own bar books a price that was not knowable when
    the signal was computed — every indicator in it is built from that close.
    """
    df = _ohlcv(n=60)
    r = sp.backtest(df, _signals(df, 5, 40), "probe", 100_000)
    buys = r["trades"][r["trades"]["action"] == "BUY"]
    assert len(buys) == 1, f"expected one BUY, got {len(buys)}"
    filled_at = buys.iloc[0]["date"]
    assert filled_at == df.index[6], (
        f"BUY signalled on bar 5 ({df.index[5].date()}) filled at "
        f"{filled_at.date()}, expected bar 6 ({df.index[6].date()})")


def inv_market_costs_reach_the_backtest():
    """KR pays a 0.20% sell tax and TW 0.30%; US does not. Same series, same
    signals — the three must not settle at the same equity.

    The per-market table existed for a week while nothing on the production
    path passed `market`, so every market was silently charged US costs.
    """
    df = _ohlcv(n=120)
    sig = _signals(df, 10, 100)
    eq = {m: sp.backtest(df, sig, "probe", 100_000, market=m)["final_equity"]
          for m in ("US", "KR", "TW")}
    assert eq["KR"] < eq["US"], f"KR {eq['KR']:.2f} not below US {eq['US']:.2f}"
    assert eq["TW"] < eq["KR"], f"TW {eq['TW']:.2f} not below KR {eq['KR']:.2f}"


def inv_process_ticker_passes_the_market():
    """The same prices under a .KS ticker must cost more than under a US one.

    inv_market_costs_reach_the_backtest proves backtest() can charge per market;
    this proves the production entry point actually tells it which market, which
    is the part that was missing.
    """
    df = _ohlcv()
    tmp = tempfile.mkdtemp()
    out = {}
    for ticker in ("PROBE", "PROBE.KS"):
        r = sp.process_ticker(ticker, 100_000, str(df.index[0].date()),
                              str(df.index[-1].date()), tmp,
                              verbose=False, generate_charts=False, df=df.copy())
        out[ticker] = {x["label"]: (x["final_equity"], x["n_trades"])
                       for x in r["results"]}

    # Guard against a vacuous pass: costs can only show up where something
    # traded. The first draft of this test compared best["final_equity"] on a
    # series whose champion never traded, so both markets settled at exactly
    # the initial cash and the assertion could not have failed.
    traded = sum(n for _, n in out["PROBE"].values())
    assert traded > 0, ("INCONCLUSIVE: no strategy traded on the fixture, so "
                        "per-market costs cannot be observed — fix the fixture")

    differing = [label for label in out["PROBE"]
                 if out["PROBE.KS"][label][0] != out["PROBE"][label][0]]
    assert differing, (
        f"all 12 strategies settled identically under PROBE.KS and PROBE "
        f"({traded} trades placed): process_ticker is not passing the market")


# name, fn, must_fail_under_v1
INVARIANTS = [
    ("max_dd is never positive", inv_max_dd_is_never_positive, False),
    ("deeper drawdown scores lower", inv_deeper_drawdown_scores_lower, True),
    ("CAGR cannot dominate", inv_cagr_cannot_dominate, True),
    ("fill comes after the signal", inv_fill_comes_after_the_signal, True),
    ("market costs reach backtest()", inv_market_costs_reach_the_backtest, True),
    ("process_ticker passes the market", inv_process_ticker_passes_the_market, True),
]


def main():
    failures = []

    print("v2 — the invariants must hold:")
    with _Version("v2"):
        for name, fn, _ in INVARIANTS:
            try:
                fn()
                print(f"  ok    {name}")
            except AssertionError as e:
                print(f"  FAIL  {name}: {e}")
                failures.append(f"v2: {name}: {e}")

    print("\nv1 — the mutation proof: each defect-detecting invariant must FAIL")
    print("     (v1 is the historical defect, preserved in code)")
    with _Version("v1"):
        for name, fn, must_fail in INVARIANTS:
            try:
                fn()
                caught = False
            except AssertionError:
                caught = True
            if must_fail and not caught:
                print(f"  DECORATION  {name}: passes under v1 too — it cannot "
                      "detect the defect it names")
                failures.append(f"v1: {name} does not bite")
            elif must_fail:
                print(f"  bites {name}")
            else:
                print(f"  {'universal' if not caught else 'UNEXPECTED FAIL'}  {name}")
                if caught:
                    failures.append(f"v1: universal invariant {name} failed")

    if failures:
        print(f"\n{len(failures)} PROBLEM(S):")
        for f in failures:
            print(f"  ✗ {f}")
        return 1

    print(f"\nALL {len(INVARIANTS)} ENGINE INVARIANTS HOLD, AND "
          f"{sum(1 for _, _, m in INVARIANTS if m)} OF THEM BITE ON v1")
    return 0


if __name__ == "__main__":
    sys.exit(main())

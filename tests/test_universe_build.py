"""
Tests for how the collector gets its top-N universe when the market-cap cache
has expired (scripts/collect_signals._rebuild_universe, lib/universe_builder).

The failure it defends (found 2026-09-27): the builder stopped after 9 seconds —
a limit meant for Vercel — and kept whatever had resolved first: the mega caps
at the head of US_SEED, then names in alphabetical order. The collector took the
top 250 of that, saved it as the cache, and used it for a week at a time. Until
2026-09-21 about 82 of the US "top 250" were A-D mid caps and 84 real top-250
names were missing.

No network: the market-cap fetch is stubbed; the cache and the alerts run their
own SQL on SQLite behind the Turso HTTP layer.
"""

import importlib.util
import os
from datetime import datetime, timedelta
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sqlite_turso  # noqa: E402
from lib import alerts as A  # noqa: E402
from lib import turso_db as T  # noqa: E402
from lib import universe_builder as U  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "collect_signals_universe_test", os.path.join(ROOT, "scripts", "collect_signals.py"))
C = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(C)

# 40 seeds: the head is the real top; seeds are fetched roughly in order
SEEDS = [f"T{i:02d}" for i in range(40)]
CAP = {t: float(1000 - (i * 7919) % 997) for i, t in enumerate(SEEDS)}   # caps not in seed order


class _Log:
    def info(self, *a, **k): pass
    def warning(self, *a, **k): pass
    def error(self, *a, **k): pass


def _stub_fetch(delay=0.0, fail=()):
    def fetch(t):
        if delay:
            time.sleep(delay)
        return (t, 0 if t in fail else CAP[t])
    U._fetch_market_cap = fetch
    U._seeds_and_names_for_market = lambda market: (list(SEEDS), {})


def _fresh():
    sqlite_turso.attach(T)
    A.notify = lambda *a, **k: None
    T.init_db()
    A.ensure_tables()


def _true_top(n):
    return sorted(SEEDS, key=lambda t: CAP[t], reverse=True)[:n]


def _open(code):
    return A.execute("SELECT severity FROM alerts WHERE code=? AND resolved_at IS NULL", [code]).rows


def test_a_timed_out_build_is_not_the_top_n():
    """The mechanism itself: with the 9-second cut, the top N is taken from
    whatever resolved first."""
    _stub_fetch(delay=0.02)
    old_workers = U.THREAD_WORKERS
    U.THREAD_WORKERS = 2
    try:
        cut = U._build_universe("US", timeout=0.1)
        full = U.build_complete_universe("US", timeout=60)
    finally:
        U.THREAD_WORKERS = old_workers
    assert cut["resolved_count"] < len(SEEDS), "precondition: the short build was cut"
    assert sorted(cut["tickers"][:10]) != sorted(_true_top(10)), "a cut build's top 10 is wrong"
    assert full["complete"] and sorted(full["tickers"][:10]) == sorted(_true_top(10))
    print("  ok    a timed-out build's top N is not the top N; a complete build's is")


def test_complete_build_is_saved_and_used():
    _fresh()
    _stub_fetch()
    A.raise_alert("collect", "UNIVERSE_PARTIAL", market="US", severity="warn", message="old")
    tickers, caps = C._rebuild_universe("US", 10, _Log())
    assert sorted(tickers) == sorted(_true_top(10)), tickers
    cached, _ = T.load_cached_market_caps("US", max_age_days=7)
    assert cached is not None and len(cached) == len(SEEDS), "a complete build is cached"
    assert _open("UNIVERSE_PARTIAL") == [], "a complete build clears the warning"
    print("  ok    a complete build is cached and used, and clears UNIVERSE_PARTIAL")


def test_partial_build_never_replaces_a_complete_cache():
    _fresh()
    _stub_fetch()
    T.save_market_caps(dict(CAP), "US")                         # an older complete cache
    # 30 days old: past the 7-day freshness limit, inside the 60-day fallback. It was
    # pinned to 2026-09-01, which aged out of the fallback on 2026-10-31.
    old = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    T.execute("UPDATE market_cap_cache SET updated_at=?", [old])
    _stub_fetch(fail=set(SEEDS[20:]))                            # yfinance fails half the seeds
    tickers, caps = C._rebuild_universe("US", 10, _Log())
    assert sorted(tickers) == sorted(_true_top(10)), "the old complete cache ranks the universe"
    n = T.execute("SELECT COUNT(*), MIN(updated_at) FROM market_cap_cache").rows[0]
    assert n == (len(SEEDS), old), f"the complete cache must not be overwritten: {n}"
    assert _open("UNIVERSE_PARTIAL") == [("warn",)], _open("UNIVERSE_PARTIAL")
    print("  ok    a partial build never overwrites a complete cache; the old one is used, with a warning")


def test_partial_build_with_nothing_else_pages():
    _fresh()
    _stub_fetch(fail=set(SEEDS[20:]))
    tickers, _ = C._rebuild_universe("US", 10, _Log())
    assert len(tickers) == 10
    assert T.load_cached_market_caps("US", max_age_days=60) == (None, None), "not cached"
    assert _open("UNIVERSE_PARTIAL") == [("page",)], _open("UNIVERSE_PARTIAL")
    print("  ok    with no complete cache anywhere, the run goes on but pages")


def main():
    tests = [test_a_timed_out_build_is_not_the_top_n,
             test_complete_build_is_saved_and_used,
             test_partial_build_never_replaces_a_complete_cache,
             test_partial_build_with_nothing_else_pages]
    print("universe build:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} UNIVERSE-BUILD TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

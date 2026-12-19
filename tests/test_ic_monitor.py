"""
Tests for the IC monitor (lib/ic_monitor.py, scripts/ic_monitor.py) — pure functions, then
the whole weekly run on synthetic tables in SQLite behind the Turso HTTP layer, no network.

What it pins (research/results/ic_monitor_prereg.md):
- a signal built from the future return is found (high IC, 'alive' once n >= 12);
- a noise signal is not ('none' or 'watch', never 'alive');
- entry is the first session strictly after the signal date, so a signal that only
  knows the signal-date return has no IC (no same-day fill);
- a forward window that has not finished is left out, not filled.
"""

import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import sqlite_turso  # noqa: E402
from lib import ic_monitor as IC  # noqa: E402
from lib import turso_db as T  # noqa: E402


def test_bh_matches_hand_example():
    # m = 5, q = 0.10: thresholds 0.02, 0.04, 0.06, 0.08, 0.10 -> the three smallest pass
    assert IC.bh([0.01, 0.03, 0.05, 0.5, None, 0.9]) == [True, True, True, False, False, False]
    assert IC.bh([None, None]) == [False, False]
    print("  ok    Benjamini-Hochberg")


def test_entry_is_strictly_after():
    s = ["2026-12-10", "2026-12-11", "2026-12-14"]
    assert IC.entry_session("2026-12-11", s) == "2026-12-14"
    assert IC.entry_session("2026-12-12", s) == "2026-12-14"     # Saturday fund row -> Monday
    assert IC.entry_session("2026-12-14", s) is None
    print("  ok    entry = first session strictly after the signal date")


def test_thin_keeps_newest_and_summary():
    ic = pd.Series([0.1] * 9, index=[f"2026-01-{d:02d}" for d in range(1, 10)])
    th = IC.thin(ic, 4)
    assert list(th.index) == ["2026-01-01", "2026-01-05", "2026-01-09"]
    s = IC.summarize(pd.Series([0.1, 0.2, 0.3]))
    assert s["n"] == 3 and abs(s["mean"] - 0.2) < 1e-12 and s["ci_lo"] < 0.2 < s["ci_hi"]
    assert IC.summarize(pd.Series([], dtype=float))["n"] == 0
    print("  ok    thinning keeps the newest date; summary stats")


def test_status_rules():
    alive = {"n": 12, "mean": 0.05, "ci_lo": 0.01}
    assert IC.status(alive, None, True) == "alive"
    assert IC.status(alive, None, False) == "none"            # BH fail
    assert IC.status({"n": 11, "mean": 0.05, "ci_lo": 0.01}, None, True) == "watch"
    assert IC.status({"n": 0}, {"t": 2.5, "mean": 0.03}, False) == "watch"
    assert IC.status({"n": 0}, {"t": 1.5, "mean": 0.03}, False) == "none"
    print("  ok    status rules as pre-registered")


def test_reference_is_month_end_to_next_month_end():
    import ic_monitor as RUN
    rng = np.random.default_rng(3)
    months = pd.date_range("2022-01-31", "2023-12-31", freq="ME")
    tickers = [f"T{i:02d}" for i in range(30)]
    tri = 100 * (1 + pd.DataFrame(rng.normal(0, 0.05, (len(months), 30)), columns=tickers)).cumprod()
    tri.index = months.strftime("%Y-%m-%d")
    nxt = (tri.shift(-1) / tri - 1)
    fund, tri_rows = [], []
    for i, me in enumerate(months):
        sat = (me - pd.offsets.Week(weekday=5)).strftime("%Y-%m-%d") if me.weekday() != 5 else me.strftime("%Y-%m-%d")
        for t in tickers:
            tri_rows.append({"ticker": t, "date": tri.index[i], "value": float(tri.iat[i, tickers.index(t)])})
            v = nxt.iat[i, tickers.index(t)]
            fund.append({"date": sat, "ticker": t, "revision": None if np.isnan(v) else float(v)})
            fund.append({"date": (pd.Timestamp(sat) - pd.Timedelta(days=7)).strftime("%Y-%m-%d"), "ticker": t,
                         "revision": float(rng.normal())})     # earlier Saturday in the month: must be ignored
    sig, fwd = RUN.reference_frames(fund, tri_rows, "revision")
    ic = IC.rank_ic(sig, fwd[20].reindex(index=sig.index, columns=sig.columns))
    assert len(ic) == len(months) - 1 and ic.min() > 0.99, ic.describe()
    print(f"  ok    reference: last row of month M vs TRI M -> M+1 ({len(ic)} months)")


# ── whole run on synthetic tables ────────────────────────────────────────────

def _seed(rng):
    sessions = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-12-01", "2027-12-31")]
    tickers = [f"T{i:02d}" for i in range(40)]
    rets = pd.DataFrame(rng.normal(0, 0.02, (len(sessions), len(tickers))), index=sessions, columns=tickers)
    closes = 100 * (1 + rets).cumprod()
    fwd20 = closes.shift(-21) / closes.shift(-1) - 1     # return from the NEXT session's close, 20 sessions
    same_day = rets                                      # what was known on the signal date itself
    stmts = []
    for d in sessions:
        for t in tickers:
            stmts.append(("INSERT INTO daily_bars (date, ticker, market, close, created_at) VALUES (?,?,?,?,?)",
                          [d, t, "US", float(closes.at[d, t]), "x"]))
            if d >= "2026-12-08":
                good = fwd20.at[d, t]
                stmts.append(("INSERT INTO trend_states (date, ticker, market, dist120, gap20_120, mom12_1) "
                              "VALUES (?,?,?,?,?,?)",
                              [d, t, "US", None if np.isnan(good) else float(good + rng.normal(0, 0.01)),
                               float(same_day.at[d, t]), float(rng.normal())]))
    for d in pd.date_range("2026-12-12", "2027-12-25", freq="W-SAT").strftime("%Y-%m-%d"):
        for t in tickers:
            stmts.append(("INSERT INTO fund_scores (market, date, ticker, score_raw, revision, growth, quality, "
                          "value, momentum, lowvol, source) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          ["US", d, t] + [float(x) for x in rng.normal(size=7)] + ["live"]))
    T.execute_batch(stmts)
    return sessions


def test_weekly_run_on_synthetic_tables():
    sqlite_turso.attach(T)
    T.init_db()
    import ic_monitor as RUN
    from lib.signal_registry import measurable
    for ddl in ["""CREATE TABLE IF NOT EXISTS fund_scores (market TEXT, date TEXT, ticker TEXT, rank REAL,
                   score REAL, score_raw REAL, F REAL, S REAL, revision REAL, growth REAL, quality REAL,
                   value REAL, momentum REAL, lowvol REAL, source TEXT)""",
                """CREATE TABLE IF NOT EXISTS bbg_values (bbg TEXT, yahoo TEXT, market TEXT, field TEXT,
                   period TEXT, date TEXT, freq TEXT, value REAL, value_text TEXT, source TEXT, loaded_at TEXT)"""]:
        T.execute(ddl)
    sessions = _seed(np.random.default_rng(7))
    res, ov = RUN.run_market("US", "2027-12-31", "2026-12-08")
    got = {(r["signal"], r["horizon"]): r for r in res}
    assert len(res) == len(measurable()) * 2

    good = got[("tr_dist120", 20)]["live"]
    assert good["n"] >= 12 and good["mean"] > 0.8, good          # built from the next-session 20d return
    same_day = got[("tr_gap20_120", 20)]["live"]
    assert abs(same_day["mean"]) < 0.15, same_day                 # signal-date return: no lookahead credit
    noise = got[("fs_score", 20)]["live"]
    assert noise["n"] >= 12 and abs(noise["mean"]) < 0.1, noise
    assert got[("fs_score", 20)]["ref"] is None or got[("fs_score", 20)]["ref"]["n"] == 0

    passes = IC.bh([r["live"]["p"] for r in res])
    status = {(r["signal"], r["horizon"]): IC.status(r["live"], r["ref"], ok) for r, ok in zip(res, passes)}
    assert status[("tr_dist120", 20)] == "alive"
    assert status[("fs_score", 20)] != "alive" and status[("tr_gap20_120", 20)] != "alive"
    # the last signal dates have no complete 20-session window and must be absent
    assert good["last"] <= sessions[-22], (good["last"], sessions[-22])   # entry +20 must exist
    assert ("tr_dist120", "tr_gap20_120") in ov
    print(f"  ok    weekly run: built-from-future IC {good['mean']:+.2f} alive (n {good['n']}), "
          f"same-day {same_day['mean']:+.2f}, noise {noise['mean']:+.2f}")


def main():
    tests = [test_bh_matches_hand_example,
             test_entry_is_strictly_after,
             test_thin_keeps_newest_and_summary,
             test_status_rules,
             test_reference_is_month_end_to_next_month_end,
             test_weekly_run_on_synthetic_tables]
    print("ic monitor:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} IC-MONITOR TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

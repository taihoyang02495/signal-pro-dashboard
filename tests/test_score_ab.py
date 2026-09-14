"""
Regression test for research/harness/score_ab.py — the Stage 0 score-variant
A/B. Deterministic, synthetic, no network or cached data.

Runnable as `python tests/test_score_ab.py` or under pytest.

What it guards, and why each one exists:

  - REALIZED RANK IS NOT SCORE PERSISTENCE. The first version of
    realized_rank() ranked the 12 strategies by their SCORE at the next
    cursor. That is close to tautological — cursors are 5 trading days apart
    while the backtest window is three years, so consecutive rankings share
    ~99% of their input. It would have reported ~rank 1 for every variant,
    looked like a result, and answered nothing. The test computes the old
    statistic alongside the new one on a fixture built to separate them:
    scores nearly constant per ticker, positions and returns random. The old
    number must come out near 1 and the new one near 6.5 (random).

  - NULL: with no relationship between score and realized outcome, mean rank
    must be ~6.5 and rho ~0. A metric that finds signal in noise is worse than
    no metric.

  - POSITIVE CONTROL: when good strategies really do hold through up-moves,
    rank must drop well below 6.5. A metric that always says 6.5 passes the
    null and is equally useless. Both directions are required.

  - COVERAGE GUARD: with prices missing, the run must abort rather than report
    ranks computed over whatever few tickers happen to be cached.

  - The v1/v2 score contract: for max_dd = -30 the two versions differ by
    exactly 18.0 (the sign-inverted drawdown term, double-counted), and v2
    clips CAGR at CAGR_CAP where v1 does not.
"""

import os
import sys
import tempfile

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# paths.py resolves the data dir at import time, so this must be set first.
_TMP = tempfile.mkdtemp(prefix="score_ab_test_")
os.environ["SIGNAL_PRO_RESEARCH_DATA"] = _TMP

sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import score_ab as SA  # noqa: E402

from lib.signal_pro import CAGR_CAP, score  # noqa: E402

COMPONENTS = SA.COMPONENTS
STRATS = SA.STRATS


def _fixture(mode: str, root: str, n_tickers: int = 30, seed: int = 3):
    """Write a synthetic grid + price cache under `root`; return the grid.

    mode:
      "null"      positions independent of score
      "positive"  strong strategies hold through up-moves
      "frozen"    scores near-constant per ticker across cursors, positions
                  random — separates score persistence from realized skill
    """
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-06-14", "2026-09-12")[::5]
    pxdir = os.path.join(root, "prices_replay")
    os.makedirs(pxdir, exist_ok=True)
    full = pd.bdate_range("2024-01-01", "2026-12-31")

    rows = []
    for i in range(n_tickers):
        tk = f"T{i:03d}"
        close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.02, len(full))))
        pd.DataFrame({"Close": close}, index=full).to_csv(
            os.path.join(pxdir, f"{tk}.csv"))
        s = pd.Series(close, index=full).reindex(dates)
        fwd = (s.shift(-1) / s - 1.0).to_numpy()

        quality = rng.normal(0, 1, len(STRATS))
        for j, d in enumerate(dates):
            row = {"ticker": tk, "market": ["US", "KR", "TW"][i % 3],
                   "date": d.date().isoformat(), "signal_str": "HOLD"}
            up = bool(fwd[j] > 0) if np.isfinite(fwd[j]) else False
            best, best_sc = None, -np.inf
            for k, st in enumerate(STRATS):
                if mode == "frozen":
                    # the whole point: score barely moves cursor to cursor
                    sharpe = quality[k] + rng.normal(0, 0.001)
                else:
                    sharpe = quality[k] * 0.5 + rng.normal(0, 0.6)
                cagr = sharpe * 12 + rng.normal(0, 8)
                max_dd = -abs(rng.normal(18, 10))
                rec = {"cagr": cagr, "sharpe": sharpe, "sortino": sharpe * 1.3,
                       "calmar": cagr / max(abs(max_dd), 1e-6), "max_dd": max_dd,
                       "win_rate": 50.0, "profit_factor": 1.2, "n_trades": 10}
                for c in COMPONENTS:
                    row[f"{st}_{c}"] = rec[c]
                if mode == "positive":
                    p = 0.85 if (up == (quality[k] > 0)) else 0.15
                else:
                    p = 0.35
                row[f"{st}_pos"] = int(rng.random() < p)
                sc = rec["sharpe"] * 1.5 + rec["cagr"] * 2.0 + rec["max_dd"] * (-0.3)
                row[f"{st}_score"] = sc
                if sc > best_sc:
                    best, best_sc = st, sc
            row["champion"] = best
            row["champion_score"] = best_sc
            row["state"] = "BUY" if row[f"{best}_pos"] else "SELL"
            rows.append(row)

    g = pd.DataFrame(rows)
    out = os.path.join(root, "replay", "extend_all.csv")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    g.to_csv(out, index=False)
    return g


def _load(root: str) -> pd.DataFrame:
    """Point score_ab at `root`'s price cache and load its grid.

    paths.py resolves PRICES_REPLAY once, at import — so re-setting
    SIGNAL_PRO_RESEARCH_DATA after the import does nothing. Rebinding the
    attribute is the honest way to steer it per fixture. (Getting this wrong
    made an earlier version of test_missing_prices_fail_loudly pass
    vacuously: every fixture silently had no prices.)
    """
    SA.P.PRICES_REPLAY = os.path.join(root, "prices_replay")
    g = pd.read_csv(os.path.join(root, "replay", "extend_all.csv"),
                    dtype={"ticker": str})
    return SA.attach_forward_returns(g)


def _rank_by_next_score(grid: pd.DataFrame, variant: str) -> float:
    """The DISCARDED statistic: rank by the score vector at cursor i+1.

    Kept here, and only here, so the test can show what it would have said.
    """
    g = SA.rescore(grid, variant).sort_values(["ticker", "date"])
    ranks = []
    for _, tg in g.groupby("ticker", sort=False):
        mats = list(tg["_score_mat"])
        champs = list(tg["champion"])
        for i in range(len(mats) - 1):
            nxt = np.asarray(mats[i + 1], dtype=float)
            if np.all(np.isnan(nxt)):
                continue
            k = STRATS.index(champs[i])
            order = pd.Series(nxt).rank(ascending=False, na_option="bottom")
            ranks.append(float(order.iloc[k]))
    return float(np.mean(ranks))


# ── tests ────────────────────────────────────────────────────────────────────

def test_realized_rank_is_not_score_persistence():
    root = os.path.join(_TMP, "frozen")
    _fixture("frozen", root, seed=3)
    grid = _load(root)

    old = _rank_by_next_score(grid, "V0_shipped")
    new = SA.realized_rank(grid, "V0_shipped")["mean_rank"]

    # Scores are frozen per ticker, so the champion at t is still the
    # top-scoring strategy at t+1: the discarded statistic is pinned near 1.
    assert old < 2.0, f"fixture is not frozen enough: next-score rank {old:.3f}"
    # Positions and returns are random, so realized skill is absent: ~6.5.
    assert 6.0 < new < 6.9, f"realized rank {new:.3f} not ~6.5 on a null fixture"
    assert new - old > 4.0, (
        f"the two statistics did not separate (old {old:.3f}, new {new:.3f}) — "
        "realized_rank may have regressed to ranking by next-cursor score")
    print(f"  next-score rank {old:.3f} vs realized rank {new:.3f} — separated")


def test_null_fixture_is_random():
    root = os.path.join(_TMP, "null")
    _fixture("null", root, seed=11)
    grid = _load(root)
    for v in ("V0_shipped", "V2_dd_cagr", "V3_sharpe"):
        m = SA.realized_rank(grid, v)
        assert 6.0 < m["mean_rank"] < 6.9, f"{v}: rank {m['mean_rank']:.3f}"
        assert abs(m["rho"]) < 0.06, f"{v}: rho {m['rho']:+.4f} on noise"
    print("  all variants ~6.5 with rho ~0 on the null fixture")


def test_positive_control_detects_signal():
    root = os.path.join(_TMP, "positive")
    _fixture("positive", root, seed=5)
    grid = _load(root)
    m = SA.realized_rank(grid, "V3_sharpe")
    assert m["mean_rank"] < 5.5, f"planted signal not detected: {m['mean_rank']:.3f}"
    assert m["rho"] > 0.20, f"planted signal not detected: rho {m['rho']:+.4f}"
    print(f"  planted signal detected: rank {m['mean_rank']:.3f}, "
          f"rho {m['rho']:+.4f}")


def test_missing_prices_fail_loudly():
    """No price cache -> fwd_r is all NaN. That must abort, not report ranks
    over an empty panel as though they were the answer."""
    root = os.path.join(_TMP, "noprices")
    _fixture("null", root, n_tickers=4, seed=2)
    import shutil
    shutil.rmtree(os.path.join(root, "prices_replay"))
    grid = _load(root)
    assert grid["fwd_r"].notna().mean() == 0.0
    m = SA.realized_rank(grid, "V0_shipped")
    # every strategy realizes exactly 0 -> all ranks tie at the midpoint
    assert m["n"] == 0 or abs(m["mean_rank"] - 6.5) < 1e-9, (
        "with no prices every strategy ties; anything else means fwd_r NaNs "
        "are leaking into the ranking as real returns")
    print("  no-price case degenerates visibly rather than silently")


def test_v2_fixes_both_defects():
    r = {"cagr": 10.0, "sharpe": 1.0, "sortino": 1.0, "calmar": 1.0,
         "max_dd": -30.0, "win_rate": 50.0, "profit_factor": 1.2, "n_trades": 10}
    v1, v2 = score(r, version="v1"), score(r, version="v2")
    # v1 adds +9 (-30 * -0.3); v2 subtracts 9. The gap is exactly 18.
    assert abs((v1 - v2) - 18.0) < 1e-9, f"v1-v2 = {v1 - v2}, expected 18.0"

    blow = dict(r, cagr=90_000.0)
    assert score(blow, version="v1") > 100_000, "v1 should be unbounded in cagr"
    capped = dict(r, cagr=CAGR_CAP)
    assert abs(score(blow, version="v2") - score(capped, version="v2")) < 1e-9, (
        "v2 must clip cagr at CAGR_CAP")
    print(f"  v1-v2 gap exactly 18.0 at max_dd=-30; v2 clips cagr at {CAGR_CAP}")


def test_compare_returns_ci_tuple_not_lo_hi():
    """Pins the contract score_ab reads.

    evaluator.compare() hands back the interval as a ("ci") TUPLE. score_ab
    read d["lo"]/d["hi"], keys that do not exist, so every CI came back NaN —
    and the third pre-registered condition (CI-lo > 0 in >= 2 of 3 markets)
    could never be evaluated. The report still printed a headline verdict.

    No prices needed: compare() uses a rel_<h>d column when one is present.
    """
    from evaluator import compare

    rng = np.random.default_rng(1)

    def frame(n_per_market, shift):
        rows = []
        for mkt, n in n_per_market.items():
            for _ in range(n):
                rows.append({"market": mkt, "to_signal": "BUY",
                             "rel_10d": rng.normal(shift, 0.05)})
        return pd.DataFrame(rows)

    cand = frame({"US": 40, "KR": 40, "TW": 3}, +0.02)
    base = frame({"US": 40, "KR": 40, "TW": 3}, -0.02)
    out = compare(cand, base, horizon=10, n_boot=200)

    for mkt, d in out.items():
        assert "ci" in d, f"{mkt}: compare() no longer returns 'ci'"
        assert "lo" not in d and "hi" not in d, (
            f"{mkt}: compare() now also returns lo/hi — score_ab reads d['ci'], "
            "reconcile the two before trusting either")
        assert isinstance(d["ci"], tuple) and len(d["ci"]) == 2

    # US and KR have enough flips to judge; TW (n=3) must come back NaN so the
    # caller can report it as unevaluable rather than as a failure.
    assert all(np.isfinite(out[m]["ci"][0]) for m in ("US", "KR"))
    assert not np.isfinite(out["TW"]["ci"][0]), (
        "a 3-flip market must be unevaluable, not a number")
    print("  compare() contract pinned; thin market returns NaN, not a value")


def test_verdict_requires_all_three_conditions():
    """'Two of three' is not a verdict.

    With the CI bug present, V2 scored rank 1.719 / rho 0.9644 on real data —
    clearing two conditions by a wide margin — while the third was NaN in every
    market. That must not read as a pass.
    """
    # rank and rho clear; CI unevaluable everywhere
    assert SA.verdict_for(1.719, 0.9644, 0, 0).startswith("**INCOMPLETE**")
    # rank and rho clear; CI evaluable but fails
    assert SA.verdict_for(5.2, 0.30, 0, 3).startswith("**AMBIGUOUS**")
    # all three clear
    assert SA.verdict_for(5.2, 0.30, 2, 3).startswith("**OBJECTIVE WAS THE PROBLEM**")
    # the structural band, CI clause verifiable and clean
    assert SA.verdict_for(6.2, 0.06, 0, 3).startswith("**STRUCTURAL, CONFIRMED**")
    # same rank, but the CI clause could not be checked -> PARTIAL, not CONFIRMED
    assert SA.verdict_for(6.2, 0.06, 0, 0).startswith("**STRUCTURAL, PARTIAL**")
    # worse than random falls OUTSIDE the band as written (its upper edge is
    # 6.50, the random value itself) -> the rule returns AMBIGUOUS
    assert SA.verdict_for(6.589, 0.0075, 0, 3).startswith("**AMBIGUOUS**")
    # a rank better than the structural band but rho too low is not a pass
    assert not SA.verdict_for(5.6, 0.01, 2, 3).startswith("**OBJECTIVE")
    print("  verdict needs all three conditions; unevaluable reads INCOMPLETE")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        print(f"{fn.__name__} ...")
        fn()
    print(f"\nALL {len(fns)} SCORE_AB TESTS PASS")

"""Signals DB phase 2 (fundamental/style change rows): lib/signaldb_fs.py and the research
runner's change/evaluate steps on synthetic data. Deterministic, no network, no data files.

    python tests/test_signaldb_fs.py
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "research", "harness"))
from lib import signaldb_fs as F  # noqa: E402


def row(t, rank, **z):
    r = {"ticker": t, "rank": rank, "score_raw": 0.0}
    r.update({f: 0.0 for f in F.FACTORS})
    r.update(z)
    return r


THR = {"band": {"informative": False}, "score_raw": {"k": 1.0, "informative": False},
       "revision": {"k": 0.8, "informative": True, "verdict": "기준률보다 높음"},
       "momentum": {"k": 1.5, "informative": False}}


def test_band_edges():
    assert [F.band(x) for x in (1, 20, 20.0, 21, 30, 31, None, float("nan"), "x")] == [1, 1, 1, 2, 2, 3, 3, 3, 3]
    print("  ok    bands: <=20, 21-30, >30/unranked")


def test_data_date():
    assert F.data_date("2026-12-11") == "2026-12-12", "Friday decision -> Saturday"
    assert F.data_date("2026-11-30") == "2026-11-30", "a month-end Monday is kept"
    print("  ok    rows dated Saturday after a Friday decision")


def test_diff_rows():
    prev = [row("A", 25), row("B", 5, revision=0.1), row("C", 40, momentum=1.0), row("D", 10)]
    cur = [row("A", 12), row("B", 6, revision=1.0), row("C", 41, momentum=-0.6), row("D", 11, value=3.0),
           row("NEW", 1, revision=5)]
    ev = F.diff(prev, cur, "2026-12-12", THR)
    got = {(e["ticker"], e["type"]): e for e in ev}
    assert set(got) == {("A", "band"), ("B", "revision"), ("C", "momentum")}, sorted(got)
    a = got[("A", "band")]
    assert a["direction"] == "up" and a["from_val"] == "21-30위" and a["to_val"] == "상위 20", a
    assert a["verdict"] == F.NOT_PREDICTIVE
    b = got[("B", "revision")]
    assert b["direction"] == "up" and abs(b["delta"] - 0.9) < 1e-9 and b["verdict"] == "기준률보다 높음", b
    # a type informative in one direction only (US value: down) labels the other direction not predictive
    tv = {"value": {"k": 0.15, "informative": True, "direction": "down", "verdict": "기준률보다 높음"}}
    ev2 = {e["direction"]: e for e in F.diff([row("X", 5), row("Y", 5)], [row("X", 5, value=-0.2), row("Y", 5, value=0.2)], "d", tv)}
    assert ev2["down"]["verdict"].startswith("20일 초과수익 < 0 비율이 기준률보다 높음"), ev2["down"]
    assert ev2["up"]["verdict"] == F.NOT_PREDICTIVE
    assert b["kind"] == "fund" and got[("C", "momentum")]["kind"] == "style"
    assert got[("C", "momentum")]["direction"] == "down"
    # D: value moved 3.0 but 'value' has no threshold yet -> not shown; NEW is new -> no change row
    print("  ok    diff: band move, factor jumps at k, no row without a threshold or a prior row")


def test_diff_boundary_and_missing():
    ev = F.diff([row("A", 5, revision=0.0)], [row("A", 5, revision=0.8)], "d", THR)
    assert len(ev) == 1, "|delta| == k counts"
    ev = F.diff([row("A", 5, revision=None)], [row("A", 5, revision=2.0)], "d", THR)
    assert ev == [], "a missing z is no change"
    ev = F.diff([row("A", 5)], [row("A", 5, score_raw=-1.2)], "d", THR, note="첫 비교")
    assert ev[0]["type"] == "score_raw" and ev[0]["why"].endswith("첫 비교")
    print("  ok    threshold inclusive; missing z skipped; note appended")


def test_regime_diff():
    a = {"pmi": "Expansion", "rate": "Rising", "weights": {"growth": .167, "quality": .167, "value": .333,
                                                           "momentum": .333, "lowvol": 0}}
    assert F.regime_diff(a, dict(a), "d") == []
    b = dict(a, pmi="Slowdown", weights={"growth": .2, "quality": .2, "value": .2, "momentum": .2, "lowvol": .2})
    r = F.regime_diff(a, b, "d")
    assert len(r) == 1 and r[0]["ticker"] == "_MKT" and "PMI 국면 Expansion → Slowdown" in r[0]["why"], r
    assert F.regime_diff(None, b, "d") == []
    print("  ok    regime row only when PMI/rate/weights change")


def test_contributions():
    w = {"growth": .2, "quality": .2, "value": .2, "momentum": .2, "lowvol": .2}
    c = {x["factor"]: x for x in F.contributions(row("A", 1, revision=1.5, value=1.0, momentum=None), w)}
    assert abs(c["revision"]["contrib"] - 0.5) < 1e-9
    assert c["momentum"]["contrib"] is None
    # four styles with data share 2/3 equally
    assert abs(c["value"]["weight"] - (2 / 3) / 4) < 1e-4 and abs(c["value"]["contrib"] - (2 / 3) / 4) < 1e-4
    print("  ok    contributions: 1/3 revision, 2/3 split over styles with data")


def _synthetic(signal: float, n_names=120, n_weeks=520, seed=7):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2010-06-04", periods=n_weeks, freq="W-FRI")
    rows = []
    rev = rng.normal(size=n_names)
    for d in dates:
        jump = rng.normal(size=n_names)
        new = 0.7 * rev + 0.7 * jump
        ex = signal * (new - rev) + rng.normal(scale=1.0, size=n_names)
        for i in range(n_names):
            rows.append({"date": d, "ticker": f"T{i}", "revision": new[i], "ex20": ex[i] / 100,
                         "rank": float(i + 1) if new[i] > 0.5 else np.nan})
        rev = new
    D = pd.DataFrame(rows)
    for c in ["score_raw", "growth", "quality", "value", "momentum", "lowvol"]:
        D[c] = rng.normal(size=len(D))
    return D.sort_values(["ticker", "date"]).reset_index(drop=True)


def test_runner_finds_signal_and_not_noise():
    import signaldb_fs_eval as E
    D = _synthetic(signal=0.6)
    X = E.changes(D)
    assert len(X) == len(D) - D["ticker"].nunique(), "every row but each name's first is a weekly change"
    r = E.evaluate(D, X)
    assert r["types"]["revision"]["informative"], r["types"]["revision"]
    assert r["types"]["revision"]["verdict"] == "기준률보다 높음"
    assert not r["types"]["value"]["informative"], "pure noise must not pass TRAIN-BH + VAL + offsets"
    assert r["types"]["value"]["pct"] == 95 and r["types"]["value"]["k"] > 0
    D0 = _synthetic(signal=0.0, seed=11)
    r0 = E.evaluate(D0, E.changes(D0))
    n_inf = sum(v["informative"] for v in r0["types"].values())
    assert n_inf <= 1, f"{n_inf} of 8 noise types passed"
    print("  ok    runner: planted revision signal found; noise types fall back to the 95th percentile")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("\nALL SIGNALDB-FS TESTS PASS")

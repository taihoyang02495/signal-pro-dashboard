"""scripts/trend_shadow_monthly.py: MA display check + TW COMMON shadow book."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import sqlite_turso  # noqa: E402
from lib import turso_db as T  # noqa: E402

sqlite_turso.attach(T)
T.init_db()
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import trend_shadow_monthly as S  # noqa: E402


def put(date, market, ticker, close, mom, a120=1, a200=1, al="up", al2="up"):
    T.execute("INSERT OR REPLACE INTO trend_states (date, ticker, market, close, above120, align, above200, "
              "align50_200, mom12_1, state) VALUES (?,?,?,?,?,?,?,?,?,?)",
              [date, ticker, market, close, a120, al, a200, al2, mom, "uptrend"])


def build():
    # 10 TW names; T0, T1 top momentum. T1 below its 200d -> not picked.
    for d in ("2026-12-31", "2027-01-29", "2027-02-01"):
        for i in range(10):
            close = 100.0 if d == "2026-12-31" else (120.0 if i == 0 else 100.0)
            put(d, "TW", f"T{i}", close, mom=i * -0.1 if i else 0.9, a200=0 if i == 1 else 1,
                a120=0 if i in (1, 2) else 1, al="down" if i == 3 else "up")
    put("2026-12-31", "US", "A", 10.0, 0.1, a120=0, a200=1)
    put("2027-01-04", "US", "A", 10.0, 0.1)


def test_months_picks_and_result():
    build()
    out = S.run()
    kinds = {(m, k, mo) for mo, m, k, d, p in out}
    assert ("US", "ma_compare", "2026-12") in kinds
    assert ("TW", "common_picks", "2026-12") in kinds and ("TW", "common_result", "2027-01") in kinds
    picks = [p for mo, m, k, d, p in out if k == "common_picks" and mo == "2026-12"][0]["picks"]
    # mom_pct: T0 (0.9) = 100, T1 (-0.1) next; top quintile >= 80 -> T0 and T1; T1 below 200d is dropped
    assert picks == ["T0"]
    res = [p for mo, m, k, d, p in out if k == "common_result"][0]
    assert res["from"] == "2026-12-31" and res["n_held"] == 1
    assert abs(res["book"] - 0.20) < 1e-9 and abs(res["ew_universe"] - 0.02) < 1e-9
    assert res["random_pctile"] >= 85.0
    us = [p for mo, m, k, d, p in out if m == "US"][0]
    assert us["position_disagree"] == 1.0 and us["below120"] == 1 and us["below200"] == 0
    tw = [p for mo, m, k, d, p in out if m == "TW" and k == "ma_compare" and mo == "2026-12"][0]
    assert tw["below120"] == 2 and tw["below200"] == 1 and abs(tw["align_disagree"] - 0.1) < 1e-9
    # idempotent: a second run adds nothing
    assert S.run() == []
    stored = T.execute("SELECT COUNT(*) FROM trend_shadow_monthly").rows[0][0]
    assert stored == len(out)
    json.loads(T.execute("SELECT payload FROM trend_shadow_monthly LIMIT 1").rows[0][0])


if __name__ == "__main__":
    test_months_picks_and_result()
    print("ok")

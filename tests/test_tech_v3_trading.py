"""H1 simulator: next-open fills, stop, scaling and the profit lock (synthetic prices, no data files)."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "research", "harness"))
import tech_v3_trading as H  # noqa: E402


def sim(path, buy, ex, side=0.0, sig=0):
    c = np.array(path, float)[:, None]
    S = np.zeros(c.shape, bool); S[sig] = True
    lo = np.full(c.shape, 1.0)
    return H.simulate(c, c, lo, lo, np.full(c.shape, 5.0), S, S, H.BUYS.index(buy), H.EXITS.index(ex), side, 0, 10, 0, False, 0.10)


# buys at the next open, not the signal close
eq, tr = sim([100, 110, 121], "one", "ma120")
assert abs(eq[-1] - 1.01) < 1e-9 and tr[0, 0] == 1
# stop: below entry - 3 ATR (100 - 15) -> sold next session
eq, tr = sim([100, 100, 84, 80, 200, 200], "one", "ma120")
assert len(tr) == 1 and tr[0, 1] == 3 and abs(tr[0, 2] + 0.20) < 1e-9
# strength: three parts at 100, 106, 112 -> less gain than buying at once
_, one = sim([100, 100, 106, 106, 112, 112, 120, 120], "one", "ma120")
_, st = sim([100, 100, 106, 106, 112, 112, 120, 120], "strength", "ma120")
assert one[0, 4] < 0.1001 and 0.095 < st[0, 4] < 0.102 and st[0, 2] < one[0, 2]
# dip: adds on the way down only
_, dp = sim([100, 100, 94, 94, 89, 89, 100, 100], "dip", "ma120")
assert dp[0, 4] > 0.095 and dp[0, 2] > 0
# profit lock: +40% then back to entry: lock3 keeps part, ma120 keeps nothing
p = [100, 100, 120, 140, 140, 125, 125, 118, 118, 100, 100]
_, lk = sim(p, "one", "lock3"); _, hd = sim(p, "one", "ma120")
assert hd[0, 2] <= 1e-9 and lk[0, 2] > 0.15
# costs reduce the result
assert sim([100, 110, 121], "one", "ma120", side=0.002)[1][0, 2] < sim([100, 110, 121], "one", "ma120")[1][0, 2]
print("ok")

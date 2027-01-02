"""H6: disparity reversal - setup, stop level, target, size (synthetic prices)."""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "research", "harness"))
import tech_v3_disparity as X  # noqa: E402

col = lambda v: np.array(v, float)[:, None]
b = lambda d, n: np.isin(np.arange(n), d)[:, None]
s = X.setups(col([9, 8, 6, 7, 7, 5, 9, 9]), b((1,), 8), b((0, 4, 6), 8))[:, 0]
assert s[4] == 6 and np.isnan(np.delete(s, 4)).all()                         # one signal per setup, lowest low inside it


def sim(c, stop, atclose=False, hi=None, o=None):
    n = len(c); st = np.full((n, 1), np.nan); st[0] = stop
    return X.simulate(col(o or c), col(hi or c), col(c), st, b(range(n), n), atclose, 0.0, 0, 10, 0.1, False)


t = sim([100, 100, 110, 121, 90, 90], 90)[2]; assert t[0, 5] == 1 and abs(t[0, 2] - .2) < 1e-9 or t[0, 2] >= .2   # target = 2 x 10%
t = sim([100, 100, 110, 110, 110, 110], 90, hi=[100, 100, 125, 110, 110, 110])[2]; assert t[0, 1] == 2 and abs(t[0, 2] - .2) < 1e-9
t = sim([100, 100, 89, 80, 80, 80], 90)[2]; assert t[0, 5] == 2 and t[0, 1] == 3 and abs(t[0, 2] + .2) < 1e-9        # next open
t = sim([100, 100, 89, 80, 80, 80], 90, True)[2]; assert t[0, 0] == 0 and t[0, 1] == 2 and abs(t[0, 2] + .11) < 1e-9  # at the close
t = sim([100, 100, 90, 100, 100, 100], 90)[2]; assert t[0, 5] == 3                                                   # touching the low is no stop
assert abs(sim([100] * 6, 80)[1][2] - .05) < 1e-9 and abs(sim([100] * 6, 95)[1][2] - .1) < 1e-9                      # half size at 20%

rng = np.random.default_rng(1)
c = pd.DataFrame({"A": np.r_[100 + rng.normal(0, .5, 80), np.linspace(98, 60, 12), 60 + np.arange(30) * .8 + rng.normal(0, .2, 30)]})
P = {"Close": c, "Low": c * .99, "member": c.notna()}
k = np.flatnonzero(~np.isnan(X.signals(P, "bnf")[:, 0])); assert len(k) == 1 and k[0] > 91
assert abs(X.signals(P, "bnf")[k[0], 0] - c.A.iloc[80:].min() * .99) < 1e-9
cut = {n: v.iloc[:k[0] + 1] for n, v in P.items()}
for v in X.VARIANTS:
    assert np.array_equal(X.signals(P, v)[:k[0] + 1], X.signals(cut, v), equal_nan=True)                             # past prices only
print("ok")

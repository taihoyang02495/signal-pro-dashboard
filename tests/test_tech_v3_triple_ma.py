"""H7: SMA5/25/75 pullback - signal, stop, target, trailing stop, size (synthetic prices)."""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "research", "harness"))
import tech_v3_triple_ma as X  # noqa: E402

col = lambda v: np.array(v, float)[:, None]


def pb(o, l, c, s5=10.0, s75=5.0):
    n = len(c); y = np.ones((n, 1), bool)
    return X.pullbacks(col(o), col(l), col(c), np.full((n, 1), s5), np.full((n, 1), s75), y, y)[:, 0]


s = pb([11, 10, 9, 9, 11], [11, 8, 7, 8.5, 11], [11, 9, 8, 11, 12]); assert s[3] == 7 and np.isnan(np.delete(s, 3)).all()
s = pb([11, 10, 12, 10, 9], [11, 8, 9, 7, 9], [11, 9, 11, 9, 11]); assert np.isnan(s[2]) and s[4] == 7      # bearish cross, then the real one
assert np.isnan(pb([11, 10, 5, 4, 11], [11, 8, 4, 4, 11], [11, 9, 4, 12, 13])).all()                      # closed below SMA75


def sim(o, h, l, c, stop=90, atclose=False, trail=False, risk=0.0):
    n = len(c); st = np.full((n, 1), np.nan); st[0] = stop; y = np.ones((n, 1), bool)
    return X.simulate(col(o), col(h), col(l), col(c), st, y, y, atclose, trail, risk, 0.0, 0, 10, 0.1, False)


f = [100] * 6
t = sim(f, [100, 105, 131, 100, 100, 100], f, f)[2]; assert t[0, 5] == 1 and t[0, 1] == 2 and abs(t[0, 2] - .3) < 1e-9      # 3R
t = sim(f, [100, 105, 131, 100, 100, 100], [100, 100, 89, 100, 100, 100], f)[2]; assert abs(t[0, 2] + .1) < 1e-9          # both: stop
t = sim([100, 100, 80, 80, 80, 80], f, [100, 100, 80, 80, 80, 80], [100, 100, 80, 80, 80, 80])[2]; assert abs(t[0, 2] + .2) < 1e-9   # gap
t = sim(f, [100, 111, 100, 100, 100, 100], [100, 100, 100, 100, 100, 100], f, trail=True)[2]; assert abs(t[0, 2]) < .011 and t[0, 1] == 2
t = sim([100, 100, 120, 140, 140, 140], [100, 110, 130, 150, 140, 140], [100, 100, 120, 141, 139, 139], [100, 110, 130, 145, 139, 139], trail=True)[2]
assert t[0, 5] == 2 and abs(t[0, 2] - .4) < 1e-9                                                     # high 150 less 10
assert abs(sim(f, f, f, f, risk=.02)[1][2] - .2) < 1e-9 and abs(sim(f, f, f, f, stop=95, risk=.02)[1][2] - .4) < 1e-9       # the video's 2% sizes
assert sim(f, f, f, f, atclose=True)[2][0, 0] == 0

x = 100 * np.exp(np.r_[np.arange(150) * .004, 150 * .004 + np.array([-.02, -.03, -.02, .01, .02, .03])])
c = pd.DataFrame({"A": x}); P = {"Close": c, "Open": c.shift(1).fillna(100), "Low": c * .995, "High": c * 1.005, "member": c.notna()}
lv = X.signals(P)[0][:, 0]; k = np.flatnonzero(~np.isnan(lv)); assert list(k) == [153] and abs(lv[153] - x[151] * .995) < 1e-9
assert np.array_equal(X.signals({n: v.iloc[:154] for n, v in P.items()})[0][:, 0], lv[:154], equal_nan=True)                # past prices only
print("ok")

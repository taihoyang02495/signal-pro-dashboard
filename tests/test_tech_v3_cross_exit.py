"""H5: SMA20/120 cross entry, SMA20/50 cross exit (synthetic prices)."""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "research", "harness"))
import tech_v3_cross_exit as X  # noqa: E402


def sim(path, buy, exit_, pull=(), parts=1):
    c = np.array(path, float)[:, None]
    m = lambda d: np.isin(np.arange(len(c)), d)[:, None]
    return X.simulate(c, c, m(buy), m(exit_), m(pull), m(range(99)), m(range(99)), parts, 0.0, 0, 10, False, 0.1)


eq, inv, t = sim([100, 100, 120, 150, 120, 90], (0,), (3,))
assert len(t) == 1 and t[0, 0] == 1 and t[0, 1] == 4 and abs(t[0, 2] - .2) < 1e-9 and abs(t[0, 3] - .5) < 1e-9   # next-open fills
assert abs(eq[-1] - 1.02) < 1e-9                                            # a tenth of the book
assert len(sim([100, 100, 120, 150, 120, 90, 95, 99], (0, 5), (3,))[2]) == 2
assert abs(sim([100] * 6, (0,), (), pull=(1, 2, 3, 4), parts=3)[1][-1] - .1) < 1e-9        # three parts, never a fourth

# signals: entry, exit and re-entry come from the moving averages and only from past prices
x = np.r_[np.linspace(100, 80, 150), np.linspace(80, 140, 120), np.linspace(140, 130, 22), np.linspace(130, 200, 133), np.linspace(200, 90, 120)]
P = {"Close": pd.DataFrame({"A": x})}
b, e, _ = X.signals(P, "x50"); br, _, _ = X.signals(P, "x50_re")
s = {n: P["Close"].A.rolling(n).mean() for n in (20, 50, 120)}
first = int(np.flatnonzero(b.A)[0]); assert s[20][first] > s[120][first] and s[20][first - 1] <= s[120][first - 1]
ex = [i for i in np.flatnonzero(e.A) if i > first][0]; assert s[20][ex] < s[50][ex] and s[20][ex] > s[120][ex]   # leaves before the 20/120 cross
re = [i for i in np.flatnonzero(br.A) if i > ex]; assert re and not b.A[re[0]]
cut = {"Close": P["Close"].iloc[:300]}
assert all(u.iloc[:300].equals(w) for u, w in zip(X.signals(P, "x50_re"), X.signals(cut, "x50_re")))
print("ok")

"""H4 weight rules: 4-state badge, drawdown steps, no look-ahead, costs, weekly check (synthetic prices)."""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "research", "harness"))
import tech_v3_risk_overlay as R  # noqa: E402


def panel(path):
    i = pd.bdate_range("2020-01-06", periods=len(path)); c = pd.DataFrame({"A": np.array(path, float)}, index=i)
    return {"Close": c, "Open": c, "High": c * 1.001, "Low": c * .999, "member": c > 0}


up = list(np.linspace(100, 200, 300)); down = list(np.linspace(200, 100, 100))
P = panel(up + down)
w = R.weights(P, "badge_20_120", False)[:, 0]
assert w[299] == 1 and w[-1] == 0 and .5 in w[300:]                         # green -> yellow -> red
# drawdown steps: half at -10%, out at -20%
c = P["Close"]["A"].to_numpy(); d = R.weights(P, "dd_50", False)[:, 0]
assert c[300 + np.argmax(d[300:] == .5)] <= 180 < c[299 + np.argmax(d[300:] == .5)]
assert c[300 + np.argmax(d[300:] == 0)] <= 160 < c[299 + np.argmax(d[300:] == 0)]
# signal at close t earns nothing before the open of t+1
ww = np.zeros((4, 1)); ww[1:] = 1
r, _ = R.sleeve(panel([100, 110, 121, 133.1]), ww, 0.0)
assert r[1, 0] == 0 and abs(r[2, 0]) < 1e-9 and abs(r[3, 0] - .1) < 1e-9     # open == close here: entry at 121
assert R.sleeve(panel([100, 100, 100, 100]), ww, 0.01)[0].sum() < -.009
# weekly check changes weight only on the last session of a week
wk = R.weights(P, "px_20_120", True)[:, 0]; ch = np.flatnonzero(np.diff(wk) != 0) + 1
assert len(ch) and all(P["Close"].index[i].dayofweek == 4 for i in ch)
# every rule gives weights in [0, 1] and never uses later data
Q = {k: v.iloc[:350] for k, v in P.items()}
for rule in R.RULES:
    a, b = R.weights(P, rule, False), R.weights(Q, rule, False)
    assert a.min() >= 0 and a.max() <= 1 and np.allclose(a[:350], b), rule
print("ok")

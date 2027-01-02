"""H3 simulator: profit floor, trailing stop, buy-back cycle, extra parts, market filter (synthetic prices)."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "research", "harness"))
import tech_v3_trend_ride as R  # noqa: E402


def sim(path, st, pull=(), ss=None, mok=True):
    c = np.array(path, float)[:, None]; z = np.zeros(c.shape, bool)
    cr, pu = z.copy(), z.copy(); cr[0] = True; pu[list(pull)] = True
    s = np.full(c.shape, 2.0) if ss is None else np.array(ss, float)[:, None]
    return R.simulate(c, c, s, np.full(c.shape, 1.0), cr, pu, ~z, ~z, np.full(len(c), mok), R.STRUCT.index(st), 0.0, 0, 10, False, 0.1)


# +40% then back: trail30 rides it down to the 15% stop, floor leaves with a gain
p = [100, 100, 140, 120, 112, 112, 84, 84]
a, b = sim(p, "trail30")[2], sim(p, "floor")[2]
assert abs(a[0, 2] + .16) < 1e-9 and abs(b[0, 2] - .12) < 1e-9 and b[0, 1] == 5
# a big winner is not cut by the floor before the 30% trailing stop
p = [100, 100, 200, 400, 300, 290, 275, 275]
assert sim(p, "floor")[2][0, 1] == 7 and abs(sim(p, "floor")[2][0, 2] - 1.75) < 1e-9
# cycle: sells half below the short SMA, buys the same shares back
p = [100, 100, 130, 125, 125, 130, 130, 160, 160]
t = sim(p, "cycle", pull=(5,), ss=[2, 2, 2, 126, 2, 2, 2, 2, 2])[2]
h = sim(p, "floor", pull=())[2]
assert len(t) == 1 and abs(t[0, 2] * t[0, 4] - (h[0, 2] - .025) * h[0, 4]) < 1e-4           # cost of the round trip 125 -> 130 on half
# press: a fourth and fifth part only once up 30%
up = [100, 100, 101, 102, 150, 160, 170, 180, 190, 190]
assert sim(up, "press", pull=range(2, 9))[2][0, 4] > 1.5 * sim(up, "floor", pull=range(2, 9))[2][0, 4]
# market filter blocks buying
assert len(sim(up, "floor", mok=False)[2]) == 0
print("ok")

"""H2 simulator: cross entry, pullback adds, each exit family, re-entry (synthetic prices)."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "research", "harness"))
import tech_v3_exits as X  # noqa: E402


def sim(path, ex, pull=(), cross=(0,), re=0, s20=None, s120=None):
    c = np.array(path, float)[:, None]; z = np.zeros(c.shape, bool)
    cr, pu = z.copy(), z.copy(); cr[list(cross)] = True; pu[list(pull)] = True
    a = np.full(c.shape, 1.0)
    f = lambda v, d: np.array(v, float)[:, None] if v is not None else np.full(c.shape, d)
    return X.simulate(c, c, f(s20, 2.0), f(s120, 1.0), a, a * 2, cr, pu, ~z, ~z, X.EXITS.index(ex), re, 0.0, 0, 10, False, 0.1)[1]


up = [100, 100, 110, 110, 120, 120, 120]
assert abs(sim(up, "none")[0, 4] - 0.1 / 3) < 1e-9                       # one part only
assert 0.099 < sim(up, "none", pull=(2, 4))[0, 4] < 0.102                # three parts
assert sim(up, "none", pull=(2, 3, 4, 5))[0, 4] < 0.102                  # never a fourth
t = sim([100, 100, 84, 80, 80], "none"); assert t[0, 1] == 3 and abs(t[0, 2] + .2) < 1e-9      # 15% stop, next open
t = sim([100, 100, 200, 158, 150, 300], "trail20"); assert t[0, 1] == 4 and abs(t[0, 2] - .5) < 1e-9
t = sim([100, 100, 200, 158, 150, 300], "trail40"); assert t[0, 2] > 1.9
t = sim([100, 100, 130, 130, 130, 130], "dead", s20=[2, 2, 2, .5, .5, .5]); assert t[0, 1] == 4
t = sim([100, 100, 130.01, 130.01, 160.01, 160.01, 100, 100], "ladder3"); assert abs(t[0, 2] - .3) < 1e-3     # (30+60+0)/3
t = sim([100, 100, 140, 140, 118, 118, 100, 100], "lock3"); assert .15 < t[0, 2] < .3
t = sim([100, 100, 200, 158, 150, 150, 160, 170], "trail20", pull=(5,), re=1); assert len(t) == 2
t = sim([100, 100, 200, 158, 150, 150, 160, 170], "trail20", pull=(5,), re=0); assert len(t) == 1
print("ok")

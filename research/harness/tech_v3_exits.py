"""Technical v3 - amendment H2: exit rules for "SMA20/120 cross + pullback adds".

Pre-registration: research/results/technical_v3_prereg_H2_exit_rules.md
  python tech_v3_exits.py --root .../signal-pro --out OUT --market US            # grid on 2010-18 and 2019-22
  python tech_v3_exits.py --root ... --out OUT --market US --test EXIT:REENTRY   # TEST, once
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tech_v3 as T  # noqa: E402
import tech_v3_trading as H  # noqa: E402

N_TRIALS = 405
EXITS = ("ma120", "dead", "slope", "trail20", "trail30", "trail40", "atr5", "atr10", "lock3", "ladder3", "runner3",
         "steps3", "none")
STOP = 0.15


@H.njit
def simulate(O, C, S20, S120, SLP, ATR, CROSS, PULL, MEM, UP, ex, reentry, side, seed, nmax, control, slot):
    """Equity by day; trades[n,5] = entry day, exit day, pnl / max cost, peak pnl / max cost, max cost."""
    np.random.seed(seed)
    nT, nN = C.shape
    last = np.full(nN, -1)
    for j in range(nN):
        for t in range(nT):
            if not np.isnan(C[t, j]):
                last[j] = t
    sh = np.zeros(nN); px = np.zeros(nN); spent = np.zeros(nN); got = np.zeros(nN); basis = np.zeros(nN)
    maxb = np.zeros(nN); peakc = np.zeros(nN); peakg = np.zeros(nN); day0 = np.zeros(nN); held = np.zeros(nN)
    f = np.zeros((nN, 2)); sold = np.zeros(nN); nb = np.zeros(nN); ob = np.zeros(nN); os_ = np.zeros(nN)
    live = np.zeros(nN)                                       # sold, and SMA20 still above SMA120 since
    cash, eq = 1.0, np.zeros(nT)
    out = np.zeros((100000, 5)); k = 0
    for t in range(nT):
        for j in range(nN):
            if os_[j] > 0 and held[j] == 1:
                p = O[t, j] if not np.isnan(O[t, j]) else C[t, j]
                if np.isnan(p):
                    continue
                q = sh[j] * os_[j]
                cash += q * p * (1 - side); got[j] += q * p * (1 - side); basis[j] *= 1 - os_[j]; sh[j] -= q
                if os_[j] >= 1:
                    out[k, 0] = day0[j]; out[k, 1] = t; out[k, 2] = (got[j] - spent[j]) / maxb[j]
                    out[k, 3] = peakg[j]; out[k, 4] = maxb[j]; k += 1
                    held[j] = 0; sh[j] = 0; live[j] = 1
                os_[j] = 0
        e0 = eq[t - 1] if t else 1.0
        for j in range(nN):
            if ob[j] > 0:
                p = O[t, j] if not np.isnan(O[t, j]) else C[t, j]
                v = min(ob[j] * slot * e0, cash)
                if not np.isnan(p) and v > 1e-4 * e0:
                    if held[j] == 0:
                        held[j] = 1; spent[j] = 0; got[j] = 0; basis[j] = 0; maxb[j] = 0; peakc[j] = p; peakg[j] = 0
                        day0[j] = t; f[j, 0] = 0; f[j, 1] = 0; sold[j] = 0; nb[j] = 0; sh[j] = 0; px[j] = p
                    sh[j] += v * (1 - side) / p; cash -= v; spent[j] += v; basis[j] += v; nb[j] += 1
                    maxb[j] = max(maxb[j], basis[j])
                ob[j] = 0
        v, n = cash, 0
        for j in range(nN):
            if held[j] == 1:
                if not np.isnan(C[t, j]):
                    px[j] = C[t, j]
                v += sh[j] * px[j]; n += 1
        eq[t] = v
        for j in range(nN):
            if live[j] == 1 and S20[t, j] < S120[t, j]:
                live[j] = 0
            if held[j] == 0:
                continue
            if t >= last[j] or t == nT - 1:
                cash += sh[j] * px[j] * (1 - side); got[j] += sh[j] * px[j] * (1 - side)
                out[k, 0] = day0[j]; out[k, 1] = t; out[k, 2] = (got[j] - spent[j]) / maxb[j]
                out[k, 3] = peakg[j]; out[k, 4] = maxb[j]; k += 1
                held[j] = 0; sh[j] = 0
                continue
            c = C[t, j]
            if np.isnan(c):
                continue
            peakc[j] = max(peakc[j], c)
            u = c * sh[j] / basis[j] - 1                      # gain on shares still held
            g = (got[j] + sh[j] * c - spent[j]) / maxb[j]     # gain of the whole trade
            peakg[j] = max(peakg[j], g)
            dd = c / peakc[j] - 1
            dead = S20[t, j] < S120[t, j]
            allout, fire = u <= -STOP, 0.0
            if ex == 0:
                allout = allout or c < S120[t, j]
            elif ex == 1:
                allout = allout or dead
            elif ex == 2:
                allout = allout or (c < S120[t, j] and SLP[t, j] < 0)
            elif ex <= 5:
                allout = allout or dd <= -(0.2 + 0.1 * (ex - 3)) + 1e-12
            elif ex <= 7:
                allout = allout or c < peakc[j] - (5 if ex == 6 else 10) * ATR[t, j]
            elif ex == 8:
                allout = allout or dead or (peakg[j] >= 0.2 and g <= 0.5 * peakg[j])
                if f[j, 0] == 0 and u >= 0.3:
                    f[j, 0] = 1; fire += 1
                if f[j, 1] == 0 and peakg[j] >= 0.2 and g <= peakg[j] * 2 / 3:
                    f[j, 1] = 1; fire += 1
            elif ex == 9:
                allout = allout or dead
                if f[j, 0] == 0 and u >= 0.3:
                    f[j, 0] = 1; fire += 1
                if f[j, 1] == 0 and u >= 0.6:
                    f[j, 1] = 1; fire += 1
            elif ex == 10:
                allout = allout or dead
                if f[j, 0] == 0 and u >= 0.3:
                    f[j, 0] = 1; fire += 1
                if f[j, 1] == 0 and peakg[j] >= 0.3 and g <= 0.5 * peakg[j]:
                    f[j, 1] = 1; fire += 1
            elif ex == 11:
                allout = allout or dead
                if f[j, 0] == 0 and c < S120[t, j]:
                    f[j, 0] = 1; fire += 1
                if f[j, 1] == 0 and dd <= -0.3:
                    f[j, 1] = 1; fire += 1
            if allout:
                os_[j] = 1
            elif fire > 0:
                os_[j] = fire / (3 - sold[j]); sold[j] += fire
            elif sold[j] == 0 and nb[j] < 3 and PULL[t, j]:
                ob[j] = 1.0 / 3
        free = nmax - n
        if free > 0 and t < nT - 1:
            ok = np.zeros(nN, np.bool_); ns = 0
            for j in range(nN):
                if MEM[t, j] and held[j] == 0 and last[j] > t + 1:
                    ok[j] = CROSS[t, j] or (reentry == 1 and live[j] == 1 and PULL[t, j])
                    ns += ok[j]
            if control and ns > 0:                            # same day, same number, any uptrend name not held
                for j in range(nN):
                    ok[j] = MEM[t, j] and UP[t, j] and held[j] == 0 and last[j] > t + 1
            cand = np.flatnonzero(ok)
            np.random.shuffle(cand)
            for j in cand[:min(ns, free)]:
                ob[j] = 1.0 / 3
    return eq, out[:k]


class Book:
    def __init__(self, P, mk):
        self.M = H.Market(P, mk)
        c, s20, s120 = P["Close"], self.M.f["s20"], self.M.f["s120"]
        self.slp = s120 - s120.shift(20)
        self.pull = (c > s20) & (c.shift(1) < s20.shift(1)) & (s20 > s120) & (c > s120)

    def run(self, ex, re, period, seed, control=False, name=None):
        P, f, i = self.M.P, self.M.f, self.M.P["Close"].index
        a, z = i.searchsorted(pd.Timestamp(period[0])), i.searchsorted(pd.Timestamp(period[1]), side="right")
        v = lambda d: (d if name is None else d[[name]]).iloc[a:z].to_numpy()
        mem = P["member"] if name is None else P["Close"].notna()
        n, slot = (10, 0.1) if name is None else (1, 1.0)
        eq, tr = simulate(v(P["Open"]), v(P["Close"]), v(f["s20"]), v(f["s120"]), v(self.slp), v(f["atr"]),
                          v(f["cross"]), v(self.pull), v(mem), v(f["up"]), EXITS.index(ex), int(re), self.M.side, seed, n,
                          control, slot)
        return pd.Series(eq, index=i[a:z]).pct_change().fillna(eq[0] - 1), tr


def cell(B, ex, re, per, seeds):
    runs = [B.run(ex, re, per, s) for s in range(seeds)]
    sc = [H.scale_of(r) for r, _ in runs]
    raw = pd.DataFrame([H.perf(r) for r, _ in runs])
    return {"exit": ex, "reentry": int(re), "score": np.mean([H.perf(r, s)["cagr"] for (r, _), s in zip(runs, sc)]),
            "scale": np.mean(sc), **raw.mean().to_dict(), **H.trade_summary(np.vstack([t for _, t in runs]))}


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--root", required=True); a.add_argument("--out", required=True)
    a.add_argument("--market", required=True); a.add_argument("--test", nargs="*")
    a = a.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    B = Book(H.load(a.root, a.market), a.market)
    path = os.path.join(a.out, f"H2_{a.market}_grid.csv")
    if not a.test:
        rows = [{"period": p, **cell(B, e, r, T.SPLITS[p], 20)} for p in ("TRAIN", "VAL") for e in EXITS for r in (0, 1)]
        pd.DataFrame(rows).to_csv(path, index=False)
        return
    g = pd.read_csv(path); out = {}
    per = T.SPLITS["TEST"]
    ew_sc = min(H.scale_of(B.M.ew(T.SPLITS[p])) for p in ("TRAIN", "VAL"))
    for spec in a.test:
        ex, re = spec.split(":"); re = int(re)
        sc = float(g[(g.exit == ex) & (g.reentry == re)]["scale"].mean())
        res = {"scale": sc}; mean = {}
        for lab, ctl in (("rule", False), ("random_uptrend", True)):
            runs = [B.run(ex, re, per, s, ctl) for s in range(50)]
            R = pd.concat([r for r, _ in runs], axis=1); mean[lab] = R.mean(axis=1)
            p = pd.DataFrame([H.perf(R.iloc[:, i], sc) for i in range(50)]); u = pd.DataFrame([H.perf(R.iloc[:, i]) for i in range(50)])
            res[lab] = {"cagr": p.cagr.median(), "p10": p.cagr.quantile(.1), "p90": p.cagr.quantile(.9), "mdd": p.mdd.median(),
                        "cagr_unscaled": u.cagr.median(), "mdd_unscaled": u.mdd.median(), **H.trade_summary(np.vstack([t for _, t in runs]))}
        x = (mean["rule"] - mean["random_uptrend"]) * sc
        res["excess"] = {"ann": T.ann_excess(x, 252), "ci": T.block_bootstrap_ci(x, block=21, ppy=252), "dsr": T.deflated_sharpe(x, N_TRIALS)}
        out[spec] = res
    ew = B.M.ew(per); out["ew"] = H.perf(ew); out["ew_scaled"] = H.perf(ew, ew_sc)
    with open(os.path.join(a.out, f"H2_{a.market}_test.json"), "w") as f:
        json.dump(out, f, indent=1, default=float)


if __name__ == "__main__":
    main()

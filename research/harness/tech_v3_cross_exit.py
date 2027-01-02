"""Technical v3 - amendment H5: SMA20/120 cross entry, SMA20/50 cross exit.

Pre-registration: research/results/technical_v3_prereg_H5_cross_20_50.md
  python tech_v3_cross_exit.py --root .../signal-pro --out OUT --market US [--names "GOOGL ,NVDA "]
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

N_TRIALS = 990
VARIANTS = ("x50", "x50_re", "x50_3", "x50_re_3", "x120")


@H.njit
def simulate(O, C, BUY, EXIT, PULL, MEM, UP, parts, side, seed, nmax, control, slot):
    """Equity, invested share, trades[n,4] = entry day, exit day, pnl / cost, peak pnl / cost."""
    np.random.seed(seed)
    nT, nN = C.shape
    last = np.full(nN, -1)
    for j in range(nN):
        for t in range(nT):
            if not np.isnan(C[t, j]):
                last[j] = t
    sh = np.zeros(nN); px = np.zeros(nN); cost = np.zeros(nN); peak = np.zeros(nN); day0 = np.zeros(nN); nb = np.zeros(nN)
    ob = np.zeros(nN); os_ = np.zeros(nN)
    cash, eq, inv = 1.0, np.zeros(nT), np.zeros(nT)
    out = np.zeros((100000, 4)); k = 0
    for t in range(nT):
        for j in range(nN):
            if os_[j] == 1:
                p = O[t, j] if not np.isnan(O[t, j]) else C[t, j]
                if np.isnan(p):
                    continue
                got = sh[j] * p * (1 - side); cash += got
                out[k] = np.array([day0[j], t, got / cost[j] - 1, peak[j]]); k += 1
                sh[j] = 0; os_[j] = 0
        e0 = eq[t - 1] if t else 1.0
        for j in range(nN):
            if ob[j] == 1:
                p = O[t, j] if not np.isnan(O[t, j]) else C[t, j]
                v = min(slot * e0 / parts, cash)
                if not np.isnan(p) and v > 1e-4 * e0:
                    if sh[j] == 0:
                        cost[j] = 0; peak[j] = 0; day0[j] = t; nb[j] = 0; px[j] = p
                    sh[j] += v * (1 - side) / p; cash -= v; cost[j] += v; nb[j] += 1
                ob[j] = 0
        hv, n = 0.0, 0
        for j in range(nN):
            if sh[j] > 0:
                if not np.isnan(C[t, j]):
                    px[j] = C[t, j]
                hv += sh[j] * px[j]; n += 1
        eq[t] = cash + hv; inv[t] = hv / eq[t]
        for j in range(nN):
            if sh[j] == 0:
                continue
            peak[j] = max(peak[j], sh[j] * px[j] / cost[j] - 1)
            if t >= last[j] or t == nT - 1:
                got = sh[j] * px[j] * (1 - side); cash += got
                out[k] = np.array([day0[j], t, got / cost[j] - 1, peak[j]]); k += 1
                sh[j] = 0
            elif EXIT[t, j]:
                os_[j] = 1
            elif nb[j] < parts and PULL[t, j]:
                ob[j] = 1
        free = nmax - n
        if free > 0 and t < nT - 1:
            ok = np.zeros(nN, np.bool_)
            for j in range(nN):
                ok[j] = MEM[t, j] and sh[j] == 0 and last[j] > t + 1 and BUY[t, j]
            ns = ok.sum()
            if control and ns > 0:
                for j in range(nN):
                    ok[j] = MEM[t, j] and UP[t, j] and sh[j] == 0 and last[j] > t + 1
            cand = np.flatnonzero(ok)
            np.random.shuffle(cand)
            for j in cand[:min(ns, free)]:
                ob[j] = 1
    return eq, inv, out[:k]


def signals(P, variant):
    c = P["Close"]
    s20, s50, s120 = (c.rolling(n).mean() for n in (20, 50, 120))
    cross = (s20 > s120) & (s20.shift(1) <= s120.shift(1)) & (c > s120)
    dead = s20 < s120
    pull = (c > s20) & (c.shift(1) < s20.shift(1)) & (s20 > s120) & (c > s120)
    if variant == "x120":
        return cross, dead, pull
    down = (s20 < s50) & (s20.shift(1) >= s50.shift(1))
    back = (s20 > s50) & (s20.shift(1) <= s50.shift(1)) & (s20 > s120)
    return (cross | back if "_re" in variant else cross), down | dead, pull


class Book:
    def __init__(self, P, mk):
        self.M, self.P = H.Market(P, mk), P
        self.sig = {v: signals(P, v) for v in VARIANTS}

    def run(self, variant, period, seed=0, control=False, name=None):
        P, i = self.P, self.P["Close"].index
        a, z = i.searchsorted(pd.Timestamp(period[0])), i.searchsorted(pd.Timestamp(period[1]), side="right")
        v = lambda d: (d if name is None else d[[name]]).iloc[a:z].to_numpy()
        mem = P["member"] if name is None else P["Close"].notna()
        n, slot = (10, 0.1) if name is None else (1, 1.0)
        b, x, p = self.sig[variant]
        eq, inv, tr = simulate(v(P["Open"]), v(P["Close"]), v(b), v(x), v(p), v(mem), v(self.M.f["up"]),
                               3 if variant.endswith("_3") else 1, self.M.side, seed, n, control, slot)
        return pd.Series(eq, index=i[a:z]).pct_change().fillna(eq[0] - 1), float(inv.mean()), tr


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--root", required=True); a.add_argument("--out", required=True)
    a.add_argument("--market", required=True); a.add_argument("--names", default="")
    a = a.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    B = Book(H.load(a.root, a.market), a.market)
    rows, ex = [], {}
    for p, per in T.SPLITS.items():
        ew = B.M.ew(per)
        rows.append({"period": p, "variant": "EW", **H.perf(ew), "vol": ew.std() * 252 ** .5, "invested": 1.0})
        seeds = 50 if p == "TEST" else 20
        for v in VARIANTS:
            mean = {}
            for ctl in (False, True):
                runs = [B.run(v, per, s, ctl) for s in range(seeds)]
                q = pd.DataFrame([{**H.perf(r), "vol": r.std() * 252 ** .5, "invested": i} for r, i, _ in runs]).median()
                mean[ctl] = pd.concat([r for r, _, _ in runs], axis=1).mean(axis=1)
                rows.append({"period": p, "variant": v + (":random" if ctl else ""), **q.to_dict(),
                             **H.trade_summary(np.vstack([t for _, _, t in runs]))})
            if p == "TEST":
                x = mean[False] - mean[True]
                ex[v] = {"ann": T.ann_excess(x, 252), "ci": T.block_bootstrap_ci(x, block=21, ppy=252), "dsr": T.deflated_sharpe(x, N_TRIALS)}
    pd.DataFrame(rows).to_csv(os.path.join(a.out, f"H5_{a.market}.csv"), index=False)
    with open(os.path.join(a.out, f"H5_{a.market}_excess.json"), "w") as f:
        json.dump(ex, f, indent=1, default=float)
    one, per = [], ("2010-01-01", "2026-12-04")
    for pre in filter(None, a.names.split(",")):
        n = next(k for k in B.P["Close"].columns if k.startswith(pre))
        h = B.P["Close"][n].loc[per[0]:per[1]].pct_change(fill_method=None).fillna(0.0)
        one.append({"name": n, "variant": "hold", **H.perf(h)})
        for v in VARIANTS:
            r, i, t = B.run(v, per, name=n)
            one.append({"name": n, "variant": v, **H.perf(r), "invested": i, "trades": len(t), "hit": (t[:, 2] > 0).mean()})
    pd.DataFrame(one).to_csv(os.path.join(a.out, f"H5_{a.market}_names.csv"), index=False)


if __name__ == "__main__":
    main()

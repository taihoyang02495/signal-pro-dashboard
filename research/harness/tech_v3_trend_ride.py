"""Technical v3 - amendment H3: trend riding with a profit floor, other SMA lengths.

Pre-registration: research/results/technical_v3_prereg_H3_trend_ride.md
  python tech_v3_trend_ride.py --root R --out OUT --market US --period TRAIN          # grid
  python tech_v3_trend_ride.py --root R --out OUT --market US --test 20/120:floor:0   # TEST, once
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

N_TRIALS = 867
PAIRS = ((10, 60), (20, 60), (10, 120), (20, 120), (50, 120), (10, 200), (20, 200), (50, 200), (10, 250), (20, 250), (50, 250))
STRUCT = ("trail30", "runner3", "mix", "floor", "floordead", "cycle", "press")
STOP, ARM, KEEP = 0.15, 0.30, 1 / 3


@H.njit
def simulate(O, C, SS, SL, CROSS, PULL, MEM, UP, MOK, ex, side, seed, nmax, control, slot):
    """Equity, invested share by day; trades[n,5] = entry, exit, pnl / max cost, peak gain, max cost."""
    np.random.seed(seed)
    nT, nN = C.shape
    last = np.full(nN, -1)
    for j in range(nN):
        for t in range(nT):
            if not np.isnan(C[t, j]):
                last[j] = t
    sh = np.zeros(nN); px = np.zeros(nN); spent = np.zeros(nN); got = np.zeros(nN); basis = np.zeros(nN)
    maxb = np.zeros(nN); peakc = np.zeros(nN); peakg = np.zeros(nN); peakp = np.zeros(nN); armed = np.zeros(nN)
    day0 = np.zeros(nN); held = np.zeros(nN); f = np.zeros((nN, 2)); sold = np.zeros(nN); nb = np.zeros(nN)
    ob = np.zeros(nN); os_ = np.zeros(nN); live = np.zeros(nN); away = np.zeros(nN); back = np.zeros(nN)
    cash, eq, inv = 1.0, np.zeros(nT), np.zeros(nT)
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
                elif ex == 5:
                    away[j] = q                               # shares to buy back
                os_[j] = 0
        e0 = eq[t - 1] if t else 1.0
        for j in range(nN):
            if ob[j] > 0:
                p = O[t, j] if not np.isnan(O[t, j]) else C[t, j]
                v = min(away[j] * p if back[j] == 1 else ob[j] * slot * e0, cash)
                if not np.isnan(p) and v > 1e-4 * e0:
                    if held[j] == 0:
                        held[j] = 1; spent[j] = 0; got[j] = 0; basis[j] = 0; maxb[j] = 0; peakc[j] = p; peakg[j] = 0
                        peakp[j] = 0; armed[j] = 0; away[j] = 0
                        day0[j] = t; f[j, 0] = 0; f[j, 1] = 0; sold[j] = 0; nb[j] = 0; sh[j] = 0; px[j] = p
                    sh[j] += v * (1 - side) / p; cash -= v; spent[j] += v; basis[j] += v
                    if back[j] == 1:
                        away[j] = 0
                    else:
                        nb[j] += 1
                    maxb[j] = max(maxb[j], basis[j])
                ob[j] = 0; back[j] = 0
        v, n = cash, 0
        for j in range(nN):
            if held[j] == 1:
                if not np.isnan(C[t, j]):
                    px[j] = C[t, j]
                v += sh[j] * px[j]; n += 1
        eq[t] = v; inv[t] = 1 - cash / v
        for j in range(nN):
            dead = SS[t, j] < SL[t, j]
            if live[j] == 1 and dead:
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
            u = c * sh[j] / basis[j] - 1
            pnl = got[j] + sh[j] * c - spent[j]
            g = pnl / maxb[j]
            peakg[j] = max(peakg[j], g); peakp[j] = max(peakp[j], pnl)
            if g >= ARM:
                armed[j] = 1
            allout, fire = u <= -STOP, 0.0
            if ex != 1 and ex != 4:
                allout = allout or c <= 0.7 * peakc[j] + 1e-12
            else:
                allout = allout or dead
            if ex >= 3 and armed[j] == 1 and pnl <= KEEP * peakp[j]:
                allout = True
            if ex == 1 or ex == 2:
                if f[j, 0] == 0 and u >= 0.3:
                    f[j, 0] = 1; fire += 1
                if ex == 1 and f[j, 1] == 0 and peakg[j] >= 0.3 and g <= 0.5 * peakg[j]:
                    f[j, 1] = 1; fire += 1
            if allout:
                os_[j] = 1
            elif fire > 0:
                os_[j] = fire / (3 - sold[j]); sold[j] += fire
            elif ex == 5 and away[j] == 0 and g >= 0.2 and c < SS[t, j]:
                os_[j] = 0.5
            elif PULL[t, j] and MOK[t]:
                if ex == 5 and away[j] > 0:
                    ob[j] = 1.0; back[j] = 1
                elif sold[j] == 0 and nb[j] < 3:
                    ob[j] = 1.0 / 3
                elif ex == 6 and nb[j] < 5 and g >= ARM:
                    ob[j] = 1.0 / 3
        free = nmax - n
        if free > 0 and t < nT - 1 and MOK[t]:
            ok = np.zeros(nN, np.bool_); ns = 0
            for j in range(nN):
                if MEM[t, j] and held[j] == 0 and last[j] > t + 1:
                    ok[j] = CROSS[t, j] or (live[j] == 1 and PULL[t, j])
                    ns += ok[j]
            if control and ns > 0:
                for j in range(nN):
                    ok[j] = MEM[t, j] and UP[t, j] and held[j] == 0 and last[j] > t + 1
            cand = np.flatnonzero(ok)
            np.random.shuffle(cand)
            for j in cand[:min(ns, free)]:
                ob[j] = 1.0 / 3
    return eq, inv, out[:k]


class Book:
    def __init__(self, P, mk):
        self.P, self.mk = P, mk
        self.side = T.ROUND_TRIP_COST[mk] / 2 + T.SLIPPAGE_PER_SIDE[mk]
        c = P["Close"]; self.c = c
        self.ma = {n: c.rolling(n).mean() for n in sorted({x for p in PAIRS for x in p})}
        r = c.ffill(limit=5).pct_change(fill_method=None).where(P["member"].shift(1).eq(True)).mean(axis=1).fillna(0.0)
        ix = (1 + r).cumprod()
        self.mok = (ix >= ix.rolling(200).mean())
        self.cache = {}

    def sig(self, pair):
        if pair not in self.cache:
            c, s, l = self.c, self.ma[pair[0]], self.ma[pair[1]]
            self.cache = {pair: ((s > l) & (s.shift(1) <= l.shift(1)) & (c > l),
                                 (c > s) & (c.shift(1) < s.shift(1)) & (s > l) & (c > l),
                                 (c > l) & (s > l) & (l > l.shift(20)))}
        return self.cache[pair]

    def run(self, pair, st, filt, period, seed, control=False, name=None):
        i = self.c.index
        a, z = i.searchsorted(pd.Timestamp(period[0])), i.searchsorted(pd.Timestamp(period[1]), side="right")
        v = lambda d: (d if name is None else d[[name]]).iloc[a:z].to_numpy()
        cr, pu, up = self.sig(pair)
        mem = self.P["member"] if name is None else self.c.notna()
        mok = self.mok.iloc[a:z].to_numpy() if filt else np.ones(z - a, bool)
        n, slot = (10, 0.1) if name is None else (1, 1.0)
        eq, inv, tr = simulate(v(self.P["Open"]), v(self.c), v(self.ma[pair[0]]), v(self.ma[pair[1]]), v(cr), v(pu), v(mem),
                               v(up), mok, STRUCT.index(st), self.side, seed, n, control, slot)
        return pd.Series(eq, index=i[a:z]).pct_change().fillna(eq[0] - 1), inv, tr


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--root", required=True); a.add_argument("--out", required=True); a.add_argument("--market", required=True)
    a.add_argument("--period"); a.add_argument("--test", nargs="*")
    a = a.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    B = Book(H.load(a.root, a.market), a.market)
    if a.period:
        rows = []
        for p in PAIRS:
            for st in STRUCT:
                for fl in (0, 1):
                    R = [B.run(p, st, fl, T.SPLITS[a.period], s) for s in range(10)]
                    sc = [H.scale_of(r) for r, _, _ in R]
                    rows.append({"market": a.market, "period": a.period, "sma": f"{p[0]}/{p[1]}", "struct": st, "filter": fl,
                                 "score": np.mean([H.perf(r, x)["cagr"] for (r, _, _), x in zip(R, sc)]), "scale": np.mean(sc),
                                 **pd.DataFrame([H.perf(r) for r, _, _ in R]).mean().to_dict(),
                                 "invested": np.mean([q.mean() for _, q, _ in R]), **H.trade_summary(np.vstack([t for _, _, t in R]))})
        pd.DataFrame(rows).to_csv(os.path.join(a.out, f"H3_{a.market}_{a.period}.csv"), index=False)
        return
    g = pd.concat([pd.read_csv(os.path.join(a.out, f"H3_{a.market}_{p}.csv")) for p in ("TRAIN", "VAL")])
    M = H.Market(B.P, a.market); per = T.SPLITS["TEST"]; out = {}
    for spec in a.test:
        sma, st, fl = spec.split(":"); pair = tuple(int(x) for x in sma.split("/")); fl = int(fl)
        sc = float(g[(g.sma == sma) & (g.struct == st) & (g["filter"] == fl)]["scale"].mean())
        res, mean = {"scale": sc}, {}
        for lab, ctl in (("rule", False), ("random_uptrend", True)):
            runs = [B.run(pair, st, fl, per, s, ctl) for s in range(50)]
            R = pd.concat([r for r, _, _ in runs], axis=1); mean[lab] = R.mean(axis=1)
            p = pd.DataFrame([H.perf(R.iloc[:, i], sc) for i in range(50)]); u = pd.DataFrame([H.perf(R.iloc[:, i]) for i in range(50)])
            res[lab] = {"cagr": p.cagr.median(), "p10": p.cagr.quantile(.1), "p90": p.cagr.quantile(.9), "mdd": p.mdd.median(),
                        "cagr_unscaled": u.cagr.median(), "mdd_unscaled": u.mdd.median(),
                        "invested": np.mean([q.mean() for _, q, _ in runs]), **H.trade_summary(np.vstack([t for _, _, t in runs]))}
        x = (mean["rule"] - mean["random_uptrend"]) * sc
        res["excess"] = {"ann": T.ann_excess(x, 252), "ci": T.block_bootstrap_ci(x, block=21, ppy=252), "dsr": T.deflated_sharpe(x, N_TRIALS)}
        out[spec] = res
    sc = np.mean([H.scale_of(M.ew(T.SPLITS[p])) for p in ("TRAIN", "VAL")])
    out["ew"], out["ew_scaled"] = H.perf(M.ew(per)), H.perf(M.ew(per), sc)
    with open(os.path.join(a.out, f"H3_{a.market}_test.json"), "w") as f:
        json.dump(out, f, indent=1, default=float)


if __name__ == "__main__":
    main()

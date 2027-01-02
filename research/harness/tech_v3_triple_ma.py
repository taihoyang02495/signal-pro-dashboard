"""Technical v3 - amendment H7: SMA5/25/75 pullback ("Testa" video).

Pre-registration: research/results/technical_v3_prereg_H7_triple_ma.md
  python tech_v3_triple_ma.py --root .../signal-pro --out OUT --market KR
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

N_TRIALS = 1017
VARIANTS = ("t3", "t3_close", "trail", "t3_risk2", "t3_strong")


@H.njit
def pullbacks(O, L, C, S5, S75, TREND, ORDER):
    """Stop level on signal days (NaN elsewhere)."""
    out = np.full(C.shape, np.nan)
    for j in range(C.shape[1]):
        on, low, p = False, 0.0, -1                           # p = previous day with a price
        for t in range(C.shape[0]):
            c = C[t, j]
            if np.isnan(c) or np.isnan(S75[t, j]):
                continue
            if on:
                low = min(low, L[t, j])
                if c < S75[t, j]:
                    on = False
                elif c > S5[t, j] and C[p, j] <= S5[p, j] and c > O[t, j]:
                    if ORDER[t, j]:
                        out[t, j] = low
                    on = False
            elif p >= 0 and c < S5[t, j] and C[p, j] >= S5[p, j] and TREND[p, j] and c >= S75[t, j]:
                on, low = True, L[t, j]
            p = t
    return out


def signals(P):
    c = P["Close"]
    s5, s25, s75 = (c.rolling(n).mean() for n in (5, 25, 75))
    order = (s5 > s25) & (s25 > s75) & (s75 > s75.shift(1))
    trend = order & (s5 > s5.shift(1)) & (s25 > s25.shift(1))
    lv = pullbacks(*(x.to_numpy() for x in (P["Open"], P["Low"], c, s5, s75, trend, order)))
    strong = c.pct_change(20, fill_method=None).where(P["member"]).rank(axis=1, pct=True) >= 0.8
    return lv, np.where(strong, lv, np.nan), (order & (c > s5)).to_numpy()


@H.njit
def simulate(O, HI, LO, C, STOP, POOL, MEM, atclose, trail, risk, side, seed, nmax, slot, control):
    """Equity, invested share, trades[n,6] = entry day, exit day, return, name, stop distance, exit kind (1 target, 2 stop, 3 end)."""
    np.random.seed(seed)
    nT, nN = C.shape
    last = np.full(nN, -1)
    for j in range(nN):
        for t in range(nT):
            if not np.isnan(C[t, j]):
                last[j] = t
    sh = np.zeros(nN); px = np.zeros(nN); cost = np.zeros(nN); day0 = np.zeros(nN); stop = np.zeros(nN); R = np.zeros(nN); ent = np.zeros(nN)
    hh = np.zeros(nN); ob = np.zeros(nN); lv = np.zeros(nN)
    cash, eq, inv = 1.0, np.zeros(nT), np.zeros(nT)
    out = np.zeros((300000, 6)); k = 0
    for t in range(nT):
        e0 = eq[t - 1] if t else 1.0
        for phase in range(2):                                # 0 open and intraday, 1 close
            if phase == 1:
                n = (sh > 0).sum()
                if nmax - n > 0 and t < nT - 1:
                    ok = np.zeros(nN, np.bool_)
                    for j in range(nN):
                        ok[j] = MEM[t, j] and sh[j] == 0 and last[j] > t + 1 and STOP[t, j] < C[t, j]
                    cand = np.flatnonzero(ok); np.random.shuffle(cand); cand = cand[:nmax - n]
                    w = np.array([1 - STOP[t, j] / C[t, j] for j in cand])
                    if control and len(cand) > 0:
                        for j in range(nN):
                            ok[j] = MEM[t, j] and POOL[t, j] and sh[j] == 0 and last[j] > t + 1
                        cand = np.flatnonzero(ok); np.random.shuffle(cand); cand = cand[:len(w)]
                    for i in range(len(cand)):
                        ob[cand[i]] = w[i]; lv[cand[i]] = C[t, cand[i]] * (1 - w[i])
            if (phase == 1) == atclose:
                for j in range(nN):
                    if ob[j] > 0:
                        p = C[t, j] if atclose or np.isnan(O[t, j]) else O[t, j]
                        if p > lv[j]:
                            v = min(slot * e0 if risk == 0 else risk * e0 / (1 - lv[j] / p), cash)
                            if v > 1e-6 * e0:
                                sh[j] = v * (1 - side) / p; cash -= v; cost[j] = v; day0[j] = t; px[j] = p; ent[j] = p; hh[j] = p
                                stop[j] = lv[j]; R[j] = p - lv[j]
                        ob[j] = 0
            if phase == 0:
                for j in range(nN):
                    if sh[j] == 0 or np.isnan(C[t, j]):
                        continue
                    o = C[t, j] if np.isnan(O[t, j]) else O[t, j]
                    tgt = ent[j] + 3 * R[j]
                    p, kind = 0.0, 0
                    if not trail and o >= tgt:
                        p, kind = o, 1
                    elif o <= stop[j]:
                        p, kind = o, 2
                    elif LO[t, j] <= stop[j]:
                        p, kind = stop[j], 2
                    elif not trail and HI[t, j] >= tgt:
                        p, kind = tgt, 1
                    elif t >= last[j] or t == nT - 1:
                        p, kind = C[t, j], 3
                    if kind:
                        got = sh[j] * p * (1 - side); cash += got
                        out[k, 0] = day0[j]; out[k, 1] = t; out[k, 2] = got / cost[j] - 1; out[k, 3] = j
                        out[k, 4] = R[j] / ent[j]; out[k, 5] = kind; k += 1
                        sh[j] = 0
                        continue
                    px[j] = C[t, j]; hh[j] = max(hh[j], HI[t, j])
                    if trail and hh[j] >= ent[j] + R[j]:
                        stop[j] = max(stop[j], hh[j] - R[j])
        hv = (sh * px).sum()
        eq[t] = cash + hv; inv[t] = hv / eq[t]
    return eq, inv, out[:k]


class Book:
    def __init__(self, P, mk):
        self.M, self.P = H.Market(P, mk), P
        self.lv, self.strong, self.pool = signals(P)

    def run(self, v, period, seed=0, control=False, nmax=10, slot=0.1, side=None):
        i = self.P["Close"].index
        a, z = i.searchsorted(pd.Timestamp(period[0])), i.searchsorted(pd.Timestamp(period[1]), side="right")
        g = lambda k: self.P[k].iloc[a:z].to_numpy()
        eq, inv, tr = simulate(g("Open"), g("High"), g("Low"), g("Close"), (self.strong if v == "t3_strong" else self.lv)[a:z],
                               self.pool[a:z], g("member"), v == "t3_close", v == "trail", 0.02 if v == "t3_risk2" and nmax <= 10 else 0.0,
                               self.M.side if side is None else side, seed, nmax, slot, control)
        return pd.Series(eq, index=i[a:z]).pct_change().fillna(eq[0] - 1), float(inv.mean()), tr


def stats(tr):
    r = tr[:, 2]
    w, x = r[r > 0], r[r <= 0]
    return {"trades": len(r), "hit": (r > 0).mean(), "avg_win": w.mean(), "avg_loss": x.mean(), "expectancy": r.mean(), "median": np.median(r),
            "days": (tr[:, 1] - tr[:, 0]).mean(), "stop_width": tr[:, 4].mean(), "to_target": (tr[:, 5] == 1).mean()}


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--root", required=True); a.add_argument("--out", required=True); a.add_argument("--market", required=True)
    a = a.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    B = Book(H.load(a.root, a.market), a.market)
    rows, ex = [], {}
    for p, per in {**T.SPLITS, "ALL": ("2010-01-01", "2026-11-30")}.items():
        ew = B.M.ew(per); lev = (1 + ew).cumprod().to_numpy()
        rows.append({"period": p, "variant": "EW", **H.perf(ew), "invested": 1.0})
        seeds = 50 if p == "TEST" else 20
        yrs = len(ew) / 252
        for v in VARIANTS + ("t3_nocost",):
            mean, name, side = {}, ("t3" if v == "t3_nocost" else v), (0.0 if v == "t3_nocost" else None)
            for ctl in (False, True):
                runs = [B.run(name, per, s, ctl, side=side) for s in range(seeds)]
                q = pd.DataFrame([{**H.perf(r), "invested": i, "trades_yr": len(t) / yrs} for r, i, t in runs]).median()
                mean[ctl] = pd.concat([r for r, _, _ in runs], axis=1).mean(axis=1)
                rows.append({"period": p, "variant": v + (":random" if ctl else ""), **q.to_dict(), **stats(np.vstack([t for _, _, t in runs]))})
            _, _, t = B.run(name, per, nmax=100000, slot=1e-5, side=side)
            e, x = t[:, 0].astype(int), t[:, 1].astype(int)
            mk = lev[x] / (lev[e] if v == "t3_close" else np.where(e > 0, lev[np.maximum(e - 1, 0)], 1.0)) - 1
            d = pd.Series(t[:, 2] - mk).groupby(ew.index[e].to_period("M")).mean()
            rows.append({"period": p, "variant": v + ":all", **stats(t), "vs_market": (t[:, 2] - mk).mean(), "t_months": d.mean() / d.std() * len(d) ** .5})
            if p == "TEST":
                y = mean[False] - mean[True]
                ex[v] = {"ann": T.ann_excess(y, 252), "ci": T.block_bootstrap_ci(y, block=21, ppy=252), "dsr": T.deflated_sharpe(y, N_TRIALS)}
    pd.DataFrame(rows).to_csv(os.path.join(a.out, f"H7_{a.market}.csv"), index=False)
    with open(os.path.join(a.out, f"H7_{a.market}_excess.json"), "w") as f:
        json.dump(ex, f, indent=1, default=float)


if __name__ == "__main__":
    main()

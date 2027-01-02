"""Technical v3 - amendment H6: 25-day disparity reversal ("BNF" video).

Pre-registration: research/results/technical_v3_prereg_H6_bnf_disparity.md
  python tech_v3_disparity.py --root .../signal-pro --out OUT --market KR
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

N_TRIALS = 1002
VARIANTS = ("bnf", "bnf_close", "bnf_mkt", "disp85")


@H.njit
def setups(L, WATCH, GO):
    """Stop level on signal days (NaN elsewhere): first GO after WATCH; stop = lowest low from the watch day on."""
    out = np.full(L.shape, np.nan)
    for j in range(L.shape[1]):
        on, low = False, 0.0
        for t in range(L.shape[0]):
            if on:
                if not np.isnan(L[t, j]):
                    low = min(low, L[t, j])
                if GO[t, j]:
                    out[t, j] = low; on = False
            if not on and WATCH[t, j] and not GO[t, j] and not np.isnan(L[t, j]):
                on, low = True, L[t, j]
    return out


def signals(P, variant):
    c = P["Close"]
    disp = c / c.rolling(25).mean()
    d = c.diff()
    g, b = d.clip(lower=0).ewm(alpha=1 / 14, min_periods=14).mean(), (-d.clip(upper=0)).ewm(alpha=1 / 14, min_periods=14).mean()
    rsi = 100 * g / (g + b)
    m = c.ewm(span=12, adjust=False, min_periods=26).mean() - c.ewm(span=26, adjust=False, min_periods=26).mean()
    h = m - m.ewm(span=9, adjust=False, min_periods=9).mean()
    lim = 0.80
    if variant == "bnf_mkt":
        r = c.pct_change(fill_method=None).where(P["member"].shift(1).eq(True)).mean(axis=1).fillna(0.0)
        x = (1 + r).cumprod()
        lim = np.where(x > x.rolling(120).mean(), 0.80, 0.70)[:, None]
    go = (disp >= 0.85) if variant == "disp85" else (h > 0) & (h.shift(1) <= 0)
    return setups(P["Low"].to_numpy(), ((disp < lim) & (rsi <= 30)).to_numpy(), go.to_numpy())


@H.njit
def simulate(O, HI, C, STOP, MEM, atclose, side, seed, nmax, slot, control):
    """Equity, invested share, trades[n,6] = entry day, exit day, return, name, stop distance, exit kind (1 target, 2 stop, 3 end)."""
    np.random.seed(seed)
    nT, nN = C.shape
    last = np.full(nN, -1)
    for j in range(nN):
        for t in range(nT):
            if not np.isnan(C[t, j]):
                last[j] = t
    sh = np.zeros(nN); px = np.zeros(nN); cost = np.zeros(nN); day0 = np.zeros(nN); stop = np.zeros(nN); tgt = np.zeros(nN); wd = np.zeros(nN)
    ob = np.zeros(nN); lv = np.zeros(nN); os_ = np.zeros(nN)
    cash, eq, inv = 1.0, np.zeros(nT), np.zeros(nT)
    out = np.zeros((100000, 6)); k = 0
    for t in range(nT):
        e0 = eq[t - 1] if t else 1.0
        for phase in range(3):                                # 0 open, 1 intraday target, 2 close
            if phase == 2:
                for j in range(nN):                           # stop on the close
                    if sh[j] > 0 and not np.isnan(C[t, j]):
                        px[j] = C[t, j]
                        if C[t, j] < stop[j]:
                            os_[j] = 1
                n = 0
                for j in range(nN):
                    if sh[j] > 0 and not (atclose and os_[j] == 1):
                        n += 1
                if nmax - n > 0 and t < nT - 1:
                    ok = np.zeros(nN, np.bool_)
                    for j in range(nN):
                        ok[j] = MEM[t, j] and sh[j] == 0 and last[j] > t + 1 and STOP[t, j] < C[t, j]
                    cand = np.flatnonzero(ok); np.random.shuffle(cand); cand = cand[:nmax - n]
                    w = np.array([1 - STOP[t, j] / C[t, j] for j in cand])
                    if control and len(cand) > 0:
                        for j in range(nN):
                            ok[j] = MEM[t, j] and sh[j] == 0 and last[j] > t + 1
                        cand = np.flatnonzero(ok); np.random.shuffle(cand); cand = cand[:len(w)]
                    for i in range(len(cand)):
                        ob[cand[i]] = w[i]; lv[cand[i]] = C[t, cand[i]] * (1 - w[i])
            for j in range(nN):                               # sells
                if sh[j] == 0:
                    continue
                p = np.nan; kind = 0
                if phase == 1:
                    if HI[t, j] >= tgt[j]:
                        p = max(tgt[j], O[t, j]) if not np.isnan(O[t, j]) else tgt[j]; kind = 1
                elif phase == 2 and (t >= last[j] or t == nT - 1):
                    p = px[j]; kind = 3
                elif os_[j] == 1 and ((phase == 2) == atclose):
                    p = C[t, j] if atclose or np.isnan(O[t, j]) else O[t, j]; kind = 2
                if kind and not np.isnan(p):
                    got = sh[j] * p * (1 - side); cash += got
                    out[k, 0] = day0[j]; out[k, 1] = t; out[k, 2] = got / cost[j] - 1; out[k, 3] = j; out[k, 4] = wd[j]; out[k, 5] = kind; k += 1
                    sh[j] = 0; os_[j] = 0
            if phase != 1 and (phase == 2) == atclose:        # buys
                for j in range(nN):
                    if ob[j] > 0:
                        p = C[t, j] if atclose or np.isnan(O[t, j]) else O[t, j]
                        if p > lv[j]:
                            w1 = 1 - lv[j] / p
                            v = min(slot * e0 * min(1.0, 0.10 / w1), cash)
                            if v > 1e-6 * e0:
                                sh[j] = v * (1 - side) / p; cash -= v; cost[j] = v; day0[j] = t; px[j] = p
                                stop[j] = lv[j]; tgt[j] = p + 2 * (p - lv[j]); wd[j] = w1
                        ob[j] = 0
        hv = (sh * px).sum()
        eq[t] = cash + hv; inv[t] = hv / eq[t]
    return eq, inv, out[:k]


class Book:
    def __init__(self, P, mk):
        self.M, self.P = H.Market(P, mk), P
        self.sig = {v: signals(P, v) for v in VARIANTS}

    def run(self, v, period, seed=0, control=False, nmax=10, slot=0.1):
        i = self.P["Close"].index
        a, z = i.searchsorted(pd.Timestamp(period[0])), i.searchsorted(pd.Timestamp(period[1]), side="right")
        g = lambda k: self.P[k].iloc[a:z].to_numpy()
        eq, inv, tr = simulate(g("Open"), g("High"), g("Close"), self.sig[v][a:z], g("member"), v == "bnf_close", self.M.side, seed,
                               nmax, slot, control)
        return pd.Series(eq, index=i[a:z]).pct_change().fillna(eq[0] - 1), float(inv.mean()), tr


def stats(tr):
    r = tr[:, 2]
    w, x = r[r > 0], r[r <= 0]
    return {"trades": len(r), "hit": (r > 0).mean(), "avg_win": w.mean(), "avg_loss": x.mean(), "expectancy": r.mean(), "median": np.median(r),
            "days": (tr[:, 1] - tr[:, 0]).mean(), "stop_width": tr[:, 4].mean(), "to_target": (tr[:, 5] == 1).mean(), "stopped": (tr[:, 5] == 2).mean()}


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--root", required=True); a.add_argument("--out", required=True); a.add_argument("--market", required=True)
    a = a.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    B = Book(H.load(a.root, a.market), a.market)
    rows, ex = [], {}
    full = ("2010-01-01", "2026-11-30")
    for p, per in {**T.SPLITS, "ALL": full}.items():
        ew = B.M.ew(per); lev = (1 + ew).cumprod().to_numpy()
        rows.append({"period": p, "variant": "EW", **H.perf(ew), "invested": 1.0})
        seeds = 50 if p == "TEST" else 20
        for v in VARIANTS:
            mean = {}
            for ctl in (False, True):
                runs = [B.run(v, per, s, ctl) for s in range(seeds)]
                q = pd.DataFrame([{**H.perf(r), "invested": i} for r, i, _ in runs]).median()
                mean[ctl] = pd.concat([r for r, _, _ in runs], axis=1).mean(axis=1)
                rows.append({"period": p, "variant": v + (":random" if ctl else ""), **q.to_dict(), **stats(np.vstack([t for _, _, t in runs]))})
            _, _, t = B.run(v, per, nmax=100000, slot=1e-4)    # every signal
            e, x = t[:, 0].astype(int), t[:, 1].astype(int)
            mk = lev[x] / np.where(e > 0, lev[np.maximum(e - 1, 0)], 1.0) - 1
            d = pd.Series(t[:, 2] - mk).groupby(ew.index[e].to_period("M")).mean()     # months, since signals cluster
            rows.append({"period": p, "variant": v + ":all", **stats(t), "vs_market": (t[:, 2] - mk).mean(), "t_months": d.mean() / d.std() * len(d) ** .5,
                         "months": len(d)})
            if p == "TEST":
                y = mean[False] - mean[True]
                ex[v] = {"ann": T.ann_excess(y, 252), "ci": T.block_bootstrap_ci(y, block=21, ppy=252), "dsr": T.deflated_sharpe(y, N_TRIALS)}
    pd.DataFrame(rows).to_csv(os.path.join(a.out, f"H6_{a.market}.csv"), index=False)
    with open(os.path.join(a.out, f"H6_{a.market}_excess.json"), "w") as f:
        json.dump(ex, f, indent=1, default=float)


if __name__ == "__main__":
    main()

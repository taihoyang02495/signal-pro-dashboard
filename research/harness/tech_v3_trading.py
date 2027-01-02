"""Technical v3 - amendment H1: SMA20/120 trading strategy (entry x buying style x exit).

Pre-registration: research/results/technical_v3_prereg_H1_trading_strategy.md
  python tech_v3_trading.py --root .../signal-pro --out OUT
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import sys

import numpy as np
import pandas as pd

try:
    from numba import njit
except ImportError:                       # slow but identical (CI has no numba)
    def njit(f):
        return f

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tech_v3 as T  # noqa: E402

N_TRIALS = 327
ENTRIES, BUYS, EXITS = ("pullback", "breakout", "cross"), ("one", "strength", "dip"), ("ma20", "ma120", "trend3", "lock3")
FOLDER = {"US": "C1", "KR": "G1_KR", "TW": "G1_TW"}
IDX = {"US": "SPX", "KR": "KOSPI2"}
MAXDD = 0.20


def load(root, mk):
    b = os.path.join(root, "tech_v3_results", FOLDER[mk])
    val = pd.read_csv(os.path.join(b, "yahoo_validation.csv"))
    keep = dict(zip(val.loc[val.ok, "yahoo"], val.loc[val.ok, "bbg"]))
    P = {}
    for k in ("Open", "High", "Low", "Close"):
        x = pd.read_csv(os.path.join(b, f"yahoo_{k}.csv.gz"), index_col=0, parse_dates=True)
        x = x[[c for c in x.columns if c in keep]].rename(columns=keep)
        P[k] = x.where(x > 0)
    P = {k: v.reindex(columns=P["Close"].columns) for k, v in P.items()}
    live = P["Close"].notna().sum(axis=1) > 0.2 * P["Close"].notna().sum(axis=1).median()
    P = {k: v[live] for k, v in P.items()}                    # drop phantom rows (holidays)
    pan = os.path.join(root, "bbg-hist", "panel")
    if mk == "TW":
        mm = pd.read_csv(os.path.join(pan, "tw_top150_monthly.csv"), dtype=str); mm["t"] = mm.ticker
    else:
        mm = pd.read_csv(os.path.join(pan, "members_monthly.csv"), dtype=str)
        mm = mm[mm["index"] == IDX[mk]]; mm["t"] = mm.ticker + " Equity"
    mm["p"] = pd.to_datetime(mm.date).dt.to_period("M"); mm["v"] = True
    w = mm.pivot_table(index="p", columns="t", values="v", aggfunc="any")
    c = P["Close"]
    m = w.reindex(index=c.index.to_period("M") - 1, columns=c.columns).eq(True)
    m.index = c.index
    P["member"] = m & c.notna()
    return P


def features(P):
    c, h, lo = P["Close"], P["High"], P["Low"]
    f = {}
    s20, s120 = c.rolling(20).mean(), c.rolling(120).mean()
    pc = c.shift(1)
    tr = np.maximum(h - lo, np.maximum((h - pc).abs(), (lo - pc).abs()))
    up = (c > s120) & (s20 > s120) & (s120 > s120.shift(20))
    under = (c < s20).astype(float)
    ph60, ph20 = c.shift(1).rolling(60).max(), c.shift(1).rolling(19).max()
    f["pullback"] = up & (c > s20) & (c.shift(1) < s20.shift(1)) & (under.shift(1).rolling(10).max() > 0)
    f["breakout"] = up & (c > ph60) & (ph60 > ph20)           # prior 60d high not set in the last 19 sessions
    f["cross"] = (s20 > s120) & (s20.shift(1) <= s120.shift(1)) & (c > s120)
    f["up"], f["s20"], f["s120"], f["atr"] = up, s20, s120, tr.rolling(20).mean()
    return f


@njit
def simulate(O, C, S20, S120, ATR, SIG, POOL, buy, ex, side, seed, nmax, extra, control, slot):
    """Returns (equity by day, trades[n,5]: entry day, exit day, pnl/max cost, peak pnl/max cost, max cost)."""
    np.random.seed(seed)
    nT, nN = C.shape
    last = np.full(nN, -1)
    for j in range(nN):
        for t in range(nT):
            if not np.isnan(C[t, j]):
                last[j] = t
    sh = np.zeros(nN); px = np.zeros(nN); first = np.zeros(nN); a0 = np.zeros(nN)
    spent = np.zeros(nN); got = np.zeros(nN); basis = np.zeros(nN); maxb = np.zeros(nN)
    peakc = np.zeros(nN); peakg = np.zeros(nN); day0 = np.zeros(nN)
    f1 = np.zeros(nN); f2 = np.zeros(nN); sold = np.zeros(nN); nb = np.zeros(nN)
    ob = np.zeros(nN); os_ = np.zeros(nN)                    # pending buy (slot share), pending sell (fraction)
    held = np.zeros(nN)
    cash, eq, over = 1.0, np.zeros(nT), 0
    out = np.zeros((200000, 5)); k = 0
    for t in range(nT):
        for j in range(nN):                                   # open: sells first
            if os_[j] > 0 and held[j] == 1:
                p = O[t, j] if not np.isnan(O[t, j]) else C[t, j]
                if np.isnan(p):
                    continue
                q = sh[j] * os_[j]
                cash += q * p * (1 - side); got[j] += q * p * (1 - side)
                basis[j] *= (1 - os_[j]); sh[j] -= q
                if os_[j] >= 1:
                    out[k, 0] = day0[j]; out[k, 1] = t; out[k, 2] = (got[j] - spent[j]) / maxb[j]; out[k, 3] = peakg[j]; out[k, 4] = maxb[j]; k += 1
                    held[j] = 0; sh[j] = 0
                os_[j] = 0
        e0 = eq[t - 1] if t else 1.0
        for j in range(nN):
            if ob[j] > 0:
                p = O[t, j] if not np.isnan(O[t, j]) else C[t, j]
                v = min(ob[j] * slot * e0, cash)
                if not np.isnan(p) and v > 1e-4 * e0:
                    if held[j] == 0:
                        held[j] = 1; first[j] = p; a0[j] = ATR[t - 1, j]; spent[j] = 0; got[j] = 0; basis[j] = 0
                        maxb[j] = 0; peakc[j] = p; peakg[j] = 0; day0[j] = t; f1[j] = 0; f2[j] = 0; sold[j] = 0
                        nb[j] = 0; sh[j] = 0; px[j] = p
                    sh[j] += v * (1 - side) / p; cash -= v; spent[j] += v; basis[j] += v; nb[j] += 1
                    maxb[j] = max(maxb[j], basis[j])
                ob[j] = 0
        v, n, opn = cash, 0, 0.0
        for j in range(nN):
            if held[j] == 1:
                if not np.isnan(C[t, j]):
                    px[j] = C[t, j]
                v += sh[j] * px[j]; n += 1; opn += sh[j] * px[j] - basis[j]
        eq[t] = v
        nsell = 0
        for j in range(nN):                                   # close: orders for tomorrow
            if held[j] == 0:
                continue
            if t >= last[j] or t == nT - 1:                   # data ends: close at the last price
                cash += sh[j] * px[j] * (1 - side); got[j] += sh[j] * px[j] * (1 - side)
                out[k, 0] = day0[j]; out[k, 1] = t; out[k, 2] = (got[j] - spent[j]) / maxb[j]; out[k, 3] = peakg[j]; out[k, 4] = maxb[j]; k += 1
                held[j] = 0; sh[j] = 0; continue
            c = C[t, j]
            if np.isnan(c):
                continue
            peakc[j] = max(peakc[j], c)
            g = (got[j] + sh[j] * c - spent[j]) / maxb[j]
            peakg[j] = max(peakg[j], g)
            if c < first[j] - 3 * a0[j] or c < S120[t, j] or (ex == 0 and c < S20[t, j]):
                os_[j] = 1; nsell += 1; continue
            fire = 0.0
            if ex == 2:
                if f1[j] == 0 and c < S20[t, j]:
                    f1[j] = 1; fire += 1
                if f2[j] == 0 and c < peakc[j] - 3 * ATR[t, j]:
                    f2[j] = 1; fire += 1
            elif ex == 3:
                u = c * sh[j] / basis[j] - 1                  # gain on what is still held
                if f1[j] == 0 and u >= 0.30:
                    f1[j] = 1; fire += 1
                if peakg[j] >= 0.20:
                    if g <= 0.5 * peakg[j]:
                        os_[j] = 1; nsell += 1; continue
                    if f2[j] == 0 and g <= peakg[j] * 2 / 3:
                        f2[j] = 1; fire += 1
            if fire > 0:
                os_[j] = fire / (3 - sold[j]); sold[j] += fire; continue
            if ex == 2 and sold[j] > 0 and SIG[t, j]:
                ob[j] = sold[j] / 3; sold[j] = 0; f1[j] = 0; f2[j] = 0; peakc[j] = c; nb[j] = 3; continue
            if buy > 0 and sold[j] == 0 and nb[j] < 3:
                if (buy == 1 and c >= first[j] + nb[j] * a0[j]) or (buy == 2 and c <= first[j] - nb[j] * a0[j]):
                    ob[j] = 1.0 / 3
        if n > nmax:
            over += 1
            if over >= 21:
                for _ in range(n - nmax):
                    w, wj = 1e9, -1
                    for j in range(nN):
                        if held[j] == 1 and os_[j] < 1:
                            g = sh[j] * px[j] / basis[j]
                            if g < w:
                                w, wj = g, j
                    if wj >= 0:
                        os_[wj] = 1; ob[wj] = 0
                over = 0
        else:
            over = 0
        cap = nmax + (extra if (n >= nmax and opn > 0) else 0)
        free = cap - n
        if free > 0 and t < nT - 1:
            ns = 0
            for j in range(nN):
                if SIG[t, j]:
                    ns += 1
            cand = np.flatnonzero(POOL[t]) if control else np.flatnonzero(SIG[t])
            np.random.shuffle(cand)
            if control:
                cand = cand[:ns]
            for j in cand:
                if free <= 0:
                    break
                if held[j] == 0 and ob[j] == 0 and last[j] > t + 1:
                    ob[j] = 1.0 if buy == 0 else 1.0 / 3
                    free -= 1
    return eq, out[:k]


class Market:
    def __init__(self, P, mk):
        self.mk, self.P, self.f = mk, P, features(P)
        self.side = T.ROUND_TRIP_COST[mk] / 2 + T.SLIPPAGE_PER_SIDE[mk]

    def run(self, e, b, x, period, seed, extra=0, control=False):
        i = self.P["Close"].index
        a, z = i.searchsorted(pd.Timestamp(period[0])), i.searchsorted(pd.Timestamp(period[1]), side="right")
        v = lambda d: d.iloc[a:z].to_numpy()
        m = self.P["member"]
        eq, tr = simulate(v(self.P["Open"]), v(self.P["Close"]), v(self.f["s20"]), v(self.f["s120"]), v(self.f["atr"]),
                          v(self.f[e] & m), v(self.f["up"] & m), BUYS.index(b), EXITS.index(x), self.side, seed, 10,
                          extra, control, 0.10)
        r = pd.Series(eq, index=i[a:z]).pct_change().fillna(eq[0] - 1)
        return r, tr

    def ew(self, period):
        c = self.P["Close"].ffill(limit=5); m = self.P["member"]
        r = c.pct_change(fill_method=None).fillna(0.0)
        g = r.index.to_period("M"); out = []
        for _, d in r.groupby(g):
            mem = m.loc[d.index[0]]
            w = (1 + d.loc[:, mem]).cumprod().mean(axis=1)
            x = w.pct_change(); x.iloc[0] = w.iloc[0] - 1
            out.append(x)
        return pd.concat(out).loc[period[0]:period[1]]


def perf(r, scale=1.0):
    q = (1 + r * scale).cumprod()
    return {"cagr": float(q.iloc[-1] ** (252 / len(r)) - 1),
            "mdd": float((q / np.maximum(q.cummax(), 1.0) - 1).min()),
            "sharpe": float(r.mean() / r.std() * 252 ** 0.5) if r.std() > 0 else float("nan")}


def scale_of(r):
    return min(1.0, MAXDD / max(-perf(r)["mdd"], 1e-9))


def trade_summary(tr):
    r, pk = tr[:, 2], tr[:, 3]
    w, l = r[r > 0], r[r <= 0]
    b = pk >= 0.30
    return {"trades": len(r), "hit": float((r > 0).mean()), "avg_win": float(w.mean()), "avg_loss": float(l.mean()),
            "payoff": float(-w.mean() / l.mean()), "expectancy": float(r.mean()), "days": float((tr[:, 1] - tr[:, 0]).mean()),
            "big_n": int(b.sum()), "big_to_zero": float((r[b] <= 0).mean()) if b.any() else None,
            "big_kept": float(r[b].sum() / pk[b].sum()) if b.any() else None,
            "top7_share": float(np.sort(r)[::-1][:max(1, int(.07 * len(r)))].sum() / r.sum()) if r.sum() > 0 else None}


def train_grid(M, seeds=10):
    rows = []
    for e, b, x in itertools.product(ENTRIES, BUYS, EXITS):
        runs = [M.run(e, b, x, T.SPLITS["TRAIN"], s) for s in range(seeds)]
        rs = [perf(r, scale_of(r)) for r, _ in runs]
        raw = [perf(r) for r, _ in runs]
        rows.append({"entry": e, "buy": b, "exit": x, "score": np.mean([q["cagr"] for q in rs]),
                     "cagr": np.mean([q["cagr"] for q in raw]), "mdd": np.mean([q["mdd"] for q in raw]),
                     "sharpe": np.mean([q["sharpe"] for q in raw]), **trade_summary(np.vstack([t for _, t in runs]))})
    return pd.DataFrame(rows)


def pick(g):
    return tuple(g.groupby(k)["score"].mean().idxmax() for k in ("entry", "buy", "exit"))


def final(M, combo, seeds=50):
    out = {}
    tr_runs = [M.run(*combo, T.SPLITS["TRAIN"], s)[0] for s in range(seeds)]
    sc = float(np.mean([scale_of(r) for r in tr_runs]))
    ew_sc = scale_of(M.ew(T.SPLITS["TRAIN"]))
    out["scale"], out["ew_scale"] = sc, ew_sc
    for sp, per in T.SPLITS.items():
        res = {}
        series = {}
        for lab, kw in (("chosen", {}), ("plus3", {"extra": 3}), ("random_uptrend", {"control": True})):
            runs = [M.run(*combo, per, s, **kw) for s in range(seeds)]
            R = pd.concat([r for r, _ in runs], axis=1)
            series[lab] = R.mean(axis=1)
            p = pd.DataFrame([perf(R.iloc[:, i], sc) for i in range(R.shape[1])])
            p0 = pd.DataFrame([perf(R.iloc[:, i]) for i in range(R.shape[1])])
            res[lab] = {"cagr": p.cagr.median(), "cagr_p10": p.cagr.quantile(.1), "cagr_p90": p.cagr.quantile(.9),
                        "mdd": p.mdd.median(), "mdd_worst": p.mdd.min(), "sharpe": p.sharpe.median(),
                        "cagr_unscaled": p0.cagr.median(), "mdd_unscaled": p0.mdd.median(),
                        **trade_summary(np.vstack([t for _, t in runs]))}
        ew = M.ew(per)
        res["ew"], res["ew_scaled"] = perf(ew), perf(ew, ew_sc)
        exs = (series["chosen"] - series["random_uptrend"]) * sc
        lo, hi = T.block_bootstrap_ci(exs, block=21, ppy=252)
        res["excess_vs_random"] = {"ann": T.ann_excess(exs, 252), "ci": [lo, hi], "dsr": T.deflated_sharpe(exs, N_TRIALS)}
        out[sp] = res
    t = out["TEST"]
    out["gates"] = {"ci_lo>0": t["excess_vs_random"]["ci"][0] > 0, "dsr>.95": t["excess_vs_random"]["dsr"] > .95,
                    "cagr>ew_scaled": t["chosen"]["cagr"] > t["ew_scaled"]["cagr"], "mdd<=20": t["chosen"]["mdd"] >= -MAXDD}
    return out


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--root", required=True); a.add_argument("--out", required=True)
    a.add_argument("--markets", default="US,KR,TW")
    a = a.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    S = {}
    for mk in a.markets.split(","):
        M = Market(load(a.root, mk), mk)
        g = train_grid(M); g.to_csv(os.path.join(a.out, f"H1_{mk}_train.csv"), index=False)
        combo = pick(g)
        S[mk] = {"combo": combo, "avg_members": float(M.P["member"].loc["2010":].sum(axis=1).mean()), **final(M, combo)}
        print(mk, combo, S[mk]["gates"], flush=True)
        with open(os.path.join(a.out, "H1_summary.json"), "w") as f:
            json.dump(S, f, indent=1, default=float)


if __name__ == "__main__":
    main()

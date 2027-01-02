"""Technical v3 - amendment H4: weight rules for a held stock (100 / 50 / 0%) judged on drawdown control.

Pre-registration: research/results/technical_v3_prereg_H4_risk_overlay.md
  python tech_v3_risk_overlay.py --root R --out OUT --market US                 # grid, 2010-18 and 2019-22
  python tech_v3_risk_overlay.py --root R --out OUT --market US --test badge_20_120:W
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

N_TRIALS = 975
RULES = ("px_20_120", "px_50_120", "px_50_200", "px_20_200", "badge_10_60", "badge_20_120", "badge_50_200", "dd_50", "dd_120",
         "atr_3_6", "donch_20_55", "donch_55_120", "macd_200", "rsi_120", "super_120", "mom_3_12", "vol25", "vol25_200")


@H.njit
def latch(on, off, chk):
    """1 after `on`, 0 after `off`, unchanged otherwise; looked at only where chk[t]."""
    w = np.zeros(on.shape)
    for j in range(on.shape[1]):
        s = 0.0
        for t in range(on.shape[0]):
            if chk[t]:
                if off[t, j]:
                    s = 0.0
                elif on[t, j]:
                    s = 1.0
            w[t, j] = s
    return w


@H.njit
def steps(C, A, back, half, full, atr, chk):
    """Trim at `half`, leave at `full` below the high since (re-)entry (share of price, or ATR units); 100% again on `back`."""
    w = np.zeros(C.shape)
    for j in range(C.shape[1]):
        s, hi = 0.0, 0.0
        for t in range(C.shape[0]):
            c = C[t, j]
            if np.isnan(c) or A[t, j] == 0:                    # no price, or a halted stock with zero ATR
                w[t, j] = s
                continue
            if s > 0:
                hi = max(hi, c)
            if chk[t]:
                d = (hi - c) / A[t, j] if atr else 1 - c / hi if hi > 0 else 0.0
                if s > 0 and d >= full:
                    s = 0.0
                elif s == 1.0 and d >= half:
                    s = 0.5
                elif s < 1.0 and back[t, j]:
                    s, hi = 1.0, c
            w[t, j] = s
    return w


@H.njit
def supertrend(H_, L_, C, A, mult):
    up = np.zeros(C.shape, np.bool_)
    for j in range(C.shape[1]):
        fu, fl, d, pc = np.nan, np.nan, True, np.nan
        for t in range(C.shape[0]):
            c = C[t, j]
            if np.isnan(c) or np.isnan(A[t, j]) or np.isnan(H_[t, j]) or np.isnan(L_[t, j]):
                up[t, j] = d
                continue
            m = (H_[t, j] + L_[t, j]) / 2
            bu, bl = m + mult * A[t, j], m - mult * A[t, j]
            fu = bu if np.isnan(fu) or bu < fu or pc > fu else fu
            fl = bl if np.isnan(fl) or bl > fl or pc < fl else fl
            d = (c >= fl) if d else (c > fu)
            up[t, j] = d
            pc = c
    return up


@H.njit
def banded(x, chk):
    """Round to 25% steps, move only when the target is a full step away."""
    w = np.zeros(x.shape)
    for j in range(x.shape[1]):
        s = 0.0
        for t in range(x.shape[0]):
            if chk[t] and not np.isnan(x[t, j]):
                if x[t, j] == 0 or abs(x[t, j] - s) >= 0.25:
                    s = np.floor(x[t, j] * 4 + 1e-9) / 4
            w[t, j] = s
    return w


def weights(P, rule, weekly):
    c, hi, lo = P["Close"], P["High"], P["Low"]
    ix = c.index
    wk = ix.to_period("W-FRI")
    chk = np.r_[wk[1:] != wk[:-1], True] if weekly else np.ones(len(ix), bool)
    sma = lambda n: c.rolling(n).mean()
    on = lambda cond: latch(cond.to_numpy(), (~cond).to_numpy(), chk)
    k = rule.split("_")
    if k[0] == "px":
        return (on(c > sma(int(k[1]))) + on(c > sma(int(k[2])))) / 2
    if k[0] == "badge":
        s, l = sma(int(k[1])), sma(int(k[2]))
        return (on(c > l) + on(s > l)) / 2
    tr = np.maximum(hi - lo, np.maximum((hi - c.shift(1)).abs(), (lo - c.shift(1)).abs()))
    if k[0] == "dd":
        return steps(c.to_numpy(), c.to_numpy(), (c > sma(int(k[1]))).to_numpy(), 0.10, 0.20, False, chk)
    if k[0] == "atr":
        return steps(c.to_numpy(), tr.rolling(20).mean().to_numpy(), (c >= c.rolling(20).max()).to_numpy(), 3.0, 6.0, True, chk)
    if k[0] == "donch":
        f = lambda n: latch((c >= c.rolling(n).max()).to_numpy(), (c <= c.rolling(n).min()).to_numpy(), chk)
        return (f(int(k[1])) + f(int(k[2]))) / 2
    if k[0] == "macd":
        return (on(c.ewm(span=12, min_periods=26).mean() > c.ewm(span=26, min_periods=26).mean()) + on(c > sma(200))) / 2
    if k[0] == "rsi":
        d = c.diff(); g = d.clip(lower=0).ewm(alpha=1 / 14, min_periods=14).mean(); b = (-d.clip(upper=0)).ewm(alpha=1 / 14, min_periods=14).mean()
        r = 100 * g / (g + b)
        return (latch((r > 60).to_numpy(), (r < 40).to_numpy(), chk) + on(c > sma(120))) / 2
    if k[0] == "super":
        st = supertrend(hi.to_numpy(), lo.to_numpy(), c.to_numpy(), tr.ewm(alpha=1 / 10, min_periods=10).mean().to_numpy(), 3.0)
        return (latch(st, ~st, chk) + on(c > sma(120))) / 2
    if k[0] == "mom":
        return (on(c > c.shift(63)) + on(c > c.shift(252))) / 2
    v = c.pct_change(fill_method=None).rolling(60, min_periods=50).std() * 252 ** 0.5
    x = (0.25 / v).clip(upper=1.0)
    if rule == "vol25_200":
        x = x.where(c > sma(200), 0.0)
    return banded(x.to_numpy(), chk)


def sleeve(P, w, side):
    """Daily return of each sleeve: old weight overnight, new weight from the open; cost on the change."""
    c, o = P["Close"].ffill().to_numpy(), P["Open"].to_numpy()
    o = np.where(np.isnan(o), c, o)
    pc = np.vstack([c[:1], c[:-1]])
    w1 = np.vstack([w[:1], w[:-1]]); w2 = np.vstack([w1[:1], w1[:-1]])       # decided at t-1, t-2
    r = (1 + w2 * (o / pc - 1)) * (1 + w1 * (c / o - 1)) * (1 - np.abs(w1 - w2) * side) - 1
    return np.nan_to_num(r), w1


def mdd(eq):
    return (eq / np.maximum(np.maximum.accumulate(eq, axis=0), 1.0) - 1).min(axis=0)


class Panel:
    def __init__(self, P, mk):
        self.P, self.mk = P, mk
        self.side = T.ROUND_TRIP_COST[mk] / 2 + T.SLIPPAGE_PER_SIDE[mk]
        self.hold = np.nan_to_num(P["Close"].ffill().pct_change(fill_method=None).to_numpy())

    def evaluate(self, rule, weekly, period, books=200, w=None):
        ix = self.P["Close"].index
        a, z = ix.searchsorted(pd.Timestamp(period[0])), ix.searchsorted(pd.Timestamp(period[1]), side="right")
        cols = np.flatnonzero(self.P["member"].iloc[a].to_numpy())
        if w is None:
            w = weights(self.P, rule, weekly)
        r, used = sleeve(self.P, w, self.side)
        r, used, h = r[a:z][:, cols], used[a:z][:, cols], self.hold[a:z][:, cols]
        live = self.P["Close"].iloc[a:z, cols].bfill().notna().to_numpy()     # ended names stay as cash in every version
        if self.mk == "US":      # out of the index and under $1 (OTC shells such as BIGGQ, FRCB): prices are noise, all versions go to cash
            C, M = self.P["Close"].iloc[a:z, cols].to_numpy(), self.P["member"].iloc[a:z, cols].to_numpy()
            live &= ~np.maximum.accumulate((C < 1) & ~M, axis=0)
        r, h = np.where(live, r, 0), np.where(live, h, 0)
        avg = np.where(live, used, 0).sum(axis=0) / live.sum(axis=0)
        k = avg * h
        E = {n: np.cumprod(1 + x, axis=0) for n, x in (("rule", r), ("hold", h), ("const", k))}
        yr = (z - a) / 252
        rng = np.random.default_rng(7)
        B = [rng.choice(len(cols), 10, replace=False) for _ in range(books)]
        out, per = {"weight": float(avg.mean()),
                    "changes": float((np.abs(np.diff(used, axis=0)) > 0.01).sum() / (live.sum() / 252))}, {}
        for n, e in E.items():
            b = np.stack([e[:, i].mean(axis=1) for i in B], axis=1)
            cg, dd = b[-1] ** (1 / yr) - 1, mdd(b)
            d = np.diff(np.log(b), axis=0)
            per[n] = cg / -dd
            sd = mdd(e)
            out |= {f"{n}_cagr": np.median(cg), f"{n}_mdd": np.median(dd), f"{n}_calmar": np.median(per[n]),
                    f"{n}_vol": np.median(d.std(axis=0) * 252 ** .5), f"{n}_mdd20": np.mean(dd >= -.20),
                    f"{n}_s_cagr": np.median(e[-1] ** (1 / yr) - 1), f"{n}_s_mdd": np.median(sd), f"{n}_s_mdd20": np.mean(sd >= -.20)}
        out["beat_const"] = np.mean(per["rule"] > per["const"]); out["beat_hold"] = np.mean(per["rule"] > per["hold"])
        x = pd.Series((r - k).mean(axis=1), index=ix[a:z])
        return {a_: float(b_) for a_, b_ in out.items()}, x


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--root", required=True); a.add_argument("--out", required=True); a.add_argument("--market", required=True)
    a.add_argument("--test", nargs="*")
    a = a.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    S = Panel(H.load(a.root, a.market), a.market)
    if not a.test:
        rows = []
        for rule in RULES:
            for wk in (False, True):
                w = weights(S.P, rule, wk)
                for p in ("TRAIN", "VAL"):
                    rows.append({"market": a.market, "period": p, "rule": rule, "check": "W" if wk else "D",
                                 **S.evaluate(rule, wk, T.SPLITS[p], w=w)[0]})
        pd.DataFrame(rows).to_csv(os.path.join(a.out, f"H4_{a.market}.csv"), index=False)
        return
    out = {}
    for spec in a.test:
        rule, ck = spec.split(":")
        m, x = S.evaluate(rule, ck == "W", T.SPLITS["TEST"])
        m["excess_ann"], m["ci"], m["dsr"] = T.ann_excess(x, 252), T.block_bootstrap_ci(x, block=21, ppy=252), T.deflated_sharpe(x, N_TRIALS)
        out[spec] = m
    with open(os.path.join(a.out, f"H4_{a.market}_test.json"), "w") as f:
        json.dump(out, f, indent=1, default=float)


if __name__ == "__main__":
    main()

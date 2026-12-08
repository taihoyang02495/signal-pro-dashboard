"""Technical v3 — amendment G1: which moving-average signal for the dashboard warning (display only).

Pre-registration: research/results/technical_v3_prereg_G1_ma_compare.md.
Two questions, per market (US, KR, TW), daily data, index members only:
  position   close < MA120  vs  close < MA200
  alignment  MA20 < MA120   vs  MA50 < MA200   (the "dead" / reverse-aligned state)
A signal is a WARNING while it is on. It is not a trade in the screen; the timing book below only
measures what acting on it would have cost or saved.

  /usr/bin/python3 tech_v3_ma_compare.py --bbg .../bbg-hist/panel --root .../tech_v3_results --markets US,KR,TW
US reuses the C1 Yahoo cache (root/C1); KR and TW are downloaded into root/G1_<M>/ and validated
against Bloomberg monthly total returns exactly as C1.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tech_v3 as T  # noqa: E402
import tech_v3_daily_us as D  # noqa: E402
import tech_v3_monthly as M  # noqa: E402

N_TRIALS_ADDED = 12          # 4 signals x 3 markets, descriptive (cumulative 204 -> 216)
SIGNALS = ("below120", "below200", "dead20_120", "dead50_200")
QUESTIONS = {"position": ("below120", "below200"), "alignment": ("dead20_120", "dead50_200")}
PERIODS = {"TRAIN": T.SPLITS["TRAIN"], "VAL": T.SPLITS["VAL"], "TEST": T.SPLITS["TEST"]}
H = 63                       # forward window, sessions (~3 months, the screen horizon)
BIG_DD = -0.20               # a "big drawdown": close 20% below its 252-session high
WHIPSAW_WINDOW = 63          # a warning that clears within 63 sessions at a higher price = whipsaw


def yahoo_symbol_any(bbg: str) -> str | None:
    p = bbg.split()
    if len(p) >= 2 and p[1] == "KP":
        return p[0] + ".KS"
    if len(p) >= 2 and p[1] == "KQ":
        return p[0] + ".KQ"
    if len(p) >= 2 and p[1] == "TT":
        return p[0] + ".TW"
    return D.yahoo_symbol(bbg)


def signals(c: pd.DataFrame) -> dict:
    ma = {n: c.rolling(n, min_periods=n).mean() for n in (20, 50, 120, 200)}
    out = {"below120": c < ma[120], "below200": c < ma[200],
           "dead20_120": ma[20] < ma[120], "dead50_200": ma[50] < ma[200]}
    ready = ma[200].notna()                     # compare all four on the same name-days
    return {k: v.where(ready) for k, v in out.items()}


def daily_members(member_m: pd.DataFrame, idx: pd.DatetimeIndex, cols) -> pd.DataFrame:
    mem = member_m.reindex(columns=cols).astype(float)
    mem.index = mem.index.to_period("M")
    mem = mem[~mem.index.duplicated(keep="last")]
    d = mem.reindex(idx.to_period("M") - 1).fillna(0).astype(bool)   # last completed month-end list
    d.index = idx
    return d


def _flips(s: pd.DataFrame, m: pd.DataFrame) -> pd.DataFrame:
    on = s.fillna(0).astype(bool)
    return on & ~on.shift(1, fill_value=False) & m


def state_stats(s: pd.DataFrame, c: pd.DataFrame, m: pd.DataFrame, period) -> dict:
    """Share of member-days in warning, onsets per name-year, 63-session forward outcomes (entry = next close)."""
    sl = slice(*period)
    entry = c.shift(-1)
    fwd = c.shift(-1 - H) / entry - 1
    fmin = c.shift(-1).iloc[::-1].rolling(H + 1, min_periods=H + 1).min().iloc[::-1]
    fdd = fmin / entry - 1
    ex = fwd.sub(fwd.where(m).mean(axis=1), axis=0)          # vs equal-weight members, same day
    mm = m.loc[sl] & s.loc[sl].notna()
    on = s.loc[sl].fillna(0).astype(bool) & mm
    off = ~s.loc[sl].fillna(1).astype(bool) & mm
    name_years = mm.to_numpy().sum() / 252.0

    def mean(x, mask):
        v = x.loc[sl].where(mask).to_numpy()
        v = v[~np.isnan(v)]
        return float(v.mean()) if v.size else float("nan")

    def share_neg(x, mask):
        v = x.loc[sl].where(mask).to_numpy()
        v = v[~np.isnan(v)]
        return float((v < 0).mean()) if v.size else float("nan")
    return {"warn_share": float(on.to_numpy().sum() / max(mm.to_numpy().sum(), 1)),
            "onsets_per_name_year": float(_flips(s, m).loc[sl].to_numpy().sum() / max(name_years, 1e-9)),
            "fwd_ex_on": mean(ex, on), "fwd_ex_off": mean(ex, off),
            "fwd_ret_on": mean(fwd, on), "fwd_ret_off": mean(fwd, off),
            "fwd_ex_neg_share_on": share_neg(ex, on),
            "fwd_worst_drop_on": mean(fdd, on), "fwd_worst_drop_off": mean(fdd, off)}


def onset_stats(s: pd.DataFrame, c: pd.DataFrame, m: pd.DataFrame, period) -> dict:
    """Per warning onset: did it clear within WHIPSAW_WINDOW at a higher close (whipsaw)?
    Also the move from onset close to the close where it cleared (cost of acting on it if positive)."""
    lo, hi = pd.Timestamp(period[0]), pd.Timestamp(period[1])
    on = s.fillna(0).astype(bool).to_numpy()
    cc = c.to_numpy()
    st = _flips(s, m).to_numpy()
    idx = c.index
    n_on, whip, moves, lens = 0, 0, [], []
    for j in range(cc.shape[1]):
        for i in np.flatnonzero(st[:, j]):
            if not (lo <= idx[i] <= hi):
                continue
            rest = np.flatnonzero(~on[i + 1:, j])
            if rest.size == 0:
                continue                                   # still on at the end of data
            k = i + 1 + rest[0]
            n_on += 1
            lens.append(k - i)
            mv = cc[k, j] / cc[i, j] - 1 if cc[i, j] > 0 else np.nan
            moves.append(mv)
            if (k - i) <= WHIPSAW_WINDOW and mv > 0:
                whip += 1
    mv = np.array(moves, dtype=float)
    mv = mv[~np.isnan(mv)]
    return {"onsets_closed": n_on, "whipsaw_share": whip / n_on if n_on else float("nan"),
            "median_episode_sessions": float(np.median(lens)) if lens else float("nan"),
            "mean_move_onset_to_clear": float(mv.mean()) if mv.size else float("nan")}


def drawdown_episodes(s: pd.DataFrame, c: pd.DataFrame, m: pd.DataFrame, period) -> dict:
    """Big drawdowns: close falls through -20% from its 252-session high (events >= 126 sessions apart).
    peak = date of that high; trough = lowest close in the 252 sessions after the cross.
    For each: was the warning on at some point between peak and the -20% cross (early) / before the trough;
    drop already taken at the first warning; further drop from the first warning to the trough."""
    lo, hi = pd.Timestamp(period[0]), pd.Timestamp(period[1])
    cc = c.to_numpy()
    on = s.fillna(0).astype(bool).to_numpy()
    mem = m.to_numpy()
    idx = c.index
    hi252 = c.rolling(252, min_periods=200).max().to_numpy()
    dd = cc / hi252 - 1
    rows = []
    for j in range(cc.shape[1]):
        below = np.nan_to_num(dd[:, j], nan=0.0) <= BIG_DD
        cross = np.flatnonzero(below & ~np.r_[False, below[:-1]])
        last = -10**9
        for x in cross:
            if x - last < 126 or not mem[x, j] or not (lo <= idx[x] <= hi):
                continue
            last = x
            w0 = max(0, x - 251)
            p = w0 + int(np.nanargmax(cc[w0:x + 1, j]))
            t_end = min(len(cc), x + 253)
            t = x + int(np.nanargmin(cc[x:t_end, j]))
            fw = np.flatnonzero(on[p:t + 1, j])
            if fw.size == 0:
                rows.append((False, False, np.nan, np.nan, np.nan, cc[t, j] / cc[p, j] - 1)); continue
            w = p + fw[0]
            rows.append((w <= x, True, w - p, cc[w, j] / cc[p, j] - 1, cc[t, j] / cc[w, j] - 1,
                         cc[t, j] / cc[p, j] - 1))
    if not rows:
        return {"episodes": 0}
    r = pd.DataFrame(rows, columns=["before_cross", "before_trough", "lag", "drop_at_warn", "drop_after", "total"])
    return {"episodes": int(len(r)), "warned_before_minus20": float(r.before_cross.mean()),
            "warned_before_trough": float(r.before_trough.mean()),
            "median_lag_sessions": float(r.lag.median()), "median_drop_at_warning": float(r.drop_at_warn.median()),
            "median_further_drop_after_warning": float(r.drop_after.median()),
            "median_total_drop": float(r.total.median())}


def timing_book(s: pd.DataFrame, c: pd.DataFrame, m: pd.DataFrame, market: str, period) -> dict:
    """Hold each member at 1/N while its warning is off, cash (0%) while on. Signal at close t, position from
    close t+1 (one extra day of lag versus the open: conservative). Costs on turnover. Versus equal weight."""
    r = c.pct_change(fill_method=None)
    n = m.sum(axis=1).replace(0, np.nan)
    ok = m & s.notna()
    hold = (~s.fillna(1).astype(bool)) & ok
    w = hold.astype(float).div(n, axis=0).fillna(0.0).shift(2).fillna(0.0)
    ew = ok.astype(float).div(ok.sum(axis=1).replace(0, np.nan), axis=0).fillna(0.0).shift(2).fillna(0.0)
    side = T.ROUND_TRIP_COST[market] / 2 + T.SLIPPAGE_PER_SIDE[market]
    rr = r.fillna(0.0)
    book = (w * rr).sum(axis=1) - w.diff().abs().sum(axis=1).fillna(0.0) * side
    base = (ew * rr).sum(axis=1) - ew.diff().abs().sum(axis=1).fillna(0.0) * side
    sl = slice(*period)
    a, b = book.loc[sl], base.loc[sl]

    def sr(v):
        return float(v.mean() / v.std(ddof=1) * math.sqrt(252)) if v.std(ddof=1) > 0 else float("nan")

    def mdd(v):
        eq = (1 + v).cumprod()
        return float((eq / eq.cummax() - 1).min())

    def cagr(v):
        return float((1 + v).prod() ** (252 / max(len(v), 1)) - 1)
    return {"ann_ret": cagr(a), "ew_ann_ret": cagr(b), "sharpe": sr(a), "ew_sharpe": sr(b),
            "sharpe_minus_ew": sr(a) - sr(b), "mdd": mdd(a), "ew_mdd": mdd(b),
            "invested_share": float(w.sum(axis=1).loc[sl].mean()),
            "turnover_per_year": float(w.diff().abs().sum(axis=1).loc[sl].mean() * 252)}


def evaluate(c: pd.DataFrame, m: pd.DataFrame, market: str) -> dict:
    S = signals(c)
    out = {}
    for k, s in S.items():
        out[k] = {p: {**state_stats(s, c, m, per), **onset_stats(s, c, m, per),
                      **drawdown_episodes(s, c, m, per), "timing": timing_book(s, c, m, market, per)}
                  for p, per in PERIODS.items()}
    verdict = {}
    for q, (a, b) in QUESTIONS.items():
        wins = {a: 0, b: 0}
        for p in PERIODS:
            x, y = out[a][p]["timing"]["sharpe_minus_ew"], out[b][p]["timing"]["sharpe_minus_ew"]
            if np.isfinite(x) and np.isfinite(y):
                wins[a if x > y else b] += 1
        if max(wins.values()) >= 2:
            pick = max(wins, key=wins.get)
        else:                                            # tie-break: fewer whipsaws (all periods pooled)
            wa = np.nanmean([out[a][p]["whipsaw_share"] for p in PERIODS])
            wb = np.nanmean([out[b][p]["whipsaw_share"] for p in PERIODS])
            pick = a if wa < wb else b
        verdict[q] = {"periods_won_sharpe_vs_ew": wins, "pick": pick}
    return {"signals": out, "verdict": verdict}


def load_close(market: str, bbg: str, root: str):
    dm = M.load_market(market, bbg, os.path.join(root, "_noflows"))
    if market == "US":
        folder = os.path.join(root, "C1")
        d = D.load_daily(folder, [], downloader=lambda s: (_ for _ in ()).throw(SystemExit("run C1 first")))
        val = pd.read_csv(os.path.join(folder, "yahoo_validation.csv"))
    else:
        folder = os.path.join(root, f"G1_{market}")
        os.makedirs(folder, exist_ok=True)
        tickers = [t for t in dm["member"].columns if dm["member"][t].any()]
        sym_of = {t: yahoo_symbol_any(t) for t in tickers}
        sym_of = {k: v for k, v in sym_of.items() if v}
        d = D.load_daily(folder, sorted(set(sym_of.values())))
        val = D.validate(d["Close"], dm["tr"], sym_of)
        val.to_csv(os.path.join(folder, "yahoo_validation.csv"), index=False)
    keep = dict(zip(val.loc[val.ok, "bbg"], val.loc[val.ok, "yahoo"]))
    inv = {v: k for k, v in keep.items()}
    cols = [s for s in keep.values() if s in d["Close"].columns]
    c = d["Close"][cols].rename(columns=inv)
    c = c.where(c > 0)
    c = c[c.index >= "2009-01-01"]
    m = daily_members(dm["member"], c.index, c.columns) & c.notna()
    cov = {"members_ever": int(dm["member"].any().sum()), "validated": len(keep),
           "avg_members_in_panel": float(m.sum(axis=1).replace(0, np.nan).mean()),
           "avg_index_members": float(dm["member"].sum(axis=1).replace(0, np.nan).mean())}
    return c, m, cov


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbg", required=True)
    ap.add_argument("--root", required=True, help="tech_v3_results folder (has C1/)")
    ap.add_argument("--markets", default="US,KR,TW")
    a = ap.parse_args(argv)
    out = {"n_trials_added": N_TRIALS_ADDED, "cumulative_trials": 204 + N_TRIALS_ADDED}
    for mk in a.markets.split(","):
        c, m, cov = load_close(mk, a.bbg, a.root)
        print(mk, "coverage", cov, flush=True)
        res = evaluate(c, m, mk)
        res["coverage"] = cov
        out[mk] = res
        print(mk, "verdict", json.dumps(res["verdict"]), flush=True)
    p = os.path.join(a.root, "summary_G1.json")
    with open(p, "w") as f:
        json.dump(out, f, indent=1, default=float)
    print("wrote", p)
    return out


if __name__ == "__main__":
    main()

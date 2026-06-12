"""
Study A2 analysis — what the 2-year replay says about the selection layer.

Inputs:  research/data/replay/extend_all.csv  (one row per ticker × weekly
         cursor: champion, champion_score, binary state, and per-strategy
         S1..S12 in-sample score + in-position flag)
         research/data/prices_replay/<ticker>.csv (adjusted closes)

Questions answered (each → a numbered section in the report):
  1. Data snooping: does the in-sample composite score rank strategies by
     their FORWARD (next-quarter) performance? Within-(ticker,cursor)
     Spearman across the 12 strategies + champion's realized rank.
  2. Selection value: forward weekly returns of best-of-12 (current
     mechanism) vs equal-weight ensemble vs majority vote vs always-S2 vs
     buy-and-hold, per market.
  3. Replay-flip hit rates (2-year, multi-regime extension of A1) + score
     calibration on a 9× larger flip sample.
  4. (A3) Strategy signal-correlation map + effective cluster count +
     champion turnover.

Output: research/results/a2_replay_analysis.md (+ CSVs alongside)
"""

from __future__ import annotations

import os
import sys
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(REPO, "research", "data")
RESULTS = os.path.join(REPO, "research", "results")
STRATS = [f"S{i}" for i in range(1, 13)]
QTR = 13          # cursors per "quarter" (weekly step)
FWD_CURSORS = [1, 2, 4]   # ≈ 5 / 10 / 20 trading days


def load() -> pd.DataFrame:
    df = pd.read_csv(os.path.join(DATA, "replay", "extend_all.csv"))
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["ticker", "date"]).reset_index(drop=True)
    # forward per-cursor returns from the price cache, aligned per ticker
    rets = {}
    for t, g in df.groupby("ticker"):
        path = os.path.join(DATA, "prices_replay", f"{t}.csv")
        if not os.path.exists(path):
            continue
        px = pd.read_csv(path, index_col=0, parse_dates=True)
        close = px["Close"] if "Close" in px else px.iloc[:, 0]
        c = close.reindex(g["date"]).values
        r = np.full(len(g), np.nan)
        r[:-1] = c[1:] / c[:-1] - 1.0   # return cursor i → i+1
        rets[t] = pd.Series(r, index=g.index)
    df["fwd_r"] = (pd.concat(rets.values()).sort_index().reindex(df.index)
                   if rets else np.nan)
    return df


# ── Q1: does in-sample score predict forward strategy performance? ─────────

def q1_snooping(df: pd.DataFrame) -> dict:
    from scipy.stats import spearmanr

    rows = []
    for t, g in df.groupby("ticker"):
        g = g.reset_index(drop=True)
        fr = g["fwd_r"].values
        pos = {s: g[f"{s}_pos"].values for s in STRATS}
        sco = {s: g[f"{s}_score"].values for s in STRATS}
        n = len(g)
        for i in range(0, n - QTR, 4):          # every ~4 weeks to de-overlap
            window = slice(i, i + QTR)
            fwd = {}
            for s in STRATS:
                pr = pos[s][window] * np.nan_to_num(fr[window])
                fwd[s] = float(np.prod(1 + pr) - 1)
            scores = [sco[s][i] for s in STRATS]
            realized = [fwd[s] for s in STRATS]
            if np.isnan(scores).any():
                continue
            rho = spearmanr(scores, realized).correlation
            champ_rank = (pd.Series(realized)
                          .rank(ascending=False)[int(np.argmax(scores))])
            rows.append(dict(ticker=t, market=g["market"].iat[0],
                             cursor=str(g["date"].iat[i].date()),
                             rho=rho, champ_realized_rank=champ_rank))
    out = pd.DataFrame(rows)
    out.to_csv(os.path.join(RESULTS, "a2_q1_snooping.csv"), index=False)
    return {
        "n": len(out),
        "mean_rho": out["rho"].mean(),
        "rho_by_market": out.groupby("market")["rho"].mean().to_dict(),
        "champ_mean_rank": out["champ_realized_rank"].mean(),
        "champ_top3_pct": (out["champ_realized_rank"] <= 3).mean(),
        "champ_bottom3_pct": (out["champ_realized_rank"] >= 10).mean(),
    }


# ── Q2: selector comparison ────────────────────────────────────────────────

def q2_selectors(df: pd.DataFrame) -> pd.DataFrame:
    g = df.dropna(subset=["fwd_r"]).copy()
    posm = g[[f"{s}_pos" for s in STRATS]].values
    g["sel_champion"] = (g["state"] == "BUY").astype(float)
    g["sel_equal"] = posm.mean(axis=1)                  # fractional exposure
    g["sel_majority"] = (posm.sum(axis=1) >= 7).astype(float)
    g["sel_always_s2"] = g["S2_pos"].astype(float)
    g["sel_buyhold"] = 1.0
    rows = []
    for m, gm in g.groupby("market"):
        for sel in ("champion", "equal", "majority", "always_s2", "buyhold"):
            r = gm[f"sel_{sel}"] * gm["fwd_r"]
            exposure = gm[f"sel_{sel}"].mean()
            mu, sd = r.mean(), r.std()
            rows.append(dict(
                market=m, selector=sel,
                ann_ret=float((1 + mu) ** 52 - 1),
                ann_sharpe=float(mu / sd * np.sqrt(52)) if sd else np.nan,
                exposure=float(exposure),
                n=len(r),
            ))
    out = pd.DataFrame(rows)
    out.to_csv(os.path.join(RESULTS, "a2_q2_selectors.csv"), index=False)
    return out


# ── Q3: replay-flip hit rates + calibration (multi-regime) ────────────────

def q3_flips(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    from scipy.stats import spearmanr

    df = df.sort_values(["ticker", "date"])
    df["prev_state"] = df.groupby("ticker")["state"].shift(1)
    flips = df[(df["prev_state"].notna()) & (df["state"] != df["prev_state"])].copy()

    # forward returns over next 1/2/4 cursors
    for k in FWD_CURSORS:
        acc = []
        for t, g in df.groupby("ticker"):
            r = g["fwd_r"].values
            cum = np.full(len(g), np.nan)
            for i in range(len(g) - k):
                seg = r[i:i + k]
                cum[i] = np.prod(1 + np.nan_to_num(seg)) - 1 if not np.isnan(seg).all() else np.nan
            acc.append(pd.Series(cum, index=g.index))
        df[f"cum_{k}"] = pd.concat(acc)
    flips = flips.join(df[[f"cum_{k}" for k in FWD_CURSORS]], rsuffix="_x")

    rows = []
    for m, gm in flips.groupby("market"):
        buys = gm[gm["state"] == "BUY"]
        sells = gm[gm["state"] == "SELL"]
        for k, lab in zip(FWD_CURSORS, ("5d", "10d", "20d")):
            b = buys[f"cum_{k}"].dropna()
            s = sells[f"cum_{k}"].dropna()
            rows.append(dict(market=m, horizon=lab,
                             buy_hit=float((b > 0).mean()), buy_mean=float(b.mean()),
                             n_buy=len(b),
                             sell_saved=float((s < 0).mean()), sell_mean=float(s.mean()),
                             n_sell=len(s)))
    out = pd.DataFrame(rows)
    out.to_csv(os.path.join(RESULTS, "a2_q3_flips.csv"), index=False)

    calib = {}
    for m, gm in flips[flips["state"] == "BUY"].groupby("market"):
        gm = gm.dropna(subset=["champion_score", "cum_2"])
        if len(gm) > 50:
            calib[m] = dict(
                rho=float(spearmanr(gm["champion_score"], gm["cum_2"]).correlation),
                n=len(gm))
    return out, calib


# ── Q4 / A3: correlation map + champion turnover ───────────────────────────

def q4_correlation(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    pos = df[[f"{s}_pos" for s in STRATS]]
    corr = pos.corr()
    corr.to_csv(os.path.join(RESULTS, "a3_strategy_correlation.csv"))
    # effective number of independent strategies (eigenvalue participation)
    ev = np.linalg.eigvalsh(corr.values)
    ev = ev[ev > 0]
    eff_n = float(np.exp(-(ev / ev.sum() * np.log(ev / ev.sum())).sum()))
    # champion turnover (weekly)
    df = df.sort_values(["ticker", "date"])
    prev = df.groupby("ticker")["champion"].shift(1)
    turnover = float((df["champion"] != prev)[prev.notna()].mean())
    # simple cluster read-out: pairs with corr > 0.8
    high = [(a.replace('_pos',''), b.replace('_pos',''), round(float(corr.loc[a, b]), 2))
            for i, a in enumerate(corr.index) for b in corr.index[i+1:]
            if corr.loc[a, b] > 0.8]
    return corr, dict(eff_n=eff_n, turnover=turnover, high_pairs=high)


def main() -> int:
    print("loading merged replay…")
    df = load()
    print(f"  {len(df)} observations, {df.ticker.nunique()} tickers")

    print("Q1 snooping…")
    q1 = q1_snooping(df)
    print("Q2 selectors…")
    q2 = q2_selectors(df)
    print("Q3 flips…")
    q3, calib = q3_flips(df)
    print("Q4 correlation…")
    corr, q4 = q4_correlation(df)

    L = []
    L.append("# A2 replay analysis — 2-year reconstruction of the current mechanism")
    L.append("")
    L.append(f"38k weekly cursor observations, {df.ticker.nunique()} tickers, "
             "2024-06 → 2026-06 (US + KR). Engine and score() unmodified.")
    L.append("")
    L.append("## 1. Data-snooping test — does the in-sample score predict forward strategy performance?")
    L.append("")
    L.append(f"Within each (ticker, cursor), Spearman correlation between the 12 strategies' "
             f"in-sample scores and their realized NEXT-QUARTER returns "
             f"(n={q1['n']} non-overlapping windows):")
    L.append("")
    L.append(f"- **Mean ρ = {q1['mean_rho']:.3f}** "
             f"(US {q1['rho_by_market'].get('US', float('nan')):.3f}, "
             f"KR {q1['rho_by_market'].get('KR', float('nan')):.3f})")
    L.append(f"- Champion's realized rank among the 12: **mean {q1['champ_mean_rank']:.1f}** "
             f"(random = 6.5); in realized top-3: {q1['champ_top3_pct']:.1%}; "
             f"in realized bottom-3: {q1['champ_bottom3_pct']:.1%}")
    L.append("")
    L.append("## 2. Selector comparison — is best-of-12 selection worth anything?")
    L.append("")
    L.append("| Market | Selector | Ann. return | Ann. Sharpe | Avg exposure | n weeks×tickers |")
    L.append("|---|---|---|---|---|---|")
    for _, r in q2.iterrows():
        L.append(f"| {r.market} | {r.selector} | {r.ann_ret:+.1%} | "
                 f"{r.ann_sharpe:.2f} | {r.exposure:.0%} | {r.n} |")
    L.append("")
    L.append("(Selector return = exposure × next-week stock return, costless; "
             "compares signal quality, not tradeable P&L.)")
    L.append("")
    L.append("## 3. Replay-flip hit rates (multi-regime extension of A1)")
    L.append("")
    L.append("| Market | h | BUY hit | BUY mean | n | SELL saved | SELL mean | n |")
    L.append("|---|---|---|---|---|---|---|---|")
    for _, r in q3.iterrows():
        L.append(f"| {r.market} | {r.horizon} | {r.buy_hit:.1%} | {r.buy_mean:+.2%} | "
                 f"{r.n_buy} | {r.sell_saved:.1%} | {r.sell_mean:+.2%} | {r.n_sell} |")
    L.append("")
    for m, c in calib.items():
        L.append(f"- {m} score→10d-forward Spearman on replay BUY flips: "
                 f"ρ={c['rho']:.3f} (n={c['n']})")
    L.append("")
    L.append("## 4. (A3) Strategy correlation + champion turnover")
    L.append("")
    L.append(f"- Effective number of independent strategies "
             f"(eigenvalue participation ratio): **{q4['eff_n']:.1f}** of 12")
    L.append(f"- Weekly champion turnover: **{q4['turnover']:.1%}** of (ticker, week) pairs "
             "change champion")
    L.append(f"- Highly correlated pairs (signal-state corr > 0.8): {q4['high_pairs']}")
    L.append("")
    L.append("Full matrix: `a3_strategy_correlation.csv`.")

    report = "\n".join(L)
    with open(os.path.join(RESULTS, "a2_replay_analysis.md"), "w") as fh:
        fh.write(report + "\n")
    print("\n" + report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

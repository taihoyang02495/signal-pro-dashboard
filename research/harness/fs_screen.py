"""Fundamental + style-factor screen: scoring, books, random null, evaluation.

Pre-registration: research/results/fundamental_style_prereg.md. Run:
    FS_DATA=/path/to/fs python research/harness/fs_screen.py train|val|test

Layer mapping (my reading of the design doc, stated so it can be checked):
  fundamental = Growth, Profitability, Safety, Earnings Revision  (bottom-up quality)
  style       = Value, Momentum, Low Vol, Dividend               (top-down factors, regime-tilted)
"""
from __future__ import annotations

import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import fs_panel  # noqa: E402
from costs import ROUND_TRIP_COST  # noqa: E402

SPLITS = {"train": ("2010-01-01", "2018-12-31"), "val": ("2019-01-01", "2022-12-31"),
          "test": ("2023-01-01", "2026-10-31")}   # last scored month-end with a forward return
SLIP = {"US": 0.0010, "KR": 0.0015, "TW": 0.0015}   # per side, pre-registered
AUM_USD = 100e6
FX = {"US": 1.0, "KR": 1319.15, "TW": 33.016}        # pilot-day FX, used only to size positions
LIQ_SESSIONS, LIQ_PART = 20, 0.15
IMPACT_K = 0.5                                       # square-root law coefficient (assumption)

DEFAULT = {
    "winsor": 0.025, "scoring": "z", "min_sector": 10, "buffer": 2.0,
    "mom": "mom12_1", "vol": "neg_vol12", "rev": "3m",
    "rate_window": 3, "flat_band": 0.5, "tilt": 0.0,
}


def factor_metrics(p: dict) -> dict[str, list[str]]:
    r = p["rev"]
    return {
        "value": ["ep_fwd", "bp_fwd"],
        "growth": ["fwd_eps_growth", "eps_growth_1y", "bps_growth_1y"],
        "profitability": ["roe", "gpa", "fcf_a"],
        "safety": ["neg_lev", "neg_roe_sd"],
        "revision": [f"rev_eps_{r}", f"rev_tp_{r}"] if r != "accel" else ["rev_eps_3m", "rev_eps_accel"],
        "momentum": [p["mom"]],
        "lowvol": [p["vol"]],
        "dividend": ["dy_fwd"],
    }


LAYERS = {"fundamental": ["growth", "profitability", "safety", "revision"],
          "style": ["value", "momentum", "lowvol", "dividend"]}
CANDIDATES = {
    "F": {"fundamental": 1.0},
    "S": {"style": 1.0},
    "S_tilt": {"style": 1.0, "_tilt": True},
    "FS": {"fundamental": 0.5, "style": 0.5},
    "FS_tilt": {"fundamental": 0.5, "style": 0.5, "_tilt": True},
}


# ---------------------------------------------------------------- scoring
def _z_one_date(df: pd.DataFrame, cols: list[str], p: dict) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    # names without a GICS sector (mostly delisted, BDP returns none) use market-wide z
    sec = df["sector"].fillna("NA")
    big = (sec.map(sec.value_counts()) >= p["min_sector"]) & df["sector"].notna()
    for c in cols:
        x = df[c].astype(float)
        if x.notna().sum() < 5:
            out[c] = np.nan
            continue
        if p["scoring"] == "rank":
            z = x.rank(pct=True)
            z = (z - z.mean()) / z.std()
        else:
            lo, hi = x.quantile(p["winsor"]), x.quantile(1 - p["winsor"])
            x = x.clip(lo, hi)
            z = (x - x.mean()) / x.std()
        # sector re-standardise (market-wide z for small sectors)
        zs = z.groupby(sec).transform(lambda s: (s - s.mean()) / s.std() if s.notna().sum() >= 3 else s)
        z = zs.where(big, z)
        out[c] = z.clip(-3, 3)
    return out


ALL_METRICS = ["ep_fwd", "bp_fwd", "fwd_eps_growth", "eps_growth_1y", "bps_growth_1y", "roe", "gpa",
               "fcf_a", "neg_lev", "neg_roe_sd", "rev_eps_1m", "rev_eps_3m", "rev_eps_6m", "rev_tp_1m",
               "rev_tp_3m", "rev_tp_6m", "rev_eps_accel", "mom12_1", "mom6_1", "neg_vol12", "neg_vol6",
               "dy_fwd", "tp_upside", "accruals_neg", "neg_issuance_1y"]


def zscore_all(P: pd.DataFrame, p: dict) -> pd.DataFrame:
    """Sector-neutral z of every candidate metric (depends on winsor / scoring / min_sector only)."""
    return P.groupby("date", group_keys=False).apply(lambda d: _z_one_date(d, ALL_METRICS, p))


def factors_from_z(P: pd.DataFrame, Z: pd.DataFrame, p: dict) -> pd.DataFrame:
    FM = factor_metrics(p)
    F = pd.DataFrame(index=P.index)
    for f, ms in FM.items():
        sub = Z[ms]
        # factor dropped for a stock if >= half its metrics are missing (pre-registered),
        # i.e. strictly more than half must be present
        enough = sub.notna().sum(axis=1) * 2 > len(ms)
        F[f] = sub.mean(axis=1).where(enough)
    d = P["date"]
    for f in FM:
        F[f] = F[f].groupby(d).transform(lambda s: (s - s.mean()) / s.std())
    return F


def factor_scores(P: pd.DataFrame, p: dict) -> pd.DataFrame:
    return factors_from_z(P, zscore_all(P, p), p)


def regime_series(macro: pd.DataFrame, window: int, band: float) -> pd.Series:
    """rising / falling / flat from the change in US 10Y over `window` months,
    standardised by the sd of that change over the trailing 60 months (point in time)."""
    y = macro["USGG10YR Index"].sort_index()
    d = y - y.shift(window)
    sd = d.rolling(60, min_periods=24).std().fillna(d.expanding(min_periods=6).std())
    s = d / sd
    r = pd.Series("flat", index=y.index)
    r[s > band] = "rising"
    r[s < -band] = "falling"
    r[s.isna()] = np.nan
    return r


def composite(P: pd.DataFrame, F: pd.DataFrame, cand: dict, tilt_w: dict | None,
              regime: pd.Series | None) -> pd.Series:
    parts = []
    for layer in ("fundamental", "style"):
        w = cand.get(layer, 0.0)
        if not w:
            continue
        facs = LAYERS[layer]
        if cand.get("_tilt") and layer == "style" and tilt_w is not None:
            reg = P["date"].map(regime).fillna("flat")
            W = pd.DataFrame({f: reg.map(lambda r, f=f: tilt_w.get(r, {}).get(f, 1.0)) for f in facs},
                             index=P.index)
        else:
            W = pd.DataFrame(1.0, index=P.index, columns=facs)
        sub = F[facs]
        num = (sub * W).sum(axis=1, min_count=1)
        den = (W.where(sub.notna())).sum(axis=1)
        lz = num / den
        lz = lz.groupby(P["date"]).transform(lambda s: (s - s.mean()) / s.std())
        parts.append(w * lz)
    sc = pd.concat(parts, axis=1)
    return sc.sum(axis=1, min_count=1) / sum(cand.get(k, 0) for k in ("fundamental", "style"))


# ---------------------------------------------------------------- books
def investable(P: pd.DataFrame, n: int, mkt: str) -> pd.Series:
    # TURNOVER is in local currency units (KRW, TWD, USD); CUR_MKT_CAP is in millions.
    pos_local = AUM_USD * FX[mkt] / n
    cap = LIQ_SESSIONS * LIQ_PART * P["adv"]
    return cap >= pos_local


def run_book(P: pd.DataFrame, score: pd.Series, n: int, mkt: str, buffer: float,
             start: str, end: str, slip_mult: float = 1.0) -> pd.DataFrame:
    """Monthly long-only equal-weight book. Enter at rank <= n, keep while rank <= buffer*n.
    Entry/exit at the month-end close (monthly data; see the deviation note in the report)."""
    D = P.assign(score=score.values)
    D = D[(D["date"] >= start) & (D["date"] <= end)]
    D = D[investable(D, n, mkt) & D["score"].notna()]
    rt = ROUND_TRIP_COST[mkt]
    slip = SLIP[mkt] * slip_mult
    pos_local = AUM_USD * FX[mkt] / n
    held: list[str] = []
    out = []
    for dt, g in D.groupby("date", sort=True):
        g = g.sort_values("score", ascending=False)
        rank = pd.Series(np.arange(1, len(g) + 1), index=g["ticker"].values)
        keep = [t for t in held if t in rank.index and rank[t] <= buffer * n]
        new = [t for t in g["ticker"] if t not in keep][: max(0, n - len(keep))]
        book = keep + new
        sold = [t for t in held if t not in book]
        gi = g.set_index("ticker")
        cost = 0.0
        for t in new + sold:
            adv = gi["adv"].get(t, np.nan)
            volm = gi["vol_m"].get(t, np.nan)
            sig_d = (volm / math.sqrt(21)) if pd.notna(volm) else 0.02
            imp = IMPACT_K * sig_d * math.sqrt(pos_local / adv) if pd.notna(adv) and adv > 0 else 0.0
            cost += (rt / 2 + slip + imp) / n
        r = gi.loc[book, "fwd_ret"].mean() if book else 0.0
        out.append({"date": dt, "gross": r, "cost": cost, "net": r - cost, "n": len(book),
                    "turnover": len(new) / max(1, n), "k_new": len(new)})
        held = book
    return pd.DataFrame(out).set_index("date")


def random_null(P: pd.DataFrame, n: int, mkt: str, start: str, end: str, replace_k: pd.Series,
                n_books: int = 1000, seed: int = 7, slip_mult: float = 1.0) -> pd.DataFrame:
    """Turnover-matched random books: same dates, same investable set, same N, same costs, and
    each month the same number of names replaced as the strategy did (replace_k, indexed by date).
    Names that drop out of the investable universe are replaced first. Months x books net returns.

    Why matched turnover: redrawing random scores every month turns ~80% of a book over per month
    and costs ~20%/yr in KR at USD 100mn, a null no real book would face."""
    rng = np.random.default_rng(seed)
    D = P[(P["date"] >= start) & (P["date"] <= end)]
    D = D[investable(D, n, mkt)]
    rt = ROUND_TRIP_COST[mkt]
    pos_local = AUM_USD * FX[mkt] / n
    gid = {t: i for i, t in enumerate(sorted(D["ticker"].unique()))}
    G = len(gid)
    months = sorted(D["date"].unique())
    res = np.zeros((len(months), n_books))
    held = [np.array([], dtype=np.int64) for _ in range(n_books)]
    for j, dt in enumerate(months):
        g = D[D["date"] == dt]
        ids = g["ticker"].map(gid).values
        fr = np.zeros(G); fr[ids] = g["fwd_ret"].values
        sig_d = g["vol_m"].fillna(0.02 * math.sqrt(21)).values / math.sqrt(21)
        unit_l = rt / 2 + SLIP[mkt] * slip_mult + IMPACT_K * sig_d * np.sqrt(pos_local / g["adv"].clip(lower=1).values)
        unit = np.full(G, np.nan); unit[ids] = unit_l
        mean_unit = float(np.nanmean(unit_l))
        present = np.zeros(G, dtype=bool); present[ids] = True
        k = int(replace_k.get(dt, n)) if j > 0 else n
        for b in range(n_books):
            h = held[b]
            keep = h[present[h]]
            extra = max(0, k - (len(h) - len(keep)))          # forced drops count toward k
            if extra and len(keep):
                drop = rng.choice(len(keep), size=min(extra, len(keep)), replace=False)
                keep = np.delete(keep, drop)
            pool = ids[~np.isin(ids, keep)]
            new = rng.choice(pool, size=min(n - len(keep), len(pool)), replace=False)
            book = np.concatenate([keep, new])
            sold = h[~np.isin(h, book)]
            us = unit[sold]; us = np.where(np.isnan(us), mean_unit, us)
            res[j, b] = fr[book].mean() - (np.nansum(unit[new]) + us.sum()) / n
            held[b] = book
    return pd.DataFrame(res, index=months)


# ---------------------------------------------------------------- stats
def cagr(r: pd.Series) -> float:
    r = r.dropna()
    return float((1 + r).prod() ** (12 / len(r)) - 1) if len(r) else float("nan")


def deflated_sharpe(sr_m: float, n_obs: int, n_trials: int, skew: float, kurt: float,
                    sr_var_trials: float) -> float:
    """Bailey & López de Prado (2014). sr_m = monthly Sharpe of the chosen strategy's excess."""
    from scipy.stats import norm
    emc = 0.5772156649
    sr0 = math.sqrt(max(sr_var_trials, 1e-12)) * ((1 - emc) * norm.ppf(1 - 1 / max(n_trials, 2))
                                                 + emc * norm.ppf(1 - 1 / (max(n_trials, 2) * math.e)))
    denom = math.sqrt(max(1e-12, 1 - skew * sr_m + (kurt - 1) / 4 * sr_m ** 2))
    return float(norm.cdf((sr_m - sr0) * math.sqrt(n_obs - 1) / denom))


def evaluate(book: pd.DataFrame, null: pd.DataFrame, regime: pd.Series) -> dict:
    s = book["net"]
    nul_cagr = null.apply(cagr, axis=0)
    rnd_mean = null.mean(axis=1).reindex(s.index)
    ex = s - rnd_mean
    by_reg = {}
    for r in ("rising", "falling", "flat"):
        idx = regime.reindex(s.index) == r
        by_reg[r] = float(ex[idx].mean() * 12) if idx.sum() else float("nan")
    return {
        "cagr": cagr(s), "rand_median_cagr": float(nul_cagr.median()),
        "excess_pp": 100 * (cagr(s) - float(nul_cagr.median())),
        "pctile_vs_null": float((nul_cagr < cagr(s)).mean()),
        "rand_p95_minus_median_pp": 100 * float(nul_cagr.quantile(0.95) - nul_cagr.median()),
        "excess_sharpe_ann": float(ex.mean() / ex.std() * math.sqrt(12)) if ex.std() > 0 else float("nan"),
        "excess_by_regime_pp": {k: (100 * v if v == v else v) for k, v in by_reg.items()},
        "regimes_positive": int(sum(1 for v in by_reg.values() if v == v and v > 0)),
        "turnover_m": float(book["turnover"].mean()), "cost_ann_pp": 100 * float(book["cost"].mean() * 12),
        "months": int(len(s)), "avg_names": float(book["n"].mean()),
    }

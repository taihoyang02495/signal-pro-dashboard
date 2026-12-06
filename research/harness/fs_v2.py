"""Checklist model portfolio v2 (cmp-v2): regime-weighted style scores.

Design (TY, 2026-12-06, doc https://claude.ai/artifact/GL6gZhDkp8pBSX7H6QMu79):

* Six factors, sector-neutral winsorised z (TRAIN parameters):
  revision layer     revision (consensus EPS and target-price revisions)
  style layer        growth, quality (= profitability + safety), value, momentum, lowvol
  Dividend is dropped. (TY 2026-12-06: growth and quality are styles, since the regime
  version adds and subtracts style weight; revision weight raised.)
* The five styles carry a regime weight; revision is never tilted.
* Regime = two signals, each confirmed for two consecutive month-ends:
  - ISM PMI four phases (level vs 50 x 3m average vs 12m average, one month release lag)
  - US 10Y six-month change, scaled by its trailing 60m sd, +-0.75 -> Rising / Falling / Flat
* Each signal votes +1 for the style the literature favours in its state and -1
  for the one it penalises (maps below, fixed from published research, not fitted).
  Style weight w = 0.2 + 0.2 * votes, clipped to [0, 0.4], renormalised to sum 1.
  One vote: best 0.4, worst 0.0, the rest 0.2. Multiplier m = 5 * w (1 = neutral).
* Composite = REV_W * revision + (1 - REV_W) * style score, REV_W = 1/3 (grid 1/6, 1/4,
  1/3, 1/2 in v2_research/rev.py: higher helps US and TW, hurts KR; 1/3 is the middle).
  An F-quintile "band" ranking was compared and dropped (worse in most cells).
* Ranking uses the 3-month average of the composite (this month and the two before,
  per name; fewer months for new names). Added 2026-12-06 after the 5-year backfill
  showed costs of 3-8%/yr from monthly rank noise; it cuts turnover by about 40%.
* Book rule unchanged from cmp-v1: monthly; hold while rank <= 30; fill to 20 by rank;
  equal weight (fs_screen.run_book with n=20, buffer=1.5).
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import fs_panel  # noqa: E402
import fs_screen as fs  # noqa: E402

HERE = os.path.dirname(__file__)
PARAMS = json.load(open(os.path.join(HERE, "..", "results", "fs", "train_choices.json")))["params"]
STYLES = ["growth", "quality", "value", "momentum", "lowvol"]
FACTORS = ["growth", "quality", "revision", "value", "momentum", "lowvol"]
F_LAYER = ["revision"]
S_LAYER = ["growth", "quality", "value", "momentum", "lowvol"]

# (favoured, penalised). Sources: Polk, Haghbin & de Longis (JOIM 2020); MSCI Adaptive
# Multi-Factor Allocation (2018); Daniel & Moskowitz (JFE 2016) for momentum in rebounds.
PMI_MAP = {"Recovery": ("value", "lowvol"), "Expansion": ("momentum", "lowvol"),
           "Slowdown": ("lowvol", "value"), "Contraction": ("quality", "value")}
# Rising yields: value up, bond-proxy low volatility down. Falling yields: long-duration
# growth up, value down. Industry convention; AQR finds the rate link weak (see doc).
RATE_MAP = {"Rising": ("value", "lowvol"), "Falling": ("growth", "value")}
TILT = 0.2          # one vote moves a style weight by 0.2 (0.2 -> 0.4 or 0.0)
CONFIRM = 2         # months a new raw state must persist before it is adopted


def _confirm(raw: pd.Series, k: int = CONFIRM) -> pd.Series:
    out, cur, cand, cnt = [], None, None, 0
    for v in raw:
        if v is None or (isinstance(v, float) and np.isnan(v)):
            out.append(cur); continue
        if cur is None:
            cur = v
        elif v != cur:
            cnt = cnt + 1 if v == cand else 1
            cand = v
            if cnt >= k:
                cur, cand, cnt = v, None, 0
        else:
            cand, cnt = None, 0
        out.append(cur)
    return pd.Series(out, index=raw.index)


def regimes(macro: pd.DataFrame | None = None) -> pd.DataFrame:
    """Month-end regime table, point in time (PMI lagged one month for its release)."""
    M = (fs_panel.macro() if macro is None else macro).sort_index()
    M.index = pd.to_datetime(M.index)
    pmi = M["NAPMPMI Index"].shift(1)
    ma3, ma12 = pmi.rolling(3).mean(), pmi.rolling(12).mean()
    up, lvl = ma3 > ma12, pmi > 50
    raw_p = pd.Series(np.select([lvl & up, lvl & ~up, ~lvl & ~up, ~lvl & up],
                                ["Expansion", "Slowdown", "Contraction", "Recovery"], ""),
                      index=M.index).where(ma12.notna())
    y = M["USGG10YR Index"]
    d = y - y.shift(6)
    sd = d.rolling(60, min_periods=24).std().fillna(d.expanding(min_periods=6).std())
    s = d / sd
    raw_r = pd.Series(np.where(s > 0.75, "Rising", np.where(s < -0.75, "Falling", "Flat")),
                      index=M.index).where(s.notna())
    R = pd.DataFrame({"pmi_raw": raw_p, "rate_raw": raw_r,
                      "pmi": _confirm(raw_p.replace("", np.nan)), "rate": _confirm(raw_r),
                      "pmi_level": M["NAPMPMI Index"].shift(1), "ust10y": y, "ust10y_chg6m_sd": s})
    W = R.apply(lambda r: pd.Series(style_weights(r["pmi"], r["rate"])), axis=1)
    return pd.concat([R, W.add_prefix("w_")], axis=1)


def style_weights(pmi: str | None, rate: str | None) -> dict[str, float]:
    v = dict.fromkeys(STYLES, 0)
    for st, mp in ((pmi, PMI_MAP), (rate, RATE_MAP)):
        if st in mp:
            b, w = mp[st]
            v[b] += 1
            v[w] -= 1
    w = {f: min(0.4, max(0.0, 0.2 + TILT * v[f])) for f in STYLES}
    tot = sum(w.values())
    return {f: w[f] / tot for f in STYLES}


def factors(P: pd.DataFrame, Z: pd.DataFrame | None = None) -> pd.DataFrame:
    Z = fs.zscore_all(P, PARAMS) if Z is None else Z
    F8 = fs.factors_from_z(P, Z, PARAMS)
    q = F8[["profitability", "safety"]].mean(axis=1, skipna=True)
    F8["quality"] = q.groupby(P["date"]).transform(lambda s: (s - s.mean()) / s.std())
    return F8[FACTORS]


def _wmean(F: pd.DataFrame, M: pd.DataFrame, cols: list[str]) -> pd.Series:
    num = (F[cols] * M[cols]).sum(axis=1, min_count=1)
    den = M[cols].where(F[cols].notna()).sum(axis=1)
    return num / den.replace(0, np.nan)


def _zd(s: pd.Series, d: pd.Series) -> pd.Series:
    return s.groupby(d).transform(lambda x: (x - x.mean()) / x.std())


REV_W = 1 / 3       # revision share of the composite (TY 2026-12-06: raise it; 1/6 before)


def style_score(P: pd.DataFrame, F: pd.DataFrame, R: pd.DataFrame | None) -> pd.Series:
    """Regime-weighted mean of the five style z-scores, re-standardised by date.
    R=None -> static (0.2 each)."""
    d = P["date"]
    if R is None:
        W = pd.DataFrame(0.2, index=P.index, columns=STYLES)
    else:
        W = pd.DataFrame(R[[f"w_{f}" for f in STYLES]].reindex(pd.to_datetime(d.values)).fillna(0.2).values,
                         index=P.index, columns=STYLES)
    num = (F[STYLES] * W).sum(axis=1, min_count=1)
    den = W.where(F[STYLES].notna()).sum(axis=1)
    return _zd(num / den.replace(0, np.nan), d)


def scores(P: pd.DataFrame, F: pd.DataFrame, R: pd.DataFrame | None, method: str = "sum",
           rev_w: float = REV_W) -> pd.DataFrame:
    """cmp-v2 composite = rev_w * revision + (1 - rev_w) * style score (five regime-weighted
    styles: growth, quality, value, momentum, lowvol). F = revision z, S = style score.
    method "band" (F quintile, then S) was compared and dropped; kept for the record."""
    d = P["date"]
    S = style_score(P, F, R)
    rv = F["revision"]
    num = pd.concat([rev_w * rv, (1 - rev_w) * S], axis=1).sum(axis=1, min_count=1)
    den = pd.concat([rv.notna() * rev_w, S.notna() * (1 - rev_w)], axis=1).sum(axis=1)
    out = pd.DataFrame({"F": _zd(rv, d), "S": S}, index=P.index)
    if method == "sum":
        out["score"] = _zd(num / den.replace(0, np.nan), d)
    elif method == "band":
        band = out["F"].groupby(d).transform(lambda x: np.ceil(x.rank(pct=True) * 5))
        out["score"] = band * 10 + S.clip(-3, 3)
    else:
        raise ValueError(method)
    return out

SMOOTH = 3


def smooth(P: pd.DataFrame, score: pd.Series, k: int = SMOOTH) -> pd.Series:
    """k-month average of a name's score (point in time: this month and the k-1 before)."""
    df = pd.DataFrame({"t": P["ticker"].values, "d": P["date"].values, "s": score.values}, index=P.index)
    df = df.sort_values(["t", "d"])
    df["m"] = df.groupby("t")["s"].transform(lambda x: x.rolling(k, min_periods=1).mean())
    return df["m"].reindex(P.index)

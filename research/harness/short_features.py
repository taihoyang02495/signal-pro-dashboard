"""
Track A2 — leakage-safe short-volume features joined onto the US flip cohort.

For each US BUY flip at date T, use ONLY FINRA short-volume readings dated strictly
BEFORE T (as-of T−1; the day-T file isn't public until T+1), so nothing is forward-
looking. Features: level, recent mean, z-score vs trailing 60d (unusual shorting),
and 5d−20d trend (rising/falling short pressure).
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

from strength_features import build_features  # noqa: E402

SHORT = os.path.join(REPO, "research", "data", "altdata", "finra_short.csv")
SHORT_FEATS = ["sv_last", "sv_5d", "sv_z", "sv_trend"]


def _asof_features(svseries: pd.DataFrame, ticker: str, tdate: pd.Timestamp) -> dict | None:
    """svseries: tidy (date,sv_ratio) for ONE ticker, sorted. Use rows date < tdate."""
    prior = svseries[svseries["date"] < tdate]
    if len(prior) < 20:
        return None
    sv = prior["sv_ratio"].to_numpy(float)
    last = sv[-1]
    m5 = sv[-5:].mean()
    m20 = sv[-20:].mean()
    w60 = sv[-60:]
    z = (m5 - w60.mean()) / (w60.std() + 1e-9)
    return {"sv_last": last, "sv_5d": m5, "sv_z": z, "sv_trend": m5 - m20,
            "_maxdate": prior["date"].max()}


def build_short_cohort() -> pd.DataFrame:
    df = build_features("live")
    df = df[df["market"] == "US"].copy().reset_index(drop=True)
    df["fdate"] = pd.to_datetime(df["date"])
    s = pd.read_csv(SHORT)
    s["date"] = pd.to_datetime(s["date"])
    s = s.sort_values(["ticker", "date"])
    by_t = {t: g for t, g in s.groupby("ticker")}
    feats, keep = [], []
    leak_ok = True
    for r in df.itertuples():
        g = by_t.get(str(r.ticker).upper())
        if g is None:
            continue
        f = _asof_features(g, r.ticker, r.fdate)
        if f is None:
            continue
        if f.pop("_maxdate") >= r.fdate:           # leakage assertion
            leak_ok = False
        feats.append(f)
        keep.append(r.Index)
    assert leak_ok, "LEAKAGE: a short reading on/after the flip date was used"
    out = df.loc[keep].reset_index(drop=True)
    fdf = pd.DataFrame(feats).reset_index(drop=True)
    for c in SHORT_FEATS:
        out[c] = fdf[c].to_numpy()
    return out


if __name__ == "__main__":
    c = build_short_cohort()
    print(f"US flips with short features: n={len(c)} (of US cohort), base hit {c.label.mean():.1%}")
    print("short feature means by label (1=win,0=loss):")
    for f in SHORT_FEATS:
        g = c.groupby("label")[f].mean()
        print(f"  {f:9s} win={g.get(1, float('nan')):+.4f}  loss={g.get(0, float('nan')):+.4f}")
    # directional: top-tercile vs bottom-tercile sv_z hit
    for f in SHORT_FEATS:
        hi = c.loc[c[f] >= c[f].quantile(2/3), "label"].mean()
        lo = c.loc[c[f] <= c[f].quantile(1/3), "label"].mean()
        print(f"  {f:9s} hi-tercile hit {hi:.1%} vs lo-tercile {lo:.1%}  (Δ {hi-lo:+.1%})")

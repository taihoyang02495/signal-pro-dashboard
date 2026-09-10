"""
panel.py — build the per-(date, market) cross-sectional panel and score it.

Generalizes research/harness/xsection.py (which hard-codes S21/S22) into a
reusable panel with pluggable factor legs, neutralization, and an equal-weight
composite.

Composite legs — exactly three, equal weight, ZERO fitted parameters:

  F1  residual momentum        anchor. S2/S12 use roc_12_1 only as a binary
                               time-series gate, never a cross-sectional rank
                               and never beta-adjusted.
  F2  low idiosyncratic vol    the one leg with a documented bear tilt, and
                               bear power is the program's binding constraint
                               (live cohort is bull 500 / bear 33). Free —
                               reuses F1's residual series.
  F3  residual consistency     path quality, orthogonal to F1's level. Free.

Explicitly excluded, with reasons:
  rs_20d           failed as a gate (lib/selection.py), IC-lo -0.160, and at
                   20 days it is reversal-contaminated rather than momentum
  champion_score   AUC 0.489, already shelved
  ADX SNR / score-momentum / consensus   all shelved
  anything fundamental   no book value, earnings or sector column exists

Neutralization:
  beta  by construction (all legs are built from market-model residuals)
  vol   by construction (F1 is in t-stat form; adding a separate vol
        neutralization would double-count against F2)
  size  within-tercile demean on a 60d median dollar-volume proxy, validated
        against market_cap on the overlap window (--self-test)
  sector  NOT AVAILABLE — no sector column exists in any table. Deferred by
        design: if the composite has no edge unneutralized, sector
        neutralization will not create one.

Usage:
    python3 research/harness/panel.py --self-test
    python3 research/harness/panel.py --market US --start 2022-01-01
"""

from __future__ import annotations

import argparse
import os
import sys

import numpy as np
import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)
sys.path.insert(0, REPO)

import factors as F  # noqa: E402
import paths as P  # noqa: E402
from costs import INDEX_PROXY  # noqa: E402
from evaluator import closes  # noqa: E402

MIN_NAMES = 30          # data-sufficiency rail, not a tuned value
TOP_Q = 0.90            # top-decile membership threshold
SIZE_BUCKETS = 3        # terciles — see the panel-width note below
LEGS = ("f1", "f2", "f3")

# Pre-registered bar for the dollar-volume size proxy (--self-test).
DV_MCAP_RHO_BAR = 0.70


def _market_of(t: str) -> str:
    t = t.upper()
    if t.endswith((".KS", ".KQ")):
        return "KR"
    if t.endswith((".TW", ".TWO")):
        return "TW"
    return "US"


def load_ohlcv(ticker: str) -> pd.DataFrame | None:
    for d in (P.PRICES_REPLAY, P.PRICES):
        p = os.path.join(d, f"{ticker}.csv")
        if os.path.exists(p) and os.path.getsize(p) > 10:
            try:
                df = pd.read_csv(p, index_col=0, parse_dates=True)
            except Exception:
                continue
            if {"Close", "Volume"}.issubset(df.columns) and len(df):
                return df.sort_index()
    return None


def universe(market: str | None = None) -> list[str]:
    """Tickers with a cached price series.

    NOTE — SURVIVORSHIP. This is a directory listing of currently-cached names,
    i.e. current survivors; delisted losers are absent. That inflates momentum
    more than almost any other factor. It cannot be fixed without point-in-time
    constituents, which are not available. panel_bakeoff.py runs an explicit
    sensitivity split on it and the result must be reported, not papered over.
    """
    seen: set[str] = set()
    for d in (P.PRICES_REPLAY, P.PRICES):
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if not f.endswith(".csv") or f.startswith("IDX_"):
                continue
            seen.add(f[:-4])
    out = sorted(seen)
    return [t for t in out if _market_of(t) == market] if market else out


def build_panel(market: str, start: str | None = None, end: str | None = None,
                min_names: int = MIN_NAMES,
                tickers: list[str] | None = None) -> pd.DataFrame:
    """Long-format panel: date | ticker | market | f1 | f2 | f3 | dv60 | s21_raw."""
    ix = closes(INDEX_PROXY[market])
    if ix is None:
        raise SystemExit(f"no index cache for {INDEX_PROXY[market]} "
                         f"(expected IDX_*.csv in {P.PRICES_REPLAY})")

    rows = []
    for t in (tickers if tickers is not None else universe(market)):
        df = load_ohlcv(t)
        if df is None or len(df) < F.BETA_WINDOW + F.FORM // 2:
            continue
        idx_al = ix.reindex(df.index).ffill()
        fac = F.compute_all(df, idx_al)
        sub = pd.DataFrame({
            "date": df.index,
            "ticker": t,
            "market": market,
            "f1": fac["f1"].to_numpy(),
            "f2": -fac["f2_raw"].to_numpy(),     # low idio vol is the good end
            "f3": fac["f3"].to_numpy(),
            "dv60": fac["dv60"].to_numpy(),
            "s21_raw": fac["s21_raw"].to_numpy(),
        })
        rows.append(sub)

    if not rows:
        return pd.DataFrame(columns=["date", "ticker", "market", *LEGS,
                                     "dv60", "s21_raw"])

    panel = pd.concat(rows, ignore_index=True)
    panel["date"] = pd.to_datetime(panel["date"]).dt.normalize()
    if start:
        panel = panel[panel["date"] >= pd.Timestamp(start)]
    if end:
        panel = panel[panel["date"] <= pd.Timestamp(end)]

    panel = panel.dropna(subset=["f1"])
    counts = panel.groupby("date")["ticker"].transform("size")
    panel = panel[counts >= min_names]
    return panel.reset_index(drop=True)


def neutralize(panel: pd.DataFrame, by: str = "size_tercile",
               legs: tuple[str, ...] = LEGS) -> pd.DataFrame:
    """Within each (date, market): z-score each leg, then demean inside size
    buckets and re-z.

    Terciles, not deciles: the universe is 250 US / 150 KR / 100 TW, so a decile
    is 25/15/10 names — far too thin for KR/TW to support a stable bucket mean.
    """
    p = panel.copy()
    if by != "size_tercile" or "dv60" not in p.columns:
        for leg in legs:
            p[leg] = p.groupby(["date", "market"])[leg].transform(F.zscore)
        return p

    p["size_bucket"] = (
        p.groupby(["date", "market"])["dv60"]
        .transform(lambda s: pd.qcut(s.rank(method="first"), SIZE_BUCKETS,
                                     labels=False, duplicates="drop")
                   if s.notna().sum() >= SIZE_BUCKETS else 0))
    for leg in legs:
        z = p.groupby(["date", "market"])[leg].transform(F.zscore)
        z = z - z.groupby([p["date"], p["market"], p["size_bucket"]]).transform("mean")
        p[leg] = p.groupby(["date", "market"])[leg].transform(F.zscore) \
            if z.isna().all() else z
    return p


def composite(panel: pd.DataFrame, legs: tuple[str, ...] = LEGS) -> pd.DataFrame:
    """Equal-weight mean of the legs' within-(date, market) percentile ranks,
    re-ranked to a percentile. No weights to fit, nothing to overfit."""
    p = panel.copy()
    ranks = []
    for leg in legs:
        r = p.groupby(["date", "market"])[leg].transform(F.pct_rank)
        ranks.append(r)
    p["xs_score"] = pd.concat(ranks, axis=1).mean(axis=1, skipna=True)
    p["xs_pct"] = p.groupby(["date", "market"])["xs_score"].transform(F.pct_rank)
    # NaN-safe: a name without a full factor history has no decile, and
    # .astype("Int64") on a float column containing NaN raises under pandas 3.
    dec = np.floor(p["xs_pct"].to_numpy(float) * 10.0) + 1.0
    dec = np.clip(dec, 1.0, 10.0)
    p["xs_decile"] = pd.array(np.where(np.isnan(p["xs_pct"].to_numpy(float)),
                                       None, dec), dtype="Int64")
    return p


def membership_flips(panel: pd.DataFrame, q: float = TOP_Q) -> pd.DataFrame:
    """0 -> 1 entries into the top-q set, as an evaluator-contract flip stream.

    Matches xsection.xsection_flips' shape exactly: date | ticker | market |
    to_signal, so evaluator.enrich/evaluate/compare accept it unchanged.
    """
    p = panel.sort_values(["ticker", "date"]).copy()
    p["member"] = (p["xs_pct"] >= q).astype(int)
    p["prev"] = p.groupby("ticker")["member"].shift(1)
    ent = p[(p["prev"] == 0) & (p["member"] == 1)].copy()
    ent["to_signal"] = "BUY"
    ent["date"] = ent["date"].dt.strftime("%Y-%m-%d")
    return ent[["date", "ticker", "market", "to_signal", "xs_pct"]].reset_index(drop=True)


def score_panel(market: str, start: str | None = None,
                end: str | None = None) -> pd.DataFrame:
    return composite(neutralize(build_panel(market, start, end)))


# ── proxy validation ─────────────────────────────────────────────────────────

def validate_size_proxy(market: str = "US") -> dict:
    """Spearman(rank(dv60), rank(market_cap)) per date on the overlap window.

    market_cap only exists in daily_snapshots from 2026-03-13, so this can only
    be checked on the tail — but it is checkable, and the plan pre-registered
    rho >= 0.70. Below that, size neutralization gets dropped rather than
    silently trusted.
    """
    pan = build_panel(market, start="2026-03-13")
    if pan.empty:
        return {"n_days": 0, "rho": float("nan"), "pass": False,
                "note": "empty panel (no cached prices for this window)"}
    try:
        mc = P.snapshots(market=market, since="2026-03-13",
                         columns="date, ticker, market_cap")
    except Exception as e:
        return {"n_days": 0, "rho": float("nan"), "pass": False,
                "note": f"no DB: {type(e).__name__}"}
    if mc.empty:
        return {"n_days": 0, "rho": float("nan"), "pass": False,
                "note": "no market_cap rows"}

    mc["date"] = pd.to_datetime(mc["date"]).dt.normalize()
    mc["market_cap"] = pd.to_numeric(mc["market_cap"], errors="coerce")
    m = pan.merge(mc, on=["date", "ticker"], how="inner").dropna(
        subset=["dv60", "market_cap"])

    rhos = [g["dv60"].corr(g["market_cap"], method="spearman")
            for _, g in m.groupby("date") if len(g) >= MIN_NAMES]
    rhos = [r for r in rhos if pd.notna(r)]
    rho = float(np.mean(rhos)) if rhos else float("nan")
    return {"n_days": len(rhos), "rho": rho,
            "pass": bool(rho >= DV_MCAP_RHO_BAR), "note": ""}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", default="US", choices=["US", "KR", "TW"])
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    ap.add_argument("--self-test", action="store_true",
                    help="validate the dv60 size proxy against market_cap")
    args = ap.parse_args()

    if args.self_test:
        r = validate_size_proxy(args.market)
        print(f"size proxy dv60 vs market_cap [{args.market}]")
        print(f"  days={r['n_days']} mean_rho={r['rho']:.4f} "
              f"bar={DV_MCAP_RHO_BAR} pass={r['pass']} {r['note']}")
        if not r["pass"]:
            print("  -> size neutralization should be DROPPED and the failure "
                  "reported, not worked around.")
        return 0

    p = score_panel(args.market, args.start, args.end)
    if p.empty:
        print("empty panel — no cached prices. Run replay_champion first.")
        return 1
    print(f"panel {args.market}: {len(p)} rows, {p.ticker.nunique()} tickers, "
          f"{p.date.nunique()} dates [{p.date.min().date()} .. {p.date.max().date()}]")
    print(p.groupby("xs_decile")[list(LEGS)].mean().round(3).to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""
Harness evaluator — the single metric suite for ANY flip stream.

Input contract: a DataFrame with columns
    date (YYYY-MM-DD str), ticker, market, to_signal ("BUY"|"SELL")
    [optional] confidence — any monotone ranking value
Every candidate selection rule, the production baseline, and (Phase 5) the
live weekly monitor all report through this one module, so numbers are
comparable by construction.

Metrics: BUY hit rates (gross / net-of-cost / index-relative) at 1/5/10/20
trading days, SELL saved-loss rates, whipsaw (reversal ≤k days), calibration
(Spearman of `confidence` vs forward return), and bootstrap CIs on the
headline hit rate. `compare()` reports candidate-minus-baseline deltas with a
paired bootstrap.

Prices come from the shared research price caches (daily adjusted closes).
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)

import paths as P  # noqa: E402
from costs import HORIZONS_D, INDEX_PROXY, ROUND_TRIP_COST  # noqa: E402

# Resolved through paths.py, not hard-coded to the repo. These were literal
# repo paths, which silently disagreed with every other module the moment
# SIGNAL_PRO_RESEARCH_DATA pointed the data elsewhere: score_ab found its
# prices and computed ranks while evaluator found none and returned n=0 for
# every market — no error, just empty tables in the same report.
# P.DATA defaults to <repo>/research/data, so this is identical when the
# variable is unset.
PRICE_DIRS = [
    P.PRICES_REPLAY,
    P.PRICES,
]

_price_cache: dict[str, pd.Series | None] = {}

# Bars between the flip date and the assumed entry bar. 0 reproduces every
# published baseline (same-bar entry, matching the v1 engine); 1 is the
# realistic convention. Set HARNESS_ENTRY_LAG=1 to re-strike a whole run.
ENTRY_LAG = int(os.environ.get("HARNESS_ENTRY_LAG", "0"))


def closes(ticker: str) -> pd.Series | None:
    """Daily adjusted closes from whichever research cache has the ticker."""
    if ticker in _price_cache:
        return _price_cache[ticker]
    for d in PRICE_DIRS:
        for name in (ticker, ticker.replace("^", "IDX_")):
            p = os.path.join(d, f"{name}.csv")
            if os.path.exists(p) and os.path.getsize(p) > 10:
                df = pd.read_csv(p, index_col=0, parse_dates=True)
                s = df["Close"] if "Close" in df.columns else df.iloc[:, 0]
                _price_cache[ticker] = s.dropna()
                return _price_cache[ticker]
    _price_cache[ticker] = None
    return None


def fwd_ret(ticker: str, d: str, h: int, entry_lag: int | None = None) -> float:
    """Forward return over h trading days from the entry bar.

    entry_lag shifts the ENTRY bar, and it matters more than it looks:

      0 — enter at the close of the flip date itself. This is what the engine
          did (same-bar fill) and it is optimistic, because every indicator
          that produced the flip is built from that same close. Every number
          published by this program (LIVE base hit 51.0%, Confidence AUC 0.564,
          champion rel-hit US 59.1%) is struck at 0.
      1 — enter at the NEXT close, which is what you could actually transact.

    Default follows the ENTRY_LAG module constant (env HARNESS_ENTRY_LAG),
    itself defaulting to 0 so existing baselines reproduce untouched. New work
    should run at 1 — but the candidate AND its baseline must use the same
    value, or the candidate loses on an artifact rather than on merit.
    """
    s = closes(ticker)
    if s is None:
        return np.nan
    lag = ENTRY_LAG if entry_lag is None else entry_lag
    idx = s.index.normalize()
    ts = pd.Timestamp(str(d))
    pos = idx.searchsorted(ts)
    # tolerate flip dates that aren't bars for this ticker (cursor grids):
    # use the first bar ON or AFTER d as entry — but only within 7 calendar
    # days, otherwise the series doesn't cover this date (e.g. an index
    # cache that starts later than the flip) and the return would be bogus
    if pos >= len(idx) or (idx[pos] - ts).days > 7:
        return np.nan
    pos += lag
    if pos + h >= len(s) or pos >= len(s):
        return np.nan
    return float(s.iloc[pos + h] / s.iloc[pos] - 1.0)


def enrich(flips: pd.DataFrame, entry_lag: int | None = None) -> pd.DataFrame:
    """Add forward-return / relative / net columns + days_to_reversal.

    entry_lag is threaded to fwd_ret for BOTH the stock and its index, so the
    index-relative figure stays a like-for-like difference.
    """
    f = flips.copy().sort_values(["ticker", "date"]).reset_index(drop=True)
    for h in HORIZONS_D:
        fr, rel, net = [], [], []
        for _, r in f.iterrows():
            x = fwd_ret(r["ticker"], r["date"], h, entry_lag)
            ix = fwd_ret(INDEX_PROXY[r["market"]], r["date"], h, entry_lag)
            fr.append(x)
            rel.append(x - ix if not (np.isnan(x) or np.isnan(ix)) else np.nan)
            net.append(x - ROUND_TRIP_COST[r["market"]] if not np.isnan(x) else np.nan)
        f[f"fwd_{h}d"], f[f"rel_{h}d"], f[f"net_{h}d"] = fr, rel, net

    # whipsaw: next opposite flip on the same ticker, in trading days
    f["days_to_reversal"] = np.nan
    for t, g in f.groupby("ticker"):
        s = closes(t)
        if s is None:
            continue
        idx = s.index.normalize()
        g = g.sort_values("date")
        for i, (ri, row) in enumerate(g.iterrows()):
            later = g.iloc[i + 1:]
            rev = later[later["to_signal"] != row["to_signal"]]
            if len(rev):
                p0 = idx.searchsorted(pd.Timestamp(row["date"]))
                p1 = idx.searchsorted(pd.Timestamp(rev.iloc[0]["date"]))
                f.loc[ri, "days_to_reversal"] = p1 - p0
    return f


def _boot_ci(x: np.ndarray, n_boot: int = 2000, seed: int = 7) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    if len(x) < 10:
        return (np.nan, np.nan)
    stats = [(x[rng.integers(0, len(x), len(x))] > 0).mean() for _ in range(n_boot)]
    return (float(np.percentile(stats, 2.5)), float(np.percentile(stats, 97.5)))


def evaluate(flips: pd.DataFrame, label: str = "stream") -> pd.DataFrame:
    """Metric table for one flip stream (already-enriched or raw)."""
    f = flips if "fwd_10d" in flips.columns else enrich(flips)
    rows = []
    for m, g in f.groupby("market"):
        buys = g[g["to_signal"] == "BUY"]
        sells = g[g["to_signal"] == "SELL"]
        for h in HORIZONS_D:
            b = buys[f"fwd_{h}d"].dropna()
            br = buys[f"rel_{h}d"].dropna()
            s = sells[f"fwd_{h}d"].dropna()
            lo, hi = _boot_ci(br.values) if h == 10 else (np.nan, np.nan)
            rows.append(dict(
                stream=label, market=m, horizon=h,
                buy_hit=float((b > 0).mean()) if len(b) else np.nan,
                buy_rel_hit=float((br > 0).mean()) if len(br) else np.nan,
                buy_rel_hit_ci_lo=lo, buy_rel_hit_ci_hi=hi,
                buy_mean=float(b.mean()) if len(b) else np.nan,
                buy_rel_mean=float(br.mean()) if len(br) else np.nan,
                n_buy=len(b),
                sell_saved=float((s < 0).mean()) if len(s) else np.nan,
                n_sell=len(s),
            ))
        w = f.loc[g.index, "days_to_reversal"]
        rows.append(dict(stream=label, market=m, horizon=-3,
                         whipsaw_3d=float((w <= 3).mean()), n_buy=len(g)))
        if "confidence" in g.columns and g["confidence"].notna().sum() > 30:
            from scipy.stats import spearmanr
            gg = g.dropna(subset=["confidence", "fwd_10d"])
            rows.append(dict(stream=label, market=m, horizon=-1,
                             calib_rho=float(spearmanr(gg["confidence"],
                                                       gg["fwd_10d"]).correlation),
                             n_buy=len(gg)))
    return pd.DataFrame(rows)


def compare(candidate: pd.DataFrame, baseline: pd.DataFrame,
            horizon: int = 10, n_boot: int = 2000, seed: int = 7) -> dict:
    """Candidate-vs-baseline delta on the headline metric (BUY index-relative
    hit at `horizon` days) with independent bootstrap CIs per stream."""
    out = {}
    for m in sorted(set(candidate["market"]) | set(baseline["market"])):
        c = candidate[(candidate["market"] == m) & (candidate["to_signal"] == "BUY")]
        b = baseline[(baseline["market"] == m) & (baseline["to_signal"] == "BUY")]
        c = (c if f"rel_{horizon}d" in c.columns else enrich(c))[f"rel_{horizon}d"].dropna().values
        b = (b if f"rel_{horizon}d" in b.columns else enrich(b))[f"rel_{horizon}d"].dropna().values
        if len(c) < 10 or len(b) < 10:
            out[m] = dict(delta=np.nan, ci=(np.nan, np.nan), n_c=len(c), n_b=len(b))
            continue
        rng = np.random.default_rng(seed)
        deltas = [
            (c[rng.integers(0, len(c), len(c))] > 0).mean()
            - (b[rng.integers(0, len(b), len(b))] > 0).mean()
            for _ in range(n_boot)
        ]
        out[m] = dict(
            delta=float((c > 0).mean() - (b > 0).mean()),
            ci=(float(np.percentile(deltas, 2.5)), float(np.percentile(deltas, 97.5))),
            n_c=len(c), n_b=len(b),
        )
    return out

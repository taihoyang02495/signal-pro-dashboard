"""
Study A1 — live flip forward-return audit.

Measures, for every flip the system has emitted, what actually happened next:
forward returns at 1/5/10/20 trading days (gross, net of per-market costs, and
index-relative), hit rates cut by market / strategy / score decile, whipsaw
rates split by cause (champion-switch vs genuine signal change), champion
turnover, and score→forward-return rank correlation.

Data sources (no cloud credentials required):
  - Local Signal Pro Batch SQLite (US + KR, 2026-01-12 → present):
      inflection_events, daily_snapshots (best_strategy per ticker per day)
  - yfinance for forward prices (cached under research/data/prices/)

TW flips live only in Turso/bridge (TW added to the cloud pipeline 2026-05-01,
never collected locally); they are out of scope for this run and the report
says so.

Usage:
  python3 research/audit/forward_returns_audit.py            # full run
  python3 research/audit/forward_returns_audit.py --no-fetch # reuse price cache

Outputs:
  research/data/audit/flips_enriched.csv      (per-flip rows, regenerable)
  research/results/live_audit_<DATE>_summary.csv
  research/results/live_audit_<DATE>.md       (human report)
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from datetime import date

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import paths as P  # noqa: E402

DB_PATH = P.local_db() or ""   # "" → load_flips() takes the Turso leg
PRICE_CACHE = P.PRICES
AUDIT_OUT = P.AUDIT
RESULTS = P.RESULTS

HORIZONS = [1, 5, 10, 20]

# Round-trip friction per market, applied as a haircut to BUY-flip gross
# returns ("could you actually have monetized this signal"). Commission
# 0.1%/side everywhere; KR adds 0.20% sell-side tax (2026 rates: KOSPI
# 0.05% STT + 0.15% special tax, KOSDAQ 0.20% — uniform 0.20% from
# 2026-01-01), TW adds 0.30% STT on sells.
ROUND_TRIP_COST = {"US": 0.0020, "KR": 0.0040, "TW": 0.0050}

# Market proxy for index-relative returns (same currency as the stocks,
# avoids ETF tracking + FX noise).
INDEX_PROXY = {"US": "^GSPC", "KR": "^KS11", "TW": "^TWII"}


# ── data loading ────────────────────────────────────────────────────────────

def load_flips(db_path: str) -> pd.DataFrame:
    if db_path and os.path.exists(db_path):
        con = sqlite3.connect(db_path)
        flips = pd.read_sql_query(
            """SELECT date, ticker, market, company_name, from_signal, to_signal,
                      close_price, best_strategy, score, rsi, adx, macd
               FROM inflection_events ORDER BY date, ticker""",
            con,
        )
        snaps = pd.read_sql_query(
            """SELECT date, ticker, market, best_strategy
               FROM daily_snapshots ORDER BY ticker, date""",
            con,
        )
        con.close()
    else:
        # No local SQLite (fresh checkout / CI) — read the cloud DB instead.
        flips = P.query(
            """SELECT date, ticker, market, company_name, from_signal, to_signal,
                      close_price, best_strategy, score, rsi, adx, macd
               FROM inflection_events ORDER BY date, ticker""")
        snaps = P.query(
            """SELECT date, ticker, market, best_strategy
               FROM daily_snapshots ORDER BY ticker, date""")
    return flips, snaps


def fetch_prices(tickers: list[str], start: str, no_fetch: bool) -> dict[str, pd.Series]:
    """Adjusted close series per ticker, cached one CSV per ticker."""
    import yfinance as yf

    os.makedirs(PRICE_CACHE, exist_ok=True)
    out: dict[str, pd.Series] = {}
    missing = []
    for t in tickers:
        path = os.path.join(PRICE_CACHE, f"{t.replace('^', 'IDX_')}.csv")
        if os.path.exists(path):
            s = pd.read_csv(path, index_col=0, parse_dates=True).iloc[:, 0]
            out[t] = s
        elif not no_fetch:
            missing.append(t)
    # chunked bulk download for anything not cached
    for i in range(0, len(missing), 50):
        chunk = missing[i : i + 50]
        print(f"  yfinance download {i + 1}-{i + len(chunk)} of {len(missing)}…")
        data = yf.download(
            chunk, start=start, auto_adjust=True, progress=False, group_by="ticker"
        )
        for t in chunk:
            try:
                s = (data[t]["Close"] if len(chunk) > 1 else data["Close"]).dropna()
            except KeyError:
                continue
            if len(s):
                path = os.path.join(PRICE_CACHE, f"{t.replace('^', 'IDX_')}.csv")
                s.to_csv(path)
                # read back through the cache so first run and reruns are
                # byte-identical (float64 CSV round-trip)
                out[t] = pd.read_csv(path, index_col=0, parse_dates=True).iloc[:, 0]
    return out


# ── per-flip computation ────────────────────────────────────────────────────

def forward_return(closes: pd.Series, d: str, h: int) -> float:
    """Close-to-close return from flip date d to h trading days later (NaN if
    the date is missing from the series or the window hasn't matured)."""
    idx = closes.index.normalize()
    pos = idx.searchsorted(pd.Timestamp(d))
    if pos >= len(idx) or idx[pos] != pd.Timestamp(d):
        return np.nan  # flip date not a bar for this ticker (data gap)
    if pos + h >= len(closes):
        return np.nan  # window not matured yet
    return float(closes.iloc[pos + h] / closes.iloc[pos] - 1.0)


def enrich_flips(flips: pd.DataFrame, snaps: pd.DataFrame,
                 prices: dict[str, pd.Series]) -> pd.DataFrame:
    rows = []
    # prev-day champion per ticker, for whipsaw-cause attribution
    snaps = snaps.sort_values(["ticker", "date"])
    snaps["prev_best"] = snaps.groupby("ticker")["best_strategy"].shift(1)
    champ = snaps.set_index(["ticker", "date"])[["best_strategy", "prev_best"]]

    # flips per ticker sorted, for whipsaw detection
    flips = flips.sort_values(["ticker", "date"]).reset_index(drop=True)
    by_ticker = {t: g.reset_index(drop=True) for t, g in flips.groupby("ticker")}

    for _, f in flips.iterrows():
        t, d, m = f["ticker"], f["date"], f["market"]
        closes = prices.get(t)
        idx_closes = prices.get(INDEX_PROXY[m])
        r = dict(f)

        # price sanity: DB close vs yfinance adjusted close on flip date
        if closes is not None:
            pos = closes.index.normalize().searchsorted(pd.Timestamp(d))
            if pos < len(closes) and closes.index.normalize()[pos] == pd.Timestamp(d):
                yf_close = float(closes.iloc[pos])
                r["price_mismatch_pct"] = (
                    abs(yf_close - f["close_price"]) / yf_close * 100
                    if f["close_price"] else np.nan
                )
        for h in HORIZONS:
            fr = forward_return(closes, d, h) if closes is not None else np.nan
            ir = forward_return(idx_closes, d, h) if idx_closes is not None else np.nan
            r[f"fwd_{h}d"] = fr
            r[f"fwd_{h}d_rel"] = fr - ir if not (np.isnan(fr) or np.isnan(ir)) else np.nan
            r[f"fwd_{h}d_net"] = fr - ROUND_TRIP_COST[m] if not np.isnan(fr) else np.nan

        # whipsaw: opposite flip on the same ticker within k trading days.
        # Trading-day distance approximated via the ticker's own bar index.
        g = by_ticker[t]
        later = g[(g["date"] > d) & (g["to_signal"] == f["from_signal"])]
        r["days_to_reversal"] = np.nan
        if len(later) and closes is not None:
            rev_d = later.iloc[0]["date"]
            idxn = closes.index.normalize()
            p0, p1 = idxn.searchsorted(pd.Timestamp(d)), idxn.searchsorted(pd.Timestamp(rev_d))
            r["days_to_reversal"] = int(p1 - p0)

        # whipsaw cause: did the champion change on flip day?
        key = (t, d)
        if key in champ.index:
            cur, prev = champ.loc[key, "best_strategy"], champ.loc[key, "prev_best"]
            r["champion_switched"] = (
                bool(cur != prev) if isinstance(prev, str) else np.nan
            )
        else:
            r["champion_switched"] = np.nan
        rows.append(r)

    df = pd.DataFrame(rows)
    for k in (1, 2, 3, 5):
        df[f"whipsaw_{k}d"] = df["days_to_reversal"] <= k
    return df


# ── aggregation + report ────────────────────────────────────────────────────

def hit(series: pd.Series, positive: bool = True) -> tuple[float, int]:
    s = series.dropna()
    if not len(s):
        return np.nan, 0
    return float((s > 0).mean() if positive else (s < 0).mean()), len(s)


def summarize(df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    from scipy.stats import spearmanr

    buys = df[df["to_signal"] == "BUY"].copy()
    sells = df[df["to_signal"] == "SELL"].copy()
    lines = []
    rows = []

    lines.append(f"# Live flip audit — generated {date.today().isoformat()}")
    lines.append("")
    mkts = ", ".join(sorted(df["market"].unique()))
    lines.append(f"Window: {df['date'].min()} → {df['date'].max()} | "
                 f"{len(df)} flips ({len(buys)} BUY, {len(sells)} SELL) | "
                 f"markets: {mkts}")
    lines.append("")
    lines.append("Hit definition — BUY: forward return > 0; SELL: forward return < 0 "
                 "('saved loss'). `net` deducts round-trip friction "
                 f"(US {ROUND_TRIP_COST['US']:.2%}, KR {ROUND_TRIP_COST['KR']:.2%}). "
                 "`rel` is minus the market index over the same window.")
    lines.append("")

    # 1. headline hit rates by market × horizon
    lines.append("## 1. BUY-flip hit rates by market × horizon")
    lines.append("")
    lines.append("| Market | h | gross hit | net hit | index-rel hit | mean fwd | mean rel | n |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for m, g in buys.groupby("market"):
        for h in HORIZONS:
            gh, n = hit(g[f"fwd_{h}d"])
            nh, _ = hit(g[f"fwd_{h}d_net"])
            rh, _ = hit(g[f"fwd_{h}d_rel"])
            mf = g[f"fwd_{h}d"].mean()
            mr = g[f"fwd_{h}d_rel"].mean()
            lines.append(f"| {m} | {h}d | {gh:.1%} | {nh:.1%} | {rh:.1%} | "
                         f"{mf:+.2%} | {mr:+.2%} | {n} |")
            rows.append(dict(cut="market_horizon", market=m, horizon=h,
                             gross_hit=gh, net_hit=nh, rel_hit=rh,
                             mean_fwd=mf, mean_rel=mr, n=n))
    lines.append("")

    # 2. SELL-flip saved-loss rates
    lines.append("## 2. SELL-flip 'saved loss' rates (price fell after SELL)")
    lines.append("")
    lines.append("| Market | h | saved-loss rate | mean fwd | n |")
    lines.append("|---|---|---|---|---|")
    for m, g in sells.groupby("market"):
        for h in HORIZONS:
            sh, n = hit(g[f"fwd_{h}d"], positive=False)
            lines.append(f"| {m} | {h}d | {sh:.1%} | {g[f'fwd_{h}d'].mean():+.2%} | {n} |")
            rows.append(dict(cut="sell_saved", market=m, horizon=h,
                             gross_hit=sh, mean_fwd=g[f"fwd_{h}d"].mean(), n=n))
    lines.append("")

    # 3. by strategy (10d, BUY)
    lines.append("## 3. BUY 10-day hit rate by strategy")
    lines.append("")
    lines.append("| Strategy | gross hit | mean fwd | n |")
    lines.append("|---|---|---|---|")
    for s, g in buys.groupby("best_strategy"):
        sh, n = hit(g["fwd_10d"])
        if n >= 5:
            lines.append(f"| {s} | {sh:.1%} | {g['fwd_10d'].mean():+.2%} | {n} |")
            rows.append(dict(cut="strategy", strategy=s, horizon=10,
                             gross_hit=sh, mean_fwd=g["fwd_10d"].mean(), n=n))
    lines.append("")

    # 4. score deciles + rank correlation (the calibration baseline)
    lines.append("## 4. Score → forward return (calibration baseline)")
    lines.append("")
    for m, g in buys.groupby("market"):
        g = g.dropna(subset=["score", "fwd_10d"])
        if len(g) < 30:
            continue
        rho, p = spearmanr(g["score"], g["fwd_10d"])
        lines.append(f"**{m}** — Spearman ρ(score, 10d fwd) = {rho:.3f} (p={p:.3f}, n={len(g)})")
        lines.append("")
        g["decile"] = pd.qcut(g["score"], 5, labels=False, duplicates="drop") + 1
        lines.append("| Score quintile | mean score | 10d hit | mean 10d fwd | n |")
        lines.append("|---|---|---|---|---|")
        for dec, gg in g.groupby("decile"):
            dh, n = hit(gg["fwd_10d"])
            lines.append(f"| Q{dec} | {gg['score'].mean():.0f} | {dh:.1%} | "
                         f"{gg['fwd_10d'].mean():+.2%} | {n} |")
            rows.append(dict(cut="score_quintile", market=m, quintile=int(dec),
                             gross_hit=dh, mean_fwd=gg["fwd_10d"].mean(), n=n))
        rows.append(dict(cut="spearman", market=m, horizon=10, rho=rho, p=p, n=len(g)))
        lines.append("")

    # 5. whipsaw
    lines.append("## 5. Whipsaw (flip reversed within k trading days)")
    lines.append("")
    lines.append("| Market | ≤1d | ≤2d | ≤3d | ≤5d | n flips |")
    lines.append("|---|---|---|---|---|---|")
    for m, g in df.groupby("market"):
        vals = [g[f"whipsaw_{k}d"].mean() for k in (1, 2, 3, 5)]
        lines.append(f"| {m} | " + " | ".join(f"{v:.1%}" for v in vals) + f" | {len(g)} |")
        rows.append(dict(cut="whipsaw", market=m, w1=vals[0], w2=vals[1],
                         w3=vals[2], w5=vals[3], n=len(g)))
    lines.append("")
    cs = df.dropna(subset=["champion_switched"])
    if len(cs):
        sw = cs[cs["champion_switched"] == True]   # noqa: E712
        ge = cs[cs["champion_switched"] == False]  # noqa: E712
        lines.append(f"**Whipsaw cause attribution** (flips with champion data, n={len(cs)}):")
        lines.append(f"- Flip emitted on a champion-switch day: {len(sw)} "
                     f"({len(sw)/len(cs):.1%}); of those, reversed ≤3d: "
                     f"{sw['whipsaw_3d'].mean():.1%}")
        lines.append(f"- Flip from genuine signal change (same champion): {len(ge)} "
                     f"({len(ge)/len(cs):.1%}); reversed ≤3d: {ge['whipsaw_3d'].mean():.1%}")
        rows.append(dict(cut="whipsaw_cause", n_switch=len(sw), n_genuine=len(ge),
                         switch_w3=sw["whipsaw_3d"].mean(),
                         genuine_w3=ge["whipsaw_3d"].mean()))
    lines.append("")

    # 6. data quality
    mm = df["price_mismatch_pct"].dropna()
    lines.append("## 6. Data quality")
    lines.append("")
    lines.append(f"- DB close vs yfinance adjusted close: median mismatch "
                 f"{mm.median():.2f}%, >2% in {(mm > 2).mean():.1%} of flips "
                 "(dividend adjustments; flagged rows carry both prices).")
    nofwd = df["fwd_10d"].isna().mean()
    lines.append(f"- Flips without a matured/computable 10d forward window: {nofwd:.1%} "
                 "(recent flips + delisted/missing yfinance data).")
    return pd.DataFrame(rows), "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DB_PATH)
    ap.add_argument("--no-fetch", action="store_true",
                    help="use only cached prices (deterministic rerun)")
    ap.add_argument("--flips-csv", default=None,
                    help="CSV source for flips (e.g. Turso dump) instead of sqlite")
    ap.add_argument("--snaps-csv", default=None,
                    help="CSV source for snapshots, paired with --flips-csv")
    ap.add_argument("--label", default="",
                    help="suffix for output filenames (e.g. 'tw')")
    args = ap.parse_args()

    os.makedirs(AUDIT_OUT, exist_ok=True)
    os.makedirs(RESULTS, exist_ok=True)

    if args.flips_csv:
        print(f"loading flips + snapshots from CSVs ({args.flips_csv})…")
        flips = pd.read_csv(args.flips_csv)
        snaps = (pd.read_csv(args.snaps_csv) if args.snaps_csv
                 else pd.DataFrame(columns=["date", "ticker", "market",
                                            "best_strategy"]))
    else:
        print("loading flips + snapshots from local DB…")
        flips, snaps = load_flips(args.db)
    print(f"  {len(flips)} flips, {len(snaps)} snapshot rows")

    start = (pd.Timestamp(flips["date"].min()) - pd.Timedelta(days=10)).date().isoformat()
    tickers = sorted(set(flips["ticker"])) + list(INDEX_PROXY.values())
    print(f"fetching/loading prices for {len(tickers)} symbols from {start}…")
    prices = fetch_prices(tickers, start, args.no_fetch)
    print(f"  {len(prices)} price series available")

    print("computing forward returns / whipsaw / attribution…")
    df = enrich_flips(flips, snaps, prices)
    suffix = f"_{args.label}" if args.label else ""
    df.to_csv(os.path.join(AUDIT_OUT, f"flips_enriched{suffix}.csv"), index=False)

    summary, report = summarize(df)
    stamp = date.today().isoformat()
    summary.to_csv(os.path.join(RESULTS, f"live_audit_{stamp}{suffix}_summary.csv"),
                   index=False)
    report_path = os.path.join(RESULTS, f"live_audit_{stamp}{suffix}.md")
    with open(report_path, "w") as fh:
        fh.write(report + "\n")
    print(f"\nwrote {report_path}")
    print(report[:2000])
    return 0


if __name__ == "__main__":
    sys.exit(main())

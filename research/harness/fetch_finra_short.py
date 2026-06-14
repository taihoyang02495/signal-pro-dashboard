"""
Track A1 — fetch FINRA daily consolidated short-VOLUME files for the US flip universe.

Source (confirmed): https://cdn.finra.org/equity/regsho/daily/CNMSshvol{YYYYMMDD}.txt
Pipe-delimited: Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market
One file per trading day; non-trading days 404 (skipped). We download a window
covering ~90 calendar days before the earliest US flip (for z-scores / trends)
through the latest flip, filter to the US flip universe, and cache a tidy CSV:
  research/data/altdata/finra_short.csv : date,ticker,short_volume,total_volume,sv_ratio
Read-only network GETs; resume-able (skips dates already cached).
"""

from __future__ import annotations

import io
import os
import sys
import urllib.request
from datetime import date, timedelta

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
AUDIT = os.path.join(REPO, "research", "data", "audit")
OUTDIR = os.path.join(REPO, "research", "data", "altdata")
OUT = os.path.join(OUTDIR, "finra_short.csv")
URL = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol{ymd}.txt"
UA = {"User-Agent": "Mozilla/5.0 (research; signal-pro)"}


def us_universe() -> set[str]:
    a = pd.read_csv(os.path.join(AUDIT, "flips_enriched.csv"))
    return set(a[a.market == "US"].ticker.astype(str).str.upper())


def flip_date_span() -> tuple[date, date]:
    a = pd.read_csv(os.path.join(AUDIT, "flips_enriched.csv"))
    us = a[a.market == "US"]
    lo = pd.to_datetime(us.date).min().date() - timedelta(days=95)
    hi = pd.to_datetime(us.date).max().date() + timedelta(days=2)
    return lo, hi


def fetch_day(d: date, tickers: set[str]) -> pd.DataFrame | None:
    url = URL.format(ymd=d.strftime("%Y%m%d"))
    try:
        req = urllib.request.Request(url, headers=UA)
        raw = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
    except Exception:
        return None  # weekend / holiday / missing
    df = pd.read_csv(io.StringIO(raw), sep="|")
    if "Symbol" not in df.columns:
        return None
    df = df[df["Symbol"].astype(str).str.upper().isin(tickers)].copy()
    if not len(df):
        return pd.DataFrame(columns=["date", "ticker", "short_volume", "total_volume", "sv_ratio"])
    out = pd.DataFrame({
        "date": pd.to_datetime(df["Date"].astype(str), format="%Y%m%d").dt.strftime("%Y-%m-%d"),
        "ticker": df["Symbol"].astype(str).str.upper(),
        "short_volume": pd.to_numeric(df["ShortVolume"], errors="coerce"),
        "total_volume": pd.to_numeric(df["TotalVolume"], errors="coerce"),
    })
    out["sv_ratio"] = (out["short_volume"] / out["total_volume"]).clip(0, 1)
    return out


def main() -> int:
    os.makedirs(OUTDIR, exist_ok=True)
    tickers = us_universe()
    lo, hi = flip_date_span()
    have = set()
    if os.path.exists(OUT):
        prev = pd.read_csv(OUT)
        have = set(prev["date"].unique())
        parts = [prev]
    else:
        parts = []
    print(f"US universe {len(tickers)} tickers · window {lo}..{hi} · already cached {len(have)} days")
    d, n_new = lo, 0
    while d <= hi:
        ds = d.strftime("%Y-%m-%d")
        if d.weekday() < 5 and ds not in have:
            got = fetch_day(d, tickers)
            if got is not None:
                parts.append(got)
                n_new += 1
                if n_new % 20 == 0:
                    print(f"  fetched {n_new} new days (through {ds}, rows so far {sum(len(p) for p in parts)})")
        d += timedelta(days=1)
    allrows = pd.concat(parts, ignore_index=True).drop_duplicates(["date", "ticker"])
    allrows = allrows.sort_values(["ticker", "date"])
    allrows.to_csv(OUT, index=False)
    print(f"saved {OUT}: {len(allrows)} rows, {allrows['date'].nunique()} days, "
          f"{allrows['ticker'].nunique()} tickers; new days fetched {n_new}")
    print("sv_ratio describe:", allrows["sv_ratio"].describe()[["mean", "25%", "50%", "75%"]].to_dict())
    return 0


if __name__ == "__main__":
    sys.exit(main())

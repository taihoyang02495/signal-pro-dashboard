"""
Backfill validation — FINRA daily short-volume for the REPLAY US universe,
2024-03 → 2026-05 (covers the replay flip span + 90d lookback, incl. bear regimes).
Reuses fetch_finra_short.fetch_day. Output: research/data/altdata/finra_short_replay.csv
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

from fetch_finra_short import fetch_day  # noqa: E402

OUT = os.path.join(REPO, "research", "data", "altdata", "finra_short_replay.csv")
LO, HI = date(2024, 3, 20), date(2026, 5, 25)


def main() -> int:
    tickers = set(json.load(open("/tmp/replay_us_tickers.json")))
    have, parts = set(), []
    if os.path.exists(OUT):
        prev = pd.read_csv(OUT)
        have = set(prev["date"].unique())
        parts = [prev]
    print(f"replay US universe {len(tickers)} · window {LO}..{HI} · cached {len(have)} days")
    d, n = LO, 0
    while d <= HI:
        ds = d.strftime("%Y-%m-%d")
        if d.weekday() < 5 and ds not in have:
            got = fetch_day(d, tickers)
            if got is not None:
                parts.append(got)
                n += 1
                if n % 40 == 0:
                    print(f"  +{n} days (through {ds})")
        d += timedelta(days=1)
    allrows = pd.concat(parts, ignore_index=True).drop_duplicates(["date", "ticker"]).sort_values(["ticker", "date"])
    allrows.to_csv(OUT, index=False)
    print(f"saved {OUT}: {len(allrows)} rows, {allrows['date'].nunique()} days, {allrows['ticker'].nunique()} tickers; new {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

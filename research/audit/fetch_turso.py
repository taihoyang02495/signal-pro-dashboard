"""
Dump cloud (Turso) inflection_events + daily_snapshots to local CSVs for the
A1 audit. Read-only token from research/data/.env.turso (gitignored).

Usage:
  python3 research/audit/fetch_turso.py            # all markets
  python3 research/audit/fetch_turso.py --market TW
"""

from __future__ import annotations

import argparse
import os
import sys

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
OUT = os.path.join(REPO, "research", "data", "turso")


def load_env() -> None:
    path = os.path.join(REPO, "research", "data", ".env.turso")
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k, v)


def dump(sql: str, cols: list[str], path: str) -> int:
    from lib.turso_db import execute
    r = execute(sql)
    df = pd.DataFrame(r.rows, columns=cols)
    df.to_csv(path, index=False)
    return len(df)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", default=None, help="US|KR|TW (default: all)")
    args = ap.parse_args()
    load_env()
    os.makedirs(OUT, exist_ok=True)

    where = f"WHERE market = '{args.market}'" if args.market else ""
    tag = (args.market or "all").lower()

    n = dump(
        f"""SELECT date, ticker, market, company_name, from_signal, to_signal,
                   close_price, best_strategy, score, rsi, adx, macd
            FROM inflection_events {where} ORDER BY date, ticker""",
        ["date", "ticker", "market", "company_name", "from_signal", "to_signal",
         "close_price", "best_strategy", "score", "rsi", "adx", "macd"],
        os.path.join(OUT, f"inflections_{tag}.csv"))
    print(f"inflections_{tag}.csv: {n} rows")

    n = dump(
        f"""SELECT date, ticker, market, best_strategy
            FROM daily_snapshots {where} ORDER BY ticker, date""",
        ["date", "ticker", "market", "best_strategy"],
        os.path.join(OUT, f"snapshots_{tag}.csv"))
    print(f"snapshots_{tag}.csv: {n} rows  (note: cloud purges old snapshots; "
          "champion attribution is partial for older flips)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
kr_altdata_spike.py — A0: five yes/no facts about pykrx that decide the KR
data path. Runs once on GitHub Actions (KRX is not reachable from the agent
container). Writes a markdown report to stdout and --out.

  (i)   Do DELISTED names have OHLCV history?  -> survivorship removal is real
  (ii)  Does the OHLCV cross-section carry 등락률 (chg_pct)? -> adjustment path
  (iii) Do net-buy cross-sections come back for every investor we need?
  (iv)  Do KRX EPS/BPS step in April-May (annual-report timing)? -> PIT claim
  (v)   Anonymous vs KRX_ID/KRX_PW login: does anonymous return full frames?
"""

from __future__ import annotations

import argparse
import os
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import pandas as pd  # noqa: E402

from lib import kr_data as K  # noqa: E402

# A few names known to have delisted between 2019 and 2024 (tickers, not names,
# to avoid encoding issues). If any has no history the report says which.
DELISTED_PROBE = ["005440", "008080", "001500", "032640", "052330", "060310"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="research/results/kr_altdata_spike.md")
    ap.add_argument("--date", default="20240315", help="a known KRX session")
    args = ap.parse_args()
    from pykrx import stock

    L = ["# pykrx spike (A0)", "", f"login env: KRX_ID={'set' if os.environ.get('KRX_ID') else 'unset'}", "",
         "_If every probe below is empty/ERR and KRX_ID is unset, KRX is gating these endpoints behind a login "
         "from this network: register a free data.krx.co.kr account and add KRX_ID / KRX_PW as repository secrets._", ""]

    # (i) delisted history
    L += ["## (i) delisted names: OHLCV history via get_market_ohlcv_by_date(adjusted=True)", "",
          "| ticker | rows 2018-2024 | first | last |", "|---|---:|---|---|"]
    try:
        listed_now = set(stock.get_market_ticker_list(args.date, "ALL"))
    except Exception as e:
        listed_now = set(); L.append(f"_ticker list ERR {type(e).__name__}: {e}_")
    for t in DELISTED_PROBE:
        try:
            df = stock.get_market_ohlcv_by_date("20180101", "20241231", t, adjusted=True)
            n = len(df) if df is not None else 0
            L.append(f"| {t}{' (still listed)' if t in listed_now else ''} | {n} | "
                     f"{df.index.min().date() if n else ''} | {df.index.max().date() if n else ''} |")
        except Exception as e:
            L.append(f"| {t} | ERR {type(e).__name__} | | |")
        time.sleep(0.5)
    try:
        from pykrx.website.krx.market.ticker import get_stock_ticker_isin  # noqa: F401
        L.append("\n_StockTicker table loaded (includes delisted list)._")
    except Exception as e:
        L.append(f"\n_StockTicker import: {type(e).__name__}_")

    # (ii) ohlcv cross-section columns
    L += ["", "## (ii) OHLCV cross-section columns", ""]
    for board in K.BOARDS:
        try:
            raw = stock.get_market_ohlcv_by_ticker(args.date, board)
            L.append(f"- {board}: {len(raw) if raw is not None else 0} rows, columns {list(raw.columns) if raw is not None else []}")
        except Exception as e:
            L.append(f"- {board}: ERR {type(e).__name__}: {e}")
        time.sleep(0.5)

    # (iii) flows per investor
    L += ["", "## (iii) net-buy cross-sections per investor", "", "| board | investor | rows | sum 순매수거래대금 |", "|---|---|---:|---:|"]
    for board in K.BOARDS:
        for stem, label in K.INVESTORS.items():
            try:
                raw = stock.get_market_net_purchases_of_equities_by_ticker(args.date, args.date, board, label)
                col = "순매수거래대금"
                L.append(f"| {board} | {label} | {len(raw) if raw is not None else 0} | {raw[col].sum() if raw is not None and len(raw) and col in raw else 'n/a'} |")
            except Exception as e:
                L.append(f"| {board} | {label} | ERR | {type(e).__name__} |")
            time.sleep(0.5)

    # (iv) fundamentals step timing for a large cap
    L += ["", "## (iv) KRX EPS/BPS step timing — 005930, 2023-01..2024-12 (month-end values)", "", "| month | EPS | BPS | PER | PBR |", "|---|---:|---:|---:|---:|"]
    try:
        f = stock.get_market_fundamental_by_date("20230101", "20241231", "005930", freq="m")
        for d, r in f.iterrows():
            L.append(f"| {pd.Timestamp(d).strftime('%Y-%m')} | {r.get('EPS')} | {r.get('BPS')} | {r.get('PER')} | {r.get('PBR')} |")
        chg = (f["EPS"] != f["EPS"].shift(1)).sum() if "EPS" in f else "n/a"
        L.append(f"\n_EPS changed on {chg} month-ends over 24 months (expect ~2, in Mar-May)._")
    except Exception as e:
        L.append(f"ERR {type(e).__name__}: {e}")

    # (v) anonymous fetch sizes via the library rails
    L += ["", "## (v) fetch_xs through lib.kr_data rails (anonymous unless KRX_ID set)", "", "| family | board | rows | status |", "|---|---|---:|---|"]
    for fam in K.FAMILIES:
        for board in K.BOARDS:
            try:
                df = K.fetch_xs(fam, args.date, board)
                L.append(f"| {fam} | {board} | {len(df) if df is not None else 0} | ok |")
            except K.KRXEmptyError as e:
                L.append(f"| {fam} | {board} | 0 | EMPTY: {e} |")
            time.sleep(0.3)

    # index membership + index ohlcv
    L += ["", "## index", ""]
    try:
        k200 = stock.get_index_portfolio_deposit_file(K.INDEX_CODES["KOSPI200"], args.date)
        k150 = stock.get_index_portfolio_deposit_file(K.INDEX_CODES["KOSDAQ150"], args.date)
        ix = stock.get_index_ohlcv_by_date("20180101", args.date, K.INDEX_CODES["KOSPI"])
        L.append(f"- KOSPI200 members on {args.date}: {len(k200)}; KOSDAQ150: {len(k150)}; KOSPI index bars since 2018: {len(ix)}, cols {list(ix.columns)}")
    except Exception as e:
        L.append(f"- index ERR {type(e).__name__}: {e}")

    md = "\n".join(L) + "\n"
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as fh:
        fh.write(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())

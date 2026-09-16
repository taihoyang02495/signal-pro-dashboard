#!/usr/bin/env python3
"""
kr_altdata_backfill.py — year-sliced KRX cross-section backfill (pykrx).

Two modes:

  --year 2019 --families ohlcv,mcap,fund,flows [--to-turso]
      Every XKRX session of the year, both boards, each family -> one CSV per
      (family, year) under research/data/altdata/kr/, all names. With
      --to-turso, rows for names in the point-in-time universe (from
      universe_pit.csv, which must exist) are also INSERT-OR-IGNORE'd.
      A session whose fetch is empty is logged and the job FAILS at the end:
      a backfill's job is completeness, so a gap is an error, not a shadow.

  --universe --start 2016-12 --end today
      Month-end listing (both boards), KOSPI200 / KOSDAQ150 membership and
      market-cap rank -> universe_pit.csv + kr_universe_pit. This is what
      makes the backtest universe point-in-time and survivorship-free.

Idempotent: existing CSV rows for a date are skipped; Turso is INSERT OR IGNORE.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import date, datetime

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

from lib import kr_data as K  # noqa: E402

ALT = os.path.join(REPO, "research", "data", "altdata", "kr")


def sessions(start: str, end: str) -> pd.DatetimeIndex:
    import exchange_calendars as xc
    cal = xc.get_calendar("XKRX")
    return cal.sessions_in_range(pd.Timestamp(start), pd.Timestamp(end))


def _phantom_dates(ohlcv_csv: str) -> set[str]:
    """Dates already in the OHLCV CSV whose cross-section has zero volume:
    market holidays the calendar does not know (see kr_data.is_phantom_session)."""
    if not os.path.exists(ohlcv_csv):
        return set()
    try:
        d = pd.read_csv(ohlcv_csv, usecols=["date", "volume"])
        v = d.groupby("date")["volume"].sum()
        return set(v[v == 0].index.astype(str))
    except Exception:
        return set()


def _csv(family: str, year: int) -> str:
    return os.path.join(ALT, f"{family}_{year}.csv")


def _existing_dates(path: str) -> set[str]:
    """Dates already complete in the CSV: BOTH boards present. A job killed
    between the KOSPI and KOSDAQ writes of one date leaves that date half
    done; counting it as done would drop the KOSDAQ half for good."""
    if not os.path.exists(path):
        return set()
    try:
        d = pd.read_csv(path, usecols=["date", "board"])
        n = d.drop_duplicates().groupby("date")["board"].nunique()
        return set(n[n >= len(K.BOARDS)].index.astype(str))
    except Exception:
        return set()


def backfill_year(year: int, families: list[str], to_turso: bool, universe_csv: str | None,
                  sleep: float) -> int:
    os.makedirs(ALT, exist_ok=True)
    today = date.today().isoformat()
    ses = sessions(f"{year}-01-01", min(f"{year}-12-31", today))
    uni = None
    if to_turso:
        if not universe_csv or not os.path.exists(universe_csv):
            raise SystemExit("--to-turso needs universe_pit.csv (run --universe first)")
        u = pd.read_csv(universe_csv, dtype={"ticker": str})
        u["date"] = pd.to_datetime(u["date"])
        uni = u
        from lib.turso_db import init_db, log_kr_ingest, upsert_kr
        init_db()                                   # idempotent; the kr_* tables are new
    failures = []
    phantom = _phantom_dates(_csv("ohlcv", year))   # holidays the calendar does not know
    for fam in families:
        path = _csv(fam, year)
        have = _existing_dates(path)
        for d in ses:
            ds = d.strftime("%Y-%m-%d")
            if ds in have or ds in phantom:
                continue
            for board in K.BOARDS:
                try:
                    df = K.fetch_xs(fam, d, board, sleep=sleep)
                except K.KRXEmptyError as e:
                    if ds in phantom:               # the other board just proved it a holiday
                        break
                    failures.append(str(e))
                    if to_turso:
                        log_kr_ingest(ds, fam, board, 0, "FAIL", str(e))
                    continue
                if df is None:
                    continue
                if fam == "ohlcv" and K.is_phantom_session(df):
                    print(f"[ohlcv {ds}] phantom session (zero volume) — holiday, skipped", flush=True)
                    phantom.add(ds)
                    break
                out = df.reset_index()
                out.to_csv(path, mode="a", header=not os.path.exists(path), index=False)
                if to_turso:
                    # universe as of the previous month-end
                    prev = uni[uni["date"] < d]
                    tick = set(prev[prev["date"] == prev["date"].max()]["ticker"]) if len(prev) else None
                    n = upsert_kr(fam, K.rows_for_turso(fam, df, tick))
                    log_kr_ingest(ds, fam, board, n, "ok")
                time.sleep(sleep)
            print(f"[{fam} {ds}] done", flush=True)
    for fam in families:                            # a resumed year may hold a board twice, or phantom rows
        path = _csv(fam, year)
        if os.path.exists(path):
            full = pd.read_csv(path, dtype={"ticker": str})
            dd = full.drop_duplicates(subset=["date", "ticker", "board"], keep="last")
            dd = dd[~dd["date"].astype(str).isin(phantom)]
            if len(dd) < len(full):
                dd.to_csv(path, index=False)
                print(f"[{fam} {year}] dropped {len(full) - len(dd)} duplicate/phantom rows", flush=True)
    if failures:
        print(f"\n{len(failures)} EMPTY cross-sections:\n  " + "\n  ".join(failures[:50]), file=sys.stderr)
        return 1
    return 0


def build_universe(start: str, end: str, top_k: int, to_turso: bool, sleep: float) -> int:
    from pykrx import stock
    os.makedirs(ALT, exist_ok=True)
    ses = sessions(start, end)
    month_ends = ses.to_series().groupby(ses.to_period("M")).max()
    rows = []
    for d in month_ends:
        ds = d.strftime("%Y%m%d")
        try:
            k200 = set(map(str, stock.get_index_portfolio_deposit_file(K.INDEX_CODES["KOSPI200"], ds)))
            time.sleep(sleep)
            k150 = set(map(str, stock.get_index_portfolio_deposit_file(K.INDEX_CODES["KOSDAQ150"], ds)))
            time.sleep(sleep)
            parts = []
            for board in K.BOARDS:
                m = K.fetch_xs("mcap", d, board, sleep=sleep)
                if m is not None:
                    parts.append(m)
            mc = pd.concat(parts) if parts else pd.DataFrame()
        except K.KRXEmptyError as e:
            print(f"[universe {ds}] EMPTY: {e}", file=sys.stderr)
            continue
        if not len(mc):
            continue
        mc = mc.sort_values("mcap", ascending=False)
        mc["mcap_rank"] = range(1, len(mc) + 1)
        keep = K.pit_universe(mc, k200, k150, top_k)
        for t in keep:
            b = mc.loc[t, "board"] if t in mc.index else None
            r = int(mc.loc[t, "mcap_rank"]) if t in mc.index else None
            rows.append({"date": d.strftime("%Y-%m-%d"), "ticker": t, "board": b,
                         "in_kospi200": int(t in k200), "in_kosdaq150": int(t in k150), "mcap_rank": r})
        print(f"[universe {ds}] {len(keep)} names", flush=True)
    out = pd.DataFrame(rows)
    path = os.path.join(ALT, "universe_pit.csv")
    out.to_csv(path, index=False)
    print(f"wrote {path}: {len(out)} rows, {out['date'].nunique()} month-ends")
    if to_turso and len(out):
        from lib.turso_db import init_db, upsert_kr
        init_db()                                   # idempotent; the kr_* tables are new
        n = upsert_kr("universe", out.to_dict("records"))
        print(f"turso kr_universe_pit: {n} statements")
    return 0


def build_index(start: str, end: str) -> int:
    """KOSPI index OHLCV (pykrx code 1001) -> altdata/kr/index_kospi.csv, the
    benchmark series and the regime input for the bake-off."""
    from pykrx import stock
    os.makedirs(ALT, exist_ok=True)
    df = stock.get_index_ohlcv_by_date(start.replace("-", ""), end.replace("-", ""), K.INDEX_CODES["KOSPI"])
    if df is None or not len(df):
        raise SystemExit("KOSPI index fetch returned empty")
    out = df.rename(columns={"시가": "Open", "고가": "High", "저가": "Low", "종가": "Close", "거래량": "Volume", "거래대금": "Value"})
    out.index.name = "Date"
    path = os.path.join(ALT, "index_kospi.csv")
    out.to_csv(path)
    print(f"wrote {path}: {len(out)} bars {out.index.min().date()} .. {out.index.max().date()}")
    return 0


def preflight(sleep: float) -> bool:
    """One cross-section from the most recent session, a single attempt.

    KRX gates its data endpoints behind a (free) login; anonymous calls from
    a GitHub runner come back as non-JSON, which pykrx turns into empty
    frames. Without this check a backfill job spends its whole timeout
    retrying empties. Fails fast with an actionable message instead.
    """
    last = sessions("2016-12-01", date.today().isoformat())[-1]
    try:
        K.fetch_xs("mcap", last, "KOSPI", retries=1, sleep=sleep)
        return True
    except K.KRXEmptyError as e:
        has_login = bool(os.environ.get("KRX_ID")) and bool(os.environ.get("KRX_PW"))
        hint = ("KRX_ID/KRX_PW are set but the cross-section is still empty: check the account "
                "at data.krx.co.kr or whether KRX changed its login flow"
                if has_login else
                "repository secrets KRX_ID / KRX_PW are not set: register a free account at "
                "data.krx.co.kr and add both as GitHub Actions secrets")
        print(f"::error::KRX preflight failed ({e}). {hint}", file=sys.stderr)
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", action="store_true", help="fetch KOSPI index OHLCV")
    ap.add_argument("--year", type=int)
    ap.add_argument("--families", default="ohlcv,mcap,fund,flows")
    ap.add_argument("--universe", action="store_true")
    ap.add_argument("--start", default="2016-12-01")
    ap.add_argument("--end", default=date.today().isoformat())
    ap.add_argument("--top-k", type=int, default=300)
    ap.add_argument("--to-turso", action="store_true")
    ap.add_argument("--sleep", type=float, default=K.POLITE_SLEEP)
    args = ap.parse_args()
    if not preflight(args.sleep):
        return 2
    if args.index:
        return build_index(args.start, args.end)
    if args.universe:
        return build_universe(args.start, args.end, args.top_k, args.to_turso, args.sleep)
    if args.year is None:
        raise SystemExit("--year or --universe required")
    fams = [f.strip() for f in args.families.split(",") if f.strip()]
    return backfill_year(args.year, fams, args.to_turso, os.path.join(ALT, "universe_pit.csv"), args.sleep)


if __name__ == "__main__":
    sys.exit(main())

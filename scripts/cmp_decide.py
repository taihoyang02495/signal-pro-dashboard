#!/usr/bin/env python3
"""
cmp_decide.py — write one rebalance decision of the checklist model portfolio.

    python3 scripts/cmp_decide.py --id 2026-12-06 --asof 2026-11-30 \
        --backfill-dir /path/to/backfill --variant static --decided-at 2026-12-06T15:00:00Z

cmp-v2: the checklist comes from research/harness/cmp_backfill.py (run with --tech),
whose last month carries every universe name with its 3-month-average score, rank,
factor z-scores, technical state and per-name cost estimate. The selection is
re-applied here to the LIVE holdings (the last decision's targets); the first live
decision starts from the backfill's holdings, and those names are marked "carried".

Reads the checklist files made by research/harness/fs_live.py, the Signal Pro
technical state of each name ({"US": {"asof": d, "states": {ticker: state}}, ...};
in CI this comes from daily_snapshots), and the holdings implied by the last
decision under portfolio/decisions/. The technical state is recorded in the
checklist for display only: from cmp-v2.1 (2026-12-08) select() fills by rank
alone. Applies lib/cmp_book.select and writes
portfolio/decisions/<id>.json. Commit the file BEFORE the session it fills at:
its commit time is the record that the decision preceded the prices.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import sys
from datetime import datetime, timezone

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from lib import cmp_book as B  # noqa: E402
from lib.collect_session import next_session_open  # noqa: E402

DEC_DIR = os.path.join(REPO, "portfolio", "decisions")
FACTORS = ["growth", "quality", "revision", "value", "momentum", "lowvol"]          # cmp-v2


TRADING_KINDS = ("inception", "rebalance")


SHADOW_DIR = os.path.join(REPO, "portfolio", "shadow_monthly")


def last_decision(before_id: str, dec_dir: str = DEC_DIR) -> dict | None:
    """The last decision that traded (a 'monitor' file only displays scores)."""
    files = sorted(f for f in glob.glob(os.path.join(dec_dir, "*.json")) if os.path.basename(f)[:-5] < before_id)
    for f in reversed(files):
        d = json.load(open(f))
        if d.get("kind") in TRADING_KINDS:
            return d
    return None


def effective_session(market: str, decided_at: datetime) -> str:
    """First session whose open is after the decision time."""
    import exchange_calendars as xcals
    from lib.collect_session import EXCHANGE
    cal = xcals.get_calendar(EXCHANGE[market])
    ts = pd.Timestamp(decided_at)
    s = cal.date_to_session(pd.Timestamp(ts.tz_convert(cal.tz).date()), direction="next")
    while cal.session_open(s) <= ts:
        s = cal.next_session(s)
    return s.strftime("%Y-%m-%d")


def tech_from_db(decided: pd.Timestamp) -> dict:
    """Latest published Signal Pro state per ticker, on or before the decision time."""
    from lib.turso_db import execute
    out = {}
    for m in ["US", "KR", "TW"]:
        r = execute("SELECT MAX(date) FROM daily_snapshots WHERE market=? AND date<=?",
                    [m, decided.strftime("%Y-%m-%d")])
        d = r.rows[0][0] if r.rows else None
        r = execute("SELECT s.ticker, s.signal, s.date FROM daily_snapshots s JOIN (SELECT ticker, MAX(date) d "
                    "FROM daily_snapshots WHERE market=? AND date<=? AND date>=date(?, '-10 days') GROUP BY ticker) x "
                    "ON s.ticker=x.ticker AND s.date=x.d WHERE s.market=?", [m, d, d, m]) if d else None
        out[m] = {"asof": d, "source": "daily_snapshots", "states": {t: sig for t, sig, _ in (r.rows if r else [])}}
    return out


def _f(x):
    try:
        v = float(x)
        return round(v, 4) if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True)
    ap.add_argument("--asof", required=True)
    ap.add_argument("--backfill-dir", required=True)
    ap.add_argument("--variant", default="static", choices=["static", "regime"])
    ap.add_argument("--tech", help="JSON file of states; omit to read the latest snapshots from Turso")
    ap.add_argument("--decided-at", default=None)
    ap.add_argument("--kind", default="rebalance", choices=["inception", "rebalance", "monitor"])
    ap.add_argument("--book", default="live", choices=["live", "shadow"],
                    help="live = weekly book (portfolio/decisions); shadow = monthly book (portfolio/shadow_monthly)")
    ap.add_argument("--fill-at", action="append", default=[], metavar="MKT=YYYY-MM-DD:close",
                    help="owner override: fill this market at that session's close (repeatable)")
    a = ap.parse_args()
    override = {}
    for o in a.fill_at:
        mk, rest = o.split("=", 1)
        day, how = rest.split(":", 1)
        if how != "close":
            raise SystemExit(f"--fill-at {o}: only ':close' is supported")
        override[mk] = day
    dec_dir = DEC_DIR if a.book == "live" else SHADOW_DIR
    decided = pd.Timestamp(a.decided_at or datetime.now(timezone.utc).isoformat())
    decided = decided.tz_localize("UTC") if decided.tzinfo is None else decided.tz_convert("UTC")
    tech = json.load(open(a.tech)) if a.tech else tech_from_db(decided)
    prev = last_decision(a.id, dec_dir)
    out = {"id": a.id, "kind": a.kind, "rule_version": B.RULE_VERSION, "decided_at": decided.isoformat(),
           "scores_asof": a.asof, "n": B.N_NAMES, "buffer": B.BUFFER, "markets": {}}
    out["variant"] = a.variant
    for m in ["US", "KR", "TW"]:
        bf = json.load(open(os.path.join(a.backfill_dir, f"backfill_{a.variant}_{m}.json")))
        last = bf["months"][-1]
        if m == "US":
            out["cadence"] = bf.get("cadence", "monthly")
            if bf.get("below_bar"):
                out["below_bar"] = ("below bar: weekly trading failed the pre-registered no-harm test "
                                    "(research/results/cmp_weekly_result.md); owner decision 2026-12-08")
        if last["date"] != a.asof:
            raise SystemExit(f"{m}: backfill ends {last['date']}, not {a.asof}")
        rows = last["checklist"]
        st = tech.get(m, {}).get("states", {})
        for r in rows:                      # the tech file given here wins over the backfill's
            if st:
                r["tech"] = st.get(r["ticker"])
        sfx = {"KR": ".KS", "TW": ".TW"}.get(m, "")
        bb2y = {r["bbg"]: r["ticker"] for r in rows}
        y = lambda b: bb2y.get(b) or (b.split()[0].replace("/", "-") + sfx)  # noqa: E731
        if prev:
            held = prev["markets"][m]["targets"]
            carried = []
        else:
            held = [y(t) for t in last["held_before"]]
            carried = held
        targets, trades = B.select(rows, held)
        tg = [t["ticker"] for t in targets]
        trade_t = {t["ticker"] for t in trades}
        out["markets"][m] = {
            "effective_session": override.get(m) or effective_session(m, decided),
            "tech_asof": tech.get(m, {}).get("asof"),
            "regime": last.get("regime"),
            "targets": tg,
            "target_detail": targets,
            "trades": trades,
            "carried": [t for t in carried if t in tg],
            "cost_side": {r["ticker"]: r["cost_side"] for r in rows
                          if r["ticker"] in set(tg) | trade_t | set(held) and r.get("cost_side") is not None},
            "checklist": rows,
        }
        if m in override:
            out["markets"][m]["fill_at"] = "close"
            out["markets"][m]["fill_note"] = ("owner override: filled at the " + override[m] +
                                              " close, the same close the scores use (no next-open lag)")
        print(m, "eff", out["markets"][m]["effective_session"], "targets", len(targets),
              "trades", len(trades), "carried", len(out["markets"][m]["carried"]),
              "rule", B.RULE_VERSION)
    os.makedirs(dec_dir, exist_ok=True)
    p = os.path.join(dec_dir, f"{a.id}.json")
    if a.kind == "monitor":
        # monitor: what the rule WOULD do; the book ignores it, the page shows it as a preview
        for m in out["markets"].values():
            m["preview_only"] = True
    if os.path.exists(p):
        raise SystemExit(f"{p} exists: decisions are never rewritten")
    json.dump(out, open(p, "w"), ensure_ascii=False, indent=1)
    print("wrote", p)


if __name__ == "__main__":
    main()

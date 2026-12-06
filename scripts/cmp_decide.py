#!/usr/bin/env python3
"""
cmp_decide.py — write one rebalance decision of the checklist model portfolio.

    python3 scripts/cmp_decide.py --id 2026-12-06 --asof 2026-11-30 \
        --checklist-dir /path/to/live --tech tech.json --decided-at 2026-12-06T13:00:00Z

Reads the checklist files made by research/harness/fs_live.py, the Signal Pro
technical state of each name ({"US": {"asof": d, "states": {ticker: state}}, ...};
in CI this comes from daily_snapshots), and the holdings implied by the last
decision under portfolio/decisions/. Applies lib/cmp_book.select and writes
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
FACTORS = ["growth", "profitability", "safety", "revision", "value", "momentum", "lowvol", "dividend"]


TRADING_KINDS = ("inception", "rebalance")


def last_decision(before_id: str) -> dict | None:
    """The last decision that traded (a weekly 'monitor' file only displays scores)."""
    files = sorted(f for f in glob.glob(os.path.join(DEC_DIR, "*.json")) if os.path.basename(f)[:-5] < before_id)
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
    ap.add_argument("--checklist-dir", required=True)
    ap.add_argument("--tech", help="JSON file of states; omit to read the latest snapshots from Turso")
    ap.add_argument("--decided-at", default=None)
    ap.add_argument("--kind", default="rebalance", choices=["inception", "rebalance", "monitor"])
    a = ap.parse_args()
    decided = pd.Timestamp(a.decided_at or datetime.now(timezone.utc).isoformat())
    decided = decided.tz_localize("UTC") if decided.tzinfo is None else decided.tz_convert("UTC")
    tech = json.load(open(a.tech)) if a.tech else tech_from_db(decided)
    prev = last_decision(a.id)
    out = {"id": a.id, "kind": a.kind, "rule_version": B.RULE_VERSION, "decided_at": decided.isoformat(),
           "scores_asof": a.asof, "n": B.N_NAMES, "buffer": B.BUFFER, "markets": {}}
    for m in ["US", "KR", "TW"]:
        df = pd.read_csv(os.path.join(a.checklist_dir, f"{m}_checklist_{a.asof.replace('-', '')}.csv"))
        st = tech.get(m, {}).get("states", {})
        rows = []
        for r in df.itertuples(index=False):
            rk = getattr(r, "rank")
            rows.append({
                "ticker": r.yticker, "bbg": r.ticker, "name": (getattr(r, "name", None) if isinstance(getattr(r, "name", None), str) else None),
                "sector": r.sector if isinstance(r.sector, str) else None,
                "rank": int(rk) if pd.notna(rk) else None,
                "score": _f(r.score), "F": _f(r.F), "S": _f(r.S), "F_pct": _f(r.F_pct), "S_pct": _f(r.S_pct),
                **{f: _f(getattr(r, f)) for f in FACTORS},
                "tech": st.get(r.yticker), "investable": bool(r.investable),
            })
        held = prev["markets"][m]["targets"] if prev else []
        targets, trades = B.select(rows, held)
        out["markets"][m] = {
            "effective_session": effective_session(m, decided),
            "tech_asof": tech.get(m, {}).get("asof"),
            "targets": [t["ticker"] for t in targets],
            "target_detail": targets,
            "trades": trades,
            "checklist": sorted(rows, key=lambda r: (r["rank"] is None, r["rank"] or 0)),
        }
        print(m, "eff", out["markets"][m]["effective_session"], "targets", len(targets),
              "trades", len(trades), "BUY-priority adds", sum(1 for t in targets if t["reason"] == B.REASON_ENTER_BUY))
    os.makedirs(DEC_DIR, exist_ok=True)
    p = os.path.join(DEC_DIR, f"{a.id}.json")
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

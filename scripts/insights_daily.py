"""
insights_daily.py — write today's insight cards for one market (phase 2, display only).

Runs as the last step of collect-{kr,tw,us}.yml, after signaldb_daily.py, so it reads the
session's trend_events, the latest weekly fund_events, flows and the IC monitor's status.
Rules: lib/insights.py. Replaces that session's cards (a re-run of the collect rewrites them).

    python scripts/insights_daily.py --market KR
    python scripts/insights_daily.py --market KR --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lib import insights as INS  # noqa: E402


def q(sql, args=None):
    from lib.turso_db import execute
    try:
        r = execute(sql, args or [])
    except Exception as e:  # noqa: BLE001 — a table that has not been written yet reads as empty
        if "no such table" in str(e).lower():
            return []
        raise
    return [dict(zip(r.columns, x)) for x in r.rows]


def run(market, dry=False):
    from lib.turso_db import execute_batch
    res = INS.build(q, market)
    cards = res["cards"]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    print(f"insights {market}: session {res['date']} (prev {res.get('prev')}), {len(cards)} cards, "
          f"{sum(1 for c in cards if c['evidence']['status'] != 'none')} with IC evidence (watch or alive), "
          f"{sum(1 for c in cards if c['impact']['held'])} on holdings")
    for c in cards[:INS.CAP]:
        print(f"  {c['score']:5.2f} {c['ticker']:<12} {c['impact']['text'][:40]:<40} "
              f"{' / '.join(x['label'] + ' ' + x['text'] for x in c['changes'])[:80]}")
    if dry or not res["date"]:
        return res
    stmts = [(s, None) for s in INS.DDL]
    stmts.append(("DELETE FROM insight_cards WHERE market=? AND date=?", [market, res["date"]]))
    stmts += [("INSERT OR REPLACE INTO insight_cards VALUES (?,?,?,?,?,?)",
               [res["date"], market, c["ticker"], c["score"], json.dumps(c, ensure_ascii=False), now])
              for c in cards]
    for i in range(0, len(stmts), 200):
        execute_batch(stmts[i:i + 200])
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", required=True, choices=["US", "KR", "TW"])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    run(a.market, a.dry_run)

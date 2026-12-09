#!/usr/bin/env python3
"""
trend_shadow_monthly.py — two monthly shadow records from trend_states (display only).

1. MA display check. TY chose close vs SMA120 + SMA20/120 alignment (2026-12-08),
   while the pre-registered G1 rule picked close vs SMA200 + SMA50/200
   (research/results/technical_v3_A1_results.md). Each completed month we log how
   often the two disagree at month-end: below120 vs below200, align20/120 down vs
   align50/200 down.

2. TW COMMON shadow book (below bar in A1: TEST +12.5% vs random, VAL +6.6%, DSR
   far below 0.95). At each month-end: TW names with 12-1 momentum in the top
   quintile (mom_pct >= 80) AND close > SMA200, equal weight. Next month-end we
   record the book's return, the equal-weight return of all stored TW names, and
   the book's percentile among 1,000 random books of the same size (seed fixed).
   Stop/review rule (pre-set): after 12 months, cumulative excess <= 0 AND
   percentile in the bottom 10% -> stop; review in December 2027.
   Universe = the dashboard's TW names (top 100 by cap), not the CMP index
   universe. Prices = trend_states.close (Yahoo, the collector's series).

A month is "complete" once trend_states has a date in a later month. Idempotent:
months already stored are skipped. Nothing here feeds ranking or orders.

  python scripts/trend_shadow_monthly.py [--dry-run]
"""
import argparse
import json
import os
import random
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from lib.turso_db import execute  # noqa: E402

MARKETS = ("US", "KR", "TW")
TOP_PCT = 80.0
N_RANDOM = 1000
SEED = 20261208


def rows(sql, args=None):
    r = execute(sql, args or [])
    return [dict(zip(r.columns, x)) for x in r.rows]


def ensure_tables():
    execute("""CREATE TABLE IF NOT EXISTS trend_shadow_monthly (
        month TEXT NOT NULL, market TEXT NOT NULL, kind TEXT NOT NULL,
        asof TEXT, payload TEXT, created_at TEXT,
        PRIMARY KEY (month, market, kind))""")


def month_ends(market):
    """[(month, last stored date)] for months that are complete (a later month exists)."""
    ds = [r["d"] for r in rows("SELECT DISTINCT date AS d FROM trend_states WHERE market=? ORDER BY d", [market])]
    last = {}
    for d in ds:
        last[d[:7]] = d
    months = sorted(last)
    return [(m, last[m]) for m in months[:-1]]          # the newest month is still open


def snapshot(market, date):
    return rows("SELECT ticker, close, above120, align, above200, align50_200, mom12_1 "
                "FROM trend_states WHERE market=? AND date=?", [market, date])


def mom_pct(snap):
    v = sorted(r["mom12_1"] for r in snap if r["mom12_1"] is not None)
    out = {}
    for r in snap:
        m = r["mom12_1"]
        if m is None or len(v) < 2:
            continue
        below = sum(1 for x in v if x < m)
        out[r["ticker"]] = 100.0 * below / (len(v) - 1)
    return out


def ma_compare(snap):
    """Disagreement shares between the chosen display and the G1 pick."""
    def share(a, b):
        pairs = [(r[a], r[b]) for r in snap if r[a] is not None and r[b] is not None]
        if not pairs:
            return None, 0
        return sum(1 for x, y in pairs if x != y) / len(pairs), len(pairs)
    below, n1 = share("above120", "above200")
    al = [(r["align"], r["align50_200"]) for r in snap if r["align"] and r["align50_200"]]
    align_dis = sum(1 for x, y in al if x != y) / len(al) if al else None
    return {
        "n": len(snap),
        "position_disagree": below, "position_n": n1,
        "align_disagree": align_dis, "align_n": len(al),
        "below120": sum(1 for r in snap if r["above120"] == 0),
        "below200": sum(1 for r in snap if r["above200"] == 0),
        "align_down_20_120": sum(1 for r in snap if r["align"] == "down"),
        "align_down_50_200": sum(1 for r in snap if r["align50_200"] == "down"),
    }


def common_picks(snap):
    pct = mom_pct(snap)
    return sorted(r["ticker"] for r in snap
                  if pct.get(r["ticker"], -1) >= TOP_PCT and r["above200"] == 1 and r["close"])


def book_result(picks, prev, cur):
    """Return of an equal-weight book from prev snapshot closes to cur closes."""
    p0 = {r["ticker"]: r["close"] for r in prev if r["close"]}
    p1 = {r["ticker"]: r["close"] for r in cur if r["close"]}
    rets = {t: p1[t] / p0[t] - 1 for t in p0 if t in p1}
    if not rets:
        return None
    held = [t for t in picks if t in rets]
    ew = sum(rets.values()) / len(rets)
    if not held:
        return {"n_held": 0, "ew_universe": ew, "n_universe": len(rets)}
    book = sum(rets[t] for t in held) / len(held)
    rng = random.Random(SEED)
    names = sorted(rets)
    rand = [sum(rets[t] for t in rng.sample(names, len(held))) / len(held) for _ in range(N_RANDOM)]
    pctile = 100.0 * sum(1 for x in rand if x < book) / N_RANDOM
    return {"n_held": len(held), "book": book, "ew_universe": ew, "excess": book - ew,
            "random_pctile": pctile, "n_universe": len(rets), "missing": sorted(set(picks) - set(held))}


def run(dry=False):
    ensure_tables()
    done = {(r["month"], r["market"], r["kind"]) for r in rows(
        "SELECT month, market, kind FROM trend_shadow_monthly")}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    out = []
    for m in MARKETS:
        ends = month_ends(m)
        for i, (month, d) in enumerate(ends):
            snap = None
            if (month, m, "ma_compare") not in done:
                snap = snapshot(m, d)
                out.append((month, m, "ma_compare", d, ma_compare(snap)))
            if m == "TW" and (month, m, "common_picks") not in done:
                snap = snap or snapshot(m, d)
                out.append((month, m, "common_picks", d, {"picks": common_picks(snap), "top_pct": TOP_PCT}))
            if m == "TW" and i > 0 and (month, m, "common_result") not in done:
                pm, pd = ends[i - 1]
                pick_rows = rows("SELECT payload FROM trend_shadow_monthly WHERE month=? AND market='TW' "
                                 "AND kind='common_picks'", [pm])
                if pick_rows:
                    picks = json.loads(pick_rows[0]["payload"])["picks"]
                else:
                    picks = common_picks(snapshot(m, pd))
                res = book_result(picks, snapshot(m, pd), snap or snapshot(m, d))
                if res is not None:
                    res["from"] = pd
                    out.append((month, m, "common_result", d, res))
    for month, m, kind, d, payload in out:
        print(f"{m} {month} {kind} asof {d}: {json.dumps(payload, ensure_ascii=False)[:300]}")
        if not dry:
            execute("INSERT OR REPLACE INTO trend_shadow_monthly (month, market, kind, asof, payload, created_at) "
                    "VALUES (?,?,?,?,?,?)", [month, m, kind, d, json.dumps(payload, ensure_ascii=False), now])
    if not out:
        print("trend shadow: nothing new (a month counts once a later month has data)")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    run(a.dry_run)

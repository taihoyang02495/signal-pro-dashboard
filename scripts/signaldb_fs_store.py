"""
signaldb_fs_store.py — write side of the Signals DB fundamental/style rows (phase 2).

Live (called from scripts/signaldb_daily.py, i.e. every collect job):
  every stored CMP checklist of the market (cmp_checklist, one per decision date) ->
  fund_scores (source 'live'); consecutive checklists -> lib.signaldb_fs.diff ->
  fund_events (INSERT OR IGNORE: a row once written is never rewritten). Thresholds from
  research/results/signaldb_fs_thresholds.json (pre-registered research) -> signaldb_fs_meta.

Rebuilt history (run once on the Mac after research/harness/signaldb_fs_eval.py):
  python scripts/signaldb_fs_store.py --load OUTDIR [--markets US,KR,TW] [--dry-run]
  reads OUTDIR/fs_weekly_{M}.csv.gz (5 years of weekly scores, same scoring path) and
  writes fund_scores + fund_events with source 'rebuilt' for dates before the first live
  checklist. Rebuilt rows are recomputed from today's panel: not point-in-time.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from lib import signaldb_fs as F  # noqa: E402

THR_PATH = os.path.join(ROOT, "research", "results", "signaldb_fs_thresholds.json")
COLS = ["rank", "score", "score_raw", "F", "S"] + F.FACTORS

DDL = [
    f"""CREATE TABLE IF NOT EXISTS fund_scores (market TEXT NOT NULL, date TEXT NOT NULL, ticker TEXT NOT NULL,
        {", ".join(c + " REAL" for c in COLS)}, source TEXT NOT NULL, PRIMARY KEY (market, date, ticker))""",
    "CREATE INDEX IF NOT EXISTS idx_fund_scores_t ON fund_scores(ticker, date)",
    """CREATE TABLE IF NOT EXISTS fund_events (market TEXT NOT NULL, date TEXT NOT NULL, ticker TEXT NOT NULL,
        type TEXT NOT NULL, kind TEXT, label TEXT, from_val TEXT, to_val TEXT, delta REAL, direction TEXT,
        why TEXT, verdict TEXT, rank REAL, source TEXT NOT NULL, logged_at TEXT,
        PRIMARY KEY (market, date, ticker, type))""",
    "CREATE INDEX IF NOT EXISTS idx_fund_events_t ON fund_events(ticker, date)",
    """CREATE TABLE IF NOT EXISTS signaldb_fs_meta (market TEXT PRIMARY KEY, thresholds TEXT, regime TEXT,
        regime_date TEXT, updated_at TEXT)""",
]


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or math.isinf(v) else v


def thresholds(path: str = THR_PATH) -> dict:
    """{market: {type: spec}}; {} until the research has run (then only band/regime rows show)."""
    try:
        return json.load(open(path)).get("markets", {})
    except (OSError, ValueError):
        return {}


def score_stmts(m, date, rows, source):
    return [("INSERT OR IGNORE INTO fund_scores VALUES (" + ",".join("?" * (len(COLS) + 4)) + ")",
             [m, date, r["ticker"], *[_f(r.get(c)) for c in COLS], source]) for r in rows if r.get("ticker")]


def event_stmts(m, events, source):
    now = _now()
    return [("INSERT OR IGNORE INTO fund_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
             [m, e["date"], e["ticker"], e["type"], e["kind"], e["label"], e["from_val"], e["to_val"],
              e["delta"], e["direction"], e["why"], e["verdict"], e["rank"], source, now]) for e in events]


def live_checklists(m, rows_fn):
    """One checklist per decision date (latest decision id wins), oldest first."""
    rs = rows_fn("SELECT decision_id, kind, asof, payload FROM cmp_checklist WHERE market=? ORDER BY asof, decision_id",
                 [m])
    by = {}
    for r in rs:
        if not r.get("asof"):
            continue
        try:
            p = json.loads(r["payload"])
        except (TypeError, ValueError):
            continue
        by[r["asof"]] = {"asof": r["asof"], "kind": r.get("kind"), "checklist": p.get("checklist") or [],
                         "regime": p.get("regime"), "rule_version": p.get("rule_version")}
    return [by[k] for k in sorted(by)]


def weekly_baseline(m, before, rows_fn):
    """Latest rebuilt weekly score rows dated before `before` (same scoring path as the live
    weekly checklist), or None."""
    r = rows_fn("SELECT MAX(date) AS d FROM fund_scores WHERE market=? AND source='rebuilt' AND date<?",
                [m, before])
    d = r[0]["d"] if r else None
    if not d:
        return None
    rows = rows_fn("SELECT ticker, " + ", ".join(COLS) + " FROM fund_scores "
                   "WHERE market=? AND source='rebuilt' AND date=?", [m, d])
    return {"date": d, "rows": rows} if rows else None


def live_step(m, rows_fn, batch_fn, dry=False, thr=None):
    thr = thresholds() if thr is None else thr
    tm = thr.get(m) or {}
    cls = live_checklists(m, rows_fn)
    stmts, n_ev = [], 0
    for i, c in enumerate(cls):
        d = F.data_date(c["asof"])
        stmts += score_stmts(m, d, c["checklist"], "live")
        if i == 0:
            continue
        p = cls[i - 1]
        note, base = None, p["checklist"]
        if p.get("rule_version") != c.get("rule_version"):
            note = f"첫 비교: {p.get('rule_version')} → {c.get('rule_version')} (순위 평활 기간 다름)"
            wk = weekly_baseline(m, d, rows_fn)
            if wk:
                # TY 2026-12-09: compare like with like. The monthly cmp-v2 checklist scores
                # lowvol/momentum from Bloomberg monthly data, the weekly path from Yahoo daily
                # prices, so a monthly -> weekly diff would flag method changes as changes.
                base = wk["rows"]
                note = f"첫 비교: 주간 재계산 {wk['date']} 기준 (같은 계산 경로; 월간 {p.get('rule_version')} 대신)"
        ev = F.diff(base, c["checklist"], d, tm, note) + F.regime_diff(p.get("regime"), c.get("regime"), d)
        n_ev += len(ev)
        stmts += event_stmts(m, ev, "live")
    last = cls[-1] if cls else None
    stmts.append(("INSERT OR REPLACE INTO signaldb_fs_meta VALUES (?,?,?,?,?)",
                  [m, json.dumps(tm, ensure_ascii=False), json.dumps(last.get("regime") if last else None),
                   F.data_date(last["asof"]) if last else None, _now()]))
    batch_fn(stmts, dry)
    print(f"fund/style: {len(cls)} checklist(s), {n_ev} change rows considered (insert-or-ignore)")
    return len(cls), n_ev


def load_rebuilt(outdir, markets, rows_fn, batch_fn, dry=False):
    import pandas as pd
    thr = thresholds(os.path.join(outdir, "signaldb_fs_thresholds.json")) or thresholds()
    for m in markets:
        p = os.path.join(outdir, f"fs_weekly_{m}.csv.gz")
        if not os.path.exists(p):
            print(f"{m}: {p} missing, skipped")
            continue
        D = pd.read_csv(p)
        first_live = rows_fn("SELECT MIN(date) AS d FROM fund_scores WHERE market=? AND source='live'", [m]) if not dry else []
        cut = (first_live[0]["d"] if first_live and first_live[0]["d"] else "9999")
        D["ticker"] = D["yticker"]
        D["d"] = [F.data_date(str(x)[:10]) for x in D["date"]]
        D = D[D["d"] < cut]
        dates = sorted(D["d"].unique())
        g = {d: x.to_dict("records") for d, x in D.groupby("d")}
        stmts, n = [], 0
        for i, d in enumerate(dates):
            stmts += score_stmts(m, d, g[d], "rebuilt")
            if i:
                ev = F.diff(g[dates[i - 1]], g[d], d, thr.get(m) or {})
                n += len(ev)
                stmts += event_stmts(m, ev, "rebuilt")
        batch_fn(stmts, dry)
        print(f"{m}: {len(dates)} weeks {dates[0] if dates else '-'}..{dates[-1] if dates else '-'}, "
              f"{len(D)} score rows, {n} change rows (rebuilt)")


def _rows(sql, args=None):
    from lib.turso_db import execute
    r = execute(sql, args or [])
    return [dict(zip(r.columns, x)) for x in r.rows]


def _batch(stmts, dry):
    if dry:
        print(f"  [dry-run] {len(stmts)} statements")
        return
    from lib.turso_db import execute_batch
    for i in range(0, len(stmts), 200):
        execute_batch(stmts[i:i + 200])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--load", required=True, help="research output dir with fs_weekly_{M}.csv.gz")
    ap.add_argument("--markets", default="US,KR,TW")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if not a.dry_run:
        _batch([(s, None) for s in DDL], False)
    load_rebuilt(a.load, a.markets.split(","), _rows, _batch, a.dry_run)


if __name__ == "__main__":
    main()

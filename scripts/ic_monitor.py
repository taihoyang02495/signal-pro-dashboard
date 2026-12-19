"""
ic_monitor.py — weekly rank-IC scorecard of every measurable signal (phase 1, display only).

Rules: research/results/ic_monitor_prereg.md. Registry: lib/signal_registry.py.
Reads Turso (fund_scores, trend_states, daily_bars, bbg_values); writes signal_ic and
signal_overlap; prints a markdown scorecard (also to $GITHUB_STEP_SUMMARY), which the
weekly retro reads from the run log.

    python scripts/ic_monitor.py                 # compute + write
    python scripts/ic_monitor.py --dry-run       # compute + print only (PR check)
    python scripts/ic_monitor.py --markets US
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timezone

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lib import ic_monitor as IC            # noqa: E402
from lib import signal_registry as REG      # noqa: E402

TRI_FIELD = "TOT_RETURN_INDEX_GROSS_DVDS"
REF_STEP = {20: 1, 60: 3}                   # reference rows are monthly already

DDL = [
    """CREATE TABLE IF NOT EXISTS signal_ic (asof TEXT NOT NULL, market TEXT NOT NULL, signal TEXT NOT NULL,
       horizon INTEGER NOT NULL, period TEXT NOT NULL, n INTEGER, mean_ic REAL, sd REAL, t REAL, p REAL,
       ci_lo REAL, ci_hi REAL, bh_pass INTEGER, status TEXT, first_date TEXT, last_date TEXT, logged_at TEXT,
       PRIMARY KEY (asof, market, signal, horizon, period))""",
    """CREATE TABLE IF NOT EXISTS signal_overlap (asof TEXT NOT NULL, market TEXT NOT NULL, a TEXT NOT NULL,
       b TEXT NOT NULL, corr REAL, PRIMARY KEY (asof, market, a, b))""",
]


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def rows(sql, args=None):
    from lib.turso_db import execute
    for attempt in range(4):
        try:
            r = execute(sql, args or [])
            return [dict(zip(r.columns, x)) for x in r.rows]
        except (TimeoutError, OSError) as e:
            if attempt == 3:
                raise
            print(f"  read retry {attempt + 1}/3 ({type(e).__name__})")
            time.sleep(10 * (attempt + 1))


def by_year(sql, args, years):
    """Run a date-bounded query one calendar year at a time (keeps each response small)."""
    out = []
    for y in years:
        out += rows(sql, list(args) + [f"{y}-01-01", f"{y}-12-31"])
    return out


def wide(recs, col, index="date", columns="ticker"):
    if not recs:
        return pd.DataFrame()
    df = pd.DataFrame(recs)
    df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.pivot_table(index=index, columns=columns, values=col, aggfunc="last").sort_index()


# ── loaders ─────────────────────────────────────────────────────────────────

def load_fund(m, source_clause, years):
    cols = ", ".join(["score_raw"] + [s["column"] for s in REG.measurable("fund_scores") if s["column"] != "score_raw"])
    return by_year(f"SELECT date, ticker, {cols} FROM fund_scores WHERE market=? AND {source_clause} "
                   "AND date BETWEEN ? AND ?", [m], years)


def load_trend(m):
    cols = ", ".join(s["column"] for s in REG.measurable("trend_states"))
    return rows(f"SELECT date, ticker, {cols} FROM trend_states WHERE market=?", [m])


def load_closes(m, since):
    return rows("SELECT date, ticker, close FROM daily_bars WHERE market=? AND date>=?", [m, since])


def load_tri(m, years):
    return by_year("SELECT yahoo AS ticker, date, value FROM bbg_values WHERE market=? AND field=? AND freq='M' "
                   "AND yahoo IS NOT NULL AND date BETWEEN ? AND ?", [m, TRI_FIELD], years)


# ── building signal and forward-return frames ───────────────────────────────

def live_forward(sig: pd.DataFrame, closes: pd.DataFrame, h: int) -> pd.DataFrame:
    """Forward return per signal date: entry = close of the first session strictly after the date."""
    if sig.empty or closes.empty:
        return pd.DataFrame()
    sessions = list(closes.index)
    fr = IC.forward_returns(closes, h)
    out = {}
    for d in sig.index:
        e = IC.entry_session(d, sessions)
        if e is None or sessions.index(e) + h >= len(sessions):
            continue            # forward window not complete yet
        out[d] = fr.loc[e]
    return pd.DataFrame(out).T.reindex(columns=sig.columns) if out else pd.DataFrame()


def weekly_last(df: pd.DataFrame) -> pd.DataFrame:
    """Daily rows -> the last stored date of each ISO week."""
    if df.empty:
        return df
    idx = pd.to_datetime(df.index)
    wk = idx.isocalendar()
    keep = pd.Series(df.index, index=list(zip(wk.year, wk.week))).groupby(level=0).last().values
    return df.loc[sorted(keep)]


def reference_frames(fund_ref: list, tri: list, col: str):
    """Monthly: fund row on the last date of month M; returns month-end M -> M+1 (20) and M+3 (60)."""
    sig = wide(fund_ref, col)
    tw = wide(tri, "value")
    if sig.empty or tw.empty:
        return pd.DataFrame(), {}
    sig = sig.groupby(pd.Index([d[:7] for d in sig.index])).last()
    tw = tw.groupby(pd.Index([d[:7] for d in tw.index])).last().sort_index()
    fwd = {20: tw.shift(-1) / tw - 1, 60: tw.shift(-3) / tw - 1}
    return sig, fwd


# ── run ─────────────────────────────────────────────────────────────────────

def run_market(m, asof, live_since):
    yrs_ref = range(2021, int(asof[:4]) + 1)
    out, frames_live = [], {}
    # fund_scores
    fund_live = load_fund(m, "source='live'", range(int(live_since[:4]), int(asof[:4]) + 1))
    fund_ref = load_fund(m, "source='rebuilt'", yrs_ref)
    trend = load_trend(m)
    first_live = min([r["date"] for r in fund_live] + [r["date"] for r in trend] + [asof])
    closes = wide(load_closes(m, first_live), "close")
    tri = load_tri(m, yrs_ref)
    print(f"[{m}] fund live {len(fund_live)} rows, rebuilt {len(fund_ref)}, trend {len(trend)}, "
          f"closes {closes.shape}, TRI {len(tri)}")

    for s in REG.measurable():
        col = s["column"]
        if s["table"] == "fund_scores":
            sig_live = wide(fund_live, col)
            ref_sig, ref_fwd = reference_frames(fund_ref, tri, col)
        else:
            sig_live = weekly_last(wide(trend, col))
            ref_sig, ref_fwd = pd.DataFrame(), {}
        frames_live[s["id"]] = sig_live
        for h in REG.HORIZONS:
            fwd = live_forward(sig_live, closes, h)
            live_ic = IC.thin(IC.rank_ic(sig_live * s["sign"], fwd), IC.STEP[h]) if not fwd.empty else pd.Series(dtype=float)
            ref = None
            if not ref_sig.empty:
                f = ref_fwd[h].reindex(index=ref_sig.index, columns=ref_sig.columns)
                ref_ic = IC.thin(IC.rank_ic(ref_sig * s["sign"], f), REF_STEP[h])
                ref = IC.summarize(ref_ic) | {"first": ref_ic.index.min() if len(ref_ic) else None,
                                              "last": ref_ic.index.max() if len(ref_ic) else None}
            live = IC.summarize(live_ic) | {"first": live_ic.index.min() if len(live_ic) else None,
                                            "last": live_ic.index.max() if len(live_ic) else None}
            out.append({"market": m, "signal": s["id"], "horizon": h, "live": live, "ref": ref})
    ov = IC.overlap({k: v for k, v in frames_live.items() if not v.empty})
    return out, ov


def fmt(x, nd=3):
    return "-" if x is None else f"{x:+.{nd}f}"


def report(results, overlaps, asof):
    lines = [f"## IC monitor {asof} (rank IC, display only; rules: research/results/ic_monitor_prereg.md)", ""]
    for m in REG.MARKETS:
        rs = [r for r in results if r["market"] == m]
        if not rs:
            continue
        lines += [f"### {m}", "",
                  "| signal | h | status | live n | live IC | live 95% CI | ref n | ref IC | ref t |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for r in rs:
            lv, rf = r["live"], r["ref"] or {}
            lines.append(f"| {r['signal']} | {r['horizon']} | {IC.LABEL[r['status']]} | {lv['n']} | {fmt(lv['mean'])} | "
                         f"{fmt(lv['ci_lo'])}..{fmt(lv['ci_hi'])} | {rf.get('n', '-')} | {fmt(rf.get('mean'))} | "
                         f"{fmt(rf.get('t'), 2)} |")
        ov = overlaps.get(m) or {}
        if ov:
            top = sorted(ov.items(), key=lambda kv: -abs(kv[1]))[:5]
            lines += ["", "overlap (mean rank corr, live dates): " + ", ".join(f"{a}~{b} {c:+.2f}" for (a, b), c in top)]
        lines.append("")
    lines.append("ref = rebuilt 2021-11..2026-11, already seen by research (참고만). "
                 "live = point-in-time rows; 'alive' needs live n >= 12, CI low > 0 and BH q=10%.")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--markets", default=",".join(REG.MARKETS))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--live-since", default="2026-12-08")
    a = ap.parse_args()
    asof = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    results, overlaps, failed = [], {}, []
    for m in a.markets.split(","):
        try:
            r, ov = run_market(m, asof, a.live_since)
            results += r
            overlaps[m] = ov
        except Exception as e:                      # one market's failure must not hide the others
            failed.append(m)
            print(f"[{m}] FAILED: {type(e).__name__}: {e}")

    passes = IC.bh([r["live"]["p"] for r in results])
    for r, ok in zip(results, passes):
        r["bh_pass"] = ok
        r["status"] = IC.status(r["live"], r["ref"], ok)

    md = report(results, overlaps, asof)
    print(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(md + "\n")

    if not a.dry_run and results:
        from lib.turso_db import execute_batch
        stmts = [(d, None) for d in DDL]
        t = now()
        for r in results:
            for period, s in (("live", r["live"]), ("reference", r["ref"])):
                if s is None:
                    continue
                stmts.append(("INSERT OR REPLACE INTO signal_ic VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                              [asof, r["market"], r["signal"], r["horizon"], period, s["n"], s["mean"], s["sd"],
                               s["t"], s["p"], s["ci_lo"], s["ci_hi"],
                               int(r["bh_pass"]) if period == "live" else None,
                               r["status"] if period == "live" else None, s.get("first"), s.get("last"), t]))
        for m, ov in overlaps.items():
            for (x, y), c in ov.items():
                stmts.append(("INSERT OR REPLACE INTO signal_overlap VALUES (?,?,?,?,?)", [asof, m, x, y, c]))
        execute_batch(stmts)
        print(f"wrote {len(stmts) - len(DDL)} rows")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

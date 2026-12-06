#!/usr/bin/env python3
"""
cmp_book.py — replay the checklist model portfolio and publish it to Turso.

    python3 scripts/cmp_book.py                 # all markets
    python3 scripts/cmp_book.py --market KR --dry-run

Reads every decision under portfolio/decisions/ (the committed record), prices
the targets from Yahoo (total-return basis: auto_adjust), replays the book with
lib/cmp_book.run_book from the first effective session to the market's latest
closed session, and REPLACES the market's rows in the cmp_* tables. The whole
history is recomputed on every run, so a dividend adjustment or a late bar never
leaves the stored NAV on two price bases. Decisions are never edited here.

Tables (all cmp_*, separate from the Phase 1 flip book's mp_*):
  cmp_nav        market, date, nav, bench, cash, n, turnover, decision_id
  cmp_fills      market, decision_id, ticker, side, date, px_raw, px_adj, value_frac, cost_frac, reason
  cmp_positions  market, ticker, weight, units, entry_date, entry_px_raw, last_close_raw, ret_since_entry
  cmp_checklist  market, decision_id, kind, asof, tech_asof, effective_session, payload (JSON)
  cmp_meta       market, key, value (JSON): stats, exposures, sectors, notes, updated_at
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
from lib.collect_session import closed_session, sessions_between  # noqa: E402

DEC_DIR = os.path.join(REPO, "portfolio", "decisions")
FACTORS = ["growth", "quality", "revision", "value", "momentum", "lowvol"]          # cmp-v2
TRADING_KINDS = ("inception", "rebalance")


def load_decisions() -> list[dict]:
    return [json.load(open(f)) for f in sorted(glob.glob(os.path.join(DEC_DIR, "*.json")))]


def prices(tickers: list[str], start: str) -> tuple[dict, dict, dict, dict]:
    """(adj_open, adj_close, raw_open, raw_close) as {ticker: {date: px}}."""
    import yfinance as yf
    ao, ac, ro, rc = {}, {}, {}, {}
    df = yf.download(sorted(set(tickers)), start=start, auto_adjust=False, progress=False,
                     group_by="ticker", threads=True)
    for t in set(tickers):
        try:
            d = df[t] if isinstance(df.columns, pd.MultiIndex) else df
        except KeyError:
            continue
        d = d.dropna(subset=["Close"])
        if d.empty:
            continue
        d.index = pd.to_datetime(d.index).tz_localize(None).strftime("%Y-%m-%d")
        f = (d["Adj Close"] / d["Close"]).where(lambda x: x > 0)
        ao[t] = (d["Open"] * f).dropna().to_dict()
        ac[t] = d["Adj Close"].dropna().to_dict()
        ro[t] = d["Open"].dropna().to_dict()
        rc[t] = d["Close"].dropna().to_dict()
    return ao, ac, ro, rc


def ensure_tables(ex) -> None:
    ex("""CREATE TABLE IF NOT EXISTS cmp_nav (market TEXT NOT NULL, date TEXT NOT NULL, nav REAL, bench REAL,
          cash REAL, n INTEGER, turnover REAL, decision_id TEXT, UNIQUE(market, date))""")
    ex("""CREATE TABLE IF NOT EXISTS cmp_fills (market TEXT NOT NULL, decision_id TEXT, ticker TEXT, side TEXT,
          date TEXT, px_raw REAL, px_adj REAL, value_frac REAL, cost_frac REAL, reason TEXT)""")
    ex("""CREATE TABLE IF NOT EXISTS cmp_positions (market TEXT NOT NULL, ticker TEXT NOT NULL, weight REAL,
          units REAL, entry_date TEXT, entry_px_raw REAL, last_close_raw REAL, ret_since_entry REAL,
          UNIQUE(market, ticker))""")
    ex("""CREATE TABLE IF NOT EXISTS cmp_checklist (market TEXT NOT NULL, decision_id TEXT NOT NULL, kind TEXT,
          asof TEXT, tech_asof TEXT, effective_session TEXT, payload TEXT, UNIQUE(market, decision_id))""")
    ex("""CREATE TABLE IF NOT EXISTS cmp_meta (market TEXT NOT NULL, key TEXT NOT NULL, value TEXT,
          UNIQUE(market, key))""")


def _clean(x):
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def _deep(v):
    """JSON-safe copy: NaN/inf -> None (json.dumps would write NaN, which is not JSON)."""
    if isinstance(v, dict):
        return {k: _deep(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_deep(x) for x in v]
    return _clean(v)


def build_market(m: str, decs: list[dict], today: str | None = None) -> dict:
    trading = [d for d in decs if d.get("kind") in TRADING_KINDS]
    if not trading:
        return {}
    first = min(d["markets"][m]["effective_session"] for d in trading)
    last = today or closed_session(m)
    sess = sessions_between(m, first, last) if last >= first else []
    tick = sorted({t for d in trading for t in d["markets"][m]["targets"]} | {B.BENCHMARK[m]})
    start = (pd.Timestamp(first) - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
    ao, ac, ro, rc = prices(tick, start) if sess else ({}, {}, {}, {})
    bk = [{"id": d["id"], "effective_session": d["markets"][m]["effective_session"],
           "targets": d["markets"][m]["targets"], "cost_side": d["markets"][m].get("cost_side"),
           "carried": d["markets"][m].get("carried")} for d in trading]
    res = B.run_book(m, bk, sess, ao, ac)
    bt = B.BENCHMARK[m]
    b0 = ao.get(bt, {}).get(first) or ac.get(bt, {}).get(first)
    nav = [{"date": first + " open", "nav": 100.0, "bench": 100.0, "cash": 100.0, "n": 0, "turnover": 0.0,
            "decision_id": None}]
    lastb = 100.0
    for r in res.nav:
        bc = ac.get(bt, {}).get(r["date"])
        if bc and b0:
            lastb = 100.0 * bc / b0
        nav.append({**r, "bench": lastb})
    reasons = {(d["id"], t["ticker"]): t["reason"] for d in trading for t in d["markets"][m]["trades"]}
    fills = [{**f, "px_raw": ro.get(f["ticker"], {}).get(f["date"]), "px_adj": f["px"],
              "reason": reasons.get((f["decision_id"], f["ticker"]), "rebalance to equal weight")} for f in res.fills]
    navv = nav[-1]["nav"]
    pos = []
    for t, p in res.positions.items():
        lc = ac.get(t, {}).get(max(ac.get(t, {"": 0}))) if ac.get(t) else float("nan")
        lc_raw = rc.get(t, {}).get(max(rc.get(t, {"": 0}))) if rc.get(t) else float("nan")
        pos.append({"ticker": t, "units": p["units"], "weight": p["units"] * p["last_close"] / navv if navv else None,
                    "entry_date": p["entry_date"], "entry_px_raw": ro.get(t, {}).get(p["entry_date"]),
                    "last_close_raw": lc_raw, "ret_since_entry": (p["last_close"] / p["entry_px"] - 1)
                    if p["entry_px"] and math.isfinite(p["entry_px"]) else None})
    # checklist of the latest decision of any kind (weekly monitor files refresh the scores)
    latest = decs[-1]
    cl = latest["markets"][m]["checklist"]
    held = {p["ticker"] for p in pos} or set(trading[-1]["markets"][m]["targets"])
    hold_rows = [r for r in cl if r["ticker"] in held]
    expo = B.factor_exposure(hold_rows, FACTORS + ["F", "S"])
    sectors = {}
    for r in cl:
        if r.get("rank") is None:
            continue
        s = r.get("sector") or "NA"
        sectors.setdefault(s, [0, 0])
        sectors[s][1] += 1
        if r["ticker"] in held:
            sectors[s][0] += 1
    nh, nu = max(len(held), 1), sum(v[1] for v in sectors.values()) or 1
    sec = [{"sector": k, "port": v[0] / nh, "universe_ew": v[1] / nu} for k, v in sorted(sectors.items())]
    st = B.stats([r["nav"] for r in nav], [r["bench"] for r in nav]) if len(nav) > 2 else {}
    to = sum(r["turnover"] for r in nav[1:])
    alerts = []
    for r in hold_rows:
        if r.get("rank") is None or r["rank"] > 25:
            alerts.append({"ticker": r["ticker"], "kind": "exit-near", "detail": f"rank {r.get('rank')}"})
        if r.get("tech") and not B.is_buy(r["tech"]):
            alerts.append({"ticker": r["ticker"], "kind": "review", "detail": "technical SELL state"})
    return {"nav": nav, "fills": fills, "positions": pos, "checklists": decs, "stats": st, "turnover_total": to,
            "exposure": expo, "sectors": sec, "alerts": alerts, "notes": res.notes,
            "pending": res.pending, "last_session": last, "benchmark": B.BENCHMARK_NAME[m]}


def publish(m: str, out: dict, ex, batch) -> None:
    stmts = [("DELETE FROM cmp_nav WHERE market=?", [m]), ("DELETE FROM cmp_fills WHERE market=?", [m]),
             ("DELETE FROM cmp_positions WHERE market=?", [m])]
    for r in out["nav"]:
        stmts.append(("INSERT INTO cmp_nav VALUES (?,?,?,?,?,?,?,?)",
                      [m, r["date"], r["nav"], r["bench"], r["cash"], r["n"], r["turnover"], r["decision_id"]]))
    for f in out["fills"]:
        stmts.append(("INSERT INTO cmp_fills VALUES (?,?,?,?,?,?,?,?,?,?)",
                      [m, f["decision_id"], f["ticker"], f["side"], f["date"], _clean(f["px_raw"]), f["px_adj"],
                       f["value_frac"], f["cost_frac"], f["reason"]]))
    for p in out["positions"]:
        stmts.append(("INSERT INTO cmp_positions VALUES (?,?,?,?,?,?,?,?)",
                      [m, p["ticker"], _clean(p["weight"]), p["units"], p["entry_date"], _clean(p["entry_px_raw"]),
                       _clean(p["last_close_raw"]), _clean(p["ret_since_entry"])]))
    for d in out["checklists"]:
        mm = d["markets"][m]
        stmts.append(("INSERT INTO cmp_checklist VALUES (?,?,?,?,?,?,?) ON CONFLICT(market, decision_id) DO UPDATE "
                      "SET payload=excluded.payload, kind=excluded.kind",
                      [m, d["id"], d.get("kind"), d.get("scores_asof"), mm.get("tech_asof"), mm.get("effective_session"),
                       json.dumps({"targets": mm.get("target_detail", []), "trades": mm.get("trades", []),
                                   "checklist": mm["checklist"], "decided_at": d.get("decided_at"),
                                   "rule_version": d.get("rule_version")}, ensure_ascii=False)]))
    meta = {"stats": out["stats"], "turnover_total": out["turnover_total"], "exposure": out["exposure"],
            "sectors": out["sectors"], "alerts": out["alerts"], "notes": out["notes"][-50:],
            "pending": out["pending"], "last_session": out["last_session"], "benchmark": out["benchmark"],
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")}
    for k, v in meta.items():
        stmts.append(("INSERT INTO cmp_meta VALUES (?,?,?) ON CONFLICT(market, key) DO UPDATE SET value=excluded.value",
                      [m, k, json.dumps(_deep(v))]))
    batch(stmts)


def combined_usd(outs: dict) -> list[dict]:
    """USD view: USD 100mn per market at inception, each market's local NAV and
    benchmark converted at the daily FX close (Yahoo KRW=X, TWD=X; local per USD)."""
    if not all(m in outs and outs[m] for m in ("US", "KR", "TW")):
        return []
    first = min(r["date"][:10] for m in outs for r in outs[m]["nav"][1:2])
    _, fx, _, _ = prices(list(B.FX_TICKER.values()), (pd.Timestamp(first) - pd.Timedelta(days=10)).strftime("%Y-%m-%d"))
    frames = {}
    for m, o in outs.items():
        df = pd.DataFrame(o["nav"][1:]).set_index("date")[["nav", "bench"]]
        if m != "US":
            f = pd.Series(fx.get(B.FX_TICKER[m], {}), dtype=float)
            f.index = f.index.astype(str)
            f = f.reindex(sorted(set(f.index) | set(df.index))).ffill().reindex(df.index)
            f0 = pd.Series(fx.get(B.FX_TICKER[m], {}), dtype=float)
            f0 = f0[f0.index < first].iloc[-1] if (f0.index < first).any() else f.iloc[0]
            df = df.mul(f0 / f, axis=0)
        frames[m] = df
    idx = sorted(set().union(*[set(d.index) for d in frames.values()]))
    tot = sum(d.reindex(idx).ffill().fillna(100.0) for d in frames.values()) / len(frames) * 1.0
    rows = [{"date": first + " open", "nav": 100.0, "bench": 100.0, "cash": None, "n": None, "turnover": None,
             "decision_id": None}]
    rows += [{"date": d, "nav": float(tot.loc[d, "nav"]), "bench": float(tot.loc[d, "bench"]), "cash": None,
              "n": None, "turnover": None, "decision_id": None} for d in idx]
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", choices=["US", "KR", "TW"])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    decs = load_decisions()
    if not decs:
        print("no decisions")
        return
    if not a.dry_run:
        from lib.turso_db import execute, execute_batch
        ensure_tables(execute)
    outs = {}
    for m in ([a.market] if a.market else ["US", "KR", "TW"]):
        out = build_market(m, decs)
        if not out:
            continue
        outs[m] = out
        print(m, "sessions", len(out["nav"]) - 1, "nav", round(out["nav"][-1]["nav"], 3),
              "bench", round(out["nav"][-1]["bench"], 3), "positions", len(out["positions"]),
              "fills", len(out["fills"]), "notes", len(out["notes"]))
        if not a.dry_run:
            publish(m, out, execute, execute_batch)
    if not a.market:
        rows = combined_usd(outs)
        if rows:
            st = B.stats([r["nav"] for r in rows], [r["bench"] for r in rows]) if len(rows) > 2 else {}
            print("ALL(USD) nav", round(rows[-1]["nav"], 3), "bench", round(rows[-1]["bench"], 3))
            if not a.dry_run:
                stmts = [("DELETE FROM cmp_nav WHERE market='ALL'", None)]
                stmts += [("INSERT INTO cmp_nav VALUES ('ALL',?,?,?,?,?,?,?)",
                           [r["date"], r["nav"], r["bench"], None, None, None, None]) for r in rows]
                stmts.append(("INSERT INTO cmp_meta VALUES ('ALL','stats',?) ON CONFLICT(market, key) DO UPDATE "
                              "SET value=excluded.value", [json.dumps(_deep(st))]))
                execute_batch(stmts)


if __name__ == "__main__":
    main()

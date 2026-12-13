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
  cmp_warnings   market, ticker, onset_date, kind, ...: the '검토' (review) warning log for
                 held names (v3 trend display, lib/trend_state.py); never an order. The
                 63-session outcome is filled in once it exists; 'followed' is TY's memo.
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
# Review warning scope (TY 2026-12-08, card option B): a warning when EITHER the close falls
# below SMA120 or SMA20 falls below SMA120. Expect ~6 + 1.6 onsets per name-year (G1 TEST), most
# of them whipsaws; display and log only, never an order.
REVIEW_KINDS = ("align_down", "below120")
OUTCOME_SESSIONS = 63
REVIEW_TEXT = {"align_down": "추세 약화 검토: 20/120 역배열", "below120": "추세 약화 검토: 120일선 하회"}


SHADOW_DIR = os.path.join(REPO, "portfolio", "shadow_monthly")


def load_decisions(dec_dir: str = DEC_DIR) -> list[dict]:
    return [json.load(open(f)) for f in sorted(glob.glob(os.path.join(dec_dir, "*.json")))]


class MissingPrices(RuntimeError):
    """A book ticker has no prices after retries: publishing would show it unfilled (cash)."""


def prices(tickers: list[str], start: str, retries: int = 2) -> tuple[dict, dict, dict, dict]:
    """(adj_open, adj_close, raw_open, raw_close) as {ticker: {date: px}}.
    Tickers that come back empty (e.g. 2026-12-09 CNC: yfinance cache 'database is locked')
    are downloaded again one by one, without threads, up to `retries` times."""
    ao, ac, ro, rc = {}, {}, {}, {}
    _download(sorted(set(tickers)), start, True, ao, ac, ro, rc)
    for _ in range(retries):
        miss = sorted(set(tickers) - set(ac))
        if not miss:
            break
        print("price retry:", miss)
        for t in miss:
            _download([t], start, False, ao, ac, ro, rc)
    return ao, ac, ro, rc


def _download(tickers: list[str], start: str, threads: bool, ao, ac, ro, rc) -> None:
    import yfinance as yf
    try:
        df = yf.download(tickers, start=start, auto_adjust=False, progress=False,
                         group_by="ticker", threads=threads)
    except Exception as e:                      # a retry handles it
        print("download error:", tickers[:5], e)
        return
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
    ex("""CREATE TABLE IF NOT EXISTS cmp_warnings (market TEXT NOT NULL, ticker TEXT NOT NULL,
          onset_date TEXT NOT NULL, kind TEXT NOT NULL, state TEXT, close_adj REAL, logged_at TEXT,
          ret63 REAL, worst63 REAL, bench63 REAL, followed TEXT, note TEXT,
          UNIQUE(market, ticker, onset_date, kind))""")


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


def review_warnings(held: set, trend: dict) -> list[dict]:
    """Current review warnings for held names from trend_states rows ({ticker: row})."""
    out = []
    for t in sorted(held):
        r = trend.get(t)
        if not r:
            continue
        if "align_down" in REVIEW_KINDS and r.get("align") == "down":
            out.append({"ticker": t, "kind": "align_down", "onset_date": r.get("align_since"),
                        "state": r.get("state"), "detail": REVIEW_TEXT["align_down"]})
        if "below120" in REVIEW_KINDS and r.get("above120") == 0:
            out.append({"ticker": t, "kind": "below120", "onset_date": r.get("above120_since"),
                        "state": r.get("state"), "detail": REVIEW_TEXT["below120"]})
    return out


def warning_outcome(w: dict, ac: dict, bench: str, sessions: list[str]) -> dict | None:
    """63-session outcome of a warning from the onset close (adjusted): return, worst drop, benchmark return."""
    d0 = w["onset_date"]
    path = [d for d in sessions if d >= d0]
    if len(path) <= OUTCOME_SESSIONS:
        return None
    win = path[:OUTCOME_SESSIONS + 1]
    px = [ac.get(w["ticker"], {}).get(d) for d in win]
    bx = [ac.get(bench, {}).get(d) for d in win]
    if px[0] is None or px[-1] is None:
        return None
    lo = min(p for p in px if p is not None)
    return {"ret63": px[-1] / px[0] - 1, "worst63": lo / px[0] - 1,
            "bench63": (bx[-1] / bx[0] - 1) if bx[0] and bx[-1] else None}


def build_market(m: str, decs: list[dict], today: str | None = None, trend: dict | None = None) -> dict:
    trading = [d for d in decs if d.get("kind") in TRADING_KINDS]
    if not trading:
        return {}
    first = min(d["markets"][m]["effective_session"] for d in trading)
    last = today or closed_session(m)
    sess = sessions_between(m, first, last) if last >= first else []
    tick = sorted({t for d in trading for t in d["markets"][m]["targets"]} | {B.BENCHMARK[m]})
    start = (pd.Timestamp(first) - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
    ao, ac, ro, rc = prices(tick, start) if sess else ({}, {}, {}, {})
    lost = sorted(t for t in tick if sess and t not in ac)
    if lost:
        raise MissingPrices(f"{m}: no prices for {lost} after retries; not publishing")
    bk = [{"id": d["id"], "effective_session": d["markets"][m]["effective_session"],
           "targets": d["markets"][m]["targets"], "cost_side": d["markets"][m].get("cost_side"),
           "carried": d["markets"][m].get("carried"), "fill_at": d["markets"][m].get("fill_at")}
          for d in trading]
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
    at_close = {(d["id"], d["markets"][m]["effective_session"]) for d in trading
                if d["markets"][m].get("fill_at") == "close"}
    fills = [{**f, "px_raw": (rc if (f["decision_id"], f["date"]) in at_close else ro).get(f["ticker"], {}).get(f["date"]),
              "px_adj": f["px"],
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

    # v3: review warnings come from the trend display (SMA20/120), not the old engine's SELL state
    warns = review_warnings(held, trend or {})
    for w in warns:
        alerts.append({"ticker": w["ticker"], "kind": "review", "detail": w["detail"],
                       "since": w["onset_date"], "state": w["state"]})
    for w in warns:
        w["close_adj"] = ac.get(w["ticker"], {}).get(w["onset_date"])
        w["outcome"] = warning_outcome(w, ac, bt, sess)
    return {"nav": nav, "fills": fills, "positions": pos, "checklists": decs, "stats": st, "turnover_total": to,
            "warnings": warns, "trend": {t: (trend or {}).get(t) for t in held},
            "exposure": expo, "sectors": sec, "alerts": alerts, "notes": res.notes,
            "pending": res.pending, "last_session": last, "benchmark": B.BENCHMARK_NAME[m]}


def publish(m: str, out: dict, ex, batch, src: str | None = None) -> None:
    """m = key the rows are published under (US or, for the monthly shadow, US_M);
    src = the market inside the decision files (defaults to m)."""
    src = src or m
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
        mm = d["markets"][src]
        stmts.append(("INSERT INTO cmp_checklist VALUES (?,?,?,?,?,?,?) ON CONFLICT(market, decision_id) DO UPDATE "
                      "SET payload=excluded.payload, kind=excluded.kind",
                      [m, d["id"], d.get("kind"), d.get("scores_asof"), mm.get("tech_asof"), mm.get("effective_session"),
                       json.dumps({"targets": mm.get("target_detail", []), "trades": mm.get("trades", []),
                                   "checklist": mm["checklist"], "decided_at": d.get("decided_at"),
                                   "regime": mm.get("regime"),
                                   "rule_version": d.get("rule_version")}, ensure_ascii=False)]))
    meta = {"stats": out["stats"], "turnover_total": out["turnover_total"], "exposure": out["exposure"],
            "sectors": out["sectors"], "alerts": out["alerts"], "notes": out["notes"][-50:],
            "pending": out["pending"], "last_session": out["last_session"], "benchmark": out["benchmark"],
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")}
    meta["trend"] = {t: ({k: r.get(k) for k in ("state", "state_sessions", "align", "align_since", "above120",
                                                  "dist120", "gap20_120", "mom12_1", "date")} if r else None)
                     for t, r in (out.get("trend") or {}).items()}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    for w in out.get("warnings") or []:
        if not w.get("onset_date"):
            continue
        stmts.append(("INSERT OR IGNORE INTO cmp_warnings (market, ticker, onset_date, kind, state, close_adj, logged_at) "
                      "VALUES (?,?,?,?,?,?,?)", [m, w["ticker"], w["onset_date"], w["kind"], w["state"],
                                                 _clean(w.get("close_adj")), now]))
        o = w.get("outcome")
        if o:
            stmts.append(("UPDATE cmp_warnings SET ret63=?, worst63=?, bench63=? WHERE market=? AND ticker=? "
                          "AND onset_date=? AND kind=? AND ret63 IS NULL",
                          [_clean(o["ret63"]), _clean(o["worst63"]), _clean(o["bench63"]), m, w["ticker"],
                           w["onset_date"], w["kind"]]))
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
    ap.add_argument("--book", default="live", choices=["live", "shadow"],
                    help="shadow = the monthly book (portfolio/shadow_monthly), published as market 'US_M' etc.")
    a = ap.parse_args()
    shadow = a.book == "shadow"
    decs = load_decisions(SHADOW_DIR if shadow else DEC_DIR)
    if not decs:
        print("no decisions")
        return
    if not a.dry_run:
        from lib.turso_db import execute, execute_batch
        ensure_tables(execute)
    outs, failed = {}, []
    for m in ([a.market] if a.market else ["US", "KR", "TW"]):
        trend = {}
        if not a.dry_run:
            try:
                from lib.turso_db import query_trend_states
                trend = query_trend_states(None, m)
            except Exception as e:                   # the book must not fail on the display table
                print(m, "trend_states unavailable:", e)
        try:
            out = build_market(m, decs, trend=trend)
        except MissingPrices as e:              # keep the last good publish; fail the run loudly
            print("ERROR", e)
            failed.append(m)
            continue
        if not out:
            continue
        outs[m] = out
        print(m, "sessions", len(out["nav"]) - 1, "nav", round(out["nav"][-1]["nav"], 3),
              "bench", round(out["nav"][-1]["bench"], 3), "positions", len(out["positions"]),
              "fills", len(out["fills"]), "notes", len(out["notes"]))
        if not a.dry_run:
            publish(m + "_M" if shadow else m, out, execute, execute_batch, src=m)
    if not a.market and not shadow:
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
    if failed:
        raise SystemExit(f"not published (missing prices): {failed}")


if __name__ == "__main__":
    main()

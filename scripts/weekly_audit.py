"""
weekly_audit.py — Phase 5 continuous monitor (signal-pro-program, 2026-06-12).

The program's lasting deliverable: the system ran 5 months without knowing
its own hit rate; this makes that impossible going forward. Every weekend it
measures the trailing window of LIVE flips per market and:

  1. writes one `signal_audit` row per market (trailing BUY hit rates
     gross/index-relative, SELL saved-loss, whipsaw, regime) — read by the
     digest renderer for the B5 confidence line and the B12 bearish
     exception;
  2. renders a scorecard markdown (stdout / --out) that the workflow commits
     to the bridge repo under audit/.

Method mirrors research/audit/forward_returns_audit.py (Study A1) — same
definitions, so weekly numbers are comparable to the frozen Phase-1 baseline
(US 59.1% / KR 40.1% / TW 59.6% BUY rel-hit @10d).

Usage:
  python scripts/weekly_audit.py [--window-days 90] [--out /tmp/scorecard.md]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib.selection import INDEX_PROXY, family_of, regime  # noqa: E402
from lib.turso_db import (execute, init_db, insert_signal_audit,  # noqa: E402
                          insert_signal_confidence)

log = logging.getLogger("weekly_audit")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

BASELINE = {  # frozen Phase-1 table of record (decision doc §1)
    "US": 0.591, "KR": 0.401, "TW": 0.596,
}


def fetch_flips(market: str, since: str):
    r = execute(
        "SELECT date, ticker, from_signal, to_signal, best_strategy "
        "FROM inflection_events WHERE market = ? AND date >= ? "
        "ORDER BY ticker, date",
        [market, since])
    return [dict(zip(["date", "ticker", "from_signal", "to_signal",
                      "best_strategy"], row)) for row in r.rows]


def bulk_closes(symbols: list, start: str):
    import pandas as pd
    import yfinance as yf

    out = {}
    for i in range(0, len(symbols), 60):
        chunk = symbols[i:i + 60]
        data = yf.download(chunk, start=start, auto_adjust=True,
                           progress=False, group_by="ticker")
        for s in chunk:
            try:
                # yfinance column shape varies with chunk size AND version:
                # try the per-ticker MultiIndex first, then flat columns.
                try:
                    series = data[s]["Close"]
                except Exception:
                    series = data["Close"]
                out[s] = series.dropna()
            except Exception:
                pass
    return out


RET_HORIZONS = [5, 10, 20]   # forward horizons for the return matrix (specs 11)


def fwd_n(closes, d: str, n: int):
    """n-trading-day forward return from date d (None if not matured)."""
    import pandas as pd

    if closes is None or not len(closes):
        return None
    idx = closes.index.normalize()
    ts = pd.Timestamp(d)
    pos = idx.searchsorted(ts)
    if pos >= len(idx) or (idx[pos] - ts).days > 7 or pos + n >= len(closes):
        return None
    return float(closes.iloc[pos + n] / closes.iloc[pos] - 1.0)


def fwd10(closes, d: str):
    """10-trading-day forward return (None if not matured)."""
    return fwd_n(closes, d, 10)


def audit_market(market: str, window_days: int, audit_date: str) -> "dict | None":
    since = (date.today() - timedelta(days=window_days + 20)).isoformat()
    flips = fetch_flips(market, since)
    if not flips:
        return None
    tickers = sorted({f["ticker"] for f in flips})
    start = (date.today() - timedelta(days=window_days + 60)).isoformat()
    closes = bulk_closes(tickers, start)
    # index fetched separately with ≥200 trading days so regime() (200-bar
    # SMA) has enough history; forward returns only need the recent part
    idx_start = (date.today() - timedelta(days=420)).isoformat()
    idx = bulk_closes([INDEX_PROXY[market]], idx_start).get(INDEX_PROXY[market])

    def rs_sign(cl, d):
        # 20-bar relative strength (stock − index) ending at d; sign only.
        if cl is None or idx is None:
            return 0
        ip, qp = cl.index.normalize(), idx.index.normalize()
        p = ip.searchsorted(__import__("pandas").Timestamp(d))
        q = qp.searchsorted(__import__("pandas").Timestamp(d))
        if p < 20 or q < 20 or p >= len(cl) or q >= len(idx):
            return 0
        rs = cl.iloc[p] / cl.iloc[p - 20] - 1 - (idx.iloc[q] / idx.iloc[q - 20] - 1)
        return 1 if rs > 0 else -1

    buy_rel, buy_abs, sell_abs = [], [], []
    sup_buy_rel, kept_buy_rel = [], []          # persistence-learning buckets
    fam_rel: dict = {}                          # composite-confidence: family → [rel]
    strat_rel: dict = {}                         # composite-confidence: strategy → [rel]
    rs_hi_rel, rs_lo_rel = [], []               # composite-confidence: RS sign
    # return matrix (specs 11): per (family|strategy|market) → horizon → [rel α]
    ret_mkt: dict = {h: [] for h in RET_HORIZONS}
    ret_fam: dict = {}
    ret_strat: dict = {}
    rev3 = 0
    by_ticker: dict = {}
    for f in flips:
        by_ticker.setdefault(f["ticker"], []).append(f)
    for t, fl in by_ticker.items():
        for i, f in enumerate(fl):
            fr_h = {h: fwd_n(closes.get(t), f["date"], h) for h in RET_HORIZONS}
            ir_h = {h: fwd_n(idx, f["date"], h) for h in RET_HORIZONS}
            fr, ir = fr_h[10], ir_h[10]
            suppressible = (i + 1 < len(fl)
                            and fl[i + 1]["to_signal"] == f["from_signal"]
                            and (date.fromisoformat(fl[i + 1]["date"])
                                 - date.fromisoformat(f["date"])).days <= 5)
            if f["to_signal"] == "BUY":
                fam = family_of(f.get("best_strategy"))
                strat = str(f.get("best_strategy") or "").split(" ")[0]
                if fr is not None:
                    buy_abs.append(fr)
                    if ir is not None:
                        rel = fr - ir
                        buy_rel.append(rel)
                        (sup_buy_rel if suppressible else kept_buy_rel).append(rel)
                        fam_rel.setdefault(fam, []).append(rel)
                        if strat:
                            strat_rel.setdefault(strat, []).append(rel)
                        sgn = rs_sign(closes.get(t), f["date"])
                        if sgn == 1:
                            rs_hi_rel.append(rel)
                        elif sgn == -1:
                            rs_lo_rel.append(rel)
                # return matrix: collect rel α at every matured horizon
                for h in RET_HORIZONS:
                    a, b = fr_h[h], ir_h[h]
                    if a is not None and b is not None:
                        rh = a - b
                        ret_mkt[h].append(rh)
                        ret_fam.setdefault(fam, {}).setdefault(h, []).append(rh)
                        if strat:
                            ret_strat.setdefault(strat, {}).setdefault(h, []).append(rh)
            elif f["to_signal"] == "SELL" and fr is not None:
                sell_abs.append(fr)
            if suppressible:
                rev3 += 1

    if not buy_abs and not sell_abs:
        return None
    rg = regime([float(v) for v in idx.values]) if idx is not None else None

    def hitrate(xs):
        return (sum(1 for x in xs if x > 0) / len(xs)) if xs else None

    family_json = json.dumps({fam: [hitrate(v), len(v)] for fam, v in fam_rel.items()})
    strategy_json = json.dumps({s: [hitrate(v), len(v)] for s, v in strat_rel.items()})

    # ── return matrix (specs 11): median + mean rel-α per horizon ──
    import statistics

    def _r(x):
        return round(float(x), 4) if x is not None else None

    def _med(xs):
        return _r(statistics.median(xs)) if xs else None

    def _avg(xs):
        return _r(sum(xs) / len(xs)) if xs else None

    def _hit(xs):
        # hit-rate = fraction beating the index at that horizon (specs 12)
        return _r(sum(1 for x in xs if x > 0) / len(xs)) if xs else None

    def _ret_cell(byh: dict) -> dict:
        # n = 10d (headline) sample; per-horizon hit/n + median/mean (n shrinks
        # with horizon as recent flips aren't matured at 20d — kept honest).
        return {"n": len(byh.get(10, [])),
                "nh": {f"{h}d": len(byh.get(h, [])) for h in RET_HORIZONS},
                "hit": {f"{h}d": _hit(byh.get(h, [])) for h in RET_HORIZONS},
                "median": {f"{h}d": _med(byh.get(h, [])) for h in RET_HORIZONS},
                "mean": {f"{h}d": _avg(byh.get(h, [])) for h in RET_HORIZONS}}

    return_json = json.dumps({
        "horizons": [f"{h}d" for h in RET_HORIZONS],
        "market_avg": {"n": len(ret_mkt[10]),
                       "nh": {f"{h}d": len(ret_mkt[h]) for h in RET_HORIZONS},
                       "hit": {f"{h}d": _hit(ret_mkt[h]) for h in RET_HORIZONS},
                       "median": {f"{h}d": _med(ret_mkt[h]) for h in RET_HORIZONS},
                       "mean": {f"{h}d": _avg(ret_mkt[h]) for h in RET_HORIZONS}},
        "family": {fam: _ret_cell(byh) for fam, byh in ret_fam.items()},
        "strategy": {s: _ret_cell(byh) for s, byh in ret_strat.items()},
    })
    return dict(
        audit_date=audit_date, market=market, window_days=window_days,
        n_buy=len(buy_abs),
        buy_hit_10d=hitrate(buy_abs),
        buy_rel_hit_10d=hitrate(buy_rel),
        buy_rel_mean_10d=(sum(buy_rel) / len(buy_rel)) if buy_rel else None,
        n_sell=len(sell_abs),
        sell_saved_10d=(sum(1 for x in sell_abs if x < 0) / len(sell_abs)) if sell_abs else None,
        whipsaw_3d=rev3 / len(flips) if flips else None,
        regime=rg,
        # persistence-learning fields
        pl_suppress_pct=(rev3 / len(flips)) if flips else None,
        pl_sup_buy_hit=hitrate(sup_buy_rel), pl_sup_n=len(sup_buy_rel),
        pl_kept_buy_hit=hitrate(kept_buy_rel), pl_kept_n=len(kept_buy_rel),
        # composite-confidence model (specs 10)
        market_base=hitrate(buy_rel), family_json=family_json,
        strategy_json=strategy_json,
        rs_hi_hit=hitrate(rs_hi_rel), rs_lo_hit=hitrate(rs_lo_rel),
        # return matrix (specs 11)
        return_json=return_json,
    )


def render_scorecard(rows: list, audit_date: str, window_days: int) -> str:
    L = [f"# Signal performance scorecard — {audit_date}", "",
         f"_Trailing {window_days} days of live flips, 10-trading-day forward "
         "returns, index-relative where marked. Baseline = Phase-1 program "
         "audit (2026-06-12). Generated by scripts/weekly_audit.py._", "",
         "| Market | BUY rel-hit @10d | vs baseline | mean rel | n BUY | "
         "SELL saved | whipsaw ≤3d | regime |",
         "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r is None:
            continue
        bl = BASELINE.get(r["market"])
        rel = r.get("buy_rel_hit_10d")
        delta = f"{(rel - bl):+.1%}" if (rel is not None and bl) else "—"
        cells = [
            r["market"],
            f"{rel:.1%}" if rel is not None else "—",
            delta,
            f"{r['buy_rel_mean_10d']:+.2%}" if r.get("buy_rel_mean_10d") is not None else "—",
            str(r.get("n_buy", 0)),
            f"{r['sell_saved_10d']:.1%}" if r.get("sell_saved_10d") is not None else "—",
            f"{r['whipsaw_3d']:.1%}" if r.get("whipsaw_3d") is not None else "—",
            r.get("regime") or "—",
        ]
        L.append("| " + " | ".join(cells) + " |")
    L += ["",
          "Reading guide: BUY rel-hit ≥ baseline = screening still adding "
          "value vs its measured past; whipsaw spike = noise regime; "
          "regime=bear flips the B12 SELL exception in the digest."]

    # ── Persistence-learning tracker (signal-pro-program, 2026-06-13) ──
    # Each week, would-be-suppressed (fast-reversal) BUYs vs kept BUYs. This
    # is the LIVE resolution of the retrospective's open question: does B3-KR
    # persistence cost precision? In a bull regime suppressed flips tend to
    # WIN (filter would cost precision); when that flips (kept > suppressed),
    # the hard-drop cutover becomes net-positive and is INDICATED.
    L += ["", "## Persistence-learning tracker (B3 cutover readiness)", "",
          "| Market | would-suppress % | suppressed BUY hit | kept BUY hit | "
          "persistence verdict |", "|---|---|---|---|---|"]
    for r in rows:
        if r is None or r.get("pl_sup_n", 0) + r.get("pl_kept_n", 0) == 0:
            continue
        sup, kept = r.get("pl_sup_buy_hit"), r.get("pl_kept_buy_hit")
        if sup is not None and kept is not None:
            verdict = ("persistence HELPS precision (cutover indicated)"
                       if kept > sup + 0.02 else
                       "persistence COSTS precision (hold — bull signature)"
                       if sup > kept + 0.02 else "neutral")
        else:
            verdict = "insufficient data"
        L.append(
            f"| {r['market']} | "
            f"{r['pl_suppress_pct']:.0%} | "
            f"{sup:.0%} (n={r.get('pl_sup_n',0)})" if sup is not None else
            f"| {r['market']} | {r.get('pl_suppress_pct') or 0:.0%} | —")
        # rebuild as single clean row
        L.pop()
        L.append("| " + " | ".join([
            r["market"],
            f"{r['pl_suppress_pct']:.0%}" if r.get("pl_suppress_pct") is not None else "—",
            f"{sup:.0%} (n={r.get('pl_sup_n',0)})" if sup is not None else "—",
            f"{kept:.0%} (n={r.get('pl_kept_n',0)})" if kept is not None else "—",
            verdict,
        ]) + " |")

    # B3-KR persistence: RESOLVED by the 2026-06-13 regime simulation (specs
    # 09). The hard-drop cutover is RETIRED — it costs precision in bull and
    # is NEUTRAL in bear (powered KR-bear test: suppressed 45% vs kept 46%,
    # n=89). No regime makes dropping KR flips a precision win; the noise
    # value is already delivered by the digest reversal callout. This tracker
    # stays as a live backstop only — it would flag a cutover ONLY if live KR
    # data ever strongly CONTRADICTS the sim (kept hugely > suppressed).
    kr = next((r for r in rows if r and r["market"] == "KR"), None)
    if kr:
        sup, kept = kr.get("pl_sup_buy_hit"), kr.get("pl_kept_buy_hit")
        contradicts = (sup is not None and kept is not None and kept - sup > 0.15)
        if contradicts and kr.get("regime") == "bear":
            L += ["", "🔔 **KR live data strongly contradicts the sim "
                  "(kept ≫ suppressed in bear).** Re-examine B3-KR persistence "
                  "vs specs 09 before any action."]
        else:
            L += ["", "_B3-KR persistence cutover retired (specs 09: neutral in "
                  "bear, costs in bull). Noise surfaced via the digest callout, "
                  "not by dropping. Tracker monitors as a backstop only._"]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window-days", type=int, default=90)
    ap.add_argument("--out", default=None, help="write scorecard md here")
    ap.add_argument("--dry-run", action="store_true",
                    help="compute + print, write nothing to Turso")
    args = ap.parse_args()

    audit_date = date.today().isoformat()
    if not args.dry_run:
        init_db()  # idempotent — ensures signal_audit exists
    rows = []
    for m in ("US", "KR", "TW"):
        try:
            r = audit_market(m, args.window_days, audit_date)
            rows.append(r)
            if r and not args.dry_run:
                insert_signal_audit(r)
                insert_signal_confidence(r)  # composite-confidence model
            log.info(f"[{m}] {r}")
        except Exception as e:  # one market failing must not kill the others
            log.warning(f"[{m}] audit failed: {e}")
            rows.append(None)

    card = render_scorecard(rows, audit_date, args.window_days)
    if args.out:
        with open(args.out, "w") as fh:
            fh.write(card + "\n")
    print(card)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""
restrike_baseline.py — the "clock tax": what the existing champion signal
earns on the clock the user actually trades.

Every published baseline (US BUY 59.1% index-relative @10d, KR 40.1%,
TW 59.6%) was struck at entry_lag=0, close-to-close, on a window Turso has
since purged. Those exact numbers cannot be reproduced. What CAN be done, and
is the first published number of the weekly-screen program, is to take the
champion BUY flips that still exist — live inflection_events (trailing 180
days) and the replay grid's state transitions — and strike them on the SAME
code path under three clocks:

    c2c_lag0   the repo's convention (optimistic: fills at the signal's close)
    c2c_lag1   Stage 0's convention (next close)
    o2o        the user's execution (next open -> open k bars later)

per market, gross / net of commission+tax / index-relative, with cluster
bootstrap CIs by entry week. Then the flip stream is run as a book through
portfolio_sim (BUY flip -> candidate, engine SELL flip -> exit, max hold 10)
to report the champion's 10-slot open-executed win rate, Sharpe and drawdown
— the row the weekly screen is compared against.

Usage:
    python3 research/harness/restrike_baseline.py [--grid extend_all.csv] [--since 2024-06-14]
"""

from __future__ import annotations

import argparse
import os
import sys

import numpy as np
import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HARNESS)

import openclock as OC  # noqa: E402
import paths as P  # noqa: E402
import portfolio_sim as PS  # noqa: E402
import short_panel as SP  # noqa: E402
import stats as ST  # noqa: E402
from costs import INDEX_PROXY, ROUND_TRIP_COST  # noqa: E402

HORIZONS = (5, 10)
MARKETS = ("US", "KR", "TW")


def replay_flips(grid_path: str) -> pd.DataFrame:
    df = pd.read_csv(grid_path, usecols=["ticker", "market", "date", "state"], dtype={"ticker": str})
    df = df.sort_values(["ticker", "date"])
    df["prev"] = df.groupby("ticker")["state"].shift(1)
    fl = df[df["prev"].notna() & (df["state"] != df["prev"])].copy()
    fl["to_signal"] = fl["state"]
    return fl[["date", "ticker", "market", "to_signal"]].reset_index(drop=True)


def live_flips(since: str | None = None) -> pd.DataFrame:
    try:
        f = P.inflections(since=since)
    except Exception as e:
        print(f"[restrike] live flips unavailable: {type(e).__name__}: {e}")
        return pd.DataFrame(columns=["date", "ticker", "market", "to_signal"])
    if not len(f):
        return pd.DataFrame(columns=["date", "ticker", "market", "to_signal"])
    return f[["date", "ticker", "market", "to_signal"]].reset_index(drop=True)


def hit_table(flips: pd.DataFrame, label: str) -> pd.DataFrame:
    """Per (market, clock, horizon): n, gross hit, net hit, index-relative hit, CIs."""
    buys = flips[flips["to_signal"] == "BUY"].copy()
    rows = []
    for clock in OC.CLOCKS:
        e = OC.enrich_clock(buys, horizons=HORIZONS, clock=clock)
        e["week"] = pd.to_datetime(e["date"]).dt.to_period("W").astype(str)
        for m in MARKETS:
            sub = e[e["market"] == m]
            for h in HORIZONS:
                x = sub[f"fwd_{h}d"].to_numpy(float)
                rel = sub[f"rel_{h}d"].to_numpy(float)
                ok = np.isfinite(x)
                n = int(ok.sum())
                if n == 0:
                    continue
                net = x - ROUND_TRIP_COST[m]
                g_hit = float((x[ok] > 0).mean())
                n_hit = float((net[ok] > 0).mean())
                okr = np.isfinite(rel)
                r_hit = float((rel[okr] > 0).mean()) if okr.any() else np.nan
                # cluster bootstrap by entry week on the net hit
                wk = sub["week"].to_numpy()[ok]
                lo, hi = _cluster_ci((net[ok] > 0).astype(float), wk)
                rows.append(dict(stream=label, market=m, clock=clock, h=h, n=n,
                                 gross_hit=g_hit, net_hit=n_hit, net_lo=lo, net_hi=hi,
                                 rel_hit=r_hit, mean_net=float(np.nanmean(net[ok])),
                                 gap0=float(np.nanmean(sub["gap0"])) if "gap0" in sub else np.nan))
    return pd.DataFrame(rows)


def _cluster_ci(x: np.ndarray, cluster: np.ndarray, n_boot: int = 1000, seed: int = 7):
    keys, inv = np.unique(cluster, return_inverse=True)
    if len(keys) < 5:
        return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    sums = np.bincount(inv, weights=x); cnts = np.bincount(inv)
    stats = []
    for _ in range(n_boot):
        pick = rng.integers(0, len(keys), len(keys))
        stats.append(sums[pick].sum() / max(cnts[pick].sum(), 1))
    return (float(np.percentile(stats, 2.5)), float(np.percentile(stats, 97.5)))


def champion_book(flips: pd.DataFrame, bars_by_market: dict) -> PS.SimResult | None:
    """BUY flips as candidates (score_pct=1), engine SELL flips as exits."""
    frames = []
    for m in MARKETS:
        bars = bars_by_market.get(m)
        if not bars:
            continue
        f = flips[flips["market"] == m]
        if not len(f):
            continue
        panel = SP.build_short_panel(m, bars=bars)
        if not len(panel):
            continue
        panel = SP.apply_exclusions(panel, lottery=False, liquidity=True)
        panel["date"] = pd.to_datetime(panel["date"]).dt.normalize()
        key = set(zip(pd.to_datetime(f[f["to_signal"] == "BUY"]["date"]).dt.normalize(), f[f["to_signal"] == "BUY"]["ticker"]))
        sell = set(zip(pd.to_datetime(f[f["to_signal"] == "SELL"]["date"]).dt.normalize(), f[f["to_signal"] == "SELL"]["ticker"]))
        pairs = list(zip(panel["date"], panel["ticker"]))
        panel["score_pct"] = [1.0 if k in key else (0.0 if k in sell else np.nan) for k in pairs]
        panel["score_z"] = 0.0
        frames.append(panel)
    if not frames:
        return None
    panel = pd.concat(frames, ignore_index=True)
    bars = {}
    for m in MARKETS:
        bars.update(bars_by_market.get(m, {}))
    cfg = PS.SimConfig(min_hold=0, max_hold=10, exit_pct=0.5, hedge=False)
    return PS.simulate(panel, bars, cfg)


def render(tables: list[pd.DataFrame], book: PS.SimResult | None, quality: dict, meta: dict) -> str:
    L = ["# Clock tax — the champion signal on three clocks", "",
         f"streams: {meta.get('streams')} · horizons {HORIZONS} · costs {ROUND_TRIP_COST}", "",
         "Every published baseline was struck at `c2c_lag0` (fill at the signal's own close, "
         "a one-bar look-ahead). `o2o` is the user's execution. The difference is the tax "
         "the old ruler never charged. `gap0` is the mean first overnight (close t -> open t+1) "
         "that a close-signal / open-fill trader forfeits.", ""]
    L += ["## Open quality (share of unusable opens; >= 5% = unmeasurable market)", "",
          "| series | n | open==close | open<=0 | outside [L,H] | locked | bad |", "|---|---:|---:|---:|---:|---:|---:|"]
    for k, q in quality.items():
        L.append(f"| {k} | {q['n']} | {q['open_eq_close']:.3f} | {q['open_le0']:.3f} | {q['open_outside_hl']:.3f} | {q['high_eq_low']:.3f} | **{q['bad']:.3f}** |")
    for tab in tables:
        if not len(tab):
            continue
        L += ["", f"## {tab['stream'].iloc[0]} flips — BUY hit by clock", "",
              "| market | h | clock | n | gross hit | net hit [CI] | index-rel hit | mean net | gap0 |",
              "|---|---:|---|---:|---:|---|---:|---:|---:|"]
        for _, r in tab.sort_values(["market", "h", "clock"]).iterrows():
            ci = f"[{r['net_lo']:.3f},{r['net_hi']:.3f}]" if np.isfinite(r["net_lo"]) else "n/a"
            g = f"{r['gap0']:+.4f}" if np.isfinite(r["gap0"]) else ""
            L.append(f"| {r['market']} | {r['h']} | {r['clock']} | {r['n']} | {r['gross_hit']:.3f} | "
                     f"{r['net_hit']:.3f} {ci} | {r['rel_hit']:.3f} | {r['mean_net']:+.4f} | {g} |")
        L += ["", "### Clock tax (net hit, c2c_lag0 minus o2o)", "", "| market | h | lag0 | o2o | tax |", "|---|---:|---:|---:|---:|"]
        for (m, h), g in tab.groupby(["market", "h"]):
            a = g[g["clock"] == "c2c_lag0"]["net_hit"]; b = g[g["clock"] == "o2o"]["net_hit"]
            if len(a) and len(b):
                L.append(f"| {m} | {h} | {a.iloc[0]:.3f} | {b.iloc[0]:.3f} | {a.iloc[0]-b.iloc[0]:+.3f} |")
    L += ["", "## Champion as a 10-slot book, open-executed (BUY flip -> entry, SELL flip -> exit, max hold 10)", ""]
    if book is None or not len(book.trades):
        L.append("_not run — no bars for the flip universe_")
    else:
        s = book.summary
        L += [f"- trades: **{s['n_trades']}** · net win rate **{s['win_rate']:.3f}** [{s['win_lo']:.3f},{s['win_hi']:.3f}]",
              f"- annualised Sharpe **{s['sharpe_ann']:+.2f}** · max DD **{s['max_dd']:.1%}** · CAGR {s['cagr']:+.1%}",
              f"- mean net/trade {s['mean_net']:+.4f} · avg hold {s['avg_hold']:.1f} · exposure {s['exposure']:.2f} · cost drag/yr {s['cost_drag_per_year']:.2%} · forced exits {s['forced_exits']}",
              "", "_This row, not the published 59.1%, is what the weekly screen must beat._"]
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", default="extend_all.csv")
    ap.add_argument("--since", default=None, help="live flips since (YYYY-MM-DD)")
    ap.add_argument("--no-book", action="store_true")
    args = ap.parse_args()

    tables, streams = [], []
    grid = os.path.join(P.REPLAY, args.grid)
    if os.path.exists(grid):
        rf = replay_flips(grid); tables.append(hit_table(rf, "replay")); streams.append(f"replay({len(rf)})")
        flips_for_book = rf
    else:
        print(f"[restrike] no replay grid at {grid}")
        flips_for_book = pd.DataFrame(columns=["date", "ticker", "market", "to_signal"])
    lf = live_flips(args.since)
    if len(lf):
        tables.append(hit_table(lf, "live")); streams.append(f"live({len(lf)})")
        if not len(flips_for_book):
            flips_for_book = lf

    quality = {}
    for m in MARKETS:
        ix = OC.load_ohlcv(INDEX_PROXY[m])
        if ix is not None:
            quality[f"{m} index"] = OC.open_quality(ix)
        names = SP.universe(m)[:200]
        bad = [OC.open_quality(OC.load_ohlcv(t)) for t in names if OC.load_ohlcv(t) is not None]
        if bad:
            agg = {k: float(np.nanmean([b[k] for b in bad])) for k in ("open_eq_close", "open_le0", "open_outside_hl", "high_eq_low", "bad")}
            agg["n"] = len(bad)
            quality[f"{m} names(avg)"] = agg

    book = None
    if not args.no_book and len(flips_for_book):
        bars_by_market = {m: SP.load_bars(m) for m in MARKETS if SP.universe(m)}
        book = champion_book(flips_for_book, bars_by_market)

    md = render(tables, book, quality, {"streams": ", ".join(streams) or "none"})
    P.ensure_dirs()
    out = os.path.join(P.RESULTS, "restrike_baseline.md")
    with open(out, "w") as fh:
        fh.write(md)
    print(md)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

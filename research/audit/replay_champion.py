"""
Study A2 — historical replay of the current champion-selection mechanism.

Champion selection is a pure function of price history, so we can reconstruct
what the system *would have* emitted on any past day: truncate each ticker's
OHLCV at a cursor date, run the unmodified production engine
(lib.signal_pro.process_ticker, 3-year window, lean mode), and record the
champion + signal state + all-12 per-strategy scores and in-position states.

Two modes:
  validate  — acceptance test. Daily cursors over the live collection window
              for a sample of tickers; output is compared against
              daily_snapshots in the local Signal Pro Batch DB. The replay's
              3-year extension is only trusted if this agreement is high.
  extend    — weekly cursors over the last ~2 years for the full local
              universe. Powers the OOS-predictiveness, ensemble-comparison,
              and A3 strategy-correlation analyses.

Checkpointing: one CSV per ticker under research/data/replay/<mode>/ —
re-running skips finished tickers, so the long extend run is resumable.

Usage:
  python3 research/audit/replay_champion.py --mode validate
  python3 research/audit/replay_champion.py --mode extend [--workers 6]
  python3 research/audit/replay_champion.py --mode validate --analyze
  python3 research/audit/replay_champion.py --mode extend --consolidate
  python3 research/audit/replay_champion.py --mode prices [--markets US,KR,TW]

`--mode prices` populates the OHLCV cache and stops. Stage 1 (panel_bakeoff)
and Stage 2 (exit_bakeoff) read only prices_replay/*.csv, never the replay
grid, so they do not need the hours-long `--mode extend` run that used to be
the only way to get those files.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "research", "harness"))

import paths as P  # noqa: E402  (resolves data dir + local-SQLite-or-Turso)

REPLAY_DIR = P.REPLAY
PRICE_DIR = P.PRICES_REPLAY
RESULTS = P.RESULTS

# Stage 1 (residual momentum) needs a 756-bar beta window plus a 252-bar
# formation window — ~4 years of history before the first valid panel date.
# Starting the fetch at 2021 leaves the panel beginning ~2025 with essentially
# no bear coverage, which is the one regime the factor exists to be tested in.
# 2018 puts the panel start at ~2022 and captures the 2022 US bear.
PRICE_FETCH_START = os.environ.get("SIGNAL_PRO_PRICE_START", "2018-01-01")

# The exact inputs to lib.signal_pro.score(). Persisting these per strategy is
# what makes score-variant A/B tests free (research/harness/score_ab.py).
SCORE_COMPONENTS = ("cagr", "sharpe", "sortino", "calmar", "max_dd",
                    "win_rate", "profit_factor", "n_trades")

WINDOW_YEARS = 3          # production backtest window (collect_signals.py --years default)
CASH = 100_000            # engine initial_cash; selection is scale-invariant
VALIDATE_START = "2026-02-02"   # live window with dense local snapshots
EXTEND_START = "2024-06-14"     # ~2 years of weekly cursors
DAILY_START = "2025-06-12"      # ~1 year of daily cursors (B3 persistence tuning)
CURSOR_STEP_EXTEND = 5          # every 5th trading day
VALIDATE_SAMPLE = 24            # tickers (stratified US/KR, flip-heavy)


# ── data access ─────────────────────────────────────────────────────────────

def universe_from_db() -> pd.DataFrame:
    return P.universe()


def validation_sample() -> list[str]:
    """Flip-heavy tickers, stratified across markets, incl. known cases."""
    f = P.query(
        """SELECT ticker, market, COUNT(*) AS n FROM inflection_events
           GROUP BY ticker, market ORDER BY n DESC""")
    pick = []
    for m in ("US", "KR"):
        pick += f[f.market == m].head(VALIDATE_SAMPLE // 2)["ticker"].tolist()
    for known in ("DELL", "036930.KQ"):  # verified against cloud digests in A1
        if known not in pick:
            pick.append(known)
    return pick


def load_prices(ticker: str) -> pd.DataFrame | None:
    """Full OHLCV from cache or yfinance (start early enough for the first
    cursor's 3-year window)."""
    import yfinance as yf

    os.makedirs(PRICE_DIR, exist_ok=True)
    path = os.path.join(PRICE_DIR, f"{ticker}.csv")
    if os.path.exists(path):
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        return df if len(df) else None
    df = yf.download(ticker, start=PRICE_FETCH_START, auto_adjust=True,
                     progress=False, multi_level_index=False)
    if df is None or not len(df):
        return None
    df.to_csv(path)
    return pd.read_csv(path, index_col=0, parse_dates=True)  # round-trip = deterministic


# ── replay core ─────────────────────────────────────────────────────────────

def in_position_from_trades(trades) -> bool:
    """Engine's own position-state convention (signal_pro process_ticker)."""
    if trades is None or not len(trades):
        return False
    last = trades.iloc[-1]
    if last["action"] == "BUY":
        return True
    if "final" in str(last["action"]):
        return bool(len(trades[trades["action"] == "BUY"]))
    return False


def replay_ticker(ticker: str, market: str, cursors_from: str,
                  step: int, out_dir: str, cursors_until: "str | None" = None) -> int:
    """All cursors for one ticker → one checkpoint CSV. Returns row count.
    cursors_until caps the cursor range (kr_bear stops at the extend window's
    start to avoid duplicating coverage)."""
    from lib import signal_pro
    from lib.signal_pro import process_ticker

    # A2 and everything built on it (a2_q3_flips.csv, the champion rel-hit, the
    # Confidence AUC) were struck under v1, and this replay reconstructs what
    # the system DID emit, not what a newer engine would. Production moved to
    # v2 on 2026-09-23; pin v1 here so the committed anchors keep reproducing.
    # A v2 replay is a separate run into its own output directory.
    signal_pro.ENGINE_VERSION = "v1"

    out_path = os.path.join(out_dir, f"{ticker}.csv")
    if os.path.exists(out_path):
        return -1  # checkpointed

    px = load_prices(ticker)
    if px is None or len(px) < 700:
        pd.DataFrame().to_csv(out_path)  # tombstone: insufficient data
        return 0

    idx = px.index.normalize()
    first = idx.searchsorted(pd.Timestamp(cursors_from))
    until = pd.Timestamp(cursors_until) if cursors_until else None
    rows = []
    for pos in range(first, len(idx), step):
        cursor = idx[pos]
        if until is not None and cursor > until:
            break
        lo = cursor - pd.DateOffset(years=WINDOW_YEARS)
        window = px[(px.index > lo) & (px.index <= cursor)]
        if len(window) < 260:
            continue
        try:
            res = process_ticker(ticker, CASH, None, None, None,
                                 verbose=False, generate_charts=False,
                                 df=window.copy(), lean=True)
        except Exception:
            continue
        row = {
            "ticker": ticker, "market": market,
            "date": cursor.date().isoformat(),
            "champion": res["best"]["label"],
            "champion_score": res["best"]["score"],
            "signal_str": res["signal"],
            # binary state per the digest convention: in position → BUY side
            "state": "BUY" if in_position_from_trades(res["best"]["trades"])
                     else "SELL",
        }
        for r in res["results"]:
            lab = r["label"].split()[0]  # "S1".."S12"
            row[f"{lab}_score"] = r["score"]
            row[f"{lab}_pos"] = int(in_position_from_trades(r["trades"]))
            # Persist the score() inputs so any future score variant can be
            # recomputed offline from the grid (seconds) instead of re-running
            # the whole replay (hours). See research/harness/score_ab.py.
            for k in SCORE_COMPONENTS:
                v = r.get(k)
                # profit_factor is np.inf when a strategy never lost; CSV
                # round-trips that as the string "inf", which pandas reads
                # back as a float — safe. NaN stays NaN.
                row[f"{lab}_{k}"] = v
        rows.append(row)

    pd.DataFrame(rows).to_csv(out_path, index=False)
    return len(rows)


def _worker(args):
    t, m, cursors_from, step, out_dir, cursors_until = args
    try:
        n = replay_ticker(t, m, cursors_from, step, out_dir, cursors_until)
        return (t, n, None)
    except Exception as e:  # never kill the pool
        return (t, 0, str(e)[:120])


# ── validation analysis ─────────────────────────────────────────────────────

def analyze_validation() -> str:
    """Compare validate-mode replay vs the actually-recorded daily_snapshots."""
    out_dir = os.path.join(REPLAY_DIR, "validate")
    parts = []
    for f in os.listdir(out_dir):
        if f.endswith(".csv"):
            df = pd.read_csv(os.path.join(out_dir, f))
            if len(df):
                parts.append(df)
    rep = pd.concat(parts, ignore_index=True)

    con = sqlite3.connect(DB_PATH)
    tickers = "','".join(rep["ticker"].unique())
    snap = pd.read_sql_query(
        f"""SELECT date, ticker, best_strategy, signal,
                   current_signal_type FROM daily_snapshots
            WHERE ticker IN ('{tickers}') AND date >= '{VALIDATE_START}'""", con)
    con.close()

    m = rep.merge(snap, on=["ticker", "date"], how="inner",
                  suffixes=("_replay", "_live"))
    if not len(m):
        return "NO OVERLAP — check date alignment"

    champ_agree = (m["champion"] == m["best_strategy"]).mean()
    # live 'signal' is BUY/SELL/HOLD(...); map to binary state like the digest
    live_state = np.where(
        m["signal"].str.contains("BUY")
        | (m["signal"].str.contains("HOLD") & (m["current_signal_type"] == "BUY")),
        "BUY", "SELL")
    state_agree = (m["state"] == live_state).mean()

    lines = [
        "# A2 validation — replay vs live daily_snapshots",
        f"- overlapping (ticker, day) observations: {len(m)}",
        f"- champion agreement: {champ_agree:.1%}",
        f"- binary signal-state agreement: {state_agree:.1%}",
        "",
        "Per-ticker state agreement (lowest 8):",
    ]
    per = (m.assign(ok=(m["state"] == live_state))
             .groupby("ticker")["ok"].mean().sort_values())
    for t, v in per.head(8).items():
        lines.append(f"  - {t}: {v:.1%}")
    return "\n".join(lines)


def _price_worker(args):
    t, is_index = args
    try:
        # Index symbols are cached as IDX_GSPC.csv etc. evaluator.closes()
        # accepts either spelling, but "^" in a filename is awkward on some
        # filesystems and every other module writes the IDX_ form.
        name = t.replace("^", "IDX_") if is_index else t
        path = os.path.join(PRICE_DIR, f"{name}.csv")
        if os.path.exists(path) and os.path.getsize(path) > 10:
            return (t, -1, None)          # already cached
        import yfinance as yf
        df = yf.download(t, start=PRICE_FETCH_START, auto_adjust=True,
                         progress=False, multi_level_index=False)
        if df is None or not len(df):
            return (t, 0, "empty")
        os.makedirs(PRICE_DIR, exist_ok=True)
        df.to_csv(path)
        return (t, len(df), None)
    except Exception as e:
        return (t, 0, str(e)[:120])


def fetch_prices(workers: int = 6, markets: tuple = ("US", "KR", "TW")) -> int:
    """Populate the OHLCV cache WITHOUT running any backtest.

    Stage 1 (panel_bakeoff) and Stage 2 (exit_bakeoff) read only
    research/data/prices_replay/*.csv — they never touch the replay grid. But
    until now the only way to populate that cache was `--mode extend`, which
    also runs ~500 tickers x ~90 cursors x 12 backtests. That made two of the
    three experiments wait hours on compute neither of them needs.

    This fetches prices (plus the three index proxies) and stops.
    """
    sys.path.insert(0, os.path.join(REPO, "research", "harness"))
    from costs import INDEX_PROXY  # noqa: PLC0415

    uni = universe_from_db()
    uni = uni[uni.market.isin(markets)]
    jobs = [(t, False) for t in sorted(uni.ticker.unique())]
    jobs += [(INDEX_PROXY[m], True) for m in markets if m in INDEX_PROXY]

    print(f"fetching prices for {len(jobs)} symbols "
          f"(from {PRICE_FETCH_START}, workers={workers}) -> {PRICE_DIR}")
    os.makedirs(PRICE_DIR, exist_ok=True)

    from multiprocessing import Pool
    ok = cached = failed = 0
    with Pool(workers) as pool:
        for i, (t, n, err) in enumerate(pool.imap_unordered(_price_worker, jobs), 1):
            if n == -1:
                cached += 1
            elif err or n == 0:
                failed += 1
                print(f"[{i}/{len(jobs)}] {t}: FAILED ({err})", flush=True)
            else:
                ok += 1
            if i % 25 == 0 or i == len(jobs):
                print(f"[{i}/{len(jobs)}] fetched={ok} cached={cached} "
                      f"failed={failed}", flush=True)

    print(f"done. fetched={ok} cached={cached} failed={failed}")
    # An index proxy missing means the whole panel for that market is dead, so
    # surface it loudly rather than letting panel.py fail obscurely later.
    for m in markets:
        sym = INDEX_PROXY.get(m)
        if not sym:
            continue
        p = os.path.join(PRICE_DIR, f"{sym.replace('^', 'IDX_')}.csv")
        if not (os.path.exists(p) and os.path.getsize(p) > 10):
            print(f"WARNING: no index cache for {m} ({sym}) — "
                  f"panel/exit bakeoffs will skip {m}")
    return 0 if ok or cached else 1


def consolidate(mode: str) -> str:
    """Merge replay/<mode>/*.csv into replay/<mode>_all.csv.

    Nine harness modules read the consolidated grid (walkforward, candidate_replay,
    strength_features, regime_tag, persistence_by_regime, method_consensus,
    kr_bear_persistence, replay_analysis, daily_stack) but nothing in the repo
    produced it — the merge had been done by hand and was lost with
    research/data/. Without this, a regenerated replay yields per-ticker files
    and every downstream script dies on FileNotFoundError.
    """
    import glob

    src = os.path.join(REPLAY_DIR, mode)
    out = os.path.join(REPLAY_DIR, f"{mode}_all.csv")
    files = sorted(glob.glob(os.path.join(src, "*.csv")))
    if not files:
        raise SystemExit(f"consolidate: no per-ticker CSVs in {src}")

    frames, skipped = [], 0
    for p in files:
        # Tombstones (empty frames) mark tickers with insufficient data.
        if os.path.getsize(p) <= 10:
            skipped += 1
            continue
        try:
            d = pd.read_csv(p)
        except Exception:
            skipped += 1
            continue
        if not len(d) or "ticker" not in d.columns:
            skipped += 1
            continue
        frames.append(d)

    if not frames:
        raise SystemExit(f"consolidate: all {len(files)} files empty/tombstoned")

    grid = pd.concat(frames, ignore_index=True)
    grid = grid.sort_values(["ticker", "date"]).reset_index(drop=True)
    grid.to_csv(out, index=False)
    print(f"consolidate {mode}: {len(grid)} rows, "
          f"{grid.ticker.nunique()} tickers, {len(grid.columns)} cols "
          f"({skipped} skipped) -> {out}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode",
                    choices=["validate", "extend", "daily", "kr_bear", "prices"],
                    required=True)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--markets", default="US,KR,TW",
                    help="prices mode: comma-separated markets to fetch")
    ap.add_argument("--analyze", action="store_true",
                    help="validate mode: compare existing output vs live DB")
    ap.add_argument("--consolidate", action="store_true",
                    help="merge existing per-ticker CSVs into <mode>_all.csv and exit")
    args = ap.parse_args()

    if args.mode == "prices":
        mkts = tuple(m.strip().upper() for m in args.markets.split(",") if m.strip())
        return fetch_prices(workers=args.workers, markets=mkts)

    out_dir = os.path.join(REPLAY_DIR, args.mode)
    os.makedirs(out_dir, exist_ok=True)

    if args.consolidate:
        consolidate(args.mode)
        return 0

    if args.analyze:
        report = analyze_validation()
        print(report)
        with open(os.path.join(RESULTS, "a2_validation.md"), "w") as fh:
            fh.write(report + "\n")
        return 0

    uni = universe_from_db()
    cursors_until = None
    if args.mode == "validate":
        sample = validation_sample()
        uni = uni[uni.ticker.isin(sample)]
        cursors_from, step = VALIDATE_START, 1
    elif args.mode == "daily":
        uni = uni[uni.days >= 60]
        cursors_from, step = DAILY_START, 1
    elif args.mode == "kr_bear":
        # Escalation (2026-06-13): power the KR persistence-in-bear test on the
        # richest KR bear (2021-10→2023-01, -29%/309d), which the 2024+ extend
        # replay can't reach. KR universe only, weekly cursors from 2022-01
        # (≥260 bars of 2021+ price history available by then). Methodological
        # caveat: the trailing backtest window is < production's 3y for early
        # cursors (the engine uses all available history up to the cursor),
        # and the universe is current-survivors — accepted per the escalation.
        uni = uni[uni.market == "KR"]
        cursors_from, step = "2022-01-03", CURSOR_STEP_EXTEND
        cursors_until = EXTEND_START  # stop where the extend replay begins
    else:
        uni = uni[uni.days >= 60]  # skip barely-covered tickers
        cursors_from, step = EXTEND_START, CURSOR_STEP_EXTEND

    jobs = [(r.ticker, r.market, cursors_from, step, out_dir, cursors_until)
            for r in uni.itertuples()]
    print(f"mode={args.mode}: {len(jobs)} tickers, cursors from {cursors_from} "
          f"step {step}, workers={args.workers}")

    from multiprocessing import Pool
    done = 0
    with Pool(args.workers) as pool:
        for t, n, err in pool.imap_unordered(_worker, jobs):
            done += 1
            tag = "skip(ckpt)" if n == -1 else (f"ERR {err}" if err else f"{n} cursors")
            print(f"[{done}/{len(jobs)}] {t}: {tag}", flush=True)
    print("done.")
    # Always leave a consolidated grid behind — every downstream module reads
    # <mode>_all.csv, never the per-ticker shards.
    consolidate(args.mode)
    return 0


if __name__ == "__main__":
    sys.exit(main())

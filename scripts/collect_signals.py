#!/usr/bin/env python3
"""
collect_signals.py — Daily Signal Collection for Signal Pro Dashboard (Turso)
==============================================================================
Adapted from the local Signal Pro Batch version to run on GitHub Actions
with Turso (LibSQL) as the database backend instead of local SQLite.

Collects daily signal snapshots for US and KR stocks, stores in Turso.
Scheduled via GitHub Actions cron or triggered manually.

Usage:
  python scripts/collect_signals.py --market US             # US only (default 250)
  python scripts/collect_signals.py --market KR             # KR only (default 150)
  python scripts/collect_signals.py --market TW             # TW only (default 100)
  python scripts/collect_signals.py --market US --n 200     # Custom count
  python scripts/collect_signals.py --market KR --force     # Force re-collection
  python scripts/collect_signals.py --market US --workers 3 # Fewer workers

Environment:
  TURSO_DATABASE_URL  — Turso database URL (required)
  TURSO_AUTH_TOKEN    — Turso auth token (required)
"""

import sys
import os

# ── Fix imports: add project root to sys.path so `lib.*` works ───────────
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import argparse
import time
import logging
import warnings
from datetime import date
from concurrent.futures import ProcessPoolExecutor, as_completed

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import yfinance as yf

from lib.turso_db import (
    init_db, execute, execute_batch,
    build_snapshot_stmt, build_inflection_stmt,
    build_strategy_stmts, build_trade_stmts,
    build_snapshot_multi, build_inflection_multi, build_trend_multi,
    insert_collection_run, update_collection_run,
    purge_old_records,
    acquire_collection_lock, release_collection_lock,
    cleanup_stale_locks,
    write_progress, clear_progress,
    insert_failed_ticker, update_failed_ticker_retry,
    get_collected_tickers,
    save_market_caps, load_cached_market_caps,
    cleanup_stale_snapshots,
)
from lib.signal_pro import ENGINE_VERSION, process_ticker
from lib.trend_state import trend_state
from lib.flip_switch import flips_enabled
from lib.alerts import raise_alert, resolve_alert
from lib.collect_report import report_run
from lib.batch_signal import (
    compute_signal_series, detect_transitions,
    _map_signal, KR_COMPANY_NAMES, US_COMPANY_NAMES,
)
from lib.universe_builder import build_complete_universe
from lib.collect_session import (
    closed_session, collect_window, split_published, trim_to_session, is_for_session,
)


# ── Constants ────────────────────────────────────────────────────────────────

_DEFAULT_WORKERS = 8  # GitHub Actions ubuntu-latest has 4 vCPUs


# ── Logging ──────────────────────────────────────────────────────────────────

def setup_logging():
    logger = logging.getLogger("collect")
    logger.setLevel(logging.INFO)

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s",
                            datefmt="%Y-%m-%d %H:%M:%S")

    # Console handler only (no file on GitHub Actions)
    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    return logger


# ── Bulk OHLCV download ─────────────────────────────────────────────────────

def _bulk_download_ohlcv(tickers, start_date, end_date, batch_size=50, logger=None):
    """
    Download OHLCV data for all tickers in bulk batches via yf.download().
    Returns dict mapping ticker -> DataFrame with [Open, High, Low, Close, Volume].
    Tickers that fail are silently omitted (process_ticker will fallback to individual download).
    """
    log = logger or logging.getLogger("collect")
    all_dfs = {}
    batches = [tickers[i:i + batch_size] for i in range(0, len(tickers), batch_size)]

    for batch_idx, batch in enumerate(batches):
        log.info(f"  Downloading OHLCV batch {batch_idx + 1}/{len(batches)} "
                 f"({len(batch)} tickers)...")
        try:
            if len(batch) == 1:
                data = yf.download(batch[0], start=start_date, end=end_date,
                                   auto_adjust=True, progress=False)
                if not data.empty:
                    data.columns = (data.columns.get_level_values(0)
                                    if isinstance(data.columns, pd.MultiIndex)
                                    else data.columns)
                    df = data[["Open", "High", "Low", "Close", "Volume"]].dropna().copy()
                    if len(df) > 0:
                        all_dfs[batch[0]] = df
            else:
                data = yf.download(batch, start=start_date, end=end_date,
                                   auto_adjust=True, progress=False, threads=True)
                if data.empty:
                    continue
                for ticker in batch:
                    try:
                        ticker_df = data.xs(ticker, level="Ticker", axis=1)
                        ticker_df = ticker_df[["Open", "High", "Low", "Close", "Volume"]].dropna().copy()
                        if len(ticker_df) > 0:
                            all_dfs[ticker] = ticker_df
                    except (KeyError, TypeError):
                        pass
        except Exception as e:
            log.warning(f"  Bulk download batch {batch_idx + 1} error: {e}")

    log.info(f"  Bulk download complete: {len(all_dfs)}/{len(tickers)} tickers cached")
    return all_dfs


# ── Core worker (top-level function for pickling) ───────────────────────────

def _process_one_ticker(ticker, start_date, end_date, cash, lookback,
                        market_cap=None, df=None):
    """
    Process a single ticker and extract all needed data.
    Returns 6-tuple: (ticker, snapshot_dict, inflection_list,
                       strategy_rows, bh_row, trade_rows)
    or on error: (ticker, None, error_msg, None, None, None).
    All data is plain dicts/lists -- no pandas objects -- safe for cross-process return.
    market_cap: pre-fetched market cap (avoids redundant yfinance call).
    df: pre-fetched OHLCV DataFrame (avoids redundant yf.download call).
    """
    try:
        # Use /tmp for any chart output (GitHub Actions runner)
        output_dir = "/tmp/signal_reports"
        os.makedirs(output_dir, exist_ok=True)

        result = process_ticker(
            ticker=ticker,
            initial_cash=100_000,
            start_date=start_date,
            end_date=end_date,
            output_dir=output_dir,
            verbose=False,
            generate_charts=False,
            df=df,
            lean=True,
        )
        if result is None:
            return (ticker, None, "Insufficient data", None, None, None)

        signal = _map_signal(result.get("signal", ""))
        best = result.get("best", {})
        snap = result.get("indicator_snapshot", {})
        dur = result.get("signal_duration", {})
        last_date = result.get("last_date")
        row_date = last_date.strftime("%Y-%m-%d") if last_date else end_date

        # ── Snapshot (enhanced with full indicators) ─────────────────────
        snapshot = {
            "date": row_date,
            "ticker": ticker,
            "signal": signal,
            "close_price": result.get("close"),
            "best_strategy": best.get("label"),
            "score": best.get("score", best.get("composite_score")),
            "cagr": best.get("cagr"),
            "sharpe": best.get("sharpe"),
            "sortino": best.get("sortino"),
            "max_dd": best.get("max_dd"),
            "win_rate": best.get("win_rate"),
            "current_signal_days": dur.get("current_signal_days"),
            "current_signal_type": dur.get("current_signal_type"),
            "avg_hold_days": dur.get("avg_hold_days"),
            "avg_out_days": dur.get("avg_out_days"),
            "min_hold_days": dur.get("min_hold_days"),
            "max_hold_days": dur.get("max_hold_days"),
            "rsi": snap.get("rsi"),
            "adx": snap.get("adx"),
            "pdi": snap.get("pdi"),
            "mdi": snap.get("mdi"),
            "macd": snap.get("macd"),
            "macd_signal": snap.get("macd_signal"),
            "macd_direction": snap.get("macd_direction"),
            "ema20": snap.get("ema20"),
            "ema50": snap.get("ema50"),
            "ema200": snap.get("ema200"),
            "ema_state": snap.get("ema_state"),
            "obv_above_ema": snap.get("obv_above_ema"),
            "roc21": snap.get("roc21"),
            "williams_r": snap.get("williams_r"),
            "stochrsi_k": snap.get("stochrsi_k"),
            "stochrsi_d": snap.get("stochrsi_d"),
        }

        # Use pre-fetched market cap (from Phase 1)
        snapshot["market_cap"] = market_cap

        # v3 trend display (SMA120 position + SMA20/120 alignment); display only.
        # Never fails the ticker: the 12-strategy snapshot is still written.
        try:
            px = result.get("df")
            tr = trend_state(px["Close"].squeeze()) if px is not None else None
            if tr and tr["date"] == row_date:
                tr["ticker"] = ticker
                snapshot["_trend"] = tr
        except Exception:
            pass

        # ── All 12 strategy results (plain dicts) ───────────────────────
        strategy_rows = []
        for rank_idx, r in enumerate(result.get("results", [])):
            pf = r.get("profit_factor")
            if isinstance(pf, float) and (pf != pf or pf == float('inf')):
                pf = None  # NaN or inf -> None
            strategy_rows.append({
                "strategy_label": r["label"],
                "strategy_rank": rank_idx + 1,
                "score": r.get("score"),
                "cagr": r.get("cagr"),
                "sharpe": r.get("sharpe"),
                "sortino": r.get("sortino"),
                "calmar": r.get("calmar"),
                "max_dd": r.get("max_dd"),
                "win_rate": r.get("win_rate"),
                "n_trades": r.get("n_trades"),
                "total_ret": r.get("total_ret"),
                "profit_factor": pf,
                "expectancy": r.get("expectancy"),
                "avg_win": r.get("avg_win"),
                "avg_loss": r.get("avg_loss"),
                "final_equity": r.get("final_equity"),
            })

        # ── Buy & Hold benchmark ────────────────────────────────────────
        bh = result.get("bh", {})
        bh_row = {
            "cagr": bh.get("cagr"),
            "sharpe": bh.get("sharpe"),
            "sortino": bh.get("sortino"),
            "calmar": bh.get("calmar"),
            "max_dd": bh.get("max_dd"),
            "n_trades": bh.get("n_trades", 1),
            "total_ret": bh.get("total_ret"),
            "final_equity": bh.get("final_equity"),
        } if bh else None

        # ── Trade log for best strategy only ────────────────────────────
        trade_rows = []
        trade_df = best.get("trades")
        if trade_df is not None and len(trade_df):
            for _, t in trade_df.iterrows():
                td = t["date"]
                pnl_val = t.get("pnl")
                if pnl_val is not None and isinstance(pnl_val, float) and pnl_val != pnl_val:
                    pnl_val = None
                trade_rows.append({
                    "trade_date": td.strftime("%Y-%m-%d") if hasattr(td, "strftime") else str(td),
                    "action": t["action"],
                    "price": float(t["price"]) if t["price"] is not None else None,
                    "shares": int(t["shares"]) if t["shares"] is not None else None,
                    "pnl": float(pnl_val) if pnl_val is not None else None,
                })

        # ── Detect inflections ──────────────────────────────────────────
        # Off by default since 2026-12-09 (lib/flip_switch.py): no flips are written.
        inflection_list = []
        transitions = []
        if flips_enabled():
            signal_series = compute_signal_series(result, lookback_days=lookback)
            transitions = detect_transitions(signal_series)
        for trans_date, from_sig, to_sig in transitions:
            inflection_list.append({
                "date": trans_date.strftime("%Y-%m-%d") if hasattr(trans_date, "strftime") else str(trans_date),
                "ticker": ticker,
                "from_signal": from_sig,
                "to_signal": to_sig,
                "close_price": result.get("close"),
                "best_strategy": best.get("label"),
                "score": best.get("score", best.get("composite_score")),
                "rsi": snap.get("rsi"),
                "adx": snap.get("adx"),
                "macd": snap.get("macd"),
            })

        return (ticker, snapshot, inflection_list, strategy_rows, bh_row, trade_rows)
    except Exception as e:
        return (ticker, None, str(e)[:200], None, None, None)


def log_trend_count(market, session, log):
    """Log how many trend_states rows are stored for this session (the only
    place the count is visible: the cloud agent cannot reach Turso)."""
    try:
        rs = execute("SELECT COUNT(*) FROM trend_states WHERE market = ? AND date = ?",
                     [market, session])
        log.info(f"[{market}] trend_states rows for {session}: {rs.rows[0][0]}")
    except Exception as e:
        log.warning(f"[{market}] trend_states count failed: {str(e)[:120]}")


# ── DB insert helper (batches results from workers into Turso) ───────────


def _build_multi_row_stmts(snapshot_datas, inflection_datas, strategy_items):
    """Build multi-row INSERT statements from accumulated raw data.

    Args:
        snapshot_datas: list of snapshot dicts
        inflection_datas: list of inflection dicts
        strategy_items: list of (date_str, ticker, strategy_rows, bh_row) tuples

    Returns list of (sql, args) tuples — far fewer than per-row approach.
    """
    stmts = []

    # Snapshots: batch 25 per statement (37 cols × 25 = 925 params < 999)
    if snapshot_datas:
        stmts.extend(build_snapshot_multi(snapshot_datas))

    # Strategy results: already multi-row (13 rows per ticker = 1 stmt each)
    for date_str, ticker, strategy_rows, bh_row in strategy_items:
        stmts.extend(build_strategy_stmts(date_str, ticker, strategy_rows, bh_row,
                                          engine_version=ENGINE_VERSION))

    # Inflections: batch 70 per statement (13 cols × 70 = 910 params < 999)
    if inflection_datas:
        stmts.extend(build_inflection_multi(inflection_datas))

    # Trend states (v3 display): one row per ticker that has 120+ sessions
    trends = []
    for snap in snapshot_datas:
        tr = snap.get("_trend")
        if tr:
            trends.append({**tr, "market": snap.get("market"), "collected_at": snap.get("collected_at")})
    if trends:
        stmts.extend(build_trend_multi(trends))

    return stmts


def _rebuild_universe(market, n_stocks, log):
    """(tickers, market caps) from a fresh, COMPLETE build — never a partial one.

    A partial build (the Vercel 9-second cut, or yfinance failing half the
    seeds) picks the top N from whatever resolved first, which is not the top
    N; saved to the cache it steered a week of runs (lib/universe_builder.py,
    COMPLETE_BUILD_TIMEOUT). So: a complete build is saved and used; otherwise
    an older complete cache (up to 60 days) is used and the cache is left alone;
    only with neither is the partial build used, and that pages.
    """
    built = build_complete_universe(market)
    caps = built.get("market_caps", {})
    if built.get("complete"):
        save_market_caps(caps, market)
        resolve_alert("collect", "UNIVERSE_PARTIAL", market)
        log.info(f"[{market}] Market caps rebuilt and cached ({len(caps)} of "
                 f"{built['seed_count']} seeds)")
        return built["tickers"][:n_stocks], caps
    note = (f"{market}: market-cap build resolved only {built.get('resolved_count', 0)} of "
            f"{built.get('seed_count', 0)} seeds")
    old, age_h = load_cached_market_caps(market, max_age_days=60)
    if old and len(old) >= n_stocks:
        log.warning(f"[{market}] {note} — using the previous complete cache "
                    f"({age_h / 24:.0f} days old) instead; cache not overwritten")
        raise_alert("collect", "UNIVERSE_PARTIAL", market=market, severity="warn",
                    message=note + f"; used the {age_h / 24:.0f}-day-old cache",
                    context={"resolved": built.get("resolved_count"),
                             "seeds": built.get("seed_count")})
        ranked = sorted(old.items(), key=lambda x: x[1], reverse=True)
        return [t for t, _ in ranked[:n_stocks]], old
    log.error(f"[{market}] {note} and no earlier cache — this run's top {n_stocks} "
              f"is NOT the top {n_stocks}")
    raise_alert("collect", "UNIVERSE_PARTIAL", market=market,
                message=note + "; no earlier cache, collected from the partial list",
                context={"resolved": built.get("resolved_count"),
                         "seeds": built.get("seed_count")})
    return built["tickers"][:n_stocks], caps


# ── Main collection logic ────────────────────────────────────────────────

def collect_market(market, n_stocks, years=3, lookback=10, cash=100_000,
                   workers=8, logger=None, force=False, skip_trades=False):
    """
    Collect daily signal data for one market.
    Returns (processed_count, failed_count, inflection_count).
    """
    log = logger or logging.getLogger("collect")
    # UTC, not the host clock: the book compares collected_at with exchange opens
    # (model_portfolio.late_flips), and a run on a Mac in KST would read 9h late.
    now_iso = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())

    # Record collection run
    run_id = insert_collection_run(market, n_stocks)

    t0 = time.time()

    # Phase 1: Get market caps (from Turso cache or yfinance via universe_builder)
    cached_mcaps, cache_age_h = load_cached_market_caps(market, max_age_days=7)

    if cached_mcaps and len(cached_mcaps) >= n_stocks:
        log.info(f"[{market}] Using cached market caps ({len(cached_mcaps)} tickers, "
                 f"{cache_age_h:.1f}h old)")
        write_progress(market, {
            "market": market, "status": "preparing",
            "phase": "Loading cached market caps...",
            "total": n_stocks, "processed": 0,
            "failed": 0, "inflections": 0,
            "current_ticker": "", "current_index": 0,
            "elapsed": time.time() - t0,
        })
        sorted_tickers = sorted(cached_mcaps.items(), key=lambda x: x[1], reverse=True)
        tickers = [t[0] for t in sorted_tickers[:n_stocks]]
        mcap_dict = cached_mcaps
    else:
        reason = "stale/missing cache" if not cached_mcaps else f"only {len(cached_mcaps)} cached"
        log.info(f"[{market}] Fetching top {n_stocks} stocks by market cap ({reason})...")
        write_progress(market, {
            "market": market, "status": "preparing",
            "phase": "Fetching market caps via universe builder...",
            "total": n_stocks, "processed": 0,
            "failed": 0, "inflections": 0,
            "current_ticker": "", "current_index": 0,
            "elapsed": time.time() - t0,
        })
        tickers, mcap_dict = _rebuild_universe(market, n_stocks, log)

    log.info(f"[{market}] Got {len(tickers)} tickers ({len(mcap_dict)} valid market caps).")

    # yfinance's `end` parameter is EXCLUSIVE — yf.download(start, end) returns
    # data strictly before `end`. To include today's bar (which is what we want
    # at every cron fire — runs at 21:00 UTC, ~1h after NYSE close), we must
    # pass tomorrow as `end`. Without this +1 day, every cron tagged snapshots
    # with yesterday's date and missed today's close, which produced empty
    # digests for "today" (Path I' Bug 3+4, fixed 2026-04-30).
    # The window used to be computed from the clock here — [today - years,
    # today + 1) — so a session collected a day late got a window shifted by a
    # day and different scores (the 2026-09-25 PAST_REWRITE). It is now anchored
    # to the target session, below (lib/collect_session.py).

    processed = 0
    failed = 0
    inflection_count = 0
    failed_list = []  # (ticker, error_msg) for retry

    run_date = date.today().strftime("%Y-%m-%d")  # UTC date — for collection_runs / status logs

    # Bug 6 fix (2026-05-01): trading-day-aware skip-gate.
    # Previous behavior used run_date (UTC) and let get_collected_tickers
    # filter by `collected_at LIKE`. That broke when a backfill on UTC day
    # N wrote rows tagged trading-day N-1 (NY-tz); the natural cron later
    # the same UTC day N saw those rows and skipped the legitimate trading-
    # day-N collection. Now we ask the gate "is there already a row for
    # THIS trading session?" — independent of when it was written.
    # The session this run is about: the most recent one that has CLOSED. Same
    # answer as the old resolve_*_trading_day() for every scheduled run; a run
    # made during market hours now targets yesterday instead of storing an
    # intraday price as today's close.
    try:
        trading_date = closed_session(market)
    except ValueError:
        trading_date = run_date  # fallback for unknown markets
    target_session = trading_date
    start_date, end_date = collect_window(target_session, years)
    log.info(f"[{market}] Target session {target_session} (window {start_date} .. {end_date})")

    # The full top-N, before the skip-gate shrinks `tickers`. The stale-row
    # cleanup must use THIS list: given the shrunken one it deleted every row the
    # skip-gate had skipped (US 2026-09-04, KR 08-14, US 07-02, KR 06-30 — each a
    # run the day after a weekday exchange holiday).
    universe = list(tickers)

    # ── Incremental: skip tickers already collected for this trading day (unless --force) ──
    skipped_count = 0
    if not force:
        already_done = get_collected_tickers(trading_date, market)
        if already_done:
            skipped_tickers = [t for t in tickers if t in already_done]
            tickers = [t for t in tickers if t not in already_done]
            skipped_count = len(skipped_tickers)
            if skipped_count:
                log.info(f"[{market}] Skipping {skipped_count} already-collected tickers "
                         f"for trading day {trading_date} (use --force to re-collect)")

    original_total = len(tickers) + skipped_count

    if not tickers:
        log.info(f"[{market}] All {skipped_count} tickers already collected today. Nothing to do.")
        log_trend_count(market, trading_date, log)
        # A run with nothing new still ran — say so, or every weekend and holiday
        # reads as silence (lib/collect_report.py). An empty universe pages.
        report_run(market, processed=0, skipped=skipped_count, session=trading_date)
        elapsed = time.time() - t0
        update_collection_run(run_id, skipped_count, 0, 0, elapsed,
                              status="completed (all skipped)")
        write_progress(market, {
            "market": market, "status": "completed",
            "total": original_total, "processed": skipped_count,
            "failed": 0, "inflections": 0,
            "elapsed": elapsed,
        })
        time.sleep(1)
        clear_progress(market)
        return skipped_count, 0, 0, 0

    # Phase 2: Build company name cache
    name_cache = {}
    if market == "US":
        name_cache = dict(US_COMPANY_NAMES)
    elif market == "KR":
        name_cache = dict(KR_COMPANY_NAMES)
    elif market == "TW":
        from lib.batch_signal import TW_COMPANY_NAMES  # local import — TW added 2026-05-01
        name_cache = dict(TW_COMPANY_NAMES)

    # Defensive: fallback resolver for tickers missing from the static name_cache.
    # Hits yfinance shortName once per missing ticker per run, then caches.
    # Added 2026-05-01 after TW audit found 14 tickers in TW_CANDIDATES with
    # no entry in TW_COMPANY_NAMES → dashboard rendered blank company names.
    # The TW seed list was hand-curated; this fallback prevents future seed-
    # list edits that forget to add the name from causing the same bug class.
    def _resolve_company_name(t):
        cached = name_cache.get(t)
        if cached:
            return cached
        try:
            info = yf.Ticker(t).info
            n = (info.get("shortName") or info.get("longName") or "").strip()
            if n:
                name_cache[t] = n  # back-fill so subsequent lookups skip the API
            return n
        except Exception:
            return ""

    # Phase 2.5: Bulk OHLCV download
    log.info(f"[{market}] Bulk downloading OHLCV data for {len(tickers)} tickers...")
    write_progress(market, {
        "market": market, "status": "preparing",
        "phase": f"Downloading price data ({len(tickers)} tickers)...",
        "total": original_total, "processed": 0,
        "failed": 0, "inflections": 0,
        "current_ticker": "", "current_index": 0,
        "elapsed": time.time() - t0,
    })
    ohlcv_cache = _bulk_download_ohlcv(tickers, start_date, end_date, logger=log)
    log.info(f"[{market}] OHLCV cache: {len(ohlcv_cache)}/{len(tickers)} tickers ready")

    # Only tickers whose last complete bar IS the target session are written.
    # Yahoo leaves the newest Close as NaN for hours after the close; dropna()
    # then made yesterday the "latest" bar and the run re-wrote yesterday. Those
    # tickers are pending — not written, not failed — and the next run retries.
    ohlcv_cache = {t: trim_to_session(df, target_session) for t, df in ohlcv_cache.items()}
    tickers, pending = split_published(ohlcv_cache, tickers, target_session)
    if pending:
        log.info(f"[{market}] {len(pending)} tickers have no complete bar for {target_session} "
                 f"yet (Yahoo has not published the close) — left for the next run: "
                 f"{', '.join(pending[:8])}{' ...' if len(pending) > 8 else ''}")

    # Phase 3: Process tickers in parallel
    # Workers return result dicts; main process inserts into Turso.
    log.info(f"[{market}] Starting parallel processing (workers={workers})...")
    write_progress(market, {
        "market": market, "status": "running",
        "phase": "Starting workers...",
        "total": original_total, "processed": skipped_count,
        "failed": 0, "inflections": 0,
        "current_ticker": "", "current_index": 0,
        "elapsed": time.time() - t0,
    })

    # Accumulate raw data for multi-row INSERT at flush time
    all_snapshots = []      # list of snapshot dicts
    all_inflections = []    # list of inflection dicts
    all_strategy_items = [] # list of (date_str, ticker, strategy_rows, bh_row)

    futures = {}
    with ProcessPoolExecutor(max_workers=workers) as executor:
        for ticker in tickers:
            future = executor.submit(
                _process_one_ticker, ticker, start_date, end_date, cash, lookback,
                market_cap=mcap_dict.get(ticker),
                df=ohlcv_cache.get(ticker),
            )
            futures[future] = ticker

        for i, future in enumerate(as_completed(futures)):
            ticker = futures[future]
            try:
                result_tuple = future.result()

                # Error case: (ticker, None, error_msg, ...)
                if result_tuple[1] is None:
                    error_msg = result_tuple[2] if len(result_tuple) > 2 else "Unknown"
                    failed += 1
                    failed_list.append((ticker, error_msg))
                    insert_failed_ticker(run_date, market, ticker, error_msg)
                    log.info(f"[{market}] [{i+1}/{len(tickers)}] {ticker} SKIPPED ({error_msg})")
                    continue

                # Success: unpack results
                _, snapshot, inflection_list, strategy_rows, bh_row, trade_rows = result_tuple

                if not is_for_session(snapshot, target_session):
                    # e.g. the per-ticker fallback download found no bar for the
                    # session: never write another day's row under this run
                    pending.append(ticker)
                    log.info(f"[{market}] [{i+1}/{len(tickers)}] {ticker} PENDING "
                             f"(last bar {snapshot.get('date')}, want {target_session})")
                    continue

                company_name = _resolve_company_name(ticker)
                snapshot["market"] = market
                snapshot["company_name"] = company_name
                snapshot["collected_at"] = now_iso
                snapshot["engine_version"] = ENGINE_VERSION

                for infl in inflection_list:
                    infl["market"] = market
                    infl["company_name"] = company_name
                    infl["collected_at"] = now_iso
                    infl["engine_version"] = ENGINE_VERSION

                # Accumulate raw data (no SQL building yet)
                all_snapshots.append(snapshot)
                if strategy_rows:
                    all_strategy_items.append(
                        (snapshot["date"], snapshot["ticker"], strategy_rows, bh_row))
                all_inflections.extend(inflection_list)

                inflection_count += len(inflection_list)
                processed += 1
                signal = snapshot["signal"]
                flips = len(inflection_list)
                log.info(f"[{market}] [{i+1}/{len(tickers)}] {ticker} done -- {signal}"
                         + (f" ({flips} flips)" if flips else ""))

                # Update progress every 25 tickers (reduced from 5)
                if (i + 1) % 25 == 0 or i == len(tickers) - 1:
                    write_progress(market, {
                        "market": market, "status": "running",
                        "total": original_total,
                        "processed": processed + skipped_count,
                        "failed": failed, "inflections": inflection_count,
                        "current_ticker": ticker, "current_index": i + 1,
                        "elapsed": time.time() - t0,
                    })

            except Exception as e:
                failed += 1
                failed_list.append((ticker, str(e)[:200]))
                insert_failed_ticker(run_date, market, ticker, str(e)[:200])
                log.error(f"[{market}] [{i+1}/{len(tickers)}] {ticker} ERROR: {e}")

    # Build multi-row statements and flush in one batch
    if all_snapshots or all_strategy_items or all_inflections:
        all_stmts = _build_multi_row_stmts(
            all_snapshots, all_inflections, all_strategy_items)
        log.info(f"[{market}] Flushing {len(all_stmts)} DB statements "
                 f"({len(all_snapshots)} snaps, {len(all_strategy_items)} strats, "
                 f"{len(all_inflections)} infls)...")
        # Re-collecting today's session is ordinary. Re-writing a PAST one is
        # not, and it has already happened unnoticed: a re-run on 2026-09-24
        # replaced the 09-21 rows, struck under engine v1, with v2 values.
        try:
            from lib.rewrite_guard import check_snapshots
            diffs = check_snapshots(market, all_snapshots, trading_date)
            past = [d for d in diffs if d["is_past"]]
            if past:
                dates = sorted({d["date"] for d in past})
                raise_alert("data", "PAST_REWRITE", market=market,
                            message=(f"{market}: {len(past)} stored values on "
                                     f"{', '.join(dates)} differ from what is about to "
                                     f"be written (e.g. {past[0]['ticker']}."
                                     f"{past[0]['field']}: {past[0]['old']} -> {past[0]['new']})"),
                            context={"dates": dates, "n": len(past)})
            elif diffs:
                log.info(f"[{market}] {len(diffs)} values change for the current "
                         f"session {trading_date} (a re-collection, not a rewrite)")
        except Exception as _e:
            log.warning(f"[{market}] rewrite guard failed: {_e}")

        t_flush = time.time()
        execute_batch(all_stmts)
        log.info(f"[{market}] DB flush complete in {time.time()-t_flush:.1f}s")

    # Phase 4: Retry failed tickers once (no bulk df -- re-download fresh)
    if failed_list:
        log.info(f"[{market}] Retrying {len(failed_list)} failed tickers...")
        write_progress(market, {
            "market": market, "status": "retrying",
            "total": original_total, "processed": processed + skipped_count,
            "failed": failed, "inflections": inflection_count,
            "elapsed": time.time() - t0,
        })
        recovered = 0
        retry_snaps = []
        retry_infls = []
        retry_strat_items = []
        for ticker, _ in failed_list:
            try:
                result_tuple = _process_one_ticker(
                    ticker, start_date, end_date, cash, lookback,
                    market_cap=mcap_dict.get(ticker))
                if result_tuple[1] is not None and not is_for_session(result_tuple[1], target_session):
                    pending.append(ticker)
                    failed -= 1          # not a failure: the session's bar is not out yet
                    update_failed_ticker_retry(run_date, market, ticker, False)
                    log.info(f"[{market}] Retry PENDING: {ticker} (last bar "
                             f"{result_tuple[1].get('date')}, want {target_session})")
                elif result_tuple[1] is not None:
                    _, snapshot, inflection_list, strategy_rows, bh_row, trade_rows = result_tuple
                    company_name = _resolve_company_name(ticker)
                    snapshot["market"] = market
                    snapshot["company_name"] = company_name
                    snapshot["collected_at"] = now_iso
                    snapshot["engine_version"] = ENGINE_VERSION
                    for infl in inflection_list:
                        infl["market"] = market
                        infl["company_name"] = company_name
                        infl["collected_at"] = now_iso
                        infl["engine_version"] = ENGINE_VERSION
                    retry_snaps.append(snapshot)
                    if strategy_rows:
                        retry_strat_items.append(
                            (snapshot["date"], snapshot["ticker"], strategy_rows, bh_row))
                    retry_infls.extend(inflection_list)
                    update_failed_ticker_retry(run_date, market, ticker, True)
                    inflection_count += len(inflection_list)
                    recovered += 1
                    processed += 1
                    failed -= 1
                    log.info(f"[{market}] Retry OK: {ticker}")
                else:
                    update_failed_ticker_retry(run_date, market, ticker, False)
                    log.info(f"[{market}] Retry FAIL: {ticker}")
            except Exception as e:
                update_failed_ticker_retry(run_date, market, ticker, False)
                log.info(f"[{market}] Retry FAIL: {ticker} ({e})")
        if retry_snaps or retry_strat_items or retry_infls:
            retry_stmts = _build_multi_row_stmts(
                retry_snaps, retry_infls, retry_strat_items)
            execute_batch(retry_stmts)
        log.info(f"[{market}] Retry results: {recovered} recovered, "
                 f"{len(failed_list) - recovered} still failed")

    # Point-in-time flip record (lib/pit_flips.py): what this run published for
    # the session, stamped now. Insert-only; a later re-derivation cannot change
    # it. Never fails the run.
    if all_snapshots or failed_list:
        try:
            from lib import pit_flips
            n_pit = pit_flips.record(market, [target_session],
                                     time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), "collect")
            log.info(f"[{market}] published_flips: {n_pit} flip(s) offered for {target_session}")
        except Exception as _e:
            log.warning(f"[{market}] published_flips failed: {_e}")

    # Phase 5: Cleanup stale tickers from previous runs with different top-N
    # Only the session this run actually wrote, and only against the FULL
    # top-N (`universe`). It used to take MAX(date) and the skip-gated
    # `tickers`, so a partial re-run deleted every row it had skipped — and a
    # run that wrote nothing could delete an earlier session's rows for tickers
    # that have since left the top-N, rewriting history.
    if processed > 0:
        stale = cleanup_stale_snapshots(target_session, market, set(universe))
        if stale > 0:
            log.info(f"[{market}] Cleaned {stale} stale tickers from previous runs")

    # Update collection run record
    elapsed = time.time() - t0
    update_collection_run(run_id, processed, failed, inflection_count, elapsed)

    # Write completed progress, then clear
    write_progress(market, {
        "market": market, "status": "completed",
        "total": original_total, "processed": processed + skipped_count,
        "failed": failed, "inflections": inflection_count,
        "elapsed": elapsed,
    })
    time.sleep(1)
    clear_progress(market)

    # A run that processed nothing is a failure even when every step returned 0
    # — that is exactly how the local collector reported success for weeks.
    # One reporter for every exit of this function (lib/collect_report.py).
    report_run(market, processed=processed, failed=failed, skipped=skipped_count,
               inflections=inflection_count, session=target_session, pending=len(pending))

    log_trend_count(market, target_session, log)
    if skipped_count:
        log.info(f"[{market}] Complete: {processed} processed, {skipped_count} skipped, "
                 f"{failed} failed, {inflection_count} inflections, {elapsed:.1f}s")
    else:
        log.info(f"[{market}] Complete: {processed} processed, {failed} failed, "
                 f"{inflection_count} inflections, {elapsed:.1f}s")

    return processed + skipped_count, failed, inflection_count, len(pending)


# ── Main ─────────────────────────────────────────────────────────────────────

def run_exit_code(market, processed, failed, pending, logger):
    """The process exit code for a finished collection.

    1 for a broken run: nothing processed and nothing to explain it (Turso
    unreachable, an empty universe), or more than 20% failed. 0 when nothing was
    written only because the session has no bar yet — every ticker PENDING: a
    close Yahoo has not published, or an exchange holiday the calendar does not
    know (TWSE, 2026-09-28, Teachers' Day). That is not an outage; the pager
    already records it (heartbeat + UNPUBLISHED warning), and a red run for it
    would teach everyone to ignore red runs.
    """
    total = processed + failed
    if processed == 0 and failed == 0 and pending > 0:
        logger.info(f"[{market}] nothing written: all {pending} tickers have no bar for the "
                    f"session yet (unpublished close or unannounced holiday) — not an outage")
        return 0
    if processed == 0:
        logger.error(f"[{market}] NOTHING processed (p=0, f={failed}) — likely data/DB "
                     f"outage. Exiting 1.")
        return 1
    if total > 0 and failed > total * 0.20:
        logger.error(f"[{market}] High failure rate: {failed}/{total} ({failed/total:.0%}). Exiting 1.")
        return 1
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Daily Signal Collection (Turso / GitHub Actions)")
    parser.add_argument("--market", type=str, required=True,
                        choices=["US", "KR", "TW", "us", "kr", "tw"],
                        help="Market to collect (required)")
    parser.add_argument("--n", type=int, default=None,
                        help="Number of tickers (default: 250 US / 150 KR / 100 TW)")
    parser.add_argument("--years", type=float, default=3,
                        help="Backtest years (default: 3)")
    parser.add_argument("--lookback", type=int, default=10,
                        help="Lookback days for inflections (default: 10)")
    parser.add_argument("--workers", type=int, default=_DEFAULT_WORKERS,
                        help=f"Parallel workers (default: {_DEFAULT_WORKERS})")
    parser.add_argument("--force", action="store_true",
                        help="Force re-collection (ignore incremental cache)")
    parser.add_argument("--skip-trades", action="store_true",
                        help="Skip trade_log inserts to reduce DB writes")
    args = parser.parse_args()

    logger = setup_logging()
    market = args.market.upper()

    # Default ticker counts per market
    if args.n is None:
        n_stocks = {"US": 250, "KR": 150, "TW": 100}.get(market, 250)
    else:
        n_stocks = args.n

    # Validate env vars
    if not os.environ.get("TURSO_DATABASE_URL"):
        logger.error("TURSO_DATABASE_URL not set. Exiting.")
        sys.exit(1)
    if not os.environ.get("TURSO_AUTH_TOKEN"):
        logger.error("TURSO_AUTH_TOKEN not set. Exiting.")
        sys.exit(1)

    # Initialize DB schema
    init_db()

    # Clean stale locks before attempting acquisition
    cleaned = cleanup_stale_locks(max_age_hours=2)
    if cleaned:
        logger.info(f"Cleaned stale locks: {cleaned}")

    # Acquire lock
    if not acquire_collection_lock(market, locked_by="github-actions", ttl_minutes=120):
        logger.error(f"[{market}] Collection already in progress. Exiting.")
        sys.exit(1)

    try:
        logger.info(f"=== Signal Collection Started ({market}, n={n_stocks}) ===")

        p, f, i, pending = collect_market(
            market, n_stocks, args.years, args.lookback,
            workers=args.workers, logger=logger, force=args.force,
            skip_trades=args.skip_trades,
        )

        # Auto-purge old records
        deleted = purge_old_records(days=180)
        if deleted > 0:
            logger.info(f"Purged {deleted} records older than 6 months")

        logger.info(f"=== Collection Complete: {p} processed, "
                     f"{f} failed, {i} inflections ===")

        # Fail loud so a broken run turns the Action RED (→ failure email),
        # instead of silently exiting 0. Covers the total-wipeout case the old
        # `p > 0` guard missed (e.g. Turso unreachable → 0 processed → green).
        code = run_exit_code(market, p, f, pending, logger)
        if code:
            sys.exit(code)

    finally:
        release_collection_lock(market)
        clear_progress(market)


if __name__ == "__main__":
    main()

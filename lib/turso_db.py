"""
turso_db.py  --  Turso (LibSQL) database module for Signal Pro daily signal tracking.
======================================================================================
Uses raw HTTP requests to the Turso HTTP API (Hrana over HTTP) instead of libsql_client
to avoid heavy dependencies (sphinx, aiohttp) that bloat Vercel bundles.
All file-based operations (locks, progress JSON) replaced with DB-backed equivalents.
"""

import os
import sys
import json
import math
import time
import urllib.request
from datetime import date, timedelta, datetime


# ── Connection / HTTP helpers ──────────────────────────────────────────────

_PIPELINE_CHUNK_SIZE = 400  # Turso HTTP API has per-pipeline limits; stay safe


def _turso_url():
    url = os.environ.get("TURSO_DATABASE_URL", "")
    if url.startswith("libsql://"):
        url = "https://" + url[len("libsql://"):]
    elif not url.startswith("https://"):
        url = "https://" + url
    return url.rstrip("/")


def _turso_token():
    return os.environ.get("TURSO_AUTH_TOKEN", "")


def _make_arg(v):
    """Convert a Python value to a Turso HTTP API arg."""
    if v is None:
        return {"type": "null", "value": None}
    if isinstance(v, bool):
        return {"type": "integer", "value": str(int(v))}
    if isinstance(v, int):
        return {"type": "integer", "value": str(v)}
    if isinstance(v, float):
        return {"type": "float", "value": v}
    if isinstance(v, bytes):
        import base64
        return {"type": "blob", "base64": base64.b64encode(v).decode()}
    return {"type": "text", "value": str(v)}


def _parse_value(cell):
    """Convert a Turso result cell to Python value."""
    if cell is None or cell.get("type") == "null":
        return None
    t = cell.get("type", "")
    val = cell.get("value")
    if t == "integer":
        return int(val)
    if t == "float":
        return float(val)
    if t == "text":
        return val
    if t == "blob":
        import base64
        return base64.b64decode(cell.get("base64", ""))
    return val


class TursoResult:
    """Lightweight result wrapper matching the interface expected by _rows_to_dicts."""
    def __init__(self, columns, rows, last_insert_rowid=None, affected_row_count=0):
        self.columns = columns
        self.rows = rows
        self.last_insert_rowid = last_insert_rowid
        self.affected_row_count = affected_row_count


def _execute_pipeline(requests_list):
    """Execute a pipeline of requests against the Turso HTTP API.
    Retries up to 3 times on transient network errors with exponential backoff.
    """
    import socket
    url = _turso_url() + "/v2/pipeline"
    token = _turso_token()

    payload = json.dumps({"requests": requests_list}).encode()
    max_retries = 6  # survive transient multi-minute Turso outages

    for attempt in range(max_retries):
        try:
            req = urllib.request.Request(url, data=payload, method="POST")
            req.add_header("Authorization", f"Bearer {token}")
            req.add_header("Content-Type", "application/json")

            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read())

            return body
        except (urllib.error.URLError, socket.timeout, ConnectionResetError, OSError) as e:
            if attempt == max_retries - 1:
                raise
            wait = min(2 ** attempt, 30)  # 1,2,4,8,16,30s — capped backoff
            time.sleep(wait)

    raise RuntimeError("Unreachable: retry loop exited without return or raise")


def _parse_execute_result(result):
    """Parse a single pipeline result entry into a TursoResult."""
    if result.get("type") == "error":
        err = result.get("error", {})
        raise RuntimeError(f"Turso error: {err.get('message', 'unknown')}")

    res = result["response"]["result"]
    columns = [c["name"] for c in res.get("cols", [])]
    rows = [tuple(_parse_value(cell) for cell in row) for row in res.get("rows", [])]
    last_insert_rowid = res.get("last_insert_rowid")
    affected_row_count = res.get("affected_row_count", 0)

    return TursoResult(columns, rows, last_insert_rowid, affected_row_count)


def execute(sql, args=None):
    """Execute a single SQL statement. Returns TursoResult."""
    stmt = {"sql": sql}
    if args:
        stmt["args"] = [_make_arg(a) for a in args]

    body = _execute_pipeline([
        {"type": "execute", "stmt": stmt},
        {"type": "close"},
    ])

    return _parse_execute_result(body["results"][0])


def _build_pipeline_reqs(chunk):
    """Build pipeline request list from a chunk of (sql, args) tuples."""
    reqs = []
    for sql, args in chunk:
        stmt = {"sql": sql}
        if args:
            stmt["args"] = [_make_arg(a) for a in args]
        reqs.append({"type": "execute", "stmt": stmt})
    reqs.append({"type": "close"})
    return reqs


def execute_batch(statements):
    """Execute multiple SQL statements in one pipeline. Each statement is (sql, args_list).
    Returns list of TursoResult.

    If there are more than _PIPELINE_CHUNK_SIZE statements, splits into multiple
    pipeline calls to stay within Turso HTTP API limits.
    """
    if not statements:
        return []

    all_results = []

    for i in range(0, len(statements), _PIPELINE_CHUNK_SIZE):
        chunk = statements[i : i + _PIPELINE_CHUNK_SIZE]
        body = _execute_pipeline(_build_pipeline_reqs(chunk))

        for r in body["results"]:
            if r.get("type") == "ok" and r.get("response", {}).get("type") == "execute":
                all_results.append(_parse_execute_result(r))
            elif r.get("type") == "error":
                err = r.get("error", {})
                raise RuntimeError(f"Turso batch error: {err.get('message', 'unknown')}")

    return all_results


# ── Helpers ─────────────────────────────────────────────────────────────────

def _sanitize(v):
    """Convert numpy/pandas types to Python-native and NaN/inf to None."""
    if v is None:
        return None
    t = type(v).__name__
    if t in ("int64", "int32", "int16", "int8"):
        return int(v)
    if t in ("float64", "float32", "float16"):
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    if t == "bool_":
        return bool(v)
    if t in ("Timestamp", "datetime64"):
        return str(v)
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def _now_iso():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _rows_to_dicts(rs):
    """Convert TursoResult to list of dicts."""
    if not rs.rows:
        return []
    return [dict(zip(rs.columns, row)) for row in rs.rows]


# ── Schema initialisation ──────────────────────────────────────────────────

def init_db():
    """Create all tables and indexes. Safe to call repeatedly."""
    stmts = [
        # ── 1. daily_snapshots ──
        ("""
            CREATE TABLE IF NOT EXISTS daily_snapshots (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                date            TEXT NOT NULL,
                ticker          TEXT NOT NULL,
                market          TEXT NOT NULL,
                company_name    TEXT,
                signal          TEXT NOT NULL,
                close_price     REAL,
                market_cap      REAL,
                best_strategy   TEXT,
                score           REAL,
                cagr            REAL,
                sharpe          REAL,
                sortino         REAL,
                max_dd          REAL,
                win_rate        REAL,
                current_signal_days  INTEGER,
                current_signal_type  TEXT,
                avg_hold_days        REAL,
                avg_out_days         REAL,
                min_hold_days        INTEGER,
                max_hold_days        INTEGER,
                rsi             REAL,
                adx             REAL,
                pdi             REAL,
                mdi             REAL,
                macd            REAL,
                macd_signal     REAL,
                macd_direction  TEXT,
                ema20           REAL,
                ema50           REAL,
                ema200          REAL,
                ema_state       TEXT,
                obv_above_ema   INTEGER,
                roc21           REAL,
                williams_r      REAL,
                stochrsi_k      REAL,
                stochrsi_d      REAL,
                collected_at    TEXT NOT NULL,
                UNIQUE(date, ticker)
            )
        """, None),
        # ── 2. inflection_events ──
        ("""
            CREATE TABLE IF NOT EXISTS inflection_events (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                date            TEXT NOT NULL,
                ticker          TEXT NOT NULL,
                market          TEXT NOT NULL,
                company_name    TEXT,
                from_signal     TEXT NOT NULL,
                to_signal       TEXT NOT NULL,
                close_price     REAL,
                best_strategy   TEXT,
                score           REAL,
                rsi             REAL,
                adx             REAL,
                macd            REAL,
                collected_at    TEXT NOT NULL,
                UNIQUE(date, ticker, from_signal, to_signal)
            )
        """, None),
        # ── 3. collection_runs ──
        ("""
            CREATE TABLE IF NOT EXISTS collection_runs (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                run_date            TEXT NOT NULL,
                started_at          TEXT NOT NULL,
                finished_at         TEXT,
                market              TEXT NOT NULL,
                tickers_target      INTEGER DEFAULT 0,
                tickers_processed   INTEGER DEFAULT 0,
                tickers_failed      INTEGER DEFAULT 0,
                inflections_found   INTEGER DEFAULT 0,
                duration_secs       REAL,
                status              TEXT DEFAULT 'running'
            )
        """, None),
        # ── 4. failed_tickers ──
        ("""
            CREATE TABLE IF NOT EXISTS failed_tickers (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                run_date        TEXT NOT NULL,
                market          TEXT NOT NULL,
                ticker          TEXT NOT NULL,
                error_message   TEXT,
                retry_count     INTEGER DEFAULT 0,
                retry_success   INTEGER DEFAULT 0,
                created_at      TEXT NOT NULL,
                UNIQUE(run_date, market, ticker)
            )
        """, None),
        # ── 5. audit_results ──
        ("""
            CREATE TABLE IF NOT EXISTS audit_results (
                id                      INTEGER PRIMARY KEY AUTOINCREMENT,
                audit_date              TEXT NOT NULL,
                audit_type              TEXT NOT NULL,
                started_at              TEXT NOT NULL,
                finished_at             TEXT,
                missing_dates_us        TEXT,
                missing_dates_kr        TEXT,
                coverage_pct_us         REAL,
                coverage_pct_kr         REAL,
                stale_locks_found       INTEGER DEFAULT 0,
                stale_locks_cleaned     INTEGER DEFAULT 0,
                failed_tickers_summary  TEXT,
                actions_taken           TEXT,
                status                  TEXT DEFAULT 'running'
            )
        """, None),
        # ── 6. strategy_results ──
        ("""
            CREATE TABLE IF NOT EXISTS strategy_results (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                date            TEXT NOT NULL,
                ticker          TEXT NOT NULL,
                strategy_label  TEXT NOT NULL,
                strategy_rank   INTEGER,
                is_benchmark    INTEGER DEFAULT 0,
                score           REAL,
                cagr            REAL,
                sharpe          REAL,
                sortino         REAL,
                calmar          REAL,
                max_dd          REAL,
                win_rate        REAL,
                n_trades        INTEGER,
                total_ret       REAL,
                profit_factor   REAL,
                expectancy      REAL,
                avg_win         REAL,
                avg_loss        REAL,
                final_equity    REAL,
                UNIQUE(date, ticker, strategy_label)
            )
        """, None),
        # ── 7. trade_log ──
        ("""
            CREATE TABLE IF NOT EXISTS trade_log (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                date            TEXT NOT NULL,
                ticker          TEXT NOT NULL,
                strategy_label  TEXT NOT NULL,
                trade_date      TEXT NOT NULL,
                action          TEXT NOT NULL,
                price           REAL,
                shares          INTEGER,
                pnl             REAL,
                UNIQUE(date, ticker, trade_date, action)
            )
        """, None),
        # ── 8. market_cap_cache ──
        ("""
            CREATE TABLE IF NOT EXISTS market_cap_cache (
                ticker      TEXT NOT NULL,
                market      TEXT NOT NULL,
                market_cap  REAL NOT NULL,
                updated_at  TEXT NOT NULL,
                UNIQUE(ticker)
            )
        """, None),
        # ── 9. collection_locks (replaces file locks) ──
        ("""
            CREATE TABLE IF NOT EXISTS collection_locks (
                market      TEXT PRIMARY KEY,
                locked_at   TEXT,
                locked_by   TEXT,
                expires_at  TEXT
            )
        """, None),
        # ── 10. collection_progress (replaces JSON progress files) ──
        ("""
            CREATE TABLE IF NOT EXISTS collection_progress (
                market          TEXT PRIMARY KEY,
                status          TEXT,
                phase           TEXT,
                total           INTEGER,
                processed       INTEGER,
                failed          INTEGER,
                inflections     INTEGER,
                current_ticker  TEXT,
                current_index   INTEGER,
                elapsed         REAL,
                updated_at      TEXT
            )
        """, None),
        # ── 11. saved_reports (HTML report storage) ──
        ("""
            CREATE TABLE IF NOT EXISTS saved_reports (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                filename     TEXT UNIQUE,
                market       TEXT,
                mode         TEXT,
                report_date  TEXT,
                created_at   TEXT,
                size_bytes   INTEGER,
                report_html  TEXT
            )
        """, None),
        # ── 12. chart_cache (pre-generated chart PNGs) ──
        ("""
            CREATE TABLE IF NOT EXISTS chart_cache (
                ticker      TEXT NOT NULL,
                chart_b64   TEXT NOT NULL,
                created_at  TEXT NOT NULL,
                UNIQUE(ticker)
            )
        """, None),
        # ── 13. enriched_snapshots (screening_v3 / Path G) ──
        # Per-ticker preliminary research enrichment populated by
        # scripts/preliminary_research_enrichment.py during the daily
        # GitHub Actions collect step. Joined with daily_snapshots by
        # /api/signals/daily-digest to produce the morning digest.
        # PRIMARY KEY (ticker, ref_date) makes INSERT OR REPLACE idempotent.
        # `fwd_pe_5y_median` retained per spec but currently mirrors
        # `trailing_pe` (yfinance proxy — see preliminary_research.py header).
        ("""
            CREATE TABLE IF NOT EXISTS enriched_snapshots (
                ticker            TEXT NOT NULL,
                ref_date          TEXT NOT NULL,
                moat              TEXT,
                growth_driver     TEXT,
                fwd_pe            REAL,
                peer_pe_median    REAL,
                fwd_pe_5y_median  REAL,
                pb                REAL,
                fcf_yield         REAL,
                peg               REAL,
                catalysts_json    TEXT,
                confidence_flag   TEXT,
                created_at        TEXT NOT NULL,
                PRIMARY KEY (ticker, ref_date)
            )
        """, None),
        # ── v2 shadow emission (signal-pro-program narrowed Phase 3,
        #    2026-06-12; see INVESTMENTS/specs/signal-pro-program/) ──
        # One row per detected flip with the v2 emission decision. Written
        # by scripts/shadow_emit.py AFTER collection (failure-isolated).
        # status: passthrough (no persistence rule for market) | pending
        # (confirmation window not elapsed) | confirmed (survived N closes,
        # emission at emission_date) | suppressed (reversed in window).
        ("""
            CREATE TABLE IF NOT EXISTS shadow_inflections (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                flip_date      TEXT NOT NULL,
                ticker         TEXT NOT NULL,
                market         TEXT NOT NULL,
                from_signal    TEXT,
                to_signal      TEXT,
                status         TEXT NOT NULL,
                emission_date  TEXT,
                confirm_n      INTEGER DEFAULT 0,
                rs_20d         REAL,
                created_at     TEXT NOT NULL,
                UNIQUE(flip_date, ticker, from_signal, to_signal)
            )
        """, None),
        # ── composite-confidence model (specs 10, 2026-06-13): per-(market,
        #    family) trailing hit + RS-sign deltas, written weekly, read by
        #    the dashboard to compute a per-flip Confidence (vs the old flat
        #    market-only number, which was anti-predictive per-flip). One JSON
        #    payload row per (audit_date, market). ──
        ("""
            CREATE TABLE IF NOT EXISTS signal_confidence (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                audit_date   TEXT NOT NULL,
                market       TEXT NOT NULL,
                market_base  REAL,
                n_buy        INTEGER,
                family_json  TEXT,
                strategy_json TEXT,
                return_json  TEXT,
                rs_hi_hit    REAL,
                rs_lo_hit    REAL,
                created_at   TEXT NOT NULL,
                UNIQUE(audit_date, market)
            )
        """, None),
        # ── weekly signal-performance audit (Phase 5 monitor; written by
        #    scripts/weekly_audit.py; read by the digest for the trailing
        #    hit-rate confidence line + B12 regime exception) ──
        ("""
            CREATE TABLE IF NOT EXISTS signal_audit (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                audit_date       TEXT NOT NULL,
                market           TEXT NOT NULL,
                window_days      INTEGER,
                n_buy            INTEGER,
                buy_hit_10d      REAL,
                buy_rel_hit_10d  REAL,
                buy_rel_mean_10d REAL,
                n_sell           INTEGER,
                sell_saved_10d   REAL,
                whipsaw_3d       REAL,
                regime           TEXT,
                created_at       TEXT NOT NULL,
                UNIQUE(audit_date, market)
            )
        """, None),
        # ── Stage 1 cross-sectional panel scores (research/harness/panel.py,
        #    lib/xfactor.py). One row per (date, ticker) carrying the three
        #    factor legs plus the equal-weight composite and its decile.
        #    Written by scripts/xsection_score.py AFTER collection, failure-
        #    isolated exactly like shadow_emit.py — it must never be able to
        #    affect collection or the existing digest. Read as DISPLAYED
        #    METADATA / a separate digest section, never as a gate: RS-as-a-gate
        #    already failed OOS (see lib/selection.py). ──
        ("""
            CREATE TABLE IF NOT EXISTS xsection_scores (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                date        TEXT NOT NULL,
                ticker      TEXT NOT NULL,
                market      TEXT NOT NULL,
                f1          REAL,
                f2          REAL,
                f3          REAL,
                beta        REAL,
                dv60        REAL,
                xs_score    REAL,
                xs_pct      REAL,
                xs_decile   INTEGER,
                n_panel     INTEGER,
                created_at  TEXT NOT NULL,
                UNIQUE(date, ticker)
            )
        """, None),
        # ── Raw daily bars (weekly technical screen, step 9) ──
        #    Open/High/Low/Volume existed nowhere queryable — daily_snapshots
        #    keeps close_price only — and every collection fetched them and
        #    threw them away. This table keeps the last bar per name at
        #    collection time. INSERT OR IGNORE only: a bar, once written, is
        #    never revised, so the table is point-in-time and live-vs-backtest
        #    parity can be measured rather than erased. NOT in purge_old_records.
        ("""
            CREATE TABLE IF NOT EXISTS daily_bars (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                date        TEXT NOT NULL,
                ticker      TEXT NOT NULL,
                market      TEXT NOT NULL,
                open        REAL,
                high        REAL,
                low         REAL,
                close       REAL,
                volume      REAL,
                created_at  TEXT NOT NULL,
                UNIQUE(date, ticker)
            )
        """, None),
        # ── KR alt-data (monthly KR book, research/results/monthly_kr_prereg.md) ──
        #    Daily KRX cross-sections via pykrx: OHLCV with KRX's own daily
        #    change, investor net-buy, market cap + shares, and KRX-stamped
        #    fundamentals. All INSERT OR IGNORE (point-in-time, never revised),
        #    none in purge_old_records. Tickers are bare 6-digit KRX codes.
        ("""
            CREATE TABLE IF NOT EXISTS kr_ohlcv (
                id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, ticker TEXT NOT NULL,
                board TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
                value_krw REAL, chg_pct REAL, created_at TEXT NOT NULL, UNIQUE(date, ticker))
        """, None),
        ("""
            CREATE TABLE IF NOT EXISTS kr_flows (
                id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, ticker TEXT NOT NULL,
                board TEXT, foreign_net REAL, inst_net REAL, pension_net REAL, indiv_net REAL,
                other_corp_net REAL, created_at TEXT NOT NULL, UNIQUE(date, ticker))
        """, None),
        ("""
            CREATE TABLE IF NOT EXISTS kr_mcap (
                id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, ticker TEXT NOT NULL,
                board TEXT, close REAL, mcap REAL, volume REAL, value_krw REAL, shares REAL,
                created_at TEXT NOT NULL, UNIQUE(date, ticker))
        """, None),
        ("""
            CREATE TABLE IF NOT EXISTS kr_fundamentals_daily (
                id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, ticker TEXT NOT NULL,
                board TEXT, bps REAL, per REAL, pbr REAL, eps REAL, div REAL, dps REAL,
                created_at TEXT NOT NULL, UNIQUE(date, ticker))
        """, None),
        ("""
            CREATE TABLE IF NOT EXISTS kr_universe_pit (
                id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, ticker TEXT NOT NULL,
                board TEXT, in_kospi200 INTEGER, in_kosdaq150 INTEGER, mcap_rank INTEGER,
                created_at TEXT NOT NULL, UNIQUE(date, ticker))
        """, None),
        ("""
            CREATE TABLE IF NOT EXISTS kr_ingest_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, family TEXT NOT NULL,
                board TEXT NOT NULL, n_rows INTEGER, status TEXT, note TEXT,
                created_at TEXT NOT NULL, UNIQUE(date, family, board))
        """, None),
        # ── trend_states: v3 technical display (lib/trend_state.py; display only) ──
        ("""
            CREATE TABLE IF NOT EXISTS trend_states (
                date TEXT NOT NULL, ticker TEXT NOT NULL, market TEXT NOT NULL,
                close REAL, sma20 REAL, sma50 REAL, sma120 REAL, sma200 REAL,
                above120 INTEGER, align TEXT, state TEXT, state_since TEXT,
                align_since TEXT, above120_since TEXT, dist120 REAL, gap20_120 REAL,
                mom12_1 REAL, above200 INTEGER, align50_200 TEXT, collected_at TEXT,
                state_sessions INTEGER, align_sessions INTEGER,
                PRIMARY KEY (date, ticker))
        """, None),
        ("CREATE INDEX IF NOT EXISTS idx_trend_market_date ON trend_states(market, date)", None),
        # ── Indexes ──
        ("CREATE INDEX IF NOT EXISTS idx_kr_ohlcv_tk ON kr_ohlcv(ticker, date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_kr_flows_tk ON kr_flows(ticker, date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_kr_mcap_tk ON kr_mcap(ticker, date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_kr_fund_tk ON kr_fundamentals_daily(ticker, date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_kr_uni_date ON kr_universe_pit(date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_bars_market_date ON daily_bars(market, date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_xs_market_date ON xsection_scores(market, date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_snap_market_date ON daily_snapshots(market, date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_snap_ticker ON daily_snapshots(ticker)", None),
        ("CREATE INDEX IF NOT EXISTS idx_snap_signal_date ON daily_snapshots(signal, date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_infl_market_date ON inflection_events(market, date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_infl_ticker ON inflection_events(ticker)", None),
        ("CREATE INDEX IF NOT EXISTS idx_failed_date_market ON failed_tickers(run_date, market)", None),
        ("CREATE INDEX IF NOT EXISTS idx_audit_date ON audit_results(audit_date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_strat_date_ticker ON strategy_results(date, ticker)", None),
        ("CREATE INDEX IF NOT EXISTS idx_strat_ticker ON strategy_results(ticker)", None),
        ("CREATE INDEX IF NOT EXISTS idx_trade_date_ticker ON trade_log(date, ticker)", None),
        ("CREATE INDEX IF NOT EXISTS idx_trade_ticker ON trade_log(ticker)", None),
        ("CREATE INDEX IF NOT EXISTS idx_mcap_market ON market_cap_cache(market)", None),
        # Added: optimize date-only queries, collected_at lookups, inflection counts
        ("CREATE INDEX IF NOT EXISTS idx_snap_date ON daily_snapshots(date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_snap_collected ON daily_snapshots(market, collected_at)", None),
        ("CREATE INDEX IF NOT EXISTS idx_infl_date ON inflection_events(date)", None),
        # screening_v3: index for the daily-digest endpoint join (ref_date filter)
        ("CREATE INDEX IF NOT EXISTS idx_enriched_ref_date ON enriched_snapshots(ref_date)", None),
        # v2 shadow + weekly audit lookups
        ("CREATE INDEX IF NOT EXISTS idx_shadow_market_date ON shadow_inflections(market, flip_date)", None),
        ("CREATE INDEX IF NOT EXISTS idx_sigaudit_market_date ON signal_audit(market, audit_date)", None),
    ]
    execute_batch(stmts)

    # Additive column migrations (idempotent — each ALTER errors harmlessly if
    # the column already exists; we ignore that). For tables that predate a
    # new column, e.g. signal_confidence gaining strategy_json (specs 10
    # hierarchical strategy→family→market shrinkage).
    for _alter in [
        "ALTER TABLE signal_confidence ADD COLUMN strategy_json TEXT",
        "ALTER TABLE signal_confidence ADD COLUMN return_json TEXT",
        # Stage 0 engine cutover. score/strategy metrics change meaning the day
        # the v2 engine goes live (drawdown penalty un-inverted, CAGR clipped,
        # 1-bar execution lag, per-market costs). Without a version stamp the
        # trailing-90d confidence model in signal_confidence silently blends two
        # different engines and its hit rates become uninterpretable. Defaults
        # to 'v1' so every existing row keeps its correct provenance.
        "ALTER TABLE daily_snapshots ADD COLUMN engine_version TEXT DEFAULT 'v1'",
        "ALTER TABLE strategy_results ADD COLUMN engine_version TEXT DEFAULT 'v1'",
        # A flip carries the engine's best_strategy and score, so it changes
        # meaning at the cutover exactly as a snapshot does. The model portfolio
        # reads this table, and Phase 1 must not blend two bases.
        "ALTER TABLE inflection_events ADD COLUMN engine_version TEXT DEFAULT 'v1'",
    ]:
        try:
            execute(_alter)
        except Exception as _e:
            # Expected: "duplicate column name" when the column already exists
            # (idempotent). Anything else (auth, network, quota) must NOT be
            # silently swallowed — log it so a real DB failure is visible.
            if "duplicate column" not in str(_e).lower():
                print(f"[turso] unexpected ALTER error ({_alter}): {_e}", file=sys.stderr)


# ── Stage 1 cross-sectional panel scores ────────────────────────────────────

def upsert_xsection_scores(rows):
    """INSERT OR REPLACE panel scores for one (market, date) cross-section.

    Rows are dicts with: date, ticker, market, f1, f2, f3, beta, dv60,
    xs_score, xs_pct, xs_decile, n_panel.
    """
    if not rows:
        return
    sql = ("INSERT OR REPLACE INTO xsection_scores "
           "(date, ticker, market, f1, f2, f3, beta, dv60, xs_score, xs_pct, "
           "xs_decile, n_panel, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)")
    now = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    stmts = []
    for r in rows:
        stmts.append((sql, [
            r.get("date"), r.get("ticker"), r.get("market"),
            r.get("f1"), r.get("f2"), r.get("f3"), r.get("beta"), r.get("dv60"),
            r.get("xs_score"), r.get("xs_pct"), r.get("xs_decile"),
            r.get("n_panel"), now,
        ]))
    execute_batch(stmts)


BAR_COLS = ("date", "ticker", "market", "open", "high", "low", "close", "volume")


def daily_bar_statements(rows, now=None):
    """Build the INSERT OR IGNORE statements for daily_bars.

    Separated from the DB call so the contract is testable without Turso:
    the SQL must be INSERT OR IGNORE (never REPLACE), and the column order is
    BAR_COLS + created_at. A row missing `date` or `ticker` is skipped, and a
    row whose open/close is None is skipped too — a bar with no price is not
    a bar, and writing it would poison the point-in-time record forever.
    """
    now = now or datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    sql = ("INSERT OR IGNORE INTO daily_bars "
           "(date, ticker, market, open, high, low, close, volume, created_at) "
           "VALUES (?,?,?,?,?,?,?,?,?)")
    out = []
    for r in rows or []:
        if not r.get("date") or not r.get("ticker"):
            continue
        if r.get("open") is None or r.get("close") is None:
            continue
        out.append((sql, [r.get(c) for c in BAR_COLS] + [now]))
    return out


def upsert_daily_bars(rows):
    """Persist raw bars. INSERT OR IGNORE by design — see daily_bar_statements."""
    stmts = daily_bar_statements(rows)
    if stmts:
        execute_batch(stmts)
    return len(stmts)


def query_daily_bars(market=None, date_str=None, ticker=None, limit=2000):
    """Raw bars, newest first. Reader for the screen scorecard / parity check."""
    sql = "SELECT * FROM daily_bars"
    clauses, args = [], []
    if market and market.upper() != "ALL":
        clauses.append("market = ?"); args.append(market.upper())
    if date_str:
        clauses.append("date = ?"); args.append(date_str)
    if ticker:
        clauses.append("ticker = ?"); args.append(ticker)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY date DESC, ticker ASC LIMIT ?"
    args.append(int(limit))
    return _rows_to_dicts(execute(sql, args))


KR_TABLES = {
    "ohlcv": ("kr_ohlcv", ("open", "high", "low", "close", "volume", "value_krw", "chg_pct"), ("open", "close")),
    "flows": ("kr_flows", ("foreign_net", "inst_net", "pension_net", "indiv_net", "other_corp_net"), ("foreign_net",)),
    "mcap": ("kr_mcap", ("close", "mcap", "volume", "value_krw", "shares"), ("mcap",)),
    "fund": ("kr_fundamentals_daily", ("bps", "per", "pbr", "eps", "div", "dps"), ("bps",)),
    "universe": ("kr_universe_pit", ("in_kospi200", "in_kosdaq150", "mcap_rank"), ()),
}


def kr_statements(family, rows, now=None):
    """INSERT OR IGNORE statements for one KR family. Testable without Turso.

    Same contract as daily_bar_statements: never REPLACE; a row missing
    date/ticker, or missing every one of the family's key values, is skipped.
    """
    table, cols, keys = KR_TABLES[family]
    now = now or datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    sql = (f"INSERT OR IGNORE INTO {table} (date, ticker, board, {', '.join(cols)}, created_at) "
           f"VALUES ({', '.join('?' * (len(cols) + 4))})")
    out = []
    for r in rows or []:
        if not r.get("date") or not r.get("ticker"):
            continue
        if keys and all(r.get(k) is None for k in keys):
            continue
        out.append((sql, [r.get("date"), str(r.get("ticker")).zfill(6), r.get("board")]
                    + [r.get(c) for c in cols] + [now]))
    return out


def upsert_kr(family, rows):
    stmts = kr_statements(family, rows)
    if stmts:
        execute_batch(stmts)
    return len(stmts)


def log_kr_ingest(date_str, family, board, n_rows, status, note=""):
    execute("INSERT OR REPLACE INTO kr_ingest_log (date, family, board, n_rows, status, note, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            [date_str, family, board, int(n_rows), status, (note or "")[:300],
             datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")])


def query_kr(family, start=None, end=None, tickers=None, limit=500000):
    table = KR_TABLES[family][0]
    sql, clauses, args = f"SELECT * FROM {table}", [], []
    if start:
        clauses.append("date >= ?"); args.append(start)
    if end:
        clauses.append("date <= ?"); args.append(end)
    if tickers:
        tk = [str(t).zfill(6) for t in tickers][:900]
        clauses.append(f"ticker IN ({','.join('?' * len(tk))})"); args += tk
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY date, ticker LIMIT ?"
    args.append(int(limit))
    return _rows_to_dicts(execute(sql, args))


def query_xsection_scores(market=None, date_str=None, min_decile=None, limit=500):
    """Panel scores, newest first. Used by the digest's cross-sectional section."""
    sql = "SELECT * FROM xsection_scores"
    clauses, args = [], []
    if market and market.upper() != "ALL":
        clauses.append("market = ?")
        args.append(market.upper())
    if date_str:
        clauses.append("date = ?")
        args.append(date_str)
    if min_decile is not None:
        clauses.append("xs_decile >= ?")
        args.append(int(min_decile))
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY date DESC, xs_pct DESC LIMIT ?"
    args.append(int(limit))
    return _rows_to_dicts(execute(sql, args))


# ── v2 shadow / weekly-audit helpers (narrowed Phase 3, 2026-06-12) ─────────

def upsert_shadow_inflections(rows):
    """INSERT OR REPLACE shadow emission decisions (status may evolve
    pending → confirmed/suppressed across daily runs)."""
    if not rows:
        return
    sql = ("INSERT OR REPLACE INTO shadow_inflections "
           "(flip_date, ticker, market, from_signal, to_signal, status, "
           "emission_date, confirm_n, rs_20d, created_at) "
           "VALUES (?,?,?,?,?,?,?,?,?,?)")
    stmts = []
    now = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    for r in rows:
        stmts.append((sql, [
            _sanitize(r["flip_date"]), _sanitize(r["ticker"]),
            _sanitize(r["market"]), _sanitize(r.get("from_signal")),
            _sanitize(r.get("to_signal")), _sanitize(r["status"]),
            _sanitize(r.get("emission_date")),
            _sanitize(r.get("confirm_n", 0)), _sanitize(r.get("rs_20d")), now,
        ]))
    execute_batch(stmts)


def insert_signal_audit(row):
    """One trailing-window performance row per (audit_date, market)."""
    sql = ("INSERT OR REPLACE INTO signal_audit "
           "(audit_date, market, window_days, n_buy, buy_hit_10d, "
           "buy_rel_hit_10d, buy_rel_mean_10d, n_sell, sell_saved_10d, "
           "whipsaw_3d, regime, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)")
    execute(sql, [
        _sanitize(row["audit_date"]), _sanitize(row["market"]),
        _sanitize(row.get("window_days")), _sanitize(row.get("n_buy")),
        _sanitize(row.get("buy_hit_10d")), _sanitize(row.get("buy_rel_hit_10d")),
        _sanitize(row.get("buy_rel_mean_10d")), _sanitize(row.get("n_sell")),
        _sanitize(row.get("sell_saved_10d")), _sanitize(row.get("whipsaw_3d")),
        _sanitize(row.get("regime")),
        datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
    ])


def insert_signal_confidence(row):
    """One composite-confidence-model row per (audit_date, market)."""
    sql = ("INSERT OR REPLACE INTO signal_confidence "
           "(audit_date, market, market_base, n_buy, family_json, "
           "strategy_json, return_json, rs_hi_hit, rs_lo_hit, created_at) "
           "VALUES (?,?,?,?,?,?,?,?,?,?)")
    execute(sql, [
        _sanitize(row["audit_date"]), _sanitize(row["market"]),
        _sanitize(row.get("market_base")), _sanitize(row.get("n_buy")),
        _sanitize(row.get("family_json")), _sanitize(row.get("strategy_json")),
        _sanitize(row.get("return_json")),
        _sanitize(row.get("rs_hi_hit")), _sanitize(row.get("rs_lo_hit")),
        datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
    ])


def query_latest_signal_confidence(market):
    """Most recent composite-confidence model for a market, or None. Resilient
    to the table / newer columns (strategy_json, return_json) not existing yet —
    tries the newest schema first and degrades on missing-column errors, so the
    dashboard always gets a dict (missing fields → None) or None if no row."""
    attempts = [
        ("SELECT market_base, n_buy, family_json, strategy_json, return_json, "
         "rs_hi_hit, rs_lo_hit FROM signal_confidence WHERE market = ? "
         "ORDER BY audit_date DESC LIMIT 1",
         ("market_base", "n_buy", "family_json", "strategy_json", "return_json",
          "rs_hi_hit", "rs_lo_hit")),
        ("SELECT market_base, n_buy, family_json, strategy_json, "
         "rs_hi_hit, rs_lo_hit FROM signal_confidence WHERE market = ? "
         "ORDER BY audit_date DESC LIMIT 1",
         ("market_base", "n_buy", "family_json", "strategy_json",
          "rs_hi_hit", "rs_lo_hit")),
        ("SELECT market_base, n_buy, family_json, rs_hi_hit, rs_lo_hit "
         "FROM signal_confidence WHERE market = ? "
         "ORDER BY audit_date DESC LIMIT 1",
         ("market_base", "n_buy", "family_json", "rs_hi_hit", "rs_lo_hit")),
    ]
    for sql, cols in attempts:
        try:
            r = execute(sql, [market])
        except Exception:
            continue  # a newer column is absent — try the older shape
        if not r.rows:
            return None
        d = dict(zip(cols, r.rows[0]))
        return {"market_base": d.get("market_base"), "n_buy": d.get("n_buy"),
                "family_json": d.get("family_json"),
                "strategy_json": d.get("strategy_json"),
                "return_json": d.get("return_json"),
                "rs_hi_hit": d.get("rs_hi_hit"), "rs_lo_hit": d.get("rs_lo_hit")}
    return None


def query_latest_signal_audit(market):
    """Most recent signal_audit row for a market as a dict, or None."""
    r = execute(
        "SELECT audit_date, market, window_days, n_buy, buy_hit_10d, "
        "buy_rel_hit_10d, buy_rel_mean_10d, n_sell, sell_saved_10d, "
        "whipsaw_3d, regime FROM signal_audit WHERE market = ? "
        "ORDER BY audit_date DESC LIMIT 1", [market])
    if not r.rows:
        return None
    cols = ["audit_date", "market", "window_days", "n_buy", "buy_hit_10d",
            "buy_rel_hit_10d", "buy_rel_mean_10d", "n_sell",
            "sell_saved_10d", "whipsaw_3d", "regime"]
    return dict(zip(cols, r.rows[0]))


def query_shadow_rs(ref_date, market):
    """{ticker: rs_20d} for flips on ref_date (digest metadata join)."""
    r = execute(
        "SELECT ticker, rs_20d FROM shadow_inflections "
        "WHERE market = ? AND flip_date = ? AND rs_20d IS NOT NULL",
        [market, ref_date])
    return {row[0]: row[1] for row in r.rows}


def query_recent_reversed_flips(market, ref_date, lookback_days=9, limit=12):
    """Recent flips that ALREADY reversed within ~3 trading days, as of
    ref_date — the validated B3 persistence verdict surfaced for human use
    (signal-pro-program, 2026-06-13). Pure self-join on inflection_events:

      - a flip (a) is "reversed" if the same ticker produced an opposite-
        direction flip (b) within 5 calendar days (~3 trading sessions),
      - and that reversal already happened ON OR BEFORE ref_date — so this
        uses NO future information (a flip whose window hasn't matured, or
        that reverses after ref_date, simply isn't flagged).

    Returns recent originating flips in [ref_date-lookback, ref_date] that
    have since whipsawed — i.e. lines a human should DEPRIORITIZE for
    Stage 2-4 research. Display-only; changes nothing about emission.
    """
    r = execute(
        "SELECT a.date, a.ticker, a.company_name, a.from_signal, a.to_signal, "
        "       MIN(b.date) AS reversal_date "
        "FROM inflection_events a "
        "JOIN inflection_events b "
        "  ON a.ticker = b.ticker AND a.market = b.market "
        " AND b.date > a.date AND b.to_signal <> a.to_signal "
        " AND julianday(b.date) - julianday(a.date) <= 5 "
        "WHERE a.market = ? "
        "  AND a.date >= date(?, '-' || ? || ' days') AND a.date <= ? "
        "  AND b.date <= ? "
        "GROUP BY a.date, a.ticker "
        "ORDER BY a.date DESC LIMIT ?",
        [market, ref_date, int(lookback_days), ref_date, ref_date, int(limit)])
    cols = ["flip_date", "ticker", "company_name", "from_signal",
            "to_signal", "reversal_date"]
    return [dict(zip(cols, row)) for row in r.rows]


# ── Statement builders (for deferred batch execution) ────────────────────

_SNAP_COLS = ("date, ticker, market, company_name, signal, close_price, market_cap, "
              "best_strategy, score, cagr, sharpe, sortino, max_dd, win_rate, "
              "current_signal_days, current_signal_type, "
              "avg_hold_days, avg_out_days, min_hold_days, max_hold_days, "
              "rsi, adx, pdi, mdi, macd, macd_signal, macd_direction, "
              "ema20, ema50, ema200, ema_state, "
              "obv_above_ema, roc21, williams_r, stochrsi_k, stochrsi_d, "
              "collected_at, engine_version")
_SNAP_ONE = "(?,?,?,?,?,?,?, ?,?,?,?,?,?,?, ?,?, ?,?,?,?, ?,?,?,?,?,?,?, ?,?,?,?, ?,?,?,?,?, ?,?)"

def _snapshot_args(data):
    """Return flat list of args for one snapshot row."""
    return [
        _sanitize(data["date"]), _sanitize(data["ticker"]), _sanitize(data["market"]),
        _sanitize(data.get("company_name")),
        _sanitize(data["signal"]), _sanitize(data.get("close_price")),
        _sanitize(data.get("market_cap")),
        _sanitize(data.get("best_strategy")), _sanitize(data.get("score")),
        _sanitize(data.get("cagr")), _sanitize(data.get("sharpe")),
        _sanitize(data.get("sortino")), _sanitize(data.get("max_dd")),
        _sanitize(data.get("win_rate")),
        _sanitize(data.get("current_signal_days")), _sanitize(data.get("current_signal_type")),
        _sanitize(data.get("avg_hold_days")), _sanitize(data.get("avg_out_days")),
        _sanitize(data.get("min_hold_days")), _sanitize(data.get("max_hold_days")),
        _sanitize(data.get("rsi")), _sanitize(data.get("adx")),
        _sanitize(data.get("pdi")), _sanitize(data.get("mdi")),
        _sanitize(data.get("macd")), _sanitize(data.get("macd_signal")),
        _sanitize(data.get("macd_direction")),
        _sanitize(data.get("ema20")), _sanitize(data.get("ema50")),
        _sanitize(data.get("ema200")), _sanitize(data.get("ema_state")),
        1 if data.get("obv_above_ema") else (0 if data.get("obv_above_ema") is not None else None),
        _sanitize(data.get("roc21")), _sanitize(data.get("williams_r")),
        _sanitize(data.get("stochrsi_k")), _sanitize(data.get("stochrsi_d")),
        _sanitize(data.get("collected_at", _now_iso())),
        # NULL, not "v1", when the writer does not say: the column's DEFAULT
        # 'v1' is right for rows written before the 2026-09-23 cutover, and a
        # silent "v1" on a v2 row would be worse than an honest unknown.
        _sanitize(data.get("engine_version")),
    ]


def build_snapshot_stmt(data):
    """Return (sql, args) tuple for a single snapshot INSERT OR REPLACE."""
    sql = f"INSERT OR REPLACE INTO daily_snapshots ({_SNAP_COLS}) VALUES {_SNAP_ONE}"
    return (sql, _snapshot_args(data))


def build_snapshot_multi(data_list):
    """Return list of (sql, args) multi-row snapshot INSERTs.

    Batches up to 25 snapshots per statement (37 cols × 25 = 925 params < 999).
    """
    _BATCH = 25
    stmts = []
    for i in range(0, len(data_list), _BATCH):
        chunk = data_list[i : i + _BATCH]
        all_args = []
        for d in chunk:
            all_args.extend(_snapshot_args(d))
        values = ",".join([_SNAP_ONE] * len(chunk))
        sql = f"INSERT OR REPLACE INTO daily_snapshots ({_SNAP_COLS}) VALUES {values}"
        stmts.append((sql, all_args))
    return stmts


TREND_COLS = ("date", "ticker", "market", "close", "sma20", "sma50", "sma120", "sma200",
              "above120", "align", "state", "state_since", "align_since", "above120_since",
              "dist120", "gap20_120", "mom12_1", "above200", "align50_200", "collected_at",
              "state_sessions", "align_sessions")


def build_trend_multi(rows):
    """Multi-row INSERT OR REPLACE for trend_states (22 cols x 40 = 880 params < 999)."""
    stmts, B = [], 40
    one = "(" + ",".join("?" * len(TREND_COLS)) + ")"
    for i in range(0, len(rows), B):
        chunk = rows[i:i + B]
        args = []
        for r in chunk:
            args.extend(_sanitize(r.get(c, _now_iso() if c == "collected_at" else None)) for c in TREND_COLS)
        stmts.append((f"INSERT OR REPLACE INTO trend_states ({', '.join(TREND_COLS)}) VALUES "
                      + ",".join([one] * len(chunk)), args))
    return stmts


_INFL_COLS = ("date, ticker, market, company_name, from_signal, to_signal, "
              "close_price, best_strategy, score, rsi, adx, macd, collected_at, "
              "engine_version")
_INFL_ONE = "(?,?,?,?,?,?, ?,?,?,?,?,?,?,?)"


def _inflection_args(data):
    """Return flat list of args for one inflection row."""
    return [
        _sanitize(data["date"]), _sanitize(data["ticker"]), _sanitize(data["market"]),
        _sanitize(data.get("company_name")),
        _sanitize(data["from_signal"]), _sanitize(data["to_signal"]),
        _sanitize(data.get("close_price")), _sanitize(data.get("best_strategy")),
        _sanitize(data.get("score")),
        _sanitize(data.get("rsi")), _sanitize(data.get("adx")),
        _sanitize(data.get("macd")),
        _sanitize(data.get("collected_at", _now_iso())),
        # NULL when the writer does not state it, for the same reason snapshots
        # do: an unstated version is honest, a claimed 'v1' on a v2 row is not.
        _sanitize(data.get("engine_version")),
    ]


def build_inflection_stmt(data):
    """Return (sql, args) tuple for a single inflection INSERT OR IGNORE."""
    sql = f"INSERT OR IGNORE INTO inflection_events ({_INFL_COLS}) VALUES {_INFL_ONE}"
    return (sql, _inflection_args(data))


def build_inflection_multi(data_list):
    """Return list of (sql, args) multi-row inflection INSERTs.

    Batches up to 70 inflections per statement (13 cols × 70 = 910 params < 999).
    """
    if not data_list:
        return []
    _BATCH = 70
    stmts = []
    for i in range(0, len(data_list), _BATCH):
        chunk = data_list[i : i + _BATCH]
        all_args = []
        for d in chunk:
            all_args.extend(_inflection_args(d))
        values = ",".join([_INFL_ONE] * len(chunk))
        sql = f"INSERT OR IGNORE INTO inflection_events ({_INFL_COLS}) VALUES {values}"
        stmts.append((sql, all_args))
    return stmts


def build_strategy_stmts(date_str, ticker, strategy_rows, bh_row, engine_version=None):
    """Return a single (sql, args) multi-row INSERT for all strategies of one ticker.

    Packs 12 strategies + 1 Buy&Hold benchmark into one statement (13 value-tuples,
    20 columns × 13 = 260 bind params, well under SQLite's 999 limit).

    engine_version tags the rows with the semantics that produced them; None
    leaves it NULL rather than claiming a version the caller did not state.
    """
    _COLS = ("date, ticker, strategy_label, strategy_rank, is_benchmark, "
             "score, cagr, sharpe, sortino, calmar, max_dd, "
             "win_rate, n_trades, total_ret, profit_factor, expectancy, "
             "avg_win, avg_loss, final_equity, engine_version")
    _ONE = "(?,?,?,?,?, ?,?,?,?,?,?, ?,?,?,?,?, ?,?,?,?)"

    all_args = []
    row_count = 0
    for r in strategy_rows:
        pf = r.get("profit_factor")
        if isinstance(pf, float) and (math.isinf(pf) or math.isnan(pf)):
            pf = None
        all_args.extend([
            _sanitize(date_str), _sanitize(ticker), _sanitize(r["strategy_label"]),
            _sanitize(r.get("strategy_rank")), 0,
            _sanitize(r.get("score")), _sanitize(r.get("cagr")),
            _sanitize(r.get("sharpe")),
            _sanitize(r.get("sortino")), _sanitize(r.get("calmar")),
            _sanitize(r.get("max_dd")),
            _sanitize(r.get("win_rate")), _sanitize(r.get("n_trades")),
            _sanitize(r.get("total_ret")),
            _sanitize(pf), _sanitize(r.get("expectancy")),
            _sanitize(r.get("avg_win")), _sanitize(r.get("avg_loss")),
            _sanitize(r.get("final_equity")), _sanitize(engine_version),
        ])
        row_count += 1
    if bh_row:
        all_args.extend([
            _sanitize(date_str), _sanitize(ticker), "Buy & Hold", None, 1,
            None, _sanitize(bh_row.get("cagr")),
            _sanitize(bh_row.get("sharpe")),
            _sanitize(bh_row.get("sortino")), _sanitize(bh_row.get("calmar")),
            _sanitize(bh_row.get("max_dd")),
            None, _sanitize(bh_row.get("n_trades", 1)),
            _sanitize(bh_row.get("total_ret")),
            None, None, None, None,
            _sanitize(bh_row.get("final_equity")), _sanitize(engine_version),
        ])
        row_count += 1
    if row_count == 0:
        return []
    values_clause = ",".join([_ONE] * row_count)
    sql = f"INSERT OR REPLACE INTO strategy_results ({_COLS}) VALUES {values_clause}"
    return [(sql, all_args)]


def build_trade_stmts(date_str, ticker, strategy_label, trades):
    """Return list of (sql, args) tuples for trade log."""
    if not trades:
        return []
    sql = """
        INSERT OR REPLACE INTO trade_log
        (date, ticker, strategy_label, trade_date, action, price, shares, pnl)
        VALUES (?,?,?,?,?,?,?,?)
    """
    return [
        (sql, [
            _sanitize(date_str), _sanitize(ticker), _sanitize(strategy_label),
            _sanitize(t["trade_date"]), _sanitize(t["action"]),
            _sanitize(t.get("price")), _sanitize(t.get("shares")),
            _sanitize(t.get("pnl")),
        ])
        for t in trades
    ]


def insert_collection_run(market, tickers_target):
    """Record the start of a collection run. Returns the row id."""
    rs = execute("""
        INSERT INTO collection_runs (run_date, started_at, market, tickers_target, status)
        VALUES (?, ?, ?, ?, 'running')
    """, [date.today().strftime("%Y-%m-%d"), _now_iso(), market, tickers_target])
    return rs.last_insert_rowid


def update_collection_run(run_id, processed, failed, inflections, duration,
                          status="completed"):
    """Update a collection run with final stats."""
    execute("""
        UPDATE collection_runs
        SET finished_at=?, tickers_processed=?, tickers_failed=?,
            inflections_found=?, duration_secs=?, status=?
        WHERE id=?
    """, [_now_iso(), processed, failed, inflections, duration, status, run_id])


# ── Queries ─────────────────────────────────────────────────────────────────

def query_snapshots(market="ALL", start_date=None, end_date=None, signal=None):
    """Query daily snapshots with filters. Returns list of dicts."""
    if not start_date:
        start_date = (date.today() - timedelta(days=14)).strftime("%Y-%m-%d")
    if not end_date:
        end_date = date.today().strftime("%Y-%m-%d")

    sql = "SELECT * FROM daily_snapshots WHERE date BETWEEN ? AND ?"
    params = [start_date, end_date]

    if market and market.upper() != "ALL":
        sql += " AND market = ?"
        params.append(market.upper())

    if signal:
        sql += " AND signal = ?"
        params.append(signal.upper())

    sql += " ORDER BY date DESC, score DESC"

    rs = execute(sql, params)
    return _rows_to_dicts(rs)


def query_inflections(market="ALL", start_date=None, end_date=None, direction=None):
    """Query inflection events with filters."""
    if not start_date:
        start_date = (date.today() - timedelta(days=14)).strftime("%Y-%m-%d")
    if not end_date:
        end_date = date.today().strftime("%Y-%m-%d")

    sql = "SELECT * FROM inflection_events WHERE date BETWEEN ? AND ?"
    params = [start_date, end_date]

    if market and market.upper() != "ALL":
        sql += " AND market = ?"
        params.append(market.upper())

    if direction:
        sql += " AND to_signal = ?"
        params.append(direction.upper())

    sql += " ORDER BY date DESC, score DESC"

    rs = execute(sql, params)
    return _rows_to_dicts(rs)


def query_ticker_history(ticker=None):
    """Get full history for a single ticker: snapshots + inflections + stats.
    Uses execute_batch() to fetch both tables in a single HTTP round-trip.
    """
    results = execute_batch([
        ("SELECT * FROM daily_snapshots WHERE ticker = ? ORDER BY date ASC", [ticker]),
        ("SELECT * FROM inflection_events WHERE ticker = ? ORDER BY date ASC", [ticker]),
    ])
    snapshots = _rows_to_dicts(results[0])
    inflections = _rows_to_dicts(results[1])

    stats = {}
    if snapshots:
        buy_days = sum(1 for s in snapshots if s["signal"] == "BUY")
        sell_days = sum(1 for s in snapshots if s["signal"] == "SELL")
        scores = [s["score"] for s in snapshots if s["score"] is not None]
        latest = snapshots[-1]
        stats = {
            "total_days": len(snapshots),
            "buy_days": buy_days,
            "sell_days": sell_days,
            "avg_score": round(sum(scores) / len(scores), 1) if scores else None,
            "current_signal": latest["signal"],
            "current_duration": latest.get("current_signal_days"),
            "total_flips": len(inflections),
            "market": latest["market"],
            "company_name": latest.get("company_name"),
        }

    return {"snapshots": snapshots, "inflections": inflections, "stats": stats}


def query_summary():
    """Get overview: per-market last collection, date range, signal distribution.
    Uses execute_batch() to send all queries in a single HTTP request.
    """
    now = _now_iso()
    week_ago = (date.today() - timedelta(days=7)).strftime("%Y-%m-%d")

    # All queries batched into one HTTP round-trip.
    # Subqueries eliminate dependency on intermediate results.
    stmts = [
        # 0: last collection run US
        ("SELECT * FROM collection_runs WHERE market = 'US' ORDER BY id DESC LIMIT 1", None),
        # 1: last collection run KR
        ("SELECT * FROM collection_runs WHERE market = 'KR' ORDER BY id DESC LIMIT 1", None),
        # 2: date range
        ("SELECT MIN(date) as earliest, MAX(date) as latest FROM daily_snapshots", None),
        # 3: latest date US
        ("SELECT MAX(date) FROM daily_snapshots WHERE market = 'US'", None),
        # 4: latest date KR
        ("SELECT MAX(date) FROM daily_snapshots WHERE market = 'KR'", None),
        # 5: ticker count US (uses subquery to avoid dependency)
        ("SELECT COUNT(*) FROM daily_snapshots WHERE market = 'US' AND date = "
         "(SELECT MAX(date) FROM daily_snapshots WHERE market = 'US')", None),
        # 6: ticker count KR
        ("SELECT COUNT(*) FROM daily_snapshots WHERE market = 'KR' AND date = "
         "(SELECT MAX(date) FROM daily_snapshots WHERE market = 'KR')", None),
        # 7: signal dist US
        ("SELECT signal, COUNT(*) FROM daily_snapshots WHERE market = 'US' AND date = "
         "(SELECT MAX(date) FROM daily_snapshots WHERE market = 'US') GROUP BY signal", None),
        # 8: signal dist KR
        ("SELECT signal, COUNT(*) FROM daily_snapshots WHERE market = 'KR' AND date = "
         "(SELECT MAX(date) FROM daily_snapshots WHERE market = 'KR') GROUP BY signal", None),
        # 9: recent inflections
        ("SELECT COUNT(*) FROM inflection_events WHERE date >= ?", [week_ago]),
        # 10: lock US
        ("SELECT expires_at FROM collection_locks WHERE market = 'US' AND expires_at > ?", [now]),
        # 11: lock KR
        ("SELECT expires_at FROM collection_locks WHERE market = 'KR' AND expires_at > ?", [now]),
        # ── TW (Taiwan) — added 2026-05-01, slots 12-16 ──
        # 12: last collection run TW
        ("SELECT * FROM collection_runs WHERE market = 'TW' ORDER BY id DESC LIMIT 1", None),
        # 13: latest date TW
        ("SELECT MAX(date) FROM daily_snapshots WHERE market = 'TW'", None),
        # 14: ticker count TW
        ("SELECT COUNT(*) FROM daily_snapshots WHERE market = 'TW' AND date = "
         "(SELECT MAX(date) FROM daily_snapshots WHERE market = 'TW')", None),
        # 15: signal dist TW
        ("SELECT signal, COUNT(*) FROM daily_snapshots WHERE market = 'TW' AND date = "
         "(SELECT MAX(date) FROM daily_snapshots WHERE market = 'TW') GROUP BY signal", None),
        # 16: lock TW
        ("SELECT expires_at FROM collection_locks WHERE market = 'TW' AND expires_at > ?", [now]),
    ]

    results = execute_batch(stmts)

    # Parse results
    last_collection_us = None
    rows = _rows_to_dicts(results[0])
    if rows:
        last_collection_us = rows[0]

    last_collection_kr = None
    rows = _rows_to_dicts(results[1])
    if rows:
        last_collection_kr = rows[0]

    dr = results[2].rows[0] if results[2].rows else None
    date_range = {"earliest": dr[0], "latest": dr[1]} if dr else {}

    last_collection_tw = None
    rows = _rows_to_dicts(results[12])
    if rows:
        last_collection_tw = rows[0]

    latest_data_dates = {
        "US": results[3].rows[0][0] if results[3].rows and results[3].rows[0][0] else None,
        "KR": results[4].rows[0][0] if results[4].rows and results[4].rows[0][0] else None,
        "TW": results[13].rows[0][0] if results[13].rows and results[13].rows[0][0] else None,
    }

    ticker_counts = {}
    if latest_data_dates["US"]:
        ticker_counts["US"] = results[5].rows[0][0] if results[5].rows else 0
    if latest_data_dates["KR"]:
        ticker_counts["KR"] = results[6].rows[0][0] if results[6].rows else 0
    if latest_data_dates["TW"]:
        ticker_counts["TW"] = results[14].rows[0][0] if results[14].rows else 0

    signal_dist = {}
    for rs in (results[7], results[8], results[15]):
        for row in rs.rows:
            sig, cnt = row[0], row[1]
            signal_dist[sig] = signal_dist.get(sig, 0) + cnt

    recent_inflections = results[9].rows[0][0] if results[9].rows else 0

    collecting_us = bool(results[10].rows)
    collecting_kr = bool(results[11].rows)
    collecting_tw = bool(results[16].rows)

    return {
        "last_collection_us": last_collection_us,
        "last_collection_kr": last_collection_kr,
        "last_collection_tw": last_collection_tw,
        "date_range": date_range,
        "signal_distribution": signal_dist,
        "ticker_counts": ticker_counts,
        "latest_data_dates": latest_data_dates,
        "recent_inflections": recent_inflections,
        "collecting": collecting_us or collecting_kr or collecting_tw,
        "collecting_us": collecting_us,
        "collecting_kr": collecting_kr,
        "collecting_tw": collecting_tw,
    }


# ── Strategy & Trade queries ────────────────────────────────────────────────

def query_strategy_results(ticker=None, date_str=None):
    """Get all 12 strategy results + B&H for a ticker on a given date.
    Returns list of 13 dicts sorted by rank (B&H last)."""
    rs = execute("""
        SELECT * FROM strategy_results
        WHERE ticker = ? AND date = ?
        ORDER BY is_benchmark ASC, strategy_rank ASC
    """, [ticker, date_str])
    return _rows_to_dicts(rs)


def query_trade_log(ticker=None, date_str=None):
    """Get trade log for a ticker's best strategy on a given date."""
    rs = execute("""
        SELECT * FROM trade_log
        WHERE ticker = ? AND date = ?
        ORDER BY trade_date ASC
    """, [ticker, date_str])
    return _rows_to_dicts(rs)


def query_trade_log_batch(date_str, tickers):
    """Load trade history for multiple tickers at once.

    Returns dict[ticker, list[{trade_date, action, price, shares, pnl}]].
    """
    if not tickers:
        return {}

    placeholders = ",".join("?" for _ in tickers)
    rs = execute(
        f"SELECT ticker, trade_date, action, price, shares, pnl "
        f"FROM trade_log "
        f"WHERE date = ? AND ticker IN ({placeholders}) "
        f"ORDER BY ticker, trade_date ASC",
        [date_str] + list(tickers))

    result = {}
    for row in rs.rows:
        ticker = row[0]
        trade = {
            "trade_date": row[1], "action": row[2],
            "price": row[3], "shares": row[4], "pnl": row[5],
        }
        result.setdefault(ticker, []).append(trade)
    return result


def query_all_flips_batch(tickers, start_date, end_date, market=None):
    """Load ALL inflection_events for given tickers within date range.

    Returns dict[ticker, list[(date_str, from_signal, to_signal)]].
    Unlike query_snapshots_with_flips() which returns only the most recent flip,
    this returns ALL flips.
    """
    if not tickers:
        return {}

    placeholders = ",".join("?" for _ in tickers)
    sql = (
        f"SELECT ticker, date, from_signal, to_signal "
        f"FROM inflection_events "
        f"WHERE ticker IN ({placeholders}) AND date BETWEEN ? AND ?"
    )
    params = list(tickers) + [start_date, end_date]
    if market and market.upper() != "ALL":
        sql += " AND market = ?"
        params.append(market.upper())
    sql += " ORDER BY ticker, date ASC"

    rs = execute(sql, params)
    result = {}
    for row in rs.rows:
        ticker = row[0]
        result.setdefault(ticker, []).append((row[1], row[2], row[3]))
    return result


def query_ticker_full(ticker=None, date_str=None):
    """Get complete data for one ticker: snapshot + all strategies + trades + B&H.
    If date_str is None, uses the most recent date available.
    Uses execute_batch() to fetch all data in a single HTTP round-trip.
    """
    if not date_str:
        rs = execute(
            "SELECT MAX(date) FROM daily_snapshots WHERE ticker = ?", [ticker])
        date_str = rs.rows[0][0] if rs.rows and rs.rows[0][0] else None
        if not date_str:
            return {"snapshot": None, "strategies": [], "trades": [], "bh": None}

    # Batch all 3 queries into a single HTTP round-trip
    results = execute_batch([
        # 0: Snapshot
        ("SELECT * FROM daily_snapshots WHERE ticker = ? AND date = ?",
         [ticker, date_str]),
        # 1: All strategy results (12 strategies + B&H), split in Python
        ("SELECT * FROM strategy_results "
         "WHERE ticker = ? AND date = ? "
         "ORDER BY is_benchmark ASC, strategy_rank ASC",
         [ticker, date_str]),
        # 2: Trade log
        ("SELECT * FROM trade_log WHERE ticker = ? AND date = ? "
         "ORDER BY trade_date ASC",
         [ticker, date_str]),
    ])

    snaps = _rows_to_dicts(results[0])
    snapshot = snaps[0] if snaps else None

    # Split strategies vs B&H from the combined result
    all_strats = _rows_to_dicts(results[1])
    strategies = [s for s in all_strats if not s.get("is_benchmark")]
    bh_rows = [s for s in all_strats if s.get("is_benchmark")]
    bh = bh_rows[0] if bh_rows else None

    trades = _rows_to_dicts(results[2])

    return {
        "snapshot": snapshot,
        "strategies": strategies,
        "trades": trades,
        "bh": bh,
        "data_date": date_str,
    }


def query_best_strategy_ranking(date_str=None, market=None):
    """Count how many tickers each strategy is ranked #1 on a given date."""
    sql = """
        SELECT sr.strategy_label, COUNT(*) as ticker_count,
               AVG(sr.score) as avg_score, AVG(sr.cagr) as avg_cagr
        FROM strategy_results sr
        JOIN daily_snapshots ds ON sr.date = ds.date AND sr.ticker = ds.ticker
        WHERE sr.date = ? AND sr.strategy_rank = 1
    """
    params = [date_str]
    if market and market.upper() != "ALL":
        sql += " AND ds.market = ?"
        params.append(market.upper())
    sql += " GROUP BY sr.strategy_label ORDER BY ticker_count DESC"

    rs = execute(sql, params)
    return _rows_to_dicts(rs)


# ── Market cap cache ────────────────────────────────────────────────────────

def save_market_caps(mcap_dict, market):
    """Cache market caps for a market. Replaces all entries for that market."""
    if not mcap_dict:
        return
    now = _now_iso()
    execute("DELETE FROM market_cap_cache WHERE market = ?", [market])
    stmts = [
        ("INSERT INTO market_cap_cache (ticker, market, market_cap, updated_at) "
         "VALUES (?,?,?,?)",
         [ticker, market, mcap, now])
        for ticker, mcap in mcap_dict.items()
    ]
    if stmts:
        execute_batch(stmts)


def load_cached_market_caps(market, max_age_days=7):
    """Load cached market caps if fresh enough.

    Returns (mcap_dict, age_hours) or (None, None) if cache is missing/stale.
    mcap_dict maps ticker -> market_cap for ALL cached candidates in that market.
    """
    # Check freshness
    rs = execute(
        "SELECT MIN(updated_at) FROM market_cap_cache WHERE market = ?",
        [market])
    if not rs.rows or not rs.rows[0][0]:
        return None, None

    try:
        updated_at = datetime.strptime(rs.rows[0][0], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None, None

    age = datetime.now() - updated_at
    age_hours = age.total_seconds() / 3600

    if age.days >= max_age_days:
        return None, None

    # Load all cached market caps for this market
    rs = execute(
        "SELECT ticker, market_cap FROM market_cap_cache WHERE market = ?",
        [market])
    mcap_dict = {row[0]: row[1] for row in rs.rows}

    if not mcap_dict:
        return None, None

    return mcap_dict, age_hours


# ── Chart cache ────────────────────────────────────────────────────────────

def save_chart_cache(ticker, chart_b64):
    """Cache a generated chart PNG (base64) for a ticker. Replaces existing."""
    execute(
        "INSERT OR REPLACE INTO chart_cache (ticker, chart_b64, created_at) "
        "VALUES (?, ?, ?)",
        [ticker, chart_b64, _now_iso()])


def load_chart_cache(ticker, max_age_hours=18):
    """Load a cached chart if fresh enough.

    Returns chart_b64 string or None if stale/missing.
    Charts are regenerated after max_age_hours (default 18h) to stay
    reasonably fresh while avoiding unnecessary yfinance calls.
    """
    try:
        rs = execute(
            "SELECT chart_b64, created_at FROM chart_cache WHERE ticker = ?",
            [ticker])
    except Exception:
        return None  # Table doesn't exist yet — skip cache

    if not rs.rows:
        return None

    chart_b64, created_at = rs.rows[0]
    try:
        created = datetime.strptime(created_at[:19], "%Y-%m-%d %H:%M:%S")
        age = datetime.now() - created
        if age.total_seconds() > max_age_hours * 3600:
            return None  # Stale
    except (ValueError, TypeError):
        return None  # Corrupt timestamp

    return chart_b64


def clear_chart_cache(ticker=None):
    """Clear chart cache. If ticker given, clear just that one; else clear all."""
    try:
        if ticker:
            execute("DELETE FROM chart_cache WHERE ticker = ?", [ticker])
        else:
            execute("DELETE FROM chart_cache", [])
    except Exception:
        pass


# ── Incremental collection helper ──────────────────────────────────────────

def get_collected_tickers(trading_date, market):
    """Return set of tickers that already have a snapshot for `trading_date`.

    Filters by `daily_snapshots.date` (the trading session the row represents),
    NOT by `collected_at` (the UTC timestamp when the row was written). The
    latter was the original implementation; it produced Bug 6 (Path I',
    2026-05-01): a backfill on UTC day N writes rows with trading day N-1
    (NY-tz), and the natural cron later same UTC day N then sees those
    backfill rows as "already collected today" and skips the legitimate
    trading-day-N collection. Filtering by `date` makes the gate trading-
    day-aware and idempotent across multiple runs in one UTC day.

    Caller is responsible for passing the right trading_date for the market
    (use lib.digest_renderer.resolve_us_trading_day(None) for US,
    resolve_kr_trading_day(None) for KR).
    """
    rs = execute(
        "SELECT DISTINCT ticker FROM daily_snapshots "
        "WHERE date = ? AND market = ?",
        [trading_date, market])
    return {row[0] for row in rs.rows}


def cleanup_stale_snapshots(trading_date, market, valid_tickers):
    """Remove snapshots/strategy_results/trade_log for tickers NOT in valid_tickers.

    Called after collection to ensure only the current top-N tickers remain
    for a given (date, market) combo. Prevents accumulation from multiple runs.
    Returns number of stale snapshot rows removed (approximate -- Turso doesn't
    always return rowcount for DELETE, so we count beforehand).
    """
    if not valid_tickers:
        return 0
    tickers_list = list(valid_tickers)
    placeholders = ",".join("?" for _ in tickers_list)

    # Count rows that will be deleted
    rs = execute(
        f"SELECT COUNT(*) FROM daily_snapshots WHERE date = ? AND market = ? "
        f"AND ticker NOT IN ({placeholders})",
        [trading_date, market] + tickers_list)
    stale_count = rs.rows[0][0] if rs.rows else 0

    # Delete stale snapshots
    execute(
        f"DELETE FROM daily_snapshots WHERE date = ? AND market = ? "
        f"AND ticker NOT IN ({placeholders})",
        [trading_date, market] + tickers_list)

    # Delete orphaned strategy_results
    execute(
        f"DELETE FROM strategy_results WHERE date = ? "
        f"AND ticker NOT IN (SELECT ticker FROM daily_snapshots WHERE date = ?)",
        [trading_date, trading_date])

    # Delete orphaned trade_log
    execute(
        f"DELETE FROM trade_log WHERE date = ? "
        f"AND ticker NOT IN (SELECT ticker FROM daily_snapshots WHERE date = ?)",
        [trading_date, trading_date])

    return stale_count


# ── Purge ───────────────────────────────────────────────────────────────────

def purge_old_records(days=180):
    """Delete records older than `days` days from all tables."""
    cutoff = (date.today() - timedelta(days=days)).strftime("%Y-%m-%d")

    # Count before deleting (Turso may not provide rowcount)
    total = 0
    for table, col in [
        ("daily_snapshots", "date"),
        ("inflection_events", "date"),
        ("collection_runs", "run_date"),
        ("strategy_results", "date"),
        ("trade_log", "date"),
    ]:
        rs = execute(
            f"SELECT COUNT(*) FROM {table} WHERE {col} < ?", [cutoff])
        total += rs.rows[0][0] if rs.rows else 0

    stmts = [
        ("DELETE FROM daily_snapshots WHERE date < ?", [cutoff]),
        ("DELETE FROM inflection_events WHERE date < ?", [cutoff]),
        ("DELETE FROM collection_runs WHERE run_date < ?", [cutoff]),
        ("DELETE FROM strategy_results WHERE date < ?", [cutoff]),
        ("DELETE FROM trade_log WHERE date < ?", [cutoff]),
    ]
    execute_batch(stmts)
    return total


# ── DB-based lock mechanism (replaces file locks) ──────────────────────────

def acquire_collection_lock(market, locked_by="manual", ttl_minutes=120):
    """Acquire lock for a specific market. Returns True if acquired, False if already held.

    Uses INSERT OR REPLACE into collection_locks with an expiry time.
    If an existing non-expired lock exists, returns False.
    """
    now = _now_iso()
    expires = (datetime.now() + timedelta(minutes=ttl_minutes)).strftime("%Y-%m-%d %H:%M:%S")
    market = market.upper()

    # Check existing lock
    rs = execute(
        "SELECT expires_at FROM collection_locks WHERE market = ?", [market])
    if rs.rows and rs.rows[0][0]:
        try:
            exp = datetime.strptime(rs.rows[0][0], "%Y-%m-%d %H:%M:%S")
            if exp > datetime.now():
                return False  # Lock still valid
        except ValueError:
            pass  # Invalid date -- treat as expired

    # Acquire (insert or replace)
    execute(
        "INSERT OR REPLACE INTO collection_locks "
        "(market, locked_at, locked_by, expires_at) VALUES (?,?,?,?)",
        [market, now, locked_by, expires])
    return True


def release_collection_lock(market):
    """Release lock for a specific market."""
    execute(
        "DELETE FROM collection_locks WHERE market = ?", [market.upper()])


def is_market_collecting(market):
    """Check if a specific market's collection is in progress (lock not expired)."""
    now = _now_iso()
    rs = execute(
        "SELECT expires_at FROM collection_locks WHERE market = ? AND expires_at > ?",
        [market.upper(), now])
    return bool(rs.rows)


def cleanup_stale_locks(max_age_hours=2):
    """Remove expired locks. Returns list of descriptions of cleaned locks."""
    cleaned = []
    now = _now_iso()
    rs = execute(
        "SELECT market, locked_at, locked_by, expires_at FROM collection_locks "
        "WHERE expires_at <= ?", [now])
    for row in rs.rows:
        mkt, locked_at, locked_by, expires_at = row
        cleaned.append(f"{mkt} lock (by {locked_by}, locked at {locked_at}, expired {expires_at})")
    if cleaned:
        execute("DELETE FROM collection_locks WHERE expires_at <= ?", [now])
    return cleaned


# ── DB-based progress mechanism (replaces JSON progress files) ─────────────

def write_progress(market, data_dict):
    """Write progress for a market into collection_progress table."""
    market = market.upper()
    execute("""
        INSERT OR REPLACE INTO collection_progress
        (market, status, phase, total, processed, failed, inflections,
         current_ticker, current_index, elapsed, updated_at)
        VALUES (?,?,?,?,?,?,?, ?,?,?,?)
    """, [
        market,
        data_dict.get("status"),
        data_dict.get("phase"),
        data_dict.get("total"),
        data_dict.get("processed"),
        data_dict.get("failed"),
        data_dict.get("inflections"),
        data_dict.get("current_ticker"),
        data_dict.get("current_index"),
        data_dict.get("elapsed"),
        _now_iso(),
    ])


def read_progress(market=None):
    """Read progress for a market (or all markets). Returns dict or None.

    If market is specified, returns a single dict for that market.
    If market is None, returns dict keyed by market name.
    """
    if market:
        rs = execute(
            "SELECT * FROM collection_progress WHERE market = ?",
            [market.upper()])
        rows = _rows_to_dicts(rs)
        return rows[0] if rows else None
    else:
        rs = execute("SELECT * FROM collection_progress")
        rows = _rows_to_dicts(rs)
        return {row["market"]: row for row in rows} if rows else {}


def clear_progress(market):
    """Remove progress entry after collection completes."""
    execute(
        "DELETE FROM collection_progress WHERE market = ?", [market.upper()])


# ── Failed ticker tracking ─────────────────────────────────────────────────

def insert_failed_ticker(run_date, market, ticker, error_message):
    """Record a failed ticker. INSERT OR REPLACE to update on re-run."""
    execute("""
        INSERT OR REPLACE INTO failed_tickers
        (run_date, market, ticker, error_message, retry_count, retry_success, created_at)
        VALUES (?, ?, ?, ?, 0, 0, ?)
    """, [run_date, market.upper(), ticker, error_message, _now_iso()])


def update_failed_ticker_retry(run_date, market, ticker, success):
    """Update a failed ticker after retry attempt."""
    execute("""
        UPDATE failed_tickers
        SET retry_count = retry_count + 1, retry_success = ?
        WHERE run_date = ? AND market = ? AND ticker = ?
    """, [1 if success else 0, run_date, market.upper(), ticker])


def query_failed_tickers(run_date=None, market=None):
    """Get failed tickers, optionally filtered by date and market."""
    sql = "SELECT * FROM failed_tickers WHERE 1=1"
    params = []
    if run_date:
        sql += " AND run_date = ?"
        params.append(run_date)
    if market and market.upper() != "ALL":
        sql += " AND market = ?"
        params.append(market.upper())
    sql += " ORDER BY run_date DESC, market, ticker"
    rs = execute(sql, params)
    return _rows_to_dicts(rs)


# ── Audit tracking ─────────────────────────────────────────────────────────

def insert_audit_result(data):
    """Insert a new audit result row. Returns the row id."""
    rs = execute("""
        INSERT INTO audit_results
        (audit_date, audit_type, started_at, status)
        VALUES (?, ?, ?, 'running')
    """, [data["audit_date"], data["audit_type"], _now_iso()])
    return rs.last_insert_rowid


def update_audit_result(audit_id, data):
    """Update an audit result with findings."""
    execute("""
        UPDATE audit_results
        SET finished_at=?, missing_dates_us=?, missing_dates_kr=?,
            coverage_pct_us=?, coverage_pct_kr=?,
            stale_locks_found=?, stale_locks_cleaned=?,
            failed_tickers_summary=?, actions_taken=?, status=?
        WHERE id=?
    """, [
        _now_iso(),
        data.get("missing_dates_us"), data.get("missing_dates_kr"),
        data.get("coverage_pct_us"), data.get("coverage_pct_kr"),
        data.get("stale_locks_found", 0), data.get("stale_locks_cleaned", 0),
        data.get("failed_tickers_summary"), data.get("actions_taken"),
        data.get("status", "completed"),
        audit_id,
    ])


def query_latest_audit():
    """Get the most recent audit result. Returns dict or None."""
    rs = execute(
        "SELECT * FROM audit_results ORDER BY id DESC LIMIT 1")
    rows = _rows_to_dicts(rs)
    return rows[0] if rows else None


# ── Data coverage & health ─────────────────────────────────────────────────

def query_health_summary():
    """Aggregate health data for /api/signals/health endpoint.
    Uses execute_batch() to send all queries in a single HTTP request.
    """
    today_str = date.today().strftime("%Y-%m-%d")
    week_ago = (date.today() - timedelta(days=7)).strftime("%Y-%m-%d")
    thirty_days_ago = (date.today() - timedelta(days=30)).strftime("%Y-%m-%d")

    stmts = [
        # 0: latest audit
        ("SELECT * FROM audit_results ORDER BY id DESC LIMIT 1", None),
        # 1: data coverage US
        ("SELECT date, COUNT(*) as cnt FROM daily_snapshots "
         "WHERE market = 'US' AND date >= ? GROUP BY date", [thirty_days_ago]),
        # 2: data coverage KR
        ("SELECT date, COUNT(*) as cnt FROM daily_snapshots "
         "WHERE market = 'KR' AND date >= ? GROUP BY date", [thirty_days_ago]),
        # 3: failed tickers today
        ("SELECT * FROM failed_tickers WHERE run_date = ? "
         "ORDER BY run_date DESC, market, ticker", [today_str]),
        # 4: lock status US
        ("SELECT locked_at, locked_by, expires_at FROM collection_locks WHERE market = 'US'", None),
        # 5: lock status KR
        ("SELECT locked_at, locked_by, expires_at FROM collection_locks WHERE market = 'KR'", None),
        # 6: collection health (last 7 days)
        ("SELECT COUNT(*) as runs, AVG(duration_secs) as avg_dur, "
         "AVG(CASE WHEN tickers_target > 0 THEN tickers_failed * 100.0 / tickers_target ELSE 0 END) as avg_fail "
         "FROM collection_runs WHERE run_date >= ? AND status = 'completed'", [week_ago]),
    ]

    results = execute_batch(stmts)

    # 0: latest audit
    audit_rows = _rows_to_dicts(results[0])
    latest_audit = audit_rows[0] if audit_rows else None

    # 1-2: data coverage
    expected_dates = []
    for i in range(30):
        d = date.today() - timedelta(days=i)
        if d.weekday() < 5:
            expected_dates.append(d.strftime("%Y-%m-%d"))

    data_gaps = {}
    coverage = {}
    for idx, mkt in ((1, "US"), (2, "KR")):
        rows_map = {r[0]: r[1] for r in results[idx].rows}
        dates_present = [d for d in expected_dates if d in rows_map]
        dates_missing = [d for d in expected_dates if d not in rows_map]
        coverage_pct = (len(dates_present) / len(expected_dates) * 100) if expected_dates else 0
        data_gaps[mkt] = dates_missing
        coverage[mkt] = round(coverage_pct, 1)

    # 3: failed tickers today
    failed_today = _rows_to_dicts(results[3])

    # 4-5: lock status
    now = datetime.now()
    lock_status = {}
    for idx, mkt in ((4, "US"), (5, "KR")):
        if not results[idx].rows:
            lock_status[mkt] = {"locked": False, "age_minutes": None, "locked_by": None}
            continue
        locked_at_str, locked_by, expires_at_str = results[idx].rows[0]
        try:
            locked_at = datetime.strptime(locked_at_str, "%Y-%m-%d %H:%M:%S")
            expires_at = datetime.strptime(expires_at_str, "%Y-%m-%d %H:%M:%S")
            age_secs = (now - locked_at).total_seconds()
            lock_status[mkt] = {
                "locked": expires_at > now,
                "age_minutes": round(age_secs / 60, 1),
                "locked_by": locked_by,
                "expires_at": expires_at_str,
            }
        except ValueError:
            lock_status[mkt] = {"locked": False, "age_minutes": None, "locked_by": None}

    # 6: collection health
    row = results[6].rows[0] if results[6].rows else None
    collection_health = {
        "last_7_days_runs": (row[0] or 0) if row else 0,
        "avg_duration_secs": round((row[1] or 0), 1) if row else 0,
        "avg_fail_rate_pct": round((row[2] or 0), 1) if row else 0,
    }

    return {
        "latest_audit": latest_audit,
        "data_gaps": data_gaps,
        "coverage": coverage,
        "failed_tickers_today": failed_today,
        "lock_status": lock_status,
        "collection_health": collection_health,
    }


# ── Date & flip queries ────────────────────────────────────────────────────

def query_available_dates(market="ALL", limit=20):
    """Return distinct dates that have data, newest first."""
    sql = "SELECT DISTINCT date FROM daily_snapshots"
    params = []

    if market and market.upper() != "ALL":
        sql += " WHERE market = ?"
        params.append(market.upper())

    sql += " ORDER BY date DESC LIMIT ?"
    params.append(limit)

    rs = execute(sql, params)
    return [row[0] for row in rs.rows]


def query_flips_enriched(market="ALL", start_date=None, end_date=None):
    """Query inflection events enriched with full snapshot data via LEFT JOIN."""
    sql = """
        SELECT
            ie.date, ie.ticker, ie.market, ie.from_signal, ie.to_signal,
            COALESCE(ie.company_name, ds.company_name) AS company_name,
            COALESCE(ie.close_price, ds.close_price) AS close_price,
            COALESCE(ie.best_strategy, ds.best_strategy) AS best_strategy,
            COALESCE(ie.score, ds.score) AS score,
            ds.cagr, ds.sharpe, ds.sortino, ds.max_dd, ds.win_rate,
            ds.current_signal_days, ds.current_signal_type,
            ds.avg_hold_days, ds.avg_out_days,
            COALESCE(ie.rsi, ds.rsi) AS rsi,
            COALESCE(ie.adx, ds.adx) AS adx,
            COALESCE(ie.macd, ds.macd) AS macd,
            ds.macd_direction, ds.ema20, ds.ema50, ds.ema200, ds.ema_state,
            ds.signal AS current_signal
        FROM inflection_events ie
        LEFT JOIN daily_snapshots ds ON ie.ticker = ds.ticker AND ie.date = ds.date
        WHERE ie.date BETWEEN ? AND ?
    """
    params = [start_date, end_date]

    if market and market.upper() != "ALL":
        sql += " AND ie.market = ?"
        params.append(market.upper())

    sql += " ORDER BY ie.date DESC, ie.score DESC"

    rs = execute(sql, params)
    if not rs.rows:
        return []
    return [dict(zip(rs.columns, row)) for row in rs.rows]


def query_trend_states(ref_date=None, market="ALL"):
    """{ticker: trend row} for the latest trend_states date <= ref_date per market, with
    mom_pct = percentile of mom12_1 across that market's rows on that date (0-100).
    Display only (lib/trend_state.py)."""
    ref_date = ref_date or date.today().strftime("%Y-%m-%d")
    mk = ["US", "KR", "TW"] if not market or market.upper() == "ALL" else [market.upper()]
    stmts = [("SELECT * FROM trend_states WHERE market = ? AND date = "
              "(SELECT MAX(date) FROM trend_states WHERE market = ? AND date <= ?)", [m, m, ref_date]) for m in mk]
    out = {}
    for res in execute_batch(stmts):
        rows = _rows_to_dicts(res)
        moms = sorted(r["mom12_1"] for r in rows if r.get("mom12_1") is not None)
        n = len(moms)
        for r in rows:
            v = r.get("mom12_1")
            if v is None or n < 2:
                r["mom_pct"] = None
            else:
                below = sum(1 for x in moms if x < v)
                eq = sum(1 for x in moms if x == v)
                r["mom_pct"] = round(100.0 * (below + 0.5 * (eq - 1)) / (n - 1), 1)
            out[r["ticker"]] = r
    return out


def query_snapshots_with_flips(ref_date=None, market="ALL", lookback_biz_days=10):
    """Return all snapshots for ref_date, enriched with recent flip info.

    Each row is a snapshot from daily_snapshots for ref_date.
    If the ticker had a signal flip within the last lookback_biz_days
    business days, the row also contains flip_from, flip_to, flip_date.
    Otherwise those fields are None.
    One row per ticker (most recent flip only).
    """
    if not ref_date:
        ref_date = date.today().strftime("%Y-%m-%d")

    # Calculate lookback start date (~14 calendar days for 10 business days)
    ref = datetime.strptime(ref_date, "%Y-%m-%d").date()
    biz_days = 0
    d = ref
    while biz_days < lookback_biz_days:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            biz_days += 1
    start_date = d.strftime("%Y-%m-%d")

    # 1. Build both queries
    snap_sql = "SELECT * FROM daily_snapshots WHERE date = ?"
    snap_params = [ref_date]
    if market and market.upper() != "ALL":
        snap_sql += " AND market = ?"
        snap_params.append(market.upper())
    snap_sql += " ORDER BY score DESC"

    flip_sql = ("SELECT ticker, date, from_signal, to_signal "
                 "FROM inflection_events WHERE date BETWEEN ? AND ?")
    flip_params = [start_date, ref_date]
    if market and market.upper() != "ALL":
        flip_sql += " AND market = ?"
        flip_params.append(market.upper())
    flip_sql += " ORDER BY date DESC"

    # 2. Execute both in a single HTTP round-trip
    batch_results = execute_batch([
        (snap_sql, snap_params),
        (flip_sql, flip_params),
    ])
    snapshots = _rows_to_dicts(batch_results[0])
    rs = batch_results[1]

    # 3. Build lookup: most recent flip per ticker
    flip_lookup = {}
    for row in rs.rows:
        ticker, flip_date_val, from_sig, to_sig = row
        if ticker not in flip_lookup:  # first = most recent (ORDER BY date DESC)
            flip_lookup[ticker] = {
                "flip_from": from_sig,
                "flip_to": to_sig,
                "flip_date": flip_date_val,
            }

    # 4. Merge flip info into snapshots
    for row in snapshots:
        flip = flip_lookup.get(row["ticker"])
        if flip:
            row["flip_from"] = flip["flip_from"]
            row["flip_to"] = flip["flip_to"]
            row["flip_date"] = flip["flip_date"]
        else:
            row["flip_from"] = None
            row["flip_to"] = None
            row["flip_date"] = None

    return snapshots


# ── screening_v3 / Path G: enriched_snapshots helpers ──────────────────

def upsert_enriched_snapshot(data):
    """INSERT OR REPLACE one row into enriched_snapshots.

    Required keys in data dict: ticker, ref_date.
    Optional: moat, growth_driver, fwd_pe, peer_pe_median, fwd_pe_5y_median,
    pb, fcf_yield, peg, catalysts_json (str), confidence_flag.
    Sets created_at automatically. Idempotent (PRIMARY KEY ticker+ref_date).
    """
    cols = (
        "ticker, ref_date, moat, growth_driver, fwd_pe, peer_pe_median, "
        "fwd_pe_5y_median, pb, fcf_yield, peg, catalysts_json, "
        "confidence_flag, created_at"
    )
    placeholders = ", ".join(["?"] * 13)
    sql = f"INSERT OR REPLACE INTO enriched_snapshots ({cols}) VALUES ({placeholders})"
    args = [
        _sanitize(data["ticker"]),
        _sanitize(data["ref_date"]),
        _sanitize(data.get("moat")),
        _sanitize(data.get("growth_driver")),
        _sanitize(data.get("fwd_pe")),
        _sanitize(data.get("peer_pe_median")),
        _sanitize(data.get("fwd_pe_5y_median")),
        _sanitize(data.get("pb")),
        _sanitize(data.get("fcf_yield")),
        _sanitize(data.get("peg")),
        _sanitize(data.get("catalysts_json")),
        _sanitize(data.get("confidence_flag")),
        _now_iso(),
    ]
    return execute(sql, args)


def query_snapshots_with_research(ref_date=None, market="ALL", lookback_biz_days=10):
    """Like query_snapshots_with_flips, but also merges enriched_snapshots data.

    Each returned row includes the snapshot fields, flip metadata, AND
    research enrichment fields (moat, growth_driver, fwd_pe, peer_pe_median,
    fwd_pe_5y_median, pb, fcf_yield, peg, catalysts (parsed list),
    confidence_flag). Tickers without enrichment get None for those fields.
    Used by /api/signals/daily-digest endpoint.
    """
    if not ref_date:
        ref_date = date.today().strftime("%Y-%m-%d")

    # Compute lookback_start same as query_snapshots_with_flips
    ref = datetime.strptime(ref_date, "%Y-%m-%d").date()
    biz_days = 0
    d = ref
    while biz_days < lookback_biz_days:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            biz_days += 1
    start_date = d.strftime("%Y-%m-%d")

    snap_sql = "SELECT * FROM daily_snapshots WHERE date = ?"
    snap_params = [ref_date]
    if market and market.upper() != "ALL":
        snap_sql += " AND market = ?"
        snap_params.append(market.upper())
    snap_sql += " ORDER BY score DESC"

    flip_sql = ("SELECT ticker, date, from_signal, to_signal "
                "FROM inflection_events WHERE date BETWEEN ? AND ?")
    flip_params = [start_date, ref_date]
    if market and market.upper() != "ALL":
        flip_sql += " AND market = ?"
        flip_params.append(market.upper())
    flip_sql += " ORDER BY date DESC"

    enrich_sql = "SELECT * FROM enriched_snapshots WHERE ref_date = ?"
    enrich_params = [ref_date]

    batch_results = execute_batch([
        (snap_sql, snap_params),
        (flip_sql, flip_params),
        (enrich_sql, enrich_params),
    ])
    snapshots = _rows_to_dicts(batch_results[0])
    flip_rs = batch_results[1]
    enrich_rows = _rows_to_dicts(batch_results[2])

    # Build flip lookup (most recent per ticker)
    flip_lookup = {}
    for row in flip_rs.rows:
        ticker, flip_date_val, from_sig, to_sig = row
        if ticker not in flip_lookup:
            flip_lookup[ticker] = {
                "flip_from": from_sig,
                "flip_to": to_sig,
                "flip_date": flip_date_val,
            }

    # Build enrichment lookup
    enrich_lookup = {row["ticker"]: row for row in enrich_rows}

    # Merge into snapshots
    for row in snapshots:
        flip = flip_lookup.get(row["ticker"])
        if flip:
            row["flip_from"] = flip["flip_from"]
            row["flip_to"] = flip["flip_to"]
            row["flip_date"] = flip["flip_date"]
        else:
            row["flip_from"] = None
            row["flip_to"] = None
            row["flip_date"] = None

        enrich = enrich_lookup.get(row["ticker"])
        if enrich:
            row["moat"] = enrich.get("moat")
            row["growth_driver"] = enrich.get("growth_driver")
            row["fwd_pe"] = enrich.get("fwd_pe")
            row["peer_pe_median"] = enrich.get("peer_pe_median")
            row["fwd_pe_5y_median"] = enrich.get("fwd_pe_5y_median")
            row["pb"] = enrich.get("pb")
            row["fcf_yield"] = enrich.get("fcf_yield")
            row["peg"] = enrich.get("peg")
            cat_json = enrich.get("catalysts_json")
            try:
                row["catalysts"] = json.loads(cat_json) if cat_json else []
            except (json.JSONDecodeError, TypeError):
                row["catalysts"] = []
            row["confidence_flag"] = enrich.get("confidence_flag")
        else:
            row["moat"] = None
            row["growth_driver"] = None
            row["fwd_pe"] = None
            row["peer_pe_median"] = None
            row["fwd_pe_5y_median"] = None
            row["pb"] = None
            row["fcf_yield"] = None
            row["peg"] = None
            row["catalysts"] = []
            row["confidence_flag"] = None

    return snapshots


def query_cached_company_names(market=None):
    """Get cached company names from daily_snapshots. Returns dict {ticker: name}."""
    sql = ("SELECT DISTINCT ticker, company_name FROM daily_snapshots "
           "WHERE company_name IS NOT NULL AND company_name != ''")
    params = []

    if market and market.upper() != "ALL":
        sql += " AND market = ?"
        params.append(market.upper())

    rs = execute(sql, params)
    return {row[0]: row[1] for row in rs.rows}


# ── Saved reports ──────────────────────────────────────────────────────────

def save_report(filename, market, mode, report_date, report_html):
    """Store an HTML report in the saved_reports table."""
    size_bytes = len(report_html.encode("utf-8")) if report_html else 0
    execute("""
        INSERT OR REPLACE INTO saved_reports
        (filename, market, mode, report_date, created_at, size_bytes, report_html)
        VALUES (?,?,?,?,?,?,?)
    """, [filename, market, mode, report_date, _now_iso(), size_bytes, report_html])


def list_reports(market=None, limit=50):
    """List saved reports (without HTML content). Returns list of dicts."""
    sql = ("SELECT id, filename, market, mode, report_date, created_at, size_bytes "
           "FROM saved_reports")
    params = []
    if market and market.upper() != "ALL":
        sql += " WHERE market = ?"
        params.append(market.upper())
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)

    rs = execute(sql, params)
    return _rows_to_dicts(rs)


def get_report(filename):
    """Get a single saved report by filename. Returns dict with report_html or None."""
    rs = execute(
        "SELECT * FROM saved_reports WHERE filename = ?", [filename])
    rows = _rows_to_dicts(rs)
    return rows[0] if rows else None


def delete_report(filename):
    """Delete a saved report by filename."""
    execute("DELETE FROM saved_reports WHERE filename = ?", [filename])

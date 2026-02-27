"""
turso_db.py  --  Turso (LibSQL) database module for Signal Pro daily signal tracking.
======================================================================================
Uses raw HTTP requests to the Turso HTTP API (Hrana over HTTP) instead of libsql_client
to avoid heavy dependencies (sphinx, aiohttp) that bloat Vercel bundles.
All file-based operations (locks, progress JSON) replaced with DB-backed equivalents.
"""

import os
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
    """Execute a pipeline of requests against the Turso HTTP API."""
    url = _turso_url() + "/v2/pipeline"
    token = _turso_token()

    payload = json.dumps({"requests": requests_list}).encode()
    req = urllib.request.Request(url, data=payload, method="POST")
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", "application/json")

    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.loads(resp.read())

    return body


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

def _clean(v):
    """Convert NaN/inf to None for storage."""
    if v is None:
        return None
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def _safe(v):
    """Convert numpy/pandas types to Python-native types."""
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
        # ── Indexes ──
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
    ]
    execute_batch(stmts)


# ── Inserts ─────────────────────────────────────────────────────────────────

def insert_snapshot(data):
    """INSERT OR REPLACE a daily snapshot row (enhanced with full indicators)."""
    execute("""
        INSERT OR REPLACE INTO daily_snapshots
        (date, ticker, market, company_name, signal, close_price, market_cap,
         best_strategy, score, cagr, sharpe, sortino, max_dd, win_rate,
         current_signal_days, current_signal_type,
         avg_hold_days, avg_out_days, min_hold_days, max_hold_days,
         rsi, adx, pdi, mdi, macd, macd_signal, macd_direction,
         ema20, ema50, ema200, ema_state,
         obv_above_ema, roc21, williams_r, stochrsi_k, stochrsi_d,
         collected_at)
        VALUES (?,?,?,?,?,?,?, ?,?,?,?,?,?,?, ?,?, ?,?,?,?, ?,?,?,?,?,?,?, ?,?,?,?, ?,?,?,?,?, ?)
    """, [
        _safe(data["date"]), _safe(data["ticker"]), _safe(data["market"]),
        _safe(data.get("company_name")),
        _safe(data["signal"]), _clean(_safe(data.get("close_price"))),
        _clean(_safe(data.get("market_cap"))),
        _safe(data.get("best_strategy")), _clean(_safe(data.get("score"))),
        _clean(_safe(data.get("cagr"))), _clean(_safe(data.get("sharpe"))),
        _clean(_safe(data.get("sortino"))), _clean(_safe(data.get("max_dd"))),
        _clean(_safe(data.get("win_rate"))),
        _safe(data.get("current_signal_days")), _safe(data.get("current_signal_type")),
        _clean(_safe(data.get("avg_hold_days"))), _clean(_safe(data.get("avg_out_days"))),
        _safe(data.get("min_hold_days")), _safe(data.get("max_hold_days")),
        _clean(_safe(data.get("rsi"))), _clean(_safe(data.get("adx"))),
        _clean(_safe(data.get("pdi"))), _clean(_safe(data.get("mdi"))),
        _clean(_safe(data.get("macd"))), _clean(_safe(data.get("macd_signal"))),
        _safe(data.get("macd_direction")),
        _clean(_safe(data.get("ema20"))), _clean(_safe(data.get("ema50"))),
        _clean(_safe(data.get("ema200"))), _safe(data.get("ema_state")),
        1 if data.get("obv_above_ema") else (0 if data.get("obv_above_ema") is not None else None),
        _clean(_safe(data.get("roc21"))), _clean(_safe(data.get("williams_r"))),
        _clean(_safe(data.get("stochrsi_k"))), _clean(_safe(data.get("stochrsi_d"))),
        _safe(data.get("collected_at", _now_iso())),
    ])


def insert_inflection(data):
    """INSERT OR IGNORE an inflection event."""
    execute("""
        INSERT OR IGNORE INTO inflection_events
        (date, ticker, market, company_name, from_signal, to_signal,
         close_price, best_strategy, score, rsi, adx, macd, collected_at)
        VALUES (?,?,?,?,?,?, ?,?,?,?,?,?,?)
    """, [
        _safe(data["date"]), _safe(data["ticker"]), _safe(data["market"]),
        _safe(data.get("company_name")),
        _safe(data["from_signal"]), _safe(data["to_signal"]),
        _clean(_safe(data.get("close_price"))), _safe(data.get("best_strategy")),
        _clean(_safe(data.get("score"))),
        _clean(_safe(data.get("rsi"))), _clean(_safe(data.get("adx"))),
        _clean(_safe(data.get("macd"))),
        _safe(data.get("collected_at", _now_iso())),
    ])


def insert_strategy_results(date_str, ticker, strategy_rows, bh_row):
    """Batch-insert 12 strategy results + Buy & Hold benchmark for one ticker.

    strategy_rows: list of 12 dicts with keys matching strategy_results columns
    bh_row: dict for Buy & Hold benchmark
    """
    sql = """
        INSERT OR REPLACE INTO strategy_results
        (date, ticker, strategy_label, strategy_rank, is_benchmark,
         score, cagr, sharpe, sortino, calmar, max_dd,
         win_rate, n_trades, total_ret, profit_factor, expectancy,
         avg_win, avg_loss, final_equity)
        VALUES (?,?,?,?,?, ?,?,?,?,?,?, ?,?,?,?,?, ?,?,?)
    """
    stmts = []
    for r in strategy_rows:
        pf = r.get("profit_factor")
        if isinstance(pf, float) and (math.isinf(pf) or math.isnan(pf)):
            pf = None
        stmts.append((sql, [
            _safe(date_str), _safe(ticker), _safe(r["strategy_label"]),
            _safe(r.get("strategy_rank")),
            0,  # is_benchmark
            _clean(_safe(r.get("score"))), _clean(_safe(r.get("cagr"))),
            _clean(_safe(r.get("sharpe"))),
            _clean(_safe(r.get("sortino"))), _clean(_safe(r.get("calmar"))),
            _clean(_safe(r.get("max_dd"))),
            _clean(_safe(r.get("win_rate"))), _safe(r.get("n_trades")),
            _clean(_safe(r.get("total_ret"))),
            _clean(_safe(pf)), _clean(_safe(r.get("expectancy"))),
            _clean(_safe(r.get("avg_win"))), _clean(_safe(r.get("avg_loss"))),
            _clean(_safe(r.get("final_equity"))),
        ]))

    # Buy & Hold row
    if bh_row:
        stmts.append((sql, [
            _safe(date_str), _safe(ticker), "Buy & Hold", None,
            1,  # is_benchmark
            None, _clean(_safe(bh_row.get("cagr"))),
            _clean(_safe(bh_row.get("sharpe"))),
            _clean(_safe(bh_row.get("sortino"))), _clean(_safe(bh_row.get("calmar"))),
            _clean(_safe(bh_row.get("max_dd"))),
            None, _safe(bh_row.get("n_trades", 1)),
            _clean(_safe(bh_row.get("total_ret"))),
            None, None, None, None,
            _clean(_safe(bh_row.get("final_equity"))),
        ]))

    if stmts:
        execute_batch(stmts)


def insert_trade_log(date_str, ticker, strategy_label, trades):
    """Batch-insert trade log for best strategy.

    trades: list of dicts with keys: trade_date, action, price, shares, pnl
    """
    if not trades:
        return
    sql = """
        INSERT OR REPLACE INTO trade_log
        (date, ticker, strategy_label, trade_date, action, price, shares, pnl)
        VALUES (?,?,?,?,?,?,?,?)
    """
    stmts = [
        (sql, [
            _safe(date_str), _safe(ticker), _safe(strategy_label),
            _safe(t["trade_date"]), _safe(t["action"]),
            _clean(_safe(t.get("price"))), _safe(t.get("shares")),
            _clean(_safe(t.get("pnl"))),
        ])
        for t in trades
    ]
    if stmts:
        execute_batch(stmts)


# ── Statement builders (for deferred batch execution) ────────────────────

_SNAP_COLS = ("date, ticker, market, company_name, signal, close_price, market_cap, "
              "best_strategy, score, cagr, sharpe, sortino, max_dd, win_rate, "
              "current_signal_days, current_signal_type, "
              "avg_hold_days, avg_out_days, min_hold_days, max_hold_days, "
              "rsi, adx, pdi, mdi, macd, macd_signal, macd_direction, "
              "ema20, ema50, ema200, ema_state, "
              "obv_above_ema, roc21, williams_r, stochrsi_k, stochrsi_d, "
              "collected_at")
_SNAP_ONE = "(?,?,?,?,?,?,?, ?,?,?,?,?,?,?, ?,?, ?,?,?,?, ?,?,?,?,?,?,?, ?,?,?,?, ?,?,?,?,?, ?)"
_SNAP_NCOLS = 37  # number of columns


def _snapshot_args(data):
    """Return flat list of args for one snapshot row."""
    return [
        _safe(data["date"]), _safe(data["ticker"]), _safe(data["market"]),
        _safe(data.get("company_name")),
        _safe(data["signal"]), _clean(_safe(data.get("close_price"))),
        _clean(_safe(data.get("market_cap"))),
        _safe(data.get("best_strategy")), _clean(_safe(data.get("score"))),
        _clean(_safe(data.get("cagr"))), _clean(_safe(data.get("sharpe"))),
        _clean(_safe(data.get("sortino"))), _clean(_safe(data.get("max_dd"))),
        _clean(_safe(data.get("win_rate"))),
        _safe(data.get("current_signal_days")), _safe(data.get("current_signal_type")),
        _clean(_safe(data.get("avg_hold_days"))), _clean(_safe(data.get("avg_out_days"))),
        _safe(data.get("min_hold_days")), _safe(data.get("max_hold_days")),
        _clean(_safe(data.get("rsi"))), _clean(_safe(data.get("adx"))),
        _clean(_safe(data.get("pdi"))), _clean(_safe(data.get("mdi"))),
        _clean(_safe(data.get("macd"))), _clean(_safe(data.get("macd_signal"))),
        _safe(data.get("macd_direction")),
        _clean(_safe(data.get("ema20"))), _clean(_safe(data.get("ema50"))),
        _clean(_safe(data.get("ema200"))), _safe(data.get("ema_state")),
        1 if data.get("obv_above_ema") else (0 if data.get("obv_above_ema") is not None else None),
        _clean(_safe(data.get("roc21"))), _clean(_safe(data.get("williams_r"))),
        _clean(_safe(data.get("stochrsi_k"))), _clean(_safe(data.get("stochrsi_d"))),
        _safe(data.get("collected_at", _now_iso())),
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


_INFL_COLS = ("date, ticker, market, company_name, from_signal, to_signal, "
              "close_price, best_strategy, score, rsi, adx, macd, collected_at")
_INFL_ONE = "(?,?,?,?,?,?, ?,?,?,?,?,?,?)"
_INFL_NCOLS = 13


def _inflection_args(data):
    """Return flat list of args for one inflection row."""
    return [
        _safe(data["date"]), _safe(data["ticker"]), _safe(data["market"]),
        _safe(data.get("company_name")),
        _safe(data["from_signal"]), _safe(data["to_signal"]),
        _clean(_safe(data.get("close_price"))), _safe(data.get("best_strategy")),
        _clean(_safe(data.get("score"))),
        _clean(_safe(data.get("rsi"))), _clean(_safe(data.get("adx"))),
        _clean(_safe(data.get("macd"))),
        _safe(data.get("collected_at", _now_iso())),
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


def build_strategy_stmts(date_str, ticker, strategy_rows, bh_row):
    """Return a single (sql, args) multi-row INSERT for all strategies of one ticker.

    Packs 12 strategies + 1 Buy&Hold benchmark into one statement (13 value-tuples,
    19 columns × 13 = 247 bind params, well under SQLite's 999 limit).
    """
    _COLS = ("date, ticker, strategy_label, strategy_rank, is_benchmark, "
             "score, cagr, sharpe, sortino, calmar, max_dd, "
             "win_rate, n_trades, total_ret, profit_factor, expectancy, "
             "avg_win, avg_loss, final_equity")
    _ONE = "(?,?,?,?,?, ?,?,?,?,?,?, ?,?,?,?,?, ?,?,?)"

    all_args = []
    row_count = 0
    for r in strategy_rows:
        pf = r.get("profit_factor")
        if isinstance(pf, float) and (math.isinf(pf) or math.isnan(pf)):
            pf = None
        all_args.extend([
            _safe(date_str), _safe(ticker), _safe(r["strategy_label"]),
            _safe(r.get("strategy_rank")), 0,
            _clean(_safe(r.get("score"))), _clean(_safe(r.get("cagr"))),
            _clean(_safe(r.get("sharpe"))),
            _clean(_safe(r.get("sortino"))), _clean(_safe(r.get("calmar"))),
            _clean(_safe(r.get("max_dd"))),
            _clean(_safe(r.get("win_rate"))), _safe(r.get("n_trades")),
            _clean(_safe(r.get("total_ret"))),
            _clean(_safe(pf)), _clean(_safe(r.get("expectancy"))),
            _clean(_safe(r.get("avg_win"))), _clean(_safe(r.get("avg_loss"))),
            _clean(_safe(r.get("final_equity"))),
        ])
        row_count += 1
    if bh_row:
        all_args.extend([
            _safe(date_str), _safe(ticker), "Buy & Hold", None, 1,
            None, _clean(_safe(bh_row.get("cagr"))),
            _clean(_safe(bh_row.get("sharpe"))),
            _clean(_safe(bh_row.get("sortino"))), _clean(_safe(bh_row.get("calmar"))),
            _clean(_safe(bh_row.get("max_dd"))),
            None, _safe(bh_row.get("n_trades", 1)),
            _clean(_safe(bh_row.get("total_ret"))),
            None, None, None, None,
            _clean(_safe(bh_row.get("final_equity"))),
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
            _safe(date_str), _safe(ticker), _safe(strategy_label),
            _safe(t["trade_date"]), _safe(t["action"]),
            _clean(_safe(t.get("price"))), _safe(t.get("shares")),
            _clean(_safe(t.get("pnl"))),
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
    """Get full history for a single ticker: snapshots + inflections + stats."""
    rs = execute(
        "SELECT * FROM daily_snapshots WHERE ticker = ? ORDER BY date ASC",
        [ticker])
    snapshots = _rows_to_dicts(rs)

    rs = execute(
        "SELECT * FROM inflection_events WHERE ticker = ? ORDER BY date ASC",
        [ticker])
    inflections = _rows_to_dicts(rs)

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

    latest_data_dates = {
        "US": results[3].rows[0][0] if results[3].rows and results[3].rows[0][0] else None,
        "KR": results[4].rows[0][0] if results[4].rows and results[4].rows[0][0] else None,
    }

    ticker_counts = {}
    if latest_data_dates["US"]:
        ticker_counts["US"] = results[5].rows[0][0] if results[5].rows else 0
    if latest_data_dates["KR"]:
        ticker_counts["KR"] = results[6].rows[0][0] if results[6].rows else 0

    signal_dist = {}
    for rs in (results[7], results[8]):
        for row in rs.rows:
            sig, cnt = row[0], row[1]
            signal_dist[sig] = signal_dist.get(sig, 0) + cnt

    recent_inflections = results[9].rows[0][0] if results[9].rows else 0

    collecting_us = bool(results[10].rows)
    collecting_kr = bool(results[11].rows)

    return {
        "last_collection_us": last_collection_us,
        "last_collection_kr": last_collection_kr,
        "date_range": date_range,
        "signal_distribution": signal_dist,
        "ticker_counts": ticker_counts,
        "latest_data_dates": latest_data_dates,
        "recent_inflections": recent_inflections,
        "collecting": collecting_us or collecting_kr,
        "collecting_us": collecting_us,
        "collecting_kr": collecting_kr,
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
    If date_str is None, uses the most recent date available."""
    if not date_str:
        rs = execute(
            "SELECT MAX(date) FROM daily_snapshots WHERE ticker = ?", [ticker])
        date_str = rs.rows[0][0] if rs.rows and rs.rows[0][0] else None
        if not date_str:
            return {"snapshot": None, "strategies": [], "trades": [], "bh": None}

    # Snapshot
    rs = execute(
        "SELECT * FROM daily_snapshots WHERE ticker = ? AND date = ?",
        [ticker, date_str])
    snaps = _rows_to_dicts(rs)
    snapshot = snaps[0] if snaps else None

    # Strategy results (12 strategies, excluding B&H)
    rs = execute("""
        SELECT * FROM strategy_results
        WHERE ticker = ? AND date = ? AND is_benchmark = 0
        ORDER BY strategy_rank ASC
    """, [ticker, date_str])
    strategies = _rows_to_dicts(rs)

    # Buy & Hold
    rs = execute("""
        SELECT * FROM strategy_results
        WHERE ticker = ? AND date = ? AND is_benchmark = 1
    """, [ticker, date_str])
    bh_rows = _rows_to_dicts(rs)
    bh = bh_rows[0] if bh_rows else None

    # Trade log
    rs = execute("""
        SELECT * FROM trade_log
        WHERE ticker = ? AND date = ?
        ORDER BY trade_date ASC
    """, [ticker, date_str])
    trades = _rows_to_dicts(rs)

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

def _ensure_chart_cache_table():
    """Create chart_cache table if it doesn't exist (idempotent)."""
    try:
        execute(
            "CREATE TABLE IF NOT EXISTS chart_cache ("
            "  ticker TEXT NOT NULL, chart_b64 TEXT NOT NULL,"
            "  created_at TEXT NOT NULL, UNIQUE(ticker))", [])
    except Exception:
        pass


def save_chart_cache(ticker, chart_b64):
    """Cache a generated chart PNG (base64) for a ticker. Replaces existing."""
    try:
        execute(
            "INSERT OR REPLACE INTO chart_cache (ticker, chart_b64, created_at) "
            "VALUES (?, ?, ?)",
            [ticker, chart_b64, _now_iso()])
    except Exception:
        # Table may not exist yet — create and retry once
        try:
            _ensure_chart_cache_table()
            execute(
                "INSERT OR REPLACE INTO chart_cache (ticker, chart_b64, created_at) "
                "VALUES (?, ?, ?)",
                [ticker, chart_b64, _now_iso()])
        except Exception:
            pass  # Non-critical; chart still returned without caching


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

def get_collected_tickers(collection_date, market):
    """Return set of tickers already collected on the given date (by collected_at).

    Uses collected_at (not trading date) so weekend/holiday runs are correctly
    detected.
    """
    rs = execute(
        "SELECT DISTINCT ticker FROM daily_snapshots "
        "WHERE collected_at LIKE ? AND market = ?",
        [collection_date + "%", market])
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


def is_collection_running():
    """Check if any collection is currently in progress."""
    return is_market_collecting("US") or is_market_collecting("KR")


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


def get_lock_status():
    """Get lock status for all markets. Returns dict for health dashboard."""
    status = {}
    now = datetime.now()
    for mkt in ("US", "KR"):
        rs = execute(
            "SELECT locked_at, locked_by, expires_at FROM collection_locks WHERE market = ?",
            [mkt])
        if not rs.rows:
            status[mkt] = {"locked": False, "age_minutes": None, "locked_by": None}
            continue

        locked_at_str, locked_by, expires_at_str = rs.rows[0]
        try:
            locked_at = datetime.strptime(locked_at_str, "%Y-%m-%d %H:%M:%S")
            expires_at = datetime.strptime(expires_at_str, "%Y-%m-%d %H:%M:%S")
            age_secs = (now - locked_at).total_seconds()
            is_active = expires_at > now
            status[mkt] = {
                "locked": is_active,
                "age_minutes": round(age_secs / 60, 1),
                "locked_by": locked_by,
                "expires_at": expires_at_str,
            }
        except ValueError:
            status[mkt] = {"locked": False, "age_minutes": None, "locked_by": None}
    return status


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

def query_data_coverage(lookback_days=30):
    """Compute data coverage over last N days. Returns per-market stats."""
    today = date.today()

    # Generate expected weekday dates
    expected_dates = []
    for i in range(lookback_days):
        d = today - timedelta(days=i)
        if d.weekday() < 5:  # Mon-Fri
            expected_dates.append(d.strftime("%Y-%m-%d"))

    result = {}
    for mkt in ("US", "KR"):
        rs = execute("""
            SELECT date, COUNT(*) as cnt FROM daily_snapshots
            WHERE market = ? AND date >= ?
            GROUP BY date
        """, [mkt, expected_dates[-1] if expected_dates else today.strftime("%Y-%m-%d")])
        rows_map = {r[0]: r[1] for r in rs.rows}

        dates_present = [d for d in expected_dates if d in rows_map]
        dates_missing = [d for d in expected_dates if d not in rows_map]
        incomplete = [{"date": d, "count": rows_map[d]}
                      for d in dates_present if rows_map[d] < 80]

        coverage_pct = (
            (len(dates_present) / len(expected_dates) * 100)
            if expected_dates else 0
        )

        result[mkt] = {
            "expected_days": len(expected_dates),
            "dates_present": dates_present,
            "dates_missing": dates_missing,
            "incomplete_dates": incomplete,
            "ticker_counts_by_date": {d: rows_map.get(d, 0) for d in dates_present},
            "coverage_pct": round(coverage_pct, 1),
        }

    return result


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


def _query_collection_health():
    """Get collection stats for the last 7 days."""
    week_ago = (date.today() - timedelta(days=7)).strftime("%Y-%m-%d")
    rs = execute("""
        SELECT COUNT(*) as runs,
               AVG(duration_secs) as avg_dur,
               AVG(CASE WHEN tickers_target > 0
                   THEN tickers_failed * 100.0 / tickers_target ELSE 0 END) as avg_fail
        FROM collection_runs
        WHERE run_date >= ? AND status = 'completed'
    """, [week_ago])
    row = rs.rows[0] if rs.rows else None

    return {
        "last_7_days_runs": (row[0] or 0) if row else 0,
        "avg_duration_secs": round((row[1] or 0), 1) if row else 0,
        "avg_fail_rate_pct": round((row[2] or 0), 1) if row else 0,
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

    # 1. Get all snapshots for ref_date
    snap_sql = "SELECT * FROM daily_snapshots WHERE date = ?"
    snap_params = [ref_date]
    if market and market.upper() != "ALL":
        snap_sql += " AND market = ?"
        snap_params.append(market.upper())
    snap_sql += " ORDER BY score DESC"

    rs = execute(snap_sql, snap_params)
    snapshots = _rows_to_dicts(rs)

    # 2. Get all flips within lookback window
    flip_sql = ("SELECT ticker, date, from_signal, to_signal "
                 "FROM inflection_events WHERE date BETWEEN ? AND ?")
    flip_params = [start_date, ref_date]
    if market and market.upper() != "ALL":
        flip_sql += " AND market = ?"
        flip_params.append(market.upper())
    flip_sql += " ORDER BY date DESC"

    rs = execute(flip_sql, flip_params)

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

#!/usr/bin/env python3
"""
migrate_data.py — One-time migration from local SQLite to Turso.
================================================================
Reads all data from a local Signal Pro Batch SQLite database and
inserts it into the Turso cloud database in batches.

Usage:
  TURSO_DATABASE_URL=... TURSO_AUTH_TOKEN=... python scripts/migrate_data.py

  Or with custom local DB path:
  python scripts/migrate_data.py --local-db /path/to/signals.db

Default local DB path: ../Signal Pro Batch/data/signals.db
"""

import sys
import os
import argparse
import sqlite3
import time

# ── Fix imports: add project root to sys.path so `lib.*` works ───────────
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import libsql_client
from lib.turso_db import init_db, get_client


# ── Table definitions ────────────────────────────────────────────────────────
# Each entry: (table_name, column_names_excluding_id)
# The column order must match the local SQLite schema.
# We exclude `id` (autoincrement) and let Turso generate new IDs.

TABLES = [
    # 1. daily_snapshots
    ("daily_snapshots", [
        "date", "ticker", "market", "company_name", "signal", "close_price",
        "market_cap", "best_strategy", "score", "cagr", "sharpe", "sortino",
        "max_dd", "win_rate", "current_signal_days", "current_signal_type",
        "avg_hold_days", "avg_out_days", "min_hold_days", "max_hold_days",
        "rsi", "adx", "pdi", "mdi", "macd", "macd_signal", "macd_direction",
        "ema20", "ema50", "ema200", "ema_state", "obv_above_ema", "roc21",
        "williams_r", "stochrsi_k", "stochrsi_d", "collected_at",
    ]),
    # 2. inflection_events
    ("inflection_events", [
        "date", "ticker", "market", "company_name", "from_signal", "to_signal",
        "close_price", "best_strategy", "score", "rsi", "adx", "macd",
        "collected_at",
    ]),
    # 3. strategy_results
    ("strategy_results", [
        "date", "ticker", "strategy_label", "strategy_rank", "is_benchmark",
        "score", "cagr", "sharpe", "sortino", "calmar", "max_dd",
        "win_rate", "n_trades", "total_ret", "profit_factor", "expectancy",
        "avg_win", "avg_loss", "final_equity",
    ]),
    # 4. trade_log
    ("trade_log", [
        "date", "ticker", "strategy_label", "trade_date", "action",
        "price", "shares", "pnl",
    ]),
    # 5. collection_runs
    ("collection_runs", [
        "run_date", "started_at", "finished_at", "market", "tickers_target",
        "tickers_processed", "tickers_failed", "inflections_found",
        "duration_secs", "status",
    ]),
    # 6. failed_tickers
    ("failed_tickers", [
        "run_date", "market", "ticker", "error_message", "retry_count",
        "retry_success", "created_at",
    ]),
    # 7. market_cap_cache
    ("market_cap_cache", [
        "ticker", "market", "market_cap", "updated_at",
    ]),
    # 8. audit_results
    ("audit_results", [
        "audit_date", "audit_type", "started_at", "finished_at",
        "missing_dates_us", "missing_dates_kr", "coverage_pct_us",
        "coverage_pct_kr", "stale_locks_found", "stale_locks_cleaned",
        "failed_tickers_summary", "actions_taken", "status",
    ]),
]

BATCH_SIZE = 500


def _safe_value(v):
    """Convert Python values to Turso-safe types."""
    if v is None:
        return None
    if isinstance(v, float):
        import math
        if math.isnan(v) or math.isinf(v):
            return None
    return v


def migrate_table(local_conn, turso_client, table_name, columns):
    """Migrate a single table from local SQLite to Turso."""
    col_list = ", ".join(columns)
    placeholders = ", ".join("?" for _ in columns)

    # Check if table exists in local DB
    cursor = local_conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,))
    if not cursor.fetchone():
        print(f"  Skipping {table_name}: table not found in local DB")
        return 0

    # Count rows in local
    cursor = local_conn.execute(f"SELECT COUNT(*) FROM {table_name}")
    total_rows = cursor.fetchone()[0]

    if total_rows == 0:
        print(f"  Migrating {table_name}: 0 rows (empty)")
        return 0

    print(f"  Migrating {table_name}: {total_rows} rows...", end=" ", flush=True)

    # Read all rows from local (excluding id column)
    cursor = local_conn.execute(f"SELECT {col_list} FROM {table_name}")
    rows = cursor.fetchall()

    # Batch insert into Turso
    insert_sql = f"INSERT OR REPLACE INTO {table_name} ({col_list}) VALUES ({placeholders})"
    migrated = 0

    for batch_start in range(0, len(rows), BATCH_SIZE):
        batch = rows[batch_start:batch_start + BATCH_SIZE]
        stmts = [
            libsql_client.Statement(insert_sql, [_safe_value(v) for v in row])
            for row in batch
        ]
        turso_client.batch(stmts)
        migrated += len(batch)

    print(f"done ({migrated} rows)")
    return migrated


def verify_counts(local_conn, turso_client, table_name):
    """Verify row counts match between local and Turso."""
    # Check if table exists locally
    cursor = local_conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,))
    if not cursor.fetchone():
        return 0, 0

    cursor = local_conn.execute(f"SELECT COUNT(*) FROM {table_name}")
    local_count = cursor.fetchone()[0]

    rs = turso_client.execute(f"SELECT COUNT(*) FROM {table_name}")
    turso_count = rs.rows[0][0] if rs.rows else 0

    return local_count, turso_count


def main():
    parser = argparse.ArgumentParser(
        description="Migrate local SQLite data to Turso")
    parser.add_argument(
        "--local-db", type=str, default=None,
        help="Path to local signals.db (default: ../Signal Pro Batch/data/signals.db)")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Only show row counts, don't actually migrate")
    args = parser.parse_args()

    # Resolve local DB path
    if args.local_db:
        db_path = args.local_db
    else:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        db_path = os.path.join(script_dir, "..", "..", "Signal Pro Batch", "data", "signals.db")

    db_path = os.path.abspath(db_path)

    if not os.path.exists(db_path):
        print(f"ERROR: Local database not found at: {db_path}")
        print("Use --local-db to specify the correct path.")
        sys.exit(1)

    # Validate env vars
    if not os.environ.get("TURSO_DATABASE_URL"):
        print("ERROR: TURSO_DATABASE_URL not set.")
        sys.exit(1)
    if not os.environ.get("TURSO_AUTH_TOKEN"):
        print("ERROR: TURSO_AUTH_TOKEN not set.")
        sys.exit(1)

    print(f"Local DB: {db_path}")
    print(f"Turso DB: {os.environ['TURSO_DATABASE_URL']}")
    print()

    # Open local SQLite
    local_conn = sqlite3.connect(db_path)
    local_conn.row_factory = None  # Use tuple rows for efficiency

    if args.dry_run:
        print("=== DRY RUN: Row counts only ===\n")
        for table_name, columns in TABLES:
            cursor = local_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table_name,))
            if not cursor.fetchone():
                print(f"  {table_name}: not found in local DB")
                continue
            cursor = local_conn.execute(f"SELECT COUNT(*) FROM {table_name}")
            count = cursor.fetchone()[0]
            print(f"  {table_name}: {count} rows")
        local_conn.close()
        return

    # Initialize Turso schema
    print("Initializing Turso schema...")
    init_db()
    print("Schema ready.\n")

    # Connect to Turso for batch operations
    turso_client = get_client()

    print("=== Starting Migration ===\n")
    t0 = time.time()
    total_migrated = 0

    try:
        for table_name, columns in TABLES:
            count = migrate_table(local_conn, turso_client, table_name, columns)
            total_migrated += count
    except Exception as e:
        print(f"\nERROR during migration: {e}")
        local_conn.close()
        turso_client.close()
        sys.exit(1)

    elapsed = time.time() - t0

    # Verify row counts
    print(f"\n=== Verification ===\n")
    all_match = True
    for table_name, columns in TABLES:
        local_count, turso_count = verify_counts(local_conn, turso_client, table_name)
        status = "OK" if local_count == turso_count else "MISMATCH"
        if local_count != turso_count:
            all_match = False
        # Only show tables that have data or mismatches
        if local_count > 0 or turso_count > 0:
            print(f"  {table_name}: local={local_count}, turso={turso_count} [{status}]")

    local_conn.close()
    turso_client.close()

    print(f"\n=== Migration Summary ===")
    print(f"  Total rows migrated: {total_migrated}")
    print(f"  Duration: {elapsed:.1f}s")
    print(f"  Verification: {'ALL OK' if all_match else 'MISMATCHES FOUND'}")

    if not all_match:
        print("\nWARNING: Some row counts don't match. This may be due to:")
        print("  - UNIQUE constraint conflicts (INSERT OR REPLACE deduplicates)")
        print("  - Tables that already had data in Turso")
        print("  Re-run migration or check specific tables.")
        sys.exit(1)


if __name__ == "__main__":
    main()

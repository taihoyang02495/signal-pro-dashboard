#!/usr/bin/env python3
"""
purge_old.py — Delete records older than N days from Turso.
===========================================================
Simple script called by the purge GitHub Actions workflow.
Removes old data from all signal tables to keep the database lean.

Usage:
  TURSO_DATABASE_URL=... TURSO_AUTH_TOKEN=... python scripts/purge_old.py
  TURSO_DATABASE_URL=... TURSO_AUTH_TOKEN=... python scripts/purge_old.py --days 90

Default: 180 days (6 months).
"""

import sys
import os
import argparse

# ── Fix imports: add project root to sys.path so `lib.*` works ───────────
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib.turso_db import purge_old_records


def main():
    parser = argparse.ArgumentParser(
        description="Purge old records from Turso database")
    parser.add_argument(
        "--days", type=int, default=180,
        help="Delete records older than N days (default: 180)")
    args = parser.parse_args()

    # Validate env vars
    if not os.environ.get("TURSO_DATABASE_URL"):
        print("ERROR: TURSO_DATABASE_URL not set.")
        sys.exit(1)
    if not os.environ.get("TURSO_AUTH_TOKEN"):
        print("ERROR: TURSO_AUTH_TOKEN not set.")
        sys.exit(1)

    print(f"Purging records older than {args.days} days...")

    deleted = purge_old_records(days=args.days)

    if deleted > 0:
        print(f"Purged {deleted} old records from Turso.")
    else:
        print("No records to purge.")


if __name__ == "__main__":
    main()

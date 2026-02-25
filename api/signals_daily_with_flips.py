"""
signals_daily_with_flips.py — GET /api/signals/daily-with-flips
Returns all snapshots for a given date, enriched with recent signal flip info.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from datetime import date
from lib.turso_db import query_snapshots_with_flips

app = Flask(__name__)


@app.route("/api/signals/daily-with-flips")
def handler():
    try:
        ref_date = request.args.get("ref_date")
        market = request.args.get("market", "ALL").upper()
        flip_days = int(request.args.get("flip_days", 10))

        if not ref_date:
            ref_date = date.today().strftime("%Y-%m-%d")

        rows = query_snapshots_with_flips(
            ref_date=ref_date,
            market=market,
            lookback_biz_days=flip_days,
        )
        return jsonify(rows)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

"""
signals_daily.py — GET /api/signals/daily
Returns daily signal snapshots filtered by market, date range, and signal.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from lib.turso_db import query_snapshots

app = Flask(__name__)


@app.route("/api/signals/daily")
def handler():
    try:
        market = request.args.get("market", "ALL").upper()
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        signal = request.args.get("signal")

        rows = query_snapshots(
            market=market,
            start_date=start_date,
            end_date=end_date,
            signal=signal,
        )
        return jsonify(rows)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

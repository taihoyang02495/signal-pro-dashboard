"""
signals_available_dates.py — GET /api/signals/available-dates
Returns distinct dates that have signal data, newest first.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from lib.turso_db import query_available_dates

app = Flask(__name__)


@app.route("/api/signals/available-dates")
def handler():
    try:
        market = request.args.get("market", "ALL").upper()
        limit = int(request.args.get("limit", 20))

        dates = query_available_dates(market=market, limit=limit)
        return jsonify(dates)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

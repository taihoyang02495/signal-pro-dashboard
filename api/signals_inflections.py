"""
signals_inflections.py — GET /api/signals/inflections
Returns inflection (signal flip) events filtered by market, date range, direction.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from lib.turso_db import query_inflections

app = Flask(__name__)


@app.route("/api/signals/inflections")
def handler():
    try:
        market = request.args.get("market", "ALL").upper()
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        direction = request.args.get("direction")

        rows = query_inflections(
            market=market,
            start_date=start_date,
            end_date=end_date,
            direction=direction,
        )
        return jsonify(rows)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

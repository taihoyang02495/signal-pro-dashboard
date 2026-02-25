"""
signals_ticker.py — GET /api/signals/ticker/<ticker>
Returns full signal history for a single ticker (snapshots + inflections + stats).
Vercel regex route passes ticker as query param: ?ticker=AAPL
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from lib.turso_db import query_ticker_history

app = Flask(__name__)


@app.route("/api/signals/ticker")
def handler():
    try:
        ticker = request.args.get("ticker", "").strip().upper()
        if not ticker:
            return jsonify({"error": "No ticker provided"}), 400

        data = query_ticker_history(ticker=ticker)
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

"""
ticker_full.py — GET /api/ticker/<ticker>/full
Full DB data for one ticker: snapshot + 12 strategies + B&H + trade log.
Vercel regex route passes ticker as query param: ?ticker=AAPL
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from lib.turso_db import query_ticker_full

app = Flask(__name__)


@app.route("/api/ticker/full")
def handler():
    try:
        ticker = request.args.get("ticker", "").strip().upper()
        if not ticker:
            return jsonify({"error": "No ticker provided"}), 400

        date_str = request.args.get("date")  # optional, defaults to latest

        db_data = query_ticker_full(ticker=ticker, date_str=date_str)

        if not db_data.get("snapshot"):
            return jsonify({"found": False, "ticker": ticker}), 404

        return jsonify({
            "found": True,
            "ticker": ticker,
            "data_date": db_data.get("data_date"),
            "snapshot": db_data["snapshot"],
            "strategies": db_data["strategies"],
            "bh": db_data["bh"],
            "trades": db_data["trades"],
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

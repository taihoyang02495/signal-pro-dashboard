"""
signals_strategy_ranking.py — GET /api/signals/strategy-ranking
Returns which strategies are ranked #1 most often across tickers on a given date.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from lib.turso_db import query_best_strategy_ranking

app = Flask(__name__)


@app.route("/api/signals/strategy-ranking")
def handler():
    try:
        date_str = request.args.get("date")
        market = request.args.get("market", "ALL")

        if not date_str:
            return jsonify({"error": "date parameter required"}), 400

        results = query_best_strategy_ranking(date_str=date_str, market=market)
        return jsonify(results)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

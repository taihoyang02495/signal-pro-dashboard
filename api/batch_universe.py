"""
batch_universe.py — GET /api/batch/universe
Returns dynamically-sorted stock universe (cached daily, rebuilt lazily).
Supports ?market=US (default) or ?market=KR for Korean stocks.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from lib.universe_builder import get_universe

app = Flask(__name__)


@app.route("/api/batch/universe")
def universe():
    n = int(request.args.get("n", 100))
    market = request.args.get("market", "US").upper()

    data = get_universe(market)

    tickers = data["tickers"][:n]
    names = {t: data["names"].get(t, "") for t in tickers}

    return jsonify({
        "tickers": tickers,
        "names": names,
        "market": market,
        "total_available": data["total_available"],
        "resolved_count": data.get("resolved_count", 0),
        "built_at": data["built_at"],
        "from_cache": data["from_cache"],
    })

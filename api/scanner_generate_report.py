"""
scanner_generate_report.py — POST /api/scanner/generate-report
Generates a report from Turso DB data (fast path — no backtesting).
Returns JSON data; the frontend renders it.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from datetime import date
from lib.turso_db import query_snapshots_with_flips, query_available_dates

app = Flask(__name__)


@app.route("/api/scanner/generate-report", methods=["POST"])
def handler():
    try:
        data = request.get_json(force=True) if request.data else {}
        ref_date = data.get("ref_date")
        market = str(data.get("market", "ALL")).upper()
        lookback = int(data.get("lookback", 10))

        # Use latest available date if not specified
        if not ref_date:
            dates = query_available_dates(market=market, limit=1)
            ref_date = dates[0] if dates else date.today().strftime("%Y-%m-%d")

        # Query snapshots enriched with flip info
        rows = query_snapshots_with_flips(
            ref_date=ref_date,
            market=market,
            lookback_biz_days=lookback,
        )

        # Separate inflections from regular entries
        inflections = [r for r in rows if r.get("flip_from") is not None]
        total = len(rows)
        buy_count = sum(1 for r in rows if r.get("signal") == "BUY")
        sell_count = sum(1 for r in rows if r.get("signal") == "SELL")

        return jsonify({
            "status": "completed",
            "mode": "db-backed",
            "ref_date": ref_date,
            "market": market,
            "lookback": lookback,
            "total_tickers": total,
            "buy_count": buy_count,
            "sell_count": sell_count,
            "inflection_count": len(inflections),
            "rows": rows,
            "inflections": inflections,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

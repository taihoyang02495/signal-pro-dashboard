"""
scanner_api.py — Consolidated scanner API endpoints.
Merges: scanner_generate_report, scanner_reports, scanner_report
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from datetime import date
from lib.turso_db import (
    query_snapshots_with_flips, query_available_dates,
    list_reports, get_report,
)

app = Flask(__name__)


# ── POST /api/scanner/generate-report ───────────────────────────────────────
@app.route("/api/scanner/generate-report", methods=["POST"])
def generate_report():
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


# ── GET /api/scanner/reports ────────────────────────────────────────────────
@app.route("/api/scanner/reports")
def reports():
    try:
        market = request.args.get("market")
        limit = int(request.args.get("limit", 50))

        reports = list_reports(market=market, limit=limit)
        return jsonify(reports)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/scanner/report?id=<filename> ───────────────────────────────────
@app.route("/api/scanner/report/<report_id>")
@app.route("/api/scanner/report")
def report(report_id=None):
    try:
        filename = (report_id or request.args.get("id", "")).strip()
        if not filename:
            return jsonify({"error": "No report id provided"}), 400

        # Security: reject path traversal attempts
        if ".." in filename or "/" in filename:
            return jsonify({"error": "Invalid filename"}), 400

        report = get_report(filename)
        if not report:
            return jsonify({"error": "Report not found"}), 404

        html = report.get("report_html", "")
        if not html:
            return jsonify({"error": "Report content is empty"}), 404

        return html, 200, {"Content-Type": "text/html"}
    except Exception as e:
        return jsonify({"error": str(e)}), 500

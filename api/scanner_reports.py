"""
scanner_reports.py — GET /api/scanner/reports
Lists all saved report metadata from Turso DB.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from lib.turso_db import list_reports

app = Flask(__name__)


@app.route("/api/scanner/reports")
def handler():
    try:
        market = request.args.get("market")
        limit = int(request.args.get("limit", 50))

        reports = list_reports(market=market, limit=limit)
        return jsonify(reports)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

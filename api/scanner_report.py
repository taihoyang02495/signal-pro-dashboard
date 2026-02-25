"""
scanner_report.py — GET /api/scanner/report/<id>
Serves a specific saved report by filename (passed as ?id=...).
Returns HTML content from Turso DB.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from lib.turso_db import get_report

app = Flask(__name__)


@app.route("/api/scanner/report")
def handler():
    try:
        filename = request.args.get("id", "").strip()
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

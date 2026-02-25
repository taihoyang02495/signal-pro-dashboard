"""
signals_health.py — GET /api/signals/health
Returns comprehensive health data: coverage, data gaps, failed tickers, lock status.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify
from lib.turso_db import query_health_summary

app = Flask(__name__)


@app.route("/api/signals/health")
def handler():
    try:
        data = query_health_summary()
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

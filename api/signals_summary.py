"""
signals_summary.py — GET /api/signals/summary
Returns overview: per-market last collection, date range, signal distribution.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from lib.turso_db import query_summary

app = Flask(__name__)


@app.route("/api/signals/summary")
def handler():
    try:
        data = query_summary()
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

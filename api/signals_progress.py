"""
signals_progress.py — GET /api/signals/progress
Returns real-time collection progress for US and KR markets.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify
from lib.turso_db import read_progress

app = Flask(__name__)


@app.route("/api/signals/progress")
def handler():
    try:
        us_progress = read_progress("US")
        kr_progress = read_progress("KR")

        # Determine if collection is active based on progress status
        us_collecting = (us_progress or {}).get("status") == "running"
        kr_collecting = (kr_progress or {}).get("status") == "running"

        return jsonify({
            "US": {"collecting": us_collecting, "progress": us_progress},
            "KR": {"collecting": kr_collecting, "progress": kr_progress},
            "any_collecting": us_collecting or kr_collecting,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

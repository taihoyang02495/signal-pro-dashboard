"""
health.py — GET /api/health
Simple health check endpoint. Tests Turso DB connectivity.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify
from datetime import datetime

app = Flask(__name__)


@app.route("/api/health")
def handler():
    status = "ok"
    db_status = "unknown"
    db_error = None

    try:
        from lib.turso_db import get_client
        client = get_client()
        try:
            rs = client.execute("SELECT 1")
            if rs.rows and rs.rows[0][0] == 1:
                db_status = "connected"
            else:
                db_status = "unexpected_response"
        finally:
            client.close()
    except Exception as e:
        db_status = "error"
        db_error = str(e)
        status = "degraded"

    resp = {
        "status": status,
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "database": {
            "status": db_status,
        },
    }

    if db_error:
        resp["database"]["error"] = db_error

    return jsonify(resp)

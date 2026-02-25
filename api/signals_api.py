"""
signals_api.py — Consolidated signals API endpoints.
Merges: signals_daily, signals_inflections, signals_ticker, signals_summary,
        signals_available_dates, signals_daily_with_flips, signals_health,
        signals_company_names, signals_progress, signals_strategy_ranking
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from datetime import date
from lib.turso_db import (
    query_snapshots, query_inflections, query_ticker_history,
    query_summary, query_available_dates, query_snapshots_with_flips,
    query_health_summary, read_progress, query_best_strategy_ranking,
)
from lib.batch_signal import US_COMPANY_NAMES, KR_COMPANY_NAMES

app = Flask(__name__)


# ── GET /api/signals/daily ──────────────────────────────────────────────────
@app.route("/api/signals/daily")
def daily():
    try:
        market = request.args.get("market", "ALL").upper()
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        signal = request.args.get("signal")

        rows = query_snapshots(
            market=market,
            start_date=start_date,
            end_date=end_date,
            signal=signal,
        )
        return jsonify(rows)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/inflections ────────────────────────────────────────────
@app.route("/api/signals/inflections")
def inflections():
    try:
        market = request.args.get("market", "ALL").upper()
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        direction = request.args.get("direction")

        rows = query_inflections(
            market=market,
            start_date=start_date,
            end_date=end_date,
            direction=direction,
        )
        return jsonify(rows)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/ticker?ticker=AAPL ─────────────────────────────────────
@app.route("/api/signals/ticker/<path:tkr>")
@app.route("/api/signals/ticker")
def ticker(tkr=None):
    try:
        ticker = (tkr or request.args.get("ticker", "")).strip().upper()
        if not ticker:
            return jsonify({"error": "No ticker provided"}), 400

        data = query_ticker_history(ticker=ticker)
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/summary ────────────────────────────────────────────────
@app.route("/api/signals/summary")
def summary():
    try:
        data = query_summary()
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/available-dates ────────────────────────────────────────
@app.route("/api/signals/available-dates")
def available_dates():
    try:
        market = request.args.get("market", "ALL").upper()
        limit = int(request.args.get("limit", 20))

        dates = query_available_dates(market=market, limit=limit)
        return jsonify(dates)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/daily-with-flips ───────────────────────────────────────
@app.route("/api/signals/daily-with-flips")
def daily_with_flips():
    try:
        ref_date = request.args.get("ref_date")
        market = request.args.get("market", "ALL").upper()
        flip_days = int(request.args.get("flip_days", 10))

        if not ref_date:
            ref_date = date.today().strftime("%Y-%m-%d")

        rows = query_snapshots_with_flips(
            ref_date=ref_date,
            market=market,
            lookback_biz_days=flip_days,
        )
        return jsonify(rows)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/health ─────────────────────────────────────────────────
@app.route("/api/signals/health")
def health():
    try:
        data = query_health_summary()
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/company-names ──────────────────────────────────────────
@app.route("/api/signals/company-names")
def company_names():
    try:
        names = dict(KR_COMPANY_NAMES)
        names.update(US_COMPANY_NAMES)
        return jsonify(names)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/progress ───────────────────────────────────────────────
@app.route("/api/signals/progress")
def progress():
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


# ── GET /api/signals/strategy-ranking ───────────────────────────────────────
@app.route("/api/signals/strategy-ranking")
def strategy_ranking():
    try:
        date_str = request.args.get("date")
        market = request.args.get("market", "ALL")

        if not date_str:
            return jsonify({"error": "date parameter required"}), 400

        results = query_best_strategy_ranking(date_str=date_str, market=market)
        return jsonify(results)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/health ───────────────────────────────────────────────────────
@app.route("/api/health")
def health_check():
    try:
        from lib.turso_db import execute
        from datetime import datetime
        rs = execute("SELECT 1")
        connected = bool(rs.rows and rs.rows[0][0] == 1)
        return jsonify({
            "status": "ok" if connected else "degraded",
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "database": "connected" if connected else "error",
        })
    except Exception as e:
        return jsonify({"status": "degraded", "error": str(e)}), 500

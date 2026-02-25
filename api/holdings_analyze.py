"""
holdings_analyze.py — GET /api/holdings/analyze
Analyzes a list of tickers using Turso DB data (instant) or live processing (fallback).
Params: tickers (comma-separated), ref_date (optional), market (optional)
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from datetime import date, timedelta
from lib.turso_db import (
    query_available_dates, query_ticker_full, get_client, _rows_to_dicts,
)
from lib.batch_signal import US_COMPANY_NAMES, KR_COMPANY_NAMES

app = Flask(__name__)


@app.route("/api/holdings/analyze")
def handler():
    try:
        tickers_str = request.args.get("tickers", "")
        ref_date = request.args.get("ref_date")

        if not tickers_str:
            return jsonify({"error": "No tickers provided"}), 400

        tickers = [t.strip().upper() for t in tickers_str.split(",") if t.strip()]
        if not tickers:
            return jsonify({"error": "No valid tickers"}), 400

        # If no ref_date specified, use latest available date from DB
        if not ref_date:
            dates = query_available_dates(limit=1)
            ref_date = dates[0] if dates else date.today().strftime("%Y-%m-%d")

        # Load company names
        all_names = dict(KR_COMPANY_NAMES)
        all_names.update(US_COMPANY_NAMES)

        results = []
        failed = []

        client = get_client()
        try:
            for ticker in tickers:
                # Try DB first: query snapshot for ref_date
                rs = client.execute(
                    "SELECT * FROM daily_snapshots WHERE ticker = ? AND date = ?",
                    [ticker, ref_date])
                snaps = _rows_to_dicts(rs)
                row_dict = snaps[0] if snaps else None

                if row_dict:
                    # Check for recent inflection
                    rs2 = client.execute("""
                        SELECT date, from_signal, to_signal FROM inflection_events
                        WHERE ticker = ? AND date BETWEEN date(?, '-14 days') AND ?
                        ORDER BY date DESC LIMIT 1
                    """, [ticker, ref_date, ref_date])
                    flip_rows = _rows_to_dicts(rs2)
                    flip = flip_rows[0] if flip_rows else None

                    entry = {
                        "ticker": ticker,
                        "company_name": row_dict.get("company_name") or all_names.get(ticker, ""),
                        "signal": row_dict.get("signal", "—"),
                        "close": row_dict.get("close_price"),
                        "best_strategy": row_dict.get("best_strategy", "—"),
                        "score": row_dict.get("score"),
                        "cagr": row_dict.get("cagr"),
                        "sharpe": row_dict.get("sharpe"),
                        "sortino": row_dict.get("sortino"),
                        "max_dd": row_dict.get("max_dd"),
                        "win_rate": row_dict.get("win_rate"),
                        "rsi": row_dict.get("rsi"),
                        "adx": row_dict.get("adx"),
                        "macd": row_dict.get("macd"),
                        "macd_direction": row_dict.get("macd_direction"),
                        "ema20": row_dict.get("ema20"),
                        "ema50": row_dict.get("ema50"),
                        "ema200": row_dict.get("ema200"),
                        "ema_state": row_dict.get("ema_state"),
                        "current_signal_days": row_dict.get("current_signal_days"),
                        "current_signal_type": row_dict.get("current_signal_type"),
                        "market": row_dict.get("market"),
                        "source": "db",
                        "has_transition": flip is not None,
                        "flip_from": flip.get("from_signal") if flip else None,
                        "flip_to": flip.get("to_signal") if flip else None,
                        "flip_date": flip.get("date") if flip else None,
                    }
                    results.append(entry)
                else:
                    # Not in DB — mark as not found
                    results.append({
                        "ticker": ticker,
                        "company_name": all_names.get(ticker, ""),
                        "signal": "—",
                        "close": None,
                        "score": None,
                        "source": "not_found",
                        "has_transition": False,
                        "flip_from": None,
                        "flip_to": None,
                        "flip_date": None,
                        "market": "KR" if ticker.endswith((".KS", ".KQ")) else "US",
                    })
                    failed.append(ticker)
        finally:
            client.close()

        return jsonify({
            "results": results,
            "charts": {},
            "failed": failed,
            "ref_date": ref_date,
            "total": len(tickers),
            "found": len(tickers) - len(failed),
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

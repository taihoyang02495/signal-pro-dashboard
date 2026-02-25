"""
ticker_quick.py — GET /api/ticker/<ticker>/quick
DB-only fast lookup from daily_snapshots.
Vercel regex route passes ticker as query param: ?ticker=AAPL
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from lib.turso_db import query_ticker_history
from lib.batch_signal import US_COMPANY_NAMES, KR_COMPANY_NAMES

app = Flask(__name__)


@app.route("/api/ticker/quick")
def handler():
    try:
        ticker = request.args.get("ticker", "").strip().upper()
        if not ticker:
            return jsonify({"error": "No ticker provided"}), 400

        all_names = dict(KR_COMPANY_NAMES)
        all_names.update(US_COMPANY_NAMES)

        history = query_ticker_history(ticker=ticker)
        snapshots = history.get("snapshots", [])
        inflections = history.get("inflections", [])

        if not snapshots:
            return jsonify({"found": False, "ticker": ticker})

        current = snapshots[-1]
        company_name = all_names.get(ticker, "")
        if not company_name:
            ticker_base = ticker.replace(".KS", "").replace(".KQ", "")
            company_name = all_names.get(ticker_base, "")

        # Build signal history for timeline (last 60 entries)
        signal_history = []
        for s in snapshots[-60:]:
            signal_history.append({
                "date": s.get("date", ""),
                "signal": s.get("signal", ""),
            })

        return jsonify({
            "found": True,
            "ticker": ticker,
            "company_name": company_name,
            "signal": current.get("signal", ""),
            "score": current.get("score"),
            "cagr": current.get("cagr"),
            "sharpe": current.get("sharpe"),
            "sortino": current.get("sortino"),
            "max_dd": current.get("max_dd"),
            "win_rate": current.get("win_rate"),
            "close": current.get("close_price"),
            "ref_date": current.get("date", ""),
            "best_strategy": current.get("best_strategy", ""),
            "market": current.get("market", "KR" if ticker.endswith((".KS", ".KQ")) else "US"),
            "history": signal_history,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

"""
batch_api.py — Consolidated batch API endpoints.
Merges: batch_scan_ticker, batch_universe
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
import numpy as np
import yfinance as yf
from datetime import date, timedelta

from lib.signal_pro import process_ticker
from lib.batch_signal import (
    compute_signal_series, detect_transitions, _map_signal,
    generate_inflection_chart, fig_to_base64,
)
from lib.helpers import _safe
from lib.universe_builder import get_universe, US_NAMES, KR_NAMES

app = Flask(__name__)

ALL_COMPANY_NAMES = {**US_NAMES, **KR_NAMES}


# ── POST /api/batch/scan-ticker ─────────────────────────────────────────────
@app.route("/api/batch/scan-ticker", methods=["POST"])
def scan_ticker():
    data = request.get_json(force=True)
    ticker = data.get("ticker", "").strip().upper()
    if not ticker:
        return jsonify({"error": "No ticker provided"}), 400

    lookback = int(data.get("lookback", 10))
    years = float(data.get("years", 3))
    # Korean stocks trade at high nominal prices; default cash must be sufficient
    is_kr = ticker.endswith(".KS") or ticker.endswith(".KQ")
    default_cash = 100_000_000 if is_kr else 100_000
    cash = float(data.get("cash", default_cash))

    end_date = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")
    start_date = (date.today() - timedelta(
        days=int(years * 365.25))).strftime("%Y-%m-%d")

    try:
        result = process_ticker(
            ticker=ticker,
            initial_cash=cash,
            start_date=start_date,
            end_date=end_date,
            output_dir="/tmp",
            verbose=False,
            generate_charts=False,
        )
    except Exception as e:
        return jsonify({"ticker": ticker, "error": str(e)[:200]}), 200

    if result is None:
        return jsonify({"ticker": ticker, "error": "Insufficient data"}), 200

    # Compute signal series and detect transitions
    signal_series = compute_signal_series(result, lookback_days=lookback)
    transitions = detect_transitions(signal_series)

    snap = result.get("indicator_snapshot", {})

    # Generate chart for inflection stocks (those with transitions)
    chart_b64 = None
    if transitions:
        try:
            fig = generate_inflection_chart(result, transitions)
            chart_b64 = fig_to_base64(fig)
        except Exception:
            pass  # Chart generation is optional, don't fail the request

    resp = {
        "ticker": result["ticker"],
        "company": ALL_COMPANY_NAMES.get(ticker, ""),
        "close": _safe(result.get("close")),
        "signal": _map_signal(result.get("signal", "\u2014")),
        "best_strategy": result["best"]["label"],
        "cagr": _safe(result["best"]["cagr"]),
        "sharpe": _safe(result["best"]["sharpe"]),
        "sortino": _safe(result["best"]["sortino"]),
        "max_dd": _safe(result["best"]["max_dd"]),
        "win_rate": _safe(result["best"]["win_rate"]),
        "score": _safe(result["best"].get("score",
                       result["best"].get("composite_score", 0))),
        "has_transition": len(transitions) > 0,
        "transitions": [
            {
                "date": t[0].strftime("%Y-%m-%d") if hasattr(t[0], "strftime") else str(t[0]),
                "from_signal": t[1],
                "to_signal": t[2],
            }
            for t in transitions
        ],
        "indicator_snapshot": {
            k: _safe(v) if isinstance(v, (int, float, np.floating, np.integer)) else v
            for k, v in snap.items()
        },
        "signal_days": result.get("signal_duration", {}).get("current_signal_days", 0),
    }

    # Fetch market cap (lightweight, won't fail the request if unavailable)
    try:
        info = yf.Ticker(ticker).fast_info
        resp["market_cap"] = _safe(getattr(info, "market_cap", None))
    except Exception:
        resp["market_cap"] = None

    if chart_b64:
        resp["chart"] = chart_b64

    return jsonify(resp)


# ── GET /api/batch/universe ─────────────────────────────────────────────────
@app.route("/api/batch/universe")
def universe():
    n = int(request.args.get("n", 100))
    market = request.args.get("market", "US").upper()

    data = get_universe(market)

    tickers = data["tickers"][:n]
    names = {t: data["names"].get(t, "") for t in tickers}

    return jsonify({
        "tickers": tickers,
        "names": names,
        "market": market,
        "total_available": data["total_available"],
        "resolved_count": data.get("resolved_count", 0),
        "built_at": data["built_at"],
        "from_cache": data["from_cache"],
    })

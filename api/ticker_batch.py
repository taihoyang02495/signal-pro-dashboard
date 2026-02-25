"""
ticker_batch.py — POST /api/ticker/batch
Multi-ticker batch analysis — processes multiple tickers and returns array of results.
POST JSON: {tickers: "AAPL,MSFT,...", market, years, cash}
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from datetime import date, timedelta

from lib.signal_pro import process_ticker
from lib.batch_signal import _map_signal, US_COMPANY_NAMES, KR_COMPANY_NAMES
from lib.helpers import _safe, serialize_result

app = Flask(__name__)


@app.route("/api/ticker/batch", methods=["POST"])
def handler():
    try:
        data = request.get_json(force=True) if request.data else {}
        tickers_str = data.get("tickers", "")
        years = float(data.get("years", 3))
        market = data.get("market", "US").upper()

        tickers = [t.strip().upper() for t in tickers_str.split(",") if t.strip()]
        if not tickers:
            return jsonify({"error": "No tickers provided"}), 400

        # Auto-append Korean suffix
        if market == "KR":
            tickers = [
                t if t.endswith(".KS") or t.endswith(".KQ") else t + ".KS"
                for t in tickers
            ]

        is_kr = market == "KR"
        cash = 100_000_000 if is_kr else 100_000

        end_date_str = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")
        start_date_str = (date.today() - timedelta(
            days=int(years * 365.25))).strftime("%Y-%m-%d")

        all_names = dict(KR_COMPANY_NAMES)
        all_names.update(US_COMPANY_NAMES)

        results = []
        for ticker in tickers:
            try:
                result = process_ticker(
                    ticker=ticker,
                    initial_cash=cash,
                    start_date=start_date_str,
                    end_date=end_date_str,
                    output_dir="/tmp/charts",
                    verbose=False,
                    generate_charts=False,
                )
                if result is None:
                    results.append({"ticker": ticker, "error": "Insufficient data"})
                    continue

                company_name = all_names.get(ticker, "")
                if not company_name:
                    ticker_base = ticker.replace(".KS", "").replace(".KQ", "")
                    company_name = all_names.get(ticker_base, "")

                results.append({
                    "ticker": result["ticker"],
                    "company_name": company_name,
                    "signal": _map_signal(result["signal"]),
                    "close": _safe(result["close"]),
                    "last_date": result["last_date"].strftime("%Y-%m-%d"),
                    "best": serialize_result(result["best"]),
                    "results": [serialize_result(r) for r in result["results"]],
                    "bh": serialize_result(result["bh"]),
                    "indicator_snapshot": result.get("indicator_snapshot", {}),
                    "indicators": result.get("indicators", {}),
                    "signal_duration": {
                        k: _safe(v) if not isinstance(v, list) else v
                        for k, v in result.get("signal_duration", {}).items()
                    },
                })
            except Exception as e:
                results.append({"ticker": ticker, "error": str(e)})

        return jsonify({"results": results})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

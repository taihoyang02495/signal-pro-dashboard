"""
ticker_api.py — Consolidated ticker API endpoints.
Merges: ticker_analyze, ticker_batch, ticker_quick, ticker_full
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request
from datetime import date, timedelta

from lib.turso_db import query_ticker_history, query_ticker_full
from lib.batch_signal import _map_signal, US_COMPANY_NAMES, KR_COMPANY_NAMES
from lib.helpers import _safe, serialize_result

app = Flask(__name__)


# ── POST /api/ticker/analyze ────────────────────────────────────────────────
@app.route("/api/ticker/analyze", methods=["POST"])
def analyze():
    try:
        data = request.get_json(force=True) if request.data else {}
        ticker = data.get("ticker", "NVDA").strip().upper()
        years = float(data.get("years", 3))
        market = data.get("market", "US").upper()
        source = data.get("source", "auto").lower()  # "auto", "live", "db"

        # Auto-append Korean suffix if needed
        if market == "KR" and not (ticker.endswith(".KS") or ticker.endswith(".KQ")):
            ticker = ticker + ".KS"

        # Resolve company name
        all_names = dict(KR_COMPANY_NAMES)
        all_names.update(US_COMPANY_NAMES)

        def _resolve_name(tkr):
            name = all_names.get(tkr, "")
            if not name:
                base = tkr.replace(".KS", "").replace(".KQ", "")
                name = all_names.get(base, "")
            if not name:
                try:
                    import yfinance as yf
                    name = yf.Ticker(tkr).info.get("shortName", "")
                except Exception:
                    name = ""
            return name

        # ── DB-first path ──────────────────────────────────────────
        if source in ("auto", "db"):
            db_data = query_ticker_full(ticker=ticker)
            snap = db_data.get("snapshot")
            strategies = db_data.get("strategies", [])

            if snap and strategies:
                # Check freshness for "auto" mode (within 3 calendar days)
                from datetime import datetime as _dt
                data_date = db_data.get("data_date", "")
                try:
                    data_dt = _dt.strptime(data_date, "%Y-%m-%d").date()
                    age_days = (date.today() - data_dt).days
                except Exception:
                    age_days = 999

                if source == "db" or age_days <= 3:
                    # Build response from DB data
                    company_name = snap.get("company_name") or _resolve_name(ticker)
                    bh = db_data.get("bh")
                    trades = db_data.get("trades", [])

                    # Build strategy results in same shape as live response
                    db_results = []
                    for s in strategies:
                        db_results.append({
                            "name": s["strategy_label"],
                            "label": s["strategy_label"],
                            "score": s.get("score"),
                            "cagr": s.get("cagr"),
                            "sharpe": s.get("sharpe"),
                            "sortino": s.get("sortino"),
                            "calmar": s.get("calmar"),
                            "max_dd": s.get("max_dd"),
                            "win_rate": s.get("win_rate"),
                            "n_trades": s.get("n_trades"),
                            "total_ret": s.get("total_ret"),
                            "profit_factor": s.get("profit_factor"),
                            "expectancy": s.get("expectancy"),
                            "avg_win": s.get("avg_win"),
                            "avg_loss": s.get("avg_loss"),
                            "final_equity": s.get("final_equity"),
                            "equity": [],  # No equity curve from DB
                            "trades": [],  # Trades are separate
                        })

                    # Best = rank 1
                    db_best = db_results[0] if db_results else {}
                    # Attach trade log to best
                    db_best["trades"] = [
                        {"date": t["trade_date"], "action": t["action"],
                         "price": t.get("price"), "shares": t.get("shares"),
                         "pnl": t.get("pnl")}
                        for t in trades
                    ]

                    bh_resp = {}
                    if bh:
                        bh_resp = {
                            "name": "Buy & Hold", "label": "Buy & Hold",
                            "cagr": bh.get("cagr"), "sharpe": bh.get("sharpe"),
                            "sortino": bh.get("sortino"), "calmar": bh.get("calmar"),
                            "max_dd": bh.get("max_dd"), "total_ret": bh.get("total_ret"),
                            "final_equity": bh.get("final_equity"),
                            "n_trades": bh.get("n_trades", 1),
                            "equity": [],
                        }

                    resp = {
                        "source": "db",
                        "data_date": data_date,
                        "ticker": ticker,
                        "company_name": company_name,
                        "signal": snap.get("signal", ""),
                        "close": snap.get("close_price"),
                        "last_date": data_date,
                        "actual_years": None,
                        "best": db_best,
                        "results": db_results,
                        "bh": bh_resp,
                        "indicator_snapshot": {
                            "rsi": snap.get("rsi"),
                            "adx": snap.get("adx"),
                            "pdi": snap.get("pdi"),
                            "mdi": snap.get("mdi"),
                            "macd": snap.get("macd"),
                            "macd_signal": snap.get("macd_signal"),
                            "macd_direction": snap.get("macd_direction"),
                            "ema20": snap.get("ema20"),
                            "ema50": snap.get("ema50"),
                            "ema200": snap.get("ema200"),
                            "ema_state": snap.get("ema_state"),
                            "obv_above_ema": bool(snap.get("obv_above_ema")),
                            "roc21": snap.get("roc21"),
                            "williams_r": snap.get("williams_r"),
                            "stochrsi_k": snap.get("stochrsi_k"),
                            "stochrsi_d": snap.get("stochrsi_d"),
                        },
                        "indicators": {},  # No time-series from DB
                        "signal_duration": {
                            "avg_hold_days": snap.get("avg_hold_days"),
                            "avg_out_days": snap.get("avg_out_days"),
                            "min_hold_days": snap.get("min_hold_days"),
                            "max_hold_days": snap.get("max_hold_days"),
                            "current_signal_days": snap.get("current_signal_days"),
                            "current_signal_type": snap.get("current_signal_type"),
                        },
                    }
                    return jsonify(resp)

            # DB data not found or stale
            if source == "db":
                return jsonify({"error": f"No DB data for {ticker}"}), 404

        # ── Live backtest path ─────────────────────────────────────
        from lib.signal_pro import process_ticker

        is_kr = ticker.endswith(".KS") or ticker.endswith(".KQ")
        cash = 100_000_000 if is_kr else 100_000

        end_date_str = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")
        start_date_str = (date.today() - timedelta(
            days=int(years * 365.25))).strftime("%Y-%m-%d")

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
            return jsonify({"error": f"Insufficient data for {ticker}"}), 400

        company_name = _resolve_name(ticker)

        resp = {
            "source": "live",
            "ticker": result["ticker"],
            "company_name": company_name,
            "signal": _map_signal(result["signal"]),
            "close": _safe(result["close"]),
            "last_date": result["last_date"].strftime("%Y-%m-%d"),
            "actual_years": _safe(result["actual_years"]),
            "best": serialize_result(result["best"]),
            "results": [serialize_result(r) for r in result["results"]],
            "bh": serialize_result(result["bh"]),
            "indicator_snapshot": result.get("indicator_snapshot", {}),
            "indicators": result.get("indicators", {}),
            "signal_duration": {
                k: _safe(v) if not isinstance(v, list) else v
                for k, v in result.get("signal_duration", {}).items()
            },
        }

        return jsonify(resp)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── POST /api/ticker/batch ──────────────────────────────────────────────────
@app.route("/api/ticker/batch", methods=["POST"])
def batch():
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

        from lib.signal_pro import process_ticker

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


# ── GET /api/ticker/quick?ticker=AAPL ───────────────────────────────────────
@app.route("/api/ticker/<tkr>/quick")
@app.route("/api/ticker/quick")
def quick(tkr=None):
    try:
        ticker = (tkr or request.args.get("ticker", "")).strip().upper()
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


# ── GET /api/ticker/full?ticker=AAPL ────────────────────────────────────────
@app.route("/api/ticker/<tkr>/full")
@app.route("/api/ticker/full")
def full(tkr=None):
    try:
        ticker = (tkr or request.args.get("ticker", "")).strip().upper()
        if not ticker:
            return jsonify({"error": "No ticker provided"}), 400

        date_str = request.args.get("date")  # optional, defaults to latest

        db_data = query_ticker_full(ticker=ticker, date_str=date_str)

        if not db_data.get("snapshot"):
            return jsonify({"found": False, "ticker": ticker}), 404

        return jsonify({
            "found": True,
            "ticker": ticker,
            "data_date": db_data.get("data_date"),
            "snapshot": db_data["snapshot"],
            "strategies": db_data["strategies"],
            "bh": db_data["bh"],
            "trades": db_data["trades"],
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

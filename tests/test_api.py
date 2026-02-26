"""
Tests for api/api.py — Dashboard-focused API endpoint tests.
All database calls are mocked to avoid needing a real Turso connection.
"""
import json
import pytest
from unittest.mock import patch, MagicMock
from datetime import date


# ═══════════════════════════════════════════════════════════════════════════════
#  HEALTH ENDPOINT
# ═══════════════════════════════════════════════════════════════════════════════

class TestHealthEndpoint:
    @patch("api.api.execute")
    def test_health_ok(self, mock_execute, api_client):
        mock_rs = MagicMock()
        mock_rs.rows = [(1,)]
        mock_execute.return_value = mock_rs

        resp = api_client.get("/api/health")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["status"] == "ok"
        assert data["database"] == "connected"
        assert "timestamp" in data

    @patch("api.api.execute")
    def test_health_degraded_on_bad_result(self, mock_execute, api_client):
        mock_rs = MagicMock()
        mock_rs.rows = [(0,)]
        mock_execute.return_value = mock_rs

        resp = api_client.get("/api/health")
        data = resp.get_json()
        assert data["status"] == "degraded"

    @patch("api.api.execute")
    def test_health_error(self, mock_execute, api_client):
        mock_execute.side_effect = RuntimeError("DB down")

        resp = api_client.get("/api/health")
        assert resp.status_code == 500
        data = resp.get_json()
        assert data["status"] == "degraded"


# ═══════════════════════════════════════════════════════════════════════════════
#  SIGNALS ENDPOINTS (used by Dashboard)
# ═══════════════════════════════════════════════════════════════════════════════

class TestSignalsSummary:
    @patch("api.api.query_summary")
    def test_returns_summary(self, mock_summary, api_client):
        mock_summary.return_value = {
            "latest_data_dates": {"US": "2024-01-15", "KR": "2024-01-15"},
            "ticker_counts": {"US": 250, "KR": 150},
        }
        resp = api_client.get("/api/signals/summary")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "latest_data_dates" in data
        assert data["ticker_counts"]["US"] == 250

    @patch("api.api.query_summary")
    def test_summary_error(self, mock_summary, api_client):
        mock_summary.side_effect = RuntimeError("DB error")
        resp = api_client.get("/api/signals/summary")
        assert resp.status_code == 500


class TestSignalsDaily:
    @patch("api.api.query_snapshots")
    def test_returns_list(self, mock_query, api_client):
        mock_query.return_value = [
            {"ticker": "AAPL", "signal": "BUY", "date": "2024-01-15"},
            {"ticker": "MSFT", "signal": "SELL", "date": "2024-01-15"},
        ]
        resp = api_client.get("/api/signals/daily?market=US")
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data) == 2

    @patch("api.api.query_snapshots")
    def test_default_market_is_all(self, mock_query, api_client):
        mock_query.return_value = []
        api_client.get("/api/signals/daily")
        mock_query.assert_called_once_with(
            market="ALL", start_date=None, end_date=None, signal=None
        )

    @patch("api.api.query_snapshots")
    def test_filters_passed(self, mock_query, api_client):
        mock_query.return_value = []
        api_client.get(
            "/api/signals/daily?market=US&start_date=2024-01-01"
            "&end_date=2024-01-31&signal=BUY"
        )
        mock_query.assert_called_once_with(
            market="US", start_date="2024-01-01",
            end_date="2024-01-31", signal="BUY",
        )


class TestSignalsInflections:
    @patch("api.api.query_inflections")
    def test_returns_list(self, mock_query, api_client):
        mock_query.return_value = [
            {"ticker": "NVDA", "from_signal": "SELL", "to_signal": "BUY"},
        ]
        resp = api_client.get("/api/signals/inflections?market=US")
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data) == 1
        assert data[0]["from_signal"] == "SELL"


class TestSignalsTicker:
    @patch("api.api.query_ticker_history")
    def test_returns_data(self, mock_query, api_client):
        mock_query.return_value = {
            "snapshots": [{"ticker": "AAPL", "date": "2024-01-15"}],
            "inflections": [],
        }
        resp = api_client.get("/api/signals/ticker/AAPL")
        assert resp.status_code == 200

    @patch("api.api.query_ticker_history")
    def test_path_param(self, mock_query, api_client):
        mock_query.return_value = {"snapshots": [], "inflections": []}
        api_client.get("/api/signals/ticker/NVDA")
        mock_query.assert_called_once_with(ticker="NVDA")

    def test_no_ticker_returns_400(self, api_client):
        resp = api_client.get("/api/signals/ticker")
        assert resp.status_code == 400


class TestSignalsAvailableDates:
    @patch("api.api.query_available_dates")
    def test_returns_dates(self, mock_query, api_client):
        mock_query.return_value = ["2024-01-15", "2024-01-14", "2024-01-13"]
        resp = api_client.get("/api/signals/available-dates?market=US&limit=3")
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data) == 3


class TestSignalsDailyWithFlips:
    @patch("api.api.query_snapshots_with_flips")
    def test_returns_data(self, mock_query, api_client):
        mock_query.return_value = [
            {"ticker": "AAPL", "signal": "BUY", "flip_from": None},
            {"ticker": "NVDA", "signal": "BUY", "flip_from": "SELL"},
        ]
        resp = api_client.get(
            "/api/signals/daily-with-flips?ref_date=2024-01-15&market=US"
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data) == 2

    @patch("api.api.query_snapshots_with_flips")
    def test_default_ref_date_is_today(self, mock_query, api_client):
        mock_query.return_value = []
        api_client.get("/api/signals/daily-with-flips")
        call_args = mock_query.call_args
        # ref_date should be today's date
        assert call_args.kwargs["ref_date"] == date.today().strftime("%Y-%m-%d")


class TestSignalsHealth:
    @patch("api.api.query_health_summary")
    def test_returns_health(self, mock_query, api_client):
        mock_query.return_value = {"status": "healthy", "tables": 5}
        resp = api_client.get("/api/signals/health")
        assert resp.status_code == 200


class TestSignalsCompanyNames:
    def test_returns_dict(self, api_client):
        resp = api_client.get("/api/signals/company-names")
        assert resp.status_code == 200
        data = resp.get_json()
        assert isinstance(data, dict)
        # Should have at least some company names
        assert len(data) > 0


class TestSignalsProgress:
    @patch("api.api.read_progress")
    def test_no_collection_running(self, mock_progress, api_client):
        mock_progress.return_value = {"status": "completed"}
        resp = api_client.get("/api/signals/progress")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["any_collecting"] is False

    @patch("api.api.read_progress")
    def test_us_collection_running(self, mock_progress, api_client):
        def side_effect(market):
            if market == "US":
                return {"status": "running", "progress": 50, "total": 250}
            return {"status": "completed"}

        mock_progress.side_effect = side_effect
        resp = api_client.get("/api/signals/progress")
        data = resp.get_json()
        assert data["any_collecting"] is True
        assert data["US"]["collecting"] is True
        assert data["KR"]["collecting"] is False


class TestSignalsStrategyRanking:
    @patch("api.api.query_best_strategy_ranking")
    def test_returns_ranking(self, mock_query, api_client):
        mock_query.return_value = [
            {"strategy": "S1 EMA Cross+ADX", "count": 45},
            {"strategy": "S9 Regime Switch", "count": 38},
        ]
        resp = api_client.get(
            "/api/signals/strategy-ranking?date=2024-01-15&market=US"
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data) == 2

    def test_missing_date_returns_400(self, api_client):
        resp = api_client.get("/api/signals/strategy-ranking")
        assert resp.status_code == 400


# ═══════════════════════════════════════════════════════════════════════════════
#  HOLDINGS ENDPOINT
# ═══════════════════════════════════════════════════════════════════════════════

class TestHoldingsAnalyze:
    def test_no_tickers_returns_400(self, api_client):
        resp = api_client.get("/api/holdings/analyze")
        assert resp.status_code == 400

    @patch("api.api.execute")
    @patch("api.api.query_available_dates")
    def test_tickers_not_found_in_db(self, mock_dates, mock_exec, api_client):
        mock_dates.return_value = ["2024-01-15"]
        mock_rs = MagicMock()
        mock_rs.columns = []
        mock_rs.rows = []
        mock_exec.return_value = mock_rs

        resp = api_client.get("/api/holdings/analyze?tickers=FAKE1,FAKE2")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["total"] == 2
        assert data["found"] == 0
        assert len(data["failed"]) == 2

    @patch("api.api._rows_to_dicts")
    @patch("api.api.execute")
    @patch("api.api.query_available_dates")
    def test_found_ticker(self, mock_dates, mock_exec, mock_rows, api_client):
        mock_dates.return_value = ["2024-01-15"]

        # First execute call: daily_snapshots query
        # Second execute call: inflection_events query
        snap_row = {
            "ticker": "AAPL", "signal": "BUY", "close_price": 185.0,
            "best_strategy": "S1 EMA Cross+ADX", "score": 80.0,
            "cagr": 15.0, "sharpe": 1.2, "sortino": 1.5, "max_dd": -10.0,
            "win_rate": 55.0, "rsi": 55.0, "adx": 30.0, "macd": 1.5,
            "macd_direction": "rising", "ema20": 180.0, "ema50": 175.0,
            "ema200": 165.0, "ema_state": "bullish", "company_name": "Apple Inc.",
            "current_signal_days": 5, "current_signal_type": "BUY",
            "market": "US",
        }

        call_count = [0]

        def rows_side_effect(rs):
            call_count[0] += 1
            if call_count[0] == 1:
                return [snap_row]
            return []  # no inflection

        mock_rows.side_effect = rows_side_effect

        resp = api_client.get("/api/holdings/analyze?tickers=AAPL")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["found"] == 1
        assert data["results"][0]["ticker"] == "AAPL"
        assert data["results"][0]["signal"] == "BUY"


# ═══════════════════════════════════════════════════════════════════════════════
#  SCANNER ENDPOINTS (Dashboard report generation)
# ═══════════════════════════════════════════════════════════════════════════════

class TestScannerGenerateReport:
    @patch("api.api.query_snapshots_with_flips")
    @patch("api.api.query_available_dates")
    def test_generate_report(self, mock_dates, mock_flips, api_client):
        mock_dates.return_value = ["2024-01-15"]
        mock_flips.return_value = [
            {"ticker": "AAPL", "signal": "BUY", "flip_from": None},
            {"ticker": "NVDA", "signal": "BUY", "flip_from": "SELL"},
            {"ticker": "MSFT", "signal": "SELL", "flip_from": None},
        ]

        resp = api_client.post(
            "/api/scanner/generate-report",
            data=json.dumps({"market": "US", "lookback": 10}),
            content_type="application/json",
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["status"] == "completed"
        assert data["total_tickers"] == 3
        assert data["buy_count"] == 2
        assert data["sell_count"] == 1
        assert data["inflection_count"] == 1

    @patch("api.api.query_snapshots_with_flips")
    @patch("api.api.query_available_dates")
    def test_generate_report_defaults(self, mock_dates, mock_flips, api_client):
        mock_dates.return_value = ["2024-01-15"]
        mock_flips.return_value = []

        resp = api_client.post("/api/scanner/generate-report")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["market"] == "ALL"
        assert data["lookback"] == 10


class TestScannerReports:
    @patch("api.api.list_reports")
    def test_list_reports(self, mock_list, api_client):
        mock_list.return_value = [
            {"filename": "report_2024-01-15.html", "date": "2024-01-15",
             "time": "14:30", "market": "US", "mode": "db-backed",
             "size_kb": 256},
        ]
        resp = api_client.get("/api/scanner/reports")
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data) == 1
        assert data[0]["filename"] == "report_2024-01-15.html"


class TestScannerReport:
    @patch("api.api.get_report")
    def test_get_report_html(self, mock_get, api_client):
        mock_get.return_value = {
            "report_html": "<html><body>Report</body></html>"
        }
        resp = api_client.get("/api/scanner/report/report_2024-01-15.html")
        assert resp.status_code == 200
        assert b"Report" in resp.data
        assert resp.content_type == "text/html"

    @patch("api.api.get_report")
    def test_report_not_found(self, mock_get, api_client):
        mock_get.return_value = None
        resp = api_client.get("/api/scanner/report/nonexistent.html")
        assert resp.status_code == 404

    def test_no_report_id(self, api_client):
        resp = api_client.get("/api/scanner/report")
        assert resp.status_code == 400

    def test_path_traversal_rejected(self, api_client):
        resp = api_client.get("/api/scanner/report/../../etc/passwd")
        # Flask normalizes the path so ".." gets resolved before reaching
        # the handler — results in 404. The handler also rejects if it
        # reaches it with ".." intact, returning 400.
        assert resp.status_code in (400, 404)

    @patch("api.api.get_report")
    def test_empty_report(self, mock_get, api_client):
        mock_get.return_value = {"report_html": ""}
        resp = api_client.get("/api/scanner/report/empty.html")
        assert resp.status_code == 404


# ═══════════════════════════════════════════════════════════════════════════════
#  TICKER ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

class TestTickerQuick:
    @patch("api.api.query_ticker_history")
    def test_ticker_found(self, mock_query, api_client):
        mock_query.return_value = {
            "snapshots": [
                {"ticker": "AAPL", "date": "2024-01-15", "signal": "BUY",
                 "score": 80, "cagr": 15, "sharpe": 1.2, "sortino": 1.5,
                 "max_dd": -10, "win_rate": 55, "close_price": 185.0,
                 "best_strategy": "S1 EMA Cross+ADX", "market": "US"},
            ],
            "inflections": [],
        }
        resp = api_client.get("/api/ticker/AAPL/quick")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["found"] is True
        assert data["ticker"] == "AAPL"

    @patch("api.api.query_ticker_history")
    def test_ticker_not_found(self, mock_query, api_client):
        mock_query.return_value = {"snapshots": [], "inflections": []}
        resp = api_client.get("/api/ticker/FAKE/quick")
        data = resp.get_json()
        assert data["found"] is False

    def test_no_ticker_returns_400(self, api_client):
        resp = api_client.get("/api/ticker/quick")
        assert resp.status_code == 400


class TestTickerFull:
    @patch("api.api.query_ticker_full")
    def test_ticker_found(self, mock_query, api_client):
        mock_query.return_value = {
            "snapshot": {"ticker": "NVDA", "signal": "BUY"},
            "strategies": [{"strategy_label": "S1", "score": 80}],
            "bh": {"cagr": 20},
            "trades": [],
            "data_date": "2024-01-15",
        }
        resp = api_client.get("/api/ticker/NVDA/full")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["found"] is True

    @patch("api.api.query_ticker_full")
    def test_ticker_not_found(self, mock_query, api_client):
        mock_query.return_value = {"snapshot": None}
        resp = api_client.get("/api/ticker/FAKE/full")
        assert resp.status_code == 404

    def test_no_ticker_returns_400(self, api_client):
        resp = api_client.get("/api/ticker/full")
        assert resp.status_code == 400


# ═══════════════════════════════════════════════════════════════════════════════
#  BATCH ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════════

class TestBatchUniverse:
    @patch("api.api.get_universe")
    def test_returns_tickers(self, mock_universe, api_client):
        mock_universe.return_value = {
            "tickers": ["AAPL", "NVDA", "MSFT"],
            "names": {"AAPL": "Apple", "NVDA": "NVIDIA", "MSFT": "Microsoft"},
            "total_available": 250,
            "resolved_count": 250,
            "built_at": "2024-01-15T00:00:00",
            "from_cache": True,
        }
        resp = api_client.get("/api/batch/universe?n=3&market=US")
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data["tickers"]) == 3
        assert data["market"] == "US"

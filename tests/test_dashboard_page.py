"""
Tests for api/dashboard_index.py — Dashboard page HTML rendering.
"""
import pytest


class TestDashboardPageRendering:
    def test_returns_200(self, dashboard_client):
        resp = dashboard_client.get("/")
        assert resp.status_code == 200

    def test_content_type_html(self, dashboard_client):
        resp = dashboard_client.get("/")
        assert "text/html" in resp.content_type

    def test_has_page_title(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert "<title>Signal Pro — Dashboard</title>" in html

    def test_has_nav_bar(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert 'class="nav-bar"' in html
        assert "Signals DB" in html
        assert "Dashboard" in html
        assert "Holdings" in html
        assert "Single Ticker" in html

    def test_dashboard_nav_is_active(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        # The Dashboard link should have the "active" class
        assert 'href="/dashboard" class="nav-link active"' in html

    def test_has_market_cards(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert "US Market" in html
        assert "KR Market" in html
        assert 'id="us-card"' in html
        assert 'id="kr-card"' in html

    def test_has_scan_settings(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert 'id="scan-market"' in html
        assert "All Markets" in html
        assert "US Only" in html
        assert "KR Only" in html
        assert 'id="lookback"' in html

    def test_has_generate_report_button(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert 'id="scanner-btn"' in html

    def test_has_report_history_section(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert 'id="report-history"' in html
        assert "Report History" in html

    def test_has_progress_section(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert 'id="scanner-section"' in html
        assert 'id="progress-bar"' in html
        assert 'id="progress-log"' in html

    def test_has_report_viewer(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert 'id="report-viewer"' in html
        assert 'id="report-frame"' in html
        assert 'id="report-selector"' in html

    def test_has_legacy_scan_section(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert "Full Backtest Scan" in html
        assert 'name="legacy-market"' in html
        assert 'id="legacy-years"' in html
        assert 'id="legacy-n"' in html

    def test_has_javascript_functions(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert "checkDataStatus" in html
        assert "generateReport" in html
        assert "loadReportHistory" in html
        assert "viewReport" in html
        assert "backToDashboard" in html
        assert "startLegacyScan" in html

    def test_has_api_fetch_calls(self, dashboard_client):
        """Dashboard JS should call the right API endpoints."""
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert "/api/signals/summary" in html
        assert "/api/scanner/generate-report" in html
        assert "/api/scanner/reports" in html
        assert "/api/scanner/report/" in html
        assert "/api/batch/universe" in html
        assert "/api/batch/scan-ticker" in html

    def test_has_css_styles(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert "<style>" in html
        assert ".nav-bar" in html
        assert ".market-card" in html
        assert ".progress-bar" in html

    def test_path_routing(self, dashboard_client):
        """Any path should serve the same dashboard page."""
        resp = dashboard_client.get("/dashboard")
        assert resp.status_code == 200
        resp2 = dashboard_client.get("/any/path")
        assert resp2.status_code == 200

    def test_save_pdf_function(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert "savePDF" in html

    def test_toolbar(self, dashboard_client):
        resp = dashboard_client.get("/")
        html = resp.data.decode()
        assert "SIGNAL PRO BATCH" in html
        assert 'class="toolbar"' in html

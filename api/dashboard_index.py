"""
dashboard_index.py — GET /dashboard
Serves the Dashboard page HTML.
- Collect Now: triggers GitHub Actions with real-time progress
- Generate DB Report: instant inflection report with inline Plotly charts
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from flask import Flask

app = Flask(__name__)
from lib import site_auth  # noqa: E402
site_auth.install(app, page=True)

PAGE_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Signal Pro — Dashboard</title>
    <style>
        :root {
            --bg: #0d1117; --bg2: #161b22; --bg3: #21262d;
            --fg: #e6edf3; --fg2: #8b949e;
            --border: #30363d; --border2: #2a3a5e;
            --accent: #58a6ff;
            --buy: #3fb950; --sell: #f85149; --warning: #f0883e;
            --btn-primary: #238636; --btn-primary-hover: #2ea043;
        }
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            background: var(--bg); color: var(--fg);
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, monospace;
        }

    .nav-bar {
        background: var(--bg); border-bottom: 1px solid var(--border2);
        padding: 0 24px; display: flex; gap: 0;
    }
    .nav-link {
        padding: 10px 20px; color: var(--fg2); text-decoration: none;
        font-size: 13px; font-weight: 600; border-bottom: 2px solid transparent;
        transition: all 0.2s;
    }
    .nav-link:hover { color: var(--fg); }
    .nav-link.active { color: var(--accent); border-bottom-color: var(--accent); }

        .toolbar {
            background: #161b22; border-bottom: 1px solid #2a3a5e;
            padding: 12px 24px; display: flex; align-items: center;
            justify-content: space-between;
        }
        .toolbar h1 { font-size: 18px; color: #58a6ff; font-weight: 700; letter-spacing: 1px; }
        .toolbar-right { display: flex; align-items: center; gap: 16px; }
        .scan-time { color: #888; font-size: 12px; }
        .btn {
            background: var(--btn-primary); color: #fff; border: none; padding: 8px 16px;
            border-radius: 6px; font-size: 13px; font-weight: 600;
            cursor: pointer; transition: background 0.2s;
        }
        .btn:hover { background: var(--btn-primary-hover); }
        .btn:disabled { background: #21262d; color: #666; cursor: not-allowed; }
        .btn-outline {
            background: transparent; border: 1px solid #2a3a5e; color: #aaa;
        }
        .btn-outline:hover { border-color: #58a6ff; color: #58a6ff; }
        .btn-lg { font-size: 16px; padding: 12px 32px; }
        .btn-blue { background: #1f6feb; }
        .btn-blue:hover { background: #388bfd; }

        /* Data status */
        .data-status {
            max-width: 900px; margin: 40px auto; padding: 0 24px;
        }
        .status-title {
            font-size: 24px; color: #e0e0e0; margin-bottom: 8px; text-align: center;
        }
        .status-subtitle {
            font-size: 14px; color: #888; margin-bottom: 32px; text-align: center;
        }
        .market-cards {
            display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 24px;
        }
        .market-card {
            background: #161b22; border: 1px solid #2a3a5e; border-radius: 12px;
            padding: 24px; text-align: center;
        }
        .market-card h3 { font-size: 18px; color: #e0e0e0; margin-bottom: 8px; }
        .market-card .mc-status { font-size: 14px; margin-bottom: 4px; }
        .market-card .mc-detail { font-size: 12px; color: #666; }
        .mc-ok { color: #238636; }
        .mc-warn { color: #f0883e; }
        .mc-running { color: #58a6ff; }

        /* Collect section */
        .collect-section {
            text-align: center; margin: 16px 0 24px;
            display: flex; align-items: center; justify-content: center; gap: 12px;
        }
        .collect-section select {
            background: #21262d; color: #e0e0e0; border: 1px solid #2a3a5e;
            padding: 6px 10px; border-radius: 6px; font-size: 12px;
        }

        /* Collection progress */
        .collect-progress {
            max-width: 900px; margin: 0 auto; padding: 12px 24px;
            background: #161b22; border: 1px solid #2a3a5e; border-radius: 8px;
        }
        .market-progress { margin-bottom: 8px; }
        .market-progress:last-child { margin-bottom: 0; }
        .market-progress-label {
            display: flex; justify-content: space-between; align-items: center;
            font-size: 12px; color: #8b949e; margin-bottom: 4px;
        }
        .market-progress-bar-bg {
            background: #21262d; border-radius: 6px; height: 20px; overflow: hidden;
        }
        .market-progress-bar {
            height: 100%; background: linear-gradient(90deg, #238636, #58a6ff);
            border-radius: 6px; transition: width 0.5s ease;
            display: flex; align-items: center; justify-content: center;
            font-size: 10px; font-weight: 600; color: #fff; min-width: 0;
        }
        .market-progress-bar.indeterminate {
            width: 30% !important;
            animation: indeterminate 1.5s ease-in-out infinite;
        }
        @keyframes indeterminate {
            0% { margin-left: 0; }
            50% { margin-left: 70%; }
            100% { margin-left: 0; }
        }
        .market-progress-eta { font-size: 11px; color: #666; margin-top: 2px; }

        /* Action area */
        .action-area { text-align: center; margin: 24px 0; }
        .action-area p { color: #888; font-size: 13px; margin-top: 12px; }

        /* Settings row */
        .settings-row {
            display: flex; gap: 20px; align-items: center; justify-content: center;
            margin-bottom: 24px; flex-wrap: wrap;
        }
        .settings-row label {
            color: #aaa; font-size: 12px; display: flex; align-items: center; gap: 6px;
        }
        .settings-row input, .settings-row select {
            background: #0d1117; border: 1px solid #2a3a5e; color: #e0e0e0;
            padding: 4px 8px; border-radius: 4px; font-size: 13px;
        }
        .settings-row input[type="number"] { width: 70px; }

        /* Report top bar */
        .report-topbar {
            background: #161b22; border-bottom: 1px solid #2a3a5e;
            padding: 10px 24px; display: flex; align-items: center;
            justify-content: space-between; gap: 16px;
        }
        .report-topbar-left { display: flex; align-items: center; gap: 12px; }
        .btn-back {
            background: transparent; border: 1px solid #2a3a5e; color: #8b949e;
            padding: 6px 14px; border-radius: 6px; font-size: 13px; font-weight: 600;
            cursor: pointer; transition: all 0.2s; display: flex; align-items: center; gap: 6px;
        }
        .btn-back:hover { border-color: #58a6ff; color: #58a6ff; }
        .report-label {
            color: #8b949e; font-size: 13px; white-space: nowrap;
        }

        /* Report summary cards */
        .report-summary {
            display: flex; gap: 12px; padding: 20px 24px; justify-content: center;
            flex-wrap: wrap;
        }
        .report-summary-card {
            background: #161b22; border: 1px solid #2a3a5e; border-radius: 10px;
            padding: 16px 28px; text-align: center; min-width: 120px;
        }
        .report-summary-card .val {
            font-size: 28px; font-weight: 700; color: #e0e0e0;
        }
        .report-summary-card .lbl {
            font-size: 11px; color: #8b949e; text-transform: uppercase; letter-spacing: 0.5px;
            margin-top: 4px;
        }

        /* Report table */
        .report-table {
            width: 100%; border-collapse: collapse; font-size: 13px;
        }
        .report-table th {
            background: #161b22; color: #8b949e; font-weight: 600;
            padding: 10px 12px; text-align: left; border-bottom: 1px solid #2a3a5e;
            position: sticky; top: 0;
        }
        .report-table td {
            padding: 8px 12px; border-bottom: 1px solid #1a2a44;
        }
        .report-table tbody tr:hover {
            background: rgba(88,166,255,0.05);
        }
        .report-table tbody tr.clickable { cursor: pointer; }
        .report-table tbody tr.row-buy { background: rgba(63,185,80,0.06); }
        .report-table tbody tr.row-sell { background: rgba(248,81,73,0.06); }
        .report-table tbody tr.row-buy:hover { background: rgba(63,185,80,0.12); }
        .report-table tbody tr.row-sell:hover { background: rgba(248,81,73,0.12); }
        .report-table .col-strategy { max-width: 120px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

        /* Signal badges */
        .signal-badge {
            display: inline-block; padding: 2px 8px; border-radius: 4px;
            font-size: 11px; font-weight: 700; letter-spacing: 0.5px;
        }
        .signal-buy { background: rgba(63,185,80,0.15); color: var(--buy); }
        .signal-sell { background: rgba(248,81,73,0.15); color: var(--sell); }
        .score-cell { position: relative; min-width: 48px; }
        .score-bar { height: 3px; border-radius: 2px; margin-top: 3px; }

        /* Signal Changes compact table */
        .signal-changes-section { padding: 0 24px; max-width: 1400px; margin: 0 auto; overflow-x: auto; }
        .signal-changes-table {
            width: 100%; border-collapse: collapse; font-size: 12px; margin-bottom: 24px;
        }
        .signal-changes-table th {
            background: #161b22; color: #8b949e; font-weight: 600;
            padding: 8px 10px; text-align: left; border-bottom: 1px solid #2a3a5e;
            position: sticky; top: 0; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px;
        }
        .signal-changes-table td { padding: 6px 10px; border-bottom: 1px solid #1a2a44; }
        .signal-changes-table tbody tr.row-buy { background: rgba(63,185,80,0.06); }
        .signal-changes-table tbody tr.row-sell { background: rgba(248,81,73,0.06); }
        .signal-changes-table tbody tr.row-buy:hover { background: rgba(63,185,80,0.12); }
        .signal-changes-table tbody tr.row-sell:hover { background: rgba(248,81,73,0.12); }

        /* Inflection chart container */
        .inflection-chart-container {
            background: #0d1117; border-radius: 0 0 8px 8px;
        }
        .inflection-chart-container img { width: 100%; display: block; }
        .chart-loading {
            display: flex; align-items: center; justify-content: center;
            height: 100%; color: #8b949e; font-size: 13px;
        }

        /* Report history section */
        .report-history {
            max-width: 900px; margin: 32px auto 40px; padding: 0 24px;
        }
        .rh-title {
            font-size: 16px; color: #8b949e; margin-bottom: 16px;
            display: flex; align-items: center; gap: 8px;
        }
        .rh-title span { font-size: 12px; color: #666; font-weight: 400; }
        .rh-empty { color: #666; font-size: 13px; text-align: center; padding: 24px 0; }
        .rh-list { display: flex; flex-direction: column; gap: 8px; }
        .rh-item {
            background: #161b22; border: 1px solid #2a3a5e; border-radius: 8px;
            padding: 14px 18px; display: flex; align-items: center;
            justify-content: space-between; transition: border-color 0.2s;
        }
        .rh-item:hover { border-color: #58a6ff; }
        .rh-item-info { display: flex; align-items: center; gap: 16px; }
        .rh-badge {
            font-size: 11px; font-weight: 700; padding: 3px 8px; border-radius: 4px;
            text-transform: uppercase; letter-spacing: 0.5px;
        }
        .rh-badge-db { background: #0d419d; color: #79c0ff; }
        .rh-badge-full { background: #3d1d00; color: #f0883e; }
        .rh-market {
            font-size: 12px; font-weight: 600; color: #e0e0e0; min-width: 32px;
        }
        .rh-date { font-size: 13px; color: #c9d1d9; }
        .rh-time { font-size: 12px; color: #666; margin-left: 4px; }
        .rh-size { font-size: 11px; color: #555; }
        .rh-item-actions { display: flex; gap: 8px; }
        .btn-view {
            background: #21262d; border: 1px solid #2a3a5e; color: #58a6ff;
            padding: 5px 14px; border-radius: 6px; font-size: 12px; font-weight: 600;
            cursor: pointer; transition: all 0.2s;
        }
        .btn-view:hover { background: #30363d; border-color: #58a6ff; }

        /* Report frame (for saved HTML reports) */
        .report-frame { width: 100%; border: none; min-height: 100vh; }

        /* Section toggle */
        .section-inflections { padding: 0 24px; max-width: 1400px; margin: 0 auto; }
        .section-all { padding: 0 24px; max-width: 1400px; margin: 0 auto 40px; overflow-x: auto; }

        /* Legacy scan section */
        .legacy-section {
            max-width: 900px; margin: 0 auto 24px; padding: 0 24px;
        }
        .legacy-section summary {
            color: #8b949e; font-size: 13px; cursor: pointer; margin-bottom: 8px;
        }

        /* Scanner progress (for legacy scan) */
        .scanner-section { padding: 24px; display: none; }
        .scanner-section.visible { display: block; }
        .progress-bar-container {
            background: #21262d; border-radius: 8px; height: 24px;
            overflow: hidden; margin-bottom: 12px;
        }
        .progress-bar {
            height: 100%; background: linear-gradient(90deg, #238636, #58a6ff);
            border-radius: 8px; transition: width 0.5s ease;
            display: flex; align-items: center; justify-content: center;
            font-size: 11px; font-weight: 600; color: #fff; min-width: 40px;
        }
        .progress-info {
            display: flex; justify-content: space-between; color: #888;
            font-size: 13px; margin-bottom: 16px;
        }
        .progress-log {
            background: #0d1117; border: 1px solid #1a2a44; border-radius: 8px;
            padding: 12px; max-height: 200px; overflow-y: auto; font-size: 12px;
            font-family: monospace; color: #8b949e; line-height: 1.6;
        }
        .progress-log div { white-space: nowrap; }

        /* Scan results with charts */
        .scan-results { padding: 24px; max-width: 1400px; margin: 0 auto; }
        .scan-results-header {
            display: flex; justify-content: space-between; align-items: center;
            margin-bottom: 16px;
        }
        .scan-results-header h3 { color: #e0e0e0; font-size: 18px; }
        .scan-results-grid {
            display: grid; grid-template-columns: 1fr; gap: 16px;
        }
        .scan-card {
            background: #161b22; border: 1px solid #2a3a5e; border-radius: 10px;
            overflow: hidden;
        }
        .scan-card-header {
            padding: 14px 18px; display: flex; align-items: center;
            justify-content: space-between; border-bottom: 1px solid #1a2a44;
        }
        .scan-card-title {
            display: flex; align-items: center; gap: 12px;
        }
        .scan-card-title strong { font-size: 15px; color: #58a6ff; }
        .scan-card-title .company { font-size: 12px; color: #8b949e; }
        .scan-card-metrics {
            display: flex; gap: 16px; font-size: 12px; color: #8b949e;
        }
        .scan-card-metrics span strong { color: #e0e0e0; }
        .scan-card-chart {
            padding: 0;
        }
        .scan-card-chart img {
            width: 100%; display: block;
        }
        .scan-card-transitions {
            padding: 10px 18px; font-size: 12px; color: #8b949e;
            border-top: 1px solid #1a2a44;
        }
        .scan-card-transitions .flip-item {
            display: inline-block; margin-right: 16px;
        }
        /* Toast notifications */
        #toast-container {
            position: fixed; bottom: 24px; right: 24px; z-index: 9999;
            display: flex; flex-direction: column; gap: 8px; pointer-events: none;
        }
        .toast {
            background: var(--bg2); border: 1px solid var(--border2); border-radius: 8px;
            padding: 12px 16px; font-size: 13px; color: var(--fg);
            min-width: 280px; max-width: 420px;
            opacity: 0; transform: translateX(20px);
            transition: all 0.25s ease; pointer-events: auto;
            display: flex; align-items: flex-start; gap: 10px;
        }
        .toast.show { opacity: 1; transform: translateX(0); }
        .toast.toast-error { border-color: var(--sell); }
        .toast.toast-warn { border-color: var(--warning); }
        .toast.toast-ok { border-color: var(--buy); }
        .toast-icon { font-size: 15px; flex-shrink: 0; }
        .toast-body { flex: 1; line-height: 1.4; }
        .toast-close { cursor: pointer; color: var(--fg2); opacity: 0.6; margin-left: 8px; }
        .toast-close:hover { opacity: 1; }
    </style>
</head>
<body>
<div class="nav-bar"><a href="/" class="nav-link">Signals DB</a><a href="/dashboard" class="nav-link active">Dashboard</a><a href="/holdings" class="nav-link">Holdings</a><a href="/portfolio" class="nav-link">Model Portfolio</a><a href="/ticker" class="nav-link">Single Ticker</a></div>

    <div class="toolbar">
        <h1>DASHBOARD</h1>
        <div class="toolbar-right">
            <span class="scan-time" id="scan-time"></span>
        </div>
    </div>

    <!-- Data readiness panel -->
    <div class="data-status" id="data-status">
        <h2 class="status-title">Dashboard</h2>
        <p class="status-subtitle">Check data readiness, collect signals, and generate inflection reports</p>

        <div class="market-cards">
            <div class="market-card" id="us-card">
                <h3>US Market</h3>
                <div class="mc-status" id="us-status">Checking...</div>
                <div class="mc-detail" id="us-detail"></div>
            </div>
            <div class="market-card" id="kr-card">
                <h3>KR Market</h3>
                <div class="mc-status" id="kr-status">Checking...</div>
                <div class="mc-detail" id="kr-detail"></div>
            </div>
            <div class="market-card" id="tw-card">
                <h3>TW Market</h3>
                <div class="mc-status" id="tw-status">Checking...</div>
                <div class="mc-detail" id="tw-detail"></div>
            </div>
        </div>

        <!-- Collect Now -->
        <div class="collect-section">
            <select id="collect-market">
                <option value="ALL">All Markets</option>
                <option value="US">US Only</option>
                <option value="KR">KR Only</option>
                <option value="TW">TW Only</option>
            </select>
            <button class="btn btn-blue" id="collect-btn" onclick="startCollect()">Collect Now</button>
        </div>
        <div id="collect-progress" style="display:none;">
            <div class="collect-progress">
                <div id="progress-markets"></div>
            </div>
        </div>

        <hr style="border:none;border-top:1px solid #2a3a5e;margin:24px 0;">

        <div class="settings-row">
            <label>Market
                <select id="scan-market">
                    <option value="ALL">All Markets</option>
                    <option value="US">US Only</option>
                    <option value="KR">KR Only</option>
                    <option value="TW">TW Only</option>
                </select>
            </label>
            <label>Lookback days <input type="number" id="lookback" value="10" min="1" max="30"></label>
        </div>

        <div class="action-area" id="action-area">
            <button class="btn btn-lg" id="scanner-btn" onclick="generateReport()" disabled>
                Checking data...
            </button>
            <p id="action-hint"></p>
        </div>

        <!-- Legacy full backtest scan -->
        <details class="legacy-section">
            <summary>Advanced: Full Backtest Scan (client-side, uses Vercel API)</summary>
            <div class="settings-row" style="margin-top:12px;">
                <label>Market
                    <label style="color:#e0e0e0;cursor:pointer;">
                        <input type="radio" name="legacy-market" value="US" checked> US
                    </label>
                    <label style="color:#e0e0e0;cursor:pointer;">
                        <input type="radio" name="legacy-market" value="KR"> KR
                    </label>
                    <label style="color:#e0e0e0;cursor:pointer;">
                        <input type="radio" name="legacy-market" value="TW"> TW
                    </label>
                </label>
                <label>Years <input type="number" id="legacy-years" value="3" min="1" max="10" step="0.5"></label>
                <label>N stocks <input type="number" id="legacy-n" value="250" min="5" max="500"></label>
                <button class="btn btn-outline" id="legacy-scan-btn" onclick="startLegacyScan()">Run Full Scan</button>
                <button class="btn btn-outline" id="legacy-stop-btn" onclick="stopLegacyScan()" style="display:none;border-color:#f85149;color:#f85149;">Stop</button>
            </div>
        </details>

        <!-- Report History -->
        <div class="report-history" id="report-history">
            <div class="rh-title">Report History <span id="rh-count"></span></div>
            <div id="rh-list" class="rh-list">
                <div class="rh-empty">Loading...</div>
            </div>
        </div>
    </div>

    <!-- Scanner progress (for legacy full scan) -->
    <div class="scanner-section" id="scanner-section">
        <div class="progress-bar-container">
            <div class="progress-bar" id="progress-bar" style="width:0%">0%</div>
        </div>
        <div class="progress-info">
            <span id="progress-ticker">Starting...</span>
            <span id="progress-count">0 / 0</span>
        </div>
        <div class="progress-log" id="progress-log"></div>
    </div>

    <!-- Scan results with charts -->
    <div class="scan-results" id="scan-results" style="display:none;">
        <div class="scan-results-header">
            <h3 id="scan-results-title">Scan Results</h3>
            <button class="btn-back" onclick="backToDashboard()">&#8592; Back to Dashboard</button>
        </div>
        <div class="scan-results-grid" id="scan-results-grid"></div>
    </div>

    <!-- Inline report view -->
    <div id="report-inline" style="display:none;">
        <div class="report-topbar">
            <div class="report-topbar-left">
                <button class="btn-back" onclick="backToDashboard()">&#8592; Back</button>
                <span id="report-meta" class="report-label"></span>
            </div>
        </div>
        <div id="report-summary" class="report-summary"></div>
        <div id="report-signal-changes" class="signal-changes-section"></div>
        <div id="report-inflections" class="section-inflections"></div>
        <div id="report-all-rows" class="section-all"></div>
    </div>

    <!-- Saved report viewer (iframe for pre-rendered HTML) -->
    <div id="saved-report-viewer" style="display:none;">
        <div class="report-topbar">
            <div class="report-topbar-left">
                <button class="btn-back" onclick="backToDashboard()">&#8592; Back</button>
                <select class="report-label" id="report-selector" onchange="switchSavedReport()" style="background:#0d1117;border:1px solid #2a3a5e;color:#e0e0e0;padding:6px 10px;border-radius:6px;font-size:13px;max-width:400px;"></select>
            </div>
        </div>
        <iframe class="report-frame" id="report-frame"></iframe>
    </div>

<script>
// ── Toast notification system ──
(function() {
    var c = document.createElement('div');
    c.id = 'toast-container';
    document.body.appendChild(c);
})();
function showToast(msg, type, duration) {
    type = type || 'info'; duration = duration !== undefined ? duration : 4000;
    var icons = { error: '\u2717', warn: '\u26A0', ok: '\u2713', info: '\u2139' };
    var t = document.createElement('div');
    t.className = 'toast toast-' + type;
    t.innerHTML = '<span class="toast-icon">' + (icons[type]||'\u2139') + '</span>'
        + '<span class="toast-body">' + msg + '</span>'
        + '<span class="toast-close" onclick="this.parentElement.remove()">\u2715</span>';
    document.getElementById('toast-container').appendChild(t);
    requestAnimationFrame(function() { t.classList.add('show'); });
    if (duration > 0) setTimeout(function() { t.classList.remove('show'); setTimeout(function(){t.remove();}, 300); }, duration);
    return t;
}
function confirmToast(msg) {
    return new Promise(function(resolve) {
        var t = showToast(msg + '<br><div style="margin-top:10px;display:flex;gap:8px;">'
            + '<button onclick="this.closest(\'.toast\')._resolve(true)" style="background:var(--btn-primary);color:#fff;border:none;padding:4px 12px;border-radius:4px;cursor:pointer;">Yes</button>'
            + '<button onclick="this.closest(\'.toast\')._resolve(false)" style="background:var(--bg3);border:1px solid var(--border2);color:var(--fg2);padding:4px 12px;border-radius:4px;cursor:pointer;">No</button>'
            + '</div>', 'warn', 0);
        t._resolve = function(v) { t.remove(); resolve(v); };
    });
}
// ── State ──
let dataReady = {US: false, KR: false, TW: false};
let lastSummary = null;
let reportList = [];
let collectPoll = null;
let collectStartedAt = 0;
const chartCache = {};
let scanRunning = false;
let scanAborted = false;

// ── Init ──
(async function init() {
    await checkDataStatus();
    loadReportHistory();
    checkActiveCollection();
})();

// ══════════════════════════════════════════════════════════════
//  DATA STATUS
// ══════════════════════════════════════════════════════════════

async function checkDataStatus() {
    try {
        const res = await fetch('/api/signals/summary');
        const s = await res.json();
        lastSummary = s;
        const today = new Date().toISOString().split('T')[0];

        // US status
        const usDate = s.latest_data_dates?.US;
        const usCount = s.ticker_counts?.US || 0;
        const usEl = document.getElementById('us-status');
        const usDetail = document.getElementById('us-detail');

        if (usDate && usCount > 0) {
            dataReady.US = true;
            if (usDate === today) {
                usEl.innerHTML = '<span class="mc-ok">&#10003; ' + usCount + ' tickers collected</span>';
            } else {
                usEl.innerHTML = '<span class="mc-warn">&#9888; Latest: ' + usDate + ' (' + usCount + ' tickers)</span>';
            }
            usDetail.textContent = usDate;
        } else {
            usEl.innerHTML = '<span class="mc-warn">&#9888; No data</span>';
            usDetail.textContent = 'No data collected yet';
        }

        // KR status
        const krDate = s.latest_data_dates?.KR;
        const krCount = s.ticker_counts?.KR || 0;
        const krEl = document.getElementById('kr-status');
        const krDetail = document.getElementById('kr-detail');

        if (krDate && krCount > 0) {
            dataReady.KR = true;
            if (krDate === today) {
                krEl.innerHTML = '<span class="mc-ok">&#10003; ' + krCount + ' tickers collected</span>';
            } else {
                krEl.innerHTML = '<span class="mc-warn">&#9888; Latest: ' + krDate + ' (' + krCount + ' tickers)</span>';
            }
            krDetail.textContent = krDate;
        } else {
            krEl.innerHTML = '<span class="mc-warn">&#9888; No data</span>';
            krDetail.textContent = 'No data collected yet';
        }

        // TW status
        const twDate = s.latest_data_dates?.TW;
        const twCount = s.ticker_counts?.TW || 0;
        const twEl = document.getElementById('tw-status');
        const twDetail = document.getElementById('tw-detail');

        if (twDate && twCount > 0) {
            dataReady.TW = true;
            if (twDate === today) {
                twEl.innerHTML = '<span class="mc-ok">&#10003; ' + twCount + ' tickers collected</span>';
            } else {
                twEl.innerHTML = '<span class="mc-warn">&#9888; Latest: ' + twDate + ' (' + twCount + ' tickers)</span>';
            }
            twDetail.textContent = twDate;
        } else {
            twEl.innerHTML = '<span class="mc-warn">&#9888; No data</span>';
            twDetail.textContent = 'No data collected yet';
        }

        updateActionButton(s);
    } catch(e) {
        document.getElementById('us-status').innerHTML = '<span class="mc-warn">Error loading</span>';
        document.getElementById('kr-status').innerHTML = '<span class="mc-warn">Error loading</span>';
        document.getElementById('tw-status').innerHTML = '<span class="mc-warn">Error loading</span>';
    }
}

function updateActionButton(summary) {
    lastSummary = summary;
    const btn = document.getElementById('scanner-btn');
    const hint = document.getElementById('action-hint');
    const anyData = dataReady.US || dataReady.KR || dataReady.TW;

    if (anyData) {
        btn.disabled = false;
        btn.textContent = 'Generate DB Report';
        btn.onclick = function() { generateReport(); };
        hint.textContent = 'Generates inflection report from DB data (instant)';
    } else {
        btn.disabled = true;
        btn.textContent = 'No DB Data Available';
        hint.textContent = 'Click "Collect Now" to gather signal data first';
    }
}

// ══════════════════════════════════════════════════════════════
//  COLLECT NOW (ported from signals_index.py)
// ══════════════════════════════════════════════════════════════

async function startCollect() {
    const market = document.getElementById('collect-market').value;
    const today = new Date().toISOString().split('T')[0];

    // Check freshness
    if (lastSummary && lastSummary.latest_data_dates) {
        const dates = lastSummary.latest_data_dates;
        const counts = lastSummary.ticker_counts || {};
        const usHasToday = dates.US === today && (counts.US || 0) > 0;
        const krHasToday = dates.KR === today && (counts.KR || 0) > 0;
        const twHasToday = dates.TW === today && (counts.TW || 0) > 0;

        let msg = null;
        if (market === 'ALL' && usHasToday && krHasToday && twHasToday) {
            msg = 'US (' + counts.US + ' tickers), KR (' + counts.KR + ' tickers), and TW (' + counts.TW + ' tickers) already collected today. Collect again?';
        } else if (market === 'US' && usHasToday) {
            msg = 'US already collected today (' + counts.US + ' tickers). Collect again?';
        } else if (market === 'KR' && krHasToday) {
            msg = 'KR already collected today (' + counts.KR + ' tickers). Collect again?';
        } else if (market === 'TW' && twHasToday) {
            msg = 'TW already collected today (' + counts.TW + ' tickers). Collect again?';
        } else if (market === 'ALL') {
            let parts = [];
            if (usHasToday) parts.push('US (' + counts.US + ' tickers)');
            if (krHasToday) parts.push('KR (' + counts.KR + ' tickers)');
            if (twHasToday) parts.push('TW (' + counts.TW + ' tickers)');
            if (parts.length > 0) {
                msg = parts.join(', ') + ' already collected today. Collect all markets again?';
            }
        }
        if (msg && !(await confirmToast(msg))) return;
    }

    try {
        document.getElementById('collect-btn').disabled = true;
        document.getElementById('collect-btn').textContent = 'Triggering...';

        // The endpoint starts GitHub Actions runs, so it asks for COLLECT_KEY (set in
        // Vercel). Asked once and kept in this browser; asked again if it is refused.
        const post = () => fetch('/api/signals/collect', {
            method: 'POST',
            headers: {'Content-Type': 'application/json',
                      'X-Collect-Key': localStorage.getItem('collectKey') || ''},
            body: JSON.stringify({market: market}),
        });
        let res = await post();
        if (res.status === 401) {
            const k = window.prompt('Collect key (COLLECT_KEY in Vercel):');
            if (k) { localStorage.setItem('collectKey', k.trim()); res = await post(); }
        }
        if (res.status === 401) localStorage.removeItem('collectKey');
        const data = await res.json();

        if (res.status === 409) {
            showToast(data.error || 'Collection already in progress', 'error');
            document.getElementById('collect-btn').disabled = false;
            document.getElementById('collect-btn').textContent = 'Collect Now';
            return;
        }

        if (data.already_collected) {
            showToast('Data is already fresh: ' + (data.message || 'No collection needed'), 'ok');
            document.getElementById('collect-btn').disabled = false;
            document.getElementById('collect-btn').textContent = 'Collect Now';
            return;
        }

        if (data.error) {
            showToast('Error: ' + data.error, 'error');
            document.getElementById('collect-btn').disabled = false;
            document.getElementById('collect-btn').textContent = 'Collect Now';
            return;
        }

        // Success
        document.getElementById('collect-btn').textContent = 'Collecting...';
        const startedMarkets = data.markets || [market];
        showImmediateProgress(startedMarkets);
        collectStartedAt = Date.now();
        startProgressPolling();
    } catch(e) {
        showToast('Failed to trigger collection: ' + (e.message || e), 'error');
        document.getElementById('collect-btn').disabled = false;
        document.getElementById('collect-btn').textContent = 'Collect Now';
    }
}

function showImmediateProgress(markets) {
    const container = document.getElementById('collect-progress');
    const marketsDiv = document.getElementById('progress-markets');
    let html = '';
    for (const mkt of markets) {
        html += '<div class="market-progress">'
            + '<div class="market-progress-label">'
            + '<span><strong>' + mkt + '</strong> Initializing...</span>'
            + '<span>0 / 0 tickers (0%)</span>'
            + '</div>'
            + '<div class="market-progress-bar-bg">'
            + '<div class="market-progress-bar indeterminate"></div>'
            + '</div>'
            + '<div class="market-progress-eta">Starting collection...</div>'
            + '</div>';
    }
    marketsDiv.innerHTML = html;
    container.style.display = '';
}

function startProgressPolling() {
    if (collectPoll) return;
    pollProgress();
    collectPoll = setInterval(pollProgress, 2000);
}

async function pollProgress() {
    try {
        const res = await fetch('/api/signals/progress');
        const data = await res.json();
        renderProgress(data);

        if (!data.any_collecting) {
            // Grace period: GitHub Actions cold-start needs ~60s
            const elapsed = Date.now() - collectStartedAt;
            if (collectStartedAt > 0 && elapsed < 120000) return;

            collectStartedAt = 0;
            if (collectPoll) { clearInterval(collectPoll); collectPoll = null; }
            document.getElementById('collect-btn').disabled = false;
            document.getElementById('collect-btn').textContent = 'Collect Now';
            setTimeout(() => {
                document.getElementById('collect-progress').style.display = 'none';
            }, 3000);
            await checkDataStatus();
        }
    } catch(e) {}
}

function renderProgress(data) {
    const container = document.getElementById('collect-progress');
    const marketsDiv = document.getElementById('progress-markets');
    let html = '';

    for (const mkt of ['US', 'KR']) {
        const info = data[mkt];
        if (!info || (!info.collecting && !info.progress)) continue;

        const p = info.progress || {};
        const total = p.total || 0;
        const done = (p.processed || 0) + (p.failed || 0);
        const pct = total > 0 ? Math.round((done / total) * 100) : 0;
        const ticker = p.current_ticker || '';
        const elapsed = p.elapsed || 0;
        const phase = p.phase || '';

        let etaText = '';
        if (done > 0 && total > done) {
            const secsPerTicker = elapsed / done;
            const remaining = (total - done) * secsPerTicker;
            if (remaining < 60) etaText = Math.round(remaining) + 's remaining';
            else etaText = Math.floor(remaining / 60) + 'm ' + Math.round(remaining % 60) + 's remaining';
        } else if (done === 0 && info.collecting) {
            etaText = phase || 'Starting...';
        } else if (done >= total && total > 0) {
            etaText = 'Completed';
        }

        let status;
        if (p.status === 'completed') {
            status = 'Completed';
        } else if (p.status === 'preparing') {
            status = phase || 'Preparing...';
        } else if (info.collecting) {
            status = ticker || (phase || 'Starting...');
        } else {
            status = 'Waiting...';
        }

        const isPreparing = p.status === 'preparing' || (done === 0 && info.collecting);
        const barClass = 'market-progress-bar' + (isPreparing ? ' indeterminate' : '');
        const barWidth = isPreparing ? '' : ('width:' + Math.max(pct, 1) + '%');
        const barLabel = (!isPreparing && pct > 8) ? pct + '%' : '';

        html += '<div class="market-progress">'
            + '<div class="market-progress-label">'
            + '<span><strong>' + mkt + '</strong> ' + status + '</span>'
            + '<span>' + done + ' / ' + total + ' tickers (' + pct + '%)</span>'
            + '</div>'
            + '<div class="market-progress-bar-bg">'
            + '<div class="' + barClass + '" style="' + barWidth + '">' + barLabel + '</div>'
            + '</div>'
            + '<div class="market-progress-eta">' + etaText + '</div>'
            + '</div>';
    }

    if (html) {
        container.style.display = '';
        marketsDiv.innerHTML = html;
    } else if (!collectPoll) {
        container.style.display = 'none';
    }
}

async function checkActiveCollection() {
    try {
        const res = await fetch('/api/signals/progress');
        const data = await res.json();
        if (data.any_collecting) {
            document.getElementById('collect-btn').disabled = true;
            document.getElementById('collect-btn').textContent = 'Collecting...';
            collectStartedAt = Date.now() - 60000;
            renderProgress(data);
            startProgressPolling();
        }
    } catch(e) {}
}

// ══════════════════════════════════════════════════════════════
//  GENERATE DB REPORT (instant, no polling)
// ══════════════════════════════════════════════════════════════

async function generateReport() {
    const market = document.getElementById('scan-market').value;
    const lookback = document.getElementById('lookback').value;
    const btn = document.getElementById('scanner-btn');

    btn.disabled = true;
    btn.textContent = 'Generating...';

    try {
        const res = await fetch('/api/scanner/generate-report', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({market, lookback: +lookback}),
        });
        const data = await res.json();

        if (data.error) {
            showToast('Error: ' + data.error, 'error');
            btn.disabled = false;
            btn.textContent = 'Generate DB Report';
            return;
        }

        // Switch to inline report view
        document.getElementById('data-status').style.display = 'none';
        document.getElementById('report-inline').style.display = '';

        renderReportSummary(data);
        renderSignalChangesTable(data.inflections || [], data.market);
        renderInflectionTable(data.inflections || [], data.market);
        renderAllRows(data.rows || [], data.market);

        btn.disabled = false;
        btn.textContent = 'Generate DB Report';
    } catch(e) {
        showToast('Failed: ' + (e.message || e), 'error');
        btn.disabled = false;
        btn.textContent = 'Generate DB Report';
    }
}

function renderReportSummary(data) {
    const meta = document.getElementById('report-meta');
    meta.textContent = data.market + ' | ' + data.ref_date + ' | Lookback: ' + data.lookback + ' days';

    document.getElementById('report-summary').innerHTML =
        '<div class="report-summary-card"><div class="val">' + (data.total_tickers || 0) + '</div><div class="lbl">Total Tickers</div></div>'
        + '<div class="report-summary-card"><div class="val" style="color:#3fb950;">' + (data.buy_count || 0) + '</div><div class="lbl">BUY</div></div>'
        + '<div class="report-summary-card"><div class="val" style="color:#f85149;">' + (data.sell_count || 0) + '</div><div class="lbl">SELL</div></div>'
        + '<div class="report-summary-card"><div class="val" style="color:#f0883e;">' + (data.inflection_count || 0) + '</div><div class="lbl">Inflections</div></div>';
}

function renderSignalChangesTable(inflections, market) {
    const container = document.getElementById('report-signal-changes');
    if (!inflections.length) {
        container.innerHTML = '';
        return;
    }

    let html = '<h3 style="color:#f0883e;margin:20px 0 12px;font-size:16px;">Signal Changes (' + inflections.length + ')</h3>';
    html += '<table class="signal-changes-table"><thead><tr>'
        + '<th>Ticker</th><th>Close</th><th>Signal</th><th>Transition</th>'
        + '<th>Date</th><th>Best Strategy</th><th>Score</th><th>Duration</th>'
        + '</tr></thead><tbody>';

    for (const r of inflections) {
        const sig = (r.signal || '').toUpperCase();
        const sigClass = sig === 'BUY' ? 'signal-buy' : 'signal-sell';
        const rowClass = sig === 'BUY' ? 'row-buy' : 'row-sell';
        const isKR = (r.market || market || '').toUpperCase() === 'KR';
        const price = r.close_price != null
            ? (isKR ? Math.round(r.close_price).toLocaleString() + ' W' : '$' + (+r.close_price).toFixed(2))
            : '\u2014';
        const fromSig = r.flip_from || r.from_signal || '';
        const toSig = r.flip_to || r.to_signal || '';
        const fromClass = fromSig.toUpperCase() === 'BUY' ? 'signal-buy' : 'signal-sell';
        const toClass = toSig.toUpperCase() === 'BUY' ? 'signal-buy' : 'signal-sell';
        const flipDate = r.flip_date || '';
        const duration = r.current_signal_days != null ? r.current_signal_days + 'd' : '\u2014';

        html += '<tr class="' + rowClass + '">'
            + '<td><strong>' + (r.ticker || '') + '</strong> <span style="color:#8b949e;font-size:11px;">' + (r.company_name || '') + '</span></td>'
            + '<td>' + price + '</td>'
            + '<td><span class="signal-badge ' + sigClass + '">' + (r.signal || '') + '</span></td>'
            + '<td><span class="signal-badge ' + fromClass + '">' + fromSig + '</span>'
            + ' &#8594; <span class="signal-badge ' + toClass + '">' + toSig + '</span></td>'
            + '<td>' + flipDate + '</td>'
            + '<td style="max-width:140px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">' + (r.best_strategy || '\u2014') + '</td>'
            + scoreBar(r.score)
            + '<td>' + duration + '</td>'
            + '</tr>';
    }

    html += '</tbody></table>';
    container.innerHTML = html;
}

function renderInflectionTable(inflections, market) {
    const container = document.getElementById('report-inflections');

    if (!inflections.length) {
        container.innerHTML = '<p style="color:#666;text-align:center;padding:24px 0;">No signal inflections in this period.</p>';
        return;
    }

    let html = '<h3 style="color:#f0883e;margin:20px 0 12px;font-size:16px;">Signal Inflection Charts (' + inflections.length + ')</h3>';

    for (const r of inflections) {
        const sigClass = (r.signal || '').toUpperCase() === 'BUY' ? 'signal-buy' : 'signal-sell';
        const fromSig = r.flip_from || r.from_signal || '';
        const toSig = r.flip_to || r.to_signal || '';
        const fromClass = fromSig.toUpperCase() === 'BUY' ? 'signal-buy' : 'signal-sell';
        const toClass = toSig.toUpperCase() === 'BUY' ? 'signal-buy' : 'signal-sell';
        const isKR = (r.market || market || '').toUpperCase() === 'KR';
        const price = r.close_price != null ? (isKR ? Math.round(r.close_price).toLocaleString() + ' W' : '$' + (+r.close_price).toFixed(2)) : '';
        const tkr = r.ticker || '';

        html += '<div class="scan-card">'
            + '<div class="scan-card-header">'
            + '<div class="scan-card-title">'
            + '<strong>' + tkr + '</strong>'
            + '<span class="company">' + (r.company_name || '') + '</span>'
            + '<span class="signal-badge ' + sigClass + '">' + (r.signal || '') + '</span>'
            + '<span style="color:#e0e0e0;font-size:13px;">' + price + '</span>'
            + '</div>'
            + '<div class="scan-card-metrics">'
            + '<span>Best: <strong>' + (r.best_strategy || '\u2014') + '</strong></span>'
            + '<span>CAGR <strong>' + (r.cagr != null ? fmtNum(r.cagr) + '%' : '\u2014') + '</strong></span>'
            + '<span>Sharpe <strong>' + fmtNum(r.sharpe, 2) + '</strong></span>'
            + '<span>Score <strong>' + fmtNum(r.score) + '</strong></span>'
            + '</div>'
            + '</div>'
            + '<div class="scan-card-transitions" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;">'
            + '<span class="flip-item">'
            + (r.flip_date ? r.flip_date + ': ' : '')
            + '<span class="signal-badge ' + fromClass + '">' + fromSig + '</span>'
            + ' &#8594; <span class="signal-badge ' + toClass + '">' + toSig + '</span>'
            + '</span>'
            + '<span style="font-size:11px;color:#8b949e;">'
            + 'RSI ' + fmtNum(r.rsi) + ' | ADX ' + fmtNum(r.adx) + ' | MACD ' + fmtNum(r.macd, 2)
            + ' | EMA200 ' + fmtNum(r.ema200, 2)
            + (r.current_signal_days != null ? ' | ' + r.current_signal_days + 'd in signal' : '')
            + '</span>'
            + '</div>'
            + '<div class="inflection-chart-container" id="chart-' + tkr + '" data-ticker="' + tkr + '">'
            + '<div class="chart-loading">Loading chart for ' + tkr + '...</div>'
            + '</div>'
            + '</div>';
    }

    container.innerHTML = html;

    // Lazy-load charts as they scroll into view using IntersectionObserver
    const chartContainers = container.querySelectorAll('.inflection-chart-container[data-ticker]');
    const observer = new IntersectionObserver(function(entries) {
        entries.forEach(function(entry) {
            if (entry.isIntersecting) {
                const ticker = entry.target.getAttribute('data-ticker');
                if (ticker && !chartCache[ticker]) {
                    chartCache[ticker] = true;
                    loadTickerChart(ticker);
                }
                observer.unobserve(entry.target);
            }
        });
    }, { rootMargin: '200px' });

    chartContainers.forEach(function(el) { observer.observe(el); });
}

function renderAllRows(rows, market) {
    const container = document.getElementById('report-all-rows');
    if (!rows.length) {
        container.innerHTML = '';
        return;
    }

    let html = '<h3 style="color:#8b949e;margin:20px 0 12px;font-size:16px;">All Tickers (' + rows.length + ')</h3>';
    html += '<table class="report-table"><thead><tr>'
        + '<th>Ticker</th><th>Company</th><th>Signal</th><th>Flip</th>'
        + '<th>Price</th><th>RSI</th><th>ADX</th><th>MACD</th><th>Score</th>'
        + '<th>CAGR</th><th>Sharpe</th><th>MaxDD</th><th>WR</th><th>Strategy</th>'
        + '</tr></thead><tbody>';

    for (const r of rows) {
        const sig = (r.signal || '').toUpperCase();
        const sigClass = sig === 'BUY' ? 'signal-buy' : 'signal-sell';
        const rowClass = sig === 'BUY' ? 'row-buy' : 'row-sell';
        const isKR = (r.market || market || '').toUpperCase() === 'KR';
        const price = r.close_price != null ? (isKR ? Math.round(r.close_price).toLocaleString() + ' W' : '$' + (+r.close_price).toFixed(2)) : '';

        // Flip column
        let flipHtml = '';
        const fromSig = r.flip_from || '';
        const toSig = r.flip_to || '';
        if (fromSig && toSig) {
            const fromClass = fromSig.toUpperCase() === 'BUY' ? 'signal-buy' : 'signal-sell';
            const toClass = toSig.toUpperCase() === 'BUY' ? 'signal-buy' : 'signal-sell';
            flipHtml = '<span class="signal-badge ' + fromClass + '">' + fromSig + '</span>'
                + ' &#8594; <span class="signal-badge ' + toClass + '">' + toSig + '</span>';
        }

        html += '<tr class="' + rowClass + '">'
            + '<td><strong>' + (r.ticker || '') + '</strong></td>'
            + '<td>' + (r.company_name || '') + '</td>'
            + '<td><span class="signal-badge ' + sigClass + '">' + (r.signal || '') + '</span></td>'
            + '<td>' + flipHtml + '</td>'
            + '<td>' + price + '</td>'
            + '<td>' + fmtNum(r.rsi) + '</td>'
            + '<td>' + fmtNum(r.adx) + '</td>'
            + '<td>' + fmtNum(r.macd, 2) + '</td>'
            + scoreBar(r.score)
            + '<td>' + (r.cagr != null ? fmtNum(r.cagr) + '%' : '\u2014') + '</td>'
            + '<td>' + fmtNum(r.sharpe, 2) + '</td>'
            + '<td>' + (r.max_dd != null ? fmtNum(r.max_dd) + '%' : '\u2014') + '</td>'
            + '<td>' + (r.win_rate != null ? fmtNum(r.win_rate) + '%' : '\u2014') + '</td>'
            + '<td class="col-strategy">' + (r.best_strategy || '\u2014') + '</td>'
            + '</tr>';
    }

    html += '</tbody></table>';
    container.innerHTML = html;
}

// ══════════════════════════════════════════════════════════════
//  4-PANEL MATPLOTLIB CHARTS (lazy-loaded per inflection ticker)
// ══════════════════════════════════════════════════════════════

async function loadTickerChart(ticker) {
    const container = document.getElementById('chart-' + ticker);
    if (!container) return;
    container.innerHTML = '<div class="chart-loading" style="min-height:200px;">Loading chart for ' + ticker + '...</div>';

    try {
        const res = await fetch('/api/scanner/chart/' + encodeURIComponent(ticker));
        const data = await res.json();

        if (data.error || !data.chart) {
            container.innerHTML = '<div class="chart-loading" style="min-height:80px;">' + (data.error || 'No chart data available') + '</div>';
            return;
        }

        container.innerHTML = '<img src="data:image/png;base64,' + data.chart
            + '" alt="4-panel chart for ' + ticker
            + '" style="width:100%;display:block;">';
    } catch(e) {
        container.innerHTML = '<div class="chart-loading" style="min-height:80px;">Error loading chart: ' + (e.message || e) + '</div>';
    }
}

// ══════════════════════════════════════════════════════════════
//  REPORT HISTORY
// ══════════════════════════════════════════════════════════════

async function loadReportHistory() {
    try {
        const res = await fetch('/api/scanner/reports');
        reportList = await res.json();
        renderReportHistory();
        populateReportSelector();
    } catch(e) {
        document.getElementById('rh-list').innerHTML =
            '<div class="rh-empty">Failed to load report history</div>';
    }
}

function renderReportHistory() {
    const container = document.getElementById('rh-list');
    const countEl = document.getElementById('rh-count');

    if (!reportList.length) {
        container.innerHTML = '<div class="rh-empty">No reports generated yet. Click "Generate DB Report" to create one.</div>';
        countEl.textContent = '';
        return;
    }

    countEl.textContent = '(' + reportList.length + ' reports)';
    const maxShow = 10;
    const items = reportList.slice(0, maxShow);

    let html = '';
    for (const r of items) {
        const badgeClass = r.mode === 'db-backed' ? 'rh-badge-db' : 'rh-badge-full';
        const badgeLabel = r.mode === 'db-backed' ? 'DB' : 'Full';
        const sizeText = r.size_kb > 1024
            ? (r.size_kb / 1024).toFixed(1) + ' MB'
            : Math.round(r.size_kb) + ' KB';

        html += '<div class="rh-item">'
            + '<div class="rh-item-info">'
            + '<span class="rh-badge ' + badgeClass + '">' + badgeLabel + '</span>'
            + '<span class="rh-market">' + r.market + '</span>'
            + '<span class="rh-date">' + r.date + '<span class="rh-time"> ' + r.time + '</span></span>'
            + '<span class="rh-size">' + sizeText + '</span>'
            + '</div>'
            + '<div class="rh-item-actions">'
            + '<button class="btn-view" onclick="viewSavedReport(\'' + r.filename + '\')">View</button>'
            + '</div>'
            + '</div>';
    }

    if (reportList.length > maxShow) {
        html += '<div style="text-align:center;padding:8px;color:#666;font-size:12px;">'
            + '... and ' + (reportList.length - maxShow) + ' more reports</div>';
    }

    container.innerHTML = html;
}

function populateReportSelector() {
    const sel = document.getElementById('report-selector');
    if (!sel) return;
    sel.innerHTML = '';
    for (const r of reportList) {
        const opt = document.createElement('option');
        opt.value = r.filename;
        const label = r.mode === 'db-backed' ? 'DB' : 'Full';
        opt.textContent = r.date + ' ' + r.time + ' \u2014 ' + r.market + ' (' + label + ')';
        sel.appendChild(opt);
    }
}

// ══════════════════════════════════════════════════════════════
//  SAVED REPORT VIEWER (iframe for pre-rendered HTML)
// ══════════════════════════════════════════════════════════════

function viewSavedReport(filename) {
    const frame = document.getElementById('report-frame');
    frame.src = '/api/scanner/report/' + encodeURIComponent(filename) + '?' + Date.now();

    const sel = document.getElementById('report-selector');
    if (sel) sel.value = filename;

    document.getElementById('data-status').style.display = 'none';
    document.getElementById('report-inline').style.display = 'none';
    document.getElementById('scan-results').style.display = 'none';
    document.getElementById('scanner-section').classList.remove('visible');
    document.getElementById('saved-report-viewer').style.display = '';
}

function switchSavedReport() {
    const sel = document.getElementById('report-selector');
    if (sel && sel.value) viewSavedReport(sel.value);
}

// ══════════════════════════════════════════════════════════════
//  LEGACY FULL BACKTEST SCAN (client-side, with chart rendering)
// ══════════════════════════════════════════════════════════════

async function startLegacyScan() {
    if (scanRunning) return;
    scanRunning = true;
    scanAborted = false;

    const lookback = +document.getElementById('lookback').value;
    const years = +document.getElementById('legacy-years').value;
    const nStocks = +document.getElementById('legacy-n').value;
    const market = document.querySelector('input[name="legacy-market"]:checked').value;
    const concurrency = 3;

    document.getElementById('legacy-scan-btn').disabled = true;
    document.getElementById('legacy-stop-btn').style.display = '';

    // Show progress
    document.getElementById('data-status').style.display = 'none';
    document.getElementById('scanner-section').classList.add('visible');

    const startTime = Date.now();
    addLog('Fetching stock universe for ' + market + '...');

    // Step 1: Get ticker universe
    let tickers;
    try {
        const res = await fetch('/api/batch/universe?n=' + nStocks + '&market=' + market);
        const data = await res.json();
        tickers = data.tickers;
        addLog('Got ' + tickers.length + ' tickers. Starting analysis (concurrency=' + concurrency + ')...');
    } catch (e) {
        addLog('ERROR: Failed to fetch universe: ' + e.message);
        finishLegacyScan();
        return;
    }

    // Step 2: Process tickers in parallel batches
    const allResults = [];
    const failed = [];
    let completed = 0;

    async function processTicker(ticker) {
        if (scanAborted) return;
        updateLegacyProgress(completed, tickers.length, ticker);
        const t0 = Date.now();
        try {
            const res = await fetch('/api/batch/scan-ticker', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ ticker, lookback, years, cash: market === 'KR' ? 100000000 : 100000 }),
            });
            const data = await res.json();
            completed++;
            if (data.error) {
                failed.push({ ticker, reason: data.error });
                addLog('[' + completed + '/' + tickers.length + '] ' + ticker + ' SKIPPED (' + data.error + ')');
            } else {
                allResults.push(data);
                const dt = ((Date.now() - t0) / 1000).toFixed(1);
                const chartIcon = data.chart ? ' \ud83d\udcca' : '';
                addLog('[' + completed + '/' + tickers.length + '] ' + ticker + ' done (' + dt + 's) \u2014 ' + data.signal + chartIcon);
            }
            updateLegacyProgress(completed, tickers.length, '');
        } catch (e) {
            completed++;
            failed.push({ ticker, reason: e.message });
            addLog('[' + completed + '/' + tickers.length + '] ' + ticker + ' FAILED (' + e.message + ')');
            updateLegacyProgress(completed, tickers.length, '');
        }
    }

    for (let i = 0; i < tickers.length; i += concurrency) {
        if (scanAborted) break;
        const batch = tickers.slice(i, i + concurrency);
        await Promise.all(batch.map(t => processTicker(t)));
    }

    const elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
    if (!scanAborted) {
        addLog('Scan complete: ' + allResults.length + ' processed, ' + failed.length + ' failed, ' + elapsed + 's');
        const withCharts = allResults.filter(r => r.chart);
        addLog(withCharts.length + ' tickers have inflection charts.');
    }

    // Show results
    finishLegacyScan();
    if (allResults.length > 0) {
        renderScanResults(allResults, market, elapsed);
    }
}

function updateLegacyProgress(done, total, ticker) {
    const pct = total > 0 ? Math.round((done / total) * 100) : 0;
    const bar = document.getElementById('progress-bar');
    bar.style.width = pct + '%';
    bar.textContent = pct + '%';
    document.getElementById('progress-ticker').textContent = ticker || (done >= total ? 'Complete' : 'Processing...');
    document.getElementById('progress-count').textContent = done + ' / ' + total;
}

function addLog(msg) {
    const log = document.getElementById('progress-log');
    const div = document.createElement('div');
    div.textContent = msg;
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
}

function finishLegacyScan() {
    scanRunning = false;
    document.getElementById('scanner-section').classList.remove('visible');
    document.getElementById('legacy-scan-btn').disabled = false;
    document.getElementById('legacy-stop-btn').style.display = 'none';
    // Clear progress log for next run
    document.getElementById('progress-log').innerHTML = '';
    document.getElementById('progress-bar').style.width = '0%';
    document.getElementById('progress-bar').textContent = '0%';
}

function stopLegacyScan() {
    scanAborted = true;
    addLog('Scan stopped by user.');
}

function renderScanResults(results, market, elapsed) {
    // Sort: inflection tickers (with charts) first, then by score
    const sorted = [...results].sort((a, b) => {
        if (a.chart && !b.chart) return -1;
        if (!a.chart && b.chart) return 1;
        return (b.score || 0) - (a.score || 0);
    });

    const withCharts = sorted.filter(r => r.chart);
    const titleText = 'Scan Results \u2014 ' + market + ' (' + results.length + ' tickers, ' + elapsed + 's)'
        + (withCharts.length > 0 ? ' \u2014 ' + withCharts.length + ' inflection charts' : '');
    document.getElementById('scan-results-title').textContent = titleText;

    let html = '';

    for (const r of sorted) {
        const sigClass = (r.signal || '').toUpperCase() === 'BUY' ? 'signal-buy' : 'signal-sell';
        const isKR = market === 'KR';
        const price = r.close != null ? (isKR ? Math.round(r.close).toLocaleString() + ' W' : '$' + (+r.close).toFixed(2)) : '';

        html += '<div class="scan-card">';

        // Header: ticker, company, signal, price, metrics
        html += '<div class="scan-card-header">'
            + '<div class="scan-card-title">'
            + '<strong>' + (r.ticker || '') + '</strong>'
            + '<span class="company">' + (r.company || '') + '</span>'
            + '<span class="signal-badge ' + sigClass + '">' + (r.signal || '') + '</span>'
            + '<span style="color:#e0e0e0;font-size:13px;">' + price + '</span>'
            + '</div>'
            + '<div class="scan-card-metrics">'
            + '<span>Score <strong>' + fmtNum(r.score) + '</strong></span>'
            + '<span>CAGR <strong>' + fmtNum(r.cagr) + '%</strong></span>'
            + '<span>Sharpe <strong>' + fmtNum(r.sharpe, 2) + '</strong></span>'
            + '<span>MaxDD <strong>' + fmtNum(r.max_dd) + '%</strong></span>'
            + '<span>WR <strong>' + fmtNum(r.win_rate) + '%</strong></span>'
            + '</div>'
            + '</div>';

        // Chart (4-panel matplotlib base64 PNG)
        if (r.chart) {
            html += '<div class="scan-card-chart">'
                + '<img src="data:image/png;base64,' + r.chart + '" alt="Inflection chart for ' + r.ticker + '">'
                + '</div>';
        }

        // Transitions
        if (r.transitions && r.transitions.length > 0) {
            html += '<div class="scan-card-transitions">';
            for (const t of r.transitions) {
                const fromClass = (t.from_signal || '').toUpperCase() === 'BUY' ? 'signal-buy' : 'signal-sell';
                const toClass = (t.to_signal || '').toUpperCase() === 'BUY' ? 'signal-buy' : 'signal-sell';
                html += '<span class="flip-item">'
                    + t.date + ': '
                    + '<span class="signal-badge ' + fromClass + '">' + (t.from_signal || '') + '</span>'
                    + ' &#8594; '
                    + '<span class="signal-badge ' + toClass + '">' + (t.to_signal || '') + '</span>'
                    + '</span>';
            }
            html += '</div>';
        }

        html += '</div>';
    }

    document.getElementById('scan-results-grid').innerHTML = html;
    document.getElementById('scan-results').style.display = '';
}

// Auto-adjust N stocks for KR market
document.querySelectorAll('input[name="legacy-market"]').forEach(r => {
    r.addEventListener('change', () => {
        document.getElementById('legacy-n').value = r.value === 'KR' ? 150 : 250;
    });
});

// ══════════════════════════════════════════════════════════════
//  NAVIGATION
// ══════════════════════════════════════════════════════════════

function backToDashboard() {
    document.getElementById('report-inline').style.display = 'none';
    document.getElementById('saved-report-viewer').style.display = 'none';
    document.getElementById('scan-results').style.display = 'none';
    document.getElementById('scanner-section').classList.remove('visible');
    document.getElementById('data-status').style.display = '';
    loadReportHistory();
}

// ══════════════════════════════════════════════════════════════
//  HELPERS
// ══════════════════════════════════════════════════════════════

function fmtNum(v, decimals) {
    if (v == null || isNaN(v)) return '\u2014';
    return (+v).toFixed(decimals != null ? decimals : 1);
}

function scoreBar(v) {
    if (v == null || isNaN(v)) return '<td class="score-cell">\u2014</td>';
    var n = +v, pct = Math.min(n / 10 * 100, 100);
    var color = n >= 5 ? 'var(--buy)' : n >= 2 ? 'var(--warning)' : 'var(--sell)';
    return '<td class="score-cell">' + n.toFixed(1)
        + '<div class="score-bar" style="width:' + pct + '%;background:' + color + ';"></div></td>';
}
</script>
</body>
</html>"""


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def index(path=""):
    return PAGE_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}

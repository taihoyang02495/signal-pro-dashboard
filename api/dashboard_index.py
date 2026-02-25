"""
dashboard_index.py — GET /dashboard
Serves the Dashboard page HTML.
Replaces the local Flask server-side scan with client-side parallel scanning
via /api/batch/universe and /api/batch/scan-ticker endpoints.
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from flask import Flask

app = Flask(__name__)

PAGE_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Signal Pro — Dashboard</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            background: #0d1117; color: #e0e0e0;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, monospace;
        }

    .nav-bar {
        background: #0d1117; border-bottom: 1px solid #2a3a5e;
        padding: 0 24px; display: flex; gap: 0;
    }
    .nav-link {
        padding: 10px 20px; color: #8b949e; text-decoration: none;
        font-size: 13px; font-weight: 600; border-bottom: 2px solid transparent;
        transition: all 0.2s;
    }
    .nav-link:hover { color: #e0e0e0; }
    .nav-link.active { color: #58a6ff; border-bottom-color: #58a6ff; }


        .toolbar {
            background: #161b22; border-bottom: 1px solid #2a3a5e;
            padding: 12px 24px; display: flex; align-items: center;
            justify-content: space-between;
        }
        .toolbar h1 { font-size: 18px; color: #58a6ff; font-weight: 700; letter-spacing: 1px; }
        .toolbar-right { display: flex; align-items: center; gap: 16px; }
        .scan-time { color: #888; font-size: 12px; }
        .btn {
            background: #238636; color: #fff; border: none; padding: 8px 20px;
            border-radius: 6px; font-size: 13px; font-weight: 600;
            cursor: pointer; transition: background 0.2s;
        }
        .btn:hover { background: #2ea043; }
        .btn:disabled { background: #21262d; color: #666; cursor: not-allowed; }
        .btn-outline {
            background: transparent; border: 1px solid #2a3a5e; color: #aaa;
        }
        .btn-outline:hover { border-color: #58a6ff; color: #58a6ff; }
        .btn-lg { font-size: 16px; padding: 12px 32px; }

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
            display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 32px;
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

        /* Action area */
        .action-area { text-align: center; margin: 32px 0; }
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

        /* Collection progress */
        .collect-progress { margin: 16px 0; }
        .market-progress { margin-bottom: 8px; }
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

        /* Scanner progress */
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

        /* Report viewer top bar */
        .report-viewer { display: none; }
        .report-viewer.visible { display: block; }
        .report-topbar {
            background: #161b22; border-bottom: 1px solid #2a3a5e;
            padding: 10px 24px; display: flex; align-items: center;
            justify-content: space-between; gap: 16px;
        }
        .report-topbar-left { display: flex; align-items: center; gap: 12px; }
        .report-topbar-right { display: flex; align-items: center; gap: 12px; }
        .btn-back {
            background: transparent; border: 1px solid #2a3a5e; color: #8b949e;
            padding: 6px 14px; border-radius: 6px; font-size: 13px; font-weight: 600;
            cursor: pointer; transition: all 0.2s; display: flex; align-items: center; gap: 6px;
        }
        .btn-back:hover { border-color: #58a6ff; color: #58a6ff; }
        .report-selector {
            background: #0d1117; border: 1px solid #2a3a5e; color: #e0e0e0;
            padding: 6px 10px; border-radius: 6px; font-size: 13px; max-width: 400px;
        }
        .report-label {
            color: #8b949e; font-size: 13px; white-space: nowrap;
        }

        /* Report frame */
        .report-frame {
            width: 100%; border: none; min-height: 100vh;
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

        /* Legacy scan section (hidden by default) */
        .legacy-section {
            display: none; max-width: 900px; margin: 24px auto; padding: 0 24px;
        }
        .legacy-section.visible { display: block; }
        .legacy-section summary {
            color: #666; font-size: 12px; cursor: pointer; margin-bottom: 8px;
        }
    </style>
</head>
<body>
<div class="nav-bar"><a href="/" class="nav-link">Signals DB</a><a href="/dashboard" class="nav-link active">Dashboard</a><a href="/holdings" class="nav-link">Holdings</a><a href="/ticker" class="nav-link">Single Ticker</a></div>

    <div class="toolbar">
        <h1>SIGNAL PRO BATCH</h1>
        <div class="toolbar-right">
            <span class="scan-time" id="scan-time"></span>
        </div>
    </div>

    <!-- Data readiness panel -->
    <div class="data-status" id="data-status">
        <h2 class="status-title">Dashboard</h2>
        <p class="status-subtitle">Check data readiness and generate signal inflection reports</p>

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
        </div>

        <!-- Collection runs automatically via GitHub Actions -->

        <div class="settings-row">
            <label>Market
                <select id="scan-market">
                    <option value="ALL">All Markets</option>
                    <option value="US">US Only</option>
                    <option value="KR">KR Only</option>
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

        <!-- Legacy full scan (hidden by default) -->
        <details class="legacy-section visible">
            <summary>Advanced: Full Backtest Scan (client-side, uses Vercel API)</summary>
            <div class="settings-row" style="margin-top:12px;">
                <label>Market
                    <label style="color:#e0e0e0;cursor:pointer;">
                        <input type="radio" name="legacy-market" value="US" checked> US
                    </label>
                    <label style="color:#e0e0e0;cursor:pointer;">
                        <input type="radio" name="legacy-market" value="KR"> KR
                    </label>
                </label>
                <label>Years <input type="number" id="legacy-years" value="3" min="1" max="10" step="0.5"></label>
                <label>N stocks <input type="number" id="legacy-n" value="250" min="5" max="500"></label>
                <button class="btn btn-outline" onclick="startLegacyScan()">Run Full Scan</button>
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

    <!-- Scanner progress (chart generation) -->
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

    <!-- Report viewer (top bar + iframe) -->
    <div class="report-viewer" id="report-viewer">
        <div class="report-topbar">
            <div class="report-topbar-left">
                <button class="btn-back" onclick="backToDashboard()">&#8592; Back</button>
                <select class="report-selector" id="report-selector" onchange="switchReport()"></select>
            </div>
            <div class="report-topbar-right">
                <button class="btn btn-outline" onclick="savePDF()">Save PDF</button>
            </div>
        </div>
        <iframe class="report-frame" id="report-frame"></iframe>
    </div>

<script>
let polling = null;
let dataReady = {US: false, KR: false};
let reportList = [];
let currentReport = null;
let scanRunning = false;
let scanAborted = false;

// ── Init ──
(async function init() {
    await checkDataStatus();
    loadReportHistory();
})();

// ── Data readiness check ──
async function checkDataStatus() {
    try {
        const res = await fetch('/api/signals/summary');
        const s = await res.json();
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

        updateActionButton(s);
    } catch(e) {
        document.getElementById('us-status').innerHTML = '<span class="mc-warn">Error loading</span>';
        document.getElementById('kr-status').innerHTML = '<span class="mc-warn">Error loading</span>';
    }
}

function updateActionButton(summary) {
    const btn = document.getElementById('scanner-btn');
    const hint = document.getElementById('action-hint');
    const anyData = dataReady.US || dataReady.KR;

    if (anyData) {
        btn.disabled = false;
        btn.textContent = 'Generate DB Report';
        btn.onclick = function() { generateReport(); };
        hint.textContent = 'Generates inflection report from DB data (~30 seconds)';
    } else {
        btn.disabled = true;
        btn.textContent = 'No DB Data Available';
        hint.textContent = 'Data collection runs automatically via GitHub Actions';
    }
}

// ── DB Report Generation ──
async function generateReport() {
    const market = document.getElementById('scan-market').value;
    const lookback = document.getElementById('lookback').value;

    try {
        const res = await fetch('/api/scanner/generate-report', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({market, lookback: +lookback}),
        });
        const data = await res.json();
        if (data.status === 'already_running') return;

        document.getElementById('data-status').style.display = 'none';
        document.getElementById('scanner-section').classList.add('visible');

        if (polling) clearInterval(polling);
        polling = setInterval(checkScanStatus, 2000);
    } catch(e) { alert('Failed to start report generation'); }
}

async function checkScanStatus() {
    try {
        const res = await fetch('/api/status');
        const data = await res.json();

        if (data.scan_time) {
            document.getElementById('scan-time').textContent = 'Last: ' + data.scan_time;
        }

        if (data.scanning) {
            showScanProgress(data);
        } else if (data.has_report) {
            showReportAfterScan();
            if (polling) { clearInterval(polling); polling = null; }
        }
    } catch(e) {}
}

function showScanProgress(data) {
    document.getElementById('data-status').style.display = 'none';
    document.getElementById('scanner-section').classList.add('visible');
    document.getElementById('report-viewer').classList.remove('visible');

    const pct = data.total > 0 ? Math.round((data.progress / data.total) * 100) : 0;
    const bar = document.getElementById('progress-bar');
    bar.style.width = pct + '%';
    bar.textContent = pct + '%';

    document.getElementById('progress-ticker').textContent = data.current_ticker || 'Processing...';
    document.getElementById('progress-count').textContent =
        data.progress + ' / ' + data.total + ' inflection charts';

    const log = document.getElementById('progress-log');
    log.innerHTML = data.messages.map(m => '<div>' + m + '</div>').join('');
    log.scrollTop = log.scrollHeight;
}

function showReportAfterScan() {
    document.getElementById('scanner-section').classList.remove('visible');
    loadReportHistory().then(() => {
        viewReport('__latest__');
    });
}

// ── Client-side Full Scan (replaces legacy server-side scan) ──
async function startLegacyScan() {
    if (scanRunning) return;
    scanRunning = true;
    scanAborted = false;

    const lookback = +document.getElementById('lookback').value;
    const years = +document.getElementById('legacy-years').value;
    const nStocks = +document.getElementById('legacy-n').value;
    const market = document.querySelector('input[name="legacy-market"]:checked').value;
    const concurrency = 3;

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
                addLog('[' + completed + '/' + tickers.length + '] ' + ticker + ' done (' + dt + 's) \u2014 ' + data.signal);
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
    }
    finishLegacyScan();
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
    document.getElementById('data-status').style.display = '';
}

function stopLegacyScan() {
    scanAborted = true;
    addLog('Scan stopped by user.');
}

// ── Report History ──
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
            + '<button class="btn-view" onclick="viewReport(\'' + r.filename + '\')">View</button>'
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
    sel.innerHTML = '';
    for (const r of reportList) {
        const opt = document.createElement('option');
        opt.value = r.filename;
        const label = r.mode === 'db-backed' ? 'DB' : 'Full';
        opt.textContent = r.date + ' ' + r.time + ' \u2014 ' + r.market + ' (' + label + ')';
        sel.appendChild(opt);
    }
    const latestOpt = document.createElement('option');
    latestOpt.value = '__latest__';
    latestOpt.textContent = 'Latest (in-memory)';
    sel.insertBefore(latestOpt, sel.firstChild);
}

// ── View / Toggle ──
function viewReport(filename) {
    currentReport = filename;
    const frame = document.getElementById('report-frame');

    if (filename === '__latest__') {
        frame.src = '/api/report?' + Date.now();
    } else {
        frame.src = '/api/scanner/report/' + encodeURIComponent(filename) + '?' + Date.now();
    }

    const sel = document.getElementById('report-selector');
    sel.value = filename;

    document.getElementById('data-status').style.display = 'none';
    document.getElementById('scanner-section').classList.remove('visible');
    document.getElementById('report-viewer').classList.add('visible');
}

function switchReport() {
    const sel = document.getElementById('report-selector');
    viewReport(sel.value);
}

function backToDashboard() {
    document.getElementById('report-viewer').classList.remove('visible');
    document.getElementById('data-status').style.display = '';
    loadReportHistory();
}

// Auto-adjust defaults
document.querySelectorAll('input[name="legacy-market"]').forEach(r => {
    r.addEventListener('change', () => {
        document.getElementById('legacy-n').value = r.value === 'KR' ? 150 : 250;
    });
});

function savePDF() {
    const frame = document.getElementById('report-frame');
    if (frame && frame.contentWindow) {
        frame.contentWindow.focus();
        frame.contentWindow.print();
    }
}
</script>
</body>
</html>"""


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def index(path=""):
    return PAGE_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}

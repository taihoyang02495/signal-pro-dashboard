"""
holdings_index.py — GET /holdings
Serves the Holdings page HTML.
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
    <title>Signal Pro — Holdings</title>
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
        .btn-outline { background: transparent; border: 1px solid #2a3a5e; color: #aaa; }
        .btn-outline:hover { border-color: #58a6ff; color: #58a6ff; }
        .btn-danger { background: #da3633; }
        .btn-danger:hover { background: #f85149; }
        .btn-sm { padding: 4px 12px; font-size: 12px; }

        /* Input state */
        .input-state {
            text-align: center; padding: 40px 24px; color: #666;
            max-width: 700px; margin: 0 auto;
        }
        .input-state h2 { color: #888; font-size: 24px; margin-bottom: 8px; }
        .input-state p { font-size: 14px; margin-bottom: 24px; color: #888; }
        .ticker-input-area {
            text-align: left; margin: 0 auto; max-width: 600px;
        }
        .ticker-input-area textarea {
            width: 100%; background: #0d1117; border: 1px solid #2a3a5e;
            color: #e0e0e0; padding: 12px; border-radius: 8px;
            font-family: 'SF Mono', Consolas, monospace; font-size: 14px;
            resize: vertical; line-height: 1.6;
        }
        .ticker-input-area textarea:focus { outline: none; border-color: #58a6ff; }
        .ticker-input-area textarea::placeholder { color: #444; }
        .input-help {
            display: flex; justify-content: space-between; align-items: center;
            margin-top: 8px; font-size: 12px; color: #888;
        }
        .input-actions { display: flex; gap: 8px; }
        .preset-section {
            margin-top: 16px; display: flex; gap: 8px;
            align-items: center; justify-content: center; flex-wrap: wrap;
        }
        .preset-label { color: #666; font-size: 13px; }

        /* Progress */
        .progress-section { padding: 24px; display: none; }
        .progress-section.visible { display: block; }
        .progress-bar-container {
            background: #21262d; border-radius: 8px; height: 24px;
            overflow: hidden; margin-bottom: 12px;
        }
        .progress-bar {
            height: 100%; background: linear-gradient(90deg, #238636, #58a6ff);
            border-radius: 8px; transition: width 0.3s ease;
            display: flex; align-items: center; justify-content: center;
            font-size: 11px; font-weight: 600; color: #fff; min-width: 40px;
        }

        /* Report section */
        .report-section { display: none; padding: 24px; max-width: 1400px; margin: 0 auto; }
        .report-section.visible { display: block; }
        .stat-cards { display: flex; gap: 16px; margin-bottom: 24px; flex-wrap: wrap; }
        .stat-card {
            background: #16213e; border: 1px solid #2a3a5e; border-radius: 10px;
            padding: 16px 24px; flex: 1; min-width: 140px; text-align: center;
        }
        .stat-card .value { font-size: 32px; font-weight: bold; color: #e0e0e0; }
        .stat-card .label { font-size: 12px; color: #888; margin-top: 4px; }

        h2.section-title {
            color: #e0e0e0; font-size: 20px; margin: 32px 0 16px 0;
            padding-bottom: 8px; border-bottom: 1px solid #2a3a5e;
        }

        /* Inflection cards */
        .inflection-card {
            background: #16213e; border: 1px solid #2a3a5e; border-radius: 10px;
            padding: 20px; margin-bottom: 16px;
        }
        .inflection-header {
            display: flex; justify-content: space-between; align-items: center;
        }
        .inflection-header h3 { color: #e0e0e0; margin: 0; font-size: 20px; }
        .inflection-header h3 a { color: #e0e0e0; text-decoration: none; }
        .inflection-header h3 a:hover { color: #58a6ff; text-decoration: underline; }
        .inflection-header .meta { text-align: right; font-size: 12px; color: #888; }
        .inflection-chart { width: 100%; margin-top: 12px; border-radius: 8px; }
        .transition-row {
            margin: 6px 0; padding: 8px 12px; background: #0d1b2a;
            border-radius: 6px; display: flex; align-items: center; gap: 12px;
        }
        .signal-badge {
            font-weight: bold; padding: 2px 8px; border: 1px solid;
            border-radius: 4px; font-size: 12px;
        }
        .signal-buy { color: #00e676; border-color: #00e676; }
        .signal-sell { color: #ff1744; border-color: #ff1744; }

        /* Full status table */
        .data-table { width: 100%; border-collapse: collapse; font-size: 13px; }
        .data-table th {
            background: #0d1b2a; color: #aaa; padding: 10px 12px; text-align: left;
            font-size: 12px; text-transform: uppercase; cursor: pointer;
            position: sticky; top: 0; z-index: 10;
        }
        .data-table th:hover { color: #e0e0e0; }
        .data-table td { border-top: 1px solid #1a2a44; padding: 8px 12px; }
        .data-table tr:hover { background: #161b22; }
        .data-table tr.inflection-row { background: #1e2d4a !important; }
    </style>
</head>
<body>
<div class="nav-bar">
  <a href="/" class="nav-link">Signals DB</a>
  <a href="/dashboard" class="nav-link">Dashboard</a>
  <a href="/holdings" class="nav-link active">Holdings</a>
  <a href="/ticker" class="nav-link">Single Ticker</a>
</div>
    <div class="toolbar">
        <h1>SIGNAL PRO HOLDINGS</h1>
        <div class="toolbar-right">
            <span class="scan-time" id="scan-time"></span>
        </div>
    </div>

    <!-- Input state -->
    <div class="input-state" id="input-state">
        <h2>Holdings Analysis</h2>
        <p>Enter your portfolio tickers to check signals from the database</p>
        <div class="ticker-input-area">
            <textarea id="ticker-input" rows="5"
                placeholder="Enter tickers separated by commas or newlines&#10;e.g. AAPL, NVDA, MSFT, GOOGL&#10;For Korean: 005930.KS, 000660.KS"></textarea>
            <div class="input-help">
                <span id="ticker-count">0 tickers</span>
                <div class="input-actions">
                    <button class="btn btn-sm btn-outline" onclick="loadSaved()">Load Saved</button>
                    <button class="btn btn-sm btn-outline" onclick="saveTickers()">Save</button>
                    <button class="btn btn-sm btn-outline" onclick="clearTickers()">Clear</button>
                    <button class="btn btn-sm" onclick="analyzeTickers()">Analyze</button>
                </div>
            </div>
        </div>
        <div class="preset-section">
            <span class="preset-label">Presets:</span>
            <button class="btn btn-sm btn-outline" onclick="setPreset('mag7')">Mag 7</button>
            <button class="btn btn-sm btn-outline" onclick="setPreset('faang')">FAANG+</button>
            <button class="btn btn-sm btn-outline" onclick="setPreset('semis')">Semiconductors</button>
            <button class="btn btn-sm btn-outline" onclick="setPreset('kr_top')">KR Top 10</button>
        </div>
    </div>

    <!-- Progress -->
    <div class="progress-section" id="progress-section">
        <div class="progress-bar-container">
            <div class="progress-bar" id="progress-bar" style="width:0%">Analyzing...</div>
        </div>
    </div>

    <!-- Report section -->
    <div class="report-section" id="report-section">
        <div class="stat-cards" id="stat-cards"></div>

        <h2 class="section-title" id="inflection-title" style="display:none;">Signal Changes</h2>
        <div id="inflection-cards"></div>

        <h2 class="section-title">All Holdings</h2>
        <div style="overflow-x:auto;">
            <table class="data-table">
                <thead id="table-head"></thead>
                <tbody id="table-body"></tbody>
            </table>
        </div>
    </div>

<script>
const PRESETS = {
    mag7: 'AAPL, NVDA, MSFT, GOOGL, AMZN, META, TSLA',
    faang: 'AAPL, AMZN, GOOGL, META, NFLX, NVDA, MSFT, TSLA, AVGO, AMD',
    semis: 'NVDA, AMD, AVGO, QCOM, TXN, INTC, AMAT, LRCX, KLAC, MCHP, MRVL, ON, NXPI, ARM, TSM',
    kr_top: '005930.KS, 000660.KS, 373220.KS, 005380.KS, 051910.KS, 006400.KS, 035420.KS, 000270.KS, 068270.KS, 035720.KS',
};

let lastResults = null;
let sortCol = 'score';
let sortAsc = false;

// Count tickers on input
document.getElementById('ticker-input').addEventListener('input', updateCount);
function updateCount() {
    const tickers = parseTickers();
    document.getElementById('ticker-count').textContent = tickers.length + ' tickers';
}

function parseTickers() {
    const raw = document.getElementById('ticker-input').value;
    return raw.split(/[,\n\r]+/).map(t => t.trim().toUpperCase()).filter(t => t.length > 0);
}

function setPreset(key) {
    document.getElementById('ticker-input').value = PRESETS[key] || '';
    updateCount();
}

function saveTickers() {
    const val = document.getElementById('ticker-input').value;
    localStorage.setItem('signalpro_holdings', val);
    alert('Saved to browser storage');
}

function loadSaved() {
    const saved = localStorage.getItem('signalpro_holdings');
    if (saved) {
        document.getElementById('ticker-input').value = saved;
        updateCount();
    } else {
        alert('No saved tickers found');
    }
}

function clearTickers() {
    document.getElementById('ticker-input').value = '';
    updateCount();
}

// Load saved on startup
(function() {
    const saved = localStorage.getItem('signalpro_holdings');
    if (saved) {
        document.getElementById('ticker-input').value = saved;
        updateCount();
    }
})();

async function analyzeTickers() {
    const tickers = parseTickers();
    if (tickers.length === 0) { alert('Enter at least one ticker'); return; }

    document.getElementById('input-state').style.display = 'none';
    document.getElementById('progress-section').classList.add('visible');

    try {
        const res = await fetch('/api/holdings/analyze?tickers=' + tickers.join(','));
        const data = await res.json();
        lastResults = data;
        renderReport(data);
    } catch(e) {
        alert('Analysis failed: ' + e.message);
        document.getElementById('input-state').style.display = '';
        document.getElementById('progress-section').classList.remove('visible');
    }
}

function fmtPrice(v, market) {
    if (v === null || v === undefined) return '\u2014';
    if (market === 'KR') return '\u20A9' + Math.round(v).toLocaleString();
    return '$' + Number(v).toFixed(2);
}

function fmtNum(v, dec) {
    if (v === null || v === undefined) return '\u2014';
    return Number(v).toFixed(dec === undefined ? 1 : dec);
}

function renderReport(data) {
    document.getElementById('progress-section').classList.remove('visible');
    const report = document.getElementById('report-section');
    report.classList.add('visible');
    document.getElementById('scan-time').textContent = 'Ref: ' + data.ref_date;

    const results = data.results || [];
    const charts = data.charts || {};
    const inflections = results.filter(r => r.has_transition);
    const buys = results.filter(r => r.signal === 'BUY').length;
    const sells = results.filter(r => r.signal === 'SELL').length;

    // Stat cards
    document.getElementById('stat-cards').innerHTML = [
        {v: results.length, l: 'Total Holdings'},
        {v: buys, l: 'BUY Signals', c: '#00e676'},
        {v: sells, l: 'SELL Signals', c: '#ff1744'},
        {v: inflections.length, l: 'Signal Changes', c: '#f0883e'},
        {v: data.failed?.length || 0, l: 'Not in DB'},
    ].map(s => '<div class="stat-card"><div class="value"'
        + (s.c ? ' style="color:'+s.c+'"' : '') + '>'
        + s.v + '</div><div class="label">' + s.l + '</div></div>').join('');

    // Inflection cards
    const cardsEl = document.getElementById('inflection-cards');
    const titleEl = document.getElementById('inflection-title');
    if (inflections.length > 0) {
        titleEl.style.display = '';
        cardsEl.innerHTML = inflections.map(r => {
            const sigCls = r.flip_to === 'BUY' ? 'signal-buy' : 'signal-sell';
            const arrow = r.flip_from + ' \u2192 ' + r.flip_to;
            const chart = charts[r.ticker]
                ? '<img src="data:image/png;base64,' + charts[r.ticker]
                  + '" class="inflection-chart"/>' : '';
            return '<div class="inflection-card">'
                + '<div class="inflection-header">'
                + '<h3><a href="/ticker?t=' + r.ticker + '">' + r.ticker + '</a>'
                + ' <span style="color:#888;font-size:13px;">' + (r.company_name||'') + '</span>'
                + ' <span style="color:#888;font-size:14px;margin-left:8px;">' + fmtPrice(r.close, r.market) + '</span></h3>'
                + '<div class="meta">Score: ' + fmtNum(r.score) + ' | '
                + (r.best_strategy||'').replace(/^S\d+\s*/,'') + '</div></div>'
                + '<div class="transition-row">'
                + '<span style="color:#aaa;font-size:13px;">' + (r.flip_date||'') + '</span>'
                + '<span class="signal-badge ' + sigCls + '">' + arrow + '</span></div>'
                + chart + '</div>';
        }).join('');
    } else {
        titleEl.style.display = 'none';
        cardsEl.innerHTML = '';
    }

    // Full table
    renderTable(results);
}

function renderTable(results) {
    document.getElementById('table-head').innerHTML = '<tr>'
        + '<th onclick="sortTable(\'ticker\')">Ticker</th>'
        + '<th onclick="sortTable(\'company_name\')">Company</th>'
        + '<th onclick="sortTable(\'signal\')">Signal</th>'
        + '<th>Change</th>'
        + '<th onclick="sortTable(\'close\')">Price</th>'
        + '<th onclick="sortTable(\'score\')">Score</th>'
        + '<th onclick="sortTable(\'cagr\')">CAGR%</th>'
        + '<th onclick="sortTable(\'sharpe\')">Sharpe</th>'
        + '<th onclick="sortTable(\'rsi\')">RSI</th>'
        + '<th onclick="sortTable(\'adx\')">ADX</th>'
        + '<th onclick="sortTable(\'ema_state\')">EMA</th></tr>';

    const sorted = [...results].sort((a,b) => {
        let va = a[sortCol], vb = b[sortCol];
        if (va == null) va = sortAsc ? Infinity : -Infinity;
        if (vb == null) vb = sortAsc ? Infinity : -Infinity;
        if (typeof va === 'string') return sortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
        return sortAsc ? va - vb : vb - va;
    });

    document.getElementById('table-body').innerHTML = sorted.map(r => {
        const sigCls = r.signal === 'BUY' ? 'signal-buy' : 'signal-sell';
        let changeCell = '<td style="color:#555;">\u2014</td>';
        if (r.has_transition) {
            const toCls = r.flip_to === 'BUY' ? 'signal-buy' : 'signal-sell';
            changeCell = '<td><span class="signal-badge ' + toCls + '">'
                + r.flip_from + ' \u2192 ' + r.flip_to + '</span>'
                + '<div style="font-size:10px;color:#666;">' + (r.flip_date||'') + '</div></td>';
        }
        const rowCls = r.has_transition ? ' class="inflection-row"' : '';
        return '<tr' + rowCls + ' onclick="window.location=\'/ticker?t=' + r.ticker + '\'" style="cursor:pointer;">'
            + '<td><strong>' + r.ticker + '</strong></td>'
            + '<td style="color:#888;">' + (r.company_name||'') + '</td>'
            + '<td><span class="signal-badge ' + sigCls + '">' + (r.signal||'\u2014') + '</span></td>'
            + changeCell
            + '<td>' + fmtPrice(r.close, r.market) + '</td>'
            + '<td>' + fmtNum(r.score) + '</td>'
            + '<td>' + fmtNum(r.cagr) + '%</td>'
            + '<td>' + fmtNum(r.sharpe, 2) + '</td>'
            + '<td>' + fmtNum(r.rsi) + '</td>'
            + '<td>' + fmtNum(r.adx) + '</td>'
            + '<td style="color:#888;">' + (r.ema_state||'\u2014') + '</td>'
            + '</tr>';
    }).join('');
}

function sortTable(col) {
    if (sortCol === col) sortAsc = !sortAsc;
    else { sortCol = col; sortAsc = false; }
    if (lastResults) renderTable(lastResults.results || []);
}
</script>
</body>
</html>"""


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def index(path=""):
    return PAGE_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}

"""
holdings_index.py — GET /holdings
Serves the Holdings page HTML.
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
    <title>Signal Pro — Holdings</title>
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
        .signal-buy { color: var(--buy); border-color: var(--buy); }
        .signal-sell { color: var(--sell); border-color: var(--sell); }
        .score-cell { position: relative; min-width: 48px; }
        .score-bar { height: 3px; border-radius: 2px; margin-top: 3px; }

        /* Full status table */
        .data-table { width: 100%; border-collapse: collapse; font-size: 13px; }
        .data-table th {
            background: #0d1b2a; color: #aaa; padding: 10px 12px; text-align: left;
            font-size: 12px; text-transform: uppercase; cursor: pointer;
            position: sticky; top: 0; z-index: 10;
        }
        .data-table th:hover { color: var(--fg); }
        .data-table th.sort-asc::after { content: ' \2191'; color: var(--accent); font-size: 11px; }
        .data-table th.sort-desc::after { content: ' \2193'; color: var(--accent); font-size: 11px; }
        .data-table td { border-top: 1px solid #1a2a44; padding: 8px 12px; }
        .data-table tr:hover { background: #161b22; }
        .data-table tr.inflection-row { background: #1e2d4a !important; }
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
    <script src="https://cdn.plot.ly/plotly-2.35.0.min.js" defer></script>
</head>
<body>
<div class="nav-bar">
  <a href="/" class="nav-link">Signals DB</a>
  <a href="/dashboard" class="nav-link">Dashboard</a>
  <a href="/holdings" class="nav-link active">Holdings</a><a href="/portfolio" class="nav-link">Model Portfolio</a>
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
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px;">
            <button class="btn btn-sm btn-outline" id="new-analysis-btn" onclick="resetToInput()" style="display:none;">&#8592; New Analysis</button>
            <span class="scan-time" id="scan-time"></span>
        </div>
        <div style="display:flex;gap:24px;align-items:flex-start;flex-wrap:wrap;margin-bottom:24px;">
            <div class="stat-cards" id="stat-cards" style="flex:1;min-width:300px;"></div>
            <div id="donut-chart" style="width:180px;height:180px;flex-shrink:0;"></div>
        </div>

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
    showToast('Saved to browser storage', 'ok');
}

function loadSaved() {
    const saved = localStorage.getItem('signalpro_holdings');
    if (saved) {
        document.getElementById('ticker-input').value = saved;
        updateCount();
    } else {
        showToast('No saved tickers found', 'warn');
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
    if (tickers.length === 0) { showToast('Enter at least one ticker', 'warn'); return; }

    document.getElementById('input-state').style.display = 'none';
    document.getElementById('progress-section').classList.add('visible');

    try {
        const res = await fetch('/api/holdings/analyze?tickers=' + tickers.join(','));
        const data = await res.json();
        lastResults = data;
        renderReport(data);
    } catch(e) {
        showToast('Analysis failed: ' + e.message, 'error');
        document.getElementById('input-state').style.display = '';
        document.getElementById('progress-section').classList.remove('visible');
    }
}

function fmtPrice(v, market) {
    if (v === null || v === undefined) return '\u2014';
    if (market === 'KR') return '\u20A9' + Math.round(v).toLocaleString();
    if (market === 'TW') return 'NT$' + Number(v).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2});
    return '$' + Number(v).toFixed(2);
}

function fmtNum(v, dec) {
    if (v === null || v === undefined) return '\u2014';
    return Number(v).toFixed(dec === undefined ? 1 : dec);
}

function scoreBar(v) {
    if (v === null || v === undefined) return '<td class="score-cell">\u2014</td>';
    var n = Number(v), pct = Math.min(n / 10 * 100, 100);
    var color = n >= 5 ? 'var(--buy)' : n >= 2 ? 'var(--warning)' : 'var(--sell)';
    return '<td class="score-cell">' + n.toFixed(1)
        + '<div class="score-bar" style="width:' + pct + '%;background:' + color + ';"></div></td>';
}

function resetToInput() {
    document.getElementById('report-section').classList.remove('visible');
    document.getElementById('input-state').style.display = '';
    document.getElementById('new-analysis-btn').style.display = 'none';
    document.getElementById('scan-time').textContent = '';
    if (typeof Plotly !== 'undefined') Plotly.purge('donut-chart');
    lastResults = null;
}

function renderReport(data) {
    document.getElementById('progress-section').classList.remove('visible');
    const report = document.getElementById('report-section');
    report.classList.add('visible');
    document.getElementById('new-analysis-btn').style.display = '';
    document.getElementById('scan-time').textContent = 'Ref: ' + data.ref_date;

    const results = data.results || [];
    const charts = data.charts || {};
    const inflections = results.filter(r => r.has_transition);
    const buys = results.filter(r => r.signal === 'BUY').length;
    const sells = results.filter(r => r.signal === 'SELL').length;

    // Stat cards
    document.getElementById('stat-cards').innerHTML = [
        {v: results.length, l: 'Total Holdings'},
        {v: buys, l: 'BUY Signals', c: '#3fb950'},
        {v: sells, l: 'SELL Signals', c: '#f85149'},
        {v: inflections.length, l: 'Signal Changes', c: '#f0883e'},
        {v: data.failed?.length || 0, l: 'Not in DB'},
    ].map(s => '<div class="stat-card"><div class="value"'
        + (s.c ? ' style="color:'+s.c+'"' : '') + '>'
        + s.v + '</div><div class="label">' + s.l + '</div></div>').join('');

    // Portfolio donut chart
    if (typeof Plotly !== 'undefined' && (buys + sells) > 0) {
        Plotly.react('donut-chart', [{
            values: [buys, sells],
            labels: ['BUY', 'SELL'],
            type: 'pie', hole: 0.6,
            marker: { colors: ['#3fb950', '#f85149'] },
            textinfo: 'label+value',
            textfont: { color: '#e6edf3', size: 11 },
            hoverinfo: 'label+percent+value',
            sort: false
        }], {
            margin: { t: 0, b: 0, l: 0, r: 0 },
            paper_bgcolor: 'transparent', plot_bgcolor: 'transparent',
            showlegend: false,
            annotations: [{
                text: '<b>' + results.length + '</b>',
                showarrow: false, font: { size: 20, color: '#e6edf3' }
            }]
        }, { displayModeBar: false, staticPlot: true });
    }

    // Inflection cards
    const cardsEl = document.getElementById('inflection-cards');
    const titleEl = document.getElementById('inflection-title');
    if (inflections.length > 0) {
        titleEl.style.display = '';
        cardsEl.innerHTML = inflections.map(r => {
            const sigCls = r.flip_to === 'BUY' ? 'signal-buy' : 'signal-sell';
            const arrow = r.flip_from + ' \u2192 ' + r.flip_to;
            const chart = charts[r.ticker]
                ? '<img data-src="data:image/png;base64,' + charts[r.ticker]
                  + '" class="inflection-chart lazy-chart" style="background:var(--bg3);min-height:200px;"/>' : '';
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
        // Lazy-load chart images as they scroll into view
        const lazyImgs = cardsEl.querySelectorAll('img.lazy-chart[data-src]');
        if (lazyImgs.length) {
            const obs = new IntersectionObserver(function(entries) {
                entries.forEach(function(e) {
                    if (e.isIntersecting) {
                        e.target.src = e.target.getAttribute('data-src');
                        e.target.removeAttribute('data-src');
                        e.target.classList.remove('lazy-chart');
                        obs.unobserve(e.target);
                    }
                });
            }, { rootMargin: '200px' });
            lazyImgs.forEach(function(img) { obs.observe(img); });
        }
    } else {
        titleEl.style.display = 'none';
        cardsEl.innerHTML = '';
    }

    // Full table
    renderTable(results);
}

const TREND_COLORS = {uptrend:'#2e7d32', short_break:'#b38600', rebound:'#757575', weak:'#c62828'};
function trendCell(t) {
    if (!t || !t.state) return '<td style="color:#666;">\ub370\uc774\ud130 \ubd80\uc871</td>';
    const col = TREND_COLORS[t.state] || '#757575';
    const tip = '120\uc77c\uc120 ' + (t.above120 ? '\uc704' : '\uc544\ub798') + ', 20/120 ' + (t.align === 'up' ? '\uc815\ubc30\uc5f4' : '\uc5ed\ubc30\uc5f4') + ' \u00b7 \ud45c\uc2dc \uc804\uc6a9, \ub9e4\ub3c4 \uc2e0\ud638 \uc544\ub2d8';
    return '<td title="' + tip + '"><span class="signal-badge" style="background:' + col + '22;color:' + col + ';border:1px solid ' + col + '66;">'
        + t.label + '</span> <span style="font-size:10px;color:#888;">' + (t.state_sessions != null ? t.state_sessions + '\uc77c' : '') + (t.new ? ' \u00b7 \uc2e0\uaddc' : '') + '</span></td>';
}
function renderTable(results) {
    const cols = [
        {k:'ticker',l:'Ticker'},{k:'company_name',l:'Company'},{k:null,l:'\ucd94\uc138'},
        {k:null,l:'120\uc77c\uc120 \uc774\uaca9'},{k:'signal',l:'Signal (legacy)'},
        {k:null,l:'Change (legacy)'},{k:'close',l:'Price'},{k:'rsi',l:'RSI'},
        {k:'adx',l:'ADX'}
    ];
    document.getElementById('table-head').innerHTML = '<tr>' + cols.map(c => {
        if (!c.k) return '<th>' + c.l + '</th>';
        const cls = sortCol === c.k ? (sortAsc ? 'sort-asc' : 'sort-desc') : '';
        return '<th class="' + cls + '" onclick="sortTable(\'' + c.k + '\')">' + c.l + '</th>';
    }).join('') + '</tr>';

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
            + trendCell(r.trend)
            + '<td>' + (r.trend && r.trend.dist120 != null ? (r.trend.dist120 >= 0 ? '+' : '') + (r.trend.dist120*100).toFixed(1) + '%' : '\u2014') + '</td>'
            + '<td><span class="signal-badge ' + sigCls + '" style="opacity:.6">' + (r.signal||'\u2014') + '</span></td>'
            + changeCell
            + '<td>' + fmtPrice(r.close, r.market) + '</td>'
            + '<td>' + fmtNum(r.rsi) + '</td>'
            + '<td>' + fmtNum(r.adx) + '</td>'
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

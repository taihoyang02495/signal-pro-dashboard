"""
ticker_index.py — GET /ticker
Serves the Single Ticker page HTML.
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
<title>Signal Pro — Single Ticker</title>
<script src="https://cdn.plot.ly/plotly-2.35.0.min.js" defer></script>
<style>
  :root {
    --bg: #0d1117; --bg2: #161b22; --bg3: #21262d;
    --fg: #e6edf3; --fg2: #8b949e; --accent: #58a6ff;
    --buy: #3fb950; --sell: #f85149; --warning: #f0883e;
    --green: #3fb950; --red: #f85149; --yellow: #d29922;
    --border: #30363d; --border2: #2a3a5e;
    --btn-primary: #238636; --btn-primary-hover: #2ea043;
    --font-mono: 'SF Mono', 'Consolas', 'Monaco', monospace;
  }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
    background: var(--bg); color: var(--fg); line-height: 1.5;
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

  /* ── Header ── */
  .header {
    background: var(--bg2); border-bottom: 1px solid var(--border);
    padding: 16px 24px; display: flex; align-items: center; gap: 20px;
    flex-wrap: wrap;
  }
  .header h1 { font-size: 20px; font-weight: 700; color: var(--accent); white-space: nowrap; }
  .header .inputs { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  .header input, .header select {
    background: var(--bg3); border: 1px solid var(--border); color: var(--fg);
    padding: 8px 12px; border-radius: 6px; font-size: 14px;
    font-family: var(--font-mono);
  }
  .header input:focus { outline: none; border-color: var(--accent); }
  #ticker { width: 320px; }
  #years { width: 70px; }
  .btn {
    background: var(--accent); color: #000; border: none; padding: 8px 20px;
    border-radius: 6px; font-weight: 600; font-size: 14px; cursor: pointer;
    transition: opacity 0.2s;
  }
  .btn:hover { opacity: 0.85; }
  .btn:disabled { opacity: 0.4; cursor: not-allowed; }

  /* ── Loading ── */
  #loading {
    display: none; position: fixed; inset: 0; background: rgba(13,17,23,0.85);
    z-index: 999; justify-content: center; align-items: center;
    flex-direction: column; gap: 16px;
  }
  #loading.active { display: flex; }
  .spinner {
    width: 48px; height: 48px; border: 4px solid var(--border);
    border-top-color: var(--accent); border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  #loading-msg { color: var(--fg2); font-size: 16px; }

  /* Chart-area lazy-load placeholder (DB-mode page → live backtest in background). */
  .chart-loading {
    text-align: center; padding: 60px 20px;
    display: flex; flex-direction: column; align-items: center; gap: 16px;
  }
  .chart-loading .spinner { width: 40px; height: 40px; border-width: 3px; }
  .chart-loading .msg { color: var(--fg2); font-size: 15px; }
  .chart-loading .sub { color: #666; font-size: 12px; max-width: 480px; }

  /* ── Content ── */
  .content { max-width: 1440px; margin: 0 auto; padding: 20px 24px; }

  /* ── Signal Banner ── */
  .signal-banner {
    display: none; padding: 20px; border-radius: 8px; margin-bottom: 20px;
    border: 2px solid; text-align: center; position: relative;
  }
  .signal-banner.buy { border-color: var(--green); background: rgba(63,185,80,0.1); }
  .signal-banner.sell { border-color: var(--red); background: rgba(248,81,73,0.1); }
  .signal-banner.hold { border-color: var(--fg2); background: rgba(139,148,158,0.08); }
  .signal-text {
    font-size: 36px; font-weight: 800; font-family: var(--font-mono);
    letter-spacing: 2px;
  }
  #signal-company { color: var(--fg); font-weight: 600; }
  .signal-banner.buy #signal-label { color: var(--green); }
  .signal-banner.sell #signal-label { color: var(--red); }
  .signal-banner.hold #signal-label { color: var(--fg2); }
  .signal-meta { color: var(--fg2); font-size: 14px; margin-top: 8px; font-family: var(--font-mono); }
  .btn-print {
    position: absolute; bottom: 12px; right: 16px;
    background: transparent; border: 1px solid var(--border); border-radius: 6px;
    color: var(--fg2); padding: 6px 14px; font-size: 13px; cursor: pointer;
    font-family: var(--font-mono); transition: all 0.2s;
  }
  .btn-print:hover { background: var(--bg3); color: var(--fg); border-color: var(--fg2); }

  /* ── Print styles ── */
  @media print {
    @page { margin: 1cm; size: A4 portrait; }
    body { background: #fff !important; color: #000 !important; }
    .header, #loading, #error-msg, .tab-nav, .strategy-selector, #strategy-explanations,
    .btn-print, #suggest-dropdown, #batch-view { display: none !important; }
    #single-view { display: block !important; }
    .signal-banner { display: block !important; background: #fff !important; border-color: #333 !important; }
    .signal-text { color: #000 !important; }
    #signal-company { color: #333 !important; }
    .signal-banner.buy #signal-label { color: #16a34a !important; }
    .signal-banner.sell #signal-label { color: #dc2626 !important; }
    .signal-meta { color: #555 !important; }
    .card { background: #f9f9f9 !important; border-color: #ccc !important; color: #000 !important; }
    .card dt, .card dd { color: #000 !important; }
    .chart-container { border-color: #ccc !important; background: #fff !important; }
    .table-wrap table { border-color: #ccc !important; }
    .table-wrap th { background: #eee !important; color: #000 !important; border-color: #ccc !important; }
    .table-wrap td { color: #000 !important; border-color: #ddd !important; }
    .trade-log h2 { color: #000 !important; }
    #indicator-analysis { background: #f9f9f9 !important; border-color: #ccc !important; color: #000 !important; }
    .hidden { display: none !important; }
  }

  /* ── Cards ── */
  .cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; margin-bottom: 20px; }
  .card {
    background: var(--bg2); border: 1px solid var(--border); border-radius: 8px;
    padding: 16px;
  }
  .card h3 { font-size: 13px; color: var(--fg2); text-transform: uppercase; letter-spacing: 1px; margin-bottom: 12px; }
  .card .metric { display: flex; justify-content: space-between; padding: 4px 0; font-family: var(--font-mono); font-size: 13px; }
  .card .metric .label { color: var(--fg2); }
  .card .metric .value { color: var(--fg); font-weight: 600; }
  .card .metric .value.pos { color: var(--green); }
  .card .metric .value.neg { color: var(--red); }

  /* ── Indicator Analysis ── */
  #indicator-analysis {
    background: var(--bg2); border: 1px solid var(--border); border-radius: 8px;
    padding: 20px; margin-bottom: 20px;
  }
  #indicator-analysis h3 {
    font-size: 13px; color: var(--fg2); text-transform: uppercase;
    letter-spacing: 1px; margin: 0 0 14px 0;
  }
  .ia-section-label {
    font-size: 12px; color: var(--fg2); text-transform: uppercase;
    letter-spacing: 0.8px; margin: 16px 0 8px 0; font-weight: 600;
  }
  .ia-indicators {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
    gap: 10px; margin-bottom: 20px;
  }
  .ia-item {
    padding: 10px 12px; background: var(--bg); border: 1px solid var(--bg3);
    border-radius: 6px; font-size: 12px; font-family: var(--font-mono);
  }
  .ia-item .ia-name { color: var(--fg2); font-weight: 600; margin-bottom: 4px; }
  .ia-item .ia-interp { color: var(--fg); line-height: 1.4; }
  .ia-item .ia-interp b { font-weight: 700; }
  .ia-eval-table {
    width: 100%; border-collapse: collapse; font-family: var(--font-mono);
    font-size: 13px; margin-bottom: 16px;
  }
  .ia-eval-table td { padding: 8px 12px; border-bottom: 1px solid var(--bg3); }
  .ia-eval-table td:first-child { color: var(--fg2); width: 160px; }
  .ia-eval-table td:last-child { color: var(--fg); font-weight: 600; }
  .ia-summary {
    font-size: 13px; color: var(--fg); line-height: 1.5; padding: 12px;
    background: var(--bg); border: 1px solid var(--bg3); border-radius: 6px;
  }

  /* ── Strategy Explanations ── */
  #strategy-explanations {
    background: var(--bg2); border: 1px solid var(--border); border-radius: 8px;
    padding: 20px; margin-bottom: 20px;
  }
  #strategy-explanations h3 {
    font-size: 13px; color: var(--fg2); text-transform: uppercase;
    letter-spacing: 1px; margin: 0 0 16px 0;
  }
  .se-cards { display: flex; flex-direction: column; gap: 12px; }
  .se-card {
    background: var(--bg); border: 1px solid var(--bg3); border-radius: 6px;
    padding: 14px 16px;
  }
  .se-card-header { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; }
  .se-card-header .se-name {
    font-size: 14px; font-weight: 700; color: var(--fg);
    font-family: var(--font-mono);
  }
  .se-family {
    font-size: 10px; padding: 2px 8px; border-radius: 10px; font-weight: 600;
    text-transform: uppercase; letter-spacing: 0.5px;
  }
  .se-family.trend { background: rgba(88,166,255,0.15); color: #58a6ff; }
  .se-family.meanrev { background: rgba(210,153,34,0.15); color: #d29922; }
  .se-family.volume { background: rgba(63,185,80,0.15); color: #3fb950; }
  .se-family.multi { background: rgba(188,140,255,0.15); color: #bc8cff; }
  .se-family.bench { background: rgba(139,148,158,0.15); color: #8b949e; }
  .se-desc { font-size: 12px; color: var(--fg); line-height: 1.5; margin-bottom: 10px; }
  .se-signals { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .se-signal-box {
    font-size: 11px; font-family: var(--font-mono); padding: 8px 10px;
    border-radius: 4px; line-height: 1.6;
  }
  .se-signal-box.buy {
    background: rgba(63,185,80,0.06); border: 1px solid rgba(63,185,80,0.2); color: var(--fg);
  }
  .se-signal-box.sell {
    background: rgba(248,81,73,0.06); border: 1px solid rgba(248,81,73,0.2); color: var(--fg);
  }
  .se-signal-box .se-signal-label {
    font-weight: 700; font-size: 10px; text-transform: uppercase;
    letter-spacing: 0.5px; margin-bottom: 4px;
  }
  .se-signal-box.buy .se-signal-label { color: var(--green); }
  .se-signal-box.sell .se-signal-label { color: var(--red); }
  .se-signal-box ul { margin: 0; padding-left: 14px; }
  .se-signal-box li { margin-bottom: 2px; }
  @media (max-width: 700px) { .se-signals { grid-template-columns: 1fr; } }

  /* ── Strategy Table ── */
  .table-wrap {
    background: var(--bg2); border: 1px solid var(--border); border-radius: 8px;
    overflow-x: auto; margin-bottom: 20px;
  }
  table { width: 100%; border-collapse: collapse; font-family: var(--font-mono); font-size: 12px; }
  th {
    background: var(--bg3); padding: 10px 12px; text-align: right; color: var(--fg2);
    font-weight: 600; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px;
    cursor: pointer; user-select: none; white-space: nowrap; border-bottom: 1px solid var(--border);
  }
  th:first-child { text-align: left; }
  th:hover { color: var(--accent); }
  th.sort-asc::after { content: ' \2191'; color: var(--accent); font-size: 10px; }
  th.sort-desc::after { content: ' \2193'; color: var(--accent); font-size: 10px; }
  td { padding: 8px 12px; text-align: right; border-bottom: 1px solid var(--border); white-space: nowrap; }
  td:first-child { text-align: left; font-weight: 600; }
  tr:hover { background: var(--bg3); }
  tr.best-row { background: rgba(88,166,255,0.08); }
  .pos { color: var(--green); } .neg { color: var(--red); }

  /* ── Chart Tabs ── */
  .chart-section {
    margin-bottom: 20px;
    margin-left: calc(-50vw + 50%);
    margin-right: calc(-50vw + 50%);
    padding-left: 16px;
    padding-right: 16px;
  }
  .tab-nav {
    display: flex; gap: 4px; margin-bottom: 4px; flex-wrap: wrap;
    border-bottom: 1px solid var(--border); padding-bottom: 4px;
  }
  .tab-btn {
    background: transparent; border: none; color: var(--fg2); padding: 8px 16px;
    font-size: 13px; cursor: pointer; border-radius: 6px 6px 0 0;
    transition: all 0.2s; font-weight: 500;
  }
  .tab-btn:hover { color: var(--fg); background: var(--bg3); }
  .tab-btn.active { color: var(--accent); border-bottom: 2px solid var(--accent); font-weight: 600; }

  /* ── Strategy Selector ── */
  .strategy-selector {
    display: none;
    align-items: center;
    gap: 10px;
    padding: 8px 16px;
    background: var(--bg2);
    border-bottom: 1px solid var(--border);
    font-size: 13px;
    color: var(--fg2);
  }
  .strategy-selector.visible { display: flex; }
  .strategy-selector label { font-weight: 500; white-space: nowrap; }
  .strategy-selector select {
    background: var(--bg3);
    border: 1px solid var(--border);
    color: var(--fg);
    padding: 6px 10px;
    border-radius: 6px;
    font-size: 13px;
    font-family: var(--font-mono);
    cursor: pointer;
    min-width: 240px;
  }
  .strategy-selector select:focus { outline: none; border-color: var(--accent); }

  .chart-container { background: #1c2333; border: 1px solid #3a4252; border-radius: 0 0 8px 8px; padding: 0; min-height: 450px; }

  /* ── Trade Log ── */
  .trade-log { margin-bottom: 40px; }
  .trade-log h2 { font-size: 16px; margin-bottom: 12px; color: var(--fg2); }

  /* ── Batch Grid ── */
  .batch-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; margin-bottom: 20px; }
  .batch-card {
    background: var(--bg2); border: 1px solid var(--border); border-radius: 8px;
    padding: 16px; cursor: pointer; transition: border-color 0.2s;
  }
  .batch-card:hover { border-color: var(--accent); }
  .batch-card .ticker-name { font-size: 20px; font-weight: 700; font-family: var(--font-mono); }
  .batch-card .signal-badge {
    display: inline-block; padding: 2px 10px; border-radius: 12px; font-size: 12px;
    font-weight: 700; font-family: var(--font-mono); margin-left: 8px;
  }
  .badge-buy { background: rgba(63,185,80,0.2); color: var(--green); }
  .badge-sell { background: rgba(248,81,73,0.2); color: var(--red); }
  .badge-hold { background: rgba(139,148,158,0.15); color: var(--fg2); }

  /* ── Auto-suggest ── */
  #suggest-wrap { position: relative; }
  #suggest-dropdown {
    display: none; position: absolute; top: 100%; left: 0; right: 0;
    background: var(--bg2); border: 1px solid var(--border); border-radius: 0 0 6px 6px;
    max-height: 280px; overflow-y: auto; z-index: 200;
  }
  .suggest-item {
    padding: 8px 12px; font-size: 13px; font-family: var(--font-mono);
    cursor: pointer; color: var(--fg2);
  }
  .suggest-item:hover { background: var(--bg3); color: var(--fg); }

  /* ── Misc ── */
  #error-msg { display: none; background: rgba(248,81,73,0.1); border: 1px solid var(--red); border-radius: 8px; padding: 16px; margin-bottom: 20px; color: var(--red); }
  .hidden { display: none !important; }

  /* ── DB Quick View Bar ── */
  .db-quick-bar {
    display: none; background: var(--bg2); border-bottom: 2px solid var(--border);
    padding: 8px 24px; font-family: var(--font-mono); font-size: 13px;
    text-align: center; color: var(--fg2);
  }
  .db-quick-bar.active { display: block; }
  .db-quick-bar.buy { border-color: var(--green); color: var(--green); }
  .db-quick-bar.sell { border-color: var(--red); color: var(--red); }
  .db-quick-bar.hold { border-color: var(--fg2); }
</style>
</head>
<body>
<div class="nav-bar"><a href="/" class="nav-link">Signals DB</a><a href="/dashboard" class="nav-link">Dashboard</a><a href="/holdings" class="nav-link">Holdings</a><a href="/portfolio" class="nav-link">Model Portfolio</a><a href="/ticker" class="nav-link active">Single Ticker</a></div>

<!-- Header -->
<div class="header">
  <h1>SIGNAL PRO</h1>
  <div class="inputs">
    <select id="market" onchange="onMarketChange()" title="Market">
      <option value="US">US</option>
      <option value="KR">Korea</option>
      <option value="TW">Taiwan</option>
    </select>
    <div id="suggest-wrap">
      <input id="ticker" type="text" placeholder="Ticker(s): NVDA  or  NVDA, MSFT, GOOGL" value="NVDA">
      <div id="suggest-dropdown"></div>
    </div>
    <input id="years" type="number" value="3" min="1" max="20" step="0.5" title="Years">
    <button class="btn" id="run-btn" onclick="runAnalysis()">Run</button>
  </div>
</div>

<!-- DB Quick View Bar -->
<div id="db-quick-bar" class="db-quick-bar"></div>

<!-- Loading overlay -->
<div id="loading">
  <div class="spinner"></div>
  <div id="loading-msg">Analyzing...</div>
</div>

<div class="content">
  <div id="error-msg"></div>

  <!-- Single ticker results -->
  <div id="single-view" class="hidden">
    <div class="signal-banner" id="signal-banner">
      <div class="signal-text"><span id="signal-company"></span> — <span id="signal-label"></span></div>
      <div class="signal-meta" id="signal-meta"></div>
      <button class="btn-print" onclick="window.print()" title="Print / Save as PDF">🖨 Print Report</button>
    </div>

    <div class="cards" id="cards-area"></div>
    <div id="indicator-analysis" class="hidden"></div>

    <div class="table-wrap" id="strategy-table-wrap">
      <table id="strategy-table">
        <thead><tr id="table-head"></tr></thead>
        <tbody id="table-body"></tbody>
      </table>
    </div>

    <div class="chart-section">
      <div class="tab-nav" id="chart-tabs"></div>
      <div class="strategy-selector" id="strategy-selector">
        <label for="strategy-dropdown">Strategy:</label>
        <select id="strategy-dropdown" onchange="onStrategyChange()"></select>
      </div>
      <div class="chart-container" id="chart-area"></div>
    </div>

    <div class="trade-log" id="trade-log-section">
      <h2>Trade Log — <span id="trade-log-label"></span></h2>
      <div class="table-wrap">
        <table id="trade-table">
          <thead><tr><th>Date</th><th>Action</th><th>Price</th><th>Shares</th><th>P&L</th></tr></thead>
          <tbody id="trade-body"></tbody>
        </table>
      </div>
    </div>
    <div id="strategy-explanations" class="hidden"></div>
  </div>

  <!-- Batch results -->
  <div id="batch-view" class="hidden">
    <div class="batch-grid" id="batch-grid"></div>
    <div class="chart-section">
      <div class="tab-nav" id="batch-chart-tabs"></div>
      <div class="chart-container" id="batch-chart-area"></div>
    </div>
    <div class="table-wrap" id="batch-table-wrap">
      <table id="batch-table">
        <thead><tr id="batch-table-head"></tr></thead>
        <tbody id="batch-table-body"></tbody>
      </table>
    </div>
  </div>
</div>

<script>
const PLOTLY_LAYOUT_BASE = {
  paper_bgcolor: '#1c2333', plot_bgcolor: '#141d2b',
  font: { color: '#e6edf3', family: 'SF Mono, Consolas, monospace', size: 11 },
  margin: { t: 40, r: 20, b: 40, l: 60 },
  xaxis: { gridcolor: '#21262d', linecolor: '#30363d' },
  yaxis: { gridcolor: '#21262d', linecolor: '#30363d' },
  legend: { bgcolor: 'rgba(0,0,0,0)', font: { size: 10 } },
};
const PLOTLY_CONFIG = { responsive: true, displaylogo: false,
  modeBarButtonsToRemove: ['lasso2d','select2d'] };
// ── Plotly helper: use react() for efficient re-renders ──
const _plotlyInited = new Set();
function plotlyRender(el, traces, layout, config) {
    var id = typeof el === 'string' ? el : el.id;
    try {
        if (id && _plotlyInited.has(id)) {
            Plotly.react(el, traces, layout, config || PLOTLY_CONFIG);
        } else {
            Plotly.newPlot(el, traces, layout, config || PLOTLY_CONFIG);
            if (id) _plotlyInited.add(id);
        }
    } catch(e) {
        Plotly.newPlot(el, traces, layout, config || PLOTLY_CONFIG);
        if (id) _plotlyInited.add(id);
    }
}
const COLORS = ['#58a6ff','#3fb950','#f85149','#d29922','#bc8cff',
  '#f0883e','#a5d6ff','#7ee787','#ff7b72','#e3b341','#d2a8ff','#ffa657'];

// Korean ticker universe for auto-suggest
const KR_TICKERS = [
  {code:"005930",suffix:".KS",name:"Samsung Electronics"},{code:"000660",suffix:".KS",name:"SK Hynix"},
  {code:"373220",suffix:".KS",name:"LG Energy Solution"},{code:"207940",suffix:".KS",name:"Samsung Biologics"},
  {code:"006400",suffix:".KS",name:"Samsung SDI"},{code:"051910",suffix:".KS",name:"LG Chem"},
  {code:"005380",suffix:".KS",name:"Hyundai Motor"},{code:"000270",suffix:".KS",name:"Kia"},
  {code:"035420",suffix:".KS",name:"Naver"},{code:"035720",suffix:".KS",name:"Kakao"},
  {code:"068270",suffix:".KS",name:"Celltrion"},{code:"105560",suffix:".KS",name:"KB Financial"},
  {code:"055550",suffix:".KS",name:"Shinhan Financial"},{code:"005490",suffix:".KS",name:"POSCO Holdings"},
  {code:"012330",suffix:".KS",name:"Hyundai Mobis"},{code:"028260",suffix:".KS",name:"Samsung C&T"},
  {code:"003670",suffix:".KS",name:"POSCO Future M"},{code:"066570",suffix:".KS",name:"LG Electronics"},
  {code:"259960",suffix:".KS",name:"Krafton"},{code:"034730",suffix:".KS",name:"SK Inc"},
  {code:"003550",suffix:".KS",name:"LG Corp"},{code:"032830",suffix:".KS",name:"Samsung Life"},
  {code:"096770",suffix:".KS",name:"SK Innovation"},{code:"086790",suffix:".KS",name:"Hana Financial"},
  {code:"316140",suffix:".KS",name:"Woori Financial"},{code:"009150",suffix:".KS",name:"Samsung Electro-Mechanics"},
  {code:"017670",suffix:".KS",name:"SK Telecom"},{code:"030200",suffix:".KS",name:"KT"},
  {code:"000810",suffix:".KS",name:"Samsung Fire & Marine"},{code:"018260",suffix:".KS",name:"Samsung SDS"},
  {code:"033780",suffix:".KS",name:"KT&G"},{code:"352820",suffix:".KS",name:"HYBE"},
  {code:"003490",suffix:".KS",name:"Korean Air"},{code:"011200",suffix:".KS",name:"HMM"},
  {code:"138040",suffix:".KS",name:"Meritz Financial"},{code:"010130",suffix:".KS",name:"Korea Zinc"},
  {code:"090430",suffix:".KS",name:"Amorepacific"},{code:"267250",suffix:".KS",name:"HD Hyundai"},
  {code:"009540",suffix:".KS",name:"HD Korea Shipbuilding"},{code:"011070",suffix:".KS",name:"LG Innotek"},
  {code:"024110",suffix:".KS",name:"Industrial Bank of Korea"},{code:"000720",suffix:".KS",name:"Hyundai E&C"},
  {code:"015760",suffix:".KS",name:"Korea Electric Power"},{code:"047050",suffix:".KS",name:"POSCO International"},
  {code:"004020",suffix:".KS",name:"Hyundai Steel"},{code:"036570",suffix:".KS",name:"NCsoft"},
  {code:"302440",suffix:".KS",name:"SK Bioscience"},{code:"010140",suffix:".KS",name:"Samsung Heavy Industries"},
  {code:"326030",suffix:".KS",name:"SK Biopharmaceuticals"},{code:"180640",suffix:".KS",name:"Hanwha Solutions"},
  {code:"161390",suffix:".KS",name:"Hankook Tire"},{code:"097950",suffix:".KS",name:"CJ CheilJedang"},
  {code:"402340",suffix:".KS",name:"SK Square"},{code:"005830",suffix:".KS",name:"DB Insurance"},
  {code:"034220",suffix:".KS",name:"LG Display"},{code:"006800",suffix:".KS",name:"Mirae Asset Securities"},
  {code:"128940",suffix:".KS",name:"Hanmi Pharm"},{code:"000100",suffix:".KS",name:"Yuhan Corp"},
  {code:"051900",suffix:".KS",name:"LG H&H"},{code:"016360",suffix:".KS",name:"Samsung Securities"},
  {code:"271560",suffix:".KS",name:"Orion"},{code:"009830",suffix:".KS",name:"Hanwha Aerospace"},
  {code:"272210",suffix:".KS",name:"Hanwha Systems"},{code:"010950",suffix:".KS",name:"S-Oil"},
  {code:"034020",suffix:".KS",name:"Doosan Enerbility"},{code:"042660",suffix:".KS",name:"Hanwha Ocean"},
  {code:"241560",suffix:".KS",name:"Doosan Bobcat"},{code:"011780",suffix:".KS",name:"Kumho Petrochemical"},
  {code:"002790",suffix:".KS",name:"Amorepacific Group"},{code:"021240",suffix:".KS",name:"Coway"},
  {code:"009240",suffix:".KS",name:"Hanwha Investment"},{code:"000880",suffix:".KS",name:"Hanwha Corp"},
  {code:"004170",suffix:".KS",name:"Shinsegae"},{code:"139480",suffix:".KS",name:"E-Mart"},
  {code:"003410",suffix:".KS",name:"Ssangyong C&E"},{code:"007070",suffix:".KS",name:"GS Retail"},
  {code:"078930",suffix:".KS",name:"GS"},{code:"010620",suffix:".KS",name:"Hyundai Mipo Dockyard"},
  {code:"069960",suffix:".KS",name:"Hyundai Department Store"},
  {code:"247540",suffix:".KQ",name:"Ecopro BM"},{code:"086520",suffix:".KQ",name:"Ecopro"},
  {code:"263750",suffix:".KQ",name:"Pearl Abyss"},{code:"293490",suffix:".KQ",name:"Kakao Games"},
  {code:"068760",suffix:".KQ",name:"Celltrion Healthcare"},{code:"196170",suffix:".KQ",name:"Alteogen"},
  {code:"145020",suffix:".KQ",name:"Hugel"},{code:"041510",suffix:".KQ",name:"SM Entertainment"},
  {code:"112040",suffix:".KQ",name:"Wemade"},{code:"357780",suffix:".KQ",name:"Solus Advanced Materials"},
  {code:"253450",suffix:".KQ",name:"Studio Dragon"},{code:"035760",suffix:".KQ",name:"CJ ENM"},
  {code:"095340",suffix:".KQ",name:"ISC"},{code:"058470",suffix:".KQ",name:"Rino Industrial"},
  {code:"039030",suffix:".KQ",name:"Ion Technology"},{code:"108860",suffix:".KQ",name:"Selvas AI"},
  {code:"328130",suffix:".KQ",name:"Lutronic"},{code:"060310",suffix:".KQ",name:"3S"},
  {code:"067310",suffix:".KQ",name:"HLB"},{code:"141080",suffix:".KQ",name:"Remon"},
];

function getMarket() { return document.getElementById('market')?.value || 'US'; }
function currencySymbol() {
  const m = getMarket();
  if (m === 'KR') return '₩';
  if (m === 'TW') return 'NT$';
  return '$';
}

let currentData = null;
let batchData = null;
let currentTab = 'price_signals';
let selectedStrategyIdx = 0;  // index into currentData.results; 0 = best
// Race-guard for the DB-mode → live-backtest lazy-load. Each runAnalysis()
// call increments this; loadChartsLive() checks the token before applying
// late responses, so a user changing tickers mid-flight doesn't get the
// previous ticker's chart data overwriting the current view.
let _chartLoadToken = 0;

function showLoading(msg) {
  document.getElementById('loading-msg').textContent = msg || 'Analyzing...';
  document.getElementById('loading').classList.add('active');
}
function hideLoading() { document.getElementById('loading').classList.remove('active'); }
function showError(msg) {
  const el = document.getElementById('error-msg');
  el.textContent = msg; el.style.display = 'block';
}
function hideError() { document.getElementById('error-msg').style.display = 'none'; }

// ── Lazy-load charts (DB-mode page → live backtest in background) ──
// Called from renderSingle() when the initial response was source='db'.
// Fires a parallel /api/ticker/analyze with source='live' and replaces the
// chart-area spinner with charts when the response arrives. The token guard
// drops late responses if the user switched tickers mid-flight.
async function loadChartsLive(ticker, years, market, token) {
  const chartArea = document.getElementById('chart-area');
  try {
    const resp = await fetch('/api/ticker/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ticker, years, market, source: 'live' }),
    });
    const liveData = await resp.json();
    // Bail if user moved on (a later runAnalysis bumped the token).
    if (token !== _chartLoadToken) return;
    if (!resp.ok) throw new Error(liveData.error || 'Server error');
    // Promote live data to currentData so chart-tab clicks use the equity curves.
    currentData = liveData;
    selectedStrategyIdx = 0;
    renderChartTabs(liveData);
    if (liveData.results && liveData.results[0]) {
      renderTradeLog(liveData.results[0]);
    }
  } catch (e) {
    if (token !== _chartLoadToken) return;
    if (chartArea) {
      // Graceful escape hatch — show error + the legacy manual button.
      chartArea.innerHTML = '<div class="chart-loading">'
        + '<p style="color:#f85149;margin:0;">Charts failed to load: ' + (e.message || 'unknown error') + '</p>'
        + '<button onclick="window._analysisSource=\'live\';runAnalysis()" '
        + 'style="padding:12px 32px;font-size:16px;background:#3b82f6;color:white;border:none;border-radius:8px;cursor:pointer;">'
        + '📈 Retry Live Backtest</button>'
        + '</div>';
    }
  }
}

// ── Run analysis ─────────────────────────────────────────────────────
async function runAnalysis() {
  const raw = document.getElementById('ticker').value.trim();
  const years = parseFloat(document.getElementById('years').value) || 5;
  if (!raw) return;

  // Bump the chart-load race token. Any in-flight loadChartsLive() from a
  // prior ticker will detect the mismatch on response and bail out.
  _chartLoadToken += 1;

  hideError();
  // Clear stale DB quick-view bar
  const qbar = document.getElementById('db-quick-bar');
  if (qbar) { qbar.className = 'db-quick-bar'; qbar.innerHTML = ''; }
  document.getElementById('single-view').classList.add('hidden');
  document.getElementById('batch-view').classList.add('hidden');

  const market = getMarket();
  let tickers = raw.split(/[,\s]+/).filter(Boolean);

  // Auto-append Korean suffix if needed
  if (market === 'KR') {
    tickers = tickers.map(t => {
      if (/\.(KS|KQ)$/i.test(t)) return t;
      const kr = KR_TICKERS.find(k => k.code === t);
      return t + (kr ? kr.suffix : '.KS');
    });
  }

  const isBatch = tickers.length > 1;

  document.getElementById('run-btn').disabled = true;

  // DB Quick View - instant data from Signals DB
  if (!isBatch) {
    try {
      const qr = await fetch('/api/ticker/' + encodeURIComponent(tickers[0]) + '/quick');
      const qd = await qr.json();
      const bar = document.getElementById('db-quick-bar');
      if (qd.found) {
        const sigType = (qd.signal || '').toLowerCase().includes('buy') ? 'buy'
                      : (qd.signal || '').toLowerCase().includes('sell') ? 'sell' : 'hold';
        bar.className = 'db-quick-bar active ' + sigType;
        bar.textContent = 'DB: ' + (qd.company_name || qd.ticker) + ' - ' + (qd.signal || 'N/A')
          + ' | Score: ' + (qd.score != null ? qd.score.toFixed(1) : '--')
          + ' | CAGR: ' + (qd.cagr != null ? (qd.cagr >= 0 ? '+' : '') + qd.cagr.toFixed(1) + '%' : '--')
          + ' | Sharpe: ' + (qd.sharpe != null ? qd.sharpe.toFixed(2) : '--')
          + ' | MaxDD: ' + (qd.max_dd != null ? qd.max_dd.toFixed(1) + '%' : '--')
          + ' | ' + (qd.ref_date || '');
      } else {
        bar.className = 'db-quick-bar'; bar.textContent = '';
      }
    } catch(e) { /* DB quick view is best-effort */ }
  } else {
    document.getElementById('db-quick-bar').className = 'db-quick-bar';
  }

  try {
    if (isBatch) {
      showLoading(`Analyzing ${tickers.length} tickers...`);
      const resp = await fetch('/api/ticker/batch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ tickers: tickers.join(','), years, market }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || 'Server error');
      batchData = data.results.filter(r => !r.error);
      if (batchData.length === 0) throw new Error('No valid results');
      renderBatch(batchData);
    } else {
      // Determine source: URL param for first load, then "live" for re-runs
      const urlSource = window._analysisSource || 'live';
      window._analysisSource = 'live'; // Reset after first use
      const loadingMsg = urlSource === 'db' ? `Loading ${tickers[0]} from DB...`
                       : urlSource === 'auto' ? `Loading ${tickers[0]}...`
                       : `Downloading ${tickers[0]}...`;
      showLoading(loadingMsg);
      const resp = await fetch('/api/ticker/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ticker: tickers[0], years, market, source: urlSource }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || 'Server error');
      currentData = data;
      renderSingle(data);
    }
  } catch (e) {
    showError(e.message);
  } finally {
    hideLoading();
    document.getElementById('run-btn').disabled = false;
  }
}

// ── Format helpers ───────────────────────────────────────────────────
const fmt = (v, d=1) => v == null ? '--' : v.toFixed(d);
const fmtPct = (v, d=1) => v == null ? '--' : (v >= 0 ? '+' : '') + v.toFixed(d) + '%';
const fmtDollar = (v) => {
  if (v == null) return '--';
  const m = getMarket();
  if (m === 'KR') return '₩' + Math.round(v).toLocaleString();
  if (m === 'TW') return 'NT$' + Math.round(v).toLocaleString();
  return '$' + v.toLocaleString('en-US', {maximumFractionDigits: 0});
};
const fmtPrice = (v) => {
  if (v == null) return '--';
  const m = getMarket();
  if (m === 'KR') return '₩' + Math.round(v).toLocaleString();
  if (m === 'TW') return 'NT$' + Number(v).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2});
  return '$' + v.toFixed(2);
};
const cls = (v) => v == null ? '' : v >= 0 ? 'pos' : 'neg';

// ── SINGLE TICKER RENDER ─────────────────────────────────────────────
function renderSingle(d) {
  const isDbSource = d.source === 'db';

  // Signal banner
  const banner = document.getElementById('signal-banner');
  banner.style.display = 'block';
  const sigType = d.signal.includes('BUY') ? 'buy' : d.signal.includes('SELL') ? 'sell' : 'hold';
  banner.className = 'signal-banner ' + sigType;
  document.getElementById('signal-company').textContent = d.company_name || d.ticker;
  document.getElementById('signal-label').textContent = d.signal;

  // Timestamp: data date + analysis run time
  const now = new Date();
  const runTime = now.getFullYear() + '-' + String(now.getMonth()+1).padStart(2,'0') + '-'
    + String(now.getDate()).padStart(2,'0') + ' '
    + String(now.getHours()).padStart(2,'0') + ':' + String(now.getMinutes()).padStart(2,'0');

  let metaStr = `${d.ticker}  ${fmtPrice(d.close)}  |  Data: ${d.last_date}`;
  if (isDbSource) {
    metaStr += `  |  Source: DB`;
  } else {
    metaStr += `  |  Run: ${runTime}`;
  }
  metaStr += `  |  Best: ${d.best.label || d.best.name || '--'}`;
  if (d.signal_duration) {
    metaStr += `  |  Signal duration: ${d.signal_duration.current_signal_days || 0} days`;
  }
  document.getElementById('signal-meta').textContent = metaStr;

  // Cards
  renderCards(d);

  // Indicator analysis
  renderIndicatorAnalysis(d.indicator_snapshot || {}, d);

  // Strategy table
  renderStrategyTable(d);

  // Make visible before rendering charts so Plotly can measure container width
  document.getElementById('single-view').classList.remove('hidden');

  if (isDbSource) {
    // DB mode: render cards/stats from cached daily snapshot instantly,
    // and kick off a background live backtest to populate the chart area.
    // The chart-area shows a spinner + status text until the live response
    // arrives (~15-30s) and renderChartTabs replaces the placeholder.
    const chartArea = document.getElementById('chart-area');
    if (chartArea) {
      chartArea.innerHTML = '<div class="chart-loading">'
        + '<div class="spinner"></div>'
        + '<p class="msg">Loading charts\u2026 (~20s)</p>'
        + '<p class="sub">Strategy results above are from the cached daily snapshot. Charts require a live backtest (equity curves + indicator time-series).</p>'
        + '</div>';
    }
    // Trade log from DB renders immediately so the page still feels populated.
    // It will be re-rendered with live trades when loadChartsLive() returns.
    if (d.best && d.best.trades && d.best.trades.length) {
      renderTradeLog(d.best);
    }
    // Snapshot the inputs at the moment we kick off the lazy-load. If the
    // user changes ticker mid-flight, _chartLoadToken bumps in runAnalysis()
    // and the in-flight response gets dropped on arrival.
    const _t = _chartLoadToken;
    const _ticker = (document.getElementById('ticker').value || '').trim().toUpperCase();
    const _years = parseFloat(document.getElementById('years').value) || 5;
    const _market = getMarket();
    if (_ticker) {
      loadChartsLive(_ticker, _years, _market, _t);
    }
  } else {
    // Live mode: render charts as normal
    selectedStrategyIdx = 0;
    renderChartTabs(d);
    renderTradeLog(d.results[selectedStrategyIdx]);
  }

  // Strategy explanations
  renderStrategyExplanations();
}

const TREND_LABELS = {uptrend:'\ucd94\uc138 \uc720\uc9c0', short_break:'\ub2e8\uae30 \uc774\ud0c8', rebound:'\ubc18\ub4f1 \uc2dc\ub3c4', weak:'\ucd94\uc138 \uc57d\ud654 \u00b7 \uac80\ud1a0'};
function trendText(t) {
  if (!t || !t.state) return '--';
  return (TREND_LABELS[t.state] || t.state) + (t.state_sessions != null ? ' (' + t.state_sessions + '\uc77c)' : '')
    + ' \u00b7 120\uc77c\uc120 ' + (t.above120 ? '\uc704' : '\uc544\ub798')
    + (t.dist120 != null ? ' ' + (t.dist120 >= 0 ? '+' : '') + (t.dist120 * 100).toFixed(1) + '%' : '')
    + ' \u00b7 20/120 ' + (t.align === 'up' ? '\uc815\ubc30\uc5f4' : '\uc5ed\ubc30\uc5f4');
}
function renderCards(d) {
  const area = document.getElementById('cards-area');
  const b = d.best;
  const snap = d.indicator_snapshot || {};
  const dur = d.signal_duration || {};

  area.innerHTML = `
    <div class="card">
      <h3>Best Strategy</h3>
      <div class="metric"><span class="label">Strategy</span><span class="value">${b.label}</span></div>
      <div class="metric"><span class="label">CAGR</span><span class="value ${cls(b.cagr)}">${fmtPct(b.cagr)}</span></div>
      <div class="metric"><span class="label">Sharpe</span><span class="value">${fmt(b.sharpe, 2)}</span></div>
      <div class="metric"><span class="label">Sortino</span><span class="value">${fmt(b.sortino, 2)}</span></div>
      <div class="metric"><span class="label">Max DD</span><span class="value neg">${fmtPct(b.max_dd)}</span></div>
      <div class="metric"><span class="label">Win Rate</span><span class="value">${fmt(b.win_rate)}%</span></div>
      <div class="metric"><span class="label">Trades</span><span class="value">${b.n_trades}</span></div>
      <div class="metric"><span class="label">Final Equity</span><span class="value">${fmtDollar(b.final_equity)}</span></div>
      <div class="metric"><span class="label">Score</span><span class="value">${fmt(b.score)}</span></div>
    </div>
    <div class="card">
      <h3>Indicator Snapshot</h3>
      <div class="metric"><span class="label">RSI(14)</span><span class="value">${fmt(snap.rsi)}</span></div>
      <div class="metric"><span class="label">ADX(14)</span><span class="value">${fmt(snap.adx)} (+DI ${fmt(snap.pdi)} / -DI ${fmt(snap.mdi)})</span></div>
      <div class="metric"><span class="label">MACD</span><span class="value">${snap.macd_direction || '--'}</span></div>
      <div class="metric"><span class="label" title="\ud45c\uc2dc \uc804\uc6a9, \ub9e4\ub3c4 \uc2e0\ud638 \uc544\ub2d8">\ucd94\uc138 (120\uc77c\uc120 \u00b7 20/120)</span><span class="value">${trendText(d.trend)}</span></div>
      <div class="metric"><span class="label">OBV</span><span class="value">${snap.obv_above_ema ? 'accumulation' : 'distribution'}</span></div>
      <div class="metric"><span class="label">Williams %R</span><span class="value">${fmt(snap.williams_r)}</span></div>
      <div class="metric"><span class="label">StochRSI K/D</span><span class="value">${fmt(snap.stochrsi_k)} / ${fmt(snap.stochrsi_d)}</span></div>
      <div class="metric"><span class="label">ROC(21)</span><span class="value ${cls(snap.roc21)}">${snap.roc21 != null ? snap.roc21.toFixed(2) + '%' : '--'}</span></div>
    </div>
    <div class="card">
      <h3>Signal Duration</h3>
      <div class="metric"><span class="label">Current Signal</span><span class="value">${dur.current_signal_type || '--'}</span></div>
      <div class="metric"><span class="label">Signal Duration</span><span class="value">${dur.current_signal_days != null ? dur.current_signal_days + ' days' : '--'}</span></div>
      <div class="metric"><span class="label">Avg Hold Period</span><span class="value">${dur.avg_hold_days != null ? Math.round(dur.avg_hold_days) + ' days' : '--'}</span></div>
      <div class="metric"><span class="label">Avg Time Out</span><span class="value">${dur.avg_out_days != null ? Math.round(dur.avg_out_days) + ' days' : '--'}</span></div>
      <div class="metric"><span class="label">Shortest Hold</span><span class="value">${dur.min_hold_days != null ? dur.min_hold_days + ' days' : '--'}</span></div>
      <div class="metric"><span class="label">Longest Hold</span><span class="value">${dur.max_hold_days != null ? dur.max_hold_days + ' days' : '--'}</span></div>
      <div class="metric"><span class="label">Buy & Hold CAGR</span><span class="value ${cls(d.bh.cagr)}">${fmtPct(d.bh.cagr)}</span></div>
      <div class="metric"><span class="label">Buy & Hold MaxDD</span><span class="value neg">${fmtPct(d.bh.max_dd)}</span></div>
    </div>`;
}

// ── Indicator Snapshot Analysis ──────────────────────────────────────
function renderIndicatorAnalysis(snap, data) {
  const el = document.getElementById('indicator-analysis');
  if (!snap || snap.rsi == null) { el.classList.add('hidden'); return; }
  el.classList.remove('hidden');

  const items = [];

  // RSI(14)
  const rsi = snap.rsi;
  let rsiI;
  if (rsi > 70) rsiI = `<b>Overbought</b> (${fmt(rsi)}). Potential pullback risk.`;
  else if (rsi >= 50) rsiI = `<b>Bullish zone</b> (${fmt(rsi)}). Buying momentum intact.`;
  else if (rsi >= 30) rsiI = `<b>Bearish zone</b> (${fmt(rsi)}). Selling pressure present.`;
  else rsiI = `<b>Oversold</b> (${fmt(rsi)}). Potential bounce setup.`;
  items.push({ name: 'RSI(14)', interp: rsiI });

  // ADX(14)
  const adx = snap.adx, pdi = snap.pdi, mdi = snap.mdi;
  const diDir = pdi > mdi ? 'bullish (+DI leads)' : 'bearish (-DI leads)';
  let adxI;
  if (adx > 40) adxI = `<b>Very strong trend</b> (${fmt(adx)}), ${diDir}.`;
  else if (adx >= 25) adxI = `<b>Strong trend</b> (${fmt(adx)}), ${diDir}.`;
  else adxI = `<b>Weak/no trend</b> (${fmt(adx)}). Price may be range-bound.`;
  items.push({ name: 'ADX(14)', interp: adxI });

  // MACD
  const macdDir = snap.macd_direction || '--';
  let macdI;
  if (macdDir.toLowerCase().includes('bullish'))
    macdI = `MACD is <b>above signal line</b>. Upward momentum confirmed.`;
  else
    macdI = `MACD is <b>below signal line</b>. Downward momentum present.`;
  items.push({ name: 'MACD', interp: macdI });

  // v3 trend (display only)
  if (data && data.trend && data.trend.state) {
    items.push({ name: '\ucd94\uc138', interp: trendText(data.trend) + ' \u2014 \ud45c\uc2dc \uc804\uc6a9\uc785\ub2c8\ub2e4. \uacbd\uace0 \ub4a4 \ucd94\uac00 \ud558\ub77d \ud655\ub960\uc740 \uae30\uc800\uc728\uacfc \ube44\uc2b7\ud588\uc2b5\ub2c8\ub2e4(G1 \uac80\uc99d).' });
  }
  // EMA State (legacy)
  const emaState = snap.ema_state || '--';
  const esL = emaState.toLowerCase();
  let emaI;
  if (esL.includes('aligned') && esL.includes('bullish'))
    emaI = `EMAs <b>fully aligned bullish</b> (20 > 50 > 200). Strong uptrend structure.`;
  else if (esL.includes('bearish'))
    emaI = `EMAs show <b>bearish alignment</b>. Downtrend structure.`;
  else
    emaI = `EMAs are <b>mixed</b>. Trend direction is transitioning.`;
  items.push({ name: 'EMA State', interp: emaI });

  // OBV
  const obvA = snap.obv_above_ema;
  items.push({ name: 'OBV', interp: obvA
    ? `OBV above EMA: <b>accumulation</b>. Volume supports price action.`
    : `OBV below EMA: <b>distribution</b>. Volume diverges from price.` });

  // Williams %R
  const wr = snap.williams_r;
  let wrI;
  if (wr > -20) wrI = `<b>Overbought</b> (${fmt(wr)}). May face selling pressure.`;
  else if (wr < -80) wrI = `<b>Oversold</b> (${fmt(wr)}). Potential reversal candidate.`;
  else wrI = `<b>Neutral</b> range (${fmt(wr)}). No extreme reading.`;
  items.push({ name: 'Williams %R', interp: wrI });

  // StochRSI K/D
  const sk = snap.stochrsi_k, sd = snap.stochrsi_d;
  let srI;
  if (sk > 80) srI = `<b>Overbought</b> (K ${fmt(sk)}). ${sk > sd ? 'K above D, still rising.' : 'K below D, turning down.'}`;
  else if (sk < 20) srI = `<b>Oversold</b> (K ${fmt(sk)}). ${sk > sd ? 'K crossing above D (bullish).' : 'K below D, still falling.'}`;
  else srI = `Neutral (K ${fmt(sk)}). ${sk > sd ? '<b>Bullish bias</b> (K > D).' : '<b>Bearish bias</b> (K < D).'}`;
  items.push({ name: 'StochRSI K/D', interp: srI });

  // ROC(21)
  const roc = snap.roc21;
  let rocI;
  if (roc == null) rocI = `Data not available.`;
  else if (roc > 20) rocI = `<b>Very strong momentum</b> (+${roc.toFixed(1)}%). Rapid price appreciation.`;
  else if (roc > 10) rocI = `<b>Strong momentum</b> (+${roc.toFixed(1)}%). Healthy upward pace.`;
  else if (roc > 0) rocI = `<b>Moderate positive</b> momentum (+${roc.toFixed(1)}%).`;
  else rocI = `<b>Negative momentum</b> (${roc.toFixed(1)}%). Price declining over 21 days.`;
  items.push({ name: 'ROC(21)', interp: rocI });

  // ── Overall Evaluation ──
  // Trend Direction: EMA ±1 + MACD ±1 + DI ±1 → score -3 to +3
  let ts = 0;
  if (esL.includes('aligned') && esL.includes('bullish')) ts++; else if (esL.includes('bearish')) ts--;
  if (macdDir.toLowerCase().includes('bullish')) ts++; else if (macdDir.toLowerCase().includes('bearish')) ts--;
  if (pdi > mdi) ts++; else if (mdi > pdi) ts--;

  let trendDir, trendDot;
  if (ts >= 3) { trendDir = 'Strongly Bullish'; trendDot = '\ud83d\udfe2'; }
  else if (ts >= 1) { trendDir = 'Bullish'; trendDot = '\ud83d\udfe2'; }
  else if (ts === 0) { trendDir = 'Neutral'; trendDot = '\ud83d\udfe1'; }
  else if (ts >= -2) { trendDir = 'Bearish'; trendDot = '\ud83d\udd34'; }
  else { trendDir = 'Strongly Bearish'; trendDot = '\ud83d\udd34'; }

  // Trend Strength: ADX
  let strength, sDot;
  if (adx > 40) { strength = 'Very Strong'; sDot = '\ud83d\udfe2'; }
  else if (adx >= 25) { strength = 'Strong'; sDot = '\ud83d\udfe2'; }
  else if (adx >= 15) { strength = 'Weak'; sDot = '\ud83d\udfe1'; }
  else { strength = 'None'; sDot = '\ud83d\udd34'; }

  // Momentum: RSI ±1 + ROC ±1
  let ms = 0;
  if (rsi > 60) ms++; else if (rsi < 40) ms--;
  if (roc != null) { if (Math.abs(roc) > 15) ms++; else if (Math.abs(roc) < 5) ms--; }
  let mom, mDot;
  if (ms >= 2) { mom = 'High'; mDot = '\ud83d\udfe2'; }
  else if (ms >= 0) { mom = 'Moderate'; mDot = '\ud83d\udfe1'; }
  else { mom = 'Low'; mDot = '\ud83d\udd34'; }

  // Volume Support
  const volLabel = obvA ? 'Accumulation' : 'Distribution';
  const vDot = obvA ? '\ud83d\udfe2' : '\ud83d\udd34';

  // Overbought Risk
  let obr = 0;
  if (rsi > 70) obr++;
  if (wr > -20) obr++;
  if (sk > 80) obr++;
  let obLabel, obDot;
  if (obr >= 2) { obLabel = 'High'; obDot = '\ud83d\udd34'; }
  else if (obr === 1) { obLabel = 'Moderate'; obDot = '\ud83d\udfe1'; }
  else { obLabel = 'Low'; obDot = '\ud83d\udfe2'; }

  // ── Summary ──
  let summary = '';
  if (ts >= 1 && adx >= 25 && obvA)
    summary = `Indicators point to an <b>active uptrend</b> with directional conviction and volume confirmation.`;
  else if (ts >= 1 && adx < 25)
    summary = `Readings lean <b>bullish</b> but trend strength is weak; price may be range-bound.`;
  else if (ts <= -1 && adx >= 25)
    summary = `Indicators show a <b>confirmed downtrend</b> with meaningful directional strength.`;
  else if (ts <= -1 && adx < 25)
    summary = `Bearish bias present but <b>trend is not well-established</b>; caution warranted.`;
  else
    summary = `Indicators are <b>mixed/neutral</b> with no dominant signal. Wait for clearer alignment.`;
  if (obr >= 2)
    summary += ` <b>Elevated overbought risk</b> across multiple oscillators.`;

  el.innerHTML = `
    <h3>Indicator Snapshot Analysis</h3>
    <div class="ia-section-label">Individual Indicators</div>
    <div class="ia-indicators">
      ${items.map(it => `<div class="ia-item"><div class="ia-name">${it.name}</div><div class="ia-interp">${it.interp}</div></div>`).join('')}
    </div>
    <div class="ia-section-label">Overall Evaluation</div>
    <table class="ia-eval-table">
      <tr><td>Trend Direction</td><td>${trendDot} ${trendDir}</td></tr>
      <tr><td>Trend Strength</td><td>${sDot} ${strength}</td></tr>
      <tr><td>Momentum</td><td>${mDot} ${mom}</td></tr>
      <tr><td>Volume Support</td><td>${vDot} ${volLabel}</td></tr>
      <tr><td>Overbought Risk</td><td>${obDot} ${obLabel}</td></tr>
    </table>
    <div class="ia-section-label">Summary</div>
    <div class="ia-summary">${summary}</div>`;
}

// ── Strategy Explanations ────────────────────────────────────────────
const STRATEGY_INFO = [
  { id: 'S1', label: 'S1 EMA Cross+ADX', fullName: 'Adaptive EMA Cross + ADX Gate',
    family: 'trend', familyLabel: 'Trend-Following',
    desc: 'This strategy uses exponential moving average (EMA) crossovers to identify trend changes, confirmed by the Average Directional Index (ADX) to ensure the trend has real strength. It only buys in established uptrends (above the 200-day EMA) and avoids entries when RSI signals overbought conditions. The ADX gate filters out false crossovers during sideways markets.',
    buy: ['EMA(20) crosses above EMA(50)', 'ADX(14) > 25 (strong trend confirmation)', 'Close > EMA(200) (long-term uptrend filter)', 'RSI(14) < 65 (not overbought)'],
    sell: ['EMA(20) crosses below EMA(50)', 'ADX(14) < 18 (trend weakening)', 'RSI(14) > 78 (strong overbought)'] },
  { id: 'S2', label: 'S2 Dual Momentum', fullName: 'Dual Momentum (Absolute + Relative Acceleration)',
    family: 'trend', familyLabel: 'Trend-Following',
    desc: 'Based on Jegadeesh & Titman\'s momentum research, this strategy combines absolute momentum (is the stock going up over 12 months?) with relative acceleration (is short-term momentum accelerating faster than medium-term?). It enters when both conditions align and the long-term trend is intact. This dual filter reduces whipsaw trades during choppy markets.',
    buy: ['12-month ROC > 0 (positive absolute momentum)', 'ROC(63) > ROC(21) (accelerating momentum)', 'Close > EMA(200) (uptrend filter)', 'RSI(14) < 65'],
    sell: ['12-month ROC < 0 (momentum turns negative)', 'EMA(50) < EMA(200) (death cross)', 'RSI(14) > 78'] },
  { id: 'S3', label: 'S3 EMA Stack+Volume', fullName: 'EMA Stack + Volume Surge',
    family: 'trend', familyLabel: 'Trend-Following',
    desc: 'This strategy requires the most stringent trend confirmation: all three EMAs must be perfectly stacked (20 > 50 > 200) indicating a strong established uptrend. It then waits for price to pull back to and bounce off the 20-day EMA with above-average volume, confirming institutional participation. The volume filter (1.2\u00d7 average) helps avoid low-conviction bounces.',
    buy: ['EMA(20) > EMA(50) > EMA(200) (full bullish stack)', 'Close crosses above EMA(20)', 'Volume \u2265 1.2\u00d7 20-day average', 'RSI(14) between 38\u201365'],
    sell: ['EMA(20) < EMA(50) (stack breaks)', 'RSI(14) > 78'] },
  { id: 'S4', label: 'S4 RSI+Bollinger Oversold', fullName: 'RSI + Bollinger Double Oversold',
    family: 'meanrev', familyLabel: 'Mean-Reversion',
    desc: 'A mean-reversion strategy that buys when a stock is doubly oversold: price has fallen below the lower Bollinger Band (statistically extreme) AND RSI confirms deep oversold conditions below 35. The EMA(200) uptrend filter ensures it only buys dips in stocks that are still in a long-term uptrend, avoiding value traps. It sells when price reaches the upper Bollinger Band with RSI confirmation.',
    buy: ['Close < Bollinger Lower Band (2\u03c3 below mean)', 'RSI(14) < 35 (deep oversold)', 'Close > EMA(200) (uptrend filter)'],
    sell: ['Close > Bollinger Upper Band AND RSI(14) > 65', 'RSI(14) > 78'] },
  { id: 'S5', label: 'S5 WillR+StochRSI', fullName: 'Williams %R + StochRSI Double Confirmation',
    family: 'meanrev', familyLabel: 'Mean-Reversion',
    desc: 'Uses two independent momentum oscillators for double confirmation of oversold bounces. Williams %R must bounce above -80 (exiting oversold) while StochRSI K crosses above D in the low zone (below 25). The ADX filter (>15) ensures there is at least some directional movement, and the EMA(200) filter keeps entries in uptrending stocks only.',
    buy: ['Williams %R bounces above -80 (from oversold)', 'StochRSI K crosses above D while K < 25', 'Close > EMA(200)', 'ADX(14) > 15'],
    sell: ['Williams %R > -20 AND RSI(14) > 65 (overbought)', 'StochRSI K crosses below D while K > 80'] },
  { id: 'S6', label: 'S6 Deep Pull+Diverg', fullName: 'Deep Pullback + RSI Bullish Divergence',
    family: 'meanrev', familyLabel: 'Mean-Reversion',
    desc: 'Targets deep pullbacks of 8\u201330% below the 200-day EMA in stocks that are still in a medium-term uptrend (EMA50 > EMA200). The key filter is RSI bullish divergence: price makes a lower low but RSI makes a higher low over 5 bars, signaling that selling pressure is weakening. This divergence pattern often precedes strong reversals.',
    buy: ['Price 8\u201330% below EMA(200) (deep pullback)', 'RSI(14) rising over 5 bars while price falling (bullish divergence)', 'EMA(50) > EMA(200) (medium-term uptrend intact)'],
    sell: ['Close > EMA(200) \u00d7 1.10 (10% above mean)', 'RSI(14) > 78', 'EMA(50) < EMA(200) (trend breaks)'] },
  { id: 'S7', label: 'S7 OBV+MACD', fullName: 'OBV Accumulation + MACD Crossover',
    family: 'volume', familyLabel: 'Volume-Confirmed',
    desc: 'Combines On-Balance Volume (OBV) analysis with MACD momentum. OBV must be above its 20-day EMA AND at a 20-bar maximum, indicating strong institutional accumulation. The MACD bullish crossover then confirms that price momentum is turning up. This dual volume + momentum confirmation helps identify stocks where "smart money" is actively buying.',
    buy: ['OBV > OBV EMA(20) (accumulation phase)', 'OBV \u2265 20-bar maximum (peak accumulation)', 'MACD crosses above Signal Line', 'Close > EMA(200)', 'RSI(14) < 65'],
    sell: ['OBV < OBV EMA(20) AND MACD crosses below Signal', 'RSI(14) > 78'] },
  { id: 'S8', label: 'S8 Vol Breakout+Trend', fullName: 'Volume Breakout + Trend Alignment',
    family: 'volume', familyLabel: 'Volume-Confirmed',
    desc: 'Detects breakouts with extraordinary volume conviction. Requires volume at least 2\u00d7 the 20-day average (indicating strong institutional activity) combined with a price breakout above the 20-bar high. The full EMA stack (20 > 50 > 200) must be aligned and RSI in a healthy range (45\u201370), avoiding chasing overbought breakouts. This is the most selective volume-based strategy.',
    buy: ['Volume \u2265 2.0\u00d7 20-day average (major surge)', 'Close > 20-bar price maximum (breakout)', 'EMA(20) > EMA(50) > EMA(200) (full stack)', 'RSI(14) between 45\u201370'],
    sell: ['Close < EMA(20) with Volume \u2265 1.5\u00d7 average', 'RSI(14) > 78'] },
  { id: 'S9', label: 'S9 Regime Switch', fullName: 'ADX Regime Switch (Trend \u2194 Mean-Reversion)',
    family: 'multi', familyLabel: 'Multi-Factor',
    desc: 'An adaptive strategy that detects the market regime using ADX and switches between two modes. In trending markets (ADX > 25), it uses trend-following rules (EMA crossovers + MACD). In range-bound markets (ADX < 20), it switches to mean-reversion rules (RSI + Bollinger oversold). This dual-mode approach adapts to changing market conditions rather than forcing one style.',
    buy: ['<b>Trending regime (ADX > 25):</b> EMA(20) > EMA(50), MACD > Signal, RSI < 65, Close > EMA(200)', '<b>Range regime (ADX < 20):</b> RSI(14) < 35, Close < Bollinger Lower, Close > EMA(200)'],
    sell: ['<b>Trending:</b> EMA(20) < EMA(50) or ADX < 18', '<b>Range:</b> RSI(14) > 68 or Close > Bollinger Upper', 'Universal: RSI > 78 or Close < EMA(200) \u00d7 0.92'] },
  { id: 'S10', label: 'S10 Four-Factor', fullName: 'Four-Factor Composite',
    family: 'multi', familyLabel: 'Multi-Factor',
    desc: 'An ensemble strategy requiring four independent factors to align simultaneously: MACD momentum (bullish), RSI positioning (neutral 35\u201360 zone, not overbought), price above Bollinger midline (above mean), and volume confirmation (\u22651.2\u00d7 average). This consensus approach generates fewer but higher-conviction signals by requiring agreement across momentum, mean-reversion, and volume dimensions.',
    buy: ['MACD > Signal Line (bullish momentum)', 'RSI(14) between 35\u201360 (neutral zone)', 'Close > Bollinger Mid Band (above mean)', 'Volume \u2265 1.2\u00d7 20-day average', 'Close > EMA(200)'],
    sell: ['MACD crosses below Signal AND RSI(14) > 65', 'RSI(14) > 78'] },
  { id: 'S11', label: 'S11 VolManaged Mom', fullName: 'Volatility-Managed Momentum Triple Filter',
    family: 'multi', familyLabel: 'Multi-Factor',
    desc: 'Based on Barroso & Santa-Clara\'s research showing that scaling momentum by inverse volatility improves returns. This strategy buys when 63-day momentum is positive, but only when realized volatility is calm (20-day vol < 1.5\u00d7 60-day vol) and volume is expanding (10-day vol EMA > 20-day vol EMA). It exits during volatility spikes (>2\u00d7), protecting against momentum crashes.',
    buy: ['ROC(63) > 0 (positive momentum)', 'Realized Vol(20) < 1.5\u00d7 Realized Vol(60) (calm conditions)', 'Volume EMA(10) > Volume EMA(20) (expanding volume)', 'Close > EMA(200)', 'RSI(14) < 65'],
    sell: ['ROC(63) < 0 (momentum reverses)', 'Realized Vol(20) > 2.0\u00d7 Realized Vol(60) (volatility spike)', 'RSI(14) > 78'] },
  { id: 'S12', label: 'S12 Acad Mom+VolScale', fullName: 'Academic Momentum + Volatility Scaling',
    family: 'multi', familyLabel: 'Multi-Factor',
    desc: 'Combines Jegadeesh & Titman\'s 12-month momentum anomaly with a volatility scaling mechanism. It only enters when 12-month momentum is positive AND the current volatility percentile rank is below the 50th percentile (historically low volatility). The 21-day ROC turning positive provides the short-term timing trigger. Exits during extreme volatility (90th percentile), avoiding momentum crash risk.',
    buy: ['12-month ROC > 0 (absolute momentum)', 'Realized Vol percentile < 50th (low vol environment)', 'ROC(21) turns positive (timing trigger)', 'Close > EMA(200)'],
    sell: ['12-month ROC < 0', 'Realized Vol percentile > 90th (extreme volatility)', 'RSI(14) > 78'] },
  { id: 'BH', label: 'Buy & Hold', fullName: 'Buy & Hold Benchmark',
    family: 'bench', familyLabel: 'Benchmark',
    desc: 'The passive benchmark: buy at the start of the backtest period and hold until the end. All strategies are compared against this baseline. A strategy that underperforms Buy & Hold on a risk-adjusted basis (Sharpe, Sortino) may not justify the added complexity and trading costs.',
    buy: ['Buy on the first trading day of the backtest period'],
    sell: ['Hold until the last trading day (no active selling)'] },
];

function renderStrategyExplanations() {
  const el = document.getElementById('strategy-explanations');
  el.classList.remove('hidden');
  el.innerHTML = `
    <h3>Strategy Explanations</h3>
    <div class="se-cards">
      ${STRATEGY_INFO.map(s => `
        <div class="se-card">
          <div class="se-card-header">
            <span class="se-name">${s.fullName}</span>
            <span class="se-family ${s.family}">${s.familyLabel}</span>
          </div>
          <div class="se-desc">${s.desc}</div>
          <div class="se-signals">
            <div class="se-signal-box buy">
              <div class="se-signal-label">Buy Signal</div>
              <ul>${s.buy.map(c => '<li>' + c + '</li>').join('')}</ul>
            </div>
            <div class="se-signal-box sell">
              <div class="se-signal-label">Sell Signal</div>
              <ul>${s.sell.map(c => '<li>' + c + '</li>').join('')}</ul>
            </div>
          </div>
        </div>`).join('')}
    </div>`;
}

function renderStrategyTable(d) {
  const cols = [
    { key: 'label', label: 'Strategy', align: 'left', fmt: v => v },
    { key: 'cagr', label: 'CAGR', fmt: fmtPct },
    { key: 'sharpe', label: 'Sharpe', fmt: v => fmt(v, 2) },
    { key: 'sortino', label: 'Sortino', fmt: v => fmt(v, 2) },
    { key: 'calmar', label: 'Calmar', fmt: v => fmt(v, 2) },
    { key: 'max_dd', label: 'Max DD', fmt: fmtPct },
    { key: 'win_rate', label: 'Win Rate', fmt: v => fmt(v) + '%' },
    { key: 'n_trades', label: 'Trades', fmt: v => v },
    { key: 'profit_factor', label: 'PF', fmt: v => v == null ? 'inf' : fmt(v, 2) },
    { key: 'score', label: 'Score', fmt: v => fmt(v) },
    { key: 'final_equity', label: 'Final ' + currencySymbol(), fmt: fmtDollar },
  ];

  const thead = document.getElementById('table-head');
  thead.innerHTML = cols.map((c, i) =>
    `<th data-col="${i}" onclick="sortTable(${i})">${c.label}</th>`).join('');

  const rows = [...d.results, d.bh];
  const tbody = document.getElementById('table-body');
  tbody.innerHTML = rows.map(r => {
    const isBest = r.label === d.best.label;
    const isBH = r.label === 'Buy & Hold';
    return `<tr class="${isBest ? 'best-row' : ''}">` +
      cols.map(c => {
        let v = r[c.key];
        if (isBH && ['win_rate','profit_factor','score'].includes(c.key)) v = null;
        const fmtVal = c.fmt(v);
        const colorCls = ['cagr','max_dd','sortino'].includes(c.key) ? cls(v) : '';
        return `<td class="${colorCls}">${fmtVal}</td>`;
      }).join('') + '</tr>';
  }).join('');
}

let sortDir = {};
function sortTable(colIdx) {
  const table = document.getElementById('strategy-table');
  const tbody = table.querySelector('tbody');
  const rows = Array.from(tbody.querySelectorAll('tr'));
  sortDir[colIdx] = !(sortDir[colIdx] || false);
  const dir = sortDir[colIdx] ? 1 : -1;
  rows.sort((a, b) => {
    // Strip all non-numeric characters (currency symbols $/₩/NT$, commas, %, +).
    // Keeps digits, decimal point, and minus sign so parseFloat works for
    // negative numbers and decimals.
    const aVal = a.cells[colIdx].textContent.trim().replace(/[^\d.\-]/g, '');
    const bVal = b.cells[colIdx].textContent.trim().replace(/[^\d.\-]/g, '');
    const aNum = parseFloat(aVal), bNum = parseFloat(bVal);
    const aSpecial = aVal === '--' || aVal === 'inf' || aVal === '' || isNaN(aNum);
    const bSpecial = bVal === '--' || bVal === 'inf' || bVal === '' || isNaN(bNum);
    if (aSpecial && bSpecial) return 0;
    if (aSpecial) return 1;
    if (bSpecial) return -1;
    return (aNum - bNum) * dir;
  });
  rows.forEach(r => tbody.appendChild(r));
  table.querySelectorAll('th').forEach((th, i) => {
    th.classList.remove('sort-asc', 'sort-desc');
    if (i === colIdx) th.classList.add(sortDir[colIdx] ? 'sort-asc' : 'sort-desc');
  });
}

// ── Chart Tabs ───────────────────────────────────────────────────────
const CHART_TABS = [
  { id: 'price_signals', label: 'Price + Signals' },
  { id: 'equity', label: 'Equity Curves' },
  { id: 'cagr', label: 'CAGR' },
  { id: 'risk', label: 'Risk-Return' },
  { id: 'scores', label: 'Scores' },
  { id: 'winrate', label: 'Win Rate' },
  { id: 'indicators', label: 'Indicators' },
  { id: 'best_drill', label: 'Best Drill-Down' },
];

function renderChartTabs(d) {
  const nav = document.getElementById('chart-tabs');
  nav.innerHTML = CHART_TABS.map(t =>
    `<button class="tab-btn ${t.id === currentTab ? 'active' : ''}"
       onclick="switchTab('${t.id}')">${t.label}</button>`).join('');

  // Populate strategy dropdown
  const dropdown = document.getElementById('strategy-dropdown');
  dropdown.innerHTML = d.results.map((r, i) =>
    `<option value="${i}">${r.label}${i === 0 ? ' ★' : ''}</option>`
  ).join('');
  dropdown.value = selectedStrategyIdx;
  updateStrategyDropdownVisibility();

  drawChart(currentTab, d);
}

function switchTab(tabId) {
  currentTab = tabId;
  document.querySelectorAll('#chart-tabs .tab-btn').forEach(b => b.classList.remove('active'));
  document.querySelector(`#chart-tabs .tab-btn[onclick*="${tabId}"]`).classList.add('active');
  updateStrategyDropdownVisibility();
  drawChart(tabId, currentData);
}

function updateStrategyDropdownVisibility() {
  const sel = document.getElementById('strategy-selector');
  if (currentTab === 'price_signals') {
    sel.classList.add('visible');
  } else {
    sel.classList.remove('visible');
  }
}

function onStrategyChange() {
  const dropdown = document.getElementById('strategy-dropdown');
  selectedStrategyIdx = parseInt(dropdown.value, 10);
  if (currentData) {
    drawPriceSignals(currentData, document.getElementById('chart-area'));
    renderTradeLog(currentData.results[selectedStrategyIdx]);
  }
}

function drawChart(tabId, d) {
  const el = document.getElementById('chart-area');
  const layout = structuredClone(PLOTLY_LAYOUT_BASE);

  if (tabId === 'equity') {
    const traces = d.results.map((r, i) => ({
      x: r.equity_dates, y: r.equity_values, name: r.label,
      line: { color: COLORS[i % COLORS.length], width: r.label === d.best.label ? 3 : 1.2 },
      opacity: r.label === d.best.label ? 1 : 0.5, type: 'scatter', mode: 'lines',
    }));
    traces.push({
      x: d.bh.equity_dates, y: d.bh.equity_values, name: 'Buy & Hold',
      line: { color: '#8b949e', dash: 'dash', width: 1.5 }, type: 'scatter', mode: 'lines',
    });
    layout.title = 'All Strategy Equity Curves';
    layout.yaxis.title = 'Portfolio Value (' + currencySymbol() + ')';
    layout.xaxis.rangebreaks = [{ bounds: ["sat", "mon"] }];
    layout.height = 500;
    plotlyRender(el, traces, layout, PLOTLY_CONFIG);

  } else if (tabId === 'cagr') {
    const labels = d.results.map(r => r.label).concat('Buy & Hold');
    const vals = d.results.map(r => r.cagr).concat(d.bh.cagr);
    const colors = d.results.map((r, i) => COLORS[i % COLORS.length]).concat('#8b949e');
    layout.title = 'CAGR Comparison';
    layout.xaxis.title = 'CAGR (%)';
    plotlyRender(el, [{
      y: labels, x: vals, type: 'bar', orientation: 'h',
      marker: { color: colors }, text: vals.map(v => (v >= 0 ? '+' : '') + v.toFixed(1) + '%'),
      textposition: 'outside', textfont: { size: 10 },
    }], { ...layout, yaxis: { automargin: true }, height: 500 }, PLOTLY_CONFIG);

  } else if (tabId === 'risk') {
    const traces = d.results.map((r, i) => ({
      x: [-r.max_dd], y: [r.sharpe], text: [r.label], name: r.label,
      mode: 'markers+text', textposition: 'top right', textfont: { size: 9 },
      marker: { color: COLORS[i % COLORS.length], size: 14 }, type: 'scatter',
    }));
    layout.title = 'Risk-Return Map'; layout.xaxis.title = 'Max DD (%) → closer to 0 is better';
    layout.yaxis.title = 'Sharpe Ratio'; layout.showlegend = false;
    layout.height = 500;
    plotlyRender(el, traces, layout, PLOTLY_CONFIG);

  } else if (tabId === 'scores') {
    const sorted = [...d.results].sort((a, b) => a.score - b.score);
    layout.title = 'Composite Score Ranking'; layout.xaxis.title = 'Score';
    plotlyRender(el, [{
      y: sorted.map(r => r.label), x: sorted.map(r => r.score), type: 'bar',
      orientation: 'h', marker: { color: sorted.map((r, i) => COLORS[i % COLORS.length]) },
      text: sorted.map(r => r.score != null ? r.score.toFixed(1) : '--'),
      textposition: 'outside', textfont: { size: 10 },
    }], { ...layout, yaxis: { automargin: true }, height: 500 }, PLOTLY_CONFIG);

  } else if (tabId === 'winrate') {
    const sorted = [...d.results].sort((a, b) => a.win_rate - b.win_rate);
    layout.title = 'Win Rate'; layout.xaxis.title = 'Win Rate (%)';
    plotlyRender(el, [{
      y: sorted.map(r => r.label), x: sorted.map(r => r.win_rate), type: 'bar',
      orientation: 'h', marker: { color: sorted.map((r, i) => COLORS[i % COLORS.length]) },
      text: sorted.map(r => r.win_rate != null ? r.win_rate.toFixed(1) + '%' : '--'),
      textposition: 'outside', textfont: { size: 10 },
    }], {
      ...layout, yaxis: { automargin: true }, height: 500,
      shapes: [{ type: 'line', x0: 50, x1: 50, y0: -0.5, y1: sorted.length - 0.5,
        line: { color: '#8b949e', dash: 'dash', width: 1 } }],
    }, PLOTLY_CONFIG);

  } else if (tabId === 'price_signals') {
    drawPriceSignals(d, el);

  } else if (tabId === 'indicators') {
    drawIndicatorChart(d, el);

  } else if (tabId === 'best_drill') {
    drawBestDrillDown(d, el);
  }
}

// ── Strategy → Indicator Panel Mapping ──
const STRATEGY_PANELS = {
  'EMA Cross':        ['adx_di', 'rsi'],
  'Dual Momentum':    ['roc', 'rsi'],
  'EMA Stack':        ['volume', 'rsi'],
  'Bollinger':        ['rsi'],
  'WillR':            ['williams_r', 'stochrsi', 'adx_di'],
  'Pullback':         ['rsi'],
  'OBV':              ['obv', 'macd'],
  'Volume Breakout':  ['volume', 'rsi'],
  'Regime Switch':    ['adx_di', 'macd', 'rsi'],
  'Four-Factor':      ['macd', 'rsi', 'volume'],
  'VolManaged':       ['roc', 'rvol', 'volume'],
  'Acad Mom':         ['roc', 'rvol_pct'],
};

// ── Indicator Panel Definitions ──
// Each returns { traces, yaxis, shapes } for a given yaxis name (e.g. 'y2')
function _panelTraces(ind, ya) {
  return {
    rsi: {
      traces: [
        { x: ind.dates, y: ind.rsi, name: 'RSI(14)', yaxis: ya, line: { color: '#d29922', width: 1 }, showlegend: false },
      ],
      yaxis: { title: 'RSI', range: [0, 100] },
      shapes: [
        { y0: 70, y1: 70, color: '#f85149' },
        { y0: 30, y1: 30, color: '#3fb950' },
      ],
    },
    macd: {
      traces: [
        { x: ind.dates, y: ind.macd, name: 'MACD', yaxis: ya, line: { color: '#58a6ff', width: 1 }, showlegend: false },
        { x: ind.dates, y: ind.macd_signal, name: 'Signal', yaxis: ya, line: { color: '#d29922', width: 1 }, showlegend: false },
        { x: ind.dates, y: ind.macd_hist, name: 'Hist', yaxis: ya, type: 'bar',
          marker: { color: ind.macd_hist.map(v => v >= 0 ? '#3fb950' : '#f85149'), opacity: 0.5 }, showlegend: false },
      ],
      yaxis: { title: 'MACD' },
      shapes: [],
    },
    adx_di: {
      traces: [
        { x: ind.dates, y: ind.adx, name: 'ADX', yaxis: ya, line: { color: '#e6edf3', width: 1.2 }, showlegend: false },
        { x: ind.dates, y: ind.pdi, name: '+DI', yaxis: ya, line: { color: '#3fb950', width: 0.8 }, showlegend: false },
        { x: ind.dates, y: ind.mdi, name: '-DI', yaxis: ya, line: { color: '#f85149', width: 0.8 }, showlegend: false },
      ],
      yaxis: { title: 'ADX / DI' },
      shapes: [{ y0: 25, y1: 25, color: '#d29922' }],
    },
    volume: {
      traces: [
        { x: ind.dates, y: ind.volume, name: 'Volume', yaxis: ya, type: 'bar',
          marker: { color: '#4682b4', opacity: 0.5 }, showlegend: false },
        { x: ind.dates, y: ind.volume_avg, name: 'Vol Avg', yaxis: ya, line: { color: '#d29922', width: 1 }, showlegend: false },
      ],
      yaxis: { title: 'Volume' },
      shapes: [],
    },
    obv: {
      traces: [
        { x: ind.dates, y: ind.obv, name: 'OBV', yaxis: ya, line: { color: '#58a6ff', width: 1 }, showlegend: false },
        { x: ind.dates, y: ind.obv_ema, name: 'OBV EMA', yaxis: ya, line: { color: '#d29922', width: 1 }, showlegend: false },
      ],
      yaxis: { title: 'OBV' },
      shapes: [],
    },
    williams_r: {
      traces: [
        { x: ind.dates, y: ind.williams_r, name: 'Williams %R', yaxis: ya, line: { color: '#bc8cff', width: 1 }, showlegend: false },
      ],
      yaxis: { title: 'Will %R', range: [-100, 0] },
      shapes: [
        { y0: -20, y1: -20, color: '#f85149' },
        { y0: -80, y1: -80, color: '#3fb950' },
      ],
    },
    stochrsi: {
      traces: [
        { x: ind.dates, y: ind.stochrsi_k, name: 'StochRSI K', yaxis: ya, line: { color: '#58a6ff', width: 1 }, showlegend: false },
        { x: ind.dates, y: ind.stochrsi_d, name: 'StochRSI D', yaxis: ya, line: { color: '#d29922', width: 1 }, showlegend: false },
      ],
      yaxis: { title: 'StochRSI', range: [0, 100] },
      shapes: [
        { y0: 80, y1: 80, color: '#f85149' },
        { y0: 20, y1: 20, color: '#3fb950' },
      ],
    },
    roc: {
      traces: [
        ...(ind.roc_12_1 ? [{ x: ind.dates, y: ind.roc_12_1, name: 'ROC 12/1', yaxis: ya, line: { color: '#58a6ff', width: 1.2 }, showlegend: false }] : []),
        ...(ind.roc21 ? [{ x: ind.dates, y: ind.roc21, name: 'ROC 21', yaxis: ya, line: { color: '#d29922', width: 0.9 }, showlegend: false }] : []),
        ...(ind.roc63 ? [{ x: ind.dates, y: ind.roc63, name: 'ROC 63', yaxis: ya, line: { color: '#bc8cff', width: 0.9 }, showlegend: false }] : []),
      ],
      yaxis: { title: 'ROC (%)' },
      shapes: [{ y0: 0, y1: 0, color: '#8b949e' }],
    },
    rvol: {
      traces: [
        ...(ind.rvol20 ? [{ x: ind.dates, y: ind.rvol20, name: 'RVol 20d', yaxis: ya, line: { color: '#58a6ff', width: 1 }, showlegend: false }] : []),
        ...(ind.rvol60 ? [{ x: ind.dates, y: ind.rvol60, name: 'RVol 60d', yaxis: ya, line: { color: '#d29922', width: 1 }, showlegend: false }] : []),
      ],
      yaxis: { title: 'Realized Vol' },
      shapes: [],
    },
    rvol_pct: {
      traces: [
        ...(ind.rvol_pct ? [{ x: ind.dates, y: ind.rvol_pct, name: 'RVol Percentile', yaxis: ya, line: { color: '#58a6ff', width: 1.2 }, showlegend: false }] : []),
      ],
      yaxis: { title: 'RVol Pctl (%)', range: [0, 100] },
      shapes: [
        { y0: 50, y1: 50, color: '#d29922' },
        { y0: 90, y1: 90, color: '#f85149' },
      ],
    },
  };
}

function _getPanelsForStrategy(label) {
  for (const [key, panels] of Object.entries(STRATEGY_PANELS)) {
    if (label.includes(key)) return panels;
  }
  return ['rsi'];  // fallback: always show RSI
}

function drawPriceSignals(d, el) {
  const ind = d.indicators;
  if (!ind || !ind.dates) { el.innerHTML = '<p style="padding:20px;color:#8b949e">No indicator data</p>'; return; }

  const strat = d.results[selectedStrategyIdx] || d.best;
  const trades = strat.trades || [];
  const buys = trades.filter(t => t.action === 'BUY');
  const sells = trades.filter(t => t.action.includes('SELL') && !t.action.includes('final'));

  // ── Resolve indicator panels for selected strategy ──
  const panelIds = _getPanelsForStrategy(strat.label);
  const nPanels = panelIds.length;

  // ── Compute domain allocations ──
  // Price panel gets top portion, indicator panels share the rest
  const gap = 0.02;
  const priceShare = nPanels > 0 ? 0.55 : 1.0;
  const indSpace = 1.0 - priceShare;
  const panelH = nPanels > 0 ? (indSpace - gap * nPanels) / nPanels : 0;
  const priceDomain = [1.0 - priceShare, 1.0];
  const panelDomains = [];
  for (let i = 0; i < nPanels; i++) {
    const top = priceDomain[0] - gap - i * (panelH + gap);
    panelDomains.push([top - panelH, top]);
  }

  // ── Price traces (on yaxis 'y') ──
  const traces = [];
  traces.push({
    x: ind.dates, y: ind.close, name: 'Close', xaxis: 'x', yaxis: 'y',
    line: { color: '#e6edf3', width: 2 }, type: 'scatter', mode: 'lines',
  });
  traces.push({ x: ind.dates, y: ind.ema20, name: 'EMA 20', xaxis: 'x', yaxis: 'y', line: { color: '#58a6ff', width: 0.9, dash: 'dot' }, type: 'scatter', mode: 'lines', opacity: 0.7 });
  traces.push({ x: ind.dates, y: ind.ema50, name: 'EMA 50', xaxis: 'x', yaxis: 'y', line: { color: '#d29922', width: 0.9, dash: 'dot' }, type: 'scatter', mode: 'lines', opacity: 0.7 });
  traces.push({ x: ind.dates, y: ind.ema200, name: 'EMA 200', xaxis: 'x', yaxis: 'y', line: { color: '#bc8cff', width: 0.9, dash: 'dot' }, type: 'scatter', mode: 'lines', opacity: 0.7 });

  // BUY markers
  if (buys.length) {
    traces.push({
      x: buys.map(t => t.date), y: buys.map(t => t.price), xaxis: 'x', yaxis: 'y',
      mode: 'markers+text', name: 'BUY',
      marker: { color: '#3fb950', size: 10, symbol: 'triangle-up', line: { color: '#fff', width: 1 } },
      text: buys.map(t => fmtPrice(t.price)),
      textposition: 'top center', textfont: { size: 8, color: '#3fb950' },
    });
  }
  // SELL markers
  if (sells.length) {
    traces.push({
      x: sells.map(t => t.date), y: sells.map(t => t.price), xaxis: 'x', yaxis: 'y',
      mode: 'markers+text', name: 'SELL',
      marker: { color: '#f85149', size: 10, symbol: 'triangle-down', line: { color: '#fff', width: 1 } },
      text: sells.map(t => fmtPrice(t.price)),
      textposition: 'bottom center', textfont: { size: 8, color: '#f85149' },
    });
  }

  // ── Shapes: shaded hold zones (green) and out zones (red) ──
  const shapes = [];
  const annotations = [];

  // Build paired BUY→SELL intervals
  const pairs = [];
  let bi = 0, si = 0;
  while (bi < buys.length && si < sells.length) {
    if (buys[bi].date <= sells[si].date) {
      pairs.push({ buyDate: buys[bi].date, sellDate: sells[si].date, buyPrice: buys[bi].price, sellPrice: sells[si].price });
      bi++; si++;
    } else {
      si++;
    }
  }

  // Check if currently in position (last trade is BUY, or SELL(final) means still holding)
  let inPosition = false;
  let lastBuyDate = null;
  if (trades.length) {
    const lastTrade = trades[trades.length - 1];
    if (lastTrade.action === 'BUY') {
      inPosition = true;
      lastBuyDate = lastTrade.date;
    } else if (lastTrade.action.includes('final')) {
      const lastBuy = buys[buys.length - 1];
      if (lastBuy) { inPosition = true; lastBuyDate = lastBuy.date; }
    }
  }

  // Green zones for holding periods
  pairs.forEach(p => {
    shapes.push({
      type: 'rect', xref: 'x', yref: 'paper',
      x0: p.buyDate, x1: p.sellDate, y0: 0, y1: 1,
      fillcolor: 'rgba(63,185,80,0.12)', line: { width: 0 },
      layer: 'below',
    });
  });

  // If currently in position, extend green zone to last date
  if (inPosition && lastBuyDate) {
    const lastDate = ind.dates[ind.dates.length - 1];
    shapes.push({
      type: 'rect', xref: 'x', yref: 'paper',
      x0: lastBuyDate, x1: lastDate, y0: 0, y1: 1,
      fillcolor: 'rgba(63,185,80,0.15)', line: { color: '#3fb950', width: 1.5, dash: 'dash' },
      layer: 'below',
    });
    annotations.push({
      x: lastDate, y: 1, xref: 'x', yref: 'y domain',
      text: 'HOLDING', showarrow: false,
      font: { color: '#3fb950', size: 11, family: 'var(--font-mono)' },
      xanchor: 'right', yanchor: 'bottom',
      bgcolor: 'rgba(63,185,80,0.15)', borderpad: 3,
    });
  }

  // Light red zones for out-of-market
  for (let i = 0; i < pairs.length; i++) {
    const outStart = pairs[i].sellDate;
    const outEnd = (i + 1 < pairs.length) ? pairs[i + 1].buyDate
                  : (inPosition && lastBuyDate) ? lastBuyDate
                  : null;
    if (outEnd && outStart < outEnd) {
      shapes.push({
        type: 'rect', xref: 'x', yref: 'paper',
        x0: outStart, x1: outEnd, y0: 0, y1: 1,
        fillcolor: 'rgba(248,81,73,0.05)', line: { width: 0 },
        layer: 'below',
      });
    }
  }
  if (pairs.length && ind.dates.length) {
    const firstBuyDate = pairs[0].buyDate;
    if (ind.dates[0] < firstBuyDate) {
      shapes.push({
        type: 'rect', xref: 'x', yref: 'paper',
        x0: ind.dates[0], x1: firstBuyDate, y0: 0, y1: 1,
        fillcolor: 'rgba(248,81,73,0.05)', line: { width: 0 },
        layer: 'below',
      });
    }
  }
  if (!inPosition && pairs.length && ind.dates.length) {
    const lastSellDate = pairs[pairs.length - 1].sellDate;
    const lastDate = ind.dates[ind.dates.length - 1];
    if (lastSellDate < lastDate) {
      shapes.push({
        type: 'rect', xref: 'x', yref: 'paper',
        x0: lastSellDate, x1: lastDate, y0: 0, y1: 1,
        fillcolor: 'rgba(248,81,73,0.05)', line: { width: 0 },
        layer: 'below',
      });
    }
  }

  // ── Build indicator panel traces + axes ──
  const allPanelDefs = _panelTraces(ind, '');  // we'll set yaxis per panel
  const layoutAxes = {};
  panelIds.forEach((pid, idx) => {
    const axNum = idx + 2;  // y2, y3, y4...
    const yaName = 'y' + axNum;
    const xaName = idx === nPanels - 1 ? 'x' : 'x' + axNum;  // last panel shares x for tick labels

    // Get panel definition and set correct yaxis
    const pdef = _panelTraces(ind, yaName)[pid];
    if (!pdef) return;

    // Add traces
    pdef.traces.forEach(t => {
      t.xaxis = xaName;
      traces.push(t);
    });

    // Y-axis config
    layoutAxes['yaxis' + axNum] = {
      gridcolor: '#21262d', title: { text: pdef.yaxis.title, font: { size: 10, color: '#8b949e' } },
      domain: panelDomains[idx], tickfont: { size: 9, color: '#8b949e' },
      ...(pdef.yaxis.range ? { range: pdef.yaxis.range } : {}),
    };

    // X-axis config (match main x-axis)
    if (xaName !== 'x') {
      layoutAxes['xaxis' + axNum] = {
        gridcolor: '#21262d', matches: 'x', showticklabels: false,
        rangebreaks: [{ bounds: ['sat', 'mon'] }],
      };
    }

    // Reference line shapes
    pdef.shapes.forEach(s => {
      shapes.push({
        type: 'line', xref: 'paper', yref: yaName,
        x0: 0, x1: 1, y0: s.y0, y1: s.y1,
        line: { color: s.color, dash: 'dash', width: 0.8 },
      });
    });
  });

  // ── Layout ──
  const layout = {
    ...structuredClone(PLOTLY_LAYOUT_BASE),
    margin: { t: 90, r: 20, b: 40, l: 60 },
    title: { text: `${d.ticker} — Price + Trading Signals (${strat.label})`, font: { size: 14, color: '#e6edf3' }, y: 0.99, x: 0.5, xanchor: 'center', pad: { t: 0 } },
    yaxis: {
      ...PLOTLY_LAYOUT_BASE.yaxis, title: 'Share Price (' + currencySymbol() + ')',
      gridcolor: '#21262d', zerolinecolor: '#30363d', domain: priceDomain,
    },
    xaxis: {
      ...PLOTLY_LAYOUT_BASE.xaxis,
      rangeslider: { visible: nPanels === 0, bgcolor: '#161b22', bordercolor: '#30363d', thickness: 0.12 },
      rangebreaks: [{ bounds: ["sat", "mon"] }],
    },
    ...layoutAxes,
    height: 700 + nPanels * 150,
    shapes: shapes,
    annotations: annotations,
    legend: { orientation: 'h', y: 1.02, x: 0.5, xanchor: 'center', font: { size: 10, color: '#8b949e' }, bgcolor: 'rgba(0,0,0,0)' },
  };

  plotlyRender(el, traces, layout, PLOTLY_CONFIG);
}

function drawIndicatorChart(d, el) {
  const ind = d.indicators;
  if (!ind || !ind.dates) { el.innerHTML = '<p style="padding:20px;color:#8b949e">No indicator data</p>'; return; }

  const traces = [];
  // Price + EMAs + Bollinger
  traces.push({ x: ind.dates, y: ind.close, name: 'Close', yaxis: 'y', line: { color: '#e6edf3', width: 1.2 } });
  traces.push({ x: ind.dates, y: ind.ema20, name: 'EMA 20', yaxis: 'y', line: { color: '#58a6ff', width: 0.8 } });
  traces.push({ x: ind.dates, y: ind.ema50, name: 'EMA 50', yaxis: 'y', line: { color: '#d29922', width: 0.8 } });
  traces.push({ x: ind.dates, y: ind.ema200, name: 'EMA 200', yaxis: 'y', line: { color: '#bc8cff', width: 0.8 } });
  traces.push({ x: ind.dates, y: ind.bb_upper, name: 'BB Upper', yaxis: 'y', line: { color: '#30363d', width: 0.5 }, showlegend: false });
  traces.push({ x: ind.dates, y: ind.bb_lower, name: 'BB Lower', yaxis: 'y', line: { color: '#30363d', width: 0.5 }, fill: 'tonexty', fillcolor: 'rgba(48,54,61,0.15)', showlegend: false });

  // MACD
  traces.push({ x: ind.dates, y: ind.macd, name: 'MACD', yaxis: 'y2', line: { color: '#58a6ff', width: 1 } });
  traces.push({ x: ind.dates, y: ind.macd_signal, name: 'Signal', yaxis: 'y2', line: { color: '#d29922', width: 1 } });
  traces.push({
    x: ind.dates, y: ind.macd_hist, name: 'Histogram', yaxis: 'y2', type: 'bar',
    marker: { color: ind.macd_hist.map(v => v >= 0 ? '#3fb950' : '#f85149'), opacity: 0.5 },
  });

  // RSI
  traces.push({ x: ind.dates, y: ind.rsi, name: 'RSI(14)', yaxis: 'y3', line: { color: '#d29922', width: 1 } });

  // ADX + DI
  traces.push({ x: ind.dates, y: ind.adx, name: 'ADX', yaxis: 'y4', line: { color: '#e6edf3', width: 1.2 } });
  traces.push({ x: ind.dates, y: ind.pdi, name: '+DI', yaxis: 'y4', line: { color: '#3fb950', width: 0.8 } });
  traces.push({ x: ind.dates, y: ind.mdi, name: '-DI', yaxis: 'y4', line: { color: '#f85149', width: 0.8 } });

  // Volume
  traces.push({
    x: ind.dates, y: ind.volume, name: 'Volume', yaxis: 'y5', type: 'bar',
    marker: { color: '#4682b4', opacity: 0.5 },
  });
  traces.push({ x: ind.dates, y: ind.volume_avg, name: 'Vol Avg', yaxis: 'y5', line: { color: '#d29922', width: 1 } });

  // OBV
  traces.push({ x: ind.dates, y: ind.obv, name: 'OBV', yaxis: 'y6', line: { color: '#58a6ff', width: 1 } });
  traces.push({ x: ind.dates, y: ind.obv_ema, name: 'OBV EMA', yaxis: 'y6', line: { color: '#d29922', width: 1 } });

  // Williams %R
  traces.push({ x: ind.dates, y: ind.williams_r, name: 'Williams %R', yaxis: 'y7', line: { color: '#bc8cff', width: 1 } });

  // StochRSI
  traces.push({ x: ind.dates, y: ind.stochrsi_k, name: 'StochRSI K', yaxis: 'y8', line: { color: '#58a6ff', width: 1 } });
  traces.push({ x: ind.dates, y: ind.stochrsi_d, name: 'StochRSI D', yaxis: 'y8', line: { color: '#d29922', width: 1 } });

  // Add buy/sell markers on price
  const best = d.best;
  if (best.trades && best.trades.length) {
    const buys = best.trades.filter(t => t.action === 'BUY');
    const sells = best.trades.filter(t => t.action.includes('SELL'));
    if (buys.length) {
      traces.push({
        x: buys.map(t => t.date), y: buys.map(t => t.price),
        mode: 'markers', name: 'BUY', yaxis: 'y',
        marker: { color: '#3fb950', size: 10, symbol: 'triangle-up' },
      });
    }
    if (sells.length) {
      traces.push({
        x: sells.map(t => t.date), y: sells.map(t => t.price),
        mode: 'markers', name: 'SELL', yaxis: 'y',
        marker: { color: '#f85149', size: 10, symbol: 'triangle-down' },
      });
    }
  }

  const layout = {
    ...structuredClone(PLOTLY_LAYOUT_BASE),
    height: 1200, title: `${d.ticker} — All Indicators + Trade Signals`,
    grid: { rows: 8, columns: 1, subplots: [['xy'],['xy2'],['xy3'],['xy4'],['xy5'],['xy6'],['xy7'],['xy8']], roworder: 'top to bottom' },
    xaxis: { gridcolor: '#21262d', linecolor: '#30363d', rangeslider: { visible: false }, rangebreaks: [{ bounds: ["sat", "mon"] }] },
    xaxis2: { gridcolor: '#21262d', matches: 'x', showticklabels: false },
    xaxis3: { gridcolor: '#21262d', matches: 'x', showticklabels: false },
    xaxis4: { gridcolor: '#21262d', matches: 'x', showticklabels: false },
    xaxis5: { gridcolor: '#21262d', matches: 'x', showticklabels: false },
    xaxis6: { gridcolor: '#21262d', matches: 'x', showticklabels: false },
    xaxis7: { gridcolor: '#21262d', matches: 'x', showticklabels: false },
    xaxis8: { gridcolor: '#21262d', matches: 'x' },
    yaxis:  { gridcolor: '#21262d', title: 'Price', domain: [0.82, 1] },
    yaxis2: { gridcolor: '#21262d', title: 'MACD', domain: [0.71, 0.81] },
    yaxis3: { gridcolor: '#21262d', title: 'RSI', domain: [0.60, 0.70], range: [0, 100] },
    yaxis4: { gridcolor: '#21262d', title: 'ADX/DI', domain: [0.49, 0.59] },
    yaxis5: { gridcolor: '#21262d', title: 'Volume', domain: [0.38, 0.48] },
    yaxis6: { gridcolor: '#21262d', title: 'OBV', domain: [0.26, 0.36] },
    yaxis7: { gridcolor: '#21262d', title: 'Will %R', domain: [0.14, 0.24], range: [-100, 0] },
    yaxis8: { gridcolor: '#21262d', title: 'StochRSI', domain: [0.0, 0.13], range: [0, 100] },
    showlegend: false,
    shapes: [
      // RSI lines
      { type: 'line', xref: 'paper', yref: 'y3', x0: 0, x1: 1, y0: 70, y1: 70, line: { color: '#f85149', dash: 'dash', width: 0.8 } },
      { type: 'line', xref: 'paper', yref: 'y3', x0: 0, x1: 1, y0: 30, y1: 30, line: { color: '#3fb950', dash: 'dash', width: 0.8 } },
      // ADX threshold
      { type: 'line', xref: 'paper', yref: 'y4', x0: 0, x1: 1, y0: 25, y1: 25, line: { color: '#d29922', dash: 'dash', width: 0.8 } },
      // Williams %R lines
      { type: 'line', xref: 'paper', yref: 'y7', x0: 0, x1: 1, y0: -20, y1: -20, line: { color: '#f85149', dash: 'dash', width: 0.8 } },
      { type: 'line', xref: 'paper', yref: 'y7', x0: 0, x1: 1, y0: -80, y1: -80, line: { color: '#3fb950', dash: 'dash', width: 0.8 } },
      // StochRSI lines
      { type: 'line', xref: 'paper', yref: 'y8', x0: 0, x1: 1, y0: 80, y1: 80, line: { color: '#f85149', dash: 'dash', width: 0.8 } },
      { type: 'line', xref: 'paper', yref: 'y8', x0: 0, x1: 1, y0: 20, y1: 20, line: { color: '#3fb950', dash: 'dash', width: 0.8 } },
    ],
  };
  plotlyRender(el, traces, layout, PLOTLY_CONFIG);
}

function drawBestDrillDown(d, el) {
  const b = d.best;
  const traces = [{
    x: b.equity_dates, y: b.equity_values, name: b.label,
    line: { color: '#58a6ff', width: 2 }, type: 'scatter', mode: 'lines', fill: 'tozeroy',
    fillcolor: 'rgba(88,166,255,0.08)',
  }];

  if (b.trades && b.trades.length) {
    const buys = b.trades.filter(t => t.action === 'BUY');
    const sells = b.trades.filter(t => t.action.includes('SELL'));
    // Map trade dates to equity values
    const eqMap = {};
    b.equity_dates.forEach((d, i) => eqMap[d] = b.equity_values[i]);
    if (buys.length) {
      traces.push({
        x: buys.map(t => t.date), y: buys.map(t => eqMap[t.date] || null),
        mode: 'markers', name: 'BUY',
        marker: { color: '#3fb950', size: 12, symbol: 'triangle-up', line: { color: 'white', width: 1 } },
      });
    }
    if (sells.length) {
      traces.push({
        x: sells.map(t => t.date), y: sells.map(t => eqMap[t.date] || null),
        mode: 'markers', name: 'SELL',
        marker: { color: '#f85149', size: 12, symbol: 'triangle-down', line: { color: 'white', width: 1 } },
      });
    }
  }

  const layout = { ...structuredClone(PLOTLY_LAYOUT_BASE),
    title: `${d.ticker} — ${b.label} Equity + Trades`,
    yaxis: { ...PLOTLY_LAYOUT_BASE.yaxis, title: 'Portfolio Value (' + currencySymbol() + ')' },
    height: 500,
  };
  layout.xaxis.rangebreaks = [{ bounds: ["sat", "mon"] }];
  plotlyRender(el, traces, layout, PLOTLY_CONFIG);
}

function renderTradeLog(best) {
  document.getElementById('trade-log-label').textContent = best.label;
  const tbody = document.getElementById('trade-body');
  if (!best.trades || !best.trades.length) {
    tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:#8b949e">No trades</td></tr>';
    return;
  }
  tbody.innerHTML = best.trades.map(t => {
    const isBuy = t.action === 'BUY';
    const pnl = t.pnl != null ? fmtDollar(t.pnl) : '--';
    const pnlCls = t.pnl != null ? (t.pnl >= 0 ? 'pos' : 'neg') : '';
    return `<tr>
      <td>${t.date}</td>
      <td class="${isBuy ? 'pos' : 'neg'}">${t.action}</td>
      <td>${fmtPrice(t.price)}</td>
      <td>${t.shares}</td>
      <td class="${pnlCls}">${pnl}</td></tr>`;
  }).join('');
}

// ── BATCH RENDER ─────────────────────────────────────────────────────
function renderBatch(results) {
  // Signal cards grid
  const grid = document.getElementById('batch-grid');
  grid.innerHTML = results.map(r => {
    const sigType = r.signal.includes('BUY') ? 'buy' : r.signal.includes('SELL') ? 'sell' : 'hold';
    const badgeCls = sigType === 'buy' ? 'badge-buy' : sigType === 'sell' ? 'badge-sell' : 'badge-hold';
    const dur = r.signal_duration || {};
    return `<div class="batch-card" onclick="drillDown('${r.ticker}')">
      <div><span class="ticker-name">${r.ticker}</span>
        <span class="signal-badge ${badgeCls}">${r.signal}</span></div>
      <div style="margin-top:8px;font-family:var(--font-mono);font-size:12px;color:var(--fg2)">
        ${fmtPrice(r.close)}  |  Best: ${r.best.label}<br>
        CAGR: <span class="${cls(r.best.cagr)}">${fmtPct(r.best.cagr)}</span>  |
        Sharpe: ${fmt(r.best.sharpe, 2)}  |  MaxDD: <span class="neg">${fmtPct(r.best.max_dd)}</span><br>
        Signal: ${dur.current_signal_type || '--'} (${dur.current_signal_days || 0} days)  |
        Avg hold: ${dur.avg_hold_days != null ? Math.round(dur.avg_hold_days) : '--'} days
      </div>
    </div>`;
  }).join('');

  // Batch comparison table
  const cols = ['Ticker','Best Strategy','CAGR','Sharpe','Sortino','Max DD','Win Rate','Trades','Signal'];
  document.getElementById('batch-table-head').innerHTML = cols.map(c => `<th>${c}</th>`).join('');
  document.getElementById('batch-table-body').innerHTML = results.map(r => {
    const b = r.best;
    return `<tr>
      <td style="text-align:left;cursor:pointer;color:var(--accent)" onclick="drillDown('${r.ticker}')">${r.ticker}</td>
      <td style="text-align:left">${b.label}</td>
      <td class="${cls(b.cagr)}">${fmtPct(b.cagr)}</td>
      <td>${fmt(b.sharpe, 2)}</td><td>${fmt(b.sortino, 2)}</td>
      <td class="neg">${fmtPct(b.max_dd)}</td>
      <td>${fmt(b.win_rate)}%</td><td>${b.n_trades}</td>
      <td>${r.signal}</td></tr>`;
  }).join('');

  // Batch charts
  renderBatchChartTabs(results);
  document.getElementById('batch-view').classList.remove('hidden');
}

const BATCH_TABS = [
  { id: 'b_cagr', label: 'CAGR Comparison' },
  { id: 'b_equity', label: 'Equity Overlay' },
  { id: 'b_sharpe', label: 'Sharpe' },
  { id: 'b_dd', label: 'Max Drawdown' },
  { id: 'b_freq', label: 'Strategy Frequency' },
];
let currentBatchTab = 'b_cagr';

function renderBatchChartTabs(results) {
  const nav = document.getElementById('batch-chart-tabs');
  nav.innerHTML = BATCH_TABS.map(t =>
    `<button class="tab-btn ${t.id === currentBatchTab ? 'active' : ''}"
       onclick="switchBatchTab('${t.id}')">${t.label}</button>`).join('');
  drawBatchChart(currentBatchTab, results);
}

function switchBatchTab(tabId) {
  currentBatchTab = tabId;
  document.querySelectorAll('#batch-chart-tabs .tab-btn').forEach(b => b.classList.remove('active'));
  document.querySelector(`#batch-chart-tabs .tab-btn[onclick*="${tabId}"]`).classList.add('active');
  drawBatchChart(tabId, batchData);
}

function drawBatchChart(tabId, results) {
  const el = document.getElementById('batch-chart-area');
  const layout = structuredClone(PLOTLY_LAYOUT_BASE);

  if (tabId === 'b_cagr') {
    const tickers = results.map(r => r.ticker);
    layout.title = 'Best Strategy vs Buy & Hold CAGR';
    layout.barmode = 'group';
    plotlyRender(el, [
      { y: tickers, x: results.map(r => r.best.cagr), name: 'Best Strategy',
        type: 'bar', orientation: 'h', marker: { color: '#58a6ff' } },
      { y: tickers, x: results.map(r => r.bh.cagr), name: 'Buy & Hold',
        type: 'bar', orientation: 'h', marker: { color: '#8b949e' } },
    ], { ...layout, yaxis: { automargin: true }, height: Math.max(400, results.length * 60) }, PLOTLY_CONFIG);

  } else if (tabId === 'b_equity') {
    const traces = results.map((r, i) => {
      const vals = r.best.equity_values;
      const norm = vals.map(v => v / vals[0] * 100);
      return { x: r.best.equity_dates, y: norm, name: `${r.ticker} (${r.best.label})`,
        line: { color: COLORS[i % COLORS.length], width: 1.8 }, type: 'scatter', mode: 'lines' };
    });
    layout.title = 'Normalized Equity (100 = start)';
    layout.yaxis.title = 'Normalized Value';
    layout.xaxis.rangebreaks = [{ bounds: ["sat", "mon"] }];
    layout.shapes = [{ type: 'line', xref: 'paper', yref: 'y', x0: 0, x1: 1, y0: 100, y1: 100,
      line: { color: '#8b949e', dash: 'dash', width: 0.8 } }];
    plotlyRender(el, traces, layout, PLOTLY_CONFIG);

  } else if (tabId === 'b_sharpe') {
    layout.title = 'Sharpe Ratio'; layout.xaxis.title = 'Sharpe';
    plotlyRender(el, [{
      y: results.map(r => r.ticker), x: results.map(r => r.best.sharpe),
      type: 'bar', orientation: 'h',
      marker: { color: results.map((r, i) => COLORS[i % COLORS.length]) },
      text: results.map(r => r.best.sharpe.toFixed(2)), textposition: 'outside',
    }], { ...layout, yaxis: { automargin: true }, height: Math.max(400, results.length * 50) }, PLOTLY_CONFIG);

  } else if (tabId === 'b_dd') {
    layout.title = 'Max Drawdown'; layout.xaxis.title = 'Max DD (%)';
    plotlyRender(el, [{
      y: results.map(r => r.ticker), x: results.map(r => r.best.max_dd),
      type: 'bar', orientation: 'h',
      marker: { color: results.map((r, i) => COLORS[i % COLORS.length]) },
      text: results.map(r => r.best.max_dd.toFixed(1) + '%'), textposition: 'outside',
    }], {
      ...layout, yaxis: { automargin: true }, height: Math.max(400, results.length * 50),
      shapes: [{ type: 'line', xref: 'x', yref: 'paper', x0: -35, x1: -35, y0: 0, y1: 1,
        line: { color: '#f85149', dash: 'dash', width: 1 } }],
    }, PLOTLY_CONFIG);

  } else if (tabId === 'b_freq') {
    const freq = {};
    results.forEach(r => { freq[r.best.label] = (freq[r.best.label] || 0) + 1; });
    const sorted = Object.entries(freq).sort((a, b) => b[1] - a[1]);
    layout.title = 'Strategy Frequency (wins)'; layout.xaxis.title = '# Tickers';
    plotlyRender(el, [{
      y: sorted.map(s => s[0]), x: sorted.map(s => s[1]),
      type: 'bar', orientation: 'h',
      marker: { color: sorted.map((s, i) => COLORS[i % COLORS.length]) },
      text: sorted.map(s => s[1]), textposition: 'outside',
    }], { ...layout, yaxis: { automargin: true }, height: Math.max(300, sorted.length * 60) }, PLOTLY_CONFIG);
  }
}

function drillDown(ticker) {
  document.getElementById('ticker').value = ticker;
  runAnalysis();
}

// ── Market change handler ────────────────────────────────────────────
function onMarketChange() {
  const m = getMarket();
  localStorage.setItem('spMarket', m);
  const tickerEl = document.getElementById('ticker');
  if (m === 'KR') {
    tickerEl.placeholder = 'Ticker: 005930  or  005930, 000660';
    tickerEl.value = '005930';
  } else {
    tickerEl.placeholder = 'Ticker(s): NVDA  or  NVDA, MSFT, GOOGL';
    tickerEl.value = 'NVDA';
  }
  document.getElementById('suggest-dropdown').style.display = 'none';
}

// ── Auto-suggest for Korean tickers ─────────────────────────────────
function setupAutoSuggest() {
  const input = document.getElementById('ticker');
  const dropdown = document.getElementById('suggest-dropdown');

  input.addEventListener('input', function() {
    if (getMarket() !== 'KR') { dropdown.style.display = 'none'; return; }
    const val = this.value.trim().toUpperCase();
    if (!val) { dropdown.style.display = 'none'; return; }
    // Only suggest from single ticker (first token before comma/space)
    const token = val.split(/[,\s]/)[0];
    if (!token) { dropdown.style.display = 'none'; return; }
    const matches = KR_TICKERS.filter(t =>
      t.code.startsWith(token) || t.name.toUpperCase().includes(token)
    ).slice(0, 10);
    if (matches.length === 0) { dropdown.style.display = 'none'; return; }
    dropdown.innerHTML = matches.map(m =>
      '<div class="suggest-item" onmousedown="selectSuggestion(\'' + m.code + '\')">' + m.code + ' — ' + m.name + '</div>'
    ).join('');
    dropdown.style.display = 'block';
  });

  input.addEventListener('blur', function() {
    setTimeout(() => { dropdown.style.display = 'none'; }, 150);
  });
}

function selectSuggestion(code) {
  document.getElementById('ticker').value = code;
  document.getElementById('suggest-dropdown').style.display = 'none';
}

// Run on Enter key
document.getElementById('ticker').addEventListener('keydown', e => {
  if (e.key === 'Enter') {
    document.getElementById('suggest-dropdown').style.display = 'none';
    runAnalysis();
  }
});

// ── Init: URL params + localStorage ─────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  const params = new URLSearchParams(window.location.search);

  // Restore market from URL param or localStorage
  const urlMarket = params.get('market');
  const savedMarket = localStorage.getItem('spMarket');
  if (urlMarket) {
    document.getElementById('market').value = urlMarket.toUpperCase();
  } else if (savedMarket) {
    document.getElementById('market').value = savedMarket;
  }

  // Apply market defaults (without resetting ticker if URL provides one)
  const m = getMarket();
  if (m === 'KR') {
    document.getElementById('ticker').placeholder = 'Ticker: 005930  or  005930, 000660';
    if (!params.get('ticker')) document.getElementById('ticker').value = '005930';
  }

  setupAutoSuggest();

  // Auto-run if ?ticker= is in URL
  const ticker = params.get('ticker');
  const urlSource = params.get('source');
  if (urlSource) window._analysisSource = urlSource; // "db", "auto", or "live"
  if (ticker) {
    document.getElementById('ticker').value = ticker.toUpperCase();
    runAnalysis();
  }
});
</script>
</body>
</html>"""


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def index(path=""):
    return PAGE_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}

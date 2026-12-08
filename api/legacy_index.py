"""
legacy_index.py — GET /legacy
The pre-2026-12-08 Signals DB page: 12-strategy engine panels, Collect Now, collection
health. Moved here when / became the change timeline (TY 2026-12-08); display only.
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
    <title>Signal Pro — Legacy (12전략 · 운영)</title>
    <script src="https://cdn.plot.ly/plotly-2.35.0.min.js" defer></script>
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
        .toolbar {
            background: #161b22; border-bottom: 1px solid #2a3a5e;
            padding: 12px 24px; display: flex; align-items: center;
            justify-content: space-between; position: sticky; top: 0; z-index: 100;
        }
        .toolbar h1 { font-size: 18px; color: #58a6ff; font-weight: 700; letter-spacing: 1px; }
        .toolbar-right { display: flex; align-items: center; gap: 12px; }
        .btn {
            background: #238636; color: #fff; border: none; padding: 8px 16px;
            border-radius: 6px; font-size: 13px; font-weight: 600;
            cursor: pointer; transition: background 0.2s;
        }
        .btn:hover { background: #2ea043; }
        .btn:disabled { background: #21262d; color: #666; cursor: not-allowed; }
        .btn-outline {
            background: transparent; border: 1px solid #2a3a5e; color: #aaa;
            padding: 8px 16px; border-radius: 6px; font-size: 13px;
            font-weight: 600; cursor: pointer; text-decoration: none;
        }
        .btn-outline:hover { border-color: #58a6ff; color: #58a6ff; }
        .btn-sm { padding: 4px 10px; font-size: 11px; }
        .btn-active { background: #58a6ff; color: #fff; border-color: #58a6ff; }

        /* Filter bar */
        .filter-bar {
            background: #161b22; border-bottom: 1px solid #2a3a5e;
            padding: 10px 24px; display: flex; align-items: center; gap: 16px;
            flex-wrap: wrap;
        }
        .filter-bar label { color: #aaa; font-size: 12px; display: flex; align-items: center; gap: 6px; }
        .filter-bar input, .filter-bar select {
            background: #0d1117; border: 1px solid #2a3a5e; color: #e0e0e0;
            padding: 4px 8px; border-radius: 4px; font-size: 12px;
        }
        .filter-bar .flip-toggle {
            color: #e0e0e0; font-size: 12px; cursor: pointer;
            display: flex; align-items: center; gap: 6px;
            background: #1a2332; padding: 4px 10px; border-radius: 4px;
            border: 1px solid #2a3a5e;
        }
        .filter-bar .flip-toggle input { width: auto; margin: 0; cursor: pointer; }

        /* View tabs */
        .view-tabs {
            padding: 10px 24px 0; display: flex; gap: 0;
            border-bottom: 1px solid #2a3a5e;
        }
        .view-tab {
            padding: 8px 20px; cursor: pointer; color: #888;
            font-size: 13px; font-weight: 600; border-bottom: 2px solid transparent;
            transition: all 0.2s;
        }
        .view-tab:hover { color: #e0e0e0; }
        .view-tab.active { color: #58a6ff; border-bottom-color: #58a6ff; }

        /* Status bar */
        .status-bar {
            padding: 8px 24px; display: flex; align-items: center; gap: 16px;
            font-size: 12px; color: #666; border-bottom: 1px solid #1a2a44;
        }
        .status-dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
        .status-dot.idle { background: #666; }
        .status-dot.running { background: #f0883e; animation: pulse 1s infinite; }
        .status-dot.ok { background: #238636; }
        @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.4; } }

        /* Freshness indicators */
        .freshness { font-size: 12px; display: inline-flex; gap: 12px; align-items: center; flex-wrap: wrap; }
        .freshness-tag { padding: 2px 8px; border-radius: 4px; font-weight: 600; font-size: 11px; }
        .freshness-green { background: rgba(35,134,54,0.2); color: #3fb950; border: 1px solid #238636; }
        .freshness-yellow { background: rgba(240,136,62,0.15); color: #f0883e; border: 1px solid #f0883e; }
        .freshness-red { background: rgba(248,81,73,0.15); color: #f85149; border: 1px solid #f85149; }

        /* Content views */
        .view-content { padding: 16px 24px; display: none; }
        .view-content.active { display: block; }

        /* Table */
        .data-table { width: 100%; border-collapse: collapse; font-size: 12px; }
        .data-table th {
            background: #161b22; color: #8b949e; padding: 8px 10px;
            text-align: left; border-bottom: 1px solid #2a3a5e;
            cursor: pointer; white-space: nowrap; position: sticky; top: 0;
        }
        .data-table th:hover { color: var(--accent); }
        .data-table th.sort-asc::after { content: ' \2191'; color: var(--accent); font-size: 11px; }
        .data-table th.sort-desc::after { content: ' \2193'; color: var(--accent); font-size: 11px; }
        .data-table td { padding: 6px 10px; border-bottom: 1px solid #1a2a44; white-space: nowrap; }
        .data-table tr:hover { background: #161b22; }
        .signal-badge {
            font-weight: bold; padding: 2px 8px; border-radius: 4px;
            font-size: 11px; display: inline-block;
        }
        .signal-buy { color: var(--buy); border: 1px solid var(--buy); }
        .signal-sell { color: var(--sell); border: 1px solid var(--sell); }
        .score-cell { position: relative; min-width: 48px; }
        .score-bar { height: 3px; border-radius: 2px; margin-top: 3px; }

        /* Timeline grid */
        .timeline-container { overflow-x: auto; }
        .timeline-grid { border-collapse: collapse; font-size: 11px; }
        .timeline-grid th { background: #161b22; color: #8b949e; padding: 4px 6px; text-align: center; position: sticky; top: 0; }
        .timeline-grid td { padding: 2px; text-align: center; }
        .timeline-grid .ticker-cell { text-align: left; padding: 4px 8px; color: #aaa; white-space: nowrap; position: sticky; left: 0; background: #0d1117; z-index: 1; }
        .timeline-cell {
            width: 22px; height: 22px; border-radius: 3px; display: inline-block;
            margin: 1px;
        }
        .cell-buy { background: var(--buy); }
        .cell-sell { background: var(--sell); }
        .cell-empty { background: #21262d; }
        .cell-flip { box-shadow: 0 0 0 2px #f0883e; }

        /* Detail view */
        .detail-search { display: flex; gap: 12px; align-items: center; margin-bottom: 16px; }
        .detail-search input {
            background: #0d1117; border: 1px solid #2a3a5e; color: #e0e0e0;
            padding: 8px 14px; border-radius: 6px; font-size: 14px; width: 260px;
        }
        .detail-header {
            background: #161b22; border: 1px solid #2a3a5e; border-radius: 8px;
            padding: 16px 20px; margin-bottom: 16px; display: flex; gap: 24px;
            align-items: center; flex-wrap: wrap;
        }
        .detail-header .ticker-name { font-size: 22px; font-weight: 700; color: #58a6ff; }
        .detail-header .company { color: #888; font-size: 13px; }
        .detail-stat { text-align: center; }
        .detail-stat .val { font-size: 18px; font-weight: 700; }
        .detail-stat .lbl { font-size: 11px; color: #888; }
        #detail-chart { width: 100%; height: 400px; margin-bottom: 16px; }
        .detail-section-title { font-size: 14px; font-weight: 600; color: #8b949e; margin: 16px 0 8px; }

        /* Inline spinner */
        .spinner-inline {
            display: inline-block; width: 16px; height: 16px;
            border: 2px solid var(--border2); border-top-color: var(--accent);
            border-radius: 50%; animation: spin 0.7s linear infinite;
            vertical-align: middle; margin-right: 6px;
        }
        @keyframes spin { to { transform: rotate(360deg); } }

        /* Empty state */
        .empty-msg { text-align: center; padding: 80px 24px; color: #666; }
        .empty-msg h3 { color: #888; margin-bottom: 8px; }

        /* Autocomplete */
        .autocomplete-list {
            position: absolute; background: #161b22; border: 1px solid #2a3a5e;
            border-radius: 6px; max-height: 200px; overflow-y: auto; z-index: 200;
            display: none;
        }
        .autocomplete-list div {
            padding: 6px 12px; cursor: pointer; font-size: 13px;
        }
        .autocomplete-list div:hover { background: #21262d; }

        /* Row count */
        .row-count { color: #666; font-size: 12px; margin-bottom: 8px; }

        /* Progress bars */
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

        /* Health Dashboard Panel */
        .health-panel { background: #161b22; border-bottom: 1px solid #2a3a5e; padding: 8px 24px; }
        .health-panel-header {
            display: flex; justify-content: space-between; align-items: center;
            cursor: pointer; user-select: none;
        }
        .health-panel-header h3 {
            font-size: 13px; color: #8b949e; font-weight: 600;
            display: flex; align-items: center; gap: 8px; margin: 0;
        }
        .health-toggle { color: #666; font-size: 12px; transition: transform 0.2s; }
        .health-grid {
            display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 10px; margin-top: 10px;
        }
        .health-card {
            background: #0d1117; border: 1px solid #1a2a44; border-radius: 8px; padding: 10px;
        }
        .health-card .hc-title {
            font-size: 10px; color: #666; text-transform: uppercase;
            letter-spacing: 0.5px; margin-bottom: 4px;
        }
        .health-card .hc-value { font-size: 18px; font-weight: 700; }
        .health-card .hc-detail { font-size: 11px; color: #666; margin-top: 3px; }
        .health-ok { color: #238636; }
        .health-warn { color: #f0883e; }
        .health-err { color: var(--sell); }
        .cov-bar-bg { background: #21262d; border-radius: 4px; height: 5px; overflow: hidden; margin-top: 4px; }
        .cov-bar { height: 100%; border-radius: 4px; transition: width 0.5s; }
        .cov-bar.high { background: #238636; }
        .cov-bar.med { background: #f0883e; }
        .cov-bar.low { background: var(--sell); }
        /* Signal performance panel (signal-pro-program 2026-06-13) */
        .perf-panel { background: #0d1117; border-bottom: 1px solid #2a3a5e; padding: 12px 24px; }
        .perf-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
        .perf-head h3 { font-size: 13px; color: #8b949e; font-weight: 600; margin: 0; }
        .perf-head .perf-link { font-size: 12px; color: var(--accent); text-decoration: none; }
        .perf-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 10px; }
        .perf-card { background: #161b22; border: 1px solid #1a2a44; border-radius: 8px; padding: 10px 12px; }
        .perf-card .pc-mkt { font-size: 11px; color: #8b949e; }
        .perf-card .pc-val { font-size: 22px; font-weight: 700; }
        .perf-card .pc-base { font-size: 11px; color: #666; margin-left: 5px; font-weight: 400; }
        .perf-badge { display: inline-block; font-size: 10px; padding: 2px 8px; border-radius: 6px; margin-top: 5px; }
        .perf-badge.alpha { color: var(--buy); border: 1px solid var(--buy); }
        .perf-badge.beta { color: var(--warning); border: 1px solid var(--warning); }
        .regime-pill { font-size: 11px; padding: 3px 10px; border-radius: 6px; border: 1px solid var(--buy); color: var(--buy); }
        .regime-pill.bear { border-color: var(--warning); color: var(--warning); }
        .flag-badge { font-size: 10px; padding: 2px 7px; border-radius: 6px; border: 1px solid var(--warning); color: var(--warning); white-space: nowrap; }
        .conf-good { color: var(--buy); font-weight: 700; }
        .conf-mid { color: var(--warning); font-weight: 700; }
        .conf-low { color: var(--sell); font-weight: 700; }
        /* Per-row confidence breakdown (strategy + family) */
        .conf-cell { text-align: right; white-space: nowrap; }
        .conf-head { font-size: 14px; }
        .conf-sub { font-size: 10px; color: #8b949e; margin-top: 2px; line-height: 1.5; }
        .conf-sub .cf-k { color: #c9d1d9; font-weight: 600; }
        .conf-sub .cf-n { color: #666; }
        .conf-sub .sr-badge { font-size: 9px; padding: 0 5px; margin-left: 2px; }
        .badge-cooling { color: var(--warning); border: 1px solid var(--warning); }
        .perf-legend { padding: 8px 24px; background: #0d1117; border-bottom: 1px solid #2a3a5e; font-size: 11px; color: #8b949e; }
        .perf-legend b { color: #e6edf3; font-weight: 600; }
        /* Strategy reliability panel */
        .sr-panel { background: #0d1117; border-bottom: 1px solid #2a3a5e; padding: 8px 24px; }
        .sr-head { display: flex; justify-content: space-between; align-items: center; cursor: pointer; user-select: none; }
        .sr-head h3 { font-size: 13px; color: #8b949e; font-weight: 600; margin: 0; }
        .sr-mkt { font-size: 12px; color: #e6edf3; font-weight: 600; margin: 12px 0 4px; }
        .sr-note { font-size: 11px; color: #666; margin-bottom: 10px; }
        .sr-table { width: 100%; max-width: 640px; border-collapse: collapse; font-size: 12px; }
        .sr-table th { text-align: left; color: #666; font-weight: 400; padding: 4px 8px; border-bottom: 1px solid #21262d; }
        .sr-table td { padding: 4px 8px; }
        .sr-table tr.sr-fam td { border-top: 1px solid #21262d; color: #c9d1d9; }
        .sr-table tr.sr-strat td { color: #8b949e; }
        .sr-badge { font-size: 10px; padding: 1px 7px; border-radius: 5px; }
        .sr-strong { color: var(--buy); border: 1px solid var(--buy); }
        .sr-weak { color: var(--sell); border: 1px solid var(--sell); }
        .sr-neutral { color: #8b949e; border: 1px solid #30363d; }
        .sr-thin { color: #666; border: 1px solid #30363d; }
        /* Return matrix (specs 11) — median/mean index-relative α @5/10/20d.
           Number = alpha vs index (benchmark); colour = vs market-avg flip. */
        .ret-pp { color: var(--buy); font-weight: 700; }
        .ret-p  { color: var(--buy); }
        .ret-z  { color: #8b949e; }
        .ret-n  { color: var(--sell); }
        .ret-nn { color: var(--sell); font-weight: 700; }
        .ret-dim { opacity: 0.5; }
        .ret-chip { font-size: 10px; padding: 0 5px; margin-left: 4px; border-radius: 4px;
                    border: 1px solid #30363d; white-space: nowrap; }
        .ret-thinchip { font-size: 10px; padding: 0 5px; margin-left: 4px; border-radius: 4px;
                        border: 1px solid #30363d; color: #666; white-space: nowrap; }
        /* dedicated Return matrix view */
        .rm-wrap { padding: 4px 0 24px; }
        .rm-controls { display: flex; gap: 16px; align-items: center; margin: 4px 0 14px; font-size: 12px; color: #8b949e; }
        .rm-toggle { display: flex; gap: 0; border: 1px solid #30363d; border-radius: 6px; overflow: hidden; }
        .rm-toggle button { background: #0d1117; color: #8b949e; border: none; padding: 4px 12px; cursor: pointer; font-size: 12px; }
        .rm-toggle button.active { background: #1f6feb; color: #fff; }
        .rm-mkt { font-size: 13px; color: #e6edf3; font-weight: 700; margin: 18px 0 6px; }
        .rm-table { border-collapse: collapse; font-size: 12px; width: 100%; max-width: 920px; }
        .rm-table th { color: #666; font-weight: 400; padding: 5px 9px; border-bottom: 1px solid #21262d; text-align: right; white-space: nowrap; }
        .rm-table th.rm-lbl { text-align: left; }
        .rm-table td { padding: 5px 9px; text-align: right; white-space: nowrap; }
        .rm-table td.rm-lbl { text-align: left; color: #c9d1d9; }
        .rm-table tr.rm-fam td { border-top: 1px solid #21262d; font-weight: 600; color: #e6edf3; }
        .rm-table tr.rm-strat td.rm-lbl { color: #8b949e; padding-left: 22px; }
        .rm-table tr.rm-avg td { color: #8b949e; font-style: italic; border-bottom: 1px solid #30363d; }
        .rm-cell.ret-pp { background: rgba(63,185,80,0.26); }
        .rm-cell.ret-p  { background: rgba(63,185,80,0.13); }
        .rm-cell.ret-n  { background: rgba(248,81,73,0.13); }
        .rm-cell.ret-nn { background: rgba(248,81,73,0.26); }
        .rm-20d { opacity: 0.55; }
        .rm-sep { border-left: 1px solid #30363d; }
        .rm-grp { text-align: center; font-size: 10px; letter-spacing: 0.04em; color: #8b949e; font-weight: 600; padding-bottom: 2px; }
        .rm-note { font-size: 11px; color: #666; margin: 8px 0 0; max-width: 920px; line-height: 1.55; }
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
<div class="nav-bar"><a href="/" class="nav-link">Signals DB</a><a href="/legacy" class="nav-link active">Legacy</a><a href="/dashboard" class="nav-link">Dashboard</a><a href="/holdings" class="nav-link">Holdings</a><a href="/portfolio" class="nav-link">Model Portfolio</a><a href="/ticker" class="nav-link">Single Ticker</a></div>

<div class="toolbar">
    <h1>LEGACY · 12-STRATEGY &amp; OPS</h1>
    <span id="regime-pill" class="regime-pill" style="display:none;"></span>
    <div class="toolbar-right">
        <select id="collect-market" style="background:#21262d;color:#e0e0e0;border:1px solid #2a3a5e;padding:6px 10px;border-radius:6px;font-size:12px;">
            <option value="ALL">All Markets</option>
            <option value="US">US Only</option>
            <option value="KR">KR Only</option>
            <option value="TW">TW Only</option>
        </select>
        <button class="btn" id="collect-btn" onclick="startCollect()">Collect Now</button>
    </div>
</div>

<div class="status-bar" id="status-bar">
    <span class="status-dot idle" id="status-dot"></span>
    <span id="status-text">Loading...</span>
</div>

<div id="collect-progress" style="display:none;">
    <div style="padding:12px 24px; background:#161b22; border-bottom:1px solid #2a3a5e;">
        <div id="progress-markets"></div>
    </div>
</div>

<!-- Signal Performance Panel (forward signal quality — promoted above data health) -->
<div class="perf-panel" id="perf-panel" style="display:none;">
    <div class="perf-head">
        <h3>Signal performance <span style="color:#666;font-weight:400;">— trailing 90d, BUY hit vs index (10d)</span></h3>
        <a class="perf-link" id="perf-scorecard-link" href="#" target="_blank" rel="noopener">weekly scorecard &#8599;</a>
    </div>
    <div class="perf-grid" id="perf-grid"></div>
</div>
<div class="perf-legend" id="perf-legend" style="display:none;">
    <b>How to read:</b>
    <span class="conf-good">Confidence</span> = live forward hit-rate (trust this); big % is the per-flip composite, the two small lines are its <b>champion strategy</b> and <b>family</b> raw hit-rate · <span class="cf-n" style="font-size:10px;">n=samples/market total</span> · <span class="sr-badge sr-strong">strong</span>/<span class="sr-badge sr-weak">weak</span>/<span class="sr-badge sr-neutral">neutral</span> vs market avg, <span class="sr-badge sr-thin">thin</span> if n&lt;10 ·
    <span style="color:#666;">Fit</span> = in-sample backtest score (not predictive) ·
    <span style="color:var(--warning);">cooling</span> = SELL flip, momentum easing, not an exit ·
    <span style="color:var(--warning);">whipsaw</span> = recently reversed, deprioritize
</div>

<!-- Strategy reliability breakdown (specs 10) -->
<div class="sr-panel" id="sr-panel" style="display:none;">
    <div class="sr-head" onclick="toggleSR()">
        <h3>Strategy reliability <span style="color:#666;font-weight:400;">— confidence &amp; sample size by strategy / family</span></h3>
        <span class="health-toggle" id="sr-toggle">&#9660;</span>
    </div>
    <div id="sr-body" style="display:none;"></div>
</div>

<!-- Health Dashboard Panel -->
<div class="health-panel" id="health-panel">
    <div class="health-panel-header" onclick="toggleHealth()">
        <h3>
            <span class="status-dot idle" id="health-dot"></span>
            System Health
            <span id="health-summary" style="color:#666; font-weight:400;"></span>
        </h3>
        <span class="health-toggle" id="health-toggle">&#9660;</span>
    </div>
    <div class="health-grid" id="health-grid" style="display:none;">
        <div class="health-card">
            <div class="hc-title">Data Coverage (30d)</div>
            <div class="hc-value" id="hc-cov">--</div>
            <div id="hc-cov-bars"></div>
        </div>
        <div class="health-card">
            <div class="hc-title">Data Gaps (30d)</div>
            <div class="hc-value" id="hc-gaps">--</div>
            <div class="hc-detail" id="hc-gaps-d"></div>
        </div>
        <div class="health-card">
            <div class="hc-title">Failed Tickers (Today)</div>
            <div class="hc-value" id="hc-fail">--</div>
            <div class="hc-detail" id="hc-fail-d"></div>
        </div>
        <div class="health-card">
            <div class="hc-title">Lock Status</div>
            <div class="hc-value" id="hc-lock">--</div>
            <div class="hc-detail" id="hc-lock-d"></div>
        </div>
        <div class="health-card">
            <div class="hc-title">Last Audit</div>
            <div class="hc-value" id="hc-audit">--</div>
            <div class="hc-detail" id="hc-audit-d"></div>
        </div>
        <div class="health-card">
            <div class="hc-title">Collection Health (7d)</div>
            <div class="hc-value" id="hc-runs">--</div>
            <div class="hc-detail" id="hc-runs-d"></div>
        </div>
    </div>
</div>

<div class="filter-bar">
    <label>Market
        <select id="f-market" onchange="onMarketChange()">
            <option value="ALL">All</option>
            <option value="US">US</option>
            <option value="KR">KR</option>
            <option value="TW">TW</option>
        </select>
    </label>
    <label>Date
        <select id="f-date" onchange="onDateChange()"></select>
    </label>
    <label>or enter date:
        <input type="date" id="f-date-manual" onchange="onManualDate()">
    </label>
    <label>Signal
        <select id="f-signal" onchange="refreshData()">
            <option value="">All</option>
            <option value="BUY">BUY</option>
            <option value="SELL">SELL</option>
        </select>
    </label>
    <label class="flip-toggle">
        <input type="checkbox" id="f-flips" onchange="refreshData()">
        Flips only
    </label>
</div>

<div class="view-tabs">
    <div class="view-tab active" data-view="table" onclick="switchView('table')">Table</div>
    <div class="view-tab" data-view="timeline" onclick="switchView('timeline')">Timeline</div>
    <div class="view-tab" data-view="returns" onclick="switchView('returns')">Signal matrix</div>
    <div class="view-tab" data-view="detail" onclick="switchView('detail')">Detail</div>
</div>

<!-- TABLE VIEW -->
<div class="view-content active" id="view-table">
    <div class="row-count"><span id="table-count"></span>
        <label style="margin-left:16px;font-size:12px;color:#888;cursor:pointer;" title="기존 12전략 엔진 신호: 종목 선택에 쓰지 않음 (2026-12-08)">
        <input type="checkbox" onchange="toggleLegacy(this)"> 기존 12전략 신호 보기</label></div>
    <div id="rsi-histogram" style="height:120px;margin-bottom:12px;"></div>
    <div style="overflow-x:auto;">
        <table class="data-table" id="main-table">
            <thead id="table-head"></thead>
            <tbody id="table-body"></tbody>
        </table>
    </div>
</div>

<!-- TIMELINE VIEW -->
<div class="view-content" id="view-timeline">
    <div class="row-count" id="timeline-count"></div>
    <div class="timeline-container" id="timeline-container"></div>
</div>

<!-- RETURN MATRIX VIEW (specs 11) -->
<div class="view-content" id="view-returns">
    <div class="rm-wrap" id="rm-wrap"></div>
</div>

<!-- DETAIL VIEW -->
<div class="view-content" id="view-detail">
    <div class="detail-search">
        <div style="position:relative;">
            <input type="text" id="detail-ticker" placeholder="Search ticker (e.g. AAPL, 005930.KS)"
                   oninput="onTickerInput(this.value)" onkeydown="if(event.key==='Enter')loadDetail()">
            <div class="autocomplete-list" id="autocomplete"></div>
        </div>
        <button class="btn" onclick="loadDetail()">Load</button>
    </div>
    <div id="detail-content">
        <div class="empty-msg"><h3>Enter a ticker to view its signal history</h3></div>
    </div>
</div>

<script>
// ── Toast notification system ──
(function() {
    const c = document.createElement('div');
    c.id = 'toast-container';
    document.body.appendChild(c);
})();
function showToast(msg, type, duration) {
    type = type || 'info'; duration = duration !== undefined ? duration : 4000;
    var icons = { error: '✗', warn: '⚠', ok: '✓', info: 'ℹ' };
    var t = document.createElement('div');
    t.className = 'toast toast-' + type;
    t.innerHTML = '<span class="toast-icon">' + (icons[type]||'ℹ') + '</span>'
        + '<span class="toast-body">' + msg + '</span>'
        + '<span class="toast-close" onclick="this.parentElement.remove()">✕</span>';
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
let allData = [];
let sortCol = 'confidence';
let sortAsc = false;
let companyNames = {};
let perfByMarket = {};   // market -> signal_audit (trailing hit, regime, verdict)
let reversedSet = {};    // market -> Set(tickers recently whipsawed)
let knownTickers = [];
let collectPoll = null;
let collectStartedAt = 0;
let healthExpanded = false;
let availableDates = [];
let flipsMode = true;

// ── Init ──
(async function init() {
    // Restore filter state from URL params
    const savedDate = restoreFilterState();
    flipsMode = document.getElementById('f-flips').checked;

    // Phase 1: single call returns summary + dates + company names (1 HTTP request)
    try {
        const market = document.getElementById('f-market').value;
        const res = await fetch('/api/signals/init?market=' + market);
        const data = await res.json();
        companyNames = data.company_names || {};
        availableDates = data.available_dates || [];
        populateDateDropdown();
        // Restore saved date if it exists in the dropdown
        if (savedDate) {
            const sel = document.getElementById('f-date');
            for (let i = 0; i < sel.options.length; i++) {
                if (sel.options[i].value === savedDate) { sel.selectedIndex = i; break; }
            }
        }
        if (data.summary) { applySummary(data.summary); }
    } catch(e) {
        document.getElementById('status-text').textContent = 'Error loading data';
    }
    // Phase 2: refreshData depends on dates being loaded
    await refreshData();
    // Phase 3: health is independent, fire and forget
    refreshHealth();
    setInterval(function() {
        if (document.visibilityState === 'visible') refreshHealth();
    }, 60000);
})();

function fmt(d) {
    return d.toISOString().split('T')[0];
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
    var n = Number(v);
    // Fit is in-sample backtest score \u2014 non-predictive (\u03c1\u22480, specs 10).
    // BOUND the degenerate blow-ups (a few CAGR cases reach 90k+) and render
    // NEUTRAL grey so a high value never reads as "good". Decision: keep as a
    // muted diagnostic, not retired \u2014 the forward signal it gestured at now
    // lives in the composite Confidence column.
    var disp = n > 500 ? '500+' : n.toFixed(0);
    var pct = Math.min(n / 400 * 100, 100);
    return '<td class="score-cell" style="color:#666;">' + disp
        + '<div class="score-bar" style="width:' + pct + '%;background:#3a3f47;"></div></td>';
}

function fmtMcap(v, market) {
    if (v === null || v === undefined) return '\u2014';
    var cur = (market === 'KR') ? '\u20a9' : (market === 'TW') ? 'NT$' : '$';
    if (Math.abs(v) >= 1e12) return cur + (v / 1e12).toFixed(1) + 'T';
    if (Math.abs(v) >= 1e9)  return cur + (v / 1e9).toFixed(1) + 'B';
    if (Math.abs(v) >= 1e6)  return cur + (v / 1e6).toFixed(1) + 'M';
    return cur + Math.round(v).toLocaleString();
}

function dayName(dateStr) {
    const [y, m, d] = dateStr.split('-').map(Number);
    return new Date(y, m - 1, d).toLocaleDateString('en-HK', {
        weekday: 'short', timeZone: 'Asia/Hong_Kong'
    });
}

// ── Date dropdown ──
function populateDateDropdown() {
    const sel = document.getElementById('f-date');
    sel.innerHTML = availableDates.map((d, i) => {
        const label = d + ' (' + dayName(d) + ')';
        return '<option value="' + d + '"' + (i === 0 ? ' selected' : '') + '>' + label + '</option>';
    }).join('');
    if (availableDates.length === 0) {
        sel.innerHTML = '<option value="">No data available</option>';
    }
}

async function loadAvailableDates() {
    const market = document.getElementById('f-market').value;
    try {
        const res = await fetch('/api/signals/available-dates?market=' + market);
        availableDates = await res.json();
    } catch(e) { availableDates = []; }
    populateDateDropdown();
}

function onMarketChange() {
    loadAvailableDates().then(() => refreshData());
}

function onDateChange() {
    document.getElementById('f-date-manual').value = '';
    refreshData();
}

function onManualDate() {
    const manualVal = document.getElementById('f-date-manual').value;
    if (!manualVal) return;
    const sel = document.getElementById('f-date');
    // Check if date exists in dropdown
    let found = false;
    for (let i = 0; i < sel.options.length; i++) {
        if (sel.options[i].value === manualVal) {
            sel.selectedIndex = i;
            found = true;
            break;
        }
    }
    if (!found) {
        // Remove any previously-added custom options
        sel.querySelectorAll('option.custom-date').forEach(function(o) { o.remove(); });
        const opt = document.createElement('option');
        opt.value = manualVal;
        opt.textContent = manualVal + ' (' + dayName(manualVal) + ') *';
        opt.className = 'custom-date';
        sel.insertBefore(opt, sel.firstChild);
        sel.selectedIndex = 0;
    }
    refreshData();
}

function getSelectedDate() {
    return document.getElementById('f-date').value || '';
}

// ── Data fetch ──
let fullData = [];  // unfiltered data from API

async function refreshData() {
    const market = document.getElementById('f-market').value;
    const refDate = getSelectedDate();
    const signal = document.getElementById('f-signal').value;
    flipsMode = document.getElementById('f-flips').checked;

    if (!refDate) { fullData = []; allData = []; renderTable(); renderTimeline(); return; }

    // Show loading state
    document.getElementById('table-body').innerHTML =
        '<tr><td colspan="16" style="text-align:center;padding:32px;color:var(--fg2);">'
        + '<div class="spinner-inline"></div> Loading data...</td></tr>';
    document.getElementById('table-count').textContent = '';

    // Always fetch unified endpoint: all tickers for selected date + flip info
    try {
        const params = new URLSearchParams({ref_date: refDate, market});
        const res = await fetch('/api/signals/daily-with-flips?' + params);
        fullData = await res.json();
    } catch(e) {
        fullData = [];
        showToast('Failed to load data', 'error');
    }

    // Apply client-side filters
    allData = [...fullData];
    if (flipsMode) {
        allData = allData.filter(r => r.flip_to != null);
    }
    if (signal) {
        allData = allData.filter(r => r.signal === signal);
    }

    // Collect known tickers (from full dataset, not filtered)
    const ts = new Set(fullData.map(r => r.ticker));
    knownTickers = [...ts].sort();

    renderTable();
    renderTimeline();
    pushFilterState();
    refreshSignalPerf();
}

// ── Signal performance (forward quality) ──
async function refreshSignalPerf() {
    const refDate = getSelectedDate();
    if (!refDate) return;
    try {
        const res = await fetch('/api/signals/signal-performance?ref_date=' + encodeURIComponent(refDate));
        const p = await res.json();
        perfByMarket = p.markets || {};
        reversedSet = {};
        for (const m in (p.reversed || {})) reversedSet[m] = new Set(p.reversed[m]);
        renderSignalPerf();
        renderTable();  // re-render so Confidence/Flags columns fill in
    } catch(e) {}
}

function confClass(v) { return v == null ? '' : (v >= 0.55 ? 'conf-good' : v >= 0.45 ? 'conf-mid' : 'conf-low'); }

// Per-flip Confidence via HIERARCHICAL empirical-Bayes shrinkage:
// strategy → family → market (specs 10). A well-sampled strategy uses its own
// trailing hit; a thin one borrows from its family, then the market. Validated
// to beat the flat family grouping (LOO-AUC 0.535 → 0.564) and the market-only
// number it replaced (0.347). Falls back to the market number when no model.
var STRAT_FAMILY = {S1:'trend',S2:'trend',S3:'trend',S4:'meanrev',S5:'meanrev',
    S6:'meanrev',S7:'volume',S8:'volume',S9:'multi',S10:'multi',S11:'volmom',S12:'volmom'};
var STRAT_NAME = {S1:'EMA Cross+ADX',S2:'Dual Momentum',S3:'EMA Stack+Volume',
    S4:'RSI+Bollinger',S5:'WillR+StochRSI',S6:'Deep Pullback',S7:'OBV+MACD',
    S8:'Vol Breakout',S9:'Regime Switch',S10:'Four-Factor',S11:'VolManaged Mom',
    S12:'Acad Mom+VolScale'};
function familyOf(strat){ if(!strat) return 'multi'; var k=String(strat).split(' ')[0]; return STRAT_FAMILY[k]||'multi'; }
var CONF_K = 12;
function shrink(hit, n, prior){ return (hit==null||n==null) ? prior : (n*hit + CONF_K*prior)/(n+CONF_K); }
function compositeConf(r, market){
    var d = perfByMarket[market] || {};
    var cm = d.confidence_model;
    var base = (cm && cm.market_base != null) ? cm.market_base : d.buy_rel_hit_10d;
    if (base == null) return {v:null, fam:null, strat:null, ns:0, nf:0, sHit:null, fHit:null, base:null, total:null};
    if (!cm) return {v:base, fam:null, strat:null, ns:0, nf:0, sHit:null, fHit:null, base:base, total:null};
    var fam = familyOf(r.best_strategy);
    var fc = (cm.family||{})[fam];                                  // [hit, n]
    var famShrunk = (fc && fc[0]!=null) ? shrink(fc[0], fc[1], base) : base;
    var sn = String(r.best_strategy||'').split(' ')[0];
    var sc = (cm.strategy||{})[sn];                                 // [hit, n]
    var v = (sc && sc[0]!=null) ? shrink(sc[0], sc[1], famShrunk) : famShrunk;
    return {v:v, fam:fam, strat:sn, ns:sc?sc[1]:0, nf:fc?fc[1]:0,
            sHit: (sc?sc[0]:null), fHit: (fc?fc[0]:null), base:base,
            total: (cm.n_buy != null ? cm.n_buy : null)};
}

// ── Strategy reliability breakdown (specs 10) ──
var srExpanded = false;
function toggleSR(){ srExpanded=!srExpanded;
    document.getElementById('sr-body').style.display = srExpanded ? 'block' : 'none';
    document.getElementById('sr-toggle').innerHTML = srExpanded ? '&#9650;' : '&#9660;'; }
function srBadge(hit, base, n){
    if (hit == null || n < 10) return '<span class="sr-badge sr-thin">thin (n=' + n + ')</span>';
    if (hit >= base + 0.05) return '<span class="sr-badge sr-strong">strong</span>';
    if (hit <= base - 0.05) return '<span class="sr-badge sr-weak">weak</span>';
    return '<span class="sr-badge sr-neutral">neutral</span>';
}
function srPct(c){ return (c && c[0] != null) ? Math.round(c[0]*100) + '%' : '—'; }
// Compact strength badge for the per-row Confidence cell (n already shown inline).
function rowBadge(hit, base, n){
    if (hit == null || base == null) return '';
    if (n < 10) return '<span class="sr-badge sr-thin">thin</span>';
    if (hit >= base + 0.05) return '<span class="sr-badge sr-strong">strong</span>';
    if (hit <= base - 0.05) return '<span class="sr-badge sr-weak">weak</span>';
    return '<span class="sr-badge sr-neutral">neutral</span>';
}
// ── Return matrix helpers (specs 11) ──
// model = {horizons, market_avg:{n,median:{5d,10d,20d},mean:{...}}, family:{}, strategy:{}}
function retModel(market){ var d=perfByMarket[market]||{}; var cm=d.confidence_model;
    return (cm && cm.returns && cm.returns.market_avg) ? cm.returns : null; }
function retCell(market, level, key){ var rm=retModel(market); if(!rm) return null;
    var c=(rm[level]||{})[key]; return c||null; }
function retStat(cell, stat, hz){ return (cell && cell[stat]) ? cell[stat][hz] : null; }
// Δ vs the market-average flip for that stat+horizon (drives colour only).
function retDelta(market, cell, stat, hz){ var rm=retModel(market);
    if(!rm||!cell) return null; var v=retStat(cell,stat,hz), a=retStat(rm.market_avg,stat,hz);
    return (v==null||a==null) ? null : v-a; }
function retColor(delta){ if(delta==null) return 'ret-z';
    if(delta>=0.03) return 'ret-pp'; if(delta>=0.01) return 'ret-p';
    if(delta<=-0.03) return 'ret-nn'; if(delta<=-0.01) return 'ret-n'; return 'ret-z'; }
// thin-n guard: <10 suppress, 10–30 dim (low precision), ≥30 full.
function retGuard(n){ return (n==null||n<10) ? 'suppress' : (n<30 ? 'dim' : 'full'); }
function retPct(x, dp){ if(x==null) return '—'; var p=x*100; return (p>=0?'+':'')+p.toFixed(dp==null?1:dp)+'%'; }
// a colour-coded alpha number (value vs index; colour vs market). null/thin handled.
function retNum(market, cell, stat, hz){
    var v=retStat(cell, stat, hz);
    if(v==null) return '<span class="ret-z">—</span>';
    return '<span class="'+retColor(retDelta(market,cell,stat,hz))+'">'+retPct(v)+'</span>';
}
// ── Confidence (hit) matrix helpers (specs 12) ──
// Hit-rate per horizon lives in the same returns leaf: cell.hit{5d,10d,20d},
// cell.nh{...} (per-horizon matured n). Colour = vs market×horizon avg hit, but
// hit deltas are in pp so the scale is wider than returns (±15pp / ±5pp).
function retHit(cell, hz){ return (cell && cell.hit) ? cell.hit[hz] : null; }
function retNH(cell, hz){ return (cell && cell.nh && cell.nh[hz]!=null) ? cell.nh[hz] : (cell ? cell.n : null); }
function retHitDelta(market, cell, hz){ var rm=retModel(market);
    if(!rm||!cell) return null; var v=retHit(cell,hz), a=retHit(rm.market_avg,hz);
    return (v==null||a==null) ? null : v-a; }
function retColorHit(delta){ if(delta==null) return 'ret-z';
    if(delta>=0.15) return 'ret-pp'; if(delta>=0.05) return 'ret-p';
    if(delta<=-0.15) return 'ret-nn'; if(delta<=-0.05) return 'ret-n'; return 'ret-z'; }
function retGuardH(cell, hz){ return retGuard(retNH(cell, hz)); }
function hitPct(x){ return (x==null) ? '—' : Math.round(x*100)+'%'; }
// per-row hover: champion family's hit at 5/10/20d (empty if no model).
function hitTip(market, family){
    var rc = retCell(market, 'family', family);
    if(!rc || !rc.hit) return '';
    return ' · hit 5/10/20d ' + hitPct(retHit(rc,'5d')) + '/' + hitPct(retHit(rc,'10d')) + '/' + hitPct(retHit(rc,'20d'));
}
// colour-coded hit number (value = raw hit %, colour vs market×horizon avg hit),
// guarded per-horizon (n at that horizon). For the matrix / panel hit cells.
function hitNum(market, cell, hz){
    if(!cell || retGuardH(cell,hz)==='suppress'){ var v0=retHit(cell,hz);
        return (cell&&v0!=null&&retGuardH(cell,hz)==='suppress') ? '<span class="ret-z" title="n<10, too thin">—</span>' : '<span class="ret-z">—</span>'; }
    var v=retHit(cell,hz);
    if(v==null) return '<span class="ret-z">—</span>';
    var dim=(retGuardH(cell,hz)==='dim')?' ret-dim':'';
    return '<span class="'+retColorHit(retHitDelta(market,cell,hz))+dim+'">'+hitPct(v)+'</span>';
}
// compact per-row chip: champion FAMILY's 10d median α (value vs index, colour
// vs market). Family (not strategy) — higher n, survives the guard more often.
// Returns '' when no return model yet (graceful pre-activation fallback).
function retRowChip(market, family){
    if(!retModel(market)) return '';
    var rc = retCell(market, 'family', family);
    var v = rc ? retStat(rc, 'median', '10d') : null;
    if(!rc || v==null || retGuard(rc.n)==='suppress')
        return '<span class="ret-thinchip" title="champion-family return too thin (n<10)">— 10d</span>';
    var g = retGuard(rc.n), dim = (g==='dim') ? ' ret-dim' : '';
    var avg = retStat(retModel(market).market_avg, 'median', '10d');
    var tip = 'champion family ' + family + ' — 10d α vs index: median ' + retPct(v)
            + ' / mean ' + retPct(retStat(rc,'mean','10d')) + ' (n=' + rc.n
            + (g==='dim' ? ', low precision' : '') + '; market avg ' + retPct(avg) + ')';
    return '<span class="ret-chip ' + retColor(retDelta(market,rc,'median','10d')) + dim + '" title="' + tip + '">' + retPct(v) + ' 10d</span>';
}
// two reliability-panel cells (median α 10d, mean α 10d) with the thin-n guard.
function retPanelCells(market, level, key){
    var rc = retCell(market, level, key);
    if(!rc) return '<td><span class="ret-z">—</span></td><td><span class="ret-z">—</span></td>';
    var g = retGuard(rc.n);
    if(g==='suppress')
        return '<td title="n=' + rc.n + ', too thin to report"><span class="ret-z">—</span></td>'
             + '<td><span class="ret-z">—</span></td>';
    var dim = (g==='dim') ? ' ret-dim' : '';
    var tip = 'median ' + retPct(retStat(rc,'median','10d')) + ' / mean ' + retPct(retStat(rc,'mean','10d'))
            + ' (10d α vs index, n=' + rc.n + (g==='dim' ? ', low precision' : '') + ')';
    return '<td class="' + dim + '" title="' + tip + '">' + retNum(market,rc,'median','10d') + '</td>'
         + '<td class="' + dim + '">' + retNum(market,rc,'mean','10d') + '</td>';
}
// three reliability-panel hit cells (5/10/20d), coloured vs market×horizon avg hit.
function hitPanelCells(market, level, key){
    var rc = retCell(market, level, key);
    return '<td class="rm-sep">' + hitNum(market,rc,'5d') + '</td>'
         + '<td>' + hitNum(market,rc,'10d') + '</td>'
         + '<td class="ret-dim">' + hitNum(market,rc,'20d') + '</td>';
}

function renderStrategyReliability(){
    var markets = ['US','TW','KR'].filter(function(m){ return perfByMarket[m] && perfByMarket[m].confidence_model && perfByMarket[m].confidence_model.strategy; });
    if (!markets.length){ document.getElementById('sr-panel').style.display='none'; return; }
    document.getElementById('sr-panel').style.display = '';
    var hasRet = markets.some(function(m){ return retModel(m); });
    var html = '<div class="sr-note">' +
        (hasRet ? '<b>Hit 5/10/20d</b> = strategy/family hit-rate (P beats index) at each horizon; <b>10d is the validated headline</b> (peak discrimination). ' +
            'Colour green/red = out/under-hits the market’s average flip at that horizon. <b>median α / mean α</b> = typical &amp; average 10d return vs index. ' +
            '<span class="ret-z">—</span> = n&lt;10 (too thin), dimmed = n&lt;30 or the 20d column. ' :
            'Hit = strategy/family trailing hit-rate vs index (10d); strong/weak vs market avg. ') +
        'The per-flip Confidence column shrinks thin strategies toward family → market.</div>';
    markets.forEach(function(m){
        var cm = perfByMarket[m].confidence_model, base = cm.market_base;
        var ra = retModel(m);
        var hitAvg = ra ? ' avg hit ' + hitPct(retHit(ra.market_avg,'5d')) + '/' + hitPct(retHit(ra.market_avg,'10d')) + '/' + hitPct(retHit(ra.market_avg,'20d')) + ' (5/10/20d)'
                        : ' market avg ' + Math.round(base*100) + '%';
        var avgTxt = ra ? ' · α(10d) med ' + retPct(retStat(ra.market_avg,'median','10d')) + ' / mean ' + retPct(retStat(ra.market_avg,'mean','10d')) : '';
        html += '<div class="sr-mkt">' + m + ' —' + hitAvg + ', n=' + (cm.n_buy||0) + avgTxt + '</div>';
        var hitHead = hasRet ? '<th class="rm-sep">Hit 5d</th><th>Hit 10d</th><th class="ret-dim">Hit 20d</th>' : '<th>Hit</th>';
        var retHead = hasRet ? '<th class="rm-sep">med α 10d</th><th>mean α 10d</th>' : '';
        html += '<table class="sr-table"><tr><th>Family / Strategy</th>' + hitHead + '<th>n</th><th>signal</th>' + retHead + '</tr>';
        // strategies grouped by family
        var byFam = {};
        for (var sn in (cm.strategy||{})){ var f = STRAT_FAMILY[sn]||'multi'; (byFam[f] = byFam[f]||[]).push(sn); }
        var famOrder = Object.keys(cm.family||{}).sort(function(a,b){ return (cm.family[b][0]||0) - (cm.family[a][0]||0); });
        famOrder.forEach(function(f){
            var fc = cm.family[f];
            var fhit = hasRet ? hitPanelCells(m, 'family', f) : ('<td>' + srPct(fc) + '</td>');
            var fret = hasRet ? retPanelCells(m, 'family', f) : '';
            html += '<tr class="sr-fam"><td><b>' + f + '</b></td>' + fhit + '<td>' + fc[1] + '</td><td>' + srBadge(fc[0], base, fc[1]) + '</td>' + fret + '</tr>';
            (byFam[f]||[]).sort(function(a,b){ return (cm.strategy[b][0]||0) - (cm.strategy[a][0]||0); }).forEach(function(sn){
                var sc = cm.strategy[sn];
                var shit = hasRet ? hitPanelCells(m, 'strategy', sn) : ('<td>' + srPct(sc) + '</td>');
                var sret = hasRet ? retPanelCells(m, 'strategy', sn) : '';
                html += '<tr class="sr-strat"><td style="padding-left:20px;">' + sn + ' ' + (STRAT_NAME[sn]||'') + '</td>' + shit + '<td>' + sc[1] + '</td><td>' + srBadge(sc[0], base, sc[1]) + '</td>' + sret + '</tr>';
            });
        });
        html += '</table>';
    });
    document.getElementById('sr-body').innerHTML = html;
}

// ── Dedicated Signal matrix view (specs 11+12): hit + return × horizon grid ──
var rmGran = 'family';   // 'family' | 'strategy'
function setRmGran(g){ rmGran = g; renderReturnMatrix(); }
function rmRow(market, label, cell, rowCls){
    var isAvg = (rowCls === 'rm-avg');
    var n10 = cell ? cell.n : null;
    // hit cell — value = raw hit %, colour vs market×horizon avg hit, per-horizon guard
    function hitc(hz, extraCls){
        var base = extraCls || '';
        var v = retHit(cell, hz);
        if (isAvg) return '<td class="' + base + '"><span class="ret-z">' + (v==null?'—':hitPct(v)) + '</span></td>';
        if (v==null || retGuardH(cell,hz)==='suppress') return '<td class="' + base + '"><span class="ret-z">—</span></td>';
        var dim = (retGuardH(cell,hz)==='dim') ? ' ret-dim' : '';
        return '<td class="rm-cell ' + retColorHit(retHitDelta(market,cell,hz)) + (base?' '+base:'') + dim + '">' + hitPct(v) + '</td>';
    }
    // median-α cell — value vs index, colour vs market×horizon avg median, per-horizon guard
    function medc(hz, extraCls){
        var base = extraCls || '';
        var v = retStat(cell, 'median', hz);
        if (isAvg) return '<td class="' + base + '"><span class="ret-z">' + (v==null?'—':retPct(v)) + '</span></td>';
        if (v==null || retGuardH(cell,hz)==='suppress') return '<td class="' + base + '"><span class="ret-z">—</span></td>';
        var dim = (retGuardH(cell,hz)==='dim') ? ' ret-dim' : '';
        return '<td class="rm-cell ' + retColor(retDelta(market,cell,'median',hz)) + (base?' '+base:'') + dim + '">' + retPct(v) + '</td>';
    }
    var nTxt = isAvg ? (n10||'') : (retGuard(n10)==='suppress' ? '<span title="too thin (n<10)">'+n10+'</span>' : (retGuard(n10)==='dim' ? '<span title="low precision (n<30)">'+n10+'</span>' : n10));
    return '<tr class="' + rowCls + '">'
        + '<td class="rm-lbl">' + label + '</td><td>' + nTxt + '</td>'
        + hitc('5d','rm-sep') + hitc('10d') + hitc('20d','rm-20d')
        + medc('5d','rm-sep') + medc('10d') + medc('20d','rm-20d')
        + '</tr>';
}
function renderReturnMatrix(){
    var wrap = document.getElementById('rm-wrap');
    if (!wrap) return;
    var markets = ['US','TW','KR'].filter(function(m){ return retModel(m); });
    if (!markets.length){ wrap.innerHTML = '<div class="rm-note">No signal-matrix data yet — it populates after the weekly audit writes it.</div>'; return; }
    var byHit10 = function(a, b, obj){ var hb=retHit(obj[b],'10d'), ha=retHit(obj[a],'10d'); return (hb==null?-9:hb)-(ha==null?-9:ha); };
    var html = '<div class="rm-controls"><span>Granularity:</span>'
        + '<div class="rm-toggle">'
        + '<button class="' + (rmGran==='family'?'active':'') + '" onclick="setRmGran(\'family\')">Family</button>'
        + '<button class="' + (rmGran==='strategy'?'active':'') + '" onclick="setRmGran(\'strategy\')">Strategy</button>'
        + '</div></div>';
    markets.forEach(function(m){
        var rm = retModel(m);
        html += '<div class="rm-mkt">' + m + '</div>';
        html += '<table class="rm-table"><thead>'
            + '<tr><th></th><th></th><th class="rm-sep rm-grp" colspan="3">CONFIDENCE — hit-rate vs index</th><th class="rm-sep rm-grp" colspan="3">RETURN — median α vs index</th></tr>'
            + '<tr><th class="rm-lbl">' + (rmGran==='family'?'Family':'Strategy') + '</th><th>n</th>'
            + '<th class="rm-sep">hit 5d</th><th>hit 10d</th><th class="rm-20d">hit 20d</th>'
            + '<th class="rm-sep">med 5d</th><th>med 10d</th><th class="rm-20d">med 20d</th>'
            + '</tr></thead><tbody>';
        html += rmRow(m, 'market avg', rm.market_avg, 'rm-avg');
        var famOrder = Object.keys(rm.family||{}).sort(function(a,b){ return byHit10(a,b,rm.family); });
        if (rmGran === 'family'){
            famOrder.forEach(function(f){ html += rmRow(m, f, rm.family[f], 'rm-fam'); });
        } else {
            var byFam = {};
            for (var sn in (rm.strategy||{})){ var fm = STRAT_FAMILY[sn]||'multi'; (byFam[fm] = byFam[fm]||[]).push(sn); }
            famOrder.forEach(function(f){
                html += rmRow(m, f, rm.family[f], 'rm-fam');
                (byFam[f]||[]).sort(function(a,b){ return byHit10(a,b,rm.strategy); }).forEach(function(sn){
                    html += rmRow(m, sn + ' ' + (STRAT_NAME[sn]||''), rm.strategy[sn], 'rm-strat');
                });
            });
        }
        html += '</tbody></table>';
    });
    html += '<div class="rm-note"><b>Left block (Confidence)</b> = hit-rate, P(flip beats its index) at 5/10/20d; <b>right block (Return)</b> = median forward α vs index. '
        + 'Cell <b>colour</b> = out/under-performance vs that market’s <b>average flip</b> at the same horizon (each block vs its own baseline). '
        + '<span class="ret-z">—</span> = n&lt;10 (too thin); dimmed = n&lt;30 (wide CI). n shrinks 5d→20d (recent flips not yet matured at 20d). '
        + 'Validated: <b>10d is the peak hit-discrimination horizon</b> (LOO-AUC 0.56); 20d return is noise-dominated (p≈0.96). '
        + 'Where hit (left) and return (right) agree green, the call is robust; where they split (low hit / high return = fat tail), the split is the signal. '
        + 'A <b>context layer, not an optimizer</b> — only hit discriminates out-of-fold; return is magnitude context.</div>';
    wrap.innerHTML = html;
}

function renderSignalPerf() {
    const grid = document.getElementById('perf-grid');
    const order = ['US','TW','KR'];
    grid.innerHTML = order.map(m => {
        const d = perfByMarket[m] || {};
        const rel = d.buy_rel_hit_10d, base = d.baseline;
        const relTxt = rel != null ? Math.round(rel*100) + '%' : '--';
        const baseTxt = base != null ? 'vs ' + Math.round(base*100) + '% base' : '';
        const isBeta = (d.verdict || '').startsWith('beta');
        const ws = d.whipsaw_3d != null ? ' · ' + Math.round(d.whipsaw_3d*100) + '% whipsaw' : '';
        return '<div class="perf-card">'
            + '<div class="pc-mkt">' + m + '</div>'
            + '<div><span class="pc-val ' + confClass(rel) + '">' + relTxt + '</span>'
            + '<span class="pc-base">' + baseTxt + '</span></div>'
            + '<span class="perf-badge ' + (isBeta ? 'beta' : 'alpha') + '">' + (d.verdict || 'unknown') + (isBeta ? ws : '') + '</span>'
            + '</div>';
    }).join('');
    document.getElementById('perf-panel').style.display = '';
    document.getElementById('perf-legend').style.display = '';
    renderStrategyReliability();
    renderReturnMatrix();

    // Regime pill — reflect the SELECTED market (not always US). For ALL, use
    // the US headline, falling back to any available market.
    const selMkt = document.getElementById('f-market').value;
    const rgSrc = (selMkt !== 'ALL' && perfByMarket[selMkt]) ? perfByMarket[selMkt]
                  : (perfByMarket.US || perfByMarket.KR || perfByMarket.TW || {});
    const rg = rgSrc.regime;
    const pill = document.getElementById('regime-pill');
    if (rg) {
        pill.textContent = (selMkt !== 'ALL' ? selMkt + ' ' : '') + 'regime: ' + rg;
        pill.className = 'regime-pill' + (rg === 'bear' ? ' bear' : '');
        pill.style.display = '';
    } else { pill.style.display = 'none'; }

    const link = document.getElementById('perf-scorecard-link');
    if (link) link.href = 'https://github.com/taihoyang02495/investments-handoff/tree/main/audit';
}

// ── URL state persistence ──
function pushFilterState() {
    const market = document.getElementById('f-market').value;
    const date = getSelectedDate();
    const signal = document.getElementById('f-signal').value;
    const flips = document.getElementById('f-flips').checked ? '1' : '0';
    const params = new URLSearchParams();
    if (market !== 'ALL') params.set('market', market);
    if (date) params.set('date', date);
    if (signal) params.set('signal', signal);
    if (flips === '0') params.set('flips', '0');
    const url = window.location.pathname + (params.toString() ? '?' + params : '');
    history.replaceState(null, '', url);
}

function restoreFilterState() {
    const p = new URLSearchParams(window.location.search);
    if (p.get('market')) document.getElementById('f-market').value = p.get('market');
    if (p.get('signal')) document.getElementById('f-signal').value = p.get('signal');
    // v3: all tickers by default (trend view); legacy flips only when asked (?flips=1)
    if (p.has('flips')) document.getElementById('f-flips').checked = p.get('flips') === '1';
    return p.get('date');
}

// ── Summary / Status ──
let lastSummary = null;

function daysBetween(dateStr1, dateStr2) {
    const d1 = new Date(dateStr1 + 'T00:00:00');
    const d2 = new Date(dateStr2 + 'T00:00:00');
    return Math.round((d2 - d1) / (1000 * 60 * 60 * 24));
}

function formatDateShort(dateStr) {
    const d = new Date(dateStr + 'T00:00:00');
    const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
    return months[d.getMonth()] + ' ' + d.getDate();
}

function formatTime(isoStr) {
    if (!isoStr) return '';
    try {
        // Treat stored timestamps as UTC (append Z if no timezone info present)
        const ts = isoStr.includes('Z') || isoStr.includes('+') ? isoStr : isoStr.replace(' ', 'T') + 'Z';
        return new Date(ts).toLocaleTimeString('en-HK', {
            hour: '2-digit', minute: '2-digit',
            timeZone: 'Asia/Hong_Kong'
        }) + ' HKT';
    }
    catch(e) { return ''; }
}

function applySummary(s) {
    lastSummary = s;
    const dot = document.getElementById('status-dot');
    const txt = document.getElementById('status-text');

    if (s.collecting) {
        dot.className = 'status-dot running';
        let markets = [];
        if (s.collecting_us) markets.push('US');
        if (s.collecting_kr) markets.push('KR');
        if (s.collecting_tw) markets.push('TW');
        txt.textContent = 'Collection in progress (' + (markets.join(' + ') || '...') + ')...';
        document.getElementById('collect-btn').disabled = true;
        document.getElementById('collect-btn').textContent = 'Collecting...';
        startProgressPolling();
    } else {
        dot.className = 'status-dot ok';
        const today = new Date().toISOString().split('T')[0];

        if (s.latest_data_dates && (s.latest_data_dates.US || s.latest_data_dates.KR || s.latest_data_dates.TW)) {
            let parts = [];
            for (const mkt of ['US', 'KR', 'TW']) {
                const d = s.latest_data_dates[mkt];
                const count = (s.ticker_counts || {})[mkt] || 0;
                if (!d) { parts.push(mkt + ': <span class="freshness-tag freshness-red">No data</span>'); continue; }

                const age = daysBetween(d, today);
                let cls = 'freshness-green', label = 'Today';
                if (age === 1) { cls = 'freshness-yellow'; label = '1d ago'; }
                else if (age >= 2) { cls = 'freshness-red'; label = age + 'd ago'; }

                parts.push(mkt + ': <span class="freshness-tag ' + cls + '">'
                    + formatDateShort(d) + ' (' + label + ')</span> ' + count + ' tickers');
            }

            let timeInfo = '';
            const lastUs = s.last_collection_us;
            if (lastUs && lastUs.run_date) {
                const runTime = lastUs.finished_at ? ' at ' + formatTime(lastUs.finished_at) : '';
                timeInfo += ' | Collected: ' + formatDateShort(lastUs.run_date) + runTime;
            }

            txt.innerHTML = '<span class="freshness">' + parts.join(' | ') + timeInfo + '</span>';
        } else {
            dot.className = 'status-dot idle';
            txt.textContent = 'No data yet \u2014 click "Collect Now" to start';
        }
        document.getElementById('collect-btn').disabled = false;
        document.getElementById('collect-btn').textContent = 'Collect Now';
    }
}

async function refreshSummary() {
    try {
        const res = await fetch('/api/signals/summary');
        const s = await res.json();
        applySummary(s);
    } catch(e) {
        document.getElementById('status-text').textContent = 'Error loading summary';
    }
}

async function startCollect() {
    const market = document.getElementById('collect-market').value;
    const today = new Date().toISOString().split('T')[0];

    // Check actual snapshot data in DB (not just collection run metadata)
    if (lastSummary && lastSummary.latest_data_dates) {
        const dates = lastSummary.latest_data_dates;
        const counts = lastSummary.ticker_counts || {};
        const usHasToday = dates.US === today && (counts.US || 0) > 0;
        const krHasToday = dates.KR === today && (counts.KR || 0) > 0;

        let msg = null;
        if (market === 'ALL' && usHasToday && krHasToday) {
            msg = 'US (' + counts.US + ' tickers) and KR (' + counts.KR + ' tickers) already collected today. Collect again?';
        } else if (market === 'US' && usHasToday) {
            msg = 'US already collected today (' + counts.US + ' tickers). Collect again?';
        } else if (market === 'KR' && krHasToday) {
            msg = 'KR already collected today (' + counts.KR + ' tickers). Collect again?';
        } else if (market === 'ALL') {
            let parts = [];
            if (usHasToday) parts.push('US (' + counts.US + ' tickers)');
            if (krHasToday) parts.push('KR (' + counts.KR + ' tickers)');
            if (parts.length > 0) {
                msg = parts.join(' and ') + ' already collected today. Collect all markets again?';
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

        // Success: collection triggered via GitHub Actions
        document.getElementById('collect-btn').textContent = 'Triggered...';
        document.getElementById('status-dot').className = 'status-dot running';
        document.getElementById('status-text').textContent =
            'Collection triggered (' + (data.markets || [market]).join(' + ') + '). '
            + 'Progress appears once workflow starts (~30-60s)...';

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
    container.style.display = 'block';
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
            // Grace period: subprocess may not have acquired lock yet
            const elapsed = Date.now() - collectStartedAt;
            if (collectStartedAt > 0 && elapsed < 120000) {
                // 2-min grace: GitHub Actions needs ~60s to cold-start
                return;
            }
            collectStartedAt = 0;
            if (collectPoll) { clearInterval(collectPoll); collectPoll = null; }
            document.getElementById('collect-btn').disabled = false;
            document.getElementById('collect-btn').textContent = 'Collect Now';
            document.getElementById('status-dot').className = 'status-dot ok';
            setTimeout(() => {
                document.getElementById('collect-progress').style.display = 'none';
            }, 3000);
            await refreshSummary();
            await loadAvailableDates();
            await refreshData();
            refreshHealth();
        }
    } catch(e) {}
}

function renderProgress(data) {
    const container = document.getElementById('collect-progress');
    const marketsDiv = document.getElementById('progress-markets');
    let html = '';

    for (const mkt of ['US', 'KR']) {
        const info = data[mkt];
        if (!info.collecting && !info.progress) continue;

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
        container.style.display = 'block';
        marketsDiv.innerHTML = html;
    } else if (!collectPoll) {
        // Only hide if we're not actively polling (i.e. collection truly done)
        container.style.display = 'none';
    }
    // else: keep showing the immediate placeholder while waiting for subprocess to start
}

// ── View Switching ──
function switchView(view) {
    document.querySelectorAll('.view-tab').forEach(t => t.classList.remove('active'));
    document.querySelector('.view-tab[data-view="'+view+'"]').classList.add('active');
    document.querySelectorAll('.view-content').forEach(v => v.classList.remove('active'));
    document.getElementById('view-'+view).classList.add('active');
}

// ── TABLE VIEW ──
// v3 (TY 2026-12-08): technical display = trend state (SMA120 position + SMA20/120
// alignment) and 12-1 momentum percentile. The old 12-strategy signal columns are
// hidden unless "legacy" is ticked; they no longer drive any selection.
const TABLE_COLS = [
    {k:'ticker',l:'Ticker'},{k:'company_name',l:'Company'},
    {k:'trend_state',l:'\ucd94\uc138'},{k:'trend_dist',l:'120\uc77c\uc120 \uc774\uaca9'},
    {k:'trend_mom',l:'12-1 \ubaa8\uba58\ud140 %ile'},
    {k:'signal',l:'Signal (legacy)',legacy:true},
    {k:'flip_to',l:'Change',legacy:true},{k:'confidence',l:'Confidence',legacy:true},{k:'flags',l:'Flags',legacy:true},
    {k:'close_price',l:'Price'},{k:'market_cap',l:'Mkt Cap'},
    {k:'best_strategy',l:'Strategy',legacy:true},{k:'score',l:'Fit \u00b7 in-sample',legacy:true},{k:'cagr',l:'CAGR%',legacy:true},
    {k:'sharpe',l:'Sharpe',legacy:true},{k:'current_signal_days',l:'Duration',legacy:true},
    {k:'rsi',l:'RSI'},{k:'adx',l:'ADX'}
];
let showLegacy = false;
function toggleLegacy(cb) { showLegacy = !!cb.checked; renderTable(); }
const TREND_COLORS = {uptrend:'#2e7d32', short_break:'#b38600', rebound:'#757575', weak:'#c62828'};
function trendCell(t) {
    if (!t || !t.state) return '<td style="color:#666;" title="120\uac70\ub798\uc77c \ubbf8\ub9cc \ub610\ub294 \uc218\uc9d1 \uc804">\ub370\uc774\ud130 \ubd80\uc871</td>';
    const col = TREND_COLORS[t.state] || '#757575';
    const days = t.state_sessions != null ? t.state_sessions + '\uc77c' : '';
    const tip = '\ubc30\uc5f4 ' + (t.align === 'up' ? '\uc815\ubc30\uc5f4' : '\uc5ed\ubc30\uc5f4') + ' (' + (t.align_sessions||'?') + '\uc77c), '
        + '120\uc77c\uc120 ' + (t.above120 ? '\uc704' : '\uc544\ub798')
        + (t.gap20_120 != null ? ', 20/120 \uac04\uaca9 ' + (t.gap20_120*100).toFixed(1) + '%' : '')
        + ' \u00b7 \ud45c\uc2dc \uc804\uc6a9, \ub9e4\ub3c4 \uc2e0\ud638 \uc544\ub2d8';
    return '<td title="' + tip + '"><span class="signal-badge" style="background:' + col + '22;color:' + col + ';border:1px solid ' + col + '66;">'
        + t.label + '</span> <span style="font-size:10px;color:#888;">' + days + (t.new ? ' \u00b7 \uc2e0\uaddc' : '') + '</span></td>';
}
function renderTableHead() {
    const cols = TABLE_COLS.filter(c => showLegacy || !c.legacy);
    const thead = document.getElementById('table-head');
    thead.innerHTML = '<tr>' + cols.map(c => {
        const cls = sortCol === c.k ? (sortAsc ? 'sort-asc' : 'sort-desc') : '';
        return '<th class="' + cls + '" onclick="sortTable(\'' + c.k + '\')">' + c.l + '</th>';
    }).join('') + '</tr>';
}

function renderTable() {
    renderTableHead();

    const rowMkt = (r) => r.market || (r.ticker.endsWith('.KS') || r.ticker.endsWith('.KQ') ? 'KR' : (r.ticker.endsWith('.TW') ? 'TW' : 'US'));
    const rowConf = (r) => (r.signal||'').startsWith('BUY') ? compositeConf(r, rowMkt(r)).v : null;
    const rowWhip = (r) => { const s = reversedSet[rowMkt(r)]; return (s && s.has(r.ticker)) ? 1 : 0; };
    const TREND_ORDER = {uptrend:3, short_break:2, rebound:1, weak:0};
    const sortVal = (r) => sortCol === 'confidence' ? rowConf(r) : sortCol === 'flags' ? rowWhip(r)
        : sortCol === 'trend_state' ? (r.trend ? TREND_ORDER[r.trend.state] : null)
        : sortCol === 'trend_dist' ? (r.trend ? r.trend.dist120 : null)
        : sortCol === 'trend_mom' ? (r.trend ? r.trend.mom_pct : null) : r[sortCol];
    const sorted = [...allData].sort((a, b) => {
        let va = sortVal(a), vb = sortVal(b);
        if (va === null || va === undefined) va = sortAsc ? Infinity : -Infinity;
        if (vb === null || vb === undefined) vb = sortAsc ? Infinity : -Infinity;
        if (typeof va === 'string') return sortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
        return sortAsc ? va - vb : vb - va;
    });

    const flipCount = sorted.filter(r => r.flip_to != null).length;
    const label = flipsMode
        ? (sorted.length + ' signal changes (within 10 business days)')
        : (sorted.length + ' tickers (' + flipCount + ' with recent signal changes)');
    document.getElementById('table-count').textContent = label;

    const tbody = document.getElementById('table-body');
    tbody.innerHTML = sorted.map(r => {
        const cn = r.company_name || companyNames[r.ticker] || '';
        const sig = r.signal || '';
        const sigBuy = sig.startsWith('BUY');
        // Signal column: BUY stays green; SELL relabeled "cooling" (B12 \u2014
        // SELL flips don't predict declines, so they read as momentum easing,
        // not an alarming exit). HOLD states render amber-neutral.
        const sigCls = sigBuy ? 'signal-buy' : 'badge-cooling';
        const sigTxt = sigBuy ? sig : (sig.startsWith('SELL') ? 'cooling' : sig);
        const sigCell = '<td><span class="signal-badge ' + sigCls + '">' + sigTxt + '</span></td>';
        // Change column: flip arrow; \u2192SELL recolored amber (cooling), not red.
        let changeCell;
        if (r.flip_to) {
            const toBuy = r.flip_to === 'BUY';
            const arrow = toBuy ? 'SELL \u2192 BUY' : 'BUY \u2192 SELL';
            const cls = toBuy ? 'signal-buy' : 'badge-cooling';
            changeCell = '<td><span class="signal-badge ' + cls + '">' + arrow + '</span>'
                + '<div style="font-size:10px;color:#666;">' + (r.flip_date || '') + '</div></td>';
        } else {
            changeCell = '<td style="color:#555;">\u2014</td>';
        }
        var mkt = (r.market || (r.ticker.endsWith('.KS') || r.ticker.endsWith('.KQ') ? 'KR' : (r.ticker.endsWith('.TW') ? 'TW' : 'US')));
        // Confidence column: composite per-flip confidence (market base shrunk
        // toward the champion-family trailing hit; specs 10). Only meaningful
        // for BUY flips; SELLs show "info". Title shows the family + its n.
        let confCell;
        if (!sigBuy) {
            confCell = '<td style="text-align:right;color:#666;">info</td>';
        } else {
            const cc = compositeConf(r, mkt);
            if (cc.v != null) {
                // Headline = composite (shrunk strategy->family->market). Sub-lines
                // surface the champion strategy + its family raw hit, n/total, and
                // strength vs market - so each stock shows what drives its number.
                const tot = cc.total != null ? cc.total : '?';
                let sub = '';
                if (cc.sHit != null) {
                    sub += '<div class="conf-sub" title="' + cc.strat + ' ' + (STRAT_NAME[cc.strat]||'') + '">'
                        + '<span class="cf-k">' + cc.strat + '</span> ' + Math.round(cc.sHit*100) + '% '
                        + '<span class="cf-n">n' + cc.ns + '/' + tot + '</span> ' + rowBadge(cc.sHit, cc.base, cc.ns) + '</div>';
                }
                if (cc.fHit != null) {
                    sub += '<div class="conf-sub" title="' + cc.fam + ' family' + hitTip(mkt, cc.fam) + '">'
                        + '<span class="cf-k">' + cc.fam + '</span> ' + Math.round(cc.fHit*100) + '% '
                        + '<span class="cf-n">n' + cc.nf + '/' + tot + '</span> ' + rowBadge(cc.fHit, cc.base, cc.nf)
                        + retRowChip(mkt, cc.fam) + '</div>';
                }
                confCell = '<td class="conf-cell"><span class="conf-head ' + confClass(cc.v) + '">' + Math.round(cc.v * 100) + '%</span>' + sub + '</td>';
            } else {
                confCell = '<td style="text-align:right;color:#666;">\u2014</td>';
            }
        }
        // Flags column: whipsaw badge if this ticker recently reversed.
        const whip = reversedSet[mkt] && reversedSet[mkt].has(r.ticker);
        const flagsCell = whip ? '<td><span class="flag-badge">whipsaw</span></td>' : '<td style="color:#555;">\u2014</td>';
        const t = r.trend;
        const L = (html) => showLegacy ? html : '';
        return '<tr onclick="window.open(\'/ticker?ticker=' + encodeURIComponent(r.ticker) + '&market=' + mkt + '&source=db\', \'_blank\')" style="cursor:pointer;">'
            + '<td><strong>' + r.ticker + '</strong></td>'
            + '<td style="color:#888;">' + cn + '</td>'
            + trendCell(t)
            + '<td>' + (t && t.dist120 != null ? (t.dist120 >= 0 ? '+' : '') + (t.dist120*100).toFixed(1) + '%' : '\u2014') + '</td>'
            + '<td>' + (t && t.mom_pct != null ? Math.round(t.mom_pct) : '\u2014') + '</td>'
            + L(sigCell)
            + L(changeCell)
            + L(confCell)
            + L(flagsCell)
            + '<td>' + fmtPrice(r.close_price, r.market) + '</td>'
            + '<td style="text-align:right;">' + fmtMcap(r.market_cap, r.market) + '</td>'
            + L('<td style="color:#888;">' + ((r.best_strategy||'').replace(/^S\d+\s*/,'')) + '</td>')
            + L(scoreBar(r.score))
            + L('<td>' + fmtNum(r.cagr) + '%</td>')
            + L('<td>' + fmtNum(r.sharpe, 2) + '</td>')
            + L('<td>' + (r.current_signal_days != null ? r.current_signal_days + 'd' : '\u2014') + '</td>')
            + '<td>' + fmtNum(r.rsi) + '</td>'
            + '<td>' + fmtNum(r.adx) + '</td>'
            + '</tr>';
    }).join('');

    // RSI distribution histogram
    var rsiVals = sorted.map(r => r.rsi).filter(v => v != null && !isNaN(v));
    if (typeof Plotly !== 'undefined' && rsiVals.length > 5) {
        Plotly.react('rsi-histogram', [{
            x: rsiVals, type: 'histogram',
            xbins: { start: 0, end: 100, size: 5 },
            marker: { color: 'rgba(88,166,255,0.5)', line: { color: 'rgba(88,166,255,0.8)', width: 1 } },
            hovertemplate: 'RSI %{x}: %{y} tickers<extra></extra>'
        }], {
            margin: { t: 8, b: 28, l: 32, r: 8 },
            paper_bgcolor: 'transparent', plot_bgcolor: 'transparent',
            xaxis: { range: [0, 100], dtick: 20, color: '#8b949e', gridcolor: '#21262d', title: { text: 'RSI', font: { size: 10 } } },
            yaxis: { color: '#8b949e', gridcolor: '#21262d' },
            shapes: [
                { type: 'line', x0: 30, x1: 30, y0: 0, y1: 1, yref: 'paper', line: { color: '#3fb950', width: 1, dash: 'dot' } },
                { type: 'line', x0: 70, x1: 70, y0: 0, y1: 1, yref: 'paper', line: { color: '#f85149', width: 1, dash: 'dot' } }
            ],
            annotations: [
                { x: 30, y: 1, yref: 'paper', text: 'Oversold', showarrow: false, font: { size: 9, color: '#3fb950' }, yanchor: 'bottom' },
                { x: 70, y: 1, yref: 'paper', text: 'Overbought', showarrow: false, font: { size: 9, color: '#f85149' }, yanchor: 'bottom' }
            ]
        }, { displayModeBar: false });
        document.getElementById('rsi-histogram').style.display = '';
    } else {
        document.getElementById('rsi-histogram').style.display = 'none';
    }
}

function sortTable(col) {
    if (sortCol === col) sortAsc = !sortAsc;
    else { sortCol = col; sortAsc = false; }
    renderTable();
}

// ── TIMELINE VIEW ──
function renderTimeline() {
    if (!allData.length) {
        document.getElementById('timeline-container').innerHTML =
            '<div class="empty-msg"><h3>No data for selected filters</h3></div>';
        return;
    }

    if (!flipsMode) {
        // Single date mode - timeline not useful
        document.getElementById('timeline-container').innerHTML =
            '<div class="empty-msg"><h3>Timeline shows multi-day flip data. Check "Flips only" to view.</h3></div>';
        document.getElementById('timeline-count').textContent = '';
        return;
    }

    // Flips mode: show flips as a date x ticker grid using flip_date
    const flipped = allData.filter(r => r.flip_date != null);
    if (!flipped.length) {
        document.getElementById('timeline-container').innerHTML =
            '<div class="empty-msg"><h3>No signal changes in the lookback window</h3></div>';
        document.getElementById('timeline-count').textContent = '';
        return;
    }

    const dates = [...new Set(flipped.map(r => r.flip_date))].sort();
    const tickerScores = {};
    flipped.forEach(r => {
        if (!tickerScores[r.ticker] || (r.score||0) > (tickerScores[r.ticker]||0)) {
            tickerScores[r.ticker] = r.score || 0;
        }
    });
    let tickers = Object.keys(tickerScores).sort((a, b) => (tickerScores[b] || 0) - (tickerScores[a] || 0));
    if (tickers.length > 50) tickers = tickers.slice(0, 50);

    document.getElementById('timeline-count').textContent =
        tickers.length + ' tickers with flips \u00D7 ' + dates.length + ' days';

    // Build lookup: ticker+flip_date -> {flip, score}
    const flipLookup = {};
    var maxScore = 1;
    flipped.forEach(r => {
        flipLookup[r.ticker+'|'+r.flip_date] = { flip: r.flip_to, score: r.score || 0 };
        if ((r.score || 0) > maxScore) maxScore = r.score;
    });

    let html = '<table class="timeline-grid"><thead><tr><th class="ticker-cell">Ticker</th>';
    dates.forEach(d => { html += '<th>'+d.slice(5)+'</th>'; });
    html += '</tr></thead><tbody>';

    tickers.forEach(t => {
        html += '<tr><td class="ticker-cell" onclick="showTickerDetail(\''+t+'\')" style="cursor:pointer;">'+t+'</td>';
        dates.forEach(d => {
            const entry = flipLookup[t+'|'+d];
            let cls = 'cell-empty', opacity = '';
            if (entry) {
                cls = entry.flip === 'BUY' ? 'cell-buy cell-flip' : 'cell-sell cell-flip';
                var op = 0.35 + 0.65 * (entry.score / maxScore);
                opacity = ' style="opacity:' + op.toFixed(2) + ';"';
            }
            const title = entry ? (t+' '+d+' flip to '+entry.flip+' (score '+entry.score.toFixed(1)+')') : '';
            html += '<td><div class="timeline-cell '+cls+'"'+opacity+' title="'+title+'"></div></td>';
        });
        html += '</tr>';
    });
    html += '</tbody></table>';
    document.getElementById('timeline-container').innerHTML = html;
}

// ── DETAIL VIEW ──
function onTickerInput(val) {
    const ac = document.getElementById('autocomplete');
    if (!val || val.length < 1) { ac.style.display = 'none'; return; }
    const upper = val.toUpperCase();
    const matches = knownTickers.filter(t => t.toUpperCase().startsWith(upper)).slice(0, 10);
    if (!matches.length) { ac.style.display = 'none'; return; }
    ac.innerHTML = matches.map(t => {
        const cn = companyNames[t] ? ' <span style="color:#888;">'+companyNames[t]+'</span>' : '';
        return '<div onclick="selectTicker(\''+t+'\')">'+t+cn+'</div>';
    }).join('');
    ac.style.display = 'block';
}

function selectTicker(t) {
    document.getElementById('detail-ticker').value = t;
    document.getElementById('autocomplete').style.display = 'none';
    loadDetail();
}

function showTickerDetail(t) {
    document.getElementById('detail-ticker').value = t;
    switchView('detail');
    loadDetail();
}

async function loadDetail() {
    const ticker = document.getElementById('detail-ticker').value.trim().toUpperCase();
    if (!ticker) return;
    document.getElementById('autocomplete').style.display = 'none';

    const container = document.getElementById('detail-content');
    container.innerHTML = '<div class="empty-msg"><h3>Loading...</h3></div>';

    try {
        const res = await fetch('/api/signals/ticker/' + encodeURIComponent(ticker));
        const data = await res.json();

        if (!data.snapshots || !data.snapshots.length) {
            container.innerHTML = '<div class="empty-msg"><h3>No data found for ' + ticker + '</h3><p>Make sure this ticker has been collected.</p></div>';
            return;
        }

        const stats = data.stats || {};
        const latest = data.snapshots[data.snapshots.length - 1];
        const cn = stats.company_name || companyNames[ticker] || '';
        const sigClass = stats.current_signal === 'BUY' ? 'signal-buy' : 'signal-sell';
        const market = stats.market || (ticker.endsWith('.KS') || ticker.endsWith('.KQ') ? 'KR' : 'US');

        let html = '<div class="detail-header">'
            + '<div><div class="ticker-name">'+ticker+'</div><div class="company">'+cn+'</div></div>'
            + '<div><span class="signal-badge '+sigClass+'" style="font-size:16px;padding:6px 14px;">'+stats.current_signal+'</span></div>'
            + '<div class="detail-stat"><div class="val">'+fmtPrice(latest.close_price, market)+'</div><div class="lbl">Price</div></div>'
            + '<div class="detail-stat"><div class="val">'+(stats.current_duration != null ? stats.current_duration+'d' : '\u2014')+'</div><div class="lbl">Duration</div></div>'
            + '<div class="detail-stat"><div class="val">'+fmtNum(stats.avg_score)+'</div><div class="lbl">Avg Score</div></div>'
            + '<div class="detail-stat"><div class="val">'+stats.total_flips+'</div><div class="lbl">Flips</div></div>'
            + '<div class="detail-stat"><div class="val">'+stats.buy_days+'</div><div class="lbl">BUY Days</div></div>'
            + '<div class="detail-stat"><div class="val">'+stats.sell_days+'</div><div class="lbl">SELL Days</div></div>'
            + '</div>';

        html += '<div id="detail-chart"></div>';

        // Inflection events table
        if (data.inflections && data.inflections.length) {
            html += '<div class="detail-section-title">Inflection Events ('+data.inflections.length+')</div>';
            html += '<table class="data-table"><thead><tr><th>Date</th><th>From</th><th>To</th><th>Price</th><th>RSI</th><th>ADX</th><th>MACD</th></tr></thead><tbody>';
            data.inflections.slice().reverse().forEach(e => {
                const fromCls = e.from_signal === 'BUY' ? 'signal-buy' : 'signal-sell';
                const toCls = e.to_signal === 'BUY' ? 'signal-buy' : 'signal-sell';
                html += '<tr><td>'+e.date+'</td>'
                    + '<td><span class="signal-badge '+fromCls+'">'+e.from_signal+'</span></td>'
                    + '<td><span class="signal-badge '+toCls+'">'+e.to_signal+'</span></td>'
                    + '<td>'+fmtPrice(e.close_price, market)+'</td>'
                    + '<td>'+fmtNum(e.rsi)+'</td><td>'+fmtNum(e.adx)+'</td><td>'+fmtNum(e.macd,2)+'</td></tr>';
            });
            html += '</tbody></table>';
        }

        container.innerHTML = html;

        // Render Plotly chart
        const snaps = data.snapshots;
        const dates = snaps.map(s => s.date);
        const prices = snaps.map(s => s.close_price);

        // Build signal regions for background shading
        const shapes = [];
        let regionStart = 0;
        for (let i = 1; i <= snaps.length; i++) {
            if (i === snaps.length || snaps[i].signal !== snaps[regionStart].signal) {
                shapes.push({
                    type: 'rect', xref: 'x', yref: 'paper',
                    x0: dates[regionStart], x1: dates[i-1], y0: 0, y1: 1,
                    fillcolor: snaps[regionStart].signal === 'BUY'
                        ? 'rgba(0,230,118,0.07)' : 'rgba(255,23,68,0.07)',
                    line: {width: 0}
                });
                regionStart = i;
            }
        }

        // Add vertical lines at inflection points
        if (data.inflections) {
            data.inflections.forEach(e => {
                shapes.push({
                    type: 'line', xref: 'x', yref: 'paper',
                    x0: e.date, x1: e.date, y0: 0, y1: 1,
                    line: {color: '#f0883e', width: 1, dash: 'dot'}
                });
            });
        }

        Plotly.newPlot('detail-chart', [{
            x: dates, y: prices, type: 'scatter', mode: 'lines',
            name: 'Close', line: {color: '#58a6ff', width: 2}
        }], {
            paper_bgcolor: '#0d1117', plot_bgcolor: '#0d1117',
            font: {color: '#8b949e'},
            margin: {t: 20, r: 20, b: 40, l: 60},
            xaxis: {gridcolor: '#1a2a44', title: ''},
            yaxis: {gridcolor: '#1a2a44', title: market === 'KR' ? 'Price (\u20A9)' : 'Price ($)'},
            shapes: shapes,
            hovermode: 'x unified'
        }, {responsive: true});

    } catch(e) {
        container.innerHTML = '<div class="empty-msg"><h3>Error loading data</h3><p>'+e.message+'</p></div>';
    }
}

// Close autocomplete on outside click
document.addEventListener('click', function(e) {
    if (!e.target.closest('.detail-search')) {
        document.getElementById('autocomplete').style.display = 'none';
    }
});

// ── Health Dashboard ──
function toggleHealth() {
    healthExpanded = !healthExpanded;
    document.getElementById('health-grid').style.display = healthExpanded ? 'grid' : 'none';
    document.getElementById('health-toggle').innerHTML = healthExpanded ? '&#9650;' : '&#9660;';
}

async function refreshHealth() {
    try {
        const res = await fetch('/api/signals/health');
        const h = await res.json();
        renderHealth(h);
    } catch(e) {}
}

function renderHealth(h) {
    const dot = document.getElementById('health-dot');
    const summary = document.getElementById('health-summary');

    const usGaps = (h.data_gaps?.US || []).length;
    const krGaps = (h.data_gaps?.KR || []).length;
    const totalGaps = usGaps + krGaps;
    const failedToday = (h.failed_tickers_today || []).length;
    const anyLocked = h.lock_status?.US?.locked || h.lock_status?.KR?.locked;

    if (totalGaps <= 2 && failedToday === 0 && !anyLocked) {
        dot.className = 'status-dot ok';
        summary.textContent = '— All systems nominal';
    } else if (totalGaps > 10 || failedToday > 10) {
        dot.className = 'status-dot'; dot.style.background = '#f85149';
        summary.textContent = '— Issues detected';
    } else {
        dot.className = 'status-dot running';
        summary.textContent = '— Minor issues';
    }

    // Coverage
    const covUS = h.coverage?.US ?? 0;
    const covKR = h.coverage?.KR ?? 0;
    const avgCov = Math.round((covUS + covKR) / 2);
    const covEl = document.getElementById('hc-cov');
    covEl.textContent = avgCov + '%';
    covEl.className = 'hc-value ' + (avgCov >= 95 ? 'health-ok' : avgCov >= 80 ? 'health-warn' : 'health-err');
    document.getElementById('hc-cov-bars').innerHTML = covBar('US', covUS) + covBar('KR', covKR);

    // Gaps
    const gapEl = document.getElementById('hc-gaps');
    gapEl.textContent = totalGaps === 0 ? 'None' : totalGaps + ' gaps';
    gapEl.className = 'hc-value ' + (totalGaps === 0 ? 'health-ok' : 'health-warn');
    document.getElementById('hc-gaps-d').textContent = 'US: ' + usGaps + ' | KR: ' + krGaps;

    // Failed
    const failEl = document.getElementById('hc-fail');
    failEl.textContent = failedToday;
    failEl.className = 'hc-value ' + (failedToday === 0 ? 'health-ok' : 'health-warn');
    const retried = (h.failed_tickers_today || []).filter(f => f.retry_count > 0).length;
    const recovered = (h.failed_tickers_today || []).filter(f => f.retry_success).length;
    document.getElementById('hc-fail-d').textContent = retried > 0
        ? retried + ' retried, ' + recovered + ' recovered' : 'No failures';

    // Locks
    const lockEl = document.getElementById('hc-lock');
    lockEl.textContent = anyLocked ? 'Active' : 'Clear';
    lockEl.className = 'hc-value ' + (anyLocked ? 'health-warn' : 'health-ok');
    let lockParts = [];
    for (const m of ['US','KR']) {
        const ls = h.lock_status?.[m];
        if (ls?.locked) lockParts.push(m + ' (' + (ls.age_minutes||0).toFixed(0) + 'm)');
    }
    document.getElementById('hc-lock-d').textContent = lockParts.length ? lockParts.join(', ') : 'No active locks';

    // Audit
    const a = h.latest_audit;
    const auditEl = document.getElementById('hc-audit');
    if (a) {
        auditEl.textContent = a.audit_date;
        auditEl.className = 'hc-value';
        document.getElementById('hc-audit-d').textContent = a.status + ' (' + a.audit_type + ')';
    } else {
        auditEl.textContent = 'Never';
        auditEl.className = 'hc-value health-warn';
        document.getElementById('hc-audit-d').textContent = '';
    }

    // Collection health
    const ch = h.collection_health || {};
    document.getElementById('hc-runs').textContent = (ch.last_7_days_runs || 0) + ' runs';
    document.getElementById('hc-runs-d').textContent =
        'Avg ' + (ch.avg_duration_secs || 0).toFixed(0) + 's | '
        + (ch.avg_fail_rate_pct || 0).toFixed(1) + '% fail rate';
}

function covBar(label, pct) {
    const cls = pct >= 95 ? 'high' : pct >= 80 ? 'med' : 'low';
    return '<div style="display:flex;align-items:center;gap:6px;margin-top:3px;">'
        + '<span style="font-size:10px;color:#888;width:18px;">' + label + '</span>'
        + '<div class="cov-bar-bg" style="flex:1;">'
        + '<div class="cov-bar ' + cls + '" style="width:' + Math.max(pct, 1) + '%;"></div>'
        + '</div>'
        + '<span style="font-size:10px;color:#888;">' + pct.toFixed(1) + '%</span>'
        + '</div>';
}
</script>
</body>
</html>"""


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def index(path=""):
    return PAGE_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}

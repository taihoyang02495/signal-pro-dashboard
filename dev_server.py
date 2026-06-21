"""
dev_server.py — Local development server combining all Vercel serverless functions.
Mirrors vercel.json routing so you can develop without `vercel login`.

Usage:  python dev_server.py [--port 3000]
"""
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from flask import Flask, send_from_directory

# ── Import the API app (has all /api/* routes) ────────────────────────
from api.api import app

# ── Import page HTML from index modules ───────────────────────────────
from api.signals_index import PAGE_HTML as SIGNALS_HTML
from api.dashboard_index import PAGE_HTML as DASHBOARD_HTML
from api.holdings_index import PAGE_HTML as HOLDINGS_HTML
from api.ticker_index import PAGE_HTML as TICKER_HTML


# ── Page routes (mirrors vercel.json) ─────────────────────────────────
@app.route("/")
def page_signals_root():
    return SIGNALS_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}


@app.route("/signals")
def page_signals():
    return SIGNALS_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}


@app.route("/dashboard")
def page_dashboard():
    return DASHBOARD_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}


@app.route("/holdings")
def page_holdings():
    return HOLDINGS_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}


@app.route("/ticker")
def page_ticker():
    return TICKER_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}


# ── Static files ──────────────────────────────────────────────────────
@app.route("/static/<path:filename>")
def static_files(filename):
    return send_from_directory("static", filename)


# ── Run ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Signal Pro Dashboard — local dev server")
    parser.add_argument("--port", type=int, default=3000, help="Port (default: 3000)")
    args = parser.parse_args()

    # Load Turso env vars from .vercel/.env.development.local if present
    env_file = os.path.join(os.path.dirname(__file__), ".vercel", ".env.development.local")
    if os.path.exists(env_file):
        with open(env_file) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, val = line.partition("=")
                    val = val.strip('"').strip("'")
                    os.environ.setdefault(key, val)

    print(f"\n  Signal Pro Dashboard — http://localhost:{args.port}")
    print(f"  Pages:  /  /signals  /dashboard  /holdings  /ticker")
    print(f"  API:    /api/signals/init  /api/health  ...\n")

    app.run(host="0.0.0.0", port=args.port, debug=True)

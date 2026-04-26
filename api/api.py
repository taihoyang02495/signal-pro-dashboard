"""
api.py — Unified API: all Signal Pro endpoints in a single Flask app.
Consolidates: signals_api, scanner_api, ticker_api, batch_api.
Heavy modules (signal_pro, yfinance, numpy) are lazy-imported inside
handlers to keep Vercel cold-start fast.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify, request, Response
from datetime import date, datetime, timedelta

from lib.turso_db import (
    query_snapshots, query_inflections, query_ticker_history,
    query_summary, query_available_dates, query_snapshots_with_flips,
    query_snapshots_with_research,
    query_health_summary, read_progress, query_best_strategy_ranking,
    execute, _rows_to_dicts,
    list_reports, get_report,
    query_ticker_full,
    save_chart_cache, load_chart_cache,
)
from lib.batch_signal import (
    _map_signal, US_COMPANY_NAMES, KR_COMPANY_NAMES,
    compute_signal_series, detect_transitions,
    generate_inflection_chart, fig_to_base64,
    build_chart_result,
)
from lib.helpers import _safe, serialize_result
from lib.universe_builder import get_universe, US_NAMES, KR_NAMES

app = Flask(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
#  SIGNALS ENDPOINTS  (from signals_api.py)
# ═══════════════════════════════════════════════════════════════════════════════

# ── GET /api/signals/daily ──────────────────────────────────────────────────
@app.route("/api/signals/daily")
def signals_daily():
    try:
        market = request.args.get("market", "ALL").upper()
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        signal = request.args.get("signal")

        rows = query_snapshots(
            market=market,
            start_date=start_date,
            end_date=end_date,
            signal=signal,
        )
        return jsonify(rows)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/inflections ────────────────────────────────────────────
@app.route("/api/signals/inflections")
def signals_inflections():
    try:
        market = request.args.get("market", "ALL").upper()
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        direction = request.args.get("direction")

        rows = query_inflections(
            market=market,
            start_date=start_date,
            end_date=end_date,
            direction=direction,
        )
        return jsonify(rows)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/ticker?ticker=AAPL ─────────────────────────────────────
@app.route("/api/signals/ticker/<path:tkr>")
@app.route("/api/signals/ticker")
def signals_ticker(tkr=None):
    try:
        ticker = (tkr or request.args.get("ticker", "")).strip().upper()
        if not ticker:
            return jsonify({"error": "No ticker provided"}), 400

        data = query_ticker_history(ticker=ticker)
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/init ───────────────────────────────────────────────────
@app.route("/api/signals/init")
def signals_init():
    """Combined endpoint: summary + available dates + company names in one call."""
    try:
        market = request.args.get("market", "ALL").upper()
        summary = query_summary()
        dates = query_available_dates(market=market, limit=20)
        names = dict(KR_COMPANY_NAMES)
        names.update(US_COMPANY_NAMES)
        return jsonify({
            "summary": summary,
            "available_dates": dates,
            "company_names": names,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/summary ────────────────────────────────────────────────
@app.route("/api/signals/summary")
def signals_summary():
    try:
        data = query_summary()
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/available-dates ────────────────────────────────────────
@app.route("/api/signals/available-dates")
def signals_available_dates():
    try:
        market = request.args.get("market", "ALL").upper()
        limit = int(request.args.get("limit", 20))

        dates = query_available_dates(market=market, limit=limit)
        return jsonify(dates)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/daily-with-flips ───────────────────────────────────────
@app.route("/api/signals/daily-with-flips")
def signals_daily_with_flips():
    try:
        ref_date = request.args.get("ref_date")
        market = request.args.get("market", "ALL").upper()
        flip_days = int(request.args.get("flip_days", 10))

        if not ref_date:
            ref_date = date.today().strftime("%Y-%m-%d")

        rows = query_snapshots_with_flips(
            ref_date=ref_date,
            market=market,
            lookback_biz_days=flip_days,
        )
        return jsonify(rows)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/daily-digest ───────────────────────────────────────────
# screening_v3 / Path G — pre-rendered markdown digest for Cowork's
# 06:00 HKT WebFetch task. Joins daily_snapshots + enriched_snapshots +
# inflection_events; ships YAML frontmatter (so Cowork can detect
# `actionable: true` without parsing the body) followed by the human-
# readable digest body. Cached 1h on the Vercel CDN — Cowork only fetches
# once per day, but the cache shields the DB if the user hits the URL.
def _digest_fmt_mcap(v) -> str:
    if not v:
        return "—"
    if v >= 1e12:
        return f"${v/1e12:.1f}T"
    if v >= 1e9:
        return f"${v/1e9:.1f}B"
    if v >= 1e6:
        return f"${v/1e6:.0f}M"
    return f"${v:.0f}"


def _digest_fmt_num(v, digits: int = 2) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def _digest_render_research_block(row: dict) -> str:
    """Render one ticker's research block from a merged snapshot+enrichment row.

    Mirrors scripts/preliminary_research.py::render_block() shape so the
    digest stays format-stable with screening_v2's local renderer. The
    fields here are denormalized (already merged into the row) rather
    than nested under "valuation".
    """
    flag = row.get("confidence_flag")
    if not flag or flag == "RESEARCH_UNAVAILABLE":
        return "**Preliminary research**: RESEARCH_UNAVAILABLE — manual research required"

    lines = [f"**Preliminary research** ({flag})", ""]
    lines.append(f"- *Moat*: {row.get('moat') or '—'}")
    lines.append(f"- *Growth driver*: {row.get('growth_driver') or '—'}")

    val_parts = []
    fwd_pe = row.get("fwd_pe")
    if fwd_pe is not None:
        peer = (
            f" (peers {row['peer_pe_median']:.1f}x)"
            if row.get("peer_pe_median") is not None else ""
        )
        # fwd_pe_5y_median column actually carries trailing P/E (yfinance
        # gap documented in preliminary_research_enrichment._research_to_row).
        ttm = (
            f", TTM {row['fwd_pe_5y_median']:.1f}x"
            if row.get("fwd_pe_5y_median") is not None else ""
        )
        val_parts.append(f"fwd P/E {fwd_pe:.1f}x{peer}{ttm}")
    if row.get("pb") is not None:
        val_parts.append(f"P/B {row['pb']:.1f}")
    if row.get("fcf_yield") is not None:
        val_parts.append(f"FCF yield {row['fcf_yield'] * 100:.1f}%")
    if row.get("peg") is not None:
        val_parts.append(f"PEG {row['peg']:.1f}")
    lines.append(f"- *Valuation*: {'; '.join(val_parts) if val_parts else '—'}")

    cats = row.get("catalysts") or []
    lines.append(f"- *Catalysts (3–6 mo)*: {'; '.join(cats) if cats else '—'}")
    return "\n".join(lines)


@app.route("/api/signals/daily-digest")
def signals_daily_digest():
    try:
        market = request.args.get("market", "US").upper()
        ref_date = request.args.get("ref_date") or date.today().strftime("%Y-%m-%d")
        flip_days = int(request.args.get("flip_days", 10))

        rows = query_snapshots_with_research(
            ref_date=ref_date,
            market=market,
            lookback_biz_days=flip_days,
        )
        # Today's flips only — historical-context rows (flip in prior
        # business days) get filtered out so the digest matches the
        # screening_v2 "1-business-day window" semantics.
        flips = [
            r for r in rows
            if r.get("flip_date") == ref_date and r.get("flip_from") is not None
        ]
        flips.sort(key=lambda r: (r.get("score") or 0), reverse=True)

        ok = sum(1 for r in flips if r.get("confidence_flag") == "RESEARCH_OK")
        partial = sum(1 for r in flips if r.get("confidence_flag") == "RESEARCH_PARTIAL")
        unavail = len(flips) - ok - partial
        actionable = len(flips) > 0
        generated_at = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")

        # ── YAML frontmatter (machine-parseable for Cowork) ──
        frontmatter = (
            "---\n"
            f"ref_date: {ref_date}\n"
            f"market: {market}\n"
            f"flip_count: {len(flips)}\n"
            f"ok_count: {ok}\n"
            f"partial_count: {partial}\n"
            f"unavailable_count: {unavail}\n"
            f"actionable: {'true' if actionable else 'false'}\n"
            f"generated_at: {generated_at}\n"
            "---\n\n"
        )

        # ── Body ──
        if not flips:
            body = (
                f"# Daily Screening — {ref_date}\n\n"
                f"_Generated {generated_at} by signal-pro-dashboard · market: {market}_\n\n"
                f"**No flips on {ref_date}.** Nothing actionable today.\n"
            )
        else:
            header = (
                f"# Daily Screening — {ref_date}\n\n"
                f"_Generated {generated_at} by signal-pro-dashboard · "
                f"market: {market} · flip window: 1 business day_\n\n"
                f"**{len(flips)} {market} flip(s)** on {ref_date}, sorted by score desc.\n\n"
                f"_Research coverage: {ok}/{len(flips)} OK · "
                f"{partial}/{len(flips)} partial · "
                f"{unavail}/{len(flips)} unavailable "
                f"(vendor: yfinance + Claude moat reads when ANTHROPIC_API_KEY is set)_\n\n"
                "---\n\n"
                "## Flips\n\n"
            )
            table_lines = [
                "| Ticker | Name | Flip | Date | Price | Mkt Cap | Strategy | Score |",
                "|---|---|---|---|---:|---:|---|---:|",
            ]
            for r in flips:
                ticker = r["ticker"]
                name = (r.get("company_name") or "")[:28]
                flip = f"{r.get('flip_from') or '?'} → {r.get('flip_to') or '?'}"
                fdate = r.get("flip_date") or "—"
                price = f"${r['close_price']:.2f}" if r.get("close_price") else "—"
                mcap = _digest_fmt_mcap(r.get("market_cap"))
                strat = r.get("best_strategy") or "—"
                score = _digest_fmt_num(r.get("score"), 1)
                table_lines.append(
                    f"| **{ticker}** | {name} | {flip} | {fdate} | "
                    f"{price} | {mcap} | {strat} | {score} |"
                )
            blocks = []
            for r in flips:
                ticker = r["ticker"]
                flip = f"{r.get('flip_from') or '?'} → {r.get('flip_to') or '?'}"
                blocks.append(f"\n#### {ticker} — {flip}\n\n{_digest_render_research_block(r)}")
            body = header + "\n".join(table_lines) + "\n" + "\n".join(blocks) + "\n"

        # mimetype="text/markdown" — Flask appends "; charset=utf-8" itself.
        return Response(
            frontmatter + body,
            mimetype="text/markdown",
            headers={"Cache-Control": "public, max-age=3600, s-maxage=3600"},
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/health ─────────────────────────────────────────────────
@app.route("/api/signals/health")
def signals_health():
    try:
        data = query_health_summary()
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/company-names ──────────────────────────────────────────
@app.route("/api/signals/company-names")
def signals_company_names():
    try:
        names = dict(KR_COMPANY_NAMES)
        names.update(US_COMPANY_NAMES)
        return jsonify(names)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/progress ───────────────────────────────────────────────
@app.route("/api/signals/progress")
def signals_progress():
    try:
        us_progress = read_progress("US")
        kr_progress = read_progress("KR")

        # Determine if collection is active based on progress status
        us_collecting = (us_progress or {}).get("status") == "running"
        kr_collecting = (kr_progress or {}).get("status") == "running"

        return jsonify({
            "US": {"collecting": us_collecting, "progress": us_progress},
            "KR": {"collecting": kr_collecting, "progress": kr_progress},
            "any_collecting": us_collecting or kr_collecting,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── POST /api/signals/collect ────────────────────────────────────────────────
@app.route("/api/signals/collect", methods=["POST"])
def signals_collect():
    """Trigger signal collection via GitHub Actions workflow_dispatch.

    Checks data freshness first. If today's data already exists,
    returns already_collected info. Otherwise triggers the appropriate
    GitHub Actions workflow(s) and returns immediately.
    """
    import urllib.request
    import urllib.error
    import json as _json

    try:
        data = request.get_json(force=True) if request.data else {}
        market = str(data.get("market", "ALL")).upper()
        force = bool(data.get("force", False))

        if market not in ("US", "KR", "ALL"):
            return jsonify({"error": "Invalid market. Use US, KR, or ALL"}), 400

        # Check if collection is already running
        from lib.turso_db import is_market_collecting
        if market == "ALL":
            if is_market_collecting("US") or is_market_collecting("KR"):
                return jsonify({"error": "Collection already in progress"}), 409
        else:
            if is_market_collecting(market):
                return jsonify({"error": f"{market} collection already in progress"}), 409

        # Check freshness
        summary = query_summary()
        today = date.today().strftime("%Y-%m-%d")
        latest_dates = summary.get("latest_data_dates", {})
        ticker_counts = summary.get("ticker_counts", {})

        markets_to_collect = []
        already_fresh = []

        target_markets = ["US", "KR"] if market == "ALL" else [market]
        for mkt in target_markets:
            mkt_date = latest_dates.get(mkt)
            mkt_count = ticker_counts.get(mkt, 0)
            if mkt_date == today and mkt_count > 0 and not force:
                already_fresh.append({
                    "market": mkt, "date": mkt_date,
                    "ticker_count": mkt_count,
                })
            else:
                markets_to_collect.append(mkt)

        if not markets_to_collect:
            return jsonify({
                "already_collected": True,
                "fresh_markets": already_fresh,
                "message": "Today's data already exists for all requested markets",
            })

        # Trigger GitHub Actions workflow_dispatch
        github_token = os.environ.get("GITHUB_TOKEN", "")
        github_repo = os.environ.get("GITHUB_REPO", "taihoyang02495/signal-pro-dashboard")

        if not github_token:
            return jsonify({"error": "GITHUB_TOKEN not configured"}), 500

        triggered = []
        errors = []
        workflow_map = {"US": "collect-us.yml", "KR": "collect-kr.yml"}

        for mkt in markets_to_collect:
            url = (f"https://api.github.com/repos/{github_repo}"
                   f"/actions/workflows/{workflow_map[mkt]}/dispatches")
            payload = _json.dumps({
                "ref": "main",
                "inputs": {"force": str(force).lower()},
            }).encode("utf-8")
            req = urllib.request.Request(
                url, data=payload,
                headers={
                    "Accept": "application/vnd.github.v3+json",
                    "Authorization": f"Bearer {github_token}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            try:
                resp = urllib.request.urlopen(req, timeout=10)
                if resp.status in (200, 204):
                    triggered.append(mkt)
                else:
                    errors.append(f"{mkt}: HTTP {resp.status}")
            except urllib.error.HTTPError as e:
                errors.append(f"{mkt}: {e.code} {e.reason}")
            except Exception as e:
                errors.append(f"{mkt}: {str(e)}")

        if not triggered and errors:
            return jsonify({"error": "Failed to trigger collection",
                            "details": errors}), 502

        return jsonify({
            "triggered": True,
            "markets": triggered,
            "already_fresh": already_fresh,
            "errors": errors if errors else None,
            "message": f"Collection triggered for {', '.join(triggered)} via GitHub Actions",
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/signals/strategy-ranking ───────────────────────────────────────
@app.route("/api/signals/strategy-ranking")
def signals_strategy_ranking():
    try:
        date_str = request.args.get("date")
        market = request.args.get("market", "ALL")

        if not date_str:
            return jsonify({"error": "date parameter required"}), 400

        results = query_best_strategy_ranking(date_str=date_str, market=market)
        return jsonify(results)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
#  HEALTH + HOLDINGS ENDPOINTS  (from signals_api.py)
# ═══════════════════════════════════════════════════════════════════════════════

# ── GET /api/health ───────────────────────────────────────────────────────
@app.route("/api/health")
def health_check():
    try:
        from datetime import datetime
        rs = execute("SELECT 1")
        connected = bool(rs.rows and rs.rows[0][0] == 1)
        return jsonify({
            "status": "ok" if connected else "degraded",
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "database": "connected" if connected else "error",
        })
    except Exception as e:
        return jsonify({"status": "degraded", "error": str(e)}), 500


# ── GET /api/holdings/analyze ─────────────────────────────────────────────
@app.route("/api/holdings/analyze")
def holdings_analyze():
    try:
        tickers_str = request.args.get("tickers", "")
        ref_date = request.args.get("ref_date")

        if not tickers_str:
            return jsonify({"error": "No tickers provided"}), 400

        tickers = [t.strip().upper() for t in tickers_str.split(",") if t.strip()]
        if not tickers:
            return jsonify({"error": "No valid tickers"}), 400

        if not ref_date:
            dates = query_available_dates(limit=1)
            ref_date = dates[0] if dates else date.today().strftime("%Y-%m-%d")

        all_names = dict(KR_COMPANY_NAMES)
        all_names.update(US_COMPANY_NAMES)

        results = []
        failed = []

        # ── Bulk fetch: 2 HTTP requests instead of 2N ──────────────
        placeholders = ",".join("?" for _ in tickers)

        # 1. All snapshots for all tickers in one query
        rs_snap = execute(
            f"SELECT * FROM daily_snapshots WHERE ticker IN ({placeholders}) AND date = ?",
            list(tickers) + [ref_date])
        snap_lookup = {}
        for row in _rows_to_dicts(rs_snap):
            snap_lookup[row["ticker"]] = row

        # 2. All recent flips for all tickers in one query
        rs_flip = execute(
            f"SELECT ticker, date, from_signal, to_signal FROM inflection_events "
            f"WHERE ticker IN ({placeholders}) AND date BETWEEN date(?, '-14 days') AND ? "
            f"ORDER BY ticker, date DESC",
            list(tickers) + [ref_date, ref_date])
        flip_lookup = {}
        for row in _rows_to_dicts(rs_flip):
            if row["ticker"] not in flip_lookup:  # first = most recent
                flip_lookup[row["ticker"]] = row

        # ── Build results from lookup dicts ─────────────────────────
        for ticker in tickers:
            row_dict = snap_lookup.get(ticker)

            if row_dict:
                flip = flip_lookup.get(ticker)
                entry = {
                    "ticker": ticker,
                    "company_name": row_dict.get("company_name") or all_names.get(ticker, ""),
                    "signal": row_dict.get("signal", "---"),
                    "close": row_dict.get("close_price"),
                    "best_strategy": row_dict.get("best_strategy", "---"),
                    "score": row_dict.get("score"),
                    "cagr": row_dict.get("cagr"),
                    "sharpe": row_dict.get("sharpe"),
                    "sortino": row_dict.get("sortino"),
                    "max_dd": row_dict.get("max_dd"),
                    "win_rate": row_dict.get("win_rate"),
                    "rsi": row_dict.get("rsi"),
                    "adx": row_dict.get("adx"),
                    "macd": row_dict.get("macd"),
                    "macd_direction": row_dict.get("macd_direction"),
                    "ema20": row_dict.get("ema20"),
                    "ema50": row_dict.get("ema50"),
                    "ema200": row_dict.get("ema200"),
                    "ema_state": row_dict.get("ema_state"),
                    "current_signal_days": row_dict.get("current_signal_days"),
                    "current_signal_type": row_dict.get("current_signal_type"),
                    "market": row_dict.get("market"),
                    "source": "db",
                    "has_transition": flip is not None,
                    "flip_from": flip.get("from_signal") if flip else None,
                    "flip_to": flip.get("to_signal") if flip else None,
                    "flip_date": flip.get("date") if flip else None,
                }
                results.append(entry)
            else:
                results.append({
                    "ticker": ticker,
                    "company_name": all_names.get(ticker, ""),
                    "signal": "---",
                    "close": None,
                    "score": None,
                    "source": "not_found",
                    "has_transition": False,
                    "flip_from": None, "flip_to": None, "flip_date": None,
                    "market": "KR" if ticker.endswith((".KS", ".KQ")) else "US",
                })
                failed.append(ticker)

        return jsonify({
            "results": results, "charts": {}, "failed": failed,
            "ref_date": ref_date, "total": len(tickers),
            "found": len(tickers) - len(failed),
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
#  SCANNER ENDPOINTS  (from scanner_api.py)
# ═══════════════════════════════════════════════════════════════════════════════

# ── POST /api/scanner/generate-report ───────────────────────────────────────
@app.route("/api/scanner/generate-report", methods=["POST"])
def scanner_generate_report():
    try:
        data = request.get_json(force=True) if request.data else {}
        ref_date = data.get("ref_date")
        market = str(data.get("market", "ALL")).upper()
        lookback = int(data.get("lookback", 10))

        # Use latest available date if not specified
        if not ref_date:
            dates = query_available_dates(market=market, limit=1)
            ref_date = dates[0] if dates else date.today().strftime("%Y-%m-%d")

        # Query snapshots enriched with flip info
        rows = query_snapshots_with_flips(
            ref_date=ref_date,
            market=market,
            lookback_biz_days=lookback,
        )

        # Separate inflections from regular entries
        inflections = [r for r in rows if r.get("flip_from") is not None]
        total = len(rows)
        buy_count = sum(1 for r in rows if r.get("signal") == "BUY")
        sell_count = sum(1 for r in rows if r.get("signal") == "SELL")

        return jsonify({
            "status": "completed",
            "mode": "db-backed",
            "ref_date": ref_date,
            "market": market,
            "lookback": lookback,
            "total_tickers": total,
            "buy_count": buy_count,
            "sell_count": sell_count,
            "inflection_count": len(inflections),
            "rows": rows,
            "inflections": inflections,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/scanner/reports ────────────────────────────────────────────────
@app.route("/api/scanner/reports")
def scanner_reports():
    try:
        market = request.args.get("market")
        limit = int(request.args.get("limit", 50))

        reports = list_reports(market=market, limit=limit)
        return jsonify(reports)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/scanner/report?id=<filename> ───────────────────────────────────
@app.route("/api/scanner/report/<report_id>")
@app.route("/api/scanner/report")
def scanner_report(report_id=None):
    try:
        filename = (report_id or request.args.get("id", "")).strip()
        if not filename:
            return jsonify({"error": "No report id provided"}), 400

        # Security: reject path traversal attempts
        if ".." in filename or "/" in filename:
            return jsonify({"error": "Invalid filename"}), 400

        report = get_report(filename)
        if not report:
            return jsonify({"error": "Report not found"}), 404

        html = report.get("report_html", "")
        if not html:
            return jsonify({"error": "Report content is empty"}), 404

        return html, 200, {"Content-Type": "text/html"}
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── GET /api/scanner/chart/<ticker> ──────────────────────────────────────────
@app.route("/api/scanner/chart/<path:tkr>")
@app.route("/api/scanner/chart")
def scanner_chart(tkr=None):
    """4-panel matplotlib chart with past trading signals, DB-cached for speed."""
    try:
        ticker = (tkr or request.args.get("ticker", "")).strip().upper()
        if not ticker:
            return jsonify({"error": "No ticker provided"}), 400

        nocache = request.args.get("nocache", "").lower() in ("1", "true")

        # ── 1. Check DB cache first (instant return if fresh) ──
        if not nocache:
            cached = load_chart_cache(ticker)
            if cached:
                return jsonify({"chart": cached, "ticker": ticker, "cached": True})

        # ── 2. Get inflection events for transition yellow lines ──
        lookback = int(request.args.get("lookback", 10))
        rs = execute(
            "SELECT date, from_signal, to_signal FROM inflection_events "
            "WHERE ticker = ? ORDER BY date DESC LIMIT ?",
            [ticker, lookback],
        )
        inflection_rows = _rows_to_dicts(rs)
        transitions = [
            (row["date"], row["from_signal"], row["to_signal"])
            for row in inflection_rows
        ]

        # ── 3. Get past trading signals (buy/sell markers) from trade_log ──
        trade_rows = []
        try:
            tl_rs = execute(
                "SELECT trade_date, action, price, shares, pnl "
                "FROM trade_log "
                "WHERE ticker = ? AND date = ("
                "  SELECT MAX(date) FROM trade_log WHERE ticker = ?"
                ") ORDER BY trade_date ASC",
                [ticker, ticker],
            )
            trade_rows = [
                {"trade_date": r[0], "action": r[1], "price": r[2],
                 "shares": r[3], "pnl": r[4]}
                for r in tl_rs.rows
            ] if tl_rs.rows else []
        except Exception:
            pass  # trade_log may not exist yet; fall back to sparse markers

        # ── 4. Build chart result (yfinance OHLCV, no backtest) ──
        result = build_chart_result(
            ticker,
            transitions=transitions,
            trade_rows=trade_rows if trade_rows else None,
        )
        if result is None:
            return jsonify({"error": f"Insufficient data for {ticker}"}), 400

        # ── 5. Generate 4-panel matplotlib chart ──
        fig = generate_inflection_chart(result, transitions)
        chart_b64 = fig_to_base64(fig)

        # ── 6. Save to DB cache for fast subsequent loads ──
        try:
            save_chart_cache(ticker, chart_b64)
        except Exception:
            pass  # Cache save failure is non-critical

        return jsonify({"chart": chart_b64, "ticker": ticker, "cached": False})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ═══════════════════════════════════════════════════════════════════════════════
#  TICKER ENDPOINTS  (from ticker_api.py)
# ═══════════════════════════════════════════════════════════════════════════════

# ── POST /api/ticker/analyze ────────────────────────────────────────────────
@app.route("/api/ticker/analyze", methods=["POST"])
def ticker_analyze():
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
def ticker_batch():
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

        # Lazy import for cold-start performance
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
def ticker_quick(tkr=None):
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
def ticker_full(tkr=None):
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


# ═══════════════════════════════════════════════════════════════════════════════
#  BATCH ENDPOINTS  (from batch_api.py)
# ═══════════════════════════════════════════════════════════════════════════════

ALL_COMPANY_NAMES = {**US_NAMES, **KR_NAMES}


# ── POST /api/batch/scan-ticker ─────────────────────────────────────────────
@app.route("/api/batch/scan-ticker", methods=["POST"])
def batch_scan_ticker():
    data = request.get_json(force=True)
    ticker = data.get("ticker", "").strip().upper()
    if not ticker:
        return jsonify({"error": "No ticker provided"}), 400

    lookback = int(data.get("lookback", 10))
    years = float(data.get("years", 3))
    # Korean stocks trade at high nominal prices; default cash must be sufficient
    is_kr = ticker.endswith(".KS") or ticker.endswith(".KQ")
    default_cash = 100_000_000 if is_kr else 100_000
    cash = float(data.get("cash", default_cash))

    end_date_val = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")
    start_date_val = (date.today() - timedelta(
        days=int(years * 365.25))).strftime("%Y-%m-%d")

    try:
        # Lazy import for cold-start performance
        import numpy as np
        from lib.signal_pro import process_ticker

        result = process_ticker(
            ticker=ticker,
            initial_cash=cash,
            start_date=start_date_val,
            end_date=end_date_val,
            output_dir="/tmp",
            verbose=False,
            generate_charts=False,
        )
    except Exception as e:
        return jsonify({"ticker": ticker, "error": str(e)[:200]}), 200

    if result is None:
        return jsonify({"ticker": ticker, "error": "Insufficient data"}), 200

    # Compute signal series and detect transitions
    signal_series = compute_signal_series(result, lookback_days=lookback)
    transitions = detect_transitions(signal_series)

    snap = result.get("indicator_snapshot", {})

    # Generate chart for inflection stocks (those with transitions)
    chart_b64 = None
    if transitions:
        try:
            fig = generate_inflection_chart(result, transitions)
            chart_b64 = fig_to_base64(fig)
        except Exception:
            pass  # Chart generation is optional, don't fail the request

    import numpy as np

    resp = {
        "ticker": result["ticker"],
        "company": ALL_COMPANY_NAMES.get(ticker, ""),
        "close": _safe(result.get("close")),
        "signal": _map_signal(result.get("signal", "\u2014")),
        "best_strategy": result["best"]["label"],
        "cagr": _safe(result["best"]["cagr"]),
        "sharpe": _safe(result["best"]["sharpe"]),
        "sortino": _safe(result["best"]["sortino"]),
        "max_dd": _safe(result["best"]["max_dd"]),
        "win_rate": _safe(result["best"]["win_rate"]),
        "score": _safe(result["best"].get("score",
                       result["best"].get("composite_score", 0))),
        "has_transition": len(transitions) > 0,
        "transitions": [
            {
                "date": t[0].strftime("%Y-%m-%d") if hasattr(t[0], "strftime") else str(t[0]),
                "from_signal": t[1],
                "to_signal": t[2],
            }
            for t in transitions
        ],
        "indicator_snapshot": {
            k: _safe(v) if isinstance(v, (int, float, np.floating, np.integer)) else v
            for k, v in snap.items()
        },
        "signal_days": result.get("signal_duration", {}).get("current_signal_days", 0),
    }

    # Fetch market cap (lightweight, won't fail the request if unavailable)
    try:
        import yfinance as yf
        info = yf.Ticker(ticker).fast_info
        resp["market_cap"] = _safe(getattr(info, "market_cap", None))
    except Exception:
        resp["market_cap"] = None

    if chart_b64:
        resp["chart"] = chart_b64

    return jsonify(resp)


# ── GET /api/batch/universe ─────────────────────────────────────────────────
@app.route("/api/batch/universe")
def batch_universe():
    n = int(request.args.get("n", 100))
    market = request.args.get("market", "US").upper()

    data = get_universe(market)

    tickers = data["tickers"][:n]
    names = {t: data["names"].get(t, "") for t in tickers}

    return jsonify({
        "tickers": tickers,
        "names": names,
        "market": market,
        "total_available": data["total_available"],
        "resolved_count": data.get("resolved_count", 0),
        "built_at": data["built_at"],
        "from_cache": data["from_cache"],
    })

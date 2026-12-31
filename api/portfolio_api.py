"""
portfolio_api.py — read side of the checklist model portfolio (scripts/cmp_book.py writes).

  GET /api/portfolio/data?market=US|KR|TW|ALL
      nav + benchmark series, stats, holdings (joined with the latest checklist
      scores), fills, factor exposure, sector weights, alerts, decisions list
  GET /api/portfolio/checklist?market=US[&decision=<id>]
      the full checklist of a decision (latest by default)
  GET /api/portfolio/config, /api/portfolio/backfill?variant=regime|static&market=US|KR|TW
      the 5-year hypothetical backfill (files in cmp_data/, behind the site lock)
  GET /api/portfolio/lens
      investment-philosophy checks on the latest decision (scripts/cmp_lens.py, display only)
  POST /api/portfolio/warning-note  {market, ticker, onset_date, kind, followed, note}
      the owner's own record on a review warning: followed = "따름" | "무시" | ""

Read only, except warning-note (owner's memo on cmp_warnings; site lock applies).

Every table is cmp_* (the Phase 1 flip book's mp_* tables are separate).
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, Response, jsonify, request  # noqa: E402

from lib.turso_db import execute  # noqa: E402

app = Flask(__name__)
from lib import site_auth  # noqa: E402
site_auth.install(app, page=False)
MARKETS = ("US", "KR", "TW")


def _rows(sql, args=None):
    r = execute(sql, args or [])
    return [dict(zip(r.columns, row)) for row in r.rows]


def _meta(m):
    return {r["key"]: json.loads(r["value"]) if r["value"] else None
            for r in _rows("SELECT key, value FROM cmp_meta WHERE market=?", [m])}


def _checklist(m, decision=None):
    if decision:
        rows = _rows("SELECT * FROM cmp_checklist WHERE market=? AND decision_id=?", [m, decision])
    else:
        rows = _rows("SELECT * FROM cmp_checklist WHERE market=? ORDER BY decision_id DESC LIMIT 1", [m])
    if not rows:
        return None
    r = rows[0]
    r["payload"] = json.loads(r["payload"])
    return r


@app.route("/api/portfolio/data")
def portfolio_data():
    m = (request.args.get("market") or "US").upper()
    try:
        nav = _rows("SELECT date, nav, bench, cash, n, turnover, decision_id FROM cmp_nav "
                    "WHERE market=? ORDER BY date", [m])
        if m == "ALL":
            out = {"market": "ALL", "nav": nav, "meta": _meta("ALL"), "markets": {}}
            for mm in MARKETS:
                me = _meta(mm)
                out["markets"][mm] = {"stats": me.get("stats"), "benchmark": me.get("benchmark"),
                                      "last_session": me.get("last_session")}
            return jsonify(out)
        meta = _meta(m)
        pos = _rows("SELECT ticker, weight, units, entry_date, entry_px_raw, last_close_raw, ret_since_entry "
                    "FROM cmp_positions WHERE market=? ORDER BY weight DESC", [m])
        fills = _rows("SELECT decision_id, ticker, side, date, px_raw, value_frac, cost_frac, reason "
                      "FROM cmp_fills WHERE market=? ORDER BY date DESC, side DESC, ticker", [m])
        cl = _checklist(m)
        by_t = {r["ticker"]: r for r in (cl["payload"]["checklist"] if cl else [])}
        names = {}
        for d in _rows("SELECT payload FROM cmp_checklist WHERE market=?", [m]):
            for r in json.loads(d["payload"])["checklist"]:
                names.setdefault(r["ticker"], r)
        for p in pos:
            p["score"] = by_t.get(p["ticker"]) or names.get(p["ticker"])
        for f in fills:
            r = by_t.get(f["ticker"]) or names.get(f["ticker"]) or {}
            f["name"] = r.get("name")
        decs = _rows("SELECT decision_id, kind, asof, tech_asof, effective_session FROM cmp_checklist "
                     "WHERE market=? ORDER BY decision_id DESC", [m])
        preview = None
        if cl:
            top = [r for r in cl["payload"]["checklist"] if r.get("rank") is not None][:40]
            held = {p["ticker"] for p in pos}
            preview = {"decision_id": cl["decision_id"], "kind": cl["kind"], "asof": cl["asof"],
                       "tech_asof": cl["tech_asof"], "top": top,
                       "held_outside_top": [by_t[t] for t in held if t in by_t and (by_t[t].get("rank") or 999) > 40]}
        # v3 trend display (display only) for held and top-40 names, and the review-warning log
        try:
            from lib.turso_db import query_trend_states
            tr = query_trend_states(None, m)
            for p in pos:
                p["trend"] = tr.get(p["ticker"])
            for r in (preview or {}).get("top", []):
                r["trend"] = tr.get(r["ticker"])
        except Exception:  # noqa: BLE001
            pass
        try:
            warns = _rows("SELECT market, ticker, onset_date, kind, state, ret63, worst63, bench63, followed, note "
                          "FROM cmp_warnings WHERE market=? ORDER BY onset_date DESC LIMIT 200", [m])
        except Exception:  # noqa: BLE001  (table appears on the first cmp-book run after deploy)
            warns = []
        try:
            shadow = _rows("SELECT month, kind, asof, payload FROM trend_shadow_monthly WHERE market=? "
                           "ORDER BY month DESC, kind LIMIT 72", [m])
            for r in shadow:
                r["payload"] = json.loads(r["payload"]) if r["payload"] else None
        except Exception:  # noqa: BLE001  (table appears with the first completed month)
            shadow = []
        return jsonify({"market": m, "nav": nav, "meta": meta, "positions": pos, "fills": fills,
                        "decisions": decs, "checklist": preview, "warnings": warns,
                        "trend_shadow": shadow})
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": str(e)}), 500


CMP_DATA = os.path.join(os.path.dirname(__file__), "..", "cmp_data")


FOLLOWED = ("따름", "무시", "")


@app.route("/api/portfolio/warning-note", methods=["POST"])
def warning_note():
    """Owner's memo on one review warning. Only followed/note change."""
    b = request.get_json(silent=True) or {}
    m = str(b.get("market", "")).upper()
    followed = str(b.get("followed", "") or "")
    note = str(b.get("note", "") or "")[:500]
    keys = [str(b.get(k, "") or "") for k in ("ticker", "onset_date", "kind")]
    if m not in MARKETS or followed not in FOLLOWED or not all(keys):
        return jsonify({"error": "market, ticker, onset_date, kind required; followed = 따름|무시|''"}), 400
    try:
        r = execute("UPDATE cmp_warnings SET followed=?, note=? "
                    "WHERE market=? AND ticker=? AND onset_date=? AND kind=?",
                    [followed or None, note or None, m, *keys])
        n = getattr(r, "affected_row_count", None)
        if n == 0:
            return jsonify({"error": "warning not found"}), 404
        return jsonify({"ok": True})
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": str(e)}), 500


@app.route("/api/portfolio/config")
def portfolio_config():
    return Response(open(os.path.join(CMP_DATA, "config.json"), "rb").read(), mimetype="application/json")


@app.route("/api/portfolio/lens")
def portfolio_lens():
    return Response(open(os.path.join(CMP_DATA, "lens.json"), "rb").read(), mimetype="application/json")


@app.route("/api/portfolio/backfill")
def portfolio_backfill():
    v = (request.args.get("variant") or "").lower()
    m = (request.args.get("market") or "").upper()
    if v not in ("regime", "static") or m not in MARKETS:
        return jsonify({"error": "variant=regime|static, market=US|KR|TW"}), 400
    r = Response(open(os.path.join(CMP_DATA, f"backfill_{v}_{m}.json"), "rb").read(), mimetype="application/json")
    r.headers["Cache-Control"] = "private, max-age=3600"
    return r


@app.route("/api/portfolio/checklist")
def portfolio_checklist():
    m = (request.args.get("market") or "US").upper()
    try:
        cl = _checklist(m, request.args.get("decision"))
        if not cl:
            return jsonify({"error": "no checklist"}), 404
        return jsonify({"market": m, "decision_id": cl["decision_id"], "kind": cl["kind"], "asof": cl["asof"],
                        "tech_asof": cl["tech_asof"], "effective_session": cl["effective_session"],
                        **cl["payload"]})
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": str(e)}), 500

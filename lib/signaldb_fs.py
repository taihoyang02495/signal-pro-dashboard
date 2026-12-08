"""
signaldb_fs.py — fundamental/style change rows for the Signals DB page (phase 2).

Pure functions, no I/O. A change = one name's checklist row compared with its row in the
previous checklist of the same book (live: weekly CMP checklist; rebuilt history: the
same scoring path, research/harness/signaldb_fs_eval.py). Which changes are shown is set
by research/results/signaldb_fs_prereg.md; the thresholds come from its output
(signaldb_fs_thresholds.json). Display only: nothing here feeds a trading decision.

  band(rank)                         1 = top 20, 2 = 21-30, 3 = outside 30 / unranked
  diff(prev, cur, date, thr, ...)    change rows between two checklists
  regime_diff(prev, cur, date)       one market-level row when the regime changes
  contributions(row, weights)        factor contributions to the composite (approximate)
  data_date(asof)                    row date: the Saturday after a Friday decision (TY)
"""
from __future__ import annotations

import math
from datetime import date as _date, timedelta

FACTORS = ["revision", "growth", "quality", "value", "momentum", "lowvol"]
STYLES = ["growth", "quality", "value", "momentum", "lowvol"]
TYPES = ["band", "score_raw"] + FACTORS
REV_W = 1 / 3           # cmp-v2 composite: 1/3 revision + 2/3 regime-weighted style score
LABEL = {"band": "순위권", "score_raw": "종합점수", "revision": "이익 추정치 수정",
         "growth": "성장", "quality": "퀄리티", "value": "밸류", "momentum": "모멘텀",
         "lowvol": "저변동성"}
KIND = {"band": "rank", "score_raw": "score", "revision": "fund"} | {s: "style" for s in STYLES}
BAND_TXT = {1: "상위 20", 2: "21-30위", 3: "30위 밖"}
NOT_PREDICTIVE = "큰 변화 (예측 신호 아님)"


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or math.isinf(v) else v


def band(rank) -> int:
    r = _num(rank)
    if r is None:
        return 3
    return 1 if r <= 20 else 2 if r <= 30 else 3


def data_date(asof: str) -> str:
    """TY 2026-12-08: fund/style rows are dated Saturday, the data date of the weekly pull.
    A Friday decision date moves to the next day; any other date is kept."""
    d = _date.fromisoformat(asof[:10])
    return (d + timedelta(days=1)).isoformat() if d.weekday() == 4 else d.isoformat()


def _label(spec: dict | None, direction: str | None = None) -> str:
    """Verdict for one row. A type is informative only in the direction the research found
    (e.g. US value DOWN); a row in the other direction is labelled not predictive."""
    if not spec or not spec.get("informative"):
        return NOT_PREDICTIVE
    want = spec.get("direction")
    if want and direction and want != direction:
        return NOT_PREDICTIVE
    if want:
        what = "20일 초과수익 > 0" if want == "up" else "20일 초과수익 < 0"
        return f"{what} 비율이 {spec.get('verdict') or ''} (약함, below bar)"
    return spec.get("verdict") or ""


def diff(prev: list[dict], cur: list[dict], date: str, thr: dict | None,
         note: str | None = None) -> list[dict]:
    """Change rows between two checklists of one market.

    prev, cur: checklist rows ({ticker, rank, score_raw, revision, growth, ...}).
    thr: {type: {"k": float, "informative": bool, "verdict": str}} for one market, from
    the pre-registered research. A type without k (no research yet) is not shown, except
    the rank band, whose bands are the CMP rule's own.
    """
    thr = thr or {}
    p = {r["ticker"]: r for r in prev if r.get("ticker")}
    out = []
    for r in cur:
        t = r.get("ticker")
        if not t or t not in p:
            continue                      # new to the universe: no "change" to report
        q = p[t]
        b0, b1 = band(q.get("rank")), band(r.get("rank"))
        if b0 != b1:
            out.append(_row(date, t, r, "band", BAND_TXT[b0], BAND_TXT[b1], b0 - b1,
                            f"순위 {_fmt_rank(q.get('rank'))} → {_fmt_rank(r.get('rank'))}",
                            thr.get("band"), note))
        for typ in ["score_raw"] + FACTORS:
            spec = thr.get(typ) or {}
            k = _num(spec.get("k"))
            a, b = _num(q.get(typ)), _num(r.get(typ))
            if k is None or a is None or b is None:
                continue
            d = b - a
            if abs(d) >= k:
                out.append(_row(date, t, r, typ, f"{a:+.2f}", f"{b:+.2f}", d,
                                f"{LABEL[typ]} z {a:+.2f} → {b:+.2f} (Δ {d:+.2f}, 기준 |Δ| ≥ {k:.2f})",
                                spec, note))
    return out


def _fmt_rank(x) -> str:
    v = _num(x)
    return "—" if v is None else str(int(v))


def _row(date, t, r, typ, frm, to, delta, why, spec, note):
    return {"date": date, "ticker": t, "type": typ, "kind": KIND[typ], "label": LABEL[typ],
            "from_val": frm, "to_val": to, "delta": round(float(delta), 4),
            "direction": "up" if delta > 0 else "down",
            "why": why + (f" · {note}" if note else ""),
            "verdict": _label(spec, "up" if delta > 0 else "down"),
            "rank": _num(r.get("rank"))}


def regime_diff(prev: dict | None, cur: dict | None, date: str) -> list[dict]:
    """One market-level row when the PMI phase, the rate state or the style weights change."""
    if not prev or not cur:
        return []
    parts = []
    for k, nm in (("pmi", "PMI 국면"), ("rate", "금리")):
        if prev.get(k) != cur.get(k):
            parts.append(f"{nm} {prev.get(k)} → {cur.get(k)}")
    w0, w1 = prev.get("weights") or {}, cur.get("weights") or {}
    moved = [f"{LABEL[s]} {w0.get(s, 0):.2f}→{w1.get(s, 0):.2f}" for s in STYLES
             if abs((_num(w1.get(s)) or 0) - (_num(w0.get(s)) or 0)) >= 0.005]
    if moved:
        parts.append("스타일 가중치 " + ", ".join(moved))
    if not parts:
        return []
    return [{"date": date, "ticker": "_MKT", "type": "regime", "kind": "regime", "label": "레짐",
             "from_val": f"{prev.get('pmi')}/{prev.get('rate')}", "to_val": f"{cur.get('pmi')}/{cur.get('rate')}",
             "delta": 0.0, "direction": "flat", "why": "; ".join(parts),
             "verdict": "레짐 표시 (CMP 가중치 변경)", "rank": None}]


def contributions(row: dict, weights: dict | None) -> list[dict]:
    """Each factor's share of the composite before re-standardisation:
    revision 1/3 x z; style f 2/3 x w_f x z_f / (sum of w over styles with data).
    Approximate on purpose: the live score is re-standardised by date and then averaged
    over 13 weeks, so these add up to the raw composite only up to scale."""
    w = {s: (_num((weights or {}).get(s)) if weights else 0.2) for s in STYLES}
    w = {s: (0.2 if v is None else v) for s, v in w.items()}
    have = [s for s in STYLES if _num(row.get(s)) is not None]
    den = sum(w[s] for s in have) or None
    out = []
    z = _num(row.get("revision"))
    out.append({"factor": "revision", "label": LABEL["revision"], "z": z, "weight": REV_W,
                "contrib": None if z is None else round(REV_W * z, 4)})
    for s in STYLES:
        z = _num(row.get(s))
        wt = (1 - REV_W) * w[s] / den if den else None
        out.append({"factor": s, "label": LABEL[s], "z": z, "weight": None if wt is None else round(wt, 4),
                    "contrib": None if (z is None or wt is None) else round(wt * z, 4)})
    return out

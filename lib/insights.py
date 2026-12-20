"""
insights.py — turn one session's signal changes into a short, ranked list of cards (phase 2 of
the signals-to-insights plan, TY 2026-12-19). Display only: a card is a prompt to look, not a
trade. Decisions TY takes on a card are logged by /api/signals/insights/decision (phase 3).

One card per name that changed this session (technical 4-state transition, or a weekly
fundamental/style/rank change first shown this session), plus one per market regime change.
Each card says
  what changed      the change rows, each mapped to a registry signal (lib/signal_registry.py)
  agreement         technical state / CMP score / 20-day flows: same or opposite direction
  evidence          the IC monitor's latest status for those signals (lib/ic_monitor.py,
                    prereg rules): alive needs the live sample; watch can come from the
                    in-sample reference period (t >= 2), and the card says which.
                    No alive or watch signal -> "설명용, 예측 아님", ranked last (TY Q4)
  portfolio impact  held or not, checklist rank, what the CMP rule does at that rank
  falsifier         what would show the change meant nothing

Order (fixed here, not tuned on returns):
  score = evidence weight (alive 3, watch 2, none 1) x impact weight (held 3, non-held rank
          <= 30 2, watchlist 1.5, other 1) + 0.5 x number of agreeing signals
Cap: 10 cards a day across markets (TY Q3), the rest counted, not shown.

`q(sql, args) -> list[dict]` is injected so this module is testable without Turso.
"""
from __future__ import annotations

import json
import re

from lib.signal_registry import by_id
from lib.trend_state import STATES

UP_STATES = {"uptrend", "rebound"}
CAP = 10
EVIDENCE_W = {"alive": 3, "watch": 2, "none": 1}
EVIDENCE_TXT = {"alive": "살아 있음", "watch": "관찰", "none": "설명용, 예측 아님"}
DEADBAND = 0.25          # |CMP score_raw| below this = neutral
HORIZON = 20
TECH_SIGNALS = ("tr_dist120", "tr_gap20_120")
FUND_SIGNAL = {"band": "fs_score", "score_raw": "fs_score", "revision": "fs_revision",
               "growth": "fs_growth", "quality": "fs_quality", "value": "fs_value",
               "momentum": "fs_momentum", "lowvol": "fs_lowvol"}
DDL = [
    """CREATE TABLE IF NOT EXISTS insight_cards (date TEXT NOT NULL, market TEXT NOT NULL,
       ticker TEXT NOT NULL, score REAL, payload TEXT, created_at TEXT,
       PRIMARY KEY (date, market, ticker))""",
    """CREATE TABLE IF NOT EXISTS insight_decisions (id INTEGER PRIMARY KEY AUTOINCREMENT,
       card_date TEXT NOT NULL, market TEXT NOT NULL, ticker TEXT NOT NULL, action TEXT NOT NULL,
       note TEXT, decided_at TEXT)""",
    "CREATE INDEX IF NOT EXISTS idx_insight_dec ON insight_decisions(card_date, market, ticker)",
]
ACTIONS = {"buy": "매수", "sell": "매도", "hold": "유지", "ignore": "무시"}


def _load(s):
    try:
        return json.loads(s) if s else None
    except (TypeError, ValueError):
        return None


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def rank_of(tag) -> int | None:
    m = re.search(r"(?:순위 |#)(\d+)", str(tag or ""))
    return int(m.group(1)) if m else None


def impact(tag) -> dict:
    """Portfolio impact from the scope tag written by scripts/signaldb_daily.py."""
    tag = str(tag or "")
    held, rank = tag.startswith("CMP 보유"), rank_of(tag)
    if tag == "관심종목":
        return {"held": False, "rank": None, "weight": 1.5, "text": "관심종목 (CMP 대상 아님)"}
    if held:
        if rank is not None and rank > 30:
            txt = f"보유 중, 순위 {rank} > 30: CMP 규칙상 다음 매매일 매도 대상"
        elif rank is not None:
            txt = f"보유 중, 순위 {rank} (30위 안이면 유지)"
        else:
            txt = "보유 중, 체크리스트 순위 없음"
        return {"held": True, "rank": rank, "weight": 3, "text": txt}
    if rank is not None and rank <= 20:
        return {"held": False, "rank": rank, "weight": 2,
                "text": f"비보유, 순위 {rank} (20위 안): 빈 자리가 생기면 순위순 편입 후보"}
    if rank is not None and rank <= 30:
        return {"held": False, "rank": rank, "weight": 2,
                "text": f"비보유, 순위 {rank} (21-30위): 편입은 20위 안 이름이 먼저"}
    if rank is not None:   # the Signals DB scope takes the top 30 NON-held names, so ranks run past 30
        return {"held": False, "rank": rank, "weight": 1,
                "text": f"비보유, 순위 {rank} (30위 밖): CMP 편입 대상 아님"}
    return {"held": False, "rank": rank, "weight": 1, "text": "CMP 범위 밖"}


def evidence(ic: dict, signals) -> dict:
    """Best live status among `signals`; reference numbers ride along, labelled in-sample."""
    best, basis, rows = "none", None, []
    for s in dict.fromkeys(signals):
        live, ref = ic.get((s, "live")) or {}, ic.get((s, "reference")) or {}
        st = live.get("status") or "none"
        st = st if st in EVIDENCE_W else "none"
        b = None if st == "none" else ("live" if (live.get("n") or 0) > 0 else "reference")
        if EVIDENCE_W[st] > EVIDENCE_W[best] or (st == best and b == "live"):
            best, basis = st, b
        try:
            reg = by_id(s)
        except KeyError:
            reg = {}
        rows.append({"signal": s, "label": reg.get("label") or s, "status": st,
                     "live_n": live.get("n") or 0, "live_ic": live.get("mean_ic"),
                     "ref_ic": ref.get("mean_ic"), "ref_t": ref.get("t")})
    text = EVIDENCE_TXT[best] + (" (참고 기간만, 표본 안)" if basis == "reference" else "")
    return {"status": best, "basis": basis, "text": text, "weight": EVIDENCE_W[best], "signals": rows,
            "note": "참고 IC = 2021-11~2026-11 재계산, 표본 안. '살아 있음'은 실시간 표본으로만 판정."}


def votes(state, score_raw, flows) -> dict:
    """+1 / -1 / 0 per independent read of the same name."""
    tech = None if not state else (1 if state in UP_STATES else -1)
    s = _num(score_raw)
    fund = None if s is None else (0 if abs(s) < DEADBAND else (1 if s > 0 else -1))
    fl = None
    if flows:
        a = _num(flows.get("foreign20"))
        b = _num(flows.get("inst20") if flows.get("inst20") is not None else flows.get("trust20"))
        if a is not None or b is not None:
            v = (a or 0) + (b or 0)
            fl = 0 if v == 0 else (1 if v > 0 else -1)
    return {"tech": tech, "fund": fund, "flows": fl}


def falsifier(ch: dict) -> str:
    if ch["kind"] == "tech":
        if ch["direction"] == "up":
            return "20거래일 안에 120일선 아래로 다시 내려가면 이 전환은 잡음"
        return "20거래일 안에 120일선 위로 회복하면 이 전환은 잡음"
    if ch["kind"] == "regime":
        return "다음 달 PMI·금리 판정이 되돌아가면 가중치도 되돌아감"
    return "다음 주간 체크리스트에서 같은 항목이 되돌아가면 일시적 변화"


def _tech_change(e) -> dict:
    up = e["to_state"] in UP_STATES
    return {"kind": "tech", "label": "기술 상태",
            "text": f"{STATES.get(e['from_state'], e['from_state'])} → {STATES.get(e['to_state'], e['to_state'])}",
            "why": e.get("why"), "direction": "up" if up else "down", "date": e["date"],
            "signals": list(TECH_SIGNALS)}


def _fund_change(e) -> dict:
    sig = FUND_SIGNAL.get(e["type"])
    d = e.get("direction")
    if e["type"] == "band":   # band 1 = top 20: a smaller band number is better
        d = "up" if (_num(e.get("delta")) or 0) < 0 else "down"
    return {"kind": e.get("kind") or "fund", "label": e.get("label"), "type": e["type"],
            "text": f"{e.get('from_val')} → {e.get('to_val')}", "why": e.get("why"),
            "verdict": e.get("verdict"), "direction": d, "date": e["date"],
            "signals": [sig] if sig else []}


def build(q, market: str) -> dict:
    """Cards for the latest trend_states session of `market` (not capped; the API caps)."""
    dates = [r["date"] for r in q("SELECT DISTINCT date FROM trend_states WHERE market=? "
                                  "ORDER BY date DESC LIMIT 2", [market])]
    if not dates:
        return {"market": market, "date": None, "cards": []}
    asof, prev = dates[0], (dates[1] if len(dates) > 1 else "0000-00-00")
    stats = {r["ticker"]: r for r in q("SELECT ticker, tag, payload FROM signaldb_stats WHERE market=?", [market])}
    names = {t: (_load(r["payload"]) or {}).get("name") for t, r in stats.items()}
    flows = {r["ticker"]: _load(r["payload"]) for r in q(
        "SELECT ticker, payload FROM signaldb_flows WHERE market=?", [market])}
    state = {r["ticker"]: r for r in q("SELECT ticker, state, dist120, gap20_120 FROM trend_states "
                                       "WHERE market=? AND date=?", [market, asof])}
    fdate = q("SELECT MAX(date) AS d FROM fund_scores WHERE market=? AND source='live'", [market])
    fd = fdate[0]["d"] if fdate else None
    score = {r["ticker"]: r["score_raw"] for r in (q(
        "SELECT ticker, score_raw FROM fund_scores WHERE market=? AND date=? AND source='live'",
        [market, fd]) if fd else [])}
    ic_asof = q("SELECT MAX(asof) AS a FROM signal_ic WHERE market=?", [market])
    ia = ic_asof[0]["a"] if ic_asof else None
    ic = {(r["signal"], r["period"]): r for r in (q(
        "SELECT signal, period, n, mean_ic, t, status FROM signal_ic WHERE market=? AND asof=? AND horizon=?",
        [market, ia, HORIZON]) if ia else [])}

    changes: dict[str, list] = {}
    for e in q("SELECT * FROM trend_events WHERE market=? AND date=?", [market, asof]):
        if e["ticker"] in stats:
            changes.setdefault(e["ticker"], []).append(_tech_change(e))
    for e in q("SELECT * FROM fund_events WHERE market=? AND date>? AND source='live'", [market, prev]):
        if e["ticker"] == "_MKT" or e["ticker"] in stats:
            changes.setdefault(e["ticker"], []).append(_fund_change(e))

    cards = []
    for t, chs in changes.items():
        if t == "_MKT":
            imp = {"held": False, "rank": None, "weight": 2, "text": "시장 전체: CMP 스타일 가중치가 바뀜"}
            v = {"tech": None, "fund": None, "flows": None}
        else:
            imp = impact(stats[t]["tag"])
            v = votes((state.get(t) or {}).get("state"), score.get(t), flows.get(t))
        main = next((c for c in chs if c["kind"] == "tech"), chs[0])
        sign = 1 if main["direction"] == "up" else (-1 if main["direction"] == "down" else 0)
        agree = [k for k, x in v.items() if x and sign and x == sign and not (k == "tech" and main["kind"] == "tech")]
        conflict = [k for k, x in v.items() if x and sign and x == -sign]
        ev = evidence(ic, [s for c in chs for s in c["signals"]])
        sc = ev["weight"] * imp["weight"] + 0.5 * len(agree)
        st = state.get(t) or {}
        cards.append({
            "date": asof, "market": market, "ticker": t,
            "name": "시장" if t == "_MKT" else names.get(t), "tag": "레짐" if t == "_MKT" else stats[t]["tag"],
            "score": round(sc, 2), "direction": main["direction"], "changes": chs,
            "votes": v, "agree": agree, "conflict": conflict, "evidence": ev, "impact": imp,
            "falsifier": falsifier(main), "state": st.get("state"),
            "state_label": STATES.get(st.get("state")), "dist120": st.get("dist120"),
            "score_raw": _num(score.get(t)), "fund_date": fd, "ic_asof": ia,
        })
    cards.sort(key=lambda c: (-c["score"], not c["impact"]["held"], c["ticker"]))
    return {"market": market, "date": asof, "prev": prev, "cards": cards}


def view(q, markets=("US", "KR", "TW"), n: int = CAP, week: bool = False) -> dict:
    """Read side: latest card date per market (or the last 5 card dates with `week`), top `n`."""
    rows, asof = [], {}
    for m in markets:
        ds = [r["date"] for r in q("SELECT DISTINCT date FROM insight_cards WHERE market=? "
                                   "ORDER BY date DESC LIMIT ?", [m, 5 if week else 1])]
        if not ds:
            continue
        asof[m] = ds[0]
        ph = ",".join("?" * len(ds))
        rows += q(f"SELECT date, market, ticker, score, payload FROM insight_cards WHERE market=? AND date IN ({ph})",
                  [m, *ds])
    best: dict = {}
    for r in rows:     # week view: one card per name, its highest score
        k = (r["market"], r["ticker"])
        if k not in best or (r["score"] or 0) > (best[k]["score"] or 0):
            best[k] = r
    cards = [c for c in (_load(r["payload"]) for r in best.values()) if c]
    cards.sort(key=lambda c: (-c["score"], not c["impact"]["held"], c["date"], c["ticker"]), reverse=False)
    dec = {}
    if cards:
        for d in q("SELECT card_date, market, ticker, action, note, decided_at FROM insight_decisions "
                   "ORDER BY id"):
            dec[(d["card_date"], d["market"], d["ticker"])] = d
    for c in cards:
        c["decision"] = dec.get((c["date"], c["market"], c["ticker"]))
    alive = sum(1 for c in cards if c["evidence"]["status"] != "none")
    return {"asof": asof, "total": len(cards), "shown": min(n, len(cards)), "cap": n, "week": week,
            "cards": cards[:n], "with_evidence": alive,
            "note": ("카드는 볼 것을 고르는 순서일 뿐 매매 신호가 아닙니다. 순서 = 근거 가중치 (살아 있음 3, "
                     "관찰 2, 없음 1) × 포트폴리오 영향 (보유 3, 30위 안 2, 관심종목 1.5) + 0.5 × 같은 방향 "
                     "신호 수 (고정 규칙). 지금 '관찰'은 모두 표본 안 참고 기간 근거이고, 실시간 20거래일 "
                     "표본은 아직 없습니다.")}

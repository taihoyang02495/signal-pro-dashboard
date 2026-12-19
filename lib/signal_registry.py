"""
signal_registry.py — every signal the project stores, in one list (IC monitor, phase 1).

The IC monitor (scripts/ic_monitor.py, research/results/ic_monitor_prereg.md) scores the
`measurable` entries every week. Entries with measurable=False are listed so the gap is
visible: they have no stored history to score yet.

Adding or removing a measurable signal is a new trial: add a row to retro/trials.csv
(workstream 'ic_monitor') and say so in the PR.
"""
from __future__ import annotations

MARKETS = ("US", "KR", "TW")
HORIZONS = (20, 60)          # sessions; 20 = main, 60 = auxiliary

_FS_LABEL = {"score_raw": "CMP 종합점수", "revision": "이익 추정치 수정", "growth": "성장",
             "quality": "퀄리티", "value": "밸류", "momentum": "모멘텀(스타일)", "lowvol": "저변동성"}

SIGNALS = (
    [{"id": "fs_score" if col == "score_raw" else f"fs_{col}", "label": lab, "table": "fund_scores",
      "column": col, "sign": 1, "freq": "W", "measurable": True,
      "prior": "3-layer TEST 기준 미달 (152회, 2026-12-06)"}
     for col, lab in _FS_LABEL.items()]
    + [
        {"id": "tr_dist120", "label": "종가 vs SMA120", "table": "trend_states", "column": "dist120",
         "sign": 1, "freq": "D", "measurable": True, "prior": "G1: 상태 경고에 정보 거의 없음 (2026-12-08)"},
        {"id": "tr_gap20_120", "label": "SMA20 vs SMA120", "table": "trend_states", "column": "gap20_120",
         "sign": 1, "freq": "D", "measurable": True, "prior": "G1: 상태 경고에 정보 거의 없음 (2026-12-08)"},
        {"id": "tr_mom12_1", "label": "12-1 모멘텀", "table": "trend_states", "column": "mom12_1",
         "sign": 1, "freq": "D", "measurable": True, "prior": "A1/B1/C1: 미국 기준 미달 (2026-12-08)"},
        {"id": "flows_kr", "label": "한국 외국인·기관 20일 순매수", "table": "signaldb_flows", "column": None,
         "sign": 1, "freq": "D", "measurable": False,
         "prior": "한국 수급 갈래 샤프 0.09 < 무작위 0.16 (2026-09)", "why_not": "최신값만 저장, 이력 없음"},
        {"id": "flows_tw", "label": "대만 외국인·투신 20일 순매수", "table": "signaldb_flows", "column": None,
         "sign": 1, "freq": "D", "measurable": False, "prior": "미검증", "why_not": "최신값만 저장, 이력 없음"},
        {"id": "news", "label": "뉴스 헤드라인", "table": "signaldb_news", "column": None,
         "sign": 0, "freq": "D", "measurable": False, "prior": "미검증", "why_not": "점수화된 값 없음"},
        {"id": "valuation", "label": "CY PE·PB", "table": "bbg_values", "column": None,
         "sign": -1, "freq": "M", "measurable": False, "prior": "미검증", "why_not": "월말 1회분 (2026-11-30)"},
    ]
)


def measurable(table: str | None = None):
    return [s for s in SIGNALS if s["measurable"] and (table is None or s["table"] == table)]


def by_id(sid: str) -> dict:
    for s in SIGNALS:
        if s["id"] == sid:
            return s
    raise KeyError(sid)

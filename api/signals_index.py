"""
signals_index.py — GET / (also GET /signals)
Signals DB: the change timeline (TY 2026-12-08, phase 1). Purpose = capture what changed
per stock: every 4-state trend transition (why, when, how long the previous state lasted
vs the stock's own history), KR/TW flows, Yahoo news; click a row for the chart,
durations (Kaplan-Meier), hit ratio per state (BH q=0.10 across the scope) and P&L.
Display only: below bar, G1 says states carry ~no forward information.
Fundamental/style/rank/regime rows (phase 2) share the same timeline. Old page: /legacy.
Tab 관심종목 (TY 2026-12-14): TY's own tickers, e.g. ETFs (lib/watchlist.py, /api/signals/watchlist).
Tab 인사이트 (TY 2026-12-19, signals-to-insights phase 2-3): up to 10 ranked cards a day
(lib/insights.py, /api/signals/insights) with a decision journal (/api/signals/insights/decision).
Data: /api/signals/timeline, /api/signals/detail/<ticker> (lib/signaldb_api.py).
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from flask import Flask

app = Flask(__name__)
from lib import site_auth  # noqa: E402
site_auth.install(app, page=True)

PAGE_HTML = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Signal Pro — Signals DB</title>
<style>
:root{--bg:#0d1117;--bg2:#161b22;--bg3:#11161d;--line:#262d36;--fg:#e6edf3;--fg2:#9aa7b4;--fg3:#c9d1d9;--acc:#7aa7ff;--warn:#f0b429;
 --s0:#2ea043;--s1:#d29922;--s2:#8b949e;--s3:#f85149}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","Apple SD Gothic Neo","Noto Sans KR",sans-serif}
.num{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-variant-numeric:tabular-nums;white-space:nowrap}
.nav-bar{display:flex;flex-wrap:wrap;border-bottom:1px solid #2a3a5e;padding:0 16px}
.nav-link{color:var(--fg2);text-decoration:none;padding:10px 14px;font-size:13px;border-bottom:2px solid transparent}
.nav-link:hover{color:var(--fg)}.nav-link.active{color:var(--acc);border-bottom-color:var(--acc)}
.wrap{max-width:1400px;margin:0 auto;padding:18px clamp(10px,2.5vw,32px) 48px;display:flex;flex-direction:column;gap:14px}
h1{margin:0;font-size:26px;line-height:1.15;font-weight:600}
.sub{font-size:13px;color:var(--fg2)}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.btn{min-height:40px;padding:6px 14px;border-radius:6px;border:1px solid #30363d;background:var(--bg2);color:var(--fg);font:inherit;cursor:pointer}
.btn.on{border-color:var(--acc);background:#1f2a3a}
.btn:focus-visible,tr:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.sep{width:1px;height:26px;background:#30363d}
.breadth{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px}
.card{background:var(--bg2);border:1px solid var(--line);border-radius:8px;padding:10px 12px}
.card .k{font-size:12.5px;color:var(--fg2);display:flex;align-items:center;gap:6px}.card .v{font-size:24px}
button.card{font:inherit;color:inherit;text-align:left;cursor:pointer;width:100%}button.card:hover{border-color:#3d4652}
button.card.on{border-color:var(--acc);background:#1f2a3a;box-shadow:inset 0 0 0 1px var(--acc)}
button.card:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.crumb{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;margin:10px 0 12px;padding:8px 12px;border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:6px;background:var(--bg3);font-size:13.5px}
.crumb b{color:var(--fg)}.crumb .chip{padding:2px 8px;border-radius:10px;background:#1f2a3a;color:var(--fg3)}.crumb .chip.off{opacity:.45;text-decoration:line-through}
.crumb .x{margin-left:auto;min-height:32px;padding:4px 10px}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%}
.main{display:flex;flex-wrap:wrap;gap:16px;align-items:flex-start}
.feed{flex:1 1 660px;display:flex;flex-direction:column;gap:8px}
.panel{flex:1 1 440px;background:var(--bg3);border:1px solid var(--line);border-radius:10px;padding:14px;display:flex;flex-direction:column;gap:12px}
table{width:100%;border-collapse:collapse}
.tl{border:1px solid var(--line);border-radius:8px;overflow:hidden}
.tl th{background:var(--bg2);color:var(--fg2);font-weight:500;text-align:left;padding:8px 10px;font-size:12.5px}
.tl td{padding:8px 10px;border-top:1px solid #21262d;vertical-align:top}
.tl tbody tr{cursor:pointer}.tl tbody tr:hover{background:#161d27}.tl tbody tr.sel{background:#1b2433}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;font-weight:600;color:#0d1117;white-space:nowrap}
.tag{font-size:12px;color:var(--fg2)}
.c-tk{min-width:150px}.c-chg{white-space:nowrap}.hs{overflow-x:auto}.small{font-size:12px;color:var(--fg2)}
.rb{font-size:11px;padding:0 5px;border-radius:4px;border:1px solid #6e7781;color:var(--fg2);margin-left:4px}
.h2{font-size:14px;font-weight:600}
.mini th{color:var(--fg2);font-weight:500;font-size:12px;padding:4px 6px;text-align:right}.mini th:first-child{text-align:left}
.mini td{padding:4px 6px;border-top:1px solid #21262d;font-size:12.5px;text-align:right}.mini td:first-child{text-align:left}
.fig{position:relative;height:260px}.fig svg{position:absolute;inset:0;width:100%;height:100%}
.warn{font-size:12px;color:var(--warn)}
.c-why{min-width:150px}.c-info{min-width:110px}.tl td.c-ctx{min-width:100px;max-width:140px;white-space:normal}
.kb{display:inline-block;padding:1px 7px;border-radius:4px;font-size:11.5px;font-weight:600;border:1px solid;white-space:nowrap}
.hm td{text-align:center;font-size:11.5px;padding:3px 4px;color:#0d1117}.hm th{font-size:11px}
.cb{height:9px;border-radius:2px;display:inline-block;vertical-align:middle}
.empty{padding:28px;text-align:center;color:var(--fg2)}
#tabs .btn{min-height:36px}
.wlin{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.wlin input{min-height:40px;padding:6px 12px;border-radius:6px;border:1px solid #30363d;background:var(--bg2);color:var(--fg);font:16px/1.3 inherit;width:min(340px,100%)}
.wlin input:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.del{min-height:30px;min-width:30px;padding:2px 8px;border-radius:6px;border:1px solid #30363d;background:transparent;color:var(--fg2);cursor:pointer;font:inherit}.del:hover{color:#f85149;border-color:#f85149}
.msg{font-size:12.5px;color:var(--warn)}
.sug{position:relative;width:min(560px,100%)}.sug ul{list-style:none;margin:4px 0 0;padding:4px;position:absolute;z-index:5;left:0;right:0;background:var(--bg2);border:1px solid #30363d;border-radius:8px;max-height:340px;overflow:auto;box-shadow:0 8px 24px rgba(0,0,0,.4)}
.sug li{padding:8px 10px;border-radius:6px;cursor:pointer;display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}.sug li.on,.sug li:hover{background:#1f2a3a}
.sug .sm{font-size:11.5px;color:var(--fg2)}
a{color:var(--acc)}
@media(max-width:760px){
 h1{font-size:21px}.breadth{grid-template-columns:repeat(2,minmax(0,1fr))}
 .tl thead{display:none}.tl tr{display:grid;grid-template-columns:1fr auto;gap:2px 10px;padding:10px;border-top:1px solid #21262d}
 .tl td{border:0;padding:0}.tl td.c-date{grid-column:2;grid-row:1;text-align:right}.tl td.c-tk{grid-column:1;grid-row:1}
 .tl td.c-chg,.tl td.c-why,.tl td.c-ctx,.tl td.c-info{grid-column:1/3}.tl td.c-ctx{text-align:left}
 .fig{height:220px}.c-chg{white-space:normal}.mob-hide{display:none}
}
</style>
</head>
<body>
<div class="nav-bar"><a href="/" class="nav-link active">Signals DB</a><a href="/dashboard" class="nav-link">Dashboard</a><a href="/holdings" class="nav-link">Holdings</a><a href="/portfolio" class="nav-link">Model Portfolio</a><a href="/ticker" class="nav-link">Single Ticker</a><a href="/legacy" class="nav-link">Legacy (12전략·운영)</a></div>
<div class="wrap">
 <div class="bar" style="justify-content:space-between;align-items:flex-end">
  <div><h1 id="title">Signals DB · 변화 타임라인</h1>
   <div class="sub" id="asof">불러오는 중…</div></div>
  <div class="bar">
   <span class="bar" id="mk"></span><span class="sep"></span>
   <span class="bar" id="dy"></span><span class="sep"></span>
   <span class="bar" id="kd"></span><span class="sep"></span>
   <button class="btn" id="scope" type="button"></button>
  </div>
 </div>
 <div class="bar" id="tabs" role="tablist"></div>
 <div class="crumb" id="crumb" role="status" aria-live="polite"></div>
 <div class="breadth" id="breadth"></div>
 <div class="main">
  <div class="feed">
   <div class="small" id="feedinfo"></div>
   <div class="tl"><table><thead id="thead"><tr><th>날짜</th><th>종목</th><th>변화</th><th>왜</th><th style="text-align:right">이전 지속 · 판정</th><th>관련 정보</th></tr></thead>
    <tbody id="rows"><tr><td colspan="6" class="empty">불러오는 중…</td></tr></tbody></table></div>
   <div class="small" id="feednote">펀더멘털·스타일·순위권·레짐 행 = 주간 CMP 체크리스트 비교 (토요일 날짜, 첫 실시간 비교는 12/12 주간 체크리스트 이후). 표시 기준은 사전등록 연구로 정하며, 예측력이 확인되지 않은 유형은 "큰 변화 (예측 신호 아님)"으로 표시됩니다. 점수 자체가 below bar입니다. <span class="rb">재계산</span> = 12/08까지의 전환은 현재 조정종가로 다시 계산한 이력 (point-in-time 아님). 상태는 예측 신호가 아니라 위치 표시입니다 (G1: 검토 진입 후 63일 내 10% 추가 하락 32-33% vs 기준률 31%).</div>
  </div>
  <div class="panel" id="panel"><div class="empty">행을 누르면 종목 상세가 여기 나옵니다.</div></div>
 </div>
</div>
<script>
{
const ST = {uptrend:{l:'추세 유지',c:'#2ea043'},short_break:{l:'단기 이탈',c:'#d29922'},rebound:{l:'반등 시도',c:'#8b949e'},weak:{l:'추세 약화·검토',c:'#f85149'}};
const ORDER = ['uptrend','short_break','rebound','weak'];
const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const pct = (v, d=0) => v == null ? '—' : (v*100).toFixed(d) + '%';
const sgn = (v, d=2) => v == null ? '—' : (v >= 0 ? '+' : '') + Number(v).toFixed(d) + '%';
const pill = k => ST[k] ? '<span class="pill" style="background:'+ST[k].c+'">'+esc(ST[k].l)+'</span>' : esc(k);
const KD = {fund:{l:'펀더멘털',c:'#58a6ff'},style:{l:'스타일',c:'#bc8cff'},rank:{l:'순위권',c:'#39c5cf'},score:{l:'종합점수',c:'#9aa7b4'},regime:{l:'레짐',c:'#f0883e'}};
const kb = k => KD[k] ? '<span class="kb" style="color:'+KD[k].c+';border-color:'+KD[k].c+'">'+esc(KD[k].l)+'</span>' : '';
const FL = {revision:'이익수정',growth:'성장',quality:'퀄리티',value:'밸류',momentum:'모멘텀',lowvol:'저변동'};
let S = {mk:'ALL', days:5, scope:'default', kind:'all', st:null, sel:null, data:null, det:null, view:'tl', wst:null, wl:null, msg:'', sug:[], ins:null, insWeek:false, imsg:''};
const TL_HEAD = '<tr><th>날짜</th><th>종목</th><th>변화</th><th>왜</th><th style="text-align:right">이전 지속 · 판정</th><th>관련 정보</th></tr>';
const ST_HEAD = '<tr><th>상태 진입</th><th>종목</th><th>현재 상태</th><th>위치</th><th style="text-align:right">지속</th><th>관련 정보</th></tr>';
{ const m = /st=(\w+)/.exec(location.hash); if (m && ST[m[1]]) S.st = m[1]; }
const setHash = () => { try { history.replaceState(null, '', S.st ? '#st=' + S.st : location.pathname + location.search); } catch (e) {} };
try { const sv = JSON.parse(localStorage.getItem('signaldb') || '{}'); if (sv.mk) S.mk = sv.mk; if (sv.days) S.days = sv.days; if (sv.scope) S.scope = sv.scope; if (sv.kind) S.kind = sv.kind; if (sv.view === 'wl' || sv.view === 'in') S.view = sv.view; if (sv.insWeek) S.insWeek = true; } catch (e) {}
const save = () => { try { localStorage.setItem('signaldb', JSON.stringify({mk:S.mk, days:S.days, scope:S.scope, kind:S.kind, view:S.view, insWeek:S.insWeek})); } catch (e) {} };

function controls() {
  document.getElementById('mk').innerHTML = ['ALL','US','KR','TW'].map(m => '<button type="button" class="btn'+(S.mk===m?' on':'')+'" data-mk="'+m+'">'+(m==='ALL'?'전체 시장':m)+'</button>').join('');
  document.getElementById('dy').innerHTML = [1,5,20].map(d => '<button type="button" class="btn'+(S.days===d?' on':'')+'" data-dy="'+d+'">'+d+'일</button>').join('');
  document.getElementById('kd').innerHTML = [['all','전체'],['tech','기술'],['fs','펀더멘털·스타일']].map(([k, l]) => '<button type="button" class="btn'+(S.kind===k?' on':'')+'" data-kd="'+k+'">'+l+'</button>').join('');
  const sc = document.getElementById('scope');
  sc.textContent = S.scope === 'all' ? '범위: 전체 종목' : '범위: CMP 보유 + 상위 30';
  sc.className = 'btn' + (S.scope === 'all' ? ' on' : '');
  const wl = S.view === 'wl', ins = S.view === 'in', hide = wl || ins, n = S.wl ? S.wl.items.length : null;
  ['dy','kd','scope'].forEach(id => { const e = document.getElementById(id); e.style.display = hide ? 'none' : ''; const sp = e.previousElementSibling; if (sp && sp.classList.contains('sep')) sp.style.display = hide ? 'none' : ''; });
  document.getElementById('feednote').style.display = hide ? 'none' : '';
  document.getElementById('tabs').innerHTML = [['in','인사이트'],['tl','변화 타임라인'],['wl','관심종목'+(n == null ? '' : ' · '+n)]].map(([k, l]) => '<button type="button" role="tab" class="btn'+(S.view===k?' on':'')+'" aria-selected="'+(S.view===k)+'" data-v="'+k+'">'+esc(l)+'</button>').join('')
    + '<span class="small">'+(ins ? '오늘 바뀐 신호 중 먼저 볼 것 최대 10개. 매매 신호가 아닙니다.' : wl ? '내가 넣은 티커만 보여 줍니다. 상태 카드와 시장 버튼이 이 목록에 적용됩니다.' : '관심종목 전환도 "관심종목" 태그로 이 타임라인에 나옵니다. 상태 카드는 CMP 범위만 셉니다.')+'</span>';
}
document.getElementById('tabs').addEventListener('click', e => { const b = e.target.closest('[data-v]'); if (!b || b.dataset.v === S.view) return; S.view = b.dataset.v; S.st = null; S.wst = null; setHash(); save(); load(); });
document.getElementById('mk').addEventListener('click', e => { const b = e.target.closest('[data-mk]'); if (b) { S.mk = b.dataset.mk; save(); load(); } });
document.getElementById('dy').addEventListener('click', e => { const b = e.target.closest('[data-dy]'); if (b) { S.days = +b.dataset.dy; save(); load(); } });
document.getElementById('kd').addEventListener('click', e => { const b = e.target.closest('[data-kd]'); if (b) { S.kind = b.dataset.kd; save(); controls(); render(); } });
document.getElementById('scope').addEventListener('click', () => { S.scope = S.scope === 'all' ? 'default' : 'all'; save(); load(); });
document.getElementById('breadth').addEventListener('click', e => { const b = e.target.closest('[data-st]'); if (!b) return; const k = b.dataset.st;
  if (S.view === 'in') { if (k === 'week' || k === 'today') { S.insWeek = k === 'week'; save(); loadIN(); } return; }
  if (S.view === 'wl') { S.wst = (k === 'feed' || S.wst === k) ? null : k; renderWL(); return; }
  S.st = (k === 'feed' || S.st === k) ? null : k; setHash(); render(); });
document.getElementById('crumb').addEventListener('click', e => { if (!e.target.closest('[data-clear]')) return; if (S.view === 'wl') { S.wst = null; renderWL(); } else { S.st = null; setHash(); render(); } });

function flowsText(f) {
  if (!f) return '';
  const a = f.source === 'Naver' ? ['외국인','기관','foreign','inst'] : ['외자','투신','foreign','trust'];
  if (f[a[2]+'20'] == null && f[a[2]+'20_amt'] != null) {   // no market cap (ETF): money terms
    const u = f.currency === 'TWD' ? [1e6, '백만 TWD'] : [1e8, '억원'];
    const am = v => v == null ? '—' : (v >= 0 ? '+' : '') + Math.round(v / u[0]).toLocaleString('en-US') + ' ' + u[1];
    return a[0]+' 20일 '+am(f[a[2]+'20_amt'])+' · '+a[1]+' 20일 '+am(f[a[3]+'20_amt'])+' · 순매수 금액 (시총 없음), ~'+esc((f.through||'').slice(5))+' (1일 지연)';
  }
  return a[0]+' 20일 '+sgn(f[a[2]+'20'])+' (5일 '+sgn(f[a[2]+'5'])+') · '+a[1]+' 20일 '+sgn(f[a[3]+'20'])+' · 시총 대비, ~'+esc((f.through||'').slice(5))+' (1일 지연)';
}

async function load() {
  if (S.view === 'wl') return loadWL();
  if (S.view === 'in') return loadIN();
  controls();
  document.getElementById('rows').innerHTML = '<tr><td colspan="6" class="empty">불러오는 중…</td></tr>';
  try {
    const r = await fetch('/api/signals/timeline?market='+S.mk+'&days='+S.days+'&scope='+S.scope);
    if (r.status === 401) { location.href = '/pages?next=/'; return; }
    S.data = await r.json();
    if (S.data.error) throw new Error(S.data.error);
  } catch (e) {
    document.getElementById('rows').innerHTML = '<tr><td colspan="6" class="empty">불러오지 못했습니다: '+esc(e.message)+'</td></tr>';
    return;
  }
  render();
}

function render() {
  if (S.view === 'wl') return renderWL();
  if (S.view === 'in') return renderIN();
  const d = S.data, rows = (d.rows || []).filter(r => S.kind === 'all' || (S.kind === 'tech') === (r.kind === 'tech'));
  S.shown = rows;
  const as = Object.entries(d.asof || {}).map(([m, v]) => m+' '+v).join(' · ');
  document.getElementById('asof').textContent = '기준 ' + (as || '—') + ' · 기술 상태는 매일 갱신 · 기본 범위 = CMP 보유 + 체크리스트 상위 30 (비보유)';
  const b = d.breadth || {};
  document.getElementById('breadth').innerHTML = ORDER.map(k => {
    const x = b[k] || {n:0, prev:0}, delta = x.prev ? (x.n - x.prev >= 0 ? '+' : '') + (x.n - x.prev) + ' vs '+S.days+'일 전' : '';
    return '<button type="button" class="card'+(S.st===k?' on':'')+'" data-st="'+k+'" aria-pressed="'+(S.st===k)+'" title="'+esc(ST[k].l)+' 종목 리스트 보기"><div class="k"><span class="dot" style="background:'+ST[k].c+'"></span>'+esc(ST[k].l)+(S.st===k?' · 리스트 보는 중':'')+'</div><div class="bar" style="align-items:baseline"><span class="v num">'+x.n+'</span><span class="small num">'+esc(delta)+'</span></div></button>';
  }).join('') + '<button type="button" class="card'+(S.st?'':' on')+'" data-st="feed" aria-pressed="'+(!S.st)+'" title="변화 타임라인 보기"><div class="k"><span class="dot" style="background:var(--acc)"></span>변화'+(S.st?'':' · 보는 중')+'</div><div class="bar" style="align-items:baseline"><span class="v num">'+rows.length+'</span><span class="small">최근 '+S.days+'거래일</span></div></button>';
  crumb(rows.length);
  if (S.st) { renderStateList(); return; }
  document.getElementById('thead').innerHTML = TL_HEAD;
  document.getElementById('feedinfo').textContent = (S.scope === 'all' ? '전체 종목' : 'CMP 보유 + 상위 30') + ' · 최근 ' + S.days + '거래일 · ' + rows.length + '건 · 날짜순, 같은 날은 보유 종목 먼저';
  if (!rows.length) { document.getElementById('rows').innerHTML = '<tr><td colspan="6" class="empty">이 기간에 변화가 없습니다.</td></tr>'; return; }
  document.getElementById('rows').innerHTML = rows.map((r, i) => {
    if (r.kind !== 'tech') {
      const n = (r.news || [])[0];
      const info = [flowsText(r.flows), n ? '뉴스: ' + esc(n.title) : ''].filter(Boolean).join('<br>');
      const arrow = r.direction === 'up' ? '▲' : r.direction === 'down' ? '▼' : '';
      return '<tr tabindex="0" data-i="'+i+'" class="'+(S.sel===r.ticker?'sel':'')+'">'
        + '<td class="c-date num small">'+esc(r.date.slice(5))+(r.source==='rebuilt'?'<span class="rb">재계산</span>':'')+'</td>'
        + '<td class="c-tk"><b>'+esc(r.ticker === '_MKT' ? r.market + ' 시장' : r.ticker)+'</b> <span class="tag">'+esc(r.ticker === '_MKT' ? '' : (r.name||''))+'</span><div class="tag">'+esc(r.market)+' · '+esc(r.tag)+'</div></td>'
        + '<td class="c-chg">'+kb(r.kind)+' '+esc(r.label)+' '+arrow+'</td>'
        + '<td class="c-why" style="color:var(--fg3)">'+esc(r.why)+'</td>'
        + '<td class="c-ctx small" style="text-align:right;color:var(--fg2)">'+esc(r.verdict||'')+'</td>'
        + '<td class="c-info small" style="color:var(--fg3)">'+info+'</td></tr>';
    }
    const ctx = r.prev_sessions != null ? '이전 '+r.prev_sessions+'일' : '';
    const ctx2 = r.prev_median != null ? '종목 중앙 '+r.prev_median+'일' + (r.prev_pct != null ? ' · '+r.prev_pct+'분위' : '') : '';
    const n = (r.news || [])[0];
    const info = [flowsText(r.flows), n ? '뉴스: ' + esc(n.title) : ''].filter(Boolean).join('<br>');
    return '<tr tabindex="0" data-i="'+i+'" class="'+(S.sel===r.ticker?'sel':'')+'">'
      + '<td class="c-date num small">'+esc(r.date.slice(5))+(r.source==='rebuilt'?'<span class="rb">재계산</span>':'')+'</td>'
      + '<td class="c-tk"><b>'+esc(r.ticker)+'</b> <span class="tag">'+esc(r.name||'')+'</span><div class="tag">'+esc(r.market)+' · '+esc(r.tag)+'</div></td>'
      + '<td class="c-chg">'+pill(r.from_state)+' <span style="color:#6e7781">→</span> '+pill(r.to_state)+'</td>'
      + '<td class="c-why" style="color:var(--fg3)">'+esc(r.why)+'</td>'
      + '<td class="c-ctx num" style="text-align:right">'+esc(ctx)+'<div class="small">'+esc(ctx2)+'</div></td>'
      + '<td class="c-info small" style="color:var(--fg3)">'+info+'</td></tr>';
  }).join('');
}
const MKL = {ALL:'전체 시장', US:'US', KR:'KR', TW:'TW'};
const KDL = {all:'전체', tech:'기술', fs:'펀더멘털·스타일'};
function crumb(nRows) {
  const sc = S.scope === 'all' ? '전체 종목' : 'CMP 보유 + 상위 30';
  const b = (S.data.breadth || {})[S.st] || {};
  const view = S.st ? '상태 리스트: ' + ST[S.st].l : '변화 타임라인';
  document.getElementById('title').textContent = 'Signals DB · ' + view;
  document.title = 'Signal Pro — Signals DB · ' + view + ' · ' + MKL[S.mk];
  const chip = (l, v, off) => '<span class="chip'+(off?' off':'')+'">'+esc(l)+': <b>'+esc(v)+'</b></span>';
  let h = '<span>보고 있는 화면</span> <b>Signals DB › '+esc(view)+'</b>'
    + chip('시장', MKL[S.mk])
    + (S.st ? chip('범위', 'CMP 보유 + 상위 30') + chip('기준일', Object.entries(S.data.asof || {}).map(([m, v]) => m+' '+v.slice(5)).join(' · ') || '—')
            + chip('기간', S.days+'일', true) + chip('종류', KDL[S.kind], true)
            + '<span class="small">기간·종류 필터는 상태 리스트에 적용되지 않음 (현재 상태 기준) · '+(b.n||0)+'종목</span>'
            + '<button type="button" class="btn x" data-clear="1">× 상태 필터 해제</button>'
          : chip('기간', '최근 '+S.days+'거래일') + chip('종류', KDL[S.kind]) + chip('범위', sc) + '<span class="small">'+nRows+'건 · 상태 카드를 누르면 해당 종목 리스트</span>');
  document.getElementById('crumb').innerHTML = h;
}
function renderStateList() {
  const b = (S.data.breadth || {})[S.st] || {}, ms = b.members || [];
  document.getElementById('thead').innerHTML = ST_HEAD;
  document.getElementById('feedinfo').textContent = ST[S.st].l + ' · ' + ms.length + '종목 · CMP 보유 + 상위 30 · 보유 먼저, 그다음 시장, 최근 진입 먼저'
    + ((S.data.no_state || []).length ? ' · 상태 데이터 없는 범위 종목 ' + S.data.no_state.length + '개는 어느 카드에도 안 들어감' : '');
  S.shown = ms;
  if (!ms.length) { document.getElementById('rows').innerHTML = '<tr><td colspan="6" class="empty">이 상태인 종목이 없습니다.</td></tr>'; return; }
  const pctf = v => v == null ? '—' : (v >= 0 ? '+' : '') + (v*100).toFixed(1) + '%';
  document.getElementById('rows').innerHTML = ms.map((r, i) => '<tr tabindex="0" data-i="'+i+'" class="'+(S.sel===r.ticker?'sel':'')+'">'
    + '<td class="c-date num small">'+esc(r.since || '—')+'</td>'
    + '<td class="c-tk"><b>'+esc(r.ticker)+'</b> <span class="tag">'+esc(r.name||'')+'</span><div class="tag">'+esc(r.market)+' · '+esc(r.tag)+'</div></td>'
    + '<td class="c-chg">'+pill(S.st)+'</td>'
    + '<td class="c-why small" style="color:var(--fg3)">종가 vs SMA120 '+pctf(r.dist120)+' · SMA20−SMA120 '+pctf(r.gap20_120)+'</td>'
    + '<td class="c-ctx num" style="text-align:right">'+(r.sessions == null ? '—' : r.sessions+'거래일째')+'</td>'
    + '<td class="c-info small" style="color:var(--fg3)">기준 '+esc(r.date)+'</td></tr>').join('');
}
const rowsEl = document.getElementById('rows');
const pick = e => { const act = e.target.closest('[data-act]'); if (act) { e.preventDefault(); decideIN(+act.dataset.ci, act.dataset.act); return; } const del = e.target.closest('[data-del]'); if (del) { e.preventDefault(); delWL(del.dataset.del); return; } if (e.target.closest('input,button')) return; const tr = e.target.closest('tr[data-i]'); if (!tr) return; const r = S.shown[+tr.dataset.i]; if (r.ticker === '_MKT') return; S.sel = r.ticker; (S.view === 'in' ? renderIN : render)(); openDetail(r.ticker); };
rowsEl.addEventListener('click', pick);
rowsEl.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('tr')) { e.preventDefault(); pick(e); } });

// ── 관심종목 tab (TY 2026-12-14) ──
const BN = {US:'SPY', KR:'069500.KS', TW:'0050.TW'};
const mktOf = t => /\.(KS|KQ)$/.test(t) ? 'KR' : /\.(TW|TWO)$/.test(t) ? 'TW' : 'US';
const WL_HEAD = '<tr><th>최근 전환</th><th>종목</th><th>현재 상태</th><th>위치</th><th style="text-align:right">지속</th><th>20일 hit (현재 상태 진입 시)</th></tr>';

const IN_HEAD = '<tr><th style="text-align:right">순서</th><th>종목</th><th>무엇이 바뀌었나</th><th>근거 (실시간 IC)</th><th>포트폴리오 영향 · 반증</th><th>내 결정</th></tr>';
const EVC = {alive:'#2ea043', watch:'#d29922', none:'#6e7781'};
const ACT = {buy:'매수', sell:'매도', hold:'유지', ignore:'무시'};
const VOTE = {tech:'기술', fund:'CMP 점수', flows:'20일 수급'};
async function loadIN() {
  controls();
  document.getElementById('thead').innerHTML = IN_HEAD;
  if (!S.ins) document.getElementById('rows').innerHTML = '<tr><td colspan="6" class="empty">불러오는 중…</td></tr>';
  try {
    const r = await fetch('/api/signals/insights?market='+S.mk+'&week='+(S.insWeek ? 1 : 0));
    if (r.status === 401) { location.href = '/pages?next=/'; return; }
    S.ins = await r.json();
    if (S.ins.error) throw new Error(S.ins.error);
  } catch (e) { document.getElementById('rows').innerHTML = '<tr><td colspan="6" class="empty">불러오지 못했습니다: '+esc(e.message)+'</td></tr>'; return; }
  renderIN();
}
function renderIN() {
  controls();
  const d = S.ins || {cards:[]}, cards = d.cards || [];
  S.shown = cards;
  const as = Object.entries(d.asof || {}).map(([m, v]) => m+' '+v).join(' · ');
  document.getElementById('asof').textContent = '기준 ' + (as || '—') + ' · 매일 수집 때 생성 · 하루 최대 '+(d.cap||10)+'개 (전체 '+(d.total||0)+'개 중)';
  const held = cards.filter(c => c.impact && c.impact.held).length, dec = cards.filter(c => c.decision).length;
  const cnt = (k, v, sm, c) => '<div class="card"><div class="k"><span class="dot" style="background:'+c+'"></span>'+esc(k)+'</div><div class="bar" style="align-items:baseline"><span class="v num">'+v+'</span><span class="small">'+esc(sm)+'</span></div></div>';
  const tg = (k, l, sm) => '<button type="button" class="card'+((k === 'week') === S.insWeek ? ' on' : '')+'" data-st="'+k+'" aria-pressed="'+((k === 'week') === S.insWeek)+'"><div class="k"><span class="dot" style="background:var(--acc)"></span>'+esc(l)+'</div><div class="small">'+esc(sm)+'</div></button>';
  document.getElementById('breadth').innerHTML = tg('today', '오늘', '최신 세션 카드') + tg('week', '지난 5거래일', '주말 요약: 종목당 가장 높은 카드')
    + cnt('보유 종목', held, '카드 중', '#7aa7ff') + cnt('근거 있음', d.with_evidence || 0, 'IC 관찰 이상', '#2ea043') + cnt('결정 기록', dec, '카드 중', '#bc8cff');
  const view = '인사이트 · ' + (S.insWeek ? '지난 5거래일' : '오늘');
  document.getElementById('title').textContent = 'Signals DB · 인사이트';
  document.title = 'Signal Pro — Signals DB · ' + view + ' · ' + MKL[S.mk];
  document.getElementById('crumb').innerHTML = '<span>보고 있는 화면</span> <b>Signals DB › '+esc(view)+'</b><span class="chip">시장: <b>'+esc(MKL[S.mk])+'</b></span><span class="chip">범위: <b>CMP 보유 + 상위 30 + 관심종목</b></span><span class="small">'+cards.length+'개 표시 · 행을 누르면 상세</span>';
  document.getElementById('feedinfo').innerHTML = '<div class="small">'+esc(d.note || '')+'</div><div class="msg" role="status" aria-live="polite">'+esc(S.imsg || '')+'</div>';
  document.getElementById('thead').innerHTML = IN_HEAD;
  const icf = v => v == null ? '—' : (v >= 0 ? '+' : '') + Number(v).toFixed(3);
  document.getElementById('rows').innerHTML = cards.map((c, i) => {
    const ev = c.evidence || {}, im = c.impact || {}, dc = c.decision;
    const chg = (c.changes || []).map(x => (x.kind === 'tech' ? '<span class="kb" style="color:var(--acc);border-color:var(--acc)">기술</span>' : kb(x.kind)) + ' <b>'+esc(x.label || '')+'</b> <span class="num">'+esc(x.text || '')+'</span>' + (x.verdict ? '<div class="small">'+esc(x.verdict)+'</div>' : '')).join('<div style="height:4px"></div>');
    const ag = (c.agree || []).map(k => VOTE[k]).join(', '), cf = (c.conflict || []).map(k => VOTE[k]).join(', ');
    const agt = '<div class="small" style="margin-top:4px">같은 방향: '+(ag || '없음')+(cf ? ' · <span style="color:var(--warn)">반대: '+esc(cf)+'</span>' : '')+'</div>';
    const sig = (ev.signals || []).map(x => '<div class="small">'+esc(x.label)+': 실시간 n='+(x.live_n||0)+(x.live_ic != null ? ' IC '+icf(x.live_ic) : '')+' · 참고 '+icf(x.ref_ic)+(x.ref_t != null ? ' (t '+Number(x.ref_t).toFixed(1)+')' : '')+'</div>').join('');
    const dtxt = dc ? '<div class="small"><b style="color:var(--fg)">'+esc(ACT[dc.action] || dc.action)+'</b>'+(dc.note ? ' · '+esc(dc.note) : '')+'<br>'+esc((dc.decided_at || '').slice(0, 16))+' UTC</div>' : '';
    const btns = Object.entries(ACT).map(([k, l]) => '<button type="button" class="del" data-act="'+k+'" data-ci="'+i+'">'+l+'</button>').join(' ');
    return '<tr tabindex="0" data-i="'+i+'" class="'+(S.sel===c.ticker?'sel':'')+'">'
      + '<td class="c-date num" style="text-align:right">'+(i+1)+'<div class="small num">'+Number(c.score).toFixed(1)+'점</div>'+(S.insWeek ? '<div class="small num">'+esc((c.date||'').slice(5))+'</div>' : '')+'</td>'
      + '<td class="c-tk"><b>'+esc(c.ticker === '_MKT' ? c.market+' 시장' : c.ticker)+'</b> <span class="tag">'+esc(c.name || '')+'</span><div class="tag">'+esc(c.market)+' · '+esc(c.tag || '')+'</div>'+(c.state ? '<div style="margin-top:3px">'+pill(c.state)+'</div>' : '')+'</td>'
      + '<td class="c-why">'+chg+agt+'</td>'
      + '<td class="c-info"><span class="pill" style="background:'+(EVC[ev.status]||'#6e7781')+'">'+esc(ev.text || '')+'</span>'+sig+'</td>'
      + '<td class="c-ctx small" style="color:var(--fg3)">'+esc(im.text || '')+'<div class="small" style="margin-top:4px">반증: '+esc(c.falsifier || '')+'</div></td>'
      + '<td class="c-info">'+dtxt+'<div class="bar" style="gap:4px;margin-top:4px">'+btns+'</div><input class="dnote" data-ni="'+i+'" maxlength="300" placeholder="한 줄 이유 (선택)" aria-label="'+esc(c.ticker)+' 결정 이유" style="margin-top:4px;width:100%;min-height:30px;padding:4px 8px;border-radius:6px;border:1px solid #30363d;background:var(--bg2);color:var(--fg);font:inherit"></td></tr>';
  }).join('') || '<tr><td colspan="6" class="empty">'+(S.insWeek ? '지난 5거래일 카드가 없습니다.' : '오늘 카드가 없습니다. 첫 카드는 이 기능이 배포된 뒤 첫 매일 수집 때 만들어집니다.')+'</td></tr>';
}
async function decideIN(i, action) {
  const c = (S.shown || [])[i]; if (!c) return;
  const inp = document.querySelector('input.dnote[data-ni="'+i+'"]'), note = inp ? inp.value.trim() : '';
  try {
    const r = await fetch('/api/signals/insights/decision', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({date:c.date, market:c.market, ticker:c.ticker, action, note})});
    if (r.status === 401) { location.href = '/pages?next=/'; return; }
    const j = await r.json(); if (!r.ok || j.error) throw new Error(j.error || ('HTTP ' + r.status));
    c.decision = j; S.imsg = c.ticker + ': ' + ACT[action] + ' 기록함' + (note ? ' (' + note + ')' : '') + '. 주간 회고에서 결과와 맞춰 봅니다.';
  } catch (e) { S.imsg = '기록하지 못했습니다: ' + e.message; }
  renderIN();
}
async function wlApi(method, body, q) {
  const r = await fetch('/api/signals/watchlist' + (q || ''), method === 'GET' ? {} : {method, headers: body ? {'Content-Type':'application/json'} : {}, body: body ? JSON.stringify(body) : undefined});
  if (r.status === 401) { location.href = '/pages?next=/'; throw new Error('로그인 필요'); }
  const j = await r.json();
  if (!r.ok || j.error) throw new Error(j.error || ('HTTP ' + r.status));
  return j;
}
async function loadWL() {
  controls();
  document.getElementById('thead').innerHTML = WL_HEAD;
  if (!S.wl) document.getElementById('rows').innerHTML = '<tr><td colspan="6" class="empty">불러오는 중…</td></tr>';
  try { S.wl = await wlApi('GET'); }
  catch (e) { document.getElementById('rows').innerHTML = '<tr><td colspan="6" class="empty">불러오지 못했습니다: '+esc(e.message)+'</td></tr>'; return; }
  renderWL();
}
function renderWL() {
  controls();
  const items = (S.wl && S.wl.items || []).filter(w => S.mk === 'ALL' || w.market === S.mk), max = S.wl ? S.wl.max : 30;
  const asof = {}; items.forEach(w => { if (w.trend) asof[w.market] = w.trend.date; });
  document.getElementById('asof').textContent = '기준 ' + (Object.entries(asof).map(([m, v]) => m+' '+v).join(' · ') || '—') + ' · 추가하면 바로 계산, 이후 매일 수집 때 갱신 · 최대 ' + max + '개 · 함께 보는 목록 (로그인한 모든 화면)';
  const cnt = {}; items.forEach(w => { const k = w.trend && w.trend.state; if (k) cnt[k] = (cnt[k] || 0) + 1; });
  document.getElementById('breadth').innerHTML = ORDER.map(k => '<button type="button" class="card'+(S.wst===k?' on':'')+'" data-st="'+k+'" aria-pressed="'+(S.wst===k)+'" title="'+esc(ST[k].l)+'인 관심종목만 보기"><div class="k"><span class="dot" style="background:'+ST[k].c+'"></span>'+esc(ST[k].l)+(S.wst===k?' · 거르는 중':'')+'</div><div class="bar" style="align-items:baseline"><span class="v num">'+(cnt[k]||0)+'</span><span class="small">관심종목 중</span></div></button>').join('')
    + '<button type="button" class="card'+(S.wst?'':' on')+'" data-st="feed" aria-pressed="'+(!S.wst)+'"><div class="k"><span class="dot" style="background:var(--acc)"></span>관심종목 전체</div><div class="bar" style="align-items:baseline"><span class="v num">'+items.length+'</span><span class="small">/ '+max+'</span></div></button>';
  const rows = items.filter(w => !S.wst || (w.trend && w.trend.state === S.wst));
  document.getElementById('title').textContent = 'Signals DB · 관심종목';
  document.title = 'Signal Pro — Signals DB · 관심종목 · ' + MKL[S.mk];
  document.getElementById('crumb').innerHTML = '<span>보고 있는 화면</span> <b>Signals DB › 관심종목</b><span class="chip">시장: <b>'+esc(MKL[S.mk])+'</b></span><span class="chip">상태: <b>'+(S.wst ? esc(ST[S.wst].l) : '전체')+'</b></span><span class="chip">비교 기준: <b>US SPY · KR 069500 · TW 0050</b></span><span class="small">'+rows.length+'종목 · 행을 누르면 상세</span>'
    + (S.wst ? '<button type="button" class="btn x" data-clear="1">× 상태 필터 해제</button>' : '');
  const fi = document.getElementById('feedinfo');
  if (!fi.querySelector('#wlin')) {
    fi.innerHTML = '<form class="wlin" id="wlform"><div class="sug"><input id="wlin" placeholder="영어 회사 이름 또는 티커 (예: Taiwan Semiconductor, iShares Semiconductor, SOXX)" aria-label="추가할 종목 이름 또는 티커" role="combobox" aria-expanded="false" aria-controls="wlsug" aria-autocomplete="list" autocomplete="off" spellcheck="false"><ul id="wlsug" role="listbox" hidden></ul></div><button type="submit" class="btn" id="wladd">추가</button></form><div class="small" id="wlhint">이름 두 글자 이상 치면 후보가 나옵니다. 고르면 추가됩니다. 이미 매일 계산 중인 종목은 다운로드 없이 바로 들어갑니다.</div><div class="msg" id="wlmsg" role="status" aria-live="polite"></div>';
    const inp = document.getElementById('wlin'), ul = document.getElementById('wlsug');
    let timer = null, seq = 0, sel = -1;
    const show = () => { ul.querySelectorAll('li').forEach((li, i) => li.classList.toggle('on', i === sel)); };
    const close = () => { ul.hidden = true; inp.setAttribute('aria-expanded', 'false'); sel = -1; };
    const pickSug = i => { const c = S.sug[i]; if (!c) return; close(); addWL(c.ticker, c.name); };
    inp.addEventListener('input', () => {
      clearTimeout(timer); const v = inp.value.trim(), my = ++seq;
      if (v.length < 2) { S.sug = []; close(); return; }
      timer = setTimeout(async () => {
        let items = [];
        try { const r = await fetch('/api/signals/watchlist/search?q=' + encodeURIComponent(v)); const j = await r.json(); items = j.items || []; } catch (e) {}
        if (my !== seq) return;
        S.sug = items; sel = items.length ? 0 : -1;
        ul.innerHTML = items.length ? items.map((c, i) => '<li role="option" data-k="'+i+'"><b>'+esc(c.ticker)+'</b> <span>'+esc(c.name || '')+'</span> <span class="sm">'+esc(c.market)+(c.kind === 'ETF' ? ' · ETF' : '')+(c.stored ? ' · 매일 계산 중 (다운로드 없음)' : c.source === 'yahoo' ? ' · Yahoo 검색' : '')+'</span></li>').join('')
          : '<li class="sm" aria-disabled="true">후보 없음. 티커를 그대로 넣고 추가할 수도 있습니다.</li>';
        ul.hidden = false; inp.setAttribute('aria-expanded', 'true'); show();
      }, 300);
    });
    inp.addEventListener('keydown', e => {
      if (ul.hidden || !S.sug || !S.sug.length) return;
      if (e.key === 'ArrowDown') { e.preventDefault(); sel = (sel + 1) % S.sug.length; show(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); sel = (sel - 1 + S.sug.length) % S.sug.length; show(); }
      else if (e.key === 'Escape') close();
    });
    ul.addEventListener('mousedown', e => { const li = e.target.closest('li[data-k]'); if (li) { e.preventDefault(); pickSug(+li.dataset.k); } });
    inp.addEventListener('blur', () => setTimeout(close, 150));
    document.getElementById('wlform').addEventListener('submit', e => { e.preventDefault(); if (!ul.hidden && sel >= 0 && S.sug && S.sug[sel]) pickSug(sel); else addWL(inp.value); });
  }
  document.getElementById('wlmsg').textContent = S.msg || '';
  document.getElementById('thead').innerHTML = WL_HEAD;
  const pf = v => v == null ? '—' : (v >= 0 ? '+' : '') + (v*100).toFixed(1) + '%';
  S.shown = rows;
  document.getElementById('rows').innerHTML = rows.map((w, i) => {
    const tr = w.trend || {}, ev = w.last_event, hx = w.hit;
    const del = ' <button type="button" class="del" data-del="'+esc(w.ticker)+'" aria-label="'+esc(w.ticker)+' 삭제" title="목록에서 삭제">×</button>';
    const tk = '<td class="c-tk"><b>'+esc(w.ticker)+'</b>'+del+' <span class="tag">'+esc(w.name||'')+'</span><div class="tag">'+esc(w.market)+' · '+(w.absolute ? '절대수익 기준' : 'vs '+esc(w.bench))+(w.tag !== '관심종목' ? ' · '+esc(w.tag) : '')+'</div></td>';
    if (w.status !== 'ok') return '<tr tabindex="0" data-i="'+i+'"><td class="c-date small">—</td>'+tk+'<td colspan="4" class="small" style="color:var(--warn)">아직 계산 전: 추가할 때 바로 계산하지 못했습니다. 다음 매일 수집 때 채워집니다.</td></tr>';
    const hit = hx && hx.n ? '<span class="num">'+pct(hx.rate)+'</span> <span class="small num">'+hx.h+'/'+hx.n+' · 기준 '+pct(hx.base)+'</span><div class="small">'+esc(hx.verdict)+'</div>' : '<span class="small">표본 없음</span>';
    return '<tr tabindex="0" data-i="'+i+'" class="'+(S.sel===w.ticker?'sel':'')+'">'
      + '<td class="c-date num small">'+(ev ? esc(ev.date.slice(2)) + (ev.source==='rebuilt'?'<span class="rb">재계산</span>':'') + '<div class="small">'+esc((ST[ev.from_state]||{}).l||ev.from_state)+' →</div>' : '—')+'</td>'
      + tk
      + '<td class="c-chg">'+pill(tr.state)+'<div class="small num">'+esc(tr.state_since||'')+'부터</div></td>'
      + '<td class="c-why small" style="color:var(--fg3)">종가 vs SMA120 '+pf(tr.dist120)+'<br>SMA20−SMA120 '+pf(tr.gap20_120)+'</td>'
      + '<td class="c-ctx num" style="text-align:right">'+(tr.state_sessions == null ? '—' : tr.state_sessions+'거래일째')+'<div class="small">과거 같은 상태 '+(w.cur_pct==null?'—':w.cur_pct+'분위')+'</div></td>'
      + '<td class="c-info small">'+hit+'</td></tr>';
  }).join('') || '<tr><td colspan="6" class="empty">'+(items.length ? '이 상태인 관심종목이 없습니다.' : '관심종목이 없습니다. 위에 티커를 넣어 추가하세요 (예: SOXX, QQQ, 091160.KS).')+'</td></tr>';
}
async function addWL(raw, name) {
  const t = String(raw || '').trim().toUpperCase();
  if (!t) return;
  if (!/^[A-Z0-9][A-Z0-9.\-^=]{0,14}$/.test(t)) { S.msg = '"' + String(raw).trim() + '": 후보 목록에서 골라 주세요 (이름은 두 글자 이상 치면 후보가 나옵니다).'; renderWL(); return; }
  const btn = document.getElementById('wladd'), inp = document.getElementById('wlin');
  btn.disabled = true; inp.disabled = true;
  S.msg = t + ' 추가 중… Yahoo 5년 종가를 받아 계산합니다 (보통 5~15초).'; renderWL();
  try {
    const r = await wlApi('POST', {ticker: t, name: name || null});
    S.msg = r.reused ? t + ' 추가함: 이미 매일 계산 중인 종목이라 다운로드 없이 기존 결과를 씁니다 (' + (r.tag || '') + ', 기준 ' + r.asof + ').' : r.ok ? t + ' 추가함 (' + r.market + ', 기준 ' + r.asof + (r.events ? ', 과거 전환 ' + r.events + '건 재계산' : '') + ').' : t + ' 추가함. 바로 계산하지 못해 다음 매일 수집 때 채워집니다 (' + (r.why || '') + ').';
    inp.value = '';
    S.sel = t;
    await loadWL();
    if (r.ok) openDetail(t);
  } catch (e) { S.msg = e.message; renderWL(); }
  finally { const b = document.getElementById('wladd'), i = document.getElementById('wlin'); if (b) b.disabled = false; if (i) { i.disabled = false; i.focus(); } }
}
async function delWL(t) {
  try {
    await wlApi('DELETE', null, '?ticker=' + encodeURIComponent(t));
    S.msg = t + ' 삭제함. 지나간 전환 기록은 남고, 매일 갱신만 멈춥니다.';
    if (S.sel === t) { S.sel = null; document.getElementById('panel').innerHTML = '<div class="empty">행을 누르면 종목 상세가 여기 나옵니다.</div>'; }
    await loadWL();
  } catch (e) { S.msg = e.message; renderWL(); }
}

async function openDetail(t) {
  const p = document.getElementById('panel');
  p.innerHTML = '<div class="empty">'+esc(t)+' 불러오는 중…</div>';
  if (window.matchMedia('(max-width:760px)').matches) p.scrollIntoView({behavior:'smooth', block:'start'});
  try {
    const r = await fetch('/api/signals/detail/' + encodeURIComponent(t));
    S.det = await r.json();
    if (S.det.error) throw new Error(S.det.error);
  } catch (e) { p.innerHTML = '<div class="empty">불러오지 못했습니다: '+esc(e.message)+'</div>'; return; }
  renderDetail();
}

function renderDetail() {
  const d = S.det, s = d.stats, tr = d.trend || {}, p = document.getElementById('panel');
  const cur = s && s.durations ? s.durations.current : null;
  let h = '<div class="bar" style="justify-content:space-between;align-items:baseline"><div><div style="font-size:21px;font-weight:600">'+esc(d.ticker)+' <span class="tag" style="font-size:14px">'+esc(d.name||'')+'</span></div><div class="tag">'+esc(d.market)+' · '+esc(d.tag)+'</div></div>'
    + (tr.state ? '<div>'+pill(tr.state)+' <span class="small num">'+(tr.state_sessions||'?')+'거래일째 · 기준 '+esc(tr.date)+'</span></div>' : '') + '</div>';
  if (s && s.chart) {
    h += '<div class="fig"><svg id="chart" role="img" aria-label="최근 1년 종가, SMA20, SMA120과 상태 색 띠"></svg></div>'
      + '<div class="bar small"><span><span class="dot" style="background:#e6edf3"></span> 종가</span><span><span class="dot" style="background:#7aa7ff"></span> SMA20</span><span><span class="dot" style="background:#f0b429"></span> SMA120</span><span>띠 = 상태 · 점 = 전환</span></div>';
    const du = s.durations.by_state;
    h += '<div class="h2">상태별 지속기간 (최근 5년, 거래일)</div><table class="mini"><thead><tr><th>상태</th><th>완료 구간</th><th>KM 중앙값</th><th>평균</th></tr></thead><tbody>'
      + ORDER.map(k => { const x = du[k] || {}; return '<tr><td><span class="dot" style="background:'+ST[k].c+'"></span> '+esc(ST[k].l)+'</td><td class="num">'+(x.n||0)+'</td><td class="num">'+(x.km_median==null?'—':x.km_median)+'</td><td class="num">'+(x.mean==null?'—':x.mean)+'</td></tr>'; }).join('')
      + '</tbody></table>';
    if (cur && cur.sessions != null) h += '<div class="small">지금 구간 '+cur.sessions+'거래일 = 같은 상태 완료 구간의 '+(cur.pct==null?'—':cur.pct+'분위')+'. 중앙값은 진행 중 구간을 중도절단으로 넣은 Kaplan-Meier.</div>';
    const H = s.hits;
    h += (s.absolute ? '<div class="h2">상태 진입 후 20거래일 절대수익 (최근 5년)</div><div class="small">이 종목은 시장 비교 기준 자신이라 초과수익이 항상 0입니다. 그래서 20거래일 수익 자체로 hit를 셉니다.</div>' : '<div class="h2">상태 진입 후 20거래일 초과수익 (vs '+esc(s.bench)+', 최근 5년)</div>') + '<div class="hs"><table class="mini"><thead><tr><th>진입 상태</th><th class="mob-hide">hit 정의</th><th>hit</th><th>95% CI</th><th>기준률</th><th>판정 (BH q='+s.bh_q+', '+s.bh_cells+'칸)</th></tr></thead><tbody>'
      + ORDER.map(k => { const x = H[k] || {}; const st = x.verdict && x.verdict.indexOf('기준률보다') === 0 ? 'color:var(--warn)' : 'color:var(--fg2)';
          return '<tr><td><span class="dot" style="background:'+ST[k].c+'"></span> '+esc(ST[k].l)+'</td><td class="mob-hide">'+(s.absolute?'수익':'초과')+(x.up?' &gt; 0':' &lt; 0')+'</td><td class="num">'+pct(x.rate)+' <span class="small">'+(x.h||0)+'/'+(x.n||0)+'</span></td><td class="num">'+(x.n?pct(x.ci_lo)+'–'+pct(x.ci_hi):'—')+'</td><td class="num">'+pct(x.base)+'</td><td style="text-align:left;'+st+'">'+esc(x.verdict||'')+'</td></tr>'; }).join('')
      + '</tbody></table></div><div class="small">상승 상태(추세 유지·반등 시도)는 '+(s.absolute?'수익':'초과')+' &gt; 0, 하락 상태(단기 이탈·검토)는 &lt; 0 이 hit. 판정은 '+(d.tag === '관심종목' ? '관심종목 칸끼리' : '범위 전체 칸에')+' Benjamini-Hochberg 보정을 적용한 결과.</div>';
    const P = s.pnl || {};
    h += '<div class="card bar" style="align-items:baseline;gap:14px"><span class="small">P&amp;L 5년: 추세 유지일 때만 보유 vs 계속 보유</span><span class="num" style="font-size:19px">'+pct(P.strat)+' vs '+pct(P.hold)+'</span><span class="small num">보유 비중 '+pct(P.exposure)+' · 현금 0% · 비용 미차감</span></div>';
  } else {
    h += '<div class="small">기본 범위 밖 종목이라 차트·지속기간·성과 통계를 계산하지 않았습니다.</div>';
  }
  h += '<div class="warn">'+esc(d.caveat)+'</div>';
  if (d.events && d.events.length) h += '<div class="h2">최근 전환</div><table class="mini"><tbody>' + d.events.map(e => '<tr><td class="num">'+esc(e.date)+(e.source==='rebuilt'?'<span class="rb">재계산</span>':'')+'</td><td style="text-align:left">'+pill(e.from_state)+' → '+pill(e.to_state)+'</td><td style="text-align:left;color:var(--fg3)">'+esc(e.why)+'</td></tr>').join('') + '</tbody></table>';
  h += '<div class="h2">관련 정보</div><div class="small" style="color:var(--fg3)">'+(d.flows ? '수급 ('+esc(d.flows.source)+'): '+flowsText(d.flows)+'<div class="small">'+esc(d.flows.note||'')+'</div>' : (d.market === 'US' ? '수급: US는 표시하지 않음' : '수급: 아직 수집 전'))+'</div>';
  const wlOnly = d.tag === '관심종목';
  h += (d.news || []).map(n => '<div class="small"><span class="num">'+esc(n.date)+'</span> '+(n.link ? '<a href="'+esc(n.link)+'" rel="noopener noreferrer" target="_blank">'+esc(n.title)+'</a>' : esc(n.title))+' <span>· '+esc(n.publisher||'')+'</span></div>').join('') || '<div class="small">뉴스 없음'+(d.market !== 'US' ? ' (Yahoo는 KR·TW 종목 기사를 거의 주지 않음)' : '')+'</div>';
  if (wlOnly && !d.valuation) h += '<div class="h2">밸류에이션 · 펀더멘털·스타일</div><div class="small">해당 없음: 관심종목은 CMP 체크리스트 유니버스 밖이라 Bloomberg 컨센서스와 팩터 점수가 없습니다 (ETF는 원래 없음).</div>';
  else { h += valHtml(d.valuation); h += fundHtml(d.fund_style); }
  p.innerHTML = h;
  draw();
  drawRank();
}

function niceTicks(lo, hi, n) {
  const raw = (hi - lo) / n, mag = Math.pow(10, Math.floor(Math.log10(raw))), r = raw / mag;
  const step = (r < 1.5 ? 1 : r < 3 ? 2 : r < 7 ? 5 : 10) * mag, out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(10));
  return {ticks: out, step};
}
function fmtPx(v, step) {
  const d = step >= 1 ? 0 : Math.min(4, Math.ceil(-Math.log10(step)));
  return v.toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d});
}
function draw() {
  const svg = document.getElementById('chart');
  if (!svg || !S.det || !S.det.stats) return;
  const c = S.det.stats.chart, n = c.dates.length;
  const GR = 52, GB = 18, W = svg.clientWidth - GR, H = svg.clientHeight - GB;
  if (W <= 0 || n < 2) return;
  const vals = c.close.concat(c.sma20, c.sma120).filter(v => v != null);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.04 || hi * 0.02; lo -= pad; hi += pad;
  const X = i => (i / (n - 1) * W).toFixed(1), Y = v => (H - (v - lo) / (hi - lo) * H).toFixed(1);
  const line = (a, col, w, dash) => { let d = '', on = false; a.forEach((v, i) => { if (v == null) { on = false; return; } d += (on ? 'L' : 'M') + X(i) + ' ' + Y(v); on = true; }); return '<path d="'+d+'" fill="none" stroke="'+col+'" stroke-width="'+w+'"'+(dash?' stroke-dasharray="3 2"':'')+'/>'; };
  const fills = ['rgba(46,160,67,.16)','rgba(210,153,34,.18)','rgba(139,148,158,.16)','rgba(248,81,73,.18)'];
  let g = '', b0 = 0;
  for (let i = 1; i <= n; i++) if (i === n || c.state[i] !== c.state[b0]) { if (c.state[b0] >= 0) g += '<rect x="'+X(b0)+'" y="0" width="'+Math.max(1, (i - b0) / (n - 1) * W).toFixed(1)+'" height="'+H+'" fill="'+fills[c.state[b0]]+'"/>'; b0 = i; }
  // price axis (right): gridlines + labels
  const {ticks, step} = niceTicks(lo, hi, Math.max(3, Math.min(6, Math.floor(H / 40))));
  const yl = c.close[n - 1] == null ? -99 : +Y(c.close[n - 1]);
  ticks.filter(v => +Y(v) > 8 && +Y(v) < H - 4).forEach(v => { const y = Y(v); g += '<line x1="0" x2="'+W+'" y1="'+y+'" y2="'+y+'" stroke="#30363d" stroke-width="1" stroke-dasharray="2 3"/>'; if (Math.abs(+y - yl) < 15) return; g += '<text x="'+(W + 6)+'" y="'+(+y + 4)+'" fill="#9aa7b4" font-size="11">'+esc(fmtPx(v, step))+'</text>'; });
  g += '<line x1="'+W+'" x2="'+W+'" y1="0" y2="'+H+'" stroke="#3d4652" stroke-width="1"/>';
  // month axis (bottom): tick at the first session of each month; every 2nd label when narrow
  const firsts = [];
  for (let i = 1; i < n; i++) if (c.dates[i].slice(0, 7) !== c.dates[i-1].slice(0, 7)) firsts.push(i);
  const every = W / Math.max(1, firsts.length) < 38 ? 2 : 1;
  let lastX = -99;
  const jan = new Set(firsts.filter(i => c.dates[i].slice(5, 7) === '01'));
  firsts.forEach((i, k) => { const x = X(i), m = c.dates[i].slice(5, 7), yy = c.dates[i].slice(2, 4);
    g += '<line x1="'+x+'" x2="'+x+'" y1="'+H+'" y2="'+(H + 4)+'" stroke="#6e7781" stroke-width="1"/>';
    const nextJan = firsts[k + 1] != null && jan.has(firsts[k + 1]) && +X(firsts[k + 1]) - x < 44;
    if (m !== '01' && (k % every !== 0 || +x - lastX < 44 || nextJan)) return;
    if (+x > 14 && +x < W - 14) lastX = +x, g += '<text x="'+x+'" y="'+(H + 15)+'" fill="'+(m === '01' ? '#e6edf3' : '#9aa7b4')+'" font-size="11" text-anchor="middle">'+(m === '01' ? esc('20'+yy+'.1') : esc(+m + '월'))+'</text>'; });
  g += '<line x1="0" x2="'+W+'" y1="'+H+'" y2="'+H+'" stroke="#3d4652" stroke-width="1"/>';
  g += line(c.sma120, '#f0b429', 1.6) + line(c.sma20, '#7aa7ff', 1.2, true) + line(c.close, '#e6edf3', 1.4);
  for (let i = 1; i < n; i++) if (c.state[i] !== c.state[i-1] && c.state[i] >= 0 && c.state[i-1] >= 0) g += '<circle cx="'+X(i)+'" cy="'+Y(c.close[i])+'" r="3.5" fill="'+ST[ORDER[c.state[i]]].c+'" stroke="#0d1117" stroke-width="1.5"/>';
  const last = c.close[n - 1];
  if (last != null) g += '<rect x="'+(W + 1)+'" y="'+(+Y(last) - 8)+'" width="'+(GR - 2)+'" height="16" rx="3" fill="#e6edf3"/><text x="'+(W + 6)+'" y="'+(+Y(last) + 4)+'" fill="#0d1117" font-size="11" font-weight="600">'+esc(fmtPx(last, step / 10))+'</text>';
  svg.innerHTML = g;
}
function zcol(z) {
  if (z == null) return '#30363d';
  const t = Math.max(-2.5, Math.min(2.5, z)) / 2.5;
  return t >= 0 ? 'rgba(46,160,67,'+(0.15 + 0.85*t).toFixed(2)+')' : 'rgba(248,81,73,'+(0.15 - 0.85*t).toFixed(2)+')';
}
function valHtml(v) {
  let h = '<div class="h2">밸류에이션 (Bloomberg 컨센서스, 월말, 달력연도 기준)</div>';
  if (!v) return h + '<div class="small">밸류에이션 데이터 없음: 체크리스트 유니버스 밖이거나 아직 적재 전입니다.</div>';
  const f = (x, d=1) => x == null ? '—' : Number(x).toFixed(d);
  const g = x => x == null ? '—' : (x >= 0 ? '+' : '') + (x * 100).toFixed(1) + '%';
  const lab = r => r.period === 'NTM' ? '12개월 선행' : (r.year + '년');
  const meth = r => !r.method || r.method === 'fy' ? '' : r.method.indexOf('blend') >= 0 ? ' <span class="small" title="분기 컨센서스가 없어 두 회계연도를 개월 수로 가중한 근사치">≈</span>' : '';
  const fyNote = v.calendarized ? '<div class="small">이 종목은 '+esc(v.fy_end_month)+'월 결산입니다. 달력연도 EPS = 겹치는 회계연도들의 Bloomberg EPS(발표된 해는 실적) × 그해에 속하는 분기 비중이며, 분기 비중은 분기 컨센서스로 계산했습니다 ('+v.rows[0].year+'년 = '+Object.entries(v.rows[0].mix||{}).map(([k,n]) => esc(k)).join(' + ')+'의 해당 분기). ≈ 표시는 분기 값이 없어 개월 수 비중(예: 4/12)을 쓴 근사치입니다. 이익이 한 해 안에서 급변하는 종목은 근사치가 크게 틀릴 수 있습니다. PB는 연말 BPS를 두 결산일 사이에서 보간했습니다.</div>' : '';
  h += '<table class="mini"><thead><tr><th>기간</th><th>PE (배)</th><th>PB (배)</th><th>EPS 성장률 (%)</th></tr></thead><tbody>'
    + v.rows.map(r => '<tr><td>'+esc(lab(r))+'</td><td class="num">'+(r.pe == null && r.loss ? '<span class="small">적자</span>' : r.pe != null && r.pe > 200 ? '&gt;200' : f(r.pe))+'</td><td class="num">'+(r.pb == null && r.pe != null ? '<span class="small">자본잠식·없음</span>' : r.pb != null && r.pb > 100 ? '&gt;100' : f(r.pb, 2))+'</td><td class="num">'+(r.growth == null && r.eps_prev != null && r.eps_prev <= 0 ? '<span class="small">적자 기준</span>' : g(r.growth))+meth(r)+'</td></tr>').join('')
    + '</tbody></table>' + fyNote
    + '<div class="small">기준 '+esc(v.asof)+' 월말 · 출처 '+esc(v.source)+' · EPS 성장률: 각 연도 EPS ÷ 전년 EPS − 1 (발표된 해는 Bloomberg 컨센서스 기준 실적), 12개월 선행 = 향후 12개월 EPS ÷ 직전 12개월 EPS − 1 (직전 12개월 중 미발표 분기는 추정치) · 기준 EPS가 0 이하이면 성장률 표시 안 함 · 12개월 선행 PE·PB는 Bloomberg BF 값 · 리츠는 EPS 기반 PE·성장률이 의미 없음 · 월 1회 갱신</div>';
  return h;
}
function fundHtml(f) {
  let h = '<div class="h2">펀더멘털·스타일 (주간 CMP 체크리스트)</div>';
  if (!f || typeof f !== 'object' || !(f.history || []).length) return h + '<div class="small">점수 이력 없음: 체크리스트 유니버스 밖이거나 아직 저장 전입니다.</div>';
  const hs = f.history, last = hs[hs.length - 1];
  h += '<div class="small">기준 '+esc(f.asof)+' · 순위 '+(last.rank == null ? '없음' : Math.round(last.rank))+' · 종합 '+(last.score == null ? '—' : Number(last.score).toFixed(2))+' · F '+(last.F == null ? '—' : Number(last.F).toFixed(2))+' · S '+(last.S == null ? '—' : Number(last.S).toFixed(2))+(f.regime ? ' · 레짐 '+esc(f.regime.pmi)+'/'+esc(f.regime.rate) : '')+'</div>';
  h += '<div class="fig" style="height:120px"><svg id="rankpath" role="img" aria-label="CMP 순위 경로, 20위와 30위 선"></svg></div><div class="small">순위 경로 (위가 1위) · 실선 20위 = 편입, 점선 30위 = 유지 한계</div>';
  const rows = hs.slice(-12);
  h += '<div class="h2">팩터 z (최근 '+rows.length+'주)</div><div class="hs"><table class="mini hm"><thead><tr><th>주</th>'+Object.values(FL).map(l => '<th>'+l+'</th>').join('')+'<th>종합</th></tr></thead><tbody>'
    + rows.slice().reverse().map(r => '<tr><th class="num" style="text-align:left">'+esc(String(r.date).slice(5))+(r.source==='rebuilt'?'<span class="rb">재</span>':'')+'</th>'
      + Object.keys(FL).concat(['score_raw']).map(k => '<td style="background:'+zcol(r[k])+'">'+(r[k] == null ? '—' : Number(r[k]).toFixed(1))+'</td>').join('') + '</tr>').join('')
    + '</tbody></table></div>';
  const cs = (f.contrib || []).filter(c => c.contrib != null);
  if (cs.length) {
    const mx = Math.max(...cs.map(c => Math.abs(c.contrib)), 0.01);
    h += '<div class="h2">종합점수 기여 (최근 주, 근사)</div><table class="mini"><tbody>' + cs.map(c => '<tr><td>'+esc(c.label)+'</td><td class="num">z '+Number(c.z).toFixed(2)+' × '+Number(c.weight).toFixed(2)+'</td><td style="width:45%;text-align:left">'
      + '<span class="cb" style="width:'+(Math.abs(c.contrib)/mx*100).toFixed(0)+'%;background:'+(c.contrib >= 0 ? '#2ea043' : '#f85149')+'"></span> <span class="num small">'+(c.contrib >= 0 ? '+' : '')+Number(c.contrib).toFixed(2)+'</span></td></tr>').join('')
      + '</tbody></table><div class="small">이익수정 1/3 + 스타일 2/3 (레짐 가중). 날짜별 재표준화와 13주 평균 전이라 합계는 순위 점수와 비례만 합니다.</div>';
  }
  if ((f.events || []).length) h += '<div class="h2">최근 펀더멘털·스타일 변화</div><table class="mini"><tbody>' + f.events.map(e => '<tr><td class="num">'+esc(e.date)+(e.source==='rebuilt'?'<span class="rb">재계산</span>':'')+'</td><td style="text-align:left">'+kb(e.kind)+' '+esc(e.label)+'</td><td style="text-align:left;color:var(--fg3)">'+esc(e.why)+'</td><td style="text-align:left;color:var(--fg2)">'+esc(e.verdict||'')+'</td></tr>').join('') + '</tbody></table>';
  const th = f.thresholds || {};
  const ks = Object.keys(FL).concat(['score_raw']).filter(k => th[k] && th[k].k != null);
  h += '<div class="small">'+(ks.length ? '표시 기준 |Δz| ≥ ' + ks.map(k => (FL[k] || '종합')+' '+Number(th[k].k).toFixed(2)+(th[k].informative ? '' : '*')).join(', ') + ' (* = 예측력 미확인, 큰 변화만 표시)' : '표시 기준 연구 전: 순위권·레짐 변화만 표시')+'. '+esc(f.note||'')+'</div>';
  return h;
}
function drawRank() {
  const svg = document.getElementById('rankpath');
  const f = S.det && S.det.fund_style;
  if (!svg || !f || !f.history) return;
  const hs = f.history.filter(r => r.rank != null), W = svg.clientWidth, H = svg.clientHeight - 14;
  if (!W || hs.length < 2) { svg.innerHTML = '<text x="4" y="16" fill="#9aa7b4" font-size="12">순위 이력이 2주 미만</text>'; return; }
  const mx = Math.max(60, ...hs.map(r => r.rank)), n = hs.length;
  const X = i => (i / (n - 1) * W).toFixed(1), Y = v => ((v - 1) / (mx - 1) * H).toFixed(1);
  let g = '<line x1="0" x2="'+W+'" y1="'+Y(20)+'" y2="'+Y(20)+'" stroke="#2ea043" stroke-width="1"/><line x1="0" x2="'+W+'" y1="'+Y(30)+'" y2="'+Y(30)+'" stroke="#d29922" stroke-width="1" stroke-dasharray="3 2"/>';
  g += '<path d="'+hs.map((r, i) => (i ? 'L' : 'M') + X(i) + ' ' + Y(r.rank)).join('')+'" fill="none" stroke="#7aa7ff" stroke-width="1.6"/>';
  g += '<text x="2" y="'+(H+12)+'" fill="#9aa7b4" font-size="11">'+esc(hs[0].date)+'</text><text x="'+(W-2)+'" y="'+(H+12)+'" fill="#9aa7b4" font-size="11" text-anchor="end">'+esc(hs[n-1].date)+' · '+Math.round(hs[n-1].rank)+'위</text>';
  svg.innerHTML = g;
}
const ro = new ResizeObserver(() => { draw(); drawRank(); });
ro.observe(document.getElementById('panel'));
load();
}
</script>
</body>
</html>"""


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def index(path=""):
    return PAGE_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}

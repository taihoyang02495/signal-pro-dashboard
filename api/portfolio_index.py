"""
portfolio_index.py — GET /portfolio
The checklist model portfolio page (data: /api/portfolio/*).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from flask import Flask, Response  # noqa: E402

app = Flask(__name__)
from lib import site_auth  # noqa: E402
site_auth.install(app, page=True)

PAGE_HTML = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="robots" content="noindex">
<title>Signal Pro — Model Portfolio</title>
<style>
:root { --bg:#0d1117; --bg2:#161b22; --bg3:#21262d; --fg:#e6edf3; --fg2:#8b949e; --border:#30363d;
        --accent:#58a6ff; --pos:#3fb950; --neg:#f85149; --warn:#f0883e; --bench:#8b949e; }
* { margin:0; padding:0; box-sizing:border-box; }
body { background:var(--bg); color:var(--fg); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; font-size:13px; }
.nav-bar { border-bottom:1px solid #2a3a5e; padding:0 24px; display:flex; }
.nav-link { padding:10px 20px; color:var(--fg2); text-decoration:none; font-size:13px; font-weight:600; border-bottom:2px solid transparent; }
.nav-link:hover { color:var(--fg); }
.nav-link.active { color:var(--accent); border-bottom-color:var(--accent); }
.toolbar { background:var(--bg2); border-bottom:1px solid #2a3a5e; padding:12px 24px; display:flex; align-items:center; justify-content:space-between; gap:16px; flex-wrap:wrap; }
.toolbar h1 { font-size:18px; color:var(--accent); font-weight:700; letter-spacing:1px; }
.tabs button { background:transparent; border:1px solid var(--border); color:var(--fg2); padding:6px 14px; border-radius:6px; margin-left:6px; cursor:pointer; font-weight:600; }
.tabs button.on { border-color:var(--accent); color:var(--accent); }
.meta { color:var(--fg2); font-size:12px; }
main { padding:16px 24px 48px; max-width:1500px; }
.note { background:#2d2208; border:1px solid #5c4813; color:#e3b341; padding:8px 12px; border-radius:6px; margin-bottom:14px; font-size:12px; }
.kpis { display:grid; grid-template-columns:repeat(auto-fill,minmax(130px,1fr)); gap:8px; margin-bottom:16px; }
.kpi { background:var(--bg2); border:1px solid var(--border); border-radius:8px; padding:10px 12px; }
.kpi .l { color:var(--fg2); font-size:11px; }
.kpi .v { font-size:18px; font-weight:700; margin-top:4px; font-variant-numeric:tabular-nums; }
.grid2 { display:grid; grid-template-columns:2fr 1fr; gap:16px; margin-bottom:16px; }
@media (max-width:1000px) { .grid2 { grid-template-columns:1fr; } }
.card { background:var(--bg2); border:1px solid var(--border); border-radius:8px; padding:12px 14px; margin-bottom:16px; overflow-x:auto; }
.card h2 { font-size:13px; color:var(--fg); margin-bottom:10px; font-weight:700; }
.card h2 small { color:var(--fg2); font-weight:400; margin-left:6px; }
table { border-collapse:collapse; width:100%; font-variant-numeric:tabular-nums; }
th, td { padding:5px 8px; border-bottom:1px solid var(--bg3); text-align:right; white-space:nowrap; }
th { color:var(--fg2); font-weight:600; font-size:11px; cursor:pointer; position:sticky; top:0; background:var(--bg2); }
td.l, th.l { text-align:left; }
tr.held td { background:rgba(88,166,255,0.07); }
.pos { color:var(--pos); } .neg { color:var(--neg); } .dim { color:var(--fg2); }
.tag { display:inline-block; padding:1px 6px; border-radius:4px; font-size:11px; font-weight:600; }
.tag.buy { background:rgba(63,185,80,.15); color:var(--pos); }
.tag.sell { background:rgba(248,81,73,.15); color:var(--neg); }
.tag.na { background:var(--bg3); color:var(--fg2); }
.tag.warn { background:rgba(240,136,62,.15); color:var(--warn); }
.bar { height:10px; background:var(--bg3); position:relative; width:160px; display:inline-block; vertical-align:middle; }
.bar i { position:absolute; top:0; height:10px; }
#lens .cols { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr)); gap:16px; }
#lens .cols > div { min-width:0; overflow-x:auto; }
#lens td.wrap { white-space:normal; min-width:120px; }
#lens th, #lens td { padding:5px 6px; }
.legend span { margin-right:14px; font-size:12px; color:var(--fg2); }
.legend b { display:inline-block; width:12px; height:3px; vertical-align:middle; margin-right:4px; }
svg text { fill:var(--fg2); font-size:10px; }
.err { color:var(--neg); padding:20px; }
</style>
</head>
<body>
<div class="nav-bar">
  <a href="/" class="nav-link">Signals DB</a>
  <a href="/dashboard" class="nav-link">Dashboard</a>
  <a href="/holdings" class="nav-link">Holdings</a>
  <a href="/portfolio" class="nav-link active">Model Portfolio</a>
  <a href="/ticker" class="nav-link">Single Ticker</a>
</div>
<div class="toolbar">
  <h1>MODEL PORTFOLIO <span class="meta">checklist · 20 names · cmp-v2.1</span></h1>
  <div class="tabs" id="tabs"></div>
  <div class="meta" id="asof"></div>
</div>
<main id="main"><div class="meta">Loading…</div></main>
<script>
const MKTS = ["US","KR","TW","ALL"];
const FACT = ["growth","quality","revision","value","momentum","lowvol"];
const FLAB = {growth:"성장",quality:"퀄리티",revision:"리비전",value:"밸류",momentum:"모멘텀",lowvol:"저변동",F:"리비전 레이어",S:"스타일(레짐 가중)"};
const RLAB = {Expansion:"확장",Slowdown:"둔화",Contraction:"수축",Recovery:"리커버리",Rising:"금리↑",Falling:"금리↓",Flat:"금리 보합"};
let MKT = new URLSearchParams(location.search).get("m") || "US";
const pct = (x,d=1) => (x==null||isNaN(x)) ? "—" : (x*100).toFixed(d)+"%";
const num = (x,d=2) => (x==null||isNaN(x)) ? "—" : Number(x).toFixed(d);
const cls = x => (x==null||isNaN(x)) ? "dim" : (x>=0 ? "pos":"neg");
const px = x => (x==null||isNaN(x)) ? "—" : (x>=1000 ? Math.round(x).toLocaleString() : Number(x).toFixed(2));
const esc = s => String(s==null?"":s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const TRC={uptrend:'var(--pos)',short_break:'#d29922',rebound:'var(--bench)',weak:'var(--neg)'};
const TRL={uptrend:'추세 유지',short_break:'단기 이탈',rebound:'반등 시도',weak:'추세 약화·검토'};
function trend(t){ if(!t||!t.state) return '<span class="tag na">데이터 부족</span>';
  const c=TRC[t.state]||'var(--bench)', n=t.state_sessions;
  const tip=`120일선 ${t.above120?'위':'아래'}${t.dist120!=null?' ('+(t.dist120*100).toFixed(1)+'%)':''} · 20/120 ${t.align==='up'?'정배열':'역배열'} · 표시 전용`;
  return `<span class="tag" title="${tip}" style="background:transparent;border:1px solid ${c};color:${c}">${TRL[t.state]}</span> <span class="dim" style="font-size:10px">${n!=null?n+'일':''}${n!=null&&n<5?' · 신규':''}</span>`; }
const WKL={align_down:'20/120 역배열',below120:'120일선 하회'};
function tech(t){ if(!t) return '<span class="tag na">n/a</span>'; const s=t.toLowerCase();
  return (s.startsWith("buy")||(s.includes("in position")&&!s.includes("no position"))) ? '<span class="tag buy">BUY</span>' : '<span class="tag sell">SELL</span>'; }
function zcell(z){ if(z==null||isNaN(z)) return '<td class="dim">—</td>'; const a=Math.min(Math.abs(z)/2,1);
  const c = z>=0 ? `rgba(63,185,80,${0.12+0.5*a})` : `rgba(248,81,73,${0.12+0.5*a})`; return `<td style="background:${c}">${z.toFixed(2)}</td>`; }

function tabs(){ document.getElementById("tabs").innerHTML = MKTS.map(m =>
  `<button class="${m===MKT?'on':''}" onclick="go('${m}')">${m==="ALL"?"ALL (USD)":m}</button>`).join(""); }
function go(m){ MKT=m; history.replaceState(null,"","?m="+m); tabs(); load(); }

function chart(nav){
  if(!nav || nav.length<2) return '<div class="meta">아직 체결 전입니다. 첫 체결 후 일간 NAV가 표시됩니다.</div>';
  const W=900,H=260,P=34; const ys=nav.flatMap(r=>[r.nav,r.bench]).filter(v=>v!=null);
  let lo=Math.min(...ys), hi=Math.max(...ys); const pad=(hi-lo)*0.1||1; lo-=pad; hi+=pad;
  const x=i=>P+(W-2*P)*i/(nav.length-1), y=v=>H-P-(H-2*P)*(v-lo)/(hi-lo);
  const path=k=>nav.map((r,i)=>(i?"L":"M")+x(i).toFixed(1)+","+y(r[k]).toFixed(1)).join("");
  let g=""; for(let t=0;t<=4;t++){ const v=lo+(hi-lo)*t/4; g+=`<line x1="${P}" x2="${W-P}" y1="${y(v)}" y2="${y(v)}" stroke="#21262d"/><text x="2" y="${y(v)+3}">${v.toFixed(1)}</text>`; }
  const step=Math.max(1,Math.floor(nav.length/6)); let xl="";
  for(let i=0;i<nav.length;i+=step) xl+=`<text x="${x(i)-20}" y="${H-10}">${String(nav[i].date).slice(5,10)}</text>`;
  return `<div class="legend"><span><b style="background:var(--accent)"></b>Portfolio</span><span><b style="background:var(--bench)"></b>Benchmark</span></div>
  <svg viewBox="0 0 ${W} ${H}" width="100%">${g}${xl}<path d="${path("bench")}" fill="none" stroke="#8b949e" stroke-width="1.5"/><path d="${path("nav")}" fill="none" stroke="#58a6ff" stroke-width="2"/></svg>`;
}
function kpis(s, extra){
  s=s||{}; const few=!(s.days>=20); const g=(v,f)=> few ? '<span class="dim" style="font-size:12px">20일 이후</span>' : f(v);
  const k=[["누적 수익",pct(s.cum,2),cls(s.cum)],["벤치마크",pct(s.bench_cum,2),cls(s.bench_cum)],["초과 수익",pct(s.excess_cum,2),cls(s.excess_cum)],
   ["연환산",s.ann==null?"1년 미만":pct(s.ann),cls(s.ann)],["추적오차",g(s.te,pct),""],["정보비율",g(s.ir,num),cls(s.ir)],["샤프",g(s.sharpe,num),cls(s.sharpe)],
   ["최대낙폭",pct(s.mdd),"neg"],["베타",g(s.beta,num),""],["일간 승률",pct(s.hit,0),""],...(extra||[])];
  return '<div class="kpis">'+k.map(([l,v,c])=>`<div class="kpi"><div class="l">${l}</div><div class="v ${c}">${v}</div></div>`).join("")+'</div>';
}
function sortable(id){ const t=document.getElementById(id); if(!t) return;
  t.querySelectorAll("th").forEach((th,i)=>th.onclick=()=>{ const rows=[...t.tBodies[0].rows]; const asc=th.dataset.s!=="a"; th.dataset.s=asc?"a":"d";
    rows.sort((a,b)=>{ const A=a.cells[i].dataset.v??a.cells[i].innerText, B=b.cells[i].dataset.v??b.cells[i].innerText; const x=parseFloat(A), y=parseFloat(B);
      const r=(!isNaN(x)&&!isNaN(y))? x-y : String(A).localeCompare(String(B)); return asc?r:-r; }); rows.forEach(r=>t.tBodies[0].appendChild(r)); }); }

function shadowCard(rows){
  const ma=rows.filter(r=>r.kind==="ma_compare").map(r=>{const p=r.payload||{};
    return `<tr><td class="l">${esc(r.month)}</td><td>${p.n??""}</td><td>${p.below120??""} / ${p.below200??""}</td><td>${pct(p.position_disagree,0)}</td><td>${p.align_down_20_120??""} / ${p.align_down_50_200??""}</td><td>${pct(p.align_disagree,0)}</td></tr>`}).join("");
  const tw=rows.filter(r=>r.kind==="common_result").map(r=>{const p=r.payload||{};
    return `<tr><td class="l">${esc(r.month)}</td><td>${p.n_held??0}</td><td class="${cls(p.book)}">${pct(p.book)}</td><td>${pct(p.ew_universe)}</td><td class="${cls(p.excess)}">${pct(p.excess)}</td><td>${num(p.random_pctile,0)}</td></tr>`}).join("");
  const empty='<tr><td class="l dim" colspan="6">첫 월말이 지나면 기록됩니다.</td></tr>';
  return `<div class="card"><h2>추세 표시 그림자 비교 (월말) <small>선택 = 120일선 + 20/120 · 사전등록 선택 = 200일선 + 50/200 · 표시만, 순위·주문에 쓰지 않음</small></h2>
    <table><thead><tr><th class="l">월</th><th>종목 수</th><th>120일선 아래 / 200일선 아래</th><th>위치 불일치</th><th>20/120 역배열 / 50/200 역배열</th><th>배열 불일치</th></tr></thead><tbody>${ma||empty}</tbody></table>`
    + (MKT==="TW" ? `<h2 style="margin-top:10px">대만 공통규칙 그림자 장부 <small>12-1 모멘텀 상위 20% + 200일선 위, 동일가중, 월간 · 기준 미달 규칙 · 12개월 뒤 누적 초과수익 0 이하이고 무작위 하위 10%면 중단 (2027-12 검토)</small></h2>
    <table><thead><tr><th class="l">보유 월</th><th>종목 수</th><th>장부</th><th>전체 동일가중</th><th>초과</th><th>무작위 대비 백분위</th></tr></thead><tbody>${tw||empty}</tbody></table>` : "")
    + `</div>`;
}
function noteCell(w){
  const k=esc(JSON.stringify({market:w.market||MKT,ticker:w.ticker,onset_date:w.onset_date,kind:w.kind}));
  const opt=v=>`<option value="${v}"${(w.followed||"")===v?" selected":""}>${v||"—"}</option>`;
  return `<span class="wn" data-k="${k}"><select onchange="saveNote(this)">${opt("")}${opt("따름")}${opt("무시")}</select> <input size="18" placeholder="메모" value="${esc(w.note||"")}" onchange="saveNote(this)"> <small class="dim"></small></span>`;
}
async function saveNote(el){
  const box=el.closest(".wn"), msg=box.querySelector("small");
  const body={...JSON.parse(box.dataset.k), followed:box.querySelector("select").value, note:box.querySelector("input").value};
  msg.textContent="저장 중…";
  try{ const r=await fetch("/api/portfolio/warning-note",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
       msg.textContent = r.ok ? "저장됨" : "실패 "+r.status; }
  catch(e){ msg.textContent="실패"; }
}
// 투자철학 점검 (표시 전용, cmp_data/lens.json)
let LENS=null;
const QL={C:["지속","ROE가 최근 20개 분기 중 80% 이상 기준을 넘었고 지금도 넘음","buy"],W:["순환","평균 ROE는 기준을 넘지만 넘은 분기가 80%에 못 미치거나 지금은 못 넘음","warn"],R:["미달","평균 ROE가 기준에 못 미침","sell"]};
async function lens(){ if(!LENS) LENS=await fetch("/api/portfolio/lens").then(r=>r.ok?r.json():null).catch(()=>null); return LENS; }
function qcell(t){ const x=((((LENS||{}).markets||{})[MKT]||{}).names||{})[t]; if(!x||!x.grp) return '<td class="l" data-v="-1"><span class="tag na">이력 부족</span></td>';
  const q=QL[x.grp]; return `<td class="l" data-v="${x.share}"><span class="tag ${q[2]}" title="${q[1]}">${q[0]}</span> <span class="dim">${pct(x.share,0)}</span></td>`; }
function lensCard(pos){
  const L=LENS, v=((L||{}).markets||{})[MKT]; if(!v) return '';
  const g={C:0,W:0,R:0,na:0}; pos.forEach(p=>{const x=v.names[p.ticker]; g[(x&&x.grp)||"na"]++;});
  const n=pos.length||1, r=v.risk;
  const q=["C","W","R"].map(k=>`<tr><td class="l wrap"><span class="tag ${QL[k][2]}">${QL[k][0]}</span> <span class="dim">${QL[k][1]}</span></td><td>${g[k]}종목</td><td>${pct(g[k]/n,0)}</td><td class="dim">${pct(v.universe[k],0)}</td></tr>`).join("")
    + (g.na?`<tr><td class="l dim">이력 부족 (12개 분기 미만)</td><td>${g.na}종목</td><td>${pct(g.na/n,0)}</td><td class="dim">—</td></tr>`:"");
  const st=r.stress.map(s=>`<tr><td class="l">${esc(s.name)}</td><td class="${cls(s.book)}">${pct(s.book)}</td><td>${pct(s.index)}</td><td class="dim">${s.n}/20</td></tr>`).join("");
  const cy=L.cycles.map(c=>`<tr><td class="l">${esc(c.cycle)}</td><td class="l wrap">${esc(c.label)}</td><td>${num(c.value)}${esc(c.unit)}</td><td>${c.chg6m>0?"+":""}${num(c.chg6m)}</td><td>${pct(c.pctile,0)}</td></tr>`).join("")
    + L.cycles_missing.map(c=>`<tr><td class="l">${esc(c.cycle)}</td><td class="l dim wrap" colspan="4">${esc(c.why)}</td></tr>`).join("");
  return `<div class="card" id="lens"><h2>투자철학 점검 <small>${esc(L.asof)} 데이터 · 결정 ${esc(L.decision_id)} 기준 · 표시 전용, 순위와 주문에 쓰지 않음</small></h2>
   <div class="note">퀄리티 표시는 수익 예측이 아닙니다. 지속 ROE 종목만 오래 보유하는 장부는 사전등록 기준을 통과하지 못했습니다(세 시장 중 한국만 통과, 2011-26).</div>
   <div class="cols">
   <div><h2>ROE가 자본비용을 꾸준히 넘는가 <small>기준 ${num(L.hurdle)}% = 미 10년물 + 5%p (가정)</small></h2><table><thead><tr><th class="l">구분</th><th>보유</th><th>비중</th><th>유니버스</th></tr></thead><tbody>${q}</tbody></table></div>
   <div><h2>같은 종목이 과거 위기에 겪은 수익률 <small>동일가중, 지금 종목 기준</small></h2><table><thead><tr><th class="l">구간</th><th>보유 종목</th><th>지수</th><th>종목 수</th></tr></thead><tbody>${st}</tbody></table>
     <div class="meta" style="margin-top:8px">최근 ${r.months}개월: 베타 ${num(r.beta)} · 변동성 ${pct(r.vol,0)} (지수 ${pct(r.index_vol,0)}) · 종목 간 평균 상관 ${num(r.avg_corr)}</div></div>
   <div><h2>사이클 <small>백분위 = 2009-12 이후</small></h2><table><thead><tr><th class="l">사이클</th><th class="l">지표</th><th>현재</th><th>6개월 변화</th><th>백분위</th></tr></thead><tbody>${cy}</tbody></table></div></div></div>`;
}
async function load(){
  const main=document.getElementById("main"); main.innerHTML='<div class="meta">Loading…</div>';
  let d; try { d = await fetch("/api/portfolio/data?market="+MKT).then(r=>r.json()); } catch(e){ main.innerHTML='<div class="err">'+e+'</div><div id="bf"></div>'; loadBF(); return; }
  if(d.error){ main.innerHTML='<div class="err">'+esc(d.error)+'</div><div id="bf"></div>'; loadBF(); return; }
  const note='<div class="note">검증되지 않은 체크리스트 포트폴리오입니다(cmp-v2.1: 리비전 1/3 + 레짐 가중 5개 스타일 2/3, 3개월 평균 점수, 빈자리는 순위대로만 채움. 기술 추세는 표시와 검토 경고 전용). 사전등록 기준(DSR)을 통과하지 못했고, 성과는 비용 차감 후·현지통화 기준(ALL은 USD)이며 시가 체결로 기록됩니다. 결정은 portfolio/decisions/ 파일로 체결 전에 커밋됩니다.</div>';
  if(MKT==="ALL"){
    const rows=Object.entries(d.markets||{}).map(([m,v])=>{const s=v.stats||{}; return `<tr><td class="l"><a href="?m=${m}" style="color:var(--accent)">${m}</a></td><td class="l dim">${esc(v.benchmark||"")}</td><td class="${cls(s.cum)}">${pct(s.cum,2)}</td><td>${pct(s.bench_cum,2)}</td><td class="${cls(s.excess_cum)}">${pct(s.excess_cum,2)}</td><td>${pct(s.te)}</td><td>${num(s.ir)}</td><td>${pct(s.mdd)}</td><td class="dim">${esc(v.last_session||"")}</td></tr>`}).join("");
    main.innerHTML = note + kpis((d.meta||{}).stats) + `<div class="card"><h2>USD 합산 <small>시장당 USD 100mn 동일 배분, 일간 환율 환산 (Yahoo KRW=X, TWD=X)</small></h2>${chart(d.nav)}</div>
      <div class="card"><h2>시장별 요약</h2><table><thead><tr><th class="l">시장</th><th class="l">벤치마크</th><th>누적</th><th>벤치마크</th><th>초과</th><th>추적오차</th><th>IR</th><th>MDD</th><th>최근 세션</th></tr></thead><tbody>${rows}</tbody></table></div>`;
    document.getElementById("asof").textContent = ""; return;
  }
  await lens();
  const m=d.meta||{}, s=m.stats||{}, cl=d.checklist||{};
  document.getElementById("asof").innerHTML = `점수 기준 ${esc(cl.asof||"—")} · 테크니컬 ${esc(cl.tech_asof||"—")} · 최근 세션 ${esc(m.last_session||"—")} · 갱신 ${esc(m.updated_at||"—")} UTC`;
  const extra=[["보유 종목",String((d.positions||[]).length),""],["누적 회전율",pct(m.turnover_total,0),""]];
  const al=(m.alerts||[]).map(a=>`<tr><td class="l">${esc(a.ticker)}</td><td class="l">${a.kind==="exit-near"?'<span class="tag warn">편출 임박</span>':'<span class="tag sell">검토</span>'}</td><td class="l dim">${esc(a.detail)}${a.since?' · '+esc(a.since)+'부터':''}</td></tr>`).join("") || '<tr><td class="l dim" colspan="3">경고 없음</td></tr>';
  const wl=(d.warnings||[]).map(w=>`<tr><td class="l">${esc(w.onset_date)}</td><td class="l">${esc(w.ticker)}</td><td class="l">${esc(WKL[w.kind]||w.kind)}</td><td class="${cls(w.ret63)}">${pct(w.ret63)}</td><td class="neg">${pct(w.worst63)}</td><td>${pct(w.bench63)}</td><td class="l">${noteCell(w)}</td></tr>`).join("")
    || '<tr><td class="l dim" colspan="7">아직 기록 없음</td></tr>';
  const ex=m.exposure||{}; const expo=[...FACT,"F","S"].map(f=>{const v=ex[f]; const w=Math.min(Math.abs(v||0)/1.5,1)*80;
    return `<tr><td class="l">${FLAB[f]}</td><td>${num(v)}</td><td class="l"><span class="bar"><i style="left:${v>=0?80:80-w}px;width:${w}px;background:${v>=0?'var(--pos)':'var(--neg)'}"></i></span></td></tr>`}).join("");
  const sec=(m.sectors||[]).filter(x=>x.port>0||x.universe_ew>0.02).sort((a,b)=>b.port-a.port).map(x=>`<tr><td class="l">${esc(x.sector)}</td><td>${pct(x.port,0)}</td><td class="dim">${pct(x.universe_ew,0)}</td><td class="${cls(x.port-x.universe_ew)}">${pct(x.port-x.universe_ew,0)}</td></tr>`).join("");
  const pos=(d.positions||[]).map(p=>{const r=p.score||{}; return `<tr><td class="l">${esc(p.ticker)}</td><td class="l">${esc((r.name||"").slice(0,26))}</td><td class="l dim">${esc(r.sector||"")}</td>
    <td data-v="${p.weight}">${pct(p.weight)}</td><td class="dim">${esc(p.entry_date||"")}</td><td>${px(p.entry_px_raw)}</td><td>${px(p.last_close_raw)}</td><td data-v="${p.ret_since_entry}" class="${cls(p.ret_since_entry)}">${pct(p.ret_since_entry)}</td>
    <td data-v="${r.rank??999}">${r.rank??"—"}</td><td>${num(r.F_pct,0)}</td><td>${num(r.S_pct,0)}</td>${qcell(p.ticker)}<td>${trend(p.trend)}</td>${FACT.map(f=>zcell(r[f])).join("")}</tr>`}).join("")
    || '<tr><td class="l dim" colspan="20">아직 체결 전입니다.</td></tr>';
  const held=new Set((d.positions||[]).map(p=>p.ticker));
  const top=(cl.top||[]).map(r=>`<tr class="${held.has(r.ticker)?'held':''}"><td data-v="${r.rank}">${r.rank}</td><td class="l">${esc(r.ticker)}</td><td class="l">${esc((r.name||"").slice(0,26))}</td><td class="l dim">${esc(r.sector||"")}</td>
    <td>${num(r.score)}</td><td>${num(r.F_pct,0)}</td><td>${num(r.S_pct,0)}</td><td>${trend(r.trend)}</td>${FACT.map(f=>zcell(r[f])).join("")}<td class="l">${held.has(r.ticker)?'보유':(r.rank<=20?'<span class="dim">후보</span>':'')}</td></tr>`).join("");
  const fills=(d.fills||[]).map(f=>`<tr><td class="l">${esc(f.date)}</td><td class="l"><span class="tag ${f.side==="BUY"||f.side==="ADD"?'buy':'sell'}">${esc(f.side)}</span></td><td class="l">${esc(f.ticker)}</td><td class="l">${esc((f.name||"").slice(0,24))}</td><td>${px(f.px_raw)}</td><td>${pct(f.value_frac)}</td><td class="dim">${(f.cost_frac*1e4).toFixed(1)}bp</td><td class="l dim">${esc(f.reason)}</td><td class="l dim">${esc(f.decision_id)}</td></tr>`).join("")
    || '<tr><td class="l dim" colspan="9">체결 기록 없음</td></tr>';
  const decs=(d.decisions||[]).map(x=>`<tr><td class="l">${esc(x.decision_id)}</td><td class="l">${esc(x.kind)}</td><td>${esc(x.asof)}</td><td>${esc(x.tech_asof||"")}</td><td>${esc(x.effective_session||"")}</td></tr>`).join("");
  main.innerHTML = note + '<div id="bf"></div><div class="card"><h2>실전 (2026-12-07 체결부터)</h2></div>' + kpis(s, extra) +
   `<div class="grid2"><div class="card"><h2>NAV vs 벤치마크 <small>${esc(m.benchmark||"")} · 시작 = 100 (첫 세션 시가)</small></h2>${chart(d.nav)}</div>
    <div><div class="card"><h2>경고 <small>순위 25위 밖 = 편출 임박 · 120일선 하회 또는 20/120 역배열 = 검토 (매도 신호 아님)</small></h2><table><tbody>${al}</tbody></table>
      <div class="note" style="margin-top:6px">검토 경고는 앞으로의 하락을 예측하지 못했습니다. 2010-26 검증(미국)에서 경고 직후 63거래일 안에 10% 넘게 더 빠진 비율은 32~33%로, 아무 날이나 고른 경우(31%)와 같았습니다. 경고 때 팔면 낙폭은 줄었지만 연수익이 크게 줄었습니다(미국 2023-26: 연 2.7~6.8%, 동일가중 14.6%).</div></div>
    <div class="card"><h2>팩터 노출 <small>보유 평균 z − 유니버스(0)</small></h2><table><tbody>${expo}</tbody></table></div></div></div>
   ${lensCard(d.positions||[])}
   <div class="card"><h2>보유 종목 <small>가격은 현지통화 원가격, 수익률은 배당 포함</small></h2><table id="tp"><thead><tr><th class="l">티커</th><th class="l">종목</th><th class="l">섹터</th><th>비중</th><th>편입일</th><th>편입가</th><th>현재가</th><th>수익률</th><th>순위</th><th>F%</th><th>S%</th><th class="l">지속 ROE</th><th>추세</th>${FACT.map(f=>`<th>${FLAB[f]}</th>`).join("")}</tr></thead><tbody>${pos}</tbody></table></div>
   <div class="grid2"><div class="card"><h2>체크리스트 상위 40 <small>${esc(cl.decision_id||"")} (${esc(cl.kind||"")}) · 보유 = 파란 행</small></h2><table id="tc"><thead><tr><th>순위</th><th class="l">티커</th><th class="l">종목</th><th class="l">섹터</th><th>종합</th><th>F%</th><th>S%</th><th>추세</th>${FACT.map(f=>`<th>${FLAB[f]}</th>`).join("")}<th class="l"></th></tr></thead><tbody>${top}</tbody></table></div>
    <div class="card"><h2>섹터 비중 <small>포트 vs 유니버스 동일가중</small></h2><table><thead><tr><th class="l">섹터</th><th>포트</th><th>유니버스</th><th>차이</th></tr></thead><tbody>${sec}</tbody></table></div></div>
   <div class="card"><h2>편입·편출 기록</h2><table id="tf"><thead><tr><th class="l">체결일</th><th class="l">구분</th><th class="l">티커</th><th class="l">종목</th><th>체결가(시가)</th><th>비중</th><th>비용(NAV)</th><th class="l">사유</th><th class="l">결정</th></tr></thead><tbody>${fills}</tbody></table></div>
   <div class="card"><h2>검토 경고 기록 <small>보유 종목 · 63거래일 뒤 결과는 그때 채워짐 · 벤치마크 = ${esc(m.benchmark||"")}</small></h2><table id="tw"><thead><tr><th class="l">경고일</th><th class="l">티커</th><th class="l">종류</th><th>63일 수익률</th><th>63일 최대 하락</th><th>벤치마크 63일</th><th class="l">따름/무시</th></tr></thead><tbody>${wl}</tbody></table></div>${shadowCard(d.trend_shadow||[])}
   <div class="card"><h2>결정 기록 <small>portfolio/decisions/*.json</small></h2><table><thead><tr><th class="l">결정</th><th class="l">종류</th><th>점수 기준</th><th>테크 기준</th><th>체결 세션</th></tr></thead><tbody>${decs}</tbody></table></div>`;
  ["tp","tc","tf","tw"].forEach(sortable);
  loadBF();
}

// ── 과거 5년 (가상) ─────────────────────────────────────────────────────────
let BFV = null, BFCFG = null, BFSEL = null;
async function loadBF(){
  const el=document.getElementById("bf"); if(!el) return;
  try {
    BFCFG = BFCFG || await fetch("/api/portfolio/config").then(r=>r.json());
    BFV = BFV || BFCFG.live;
    const [a,b] = await Promise.all([BFCFG.live,BFCFG.shadow].map(v=>fetch(`/api/portfolio/backfill?variant=${v}&market=${MKT}`).then(r=>r.json())));
    renderBF(el, {[BFCFG.live]:a, [BFCFG.shadow]:b});
  } catch(e){ el.innerHTML='<div class="err">과거 5년 데이터를 읽지 못했습니다: '+esc(e)+'</div>'; }
}
function cagrOf(ser,k){ const n=ser.length-1; return n>0 ? Math.pow(ser[n][k]/ser[0][k],12/n)-1 : null; }
function mddOf(ser,k){ let pk=-1e9,m=0; ser.forEach(r=>{pk=Math.max(pk,r[k]); m=Math.min(m,r[k]/pk-1);}); return m; }
function bfChart(ser){
  const W=900,H=260,P=34; const ys=ser.flatMap(r=>[r.nav,r.index,r.ew]);
  let lo=Math.min(...ys), hi=Math.max(...ys); const pad=(hi-lo)*0.08; lo-=pad; hi+=pad;
  const x=i=>P+(W-2*P)*i/(ser.length-1), y=v=>H-P-(H-2*P)*(v-lo)/(hi-lo);
  const path=k=>ser.map((r,i)=>(i?"L":"M")+x(i).toFixed(1)+","+y(r[k]).toFixed(1)).join("");
  let g=""; for(let t=0;t<=4;t++){ const v=lo+(hi-lo)*t/4; g+=`<line x1="${P}" x2="${W-P}" y1="${y(v)}" y2="${y(v)}" stroke="#21262d"/><text x="2" y="${y(v)+3}">${(v*100).toFixed(0)}</text>`; }
  let xl=""; ser.forEach((r,i)=>{ if(r.date.slice(5,7)==="12") xl+=`<text x="${x(i)-14}" y="${H-10}">${r.date.slice(0,4)}</text>`; });
  return `<div class="legend"><span><b style="background:var(--accent)"></b>모델 포트폴리오</span><span><b style="background:var(--bench)"></b>지수(총수익)</span><span><b style="background:#d2a8ff"></b>유니버스 동일가중</span></div>
  <svg viewBox="0 0 ${W} ${H}" width="100%">${g}${xl}<path d="${path("ew")}" fill="none" stroke="#d2a8ff" stroke-width="1.2" stroke-dasharray="4 3"/><path d="${path("index")}" fill="none" stroke="#8b949e" stroke-width="1.5"/><path d="${path("nav")}" fill="none" stroke="#58a6ff" stroke-width="2"/></svg>`;
}
function renderBF(el, B){
  const d=B[BFV], ser=d.series, months=d.months;
  const yrs={}; months.forEach(mo=>{ if(mo.ret_net==null) return; const y=(new Date(mo.date)).getFullYear(); const ym=mo.date.slice(5,7)==="12"? y+1 : y;
    yrs[ym]=yrs[ym]||{p:1,i:1,e:1,n:0}; yrs[ym].p*=1+mo.ret_net; yrs[ym].i*=1+(mo.index_ret||0); yrs[ym].e*=1+mo.ew_ret; yrs[ym].n++; });
  const yrows=Object.entries(yrs).map(([y,v])=>`<tr><td class="l">${y}${v.n<12?` <span class="dim">(${v.n}개월)</span>`:""}</td><td class="${cls(v.p-1)}">${pct(v.p-1)}</td><td>${pct(v.i-1)}</td><td>${pct(v.e-1)}</td><td class="${cls(v.p-v.i)}">${pct(v.p-v.i)}</td></tr>`).join("");
  const swaps=months.slice(1,-1).reduce((a,m)=>a+m.trades.filter(t=>t.side==="BUY").length,0)/Math.max(1,months.length-2);
  const cost=months.slice(0,-1).reduce((a,m)=>a+(m.cost||0),0)/Math.max(1,months.length-1)*12;
  const c=cagrOf(ser,"nav"), ci=cagrOf(ser,"index"), ce=cagrOf(ser,"ew");
  const k=[["연환산 (가상)",pct(c),cls(c)],["지수",pct(ci),cls(ci)],["유니버스 동일가중",pct(ce),cls(ce)],["지수 대비",pct(c-ci),cls(c-ci)],
           ["최대낙폭",pct(mddOf(ser,"nav")),"neg"],["지수 최대낙폭",pct(mddOf(ser,"index")),"neg"],["월 평균 교체",swaps.toFixed(1)+"종목",""],["연 비용",pct(cost),""]];
  const cmp=Object.entries(B).map(([v,x])=>{const s=x.series; const a=cagrOf(s,"nav"); return `<tr><td class="l">${v===BFCFG.live?'<b>'+v+'</b> (실전)':v+' (그림자)'}</td><td class="${cls(a)}">${pct(a)}</td><td>${pct(cagrOf(s,"index"))}</td><td class="${cls(a-cagrOf(s,"index"))}">${pct(a-cagrOf(s,"index"))}</td><td>${pct(mddOf(s,"nav"))}</td></tr>`}).join("");
  BFSEL = BFSEL && months.find(m=>m.date===BFSEL) ? BFSEL : months[months.length-1].date;
  const opts=months.map(m=>`<option ${m.date===BFSEL?'selected':''}>${m.date}</option>`).join("");
  const reg=months.filter(m=>m.regime).map(m=>`<tr><td class="l">${m.date}</td><td class="l">${RLAB[m.regime.pmi]||esc(m.regime.pmi)}${m.regime.pmi_raw!==m.regime.pmi?' <span class="dim">(관측 '+(RLAB[m.regime.pmi_raw]||m.regime.pmi_raw)+')</span>':''}</td><td class="l">${RLAB[m.regime.rate]||esc(m.regime.rate)}</td>${["growth","quality","value","momentum","lowvol"].map(f=>`<td>${num(m.regime.weights[f],2)}</td>`).join("")}</tr>`).reverse().join("");
  const log=months.flatMap(m=>m.trades.map(t=>({...t,date:m.date}))).reverse().map(t=>`<tr><td class="l">${t.date}</td><td class="l"><span class="tag ${t.side==="BUY"?'buy':'sell'}">${t.side==="BUY"?'편입':'편출'}</span></td><td class="l">${esc(t.yticker)}</td><td class="l">${esc((t.name||"").slice(0,26))}</td><td data-v="${t.rank??999}">${t.rank??"—"}</td><td>${num(t.score)}</td><td class="l dim">${esc(t.reason)}</td></tr>`).join("");
  el.innerHTML = `<div class="card"><h2>과거 5년 모델포트폴리오 (가상) <small>${esc(months[0].date)} ~ ${esc(months[months.length-1].date)} · 매월 말 Bloomberg 데이터로 규칙 반복 적용 · 실전 성과와 이어 붙이지 않음</small></h2>
    <div class="note">가상 성과입니다. 연구에 이미 쓴 데이터로 사후에 만든 것이며 표본 밖 검증이 아닙니다. 단순화: ${esc(d.simplifications.join(" · "))}. 과거에는 기술지표 우선순위가 없습니다(과거 시점 플립 기록 없음).</div>
    <div class="tabs" style="margin-bottom:10px">${Object.keys(B).map(v=>`<button class="${v===BFV?'on':''}" onclick="BFV='${v}';loadBF()">${v==="static"?"정적":"레짐"}${v===BFCFG.live?" · 실전":" · 그림자"}</button>`).join("")}</div>
    ${'<div class="kpis">'+k.map(([l,v,c])=>`<div class="kpi"><div class="l">${l}</div><div class="v ${c}">${v}</div></div>`).join("")+'</div>'}
    <div class="grid2"><div>${bfChart(ser)}</div><div><table><thead><tr><th class="l">연도</th><th>포트</th><th>지수</th><th>동일가중</th><th>지수 대비</th></tr></thead><tbody>${yrows}</tbody></table>
    <h2 style="margin-top:14px">실전 vs 그림자</h2><table><thead><tr><th class="l">버전</th><th>연환산</th><th>지수</th><th>차이</th><th>MDD</th></tr></thead><tbody>${cmp}</tbody></table></div></div></div>
   <div class="card"><h2>월별 보유 종목 <small><select id="bfm" onchange="BFSEL=this.value;loadBF()" style="background:var(--bg3);color:var(--fg);border:1px solid var(--border)">${opts}</select></small></h2><div id="bfmonth"></div></div>
   ${reg?`<div class="card"><h2>레짐과 스타일 가중 <small>PMI 4국면 + 미 10년물 6개월 변화, 각 2개월 확인</small></h2><table><thead><tr><th class="l">월말</th><th class="l">PMI 국면</th><th class="l">금리</th><th>성장</th><th>퀄리티</th><th>밸류</th><th>모멘텀</th><th>저변동</th></tr></thead><tbody>${reg}</tbody></table></div>`:""}
   <div class="card"><h2>편입·편출 기록 (가상 5년) <small>월말 종가 체결 가정</small></h2><div style="max-height:420px;overflow:auto"><table id="bflog"><thead><tr><th class="l">결정 월말</th><th class="l">구분</th><th class="l">티커</th><th class="l">종목</th><th>순위</th><th>점수(3개월 평균)</th><th class="l">사유</th></tr></thead><tbody>${log}</tbody></table></div></div>`;
  const mo=months.find(m=>m.date===BFSEL);
  const hr=mo.holdings.map(h=>`<tr><td class="l">${esc(h.yticker)}</td><td class="l">${esc((h.name||"").slice(0,26))}</td><td class="l dim">${esc(h.sector||"")}</td><td data-v="${h.rank??999}">${h.rank??"—"}</td><td>${num(h.score)}</td><td>${num(h.F)}</td><td>${num(h.S)}</td>${FACT.map(f=>zcell(h[f])).join("")}<td class="${cls(mo.contrib&&mo.contrib[h.ticker])}">${mo.contrib?pct((mo.contrib[h.ticker]||0)*20):"—"}</td><td class="l dim">${esc(h.reason)}</td></tr>`).join("");
  const rg=mo.regime?` · 레짐 ${RLAB[mo.regime.pmi]||""} / ${RLAB[mo.regime.rate]||""}`:"";
  document.getElementById("bfmonth").innerHTML = `<div class="meta" style="margin-bottom:6px">다음 달 포트 수익 ${pct(mo.ret_net)} · 지수 ${pct(mo.index_ret)} · 유니버스 ${num(mo.universe,0)}종목${rg}${mo.note?' · '+esc(mo.note):''}</div>
    <table id="bfh"><thead><tr><th class="l">티커</th><th class="l">종목</th><th class="l">섹터</th><th>순위</th><th>점수</th><th>F</th><th>S</th>${FACT.map(f=>`<th>${FLAB[f]}</th>`).join("")}<th>다음 달 수익</th><th class="l">사유</th></tr></thead><tbody>${hr}</tbody></table>`;
  ["bflog","bfh"].forEach(sortable);
}
tabs(); load();
</script>
</body>
</html>"""


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def portfolio_page(path):
    return Response(PAGE_HTML, mimetype="text/html")

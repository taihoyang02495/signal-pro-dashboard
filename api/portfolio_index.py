"""
portfolio_index.py — GET /portfolio
The checklist model portfolio page (data: /api/portfolio/*).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from flask import Flask, Response  # noqa: E402

app = Flask(__name__)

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
  <h1>MODEL PORTFOLIO <span class="meta">checklist · 20 names · cmp-v1</span></h1>
  <div class="tabs" id="tabs"></div>
  <div class="meta" id="asof"></div>
</div>
<main id="main"><div class="meta">Loading…</div></main>
<script>
const MKTS = ["US","KR","TW","ALL"];
const FACT = ["growth","profitability","safety","revision","value","momentum","lowvol","dividend"];
const FLAB = {growth:"성장",profitability:"수익성",safety:"안전성",revision:"리비전",value:"밸류",momentum:"모멘텀",lowvol:"저변동",dividend:"배당",F:"펀더멘털",S:"스타일"};
let MKT = new URLSearchParams(location.search).get("m") || "US";
const pct = (x,d=1) => (x==null||isNaN(x)) ? "—" : (x*100).toFixed(d)+"%";
const num = (x,d=2) => (x==null||isNaN(x)) ? "—" : Number(x).toFixed(d);
const cls = x => (x==null||isNaN(x)) ? "dim" : (x>=0 ? "pos":"neg");
const px = x => (x==null||isNaN(x)) ? "—" : (x>=1000 ? Math.round(x).toLocaleString() : Number(x).toFixed(2));
const esc = s => String(s==null?"":s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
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

async function load(){
  const main=document.getElementById("main"); main.innerHTML='<div class="meta">Loading…</div>';
  let d; try { d = await fetch("/api/portfolio/data?market="+MKT).then(r=>r.json()); } catch(e){ main.innerHTML='<div class="err">'+e+'</div>'; return; }
  if(d.error){ main.innerHTML='<div class="err">'+esc(d.error)+'</div>'; return; }
  const note='<div class="note">검증되지 않은 체크리스트 포트폴리오입니다. 사전등록 기준(DSR)을 통과하지 못했고, 성과는 비용 차감 후·현지통화 기준(ALL은 USD)이며 시가 체결로 기록됩니다. 결정은 portfolio/decisions/ 파일로 체결 전에 커밋됩니다.</div>';
  if(MKT==="ALL"){
    const rows=Object.entries(d.markets||{}).map(([m,v])=>{const s=v.stats||{}; return `<tr><td class="l"><a href="?m=${m}" style="color:var(--accent)">${m}</a></td><td class="l dim">${esc(v.benchmark||"")}</td><td class="${cls(s.cum)}">${pct(s.cum,2)}</td><td>${pct(s.bench_cum,2)}</td><td class="${cls(s.excess_cum)}">${pct(s.excess_cum,2)}</td><td>${pct(s.te)}</td><td>${num(s.ir)}</td><td>${pct(s.mdd)}</td><td class="dim">${esc(v.last_session||"")}</td></tr>`}).join("");
    main.innerHTML = note + kpis((d.meta||{}).stats) + `<div class="card"><h2>USD 합산 <small>시장당 USD 100mn 동일 배분, 일간 환율 환산 (Yahoo KRW=X, TWD=X)</small></h2>${chart(d.nav)}</div>
      <div class="card"><h2>시장별 요약</h2><table><thead><tr><th class="l">시장</th><th class="l">벤치마크</th><th>누적</th><th>벤치마크</th><th>초과</th><th>추적오차</th><th>IR</th><th>MDD</th><th>최근 세션</th></tr></thead><tbody>${rows}</tbody></table></div>`;
    document.getElementById("asof").textContent = ""; return;
  }
  const m=d.meta||{}, s=m.stats||{}, cl=d.checklist||{};
  document.getElementById("asof").innerHTML = `점수 기준 ${esc(cl.asof||"—")} · 테크니컬 ${esc(cl.tech_asof||"—")} · 최근 세션 ${esc(m.last_session||"—")} · 갱신 ${esc(m.updated_at||"—")} UTC`;
  const extra=[["보유 종목",String((d.positions||[]).length),""],["누적 회전율",pct(m.turnover_total,0),""]];
  const al=(m.alerts||[]).map(a=>`<tr><td class="l">${esc(a.ticker)}</td><td class="l">${a.kind==="exit-near"?'<span class="tag warn">편출 임박</span>':'<span class="tag sell">검토</span>'}</td><td class="l dim">${esc(a.detail)}</td></tr>`).join("") || '<tr><td class="l dim" colspan="3">경고 없음</td></tr>';
  const ex=m.exposure||{}; const expo=[...FACT,"F","S"].map(f=>{const v=ex[f]; const w=Math.min(Math.abs(v||0)/1.5,1)*80;
    return `<tr><td class="l">${FLAB[f]}</td><td>${num(v)}</td><td class="l"><span class="bar"><i style="left:${v>=0?80:80-w}px;width:${w}px;background:${v>=0?'var(--pos)':'var(--neg)'}"></i></span></td></tr>`}).join("");
  const sec=(m.sectors||[]).filter(x=>x.port>0||x.universe_ew>0.02).sort((a,b)=>b.port-a.port).map(x=>`<tr><td class="l">${esc(x.sector)}</td><td>${pct(x.port,0)}</td><td class="dim">${pct(x.universe_ew,0)}</td><td class="${cls(x.port-x.universe_ew)}">${pct(x.port-x.universe_ew,0)}</td></tr>`).join("");
  const pos=(d.positions||[]).map(p=>{const r=p.score||{}; return `<tr><td class="l">${esc(p.ticker)}</td><td class="l">${esc((r.name||"").slice(0,26))}</td><td class="l dim">${esc(r.sector||"")}</td>
    <td data-v="${p.weight}">${pct(p.weight)}</td><td class="dim">${esc(p.entry_date||"")}</td><td>${px(p.entry_px_raw)}</td><td>${px(p.last_close_raw)}</td><td data-v="${p.ret_since_entry}" class="${cls(p.ret_since_entry)}">${pct(p.ret_since_entry)}</td>
    <td data-v="${r.rank??999}">${r.rank??"—"}</td><td>${num(r.F_pct,0)}</td><td>${num(r.S_pct,0)}</td><td>${tech(r.tech)}</td>${FACT.map(f=>zcell(r[f])).join("")}</tr>`}).join("")
    || '<tr><td class="l dim" colspan="20">아직 체결 전입니다.</td></tr>';
  const held=new Set((d.positions||[]).map(p=>p.ticker));
  const top=(cl.top||[]).map(r=>`<tr class="${held.has(r.ticker)?'held':''}"><td data-v="${r.rank}">${r.rank}</td><td class="l">${esc(r.ticker)}</td><td class="l">${esc((r.name||"").slice(0,26))}</td><td class="l dim">${esc(r.sector||"")}</td>
    <td>${num(r.score)}</td><td>${num(r.F_pct,0)}</td><td>${num(r.S_pct,0)}</td><td>${tech(r.tech)}</td>${FACT.map(f=>zcell(r[f])).join("")}<td class="l">${held.has(r.ticker)?'보유':(r.rank<=20?'<span class="dim">후보</span>':'')}</td></tr>`).join("");
  const fills=(d.fills||[]).map(f=>`<tr><td class="l">${esc(f.date)}</td><td class="l"><span class="tag ${f.side==="BUY"||f.side==="ADD"?'buy':'sell'}">${esc(f.side)}</span></td><td class="l">${esc(f.ticker)}</td><td class="l">${esc((f.name||"").slice(0,24))}</td><td>${px(f.px_raw)}</td><td>${pct(f.value_frac)}</td><td class="dim">${(f.cost_frac*1e4).toFixed(1)}bp</td><td class="l dim">${esc(f.reason)}</td><td class="l dim">${esc(f.decision_id)}</td></tr>`).join("")
    || '<tr><td class="l dim" colspan="9">체결 기록 없음</td></tr>';
  const decs=(d.decisions||[]).map(x=>`<tr><td class="l">${esc(x.decision_id)}</td><td class="l">${esc(x.kind)}</td><td>${esc(x.asof)}</td><td>${esc(x.tech_asof||"")}</td><td>${esc(x.effective_session||"")}</td></tr>`).join("");
  main.innerHTML = note + kpis(s, extra) +
   `<div class="grid2"><div class="card"><h2>NAV vs 벤치마크 <small>${esc(m.benchmark||"")} · 시작 = 100 (첫 세션 시가)</small></h2>${chart(d.nav)}</div>
    <div><div class="card"><h2>경고 <small>순위 25위 밖 = 편출 임박 · SELL = 검토</small></h2><table><tbody>${al}</tbody></table></div>
    <div class="card"><h2>팩터 노출 <small>보유 평균 z − 유니버스(0)</small></h2><table><tbody>${expo}</tbody></table></div></div></div>
   <div class="card"><h2>보유 종목 <small>가격은 현지통화 원가격, 수익률은 배당 포함</small></h2><table id="tp"><thead><tr><th class="l">티커</th><th class="l">종목</th><th class="l">섹터</th><th>비중</th><th>편입일</th><th>편입가</th><th>현재가</th><th>수익률</th><th>순위</th><th>F%</th><th>S%</th><th>테크</th>${FACT.map(f=>`<th>${FLAB[f]}</th>`).join("")}</tr></thead><tbody>${pos}</tbody></table></div>
   <div class="grid2"><div class="card"><h2>체크리스트 상위 40 <small>${esc(cl.decision_id||"")} (${esc(cl.kind||"")}) · 보유 = 파란 행</small></h2><table id="tc"><thead><tr><th>순위</th><th class="l">티커</th><th class="l">종목</th><th class="l">섹터</th><th>종합</th><th>F%</th><th>S%</th><th>테크</th>${FACT.map(f=>`<th>${FLAB[f]}</th>`).join("")}<th class="l"></th></tr></thead><tbody>${top}</tbody></table></div>
    <div class="card"><h2>섹터 비중 <small>포트 vs 유니버스 동일가중</small></h2><table><thead><tr><th class="l">섹터</th><th>포트</th><th>유니버스</th><th>차이</th></tr></thead><tbody>${sec}</tbody></table></div></div>
   <div class="card"><h2>편입·편출 기록</h2><table id="tf"><thead><tr><th class="l">체결일</th><th class="l">구분</th><th class="l">티커</th><th class="l">종목</th><th>체결가(시가)</th><th>비중</th><th>비용(NAV)</th><th class="l">사유</th><th class="l">결정</th></tr></thead><tbody>${fills}</tbody></table></div>
   <div class="card"><h2>결정 기록 <small>portfolio/decisions/*.json</small></h2><table><thead><tr><th class="l">결정</th><th class="l">종류</th><th>점수 기준</th><th>테크 기준</th><th>체결 세션</th></tr></thead><tbody>${decs}</tbody></table></div>`;
  ["tp","tc","tf"].forEach(sortable);
}
tabs(); load();
</script>
</body>
</html>"""


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def portfolio_page(path):
    return Response(PAGE_HTML, mimetype="text/html")

"""Interactive versions of the three log figures (score race, score gap, log activity) for the HTML report.

The PDF and the static PNG keep the matplotlib charts (charts.score_race, score_gap, log_activity). The web page shows
the same figures drawn in the browser with hover details: the PNG is in the page first, and the script replaces it
with the interactive chart; where scripts don't run (an iPhone opening a downloaded page in the Files preview), the
picture stays. One copy of the data, CSS and script per page (page_assets), like the maps.
"""
import base64
import html
import json

import numpy as np
import pandas as pd

INTERACTIVE = {"score_race": "race", "score_gap": "gap", "log_activity": "activity"}


def _min(t, start):
    return int(round((pd.Timestamp(t) - start) / pd.Timedelta(minutes=1)))


def data(T, meta):
    """Everything the three charts need, or None without scored or logged QSOs."""
    import charts
    import logstats
    a = T.get("log_activity")
    if a is None or not len(a):
        return None
    start, end = pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"])
    calls = [c for c in meta["calls"] if c in set(a.call)]
    sty = charts.style(meta["calls"])
    bands = charts.top_down([b for b in meta["bands"] if b in set(a.band)])   # drawn top to bottom: 10 m first
    d = {"start": int(start.value // 10**6), "end": int(end.value // 10**6), "calls": calls,
         "colors": {c: sty[c][0] for c in calls}, "bands": bands, "ref": None, "others": []}
    p = charts.log_ref(T)
    if p:
        d["ref"], d["others"] = p[0], p[1]
    rc = T.get("log_race")
    if rc is not None and len(rc):
        d["race"] = {}
        for c in [x for x in calls if x in set(rc.call)]:
            x = rc[rc.call == c].sort_values("time")
            d["race"][c] = {k: [int(v) for v in x[k]] for k in ("score", "qsos", "mults", "points")}
            d["slots"] = [_min(t, start) for t in x.time]
        q = T["log_qsos"]
        d["off"] = {c: [[_min(o[0], start), _min(o[1], start), round(o[2], 1)]
                        for o in logstats.off_periods(q[q.station == c], start, end)] for c in d["race"]}
    lb = T.get("log_bands")
    if p and lb is not None and len(lb):
        mt = [m for m in logstats.MTYPES if f"mult_{m}" in lb]
        q = T["log_qsos"]
        ok = q[~q.dupe].assign(cg=lambda x: x.continent.where(x.continent.isin(["EU", "NA"]), "other"))
        pv = ok.pivot_table(index=["station", "band", "cg"], values="pts", aggfunc="sum").pts
        d["gap"] = {"mtypes": [[m, logstats.MULT_LABEL[m]] for m in mt], "by": {}}
        for c in [p[0]] + p[1]:
            d["gap"]["by"][c] = {}
            for r in lb[lb.call == c].itertuples():
                d["gap"]["by"][c][r.band] = {
                    "q": int(r.qsos), "pts": int(getattr(r, "points", 0) or 0),
                    "m": {m: int(getattr(r, f"mult_{m}")) for m in mt},
                    "p": {g: int(pv.get((c, r.band, g), 0)) for g in ("EU", "NA", "other")}}
    bi = {b: i for i, b in enumerate(bands)}
    q = T.get("log_qsos")
    d["act"], d["mc"], d["spans"] = {}, {}, {}
    for c in calls:
        x = a[a.call == c]
        cells = {}
        for r in x.itertuples():
            k = (_min(r.slot, start) // 10, bi[r.band])
            cell = cells.setdefault(k, [k[0], k[1], 0, 0, 0])
            cell[2 if r.kind == "run" else 3] += int(r.qsos)
            cell[4] += int(r.new_mults)
        d["act"][c] = sorted(cells.values())
        if q is not None:
            n = q[(q.station == c) & (~q.dupe) & (q.new_mults > 0)]
            mc = {}
            for r in n.itertuples():
                k = f"{_min(r.time.floor('10min'), start) // 10},{bi.get(r.band, -1)}"
                mc.setdefault(k, []).append(f"{r.call} ({r.country})" if r.country else r.call)
            d["mc"][c] = {k: ", ".join(v[:6]) + (f" and {len(v) - 6} more" if len(v) > 6 else "")
                          for k, v in mc.items()}
        mr = T.get("log_multi_runs")
        if mr is not None and len(mr):
            d["spans"][c] = [[_min(z.start, start), _min(z.end, start), z.bands, int(z.qsos)]
                             for z in mr[mr.call == c].itertuples()]
    return d


CSS = """
.logfig{margin:22px 0}.logfig:not(.live) .lgctl,.logfig:not(.live) .lgbox,.logfig:not(.live) .lghow{display:none}
.logfig.live .lgstatic{display:none}img.lgstatic{max-width:100%;height:auto;border:1px solid #ebeae5;border-radius:6px;
background:#fff}.lgctl{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;font-size:13px;margin:0 0 8px}
.lgseg{display:inline-flex;border:1px solid #c9c8c2;border-radius:6px;overflow:hidden}.lgseg button{font:inherit;
font-size:13px;padding:3px 10px;border:0;background:#fff;color:inherit;cursor:pointer}.lgseg button+button{border-left:1px
solid #c9c8c2}.lgseg button[aria-pressed=true]{background:#1f3a5f;color:#fff}
.lgbox{position:relative;width:100%}.lgbox svg{width:100%;height:auto;display:block;touch-action:pan-y}
.lgbox svg text{font:11px system-ui,sans-serif;fill:#5c5b56}.lgbox .ttl{font-weight:600;fill:#1b1b19;font-size:12px}
.lgbox .grid{stroke:#e6e5df;stroke-width:1}.lgbox .axis{stroke:#b9b8b1}.lgbox .day{stroke:#8a8984;stroke-dasharray:2 3}
.lgbox .xh{stroke:#1b1b19;stroke-width:1;opacity:.55}.lgbox .lab{fill:#1b1b19;font-weight:600}
.lgtip{position:absolute;pointer-events:none;background:#fff;border:1px solid #c9c8c2;border-radius:6px;padding:6px 9px;
font-size:12.5px;line-height:1.35;box-shadow:0 2px 8px rgba(0,0,0,.12);max-width:330px;z-index:2}
.lgtip b{font-weight:600}.lgtip .sw{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px}
.lgtip table{display:table;margin:3px 0 0;font-size:12px}.lgtip td{padding:1px 6px 1px 0;border:0;text-align:right}
.lgtip td:first-child{text-align:left}.lglegend{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12.5px;margin:6px 0 0}
.lglegend span{display:inline-flex;align-items:center;gap:5px}.lglegend i{display:inline-block;width:12px;height:10px;
border-radius:2px}
@media (prefers-color-scheme:dark){.lgseg button{background:#262624}.lgseg button[aria-pressed=true]{background:#9cc0ef;
color:#1a1a19}.lgbox svg text{fill:#b5b4ab}.lgbox .ttl,.lgbox .lab{fill:#f0efec}.lgbox .grid{stroke:#383834}
.lgbox .xh{stroke:#f0efec}.lgtip{background:#262624;border-color:#4a4945;color:#f0efec}}
"""

JS = r"""
(()=>{
const D=JSON.parse(document.getElementById('loglive-data').textContent),NS='http://www.w3.org/2000/svg';
const DAYS=['Sun','Mon','Tue','Wed','Thu','Fri','Sat'];
const W=760, dark=matchMedia('(prefers-color-scheme: dark)');
function el(t,a,p){const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e}
function txt(p,x,y,s,a){const e=el('text',Object.assign({x,y},a||{}),p);e.textContent=s;return e}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function when(m){const d=new Date(D.start+m*60000);return DAYS[d.getUTCDay()]+' '+String(d.getUTCHours()).padStart(2,'0')+String(d.getUTCMinutes()).padStart(2,'0')+'Z'}
function nice(lo,hi,k){const r=(hi-lo)||1,raw=r/k,p=Math.pow(10,Math.floor(Math.log10(raw))),f=raw/p,st=(f<=1?1:f<=2?2:f<=5?5:10)*p;
  const out=[];for(let v=Math.ceil(lo/st)*st;v<=hi+st*1e-9;v+=st)out.push(Math.abs(v)<st*1e-9?0:v);return out}
function n(v){return Math.round(v).toLocaleString('en-US')}
function sgn(v){return (v>0?'+':v<0?'−':'')+n(Math.abs(v))}
const span=(D.end-D.start)/60000;
function seg(ctl,label,opts,cb){const w=document.createElement('span');w.innerHTML=label?`<span>${label}</span> `:'';
  const g=document.createElement('span');g.className='lgseg';g.setAttribute('role','group');
  opts.forEach(([v,t],i)=>{const b=document.createElement('button');b.type='button';b.textContent=t;b.setAttribute('aria-pressed',i==0);
    b.onclick=()=>{g.querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',x===b));cb(v)};g.appendChild(b)});
  w.appendChild(g);ctl.appendChild(w)}
function tipAt(box,tip,ev,html){tip.innerHTML=html;tip.hidden=false;const r=box.getBoundingClientRect();
  let x=ev.clientX-r.left+14,y=ev.clientY-r.top+14;const tw=tip.offsetWidth,th=tip.offsetHeight;
  if(x+tw>r.width)x=Math.max(0,ev.clientX-r.left-tw-14);if(y+th>r.height+40)y=Math.max(0,ev.clientY-r.top-th-14);
  tip.style.left=x+'px';tip.style.top=y+'px'}
function svgPt(svg,ev){const p=svg.createSVGPoint();p.x=ev.clientX;p.y=ev.clientY;return p.matrixTransform(svg.getScreenCTM().inverse())}
function xaxis(g,X,y0,y1,x0,x1){for(let m=0;m<=span;m+=360){const x=X(m);if(x<x0-1||x>x1+1)continue;
    el('line',{x1:x,x2:x,y1:y0,y2:y1,class:m%1440==0&&m>0&&m<span?'day':'grid'},g);
    const d=new Date(D.start+m*60000);txt(g,x,y1+14,DAYS[d.getUTCDay()]+' '+String(d.getUTCHours()).padStart(2,'0')+'Z',{'text-anchor':'middle'})}}
function legend(fig,items){const l=document.createElement('div');l.className='lglegend';
  l.innerHTML=items.map(([c,t])=>`<span><i style="background:${c}"></i>${esc(t)}</span>`).join('');fig.querySelector('.lgbox').after(l)}

// ---------------------------------------------------------------- score race
function race(fig){
  const R=D.race,calls=Object.keys(R),S=D.slots,ctl=fig.querySelector('.lgctl'),box=fig.querySelector('.lgbox'),tip=box.querySelector('.lgtip');
  const svg=el('svg',{role:'img','aria-label':fig.dataset.label},null);box.prepend(svg);
  const L=58,Rm=118,x0=L,x1=W-Rm,X=m=>x0+(x1-x0)*m/span;let lead='score';
  const others=D.ref?D.others:[];
  if(others.length)seg(ctl,`${D.ref}'s lead in:`,[['score','Score'],['mults','Multipliers'],['points','QSO points']],v=>{lead=v;draw()});
  legend(fig,calls.map(c=>[D.colors[c],c]).concat([['#8a8984','bars below zero: off the air (an hour or more with no QSO)']]));
  function draw(){svg.innerHTML='';const top=24,h1=230,offH=10*calls.length+6,h2=others.length?150:0,gap=40;
    const H=top+h1+offH+(h2?gap+h2:0)+30;svg.setAttribute('viewBox',`0 0 ${W} ${H}`);
    const max=Math.max(1,...calls.map(c=>R[c].score[R[c].score.length-1],...[]),...calls.map(c=>Math.max(...R[c].score)));
    const Y=v=>top+h1-h1*v/max/1.06,g=el('g',{},svg);
    nice(0,max*1.06,5).forEach(v=>{const y=Y(v);el('line',{x1:x0,x2:x1,y1:y,y2:y,class:'grid'},g);txt(g,x0-6,y+4,v?(v/1e6).toLocaleString('en-US',{maximumFractionDigits:1})+'M':'0',{'text-anchor':'end'})});
    xaxis(g,X,top,top+h1+offH,x0,x1);txt(g,x0,14,'Score through the weekend',{class:'ttl'});
    const ends=[];calls.forEach((c,i)=>{const s=R[c].score;el('path',{d:s.map((v,j)=>(j?'L':'M')+X(S[j]).toFixed(1)+','+Y(v).toFixed(1)).join(''),fill:'none',stroke:D.colors[c],'stroke-width':2},g);
      ends.push([s[s.length-1],c]);(D.off[c]||[]).forEach(([a,b])=>el('rect',{x:X(a),width:Math.max(1,X(b)-X(a)),y:top+h1+4+10*i,height:7,fill:D.colors[c],rx:1.5},g))});
    ends.sort((a,b)=>b[0]-a[0]);let last=-1e9;ends.forEach(([v,c])=>{let y=Math.max(Y(v)+4,last+13);last=y;txt(g,x1+6,y,`${c} ${(v/1e6).toFixed(2)}M`,{class:'lab'})});
    let Y2=null,lo=0,hi=0,top2=top+h1+offH+gap;
    if(h2){const ra=R[D.ref][lead],ds=others.map(o=>R[o][lead].map((v,j)=>ra[j]-v));ds.forEach(d=>{lo=Math.min(lo,...d);hi=Math.max(hi,...d)});
      const pad=.1*((hi-lo)||1);lo-=pad;hi+=pad;Y2=v=>top2+h2*(hi-v)/(hi-lo);
      nice(lo,hi,4).forEach(v=>{const y=Y2(v);el('line',{x1:x0,x2:x1,y1:y,y2:y,class:'grid'},g);txt(g,x0-6,y+4,lead=='score'?(v/1e6).toLocaleString('en-US',{maximumFractionDigits:1})+'M':sgn(v).replace('+',''),{'text-anchor':'end'})});
      el('line',{x1:x0,x2:x1,y1:Y2(0),y2:Y2(0),class:'axis'},g);xaxis(g,X,top2,top2+h2,x0,x1);
      txt(g,x0,top2-8,`${D.ref}'s lead in ${{score:'score',mults:'multipliers',points:'QSO points'}[lead]} over each station (above zero: ${D.ref} ahead)`,{class:'ttl'});
      const e2=[];ds.forEach((d,i)=>{el('path',{d:d.map((v,j)=>(j?'H'+X(S[j]).toFixed(1)+'V':'M'+X(S[j]).toFixed(1)+',')+Y2(v).toFixed(1)).join(''),fill:'none',stroke:D.colors[others[i]],'stroke-width':1.8},g);e2.push([d[d.length-1],others[i]])});
      e2.sort((a,b)=>b[0]-a[0]);last=-1e9;e2.forEach(([v,c])=>{let y=Math.max(Y2(v)+4,last+13);last=y;txt(g,x1+6,y,`${c} ${sgn(v)}`,{class:'lab'})})}
    const xh=el('line',{y1:top,y2:h2?top2+h2:top+h1,class:'xh',visibility:'hidden'},svg);
    const dots=calls.map(c=>el('circle',{r:3.5,fill:D.colors[c],stroke:'#fff','stroke-width':1,visibility:'hidden'},svg));
    svg.onpointermove=ev=>{const p=svgPt(svg,ev);if(p.x<x0||p.x>x1){hide();return}
      const m=(p.x-x0)/(x1-x0)*span;let j=0;while(j<S.length-1&&S[j]<m)j++;const x=X(S[j]);xh.setAttribute('x1',x);xh.setAttribute('x2',x);xh.setAttribute('visibility','visible');
      calls.forEach((c,i)=>{dots[i].setAttribute('cx',x);dots[i].setAttribute('cy',Y(R[c].score[j]));dots[i].setAttribute('visibility','visible')});
      const rows=calls.slice().sort((a,b)=>R[b].score[j]-R[a].score[j]).map(c=>{const off=(D.off[c]||[]).some(([a,b])=>S[j]>a&&S[j]<=b);
        const ld=D.ref&&c!==D.ref&&R[D.ref]?R[D.ref][lead][j]-R[c][lead][j]:null;
        return `<tr><td><span class="sw" style="background:${D.colors[c]}"></span><b>${esc(c)}</b>${off?' (off)':''}</td><td>${n(R[c].score[j])}</td><td>${n(R[c].qsos[j])}</td><td>${n(R[c].mults[j])}</td><td>${n(R[c].points[j])}</td>${others.length?`<td>${ld===null?'':sgn(ld)}</td>`:''}</tr>`}).join('');
      tipAt(box,tip,ev,`<b>${when(S[j])}</b> (so far)<table><tr><td></td><td>Score</td><td>QSOs</td><td>Mults</td><td>Points</td>${others.length?`<td>${esc(D.ref)} lead</td>`:''}</tr>${rows}</table>`)};
    function hide(){tip.hidden=true;xh.setAttribute('visibility','hidden');dots.forEach(d=>d.setAttribute('visibility','hidden'))}
    svg.onpointerleave=hide}
  draw()}

// ---------------------------------------------------------------- score gap
function gap(fig){
  const G=D.gap,ctl=fig.querySelector('.lgctl'),box=fig.querySelector('.lgbox'),tip=box.querySelector('.lgtip'),a=D.ref,others=D.others;
  const svg=el('svg',{role:'img','aria-label':fig.dataset.label},null);box.prepend(svg);let what='m';
  seg(ctl,`${a}'s lead in:`,[['m','Multipliers'],['p','QSO points'],['q','QSOs']],v=>{what=v;draw()});
  legend(fig,others.map(o=>[D.colors[o],`${a} minus ${o}`]));
  const bands=D.bands.filter(b=>G.by[a][b]||others.some(o=>G.by[o][b]));
  const val=(c,b)=>{const x=G.by[c][b];if(!x)return 0;return what=='m'?Object.values(x.m).reduce((s,v)=>s+v,0):what=='p'?x.pts:x.q};
  function draw(){svg.innerHTML='';const L=52,x0=L+0,x1=W-70,top=30,bh=Math.max(9,Math.min(16,46/others.length)),gh=bh*others.length+14,H=top+gh*bands.length+24;
    svg.setAttribute('viewBox',`0 0 ${W} ${H}`);const g=el('g',{},svg);
    let lo=0,hi=0;bands.forEach(b=>others.forEach(o=>{const v=val(a,b)-val(o,b);lo=Math.min(lo,v);hi=Math.max(hi,v)}));const pd=.16*((hi-lo)||1);lo-=lo<0?pd:0;hi+=pd;
    const X=v=>x0+(x1-x0)*(v-lo)/(hi-lo),z=X(0);
    txt(g,x0,14,`${a}'s lead over each station, by band: ${{m:'multipliers',p:'QSO points',q:'QSOs'}[what]}`,{class:'ttl'});
    txt(g,x1,top-6,`${a} ahead →`,{'text-anchor':'end'});if(lo<0)txt(g,x0,top-6,`← ${a} behind`);
    const hits=[];bands.forEach((b,i)=>{const y0=top+gh*i+7;txt(g,L-8,y0+gh/2-3,b,{'text-anchor':'end',class:'lab'});
      if(i)el('line',{x1:x0,x2:x1,y1:y0-7,y2:y0-7,class:'grid'},g);
      others.forEach((o,k)=>{const v=val(a,b)-val(o,b),y=y0+k*bh,x=X(v);el('rect',{x:Math.min(z,x),y:y,width:Math.max(1,Math.abs(x-z)),height:bh-2,fill:D.colors[o],rx:2},g);
        txt(g,v>=0?x+4:x-4,y+bh-4,sgn(v),{'text-anchor':v>=0?'start':'end','font-size':Math.min(11,bh)});hits.push([y-1,y+bh-1,b,o])})});
    el('line',{x1:z,x2:z,y1:top,y2:H-20,class:'axis'},g);
    svg.onpointermove=ev=>{const p=svgPt(svg,ev),h=hits.find(([y0,y1])=>p.y>=y0&&p.y<y1);if(!h){tip.hidden=true;return}
      const[,,b,o]=h,A=G.by[a][b]||{m:{},p:{},q:0,pts:0},B=G.by[o][b]||{m:{},p:{},q:0,pts:0};
      const mrows=G.mtypes.map(([m,l])=>`<tr><td>${esc(l)}</td><td>${n(A.m[m]||0)}</td><td>${n(B.m[m]||0)}</td><td>${sgn((A.m[m]||0)-(B.m[m]||0))}</td></tr>`).join('');
      const prow=[['EU','points from Europe'],['NA','points from North America'],['other','points from elsewhere']].map(([k,l])=>`<tr><td>${l}</td><td>${n(A.p[k]||0)}</td><td>${n(B.p[k]||0)}</td><td>${sgn((A.p[k]||0)-(B.p[k]||0))}</td></tr>`).join('');
      tipAt(box,tip,ev,`<b>${esc(b)}: ${esc(a)} vs ${esc(o)}</b><table><tr><td></td><td>${esc(a)}</td><td>${esc(o)}</td><td>lead</td></tr><tr><td>QSOs</td><td>${n(A.q)}</td><td>${n(B.q)}</td><td>${sgn(A.q-B.q)}</td></tr>${mrows}<tr><td>QSO points</td><td>${n(A.pts)}</td><td>${n(B.pts)}</td><td>${sgn(A.pts-B.pts)}</td></tr>${prow}</table>`)};
    svg.onpointerleave=()=>{tip.hidden=true}}
  draw()}

// ---------------------------------------------------------------- activity
function activity(fig){
  const ctl=fig.querySelector('.lgctl'),box=fig.querySelector('.lgbox'),tip=box.querySelector('.lgtip'),calls=D.calls.filter(c=>D.act[c]&&D.act[c].length);
  const svg=el('svg',{role:'img','aria-label':fig.dataset.label},null);box.prepend(svg);let win=[0,span];
  const opts=[['0,'+span,'Whole contest']];for(let m=0;m<span;m+=1440)opts.push([m+','+Math.min(span,m+1440),'Day '+(m/1440+1)]);
  for(let m=0;m<span;m+=360)opts.push([m+','+(m+360),'']);
  seg(ctl,'Show:',opts.filter(o=>o[1]),v=>{win=v.split(',').map(Number);draw()});
  const hours=document.createElement('label');hours.innerHTML='or 6 hours from <select></select>';const sel=hours.querySelector('select');
  sel.innerHTML='<option value="">–</option>'+opts.filter(o=>!o[1]).map(o=>`<option value="${o[0]}">${when(+o[0].split(',')[0])}</option>`).join('');
  sel.onchange=()=>{if(sel.value){win=sel.value.split(',').map(Number);ctl.querySelectorAll('.lgseg button').forEach(b=>b.setAttribute('aria-pressed',false));draw()}};ctl.appendChild(hours);
  const items=[['#2a78d6','running (upper half, station color)'],['#3b3a36','search and pounce (lower half)'],['#1b1b19','● new multipliers']];
  if(Object.values(D.spans).some(s=>s.length))items.push(['#f3e7c4','three run frequencies held at once']);legend(fig,items);
  const cellMap={};calls.forEach(c=>{cellMap[c]={};D.act[c].forEach(r=>{cellMap[c][r[0]+','+r[1]]=r})});
  const vmax=Math.max(8,...calls.flatMap(c=>D.act[c].map(r=>r[2]+r[3])).sort((a,b)=>a-b).slice(-Math.max(1,Math.floor(calls.reduce((s,c)=>s+D.act[c].length,0)*.02))));
  function draw(){svg.innerHTML='';const L=46,x0=L,x1=W-10,rh=17,nb=D.bands.length,blockH=nb*rh+44,H=blockH*calls.length+24;svg.setAttribute('viewBox',`0 0 ${W} ${H}`);
    const X=m=>x0+(x1-x0)*(m-win[0])/(win[1]-win[0]),cw=(x1-x0)*10/(win[1]-win[0]),g=el('g',{},svg),shade=dark.matches?'#4a4230':'#f3e7c4';
    calls.forEach((c,ci)=>{const t0=ci*blockH+20;txt(g,x0,t0-6,c,{class:'ttl'});
      (D.spans[c]||[]).forEach(([a,b,bd,q])=>{if(b<win[0]||a>win[1])return;const xa=X(Math.max(a,win[0])),xb=X(Math.min(b,win[1]));el('rect',{x:xa,y:t0,width:Math.max(1,xb-xa),height:nb*rh,fill:shade},g)});
      D.bands.forEach((b,bi)=>{const y=t0+bi*rh;txt(g,L-6,y+rh/2+4,b,{'text-anchor':'end'});el('line',{x1:x0,x2:x1,y1:y+rh,y2:y+rh,class:'grid'},g)});
      D.act[c].forEach(([s,bi,run,sp,mu])=>{const m=s*10;if(m+10<=win[0]||m>=win[1])return;const x=X(m),y=t0+bi*rh;
        if(run)el('rect',{x,y:y+1,width:Math.max(.6,cw-.3),height:rh/2-1.5,fill:D.colors[c],'fill-opacity':Math.min(1,.2+.8*run/vmax)},g);
        if(sp)el('rect',{x,y:y+rh/2,width:Math.max(.6,cw-.3),height:rh/2-1.5,fill:dark.matches?'#b5b4ab':'#3b3a36','fill-opacity':Math.min(1,.2+.8*sp/vmax)},g);
        if(mu)el('circle',{cx:x+cw/2,cy:y+rh/2,r:Math.min(4.5,1.2+Math.sqrt(mu)),fill:dark.matches?'#f0efec':'#1b1b19'},g)});
      xaxis(g,X,t0,t0+nb*rh,x0,x1)});
    const hl=el('rect',{fill:'none',stroke:dark.matches?'#f0efec':'#1b1b19','stroke-width':1.2,visibility:'hidden'},svg);
    svg.onpointermove=ev=>{const p=svgPt(svg,ev),ci=Math.floor(p.y/blockH),c=calls[ci];if(!c||p.x<x0||p.x>x1){hide();return}
      const t0=ci*blockH+20,bi=Math.floor((p.y-t0)/rh);if(bi<0||bi>=nb){hide();return}
      const m=win[0]+(p.x-x0)/(x1-x0)*(win[1]-win[0]),s=Math.floor(m/10),r=cellMap[c][s+','+bi];
      hl.setAttribute('x',X(s*10));hl.setAttribute('y',t0+bi*rh);hl.setAttribute('width',Math.max(2,cw));hl.setAttribute('height',rh);hl.setAttribute('visibility','visible');
      const other=D.bands.map((b,k)=>[b,cellMap[c][s+','+k]]).filter(([b,x])=>x&&b!==D.bands[bi]).map(([b,x])=>`${b} ${x[2]+x[3]}`);
      const sp=(D.spans[c]||[]).find(([a,b])=>s*10>=a-9&&s*10<b);
      const mc=(D.mc[c]||{})[s+','+bi];
      tipAt(box,tip,ev,`<b><span class="sw" style="background:${D.colors[c]}"></span>${esc(c)} ${esc(D.bands[bi])}, ${when(s*10)}–${when(s*10+10).slice(-5)}</b><br>`+
        (r?`${r[2]} running, ${r[3]} search and pounce${r[4]?`, ${r[4]} new multiplier${r[4]>1?'s':''}`:''}`:'No QSOs on this band')+
        (mc?`<br>New: ${esc(mc)}`:'')+(other.length?`<br>Same 10 minutes: ${esc(other.join(', '))}`:'')+
        (sp?`<br><b>Three run frequencies held</b> ${when(sp[0])}–${when(sp[1]).slice(-5)}: ${esc(sp[2])}`:''))};
    function hide(){tip.hidden=true;hl.setAttribute('visibility','hidden')}
    svg.onpointerleave=hide}
  draw();dark.addEventListener('change',draw)}

const K={race,gap,activity};
document.querySelectorAll('.logfig').forEach(f=>{try{const k=f.dataset.kind;if(!K[k]||(k=='race'&&!D.race)||(k=='gap'&&!D.gap))return;
  f.classList.add('live');K[k](f)}catch(e){f.classList.remove('live');console.error('log chart',e)}});
})();
"""

HOW = {"race": "Hover or tap the chart for the score, QSOs, multipliers and points at that time; the buttons switch "
               "the lower chart between the lead in score, multipliers and QSO points.",
       "gap": "Hover or tap a bar for the band's QSOs, multipliers by type and QSO points by continent; the buttons "
              "switch between multipliers, QSO points and QSOs.",
       "activity": "Hover or tap a cell for its QSOs, the new multipliers and what the station was doing on other "
                   "bands; choose a day or six hours to look closer."}


def widget(kind, fig_no, caption, png=None):
    """One interactive log chart; page_assets() supplies the data, CSS and script once per page. png: the static
    chart, shown until the script has drawn the interactive one, and instead of it where scripts don't run."""
    static = ""
    if png:
        static = (f"<img class='lgstatic' alt='{html.escape(caption, quote=True)}' "
                  f"src='data:image/png;base64,{base64.b64encode(png).decode()}'>")
    return (f"<figure class='logfig' data-kind='{kind}' data-label='{html.escape(caption, quote=True)}'>{static}"
            f"<div class='lgctl'></div><div class='lgbox'><div class='lgtip' hidden></div></div>"
            f"<figcaption>Figure {fig_no}. {caption} <span class='lghow'>{HOW[kind]}</span></figcaption></figure>")


def page_assets(T, meta):
    """(css, html for the end of the body) or None when there is nothing to draw."""
    d = data(T, meta)
    if d is None:
        return None

    def conv(o):
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return float(o)
        raise TypeError(type(o))
    payload = json.dumps(d, separators=(",", ":"), default=conv).replace("</", "<\\/")
    return CSS, f"<script type='application/json' id='loglive-data'>{payload}</script><script>{JS}</script>"

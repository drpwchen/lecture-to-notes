'use strict';
(function(){
const q=(s,r=document)=>r.querySelector(s), qa=(s,r=document)=>[...r.querySelectorAll(s)];
const clock=t=>String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0');

/* theme */
const theme=()=>document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light');
const nameTheme=()=>{ q('#theme-toggle').textContent = theme()==='dark' ? '改成淺色' : '改成深色'; };
q('#theme-toggle').addEventListener('click',()=>{
  const next=theme()==='dark'?'light':'dark'; document.documentElement.dataset.theme=next; nameTheme();
  try{ localStorage.setItem('l2n_theme',next); }catch(e){}
});
matchMedia('(prefers-color-scheme:dark)').addEventListener('change',nameTheme); nameTheme();

/* demo: a note is pressed → its own seconds of the recording play, with that sentence under it */
const demo=q('#demo'), steps=JSON.parse(demo.dataset.steps), v=q('#demo-player'), notes=qa('.demo-note'), pause=q('#demo-pause');
const calm=matchMedia('(prefers-reduced-motion:reduce)').matches;
let at=0, held=calm, seen=false;
function show(i,play){
  at=i; const s=steps[i];
  notes.forEach((n,k)=>n.setAttribute('aria-pressed',String(k===i)));
  q('#demo-tr').textContent=s.tr; q('#demo-orig').textContent=s.orig;
  q('#demo-open').href='shoulder-quick/#t='+s.t;
  if(v.dataset.i!==String(i)){ v.dataset.i=i; v.poster=s.poster; v.src=s.clip; }
  if(play) v.play().catch(()=>{});
}
function hold(on){ held=on; pause.setAttribute('aria-label',on?'播放示範':'暫停示範');
  q('path',pause).setAttribute('d',on?'M8 5l11 7-11 7z':'M7 5h4v14H7zM13 5h4v14h-4z'); if(on) v.pause(); else show(at,true); }
v.addEventListener('ended',()=>{ if(!held) show((at+1)%steps.length,true); });
notes.forEach((n,i)=>n.addEventListener('click',()=>{ v.dataset.i=''; show(i,true); if(!calm && held) hold(false); }));
pause.addEventListener('click',()=>hold(!held));
if(calm) hold(true);
// nothing is downloaded until the demo is on screen, and it rests when scrolled away
new IntersectionObserver(es=>{ const on=es[0].isIntersecting; if(on){ if(!held) show(at,true); seen=true; } else if(seen) v.pause(); },{threshold:.35}).observe(q('.screen'));

/* search across the three talks; the index arrives with the first use */
const box=q('#q'), hits=q('#hits'); let loading=null;
function index(){
  if(window.L2N_INDEX) return Promise.resolve(window.L2N_INDEX);
  if(!loading) loading=new Promise((ok,no)=>{ const s=document.createElement('script'); s.src='assets/search-index.js';
    s.onload=()=>ok(window.L2N_INDEX); s.onerror=()=>{ loading=null; no(); }; document.head.appendChild(s); });
  return loading;
}
function marked(el,text,words){
  const low=text.toLowerCase(); let i=0;
  while(i<text.length){
    let p=-1,w=''; for(const x of words){ const k=low.indexOf(x,i); if(k>=0 && (p<0||k<p)){p=k;w=x;} }
    if(p<0){ el.append(text.slice(i)); break; }
    el.append(text.slice(i,p)); const m=document.createElement('mark'); m.textContent=text.slice(p,p+w.length); el.append(m); i=p+w.length;
  }
}
let ticket=0;
async function run(){
  const words=box.value.trim().toLowerCase().split(/\s+/).filter(Boolean), mine=++ticket;
  if(!words.length){ hits.textContent=''; return; }
  let ix; try{ ix=await index(); }catch(e){ hits.textContent='搜尋資料沒有載入，請重新整理。'; return; }
  if(mine!==ticket) return;
  const found=ix.rows.filter(r=>{ const s=(r[3]+' '+r[4]).toLowerCase(); return words.every(w=>s.includes(w)); }).sort((a,b)=>b[2]-a[2]);
  const n=new Set(found.map(r=>r[0])).size;
  hits.textContent=''; const c=document.createElement('p'); c.className='hits-count';
  c.textContent=found.length ? '在 '+n+' 支影片裡找到 '+found.length+' 處'+(found.length>8?'，先列 8 處':'') : '這三支影片沒有提到「'+box.value.trim()+'」。'; hits.append(c);
  // one from each talk in turn, so the first eight are not all from the longest one
  const by=ix.talks.map((_,k)=>found.filter(r=>r[0]===k)), out=[];
  for(let k=0; out.length<Math.min(8,found.length); k++) for(const l of by) if(l[k] && out.length<8) out.push(l[k]);
  for(const [talk,sec,,text,orig] of out){
    const a=document.createElement('a'); a.className='hit'; a.href=ix.talks[talk][0]+'/#t='+sec;
    const t=document.createElement('time'); t.textContent=clock(sec);
    const d=document.createElement('span'), x=document.createElement('span'); x.className='t'; marked(x,text,words); d.append(x);
    if(orig){ const o=document.createElement('small'); o.lang='en'; marked(o,orig,words); d.append(o); }
    const f=document.createElement('small'); f.textContent=ix.talks[talk][1]; d.append(f);
    a.append(t,d); hits.append(a);
  }
}
let timer=0; box.addEventListener('input',()=>{ clearTimeout(timer); timer=setTimeout(run,120); });
box.addEventListener('focus',()=>index().catch(()=>{}),{once:true});
q('#search').addEventListener('submit',e=>{ e.preventDefault(); run(); });
qa('.chips button').forEach(b=>b.addEventListener('click',()=>{ box.value=b.textContent; run(); }));

/* copy the sentence for the assistant */
q('#copy').addEventListener('click',e=>{ const s=q('#say').textContent, b=e.currentTarget, done=()=>{ b.textContent='已複製'; setTimeout(()=>b.textContent='複製這句',1500); };
  const pick=()=>{ const r=document.createRange(); r.selectNodeContents(q('#say')); const g=getSelection(); g.removeAllRanges(); g.addRange(r); };
  if(navigator.clipboard) navigator.clipboard.writeText(s).then(done,pick); else pick(); });
})();

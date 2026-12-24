/* ============================================================
   lecture-to-notes layout2 viewer
   Sections:
     1. data + state
     2. helpers
     3. video control + sequential autoplay
     4. view state (cover / segment / mode) + where you were
     5. playback↔note sync (auto-highlight + auto-scroll)
     6. sheets (segment list, more)
     7. floating video window (drag / resize / persist)
     8. responsive tier defaults (matchMedia)
     9. pane resizers, text size, search, links
    10. event bindings + init
   ============================================================ */

/* ---- 1. data + state ---- */
const mediaRoot = TIMELINE.media_root_relative_to_html || '..';
const mediaSrc = TIMELINE.media_src || {};
// parts the exporter could not find on disk (exists:false) — notes and timestamps
// stay useful, but pointing the player at them would just fail silently
const missingMedia = new Set((TIMELINE.media_parts||[]).filter(p=>p.exists===false).map(p=>p.file));
const blocks = [...TIMELINE.note_blocks].sort((a,b)=>a.start_sec-b.start_sec || String(a.block_id).localeCompare(String(b.block_id)));
const segments = TIMELINE.segments || [];
const talks = segments.filter(s=>!s.is_overview);          // the numbered segments; the overview has no number
const overview = segments.find(s=>s.is_overview) || null;
const singleSeg = segments.length <= 1;                     // nothing to list → no cover page
let activeSegmentId = segments[0]?.segment_id || '';
let currentView = 'home';            // 'home' | 'segment' — gates whether sync may switch panels
let autoScroll = true;               // the 筆記跟著影片走 switch
let following = true;                // false after the reader scrolls away by hand, until they come back
let programmaticScroll = false;
let spokenSegmentId = '';            // the segment the recording was last heard in

/* ---- 2. helpers ---- */
function q(sel, root=document){return root.querySelector(sel)}
function qa(sel, root=document){return [...root.querySelectorAll(sel)]}
// media URLs stay relative to this page: no scheme (javascript:/data:/http:), no
// //host, no absolute path. The exporter already refuses them; this is the
// second check for a hand-edited or old TIMELINE.
function isRelativeUrl(u){
  const s=String(u||'').replace(/[\u0000- \u007f]/g,'');
  // `c|/x` is a drive letter to the URL parser on a file:// page
  return !!s && !/^[a-z][a-z0-9+.\-]*:/i.test(s) && !/^[a-z]\|/i.test(s) && s[0]!=='/' && s.indexOf('\\')<0;
}
function mediaUrl(file){
  const own=Object.prototype.hasOwnProperty.call(mediaSrc, file) ? mediaSrc[file] : '';
  if(own && isRelativeUrl(own)){const p=String(own).split('/').map(encodeURIComponent).join('/'); return p;}
  const root=isRelativeUrl(mediaRoot) ? mediaRoot : '.';
  return root.replace(/\/$/,'') + '/' + encodeURIComponent(file);
}
function fmt(t){t=Math.max(0,Math.floor(t||0)); return String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0')}
// a course with several clips says which one is playing
function clipName(f){return (TIMELINE.media_parts||[]).length>1 ? f+'　' : ''}
function segmentById(id){return segments.find(s=>s.segment_id===id)}
function segFiles(seg){return (seg && (seg.media_files || [seg.media_file]).filter(Boolean)) || []}  // R9 fallback
function segStart(seg){return Number(!seg.is_overview && seg.range_start!=null ? seg.range_start : seg.start_sec)||0}
function segName(seg){return seg.is_overview ? seg.title : '第 '+(talks.indexOf(seg)+1)+' 段'}
function toast(text){
  const el=q('#toast'); el.textContent=text; el.classList.add('on');
  window.clearTimeout(toast.timer); toast.timer=window.setTimeout(()=>el.classList.remove('on'),1800);
}
// what this browser remembers about this page: segments finished, and the last second watched
const PAGE_KEY=location.pathname;
function remember(name,value){ try{localStorage.setItem('l2n_'+name+':'+PAGE_KEY, JSON.stringify(value));}catch(e){} }
function recall(name){ try{return JSON.parse(localStorage.getItem('l2n_'+name+':'+PAGE_KEY));}catch(e){return null;} }

/* ---- 3. video control + sequential autoplay ----
   One player object, two engines behind it:
     file     the page's own <video> (a local clip, or an https file named in source.json)
     youtube  an <iframe> created on the first play, driven by postMessage — YouTube's own
              script is never loaded into this page, so the CSP keeps its one inline script
   `started` means the reader has pressed play once. Until then a poster (the note's own
   screenshot, or the clip's first frame) covers the player, whichever engine it is. */
const online = TIMELINE.media_online || {};
const captions = TIMELINE.captions || [];
const YT = 'https://www.youtube-nocookie.com';
const ytState = {frame:null, ready:false, time:0, at:0, playing:false, queue:[]};
const listeners = {time:[], play:[], pause:[], ended:[]};
function emit(name){ listeners[name].forEach(f=>f()); }
const player = {
  file:'', wanted:0, started:false,
  source(){ return Object.prototype.hasOwnProperty.call(online, this.file) ? online[this.file] : null; },
  isYT(){ const o=this.source(); return !!o && o.kind==='youtube'; },
  get paused(){ return this.isYT() ? !ytState.playing : q('#player').paused; },
  get time(){
    if(!this.started) return this.wanted;
    if(!this.isYT()){ const v=q('#player'); return v.readyState ? v.currentTime : this.wanted; }
    // position reports arrive a few times a second; run the clock on between them
    return ytState.time + (ytState.playing ? Math.min(1.5,(performance.now()-ytState.at)/1000) : 0);
  },
  on(name,f){ listeners[name].push(f); },
  begin(){ this.started=true; document.body.classList.add('started'); q('#player').controls=true; },
  cue(file,t,autoplay){
    const changed = this.file!==file; this.file=file; this.wanted=t;
    if(this.isYT()){
      if(autoplay && !ytState.frame) ytStart(t);
      else if(ytState.frame){ ytState.time=t; ytState.at=performance.now(); ytCommand('seekTo',[t,true]); if(autoplay) ytCommand('playVideo'); }
      if(autoplay) this.begin();
    }else{
      const v=q('#player');
      if(autoplay) this.begin();
      if(changed || !v.src){
        if(online[file] && !this.started){ showPoster(t); return; }   // no download before a click
        v.src = online[file] ? online[file].url : mediaUrl(file);
        // `wanted`, not t: another time code may have been pressed while the file was loading
        v.addEventListener('loadedmetadata',()=>{try{v.currentTime=this.wanted}catch(e){}; if(autoplay) v.play().catch(()=>{});},{once:true});
        v.load();
      }else{ try{v.currentTime=t}catch(e){}; if(autoplay) v.play().catch(()=>{}); }
    }
    showPoster(t);
  },
  play(){ if(!this.started) this.cue(this.file,this.wanted,true); else if(this.isYT()) ytCommand('playVideo'); else q('#player').play().catch(()=>{}); },
  pause(){ if(this.isYT()) ytCommand('pauseVideo'); else q('#player').pause(); },
  toggle(){ this.paused ? this.play() : this.pause(); },
};
function ytCommand(func,args){
  const msg=JSON.stringify({event:'command',func,args:args||[]});
  if(!ytState.ready){ ytState.queue.push(msg); return; }
  ytState.frame.contentWindow.postMessage(msg, YT);
}
function ytStart(t){
  const f=document.createElement('iframe');
  f.title='影片播放器'; f.allow='autoplay; encrypted-media; picture-in-picture; fullscreen'; f.allowFullscreen=true;
  f.referrerPolicy='strict-origin-when-cross-origin';
  f.src=YT+'/embed/'+encodeURIComponent(player.source().id)+'?enablejsapi=1&autoplay=1&playsinline=1&rel=0&start='+Math.floor(t)
    +(location.protocol==='https:'||location.protocol==='http:' ? '&origin='+encodeURIComponent(location.origin) : '');
  ytState.frame=f; ytState.time=t; ytState.at=performance.now();
  f.addEventListener('load',()=>{
    let tries=0;
    const hello=()=>{ if(ytState.ready || tries++>40) return;
      f.contentWindow.postMessage(JSON.stringify({event:'listening',id:1,channel:'widget'}), YT); window.setTimeout(hello,250); };
    hello();
  });
  q('#player').hidden=true; q('#player-box').appendChild(f);
}
window.addEventListener('message',e=>{
  if(e.origin!==YT || !ytState.frame || e.source!==ytState.frame.contentWindow) return;
  let d; try{ d=JSON.parse(e.data); }catch(_){ return; }
  if(!d || typeof d!=='object') return;
  if(!ytState.ready){ ytState.ready=true; ytState.queue.splice(0).forEach(m=>ytState.frame.contentWindow.postMessage(m,YT)); }
  const info=d.info;
  if(!info || typeof info!=='object') return;
  if(typeof info.currentTime==='number'){ ytState.time=info.currentTime; ytState.at=performance.now(); }
  if(typeof info.playerState==='number'){
    const was=ytState.playing; ytState.playing = info.playerState===1;
    if(ytState.playing && !was) emit('play');
    if(!ytState.playing && was) emit(info.playerState===0 ? 'ended' : 'pause');
  }
  if(ytState.playing) emit('time');
});
// before the first play: the note's own screenshot nearest that second, and a play button
function showPoster(t){
  const p=q('#player-poster'), gone=missingMedia.has(player.file) && !online[player.file];
  p.hidden = player.started || gone || !player.file;
  q('#player').controls = p.hidden;              // one play button at a time
  const label='從 '+fmt(t)+' 播放';
  q('#play-main-label').textContent=label+'影片';
  if(!p.hidden){
    let best=null;
    qa('.note-panel a.shot').forEach(a=>{ if(a.dataset.file!==player.file) return;
      const d=Math.abs(Number(a.dataset.t)-t); if(!best || d<best.d) best={d,src:a.querySelector('img').getAttribute('src')}; });
    let img=q('img',p);
    if(best){ if(!img){ img=document.createElement('img'); img.alt=''; p.prepend(img); } if(img.getAttribute('src')!==best.src) img.src=best.src; }
    else if(img) img.remove();
    p.classList.toggle('bare', !best);          // no screenshot: the clip's own frame shows through
    q('#poster-label').textContent=label;
    p.setAttribute('aria-label',label+'影片');
  }
  showSourceLink(t); showCaption(t);
}
function showSourceLink(t){
  const o=player.source(), a=q('#open-source');
  a.hidden = !(o && o.kind==='youtube');
  if(!a.hidden) a.href='https://www.youtube.com/watch?v='+encodeURIComponent(o.id)+'&t='+Math.floor(t)+'s';
}
const CAPTION_MODES = captions.some(c=>c[3])
  ? [['both','中＋原文'],['tr','中文'],['orig','原文'],['off','關']]
  : [['both','開'],['off','關']];
let captionMode='both'; try{ const m=localStorage.getItem('l2n_caption'); if(CAPTION_MODES.some(x=>x[0]===m)) captionMode=m; }catch(e){}
let captionShown=-2;
function showCaption(t, force){
  if(!captions.length) return;
  let k=-1;
  const lead = player.paused ? 0.99 : 0.15;   // a time code is a whole second; at rest, show the sentence that starts within it
  for(let i=0;i<captions.length && captions[i][0]<=t+lead;i++) k=i;
  if(k>=0 && t>captions[k][1]+4) k=-1;      // a long silence: do not leave an old line standing
  if(k===captionShown && !force) return;
  captionShown=k;
  const box=q('#caption'); box.hidden = captionMode==='off'; box.textContent='';
  if(k<0 || captionMode==='off') return;
  const [,,orig,tr]=captions[k];
  if(captionMode!=='orig'){ const main=document.createElement('span'); main.textContent=tr||orig; box.appendChild(main); }
  if(captionMode==='orig' || (captionMode==='both' && tr)){ const o=document.createElement('span'); o.className='c-orig'; o.textContent=orig; box.appendChild(o); }
}
function setCaptionMode(m){
  captionMode=m; try{ localStorage.setItem('l2n_caption',m); }catch(e){}
  q('#caption-mode').textContent=CAPTION_MODES.find(x=>x[0]===m)[1];
  showCaption(player.time,true);
}
function setVideo(file, t, autoplay=true){
  const gone=missingMedia.has(file) && !online[file], note=q('#player-missing');
  document.body.classList.toggle('no-video', gone);
  note.hidden=!gone;
  // several clips: say which one this is (one clip needs no name)
  q('#now').hidden = (TIMELINE.media_parts||[]).length<2; q('#now').textContent='影片檔：'+file;
  if(gone){
    note.textContent='找不到影片檔「'+file+'」，筆記和截圖仍然可以看。';
    const v=q('#player'); v.removeAttribute('src'); player.file=''; v.load(); q('#player-poster').hidden=true;
    return;
  }
  if(autoplay && isNarrow()) setVideoMin(false);     // phone: pressing any time opens the picture
  player.cue(file,t,autoplay);
}
// when a clip ends, continue to the next clip of the SAME segment (R8: order from media_files only)
function playNextClip(){
  const seg=segmentById(activeSegmentId); const files=segFiles(seg);
  const i=files.indexOf(player.file);
  if(i>=0 && i+1<files.length){
    const nxt=files.slice(i+1).find(f=>!missingMedia.has(f));
    if(nxt) setVideo(nxt, 0, true);
  }else if(seg) markSeen(seg.segment_id);
}

/* ---- 4. view state ---- */
function setMode(mode){
  for(const m of ['summary','replay','split']) document.body.classList.toggle('mode-'+m, m===mode);
  qa('.modebar button').forEach(btn=>btn.setAttribute('aria-pressed', String(btn.dataset.mode===mode)));
  q('#split-toggle').setAttribute('aria-checked', String(mode==='split'));
}
function showPaneSection(paneSel, sectionId, emptySel, scrollTop=false){
  qa('.note-panel', q(paneSel)).forEach(el=>{ if(el.id!=='home') el.classList.toggle('active', el.id===sectionId); });
  const has = Boolean(sectionId && q('#'+CSS.escape(sectionId), q(paneSel)));
  q(emptySel).classList.toggle('active', !has);
  if(scrollTop) scrollPane(q(paneSel), 0);
}
function showHome(){
  if(!player.paused) player.pause();
  currentView='home'; closeSheets();
  document.body.classList.add('home-view');
  q('#summary-pane').scrollTop=showHome.top||0;       // back to the row that was pressed
  refreshProgress();
}
function showSegment(segmentId, scrollTop=false){
  const seg = segmentById(segmentId); if(!seg) return;
  if(currentView==='home') showHome.top=q('#summary-pane').scrollTop;
  currentView='segment';
  document.body.classList.remove('home-view');
  activeSegmentId = segmentId;
  qa('.segment-card').forEach(el=>el.classList.toggle('is-active', el.dataset.segmentId===segmentId));
  showPaneSection('#summary-pane', seg.summary_section_id || '', '#summary-empty', scrollTop);
  showPaneSection('#replay-pane', seg.replay_section_id || '', '#replay-empty', scrollTop);
  document.body.classList.toggle('no-transcript', seg.has_transcript===false && Boolean(seg.summary_section_id));
  if(!seg.summary_section_id && document.body.classList.contains('mode-summary')) setMode('replay');
  const n=talks.indexOf(seg)+1;
  q('#segment-title').textContent = (n && talks.length>1 ? n+'/'+talks.length+'　' : '') + seg.title;
  fillSteps(seg);
}
/* one step back, one step on: the big button ending each segment, and the pair under the recording */
function stepFrom(seg,dir){
  const i=talks.indexOf(seg);
  return dir>0 ? (i<0 ? talks[0] : talks[i+1]) : (i>0 ? talks[i-1] : null);
}
function fillSteps(seg){
  const next=stepFrom(seg,1), prev=stepFrom(seg,-1);
  qa('.seg-end').forEach(nav=>{
    nav.hidden=singleSeg;
    const b=q('.seg-next',nav); q('small',b).textContent = next ? (seg.is_overview ? '從頭看' : '下一段') : '最後一段看完了';
    q('b',b).textContent = next ? (talks.indexOf(next)+1)+'　'+next.title : '回目錄';
    const p=q('.seg-prev',nav); p.hidden=!prev; if(prev) q('span',p).textContent='上一段：'+prev.title;
  });
  const map=q('#seg-map'); map.hidden = talks.length<2;
  qa('.control-button',map).forEach(b=>{ b.disabled = !stepFrom(seg,Number(b.dataset.segStep)); });
  q('#seg-map-text').textContent = seg.is_overview ? seg.title+'，共 '+talks.length+' 段' : '第 '+(talks.indexOf(seg)+1)+' 段，共 '+talks.length+' 段';
  qa('#seg-map-bars button').forEach(b=>b.classList.toggle('is-active', b.dataset.segmentId===seg.segment_id));
}
/* open a segment from any list. It plays when asked to, or when something was already playing. */
function openSegment(id, play=false, t=null, file=''){
  const seg=segmentById(id); if(!seg) return;
  const wasPlaying=!player.paused, from=currentView;
  closeSheets(); following=true; closeSearch();
  showSegment(id,true);
  file=file || seg.media_file; if(t==null) t=segStart(seg);
  if(from==='home') pushPlace(file,t,id);
  if(file){ setVideo(file,t,play||wasPlaying); activateForTime(file,t,false,true); spokenSegmentId=id; }
  savePlace(file,t);
  updateFollowPill();
}
function step(dir){
  const seg=segmentById(activeSegmentId), to=stepFrom(seg,dir);
  if(dir>0) markSeen(activeSegmentId);
  if(to) openSegment(to.segment_id); else if(dir>0) goHome();
}
/* the browser's own back button (and the phone's back swipe) leaves a segment for the cover */
function placeUrl(file,t){
  return (TIMELINE.media_parts||[]).length===1 ? '#t='+Math.floor(t) : '?f='+encodeURIComponent(file)+'&t='+Math.floor(t);
}
function pushPlace(file,t,id){
  try{ history.pushState({l2n:id},'',placeUrl(file,t)); }
  catch(e){ try{ history.pushState({l2n:id},''); }catch(_){} }     // file:// pages may not change their query
}
function goHome(){
  const pushed=history.state && history.state.l2n;
  showHome();
  if(pushed) history.back();
  else{ try{ history.replaceState(null,'',location.pathname); }catch(e){} }
}
window.addEventListener('popstate',e=>{
  if(e.state && e.state.l2n){ if(currentView==='home') { showSegment(e.state.l2n,true); } }
  else if(!singleSeg && !/^#t=\d/.test(location.hash) && !new URLSearchParams(location.search).get('t')) showHome();
});
/* progress: a segment counts as seen once its end was reached, by listening or by reading */
const seen=new Set(recall('seen')||[]);
function markSeen(id){
  if(seen.has(id) || !talks.some(s=>s.segment_id===id)) return;
  seen.add(id); remember('seen',[...seen]); refreshProgress();
}
function savePlace(file,t){
  const seg=segmentById(activeSegmentId);
  if(currentView==='segment' && seg && !seg.is_overview && file) remember('at',{s:activeSegmentId,f:file,t:Math.floor(t)});
}
function lastPlace(){ const a=recall('at'); return a && talks.some(s=>s.segment_id===a.s) && a.f ? a : null; }
function refreshProgress(){
  qa('.segment-card, .home-card').forEach(c=>{ const m=q('.seen-mark',c); if(m) m.hidden=!seen.has(c.dataset.segmentId); });
  qa('#seg-map-bars button').forEach(b=>b.classList.toggle('is-seen', seen.has(b.dataset.segmentId)));
  const start=q('#home-start-label'); if(!start) return;
  const at=lastPlace(), n=talks.filter(s=>seen.has(s.segment_id)).length;
  start.textContent = at ? '繼續看第 '+(talks.findIndex(s=>s.segment_id===at.s)+1)+' 段（'+fmt(at.t)+'）' : (overview||talks.length>1 ? '從第 1 段開始看' : '開始看');
  q('#home-progress').hidden=!at;
  q('#home-progress-text').textContent = '看過 '+n+' 段，共 '+talks.length+' 段';
}
/* 只看截圖: every screenshot of every segment on one page, taken from the notes themselves */
function figureCards(){
  const out=[], taken=new Set();
  for(const seg of talks){
    const panel=seg.summary_section_id && q('#'+CSS.escape(seg.summary_section_id)); if(!panel) continue;
    qa('img.fig',panel).forEach(img=>{
      const src=img.getAttribute('src'); if(taken.has(src)) return; taken.add(src);
      const shot=img.closest('a.shot'), box=(shot||img).parentElement, after=box && box.nextElementSibling;
      out.push({seg, img, t:shot?Number(shot.dataset.t):null, file:shot?shot.dataset.file:'',
        cap: after && after.tagName==='BLOCKQUOTE' ? after.textContent.trim() : ''});
    });
  }
  return out;
}
function buildFigures(){
  const cards=figureCards(); if(!cards.length) return;
  q('#home-tabs').hidden=false;
  q('[data-home-tab="figs"]').textContent='只看截圖（'+cards.length+'）';
  const root=q('#home-figs'), el=(tag,cls,text)=>{ const e=document.createElement(tag); e.className=cls; if(text) e.textContent=text; return e; };
  for(const c of cards){
    const b=el('button','fig-card'), pic=el('span','fig-pic'), img=document.createElement('img');
    b.type='button'; b.dataset.segmentId=c.seg.segment_id; b.dataset.src=c.img.getAttribute('src');
    if(c.t!=null){ b.dataset.t=c.t; b.dataset.file=c.file; }
    img.src=c.img.getAttribute('src'); img.alt=''; img.loading='lazy'; pic.appendChild(img);
    if(c.t!=null) pic.appendChild(el('span','shot-time',fmt(c.t)));
    b.append(pic, el('span','fig-cap',c.cap||c.seg.title), el('span','fig-seg',segName(c.seg)+'　'+c.seg.title));
    root.appendChild(b);
  }
}
function setHomeTab(tab){
  qa('[data-home-tab]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.homeTab===tab)));
  q('#home-list').hidden = tab!=='list'; q('#home-figs').hidden = tab!=='figs';
}

/* ---- 5. playback↔note sync ---- */
function setAutoScroll(value){
  autoScroll=Boolean(value); following=true;
  q('#toggle-scroll').setAttribute('aria-checked', String(autoScroll));
  updateFollowPill();
}
function scrollPane(pane,top){
  programmaticScroll = true;
  pane.scrollTo({top: Math.max(0, top), behavior: 'auto'});
  window.clearTimeout(scrollPane.timer); scrollPane.timer=window.setTimeout(()=>{programmaticScroll = false;}, 80);
}
// bring a line into the reading zone; leave the page alone when it is there already
function scrollIntoPane(el, pane, always){
  const paneRect = pane.getBoundingClientRect(), elRect = el.getBoundingClientRect();
  if(!paneRect.height) return;
  const top=elRect.top-paneRect.top, room=pane.clientHeight;
  if(!always && top>=8 && top+Math.min(elRect.height,room*.5) <= room*.8) return;
  scrollPane(pane, pane.scrollTop + top - room*(elRect.height>room*.5 ? .04 : .28));
}
function scrollBlockInsidePane(block, paneSel, always){
  const pane = q(paneSel);
  const el = pane && q('[data-sync-block="'+CSS.escape(block.block_id)+'"]', pane);
  if(el) scrollIntoPane(el, pane, always);
}
// the other text was just opened: start at the line being said, not at the top
function showCurrentLine(){
  for(const pane of [q('#summary-pane'),q('#replay-pane')]){ const el=q('.note-panel.active .is-active',pane); if(el) scrollIntoPane(el,pane); }
}
/* The reader scrolled by hand while it plays: stop moving the page (and stop changing segments
   under them), and offer the way back. */
function letGo(){
  if(!autoScroll || player.paused || !following || currentView!=='segment') return;
  following=false; updateFollowPill();
}
function updateFollowPill(){ q('#follow-pill').hidden = !(autoScroll && !following && !player.paused && currentView==='segment'); }
function backToSpeech(){
  following=true; updateFollowPill();
  const seg=segmentAt(player.file,player.time); if(seg && !segmentById(activeSegmentId).is_overview) showSegment(seg.segment_id);
  shownBlocks=''; activateForTime(player.file,player.time,true,true);
}
/* the content segment whose own time range holds t (the whole-talk overview never claims it) */
function inRange(seg,t){ return Boolean(seg) && (seg.range_end==null || (seg.range_start<=t && t<seg.range_end)); }
function segmentAt(file,t){ return segments.find(s=>!s.is_overview && s.range_end!=null && segFiles(s).includes(file) && inRange(s,t)); }
function matchingBlocks(file,t){
  const now=blocks.filter(b => b.media_file===file && Number(b.start_sec)-0.15 <= t && t < Number(b.end_sec)+0.15), last={};
  // on the second where one note ends and the next begins, only the next one is current
  for(const b of now) last[b.section_id]=Math.max(last[b.section_id]||0, Number(b.start_sec));
  return now.filter(b=>Number(b.start_sec)===last[b.section_id]);
}
let shownBlocks='';
function activateForTime(file,t, doScroll=true, force=false){
  if(!force && player.paused) return;
  showCaption(t); showSourceLink(t);
  if(currentView==='home') return;             // R1: playback never switches the cover to a segment
  const candidates = matchingBlocks(file,t), here = segmentAt(file,t);
  if(!force && here){                          // heard to its end → seen
    if(spokenSegmentId && spokenSegmentId!==here.segment_id && stepFrom(segmentById(spokenSegmentId),1)===here) markSeen(spokenSegmentId);
    spokenSegmentId=here.segment_id;
  }
  const active=segmentById(activeSegmentId);
  const own = candidates.find(b=>b.segment_id===activeSegmentId && inRange(active,t)) || (here && candidates.find(b=>b.segment_id===here.segment_id));
  if(!own && !here && !candidates.length) return;
  const segId = own ? own.segment_id : here ? here.segment_id : (candidates.find(b=>b.section_kind==='summary_note') || candidates[0]).segment_id;
  if(segId!==activeSegmentId){
    if(!force && !(autoScroll && following)) return;      // reading elsewhere: do not turn the page
    showSegment(segId, true);
  }
  const lit = candidates.filter(b=>b.segment_id===segId), key=segId+'|'+lit.map(b=>b.block_id).join();
  if(key===shownBlocks && !force) return;
  shownBlocks=key;
  qa('[data-sync-block].is-active').forEach(el=>el.classList.remove('is-active'));
  for(const block of lit){
    const el = q('[data-sync-block="'+CSS.escape(block.block_id)+'"]');
    if(el) el.classList.add('is-active');
  }
  if(doScroll && autoScroll && following){
    for(const paneSel of ['#summary-pane','#replay-pane']){
      const block = lit.find(item => q('[data-sync-block="'+CSS.escape(item.block_id)+'"]', q(paneSel)));
      if(block) scrollBlockInsidePane(block, paneSel);
    }
  }
}
for(const paneSel of ['#summary-pane','#replay-pane']){
  const pane = q(paneSel);
  pane.addEventListener('wheel', letGo, {passive:true});
  pane.addEventListener('touchmove', letGo, {passive:true});
  pane.addEventListener('scroll', ()=>{       // read to the end → seen
    if(currentView==='segment' && !programmaticScroll && pane.scrollHeight>pane.clientHeight+60
       && pane.scrollTop+pane.clientHeight>=pane.scrollHeight-60) markSeen(activeSegmentId);
  }, {passive:true});
}
/* a time, a screenshot or a whole note was pressed: play that second, and keep what was pressed in sight */
function pressTime(el, from){
  const t=Number(el.dataset.t||0), pane=from.closest('.note-half');
  useHint(); following=true;
  setVideo(el.dataset.file,t); activateForTime(el.dataset.file,t,false,true); updateFollowPill();
  if(pane) window.requestAnimationFrame(()=>scrollIntoPane(from,pane));
}
function useHint(){ if(q('#hint').hidden) return; q('#hint').hidden=true; try{localStorage.setItem('l2n_hint','used');}catch(e){} }

/* ---- 6. sheets ----
   Two of them: the segment list (docked as a column on a wide screen, a sheet elsewhere)
   and 更多. Everything that is not needed every minute lives in 更多. */
function setDrawer(open){
  document.body.classList.toggle('drawer-closed', !open);
  q('#drawer-toggle').setAttribute('aria-expanded', String(open));
  if(open){ const on=q('.segment-card.is-active'); if(on) on.scrollIntoView({block:'nearest'}); }
}
function setMore(open){
  document.body.classList.toggle('more-open', open);
  q('#more-toggle').setAttribute('aria-expanded', String(open));
}
function closeSheets(){ setMore(false); if(drawerOverlays()) setDrawer(false); }

/* ---- 7. floating video window ---- */
const FKEY='l2n_float';
function loadFloatState(){ try{return JSON.parse(localStorage.getItem(FKEY))||{};}catch(e){return {};} }
function saveFloatState(s){ try{localStorage.setItem(FKEY, JSON.stringify(s));}catch(e){} }
function clampFloat(){
  const vp=q('#video-pane');
  if(!document.body.classList.contains('video-floating')) return;
  const r=vp.getBoundingClientRect();
  let left=parseFloat(vp.style.left), top=parseFloat(vp.style.top);
  if(!isNaN(left)){ left=Math.min(Math.max(0,left), Math.max(0,window.innerWidth-r.width)); vp.style.left=left+'px'; }
  if(!isNaN(top)){ top=Math.min(Math.max(0,top), Math.max(0,window.innerHeight-r.height)); vp.style.top=top+'px'; }
}
// collapsed video: the floating window keeps its title bar, the phone tier keeps its play bar
function setVideoMin(on){
  document.body.classList.toggle('video-min', on);
  q('#video-min-toggle').textContent = on ? '打開' : '縮小';
  q('#video-collapse-label').textContent = on ? '打開影片' : '收起影片';
  clampFloat();
}
function setVideoFloating(on, persist){
  document.body.classList.toggle('video-floating', on);
  q('#video-float-toggle').setAttribute('aria-checked', String(on));
  if(!on && !isNarrow()) setVideoMin(false);
  const vp=q('#video-pane');
  if(on){
    const fs=loadFloatState();
    if(fs.w) document.body.style.setProperty('--float-w', fs.w+'px');
    if(fs.h) document.body.style.setProperty('--float-h', fs.h+'px');
    if(fs.x!=null && fs.y!=null){ vp.style.left=fs.x+'px'; vp.style.top=fs.y+'px'; vp.style.right='auto'; vp.style.bottom='auto'; }
    else { vp.style.left=vp.style.top=vp.style.right=vp.style.bottom=''; }
    clampFloat();
  }else{
    vp.style.left=vp.style.top=vp.style.right=vp.style.bottom='';
  }
  if(persist){ const fs=loadFloatState(); fs.on=on; saveFloatState(fs); }
}
function installFloat(){
  const vp=q('#video-pane'), handle=q('#drag-handle');
  if(handle){
    handle.addEventListener('pointerdown', e=>{
      if(!document.body.classList.contains('video-floating')) return;
      e.preventDefault(); try{handle.setPointerCapture(e.pointerId);}catch(_){}
      const r=vp.getBoundingClientRect(); const ox=e.clientX-r.left, oy=e.clientY-r.top;
      const move=m=>{ let x=m.clientX-ox, y=m.clientY-oy;
        x=Math.min(Math.max(0,x), Math.max(0,window.innerWidth-r.width));
        y=Math.min(Math.max(0,y), Math.max(0,window.innerHeight-r.height));
        vp.style.left=x+'px'; vp.style.top=y+'px'; vp.style.right='auto'; vp.style.bottom='auto'; };
      const up=()=>{ cleanup(); const fs=loadFloatState(); fs.x=parseFloat(vp.style.left)||0; fs.y=parseFloat(vp.style.top)||0; saveFloatState(fs); };
      const cleanup=()=>{ try{handle.releasePointerCapture(e.pointerId);}catch(_){}
        handle.removeEventListener('pointermove',move); handle.removeEventListener('pointerup',up); handle.removeEventListener('pointercancel',up); };
      handle.addEventListener('pointermove',move); handle.addEventListener('pointerup',up); handle.addEventListener('pointercancel',up);
    });
  }
  // four corners: each resizes from its own corner (W/N edges also move left/top) (#1)
  qa('.rz').forEach(rz=>{
    rz.addEventListener('pointerdown', e=>{
      if(!document.body.classList.contains('video-floating')) return;
      e.preventDefault(); e.stopPropagation(); try{rz.setPointerCapture(e.pointerId);}catch(_){}
      const c=rz.dataset.corner||'se'; const r=vp.getBoundingClientRect();
      const x0=e.clientX, y0=e.clientY, w0=r.width, h0=r.height, l0=r.left, t0=r.top;
      vp.style.left=l0+'px'; vp.style.top=t0+'px'; vp.style.right='auto'; vp.style.bottom='auto';
      const move=m=>{ let dx=m.clientX-x0, dy=m.clientY-y0, w=w0, h=h0, l=l0, t=t0;
        if(c.includes('e')) w=w0+dx;
        if(c.includes('s')) h=h0+dy;
        if(c.includes('w')){ w=w0-dx; l=l0+dx; }
        if(c.includes('n')){ h=h0-dy; t=t0+dy; }
        if(w<220){ if(c.includes('w')) l=l0+(w0-220); w=220; }
        if(h<150){ if(c.includes('n')) t=t0+(h0-150); h=150; }
        l=Math.min(Math.max(0,l), Math.max(0,window.innerWidth-w));
        t=Math.min(Math.max(0,t), Math.max(0,window.innerHeight-h));
        vp.style.left=l+'px'; vp.style.top=t+'px';
        document.body.style.setProperty('--float-w', w+'px'); document.body.style.setProperty('--float-h', h+'px'); };
      const up=()=>{ cleanup(); const fs=loadFloatState();
        fs.w=parseFloat(getComputedStyle(document.body).getPropertyValue('--float-w'))||380;
        fs.h=parseFloat(getComputedStyle(document.body).getPropertyValue('--float-h'))||290;
        fs.x=parseFloat(vp.style.left)||0; fs.y=parseFloat(vp.style.top)||0; saveFloatState(fs); };
      const cleanup=()=>{ try{rz.releasePointerCapture(e.pointerId);}catch(_){}
        rz.removeEventListener('pointermove',move); rz.removeEventListener('pointerup',up); rz.removeEventListener('pointercancel',up); };
      rz.addEventListener('pointermove',move); rz.addEventListener('pointerup',up); rz.addEventListener('pointercancel',up);
    });
  });
}

/* ---- 8. responsive tier defaults ---- */
const NARROW = '(max-width:768px),(max-width:1024px) and (orientation:portrait)';   // same text as viewer.css
const mqlNarrow = window.matchMedia(NARROW);
const mqlMid = window.matchMedia('(max-width:1180px)');
function isNarrow(){ return mqlNarrow.matches; }
function currentTier(){ return mqlNarrow.matches ? 'narrow' : (mqlMid.matches ? 'mid' : 'wide'); }
let lastTier = null;
let narrowLeftSplit = false;   // the phone tier switched 一起看 off; switch it back on a wider screen
function drawerOverlays(){ return currentTier()!=='wide'; }
function applyTier(tier){
  // phone: one reading column and one play bar; the picture opens on the first play
  if(tier==='narrow'){
    setDrawer(false); setVideoFloating(false,false); setVideoMin(!player.started);
    if(document.body.classList.contains('mode-split')){ setMode('summary'); narrowLeftSplit=true; }
    return;
  }
  setVideoMin(false);
  if(narrowLeftSplit){ setMode('split'); narrowLeftSplit=false; }
  const fs=loadFloatState(); setVideoFloating(!!fs.on,false);     // honor saved pref
  let list=false; try{ list=localStorage.getItem('l2n_list')==='open'; }catch(e){}
  setDrawer(tier==='wide' && list);                               // docked only for readers who asked for it
}
function onTierChange(){ const t=currentTier(); if(t!==lastTier){ lastTier=t; applyTier(t); } clampFloat(); }
mqlNarrow.addEventListener('change', onTierChange);
mqlMid.addEventListener('change', onTierChange);
window.addEventListener('resize', clampFloat);

/* ---- 9. pane resizers ---- */
function installResizers(){
  const app = q('.app-v3');
  const split = q('.split-notes');
  const col = q('#col-resizer');
  const row = q('#split-resizer');
  if(col){
    col.addEventListener('pointerdown', event => {
      event.preventDefault();
      try{col.setPointerCapture(event.pointerId);}catch(e){}
      col.classList.add('dragging');
      const onMove = move => {
        const rect = app.getBoundingClientRect();
        const width = Math.min(Math.max(move.clientX - rect.left, 360), Math.max(420, rect.width - 720));
        app.style.setProperty('--video-col', width + 'px');
      };
      const onUp = up => {
        try{col.releasePointerCapture(up.pointerId);}catch(e){}
        col.classList.remove('dragging');
        col.removeEventListener('pointermove', onMove);
        col.removeEventListener('pointerup', onUp);
      };
      col.addEventListener('pointermove', onMove);
      col.addEventListener('pointerup', onUp);
    });
  }
  if(row){
    row.addEventListener('pointerdown', event => {
      event.preventDefault();
      try{row.setPointerCapture(event.pointerId);}catch(e){}
      row.classList.add('dragging');
      const onMove = move => {
        const rect = split.getBoundingClientRect();
        const top = Math.min(Math.max(move.clientY - rect.top, 120), Math.max(160, rect.height - 160));
        split.style.setProperty('--summary-row', top + 'px');
      };
      const onUp = up => {
        try{row.releasePointerCapture(up.pointerId);}catch(e){}
        row.classList.remove('dragging');
        row.removeEventListener('pointermove', onMove);
        row.removeEventListener('pointerup', onUp);
      };
      row.addEventListener('pointermove', onMove);
      row.addEventListener('pointerup', onUp);
    });
  }
}

/* ---- 9b. font scale (老花 zoom: scales the rem-based UI, persisted) ---- */
const ZKEY='l2n_fontscale';
let fontScale=1; try{const _z=parseFloat(localStorage.getItem(ZKEY)); if(_z) fontScale=_z;}catch(e){}
function applyFontScale(s){
  fontScale=Math.min(1.7, Math.max(0.85, Math.round(s*100)/100));
  document.documentElement.style.fontSize=(16*fontScale)+'px';
  try{localStorage.setItem(ZKEY, String(fontScale));}catch(e){}
}

/* ---- 9c. in-viewer full-text search (dependency-free) ----
   Filters ALL note_blocks (summary + transcript, every segment) PLUS the slide
   layer (slide_blocks: OCR text + VLM summary per canonical slide — terms that
   appear only ON a slide, never spoken) by AND-of-terms, lists the notes before the
   transcript, and plays that second on click. Slide hits jump to the slide's display
   window (the slide is on screen in the video itself — no copied image needed). */
const slideBlocks = TIMELINE.slide_blocks || [];
/* Text of the notes that is no timed line of its own: corrections, citations, figure captions,
   untimed bullets. It plays from the time code it carries, or from the last one above it. */
const asides = qa('#summary-pane .summary-section').flatMap(panel=>{
  const seg=segmentById(panel.dataset.segmentId), out=[]; if(!seg) return out;
  let at=null;
  for(const el of qa('[data-t],[data-start],blockquote,li:not([data-sync-block])',panel)){
    if(el.matches('[data-t],[data-start]')){ at={t:Number(el.dataset.t ?? el.dataset.start), file:el.dataset.file}; continue; }
    if(el.closest('[data-sync-block]') || (el.matches('li') && q('li',el)) || el.parentElement.closest('blockquote')) continue;
    const own=q('[data-t]',el), words=el.cloneNode(true); qa('.ts',words).forEach(x=>x.remove());
    const text=words.textContent.replace(/\s+/g,' ').trim(); if(!text) continue;
    const from=own ? {t:Number(own.dataset.t), file:own.dataset.file} : at || {t:Number(seg.range_start ?? seg.start_sec)||0, file:segFiles(seg)[0]};
    out.push({el, segment_id:seg.segment_id, text, start_sec:from.t, file:from.file});
  }
  return out;
});
function jumpToAside(i){
  const a=asides[i]; if(!a) return;
  openSegment(a.segment_id, true, a.start_sec, a.file);
  if(!document.body.classList.contains('mode-split')) setMode('summary');
  window.setTimeout(()=>scrollIntoPane(a.el, q('#summary-pane'), true), 60);
}
const searchIndex = blocks.map(b => ({b, rank: b.section_kind==='summary_note' ? 0 : 1, hay: (b.text || '').toLowerCase()}))
  .concat(asides.map((b, i) => ({b, asideIdx: i, rank: 0, hay: b.text.toLowerCase()})))
  .concat(slideBlocks.map((s, i) => ({slide: s, slideIdx: i, rank: 2, hay: (s.text || '').toLowerCase()})))
  .sort((a,b)=>a.rank-b.rank);
const SEARCH_GROUPS=['筆記','逐字稿','投影片'], SEARCH_CAP=40;
function escHtml(s){ return String(s).replace(/[&<>"]/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
function snippet(text, terms){
  const t = text || '';
  let idx = -1;
  for(const term of terms){ const p = t.toLowerCase().indexOf(term); if(p>=0 && (idx<0 || p<idx)) idx=p; }
  let start = Math.max(0, idx - 24);
  let frag = (start>0?'…':'') + t.slice(start, start + 90) + (start+90 < t.length ? '…' : '');
  // Match on the RAW text, escape each piece afterwards: highlighting the escaped
  // string let a term like "amp" or "mark" match inside the markup we had just added.
  const alts = terms.filter(Boolean).map(x=>x.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'));
  if(!alts.length) return escHtml(frag);
  const re = new RegExp('(' + alts.join('|') + ')', 'ig');
  return frag.split(re).map((part,i)=> i%2 ? '<mark>'+escHtml(part)+'</mark>' : escHtml(part)).join('');
}
function runSearch(qstr){
  const panel = q('#search-results'); if(!panel) return;
  const terms = (qstr||'').trim().toLowerCase().split(/\s+/).filter(Boolean);
  if(!terms.length){ panel.innerHTML=''; panel.classList.remove('open'); return; }
  const hits = searchIndex.filter(item=>terms.every(t=>item.hay.includes(t)));
  panel.classList.add('open');
  if(!hits.length){ panel.innerHTML='<div class="sr-empty">找不到「'+escHtml(qstr.trim())+'」。換個說法，或改用英文試試。</div>'; return; }
  panel.innerHTML = SEARCH_GROUPS.map((name,rank)=>{
    const all=hits.filter(h=>h.rank===rank); if(!all.length) return '';
    return '<div class="sr-count">'+name+' '+all.length+' 處'+(all.length>SEARCH_CAP ? '，先列 '+SEARCH_CAP+' 處' : '')+'</div>'
      + all.slice(0,SEARCH_CAP).map(item=>{
        const x=item.slide||item.b, seg=item.b && segmentById(item.b.segment_id);
        return '<button class="sr-item" type="button" '+(item.slide ? 'data-slide="'+item.slideIdx+'"' : item.asideIdx!==undefined ? 'data-aside="'+item.asideIdx+'"' : 'data-block="'+escHtml(String(x.block_id))+'"')+'>'
          + '<span class="sr-text">'+snippet(x.text, terms)+'</span>'
          + '<span class="sr-seg">'+(seg && !singleSeg ? escHtml(segName(seg)+(seg.is_overview ? '' : '　'+seg.title)) : '')+'</span>'
          + '<span class="sr-ts">'+fmt(x.start_sec)+'</span></button>'; }).join('');
  }).join('');
  panel.scrollTop=0;
}
function openSearch(){ closeSheets(); if(isNarrow()) document.body.classList.add('search-open'); q('#search-input').focus(); }
function closeSearch(){ q('#search-results').classList.remove('open'); document.body.classList.remove('search-open'); }
function jumpToBlock(blockId){
  const b = blocks.find(x=>String(x.block_id)===String(blockId)); if(!b) return;
  // make sure the pane holding this block is visible
  if(!document.body.classList.contains('mode-split')) setMode(b.section_kind==='summary_note' ? 'summary' : 'replay');
  openSegment(b.segment_id, true, Number(b.start_sec)||0, b.media_file);
  window.setTimeout(()=>{ for(const paneSel of ['#summary-pane','#replay-pane']) scrollBlockInsidePane(b, paneSel, true); }, 60);
}
/* Cue player to (file, t) and land on the owning segment's notes. Shared by slide
   search hits and ?f=&t= deep links. When no note block covers that instant
   (slide shown during an untimestamped stretch), just cue the video. */
function seekTo(file, t, autoplay){
  const cands = matchingBlocks(file, t);
  const seg = segmentAt(file, t) || segmentById((cands.find(x=>x.section_kind==='summary_note') || cands[0] || {}).segment_id)
    || segments.find(s=>segFiles(s).includes(file));
  following=true;
  if(seg && (seg.segment_id!==activeSegmentId || currentView==='home')) showSegment(seg.segment_id, true);
  setVideo(file, t, autoplay);
  // a link to the second of a screenshot lands on the screenshot, any other on its note
  const pic=!blocks.some(b=>b.section_kind==='summary_note' && b.media_file===file && Number(b.start_sec)===Math.floor(t))
    && qa('.note-panel.active a.shot',q('#summary-pane')).find(a=>a.dataset.file===file && Math.abs(a.dataset.t-t)<=1);
  shownBlocks=''; activateForTime(file, t, !pic, true); savePlace(file,t);
  if(pic) scrollIntoPane(pic,q('#summary-pane'));
}
function jumpToSlide(i){
  const s = slideBlocks[i]; if(!s) return;
  closeSearch();
  if(currentView==='home') pushPlace(s.media_file, Number(s.start_sec)||0, s.media_file);
  seekTo(s.media_file, Number(s.start_sec)||0, true);
}
/* ---- 9d. deep links (?f=<media file>&t=<sec>) + copy-link button ----
   Works on file:// too (query survives). No autoplay: browsers block
   sound-on autoplay, and a shared link should land quietly on the spot. */
function applyDeepLink(){
  let params;
  try{ params = new URLSearchParams(location.search); }catch(e){ return false; }
  const hash=/^#t=(\d+)$/.exec(location.hash);        // the one-recording form, also what every pill links to
  const t = hash ? Number(hash[1]) : parseFloat(params.get('t'));
  if(isNaN(t) || t < 0) return false;
  let file = params.get('f') || '';
  const known = new Set((TIMELINE.media_parts||[]).map(p=>p.file));
  if(file && !known.has(file)){
    // tolerate an encoded/renamed link: match by basename before giving up
    const hit = [...known].find(k=>k.toLowerCase()===file.toLowerCase());
    if(hit) file = hit; else file = '';
  }
  if(!file) file = segments[0] ? segments[0].media_file : '';
  if(!file) return false;
  seekTo(file, t, false);
  return true;
}
function copyCurrentLink(){
  const file = player.file || (segments[0] && segments[0].media_file) || '';
  if(!file) return;
  const t = Math.floor(player.time || 0);
  const url = location.href.split('#')[0].split('?')[0] + placeUrl(file,t);
  const ask = ()=>window.prompt('複製這個連結：', url);
  closeSheets();
  if(navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(url).then(()=>toast('已複製 '+fmt(t)+' 的連結'), ask);
  else ask();
}

/* ---- 10. event bindings + init ---- */
const ACTIONS={
  '#scrim':()=>closeSheets(),
  '[data-close-sheet]':el=>{ if(el.closest('#segment-drawer')) toggleList(false); setMore(false); },
  '#more-toggle':()=>{ const on=!document.body.classList.contains('more-open'); closeSheets(); setMore(on); },
  '[data-toggle-drawer]':()=>toggleList(document.body.classList.contains('drawer-closed')),
  '#font-dec':()=>applyFontScale(fontScale-0.1),
  '#font-inc':()=>applyFontScale(fontScale+0.1),
  '[data-theme-set]':el=>setTheme(el.dataset.themeSet),
  '#toggle-scroll':()=>setAutoScroll(!autoScroll),
  '#split-toggle':()=>{ narrowLeftSplit=false; setMode(document.body.classList.contains('mode-split') ? 'summary' : 'split'); showCurrentLine(); },
  '[data-toggle-float]':()=>{ setVideoFloating(!document.body.classList.contains('video-floating'), true); setMore(false); },
  '#copy-link':()=>copyCurrentLink(),
  '#search-toggle':()=>openSearch(),
  '#search-cancel':()=>{ q('#search-input').value=''; runSearch(''); closeSearch(); },
  '.sr-item':el=>{ useHint(); if(el.dataset.slide!==undefined) jumpToSlide(Number(el.dataset.slide)); else if(el.dataset.aside!==undefined) jumpToAside(Number(el.dataset.aside)); else jumpToBlock(el.dataset.block); },
  '#follow-pill':()=>backToSpeech(),
  '#player-poster':()=>startHere(),
  '#play-main':()=>startHere(),
  '#play-toggle':()=>player.toggle(),
  '#rewind':()=>nudge(-5),
  '#caption-toggle':()=>{ const i=CAPTION_MODES.findIndex(x=>x[0]===captionMode); setCaptionMode(CAPTION_MODES[(i+1)%CAPTION_MODES.length][0]); },
  '[data-toggle-min]':()=>setVideoMin(!document.body.classList.contains('video-min')),
  '[data-seg-step]':el=>step(Number(el.dataset.segStep)),
  '[data-go-home]':()=>goHome(),
  '[data-watch]':()=>{ const a=lastPlace(); if(a) openSegment(a.s,true,a.t,a.f); else openSegment((talks[0]||segments[0]).segment_id,true); },
  '#home-restart':()=>openSegment(talks[0].segment_id,true),
  '[data-home-tab]':el=>setHomeTab(el.dataset.homeTab),
  '[data-mode]':el=>{ narrowLeftSplit=false; setMode(el.dataset.mode); showCurrentLine(); },
  '.fig-card':el=>{
    useHint();
    if(el.dataset.t===undefined) openSegment(el.dataset.segmentId); else openSegment(el.dataset.segmentId,true,Number(el.dataset.t),el.dataset.file);
    setMode(document.body.classList.contains('mode-split') ? 'split' : 'summary');
    window.setTimeout(()=>{ const img=qa('.note-panel.active img.fig',q('#summary-pane')).find(i=>i.getAttribute('src')===el.dataset.src); if(img) scrollIntoPane(img,q('#summary-pane'),true); },60);
  },
  '.segment-card, .home-card, .seg-map-bars button':el=>openSegment(el.dataset.segmentId),
  'a.nav':el=>{ const m=/^(s\d+)-(l[23])$/.exec(el.dataset.nav||''); if(m && segmentById(m[1])){ openSegment(m[1]); setMode(m[2]==='l2' ? 'replay' : 'summary'); } },
};
function toggleList(open){
  setMore(false); setDrawer(open);
  if(!drawerOverlays()){ try{ localStorage.setItem('l2n_list', open ? 'open' : 'closed'); }catch(e){} }
}
function startHere(){ if(isNarrow()) setVideoMin(false); player.play(); showPoster(player.time); }
function nudge(d){ const t=Math.max(0,player.time+d); setVideo(player.file,t,!player.paused); activateForTime(player.file,t,true,true); }
document.addEventListener('click', e=>{
  const ts=e.target.closest('a.ts, a.shot');
  if(ts){ e.preventDefault(); pressTime(ts, ts.closest('[data-sync-block]')||ts); return; }
  for(const sel in ACTIONS){ const el=e.target.closest(sel); if(el){ e.preventDefault(); ACTIONS[sel](el); return; } }
  // the whole note is the button, not only its time — unless words are being selected
  const note=e.target.closest('.tappable');
  if(note && !e.target.closest('a, button, summary, input') && !String(window.getSelection())){ pressTime(ownTime(note), note); return; }
  // click outside the search box closes the results dropdown
  if(!e.target.closest('.ph-search')) closeSearch();
});
function ownTime(li){ return qa('a.ts',li).find(a=>a.closest('[data-sync-block]')===li); }
(function bindSearch(){
  const inp=q('#search-input');
  let timer=null;
  inp.addEventListener('input', ()=>{ window.clearTimeout(timer); timer=window.setTimeout(()=>runSearch(inp.value), 120); });
  inp.addEventListener('keydown', e=>{
    if(e.key==='Escape'){ inp.value=''; closeSearch(); inp.blur(); }
    else if(e.key==='Enter' && !e.isComposing){ runSearch(inp.value); const first=q('#search-results .sr-item'); if(first){ e.preventDefault(); inp.blur(); first.click(); } }
  });
  inp.addEventListener('focus', ()=>{ setMore(false); if(isNarrow()) document.body.classList.add('search-open'); if(inp.value.trim()) runSearch(inp.value); });
})();
// keyboard: / search · space play/pause · left/right 5 s · n/p next/previous note
function stepNote(dir){
  const pane = document.body.classList.contains('mode-replay') ? '#replay-pane' : '#summary-pane';
  const items = qa('.note-panel.active a.ts, .note-panel.active a.shot', q(pane)).sort((a,b)=>a.dataset.t-b.dataset.t);
  const t = player.time;
  const next = dir>0 ? items.find(a=>Number(a.dataset.t)>t+1) : items.reverse().find(a=>Number(a.dataset.t)<t-1.5);
  if(next) next.click();
}
document.addEventListener('keydown', e=>{
  if(e.ctrlKey || e.metaKey || e.altKey) return;
  const el=e.target, tag=el.tagName||'';
  if(el.closest && el.closest('.ph-search') && (e.key==='ArrowDown' || e.key==='ArrowUp')){
    const all=[q('#search-input'), ...qa('#search-results .sr-item')], i=all.indexOf(el);
    const to=all[i+(e.key==='ArrowDown'?1:-1)]; if(to){ e.preventDefault(); to.focus(); } return;
  }
  if(e.key==='Escape'){
    const back = document.body.classList.contains('more-open') ? '#more-toggle' : (drawerOverlays() && !document.body.classList.contains('drawer-closed') ? '#drawer-toggle' : '');
    closeSearch(); closeSheets(); if(back) q(back).focus(); return;
  }
  if(/^(INPUT|TEXTAREA|SELECT|VIDEO)$/.test(tag)) return;
  if(e.key==='/'){ e.preventDefault(); openSearch(); return; }
  if(currentView==='home' || !player.file) return;
  if(e.key===' ' && !/^(BUTTON|A)$/.test(tag)){ e.preventDefault(); if(!player.started) startHere(); else player.toggle(); }
  else if(e.key==='ArrowLeft' || e.key==='ArrowRight'){ e.preventDefault(); nudge(e.key==='ArrowLeft'?-5:5); }
  else if(e.key==='n' || e.key==='p'){ stepNote(e.key==='n'?1:-1); }
});
window.addEventListener('hashchange', applyDeepLink);
/* theme: follows the system until a colour is chosen */
function setTheme(t){
  if(t==='dark'||t==='light') document.documentElement.dataset.theme=t; else delete document.documentElement.dataset.theme;
  try{ if(t==='auto') localStorage.removeItem('l2n_theme'); else localStorage.setItem('l2n_theme',t); }catch(e){}
  qa('[data-theme-set]').forEach(b=>b.setAttribute('aria-pressed', String(b.dataset.themeSet===t)));
}
(function(){ let t='auto'; try{ const s=localStorage.getItem('l2n_theme'); if(s==='dark'||s==='light') t=s; }catch(e){} setTheme(t); })();

(function wireVideo(){
  const v=q('#player');
  v.addEventListener('timeupdate',()=>{ if(!v.paused) emit('time'); });
  for(const n of ['play','pause','ended']) v.addEventListener(n,()=>emit(n));
})();
function showPlaying(on){ document.body.classList.toggle('playing',on); q('#play-toggle-label').textContent=on?'暫停':'播放'; updateFollowPill(); }
let savedAt=0;
player.on('time',()=>{
  if(!player.file) return;
  activateForTime(player.file, player.time, true);
  if(performance.now()-savedAt>3000 && following){ savedAt=performance.now(); savePlace(player.file, player.time); }
});
player.on('play',()=>{ player.begin(); q('#player-poster').hidden=true; showPlaying(true); });
player.on('pause',()=>{ showPlaying(false); if(following) savePlace(player.file, player.time); });
player.on('ended',()=>{ showPlaying(false); playNextClip(); });
if(captions.length){ q('#caption-toggle').hidden=false; setCaptionMode(captionMode); }
try{ q('#hint').hidden = localStorage.getItem('l2n_hint')==='used'; }catch(e){}
qa('[data-sync-block]').forEach(li=>{ if(ownTime(li)) li.classList.add('tappable'); });
if(!(TIMELINE.media_parts||[]).length) document.body.classList.add('no-media');
for(const s of (talks.length<=40 ? talks : [])){
  const b=document.createElement('button'); b.type='button'; b.dataset.segmentId=s.segment_id;
  b.title=(talks.indexOf(s)+1)+' '+s.title; b.setAttribute('aria-label',segName(s)+'：'+s.title); q('#seg-map-bars').appendChild(b);
}

applyFontScale(fontScale);
installResizers();
installFloat();
lastTier = currentTier();
applyTier(lastTier);
buildFigures();
refreshProgress();
// #14: a single-segment lecture has nothing to overview → skip the cover, go straight in
if(singleSeg){ document.body.classList.add('no-home'); if(segments[0]) showSegment(segments[0].segment_id, true); }
else showHome();
// a ?f=&t= deep link wins over the default first-segment cue
if(!applyDeepLink() && segments[0]){ const s0=singleSeg ? segments[0] : (talks[0]||segments[0]); if(s0.media_file) setVideo(s0.media_file, segStart(s0), false); }

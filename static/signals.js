import {esc,sourceLink} from "./v3-views.js";

// Token boundaries prevent "port" matching "airport" or "US" matching "Russia".
const tokens=s=>String(s).normalize("NFKD").replace(/\p{M}/gu,"").toLowerCase()
  .replace(/[^\p{L}\p{N}]+/gu," ").trim();
const sixHours=6*60*60*1000;
function timeLabel(value){
  const t=Date.parse(value);
  return Number.isFinite(t)?new Date(t).toISOString().slice(0,16).replace("T"," ")+" UTC":"Time unknown";
}

export function rankNews(rows,terms,read,only=false,now=Date.now()) {
  const words=terms.split(",").map(tokens).filter(Boolean);
  return rows.map(r=>{
    const fields=[r.title,r.country||"",r.topic||""].map(x=>" "+tokens(x)+" ");
    const match=words.some(w=>fields.some(t=>t.includes(" "+w+" ")));
    const age=now-Date.parse(r.seen_at);
    return {...r,match,unread:!read.has(r.id),stale:!(age>=0&&age<sixHours)};
  }).filter(r=>!only||r.match).sort((a,b)=>a.stale-b.stale||b.unread-a.unread||b.match-a.match||
    Date.parse(b.seen_at)-Date.parse(a.seen_at)||Date.parse(b.available_at)-Date.parse(a.available_at));
}

// Compare IDs instead of RSS retrieval timestamps, which change on every poll.
export function triage(ranked,baseline,only=false){
  const all=only?ranked.filter(r=>r.match):ranked;
  return {all,unread:all.filter(r=>r.unread),delta:baseline?all.filter(r=>!baseline.has(r.id)):[],
    recent:all.filter(r=>!r.stale)};
}

export function relatedReports(row,rows){
  const words=r=>new Set(r.title.toLowerCase().match(/[a-z]{4,}/g)||[]);
  const keys=words(row);
  return rows.filter(r=>{
    if(row.source===r.source || Math.abs(Date.parse(row.seen_at)-Date.parse(r.seen_at))>86400000)return false;
    const other=words(r);
    const common=[...other].filter(w=>keys.has(w)).length;
    return common>=4 && common>=Math.max(keys.size,other.size)*0.55;
  }).slice(0,4);
}

export function setupNews({onReports,csrf,localSetting,setSetting,select}) {
  const $=id=>document.getElementById(id), panel=$("inbox"), terms=$("watch-words");
  let times={};
  try{times=JSON.parse(localSetting("review-times","{}"))||{}}catch{}
  const reviewTime=row=>{
    if(!times[row.id])times[row.id]=Date.now();
    times=Object.fromEntries(Object.entries(times).slice(-1000));
    setSetting("review-times",JSON.stringify(times));
  };
  const timing=row=>{
    const start=Date.parse(row.seen_at),arrival=Date.parse(row.available_at);
    const elapsed=ms=>Number.isFinite(ms)&&ms>=0?Math.round(ms/1000)+" s":"Unknown";
    return (row.provider?"Publication":"Index")+" to cache · "+elapsed(arrival-start)+" · Cache to first marked read · "+(times[row.id]?elapsed(times[row.id]-arrival):"Unrecorded");
  };
  const seen=new Set(localSetting("read-news","").split(",").filter(Boolean));
  let rows=[], events=[], past=false, pending=false, shown=[], lastAttempt=0;
  terms.value=localSetting("watch","");
  const start=localSetting("news-baseline","");
  let baseline=start?new Set(start.split(",")):null;
  let reviewed=localSetting("news-reviewed",""),queue="all",limit=30,offline=false,temporary=false;
  const queueNames={all:"All",unread:"Unread",delta:"Since review",recent:"Last 6h"};
  const desk=document.createElement("div");
  desk.id="news-queues";
  desk.innerHTML=`<div class="news-segments" role="group" aria-label="Filter collected reports">
    ${Object.entries(queueNames).map(([key,name])=>`<button type="button" data-queue="${key}"><strong></strong>${name}</button>`).join("")}</div>
    <div class="review-line"><span id="news-checkpoint"></span>
    <button class="action small" id="news-checkpoint-set" title="Compare later arrivals against the entire cache. Read status stays unchanged."></button></div>`;
  $("news-controls").append(desk);
  $("news-checkpoint-set").onclick=()=>{
    if(!rows.length||pending||offline)return;
    baseline=new Set(rows.map(r=>r.id));
    reviewed=new Date().toISOString();
    setSetting("news-baseline",[...baseline].join(","));
    setSetting("news-reviewed",reviewed);
    if(queue==="delta")queue="all";
    render();
  };
  desk.addEventListener("click",e=>{
    const item=e.target.closest("[data-queue]");
    if(item){queue=item.dataset.queue;limit=30;render()}
  });
  function render(){
    const ranked=rankNews(rows,terms.value,seen).filter(r=>Date.now()-Date.parse(r.seen_at)<=604800000&&Date.parse(r.seen_at)<=Date.now());
    const unread=ranked.filter(r=>r.unread);
    const lead=ranked[0];
    const watches=unread.filter(r=>r.match&&!r.stale).length;
    $("wire").dataset.watch=String(watches>0);
    $("wire-label").textContent=lead ? (offline?"Offline":lead.stale?"Older":watches?"Watch":"News")+" · unverified" : "News desk";
    $("wire-title").textContent=lead ? lead.title+" · "+lead.source+" · "+timeLabel(lead.seen_at) : offline?"Global sources unavailable · Check status":"Check public reports and manage watches";
    const count=watches?watches+" watch · "+unread.length+" unread":unread.length?unread.length+" unread":lead?"Reviewed":"";
    if($("wire-count").textContent!==count)$("wire-count").textContent=count;
    $("news-controls").hidden=past;
    $("current-news").setAttribute("aria-pressed",String(!past));
    $("past-news").setAttribute("aria-pressed",String(past));
    if(!panel.open) return;
    const box=$("dispatches");
    if(past){
      box.innerHTML=events.map(r=>`<article><small>Replay · ${esc(r.domain)}</small><h3>${esc(r.name)}</h3>
        <p>Available ${esc(r.available_at)}</p><button class="action small" data-inspect="${esc(r.id)}">Inspect evidence →</button></article>`).join("")||"<p>No public reports in the selected scope.</p>";
      return;
    }
    const opened=new Set([...box.querySelectorAll("details[open]")].map(d=>d.dataset.trace));
    $("matches-only").disabled=!tokens(terms.value);
    const groups=triage(ranked,baseline,!$("matches-only").disabled&&$("matches-only").checked);
    for(const button of desk.querySelectorAll("[data-queue]")){
      const key=button.dataset.queue;
      button.disabled=key==="delta"&&!baseline;
      button.setAttribute("aria-pressed",String(key===queue));
      button.querySelector("strong").textContent=button.disabled?"—":groups[key].length;
    }
    $("news-checkpoint").textContent=baseline?"Full cache baseline · "+timeLabel(reviewed):"Set a baseline to spot new arrivals after refresh.";
    $("news-checkpoint-set").textContent=baseline?"Update baseline":"Set baseline";
    $("news-checkpoint-set").disabled=!rows.length||pending||offline;
    const filtered=groups[queue];
    shown=filtered.slice(0,limit);
    $("news-read").disabled=!shown.some(r=>r.unread);
    box.innerHTML=shown.map(r=>`<article class="${r.unread?"unread":""}">
      <small>${r.unread?'<span class="flag">Unread</span>':""}${r.match?"Watch · ":""}${r.stale?"Older or undated · ":""}${esc(r.topic)} · Unverified</small>
      <h3>${sourceLink(r.url,r.title)||esc(r.title)}</h3>
      <p>${esc(r.source)} · ${r.provider?"published":"indexed"} ${timeLabel(r.seen_at)}</p>
      <details data-trace="${esc(r.id)}"><summary>Trace source and compare coverage</summary>
      <p>Publisher → ${esc(r.provider||"GDELT index")} → ATLAST cache at ${esc(r.available_at)}. Index time is separate from event time.</p>
      <p>${timing(r)}</p>
      <p>Headline tags · ${esc(r.country)} / ${esc(r.topic)}. Tags describe mentions only. Check the original and an independent source before relying on this claim.</p><div class="coverage"></div></details>
      <button class="action small" data-seen="${esc(r.id)}">${r.unread?"Mark read":"Mark unread"}</button></article>`).join("")||
      (rows.length?"<p>No reports in this view. Choose All or clear Matches only to widen the results.</p>":"<p>No cached headlines. Check news sources for recent reporting or explore replay evidence.</p>");
    if(opened.size)for(const details of box.querySelectorAll("details")){
      if(opened.has(details.dataset.trace))details.open=true;
    }
    if(filtered.length>shown.length){
      const more=document.createElement("button");
      more.className="action";more.textContent="Show more · "+(filtered.length-shown.length)+" remaining";
      more.onclick=()=>{limit+=30;render();box.querySelectorAll("[data-seen]")[limit-30]?.focus()};
      box.append(more);
    }
  }
  let task;
  function load(refresh){
    if(pending)return task.then(()=>refresh&&Date.now()-lastAttempt>=300000?load(true):undefined);
    return task=pull(refresh);
  }
  async function pull(refresh){
    if(pending)return;
    pending=true;
    if(refresh)lastAttempt=Date.now();
    $("news-checkpoint-set").disabled=true;
    $("news-refresh").disabled=true;
    $("news-status").textContent=refresh?"Checking GDELT and RSS fallback…":"Reading local archive…";
    try{
      const response=await fetch(refresh?"/api/news/refresh":"/api/news",refresh?{method:"POST",body:new URLSearchParams({csrf})}:{});
      if(!response.ok)throw Error();
      const data=await response.json();
      if(!Array.isArray(data.rows))throw Error();
      offline=data.status==="unavailable";
      if(!offline||data.rows.length)rows=data.rows;
      $("news-status").textContent=data.status==="unavailable"?"Global refresh unavailable. Saved and country reports remain searchable.":data.status==="busy"?"Another check is in progress.":data.checked?"Last successful check · "+timeLabel(data.checked):"Offline cache · checks are opt-in.";
    }catch{offline=true;$("news-status").textContent="Could not reach the local news service."}
    finally{pending=false;$("news-refresh").disabled=false;render();onReports?.(rows,$("news-status").textContent)}
  }
  panel.addEventListener("country-news",e=>{
    const previous=[terms.value,$("matches-only").checked];
    temporary=true;queue="all";limit=30;terms.value=e.detail;
    $("matches-only").checked=true;
    past=false;
    panel.addEventListener("close",()=>{
      temporary=false;terms.value=previous[0];
      $("matches-only").checked=previous[1];
      render();
    },{once:true});
    panel.showModal();panel.scrollTop=0;
    render();
  });
  $("wire").onclick=()=>{past=false;queue="all";limit=30;panel.showModal();panel.scrollTop=0;render()};
  $("news-close").onclick=()=>panel.close();
  $("current-news").onclick=()=>{past=false;render()};
  $("past-news").onclick=()=>{past=true;render()};
  $("news-refresh").onclick=()=>load(true);
  terms.oninput=()=>{if(!temporary)setSetting("watch",terms.value);limit=30;render()};
  $("matches-only").checked=localSetting("watch-only","0")==="1"&&!!terms.value;
  $("matches-only").onchange=()=>{
    if(!temporary)setSetting("watch-only",$("matches-only").checked?"1":"0");
    limit=30;render();
  };
  function save(){setSetting("read-news",[...seen].slice(-1000).join(","));render()}
  $("news-read").onclick=()=>{shown.forEach(r=>{if(!seen.has(r.id))reviewTime(r);seen.add(r.id)});save()};
  $("dispatches").addEventListener("toggle",e=>{
    if(!e.target.open || !e.target.dataset.trace)return;
    const row=rows.find(r=>r.id===e.target.dataset.trace);
    if(!row)return;
    const related=relatedReports(row,rows);
    e.target.querySelector(".coverage").innerHTML=related.length ?
      "<p>Similar wording within 24 hours · independence unknown</p>"+related.map(r=>`<p>${esc(r.source)} · ${sourceLink(r.url,r.title)}</p>`).join("") :
      "<p>No closely worded headline from another domain in this cache.</p>";
  },true);
  $("dispatches").onclick=e=>{
    const button=e.target.closest("button");
    if(!button)return;
    const {inspect,seen:id}=button.dataset;
    if(inspect){panel.close();select(inspect)}
    if(id){
      const index=shown.findIndex(r=>r.id===id);
      if(!seen.has(id))reviewTime({id});
      seen.has(id)?seen.delete(id):seen.add(id);save();
      const next=$("dispatches").querySelectorAll("[data-seen]");
      (next[Math.min(index,next.length-1)]||desk.querySelector("[aria-pressed=true]"))?.focus();
    }
  };
  function poll(){
    if(!document.hidden&&!panel.open&&rows.length)render();
    if($("news-auto").checked&&!document.hidden&&Date.now()-lastAttempt>=300000)load(true);
  }
  $("news-auto").onchange=poll;
  setInterval(poll,60000);
  document.addEventListener("visibilitychange",poll);
  load(false);
  const sync=snapshot=>{
    events=(snapshot?.events||[]).filter(r=>r.classification==="public").sort((a,b)=>Date.parse(b.available_at)-Date.parse(a.available_at));
    render();
  };
  sync.refresh=()=>load(true);sync.read=()=>load(false);return sync;
}

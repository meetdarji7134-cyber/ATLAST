import {within,silhouette} from "./country.js";
const icons = {
  menu:"M4 6h16M4 12h16M4 18h16", globe:"M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M3 12h18M12 3c-4 4-4 14 0 18 4-4 4-14 0-18",
  feed:"M4 5h16M4 12h16M4 19h16M7 8v1M7 15v1M7 22v1", pin:"M20 10c0 6-8 11-8 11S4 16 4 10a8 8 0 1 1 16 0Z M15 10a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
  boxes:"M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z", graph:"M4 5h4v4H4zM16 4h4v4h-4zM16 16h4v4h-4zM8 7h4m0 0v11h4m-4-11 4-1",
  ask:"M4 4h16v12H9l-5 4zM8 9h8M8 12h5", lab:"M9 3h6m-5 0v7l-6 8a2 2 0 0 0 2 3h12a2 2 0 0 0 2-3l-6-8V3M8 15h8",
  decision:"M5 4h14v16H5zM8 12l2 2 5-5M9 4V2h6v2", sources:"M4 7c0-4 16-4 16 0s-16 4-16 0zm0 0v10c0 4 16 4 16 0V7M4 12c0 4 16 4 16 0",
  settings:"M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8M10 3h4l.8 2.5 2.2 1 2.4-.7 2 3.5-1.6 1.7v2l1.6 1.7-2 3.5-2.4-.7-2.2 1L14 21h-4l-.8-2.5-2.2-1-2.4.7-2-3.5L4 13v-2L2.6 9.3l2-3.5 2.4.7 2.2-1z",
  search:"M3 10a7 7 0 1 0 14 0 7 7 0 0 0-14 0m12 5 5 5", close:"m6 6 12 12M18 6 6 18", chevron:"m9 6 6 6-6 6",
  fly:"m3 11 17-6-6 17-3-8-8-3zM11 14l4-4", next:"M6 5l9 7-9 7zM18 5v14", prev:"m18 5-9 7 9 7zM6 5v14",
  play:"m8 5 12 7-12 7z", pause:"M9 5v14m6-14v14", layers:"m12 4 9 5-9 5-9-5zM3 13l9 5 9-5M3 17l9 5 9-5",
  theme:"M12 4v-2m0 20v-2M4 12H2m20 0h-2M6 6 4 4m16 16-2-2M6 18l-2 2M20 4l-2 2M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10",
  timeline:"M3 5h18M3 19h18M6 8v8M12 7v10m6-9v8", external:"M13 4h7v7m0-7-9 9m7 0v6H5V6h6",
  panel:"M3 5h18v14H3zM14 5v14", arrow:"M4 12h15m-6-6 6 6-6 6", check:"m5 12 4 4L19 6",
  activity:"M3 13h4l3-8 4 14 3-6h4", clock:"M3 12a9 9 0 1 0 18 0 9 9 0 0 0-18 0m9-5v6l4 2",
};
export const icon = (name) => `<svg class="ico" aria-hidden="true" viewBox="0 0 24 24"><path d="${icons[name] || icons.activity}"/></svg>`;

export const routes = {
  globe:["Global overview","globe","Intelligence"], feed:["Intelligence feed","feed","Intelligence"],
  locations:["Locations","pin","Intelligence"], entities:["Entity explorer","boxes","Intelligence"],
  graph:["Relationship graph","graph","Intelligence"], investigate:["Investigations","ask","Analysis"],
  scenario:["Scenario lab","lab","Analysis"], decisions:["Decision center","decision","Analysis"],
  sources:["Data sources","sources","Operations"], settings:["Settings","settings","Operations"],
};
export const regionLabels = { americas:"Americas", europe:"Europe", "africa-middle-east":"Africa & Middle East", "asia-pacific":"Asia & Pacific" };
export const domainLabels = {
  "natural-hazards":"Natural hazards", maritime:"Maritime", energy:"Energy", trade:"Economics & trade",
  humanitarian:"Humanitarian", "civilian-relief-logistics":"Civilian relief", enterprise:"Enterprise",
  environment:"Environment", transportation:"Transportation", manufacturing:"Manufacturing",
};
export const esc = (value) => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
export const pretty = (value) => String(value ?? "").replace(/[_-]/g," ").replace(/^./, c => c.toUpperCase());
export const domain = id => domainLabels[id] || pretty(id);
export const day = value => String(value ?? "").slice(0,10);
export const clock = value => value ? `${day(value)} ${String(value).slice(11,16)} UTC` : "Unavailable";
export const time = value => `<time datetime="${esc(value)}">${esc(clock(value))}</time>`;
export const number = value => typeof value === "number" ? new Intl.NumberFormat("en-US",{maximumFractionDigits:2}).format(value) : esc(value);
export const options = (rows,value) => rows.map(([id,label]) =>
  `<option value="${esc(id)}"${id === value ? " selected" : ""}>${esc(label)}</option>`).join("");
export const pill = (value,label=pretty(value)) => `<span class="status-chip ${esc(value)}">${esc(label)}</span>`;
export const empty = text => `<p class="empty">${esc(text)}</p>`;
export const scopeTag = row => row?.classification === "synthetic" ? pill("synthetic","Synthetic exercise") :
  row?.verification === "unverified" ? pill("stale","Unverified") : pill("public","Public evidence");
export const viewButton = (view,label,name,extra="") => `<button type="button" data-view="${view}" class="action ${extra}">${name ? icon(name) : ""}${esc(label)}</button>`;
export const action = (kind,id,label,name,extra="") =>
  `<button type="button" class="action ${extra}" data-${kind}="${esc(id)}">${name ? icon(name) : ""}${esc(label)}</button>`;
export function sourceLink(reference,label="Open source") {
  try {
    const url = new URL(reference);
    if (url.protocol === "https:" && !url.username && !url.password) {
      return `<a href="${esc(url.href)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`;
    }
  } catch {}
  return "";
}
const title = row => row?.title || row?.name || "";
const providerLabel = id => ({usgs:"USGS",eonet:"NASA EONET",noaa:"NOAA / NWS",sec:"SEC EDGAR","open-meteo":"Open-Meteo",ecb:"European Central Bank"})[id] || pretty(id);
export const providerKey = row => `${row.provider}/${row.scope || ""}`;
const providerScope = row => ({ecb:"EUR/USD",sec:(row.scope || "").replace(/^sec-/,"CIK "),"open-meteo":pretty(row.scope)})[row.provider] || "";
const classify = row => row.classification === "synthetic" ? "Exercise" : domain(row.domain);

export function mapContext(state) {
  if(state.boundary) return `<span class="metric">${icon("pin")}<strong>${esc(state.boundary.name)}</strong></span>`;
  const place = state.place;
  const event = state.snapshot?.events.find(item => item.id === state.event);
  if (place) return `<span class="metric">${icon("pin")}<strong>${esc(place.name)}</strong> ${esc(pretty(place.type))}</span>`;
  if (event) return `<span class="metric">${icon("pin")}<strong>${esc(event.name)}</strong></span>`;
  return state.region ? `<span class="metric">${icon("globe")}<strong>${esc(regionLabels[state.region])}</strong></span>` : "";
}

function inspectorHead(title) {
  return `<div class="inspector-heading"><h2>${esc(title)}</h2><button type="button" class="icon-button" data-action="inspect" aria-label="Collapse inspector" title="Collapse inspector">${icon("panel")}</button></div>`;
}
function eventRow(row, selected) {
  const category = classify(row);
  const color = row.classification === "synthetic" ? "warn" : "";
  return `<li><button type="button" data-event="${esc(row.id)}" class="item-button" aria-pressed="${selected === row.id}">
      <span class="signal-dot ${color}"></span><span><strong>${esc(row.name)}</strong><small>${esc(category)} · ${esc(day(row.available_at))}</small></span>
      <span class="row-end">${icon("chevron")}</span></button></li>`;
}
function singleEvent(row,snapshot) {
  const touches = snapshot.relationships.filter(edge => [edge.origin_id,edge.target_id].includes(row.id));
  const ids = new Set(touches.flatMap(edge => edge.evidence_ids));
  const evidence = snapshot.entities.filter(item => ids.has(item.id));
  const cited = evidence.find(r=>r.description && r.source_url && r.source_url===row.source_url && r.classification===row.classification);
  const models = row.attributes?.scenario_models || [];
  const evidenceList = evidence.length ? evidence.map(item => `<li>${sourceLink(item.source_url,item.name) ||
       action("entity",item.id,item.name,null,"small quiet")}</li>`).join("") : "<li>No additional linked evidence in this view.</li>";
  return inspectorHead("Event inspector") + `<div class="inspector-block">${scopeTag(row)}
    <h3 class="large-title">${esc(row.name)}</h3><p>${esc(row.description || cited?.description || [domain(row.domain),row.attributes?.region,row.attributes?.incident_date].filter(Boolean).join(" · "))}</p>
    ${(row.attributes?.measurements||[]).map(m=>`<div class="reading"><span>${esc(m.label)}</span><strong>${esc(m.comparator||"")} ${number(m.value)} ${esc(m.unit)}</strong><small>${esc(pretty(m.classification))}</small></div>`).join("")}
    <dl class="inspector-meta">${row.observed_at?`<dt>Observed</dt><dd>${time(row.observed_at)}</dd>`:""}<dt>Known at</dt><dd>${time(row.available_at)}</dd>
      <dt>Verification</dt><dd>${esc(pretty(row.verification))}</dd>
      ${row.confidence && row.confidence!=="unknown" ? `<dt>Confidence</dt><dd>${esc(pretty(row.confidence))}</dd>` : ""}
      <dt>Coordinates</dt><dd class="mono">${row.coordinates ? `Lat ${row.coordinates[1].toFixed(3)} · Lon ${row.coordinates[0].toFixed(3)}` : "Unavailable"}</dd></dl>
    <div class="actions">${viewButton("investigate","Ask ATLAST","ask","primary")}
    ${viewButton("graph","Trace links","graph")}${models.length ? viewButton("scenario","Compare options","lab") : ""}</div>
    </div>${touches.length?`<section class="inspector-block"><h3>Documented connections</h3><ul class="trace-chain">${touches.map(edge=>{
      const outgoing=edge.origin_id===row.id;
      const target=snapshot.entities.find(e=>e.id===(outgoing?edge.target_id:edge.origin_id));
      if(!target)return "";
      return `<li><small>${outgoing?"→":"←"} ${esc(edge.name)}</small>${action(target.kind==="event"?"event":"entity",target.id,target.name,null,"small quiet")}</li>`;
    }).join("")}</ul></section>`:""}
    <div class="inspector-block"><h3>Evidence</h3><p>${sourceLink(row.source_url) || "Local registry record"}</p>
      <ul class="citation-list">${evidenceList}</ul></div><div class="inspector-block"><h3>Uncertainty</h3>
      <p>${row.classification === "synthetic" ? "Exercise assumptions and modeled outcomes are synthetic." :
        "Geographic proximity is a screening signal. Operational impact requires supporting evidence."}</p></div>
      <div class="inspector-block">${action("action","clear-event","Return to all events","globe")}</div>`;
}
function placeInspector(state) {
  const place = state.place;
  const data = state.briefing;
  const sections = data?.sections || [];
  const count = sections.reduce((sum,s) => sum + (s.records?.length || 0),0);
  return inspectorHead("Location inspector") + `<div class="inspector-block">
    ${pill("public",pretty(place.type))}<h3 class="large-title">${esc(place.name)}</h3>
    <p class="mono">${place.coordinates?.map(item => item.toFixed(3)).join(", ") || ""}</p>
    ${data ? `<p>${count} evidence records at this cutoff</p>` :
      (state.locationError ? `<p class="error">${esc(state.locationError)}</p>${action("action","retry","Retry evidence request","activity","small")}` :
        '<p>Loading location evidence</p>')}
    <div class="actions">${viewButton("locations","Open briefing","pin","primary")}${viewButton("investigate","Ask ATLAST","ask")}</div>
    </div>${place.type === "country" ? `<div class="inspector-block"><h3>Cities</h3><div class="actions">${(place.cities||[]).map(city =>
    action("location",city.id,city.name,"pin","small quiet")).join("")}</div></div>` :
    `<div class="inspector-block"><h3>Country</h3>${action("location",place.country_id,state.country?.name || pretty(place.country_id),"globe","small quiet")}</div>`}
    <div class="inspector-block"><h3>Coverage</h3><p>Records retain their city, regional, country, or provider scope.</p></div>
    <div class="inspector-block">${action("action","clear-place","Return to world","globe")}</div>`;
}
export function inspector(state) {
  if((state.view==="feed"&&!state.replayFeed)||(state.view==="investigate"&&state.askNews)){
    const local=state.view==="investigate"&&state.reportCountry;
    const sample=local?(state.countrySample?.name===local.name?state.countrySample.rows:[]):(state.reports||[]);
    const rows=sample.filter(r=>Date.now()-Date.parse(r.seen_at)<86400000&&Date.parse(r.seen_at)<=Date.now());
    const counts=new Map();
    for(const r of rows)counts.set(r.topic,(counts.get(r.topic)||0)+1);
    return inspectorHead("Coverage · 24 hours")+`<section class="inspector-block"><h3>${esc(local?.name||"Collected reports")}</h3>
      <p>${rows.length} reports · ${new Set(rows.map(r=>r.source)).size} publisher labels</p>
      ${[...counts].sort((a,b)=>b[1]-a[1]).map(([topic,n])=>`<div class="domain-bar"><span>${esc(topic)}</span><meter max="${rows.length}" value="${n}"></meter><b>${n}</b></div>`).join("")}
      <p>Counts reflect captured headlines. Repeated coverage may share one source.</p>
      ${local?action("action","country-feed","View country reports","feed"):""}
      ${action("action","open-desk","News desk & watches","feed")}</section>`;
  }
  if(state.view==="globe" && state.boundary) {
    const b=state.boundary;
    const visible=(state.snapshot?.events||[]).filter(r=>within(b.rings,r.coordinates));
    return inspectorHead("Country overview")+`<section class="inspector-block">
      <h3 class="large-title">${esc(b.name)}</h3>${silhouette(b)}
      ${state.subregions?.length?`<label class="area-quick">Explore ${state.subregions.length} subdivisions<select id="area-quick"><option value="">Select a region…</option>${state.subregions.map((r,i)=>`<option value="${i}">${esc(r.name)}</option>`).join("")}</select></label>`:""}
      <div class="actions">${action("action","fit-boundary","Recenter","pin","small")}${action("action","clear-boundary","World view","globe","small")}</div>
      </section><section class="inspector-block"><h3>Replay markers · ${visible.length}</h3>
      ${visible.length?`<ul class="inspector-list">${visible.map(r=>eventRow(r,"")).join("")}</ul>`:
      "<p>No event markers within this boundary at the selected replay time. Coverage is incomplete.</p>"}</section>
      <section class="inspector-block"><h3>Country intelligence</h3>
      ${b.code==="CUB"?"<p>Separate case study outside replay · UN · 21 Dec 2026 · Fuel and power disruptions affected water and food distribution. Explore the response target in Intel.</p>":""}
      ${action("action","brief-country","Open analysis & news","feed","primary")}</section>
      <section class="inspector-block"><h3>Saved reporting</h3><p>Search the local headline cache for mentions of ${esc(b.name)}. Reports are separate from replay.</p>
      ${action("action","boundary-news","Find headlines","feed","primary")}</section>`;
  }
  if (state.view === "sources") {
    const source = state.sources.find(row => providerKey(row) === state.provider);
    if (!source) return inspectorHead("Source inspector") + `<div class="inspector-block"><h3>Provider health</h3>
      <p>Select a provider to inspect its cache status, timestamp and coverage.</p></div>`;
    return inspectorHead("Source inspector") + `<div class="inspector-block">${pill(source.state || "unknown")}
      <h3 class="large-title">${esc(providerLabel(source.provider))}</h3>
      ${providerScope(source) ? `<p>${esc(providerScope(source))}</p>` : ""}
      <dl class="inspector-meta"><dt>Access mode</dt><dd>${esc(pretty(source.mode || "cache"))}</dd>
        <dt>Coverage</dt><dd>${source.record_count || 0} cached records</dd>
        <dt>Checked</dt><dd>${source.checked_at ? time(source.checked_at) : "Unavailable"}</dd>
        <dt>Acquired</dt><dd>${source.received_at ? time(source.received_at) : "Unavailable"}</dd></dl>
      ${source.reason ? `<p>${esc(source.reason)}</p>` : ""}</div>`;
  }
  if (state.place && ["globe","locations","investigate"].includes(state.view)) return placeInspector(state);
  const snapshot = state.snapshot;
  if (!snapshot) return inspectorHead("Intelligence") + `<div class="inspector-block">${empty(state.loadError || "Loading the registry at this cutoff.")}
    ${state.loadError ? action("action","retry","Retry data request","activity","small") : ""}</div>`;
  const event = snapshot.events.find(row => row.id === state.event);
  if (event) return singleEvent(event,snapshot);
  if (state.entity) {
    const row = snapshot.entities.find(item => item.id === state.entity);
    if (row) return inspectorHead("Entity inspector") + `<div class="inspector-block">${scopeTag(row)}
      <h3 class="large-title">${esc(row.name)}</h3><p>${esc(row.description || pretty(row.kind))}</p>
      <p>Known at ${time(row.available_at)}</p><p>${sourceLink(row.source_url)}</p>
      <div class="actions">${viewButton("graph","Trace relationships","graph")}${viewButton("investigate","Ask ATLAST","ask")}</div>
      </div>`;
  }
  const countries = state.catalog?.countries || [];
  const focus = snapshot.events.filter(row => row.classification !== "synthetic")
    .concat(snapshot.events.filter(row => row.classification === "synthetic"));
  return inspectorHead("Registry · replay") +
    (countries.length ? `<div class="inspector-block"><h3>City briefings</h3><div class="actions">
     ${countries.map(place => action("location",place.id,place.name,"pin","small quiet")).join("")}</div></div>` : "") +
    `<ul class="inspector-list">${focus.map(row => eventRow(row,state.event)).join("") ||
      '<li class="inspector-block">No events at this cutoff and filter.</li>'}</ul>`;
}

export function newsAnswer(query,items,focus="",now=Date.now()){
  const normalize=v=>String(v||"").toLowerCase().normalize("NFKD").replace(/\p{M}/gu,"").replace(/[^\p{L}\p{N}]+/gu," ").trim();
  const skip=new Set("what whats s is in to at of by it do did does there the happening happened here today now how are was about news updates latest recent report reports tell me give show going on country from for any with this has have around current situation summarize brief top public headlines over last hours changed major world global".split(" "));
  const words=[...new Set(normalize(query).split(" ").filter(k=>k.length>1&&!skip.has(k)))];
  const duration=query.match(/\b(\d{1,3})\s*(?:h|hrs?|hours?)\b/i);
  const window=duration?Math.max(1,Math.min(168,Number(duration[1]))):/today/i.test(query)?24:168;
  if(duration)words.splice(0,words.length,...words.filter(w=>!duration[0].toLowerCase().includes(w)));
  const seen=new Set();
  const rows=items.map(r=>{
    const text=" "+normalize([r.title,r.country,r.topic].join(" "))+" ";
    const age=(now-Date.parse(r.seen_at))/3600000;
    return {r,age,score:words.filter(w=>text.includes(" "+w+" ")).length};
  }).filter(o=>o.age>=0&&o.age<=window&&(!words.length||o.score>0))
    .sort((a,b)=>b.score-a.score||a.age-b.age).filter(({r})=>{
      const key=normalize(r.title);if(seen.has(key))return false;seen.add(key);return true;
    }).slice(0,6).map(o=>o.r);
  if(!rows.length)return {status:"abstained",answer:"No recent matching headlines in this sample. Try a place name or refresh the feed. Missing coverage cannot establish that nothing happened."};
  const sources=new Set(rows.map(r=>r.source)).size;
  const topics=new Map();
  for(const r of rows)topics.set(r.topic||"General",(topics.get(r.topic||"General")||0)+1);
  return {status:"reported",answer:(focus?focus+" · ":"")+rows.length+" matching headlines across "+sources+" publisher labels in the last "+window+" hours. "+[...topics].map(([key,n])=>key+" ("+n+")").join(", ")+". These are headline matches, not verified events.",
    claims:rows.map(r=>({kind:r.source||"Report",text:r.title})),citations:rows.map(r=>({...r,available_at:r.seen_at})),
    next_investigation:"Review the source links below. Similar reports may share one origin. Check dated primary evidence before drawing conclusions."};
}
export function coverageStats(rows, now=Date.now()){
  const day=86400000, bins=Array(7).fill(0), sources=new Map(), topics=new Map();
  const count=(map,key)=>map.set(key,(map.get(key)||0)+1);
  for(const r of rows){
    const age=now-Date.parse(r.seen_at);
    if(!(age>=0 && age<7*day))continue;
    bins[6-Math.floor(age/day)]++;
    const source=(r.source||"").trim().toLowerCase();
    if(source && !["unknown","unspecified"].includes(source))count(sources,source);
    count(topics,(r.topic||"").trim()||"Unclassified");
  }
  const ranked=map=>Array.from(map).sort(([a,x],[b,y])=>y-x||a.localeCompare(b));
  return {bins,publishers:sources.size,leader:ranked(sources)[0],topics:ranked(topics)};
}

function coverageView(rows,now){
  if(!rows.length)return "";
  const {bins,publishers,leader,topics}=coverageStats(rows,now);
  const peak=Math.max(1,...bins);
  return `<section class="coverage-panel" aria-label="Reporting analytics">
    <div><strong>Report volume</strong><div class="coverage-bars">${bins.map((n,i)=>
      `<span><b>${n}</b><progress aria-label="${6-i} to ${7-i} days ago" max="${peak}" value="${n}"></progress></span>`).join("")}</div>
    <small>Seven daily windows · oldest to latest</small></div>
    <div><strong>${bins[6]} in the last 24 hours</strong><p>${bins[5]} in the preceding 24 hours</p>
    <strong>${publishers} named publisher${publishers===1?"":"s"}</strong>
    ${leader?`<p>Largest share · ${esc(leader[0])} (${Math.round(100*leader[1]/rows.length)}%)</p>`:""}</div>
    <div><strong>Top topics</strong>${topics.slice(0,4).map(([name,n])=>`<div class="topic-share">${esc(name)} <b>${n}</b></div>`).join("")}</div>
    <small>Filtered sample only. Multiple headlines can cover one story. Changes in volume can reflect feed availability.</small>
  </section>`;
}

const deskThemes = [
  ["Trade",/\b(tariffs?|trade|exports?|imports?|sanctions?|customs)\b/i],
  ["Currencies",/\b(forex|currenc\w+|dollars?|euro|yen|rupee|exchange rates?|yuan|USD|EUR|GBP)\b/i],
  ["Commodities",/\b(crude|oil|brent|wheat|corn|gold|copper|natural gas|LNG)\b/i],
  ["Transport",/\b(ports?|shipping|airlines?|flights?|airports?|freight|cargo|rail|vessels?|canal)\b/i]
];
const stopWords=new Set("from this that with after over have will about into says said amid world news latest more live what updates report reports could under today during".split(" "));
const terms=text=>new Set((text.toLowerCase().match(/[\p{L}\p{N}]{3,}/gu)||[]).filter(w=>!stopWords.has(w)));
const publisher=r=>(r.source||"").trim().toLowerCase();

export function deskAnalysis(rows,now=Date.now()){
  const day=86400000, freq=new Map(), seen=new Set(), bins=Array(7).fill(0);
  const documents=[];
  for(const row of rows){
    const age=now-Date.parse(row.seen_at);
    if(!(age>=0&&age<7*day)||!row.title)continue;
    const key=row.url||row.title;
    if(seen.has(key))continue;
    seen.add(key);
    const words=terms(row.title);
    for(const w of words)freq.set(w,(freq.get(w)||0)+1);
    bins[Math.floor(age/day)]++;
    documents.push({row,words,age});
  }
  const mean=bins.slice(1).reduce((a,b)=>a+b,0)/6;
  const sufficient=bins.slice(1).filter(Boolean).length>=4;
  const spike=sufficient && bins[0]>=Math.max(5,2*mean,mean+2*Math.sqrt(mean));
  // Rank today's headlines by shared vocabulary and recency. Preserve the original wording.
  const recent=documents.filter(d=>d.age<day);
  for(const d of recent){
    let score=0;
    for(const w of d.words){
      const count=freq.get(w);
      score+=(count-1)*Math.log((documents.length+1)/count);
    }
    d.score=score/Math.sqrt(d.words.size||1)+1-d.age/day;
  }
  recent.sort((a,b)=>b.score-a.score);
  const brief=[], pairs=[], used=new Set();
  for(const a of recent){
    if(used.has(a)||!a.words.size)continue;
    brief.push(a.row);
    let best=null, high=0;
    for(const b of documents){
      if(b===a||used.has(b))continue;
      const common=[...a.words].filter(w=>b.words.has(w));
      const similarity=common.length/(a.words.size+b.words.size-common.length);
      if(similarity>=.45&&common.length>=3){
        used.add(b);
        const names=[publisher(a.row),publisher(b.row)];
        if(names.every(s=>s&&!["unknown","unspecified"].includes(s))&&names[0]!==names[1]&&similarity>high){
          high=similarity;
          best={first:a.row,second:b.row,common};
        }
      }
    }
    if(best)pairs.push(best);
    if(brief.length===3)break;
  }
  const themes=deskThemes.map(([name,pattern])=>({
    name,rows:documents.filter(d=>pattern.test(d.row.title)).map(d=>d.row)
  }));
  return {brief,pairs,themes,mean,spike,sufficient,today:bins[0]};
}

export function costImpact(base,fx,freight){
  if(![base,fx,freight].every(Number.isFinite)||base<0||base>1e12||Math.abs(fx)>100||Math.abs(freight)>100)return null;
  const total=base*(1+fx/100)*(1+freight/100);
  return {total,change:total-base};
}

export function fxView(fx){
  if(!fx?.rates?.length)return esc(fx?.message||"Load the ECB reference rate to compare the last two fixings.");
  const [first,previous]=fx.rates;
  const change=previous&&Number.isFinite(fx.change_pct)?fx.change_pct.toFixed(2)+"% vs "+esc(previous.period):"No prior fixing";
  return `${sourceLink(first.source_url,"ECB")} · ${esc(first.period)} · ${esc(first.value)} USD per EUR · ${change} · ${esc(fx.state)}`;
}

function deskView(rows,now,fx){
  const d=deskAnalysis(rows,now);
  const cite=r=>`<li>${sourceLink(r.url,r.title)||esc(r.title)} <small>${esc(r.source)} · ${time(r.seen_at)}</small></li>`;
  const path=d.sufficient?(d.spike?"Unusual reporting volume":"Within alert threshold"):"Limited history";
  return `<section class="desk52" aria-label="Daily intelligence">
    <h3>Daily brief <small>· Last 24 hours</small></h3>
    <p><strong>${path}</strong> · ${d.today} distinct links today · ${d.mean.toFixed(1)} daily average over the prior six days</p>
    <ol>${d.brief.map(cite).join("")}</ol>
    <small>${d.brief.length?"Headlines ranked by shared terms and recency. Verify claims at the source.":"No recent headlines in this sample. Refresh or broaden the filter."}</small>
    <details><summary>Compare publishers · ${d.pairs.length} possible matches</summary>
    <p>Shared wording can come from a syndicated story. It does not confirm the claim.</p>
    ${d.pairs.map(p=>`<strong>${esc(p.common.slice(0,5).join(" · "))}</strong><ul>${cite(p.first)+cite(p.second)}</ul>`).join("")||"No close matches across named publishers for these lead stories."}</details>
    <h3>Economic coverage <small>· Seven days</small></h3>
    <small>Overlapping headline keywords. Counts measure reporting, not prices or actual movements.</small>
    ${d.themes.map(t=>`<details><summary>${t.name} · ${t.rows.length}</summary><ul>${t.rows.slice(0,5).map(cite).join("")}</ul>${t.rows.length?"Up to five recent links":"No matching reports"}</details>`).join("")}
    <p>${action("action","load-fx","Check EUR/USD","activity")} <span id="desk-fx" role="status">${fxView(fx)}</span></p>
    <details><summary>Stress test a shipment cost</summary>
    <p>Illustrative inputs. The exchange rate change applies to the full cost, followed by a logistics surcharge on that adjusted amount.</p>
    <div class="cost52">${["Base cost (USD)","FX change (%)","Logistics change (%)"].map((label,i)=>`<label>${label}<input data-cost type="number" step="any" min="${i?-100:0}" max="${i?100:1e12}" value="${[10000,5,10][i]}"></label>`).join("")}</div>
    <output aria-live="polite">Modeled cost $11,550.00 · Change +$1,550.00</output></details>
    </section>`;
}

function reportFeed(state){
  const now=Date.now();
  const reports=(state.reports||[]).filter(r=>Date.parse(r.seen_at)<=now&&Date.parse(r.seen_at)>now-7*86400000).filter(r=>[r.title,r.topic,r.country,r.source].join(" ").toLowerCase().includes(state.filter.trim().toLowerCase()));
  return `<section class="view-section feed5"><div class="actions">
    ${action("action","refresh-reports",state.loadingReports?"Checking…":"Refresh reports","activity","primary")}
    ${action("action","show-replay","Historical registry","timeline")}
    ${action("action","ask-reports","Ask about reports","ask")}</div>
    <h2>Public reporting</h2><p role="status">${esc(state.reportStatus||"Reading local cache…")}</p>
    <p class="muted">Dates show publication or indexing time. Headlines may describe earlier events.</p>
    <div class="table-toolbar"><input type="search" data-filter="feed" aria-label="Filter public reports" placeholder="Search place, publisher or topic" value="${esc(state.filter)}"><span>${reports.length} matches</span></div>
    ${coverageView(reports,now)}
    ${deskView(reports,now,state.fx)}
    ${reports.slice(0,state.limit||40).map(r=>`<article><small>${esc(r.topic)} · ${esc(r.source)} · ${time(r.seen_at)}</small>
      <h3>${sourceLink(r.url,r.title)||esc(r.title)}</h3><div class="actions">${pill("stale","Unverified")}${action("report",r.id,"Investigate","ask","small")}</div>
      <details><summary>Source details</summary><p>${esc(r.provider||"GDELT")} · Entered cache ${time(r.available_at)} · ${esc(r.country||"Location unspecified")}</p></details></article>`).join("")||empty(state.loadingReports?"Request in progress…":"No matching reports. Refresh or open the historical registry.")}
    ${reports.length>(state.limit||40)?action("action","more-reports","Load more"):""}</section>`;
}
export function feedView(state) {
  if(!state.replayFeed)return reportFeed(state);
  const rows = (state.snapshot?.events || []).filter(item => filterRow(item,state.filter));
  return `<section class="view-section"><h2>Historical registry</h2><p>Cutoff ${time(state.cutoff)}. Known at is the first time this record was available in replay. Exercises are simulated.</p>${action("action","show-current","Public reports","feed")}</section><div class="table-toolbar"><input type="search" data-filter="feed" aria-label="Filter events" placeholder="Filter by event or category" value="${esc(state.filter)}">
      <span class="count-chip">${rows.length} visible</span></div><div class="table-wrap"><table><thead><tr>
      <th>Event</th><th>Domain</th><th>Evidence class</th><th>Known at</th></tr></thead><tbody>
      ${rows.map(row => `<tr><td><button type="button" class="table-button" data-event="${esc(row.id)}">${esc(row.name)}</button><p class="muted">${esc(row.description||row.attributes?.region||"Open for evidence")}</p></td>
      <td>${esc(domain(row.domain))}</td><td>${scopeTag(row)}</td><td>${time(row.available_at)}</td></tr>`).join("")}</tbody></table></div>`
      + (rows.length ? "" : empty("No events match the current view."))
      + `<details class="view-section"><summary>Register a public or synthetic package</summary><form id="import-form">
       <div class="fields"><label>Registry JSON<input type="file" name="inventory_file" accept=".json,application/json" required></label></div>
       <button class="action">Validate and register</button></form></details>`;
}
const filterRow = (row,term) => !term || [row.name,row.id,domain(row.domain),row.kind,...(row.aliases || [])].join(" ").toLowerCase().includes(term.trim().toLowerCase());

export function entitiesView(state) {
  const rows = (state.snapshot?.entities || []).filter(item => filterRow(item,state.filter));
  return `<div class="table-toolbar"><input type="search" data-filter="entities" aria-label="Filter entities" placeholder="Find an entity or alias" value="${esc(state.filter)}">
    <span class="count-chip">${rows.length} records</span></div><div class="table-wrap"><table><thead><tr><th>Entity</th><th>Kind</th><th>Domain</th><th>Verification</th></tr></thead>
    <tbody>${rows.map(row => `<tr><td><button type="button" class="table-button" data-entity="${esc(row.id)}">${esc(row.name)}</button></td>
    <td>${esc(pretty(row.kind))}</td><td>${esc(domain(row.domain))}</td><td>${esc(pretty(row.verification))}</td></tr>`).join("")}
    </tbody></table></div>` + (rows.length ? "" : empty("No entities match the current search."));
}

function relationLine(edge,lookup) {
  const left = lookup.get(edge.origin_id), right = lookup.get(edge.target_id);
  if (!left || !right) return "";
  const sources = edge.evidence_ids.map(id => lookup.get(id)).filter(Boolean);
  return `<div class="graph-item"><button type="button" class="graph-node" data-graph="${esc(left.id)}">${esc(left.name)}</button>
    <span class="graph-line">${esc(edge.name)} →</span>
    <button type="button" class="graph-node" data-graph="${esc(right.id)}">${esc(right.name)}</button>
    <p class="graph-proof">Evidence · ${sources.map(item => sourceLink(item.source_url,item.name) ||
      `<button type="button" class="table-button" data-entity="${esc(item.id)}">${esc(item.name)}</button>`).join(" · ")}</p></div>`;
}
// Traverse only relationships whose endpoints and evidence are present in the replay.
function rippleView(root, edges, lookup, upstream) {
  const adjacency = new Map();
  for (const edge of edges) {
    const a = lookup.get(upstream ? edge.target_id : edge.origin_id);
    const b = lookup.get(upstream ? edge.origin_id : edge.target_id);
    if (a.kind === "evidence" || b.kind === "evidence") continue;
    if (!adjacency.has(a.id)) adjacency.set(a.id, []);
    adjacency.get(a.id).push({a,b,edge});
  }
  if (!root) {
    const starts = [...adjacency.values()].filter(group => group.some(({a,b})=>a.domain !== b.domain))
      .sort((a,b)=>b.length-a.length).slice(0,4);
    if (!starts.length) return "";
    return `<section class="ripple"><h2>Explore cross-domain links</h2>
      <p>Select a starting point to follow its evidence.</p><div class="actions">${starts.map(([{a}])=>
        action("graph",a.id,a.name,"graph","small")).join("")}</div></section>`;
  }
  const seen = new Set([root.id]), paths = [], queue = [{id:root.id,steps:[]}];
  for (const {id,steps} of queue) {
    if (steps.length >= 3) continue;
    for (const step of adjacency.get(id) || []) {
      if (seen.has(step.b.id)) continue;
      seen.add(step.b.id);
      const next = [...steps,step];
      queue.push({id:step.b.id,steps:next});
      if (step.b.domain !== root.domain) paths.push(next);
    }
  }
  if (!paths.length) return "";
  const domains = new Set(paths.map(path=>path.at(-1).b.domain));
  const hop = ({a,b,edge}) => {
    const items = edge.evidence_ids.map(id=>lookup.get(id));
    const group = [a,b,edge,...items];
    const sensitive = group.find(r=>r.classification==="synthetic") || group.find(r=>r.verification==="unverified");
    return `<li><small>${esc(domain(a.domain))} ${upstream ? "←" : "→"} ${esc(domain(b.domain))}</small>
       ${action("graph",b.id,b.name,null,"small quiet")}
       <p>${scopeTag(sensitive||edge)} · ${esc(pretty(edge.attributes?.relation || "relation"))} · ${time(edge.available_at)}</p>
       ${items.map(item=>sourceLink(item.source_url,item.name)||action("entity",item.id,item.name,null,"small")).join(" · ")}</li>`;
  };
  return `<section class="ripple" aria-label="Cross-domain paths"><h2>Cross-domain paths</h2>
    <p>${domains.size} other ${domains.size===1?"domain":"domains"} · One shortest ${upstream?"upstream":"downstream"} path per destination, up to three links.
    Links document associations. They do not establish causation or forecast outcomes.</p>
    ${paths.map(path=>{
      const target = path.at(-1).b;
      return `<details><summary>${esc(domain(target.domain))} · ${esc(target.name)}
        <small>${path.length} ${path.length===1?"link":"links"}${path.some(({edge,a,b})=>[edge,a,b,...edge.evidence_ids.map(id=>lookup.get(id))].some(r=>r.classification==="synthetic"))?" · Exercise":""}</small></summary>
        <ol>${path.map(hop).join("")}</ol></details>`;
    }).join("")}</section>`;
}

export function graphView(state) {
  const snapshot = state.snapshot;
  if (!snapshot) return empty("Loading visible relationships.");
  const lookup = new Map(snapshot.entities.map(row => [row.id,row]));
  const root = lookup.get(state.entity || state.event);
  const direction = state.direction === "upstream";
  let edges = snapshot.relationships.filter(edge => lookup.has(edge.origin_id) && lookup.has(edge.target_id)
    && edge.evidence_ids?.length && edge.evidence_ids.every(id => lookup.has(id)));
  if (root) {
    const visited = new Set([root.id]), queue = [root.id], adjacency = new Map();
    const near = edge => direction ? edge.target_id : edge.origin_id;
    for (const edge of edges) {
      if (!adjacency.has(near(edge))) adjacency.set(near(edge), []);
      adjacency.get(near(edge)).push(direction ? edge.origin_id : edge.target_id);
    }
    for (const id of queue) {
      for (const far of adjacency.get(id) || []) {
        if (!visited.has(far)) { visited.add(far); queue.push(far); }
      }
    }
    edges = edges.filter(edge => visited.has(near(edge)));
  }
  return `<div class="graph-root">${icon("graph")}<strong>${esc(root?.name || "Visible relationships")}</strong>
    <span class="count-chip">${edges.length} links</span><div class="actions">
    ${action("action",direction ? "graph-down" : "graph-up",direction ? "Show downstream" : "Show upstream", "arrow","small")}
    ${root ? action("action","graph-clear","Clear selection",null,"small quiet") : ""}</div></div>
    ${rippleView(root,edges,lookup,direction)}
    <div class="view-section">${edges.map(edge => relationLine(edge,lookup)).join("") || empty("No admitted relationships in that direction.")}</div>`;
}

function comparison(record) {
  const value = record.value, prior = record.comparable_value;
  if (typeof value !== "number" || typeof prior !== "number" || value < 0 || prior < 0) return "";
  const ceiling = Math.max(value,prior,1);
  return `<div class="comparison" aria-label="Published period comparison">
    <span>${esc(record.period)}</span><meter value="${value}" max="${ceiling}" aria-label="${esc(record.period)}"></meter><strong class="numeric">${number(value)}</strong>
    <span>${esc(record.comparable_period)}</span><meter class="earlier" value="${prior}" max="${ceiling}" aria-label="${esc(record.comparable_period)}"></meter>
    <strong class="numeric">${number(prior)}</strong></div>`;
}
const records = (section) => (section.records || []).map(record => `<article class="record"><strong>${esc(title(record))}</strong>
  ${record.value !== null && record.value !== undefined ? `<div class="numeric">${number(record.value)} ${esc(record.unit || "")}</div>` : ""}
  ${record.summary ? `<p>${esc(record.summary)}</p>` : ""}
  ${comparison(record)}
  <details><summary>Source and scope</summary><p>${esc(record.scope || "")} ${record.period ? ` · ${esc(record.period)}` : ""}</p>
  <p>${record.available_at ? `Available ${time(record.available_at)} · ` : ""}${sourceLink(record.source_url,record.source_name || "Open source") || esc(record.source_name || "")}</p>
  </details></article>`).join("");
export function streetFrame(city) {
  const [lon, lat] = city?.coordinates || [];
  if (city?.type !== "city" || !Number.isFinite(lon) || !Number.isFinite(lat) ||
      Math.abs(lat)>85 || Math.abs(lon)>179.9) return "";
  // A compact neighbourhood centred on the selected city, adjusted for latitude.
  const dx = 0.014 / Math.cos(lat * Math.PI/180);
  const bounds = [lon-dx, lat-.009, lon+dx, lat+.009].map(n=>n.toFixed(6));
  const query = new URLSearchParams({bbox:bounds.join(","),layer:"mapnik"});
  return `<iframe title="${esc(city.name)} street map" referrerpolicy="no-referrer"
    src="https://www.openstreetmap.org/export/embed.html?${esc(query.toString())}"></iframe>
    <footer>Current geography · Outside historical replay
    ${sourceLink("https://www.openstreetmap.org/copyright","© OpenStreetMap contributors")}</footer>`;
}

function cityTools(state, countries) {
  const city = state.place;
  const cities = countries.flatMap(c => c.cities || []);
  const saved = cities.filter(c => state.pins.includes(c.id));
  const watch = saved.length ? `<div class="actions table-toolbar">Watchlist ${saved.map(c =>
    action("location",c.id,"Open "+c.name,"pin","small quiet")).join("")}</div>` : "";
  if (city?.type !== "city") return watch;
  const [lng,lat] = city.coordinates;
  const other = cities.find(c=>c.id===state.peer);
  const a = state.briefing, b = state.peerData;
  const panel = other && a ? `<section class="atlas-pair" aria-live="polite">
    <strong>${esc(city.name)} × ${esc(other.name)}</strong>
    <p class="muted">Same replay cutoff · ${esc(a.cutoff)}. Expand a row for periods, units and sources.</p>
    ${b && b.location.id===other.id && b.cutoff===a.cutoff ? a.sections.map(s=>{
      const t = b.sections.find(r=>r.id===s.id);
      if (!t || (!s.records.length && !t.records.length)) return "";
      const cell = (x,c) => `<div><strong>${esc(c.name)}</strong> · ${esc(x.status)}${records(x)||"<p>No evidence at cutoff</p>"}</div>`;
      return `<details><summary>${esc(s.title)} · ${s.records.length} / ${t.records.length} records</summary>
        <div class="pair-grid">${cell(s,city)}${cell(t,other)}</div></details>`;
    }).join("") || "Neither city has evidence at this cutoff." : esc(state.peerError || "Loading comparison…")}
    </section>` : "";
  return `${watch}<div class="actions table-toolbar city-controls">
    ${action("pin-city",city.id,state.pins.includes(city.id)?"Unpin city":"Pin city","pin","small")}
    <label>Compare with <select id="compare-city"><option value="">Choose city</option>
    ${cities.filter(c=>c.id!==city.id).map(c=>`<option value="${esc(c.id)}" ${state.peer===c.id?"selected":""}>${esc(c.name)}</option>`).join("")}</select></label>
    <button type="button" class="action" data-street-city="${esc(city.id)}"
      aria-controls="city-street-map" aria-expanded="false" aria-describedby="street-notice">
      ${icon("globe")}<span>Street map</span></button>
    ${sourceLink("https://www.openstreetmap.org/#map=15/"+lat+"/"+lng,"Open externally ↗")}
    <small id="street-notice">Opening the map shares city coordinates and your IP with OpenStreetMap.</small>
  </div><section class="city-street" aria-label="Street map" id="city-street-map" hidden></section>${panel}`;
}

function evidencePath(briefing) {
  if (!briefing) return "";
  const sections = briefing.sections.filter(s=>s.records.length);
  const rows = sections.flatMap(s=>s.records);
  const sources = new Set(rows.map(r=>r.source_name || r.source_url).filter(Boolean));
  return `<details class="evidence-path"><summary>Evidence trail · ${rows.length} records across ${sections.length} categories</summary>
    <div class="flow31"><span>${sources.size} named sources</span><span>Available by ${esc(briefing.cutoff)}</span><span>${esc(briefing.location.name)} briefing</span></div>
    <p>Includes broader regional evidence where labeled. Select a category to inspect the underlying records.</p>
    <div class="actions">${sections.map(s=>action("location-tab",s.id,s.title+" ("+s.records.length+")",null,"small quiet")).join("")}</div></details>`;
}

export function locationsView(state) {
  const countries = state.catalog?.countries || [];
  const place = state.place;
  if (!place) return cityTools(state,countries) + `<div class="country-grid">${countries.map(country => `<button class="tile" type="button" data-location="${esc(country.id)}">
      ${icon("globe")}<h3>${esc(country.name)}</h3><small>${country.cities?.map(city => esc(city.name)).join(" · ") || ""}</small></button>`).join("")}</div>`
      + (countries.length ? "" : empty("The location catalog is unavailable."));
  const briefing = state.briefing;
  const active = state.locationTab || "all";
  const tabs = [["all","Overview"],["aviation","Flights"],["maritime","Shipping"]];
  const cityOptions = (place.cities || []).map(city => action("location",city.id,city.name,"pin","small"));
  const sections = (briefing?.sections || []).filter(section => active === "all" || section.id === active);
  const present = sections.filter(section => section.records?.length);
  const missing = sections.filter(section => !section.records?.length);
  const renderSection = section => `<section class="view-section"><header><h2>${esc(section.title)}</h2>${pill(section.status)}</header>
      <p class="muted">${esc(section.summary || "")}</p>${records(section)}</section>`;
  const highlights = active === "all" ? ["aviation","maritime","currency"].map(id =>
    present.find(section => section.id === id)?.records.find(record=>typeof record.value === "number")).filter(Boolean) : [];
  return `<section class="location-current"><div><h2>${esc(place.name)}</h2><p class="muted">${place.type === "city" ? esc(state.country?.name || pretty(place.country_id)) : "Country intelligence"} · Replay</p></div>
     <div class="actions">${viewButton("globe","Focus map","globe")}${viewButton("investigate","Ask ATLAST","ask","primary")}</div></section>
     ${cityTools(state,countries)}
     ${evidencePath(briefing)}
     ${cityOptions.length ? `<div class="actions table-toolbar">${cityOptions.join("")}</div>` : ""}
     <nav class="actions table-toolbar" aria-label="Location views">${tabs.map(([id,label]) =>
       action("location-tab",id,label,id==="all"?"pin":id==="aviation"?"fly":"activity",id===active?"primary":"quiet")).join("")}</nav>
     ${highlights.length ? `<div class="metrics-row">${highlights.map(record => `<div class="metric-tile"><small>${esc(title(record))}</small>
        <strong class="numeric">${number(record.value)}</strong><small>${esc(record.unit)} · ${esc(record.period)}</small></div>`).join("")}</div>` : ""}
     ${(active === "all" ? present : sections).map(renderSection).join("") ||
          empty(briefing ? "No published records for this view at the selected cutoff." : (state.locationError || "Loading location evidence."))}
     ${state.locationError ? action("action","retry","Retry evidence request","activity","small") : ""}
     ${active === "all" && missing.length ? `<details class="view-section unavailable-set"><summary>${missing.length} categories without admitted evidence</summary>
        <div>${missing.map(renderSection).join("")}</div></details>` : ""}`;
}
export function sourceView(state) {
  const rows = state.sources || [];
  return `<div class="table-wrap"><table><thead><tr><th>Provider</th><th>Cache state</th><th>Last checked</th><th>Evidence acquired</th></tr></thead><tbody>
      ${rows.map(row => {
        const last = row.checked_at || row.last_checked_at || row.attempt?.checked_at || row.attempt?.at;
        const acquired = row.received_at || row.verified_at || row.fetched_at || row.snapshot?.fetched_at;
        const scope = providerScope(row) ? ` · ${esc(providerScope(row))}` : "";
        return `<tr><td><button type="button" class="table-button" data-provider="${esc(providerKey(row))}">
          ${esc(providerLabel(row.provider))}${scope}</button><p class="sources-status">${esc(row.reason || "")}</p></td><td>
          ${pill(row.state || row.status || "unknown")}</td><td>${last ? time(last) : "—"}</td>
          <td>${acquired ? time(acquired) : "—"}</td></tr>`;
      }).join("")}</tbody></table></div>
      <div class="view-section"><h2>Replay provenance</h2><p class="muted">A refresh records an acquisition time. Data appears in a replay only on or after its admission cutoff. Provider refresh is an explicit local operation.</p></div>`;
}
export function settingsView(state) {
  return `<div class="view-section"><header><h2>Appearance</h2></header><div class="actions">
      ${action("theme","dark","Graphite dark","theme",state.theme==="dark"?"primary":"quiet")}
      ${action("theme","light","Silver light","theme",state.theme==="light"?"primary":"quiet")}</div></div>
    <div class="view-section"><header><h2>Demo persona</h2></header><div class="fields"><label>Current persona<select id="role-select">
      ${options([["analyst","Analyst"],["reviewer","Reviewer"]],state.role)}</select></label></div>
      <p class="muted">The persona controls local demonstration review actions.</p></div>
    <div class="view-section"><header><h2>Keyboard shortcuts</h2></header><p><kbd>⌘ K</kbd> or <kbd>/</kbd> search ·
      <kbd>Alt</kbd> <kbd>←</kbd>/<kbd>→</kbd> step the timeline · <kbd>Esc</kbd> close search</p></div>
    <div class="view-section"><header><h2>Reference workspaces</h2></header><div class="actions">
      <a class="action" href="/manufacturing">Manufacturing reference ${icon("external")}</a>
      <a class="action" href="/world">Classic workspace</a><a class="action" href="/story">Guided story</a></div></div>`;
}

export function intelligenceView(result){
  if(!result?.citations?.length)return "";
  const data=result.localBrief;
  const labels={
    busy:"Another local analysis is running. Try again when it finishes.",
    empty:"These reports are no longer in the seven-day cache. Refresh and ask again.",
    abstained:"The review could not establish valid references. No analysis was published.",
    unavailable:"Check that Ollama is running and qwen3:4b is installed. The model may also have returned an incomplete response.",
    invalid:"Use a shorter question or refresh your sources.",
    running:"Reviewing up to six headlines on this device. Five passes can take several minutes."
  };
  return `<section class="local6"><header><h3>Local intelligence</h3>
    ${data?.status==="running"?pill("stale","Analyzing"):action("action","run-local",data?"Retry analysis":"Analyze with Qwen","ask")}</header>
    <p class="muted">Optional · Qwen3 4B via Ollama · Research, geopolitics, economics, scenario and review</p>
    ${data?.status==="reviewed"?`<p>Model interpretations of headlines only. The same model reviewed its drafts. Check original sources before relying on them.</p>
    ${Object.entries(data.findings).map(([role,item])=>`<div class="finding6"><strong>${esc(role)}</strong><p>${esc(item.text)}</p>
    ${item.refs.map(i=>sourceLink(data.sources[i-1].url,"["+i+"] "+data.sources[i-1].publisher)).join(" · ")}</div>`).join("")}
    <details><summary>Evidence used · ${data.sources.length}</summary><ol>${data.sources.map(s=>`<li>${sourceLink(s.url,s.title)} · ${time(s.date)}</li>`).join("")}</ol></details>`:
    `<p role="status">${esc(labels[data?.status]||"Send this question and cached headlines to your local model. Original search results stay below.")}</p>
    <details><summary>Local setup</summary><p>Start Ollama and run <code>ollama pull qwen3:4b</code> in Terminal. The model runs on this computer.</p></details>`}
    </section>`;
}

export function analystView(state) {
  const result = state.answer;
  const event = state.snapshot?.events.find(row => row.id === state.event);
  const entity = state.snapshot?.entities.find(row => row.id === state.entity);
  const context = state.place?.name || event?.name || entity?.name || "Visible global registry";
  const examples = state.askNews?["Summarize recent headlines","What changed today?","Trade and shipping"]:state.briefing?.analyst_questions?.slice(0,3) || [
    "What significant public events occurred today?",
    "Which regions have overlapping natural hazards?",
    "What evidence is missing?",
  ];
  const questions = examples.map(q => action("question",q,q,null,"small quiet")).join("");
  const evidence = result?.citations || [];
  const claims = result?.claims || [];
  const calculated = result?.calculation;
  const interpretation = calculated?.interpretation || result?.interpretation;
  const scope = result?.scope || {};
  const evidenceList = evidence.map(row => `<li><strong>${sourceLink(row.url || row.source_url,title(row)) || esc(title(row))}</strong>
     ${row.available_at ? `<p class="muted">Known at ${time(row.available_at)}</p>` : ""}
     ${row.excerpt ? `<p>${esc(row.excerpt)}</p>` : ""}</li>`).join("");
  const fields = interpretation?.fields || [];
  const calcPanel = fields.length && calculated ? `<section class="view-section"><header><h2>Structured interpretation</h2>
     ${pill("synthetic","Review inputs")}</header><p class="intro">Review or edit the values before running a comparison in Scenario Lab.</p>
     <form id="interpretation-form" data-model="${esc(calculated.model_id || interpretation.model_id || calculated.result?.model_id)}">
       <div class="fields">${fields.map(row => `<label>${esc(row.label || pretty(row.name))} ${esc(row.unit || "")}
        <input name="x_${esc(row.name)}" type="number" step="1" value="${esc(row.value)}" required>
        <span class="input-origin">${esc(pretty(row.origin))}${row.raw ? ` · ${esc(row.raw)}` : ""}</span></label>`).join("")}</div>
       <button class="action primary">${icon("lab")}Open edited comparison</button></form></section>` : "";
  const claimList = claims.filter(row => row.text && row.text !== result.answer).map(row =>
    `<li><strong>${esc(pretty(row.kind))}</strong> ${esc(row.text)}</li>`).join("");
  const assumptions = calculated?.result?.assumptions || result?.assumptions || [];
  return `<section class="view-section"><header><h2>Ask ATLAST</h2>${pill("public","Read-only analyst")}</header>
     <div class="actions">${action("action","ask-reports","Public reports","feed",state.askNews?"primary":"quiet")}${action("action","ask-registry","Registry & scenarios","timeline",state.askNews?"quiet":"primary")}
     ${state.askNews&&state.reportCountry?action("action","global-news","Clear country","globe"):""}</div>
     <p class="intro">${state.askNews?"Headline search · "+esc(state.reportCountry?.name||"Global or named country")+" · past seven days · online checks":"Context "+esc(context)+" · "+time(scope.cutoff||state.cutoff)}</p>
     <form class="ask-form" id="ask-form"><label>Question
       <input name="question" autocomplete="off" spellcheck="true" maxlength="420" required
          value="${esc(state.question||"")}" placeholder="${state.askNews?"What is happening in Cuba?":"Ask about the evidence, timeline, or a scenario"}"></label>
       <button class="action primary" ${state.asking ? "disabled" : ""}>${icon("ask")}${state.asking ? "Investigating" : "Investigate"}</button></form>
     <div class="actions" aria-label="Example questions">${questions}</div></section>
     ${state.asking ? '<p class="intro" role="status">Checking available evidence…</p>' : ""}
     ${state.askError ? empty(state.askError) : ""}
     ${result ? `<section class="view-section answer"><header><h2>Assessment</h2>${pill(result.status,
       result.status === "abstained" ? "Needs evidence or clarification" : pretty(result.status))}</header>
       <p>${esc(result.answer || claims[0]?.text || "No supported response.")}</p>
       ${state.askNews?intelligenceView(result):""}
       ${claimList ? `<h3>Analysis and uncertainty</h3><ul>${claimList}</ul>` : ""}
       ${Array.isArray(assumptions) && assumptions.length ? `<h3>Assumptions</h3><ul>${assumptions.map(text => `<li>${esc(text)}</li>`).join("")}</ul>` : ""}
       ${calculated?.result?.model_version ? `<p class="muted">Model <code>${esc(calculated.result.model_version)}</code></p>` : ""}
       ${result.confidence ? `<p class="muted">Confidence · ${esc(pretty(result.confidence))}</p>` : ""}
       ${result.next_investigation ? `<p><strong>Next investigation</strong> ${esc(result.next_investigation)}</p>` : ""}</section>
       ${calcPanel}${evidenceList ? `<section class="view-section"><header><h2>Cited records</h2></header><ol class="citation-list">${evidenceList}</ol></section>` : ""}` : ""}
     <a href="/cases" class="muted">Historical case library</a>`;
}
export function runDifference(old,current){
  if(!old||old.model_id!==current.model_id)return "";
  const pick=r=>r.options.find(o=>o.id===r.recommendation);
  const a=pick(old),b=pick(current);
  const changes=Object.entries(current.inputs).filter(([k,v])=>v!==old.inputs[k]);
  if(!changes.length)return "";
  const metrics=Object.entries(b?.metrics||{}).filter(([k,v])=>Number.isFinite(v)&&Number.isFinite(a?.metrics[k]));
  return `<section class="view-section"><h3>Compared with your last run</h3>
    <p>${changes.map(([k,v])=>esc(pretty(k))+" "+number(old.inputs[k])+" → "+number(v)).join(" · ")}</p>
    <p>Recommended option · ${esc(a?.label||"None")} → ${esc(b?.label||"None")}</p>
    ${metrics.map(([k,v])=>`<div class="reading">${esc(pretty(k))}<strong>${number(a.metrics[k])} → ${number(v)}</strong>Change ${v>a.metrics[k]?"+":""}${number(v-a.metrics[k])}</div>`).join("")}
  </section>`;
}
export function scenarioView(state) {
  const snapshot = state.snapshot;
  const selected = snapshot?.events.find(row => row.id === state.event);
  const catalog = snapshot?.available_models || [];
  const enabled = selected?.attributes?.scenario_models || [];
  const result = state.simulation;
  const model = catalog.find(item => item.id === result?.model_id);
  const rows = (snapshot?.events || []).flatMap(event => (event.attributes?.scenario_models || []).map(id => [event,id]));
  const available = rows.filter(([event]) => !selected || event.id === selected.id);
  if (!result || !model) return `<div class="view-section"><header><h2>${selected ? esc(selected.name) : "Available exercises"}</h2></header>
      <p class="intro">Select a synthetic exercise and compare modeled options at the current cutoff.</p><div class="country-grid">
      ${available.map(([event,id]) => `<button type="button" class="tile" data-exercise="${esc(event.id)}" data-model="${esc(id)}">
         ${icon("lab")}<h3>${esc(catalog.find(item => item.id === id)?.label || pretty(id))}</h3><small>${esc(event.name)}</small></button>`).join("")}</div>
      ${available.length ? "" : empty("This event has no scenario model. Select an exercise from the full catalog.")}</div>
      ${selected ? action("action","all-exercises","Show all exercises","lab") : ""}
      ${state.formError ? empty(state.formError) : ""}`;
  const selection = result.options.find(option => option.id === result.recommendation);
  const inputs = model.inputs.map(field => `<label>${esc(field.label)} (${esc(field.unit)})
     <input type="number" name="x_${esc(field.name)}" min="${field.min}" max="${field.max}" step="1" value="${esc(result.inputs[field.name])}" required></label>`).join("");
  return `<section class="view-section"><header><h2>${esc(result.label)}</h2>${pill("synthetic","Synthetic comparison")}</header>
    <form id="scenario-form" data-model="${esc(result.model_id)}"><div class="fields">${inputs}</div>
      <div class="actions"><button class="action primary">${icon("lab")}Run comparison</button>
      ${action("action","all-exercises","Choose another exercise",null,"quiet")}</div></form></section>
    ${state.formError ? empty(state.formError) : ""}
    ${runDifference(state.lastResult,result)}
    <section class="view-section"><header><h2>${esc(selection?.label || "No feasible option")}</h2>${pill(result.status)}</header>
    <div class="table-wrap"><table><thead><tr><th>Modeled option</th><th>Feasibility</th><th>Outcome metrics</th></tr></thead><tbody>
      ${result.options.map(row => `<tr><td>${esc(row.label)}</td><td>${pill(row.feasible ? "ready" : "invalid",row.feasible ? "Feasible" : "Infeasible")}</td>
       <td>${Object.entries(row.metrics).map(([key,value]) => `${esc(pretty(key))} <strong class="numeric">${number(value)}</strong>`).join(" · ")}</td></tr>`).join("")}</tbody></table></div>
    <details><summary>Assumptions and sensitivity</summary><ul>${result.assumptions.map(text => `<li>${esc(text)}</li>`).join("")}</ul>
      ${result.uncertainty.map(row => `<p>${esc(row.label)} · ${Object.entries(row.changed_inputs).map(([key,val])=>`${esc(pretty(key))} ${number(val)}`).join(" · ")}</p>`).join("")}</details></section>
    ${state.role === "analyst" ? `<section class="view-section"><header><h2>Record a proposal</h2></header><form id="proposal-form">
      <div class="fields"><label>Decision rationale<input name="rationale" maxlength="480" required></label>
      <label>Replace proposal ID (optional)<input name="supersedes"></label></div><button class="action">Submit scenario</button></form></section>` : ""}`;
}
export function decisionsView(state) {
  const rows = (state.snapshot?.decisions || []).filter(row => !state.event || row.event_id === state.event);
  return `<div class="table-toolbar"><span class="count-chip">${rows.length} proposals</span>
      <label>Demo persona <select id="role-select">${options([["analyst","Analyst"],["reviewer","Reviewer"]],state.role)}</select></label>
      ${state.event ? action("action","all-decisions","Show all decisions",null,"small quiet") : ""}</div>
      ${state.formError ? empty(state.formError) : ""}
      ${rows.map(row => {
        const review = row.review;
        const outcome = row.outcome?.observed;
        const selected = row.result?.options?.find(option => option.id === row.result.recommendation);
        const reviewer = state.role === "reviewer";
        return `<article class="view-section"><header><h2>${esc(row.result?.label || pretty(row.model_id))}</h2>
          ${row.active ? pill("ready","Active simulated decision") : pill(review?.verdict || "pending")}</header>
          <p>${esc(row.rationale)}</p><p class="muted">Proposed ${time(row.as_of)} · ${esc(selected?.label || "")}</p>
          <p class="mono micro">${esc(row.id)}</p>${review ? `<p>${esc(pretty(review.verdict))} · ${esc(review.rationale)}</p>` : ""}
          ${outcome ? `<p>Recorded outcome · ${number(outcome.observed)} ${esc(outcome.unit)} · ${esc(row.outcome.rationale)}</p>` : ""}
          ${reviewer && !review ? `<form data-form="review" data-proposal="${esc(row.id)}">
            <div class="fields"><label>Disposition<select name="verdict">
              ${selected ? '<option value="accepted">Authorize exercise option</option>' : ""}<option value="comparison">Accept for comparison</option>
              <option value="rejected">Reject</option></select></label><label>Review note<input name="rationale" maxlength="480" required></label></div>
            <button class="action primary">Record review</button></form>` : ""}
          ${reviewer && row.active && !outcome && row.result.outcome_metrics?.length ? `<form data-form="outcome" data-proposal="${esc(row.id)}">
            <div class="fields"><label>Outcome metric<select name="metric">${options(row.result.outcome_metrics.map(item=>[item.id,`${pretty(item.id)} (${item.unit})`]))}</select></label>
            <label>Exercise observation<input type="number" name="observed" min="0" step="1" required></label>
            <label>Reason<input name="rationale" maxlength="480" required></label></div><button class="action">Record outcome</button></form>` : ""}</article>`;
      }).join("") || empty("There are no proposals at this cutoff. Run a scenario to submit one.")}`;
}

// Count registry availability, never infer incident rates from the replay sample.
export function deltaReport(snapshot, days=30) {
  if(![7,30,90].includes(days))throw new RangeError("Unsupported interval");
  const end=Date.parse(snapshot.cutoff),span=86400000*days;
  const start=end-span,previous=start-span;
  const current=[],prior=[],groups=new Map();
  for(const row of snapshot.events){
    const t=Date.parse(row.available_at);
    if(row.classification!=="public"||row.access!=="public"||!(t>previous&&t<=end))continue;
    const recent=t>start;
    const group=groups.get(row.domain)||{domain:row.domain,current:0,prior:0};
    group[recent?"current":"prior"]++;
    groups.set(row.domain,group);
    (recent?current:prior).push({id:row.id,name:row.name,domain:row.domain,known:row.available_at,
      observed:row.observed_at||null,verification:row.verification,description:row.description||"",
      source:sourceLink(row.source_url)?row.source_url:null});
  }
  for(const rows of [current,prior])rows.sort((a,b)=>Date.parse(b.known)-Date.parse(a.known));
  return {scope:{region:snapshot.region||"World",domain:snapshot.domain||"All domains"},
    note:"Public replay records by time first available. Windows exclude their start and include their end. Exercises and news headlines excluded. Counts reflect registry coverage, not real-world incident rates.",
    days,cutoff:snapshot.cutoff,start:new Date(start).toISOString(),previousStart:new Date(previous).toISOString(),
    groups:[...groups.values()].sort((a,b)=>b.current-a.current||b.prior-a.prior),current,prior};
}
export function deltaView(report){
  const {current,prior,groups,days}=report;
  const max=Math.max(1,...groups.flatMap(g=>[g.current,g.prior]));
  const change=current.length-prior.length;
  const rows=items=>items.map(r=>`<article>
    <small>${esc(clock(r.known))} · ${esc(domain(r.domain))} · ${esc(pretty(r.verification))}</small>
    <button data-locate="${esc(r.id)}">${esc(r.name)} ↗</button>
    ${r.description?`<p>${esc(r.description)}</p>`:""}
    ${sourceLink(r.source,"Inspect source")||"No direct source on record"}
  </article>`).join("")||"<p>No qualifying records in this interval.</p>";
  return `<header><div><small>PUBLIC REGISTRY / ${esc(report.scope.region)} / ${esc(domain(report.scope.domain))}</small>
    <h2 id="changes-title">What changed?</h2></div><button class="icon-button" data-dismiss aria-label="Close comparison">✕</button></header>
    <section><div class="actions">${[7,30,90].map(n=>`<button class="action" data-window="${n}" aria-pressed="${days===n}">${n} days</button>`).join("")}
    <button class="action" data-export>Export JSON ↓</button></div>
    <p>Ending ${esc(clock(report.cutoff))} · Compared with the preceding ${days} days</p>
    <div class="change-tally" aria-live="polite"><strong>${current.length}</strong> public records <span>${change>0?"+":""}${change} vs. previous ${prior.length}</span></div>
    ${groups.map(g=>`<div class="domain-bar"><span>${esc(domain(g.domain))}</span><div><meter aria-label="Selected period" max="${max}" value="${g.current}"></meter><meter aria-label="Previous period" max="${max}" value="${g.prior}"></meter></div><b>${g.current} / ${g.prior}</b></div>`).join("")}
    <p>${esc(report.note)}</p>
    <h3>Selected period · ${esc(day(report.start))} → ${esc(day(report.cutoff))}</h3>${rows(current)}
    <details><summary>Previous period · ${esc(day(report.previousStart))} → ${esc(day(report.start))} (${prior.length})</summary>${rows(prior)}</details></section>`;
}

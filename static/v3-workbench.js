import {countryIndex,boundaryState} from "./country.js";
import {setupNews} from "./signals.js";
import {
  fxView, costImpact, newsAnswer, deltaReport, deltaView, action, streetFrame, analystView, clock, day, decisionsView, domain, empty, entitiesView, esc, feedView, graphView,
  icon, inspector, locationsView, mapContext, options, regionLabels, routes, scenarioView, settingsView, sourceView, viewButton,
} from "./v3-views.js";

const $ = id => document.getElementById(id);
const initial = new URLSearchParams(location.search);
const localSetting = (key,fallback) => {
  try { return localStorage.getItem(`atlas.v3.${key}`) || fallback; } catch { return fallback; }
};
function setSetting(key,value) {
  try { localStorage.setItem(`atlas.v3.${key}`,value); } catch {}
}
const validTheme = value => value === "light" ? "light" : "dark";
const state = {
  view: Object.hasOwn(routes,initial.get("view")) ? initial.get("view") : "globe",
  role: localSetting("role","analyst") === "reviewer" ? "reviewer" : "analyst",
  theme: validTheme(localSetting("theme","dark")),
  collapsed: localSetting("rail","open") === "compact",
  inspector: true, filter:"", direction:"downstream", region:initial.get("region") || "",
  domain:initial.get("domain") || "", event:initial.get("event") || "", entity:initial.get("entity") || "",
  cutoff:initial.get("cutoff") || "", locationTab:"all",
  pins:localSetting("pins","").split(",").filter(Boolean), peer:"",
  snapshot:null, overview:null, briefing:null, place:null, country:null, simulation:null, sources:[],
};
const csrf = document.querySelector('meta[name="atlas-csrf"]').content;
const syncNews=setupNews({csrf,onReports:(rows,status)=>{
  state.reports=[...rows].sort((a,b)=>Date.parse(b.seen_at)-Date.parse(a.seen_at));
  state.reportStatus=status;state.loadingReports=false;
  if(state.view==="feed"&&!state.replayFeed)renderContent({focusFilter:document.activeElement?.dataset.filter==="feed"});
},localSetting,setSetting,select:id=>chooseEvent(id,"globe")});
const show = (element,visible) => { element.hidden = !visible; };
let atlasMap, mapPending, pendingFocus;
let snapshotRequest, locationRequest, questionRequest;
let eventTimeline = [], timelineStart, timelineEnd, playTimer, playSpeed = 1;
let toastTimer;
let currentLoad;
let latestView, latestSelection, boundaries=new Map();
function enter(node,cls){
  clearTimeout(node.motionTimer);
  node.classList.add(cls);
  node.motionTimer=setTimeout(()=>node.classList.remove(cls),650);
}
function resetSelection(){
  stopQuestion();
  resetPeer();
  locationRequest?.abort();
  pendingFocus=null;
  Object.assign(state,boundaryState(null));
  syncMap(); render(); saveView();
}
function chooseBoundary(item,fly=true){
  if(!item)return;
  stopQuestion();
  locationRequest?.abort();
  resetPeer();
  Object.assign(state,boundaryState(item));
  state.subregions=atlasMap?.geography.regions?.[item.code]||[];
  setView("globe");
  syncMap();
  if(fly)focusMap(item,item.frameZoom||"country");
}

function notify(text) {
  if (!text) return;
  window.clearTimeout(toastTimer);
  $("toast").textContent = text;
  $("toast").hidden = false;
  toastTimer = window.setTimeout(() => { $("toast").hidden = true; },4800);
}
function requestUrl(path,params={}) {
  const query = new URLSearchParams(Object.entries(params).filter(([,value]) => value !== "" && value != null));
  return `${path}${query.size ? "?" + query : ""}`;
}
async function fetchJSON(path,params,signal) {
  const response = await fetch(requestUrl(path,params),{signal,headers:{Accept:"application/json"}});
  if (!response.ok) throw new Error((await response.text()).trim().slice(0,300) || `Request failed (${response.status}).`);
  return response.json();
}
function scope(extra={}) {
  return {cutoff:state.cutoff,domain:state.domain,region:state.region,role:state.role,...extra};
}
function saveView() {
  const current = {view:state.view,cutoff:state.cutoff,domain:state.domain,region:state.region,event:state.event,
    entity:state.entity,boundary:state.boundary?.id,location:state.place?.id};
  history.replaceState(null,"",requestUrl("/workbench",current));
}
function stopQuestion() {
  questionRequest?.abort();
  questionRequest = undefined;
  state.answer = null;
  state.asking = false;
  state.thread = "";
  state.question = "";
  state.askError = "";
}
function syncMap() {
  if (!atlasMap) return;
  const {events,entities,relationships} = state.snapshot || {events:[],entities:[],relationships:[]};
  const locations = (state.catalog?.countries || []).flatMap(country => [
    {...country,kind:"country"}, ...(country.cities || []).map(city => ({...city,kind:"city",countryId:country.id})),
  ]);
  const features = entities.filter(row => row.coordinates && ["infrastructure","asset","location"].includes(row.kind))
    .map(row => ({...row,kind:"feature"}));
  atlasMap.setData({
    events:events.filter(row => row.coordinates).map(row => ({
      ...row,kind:"event",severity:row.attributes?.severity || (row.classification === "synthetic" ? "warning" : undefined),
    })),
    locations:[...locations,...features], links:relationships.map(row => ({from:row.origin_id,to:row.target_id})),
    selectedId:state.boundary?.id || state.place?.id || state.event || state.entity,
  });
}
async function ensureMap() {
  if (atlasMap || mapPending) return;
  mapPending = (async () => {
    try {
      const {createAtlasMap} = await import("./v3-map.js");
      $("map-placeholder")?.remove();
      atlasMap = await createAtlasMap($("map-host"),{theme:state.theme,onSelect:selectFeature,onReset:resetSelection});
      boundaries=countryIndex(atlasMap.geography);
      if(initial.get("boundary") && !state.place && !state.event && !state.entity && state.view==="globe")
        chooseBoundary(boundaries.get(initial.get("boundary")));
      if($("search-dialog").open)searchResults();
      syncMap();
      if (pendingFocus) {
        atlasMap.focus(pendingFocus.target,{zoom:pendingFocus.zoom});
        pendingFocus = null;
      }
      performance.mark("atlas-map-ready");
    } catch {
      $("map-host").innerHTML = `<div class="map-placeholder"><p>Geography is unavailable. Open the intelligence feed or a location to continue.</p>
        ${viewButton("feed","Open feed","feed")}</div>`;
    }
  })();
  return mapPending;
}
function focusMap(target,zoom) {
  if (!target?.coordinates) return;
  if (atlasMap) atlasMap.focus(target,{zoom});
  else pendingFocus = {target,zoom};
}
function selectFeature(feature) {
  if(playTimer)stopPlayback();
  if (feature.kind === "country" || feature.kind === "city") {
    if (lookupPlace(feature.id)[0]) choosePlace(feature.id,"globe");
    else if(boundaries.has(feature.id)) chooseBoundary({...boundaries.get(feature.id),...feature},false);
    else resetSelection();
  }
  else if (feature.kind === "event") chooseEvent(feature.id,"globe");
  else if (feature.kind === "feature") chooseEntity(feature.id,"globe");
}
function renderRail() {
  $("app").classList.toggle("rail-compact",state.collapsed);
  $("app").classList.toggle("rail-expanded",localSetting("rail","") === "open" && !state.collapsed);
  $("rail-toggle").setAttribute("aria-expanded",String(!state.collapsed));
  let group = "";
  $("rail").innerHTML = Object.entries(routes).map(([id,[label,name,section]]) => {
    const heading = group === section ? "" : `<p class="rail-heading">${section}</p>`;
    group = section;
    return heading + `<button type="button" data-view="${id}" title="${label}" aria-label="${label}"
     class="rail-button ${id === "settings" ? "settings-rail" : ""}" ${id === state.view ? 'aria-current="page"' : ""}>
     ${icon(name)}<span>${label}</span></button>`;
  }).join("");
}
function renderTools() {
  const shared = state.snapshot;
  const useFilters = ["globe","feed","entities","graph"].includes(state.view)&&(state.view!=="feed"||state.replayFeed);
  const filters = useFilters ? `<select id="domain-select" aria-label="Domain">${options([["","All domains"],
       ...(shared?.domains || []).map(id => [id,domain(id)])],state.domain)}</select>
     <select id="region-select" aria-label="Region">${options([["","World"],...Object.entries(regionLabels)],state.region)}</select>` : "";
  const counts = state.view === "globe" && shared ? `<span class="count-chip">${shared.events.length} events</span>` : "";
  $("workspace-tools").innerHTML = counts + filters +
    (shared && ["feed","globe"].includes(state.view)?action("action","changes","What changed?","timeline"):"") +
    (state.view !== "investigate" ? viewButton("investigate","Ask ATLAST","ask","primary") : "") +
    `<button type="button" data-action="inspect" class="icon-button" aria-controls="inspector-panel"
       aria-expanded="${state.inspector}" aria-label="${state.inspector ? "Hide" : "Show"} context inspector"
       title="${state.inspector ? "Hide" : "Show"} inspector">${icon("panel")}</button>`;
}
const renderers = {feed:feedView,locations:locationsView,entities:entitiesView,graph:graphView,
  investigate:analystView,scenario:scenarioView,decisions:decisionsView,sources:sourceView,settings:settingsView};
function renderContent({focusFilter=false}={}) {
  const pane = $("view-content");
  const mapView = state.view === "globe";
  show($("map-frame"),mapView);
  show(pane,!mapView);
  $("stage").classList.toggle("inspector-closed",!state.inspector);
  $("inspector").innerHTML = inspector(state);
  if (mapView) {
    $("city-street-map")?.replaceChildren();
    $("map-context").innerHTML = mapContext(state);
    ensureMap();
  } else {
    const previousScroll = state.view === latestView ? pane.scrollTop : 0;
    if (!state.snapshot && state.loadError && !["settings","sources","locations"].includes(state.view)) {
      pane.innerHTML = empty(state.loadError);
    } else {
      pane.innerHTML = renderers[state.view](state);
    }
    pane.scrollTop = previousScroll;
    if (focusFilter) {
      const filter = pane.querySelector("[data-filter]");
      if (filter) {
        filter.focus();
        filter.setSelectionRange(filter.value.length,filter.value.length);
      }
    }
  }
  const key=[state.view,state.place?.id,state.event,state.entity,state.boundary?.id].join("/");
  if(latestView!==state.view)enter($("stage"),"studio-arrive");
  if(key!==latestSelection){
    $("inspector-panel").scrollTop=0;
    enter($("inspector"),"studio-select");
    latestSelection=key;
  }
  latestView = state.view;
}
function render({focusFilter=false}={}) {
  const previouslyFocused = document.activeElement?.id;
  const current = routes[state.view];
  $("view-title").textContent = current[0];
  $("view-group").textContent = current[2];
  $("top-date").textContent = day(state.cutoff) || "Starting";
  const isNews=state.view==="feed"&&!state.replayFeed||state.view==="investigate"&&state.askNews;
  $("mode").textContent = isNews?"Reports":state.latest ? "Latest cached" : "Replay";
  if(isNews){
    $("top-date").textContent="7 days";
    $("timeline").hidden=true;
    $("time-toggle").setAttribute("aria-expanded","false");
    if(playTimer)stopPlayback();
  }
  $("time-toggle").disabled=!!isNews;
  $("time-toggle").title=isNews?"Public reports from the last seven days":"Show or hide historical playback";
  const usable = state.sources.some(source => ["healthy","fresh","fresh-cache","ready"].includes(source.state || source.status));
  $("status-dot").className = `signal-dot ${usable ? "good" : ""}`;
  renderRail();
  renderTools();
  renderContent({focusFilter});
  renderTimeline();
  if (["domain-select","region-select","role-select","speed-select","scrubber"].includes(previouslyFocused)) {
    $(previouslyFocused)?.focus({preventScroll:true});
  }
}
function setView(view,{save=true,focus=false}={}) {
  if (!Object.hasOwn(routes,view)) return;
  if (view !== state.view) $("toast").hidden = true;
  if(view==="investigate"&&state.view!=="investigate"){
    state.reportCountry=state.boundary||null;
    state.askNews=!!state.boundary||!(state.event||state.entity||state.place);
    stopQuestion();
  }
  if(view==="feed"&&state.boundary&&!state.replayFeed)state.filterCountry=state.boundary.name;
  if(view!=="globe" && state.boundary){ state.boundary=null; atlasMap?.reset();syncMap(); }
  state.view = view;
  state.filter = view==="feed"&&state.filterCountry?state.filterCountry:"";state.filterCountry="";
  state.formError = "";
  if (view === "scenario" && !state.simulation) state.formError = "";
  if(view==="feed"&&!state.replayFeed&&Date.now()-lastFeedCheck>300000)refreshReports();
  if (view === "sources") refreshSources();
  if (view === "globe" && state.place) focusMap(state.place,state.place.type === "city" ? "city" : "country");
  render();
  if (save) saveView();
  if (focus) $("workspace").focus({preventScroll:true});
}
async function loadSnapshot({rebase=false}={}) {
  snapshotRequest?.abort();
  const controller = new AbortController();
  snapshotRequest = controller;
  try {
    const data = await fetchJSON("/api/world",scope(),controller.signal);
    if (controller.signal.aborted) return;
    state.snapshot = data;
    syncNews(data);
    state.cutoff = data.cutoff;
    if (state.event && !data.events.some(row => row.id === state.event)) state.event = "";
    if (state.entity && !data.entities.some(row => row.id === state.entity)) state.entity = "";
    if (!state.overview || rebase) {
      state.overview = data;
      eventTimeline = data.events.map(row => Date.parse(row.available_at)).filter(Number.isFinite);
      const current = Date.parse(data.cutoff);
      timelineEnd = Math.max(current,...eventTimeline);
      timelineStart = Math.min(current - 7*86400000,...eventTimeline);
    }
    state.loadError = "";
    syncMap();
    if (state.place) loadBriefing(state.place.id);
    render();
    performance.mark("atlas-intelligence-ready");
  } catch (error) {
    if (error.name === "AbortError") return;
    state.loadError = error.message;
    if (state.place) state.locationError = error.message;
    notify(error.message);
    render();
  }
}
async function refreshSources() {
  try {
    const result = await fetchJSON("/api/v3/source-health");
    state.sources = result.providers || [];
    if (state.view === "sources") renderContent();
    $("status-dot").classList.toggle("good",state.sources.some(row => ["healthy","fresh","fresh-cache","ready"].includes(row.state || row.status)));
  } catch {
    if (state.view === "sources") notify("Local cache health could not be read.");
  }
}
function lookupPlace(id) {
  for (const country of state.catalog?.countries || []) {
    if (country.id === id) return [country,country];
    const city = country.cities?.find(item => item.id === id);
    if (city) return [city,country];
  }
  return [null,null];
}
let peerRequest;
function resetPeer() {
  peerRequest?.abort();
  state.peerData = null;
  state.peerError = "";
}
async function compareCity(id) {
  resetPeer();
  state.peer = id;
  if (state.view === "locations") renderContent();
  if (!id || !state.briefing) return;
  const controller = peerRequest = new AbortController();
  try {
    const data = await fetchJSON("/api/locations/briefing",{location:id,cutoff:state.cutoff},controller.signal);
    if (controller.signal.aborted) return;
    if (data.location.id !== id || data.cutoff !== state.briefing?.cutoff) throw Error("Replay times differ. Select the city again.");
    state.peerData = data;
  } catch(error) {
    if (controller.signal.aborted) return;
    state.peerError = error.message;
  }
  if (state.view==="locations") renderContent();
}
document.addEventListener("change",event=>{
  if (event.target.id==="compare-city") compareCity(event.target.value);
});
async function loadBriefing(id) {
  resetPeer();
  locationRequest?.abort();
  const controller = new AbortController();
  locationRequest = controller;
  try {
    const result = await fetchJSON("/api/locations/briefing",{location:id,cutoff:state.cutoff},controller.signal);
    if (controller.signal.aborted || state.place?.id !== id) return;
    state.briefing = result;
    if (state.peer) compareCity(state.peer);
    state.locationError = "";
    if (["globe","locations","investigate"].includes(state.view)) renderContent();
  } catch (error) {
    if (error.name === "AbortError" || state.place?.id !== id) return;
    state.locationError = error.message;
    if (state.view === "locations") renderContent();
  }
}
function choosePlace(id,view) {
  const [place,country] = lookupPlace(id);
  if (!place) return;
  state.boundary=null;
  if (state.place?.id !== id) stopQuestion();
  state.briefing = null;
  state.locationError = "";
  state.event = "";
  state.entity = "";
  state.place = place;
  state.country = country;
  state.simulation = null;
  state.peer = "";
  state.locationTab = "all";
  state.inspector = true;
  setView(view || (state.view === "globe" ? "globe" : "locations"));
  focusMap(place,place.type === "city" ? "city" : "country");
  syncMap();
  loadBriefing(id);
}
function chooseEvent(id,view) {
  const row = state.snapshot?.events.find(item => item.id === id);
  if (!row) return;
  state.boundary=null;
  if (state.event !== id) stopQuestion();
  state.place = null;
  state.briefing = null;
  state.entity = "";
  if (state.event !== id) state.simulation = null;
  state.event = id;
  state.inspector = true;
  setView(view || (["globe","feed"].includes(state.view) ? state.view : "globe"));
  syncMap();
  if (state.view === "globe") focusMap(row,"region");
}
function chooseEntity(id,view="entities") {
  const record = state.snapshot?.entities.find(item => item.id === id);
  if (!record) return;
  stopQuestion();
  state.boundary=null;
  state.entity = id;
  state.event = "";
  state.place = null;
  state.inspector = true;
  setView(view);
  syncMap();
  if (view === "globe") focusMap(record,"city");
}
function filterScope(kind,value) {
  state[kind] = value;
  state.event = "";
  state.entity = "";
  state.simulation = null;
  clearScopedData();
  currentLoad = loadSnapshot();
  saveView();
}
function clearScopedData() {
  resetPeer();
  state.snapshot = null;
  syncNews(null);
  state.briefing = null;
  state.loadError = "";
  state.locationError = "";
  locationRequest?.abort();
  stopQuestion();
  syncMap();
  render();
}
function clearSelection(kind) {
  state[kind] = "";
  if (kind === "place") {
    resetPeer();
    state.peer = "";
    state.place = null;
    state.briefing = null;
    state.country = null;
  }
  stopQuestion();
  syncMap();
  if (state.view === "globe") atlasMap?.reset();
  render();
  saveView();
}
let lastFeedCheck=0;
async function refreshReports(){
  if(state.loadingReports)return;
  state.loadingReports=true;lastFeedCheck=Date.now();
  state.reportStatus="Checking public sources…";
  if(state.view==="feed")renderContent();
  await syncNews.refresh();
}
async function askNews(query,signal){
  let country=state.reportCountry;
  const normalized=" "+query.toLowerCase().replace(/[^\p{L}]+/gu," ")+" ";
  if(!boundaries.size){const geo=await fetchJSON("/static/v3-earth.json",{},signal);boundaries=countryIndex(geo)}
  const names=[...boundaries.values()].sort((a,b)=>b.name.length-a.name.length);
  const named=names.find(c=>normalized.includes(" "+c.name.toLowerCase()+" "));
  if(named)country=named;
  if(/\b(usa|united states|u\.s\.)/i.test(query))country=names.find(c=>c.code==="USA")||country;
  if(country)state.reportCountry=country;
  if(country){
    const response=await fetch("/api/brief",{method:"POST",signal,body:new URLSearchParams({code:country.code,csrf})});
    const sample=await response.json();
    if(!sample.rows?.length)return {status:"abstained",answer:sample.error||"No public headlines returned for "+country.name+"."};
    const rows=sample.rows.map(r=>({...r,seen_at:new Date(r.at*1000).toISOString(),country:country.name,
      topic:sample.groups.find(g=>g.indices.includes(sample.rows.indexOf(r)))?.topic}));
    state.countrySample={name:country.name,rows};
    await syncNews.read();
    const result=newsAnswer(query.toLowerCase().replace(country.name.toLowerCase(),"").replace(/\busa\b/g,""),rows,country.name);
    if(sample.error)result.answer=sample.error+" "+result.answer;
    return result;
  }
  if(!state.reports?.length||Date.now()-lastFeedCheck>300000)await refreshReports();
  return newsAnswer(query,state.reports||[]);
}
async function ask(question) {
  const query = question.trim();
  if (!query || state.asking) return;
  questionRequest?.abort();
  const controller = new AbortController();
  questionRequest = controller;
  state.answer=null;state.question = query;
  state.asking = true;
  state.askError = "";
  state.view = "investigate";
  render();
  saveView();
  try {
    const place = state.place?.id;
    const record = state.snapshot?.entities.find(row => row.id === state.entity);
    const result = state.askNews ? await askNews(query,controller.signal) : place ? await fetchJSON("/api/locations/analyst",{location:place,cutoff:state.cutoff,q:query},controller.signal) :
      await fetchJSON("/api/world/analyst",scope({q:query,event:state.event,entity:state.entity,
        source:["document","evidence","observation"].includes(record?.kind) ? record.id : "",thread:state.thread || ""}),controller.signal);
    if (controller.signal.aborted) return;
    state.answer = result;
    state.thread = result?.thread || "";
  } catch (error) {
    if (error.name === "AbortError") return;
    state.askError = error.message;
  } finally {
    if (!controller.signal.aborted) {
      state.asking = false;
      if (state.view === "investigate"){render();document.querySelector(".answer")?.scrollIntoView({block:"nearest"})}
    }
  }
}
let scenarioRequest=0;
async function runScenario(event,model,values={}) {
  if (!event || !model) return;
  if (state.event !== event) chooseEvent(event,"scenario");
  else setView("scenario");
  const request=++scenarioRequest;
  const captured = {event,cutoff:state.cutoff};
  try {
    const data = await fetchJSON("/api/world",scope({event,model,...values}));
    if (state.event !== captured.event || state.cutoff !== captured.cutoff) return;
    if(request!==scenarioRequest)return;
    const previous=state.simulation;
    state.lastResult=previous?.model_id===model?previous:null;
    state.simulation = data.scenario;
    state.formError = "";
  } catch (error) {
    if(request!==scenarioRequest||state.event!==event||state.cutoff!==captured.cutoff)return;
    state.formError = error.message;
  }
  if (state.view === "scenario") renderContent();
}
async function mutation(path,body,nextView) {
  if (state.mutating) return;
  state.mutating = true;
  state.formError = "";
  const extras = {csrf,cutoff:state.cutoff,role:state.role};
  if (path !== "import") extras.request_id = crypto.randomUUID();
  for (const name of ["event","domain","region"]) if (state[name]) extras[name] = state[name];
  if (body instanceof FormData) {
    for (const [key,value] of Object.entries(extras)) body.set(key,value);
  } else {
    body = new URLSearchParams({...body,...extras});
  }
  try {
    const response = await fetch(`/world/${path}`,{method:"POST",body});
    if (!response.ok) throw new Error((await response.text()).trim().slice(0,300) || "The local action failed.");
    await loadSnapshot();
    setView(nextView);
    notify(path === "import" ? "Registry package validated and recorded." : "Exercise record saved.");
  } catch (error) {
    state.formError = error.message;
    notify(error.message);
    renderContent();
  } finally {
    state.mutating = false;
  }
}

function timelineStops() {
  return [...new Set([...eventTimeline,timelineEnd])].filter(Number.isFinite).sort((a,b)=>a-b);
}
async function changeCutoff(value,{rebase=false}={}) {
  const instant = typeof value === "number" ? value : Date.parse(value);
  if (!Number.isFinite(instant)) return notify("Choose a valid UTC cutoff.");
  state.cutoff = new Date(instant).toISOString();
  state.latest = rebase;
  state.simulation = null;
  clearScopedData();
  saveView();
  renderTimeline();
  currentLoad = loadSnapshot({rebase});
  await currentLoad;
}
function stepInTime(direction,{loop=false}={}) {
  const stops = timelineStops();
  const current = Date.parse(state.cutoff);
  const next = direction > 0 ? stops.find(value=>value>current) : stops.findLast(value=>value<current);
  const target = next ?? (loop ? stops[0] : undefined);
  if (target !== undefined) changeCutoff(target);
  return next !== undefined;
}
function stopPlayback() {
  window.clearTimeout(playTimer);
  playTimer = undefined;
  renderTimeline();
}
function togglePlayback() {
  if (playTimer) return stopPlayback();
  const tick = async () => {
    if (document.hidden || !stepInTime(1)) return stopPlayback();
    await currentLoad;
    if (playTimer) playTimer = window.setTimeout(tick,1000/playSpeed);
  };
  const atEnd = Date.parse(state.cutoff) >= timelineEnd;
  if (atEnd) stepInTime(1,{loop:true});
  playTimer = window.setTimeout(tick,1000/playSpeed);
  renderTimeline();
}
function renderTimeline() {
  const current = Date.parse(state.cutoff);
  const first = timelineStart || current || Date.UTC(2025,3,1);
  const last = timelineEnd || (current || first) + 86400000;
  const span = Math.max(last-first,1);
  const progress = Math.max(0,Math.min(1000,Math.round((current-first)*1000/span))) || 0;
  const bars = Array(38).fill(0);
  for (const row of state.snapshot?.events || []) {
    const at = Date.parse(row.available_at);
    if (!Number.isFinite(at) || at > current) continue;
    const bin = Math.max(0,Math.min(37,Math.floor((at-first)*38/span)));
    bars[bin] += 1;
  }
  const density = bars.map((count,i)=>`<button type="button" class="${count ? "filled" : ""} ${count > 1 ? "several" : ""}
       ${count > 3 ? "dense" : ""} ${Math.floor(progress*38/1001) === i ? "near" : ""}" data-bucket="${i}"
       title="${count} records · ${day(new Date(first+span*i/38).toISOString())}" tabindex="-1" aria-hidden="true"></button>`).join("");
  $("timeline").innerHTML = `<div class="time-control">
    <button type="button" class="icon-button" data-action="back" aria-label="Previous replay checkpoint" title="Previous checkpoint">${icon("prev")}</button>
    <button type="button" class="icon-button" data-action="play" aria-label="${playTimer ? "Pause" : "Play"} timeline" title="${playTimer ? "Pause" : "Play"}">${icon(playTimer ? "pause" : "play")}</button>
    <button type="button" class="icon-button" data-action="next" aria-label="Next replay checkpoint" title="Next checkpoint">${icon("next")}</button>
    <select id="speed-select" aria-label="Playback speed">${options([["1","1×"],["2","2×"],["4","4×"]],String(playSpeed))}</select></div>
    <div class="time-scrubber"><label for="scrubber"><span>Replay timeline</span><span class="mono" id="time-label">${esc(clock(state.cutoff))}</span></label>
      <div class="density" aria-hidden="true">${density}</div>
      <input type="range" id="scrubber" min="0" max="1000" step="1" value="${progress}">
    </div><form id="date-form" class="date-form"><label>UTC cutoff
     <input name="cutoff" type="datetime-local" value="${esc(state.cutoff.slice(0,16))}" required></label>
     <div class="actions"><button class="icon-button" aria-label="Apply date and time" title="Apply cutoff">${icon("check")}</button>
     <button type="button" class="icon-button" data-action="latest" aria-label="Read latest cached evidence" title="Latest cached">
       ${icon("clock")}</button></div></form>`;
}
function updateViewMetadata() {
  $("rail-toggle").innerHTML = icon("menu");
  $("search-icon").innerHTML = icon("search");
  $("quick-settings").innerHTML = icon("settings");
  $("map-key").innerHTML = '<span class="metric"><span class="signal-dot"></span> Public event</span><span class="metric"><span class="signal-dot warn"></span> Exercise</span>';
  document.documentElement.dataset.theme = state.theme;
}
function theme(value) {
  state.theme = validTheme(value);
  setSetting("theme",state.theme);
  document.documentElement.dataset.theme = state.theme;
  atlasMap?.setTheme(state.theme);
  render();
}
function candidates(term) {
  const list = [];
  const matches = text => !term || text.toLowerCase().includes(term);
  for (const [id,[label,name,group]] of Object.entries(routes)) {
    if (matches(label) || matches(group+" "+label)) list.push({id,label,hint:"Workspace",kind:"view",name});
  }
  for (const country of state.catalog?.countries || []) {
    for (const place of [country,...(country.cities || [])]) {
      if (matches(place.name) || matches(country.name+ " " +place.name)) list.push({
        id:place.id,label:place.name,kind:"location",name:"pin",hint:place.country_id ? country.name : "Country"});
    }
  }
  for (const event of state.snapshot?.events || []) {
    if (matches(event.name + " " + event.id + " " + domain(event.domain))) list.push({id:event.id,label:event.name,kind:"event",hint:"Event",name:"activity"});
  }
  for (const entity of state.snapshot?.entities || []) {
    if (entity.kind !== "event" && matches([entity.name,entity.id,...(entity.aliases||[])].join(" "))) {
      list.push({id:entity.id,label:entity.name,kind:"entity",hint:"Record",name:"boxes"});
    }
  }
  if(term)for(const item of boundaries.values()){
    if(!lookupPlace(item.id)[0] && matches(item.name+" "+item.code))
      list.push({id:item.id,label:item.name,kind:"boundary",name:"globe",hint:"Country map"});
  }
  const query = term.trim();
  if(query.length>=2&&atlasMap?.field)list.push(...atlasMap.field.subdivisions(query));
  if (!query) return list.slice(0,16);
  const compare = item => item.label.toLowerCase() === query ? 0 :
    item.label.toLowerCase().startsWith(query) ? 1 : item.kind === "record" ? 3 : 2;
  return list.sort((a,b)=>compare(a)-compare(b)).slice(0,24);
}
function searchResults() {
  const query = $("search-input").value.trim().toLowerCase();
  $("search-results").innerHTML = candidates(query).map(item =>
    `<button type="button" data-find-kind="${item.kind}" data-find-id="${esc(item.id)}">
      ${icon(item.name)}<span>${esc(item.label)}</span><small>${esc(item.hint)}</small></button>`).join("") || empty("No visible records match this query.");
}
function openSearch() {
  const dialog = $("search-dialog");
  if(!atlasMap&&!mapPending)ensureMap();
  if (!dialog.open) {
    $("search-input").value = "";
    searchResults();
    dialog.showModal();
  }
  $("search-input").focus();
}
function selectSearch(kind,id) {
  $("search-dialog").close();
  if(kind==="subdivision"){
    if(state.view!=="globe")setView("globe");
    const [code,index]=id.split(":");atlasMap?.field?.explore(code,index);
  }
  else if(kind==="boundary") chooseBoundary(boundaries.get(id));
  else if (kind === "event") chooseEvent(id,"globe");
  else if (kind === "entity") chooseEntity(id);
  else if (kind === "location") choosePlace(id,"globe");
  else setView(id,{focus:true});
}
$("search-open").addEventListener("click",openSearch);
$("search-input").addEventListener("input",searchResults);
$("search-dialog").addEventListener("keydown",event => {
  const choices = [...$("search-results").querySelectorAll("button")];
  const at = choices.indexOf(document.activeElement);
  if (!choices.length) return;
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    const next = event.key === "ArrowDown" ? at + 1 : at < 1 ? choices.length - 1 : at - 1;
    choices[next % choices.length].focus();
  } else if (event.key === "Enter" && document.activeElement === $("search-input")) {
    event.preventDefault();
    choices[0].click();
  }
});
$("rail-toggle").addEventListener("click",() => {
  state.collapsed = !state.collapsed;
  setSetting("rail",state.collapsed ? "compact" : "open");
  renderRail();
});
let comparison;
function comparePeriods(days=30){
  if(!state.snapshot)return;
  stopPlayback();
  comparison=deltaReport(state.snapshot,days);
  const panel=$("changes");
  panel.innerHTML=deltaView(comparison);
  if(!panel.open)panel.showModal();
  panel.querySelector('[aria-pressed="true"]').focus();
}
$("changes").onclick=event=>{
  const btn=event.target.closest("button");
  if(!btn)return;
  const data=btn.dataset;
  if(data.window)comparePeriods(Number(data.window));
  else if(data.locate){$("changes").close();chooseEvent(data.locate,state.snapshot.events.find(r=>r.id===data.locate)?.coordinates?"globe":"feed")}
  else if("dismiss" in data)$("changes").close();
  else if("export" in data){
    const link=document.createElement("a");
    link.download="ATLAST-"+comparison.cutoff.slice(0,10)+"-"+comparison.days+"d.json";
    link.href=URL.createObjectURL(new Blob([JSON.stringify(comparison,null,2)],{type:"application/json"}));
    link.click();setTimeout(()=>URL.revokeObjectURL(link.href),3000);
  }
};
const workspaceActions = {
  async "run-local"(){
    const answer=state.answer;
    if(!state.askNews||!answer?.citations?.length||answer.localBrief?.status==="running")return;
    const question=state.question.slice(0,420);
    const links=answer.citations.slice(0,6).map(r=>r.url).filter(Boolean);
    const body=new URLSearchParams({csrf,question,links:JSON.stringify(links)});
    while(body.toString().length>8192&&links.length){
      links.pop();
      body.set("links",JSON.stringify(links));
    }
    answer.localBrief={status:"running"};
    renderContent();
    try{
      const response=await fetch("/api/intelligence",{method:"POST",body});
      if(!response.ok)throw Error();
      answer.localBrief=await response.json();
    }catch{answer.localBrief={status:"unavailable"}}
    if(state.answer===answer&&state.view==="investigate"&&state.askNews)renderContent();
  },
  async "load-fx"(){
    if(state.fx?.loading)return;
    const update=fx=>{
      state.fx=fx;
      if($("desk-fx"))$("desk-fx").innerHTML=fxView(fx);
    };
    update({loading:true,message:"Checking ECB…"});
    try{
      const response=await fetch("/api/economic/fx",{method:"POST",body:new URLSearchParams({csrf})});
      if(!response.ok)throw Error();
      update({...await response.json(),message:"No ECB observations available."});
    }catch{update({message:"Could not check the ECB rate. Try again later."})}
  },
  "country-feed"(){
    state.replayFeed=false;
    state.filterCountry=state.reportCountry?.name;
    setView("feed");
  },
  "open-desk"(){$("wire").click()},
  "more-reports"(){state.limit=(state.limit||40)+40;renderContent()},
  "refresh-reports"(){refreshReports()},
  "show-replay"(){state.replayFeed=true;state.filter="";render()},
  "show-current"(){state.replayFeed=false;state.filter="";render();refreshReports()},
  "ask-reports"(){setView("investigate");stopQuestion();state.askNews=true;render()},
  "ask-registry"(){stopQuestion();state.askNews=false;render()},
  "global-news"(){stopQuestion();state.reportCountry=null;render()},
  changes(){comparePeriods()},
  "brief-country"(){atlasMap?.field?.brief()},
  "clear-boundary"(){resetSelection();atlasMap?.reset()},
  "fit-boundary"(){if(state.boundary)focusMap(state.boundary,state.boundary.frameZoom||"country")},
  "boundary-news"(){if(state.boundary)$("inbox").dispatchEvent(new CustomEvent("country-news",{detail:state.boundary.name}))},
  inspect() { state.inspector = !state.inspector; render(); },
  "clear-event"() { clearSelection("event"); },
  "clear-place"() { clearSelection("place"); },
  "graph-up"() { state.direction="upstream"; renderContent(); },
  "graph-down"() { state.direction="downstream"; renderContent(); },
  "graph-clear"() { state.event=""; clearSelection("entity"); },
  "all-exercises"() { state.simulation=null; clearSelection("event"); },
  "all-decisions"() { clearSelection("event"); },
  back() { stopPlayback(); stepInTime(-1); },
  next() { stopPlayback(); stepInTime(1); },
  play() { togglePlayback(); },
  latest() { stopPlayback(); changeCutoff(Date.now(),{rebase:true}); },
  retry() { currentLoad = loadSnapshot(); },
};
document.addEventListener("click",event => {
  const row = event.target.closest("button");
  if (!row) return;
  const data = row.dataset;
  if(data.report){
    const row=state.reports.find(r=>r.id===data.report);if(!row)return;
    workspaceActions["ask-reports"]();state.reportCountry=null;
    state.question=row.title;
    state.answer=newsAnswer(row.title,state.reports);
    if(state.answer.status==="reported"){
      const selected={...row,available_at:row.seen_at};
      state.answer.citations=[selected,...state.answer.citations.filter(r=>r.id!==row.id)];
      state.answer.answer="Selected headline from "+row.source+". "+state.answer.answer;
    }
    renderContent();return;
  }
  if (data.findKind) selectSearch(data.findKind,data.findId);
  else if (data.theme) theme(data.theme);
  else if (data.view) setView(data.view,{focus:row.classList.contains("rail-button")});
  else if (data.streetCity && data.streetCity===state.place?.id && state.view==="locations") {
    const host = $("city-street-map");
    if (!host) return;
    stopPlayback();
    const content = host.hidden ? streetFrame(state.place) : "";
    host.innerHTML = content;
    host.hidden = !content;
    row.setAttribute("aria-expanded", String(Boolean(content)));
    row.querySelector("span").textContent = content ? "Close map" : "Street map";
  }
  else if (data.pinCity) {
    const id = data.pinCity;
    state.pins = state.pins.includes(id) ? state.pins.filter(x=>x!==id) : [...state.pins,id];
    setSetting("pins",state.pins.join(","));
    renderContent();
    document.querySelector("[data-pin-city]")?.focus();
  }
  else if (data.location) choosePlace(data.location);
  else if (data.locationTab) { state.locationTab=data.locationTab; renderContent(); }
  else if (data.event) chooseEvent(data.event);
  else if (data.entity) chooseEntity(data.entity);
  else if (data.graph) chooseEntity(data.graph,"graph");
  else if (data.provider) { state.provider = data.provider; state.inspector = true; render(); }
  else if (data.exercise) runScenario(data.exercise,data.model);
  else if (data.question) ask(data.question);
  else if (data.bucket && timelineStart) {
    stopPlayback();
    changeCutoff(timelineStart + (timelineEnd-timelineStart)*Math.min((+data.bucket+1)/38,1));
  } else if (data.action && Object.hasOwn(workspaceActions,data.action)) workspaceActions[data.action]();
});
document.addEventListener("input",event => {
  const input = event.target;
  if(input.matches("[data-cost]")){
    const box=input.closest("details");
    const impact=costImpact(...Array.from(box.querySelectorAll("[data-cost]"),el=>el.valueAsNumber));
    const usd=new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"});
    box.querySelector("output").textContent=impact
      ? "Modeled cost "+usd.format(impact.total)+" · Change "+(impact.change>0?"+":"")+usd.format(impact.change)
      : "Use a base from 0 to 1 trillion and percentages between −100 and 100.";
    return;
  }
  if (input.matches("[data-filter]")) {
    state.filter = input.value;
    renderContent({focusFilter:true});
  } else if (input.id === "scrubber" && timelineStart) {
    $("time-label").textContent = clock(new Date(timelineStart+(timelineEnd-timelineStart)*Number(input.value)/1000).toISOString());
  }
});
document.addEventListener("change",event => {
  const input = event.target;
  if(input.id==="area-quick"&&input.value!==""&&state.boundary){
    const code=state.boundary.code,index=input.value;input.value="";
    atlasMap?.field?.explore(code,index);
  }
  else if (input.id === "domain-select") filterScope("domain",input.value);
  else if (input.id === "region-select") filterScope("region",input.value);
  else if (input.id === "role-select") {
    state.role = input.value;
    setSetting("role",state.role);
    renderContent();
  } else if (input.id === "speed-select") {
    const wasPlaying = Boolean(playTimer);
    stopPlayback();
    playSpeed = Number(input.value);
    if (wasPlaying) togglePlayback();
    else renderTimeline();
  } else if (input.id === "scrubber" && timelineStart) {
    const requested = timelineStart+(timelineEnd-timelineStart)*Number(input.value)/1000;
    stopPlayback();
    changeCutoff(requested);
  }
});
document.addEventListener("submit",event => {
  const form = event.target;
  if (form.closest("dialog")) return;
  event.preventDefault();
  const data = new FormData(form);
  const values = Object.fromEntries(data);
  if (form.id === "ask-form") ask(values.question || "");
  else if (form.id === "scenario-form") runScenario(state.event,form.dataset.model,values);
  else if (form.id === "interpretation-form") {
    const interpretation = state.answer?.calculation?.interpretation || state.answer?.interpretation;
    const catalogEvent = state.snapshot?.events.find(event => event.attributes?.scenario_models?.includes(form.dataset.model));
    runScenario(state.event || interpretation?.event_id || catalogEvent?.id,form.dataset.model,values);
  } else if (form.id === "proposal-form" && state.simulation) {
    const inputs = Object.fromEntries(Object.entries(state.simulation.inputs).map(([field,value])=>[`x_${field}`,value]));
    mutation("propose",{...values,...inputs,model:state.simulation.model_id},"decisions");
  } else if (form.dataset.form === "review" || form.dataset.form === "outcome") {
    mutation(form.dataset.form,{...values,proposal:form.dataset.proposal},"decisions");
  } else if (form.id === "import-form") mutation("import",data,"feed");
  else if (form.id === "date-form") {
    stopPlayback();
    changeCutoff(values.cutoff ? values.cutoff+"Z" : "");
  }
});
document.addEventListener("keydown",event => {
  if ($("inbox").open || $("changes").open) return;
  const editing = event.target.matches("input,textarea,select,[contenteditable]");
  if (((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") || (!editing && event.key === "/")) {
    event.preventDefault();
    openSearch();
  }
  if (event.altKey && ["ArrowLeft","ArrowRight"].includes(event.key) && !editing) {
    event.preventDefault();
    stopPlayback();
    stepInTime(event.key === "ArrowLeft" ? -1 : 1);
  }
});
document.addEventListener("visibilitychange",() => { if (document.hidden && playTimer) stopPlayback(); });
const splitter = $("resize-inspector");
function resizeInspector(width) {
  const size = Math.max(260,Math.min(Math.floor(window.innerWidth*.45),width));
  $("app").style.setProperty("--inspector-w",`${size}px`);
}
splitter.addEventListener("pointerdown",event => splitter.setPointerCapture(event.pointerId));
splitter.addEventListener("pointermove",event => {
  if (splitter.hasPointerCapture(event.pointerId)) resizeInspector(window.innerWidth-event.clientX);
});
splitter.addEventListener("keydown",event => {
  if (!["ArrowLeft","ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  resizeInspector($("inspector-panel").clientWidth+(event.key === "ArrowLeft" ? 20 : -20));
});
if(state.view==="investigate")state.askNews=!(state.event||state.entity||initial.get("location"));
updateViewMetadata();
render();
if(state.view==="feed")refreshReports();
performance.mark("atlas-shell-ready");
(async () => {
  const [snapshot,catalog,sources] = await Promise.allSettled([loadSnapshot(),fetchJSON("/api/locations"),refreshSources()]);
  if (catalog.status === "fulfilled") state.catalog = catalog.value;
  else if (state.view === "locations") notify("The location catalog could not load.");
  if (initial.get("location") && state.catalog) choosePlace(initial.get("location"),state.view);
  else {
    render();
    syncMap();
  }
  if (state.view === "globe" && state.event) {
    const event = state.snapshot?.events.find(row=>row.id === state.event);
    if (event) focusMap(event,"region");
  }
  performance.mark("atlas-workbench-ready");
})();

$("time-toggle").onclick=()=>{
  const panel=$("timeline");
  panel.hidden=!panel.hidden;
  $("time-toggle").setAttribute("aria-expanded",String(!panel.hidden));
  if(panel.hidden && playTimer)stopPlayback();
};

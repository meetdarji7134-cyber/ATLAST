"""Build an offline, self-contained motion study from the same map used by the workbench."""
import json,base64
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S = ROOT/"static"


def build():
    source = (S/"v3-map.js").read_text()
    source = source[:source.index("export async function createAtlasMap")]
    source=source.replace('import {fieldLayers} from "./field.js";',(S/"field.js").read_text().replace("export function fieldLayers","function fieldLayers"))
    source=source.replace('import {regionalMap} from "./detail.js";',(S/"detail.js").read_text().replace("export function regionalMap","function regionalMap"))
    source=source.replace("/static/mosaic.jpg","data:image/jpeg;base64,"+base64.b64encode((S/"mosaic.jpg").read_bytes()).decode())
    css = "\n".join((S/name).read_text() for name in ["v3-workbench.css","v3-map.css","studio.css","layers.css"])
    earth = (S/"v3-earth.json").read_text().replace("<",r"\u003c")
    earth=earth.rstrip()[:-1]+',"regions":'+(S/"regions.json").read_text().replace("<",r"\u003c")+"}"
    rows = json.loads((ROOT/"fixtures/world_registry.json").read_text())["entities"]
    events = [{key:r[key] for key in ("id","name","coordinates","available_at","kind","classification")}
              for r in rows if r["kind"]=="event" and r.get("coordinates") and r["classification"]=="public"]
    js = source+"\nconst geo="+earth+";\nconst reports="+json.dumps(events).replace("<",r"\u003c")+";\n"+"""
for(const key in geo.layers)geo.layers[key]=geo.layers[key].map(addRingBounds);
geo.urban=geo.urban.map(rings=>addRingBounds({rings}));
const headline=document.querySelector("h1"), caption=document.querySelector("#caption");
const picker=document.querySelector("#cases"),sourceLink=document.querySelector("#citation");
for(const row of reports)picker.add(new Option(row.name,row.id));
function overview(){picker.value="";sourceLink.hidden=true;headline.textContent="Global overview";caption.textContent="Drag to rotate · Select a country or public event"}
const scene = new AtlasMap(document.querySelector("#map-host"),geo,{
  theme:"dark",data:{events:reports},onReset:overview,
  onSelect:item=>{
    headline.textContent=item.name;
    picker.value=item.kind==="event"?item.id:"";
    const link=refById[item.id];
    sourceLink.hidden=!link;
    if(link)sourceLink.href=link;
    caption.textContent=item.kind==="event" ? "Replay · "+item.available_at.slice(0,10) : "Geographic view · Natural Earth";
  }
});
const refById="""+json.dumps({r["id"]:r["source_url"] for r in rows if r["kind"]=="event" and (r.get("source_url") or "").startswith("https://")}).replace("<",r"\u003c")+""";
overview();
picker.onchange=()=>{
  scene.stopTour();scene.field?.close();
  if(!picker.value){scene.reset(true);return}
  scene.selectFeature(scene.points.get(picker.value));
};
document.querySelector("#cuba").onclick=()=>{
  scene.stopTour();
  scene.selectFeature({id:"cuba",code:"CUB",name:"Cuba",kind:"country",coordinates:[-79.5,21.6]},Math.min(14,8*scene.width/scene.height));
};
"""
    return """<!doctype html><html lang="en" data-theme="dark"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ATLAST · Earth</title><style>"""+css+"""
body{display:grid;grid-template-rows:64px minmax(0,1fr) auto;height:100dvh;background:#101215}
body>header,body>footer{display:flex;align-items:center;justify-content:space-between;padding:12px 4vw;gap:12px}
#cases{max-width:min(46vw,360px);font-size:13px}#citation{font-size:13px;color:var(--selected)}
@media(max-width:630px){body>header small{display:none}body>footer{padding-block:10px;gap:6px}#cases{max-width:62vw}}
body>header{border-bottom:1px solid var(--border)}body>header b{letter-spacing:.22em;font-size:17px}
body>footer{border-top:1px solid var(--border);padding-block:22px;flex-wrap:wrap}
body>footer h1{font-weight:500;font-size:clamp(19px,2.4vw,32px)}small,#caption{color:var(--muted)}
#caption{margin-top:5px}main.map-frame{height:100%;min-height:0}
</style><body><header><b>ATLAST</b><small>5.1 · PUBLIC EVENT REPLAY</small><select aria-label="Explore a documented event" id="cases"><option value="">Explore events</option></select></header>
<main class="map-frame"><div id="map-host"></div></main>
<footer><div aria-live="polite"><h1>Global overview</h1><p id="caption"></p></div><a id="citation" target="_blank" rel="noopener noreferrer" hidden>Inspect source ↗</a><button class="action" id="cuba">Explore Cuba ↗</button></footer>
<script>"""+js+"</script></body></html>"


if __name__=="__main__":
    (ROOT/"ATLAST-5.1.html").write_text(build())

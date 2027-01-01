import json,subprocess,shutil,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import brief35
from tests.test_brief4 import NOW,feed,item
ROOT=Path(__file__).resolve().parents[1]

class Release45(unittest.TestCase):
    def test_screening(self):
        rows=[dict(title="Fuel outage "+str(i),source="Example",at=NOW-i,url=str(i)) for i in range(4)]
        digest=brief35.digest(rows,NOW,NOW,"updated")
        self.assertIn("Energy & utilities",digest["summary"]["spikes"])
        self.assertLessEqual(len(digest["summary"]["leads"]),3)
        self.assertEqual(brief35.digest(rows,NOW+86400,NOW+86400,"updated")["summary"]["spikes"],[])

    def test_first_seen(self):
        response=SimpleNamespace(status=200,body=feed(item("Weather", "https://example.org/1")))
        with patch.dict(brief35.cache,{},clear=True),patch('brief35._https',return_value=response),patch('brief35.time.time') as clock:
            clock.return_value=NOW
            brief35.reports("USA")
            clock.return_value=NOW+360
            self.assertEqual(brief35.reports("USA")["rows"][0]["first_seen"],NOW)

    def test_geometry(self):
        regions=json.loads((ROOT/'static/regions.json').read_text())
        codes={c["code"] for c in json.loads((ROOT/'static/v3-earth.json').read_text())["layers"]["110"]}
        codes.update(json.loads((ROOT/'static/field.js').read_text().split("const outlying=")[1].split(";")[0]))
        self.assertEqual(codes,set(regions))
        for rows in regions.values():
            for row in rows:
                x,y=row["center"]
                self.assertTrue(-180<=x<=180 and -90<=y<=90 and row["rings"])

    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_map_controls(self):
        subprocess.run(["node","--input-type=module","-e",r"""
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {regionalMap} from './static/detail.js';
import {runDifference} from './static/v3-views.js';
const ctx=new Proxy({},{get:()=>()=>{}});
const nodes={},urls=[];
class Node{
 constructor(){this.items=[];this.clientWidth=1000;this.clientHeight=620}
 setAttribute(){} append(...items){this.items.push(...items)}
 querySelector(s){return nodes[s]??=new Node()}
 querySelectorAll(){return ['hybrid','sat','street'].map(layer=>{const b=this.querySelector(layer);b.dataset={layer};return b})}
 focus(){} addEventListener(){} getContext(){return ctx} remove(){}
 showModal(){this.open=true}close(){this.open=false;this.onclose()}
}
let draw;
Object.assign(globalThis,{document:{createElement:()=>new Node()},devicePixelRatio:1,Image:class{set src(url){urls.push(url);this.onload()}},ResizeObserver:class{observe(){}disconnect(){}},requestAnimationFrame:cb=>{draw=cb;return 1},cancelAnimationFrame:()=>{}});
const row=JSON.parse(fs.readFileSync("static/regions.json")).USA.find(r=>r.name==="Arizona");
const host=new Node();
regionalMap(host,row,{code:"USA",name:"United States"},[],()=>{});
draw();draw();
assert(urls.some(u=>u.includes("World_Imagery")));assert(urls.some(u=>u.includes("Boundaries_and_Places")));
nodes['.detail-places'].items.find(b=>b.textContent==='Tempe').onclick();draw();
assert(urls.some(u=>u.includes('/tile/13/')));
nodes.street.onclick();const url=new URL(nodes.section.items.at(-1).src);
const [w,s,e,n]=url.searchParams.get('bbox').split(',').map(Number);
assert(w< -111.94 && e> -111.94 && s<33.425 && n>33.425);
nodes.sat.onclick();nodes['[data-plus]'].onclick();draw();
assert(urls.some(u=>u.includes('/tile/14/')));nodes['[data-close]'].onclick();
const sim=(budget,unmet)=>({inputs:{budget},model_id:"x",recommendation:"a",options:[{id:"a",label:"Stay",metrics:{unmet}}]});
assert(runDifference(sim(0,55),sim(100,30)).includes("-25"));
"""],cwd=ROOT,check=True)

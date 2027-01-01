"""End-to-end local HTTP contracts with external provider fixtures."""
import json,shutil,subprocess,unittest,os
from unittest.mock import patch
from pathlib import Path
from tests import test_v3_workbench as base
from providers5 import aircraft,cameras

class Release(unittest.TestCase):
    setUp=base.WorkbenchIntegration.setUp
    request=base.WorkbenchIntegration.request

    def test_fx(self):
        with patch("location_sources.refresh",return_value={"state":"fallback","records":[{"value":1.1},{"value":1.0}]}) as feed:
            self.request("/api/economic/fx",form={"csrf":"bad"},status=403)
            feed.assert_not_called()
            result=json.loads(self.request("/api/economic/fx",form={})[0])
            self.assertAlmostEqual(result["change_pct"],10)
            self.assertEqual(result["state"],"fallback")

    def test_route(self):
        result={"aircraft":{"mode_s":"ABC123","manufacturer":"Example","type":"A320"},
                "flightroute":{"callsign_icao":"XYZ23","origin":{"iata_code":"PHX"},"destination":{"iata_code":"SEA"}}}
        with patch("providers5.get",return_value={"response":result}) as fetch:
            params={"call":"XYZ23","hex":"abc123"}
            self.request("/api/aircraft",form=params|dict(csrf="invalid"),status=403)
            fetch.assert_not_called()
            route=json.loads(self.request("/api/aircraft",form=params)[0])
            self.assertEqual(route["origin"],"PHX")
            self.assertEqual(route["destination"],"SEA")
            self.assertEqual(route["model"],"Example A320")
            self.assertNotIn("origin",aircraft(dict(call="XYZ99",hex="abc123")))
            self.assertNotIn("model",aircraft(dict(call="XYZ23",hex="abc124")))

    def test_no_permissions(self):
        with patch.dict(os.environ,{"AZ511_KEY":""}),patch('providers5.get') as f:
            self.assertIn("AZ511_KEY",json.loads(self.request('/api/cameras',form={"area":"az"})[0])['error'])
            self.assertIn("error",aircraft({"hex":"../bad"}))
            f.assert_not_called()

    def test_road_images(self):
        sg=dict(camera_id="123",image="https://images.data.gov.sg/a.jpg",location=dict(longitude=103,latitude=1))
        with patch('providers5.get',return_value={"items":[{"cameras":[sg,dict(sg,image="https://example.org/a.jpg")]}]}):
            res=json.loads(self.request('/api/cameras',form={'area':'sg'})[0])
            self.assertEqual(len(res["rows"]),1)
        with patch.dict(os.environ,{"AZ511_KEY":"secret123"}),patch('providers5.get',return_value=[dict(Name="I-10",Latitude=33,Longitude=-112,Views=[{"Url":"https://az511.com/image/a"},{"Url":"https://az511.com/?key=secret123"}])]):
            self.assertEqual(len(cameras({"area":"az"})["rows"]),1)

    @unittest.skipUnless(shutil.which('node'),'Node required')
    def test_investigation(self):
        subprocess.run(['node','--input-type=module','-e',"""
import assert from "node:assert/strict";
import {newsAnswer,feedView,analystView} from "./static/v3-views.js";
const time=new Date().toISOString(),r={title:"Port closure <img>",source:"Example",country:"Cuba",topic:"Trade",seen_at:time,available_at:time,url:"https://example.org",id:"a"};
const state={filter:"",reports:[r,{...r,title:"old entry",seen_at:"2011-01-01"}],snapshot:{events:[],entities:[]},askNews:true};
const feed=feedView(state);
assert(!feed.includes("old entry")&&!feed.includes("<img>")&&feed.includes("Investigate"));
state.answer=newsAnswer("What is happening in Cuba?",state.reports);
assert.equal(state.answer.citations.length,1);
assert(analystView(state).includes("https://example.org"));
assert.equal(newsAnswer("today",[{...r,seen_at:"2011-01-01"}]).status,"abstained");
assert.equal(newsAnswer("airport",state.reports).status,"abstained");
assert(feedView({...state,replayFeed:true}).includes("Historical registry"));
"""],cwd=Path(__file__).resolve().parents[1],check=True)

    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_traffic_zoom_and_lookup(self):
        subprocess.run(["node","--input-type=module","-e",r"""
import {fieldLayers} from './static/field.js';
import assert from 'node:assert/strict';
const noop=()=>{},seen=[],tiles=[];
function el(tag,cls,text){return {textContent:text,items:[],append(...items){this.items.push(...items)},replaceChildren(...items){this.items=items},setAttribute:noop}}
globalThis.document={querySelector:()=>({content:"demo"})};
globalThis.Option=class{};
globalThis.Image=class{set src(s){tiles.push(s);this.naturalWidth=256;this.onload?.()}};
const sample={id:"abc123",label:"TST123",x:0,y:0,at:Date.now()/1000,course:80,speed:250};
globalThis.fetch=async(path,{body})=>{seen.push([path,body.get("kind")]);return{ok:true,json:async()=>path==="/api/traffic"?{rows:[sample],at:sample.at}:{model:"Example",origin:"PHX",destination:"SEA"}}};
let drawn=0;
const context=new Proxy({drawImage(){drawn++}},{get:(o,k)=>o[k]||noop});
const map={stage:{clientWidth:900},host:el(),geography:{layers:{110:[]}},camera:{longitude:0,latitude:0,zoom:15},context,width:900,height:500,mode:"3d",radius:6600,layers:{},pointAt:()=>[450,250],project:(x,y)=>[450+x*115,250-y*115],focus:noop,requestPaint:noop};
const layers=fieldLayers(map,{},el,(name,click)=>({name,click,setAttribute:noop}),noop);
const [tools,tray]=map.host.items;
layers.basemap();assert(tiles.some(t=>t.includes("World_Imagery"))&&drawn>0);
tools.items.find(t=>t.name==="Traffic").click();
tray.items.find(t=>t.name?.includes("Aircraft")&&!t.name.includes("+")).click();
await new Promise(resolve=>setImmediate(resolve));
layers.draw();
assert(tiles.some(t=>t.includes('World_Imagery'))&&drawn>0);
assert(layers.pick({}));
await new Promise(resolve=>setImmediate(resolve));
assert.equal(seen[0][1],"world");
assert.equal(seen[1][0],"/api/aircraft");
assert(JSON.stringify(tray).includes("PHX → SEA"));
layers.stop();
"""],cwd=Path(__file__).resolve().parents[1],check=True,timeout=12)

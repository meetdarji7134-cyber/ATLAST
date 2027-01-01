from pathlib import Path
from unittest import TestCase,skipUnless
from unittest.mock import patch,MagicMock
from types import SimpleNamespace
import sys,json,time,shutil,subprocess
from tests import test_v3_workbench as base
import traffic

class Field(TestCase):
    setUp=base.WorkbenchIntegration.setUp
    request=base.WorkbenchIntegration.request

    def test_regions(self):
        rows=json.loads(self.request('/static/regions.json')[0])
        earth=json.loads(self.request('/static/v3-earth.json')[0])
        self.assertEqual(len(rows['USA']),51)
        self.assertTrue(all(row["code"] in rows for row in earth['layers']['110']))
        self.assertIn("District of Columbia",{s["name"] for s in rows["USA"]})
        self.assertIn("fieldLayers",self.request('/static/field.js')[0])
        self.assertIn("atlas-tools",self.request('/static/layers.css')[0])

    def test_open_sky(self):
        now=int(time.time())
        a=['abc','TEST',None,now,None,-112,33,None,False,100,15]
        rows=[a,a[:3]+[now-500]+a[4:],a[:5]+[2]+a[6:],a[:8]+[True]+a[9:]]
        response=SimpleNamespace(status=200,body=json.dumps({"states":rows}))
        with patch('traffic._https',return_value=response):
            params=dict(kind='air',lon=-112,lat=33)
            self.request('/api/traffic',form=params|{"csrf":"bad"},status=403)
            payload=json.loads(self.request('/api/traffic',form=params)[0])
            self.assertEqual(len(payload["rows"]),1)
            self.assertEqual(payload["rows"][0]["speed"],194)
            self.assertIn("error",json.loads(self.request('/api/traffic',form=params)[0]))

    def test_ais(self):
        with patch.dict('os.environ',{"AISSTREAM_API_KEY":""}):
            self.assertIn("error",self.server.traffic.sample(dict(kind="sea",lon="1",lat="2")))
        connect=MagicMock()
        ws=connect.return_value.__enter__.return_value
        def msg(name,values):
            return json.dumps(dict(MessageType=name,MetaData=dict(MMSI=123),Message={name:values}))
        ws.recv.side_effect=[msg("PositionReport",dict(Longitude=4,Latitude=52,Sog=15,Cog=28)),msg("ShipStaticData",dict(Destination="TEST PORT")),TimeoutError()]
        with patch.dict(sys.modules,{"websockets.sync.client":SimpleNamespace(connect=connect)}):
            result=traffic.vessels(traffic.area(4,52),"dummy")
        self.assertEqual(result[0]["destination"],"TEST PORT")
        self.assertEqual(json.loads(ws.send.call_args[0][0])["BoundingBoxes"],[[[50.5,2],[53.5,6]]])

    @skipUnless(shutil.which("node"),"Node required")
    def test_map(self):
        subprocess.run(["node","--input-type=module","-e",r"""
import {fieldLayers} from './static/field.js';
import fs from 'node:fs';
import assert from 'node:assert/strict';
const read=p=>JSON.parse(fs.readFileSync('static/'+p+'.json'));
const regions=read("regions");
const noop=()=>{};
function el(tag,cls,text){return {checkValidity:()=>true,tag,textContent:text,items:[],append(...items){this.items.push(...items)},replaceChildren(...items){this.items=items},setAttribute:noop}}
globalThis.Option=class{constructor(name,value){this.name=name;this.value=value}};
let image,draw;
globalThis.Image=class{constructor(){image=this}};
const context=new Proxy({drawImage(...args){draw=args}},{get:(o,k)=>o[k]||noop});
const map={host:el(),selected:{kind:"country",code:"USA",name:"United States"},geography:read("v3-earth"),camera:{longitude:-100,latitude:40,zoom:4},context,width:900,height:500,mode:"3d",layers:{boundaries:true},project:()=>null,focus(a){this.target=a},stopTour:noop,announce:noop,setMode(k){this.mode=k},requestPaint:noop};
const mod=fieldLayers(map,regions,el,(name,click)=>({name,click,setAttribute:noop}),()=>false);
const [tools,tray]=map.host.items;
mod.draw();tools.items.find(t=>t.name==="Regions").click();
const selector=tray.items.filter(x=>x.tag==="select")[1];
assert.equal(selector.items.length,52);
selector.value=selector.items.find(x=>x.name==="Arizona").value;selector.onchange();
assert.equal(map.target.name,"Arizona");
const base=image;base.onload();assert.equal(map.satelliteTexture,base);
let rgb=new Uint8ClampedArray(4);
globalThis.document={createElement:()=>({getContext:()=>({drawImage:noop,getImageData:()=>({data:rgb}),putImageData:noop})})};
tools.items.find(t=>t.name==="Satellite").click();trayer();
function trayer(){tray.items.find(x=>x.name==="Load image for this view").click()}
assert(image.src.includes("MODIS_Terra"));image.width=image.height=1;image.onload();assert.equal(map.satelliteTexture,base);
rgb.fill(150);image.onload();assert.equal(map.mode,"3d");assert.equal(map.satelliteTexture.width,4096);
tools.items.find(t=>t.name==="Cameras").click();tray.items.find(x=>x.name==="Mountain").click();
assert.equal(map.target.name,"Paradise · Mount Rainier");mod.close();
map.selected={kind:"country",name:"Cuba",code:"CUB"};
mod.draw();
assert(tray.items.some(x=>String(x.textContent).includes("short.")));
tools.items.find(t=>t.name==="Traffic").click();
tray.items.find(t=>t.name==="Play simulated air & sea routes").click();
mod.draw();mod.stop();
map.camera.longitude+=2;mod.draw();assert.equal(map.mode,"3d");
"""],cwd=Path(__file__).resolve().parents[1],check=True)

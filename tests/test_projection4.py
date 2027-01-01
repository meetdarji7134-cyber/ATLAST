from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node required")
class ProjectionTests(unittest.TestCase):
    def test_projection_and_satellite(self):
        script = (Path(__file__).resolve().parents[1]/"static"/"v3-map.js").read_text()
        script = script.split("export async function createAtlasMap")[0].split("\n",1)[1]
        script += """
import assert from 'node:assert/strict';
const map = Object.create(AtlasMap.prototype);
Object.assign(map,{width:1280,height:720,mode:"2d",camera:{longitude:174,latitude:49,zoom:2},requestPaint(){}});
const [sx,sy]=flatScale(map.width,map.height,map.camera);
map.flatX=sx;map.flatY=sy;
function near(a,b){assert(Math.abs(a-b)<1e-6,[a,b])}
const before=map.inverse(780,365);
map.zoomAt(780,365,3.9);
const after=map.inverse(780,365);
near(before[0],after[0]);near(before[1],after[1]);
map.pan(32,-13);
const [x,y]=map.project(...before);
near(x,812);near(y,352);
assert.equal(map.inverse(640,-10000),null);
const [lon,lat]=flightPoint({longitude:170,latitude:50},{longitude:-170,latitude:50},.5);
near(Math.abs(lon),180);assert(lat>50);
assert(flightPoint({longitude:0,latitude:0},{longitude:180,latitude:0},.5).every(Number.isFinite));
map.camera={longitude:0,latitude:0,zoom:1};
map.flatX=3;map.flatY=3;
map.currentCountries=[addRingBounds({code:"TEST",rings:[[[170,10],[179,10],[-179,10],[-170,10]]]})];
let strokes=0,segments=0,last;
map.context={save(){},restore(){},beginPath(){},stroke(){strokes++},moveTo(x){last=x},
lineTo(x){assert(Math.abs(x-last)<50);last=x;segments++}};
map.layers={boundaries:true};map.satelliteTexture={};map.selected={code:"TEST"};
map.geography={layers:{"110":map.currentCountries,"50":[]}};
map.paintDetail();assert.equal(strokes,4);assert.equal(segments,2);
map.layers.boundaries=false;map.paintDetail();assert.equal(strokes,4);
map.mode="3d";map.radius=320;map.axes=basis(0,0);
assert.equal(map.project(180,0),null);
for(const ll of [[0,0],[50,-23],[-80,32]]) {
 const pt=map.inverse(...map.project(...ll));near(ll[0],pt[0]);near(ll[1],pt[1]);
}
"""
        subprocess.run(["node", "--input-type=module"], input=script, text=True, check=True)

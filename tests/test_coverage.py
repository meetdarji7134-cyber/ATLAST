import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Requires Node.js")
class ReportingAnalytics(unittest.TestCase):
    def test_windows_sources_and_filters(self):
        subprocess.run(["node", "--input-type=module", "-e", """
import {coverageStats,feedView} from "./static/v3-views.js";
import assert from "node:assert/strict";
const now=Date.now(), day=86400000;
const row=(age,source)=>({source,topic:"Trade",title:"Tariffs",country:"Canada",
 seen_at:new Date(now-age).toISOString(),available_at:new Date(now).toISOString(),url:"https://example.org",id:"r"});
const rows=[row(0,"Test"),row(day,"test "),row(day*7-1,"Other"),row(day*7,"Old"),row(-1,"Future"),{seen_at:"bad"}];
const stats=coverageStats(rows,now);
assert.deepEqual(stats.bins,[1,0,0,0,0,1,1]);
assert.equal(stats.publishers,2);
assert.deepEqual(stats.leader,["test",2]);
assert.deepEqual(stats.topics,[["Trade",3]]);
assert.equal(coverageStats([]).publishers,0);
const reports=[row(100,"Test"),{...row(100,"Other"),country:"Portugal",topic:"<img>"}];
assert.match(feedView({reports,filter:"Canada"}),/1 named publisher</);
assert.match(feedView({reports,filter:"Portugal"}),/&lt;img&gt;/);
assert.doesNotMatch(feedView({reports,filter:"none"}),/coverage-panel/);
"""], cwd=Path(__file__).resolve().parents[1], check=True)

    def test_brief_and_scenario(self):
        subprocess.run(["node","--input-type=module","-e","""
import {deskAnalysis,costImpact,fxView} from "./static/v3-views.js";
import assert from "node:assert/strict";
const now=Date.now();
const row=(i,d=0)=>({title:"Oil exports port closure "+i,source:"Paper "+i,url:"https://example.org/"+i,seen_at:new Date(now-d*86400000).toISOString()});
const rows=Array.from({length:6},(_,i)=>row(i));
assert(!deskAnalysis(rows,now).spike);
const a=deskAnalysis([...rows,row(0),...rows.map((r,i)=>row(i+6,i+1))],now);
assert(a.spike);
assert.equal(a.today,6);
assert.equal(a.brief.length,1);
assert.equal(a.pairs.length,1);
assert.equal(a.themes[0].rows.length,12);
assert.equal(a.themes[2].rows.length,12);
assert.equal(a.themes[3].rows.length,12);
assert.equal(deskAnalysis([row(0),{...row(1),source:"Paper 0"}],now).pairs.length,0);
assert.equal(costImpact(0,5,10).change,0);
assert.equal(costImpact(100,-101,10),null);
assert.equal(costImpact(10000,5,10).total.toFixed(2),"11550.00");
assert.match(fxView({rates:[{value:1.2,period:"2026-01-02"},{period:"2026-01-01"}],change_pct:-2,state:"fallback"}),/-2.00%.*fallback/);
"""],cwd=Path(__file__).resolve().parents[1],check=True)

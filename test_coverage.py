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
"""], cwd=Path(__file__).parent, check=True)

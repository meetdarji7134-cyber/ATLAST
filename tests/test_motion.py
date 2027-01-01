"""Motion build, geography transitions and inspector regressions."""
from pathlib import Path
import shutil
import subprocess
import unittest
from build_globe_preview import build

ROOT=Path(__file__).resolve().parents[1]

@unittest.skipUnless(shutil.which("node"),"Requires Node 22+")
class Motion(unittest.TestCase):
    def test_country_after_baltimore(self):
        subprocess.run(["node","--input-type=module","-e", """
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {countryIndex, boundaryState, within} from './static/country.js';
import {inspector,mapContext} from './static/v3-views.js';
const read=p=>JSON.parse(fs.readFileSync(p));
const snapshot=read('fixtures/world_registry.json');
snapshot.events=snapshot.entities.filter(r=>r.kind==='event');
const old={view:"globe",event:"baltimore-channel-restoration-2024",snapshot};
const before=inspector(old);
assert(before.includes("700 ft"),before);
const index=countryIndex(read("static/v3-earth.json"));
const cuba=index.get("cuba");
assert(within(cuba.rings,[-77.9,21.4]));
assert(!within(cuba.rings,[-76.57,39.23]));
const next={...old,...boundaryState(cuba)};
assert(!next.event && !next.entity && !next.place);
assert(inspector(next).includes("Cuba") && !inspector(next).includes("Baltimore"));
assert(mapContext(next).includes("Cuba"));
for(const boundary of index.values()){
  const html=inspector({...next,boundary});
  assert(!html.includes("NaN")&&!html.includes("Infinity"));
}
"""],cwd=ROOT,check=True)

    def test_standalone(self):
        html=build()
        self.assertEqual(html,(ROOT/"ATLAST-5.1.html").read_text())
        js=html.split("<script>")[1].split("</script>")[0]
        self.assertNotIn('fetch("/static/',js)
        self.assertIn("District of Columbia",js)
        subprocess.run(["node","--check"],input=js,text=True,check=True)

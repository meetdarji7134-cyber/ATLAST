"""Verify that only an explicit map action can insert the external iframe."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from location_intelligence import catalog


@unittest.skipUnless(shutil.which("node"), "Node needed for view tests")
class StreetViewTests(unittest.TestCase):
    def test_all_cities_are_opt_in_and_centered(self):
        subprocess.run(["node", "--input-type=module", "-e", r"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {locationsView, streetFrame} from './static/v3-views.js';
const catalog = JSON.parse(fs.readFileSync(0,'utf8'));
for(const country of catalog.countries){
  assert.equal(streetFrame(country),"");
  for(const city of country.cities) {
    const view=locationsView({catalog,country,place:city,pins:[]});
    assert(!view.includes("<iframe") && !view.includes("embed.html"));
    assert(view.includes('data-street-city="'+city.id+'"'));
    const frame=streetFrame(city);
    assert(frame.includes("© OpenStreetMap contributors"));
    assert(frame.includes('referrerpolicy="no-referrer"'));
    const url=new URL(frame.match(/src="([^"]+)"/)[1].replaceAll("&amp;","&"));
    assert.equal(url.origin,"https://www.openstreetmap.org");
    assert.equal(url.pathname,"/export/embed.html");
    const [w,s,e,n]=url.searchParams.get("bbox").split(",").map(Number);
    const [x,y]=city.coordinates;
    assert(w<x && x<e && s<y && y<n);
    assert.equal(streetFrame({...city,coordinates:[null,0]}),"");
    assert(!streetFrame({...city,name:'"><script>'}).includes("<script>"));
  }
}
"""], input=json.dumps(catalog()), text=True, check=True, cwd=Path(__file__).resolve().parents[1])

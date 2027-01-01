import json
import shutil
import subprocess
import unittest
from pathlib import Path
import location_intelligence as places
from tests import test_scenario_interpretation as base


class Assumptions(unittest.TestCase):
    setUp = base.ScenarioInterpretation.setUp
    ask = base.ScenarioInterpretation.ask

    def test_storage_counterfactual(self):
        answer = self.ask("Simulate energy storage coverage with a budget of $0", "energy-storage-coverage")
        self.assertIn("310 kWh unserved", answer["answer"])
        self.assertIn("202 kWh unserved", answer["answer"])
        self.assertEqual(12, answer["calculation"]["result"]["inputs"]["recharge_power"])

    def test_queue_counterfactual(self):
        answer = self.ask("Simulate port congestion with a budget of $5000", "port-congestion")
        self.assertIn("61 vessels waiting", answer["answer"])
        self.assertIn("0 vessels waiting", answer["answer"])

    def test_explicit_queue(self):
        answer = self.ask("Simulate port congestion with initial queue of 7 vessels", "port-congestion")
        self.assertEqual(7, answer["calculation"]["result"]["inputs"]["initial_queue"])
        self.assertNotIn("Assumed initial queue", answer["answer"])

    @unittest.skipUnless(shutil.which("node"), "Node needed for rendering checks")
    def test_pairs(self):
        catalog = places.catalog()
        data = [places.briefing(c["id"]) for country in catalog["countries"] for c in country["cities"]]
        subprocess.run(["node","--input-type=module","-e", """
import {locationsView} from './static/v3-views.js';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const [catalog,rows] = JSON.parse(fs.readFileSync(0,'utf8'));
let checks=0;
for(const a of rows) for(const b of rows) {
 if(a===b) continue;
 const state={catalog,place:a.location,briefing:a,peer:b.location.id,peerData:b,pins:[a.location.id]};
 const html=locationsView(state);
 assert(html.includes("Unpin city") && html.includes("Street map") && html.includes("Evidence trail"));
 assert(html.includes(a.location.name+' × '+b.location.name));
 assert(html.includes("pair-grid"));
 assert(!locationsView({...state,peerData:{...b,cutoff:"earlier"}}).includes("pair-grid"));
 checks++;
}
assert.equal(checks,30);
"""], input=json.dumps([catalog,data]),text=True,check=True,cwd=Path(__file__).resolve().parents[1])

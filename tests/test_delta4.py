import unittest, subprocess, shutil, json, urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from tests.test_app import running_server

class ChangeBrief(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'),'Node required')
    def test_http_to_comparison(self):
        with TemporaryDirectory() as folder,running_server(Path(folder)/'demo.sqlite') as server:
            base='http://%s:%s'%server.server_address
            snapshot=urllib.request.urlopen(base+'/api/world').read()
            self.assertIn('id="changes"',urllib.request.urlopen(base+'/').read().decode())
        subprocess.run(['node','--input-type=module','-e',"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {deltaReport,deltaView,inspector} from './static/v3-views.js';
const s=JSON.parse(fs.readFileSync(0));
const r=deltaReport(s,30);
assert(r.current.length && r.prior.length);
assert(!JSON.stringify(r).includes('exercise-'));
assert(deltaView(r).includes('Mandalay'));
const detail=inspector({view:'globe',snapshot:s,event:'myanmar-earthquake-2025'});
assert(detail.includes('7.7 Mw')&&detail.includes('Observed')&&detail.includes('Documented connections'));
const row={...s.events.find(x=>x.classification==='public'),name:'<script>',source_url:'javascript:0'};
s.events=[r.cutoff,r.start,r.previousStart,'2100-01-01'].map(available_at=>({...row,available_at}));
const split=deltaReport(s);
assert.equal(split.current.length,1);assert.equal(split.prior.length,1);
assert.equal(split.current[0].source,null);assert(!deltaView(split).includes('<script>'));
assert.throws(()=>deltaReport(s,0));
"""],input=snapshot,cwd=Path(__file__).resolve().parents[1],check=True)

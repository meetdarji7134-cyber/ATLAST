import json
from datetime import datetime, timezone
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch
import shutil
import subprocess
from tests import test_v3_workbench as base
from source_cache import Response


class NewsIntegration(TestCase):
    setUp = base.WorkbenchIntegration.setUp
    request = base.WorkbenchIntegration.request
    get = base.WorkbenchIntegration.get

    def test_refresh_and_replay_isolation(self):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        item = dict(title="Test headline for Lisbon", url="https://example.org/demo",seendate=stamp)
        with patch("newsfeed._https",return_value=Response(200,json.dumps({"articles":[item]}).encode(),{})) as provider:
            self.assertEqual(self.get("/api/news")["rows"],[])
            self.request("/api/news/refresh", form={"csrf":"invalid"},status=403)
            provider.assert_not_called()
            for i in range(2):
                response=json.loads(self.request("/api/news/refresh",form={})[0])
                self.assertEqual(response["rows"][0]["title"],item["title"])
            self.assertEqual(provider.call_count,1)
            self.assertNotIn(item["title"],self.request("/api/world")[0])
            self.assertEqual(self.get("/api/news")["rows"],response["rows"])
            self.server.news.next_check=0
            with patch("newsfeed.refresh",side_effect=ValueError), patch("brief35.world_rss",side_effect=ValueError):
                failed=json.loads(self.request("/api/news/refresh",form={})[0])
                self.assertEqual(failed["status"],"unavailable")
                self.assertEqual(failed["rows"],response["rows"])

    def test_workbench_assets(self):
        shell,headers=self.request("/")
        self.assertIn("frame-src https://www.openstreetmap.org",headers["Content-Security-Policy"])
        for asset in ("signals.css","signals.js"):
            self.request("/static/"+asset)
        self.assertIn('id="inbox"',shell)

    @skipUnless(shutil.which("node"),"Requires Node 22+")
    def test_priority_and_repetition(self):
        subprocess.run(["node","--input-type=module","-e","""
import {rankNews,relatedReports} from './static/signals.js';
import assert from 'node:assert/strict';
const row={id:'a',title:'Lisbon hosts annual trade meeting',source:'a.example',seen_at:'2026-01-01T00:00:00Z'};
const other={...row,id:'b',title:'Havana hosts annual trade meeting',source:'b.example'};
const late={...other,id:'c',seen_at:'2026-01-03T00:00:00Z'};
assert.deepEqual(relatedReports(row,[row,other,late]),[other]);
assert.equal(rankNews([row,other],'havana',new Set())[0].id,'b');
assert.equal(rankNews([row,other],'havana',new Set(['b']))[0].id,'a');
assert.equal(rankNews([row,other],'Lisbon',new Set(),true).length,1);
"""],check=True,cwd=Path(__file__).resolve().parents[1])

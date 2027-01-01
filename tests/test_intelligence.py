import json
import shutil
import subprocess
import unittest
from unittest.mock import patch
from datetime import datetime, timezone, timedelta
import intelligence as ai
from tests import test_v3_workbench as base

URL = "https://example.org/story"


def row(days=0):
    return dict(url=URL,title="Port service resumes",source="Publisher",
                seen_at=(datetime.now(timezone.utc)-timedelta(days=days)).isoformat())


def draft(role, payload):
    return dict(text=role,refs=[1],keep=["Research","Scenario"])


class Agents(unittest.TestCase):
    def test_review(self):
        calls=[]
        def generate(role,payload):
            calls.append(role)
            self.assertNotIn(URL,json.dumps(payload))
            if role=="Verification":
                self.assertEqual(len(payload["drafts"]),4)
            return draft(role,payload)
        result=ai.run("News",[URL,URL],[row()],generate=generate)
        self.assertEqual(calls,list(ai.ROLES))
        self.assertEqual(list(result["findings"]),["Research","Scenario","Verification"])
        self.assertEqual(len(result["sources"]),1)

    def test_invalid_references(self):
        for refs in [[0],[True],[2],[],["1"]]:
            with self.subTest(refs=refs):
                result=ai.run("News",[URL],[row()],generate=lambda *_:dict(text="No",refs=refs))
                self.assertEqual(result,{"status":"abstained"})

    def test_unavailable(self):
        def fail(*_):
            raise TimeoutError()
        self.assertEqual(ai.run("News",[URL],[row()],generate=fail)["status"],"unavailable")
        self.assertEqual(ai.run("News",[URL],[row()],generate=draft)["status"],"reviewed")

    def test_scope(self):
        for rows in [[],[row(-1)],[row(8)],[row()|dict(url="https://example.org/other")]]:
            self.assertEqual(ai.run("News",[URL],rows)["status"],"empty")
        self.assertEqual(ai.run("News",["http://localhost"],[row()|dict(url="http://localhost")])["status"],"empty")
        self.assertEqual(ai.run("News",{},[])["status"],"invalid")

    @patch("intelligence.HTTPConnection")
    def test_transport(self, http):
        reply=http.return_value.getresponse.return_value
        reply.status=200
        reply.read.return_value=json.dumps(dict(done=True,message=dict(content=json.dumps(draft("Research",{})))))
        self.assertEqual(ai.chat("Research",{})["refs"],[1])
        http.assert_called_once_with("127.0.0.1",11434,timeout=60)
        args=http.return_value.request.call_args.args
        self.assertEqual(args[:2],("POST","/api/chat"))
        self.assertEqual(json.loads(args[2])["model"],"qwen3:4b")

    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_view(self):
        subprocess.run(["node","--input-type=module","-e","""
import assert from "node:assert/strict";
import {intelligenceView,newsAnswer} from "./static/v3-views.js";
const rows=[30,52].map(n=>({title:"Shipping "+n,seen_at:new Date(Date.now()-3600000*n).toISOString()}));
const result=newsAnswer("Shipping last 48 hours",rows);
assert.equal(result.citations.length,1);
assert.match(intelligenceView(result),/Analyze with Qwen/);
result.localBrief={status:"reviewed",sources:[{url:"https://example.org/",date:rows[0].seen_at,publisher:"<svg>",title:"Report"}],findings:{Research:{text:"<img>",refs:[1]}}};
assert.match(intelligenceView(result),/&lt;img&gt;/);
assert(!intelligenceView(result).includes("<svg>"));
"""],check=True)


class LocalEndpoint(unittest.TestCase):
    setUp=base.WorkbenchIntegration.setUp
    request=base.WorkbenchIntegration.request

    @patch("news_api.NewsInbox.reports")
    @patch("intelligence.chat",side_effect=draft)
    def test_route(self,generate,feed):
        feed.return_value={"rows":[row()]}
        fields=dict(question="News",links=json.dumps([URL]))
        self.request("/api/intelligence",form=fields|dict(csrf="bad"),status=403)
        generate.assert_not_called()
        data=json.loads(self.request("/api/intelligence",form=fields)[0])
        self.assertEqual(data["status"],"reviewed")
        self.assertEqual(generate.call_count,5)


class SmokeDiagnostic(unittest.TestCase):
    def test_partial_review_is_not_reported_as_an_outage(self):
        from check_qwen import check_review
        with self.assertRaisesRegex(SystemExit, "Model responded.*Economics, Verification"):
            check_review({"status":"reviewed", "findings":{"Economics":{}, "Verification":{}}})
        with self.assertRaisesRegex(SystemExit, "unavailable"):
            check_review({"status":"unavailable"})
        check_review({"status":"reviewed", "findings":{"Research":{}, "Verification":{}}})

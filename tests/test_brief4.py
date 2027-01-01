"""Country intelligence regression tests, without network dependencies."""
from email.utils import formatdate
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import brief35

NOW = 1777777777


def item(title, url, source="News", age=45):
    return (f"<item><title>{title}</title><link>{url}</link>"
            f"<source>{source}</source><pubDate>{formatdate(NOW-age)}</pubDate></item>")


def feed(*items):
    return ("<rss><channel>"+"".join(items)+"</channel></rss>").encode()


class BriefTests(unittest.TestCase):
    def test_headline_groups_retain_source_links(self):
        rows = brief35.parse_rss(feed(
            item("Storm in Cuba! - News", "https://a.example/a", age=300),
            item("STORM in Cuba", "https://a.example/b", age=120),
            item("Storm in Cuba", "https://b.example/c", "Journal"),
            item("Trade deal", "https://d.example/d"),
        ), NOW)
        result = brief35.digest(rows, NOW, NOW, "updated")
        self.assertEqual(len(rows), 3)
        self.assertEqual(result["groups"][0], {"indices":[0,2], "topic":"Weather & hazards"})
        self.assertEqual(result["groups"][1]["topic"], "Trade & markets")
        self.assertEqual(rows[2]["url"], "https://a.example/b")

    def test_duplicate_url_retains_latest_version(self):
        rows = brief35.parse_rss(feed(
            item("First", "https://a.example/a#overview", age=350),
            item("Correction", "https://a.example/a", age=8),
            item("Future", "https://a.example/future", age=-1),
            item("Invalid", "https:///bad"),
            item("Unsafe", "https://mistake@example.org/malformed"),
        ), NOW)
        self.assertEqual([r["title"] for r in rows], ["Correction"])

    def test_empty_vs_invalid(self):
        self.assertEqual(brief35.parse_rss(feed(), NOW), [])
        for xml in (b'<html/>', b'<!DOCTYPE rss><rss/>'):
            with self.assertRaises(ValueError):
                brief35.parse_rss(xml, NOW)

    def test_expiry_failure_and_retry(self):
        response=SimpleNamespace(status=200, body=feed(
            item("Flood", "https://a.example/1", age=7*86400-100),
            item("Flood update", "https://a.example/2")))
        with patch.dict(brief35.cache,{},clear=True), patch("brief35.time.time") as clock, \
                patch("brief35._https", side_effect=[response, TimeoutError(), TimeoutError()]) as provider:
            clock.return_value=NOW
            self.assertEqual(brief35.reports('CUB')['status'], 'updated')
            clock.return_value=NOW+101
            cached=brief35.reports('CUB')
            self.assertEqual(cached['status'], 'cached')
            self.assertEqual(len(cached['rows']), 1)
            self.assertEqual(provider.call_count, 1)
            clock.return_value=NOW+310
            stale=brief35.reports('CUB')
            self.assertEqual(stale['status'], 'stale')
            self.assertEqual(stale['checked'], NOW)
            self.assertEqual(stale['groups'][0]['indices'], [0])
            self.assertEqual(brief35.reports('USA')['status'], 'unavailable')

    def test_digest_ui(self):
        import shutil
        import subprocess
        from pathlib import Path
        if not shutil.which("node"):
            self.skipTest("Node required")
        subprocess.run(["node","--input-type=module","-e",r"""
import {fieldLayers} from './static/field.js';
import assert from 'node:assert/strict';
globalThis.document={querySelector(){return {content:"fixture"}}};
globalThis.Image=class{};
globalThis.Option=class{};
const noop=()=>{};
function el(tag,cls,text){
  return {tag,text,items:[],append(...a){this.items.push(...a)},replaceChildren(...a){this.items=a},
    get childElementCount(){return this.items.length},setAttribute:noop}
}
const selected={name:"Portugal",code:"PRT",kind:"country"};
const map={selected,host:el(),geography:{layers:{"110":[selected]}},context:{save:noop,restore:noop},layers:{}};
const mod=fieldLayers(map,{PRT:[]},el,(name,click)=>({name,click,setAttribute:noop}),noop);
const [tools,tray]=map.host.items;
mod.draw();
tools.items.find(t=>t.name==="Intel").click();
let checked=Date.now()/1000;
const rows=[{title:"Flood",at:checked,url:"https://example.org/1",source:"A"},
            {title:"Trade",at:checked-90000,url:"https://example.org/2",source:"B"}];
const groups=[{indices:[0],topic:"Hazards"},{indices:[1],topic:"Trade"}];
globalThis.fetch=async()=>({ok:true,json:async()=>({rows:[...rows],groups,checked})});
await tray.items.find(t=>t.name?.startsWith("Check recent")).click();
const filter=tray.items.find(t=>t.tag==="select"),list=tray.items.find(t=>t.tag==="div");
assert.equal(list.items.length,2);assert(list.items[0].open);
filter.value="Trade";filter.onchange();
assert.equal(list.items.length,1);
assert.equal(list.items[0].items[2].href,rows[1].url);
rows[0]={...rows[0],url:"https://example.org/3"};checked+=301;
await tray.items.find(t=>t.name==="Refresh reports").click();
assert(tray.items.some(t=>t.text?.startsWith("1 new source")));
"""],check=True,cwd=Path(__file__).resolve().parents[1])

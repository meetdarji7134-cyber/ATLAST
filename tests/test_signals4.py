"""Behavior tests for the news desk. Requires no remote data or browser."""
from pathlib import Path
import shutil
import subprocess
from unittest import TestCase, skipUnless


@skipUnless(shutil.which("node"), "Requires Node 22+")
class SignalTriage(TestCase):
    def check_js(self, checks):
        source = """
import {rankNews,triage} from './static/signals.js';
import assert from 'node:assert/strict';
const clock=Date.parse("2026-06-19T12:00Z");
const item=(id,title,hours=1)=>({id,title,seen_at:new Date(clock-hours*3600000).toISOString()});
const rank=(rows,watch="",read=[])=>rankNews(rows,watch,new Set(read),false,clock);
const ids=rows=>rows.map(r=>r.id);
""" + checks
        subprocess.run(["node","--input-type=module","-e",source],
                       cwd=Path(__file__).resolve().parents[1], check=True)

    def test_watch_word_boundaries(self):
        self.check_js("""
const rows=[item(1,"Airport expansion in Russia"),item(2,"New Port-Closure"),item(3,"São Paulo")];
assert.deepEqual(ids(rank(rows,"US,port closure,Sao Paulo").filter(r=>r.match)),[2,3]);
assert.equal(rank(rows,"[]+?")[0].match,false);
assert.equal(rank([{...rows[0],country:"Portugal"}],"Portugal")[0].match,true);
""")

    def test_stale_and_future_do_not_displace_recent_reports(self):
        self.check_js("""
const rows=[item(1,"Trade",6),item(2,"Trade",-1),item(3,"Alert",5.99),{id:4,title:"Trade"}];
const ranked=rank(rows,"Trade",[3]);
assert.equal(ranked[0].id,3);
assert.deepEqual(ids(triage(ranked,null).recent),[3]);
assert.equal(triage(ranked,null).unread.length,3);
""")

    def test_arrivals_are_separate_from_read_state(self):
        self.check_js("""
const rows=[{...item(1,"Trade"),available_at:"2026-06-19T11:59Z"},item(2,"Trade"),item(3,"Airport")];
const ranked=rank(rows,"Trade",[2]);
assert.deepEqual(triage(ranked,null).delta,[]);
const queue=triage(ranked,new Set([1]),true);
assert.deepEqual(ids(queue.delta),[2]);
assert.deepEqual(ids(queue.unread),[1]);
assert.deepEqual(ids(queue.all),[1,2]);
""")

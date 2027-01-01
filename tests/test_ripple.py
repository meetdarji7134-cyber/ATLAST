"""Render cross-domain paths against the shipped registry with Node."""
from pathlib import Path
import shutil
import subprocess
import unittest


class RippleTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Requires Node 22+")
    def test_paths(self):
        subprocess.run(["node", "--input-type=module", "-e", r"""
import {graphView} from './static/v3-views.js';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const snapshot = JSON.parse(fs.readFileSync('fixtures/world_registry.json'));
const root = 'myanmar-earthquake-2025';
const target = 'myanmar-relief-access-constraints';
const render = (entity,direction='downstream')=>graphView({snapshot,entity,direction});
assert.match(render(''), /Explore cross-domain links/);
assert.match(render(root), /2 other domains/);
assert.match(render(root), /2 links<\/small>/);
assert.match(render(target,'upstream'), /Cross-domain paths/);
assert.doesNotMatch(render(target), /Cross-domain paths/);
const edge = snapshot.relationships.find(row=>row.target_id===target);
snapshot.relationships.push({...edge,id:'cycle',target_id:root,origin_id:target});
assert.match(render(root), /2 other domains/);
edge.classification='synthetic';
assert.match(render(root), /2 links · Exercise/);
edge.evidence_ids=['invisible'];
assert.doesNotMatch(render(root), /2 links · Exercise/);
snapshot.entities = snapshot.entities.filter(row=>row.id!==root);
assert.doesNotMatch(render(target,'upstream'), /data-graph="myanmar-earthquake-2025"/);
"""], check=True, cwd=Path(__file__).resolve().parents[1])

"""Offline checks on country selection polygons, independent of GDAL."""
import json
from pathlib import Path
import unittest

from build_island_detail import CODES, SOURCE


class IslandDetail(unittest.TestCase):
    def test_regional_coastlines(self):
        data = json.loads(Path(__file__).resolve().parents[1].joinpath('static').joinpath('v3-earth.json').read_bytes())
        self.assertEqual(data['regional_islands']['sha256'], SOURCE)
        layers = {scale: {row['code']: row for row in entries} for scale, entries in data['layers'].items()}
        for code in CODES:
            base = layers['110'][code]
            detail = layers['50'][code]
            self.assertEqual(base['name'], detail['name'])
            self.assertGreater(sum(map(len, detail['rings'])), sum(map(len, base['rings'])))
            for ring in detail['rings']:
                self.assertEqual(ring[0], ring[-1])
                self.assertGreaterEqual(len(ring), 4)
                self.assertTrue(all(-180 <= x <= 180 and -90 <= y <= 90 for x,y in ring))
        cuba = layers['50']['CUB']['rings']
        self.assertEqual(len(cuba), 41)
        self.assertEqual(sum(map(len, cuba)), 1059)
        self.assertTrue(all(-86 < x < -74 and 19 < y < 24 for ring in cuba for x,y in ring))

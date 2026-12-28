import unittest
import json
from events import replay, valid_coordinates


class ReplayTests(unittest.TestCase):
    def test_no_lookahead(self):
        for hour, count in [(0,1), (23,1), (24,2), (383,2), (384,3)]:
            state = replay(hour)
            self.assertEqual(len(state["evidence"]), count)
            if hour < 384:
                self.assertNotIn("TSMC", json.dumps(state))
            self.assertTrue(all(e["kind"] == "synthetic" for e in state["links"]))

    def test_freshness(self):
        for hour, status in [(12,"fresh"), (13,"stale"), (24,"fresh"), (400,"stale")]:
            self.assertEqual(replay(hour)["status"], status)

    def test_isolation(self):
        replay(0)["evidence"][0]["title"] = "changed"
        self.assertNotEqual(replay(0)["evidence"][0]["title"], "changed")

    def test_invalid_time(self):
        for hour in (-1, 1.5, True, "2", 8761):
            with self.assertRaises(ValueError):
                replay(hour)

    def test_coordinates(self):
        for coords in ([0,0], [121.598, 23.836, 40], [-180,90]):
            self.assertTrue(valid_coordinates(coords))
        for coords in (None, [], [None,0], [181,0], [0,-91], [True,0], [0,float("nan")]):
            self.assertFalse(valid_coordinates(coords))

import unittest
from unittest.mock import patch
from news_api import NewsInbox


class CountryInbox(unittest.TestCase):
    def setUp(self):
        self.inbox = NewsInbox(None)
        self.sample = dict(checked=1000, groups=[dict(indices=[0], topic="Trade")],
                           rows=[dict(at=990, url="https://example.org/ca",
                                      source="Example", title="Canada trade report")])

    @patch("newsfeed.read", side_effect=OSError)
    def test_country_survives_global_failure(self, read):
        self.inbox.include_country("CAN", self.sample)
        result = self.inbox.reports()
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["rows"][0]["country"], "Canada")

    @patch("newsfeed.read", return_value=[{"url":"https://example.org/ca"}])
    def test_repeat_and_overlap(self, read):
        for _ in range(2):
            self.inbox.include_country("CAN", self.sample)
        rows = self.inbox.reports()["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["country"], "Canada")

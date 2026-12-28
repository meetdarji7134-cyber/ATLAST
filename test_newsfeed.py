from datetime import datetime, timezone, timedelta
import json
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import newsfeed
from source_cache import Response


class NewsFeedTest(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = temporary.name
        self.now = datetime(2026,1,1,12,tzinfo=timezone.utc)
        self.article = {"title":"Lisbon hosts trade talks", "url":"https://example.org/news", "seendate":"20260101T115900Z"}
        self.clock = patch("newsfeed._now",side_effect=lambda:self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        network = patch("newsfeed._https")
        self.http = network.start()
        self.addCleanup(network.stop)

    def serve(self,*items):
        self.http.return_value = Response(200,json.dumps({"articles":list(items)}).encode(),{})
        return newsfeed.refresh(self.path)

    def test_deduplication_and_first_observation(self):
        result = self.serve(self.article,self.article|{"url":self.article["url"]+"?utm_source=test"})
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["country"],"Portugal")
        self.assertEqual(result[0]["topic"],"Trade")
        self.assertEqual(newsfeed.read(self.path,"2026-01-01T11:59:59Z"),[])
        self.assertEqual(newsfeed.read(self.path,"2026-01-01T13:00:00+01:00"),result)
        self.assertEqual(self.serve(),result)
        self.http.assert_called_once()
        self.now+=timedelta(minutes=6)
        self.assertEqual(self.serve(self.article),result)
        self.assertEqual(self.http.call_count,2)

    def test_provider_failure_preserves_cache(self):
        result = self.serve(self.article)
        self.now+=timedelta(minutes=6)
        self.http.side_effect=TimeoutError
        with self.assertRaises(ValueError):
            newsfeed.refresh(self.path)
        self.assertEqual(newsfeed.read(self.path),result)

    def test_reject_invalid_rows(self):
        bad=["javascript:alert(1)","https://abc@bad.com/","https://localhost/", "http://example.com/"]
        with self.assertRaises(ValueError):
            self.serve(*(self.article|{"url":url} for url in bad),
                       self.article|{"seendate":"20260102T120000Z"},self.article|{"title":"\u202eabcde"})
        self.assertEqual(newsfeed.read(self.path),[])

    def test_source_country_is_not_event_location(self):
        item=self.article|{"title":"Earthquake reported offshore","sourcecountry":"Portugal"}
        self.assertEqual(self.serve(item)[0]["country"],"Global")

import time,json,unittest,os
from unittest.mock import patch
from email.utils import formatdate
from types import SimpleNamespace
from pathlib import Path
import brief35,traffic,news_api

class NewLayers(unittest.TestCase):
    def test_country_feed(self):
        now=time.time()
        row=f'<item><title>Report</title><link>https://example.org/article</link><pubDate>{formatdate(now)}</pubDate><source>Publisher</source></item>'
        xml=('<rss><channel>'+row*2+row.replace('Report','Fake').replace('https:','javascript:')+'</channel></rss>').encode()
        with patch("brief35._https",return_value=SimpleNamespace(status=200,body=xml)) as provider,patch.dict(brief35.cache,{},clear=True):
            self.assertEqual(len(brief35.reports("CUB")["rows"]),1)
            self.assertIn("Cuba",provider.call_args.args[0])
            brief35.reports("CUB")
            self.assertEqual(provider.call_count,1)
            self.assertIn("error",brief35.reports("xyz"))
            self.assertEqual(brief35.parse_rss(xml,now+8*86400),[])
            with patch("newsfeed.refresh",side_effect=ValueError),patch("newsfeed.read",return_value=[]):
                self.assertEqual(news_api.NewsInbox(None).reports(True)["rows"][0]["provider"],"Google News RSS")

    def test_finish(self):
        item=dict(mmsi=123,geometry=dict(coordinates=[24,60]),properties=dict(timestampExternal=time.time()*1000,sog=4,cog=90))
        with patch('traffic._https',return_value=SimpleNamespace(status=200,body=json.dumps(dict(features=[item])))):
            self.assertEqual(traffic.baltic()[0]['id'],'123')

    def test_metered(self):
        with patch.dict(os.environ,{"DATALASTIC_API_KEY":""}),patch('traffic._https') as provider:
            self.assertIn("error",traffic.Traffic().sample(dict(kind="port",lat="20",lon="-80")))
            provider.assert_not_called()
            provider.return_value=SimpleNamespace(status=200,body=json.dumps(dict(data=dict(vessels=[dict(name="Sample",lat=20,lon=-80,last_position_epoch=time.time(),destination="TEST")]))))
            self.assertEqual(traffic.port_scan(-80,20,"fake")[0]["destination"],"TEST")

    def test_satellite(self):
        root=Path(__file__).resolve().parents[1]
        data=(root/"static/mosaic.jpg").read_bytes()
        self.assertTrue(data.startswith(bytes.fromhex("FFD8")) and data.endswith(bytes.fromhex("FFD9")))
        source=(root/'static/field.js').read_text()
        self.assertNotIn('marinetraffic.com',source)
        self.assertNotIn('flightradar24.com',source)

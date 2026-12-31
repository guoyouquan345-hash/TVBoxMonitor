import json
import unittest
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from core.probes import probe_hls, probe_live, probe_vod


URL = "https://example.org/tv?format=json"
TITLE = {"vod_id": 12, "vod_name": "夏日"}
HOME = {"class": [{"type_id": 7, "type_name": "成人电影"},
                  {"type_id": 8, "type_name": "国产剧"},
                  {"type_id": 9, "type_name": "综艺"}], "list": [TITLE]}
DETAIL = dict(TITLE, vod_play_from="直连", vod_play_url="第一集$https://media.example.org/video.m3u8")


def catalogue(*docs):
    return Mock(side_effect=[json.dumps(x) for x in docs])


class ProbeTests(unittest.TestCase):
    def test_vod_metadata_only(self):
        fetch = catalogue(HOME, {"list": [TITLE]}, {"list": [DETAIL]})
        result = probe_vod(URL, fetch)
        self.assertEqual(result["categories"], ["国产剧", "综艺"])
        self.assertEqual(len(result["fingerprint"]), 64)
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(fetch.call_args_list[0].args, (URL,))
        queries = [parse_qs(urlsplit(c.args[0]).query) for c in fetch.call_args_list]
        self.assertEqual(queries[1], {"format": ["json"], "ac": ["detail"], "t": ["8"], "pg": ["1"]})
        self.assertEqual(queries[2], {"format": ["json"], "ac": ["detail"], "ids": ["12"]})

    def test_invalid_vod(self):
        for bad in [None, [], {}, {"list": []}, dict(HOME, **{"class": HOME["class"][:1]})]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                probe_vod(URL, catalogue(bad))
        with self.assertRaises(ValueError):
            probe_vod(URL, catalogue(HOME, {"list": []}))
        for item in [TITLE, dict(DETAIL, vod_id=15), dict(DETAIL, vod_play_url="剧集$javascript:alert(1)"),
                     dict(DETAIL, vod_play_from=""), dict(DETAIL, vod_play_url="http://127.0.0.1/a")]:
            with self.subTest(item=item), self.assertRaises(ValueError):
                probe_vod(URL, catalogue(HOME, {"list": [TITLE]}, {"list": [item]}))

    def test_prefers_leaf_over_parent_class(self):
        home = {"class": [{"type_id": 1, "type_name": "电影"}, *HOME["class"]], "list": [TITLE]}
        fetch = catalogue(home, {"list": [TITLE]}, {"list": [DETAIL]})
        self.assertEqual(probe_vod(URL, fetch)["categories"][0], "国产剧")
        self.assertEqual(parse_qs(urlsplit(fetch.call_args_list[1].args[0]).query)["t"], ["8"])

    def test_live_m3u_txt_same_content(self):
        m3u = ('\ufeff#EXTM3U\r\n#EXTINF:-1 group-title="省,市",甲\nhttps://example.org/1\n'
               '#EXTINF:-1,乙\nhttps://example.org/2\n#EXTINF:-1,甲\nhttps://example.org/1\n'
               '#EXTINF:-1 group-title="成人",其他\nhttps://example.org/private\n')
        txt = ("成人,#genre#\n其他,https://example.org/private\n地方,#genre#\n"
               "乙,https://example.org/2\n甲,https://example.org/1\n"
               "丙,http://192.168.0.5/live\n丁,http://[::1]/live\n戊,http://localhost/a\n")
        a = probe_live(URL, lambda _: m3u)
        self.assertEqual(a["count"], 2)
        self.assertEqual(a["streams"], frozenset({"https://example.org/1", "https://example.org/2"}))
        self.assertEqual(a, probe_live(URL, lambda _: txt))

    def test_live_rejects_non_directory(self):
        for text in ["#EXTM3U\n#EXTINF:5,\nseg.ts", "甲,https://example.org/1\n乙,https://example.org/1",
                     "甲,https://example.org/1\n乙,https://example.org/2?access_token=placeholder",
                     "甲,https://example.org/1\n乙,http://10.2.3.4/live", "https://example.org/list"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                probe_live(URL, lambda _: text)

    def test_hls_only_fetches_manifest(self):
        for playlist in ['#EXT-X-STREAM-INF:BANDWIDTH=500000\nsub/index.m3u8',
                         '#EXT-X-KEY:METHOD=AES-128,URI="key"\n#EXTINF:3.2,\n../segment.ts']:
            fetch = Mock(return_value="#EXTM3U\n" + playlist)
            self.assertEqual(probe_hls(URL, fetch), {})
            fetch.assert_called_once_with(URL)
        for playlist in ["<html>", "#EXTM3U", "#EXTM3U\n#EXTINF:-1,名称\nhttps://example.org/a",
                         "#EXTM3U\n#EXTINF:6,\n", "#EXTM3U\n#EXTINF:6,\nfile:///tmp/video"]:
            with self.subTest(text=playlist), self.assertRaises(ValueError):
                probe_hls(URL, lambda _: playlist)

    def test_fetch_errors_are_sanitized(self):
        for probe in (probe_hls, probe_live, probe_vod):
            with self.assertRaises(ValueError) as err:
                probe(URL, Mock(side_effect=ValueError("private response")))
            self.assertNotIn("private", str(err.exception))

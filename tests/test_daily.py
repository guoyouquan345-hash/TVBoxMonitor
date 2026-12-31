import json
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from core.subscription import address, catalog, identity, refresh, render, streak

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 28)
NEW = "https://other.example/api.php/provide/vod/"
LIVE = "https://channels.example/plus.m3u"


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.seed = json.loads((ROOT / "config/jx-seed.json").read_text())
        self.config = self.seed
        self.policy = json.loads((ROOT / "config/daily.json").read_text())
        self.policy["feeds"] = {"test": ["https://feed.example/tv.json"]}
        self.policy.pop("weekly_feeds", None)
        self.policy.pop("regional_lists", None)
        self.state = {}
        self.fail = set()
        self.feed = {"sites": [{"name": "新点播", "type": 1, "api": NEW, "header": {"token":"private"}}],
                     "lives": [{"name": "新直播", "type": 0, "url": LIVE}]}

    def probe(self, task, fetch):
        kind, url = task
        if url in self.fail:
            return None
        if kind == "hls":
            return {}
        return {"fingerprint": url, "categories": ["国产剧"], "streams": {url}}

    def run_at(self, offset, deep=False):
        today = TODAY + timedelta(days=offset)
        with patch("core.subscription.check", self.probe):
            self.config, self.state, summary = refresh(
                self.config, self.seed, self.policy, self.state, today,
                lambda u: json.dumps(self.feed), deep=deep)
        return summary

    def test_seed_and_current_roundtrip(self):
        for data in (self.seed, json.loads((ROOT / "jx.json").read_text())):
            self.assertEqual(render(data, self.seed, catalog(data)), data)

    def test_new_and_repeat_day(self):
        self.run_at(0, True)
        self.run_at(0)
        self.assertEqual(self.config, self.seed)
        self.run_at(1)
        self.assertIn(NEW, catalog(self.config)["vod"])
        self.assertIn(LIVE, catalog(self.config)["live"])
        self.assertNotIn("private", json.dumps(self.config))
        n = len(self.config["sites"])
        self.run_at(2)
        self.assertEqual(len(self.config["sites"]), n)

    def test_three_failures_and_recovery(self):
        self.feed = {}
        self.fail = {next(iter(v)) for v in catalog(self.seed).values()}
        self.run_at(0)
        self.run_at(1)
        self.assertEqual(self.config, self.seed)
        self.run_at(2)
        for k in ("vod", "live", "hls"):
            self.assertEqual(len(catalog(self.config)[k]), len(catalog(self.seed)[k]) - 1)
        self.fail.clear()
        self.run_at(3)
        self.run_at(4)
        self.assertEqual(catalog(self.config), catalog(self.seed))

    def test_group_freeze(self):
        self.fail = set(catalog(self.seed)["vod"])
        for i in range(4):
            s = self.run_at(i)
        self.assertTrue(s["vod"]["frozen"])
        self.assertEqual(self.config["sites"], self.seed["sites"])
        self.assertIn(LIVE, catalog(self.config)["live"])

    def test_no_singleton_loss(self):
        self.feed = {}
        self.probe = lambda task, f: {"restricted": True}
        for i in range(4):
            self.run_at(i)
        self.assertEqual(self.config, self.seed)

    def test_weekly_disagreement(self):
        original = self.probe
        seen = set()
        def flaky(task, f):
            if task in seen:
                return None
            seen.add(task)
            return original(task, f)
        self.probe = flaky
        s = self.run_at(0, True)
        self.assertTrue(s["vod"]["uncertain"])
        self.assertFalse(self.state["streaks"])

    def test_invalid_candidates(self):
        self.feed = {"sites": [{"type": 3, "name": "插件", "api": NEW},
                              {"type": 1, "name": "需插件", "api": NEW, "jar": "https://bad.example/a.jar"}],
                     "lives": [{"url": "https://127.0.0.1/tv.m3u", "name": "内网"}]}
        self.run_at(0)
        self.run_at(1)
        self.assertEqual(self.config, self.seed)
        for bad in [LIVE + "?token=x","https://10.0.0.1/secret.txt","file:///a.m3u",
                    "https://user:pass@example.org/tv.txt", "https://localhost/tv.m3u"]:
            self.assertIsNone(address(bad, LIVE, "live"))
        self.assertEqual(address("./foo.txt", LIVE, "live"), "https://channels.example/foo.txt")

    def test_weekly_api_site_and_next_day(self):
        self.policy["weekly_feeds"] = self.policy.pop("feeds")
        self.policy["feeds"] = {}
        self.feed = {"api_site": {"plus": {"api": NEW, "name": "影视"} }}
        self.run_at(0, True)
        self.assertNotIn(NEW, catalog(self.config)["vod"])
        self.run_at(1)
        self.assertIn(NEW, catalog(self.config)["vod"])

    def test_new_vod_requires_manifest_when_samples_provided(self):
        old = self.probe
        def probe(task, f):
            return dict(old(task, f), allow_new=True, samples=[]) if task[1] == NEW else old(task, f)
        self.probe = probe
        self.run_at(0)
        self.run_at(1)
        self.assertNotIn(NEW, catalog(self.config)["vod"])

    def test_same_day_cap_cannot_be_bypassed_by_rerun(self):
        self.policy["max_new_per_group"] = 1
        self.feed["sites"].append(dict(name="第二", type=1, api=NEW.replace("other.", "another.")))
        self.run_at(0)
        self.run_at(1)
        self.run_at(1)
        self.assertEqual(len(self.config["sites"]), len(self.seed["sites"])+1)

    def test_identity_and_gap(self):
        self.assertEqual(identity("vod","https://bfzyapi.com/api.php/provide/vod/"),
                         identity("vod","https://apibfzy.com/api.php/provide/vod"))
        self.assertEqual(identity("live","https://cdn.jsdmirror.com/gh/a/b@main/x.m3u"),
                         identity("live","https://raw.githubusercontent.com/a/b/main/x.m3u"))
        self.assertEqual(streak({"count": -2, "date": "2026-12-25"}, TODAY, False), -1)


if __name__ == "__main__":
    unittest.main()

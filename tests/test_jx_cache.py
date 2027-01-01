from collections import deque
import json
from unittest import TestCase
from unittest.mock import patch

from core import jx_cache as cache


CURRENT = b'{"sites":[{"key":"new"}],"lives":[{}]}'
OLD = CURRENT.replace(b"new", b"old")
KEY = "unit-test-value"
QUEUED = (200, b'{"success":true,"data":{"job_id":"unit-test"}}')


class Network:
    """Only use canned responses. Fail on an unexpected endpoint or secret."""
    def __init__(self, mirror, upstream=(CURRENT,), fastly=CURRENT, api=QUEUED):
        self.calls = []
        self.waits = []
        self.replies = {
            cache.MIRROR: deque(mirror),
            cache.UPSTREAM: deque(upstream),
            cache.FASTLY: deque([fastly]),
            cache.PUBLIC_PURGE: deque([(200, b'{"status":"finished"}')]),
            cache.MIRROR_PURGE: deque([api]),
            cache.RECENT: deque([(503, b"")]),
        }

    def send(self, url, key=""):
        if key != (KEY if url == cache.MIRROR_PURGE else ""):
            raise AssertionError("wrong secret scope")
        self.calls.append(url)
        item = self.replies[url].popleft()
        return (200, item) if isinstance(item, bytes) else item

    def run(self, mode="publish", key=KEY):
        return cache.refresh(CURRENT, mode, key, send=self.send, sleep=self.waits.append)


class CacheTest(TestCase):
    def test_already_synced(self):
        f = Network([CURRENT])
        self.assertTrue(f.run()[0])
        self.assertEqual(f.calls, [cache.MIRROR])

    def test_read_only_at_every_three_hours(self):
        f = Network([OLD])
        self.assertFalse(f.run("check")[0])
        self.assertEqual(f.calls, [cache.MIRROR])

    def test_version_comparison_checks_full_file(self):
        self.assertNotEqual(cache.sample(200, OLD).digest, cache.sample(200, CURRENT).digest)
        f = Network([OLD, CURRENT])
        self.assertTrue(f.run()[0])
        self.assertEqual(f.calls.count(cache.MIRROR_PURGE), 1)

    def test_public_purge_comes_first_and_handles_delayed_upstream(self):
        f = Network([OLD, OLD, OLD, CURRENT], upstream=[OLD, OLD, CURRENT])
        self.assertTrue(f.run()[0])
        self.assertLess(f.calls.index(cache.PUBLIC_PURGE), f.calls.index(cache.MIRROR_PURGE))
        self.assertEqual(f.calls[-1], cache.MIRROR)
        self.assertEqual(f.waits, [5, 15, 10, 20])

    def test_no_secret_and_fastly_behind(self):
        f = Network([OLD, OLD, OLD], upstream=[CURRENT, CURRENT], fastly=OLD)
        ok, lines, failed = f.run(key="")
        self.assertFalse(ok or failed)
        self.assertIn(cache.PUBLIC_PURGE, f.calls)
        self.assertNotIn(cache.MIRROR_PURGE, f.calls)
        self.assertIn("JSDMIRROR_API_KEY", " ".join(lines))

    def test_no_credits_when_public_refresh_is_enough(self):
        f = Network([OLD, CURRENT], upstream=[OLD, CURRENT])
        self.assertTrue(f.run()[0])
        self.assertNotIn(cache.MIRROR_PURGE, f.calls)

    def test_job_accepted_but_no_delivery(self):
        f = Network([OLD] * 7)
        ok, lines, failed = f.run()
        self.assertFalse(ok or failed)
        self.assertIn("已受理", " ".join(lines))
        self.assertEqual(f.calls.count(cache.MIRROR_PURGE), 1)
        self.assertGreater(sum(f.waits), 300)

    def test_new_receipt_confirms_only_the_refresh(self):
        empty = b'{"ok":true,"data":[]}'
        event = {"type": "purge_url", "method": "invalidate", "url": cache.MIRROR,
                 "date": "01-01", "time": "09:54"}
        recorded = json.dumps({"ok": True, "data": [event]}).encode()
        for final in (OLD, CURRENT):
            f = Network([OLD] * 6 + [final], api=(200, b'{}'))
            f.replies[cache.RECENT] = deque([empty, empty, recorded])
            ok, lines, failed = f.run()
            self.assertEqual(ok, final == CURRENT)
            self.assertFalse(failed)
            self.assertIn("新增了原地址", " ".join(lines))
            self.assertEqual(f.calls.count(cache.MIRROR_PURGE), 1)

    def test_positive_response_without_job_id_still_requires_delivery(self):
        for response in (b'{"ok":true}', b'{"success":true}'):
            f = Network([OLD] * 7, api=(200, response))
            ok, lines, failed = f.run()
            self.assertFalse(ok or failed)
            self.assertIn("已受理", " ".join(lines))
            self.assertEqual(f.calls.count(cache.MIRROR_PURGE), 1)

    def test_historical_or_unrelated_receipts_are_not_confirmation(self):
        event = {"type": "purge_url", "method": "invalidate", "url": cache.MIRROR,
                 "date": "01-01", "time": "09:54"}
        previous = json.dumps({"ok": True, "data": [event]}).encode()
        other = dict(event, url=cache.MIRROR + ".other", time="09:55")
        updated = json.dumps({"ok": True, "data": [other, event]}).encode()
        f = Network([OLD, OLD], api=(200, b'{}'))
        f.replies[cache.RECENT] = deque([previous, updated, updated])
        ok, lines, failed = f.run()
        self.assertFalse(ok)
        self.assertTrue(failed)
        self.assertNotIn(other["url"], " ".join(lines))
        self.assertEqual(f.calls.count(cache.MIRROR_PURGE), 1)

    def test_errors_do_not_disclose_or_resubmit(self):
        for code in [0, 200, 301, 401, 403, 429, 500]:
            with self.subTest(code=code):
                f = Network([OLD, OLD], api=(code, KEY.encode()))
                ok, lines, failed = f.run()
                self.assertFalse(ok)
                self.assertTrue(failed)
                self.assertNotIn(KEY, " ".join(lines))
                self.assertEqual(f.calls.count(cache.MIRROR_PURGE), 1)

    def test_200_block_page_is_not_the_subscription(self):
        f = Network([b"<html>verify</html>"])
        self.assertFalse(f.run("check")[0])
        with self.assertRaises(ValueError):
            cache.refresh(b"{}", "publish", KEY, send=f.send)
        self.assertEqual(f.calls, [cache.MIRROR])

    def test_restrict_api_and_no_redirects(self):
        for link in (cache.MIRROR, cache.PUBLIC_PURGE, cache.RECENT, "https://example.org"):
            with self.assertRaises(ValueError):
                cache.request(link, KEY)
        self.assertIsNone(cache.NoRedirect().redirect_request())

    @patch("core.jx_cache.urllib.request.build_opener")
    def test_exact_address_only_and_post_header(self, build):
        response = build.return_value.open.return_value.__enter__.return_value
        response.status, response.read.return_value = QUEUED
        self.assertEqual(cache.request(cache.MIRROR_PURGE, KEY), QUEUED)
        req = build.return_value.open.call_args.args[0]
        self.assertIsInstance(build.call_args.args[0], cache.NoRedirect)
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.full_url, "https://cache.jsdmirror.com/api/v1/purge")
        self.assertEqual(req.get_header("X-api-key"), KEY)
        self.assertEqual(json.loads(req.data), {
            "url": "https://cdn.jsdmirror.com/gh/guoyouquan345-hash/TVBoxMonitor@main/jx.json",
            "method": "invalidate",
        })

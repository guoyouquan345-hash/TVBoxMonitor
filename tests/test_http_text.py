"""Offline protocol tests. Every lookup and socket is a test double."""
import io
import socket
import time
import unittest
from unittest.mock import MagicMock, patch

from core import http_text as h

URL = "https://example.org/data?token=secret&v=123"


def record(ip):
    return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))


def reply(body=b"{}", headers=b"Content-Type: application/json", status=b"200 OK"):
    sock = MagicMock()
    sock.makefile.return_value = io.BytesIO(b"HTTP/1.1 " + status + b"\r\n" + headers + b"\r\n\r\n" + body)
    return sock


def redirect(url):
    return reply(b"", b"Location: " + url, b"302 Found")


class HttpTextTests(unittest.TestCase):
    def setUp(self):
        self.resolve = self.enterContext(patch.object(h.socket, "getaddrinfo", return_value=[record("1.1.1.1")]))
        self.tcp = self.enterContext(patch.object(h.socket, "socket")).return_value.__enter__.return_value
        self.tls = self.enterContext(patch.object(h.ssl, "create_default_context")).return_value

    def test_format_without_dns(self):
        for value in [URL, "https://example.org:443", "https://例子.中国/首页",
                      "https://[2606:4700:4700::1111]/", "https://8.8.8.8"]:
            self.assertTrue(h.valid_url(value), value)
        for value in [None, "", 1, "http://example.org", "ftp://example.org", "https://a:b@example.org",
                      "https://a@127.0.0.1", "https://127.0.0.1", "https://[::1]", "https://[::ffff:7f00:1]",
                      "https://localhost", "https://x.localhost", "https://router.local",
                      "https://10.1.2.3", "https://100.64.0.1", "https://169.254.169.254",
                      "https://224.0.0.1", "https://127.1", "https://0x7f000001", "https://2130706433",
                      "https://example.org:80", "https://example.org:abc", "https://foo.bar#data",
                      "https://a.example/\r\nBad", "https://a.example\\test", "https://[2002:7f00:1::]"]:
            self.assertFalse(h.valid_url(value), value)
        self.resolve.assert_not_called()

    def test_pin_ip_keep_sni_host_query_and_bom(self):
        sock = reply(b"\xef\xbb\xbf{}")
        self.tls.wrap_socket.return_value = sock
        self.assertEqual(h.fetch(URL), "{}")
        self.resolve.assert_called_once()
        self.tcp.connect.assert_called_once_with(("1.1.1.1", 443))
        self.tls.wrap_socket.assert_called_once_with(self.tcp, server_hostname="example.org")
        request = sock.sendall.call_args.args[0]
        self.assertIn(b"Host: example.org\r\n", request)
        self.assertIn(b"GET /data?token=secret&v=123 HTTP/1.1", request)

    def test_reject_mixed_addresses(self):
        self.resolve.return_value.append(record("192.168.0.50"))
        with self.assertRaises(ValueError):
            h.fetch(URL)
        self.tcp.connect.assert_not_called()

    def test_recheck_same_host_after_redirect(self):
        self.resolve.side_effect = [[record("1.1.1.1")], [record("127.0.0.1")]]
        self.tls.wrap_socket.return_value = redirect(b"/rebind")
        with self.assertRaises(ValueError):
            h.fetch(URL)
        self.tcp.connect.assert_called_once()

    def test_bad_redirects(self):
        for target in [b"//localhost/a", b"https://10.0.0.1", b"http://example.org", b"file:///path"]:
            self.tls.wrap_socket.return_value = redirect(target)
            with self.assertRaises(ValueError):
                h.fetch(URL)
        self.assertEqual(self.tcp.connect.call_count, 4)

    def test_public_redirect_limit_and_m3u(self):
        self.tls.wrap_socket.side_effect = [redirect(b"//other.org/test"), redirect(b"/next"),
            redirect(b"third"), reply(b"#EXTM3U\n", b"Content-Type: application/vnd.apple.mpegurl")]
        self.assertEqual(h.fetch(URL), "#EXTM3U\n")
        self.assertEqual(self.tls.wrap_socket.call_args.kwargs["server_hostname"], "other.org")
        self.tls.wrap_socket.side_effect = [redirect(b"/next") for _ in range(4)]
        with self.assertRaises(ValueError):
            h.fetch(URL)
        self.assertEqual(self.resolve.call_count, 8)

    def test_reject_video_without_reading(self):
        with self.assertRaises(ValueError):
            h.fetch("https://example.org/movie.mp4?secret")
        self.resolve.assert_not_called()
        self.tls.wrap_socket.return_value = reply(b"data", b"Content-Type: video/mp4")
        with patch.object(h.http.client.HTTPResponse, "read1") as read:
            with self.assertRaises(ValueError):
                h.fetch(URL)
            read.assert_not_called()

    def test_mislabeled_json_or_playlist(self):
        header = b"Content-Type: text/html;charset=utf-8"
        for data in (' {"list": [{"id": 7}]}', '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=10\nsub.m3u8',
                     '#EXTM3U\n#EXT-X-TARGETDURATION:3\n#EXTINF:3,\nclip.ts'):
            with self.subTest(data=data):
                self.tls.wrap_socket.return_value = reply(data.encode("utf-8-sig"), header)
                self.assertEqual(h.fetch(URL), data)

    def test_html_errors_do_not_pass_as_json_or_playlist(self):
        for body in [b"<!doctype html>", b"[]", b'{"v":NaN}', b"{}<script></script>", b"{broken}",
                     b"#EXTM3U\n", b"#EXTM3U\n#EXTINF:1,\n<html>oops</html>",
                     b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=10", b"Login required"]:
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.tls.wrap_socket.return_value = reply(body, b"Content-Type: text/html")
                h.fetch(URL)

    def test_limits_and_no_secrets(self):
        with patch.object(h, "_MAX", 8):
            for sock in [reply(b"123456789"), reply(b"{}", b"Content-Length: 9"),
                         reply(b"{}", b"Content-Length: 3"), reply(b"\x00"),
                         reply(b"secret", b"Content-Encoding: gzip"), reply(b"<html>"),
                         reply(b"secret", status=b"403 secret")]:
                self.tls.wrap_socket.return_value = sock
                with self.assertRaises(ValueError) as error:
                    h.fetch(URL)
                self.assertNotIn("secret", str(error.exception))
        self.resolve.side_effect = OSError("secret")
        with self.assertRaises(ValueError) as error:
            h.fetch(URL)
        self.assertIsNone(error.exception.__context__)
        self.assertNotIn("secret", str(error.exception))

    def test_whole_request_deadline(self):
        with patch.object(h, "_SECONDS", 0.01), patch.object(h, "_read", side_effect=lambda *_: time.sleep(.1)):
            with self.assertRaises(ValueError):
                h.fetch(URL)

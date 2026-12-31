"""Read only small, public HTTPS text resources. No cookies, credentials or plugins."""
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from concurrent.futures import Future
from threading import Thread
from urllib.parse import quote, unquote, urljoin, urlsplit

class Restricted(ValueError):
    """A rate or location limit is not evidence the source has gone away."""


_MAX = 6 * 1024 * 1024
_SECONDS = 20
_REDIRECTS = {301, 302, 303, 307, 308}
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_MEDIA = re.compile(r"\.(?:mp[234]|m4[asv]|ts|mkv|mov|flv|avi|webm|aac|wav|ogg|flac|jar|apk|zip)$", re.I)
_MIME = {
    "text/plain", "text/json", "text/x-mpegurl", "application/json",
    "application/vnd.apple.mpegurl", "application/x-mpegurl", "application/mpegurl",
    "audio/mpegurl", "audio/x-mpegurl", "application/octet-stream",
}
# Explicit exclusions for older ipaddress data, transition networks and scoped addresses.
_EXCLUDE = tuple(map(ipaddress.ip_network, (
    "192.0.0.0/24", "192.88.99.0/24", "2001::/23", "2002::/16", "3fff::/20",
)))
_V6_UNICAST = ipaddress.ip_network("2000::/3")


def _public(address):
    if "%" in address:
        return False
    ip = ipaddress.ip_address(address)
    return (ip.is_global and not ip.is_multicast and not ip.is_reserved
            and (ip.version == 4 or ip in _V6_UNICAST)
            and not any(ip in net for net in _EXCLUDE))


def _target(url):
    if (not isinstance(url, str) or len(url) > 8192
            or re.search(r"[\s\x00-\x1f\x7f\\#]", url)):
        raise ValueError
    p = urlsplit(url)
    if (p.scheme != "https" or not p.hostname or p.port not in (None, 443)
            or "@" in p.netloc or "%" in p.netloc or p.netloc.endswith(":")):
        raise ValueError
    host = p.hostname.encode("idna").decode("ascii").lower()
    if "[" in p.netloc:
        if not re.fullmatch(r"\[[a-fA-F0-9:./]+\](?::443)?", p.netloc) or ":" not in host:
            raise ValueError
    try:
        ipaddress.ip_address(host)
    except ValueError:
        # Reject integer/hex/octal IPv4 aliases, single labels, and local DNS suffixes.
        labels = host.split(".")
        if (len(labels) < 2 or len(host) > 253 or not all(_LABEL.fullmatch(x) for x in labels)
                or re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)", labels[-1])
                or labels[-1] in {"local", "localhost", "internal", "lan", "home", "arpa"}):
            raise ValueError
    else:
        if not _public(host):
            raise ValueError
    path = quote(p.path or "/", safe="/%:@!$&'()*+,;=-._~")
    if p.query:
        path += "?" + quote(p.query, safe="/?%:@!$&'()*+,;=-._~")
    return host, path


def valid_url(url: str) -> bool:
    """Syntax and literal-address checks only. Every request also checks DNS."""
    try:
        _target(url)
        return True
    except (ValueError, TypeError):
        return False


def _remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return min(left, 8.0)


def _connect(host, deadline):
    # Validate the whole answer set, then dial only those numeric socket addresses.
    # The TLS layer still checks the original hostname, not the selected IP.
    records = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not records or not all(_public(a[4][0]) for a in records):
        raise ValueError
    context = ssl.create_default_context()
    for family, kind, proto, _, endpoint in records:
        try:
            with socket.socket(family, kind, proto) as raw:
                raw.settimeout(_remaining(deadline))
                raw.connect(endpoint)
                raw.settimeout(_remaining(deadline))
                return context.wrap_socket(raw, server_hostname=host)
        except ssl.SSLError:
            raise
        except OSError:
            continue
    raise ValueError


def _invalid_number(_):
    # Python's decoder otherwise accepts NaN and Infinity outside the JSON spec.
    raise ValueError


def _check_mislabeled(text):
    """Some CMS and playlist endpoints send their data as text/html."""
    body = text.strip()
    if body.startswith("{"):
        if not isinstance(json.loads(body, parse_constant=_invalid_number), dict):
            raise ValueError
        return
    lines = iter(body.splitlines())
    if next(lines, "") != "#EXTM3U" or "<" in body or ">" in body:
        raise ValueError
    expecting_uri = found_uri = False
    for line in lines:
        line = line.strip()
        if line.startswith(("#EXTINF:", "#EXT-X-STREAM-INF:")):
            expecting_uri = True
        elif line and not line.startswith("#"):
            if not expecting_uri or re.search(r"\s", line):
                raise ValueError
            expecting_uri, found_uri = False, True
    if expecting_uri or not found_uri:
        raise ValueError


def _text(response, deadline):
    mime = response.headers.get_content_type().lower()
    encoding = response.getheader("Content-Encoding", "identity").lower().strip()
    if (mime not in _MIME and mime != "text/html" and not mime.endswith("+json")) or encoding != "identity":
        raise ValueError
    length = response.getheader("Content-Length")
    if length is not None and (not length.isdigit() or int(length) > _MAX):
        raise ValueError
    data = bytearray()
    while True:
        _remaining(deadline)
        chunk = response.read1(min(65536 if data else 1024, _MAX + 1 - len(data)))
        if not chunk:
            break
        if len(data) + len(chunk) > _MAX or re.search(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", chunk):
            raise ValueError
        data.extend(chunk)
    if not data or (length is not None and int(length) != len(data)):
        raise ValueError
    charset = response.headers.get_content_charset()
    text = data.decode("gb18030" if charset in {"gb2312", "gbk", "gb18030"} else "utf-8-sig")
    if not text.strip() or text.lstrip().startswith("<"):
        raise ValueError
    if mime == "text/html":
        _check_mislabeled(text)
    return text


def _read(url, deadline):
    for hop in range(4):
        host, target = _target(url)
        if _MEDIA.search(unquote(urlsplit(url).path).rstrip("/")):
            raise ValueError
        _remaining(deadline)
        # Use a preconnected TLS socket. HTTPConnection supplies only HTTP framing.
        conn = http.client.HTTPConnection(host, 443, timeout=_remaining(deadline))
        conn.auto_open = False
        conn.set_debuglevel(0)
        try:
            conn.sock = _connect(host, deadline)
            conn.request("GET", target, headers={
                "Host": f"[{host}]" if ":" in host else host,
                "Accept-Encoding": "identity", "User-Agent": "TVBoxMonitor/1.0",
                "Connection": "close",
            })
            with conn.getresponse() as response:
                if response.status == 200:
                    return _text(response, deadline)
                if response.status in (403, 429, 451):
                    raise Restricted
                location = response.getheader("Location")
                if response.status not in _REDIRECTS or not location or hop == 3:
                    raise ValueError
                url = urljoin(url, location)
        finally:
            conn.close()
    raise ValueError


def fetch(url: str) -> str:
    """Limit the entire operation including DNS and redirects. Never expose remote errors."""
    result = Future()
    deadline = time.monotonic() + _SECONDS

    def run():
        try:
            result.set_result(_read(url, deadline))
        except Restricted:
            result.set_result(Restricted())
        except Exception:
            result.set_result(None)

    try:
        # Socket timeouts alone do not bound DNS lookup or a trickling response.
        Thread(target=run, daemon=True).start()
        text = result.result(timeout=max(0, deadline - time.monotonic()))
        if isinstance(text, Restricted):
            raise text
        if text is not None:
            return text
    except Restricted:
        raise
    except Exception:
        pass
    raise ValueError("无法读取公开 HTTPS 文本")

"""Metadata-only TVBox probes. Only the supplied text fetcher makes requests."""

from __future__ import annotations

from .http_text import Restricted

import hashlib
import ipaddress
import json
import math
import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit


_EXCLUDE = re.compile(
    r"成人|色情|情色|伦理|倫理|福利|里番|裏番|三级|三級|无码|無碼|性爱|性愛|写真|寫真|"
    r"裸聊|成人视频|激情|女优|女優|小电影|赌场|博彩|黄片|限制级|18禁|18\+|"
    r"成人向|porn|xxx|adult|hentai|sex|nsfw|\bav\b", re.I
)
_FILM = re.compile(r"电影|電影|剧|劇|片|影集|电视剧|movies?|series|drama", re.I)
_OTHER = re.compile(r"综艺|綜藝|动漫|動漫|动画|動畫|纪录|紀錄|记录|科普|少儿|体育|短视频|音乐")
_SECRET = re.compile(r"(?:access[_-]?)?token|pass(word|wd)?|user(name)?|uid|cookie|secret|"
                     r"auth(orization)?|(?:auth[_-]?|api[_-]?)?key|pwd|sign(ature)?", re.I)
_PREFERRED = ("国产剧", "内地剧", "大陆剧", "剧情片", "动作片", "喜剧片")


def _web(value):
    """Filter embedded links without resolving hosts or following links."""
    if not isinstance(value, str) or re.search(r'[\s\\<>"\x00-\x1f]', value):
        return False
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").rstrip(".")
        if (parts.scheme not in ("http", "https") or not host or parts.username is not None
                or parts.port == 0 or "%" in host or host.endswith((".local", ".lan", ".internal", ".localhost"))
                or any(_SECRET.fullmatch(k) for k, _ in parse_qsl(parts.query, keep_blank_values=True))):
            return False
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return ("." in host and not re.fullmatch(r"(?:0x[\da-f]+|\d+)(?:\.(?:0x[\da-f]+|\d+))*", host)
                    and all(re.fullmatch(r"[\w-]+", label) for label in host.split(".")))
        return ip.is_global and not ip.is_multicast
    except ValueError:
        return False


def _text(url, fetch):
    if not _web(url):
        raise ValueError("无效的公开地址")
    try:
        body = fetch(url)
    except Restricted:
        raise
    except Exception:
        raise ValueError("获取清单失败") from None
    if not isinstance(body, str) or not body.strip():
        raise ValueError("清单内容为空")
    return body.lstrip("\ufeff").strip()


def _fingerprint(rows):
    data = json.dumps(sorted(set(rows)), separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def _label(row, key):
    value = row.get(key)
    return value.strip() if isinstance(value, str) else ""


def _id(row, key):
    value = row.get(key)
    if type(value) in (int, str) and re.fullmatch(r"[\w.-]{1,128}", str(value)):
        return str(value)
    return ""


def _catalogue(url, fetch, **params):
    if params:
        p = urlsplit(url)
        query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                 if k not in {"ac", "t", "pg", "ids"}]
        url = urlunsplit(p._replace(query=urlencode(query + list(params.items())), fragment=""))
    try:
        data = json.loads(_text(url, fetch))
    except (json.JSONDecodeError, RecursionError):
        raise ValueError("点播返回的不是有效 JSON") from None
    if not isinstance(data, dict) or not isinstance(data.get("list"), list):
        raise ValueError("点播缺少列表")
    rows = [row for row in data["list"] if isinstance(row, dict)
            and _id(row, "vod_id") and _label(row, "vod_name")
            and not _EXCLUDE.search(_label(row, "type_name") + " " + _label(row, "vod_name"))]
    if not rows:
        raise ValueError("没有可用影片")
    return data, rows


def probe_vod(url, fetch):
    """Check one normal class and its first title using the native type 1 CMS API."""
    data, home = _catalogue(url, fetch)
    classes = data.get("class")
    if not isinstance(classes, list):
        raise ValueError("点播缺少分类")
    categories = {}
    for item in classes:
        if not isinstance(item, dict):
            continue
        name, tid = _label(item, "type_name"), _id(item, "type_id")
        if (tid and name and len(name) <= 32 and not _EXCLUDE.search(name)
                and (_FILM.search(name) or _OTHER.search(name))):
            categories.setdefault(name, tid)
    # Many CMS deployments return no items for parent classes like 电影.
    chosen = next((name for name in _PREFERRED if name in categories), None)
    if chosen is None:
        chosen = next((name for name in categories if _FILM.search(name)), None)
    if chosen is None:
        raise ValueError("没有常规电影或剧集分类")
    _, titles = _catalogue(url, fetch, ac="detail", t=categories[chosen], pg=1)
    vid = _id(titles[0], "vod_id")
    _, details = _catalogue(url, fetch, ac="detail", ids=vid)
    first = details[0]
    if _id(first, "vod_id") != vid or not _label(first, "vod_play_from"):
        raise ValueError("详情不匹配或缺少播放线路")
    episodes = re.split(r"\$\$\$|#", _label(first, "vod_play_url"))
    if not any(_web(ep.partition("$")[2].strip() if "$" in ep else ep.strip()) for ep in episodes):
        raise ValueError("详情缺少可用播放地址")
    fingerprint = _fingerprint((_id(v, "vod_id"), _label(v, "vod_name")) for v in home[:20])
    urls = [ep.partition("$")[2].strip() if "$" in ep else ep.strip() for ep in episodes]
    direct = any(_web(v) and urlsplit(v).path.lower().endswith((".m3u8", ".mp4")) for v in urls)
    tests = []
    for row in titles[:4]:
        for piece in re.split(r"\$\$\$|#", _label(row, "vod_play_url")):
            link = piece.split("$", 1)[-1].strip()
            if link.startswith("https://") and link.lower().endswith(".m3u8") and "?" not in link and _web(link):
                tests.append(link)
                break
    return {"samples": list(dict.fromkeys(tests))[:2], "categories": [chosen, *(k for k in categories if k != chosen)], "fingerprint": fingerprint,
            "allow_new": direct}


def _channels(text):
    pending, group = "", ""
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#EXTINF:"):
            # Ignore commas inside quoted M3U attributes.
            meta = re.sub(r'"[^"]*"', "", line)
            pending = meta.partition(",")[2].strip() if not _EXCLUDE.search(line) else ""
        elif line.startswith("#EXTGRP:") and _EXCLUDE.search(line):
            pending = ""
        elif not line or line.startswith("#"):
            continue
        elif line.lower().startswith(("http://", "https://")):
            if pending:
                yield pending, line
            pending = ""
        else:
            pending = ""
            name, _, address = line.partition(",")
            name, address = name.strip(), address.strip()
            if address == "#genre#":
                group = name
            elif name and not _EXCLUDE.search(group):
                for link in address.split("#"):
                    yield name, link.strip()


def probe_live(url, fetch):
    """Validate a channel directory. Keep streams in memory, out of reports."""
    text = _text(url, fetch)
    # Reject a mixed list for automatic publication, even if some rows pass.
    blocked = re.search(r"(?im)(?:file|proxy|javascript|clan|csp)://|^(?:click|parse|script)=|"
                        r"https?://(?:localhost|0\.0\.0\.0|127\.|10\.|192\.168\.|172\.(?:1[6-9]|2[0-9]|3[01])\.|"
                        r"169\.254\.|\[::1\])|[?&](?:password|cookie|access_token|username)=", text)
    unsafe = blocked or any(_EXCLUDE.search(s) for s in text.splitlines()
                            if s.startswith("#EXTINF:") or "#genre#" in s)
    channels = {(name, link) for name, link in _channels(text)
                if len(name) <= 120 and not _EXCLUDE.search(name) and _web(link)}
    names = {name for name, _ in channels}
    streams = frozenset(link for _, link in channels)
    if len(names) < 2 or len(streams) < 2:
        raise ValueError("直播清单缺少多个有效频道")
    samples = sorted({link for link in streams if link.startswith("https://")
                      and link.lower().endswith(".m3u8") and "?" not in link and "#" not in link})
    return {"samples": samples[:2], "count": len(names), "fingerprint": _fingerprint(channels), "streams": streams, "allow_new": not unsafe}


def probe_hls(url, fetch):
    """Inspect one manifest only. Never request variants, segments or keys."""
    lines = _text(url, fetch).splitlines()
    if not lines or lines[0].strip() != "#EXTM3U":
        raise ValueError("缺少 HLS 标记")
    pending = False
    for raw in lines[1:]:
        line = raw.strip()
        if line.startswith("#EXT-X-STREAM-INF:"):
            pending = bool(re.search(r"\bBANDWIDTH=[1-9]\d*", line))
        elif line.startswith("#EXTINF:"):
            try:
                duration = float(line.partition(":")[2].split(",")[0])
                pending = math.isfinite(duration) and duration > 0
            except ValueError:
                pending = False
        elif line and not line.startswith("#"):
            if pending and _web(urljoin(url, line)):
                return {}
            pending = False
    raise ValueError("HLS 缺少有效分片或子清单")

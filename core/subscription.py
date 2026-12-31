"""Maintain the single public subscription without importing upstream code."""
from __future__ import annotations

import copy
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import urljoin, urlsplit, urlunsplit

from .http_text import valid_url, Restricted
from .verified_plugins import verified
from .probes import probe_hls, probe_live, probe_vod

KINDS = {"vod": "api", "live": "url", "hls": "url"}
PROBES = {"vod": probe_vod, "live": probe_live, "hls": probe_hls}
ALIASES = {
    "bfzyapi.com": "apibfzy.com", "cj.lziapi.com": "lzzyapi.com",
    "caiji.dyttzyapi.com": "api.dyttcj.com", "ffzy5.tv": "ffzy.tv",
    "suonizy.com": "suoniapi.com", "360zyzz.com": "360zy.com",
    "api.wujinapi.cc": "api.wujinapi.com", "api.wujinapi.me": "api.wujinapi.com",
}
BLOCKED = re.compile(r"成人|福利|情色|伦理|色情|博彩|三级片|成人视频|18禁|写[真眞]|私密|成人向|porn|xxx|nsfw|qist|"
                     r"/dom_3\.txt|/oversea_|/yylunbo\.m3u|peterhchina.github.io/iptv/CNTV-V4", re.I)
LABEL = re.compile(r"[^一-鿿a-zA-Z0-9 ._·-]")


def short_id(value):
    return hashlib.sha256(value.encode()).hexdigest()[:16]


def public_url(url):
    return (isinstance(url, str) and valid_url(url) and not urlsplit(url).query
            and not urlsplit(url).fragment)


def address(raw, base, kind):
    """Only ingest fixed public endpoints. Drop optional CMS list parameters."""
    if not isinstance(raw, str) or not 1 <= len(raw) <= 320:
        return None
    try:
        u = urlsplit(urljoin(base, raw.strip()))
        if u.scheme not in ("http", "https") or not u.hostname or u.port not in (None, 443):
            return None
        if not u.hostname.isascii() or u.username is not None or u.fragment or (u.query and (kind != "vod" or u.query != "ac=list")):
            return None
        if (not re.fullmatch(r"/[a-zA-Z0-9./_:@+-]*", u.path)
                or re.search(r"(?i)(?:[a-z0-9_-]{36,}|\.(?:exe|jar|py|js|apk|zip|bmp|png|mp4|ts)$)", u.path)
                or BLOCKED.search(raw)):
            return None
        if kind == "live" and u.hostname in ("gh-proxy.org", "gh-proxy.com", "ghproxy.net"):
            match = re.fullmatch(r"/(?:https://)?raw[.]githubusercontent[.]com/([^/]+/[^/]+)/(?:refs/heads/)?([^/]+)/(.+)", u.path)
            if match:
                u = urlsplit(f"https://cdn.jsdmirror.com/gh/{match[1]}@{match[2]}/{match[3]}")
        if u.hostname == "raw.githubusercontent.com" and kind == "live":
            parts = u.path.strip("/").split("/", 3)
            if len(parts) == 4:
                u = urlsplit(f"https://cdn.jsdmirror.com/gh/{parts[0]}/{parts[1]}@{parts[2]}/{parts[3]}")
        if kind == "live" and not u.path.lower().endswith((".m3u", ".txt", ".m3u8")):
            return None
        if kind == "vod" and not re.search(r"/(provide/vod|maccms)/?$", u.path, re.I):
            return None
        value = urlunsplit(("https", u.hostname, u.path, "", ""))
        return value if public_url(value) else None
    except ValueError:
        return None


def identity(kind, url):
    p = urlsplit(url)
    host = p.hostname.lower()
    if kind == "vod":
        host = ALIASES.get(host, host)
    if host in {"gh-proxy.org", "gh-proxy.com", "ghproxy.net"}:
        proxied = re.fullmatch(r"/(?:https://)?raw[.]githubusercontent[.]com/([^/]+/[^/]+)/(?:refs/heads/)?([^/]+)/(.+)", p.path)
        if proxied:
            return "github/" + proxied[1].lower() + "/" + proxied[2] + "/" + proxied[3]
    repo = None
    if host == "raw.githubusercontent.com":
        repo = re.fullmatch(r"/([^/]+/[^/]+)/([^/]+)/(.+)", p.path)
    if host.endswith((".jsdelivr.net", ".jsdmirror.com", ".jsdmirror.cn")):
        repo = re.fullmatch(r"/gh/([^/]+/[^/]+)@([^/]+)/(.+)", p.path)
    if repo:
        return "github/" + repo[1].lower() + "/" + repo[2] + "/" + repo[3]
    return host + p.path.rstrip("/")


def read_feed(pair, fetch):
    name, urls = pair
    for base in urls:
        try:
            data = json.loads(fetch(base).lstrip("\ufeff"))
            if not isinstance(data, dict) or "urls" in data:
                continue
            if isinstance(data.get("api_site"), dict):
                data = {"sites": [dict(x, type=1) for x in data["api_site"].values()
                                  if isinstance(x, dict) and not x.get("adult")]}
            rows = []
            for key, kind, wanted in (("sites", "vod", 1), ("lives", "live", 0)):
                items = data.get(key, [])
                if not isinstance(items, list):
                    continue
                for row in items[:600]:
                    if not isinstance(row, dict) or str(row.get("type", 0)) != str(wanted):
                        continue
                    if any(row.get(k) for k in ("jar", "ext", "playUrl", "spider", "click", "groups")):
                        continue
                    if kind == "live" and row.get("api"):
                        continue
                    label = row.get("name")
                    if not isinstance(label, str) or BLOCKED.search(label):
                        continue
                    url = address(row.get(KINDS[kind]), base, kind)
                    if not url:
                        continue
                    title = " ".join(LABEL.sub(" ", label).split())[:22].strip()
                    if not title or re.search(r"(?i)https?|token|密码|扫码|微信|广告", title):
                        continue
                    rows.append((kind, url, title))
            if rows:
                return name, rows
        except (ValueError, RecursionError, OSError):
            pass
    return name, []


def catalog(config):
    result = {k: {} for k in KINDS}
    verified(config)
    for item in config["sites"]:
        if item.get("type") == 3:
            continue
        if item.get("type") != 1:
            raise ValueError("仅支持原生点播及核验清单中的插件")
        if item["api"] in result["vod"]:
            raise ValueError("点播接口重复")
        result["vod"][item["api"]] = item
    for item in config["lives"]:
        if item.get("url"):
            if item["url"] in result["live"]:
                raise ValueError("直播列表重复")
            result["live"][item["url"]] = item
        for group in item.get("groups", []):
            for channel in group["channel"]:
                for url in channel["urls"]:
                    result["hls"][url] = {"name": channel["name"], "url": url}
    if not all(public_url(url) for entries in result.values() for url in entries):
        raise ValueError("订阅包含非公开 HTTPS 地址")
    return result


def check(task, fetch):
    kind, url = task
    try:
        return PROBES[kind](url, fetch)
    except Restricted:
        return {"restricted": True}
    except (ValueError, OSError, RecursionError):
        return None


def streak(previous, today, success):
    sign = 1 if success else -1
    if not previous:
        return sign
    count = previous["count"]
    days = (today - date.fromisoformat(previous["date"])).days
    if days < 0:
        raise ValueError("检测日期不能倒退")
    if count * sign > 0 and days in (0, 1):
        return count + sign * days
    return sign


def new_entry(kind, url, label, info, items):
    occupied = {v["name"] for v in items.values()}
    if label in occupied:
        label += " · " + short_id(url)[:5]
    if kind == "live":
        return {"name": label, "type": 0, "url": url, "timeout": 12}
    cats = [s for s in info["categories"] if re.fullmatch(r"[一-鿿a-zA-Z0-9 ·-]{1,16}", s)]
    if not cats:
        return None
    return {"key": "jx_" + short_id(url), "name": label, "type": 1, "api": url,
            "searchable": 0, "quickSearch": 0, "filterable": 0, "categories": cats[:40]}


def render(current, seed, chosen):
    out = copy.deepcopy(current)
    out["sites"] = list(chosen["vod"].values()) + verified(current)
    # Rebuild the local bundle from its original structure, including recovered lines.
    groups = {}
    for bundle in current["lives"] + seed["lives"]:
        if not bundle.get("groups"):
            continue
        dst = groups.setdefault(bundle["name"], dict(bundle, groups=[]))
        for group in bundle["groups"]:
            g = next((x for x in dst["groups"] if x["name"] == group["name"]), None)
            if g is None:
                g = dict(group, channel=[])
                dst["groups"].append(g)
            for channel in group["channel"]:
                c = next((x for x in g["channel"] if x["name"] == channel["name"] and x.get("number") == channel.get("number")), None)
                if c is None:
                    c = dict(channel, urls=[])
                    g["channel"].append(c)
                c["urls"].extend(u for u in channel["urls"] if u in chosen["hls"] and u not in c["urls"])
    for b in groups.values():
        for g in b["groups"]:
            g["channel"] = [c for c in g["channel"] if c["urls"]]
        b["groups"] = [g for g in b["groups"] if g["channel"]]
    lives = []
    todo = dict(chosen["live"])
    for row in current["lives"]:
        if row.get("url") in todo:
            lives.append(todo.pop(row["url"]))
        elif row.get("name") in groups:
            group = groups.pop(row["name"])
            if group["groups"]:
                lives.append(group)
    out["lives"] = lives + [g for g in groups.values() if g["groups"]] + list(todo.values())
    if not out["sites"] or not out["lives"] or "urls" in out:
        raise ValueError("不能发布空订阅或多仓订阅")
    for values in ([r["key"] for r in out["sites"]], [r["name"] for r in out["lives"]]):
        if len(values) != len(set(values)):
            raise ValueError("检测到重复键或直播入口名称")
    if any(set(catalog(out)[k]) != set(chosen[k]) for k in KINDS):
        raise ValueError("最终订阅未通过完整性检查")
    return out


def refresh(current, seed, policy, old_state, today, fetch, deep=False):
    active = catalog(current)
    baseline = catalog(seed)
    pool = {k: dict(active[k]) for k in KINDS}
    labels = {k: {} for k in KINDS}
    for k in KINDS:
        for url, item in baseline[k].items():
            pool[k].setdefault(url, item)
    regional = {item["url"] for item in policy.get("regional_lists", []) if item.get("carrier_only")}
    def run_task(task):
        k, url = task
        result = check(task, fetch)
        if (not result or "samples" not in result or not result.get("allow_new")
                or url in active[k] or url in regional):
            return result
        # Stronger admission test: a public HLS manifest must open, even if the
        # metadata API itself responds normally. No key or media segment reads.
        result["allow_new"] = any(check(("hls", v), fetch) == {} for v in result["samples"])
        return result

    with ThreadPoolExecutor(max_workers=6) as executor:
        sources = dict(policy["feeds"])
        if deep or old_state.get("follow_up") == today.isoformat():
            sources.update(policy.get("weekly_feeds", {}))
        feeds = dict(executor.map(lambda pair: read_feed(pair, fetch), sources.items()))
        known = {k: {identity(k, u) for u in pool[k]} for k in KINDS}
        static = [("live", item["url"], item["name"]) for item in policy.get("regional_lists", [])
                  if public_url(item["url"])]
        for rows in [static, *feeds.values()]:
            for k, url, label in rows:
                alias = identity(k, url)
                if alias in known[k] or len(labels[k]) >= (100 if deep else 75):
                    continue
                pool[k][url] = None
                labels[k][url] = label
                known[k].add(alias)
        jobs = [(k, u) for k in KINDS for u in pool[k]]
        results = dict(zip(jobs, executor.map(run_task, jobs)))

        if deep:
            # Two independent reads on the weekly run. A disagreement cannot add or remove.
            second = executor.map(run_task, jobs)
            for task, again in zip(jobs, second):
                first = results[task]
                if (first is None) != (again is None) or (again and again.get("restricted")):
                    results[task] = {"restricted": True}
                elif first is not None and again is not None and not again.get("allow_new", True):
                    first["allow_new"] = False
    state = {"date": today.isoformat(), "streaks": {}}
    if deep:
        state["follow_up"] = date.fromordinal(today.toordinal()+1).isoformat()
    previous_additions = old_state.get("added_today", {}) if old_state.get("date") == today.isoformat() else {}
    state["added_today"] = {}
    summary = {"date": today.isoformat(), "deep": deep, "feeds": {f: bool(rows) for f, rows in feeds.items()}}
    chosen = {k: dict(active[k]) for k in KINDS}
    for k in KINDS:
        old = active[k]
        uncertain = {u for u in pool[k] if (results[k, u] or {}).get("restricted")}
        good = [u for u in old if results[k, u] is not None and u not in uncertain]
        frozen = bool(old) and len(good)*100 < len(old)*policy["min_healthy_percent"]
        log = {"checked": len(old), "healthy": len(good), "frozen": frozen,
               "failed": [item["name"] for u, item in old.items() if u not in good and u not in uncertain],
               "uncertain": [item["name"] for u, item in old.items() if u in uncertain],
               "candidates": len(pool[k])-len(old), "passed_candidates": 0,
               "added": [], "removed": []}
        summary[k] = log
        prints = {results[k, u].get("fingerprint") for u in good}
        covered = set()
        for u in good:
            covered.update(results[k, u].get("streams", ()))
        for u, item in pool[k].items():
            data = results[k, u]
            present = u in old
            if frozen or u in uncertain or (present and data is not None) or (not present and data is None):
                continue
            if not present:
                if item is None and not data.get("allow_new", True):
                    continue
                fp = data.get("fingerprint")
                if fp and fp in prints:
                    continue
                streams = data.get("streams")
                if streams and streams <= covered:
                    continue
                log["passed_candidates"] += 1
            sid = short_id(k + ":" + u)
            count = streak(old_state.get("streaks", {}).get(sid), today, data is not None)
            if present and count <= -policy["remove_after_days"]:
                del chosen[k][u]
                log["removed"].append(item["name"])
            elif (not present and count >= policy["add_after_days"]
                  and previous_additions.get(k, 0) + len(log["added"]) < policy["max_new_per_group"]):
                row = item or new_entry(k, u, labels[k][u], data, chosen[k])
                if row:
                    chosen[k][u] = row
                    log["added"].append(row["name"])
                    prints.add(fp)
                    covered.update(streams or ())
            else:
                state["streaks"][sid] = {"date": today.isoformat(), "count": count}
        state["added_today"][k] = previous_additions.get(k, 0) + len(log["added"])
        log["published"] = len(chosen[k])
    output = render(current, seed, chosen)
    summary["changed"] = output != current
    return output, state, summary

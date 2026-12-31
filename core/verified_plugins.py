"""Only retain exact, play-tested per-site entries. Do not run third-party code in daily.py."""
import hashlib
import json
from pathlib import Path

from .http_text import valid_url

MANIFEST = Path(__file__).resolve().parents[1] / "config" / "verified-plugins.json"


def signature(site):
    return hashlib.sha256(json.dumps(site, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def verified(config):
    plugins = [row for row in config['sites'] if row.get('type') == 3]
    if not plugins:
        return []
    manifest = json.loads(MANIFEST.read_text(encoding='utf8'))
    seen = set()
    for site in plugins:
        lock = manifest.get(site['key'], {})
        code = site.get('jar') or site['api']
        if (lock.get('client') != '5.1.6' or lock.get('site_sha256') != signature(site)
                or not isinstance(code,str) or not valid_url(code.split(';md5;')[0])
                or not lock.get('run') or not lock.get('file_sha256')
                or lock.get('duration_ms',0) < 5000
                or lock.get('frames',0) <= 50):
            raise ValueError('插件条目未核验或已被更改')
        key = lock['file_sha256'], site['api'] if 'jar' in site else '', lock.get('ext_sha256','')
        if key in seen:
            raise ValueError('插件内容、类和规则重复')
        seen.add(key)
    return plugins


def fingerprint(url):
    """Hash at most 4 MiB over HTTPS without following redirects or executing the response."""
    import http.client
    import time
    from .http_text import _target, _connect, _remaining

    deadline = time.monotonic() + 15
    host, path = _target(url)
    conn = http.client.HTTPConnection(host, 443, timeout=8)
    conn.auto_open = False
    try:
        conn.sock = _connect(host, deadline)
        conn.request("GET", path, headers={"Accept-Encoding": "identity",
                                          "User-Agent": "TVBoxMonitor/1.0", "Connection": "close"})
        with conn.getresponse() as res:
            if res.status in (404, 410):
                return "missing"
            if (res.status != 200 or res.getheader("Content-Encoding", "identity") != "identity"
                    or res.headers.get_content_type() == "text/html"):
                return None
            digest = hashlib.sha256()
            size = 0
            while True:
                _remaining(deadline)
                block = res.read1(65536)
                if not block:
                    break
                if not size and (block.lstrip().startswith(b"<") or
                                 (url.endswith(".jar") and not block.startswith(b"PK"))):
                    return None
                size += len(block)
                if size > 4 * 1024 * 1024:
                    return None
                digest.update(block)
            if not size or int(res.getheader("Content-Length", str(size))) != size:
                return None
            return digest.hexdigest()
    except (ValueError, OSError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def maintain(config, today, previous, streak, deep=False, read=fingerprint):
    """Only restore a suspended plugin after its exact tested bytes have returned."""
    locks = json.loads(MANIFEST.read_text(encoding='utf8'))
    approved = [lock['entry'] for lock in locks.values()]
    verified({"sites": approved})
    active = {row["key"] for row in verified(config)}
    seen = {}
    results, counts, kept = {}, {}, []
    for entry in approved:
        key = entry["key"]
        lock = locks[key]
        pairs = [((entry.get("jar") or entry["api"]).split(";md5;")[0], lock["file_sha256"])]
        if entry.get("ext"):
            pairs.append((entry["ext"], lock["ext_sha256"]))
        status = "一致"
        for url, wanted in pairs:
            if url not in seen:
                first = read(url)
                # A single unexpected body can be a transient gateway error.
                second = read(url) if deep or first != wanted else first
                seen[url] = first if first == second else None
            actual = seen[url]
            if actual is None:
                if status == "一致":
                    status = "待确认"
            elif actual == "missing":
                status = "文件缺失"
            elif actual != wanted:
                status = "文件已变更"
                break
        present = key in active
        if status == "文件已变更":
            present = False
        elif status in ("一致", "文件缺失"):
            good = status == "一致"
            if present != good:
                count = streak(previous.get(key), today, good)
                if count >= 2 or count <= -3:
                    present = good
                else:
                    counts[key] = dict(date=today.isoformat(), count=count)
        if present:
            kept.append(entry)
        results[key] = entry["name"] + "（" + status + ("）" if present else "，暂停）")
    config["sites"] = [x for x in config["sites"] if x["type"] != 3] + kept
    verified(config)
    return counts, list(results.values())

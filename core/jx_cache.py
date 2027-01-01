"""Refresh one public subscription and verify the exact URL used by OK TV."""
from dataclasses import dataclass
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
import json
import os
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PATH = "/gh/guoyouquan345-hash/TVBoxMonitor@main/jx.json"
MIRROR = "https://cdn.jsdmirror.com" + PATH
UPSTREAM = "https://cdn.jsdelivr.net" + PATH
FASTLY = "https://fastly.jsdelivr.net" + PATH
PUBLIC_PURGE = "https://purge.jsdelivr.net" + PATH
MIRROR_PURGE = "https://cache.jsdmirror.com/api/v1/purge"
RECENT = "https://cache.jsdmirror.com/api/recent-purges"
LIMIT = 2 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(url, key=""):
    """Only the cache API may receive the key. Never log remote bodies or errors."""
    if url not in (MIRROR, UPSTREAM, FASTLY, PUBLIC_PURGE, MIRROR_PURGE, RECENT):
        raise ValueError("非订阅地址")
    if bool(key) != (url == MIRROR_PURGE):
        raise ValueError("密钥使用范围不符")
    try:
        agent = "TVBoxMonitor/1.0" if url == RECENT else "okhttp/4.12.0"
        headers = {"Accept-Encoding": "identity", "User-Agent": agent}
        body = None
        if key:
            headers.update({"Content-Type": "application/json", "X-API-Key": key})
            # Omit provider to target the service's configured primary CDN.
            body = json.dumps({"url": MIRROR, "method": "invalidate"}).encode()
        req = urllib.request.Request(url, data=body, headers=headers)
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=7 if url == RECENT else 10) as response:
            raw = response.read(LIMIT + 1)
            return response.status, raw if len(raw) <= LIMIT else b""
    except urllib.error.HTTPError as exc:
        exc.close()
        return exc.code, b""
    except (OSError, HTTPException, ValueError, UnicodeError):
        return 0, b""


def obj(data):
    try:
        value = json.loads(data)
        return value if isinstance(value, dict) else {}
    except (ValueError, RecursionError):
        return {}


def purge_records(send):
    """Use only dated invalidations for the exact URL. No key goes to the public feed."""
    status, raw = send(RECENT)
    feed = obj(raw)
    events = feed.get("data")
    if status != 200 or feed.get("ok") is not True or not isinstance(events, list):
        return None
    return {(e["date"], e["time"]) for e in events
            if isinstance(e, dict) and e.get("type") == "purge_url"
            and e.get("method") == "invalidate" and e.get("url") == MIRROR
            and all(isinstance(e.get(k), str) and e[k] for k in ("date", "time"))}


@dataclass(frozen=True)
class Sample:
    digest: str
    label: str


def sample(status, raw):
    if status != 200:
        return Sample("", f"HTTP {status}" if status else "网络错误")
    data = obj(raw)
    sites, lives = data.get("sites"), data.get("lives")
    if not (isinstance(sites, list) and sites and isinstance(lives, list) and lives):
        return Sample("", "未读到有效单仓 JSON")
    digest = sha256(raw).hexdigest()
    return Sample(digest, f"{len(sites)} 个点播、{len(lives)} 个直播，摘要 `{digest[:16]}`")


def refresh(raw, mode, key="", send=request, sleep=time.sleep):
    """Return the verification result, safe summary lines and any API failure."""
    wanted = sample(200, raw)
    if not wanted.digest or mode not in ("check", "publish"):
        raise ValueError("仓库 jx.json 或运行模式无效")
    lines = ["仓库文件为 " + wanted.label]
    api_failed = False

    def read(url):
        return sample(*send(url))

    def matches(result):
        return result.digest == wanted.digest

    mirror = read(MIRROR)
    lines.append("原地址首次读取为 " + mirror.label)
    if matches(mirror) or mode == "check":
        return matches(mirror), lines, False

    upstream, fastly = read(UPSTREAM), read(FASTLY)
    lines.extend(["jsDelivr 主站为 " + upstream.label, "Fastly 节点为 " + fastly.label])
    if not (matches(upstream) and matches(fastly)):
        code, data = send(PUBLIC_PURGE)
        reply = obj(data)
        paths = reply.get("paths")
        detail = paths.get(PATH) if isinstance(paths, dict) else None
        if code == 200 and isinstance(detail, dict) and detail.get("throttled"):
            lines.append("jsDelivr 限制了重复刷新，继续核对实际内容。")
        elif code == 200 and reply.get("status") in ("finished", "pending", "processing"):
            lines.append("已向 jsDelivr 提交单文件刷新。")
        else:
            lines.append(f"未确认 jsDelivr 接受刷新请求（HTTP {code}）。")
        for wait in (5, 15, 25):
            sleep(wait)
            upstream = read(UPSTREAM)
            if matches(upstream):
                break
        lines.append("刷新后 jsDelivr 主站为 " + upstream.label)
        mirror = read(MIRROR)
        if matches(mirror):
            lines.append("原地址复读为 " + mirror.label)
            return True, lines, False

    if not key:
        lines.append("没有可用的 JSDMIRROR_API_KEY，未提交镜像刷新，等待自然回源。")
    else:
        before = purge_records(send)
        # A timeout may mean the request was already accepted. Never retry a paid POST.
        status, body = send(MIRROR_PURGE, key)
        reply = obj(body)
        acknowledged = (reply.get("success") is True or reply.get("ok") is True)
        rejected = (reply.get("success") is False or reply.get("ok") is False)
        if 200 <= status < 300 and acknowledged and not rejected:
            lines.append("JSDMirror 已受理单文件过期刷新，等待原地址回源。")
        else:
            api_failed = True
            # An accepted request may return HTTP 200 without the documented job_id.
            # A new public entry only proves invalidation, never content delivery.
            if before is not None and not rejected and (status == 0 or 200 <= status < 300):
                for wait in (10, 20):
                    sleep(wait)
                    after = purge_records(send)
                    if after is not None and after - before:
                        lines.append("JSDMirror 新增了原地址的单文件刷新记录，继续核对内容。")
                        api_failed = False
                        break
        if api_failed:
            reason = {401: "请检查密钥", 403: "请检查密钥或权限", 429: "受到限流",
                      0: "网络错误，未重发以防重复扣分"}.get(status, "请检查控制台和积分余额")
            lines.append(f"未确认 JSDMirror 受理刷新（HTTP {status}），{reason}。")

    # Include a read beyond the mirror's observed five-minute freshness window.
    waits = (10, 20, 30, 45, 60, 150) if key and not api_failed else (5,)
    for wait in waits:
        sleep(wait)
        mirror = read(MIRROR)
        if matches(mirror):
            break
    lines.append("原地址最终读取为 " + mirror.label)
    return matches(mirror), lines, api_failed


def main():
    ok, lines, failed = refresh((ROOT / "jx.json").read_bytes(), sys.argv[1],
                                os.environ.get("JSDMIRROR_API_KEY", "").strip())
    result = "本节点已确认同步" if ok else "原地址尚未确认同步"
    body = [f"## 嘉兴订阅 · {result}", "", f"[电视原订阅]({MIRROR})", ""]
    body.extend("- " + item for item in lines)
    body.extend(["", "核对完整文件的 SHA-256。单个节点的结果不能代表全部地区或电视本机缓存。"])
    report = "\n".join(body) + "\n"
    print(report)
    if path := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(report)
    if path := os.getenv("GITHUB_OUTPUT"):
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(f"synced={str(ok).lower()}\n")
    if not ok:
        print("::warning::原地址尚未确认同步，请查看本次任务摘要。")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

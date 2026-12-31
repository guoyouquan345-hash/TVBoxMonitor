"""Read-only checks for user-authorized TVBox JSON endpoints."""
from __future__ import annotations
import json, re, time
from typing import Any
from urllib.parse import urlparse
import requests

FIELDS = {"sites","lives","parses","rules","spider","wallpaper","logo","ijk","ads","doh","flags","drives","class"}
DEP = re.compile(r"(jar|spider|plugin|ext)", re.I)

def is_http_url(v: Any) -> bool:
    if not isinstance(v, str): return False
    p = urlparse(v.strip())
    return p.scheme in ("http","https") and bool(p.netloc)

def validate_tvbox_config(data: Any):
    if not isinstance(data, dict): return False, "JSON 顶层不是对象", {}
    if not set(data).intersection(FIELDS): return False, "未发现常见 TVBox 字段", {}
    counts = {}
    for f in ("sites","lives","parses","rules"):
        v = data.get(f)
        if v is None: continue
        if not isinstance(v, list): return False, f"{f} 字段不是数组", counts
        counts[f] = len(v)
        if f == "sites":
            for i, site in enumerate(v):
                if not isinstance(site, dict) or not any(k in site for k in ("key","name","api","url")):
                    return False, f"sites[{i}] 缺少常见标识字段", counts
    return True, "结构检查通过（不代表实际播放可用）", counts

def find_declared_dependencies(data: Any):
    out = []
    def walk(x):
        if isinstance(x, dict):
            for k,v in x.items():
                if DEP.search(str(k)) and is_http_url(v): out.append(v)
                walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk(data)
    return list(dict.fromkeys(out))

def fetch(url, timeout, max_bytes, ua):
    if not is_http_url(url): raise ValueError("只允许 HTTP/HTTPS URL")
    start = time.perf_counter()
    with requests.get(url, timeout=timeout, stream=True, allow_redirects=True,
                      headers={"User-Agent":ua}, verify=True) as r:
        r.raise_for_status()
        chunks=[]; total=0
        for c in r.iter_content(65536):
            if c:
                total += len(c)
                if total > max_bytes: raise ValueError("响应超过大小限制")
                chunks.append(c)
        return b"".join(chunks), r.status_code, round((time.perf_counter()-start)*1000,1)

def check_dep(url, timeout, ua):
    if not is_http_url(url): return False
    try:
        r=requests.head(url, timeout=timeout, allow_redirects=True, headers={"User-Agent":ua}, verify=True)
        if r.status_code < 400: return True
        if r.status_code not in (405,501): return False
    except requests.RequestException: pass
    try:
        with requests.get(url, timeout=timeout, stream=True, allow_redirects=True,
                          headers={"User-Agent":ua,"Range":"bytes=0-0"}, verify=True) as r:
            return r.status_code in (200,206)
    except requests.RequestException: return False

def check_source(src, cfg):
    out={"id":src.get("id","unknown"),"name":src.get("name",src.get("id","unknown")),
         "url":src.get("url",""),"authorized":bool(src.get("authorized")),
         "enabled":bool(src.get("enabled")),"status":"SKIPPED","score":0,
         "latency_ms":None,"http_status":None,"config_bytes":0,"counts":{},
         "dependency_total":0,"dependency_ok":0,"error":"","message":""}
    if not out["enabled"] or not out["authorized"]:
        out["message"]="未启用或未确认授权，跳过检测"; return out
    try:
        body,status,lat=fetch(out["url"],int(cfg["timeout_seconds"]),int(cfg["max_response_bytes"]),cfg["user_agent"])
        out.update(http_status=status,latency_ms=lat,config_bytes=len(body))
        data=json.loads(body.decode("utf-8-sig"))
        ok,msg,counts=validate_tvbox_config(data); out["counts"]=counts
        if not ok: raise ValueError(msg)
        score=60
        deps=find_declared_dependencies(data) if cfg.get("check_declared_dependencies",True) else []
        out["dependency_total"]=len(deps)
        if deps:
            out["dependency_ok"]=sum(check_dep(d,int(cfg["timeout_seconds"]),cfg["user_agent"]) for d in deps)
            score += round(20*out["dependency_ok"]/len(deps))
        else: score += 10
        score += 20 if lat<=3000 else 10 if lat<=8000 else 0
        out["score"]=min(score,100); out["status"]="PASS" if score>=int(cfg["minimum_score"]) else "WARN"
        out["message"]=msg; out["_raw"]=body
    except Exception as e:
        out["status"]="FAIL"; out["error"]=f"{type(e).__name__}: {e}"
    return out

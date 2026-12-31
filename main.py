from __future__ import annotations
import argparse,csv,json,shutil,threading
from datetime import datetime,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from core.checker import check_source

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"output"; CFG=ROOT/"config"/"sources.json"
def now(): return datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Shanghai"))
def load(p,d): return json.loads(p.read_text(encoding="utf-8")) if p.exists() else d

def main(self_test=False):
    OUT.mkdir(exist_ok=True)
    cfg=load(CFG,{})
    settings=cfg.get("settings",{})
    sources=cfg.get("sources",[])
    server=None
    if self_test:
        fixture={"sites":[{"key":"tvboxmonitor-self-test","name":"SELF-TEST ONLY","type":0,
                           "api":"https://example.invalid/api","备注":"仅用于验证生成流程，不是可播放视频源"}]}
        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                b=json.dumps(fixture,ensure_ascii=False).encode()
                self.send_response(200); self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
            def log_message(self,*a): pass
        server=ThreadingHTTPServer(("127.0.0.1",0),H)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        sources=[{"id":"self-test-fixture","name":"本地自测样例（不可播放）",
                  "url":f"http://127.0.0.1:{server.server_port}/fixture.json","enabled":True,"authorized":True}]
    state=load(OUT/"state.json",{"sources":{},"last_success":None})
    results=[]
    for src in sources:
        r=check_source(src,settings); old=state["sources"].get(r["id"],{})
        fails=0 if r["status"] in ("PASS","WARN") else int(old.get("consecutive_failures",0))+1
        r["consecutive_failures"]=fails
        r["quarantined"]=fails>=int(settings.get("consecutive_failures_to_quarantine",2))
        state["sources"][r["id"]]={"status":r["status"],"score":r["score"],"consecutive_failures":fails,"last_checked":now().isoformat()}
        results.append(r)
    passed=sorted([r for r in results if r["status"]=="PASS" and not r["quarantined"]],key=lambda x:x["score"],reverse=True)
    selected=passed[0] if passed else None
    latest=OUT/"latest.json"; backup=OUT/"backup.json"; updated=False
    if selected:
        if latest.exists(): shutil.copy2(latest,backup)
        latest.write_bytes(selected["_raw"]); updated=True
        state["last_success"]={"source_id":selected["id"],"timestamp":now().isoformat(),"score":selected["score"]}
    elif not latest.exists() and backup.exists(): shutil.copy2(backup,latest)
    clean=[{k:v for k,v in r.items() if not k.startswith("_")} for r in results]
    stamp=now().isoformat(); state["last_run"]=stamp
    (OUT/"state.json").write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding="utf-8")
    (OUT/"status.json").write_text(json.dumps({"generated_at":stamp,"updated_latest":updated,
        "selected_source":selected["id"] if selected else None,"results":clean},ensure_ascii=False,indent=2),encoding="utf-8")
    lines=["# TVBoxMonitor 检测报告","",f"- 检测时间：{stamp}",f"- 是否更新 latest.json：{updated}",
           f"- 选中源：{selected['name'] if selected else '无'}",
           "","> 结构检测不代表实际播放可用，也不代表内容已获授权。","",
           "| 源 | 状态 | 分数 | 响应(ms) | 依赖通过 | 连续失败 | 备注 |","|---|---:|---:|---:|---:|---:|---|"]
    for r in clean:
        note=(r["error"] or r["message"]).replace("|","/").replace("\n"," ")
        lines.append(f"| {r['name']} | {r['status']} | {r['score']} | {r['latency_ms']} | {r['dependency_ok']}/{r['dependency_total']} | {r['consecutive_failures']} | {note} |")
    (OUT/"report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    hist=OUT/"history.csv"; new=not hist.exists()
    with hist.open("a",newline="",encoding="utf-8-sig") as f:
        w=csv.writer(f)
        if new: w.writerow(["checked_at","id","name","status","score","latency_ms","dependency_ok","dependency_total","consecutive_failures","error"])
        for r in clean: w.writerow([stamp,r["id"],r["name"],r["status"],r["score"],r["latency_ms"],r["dependency_ok"],r["dependency_total"],r["consecutive_failures"],r["error"]])
    from openpyxl import Workbook,load_workbook
    from openpyxl.styles import Font,PatternFill,Alignment
    from openpyxl.utils import get_column_letter
    x=OUT/"report.xlsx"; wb=load_workbook(x) if x.exists() else Workbook()
    ws=wb["检测结果"] if "检测结果" in wb.sheetnames else wb.active
    ws.title="检测结果"; ws.delete_rows(1,ws.max_row)
    ws.append(["源名称","源ID","状态","评分","响应时间(ms)","依赖通过","依赖总数","连续失败","错误/备注","配置地址"])
    for r in clean: ws.append([r["name"],r["id"],r["status"],r["score"],r["latency_ms"],r["dependency_ok"],r["dependency_total"],r["consecutive_failures"],r["error"] or r["message"],r["url"]])
    for c in ws[1]:
        c.font=Font(bold=True,color="FFFFFF"); c.fill=PatternFill("solid",fgColor="244062"); c.alignment=Alignment(horizontal="center")
    ws.freeze_panes="A2"; ws.auto_filter.ref=ws.dimensions
    for i,w in enumerate([28,24,12,10,16,14,14,14,55,70],1): ws.column_dimensions[get_column_letter(i)].width=w
    wb.save(x)
    if self_test:
        (OUT/"SELF_TEST_ONLY.txt").write_text("latest.json 是不可播放的本地自测样例，不是实际视频源。\n",encoding="utf-8")
        server.shutdown(); server.server_close()
        return 0 if selected and latest.exists() else 1
    return 0

if __name__=="__main__":
    ap=argparse.ArgumentParser(); ap.add_argument("--self-test",action="store_true")
    raise SystemExit(main(ap.parse_args().self_test))

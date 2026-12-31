"""UI test of the 32-bit TV client. Do not import any third-party script on the host."""
import hashlib
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

APP = "com.fongmi.android.tv"
ROOT = "http://127.0.0.1:8763/"
FRONT = "https://7337.kstore.vip/xw/py/" + urllib.parse.quote("央库云.py")
DIGEST = "4b36db867c2c548218ec6e105bfec3474350e0a7ac1e21affce715443a4fc554"
PAGES = {}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        key = self.path.split('?')[0].lstrip('/')
        if key not in PAGES:
            self.send_error(404)
            return
        data = PAGES[key]
        print("GET local fixture", key)
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Content-Type', 'application/json' if key.endswith('json') else 'text/plain')
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def adb(*a, timeout=25):
    p = subprocess.run(['adb', *map(str, a)], capture_output=True, timeout=timeout)
    return p.stdout.decode('utf-8', 'replace').strip()


def shell(*a):
    return adb('shell', *a)


def tap(node):
    x, y, r, b = map(int, re.findall(r'\d+', node['bounds']))
    shell('input', 'tap', (x+r)//2, (y+b)//2)
    time.sleep(1)


def key(k):
    shell('input', 'keyevent', k)
    time.sleep(.8)


def ui(label):
    for _ in range(3):
        shell("uiautomator", "dump", "/sdcard/checkUI.xml")
        xml = shell('cat', '/sdcard/checkUI.xml')
        try:
            rows = [n.attrib for n in ET.fromstring(xml).iter('node')]
            for n in rows:
                n['id'] = n.get('resource-id','').split('/')[-1]
                n['caption'] = n.get('text','') or n.get('content-desc','')
            print(label, ' '.join((n['id'] + '=' + n['caption'][:24]) for n in rows
                                  if n['caption'] and 'http' not in n['caption'])[:550])
            print('clickable', ' '.join((n['id']+n['bounds']) for n in rows if n.get('clickable')=='true')[:300])
            return rows
        except ET.ParseError:
            time.sleep(.5)
    return []


def find(rows, ids=(), texts=()):
    return next((n for n in rows if n['id'] in ids or n['caption'] in texts), None)


def open_home():
    shell('am', 'start', '-n', APP+'/.ui.activity.HomeActivity')
    time.sleep(8)
    for _ in range(5):
        rows = ui("HOME")
        node = find(rows, texts=['允许','同意','稍后','取消','暂不更新','下次再说','确定','ALLOW','Allow','Cancel','Later','OK','暫不更新'])
        if not node or find(rows,ids=['vod']): return rows
        tap(node)
        time.sleep(3)
    return rows


def load(address):
    rows = open_home()
    if not find(rows, ids=['text','vod']):
        setting = find(rows, texts=['设置','設定','Settings','Setting','設置'])
        if not setting:
            key(82)
            rows = ui('MENU')
            setting = find(rows, texts=['设置','設定','Settings','Setting','設置'])
        if setting:tap(setting)
        rows = ui('SETTINGS')
    if find(rows,ids=['vod']):
        tap(find(rows,ids=['vod']))
        rows = ui('ADD')
    box = find(rows,ids=['text']) or next((n for n in rows if 'EditText' in n['class']),None)
    if not box:
        print("No subscription dialog")
        return False
    tap(box)
    shell('input','text',address)
    key(4) if 'mInputShown=true' in shell('dumpsys','input_method') else None
    confirm = find(ui('FORM'),ids=['positive'],texts=['确定','OK','確定'])
    if not confirm:return False
    tap(confirm)
    time.sleep(9)
    rows = ui('AFTER')
    if find(rows,ids=['vod']):
        key(4)
        time.sleep(5)
        rows = ui('BACK')
    return True


def run():
    with urllib.request.urlopen(FRONT,timeout=15) as f:raw=f.read(100000)
    if hashlib.sha256(raw).hexdigest()!=DIGEST:
        raise ValueError("Reviewed plugin changed")
    PAGES['cctv.py'] = raw
    site = dict(key='test_cctv',name='CCTV',type=3,api=ROOT+'cctv.py',searchable=0,quickSearch=0,filterable=1,
                categories=['纪录片'])
    PAGES['tv.json']=json.dumps(dict(sites=[site],lives=[],parses=[]),ensure_ascii=False).encode()
    server=ThreadingHTTPServer(('127.0.0.1',8763),Handler)
    Thread(target=server.serve_forever,daemon=True).start()
    adb('reverse','tcp:8763','tcp:8763')
    if load(ROOT+'tv.json'):
        ui('SELECT')
    print("Activity", ' '.join(l[:120] for l in shell('dumpsys','activity','activities').splitlines() if 'mResumedActivity' in l))
    print('End of UI diagnostics')


if __name__=='__main__':
    run()

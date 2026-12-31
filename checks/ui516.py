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
        self.send_header('Content-Type', 'application/json' if key.endswith('json') else 'application/octet-stream' if key.endswith('jar') else 'text/plain')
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
    time.sleep(5)
    for _ in range(5):
        rows = ui("HOME")
        node = find(rows, texts=['允许','同意','稍后','取消','暂不更新','下次再说','确定','ALLOW','Allow','Cancel','Later','OK','暫不更新'])
        if not node or find(rows,ids=['vod']): return rows
        tap(node)
        time.sleep(3)
    return rows


def load(address):
    rows = open_home()
    setting = find(rows, texts=['设置','設定','Settings','Setting','設置'])
    if not setting: return None
    tap(setting)
    rows = ui('SETTINGS')
    entry = find(rows, ids=['vod'],texts=['点播','Vod','VOD','On Demand','點播'])
    if not entry:return None
    tap(entry)
    rows = ui('ADD')
    box = next((n for n in rows if 'EditText' in n['class']),None)
    if not box:
        print("No subscription dialog")
        return None
    tap(box)
    shell('input','text',address)
    if 'mInputShown=true' in shell('dumpsys','input_method'):
        key(4)
    form = ui('FORM')
    print('fields',[(n['id'],n['caption']==address) for n in form if 'EditText' in n['class']])
    confirm = find(form,ids=['positive'],texts=['确定','OK','Ok','Confirm','確定','Done','Save','Apply'])
    if not confirm:return None
    tap(confirm)
    time.sleep(7)
    rows = ui('AFTER')
    if find(rows,ids=['vod'],texts=['点播','Vod','VOD','On Demand','點播']):
        key(4)
        time.sleep(4)
        rows = ui('BACK')
    return rows


def choose(rows,site):
    item = lambda: next((n for n in rows if re.search('能源革命|如果国宝会说话|机智过人 .+|航拍中国|河西走廊',n['caption'])),None)
    for i in range(3):
        target = item()
        if target: break
        tab = find(rows,texts=['纪录片','机智过人第三季','CCTV-9纪录','CCTV-9 纪录','CCTV-9','电影','院线电影','故事片','Movies'])
        if tab:tap(tab)
        elif i==0 and find(rows,texts=['Home','首页']):tap(find(rows,texts=['Home','首页']))
        else: break
        time.sleep(4)
        rows=ui('CATALOGUE')
    target=item()
    if not target:
        target=next((n for n in rows if n['id'] in ('name','title') and n['caption'] and n['caption'] not in ('OKTV',site['key']) and
                     not re.search('演唱|歌曲|MV|音乐|歌舞|艺术|直播|电影频道|CCTV',n['caption'])),None)
    if not target:
        print('No eligible programme')
        return False
    print('SELECT',target['caption'][:48])
    tap(target)
    time.sleep(6)
    rows=ui('DETAIL')
    return True


def run():
    from watch import observe
    from fixtures import fixture
    server=ThreadingHTTPServer(('127.0.0.1',8763),Handler)
    Thread(target=server.serve_forever,daemon=True).start()
    adb('reverse','tcp:8763','tcp:8763')
    for site in fixture(PAGES,ROOT):
        print('TEST',site['key'])
        shell('am','force-stop',APP)
        shell('pm','clear',APP)
        for name in ('READ_EXTERNAL_STORAGE','WRITE_EXTERNAL_STORAGE'):
            shell('pm','grant',APP,'android.permission.'+name)
        shell('logcat','-c')
        config=site['key']+'.json'
        PAGES[config]=json.dumps(dict(sites=[site],lives=[],parses=[]),ensure_ascii=False).encode()
        try:
            rows=load(ROOT+config)
            if not rows:
                print('NO IMPORT')
                break
            selected=choose(rows, site)
            frames=observe(shell,ui)
            print('RESULT',site['key'], 'selected',selected,'frames',frames)
        except (ValueError,subprocess.TimeoutExpired) as e:
            print('ERROR',type(e).__name__)
    print('End of UI diagnostics')


if __name__=='__main__':
    run()

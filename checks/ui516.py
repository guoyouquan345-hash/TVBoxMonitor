"""UI test of the 32-bit TV client. Do not import any third-party script on the host."""
import os
import urllib.parse
import urllib.request
import json
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

APP = "com.fongmi.android.tv"
ROOT = "http://10.0.2.2:8763/"
PAGES = {}
RECEIVED = set()


class Handler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        return self.do_GET()

    def do_GET(self):
        key = self.path.split('?')[0].lstrip('/')
        if key not in PAGES:
            print('other GET', key[:45])
            self.send_error(404)
            return
        RECEIVED.add(key)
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
    print('tap',node.get('id'),node['bounds'],node.get('focused'))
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
    time.sleep(3)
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
    if not setting:
        time.sleep(4)
        setting=find(ui('HOME2'),texts=['Setting','设置'])
        if not setting: return None
    tap(setting)
    key(23)
    rows = ui('SETTINGS')
    entry = find(rows, ids=['vod'],texts=['点播','Vod','VOD','On Demand','點播'])
    if not entry:return None
    tap(entry)
    rows = ui('ADD')
    if not any('EditText' in n['class'] for n in rows):
        key(23)
        rows=ui('ADD2')
    box = next((n for n in rows if 'EditText' in n['class']),None)
    if not box:
        print("No subscription dialog")
        return None
    print('inputs', [(n['id'],n['bounds'],n['focused']) for n in rows if 'EditText' in n['class']])
    box=next((n for n in rows if 'EditText' in n['class'] and n['id'] in ('url','address','api')),box)
    adb('forward','tcp:11978','tcp:9978')
    data=urllib.parse.urlencode(dict(do='setting',text=address,name='')).encode()
    try:
        with urllib.request.urlopen('http://127.0.0.1:11978/action',data,timeout=4) as r:print(' remote form',r.status)
        time.sleep(1)
    except OSError as e:
        print('remote form unavailable',type(e).__name__)
    form=ui('REMOTE')
    print('field check',[(n['id'],n['caption'][:70]) for n in form if 'EditText' in n['class']])
    if not RECEIVED and not any(address in n['caption'] for n in form):
        tap(box)
        time.sleep(.6)
        shell('input','keyevent','KEYCODE_MOVE_END')
        shell('input','keyevent','--longpress','KEYCODE_DEL')
        shell('input','text',address)
    if 'mInputShown=true' in shell('dumpsys','input_method'):
        key(4)
    if not any(address in n['caption'] for n in form): form = ui('FORM')
    print('fields',[(n['id'],n['caption']==address,n['caption'][:75]) for n in form if 'EditText' in n['class']])
    confirm = find(form,ids=['positive'],texts=['确定','OK','Ok','Confirm','確定','Done','Save','Apply'])
    if RECEIVED:pass
    elif confirm:
        tap(confirm)
        time.sleep(.8)
        if not RECEIVED and find(ui('ACTION'),ids=['positive']): key(23)
    else:
        key(66)
    time.sleep(3)
    rows = ui('AFTER')
    if find(rows,ids=['vod'],texts=['点播','Vod','VOD','On Demand','點播']):
        key(4)
        time.sleep(3)
        rows = ui('BACK')
    if not RECEIVED and address.startswith(ROOT):
        logs=shell('logcat','-d','-t','1800','-v','brief')
        print('reason', ' '.join(l[:130] for l in logs.splitlines() if '8763' in l or 'Exception:' in l)[-700:])
        return None
    return rows


def choose(rows,site):
    item = lambda: next((n for n in rows if re.search('能源革命|如果国宝会说话|机智过人 .+|航拍中国|河西走廊',n['caption'])),None)
    for i in range(3):
        target = item()
        if target: break
        if site['key'] not in ('CNTV','CCTV9','DOCPY','COLUMNS','DOCJS') and any(n['id']=='name' for n in rows):
            break
        tab = find(rows,texts=['纪录片','机智过人第三季','CCTV-9纪录','CCTV-9 纪录','CCTV-9','电影','院线电影','故事片','Movies','推荐','热门','电视剧','国产剧','短剧','全部','热播','剧集','国产动漫'])
        if not tab:tab=find(rows,texts=['今日说法','新闻联播','CCTV-1综合','国漫','男频','都市','日漫','古装','动漫','预告','频道','喜剧','动画','电影频道'])
        if not tab:
            if i:break
        else:
            tap(tab)
            if i==0:key(23)
        time.sleep(4)
        rows=ui('CATALOGUE')
        if any(n['id']=='name' for n in rows): break
        if site['key']=='CCTV9':
            col=next((n for n in rows if re.search('今日说法|新闻联播|焦点访谈|自然传奇|动物世界',n['caption'])),None)
            if col:
                tap(col)
                key(23)
                time.sleep(3)
                rows=ui('COLUMN')
                break
    target=item()
    if not target:
        target=next((n for n in rows if n['id'] in ('name','title') and n['caption'] and n['caption'] not in ('OKTV',site['key'],'纪录片','机智过人第三季','国漫','都市','男频','Home') and
                     not re.search('演唱|歌曲|MV|音乐|歌舞|艺术|直播|电影频道|CCTV|写真|福利|情色|伦理|写真|成人|私密',n['caption'])),None)
    if not target:
        print('No eligible programme')
        return False
    print('SELECT',target['caption'][:48])
    tap(target)
    time.sleep(1)
    rows=ui('DETAIL')
    if 'HomeActivity' in shell('dumpsys','activity','top').split('ACTIVITY ')[-1][:100] or find(rows,texts=['Setting','设置']):
        key(23)
        time.sleep(4)
        rows=ui('DETAIL2')
    return True


def run():
    from watch import observe
    from fixtures import fixture
    server=ThreadingHTTPServer(('127.0.0.1',8763),Handler)
    Thread(target=server.serve_forever,daemon=True).start()
    adb('reverse','tcp:8763','tcp:8763')
    from more import other
    group=os.environ.get('GROUP','base')
    source=fixture(PAGES,ROOT) if group=='base' else other(int(group))
    for site in source:
        RECEIVED.clear()
        print('TEST',site['key'])
        shell('am','force-stop',APP)
        shell('pm','clear',APP)
        for name in ('READ_EXTERNAL_STORAGE','WRITE_EXTERNAL_STORAGE'):
            shell('pm','grant',APP,'android.permission.'+name)
        shell('logcat','-c')
        if site['key']=='DOCJS':
            print('probe',shell("""printf 'GET /ping HTTP/1.0\\r\\n\\r\\n' | toybox nc -w 3 10.0.2.2 8763 |head -1"""))
        config=site['key'].lower()+'.json'
        PAGES[config]=json.dumps(dict(sites=[site],lives=[],parses=[]),ensure_ascii=False).encode()
        try:
            rows=load(ROOT+config)
            if not rows:
                print('NO IMPORT')
                raise RuntimeError('no import')
            selected=choose(rows, site)
            frames=observe(shell,ui) if selected else False
            if not selected:
                log=shell('logcat','-d','-t','900','-v','brief')
                print('diagnostics',' '.join(re.sub(r'https?://\S+','[url]',l.strip())[:120] for l in log.splitlines()
                    if ('Exception:' in l or 'Error:' in l) and 'Wifi' not in l)[-450:])
            print('RESULT',site['key'], 'selected',selected,'frames',frames)
        except (ValueError,subprocess.TimeoutExpired) as e:
            print('ERROR',type(e).__name__)
    print('End of UI diagnostics')


if __name__=='__main__':
    run()

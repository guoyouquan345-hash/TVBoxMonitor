"""Second pass on a clean client, including an alternate card or a single-site search."""
import batch as b
import ui516 as tv
import urllib.request
import urllib.parse
import subprocess
import time,json,re,signal,os
import xml.etree.ElementTree as ET

def current_ui(label):
    for nonce in range(2):
        path='/sdcard/check-%d.xml'%time.monotonic_ns()
        try:
            status=tv.shell('uiautomator','dump',path)
            if not status:continue
            tree=ET.fromstring(tv.shell('cat',path))
            rows=[n.attrib for n in tree.iter('node')]
            for n in rows:
                n['id']=n.get('resource-id','').split('/')[-1]
                n['caption']=n.get('text','') or n.get('content-desc','')
            return rows
        except ET.ParseError:
            pass
        finally:
            tv.shell('rm',path)
    return []

def lookup(q,d):
    payload=urllib.parse.urlencode(dict(do='search',word=q)).encode()
    try:
        with urllib.request.urlopen('http://127.0.0.1:11978/action',payload,timeout=5) as result:
            d['search']=result.status
    except OSError:
        return []
    time.sleep(6)
    state=current_ui('search')
    if tv.APP not in b.activity():return []
    def filter_hits():
        return [n for n in state if n['id'] in ['name','title','vodName','text'] and q in n['caption']
            and b.safe(n['caption']) and n['caption']!=q and n.get('class','').endswith('TextView')]
    found=filter_hits()
    if not found:
        time.sleep(5)
        state=current_ui('search2')
        found=filter_hits()
    return found

def second(rows,d):
    opt=options[d['key']]
    def candidates(rows):
        return [i for i in b.cards(rows) if b.tag(i['caption'])!=opt['avoid']]
    choices=candidates(rows)
    if d['key'] in ('G039','G062','G205','G206'):choices=[]
    d['home']=[b.tag(i['caption']) for i in choices[:12]]
    menu=b.tabs(rows)
    d['tabs']=[b.tag(n['caption']) for n in menu[:16]]
    if not choices and menu:
        preferred=['故事','智慧成语故事','你好生活第三季','电视剧','剧集','国漫','国产剧','喜剧片','喜剧','动作','古装','科幻','科普','自然','动画片','剧场','动画','悬疑','历史','电影','电影片','国产','大陆','都市','热播','今日说法']
        ordered=sorted(menu,key=lambda n:preferred.index(n['caption']) if n['caption'] in preferred else 100)
        node=ordered[0] if ordered[0]['caption'] in preferred else ordered[min(len(ordered)-1,1)]
        if d['key'] in ('G039','G062','G205','G206') and node['caption'] not in preferred[:3]:
            d['status']='category_only'
            return False
        tv.tap(node)
        time.sleep(4)
        rows=current_ui('tab')
        if not candidates(rows):
            tv.key(23)
            time.sleep(5)
            rows=current_ui('category')
        choices=candidates(rows)
        if choices:d['tab']=b.title(node['caption'])
    if not choices and opt['lookup'] and d['key'] not in ('G039','G062','G205','G206'):
        choices=lookup(opt['question'],d)
        if choices:d['search_hit']=True
    if not choices:
        d['status']='category_only' if menu else 'empty'
        return False
    d['list']=[b.tag(i['caption']) for i in choices[:12]]
    eligible=[i for i in choices if not re.search('预告|花絮|特辑|片段|专题|采访|榜单|推荐|更新|APP|公告',i['caption'],re.I)] or choices
    chosen=eligible[0]
    d['sample']=b.title(chosen['caption'])
    d['sample_id']=b.tag(chosen['caption'])
    tv.tap(chosen)
    time.sleep(1)
    if tv.APP in b.activity() and 'VideoActivity' not in b.activity():
        tv.key(23)
    time.sleep(6)
    if tv.APP in b.activity() and 'VideoActivity' not in b.activity():
        nested=current_ui('sub')
        sub=next((n for n in candidates(nested) if b.tag(n['caption']) not in d['list']),None)
        if sub:
            tv.tap(sub)
            d['sub']=b.title(sub['caption'])
            if 'VideoActivity' not in b.activity():tv.key(23)
            time.sleep(5)
    return True

def run():
    src=json.loads((b.HERE/'retry-cases.json').read_text())
    global options
    options=src['options']
    group=int(os.environ['GROUP'])
    fields=json.loads((b.HERE/'fields.json').read_text())
    tv.ui=current_ui
    b.choose=second
    b.BAD=re.compile(b.BAD.pattern+'|无数据|防无限请求|丢手绢|种太阳|中华情|儿歌|宝宝吃饭|乖宝宝|高质量纯妹|美女|相册|写真|二维码|性感|纯妹|音频|唱歌|儿谣|跳舞|歌曲|MTV|金曲|论坛|无效|暂无|暂无资源|更多精彩|短视频推荐|声音|纯音乐|幼儿律动',re.I)
    server=b.ThreadingHTTPServer(('127.0.0.1',8763),tv.Handler)
    b.Thread(target=server.serve_forever,daemon=True).start()
    signal.signal(signal.SIGALRM,b.timeout)
    for case in src['cases'][group]:
        k=case[0];d=dict(key=k,routes=[],status='starting',retry=True)
        start=time.monotonic()
        try:
            signal.alarm(180)
            b.SEEN={k:v for k,v in b.SEEN.items() if v is True}
            item=b.site_for(case,d,fields)
            if options[k]['lookup']:item['searchable']=1
            b.test(item,d)
        except Exception as exc:
            d['error']=type(exc).__name__
            d['status']='dependency' if 'missing' in d else 'error'
        finally:signal.alarm(0)
        d['elapsed']=int(time.monotonic()-start)
        print('MEASURE',json.dumps(d,ensure_ascii=False,separators=(',',':')),flush=True)
    server.shutdown()
if __name__=='__main__':run()

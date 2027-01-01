"""Read-only compatibility tests of single sites inside an empty Android TV client.
Every fixture address is pinned to previously measured bytes. Never import a remote module
on the runner or log response bodies, signed media links, or screenshots.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import shlex
import subprocess
import time
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from threading import Thread

import ui516 as tv
from watch import estimate

HERE = Path(__file__).parent
tv.print = lambda *a, **kw: None
SEEN = {}
BAD = re.compile(r'演唱|歌曲|音乐|音乐会|MV\b|歌舞|儿歌|歌唱|儿谣|童谣|舞曲|广场舞|KTV|听歌|交响|音樂|唱片|音乐剧|伴奏|歌手|钢琴|MUSIC|成人|情色|伦理|美女|私密|福利|写真|三级片|激情|博彩|充值|支付|扫码|登录|链接|网址|微信|公众号|网址|https?://|VIP|安装|广告|教程|进群|更新公告|直播|福利|点击关注|验证|赞助|看片须知|请勿|指南',re.I)
MISC = set(['Home','Search','Keep','Push','History','Recommend','Setting','Live','OKTV','More','Live TV','Help','Settings','首页','搜索','收藏','历史','推荐','设置','直播','推送','来源','切换','更多','公告','首页推荐','退出'])
PRIORITY = ['纪录片','电影','电影片','电视剧','剧集','国产剧','剧情片','国产电影','短剧','国漫','动漫','动画','都市','都市情感','喜剧','连续剧','电视连续剧','国产动漫','新闻联播','今日说法','科普','国产','美剧','动作','动漫电影','电影解说','动画片','太空','科幻','男频','日漫','内地','剧场','番剧','番剧列表','爱情','最热','热门','热播','全部','新片','排行','最新']
class Limit(Exception):pass
def timeout(*_):
    raise Limit()

def variants(url):
    m=re.search(r'raw[.]githubusercontent[.]com/([^/]+/[^/]+)/(?:refs/heads/)?([^/]+)/(.+)',url)
    if not m:
        return [url]
    owner,branch,path=m.groups()
    raw='https://raw.githubusercontent.com/'+owner+'/'+branch+'/'+path
    edge='https://cdn.jsdmirror.com/gh/'+owner+'@'+branch+'/'+path
    return list(dict.fromkeys([url,raw] if path.lower().endswith('.jar') else [edge,url,raw]))

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None

def verified(pair, evidence):
    url,sig=pair
    hosts=variants(url)
    for i,link in enumerate(hosts):
        if (link,sig) not in SEEN:
            try:
                req=urllib.request.Request(urllib.parse.quote(link,safe=':/@%+~-_='),
                    headers={'Accept-Encoding':'identity','User-Agent':'TVBoxMonitor/1.0'})
                with urllib.request.build_opener(NoRedirect).open(req,timeout=9) as r:
                    raw=r.read(4194305)
                    if r.status==200 and hashlib.sha256(raw).hexdigest()==sig:
                        SEEN[link,sig]=True
                    else:
                        SEEN[link,sig]='different'
            except (OSError,ValueError) as e:
                SEEN[link,sig]=getattr(e,'code','unavailable')
        if SEEN[link,sig] is True:
            evidence['routes'].append(i)
            return link
    evidence['missing']=[SEEN[link,sig] for link in hosts]
    raise ValueError('pin')

def site_for(case, evidence, fields):
    key,cls,main,*rest=case
    first=verified(main,evidence)
    item=dict(key=key,name=key,type=3,api=cls or first,searchable=0,quickSearch=0,filterable=0)
    if cls:item['jar']=first
    if rest:item['ext']=verified(rest[0],evidence)
    if key in fields:item.update(fields[key])
    return item

def safe(s):
    return bool(s) and not BAD.search(s) and s not in MISC and not re.match('^G[0-9]{3}$',s)
def cards(rows):
    return [n for n in rows if n.get('id')=='name' and safe(n['caption'])]
def tabs(rows):
    return [n for n in rows if n.get('id')=='text' and safe(n['caption']) and len(n['caption'])<22 and not re.fullmatch('[0-9]+',n['caption'])]
def tag(s):
    return hashlib.sha256(s.encode()).hexdigest()[:12]
def title(s):
    return re.sub(r'[^一-鿿A-Za-z0-9·.《》 -]','',s)[:36]
def activity():
    text=tv.shell('dumpsys','activity','activities')
    return next((l for l in text.splitlines() if 'mResumedActivity:' in l),'')
def choose(rows,d):
    opts=cards(rows)
    d['home']=[tag(n['caption']) for n in opts[:12]]
    eligible=tabs(rows)
    d['tabs']=[tag(n['caption']) for n in eligible[:16]]
    forced = {'G138': '电视剧'}.get(d['key'])
    if forced:
        opts=[]
        eligible=[x for x in eligible if x['caption']==forced]
        d['requested_tab']=forced
        if not eligible:
            d['status']='category_only'
            return False
    if not opts and not eligible:
        time.sleep(3)
        rows=tv.ui('late')
        opts=cards(rows)
        eligible=tabs(rows)
    if not opts and eligible:
        ordered=sorted(eligible,key=lambda n:PRIORITY.index(n['caption']) if n['caption'] in PRIORITY else 1000)
        for i,node in enumerate(ordered[:2]):
            if i:
                node=tv.find(rows,texts=[node['caption']])
                if not node:break
            tv.tap(node)
            time.sleep(2)
            rows=tv.ui('tab')
            opts=cards(rows)
            if not opts and not i:
                tv.key(23)
                time.sleep(2)
                rows=tv.ui('category')
                opts=cards(rows)
            if opts:
                d['tab']=title(node['caption'])
                break
    if forced and d.get('tab')!=forced:
        d['status']='category_only'
        return False
    if not opts:
        d['status']='category_only' if eligible else 'empty'
        return False
    d['list']=[tag(n['caption']) for n in opts[:12]]
    ordered=sorted(opts,key=lambda n:(bool(re.search('预告|花絮|片段|特辑|回顾|推荐|榜单|专辑',n['caption'])), not bool(re.search('能源革命|国宝会说话|中国奇谭|河西走廊',n['caption']))))
    chosen=ordered[0]
    original=chosen['caption']
    d['sample']=title(original)
    d['sample_id']=tag(original)
    tv.tap(chosen)
    time.sleep(1)
    act=activity()
    if tv.APP in act and 'VideoActivity' not in act:
        tv.key(23)
    time.sleep(4)
    act=activity()
    if tv.APP not in act or 'VideoActivity' not in act:
        detail=tv.ui('level2')
        inner=[n for n in cards(detail) if n['caption']!=original and tag(n['caption']) not in d['list']]
        if inner and tv.APP in act:
            chosen=inner[0]
            d['sub']=title(chosen['caption'])
            tv.tap(chosen)
            if 'VideoActivity' not in activity():tv.key(23)
            time.sleep(4)
        elif tv.APP in act and 'HomeActivity' in act:
            tv.key(23)
            time.sleep(3)
    return True

def watch(d):
    frames=set()
    previous=[]
    d.update(video=False,counts=[],states=[],motion=[])
    for i in range(9):
        time.sleep(4 if i==0 else 5)
        act=activity()
        if tv.APP not in act:break
        if 'VideoActivity' in act:d['video']=True
        screen=estimate()
        if previous:
            d['motion'].append(sum(abs(a-b)>25 for a,b in zip(previous,screen)))
        previous=screen
        surfaces=tv.shell('dumpsys','SurfaceFlinger','--list')
        for surface in surfaces.splitlines():
            if 'SurfaceView' not in surface or tv.APP not in surface:continue
            for line in tv.shell('dumpsys','SurfaceFlinger','--latency',shlex.quote(surface.strip())).splitlines():
                cols=line.split()
                if len(cols)==3 and cols[1].isdigit() and 0<int(cols[1])<2**63-1:frames.add(int(cols[1]))
        d['counts'].append(len(frames))
        media=tv.shell('dumpsys','media_session')
        d['states'].append(3 if 'PlaybackState {state=3,' in media and tv.APP in media else 0)
        d['frames']=len(frames)
        d['ms']=(max(frames)-min(frames))//10**6 if frames else 0
        if (i>=4 and d['states'][-3:]==[3,3,3] and min(d['counts'][-1]-d['counts'][-2],d['counts'][-2]-d['counts'][-3])>=55 and d['ms']>=15000 and d['frames']>=110 and d['states'][-1]==3
            and sum(n>5 for n in d['motion'])>=2 and d['counts'][-1]>d['counts'][-2]):break
    d['status']='pass' if (d['video'] and d.get('frames',0)>=100 and d.get('ms',0)>=9000
        and d['states'][-1:]==[3] and sum(n>5 for n in d['motion'])>=2
        and d['counts'][-1]>d['counts'][-2]) else 'no_video'

def test(item,d):
    tv.RECEIVED.clear()
    tv.PAGES.clear()
    path=item['key']+'.json'
    tv.PAGES[path]=json.dumps(dict(sites=[item],lives=[],parses=[]),ensure_ascii=False).encode()
    tv.shell('am','force-stop',tv.APP)
    if 'Success' not in tv.shell('pm','clear',tv.APP):
        raise RuntimeError('reset')
    for name in ('READ_EXTERNAL_STORAGE','WRITE_EXTERNAL_STORAGE'):
        tv.shell('pm','grant',tv.APP,'android.permission.'+name)
    tv.shell('logcat','-c')
    rows=tv.load(tv.ROOT+path)
    d['read']=path in tv.RECEIVED
    if not rows or not d['read']:
        d['status']='import'
        return
    if not tv.find(rows,ids=['title']) or tv.find(rows,ids=['title'])['caption']!=item['name']:
        time.sleep(3)
        rows=tv.ui('home')
    d['activated']=bool(tv.find(rows,ids=['title']) and tv.find(rows,ids=['title'])['caption']==item['name'])
    if not d['activated']:
        d['status']='not_loaded'
        return
    if choose(rows,d):watch(d)

BAD=re.compile(BAD.pattern+'|无数据|防无限请求|丢手绢|种太阳|中华情|儿歌|宝宝吃饭|乖宝宝|高质量纯妹|美女|相册|写真|二维码|性感|纯妹|音频|唱歌|儿谣|跳舞|歌曲|MTV|金曲|论坛|无效|暂无|暂无资源|更多精彩|短视频推荐|声音|纯音乐|幼儿律动|舞步|舞蹈',re.I)
def run():
    group=int(os.environ['GROUP'])
    cases=json.loads((HERE/'slow-cases.json').read_text())[group]
    fields=json.loads((HERE/'fields.json').read_text())
    server=ThreadingHTTPServer(('127.0.0.1',8763),tv.Handler)
    Thread(target=server.serve_forever,daemon=True).start()
    signal.signal(signal.SIGALRM,timeout)
    for case in cases:
        d=dict(key=case[0],routes=[],status='starting',extended=True)
        start=time.monotonic()
        try:
            signal.alarm(225)
            item=site_for(case,d,fields)
            test(item,d)
        except Exception as exc:
            d['status']='dependency' if 'missing' in d else 'error'
            d['error']=type(exc).__name__
        finally:
            signal.alarm(0)
        d['elapsed']=int(time.monotonic()-start)
        print('MEASURE',json.dumps(d,ensure_ascii=False,separators=(',',':')),flush=True)
    server.shutdown()
if __name__=='__main__':
    run()

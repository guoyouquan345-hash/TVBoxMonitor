"""Pinned test inputs. The runner treats every plugin as opaque data."""
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

K = 'https://7337.kstore.vip/xw/py/'
LB = 'https://raw.githubusercontent.com/liu673cn/box/main/libs/'
INPUTS = {
    'cctv.py': (K+'央库云.py','4b36db867c2c548218ec6e105bfec3474350e0a7ac1e21affce715443a4fc554'),
    'columns.py': (K+'央视影视.py','d9fa0e5086fe6904cdc2243748acb1633f1b68793efb93ea3c60bb932cc210a0'),
    'cntv.jar': ('https://raw.githubusercontent.com/chitue/dongliTV/main/jar/dongli-spider.jar',
                 'ecd497ec1f3314b2bd9267ce74d1c3ca8eadde971d67fe69648d3b85868f9418'),
    'film.jar': ('https://8815.kstore.vip/tvbox/lmw.jar',
                 '020cae11089f5c35b53dabb854b6a0446061c2770ecee547985abd59907b989e'),
    'hccx.jar': (LB+'jar/HCCX.jar','6b727c38e839f6f31a1229c1f94d1fbd20178e61c898093f1439e5cf74d62e9f'),
    'feed.json': (LB+'hccx/央视大全.json','81bee72fdece556fd98fbff173178949b08a82f2d82209d979d6c3fa7dec6da0'),
}


def fetch(key):
    url, digest = INPUTS[key]
    with urlopen(quote(url, safe=':/'),timeout=12) as f:
        raw=f.read(4000000)
    if sha256(raw).hexdigest()!=digest:
        raise ValueError('Hash mismatch')
    return raw


def fixture(pages, root):
    from concurrent.futures import ThreadPoolExecutor
    pages['cctv.js']=Path(__file__).with_name('cctv.js').read_bytes()
    with ThreadPoolExecutor(4) as t:
        pending={k:t.submit(fetch,k) for k in INPUTS}
        for key, item in pending.items():
            try:
                pages[key]=item.result()
                print('MATCH',key)
            except Exception as e:
                print('SKIP',key,type(e).__name__,getattr(e,'code',None))
    def site(key,api,**kw):
        return dict(key=key,type=3,api=api,name=key,searchable=0,quickSearch=0,filterable=0,**kw)
    yield site('DOCJS',root+'cctv.js')
    if 'cctv.py' in pages:
        yield site('DOCPY',root+'cctv.py',categories=['纪录片'])
    if 'cntv.jar' in pages:
        yield site('CNTV', 'csp_CntvSpider',jar=root+'cntv.jar')
    if 'film.jar' in pages:
        yield site('FILM1905', 'csp_Web1905',jar=root+'film.jar')
    if 'hccx.jar' in pages and 'feed.json' in pages:
        yield site('CCTV9','csp_CCTV',jar=root+'hccx.jar',ext=root+'feed.json')
    if 'columns.py' in pages:
        yield site('COLUMNS',root+'columns.py',categories=['机智过人第三季'])

"""Smoke test the unmodified public single-repository config in OK TV."""
import json
import hashlib
import time
import urllib.request
import ui516 as tv
import batch as b

BASE='https://cdn.jsdmirror.com/gh/guoyouquan345-hash/TVBoxMonitor@'
ORIGINAL=BASE+'main/jx.json'
RELEASE=BASE+'7c7775147eecb054a630fed7563f8a52ba7dcf76/jx.json'
EXPECTED='c2ea13fee0ff12c83031b0a9b4c75660a36a798e8f457090bb7363eb42780992'


def published():
    for u in (ORIGINAL,RELEASE,BASE+'7c77751/jx.json'):
        try:
            with urllib.request.urlopen(u,timeout=15) as r:raw=r.read(250000)
            doc=json.loads(raw)
            exact=hashlib.sha256(raw).hexdigest()==EXPECTED
            print("published",u==ORIGINAL,len(doc['sites']),len(doc['lives']),'exact',exact)
            if exact:return u
        except Exception as e:print('error',type(e).__name__)
    raise ValueError('Release not available')


def run():
    address=published()
    rows=tv.load(address)
    if not rows:raise RuntimeError('Unable to open config')
    if tv.find(rows,ids=['positive']):tv.key(23)
    time.sleep(6)
    rows=tv.ui('SINGLE')
    title=tv.find(rows,ids=['title'])
    if not title or title['caption']!='暴风':
        print('Default site was not selected')
        raise RuntimeError("Incomplete integration")
    print('FIRST SITE', title['caption'])
    tv.tap(title)
    state=tv.ui('SWITCH')
    if tv.find(state,texts=['Setting']):
        tv.key(23)
        state=tv.ui('OPEN')
    if tv.find(state,texts=['Setting']):raise RuntimeError('No site menu')
    names=['小苹果', '爱电影', '瓜子影院', '极速追剧', '大师兄影视']
    def site(rows):
        return next((tv.find(rows,texts=[n]) for n in names if tv.find(rows,texts=[n])),None)
    for i in range(15):
        choice=site(state)
        if choice:break
        if i==0:tv.key(123)
        else:tv.shell('input','keyevent',20,20,20,20,20)
        state=tv.ui('NEXT')
    if not choice:
        print('Site menu did not reach new sites')
        raise RuntimeError("Incomplete integration")
    name=choice['caption']
    print('SWITCH TO',name)
    tv.tap(choice)
    rows=tv.ui('RETURN')
    if not tv.find(rows,texts=['Setting']):
        tv.key(23)
    time.sleep(6)
    rows=tv.ui('LOADED')
    title=tv.find(rows,ids=['title'])
    if not title or title['caption']!=name:
        print('Selection unconfirmed')
        raise RuntimeError("Incomplete integration")
    print('TEST integrated')
    evidence=dict(site=name)
    if not b.choose(rows,evidence):raise RuntimeError('Missing selection')
    b.watch(evidence)
    print('RESULT integrated',json.dumps(evidence,ensure_ascii=False))
    if evidence.get('status')!='pass':raise ValueError('No frame confirmation')

if __name__=='__main__':run()

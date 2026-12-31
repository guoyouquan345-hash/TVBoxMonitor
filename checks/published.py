"""Smoke test the unmodified public single-repository config in OK TV."""
import json
import hashlib
import time
import urllib.request
import ui516 as tv
from watch import observe

BASE='https://cdn.jsdmirror.com/gh/guoyouquan345-hash/TVBoxMonitor@'
ORIGINAL=BASE+'main/jx.json'
RELEASE=BASE+'69c6fe9ffdde50434ff7726b24221ac34d6cda0f/jx.json'
EXPECTED='083b2cea04b0fbf7f54f63eb016a155c6b1e76b005bbef7f69f4bfed389d7763'


def published():
    for u in (ORIGINAL,RELEASE):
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
        return
    print('FIRST SITE', title['caption'])
    tv.tap(title)
    state=tv.ui('SWITCH')
    if tv.find(state,texts=['Setting']):
        tv.key(23)
        state=tv.ui('OPEN')
    if tv.find(state,texts=['Setting']):return
    names=['华谊','韩小圈','七猫短剧','河马短剧','独播','凡客','动漫巴士','北斗','爱看机器人','央视网 · 纪录片与剧集']
    def site(rows):
        return next((tv.find(rows,texts=[n]) for n in names if tv.find(rows,texts=[n])),None)
    for i in range(9):
        choice=site(state)
        if choice:break
        if i==0:tv.key(123)
        else:tv.shell('input','keyevent',20,20,20,20,20)
        state=tv.ui('NEXT')
    if not choice:
        print('Site menu did not reach new sites')
        return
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
        return
    print('TEST integrated')
    selected=tv.choose(rows,dict(key=name))
    frames=selected and observe(tv.shell,tv.ui)
    print('RESULT integrated',name,'selected',selected,'frames',frames)
    if not frames:raise ValueError('No frame confirmation')

if __name__=='__main__':run()

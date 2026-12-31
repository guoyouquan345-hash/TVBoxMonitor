"""Recheck confirmed file bytes over their published addresses in a clean client."""
from fixtures import INPUTS, fetch
from extended import CLASSES

def targets(group):
    # Validate the publisher's file before passing its URL to the Android client.
    fetch('film.jar')
    jar=INPUTS['film.jar'][0]+';md5;0ea7427aa483d4814b22482fbe98333c'
    items=[
        ['HuaYi','ShortQimao','Dmbs','FILM1905','CNTV'],
        ['Ikanbot','ShortHema','ShortHaokan','DOCJS','CCTV9'],
        ['FanKe','Hxq','ShortWeiguan','DOCPY'],
        ['Bdjmcc','Duboku','ShortXingya','COLUMNS'],
    ][group]
    for key in items:
        kw={}
        if key in CLASSES or key=='FILM1905':
            api='csp_'+('Web1905' if key=='FILM1905' else key)
            kw['jar']=jar
            if key.startswith('Short'):
                kw['genre']='shortdrama'
        elif key in ('CNTV','CCTV9'):
            file='cntv.jar' if key=='CNTV' else 'hccx.jar'
            fetch(file)
            kw['jar']=INPUTS[file][0]
            api='csp_CntvSpider' if key=='CNTV' else 'csp_CCTV'
            if key=='CCTV9':
                fetch('feed.json')
                kw['ext']=INPUTS['feed.json'][0]
        elif key=='DOCJS':
            api='https://cdn.jsdmirror.com/gh/guoyouquan345-hash/TVBoxMonitor@a7a6e92962ddd948c094d0533fc82cd3a6d235c0/checks/cctv.js'
        elif key in ('COLUMNS','DOCPY'):
            file='cctv.py' if key=='DOCPY' else 'columns.py'
            fetch(file)
            api=INPUTS[file][0]
            kw['categories']=['纪录片' if key=='DOCPY' else '机智过人第三季']
        else:
            continue
        yield dict(key=key,name=key,type=3,api=api,searchable=0,filterable=0,quickSearch=0,**kw)

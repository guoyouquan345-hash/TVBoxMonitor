from pathlib import Path
import json
from fixtures import INPUTS, fetch
from remote import targets

def other(group):
    specs=json.loads(Path(__file__).with_name('more.json').read_text())
    for key in [['S53','S8','CNTV'],['S1','S15','CCTV9'],['S60','S10','S24']][group]:
        if key in ('CNTV','CCTV9'):
            is_cntv=key=='CNTV'
            path='cntv.jar' if is_cntv else 'hccx.jar'
            fetch(path)
            item=dict(key=key,name=key,type=3,api='csp_CntvSpider' if is_cntv else 'csp_CCTV',jar=INPUTS[path][0],searchable=0)
            if not is_cntv:
                fetch('feed.json')
                item['ext']=INPUTS['feed.json'][0]
            yield item
            continue
        fields=specs[key]
        try:
            for i in range(0,len(fields),2):
                INPUTS[key]=(fields[i],fields[i+1])
                fetch(key)
        except (ValueError,OSError) as e:
            print('SKIP',key,type(e).__name__)
            continue
        item=dict(key=key,name=key,type=3,api=fields[0],searchable=0,quickSearch=0,filterable=0)
        if len(fields)>2:item['ext']=fields[2]
        if key=='S60':item.update(categories=['纪录片'])
        yield item

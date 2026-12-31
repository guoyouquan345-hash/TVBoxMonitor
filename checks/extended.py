"""Additional site classes from the same lmw package, checked separately, with no shared app state."""
from fixtures import fetch, INPUTS

CLASSES = ['ShortQimao', 'ShortHema', 'ShortXingya', 'ShortWeiguan', 'ShortHaokan',
           'Hxq', 'HuaYi', 'Dmbs', 'Duoduo', 'SouJu', 'AppYQK', 'AppTe', 'FanKe',
           'Bdjmcc', 'Ikanbot', 'Duboku']


def additional(pages, root, group):
    if group==3:
        INPUTS['three.jar']=('https://raw.githubusercontent.com/xyq254245/xyqonlinerule/main/custom_spider.jar',
                             'cf4a252873ac102aad89cd4734440ca27f693268671963cbe1e22e24e2923907')
        pages['three.jar']=fetch('three.jar')
        yield dict(key='SP360',type=3,name='SP360',api='csp_SP360',jar=root+'three.jar',searchable=0)
    pages['film.jar']=fetch('film.jar')
    for name in CLASSES[group::4]:
        site = dict(key=name,type=3,name=name,api='csp_'+name,jar=root+'film.jar',searchable=0)
        if name.startswith('Short'):
            site.update(genre='shortdrama')
        yield site

import json
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from core.subscription import catalog, render
from core.verified_plugins import signature, verified

class TestVerified(TestCase):
    def setUp(self):
        self.p = dict(key="doc",name="栏目",type=3,api="https://example.org/tv.js")
        self.lock = dict(client="5.1.6",site_sha256=signature(self.p),file_sha256="3"*64,
                         frames=303,duration_ms=16000,run="test")
        self.seed = json.loads((Path(__file__).resolve().parents[1]/"config/jx-seed.json").read_text())
        self.conf = dict(self.seed, sites=[*self.seed["sites"],self.p])

    def test_no_implicit_admission(self):
        with self.assertRaises(ValueError):
            catalog(self.conf)

    @patch("core.verified_plugins.MANIFEST")
    def test_keep_known_entries(self, m):
        m.read_text.return_value=json.dumps({"doc":self.lock})
        self.assertEqual(catalog(self.conf), catalog(self.seed))
        self.assertEqual(self.conf,render(self.conf,self.seed,catalog(self.seed)))
        self.p.update(jar="https://example.org/change.jar")
        with self.assertRaises(ValueError):
            catalog(self.conf)

    @patch("core.verified_plugins.MANIFEST")
    def test_no_duplicate_or_unplayed(self, m):
        twin=dict(self.p,key="twin",api="https://mirror.example.org/copy.js")
        m.read_text.return_value=json.dumps({"doc":self.lock,"twin":dict(self.lock,site_sha256=signature(twin))})
        with self.assertRaises(ValueError):
            verified({"sites":[self.p,twin]})
        m.read_text.return_value=json.dumps({"doc":dict(self.lock,frames=0)})
        with self.assertRaises(ValueError):
            verified(self.conf)

    @patch("core.verified_plugins.MANIFEST")
    def test_changed_build_quarantined_without_auto_admission(self, m):
        from datetime import date,timedelta
        from core.subscription import streak
        from core.verified_plugins import maintain
        start=date(2027,1,1)
        m.read_text.return_value=json.dumps({"doc":dict(self.lock,entry=self.p)})
        def run(day,state,value):
            return maintain(self.conf,start+timedelta(days=day),state,streak,
                            read=lambda url:value)[0]
        same=self.lock['file_sha256']
        state=run(0,{},None)
        self.assertIn(self.p,self.conf['sites'])
        state=run(1,state,'2'*64)
        self.assertNotIn(self.p,self.conf['sites'])
        state=run(2,state,same)
        state=run(2,state,same)
        self.assertNotIn(self.p,self.conf['sites'])
        state=run(3,state,same)
        self.assertIn(self.p,self.conf['sites'])
        for i in (4,5):
            state=run(i,state,'missing')
            self.assertIn(self.p,self.conf['sites'])
        run(6,state,'missing')
        self.assertNotIn(self.p,self.conf['sites'])

    def test_published_entries_pin_exact_files(self):
        from datetime import date
        from core.subscription import streak
        from core.verified_plugins import maintain, MANIFEST
        config=json.loads((MANIFEST.parents[1]/"jx.json").read_text())
        locks=json.loads(MANIFEST.read_text())
        values={}
        for lock in locks.values():
            e=lock["entry"]
            self.assertEqual(lock["site_sha256"],signature(e))
            first=(e.get("jar") or e["api"]).split(';md5;')[0]
            values[first]=lock["file_sha256"]
            if "ext" in e:values[e["ext"]]=lock["ext_sha256"]
        calls=[]
        def mock(url):
            calls.append(url)
            return values[url]
        active={p["key"] for p in verified(config)}
        maintain(config,date(2027,1,1),{},streak,deep=True,read=mock)
        self.assertEqual(len(calls),2*len(values))
        self.assertEqual({p["key"] for p in verified(config)},active)

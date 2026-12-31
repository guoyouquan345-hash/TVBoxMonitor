"""Compare the public URL and this checkout's main-branch baseline."""
import hashlib
import json
import urllib.request
from pathlib import Path

PUBLIC = 'https://cdn.jsdmirror.com/gh/guoyouquan345-hash/TVBoxMonitor@main/jx.json'
try:
    request=urllib.request.Request(PUBLIC,headers={'User-Agent':'okhttp/4.12.0'})
    with urllib.request.urlopen(request,timeout=12) as response:
        raw=response.read(250000)
        parsed=json.loads(raw)
        print('Public jx.json', response.status, 'sites',len(parsed['sites']),
              'lives',len(parsed['lives']),'same as baseline',raw==Path('jx.json').read_bytes(),
              'sha256',hashlib.sha256(raw).hexdigest()[:16])
except Exception as e:
    print('Public lookup unavailable',type(e).__name__,getattr(e,'code',None))

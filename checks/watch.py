"""Only collect playback counters from the isolated emulator, no media artifacts."""
import re
import struct
import subprocess
import shlex
import time


def estimate():
    """Sample visual changes in memory within a small grid. Persist only counts."""
    raw=subprocess.run(['adb','exec-out','screencap'],capture_output=True,timeout=8).stdout
    if len(raw)<16:return []
    width,height,fmt=struct.unpack('<III',raw[:12])
    offset=len(raw)-4*width*height
    if offset not in (12,16) or fmt not in (1,2):return []
    return [raw[offset+4*(width*y+x)]
            for y in range(height//6,2*height//3,12)
            for x in range(width//6,5*width//6,12)]


def observe(shell, ui):
    frames = set()
    previous=[]
    print("active", ' '.join(l[:140] for l in shell('dumpsys', 'activity', 'activities').splitlines() if 'mResumedActivity' in l))
    for i in range(3):
        time.sleep(4)
        grid=estimate()
        if previous:print('motion',sum(abs(a-b)>25 for a,b in zip(previous,grid)),len(grid))
        previous=grid
        surfaces = [s.strip() for s in shell('dumpsys','SurfaceFlinger','--list').splitlines()
                    if 'SurfaceView' in s and 'fongmi' in s]
        for name in surfaces:
            raw = shell('dumpsys','SurfaceFlinger','--latency',shlex.quote(name))
            for row in raw.splitlines():
                col = row.split()
                if len(col) == 3 and col[1].isdigit() and 0 < int(col[1]) < 2**63-1:
                    frames.add(int(col[1]))
        print("VIDEO",i, "surfaces", len(surfaces),"frames",len(frames),
              "span_ms", (max(frames)-min(frames))//10**6 if frames else 0,
              ' '.join(l.strip()[:138] for l in shell('dumpsys','media_session').splitlines() if 'PlaybackState' in l or 'state=PlaybackState' in l)[:260])
        if i!=1:
            ui('PLAYER')
    codec=shell('dumpsys','media.codec')
    print('codec', ' '.join(l.strip()[:108] for l in codec.splitlines() if 'video/' in l or 'frames' in l.lower())[:450])
    logs=shell('logcat','-d','-t','1200','-v','brief')
    keywords=r'Playback error|Exception|Caused by|FATAL|errorCode|VideoDecoder|Decoder failed|c2.android|Error:|SyntaxError|No module|PythonError|HTTP [45]\d\d'
    print("diagnostics", ' '.join(re.sub(r'https?://\S+','[url]',l.strip())[:130] for l in logs.splitlines()
           if re.search(keywords,l,re.I) and 'Wifi' not in l)[-950:])
    return len(frames)>50 and max(frames)-min(frames)>5_000_000_000

"""One trial, import the selected checkout using PYTHONPATH."""
from pathlib import Path
import sys, time, json, resource, collections, hashlib
from aer_nc import Reader, pack, __version__
from aer_nc.core import digest

def trial(src, target, engine, mode="compact", tile=128):
    src,target=Path(src),Path(target)
    t=time.monotonic()
    pack(src,target,mode=mode,engine=engine,tile=int(tile))
    s=time.monotonic()
    with Reader(target) as r:
        r.verify(src)
        e=time.monotonic()
        stats = collections.Counter()
        for i,rec in enumerate(r.rec):
            stats[rec[3]]+=1
        return dict(name=src.name,version=__version__,mode=mode,engine=engine,tile=int(tile),
                    revision=r.revision,input_bytes=src.stat().st_size,archive_bytes=target.stat().st_size,
                    saved_pct=round(100*(1-target.stat().st_size/max(src.stat().st_size,1)),4),
                    pack_s=round(s-t,4),verify_against_s=round(e-s,4),
                    peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    blocks=len(r.rec),tags=dict(stats),input_sha256=digest(src),archive_sha256=digest(target))
if __name__=='__main__':
    print(json.dumps(trial(*sys.argv[1:])))

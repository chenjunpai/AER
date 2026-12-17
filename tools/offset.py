"""Build a sparse, uncompressed bytewise fixture to exercise very large output offsets."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import resource
import sys
import tempfile
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from aer_nc import Reader
from aer_nc.pages import ROW,Writer

p=argparse.ArgumentParser()
p.add_argument("--gib",type=int,default=5)
p.add_argument("--dir",default=".")
a=p.parse_args()
if not 1<=a.gib<=256:
    p.error("select 1 to 256 GiB on a sparse filesystem")
start=time.monotonic()
with tempfile.TemporaryDirectory(dir=a.dir) as td:
    dst=Path(td)/"wide.aer"
    raw=bytes(4<<20)
    marker=b"AER-NC offset check"
    n=a.gib*256
    h=sha256()
    record=ROW.pack(len(raw)+1,len(raw),ord("R"),sha256(raw).digest(),sha256(b"R"+raw).digest(),0)
    with dst.open("xb") as f,Writer(f,td) as w:
        for i in range(n):
            if i and i%1024==0:
                w.flush()
            w.buf.extend(record)
            w.n+=1
            w.volume+=len(raw)
            f.write(b"R")
            f.seek(len(raw),1)
            h.update(raw)
        h.update(marker)
        w.emit(b"R"+marker,len(marker),sha256(marker).digest())
        w.finish(dict(profile="exact",source_size=n*len(raw)+len(marker),
                      source_sha256=h.hexdigest(),tile=128))
    with Reader(dst) as r:
        labels=sorted(set([0,1,min(1023,n-1),min(1024,n-1),n-1,n]))
        for i in labels:
            if r.block(i)!=(raw if i<n else marker):
                raise ValueError("offset read")
        if r.rec[n][0]<=a.gib<<30:
            raise ValueError("offset size")
        print(json.dumps(dict(mode=r.mode,source_sha256=h.hexdigest(),blocks=len(r.rec),
              archive_bytes=dst.stat().st_size,allocated_bytes=dst.stat().st_blocks*512,
              last_offset=r.rec[n][0],root_offset=r.index.off,verified_blocks=labels,
              elapsed_s=round(time.monotonic()-start,3),
              peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),indent=2))

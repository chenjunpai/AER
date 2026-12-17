"""Check each decoded variable twice, from the source and from the exported NetCDF."""
import json
from pathlib import Path
import tempfile
import hashlib
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from aer_nc import Reader
from aer_nc.core import digest

def run(path,src):
    stamp=time.monotonic()
    with Reader(path) as r, tempfile.TemporaryDirectory(dir=".") as td:
        r.verify(src)
        h=hashlib.sha256()
        pivot=0
        for i,(_,_,_,data) in enumerate(r.stream()):
            h.update(data)
            off,size,_,tag,*_=r.rec[i]
            if tag in "IAT":
                r.f.seek(off+(1 if tag=="I" else 11))
                pivot+=int(23<=r.f.read(1)[0]<=30)
        target=Path(td)/"export.nc"
        r.unpack(target)
        r.verify(target)
        print(json.dumps(dict(name=src.name,archive_sha256=digest(path),canonical_sha256=h.hexdigest(),
                    pivot_IAT=pivot,validated_export_bytes=target.stat().st_size,
                    elapsed_s=round(time.monotonic()-stamp,3))),flush=True)

if __name__=="__main__":
    run(Path(sys.argv[1]),Path(sys.argv[2]))

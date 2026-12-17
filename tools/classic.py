"""Generate matched classic-model test inputs from a supplied WRF or ERA5 file."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from aer_nc import ncbridge as nc

def classic(src, dest, fmt):
    with nc.dataset(src) as (s, links):
        if len(s["groups"])!=1:
            raise ValueError("one group only")
        vs = s["vars"]
        # WRF uses the classic model. For ERA5 keep only the measurement planes
        # to avoid changing i64/string coordinate types when building CDF-1.
        if all(v["type"] <= 6 for v in vs) and all(a[1] <= 6 for v in vs+s["groups"] for a in v["attrs"]):
            ids=list(range(len(vs)))
            meta=dict(s,format=fmt)
        else:
            ids=[i for i,v in enumerate(vs) if v["type"]==5 and len(v["shape"])>=3]
            if not ids:
                raise ValueError("no test fields")
            meta=dict(format=fmt,groups=[dict(s["groups"][0],attrs=[])],
                      vars=[dict(vs[i],attrs=[]) for i in ids])
        with nc.dataset(dest,meta) as targets:
            for out,i in zip(targets,ids):
                t,sh=vs[i]["type"],vs[i]["shape"]
                start=[0]*len(sh)
                nc.slab(out,t,start,sh,nc.slab(links[i],t,start,sh))

if __name__=="__main__":
    classic(sys.argv[1],sys.argv[2],int(sys.argv[3]))

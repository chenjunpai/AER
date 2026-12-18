"""End-to-end large-file regression. POSIX sparse files mandatory for CDF-2."""
import argparse
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import time
try:
    import resource
except ImportError:  # Windows
    resource = None
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from aer_nc import pack, Reader
from aer_nc.core import digest
from aer_nc import ncbridge as nc
from aer_nc.pages import CAP, ROW

p=argparse.ArgumentParser()
p.add_argument("--mib",type=int,default=64,help="logical MiB of f32 variables, e.g. 122880 for 120 GiB")
p.add_argument("--nc4",action="store_true",help="unallocated HDF5 chunks, zero fill")
p.add_argument("--dir",default=".")
p.add_argument("--progress",type=int,default=0)
args=p.parse_args()
n=args.mib*16
if not 16 <= n < 2**31:
    p.error("invalid size")


def allocated_bytes(path, stat):
    if hasattr(stat, "st_blocks"):
        return stat.st_blocks * 512
    if os.name == "nt":
        import ctypes as C
        from ctypes import wintypes
        high = wintypes.DWORD()
        kernel = C.WinDLL("kernel32", use_last_error=True)
        low = kernel.GetCompressedFileSizeW(wintypes.LPCWSTR(str(path)), C.byref(high))
        if low == 0xFFFFFFFF and C.get_last_error():
            raise C.WinError(C.get_last_error())
        return (high.value << 32) + low
    return None


def peak_rss_kib():
    if resource is not None:
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    import psutil
    info = psutil.Process().memory_info()
    return getattr(info, "peak_wset", info.wset) // 1024


def put32(*v):
    return struct.pack(">%dI"%len(v),*v)

def name(b):
    return put32(len(b))+b+bytes(-len(b)%4)

def cdf2(path):
    # Fixed-size last variable may exceed the vsize field. Only 3 planes allocated.
    header = b"CDF\2"+put32(0,10,3)+name(b"time")+put32(n)+name(b"y")+put32(128)+name(b"x")+put32(128)
    size=n*65536
    header+=put32(0,0,11,1)+name(b"t")+put32(3,0,1,2,0,0,5,min(0xffffffff,size))
    base=len(header)+8
    with path.open("xb") as f:
        f.write(header+struct.pack(">Q",base))
        for i in (0,n//2,n-1):
            f.seek(base+i*65536)
            f.write(struct.pack(">f",i+1)*16384)

def hdf(path):
    g=nc.I()
    nc.call("create",os.fsencode(path),4096|4,nc.B(g))
    try:
        dims=(nc.I*3)()
        for i,(k,z) in enumerate([(b"time",n),(b"y",128),(b"x",128)]):
            d=nc.I()
            nc.call("def_dim",g,k,nc.S(z),nc.B(d))
            dims[i]=d.value
        v=nc.I()
        nc.call("def_var",g,b"t",5,3,dims,nc.B(v))
        nc.call("def_var_chunking",g,v,0,(nc.S*3)(1,128,128))
        nc.call("def_var_fill",g,v,0,nc.B(nc.C.c_float(0)))
        nc.call("enddef",g)
        for i in (0,n//2,n-1):
            nc.slab((g,v),5,(i,0,0),(1,128,128),struct.pack("<f",i+1)*16384)
    finally:
        nc.call("close",g)

with tempfile.TemporaryDirectory(dir=args.dir) as folder:
    src=Path(folder)/"sparse.nc"
    dst=Path(folder)/"large.aer"
    (hdf if args.nc4 else cdf2)(src)
    stat=src.stat()
    allocated = allocated_bytes(src, stat)
    print("input ready",stat.st_size,allocated,file=sys.stderr,flush=True)
    start=time.monotonic()
    pack(src,dst,engine="stream",progress=args.progress)
    middle=time.monotonic()
    print("pack OK",round(middle-start,3),file=sys.stderr,flush=True)
    with Reader(dst) as r:
        if len(r.rec)!=n or r.index.pages!=(n+CAP-1)//CAP:
            raise RuntimeError("block/page count")
        tests=sorted(set(i for i in (0,1,1023,1024,n//2,n-2,n-1) if i<n))
        for i in tests:
            a=r.read("t",[slice(i,i+1),slice(77,79),slice(80,83)])
            expected=struct.pack("<f",i+1 if i in (0,n//2,n-1) else 0)*6
            if a.tobytes()!=expected:
                raise RuntimeError("random read failed")
        r.verify(src)
        print(json.dumps(dict(format="NC4" if args.nc4 else "CDF-2",
             engine="stream",logical_bytes=n*65536,input_bytes=stat.st_size,
             allocated_bytes=allocated,input_sha256=r.doc["source_sha256"],
             blocks=n,old_records_bytes=n*ROW.size,pages=r.index.pages,
             archive_bytes=dst.stat().st_size,archive_sha256=digest(dst),
             pack_s=round(middle-start,3),read_and_verify_against_s=round(time.monotonic()-middle,3),
             peak_rss_kib=peak_rss_kib(),
             sampled_planes=tests,verified=True),indent=2))

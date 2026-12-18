"""Build deterministic revision 4 fixtures in a fresh output directory."""
import ctypes as C
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from aer_nc import Reader, migrate, codec, reference, ncbridge as nc
from aer_nc.core import digest
from aer_nc.pages import Writer
from aer_nc.transform import compress
from standalone import verify, decode

def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False)+"\n", newline="\n")

def pivot_vectors(dest):
    rows = []
    y,x=np.indices((12,13))
    a=((x*x+7*y-150) ^ (x*y)).astype("i4")
    a[0,1:5]=[-2147483648,2147483647,0,-1]
    parent=(3*x+y*y).astype("i4")
    for mode in range(23,31):
        ncoef=[0,0,8,8,23,39,47,63][mode-23]
        c=(np.arange(ncoef,dtype="<i2")*13-20).astype("<i2")
        buf=C.create_string_buffer(1+a.nbytes)
        ptr=parent.ctypes.data if mode>=29 else None
        n=codec.lib.aer_try(a.ctypes.data,13,12,buf,len(buf),mode,c.ctypes.data,ptr)
        if not n:
            raise ValueError("pivot did not fit")
        data=buf.raw[:n]
        par=parent if ptr else None
        for decoded in (codec.decode(data,a.shape,par),reference.decode(data,a.shape,par),
                        np.array(decode(data,a.shape,parent.ravel().tolist() if ptr else None),"i4")):
            if decoded.astype("<u4").tobytes() != a.astype("<i4").tobytes():
                raise ValueError("integer cross-check")
        row=dict(mode=mode,shape=a.shape,encoded_hex=data.hex(),decoded_hex=a.astype("<i4").tobytes().hex())
        if ptr:
            row["parent_hex"]=parent.astype("<i4").tobytes().hex()
        rows.append(row)
    save(dest/"pivot.json",rows)

def paged(dest):
    n=1028
    dims=[["time",n,False],["y",16,False],["x",16,False]]
    schema=dict(format=2, groups=[dict(parent=None,name="",dims=dims,attrs=[])],
                vars=[dict(g=0,name="t",type=5,shape=[n,16,16],dims=[[0,0],[0,1],[0,2]],attrs=[])])
    base=(np.arange(256,dtype="<u4").reshape(16,16)+0x40800000)
    raws=[]
    codes=[]
    def add(arr, code, back=0):
        raw=arr.astype("<u4").tobytes()
        if len(code)>len(raw)+1:
            raise ValueError("bounds")
        raws.append(raw)
        codes.append((code, back))
    def plane(a):
        z=(a<<1) ^ -(a>>31)
        return compress(z.astype("<u4").view("u1").reshape(-1,4).T.tobytes())
    d=base.copy()
    d[:,1:]-=base[:,:-1]
    add(base,b"B\0"+plane(d))
    add(base+7,b"X\0"+plane(np.full_like(base,7)),1)
    add(base,b"B\1"+codec.encode(base,"words"))
    add(base-3,b"X\1"+codec.encode(np.full_like(base,0xfffffffd),"words"),1)
    for i in range(4,1023):
        word=0x7fc0abcd if i%2 else 0x80000000
        add(np.full_like(base,word),b"F"+struct.pack("<I",word))
    add(base,b"B\1"+codec.encode(base,"words"))
    for _ in range(4):
        add(base,b"K",len(raws)-1023)
    src=dest/"paged.nc"
    with nc.dataset(src,schema) as links:
        nc.slab(links[0],5,(0,0,0),(n,16,16),b"".join(raws))
    meta=dict(profile="science", source_size=src.stat().st_size, source_sha256=digest(src),tile=32,schema=schema)
    path=dest/"paged.aer"
    with path.open("xb") as out, Writer(out,dest) as wr:
        for (code,back),raw in zip(codes,raws):
            wr.emit(code,len(raw),sha256(raw).digest(),back)
        wr.finish(meta)
    with Reader(path) as r:
        r.verify(src)
        bad=bytearray(path.read_bytes())
        bad[r.index.entry(1)[1]]^=1
        (dest/"bad-page.aer").write_bytes(bad)

def build(dest):
    dest.mkdir(exist_ok=True)
    pivot_vectors(dest)
    paged(dest)
    for name in ("compact","bytewise","joint"):
        migrate(Path("legacy/vectors")/(name+".aer"),dest/(name+".aer"))
    records={}
    for name in ("compact","bytewise","joint","paged"):
        path=dest/(name+".aer")
        with Reader(path) as r:
            h=sha256()
            for _,_,_,raw in r.stream():
                h.update(raw)
            if verify(path)!=h.hexdigest():
                raise ValueError("standalone mismatch")
            records[name]=dict(file_sha256=digest(path),canonical_sha256=h.hexdigest(),
                size=path.stat().st_size,blocks=len(r.rec),header_hex=path.read_bytes()[:64].hex())
    save(dest/"expected.json",records)

if __name__=="__main__":
    build(Path(sys.argv[1]))

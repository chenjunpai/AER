"""Paired A/B measurements. Run only on local source trees and libraries you trust."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest() if hasattr(hashlib,"file_digest") else hashlib.sha256(f.read()).hexdigest()

def worker(root,lib,source,dest,engine):
    sys.path.insert(0,str(root))
    import numpy as np
    import aer_nc
    from aer_nc import codec,Reader,pack
    if Path(aer_nc.__file__).resolve()!=(root/"aer_nc/__init__.py").resolve():
        raise RuntimeError("Imported package path differs from requested root")
    if Path(codec.__file__).resolve()!=(root/"aer_nc/codec.py").resolve():
        raise RuntimeError("Python package selection differs from requested root")
    loaded=Path(codec.lib._name).resolve()
    if loaded!=lib:raise RuntimeError("Loaded native library differs from requested path")
    sample=np.arange(1024,dtype="u4").reshape(32,32)
    if not np.array_equal(sample,codec.decode(codec.encode(sample,engine),sample.shape).view("u4")):
        raise RuntimeError("Warm-up failed")
    t=time.perf_counter();cpu=time.process_time()
    pack(source,dest,mode="compact",engine=engine,tile=128,refs="auto")
    wall=time.perf_counter()-t;proc=time.process_time()-cpu
    t=time.perf_counter()
    with Reader(dest) as reader:reader.verify(source)
    verify=time.perf_counter()-t
    print(json.dumps(dict(source_sha256=sha(source),pack_seconds=wall,cpu_seconds=proc,
                          module_root=root.name,library=loaded.name,verified_binding=True,
                          extra_search=getattr(codec,"_SEARCH_MODE","legacy"),
                          package_sha256=sha(Path(aer_nc.__file__)),
                          verify_seconds=verify,archive_bytes=dest.stat().st_size,archive_sha256=sha(dest),
                          lib_sha256=sha(loaded),codec_sha256=sha(Path(codec.__file__)),
                          c_sha256=sha(root/"aer_nc/aer.c"),engine=engine,verified=True)))

def main():
    if sys.argv[1:2]==["--worker"]:
        worker(*map(Path,sys.argv[2:6]),sys.argv[6]);return
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace",type=Path,required=True)
    for key in ("base-root","base-lib","new-root","new-lib","out"):
        p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--repeat",type=int,default=3)
    p.add_argument("--engine",choices=["balanced","fast","aer"],default="balanced")
    p.add_argument("--smoke",action="store_true",help="One GOES pair only. Never a publication result.")
    args=p.parse_args()
    w=args.workspace.resolve()
    sides={"base":(args.base_root.resolve(),args.base_lib.resolve()),"new":(args.new_root.resolve(),args.new_lib.resolve())}
    if sides["base"][0]==sides["new"][0] or sides["base"][1].samefile(sides["new"][1]):
        raise SystemExit("Use separate roots and separately built libraries.")
    manifest=json.loads((w/"stage.json").read_text(encoding="utf-8"))["samples"]
    inputs=sorted((n,h) for h,n in manifest.items() if not n.lower().endswith(".grib"))
    count=args.repeat
    if args.smoke:
        inputs=[pair for pair in inputs if pair[0].startswith("OR_ABI")][:1];count=1
        if not inputs:raise SystemExit("GOES input missing")
    elif len(inputs)!=16 or count<3:raise SystemExit("Full run requires all 16 inputs and at least 3 repeats")
    for name,h in inputs:
        if sha(w/"inputs"/name)!=h:raise SystemExit("Source hash differs: "+name)
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
    log=out/"runs.jsonl"
    records=[]
    with log.open("x",encoding="utf-8") as f:
        for i,(name,h) in enumerate(inputs):
            for rep in range(count):
                for slot,side in enumerate(("base","new") if (rep+i)%2==0 else ("new","base")):
                    root,lib=sides[side]
                    env=os.environ.copy()
                    for k in ["AER3_TILE_LIB","AER4_TILE_LIB","PYTHONPATH","PYTHONHOME","AER_EXTRA_SEARCH","AER_SEARCH_STATS"]:env.pop(k,None)
                    env.update(AER_EXTRA_SEARCH="gated",AER4_TILE_LIB=str(lib),OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",MKL_NUM_THREADS="1",NUMEXPR_NUM_THREADS="1")
                    with tempfile.TemporaryDirectory(dir=out) as td:
                        cmd=[sys.executable,"-I","-B",str(Path(__file__).resolve()),"--worker",str(root),str(lib),str(w/"inputs"/name),str(Path(td)/"test.aer"),args.engine]
                        res=subprocess.run(cmd,cwd=td,env=env,capture_output=True,text=True,errors="replace")
                        if res.stderr:print(res.stderr,file=sys.stderr)
                        if res.returncode:raise RuntimeError(f"Worker failed: {name}, {side}, repeat {rep}, rc {res.returncode}")
                        row=json.loads(res.stdout.strip().splitlines()[-1])
                        if row["source_sha256"]!=h or row["lib_sha256"]!=sha(lib):raise RuntimeError("Digest mismatch")
                    row.update(dataset=name,side=side,repeat=rep,slot=slot,smoke=args.smoke)
                    records.append(row);f.write(json.dumps(row)+"\n");f.flush()
                    print(name,side,rep,row["pack_seconds"],row["archive_bytes"],flush=True)
    summary=[]
    for name,_ in inputs:
        r=dict(dataset=name)
        for side in sides:
            g=[x for x in records if x["dataset"]==name and x["side"]==side]
            if len(g)!=count or len({x["archive_bytes"] for x in g})!=1:raise RuntimeError("Repeat count or size mismatch")
            r[side+"_s"]=statistics.median(x["pack_seconds"] for x in g)
            r[side+"_bytes"]=g[0]["archive_bytes"]
            r[side+"_distinct_digests"]=len({x["archive_sha256"] for x in g})
        summary.append(r)
    with (out/"by_file.csv").open("x",encoding="utf-8",newline="") as f:
        dw=csv.DictWriter(f,fieldnames=list(summary[0]));dw.writeheader();dw.writerows(summary)
    total={k:sum(r[k] for r in summary) for k in ["base_s","new_s","base_bytes","new_bytes"]}
    total.update(engine=args.engine,smoke=args.smoke,runs=len(records),files=len(inputs),repeats=count,
                 time_change_pct=100*(total["new_s"]/total["base_s"]-1),
                 size_change_pct=100*(total["new_bytes"]/total["base_bytes"]-1))
    (out/"summary.json").write_text(json.dumps(total,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(total))
if __name__=="__main__":main()

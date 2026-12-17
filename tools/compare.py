"""Measure both native releases on exactly the supplied inputs in isolated processes."""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
base=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument("inputs",nargs="+",type=Path)
p.add_argument("--output",type=Path,required=True)
p.add_argument("--stream",action="store_true")
a=p.parse_args()
a.output.mkdir()
env={**os.environ,"OMP_NUM_THREADS":"1","OPENBLAS_NUM_THREADS":"1"}
for key in ("AER4_TILE_LIB","AER3_TILE_LIB"):
    env.pop(key,None)
for tree in [base/"legacy"/"3.0.1",base]:
    subprocess.run(["make","-C",str(tree)],check=True,env=env)
with (a.output/"measurements.jsonl").open("x",encoding="utf8") as log:
    for src in a.inputs:
        configs=[(base/"legacy"/"3.0.1","aer"),(base,"aer")]
        if a.stream:
            configs.append((base,"stream"))
        for tree,engine in configs:
            with TemporaryDirectory(dir=a.output) as tmp:
                dest=Path(tmp)/"archive.aer"
                args=[sys.executable,str(base/"tools"/"measure.py"),str(src),str(dest),engine]
                result=json.loads(subprocess.check_output(args,env=dict(env,PYTHONPATH=str(tree))))
                print(json.dumps(result),file=log,flush=True)
                print(src.name,result["version"],engine,result["archive_bytes"],flush=True)
                if engine=="aer" and tree==base:
                    with (a.output/"exports.jsonl").open("a",encoding="utf8") as out:
                        subprocess.run([sys.executable,str(base/"tools"/"roundtrip.py"),str(dest),str(src)],
                                       env=env,stdout=out,check=True)

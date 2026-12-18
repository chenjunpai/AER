"""Inspect a trusted local AER-NC source ZIP and TAR without extracting them."""
from pathlib import Path, PurePosixPath
from zipfile import ZipFile
import argparse
import hashlib
import json
import re
import sys
import tarfile

H=lambda b:hashlib.sha256(b).hexdigest()
def inspect(path):
    entries={}
    roots=set()
    issues=[]
    def register(name,data):
        parts=name.split("/")
        if len(parts)<2 or any(x in ("",".","..") for x in parts) or "\\" in name:
            raise ValueError(f"Expected one top-level folder: {name}")
        roots.add(parts[0])
        rel="/".join(parts[1:])
        if rel in entries:raise ValueError("Duplicate member "+name)
        entries[rel]=data
    if path.suffix.lower()==".zip":
        with ZipFile(path) as z:
            for m in z.infolist():
                if (m.external_attr>>16)&0o170000==0o120000:raise ValueError("Link member "+m.filename)
                if not m.is_dir():register(m.filename,z.read(m))
    else:
        with tarfile.open(path,"r:*") as z:
            for m in z:
                if m.isdir():continue
                if not m.isfile():raise ValueError("Non-file member "+m.name)
                register(m.name,z.extractfile(m).read())
    if len(roots)!=1:issues.append("Expected a single source root")
    for key in entries:
        p=PurePosixPath(key)
        if (set(p.parts)&{"dist","build","__pycache__",".git",".pytest_cache",".venv"}
            or any(a.endswith(".egg-info") for a in p.parts)
            or p.suffix.lower() in {".whl",".pyz",".pyc",".dll",".so",".dylib",".pyd",".o",".obj"}):
            issues.append("Bundled build artifact: "+key)
    required={"README.md","pyproject.toml","aer_nc/core.py","aer_nc/native.py","aer_nc/aer.c",
              "aer_nc/aer.h","tools/zarr_compare.py","tools/release_gate.py","vectors/expected.json",
              "docs/AER-NC-4.0-CN.md","docs/AER-NC-4.0-EN.md","SHA256SUMS"}
    for n in sorted(required-entries.keys()):issues.append("Missing source item: "+n)
    listed={}
    for row in entries.get("SHA256SUMS",b"").decode("utf-8").splitlines():
        m=re.fullmatch(r"([0-9a-f]{64})  (.+)",row)
        if not m:issues.append("Malformed manifest row: "+row[:120]);continue
        h,n=m.groups()
        if n in listed:issues.append("Duplicate manifest entry: "+n)
        listed[n]=h
    files=set(entries)-{"SHA256SUMS"}
    for n in sorted(files-set(listed)):issues.append("Unlisted: "+n)
    for n in sorted(set(listed)-files):issues.append("Unexpected manifest entry: "+n)
    for n in sorted(set(listed)&files):
        if H(entries[n])!=listed[n]:issues.append("Hash mismatch: "+n)
    return {"name":path.name,"root":sorted(roots),"sha256":H(path.read_bytes()),
            "files":len(entries),"manifest_rows":len(listed),"errors":issues},entries

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("zip",type=Path);ap.add_argument("tar",type=Path)
    ap.add_argument("--json",type=Path)
    args=ap.parse_args()
    a,x=inspect(args.zip);b,y=inspect(args.tar)
    diff=sorted(k for k in x.keys()|y.keys() if x.get(k)!=y.get(k))
    passed=not (diff or a["errors"] or b["errors"]) and a["root"]==b["root"]
    report={"status":"PASS" if passed else "FAIL","zip":a,"tar":b,"different_members":diff,
            "scope":"source completeness, internal manifest, build residue, ZIP/TAR agreement only"}
    result=json.dumps(report,ensure_ascii=False,indent=2)+"\n"
    if args.json:
        with args.json.open("x",encoding="utf-8") as stream:stream.write(result)
    print(result,end="")
    return 0 if passed else 1
if __name__=="__main__":
    sys.exit(main())

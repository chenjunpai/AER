"""Validate paired trials and produce exact size comparisons."""
import csv
import json
from pathlib import Path
import sys

def load(name):
    rows = [json.loads(x) for x in (Path("bench")/(name+".jsonl")).read_text().splitlines()]
    d = {r["name"]:r for r in rows}
    if len(d)!=len(rows):
        raise ValueError("duplicate benchmark")
    return d

if __name__=="__main__":
    old,new,export=map(load,("baseline","native","exports"))
    if old.keys()!=new.keys() or old.keys()!=export.keys():
        raise ValueError("sample sets")
    w=csv.writer(sys.stdout,lineterminator="\n")
    w.writerow("input input_bytes v3_bytes v4_bytes v4_saved_pct reduction_vs_v3_pct v3_pack_s v4_pack_s v3_rss_KiB v4_rss_KiB input_sha256 v4_sha256 canonical_sha256".split())
    for k,a in old.items():
        b,c=new[k],export[k]
        for key in ("input_sha256","input_bytes","engine","tile","mode","blocks"):
            if a[key]!=b[key]:
                raise ValueError((k,key))
        if c["archive_sha256"]!=b["archive_sha256"]:
            raise ValueError("export mismatch")
        w.writerow([k,a["input_bytes"],a["archive_bytes"],b["archive_bytes"],b["saved_pct"],
                    round(100*(1-b["archive_bytes"]/a["archive_bytes"]),4),
                    a["pack_s"],b["pack_s"],a["peak_rss_kib"],b["peak_rss_kib"],
                    b["input_sha256"],b["archive_sha256"],c["canonical_sha256"]])

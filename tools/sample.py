"""Benchmark a group of NetCDF files with verification."""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aer_nc import Reader, pack
from aer_nc.core import digest

print("name,sha256,input_bytes,engine,bytes,blocks")
for path in map(Path, sys.argv[1:]):
    for engine in ("v2", "aer"):
        with tempfile.TemporaryDirectory(dir=".") as td:
            out = Path(td) / "sample.aer"
            pack(path, out, engine=engine)
            with Reader(out) as r:
                r.verify(path)
                print(
                    path.name,
                    digest(path),
                    path.stat().st_size,
                    engine,
                    out.stat().st_size,
                    len(r.rec),
                    sep=",",
                    flush=True,
                )

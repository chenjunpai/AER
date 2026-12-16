"""Repeat the complete pressure-level matrix. Run from the source tree after make."""

import csv, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aer_nc import pack, Reader
from aer_nc.core import digest

src, out = map(Path, sys.argv[1:])
out.mkdir()
with (out / "measured.csv").open("w", newline="") as f:
    w = csv.writer(f)
    w.writerow(
        [
            "profile",
            "engine",
            "refs",
            "revision",
            "total_bytes",
            "payload_bytes",
            "directory_bytes",
            "sha256",
            "elapsed_seconds",
        ]
    )
    for name in (
        "v2-auto",
        "lattice-none",
        "aer-none",
        "aer-level",
        "plain-auto",
        "aer-auto",
        "fast-auto",
        "bytewise",
    ):
        mode = "bytewise" if name == "bytewise" else "compact"
        engine, refs = name.split("-") if mode == "compact" else ("auto", "auto")
        path = out / (name + ".aer")
        start = time.perf_counter()
        pack(src, path, mode=mode, engine=engine, refs=refs)
        seconds = time.perf_counter() - start
        with Reader(path) as r:
            n = path.stat().st_size
            b = sum(row[1] for row in r.rec)
            w.writerow(
                [
                    mode,
                    engine,
                    refs,
                    r.revision,
                    n,
                    b,
                    n - b - 64,
                    digest(path),
                    round(seconds, 3),
                ]
            )
            f.flush()
            print(name, n, round(seconds, 3), flush=True)

"""Repeatable single-thread microbenchmark for the revision-4 tile codec."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import time
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeat", type=int, default=7)
    args = parser.parse_args()
    if args.repeat < 5:
        raise SystemExit("At least five repeats are required")
    os.environ["AER4_TILE_LIB"] = str(args.library.resolve())
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    sys.path.insert(0, str(args.root.resolve()))
    import numpy as np
    from aer_nc.codec import decode, encode

    rng = np.random.default_rng(20261217)
    y, x = np.indices((128, 128))
    smooth = (100000 + 17 * x + 23 * y + ((x * y) % 31)).astype("u4")
    reference = np.require(smooth + 3, dtype="i4")
    special = rng.integers(0, 1 << 32, (128, 128), dtype="u4")
    special.view("f4").flat[:8] = np.array(
        [np.nan, -0.0, np.inf, -np.inf, np.finfo("f4").tiny, -np.finfo("f4").tiny, 0.0, 1.0]
    )
    tiles = {
        "smooth": smooth,
        "joint": smooth,
        "noise": rng.integers(0, 1 << 32, (128, 128), dtype="u4"),
        "constant": np.full((128, 128), 42, dtype="u4"),
        "repeated": np.tile(np.arange(32, dtype="u4"), (128, 4)),
        "edge": np.where(x < 64, 1000, 1000000).astype("u4"),
        "special_float_bits": special,
    }
    rows = []
    for name, tile in tiles.items():
        for engine in ("aer", "fast", "balanced"):
            ref = reference if name == "joint" else None
            encoded = encode(tile, engine=engine, ref=ref)
            if not np.array_equal(decode(encoded, tile.shape, ref=ref).view("u4"), tile.view("u4")):
                raise AssertionError(f"bitwise mismatch: {name}/{engine}")
            times = []
            digests = []
            sizes = []
            for _ in range(args.repeat):
                start = time.perf_counter()
                candidate = encode(tile, engine=engine, ref=ref)
                times.append(time.perf_counter() - start)
                if not np.array_equal(decode(candidate, tile.shape, ref=ref).view("u4"), tile.view("u4")):
                    raise AssertionError(f"repeat bitwise mismatch: {name}/{engine}")
                digests.append(hashlib.sha256(candidate).hexdigest())
                sizes.append(len(candidate))
            row = {
                "case": name,
                "engine": engine,
                "references": ref is not None,
                "repeat": args.repeat,
                "logical_bytes": tile.nbytes,
                "encoded_bytes_median": statistics.median(sizes),
                "encoded_sha256": digests[0],
                "deterministic_stream": len(set(digests)) == 1 and len(set(sizes)) == 1,
                "encode_seconds_median": statistics.median(times),
                "encode_seconds_min": min(times),
                "encode_seconds_max": max(times),
                "encode_seconds_all": times,
                "bitwise_verification": True,
            }
            rows.append(row)
            print(f"{name:20s} {engine:8s} {row['encoded_bytes_median']:8d} bytes "
                  f"{row['encode_seconds_median'] * 1000:9.3f} ms", flush=True)
    result = {
        "protocol": "aer-codec-microbenchmark-v1",
        "root": str(args.root.resolve()),
        "library_sha256": hashlib.sha256(args.library.read_bytes()).hexdigest(),
        "repeat": args.repeat,
        "threads": {"OPENBLAS_NUM_THREADS": os.environ["OPENBLAS_NUM_THREADS"], "OMP_NUM_THREADS": os.environ["OMP_NUM_THREADS"]},
        "rows": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

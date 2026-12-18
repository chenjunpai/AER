"""Deterministic differential fuzzing of native and scalar revision-4 decoders."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from aer_nc import codec, reference


def attempt(decoder, data, shape, ref):
    try:
        return True, decoder(data, shape, ref).view("u4").tobytes(), None
    except Exception as exc:
        return False, None, type(exc).__name__


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)
    start = time.perf_counter()
    failures = []
    accepted = rejected = 0
    valid_streams = []
    for shape in ((1, 1), (1, 24), (24, 1), (7, 9), (16, 16), (24, 24)):
        for kind in range(4):
            if kind == 0:
                tile = rng.integers(0, 1 << 32, shape, dtype="u4")
            elif kind == 1:
                tile = np.zeros(shape, dtype="u4")
            elif kind == 2:
                y, x = np.indices(shape)
                tile = (x * 13 + y * 17).astype("u4")
            else:
                tile = rng.integers(0, 1 << 16, shape, dtype="u4")
            for engine in ("aer", "fast", "balanced"):
                encoded = codec.encode(tile, engine)
                valid_streams.append((encoded, shape))
                for cut in sorted({0, 1, len(encoded) // 2, max(0, len(encoded) - 1)}):
                    truncated = encoded[:cut]
                    native = attempt(codec.decode, truncated, shape, None)
                    scalar = attempt(reference.decode, truncated, shape, None)
                    if native[0] or scalar[0]:
                        failures.append({"kind": "truncation_accepted", "shape": shape, "cut": cut,
                                         "native_accepted": native[0], "reference_accepted": scalar[0]})
    for index in range(args.cases):
        if index % 2:
            shape = (int(rng.integers(1, 25)), int(rng.integers(1, 25)))
            data = rng.bytes(int(rng.integers(0, min(300, 1 + 4 * shape[0] * shape[1]) + 1)))
            kind = "random"
        else:
            original, shape = valid_streams[int(rng.integers(len(valid_streams)))]
            data = bytearray(original)
            for _ in range(int(rng.integers(1, 5))):
                action = int(rng.integers(3))
                if action == 0 and data:
                    data[int(rng.integers(len(data)))] ^= int(rng.integers(1, 256))
                elif action == 1 and data:
                    del data[int(rng.integers(len(data))):]
                else:
                    data.extend(rng.bytes(int(rng.integers(1, 5))))
            data = bytes(data)
            kind = "mutation"
        ref = np.zeros(shape, dtype="i4") if data and data[0] & 15 in (13, 14) else None
        native = attempt(codec.decode, data, shape, ref)
        scalar = attempt(reference.decode, data, shape, ref)
        if native[0] != scalar[0] or (native[0] and native[1] != scalar[1]):
            failures.append({"kind": kind, "case": index, "shape": shape, "data_hex": data.hex(),
                             "native_accepted": native[0], "reference_accepted": scalar[0],
                             "native_error": native[2], "reference_error": scalar[2]})
        elif native[0]:
            accepted += 1
        else:
            rejected += 1
    report = {
        "protocol": "aer-native-differential-fuzz-v1", "seed": args.seed,
        "random_and_mutation_cases": args.cases, "valid_streams": len(valid_streams),
        "accepted_by_both": accepted, "rejected_by_both": rejected,
        "seconds": time.perf_counter() - start, "failures": failures,
        "status": "PASS" if not failures else "FAIL",
        "scope": "native C versus scalar Python acceptance and output; malformed archive-container fuzz is separate",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Fuzz {report['status']}: {args.cases} cases, {accepted} accepted, {rejected} rejected, {len(failures)} disagreements")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

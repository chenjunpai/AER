"""Cross-decode frozen vectors and new encoder output with independent readers."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aer_nc import codec, reference

sys.path.insert(0, str(Path(__file__).resolve().parent))
import standalone


def words(value):
    return np.asarray(value, dtype="i8").astype("u4").tobytes()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy-root", type=Path, required=True)
    parser.add_argument("--legacy-library", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    previous = os.environ.get("AER4_TILE_LIB")
    os.environ["AER4_TILE_LIB"] = str(args.legacy_library.resolve())
    spec = importlib.util.spec_from_file_location("historical_codec", args.legacy_root / "aer_nc" / "codec.py")
    legacy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(legacy)
    if previous is None:
        os.environ.pop("AER4_TILE_LIB", None)
    else:
        os.environ["AER4_TILE_LIB"] = previous
    if not Path(legacy.lib._name).samefile(args.legacy_library) or Path(codec.lib._name).samefile(args.legacy_library):
        raise RuntimeError("reader libraries not isolated")
    root = Path(__file__).resolve().parents[1]
    records = []

    def check(label, encoded, shape, ref=None):
        expected = codec.decode(encoded, shape, ref).view("u4").tobytes()
        readers = {
            "python_reference": reference.decode(encoded, shape, ref).view("u4").tobytes(),
            "standalone_scalar": words(standalone.decode(encoded, shape, None if ref is None else ref.ravel().tolist())),
            "historical_python_and_c": legacy.decode(encoded, shape, ref).view("u4").tobytes(),
        }
        for reader, restored in readers.items():
            if restored != expected:
                raise AssertionError(f"{label}: {reader} mismatch")
        records.append({
            "case": label, "shape": list(shape), "mode": encoded[0], "encoded_bytes": len(encoded),
            "encoded_sha256": hashlib.sha256(encoded).hexdigest(),
            "decoded_sha256": hashlib.sha256(expected).hexdigest(), "readers": list(readers), "status": "PASS",
        })

    for folder in (root / "legacy" / "vectors", root / "vectors"):
        for name in ("tiles.json", "pivot.json"):
            path = folder / name
            if not path.exists():
                continue
            for index, item in enumerate(json.loads(path.read_text(encoding="utf-8"))):
                shape = tuple(item["shape"])
                ref = np.frombuffer(bytes.fromhex(item["parent_hex"]), "<i4").reshape(shape) if "parent_hex" in item else None
                check(f"frozen:{folder.name}/{name}:{index}", bytes.fromhex(item["encoded_hex"]), shape, ref)
    rng = np.random.default_rng(20261217)
    for shape in ((1, 1), (1, 31), (31, 1), (7, 9), (16, 16), (33, 17)):
        y, x = np.indices(shape)
        cases = {
            "noise": rng.integers(0, 1 << 32, shape, dtype="u4"),
            "smooth": (1000 + 11 * x + 17 * y).astype("u4"),
            "constant": np.full(shape, 0x80000000, dtype="u4"),
            "edge": np.where(x < max(1, shape[1] // 2), 0, 0xFFFFFFFF).astype("u4"),
        }
        for kind, tile in cases.items():
            for engine in ("aer", "fast", "balanced", "words"):
                encoded = codec.encode(tile, engine)
                check(f"generated:{shape}:{kind}:{engine}", encoded, shape)
        ref = np.require(cases["smooth"] + 7, dtype="i4")
        for engine in ("aer", "fast", "balanced"):
            encoded = codec.encode(cases["smooth"], engine, ref)
            check(f"generated:{shape}:joint:{engine}", encoded, shape, ref)
    report = {
        "protocol": "aer-cross-decode-v1", "status": "PASS", "cases": len(records),
        "modes": sorted({row["mode"] for row in records}),
        "readers": ["current C", "independent Python reference", "standalone scalar", "supplied historical codec and C library"],
        "current_library_sha256": hashlib.sha256(Path(codec.lib._name).read_bytes()).hexdigest(),
        "legacy_library_sha256": hashlib.sha256(args.legacy_library.read_bytes()).hexdigest(),
        "records": records,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Cross decode PASS: {len(records)} streams; modes={report['modes']}")


if __name__ == "__main__":
    main()

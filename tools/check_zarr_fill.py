"""Probe Zarr empty-chunk omission against exact floating-point bit patterns."""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    import numpy as np
    import zarr
    from zarr.codecs import ZstdCodec

    positive_zero = np.zeros((64, 64), dtype="<f4")
    negative_zero = np.full((64, 64), -0.0, dtype="<f4")
    nan_payload = np.full((64, 64), 0x7FC0ABCD, dtype="<u4").view("<f4")
    tile = (np.arange(256, dtype="<u4").reshape(16, 16) * 0x00100001).view("<f4")
    repeated_nonconstant = np.tile(tile, (4, 4))
    cases = {
        "positive_zero": positive_zero,
        "negative_zero": negative_zero,
        "nan_payload": nan_payload,
        "nan_payload_second": np.full((64, 64), 0x7FA12345, dtype="<u4").view("<f4"),
        "positive_infinity": np.full((64, 64), np.inf, dtype="<f4"),
        "negative_infinity": np.full((64, 64), -np.inf, dtype="<f4"),
        "fill_sentinel": np.full((64, 64), -9999.0, dtype="<f4"),
        "constant": np.full((64, 64), 123.5, dtype="<f4"),
        "repeated_nonconstant_chunks": repeated_nonconstant,
    }
    results = []
    with tempfile.TemporaryDirectory(dir=".") as temporary:
        root = Path(temporary)
        for policy in ("normal", "strict"):
            for name, values in cases.items():
                path = root / f"{policy}-{name}.zarr"
                zarr.config.set({"array.write_empty_chunks": policy == "strict", "async.concurrency": 1, "threading.max_workers": 1})
                group = zarr.open_group(str(path), mode="w", zarr_format=3)
                array = group.create_array(
                    "x", shape=values.shape, chunks=(16, 16), dtype=values.dtype,
                    compressors=[ZstdCodec(level=3)], fill_value=0 if policy == "normal" else None,
                )
                array[:, :] = values
                restored = np.asarray(array[:, :])
                bitwise = restored.view("u4").tobytes() == values.view("u4").tobytes()
                chunk_files = sum(1 for item in path.rglob("*") if item.is_file() and item.name != "zarr.json")
                results.append({
                    "policy": policy, "case": name, "bitwise_verification": bitwise,
                    "stored_chunk_files": chunk_files,
                    "acceptance": "PASS" if bitwise else "FAIL: normal empty-chunk omission is not bit-exact for this case",
                })
                print(policy, name, "bitwise=", bitwise, "chunks=", chunk_files, flush=True)
    strict_failures = [r for r in results if r["policy"] == "strict" and not r["bitwise_verification"]]
    report = {
        "protocol": "zarr-empty-chunk-bitwise-probe-v1", "zarr_version": zarr.__version__,
        "results": results, "strict_status": "PASS" if not strict_failures else "FAIL",
        "normal_status": "PASS" if all(r["bitwise_verification"] for r in results if r["policy"] == "normal") else "FAIL",
        "note": "Normal mode is inadmissible for any affected bit-exact array; strict mode forces empty chunks to be stored.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if strict_failures:
        raise SystemExit("Strict Zarr fill policy failed bitwise verification")


if __name__ == "__main__":
    main()

"""Rebuild frozen Compact/Bytewise/Joint/Paged/integer vectors and compare exact bytes."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--new-vectors", type=Path, required=True)
    parser.add_argument("--native-lib", type=Path, required=True)
    parser.add_argument("--cross-decode", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.new_vectors.exists() or args.output.exists() or args.log.exists():
        parser.error("vector acceptance outputs must be new")
    env = os.environ.copy()
    env["AER4_TILE_LIB"] = str(args.native_lib.resolve())
    command = [sys.executable, str(root / "tools/vectors.py"), str(args.new_vectors)]
    result = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True, errors="replace")
    args.log.write_text("COMMAND: " + subprocess.list2cmdline(command) + "\n" + result.stdout + result.stderr
                        + f"\nEXIT_CODE: {result.returncode}\n", encoding="utf-8")
    errors = []
    records = []
    frozen_expected = json.loads((root / "vectors/expected.json").read_text(encoding="utf-8"))
    new_expected_path = args.new_vectors / "expected.json"
    new_expected = json.loads(new_expected_path.read_text(encoding="utf-8")) if new_expected_path.is_file() else {}
    if frozen_expected != new_expected:
        errors.append("rebuilt expected.json differs from frozen expected.json")
    for name in ("compact", "bytewise", "joint", "paged"):
        frozen, rebuilt = root / "vectors" / f"{name}.aer", args.new_vectors / f"{name}.aer"
        item = {"name": name, "frozen_sha256": digest(frozen),
                "rebuilt_sha256": digest(rebuilt) if rebuilt.is_file() else None,
                "frozen_bytes": frozen.stat().st_size, "rebuilt_bytes": rebuilt.stat().st_size if rebuilt.is_file() else None}
        item["encoding_byte_identical"] = item["frozen_sha256"] == item["rebuilt_sha256"]
        item["decoded_stream_digest_identical"] = new_expected.get(name, {}).get("canonical_sha256") == frozen_expected[name]["canonical_sha256"]
        records.append(item)
        if not item["encoding_byte_identical"] or not item["decoded_stream_digest_identical"]:
            errors.append(name + ": frozen archive rebuild mismatch")
    frozen_pivot = json.loads((root / "vectors/pivot.json").read_text(encoding="utf-8"))
    rebuilt_pivot_path = args.new_vectors / "pivot.json"
    rebuilt_pivot = json.loads(rebuilt_pivot_path.read_text(encoding="utf-8")) if rebuilt_pivot_path.is_file() else []
    pivot_identical = frozen_pivot == rebuilt_pivot
    if not pivot_identical or len(frozen_pivot) != 8:
        errors.append("integer pivot vectors 23-30 differ from frozen bytes")
    cross = json.loads(args.cross_decode.read_text(encoding="utf-8"))
    legal_modes = list(range(15)) + list(range(23, 31))
    if cross.get("status") != "PASS" or cross.get("cases") != 137 or cross.get("modes") != legal_modes:
        errors.append("cross-decode inventory is not 137 streams and all 23 legal integer modes")
    report = {"protocol": "aer-frozen-vector-rebuild-v1", "status": "PASS" if result.returncode == 0 and not errors else "FAIL",
              "generator_exit_code": result.returncode, "archives": records,
              "integer_pivot_modes": list(range(23, 31)), "integer_pivot_byte_identical": pivot_identical,
              "cross_decode_cases": cross.get("cases"), "cross_decode_modes": cross.get("modes"),
              "encoding_note": "Frozen explicit vectors must remain byte-identical; general engine search policy is not treated as a wire-format change.",
              "errors": errors}
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "archives": len(records), "errors": errors}, indent=2))
    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()

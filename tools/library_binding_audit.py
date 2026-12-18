"""Audit actual per-version package/native identities in a completed benchmark matrix."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def same_path(actual: str, expected: Path) -> bool:
    try:
        return Path(actual).resolve() == expected.resolve()
    except (OSError, RuntimeError):
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, required=True)
    parser.add_argument("--candidate-root", type=Path, required=True)
    parser.add_argument("--v4-root", type=Path, required=True)
    parser.add_argument("--candidate-lib", type=Path, required=True)
    parser.add_argument("--v4-lib", type=Path, required=True)
    parser.add_argument("--negative-report", type=Path, required=True)
    parser.add_argument("--negative-log", type=Path, required=True)
    parser.add_argument("--native-build", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with (args.matrix / "results.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    environment = json.loads((args.matrix / "environment.json").read_text(encoding="utf-8"))
    candidate_sha, v4_sha = digest(args.candidate_lib), digest(args.v4_lib)
    errors = []
    counts = {"aer5_native_rows": 0, "aer4_native_rows": 0, "bytewise_rows": 0, "zarr_rows": 0}
    implementations = {"aer5": set(), "aer4": set()}
    for row in rows:
        family = row["family"]
        if family == "aer5":
            counts["aer5_native_rows"] += 1
            expected_root, expected_lib, expected_sha = args.candidate_root, args.candidate_lib, candidate_sha
            implementations["aer5"].add(row["implementation_sha256"])
        elif family == "aer4":
            counts["aer4_native_rows"] += 1
            expected_root, expected_lib, expected_sha = args.v4_root, args.v4_lib, v4_sha
            implementations["aer4"].add(row["implementation_sha256"])
        elif family == "bytewise":
            counts["bytewise_rows"] += 1
            continue
        else:
            counts["zarr_rows"] += 1
            continue
        label = row["run_id"]
        if row["status"] != "ok":
            errors.append(label + ": native row did not pass")
        if not same_path(row["package_root"], expected_root):
            errors.append(label + ": package root mismatch")
        if not same_path(row["native_library_path"], expected_lib) or row["native_library_sha256"] != expected_sha:
            errors.append(label + ": native library identity mismatch")
    if counts["aer5_native_rows"] != 384 or counts["aer4_native_rows"] != 96 or counts["bytewise_rows"] != 3:
        errors.append("unexpected native/bytewise row inventory: " + repr(counts))
    for family, key in (("aer5", "candidate_implementation_sha256"), ("aer4", "v4_implementation_sha256")):
        if implementations[family] != {environment[key]}:
            errors.append(f"{family}: implementation identity differs from environment")
    if environment["candidate_library"]["sha256"] != candidate_sha or environment["v4_library"]["sha256"] != v4_sha:
        errors.append("environment library digests differ from actual files")
    if candidate_sha == v4_sha:
        errors.append("candidate and v4 native libraries are not distinct")
    negative = json.loads(args.negative_report.read_text(encoding="utf-8"))
    negative_log = args.negative_log.read_text(encoding="utf-8")
    if (not same_path(negative["package"], args.v4_root / "aer_nc/__init__.py")
            or not same_path(negative["loaded_library"], args.candidate_lib)
            or negative["library_sha256"] != candidate_sha
            or negative["candidate_library_sha256"] != candidate_sha
            or "Native binding mismatch" not in negative_log):
        errors.append("wrong-library positive reproduction or rejection evidence is invalid")
    build = json.loads(args.native_build.read_text(encoding="utf-8"))
    versions = {row["name"]: row for row in build.get("versions", [])}
    if build.get("status") != "PASS":
        errors.append("independent native builds did not pass")
    for name, path, sha in (("candidate", args.candidate_lib, candidate_sha), ("v4", args.v4_lib, v4_sha)):
        if versions.get(name, {}).get("windows_sha256") != sha or path.stat().st_size == 0:
            errors.append(name + ": native build identity mismatch")
    report = {"protocol": "aer-native-binding-audit-v1", "status": "PASS" if not errors else "FAIL",
              "counts": counts, "candidate": {"root": str(args.candidate_root.resolve()), "library": str(args.candidate_lib.resolve()),
                                               "sha256": candidate_sha, "implementation_sha256": environment["candidate_implementation_sha256"]},
              "v4": {"root": str(args.v4_root.resolve()), "library": str(args.v4_lib.resolve()),
                     "sha256": v4_sha, "implementation_sha256": environment["v4_implementation_sha256"]},
              "wrong_library_reproduction": "v4 package loaded candidate library before the fix",
              "wrong_library_rejected": "Native binding mismatch" in negative_log,
              "scope": "actual loaded package root and native identity; no cross-version C-core borrowing",
              "errors": errors}
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "counts": counts, "errors": errors}, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

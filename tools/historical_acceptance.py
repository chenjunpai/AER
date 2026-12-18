"""Run original-RC2 real-data reader checks and revision-3 migration acceptance."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--semantic-dir", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--rc2-root", type=Path, required=True)
    parser.add_argument("--rc2-library", type=Path, required=True)
    parser.add_argument("--grib", type=Path, required=True)
    parser.add_argument("--legacy-archive", type=Path, required=True)
    parser.add_argument("--legacy-source", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--migration-output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from aer_nc import Reader, migrate, pack
    if args.work_dir.exists() or (args.evidence / "historical-reader").exists():
        parser.error("historical acceptance outputs must be new")
    if args.output.exists() or args.migration_output.exists():
        parser.error("historical summary outputs must be new")
    args.work_dir.mkdir(parents=True)
    args.evidence.mkdir(parents=True, exist_ok=True)
    reports = args.evidence / "historical-reader"
    reports.mkdir()
    driver_log = reports / "driver.log"
    semantic = json.loads((args.semantic_dir / "semantic-validation.json").read_text(encoding="utf-8"))
    rc2_sha = digest(args.rc2_library)
    records = []
    errors = []

    def run(command, label):
        result = subprocess.run([str(x) for x in command], cwd=root, env=os.environ.copy(),
                                capture_output=True, text=True, errors="replace")
        with driver_log.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(f"\nCOMMAND {label}: {subprocess.list2cmdline([str(x) for x in command])}\n")
            stream.write(result.stdout + result.stderr + f"\nEXIT_CODE: {result.returncode}\n")
        return result

    for index, entry in enumerate(semantic["datasets"]):
        source = args.inputs / entry["dataset"]
        archive = args.semantic_dir / f"dataset-{index:02d}" / "archive.aer"
        output = reports / f"compact-{index:02d}.json"
        command = [sys.executable, root / "tools/historical_reader.py", "--root", args.rc2_root,
                   "--library", args.rc2_library, "--archive", archive, "--source", source, "--output", output]
        result = run(command, f"compact-{index:02d}")
        item = {"dataset": entry["dataset"], "kind": "Compact", "exit_code": result.returncode,
                "report": str(output.relative_to(args.evidence))}
        if output.is_file():
            detail = json.loads(output.read_text(encoding="utf-8"))
            item.update(detail)
            if (detail.get("status") != "PASS" or detail.get("native_library_sha256") != rc2_sha
                    or detail.get("source_sha256") != entry["source_sha256"]
                    or detail.get("archive_sha256") != entry["archive_sha256"]):
                errors.append(entry["dataset"] + ": RC2 identity or digest mismatch")
        else:
            errors.append(entry["dataset"] + ": historical Reader produced no report")
        records.append(item)

    grib_archive = args.work_dir / "grib-bytewise.aer"
    try:
        pack(args.grib, grib_archive, mode="bytewise")
        with driver_log.open("a", encoding="utf-8") as stream:
            stream.write(f"\nGRIB Bytewise pack PASS: {grib_archive.stat().st_size} bytes\n")
    except Exception as exc:
        errors.append("GRIB Bytewise pack failed: " + repr(exc))
    output = reports / "grib-bytewise.json"
    command = [sys.executable, root / "tools/historical_reader.py", "--root", args.rc2_root,
               "--library", args.rc2_library, "--archive", grib_archive, "--source", args.grib, "--output", output]
    result = run(command, "grib-bytewise")
    item = {"dataset": args.grib.name, "kind": "Bytewise", "exit_code": result.returncode,
            "report": str(output.relative_to(args.evidence))}
    if output.is_file():
        detail = json.loads(output.read_text(encoding="utf-8"))
        item.update(detail)
        if detail.get("status") != "PASS" or detail.get("native_library_sha256") != rc2_sha:
            errors.append("GRIB: RC2 Bytewise verification failed")
    else:
        errors.append("GRIB: historical Reader produced no report")
    records.append(item)

    migrated = args.work_dir / "pressure-v4.aer"
    migration = {"protocol": "aer-revision3-migration-acceptance-v1", "source_archive": str(args.legacy_archive.resolve()),
                 "migrated_archive_sha256": None, "verification_source": str(args.legacy_source.resolve()),
                 "verification_source_sha256": digest(args.legacy_source)}
    try:
        migrate(args.legacy_archive, migrated)
        with Reader(migrated) as reader:
            reader.verify(args.legacy_source)
            revision = reader.revision
            blocks = len(reader.rec)
        migration.update(status="PASS", migrated_archive_sha256=digest(migrated), migrated_bytes=migrated.stat().st_size,
                         wire_revision=revision, blocks=blocks,
                         verification="migrated archive full verification against the corresponding original pressure NetCDF")
    except Exception as exc:
        migration.update(status="FAIL", error=repr(exc))
        errors.append("revision-3 migration failed: " + repr(exc))
    args.migration_output.write_text(json.dumps(migration, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with driver_log.open("a", encoding="utf-8") as stream:
        stream.write("\nMIGRATION: " + json.dumps(migration, ensure_ascii=False) + "\n")

    compact_pass = sum(row.get("status") == "PASS" and row["kind"] == "Compact" for row in records)
    bytewise_pass = sum(row.get("status") == "PASS" and row["kind"] == "Bytewise" for row in records)
    if compact_pass != 16 or bytewise_pass != 1 or migration.get("status") != "PASS":
        errors.append("historical acceptance inventory is incomplete")
    report = {"protocol": "aer-historical-real-reader-v1", "status": "PASS" if not errors else "FAIL",
              "reader": "original RC2 in isolated -I worker", "rc2_root": str(args.rc2_root.resolve()),
              "rc2_library_sha256": rc2_sha, "compact_pass": compact_pass, "bytewise_pass": bytewise_pass,
              "migration_status": migration.get("status"), "records": records, "errors": errors}
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "compact_pass": compact_pass,
                      "bytewise_pass": bytewise_pass, "migration": migration.get("status"), "errors": errors}, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

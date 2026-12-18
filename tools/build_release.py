"""Build two independent, deterministic AER-NC source and installation sets.

Example: python tools/build_release.py --source . --out ../release-build
The output directory must be new. No old dist, native library, cache or VCS file
is used as a build input. This certifies artifact engineering, not release status.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
import time
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from check_source_pair import inspect as inspect_source

ROOT_NAME = "AER-NC-5.0.1"
EPOCH = 1797465600
TOP_FILES = {
    ".gitattributes", ".gitignore", "CHANGELOG.md", "CITATION.cff", "LICENSE", "Makefile",
    "PUBLICATION.md", "README.md", "RELEASE.md", "REPRODUCE.md", "RESULTS.md",
    "THIRDPARTY.md", "pyproject.toml", "requirements.txt",
}
TOP_DIRS = {".github", "aer_nc", "bench", "docs", "legacy", "tests", "tools", "vectors"}
DENIED_PARTS = {"dist", "build", "__pycache__", ".git", ".pytest_cache", ".venv", "venv"}
DENIED_SUFFIXES = {".whl", ".pyz", ".pyc", ".dll", ".so", ".dylib", ".pyd", ".o", ".obj", ".tmp"}
TEXT_SUFFIXES = {".py", ".c", ".h", ".md", ".txt", ".json", ".jsonl", ".log", ".csv", ".yml", ".yaml",
                 ".toml", ".cff", ".sh", ".gitignore", ".gitattributes"}
TEXT_NAMES = {"Makefile", "LICENSE", ".gitignore", ".gitattributes"}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def collect(source: Path) -> list[Path]:
    selected = []
    for path in source.rglob("*"):
        if path.is_symlink():
            raise RuntimeError(f"Symlink is not a permitted source input: {path}")
        if not path.is_file():
            continue
        rel = path.relative_to(source)
        if rel.parts[0] not in TOP_FILES | TOP_DIRS:
            continue
        if len(rel.parts) > 1 and rel.parts[0] not in TOP_DIRS:
            continue
        if len(rel.parts) == 1 and rel.name not in TOP_FILES:
            continue
        if set(rel.parts) & DENIED_PARTS or any(part.endswith(".egg-info") for part in rel.parts):
            continue
        if path.suffix.lower() in DENIED_SUFFIXES or rel.as_posix() == "SHA256SUMS":
            continue
        selected.append(rel)
    required = {PurePosixPath("README.md"), PurePosixPath("pyproject.toml"),
                PurePosixPath("aer_nc/core.py"), PurePosixPath("aer_nc/aer.c"),
                PurePosixPath("tools/build_release.py"), PurePosixPath("tools/check_source_pair.py"),
                PurePosixPath("docs/AER-NC-4.0-CN.md"), PurePosixPath("docs/AER-NC-4.0-EN.md")}
    missing = sorted(str(path) for path in required - {PurePosixPath(item.as_posix()) for item in selected})
    if missing:
        raise RuntimeError(f"Required source inputs missing: {missing}")
    return sorted(selected, key=lambda path: path.as_posix())


def normalized(path: Path, rel: Path, source: Path) -> bytes:
    data = path.read_bytes()
    if path.suffix.lower() in TEXT_SUFFIXES or rel.name in TEXT_NAMES:
        text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        return text.encode("utf-8")
    return data


def stage_source(source: Path, stage: Path) -> tuple[list[Path], str]:
    root = stage / ROOT_NAME
    root.mkdir(parents=True)
    tree = hashlib.sha256()
    rels = collect(source)
    for rel in rels:
        data = normalized(source / rel, rel, source)
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        tree.update(rel.as_posix().encode("utf-8") + b"\0" + data + b"\0")
    lines = []
    for rel in rels:
        lines.append(f"{digest(root / rel)}  {rel.as_posix()}\n")
    (root / "SHA256SUMS").write_text("".join(lines), encoding="utf-8", newline="\n")
    frozen = hashlib.sha256()
    for rel in sorted([*rels, Path("SHA256SUMS")], key=lambda path: path.as_posix()):
        data = (root / rel).read_bytes()
        frozen.update(rel.as_posix().encode("utf-8") + b"\0" + data + b"\0")
    return rels, frozen.hexdigest()


def source_zip(stage: Path, output: Path) -> None:
    timestamp = time.gmtime(EPOCH)[:6]
    root = stage / ROOT_NAME
    files = sorted((p for p in root.rglob("*") if p.is_file()), key=lambda p: p.relative_to(stage).as_posix())
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            name = path.relative_to(stage).as_posix()
            info = ZipInfo(name, timestamp)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9)


def source_tar(stage: Path, output: Path) -> None:
    root = stage / ROOT_NAME
    files = sorted((p for p in root.rglob("*") if p.is_file()), key=lambda p: p.relative_to(stage).as_posix())
    with tarfile.open(output, "w", format=tarfile.USTAR_FORMAT) as archive:
        for path in files:
            name = path.relative_to(stage).as_posix()
            data = path.read_bytes()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mtime = EPOCH
            info.mode = 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.type = tarfile.REGTYPE
            archive.addfile(info, io.BytesIO(data))


def run(command: list[str], cwd: Path, env: dict, log: Path) -> None:
    with log.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write("COMMAND: " + subprocess.list2cmdline(command) + "\n")
        stream.flush()
        result = subprocess.run(command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT, text=True)
        stream.write(f"EXIT_CODE: {result.returncode}\n")
    if result.returncode:
        raise RuntimeError(f"Build command failed; see {log}")


def canonical_wheel(wheel: Path) -> None:
    """Stabilize the metadata line endings, order, timestamp and ZIP attributes."""
    with ZipFile(wheel) as z:
        data = {n: z.read(n) for n in z.namelist()}
    meta = next(n for n in data if n.endswith(".dist-info/METADATA"))
    record = next(n for n in data if n.endswith(".dist-info/RECORD"))
    data[meta] = data[meta].replace(b"\r\n", b"\n")
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    def order(n):
        return (".dist-info/" in n, n)
    names = sorted(set(data) - {record}, key=order)
    for n in names:
        b = data[n]
        d = base64.urlsafe_b64encode(hashlib.sha256(b).digest()).decode().rstrip("=")
        writer.writerow((n, "sha256=" + d, len(b)))
    writer.writerow((record, "", ""))
    data[record] = buffer.getvalue().encode()
    with ZipFile(wheel, "w") as z:
        for n in names + [record]:
            zi = ZipInfo(n, time.gmtime(EPOCH)[:6])
            zi.create_system = 3
            zi.external_attr = 0o100644 << 16
            z.writestr(zi, data[n], compress_type=ZIP_DEFLATED, compresslevel=9)


def verify_wheel(wheel: Path, source: Path) -> dict:
    errors = []
    with ZipFile(wheel) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            errors.append("duplicate Wheel members")
        for path in (source / "aer_nc").glob("*"):
            if path.is_file() and path.suffix in (".py", ".c", ".h"):
                name = "aer_nc/" + path.name
                if name not in names or archive.read(name) != path.read_bytes():
                    errors.append("Wheel source mismatch: " + name)
        if any(name.lower().endswith(tuple(DENIED_SUFFIXES)) for name in names):
            errors.append("native, cache or old installation artifact in Wheel")
        metadata_name = next((name for name in names if name.endswith(".dist-info/METADATA")), None)
        record_name = next((name for name in names if name.endswith(".dist-info/RECORD")), None)
        entry_name = next((name for name in names if name.endswith(".dist-info/entry_points.txt")), None)
        if not metadata_name or not record_name or not entry_name:
            errors.append("Wheel metadata is incomplete")
        else:
            metadata = archive.read(metadata_name).decode("utf-8").replace("\r\n", "\n")
            if "Name: aer-nc\n" not in metadata or "Version: 5.0.1\n" not in metadata:
                errors.append("Wheel package identity mismatch")
            if "aer-nc = aer_nc.core:cli" not in archive.read(entry_name).decode("utf-8"):
                errors.append("Wheel CLI entry point mismatch")
            rows = list(csv.reader(io.StringIO(archive.read(record_name).decode("utf-8"))))
            recorded = {row[0]: row for row in rows}
            if set(recorded) != set(names):
                errors.append("Wheel RECORD member set mismatch")
            for row in rows:
                name, encoded, size = (row + ["", ""])[:3]
                if name == record_name:
                    if encoded or size:
                        errors.append("Wheel RECORD self-entry must be empty")
                    continue
                data = archive.read(name)
                expected = "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
                if encoded != expected or size != str(len(data)):
                    errors.append("Wheel RECORD digest mismatch: " + name)
        return {"members": len(names), "errors": errors}


def verify_zipapp(pyz: Path, source: Path) -> dict:
    errors = []
    with ZipFile(pyz) as archive:
        names = archive.namelist()
        expected = {"__main__.py", *(f"aer_nc/{p.name}" for p in (source / "aer_nc").glob("*.py"))}
        if set(names) != expected:
            errors.append("zipapp module set differs from final source")
        for path in (source / "aer_nc").glob("*.py"):
            if archive.read("aer_nc/" + path.name) != path.read_bytes():
                errors.append("zipapp source mismatch: " + path.name)
        if any(name.lower().endswith((".dll", ".so", ".dylib", ".pyd")) for name in names):
            errors.append("zipapp unexpectedly contains a native library")
    return {"members": len(names), "native_library": "external; set AER4_TILE_LIB to a trusted revision-4 build",
            "errors": errors}


def build_pass(label: str, source: Path, out: Path, python: Path) -> dict:
    folder = out / label
    stage = folder / "stage"
    stage.mkdir(parents=True)
    log = folder / "build.log"
    rels, tree_sha = stage_source(source, stage)
    artifacts = folder / "artifacts"
    artifacts.mkdir()
    source_zip_file = artifacts / "AER-NC-5.0.1-source.zip"
    source_tar_file = artifacts / "AER-NC-5.0.1-source.tar"
    source_zip(stage, source_zip_file)
    source_tar(stage, source_tar_file)
    zip_report, _ = inspect_source(source_zip_file)
    tar_report, _ = inspect_source(source_tar_file)
    if zip_report["errors"] or tar_report["errors"] or zip_report["files"] != tar_report["files"]:
        raise RuntimeError(f"Source pair validation failed in {label}: {zip_report['errors']} {tar_report['errors']}")
    env = os.environ.copy()
    env.update(SOURCE_DATE_EPOCH=str(EPOCH), PYTHONHASHSEED="0", OPENBLAS_NUM_THREADS="1",
               OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    for key in ("AER3_TILE_LIB", "AER4_TILE_LIB", "PYTHONPATH", "PYTHONHOME"):
        env.pop(key, None)
    run([str(python), "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--no-index",
         "-w", str(artifacts), "."], stage / ROOT_NAME, env, log)
    wheels = list(artifacts.glob("aer_nc-5.0.1-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"Expected exactly one newly built Wheel, got {wheels}")
    wheel = wheels[0]
    canonical_wheel(wheel)
    run([str(python), "tools/zipapp.py"], stage / ROOT_NAME, env, log)
    zipapp = stage / ROOT_NAME / "aer-nc.pyz"
    zipapp_final = artifacts / "aer-nc-5.0.1.pyz"
    shutil.copyfile(zipapp, zipapp_final)
    run([str(python), str(zipapp_final), "--version"], folder, env, log)
    wheel_report = verify_wheel(wheel, stage / ROOT_NAME)
    zipapp_report = verify_zipapp(zipapp_final, stage / ROOT_NAME)
    if wheel_report["errors"] or zipapp_report["errors"]:
        raise RuntimeError(f"Installation artifact source mismatch: {wheel_report} {zipapp_report}")
    paths = {"source_zip": source_zip_file, "source_tar": source_tar_file, "wheel": wheel, "zipapp": zipapp_final}
    return {"label": label, "source_files_including_manifest": len(rels) + 1, "frozen_tree_sha256": tree_sha,
            "source_zip_report": zip_report, "source_tar_report": tar_report,
            "wheel_verification": wheel_report, "zipapp_verification": zipapp_report,
            "artifacts": {key: {"bytes": path.stat().st_size, "sha256": digest(path), "path": str(path)}
                          for key, path in paths.items()}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    args = parser.parse_args()
    source = args.source.resolve()
    out = args.out.resolve()
    python = args.python.absolute()  # preserve virtual environment symlinks
    if out.exists():
        raise SystemExit(f"Refusing to overwrite build output: {out}")
    if out == source or source in out.parents:
        raise SystemExit("Build output must be outside the source tree")
    out.mkdir(parents=True)
    first = build_pass("pass1", source, out, python)
    second = build_pass("pass2", source, out, python)
    errors = []
    if first["frozen_tree_sha256"] != second["frozen_tree_sha256"]:
        errors.append("independent source snapshots differ")
    for key, item in first["artifacts"].items():
        if item["sha256"] != second["artifacts"][key]["sha256"]:
            errors.append(f"non-reproducible artifact: {key}")
    final = out / "artifacts"
    final.mkdir()
    for key, item in first["artifacts"].items():
        shutil.copyfile(Path(item["path"]), final / Path(item["path"]).name)
    # Recheck the actual delivered source pair, not only the pass staging copies.
    delivered_zip, delivered_zip_entries = inspect_source(final / "AER-NC-5.0.1-source.zip")
    delivered_tar, delivered_tar_entries = inspect_source(final / "AER-NC-5.0.1-source.tar")
    different = sorted(name for name in delivered_zip_entries.keys() | delivered_tar_entries.keys()
                       if delivered_zip_entries.get(name) != delivered_tar_entries.get(name))
    if delivered_zip["errors"] or delivered_tar["errors"] or different:
        errors.append("delivered source pair validation failed")
    report = {"status": "PASS" if not errors else "FAIL", "scope": "artifact reproducibility and integrity only; not stable-release acceptance",
              "source_date_epoch": EPOCH, "python": sys.version, "pass1": first, "pass2": second,
              "delivered_source_pair": {"zip": delivered_zip, "tar": delivered_tar, "different_members": different},
              "errors": errors}
    for run_report in (first, second):
        for item in run_report["artifacts"].values():
            item["path"] = Path(item["path"]).relative_to(out).as_posix()
    (out / "build-report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    sums = "".join(f"{digest(path)}  {path.name}\n" for path in sorted(final.iterdir()) if path.is_file())
    (final / "SHA256SUMS").write_text(sums, encoding="utf-8", newline="\n")
    print(json.dumps({"status": report["status"], "errors": errors,
                      "artifacts": {key: value["sha256"] for key, value in first["artifacts"].items()}}, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

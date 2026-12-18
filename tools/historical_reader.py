"""Verify current real-data archives with an isolated historical RC2 Reader."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def digest(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def worker(root: Path, library: Path, archive: Path, source: Path, output: Path):
    sys.path.insert(0, str(root))
    import aer_nc
    from aer_nc import Reader, codec
    if Path(aer_nc.__file__).resolve() != (root / "aer_nc/__init__.py").resolve():
        raise RuntimeError("historical package root mismatch")
    if Path(codec.lib._name).resolve() != library:
        raise RuntimeError("historical native library mismatch")
    with Reader(archive) as reader:
        if reader.mode == "compact":
            reader.verify(source)
            detail = "full NetCDF source verification"
        else:
            with tempfile.TemporaryDirectory(dir=output.parent) as temporary:
                restored = Path(temporary) / "restored"
                reader.unpack(restored)
                if digest(restored) != digest(source):
                    raise ValueError("Bytewise restored digest mismatch")
            detail = "Bytewise restored file SHA-256"
    report = {"status": "PASS", "reader_root": str(root), "reader_implementation": "original RC2",
              "native_library_sha256": digest(library), "archive_sha256": digest(archive),
              "source_sha256": digest(source), "verification": detail}
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sys.argv[1:2] == ["--worker"]:
        raise SystemExit("use the public named arguments")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    for key in ("AER3_TILE_LIB", "AER4_TILE_LIB", "PYTHONPATH", "PYTHONHOME"):
        env.pop(key, None)
    env["AER4_TILE_LIB"] = str(args.library.resolve())
    command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--worker",
               str(args.root.resolve()), str(args.library.resolve()), str(args.archive.resolve()),
               str(args.source.resolve()), str(args.output.resolve())]
    result = subprocess.run(command, env=env, capture_output=True, text=True, errors="replace")
    (args.output.parent / (args.output.stem + ".log")).write_text(result.stdout + result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    print(result.stdout, end="")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(*(Path(value).resolve() for value in sys.argv[2:7]))
    else:
        main()

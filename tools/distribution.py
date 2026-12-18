"""Create or check the local GitHub-layout distribution. No network or publishing operations."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_release import EPOCH, ROOT_NAME, digest, digest_bytes, verify_wheel, verify_zipapp
from check_source_pair import inspect

WHEEL = "aer_nc-5.0.1-py3-none-any.whl"
PYZ = "aer-nc-5.0.1.pyz"
MANIFEST = "SHA256SUMS"


def manifest(files):
    return "".join(f"{digest_bytes(files[k])}  {k}\n" for k in sorted(files) if k != MANIFEST).encode()


def check(root):
    files = {}
    for item in root.rglob("*"):
        rel = item.relative_to(root)
        if set(rel.parts) & {".git", "__pycache__", ".pytest_cache", ".venv"}:
            continue
        if item.is_symlink():
            raise ValueError("unexpected link: " + str(rel))
        if item.is_file():
            files[rel.as_posix()] = item.read_bytes()
    expected = manifest(files)
    if files.get(MANIFEST) != expected:
        raise ValueError("file set or SHA-256 differs from the manifest (check before building)")
    required = {"README.md", "aer_nc/_version.py", "pyproject.toml", "aer_nc/aer.c",
                "docs/AER-NC-4.0-CN.pdf", "docs/AER-NC-4.0-EN.pdf", "RELEASE.md"}
    if not required.issubset(files):
        raise ValueError("missing distribution files")
    full = "aer-nc.pyz" in files or "dist/" + WHEEL in files
    if full:
        for report in (verify_wheel(root / "dist" / WHEEL, root), verify_zipapp(root / "aer-nc.pyz", root)):
            if report["errors"]:
                raise ValueError(report["errors"])
    return {"layout": "github" if full else "source", "files": len(files),
            "manifest_sha256": digest_bytes(expected), "status": "PASS"}


def build(artifacts, output):
    if output.exists():
        raise FileExistsError(output)
    source = artifacts / (ROOT_NAME + "-source.zip")
    sums = (artifacts / MANIFEST).read_text(encoding="utf-8").splitlines()
    for name in (source.name, WHEEL, PYZ):
        if f"{digest(artifacts / name)}  {name}" not in sums:
            raise ValueError("unverified artifact: " + name)
    report, files = inspect(source)
    if report["errors"] or report["root"] != [ROOT_NAME]:
        raise ValueError(report)
    files["dist/" + WHEEL] = (artifacts / WHEEL).read_bytes()
    files["aer-nc.pyz"] = (artifacts / PYZ).read_bytes()
    files[MANIFEST] = manifest(files)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as td:
        tmp = Path(td) / "dist.zip"
        with ZipFile(tmp, "x") as archive:
            for name in sorted(files):
                zi = ZipInfo(ROOT_NAME + "/" + name, time.gmtime(EPOCH)[:6])
                zi.create_system = 3
                zi.external_attr = 0o100644 << 16
                archive.writestr(zi, files[name], compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(tmp) as archive:
            archive.extractall(td)
        result = check(Path(td) / ROOT_NAME)
        with output.open("xb") as out:
            out.write(tmp.read_bytes())
    return dict(result, sha256=digest(output), bytes=output.stat().st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    sub = commands.add_parser("build")
    sub.add_argument("--artifacts", type=Path, required=True)
    sub.add_argument("--out", type=Path, required=True)
    sub = commands.add_parser("check")
    sub.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args()
    report = check(args.root.resolve()) if args.action == "check" else build(args.artifacts, args.out)
    print(json.dumps(report, indent=2))

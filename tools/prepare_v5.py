"""Stage explicit local inputs. --published verifies and names the 17 reference files by SHA-256."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile


def stage(stream, name, root, mapping, found):
    name = name.replace("\\", "/").split("/")[-1]
    if not name or name in (".", "..") or ":" in name:
        raise ValueError("invalid filename")
    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as tmp:
        path = Path(tmp.name)
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            tmp.write(block)
            digest.update(block)
    key = digest.hexdigest()
    try:
        if mapping is not None:
            if key not in mapping or key in found:
                return
            name = mapping[key]
        dest = root / name
        if dest.exists() or dest.parent.resolve() != root.resolve():
            raise ValueError("filename conflict: " + name)
        path.rename(dest)
        found[key] = name
    finally:
        path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--published", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    dest, mapping, found = args.out, None, {}
    if args.published:
        dest = args.out / "inputs"
        dest.mkdir()
        manifest = Path(__file__).resolve().parents[1] / "bench/v5/inputs.json"
        mapping = json.loads(manifest.read_text(encoding="utf-8"))
    for src in args.inputs:
        if zipfile.is_zipfile(src):
            with zipfile.ZipFile(src) as z:
                for member in z.infolist():
                    if member.is_dir() or not member.filename.lower().endswith((".nc", ".nc4", ".grib", "wrflowinp_d03")):
                        continue
                    with z.open(member) as f:
                        stage(f, member.filename, dest, mapping, found)
        else:
            with src.open("rb") as f:
                stage(f, src.name, dest, mapping, found)
    if mapping is not None:
        if mapping != found:
            raise SystemExit("Missing or different inputs: " + ", ".join(mapping[k] for k in mapping if k not in found))
        (args.out / "stage.json").write_text(json.dumps({"samples": mapping}, indent=2) + "\n", encoding="utf-8")
    print("Staged", len(list(dest.iterdir())), "files")


if __name__ == "__main__":
    main()

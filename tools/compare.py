"""Reproduce one version of the ERA5 comparison. See REPRODUCE.md, section 5."""

import argparse
import csv
import hashlib
from pathlib import Path
import sys
import tempfile


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(args):
    # Each version runs in its own interpreter with its own compiled integer core.
    sys.path.insert(0, str(args.root.resolve()))
    from aer_nc import Reader, pack, __version__

    old = args.version == "1.1"
    expected = "1.1.0" if old else "3.0.1"
    if __version__ != expected:
        raise ValueError(f"expected aer_nc {expected}, found {__version__}")
    if old:
        # Only the 1.1.0 API needs the original profile literals.
        api = {"compact": "science", "bytewise": "exact"}
    else:
        api = {"compact": "compact", "bytewise": "bytewise"}
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(["version", "input", "mode", "source_bytes", "archive_bytes",
                "saved_pct", "input_sha256", "archive_sha256"])
    for name in ("accum", "instant", "pressure"):
        src = getattr(args, name)
        for mode in ("bytewise", "compact"):
            with tempfile.TemporaryDirectory(dir=".") as td:
                out = Path(td) / "archive.aer"
                engine = "aer" if mode == "compact" else "auto"
                if args.version == "2.0":
                    engine = "v2"
                pack(src, out, mode=api[mode], engine=engine, tile=128)
                with Reader(out) as r:
                    r.verify(src)
                    if mode == "bytewise":
                        dest = Path(td) / "restored.nc"
                        r.unpack(dest)
                        if sha(dest) != sha(src):
                            raise ValueError("restored file differs")
                n, b = src.stat().st_size, out.stat().st_size
                w.writerow([args.version, name, mode, n, b, f"{100*(1-b/n):.4f}",
                            sha(src), sha(out)])
                sys.stdout.flush()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path, help="source tree containing aer_nc")
    p.add_argument("version", choices=["1.1", "2.0", "3.0"])
    for key in ("accum", "instant", "pressure"):
        p.add_argument(key, type=Path)
    run(p.parse_args())

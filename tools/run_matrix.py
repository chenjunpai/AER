"""Run the matched benchmark protocol on a verified reference workspace and trusted v4 tree."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent


def run(tool, *args):
    subprocess.run([sys.executable, str(TOOLS / tool), *map(str, args)], cwd=ROOT, check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace", type=Path)
    ap.add_argument("v4_root", type=Path)
    ap.add_argument("out", type=Path)
    args = ap.parse_args()
    work, old, out = (p.resolve() for p in (args.workspace, args.v4_root, args.out))
    suffix = "dll" if sys.platform == "win32" else "dylib" if sys.platform == "darwin" else "so"
    newlib, oldlib = [r / "aer_nc" / ("libaer." + suffix) for r in (ROOT, old)]
    if not newlib.is_file() or not oldlib.is_file() or oldlib.samefile(newlib):
        ap.error("build separate 4.0.0 and 5.0.1 native libraries first")
    samples = json.loads((ROOT / "bench/v5/inputs.json").read_text(encoding="utf-8"))
    if json.loads((work / "stage.json").read_text(encoding="utf-8"))["samples"] != samples:
        ap.error("workspace differs from reference inputs")
    for sha, name in samples.items():
        h = hashlib.sha256()
        with (work/"inputs"/name).open("rb") as f:
            for chunk in iter(lambda: f.read(1024*1024), b""):
                h.update(chunk)
        if h.hexdigest() != sha:
            ap.error("source mismatch: " + name)
    out.mkdir(parents=True, exist_ok=False)
    sources, subset = [], []
    for name in samples.values():
        src = work / "inputs" / name
        if name.endswith(".nc") and not name.startswith("OR_ABI"):
            derived = out / "fixed" / name
            run("fixed_width_subset.py", src, derived)
            scope = json.loads(Path(str(derived) + ".scope.json").read_text(encoding="utf-8"))
            if [v["name"] for v in scope["omitted_variables"]] != ["expver"]:
                raise ValueError("unexpected variable scope")
            src = derived
        sources.append(src)
        if "pressure" in name or "accum" in name or "_s20252001800288_" in name:
            subset.append(src)
    for n in (128, 64, 256):
        options = (["--v4-root", old, "--v4-native-lib", oldlib] if n == 128 else
                   ["--engines", "balanced", "--time-chunks", "4"])
        batch = out / ("matrix-main-v3" if n == 128 else f"sensitivity-{n}")
        run("zarr_compare.py", *(sources if n == 128 else subset), "--out", batch,
            "--native-lib", newlib, "--tile", n, "--threads", 1, "--repeat", 3,
            "--seed", 42, "--fail-fast", *options)
    run("recheck_bench.py", out, out / "reports")
    run("latency_focus.py", work / "inputs/wrflowinp_d03", "--out", out / "wrf-latency", "--native-lib", newlib)


if __name__ == "__main__":
    main()

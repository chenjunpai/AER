"""Recheck a local benchmark evidence folder without NetCDF/Zarr or raw data."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for batch, tile in (("matrix-main-v3", 128), ("sensitivity-64", 64), ("sensitivity-256", 256)):
        base = args.evidence.resolve() / batch
        manifest = json.loads((base / "dataset-manifest.json").read_text(encoding="utf-8"))
        names = [d["dataset"] for d in manifest["datasets"]]
        options = [] if tile == 128 else ["--time-chunks", "4", "--engines", "balanced", "--no-v4"]
        report = (args.output / f"validated-{tile}.json").resolve()
        subprocess.run([sys.executable, str(Path(__file__).with_name("release_gate.py").resolve()),
                        str(base / "results.csv"), "--datasets", *names, "--repeat", "3",
                        "--tile", str(tile), *options, "--output", str(report)], check=True, cwd=base)


if __name__ == "__main__":
    main()

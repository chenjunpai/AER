"""Exercise both wire-4 reader directions in separate processes using locally built libraries."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def case(path):
    import numpy as np
    from scipy.io import netcdf_file
    with netcdf_file(path, mode="w", version=2) as f:
        for name, length in (("time", 6), ("level", 3), ("lat", 64), ("lon", 96)):
            f.createDimension(name, length)
            f.createVariable(name, "i", (name,))[:] = np.arange(length)
        dims = ("time", "level", "lat", "lon")
        field = f.createVariable("temperature", "f", dims)
        field.units = "K"
        t, z, y, x = np.indices((6, 3, 64, 96))
        vals = (273 + (x + 2*y + 3*z + t + (x*y % 7))/64).astype("f4")
        vals[0, 0, 1, :4] = np.array([0, 0x80000000, 0x7fc01234, 0x7f800000], "u4").view("f4")
        field[:] = vals
        code = f.createVariable("packed", "h", dims)
        code.scale_factor = np.float32(0.25)
        code.add_offset = np.float32(-8)
        code[:] = (x + y + 2*z).astype("i2")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v4-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    roots = {"5.0.1": Path(__file__).resolve().parents[1], "4.0.0": args.v4_root.resolve()}
    if len(set(roots.values())) != 2:
        parser.error("separate, trusted source trees required")
    native = "libaer." + ("dll" if os.name == "nt" else "dylib" if sys.platform == "darwin" else "so")
    libs = {v: root / "aer_nc" / native for v, root in roots.items()}
    def run(ver, *args):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH","PYTHONHOME") and not k.startswith("AER")}
        if "AER_NETCDF_LIB" in os.environ:
            env["AER_NETCDF_LIB"] = os.environ["AER_NETCDF_LIB"]
        env.update(AER4_TILE_LIB=str(libs[ver]), OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1",
                   PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, "-m", "aer_nc", *map(str, args)], check=True,
                              cwd=roots[ver], env=env, stdout=subprocess.PIPE, text=True).stdout.strip()
    meta = {}
    for v in roots:
        if run(v, "--version") != "AER-NC " + v:
            raise RuntimeError("incorrect software version")
        meta[v] = {"native_sha256": sha(libs[v]), "core_sha256": sha(roots[v] / "aer_nc/core.py")}
    records = []
    with tempfile.TemporaryDirectory() as td:
        temp = Path(td).resolve()
        generated = temp / "field.nc"
        case(generated)
        root = roots["5.0.1"]
        for src in (root/"legacy/vectors/layers.nc", root/"legacy/vectors/source.nc",
                    root/"vectors/paged.nc", generated):
            for writer, reader in (("4.0.0", "5.0.1"), ("5.0.1", "4.0.0")):
                engines = ["aer", "bytewise"]
                if writer == "5.0.1":
                    engines += ["balanced", "fast", "stream", "portable"]
                for engine in engines:
                    out = temp / (str(len(records)) + ".aer")
                    exact = engine == "bytewise"
                    options = ["--mode", "bytewise"] if exact else ["--engine", engine, "--tile", "64"]
                    run(writer, "pack", src, out, *options)
                    run(reader, "verify", out, "--against", src)
                    if exact:
                        restored = out.with_suffix(".bin")
                        run(reader, "unpack", out, restored)
                        if restored.read_bytes() != src.read_bytes():
                            raise ValueError("bytewise mismatch")
                    records.append(dict(source=src.name, writer=writer, reader=reader, engine=engine,
                                        source_sha256=sha(src), archive_sha256=sha(out), bytes=out.stat().st_size))
    summary = dict(implementations=meta, cases=len(records), records=records, status="PASS")
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
        f.write("\n")
    print(f"{len(records)} cross-version checks passed")


if __name__ == "__main__":
    main()

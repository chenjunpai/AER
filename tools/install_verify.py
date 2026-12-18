"""Fresh-wheel and zipapp installation acceptance on synthetic local inputs."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--zipapp", type=Path, required=True)
    parser.add_argument("--native-lib", type=Path, required=True)
    parser.add_argument("--netcdf-lib", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    log_path = out / "install-smoke.log"
    records = []

    def run(label, command, env=None, expected=0):
        with log_path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write("COMMAND " + label + ": " + subprocess.list2cmdline([str(x) for x in command]) + "\n")
            stream.flush()
            result = subprocess.run([str(x) for x in command], cwd=out, env=env, stdout=stream,
                                    stderr=subprocess.STDOUT, text=True)
            stream.write(f"EXIT_CODE: {result.returncode}\n")
        records.append({"label": label, "command": [str(x) for x in command],
                        "exit_code": result.returncode, "expected_exit_code": expected})
        if result.returncode != expected:
            raise RuntimeError(f"unexpected exit for {label}: {result.returncode}, expected {expected}")

    base_env = os.environ.copy()
    for key in ("AER3_TILE_LIB", "AER4_TILE_LIB", "PYTHONPATH", "PYTHONHOME"):
        base_env.pop(key, None)
    native_env = base_env.copy()
    native_env.update(AER4_TILE_LIB=str(args.native_lib.resolve()), AER_NETCDF_LIB=str(args.netcdf_lib.resolve()))
    run("create-wheel-venv", [sys.executable, "-m", "venv", out / "venv"], base_env)
    python = out / ("venv/Scripts/python.exe" if os.name == "nt" else "venv/bin/python")
    run("install-wheel-and-xarray", [python, "-m", "pip", "install", str(args.wheel.resolve()), "xarray"], base_env)
    run("wheel-pip-check", [python, "-m", "pip", "check"], base_env)
    run("wheel-version", [python, "-I", "-m", "aer_nc", "--version"], base_env)
    run("zipapp-version", [python, "-I", str(args.zipapp.resolve()), "--version"], base_env)
    make_source = '''import numpy as np
from pathlib import Path
from aer_nc import ncbridge as nc
schema={"format":2,"groups":[{"parent":None,"name":"","dims":[["y",16,False],["x",16,False]],"attrs":[]}],
"vars":[{"g":0,"name":"x","type":5,"shape":[16,16],"dims":[[0,0],[0,1]],"attrs":[]}]}
with nc.dataset(Path("source.nc"),schema) as links:
 nc.slab(links[0],5,[0,0],[16,16],np.arange(256,dtype="<f4").reshape(16,16).tobytes())
Path("raw.bin").write_bytes(bytes(range(256))*3+b"AER-NC install smoke")
'''
    run("make-synthetic-inputs", [python, "-I", "-c", make_source], native_env)
    for label, prefix in (("wheel", [python, "-I", "-m", "aer_nc"]),
                          ("zipapp", [python, "-I", str(args.zipapp.resolve())])):
        run(label + "-compact-pack", [*prefix, "pack", "source.nc", label + ".aer", "--engine", "balanced", "--check", "export"], native_env)
        run(label + "-compact-unpack", [*prefix, "unpack", label + ".aer", label + "-export.nc"], native_env)
        run(label + "-compact-verify", [*prefix, "verify", label + ".aer", "--against", label + "-export.nc"], native_env)
        run(label + "-slice", [*prefix, "extract", label + ".aer", label + "-slice.npy", "--var", "x", "--slice", "3:7,5:13"], native_env)
    run("wheel-bytewise-pack", [python, "-I", "-m", "aer_nc", "pack", "raw.bin", "bytes.aer", "--mode", "bytewise"], base_env)
    run("wheel-bytewise-unpack", [python, "-I", "-m", "aer_nc", "unpack", "bytes.aer", "bytes-restored.bin"], base_env)
    validate = '''import hashlib,json
from pathlib import Path
import numpy as np
import xarray as xr
import aer_nc
from aer_nc import Reader
root=Path.cwd()
assert (root/"bytes-restored.bin").read_bytes()==(root/"raw.bin").read_bytes()
assert (root/"venv").resolve() in Path(aer_nc.__file__).resolve().parents
expected=np.arange(256,dtype="<f4").reshape(16,16)[3:7,5:13]
for label in ("wheel","zipapp"):
 assert np.load(root/(label+"-slice.npy"),allow_pickle=False).tobytes()==expected.tobytes()
 with Reader(root/(label+".aer")) as reader: reader.verify(root/(label+"-export.nc"))
 with xr.open_dataset(root/"source.nc",engine="netcdf4",mask_and_scale=False,decode_times=False) as a, xr.open_dataset(root/(label+".aer"),engine="aer",mask_and_scale=False,decode_times=False) as b:
  assert a.x[3:7,5:13].values.tobytes()==b.x[3:7,5:13].values.tobytes()
print(json.dumps({"wheel_and_zipapp_semantics":"PASS","loaded_from":str(Path(aer_nc.__file__).resolve())}))
'''
    run("validate-installation-semantics", [python, "-I", "-c", validate], native_env)
    run("portable-pack-without-native", [python, "-I", "-m", "aer_nc", "pack", "source.nc", "portable.aer", "--engine", "portable"], native_env | {"AER4_TILE_LIB": "", "AER3_TILE_LIB": ""})
    # Empty environment values are treated as absent by native discovery; use a
    # second explicit no-native environment for the expected fast-engine error.
    no_native = base_env.copy()
    no_native["AER_NETCDF_LIB"] = str(args.netcdf_lib.resolve())
    run("portable-verify-without-native", [python, "-I", "-m", "aer_nc", "verify", "portable.aer", "--against", "source.nc"], no_native)
    run("fast-without-native-fails", [python, "-I", "-m", "aer_nc", "pack", "source.nc", "must-not-exist.aer", "--engine", "fast"], no_native, expected=1)
    report = {"status": "PASS", "wheel_sha256": hashlib.sha256(args.wheel.read_bytes()).hexdigest(),
              "zipapp_sha256": hashlib.sha256(args.zipapp.read_bytes()).hexdigest(),
              "commands": records, "scope": "fresh external venv, Wheel and zipapp, Compact/Bytewise/export/slice/xarray and no-native fallback"}
    (out / "install-smoke.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    fallback = {"status": "PASS", "commands": [row for row in records if "without-native" in row["label"]],
                "scope": "installed portable workflow and expected fast-engine failure without a native library",
                "full_log": "install-smoke.log"}
    (out / "portable-fallback.json").write_text(json.dumps(fallback, indent=2) + "\n", encoding="utf-8")
    (out / "portable-fallback.log").write_text(log_path.read_text(encoding="utf-8"), encoding="utf-8")
    print(json.dumps({"status": "PASS", "commands": len(records), "report": str(out / "install-smoke.json")}))


if __name__ == "__main__":
    main()

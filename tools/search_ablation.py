"""Fresh-process fast/balanced extra-search ablation with resumable raw evidence."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

PROTOCOL = "aer-search-ablation-v1"
POLICIES = ("off", "on", "gated")
ENGINES = ("fast", "balanced")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def implementation(root: Path):
    h = hashlib.sha256()
    for path in sorted((root / "aer_nc").rglob("*")):
        if path.is_file() and path.suffix in (".py", ".c", ".h"):
            h.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()


def worker(root: Path, library: Path, source: Path, dest: Path, engine: str, policy: str):
    sys.path.insert(0, str(root))
    import numpy as np
    import aer_nc
    from aer_nc import codec, Reader, pack
    if Path(aer_nc.__file__).resolve() != (root / "aer_nc/__init__.py").resolve():
        raise RuntimeError("wrong package root")
    if Path(codec.lib._name).resolve() != library:
        raise RuntimeError("wrong native library")
    if codec._SEARCH_MODE != policy or codec._SEARCH_STATS_PATH:
        raise RuntimeError("search policy or timing instrumentation mismatch")
    sample = np.arange(1024, dtype="u4").reshape(32, 32)
    if not np.array_equal(sample, codec.decode(codec.encode(sample, engine), sample.shape).view("u4")):
        raise RuntimeError("warmup mismatch")
    started, cpu = time.perf_counter(), time.process_time()
    pack(source, dest, mode="compact", engine=engine, tile=128, refs="auto")
    pack_seconds, cpu_seconds = time.perf_counter() - started, time.process_time() - cpu
    started = time.perf_counter()
    with Reader(dest) as reader:
        reader.verify(source)
    verify_seconds = time.perf_counter() - started
    print(canonical({"status": "ok", "source_sha256": sha(source), "archive_bytes": dest.stat().st_size,
                     "archive_sha256": sha(dest), "pack_seconds": pack_seconds, "cpu_seconds": cpu_seconds,
                     "verify_seconds": verify_seconds, "native_library_path": str(Path(codec.lib._name).resolve()),
                     "native_library_sha256": sha(Path(codec.lib._name).resolve()),
                     "implementation_sha256": implementation(root), "actual_policy": codec._SEARCH_MODE,
                     "bitwise_verification": True}))


def selected_inputs(workspace: Path):
    manifest = json.loads((workspace / "stage.json").read_text(encoding="utf-8"))["samples"]
    paths = {name: workspace / "inputs" / name for digest, name in manifest.items() if not name.lower().endswith(".grib")}
    goes = sorted(name for name in paths if name.startswith("OR_ABI"))
    names = ["ERA5 hourly data on pressure levels from 1940 to present.nc", "wrflowinp_d03", goes[0],
             "data_stream-oper_stepType-instant.nc", "data_stream-oper_stepType-accum.nc", goes[1]]
    return [(name, paths[name], "tuning" if i < 3 else "holdout") for i, name in enumerate(names)]


def main():
    if sys.argv[1:2] == ["--worker"]:
        worker(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve(), Path(sys.argv[4]),
               Path(sys.argv[5]), sys.argv[6], sys.argv[7])
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--lib", type=Path, required=True)
    parser.add_argument("--netcdf-lib", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.repeat < 1 or (not args.smoke and args.repeat < 3):
        raise SystemExit("formal ablation needs at least three repeats")
    root, library = args.root.resolve(), args.lib.resolve()
    inputs = selected_inputs(args.workspace.resolve())
    if args.smoke:
        inputs = [inputs[2]]
    environment = {"protocol": PROTOCOL, "implementation_sha256": implementation(root),
                   "native_library_sha256": sha(library), "netcdf_library_sha256": sha(args.netcdf_lib),
                   "python": sys.version.split()[0], "repeat": args.repeat, "smoke": args.smoke,
                   "inputs": [{"name": name, "sha256": sha(path), "role": role} for name, path, role in inputs],
                   "threads": 1, "statistics_instrumentation": False}
    env_id = hashlib.sha256(canonical(environment).encode()).hexdigest()
    environment["environment_id"] = env_id
    out = args.out.resolve()
    if out.exists() and not args.resume:
        raise SystemExit("output exists; use --resume only with identical inputs and implementation")
    if args.resume and (out / "environment.json").exists():
        if json.loads((out / "environment.json").read_text(encoding="utf-8")) != environment:
            raise SystemExit("resume environment differs")
    out.mkdir(parents=True, exist_ok=True)
    (out / "logs").mkdir(exist_ok=True)
    (out / "environment.json").write_text(json.dumps(environment, indent=2) + "\n", encoding="utf-8")
    raw_path = out / "runs.jsonl"
    records = []
    if raw_path.exists():
        records = [json.loads(line) for line in raw_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    complete = {row["run_id"] for row in records if row.get("status") == "ok"}
    jobs = []
    for dataset_index, (name, source, role) in enumerate(inputs):
        for rep in range(args.repeat):
            for engine in ENGINES:
                for policy in POLICIES:
                    run_id = hashlib.sha256(canonical([env_id, name, engine, policy, rep]).encode()).hexdigest()
                    jobs.append((dataset_index, name, source, role, rep, engine, policy, run_id))
    for dataset_index, name, source, role, rep, engine, policy, run_id in jobs:
        if run_id in complete:
            print("resume skip", name, engine, policy, rep, flush=True)
            continue
        attempt = sum(row.get("run_id") == run_id for row in records) + 1
        env = os.environ.copy()
        for key in ("AER3_TILE_LIB", "AER4_TILE_LIB", "AER_SEARCH_STATS", "PYTHONPATH", "PYTHONHOME"):
            env.pop(key, None)
        env.update(AER4_TILE_LIB=str(library), AER_NETCDF_LIB=str(args.netcdf_lib), AER_EXTRA_SEARCH=policy,
                   OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1")
        with tempfile.TemporaryDirectory(dir=out) as temporary:
            command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--worker", str(root),
                       str(library), str(source), str(Path(temporary) / "archive.aer"), engine, policy]
            result = subprocess.run(command, cwd=temporary, env=env, capture_output=True, text=True, errors="replace")
        (out / "logs" / f"{run_id}.attempt{attempt}.stdout").write_text(result.stdout, encoding="utf-8")
        (out / "logs" / f"{run_id}.attempt{attempt}.stderr").write_text(result.stderr, encoding="utf-8")
        try:
            row = json.loads(result.stdout.strip().splitlines()[-1])
        except Exception:
            row = {"status": "error", "error": f"worker exit {result.returncode}; invalid JSON"}
        row.update(run_id=run_id, environment_id=env_id, dataset=name, dataset_role=role, engine=engine,
                   search_policy=policy, repeat=rep, attempt=attempt, smoke=args.smoke)
        if result.returncode and row.get("status") == "ok":
            row.update(status="error", error=f"worker exit {result.returncode}")
        records.append(row)
        with raw_path.open("a", encoding="utf-8") as stream:
            stream.write(canonical(row) + "\n")
        print(name, role, engine, policy, rep, row.get("status"), row.get("pack_seconds"), row.get("archive_bytes"), flush=True)
        if row["status"] != "ok":
            raise RuntimeError(row.get("error") or f"ablation worker failed: {name}")
    latest = {row["run_id"]: row for row in records}
    expected = [job[-1] for job in jobs]
    if any(latest.get(run_id, {}).get("status") != "ok" for run_id in expected):
        raise SystemExit("ablation is incomplete")
    summary_rows = []
    for name, source, role in inputs:
        for engine in ENGINES:
            item = {"dataset": name, "dataset_role": role, "engine": engine}
            for policy in POLICIES:
                group = [latest[job[-1]] for job in jobs if job[1] == name and job[5] == engine and job[6] == policy]
                if len({row["archive_bytes"] for row in group}) != 1 or len({row["archive_sha256"] for row in group}) != 1:
                    raise RuntimeError("non-deterministic ablation archive")
                item[policy + "_seconds"] = statistics.median(row["pack_seconds"] for row in group)
                item[policy + "_cpu_seconds"] = statistics.median(row["cpu_seconds"] for row in group)
                item[policy + "_verify_seconds"] = statistics.median(row["verify_seconds"] for row in group)
                item[policy + "_bytes"] = group[0]["archive_bytes"]
                item[policy + "_min_seconds"] = min(row["pack_seconds"] for row in group)
                item[policy + "_max_seconds"] = max(row["pack_seconds"] for row in group)
            summary_rows.append(item)
    with (out / "by_file.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(summary_rows[0]))
        writer.writeheader()
        writer.writerows(summary_rows)
    totals = []
    for role in ("all", "tuning", "holdout"):
        for engine in ENGINES:
            group = [row for row in summary_rows if row["engine"] == engine and (role == "all" or row["dataset_role"] == role)]
            if not group:
                continue
            item = {"scope": role, "engine": engine, "datasets": len(group)}
            for metric in ("seconds", "cpu_seconds", "verify_seconds", "bytes"):
                for policy in POLICIES:
                    item[policy + "_" + metric] = sum(row[policy + "_" + metric] for row in group)
            item["gated_vs_on_time_pct"] = 100 * (item["gated_seconds"] / item["on_seconds"] - 1)
            item["gated_vs_off_time_pct"] = 100 * (item["gated_seconds"] / item["off_seconds"] - 1)
            item["on_vs_off_size_savings_bytes"] = item["off_bytes"] - item["on_bytes"]
            item["gated_size_savings_retention_pct"] = (100 * (item["off_bytes"] - item["gated_bytes"]) /
                                                         (item["off_bytes"] - item["on_bytes"])) if item["off_bytes"] != item["on_bytes"] else None
            totals.append(item)
    report = {"status": "PASS", "protocol": PROTOCOL, "runs_including_attempts": len(records),
              "expected_successful_runs": len(jobs), "repeat": args.repeat, "smoke": args.smoke,
              "totals": totals}
    (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()

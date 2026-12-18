"""Fail-closed validation of the complete AER-NC benchmark evidence matrix.

Passing this gate certifies only the declared benchmark protocol. It does not
certify independent decoding, security, reproducible builds, or release stability.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path, PureWindowsPath

PROTOCOL = "aer-nc-local-benchmark-v3"
HEX64 = re.compile(r"[0-9a-f]{64}")
AER_ENGINES = ("aer", "fast", "balanced", "stream")
ZARR_METHODS = ("Zarr-Zstd", "Zarr-Blosc-LZ4", "Zarr-Bitshuffle-Zstd")
TIME_NAMES = {"time", "valid_time", "t", "datetime"}
LEVEL_NAMES = {"pressure_level", "level", "lev", "plev", "isobaricinhpa", "height", "depth", "altitude"}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def truth(value) -> bool:
    return value in ("True", "true", "1", "yes")


def finite(row, key, errors, *, positive=False, nonnegative=False, integer=False):
    value = row.get(key, "")
    try:
        number = int(value) if integer else float(value)
        if not math.isfinite(number):
            raise ValueError
        if positive and not number > 0:
            raise ValueError
        if nonnegative and not number >= 0:
            raise ValueError
        return number
    except (TypeError, ValueError, OverflowError):
        errors.append(f"{row.get('run_id', '?')}: invalid numeric {key}={value!r}")
        return None


def percentile(values, q):
    values = sorted(float(value) for value in values)
    if not values:
        return None
    position = (len(values) - 1) * q / 100
    low = math.floor(position)
    high = math.ceil(position)
    return values[low] + (values[high] - values[low]) * (position - low)


def expected_configs(time_chunks, engines=AER_ENGINES, include_v4=True):
    if not engines or any(engine not in AER_ENGINES for engine in engines):
        raise ValueError("invalid AER engine selection")
    configs = set()
    for engine in engines:
        configs.add(("AER-" + engine, 1, "n/a", "auto"))
        configs.add(("AER-" + engine + "-nrefs", 1, "n/a", "none"))
    if include_v4:
        for engine in ("aer", "fast"):
            configs.add(("AER4-" + engine, 1, "n/a", "auto"))
    for method in ZARR_METHODS:
        for time_chunk in time_chunks:
            for fill in ("normal", "strict"):
                configs.add((method, time_chunk, fill, ""))
    return configs


def file_digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--datasets", nargs="+", required=True)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--time-chunks", nargs="+", type=int, default=[1, 4, 16])
    parser.add_argument("--engines", nargs="+", default=list(AER_ENGINES))
    parser.add_argument("--v4", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--tile", type=int, default=128)
    parser.add_argument("--environment", type=Path)
    parser.add_argument("--dataset-manifest", type=Path)
    parser.add_argument("--query-manifest", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.results.resolve().parent
    environment_path = args.environment or root / "environment.json"
    dataset_manifest_path = args.dataset_manifest or root / "dataset-manifest.json"
    query_manifest_path = args.query_manifest or root / "query-manifest.json"
    errors: list[str] = []
    warnings: list[str] = []
    try:
        with args.results.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
    except Exception as exc:
        raise SystemExit(f"Cannot read results: {exc}")
    if not rows:
        raise SystemExit("No benchmark rows")
    try:
        environment = json.loads(environment_path.read_text(encoding="utf-8"))
        dataset_manifest = json.loads(dataset_manifest_path.read_text(encoding="utf-8"))["datasets"]
        query_manifest = json.loads(query_manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"Cannot read protocol manifests: {exc}")
    if environment.get("protocol_version") != PROTOCOL:
        errors.append("environment protocol mismatch")
    env_id = environment.get("environment_id", "")
    unsigned_env = {key: value for key, value in environment.items() if key != "environment_id"}
    if digest(unsigned_env) != env_id:
        errors.append("environment_id does not match environment.json")
    for key, expected in (("repeat", args.repeat), ("time_chunks", args.time_chunks),
                          ("engines", args.engines), ("v4_enabled", args.v4), ("tile", args.tile)):
        if environment.get(key) != expected:
            errors.append(f"environment {key} mismatch")
    if environment.get("thread_count") != 1 or environment.get("blosc_threads") != 1 or environment.get("zarr_workers") != 1:
        errors.append("single-thread protocol not recorded")
    if not environment.get("native_library_used"):
        errors.append("native AER library was not used")
    if environment.get("aer_extra_search") != "gated":
        errors.append("formal matrix is not using the declared gated encoder policy")
    if not HEX64.fullmatch(environment.get("benchmark_tool_sha256", "")):
        errors.append("benchmark tool identity is missing")
    for key in ("candidate_library", "netcdf_library"):
        if not HEX64.fullmatch((environment.get(key) or {}).get("sha256", "")):
            errors.append(f"environment {key} digest missing")
    if args.v4 and not HEX64.fullmatch((environment.get("v4_library") or {}).get("sha256", "")):
        errors.append("environment v4_library digest missing")
    if environment.get("cpu_frequency_control") != "controlled":
        warnings.append("CPU frequency was not controlled; compare results only within this environment")
    if environment.get("system_load_control") != "controlled":
        warnings.append("System background load was not controlled")
    if "not cold-disk" not in environment.get("os_cache", ""):
        errors.append("cache protocol must not mislabel process-first access as cold-disk")

    by_dataset: dict[str, list[dict]] = defaultdict(list)
    run_ids = set()
    for row in rows:
        by_dataset[row.get("dataset", "")].append(row)
        run_id = row.get("run_id", "")
        if run_id in run_ids:
            errors.append(f"duplicate run_id {run_id}")
        run_ids.add(run_id)
        if row.get("status") in ("unsupported", "error"):
            errors.append(f"{row.get('dataset')}: {row.get('status')}: {row.get('error')}")

    selected = set()
    source_paths = {}
    for item in args.datasets:
        name = Path(item).name
        match = item if item in by_dataset else name if name in by_dataset else None
        if match is None:
            # Derived datasets are named after their original input.
            matches = [entry.get("dataset") for entry in dataset_manifest
                       if entry.get("source_name") == name or entry.get("original_source_name") == name]
            match = matches[0] if len(matches) == 1 else None
        if match is None:
            errors.append(f"missing dataset {item}")
            continue
        selected.add(match)
        if Path(item).is_file():
            source_paths[match] = Path(item)
    manifest_by_name = {entry.get("dataset"): entry for entry in dataset_manifest}
    included = {name for name, entry in manifest_by_name.items() if entry.get("inclusion") != "unsupported"}
    if selected != included:
        errors.append(f"dataset selection differs from manifest: selected={sorted(selected)}, included={sorted(included)}")
    for name, entry in manifest_by_name.items():
        if entry.get("inclusion") == "unsupported":
            errors.append(f"{name}: unsupported input: {entry.get('exclusion_reason')}")

    for dataset in sorted(selected):
        group = by_dataset[dataset]
        entry = manifest_by_name.get(dataset, {})
        source_hashes = {row.get("source_sha256") for row in group}
        if len(source_hashes) != 1 or not HEX64.fullmatch(next(iter(source_hashes), "")):
            errors.append(f"{dataset}: missing or inconsistent source digest")
        if entry.get("source_sha256") not in source_hashes:
            errors.append(f"{dataset}: manifest source digest mismatch")
        original_sha = entry.get("original_source_sha256", "")
        if not HEX64.fullmatch(original_sha):
            errors.append(f"{dataset}: original source digest missing")
        if dataset in source_paths:
            path = source_paths[dataset]
            sha = file_digest(path)
            if sha not in source_hashes | {original_sha}:
                errors.append(f"{dataset}: current input digest differs from results and original")
            if sha in source_hashes and path.stat().st_size != int(entry.get("source_bytes", -1)):
                errors.append(f"{dataset}: current derived input size differs from manifest")
        bytewise = entry.get("inclusion", "").startswith("Bytewise") or group[0].get("family") == "bytewise"
        expected_role = "bytewise_original" if bytewise else "fixed_width_subset" if original_sha != entry.get("source_sha256") else "complete_dataset"
        scope_sha = digest({"source_sha256": entry.get("source_sha256"), "original_source_sha256": original_sha,
                            "variables": entry.get("variables", []), "omitted_variables": entry.get("omitted_variables", []),
                            "role": expected_role})
        if entry.get("variable_scope_sha256") != scope_sha:
            errors.append(f"{dataset}: variable scope digest mismatch")
        manifest_entry = query_manifest.get(dataset, {})
        declared_queries = manifest_entry.get("queries", [])
        query_sha = digest(declared_queries)
        if entry.get("query_manifest_sha256") != query_sha or manifest_entry.get("query_manifest_sha256") != query_sha:
            errors.append(f"{dataset}: query manifest digest mismatch")
        if manifest_entry.get("variable_scope_sha256") != scope_sha:
            errors.append(f"{dataset}: query manifest variable scope mismatch")
        required = {("AER-bytewise", 1, "n/a", "none")} if bytewise else expected_configs(args.time_chunks, args.engines, args.v4)
        for method, time_chunk, fill, refs in sorted(required):
            matches = [row for row in group if row.get("method") == method and row.get("time_chunk") == str(time_chunk)
                       and row.get("fill_policy") == fill and row.get("refs", "") == refs]
            if len(matches) != args.repeat:
                errors.append(f"{dataset}: {method}/{time_chunk}/{fill}/{refs}: expected {args.repeat} rows, got {len(matches)}")
                continue
            if {row.get("repeat") for row in matches} != {str(i) for i in range(args.repeat)}:
                errors.append(f"{dataset}: {method}/{time_chunk}/{fill}: repeat identifiers invalid")
            if len({row.get("config_sha256") for row in matches}) != 1:
                errors.append(f"{dataset}: {method}/{time_chunk}/{fill}: inconsistent configuration digest")
            if len({row.get("archive_bytes") for row in matches}) != 1:
                errors.append(f"{dataset}: {method}/{time_chunk}/{fill}: non-deterministic archive size")
            if len({row.get("actual_chunk_shapes") for row in matches}) != 1:
                errors.append(f"{dataset}: {method}/{time_chunk}/{fill}: non-deterministic chunk layout")
        for row in group:
            label = f"{dataset}:{row.get('method')}:{row.get('repeat')}"
            if row.get("protocol_version") != PROTOCOL:
                errors.append(label + ": protocol mismatch")
            if row.get("environment_id") != env_id:
                errors.append(label + ": environment mismatch")
            for key in ("run_id", "config_sha256", "environment_id", "source_sha256", "original_source_sha256",
                        "variable_scope_sha256", "query_manifest_sha256", "implementation_sha256"):
                if not HEX64.fullmatch(row.get(key, "")):
                    errors.append(f"{label}: invalid {key}")
            if row.get("source_sha256") != entry.get("source_sha256") or row.get("original_source_sha256") != original_sha:
                errors.append(label + ": source scope mismatch")
            if row.get("dataset_role") != expected_role or row.get("variable_scope_sha256") != scope_sha:
                errors.append(label + ": dataset role or variable scope mismatch")
            if row.get("query_manifest_sha256") != query_sha:
                errors.append(label + ": query identity mismatch")
            identity = {
                "method": row.get("method"), "family": row.get("family"), "engine": row.get("engine", ""),
                "refs": row.get("refs", ""), "codec": row.get("codec", ""),
                "fill_policy": row.get("fill_policy"), "time_chunk": int(row.get("time_chunk", 0)),
                "tile": int(row.get("tile", 0)),
            }
            config_sha = digest(identity)
            if row.get("config_sha256") != config_sha:
                errors.append(label + ": exact configuration digest mismatch")
            expected_run = digest([PROTOCOL, dataset, row.get("source_sha256"), config_sha,
                                   int(row.get("repeat", -1)), env_id, row.get("variable_scope_sha256"), row.get("query_manifest_sha256")])
            if row.get("run_id") != expected_run:
                errors.append(label + ": run identity mismatch")
            attempt = finite(row, "attempt", errors, positive=True, integer=True)
            if attempt != 1 and not row.get("retry_of"):
                errors.append(label + ": retry lacks predecessor identity")
            if row.get("status") != "ok" or row.get("error"):
                errors.append(label + ": run did not pass")
            if not truth(row.get("metadata_verification")) or not truth(row.get("bitwise_verification")):
                errors.append(label + ": metadata or bitwise verification failed")
            if row.get("thread_count") != "1":
                errors.append(label + ": thread count is not one")
            family = row.get("family")
            expected_implementation = environment.get("v4_implementation_sha256") if family == "aer4" else environment.get("candidate_implementation_sha256")
            if family in ("aer4", "aer5"):
                expected_library = environment.get("v4_library" if family == "aer4" else "candidate_library") or {}
                if row.get("native_library_sha256") != expected_library.get("sha256"):
                    errors.append(label + ": wrong native library digest")
                # Evidence can be recorded on Windows and verified on POSIX, or vice versa.
                recorded = row.get("native_library_path", "")
                if PureWindowsPath(recorded).name != expected_library.get("name"):
                    errors.append(label + ": wrong native library name")
                if not truth(row.get("pack_includes_verification")):
                    errors.append(label + ": AER pack timing scope mislabeled")
            elif family == "zarr":
                if truth(row.get("pack_includes_verification")):
                    errors.append(label + ": Zarr pack timing scope mislabeled")
                if "custom" not in row.get("metadata_mapping", ""):
                    errors.append(label + ": Zarr custom metadata mapping not disclosed")
            elif family == "bytewise" and not truth(row.get("pack_includes_verification")):
                errors.append(label + ": AER pack timing scope mislabeled")
            if family in ("aer4", "aer5", "zarr", "bytewise") and row.get("implementation_sha256") != expected_implementation:
                errors.append(label + ": implementation identity mismatch")
            for key in ("source_bytes", "archive_bytes", "disk_bytes", "object_count", "peak_rss_bytes"):
                finite(row, key, errors, positive=True, integer=True)
            logical = finite(row, "logical_bytes", errors, nonnegative=True, integer=True)
            if logical is not None and logical != int(entry.get("logical_bytes", -1)):
                errors.append(label + ": logical bytes differ from the shared dataset scope")
            try:
                if int(row.get("disk_bytes", 0)) < int(row.get("archive_bytes", 0)):
                    errors.append(label + ": allocated bytes are smaller than file bytes")
            except ValueError:
                pass
            expected_allocation = "Windows FileStandardInfo.AllocationSize per file" if environment.get("platform", "").startswith("Windows") else "st_blocks * 512 per file"
            if row.get("disk_allocation_method") != expected_allocation:
                errors.append(label + ": physical allocation method mismatch")
            for key in ("pack_seconds", "decode_seconds", "verify_seconds", "end_to_end_seconds"):
                finite(row, key, errors, positive=True)
            for key in ("open_first_seconds", "open_repeat_seconds"):
                if not bytewise or key == "open_first_seconds":
                    finite(row, key, errors, nonnegative=True)
            for key in ("pack_mib_s", "decode_mib_s", "end_to_end_mib_s"):
                finite(row, key, errors, positive=True)
            depth = finite(row, "reference_depth_max", errors, nonnegative=True, integer=True)
            if depth is not None and depth > 7:
                errors.append(label + ": reference depth exceeds seven")
            try:
                shapes = json.loads(row.get("actual_chunk_shapes", ""))
                if not isinstance(shapes, dict) or not shapes:
                    raise ValueError
            except Exception:
                errors.append(label + ": invalid actual chunk shape JSON")
            queries = finite(row, "queries", errors, nonnegative=True, integer=True)
            executions = finite(row, "query_executions", errors, nonnegative=True, integer=True)
            if queries is not None and executions != 2 * queries:
                errors.append(label + ": query execution count mismatch")
            if bytewise:
                if queries != 0:
                    errors.append(label + ": Bytewise must not claim array queries")
                continue
            if not queries or queries < 4 or queries != len(declared_queries):
                errors.append(label + ": insufficient or inconsistent logical query coverage")
            declared = {q["query_id"]: q for q in declared_queries}
            kinds = {q["kind"] for q in declared_queries}
            required_kinds = {"single_point", "window_32", "window_128", "cross_block_window", "full_variable"}
            variables = {v["name"]: v for v in entry.get("variables", [])}
            dimensions = {name.lower() for v in variables.values() for name in v.get("dimensions", [])}
            if dimensions & TIME_NAMES:
                required_kinds |= {"single_time_slice", "continuous_time_range"}
            if dimensions & LEVEL_NAMES:
                required_kinds.add("vertical_profile")
            if not required_kinds <= kinds:
                errors.append(label + f": missing query kinds {sorted(required_kinds - kinds)}")
            for query in declared_queries:
                variable = variables.get(query.get("variable"))
                if variable is None or query.get("start") is None or query.get("shape") is None:
                    errors.append(label + ": query lacks variable coordinates")
                    continue
                if not HEX64.fullmatch(query.get("expected_sha256", "")):
                    errors.append(label + ": query expected digest missing")
                try:
                    start = [int(value) for value in query["start"]]
                    shape = [int(value) for value in query["shape"]]
                    if (len(start) != len(variable["shape"]) or len(shape) != len(variable["shape"])
                            or any(a < 0 or n < 1 or a + n > limit
                                   for a, n, limit in zip(start, shape, variable["shape"]))):
                        raise ValueError("query coordinates exceed the source variable")
                    boundary = int(query.get("reference_boundary", 128))
                    actual_crossing = any(start[axis] // boundary != (start[axis] + shape[axis] - 1) // boundary
                                          for axis in (-2, -1))
                    if bool(query.get("actually_crosses_tile_boundary")) != actual_crossing:
                        raise ValueError("cross-block declaration differs from coordinates")
                    if query["kind"] in ("window_32", "window_128"):
                        limit = 32 if query["kind"] == "window_32" else 128
                        clipped = any(n < limit for n in shape[-2:])
                        if bool(query.get("edge_clipped")) != clipped:
                            raise ValueError("edge-clipping declaration differs from coordinates")
                except Exception as exc:
                    errors.append(label + f": invalid logical query coordinates: {exc}")
                if query["kind"] == "single_point" and any(n != 1 for n in query["shape"]):
                    errors.append(label + ": single_point is not one logical element")
                if query["kind"] in ("window_32", "window_128"):
                    limit = 32 if query["kind"] == "window_32" else 128
                    if any(n > limit for n in query["shape"][-2:]):
                        errors.append(label + f": {query['kind']} exceeds its fixed logical window")
                if query["kind"] == "full_variable" and query["shape"] != variable["shape"]:
                    errors.append(label + ": full_variable does not cover its variable")
            log_path = root / row.get("query_log", "")
            try:
                log_path.resolve().relative_to(root)
                with log_path.open(encoding="utf-8") as stream:
                    logs = [json.loads(line) for line in stream if line.strip()]
                if len(logs) != 2 * len(declared) or {(r["query_id"], r["phase"]) for r in logs} != {
                    (qid, phase) for qid in declared for phase in ("first_access", "repeat_access")
                }:
                    raise ValueError("query identifiers or phases differ from manifest")
                for record in logs:
                    query = declared[record["query_id"]]
                    if "crosses_spatial_chunk" in record:
                        crosses = any(i // args.tile != (i + n - 1) // args.tile
                                      for i, n in zip(query["start"][-2:], query["shape"][-2:]))
                        if record["crosses_spatial_chunk"] is not crosses:
                            raise ValueError("spatial boundary flag differs from actual tile")
                    if record.get("variable") != query["variable"] or record.get("start") != query["start"] or record.get("shape") != query["shape"]:
                        raise ValueError("query coordinates differ from manifest")
                    if record.get("returned_shape") != query["shape"] or record.get("returned_sha256") != query["expected_sha256"]:
                        raise ValueError("returned array shape or bits differ from source")
                    if not math.isfinite(float(record["latency_ms"])) or float(record["latency_ms"]) < 0:
                        raise ValueError("invalid query latency")
                    if family in ("aer4", "aer5"):
                        if int(record.get("actual_blocks_read", 0)) < 1 or float(record.get("read_amplification", 0)) <= 0:
                            raise ValueError("AER physical query accounting missing")
                    elif record.get("actual_blocks_read") is not None or record.get("read_amplification") is not None:
                        raise ValueError("unmeasured Zarr I/O was presented as measured")
                for phase, prefix in (("first_access", "first_read"), ("repeat_access", "warm_read")):
                    values = [float(record["latency_ms"]) for record in logs if record["phase"] == phase]
                    for name, q in (("p50", 50), ("p95", 95), ("p99", 99)):
                        expected = percentile(values, q)
                        actual = float(row.get(f"{prefix}_{name}_ms", "nan"))
                        if not math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-12):
                            raise ValueError(f"{prefix}_{name}_ms was not computed from {phase} logs")
            except Exception as exc:
                errors.append(label + f": invalid query log: {exc}")
            if family in ("aer5", "aer4"):
                finite(row, "read_amplification_median", errors, positive=True)
    report = {
        "status": "PASS" if not errors else "FAIL", "protocol": PROTOCOL,
        "rows": len(rows), "datasets": sorted(selected), "repeat": args.repeat,
        "time_chunks": args.time_chunks, "engines": args.engines, "v4_enabled": args.v4,
        "tile": args.tile, "errors": errors, "warnings": warnings,
        "scope": "benchmark evidence only; not independent decoding, security, or stable-release certification",
    }
    if args.output:
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for warning in warnings:
        print("WARNING:", warning)
    if errors:
        print("\n".join(errors))
        print(f"Benchmark gate FAIL: {len(errors)} error(s)")
        sys.exit(1)
    print(f"Benchmark gate PASS: {len(rows)} rows, {len(selected)} dataset(s). This does not certify release stability.")


if __name__ == "__main__":
    main()

"""Independent WRF latency study with hundreds of distinct logical coordinates.

This driver reuses the frozen v3 storage workers but replaces only the query
manifest. It packs and measures in fresh worker processes, separates process-first
from repeat access, and never calls these measurements cold-disk reads.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

try:
    from tools import zarr_compare as zc
except ImportError:  # Direct execution: python tools/latency_focus.py
    import zarr_compare as zc


def make_wrf_queries(schema, links, nc, tile, seed):
    """Return deterministic, unique SST windows and auxiliary-field points."""
    if tile != 128 or seed != 42:
        raise ValueError("the focused WRF protocol is fixed at tile=128 and seed=42")
    rng = np.random.default_rng(seed)
    by_name = {nc.fullname(schema, v): (i, v) for i, v in enumerate(schema["vars"])}
    queries = []
    seen = set()

    def add(kind, name, start, shape, crosses=False, clipped=False):
        vi, v = by_name[name]
        key = (name, tuple(start), tuple(shape))
        if key in seen:
            return False
        if (len(start) != len(v["shape"]) or len(shape) != len(v["shape"])
                or any(a < 0 or n < 1 or a + n > limit
                       for a, n, limit in zip(start, shape, v["shape"]))):
            raise ValueError(f"focused query outside variable bounds: {name} {start} {shape}")
        actual_crossing = zc.crosses_reference_boundary(start, shape)
        if crosses and not actual_crossing:
            raise ValueError(f"focused query does not cross a tile boundary: {name} {start} {shape}")
        seen.add(key)
        raw = nc.slab(links[vi], v["type"], start, shape)
        queries.append({
            "query_id": zc.digest_bytes([kind, name, start, shape])[:20],
            "kind": kind, "variable_index": vi, "variable": name,
            "start": list(start), "shape": list(shape), "logical_bytes": len(raw),
            "expected_sha256": hashlib.sha256(raw).hexdigest(),
            "actually_crosses_tile_boundary": actual_crossing, "edge_clipped": bool(clipped),
            "reference_boundary": 128,
        })
        return True

    def unique_random(kind, name, count, shape_for, cross=False):
        _, v = by_name[name]
        initial_shape = shape_for(0)[1]
        maximum = np.prod([max(1, n - s + 1) for n, s in zip(v["shape"], initial_shape)])
        if maximum < count:
            raise ValueError(f"insufficient unique coordinates for {kind}: {maximum}")
        while sum(q["kind"] == kind and q["variable"] == name for q in queries) < count:
            _, shape = shape_for(0)
            start = [int(rng.integers(n - s + 1)) for n, s in zip(v["shape"], shape)]
            add(kind, name, start, shape, cross)

    # Random leading coordinates and spatial windows. All repeated measurements
    # of a coordinate remain explicitly attributed to the same query_id.
    unique_random("single_point", "/SST", 256, lambda _: (0, [1, 1, 1]))
    unique_random("window_32", "/SST", 256, lambda _: (0, [1, 32, 32]))
    unique_random("window_128", "/SST", 256, lambda _: (0, [1, 128, 128]))
    unique_random("full_plane", "/SST", 157, lambda _: (0, [1, 231, 321]))
    unique_random("continuous_time_range", "/SST", 256, lambda _: (0, [4, 128, 128]))
    # 157 times × three distinct y windows × two x boundaries = 942 unique,
    # in-range windows. Every window crosses a real 128-cell tile boundary.
    _, sst = by_name["/SST"]
    for t, yi, xi in np.ndindex(sst["shape"][0], 3, 2):
        y = (96, 112, 120)[int(yi)]
        x = (112, 240)[int(xi)]
        if x + 32 > sst["shape"][-1]:
            raise ValueError("cross-block window exceeds the SST grid")
        add("cross_block_window", "/SST", [int(t), y, x], [1, 32, 32], True)
    if sum(q["kind"] == "cross_block_window" for q in queries) != sst["shape"][0] * 6:
        raise ValueError("focused protocol did not construct 942 unique cross-block windows")
    for name in ("/UOCE", "/VOCE", "/SEAICE"):
        unique_random("auxiliary_point", name, 256, lambda _: (0, [1, 1, 1]))
    add("full_variable", "/SST", [0, 0, 0], list(sst["shape"]))
    return queries


def summarize(out: Path):
    rows = []
    with (out / "results.csv").open(newline="", encoding="utf-8") as stream:
        import csv
        rows = list(csv.DictReader(stream))
    query_rows = []
    for row in rows:
        if row["status"] != "ok":
            raise RuntimeError(f"focused worker failed: {row['run_id']} {row['error']}")
        with (out / row["query_log"]).open(encoding="utf-8") as stream:
            for line in stream:
                item = json.loads(line)
                item.update(run_id=row["run_id"], method=row["method"], refs=row["refs"],
                            fill_policy=row["fill_policy"], time_chunk=int(row["time_chunk"]),
                            unique_coordinate_key=json.dumps([item["variable"], item["start"], item["shape"]]))
                query_rows.append(item)
    groups = {}
    for item in query_rows:
        key = tuple(item[k] for k in ("method", "refs", "fill_policy", "time_chunk", "variable", "kind", "phase"))
        groups.setdefault(key, []).append(item)
    summaries = []
    for key, items in sorted(groups.items()):
        latencies = [item["latency_ms"] for item in items]
        unique = {item["unique_coordinate_key"] for item in items}
        summaries.append(dict(zip(("method", "refs", "fill_policy", "time_chunk", "variable", "kind", "phase"), key)) | {
            "executions": len(items), "unique_coordinates": len(unique),
            "p50_ms": zc.percentile(latencies, 50), "p95_ms": zc.percentile(latencies, 95),
            "p99_ms": zc.percentile(latencies, 99), "percentile_method": "numpy.percentile linear",
            "high_quantile_stable": len(unique) >= 100,
            "all_return_digests_verified_by_worker": True,
            "actual_blocks_read_min": min((x["actual_blocks_read"] for x in items if x["actual_blocks_read"] is not None), default=None),
            "actual_blocks_read_max": max((x["actual_blocks_read"] for x in items if x["actual_blocks_read"] is not None), default=None),
            "reference_depth_max": max(x["reference_depth"] for x in items),
            "read_amplification_median": zc.percentile([x["read_amplification"] for x in items if x["read_amplification"] is not None], 50),
        })
    manifest = json.loads((out / "query-manifest.json").read_text(encoding="utf-8"))
    queries = next(iter(manifest.values()))["queries"]
    if len(rows) != 8 or len(queries) != 2892:
        raise RuntimeError(f"focused protocol shape differs: {len(rows)} configurations, {len(queries)} queries")
    if len({query["query_id"] for query in queries}) != len(queries):
        raise RuntimeError("focused query identifiers are not unique")
    cross = [query for query in queries if query["kind"] == "cross_block_window"]
    if len(cross) != 942 or not all(query["actually_crosses_tile_boundary"] for query in cross):
        raise RuntimeError("focused protocol requires 942 verified cross-block coordinates")
    kinds = {}
    for query in queries:
        key = (query["variable"], query["kind"])
        kinds[key] = kinds.get(key, 0) + 1
    report = {"status": "PASS", "protocol": "aer-wrf-focused-latency-v1",
              "cache_protocol": "process-first and same-process repeat; OS cache not cleared; not cold-disk",
              "configurations": len(rows), "queries_per_manifest": len(queries),
              "unique_coordinates_by_variable_and_kind": [{"variable": k[0], "kind": k[1], "count": n} for k, n in sorted(kinds.items())],
              "groups": summaries,
              "note": "full_variable has one finite coordinate; its p95/p99 are descriptive and unstable. This study is separate from the 1,491-row compression matrix."}
    (out / "latency-summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    with (out / "latency-by-group.csv").open("w", newline="", encoding="utf-8") as stream:
        import csv
        writer = csv.DictWriter(stream, fieldnames=list(summaries[0]))
        writer.writeheader()
        writer.writerows(summaries)
    print(json.dumps({"status": "PASS", "configurations": len(rows), "queries_per_manifest": len(queries),
                      "summary": str(out / "latency-summary.json")}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--native-lib", type=Path, required=True)
    args = parser.parse_args()
    original = zc.make_queries
    zc.make_queries = make_wrf_queries
    try:
        sys.argv = [str(Path(zc.__file__).resolve()), str(args.source), "--out", str(args.out),
                    "--tile", "128", "--threads", "1", "--repeat", "1", "--seed", "42",
                    "--time-chunks", "4", "--engines", "balanced", "--native-lib", str(args.native_lib)]
        zc.main()
    finally:
        zc.make_queries = original
    summarize(args.out.resolve())


if __name__ == "__main__":
    main()

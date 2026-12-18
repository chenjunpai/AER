import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.release_gate import PROTOCOL, expected_configs
from tools.zarr_compare import FIELDS


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class ReleaseGateNegativeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "logs").mkdir()
        self.source = self.root / "fixture.nc"
        self.source.write_bytes(b"release gate fixture")
        self.source_sha = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.candidate_sha = "1" * 64
        self.v4_sha = "2" * 64
        self.implementation_sha = "3" * 64
        self.environment = {
            "protocol_version": PROTOCOL, "repeat": 1, "time_chunks": [1],
            "engines": ["aer", "fast", "balanced", "stream"], "v4_enabled": True,
            "tile": 128, "thread_count": 1, "blosc_threads": 1, "zarr_workers": 1,
            "native_library_used": True, "aer_extra_search": "gated",
            "benchmark_tool_sha256": "4" * 64,
            "candidate_library": {"name": "candidate.dll", "sha256": self.candidate_sha},
            "v4_library": {"name": "v4.dll", "sha256": self.v4_sha},
            "netcdf_library": {"name": "netcdf.dll", "sha256": "5" * 64},
            "candidate_implementation_sha256": self.implementation_sha,
            "v4_implementation_sha256": "6" * 64,
            "cpu_frequency_control": "uncontrolled", "system_load_control": "uncontrolled",
            "os_cache": "not cleared; first access is process-first, not cold-disk",
            "platform": "Windows-test",
        }
        self.env_id = digest(self.environment)
        self.environment["environment_id"] = self.env_id
        self.write_json("environment.json", self.environment)
        shape = [4, 1, 32, 32]
        self.queries = []
        for kind in ("single_point", "window_32", "window_128", "cross_block_window",
                     "full_variable", "single_time_slice", "continuous_time_range", "vertical_profile"):
            query_shape = list(shape) if kind == "full_variable" else [1] * len(shape)
            if kind in ("window_32", "window_128", "cross_block_window"):
                query_shape[-2:] = [32, 32]
            if kind == "vertical_profile":
                query_shape[1] = 1
            self.queries.append({"query_id": kind, "kind": kind, "variable": "/x",
                                 "start": [0] * len(shape), "shape": query_shape,
                                 "expected_sha256": "7" * 64, "reference_boundary": 128,
                                 "actually_crosses_tile_boundary": False,
                                 "edge_clipped": kind == "window_128"})
        self.query_sha = digest(self.queries)
        self.write_json("query-manifest.json", {"fixture.nc": {"queries": self.queries,
                        "query_manifest_sha256": self.query_sha}})
        variables = [{"name": "/x", "type": 5, "shape": shape,
                      "dimensions": ["time", "level", "y", "x"]}]
        self.scope_sha = digest({"source_sha256": self.source_sha, "original_source_sha256": self.source_sha,
                                 "variables": variables, "omitted_variables": [], "role": "complete_dataset"})
        self.write_json("query-manifest.json", {"fixture.nc": {"queries": self.queries,
                        "query_manifest_sha256": self.query_sha, "variable_scope_sha256": self.scope_sha}})
        self.write_json("dataset-manifest.json", {"datasets": [{
            "dataset": "fixture.nc", "inclusion": "complete fixed-width NetCDF dataset",
            "source_name": "fixture.nc", "original_source_name": "fixture.nc",
            "source_sha256": self.source_sha, "original_source_sha256": self.source_sha,
            "source_bytes": self.source.stat().st_size, "logical_bytes": 16384,
            "variables": variables, "omitted_variables": [],
            "variable_scope_sha256": self.scope_sha, "query_manifest_sha256": self.query_sha,
        }]})
        self.rows = []
        for method, time_chunk, fill, refs in sorted(expected_configs([1])):
            family = "zarr" if method.startswith("Zarr-") else "aer4" if method.startswith("AER4-") else "aer5"
            identity = {
                "method": method, "family": family,
                "engine": method.split("-")[1].removesuffix("-nrefs") if family != "zarr" else "",
                "refs": refs, "codec": method.removeprefix("Zarr-") if family == "zarr" else "",
                "fill_policy": fill, "time_chunk": time_chunk, "tile": 128,
            }
            config_sha = digest(identity)
            run_id = digest([PROTOCOL, "fixture.nc", self.source_sha, config_sha, 0, self.env_id,
                             self.scope_sha, self.query_sha])
            query_rel = f"logs/{run_id}.attempt1-queries.jsonl"
            row = {field: "" for field in FIELDS}
            row.update(identity)
            row.update({
                "protocol_version": PROTOCOL, "run_id": run_id, "config_sha256": config_sha,
                "environment_id": self.env_id, "dataset": "fixture.nc", "dataset_role": "complete_dataset",
                "source_sha256": self.source_sha, "original_source_sha256": self.source_sha,
                "variable_scope_sha256": self.scope_sha, "query_manifest_sha256": self.query_sha,
                "repeat": 0, "attempt": 1, "actual_chunk_shapes": '{"x":[1,1,32,32]}',
                "implementation_sha256": "6" * 64 if family == "aer4" else self.implementation_sha,
                "native_library_path": "v4.dll" if family == "aer4" else "candidate.dll" if family == "aer5" else "",
                "native_library_sha256": self.v4_sha if family == "aer4" else self.candidate_sha if family == "aer5" else "",
                "thread_count": 1, "source_bytes": self.source.stat().st_size, "logical_bytes": 16384,
                "archive_bytes": 100, "disk_bytes": 4096, "object_count": 1, "peak_rss_bytes": 1048576,
                "disk_allocation_method": "Windows FileStandardInfo.AllocationSize per file",
                "pack_seconds": 1, "decode_seconds": 1, "verify_seconds": 1, "end_to_end_seconds": 2,
                "open_first_seconds": 0.1, "open_repeat_seconds": 0.1,
                "pack_mib_s": 1, "decode_mib_s": 1, "end_to_end_mib_s": 1, "reference_depth_max": 0,
                "queries": len(self.queries), "query_executions": 2 * len(self.queries), "query_log": query_rel,
                "metadata_verification": True, "bitwise_verification": True,
                "pack_includes_verification": family != "zarr",
                "metadata_mapping": "custom aer_nc_schema" if family == "zarr" else "native",
                "status": "ok", "error": "", "read_amplification_median": 1 if family != "zarr" else "",
            })
            with (self.root / query_rel).open("w", encoding="utf-8") as stream:
                for phase, latency in (("first_access", 1), ("repeat_access", 2)):
                    for query in self.queries:
                        stream.write(canonical({"query_id": query["query_id"], "phase": phase,
                            "latency_ms": latency, "variable": query["variable"], "start": query["start"],
                            "shape": query["shape"], "returned_shape": query["shape"],
                            "returned_sha256": query["expected_sha256"],
                            "actual_blocks_read": 1 if family != "zarr" else None,
                            "read_amplification": 1 if family != "zarr" else None}) + "\n")
            for phase, prefix in (("first_access", "first_read"), ("repeat_access", "warm_read")):
                latency = 1 if phase == "first_access" else 2
                for name in ("p50", "p95", "p99"):
                    row[f"{prefix}_{name}_ms"] = latency
            self.rows.append(row)
        self.write_rows(self.rows)

    def write_json(self, name, value):
        (self.root / name).write_text(json.dumps(value), encoding="utf-8")

    def write_rows(self, rows):
        with (self.root / "results.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)

    def run_gate(self, rows=None):
        if rows is not None:
            self.write_rows(rows)
        command = [sys.executable, str(Path(__file__).resolve().parents[1] / "tools" / "release_gate.py"),
                   str(self.root / "results.csv"), "--datasets", str(self.source),
                   "--repeat", "1", "--time-chunks", "1"]
        return subprocess.run(command, text=True, capture_output=True, timeout=30)

    def test_valid_fixture_passes(self):
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_incorrect_physical_boundary_flag(self):
        path = self.root / self.rows[0]["query_log"]
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        rows[0]["crosses_spatial_chunk"] = True
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        result = self.run_gate()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("spatial boundary", result.stdout)

    def test_missing_configuration_fails_closed(self):
        result = self.run_gate(self.rows[1:])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("expected 1 rows, got 0", result.stdout)

    def test_nonfinite_timing_fails_closed(self):
        rows = [dict(row) for row in self.rows]
        rows[0]["pack_seconds"] = "nan"
        self.assertIn("invalid numeric pack_seconds", self.run_gate(rows).stdout)

    def test_failed_bitwise_verification_fails_closed(self):
        rows = [dict(row) for row in self.rows]
        rows[0]["bitwise_verification"] = False
        self.assertIn("metadata or bitwise verification failed", self.run_gate(rows).stdout)

    def test_duplicate_repeat_fails_closed(self):
        result = self.run_gate([dict(row) for row in self.rows] + [dict(self.rows[0])])
        self.assertIn("duplicate run_id", result.stdout)

    def test_missing_query_log_fails_closed(self):
        next((self.root / "logs").glob("*-queries.jsonl")).unlink()
        self.assertIn("invalid query log", self.run_gate().stdout)

    def test_recorded_native_paths_are_portable(self):
        rows = [dict(row) for row in self.rows]
        for row in rows:
            if row["family"] == "aer5":
                row["native_library_path"] = r"<WORKSPACE>\build\candidate.dll"
            elif row["family"] == "aer4":
                row["native_library_path"] = "/build/v4.dll"
        result = self.run_gate(rows)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_wrong_recorded_basename_still_fails(self):
        rows = [dict(row) for row in self.rows]
        next(r for r in rows if r["family"] == "aer5")["native_library_path"] = r"C:\build\v4.dll"
        result = self.run_gate(rows)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("wrong native library name", result.stdout)

    def test_wrong_native_library_fails_closed(self):
        rows = [dict(row) for row in self.rows]
        next(row for row in rows if row["family"] == "aer5")["native_library_sha256"] = "f" * 64
        self.assertIn("wrong native library digest", self.run_gate(rows).stdout)

    def test_wrong_implementation_fails_closed(self):
        rows = [dict(row) for row in self.rows]
        rows[0]["implementation_sha256"] = "f" * 64
        self.assertIn("implementation identity mismatch", self.run_gate(rows).stdout)

    def test_changed_run_scope_fails_closed(self):
        rows = [dict(row) for row in self.rows]
        rows[0]["variable_scope_sha256"] = "f" * 64
        result = self.run_gate(rows)
        self.assertIn("dataset role or variable scope mismatch", result.stdout)
        self.assertIn("run identity mismatch", result.stdout)

    def test_latency_not_matching_logs_fails_closed(self):
        rows = [dict(row) for row in self.rows]
        rows[0]["first_read_p50_ms"] = 999
        self.assertIn("was not computed from first_access logs", self.run_gate(rows).stdout)

    def test_false_cross_block_declaration_fails_closed(self):
        path = self.root / "query-manifest.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        document["fixture.nc"]["queries"][0]["actually_crosses_tile_boundary"] = True
        self.write_json("query-manifest.json", document)
        self.assertIn("cross-block declaration differs from coordinates", self.run_gate().stdout)

    def test_out_of_bounds_query_fails_closed(self):
        path = self.root / "query-manifest.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        document["fixture.nc"]["queries"][0]["start"][0] = 4
        self.write_json("query-manifest.json", document)
        self.assertIn("query coordinates exceed the source variable", self.run_gate().stdout)

    def test_retry_without_predecessor_fails_closed(self):
        rows = [dict(row) for row in self.rows]
        rows[0]["attempt"] = 2
        self.assertIn("retry lacks predecessor identity", self.run_gate(rows).stdout)


if __name__ == "__main__":
    unittest.main()

"""Audit the WRF subset of the merged v3 main matrix without rerunning it."""
import argparse
import csv
import json
from pathlib import Path

from release_gate import expected_configs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with (args.matrix / "results.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    manifests = json.loads((args.matrix / "dataset-manifest.json").read_text(encoding="utf-8"))["datasets"]
    matches = [item for item in manifests if item["original_source_name"] == args.source.name]
    if len(matches) != 1:
        raise SystemExit("WRF dataset is not unique in the main manifest")
    entry = matches[0]
    name = entry["dataset"]
    group = [row for row in rows if row["dataset"] == name]
    errors = []
    if len(group) != 28 * args.repeat:
        errors.append(f"expected {28 * args.repeat} WRF rows, got {len(group)}")
    if len({row["run_id"] for row in group}) != len(group):
        errors.append("duplicate WRF run_id")
    if any(row["status"] != "ok" for row in group):
        errors.append("WRF subset contains a failed row")
    for method, time_chunk, fill, refs in sorted(expected_configs([1, 4, 16])):
        selected = [row for row in group if row["method"] == method and row["time_chunk"] == str(time_chunk)
                    and row["fill_policy"] == fill and row["refs"] == refs]
        if len(selected) != args.repeat or {row["repeat"] for row in selected} != {str(i) for i in range(args.repeat)}:
            errors.append(f"bad configuration or repeats: {method}/{time_chunk}/{fill}/{refs}")
    queries = json.loads((args.matrix / "query-manifest.json").read_text(encoding="utf-8"))[name]["queries"]
    variables = {query["variable"] for query in queries}
    for required in ("/SST", "/UOCE", "/VOCE"):
        if required not in variables:
            errors.append("representative query variable missing: " + required)
    if not any(query["kind"] == "cross_block_window" and query["actually_crosses_tile_boundary"] for query in queries):
        errors.append("WRF has no verified cross-block query")
    report = {"status": "PASS" if not errors else "FAIL", "dataset": name,
              "source_sha256": entry["source_sha256"], "rows": len(group),
              "expected_configurations": 28, "repeat": args.repeat,
              "query_variables": sorted(variables), "query_count": len(queries),
              "main_environment_id": json.loads((args.matrix / "environment.json").read_text(encoding="utf-8"))["environment_id"],
              "scope": "independent filter audit of the merged main matrix, not an additional timing batch",
              "errors": errors}
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

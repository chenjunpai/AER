"""Audit all three fixed-width ERA5 scopes against the merged main matrix."""
import argparse
import csv
import hashlib
import json
from pathlib import Path


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("derived", nargs=3, type=Path)
    parser.add_argument("--matrix", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with (args.matrix / "results.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    manifests = json.loads((args.matrix / "dataset-manifest.json").read_text(encoding="utf-8"))["datasets"]
    records, errors = [], []
    for path in args.derived:
        scope = json.loads(Path(str(path) + ".scope.json").read_text(encoding="utf-8"))
        matches = [item for item in manifests if item["source_sha256"] == scope["source_sha256"]]
        if len(matches) != 1:
            errors.append(f"derived input does not have one matrix manifest: {path.name}")
            continue
        entry = matches[0]
        group = [row for row in rows if row["dataset"] == entry["dataset"]]
        checks = {
            "derived_digest_matches": digest(path) == scope["source_sha256"],
            "original_digest_matches_manifest": scope["original_source_sha256"] == entry["original_source_sha256"],
            "derived_digest_matches_manifest": scope["source_sha256"] == entry["source_sha256"],
            "fixed_width_role": entry.get("original_source_sha256") != entry.get("source_sha256"),
            "omitted_strings_recorded": bool(scope.get("omitted_variables")) and scope["omitted_variables"] == entry["omitted_variables"],
            "all_84_rows_ok": len(group) == 84 and all(row["status"] == "ok" for row in group),
            "all_rows_use_derived_digest": {row["source_sha256"] for row in group} == {scope["source_sha256"]},
            "all_rows_use_original_digest": {row["original_source_sha256"] for row in group} == {scope["original_source_sha256"]},
            "aer_and_zarr_present": {row["family"] for row in group} >= {"aer5", "aer4", "zarr"},
        }
        if not all(checks.values()):
            errors.append(path.name + ": " + repr({key: value for key, value in checks.items() if not value}))
        records.append({"derived_name": path.name, "dataset": entry["dataset"], "original_name": scope["original_name"],
                        "original_source_sha256": scope["original_source_sha256"], "source_sha256": scope["source_sha256"],
                        "omitted_variables": scope["omitted_variables"], "rows": len(group), "checks": checks})
    report = {"status": "PASS" if not errors and len(records) == 3 else "FAIL", "datasets": records, "errors": errors,
              "scope": "Both encoders directly read the same derived NetCDF; original full NC_STRING validation is separate."}
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()

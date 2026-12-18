"""Validate and summarize compare_balanced.py JSONL without selecting best runs."""
import argparse
import csv
import hashlib
import json
import statistics
from collections import defaultdict
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.directory
    rows = [json.loads(line) for line in (root / "runs.jsonl").read_text(encoding="utf-8").splitlines() if line]
    declared = json.loads((root / "summary.json").read_text(encoding="utf-8"))
    errors = []
    if declared["smoke"] or declared["runs"] != len(rows) or declared["files"] != 16 or declared["repeats"] < 3:
        errors.append("not a complete 16-file formal paired run")
    for row in rows:
        if not row.get("verified_binding") or not row.get("verified"):
            errors.append(f"binding or bitwise verification failed: {row.get('dataset')}")
    by_dataset = defaultdict(list)
    for row in rows:
        by_dataset[row["dataset"]].append(row)
    details = []
    for dataset, group in sorted(by_dataset.items()):
        item = {"dataset": dataset}
        for side in ("base", "new"):
            selected = [row for row in group if row["side"] == side]
            if len(selected) != declared["repeats"]:
                errors.append(f"{dataset}/{side}: repeat count mismatch")
                continue
            if len({row["source_sha256"] for row in group}) != 1:
                errors.append(f"{dataset}: source digest differs between sides")
            for field in ("archive_bytes", "archive_sha256", "lib_sha256", "codec_sha256", "c_sha256"):
                if len({row[field] for row in selected}) != 1:
                    errors.append(f"{dataset}/{side}: non-deterministic or mixed identity {field}")
            for metric in ("pack_seconds", "cpu_seconds", "verify_seconds"):
                values = [float(row[metric]) for row in selected]
                item[f"{side}_{metric}_median"] = statistics.median(values)
                item[f"{side}_{metric}_min"] = min(values)
                item[f"{side}_{metric}_max"] = max(values)
                item[f"{side}_{metric}_stdev"] = statistics.stdev(values) if len(values) > 1 else 0
            item[f"{side}_bytes"] = selected[0]["archive_bytes"]
            item[f"{side}_archive_sha256"] = selected[0]["archive_sha256"]
            item[f"{side}_library"] = selected[0]["library"]
            item[f"{side}_lib_sha256"] = selected[0]["lib_sha256"]
            item[f"{side}_codec_sha256"] = selected[0]["codec_sha256"]
            item[f"{side}_c_sha256"] = selected[0]["c_sha256"]
        item["time_change_pct"] = 100 * (item["new_pack_seconds_median"] / item["base_pack_seconds_median"] - 1)
        item["size_change_pct"] = 100 * (item["new_bytes"] / item["base_bytes"] - 1)
        details.append(item)
    total = {"datasets": len(details), "runs": len(rows), "engine": declared["engine"],
             "repeat": declared["repeats"]}
    for side in ("base", "new"):
        total[f"{side}_pack_seconds_sum_of_file_medians"] = sum(item[f"{side}_pack_seconds_median"] for item in details)
        total[f"{side}_cpu_seconds_sum_of_file_medians"] = sum(item[f"{side}_cpu_seconds_median"] for item in details)
        total[f"{side}_verify_seconds_sum_of_file_medians"] = sum(item[f"{side}_verify_seconds_median"] for item in details)
        total[f"{side}_bytes"] = sum(item[f"{side}_bytes"] for item in details)
    total["time_change_pct"] = 100 * (total["new_pack_seconds_sum_of_file_medians"] /
                                           total["base_pack_seconds_sum_of_file_medians"] - 1)
    total["size_change_pct"] = 100 * (total["new_bytes"] / total["base_bytes"] - 1)
    wrf = next((item for item in details if item["dataset"] == "wrflowinp_d03"), None)
    report = {"status": "PASS" if not errors else "FAIL", "total": total, "wrf": wrf,
              "scope": "same-engine paired whole-file pack; medians per file then sums; local environment only",
              "errors": errors}
    output = args.output or root / "validated-summary.json"
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with (root / "validated-by-file.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(details[0]))
        writer.writeheader()
        writer.writerows(details)
    print(json.dumps({"status": report["status"], "total": total, "errors": errors}, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

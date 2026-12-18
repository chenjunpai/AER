"""Combine repeated benchmark runs without hiding scope or duplicate layouts."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics
from collections import defaultdict
from pathlib import Path

from zarr_compare import FIELDS

NUMERIC = [
    "source_bytes", "logical_bytes", "archive_bytes", "disk_bytes", "object_count", "peak_rss_bytes",
    "pack_seconds", "decode_seconds", "verify_seconds", "end_to_end_seconds", "pack_mib_s",
    "decode_mib_s", "end_to_end_mib_s", "read_amplification_median",
    "first_read_p50_ms", "first_read_p95_ms", "first_read_p99_ms",
    "warm_read_p50_ms", "warm_read_p95_ms", "warm_read_p99_ms",
]
CONFIG = ("method", "family", "engine", "refs", "codec", "fill_policy", "time_chunk", "tile")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def median(rows, key):
    values = [float(row[key]) for row in rows if row.get(key) not in (None, "", "None")]
    return statistics.median(values) if values else None


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def plot_pareto(out: Path, summary, pareto):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    datasets = sorted({row["dataset"] for row in summary})
    columns = 3
    rows = (len(datasets) + columns - 1) // columns
    figure, axes = plt.subplots(rows, columns, figsize=(18, 4.2 * rows), squeeze=False)
    colors = {"aer5": "#2563eb", "aer4": "#7c3aed", "zarr": "#059669", "bytewise": "#d97706"}
    markers = {"complete_dataset": "o", "fixed_width_subset": "s", "bytewise_original": "^"}
    for axis, dataset in zip(axes.flat, datasets):
        points = [row for row in summary if row["dataset"] == dataset]
        # Index by immutable configuration because summary and Pareto rows are distinct dicts.
        keys = {(row["dataset"], row["dataset_role"], row["environment_ids"], *(row[key] for key in CONFIG)): row["pareto_nondominated"]
                for row in pareto if row["dataset"] == dataset}
        for point in points:
            key = (dataset, point["dataset_role"], point["environment_ids"], *(point[key] for key in CONFIG))
            color = colors.get(point["family"], "#475569")
            marker = markers.get(point["dataset_role"], "o")
            axis.scatter(point["archive_bytes_median"] / (1024 * 1024),
                         point["end_to_end_seconds_median"], s=42 if keys[key] else 14,
                         color=color, marker=marker, alpha=0.9 if keys[key] else 0.2,
                         edgecolors="black" if keys[key] else "none", linewidths=0.4)
            if keys[key]:
                label = point["method"].replace("AER-", "A5-").replace("Zarr-", "Z-")
                if point["family"] == "zarr":
                    label += f"/t{point['time_chunk']}/{point['fill_policy'][0]}"
                axis.annotate(label, (point["archive_bytes_median"] / (1024 * 1024),
                                      point["end_to_end_seconds_median"]),
                              fontsize=5, xytext=(2, 2), textcoords="offset points")
        title = dataset if len(dataset) <= 38 else dataset[:16] + "…" + dataset[-20:]
        if len({point["dataset_role"] for point in points}) > 1:
            title += "\nmixed scopes: Pareto only within each role"
        axis.set_title(title, fontsize=8)
        axis.set_xlabel("archive MiB")
        axis.set_ylabel("end-to-end seconds")
        axis.grid(alpha=0.2)
    for axis in list(axes.flat)[len(datasets):]:
        axis.axis("off")
    handles = [plt.Line2D([0], [0], marker="o", color="none", markerfacecolor=color,
                          markeredgecolor=color, label=family, markersize=7)
               for family, color in colors.items()]
    figure.legend(handles=handles, loc="upper right", fontsize=8)
    figure.suptitle("AER-NC 5.0.1 local benchmark Pareto points (medians; circles mark nondominated)", fontsize=13)
    figure.text(0.01, 0.005, "AER pack includes internal verification; Zarr pack does not. End-to-end includes external verification. Mixed NC_STRING scopes are not cross-role comparisons.", fontsize=8)
    figure.tight_layout(rect=(0, 0.015, 1, 0.99))
    figure.savefig(out / "pareto.png", dpi=140)
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    raw = []
    manifests = []
    queries = {}
    environments = []
    for directory in args.directories:
        with (directory / "results.csv").open(newline="", encoding="utf-8") as stream:
            raw.extend(csv.DictReader(stream))
        batch_manifest = json.loads((directory / "dataset-manifest.json").read_text(encoding="utf-8"))["datasets"]
        manifests.extend({"batch": directory.name, **entry} for entry in batch_manifest)
        batch_queries = json.loads((directory / "query-manifest.json").read_text(encoding="utf-8"))
        queries.update({f"{directory.name}:{name}": manifest for name, manifest in batch_queries.items()})
        environments.append(json.loads((directory / "environment.json").read_text(encoding="utf-8")))
    if any(row.get("status") != "ok" for row in raw):
        raise SystemExit("Cannot summarize a matrix containing non-ok rows")
    write_csv(args.out / "benchmark-raw.csv", raw, FIELDS)
    (args.out / "dataset-manifest.json").write_text(json.dumps({"datasets": manifests}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.out / "query-manifest.json").write_text(json.dumps(queries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.out / "environment-summary.json").write_text(json.dumps({"environments": environments}, indent=2) + "\n", encoding="utf-8")

    groups = defaultdict(list)
    for row in raw:
        group_key = (row["dataset"], row["source_sha256"], row["original_source_sha256"],
                     row["dataset_role"], row["protocol_version"], row["environment_id"],
                     row["actual_chunk_shapes"], *(row[key] for key in CONFIG))
        groups[group_key].append(row)
    summary = []
    for (dataset, source_sha, original_sha, role, protocol, environment_id, layout, *config), rows in sorted(groups.items()):
        item = {"dataset": dataset, **dict(zip(CONFIG, config)), "dataset_role": role,
                "source_sha256": source_sha, "original_source_sha256": original_sha,
                "protocol_version": protocol, "repeat": len(rows)}
        item["environment_ids"] = environment_id
        item["layout_sha256"] = digest(layout)
        item["actual_chunk_shapes"] = layout
        for key in NUMERIC:
            item[key + "_median"] = median(rows, key)
        for key in ("pack_seconds", "decode_seconds", "verify_seconds", "end_to_end_seconds"):
            values = [float(row[key]) for row in rows]
            item[key + "_min"] = min(values)
            item[key + "_max"] = max(values)
        item["metadata_verification"] = all(row["metadata_verification"] == "True" for row in rows)
        item["bitwise_verification"] = all(row["bitwise_verification"] == "True" for row in rows)
        summary.append(item)
    fields = ["dataset", *CONFIG, "dataset_role", "source_sha256", "original_source_sha256",
              "protocol_version", "repeat", "environment_ids", "layout_sha256", "actual_chunk_shapes"]
    fields += [key + "_median" for key in NUMERIC]
    fields += [key + suffix for key in ("pack_seconds", "decode_seconds", "verify_seconds", "end_to_end_seconds") for suffix in ("_min", "_max")]
    fields += ["metadata_verification", "bitwise_verification"]
    write_csv(args.out / "benchmark-summary.csv", summary, fields)

    weighted_groups = defaultdict(list)
    for row in summary:
        weighted_groups[tuple(row[key] for key in CONFIG) +
                        (row["dataset_role"], row["protocol_version"], row["environment_ids"])].append(row)
    weighted = []
    for config, rows in sorted(weighted_groups.items()):
        item = dict(zip([*CONFIG, "dataset_role", "protocol_version", "environment_ids"], config))
        item["datasets"] = len(rows)
        item["dataset_roles"] = ";".join(sorted({row["dataset_role"] for row in rows}))
        item["environment_ids"] = ";".join(sorted({env for row in rows for env in row["environment_ids"].split(";")}))
        item["logical_bytes"] = sum(row["logical_bytes_median"] for row in rows)
        item["archive_bytes"] = sum(row["archive_bytes_median"] for row in rows)
        item["source_bytes"] = sum(row["source_bytes_median"] for row in rows)
        item["disk_bytes"] = sum(row["disk_bytes_median"] for row in rows)
        item["object_count"] = sum(row["object_count_median"] for row in rows)
        for key in ("pack_seconds", "decode_seconds", "verify_seconds", "end_to_end_seconds"):
            item[key] = sum(row[key + "_median"] for row in rows)
        for key, seconds in (("pack_mib_s", "pack_seconds"), ("decode_mib_s", "decode_seconds"), ("end_to_end_mib_s", "end_to_end_seconds")):
            item[key] = item["logical_bytes"] / (1024 * 1024) / item[seconds] if item[seconds] else None
        weighted.append(item)
    weighted_fields = [*CONFIG, "dataset_role", "protocol_version", "environment_ids", "datasets", "dataset_roles", "logical_bytes", "archive_bytes", "source_bytes", "disk_bytes", "object_count", "pack_seconds", "decode_seconds", "verify_seconds", "end_to_end_seconds", "pack_mib_s", "decode_mib_s", "end_to_end_mib_s"]
    write_csv(args.out / "benchmark-weighted.csv", weighted, weighted_fields)

    pareto = []
    by_dataset = defaultdict(list)
    for row in summary:
        by_dataset[row["dataset"]].append(row)
    for dataset, rows in sorted(by_dataset.items()):
        scopes = defaultdict(list)
        for row in rows:
            scopes[(row["source_sha256"], row["original_source_sha256"], row["dataset_role"],
                    row["protocol_version"], row["environment_ids"])].append(row)
        for scope_key, scope_rows in sorted(scopes.items()):
            zarr = [row for row in scope_rows if row["family"] == "zarr"]
            best_zarr = min((row["archive_bytes_median"] for row in zarr), default=None)
            for row in scope_rows:
                x = row["archive_bytes_median"]
                y = row["end_to_end_seconds_median"]
                dominated = any((other["archive_bytes_median"] <= x and other["end_to_end_seconds_median"] < y) or
                                (other["archive_bytes_median"] < x and other["end_to_end_seconds_median"] <= y)
                                for other in scope_rows if other is not row)
                relative = 100 * (x / best_zarr - 1) if best_zarr else None
                pareto.append({"dataset": dataset, **{key: row[key] for key in CONFIG},
                               "dataset_role": row["dataset_role"], "source_sha256": row["source_sha256"],
                               "original_source_sha256": row["original_source_sha256"],
                               "protocol_version": row["protocol_version"], "environment_ids": row["environment_ids"],
                               "archive_bytes": x, "end_to_end_seconds": y, "pareto_nondominated": not dominated,
                               "complete_scope_comparable": True,
                               "relative_to_best_zarr_percent": relative})
    write_csv(args.out / "pareto.csv", pareto, ["dataset", *CONFIG, "dataset_role", "source_sha256", "original_source_sha256", "protocol_version", "environment_ids", "archive_bytes", "end_to_end_seconds", "pareto_nondominated", "complete_scope_comparable", "relative_to_best_zarr_percent"])
    plot_pareto(args.out, summary, pareto)
    print(f"Summary: {len(raw)} raw rows, {len(summary)} dataset configurations, {len(weighted)} weighted configurations")


if __name__ == "__main__":
    main()

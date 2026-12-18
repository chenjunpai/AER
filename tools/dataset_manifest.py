"""Inventory owner-provided NetCDF/GRIB inputs without modifying or bundling them."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

from aer_nc import ncbridge as nc
from aer_nc.validation import manifest_check
from zarr_compare import netcdf_signature


def file_digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def axis_names(schema: dict, variable: dict) -> list[str]:
    return [schema["groups"][group]["dims"][dim][0] for group, dim in variable["dims"]]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    names = [path.name for path in args.inputs]
    datasets = []
    for source in args.inputs:
        source = source.resolve()
        sha = file_digest(source)
        dataset = source.name if names.count(source.name) == 1 else f"{source.name}-{sha[:12]}"
        entry = {
            "dataset": dataset, "source_name": source.name, "source_sha256": sha,
            "source_bytes": source.stat().st_size,
            "authorization": "owner-provided research input; excluded from review/release archives",
        }
        if not netcdf_signature(source):
            entry.update({
                "inclusion": "Bytewise original-file archive only", "exclusion_reason": None,
                "logical_bytes": source.stat().st_size, "variable_count": None, "variables": [],
            })
            datasets.append(entry)
            print(dataset, "Bytewise", source.stat().st_size, flush=True)
            continue
        try:
            with nc.dataset(source) as (schema, links):
                manifest_check(schema)
                variables = []
                for variable, link in zip(schema["vars"], links):
                    if variable["type"] == 12:
                        logical_bytes = len(nc.slab(link, 12, [0] * len(variable["shape"]), variable["shape"]))
                        numpy_dtype = "NC_STRING (AER length-prefixed UTF-8)"
                    else:
                        logical_bytes = math.prod(variable["shape"]) * nc.dtype(variable["type"]).itemsize
                        numpy_dtype = nc.dtype(variable["type"]).str
                    variables.append({
                        "name": nc.fullname(schema, variable), "type": variable["type"],
                        "numpy_dtype": numpy_dtype, "shape": variable["shape"],
                        "dimensions": axis_names(schema, variable), "logical_bytes": logical_bytes,
                    })
                time_names = {"time", "valid_time", "t", "datetime"}
                time_axes = []
                for group in schema["groups"]:
                    for name, size, unlimited in group["dims"]:
                        if name.lower() in time_names:
                            time_axes.append({"group": group["name"], "name": name, "size": size, "unlimited": unlimited})
                has_strings = any(variable["type"] == 12 for variable in schema["vars"])
                entry.update({
                    "format": schema["format"], "group_count": len(schema["groups"]),
                    "variable_count": len(variables), "variables": variables, "time_axes": time_axes,
                    "logical_bytes": sum(variable["logical_bytes"] for variable in variables),
                    "inclusion": "AER full archive; Zarr requires explicit fixed-width subset" if has_strings else "complete fixed-width NetCDF dataset",
                    "exclusion_reason": "NC_STRING is not comparable in the fixed-width Zarr matrix" if has_strings else None,
                })
        except Exception as exc:
            entry.update({"inclusion": "unsupported", "exclusion_reason": repr(exc), "variables": []})
        datasets.append(entry)
        print(dataset, entry["inclusion"], entry.get("variable_count"), entry.get("logical_bytes"), flush=True)
    report = {"protocol": "aer-nc-dataset-manifest-v1", "datasets": datasets}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

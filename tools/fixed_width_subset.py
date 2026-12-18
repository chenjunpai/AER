"""Create a deterministic fixed-width NetCDF subset shared by AER and Zarr.

The original file is never modified.  Scaling, masks and time decoding are
disabled.  Retained storage values, dimension order, typed attributes and fill
values are checked after reopening the derived file.  NC_STRING variables are
explicitly listed as omitted; this is a fallback scope, not a complete-dataset
claim.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from netCDF4 import Dataset


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def raw_bytes(variable) -> bytes:
    variable.set_auto_maskandscale(False)
    value = variable[:]
    if np.ma.isMaskedArray(value):
        assert not np.ma.getmaskarray(value).any(), "Unexpected masked storage value"
        value = value.data
    return np.ascontiguousarray(value).tobytes()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = args.source.resolve()
    output = args.output.resolve()
    if output.exists() or Path(str(output) + ".scope.json").exists():
        raise SystemExit("Refusing to overwrite an existing subset or scope manifest")
    output.parent.mkdir(parents=True, exist_ok=True)
    included, omitted, checks = [], [], []
    with Dataset(source, "r") as src, Dataset(output, "w", format="NETCDF4") as dst:
        src.set_auto_maskandscale(False)
        dst.set_auto_maskandscale(False)
        for name in src.ncattrs():
            if name.startswith("_NC"):
                continue
            dst.setncattr(name, src.getncattr(name))
        for name, dimension in src.dimensions.items():
            dst.createDimension(name, len(dimension) if not dimension.isunlimited() else None)
        for name, variable in src.variables.items():
            if variable.dtype == str or getattr(variable.datatype, "name", "") == "NC_STRING":
                omitted.append({"name": name, "type": "NC_STRING", "shape": list(variable.shape),
                                "dimensions": list(variable.dimensions)})
                continue
            attrs = {key: variable.getncattr(key) for key in variable.ncattrs() if key != "_FillValue"}
            fill = variable.getncattr("_FillValue") if "_FillValue" in variable.ncattrs() else None
            created = dst.createVariable(name, variable.datatype, variable.dimensions, fill_value=fill)
            created.set_auto_maskandscale(False)
            for key, value in attrs.items():
                created.setncattr(key, value)
            variable.set_auto_maskandscale(False)
            created[:] = variable[:]
            included.append({"name": name, "dtype": variable.dtype.str, "shape": list(variable.shape),
                             "dimensions": list(variable.dimensions),
                             "attributes": [key for key in variable.ncattrs()]})
        dst.sync()
    with Dataset(source, "r") as src, Dataset(output, "r") as dst:
        src.set_auto_maskandscale(False)
        dst.set_auto_maskandscale(False)
        assert set(dst.variables) == {item["name"] for item in included}
        for item in included:
            name = item["name"]
            one, two = src.variables[name], dst.variables[name]
            one.set_auto_maskandscale(False)
            two.set_auto_maskandscale(False)
            assert one.dimensions == two.dimensions and one.shape == two.shape
            assert one.dtype.str == two.dtype.str
            assert raw_bytes(one) == raw_bytes(two), f"Storage bits differ: {name}"
            assert one.ncattrs() == two.ncattrs(), f"Attribute list differs: {name}"
            for key in one.ncattrs():
                a, b = one.getncattr(key), two.getncattr(key)
                assert type(a) is type(b) or (isinstance(a, np.generic) and isinstance(b, np.generic) and a.dtype == b.dtype)
                if isinstance(a, (np.ndarray, np.generic)) and not isinstance(a, (np.str_, np.bytes_)):
                    aa, bb = np.asarray(a), np.asarray(b)
                    assert aa.dtype == bb.dtype and aa.tobytes() == bb.tobytes(), f"Attribute bits differ: {name}.{key}"
                else:
                    assert a == b, f"Attribute differs: {name}.{key}"
            checks.append({"name": name, "storage_bits": "PASS", "metadata": "PASS",
                           "logical_bytes": len(raw_bytes(one))})
    manifest = {
        "protocol": "aer-fixed-width-subset-v1", "scope": "fixed_width_subset",
        "original_path": str(source), "original_name": source.name,
        "original_source_sha256": sha256(source), "original_source_bytes": source.stat().st_size,
        "derived_name": output.name, "source_sha256": sha256(output), "source_bytes": output.stat().st_size,
        "included_variables": included, "omitted_variables": omitted,
        "logical_bytes": sum(item["logical_bytes"] for item in checks),
        "verification": checks, "status": "PASS",
        "note": "Both AER and Zarr must read this derived file; no complete NC_STRING dataset claim.",
    }
    Path(str(output) + ".scope.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                                  encoding="utf-8", newline="\n")
    print(json.dumps({"source": source.name, "derived": output.name, "included": len(included),
                      "omitted": [item["name"] for item in omitted], "sha256": manifest["source_sha256"],
                      "logical_bytes": manifest["logical_bytes"], "status": "PASS"}))


if __name__ == "__main__":
    main()

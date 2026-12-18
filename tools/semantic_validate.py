"""Validate real Compact export semantics and xarray slices against NetCDF sources."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import xarray as xr

from aer_nc import Reader, pack, codec
from zarr_compare import file_digest


def value_bytes(value):
    if isinstance(value, np.ndarray):
        if value.dtype == object:
            return json.dumps([text(item) for item in value.flat], ensure_ascii=False).encode()
        return np.ascontiguousarray(value).tobytes()
    if isinstance(value, (list, tuple)):
        return value_bytes(np.asarray(value))
    if isinstance(value, bytes):
        return value
    return json.dumps(text(value), ensure_ascii=False, sort_keys=True).encode()


def text(value):
    if isinstance(value, bytes):
        return {"bytes_hex": value.hex()}
    if isinstance(value, np.generic):
        return text(value.item())
    if isinstance(value, dict):
        return {str(key): text(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [text(item) for item in value]
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float):
        return {"float_hex": float(value).hex()}
    return repr(value)


def canonical_strings(value):
    array = np.asarray(value)
    return np.array([text(item) for item in array.flat], dtype=object).reshape(array.shape)


def digest_array(value, comparison="bitwise"):
    array = np.asarray(value)
    original_dtype = array.dtype.str
    if comparison == "string_text":
        array = canonical_strings(array)
    return {
        "dtype": original_dtype,
        "shape": list(array.shape),
        "comparison": comparison,
        "sha256": hashlib.sha256(value_bytes(array)).hexdigest(),
    }


def assert_same_array(actual, expected, label, string_semantics=False):
    a = np.asarray(actual)
    b = np.asarray(expected)
    string_text = string_semantics and a.dtype.kind in ("O", "U") and b.dtype.kind in ("O", "U")
    if a.shape != b.shape or (a.dtype != b.dtype and not string_text):
        raise ValueError(f"{label}: shape or dtype differs: {a.shape}/{a.dtype} vs {b.shape}/{b.dtype}")
    comparison = "string_text" if string_text else "bitwise"
    if string_text:
        a = canonical_strings(a)
        b = canonical_strings(b)
    if value_bytes(a) != value_bytes(b):
        detail = "text values" if string_text else "stored values or special-value bit patterns"
        raise ValueError(f"{label}: {detail} differ")
    return comparison


def assert_attrs(actual, expected, label):
    if text(dict(actual)) != text(dict(expected)):
        raise ValueError(f"{label}: attributes differ")


def selections(shape):
    point = tuple(slice(0, 1) for _ in shape)
    window = []
    for axis, size in enumerate(shape):
        if axis >= len(shape) - 2 and size > 128:
            window.append(slice(120, min(size, 136)))
        else:
            window.append(slice(0, min(size, 16 if axis >= len(shape) - 2 else 2)))
    return {"single_point": point, "window_or_cross_block": tuple(window)}


def xarray_slices(source, archive):
    options = dict(
        mask_and_scale=False,
        decode_times=False,
        decode_timedelta=False,
        decode_coords=False,
        concat_characters=False,
    )
    with xr.open_dataset(source, engine="netcdf4", **options) as expected, \
            xr.open_dataset(archive, engine="aer", **options) as actual:
        if set(actual.data_vars) != set(expected.data_vars):
            raise ValueError("xarray variable sets differ")
        if dict(actual.sizes) != dict(expected.sizes):
            raise ValueError("xarray dimension sizes differ")
        assert_attrs(actual.attrs, expected.attrs, "dataset")
        records = []
        for name in sorted(expected.data_vars):
            left = expected[name]
            right = actual[name]
            string_variable = left.dtype.kind in ("O", "U") and right.dtype.kind in ("O", "U")
            if left.dims != right.dims or left.shape != right.shape or (left.dtype != right.dtype and not string_variable):
                raise ValueError(f"{name}: xarray variable metadata differs")
            assert_attrs(right.attrs, left.attrs, name)
            for kind, indexer in selections(left.shape).items():
                key = dict(zip(left.dims, indexer))
                a = right.isel(key).values
                b = left.isel(key).values
                comparison = assert_same_array(a, b, f"{name}/{kind}", string_semantics=string_variable)
                records.append({
                    "variable": name,
                    "kind": kind,
                    "indexer": {dim: [item.start, item.stop, item.step] for dim, item in key.items()},
                    "source_xarray_dtype": str(b.dtype),
                    "aer_xarray_dtype": str(a.dtype),
                    **digest_array(b, comparison),
                })
        return records


def scientific_array(actual, expected, label):
    a = np.asarray(actual)
    b = np.asarray(expected)
    if a.shape != b.shape:
        raise ValueError(f"{label}: scientific shapes differ")
    if a.dtype.kind in "OUS" or b.dtype.kind in "OUS":
        if canonical_strings(a).tolist() != canonical_strings(b).tolist():
            raise ValueError(f"{label}: scientific text differs")
    elif a.dtype.kind == "M" or b.dtype.kind == "M":
        if np.asarray(a, dtype="datetime64[ns]").tobytes() != np.asarray(b, dtype="datetime64[ns]").tobytes():
            raise ValueError(f"{label}: decoded times differ")
    else:
        np.testing.assert_allclose(a, b, rtol=0, atol=0, equal_nan=True, err_msg=label)
    return {"shape": list(a.shape), "source_dtype": str(b.dtype), "aer_dtype": str(a.dtype),
            "comparison": "decoded_scientific_values", "status": "PASS"}


def xarray_scientific(source, archive):
    """Compare backend-default decoded science, separately from stored bits."""
    with xr.open_dataset(source, engine="netcdf4") as expected, \
            xr.open_dataset(archive, engine="aer") as actual:
        if set(actual.data_vars) != set(expected.data_vars) or set(actual.coords) != set(expected.coords):
            raise ValueError("scientific xarray variable or coordinate sets differ")
        records = []
        for name in sorted(expected.coords):
            records.append({"variable": name, "kind": "coordinate", "scope": "full_coordinate",
                            **scientific_array(actual[name].values, expected[name].values, name + "/coordinate")})
        for name in sorted(expected.data_vars):
            left, right = expected[name], actual[name]
            for kind, indexer in selections(left.shape).items():
                key = dict(zip(left.dims, indexer))
                records.append({"variable": name, "kind": kind,
                                "indexer": {dim: [item.start, item.stop, item.step] for dim, item in key.items()},
                                **scientific_array(right.isel(key).values, left.isel(key).values,
                                                   f"{name}/scientific/{kind}")})
        return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--engine", choices=["aer", "fast", "balanced", "stream", "portable"], default="stream")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    report = {"protocol": "aer-nc-real-semantic-v2", "engine": args.engine,
              "native_library_path": str(Path(codec.lib._name).resolve()),
              "native_library_sha256": file_digest(Path(codec.lib._name).resolve()), "datasets": []}
    for index, source in enumerate(args.inputs):
        source = source.resolve()
        folder = args.out / f"dataset-{index:02d}"
        folder.mkdir()
        archive = folder / "archive.aer"
        exported = folder / "export.nc"
        print("PACK", source.name, flush=True)
        pack(source, archive, engine=args.engine, check="export")
        with Reader(archive) as reader:
            reader.verify(source)
            reader.unpack(exported)
        with Reader(archive) as reader:
            reader.verify(exported)
        print("XARRAY", source.name, flush=True)
        slices = xarray_slices(source, archive)
        print("SCIENTIFIC_XARRAY", source.name, flush=True)
        scientific = xarray_scientific(source, archive)
        entry = {
            "dataset": source.name,
            "engine": args.engine,
            "source_bytes": source.stat().st_size,
            "source_sha256": file_digest(source),
            "archive_bytes": archive.stat().st_size,
            "archive_sha256": file_digest(archive),
            "export_bytes": exported.stat().st_size,
            "export_sha256": file_digest(exported),
            "archive_vs_source": "PASS",
            "archive_vs_export": "PASS",
            "xarray_options": {
                "mask_and_scale": False, "decode_times": False,
                "decode_timedelta": False, "decode_coords": False,
                "concat_characters": False,
            },
            "xarray_slice_count": len(slices),
            "xarray_numeric_bitwise_slice_count": sum(item["comparison"] == "bitwise" for item in slices),
            "xarray_string_text_slice_count": sum(item["comparison"] == "string_text" for item in slices),
            "xarray_string_dtype_adaptations": sorted({
                f"{item['variable']}: {item['source_xarray_dtype']} -> {item['aer_xarray_dtype']}"
                for item in slices if item["source_xarray_dtype"] != item["aer_xarray_dtype"]
            }),
            "xarray_slices": slices,
            "xarray_scientific_options": "backend defaults; mask/scale and time decoding enabled",
            "xarray_scientific_check_count": len(scientific),
            "xarray_scientific_checks": scientific,
            "status": "PASS",
        }
        report["datasets"].append(entry)
        (args.out / "semantic-validation.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print("PASS", source.name, len(slices), "slices", flush=True)
    print(f"Semantic validation PASS: {len(report['datasets'])} datasets", flush=True)


if __name__ == "__main__":
    main()

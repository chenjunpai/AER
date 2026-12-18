"""Reproducible AER-NC / Zarr v3 local benchmark protocol.

Each measured configuration runs in a fresh Python process. Source arrays use
unscaled NetCDF storage values. Zarr scientific metadata uses the explicitly
custom ``aer_nc_schema`` JSON mapping; it is not claimed to be native xarray
interoperability. GRIB and other non-NetCDF inputs use AER Bytewise only.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = "aer-nc-local-benchmark-v3"
ZARR_METHODS = ("Zarr-Zstd", "Zarr-Blosc-LZ4", "Zarr-Bitshuffle-Zstd")
TIME_NAMES = ("time", "valid_time", "t", "datetime")
LEVEL_NAMES = (
    "pressure_level", "level", "lev", "plev", "isobaricinhpa",
    "height", "depth", "altitude",
)
FIELDS = [
    "protocol_version", "run_id", "config_sha256", "environment_id",
    "dataset", "dataset_role", "source_name", "source_sha256", "original_source_sha256",
    "variable_scope_sha256", "query_manifest_sha256", "attempt", "retry_of",
    "package_root", "implementation_sha256", "native_library_path", "native_library_sha256",
    "method", "family", "engine", "refs", "codec", "fill_policy", "repeat",
    "time_chunk", "tile", "actual_chunk_shapes", "thread_count",
    "source_bytes", "logical_bytes", "archive_bytes", "disk_bytes", "disk_allocation_method", "object_count",
    "pack_seconds", "pack_includes_verification", "encode_seconds", "source_read_seconds",
    "write_seconds", "open_first_seconds", "open_repeat_seconds", "decode_seconds",
    "verify_seconds", "end_to_end_seconds", "pack_mib_s", "decode_mib_s",
    "end_to_end_mib_s", "peak_rss_bytes", "peak_rss_method",
    "first_read_p50_ms", "first_read_p95_ms", "first_read_p99_ms",
    "warm_read_p50_ms", "warm_read_p95_ms", "warm_read_p99_ms",
    "queries", "query_executions", "query_log", "reference_depth_max", "read_amplification_median",
    "actual_io_bytes", "metadata_verification", "metadata_mapping", "bitwise_verification",
    "cache_protocol", "timing_scope", "status", "error",
]


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest_bytes(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def netcdf_library_path(lib) -> Path:
    """Get the actual image backing nc_open, even when CDLL only stores a soname."""
    import ctypes as ct
    import ctypes.util
    given = Path(str(lib._name))
    if given.is_absolute() and given.is_file():
        return given.resolve()
    if os.name == "nt":
        load_path = ct.WinDLL("kernel32", use_last_error=True).GetModuleFileNameW
        load_path.argtypes = [ct.c_void_p, ct.c_wchar_p, ct.c_uint]
        load_path.restype = ct.c_uint
        buffer = ct.create_unicode_buffer(32768)
        n = load_path(lib._handle, buffer, len(buffer))
        if 0 < n < len(buffer) and Path(buffer.value).is_file():
            return Path(buffer.value).resolve()
    else:
        class DlInfo(ct.Structure):
            _fields_ = [("fname", ct.c_char_p), ("base", ct.c_void_p),
                        ("sname", ct.c_char_p), ("saddr", ct.c_void_p)]

        try:
            identify = ct.CDLL(ctypes.util.find_library("dl")).dladdr
            identify.argtypes = [ct.c_void_p, ct.POINTER(DlInfo)]
            identify.restype = ct.c_int
            info = DlInfo()
            if identify(ct.cast(lib.nc_open, ct.c_void_p), ct.byref(info)) and info.fname:
                actual = Path(os.fsdecode(info.fname)).resolve()
                if actual.is_file():
                    return actual
        except (OSError, AttributeError):
            pass
    raise RuntimeError("Cannot identify loaded NetCDF-C image. Set AER_NETCDF_LIB to its absolute path.")


def source_scope(path: Path) -> dict | None:
    sidecar = Path(str(path) + ".scope.json")
    if not sidecar.is_file():
        return None
    scope = json.loads(sidecar.read_text(encoding="utf-8"))
    if scope.get("protocol") != "aer-fixed-width-subset-v1" or scope.get("status") != "PASS":
        raise ValueError("invalid fixed-width scope manifest")
    if file_digest(path) != scope.get("source_sha256"):
        raise ValueError("derived input digest differs from scope manifest")
    return scope


def netcdf_signature(path: Path) -> bool:
    """Recognize NetCDF by magic bytes, not by an optional filename suffix."""
    with path.open("rb") as stream:
        header = stream.read(8)
    return header[:3] == b"CDF" or header == b"\x89HDF\r\n\x1a\n"


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    import numpy as np
    return float(np.percentile(values, q))


def mib_per_second(logical: int | None, seconds: float | None) -> float | None:
    if logical is None or not seconds or seconds <= 0:
        return None
    return logical / (1024 * 1024) / seconds


def allocated_file_size(path: Path) -> int:
    if os.name != "nt":
        stat = path.stat()
        return getattr(stat, "st_blocks", 0) * 512 or stat.st_size
    import ctypes as C

    class FileStandardInfo(C.Structure):
        _fields_ = [("AllocationSize", C.c_int64), ("EndOfFile", C.c_int64),
                    ("NumberOfLinks", C.c_uint32), ("DeletePending", C.c_bool), ("Directory", C.c_bool)]

    kernel32 = C.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [C.c_wchar_p, C.c_uint32, C.c_uint32, C.c_void_p,
                                     C.c_uint32, C.c_uint32, C.c_void_p]
    kernel32.CreateFileW.restype = C.c_void_p
    kernel32.GetFileInformationByHandleEx.argtypes = [C.c_void_p, C.c_int, C.c_void_p, C.c_uint32]
    kernel32.GetFileInformationByHandleEx.restype = C.c_int
    kernel32.CloseHandle.argtypes = [C.c_void_p]
    handle = kernel32.CreateFileW(str(path), 0, 1 | 2 | 4, None, 3, 0x02000000, None)
    invalid = C.c_void_p(-1).value
    if handle == invalid:
        raise OSError(C.get_last_error(), f"CreateFileW failed: {path}")
    try:
        info = FileStandardInfo()
        if not kernel32.GetFileInformationByHandleEx(handle, 1, C.byref(info), C.sizeof(info)):
            raise OSError(C.get_last_error(), f"GetFileInformationByHandleEx failed: {path}")
        return int(info.AllocationSize)
    finally:
        kernel32.CloseHandle(handle)


def tree_metrics(path: Path) -> tuple[int, int, int]:
    files = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]
    return (
        sum(p.stat().st_size for p in files),
        sum(allocated_file_size(p) for p in files),
        len(files),
    )


def selection(start: list[int] | tuple[int, ...], shape: list[int] | tuple[int, ...]):
    return tuple(slice(a, a + n) for a, n in zip(start, shape))


def crosses_reference_boundary(start, shape, boundary: int = 128) -> bool:
    """Whether any of the last two axes actually crosses a reference tile edge."""
    if len(start) < 2 or len(start) != len(shape):
        raise ValueError("invalid spatial query coordinates")
    return any(int(start[axis]) // boundary != (int(start[axis]) + int(shape[axis]) - 1) // boundary
               for axis in (-2, -1))


def chunks_for_variable(v: dict, schema: dict, tile: int, temporal: int) -> tuple[int, ...]:
    shape = v["shape"]
    if len(shape) < 2:
        return tuple(max(1, min(n, 65536)) for n in shape)
    chunks = [1] * (len(shape) - 2) + [max(1, min(n, tile)) for n in shape[-2:]]
    for i, (g, d) in enumerate(v["dims"][:-2]):
        name = schema["groups"][g]["dims"][d][0].lower()
        if name in TIME_NAMES:
            chunks[i] = max(1, min(shape[i], temporal))
    return tuple(chunks)


def slabs(shape: list[int], chunks: tuple[int, ...]):
    from itertools import product
    for start in product(*(range(0, n, c) for n, c in zip(shape, chunks))):
        actual = tuple(min(c, n - i) for i, n, c in zip(start, shape, chunks))
        yield list(start), list(actual)


@dataclass(frozen=True)
class Config:
    method: str
    family: str
    time_chunk: int = 1
    engine: str = ""
    refs: str = ""
    fill_policy: str = "n/a"

    @property
    def codec(self) -> str:
        return self.method.removeprefix("Zarr-") if self.family == "zarr" else ""

    def identity(self, tile: int) -> dict:
        return {
            "method": self.method, "family": self.family, "engine": self.engine,
            "refs": self.refs, "codec": self.codec, "fill_policy": self.fill_policy,
            "time_chunk": self.time_chunk, "tile": tile,
        }


def configurations(engines: list[str], time_chunks: list[int], include_v4: bool) -> list[Config]:
    configs = []
    for engine in engines:
        configs.append(Config("AER-" + engine, "aer5", engine=engine, refs="auto"))
        configs.append(Config("AER-" + engine + "-nrefs", "aer5", engine=engine, refs="none"))
    if include_v4:
        configs.extend([
            Config("AER4-aer", "aer4", engine="aer", refs="auto"),
            Config("AER4-fast", "aer4", engine="fast", refs="auto"),
        ])
    for fill_policy in ("normal", "strict"):
        for time_chunk in time_chunks:
            for method in ZARR_METHODS:
                configs.append(Config(method, "zarr", time_chunk=time_chunk, fill_policy=fill_policy))
    return configs


def axis_names(schema: dict, v: dict) -> list[str]:
    return [schema["groups"][g]["dims"][d][0] for g, d in v["dims"]]


def make_queries(schema: dict, links: list, nc, tile: int, seed: int) -> list[dict]:
    import numpy as np
    rng = np.random.default_rng(seed)
    candidates = [v for v in schema["vars"] if v["type"] not in (2, 12) and len(v["shape"]) >= 2 and all(v["shape"])]
    if not candidates:
        return []
    sizes = {v["name"]: math.prod(v["shape"]) * nc.dtype(v["type"]).itemsize for v in candidates}
    largest = [v for v in candidates if sizes[v["name"]] == max(sizes.values())]

    def probe(v):
        names = [name.lower() for name in axis_names(schema, v)]
        start = [0] * len(v["shape"])
        shape = [min(n, 64) for n in v["shape"]]
        time_axis = next((i for i, name in enumerate(names) if name in TIME_NAMES), None)
        if time_axis is not None:
            shape[time_axis] = 1
        raw = nc.slab(links[schema["vars"].index(v)], v["type"], start, shape)
        a = np.frombuffer(raw, nc.dtype(v["type"]))
        changed = 0.0
        if time_axis is not None and v["shape"][time_axis] > 1:
            start[time_axis] = 1
            other = nc.slab(links[schema["vars"].index(v)], v["type"], start, shape)
            b = np.frombuffer(other, nc.dtype(v["type"]))
            changed = float(np.count_nonzero(a != b) / a.size)
        sample = a[::max(1, a.size // 4096)]
        return changed, float(np.count_nonzero(sample) / sample.size), int(np.unique(sample).size)

    scores = {v["name"]: probe(v) for v in largest}
    target = max(largest, key=lambda v: scores[v["name"]])

    def one(kind: str, v: dict, start: list[int], shape: list[int], crosses: bool = False,
            edge_clipped: bool = False) -> dict:
        if (len(start) != len(v["shape"]) or len(shape) != len(v["shape"])
                or any(a < 0 or n < 1 or a + n > limit
                       for a, n, limit in zip(start, shape, v["shape"]))):
            raise ValueError(f"query outside variable bounds: {v['name']} {start} {shape}")
        actual_crossing = crosses_reference_boundary(start, shape)
        if crosses and not actual_crossing:
            raise ValueError(f"requested cross-block query does not cross: {v['name']} {start} {shape}")
        raw = nc.slab(links[schema["vars"].index(v)], v["type"], start, shape)
        return {
            "query_id": digest_bytes([kind, nc.fullname(schema, v), start, shape])[:20],
            "kind": kind, "variable_index": schema["vars"].index(v),
            "variable": nc.fullname(schema, v), "start": start, "shape": shape,
            "logical_bytes": len(raw), "expected_sha256": hashlib.sha256(raw).hexdigest(),
            "actually_crosses_tile_boundary": actual_crossing, "edge_clipped": edge_clipped,
            "reference_boundary": 128,
        }

    def random_start(shape: list[int]) -> list[int]:
        return [int(rng.integers(n)) for n in shape]

    def window(kind: str, v: dict, size: int, cross: bool = False) -> dict:
        start = random_start(v["shape"])
        for axis in range(len(start) - 2):
            start[axis] = 0
        shape = [1] * len(start)
        clipped = False
        for axis in (-2, -1):
            n = v["shape"][axis]
            if cross and n >= 160:
                start[axis] = 112
                shape[axis] = 32
            elif n >= size:
                start[axis] = int(rng.integers(n - size + 1))
                shape[axis] = size
            else:
                start[axis] = 0
                shape[axis] = n
                clipped = clipped or n < size
        crosses = cross and all(start[a] < 128 < start[a] + shape[a] for a in (-2, -1))
        return one(kind, v, start, shape, crosses, clipped)

    queries = [
        one("single_point", target, random_start(target["shape"]), [1] * len(target["shape"])),
        window("window_32", target, 32),
        window("window_128", target, 128),
        window("cross_block_window", target, 32, cross=True),
    ]
    plane_start = random_start(target["shape"])
    plane_shape = [1] * len(plane_start)
    plane_start[-2:] = [0, 0]
    plane_shape[-2:] = target["shape"][-2:]
    queries.append(one("full_plane", target, plane_start, plane_shape))
    names = [name.lower() for name in axis_names(schema, target)]
    if any(name in TIME_NAMES for name in names):
        axis = next(i for i, name in enumerate(names) if name in TIME_NAMES)
        start = [0] * len(target["shape"])
        start[axis] = int(rng.integers(target["shape"][axis]))
        shape = list(target["shape"])
        shape[axis] = 1
        queries.append(one("single_time_slice", target, start, shape))
        start = random_start(target["shape"])
        shape = [1] * len(start)
        shape[axis] = min(4, target["shape"][axis] - start[axis])
        shape[-2:] = [min(128, target["shape"][-2]), min(128, target["shape"][-1])]
        start[-2:] = [0, 0]
        queries.append(one("continuous_time_range", target, start, shape))
    vertical_vars = [v for v in candidates if any(name.lower() in LEVEL_NAMES for name in axis_names(schema, v))]
    if vertical_vars:
        v = max(vertical_vars, key=lambda item: math.prod(item["shape"]))
        names = [name.lower() for name in axis_names(schema, v)]
        axis = next(i for i, name in enumerate(names) if name in LEVEL_NAMES)
        start = random_start(v["shape"])
        shape = [1] * len(start)
        start[axis] = 0
        shape[axis] = v["shape"][axis]
        queries.append(one("vertical_profile", v, start, shape))
    # Preserve representative constant/smooth fields when many variables share
    # the largest shape.  This prevents WRF queries collapsing onto SEAICE.
    for v in sorted((v for v in largest if v is not target), key=lambda v: scores[v["name"]])[:2]:
        queries.append(one("auxiliary_point", v, random_start(v["shape"]), [1] * len(v["shape"])))
    queries.append(one("full_variable", target, [0] * len(target["shape"]), list(target["shape"])))
    return queries


class PeakMonitor:
    def __init__(self, process):
        import psutil
        self.process = psutil.Process(process.pid)
        self.peak = 0
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self):
        import psutil
        while not self.stop.is_set():
            try:
                processes = [self.process, *self.process.children(recursive=True)]
                self.peak = max(self.peak, sum(p.memory_info().rss for p in processes if p.is_running()))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
            self.stop.wait(0.01)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join()


def zarr_codec(method: str):
    from zarr.codecs import ZstdCodec, BloscCodec
    if method == "Zarr-Zstd":
        return ZstdCodec(level=3)
    if method == "Zarr-Blosc-LZ4":
        return BloscCodec(cname="lz4", clevel=5, shuffle="shuffle")
    if method == "Zarr-Bitshuffle-Zstd":
        return BloscCodec(cname="zstd", clevel=3, shuffle="bitshuffle")
    raise ValueError(method)


def warmup(config: Config, folder: Path):
    import numpy as np
    if config.family == "zarr":
        import zarr
        path = folder / "warmup.zarr"
        root = zarr.open_group(str(path), mode="w", zarr_format=3)
        arr = root.create_array("x", shape=(16, 16), chunks=(16, 16), dtype="f4",
                                compressors=[zarr_codec(config.method)], fill_value=None)
        arr[:, :] = np.arange(256, dtype="f4").reshape(16, 16)
        if np.asarray(arr[:, :]).tobytes() != np.arange(256, dtype="f4").reshape(16, 16).tobytes():
            raise ValueError("warmup mismatch")
    elif config.family.startswith("aer"):
        from aer_nc.transform import choose, invert
        a = (np.arange(32 * 32, dtype="u4").reshape(32, 32) % 31).astype("<f4")
        engine = config.engine if config.engine in ("aer", "fast", "balanced", "stream") else "stream"
        encoded = choose(a.tobytes(), 5, a.shape, None, engine)
        if invert(encoded, a.nbytes, 5, a.shape) != a.tobytes():
            raise ValueError("warmup mismatch")


def aer_needed_blocks(reader, variable: str, sel: tuple) -> set[int]:
    from aer_nc.core import touched
    _, first, _ = reader.map["/" + variable.strip("/")]
    vi = reader.map["/" + variable.strip("/")][0]
    shape = reader.schema["vars"][vi]["shape"]
    ranges = [s.indices(n)[:2] for s, n in zip(sel, shape)]
    needed = set(touched(first, shape, ranges, reader.tile))
    for i in list(needed):
        while True:
            parent = reader.blocks[i][3]
            if parent is None or parent in needed:
                break
            needed.add(parent)
            i = parent
    return needed


def run_queries_aer(reader, queries: list[dict], nc, links, out_path: Path, phase: str):
    physical_tile = reader.tile
    import numpy as np
    records = []
    for query in queries:
        v = reader.schema["vars"][query["variable_index"]]
        raw = nc.slab(links[query["variable_index"]], v["type"], query["start"], query["shape"])
        sel = selection(query["start"], query["shape"])
        start = time.perf_counter()
        value = reader.read(query["variable"], sel)
        got = value.tobytes()
        elapsed = (time.perf_counter() - start) * 1000
        if hashlib.sha256(got).hexdigest() != query["expected_sha256"] or got != raw:
            raise ValueError("query mismatch: " + query["query_id"])
        needed = aer_needed_blocks(reader, query["variable"], sel)
        decoded = sum(reader.rec[i][2] for i in needed)
        records.append({
            "query_id": query["query_id"], "kind": query["kind"], "phase": phase,
            "variable": query["variable"], "start": query["start"], "shape": query["shape"],
            "returned_shape": list(value.shape), "returned_sha256": hashlib.sha256(got).hexdigest(),
            "latency_ms": elapsed, "requested_bytes": len(raw), "decoded_logical_bytes": decoded,
            "actual_blocks_read": len(needed), "reference_depth": max((reader.depth[i] for i in needed), default=0),
            "actually_crosses_tile_boundary": query.get("actually_crosses_tile_boundary"),
            "crosses_spatial_chunk": crosses_reference_boundary(query["start"], query["shape"], physical_tile),
            "edge_clipped": query.get("edge_clipped"),
            "read_amplification": decoded / len(raw) if raw else None, "actual_io_bytes": None,
        })
    with out_path.open("a", encoding="utf-8") as stream:
        for record in records:
            stream.write(canonical(record) + "\n")
    return [record["latency_ms"] for record in records]


def run_queries_zarr(root, queries: list[dict], nc, links, schema: dict, out_path: Path, phase: str, physical_tile: int = 128):
    import numpy as np
    records = []
    for query in queries:
        v = schema["vars"][query["variable_index"]]
        raw = nc.slab(links[query["variable_index"]], v["type"], query["start"], query["shape"])
        zd = np.dtype("u1") if v["type"] == 2 else nc.dtype(v["type"])
        sel = selection(query["start"], query["shape"])
        start = time.perf_counter()
        value = np.asarray(root[str(query["variable_index"])][sel], dtype=zd)
        got = value.tobytes()
        elapsed = (time.perf_counter() - start) * 1000
        if hashlib.sha256(got).hexdigest() != query["expected_sha256"] or got != raw:
            raise ValueError("query mismatch: " + query["query_id"])
        records.append({
            "query_id": query["query_id"], "kind": query["kind"], "phase": phase,
            "variable": query["variable"], "start": query["start"], "shape": query["shape"],
            "returned_shape": list(value.shape), "returned_sha256": hashlib.sha256(got).hexdigest(),
            "latency_ms": elapsed, "requested_bytes": len(raw), "decoded_logical_bytes": None,
            "actual_blocks_read": None, "reference_depth": 0,
            "actually_crosses_tile_boundary": query.get("actually_crosses_tile_boundary"),
            "crosses_spatial_chunk": crosses_reference_boundary(query["start"], query["shape"], physical_tile),
            "edge_clipped": query.get("edge_clipped"),
            "read_amplification": None, "actual_io_bytes": None,
        })
    with out_path.open("a", encoding="utf-8") as stream:
        for record in records:
            stream.write(canonical(record) + "\n")
    return [record["latency_ms"] for record in records]


def latency_metrics(first: list[float], warm: list[float]) -> dict:
    result = {}
    for prefix, values in (("first_read", first), ("warm_read", warm)):
        for name, q in (("p50", 50), ("p95", 95), ("p99", 99)):
            result[f"{prefix}_{name}_ms"] = percentile(values, q)
    return result


def implementation_fingerprint(root: Path) -> str:
    files = sorted(path for path in (root / "aer_nc").rglob("*")
                   if path.is_file() and path.suffix in (".py", ".c", ".h"))
    h = hashlib.sha256()
    for path in files:
        h.update(path.relative_to(root).as_posix().encode())
        h.update(b"\0")
        h.update(path.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


def assert_package_root(root: Path) -> None:
    import aer_nc
    from aer_nc import ncbridge
    root = root.resolve()
    if Path(aer_nc.__file__).resolve() != (root / "aer_nc" / "__init__.py").resolve():
        raise RuntimeError("Imported aer_nc package differs from requested source root")
    if Path(ncbridge.__file__).resolve() != (root / "aer_nc" / "ncbridge.py").resolve():
        raise RuntimeError("Imported NetCDF bridge differs from requested source root")


def aer_binding_identity(root: Path, expected_library: str | None) -> dict:
    import aer_nc
    from aer_nc import codec
    assert_package_root(root)
    root = root.resolve()
    if Path(aer_nc.__file__).resolve() != (root / "aer_nc" / "__init__.py").resolve():
        raise RuntimeError("Imported aer_nc package differs from requested source root")
    if Path(codec.__file__).resolve() != (root / "aer_nc" / "codec.py").resolve():
        raise RuntimeError("Imported codec differs from requested source root")
    if not expected_library:
        raise RuntimeError("AER benchmark requires an explicit per-version native library")
    expected = Path(expected_library).resolve()
    loaded = Path(codec.lib._name).resolve()
    if loaded != expected:
        raise RuntimeError(f"Native binding mismatch: requested {expected}, loaded {loaded}")
    return {
        "package_root": str(root), "implementation_sha256": implementation_fingerprint(root),
        "native_library_path": str(loaded), "native_library_sha256": file_digest(loaded),
    }


def run_aer_worker(args) -> dict:
    sys.path.insert(0, str(Path(args.package_root).resolve()))
    import numpy as np
    from aer_nc.core import Reader, pack
    from aer_nc import ncbridge as nc
    from aer_nc.validation import manifest_check
    config = Config(args.method, args.family, args.time_chunk, args.engine, args.refs, args.fill_policy)
    dest = Path(args.dest)
    queries = json.loads(Path(args.queries).read_text(encoding="utf-8"))
    source = Path(args.source)
    result: dict[str, Any] = aer_binding_identity(Path(args.package_root), args.expected_native_lib)
    with nc.dataset(source) as (schema, links):
        manifest_check(schema)
        warmup(config, Path(args.temp))
        start = time.perf_counter()
        pack(source, dest, engine=config.engine, tile=args.tile, refs=config.refs)
        result["pack_seconds"] = time.perf_counter() - start
        result["pack_includes_verification"] = True
        result["archive_bytes"], result["disk_bytes"], result["object_count"] = tree_metrics(dest)
        start = time.perf_counter()
        reader = Reader(dest)
        result["open_first_seconds"] = time.perf_counter() - start
        with reader:
            result["logical_bytes"] = sum(row[2] for row in reader.rec)
            first = run_queries_aer(reader, queries, nc, links, Path(args.query_log), "first_access")
            start = time.perf_counter()
            reader.verify()
            result["decode_seconds"] = time.perf_counter() - start
            start = time.perf_counter()
            reader.verify(source)
            result["verify_seconds"] = time.perf_counter() - start
            result["reference_depth_max"] = max(reader.depth, default=0)
            result["actual_chunk_shapes"] = canonical({
                name: {"tile": reader.tile, "shape": schema["vars"][vi]["shape"]}
                for name, (vi, _, _) in reader.map.items()
            })
        start = time.perf_counter()
        reader = Reader(dest)
        result["open_repeat_seconds"] = time.perf_counter() - start
        with reader:
            warm = run_queries_aer(reader, queries, nc, links, Path(args.query_log), "repeat_access")
        result.update(latency_metrics(first, warm))
        amplifications = []
        with Path(args.query_log).open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row.get("read_amplification") is not None:
                    amplifications.append(row["read_amplification"])
        result["read_amplification_median"] = percentile(amplifications, 50)
    result.update({
        "metadata_verification": True, "bitwise_verification": True,
        "metadata_mapping": "native NetCDF-C typed schema", "queries": len(queries),
        "query_executions": 2 * len(queries), "status": "ok",
    })
    return result


def run_zarr_worker(args) -> dict:
    sys.path.insert(0, str(Path(args.package_root).resolve()))
    import numpy as np
    import zarr
    from numcodecs import blosc
    from aer_nc import ncbridge as nc
    from aer_nc.validation import manifest_check
    assert_package_root(Path(args.package_root))
    blosc.set_nthreads(1)
    zarr.config.set({"async.concurrency": 1, "threading.max_workers": 1})
    source = Path(args.source)
    dest = Path(args.dest)
    queries = json.loads(Path(args.queries).read_text(encoding="utf-8"))
    result: dict[str, Any] = {
        "pack_includes_verification": False, "package_root": str(Path(args.package_root).resolve()),
        "implementation_sha256": implementation_fingerprint(Path(args.package_root)),
        "native_library_path": "", "native_library_sha256": "",
    }
    with nc.dataset(source) as (schema, links):
        manifest_check(schema)
        string_indices = [i for i, v in enumerate(schema["vars"]) if v["type"] == 12]
        warmup(Config(args.method, "zarr"), Path(args.temp))
        zarr.config.set({"array.write_empty_chunks": args.fill_policy == "strict"})
        start = time.perf_counter()
        root = zarr.open_group(str(dest), mode="w", zarr_format=3)
        root.attrs["aer_nc_schema"] = schema
        root.attrs["aer_nc_omitted_variable_indices"] = string_indices
        root.attrs["aer_nc_scope"] = "fixed-width subset; NC_STRING variables omitted" if string_indices else "complete fixed-width dataset"
        for i, (v, link) in enumerate(zip(schema["vars"], links)):
            if v["type"] == 12:
                continue
            dt = nc.dtype(v["type"])
            chunks = chunks_for_variable(v, schema, args.tile, args.time_chunk)
            zd = np.dtype("u1") if v["type"] == 2 else dt
            names = axis_names(schema, v)
            arr = root.create_array(
                str(i), shape=tuple(v["shape"]), chunks=chunks, dtype=zd,
                dimension_names=names, compressors=[zarr_codec(args.method)],
                fill_value=0 if args.fill_policy == "normal" else None,
            )
            arr.attrs["aer_nc_variable"] = nc.fullname(schema, v)
            for st, sh in slabs(v["shape"], chunks):
                raw = nc.slab(link, v["type"], st, sh)
                arr[selection(st, sh)] = np.frombuffer(raw, zd).reshape(sh)
        result["pack_seconds"] = time.perf_counter() - start
        result["archive_bytes"], result["disk_bytes"], result["object_count"] = tree_metrics(dest)
        start = time.perf_counter()
        root = zarr.open_group(str(dest), mode="r")
        result["open_first_seconds"] = time.perf_counter() - start
        first = run_queries_zarr(root, queries, nc, links, schema, Path(args.query_log), "first_access", args.tile)
        start = time.perf_counter()
        for i, v in enumerate(schema["vars"]):
            if v["type"] == 12:
                continue
            zd = np.dtype("u1") if v["type"] == 2 else nc.dtype(v["type"])
            np.asarray(root[str(i)][()], dtype=zd).tobytes()
        result["decode_seconds"] = time.perf_counter() - start
        start = time.perf_counter()
        if root.attrs["aer_nc_schema"] != schema or list(root.attrs["aer_nc_omitted_variable_indices"]) != string_indices:
            raise ValueError("schema or fixed-width subset mapping mismatch")
        for i, (v, link) in enumerate(zip(schema["vars"], links)):
            if v["type"] == 12:
                continue
            zd = np.dtype("u1") if v["type"] == 2 else nc.dtype(v["type"])
            for st, sh in slabs(v["shape"], chunks_for_variable(v, schema, args.tile, args.time_chunk)):
                if np.asarray(root[str(i)][selection(st, sh)], dtype=zd).tobytes() != nc.slab(link, v["type"], st, sh):
                    raise ValueError("stored bits mismatch")
        result["verify_seconds"] = time.perf_counter() - start
        start = time.perf_counter()
        root = zarr.open_group(str(dest), mode="r")
        result["open_repeat_seconds"] = time.perf_counter() - start
        warm = run_queries_zarr(root, queries, nc, links, schema, Path(args.query_log), "repeat_access", args.tile)
        result.update(latency_metrics(first, warm))
        result["actual_chunk_shapes"] = canonical({
            nc.fullname(schema, v): {
                "shape": v["shape"], "chunks": list(root[str(i)].chunks),
                "dtype": str(root[str(i)].dtype), "dimension_names": list(root[str(i)].metadata.dimension_names or []),
            }
            for i, v in enumerate(schema["vars"]) if v["type"] != 12
        })
        result["logical_bytes"] = sum(math.prod(v["shape"]) * nc.dtype(v["type"]).itemsize for v in schema["vars"] if v["type"] != 12)
        result["reference_depth_max"] = 0
    result.update({
        "metadata_verification": True, "bitwise_verification": True,
        "metadata_mapping": ("custom aer_nc_schema JSON; fixed-width subset omits NC_STRING indices " + repr(string_indices) + "; not a complete dataset or native xarray certification") if string_indices else "custom aer_nc_schema JSON; array dimension_names included; not native xarray certification",
        "queries": len(queries), "query_executions": 2 * len(queries), "status": "ok",
    })
    return result


def run_bytewise_worker(args) -> dict:
    sys.path.insert(0, str(Path(args.package_root).resolve()))
    from aer_nc.core import Reader, pack, digest
    assert_package_root(Path(args.package_root))
    source = Path(args.source)
    dest = Path(args.dest)
    result: dict[str, Any] = {
        "package_root": str(Path(args.package_root).resolve()),
        "implementation_sha256": implementation_fingerprint(Path(args.package_root)),
        "native_library_path": "", "native_library_sha256": "",
    }
    start = time.perf_counter()
    pack(source, dest, mode="bytewise", engine="stream", tile=args.tile)
    result["pack_seconds"] = time.perf_counter() - start
    result["pack_includes_verification"] = True
    result["archive_bytes"], result["disk_bytes"], result["object_count"] = tree_metrics(dest)
    start = time.perf_counter()
    reader = Reader(dest)
    result["open_first_seconds"] = time.perf_counter() - start
    with reader:
        result["logical_bytes"] = source.stat().st_size
        start = time.perf_counter()
        reader.verify()
        result["decode_seconds"] = time.perf_counter() - start
        restored = Path(args.temp) / "restored"
        start = time.perf_counter()
        reader.unpack(restored)
        if digest(restored) != digest(source):
            raise ValueError("Bytewise source SHA-256 mismatch")
        result["verify_seconds"] = time.perf_counter() - start
        result["reference_depth_max"] = max(reader.depth, default=0)
    result.update({
        "open_repeat_seconds": None, "queries": 0, "query_executions": 0,
        "metadata_verification": True, "bitwise_verification": True,
        "metadata_mapping": "original file bytes and SHA-256", "status": "ok",
        "actual_chunk_shapes": canonical({"bytewise_chunk_bytes": 4 << 20}),
    })
    return result


def worker(args) -> None:
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[name] = "1"
    try:
        if args.family == "zarr":
            result = run_zarr_worker(args)
        elif args.family == "bytewise":
            result = run_bytewise_worker(args)
        else:
            result = run_aer_worker(args)
        print(canonical(result), flush=True)
    except Exception as exc:
        traceback.print_exc()
        print(canonical({"status": "error", "error": repr(exc)}), flush=True)
        raise


def base_row(args, source: Path, sha: str, dataset: str, role: str, config: Config, rep: int, env_id: str,
             scope_sha: str, query_sha: str, original_sha: str | None = None, attempt: int = 1,
             retry_of: str = "") -> dict:
    identity = config.identity(args.tile)
    config_sha = digest_bytes(identity)
    run_id = digest_bytes([PROTOCOL, dataset, sha, config_sha, rep, env_id, scope_sha, query_sha])
    return {
        "protocol_version": PROTOCOL, "run_id": run_id, "config_sha256": config_sha,
        "environment_id": env_id, "dataset": dataset, "dataset_role": role,
        "source_name": source.name, "source_sha256": sha, "original_source_sha256": original_sha or sha,
        "variable_scope_sha256": scope_sha, "query_manifest_sha256": query_sha,
        "attempt": attempt, "retry_of": retry_of,
        "method": config.method, "family": config.family, "engine": config.engine,
        "refs": config.refs, "codec": config.codec, "fill_policy": config.fill_policy,
        "repeat": rep, "time_chunk": config.time_chunk, "tile": args.tile,
        "thread_count": 1, "source_bytes": source.stat().st_size,
        "cache_protocol": "first process access and repeat access; OS cache not cleared",
        "timing_scope": "pack=AER end-to-end with internal verify or Zarr write; decode=full read; verify=external full source comparison",
        "peak_rss_method": "psutil process-tree RSS polling at 10 ms",
        "disk_allocation_method": "Windows FileStandardInfo.AllocationSize per file" if os.name == "nt" else "st_blocks * 512 per file",
        "status": "error",
    }


def finalize_row(row: dict, measured: dict, peak: int) -> dict:
    row.update({key: value for key, value in measured.items() if key in FIELDS})
    row["peak_rss_bytes"] = peak
    row["end_to_end_seconds"] = (row.get("pack_seconds") or 0) + (row.get("verify_seconds") or 0)
    for name, seconds in (("pack_mib_s", row.get("pack_seconds")), ("decode_mib_s", row.get("decode_seconds")),
                          ("end_to_end_mib_s", row.get("end_to_end_seconds"))):
        row[name] = mib_per_second(row.get("logical_bytes"), seconds)
    for key in ("encode_seconds", "source_read_seconds", "write_seconds", "actual_io_bytes"):
        row[key] = None
    return row


def write_rows_atomic(path: Path, rows: list[dict]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def read_result_rows(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def resumable_success(row: dict, out: Path, queries: list[dict]) -> bool:
    """Skip only a complete successful attempt; failed rows are always retried."""
    if row.get("status") != "ok" or row.get("error"):
        return False
    try:
        if int(row["attempt"]) < 1 or int(row["queries"]) != len(queries):
            return False
        if int(row["query_executions"]) != 2 * len(queries):
            return False
        if row.get("query_manifest_sha256") != digest_bytes(queries):
            return False
        for suffix in (".stdout", ".stderr"):
            if not (out / "logs" / (row["run_id"] + ".attempt" + row["attempt"] + suffix)).is_file():
                return False
        if not row.get("query_log"):
            return len(queries) == 0
        query_log = (out / row["query_log"]).resolve()
        query_log.relative_to(out.resolve())
        with query_log.open(encoding="utf-8") as stream:
            records = [json.loads(line) for line in stream if line.strip()]
        return len(records) == 2 * len(queries) and {
            (record["query_id"], record["phase"]) for record in records
        } == {(query["query_id"], phase) for query in queries for phase in ("first_access", "repeat_access")}
    except (KeyError, ValueError, OSError, json.JSONDecodeError):
        return False


def run_parent(args) -> None:
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[name] = str(args.threads)
    sys.path.insert(0, str(PROJECT_ROOT))
    import numpy as np
    import zarr
    import numcodecs
    import zstandard
    from aer_nc.core import digest
    from aer_nc.native import library_names
    from aer_nc import ncbridge as nc
    from aer_nc.validation import manifest_check

    out = args.out.resolve()
    if out.exists() and not args.resume:
        raise SystemExit(f"Output exists: {out}; use --resume only for the identical protocol")
    lib = nc.load_netcdf()
    netcdf_name = netcdf_library_path(lib)
    native = args.native_lib.resolve() if args.native_lib else None
    if native is None:
        for name in library_names():
            candidate = PROJECT_ROOT / "aer_nc" / name
            if candidate.is_file():
                native = candidate.resolve()
                break
    if native is not None and not native.is_file():
        raise SystemExit(f"Missing AER 5 native library: {native}")
    if args.engines and native is None:
        raise SystemExit("An explicit or source-tree AER 5 native library is required")
    v4_root = args.v4_root.resolve() if args.v4_root else None
    v4_native = args.v4_native_lib.resolve() if args.v4_native_lib else None
    if bool(v4_root) != bool(v4_native):
        raise SystemExit("--v4-root and --v4-native-lib must be supplied together")
    if v4_native and not v4_native.is_file():
        raise SystemExit(f"Missing AER 4 native library: {v4_native}")
    environment = {
        "protocol_version": PROTOCOL, "python": sys.version.split()[0], "platform": platform.platform(),
        "machine": platform.machine(), "processor": platform.processor(),
        "numpy": np.__version__, "zarr": zarr.__version__, "numcodecs": numcodecs.__version__,
        "zstandard": zstandard.__version__, "cpu_count": os.cpu_count(), "thread_count": args.threads,
        "blosc_threads": 1, "zarr_workers": 1, "tile": args.tile, "seed": args.seed,
        "time_chunks": args.time_chunks, "repeat": args.repeat, "engines": args.engines,
        "aer_extra_search": "gated", "search_statistics": "disabled during measured runs",
        "v4_enabled": bool(v4_root), "native_library_used": bool(native),
        "netcdf_library": {"name": netcdf_name.name,
                           "sha256": file_digest(netcdf_name)},
        "candidate_library": {"name": native.name, "sha256": file_digest(native)} if native else None,
        "v4_library": {"name": v4_native.name, "sha256": file_digest(v4_native)} if v4_native else None,
        "candidate_implementation_sha256": implementation_fingerprint(PROJECT_ROOT),
        "benchmark_tool_sha256": file_digest(Path(__file__).resolve()),
        "v4_implementation_sha256": implementation_fingerprint(v4_root) if v4_root else None,
        "cpu_frequency_control": "not controlled", "system_load_control": "not controlled",
        "os_cache": "not cleared; first access is process-first, not cold-disk",
        "run_order": "deterministic rotation by dataset and repeat",
        "netcdf_library_kind": type(lib).__name__,
        "command": "python tools/zarr_compare.py <verified-inputs> --out <fresh-output> [explicit per-version libraries]",
    }
    env_id = digest_bytes(environment)
    environment["environment_id"] = env_id
    environment_path = out / "environment.json"
    if args.resume and environment_path.exists():
        previous_environment = json.loads(environment_path.read_text(encoding="utf-8"))
        if previous_environment != environment:
            raise SystemExit("Resume refused: protocol arguments, implementation, libraries, or environment differ")
    configs = configurations(args.engines, args.time_chunks, bool(v4_root))
    previous_results = read_result_rows(out / "results.csv") if args.resume else []
    previous_attempts = read_result_rows(out / "attempts.csv") if args.resume else []
    results_by_id = {row["run_id"]: row for row in previous_results}
    if len(results_by_id) != len(previous_results):
        raise SystemExit("Resume refused: duplicate run_id in results.csv")
    attempts = list(previous_attempts)

    # Scan every input and construct every manifest before modifying any result.
    # This makes argument/input mismatches fail before a resumed run is changed.
    sources = [source.resolve() for source in args.inputs]
    names = [(source_scope(source) or {}).get("original_name", source.name) for source in sources]
    prepared = []
    manifests = []
    all_queries = {}
    query_root = out / "queries"
    for dataset_index, source in enumerate(sources):
        sha = digest(source)
        scope = source_scope(source)
        original_sha = scope.get("original_source_sha256") if scope else sha
        original_name = scope.get("original_name") if scope else source.name
        dataset = original_name if names.count(original_name) == 1 else f"{original_name}-{sha[:12]}"
        role = "fixed_width_subset" if scope else "complete_dataset"
        queries: list[dict] = []
        schema = None
        has_strings = False
        try:
            if not netcdf_signature(source):
                dataset_configs = [Config("AER-bytewise", "bytewise", engine="stream", refs="none")]
                role = "bytewise_original"
                logical = source.stat().st_size
                manifest = {
                    "dataset": dataset, "source_name": source.name, "source_sha256": sha,
                    "original_source_name": original_name, "original_source_sha256": original_sha,
                    "source_bytes": source.stat().st_size, "logical_bytes": logical,
                    "inclusion": "Bytewise original-file archive only", "exclusion_reason": None,
                    "variables": [], "omitted_variables": [],
                }
            else:
                dataset_configs = configs
                with nc.dataset(source) as (schema, links):
                    manifest_check(schema)
                    has_strings = any(v["type"] == 12 for v in schema["vars"])
                    if has_strings:
                        omitted = [nc.fullname(schema, v) for v in schema["vars"] if v["type"] == 12]
                        raise ValueError("raw NC_STRING input is not eligible for the paired matrix; "
                                         "run tools/fixed_width_subset.py first; omitted=" + repr(omitted))
                    queries = make_queries(schema, links, nc, args.tile, args.seed)
                    logical = sum(math.prod(v["shape"]) * nc.dtype(v["type"]).itemsize for v in schema["vars"])
                    variables = [
                        {"name": nc.fullname(schema, v), "type": v["type"], "shape": v["shape"],
                         "dimensions": axis_names(schema, v)} for v in schema["vars"]
                    ]
                    omitted_variables = scope.get("omitted_variables", []) if scope else []
                    manifest = {
                        "dataset": dataset, "source_name": source.name, "source_sha256": sha,
                        "original_source_name": original_name, "original_source_sha256": original_sha,
                        "source_bytes": source.stat().st_size, "logical_bytes": logical,
                        "variables": variables, "omitted_variables": omitted_variables,
                        "inclusion": ("both AER and Zarr use the identical verified fixed-width derived input"
                                      if scope else "complete fixed-width NetCDF dataset"),
                        "exclusion_reason": ("original NC_STRING variables were omitted before either encoder ran; see scope sidecar"
                                             if scope else None),
                    }
        except Exception as exc:
            dataset_configs = []
            role = "unsupported"
            logical = 0
            manifest = {"dataset": dataset, "source_name": source.name, "source_sha256": sha,
                        "original_source_name": original_name, "original_source_sha256": original_sha,
                        "source_bytes": source.stat().st_size, "logical_bytes": 0, "variables": [],
                        "inclusion": "unsupported", "exclusion_reason": repr(exc)}
        scope_identity = {"source_sha256": sha, "original_source_sha256": original_sha,
                          "variables": manifest.get("variables", []),
                          "omitted_variables": manifest.get("omitted_variables", []), "role": role}
        scope_sha = digest_bytes(scope_identity)
        query_sha = digest_bytes(queries)
        manifest.update(variable_scope_sha256=scope_sha, query_manifest_sha256=query_sha)
        query_path = query_root / f"{dataset_index}-{sha[:12]}.json"
        query_rel = query_path.relative_to(out).as_posix()
        query_entry = {"source_sha256": sha, "original_source_sha256": original_sha,
                       "variable_scope_sha256": scope_sha, "query_manifest_sha256": query_sha,
                       "seed": args.seed, "path": query_rel, "queries": queries}
        manifests.append(manifest)
        all_queries[dataset] = query_entry
        prepared.append({"source": source, "sha": sha, "original_sha": original_sha, "dataset": dataset,
                         "role": role, "configs": dataset_configs, "queries": queries, "schema": schema,
                         "scope_sha": scope_sha, "query_sha": query_sha, "query_path": query_path,
                         "query_rel": query_rel, "manifest": manifest})

    dataset_document = {"datasets": manifests}
    if args.resume:
        for path, expected in ((out / "dataset-manifest.json", dataset_document),
                               (out / "query-manifest.json", all_queries)):
            if path.exists() and json.loads(path.read_text(encoding="utf-8")) != expected:
                raise SystemExit(f"Resume refused: {path.name} differs from requested inputs or queries")

    out.mkdir(parents=True, exist_ok=True)
    (out / "logs").mkdir(exist_ok=True)
    query_root.mkdir(exist_ok=True)
    environment_path.write_text(json.dumps(environment, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for item in prepared:
        query_text = json.dumps(item["queries"], indent=2, ensure_ascii=False) + "\n"
        if item["query_path"].exists() and item["query_path"].read_text(encoding="utf-8") != query_text:
            raise SystemExit("Resume refused: existing query file differs")
        item["query_path"].write_text(query_text, encoding="utf-8")
    # Persist scan failures before any measured work, then retain them fail-closed.
    for item in prepared:
        if item["role"] != "unsupported":
            continue
        row = base_row(args, item["source"], item["sha"], item["dataset"], "unsupported",
                       Config("dataset-scan", "scan"), 0, env_id, item["scope_sha"], item["query_sha"],
                       item["original_sha"])
        row.update(status="unsupported", error=item["manifest"]["exclusion_reason"])
        results_by_id[row["run_id"]] = row
        if not any(old.get("run_id") == row["run_id"] for old in attempts):
            attempts.append(row)
    write_rows_atomic(out / "results.csv", list(results_by_id.values()))
    write_rows_atomic(out / "attempts.csv", attempts)

    for item in prepared:
        if item["role"] == "unsupported":
            continue
        source, sha, dataset = item["source"], item["sha"], item["dataset"]
        for rep in range(args.repeat):
            ordered = item["configs"][rep % len(item["configs"]):] + item["configs"][:rep % len(item["configs"])]
            for config in ordered:
                role = item["role"]
                prior = results_by_id.get(digest_bytes([PROTOCOL, dataset, sha, digest_bytes(config.identity(args.tile)),
                                                        rep, env_id, item["scope_sha"], item["query_sha"]]))
                attempt = max([int(row.get("attempt") or 0) for row in attempts
                               if row.get("run_id") == (prior or {}).get("run_id", "")] + [0]) + 1
                if prior:
                    attempt = max(attempt, int(prior.get("attempt") or 0) + 1)
                else:
                    attempt = 1
                row = base_row(args, source, sha, dataset, role, config, rep, env_id,
                               item["scope_sha"], item["query_sha"], item["original_sha"], attempt,
                               f"{prior['run_id']}:attempt{prior['attempt']}" if prior else "")
                run_id = row["run_id"]
                if prior and resumable_success(prior, out, item["queries"]):
                    print("resume skip", dataset, config.method, config.fill_policy, rep, flush=True)
                    continue
                # A prior crash can leave logs without a CSV row. Never overwrite them.
                while any((out / "logs" / f"{run_id}.attempt{attempt}{suffix}").exists()
                          for suffix in (".stdout", ".stderr", "-queries.jsonl")):
                    attempt += 1
                row["attempt"] = attempt
                dest = out / "artifacts" / run_id
                if dest.exists():
                    shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
                dest.parent.mkdir(exist_ok=True)
                temp = out / "tmp" / run_id
                if temp.exists():
                    shutil.rmtree(temp)
                temp.mkdir(parents=True)
                query_log = out / "logs" / f"{run_id}.attempt{attempt}-queries.jsonl"
                row["query_log"] = query_log.relative_to(out).as_posix()
                package_root = v4_root if config.family == "aer4" else PROJECT_ROOT
                expected_native = v4_native if config.family == "aer4" else native
                command = [
                    sys.executable, str(Path(__file__).resolve()), "--worker",
                    "--package-root", str(package_root), "--source", str(source), "--dest", str(dest),
                    "--temp", str(temp), "--queries", str(item["query_path"]), "--query-log", str(query_log),
                    "--method", config.method, "--family", config.family, "--engine", config.engine,
                    "--refs", config.refs, "--fill-policy", config.fill_policy,
                    "--time-chunk", str(config.time_chunk), "--tile", str(args.tile),
                    "--expected-native-lib", str(expected_native) if expected_native else "",
                ]
                child_env = os.environ.copy()
                for key in ("AER3_TILE_LIB", "AER4_TILE_LIB", "AER_SEARCH_STATS", "PYTHONPATH", "PYTHONHOME"):
                    child_env.pop(key, None)
                child_env["AER_EXTRA_SEARCH"] = "gated"
                child_env["AER_NETCDF_LIB"] = str(netcdf_name)
                if expected_native:
                    child_env["AER4_TILE_LIB"] = str(expected_native)
                print("run", dataset, config.method, config.time_chunk, config.fill_policy, rep,
                      "attempt", attempt, flush=True)
                process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                           text=True, encoding="utf-8", errors="replace", env=child_env)
                with PeakMonitor(process) as monitor:
                    stdout, stderr = process.communicate()
                (out / "logs" / f"{run_id}.attempt{attempt}.stdout").write_text(stdout, encoding="utf-8")
                (out / "logs" / f"{run_id}.attempt{attempt}.stderr").write_text(stderr, encoding="utf-8")
                try:
                    measured = json.loads(stdout.strip().splitlines()[-1])
                except Exception:
                    measured = {"status": "error", "error": f"worker exit {process.returncode}; no valid JSON result"}
                if process.returncode and measured.get("status") != "error":
                    measured = {"status": "error", "error": f"worker exit {process.returncode}"}
                row = finalize_row(row, measured, monitor.peak)
                results_by_id[run_id] = row
                attempts.append(row.copy())
                write_rows_atomic(out / "results.csv", list(results_by_id.values()))
                write_rows_atomic(out / "attempts.csv", attempts)
                if row["status"] == "ok" and not args.keep_archives:
                    if dest.is_dir():
                        shutil.rmtree(dest)
                    elif dest.exists():
                        dest.unlink()
                    shutil.rmtree(temp)
                if row["status"] != "ok" and args.fail_fast:
                    raise RuntimeError(row["error"])
        if digest(source) != sha:
            raise RuntimeError("Source changed during benchmark: " + source.name)
    (out / "dataset-manifest.json").write_text(json.dumps(dataset_document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "query-manifest.json").write_text(json.dumps(all_queries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "benchmark-raw.csv").write_bytes((out / "results.csv").read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--package-root", type=Path, default=PROJECT_ROOT, help=argparse.SUPPRESS)
    parser.add_argument("--source", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--dest", help=argparse.SUPPRESS)
    parser.add_argument("--temp", help=argparse.SUPPRESS)
    parser.add_argument("--queries", help=argparse.SUPPRESS)
    parser.add_argument("--query-log", help=argparse.SUPPRESS)
    parser.add_argument("--method", default="")
    parser.add_argument("--family", default="")
    parser.add_argument("--engine", default="")
    parser.add_argument("--refs", default="")
    parser.add_argument("--fill-policy", default="n/a")
    parser.add_argument("--time-chunk", type=int, default=1)
    parser.add_argument("inputs", nargs="*", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--tile", type=int, default=128, choices=[32, 64, 128, 256, 512])
    parser.add_argument("--time-chunks", nargs="+", type=int, default=[1, 4, 16])
    parser.add_argument("--engines", nargs="+", default=["aer", "fast", "balanced", "stream"])
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--v4-root", type=Path)
    parser.add_argument("--native-lib", type=Path)
    parser.add_argument("--v4-native-lib", type=Path)
    parser.add_argument("--expected-native-lib", help=argparse.SUPPRESS)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--keep-archives", action="store_true")
    parser.add_argument("--fail-fast", action="store_true")
    args = parser.parse_args()
    if args.worker:
        worker(args)
        return
    if not args.inputs or args.out is None:
        parser.error("inputs and --out are required")
    if min([*args.time_chunks, args.repeat, args.threads]) < 1:
        parser.error("positive repeat, thread and time-chunk counts required")
    if args.threads != 1:
        parser.error("this protocol currently supports the fixed single-thread baseline only")
    if args.v4_root and not (args.v4_root / "aer_nc" / "core.py").is_file():
        parser.error("--v4-root must point to the AER-NC 4.0.0 source root")
    run_parent(args)


if __name__ == "__main__":
    main()

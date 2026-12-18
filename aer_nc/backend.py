"""Lazy read-only xarray backend. One NetCDF group per Dataset."""

import base64
import threading

import numpy as np
import xarray as xr
from xarray.backends import BackendArray, BackendEntrypoint
from xarray.core import indexing

from .core import MAGIC, Reader, nc, need


def text(b):
    if b is None:
        return None
    try:
        return b.decode("utf8")
    except UnicodeDecodeError:
        return b


def attributes(attrs):
    result = {}
    for name, t, n, s in attrs:
        raw = base64.b64decode(s)
        if t == 2:
            value = text(raw)
            # Match netCDF4-python's xarray-facing text-attribute adaptation while
            # Reader continues to expose and verify the exact stored NC_CHAR bytes.
            if isinstance(value, str):
                value = value.rstrip("\x00")
            elif isinstance(value, bytes):
                value = value.rstrip(b"\x00")
        else:
            a = (
                [text(x) for x in nc.stringlist(raw, n)]
                if t == 12
                else np.frombuffer(raw, nc.dtype(t))
            )
            value = a[0] if n == 1 else a
        result[name] = value
    return result


class Lazy(BackendArray):
    def __init__(self, r, lock, name, v):
        self.r = r
        self.lock = lock
        self.name = name
        self.shape = tuple(v["shape"])
        self.t = v["type"]
        self.dtype = np.dtype(object) if self.t == 12 else nc.dtype(self.t)

    def __getitem__(self, key):
        return indexing.explicit_indexing_adapter(
            key, self.shape, indexing.IndexingSupport.BASIC, self._read
        )

    def _read(self, key):
        spans = []
        subset = []
        for k, n in zip(key, self.shape):
            if isinstance(k, slice):
                a, b, d = k.indices(n)
                seq = range(a, b, d)
                if not seq:
                    spans.append(slice(0, 0))
                else:
                    spans.append(slice(min(seq[0], seq[-1]), max(seq[0], seq[-1]) + 1))
                subset.append(slice(None, None, d))
            else:
                i = int(k)
                i = i + n if i < 0 else i
                if i < 0 or i >= n:
                    raise IndexError(i)
                spans.append(slice(i, i + 1))
                subset.append(0)
        with self.lock:
            a = self.r.read(self.name, spans)
        if self.t == 12:
            a = np.array([text(s) for s in a.flat], dtype=object).reshape(a.shape)
        return a[tuple(subset)] if subset else a


class AERBackend(BackendEntrypoint):
    open_dataset_parameters = (
        "filename_or_obj",
        "drop_variables",
        "group",
        "mask_and_scale",
        "decode_times",
        "decode_timedelta",
        "decode_coords",
        "concat_characters",
        "use_cftime",
    )
    description = "AER-NC revisions 1–4 · compact (体积模式) NetCDF arrays"

    def guess_can_open(self, filename_or_obj):
        try:
            with open(filename_or_obj, "rb") as f:
                return f.read(8) == MAGIC
        except (OSError, TypeError):
            return False

    def open_dataset(
        self,
        filename_or_obj,
        *,
        drop_variables=None,
        group=None,
        mask_and_scale=True,
        decode_times=True,
        decode_timedelta=None,
        decode_coords=True,
        concat_characters=True,
        use_cftime=None,
    ):
        r = Reader(filename_or_obj)
        try:
            need(r.mode == "compact", "bytewise archive: unpack first")
            lock = threading.RLock()
            groups = r.schema["groups"]
            names = [""]
            for g in groups[1:]:
                names.append((names[g["parent"]] + "/" + g["name"]).strip("/"))
            gi = names.index((group or "").strip("/"))
            drop = (
                {drop_variables}
                if isinstance(drop_variables, str)
                else set(drop_variables or [])
            )
            vars = {}
            seen = {}
            for name, (vi, _, _) in r.map.items():
                v = r.schema["vars"][vi]
                if v["g"] != gi or v["name"] in drop:
                    continue
                dims = []
                for g, j in v["dims"]:
                    d = groups[g]["dims"][j][0]
                    need(
                        seen.setdefault(d, (g, j)) == (g, j),
                        "shadowed axis, use Reader",
                    )
                    dims.append(d)
                data = indexing.LazilyIndexedArray(Lazy(r, lock, name, v))
                vars[v["name"]] = xr.Variable(dims, data, attrs=attributes(v["attrs"]))
            raw = xr.Dataset(vars, attrs=attributes(groups[gi]["attrs"]))
            kwargs = dict(
                mask_and_scale=mask_and_scale,
                decode_times=decode_times,
                decode_timedelta=decode_timedelta,
                decode_coords=decode_coords,
                concat_characters=concat_characters,
            )
            if use_cftime is not None:
                kwargs["use_cftime"] = use_cftime
            result = xr.decode_cf(raw, **kwargs)
            result.set_close(r.close)
            return result
        except BaseException:
            r.close()
            raise

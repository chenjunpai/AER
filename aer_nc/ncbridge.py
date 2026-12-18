"""Typed, unscaled NetCDF I/O. NetCDF-C is loaded lazily, never auto-unpacks CF values."""

import base64
import ctypes as C
import ctypes.util
import math
import os
import struct
import sys
from contextlib import contextmanager
from pathlib import Path

import numpy as np

I, S, P, B = C.c_int, C.c_size_t, C.c_void_p, C.byref
TYPES = {
    1: "i1",
    2: "S1",
    3: "i2",
    4: "i4",
    5: "f4",
    6: "f8",
    7: "u1",
    8: "u2",
    9: "u4",
    10: "i8",
    11: "u8",
    12: "string",
}
FLAGS = {1: 0, 2: 512, 3: 4096, 4: 4096 | 256, 5: 32}
LIB = None


def need(x, msg="invalid input"):
    if not x:
        raise ValueError(msg)


def netcdf_candidates():
    """Return trusted NetCDF-C locations without loading arbitrary DLL directories."""
    explicit = os.getenv("AER_NETCDF_LIB")
    if explicit:
        return [explicit]
    candidates = [C.util.find_library("netcdf")]
    roots = []
    try:
        import netCDF4
    except ImportError:
        pass
    else:
        package = Path(netCDF4.__file__).resolve().parent
        roots.extend((package, package / ".libs", package.parent / "netCDF4.libs"))
    roots.extend((Path(sys.prefix) / "lib", Path(sys.prefix) / "Library" / "bin"))
    # Auditwheel gives bundled libraries names such as libnetcdf-<hash>.so.22.
    patterns = ("*netcdf*.dll", "libnetcdf*.so*", "libnetcdf*.dylib")
    for root in roots:
        if root.is_dir():
            for pattern in patterns:
                candidates.extend(str(path) for path in sorted(root.glob(pattern)))
    return list(dict.fromkeys(path for path in candidates if path))


def load_netcdf():
    errors = []
    for path in netcdf_candidates():
        try:
            lib = C.CDLL(path)
            lib.nc_open
        except (OSError, AttributeError) as exc:
            errors.append(f"{path}: {exc}")
            continue
        lib.nc_strerror.restype = C.c_char_p
        return lib
    detail = "; ".join(errors[-3:])
    raise RuntimeError(
        "Install NetCDF-C or netCDF4, or set AER_NETCDF_LIB"
        + (f" (last loader errors: {detail})" if detail else "")
    )


def call(key, *args):
    global LIB
    if LIB is None:
        LIB = load_netcdf()
    r = getattr(LIB, "nc_" + key)(*args)
    if r:
        raise ValueError(key + ": " + LIB.nc_strerror(r).decode(errors="replace"))


def stringpack(seq):
    return b"".join(
        struct.pack("<i", -1 if b is None else len(b)) + (b or b"") for b in seq
    )


def stringlist(buf, n):
    p = 0
    out = []
    for _ in range(n):
        l = struct.unpack_from("<i", buf, p)[0]
        p += 4
        need(-1 <= l <= len(buf) - p, "invalid string length")
        if l > 0:
            need(b"\0" not in buf[p : p + l], "embedded NUL in NC_STRING")
        out.append(None if l < 0 else buf[p : p + l])
        p += max(0, l)
    need(p == len(buf), "invalid string count")
    return out


def dtype(t):
    need(t in TYPES and t != 12, "unknown numeric/char type")
    return np.dtype("<" + TYPES[t])


def getraw(key, args, t, n):
    need(t in TYPES, "user-defined types require --mode bytewise")
    if t == 12:
        a = (C.c_char_p * n)()
        call(key, *args, a)
        try:
            return stringpack(a)
        finally:
            call("free_string", S(n), a)
    a = np.empty(n, dtype(t).newbyteorder("="))
    call(key, *args, P(a.ctypes.data))
    return a.astype(dtype(t), copy=False).tobytes()


def putraw(key, args, t, n, buf):
    if t == 12:
        a = (C.c_char_p * n)(*stringlist(buf, n))
        call(key, *args, a)
    else:
        need(len(buf) == n * dtype(t).itemsize, "invalid value size")
        a = np.frombuffer(buf, dtype(t)).astype(dtype(t).newbyteorder("="), copy=False)
        call(key, *args, P(a.ctypes.data))


def namebytes(s):
    b = s.encode()
    need(0 < len(b) <= 256 and b"\0" not in b and b"/" not in b, "invalid name")
    return b


def attrs(g, v, num):
    out = []
    for j in range(num):
        name = C.create_string_buffer(257)
        t = I()
        n = S()
        call("inq_attname", g, v, j, name)
        call("inq_att", g, v, name, B(t), B(n))
        raw = getraw("get_att", (g, v, name), t.value, n.value)
        out.append(
            [name.value.decode(), t.value, n.value, base64.b64encode(raw).decode()]
        )
    return out


def writeattrs(g, v, items):
    for k, t, n, s in items:
        buf = base64.b64decode(s, validate=True)
        need(0 <= n <= len(buf), "invalid attribute length")
        putraw("put_att", (g, v, namebytes(k), t, S(n)), t, n, buf)


def ids(key, g, *args):
    n = I()
    call(key, g, B(n), None, *args)
    vals = (I * n.value)()
    call(key, g, B(n), vals, *args)
    return list(vals)


def scan(n):
    fmt = I()
    call("inq_format", n, B(fmt))
    need(fmt.value in FLAGS)
    groups = []
    vars = []
    links = []

    def visit(g, parent, name, scope):
        i = len(groups)
        scope = dict(scope)
        nd = I()
        nv = I()
        na = I()
        call("inq", g, B(nd), B(nv), B(na), None)
        if fmt.value == 3:
            need(not ids("inq_typeids", g), "custom types require --mode bytewise")
        unlimited = set(ids("inq_unlimdims", g))
        dims = []
        for d in ids("inq_dimids", g, 0):
            buf = C.create_string_buffer(257)
            z = S()
            call("inq_dim", g, d, buf, B(z))
            scope[d] = (i, len(dims), z.value)
            dims.append([buf.value.decode(), z.value, d in unlimited])
        groups.append(
            dict(parent=parent, name=name, dims=dims, attrs=attrs(g, -1, na.value))
        )
        for v in range(nv.value):
            typ = I()
            rank = I()
            na = I()
            buf = C.create_string_buffer(257)
            call("inq_var", g, v, buf, B(typ), B(rank), None, B(na))
            need(
                typ.value in TYPES and rank.value <= 32,
                "unsupported type or rank, use --mode bytewise",
            )
            ds = (I * rank.value)()
            if rank.value:
                call("inq_vardimid", g, v, ds)
            vv = dict(
                g=i,
                name=buf.value.decode(),
                type=typ.value,
                dims=[list(scope[d][:2]) for d in ds],
                shape=[scope[d][2] for d in ds],
                attrs=attrs(g, v, na.value),
            )
            vars.append(vv)
            links.append((g, v))
        if fmt.value == 3:
            for sub in ids("inq_grps", g):
                buf = C.create_string_buffer(257)
                call("inq_grpname", sub, buf)
                visit(sub, i, buf.value.decode(), scope)

    visit(n, None, "", {})
    return dict(format=fmt.value, groups=groups, vars=vars), links


def create(n, schema, tile=None):
    links = []
    gs = []
    dims = {}
    for i, grp in enumerate(schema["groups"]):
        if not i:
            g = n
        else:
            x = I()
            call("def_grp", gs[grp["parent"]], namebytes(grp["name"]), B(x))
            g = x.value
        gs.append(g)
        writeattrs(g, -1, grp["attrs"])
        for j, (name, num, unlim) in enumerate(grp["dims"]):
            d = I()
            call("def_dim", g, namebytes(name), S(0 if unlim else num), B(d))
            dims[i, j] = d.value
    for v in schema["vars"]:
        g = gs[v["g"]]
        vid = I()
        t = v["type"]
        need(t in TYPES)
        ds = (I * len(v["dims"]))(*(dims[tuple(x)] for x in v["dims"]))
        call("def_var", g, namebytes(v["name"]), t, len(ds), ds, B(vid))
        writeattrs(g, vid.value, v["attrs"])
        if (
            schema["format"] in (3, 4)
            and len(ds)
            and t != 12
            and math.prod(v["shape"]) >= 1024
        ):
            if tile is not None:
                shape = v["shape"]
                chunks = ([min(65536, shape[0])] if len(shape) == 1 else
                          [1]*(len(shape)-2) + [min(tile, x) for x in shape[-2:]])
                call("def_var_chunking", g, vid.value, 0, (S*len(chunks))(*chunks))
            call("def_var_deflate", g, vid.value, 1, 1, 2)
        links.append((g, vid.value))
    call("enddef", n)
    return links


@contextmanager
def dataset(path, schema=None, *, tile=None):
    n = I()
    if schema is None:
        call("open", os.fsencode(path), 0, B(n))
    else:
        call("create", os.fsencode(path), FLAGS[schema["format"]] | 4, B(n))
    try:
        if schema is None:
            yield scan(n.value)
        else:
            yield create(n.value, schema, tile)
    finally:
        call("close", n.value)


def slab(link, t, start, shape, buf=None):
    args = (*link, (S * len(start))(*start), (S * len(shape))(*shape))
    if buf is None:
        return getraw("get_vara", args, t, math.prod(shape))
    putraw("put_vara", args, t, math.prod(shape), buf)


def fullname(schema, v):
    i = v["g"]
    parts = [v["name"]]
    while i:
        g = schema["groups"][i]
        parts.append(g["name"])
        i = g["parent"]
    return "/" + "/".join(reversed(parts))


def retire(link, fmt):
    """Release a completed HDF5 variable's cache before scanning the next one."""
    if fmt in (3, 4) and hasattr(LIB, "nc_set_var_chunk_cache"):
        call("set_var_chunk_cache", *link, S(1024), S(1), C.c_float(0.75))

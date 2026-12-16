"""Lab archive for byte-for-byte HDF5 replay sidecar.
Trusted inputs only. Raw bytes or the input NC itself are never needed at decode time.
"""

import argparse
import ctypes as C
import ctypes.util
import hashlib
import json
import struct
import zlib
from pathlib import Path

import numpy as np
import zstandard as zs

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aer_nc import Reader
from aer_nc.core import fresh
from aer_nc.ncbridge import need


PREFIX = struct.Struct("<8sQ32s")
MAGIC = b"AERH5R03"
Z = zs.ZstdCompressor(level=13, write_checksum=True)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def deflate(raw, level, engine):
    if engine == "python":
        return zlib.compress(raw, level)
    lib = C.CDLL(C.util.find_library("z") or "libz.so.1")
    lib.compressBound.restype = C.c_ulong
    size = C.c_ulong(lib.compressBound(C.c_ulong(len(raw))))
    out = C.create_string_buffer(size.value)
    need(lib.compress2(out, C.byref(size), raw, C.c_ulong(len(raw)), level) == 0)
    return out.raw[: size.value]


def replay(raw, level, size, h, engine):
    for method in ("system", "python") if engine == "auto" else (engine,):
        try:
            b = deflate(raw, level, method)
        except (ValueError, OSError, AttributeError):
            continue
        if len(b) == size and sha(b) == h:
            return b
    raise ValueError(
        "DEFLATE stream differs: require compatible zlib, e.g. stock 1.3.1; no file committed"
    )


def plan(src, arc):
    import h5py

    inp = src.read_bytes()
    spans = []
    with Reader(arc) as r, h5py.File(src, "r") as hf:
        need(
            r.mode == "compact" and r.doc["source_sha256"] == sha(inp),
            "wrong compact source",
        )
        r.verify()

        def scan(path, a):
            if (
                not isinstance(a, h5py.Dataset)
                or not a.chunks
                or a.compression != "gzip"
                or a.dtype.kind not in "iuf"
                or a.dtype.itemsize > 8
            ):
                return
            if "/" + path not in r.map or a.fletcher32 or a.scaleoffset is not None:
                return
            field = r.read(path)
            for j in range(a.id.get_num_chunks()):
                info = a.id.get_chunk_info(j)
                start = info.chunk_offset
                if (
                    info.filter_mask
                    or not info.size
                    or info.size < 1024
                    or any(x + n > l for x, n, l in zip(start, a.chunks, a.shape))
                ):
                    continue
                sl = tuple(slice(x, x + n) for x, n in zip(start, a.chunks))
                raw = field[sl].astype(a.dtype, copy=False).tobytes()
                if a.shuffle:
                    raw = (
                        np.frombuffer(raw, "u1")
                        .reshape(-1, a.dtype.itemsize)
                        .T.tobytes()
                    )
                b = inp[info.byte_offset : info.byte_offset + info.size]
                if zlib.decompress(b) != raw:
                    continue
                try:
                    replay(raw, a.compression_opts, len(b), sha(b), "auto")
                except ValueError:
                    continue
                spans.append(
                    (
                        info.byte_offset,
                        len(b),
                        path,
                        start,
                        a.chunks,
                        a.dtype.str,
                        a.shuffle,
                        a.compression_opts,
                        sha(b),
                    )
                )

        hf.visititems(scan)
    rest = []
    end = 0
    for off, n, *_ in sorted(spans):
        need(off >= end)
        rest.append(inp[end:off])
        end = off + n
    rest.append(inp[end:])
    return dict(size=len(inp), hash=sha(inp), chunks=sorted(spans)), b"".join(rest)


def build_nc(r, info, rest, engine):
    p = 0
    data = bytearray()
    last = None
    for off, n, path, start, shape, dt, shuffle, level, h in info["chunks"]:
        if last != path:
            field = r.read(path)
        last = path
        gap = off - len(data)
        need(0 <= gap <= len(rest) - p)
        data += rest[p : p + gap]
        p += gap
        d = np.dtype(dt)
        need(d.kind in "fiu" and d.itemsize <= 8)
        sl = tuple(slice(x, x + y) for x, y in zip(start, shape))
        raw = field[sl].astype(d, copy=False).tobytes()
        if shuffle:
            raw = np.frombuffer(raw, "u1").reshape(-1, d.itemsize).T.tobytes()
        data += replay(raw, level, n, h, engine)
    data += rest[p:]
    need(len(data) == info["size"] and sha(data) == info["hash"], "NC sha256 mismatch")
    return bytes(data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(
        description="Experimental HDF5 replay sidecar for trusted files"
    )
    p.add_argument("op", choices=("create", "restore"))
    p.add_argument("compact", type=Path)
    p.add_argument("sidecar", type=Path)
    p.add_argument("nc", type=Path)
    p.add_argument("--zlib", choices=("auto", "python", "system"), default="auto")
    args = p.parse_args()
    if args.op == "create":
        info, rest = plan(args.nc, args.compact)
        meta = json.dumps(info, separators=(",", ":")).encode()
        body = Z.compress(struct.pack("<Q", len(meta)) + meta + rest)
        with Reader(args.compact) as r:
            build_nc(r, info, rest, args.zlib)
        with fresh(args.sidecar) as tmp:
            tmp.write_bytes(
                PREFIX.pack(MAGIC, len(body), hashlib.sha256(body).digest()) + body
            )
    else:
        blob = args.sidecar.read_bytes()
        magic, size, digest = PREFIX.unpack_from(blob)
        body = blob[PREFIX.size :]
        need(
            magic == MAGIC
            and size == len(body)
            and hashlib.sha256(body).digest() == digest
        )
        data = zs.ZstdDecompressor().decompress(body, allow_extra_data=False)
        end = 8 + struct.unpack_from("<Q", data)[0]
        info = json.loads(data[8:end])
        with Reader(args.compact) as r, fresh(args.nc) as tmp:
            need(r.mode == "compact" and r.doc["source_sha256"] == info["hash"])
            tmp.write_bytes(build_nc(r, info, data[end:], args.zlib))
    print(
        args.op,
        "chunks",
        len(info["chunks"]),
        "sidecar",
        args.sidecar.stat().st_size,
        "source SHA-256",
        info["hash"],
    )

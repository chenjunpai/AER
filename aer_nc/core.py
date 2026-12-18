"""AER-NC. Lossless scientific data or the original file bytes. See README.md."""

import argparse
import hashlib
import json
import math
import os
import struct
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import zstandard as zs

from ._version import __version__
from . import ncbridge as nc
from .modes import MODES, PROFILES, WIRE, normalize_mode
from .ncbridge import need
from .native import library_names
from .transform import LIMIT, choose, compress, invert, zread
from .validation import manifest_check, parse, record, typesize

from .pages import HEADER, MAGIC, Index
hashb = lambda b: hashlib.sha256(b).hexdigest()


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for buf in iter(lambda: f.read(1 << 20), b""):
            h.update(buf)
    return h.hexdigest()


def layout(shape, tile):
    if not shape:
        yield (), (), True
        return
    if not all(shape):
        return
    if len(shape) == 1:
        for a in range(0, shape[0], 65536):
            yield (a,), (min(65536, shape[0] - a),), True
        return
    h, w = shape[-2:]
    for a in range(0, h, tile):
        for b in range(0, w, tile):
            # Last leading axis moves fastest. Start each series at an independent tile.
            for idx in np.ndindex(tuple(shape[:-2])):
                yield (
                    idx + (a, b),
                    (1,) * len(idx) + (min(tile, h - a), min(tile, w - b)),
                    not idx or idx[-1] % 6 == 0,
                )


def tm_axis(v, s):
    if len(v["shape"]) < 3:
        return False
    g, d = v["dims"][-3]
    return s["groups"][g]["dims"][d][0].lower() in (
        "time",
        "valid_time",
        "t",
        "datetime",
    )


def compare_schema(a, b):
    # Attribute order is not semantic. Preserve every typed attribute and all dimension references.
    def norm(s):
        return {
            **s,
            **{
                key: [{**g, "attrs": sorted(g["attrs"])} for g in s[key]]
                for key in ("groups", "vars")
            },
        }

    need(norm(a) == norm(b), "schema or attribute mismatch")


@contextmanager
def fresh(out):
    out = Path(out)
    if out.exists():
        raise FileExistsError(str(out))
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        tmp = Path(folder) / "result"
        yield tmp
        os.link(tmp, out)  # atomic creation, never clobbers an existing result


RECORD = {2: struct.Struct("<IIB32s32s"), 3: struct.Struct("<IIB32s32sH")}
ENGINES = ("aer", "portable", "auto", "fast", "balanced", "stream", "v2", "lattice", "plain")


def directory(doc, offset, revision=3):
    meta = {k: v for k, v in doc.items() if k != "records"}
    j = json.dumps(
        meta, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()
    data = bytearray(struct.pack("<I", len(j)) + j)
    for off, size, n, tag, a, b, back in doc["records"]:
        data.extend(
            RECORD[revision].pack(
                size,
                n,
                ord(tag),
                bytes.fromhex(a),
                bytes.fromhex(b),
                *([back] if revision == 3 else []),
            )
        )
    need(len(data) <= LIMIT, "directory too large")
    z = compress(data)
    pre = HEADER.pack(
        MAGIC,
        revision,
        PROFILES.index(doc["profile"]),
        offset,
        len(z),
        len(data),
        bytes(32),
    )[:32]
    return pre + hashlib.sha256(pre + z).digest(), z


def parse_binary(data, version):
    j = struct.unpack_from("<I", data)[0]
    fmt = RECORD[version]
    need(j <= len(data) - 4 and (len(data) - 4 - j) % fmt.size == 0)
    doc = parse(data[4 : 4 + j], binary=True)
    pos = 64
    for size, n, tag, a, b, *delta in fmt.iter_unpack(memoryview(data)[4 + j :]):
        back = delta[0] if version == 3 else int(chr(tag) in ("T", "D"))
        doc["records"].append([pos, size, n, chr(tag), a.hex(), b.hex(), back])
        pos += size
    return doc


def candidates(v, s, start, policy):
    if v["type"] in (2, 12) or policy == "none":
        return
    stride = 1
    for d in range(len(start) - 3, -1, -1):
        if stride > 256:
            break
        g, j = v["dims"][d]
        axis = s["groups"][g]["dims"][j][0].lower()
        temporal = axis in ("time", "valid_time", "datetime", "t")
        vertical = axis in (
            "pressure_level",
            "level",
            "lev",
            "plev",
            "isobaricinhpa",
            "height",
            "depth",
            "altitude",
        )
        if start[d] and (
            policy == "all"
            or (temporal and policy in ("auto", "time"))
            or (vertical and policy in ("auto", "level"))
        ):
            yield stride
        stride *= v["shape"][d]


def plan(src, tile=128):
    """Count blocks from the schema only. Never reads array payloads."""
    from .pages import CAP, ROW, ENTRY, count, metadata
    need(tile in (32,64,128,256,512))
    with nc.dataset(src) as (s, _):
        manifest_check(s)
        total = sum(count(v["shape"], tile) for v in s["vars"])
        n = Path(src).stat().st_size
        j = len(metadata(dict(profile="science", source_size=n, source_sha256="0"*64,
                              tile=tile, schema=s)))
        old = 4+j+ROW.size*total
        paged = total > CAP or old > LIMIT
        pages = (total+CAP-1)//CAP if paged else 0
        size = 12+j+pages*ENTRY.size if paged else old
        return dict(format=s["format"], source_bytes=n, tile=tile, blocks=total,
                    old_directory_bytes=old, old_limit_exceeded=old>LIMIT,
                    external_pages=pages, root_bytes=size, root_fits=size<=LIMIT)


def pack(src, target, mode="compact", engine="auto", tile=128, refs="auto",
         *, check="stream", progress=0):
    """Write revision 4, or a legacy revision 2 file with the explicit v2 engine."""
    from . import words
    from .pages import Writer, count
    from contextlib import ExitStack
    mode = normalize_mode(mode)
    need(refs in ("auto", "all", "none", "level", "time"))
    need(check in ("stream", "export") and progress >= 0)
    revision = 2 if engine == "v2" else 4
    src = Path(src)
    need(engine in ENGINES and tile in (32, 64, 128, 256, 512))
    if engine == "auto":
        engine = ("aer" if os.getenv("AER4_TILE_LIB") or os.getenv("AER3_TILE_LIB")
                  or any(Path(__file__).with_name(name).is_file()
                         for name in library_names())
                  else "portable")
    if mode == "compact" and engine not in ("portable", "stream"):
        try:
            from . import codec
            need(callable(codec.encode), "native encoder")
        except OSError as exc:
            raise RuntimeError("Run make first or use --engine portable") from exc
    if progress:
        print("Computing source SHA-256", file=sys.stderr, flush=True)
    doc = dict(profile=WIRE[mode], source_size=src.stat().st_size,
               source_sha256=digest(src), tile=tile, records=[])
    with fresh(target) as tmp:
        with tmp.open("xb") as out, ExitStack() as stack:
            if revision == 4:
                writer = stack.enter_context(Writer(out, tmp.parent))
            else:
                out.write(bytes(64))
            i = 0

            def emit(raw, t, shape, opts, same=None):
                nonlocal i
                need(0 < len(raw) <= LIMIT, "slab too large, use --mode bytewise")
                back = depth = 0
                prev = None
                b = words.constant(raw, t) if revision == 4 else None
                if b is None and same:
                    back, prev, level = same
                    depth = level+1
                    b = b"K"
                if b is None:
                    grid = []
                    b = choose(raw, t, shape, None, engine, grid=grid)
                    word = (revision == 4 and t not in (0,2,12) and len(shape) >= 2
                            and len(raw) >= 64)
                    extra = word and (engine == "stream" or b[:1] in (b"Z", b"S", b"R"))
                    if extra and (t in (5,6) or engine in ("portable","stream") or
                                  nc.dtype(t).itemsize > 4):
                        b = words.offer_word(raw,t,shape,None,engine,b)
                    for distance, source, level in opts:
                        if t in (5,6) and engine != "stream":
                            candidate = choose(raw, t, shape, source, engine, delta_only=True, grid=grid)
                            if len(candidate) < len(b) and candidate[:1] in (b"T", b"D"):
                                b, back, prev, depth = candidate, distance, source, level+1
                        if word and (extra or t not in (5,6)):
                            candidate = words.offer_word(raw,t,shape,source,engine,b)
                            if len(candidate) < len(b):
                                b, back, prev, depth = candidate, distance, source, level+1
                need(invert(b, len(raw), t, shape, prev, revision=revision) == raw,
                     "codec roundtrip failed")
                if revision == 4:
                    writer.emit(b, len(raw), hashlib.sha256(raw).digest(), back)
                else:
                    doc["records"].append([out.tell(), len(b), len(raw), chr(b[0]),
                                           hashb(raw), hashb(b), back])
                    out.write(b)
                i += 1
                if progress and (i % progress == 0 or i == total):
                    print(f"{i}/{total} blocks, {out.tell()-64} payload bytes", file=sys.stderr, flush=True)
                return depth

            if mode == "bytewise":
                total = (doc["source_size"] + (4<<20)-1) // (4<<20)
                with src.open("rb") as f:
                    for raw in iter(lambda: f.read(4 << 20), b""):
                        emit(raw, 0, (), [])
            else:
                with nc.dataset(src) as (s, links):
                    manifest_check(s)
                    doc["schema"] = s
                    total = sum(count(v["shape"], tile) for v in s["vars"])
                    from .pages import CAP, ROW, ENTRY, metadata
                    header_size = 4 + len(metadata(doc))
                    legacy_size = header_size + total * RECORD[2].size
                    if revision == 2:
                        need(legacy_size <= LIMIT, "v2 directory exceeds 64 MiB, use revision 4")
                    elif total > CAP or header_size + total*ROW.size > LIMIT:
                        need(header_size + 8 + ENTRY.size*((total+CAP-1)//CAP) <= LIMIT,
                             "metadata and page table exceed 64 MiB root")
                    for v, link in zip(s["vars"], links):
                        cache = {}
                        t = v["type"]
                        keep = len(v["shape"]) > 2 and t not in (2,12) and refs != "none"
                        for start, shape, key in layout(v["shape"], tile):
                            raw = nc.slab(link, t, start, shape)
                            distances = (([1] if not key and tm_axis(v,s) and t in (5,6) else [])
                                         if revision == 2 else candidates(v,s,start,refs))
                            opts, same = [], None
                            for d in distances:
                                if i-d not in cache:
                                    continue
                                source, level, origin = cache[i-d]
                                if revision == 4 and source == raw and origin in cache:
                                    anchor, lev, _ = cache[origin]
                                    if lev < 7 and i-origin <= 256:
                                        # A copy may skip steps on one axis, never turn a corner.
                                        if i-origin == d or (d == 1 and i-origin <= start[-3]):
                                            same = (i-origin,anchor,lev)
                                            break
                                if level < 7:
                                    opts.append((d,source,level))
                            depth = emit(raw,t,shape,opts,same)
                            if keep:
                                j = i-1
                                origin = j-same[0] if same and depth else j
                                cache[j] = (raw,depth,origin)
                                cache.pop(j-256,None)
                        nc.retire(link,s["format"])
            if revision == 4:
                writer.finish(doc)
            else:
                head,z = directory(doc,out.tell(),revision)
                out.write(z)
                out.seek(0)
                out.write(head)
        if progress:
            print("Rechecking source SHA-256 and verifying archive", file=sys.stderr, flush=True)
        need(digest(src) == doc["source_sha256"], "source changed during encoding")
        with Reader(tmp) as rd:
            if mode == "compact" and check == "export":
                rd.unpack(tmp.parent / "roundtrip.nc")
            else:
                rd.verify()


class Reader:
    def __init__(self, path):
        self.f = open(path, "rb")
        try:
            self._load()
        except BaseException:
            self.f.close()
            raise

    def __enter__(self):
        return self

    def close(self):
        self.f.close()

    def __exit__(self, *args):
        self.close()

    def _load(self):
        f = self.f
        magic, v, m, pos, n, u, h = HEADER.unpack(f.read(HEADER.size))
        self.revision = v
        need(
            (magic == MAGIC and v in (1, 2, 3, 4) or magic == b"AXLAB\r\n\x1a" and v == 1)
            and m in (0, 1),
            "unsupported archive",
        )
        need(
            HEADER.size <= pos
            and n <= LIMIT + 1048576
            and pos + n == os.fstat(f.fileno()).st_size
        )
        f.seek(pos)
        b = f.read(n)
        f.seek(0)
        need(
            hashlib.sha256((f.read(32) if v > 1 else b"") + b).digest() == h,
            "directory digest mismatch",
        )
        data = zread(b, u)
        if v == 4:
            Index(self, m, pos, data)
            return
        if v == 1:
            d = parse(data)
            for r in d["records"]:
                need(len(r) == 6)
                r.append(int(r[3] in ("T", "D")))
        else:
            d = parse_binary(data, v)
        self.doc = d
        self.mode = MODES[m]
        self.tile = d["tile"]
        need(
            d["profile"] == PROFILES[m]
            and self.tile in (32, 64, 128, 256, 512)
        )
        self.rec = d["records"]
        end = HEADER.size
        for off, size, raw, tag, a, c, back in self.rec:
            need(
                isinstance(tag, str)
                and (1 <= back <= 256 if tag in ("T", "D") else back == 0),
                "reference distance",
            )
            record(off, size, raw, tag, a, c)
            need(
                off == end
                and 1 <= size <= raw + 1
                and 1 <= raw <= LIMIT
                and len(tag) == 1
            )
            end += size
        need(end == pos)
        self.map = {}
        self.blocks = []
        self.depth = []
        if m:
            need(sum(r[2] for r in self.rec) == d["source_size"])
            for i, r in enumerate(self.rec):
                need(r[3] in ("Z", "R") and r[2] <= 4 << 20)
                self.blocks.append((None, (), (), None))
            return
        s = self.schema = d["schema"]
        manifest_check(s)
        for vi, v in enumerate(s["vars"]):
            name = nc.fullname(s, v)
            need(name not in self.map)
            first = len(self.blocks)
            t = v["type"]
            for start, sh, key in layout(v["shape"], self.tile):
                i = len(self.blocks)
                need(i < len(self.rec))
                tag = self.rec[i][3]
                dep = tag in ("T", "D")
                parent = None
                depth = 0
                if dep:
                    parent = i - self.rec[i][6]
                    need(parent >= first, "invalid parent")
                    prior = self.blocks[parent][1]
                    if self.revision < 3:
                        need(not key and tm_axis(v, s))
                    need(
                        start[-2:] == prior[-2:]
                        and sorted(a - b for a, b in zip(start, prior))
                        == [0] * (len(start) - 1) + [1],
                        "axis mismatch",
                    )
                    depth = self.depth[parent] + 1
                    need(depth <= 7, "dependency depth")
                self.depth.append(depth)
                typesize(t, sh, tag, self.rec[i][2])
                self.blocks.append((vi, start, sh, parent))
            self.map[name] = (vi, first, len(self.blocks))
        need(len(self.blocks) == len(self.rec))

    def block(self, i, cache=None):
        need(0 <= i < len(self.rec), "block number")
        if self.revision == 4:
            self.index.depth(i)
        return self._decode(i, cache)

    def _decode(self, i, cache):
        if cache is None:
            cache = {}
        if i in cache:
            return cache[i]
        prev = None
        vi, start, sh, parent = self.blocks[i]
        if parent is not None:
            prev = self._decode(parent, cache)
        off, size, n, tag, digest0, digest1, _ = self.rec[i]
        self.f.seek(off)
        b = self.f.read(size)
        need(
            len(b) == size and hashb(b) == digest1 and b[0] == ord(tag),
            "encoded block hash mismatch",
        )
        t = 0 if vi is None else self.schema["vars"][vi]["type"]
        raw = invert(b, n, t, sh, prev, revision=self.revision)
        need(len(raw) == n and hashb(raw) == digest0, "decoded block hash mismatch")
        if t == 12:
            nc.stringlist(raw, math.prod(sh))
        if vi is not None and t not in (2,12) and len(sh) > 2:
            if len(cache) >= 256:
                cache.pop(next(iter(cache)))
            cache[i] = raw
        return raw

    def stream(self):
        cache = {}
        for i, (v, start, sh, parent) in enumerate(self.blocks):
            yield v, start, sh, self.block(i, cache)

    def verify(self, source=None):
        if self.mode == "bytewise":
            h = hashlib.sha256()
            for _, _, _, raw in self.stream():
                h.update(raw)
            need(h.hexdigest() == self.doc["source_sha256"], "file SHA-256 mismatch")
            if source:
                need(digest(source) == h.hexdigest(), "source differs")
        elif source:
            self.verify()
            self._compare_source(source)
        else:
            for v, _, sh, raw in self.stream():
                if self.schema["vars"][v]["type"] == 12:
                    nc.stringlist(raw, math.prod(sh))

    def _compare_source(self, source):
        with nc.dataset(source) as (s, links):
            compare_schema(self.schema, s)
            last = None
            for i, (v, start, sh, parent) in enumerate(self.blocks):
                if last is not None and last != v:
                    nc.retire(links[last],s["format"])
                last = v
                raw = nc.slab(links[v], s["vars"][v]["type"], start, sh)
                need(hashb(raw) == self.rec[i][4], "source data mismatch")

    def unpack(self, out):
        if self.revision == 4 and self.mode == "compact":
            for i in range(len(self.rec)):
                self.index.depth(i)
        with fresh(out) as tmp:
            if self.mode == "bytewise":
                with tmp.open("xb") as f:
                    for _, _, _, raw in self.stream():
                        f.write(raw)
                need(digest(tmp) == self.doc["source_sha256"], "file SHA-256 mismatch")
            else:
                with nc.dataset(tmp, self.schema, tile=self.tile) as links:
                    last = None
                    for v, start, sh, raw in self.stream():
                        if last is not None and last != v:
                            nc.retire(links[last],self.schema["format"])
                        last = v
                        nc.slab(
                            links[v], self.schema["vars"][v]["type"], start, sh, raw
                        )
                self._compare_source(tmp)

    def read(self, name, selection=None):
        """Unscaled stored values, unit-step slices, keeps all axes. NC_STRING returns bytes/None."""
        need(self.mode == "compact", "unpack the bytewise archive before reading variables")
        vi, first, end = self.map["/" + name.strip("/")]
        v = self.schema["vars"][vi]
        shape = v["shape"]
        t = v["type"]
        if selection is None:
            selection = [slice(None)] * len(shape)
        need(
            len(selection) == len(shape)
            and all(s.step in (None, 1) for s in selection),
            "one unit-step slice per dimension",
        )
        ranges = [s.indices(n)[:2] for s, n in zip(selection, shape)]
        result = np.empty(
            [max(0, b - a) for a, b in ranges], object if t == 12 else nc.dtype(t)
        )
        if not result.size:
            return result
        cache = {}
        for i in touched(first, shape, ranges, self.tile):
            _, start, sh, _ = self.blocks[i]
            src = []
            dst = []
            for (a, b), u, n in zip(ranges, start, sh):
                lo = max(a, u)
                hi = min(b, u + n)
                if lo >= hi:
                    break
                src.append(slice(lo - u, hi - u))
                dst.append(slice(lo - a, hi - a))
            else:
                raw = self.block(i, cache)
                data = (
                    np.asarray(nc.stringlist(raw, math.prod(sh)), object)
                    if t == 12
                    else np.frombuffer(raw, nc.dtype(t))
                )
                result[tuple(dst)] = data.reshape(sh)[tuple(src)]
        return result


def touched(first, shape, ranges, tile):
    """Direct mixed-radix addressing, without scanning other time steps or windows."""
    if not shape:
        yield first
        return
    if len(shape) == 1:
        lo, hi = ranges[0]
        yield from range(first + lo // 65536, first + (hi + 65535) // 65536)
        return
    cols = (shape[-1] + tile - 1) // tile
    depth = math.prod(shape[:-2])

    def starts(axis):
        a, b = ranges[axis]
        return range(a // tile, (b + tile - 1) // tile)

    def walk(d, j):
        if d == len(shape) - 2:
            yield j
            return
        for k in range(*ranges[d]):
            yield from walk(d + 1, j * shape[d] + k)

    for y in starts(-2):
        for x in starts(-1):
            base = first + (y * cols + x) * depth
            for j in walk(0, 0):
                yield base + j


def migrate(src, target):
    """Re-index a validated archive to revision 4 without changing payloads."""
    from .pages import Writer
    with Reader(src) as old, fresh(target) as tmp:
        old.verify()
        with tmp.open("xb") as out, Writer(out, tmp.parent) as writer:
            for off, size, n, tag, a, b, back in old.rec:
                old.f.seek(off)
                buf = old.f.read(size)
                need(hashb(buf) == b, "source changed during migration")
                writer.emit(buf, n, bytes.fromhex(a), back)
            writer.finish(old.doc)
        with Reader(tmp) as new:
            new.verify()


def to_aer(ds, target, *, engine="auto", tile=128, refs="auto", **netcdf_options):
    """Store a Dataset through xarray's NetCDF writer. Identity starts at the temporary NC."""
    with tempfile.TemporaryDirectory(dir=Path(target).parent) as folder:
        src = Path(folder) / "bridge.nc"
        ds.to_netcdf(src, **netcdf_options)
        pack(src, target, engine=engine, tile=tile, refs=refs)


def main():
    p = argparse.ArgumentParser(prog="aer-nc", description=f"AER-NC {__version__} · NetCDF lossless archive")
    p.add_argument("--version", action="version", version=f"AER-NC {__version__}")
    cmd = p.add_subparsers(dest="action", required=True)
    for action in ("pack", "unpack", "verify", "info", "extract", "migrate", "plan"):
        q = cmd.add_parser(action)
        q.add_argument("input", type=Path)
        if action in ("pack", "unpack", "extract", "migrate"):
            q.add_argument("output", type=Path)
        if action == "pack":
            q.add_argument(
                "--refs",
                choices=["auto", "none", "level", "time", "all"],
                default="auto",
            )
            q.add_argument(
                "--mode", type=normalize_mode, choices=MODES, default="compact",
                help="compact (体积模式, default) preserves NetCDF stored values and metadata. "
                     "bytewise (精确模式) restores every source byte. Chinese names also accepted.",
            )
            q.add_argument("--check", choices=("stream","export"), default="stream",
                           help="verify stream or additionally round-trip through a new NetCDF file")
            q.add_argument("--progress", type=int, default=0, metavar="BLOCKS")
            q.add_argument("--engine", choices=ENGINES, default="auto",
                           help="auto uses aer with a native library, otherwise portable. "
                                "balanced uses sampled fitting with the native library.")
            q.add_argument(
                "--tile", type=int, choices=[32, 64, 128, 256, 512], default=128
            )
        if action == "plan":
            q.add_argument("--tile", type=int, choices=[32,64,128,256,512], default=128)
        if action == "verify":
            q.add_argument("--against", type=Path)
        if action == "info":
            fmt = q.add_mutually_exclusive_group()
            fmt.add_argument("--json", action="store_true", help="metadata using public mode names")
            fmt.add_argument("--wire-json", action="store_true", help="literal archive metadata without records")
        if action == "extract":
            q.add_argument("--var", required=True)
            q.add_argument("--slice", dest="sl")
    a = p.parse_args()
    if a.action == "plan":
        print(json.dumps(plan(a.input, a.tile), indent=2))
        return
    if a.action == "migrate":
        migrate(a.input, a.output)
        return
    if a.action == "pack":
        pack(a.input, a.output, a.mode, a.engine, a.tile, a.refs, check=a.check, progress=a.progress)
        print(
            a.mode,
            "verified",
            a.input.stat().st_size,
            "->",
            a.output.stat().st_size,
            "bytes",
        )
        return
    with Reader(a.input) as r:
        if a.action == "verify":
            r.verify(a.against)
            print(
                r.mode,
                "OK",
                len(r.rec),
                "blocks",
                "original SHA-256" if r.mode == "bytewise" else "recorded source SHA-256",
                r.doc["source_sha256"],
            )
        elif a.action == "unpack":
            r.unpack(a.output)
            print(r.mode, "verified", a.output)
        elif a.action == "info":
            if a.json or a.wire_json:
                meta = {k: v for k, v in r.doc.items() if k != "records"}
                if a.json:
                    meta["profile"] = r.mode
                print(
                    json.dumps(
                        meta,
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return
            print(
                "AER-NC wire",
                r.revision,
                r.mode,
                len(r.rec),
                "blocks",
                r.doc["source_size"],
                "original bytes",
            )
            for name, (vi, first, end) in r.map.items():
                v = r.schema["vars"][vi]
                print(
                    name,
                    nc.TYPES[v["type"]],
                    v["shape"],
                    (r.rec[end-1][0]+r.rec[end-1][1]-r.rec[first][0]) if first < end else 0,
                    "payload bytes",
                )
        else:
            need(r.mode == "compact", "bytewise mode requires unpack first")
            sel = None
            if a.sl:
                sel = []
                for s in a.sl.split(","):
                    need(s.count(":") == 1, "use start:stop per dimension")
                    sel.append(slice(*(int(x) if x else None for x in s.split(":"))))
            arr = r.read(a.var, sel)
            need(not arr.dtype.hasobject, "use Reader.read for string arrays")
            with fresh(a.output) as tmp:
                with tmp.open("xb") as f:
                    np.save(f, arr, allow_pickle=False)


def cli():
    try:
        main()
    except (
        RecursionError,
        ValueError,
        KeyError,
        OSError,
        RuntimeError,
        struct.error,
        zs.ZstdError,
        AttributeError,
        OverflowError,
        IndexError,
        TypeError,
    ) as exc:
        raise SystemExit("AER: " + str(exc))

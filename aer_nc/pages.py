"""Revision 4 directory. One mutable page, compressed spill and bounded read cache."""
from bisect import bisect_right
from collections import OrderedDict
from collections.abc import Sequence
from hashlib import sha256
import json
import math
import shutil
from struct import Struct
import tempfile

from . import ncbridge as nc
from .modes import MODES, PROFILES
from .ncbridge import need
from .transform import LIMIT, compress, zread
from .validation import manifest_check, parse, typesize

MAGIC = b"AERNC\r\n\x1a"
HEADER = Struct("<8sHHQQI32s")
ROW = Struct("<IIB32s32sH")
ENTRY = Struct("<QQIQ32s")  # payload start, page start, compressed size, decoded payload bytes, digest
U32, U64 = Struct("<I"), Struct("<Q")
PAGED = 1 << 31
CAP = 1024
MAX = (1 << 63) - 1
DEPS = "TDKX"


def count(shape, tile):
    if not shape:
        return 1
    if len(shape) == 1:
        return (shape[0] + 65535) // 65536
    h, w = shape[-2:]
    return math.prod(shape[:-2]) * ((h + tile - 1) // tile) * ((w + tile - 1) // tile)


def metadata(doc):
    return json.dumps({k: v for k, v in doc.items() if k != "records"},
                      ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


class Writer:
    def __init__(self, out, folder):
        self.out = out
        self.tmp = tempfile.TemporaryFile(dir=folder)
        self.table = bytearray()
        self.buf = bytearray()
        self.first = 64
        self.volume = self.n = 0
        out.write(bytes(64))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.tmp.close()

    def flush(self):
        z = compress(self.buf)
        self.table.extend(ENTRY.pack(self.first, self.tmp.tell(), len(z), self.volume,
                                     sha256(z).digest()))
        need(len(self.table) <= LIMIT, "page table exceeds root capacity")
        self.tmp.write(z)
        self.first = self.out.tell()
        self.volume = 0
        self.buf.clear()

    def emit(self, b, n, rawhash, back=0):
        if len(self.buf) == CAP * ROW.size:
            self.flush()
        self.buf.extend(ROW.pack(len(b), n, b[0], rawhash, sha256(b).digest(), back))
        self.n += 1
        self.volume += n
        self.out.write(b)

    def finish(self, doc):
        j = metadata(doc)
        need(len(j) <= LIMIT - 4, "metadata exceeds 64 MiB root")
        pages = self.n > CAP or len(j) + 4 + len(self.buf) > LIMIT
        root = bytearray(U32.pack(len(j) | (PAGED if pages else 0)) + j)
        if pages:
            self.flush()
            root.extend(U64.pack(self.n))
            start = self.out.tell()
            for first, rel, size, volume, digest in ENTRY.iter_unpack(self.table):
                root.extend(ENTRY.pack(first, start + rel, size, volume, digest))
            self.tmp.seek(0)
            shutil.copyfileobj(self.tmp, self.out, 1 << 20)
        else:
            root.extend(self.buf)
        need(len(root) <= LIMIT, "metadata and page table exceed 64 MiB root")
        z = compress(root)
        off = self.out.tell()
        need(off + len(z) <= MAX, "archive exceeds signed 64-bit file range")
        pre = HEADER.pack(MAGIC, 4, PROFILES.index(doc["profile"]), off, len(z),
                          len(root), bytes(32))[:32]
        self.out.write(z)
        self.out.seek(0)
        self.out.write(pre + sha256(pre + z).digest())


class View(Sequence):
    """Read-only compatibility view. No per-block Python objects at open time."""
    def __init__(self, index, field):
        self.index, self.field = index, field

    def __len__(self):
        return self.index.n

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[j] for j in range(*i.indices(len(self)))]
        if i < 0:
            i += len(self)
        if not 0 <= i < len(self):
            raise IndexError(i)
        if self.field == 2:
            return self.index.depth(i)
        return self.index.row(i)[self.field]


class Index:
    def __init__(self, reader, m, off, root):
        self.f = reader.f
        self.cache = OrderedDict()
        flags = U32.unpack_from(root)[0]
        j = flags & (PAGED - 1)
        need(0 < j <= len(root) - 4, "root JSON length")
        doc = reader.doc = parse(root[4:4+j], binary=True)
        reader.mode, self.tile = MODES[m], doc["tile"]
        reader.tile = self.tile
        need(doc["profile"] == PROFILES[m] and self.tile in (32,64,128,256,512),
             "profile or tile")
        self.map = reader.map = {}
        self.ends = []
        self.schema = None
        expected = 0
        if not m:
            self.schema = reader.schema = doc["schema"]
            manifest_check(self.schema)
            for vi, v in enumerate(self.schema["vars"]):
                first = expected
                expected += count(v["shape"], self.tile)
                need(expected <= MAX, "block count overflow")
                self.ends.append(expected)
                self.map[nc.fullname(self.schema, v)] = (vi, first, expected)
        tail = root[4+j:]
        self.off = off
        self.inline = None
        if flags & PAGED:
            self.n = U64.unpack_from(tail)[0]
            self.table = tail[8:]
            self.pages = (self.n + CAP - 1) // CAP
            need(self.n > 0 and len(self.table) == ENTRY.size * self.pages, "page count")
            prev = 63
            pos = self.data_end = self.entry(0)[1]
            need(64 < pos < off, "page area")
            total = 0
            for k, (base, start, size, volume, _) in enumerate(ENTRY.iter_unpack(self.table)):
                n = min(CAP, self.n - k * CAP)
                need((base == 64 if k == 0 else base > prev) and base < self.data_end
                     and start == pos and 0 < size <= ROW.size * n + 1024
                     and n <= volume <= n * (LIMIT if not m else 4 << 20),
                     "page extents")
                total += volume
                pos += size
                prev = base
            need(pos == off and (not m or total == doc["source_size"]), "page totals")
        else:
            self.n, rem = divmod(len(tail), ROW.size)
            need(not rem and self.n <= CAP, "inline count")
            self.inline = tail
            self.pages = int(bool(self.n))
            self.data_end = off
            self.source_size = doc["source_size"] if m else None
            if not self.n:
                need(off == 64 and (not m or self.source_size == 0), "empty archive")
        need(m or self.n == expected, "schema block count")
        reader.rec = doc["records"] = View(self, 0)
        reader.blocks = View(self, 1)
        reader.depth = View(self, 2)
        reader.index = self
        if self.inline is not None and self.n:
            self.page(0)

    def entry(self, k):
        return ENTRY.unpack_from(self.table, k * ENTRY.size)

    def location(self, i):
        if self.schema is None:
            return None, (), (), 0
        vi = bisect_right(self.ends, i)
        v = self.schema["vars"][vi]
        sh = v["shape"]
        j = i - (self.ends[vi - 1] if vi else 0)
        if not sh:
            return vi, (), (), v["type"]
        if len(sh) == 1:
            return vi, (j*65536,), (min(65536, sh[0]-j*65536),), v["type"]
        axes = [0] * (len(sh)-2)
        for d in range(len(axes)-1, -1, -1):
            j, axes[d] = divmod(j, sh[d])
        h, w = sh[-2:]
        b = self.tile
        y, x = divmod(j, (w+b-1)//b)
        y, x = y*b, x*b
        return (vi, (*axes, y, x), (1,)*len(axes)+(min(b, h-y), min(b, w-x)), v["type"])

    def page(self, k):
        if k in self.cache:
            self.cache.move_to_end(k)
            return self.cache[k]
        need(0 <= k < self.pages, "page number")
        if self.inline is not None:
            pos, limit, volume, data = 64, self.off, self.source_size, self.inline
        else:
            pos, start, size, volume, digest = self.entry(k)
            limit = self.entry(k+1)[0] if k+1 < self.pages else self.data_end
            self.f.seek(start)
            z = self.f.read(size)
            need(len(z) == size and sha256(z).digest() == digest, "index page digest mismatch")
            data = zread(z, min(CAP, self.n-k*CAP) * ROW.size)
        result = []
        total = 0
        for local, (size, n, code, a, b, back) in enumerate(ROW.iter_unpack(data)):
            i = k*CAP + local
            tag = chr(code)
            need(1 <= n <= LIMIT and 1 <= size <= n+1 and pos+size <= limit
                 and tag in "RZSIATDPMFKBX" and (tag != "R" or size == n+1)
                 and (1 <= back <= 256 if tag in DEPS else back == 0), "block record")
            vi, start, sh, t = self.location(i)
            if vi is None:
                need(tag in "RZ" and n <= 4 << 20, "bytewise tag or size")
            else:
                typesize(t, sh, tag, n)
                if tag == "F":
                    need(size == 1 + nc.dtype(t).itemsize, "constant width")
                if tag == "K":
                    need(size == 1, "copy payload")
            parent = None
            if back:
                parent = i-back
                need(parent >= 0, "invalid parent")
                pv, prior, _, _ = self.location(parent)
                steps = [a0-b0 for a0,b0 in zip(start[:-2], prior[:-2]) if a0 != b0]
                need(pv == vi and start[-2:] == prior[-2:] and len(steps) == 1
                     and (steps[0] > 0 if tag == "K" else steps[0] == 1), "axis mismatch")
            result.append(([pos,size,n,tag,a.hex(),b.hex(),back], (vi,start,sh,parent)))
            pos += size
            total += n
        need(pos == limit and (volume is None or total == volume), "page coverage")
        self.cache[k] = result
        if len(self.cache) > 4:
            self.cache.popitem(last=False)
        return result

    def row(self, i):
        return self.page(i//CAP)[i%CAP]

    def depth(self, i):
        d = 0
        while True:
            i = self.row(i)[1][3]
            if i is None:
                return d
            d += 1
            need(d <= 7, "dependency depth")

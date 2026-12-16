"""Second decoder for trusted revision 3 fixtures. Python + zstandard only.
Prints the SHA-256 of canonical blocks in archive order. Not a schema validator.
Scalar integer loop adapted from the reference Python algorithm.
"""

import argparse
import hashlib
import math
import struct
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import zstandard


def need(ok, reason="invalid archive"):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).digest()


def frame(data):
    need(0 < zstandard.frame_content_size(data) <= 2**26)
    return zstandard.ZstdDecompressor().decompress(data, allow_extra_data=False)


MASK = 0xFFFFFFFF


def decode(buf, shape, ref=None):
    h, w = shape
    n = h * w
    mode = buf[0]
    need(len(buf) <= 1 + n * 4)
    if mode in (0, 6):
        return struct.unpack("<%d%s" % (n, "i" if not mode else "h"), buf[1:])
    initial = struct.unpack_from("<i", buf, 1)[0]
    if mode == 1:
        need(len(buf) == 5)
        return [initial] * n
    need(2 <= mode <= 14)
    if mode >= 9:
        size = [8, 8, 23, 39, 47, 63][mode - 9]
        weights = struct.unpack_from("<%dh" % size, buf, 5)
        buf = buf[:5] + buf[5 + 2 * size :]
        radius = 3 if mode % 2 else 4
        offsets = list(range(2, radius + 1)) + [
            k * w - j for k in range(1, radius + 1) for j in range(-radius, radius + 1)
        ]
        if mode >= 13:
            need(ref is not None)

            more = [y * w + x for y in range(-2, 3) for x in range(-2, 3) if y or x]
    need(len(buf) >= 9)
    lo, hi, code, idx = 0, MASK, int.from_bytes(buf[5:9], "big"), 9
    prefix = [[2048] * 32 for _ in range(33)]
    if mode >= 7:
        for c in range(33):
            for j in range(32):
                d = c - j
                prefix[c][j] = (
                    4
                    if d > 9
                    else 2048 >> d
                    if d > 1
                    else 1200
                    if d == 1
                    else 1750
                    if d == 0
                    else 2400
                )
    high = [[2048] * 3 for _ in range(33)]

    def bit(table=None, j=0):
        nonlocal lo, hi, code, idx
        f = 2048 if table is None else table[j]
        mid = lo + (((hi - lo) * f) >> 12)
        b = int(code > mid)
        if b:
            lo = mid + 1
        else:
            hi = mid
        if table is not None:
            table[j] = f - (f >> 5) if b else f + ((4096 - f) >> 5)
        while lo >> 24 == hi >> 24:
            need(idx < len(buf), "truncated arithmetic code")
            code = ((code << 8) & MASK) | buf[idx]
            idx += 1
            lo = (lo << 8) & MASK
            hi = ((hi << 8) & MASK) | 255
        return b

    def signed(x):
        return ((x + 2**31) & MASK) - 2**31

    a = [signed(initial)]
    above = [0] * w
    for y in range(h):
        left = diag = 0
        for x in range(w):
            i = y * w + x
            if not i:
                continue
            if mode == 5:
                p = 0
            elif not x:
                p = a[i - w]
            elif not y or mode == 2:
                p = a[i - 1]
            else:
                l, u, d = a[i - 1], a[i - w], a[i - w - 1]
                p = l + u - d
                if mode in (4, 8, 9, 10):
                    p = min(max(l, u), max(p, min(l, u)))
            if mode in (9, 10) and x >= 2 and y >= 2 and x + 1 < w:
                offsets = [1, 2, w + 1, w, w - 1, 2 * w + 1, 2 * w, 2 * w - 1]
                total = sum(a[i - k] * v for k, v in zip(offsets, weights))
                p = (abs(total) + 512) // 1024 * (-1 if total < 0 else 1)
            if mode >= 11:
                if (
                    x >= radius
                    and x + radius < w
                    and y >= radius
                    and (mode < 13 or y + 2 < h)
                ):
                    base = a[i - 1]
                    vals = [a[i - j] - base for j in offsets]
                    if mode >= 13:
                        vals.extend(ref[i + j] - ref[i] for j in more)
                    total = sum(u * v for u, v in zip(vals, weights))
                    p = base + ((abs(total) + 1024) // 2048) * (-1 if total < 0 else 1)
                elif not y and x >= 2:
                    p = 2 * a[i - 1] - a[i - 2]
                elif not x and y >= 2:
                    p = 2 * a[i - w] - a[i - 2 * w]
            ctx = left if not y else above[x] if not x else (left + above[x] + 1) // 2
            if mode >= 7 and x > 0 and y > 0 and x + 1 < w:
                ctx = (2 * left + 2 * above[x] + diag + above[x + 1] + 3) // 6
            diag = above[x]
            if mode >= 10:
                ctx = (ctx + 2) // 4
            k = 0
            while k < 32 and bit(prefix[ctx], k):
                k += 1
            left = above[x] = 2 * (k + ctx) if mode >= 10 else k
            z = int(k > 0)
            for j in range(1, k):
                z = (z << 1) | bit(high[k] if j <= 3 else None, j - 1)
            a.append(signed(p + ((z >> 1) ^ -(z & 1))))
    need(idx == len(buf) and code == lo, "arithmetic code termination")
    return a


def unshuffle(src, w):
    out = bytearray(len(src))
    n = len(src) // w
    for k in range(w):
        out[k::w] = src[k * n : (k + 1) * n]
    return bytes(out)


def tile(data, t, h, w, parent):
    tag = chr(data[0])
    p = data[1:]
    if tag == "R":
        return p
    if tag == "Z":
        return frame(p)
    width = [0, 1, 1, 2, 4, 4, 8, 1, 2, 4, 8, 8][t]
    if tag == "S":
        return unshuffle(frame(p), width)
    n = h * w
    if tag == "I":
        return b"".join(struct.pack("<I", v & MASK)[:width] for v in decode(p, (h, w)))
    if tag == "M":
        length, count = struct.unpack_from("<II", p)
        extra = frame(p[8 : 8 + length])
        out = bytearray(tile(p[8 + length :], t, h, w, None))
        pos = (n + 7) // 8
        for i in range(n):
            if extra[i // 8] >> (i % 8) & 1:
                out[i * width : i * width + width] = extra[pos : pos + width]
                pos += width
        need(pos == len(extra))
        return bytes(out)
    need(tag in "ATPD")
    B, e = struct.unpack_from("<dh", p)
    fmt = "<%d%s" % (n, "f" if t == 5 else "d")
    ref = None
    if tag in "TD":
        ref = [round(math.ldexp(v - B, -e)) for v in struct.unpack(fmt, parent)]
        need(max(map(abs, ref)) < 1 << 28)
    if tag in "AT":
        v = decode(p[10:], (h, w), ref)
    else:
        r = p[10]
        zz = struct.unpack(
            "<%d%s" % (n, "H" if r == 2 else "I"), unshuffle(frame(p[11:]), r)
        )
        v = []
        for i, z in enumerate(zz):
            a = (z >> 1) ^ -(z & 1)
            if i >= w:
                a += v[i - w]
            if i % w:
                a += v[i - 1]
            if i >= w and i % w:
                a -= v[i - w - 1]
            v.append(a & MASK)

    def restore(i, q):
        if ref is not None:
            q += ref[i]
        return B + math.ldexp(((q + 2**31) & MASK) - 2**31, e)

    return struct.pack(fmt, *(restore(i, q) for i, q in enumerate(v)))


def group(task):
    path, pos, rows = task
    buf = bytearray()
    saved = {}
    with open(path, "rb") as f:
        f.seek(pos)
        for i, (record, t, h, w) in enumerate(rows):
            size, rawlen, tag, a, b, back = record
            coded = f.read(size)
            need(sha(coded) == b and coded[0] == tag)
            raw = tile(coded, t, h, w, saved[i - back] if back else None)
            need(len(raw) == rawlen and sha(raw) == a, "canonical digest")
            saved[i] = raw
            saved.pop(i - 256, None)
            buf.extend(raw)
    return buf


def shapes(meta):
    step = meta["tile"]
    for v in meta["schema"]["vars"]:
        sh = v["shape"]
        if not all(sh):
            continue
        if len(sh) < 2:
            yield [(v["type"], 1, 1)] * ((sh[0] + 65535) // 65536 if sh else 1)
            continue
        h, w = sh[-2:]
        for y, x in product(range(0, h, step), range(0, w, step)):
            yield [(v["type"], min(step, h - y), min(step, w - x))] * math.prod(sh[:-2])


def verify(path, jobs):
    with open(path, "rb") as f:
        header = f.read(64)
        magic, v, m, off, size, n, digest = struct.unpack("<8sHHQQI32s", header)
        need(magic == b"AERNC\r\n\x1a" and v == 3 and m in (0, 1))
        f.seek(off)
        z = f.read(size)
        need(not f.read(1) and len(z) == size and sha(header[:32] + z) == digest)
    data = frame(z)
    need(len(data) == n)
    j = int.from_bytes(data[:4], "little")
    doc = json.loads(data[4 : 4 + j])
    rows = list(struct.iter_unpack("<IIB32s32sH", data[4 + j :]))
    tasks = []
    pos = 64
    i = 0
    for entries in [([(0, 1, 1)]) for _ in rows] if m else shapes(doc):
        task = [(rows[i + k], *shape) for k, shape in enumerate(entries)]
        tasks.append((path, pos, task))
        pos += sum(r[0][0] for r in task)
        i += len(task)
    need(pos == off and i == len(rows))
    total = hashlib.sha256()
    with ProcessPoolExecutor(jobs) as pool:
        for raw in pool.map(group, tasks):
            total.update(raw)
    if m:
        need(total.hexdigest() == doc["source_sha256"])
    return total.hexdigest()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path")
    p.add_argument("-j", type=int, default=1)
    args = p.parse_args()
    print(verify(args.path, args.j), args.path)

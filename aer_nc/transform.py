"""Reversible binary-lattice transform. The chosen candidate is decoded and compared before commit."""

import math
import struct

import numpy as np
import zstandard as zs

from .ncbridge import dtype, need


def compress(b):
    return zs.ZstdCompressor(level=6, write_checksum=True).compress(b)


LIMIT = 64 << 20


def zread(b, n):
    need(
        0 < n <= LIMIT
        and b[:4] == bytes.fromhex("28b52ffd")
        and zs.get_frame_parameters(b).dict_id == 0
        and zs.frame_content_size(b) == n
        and zs.get_frame_parameters(b).window_size <= LIMIT,
        "bad zstd length",
    )
    return zs.ZstdDecompressor().decompress(
        b, max_output_size=max(1, n), allow_extra_data=False
    )


def original(a):
    # A float grid is eligible only if a reversible integer mapping exists in a small range.
    if not np.isfinite(a).all():
        return None
    v = a.astype("f8")
    low = v.min()
    with np.errstate(all="ignore"):
        diff = v - low
        if not np.isfinite(diff).all() or diff.max() == 0:
            return None
        u = diff[diff > 0].view("u8")
        exp = (u >> 52).astype("i4")
        if not exp.min():
            return None
        sig = (u & ((1 << 52) - 1)) | (1 << 52)
        tz = np.frexp((sig & (~sig + np.uint64(1))).astype("f8"))[1] - 1
        e = int(np.min(exp - 1023 - 52 + tz))
        q = np.ldexp(diff, -e)
        if not -1022 <= e <= 1023 or q.max() > 2**22 or not (q == np.rint(q)).all():
            return None
        if (low + np.ldexp(q, e)).astype(a.dtype).tobytes() != a.tobytes():
            return None
    return float(low), e, q.astype("i4")


def lattice(a):
    # Find a common rounding interval for the origin of an integer lattice.
    old = original(a)
    if a.dtype != np.dtype("<f4") or not np.isfinite(a).all():
        return old
    v = a.astype("f8")
    low = v.min()
    span = v.max() - low
    if not span:
        return old
    if not np.isfinite(span):
        return None
    try:
        hi = math.ceil(math.log2(span))
    except (OverflowError, ValueError):
        return None
    if old and old[1] >= hi - 16:
        return old
    diff = v - low
    with np.errstate(all="ignore"):
        for e in range(hi - 13, hi - 23, -1):
            if old and e <= old[1]:
                break
            q = np.rint(np.ldexp(diff, -e))
            grid = np.ldexp(q, e)
            if (grid + low).astype(a.dtype).tobytes() == a.tobytes():
                return float(low), e, q.astype("i4")
            if np.abs(diff - grid).max() > np.spacing(np.float32(np.abs(v).max())):
                continue
            lower = (v + np.nextafter(a, np.float32(-np.inf))) * 0.5 - grid
            upper = (v + np.nextafter(a, np.float32(np.inf))) * 0.5 - grid
            lo, up = lower.max(), upper.min()
            if lo <= up:
                for b in [(lo + up) * 0.5, lo, up]:
                    if (
                        np.isfinite(b)
                        and (grid + b).astype(a.dtype).tobytes() == a.tobytes()
                    ):
                        return float(b), e, q.astype("i4")
    return old


def pred(prev, base, e):
    with np.errstate(all="ignore"):
        t = np.rint(np.ldexp(prev.astype("f8") - base, -e))
        if not np.isfinite(t).all() or np.abs(t).max() >= 2**28:
            return None
    return t.astype("i4")


def choose(raw, t, shape, previous, engine, masked=True, delta_only=False, grid=None):
    need(len(raw) <= LIMIT, "slab too large, use --mode bytewise")
    best = b"R" + raw

    def offer(b):
        nonlocal best
        if len(b) < len(best):
            best = b

    if not delta_only:
        offer(b"Z" + compress(raw))
    if t in (0, 2, 12) or len(raw) < 64:
        return best
    dt = dtype(t)
    w = dt.itemsize
    a = np.frombuffer(raw, dt).reshape(shape)
    if w > 1 and not delta_only:
        offer(b"S" + compress(np.frombuffer(raw, "u1").reshape(-1, w).T.tobytes()))
    if engine == "stream" or len(shape) < 2 or a.size < 64:
        return best
    tile = shape[-2:]
    if dt.kind in "iu" and w <= 4:
        q = a.reshape(tile).astype("u4")
        if engine != "portable":
            from .codec import encode

            offer(b"I" + encode(q, engine))
    if dt.kind != "f":
        return best
    # The current scale does not change while trying alternate parents.
    if grid:
        x = grid[0]
    else:
        x = (original if engine == "v2" else lattice)(a.reshape(tile))
        if grid is not None:
            grid.append(x)
    if x is None:
        # Preserve sparse nonfinite values bit for bit, including separate NaN payload bits.
        mask = ~np.isfinite(a)
        if masked and not delta_only and 0 < mask.sum() < a.size:
            bitmap = np.packbits(mask.ravel(), bitorder="little").tobytes()
            special = a.view("V" + str(w))[mask].tobytes()
            side = compress(bitmap + special)
            clean = a.copy()
            clean[mask] = a[~mask][0]
            rest = choose(clean.tobytes(), t, shape, None, engine, False)
            offer(b"M" + struct.pack("<II", len(side), int(mask.sum())) + side + rest)
        return best
    base, e, q = x
    params = struct.pack("<dh", base, e)
    for delta in (True,) if delta_only else (False, True):
        if delta:
            if previous is None:
                continue
            p = pred(np.frombuffer(previous, dt).reshape(tile), base, e)
            if p is None:
                continue
            v = q - p
        else:
            v = q
        if engine in ("fast", "balanced"):
            from .codec import encode

            offer(
                (b"T" if delta else b"A")
                + params
                + encode(v, engine, p if delta else None)
            )
            continue
        # Portable predictor uses a two-dimensional modular integer difference.
        diff = np.diff(
            np.diff(v, axis=1, prepend=np.zeros((tile[0], 1), "i4")),
            axis=0,
            prepend=np.zeros((1, tile[1]), "i4"),
        )
        zig = (diff << 1) ^ (diff >> 31)
        width = 2 if zig.view("u4").max() <= 65535 else 4
        planes = zig.astype("<u" + str(width)).view("u1").reshape(-1, width).T.tobytes()
        offer((b"D" if delta else b"P") + params + bytes([width]) + compress(planes))
        if engine != "portable":
            from .codec import encode

            offer(
                (b"T" if delta else b"A")
                + params
                + encode(v, engine, p if delta else None)
            )
    return best


def invert(b, n, t, shape, previous=None, revision=4):
    tag = b[:1]
    b = b[1:]
    if tag == b"R":
        return b
    if tag == b"Z":
        return zread(b, n)
    if revision == 4 and tag in (b"F", b"K", b"B", b"X"):
        from .words import restore
        return restore(tag, b, n, t, shape, previous)
    dt = dtype(t)
    w = dt.itemsize
    if tag == b"M":
        need(dt.kind == "f" and len(b) > 8)
        length, count = struct.unpack("<II", b[:8])
        ne = math.prod(shape)
        nm = (ne + 7) // 8
        need(0 < count < ne and 0 < length < len(b) - 8)
        side = zread(b[8 : 8 + length], nm + count * w)
        need(ne % 8 == 0 or side[nm - 1] >> (ne % 8) == 0, "bitmap padding")
        mask = np.unpackbits(np.frombuffer(side[:nm], "u1"), bitorder="little")[
            :ne
        ].astype(bool)
        need(
            int(mask.sum()) == count
            and b[8 + length : 9 + length] in (b"R", b"Z", b"S", b"P", b"A")
        )
        restored = invert(b[8 + length :], n, t, shape, revision=revision)
        raw = np.frombuffer(restored, "V" + str(w)).copy()
        raw[mask] = np.frombuffer(side[nm:], "V" + str(w))
        return raw.tobytes()
    if tag == b"S":
        return np.frombuffer(zread(b, n), "u1").reshape(w, -1).T.tobytes()
    need(len(shape) >= 2 and math.prod(shape[:-2]) == 1, "invalid tile")
    tile = shape[-2:]
    if tag in (b"I", b"T", b"A"):
        try:
            from .codec import decode
        except OSError:
            from .reference import decode
        need(
            b[0 if tag == b"I" else 10]
            <= (30 if revision == 4 else 14 if revision == 3 else 10 if revision == 2 else 9),
            "bad mode",
        )
        if tag == b"I":
            return decode(b, tile).astype(dt).tobytes()
    need(tag in (b"P", b"D", b"T", b"A") and dt.kind == "f", "unknown codec")
    base, e = struct.unpack("<dh", b[:10])
    b = b[10:]
    need(math.isfinite(base) and -1022 <= e <= 1023, "scale")
    p = None
    if tag in (b"T", b"D"):
        need(previous is not None, "missing prediction source")
        p = pred(np.frombuffer(previous, dt).reshape(tile), base, e)
        need(p is not None, "invalid reference")
    if tag in (b"P", b"D"):
        width = b[0]
        need(width in (2, 4))
        zig = (
            np.frombuffer(zread(b[1:], width * math.prod(tile)), "u1")
            .reshape(width, -1)
            .T.copy()
            .view("<u" + str(width))
            .reshape(tile)
            .astype("u4")
        )
        diff = (zig >> 1) ^ -(zig & 1)
        q = diff.cumsum(0, dtype="i4").cumsum(1, dtype="i4")
    else:
        q = decode(b, tile, p).view("i4")
    if p is not None:
        q = q + p
    with np.errstate(over="ignore", invalid="ignore"):
        out = (base + np.ldexp(q.astype("f8"), e)).astype(dt)
    need(revision < 3 or np.isfinite(out).all(), "nonfinite lattice output")
    return out.tobytes()

"""Independent Python reader for the AER integer tile code. Slow, no native extension."""

import numpy as np

from .ncbridge import need

MASK = 2**32 - 1


def decode(buf, shape, ref=None):
    h, w = shape
    n = h * w
    need(1 <= w <= 512 and 1 <= h <= 512 and 1 <= len(buf) <= 4 * n + 1)
    if ref is not None:
        ref = np.require(ref, dtype="i4", requirements=["C", "A"])
        need(ref.shape == (h, w), "reference size")
    mode = buf[0]
    pivot = 23 <= mode <= 30
    if pivot:
        mode -= 16
    if mode in (0, 6):
        need(len(buf) == 1 + n * (4 if mode == 0 else 2))
        return (
            np.frombuffer(buf[1:], "<u4" if mode == 0 else "<i2")
            .astype("u4")
            .reshape(shape)
        )
    need(len(buf) >= 5)
    initial = int.from_bytes(buf[1:5], "little")
    if mode == 1:
        need(len(buf) == 5)
        return np.full(shape, initial, dtype="u4")
    need(2 <= mode <= 14)
    if mode >= 9:
        import struct

        size = [8, 8, 23, 39, 47, 63][mode - 9]
        weights = struct.unpack_from("<%dh" % size, buf, 5)
        buf = buf[:5] + buf[5 + 2 * size :]
        radius = 3 if mode % 2 else 4
        offsets = list(range(2, radius + 1)) + [
            k * w - j for k in range(1, radius + 1) for j in range(-radius, radius + 1)
        ]
        if mode >= 13:
            need(ref is not None)
            ref = [int(v) for v in ref.ravel()]
            more = [y * w + x for y in range(-2, 3) for x in range(-2, 3) if y or x]
    need(len(buf) >= 9)
    lo, hi, code, idx = 0, MASK, int.from_bytes(buf[5:9], "big"), 9
    prefix = [[2048] * 32 for _ in range(33)]
    if mode >= 7 and not pivot:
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
            if pivot:
                table[j] = f - ((f + 62) >> 6) if b else f + ((4158 - f) >> 6)
            else:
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
            if pivot and ctx and not bit(prefix[ctx], ctx - 1):
                k = ctx - 1
                while k and not bit(prefix[ctx], k - 1):
                    k -= 1
            else:
                k = ctx if pivot else 0
                while k < 32 and bit(prefix[ctx], k):
                    k += 1
            left = above[x] = 2 * (k + ctx) if mode >= 10 else k
            z = int(k > 0)
            for j in range(1, k):
                z = (z << 1) | bit(high[k] if j <= 3 else None, j - 1)
            a.append(signed(p + ((z >> 1) ^ -(z & 1))))
    need(idx == len(buf) and code == lo, "arithmetic code termination")
    return np.array(a, "i4").view("u4").reshape(shape)

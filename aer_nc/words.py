"""Lossless predictors on storage words, including every IEEE bit pattern."""
import numpy as np
from .ncbridge import dtype, need
from .transform import compress, zread


def constant(raw, t):
    if t in (0, 2, 12):
        return None
    w = dtype(t).itemsize
    if len(raw) > w and raw == raw[:w] * (len(raw)//w):
        return b"F" + raw[:w]


def offer_word(raw, t, shape, previous, engine, best):
    """Submode 0 works in the word's own modular ring. 1 reuses the u32 core."""
    w = dtype(t).itemsize
    dt = np.dtype("<u%d" % w)
    a = np.frombuffer(raw, dt).reshape(shape[-2:])
    if previous is None:
        tag = b"B"
        v = a
        d = a.copy()
        np.subtract(a[:, 1:], a[:, :-1], out=d[:, 1:])
    else:
        tag = b"X"
        v = d = a - np.frombuffer(previous, dt).reshape(a.shape)
    z = (d << 1) ^ -(d >> (8*w - 1))
    b = tag + b"\0" + compress(z.view("u1").reshape(-1, w).T.tobytes())
    if len(b) < len(best):
        best = b
    if engine not in ("portable", "stream") and w <= 4 and len(best) > 32:
        from .codec import encode
        b = tag + b"\1" + encode(v, "words")
        if len(b) < len(best):
            best = b
    return best


def restore(tag, b, n, t, shape, previous):
    w = dtype(t).itemsize
    dt = np.dtype("<u%d" % w)
    if tag == b"F":
        need(len(b) == w and n % w == 0, "constant length")
        return b * (n//w)
    if tag in (b"K", b"X"):
        need(previous is not None and len(previous) == n, "missing word reference")
    if tag == b"K":
        need(not b, "copy length")
        return previous
    h, width = shape[-2:]
    need(n == h*width*w and len(b) > 1, "word size")
    if b[0] == 0:
        z = np.frombuffer(zread(b[1:], n), "u1").reshape(w, -1).T.copy().view(dt).reshape(h,width)
        v = (z >> 1) ^ -(z & 1)
        if tag == b"B":
            v = v.cumsum(axis=1, dtype=dt)
    else:
        need(b[0] == 1 and w <= 4, "word submode")
        try:
            from .codec import decode
        except OSError:
            from .reference import decode
        v = decode(b[1:], (h, width)).astype(dt)
    if tag == b"X":
        v = v + np.frombuffer(previous, dt).reshape(h, width)
    return v.astype(dt, copy=False).tobytes()

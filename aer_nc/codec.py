import atexit
import ctypes as C
import json
import os
from pathlib import Path
import time

import numpy as np

from .native import library_names

def load_native():
    explicit = os.getenv("AER4_TILE_LIB") or os.getenv("AER3_TILE_LIB")
    names = [explicit] if explicit else [
        str(Path(__file__).resolve().with_name(name))
        for name in library_names()
    ]
    errors = []
    for name in names:
        try:
            return C.CDLL(name)
        except OSError as exc:
            errors.append(str(exc))
    raise OSError("unable to load the AER revision-4 native library: " + "; ".join(errors[-2:]))


lib = load_native()
if not hasattr(lib, "aer_revision") or lib.aer_revision() != 4:
    raise OSError("rebuild libaer for revision 4")
P, U, S = C.c_void_p, C.c_uint, C.c_size_t
lib.aer_encode.argtypes = [P, U, U, P, P, S]
lib.aer_encode.restype = S
lib.aer_decode.argtypes = [P, S, U, U, P, P]
lib.aer_decode.restype = C.c_int
lib.aer_fast.argtypes = lib.aer_encode.argtypes
lib.aer_fast.restype = S


lib.aer_try.argtypes = [P, U, U, P, S, C.c_int, P, P]
lib.aer_try.restype = S


# Experimental policy controls are process-local and never affect the wire
# format.  The measured gated policy is the default; "on" and "off" remain
# available for exact A/B/C ablation.  Fine-grained events are emitted only for
# dedicated statistics runs, not normal benchmark processes.
_SEARCH_MODE = os.getenv("AER_EXTRA_SEARCH", "gated")
if _SEARCH_MODE not in ("on", "off", "gated"):
    raise ValueError("AER_EXTRA_SEARCH must be on, off or gated")
_SEARCH_STATS_PATH = os.getenv("AER_SEARCH_STATS")
_SEARCH_EVENTS = []


def _flush_search_stats():
    if _SEARCH_STATS_PATH:
        path = Path(_SEARCH_STATS_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"mode": _SEARCH_MODE, "events": _SEARCH_EVENTS}, indent=2) + "\n",
                        encoding="utf-8")


if _SEARCH_STATS_PATH:
    atexit.register(_flush_search_stats)


def _extra_search_gate(a, best):
    """Use the existing best length; do not scan the tile a second time.

    Measured R2 ablation on WRF, ERA5 pressure and one GOES input retained
    99.994% of candidate payload savings while calling the C search for only
    25.04% of eligible tiles.  Rare non-pivot small modes are always tried.
    """
    return best[0] <= 10 or 20 * len(best) > 7 * (1 + 4 * a.size)


def _search_event(a, best, fast_bytes, seconds):
    if not _SEARCH_STATS_PATH:
        return
    step = max(1, int(np.ceil(np.sqrt(a.size / 64))))
    sample = a[::step, ::step]
    horizontal = np.count_nonzero(sample[:, 1:] == sample[:, :-1])
    vertical = np.count_nonzero(sample[1:, :] == sample[:-1, :])
    equal = int(horizontal + vertical)
    total = int(sample[:, 1:].size + sample[1:, :].size)
    _SEARCH_EVENTS.append({
        "height": a.shape[0], "width": a.shape[1], "best_mode": int(best[0]),
        "best_bytes": len(best), "fast_bytes": int(fast_bytes),
        "winner": bool(fast_bytes and fast_bytes < len(best)),
        "saved_bytes": max(0, len(best) - int(fast_bytes)),
        "search_seconds": seconds, "raw_ratio": len(best) / (1 + 4 * a.size),
        "sample_size": int(sample.size), "sample_equal_fraction": equal / total if total else 1.0,
        "sample_unique": int(np.unique(sample).size),
    })


def fit(a):
    """Regularized least squares on causal differences. Only encoder needs FP."""
    v = a.view("i4").astype("f8")
    y = v[2:, 2:-1]
    taps = (
        v[2:, 1:-2],
        v[2:, :-3],
        v[1:-1, 1:-2],
        v[1:-1, 2:-1],
        v[1:-1, 3:],
        v[:-2, 1:-2],
        v[:-2, 2:-1],
        v[:-2, 3:],
    )
    base = taps[0]
    X = np.stack([(t - base).ravel() for t in taps[1:]])
    G = X @ X.T
    cross = np.einsum("ij,j->i", X, (y - base).ravel())
    c = np.linalg.solve(G + np.eye(7) * (G.trace() * 1e-7 + 1e-4), cross)
    return np.clip(np.rint(np.r_[1 - c.sum(), c] * 1024), -32768, 32767).astype("<i2")


def wide_fit(a, mode, ref, sample=False):
    r = 3 if mode % 2 else 4
    v = a.view("i4").astype("f8")
    h, w = v.shape
    end = h - 2 if mode >= 13 else h

    def crop(u, y, x):
        return u[r + y : end + y, r + x : w - r + x]

    base = crop(v, 0, -1)
    if sample:
        # Deterministic two-dimensional subsampling; full tile is still encoded.
        step = max(1, int(np.ceil(np.sqrt(base.size / 2048))))
        full_crop = crop
        def crop(u, y, x):
            return full_crop(u, y, x)[::step, ::step]
        base = crop(v, 0, -1)
    # Preallocate the design matrix once. Each subtraction writes a row
    # directly instead of allocating one temporary array per neighbour.
    points = [(0, -j) for j in range(2, r + 1)]
    points.extend((-y, x) for y in range(1, r + 1) for x in range(-r, r + 1))
    X = np.empty((len(points) + (24 if mode >= 13 else 0), *base.shape), dtype="f8")
    for i, (y, x) in enumerate(points):
        np.subtract(crop(v, y, x), base, out=X[i])
    if mode >= 13:
        f = ref.view("i4").astype("f8")
        for i, (y, x) in enumerate(
            ((y, x) for y in range(-2, 3) for x in range(-2, 3) if x or y), len(points)
        ):
            np.subtract(crop(f, y, x), crop(f, 0, 0), out=X[i])
    X = X.reshape(len(X), -1)
    G = X @ X.T
    cross = X @ (crop(v, 0, 0) - base).ravel()
    c = np.linalg.solve(G + np.eye(len(X)) * (G.trace() * 1e-9 + 1e-5), cross)
    return np.clip(np.rint(c * 2048), -32768, 32767).astype("<i2")


def encode(a, engine="aer", ref=None):
    a = np.require(a, dtype="u4", requirements=["C", "A"])
    h, w = a.shape
    if not (1 <= w <= 512 and 1 <= h <= 512):
        raise ValueError("tile size")
    cap = 1 + a.nbytes
    b, t = C.create_string_buffer(cap), C.create_string_buffer(cap)
    quick = engine in ("fast", "balanced") and min(w, h) >= 16
    if quick:
        best = b"\0" + a.astype("<u4", copy=False).tobytes()
    else:
        n = lib.aer_encode(a.ctypes.data, w, h, b, t, cap)
        if not n:
            raise ValueError("encode error")
        best = b.raw[:n]
    if engine == "words":
        return best
    if len(best) < 26 or min(w, h) < 6:
        return best
    modes = [7, 8, 9, 10]
    if engine not in ("v2", "lattice") and min(w, h) >= 16:
        modes += [11, 12]
        if ref is not None and engine != "plain":
            modes += [13, 14]
        if quick:
            modes = [8, 12] + ([14] if ref is not None else [])
    if ref is not None:
        ref = np.require(ref, dtype="i4", requirements=["C", "A"])
        if ref.shape != a.shape:
            raise ValueError("reference size")
    for mode in modes:
        if mode >= 11:
            par = wide_fit(a, mode, ref, sample=engine == "balanced")
        elif mode >= 9:
            par = fit(a)
        else:
            par = np.zeros(8, "<i2")
        n = lib.aer_try(
            a.ctypes.data,
            w,
            h,
            t,
            len(best) - 1,
            mode,
            par.ctypes.data,
            None if ref is None else ref.ctypes.data,
        )
        if n:
            best = t.raw[:n]
    # Probe only the best fitted predictor. Same taps, shorter prefix near k=c.
    if engine in ("aer", "fast", "balanced") and 7 <= best[0] <= 14:
        n = lib.aer_try(a.ctypes.data, w, h, t, len(best)-1, best[0]+16, best[5:],
                        None if ref is None else ref.ctypes.data)
        if n:
            best = t.raw[:n]
    if quick and (_SEARCH_MODE == "on" or (_SEARCH_MODE == "gated" and _extra_search_gate(a, best))):
        # Retain the established fitted/pivot candidates and optionally add the
        # sampled C search.  The policy selects candidates only; every result
        # is decoded and checked by the unchanged archive validation path.
        started = time.perf_counter() if _SEARCH_STATS_PATH else 0.0
        n = lib.aer_fast(a.ctypes.data, w, h, b, t, cap)
        if _SEARCH_STATS_PATH:
            _search_event(a, best, n, time.perf_counter() - started)
        if n and n < len(best):
            best = b.raw[:n]
    return best


def decode(b, shape, ref=None):
    h, w = shape
    if not (1 <= w <= 512 and 1 <= h <= 512):
        raise ValueError("tile size")
    a = np.empty((h, w), "u4")
    if ref is not None:
        ref = np.require(ref, dtype="i4", requirements=["C", "A"])
        if ref.shape != a.shape:
            raise ValueError("reference size")
    if not lib.aer_decode(
        b, len(b), w, h, a.ctypes.data, None if ref is None else ref.ctypes.data
    ):
        raise ValueError("bad tile")
    return a


if __name__ == "__main__":
    x = np.array([[29315, 29316, 29318], [29316, 29317, 29319]], "u4")
    assert encode(x) == bytes.fromhex("0383720000ce2efc0000")
    for i in range(256):
        a = np.random.default_rng(i).integers(
            0, 1 << (1 + i % 32), (i % 63 + 1, i % 79 + 1), "u4"
        )
        b = encode(a)
        assert np.array_equal(decode(b, a.shape), a)
        try:
            decode(b[:-1], a.shape)
        except ValueError:
            pass
        else:
            raise AssertionError()
    print("Legacy vector, 256 round trips and truncation tests passed")

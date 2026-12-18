import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aer_nc.core import Reader, digest, nc, pack
from aer_nc.transform import choose, invert


def attr(k, t, b, n=None):
    return [
        k,
        t,
        n if n is not None else len(b) // nc.dtype(t).itemsize,
        base64.b64encode(b).decode(),
    ]


def fixture(path, fmt):
    gs = [
        dict(
            name="",
            parent=None,
            dims=[["time", 7, True], ["i", 37, False], ["j", 67, False]],
            attrs=[
                attr("title", 2, "Test • 气温".encode()),
                attr("Conventions", 2, b"CF-1.8"),
            ],
        )
    ]
    vs = []
    values = []

    def add(name, t, dims, a, attrs=None, g=0):
        shape = [gs[z]["dims"][i][1] for z, i in dims]
        vs.append(
            dict(g=g, name=name, type=t, dims=dims, attrs=attrs or [], shape=shape)
        )
        values.append(
            nc.stringpack(a)
            if t == 12
            else np.array(a, dtype=nc.dtype(t)).reshape(shape).tobytes()
        )

    add(
        "time",
        4,
        [[0, 0]],
        np.arange(7),
        [
            attr("units", 2, b"hours since 2000-01-01 00:00:00"),
            attr("calendar", 2, b"360_day"),
        ],
    )
    y, x = np.indices((37, 67))
    field = ((y * 5 + x - 64) * 0.125).astype("<f4")
    field[0, :6] = np.array(
        [0x7FC0ABCD, 0x80000000, 0x7F800000, 0xFF800000, 0x1, 0xFFC00023], "<u4"
    ).view("f4")
    add("edge", 5, [[0, 1], [0, 2]], field)
    add("char", 2, [[0, 1]], np.arange(37, dtype="u1").view("S1"))
    add("crs", 4, [], 0, [attr("grid_mapping_name", 2, b"latitude_longitude")])
    add(
        "packed",
        3,
        [[0, 0], [0, 1], [0, 2]],
        np.resize(np.array([-32768, 2, -1, 0, 32767], "<i2"), 7 * 37 * 67),
        [
            attr("_FillValue", 3, np.array([-32768], "<i2").tobytes()),
            attr("scale_factor", 6, np.array([0.1], "<f8").tobytes()),
            attr("add_offset", 5, np.array([273.15], "<f4").tobytes()),
            attr("valid_range", 3, np.array([-32000, 32000], "<i2").tobytes()),
            attr("grid_mapping", 2, b"crs"),
        ],
    )
    add(
        "series",
        6,
        [[0, 0], [0, 1], [0, 2]],
        [(x + 3 * y + k) * 0.125 for k in range(7)],
    )
    add("flag", 1, [[0, 1]], np.arange(37))
    if fmt in (3, 5):
        for t in (7, 8, 9, 10, 11):
            a = np.arange(37, dtype=nc.dtype(t))
            a[-1] = np.iinfo(a.dtype).max
            add("type" + str(t), t, [[0, 1]], a)
    if fmt == 3:
        gs.append(
            dict(
                name="sub",
                parent=0,
                dims=[["s", 2, False], ["empty", 0, True]],
                attrs=[attr("labels", 12, nc.stringpack([b"abc", b"", b"def"]), 3)],
            )
        )
        add("labels", 12, [[1, 0]], [b"", "海洋".encode()], g=1)
        add("empty", 5, [[1, 1]], [], g=1)
        add(
            "child",
            6,
            [[0, 0], [1, 0], [0, 1], [0, 2]],
            np.arange(7 * 2 * 37 * 67) / 7,
            g=1,
        )
    s = dict(format=fmt, groups=gs, vars=vs)
    with nc.dataset(path, s) as links:
        for l, v, b in zip(links, vs, values):
            if b:
                nc.slab(l, v["type"], [0] * len(v["shape"]), v["shape"], b)
    return values


class Release(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        self.a = self.d / "src.nc"
        self.b = self.d / "arc.aer"
        self.c = self.d / "new.nc"

    def checkfmt(self, fmt):
        val = fixture(self.a, fmt)
        pack(self.a, self.b, tile=32)
        with Reader(self.b) as r:
            r.verify(self.a)
            r.verify()
            r.unpack(self.c)
            for k, (vi, _, _) in r.map.items():
                a = r.read(k)
                b = nc.stringpack(a.ravel()) if a.dtype.hasobject else a.tobytes()
                self.assertEqual(b, val[vi], k)
            self.assertEqual(
                r.read("/series", (slice(2, 6), slice(3, 37), slice(23, 66))).tobytes(),
                r.read("series")[2:6, 3:37, 23:66].tobytes(),
            )
            if fmt == 3:
                self.assertEqual(r.read("sub/empty").size, 0)

    def test_classic(self):
        self.checkfmt(1)

    def test_cdf2(self):
        self.checkfmt(2)

    def test_enhanced(self):
        self.checkfmt(3)

    def test_netcdf4_classic(self):
        self.checkfmt(4)

    def test_cdf5(self):
        self.checkfmt(5)

    def test_protect(self):
        fixture(self.a, 3)
        pack(self.a, self.b, engine="portable", tile=32)
        with self.assertRaises(FileExistsError):
            pack(self.a, self.b)
        with Reader(self.b) as r:
            r.verify()
        raw = self.b.read_bytes()
        for off in (0, 66, -1):
            bad = bytearray(raw)
            bad[off] ^= 1
            self.b.write_bytes(bad)
            with self.assertRaises(ValueError):
                with Reader(self.b) as r:
                    r.unpack(self.c)
            self.assertFalse(self.c.exists())
        self.b.write_bytes(raw[:-2])
        with self.assertRaises(ValueError):
            Reader(self.b)

    def test_bytewise(self):
        self.a.write_bytes(b"noise" + os.urandom(10000) + bytes(5 << 20))
        pack(self.a, self.b, mode="bytewise")
        with Reader(self.b) as r:
            r.verify()
            r.verify(self.a)
            r.unpack(self.c)
        self.assertEqual(digest(self.c), digest(self.a))

    def test_nan_bitmap(self):
        a = (np.random.default_rng(0).integers(0, 32000, (128, 128)) * 0.125).astype(
            "<f4"
        )
        a.view("<u4")[::5, ::4] = 0x7FC0FAFA
        for engine in ("aer", "portable"):
            b = choose(a.tobytes(), 5, a.shape, None, engine)
            self.assertEqual(b[:1], b"M")
            self.assertEqual(invert(b, a.nbytes, 5, a.shape), a.tobytes())

    def test_floats(self):
        rng = np.random.default_rng(12)
        for t in (5, 6):
            dt = nc.dtype(t)
            for a in [
                rng.bytes(1024 * dt.itemsize),
                np.full(1024, -0.0, dt).tobytes(),
                np.full(1024, np.nan, dt).tobytes(),
            ]:
                b = choose(a, t, (32, 32), None, "aer")
                self.assertEqual(invert(b, len(a), t, (32, 32)), a)
    def test_extreme_finite_float_fallback(self):
        a = np.zeros((8, 8), dtype="<f8")
        a[0, 0] = -np.finfo("f8").max
        a[-1, -1] = np.finfo("f8").max
        b = choose(a.tobytes(), 6, a.shape, None, "portable")
        self.assertEqual(invert(b, a.nbytes, 6, a.shape), a.tobytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)

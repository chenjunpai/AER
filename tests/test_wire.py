import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from aer_nc import Reader, codec, pack, reference
from aer_nc.core import touched
from aer_nc.validation import parse

V = Path(__file__).resolve().parents[1] / "legacy" / "vectors"


class Wire(unittest.TestCase):
    def test_known_files(self):
        for name in ("compact", "bytewise"):
            with Reader(V / (name + ".aer")) as r:
                self.assertEqual(r.doc, json.loads((V / (name + ".json")).read_text()))
                r.verify()
                r.verify(V / "source.nc")

    def test_reject(self):
        for case in ("bad-block", "bad-index"):
            with self.assertRaises(ValueError):
                with Reader(V / (case + ".aer")) as r:
                    r.verify()
        with self.assertRaises(ValueError):
            parse(b'{"a":2,"a":1}')

    def test_modes(self):
        for t in json.loads((V / "tiles.json").read_text()):
            b = bytes.fromhex(t["encoded_hex"])
            for fn in (codec.decode, reference.decode):
                self.assertEqual(
                    fn(
                        b,
                        t["shape"],
                        np.frombuffer(bytes.fromhex(t["parent_hex"]), "<i4").reshape(
                            t["shape"]
                        )
                        if "parent_hex" in t
                        else None,
                    )
                    .astype("<u4")
                    .tobytes()
                    .hex(),
                    t["decoded_hex"],
                )

    def test_fast_and_random(self):
        with tempfile.TemporaryDirectory(dir=".") as td:
            arc = Path(td) / "out.aer"
            pack(V / "source.nc", arc, engine="fast")
            with Reader(arc) as r:
                r.verify(V / "source.nc")
                self.assertTrue(
                    np.array_equal(
                        r.read("t")[:, 1, 1], [254.125, 254.25, 254.125, 254.375]
                    )
                )
        self.assertEqual(
            list(touched(11, [120, 512, 512], [(70, 71), (300, 302), (280, 281)], 128)),
            [1281],
        )

    def test_fast_cross(self):
        rng = np.random.default_rng(17)
        for shape in [(65, 1), (1, 511), (86, 39), (32, 32), (8, 512)]:
            for n in [2, 15, 16, 23, 32]:
                a = rng.integers(0, 1 << n, shape, dtype="u4")
                b = codec.encode(a, "fast")
                self.assertTrue(np.array_equal(reference.decode(b, shape), a))

    def test_multi_tile_access(self):
        from test_release import fixture

        with tempfile.TemporaryDirectory(dir=".") as td:
            f = Path(td) / "f.nc"
            a = f.with_suffix(".aer")
            fixture(f, 3)
            pack(f, a, engine="fast", tile=32)
            with Reader(a) as r:
                data = np.arange(7 * 2 * 37 * 67).reshape((7, 2, 37, 67)) / 7
                for start in [0, 1, 3, 6]:
                    sel = (slice(start, 7), slice(0, 2), slice(3, 35), slice(31, 65))
                    self.assertTrue(np.array_equal(r.read("sub/child", sel), data[sel]))

    def test_xarray(self):
        try:
            import xarray as xr
        except ImportError:
            self.skipTest("xarray optional")
        from aer_nc.backend import AERBackend

        with xr.open_dataset(V / "compact.aer", engine=AERBackend) as ds:
            self.assertEqual(ds.time.dtype.kind, "M")
            self.assertEqual(
                float(ds.t.sel(time="2000-01-01T01:00:00").isel(lat=1, lon=1)), 254.25
            )
            self.assertTrue(np.isnan(ds.masked[0, 0]))
            self.assertEqual(ds.t[::-1, 3:7, 4:8].shape, (4, 4, 4))
        from test_release import fixture

        with tempfile.TemporaryDirectory(dir=".") as td:
            f = Path(td) / "groups.nc"
            a = f.with_suffix(".aer")
            fixture(f, 3)
            from netCDF4 import Dataset
            with Dataset(f, "a") as raw:
                raw.variables["packed"].setncattr("stagger", "\x00")
            pack(f, a)
            with xr.open_dataset(a, engine=AERBackend) as ds:
                self.assertEqual(ds.packed.attrs["stagger"], "")
                self.assertTrue(np.isnan(ds.packed[0, 0, 0]))
                self.assertAlmostEqual(
                    float(ds.packed[0, 0, 1]), 273.34999389648436, places=4
                )
                self.assertEqual(ds.time.values[0].calendar, "360_day")
            with xr.open_dataset(a, engine=AERBackend, decode_cf=False) as ds:
                self.assertEqual(ds.packed.dtype, np.dtype("int16"))
                self.assertEqual(int(ds.packed[0, 0, 0]), -32768)
            with xr.open_dataset(a, engine=AERBackend, group="sub") as ds:
                self.assertEqual(ds.labels.values[1], "海洋")

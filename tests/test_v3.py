import unittest, struct, tempfile, json, copy
from pathlib import Path
import numpy as np
from aer_nc import Reader, pack, migrate, codec, reference, to_aer
from aer_nc.core import directory
from aer_nc.transform import invert, lattice, compress, zread
from aer_nc.validation import manifest_check
from tools.standalone import verify

V = Path(__file__).resolve().parents[1] / "legacy" / "vectors"


class RevisionThree(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.f = self.tmp / "out.aer"

    def test_independent(self):
        for name, expected in [
            (
                "compact",
                "0c77a9ecb696d15c1e57c582e4a18e5daa249ae9a757fc5d4aac6f59fd26d830",
            ),
            (
                "bytewise",
                "01ac5cde1259e72eb0b86ae412d03821132e80f9b6c07014600e4db866b7eb83",
            ),
            (
                "layers",
                "a8a65af8fffb4ab0a30940ba10a96e9e0413c20fa272f24b6115789d4eeef0eb",
            ),
            (
                "joint",
                "a8a65af8fffb4ab0a30940ba10a96e9e0413c20fa272f24b6115789d4eeef0eb",
            ),
        ]:
            self.assertEqual(verify(V / (name + ".aer"), 1), expected)

    def test_layers(self):
        for name in ["joint", "layers"]:
            with Reader(V / (name + ".aer")) as r:
                r.verify(V / "layers.nc")
                self.assertEqual(r.doc, json.loads((V / (name + ".json")).read_text()))
                self.assertEqual(r.depth, [0, 1, 1, 2, 2, 3])
                self.assertEqual(
                    r.read(
                        "t", [slice(2, 3), slice(1, 2), slice(None), slice(None)]
                    ).tobytes(),
                    r.block(5),
                )

    def test_illegal_parent(self):
        with self.assertRaisesRegex(ValueError, "axis mismatch"):
            Reader(V / "bad-parent.aer")

    def test_distances(self):
        blob = (V / "joint.aer").read_bytes()
        doc = json.loads((V / "joint.json").read_text())
        end = 64 + sum(r[1] for r in doc["records"])
        for i, back in [(1, 0), (2, 257), (0, 1), (2, 3), (3, 3)]:
            d = copy.deepcopy(doc)
            d["records"][i][-1] = back
            head, z = directory(d, end)
            self.f.write_bytes(head + blob[64:end] + z)
            with self.assertRaises(ValueError):
                Reader(self.f)

    def test_depth_cap(self):
        doc = json.loads((V / "joint.json").read_text())
        doc["schema"]["groups"][0]["dims"][0][1] = 9
        doc["schema"]["vars"][0]["shape"][0] = 9
        doc["records"] += doc["records"][2:] * 3
        end = 64 + sum(r[1] for r in doc["records"])
        head, z = directory(doc, end)
        self.f.write_bytes(head + bytes(end - 64) + z)
        with self.assertRaisesRegex(ValueError, "depth"):
            Reader(self.f)

    def test_legacy(self):
        pack(V / "source.nc", self.f, engine="v2")
        for i, arc in enumerate([V / "legacy1.aer", self.f], 1):
            new = self.tmp / str(i)
            migrate(arc, new)
            with Reader(arc) as src, Reader(new) as dest:
                dest.verify(V / "source.nc")
                self.assertEqual(list(src.rec), list(dest.rec))
                self.assertEqual((src.revision, dest.revision), (i, 4))

    def test_no_ref(self):
        pack(V / "layers.nc", self.f, refs="none")
        with Reader(self.f) as r:
            self.assertFalse(any(r.depth))
            r.verify(V / "layers.nc")

    def test_empty(self):
        orig = self.tmp / "empty"
        orig.touch()
        pack(orig, self.f, mode="bytewise")
        with Reader(self.f) as r:
            r.verify(orig)
            self.assertEqual(len(r.rec), 0)

    def test_reject_streams(self):
        for row in json.loads((V / "tiles.json").read_text()):
            b = bytes.fromhex(row["encoded_hex"])
            if b[0] >= 13:
                for decoder in (reference.decode, codec.decode):
                    with self.assertRaises(ValueError):
                        decoder(b, row["shape"])
            for bad in [b[:-1], b + b"\0", b"\xff" + b[1:]]:
                with self.assertRaises(ValueError):
                    codec.decode(bad, row["shape"])
        z = compress(b"xyz")
        for bad in [z + z, z + b"0", z[:-1]]:
            with self.assertRaises(Exception):
                zread(bad, 3)

    def test_float_limits(self):
        with self.assertRaises(ValueError):
            invert(b"A" + struct.pack("<dhBI", 0, 1023, 1, 3), 16, 5, (2, 2))
        vals = (np.arange(32768) * 2.0**-22 + 0.000813892024).astype("<f4")
        b, e, q = lattice(vals)
        self.assertEqual(
            (b + np.ldexp(q.astype("f8"), e)).astype("<f4").tobytes(), vals.tobytes()
        )

    def test_model_constraints(self):
        s = json.loads((V / "joint.json").read_text())["schema"]
        s["vars"][0]["type"] = 11
        with self.assertRaises(ValueError):
            manifest_check(s)
        s["vars"][0]["type"] = 5
        s["groups"][0]["dims"][1][2] = True
        with self.assertRaises(ValueError):
            manifest_check(s)

    def test_bridge(self):
        try:
            import xarray as xr
        except ImportError:
            self.skipTest("xarray")
        try:
            __import__("scipy")
        except ImportError:
            self.skipTest("optional xarray/scipy")
        ds = xr.Dataset(
            {"temperature": (("y", "x"), np.arange(64, dtype="f4").reshape(8, 8))}
        )
        to_aer(ds, self.f, format="NETCDF3_CLASSIC")
        with Reader(self.f) as r:
            self.assertTrue(
                np.array_equal(r.read("temperature"), ds.temperature.values)
            )

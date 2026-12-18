import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from aer_nc import __version__
from aer_nc.modes import normalize_mode, WIRE
from tools.distribution import manifest
from tools.zarr_compare import crosses_reference_boundary

ROOT = Path(__file__).resolve().parents[1]


class Publication(unittest.TestCase):
    def test_version_sources(self):
        self.assertEqual(__version__, "5.0.1")
        for name in ("README.md", "CITATION.cff", "pyproject.toml", "docs/AER-NC-4.0-CN.md",
                     "docs/AER-NC-4.0-EN.md", "RELEASE.md"):
            self.assertIn(__version__, (ROOT / name).read_text(encoding="utf-8"), name)
        cli = subprocess.check_output([sys.executable, "-m", "aer_nc", "--version"], cwd=ROOT)
        self.assertEqual(cli.decode().strip(), "AER-NC " + __version__)

    def test_loaded_netcdf_path(self):
        import ctypes
        from aer_nc.ncbridge import load_netcdf
        from tools.zarr_compare import netcdf_library_path
        lib = load_netcdf()
        name = netcdf_library_path(lib)
        self.assertTrue(name.is_absolute() and name.is_file())
        self.assertEqual(ctypes.CDLL(str(name))._handle, lib._handle)

    def test_localization(self):
        for name in ("精确模型", "精确模式", "bytewise"):
            self.assertEqual(WIRE[normalize_mode(name)], "exact")
        self.assertEqual(WIRE[normalize_mode("体积模式")], "science")

    def test_physical_boundaries(self):
        for n, expected in ((64, True), (128, True), (256, False)):
            self.assertEqual(crosses_reference_boundary([0, 112, 112], [1, 32, 32], n), expected)
        self.assertFalse(crosses_reference_boundary([32, 32], [32, 32], 64))
        self.assertTrue(crosses_reference_boundary([32, 32], [33, 32], 64))

    def test_manifest_sorted_and_complete(self):
        files = {"b/data": b"\x00\xff", "a": b"\n", "SHA256SUMS": b"old"}
        before = manifest(files)
        self.assertEqual(before, "".join(hashlib.sha256(files[k]).hexdigest() + "  " + k + "\n"
                                         for k in ("a", "b/data")).encode())
        files["a"] = b"\r\n"
        self.assertNotEqual(before, manifest(files))

    def test_new_cli_alias_is_bytewise(self):
        with tempfile.TemporaryDirectory() as td:
            src = ROOT / "legacy/vectors/layers.nc"
            output = Path(td) / "test.aer"
            restored = Path(td) / "restored.nc"
            for cmd in (["pack", src, output, "--mode", "精确模式"], ["unpack", output, restored]):
                subprocess.run([sys.executable, "-m", "aer_nc", *cmd], cwd=ROOT,
                               stdout=subprocess.PIPE, check=True)
            self.assertEqual(src.read_bytes(), restored.read_bytes())

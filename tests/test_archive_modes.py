"""Public names must never change the profile literals used by older readers."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from aer_nc import pack, Reader
from aer_nc.core import main
from aer_nc.modes import MODES, LABELS, PROFILES
from aer_nc.validation import parse

V = Path(__file__).resolve().parents[1] / "legacy" / "vectors"


def command(*args):
    buf = io.StringIO()
    with patch("sys.argv", ["aer-nc", *map(str, args)]), redirect_stdout(buf):
        main()
    return buf.getvalue()


class ArchiveModes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_default(self):
        target = self.root / "data.aer"
        pack(V / "source.nc", target)
        with Reader(target) as r:
            self.assertEqual(r.mode, "compact")
            r.verify(V / "source.nc")

    def test_names_and_header(self):
        for code, (mode, label, wire) in enumerate(zip(MODES, LABELS, PROFILES)):
            target = self.root / (mode + ".aer")
            self.assertIn(mode, command("pack", V / "source.nc", target, "--mode", label))
            self.assertEqual(int.from_bytes(target.read_bytes()[10:12], "little"), code)
            self.assertEqual(json.loads(command("info", target, "--json"))["profile"], mode)
            self.assertEqual(json.loads(command("info", target, "--wire-json"))["profile"], wire)
            with Reader(target) as r:
                r.verify(V / "source.nc")
                self.assertEqual(r.mode, mode)
                self.assertEqual(r.doc["profile"], wire)
                if code:
                    with self.assertRaisesRegex(ValueError, "unpack"):
                        r.read("t")
                    dest = self.root / "restored.nc"
                    r.unpack(dest)
                    self.assertEqual(dest.read_bytes(), (V / "source.nc").read_bytes())

    def test_input_aliases(self):
        for mode, wire in zip(MODES, PROFILES):
            target = self.root / mode
            with self.assertWarnsRegex(FutureWarning, mode):
                pack(V / "source.nc", target, mode=wire)
            with Reader(target) as r:
                self.assertEqual(r.mode, mode)

    def test_unknown_mode(self):
        target = self.root / "bad.aer"
        with self.assertRaises(ValueError):
            pack(V / "source.nc", target, mode="auto")
        self.assertFalse(target.exists())

    def test_wire_is_strict(self):
        for mode in MODES:
            doc = json.loads((V / (mode + ".json")).read_text())
            doc["profile"] = mode
            with self.assertRaisesRegex(ValueError, "wire profile"):
                parse(json.dumps(doc).encode())

    def test_profile_header_mismatch(self):
        from hashlib import sha256
        blob = bytearray((V / "compact.aer").read_bytes())
        offset = int.from_bytes(blob[12:20], "little")
        blob[10] = 1
        blob[32:64] = sha256(blob[:32] + blob[offset:]).digest()
        target = self.root / "conflict.aer"
        target.write_bytes(blob)
        with self.assertRaises(ValueError):
            Reader(target)

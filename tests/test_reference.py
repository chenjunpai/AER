import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np

from aer_nc import codec, reference


class Decode(unittest.TestCase):
    def test_cross(self):
        seen = set()
        rng = np.random.default_rng(42)
        for i in range(80):
            shape = (i % 17 + 1, 23)
            y, x = np.indices(shape)
            a = rng.integers(-256, 256, shape, dtype="i4")
            for sample in (
                a,
                a.cumsum(1),
                a.cumsum(0).cumsum(1),
                x + y,
                np.zeros(shape),
                rng.integers(0, 2**32, shape, "u4"),
                rng.integers(-32768, 32768, shape, "i4"),
                np.where((x + y) % 5 == 0, 1000, 0),
            ):
                b = codec.encode(sample)
                seen.add(b[0])
                self.assertTrue(
                    np.array_equal(reference.decode(b, shape), sample.astype("u4"))
                )
        self.assertTrue(set(range(7)) <= seen)

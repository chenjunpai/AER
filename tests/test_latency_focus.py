import math
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.latency_focus import make_wrf_queries
from tools.zarr_compare import crosses_reference_boundary


class FakeNetCDF:
    @staticmethod
    def fullname(schema, variable):
        return "/" + variable["name"]

    @staticmethod
    def dtype(type_id):
        return np.dtype("<f4")

    @staticmethod
    def slab(link, type_id, start, shape):
        return bytes(math.prod(shape) * 4)


class FocusedLatencyProtocolTests(unittest.TestCase):
    def test_wrf_manifest_has_942_unique_in_range_crossings(self):
        dims = [("Time", 157, False), ("south_north", 231, False), ("west_east", 321, False)]
        schema = {"groups": [{"name": "", "dims": dims}], "vars": []}
        for name in ("SST", "UOCE", "VOCE", "SEAICE"):
            schema["vars"].append({"name": name, "type": 5, "shape": [157, 231, 321],
                                   "dims": [[0, 0], [0, 1], [0, 2]]})
        queries = make_wrf_queries(schema, [None] * 4, FakeNetCDF(), 128, 42)
        self.assertEqual(len(queries), 2892)
        self.assertEqual(len({query["query_id"] for query in queries}), len(queries))
        cross = [query for query in queries if query["kind"] == "cross_block_window"]
        self.assertEqual(len(cross), 942)
        for query in queries:
            variable = schema["vars"][query["variable_index"]]
            self.assertTrue(all(a >= 0 and n > 0 and a + n <= limit for a, n, limit in
                                zip(query["start"], query["shape"], variable["shape"])))
            self.assertEqual(query["actually_crosses_tile_boundary"],
                             crosses_reference_boundary(query["start"], query["shape"]))
        self.assertTrue(all(query["actually_crosses_tile_boundary"] for query in cross))

    def test_reference_crossing_uses_either_spatial_axis(self):
        self.assertTrue(crosses_reference_boundary([0, 112, 20], [1, 32, 4]))
        self.assertTrue(crosses_reference_boundary([0, 20, 240], [1, 4, 32]))
        self.assertFalse(crosses_reference_boundary([0, 0, 0], [1, 128, 128]))
        self.assertFalse(crosses_reference_boundary([0, 128, 128], [1, 128, 128]))


if __name__ == "__main__":
    unittest.main()

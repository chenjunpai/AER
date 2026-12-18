import unittest
import numpy as np
from aer_nc.codec import encode, decode
class Balanced(unittest.TestCase):
    def test_bits(self):
        rng=np.random.default_rng(42)
        for h,w in [(1,1),(16,16),(37,67),(128,128),(256,256)]:
            y,x=np.indices((h,w))
            for a in [(x+3*y+rng.integers(0,8,(h,w))).astype("u4"),rng.integers(0,2**32,(h,w),dtype="u4")]:
                for ref in [None,(x+2*y).astype("i4")]:
                    b=encode(a,"balanced",ref)
                    self.assertEqual(decode(b,a.shape,ref).tobytes(),a.tobytes())

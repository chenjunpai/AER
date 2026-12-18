import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import types
import unittest
from unittest import mock
import numpy as np
from aer_nc import Reader, pack, migrate, plan, codec, reference
from aer_nc.core import digest
from aer_nc import ncbridge as nc
from aer_nc.native import library_names
from aer_nc.pages import HEADER, ROW, ENTRY, Writer, CAP, count
from aer_nc.transform import invert, compress, zread
from aer_nc.words import offer_word
from tools.standalone import verify

V = Path(__file__).resolve().parents[1]/"vectors"


class RevisionFour(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.arc=self.folder/"test.aer"

    def test_interop(self):
        for name,expected in json.loads((V/"expected.json").read_text()).items():
            path=V/(name+".aer")
            self.assertEqual(digest(path),expected["file_sha256"])
            self.assertEqual(verify(path),expected["canonical_sha256"])
            with Reader(path) as r:
                self.assertEqual(r.revision,4)
                r.verify()
                h=hashlib.sha256()
                for _,_,_,row in r.stream():
                    h.update(row)
                self.assertEqual(h.hexdigest(),expected["canonical_sha256"])

    def test_real_paging(self):
        with Reader(V/"paged.aer") as r:
            self.assertEqual(len(r.index.cache),0)
            self.assertEqual((r.index.pages,len(r.rec)),(2,1028))
            self.assertEqual(r.block(1027),r.block(1023))
            self.assertEqual(r.depth[1027],1)
            self.assertEqual(len(r.index.cache),2)
            r.verify(V/"paged.nc")
            self.assertEqual(r.read("t",(slice(1023,None),slice(0,2),slice(1,4))).shape,(5,2,3))
            r.unpack(self.folder/"out.nc")
            r.verify(self.folder/"out.nc")
        self.assertEqual(plan(V/"paged.nc")["external_pages"],2)

    def test_bad_page(self):
        with Reader(V/"bad-page.aer") as r:
            r.block(0)
            with self.assertRaisesRegex(ValueError,"page digest"):
                r.block(1027)
            with self.assertRaises(ValueError):
                r.verify()
            with self.assertRaises(ValueError):
                r.unpack(self.folder/"bad.nc")
            self.assertFalse((self.folder/"bad.nc").exists())

    def test_descriptor_constraints(self):
        blob=(V/"paged.aer").read_bytes()
        magic,v,m,off,size,n,_=HEADER.unpack(blob[:64])
        for field in (0,8,16,20,28):
            root=bytearray(zread(blob[off:],n))
            root[-2*ENTRY.size+field]^=1
            z=compress(root)
            pre=HEADER.pack(magic,v,m,off,len(z),n,bytes(32))[:32]
            self.arc.write_bytes(pre+hashlib.sha256(pre+z).digest()+blob[64:off]+z)
            with self.assertRaises(ValueError):
                with Reader(self.arc) as r:
                    r.verify()

    def test_pivot_vectors(self):
        for v in json.loads((V/"pivot.json").read_text()):
            b=bytes.fromhex(v["encoded_hex"])
            ref=None
            if "parent_hex" in v:
                ref=np.frombuffer(bytes.fromhex(v["parent_hex"]),"<i4").reshape(v["shape"])
            for fn in (codec.decode,reference.decode):
                self.assertEqual(fn(b,v["shape"],ref).astype("<u4").tobytes().hex(),v["decoded_hex"])
                for bad in (b[:-1],b+b"\0",b"\x16"+b[1:]):
                    with self.assertRaises(ValueError):
                        fn(bad,v["shape"],ref)
                if ref is not None:
                    with self.assertRaises(ValueError):
                        fn(b,v["shape"])
            with self.assertRaises(ValueError):
                invert(b"I"+b,624,4,v["shape"],revision=3)

    def test_words(self):
        for t in (1,3,4,5,6,7,8,9,10,11):
            w=nc.dtype(t).itemsize
            dt=np.dtype("<u%d"%w)
            a=np.arange(31*33,dtype="u8").astype(dt).reshape(31,33)
            a[::7,::3]=np.iinfo(dt).max
            raw=a.tobytes()
            for parent in (None,(a+np.array(12,dtype=dt)).tobytes()):
                for engine in ("portable","aer"):
                    b=offer_word(raw,t,a.shape,parent,engine,bytes(8*len(raw)))
                    self.assertEqual(invert(b,len(raw),t,a.shape,parent),raw)
                    with self.assertRaises(Exception):
                        invert(b[:-1],len(raw),t,a.shape,parent)

    def test_boundaries_and_lru(self):
        for n in (0,1,CAP,CAP+1,CAP*5+3):
            raw=b"q"
            sha=hashlib.sha256(raw).digest()
            data=raw*n
            meta=dict(profile="exact",source_size=n,source_sha256=hashlib.sha256(data).hexdigest(),tile=128)
            with self.arc.open("wb") as f, Writer(f,self.folder) as w:
                for _ in range(n):
                    w.emit(b"Rq",1,sha)
                w.finish(meta)
            with Reader(self.arc) as r:
                r.verify()
                self.assertEqual(len(r.rec),n)
                self.assertLessEqual(len(r.index.cache),4)
                if n:
                    self.assertEqual(r.block(0),raw)
                self.assertEqual(r.index.inline is None,n>CAP)
            self.assertEqual(verify(self.arc),meta["source_sha256"])

    def test_deep_chain(self):
        with Reader(V/"paged.aer") as src:
            with self.arc.open("wb") as f, Writer(f,self.folder) as w:
                for i,row in enumerate(src.rec):
                    off,size,n,tag,rawhash,_,back=row
                    src.f.seek(off)
                    data=src.f.read(size)
                    if 1016 <= i < 1026:
                        data,back,rawhash=b"K",1,src.rec[1015][4]
                    w.emit(data,n,bytes.fromhex(rawhash),back)
                w.finish(src.doc)
        with Reader(self.arc) as r:
            with self.assertRaisesRegex(ValueError,"depth"):
                r.block(1024)
            with self.assertRaisesRegex(ValueError,"depth"):
                r.verify()

    def test_native_library_platform_names(self):
        with mock.patch("aer_nc.native.os.name","nt"):
            self.assertEqual(library_names(),("libaer.dll","aer.dll"))
        with mock.patch("aer_nc.native.os.name","posix"), \
                mock.patch("aer_nc.native.sys.platform","darwin"):
            self.assertEqual(library_names(),("libaer.dylib",))
        with mock.patch("aer_nc.native.os.name","posix"), \
                mock.patch("aer_nc.native.sys.platform","linux"):
            self.assertEqual(library_names(),("libaer.so",))

    def test_auditwheel_netcdf_discovery(self):
        package=self.folder/"site-packages"/"netCDF4"
        bundled=self.folder/"site-packages"/"netCDF4.libs"
        package.mkdir(parents=True)
        bundled.mkdir()
        module=package/"_netCDF4.abi3.so"
        library=bundled/"libnetcdf-3622e713.so.22"
        module.touch()
        library.touch()
        fake=types.SimpleNamespace(__file__=str(module))
        with mock.patch.dict(sys.modules,{"netCDF4":fake}), \
                mock.patch.dict(os.environ,{"AER_NETCDF_LIB":""}):
            self.assertIn(str(library),nc.netcdf_candidates())

    def test_semantic_export(self):
        src=V/"paged.nc"
        for engine in ("portable","stream","aer"):
            dest=self.folder/engine
            pack(src,dest,engine=engine,check="export")
            with Reader(dest) as r:
                r.verify(src)
                self.assertEqual(len(r.rec),1028)
                self.assertEqual(r.revision,4)
                self.assertTrue(any(x[3]=="K" for x in r.rec))
                self.assertTrue(any(x[3]=="F" for x in r.rec))

    def test_migrate(self):
        src=V/"paged.aer"
        migrate(src,self.arc)
        with Reader(src) as a, Reader(self.arc) as b:
            self.assertEqual(list(a.rec),list(b.rec))
            self.assertEqual(list(a.blocks),list(b.blocks))

    def test_count_without_scan(self):
        self.assertEqual(count([1966080,128,128],128),1966080)
        self.assertEqual(count([3,0,123],32),0)
        self.assertEqual(count([65537],128),2)
        self.assertEqual(count([],128),1)
        self.assertEqual(count([3,5,33,31],32),30)
        self.assertEqual((HEADER.size,ENTRY.size,ROW.size),(64,60,75))

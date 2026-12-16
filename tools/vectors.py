"""Recreate public synthetic conformance vectors. Run from the release root."""

import base64
import json
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aer_nc.modes import WIRE
from aer_nc import codec, reference
from aer_nc import ncbridge as nc
from aer_nc.core import directory, Reader, hashb, pack
from aer_nc.transform import choose, compress


def save(p, x):
    p.write_text(json.dumps(x, ensure_ascii=False, indent=2) + "\n")


def attr(k, b):
    return [k, 2, len(b), base64.b64encode(b).decode()]


def build(root):
    root.mkdir(exist_ok=True)
    y, x = np.indices((32, 32))
    a = (y * 32 + x).astype("<i4")
    q = (a % 19 + 2 * x).astype("<i4")
    f = (a * 0.125 + 250).astype("<f4")
    f2 = f.copy()
    f2.view("<u4")[::5, ::4] = 0x7FC0FAFA
    dims = [["time", 4, False], ["lat", 32, False], ["lon", 32, False]]
    schema = {
        "format": 1,
        "groups": [
            dict(
                parent=None,
                name="",
                dims=dims,
                attrs=[attr("title", b"AER synthetic test")],
            )
        ],
        "vars": [],
    }

    def var(name, t, idx, attrs=[]):
        schema["vars"].append(
            dict(
                g=0,
                name=name,
                type=t,
                shape=[dims[d][1] for d in idx],
                dims=[[0, d] for d in idx],
                attrs=attrs,
            )
        )

    var(
        "time",
        4,
        [0],
        [attr("units", b"hours since 2000-01-01"), attr("calendar", b"standard")],
    )
    var("lat", 5, [1], [attr("units", b"degrees_north")])
    var("lon", 5, [2], [attr("units", b"degrees_east")])
    var("flag", 4, [1, 2])
    var("t", 5, [0, 1, 2], [attr("units", b"K")])
    var("masked", 5, [1, 2])

    def special(a):
        return a.astype("<f4").tobytes()

    def plane(a):
        d = a.copy()
        d[:, 1:] -= d[:, :-1]
        d[1:] -= d[:-1]
        zig = ((d << 1) ^ (d >> 31)).astype("<u2")
        return b"\x02" + compress(zig.view("u1").reshape(-1, 2).T.tobytes())

    lat = special(np.arange(32) - 12)
    lon = special(np.arange(32) + 100)
    t = np.arange(4, dtype="<i4").tobytes()
    par = struct.pack("<dh", 250, -3)
    raw = [
        t,
        lat,
        lon,
        q.tobytes(),
        special(f),
        special(f + 0.125),
        special(f),
        special(f + 0.25),
        special(f2),
    ]
    coded = [
        b"R" + t,
        b"Z" + compress(lat),
        b"S" + compress(np.frombuffer(lon, "u1").reshape(-1, 4).T.tobytes()),
        b"I" + codec.encode(q),
        b"A" + par + codec.encode(a),
        b"T" + par + codec.encode(np.ones_like(a)),
        b"P" + par + plane(a),
        b"D" + par + plane(np.full_like(a, 2)),
        choose(raw[-1], 5, (32, 32), None, "aer"),
    ]
    mask = ~np.isfinite(f2)
    side = compress(
        np.packbits(mask.ravel(), bitorder="little").tobytes() + f2[mask].tobytes()
    )
    coded[-1] = b"M" + struct.pack("<II", len(side), int(mask.sum())) + side + coded[4]
    # Use the CDF-1 public fixture as the compact source and as the bytewise input.
    with tempfile.TemporaryDirectory(dir=root) as td:
        src = Path(td) / "source.nc"
        with nc.dataset(src, schema) as links:
            for v, l, b in zip(
                schema["vars"], links, raw[:4] + [b"".join(raw[4:8]), raw[-1]]
            ):
                nc.slab(l, v["type"], [0] * len(v["shape"]), v["shape"], b)
        source = src.read_bytes()
    (root / "source.nc").write_bytes(source)
    for k, mode in enumerate(["compact", "bytewise"]):
        doc = {
            "profile": WIRE[mode],
            "source_size": len(source),
            "source_sha256": hashb(source),
            "tile": 32,
            "records": [],
        }
        payload = b""
        if not k:
            doc["schema"] = schema
        for b, u in zip(coded, raw) if not k else [(b"Z" + compress(source), source)]:
            doc["records"].append(
                [
                    64 + len(payload),
                    len(b),
                    len(u),
                    chr(b[0]),
                    hashb(u),
                    hashb(b),
                    int(b[:1] in (b"T", b"D")),
                ]
            )
            payload += b
        header, index = directory(doc, 64 + len(payload))
        arc = root / (mode + ".aer")
        arc.write_bytes(header + payload + index)
        save(root / (mode + ".json"), doc)
        with Reader(arc) as r:
            r.verify()
            r.verify(root / "source.nc")
    found = {}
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
            if b[0] not in found:
                assert np.array_equal(reference.decode(b, shape), sample.astype("u4"))
                found[b[0]] = dict(
                    shape=shape,
                    encoded_hex=b.hex(),
                    decoded_hex=sample.astype("<u4").tobytes().hex(),
                )
    assert set(range(7)) <= set(found)
    import ctypes as C

    for mode in range(7, 15):
        sh = (19, 21)
        a = rng.integers(-500, 500, sh, dtype="i4")
        ref = rng.integers(-100, 100, sh, dtype="i4")
        coeff = rng.integers(-80, 80, 64, dtype="<i2")
        dest = C.create_string_buffer(1 + a.nbytes)
        n = codec.lib.aer_try(
            a.ctypes.data,
            sh[1],
            sh[0],
            dest,
            len(dest),
            mode,
            coeff.ctypes.data,
            ref.ctypes.data,
        )
        assert n
        b = dest.raw[:n]
        item = dict(
            shape=sh, encoded_hex=b.hex(), decoded_hex=a.astype("<u4").tobytes().hex()
        )
        if mode >= 13:
            item["parent_hex"] = ref.astype("<i4").tobytes().hex()
        found[mode] = item
    save(root / "tiles.json", [found[i] for i in range(15)])
    dims = [
        ["time", 3, False],
        ["pressure_level", 2, False],
        ["y", 32, False],
        ["x", 32, False],
    ]
    v = dict(
        name="t",
        type=5,
        g=0,
        shape=[3, 2, 32, 32],
        attrs=[],
        dims=[[0, i] for i in range(4)],
    )
    schema = dict(
        format=1, groups=[dict(name="", parent=None, dims=dims, attrs=[])], vars=[v]
    )
    base = rng.integers(0, 1000, (32, 32))
    change = rng.integers(0, 100, (32, 32))
    fields = np.array(
        [[base + step * change + level * 3 for level in range(2)] for step in range(3)],
        "<f4",
    )
    with nc.dataset(root / "layers.nc", schema) as links:
        nc.slab(links[0], 5, [0] * 4, v["shape"], fields.tobytes())
    pack(root / "layers.nc", root / "layers.aer")
    with Reader(root / "layers.aer") as reader:
        save(root / "layers.json", reader.doc)
        assert {1, 2} <= set(row[6] for row in reader.rec)
        source = reader.doc
        blob = (root / "layers.aer").read_bytes()
        payload = blob[64 : 64 + sum(r[1] for r in reader.rec)]
        reader.rec[2][-1] = 1
        hd, idx = directory(source, 64 + len(payload))
        (root / "bad-parent.aer").write_bytes(hd + payload + idx)
        source["records"] = []
    payload = b""
    a = fields.reshape(6, 32, 32).astype("i4")
    for i, mode in enumerate([11, 13, 14, 13, 14, 13]):
        distance = 0 if not i else 1 if i % 2 else 2
        parent = a[i - distance] if distance else np.zeros_like(a[0])
        innovation = a[i] - parent
        coeff = rng.integers(-50, 50, 64, dtype="<i2")
        dest = C.create_string_buffer(4097)
        n = codec.lib.aer_try(
            innovation.ctypes.data,
            32,
            32,
            dest,
            len(dest),
            mode,
            coeff.ctypes.data,
            parent.ctypes.data,
        )
        assert 0 < n <= 4086
        b = (b"T" if distance else b"A") + struct.pack("<dh", 0.0, 0) + dest.raw[:n]
        raw = a[i].astype("<f4").tobytes()
        source["records"].append(
            [
                64 + len(payload),
                len(b),
                len(raw),
                chr(b[0]),
                hashb(raw),
                hashb(b),
                distance,
            ]
        )
        payload += b
    hd, idx = directory(source, 64 + len(payload))
    (root / "joint.aer").write_bytes(hd + payload + idx)
    save(root / "joint.json", source)
    with Reader(root / "joint.aer") as reader:
        reader.verify(root / "layers.nc")

    for name, offset in [("bad-block", 65), ("bad-index", -1)]:
        blob = bytearray((root / "compact.aer").read_bytes())
        blob[offset] ^= 1
        (root / (name + ".aer")).write_bytes(blob)


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "vectors"))

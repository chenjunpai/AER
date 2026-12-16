"""Verify the ERA5 pressure-level benchmark. Compares raw bytes plus xarray selections."""

import sys, random, hashlib, time, json
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import xarray as xr
from aer_nc import Reader, ncbridge as nc
from aer_nc.backend import AERBackend
from aer_nc.core import digest

src, arc = map(Path, sys.argv[1:])
with Reader(arc) as r, nc.dataset(src) as (s, links):
    r.verify(src)
    summary = {}
    tests = []
    names = "z q t u v".split()
    for name in names:
        vi, first, end = r.map["/" + name]
        assert s["vars"][vi]["shape"] == [48, 8, 128, 128]
        refs = Counter()
        modes = Counter()
        for row in r.rec[first:end]:
            refs[{0: "independent", 1: "level", 8: "time"}[row[-1]]] += 1
            r.f.seek(row[0] + 11)
            modes[r.f.read(1)[0] if row[3] in ("T", "A") else row[3]] += 1
        summary[name] = dict(
            payload=sum(x[1] for x in r.rec[first:end]), refs=refs, modes=modes
        )
        tests.extend((name, k, j) for k in range(48) for j in range(8))
    rng = random.Random(30)
    rng.shuffle(tests)
    elapsed = 0
    for name, k, j in tests:
        y, x = rng.randrange(98), rng.randrange(88)
        vi, _, _ = r.map["/" + name]
        sel = [slice(k, k + 1), slice(j, j + 1), slice(y, y + 31), slice(x, x + 41)]
        tick = time.perf_counter()
        raw = r.read(name, sel).tobytes()
        elapsed += time.perf_counter() - tick
        assert raw == nc.slab(links[vi], 5, [k, j, y, x], [1, 1, 31, 41])
    with xr.open_dataset(arc, engine=AERBackend) as ds:
        for name in names:
            vi, _, _ = r.map["/" + name]
            data = ds[name].sel(pressure_level=500).values
            assert data.tobytes() == nc.slab(
                links[vi], 5, [0, 4, 0, 0], [48, 1, 128, 128]
            )
    sha = hashlib.sha256()
    tick = time.perf_counter()
    for *_, raw in r.stream():
        sha.update(raw)
    secs = time.perf_counter() - tick
    print(
        json.dumps(
            dict(
                input_sha256=digest(src),
                archive_sha256=digest(arc),
                bytes=arc.stat().st_size,
                canonical_sha256=sha.hexdigest(),
                canonical_stream_seconds=round(secs, 3),
                random_windows=len(tests),
                random_read_seconds=round(elapsed, 3),
                xarray_500hPa_planes=len(names) * 48,
                fields=summary,
                depth_histogram=Counter(r.depth[6:]),
                mean_reads=1 + sum(r.depth[6:]) / len(tests),
            ),
            indent=2,
        )
    )

# Changelog

## 5.0.1 · 2026-12-17

- Retain wire revision 4 and reuse the 4.0.0 bilingual README structure and distribution layout.
- Accept `精确模式` and retain `精确模型` in CLI and Python inputs. Keep on-disk profile literals unchanged.
- Compare Windows and POSIX library basenames consistently, retaining the recorded digest checks. Resolve the loaded NetCDF-C image for hashing when the system returns a soname. Record the paired encoder search setting.
- Add the actual spatial chunk crossing indicator alongside the historical query definition. Validate the new field when present.
- Add two-way 4.0.0 interoperability checks, reproducible source and binary assembly, clean-tree verification, a reference-input runner, and per-group Zarr results with scope and timing boundaries.

## 5.0.0 · Engineering baseline

- Introduce `balanced`, sampled wide fitting, conditional native candidate search, and separate search statistics.
- Compare Zarr v3 and AER on matched fixed-width data. Retain complete inputs for separate AER science checks.
- Record individual query hashes, medians, first and repeat latency, memory and measured library identity. Use separately built native libraries.

## 4.0.0 · Wire revision 4

- Add paged indexing, constant and copy blocks, reversible storage-word prediction, and alternative integer prefixes.
- See [original results](bench/4.0.0.md) and the [historical test protocol](bench/reproduce-4.0.0.md).

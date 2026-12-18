# Third-party notices

AER-NC itself is distributed under the MIT license in `LICENSE`. Dependencies are not relicensed by this project. The identifiers below were read from the installed package metadata in the recorded acceptance environment; package builds can bundle additional components, so the license files in each selected distribution remain authoritative.

| Component | Role | Installed metadata |
|---|---|---|
| NumPy | Array storage and fitting | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| zstandard / Zstandard | Frame compression | BSD-3-Clause for the Python distribution; Zstandard itself has its own license notices |
| netCDF4 / NetCDF-C | Typed NetCDF access | MIT for netCDF4; native NetCDF-C, HDF5 and compression libraries retain their respective notices |
| Zarr | Experimental v3 comparison stores | MIT |
| NumCodecs | Experimental Blosc and shuffle codecs | MIT |
| xarray | Optional scientific backend | Apache-2.0 |
| cftime | Optional CF time decoding | MIT |
| psutil | Benchmark process/RSS monitoring | BSD-3-Clause |
| Matplotlib | Pareto summary plots | PSF-based license; see the installed distribution notices |
| ReportLab | Optional bilingual specification PDF generation | BSD-3-Clause |
| FontTools | Optional font conversion for PDF generation | MIT |
| Noto Sans CJK SC | Embedded font subsets in the manuals | [SIL OFL 1.1](docs/Noto-OFL.txt) |

The packages exclude research inputs, native dependency libraries and Python environments. The GitHub bundle includes a pure-Python Wheel and zipapp of AER-NC itself. See [reproduction instructions](REPRODUCE.md) for the historical experiment environment.

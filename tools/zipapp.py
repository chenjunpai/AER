from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def add(z, name, b):
    info = ZipInfo(name, (2025, 1, 1, 0, 0, 0))
    info.external_attr = 0o644 << 16
    z.writestr(info, b, compress_type=ZIP_DEFLATED)


with ZipFile("aer-nc.pyz", "w") as z:
    add(z, "__main__.py", b"from aer_nc.core import cli\ncli()\n")
    for p in sorted(Path("aer_nc").glob("*.py")):
        add(z, p.as_posix(), p.read_bytes())

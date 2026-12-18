"""Build a deterministic single-file AER-NC zipapp from the local package."""
import os
import time
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def add(z, name, b, timestamp):
    info = ZipInfo(name, timestamp)
    info.external_attr = 0o644 << 16
    info.create_system = 3
    z.writestr(info, b, compress_type=ZIP_DEFLATED, compresslevel=9)


def main():
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "1797465600"))
    timestamp = time.gmtime(epoch)[:6]
    with ZipFile("aer-nc.pyz", "w") as z:
        add(z, "__main__.py", b"from aer_nc.core import cli\ncli()\n", timestamp)
        for p in sorted(Path("aer_nc").glob("*.py"), key=lambda item: item.as_posix()):
            add(z, p.as_posix(), p.read_bytes(), timestamp)


if __name__ == "__main__":
    main()

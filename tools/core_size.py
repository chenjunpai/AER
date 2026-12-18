"""Measure integer-decoder .text bytes in a COFF or ELF object file."""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path


def coff_sections(data: bytes):
    if len(data) < 20:
        raise ValueError("truncated COFF header")
    count = struct.unpack_from("<H", data, 2)[0]
    optional = struct.unpack_from("<H", data, 16)[0]
    offset = 20 + optional
    sections = []
    for _ in range(count):
        if offset + 40 > len(data):
            raise ValueError("truncated COFF section table")
        raw_name = data[offset:offset + 8].rstrip(b"\0")
        name = raw_name.decode("ascii")
        raw_size = struct.unpack_from("<I", data, offset + 16)[0]
        sections.append((name, raw_size))
        offset += 40
    return sections


def elf_sections(data: bytes):
    if data[:4] != b"\x7fELF" or len(data) < 64:
        raise ValueError("not an ELF object")
    bits, byte_order = data[4], data[5]
    if bits not in (1, 2) or byte_order not in (1, 2):
        raise ValueError("unsupported ELF encoding")
    endian = "<" if byte_order == 1 else ">"
    if bits == 2:
        header = struct.unpack_from(endian + "HHIQQQIHHHHHH", data, 16)
        shoff, shentsize, shnum, shstrndx = header[5], header[10], header[11], header[12]
        fmt = endian + "IIQQQQIIQQ"
    else:
        header = struct.unpack_from(endian + "HHIIIIIHHHHHH", data, 16)
        shoff, shentsize, shnum, shstrndx = header[5], header[10], header[11], header[12]
        fmt = endian + "IIIIIIIIII"
    sections = []
    for index in range(shnum):
        values = struct.unpack_from(fmt, data, shoff + index * shentsize)
        sections.append({"name_offset": values[0], "offset": values[4], "size": values[5]})
    strings = sections[shstrndx]
    table = data[strings["offset"]:strings["offset"] + strings["size"]]
    result = []
    for section in sections:
        start = section["name_offset"]
        end = table.find(b"\0", start)
        result.append((table[start:end].decode("ascii"), section["size"]))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("object", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = args.object.read_bytes()
    sections = elf_sections(data) if data[:4] == b"\x7fELF" else coff_sections(data)
    selected = [(name, size) for name, size in sections if name == ".text" or name.startswith(".text$")]
    if not selected:
        raise SystemExit("No .text section found")
    report = {
        "protocol": "aer-core-size-v1",
        "status": "PASS",
        "object": args.object.name,
        "object_sha256": hashlib.sha256(data).hexdigest(),
        "object_bytes": len(data),
        "compile_scope": "-Os -DAER_DECODE_ONLY integer decoder object; excludes archive container, Python, Zstandard and NetCDF-C",
        "text_bytes": sum(size for _, size in selected),
        "text_sections": [{"name": name, "bytes": size} for name, size in selected],
        "all_sections": [{"name": name, "bytes": size} for name, size in sections],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

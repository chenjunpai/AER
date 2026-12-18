"""Build the C99 tile library with a GCC-compatible compiler, including zig cc."""
from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", default=os.getenv("AER_CC"), help="compiler command, e.g. 'python -m ziglang cc'")
    parser.add_argument("--sanitize", action="store_true", help="enable AddressSanitizer and UBSan")
    parser.add_argument("--decode-only", action="store_true", help="build only the integer decoder")
    parser.add_argument("--output", type=Path, help="override output path, preserving the normal library during instrumented builds")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    command = shlex.split(args.cc) if args.cc else next(
        ([path] for name in ("cc", "gcc", "clang") if (path := shutil.which(name))), []
    )
    if not command:
        raise SystemExit("No GCC-compatible C compiler found; set AER_CC or use --cc 'python -m ziglang cc'")
    if os.name == "nt":
        shared = ["-shared"]
    elif sys.platform == "darwin":
        shared = ["-fPIC", "-dynamiclib"]
    else:
        shared = ["-fPIC", "-shared"]
    if args.output:
        output = args.output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
    elif os.name == "nt":
        output = root / "aer_nc" / "libaer.dll"
    elif sys.platform == "darwin":
        output = root / "aer_nc" / "libaer.dylib"
    else:
        output = root / "aer_nc" / "libaer.so"
    flags = ["-std=c99", "-Wall", "-Wextra", "-Wpedantic", "-Wconversion", "-Wshadow"]
    flags += ["-O1", "-g", "-fsanitize=address,undefined", "-fno-omit-frame-pointer"] if args.sanitize else ["-O3"]
    if args.decode_only:
        flags.append("-DAER_DECODE_ONLY")
    compile_command = [*command, *flags, *shared, str(root / "aer_nc" / "aer.c"), "-o", str(output)]
    print("Compiler:", " ".join(command), flush=True)
    subprocess.run([*command, "--version"], check=True)
    print("Command:", shlex.join(compile_command), flush=True)
    try:
        subprocess.run(compile_command, check=True)
    except Exception:
        output.unlink(missing_ok=True)
        raise
    print(f"Built {output.name}: {output.stat().st_size} bytes", flush=True)


if __name__ == "__main__":
    main()

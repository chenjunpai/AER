"""Run one acceptance command and preserve its exact exit code and output."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("a command is required after --")
    if args.output.exists() or args.log.exists():
        parser.error("evidence outputs must be new")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.log.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    result = subprocess.run(command, capture_output=True, text=True, errors="replace", env=os.environ.copy())
    elapsed = time.perf_counter() - started
    args.log.write_text(result.stdout + result.stderr, encoding="utf-8")
    report = {"command": command, "exit_code": result.returncode, "elapsed_seconds": elapsed,
              "status": "PASS" if result.returncode == 0 else "FAIL", "log": args.log.name}
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(result.stdout, end="")
    print(result.stderr, end="", file=sys.stderr)
    print(json.dumps(report))
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()

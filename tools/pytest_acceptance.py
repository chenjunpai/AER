"""Run pytest with raw logs, JUnit counts and explicit native-library identity."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--platform-label", required=True)
    parser.add_argument("--native-lib", type=Path)
    parser.add_argument("--sanitizer", action="store_true")
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.output.exists() or args.log.exists():
        parser.error("evidence outputs must be new")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.log.parent.mkdir(parents=True, exist_ok=True)
    pytest_args = args.pytest_args[1:] if args.pytest_args[:1] == ["--"] else args.pytest_args
    env = os.environ.copy()
    for key in ("AER3_TILE_LIB", "AER4_TILE_LIB", "PYTHONPATH", "PYTHONHOME"):
        env.pop(key, None)
    if args.native_lib:
        env["AER4_TILE_LIB"] = str(args.native_lib.resolve())
    env.update(PYTHONHASHSEED="0", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temporary:
        junit = Path(temporary) / "pytest.xml"
        command = [sys.executable, "-m", "pytest", "-q", f"--junitxml={junit}", *pytest_args]
        started = time.perf_counter()
        result = subprocess.run(command, capture_output=True, text=True, errors="replace", env=env)
        elapsed = time.perf_counter() - started
        raw = result.stdout + result.stderr
        args.log.write_text(raw, encoding="utf-8")
        counts = {"collected": None, "passed": None, "failed": None, "errors": None, "skipped": None}
        skip_reasons = {}
        if junit.is_file():
            root = ET.parse(junit).getroot()
            suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
            # A root testsuite may contain nested suites; use only top-level totals.
            if root.tag == "testsuites":
                suites = list(root.findall("testsuite"))
            totals = {key: sum(int(suite.attrib.get(key, 0)) for suite in suites)
                      for key in ("tests", "failures", "errors", "skipped")}
            counts = {"collected": totals["tests"],
                      "passed": totals["tests"] - totals["failures"] - totals["errors"] - totals["skipped"],
                      "failed": totals["failures"], "errors": totals["errors"], "skipped": totals["skipped"]}
            for case in root.iter("testcase"):
                for skipped in case.findall("skipped"):
                    reason = skipped.attrib.get("message", "unspecified")
                    skip_reasons[reason] = skip_reasons.get(reason, 0) + 1
        else:
            match = re.search(r"(\d+)\s+passed", raw)
            if match:
                counts["passed"] = int(match.group(1))
    library = None
    if args.native_lib:
        path = args.native_lib.resolve()
        library = {"path": str(path), "sha256": digest(path), "bytes": path.stat().st_size}
    report = {"protocol": "aer-pytest-acceptance-v1", "platform_label": args.platform_label,
              "python": sys.version, "command": command, "exit_code": result.returncode,
              "elapsed_seconds": elapsed, "status": "PASS" if result.returncode == 0 else "FAIL",
              **counts, "skip_reasons": skip_reasons, "native_library": library,
              "sanitizer_requested": args.sanitizer,
              "scope": "actual pytest execution; local WSL is not hosted CI"}
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(raw, end="")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()

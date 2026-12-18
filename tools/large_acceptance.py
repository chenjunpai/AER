"""Run and validate the 129 MiB CDF-2/NC4 and sparse 5 GiB offset regressions."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.evidence.mkdir(parents=True, exist_ok=True)
    cases = [
        ("large-cdf2", [sys.executable, str(root / "tools/large.py"), "--mib", "129", "--dir", str(args.work_dir)]),
        ("large-nc4", [sys.executable, str(root / "tools/large.py"), "--mib", "129", "--nc4", "--dir", str(args.work_dir)]),
        ("offset-5gib", [sys.executable, str(root / "tools/offset.py"), "--gib", "5", "--dir", str(args.work_dir)]),
    ]
    records = []
    errors = []
    for label, command in cases:
        started = time.perf_counter()
        result = subprocess.run(command, cwd=root, env=os.environ.copy(), capture_output=True, text=True, errors="replace")
        raw = result.stdout + result.stderr
        log = args.evidence / f"{label}.log"
        log.write_text("COMMAND: " + subprocess.list2cmdline(command) + "\n" + raw
                       + f"\nEXIT_CODE: {result.returncode}\n", encoding="utf-8")
        item = {"label": label, "command": command, "exit_code": result.returncode,
                "elapsed_seconds": time.perf_counter() - started, "log": log.name}
        try:
            item["result"] = json.loads(result.stdout[result.stdout.index("{"):])
        except (ValueError, json.JSONDecodeError) as exc:
            item["parse_error"] = repr(exc)
            errors.append(f"{label}: no valid JSON result")
        records.append(item)
        if result.returncode:
            errors.append(f"{label}: exit {result.returncode}")
    for item in records[:2]:
        data = item.get("result", {})
        expected_format = "CDF-2" if item["label"] == "large-cdf2" else "NC4"
        if (data.get("format") != expected_format or data.get("logical_bytes") != 129 * 1024 * 1024
                or data.get("blocks") != 129 * 16 or data.get("verified") is not True
                or not data.get("input_sha256") or not data.get("archive_sha256")):
            errors.append(item["label"] + ": size, paging or full-source verification mismatch")
    offset = records[-1].get("result", {})
    if (offset.get("archive_bytes", 0) <= 5 << 30 or offset.get("last_offset", 0) <= 5 << 30
            or offset.get("mode") != "bytewise" or len(offset.get("verified_blocks", [])) < 2
            or not offset.get("source_sha256")):
        errors.append("offset-5gib: sparse 64-bit offset verification mismatch")
    report = {"protocol": "aer-large-offset-acceptance-v1", "status": "PASS" if not errors else "FAIL",
              "scope": "synthetic 129 MiB paging and sparse 5 GiB Bytewise offsets; not meteorological throughput",
              "cases": records, "errors": errors}
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "cases": len(records), "errors": errors}, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

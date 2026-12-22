#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Administrator-only adapter from run_ntfs_scan.ps1 to the treemap-cli extension.

treemap-cli (https://pypi.org/project/treemap-cli/) is a native Rust/Python
extension that reads a live NTFS volume's Master File Table. This wrapper keeps
the project's elevation check, log/summary format and CSV output contract.
Install the pinned dependency with ``python -m pip install -r requirements.txt``.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
from pathlib import Path
import sys
import time
import traceback


STARTED = time.perf_counter()


def log(message: str, log_path: str | None) -> None:
    line = f"[{time.perf_counter() - STARTED:7.2f}s] {message}"
    print(line, flush=True)
    if log_path:
        with open(log_path, "a", encoding="utf-8") as stream:
            stream.write(line + "\n")


def is_admin() -> bool:
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def normalize_drive(value: str) -> str:
    cleaned = value.strip().upper().rstrip("\\").rstrip(":")
    if len(cleaned) != 1 or not cleaned.isalpha():
        raise ValueError("--drive must be a local drive letter such as C: or C:\\")
    return cleaned + ":"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--drive", default="C:", help="local NTFS drive letter, for example C:")
    ap.add_argument("--csv", default=None, help="write treemap-cli's scan inventory CSV here")
    ap.add_argument("--summary", default=None, help="optional JSON summary path")
    ap.add_argument("--log", default=None, help="optional log path")
    args = ap.parse_args()

    if os.name != "nt":
        print("Windows only.", file=sys.stderr)
        return 4
    if not is_admin():
        message = (
            "Administrator rights are required. Run scripts/run_ntfs_scan.ps1, which "
            "elevates via UAC. Non-admin fallback is not supported."
        )
        print(message, file=sys.stderr)
        if args.log:
            with open(args.log, "w", encoding="utf-8") as stream:
                stream.write(message + "\n")
        return 3

    try:
        import treemap_cli as tm
    except ImportError:
        requirements = Path(__file__).resolve().parent.parent / "requirements.txt"
        message = (
            "treemap-cli is not installed for this Python interpreter. Run: "
            f'"{sys.executable}" -m pip install -r "{requirements}"'
        )
        print(message, file=sys.stderr)
        if args.log:
            with open(args.log, "w", encoding="utf-8") as stream:
                stream.write(message + "\n")
        return 4

    try:
        drive = normalize_drive(args.drive)
        log(f"treemap-cli {tm.__version__}: starting Administrator-only NTFS MFT scan of {drive}", args.log)
        scan = tm.scan(drive, method="mft", hardlinks="once")
        if scan.method != "mft":
            raise RuntimeError(f"treemap-cli did not use the MFT method (method={scan.method!r}).")

        root = scan.root
        log(
            f"scan complete: method={scan.method} seconds={scan.elapsed:.3f} errors={scan.errors} "
            f"files={root.files} folders={root.dirs} logical={root.size} allocated={root.allocated}",
            args.log,
        )

        csv_seconds = None
        csv_bytes = None
        if args.csv:
            t0 = time.perf_counter()
            scan.to_csv(args.csv)
            csv_seconds = round(time.perf_counter() - t0, 3)
            csv_bytes = os.path.getsize(args.csv)
            log(f"wrote CSV {args.csv} ({csv_bytes} bytes) in {csv_seconds}s", args.log)

        stats = {
            "method": scan.method,
            "hardlinks": "once",
            "scan_seconds": round(scan.elapsed, 3),
            "scan_errors": int(scan.errors),
            "csv_seconds": csv_seconds,
            "csv_bytes": csv_bytes,
            "nodes": len(scan),
            "root_tree_file_bytes": int(root.size),
            "root_tree_allocated_bytes": int(root.allocated),
            "root_tree_files": int(root.files),
            "root_tree_folders": int(root.dirs),
        }
        result = {
            "drive": drive,
            "library": {"name": "treemap-cli", "version": tm.__version__},
            "seconds": round(time.perf_counter() - STARTED, 2),
            "stats": stats,
            "csv": args.csv,
        }
        if args.summary:
            with open(args.summary, "w", encoding="utf-8") as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
        log(f"summary: {json.dumps(stats, ensure_ascii=False)}", args.log)
        return 0
    except Exception:
        message = traceback.format_exc()
        print(message, file=sys.stderr)
        if args.log:
            with open(args.log, "a", encoding="utf-8") as stream:
                stream.write(message + "\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

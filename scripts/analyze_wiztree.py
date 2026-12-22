#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Read a WizTree CSV export and print the handful of views needed for cleanup decisions.

Works with WizTree 4.x CSV exports (UTF-8, localized column labels). It streams the
file so multi-million-row C: reports do not have to fit in memory.

Examples (PowerShell):
  python analyze_wiztree.py C_before.csv --summary --top-files 25 --ext
  python analyze_wiztree.py C_before.csv --children "$env:LOCALAPPDATA"
  python analyze_wiztree.py C_before.csv --prefix "$env:LOCALAPPDATA\\Temp" --top-files 30
"""

from __future__ import annotations

import argparse
import csv
import heapq
import os
import sys
from collections import defaultdict


def fmt_bytes(n: float) -> str:
    """Format with Windows-style 1024-based units."""
    value = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(value) < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{value:.2f} TB"


def parse_int(value: str) -> int:
    return int(value.strip())


def iter_wiztree_rows(csv_path: str):
    """Yield WizTree data rows, skipping its generated-message and header lines."""
    with open(csv_path, "r", encoding="utf-8-sig", newline="", errors="replace") as f:
        reader = csv.reader(f)
        header = None
        for fields in reader:
            if len(fields) < 7:
                continue
            try:
                logical = parse_int(fields[1])
                allocated_raw = parse_int(fields[2])
            except (ValueError, IndexError):
                if header is None and len(fields) >= 7 and ("名称" in fields[0] or "name" in fields[0].lower()):
                    header = fields
                continue
            allocated_field = fields[2].strip()
            hardlink = allocated_field.startswith("0") and allocated_raw > 0
            yield {
                "name": fields[0],
                "is_dir": fields[0].endswith("\\"),
                "size": logical,
                "allocated": allocated_raw,
                # WizTree prefixes a hard-link's allocated value with 0. A hard
                # link must not be counted as extra disk usage in file-level sums.
                "alloc_nonhardlink": 0 if hardlink else allocated_raw,
                "hardlink": hardlink,
                "modified": fields[3] if len(fields) > 3 else "",
                "files": int(fields[5] or 0) if fields[5].lstrip("-").isdigit() else 0,
                "folders": int(fields[6] or 0) if fields[6].lstrip("-").isdigit() else 0,
                "extra": fields[7:],
                "header": header,
            }


def is_under(path: str, parent: str) -> bool:
    """Case-insensitive Windows ancestor test, excluding parent itself."""
    prefix = parent.rstrip("\\") + "\\"
    return path[: len(prefix)].casefold() == prefix.casefold()


def direct_child_name(path: str, parent: str) -> str | None:
    if not is_under(path, parent):
        return None
    rest = path[len(parent.rstrip("\\") + "\\") :].rstrip("\\")
    if rest and "\\" not in rest:
        return rest
    return None


def normalize_path(path: str) -> str:
    stripped = path.rstrip("\\")
    return stripped or path


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", help="WizTree CSV export")
    ap.add_argument("--summary", action="store_true", help="show root totals and immediate children")
    ap.add_argument("--children", action="append", default=[], metavar="DIR", help="list immediate children of this directory (repeatable)")
    ap.add_argument("--child-top", type=int, default=30, help="number of children to show per directory (default: 30)")
    ap.add_argument("--prefix", default=None, help="restrict top-file and extension views to this directory")
    ap.add_argument("--top-files", type=int, default=20, help="number of largest files to show; 0 disables (default: 20)")
    ap.add_argument("--ext", action="store_true", help="aggregate files by extension")
    ap.add_argument("--ext-top", type=int, default=25, help="number of extensions to show (default: 25)")
    args = ap.parse_args()
    if not (args.summary or args.children or args.prefix or args.ext):
        args.summary = True

    root = None
    root_path = ""
    top_children: dict[int, dict[str, dict]] = {i: {} for i in range(len(args.children))}
    summary_children: dict[str, dict] = {}
    topn = max(0, args.top_files)
    heap: list[tuple[int, str, str, str]] = []
    ext_stats: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    total_rows = 0
    file_rows = 0

    prefix_norm = normalize_path(args.prefix) if args.prefix else None
    for row in iter_wiztree_rows(args.csv):
        total_rows += 1
        name = row["name"]
        if root is None:
            root = row
            root_path = normalize_path(name)
        if args.summary:
            child = direct_child_name(name, root_path)
            if child is not None:
                summary_children[child] = row
        for i, parent in enumerate(args.children):
            child = direct_child_name(name, parent)
            if child is not None:
                top_children[i][child] = row
        if not row["is_dir"]:
            file_rows += 1
            in_scope = prefix_norm is None or is_under(name, prefix_norm)
            if in_scope and topn:
                item = (row["size"], name, row["modified"], name)
                if len(heap) < topn:
                    heapq.heappush(heap, item)
                elif item[0] > heap[0][0]:
                    heapq.heapreplace(heap, item)
            if args.ext and in_scope:
                ext = os.path.splitext(name)[1].lower() or "(no extension)"
                ext_stats[ext][0] += row["size"]
                ext_stats[ext][1] += row["alloc_nonhardlink"]
                ext_stats[ext][2] += 1

    if root is None:
        print("ERROR: no WizTree data rows found.", file=sys.stderr)
        return 2

    print(f"SOURCE: {args.csv}")
    print(
        f"ROOT: {root['name']}  logical={fmt_bytes(root['size'])}  allocated={fmt_bytes(root['allocated'])}  "
        f"files={root['files']:,}  folders={root['folders']:,}"
    )
    if root["extra"]:
        header = root["header"] or []
        bits = []
        for i, value in enumerate(root["extra"]):
            label = header[7 + i] if len(header) > 7 + i else f"col{7 + i}"
            bits.append(f"{label}={value}")
        print("CAPACITY: " + ", ".join(bits))
    print(f"ROWS: {total_rows:,} (files={file_rows:,})")

    def print_children(title: str, children: dict[str, dict]):
        print(f"\n== DIRECT CHILDREN OF {title} ==")
        ordered = sorted(children.items(), key=lambda kv: kv[1]["allocated"], reverse=True)
        total = sum(v["allocated"] for v in children.values())
        print(f"Children allocated total: {fmt_bytes(total)}; names={len(ordered)}")
        print(f"{'Allocated':>13} {'Logical':>13} {'Files':>10}  Name")
        for child, rec in ordered[: max(1, args.child_top)]:
            mark = "/" if rec["is_dir"] else ""
            print(f"{fmt_bytes(rec['allocated']):>13} {fmt_bytes(rec['size']):>13} {rec['files']:>10,}  {child}{mark}")
        if len(ordered) > args.child_top:
            print(f"... {len(ordered) - args.child_top} more entries hidden; increase --child-top to see them.")

    if args.summary:
        print_children(root_path, summary_children)
    for i, parent in enumerate(args.children):
        print_children(parent, top_children[i])

    if args.top_files and heap:
        print(f"\n== LARGEST FILES IN SCOPE (top {len(heap)}) ==")
        for size, _name, modified, name in sorted(heap, reverse=True):
            print(f"{fmt_bytes(size):>13}  {modified}  {name}")

    if args.ext and ext_stats:
        print("\n== BY EXTENSION ==")
        print(f"{'Logical':>13} {'Alloc*':>13} {'Files':>10}  Extension")
        for ext, (logical, allocated, count) in sorted(ext_stats.items(), key=lambda kv: kv[1][0], reverse=True)[: args.ext_top]:
            print(f"{fmt_bytes(logical):>13} {fmt_bytes(allocated):>13} {count:>10,}  {ext}")
        print("* Alloc skips WizTree-marked hard links, so it can differ from folder totals.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

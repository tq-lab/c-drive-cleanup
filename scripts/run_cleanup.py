#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Safely execute an explicitly approved cleanup manifest.

Default mode is a DRY RUN: it validates paths and measures them but deletes nothing.
Real deletion requires both ``--execute`` and an approval.confirmed == true entry in
the manifest. Only exact paths listed in the manifest are touched.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import sys
import time
from pathlib import Path


def norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def is_reparse(path: str) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return bool(getattr(st, "st_file_attributes", 0) & 0x400)


def measure(path: str, already_checked: bool = False) -> tuple[int, int]:
    """Return (file_count, logical_bytes). Never follows symbolic links/junctions."""
    if not os.path.lexists(path) or is_reparse(path):
        return 0, 0
    if os.path.isfile(path):
        return 1, os.lstat(path).st_size
    files = 0
    size = 0
    for root, dirnames, filenames in os.walk(path, topdown=True, followlinks=False):
        # os.walk does not follow directory symlinks/junctions when followlinks=False,
        # but pruning them here also avoids descending into Windows reparse dirs.
        dirnames[:] = [d for d in dirnames if not is_reparse(os.path.join(root, d))]
        for name in filenames:
            p = os.path.join(root, name)
            try:
                st = os.lstat(p)
                if getattr(st, "st_file_attributes", 0) & 0x400:
                    continue
                files += 1
                size += st.st_size
            except OSError:
                continue
    return files, size


def _on_remove_error(func, path, exc_info):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        raise exc_info[1]


def not_allowed_root(path: str) -> str | None:
    """Reject broad roots. Specific cache/tool folders are allowed."""
    expanded = os.path.expandvars(path)
    if any(ch in path for ch in "*?[]"):
        return "wildcards are not allowed"
    if ".." in Path(path).parts:
        return "'..' path segments are not allowed"
    if not os.path.isabs(expanded):
        return "path must be absolute"
    p = norm(expanded)
    drive, tail = os.path.splitdrive(p)
    if tail.strip("\\/") == "":
        return "a drive root cannot be an allowed root"
    home = norm(os.path.expanduser("~"))
    blocked = {
        norm(os.environ.get("SystemRoot", r"C:\Windows")),
        norm(os.environ.get("ProgramFiles", r"C:\Program Files")),
        norm(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
        norm(os.environ.get("ProgramData", r"C:\ProgramData")),
        norm(os.environ.get("SystemDrive", "C:") + "\\Users"),
        home,
    }
    for leaf in ("AppData", r"AppData\Local", r"AppData\Roaming", r"AppData\LocalLow", "Desktop", "Documents", "Downloads"):
        blocked.add(norm(os.path.join(home, leaf)))
    if p in blocked:
        return "this directory is too broad to serve as an allowed root; point at a specific cache/tool folder instead"
    return None


def validate_manifest(data: dict) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    roots = data.get("allowed_roots")
    items = data.get("items")
    if not isinstance(roots, list) or not roots:
        errors.append("manifest.allowed_roots must be a non-empty array")
        roots = []
    if not isinstance(items, list) or not items:
        errors.append("manifest.items must be a non-empty array")
        items = []
    roots_norm = []
    for root in roots:
        if not isinstance(root, str) or not root.strip():
            errors.append(f"invalid allowed_root: {root!r}")
            continue
        reason = not_allowed_root(root)
        if reason:
            errors.append(f"unsafe allowed_root {root!r}: {reason}")
            continue
        roots_norm.append(norm(os.path.expandvars(root)))

    seen = set()
    cleaned = []
    for i, raw in enumerate(items):
        if not isinstance(raw, dict) or not isinstance(raw.get("path"), str) or not raw["path"].strip():
            errors.append(f"items[{i}] must be an object with a non-empty string path")
            continue
        original = raw["path"]
        if any(ch in original for ch in "*?[]"):
            errors.append(f"wildcards are not allowed: {original}")
            continue
        if ".." in Path(original).parts or not os.path.isabs(original):
            errors.append(f"path must be absolute without '..': {original}")
            continue
        p = norm(original)
        if p in seen:
            errors.append(f"duplicate path: {original}")
            continue
        inside = False
        for root in roots_norm:
            try:
                inside = os.path.commonpath([p, root]) == root and (p == root or p.startswith(root + os.sep))
            except ValueError:
                inside = False
            if inside:
                break
        if not inside:
            errors.append(f"path is not inside an allowed_root: {original}")
            continue
        seen.add(p)
        item = dict(raw)
        item["_norm"] = p
        cleaned.append(item)

    # Overlapping paths are ambiguous and make "before" sizes double-count.
    ordered = sorted(cleaned, key=lambda x: len(x["_norm"]))
    for idx, item in enumerate(ordered):
        for other in ordered[idx + 1 :]:
            if other["_norm"].startswith(item["_norm"] + os.sep):
                errors.append(f"overlapping cleanup targets: {item['path']} contains {other['path']}")
    return cleaned, errors


def format_size(n: float) -> str:
    return f"{n / 1024**3:.2f} GiB"


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", required=True, help="JSON manifest approved by the user")
    ap.add_argument("--execute", action="store_true", help="actually delete; without this it is a dry run")
    ap.add_argument("--log", default=None, help="JSON result log (default: cleanup-log.json beside manifest)")
    args = ap.parse_args()

    manifest_path = Path(args.manifest).resolve()
    data = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    items, errors = validate_manifest(data)
    if errors:
        print("MANIFEST REJECTED", file=sys.stderr)
        for e in errors:
            print("  - " + e, file=sys.stderr)
        return 2
    approved = bool(data.get("approval", {}).get("confirmed") is True)
    if args.execute and not approved:
        print("REFUSED: approval.confirmed must be true before --execute. Only set it after the user explicitly approved the exact path list.", file=sys.stderr)
        return 2

    mode = "EXECUTE" if args.execute else "DRY RUN"
    print(f"MODE: {mode}")
    print(f"MANIFEST: {manifest_path}")
    print(f"APPROVAL_CONFIRMED: {approved}")
    if not approved:
        print("NOTE: preview only; execution will be refused until the user approves and approval.confirmed is set true.")
    print(f"TARGETS: {len(items)}")

    system_drive = os.environ.get("SystemDrive", "C:") + "\\"
    before_free = shutil.disk_usage(system_drive).free
    print(f"FREE_BEFORE: {format_size(before_free)}")
    records = []
    had_issue = False
    for i, item in enumerate(items, 1):
        p = item["path"]
        category = item.get("category", "")
        rec = {"path": p, "category": category, "existed": os.path.lexists(p), "_norm": item["_norm"]}
        if not rec["existed"]:
            rec.update(status="already-absent" if args.execute else "missing", error=None)
            print(f"[{i:02d}/{len(items)}] {'ABSENT' if args.execute else 'MISSING':7} {p}")
            records.append(rec)
            continue
        if is_reparse(p):
            had_issue = True
            rec.update(status="refused-reparse", error="target is a symlink/junction; this script will not delete through or unlink a reparse point")
            print(f"[{i:02d}/{len(items)}] REFUSED  {p}")
            print("    symbolic link / directory junction — handle with migration tooling, not cleanup")
            records.append(rec)
            continue

        files, logical = measure(p)
        rec["files_before"] = files
        rec["logical_bytes_before"] = logical
        if not args.execute:
            rec["status"] = "would-delete"
            print(f"[{i:02d}/{len(items)}] DRY RUN  {format_size(logical):>10}  {files:>8,} files  {p}")
            records.append(rec)
            continue

        t0 = time.time()
        try:
            if os.path.isdir(p):
                shutil.rmtree(p, onerror=_on_remove_error)
            else:
                os.chmod(p, stat.S_IWRITE)
                os.unlink(p)
            rec["error"] = None
            rec["status"] = "deleted" if not os.path.lexists(p) else "partial"
        except Exception as exc:
            rec["error"] = f"{type(exc).__name__}: {exc}"
            rec["status"] = "deleted" if not os.path.lexists(p) else "partial"
        had_issue = had_issue or rec["status"] != "deleted"
        rec["seconds"] = round(time.time() - t0, 2)
        if rec["status"] == "deleted":
            print(f"[{i:02d}/{len(items)}] REMOVED  {format_size(logical):>10}  {files:>8,} files  {p}")
        else:
            print(f"[{i:02d}/{len(items)}] PARTIAL  {format_size(logical):>10}  {files:>8,} files  {p}")
            print(f"    {rec['error']} — file is in use; close the owning app with user consent and retry later")
        records.append(rec)

    after_free = shutil.disk_usage(system_drive).free
    summary = {
        "mode": mode,
        "manifest": str(manifest_path),
        "approval": data.get("approval", {}),
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
        "system_drive": system_drive,
        "free_before_bytes": before_free,
        "free_after_bytes": after_free,
        "free_delta_gib": round((after_free - before_free) / 1024**3, 3),
        "items": records,
    }
    log_path = Path(args.log) if args.log else manifest_path.with_name("cleanup-log.json")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"FREE_AFTER: {format_size(after_free)}  (delta {(after_free - before_free) / 1024**3:+.2f} GiB)")
    print(f"LOG: {log_path}")
    if not args.execute:
        print("DRY RUN COMPLETE — no file was deleted.")
        return 0
    bad = [r for r in records if r.get("status") in ("partial", "refused-reparse")]
    absent = sum(1 for r in records if r.get("status") == "already-absent")
    removed = sum(1 for r in records if r.get("status") == "deleted")
    print(f"COMPLETE: {removed} deleted fully; {absent} already absent; {len(bad)} need review")
    for r in bad:
        print(f"  {r.get('status')}: {r['path']} :: {r.get('error', '')}")
    return 2 if had_issue else 0


if __name__ == "__main__":
    raise SystemExit(main())

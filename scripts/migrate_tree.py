#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Move a cache/tool directory to another drive, then keep its original path via a junction.

Default mode is a DRY RUN. Execution requires --execute after explicit user approval.

Safety sequence:
  1. copy regular files/dirs with Robocopy (without following reparse points)
  2. recreate symbolic links and junctions explicitly, remapping internal targets
  3. verify counts, bytes, link targets and up to 3 SHA-256 samples
  4. rename the original to a backup, create the junction, verify it
  5. only then remove the old C-drive backup

If the final switch is blocked because an application has the source open, the
verified E-drive copy and the original source are both preserved. Close the holder
with user consent and run the same command again: the existing target is resumed
and verified before the switch is retried.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path


REPARSE_ATTR = 0x400
ROBOCOPY = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "Robocopy.exe")


def is_reparse(st: os.stat_result) -> bool:
    return bool(getattr(st, "st_file_attributes", 0) & REPARSE_ATTR)


def is_junction(path: str) -> bool:
    fn = getattr(os.path, "isjunction", None)
    if fn is not None:
        try:
            return bool(fn(path))
        except OSError:
            return False
    return False


def strip_long_prefix(path: str) -> str:
    # Python may return an NT object path for a junction. New-Item in
    # PowerShell can additionally store targets as \\?\Global\D:\...
    for prefix in ("\\\\?\\Global\\", "\\??\\Global\\", "\\\\?\\", "\\??\\"):
        if path.startswith(prefix):
            return path[len(prefix) :]
    return path


def link_target_normalized(path: str) -> str:
    return os.path.normcase(os.path.normpath(strip_long_prefix(path)))


def is_within(child: str, parent: str) -> bool:
    c = os.path.normcase(os.path.abspath(strip_long_prefix(child)))
    p = os.path.normcase(os.path.abspath(strip_long_prefix(parent)))
    return c == p or c.startswith(p + os.sep)


def map_target(kind: str, target: str, src: str, dst: str) -> str:
    """Remap an absolute internal link target to the destination; keep relative links as-is."""
    clean = strip_long_prefix(target)
    if kind == "symlink" and not os.path.isabs(clean):
        return target
    if is_within(clean, src):
        return dst + clean[len(src) :]
    return target


def scan_tree(root: str) -> dict:
    files = 0
    dirs = 0
    total = 0
    links = []
    samples = []
    for cur, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        for name in list(dirnames):
            p = os.path.join(cur, name)
            st = os.lstat(p)
            if is_reparse(st) or os.path.islink(p):
                kind = "symlink" if os.path.islink(p) else ("junction" if is_junction(p) else "other")
                links.append({
                    "rel": os.path.relpath(p, root),
                    "kind": kind,
                    "target": os.readlink(p),
                    "target_is_dir": os.path.isdir(p) if kind == "symlink" else True,
                })
                dirnames.remove(name)
            else:
                dirs += 1
        for name in filenames:
            p = os.path.join(cur, name)
            st = os.lstat(p)
            if is_reparse(st) or os.path.islink(p):
                kind = "symlink" if os.path.islink(p) else "unknown-reparse"
                links.append({
                    "rel": os.path.relpath(p, root),
                    "kind": kind,
                    "target": os.readlink(p),
                    "target_is_dir": False,
                })
                continue
            files += 1
            total += st.st_size
            if len(samples) < 3 and 1024 * 1024 <= st.st_size <= 64 * 1024**2:
                samples.append(os.path.relpath(p, root))
    return {"files": files, "dirs": dirs, "bytes": total, "links": links, "samples": samples}


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(4 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _on_remove_error(func, path, exc_info):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        raise exc_info[1]


def ensure_links(src: str, dst: str, before: dict, log) -> tuple[int, list[str], list[str]]:
    """Create missing symlinks/junctions on the target. Return (created, skipped_broken, errors)."""
    created = 0
    skipped = []
    errors = []
    for link in before["links"]:
        rel, kind, original = link["rel"], link["kind"], link["target"]
        if kind not in ("symlink", "junction"):
            errors.append(f"unsupported reparse point type at {rel}; stop and inspect manually")
            continue
        dst_link = os.path.join(dst, rel)
        expected = map_target(kind, original, src, dst)
        if os.path.lexists(dst_link):
            got = os.readlink(dst_link) if (os.path.islink(dst_link) or is_junction(dst_link)) else None
            if got is not None and link_target_normalized(got) == link_target_normalized(expected):
                continue
            errors.append(f"unexpected existing item where link should be: {rel}")
            continue
        os.makedirs(os.path.dirname(dst_link), exist_ok=True)
        if kind == "junction":
            if not os.path.exists(expected):
                # It was already dangling in the source (e.g. an old package
                # version whose target folder no longer exists). No data exists
                # behind it; do not fabricate a target.
                skipped.append(rel)
                log.append(f"  omitted already-dangling junction: {rel}")
                continue
            cp = subprocess.run(
                ["cmd.exe", "/d", "/c", "mklink", "/J", dst_link, expected],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            if cp.returncode != 0:
                errors.append(f"mklink /J failed for {rel}: {(cp.stdout or b'').decode(errors='replace')}")
                continue
        else:
            try:
                os.symlink(expected, dst_link, target_is_directory=bool(link["target_is_dir"]))
            except OSError as exc:
                errors.append(f"symlink creation failed for {rel}: {exc}")
                continue
        created += 1
        log.append(f"  recreated {kind}: {rel} -> {expected}")
    return created, skipped, errors


def verify_tree(src: str, dst: str, before: dict, skipped: list[str], log) -> tuple[bool, list[str]]:
    after = scan_tree(dst)
    mismatches = []
    for key in ("files", "dirs", "bytes"):
        if before[key] != after[key]:
            mismatches.append(f"{key}: source={before[key]} target={after[key]}")
    expected_links = len([x for x in before["links"] if x["kind"] in ("symlink", "junction") and x["rel"] not in skipped])
    if len(after["links"]) != expected_links:
        mismatches.append(f"links: expected={expected_links} target={len(after['links'])}")
    after_by_rel = {x["rel"]: x for x in after["links"]}
    for link in before["links"]:
        rel = link["rel"]
        if rel in skipped:
            continue
        got = after_by_rel.get(rel)
        if not got:
            mismatches.append(f"missing link: {rel}")
            continue
        expected = map_target(link["kind"], link["target"], src, dst)
        if link_target_normalized(got["target"]) != link_target_normalized(expected):
            mismatches.append(f"link target differs: {rel}: got={got['target']} expected={expected}")
    for rel in before["samples"]:
        if sha256(os.path.join(src, rel)) != sha256(os.path.join(dst, rel)):
            mismatches.append(f"sample hash differs: {rel}")
    return not mismatches, mismatches


def run(args, rec: dict) -> dict:
    src = os.path.abspath(args.source).rstrip("\\")
    dst = os.path.abspath(args.target).rstrip("\\")
    rec.update({
        "source": src,
        "target": dst,
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
        "execute": bool(args.execute),
        "ok": False,
    })
    notes = []
    if src == dst:
        raise RuntimeError("source and target are the same")
    if not os.path.exists(src):
        raise RuntimeError("source does not exist")
    if is_reparse(os.lstat(src)):
        if os.path.isdir(src) and os.path.isdir(dst) and os.path.samefile(src, dst):
            rec.update(ok=True, already_migrated=True, completed_at=time.strftime("%Y-%m-%d %H:%M:%S"))
            print("ALREADY MIGRATED: source is already a junction to this target.")
            return rec
        raise RuntimeError(f"source is already a reparse point not equal to the target: {os.readlink(src)}")
    if not os.path.isdir(src):
        raise RuntimeError("source must be a directory")

    print("Scanning source (no link following)...", flush=True)
    before = scan_tree(src)
    rec["before"] = {k: before[k] for k in ("files", "dirs", "bytes")}
    rec["links"] = {"symlink": sum(1 for x in before["links"] if x["kind"] == "symlink"),
                    "junction": sum(1 for x in before["links"] if x["kind"] == "junction"),
                    "other": sum(1 for x in before["links"] if x["kind"] not in ("symlink", "junction"))}
    print(f"SOURCE: files={before['files']:,} dirs={before['dirs']:,} bytes={before['bytes']:,} links={rec['links']}")
    if any(x["kind"] not in ("symlink", "junction") for x in before["links"]):
        raise RuntimeError("source contains an unsupported reparse point; refusing to guess. Inspect manually.")
    if not args.execute:
        rec["status"] = "dry-run"
        rec["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
        print("DRY RUN ONLY — no copy or junction created. Re-run with --execute after user approval.")
        return rec

    src_drive = os.path.splitdrive(src)[0] + "\\"
    dst_drive = os.path.splitdrive(dst)[0] + "\\"
    rec["free_before"] = {src_drive: shutil.disk_usage(src_drive).free, dst_drive: shutil.disk_usage(dst_drive).free}
    if shutil.disk_usage(dst_drive).free < before["bytes"] + 1024**3:
        raise RuntimeError("target drive does not have enough free space with a safety margin")

    if os.path.lexists(dst):
        if not os.path.isdir(dst) or is_reparse(os.lstat(dst)):
            raise RuntimeError("target exists but is not a plain directory; refusing to reuse it")
        if os.path.samefile(src, dst):
            raise RuntimeError("source and target resolve to the same directory")
        print("Target already exists — treating it as a resumable copy (Robocopy will fill missing files; it will not purge).", flush=True)
        rec["resumed_target"] = True
    else:
        os.makedirs(dst, exist_ok=False)
        rec["resumed_target"] = False

    print("Copying regular files/directories with Robocopy (reparse points excluded)...", flush=True)
    cp = subprocess.run(
        [ROBOCOPY, src, dst, "/E", "/COPY:DAT", "/DCOPY:DAT", "/R:1", "/W:1", "/XJ", "/NFL", "/NDL", "/NP"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    rec["robocopy_exit"] = cp.returncode
    notes.append("ROBOCOPY OUTPUT (tail):\n" + (cp.stdout or b"").decode(errors="replace")[-1800:])
    print(f"Robocopy exit={cp.returncode}", flush=True)
    if cp.returncode >= 8:
        raise RuntimeError("Robocopy reported errors; target is incomplete and source was left untouched")

    created, skipped, link_errors = ensure_links(src, dst, before, notes)
    rec["links_created_on_resume"] = created
    rec["links_omitted_already_broken"] = skipped
    if link_errors:
        raise RuntimeError("link recreation failed: " + "; ".join(link_errors[:6]))
    print(f"Recreated links: {created}; omitted already-broken junctions: {len(skipped)}", flush=True)

    ok, mismatches = verify_tree(src, dst, before, skipped, notes)
    rec["verified"] = ok
    rec["samples_verified"] = len(before["samples"])
    if not ok:
        raise RuntimeError("target verification failed: " + "; ".join(mismatches[:10]))
    print("VERIFIED: file/dir counts, bytes, links and sample hashes match.", flush=True)

    backup = src + ".__migrating_backup_" + time.strftime("%Y%m%d_%H%M%S")
    try:
        os.rename(src, backup)
    except PermissionError as exc:
        rec["status"] = "source-locked"
        rec["target_copy_ready"] = True
        err = RuntimeError(
            f"SOURCE_LOCKED: another process has the source open ({exc}). "
            "The verified target copy and original source are intact. Close the owning app with user consent, then rerun the same --execute command to resume."
        )
        err.record = rec  # type: ignore[attr-defined]
        raise err from exc
    rec["backup"] = backup
    print("Renamed original to temporary backup.", flush=True)

    mk = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", src, dst], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if mk.returncode != 0:
        os.rename(backup, src)
        raise RuntimeError("mklink /J failed; original source restored: " + (mk.stdout or b"").decode(errors="replace"))
    if not os.path.isdir(src) or not os.path.samefile(src, dst):
        raise RuntimeError(f"junction verification failed. Original backup kept at: {backup}")
    print(f"JUNCTION ACTIVE: {src} -> {dst}", flush=True)

    print("Removing old C-drive backup...", flush=True)
    rd = subprocess.run(["cmd.exe", "/d", "/c", "rd", "/s", "/q", backup], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    rec["rd_exit"] = rd.returncode
    if os.path.lexists(backup):
        shutil.rmtree(backup, onerror=_on_remove_error)
    rec["backup_removed"] = not os.path.lexists(backup)
    if not rec["backup_removed"]:
        raise RuntimeError(f"migration switched but old backup could not be fully removed: {backup}")

    rec["free_after"] = {src_drive: shutil.disk_usage(src_drive).free, dst_drive: shutil.disk_usage(dst_drive).free}
    rec["ok"] = True
    rec["status"] = "migrated"
    rec["notes"] = notes
    rec["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    print(f"COMPLETE: {src} -> {dst}", flush=True)
    return rec


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, help="existing directory on C: (absolute path)")
    ap.add_argument("--target", required=True, help="new directory on another drive (absolute path)")
    ap.add_argument("--execute", action="store_true", help="perform the copy/switch; default is dry run")
    ap.add_argument("--log", default=None, help="optional JSON log path")
    args = ap.parse_args()

    rec: dict = {}
    code = 0
    try:
        rec = run(args, rec)
    except Exception as exc:
        rec = getattr(exc, "record", None) or rec
        rec.setdefault("ok", False)
        rec["error"] = f"{type(exc).__name__}: {exc}"
        rec["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
        print("ERROR:", rec["error"], file=sys.stderr)
        code = 2
    finally:
        if args.log:
            try:
                lp = Path(args.log)
                lp.parent.mkdir(parents=True, exist_ok=True)
                lp.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
                print("LOG:", lp)
            except Exception as exc:
                print("WARNING: could not write log:", exc, file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

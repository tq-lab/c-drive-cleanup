#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Read-only NTFS $MFT scanner for Windows.

Run this as Administrator. The launcher is scripts/run_ntfs_scan.ps1.
It reads the raw NTFS Master File Table to inventory files, sizes, allocated
clusters and directory totals without walking the directory tree.
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import os
import shutil
import struct
import sys
import time
import traceback
from array import array
from ctypes import wintypes


GENERIC_READ = 0x80000000
FILE_SHARE_ALL = 0x7
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
FSCTL_GET_NTFS_VOLUME_DATA = 0x00090064
FILE_MAGIC = b"FILE"
ATTR_STANDARD_INFORMATION = 0x10
ATTR_ATTRIBUTE_LIST = 0x20
ATTR_FILE_NAME = 0x30
ATTR_DATA = 0x80
ATTR_END = 0xFFFFFFFF
FILETIME_EPOCH_DELTA = 11644473600
CHUNK_SIZE = 32 * 1024 * 1024

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.DeviceIoControl.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
    wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
]
kernel32.DeviceIoControl.restype = wintypes.BOOL
kernel32.SetFilePointerEx.argtypes = [
    wintypes.HANDLE, ctypes.c_longlong, ctypes.POINTER(ctypes.c_longlong), wintypes.DWORD,
]
kernel32.SetFilePointerEx.restype = wintypes.BOOL
kernel32.ReadFile.argtypes = [
    wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
]
kernel32.ReadFile.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL


def u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def u64(b, o):
    return struct.unpack_from("<Q", b, o)[0]


def i64(b, o):
    return struct.unpack_from("<q", b, o)[0]


def read_at(handle, offset, size):
    newpos = ctypes.c_longlong(0)
    if not kernel32.SetFilePointerEx(handle, offset, ctypes.byref(newpos), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    buf = ctypes.create_string_buffer(size)
    got = wintypes.DWORD(0)
    if not kernel32.ReadFile(handle, buf, size, ctypes.byref(got), None):
        raise ctypes.WinError(ctypes.get_last_error())
    if got.value != size:
        raise IOError(f"short read at {offset}: got {got.value}, wanted {size}")
    return buf.raw


def decode_runs(buf, start, end):
    runs = []
    pos = start
    vcn = 0
    lcn = 0
    while pos < end:
        head = buf[pos]
        pos += 1
        if head == 0:
            break
        length_size = head & 0x0F
        offset_size = head >> 4
        if length_size == 0 or pos + length_size + offset_size > end:
            raise ValueError(f"bad runlist header at {pos - 1}: {head:#x}")
        run_len = int.from_bytes(buf[pos:pos + length_size], "little", signed=False)
        pos += length_size
        if offset_size:
            delta = int.from_bytes(buf[pos:pos + offset_size], "little", signed=True)
            pos += offset_size
            lcn += delta
            runs.append((vcn, run_len, lcn))
        else:
            runs.append((vcn, run_len, None))
        vcn += run_len
    return runs


def runlist_allocated_clusters(buf, start, end):
    """Count allocated clusters in mapping pairs, skipping sparse runs."""
    pos = start
    total = 0
    while pos < end:
        head = buf[pos]
        pos += 1
        if head == 0:
            break
        length_size = head & 0x0F
        offset_size = head >> 4
        if length_size == 0 or pos + length_size + offset_size > end:
            raise ValueError("bad data runlist")
        run_len = int.from_bytes(buf[pos:pos + length_size], "little", signed=False)
        pos += length_size
        if offset_size:
            total += run_len
            pos += offset_size
    return total


def apply_fixup(raw, bytes_per_sector):
    rec = bytearray(raw)
    usa_ofs = u16(rec, 4)
    usa_count = u16(rec, 6)
    if usa_count < 1 or usa_ofs + 2 * usa_count > len(rec):
        raise ValueError("bad USA header")
    usn = rec[usa_ofs:usa_ofs + 2]
    for i in range(1, usa_count):
        end = i * bytes_per_sector - 2
        if end + 2 > len(rec):
            raise ValueError("USA end beyond record")
        if rec[end:end + 2] != usn:
            raise ValueError("USA mismatch")
        rec[end:end + 2] = rec[usa_ofs + 2 * i:usa_ofs + 2 * i + 2]
    return rec


def open_volume(drive):
    drive = drive.rstrip("\\").rstrip(":")
    path = "\\\\.\\" + drive + ":"
    h = kernel32.CreateFileW(path, GENERIC_READ, FILE_SHARE_ALL, None, OPEN_EXISTING, 0, None)
    if h == INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())
    return h


def get_ntfs_volume_data(handle):
    out = ctypes.create_string_buffer(4096)
    got = wintypes.DWORD(0)
    if not kernel32.DeviceIoControl(handle, FSCTL_GET_NTFS_VOLUME_DATA, None, 0, out, 4096, ctypes.byref(got), None):
        raise ctypes.WinError(ctypes.get_last_error())
    vals = struct.unpack_from("<5q4I5q", out.raw, 0)
    keys = [
        "VolumeSerialNumber", "NumberSectors", "TotalClusters", "FreeClusters", "TotalReserved",
        "BytesPerSector", "BytesPerCluster", "BytesPerFileRecordSegment", "ClustersPerFileRecordSegment",
        "MftValidDataLength", "MftStartLcn", "Mft2StartLcn", "MftZoneStart", "MftZoneEnd",
    ]
    return dict(zip(keys, vals))


def record0_runs(handle, vol, bytes_per_record):
    raw = read_at(handle, vol["MftStartLcn"] * vol["BytesPerCluster"], bytes_per_record)
    if raw[:4] != FILE_MAGIC:
        raise ValueError("record 0 does not start with FILE")
    rec = apply_fixup(raw, vol["BytesPerSector"])
    pos = u16(rec, 0x14)
    end = u32(rec, 0x18)
    while pos + 0x10 <= end:
        atype = u32(rec, pos)
        alen = u32(rec, pos + 4)
        if atype == ATTR_END:
            break
        if alen < 0x10 or pos + alen > end:
            raise ValueError("bad record 0 attribute")
        if atype == ATTR_DATA and rec[pos + 8] and rec[pos + 9] == 0:
            runs = decode_runs(rec, pos + u16(rec, pos + 0x20), pos + alen)
            return runs
        pos += alen
    raise ValueError("record 0 has no unnamed non-resident $DATA")


def ft_to_local_string(ft):
    if not ft:
        return ""
    try:
        return time.strftime("%Y/%m/%d %H:%M:%S", time.localtime(ft / 10_000_000 - FILETIME_EPOCH_DELTA))
    except (OverflowError, OSError, ValueError):
        return ""


class MftScanner:
    def __init__(self, drive, log_path, csv_path, summary_path):
        cleaned = drive.strip().upper().rstrip("\\").rstrip(":")
        if len(cleaned) != 1 or not cleaned.isalpha():
            raise ValueError("--drive must be a local drive letter such as C: or C:\\")
        self.drive = cleaned
        self.root_path = self.drive + ":\\"
        self.log_path = log_path
        self.csv_path = csv_path
        self.summary_path = summary_path
        self.started = time.time()
        self.log_file = open(log_path, "w", encoding="utf-8", buffering=1) if log_path else None
        self.stats = {
            "mft_slots": 0, "unused_slots": 0, "extension_records": 0,
            "active_files": 0, "active_dirs": 0, "parse_errors": 0,
            "attr_list_records": 0, "no_name_records": 0, "orphan_dirs": 0,
            "active_file_bytes": 0, "active_allocated_bytes": 0,
            "mft_runs": 0, "sum_file_links": 0,
            "sum_dir_links": 0, "extra_alloc_clusters": 0,
            "extension_data_records": 0,
        }

    def log(self, message):
        line = f"[{time.time() - self.started:7.2f}s] {message}"
        print(line, flush=True)
        if self.log_file:
            self.log_file.write(line + "\n")
            self.log_file.flush()

    def run(self):
        t0 = time.time()
        h = open_volume(self.drive)
        try:
            vol = get_ntfs_volume_data(h)
            self.vol = vol
            bpc = vol["BytesPerCluster"]
            bps = vol["BytesPerSector"]
            rs = vol["BytesPerFileRecordSegment"]
            mft_len = vol["MftValidDataLength"]
            n = (mft_len + rs - 1) // rs
            self.log(
                f"volume data: clusters={vol['TotalClusters']} cluster={bpc}B record={rs}B "
                f"mft_len={mft_len} mft_slots={n}"
            )
            runs = record0_runs(h, vol, rs)
            runs = sorted(runs, key=lambda x: x[0])
            self.stats["mft_runs"] = len(runs)
            self.stats["mft_slots"] = n
            covered = sum(x[1] for x in runs if x[2] is not None) * bpc
            self.log(f"MFT has {len(runs)} runs, allocated bytes={covered}, expected={mft_len}")
            if covered < mft_len:
                raise ValueError("MFT runlist does not cover MftValidDataLength")

            self.n = n
            self.flags = bytearray(n)
            self.parent = array("I", [0]) * n
            self.sizes = array("Q", [0]) * n
            self.allocs = array("Q", [0]) * n
            self.ext_alloc = array("Q", [0]) * n
            self.ext_size = array("Q", [0]) * n
            self.mtime = array("Q", [0]) * n
            self.attrs = array("I", [0]) * n
            self.file_counts = array("I", [0]) * n
            self.folder_counts = array("I", [0]) * n
            self.names = [None] * n
            self.dir_ids = array("I")
            self.no_name_ids = []
            self.ext_names = {}

            parsed = 0
            for run_index, (vcn, clusters, lcn) in enumerate(runs, 1):
                if lcn is None:
                    continue
                logical_start = vcn * bpc
                if logical_start >= mft_len:
                    continue
                byte_len = min(clusters * bpc, mft_len - logical_start)
                phys = lcn * bpc
                pos = 0
                while pos < byte_len:
                    chunk_len = min(CHUNK_SIZE, byte_len - pos)
                    chunk = read_at(h, phys + pos, chunk_len)
                    rec_count = chunk_len // rs
                    base_id = (logical_start + pos) // rs
                    for j in range(rec_count):
                        rec_id = base_id + j
                        off = j * rs
                        if chunk[off:off + 4] != FILE_MAGIC:
                            self.stats["unused_slots"] += 1
                            continue
                        rec_flags = u16(chunk, off + 0x16)
                        if not (rec_flags & 1):
                            self.stats["unused_slots"] += 1
                            continue
                        base_ref = u64(chunk, off + 0x20)
                        if base_ref:
                            # Extension records hold extra attributes (especially
                            # further $DATA extents) referenced by $ATTRIBUTE_LIST.
                            self.stats["extension_records"] += 1
                            try:
                                ext = apply_fixup(chunk[off:off + rs], bps)
                                self._consume_extension(base_ref & 0xFFFFFFFFFFFF, ext)
                            except Exception:
                                self.stats["parse_errors"] += 1
                            continue
                        try:
                            rec = apply_fixup(chunk[off:off + rs], bps)
                        except Exception:
                            self.stats["parse_errors"] += 1
                            continue
                        try:
                            self._consume_record(rec_id, rec)
                            parsed += 1
                        except Exception:
                            self.stats["parse_errors"] += 1
                    pos += chunk_len
                if run_index % 4 == 0 or run_index == len(runs):
                    self.log(f"run {run_index}/{len(runs)} parsed_records={parsed} elapsed={time.time()-t0:.1f}s")

        finally:
            kernel32.CloseHandle(h)

        self.log(
            f"scan parsed: files={self.stats['active_files']} dirs={self.stats['active_dirs']} "
            f"parse_errors={self.stats['parse_errors']} attrlist={self.stats['attr_list_records']} "
            f"extensions={self.stats['extension_records']} ext_data_records={self.stats['extension_data_records']}"
        )
        self._finish_directories()
        self._write_csv()
        self._write_summary()

    def _consume_record(self, rec_id, rec):
        flags = u16(rec, 0x16)
        is_dir = bool(flags & 2)
        bytes_in_use = u32(rec, 0x18)
        pos = u16(rec, 0x14)
        std_attrs = 0
        mtime = 0
        best_name = None
        best_parent = 0
        best_pri = -1
        data_size = None
        alloc_clusters = 0
        has_attr_list = False
        rec_flags = 0x01 | (0x02 if is_dir else 0)
        limit = min(bytes_in_use, len(rec))
        while pos + 8 <= limit:
            atype = u32(rec, pos)
            if atype == ATTR_END:
                break
            alen = u32(rec, pos + 4)
            if alen < 16 or pos + alen > limit:
                break
            nonres = rec[pos + 8]
            name_len = rec[pos + 9]
            if atype == ATTR_STANDARD_INFORMATION and name_len == 0 and not nonres:
                vlen = u32(rec, pos + 0x10)
                voff = u16(rec, pos + 0x14)
                if voff + 0x24 <= alen and vlen >= 0x24:
                    std_attrs = u32(rec, pos + voff + 0x20)
                    mtime = u64(rec, pos + voff + 8)
            elif atype == ATTR_FILE_NAME and not nonres:
                vlen = u32(rec, pos + 0x10)
                voff = u16(rec, pos + 0x14)
                if vlen >= 0x42 and voff + vlen <= alen:
                    ns = rec[pos + voff + 0x41]
                    nchars = rec[pos + voff + 0x40]
                    if 0x42 + nchars * 2 <= vlen:
                        pri = 3 if ns in (1, 3) else (2 if ns == 0 else 1)
                        if pri > best_pri:
                            name_start = pos + voff + 0x42
                            best_name = bytes(rec[name_start:name_start + nchars * 2]).decode("utf-16-le", "replace")
                            best_parent = u64(rec, pos + voff) & 0xFFFFFFFFFFFF
                            best_pri = pri
            elif atype == ATTR_DATA and not is_dir:
                # Allocated space includes named $DATA streams (for example
                # $UsnJrnl:$J). The displayed logical size uses only the
                # unnamed stream, so do the same here.
                if nonres:
                    low_vcn = i64(rec, pos + 0x10)
                    ds = u64(rec, pos + 0x30)
                    if name_len == 0 and (low_vcn == 0 or data_size is None):
                        data_size = ds
                    mp = u16(rec, pos + 0x20)
                    try:
                        alloc_clusters += runlist_allocated_clusters(rec, pos + mp, pos + alen)
                    except Exception:
                        if low_vcn == 0:
                            alloc_clusters += (u64(rec, pos + 0x28) + self.vol["BytesPerCluster"] - 1) // self.vol["BytesPerCluster"]
                else:
                    ds = u32(rec, pos + 0x10)
                    if name_len == 0 and data_size is None:
                        data_size = ds
            elif atype == ATTR_ATTRIBUTE_LIST:
                has_attr_list = True
            pos += alen

        if has_attr_list:
            rec_flags |= 0x04
            self.stats["attr_list_records"] += 1
        if std_attrs & 0x400:
            rec_flags |= 0x08
        self.flags[rec_id] = rec_flags
        self.mtime[rec_id] = mtime
        self.attrs[rec_id] = std_attrs
        if best_name is None:
            self.stats["no_name_records"] += 1
            # Keep bit 7 as a "no name in base record" marker and bit 1 for
            # directory status. It is re-activated if an extension record
            # supplies a $FILE_NAME (the ordinary layout for most files).
            self.flags[rec_id] = 0x80 | (0x02 if is_dir else 0)
            self.names[rec_id] = None
            self.parent[rec_id] = 0
            self.sizes[rec_id] = data_size or 0
            self.allocs[rec_id] = alloc_clusters * self.vol["BytesPerCluster"]
            self.no_name_ids.append(rec_id)
            return
        self.names[rec_id] = best_name
        self.parent[rec_id] = best_parent
        link_count = u16(rec, 0x12)
        if is_dir:
            self.stats["active_dirs"] += 1
            self.stats["sum_dir_links"] += link_count
            self.dir_ids.append(rec_id)
            self.folder_counts[rec_id] = 1
        else:
            self.stats["active_files"] += 1
            self.stats["sum_file_links"] += link_count
            size = data_size or 0
            alloc = alloc_clusters * self.vol["BytesPerCluster"]
            self.sizes[rec_id] = size
            self.allocs[rec_id] = alloc

    def _consume_extension(self, base_id, rec):
        """Collect $DATA extents and $FILE_NAME attributes from an extension."""
        if base_id <= 0 or base_id >= self.n:
            return
        limit = min(u32(rec, 0x18), len(rec))
        pos = u16(rec, 0x14)
        clusters = 0
        size = 0
        while pos + 8 <= limit:
            atype = u32(rec, pos)
            if atype == ATTR_END:
                break
            alen = u32(rec, pos + 4)
            if alen < 16 or pos + alen > limit:
                break
            if atype == ATTR_DATA:
                if rec[pos + 8]:
                    clusters += runlist_allocated_clusters(rec, pos + u16(rec, pos + 0x20), pos + alen)
                    ds = u64(rec, pos + 0x30)
                else:
                    ds = u32(rec, pos + 0x10)
                if rec[pos + 9] == 0 and ds > size:
                    size = ds
            elif atype == ATTR_FILE_NAME and not rec[pos + 8]:
                vlen = u32(rec, pos + 0x10)
                voff = u16(rec, pos + 0x14)
                if vlen >= 0x42 and voff + vlen <= alen:
                    ns = rec[pos + voff + 0x41]
                    nchars = rec[pos + voff + 0x40]
                    if 0x42 + nchars * 2 <= vlen:
                        pri = 3 if ns in (1, 3) else (2 if ns == 0 else 1)
                        old = self.ext_names.get(base_id)
                        if old is None or pri > old[0]:
                            name_start = pos + voff + 0x42
                            name = bytes(rec[name_start:name_start + nchars * 2]).decode("utf-16-le", "replace")
                            parent = u64(rec, pos + voff) & 0xFFFFFFFFFFFF
                            self.ext_names[base_id] = (pri, parent, name)
            pos += alen
        self.ext_alloc[base_id] += clusters
        self.ext_size[base_id] = max(self.ext_size[base_id], size)
        if clusters or size:
            self.stats["extension_data_records"] += 1
            self.stats["extra_alloc_clusters"] += clusters

    def _apply_extension_extras_and_aggregate(self):
        """Merge extension $DATA, add files into parent buckets, compute totals."""
        total_size = 0
        total_alloc = 0
        bpc = self.vol["BytesPerCluster"]
        for rec_id in range(self.n):
            fl = self.flags[rec_id]
            if not (fl & 1) or (fl & 2):
                continue
            extra_size = int(self.ext_size[rec_id])
            if extra_size > self.sizes[rec_id]:
                self.sizes[rec_id] = extra_size
            if self.ext_alloc[rec_id]:
                self.allocs[rec_id] += int(self.ext_alloc[rec_id]) * bpc
            size = int(self.sizes[rec_id])
            alloc = int(self.allocs[rec_id])
            total_size += size
            total_alloc += alloc
            pid = int(self.parent[rec_id])
            if 0 <= pid < self.n:
                self.sizes[pid] += size
                self.allocs[pid] += alloc
                self.file_counts[pid] += 1
        self.stats["active_file_bytes"] = total_size
        self.stats["active_allocated_bytes"] = total_alloc

    def _finish_directories(self):
        n = self.n
        resolved_names = 0
        for rec_id in self.no_name_ids:
            info = self.ext_names.get(rec_id)
            if not info:
                continue
            pri, parent, name = info
            if self.flags[rec_id] & 0x02:
                # No nameless directories were encountered in the reference
                # volume; leave this case visible rather than guessing.
                continue
            self.names[rec_id] = name
            self.parent[rec_id] = parent
            self.flags[rec_id] = 0x01
            self.stats["active_files"] += 1
            resolved_names += 1
        self.stats["resolved_extension_names"] = resolved_names
        self.stats["unresolved_nameless_records"] = len(self.no_name_ids) - resolved_names
        self._apply_extension_extras_and_aggregate()
        dir_paths = {5: self.root_path}
        unresolved = 0
        for d in self.dir_ids:
            if d in dir_paths:
                continue
            chain = []
            cur = int(d)
            seen = set()
            while cur not in dir_paths:
                if cur in seen or cur == 5 or cur <= 0 or cur >= n:
                    break
                seen.add(cur)
                chain.append(cur)
                par = self.parent[cur]
                if par == cur or par == 0 or par >= n:
                    break
                cur = par
            base = dir_paths.get(cur)
            if base is None:
                base = self.root_path + "__UNRESOLVED__\\"
                unresolved += 1
            while chain:
                node = chain.pop()
                nm = self.names[node]
                if nm is None:
                    nm = f"__NO_NAME_{node}__"
                base = base + nm + "\\"
                dir_paths[node] = base
        self.dir_paths = dir_paths
        self.stats["unresolved_dir_roots"] = unresolved
        self.stats["unresolved_dirs"] = sum(1 for p in dir_paths.values() if "__UNRESOLVED__" in p)
        # Aggregate files and subdirectories into ancestor directory rows.
        order = sorted(self.dir_ids, key=lambda d: len(dir_paths[d]), reverse=True)
        orphan_dirs = 0
        for d in order:
            if d == 5:
                continue
            p = int(self.parent[d])
            if p == d or p <= 0 or p >= n or not (self.flags[p] & 0x03 == 0x03):
                orphan_dirs += 1
                continue
            self.sizes[p] += self.sizes[d]
            self.allocs[p] += self.allocs[d]
            self.file_counts[p] += self.file_counts[d]
            self.folder_counts[p] += self.folder_counts[d]
        self.stats["orphan_dirs"] = orphan_dirs
        self.stats["root_tree_file_bytes"] = int(self.sizes[5])
        self.stats["root_tree_allocated_bytes"] = int(self.allocs[5])
        self.stats["root_tree_files"] = int(self.file_counts[5])
        self.stats["root_tree_folders"] = int(self.folder_counts[5])
        self.log(
            f"directory tree: root files={self.file_counts[5]} folders={self.folder_counts[5]} "
            f"size={self.sizes[5]} alloc={self.allocs[5]} unresolved={unresolved} orphans={orphan_dirs}"
        )

    def _write_csv(self):
        if not self.csv_path:
            return
        n = self.n
        root_path = self.root_path
        du = shutil.disk_usage(self.root_path)
        reserved = int(self.vol["TotalReserved"]) * self.vol["BytesPerCluster"]
        t0 = time.time()
        header = ["Path", "LogicalSize", "AllocatedSize", "Modified", "Attributes", "Files", "Folders", "DriveCapacity", "FreeBytes", "UsedBytes", "ReservedBytes"]
        with open(self.csv_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(header)
            w.writerow([root_path, int(self.sizes[5]), int(self.allocs[5]), "", 0, int(self.file_counts[5]), int(self.folder_counts[5]), du.total, du.free, du.used, reserved])
            for rec_id in range(0, n):
                if rec_id == 5:
                    continue
                fl = self.flags[rec_id]
                if not (fl & 1):
                    continue
                nm = self.names[rec_id]
                if nm is None:
                    continue
                if fl & 2:
                    path = self.dir_paths.get(rec_id, root_path + "__UNRESOLVED__\\")
                    w.writerow([path, int(self.sizes[rec_id]), int(self.allocs[rec_id]), ft_to_local_string(int(self.mtime[rec_id])), int(self.attrs[rec_id]), int(self.file_counts[rec_id]), int(self.folder_counts[rec_id])])
                else:
                    pid = int(self.parent[rec_id])
                    parent_path = self.dir_paths.get(pid, root_path + "__UNRESOLVED__\\")
                    path = parent_path + nm
                    w.writerow([path, int(self.sizes[rec_id]), int(self.allocs[rec_id]), ft_to_local_string(int(self.mtime[rec_id])), int(self.attrs[rec_id]), 0, 0])
        self.log(f"wrote CSV {self.csv_path} in {time.time()-t0:.1f}s")

    def _write_summary(self):
        import json
        result = {
            "drive": self.drive,
            "seconds": round(time.time() - self.started, 2),
            "volume": {k: int(v) if isinstance(v, int) else v for k, v in self.vol.items()},
            "stats": self.stats,
            "csv": self.csv_path,
        }
        if self.summary_path:
            with open(self.summary_path, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
        self.log(f"summary: {json.dumps(result['stats'], ensure_ascii=False)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--drive", default="C:")
    ap.add_argument("--csv", default=None, help="write the scan inventory CSV here")
    ap.add_argument("--summary", default=None, help="optional JSON summary path")
    ap.add_argument("--log", default=None, help="optional log path")
    args = ap.parse_args()
    if os.name != "nt":
        raise SystemExit("Windows only")
    if not bool(ctypes.windll.shell32.IsUserAnAdmin()):
        message = "Administrator rights are required. Run scripts/run_ntfs_scan.ps1, which elevates via UAC. Non-admin fallback is not supported."
        print(message, file=sys.stderr)
        if args.log:
            with open(args.log, "w", encoding="utf-8") as f:
                f.write(message + "\n")
        return 3
    try:
        scanner = MftScanner(args.drive, args.log, args.csv, args.summary)
        scanner.run()
        return 0
    except Exception:
        msg = traceback.format_exc()
        print(msg, file=sys.stderr)
        if args.log:
            with open(args.log, "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

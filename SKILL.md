---
name: windows-c-drive-cleanup
description: Audit and reclaim Windows C-drive space safely with an elevated prebuilt treemap-cli NTFS $MFT scanner and explicit user approval. Use for C盘空间不足, C盘满了, AppData or cache cleanups, disk usage analysis, deleting rebuildable caches/old installers/temp files, or migrating large caches and WSL to another drive. Enforces Administrator-only NTFS scans, evidence-based classification, confirmation gates, verification, and reporting.
---

# Windows C-Drive Cleanup

A safety-first workflow for reducing file usage on a Windows system drive. It is
written for an AI agent: read-only diagnosis is cheap; deleting, moving, changing
settings, or closing apps requires the user's explicit confirmation first.

The repository bundles a small adapter for the prebuilt
[`treemap-cli`](https://pypi.org/project/treemap-cli/) Rust extension, pinned in
`requirements.txt`. Install it with `python -m pip install -r requirements.txt` before
scanning.

## Non-negotiable rules

1. **Every NTFS `$MFT` scan MUST run as Administrator.** Use
   `scripts/run_ntfs_scan.ps1`, which launches Python with `-Verb RunAs`. Raw volume
   access is required to read the MFT, and `treemap_scan.py` exits with code 3 if it
   is not elevated. It forces `method="mft"` and rejects any fallback. If UAC is
   declined or unavailable, stop and tell the user; never retry without elevation.
2. **Confirm before anything destructive or state-changing:** deleting, moving,
   creating/deleting a junction, closing an app, changing settings/env vars,
   `wsl --shutdown`, or adjusting restore points. Present exact paths, sizes and
   consequences, then wait for an affirmative answer. A general "C: is full" only
   authorizes read-only diagnosis. Put the user's approval in the manifest only after
   they actually answered.
3. **Never delete a reparse point or its target.** Junctions keep C: paths pointing at
   data on another drive; recursive deletion through one can destroy that data.
   `run_cleanup.py` refuses them. Do not use Explorer delete or wildcard cleanup on a
   link without understanding which side is the link.
4. **Do not hand-delete system-managed or user data.** Never manually remove
   `WinSxS`, `Windows\Installer`, `System Volume Information`, `WindowsApps`, page or
   hibernation files, or app databases. Chats, cloud files, browser profiles
   (`Extensions`, `IndexedDB`, `Local Storage`, cookies), projects, installed programs,
   SDKs and `.venv`/`node_modules` are not disposable caches. Uninstall apps or use the
   app's own storage manager when the user chooses.
5. **Do not kill processes to force a delete.** A locked cache is a normal partial
   result. Ask the user to close the owning app normally; do not force-close apps that
   may contain unsaved work.
6. **Rank by the scanner's reported allocated space**, not a naive sum of logical
   sizes. Hard links and junctions make logical sums misleading. Report actual
   before/after free-space change separately from the sum of item sizes, and say when
   each reading was taken. Keep reports/logs on a non-C: drive.

## Bundled files and variables

```powershell
$skill = "$env:USERPROFILE\.agents\skills\windows-c-drive-cleanup"  # or clone location
$work  = "D:\disk-cleanup\run-$(Get-Date -Format yyyyMMdd-HHmmss)"   # any non-C: work dir
New-Item -ItemType Directory -Path $work -Force | Out-Null
```

| File | Purpose |
|---|---|
| [`scripts/run_ntfs_scan.ps1`](scripts/run_ntfs_scan.ps1) | UAC launcher for the read-only NTFS scanner; no non-admin fallback |
| [`scripts/treemap_scan.py`](scripts/treemap_scan.py) | Adapter: checks elevation, calls `treemap_cli.scan(method="mft")`, writes CSV, summary and log |
| [`scripts/analyze_scan.py`](scripts/analyze_scan.py) | Streaming CSV views: top-level, children, largest files, extensions |
| [`scripts/run_cleanup.py`](scripts/run_cleanup.py) | Manifest-gated cleanup; dry-run by default; per-item JSON log |
| [`scripts/migrate_tree.py`](scripts/migrate_tree.py) | Copy, verify, backup, junction, remove old copy; resumable |
| [`requirements.txt`](requirements.txt) | Pinned runtime dependency: `treemap-cli==0.1.0` (MIT, prebuilt Rust wheel) |
| [`references/cleanup-playbook.md`](references/cleanup-playbook.md) | Cache-vs-data guide, lock notes, migration pitfalls |
| [`references/report-template.md`](references/report-template.md) | Final-report skeleton (example in Chinese; answer in the user's language) |
| [`docs/manual-verification.md`](docs/manual-verification.md) | Human runbook for maintainers and post-run checks |
| [`docs/case-study.md`](docs/case-study.md) | Anonymised reference run behind the skill's recommendations |

Requirements: Windows 10/11 x64, a local NTFS volume, Windows PowerShell 5.1+ (7
recommended), Python 3.10+, and `treemap-cli==0.1.0` installed with pip (a prebuilt
wheel; no Rust compiler is needed). The launcher finds `python.exe` on PATH; if it
cannot, pass `-PythonPath` or set `NTFS_SCAN_PYTHON`. All scripts print UTF-8.

## Step 1 — Baseline with the elevated NTFS scanner

```powershell
python -m pip install -r "$skill\requirements.txt"
& "$skill\scripts\run_ntfs_scan.ps1" -Drive 'C:' -OutFile "$work\C_before.csv"
```

Install the requirement first with the same Python interpreter the launcher will use.
Before launching, tell the user that Windows will show a UAC prompt and they need to
click Yes. The launcher uses `Start-Process -Verb RunAs -Wait`; the adapter calls
`treemap_cli.scan(drive, method="mft", hardlinks="once")` and writes the CSV, a
`.summary.json` and a `.log` beside it. It refuses to overwrite existing output. If
UAC is declined, stop; the non-admin path is not a fallback. Only whole local NTFS
volumes (drive letters) can be scanned; use the analyser's `--children` view for
`%LOCALAPPDATA%` and other subdirectories.

On the reference machine the scan took about 4.7 s for 2,138,060 file entries and
543,312 directories; `to_csv()` wrote a ~437 MB file in about 4.7 s. Peak working set
was about 1.4 GB and the scan reported 0 errors. CSV columns are `File Name,Size,
Allocated,Modified,Attributes,Files,Folders`; read free/used space separately with
`Get-PSDrive C`.

## Step 2 — Diagnose from the CSV

```powershell
$csv = "$work\C_before.csv"
python "$skill\scripts\analyze_scan.py" $csv --summary --child-top 25 --top-files 25 --ext
python "$skill\scripts\analyze_scan.py" $csv --children "$env:LOCALAPPDATA" --child-top 30 --top-files 0
python "$skill\scripts\analyze_scan.py" $csv --children "$env:LOCALAPPDATA\Temp" --child-top 40 --top-files 0
python "$skill\scripts\analyze_scan.py" $csv --prefix "$env:LOCALAPPDATA\Temp" --top-files 40
```

Work top-down:

- Read C: top-level, then drill into the largest and most ambiguous 5–10 directories
  2–3 levels. `--children` is case-insensitive and shows direct children; `--prefix`
  scopes largest files/extensions.
- Compare `Get-PSDrive C` with the scan totals separately. **Allocated** includes all
  `$DATA` streams (including named streams) and directory index blocks
  (`$INDEX_ALLOCATION`); tools that omit index blocks report a slightly smaller
  total. **Size** is the unnamed data stream's logical length. Hard-link aliases are
  present as rows with zero size/allocation, while `Files` still counts them. See
  [`docs/case-study.md`](docs/case-study.md).
- Inspect children, timestamps and running processes before calling something a
  cache. A large directory named `Programs`, `Python`, `IndexedDB`, `Extensions` or
  `WxDirDataPath` is not automatically cache. See the playbook's cache-vs-data guide.

Turn findings into a proposal with these buckets:

| Bucket | Meaning | Examples | What approval means |
|---|---|---|---|
| A Rebuildable caches | Next use redownloads/rebuilds | package-manager caches, IDE indexes, browser `Cache`, VSIX caches | slower next launch, redownload, reindex |
| B Old versions / installer leftovers | old apps, obsolete updater packages | old Postman version directories, stale updater `installer.exe` | old version/update may need redownload |
| C Stale temp | curated leftovers, not a blind wipe | installer extraction `Temp\nsl*.tmp`, stale update unpack dirs, build temp | locked files skipped |
| Migrate to another drive | still useful but large | `.cache` models, Playwright/Camoufox, Go modules, NuGet packages, WSL | keeps working; target drive needs space |
| Keep / decide later | programs, data, system | `WxDirDataPath`, `Windows\Installer`, SDKs | not touched |

## Step 3 — Get explicit approval

Show exact expanded paths, sizes and effects (redownload, reindex, app closure, WSL
stop, pending update lost, etc.). Use `ask_user_question` with multi-select categories
when available, otherwise ask in plain text. Wait for the reply; a recommendation is
not consent. Only after the user confirms may `approval.confirmed` become `true`.

Write a manifest with specific `allowed_roots` (not a whole profile/AppData root) and
exact item paths. Paths must be literal absolute paths: no wildcards or env variables.
The script rejects drive roots, broad user/profile roots, overlapping paths and
anything outside an allowed root.

```json
{
  "approval": {
    "confirmed": true,
    "summary": "User approved A+B after seeing these exact paths in chat on YYYY-MM-DD"
  },
  "allowed_roots": [
    "C:\\Users\\Alice\\AppData\\Local\\uv",
    "C:\\Users\\Alice\\AppData\\Local\\JetBrains\\GoLand2026.3",
    "C:\\Users\\Alice\\AppData\\Local\\Temp"
  ],
  "items": [
    {"path": "C:\\Users\\Alice\\AppData\\Local\\uv\\cache", "category": "A", "label": "uv cache"},
    {"path": "C:\\Users\\Alice\\AppData\\Local\\JetBrains\\GoLand2026.3\\index", "category": "A", "label": "GoLand index"},
    {"path": "C:\\Users\\Alice\\AppData\\Local\\Temp\\nslD684.tmp", "category": "C", "label": "installer extraction leftover"}
  ]
}
```

## Step 4 — Manifest-gated cleanup

Preview first; no deletion happens without `--execute`:

```powershell
python "$skill\scripts\run_cleanup.py" --manifest "$work\cleanup-approved.json" --log "$work\cleanup-log.json"
```

Check every listed path, size and warning, then execute exactly that manifest:

```powershell
python "$skill\scripts\run_cleanup.py" --manifest "$work\cleanup-approved.json" --execute --log "$work\cleanup-log.json"
```

`run_cleanup.py` refuses `--execute` unless `approval.confirmed` is true and refuses
reparse points. It records per-item path, status, size, file count, time, error text
and free-space delta. Exit 0 means clean; exit 2 means validation error or items need
review. If a file is locked, the item becomes `partial`; do not force-close the app.
Ask the user to close it normally and rerun the same manifest; already-absent items
are reported as `already-absent` and do not block. Do not use an elevated shell to
override locks on user caches.

## Step 5 — Migrate large still-useful caches

Preflight a directory (read-only scan; default is dry-run):

```powershell
python "$skill\scripts\migrate_tree.py" --source "$env:USERPROFILE\.cache" `
  --target "D:\CDriveOffload\cache" --log "$work\migration-cache.json"
```

After explicit approval to move, repeat with `--execute`:

```powershell
python "$skill\scripts\migrate_tree.py" --source "$env:USERPROFILE\.cache" `
  --target "D:\CDriveOffload\cache" --log "$work\migration-cache.json" --execute
```

The script copies regular files with Robocopy (no `/MIR` or `/PURGE`), explicitly
recreates symlinks/junctions (Robocopy can skip them; internal targets are remapped),
verifies counts, bytes, link targets and up to three SHA-256 samples, then renames the
source to a backup, creates the C: junction, checks it, and only then deletes the old
copy. It omits only junctions already dangling in the source and logs that.

If the switch is blocked, it reports `SOURCE_LOCKED` and keeps BOTH copies. Ask the
user to close the holding app normally and rerun the same command; an existing target
is resumed and verified again. Use distinct log names per directory. The process needs
permission to create symlinks/junctions (on Windows, a plain non-elevated shell or
sandbox may lack it; DSH full-access tools work). Afterward check
`Get-Item <path> -Force | Select LinkType,Target` and read a file through the old C:
path. **Never rename or delete the offload root** while C: junctions depend on it.

WSL is different — never junction its `ext4.vhdx`. With the distro stopped and user
approval in hand, use `wsl --manage <Distro> --move <target-dir>`, confirm the
registered BasePath, run a harmless command inside it, then stop it again. If
`--manage --move` is unsupported, only a verified export + unregister + import (with
extra explicit approval and backup) is acceptable. Details are in the playbook.

## Step 6 — Verify manually and report

Follow [`docs/manual-verification.md`](docs/manual-verification.md) for the human
runbook. At minimum:

```powershell
Get-PSDrive C,D | Select-Object Name,Used,Free
Get-Item "$env:USERPROFILE\.cache","$env:USERPROFILE\go\pkg\mod","$env:USERPROFILE\.nuget\packages" -Force |
  Select-Object FullName,LinkType,Target
```

If practical, run one final elevated scan with the same launcher (`C_after.csv`) and
compare using the same measurement. Report headline used/free and (if measured)
`AppData\Local` allocated size and file count; cleanup counts (fully deleted / partial
/ already absent), sum of logical bytes measured and locks skipped; migration
source → target, verification result and any broken link omitted; WSL start test;
untouched system occupancy; next options needing a separate decision. Never count
pre-existing disappearance or another process's cleanup as your own.

Use [`references/report-template.md`](references/report-template.md) to structure the
report. Keep manifest, logs and raw CSVs in `$work`; do not delete the audit trail.

## Recovery notes

- Manifest rejected: point allowed_roots at specific cache/tool parents; never loosen
  safety checks just to pass.
- `PARTIAL` cleanup: close the owning app normally with user consent, rerun the same
  manifest; missing dirs are fine.
- `SOURCE_LOCKED`: leave both copies; do not force. If recovering manually, re-verify
  data/links and keep the source until the new junction resolves correctly.
- Scanner exits 3: it was not elevated. Run `run_ntfs_scan.ps1` and accept UAC; do not
  attempt a non-admin directory walk as a substitute.
- Scanner exits 4 or reports `treemap-cli is not installed`: install the pinned wheel
  with the same interpreter, for example
  `& "$py" -m pip install -r "$skill\requirements.txt"`.
- Scanner cannot read the volume: confirm the target is a local NTFS drive letter
  (not ReFS/exFAT/FAT/network), and that another process is not denying raw-volume
  access. Do not parse other filesystems with this scanner.
- `Size` is the unnamed logical stream; `Allocated` includes all `$DATA` streams plus
  directory index blocks. Hard-link alias rows have zero size and allocation, but the
  `Files` count includes those paths. Check `summary.stats.scan_errors` after a scan
  and investigate any nonzero count before relying on the totals.

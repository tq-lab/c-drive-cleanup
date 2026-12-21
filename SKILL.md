---
name: windows-c-drive-cleanup
description: Audit and reclaim Windows C-drive space safely with WizTree and explicit user approval. Use for C盘空间不足, C盘满了, AppData or cache cleanups, disk usage analysis, deleting rebuildable caches/old installers/temp files, or migrating large caches and WSL to another drive. Enforces Administrator-only WizTree tree scans, evidence-based classification, confirmation gates, verification, and reporting.
---

# Windows C-Drive Cleanup

A safety-first workflow for reducing file usage on a Windows system drive. It is
written for an AI agent: read-only diagnosis is cheap; deleting, moving, changing
settings, or closing apps requires the user's explicit confirmation first.

## Non-negotiable rules

1. **Every WizTree file-tree scan MUST run as Administrator.** Use
   `scripts/run_wiztree_scan.ps1`, which launches WizTree64 with `-Verb RunAs` and
   `/admin=1`. Non-elevated WizTree falls back to a slow directory walk (in the
   reference run, a non-admin full scan took 140 s versus 56 s for an elevated MFT
   scan). That fallback is not an acceptable substitute. If UAC is declined or
   unavailable, stop and tell the user; never silently run a non-admin scan.
2. **Confirm before anything destructive or state-changing:** deleting, moving,
   creating/deleting a junction, closing an app, changing settings/env vars,
   `wsl --shutdown`, or adjusting restore points. Present exact paths, sizes and
   consequences, then wait for an affirmative answer. A general "C: is full" only
   authorizes read-only diagnosis. Put the user's approval in the manifest only after
   they actually answered.
3. **Never delete a reparse point or its target.** Junctions keep C: paths pointing at
   data on another drive; recursive deletion through one can destroy that data.
   `run_cleanup.py` refuses them. Do not use `rd /s`, Explorer delete or wildcard
   cleanup on a link without understanding which side is the link.
4. **Do not hand-delete system-managed or user data.** Never manually remove
   `WinSxS`, `Windows\Installer`, `System Volume Information`, `WindowsApps`, page or
   hibernation files, or app databases. Chats, cloud files, browser profiles
   (`Extensions`, `IndexedDB`, `Local Storage`, cookies), projects, installed programs,
   SDKs and `.venv`/`node_modules` are not disposable caches. Uninstall apps or use the
   app's own storage manager when the user chooses.
5. **Do not kill processes to force a delete.** A locked cache is a normal partial
   result. Ask the user to close the owning app normally; do not force-close apps that
   may contain unsaved work.
6. **Rank by WizTree reported allocated space**, not a naive sum of logical sizes.
   Hard links and junctions make logical sums misleading. Report actual before/after
   free-space change separately from the sum of item sizes, and say when each reading
   was taken. Keep reports/logs on a non-C: drive.

## Bundled files and variables

```powershell
$skill = "$env:USERPROFILE\.agents\skills\windows-c-drive-cleanup"  # or clone location
$work  = "D:\disk-cleanup\run-$(Get-Date -Format yyyyMMdd-HHmmss)"   # any non-C: work dir
New-Item -ItemType Directory -Path $work -Force | Out-Null
```

| File | Purpose |
|---|---|
| [`scripts/run_wiztree_scan.ps1`](scripts/run_wiztree_scan.ps1) | Elevated WizTree export (UAC + `/admin=1`); no non-admin fallback |
| [`scripts/analyze_wiztree.py`](scripts/analyze_wiztree.py) | Streaming CSV views: top-level, children, largest files, extensions |
| [`scripts/run_cleanup.py`](scripts/run_cleanup.py) | Manifest-gated cleanup; dry-run by default; per-item JSON log |
| [`scripts/migrate_tree.py`](scripts/migrate_tree.py) | Copy, verify, backup, junction, remove old copy; resumable |
| [`references/cleanup-playbook.md`](references/cleanup-playbook.md) | Cache-vs-data guide, lock notes, migration pitfalls |
| [`references/report-template.md`](references/report-template.md) | Final-report skeleton (example in Chinese; answer in the user's language) |
| [`docs/manual-verification.md`](docs/manual-verification.md) | Human runbook for maintainers and post-run checks |
| [`docs/case-study.md`](docs/case-study.md) | Anonymised reference run behind the skill's recommendations |

Requirements: Windows 10/11 x64, Windows PowerShell 5.1+ (7 recommended), Python 3.10+.
The scripts use only the Python standard library. Use the runtime Python reported by
the host if plain `python` is not available. All scripts print UTF-8.

## Step 1 — Baseline with elevated WizTree

Use an existing WizTree64.exe; do not download a tool without user consent. Pass its
path explicitly (the `D:\Tools\...` path below is an example, not a bundled binary):

```powershell
$wiz = 'D:\Tools\WizTree\WizTree64.exe'
& "$skill\scripts\run_wiztree_scan.ps1" -Target 'C:' -OutFile "$work\C_before.csv" -WizTreePath $wiz
```

Before launching, tell the user that Windows will show a UAC prompt and they need to
click Yes. The script uses `Start-Process -Verb RunAs -PassThru -Wait` plus `/admin=1`.
If UAC is declined, stop; the slow non-admin path is not a fallback. The script refuses
to overwrite an existing CSV. For a smaller before/after table, a targeted scan of one
large directory is allowed too, still elevated:

```powershell
& "$skill\scripts\run_wiztree_scan.ps1" -Target "$env:LOCALAPPDATA" `
  -OutFile "$work\AppDataLocal_before.csv" -WizTreePath $wiz
```

Confirm the export exists and is plausible before analysing it. A full C: CSV is
often hundreds of MB; keep it on the work drive, never on C: merely to diagnose C:.

## Step 2 — Diagnose from the CSV

```powershell
$csv = "$work\C_before.csv"
python "$skill\scripts\analyze_wiztree.py" $csv --summary --child-top 25 --top-files 25 --ext
python "$skill\scripts\analyze_wiztree.py" $csv --children "$env:LOCALAPPDATA" --child-top 30 --top-files 0
python "$skill\scripts\analyze_wiztree.py" $csv --children "$env:LOCALAPPDATA\Temp" --child-top 40 --top-files 0
python "$skill\scripts\analyze_wiztree.py" $csv --prefix "$env:LOCALAPPDATA\Temp" --top-files 40
```

Work top-down:

- Read C: top-level, then drill into the largest and most ambiguous 5–10 directories
  2–3 levels. `--children` is case-insensitive and shows direct children; `--prefix`
  scopes largest files/extensions.
- Compare the CSV capacity fields with `Get-PSDrive C`. On an elevated scan, protected
  top-level entries such as `$MFT`, `$Extend`, `System Volume Information` and
  `Program Files\WindowsApps` should be visible. A non-admin scan hides them; do not
  call the gap "missing" without the elevated scan.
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

If practical, run one final elevated WizTree scan (`C_after.csv`) and compare using the
same measurement. Report headline used/free and (if measured) `AppData\Local` allocated
size and file count; cleanup counts (fully deleted / partial / already absent), sum of
logical bytes measured and locks skipped; migration source → target, verification
result and any broken link omitted; WSL start test; untouched system occupancy; next
options requiring a separate decision. Never count pre-existing disappearance or
another process's cleanup as your own.

Use [`references/report-template.md`](references/report-template.md) to structure the
report. Keep manifest, logs and raw CSVs in `$work`; do not delete the audit trail.

## Recovery notes

- Manifest rejected: point allowed_roots at specific cache/tool parents; never loosen
  safety checks just to pass.
- `PARTIAL` cleanup: close the owning app normally with user consent, rerun the same
  manifest; missing dirs are fine.
- `SOURCE_LOCKED`: leave both copies; do not force. If recovering manually, re-verify
  data/links and keep the source until the new junction resolves correctly.
- WizTree free space differs from Explorer: WizTree's root record is a snapshot in
  bytes; `DRIVECAPACITY` is total volume bytes, not used. Compare like for like.
- `analyze_wiztree.py --ext` `Alloc*` intentionally skips hard links; folder rows may
  differ. That is expected.

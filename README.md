# Windows C-Drive Cleanup

**English** | [简体中文](README.zh-CN.md)

A source-available Agent Skill for safely auditing and reclaiming space on a Windows C:
drive with a **bundled, read-only NTFS `$MFT` scanner**. It guides an AI agent through
an elevated scan, evidence-based diagnosis, explicit user approval, manifest-gated
cleanup, resumable cache migrations, and a final report.

It is for the common case where `C:\Users\<you>\AppData\Local`, developer caches or
`%USERPROFILE%\.cache` have grown to tens of gigabytes, but indiscriminately deleting
folders is not acceptable.

## What it does

- **Built-in NTFS scanner** — pure Python reads the Master File Table after elevation,
  with no external disk-analysis tool and no driver to install.
- **Top-down analysis** — a streaming CSV analyser ranks directories by allocated
  space and drills into children, big files and extensions.
- **Approval gate** — the agent itemises exact paths, sizes and consequences, waits
  for an explicit yes, then records that approval in a manifest.
- **Safer cleanup** — dry-run by default, allow-listed roots, rejects wildcards and
  reparse points, keeps per-item JSON logs, and never kills processes or forces
  locked files.
- **Cache relocation** — copies a directory to another drive, preserves symlinks and
  junctions, verifies counts/bytes/link targets plus three SHA-256 samples, creates a
  junction at the original C: path, and removes the old copy only afterward.
- **WSL-aware** — moves a stopped distro with `wsl --manage <distro> --move`, never by
  junctioning its `ext4.vhdx`.
- **Recovery built in** — a locked migration keeps both copies and can resume after
  the app is closed normally.

Read [`SKILL.md`](SKILL.md) for the full agent workflow. The
[`references/cleanup-playbook.md`](references/cleanup-playbook.md) explains what is
usually a cache and what is user or system data.

## Requirements

- Windows 10/11 x64 on a local **NTFS** volume
- Windows PowerShell 5.1 or newer (PowerShell 7 recommended)
- Python 3.10 or newer (standard library only; no pip packages)
- Administrator access via UAC for the read-only scan
- A non-C: drive with enough free space for the scan CSV (often ~400 MB) and any
  relocation targets
- No third-party scanner is required

## Install

The repository root is the skill. On Windows, place it under your global agent skills
directory as `windows-c-drive-cleanup`:

```powershell
$skill = "$env:USERPROFILE\.agents\skills\windows-c-drive-cleanup"
New-Item -ItemType Directory -Path (Split-Path $skill) -Force | Out-Null
git clone <this-repository-url> $skill
```

If your agent uses a different skills directory, clone or copy the folder there.
Restart or refresh the agent's skill list if it was already running. No installer,
package build, or service is needed.

## Quick start

Replace the example paths with the real locations on your machine. `D:` below means
"any drive other than C:".

```powershell
$skill = "$env:USERPROFILE\.agents\skills\windows-c-drive-cleanup"
$work  = 'D:\disk-cleanup\run1'
New-Item -ItemType Directory -Path $work -Force | Out-Null

& "$skill\scripts\run_ntfs_scan.ps1" -Drive 'C:' -OutFile "$work\C_before.csv"
python "$skill\scripts\analyze_scan.py" "$work\C_before.csv" `
  --summary --child-top 25 --top-files 25 --ext
```

Windows shows a UAC prompt for the scan; click **Yes**. The scan is read-only.
The launcher finds `python.exe` on `PATH`; if needed, pass `-PythonPath` to a Python
3.10+ interpreter. Subsequent cleanup and migration steps are described in
[`SKILL.md`](SKILL.md) and require your explicit approval of the exact targets.

## How it stays safe

1. Diagnosis is read-only. Nothing is deleted merely because an agent thinks it is a
   cache.
2. The agent must show exact paths, sizes, what will be redownloaded/rebuilt, and any
   apps that need closing. General permission to "clean C:" is not enough.
3. `run_cleanup.py` defaults to a dry run. Real deletion needs **both** `--execute`
   and `approval.confirmed: true` in the manifest created after the user's answer.
4. `allowed_roots`, exact non-wildcard paths, overlap checks and a reparse-point
   refusal keep the tool inside the approved scope. Missing or locked files are
   reported, never hidden.
5. `migrate_tree.py` copies, verifies and keeps a backup before switching the C:
   junction. If switching is blocked, both copies remain and the command can be
   retried without recopying everything.
6. System-managed files, app databases, chats, cloud files, browser profiles,
   installed programs and personal documents are explicitly out of scope for
   automatic deletion.

## How the NTFS scanner works

`scripts/run_ntfs_scan.ps1` launches `scripts/ntfs_mft_scan.py` with
`Start-Process -Verb RunAs`. The scanner opens `\\.\C:` read-only, asks Windows for
the NTFS volume layout, follows the `$MFT` data runs, applies the NTFS update-sequence
fixups, and parses `$STANDARD_INFORMATION`, `$FILE_NAME`, `$DATA`,
`$ATTRIBUTE_LIST`, extension records and named data streams. It then resolves the
parent directory tree and rolls file allocations up into directory totals.

Administrator access is required to open the raw volume and read the MFT. If UAC is
declined the launcher stops; the Python process also exits with code 3 if its token is
not elevated. There is no slow non-admin fallback.

On the reference machine the scanner processed 3,827,456 MFT slots (2.05 million file
records) in about 35 s, built directory totals in about 3 s, and wrote a roughly
400 MB CSV in about 19 s. That is comparable to native disk-analysis tools and much
faster than walking every directory through the Win32 API.

### Accuracy notes

- **AllocatedSize** includes allocated clusters from all `$DATA` streams of a file
  record, including named streams.
- **LogicalSize** is the unnamed data stream's size for that file record.
- The scanner emits one primary path per file record and counts its allocation once.
  Hard-link alias paths are not listed separately, so file counts and the logical
  total can be lower than tools that enumerate every hard-link name. Hard-link-heavy
  directories (`WinSxS`, `System32`) may show different per-directory attribution even
  though the allocated total is correct.
- On validation against an independent baseline, the total allocated space matched
  within **0.002%**, every top-level directory matched within about 60 MiB, and the
  top 60 allocated directories all appeared on the same path. Details and caveats are
  in [`docs/case-study.md`](docs/case-study.md).

## Verification is manual by design

This project intentionally ships **no automated test suite and no CI workflow**.
Recursive deletion and junction switching are high-consequence operations, so changes
are checked by a maintainer by hand in a disposable Windows test account before a
release. The checklist — including UAC accept/decline, scanner checks, cleanup safety
cases, migration resume, link preservation and final operator checks — is in
[`docs/manual-verification.md`](docs/manual-verification.md).

For an anonymised walk-through of the real cleanup and scanner validation that
motivated the design, see [`docs/case-study.md`](docs/case-study.md). It is evidence,
not a promised saving.

## Repository layout

```text
windows-c-drive-cleanup/
├── SKILL.md                         agent entry point
├── scripts/
│   ├── run_ntfs_scan.ps1            UAC launcher for the NTFS scanner
│   ├── ntfs_mft_scan.py             built-in $MFT scanner
│   ├── analyze_scan.py              streaming CSV views
│   ├── run_cleanup.py               manifest-gated cleanup
│   └── migrate_tree.py              verify + junction migration
├── references/
│   ├── cleanup-playbook.md          cache-vs-data knowledge and pitfalls
│   └── report-template.md           report skeleton (Chinese example)
├── docs/
│   ├── manual-verification.md        human verification runbook
│   ├── manual-verification.zh-CN.md  Chinese verification runbook
│   ├── case-study.md                 anonymised reference run and scanner validation
│   └── case-study.zh-CN.md           Chinese case study
├── README.md
├── README.zh-CN.md                  Chinese README
├── CONTRIBUTING.md
├── CONTRIBUTING.zh-CN.md            Chinese contributing guide
├── SECURITY.md
├── SECURITY.zh-CN.md                Chinese security policy
├── CHANGELOG.md
├── LICENSE
├── .gitignore
└── .gitattributes
```

## Limitations

- Windows only. The scanner supports local **NTFS** volumes only; it does not parse
  ReFS, exFAT, FAT, or network shares.
- It scans a whole volume by drive letter, not an arbitrary subdirectory. Use the
  analyser's `--children`/`--prefix` views to focus on a subtree.
- Administrator rights and UAC are mandatory for raw-volume access. Some locked-down
  or non-standard systems may deny raw volume access even to an administrator.
- The scanner reads a live volume and is not a forensic or deleted-file recovery
  tool. Concurrent writes can make the snapshot slightly inconsistent.
- One primary path is emitted per MFT record; hard-link alias counting and per-path
  attribution differ as described above.
- A first implementation takes about 57 s for a 2.05-million-record C: on the
  reference machine and uses a few hundred MB of memory. Speed depends on CPU, disk,
  MFT fragmentation and Python version.
- Windows sandboxes or non-elevated shells may lack privileges to create symlinks;
  the migration helper needs a context that can create symlinks and junctions.
- `wsl --manage <distro> --move` depends on your WSL version. The fallback
  export/unregister/import is intentionally not automated and requires a verified
  backup and extra approval.
- The skill does not edit the registry, disable hibernation, delete restore points,
  uninstall apps, empty chat histories, or clean WinSxS. Those actions need separate
  user decisions and the appropriate Windows tools.
- `%LOCALAPPDATA%\Programs`, `IndexedDB`, `Extensions`, installed Python packages and
  "obviously large" directories are not automatically caches. Review the playbook.
- The report template is shown in Chinese; the agent should write its report in the
  user's language.

## Contributing and security

Read [`CONTRIBUTING.md`](CONTRIBUTING.md) before opening a pull request. In short:
preserve the approval gate and Administrator-only scan rule, use disposable fixtures,
never attach real scan CSVs or logs, and walk through the relevant parts of the
[`manual verification runbook`](docs/manual-verification.md).

Report a safety bypass, unintended deletion path, or privilege issue privately as
described in [`SECURITY.md`](SECURITY.md). Do not include real paths or reports in a
public issue.

## License

Source-available under the [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE), SPDX
identifier `LicenseRef-MITNC-1.0`. Copyright © 2025-2026 OpenAgents, Inc.

This is not the standard MIT license; read [LICENSE](LICENSE) for the full terms,
including the excluded-party restrictions.

Use of this skill and any deletion or migration is at your own risk; keep backups of
anything important.

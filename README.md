# Windows C-Drive Cleanup

**English** | [简体中文](README.zh-CN.md)

A source-available Agent Skill for safely auditing and reclaiming space on a Windows C:
drive with a **fast read-only NTFS `$MFT` scanner** backed by the prebuilt
[`treemap-cli`](https://pypi.org/project/treemap-cli/) extension. It guides an AI agent
through an elevated scan, evidence-based diagnosis, explicit user approval,
manifest-gated cleanup, resumable cache migrations, and a final report.

It is for the common case where `C:\Users\<you>\AppData\Local`, developer caches or
`%USERPROFILE%\.cache` have grown to tens of gigabytes, but indiscriminately deleting
folders is not acceptable.

## What it does

- **Native-speed NTFS scanner** — a small bundled adapter calls `treemap-cli`'s Rust
  extension to read the Master File Table directly after elevation. It scans a
  2.1-million-file reference C: volume in a few seconds.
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
- Python 3.10 or newer and the pinned `treemap-cli==0.1.0` wheel (installed with
  `pip`; no Rust compiler is needed)
- Administrator access via UAC for the read-only scan
- A non-C: drive with enough free space for the scan CSV (often 400-450 MB) and any
  relocation targets

## Install

The repository root is the skill. On Windows, place it under your global agent skills
directory as `windows-c-drive-cleanup`:

```powershell
$skill = "$env:USERPROFILE\.agents\skills\windows-c-drive-cleanup"
New-Item -ItemType Directory -Path (Split-Path $skill) -Force | Out-Null
git clone <this-repository-url> $skill
```

If your agent uses a different skills directory, clone or copy the folder there.
Then install the pinned scanner wheel into the same Python interpreter the launcher
will use (`python.exe` on PATH, or pass `-PythonPath` to the launcher):

```powershell
python -m pip install -r "$skill\requirements.txt"
```

Restart or refresh the agent's skill list if it was already running. No package build
or service is needed.

## Quick start

Replace the example paths with the real locations on your machine. `D:` below means
"any drive other than C:".

```powershell
$skill = "$env:USERPROFILE\.agents\skills\windows-c-drive-cleanup"
$work  = 'D:\disk-cleanup\run1'
New-Item -ItemType Directory -Path $work -Force | Out-Null
python -m pip install -r "$skill\requirements.txt"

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

`scripts/run_ntfs_scan.ps1` launches `scripts/treemap_scan.py` with
`Start-Process -Verb RunAs`. The adapter calls `treemap-cli`'s
`scan(path, method="mft")`; that Rust extension reads `\\.\C:` through Windows APIs,
follows and parses the Master File Table, merges extension records, rolls directory
totals up from the parent tree, and exports the tree with `scan.to_csv()`.

`requirements.txt` pins the prebuilt `treemap-cli==0.1.0` wheel. It is MIT-licensed
third-party software and is not vendored in this repository.

Administrator access is required to open the raw volume and read the MFT. If UAC is
declined the launcher stops; the adapter also exits with code 3 if its token is not
elevated. It forces `method="mft"` and rejects any unexpected fallback. There is no
slow non-admin fallback.

On the reference machine the scan itself took **4.7 s** for 2,138,060 file entries and
543,312 directories; `to_csv()` wrote a 437 MB file in **4.7 s**. Peak working set was
about 1.4 GB and the scan reported 0 errors. The earlier pure-Python implementation
took about 57 s end-to-end, so this is roughly a 6x improvement.

### Accuracy notes

- **Allocated** includes allocated clusters from all `$DATA` streams (including named
  and compressed streams) **and directory index blocks** (`$INDEX_ALLOCATION`).
  Excluding index blocks is why some tools report a slightly smaller total.
- **Size** is the logical length of the unnamed data stream; directories show subtree
  totals.
- Hard links are counted once for allocation (`hardlinks="once"`). Duplicate alias
  entries carry zero allocation and zero logical size, while the `Files` count includes
  the alias paths.
- The scanner reads a live volume. Its result is an allocation snapshot, not a
  transaction or a forensic image.
- On the reference run, root allocated space was 272,517,689,344 bytes
  (253.80 GiB) and logical size was 268,644,542,343 bytes for that snapshot; our
  earlier pure-Python validator excluded directory index blocks and reported about
  0.65% less allocated space. See [`docs/case-study.md`](docs/case-study.md).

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
│   ├── treemap_scan.py              adapter for the treemap-cli MFT scanner
│   ├── analyze_scan.py              streaming CSV views
│   ├── run_cleanup.py               manifest-gated cleanup
│   └── migrate_tree.py              verify + junction migration
├── requirements.txt                 pinned treemap-cli wheel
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
- The scanner uses third-party `treemap-cli==0.1.0` (MIT, Rust extension), pinned in
  `requirements.txt`. It is a young library (0.1.0); review and pin upgrades before
  deploying on important machines.
- It scans a whole volume by drive letter, not an arbitrary subdirectory. Use the
  analyser's `--children`/`--prefix` views to focus on a subtree.
- Administrator rights and UAC are mandatory for raw-volume access. Some locked-down
  or non-standard systems may deny raw volume access even to an administrator.
- The scanner reads a live volume and is not a forensic or deleted-file recovery
  tool. Concurrent writes can make the snapshot slightly inconsistent.
- Hard-link duplicate rows carry no size or allocation, but the file count includes
  them. Its allocated total also includes directory index blocks, so compare tools
  using the same definition. See the accuracy notes above.
- The reference scan took about 4.7 s plus 4.7 s for CSV export and had a peak
  working set of about 1.4 GB. Speed and memory depend on CPU, disk, MFT
  fragmentation, library version and tree shape.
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

`treemap-cli` is separately distributed under the MIT License and is not vendored
here.

Use of this skill and any deletion or migration is at your own risk; keep backups of
anything important.

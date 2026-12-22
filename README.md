# Windows C-Drive Cleanup

**English** | [简体中文](README.zh-CN.md)

A source-available Agent Skill for safely auditing and reclaiming space on a Windows C:
drive with **WizTree**. It guides an AI agent through an elevated scan, evidence-based
diagnosis, explicit user approval, manifest-gated cleanup, resumable cache
migrations, and a final report.

It is for the common case where `C:\Users\<you>\AppData\Local`, developer caches or
`%USERPROFILE%\.cache` have grown to tens of gigabytes, but indiscriminately deleting
folders is not acceptable.

## What it does

- **Elevated WizTree scans only** — the scanner always runs with UAC elevation and
  `/admin=1`; there is no slow, silent non-admin fallback.
- **Top-down analysis** — a streaming CSV analyser ranks directories by WizTree
  allocated space and drills into children, big files and extensions.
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

- Windows 10/11 x64
- Windows PowerShell 5.1 or newer (PowerShell 7 recommended)
- Python 3.10 or newer (standard library only; no pip packages)
- A user-supplied copy of **WizTree 4.x**, 64-bit. It is not bundled here.
- A non-C: drive with enough free space for reports and any relocation targets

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

$wiz = 'D:\Tools\WizTree\WizTree64.exe'   # replace with your WizTree64.exe
& "$skill\scripts\run_wiztree_scan.ps1" -Target 'C:' `
  -OutFile "$work\C_before.csv" -WizTreePath $wiz

python "$skill\scripts\analyze_wiztree.py" "$work\C_before.csv" `
  --summary --child-top 25 --top-files 25 --ext
```

Windows shows a UAC prompt for the WizTree scan; click **Yes**. The export is
read-only. Subsequent cleanup and migration steps are described in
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

## Why WizTree must run as Administrator

WizTree's fast NTFS scan reads the MFT and needs elevation. In the run that produced
this skill, a non-admin full C: scan took **140 s**, while the elevated scan took
**56 s** for the whole drive; a non-admin AppData scan took 74 s. Without elevation,
WizTree falls back to walking directories and can also hide protected content such as
`WindowsApps`, `System Volume Information` and `$MFT`.

`scripts/run_wiztree_scan.ps1` therefore uses `Start-Process -Verb RunAs` and
`/admin=1`. If you decline UAC, it **stops and tells you** — it does not quietly
rescan slowly without Administrator rights. There is no bundled WizTree binary or
automatic download.

## Verification is manual by design

This project intentionally ships **no automated test suite and no CI workflow**.
Recursive deletion and junction switching are high-consequence operations, so changes
are checked by a maintainer by hand in a disposable Windows test account before a
release. The checklist — including UAC accept/decline, cleanup safety cases, migration
resume, link preservation and final operator checks — is in
[`docs/manual-verification.md`](docs/manual-verification.md).

For an anonymised walk-through of the real cleanup that motivated the design, see
[`docs/case-study.md`](docs/case-study.md). It is evidence, not a promised saving.

## Repository layout

```text
windows-c-drive-cleanup/
├── SKILL.md                    agent entry point
├── scripts/
│   ├── run_wiztree_scan.ps1    elevated WizTree export
│   ├── analyze_wiztree.py      streaming CSV views
│   ├── run_cleanup.py          manifest-gated cleanup
│   └── migrate_tree.py         verify + junction migration
├── references/
│   ├── cleanup-playbook.md     cache-vs-data knowledge and pitfalls
│   └── report-template.md      report skeleton (Chinese example)
├── docs/
│   ├── manual-verification.md        human verification runbook
│   ├── manual-verification.zh-CN.md  Chinese verification runbook
│   ├── case-study.md                 anonymised reference run
│   └── case-study.zh-CN.md           Chinese case study
├── README.md
├── README.zh-CN.md             Chinese README
├── CONTRIBUTING.md
├── CONTRIBUTING.zh-CN.md       Chinese contributing guide
├── SECURITY.md
├── SECURITY.zh-CN.md           Chinese security policy
├── CHANGELOG.md
├── LICENSE
├── .gitignore
└── .gitattributes
```

## Limitations

- Windows only. The scripts are not tested on other operating systems.
- WizTree is a separate third-party product. This project is not affiliated with its
  vendor and does not redistribute it. Check the
  [official download page](https://www.diskanalyzer.com/download) for current terms
  (the free edition is personal-use oriented; commercial use requires the applicable
  licence).
- WizTree export column layout is what the analyser reads. A major future WizTree
  format change may need a manual review and an update.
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

WizTree is a trademark/product of its respective owner and is not included in this
repository. Use of this skill and any deletion or migration is at your own risk;
keep backups of anything important.

# Security Policy

**English** | [简体中文](SECURITY.zh-CN.md)

## Supported versions

Security fixes target the latest `0.1.x` release. If a fixed release is made, its
`CHANGELOG.md` entry notes the issue without publishing an exploit recipe for a
destructive path bug.

## Reporting a vulnerability

These scripts can delete files and change directory junctions. If you find a way to
make an approved manifest or a migration operate outside its stated scope, bypass a
confirmation check, delete through a reparse point, follow an unintended link, or
otherwise cause unapproved data loss, report it privately.

Use the GitHub repository's **Security → Report a vulnerability** form for a private
advisory. If private reporting is not enabled there, contact the repository owner
through the contact method on their GitHub profile and ask for a private channel.
Do not open a public issue for a vulnerability involving destructive behaviour.

Please include:

- Windows version, PowerShell version and Python version;
- the affected script and command;
- a minimal description of the fixture layout (no real personal data);
- observed result and expected result;
- whether any deletion or move occurred.

Never attach real scan CSV exports, manifests or cleanup logs to an issue or
advisory before redacting user names, machine names, project names and file paths.

## Scope and threat model

In scope:

- bypassing the elevation requirement in `run_ntfs_scan.ps1` or the read-only /
  elevation and forced-MFT boundary of `treemap_scan.py`;
- bypassing `run_cleanup.py`'s allowed-root, wildcard, overlap, approval or
  reparse-point checks;
- `migrate_tree.py` switching to the wrong directory, deleting through a junction,
  or removing the original copy before verifying a target;
- scripted network access, telemetry or unexpected elevation;
- instructions in `SKILL.md` that would cause an agent to act without user approval
  or to treat user/system data as a cache.

Out of scope:

- a user or agent explicitly approving deletion of their own non-system files;
- WinSxS, System Restore, Windows Installer or WindowsApps cleanup by an
  administrator using Microsoft tools (not implemented by this project);
- antivirus/EDR blocking a script, or a sandbox lacking privileges to create
  symbolic links or junctions.

## Safe disclosure

We aim to acknowledge a report, reproduce it in a disposable Windows account, and
agree on a disclosure timetable with the reporter. Because this is a small
volunteer-maintained project, no paid bounty is promised. Once a fix is released,
we can credit the reporter unless they prefer otherwise.

## Operator safety reminders

- Read the cleanup manifest before `--execute`.
- Keep backups of anything irreplaceable.
- Never run test manifests against real documents, chats, browser profiles or
  installed applications.
- Keep offload directories (for example `D:\CDriveOffload`) in place while the C:
  junctions point to them.

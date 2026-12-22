# Contributing

**English** | [简体中文](CONTRIBUTING.zh-CN.md)

Thanks for helping improve Windows C-Drive Cleanup. The project touches destructive
file operations, so correctness and conservative behaviour matter more than the
number of features.

## Ways to contribute

- Report reproducible safety problems, unclear instructions or wrong cache
  classifications.
- Improve the cache-vs-data playbook with examples that are clearly labelled as
  approximations, not guarantees.
- Improve the CSV analyser, cleanup guard rails or migration recovery.
- Improve Windows compatibility (PowerShell 5.1/7, non-C: drive letters,
  paths with spaces or non-ASCII characters) and documentation.

Before writing code, open an issue describing the problem unless it is a trivial
documentation fix.

## Safety rules for every change

1. **NTFS `$MFT` scans stay Administrator-only.** Do not add a silent non-admin
   fallback to `run_ntfs_scan.ps1` or weaken the elevation check / forced
   `method="mft"` in `treemap_scan.py`. If UAC is declined, the helper stops.
2. **Keep the approval gate.** `run_cleanup.py` must remain dry-run by default and
   require both `--execute` and `approval.confirmed: true`. Do not weaken path
   validation, wildcard rejection, overlap checks or the reparse-point refusal.
3. **Never force-close applications or invent missing approvals.**
4. **Never add commands that delete through a junction or delete system-managed
   directories.**
5. **Migration remains copy → verify → switch → remove old.** Keep both copies when
   the switch fails and keep the resume path working.
6. Do not vendor third-party scanner binaries or other third-party files. The single
   pinned runtime dependency is `treemap-cli==0.1.0` in `requirements.txt`; do not add
   telemetry or network calls.

## Repository conventions

- `SKILL.md` is the agent entry point and should stay concise. Put long explanations
  in `references/` and link them.
- `scripts/` Python tools use only the standard library except `treemap_scan.py`,
  which imports the pinned `treemap-cli` runtime dependency from `requirements.txt`.
  PowerShell helpers use built-in Windows PowerShell.
- Write script output in English and keep UTF-8 output. Avoid machine-specific paths;
  examples use `D:` as the non-C: drive placeholder.
- Update `CHANGELOG.md` for user-visible changes.
- Do not add a `tests/` directory or a CI workflow. This project verifies by hand.

## Manual verification before a pull request

Run the relevant sections of [`docs/manual-verification.md`](docs/manual-verification.md)
in a disposable Windows test account. At minimum for a script change:

- verify the script's help/dry-run path and syntax by reading and running it;
- use disposable fixtures outside C: for cleanup and migration tests;
- never use a real profile, real cache, real chat data or real project files as a
  test fixture;
- include in the PR description: Windows version, PowerShell version, Python version,
  which manual checks you ran, and what you observed.

If you cannot run a Windows check, say so plainly in the PR. Maintainers will not
merge a destructive-behaviour change on unverified assumptions.

## What not to include

- Full scan CSV exports, cleanup/migration logs, report exports from a real machine,
  screenshots with usernames or file names, or `.env` files.
- Any third-party executable, licence code, or vendor documentation copied wholesale.
- Personal names, email addresses, machine names or account names in examples.

Use paths such as `C:\Users\Alice\...` only as clearly fictional examples, and
`D:\...` for an example non-C: drive.

## Pull request checklist

- [ ] The change keeps Administrator-only NTFS scanning and the explicit approval gate
      intact, or the PR is only documentation.
- [ ] I ran the relevant manual checks in a disposable environment and recorded them.
- [ ] No real scan data, logs, binaries, secrets or personal paths are included.
- [ ] `SKILL.md` and `README.md` relative links still resolve.
- [ ] `CHANGELOG.md` is updated for a user-visible change.
- [ ] I agree that my contribution is licensed under the MIT + NO CLAUDE License
      (MITNC-1.0).

By contributing, you agree to follow basic respectful collaboration standards and not
to submit material you do not have the right to license.

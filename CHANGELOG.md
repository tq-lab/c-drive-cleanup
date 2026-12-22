# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-22

### Added

- Initial public Agent Skill for Windows C: drive cleanup.
- `ntfs_mft_scan.py`: bundled read-only Python NTFS `$MFT` scanner. It reads the
  volume through Windows APIs (`ctypes`), parses MFT records, `$STANDARD_INFORMATION`,
  `$FILE_NAME`, `$DATA`, `$ATTRIBUTE_LIST`, extension records and named data streams,
  and writes an inventory CSV plus a JSON summary.
- `run_ntfs_scan.ps1`: Administrator-only launcher for the scanner using
  `Start-Process -Verb RunAs`; direct non-elevated execution is refused and there is
  no silent fallback.
- `analyze_scan.py`: streaming summaries, immediate children, largest files and
  extension views for the scanner CSV.
- `run_cleanup.py`: dry-run-first, approval-manifest-gated cleanup with specific
  allowed roots, overlap and wildcard validation, reparse-point refusal, and per-item
  JSON logs.
- `migrate_tree.py`: copy-verify-junction migration with explicit symlink/junction
  preservation, SHA-256 sampling, already-broken-link handling and resume after a
  locked switch.
- `references/cleanup-playbook.md`: cache-vs-data guide, lock diagnostics and WSL
  migration notes.
- `references/report-template.md`: report skeleton for before/after measurements and
  disclosure of partial/locked items.
- `docs/case-study.md`: anonymised reference cleanup and validation of the bundled
  MFT scanner.
- `docs/manual-verification.md`: manual verification checklist. Automated tests and
  CI are intentionally omitted.
- Chinese README (`README.zh-CN.md`) linked from the English README.
- Chinese translations of both documents in `docs/`
  (`manual-verification.zh-CN.md`, `case-study.zh-CN.md`), with language links in each
  English document.
- Chinese translations of `CONTRIBUTING.md` and `SECURITY.md`, linked from their
  English versions and the Chinese README.
- README, MIT + NO CLAUDE License (MITNC-1.0), contributing guide, security policy and
  this changelog.

### Changed

- The scanner is now built in; an external disk-analysis program is no longer
  required. Documentation, script names, sample commands and the case study now
  describe the Python NTFS scanner and its Administrator/UAC requirement.
- Scanner validation: root allocated space matched an independent baseline within
  0.0014%; top-60 allocated directory paths matched 60/60. Hard-link alias counting
  and per-directory attribution differ as documented in the case study.
- Updated all license references to the MIT + NO CLAUDE License (MITNC-1.0): README
  and Chinese README, contributing checklists, script SPDX headers, copyright notice
  and this changelog.

### Fixed before first release

- Removed machine-specific example paths and anonymised capacity figures into the
  case study.
- Preserved reparse points explicitly during migration and remapped internal target
  paths to the destination drive.
- Handled locking during a junction switch without forcing apps closed or losing the
  verified destination copy.

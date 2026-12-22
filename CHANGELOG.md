# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-22

### Added

- Initial public Agent Skill for Windows C: drive cleanup.
- `treemap_scan.py`: Administrator-only adapter around the pinned `treemap-cli==0.1.0`
  Rust extension (MIT). It forces MFT scanning, writes the CSV via `to_csv()` and
  records method/version/timing/error totals in a JSON summary and log.
- `requirements.txt`: pins the prebuilt `treemap-cli==0.1.0` wheel (no Rust compiler
  needed and no binary is committed).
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
- `docs/case-study.md`: anonymised reference cleanup and validation of the
  treemap-cli-backed MFT scanner.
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

- The scanner uses the prebuilt `treemap-cli==0.1.0` Rust extension instead of the
  earlier pure-Python MFT parser. On the reference C: the new scan took 4.73 s and
  CSV export took 4.71 s (437 MB), versus roughly 57 s for the earlier implementation.
- Allocation semantics now include directory index blocks (`$INDEX_ALLOCATION`). Hard
  links are counted once for allocation; duplicate alias rows have zero size and
  allocation, while the file-entry count includes the aliases. The case study and
  manual checks document these definitions.
- Documentation and manual verification now describe the pip-installed dependency,
  the treemap-cli-backed adapter, and updated CSV columns.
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

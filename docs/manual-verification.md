# Manual verification

**English** | [简体中文](manual-verification.zh-CN.md)

This project deliberately has **no automated test suite and no CI workflow**. The
scripts can recursively delete files and switch directory junctions, so a maintainer
checks changes by hand in a disposable Windows test account or VM before releasing.
Never use a real user profile, real cache directories, or real chat/document files as
test fixtures.

Record the date, Windows build, PowerShell version and Python version with the result.
A release is ready when the relevant checks below pass by inspection.

## 1. Package and documentation review

- [ ] `SKILL.md` starts with YAML frontmatter containing `name: windows-c-drive-cleanup`
      and a meaningful `description`.
- [ ] Every relative link in `SKILL.md` and `README.md` points to a real file.
- [ ] The repository contains no real `*.csv` scan, cleanup log, username/email,
      machine-specific path, secret, or copied vendor docs. The only third-party
      runtime dependency is the pinned `treemap-cli` wheel in `requirements.txt`;
      no wheel is committed to the repository.
- [ ] No `tests/` or CI workflow is required for a release. Do not add one as a
      surprise; validation is a human runbook.
- [ ] `CHANGELOG.md`, version references and `LICENSE` are present and consistent.
- [ ] Both examples using an offload drive make clear that the drive letter is an
      example and the C: paths must be replaced with the real user's paths.
- [ ] The README still states the major limitations: Windows/local NTFS only, admin UAC
      is required for the scanner, the pinned third-party `treemap-cli` dependency is
      required, destructive actions need approval, and the hard-link and
      directory-index-block allocation caveats are documented.

## 2. Scanner elevation checks

Use a disposable Windows VM or a disposable NTFS data volume where UAC can be accepted
and declined. Do not use a real profile or real files as the scan fixture.

- [ ] Install the requirement with the same interpreter the launcher will use:
      `python -m pip install -r <repo>\requirements.txt`; confirm the install reports
      `treemap-cli==0.1.0` and needs no Rust compiler.
- [ ] From PowerShell, run `run_ntfs_scan.ps1 -Drive C: -OutFile <new.csv> -DryRun`. It
      prints `WOULD RUN AS ADMIN` and a Python scanner command; it starts no scan.
- [ ] Run the launcher on the disposable NTFS volume (for example `-Drive D:` on a VM
      test disk). Tell the user a UAC prompt appears, click **Yes**, and confirm:
      exit code 0; a non-empty CSV, `.summary.json` and `.log` exist; the printed
      Library shows `treemap-cli 0.1.0`, ScanMethod is `mft`, ScanErrors is 0, and the
      Files/Folders/AllocatedBytes values are plausible.
- [ ] Run again to an existing output path: the launcher refuses to overwrite it.
- [ ] Decline UAC (click No). The launcher must stop with an error; check the console
      and confirm no non-admin scan starts and no output files are produced.
- [ ] In a new non-elevated PowerShell, run `python treemap_scan.py --drive D:
      --csv <new.csv> --log <new.log>`. Confirm it prints the Administrator-required
      message, exits with code 3 and produces no CSV.
- [ ] With `treemap-cli` unavailable to a test interpreter, confirm `treemap_scan.py`
      exits with code 4 and a clear `pip install -r ...requirements.txt` hint.
- [ ] Confirm the source volume's fixture files are unchanged after scanning.

## 3. CSV analyser spot checks

- [ ] `--summary` shows the root path, logical/allocated totals and direct children
      sorted by allocated size. Sanity-check two fixture folder sizes against Explorer
      or PowerShell; remember Explorer reports logical size while the ranking uses
      allocated space.
- [ ] The CSV header is `File Name,Size,Allocated,Modified,Attributes,Files,Folders`.
      `Get-PSDrive` is used separately for free space because the treemap-cli CSV has
      no capacity columns.
- [ ] `--children` on a folder shows only immediate children and the hidden-entry
      note when `--child-top` is small.
- [ ] `--prefix` plus `--top-files` lists only files below that folder.
- [ ] `--ext` shows an `Allocated` column and the note that hard-link copies carry
      zero allocation. A fixture with a known hard link appears as multiple rows, but
      only one allocation; duplicate rows have zero size and allocation.
- [ ] A directory junction is not traversed as if it were a real child: the junction
      target is counted once under its actual MFT parent path, not duplicated through
      the link path.
- [ ] If a fixture has data split across `$ATTRIBUTE_LIST` extension records (for
      example a large, heavily fragmented file), the summary's allocated total still
      includes all extents; a multi-GB file may simply appear once with its total.
- [ ] Directory `Allocated` totals include directory index blocks; a folder with many
      index entries may therefore be slightly larger than the sum of its file rows.

## 4. Cleanup helper checks

Prepare a disposable fixture under a non-C: drive, e.g.
`D:\disk-cleanup-fixture\approved\cache\sub\a.txt`, plus one loose file.
Create a manifest with that exact folder/file as `allowed_roots` and items.

- [ ] **Dry run:** run with `--manifest` and no `--execute`. It prints the targets,
      logs `would-delete`, exits 0, and both fixture items still exist.
- [ ] **No approval:** set `approval.confirmed` to `false` and run `--execute`. It
      refuses with exit 2 and deletes nothing.
- [ ] **Validation negatives:** one at a time, try an allowed root of
      `C:\Users\<you>\AppData\Local`, a wildcard path, a target outside its allowed
      root, and overlapping parent/child targets. Each must be rejected before any
      deletion.
- [ ] **Reparse guard:** create a directory junction under the fixture and list it
      as an item. With `--execute` the helper reports `refused-reparse`; the junction
      and its target still exist.
- [ ] **Real deletion:** set `confirmed` to true and run `--execute`. Both fixture
      items are gone, exit 0, and the JSON log says `deleted` with counts and the free
      space before/after.
- [ ] **Already absent retry:** run the same `--execute` again. Items are marked
      `already-absent`, exit 0, and the output does not claim a second deletion.
- [ ] **Locked file:** create a fixture file, open it from another PowerShell with a
      handle that denies delete (e.g. `[IO.File]::Open($p,'Open','Read','None')`),
      keep the handle open, and run an approved manifest. The item is `partial`, the
      locked file remains, the helper does not kill the holder, and the log contains
      the error. Close the handle; rerun and confirm the remainder is deleted.
- [ ] **Free space:** compare `Get-PSDrive C` before/after manually. Do not expect the
      free-space delta to equal logical bytes on a tiny fixture or on a busy disk.

Delete fixtures safely afterwards: remove junctions first with `rmdir <junction>`
(no `/s`), then delete the remaining plain fixture directory.

## 5. Migration helper checks

In the disposable test area (same or another drive), create:

```text
source\
  a.txt
  sub\b.txt
  sub2\sample.bin          (about 2 MB, so a SHA-256 sample is exercised)
  link-a.txt               relative file symlink to a.txt
  junc-sub2\               directory junction to source\sub2
```

Run from a context that can create symlinks/junctions. On Windows this may need a
developer account, an elevated test shell, or DSH full-access tools. Do not use a
sandbox that silently removes the privilege.

- [ ] **Dry run:** run `migrate_tree.py --source ... --target ...` (no `--execute`).
      It scans source, prints counts/links, creates no target and exits 0.
- [ ] **Execute:** run again with `--execute`. Confirm it reports copy → links
      recreated → verification passed → backup → junction active → old copy removed,
      exit 0.
- [ ] **Read-through:** source path is now a Junction (`Get-Item -Force` shows
      `LinkType: Junction`, target = destination). Opening `source\a.txt`,
      `source\link-a.txt` and `source\junc-sub2\sample.bin` all succeeds. The relative
      symlink still points to `a.txt`; the internal junction target was remapped.
- [ ] **Target contents:** same file count, directory count, link count and bytes as
      before migration; no `. __migrating_backup_*` directory remains.
- [ ] **Resume:** copy a fixture to a fresh target manually (or interrupt after
      Robocopy), then run `--execute` again. It says the target exists and is being
      resumed, verifies, and switches successfully without duplicating source.
- [ ] **Refuse a non-resumable target:** add an unrelated extra file to a target copy.
      Execution reports a verification mismatch and leaves the source unchanged.
- [ ] **Locked source:** if you can simulate a holder on the source directory, confirm
      `SOURCE_LOCKED` leaves both copies and the original source still usable. Close
      the holder normally and rerun; the helper resumes.
- [ ] **Dangling link:** if practical, create a junction with a missing target. The
      helper should log it as omitted already-broken; counts must exclude only that
      link and all real data must still verify.
- [ ] **Cleanup fixture:** `rmdir` the source junction first, then delete the
      destination and any logs. Never use recursive delete on the junction itself.

## 6. WSL check (only when changing WSL guidance)

- [ ] On a machine with a disposable WSL distro, `wsl --list --verbose` shows its
      state. Stop it before moving.
- [ ] `wsl --manage <Distro> --move <empty/new directory>` succeeds; `--list --verbose`
      and the registry BasePath reflect the new location.
- [ ] `wsl -d <Distro> -- echo WSL_OK_FROM_MOVE` exits 0. If it was stopped before,
      run `wsl --terminate <Distro>` afterwards.
- [ ] The original C: `ext4.vhdx` no longer exists; nothing was moved via a junction.

## 7. Operator post-run check (for the final report)

- [ ] Read the cleanup log. Separate fully deleted, partial/locked and already absent.
      Quote the logical bytes measured and the free-space change, noting their
      different times and meanings.
- [ ] Check every created junction with `Get-Item <path> -Force | Select LinkType,Target`
      and read one real file through the original path.
- [ ] Reopen the affected apps with the user and confirm they start. JetBrains IDEs
      may spend time reindexing; caches may redownload.
- [ ] If possible, run one final elevated scan with the same launcher (`C_after.csv`)
      and compare before/after using the same metric.
- [ ] State what was **not** touched and what needs separate approval (restore
      points, Windows component cleanup, app uninstalls, built-in storage cleanup).
- [ ] Warn the user not to remove or rename the offload root while junctions use it.
- [ ] Keep the manifest, JSON logs and raw reports outside C: and outside the repo.

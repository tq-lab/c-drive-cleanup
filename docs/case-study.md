# Case study: one Windows 11 C: cleanup

**English** | [简体中文](case-study.zh-CN.md)

This is the anonymised run that motivated the skill. Capacity values use the Windows
1024-based display. Paths use environment-variable patterns rather than a real user
name. The figures are observations from one machine, not guarantees.

## Starting point

- First full scan: C: used **323.27 GB**, free **42.25 GB** of 365.52 GB.
- `%LOCALAPPDATA%` allocated: **77.45 GB** across about **1.02 million files**.
- Largest `Local` children: Programs 8.60 GB, npm-cache 6.14 GB, WSL disk 5.10 GB,
  Microsoft 5.09 GB, Temp 4.93 GB, Doubao 4.82 GB, JetBrains 3.99 GB, Qianwen 3.71 GB.
- `%APPDATA%` was about 57.5 GB (led by WeChat/Tencent/WPS/Qoder data); `%USERPROFILE%\.cache`
  was 11.78 GB (models and browser caches). Those were not treated as disposable.
- An early `Get-PSDrive` check showed 33.95 GB free; by the time the full scan ran it
  was 42.25 GB and before the cleanup script started it was 49.76 GB. Those earlier
  changes happened before this workflow deleted anything and were not claimed as its
  result.

## Scanning: elevated versus not

The first exploratory directory walk of `%LOCALAPPDATA%` was non-elevated and took
74 s. A non-elevated full C: directory walk took 140 s. The later elevated NTFS MFT
scan (UAC accepted by the user) took **56 s** for the whole C: drive. This is why the
skill requires Administrator rights for its NTFS `$MFT` scan and has no silent
non-admin fallback.

The directory-walk report accounted for ~298.8 GB allocated. The actual used space
was ~323.3 GB. An elevated read-only rescan surfaced the protected areas: `System
Volume Information` 7.26 GB, `Program Files\WindowsApps` 10.52 GB, `$MFT` 3.65 GB and
other NTFS metadata, plus system-managed portions of `Windows`, `Program Files` and
`ProgramData`.

## Approved cleanup

The user was shown the itemised categories and exact paths before anything was
deleted. A manifest of **61** targets was executed:

- **57** fully removed
- **2** partially removed (Doubao was running and held its gecko cache database and
  a browser-cache journal; the script skipped the locks and did not close the app)
- **2** already absent before the script reached them (an old DingTalk update unpack
  directory and a diagnostics output directory — not counted as deleted by the script)

Measured logical size before deletion was about **27.66 GB** in total. The largest
items included:

| Target (pattern) | Logical size before deletion |
|---|---:|
| `%LOCALAPPDATA%\npm-cache` | 4.16 GB |
| `%LOCALAPPDATA%\uv\cache` | 2.24 GB |
| `%APPDATA%\npm-cache` | 1.89 GB |
| `%LOCALAPPDATA%\Temp\nslD684.tmp` | 1.85 GB |
| `%APPDATA%\Code\CachedExtensionVSIXs` | 1.43 GB |
| `%LOCALAPPDATA%\goimports` | 1.42 GB |
| `%LOCALAPPDATA%\NuGet` | 1.10 GB |
| `%LOCALAPPDATA%\deno\npm` | 1.08 GB |
| `%LOCALAPPDATA%\pnpm-cache` | 0.98 GB |
| `%LOCALAPPDATA%\Doubao\User Data\update` | 0.80 GB |

The list also included JetBrains IDE indexes/caches (rebuilt on next launch),
Playwright leftovers, NuGet HTTP caches, VSIX caches, obsolete updater installers,
Postman old versions, GoLand old agent runtimes, curated Temp leftovers and a few
OAuth/telemetry/installer files. Installed apps, chat data, browser profiles,
personal documents and Windows components were not touched.

## Approved migrations

After separate confirmation, six directories were copied to a non-C: offload root,
verified, switched by a junction and only then removed from C::

| Directory | Data | Files |
|---|---:|---:|
| `%USERPROFILE%\.cache` | 11.72 GB | 35,758 regular files |
| `%USERPROFILE%\go\pkg\mod` | 4.16 GB | 180,061 |
| `%USERPROFILE%\.nuget\packages` | 1.31 GB | 8,965 |
| `%LOCALAPPDATA%\ms-playwright` | 1.42 GB | 1,222 |
| `%LOCALAPPDATA%\ms-playwright-mcp` | 0.48 GB | 1,809 |
| `%LOCALAPPDATA%\camoufox` | 0.97 GB | 1,158 |

Total directory data was about **20.07 GB**. The stopped WSL `Ubuntu-24.04` distro
was moved with `wsl --manage Ubuntu-24.04 --move <target>` (~5.10 GB), verified by
launching a harmless command and then terminated again.

Things that mattered:

- Robocopy skipped 36 reparse entries in `.cache` (34 Hugging Face file symlinks plus
  two directory junctions). The migration helper enumerated and recreated them on the
  destination instead of assuming Robocopy preserved them.
- One of those junctions (`magpie\bun\install-cache\...\0.1.41@@@1`) already pointed at
  a missing target before migration. It was logged as omitted; no live data was lost.
- The NuGet switch initially failed with Access Denied. Windows Restart Manager found
  no file locks; handle inspection showed Qoder CN IDE's extension-host process
  holding directory handles below `.nuget\packages`. The user closed Qoder normally;
  rerunning the verified migration succeeded. The helper therefore treats an existing
  target as a resumable copy and never force-closes an app.

## Final state of the cleanup

- C: used **253.55 GB**, free **111.97 GB**.
- `%LOCALAPPDATA%` allocated **40.38 GB** (down from 77.45 GB) and **569,203 files**
  (down from about 1.02 million).
- Work was judged by both its item logs and `Get-PSDrive`; the pre/post numbers are
  reported with their measurement times, not as a single conflated "freed" number.

## Validation of the bundled scanner (`treemap-cli`)

The first implementation was a pure-Python read-only MFT parser. It scanned the same
C: volume in about 35 s and wrote a 400 MB CSV in about 19 s (roughly 57 s total).
After benchmarking alternatives, the project replaced it with a small adapter around
**treemap-cli 0.1.0**, a prebuilt Rust extension under the MIT License. The dependency
is pinned in `requirements.txt`; no Rust compiler is required on the user's machine.

Validation on the C: volume after the cleanup:

- `method="mft"`, `hardlinks="once"`, **0 errors**. The integrated scan took **4.73 s**
  and covered **2,138,060 file entries** plus **543,312 directories** (2,681,373 nodes).
- `to_csv()` wrote 437.4 MB in **4.71 s**. Peak working set in the benchmark run was
  about **1.40 GB** (about 339 MB remained after the scan). Total scan + export was
  therefore about **9.5 s**, roughly 6x faster than the pure-Python implementation.
- Root allocated space was **272,517,689,344 bytes (253.80 GiB)** and logical size was
  **268,644,542,343 bytes (250.19 GiB)**. The previous pure-Python snapshot reported
  270,759,600,128 bytes allocated. The new total is about **1.76 GB (0.65%) higher**.
  treemap-cli includes directory index blocks (`$INDEX_ALLOCATION`), which the Python
  prototype did not; these numbers also come from scans taken at different times, so
  compare them as reference results using different definitions, not as an error bound.
- The new file-entry count is 84,983 higher than the previous 2,053,077. treemap-cli
  includes hard-link alias paths as rows; duplicate aliases carry zero size and
  allocation, so totals are not double-counted. Use the same counting rule when
  comparing tools. The logical totals differed by only about 0.20% across the two
  snapshots.
- The existing `analyze_scan.py` reads treemap-cli's CSV unchanged (`File Name, Size,
  Allocated, Modified, Attributes, Files, Folders`). It has no capacity columns, so
  read free/used space separately with `Get-PSDrive C`.
- `treemap-cli` is a young 0.1.0 dependency. Pin the version, review upgrades and
  rerun this validation before changing it.

The scripts in this repository encode these lessons. The actual scan CSVs and cleanup
logs stayed on the operator's machine and are not part of this project.
*** End Patch

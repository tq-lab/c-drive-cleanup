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

## Validation of the bundled Python MFT scanner

The project now ships its own read-only scanner (`ntfs_mft_scan.py`). It was validated
on the same C: volume after the cleanup and compared with an independent baseline
measurement taken immediately afterwards.

- The scanner parsed 3,827,456 MFT slots covering the whole MFT (3.92 GB of MFT data).
  It produced **2,052,645 file records** and **543,172 directory records**.
- Its root **AllocatedSize** was 270,716,796,928 bytes. The baseline reported
  270,720,602,112 bytes: a difference of **-3,805,184 bytes (-0.0014%)**. All top-level
  directories matched within about 57 MiB and the top 60 allocated directory paths
  overlapped **60/60**.
- On the test machine the scan took about 35 s, directory roll-up about 3 s, and CSV
  writing about 19 s (about **57 s total**). The earlier native scanner took about 41 s
  for its CSV.
- The baseline reported **2,135,435 files** and a logical total of 286.04 GB; this
  scanner reports 2,052,645 file records and 268.06 GB of logical size. The difference
  is mainly hard-link aliases: the baseline lists more names for the same physical
  record, while this scanner emits one primary path per record and counts allocated
  space once. It also explains why per-directory attribution differs in a few
  hard-link-heavy Windows directories (`WinSxS` vs `System32`/`DriverStore`) even
  though the total is correct.
- The scanner parses `$ATTRIBUTE_LIST` extension records (including extra `$DATA`
  extents and `$FILE_NAME` in extension records), named `$DATA` streams such as
  `$UsnJrnl:$J`, and applies NTFS update-sequence fixups. The final validation reported
  zero parse errors and zero unresolved/orphan directory records. Four metadata-style
  records had no name or data; they are reported as `unresolved_nameless_records` and
  are not counted as files.

The scripts in this repository encode these lessons. The actual scan CSVs and cleanup
logs stayed on the operator's machine and are not part of this project.
*** End Patch

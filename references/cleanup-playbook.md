# Cleanup Playbook

This reference captures the judgment calls that the scripts cannot make for you.
The core rule is simple: **NTFS `$MFT` scans are Administrator-only; deletion and
moves happen only after the user explicitly approves the exact targets.**

## 1. Reading the scanner's CSV output correctly

- `run_ntfs_scan.ps1` launches `treemap_scan.py` (backed by the pinned `treemap-cli`
  Rust extension) elevated via UAC. Install `requirements.txt` with the same Python
  interpreter first. Raw-volume access requires an Administrator token, and the
  adapter exits with code 3 if it is not elevated and code 4 if the dependency is
  missing. It forces `method="mft"`; there is no non-admin fallback. If the user
  declines UAC, stop and ask.
- The scanner reads a local NTFS volume by drive letter. Its CSV columns are `File
  Name`, `Size`, `Allocated`, `Modified`, `Attributes`, `Files`, `Folders`. Folder
  names end with `\`; folder rows carry recursive totals. There are no capacity
  columns: read free/used space separately with `Get-PSDrive C`. The `.summary.json`
  records `method`, `hardlinks`, scan/CSV seconds, `scan_errors` and root totals.
- `Allocated` includes allocated clusters from all `$DATA` streams (named and
  compressed streams included) and directory index blocks (`$INDEX_ALLOCATION`).
  `Size` is the unnamed stream's logical size. Hard links are counted once for
  allocation (`hardlinks="once"`): duplicate alias rows carry zero size and zero
  allocation, while the `Files` count includes them. Tools that omit index blocks or
  do not list alias rows will report different totals; compare definitions before
  declaring a discrepancy. Use allocated totals for ranking.
- The backend merges `$ATTRIBUTE_LIST` extension records and named streams. Check
  `summary.stats.scan_errors`; investigate a nonzero value before trusting totals.
- Junctions/reparse points are not traversed via directory walking; every file is
  placed by its actual MFT parent. After moving a cache to another drive, the original
  C: path still works through a junction, while the scan counts the target once.
- `Get-PSDrive` reports bytes. The gap between scanned allocations and actual used space
  includes NTFS metadata (`$MFT`, `$LogFile`, `$Bitmap`, ...) and reserved space; do
  not call it deleted data.
- Free space is a moving target. Other processes or Windows can free/consume space
  while you work. Always note when the baseline was taken, record the same metric
  before/after, and never attribute another process's cleanup to your script.

## 2. What is usually safe to delete (and what is not)

“Safe” here means **regenerable or disposable**, not “worthless”. Get approval first.

### A — likely rebuildable caches

| Area | Typical locations | What happens after cleanup |
|---|---|---|
| uv | `%LOCALAPPDATA%\uv\cache` | Next `uv` run redownloads/rebuilds packages; hard links mean logical bytes can exceed actual freed space |
| npm | `%LOCALAPPDATA%\npm-cache` (`_cacache`, `_npx`), `%APPDATA%\npm-cache` | npm/npx redownload packages; look for both caches |
| pnpm | `%LOCALAPPDATA%\pnpm-cache`, `%LOCALAPPDATA%\pnpm\store` | Metadata/packages re-fetched; `pnpm store prune` is the app-native option |
| NuGet HTTP cache | `%LOCALAPPDATA%\NuGet` (`v3-cache`, `Cache`) | Re-fetched on restore; this is **not** the same as global packages under `%USERPROFILE%\.nuget\packages` |
| pip | `%LOCALAPPDATA%\pip\Cache` | Redownload on next install |
| Deno | `%LOCALAPPDATA%\deno\npm` | Redownload |
| Cypress | `%LOCALAPPDATA%\Cypress\Cache` | Cypress binary redownloaded when used |
| Go tooling | `%LOCALAPPDATA%\goimports` (gopls index), `%LOCALAPPDATA%\go-build` | Rebuilds; not the `go\pkg\mod` module cache |
| JetBrains caches | `%LOCALAPPDATA%\JetBrains\<IDE>\index`, `caches`, `jcef_cache`, `log`, `full-line` | IDE rebuilds indexes on next launch; expect slower first start |
| VS Code VSIX cache | `%APPDATA%\Code\CachedExtensionVSIXs` | Cached extension installer archives; installed extensions remain |
| Qoder VSIX cache | `%APPDATA%\QoderCN\CachedExtensionVSIXs` | Cached installers; installed extensions remain |
| Browser/Electron caches | under a profile: `Cache`, `Code Cache`, `GPUCache`, `ShaderCache`, `GrShaderCache`, `Service Worker\CacheStorage` | Re-fetched; close the app for a full cleanup |
| Electron app caches | e.g. `Doubao\User Data\gecko_cache`, `Default\Cache`, `Code Cache`, update download staging | Re-downloaded; SQLite/journal files often stay locked while the app runs |
| App updater leftovers | old `*-updater\installer.exe`, `pending\`, old unpacked update dirs | May forgo a pending update; verify the app/version and whether it is still current before deleting |
| Installer extraction temp | `%LOCALAPPDATA%\Temp\nsl*.tmp`, stale unpacked updater folders, `go-build*`, telemetry jars | Disposable once the installer/process is no longer running |
| WPS temp | `%APPDATA%\kingsoft\office6\pdf\temp`, `office6\cache` | Temporary OCR/PDF artifacts; close WPS first |
| Qianwen browser caches | `%LOCALAPPDATA%\Qianwen\User Data\Default\Cache`, `remote_resource_cache` | Re-fetched; do not remove the whole `qwen-agent` tree |

### B — old versions / leftovers (still confirm)

- Multiple `app-12.x.y` directories under `%LOCALAPPDATA%\Postman` — keep the active
 /newest one, verify which is running.
- Old background-agent runtime directories, e.g.
  `JetBrains\GoLand*\acp-agents\codebuddy-code\<old-version>`, old `*.zip` plugin
  bundles, `QuarkMini\download\...exe`, old `ApiPost_Setup...exe`.
- Delete old updater installers only after checking whether they belong to the
  currently installed version. Some apps keep a genuine pending update; leave it
  unless the user accepts losing that pending update.
- “Two full copies” in one vendor directory can be an intentionally retained previous
  version. Prefer the vendor's cleanup/uninstall mechanism when in doubt.

### C — Temp: curate, do not blind-wipe

- Use `analyze_scan.py --children` and `--prefix` on `%LOCALAPPDATA%\Temp` to find
  the GB-scale leftovers; most of Temp is tiny files.
- Typical safe targets: installer extraction folders (`nsl*.tmp`), old updater
  unpack folders (`DingTalkUpdate_*`, `vscode-stable-user-*`), compiler/build temp
  (`go-build*`, `Roslyn`), stale telemetry jars.
- Skip anything currently updated or ambiguous (`FirmBankSetup.exe`, a `res.exe`/
  `res.zip` you cannot attribute, the currently active app's native cache directory).
- Temp items can disappear on their own between scan and cleanup. Record them as
  “already absent”, not as something you deleted.

### Do not treat as cache by name

- `%LOCALAPPDATA%\Programs` — actually installed apps (Python, editors, tool bundles).
  `Program Files`, `WindowsApps` are installed software too.
- Browser profile `Extensions`, `IndexedDB`, `Local Storage`, `Session Storage`,
  cookies, history: user/site data, possible logins and unsaved state. Clearing a
  browser `Cache` is different from clearing a profile.
- `%APPDATA%\WxDirDataPath`, `Tencent`, `WeChat Files`, `QQ`, `WXWork` — chats, images,
  files and account state. Use the app's storage manager; never hand-delete.
- `C:\Users\*\AppData\Roaming\Python`, `.vscode\extensions`, `.rustup`, `.cargo`,
  `.conda`, `.local\share\argos-translate` — installed packages/models/toolchains.
  Uninstall, reinstall or migrate only when the user chooses; not disposable caches.
- Project `node_modules`, `.venv`, build dirs inside source trees — not in these
  cleanup lists unless the user specifically approves each project.
- `Windows\WinSxS`, `Windows\Installer`, `Windows\System32`, `ProgramData\Package Cache`,
  `System Volume Information`, `$MFT`, pagefile/hiberfil/swapfile — OS-managed.
  Manual deletion ranges from useless to destructive. Use Disk Cleanup / DISM /
  System Protection UI with separate approval.

## 3. Locks and running programs

- **Never kill an app to make a delete succeed.** Do not use `Stop-Process`/Task
  Manager without the user's separate approval. A locked cache is a normal partial
  result; record remaining size and ask the user to close the app normally.
- Chromium/Electron apps keep `Cache\...\journal.baj`, SQLite files, LevelDB LOCKs
  open. Closing the app is usually the only way to clear the last few MB.
- IDE caches are best cleared while the IDE is closed. After cleanup, JetBrains
  indexes rebuild on next open — tell the user.
- **Directory handles are not always files.** Restart Manager may report no file
  locks while renaming a directory still fails with WinError 5. Electron/VS Code
  extension hosts can watch NuGet package directories; a terminal may have its CWD
  inside a folder. We observed Qoder CN IDE's extension host holding directory
  handles under `%USERPROFILE%\.nuget\packages`; closing Qoder released the switch.
  When `os.rename` raises Access Denied, check Qoder/VS Code/IDEs, terminals,
  dotnet/MSBuild and file indexers before retrying. The migration script resumes.
- `hiberfil.sys` may not appear as a normal file in the scan (system-protected). Disk
  Cleanup / `powercfg` changes require elevated, explicit approval.

## 4. Migration: what to move, and how to avoid data loss

### Good relocation candidates (after approval)

- `%USERPROFILE%\.cache` (Hugging Face, Puppeteer, HyperFrames models etc.) — can grow
  to many GB; still useful, so prefer migrate over delete.
- `%USERPROFILE%\go\pkg\mod` — Go module cache; `GOMODCACHE` default; large and
  re-downloadable but useful to keep.
- `%USERPROFILE%\.nuget\packages` — NuGet global package cache.
- `%LOCALAPPDATA%\ms-playwright`, `%LOCALAPPDATA%\ms-playwright-mcp`,
  `%LOCALAPPDATA%\camoufox`, `%LOCALAPPDATA%\Cypress\Cache`, etc. — reinstallable
  browsers/runtimes; migrate if the user still uses them.
- `%LOCALAPPDATA%\wsl\<guid>\ext4.vhdx` — move only with `wsl --manage <distro> --move`;
  a junction is NOT valid for a live WSL distribution.
- `%LOCALAPPDATA%\uv\cache`, npm caches — could be relocated, but often simpler to
  delete because they redownload quickly; don't do both for the same path.

### Migration pitfalls found in the reference run

- **Do copy → verify → switch → remove old**, never a bare move/delete. Keep both
  copies until the junction has been verified.
- Robocopy is fast for regular files but **skipped symlinks/junctions** in testing
  even when asked to copy links. Enumerate reparse entries yourself before copying
  and recreate them explicitly. `migrate_tree.py` does this.
- Hugging Face snapshots use file symlinks into `blobs\...` with relative targets.
  Preserve relative targets exactly. Some Windows junctions are stored as
  `\\?\<drive>:\...` or `\\?\Global\<drive>:\...`; normalize both when comparing
  targets.
- A junction whose target was already missing on C: is broken before migration. It
  holds no data. Record it as omitted rather than inventing a target.
- If rename fails (`WinError 5/32`) or source is open: preserve both copies, close
  the app normally, rerun the same migration command. `migrate_tree.py` treats an
  existing target as resumable; Robocopy fills missing files and the verification
  must pass again. Do not manually delete the target copy or old source.
- Ensure the target drive has enough free space for a full copy while the source
  still exists. Leave a safety margin for logs/metadata.
- Do not delete anything under the offload root without replacing the C: junction;
  C: paths point there. Never use recursive delete tools that follow junctions.
- WSL: `wsl --list --verbose`; stop the distro first; `wsl --manage <name> --move
  <destination>` (WSL 2.4+/Store WSL; verified on WSL 3.0). Confirm the registry
  BasePath and run a harmless command in the distro, then stop it again if it was
  stopped before. If `--move` is unavailable, a verified export + unregister + import
  needs separate approval and a backup. Do not manually relocate the registered
  `ext4.vhdx`.
- Some tools cache install paths in config (e.g. environment variables pointing to
  the old directory). A junction covers most; after migration, restart/reopen one
  affected app and verify. If it has a settings field for storage, update it with
  approval rather than assuming.

## 5. Safety checklist

Before any delete/move:

- [ ] Scan report came from `run_ntfs_scan.ps1` with a successful elevated exit, and
      the `.summary.json` has `method="mft"` and `scan_errors=0` (investigate anything
      else before relying on the totals).
- [ ] Exact paths are listed (no wildcards); each lies under a specific allowed root.
- [ ] The user saw itemized paths/categories and consequences and said yes; their
      answer is recorded in `approval.summary`; `confirmed` is true only now.
- [ ] Running app held files identified; user knows they may need to close apps.
- [ ] Destination for migration is outside C:, has enough free space, and is not
      inside the offload root/another linked directory.
- [ ] No cleanup target is a junction/reparse point; script refuses these.
- [ ] Protected OS files, chats, cloud files, browser profile data, installed apps
      and personal documents are untouched.

After:

- [ ] Read the JSON log; identify deleted / partial / already absent counts.
- [ ] Check real free space (`Get-PSDrive C,D` with the actual target drive) before vs after; do not count the
      same cleanup twice when both total size and free-space delta are reported.
- [ ] For each migration, inspect `Get-Item` junction target and read a file via the
      original C: path; test WSL startup if moved.
- [ ] Do not over-claim: “full delete” should not include locked partials, and early
      system cleanup should not be credited to your script.
- [ ] Keep the report/logs; mention what remains and what needs separate approval.

For a concrete, anonymised before/after example and the lessons behind these
recommendations, read [`docs/case-study.md`](../docs/case-study.md).

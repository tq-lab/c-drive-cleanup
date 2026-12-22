# 案例研究：一次 Windows 11 C 盘清理

**简体中文** | [English](case-study.md)

这是促成这套 skill 的匿名实测记录。容量沿用 Windows 的 1024 进制显示。路径使用环境变量
模式，而不是真实用户名。以下数字来自一台机器的实际观察，不构成性能或节省空间的承诺。

## 起始状态

- 首次全盘扫描：C 盘已用 **323.27 GB**，在 365.52 GB 总量中可用 **42.25 GB**。
- `%LOCALAPPDATA%` 分配空间：**77.45 GB**，约 **102 万个文件**。
- `Local` 下最大的子目录：Programs 8.60 GB、npm-cache 6.14 GB、WSL 磁盘 5.10 GB、
  Microsoft 5.09 GB、Temp 4.93 GB、Doubao 4.82 GB、JetBrains 3.99 GB、Qianwen 3.71 GB。
- `%APPDATA%` 约 57.5 GB（主要是微信、腾讯系、WPS、Qoder 的数据）；
  `%USERPROFILE%\.cache` 为 11.78 GB（模型与浏览器缓存）。这些没有被当作可任意丢弃的数据。
- 早先一次 `Get-PSDrive` 检查显示可用 33.95 GB；等到全盘扫描时已变为 42.25 GB，清理脚本
  启动前又变为 49.76 GB。这些变化发生在本流程删除任何文件之前，因此没有算作本流程的成果。

## 扫描：管理员提权与不提权

最早对 `%LOCALAPPDATA%` 的探索性目录遍历没有提权，耗时 74 秒。非管理员全盘 C 盘目录
遍历耗时 140 秒。后来的管理员提权 NTFS MFT 扫描（用户接受 UAC）只用了 **56 秒**就完成了
整个 C 盘。因此，本 skill 要求 NTFS `$MFT` 扫描必须有管理员权限，且不会悄悄回退到非管理员
扫描。

目录遍历报告统计到约 298.8 GB 分配空间，而实际已用空间约 323.3 GB。管理员只读重扫发现
了受保护区域：`System Volume Information` 7.26 GB、`Program Files\WindowsApps` 10.52 GB、
`$MFT` 3.65 GB 及其他 NTFS 元数据，此外还有 `Windows`、`Program Files` 和 `ProgramData`
中受系统管理的部分。

## 已获批准的清理

删除任何内容之前，用户已经看到了逐项类别和确切路径。最终执行了包含 **61** 个目标的清单：

- **57** 个完整删除
- **2** 个部分删除（豆包正在运行，占用了它的 gecko 缓存数据库和浏览器缓存日志；脚本跳过
  被锁文件，没有关闭豆包）
- **2** 个在脚本处理前就已不存在（一个旧的钉钉更新解包目录和一个诊断输出目录——没有
  计为脚本删除）

删除前实测的逻辑大小合计约 **27.66 GB**。最大的清理项包括：

| 目标（路径模式） | 删除前逻辑大小 |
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

清单还包括 JetBrains IDE 的索引/缓存（下次启动会重建）、Playwright 残留、NuGet HTTP 缓存、
VSIX 缓存、过期更新器安装包、Postman 旧版本、GoLand 旧版 Agent 运行环境、筛选过的 Temp
残留，以及少量 OAuth、遥测和安装器文件。已安装程序、聊天数据、浏览器配置、个人文档和
Windows 组件均未改动。

## 已获批准的迁移

再次单独确认后，六个目录被复制到非 C 盘的缓存卸载根目录，经过校验后切换为目录联接，
最后才从 C 盘删除旧副本：

| 目录 | 数据量 | 文件数 |
|---|---:|---:|
| `%USERPROFILE%\.cache` | 11.72 GB | 35,758 个普通文件 |
| `%USERPROFILE%\go\pkg\mod` | 4.16 GB | 180,061 |
| `%USERPROFILE%\.nuget\packages` | 1.31 GB | 8,965 |
| `%LOCALAPPDATA%\ms-playwright` | 1.42 GB | 1,222 |
| `%LOCALAPPDATA%\ms-playwright-mcp` | 0.48 GB | 1,809 |
| `%LOCALAPPDATA%\camoufox` | 0.97 GB | 1,158 |

目录数据合计约 **20.07 GB**。当时处于停止状态的 WSL `Ubuntu-24.04` 发行版通过
`wsl --manage Ubuntu-24.04 --move <target>` 迁移（约 5.10 GB），随后执行一个无害命令
验证启动成功，再将其停止。

几个关键点：

- Robocopy 在 `.cache` 中跳过了 36 个重解析项（34 个 Hugging Face 文件符号链接和 2 个
  目录联接）。迁移脚本自行枚举并在目标端重建了这些链接，没有假设 Robocopy 已经保留它们。
- 其中一个目录联接（`magpie\bun\install-cache\...\0.1.41@@@1`）在迁移前就已指向不存在
  的目标。脚本记录并省略了它，没有丢失任何有效数据。
- NuGet 的切换最初因“拒绝访问”失败。Windows Restart Manager 查不到文件锁；进一步检查
  句柄后发现 Qoder CN IDE 的扩展宿主进程持有 `.nuget\packages` 下的目录句柄。用户正常
  关闭 Qoder 后，重新运行迁移即成功。因此，迁移脚本把已存在的目标视作可续传副本，并且
  永远不会强制结束应用。

## 清理后的最终状态

- C 盘已用 **253.55 GB**，可用 **111.97 GB**。
- `%LOCALAPPDATA%` 分配空间 **40.38 GB**（从 77.45 GB 降低），文件数 **569,203**
  （从约 102 万降低）。
- 结果由逐项日志和 `Get-PSDrive` 共同佐证；前后数字都注明了测量时间，没有混成一个笼统的
  “释放量”。

## 内置 Python MFT 扫描器的验证

本项目现在自带只读扫描器（`ntfs_mft_scan.py`）。在清理完成后，它在同一个 C 盘卷上完成
验证，并立刻与一次独立基准测量对照。

- 扫描器解析了 3,827,456 个 MFT 槽位，覆盖整个 MFT（约 3.92 GB 的 MFT 数据），得到
  **2,052,645 条文件记录**和 **543,172 条目录记录**。
- 根目录 **AllocatedSize** 为 270,716,796,928 字节；基准报告为 270,720,602,112 字节，
  差异 **-3,805,184 字节（-0.0014%）**。所有顶层目录的差异不超过约 57 MiB，按分配空间
  排序的前 60 个目录路径全部一致（**60/60**）。
- 在测试机器上，扫描约 35 秒，目录汇总约 3 秒，CSV 写入约 19 秒（合计约 **57 秒**）。
  早先的原生扫描器写 CSV 约 41 秒。
- 基准报告 **2,135,435 个文件**、逻辑大小 286.04 GB；本扫描器报告 2,052,645 条文件记录、
  268.06 GB 逻辑大小。差异主要来自硬链接别名：基准会为同一物理记录的多个名字分别列出，
  而本扫描器每个 MFT 记录只输出一个主路径，并且分配空间只计一次。这也解释了为什么少数
  硬链接密集的 Windows 目录（`WinSxS` 与 `System32`/`DriverStore`）逐目录归属不同，但
  总量仍然正确。
- 扫描器解析 `$ATTRIBUTE_LIST` 扩展记录（包括额外的 `$DATA` 区间和位于扩展记录中的
  `$FILE_NAME`）、`$UsnJrnl:$J` 等命名 `$DATA` 流，并应用 NTFS update-sequence 修复。
  最终验证记录到 0 个解析错误、0 个未解析目录或孤儿目录。另有 4 条没有名称也没有数据的
  元数据式记录，它们会记入 `unresolved_nameless_records`，不计为文件。

本仓库中的脚本记录了这些经验教训。实际的扫描 CSV 和清理日志留在操作者机器上，不属于
本项目。

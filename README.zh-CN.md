# Windows C 盘空间清理

**简体中文** | [English](README.md)

一个源代码公开的 Agent Skill，内置**只读的 NTFS `$MFT` 扫描器**，用于安全地审计并回收
Windows C 盘空间。它会引导 AI agent 完成管理员权限扫描、基于证据的诊断、明确征求用户
同意、按清单执行的清理、可恢复的缓存迁移，以及最终的清理报告。

它面向的常见情况是：`C:\Users\<you>\AppData\Local`、开发工具缓存或
`%USERPROFILE%\.cache` 已经增长到几十 GB，但又不能不加区分地直接删除文件夹。

## 它能做什么

- **内置 NTFS 扫描器**：纯 Python 在提权后直接读取 NTFS 主文件表（MFT），无需外部磁盘
  分析工具，也无需安装驱动。
- **自上而下分析**：流式 CSV 分析器按分配空间对目录排名，并逐层查看子目录、大文件和
  扩展名分布。
- **强制确认门槛**：Agent 必须列出确切路径、大小和影响，等待用户明确同意，然后把这次
  同意记录到清单里。
- **更安全的清理**：默认只做 dry-run；限定允许的根目录；拒绝通配符和重解析点；为每个
  目标记录 JSON 日志；不结束进程，也不强制删除被锁定文件。
- **缓存迁移**：把目录复制到另一个磁盘，保留符号链接和目录联接，校验文件数、字节数、
  链接目标和 3 个 SHA-256 抽样文件，再在原 C 盘路径建立目录联接，最后才删除旧副本。
- **正确处理 WSL**：对已停止的发行版使用 `wsl --manage <distro> --move`，绝不对它的
  `ext4.vhdx` 建立目录联接。
- **内置恢复路径**：迁移切换被占用时会同时保留两份数据，用户正常关闭应用后可以继续
  完成切换。

完整 Agent 工作流见 [`SKILL.md`](SKILL.md)。哪些内容通常算缓存、哪些属于用户或系统
数据，见 [`references/cleanup-playbook.md`](references/cleanup-playbook.md)。

## 环境要求

- Windows 10/11 x64，本地 **NTFS** 卷
- Windows PowerShell 5.1 或更新版本（推荐 PowerShell 7）
- Python 3.10 或更新版本（只用标准库，无需 pip 安装依赖）
- 通过 UAC 获取管理员权限，用于只读扫描
- 一个有足够剩余空间的非 C 盘位置，用于存放扫描 CSV（通常约 400 MB）及迁移目标
- 不需要任何第三方扫描器

## 安装

仓库根目录本身就是这个 skill。在 Windows 上把它放到全局 Agent skills 目录，目录名为
`windows-c-drive-cleanup`：

```powershell
$skill = "$env:USERPROFILE\.agents\skills\windows-c-drive-cleanup"
New-Item -ItemType Directory -Path (Split-Path $skill) -Force | Out-Null
git clone <this-repository-url> $skill
```

如果使用的 Agent 采用其他 skills 目录，把仓库克隆或复制到对应位置即可。如果 Agent
已经在运行，可能需要重启或刷新 skill 列表。无需安装器、构建步骤或后台服务。

## 快速开始

把示例路径替换成你机器上的真实路径。下文的 `D:` 表示“任意非 C 盘盘符”。

```powershell
$skill = "$env:USERPROFILE\.agents\skills\windows-c-drive-cleanup"
$work  = 'D:\disk-cleanup\run1'
New-Item -ItemType Directory -Path $work -Force | Out-Null

& "$skill\scripts\run_ntfs_scan.ps1" -Drive 'C:' -OutFile "$work\C_before.csv"
python "$skill\scripts\analyze_scan.py" "$work\C_before.csv" `
  --summary --child-top 25 --top-files 25 --ext
```

运行扫描时，Windows 会弹出 UAC 提示，请点击“是”。扫描过程只读取信息。启动脚本会自动
在 `PATH` 中寻找 `python.exe`；必要时可用 `-PythonPath` 指定 Python 3.10+ 解释器。
后续的清理与迁移步骤见 [`SKILL.md`](SKILL.md)，而且必须先经过你对具体目标的明确确认。

## 如何保证安全

1. 诊断阶段只读取数据，不会因为 Agent 认为某个目录“像缓存”就删除它。
2. Agent 必须展示确切路径、大小、会重新下载或重建的内容，以及需要关闭的软件。
   笼统地说“帮我清理 C 盘”不构成删除许可。
3. `run_cleanup.py` 默认只做 dry-run。真正删除同时需要 `--execute`，以及用户答复后写入
   清单的 `approval.confirmed: true`。
4. `allowed_roots`、禁止通配符的确切路径、重叠检查和拒绝重解析点，使清理严格限制在
   已批准的范围内。缺失或被占用的目标会被如实记录，不会隐藏。
5. `migrate_tree.py` 先复制、校验并保留备份，然后才切换 C 盘目录联接。如果切换受阻，
   两份数据都会保留，重新运行命令即可继续，无需从头复制全部文件。
6. 系统管理的文件、应用数据库、聊天记录、云文件、浏览器配置、已安装程序和用户
   文档，明确不属于自动删除的范围。

## NTFS 扫描器如何工作

`scripts/run_ntfs_scan.ps1` 使用 `Start-Process -Verb RunAs` 启动
`scripts/ntfs_mft_scan.py`。扫描器以只读方式打开 `\\.\C:`，向 Windows 查询 NTFS 卷
布局，沿 `$MFT` 数据段读取主文件表，应用 NTFS update-sequence 修复，解析
`$STANDARD_INFORMATION`、`$FILE_NAME`、`$DATA`、`$ATTRIBUTE_LIST`、扩展记录和命名
数据流，然后解析父目录树，把文件分配空间向上汇总为目录大小。

读取原始卷和 MFT 需要管理员权限。若 UAC 被拒绝，启动脚本会停止；Python 进程如果未
提权也会以退出码 3 失败。不存在慢速的非管理员回退模式。

在参考机器上，扫描器处理了 3,827,456 个 MFT 槽位（约 205 万条文件记录）：扫描约
35 秒，目录汇总约 3 秒，写入约 400 MB CSV 约 19 秒。这与常见的原生磁盘分析工具处于
同一量级，并远快于通过 Win32 API 逐目录遍历。

### 精度说明

- **AllocatedSize** 包含一个文件记录所有 `$DATA` 流（含命名流）的已分配簇。
- **LogicalSize** 是该文件记录无名称数据流的逻辑大小。
- 扫描器只输出每个文件记录的一个主路径，并只计入一次分配空间；不会把硬链接的每个别名
  分别列出，因此文件数和逻辑大小合计可能低于会把所有硬链接名都列出的工具。`WinSxS`、
  `System32` 等硬链接密集目录的逐目录归属可能不同，但分配空间总数正确。
- 与独立基准验证时，总分配空间误差在 **0.002%** 以内，所有顶层目录差异不超过约 60 MiB，
  按分配空间排序的前 60 个目录全部命中相同路径。详见 [`docs/case-study.zh-CN.md`](docs/case-study.zh-CN.md)。

## 验证仅靠人工完成

本项目有意**不包含自动化测试套件，也不包含 CI 工作流**。递归删除和目录联接切换属于
高风险操作，因此每次修改都由维护者在可丢弃的 Windows 测试账户中按清单人工验证后再
发布。人工验证清单见 [`docs/manual-verification.zh-CN.md`](docs/manual-verification.zh-CN.md)，
涵盖 UAC 接受与拒绝、扫描器检查、清理安全边界、迁移恢复、链接保留以及最终操作者复核。

这次真实清理与扫描器验证的匿名完整记录见
[`docs/case-study.zh-CN.md`](docs/case-study.zh-CN.md)，用于说明设计依据，不代表任何机器
都能达到同样的节省量。

## 仓库结构

```text
windows-c-drive-cleanup/
├── SKILL.md                    Agent 入口与完整工作流
├── scripts/
│   ├── run_ntfs_scan.ps1       NTFS 扫描器的 UAC 启动脚本
│   ├── ntfs_mft_scan.py        内置 $MFT 扫描器
│   ├── analyze_scan.py         流式 CSV 分析
│   ├── run_cleanup.py          按确认清单清理
│   └── migrate_tree.py         校验并迁移到目录联接
├── references/
│   ├── cleanup-playbook.md     缓存与数据判断、占用与迁移注意事项
│   └── report-template.md      报告模板（中文示例）
├── docs/
│   ├── manual-verification.md        英文人工验证手册
│   ├── manual-verification.zh-CN.md  中文人工验证手册
│   ├── case-study.md                 英文参考案例
│   └── case-study.zh-CN.md           中文参考案例
├── README.md                   英文 README
├── README.zh-CN.md             中文 README
├── CONTRIBUTING.md
├── CONTRIBUTING.zh-CN.md       中文贡献指南
├── SECURITY.md
├── SECURITY.zh-CN.md           中文安全策略
├── CHANGELOG.md
├── LICENSE
├── .gitignore
└── .gitattributes
```

## 限制

- 仅支持 Windows。扫描器只支持本地 **NTFS** 卷，不解析 ReFS、exFAT、FAT 或网络共享。
- 扫描器按盘符扫描整个卷，不能直接指定任意子目录；请使用分析器的 `--children`/
  `--prefix` 视图查看子树。
- 原始卷访问必须拥有管理员权限并通过 UAC；某些受限系统即使对管理员也可能禁止原始卷读取。
- 扫描器读取的是活动卷，不是取证或已删除文件恢复工具；并发写入可能让快照略有不一致。
- 每个 MFT 记录只输出一个主路径；硬链接别名计数和逐路径归属差异见上文。
- 首个实现在参考机器上扫描约 205 万条记录的 C 盘耗时约 57 秒，内存占用约数百 MB。速度
  取决于 CPU、磁盘、MFT 碎片程度和 Python 版本。
- Windows 沙箱或非提权 shell 可能没有创建符号链接的权限；迁移脚本需要能创建符号
  链接和目录联接的运行环境。
- `wsl --manage <distro> --move` 是否可用取决于 WSL 版本。作为替代的
  export/unregister/import 流程没有自动实现，必须经过额外明确确认并保留校验过的备份。
- 本 skill 不会修改注册表、关闭休眠、删除还原点、卸载程序、清空聊天记录或清理
  WinSxS。这些操作需要用户单独决定，并使用对应的 Windows 工具。
- `%LOCALAPPDATA%\Programs`、`IndexedDB`、`Extensions`、已安装的 Python 包以及
  “看起来很大”的目录不一定能当作缓存，请先阅读 playbook。
- 报告模板目前是中文示例；Agent 应当用用户使用的语言撰写最终报告。

## 贡献与安全

提交 Pull Request 前请先阅读 [`CONTRIBUTING.zh-CN.md`](CONTRIBUTING.zh-CN.md)。简要来说：
必须保留确认门槛和“扫描仅管理员”规则，使用可丢弃的测试夹具，不要附带真实扫描 CSV 或
日志，并按照[人工验证手册](docs/manual-verification.zh-CN.md)完成相关检查。

如果发现可绕过安全限制、导致误删或提权问题，请按 [`SECURITY.zh-CN.md`](SECURITY.zh-CN.md)
私下报告。不要在公开 issue 中粘贴真实路径或报告。

## 许可证

本项目以 [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) 许可证源代码公开，SPDX
标识符为 `LicenseRef-MITNC-1.0`。版权 © 2025-2026 OpenAgents, Inc.

这不是标准 MIT 许可证；完整条款（包括对特定排除方的限制）见 [LICENSE](LICENSE)。

使用本 skill 进行的任何删除或迁移风险自负；请对重要数据保留备份。

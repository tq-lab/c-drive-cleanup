# Windows C 盘空间清理

**简体中文** | [English](README.md)

一个源代码公开的 Agent Skill，通过预编译的
[`treemap-cli`](https://pypi.org/project/treemap-cli/) 扩展提供**高速只读 NTFS `$MFT`
扫描器**，用于安全地审计并回收 Windows C 盘空间。它会引导 AI agent 完成管理员权限扫描、
基于证据的诊断、明确征求用户同意、按清单执行的清理、可恢复的缓存迁移，以及最终的清理报告。

它面向的常见情况是：`C:\Users\<you>\AppData\Local`、开发工具缓存或
`%USERPROFILE%\.cache` 已经增长到几十 GB，但又不能不加区分地直接删除文件夹。

## 它能做什么

- **原生速度的 NTFS 扫描器**：一个很小的内置适配层在提权后调用 `treemap-cli` 的 Rust
  扩展，直接读取 NTFS 主文件表（MFT）；在参考机器的 210 万文件 C 盘上只需几秒。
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
- Python 3.10 或更新版本，以及固定版本的 `treemap-cli==0.1.0` wheel（用 `pip` 安装；
  不需要 Rust 编译器）
- 通过 UAC 获取管理员权限，用于只读扫描
- 一个有足够剩余空间的非 C 盘位置，用于存放扫描 CSV（通常 400–450 MB）及迁移目标

## 安装

仓库根目录本身就是这个 skill。在 Windows 上把它放到全局 Agent skills 目录，目录名为
`windows-c-drive-cleanup`：

```powershell
$skill = "$env:USERPROFILE\.agents\skills\windows-c-drive-cleanup"
New-Item -ItemType Directory -Path (Split-Path $skill) -Force | Out-Null
git clone <this-repository-url> $skill
```

如果使用的 Agent 采用其他 skills 目录，把仓库克隆或复制到对应位置即可。然后用启动脚本
将会使用的同一个 Python 解释器安装固定版本的扫描器 wheel（启动脚本默认找 PATH 上的
`python.exe`，也可以用 `-PythonPath` 指定）：

```powershell
python -m pip install -r "$skill\requirements.txt"
```

如果 Agent 已经在运行，可能需要重启或刷新 skill 列表。不需要构建扩展或启动后台服务。

## 快速开始

把示例路径替换成你机器上的真实路径。下文的 `D:` 表示“任意非 C 盘盘符”。

```powershell
$skill = "$env:USERPROFILE\.agents\skills\windows-c-drive-cleanup"
$work  = 'D:\disk-cleanup\run1'
New-Item -ItemType Directory -Path $work -Force | Out-Null
python -m pip install -r "$skill\requirements.txt"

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
`scripts/treemap_scan.py`。适配层调用 `treemap-cli` 的
`scan(path, method="mft")`；该 Rust 扩展通过 Windows API 只读打开 `\\.\C:`，沿 MFT
读取并解析记录，合并扩展记录，根据父目录关系完成汇总，最后由 `scan.to_csv()` 导出。

`requirements.txt` 固定使用预编译的 `treemap-cli==0.1.0` wheel；它是 MIT 许可的第三方
软件，不由本仓库内置分发。

读取原始卷和 MFT 需要管理员权限。若 UAC 被拒绝，启动脚本会停止；Python 进程如果未
提权也会以退出码 3 失败。适配层强制 `method="mft"` 并拒绝意外的回退；不存在慢速的
非管理员回退模式。

在参考机器上，扫描本身耗时 **4.7 秒**（2,138,060 个文件条目、543,312 个目录），
`to_csv()` 耗时 **4.7 秒**并写出 437 MB；峰值工作集约 1.4 GB，扫描报告 0 个错误。
先前的纯 Python 实现端到端约 57 秒，因此本次约快 6 倍。

### 精度说明

- **Allocated** 包含所有 `$DATA` 流（包括命名流和压缩流）的已分配簇，以及目录索引块
  （`$INDEX_ALLOCATION`）。有些工具不把索引块计入，所以总数会略小。
- **Size** 是无名称数据流的逻辑长度；目录显示子树合计。
- 硬链接的分配空间只计一次（`hardlinks="once"`）。重复别名条目携带零分配空间和零逻辑
  大小，但 `Files` 计数包含别名路径。
- 扫描器读取的是活动卷，所得结果是分配空间的时间点快照，不是事务或取证镜像。
- 最终参考扫描的根分配空间为 272,517,689,344 字节（253.80 GiB），逻辑大小为
  268,644,542,343 字节（250.19 GiB）。先前的纯 Python 版本未计入目录索引块，因此分配
  空间约低 0.65%。详见 [`docs/case-study.zh-CN.md`](docs/case-study.zh-CN.md)。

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
│   ├── treemap_scan.py         调用 treemap-cli 的 MFT 扫描适配层
│   ├── analyze_scan.py         流式 CSV 分析
│   ├── run_cleanup.py          按确认清单清理
│   └── migrate_tree.py         校验并迁移到目录联接
├── requirements.txt            固定版本的 treemap-cli wheel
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
- 扫描器使用第三方的 `treemap-cli==0.1.0`（MIT，Rust 扩展），版本固定在
  `requirements.txt`。这是一个较新的 0.1.0 库，部署到重要机器前应审阅并在升级时固定版本。
- 扫描器按盘符扫描整个卷，不能直接指定任意子目录；请使用分析器的 `--children`/
  `--prefix` 视图查看子树。
- 原始卷访问必须拥有管理员权限并通过 UAC；某些受限系统即使对管理员也可能禁止原始卷读取。
- 扫描器读取的是活动卷，不是取证或已删除文件恢复工具；并发写入可能让快照略有不一致。
- 硬链接的重复条目分配与逻辑大小均为零，但文件数仍包含它们。分配空间总数也包含目录
  索引块，跨工具比较时必须使用相同口径。详见上方精度说明。
- 参考机器上扫描约 4.7 秒、导出 CSV 约 4.7 秒，峰值工作集约 1.4 GB。速度与内存取决于
  CPU、磁盘、MFT 碎片程度、库版本和目录树形状。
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

`treemap-cli` 按 MIT License 单独分发，不随本仓库内置。

使用本 skill 进行的任何删除或迁移风险自负；请对重要数据保留备份。

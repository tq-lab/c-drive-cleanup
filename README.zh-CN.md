# Windows C 盘空间清理

**简体中文** | [English](README.md)

一个源代码公开的 Agent Skill，使用 **WizTree** 安全地审计并回收 Windows C 盘空间。它会引导
AI agent 完成管理员权限扫描、基于证据的诊断、明确征求用户同意、按清单执行的清理、
可恢复的缓存迁移，以及最终的清理报告。

它面向的常见情况是：`C:\Users\<you>\AppData\Local`、开发工具缓存或
`%USERPROFILE%\.cache` 已经增长到几十 GB，但又不能不加区分地直接删除文件夹。

## 它能做什么

- **只以管理员身份运行 WizTree 扫描**：扫描器始终通过 UAC 提权并加上 `/admin=1`；
  不会悄悄退回速度更慢的非管理员扫描。
- **自上而下分析**：流式 CSV 分析器按 WizTree 的“分配空间”对目录排名，并逐层查看
  子目录、大文件和扩展名分布。
- **强制确认门槛**：Agent 必须列出确切路径、大小和影响，等待用户明确同意，然后把
  这次同意记录到清单里。
- **更安全的清理**：默认只做 dry-run；限定允许的根目录；拒绝通配符和重解析点；
  为每个目标记录 JSON 日志；不结束进程，也不强制删除被锁定文件。
- **缓存迁移**：把目录复制到另一个磁盘，保留符号链接和目录联接，校验文件数、字节数、
  链接目标和 3 个 SHA-256 抽样文件，再在原 C 盘路径建立目录联接，最后才删除旧副本。
- **正确处理 WSL**：对已停止的发行版使用 `wsl --manage <distro> --move`，绝不对它的
  `ext4.vhdx` 建立目录联接。
- **内置恢复路径**：迁移切换被占用时会同时保留两份数据，用户正常关闭应用后可以继续
  完成切换。

完整 Agent 工作流见 [`SKILL.md`](SKILL.md)。哪些内容通常算缓存、哪些属于用户或系统
数据，见 [`references/cleanup-playbook.md`](references/cleanup-playbook.md)。

## 环境要求

- Windows 10/11 x64
- Windows PowerShell 5.1 或更新版本（推荐 PowerShell 7）
- Python 3.10 或更新版本（只用标准库，无需 pip 安装依赖）
- 用户自行提供的 64 位 **WizTree 4.x**，本仓库不附带该软件
- 一个有足够剩余空间的非 C 盘位置，用于存放报告及迁移目标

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

$wiz = 'D:\Tools\WizTree\WizTree64.exe'   # 替换为你自己的 WizTree64.exe
& "$skill\scripts\run_wiztree_scan.ps1" -Target 'C:' `
  -OutFile "$work\C_before.csv" -WizTreePath $wiz

python "$skill\scripts\analyze_wiztree.py" "$work\C_before.csv" `
  --summary --child-top 25 --top-files 25 --ext
```

运行 WizTree 扫描时，Windows 会弹出 UAC 提示，请点击“是”。导出过程只读取信息。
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

## 为什么 WizTree 必须以管理员身份运行

WizTree 的快速扫描会读取 NTFS 的 MFT，需要管理员权限。在促成这套 skill 的那次实测中，
非管理员全盘 C 盘扫描耗时 **140 秒**，而管理员提权后的全盘扫描只用了 **56 秒**；
非管理员扫描 AppData 则用了 74 秒。不提权时，WizTree 会退化成逐目录遍历，还可能
看不到 `WindowsApps`、`System Volume Information` 和 `$MFT` 等受保护内容。

因此 `scripts/run_wiztree_scan.ps1` 会使用 `Start-Process -Verb RunAs` 并传入
`/admin=1`。如果你拒绝 UAC，它会**停止并报错告知你**，不会偷偷改成慢速的非管理员
扫描。本仓库不附带 WizTree 二进制，也不会自动下载。

## 验证仅靠人工完成

本项目有意**不包含自动化测试套件，也不包含 CI 工作流**。递归删除和目录联接切换属于
高风险操作，因此每次修改都由维护者在可丢弃的 Windows 测试账户中按清单人工验证后再
发布。人工验证清单见 [`docs/manual-verification.zh-CN.md`](docs/manual-verification.zh-CN.md)，
涵盖 UAC 接受与拒绝、清理安全边界、迁移恢复、链接保留以及最终操作者复核。

这次真实清理的匿名完整记录见 [`docs/case-study.zh-CN.md`](docs/case-study.zh-CN.md)，用于说明设计
依据，不代表任何机器都能达到同样的节省量。

## 仓库结构

```text
windows-c-drive-cleanup/
├── SKILL.md                    Agent 入口与完整工作流
├── scripts/
│   ├── run_wiztree_scan.ps1    管理员权限 WizTree 导出
│   ├── analyze_wiztree.py      流式 CSV 分析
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

- 仅支持 Windows，未在其他操作系统上测试。
- WizTree 是独立的第三方产品。本项目与其厂商没有关联，也不分发 WizTree。最新授权条款
  请查看[官方下载页](https://www.diskanalyzer.com/download)（免费版面向个人使用，
  商业用途需要相应的许可证）。
- 分析器依赖 WizTree 导出的 CSV 列布局。如果未来 WizTree 大版本改变格式，需要人工
  检查并更新。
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

提交 Pull Request 前请先阅读 [`CONTRIBUTING.zh-CN.md`](CONTRIBUTING.zh-CN.md)。简要来说：必须保留
确认门槛和“WizTree 仅管理员”规则，使用可丢弃的测试夹具，不要附带真实扫描 CSV 或
日志，并按照[人工验证手册](docs/manual-verification.zh-CN.md)完成相关检查。

如果发现可绕过安全限制、导致误删或提权问题，请按 [`SECURITY.zh-CN.md`](SECURITY.zh-CN.md) 私下
报告。不要在公开 issue 中粘贴真实路径或报告。

## 许可证

本项目以 [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) 许可证源代码公开，SPDX
标识符为 `LicenseRef-MITNC-1.0`。版权 © 2025-2026 OpenAgents, Inc.

这不是标准 MIT 许可证；完整条款（包括对特定排除方的限制）见 [LICENSE](LICENSE)。

WizTree 是其各自所有者的商标/产品，不包含在本仓库中。使用本 skill 进行的任何删除或
迁移风险自负；请对重要数据保留备份。

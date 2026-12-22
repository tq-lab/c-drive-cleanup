# 人工验证

**简体中文** | [English](manual-verification.md)

本项目有意**不设置自动化测试套件，也不设置 CI 工作流**。脚本可能递归删除文件并切换
目录联接，因此维护者在发布前，必须在可丢弃的 Windows 测试账户或虚拟机中人工检查改动。
绝不要把真实用户配置目录、真实缓存目录、真实聊天或文档文件当作测试夹具。

请把日期、Windows 版本、PowerShell 版本和 Python 版本与验证结果一起记录。
只有下面相关检查全部人工通过，版本才算可以发布。

## 1. 包与文档检查

- [ ] `SKILL.md` 以 YAML frontmatter 开头，包含 `name: windows-c-drive-cleanup` 和
      有意义的 `description`。
- [ ] `SKILL.md` 与 `README.md` 中的每个相对链接都指向真实存在的文件。
- [ ] 仓库中不包含真实 `*.csv` 扫描结果、清理日志、用户名/邮箱、机器特定路径、密钥或
      复制的厂商文档。唯一第三方运行时依赖是 `requirements.txt` 中固定的
      `treemap-cli` wheel，仓库本身不提交该 wheel。
- [ ] 发布不要求 `tests/` 或 CI 工作流。不要擅自添加；验证依靠这份人工手册。
- [ ] `CHANGELOG.md`、版本引用和 `LICENSE` 均存在且一致。
- [ ] 两个使用卸载盘的示例都说明盘符只是示例，C 盘路径必须替换为真实用户路径。
- [ ] README 仍写明主要限制：仅 Windows/本地 NTFS、扫描器必须通过管理员 UAC、破坏性
      操作必须得到确认、需要固定版本的第三方 `treemap-cli` 依赖，并说明硬链接和目录
      索引块在分配空间中的口径。

## 2. 扫描器提权检查

使用可丢弃的 Windows 虚拟机或可丢弃的 NTFS 数据卷，并能接受或拒绝 UAC。不要把真实用户
配置目录或真实文件当作扫描夹具。

- [ ] 用启动脚本将使用的同一个解释器安装依赖：
      `python -m pip install -r <repo>\requirements.txt`；确认安装的是
      `treemap-cli==0.1.0`，且不需要 Rust 编译器。
- [ ] 在 PowerShell 中运行 `run_ntfs_scan.ps1 -Drive C: -OutFile <new.csv> -DryRun`。
      它应打印 `WOULD RUN AS ADMIN` 和 Python 扫描命令；不会启动扫描。
- [ ] 在可丢弃的 NTFS 卷上运行启动脚本（例如虚拟机的 `-Drive D:`）。告知用户会出现
      UAC 提示，点击**是**，然后确认：退出码为 0；指定路径存在非空 CSV、
      `.summary.json` 和 `.log`；打印的 Library 为 `treemap-cli 0.1.0`、ScanMethod 为
      `mft`、ScanErrors 为 0，Files/Folders/AllocatedBytes 合理。
- [ ] 对已存在的输出路径再运行一次：启动脚本应拒绝覆盖。
- [ ] 拒绝 UAC（点击“否”）。启动脚本必须报错停止；检查控制台，确认没有启动非管理员
      扫描，也没有生成输出文件。
- [ ] 在新的非管理员 PowerShell 中运行 `python treemap_scan.py --drive D:
      --csv <new.csv> --log <new.log>`。确认它输出需要管理员权限的提示，退出码为 3，
      且不生成 CSV。
- [ ] 使用无法导入 `treemap-cli` 的测试解释器时，确认 `treemap_scan.py` 以退出码 4
      失败并明确提示执行 `pip install -r ...requirements.txt`。
- [ ] 确认扫描后源卷中的夹具文件与扫描前完全一致。

## 3. CSV 分析器抽查

- [ ] `--summary` 显示根路径、逻辑/分配空间总量，以及按分配空间排序的直接子目录。
      用资源管理器或 PowerShell 核对两个夹具目录的大小；注意资源管理器显示逻辑大小，
      而排名使用分配空间。
- [ ] CSV 表头为 `File Name,Size,Allocated,Modified,Attributes,Files,Folders`。
      treemap-cli 的 CSV 没有容量列，因此另用 `Get-PSDrive` 读取可用空间。
- [ ] 对某个目录运行 `--children`，只显示直接子项；当 `--child-top` 较小时，应出现
      有隐藏条目的提示。
- [ ] `--prefix` 配合 `--top-files` 只列出该目录下面的文件。
- [ ] `--ext` 显示 `Allocated` 列，以及“硬链接副本分配为零”的说明。带已知硬链接的
      夹具会显示为多行，但只计一次分配；重复行的逻辑大小和分配均为零。
- [ ] 目录联接不会被当成真实子目录遍历：联接目标只在实际 MFT 父路径下计一次，不会通过
      链接路径重复计算。
- [ ] 如果夹具包含跨 `$ATTRIBUTE_LIST` 扩展记录的数据（例如很大且高度碎片化的文件），
      汇总的分配空间仍包括所有区间；多 GB 文件可以只出现一次并带完整总量。
- [ ] 目录的 `Allocated` 合计包含目录索引块，因此索引项很多的目录可能略大于其文件行
      的合计。

## 4. 清理脚本检查

在非 C 盘准备一个可丢弃的测试夹具，例如
`D:\disk-cleanup-fixture\approved\cache\sub\a.txt`，再加一个单独的散文件。
创建一份清单，把这些确切的目录/文件同时列进 `allowed_roots` 和 `items`。

- [ ] **Dry-run：** 只传 `--manifest`、不加 `--execute`。脚本列出目标，日志中记录
      `would-delete`，退出码 0，且两个夹具项都仍存在。
- [ ] **未确认：** 把 `approval.confirmed` 设为 `false` 后运行 `--execute`。必须拒绝并
      返回退出码 2，不删除任何内容。
- [ ] **拒绝非法清单：** 依次尝试把 `C:\Users\<you>\AppData\Local` 设为允许根、使用
      通配符路径、列出允许根之外的目标，以及同时列出父子重叠目标。每种情况都必须在删除前
      被拒绝。
- [ ] **重解析点防护：** 在夹具中创建目录联接并把它列为清理项。带 `--execute` 运行时，
      脚本报告 `refused-reparse`；目录联接及其目标都仍然存在。
- [ ] **实际删除：** 把 `confirmed` 设为 `true` 并运行 `--execute`。两个夹具项被删除，
      退出码 0，JSON 日志记录 `deleted`，并包含数量与前后可用空间。
- [ ] **已不存在重试：** 对同一清单再次运行 `--execute`。目标显示 `already-absent`，
      退出码 0，输出不得声称发生了第二次删除。
- [ ] **被锁定文件：** 创建一个夹具文件，在另一个 PowerShell 中用拒绝删除的句柄打开它
      （例如 `[IO.File]::Open($p,'Open','Read','None')`），保持句柄打开，然后对批准的
      清单执行清理。该项应为 `partial`，被锁文件保留，脚本不结束占用进程，日志记录错误。
      关闭句柄后重跑，确认剩余文件被删除。
- [ ] **可用空间：** 手动对比清理前后 `Get-PSDrive C`。在很小的夹具或忙碌的磁盘上，
      不要期待可用空间差值等于逻辑字节数。

测试结束后要安全地删除夹具：先用 `rmdir <junction>`（不加 `/s`）移除目录联接，再删除
其余普通夹具目录。

## 5. 迁移脚本检查

在可丢弃的测试区域（同一或其他磁盘）创建：

```text
source\
  a.txt
  sub\b.txt
  sub2\sample.bin          （约 2 MB，用于触发 SHA-256 抽样）
  link-a.txt               指向 a.txt 的相对文件符号链接
  junc-sub2\               指向 source\sub2 的目录联接
```

请在能创建符号链接和目录联接的环境中运行。在 Windows 上，这可能需要开发者账户、
提权后的测试 shell，或 DSH 的 full-access 工具。不要使用会悄悄收回该权限的沙箱。

- [ ] **Dry-run：** 运行 `migrate_tree.py --source ... --target ...`（不加 `--execute`）。
      它只扫描源目录，打印文件与链接数量，不创建目标，退出码 0。
- [ ] **执行：** 加上 `--execute` 再运行。确认它依次报告：复制 → 重建链接 → 验证通过 →
      备份 → 目录联接生效 → 删除旧副本，退出码 0。
- [ ] **通过原路径读取：** 源路径现在是一个目录联接（`Get-Item -Force` 显示
      `LinkType: Junction`，目标为迁移到的目录）。打开 `source\a.txt`、
      `source\link-a.txt` 和 `source\junc-sub2\sample.bin` 都成功。相对符号链接仍指向
      `a.txt`；内部的目录联接目标已被重映射。
- [ ] **目标内容：** 文件数、目录数、链接数和字节数均与迁移前相同；没有残留
      `.__migrating_backup_*` 目录。
- [ ] **恢复：** 手动把夹具复制到一个全新目标（或在 Robocopy 后人为中断），再次运行
      `--execute`。它应提示目标已存在并继续，校验后成功切换，且不会重复复制整个源目录。
- [ ] **拒绝不可恢复的目标：** 往目标副本中加入一个无关的额外文件。执行时应报告校验
      不一致，并保持源目录不变。
- [ ] **源目录被锁：** 如果能模拟某个进程占用源目录，确认 `SOURCE_LOCKED` 会保留两份
      副本，且原目录仍可使用。正常关闭占用进程后重跑，脚本应继续完成。
- [ ] **悬空链接：** 如果方便，创建一个目标不存在的目录联接。脚本应把它记录为已损坏并
      省略；计数只应排除这个链接，其余所有真实数据必须仍通过校验。
- [ ] **清理夹具：** 先用 `rmdir` 移除源路径上的目录联接，再删除目标与日志。绝不要对
      目录联接本身做递归删除。

## 6. WSL 检查（仅修改 WSL 指南时需要）

- [ ] 在一台有可丢弃 WSL 发行版的机器上，`wsl --list --verbose` 能显示其状态。
      移动前先停止该发行版。
- [ ] `wsl --manage <Distro> --move <空目录或新目录>` 成功；`--list --verbose` 和注册表
      中的 BasePath 都反映新位置。
- [ ] `wsl -d <Distro> -- echo WSL_OK_FROM_MOVE` 退出码 0。如果它之前是停止状态，随后
      运行 `wsl --terminate <Distro>`。
- [ ] 原来的 C 盘 `ext4.vhdx` 不再存在；没有任何内容是通过目录联接移动的。

## 7. 操作者清理后的检查（用于最终报告）

- [ ] 阅读清理日志，区分完整删除、部分删除/被占用和原本已不存在。同时写明实测逻辑字节数
      与可用空间变化，并注明它们的不同时间点和含义。
- [ ] 用 `Get-Item <path> -Force | Select LinkType,Target` 检查每个新建的目录联接，
      并通过原路径实际读取一个真实文件。
- [ ] 与用户一起重新打开受影响的软件，确认能启动。JetBrains IDE 可能需要一段时间重建
      索引；缓存可能会重新下载。
- [ ] 如果条件允许，用同一启动脚本再做一次管理员提权的最终扫描（`C_after.csv`），以相同
      口径比较前后。
- [ ] 说明哪些内容**没有**改动，以及哪些项目还需要单独批准（还原点、Windows 组件清理、
      卸载软件、应用内存储清理）。
- [ ] 提醒用户：只要目录联接还指向卸载根目录，就不要删除或重命名它。
- [ ] 把清单、JSON 日志和原始报告保存在 C 盘之外，也不要放进仓库。

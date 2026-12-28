# 2026-12-27 · Arke（Rust + GPUI Windows 文件资源管理器）评测报告

- **最终评级**：🟡[B]（终审定级：**B 级 / 改造与受控便携试用**，暂不替代系统默认资源管理器）
- **分类 / Slug**：`ops` / `arke-rust-explorer`
- **Orca 分支**：`<your-handle>/lab/2026-12-27-ops-arke-rust-explorer`
- **执行节点**：`pc2`（local-windows-node）
- **原始来源**：抖音图文截图（作者：<author-omitted>，12月14日） · 无直链 URL
- **生材料目录**：`01_raw/`（大媒体 云盘指针：无，原图 265.8 KB 已留存本地）

---

## 1. 一句话结论与决策建议

> **Arke（`Koimsurai/Arke`）是真实且工程水准极高的开源 Rust + GPUI Windows 文件管理器**（local-node 实测无头枚举+排序 100,000 项仅 **`60.9 ms` / `37.1 MB` 内存**，比 `.NET` 快 2.5×、比 `ripgrep` 快 12×、比 `PowerShell` 快 50×），但**抖音原帖存在“错认作者”和“脱离前置条件的极端跑分”两处误导**，且项目仅诞生 7 周（pre-1.0、`v0.15.1`、`NotSigned` 未代码签名、open issues `819`），仍存在锁定文件永久删除 AppHang 等真实稳定性问题。

- **为什么给 B 级**：
  1. **硬实力突出**：异步架构、极速列表/排序、整文件夹秒进回收站（同盘直接 `rename` 进 `$Recycle.Bin` + 写 `$I` v2 记录）、零遥测、SLSA 构建来源证明（`gh attestation verify` 通过）、原生 `portable` 隔离模式、内置 66 命令 JSON `--api`。
  2. **命中 local-node 真实空白**：local-node 目前**未安装** `Everything` / `Listary` / `Files` / `Directory Opus` / `Yazi` / `fd`，仅靠原生 `explorer.exe` + `PowerToys 0.97.0` + `QuickLook` + `rg.exe`。
  3. **存在可修复/待上游收敛短板（不给 A 级）**：EXE 未做 Authenticode 代码签名（触发 SmartScreen 及 Bitdefender `#2907` 误报）；未装管理员权限 `ArkeIndex` 服务时整盘索引 >120s；存在 `#3011`（永久删除占用文件卡死至 AppHang）、`#2795`（大批量复制静默挂起）、`#3042`（中文右键菜单乱码）等未关闭 issue。
- **推荐下一步**：按 [REFACTOR_NOTES.md](REFACTOR_NOTES.md) 执行 **P1 零污染便携部署**（放 `<TOOLS_DIR>/Arke\` 并加空 `portable` 文件 + `data\` 目录，不接管 `Win+E`/注册表、不装 `ArkeIndex` 系统服务）；CLI / Agent 无头检索场景补装 `fd` / `Everything 1.5a`；等待代码签名与 `#3011` 修复后再评估是否替代默认资源管理器。

---

## 2. 来源解析与原始诉求

- **原帖核心卖点**：
  1. “`arke`，继 `agus` 后又一力作，自称永不卡死的 Windows 文件资源管理器”；
  2. 对比图声称：
     - 从零构建 400 万文件整盘索引：约 10 秒、约 130 MB 内存（vs Everything 1.4.1：21 秒、约 400 MB）；
     - C 盘查找文件：输入即显示（vs 文件 4.3：26 秒；资源管理器：30 秒无结果）；
     - 打开 100,000 文件文件夹：约 0.7 秒、128 MB（vs File Pilot 0.8.5：1.0–1.4 秒、563 MB；资源管理器：2–3 秒）；
     - 20,000 文件（2.48 GB）进回收站：0.2 秒（vs 资源管理器：47.3 秒）；
     - 0 遥测、账户或广告，免费且开源。
- **真伪核查结果（逐条核验）**：
  1. ❌ **作者归属张冠李戴**：`Arke`（`Koimsurai/Arke`，作者 `Koimsurai`，台北，2026-11-08 建仓，28,028 Stars，`AGPL-3.0`）与 `Argus`（`Ray-lea/Argus`，作者 `Ray-lea`，2026-10-12 建仓，38,868 Stars，`AGPL-3.0`，原帖还拼错为 `agus`）是**两个完全不同的作者**，贡献者 Top 10 交集为空，Arke README/docs 中也只字未提 Argus / Ray-lea。共同点仅在于二者都是 2026 年底爆火的 Rust + GPUI（Kit）开源 Windows 系统工具。
  2. ⚠️ **极端跑分有“企业杀软放大效应”**：Arke 官方 `docs/benchmarks.md` 明确坦白——主表（及截图引用的老版本对比表）是在**开启企业级实时杀毒软件**（逐个拦截扫描文件）的机器上测得，而在**仅微软 Defender 的普通电脑**上差距大幅缩小：
     - 整文件夹（20,034 文件）进回收站：`0.1 s` vs 资源管理器 `1.5 s`（15×，远非截图的 236×）；
     - **Ctrl+A 逐个选中 20,000 个文件**进回收站：`26.7 s` vs `43.6 s`（仅约 1.6×，因 `fast_recycle.rs` 仅对整个目录做同盘原子重命名加速）；
     - 解压 ZIP（10,293 文件）：`20.8 s` vs `27.7 s`（约 1.3×）；
     - 当前 `v0.15.1` README 已撤下截图中的“400 万文件 10 秒索引 vs Everything 1.4.1”，改为“ReFS 130 万项 10.2s vs Everything 1.4.1 118s”（注：Everything 1.4.1 本身不像 1.5a 那样原生支持高效 ReFS 索引）。
  3. ⚠️ **“10 秒整盘索引”需要额外管理员服务**：源码 `crates/indexd/src/usn.rs` 与 `install.rs` 证实，读取 NTFS MFT / USN Journal 必须安装管理员权限 Windows 服务 **`ArkeIndex`**。在默认**非管理员便携模式**下，local-node 实测 `arke-0.15.1.exe --bench index` 运行 **> 120 秒** 仍未完成初次索引。
  4. ⚠️ **“永不卡死”属营销夸张**：实测架构确实做了大量 off-UI-thread 隔离（包括独立 `--shell-host` 进程隔离第三方右键菜单扩展），但 GitHub open issues 中仍有真实卡死报告（`#3011` 永久删除含锁定文件目录导致 UI 卡死直至 Windows AppHang 强杀；`#2795` 大批量复制粘贴静默挂起；`#1032` 60K+ `node_modules` 永久删除慢）。
  5. ✅ **“0 遥测/账户/广告 + 免费开源”属实**：源码全文审计无 Sentry/PostHog/analytics；仅约每小时请求 GitHub 检查更新（可关闭）及用户主动打开的网络位置；协议为 `AGPL-3.0-only`。
  6. 🚨 **重大安全提醒（假站挂马）**：官方 `SECURITY.md` 与 README 警告，`arke-explorer.com` 和 `github.com/arke-file-explorer` 等仿冒站**分发恶意软件**！官方唯一发布渠道为 `Koimsurai/Arke` GitHub Releases、官方 Scoop bucket 与 SourceForge 镜像。
- **关联工具 `Argus` 顺带核查**：
  - 仓库：`https://github.com/Ray-lea/Argus`（`v0.9.2`，`2026-12-21` 发布）
  - 数据：`38,868` Stars / `1,262` Forks / `242` open issues（`207` issues + `35` PRs）/ `AGPL-3.0` / Rust + GPUI Kit
  - 定位：现代 Windows 任务管理器（30 天历史资源曲线、文件占用锁拖拽检测、网络端口、CPU 温度/功耗、硬盘 SMART），与 Arke 并非同一作者，如后续需替换任务管理器建议另立评测项。
- **已归档生材料清单**：
  - `01_raw/images/screenshot_01.jpg`（265.8 KB，SHA-256: `6b0f7fb7b3f0af86526011fedf2ae5306b1eed548978e1fbbbc426ee4fccd5a0`）
  - `01_raw/manifest.json`、`01_raw/source_summary.md`

---

## 3. 同类 1+2 拔尖竞品横评

> 注：`Everything 1.4/1.5a`（Voidtools，闭源免费）与 `File Pilot`（闭源商业/Beta 免费）无公开仓库供浅克隆审计，故 1+2 开源横评选取同赛道最具代表性的 **`files-community/Files`**（现代 GUI 标杆）与 **`sxyazi/yazi`**（Rust 极速终端/键盘流标杆）；`Everything` / `File Pilot` 对比详见第 2 节。

| 维度 | 目标项目：Arke | 竞品 1：Files | 竞品 2：Yazi |
| :--- | :--- | :--- | :--- |
| **仓库 / 链接** | [Koimsurai/Arke](https://github.com/Koimsurai/Arke) | [files-community/Files](https://github.com/files-community/Files) | [sxyazi/yazi](https://github.com/sxyazi/yazi) |
| **活跃度 / Stars** | `28,028`★ / `1,110` Forks / `v0.15.1` (2026-12-26) / open issues `819` / 建仓 2026-11-08 | `47,555`★ / `3,106` Forks / `v4.4` (2026-12-06) / open issues `426` / 建仓 2019-01-04 | `44,333`★ / `1,096` Forks / `v26.9.1` (2026-09-01) / open issues `52` / 建仓 2023-07-08 |
| **技术栈 / 许可** | Rust + GPUI（GPU 渲染）/ `AGPL-3.0` | C# + .NET 10 + WinUI 3 / `MIT` | Rust + Tokio 异步 I/O（TUI）/ `MIT` |
| **社区真实口碑** | 爆红速度快、原声速感极佳、UI 像 Arc/Files；但 pre-1.0 bug 多、无代码签名（SmartScreen/Bitdefender 误报）、假站多 | 颜值最高、功能最成熟、Win11 融为一体；但社区长期吐槽大目录偏慢、内存占用偏高 | 终端文件管理器公认最强，极快且开箱即用；Windows 下需配 Nerd Font、`file.exe` 和 `cwd` 包装脚本 |
| **最佳用法** | Windows GUI 日常浏览、大目录秒开、双栏对比、离线 NAS/网盘防卡死、`--api` 脚本联动 | 注重 Windows 11 视觉一致性与成熟 Shell 集成、不介意稍高开销的普通桌面用户 | 开发者/SSH/Terminal/Agent 键盘流高频文件操作、批量预览与跨平台复用 |
| **上手 / 维护成本** | **极低**（单 EXE 64.66 MB + `portable` 文件即用）；待代码签名与 1.0 稳定 | **低**（Store/安装包），但依赖 .NET/WinUI 运行时，定制受限 | **中**（需配终端字体与 PowerShell wrapper），但稳定度极高 |
| **实测结论** | **速度与架构代差明显，工程纪律优秀**，但仍需受控便携观察，暂不接管默认资源管理器 | 成熟稳重但性能和内存架构不如 Rust 原生方案 | 与 Arke 互补而非替代（无头/键盘流极佳，GUI 拖拽/看图不如 Arke） |

**横评胜出者**：**GUI 极速文件管理维度 Arke 胜出**（尤其大目录与非阻塞架构）；**成熟度/免踩坑维度 Files 占优**；**开发者终端/CLI 维度 Yazi 胜出**。对 local-node 而言最优组合是：**便携版 Arke（GUI） + 现有 `rg.exe`（补装 `fd` / `Everything 1.5a` 供无头 Agent 检索）**。

---

## 4. local / remote 现有项目实时匹配

- **扫描状态**：local=`online` (example inventory)
- **local-node 本地只读栈盘点**：
  - 已装工具：`explorer.exe`（常驻约 152 MB）、`PowerToys (Preview) 0.97.0`、`QuickLook`（`<TOOLS_DIR>/QuickLook`）、`PicView`（`<TOOLS_DIR>/PicView`）、`7zip`、`ripgrep 15.2.0`（`rg.exe`）、`cargo`/`rustc`、`winget`、`choco`。
  - **缺失空白**：**无** `Everything`、`es`、`Listary`、`Files`、`Directory Opus`、`Total Commander`、`Yazi`、`fd`、`fzf`、`scoop`。
  - 磁盘体量：`C:` 99.9 GB 已用 / 49.2 GB 可用；`D:` 284.5 GB 已用 / 115.9 GB 可用；`E:` 119.3 GB 已用 / 283.9 GB 可用；`G:` Google Drive 只读挂载（153 GB 已用）。
- **高度匹配现有项目**：
  - `web-content-engine`（`<WORKSPACE>/web-content-engine`，20,051 项）& `static-preview-site`（`<WORKSPACE>/static-preview-site`，15,622 项）：大数量静态资源/博客素材/图片预览与双栏比对（Arke 自带 `Photos view`、`Quick Look`、`compare_folders`）。
  - `<CLOUD_MOUNT>/projects/*`（云盘挂载）：Arke 非阻塞架构可避免慢速/网络波动导致资源管理器整体假死。
  - `<TOOLS_DIR>` 工具集合（`QuickLook` / `PicView` / `rclone-bridge`）：Arke 便携版可直接并列落入 `<TOOLS_DIR>/Arke\`。
- **是否值得新开独立工具 / Skill**：**暂不单开 Skill**；作为便携 GUI 工具接入 `<TOOLS_DIR>/Arke\` 即可。后续如需桌面联动脚本，可利用其 `--api`（66 条 JSON 命令）写几十行 PowerShell helper，无需独立仓库。

---

## 5. 可闭环 MVP 实测记录

- **测试模式**：沙箱 + 官方便携二进制完整性/来源校验 + 真实无头性能基准（零注册表/系统污染）
- **复现命令与目录**：`03_mvp/arke/`（含空 `portable` 标记文件与 `data/`）、`03_mvp/bench_list_out.txt`、`03_mvp/arke_commands.json`
- **二进制安全与来源校验**：
  - 官方下载（`aria2c` 16 线程，6.99s）：`arke-0.15.1.exe`（`67,799,552` bytes / `64.66 MB`）
  - SHA-256 核对：`abe23d5d836e31b0ac812c280d40ada60827bd49b9b0e19e9eea515c04f5513d`（与官方 `.sha256` **完全一致**）
  - `gh attestation verify arke-0.15.1.exe -R Koimsurai/Arke --format json`：**EXIT 0 验证通过**（SLSA Provenance v1，Workflow `release.yml@refs/tags/v0.15.1`，Commit `cbfdc017cd677908ac17f17ef2affb103f664a15`，Rekor 时间戳 `2026-12-26T16:34:08+08:00`）
  - Authenticode 签名：`NotSigned`（未做 Windows 代码签名，印证 SmartScreen/杀软误报风险）
  - PE 头：`0x8664`（x64）、`0x020B`（PE32+）、Subsystem `2`（GUI）
- **可观测运行证据**：
  ```text
  # 1) 便携模式 --api CLI（未启动 GUI，未污染 %APPDATA% / %LOCALAPPDATA%）
  {"v":1,"cmd":"state"}    -> {"v":1,"windows":[]}  (exit 0)
  {"v":1,"cmd":"commands"} -> 66 commands (2592 bytes JSON, incl. toggle_split, compare_folders, open_terminal, ...)
  LOCALAPPDATA\Arke exists: False | APPDATA\Arke exists: False

  # 2) local-node 100,000 项平面目录无头枚举+排序实测对比（同一临时目录 bench_files\arke_100k，测后已删除）
  == arke bench list 0.15.1
  items: 100000
  list_enumerate_ms: 31.2
  list_sort_ms: 29.7
  list_total_ms: 60.9
  peak_working_set_bytes: 38899712  (37.1 MB)
  service_enumerate_ms: 28.8
  service_sort_ms: 31.4
  service_total_ms: 60.3
  service_free_ms: 9.7

  100k flat (.NET GetFileSystemEntries + OrdinalIgnoreCase Sort): 151.6 ms  (count=100000)
  100k flat (ripgrep 15.2.0 --files --max-depth 1, 未排序且跳过目录): 727.9 ms  (files=90000)
  100k flat (PowerShell Get-ChildItem + Sort-Object Name):       3,045.9 ms (count=100000)

  # 3) local-node 10,000 文件（50 子目录）基线参考（测后已删除）
  Create: 4,295 ms | List (.NET): 63 ms | List (rg): 54 ms | List (PS): 173 ms
  Find 1 file (.NET): 4 ms | Find 1 file (rg): 17 ms
  Copy (robocopy /MT:16): 889 ms | Same-volume dir rename: 8.72 ms | Permanent Delete (.NET): 799 ms

  # 4) local-node 非管理员 --bench index（无 ArkeIndex 服务，扫 C+D+E ~504 GB）
  运行 > 120s 仍未完成：CPU 累计 10.09s，WS 28.7 MB，PM 57.9 MB，临时索引目录 0 MB
  （已强制终止并清理 %TEMP%\arke-bench-index-*，零残留）
  ```
- **源码安全审计要点**：
  - `crates/platform/src/windows/fast_recycle.rs`：严格校验本地固定 NTFS 盘、用户专属 `$Recycle.Bin\<SID>` 所有权、非符号链接、非 OneDrive/Cloud Files 占位符、无组策略限制后才走直写 `$I` v2 记录 + 原子重命名；其余回落 `IFileOperation`。
  - `crates/indexd/src/usn.rs`：只读访问 NTFS V2 / ReFS V3 USN Journal，不改写盘上日志，需管理员服务 `ArkeIndex`（默认绝不自动提权）。
  - `Cargo.toml`：启用 `unsafe_op_in_unsafe_fn = "deny"`、`multiple_unsafe_ops_per_block = "deny"`、`undocumented_unsafe_blocks = "deny"`、`print_stdout = "deny"` 等严格 lint，代码品质远超一般病毒式爆款仓库。
- **实测亮点与坑点**：
  - **亮点**：10 万项无头枚举+排序 **60.9 ms / 37.1 MB**，比 PowerShell 快 50 倍、比 .NET 快 2.5 倍；SLSA 构建来源完备；`portable` 隔离干净利落。
  - **坑点**：
    1. GUI Subsystem=2 导致 PowerShell 管道直接捕获 `--api` stdout 时需经 `cmd.exe` 重定向；
    2. `arke.exe --api search` 依赖运行中的 GUI 进程（离线返回 `unavailable`），不适合无头 Agent 直接当 CLI 搜索器用；
    3. 非管理员模式下整盘初次索引 > 120s，必须明确预期——若不装管理员服务，全盘检索并不“10 秒即用”。

---

## 6. 🔧 本次可消除阻塞 / 后续优化提醒

- **无 `Authenticode` 代码签名**：等待上游 SignPath.io 签名正式落地后，再解除“禁止替代默认资源管理器”限制（否则 SmartScreen 与杀软如 Bitdefender `#2907` 会反复弹窗拦截）。
- **local-node 缺失轻量 CLI 文件检索工具**：建议顺手用 `winget` 补装 `fd`（`sharkdp.fd`）或 `Everything 1.5a + es.exe`，填补 Agent 无头全盘快速找文件的空白（不要指望 Arke `--api search` 脱离 GUI 运行）。
- **本次未做 GUI 目视截图与拖拽测试**：因严格遵守“不启动永久后台/不接管桌面/无头隔离”边界，若后续进入 `<TOOLS_DIR>/Arke\` 便携试用，建议人工实测一次 **中文右键菜单（`#3042`）、PDF/视频 Quick Look、双栏比对、以及 `<CLOUD_MOUNT>\` 目录打开流畅度**。

---

## 7. 善后状态与一键操作

- **当前目录瘦身状态**：
  - 临时压测目录 `03_mvp/bench_files/`（110,000+ 合成文件）与 `%TEMP%\arke-bench-index-*` **已全部清空**，残留 `arke` 进程数为 `0`。
  - `%APPDATA%\Arke` 与 `%LOCALAPPDATA%\Arke` 均为 `False`（零系统污染）。
  - B 级保留 Worktree：`02_candidates/`（`Arke`、`Files`、`yazi` 浅克隆）及 `03_mvp/arke/arke-0.15.1.exe`（64.66 MB 官方已校验便携版）留在隔离分支内待审阅。
- **如需彻底删除本测试 Worktree**：
  ```powershell
  orca worktree rm --worktree branch:<your-handle>/lab/2026-12-27-ops-arke-rust-explorer --delete-branch --json
  ```

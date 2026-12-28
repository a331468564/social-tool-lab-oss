# Arke（Rust + GPUI Windows 文件资源管理器）改造与受控接入清单（REFACTOR_NOTES）

- **目标项目**：`Koimsurai/Arke`（实测版本 `v0.15.1`，`AGPL-3.0`，Rust + GPUI）
- **评级定位**：`🟡 B 级（改造 / 受控便携试用，暂不替代系统默认资源管理器）`
- **为什么不是立用替代默认资源管理器（A 级）**：
  - 发布仅约 7 周（建仓 `2026-11-08`），处于 pre-1.0 快速迭代期（open issues `819`）；
  - 官方 EXE 尚未完成 Windows Authenticode 代码签名（`Status: NotSigned`），会触发 SmartScreen 与部分杀软误报（如 Bitdefender `#2907`）；
  - 仍存在真实未关闭稳定性缺陷：`#3011`（永久删除含被占用文件的目录时界面卡死直至 AppHang）、`#2795`（大批量复制粘贴偶发静默卡住）、`#3042`（中文右键菜单乱码）、`#2592`（2026 年底 Windows 新版 `Win+E` 首次接管异常）。

---

## P0（阻塞替代默认资源管理器，需等待上游修复或自建签名）

1. **Authenticode 代码签名落地**
   - 现状：README 已声明接入 SignPath.io 开源签名政策，但 `v0.15.1` 实际仍是 `NotSigned`。
   - 门槛：等官方正式发布签名版（或本地自检 `gh attestation verify` + `.sha256` 校验后再使用），避免 SmartScreen / 杀软拦截（`#2907`）。
2. **文件占用/大批量操作稳定性验证**
   - 重点关注上游 `#3011`（锁定文件永久删除 AppHang）、`#1032`（60K+ `node_modules` 永久删除耗时）、`#2795`（大批量复制静默挂起）是否关闭。
   - 未关闭前：**严禁**开启“用 Arke 打开文件夹”接管 `Folder` 注册表/COM 或替代 `Win+E`；**严禁**对活跃仓库/重要目录用 Arke 做大批量删除。

---

## P1（立即可做的 local/remote 受控便携接入，半小时内落地）

1. **零污染便携部署（双机一致）**
   - 仅从官方渠道 `https://github.com/Koimsurai/Arke/releases` 下载（严禁访问已知挂马假站 `arke-explorer.com` 与 `github.com/arke-file-explorer`）。
   - 部署路径建议：`<TOOLS_DIR>/Arke\arke.exe`（与现有 `<TOOLS_DIR>/QuickLook`、`<TOOLS_DIR>/PicView` 并列）。
   - 在 `arke.exe` 同目录放置空文件 `portable` 与空目录 `data\`，实测可 100% 隔离配置与索引，**不写注册表、不碰 `%APPDATA%`/`%LOCALAPPDATA%`、不装 `ArkeIndex` 系统服务**。
   - 下载校验命令（PowerShell）：
     ```powershell
     Get-FileHash .\arke.exe -Algorithm SHA256
     gh attestation verify .\arke.exe -R Koimsurai/Arke
     ```
2. **与现有 AI Agent / CLI 栈互补（填补 local-node 空白）**
   - local-node 目前未安装 `Everything` / `Listary` / `Files` / `Yazi` / `fd`，仅靠原生 `explorer.exe` + `PowerToys 0.97.0` + `QuickLook` + `rg.exe`。
   - **GUI 日常浏览/分栏对比/大目录查看**：用便携版 Arke（实测 10 万项枚举+排序 `60.9 ms`、`37.1 MB` 内存，且挂载 `<CLOUD_MOUNT>\` 离线/慢速盘不会卡死 UI）。
   - **CLI / Agent 无头全盘检索**：注意 `arke.exe --api search` 必须依赖运行中的 Arke GUI 进程（无进程返回 `unavailable`），因此**不能替代无头 CLI 工具**；建议在 local-node 按需补装轻量 **`fd` + `Everything 1.5a`（或 `es.exe`）** 给 Agent 脚本调用。
   - **Arke `--api` 自动化封装（可选）**：已验证 `arke.exe --api -` 返回 66 个命令 ID（`open` / `state` / `run` / `commands` / `search` / `rename_text`），可作为桌面端“从 Orca/PowerShell 一键在 Arke 分栏/新标签打开并选中目标文件”的轻量桥接脚本。

---

## P2（体验与中文/安全收尾）

1. **中文环境兼容性观察**：跟踪 `#3042`（VSCode 等第三方右键菜单中文乱码）与 `#3070`（`0.15.1` 日期格式/标签页/工作区细节）。
2. **自动更新风控**：便携试用期建议在 `设置 › 关于与更新` 关闭“后台自动更新”，改为手动核验 `.sha256` + `gh attestation verify` 后升级。
3. **关联工具 Argus（独立跟踪）**：`Ray-lea/Argus`（Rust + GPUI Kit 任务管理器，38.9k Stars，`v0.9.2`）并非 Arke 作者所写，若需替换任务管理器应另立评测项单独测试。
4. **许可证合规**：`AGPL-3.0-only` 对个人/公司内部纯使用无传染义务；若二次修改并分发或提供网络服务则需履行 AGPL 开源义务。

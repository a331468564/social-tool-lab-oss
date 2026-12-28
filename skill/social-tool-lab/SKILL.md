---
name: social-tool-lab
description: >-
  Lightweight end-to-end social media scouting & internalization pipeline supporting THREE modes
  (tool / playbook / hybrid) across single and batch multi-link/screenshot inputs:
  (1) tool mode — 1+2 competitor benchmarking & isolated MVP testing;
  (2) playbook mode — full original download, highest-quality verbatim+polished transcription
      (local GPU Qwen3-ASR-1.7B / FireRedASR2-AED, optional remote GPU worker, or <=18m native
      audio slices, zero paid cloud APIs), 5-tier claim falsification (claims_gate.py), local/remote
      project gap diagnosis & missing technical-check module detection, and verifiable micro-MVP;
  (3) hybrid mode — unified dual-track branch when content covers both methodology and tools.
  Optional integration with Orca CLI and task routers, applies 4-surface Orca A/B/C/D rating,
  archives raw materials, and auto-syncs to GitHub. Use whenever the user sends screenshots,
  social links/share texts (Xiaohongshu, Douyin, YouTube, Bilibili, Instagram, X, Reddit, GitHub),
  or videos to evaluate tools/skills OR distill technical methodologies/SEO/best practices
  ("测一下这个工具", "批量测这几个", "拆解这篇干货/做法", "帮我评测", "社媒工具内化", "social-tool-lab").
---

# Social Tool Lab（社媒工具 & 技术方法论内化流水线 · 三态单/批并行）

把手机或桌面 Agent 工作台（如 Orca）发来的**单张或多张截图、单条或多条社媒链接/分享口令、或视频**，自动分流为 **工具评测 (`tool`) / 技术方法论 (`playbook`) / 混合双轨 (`hybrid`)** 三态流程，全自动完成：隔离分支开卡、原文与最高质量语音转录、多源查证与 1+2 竞品或 5 级信源证伪、本地/远端现有项目实时差距匹配、**可观测细节 MVP 验收**、Orca 四重 `A/B/C/D` 可视化挂签，以及轻量资产自动同步至你自己的 GitHub 仓库（`<your-handle>/social-tool-lab`）。

> **主仓库路径**：通过环境变量 `SOCIAL_TOOL_LAB_ROOT` 配置（脚本默认自动定位为仓库根目录 `<LAB_ROOT>`，推荐 Git + Orca Worktree 模式）。首次安装外部工具请先让 Agent 阅读仓库根目录的 `SETUP_FOR_AGENTS.md`。

---

## 可选联动工具与生态栈（按需安装，详见 `SETUP_FOR_AGENTS.md`）

- **Orca CLI（可选，用于 Worktree 隔离与侧栏四重挂签）**：创建/管理/重命名/清理 Worktree 与对话、在目标 Git 项目开隔离实验分支、按需探测远端 `--environment <peer>`。无 Orca 时可加 `--skip-orca` 退化为纯本地文件夹/Git 分支模式。
- **多 Agent 并发与模型分层（可选）**：按规模选择单会话 / 并行 Subagent / Orchestration；推荐以**强推理模型负责拆单规划与 A/B/C/D 终审裁判**，**高性价比执行模型负责采集/竞品/证伪/MVP 执行**。
- **社媒与高精度转录栈（零付费云 API）**：`scripts/social_ingest.py`、`scripts/hq_transcribe.py`（本地 GPU `Qwen3-ASR-1.7B` / `FireRedASR2-AED` → 可选远端 GPU 节点 → 无 GPU 时 `<=18 min` MP3 切片交原生支持音频的 Agent 逐字直转）、可选 `yt-dlp`、`ffmpeg`、`agent-reach`、`ego-browser`、`aria2`、`rclone` 等。

---

## 三态模式自动分流路由表

拿到输入后，先判定每项所属模式并按需读取对应参考指南（避免全量加载无关细节）：

| 模式 | 典型内容 | 分支前缀 & 目录 | Orca 侧栏徽章 | 必读参考文档 |
| :--- | :--- | :--- | :---: | :--- |
| **`tool`**（工具/Skill） | 开源仓库、CLI、MCP、Agent Skill、软件产品 | `lab/YYYY-MM-DD-<cat>-<slug>`<br>`labs/YYYY-MM-DD_<cat>_<slug>/` | `🟢[A·工具]` | [references/workflow-and-rubric.md](./references/workflow-and-rubric.md) |
| **`playbook`**（技术/方法论） | SEO/GEO 最优做法、广告投放框架、架构规范、技术教程、行业打法 | `play/YYYY-MM-DD-<cat>-<slug>`<br>`playbooks/YYYY-MM-DD_<cat>_<slug>/` | `🟢[A·方法]` | [references/playbook-engine.md](./references/playbook-engine.md) |
| **`hybrid`**（混合双轨） | 既讲系统方法论/最佳实践，又推荐具体工具/开源项目 | `mix/YYYY-MM-DD-<cat>-<slug>`<br>`playbooks/YYYY-MM-DD_<cat>_<slug>/` | `🟢[A·混合]` | 同时读取 `playbook-engine.md` 与 `workflow-and-rubric.md` |

- **批量发多条链接/多张截图（≥2 个不同项目或混发工具+方法论）**：**必读 [references/batch-and-parallel.md](./references/batch-and-parallel.md)**（智能聚类拆单 + `scripts/batch_init.py` 批量开分支 + 按难度动态 **5~8 路并发** + GPU/浏览器单道队列与无依赖项流水线并跑 + 主控统一终审、自动打开各分支报告标签页与串行落盘推送）。
- **遇到未覆盖的新社媒平台或采集失效**：**必读 [references/social-self-evolution.md](./references/social-self-evolution.md)**（现场调研开源提取方案 → 升级 `scripts/social_ingest.py` → 实测验活 → 同步 GitHub 永久复用）。

---

## 固定 8 大分类短码 (`<cat>`)

`agent`（Agent/Skill/MCP）｜`coding`（编程/CLI/调试）｜`media`（音视频/图像/转录）｜`growth`（社媒/SEO/GEO/投放）｜`ops`（自动化/跨端/浏览器）｜`ui`（前端/设计/面板）｜`data`（爬虫/知识库/RAG）｜`misc`（效率/杂项）

---

## 标准执行 SOP（单测与批量通用骨架）

### Step 1 · 同步主干、聚类判模 & 创建隔离 Worktree
1. 同步主仓与最新项目画像（批量时仅跑 1 次共享）：
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\git_autosync.ps1 -Action pull
   python scripts\scan_projects.py
   ```
   *(若使用 macOS/Linux，直接执行 `git pull --rebase --autostash origin main` 和 `python3 scripts/scan_projects.py`。)*
2. 判定每项的 `mode`（`tool` / `playbook` / `hybrid`）、`YYYY-MM-DD`、`<cat>` 与 `<slug>`；单测或批量统一可通过 `scripts/batch_init.py --spec-file <spec.json>` 创建隔离 Worktree（**务必使用返回的真实 `actual_branch` / `worktree_selector`**，Orca 可能会自动加 `<username>/` 前缀）。

### Step 2 · 全平台原文下载与最高质量语音转录（`01_raw/`）
- **`tool` 模式**（快速档）：
  ```powershell
  $env:PYTHONUTF8 = "1"
  python scripts\social_ingest.py "<input>" --out "<lab_dir>\01_raw" --quality fast --slug "YYYY-MM-DD_<cat>_<slug>"
  ```
- **`playbook` / `hybrid` 模式（强制最高质量原文 + 双稿转录，绝不将就自动机翻字幕！）**：
  ```powershell
  $env:PYTHONUTF8 = "1"
  python scripts\social_ingest.py "<input>" --out "<lab_dir>\01_raw" --quality high --asr-engine auto --hotwords "<核心专业术语>" --slug "YYYY-MM-DD_<cat>_<slug>"
  ```
  - 若当前机器无本地 GPU ASR 环境，`hq_transcribe.py` 会自动输出 `01_raw/ag_audio_slices/slice_01.mp3...`（每片 `≤18 分钟`）与 `slices_manifest.json`；此时可逐片交由原生支持音频的 Agent 逐字转录并合并写入 `01_raw/transcript_raw.txt`（或加 `--allow-remote-worker` 派发至你配置的远端 GPU 节点）。
  - 必须保留原稿 `transcript_raw.txt` **不覆盖**（不额外复制冗余 `transcript.txt`），并在精校专业术语/标点/段落后另存 `01_raw/transcript_polished.md`；**超过 15,000 字的长稿必须按 10–15 分钟分段精校拼接**，确保字符留存率 **`>= 85%`**，严禁隐性删减压缩；任意分段转录失败必须按阻塞处理。
  - 图文/PPT/关键帧必须逐张检视，提取画面关键参数。若配置了 `SOCIAL_TOOL_LAB_OFFLOAD_SCRIPT`，`≥50 MB` 媒体自动转存云盘并留 `.gdrive-pointer.json`。

### Step 3 · 查证横评（分模式执行）
- **`tool` 模式**：核验原项目真伪/活跃度/口碑 → 选同赛道最强 1~2 个竞品浅克隆至 `02_candidates/` 做 1+2 横评。
- **`playbook` 模式**（详读 `playbook-engine.md`）：
  1. 先写盲测先验 `02_research/00_prior.md`（对应现有项目现状）；
  2. 正交拆解框架/技法/反模式/原话/承重论断/利益冲突；
  3. 逐条用 **5 级信源分层**查证并增量写入 `02_research/claims.jsonl`（判 `false` 前先钢人论证），强制跑门禁脚本：
     ```powershell
     python scripts\claims_gate.py --file "<lab_dir>\02_research\claims.jsonl"
     ```
- **`hybrid` 模式**：以上两条轨道在同一分支内并行/顺次完成。

### Step 4 · 本地 / 远端现有项目差距匹配 & 缺失检测模块识别
- 对照 `<LAB_ROOT>\PROJECTS_INVENTORY.md` 与真实匹配项目（只读查阅对应项目代码/配置/文档），明确标出：已覆盖项、有缺口/过时项、**当前项目欠缺的技术检测/能力模块（高价值空白）**、或不适用原因。

### Step 5 · 可闭环细节 MVP 实测验收（三态强制，严禁纸上谈兵）
- **`tool` 模式**：在 `03_mvp/` 沙箱 + 只读真实样本跑通闭环（高匹配 Git 仓必要时可 `orca worktree create` 开隔离实验分支，严禁动目标仓 `main`）。
- **`playbook` / `hybrid` 模式**：挑选方法论中最核心的 1~3 个可检测细节（优先针对我们现有项目欠缺的技术检测模块），在 `03_verify_mvp/` 编写并执行真实只读检测脚本/原型，在匹配项目的真实样本/线上页/配置上跑出可观测输出，作为评级硬证据！

### Step 6 · 终审定级（A/B/C/D）、分级减负与四重挂签
1. 按模式写定稿报告（`REPORT.md`，`playbook`/`hybrid` 另出可复用 `PLAYBOOK.md`；A 级必出 `ADOPTION_PLAN.md`，B 级必出 `REFACTOR_NOTES.md`，所有报告必填「🔧 本次可消除阻塞 / 后续优化提醒」；**转正时务必清掉标题行里的 `Draft`/`DRAFT` 残留字样**）。
2. 执行三态分级减负（A/B 留全量；C 清竞品源码/重依赖及 `playbook` 大音视频但**永久保留原稿+精校全文+轻脚本**；D 立即销毁第三方源码与大媒体只留一页证伪避坑简报）：
   ```powershell
   python scripts\lab_cleanup.py --lab-dir "<lab_dir>" --mode <tool|playbook|hybrid> --grade <A|B|C|D> --branch "<actual_branch>"
   ```
3. 执行 **Orca 四重可视化挂签 + 自动打开分支报告标签页 + 本地分支干净 commit**（未装 Orca 时加 `--skip-orca` 仅更新 `INDEX.md` 与 `BLOCKERS_TO_FIX.md`）：
   ```powershell
   python scripts\orca_rate.py `
     --mode <tool|playbook|hybrid> --grade <A|B|C|D> --date YYYY-MM-DD --category <cat> --slug <slug> `
     --title "<短标题>" --verdict "<一句话结论>" --source-platform "<平台>" `
     --winner "<胜出方案或核心结论>" --matched "<匹配项目>" --branch "<actual_branch>" `
     --report-rel "<labs|playbooks>/YYYY-MM-DD_<cat>_<slug>/REPORT.md" --cleanup-state "<状态>" `
     --worktree "<worktree_selector>" --commit-worktree
   ```

### Step 7 · 自动同步 GitHub 并交付极简结果卡
1. 将轻量产物（`REPORT.md`、`PLAYBOOK.md`、`ADOPTION_PLAN.md`/`REFACTOR_NOTES.md`、`01_raw/` 文本/精校稿/小图、`02_research/claims.jsonl`）同步回主仓对应目录后，在主仓执行一次：
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\git_autosync.ps1 -Action push -Message "lab(YYYY-MM-DD): [<grade>·<mode>] <cat>/<slug> - <短标题>"
   ```
2. 向用户交付极简结果卡（批量时交付一屏总览表）+ 阻塞提醒；评为 C/D 级时附一键删 Worktree 命令，绝不私自静默杀掉用户当前正在看的对话窗口。

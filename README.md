# social-tool-lab

> **Turn fleeting social media finds (tools, skills, tutorials, playbooks) into verified, tested, graded engineering assets.**
>
> **把你在社媒刷到的开源工具、Agent Skill、技术干货与方法论，自动变成经过查证、横评、实测验收并可长期复用的工程资产。**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10+-3776AB.svg)](https://www.python.org/)
[![Zero Paid Cloud ASR](https://img.shields.io/badge/ASR-Local%20Only%20%2F%20Zero%20Paid%20API-10B981.svg)](./SETUP_FOR_AGENTS.md)

[English](#english) · [简体中文](#简体中文) · [Agent Setup Guide](./SETUP_FOR_AGENTS.md) · [Examples](./examples/README.md)

---

## English

### Why `social-tool-lab`?

Most bookmarks from Xiaohongshu, Douyin, YouTube, Bilibili, X, Reddit, Instagram, or GitHub die in a "Read Later" folder — or worse, get adopted based on hype benchmarks and affiliate threads.

`social-tool-lab` is an **Agent Skill + lightweight Python/PowerShell pipeline** that automates three evaluation modes from a single screenshot, share link, batch of links, or video:

| Mode | Best For | Pipeline | Branch & Dir |
| :--- | :--- | :--- | :--- |
| **`tool`** | Open-source repos, CLIs, MCP servers, Agent Skills, apps | Ingest → Fact-check hype → **1+2 competitor benchmarking** → Match local projects → **Sandbox MVP test** → Grade (`A/B/C/D`) | `lab/YYYY-MM-DD-<cat>-<slug>`<br>`labs/.../` |
| **`playbook`** | Technical tutorials, SEO/GEO frameworks, UI/UX best practices, long videos | High-quality download → **Local verbatim + polished dual transcript** (zero paid cloud API) → Blind prior snapshot → **5-tier claim falsification (`claims_gate.py`)** → Gap analysis → **Read-only micro-MVP verification** → `PLAYBOOK.md` | `play/YYYY-MM-DD-<cat>-<slug>`<br>`playbooks/.../` |
| **`hybrid`** | Posts that teach a methodology *and* promote specific tools | Runs both tracks in a single isolated worktree branch | `mix/YYYY-MM-DD-<cat>-<slug>`<br>`playbooks/.../` |

### Key Highlights

- **Zero Paid Cloud APIs for ASR**: Prefers local GPU (`Qwen3-ASR-1.7B`, `FireRedASR2-AED`, `SenseVoiceSmall`, or `faster-whisper-large-v3`), optional remote GPU handoff, and automatically falls back to `<= 18 min` MP3 slices for audio-capable agents.
- **Deterministic Fact-Checking Gate**: `scripts/claims_gate.py` enforces `claim@1` JSONL rules — every `confirmed` / `misleading` / `false` verdict requires source URLs, load-bearing claims cannot rely solely on Tier 4/5 sources, and `false` requires a `steelman` + refutation evidence.
- **No Paper-Only Grades**: Every `A` or `B` rating requires fresh, observable verification evidence (`03_mvp/` or `03_verify_mvp/`).
- **Safe Grade-Based Cleanup**: `scripts/lab_cleanup.py` keeps full workspaces for `A/B`, strips heavy dependencies/competitor source/raw video for `C` (preserving transcripts & concise reports), and wipes third-party code for `D` (leaving a one-page post-mortem).
- **Optional Orca + Multi-Machine Ready**: Integrates cleanly with [Orca](https://github.com/stablyai/orca) worktrees and four-surface `A/B/C/D` visual rating, or runs standalone with `--skip-orca`.
- **Portable Configuration**: Zero hardcoded personal paths — configure optional GPU venvs, cloud offload, proxies, and scan directories via environment variables (`config.example.env`).

### Quick Start

```bash
# 1. Clone into your workspace
git clone https://github.com/a331468564/social-tool-lab-oss.git social-tool-lab
cd social-tool-lab

# 2. Check available backends (works with Python 3.10+ stdlib out of the box)
python scripts/social_ingest.py --doctor

# 3. Install the Agent Skill (copy or symlink/junction)
#    e.g., ~/.agents/skills/social-tool-lab -> <repo>/skill/social-tool-lab

# 4. Run the deterministic claims gate on the bundled example
python scripts/claims_gate.py \
  --file examples/playbook_vibe-loading-states/02_research/claims.jsonl --strict
```

> **Let your AI Agent set everything up for you**:
> Paste this prompt to your coding agent:
> *"Read `SETUP_FOR_AGENTS.md` in this repo, probe my machine with `scripts/social_ingest.py --doctor` and `scripts/hq_transcribe.py --doctor`, and help me install/configure only the optional tools I need step by step."*

### Optional External Tools

All external dependencies are **optional** and gracefully degrade when absent. Full links, install commands, and Agent-guided configuration steps live in **[`SETUP_FOR_AGENTS.md`](./SETUP_FOR_AGENTS.md)**:

- **Core media**: [yt-dlp](https://github.com/yt-dlp/yt-dlp) · [FFmpeg](https://ffmpeg.org/) ([GitHub](https://github.com/FFmpeg/FFmpeg)) · [aria2](https://github.com/aria2/aria2)
- **Local GPU ASR (zero paid API)**: [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) · [FireRedASR2S](https://github.com/FireRedTeam/FireRedASR2S) · [SenseVoice](https://github.com/QwenAudio/SenseVoice) · [FunASR](https://github.com/modelscope/FunASR) · [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- **Social / Browser extraction**: [Agent-Reach](https://github.com/Panniantong/Agent-Reach) · [OpenCLI](https://github.com/jackwener/OpenCLI) · [ego-lite / ego-browser](https://github.com/citrolabs/ego-lite) · [Instaloader](https://instaloader.github.io/) ([GitHub](https://github.com/instaloader/instaloader))
- **Orchestration / Multi-device / Offload**: [Orca](https://github.com/stablyai/orca) · [Tailscale](https://github.com/tailscale/tailscale) · [rclone](https://github.com/rclone/rclone)

### Repository Structure

```text
social-tool-lab/
├── README.md                          # Bilingual overview & quick start
├── SETUP_FOR_AGENTS.md                # Official links + Agent-friendly setup guide for all external tools
├── config.example.env                 # Optional environment variables
├── INDEX.md                           # Evaluation ledger (auto-updated by orca_rate.py)
├── BLOCKERS_TO_FIX.md                 # One-time setup blocker tracker
├── scripts/
│   ├── batch_init.py                  # Multi-item clustering & isolated worktree initializer
│   ├── social_ingest.py               # Multi-platform ingestion router + --doctor probe
│   ├── hq_transcribe.py               # Local-only ASR router (GPU / remote / <=18m MP3 slices)
│   ├── claims_gate.py                 # Deterministic 5-tier JSONL claim verifier
│   ├── scan_projects.py               # Local + optional peer/cloud project inventory scanner
│   ├── orca_rate.py                   # A/B/C/D rating, tab opener & ledger updater (--skip-orca supported)
│   ├── lab_cleanup.py                 # Grade-based disk cleanup & worktree removal helper
│   └── git_autosync.ps1               # Guarded pull/commit/push script (blocks secrets & large files)
├── templates/                         # Report, Playbook, Prior, Adoption & Refactor templates
├── skill/social-tool-lab/             # Reusable Agent Skill (SKILL.md + references/)
└── examples/                          # Two thoroughly sanitized showcase evaluations
    ├── tool_arke-rust-explorer/       # Mode 1 (tool): 1+2 benchmarking & benchmark fact-check
    └── playbook_vibe-loading-states/  # Mode 2 (playbook): claims.jsonl + read-only audit micro-MVP
```

---

## 简体中文

### 这是什么？

平时在小红书、抖音、YouTube、B站、X、Reddit、Instagram 或 GitHub 刷到的工具、Skill、教程和干货，往往收藏即吃灰，或者轻信夸大跑分踩坑。

`social-tool-lab` 是一套 **Agent Skill + 轻量脚本流水线**，支持把单条/批量截图、分享链接或视频自动分流为 **三态闭环**：

- **`tool`（工具 / Skill 评测）**：核验原帖真伪 → 选同赛道最强 **1+2 竞品横评** → 匹配本地项目 → **沙箱 MVP 实测** → 评级 `A/B/C/D`
- **`playbook`（技术方法论蒸馏）**：原文留存 + **本地高精度双稿转录**（零付费云端 API）→ 盲先验快照 → **5 级信源证伪门禁 (`claims_gate.py`)** → 现有项目差距诊断 → **只读微 MVP 实测** → 可复用 `PLAYBOOK.md`
- **`hybrid`（混合双轨）**：内容同时包含方法论和具体工具时，在同一个隔离分支内双轨并行验收

### 核心特性

1. **零付费云端 API 转录**：优先本地 GPU（`Qwen3-ASR-1.7B` / `FireRedASR2-AED` / `SenseVoiceSmall` / `faster-whisper-large-v3`），支持可选远端 GPU 节点接力，无 GPU 时自动切为 `<= 18 分钟` MP3 分片交给原生支持音频的 Agent 直转。
2. **确定性信源证伪门禁**：内置 `scripts/claims_gate.py` 严格校验 `claims.jsonl`（URL 必附、承重论断禁靠 Tier 4/5 软文、判 `false` 必写 `steelman` 与反驳证据）。
3. **无实测不评 A/B**：`A/B` 级报告必须包含新鲜可观测的命令输出或只读审计结果。
4. **分级自动减负**：`A/B` 留全量；`C` 清理竞品源码、重依赖与大音视频，保留原稿/精校稿与报告；`D` 销毁第三方源码只留避坑简报。
5. **零硬编码私人路径**：所有可选工具、GPU 虚拟环境、代理、项目扫描目录、多机 SSH/Orca 环境均通过环境变量配置（见 `config.example.env`）。
6. **专为 Agent 友好的配置指南**：如果你想让自己的 AI Agent 帮你配齐外部工具，直接看 [`SETUP_FOR_AGENTS.md`](./SETUP_FOR_AGENTS.md)，每个工具都有经过核验的官方链接、安装步骤和自检命令。

### 快速开始

```powershell
# 1. 克隆仓库
git clone https://github.com/a331468564/social-tool-lab-oss.git social-tool-lab
cd social-tool-lab

# 2. 环境自检（仅依赖 Python 3.10+ 标准库即可启动）
python scripts/social_ingest.py --doctor

# 3. 安装 Skill（将 skill/social-tool-lab 复制或创建软链接/Junction 到你的 Agent skills 目录）
#    例如: ~/.agents/skills/social-tool-lab

# 4. 用内置脱敏示例体验确定性证伪门禁
python scripts/claims_gate.py --file examples/playbook_vibe-loading-states/02_research/claims.jsonl --strict
```

### 评级体系

| 评级 | 标识 | 含义与默认善后 |
| :--- | :---: | :--- |
| **A 级** | `🟢[A]` | 核心立用：已验证、命中真实痛点、可快速上线 → 输出 `ADOPTION_PLAN.md` |
| **B 级** | `🟡[B]` | 改造使用：有明确价值但需补齐边界/适配 → 输出 `REFACTOR_NOTES.md` |
| **C 级** | `⚪[C]` | 暂缓：收益偏低或现有栈已覆盖 → 清理重依赖与大媒体，保留轻报告 |
| **D 级** | `🔴[D]` | 避坑：噱头、不可复现、严重误导或存在安全风险 → 销毁源码只留避坑简报 |

### 灵感来源与致敬 (Acknowledgements)

The `playbook` / `claims_gate.py` engine adapts practical ideas from:
- `SerhiiKorniienko/bullshit-detector` (5-tier source rubric, steelman-first, `claim@1` ledger)
- `virgiliojr94/book-to-skill` (orthogonal structural extraction & progressive disclosure `PLAYBOOK.md`)
- `obra/superpowers` (`verification-before-completion` iron law)
- `danielmiessler/Fabric` (symmetric support/refutation evidence columns)

### License

[MIT](./LICENSE)

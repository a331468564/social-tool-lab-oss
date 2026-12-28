# Setup Guide for Users & AI Agents (`SETUP_FOR_AGENTS.md`)

> **中文提示**：这是一份**可直接交给你的 AI Agent 阅读并协助执行**的外部工具官方链接与配置教程。所有工具均按需**可选安装**——核心框架（`claims_gate.py`、`lab_cleanup.py`、`scan_projects.py`、`batch_init.py`、`social_ingest.py` GitHub/Web 采集）仅依赖 **Python 3.10+ 标准库** 即可运行。
>
> **For AI Agents**: Read this file top-to-bottom when helping a user bootstrap `social-tool-lab`. First run `python scripts/social_ingest.py --doctor` and `python scripts/hq_transcribe.py --doctor`, show the user what is already installed vs missing, and **only install the optional tiers the user actually wants**. Never bypass logins, CAPTCHAs, or anti-bot walls; ask the user to complete interactive logins personally.

---

## One-Line Prompt to Give Your Agent / 一键交给你的 Agent

```text
请先阅读仓库根目录的 SETUP_FOR_AGENTS.md，然后运行：
python scripts/social_ingest.py --doctor
python scripts/hq_transcribe.py --doctor
根据我当前电脑的环境（OS、是否有 NVIDIA GPU、是否需要抓小红书/抖音/YouTube/IG），列出最小推荐安装清单，经我确认后逐项帮我安装并配置环境变量，需要我扫码登录的步骤请明确提示我亲自完成。
```

---

## Tool Matrix & Official Links / 工具总览与官方链接

| Tier | Tool | Official Repo / Site | Purpose | Required? |
| :--- | :--- | :--- | :--- | :---: |
| Core | **Python 3.10+** | [python.org](https://www.python.org/) | Runs all scripts (stdlib-only top level) | ✅ Yes |
| Core | **Git** | [git-scm.com](https://git-scm.com/) | Worktree isolation & history sync | ✅ Yes |
| Core | **GitHub CLI (`gh`)** | [cli/cli](https://github.com/cli/cli) | Fast GitHub repo/release/issues/attestation queries | Recommended |
| Media | **yt-dlp** | [yt-dlp/yt-dlp](https://github.com/yt-dlp/yt-dlp) | YouTube / Bilibili / Douyin video, audio & official subtitle download | Recommended |
| Media | **FFmpeg** | [ffmpeg.org](https://ffmpeg.org/) · [FFmpeg/FFmpeg](https://github.com/FFmpeg/FFmpeg) | Audio extraction, keyframe sampling & MP3 slicing (`<= 18m`) | Recommended |
| Media | **aria2** | [aria2/aria2](https://github.com/aria2/aria2) | Multi-connection fast downloads for large releases/binaries (`>= 2 MB`) | Optional |
| Media | **Instaloader** | [instaloader.github.io](https://instaloader.github.io/) · [instaloader/instaloader](https://github.com/instaloader/instaloader) | Optional Instagram public post/media extraction helper | Optional |
| ASR | **Qwen3-ASR** | [QwenLM/Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) | Default local GPU high-accuracy multilingual ASR (`Qwen3-ASR-1.7B-hf`) | Optional (GPU) |
| ASR | **FireRedASR2S** | [FireRedTeam/FireRedASR2S](https://github.com/FireRedTeam/FireRedASR2S) | High-accuracy Chinese/English ASR (`FireRedASR2-AED`, dual-engine cross-check) | Optional (GPU) |
| ASR | **FunASR** | [modelscope/FunASR](https://github.com/modelscope/FunASR) | ASR toolkit & VAD (`speech_fsmn_vad_zh-cn-16k-common-pytorch`) | Optional (GPU) |
| ASR | **SenseVoice** | [QwenAudio/SenseVoice](https://github.com/QwenAudio/SenseVoice) | Ultra-fast local ASR for `tool` mode (`--quality fast`) | Optional (GPU) |
| ASR | **faster-whisper** | [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) | CTranslate2-accelerated Whisper (`large-v3`) alternative | Optional (GPU) |
| Social | **Agent-Reach** | [Panniantong/Agent-Reach](https://github.com/Panniantong/Agent-Reach) | Unified social read/search CLI (YouTube, Bilibili, X, Reddit, Xiaohongshu, IG, Web) | Optional |
| Social | **OpenCLI** | [jackwener/OpenCLI](https://github.com/jackwener/OpenCLI) | Browser-session CLI bridge used by some Agent-Reach social channels | Optional |
| Social | **ego-lite (`ego-browser`)** | [citrolabs/ego-lite](https://github.com/citrolabs/ego-lite) | Logged-in human+agent browser for Xiaohongshu / Douyin / dynamic pages | Optional |
| Workflow | **Orca** | [stablyai/orca](https://github.com/stablyai/orca) | Parallel agent worktrees, sidebars & 4-surface `A/B/C/D` visual rating | Optional |
| Mesh | **Tailscale** | [tailscale/tailscale](https://github.com/tailscale/tailscale) | Encrypted peer-to-peer mesh to offload ASR/jobs to a second GPU machine | Optional |
| Storage | **rclone** | [rclone/rclone](https://github.com/rclone/rclone) | Cloud offloading for raw videos `>= 50 MB` with checksum verification | Optional |

---

## Step-by-Step Setup / 分层配置教程

### 1. Core Media Tools (`yt-dlp`, `FFmpeg`, `aria2`)

- **Windows (winget)**:
  ```powershell
  winget install yt-dlp.yt-dlp
  winget install Gyan.FFmpeg
  winget install aria2.aria2
  winget install GitHub.cli
  ```
- **macOS (Homebrew)**:
  ```bash
  brew install yt-dlp ffmpeg aria2 gh
  ```
- **Linux (Debian/Ubuntu)**:
  ```bash
  sudo apt update && sudo apt install -y ffmpeg aria2
  python3 -m pip install -U yt-dlp
  ```
- **Verify**:
  ```bash
  yt-dlp --version
  ffmpeg -version
  python scripts/social_ingest.py --doctor
  ```
  > If `ffmpeg` lives in a custom folder (not on `PATH`), set `SOCIAL_TOOL_LAB_FFMPEG_DIR=/path/to/ffmpeg/bin`.

---

### 2. Local GPU ASR Stack (Zero Paid Cloud API)

Skip this section if you don't have a local GPU — `scripts/hq_transcribe.py` will automatically slice audio into `<= 18 min` MP3 files (`01_raw/ag_audio_slices/`) for any audio-capable AI agent to transcribe natively.

If you have an NVIDIA GPU (8 GB+ VRAM recommended for `Qwen3-ASR-1.7B` / `FireRedASR2-AED`):

1. **Create a dedicated isolated virtual environment** (keeps your system Python clean):
   ```bash
   python -m venv /path/to/.venv-asr
   # Activate it, then install PyTorch with CUDA matching your driver (see https://pytorch.org/)
   ```
2. **Install the ASR engines you want** (follow each official repo's latest install notes):
   - **[QwenLM/Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR)**: Default high-accuracy multilingual engine (`--engine qwen3`).
   - **[FireRedTeam/FireRedASR2S](https://github.com/FireRedTeam/FireRedASR2S)**: Strong Chinese/English Conformer-AED engine (`--engine firered`, or `--engine dual` to run Qwen3 + FireRed side by side).
   - **[modelscope/FunASR](https://github.com/modelscope/FunASR)** + **[QwenAudio/SenseVoice](https://github.com/QwenAudio/SenseVoice)**: Fast mode (`SenseVoiceSmall`) + VAD chunking (`speech_fsmn_vad_zh-cn-16k-common-pytorch`).
   - **[SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper)**: Optional `large-v3` fallback (`--engine whisper`).
3. **Wire environment variables** (see `config.example.env`):
   ```bash
   export SOCIAL_TOOL_LAB_ASR_VENV="/path/to/.venv-asr"
   export SOCIAL_TOOL_LAB_MODEL_CACHE="/path/to/asr-cache"
   # Optional explicit overrides if models live elsewhere:
   # export SOCIAL_TOOL_LAB_QWEN3_DIR="/path/to/Qwen3-ASR-1.7B-hf"
   # export SOCIAL_TOOL_LAB_FIRERED_REPO="/path/to/fireredasr2s"
   ```
4. **Verify**:
   ```bash
   python scripts/hq_transcribe.py --doctor
   ```

---

### 3. Social Media & Logged-In Browser Extraction

Basic GitHub (`gh api`), X/Twitter (FxTwitter public JSON), Reddit (`.json`), YouTube/Bilibili (`yt-dlp`), and plain web pages work without extra browser tooling. To unlock higher success rates on Xiaohongshu / Douyin / logged-in channels:

1. **[Panniantong/Agent-Reach](https://github.com/Panniantong/Agent-Reach)**:
   - Follow the official README to install `agent-reach`.
   - Check available channels: `agent-reach channels`.
   - Add and log in **only** to channels you actually use (user completes interactive login):
     ```bash
     agent-reach add bilibili
     agent-reach login bilibili
     ```
2. **[jackwener/OpenCLI](https://github.com/jackwener/OpenCLI)**:
   - Used as a browser-session bridge for certain authenticated social channels (e.g., Xiaohongshu, X, Reddit, Instagram). Follow the official README to install the CLI and Chrome extension in your browser profile.
3. **[citrolabs/ego-lite](https://github.com/citrolabs/ego-lite)** (`ego-browser`):
   - Chromium-based browser designed for human + agent collaboration. Once installed and on `PATH` (or at `~/.local/share/ego/active_version_dir/ego-browser.exe`), `social_ingest.py` automatically detects it for rendering Xiaohongshu / Douyin posts and extracting DOM comments/images.
4. **[instaloader/instaloader](https://github.com/instaloader/instaloader)**:
   - Optional CLI/library if you build a custom `SOCIAL_TOOL_LAB_VIDEO_HUB` wrapper script for Instagram reels and carousels.

> **Safety Rule**: Never automate password logins, solve CAPTCHAs, or bypass anti-bot challenges. When `social_ingest.py` hits a login/verification gate, it emits a structured blocker entry instead of retrying aggressively.

---

### 4. Orca Worktree Integration & Multi-Machine GPU Offload

- **[stablyai/orca](https://github.com/stablyai/orca)**:
  - Install Orca and register this repo in Orca to get isolated `lab/` / `play/` / `mix/` worktrees, automatic report tab opening, and 4-surface `A/B/C/D` visual badges.
  - **Without Orca**: simply pass `--skip-orca` to `scripts/orca_rate.py` — it still updates `INDEX.md`, `BLOCKERS_TO_FIX.md`, and runs quality checks.
- **[tailscale/tailscale](https://github.com/tailscale/tailscale)** *(optional multi-machine)*:
  - If you run your agent on a laptop and keep a GPU desktop elsewhere, connect both via Tailscale and SSH, then configure:
    ```bash
    export SOCIAL_TOOL_LAB_PEER_ORCA_ENV="gpu-worker"
    export SOCIAL_TOOL_LAB_PEER_HOST="my-gpu-ssh-alias"
    ```
  - Then run `hq_transcribe.py` with `--allow-remote-worker` or `scan_projects.py` to include both machines in project gap matching.

---

### 5. Cloud Offloading for Large Media (`rclone`)

- **[rclone/rclone](https://github.com/rclone/rclone)**:
  - Configure your own remote (Google Drive, S3, Backblaze, etc.) with `rclone config`.
  - Wrap your upload + checksum verification + delete-local step in a script matching the contract `-Source <file> -RemoteSubpath <subpath> -DeleteLocal` (PowerShell) and set:
    ```powershell
    $env:SOCIAL_TOOL_LAB_OFFLOAD_SCRIPT = "C:\path\to\your-offload-put.ps1"
    ```
  - When unset, `social_ingest.py` simply keeps downloaded media locally (ignored by `.gitignore`) and never uploads anything anywhere.

---

### 6. Installing the Skill in Your Agent

Copy or link `skill/social-tool-lab/` into your agent's skills directory:

- **Windows PowerShell (Directory Junction, recommended)**:
  ```powershell
  New-Item -ItemType Junction `
    -Path "$env:USERPROFILE\.agents\skills\social-tool-lab" `
    -Target "<path-to-cloned-repo>\skill\social-tool-lab"
  ```
- **macOS / Linux (Symlink)**:
  ```bash
  mkdir -p ~/.agents/skills
  ln -s "$(pwd)/skill/social-tool-lab" ~/.agents/skills/social-tool-lab
  ```

After linking, verify all scripts run cleanly:

```bash
python scripts/social_ingest.py --doctor
python scripts/hq_transcribe.py --doctor
python scripts/claims_gate.py --file examples/playbook_vibe-loading-states/02_research/claims.jsonl --strict
```

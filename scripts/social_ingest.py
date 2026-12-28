#!/usr/bin/env python3
"""Unified multi-platform social media ingestion engine for social-tool-lab.

Supports: local, github, youtube, bilibili, xhs, douyin, x, reddit, ig, web.
Uses only Python stdlib at top-level so it runs cleanly on standard Python 3.10+
and optionally dispatches GPU ASR to a configured virtual environment.

Safety policy:
- Never automates password login, bypasses CAPTCHAs, solves anti-bot challenges,
  or spoofs credentials. Login/CAPTCHA walls emit structured blockers[].
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Ensure UTF-8 stdout/stderr on Windows PowerShell 5.1
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

# Optional external tool paths configured via environment variables (gracefully fall back to PATH)
_LAB_ROOT = Path(os.environ.get("SOCIAL_TOOL_LAB_ROOT") or Path(__file__).resolve().parent.parent)
_ASR_VENV_ENV = os.environ.get("SOCIAL_TOOL_LAB_ASR_VENV", "").strip()
ASR_VENV_DIR = Path(_ASR_VENV_ENV) if _ASR_VENV_ENV else (_LAB_ROOT / ".venv-asr")
ASR_VENV_PYTHON = (
    (ASR_VENV_DIR / "Scripts" / "python.exe")
    if os.name == "nt"
    else (ASR_VENV_DIR / "bin" / "python")
)
ASR_VENV_YTDLP = (
    (ASR_VENV_DIR / "Scripts" / "yt-dlp.exe")
    if os.name == "nt"
    else (ASR_VENV_DIR / "bin" / "yt-dlp")
)
_VIDEO_HUB_ENV = os.environ.get("SOCIAL_TOOL_LAB_VIDEO_HUB", "").strip()
SOCIAL_VIDEO_HUB = Path(_VIDEO_HUB_ENV) if _VIDEO_HUB_ENV else (_LAB_ROOT / "integrations" / "social_video_hub.py")
_XHS_TR_ENV = os.environ.get("SOCIAL_TOOL_LAB_XHS_TRANSCRIBE", "").strip()
XHS_TRANSCRIBE = Path(_XHS_TR_ENV) if _XHS_TR_ENV else (_LAB_ROOT / "integrations" / "xhs_transcribe.py")
HQ_TRANSCRIBE = Path(__file__).resolve().parent / "hq_transcribe.py"
_OFFLOAD_ENV = os.environ.get("SOCIAL_TOOL_LAB_OFFLOAD_SCRIPT", "").strip()
GDRIVE_PUT_PS1 = Path(_OFFLOAD_ENV) if _OFFLOAD_ENV else (_LAB_ROOT / "integrations" / "offload-put.ps1")
AGENT_REACH_FFMPEG_BIN = Path.home() / ".agent-reach" / "tools" / "ffmpeg" / "bin"
WINGET_PACKAGES_DIR = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
_CUSTOM_FFMPEG_ENV = os.environ.get("SOCIAL_TOOL_LAB_FFMPEG_DIR", "").strip()
CUSTOM_FFMPEG_BIN = Path(_CUSTOM_FFMPEG_ENV) if _CUSTOM_FFMPEG_ENV else None
EGO_WORK_ROOT = Path.home() / "ego"

DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
)

URL_RE = re.compile(r"https?://[^\s，。！？、；：<>\"'\]\)]+", re.IGNORECASE)
WINDOWS_ILLEGAL_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".avif"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".flv"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac"}
TEXT_EXTS = {".txt", ".md", ".json", ".csv", ".srt", ".vtt", ".log"}

CN_DIRECT_PLATFORMS = {"xhs", "douyin", "bilibili"}
SUPPORTED_PLATFORMS = [
    "auto", "local", "douyin", "xhs", "youtube", "bilibili",
    "x", "reddit", "ig", "github", "web",
]
KNOWN_UNSUPPORTED_SOCIAL_HOSTS = {
    "weibo.com": "weibo",
    "m.weibo.cn": "weibo",
    "zhihu.com": "zhihu",
    "zhuanlan.zhihu.com": "zhihu",
    "mp.weixin.qq.com": "wechat_mp",
    "tiktok.com": "tiktok",
    "vm.tiktok.com": "tiktok",
    "threads.net": "threads",
    "kuaishou.com": "kuaishou",
    "v.kuaishou.com": "kuaishou",
}


# ---------------------------------------------------------------------------
# Generic utilities
# ---------------------------------------------------------------------------

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            buf = f.read(1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def sanitize_slug(text: str, max_len: int = 48, fallback: str = "ingest") -> str:
    cleaned = WINDOWS_ILLEGAL_RE.sub("_", text or "")
    cleaned = re.sub(r"\s+", "-", cleaned).strip(" .-_")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(" .-_")
    return cleaned or fallback


def make_blocker(
    channel: str,
    code: str,
    message: str,
    remediation: str = "",
    self_evolution_hint: str | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "channel": channel,
        "code": code,
        "message": message,
        "remediation": remediation,
    }
    if self_evolution_hint:
        item["self_evolution_hint"] = self_evolution_hint
    return item


def is_local_port_open(host: str, port: int, timeout: float = 0.3) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def resolve_proxy(explicit_proxy: str | None = None) -> str | None:
    if explicit_proxy is not None:
        val = explicit_proxy.strip()
        if val.lower() in {"", "none", "off", "direct"}:
            return None
        if val.lower() != "auto":
            return val
    for key in ("SOCIAL_TOOL_LAB_PROXY", "HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
        env_val = os.environ.get(key, "").strip()
        if env_val:
            return env_val
    return None


def find_ffmpeg_pair() -> tuple[str | None, str | None, str | None]:
    candidate_dirs: list[Path] = []
    for tool in ("ffmpeg", "ffprobe"):
        hit = shutil.which(tool)
        if hit:
            d = Path(hit).parent
            if d not in candidate_dirs:
                candidate_dirs.append(d)
    if WINGET_PACKAGES_DIR.exists():
        for exe in sorted(WINGET_PACKAGES_DIR.glob("*FFmpeg*/**/bin/ffmpeg.exe"), reverse=True):
            if exe.parent not in candidate_dirs:
                candidate_dirs.append(exe.parent)
    extras: list[Path] = [AGENT_REACH_FFMPEG_BIN]
    if CUSTOM_FFMPEG_BIN:
        extras.insert(0, CUSTOM_FFMPEG_BIN)
    for extra in extras:
        if extra.exists() and extra not in candidate_dirs:
            candidate_dirs.append(extra)
    for d in candidate_dirs:
        ff = d / "ffmpeg.exe"
        fp = d / "ffprobe.exe"
        if ff.exists() and fp.exists():
            return str(ff), str(fp), str(d)
    ff_only = None
    fp_only = None
    for d in candidate_dirs:
        if not ff_only and (d / "ffmpeg.exe").exists():
            ff_only = str(d / "ffmpeg.exe")
        if not fp_only and (d / "ffprobe.exe").exists():
            fp_only = str(d / "ffprobe.exe")
    ff_dir = str(Path(ff_only).parent) if ff_only else None
    return ff_only, fp_only, ff_dir


def resolve_tools(explicit_proxy: str | None = None) -> dict[str, Any]:
    ffmpeg, ffprobe, ffmpeg_dir = find_ffmpeg_pair()
    ytdlp = str(ASR_VENV_YTDLP) if ASR_VENV_YTDLP.exists() else shutil.which("yt-dlp")
    agent_reach = shutil.which("agent-reach")
    if not agent_reach:
        cand = Path.home() / ".local" / "bin" / "agent-reach.exe"
        if cand.exists():
            agent_reach = str(cand)
    ego_browser = shutil.which("ego-browser")
    if not ego_browser:
        cand = Path.home() / ".local" / "share" / "ego" / "active_version_dir" / "ego-browser.exe"
        if cand.exists():
            ego_browser = str(cand)
    gh = shutil.which("gh")
    if not gh:
        cand = Path("C:/Program Files/GitHub CLI/gh.exe")
        if cand.exists():
            gh = str(cand)

    return {
        "python": sys.executable,
        "asr_python": str(ASR_VENV_PYTHON) if ASR_VENV_PYTHON.exists() else None,
        "ytdlp": ytdlp,
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "ffmpeg_dir": ffmpeg_dir,
        "agent_reach": agent_reach,
        "ego_browser": ego_browser,
        "gh": gh,
        "social_video_hub": str(SOCIAL_VIDEO_HUB) if SOCIAL_VIDEO_HUB.exists() else None,
        "xhs_transcribe": str(XHS_TRANSCRIBE) if XHS_TRANSCRIBE.exists() else None,
        "hq_transcribe": str(HQ_TRANSCRIBE) if HQ_TRANSCRIBE.exists() else None,
        "gdrive_put": str(GDRIVE_PUT_PS1) if GDRIVE_PUT_PS1.exists() else None,
        "proxy": resolve_proxy(explicit_proxy),
    }


def run_cmd(
    cmd: list[str],
    timeout: int = 120,
    proxy: str | None = None,
    extra_path: str | None = None,
) -> tuple[int, str, str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if extra_path:
        env["PATH"] = f"{extra_path}{os.pathsep}{env.get('PATH', '')}"
    if proxy:
        env["HTTP_PROXY"] = proxy
        env["HTTPS_PROXY"] = proxy
        env["http_proxy"] = proxy
        env["https_proxy"] = proxy
    else:
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            env.pop(k, None)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        return 124, str(exc.stdout or ""), f"Command timed out after {timeout}s"
    except FileNotFoundError as exc:
        return 127, "", str(exc)


def call_agent_reach(
    tools: dict[str, Any],
    args: list[str],
    timeout: int = 60,
    proxy: str | None = None,
) -> dict[str, Any]:
    ar = tools.get("agent_reach")
    if not ar:
        return {"ok": False, "error": {"code": "MISSING_TOOL", "message": "agent-reach not installed"}}
    code, out, err = run_cmd([ar, *args], timeout=timeout, proxy=proxy)
    text = out.strip()
    if text:
        # agent-reach emits JSON; pick the last JSON line if logs precede it
        for line in reversed(text.splitlines()):
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                try:
                    return json.loads(line)
                except json.JSONDecodeError:
                    pass
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
    return {
        "ok": False,
        "error": {
            "code": f"EXIT_{code}",
            "message": (err or out or "empty response").strip()[:600],
        },
    }


def make_opener(proxy: str | None = None) -> urllib.request.OpenerDirector:
    if proxy:
        return urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_get_text(
    url: str,
    headers: dict[str, str] | None = None,
    proxy: str | None = None,
    timeout: int = 25,
) -> tuple[str, str]:
    hdrs = {"User-Agent": DESKTOP_UA}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    opener = make_opener(proxy)
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read()
        charset = resp.headers.get_content_charset() or "utf-8"
        return raw.decode(charset, errors="replace"), resp.geturl()


def resolve_redirect_url(url: str, proxy: str | None = None, mobile: bool = False) -> str:
    hdrs = {"User-Agent": MOBILE_UA if mobile else DESKTOP_UA}
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    opener = make_opener(proxy)
    try:
        with opener.open(req, timeout=20) as resp:
            return resp.geturl() or url
    except urllib.error.HTTPError as exc:
        if exc.url:
            return exc.url
        loc = exc.headers.get("Location") if exc.headers else None
        return loc or url
    except Exception:
        return url


def download_url_to_file(
    url: str,
    dest: Path,
    referer: str | None = None,
    proxy: str | None = None,
    timeout: int = 60,
    min_bytes: int = 256,
) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    hdrs = {"User-Agent": DESKTOP_UA}
    if referer:
        hdrs["Referer"] = referer
    try:
        req = urllib.request.Request(url, headers=hdrs)
        opener = make_opener(proxy)
        with opener.open(req, timeout=timeout) as resp, open(part, "wb") as f:
            shutil.copyfileobj(resp, f, 256 * 1024)
        if not part.exists() or part.stat().st_size < min_bytes:
            part.unlink(missing_ok=True)
            return False
        part.replace(dest)
        return True
    except Exception:
        part.unlink(missing_ok=True)
        return False


def guess_image_ext(url: str, default: str = ".jpg") -> str:
    path = urllib.parse.urlsplit(url).path.lower()
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"):
        if path.endswith(ext):
            return ".jpg" if ext == ".jpeg" else ext
    if "format=png" in url.lower() or "png" in path:
        return ".png"
    if "webp" in url.lower():
        return ".webp"
    return default


def extract_url_from_input(raw: str) -> str | None:
    text = (raw or "").strip()
    matches = URL_RE.findall(text)
    if matches:
        return matches[0].rstrip(".,;:!?，。；：！？)）】》")
    if text.lower().startswith(("http://", "https://")):
        return text.rstrip(".,;:!?，。；：！？")
    return None


def detect_platform(raw_input: str) -> tuple[str, str]:
    """Return (platform, normalized_target_or_url)."""
    raw = (raw_input or "").strip()
    # Local file check first (avoid mistaking C:\path for URL)
    if not raw.lower().startswith(("http://", "https://")):
        maybe_path = Path(raw.strip('"').strip("'"))
        if maybe_path.exists() and maybe_path.is_file():
            return "local", str(maybe_path.resolve())

    url = extract_url_from_input(raw)
    if not url:
        maybe_path = Path(raw.strip('"').strip("'"))
        if maybe_path.exists():
            return "local", str(maybe_path.resolve())
        return "web", raw

    host = urllib.parse.urlsplit(url).netloc.split(":")[0].lower()
    if host in {"github.com", "www.github.com", "gist.github.com"} or host.endswith(".github.com"):
        return "github", url
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}:
        return "youtube", url
    if host in {"bilibili.com", "www.bilibili.com", "m.bilibili.com", "b23.tv"} or host.endswith(".bilibili.com"):
        return "bilibili", url
    if host in {"xhslink.com", "xhslink.cn", "xiaohongshu.com", "www.xiaohongshu.com"} or host.endswith(".xiaohongshu.com"):
        return "xhs", url
    if host in {"douyin.com", "www.douyin.com", "v.douyin.com", "iesdouyin.com", "www.iesdouyin.com"} or host.endswith(".douyin.com"):
        return "douyin", url
    if host in {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com", "fxtwitter.com", "vxtwitter.com"}:
        return "x", url
    if host in {"reddit.com", "www.reddit.com", "old.reddit.com", "new.reddit.com", "redd.it"} or host.endswith(".reddit.com"):
        return "reddit", url
    if host in {"instagram.com", "www.instagram.com", "m.instagram.com", "instagr.am", "ddinstagram.com"} or host.endswith(".instagram.com"):
        return "ig", url
    return "web", url


# ---------------------------------------------------------------------------
# Subtitles, keyframes, ASR, and ego-browser helpers
# ---------------------------------------------------------------------------

_TIMING_RE = re.compile(r"^\s*\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}\s*-->\s*\d{1,2}:\d{2}")
_VTT_TAG_RE = re.compile(r"<[^>]+>")


def parse_vtt_or_srt(raw_text: str) -> str:
    """Convert WebVTT/SRT subtitle text into clean deduplicated paragraphs."""
    lines: list[str] = []
    seen_recent: list[str] = []
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE", "STYLE", "REGION")):
            continue
        if _TIMING_RE.match(line):
            continue
        if line.isdigit():
            continue
        line = _VTT_TAG_RE.sub("", line)
        line = html.unescape(line).strip()
        line = re.sub(r"\s+", " ", line)
        if not line:
            continue
        # Deduplicate rolling YouTube auto-caption lines
        if seen_recent and line == seen_recent[-1]:
            continue
        if seen_recent and len(line) > len(seen_recent[-1]) and line.startswith(seen_recent[-1]):
            lines[-1] = line
            seen_recent[-1] = line
            continue
        if len(seen_recent) >= 2 and line in seen_recent[-2:]:
            continue
        lines.append(line)
        seen_recent.append(line)
        if len(seen_recent) > 4:
            seen_recent.pop(0)
    return "\n".join(lines).strip()


def probe_video_duration(ffmpeg: str | None, ffprobe: str | None, video_path: Path) -> float:
    if ffprobe:
        code, out, _ = run_cmd(
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
            timeout=20,
        )
        if code == 0 and out.strip():
            try:
                return max(0.0, float(out.strip()))
            except ValueError:
                pass
    if ffmpeg:
        _, _, err = run_cmd([ffmpeg, "-i", str(video_path)], timeout=20)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 0.0


def extract_keyframes(
    tools: dict[str, Any],
    video_path: Path,
    out_dir: Path,
    count: int = 6,
    prefix: str = "keyframe",
) -> list[str]:
    ffmpeg = tools.get("ffmpeg")
    if not ffmpeg or count <= 0 or not video_path.exists():
        return []
    duration = probe_video_duration(ffmpeg, tools.get("ffprobe"), video_path)
    kf_dir = out_dir / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []

    if duration <= 0.5:
        dest = kf_dir / f"{prefix}_01.jpg"
        code, _, _ = run_cmd(
            [ffmpeg, "-y", "-i", str(video_path), "-frames:v", "1", "-q:v", "3", "-vf", "scale='min(1280,iw)':-2", str(dest)],
            timeout=30,
        )
        if code == 0 and dest.exists() and dest.stat().st_size > 1000:
            saved.append(str(dest))
        return saved

    actual_count = max(1, count)
    # If very short (< 3s), sample fewer frames evenly
    if duration < 3.0:
        actual_count = min(actual_count, 3)

    for idx in range(actual_count):
        ts = duration * (idx + 0.5) / actual_count
        dest = kf_dir / f"{prefix}_{idx + 1:02d}.jpg"
        code, _, _ = run_cmd(
            [
                ffmpeg, "-y",
                "-ss", f"{ts:.2f}",
                "-i", str(video_path),
                "-frames:v", "1",
                "-q:v", "3",
                "-vf", "scale='min(1280,iw)':-2",
                str(dest),
            ],
            timeout=30,
        )
        if code == 0 and dest.exists() and dest.stat().st_size > 1000:
            saved.append(str(dest))
    return saved


def run_hq_asr(
    media_path: Path,
    out_dir: Path,
    language: str,
    asr_engine: str,
    hotwords: str,
    slice_minutes: int,
    tools: dict[str, Any],
    blockers: list[dict[str, Any]],
    notes: list[str],
    platform: str,
    result_ref: dict[str, Any] | None = None,
) -> Path | None:
    """Invoke local-only scripts/hq_transcribe.py (zero paid cloud APIs)."""
    hq_script = tools.get("hq_transcribe")
    if not hq_script or not Path(hq_script).exists():
        blockers.append(
            make_blocker(
                platform,
                "HQ_ASR_MISSING",
                "scripts/hq_transcribe.py not found.",
                "Ensure scripts/hq_transcribe.py exists inside your social-tool-lab repo.",
            )
        )
        return None
    if not media_path.exists():
        return None

    cmd = [
        tools["python"],
        hq_script,
        str(media_path),
        "--out",
        str(out_dir),
        "--engine",
        asr_engine,
        "--language",
        language,
        "--slice-minutes",
        str(slice_minutes),
    ]
    if hotwords:
        cmd.extend(["--hotwords", hotwords])
    code, out, err = run_cmd(cmd, timeout=3600, extra_path=tools.get("ffmpeg_dir"))
    marker = "=== HQ_TRANSCRIBE_JSON ==="
    payload: dict[str, Any] | None = None
    if marker in out:
        try:
            payload = json.loads(out.split(marker, 1)[1].strip())
        except Exception as exc:
            notes.append(f"Failed to parse hq_transcribe JSON: {exc}")

    if payload and result_ref is not None:
        if payload.get("transcript_srt"):
            result_ref["transcript_srt_file"] = str(payload["transcript_srt"])
        if payload.get("meta_file"):
            result_ref["transcript_meta_file"] = str(payload["meta_file"])
        if payload.get("slices_dir"):
            result_ref["ag_audio_slices_dir"] = str(payload["slices_dir"])
        if payload.get("antigravity_handoff"):
            result_ref["antigravity_handoff"] = payload["antigravity_handoff"]

    if code != 0 or not payload or not payload.get("ok"):
        failed = (payload or {}).get("failed_chunks") or []
        detail = f"failed_chunks={len(failed)}" if failed else (err or out).strip()[:400]
        blockers.append(
            make_blocker(
                platform,
                "HQ_ASR_FAILED",
                f"hq_transcribe.py failed (exit {code}, engine={asr_engine}): {detail}",
                "Inspect transcript_meta.json and local GPU VRAM / model weights.",
            )
        )
        return None

    eng_used = payload.get("engine_used", asr_engine)
    if eng_used == "antigravity-slice":
        notes.append(
            f"Prepared {payload.get('chunk_count', 0)} MP3 slice(s) (<= {slice_minutes} min) "
            f"for Antigravity native read_file(AudioOptions) transcription."
        )
        return None

    raw_txt = Path(payload.get("transcript_raw") or "")
    if raw_txt.exists() and raw_txt.stat().st_size > 0:
        notes.append(
            f"HQ ASR complete via {eng_used} ({payload.get('model_id')}, "
            f"chunks={payload.get('chunk_count')}, peak_vram={payload.get('vram_peak_mb')} MiB, "
            f"elapsed={payload.get('elapsed_sec')}s)."
        )
        return raw_txt
    return None


def run_local_asr(
    media_path: Path,
    out_dir: Path,
    language: str,
    tools: dict[str, Any],
    blockers: list[dict[str, Any]],
    notes: list[str],
    platform: str,
    quality: str = "fast",
    asr_engine: str = "auto",
    hotwords: str = "",
    slice_minutes: int = 18,
    result_ref: dict[str, Any] | None = None,
) -> Path | None:
    """Route ASR to hq_transcribe.py (quality=high) or SenseVoiceSmall (quality=fast)."""
    if quality == "high":
        return run_hq_asr(
            media_path,
            out_dir,
            language,
            asr_engine,
            hotwords,
            slice_minutes,
            tools,
            blockers,
            notes,
            platform,
            result_ref=result_ref,
        )
    asr_py = tools.get("asr_python")
    xhs_tr = tools.get("xhs_transcribe")
    if not asr_py or not xhs_tr:
        blockers.append(
            make_blocker(
                platform,
                "ASR_UNAVAILABLE",
                "Local GPU ASR environment (.venv-asr or xhs_transcribe.py) not found on this machine.",
                "Configure SOCIAL_TOOL_LAB_ASR_VENV with a local GPU ASR environment (see SETUP_FOR_AGENTS.md), or provide official subtitles.",
            )
        )
        return None
    if not media_path.exists():
        return None

    transcript_txt = out_dir / "transcript.txt"
    inline_script = f"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, r"{str(Path(xhs_tr).parent)}")
import xhs_transcribe as xt
ffmpeg = xt.find_binary("ffmpeg")
os.environ["PATH"] = str(Path(ffmpeg).parent) + os.pathsep + os.environ.get("PATH", "")
media = Path(r"{str(media_path)}")
tmp_dir = Path(r"{str(out_dir / '_asr_tmp')}")
tmp_dir.mkdir(parents=True, exist_ok=True)
wav = xt.extract_16k_wav(ffmpeg, media, tmp_dir)
dur = xt.get_audio_duration(wav)
dev, dev_label = xt.resolve_device("auto")
model = xt.load_sensevoice_model(dev)
res = xt.transcribe_sensevoice(
    model, dev, dev_label, wav, media, tmp_dir,
    {json.dumps(language)}, 900, dur, ffmpeg,
    {{"originalUrl": "", "finalUrl": "", "noteId": media.stem, "title": media.stem, "author": ""}},
)
print("===ASR_OUT===" + json.dumps({{"txt": res["txt"], "chars": res["chars"], "duration_sec": dur, "device": dev_label}}, ensure_ascii=False))
"""
    code, out, err = run_cmd([asr_py, "-c", inline_script], timeout=600, extra_path=tools.get("ffmpeg_dir"))
    if code != 0:
        blockers.append(
            make_blocker(
                platform,
                "ASR_FAILED",
                f"Local SenseVoice ASR failed (exit {code}): {(err or out).strip()[:400]}",
                f"Inspect {asr_py} and CUDA/funasr environment.",
            )
        )
        return None

    marker = "===ASR_OUT==="
    meta_line = next((ln for ln in reversed(out.splitlines()) if marker in ln), None)
    if meta_line:
        payload = json.loads(meta_line.split(marker, 1)[1])
        src_txt = Path(payload["txt"])
        if src_txt.exists():
            content = src_txt.read_text(encoding="utf-8", errors="replace").strip()
            if content:
                transcript_txt.write_text(content + "\n", encoding="utf-8")
                notes.append(
                    f"ASR transcript generated via SenseVoice ({payload.get('device')}, "
                    f"{payload.get('chars')} chars, {payload.get('duration_sec', 0):.1f}s)."
                )
    shutil.rmtree(out_dir / "_asr_tmp", ignore_errors=True)
    return transcript_txt if transcript_txt.exists() and transcript_txt.stat().st_size > 0 else None


def run_ego_script(tools: dict[str, Any], name: str, mjs_body: str, timeout: int = 90) -> tuple[bool, dict[str, Any], str]:
    ego_bin = tools.get("ego_browser")
    if not ego_bin:
        return False, {}, "ego-browser executable not found"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:20]
    work_dir = EGO_WORK_ROOT / f"social-ingest-{name}-{stamp}"
    work_dir.mkdir(parents=True, exist_ok=True)
    out_json = work_dir / "extracted.json"
    mjs_path = work_dir / "extract.mjs"
    script = mjs_body.replace("__OUT_JSON__", json.dumps(out_json.as_posix()))
    mjs_path.write_text(script, encoding="utf-8")
    uri = mjs_path.resolve().as_uri()
    code, out, err = run_cmd([ego_bin, "nodejs", "-e", f"await import('{uri}')"], timeout=timeout)
    if code != 0 or not out_json.exists():
        return False, {}, (err or out or f"ego-browser exit {code}").strip()[:500]
    try:
        data = json.loads(out_json.read_text(encoding="utf-8"))
        return True, data, ""
    except Exception as exc:
        return False, {}, f"Failed to parse ego output JSON: {exc}"


def finish_ego_space(tools: dict[str, Any], space_id: int | None) -> None:
    ego_bin = tools.get("ego_browser")
    if not ego_bin or space_id is None:
        return
    code = f"const t = await taskSpace({int(space_id)}); await t.finish({{ keep: [] }}); console.log('ok');"
    run_cmd([ego_bin, "nodejs", "-e", code], timeout=20)


def write_comments_files(out_dir: Path, comments: list[dict[str, Any]]) -> Path | None:
    if not comments:
        return None
    json_path = out_dir / "comments.json"
    md_path = out_dir / "comments.md"
    json_path.write_text(json.dumps(comments, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Top Comments", ""]
    for idx, c in enumerate(comments, start=1):
        author = c.get("author") or "anonymous"
        likes = c.get("likes")
        like_str = f" (likes: {likes})" if likes not in (None, "", 0) else ""
        text = (c.get("text") or "").strip().replace("\r\n", "\n")
        lines.append(f"## {idx}. {author}{like_str}")
        lines.append(text)
        lines.append("")
    md_path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
    return json_path


# ---------------------------------------------------------------------------
# G-Drive offload
# ---------------------------------------------------------------------------

def maybe_offload_large_files(
    out_dir: Path,
    offload_mb: int,
    slug: str | None,
    tools: dict[str, Any],
    notes: list[str],
    blockers: list[dict[str, Any]],
) -> list[str]:
    if offload_mb <= 0:
        return []
    threshold = offload_mb * 1024 * 1024
    gdrive_put = tools.get("gdrive_put")
    pointers: list[str] = []
    effective_slug = sanitize_slug(slug or out_dir.parent.name or f"lab-{datetime.now().strftime('%Y%m%d')}")
    offload_prefix = os.environ.get("SOCIAL_TOOL_LAB_OFFLOAD_PREFIX", "social-tool-lab").strip().strip("/")
    remote_sub = f"{offload_prefix}/{effective_slug}" if offload_prefix else effective_slug

    for f in sorted(out_dir.rglob("*")):
        if not f.is_file() or f.name.endswith(".gdrive-pointer.json"):
            continue
        size = f.stat().st_size
        if size < threshold:
            continue
        if not gdrive_put:
            notes.append(f"Large file ({size / 1048576:.1f} MB) kept locally; offload script not configured (SOCIAL_TOOL_LAB_OFFLOAD_SCRIPT): {f.name}")
            continue
        cmd = [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", gdrive_put,
            "-Source", str(f),
            "-RemoteSubpath", remote_sub,
            "-DeleteLocal",
        ]
        code, out, err = run_cmd(cmd, timeout=600)
        if code == 0 and not f.exists():
            pointer_path = f.with_name(f"{f.name}.gdrive-pointer.json")
            pointer_data = {
                "original_file": f.name,
                "original_path": str(f),
                "size_bytes": size,
                "remote_path": f"gdrive:{remote_sub}/{f.name}",
                "offloaded_at": utc_now_iso(),
                "verified": True,
            }
            pointer_path.write_text(json.dumps(pointer_data, ensure_ascii=False, indent=2), encoding="utf-8")
            pointers.append(str(pointer_path))
            notes.append(f"Offloaded {f.name} ({size / 1048576:.1f} MB) -> gdrive:{remote_sub}/{f.name}")
        else:
            blockers.append(
                make_blocker(
                    "gdrive",
                    "OFFLOAD_FAILED",
                    f"Failed to offload {f.name} (exit {code}): {(err or out).strip()[:300]}",
                    "Verify rclone / cloud storage auth and retry the configured SOCIAL_TOOL_LAB_OFFLOAD_SCRIPT.",
                )
            )
    return pointers


# ---------------------------------------------------------------------------
# Result builder
# ---------------------------------------------------------------------------

def new_result(platform: str, raw_input: str, resolved_url: str = "") -> dict[str, Any]:
    return {
        "ok": False,
        "platform": platform,
        "input": raw_input,
        "resolved_url": resolved_url or raw_input,
        "title": "",
        "author": "",
        "summary_file": "",
        "text_file": "",
        "official_subtitle_file": "",
        "transcript_file": "",
        "transcript_srt_file": "",
        "transcript_meta_file": "",
        "ag_audio_slices_dir": "",
        "antigravity_handoff": None,
        "comments_file": "",
        "images": [],
        "keyframes": [],
        "audio": [],
        "videos": [],
        "media_sha256": {},
        "gdrive_pointers": [],
        "blockers": [],
        "notes": [],
    }


def append_text_file(out_dir: Path, filename: str, content: str) -> str:
    path = out_dir / filename
    cleaned = (content or "").strip()
    if cleaned:
        path.write_text(cleaned + "\n", encoding="utf-8")
        return str(path)
    return ""


# ---------------------------------------------------------------------------
# Platform 1: local
# ---------------------------------------------------------------------------

def ingest_local(
    raw_input: str,
    local_path_str: str,
    out_dir: Path,
    mode: str,
    keyframes: int,
    transcribe: str,
    tools: dict[str, Any],
    quality: str = "fast",
    asr_engine: str = "auto",
    hotwords: str = "",
    slice_minutes: int = 18,
) -> dict[str, Any]:
    res = new_result("local", raw_input, local_path_str)
    src = Path(local_path_str)
    if not src.exists():
        res["blockers"].append(make_blocker("local", "NOT_FOUND", f"Local file not found: {src}", "Verify file path."))
        return res

    res["title"] = src.stem
    ext = src.suffix.lower()

    if ext in IMAGE_EXTS:
        dest = out_dir / "images" / src.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        res["images"].append(str(dest))
        res["ok"] = True
        res["notes"].append(f"Copied local image ({src.stat().st_size / 1024:.1f} KB).")
        return res

    if ext in VIDEO_EXTS:
        dest = out_dir / "videos" / src.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        res["videos"].append(str(dest))
        if mode != "text-only" and keyframes > 0:
            res["keyframes"] = extract_keyframes(tools, dest, out_dir, count=keyframes)
        if transcribe in {"auto", "always"} and mode != "media-only":
            tr = run_local_asr(
                dest, out_dir, "auto", tools, res["blockers"], res["notes"], "local",
                quality=quality, asr_engine=asr_engine, hotwords=hotwords, slice_minutes=slice_minutes, result_ref=res,
            )
            if tr:
                res["transcript_file"] = str(tr)
        res["ok"] = True
        return res

    if ext in AUDIO_EXTS:
        dest = out_dir / "audio" / src.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        res["audio"].append(str(dest))
        res["notes"].append(f"Copied local audio: {dest.name}")
        if transcribe in {"auto", "always"} and mode != "media-only":
            tr = run_local_asr(
                dest, out_dir, "auto", tools, res["blockers"], res["notes"], "local",
                quality=quality, asr_engine=asr_engine, hotwords=hotwords, slice_minutes=slice_minutes, result_ref=res,
            )
            if tr:
                res["transcript_file"] = str(tr)
        res["ok"] = True
        return res

    if ext in TEXT_EXTS:
        content = src.read_text(encoding="utf-8", errors="replace")
        res["text_file"] = append_text_file(out_dir, "text.txt", content)
        res["ok"] = True
        res["notes"].append(f"Copied local text file ({len(content)} chars).")
        return res

    dest = out_dir / src.name
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)
    res["ok"] = True
    res["notes"].append(f"Copied local file: {dest.name}")
    return res


# ---------------------------------------------------------------------------
# Platform 2: github
# ---------------------------------------------------------------------------

def parse_github_target(url: str) -> tuple[str | None, str | None, str | None, str | None]:
    """Return (owner, repo, kind, number). kind in {'repo','issues','pull',None}."""
    parts = urllib.parse.urlsplit(url)
    segs = [s for s in parts.path.strip("/").split("/") if s]
    if len(segs) >= 2:
        owner, repo = segs[0], segs[1].removesuffix(".git")
        if len(segs) >= 4 and segs[2] in {"issues", "pull"} and segs[3].isdigit():
            return owner, repo, segs[2], segs[3]
        return owner, repo, "repo", None
    return None, None, None, None


def github_api_get(endpoint: str, tools: dict[str, Any], proxy: str | None) -> Any | None:
    gh = tools.get("gh")
    if gh:
        code, out, _ = run_cmd([gh, "api", endpoint], timeout=30, proxy=proxy)
        if code == 0 and out.strip():
            try:
                return json.loads(out)
            except json.JSONDecodeError:
                pass
    url = f"https://api.github.com/{endpoint.lstrip('/')}"
    try:
        raw, _ = http_get_text(
            url,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "social-ingest/1.0"},
            proxy=proxy,
            timeout=25,
        )
        return json.loads(raw)
    except Exception:
        return None


def ingest_github(raw_input: str, url: str, out_dir: Path, tools: dict[str, Any]) -> dict[str, Any]:
    res = new_result("github", raw_input, url)
    owner, repo, kind, num = parse_github_target(url)
    if not owner or not repo:
        res["blockers"].append(
            make_blocker("github", "BAD_URL", f"Could not parse owner/repo from {url}", "Provide a valid GitHub repository, issue, or PR URL.")
        )
        return res

    proxy = tools.get("proxy")
    repo_data = github_api_get(f"repos/{owner}/{repo}", tools, proxy)
    if not isinstance(repo_data, dict) or not repo_data.get("full_name"):
        res["blockers"].append(
            make_blocker("github", "API_FAILED", f"Failed to fetch GitHub metadata for {owner}/{repo}.", "Check `gh auth status` or network/proxy.")
        )
        return res

    readme_data = github_api_get(f"repos/{owner}/{repo}/readme", tools, proxy)
    readme_text = ""
    if isinstance(readme_data, dict) and readme_data.get("content"):
        try:
            readme_text = base64.b64decode(readme_data["content"]).decode("utf-8", errors="replace")
        except Exception:
            readme_text = ""

    release_data = github_api_get(f"repos/{owner}/{repo}/releases/latest", tools, proxy)
    release_summary = None
    if isinstance(release_data, dict) and release_data.get("tag_name"):
        release_summary = {
            "tag_name": release_data.get("tag_name"),
            "name": release_data.get("name"),
            "published_at": release_data.get("published_at"),
            "html_url": release_data.get("html_url"),
            "body_excerpt": (release_data.get("body") or "")[:1500],
        }

    issues_raw = github_api_get(f"repos/{owner}/{repo}/issues?state=all&per_page=10&sort=updated", tools, proxy)
    recent_issues: list[dict[str, Any]] = []
    if isinstance(issues_raw, list):
        for it in issues_raw[:10]:
            recent_issues.append({
                "number": it.get("number"),
                "type": "pr" if "pull_request" in it else "issue",
                "state": it.get("state"),
                "title": it.get("title"),
                "comments": it.get("comments"),
                "updated_at": it.get("updated_at"),
                "html_url": it.get("html_url"),
            })

    meta = {
        "full_name": repo_data.get("full_name"),
        "html_url": repo_data.get("html_url"),
        "description": repo_data.get("description"),
        "homepage": repo_data.get("homepage"),
        "language": repo_data.get("language"),
        "topics": repo_data.get("topics") or [],
        "stargazers_count": repo_data.get("stargazers_count"),
        "forks_count": repo_data.get("forks_count"),
        "watchers_count": repo_data.get("subscribers_count") or repo_data.get("watchers_count"),
        "open_issues_count": repo_data.get("open_issues_count"),
        "license": (repo_data.get("license") or {}).get("spdx_id") if isinstance(repo_data.get("license"), dict) else None,
        "default_branch": repo_data.get("default_branch"),
        "archived": repo_data.get("archived"),
        "created_at": repo_data.get("created_at"),
        "pushed_at": repo_data.get("pushed_at"),
        "latest_release": release_summary,
        "recent_issues_and_prs": recent_issues,
    }
    meta_path = out_dir / "github_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    if readme_text:
        readme_path = out_dir / "readme.md"
        readme_path.write_text(readme_text, encoding="utf-8")
        res["notes"].append(f"Saved README.md ({len(readme_text)} chars).")

    # If URL targets a specific issue/PR, fetch its body & comments
    comments: list[dict[str, Any]] = []
    issue_block = ""
    if kind in {"issues", "pull"} and num:
        item_data = github_api_get(f"repos/{owner}/{repo}/issues/{num}", tools, proxy)
        if isinstance(item_data, dict):
            issue_block = f"## #{num} {item_data.get('title', '')}\n{item_data.get('body', '')}\n"
            res["title"] = f"{owner}/{repo}#{num}: {item_data.get('title', '')}"
        c_raw = github_api_get(f"repos/{owner}/{repo}/issues/{num}/comments?per_page=30", tools, proxy)
        if isinstance(c_raw, list):
            for c in c_raw:
                comments.append({
                    "author": (c.get("user") or {}).get("login", ""),
                    "created_at": c.get("created_at"),
                    "text": c.get("body") or "",
                })
        c_path = write_comments_files(out_dir, comments)
        if c_path:
            res["comments_file"] = str(c_path)

    if not res["title"]:
        res["title"] = repo_data.get("full_name") or f"{owner}/{repo}"
    res["author"] = owner
    res["resolved_url"] = repo_data.get("html_url") or url

    text_parts = [
        f"# {meta['full_name']}",
        f"Description: {meta.get('description') or ''}",
        f"Stars: {meta.get('stargazers_count')} | Forks: {meta.get('forks_count')} | Open Issues: {meta.get('open_issues_count')}",
        f"Language: {meta.get('language')} | License: {meta.get('license')} | Pushed: {meta.get('pushed_at')}",
        f"Topics: {', '.join(meta.get('topics') or [])}",
    ]
    if release_summary:
        text_parts.append(f"Latest Release: {release_summary['tag_name']} ({release_summary['published_at']})")
    if issue_block:
        text_parts.append("\n" + issue_block)
    if readme_text:
        text_parts.append("\n## README Excerpt\n" + readme_text[:8000])
    res["text_file"] = append_text_file(out_dir, "text.txt", "\n".join(text_parts))
    res["ok"] = True
    res["notes"].append(
        f"GitHub meta saved (stars={meta['stargazers_count']}, forks={meta['forks_count']}, "
        f"issues_sample={len(recent_issues)}, backend={'gh' if tools.get('gh') else 'http'})."
    )
    return res


# ---------------------------------------------------------------------------
# Platform 3: youtube (and shared yt-dlp helper)
# ---------------------------------------------------------------------------

def pick_best_subtitle(sub_files: list[Path]) -> Path | None:
    if not sub_files:
        return None
    prefs = [".zh-Hans.", ".zh-CN.", ".zh.", ".zh-Hant.", ".en.", ".en-orig.", ".en-US."]
    def rank(p: Path) -> tuple[int, int]:
        name = p.name
        lang_score = len(prefs)
        for i, marker in enumerate(prefs):
            if marker.lower() in name.lower():
                lang_score = i
                break
        # Prefer .vtt over .srt slightly when equal, and shorter non-auto if possible
        ext_score = 0 if p.suffix.lower() == ".vtt" else 1
        return (lang_score, ext_score)
    return sorted(sub_files, key=rank)[0]


def ingest_ytdlp_video(
    platform: str,
    raw_input: str,
    url: str,
    out_dir: Path,
    mode: str,
    keyframes: int,
    transcribe: str,
    tools: dict[str, Any],
    use_proxy: bool,
    quality: str = "fast",
    asr_engine: str = "auto",
    hotwords: str = "",
    slice_minutes: int = 18,
) -> dict[str, Any]:
    res = new_result(platform, raw_input, url)
    ytdlp = tools.get("ytdlp")
    proxy = tools.get("proxy") if use_proxy else None
    ff_dir = tools.get("ffmpeg_dir")

    # Optional agent-reach read for Bilibili or as metadata backup
    if platform == "bilibili":
        ar_read = call_agent_reach(tools, ["bilibili", "read", url], timeout=45, proxy=None)
        if ar_read.get("ok") and ar_read.get("items"):
            it = ar_read["items"][0]
            res["title"] = it.get("title") or ""
            res["author"] = it.get("author") or ""
            res["text_file"] = append_text_file(out_dir, "text.txt", it.get("text") or "")
            res["notes"].append("Fetched Bilibili metadata via agent-reach.")
        ar_sub = call_agent_reach(tools, ["bilibili", "subtitle", url], timeout=45, proxy=None)
        if ar_sub.get("ok") and ar_sub.get("items"):
            sub_txt = (ar_sub["items"][0].get("text") or "").strip()
            if sub_txt:
                if quality == "high":
                    res["official_subtitle_file"] = append_text_file(out_dir, "official_subtitle.txt", sub_txt)
                    res["notes"].append(f"Saved Bilibili official subtitle as reference ({len(sub_txt)} chars); HQ ASR will still run.")
                else:
                    res["transcript_file"] = append_text_file(out_dir, "transcript.txt", sub_txt)
                    res["notes"].append(f"Fetched Bilibili subtitle via agent-reach ({len(sub_txt)} chars).")
        elif (ar_sub.get("error") or {}).get("code") == "NEED_LOGIN":
            res["blockers"].append(
                make_blocker(
                    "bilibili",
                    "NEED_LOGIN",
                    "Bilibili subtitles require login in agent-reach.",
                    "Run `agent-reach login bilibili` to enable official Bilibili subtitle extraction.",
                )
            )

    if not ytdlp:
        if platform == "youtube":
            ar_meta = call_agent_reach(tools, ["youtube", "read", url], timeout=60, proxy=proxy)
            if ar_meta.get("ok") and ar_meta.get("items"):
                it = ar_meta["items"][0]
                res["title"] = it.get("title") or ""
                res["author"] = it.get("author") or ""
                res["text_file"] = append_text_file(out_dir, "text.txt", it.get("text") or "")
            ar_sub = call_agent_reach(tools, ["youtube", "subtitle", url], timeout=60, proxy=proxy)
            if ar_sub.get("ok") and ar_sub.get("items"):
                sub_txt = (ar_sub["items"][0].get("text") or "").strip()
                if sub_txt:
                    res["transcript_file"] = append_text_file(out_dir, "transcript.txt", sub_txt)
            if res["title"] or res["transcript_file"]:
                res["ok"] = True
                res["notes"].append("Used agent-reach fallback (yt-dlp binary not directly on PATH).")
                return res
        res["blockers"].append(make_blocker(platform, "MISSING_TOOL", "yt-dlp not found.", "Install yt-dlp (e.g., pip install yt-dlp or winget install yt-dlp.yt-dlp)."))
        res["ok"] = bool(res["title"] or res["text_file"])
        return res

    with tempfile.TemporaryDirectory(dir=out_dir, prefix=f".tmp_{platform}_") as tmp:
        tmp_dir = Path(tmp)
        # Step 1: Always fetch metadata + thumbnail separately so subtitle 429 never kills info.json
        info_cmd = [
            ytdlp, "--no-warnings", "--no-playlist", "--skip-download",
            "--write-info-json", "--write-thumbnail",
            "-o", str(tmp_dir / "item.%(ext)s"),
        ]
        if ff_dir:
            info_cmd.extend(["--ffmpeg-location", ff_dir])
        if proxy:
            info_cmd.extend(["--proxy", proxy])
        info_cmd.append(url)
        icode, iout, ierr = run_cmd(info_cmd, timeout=60, proxy=proxy, extra_path=ff_dir)

        info_files = sorted(tmp_dir.glob("*.info.json"))
        meta: dict[str, Any] = {}
        if info_files:
            try:
                meta = json.loads(info_files[0].read_text(encoding="utf-8", errors="replace"))
            except Exception:
                meta = {}
            shutil.copy2(info_files[0], out_dir / f"{platform}_info.json")
        elif icode != 0:
            res["notes"].append(f"yt-dlp metadata warning (exit {icode}): {(ierr or iout).strip()[:260]}")

        # Step 2: Fetch subtitles with --ignore-errors so a single 429 lang doesn't abort other langs
        # In --quality high mode, NEVER download auto-generated captions (--write-auto-subs).
        sub_cmd = [
            ytdlp, "--no-warnings", "--no-playlist", "--skip-download", "--ignore-errors",
            "--write-subs",
        ]
        if quality != "high":
            sub_cmd.append("--write-auto-subs")
        sub_cmd.extend([
            "--sub-langs", "zh-Hans,zh-Hant,zh,en,en-orig",
            "--sub-format", "vtt/srt/best",
            "-o", str(tmp_dir / "sub.%(ext)s"),
        ])
        if ff_dir:
            sub_cmd.extend(["--ffmpeg-location", ff_dir])
        if proxy:
            sub_cmd.extend(["--proxy", proxy])
        sub_cmd.append(url)
        scode, sout, serr = run_cmd(sub_cmd, timeout=60, proxy=proxy, extra_path=ff_dir)
        if scode != 0 and not list(tmp_dir.glob("*.vtt")) and not list(tmp_dir.glob("*.srt")):
            res["notes"].append(f"yt-dlp subtitle warning (exit {scode}): {(serr or sout).strip()[:200]}")

        if meta:
            res["title"] = res["title"] or str(meta.get("title") or "")
            res["author"] = res["author"] or str(meta.get("uploader") or meta.get("channel") or "")
            res["resolved_url"] = str(meta.get("webpage_url") or url)
            desc = str(meta.get("description") or "").strip()
            duration = meta.get("duration")
            header = [f"# {res['title']}", f"Channel/Author: {res['author']}"]
            if duration:
                header.append(f"Duration: {duration}s")
            if meta.get("upload_date"):
                header.append(f"Upload Date: {meta.get('upload_date')}")
            if meta.get("view_count") is not None:
                header.append(f"Views: {meta.get('view_count')}")
            if desc:
                header.append("\n" + desc)
            res["text_file"] = append_text_file(out_dir, "text.txt", "\n".join(header))

        # Thumbnail
        thumbs = [p for p in sorted(tmp_dir.glob("item.*")) if p.suffix.lower() in IMAGE_EXTS]
        if thumbs:
            img_dir = out_dir / "images"
            img_dir.mkdir(parents=True, exist_ok=True)
            thumb_dest = img_dir / f"thumbnail{thumbs[0].suffix.lower()}"
            shutil.copy2(thumbs[0], thumb_dest)
            res["images"].append(str(thumb_dest))

        # Subtitles
        sub_files = [p for p in sorted(tmp_dir.glob("*.vtt")) + sorted(tmp_dir.glob("*.srt")) if p.stat().st_size > 10]
        if sub_files:
            best_sub = pick_best_subtitle(sub_files)
            if best_sub:
                cleaned_sub = parse_vtt_or_srt(best_sub.read_text(encoding="utf-8", errors="replace"))
                if cleaned_sub:
                    if quality == "high":
                        if not res["official_subtitle_file"]:
                            res["official_subtitle_file"] = append_text_file(out_dir, "official_subtitle.txt", cleaned_sub)
                            res["notes"].append(f"Saved manual/official subtitle {best_sub.name} as reference ({len(cleaned_sub)} chars); HQ ASR will still run.")
                    elif not res["transcript_file"]:
                        res["transcript_file"] = append_text_file(out_dir, "transcript.txt", cleaned_sub)
                        res["notes"].append(f"Extracted subtitle {best_sub.name} ({len(cleaned_sub)} chars).")
                if mode == "full" or quality == "high":
                    sub_dir = out_dir / "subtitles"
                    sub_dir.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(best_sub, sub_dir / best_sub.name)

    # Fallback to agent-reach youtube read / subtitle if missing
    if platform == "youtube" and (not res["title"] or not res["text_file"]):
        ar_meta = call_agent_reach(tools, ["youtube", "read", url], timeout=45, proxy=proxy)
        if ar_meta.get("ok") and ar_meta.get("items"):
            it = ar_meta["items"][0]
            res["title"] = res["title"] or str(it.get("title") or "")
            res["author"] = res["author"] or str(it.get("author") or "")
            if not res["text_file"] and it.get("text"):
                res["text_file"] = append_text_file(out_dir, "text.txt", it.get("text") or "")
            res["notes"].append("Fetched YouTube metadata via agent-reach fallback.")
    if platform == "youtube" and quality != "high" and not res["transcript_file"]:
        ar_sub = call_agent_reach(tools, ["youtube", "subtitle", url], timeout=60, proxy=proxy)
        if ar_sub.get("ok") and ar_sub.get("items"):
            sub_txt = (ar_sub["items"][0].get("text") or "").strip()
            if sub_txt:
                res["transcript_file"] = append_text_file(out_dir, "transcript.txt", sub_txt)
                res["notes"].append(f"Extracted YouTube subtitle via agent-reach fallback ({len(sub_txt)} chars).")

    # High-quality audio download + HQ ASR (never skips ASR in --quality high mode)
    need_high_audio = (quality == "high") and (transcribe != "never") and (mode != "media-only")
    hq_audio_done = False
    if need_high_audio:
        audio_dir = out_dir / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out_dir, prefix=f".tmp_{platform}_aud_") as atmp:
            atmp_dir = Path(atmp)
            aud_cmd = [
                ytdlp, "--no-warnings", "--no-playlist",
                "-f", "ba/b",
                "-o", str(atmp_dir / f"{platform}_audio.%(ext)s"),
            ]
            if ff_dir:
                aud_cmd.extend(["--ffmpeg-location", ff_dir])
            if proxy:
                aud_cmd.extend(["--proxy", proxy])
            aud_cmd.append(url)
            acode, aout, aerr = run_cmd(aud_cmd, timeout=600, proxy=proxy, extra_path=ff_dir)
            aud_files = [
                p for p in sorted(atmp_dir.glob(f"{platform}_audio.*"))
                if p.suffix.lower() in (AUDIO_EXTS | VIDEO_EXTS) and p.stat().st_size > 1000
            ]
            if acode == 0 and aud_files:
                aud_dest = audio_dir / aud_files[0].name
                shutil.move(str(aud_files[0]), str(aud_dest))
                res["audio"].append(str(aud_dest))
                res["notes"].append(f"Downloaded bestaudio stream: {aud_dest.name} ({aud_dest.stat().st_size / 1048576:.2f} MB).")
                tr = run_local_asr(
                    aud_dest, out_dir, "auto", tools, res["blockers"], res["notes"], platform,
                    quality="high", asr_engine=asr_engine, hotwords=hotwords, slice_minutes=slice_minutes, result_ref=res,
                )
                if tr:
                    res["transcript_file"] = str(tr)
                hq_audio_done = True
            else:
                res["blockers"].append(
                    make_blocker(
                        platform,
                        "BESTAUDIO_DOWNLOAD_FAILED",
                        f"yt-dlp bestaudio failed (exit {acode}): {(aerr or aout).strip()[:280]}",
                        "Check network/proxy/login state and retry.",
                    )
                )

    # Video download for keyframes and/or ASR (fast mode)
    need_keyframes = (mode != "text-only") and (keyframes > 0)
    need_video_keep = mode in {"full", "media-only"}
    need_asr = (not hq_audio_done) and (not need_high_audio) and ((transcribe == "always") or (transcribe == "auto" and not res["transcript_file"]))

    if need_keyframes or need_video_keep or (need_asr and mode != "text-only"):
        vid_dir = out_dir / "videos"
        vid_dir.mkdir(parents=True, exist_ok=True)
        keep_file = vid_dir / f"{platform}_video.mp4"
        with tempfile.TemporaryDirectory(dir=out_dir, prefix=f".tmp_{platform}_vid_") as vtmp:
            vtmp_dir = Path(vtmp)
            fmt = (
                "bv*[height<=720][vcodec^=avc1]+ba[acodec^=mp4a]/bv*[height<=720]+ba/b[height<=720]/b"
                if need_video_keep
                else "best[height<=480][ext=mp4]/worst[ext=mp4]/bv*[height<=480]+ba/b[height<=480]/b"
            )
            dl_cmd = [
                ytdlp, "--no-warnings", "--no-playlist",
                "--merge-output-format", "mp4",
                "-f", fmt,
                "-o", str(vtmp_dir / "clip.%(ext)s"),
            ]
            if ff_dir:
                dl_cmd.extend(["--ffmpeg-location", ff_dir])
            if proxy:
                dl_cmd.extend(["--proxy", proxy])
            dl_cmd.append(url)
            vcode, vout, verr = run_cmd(dl_cmd, timeout=240, proxy=proxy, extra_path=ff_dir)
            clips = [p for p in sorted(vtmp_dir.glob("clip.*")) if p.suffix.lower() in VIDEO_EXTS]
            if vcode == 0 and clips:
                clip = clips[0]
                shutil.move(str(clip), str(keep_file))
                if need_keyframes:
                    res["keyframes"] = extract_keyframes(tools, keep_file, out_dir, count=keyframes)
                    res["notes"].append(f"Extracted {len(res['keyframes'])} keyframes via ffmpeg.")
                if need_asr and mode != "media-only":
                    tr = run_local_asr(
                        keep_file, out_dir, "auto", tools, res["blockers"], res["notes"], platform,
                        quality=quality, asr_engine=asr_engine, hotwords=hotwords, slice_minutes=slice_minutes, result_ref=res,
                    )
                    if tr:
                        res["transcript_file"] = str(tr)
                if need_video_keep:
                    res["videos"].append(str(keep_file))
                else:
                    keep_file.unlink(missing_ok=True)
                    try:
                        vid_dir.rmdir()
                    except OSError:
                        pass
                    res["notes"].append("Removed temporary low-res clip after extracting keyframes (--mode auto).")
            else:
                res["notes"].append(f"Low-res video clip unavailable (exit {vcode}): {(verr or vout).strip()[:220]}")

    res["ok"] = bool(res["title"] or res["text_file"] or res["transcript_file"] or res["keyframes"] or res["videos"])
    if not res["ok"] and not res["blockers"]:
        res["blockers"].append(
            make_blocker(platform, "EXTRACT_FAILED", f"Could not extract content from {url}.", "Check URL availability and network.")
        )
    return res


# ---------------------------------------------------------------------------
# Platform 4: xhs (小红书 — image carousels + videos + comments)
# ---------------------------------------------------------------------------

def build_xhs_ego_script(url: str, video_save_path: str | None = None, audio_save_path: str | None = None) -> str:
    url_json = json.dumps(url, ensure_ascii=False)
    vid_json = json.dumps(video_save_path, ensure_ascii=False) if video_save_path else "null"
    aud_json = json.dumps(audio_save_path, ensure_ascii=False) if audio_save_path else "null"
    return f"""import fs from "node:fs/promises";

const URL_TARGET = {url_json};
const OUT_JSON = __OUT_JSON__;
const VIDEO_SAVE_PATH = {vid_json};
const AUDIO_SAVE_PATH = {aud_json};

const task = await createTaskSpace("social-ingest-xhs-" + Date.now());
const page = task.page("p1");
await page.goto(URL_TARGET, {{ waitUntil: "domcontentloaded", timeout: 45000 }});
try {{
  await page.waitForFunction(() => {{
    const nm = window.__INITIAL_STATE__?.note?.noteDetailMap;
    let hasDetail = false;
    if (nm) {{
      for (const k of Object.keys(nm)) {{
        const n = nm[k]?.note;
        if (n && (n.title || n.desc || (Array.isArray(n.imageList) && n.imageList.length > 0) || n.video)) {{
          hasDetail = true;
          break;
        }}
      }}
    }}
    const href = location.href || "";
    const txt = document.body?.innerText || "";
    const blocked = href.includes("/login") || href.includes("captcha") || (/扫码|安全验证|滑块|请先登录/.test(txt) && !hasDetail);
    return hasDetail || blocked;
  }}, undefined, {{ timeout: 20000 }});
}} catch {{}}
await page.waitForTimeout(2500);
try {{
  await page.evaluate(() => {{
    const v = document.querySelector("video");
    if (v && v.paused) v.play().catch(() => {{}});
    window.scrollBy(0, 800);
  }});
  await page.waitForTimeout(1500);
}} catch {{}}

const data = await page.evaluate((origUrl) => {{
  const state = window.__INITIAL_STATE__ || null;
  const noteMap = state?.note?.noteDetailMap || {{}};
  const ids = Object.keys(noteMap);
  let detail = null;
  for (const k of ids) {{
    const e = noteMap[k];
    if (e && e.note && (e.note.noteId || e.note.title || e.note.desc || (e.note.imageList && e.note.imageList.length) || e.note.video)) {{
      detail = e.note;
      break;
    }}
  }}

  const images = [];
  for (const img of (detail?.imageList || [])) {{
    const infoList = Array.isArray(img.infoList) ? img.infoList : [];
    const bestInfo = infoList.find(x => x.imageScene === "WB_DFT") || infoList[infoList.length - 1];
    const u = bestInfo?.url || img.urlDefault || img.urlPre || img.url || "";
    if (u) {{
      const norm = u.startsWith("//") ? "https:" + u : u.replace(/^http:\\/\\//, "https://");
      if (!images.includes(norm)) images.push(norm);
    }}
  }}

  const pushVid = (u, arr) => {{
    if (!u || typeof u !== "string") return;
    const norm = u.startsWith("//") ? "https:" + u : u.replace(/^http:\\/\\//, "https://");
    if (!norm.startsWith("http") || norm.startsWith("blob:")) return;
    if (/\\.(?:jpg|jpeg|png|webp|gif|svg|js|css|wasm|ico)(?:\\?|$)/i.test(norm)) return;
    if (!arr.includes(norm)) arr.push(norm);
  }};

  const stream = detail?.video?.media?.stream || {{}};
  const videoCandidates = [];
  for (const codec of ["h264", "h265", "av1"]) {{
    for (const s of (Array.isArray(stream[codec]) ? stream[codec] : [])) {{
      const urls = [];
      if (s.masterUrl) pushVid(s.masterUrl, urls);
      for (const b of (s.backupUrls || [])) pushVid(b, urls);
      if (urls.length) {{
        videoCandidates.push({{ codec, height: Number(s.height || 0), avgBitrate: Number(s.avgBitrate || 0), urls }});
      }}
    }}
  }}
  videoCandidates.sort((a, b) => (b.height - a.height) || (b.avgBitrate - a.avgBitrate));

  const extraVideos = [];
  const originKey = detail?.video?.consumer?.originVideoKey || "";
  if (originKey) {{
    pushVid("https://sns-video-bd.xhscdn.com/" + originKey.replace(/^\\/+/, ""), extraVideos);
    pushVid("https://sns-video-hw.xhscdn.com/" + originKey.replace(/^\\/+/, ""), extraVideos);
  }}
  const walkVideo = (obj, depth) => {{
    if (!obj || depth > 8) return;
    if (typeof obj === "string") {{
      if (obj.includes("xhscdn.com") || obj.includes(".mp4")) pushVid(obj, extraVideos);
      return;
    }}
    if (typeof obj !== "object") return;
    for (const v of Object.values(obj)) walkVideo(v, depth + 1);
  }};
  if (detail?.video) walkVideo(detail.video, 0);

  const domVideos = [];
  for (const v of document.querySelectorAll("video")) {{
    pushVid(v.currentSrc || v.src || "", domVideos);
    for (const srcEl of v.querySelectorAll("source")) pushVid(srcEl.src || "", domVideos);
  }}
  try {{
    for (const entry of performance.getEntriesByType("resource")) {{
      const ru = entry.name || "";
      if (ru.includes("sns-video") || (ru.includes("xhscdn.com") && (ru.includes(".mp4") || ru.includes("stream") || ru.includes("video")))) {{
        pushVid(ru, extraVideos);
      }}
    }}
  }} catch {{}}

  const allVideoUrls = [];
  for (const c of videoCandidates) for (const u of c.urls) pushVid(u, allVideoUrls);
  for (const u of domVideos) pushVid(u, allVideoUrls);
  for (const u of extraVideos) pushVid(u, allVideoUrls);

  const tags = (detail?.tagList || []).map(t => t.name).filter(Boolean);
  const comments = [];
  for (const el of Array.from(document.querySelectorAll(".comment-item, .parent-comment")).slice(0, 25)) {{
    const author = el.querySelector(".author-wrapper .name, .name")?.innerText?.trim() || "";
    const text = el.querySelector(".content, .note-text")?.innerText?.trim() || "";
    const likes = el.querySelector(".like-wrapper .count, .count")?.innerText?.trim() || "";
    if (text) comments.push({{ author, text, likes }});
  }}

  const href = location.href || "";
  const bodyText = document.body?.innerText || "";
  const hasDetailContent = Boolean(detail && (detail.title || detail.desc || (detail.imageList && detail.imageList.length) || detail.video));
  const hasContent = Boolean(hasDetailContent || images.length || allVideoUrls.length);
  const blocked = !hasContent && (
    href.includes("/login") ||
    href.includes("captcha") ||
    Boolean(document.querySelector(".login-modal, .captcha-container, [class*='captcha']")) ||
    /安全验证|请先登录|登录后查看|滑块验证|当前笔记暂时无法浏览/.test(bodyText)
  );

  return {{
    originalUrl: origUrl,
    finalUrl: href,
    docTitle: document.title || "",
    noteId: detail?.noteId || detail?.id || "",
    noteType: detail?.type || "",
    title: detail?.title || "",
    desc: detail?.desc || "",
    author: detail?.user?.nickname || "",
    tags,
    images,
    videoUrls: allVideoUrls,
    comments,
    isLoginOrCaptcha: blocked,
  }};
}}, URL_TARGET);

let downloadedVideoPath = "";
let downloadedAudioPath = "";
if (!data.isLoginOrCaptcha && (data.videoUrls || []).length > 0) {{
  const allMedia = data.videoUrls || [];
  const isAudioTrack = (u) => /\\.m4a(?:\\?|$)|media-audio|audio-und/i.test(u);
  const isM4sVideo = (u) => /\\.m4s(?:\\?|$)/i.test(u);
  const audioCandidates = allMedia.filter(isAudioTrack);
  const mp4Candidates = allMedia.filter((u) => !isAudioTrack(u) && !isM4sVideo(u));
  const m4sCandidates = allMedia.filter(isM4sVideo);
  const orderedVideoCandidates = [...mp4Candidates, ...m4sCandidates];
  if (VIDEO_SAVE_PATH) {{
    for (const vu of orderedVideoCandidates) {{
      try {{
        const r = await page.fetch(vu, {{ saveAs: VIDEO_SAVE_PATH }});
        if (r && (r.ok || (r.status >= 200 && r.status < 300))) {{
          const st = await fs.stat(VIDEO_SAVE_PATH);
          if (st.size > 10000) {{
            downloadedVideoPath = VIDEO_SAVE_PATH;
            break;
          }}
        }}
      }} catch {{}}
    }}
  }}
  if (AUDIO_SAVE_PATH && audioCandidates.length > 0) {{
    for (const au of audioCandidates) {{
      try {{
        const r = await page.fetch(au, {{ saveAs: AUDIO_SAVE_PATH }});
        if (r && (r.ok || (r.status >= 200 && r.status < 300))) {{
          const st = await fs.stat(AUDIO_SAVE_PATH);
          if (st.size > 5000) {{
            downloadedAudioPath = AUDIO_SAVE_PATH;
            break;
          }}
        }}
      }} catch {{}}
    }}
  }}
}}

await fs.writeFile(OUT_JSON, JSON.stringify({{ taskSpaceId: task.spaceId, downloadedVideoPath, downloadedAudioPath, ...data }}, null, 2), "utf8");
if (!data.isLoginOrCaptcha) {{
  try {{ await task.finish({{ keep: [] }}); }} catch {{}}
}}
console.log(JSON.stringify({{ ok: true, taskSpaceId: task.spaceId, downloadedVideoPath, downloadedAudioPath }}));
"""


def unwrap_xhs_login_redirect(url: str) -> str:
    """Unwrap /login?redirectPath=... and normalize /discovery/item/<id> to /explore/<id> for desktop ego-browser."""
    parsed = urllib.parse.urlsplit(url)
    if "/login" in parsed.path.lower():
        qs = urllib.parse.parse_qs(parsed.query)
        rp = qs.get("redirectPath")
        if rp and rp[0]:
            unwrapped = urllib.parse.unquote(rp[0])
            if unwrapped.startswith("http://"):
                unwrapped = "https://" + unwrapped[len("http://"):]
            url = unwrapped
            parsed = urllib.parse.urlsplit(url)
    m = re.match(r"^/discovery/item/([0-9a-zA-Z]+)", parsed.path)
    if m and "xiaohongshu.com" in parsed.netloc.lower():
        note_id = m.group(1)
        qs = urllib.parse.parse_qs(parsed.query)
        keep = {}
        if qs.get("xsec_token"):
            keep["xsec_token"] = qs["xsec_token"][0]
        if qs.get("xsec_source"):
            keep["xsec_source"] = qs["xsec_source"][0]
        qstr = urllib.parse.urlencode(keep, safe="=")
        return f"https://www.xiaohongshu.com/explore/{note_id}" + (f"?{qstr}" if qstr else "")
    return url


def ingest_xhs(
    raw_input: str,
    url: str,
    out_dir: Path,
    mode: str,
    keyframes: int,
    transcribe: str,
    tools: dict[str, Any],
    quality: str = "fast",
    asr_engine: str = "auto",
    hotwords: str = "",
    slice_minutes: int = 18,
) -> dict[str, Any]:
    res = new_result("xhs", raw_input, url)
    resolved = resolve_redirect_url(url, proxy=None, mobile=False) if "xhslink" in url.lower() else url
    resolved = unwrap_xhs_login_redirect(resolved)
    res["resolved_url"] = resolved

    # Tier 1: agent-reach xiaohongshu read + comments (public/logged-in)
    ar_need_login = False
    ar_blocked = False
    ar_read = call_agent_reach(tools, ["xiaohongshu", "read", resolved], timeout=45, proxy=None)
    if ar_read.get("ok") and ar_read.get("items"):
        it = ar_read["items"][0]
        res["title"] = it.get("title") or ""
        res["author"] = it.get("author") or ""
        res["text_file"] = append_text_file(out_dir, "text.txt", it.get("text") or "")
        res["notes"].append(f"agent-reach xiaohongshu read ok (backend={ar_read.get('backend')}).")
    else:
        err_code = (ar_read.get("error") or {}).get("code", "")
        if err_code == "NEED_LOGIN":
            ar_need_login = True
        elif err_code == "PLATFORM_BLOCKED":
            ar_blocked = True

    comments: list[dict[str, Any]] = []
    if not ar_blocked and not ar_need_login:
        ar_cmt = call_agent_reach(tools, ["xiaohongshu", "comments", resolved, "--limit", "25"], timeout=45, proxy=None)
        if ar_cmt.get("ok") and ar_cmt.get("items"):
            for it in ar_cmt["items"]:
                comments.append({
                    "author": it.get("author") or "",
                    "text": it.get("text") or "",
                    "likes": (it.get("raw") or {}).get("likes") if isinstance(it.get("raw"), dict) else "",
                })

    # Tier 2: ego-browser logged-in extraction for full carousel images, video streams & DOM comments
    xhs_vid_dir = out_dir / "videos"
    xhs_aud_dir = out_dir / "audio"
    xhs_pre_mp4 = xhs_vid_dir / "xhs_video.mp4"
    xhs_pre_aud = xhs_aud_dir / "xhs_audio.m4a"
    if mode != "text-only":
        xhs_vid_dir.mkdir(parents=True, exist_ok=True)
        xhs_aud_dir.mkdir(parents=True, exist_ok=True)
    ego_ok, ego_data, ego_err = run_ego_script(
        tools,
        "xhs",
        build_xhs_ego_script(
            resolved,
            video_save_path=xhs_pre_mp4.as_posix() if mode != "text-only" else None,
            audio_save_path=xhs_pre_aud.as_posix() if mode != "text-only" else None,
        ),
        timeout=180,
    )
    if ego_ok:
        space_id = ego_data.get("taskSpaceId")
        if ego_data.get("isLoginOrCaptcha"):
            # Leave taskSpace open so user can verify if desired
            res["blockers"].append(
                make_blocker(
                    "xhs",
                    "NEED_LOGIN_OR_CAPTCHA",
                    f"Xiaohongshu requires login or CAPTCHA verification (ego-browser taskSpaceId={space_id}).",
                    "Complete login/verification manually in ego-browser or run `agent-reach login xiaohongshu`, then re-run.",
                )
            )
        else:
            res["resolved_url"] = ego_data.get("finalUrl") or res["resolved_url"]
            res["title"] = ego_data.get("title") or res["title"] or ego_data.get("docTitle") or ""
            res["author"] = ego_data.get("author") or res["author"]
            desc = (ego_data.get("desc") or "").strip()
            tags = ego_data.get("tags") or []
            if desc or tags or res["title"]:
                parts = [f"# {res['title']}", f"Author: {res['author']}", f"Note Type: {ego_data.get('noteType') or 'unknown'}"]
                if tags:
                    parts.append("Tags: " + " ".join(f"#{t}" for t in tags))
                if desc:
                    parts.append("\n" + desc)
                res["text_file"] = append_text_file(out_dir, "text.txt", "\n".join(parts))

            # Download carousel images
            img_urls = ego_data.get("images") or []
            if img_urls and mode != "text-only":
                img_dir = out_dir / "images"
                img_dir.mkdir(parents=True, exist_ok=True)
                for idx, iu in enumerate(img_urls, start=1):
                    dest = img_dir / f"img_{idx:02d}{guess_image_ext(iu, '.jpg')}"
                    if download_url_to_file(iu, dest, referer="https://www.xiaohongshu.com/", proxy=None):
                        res["images"].append(str(dest))
                if res["images"]:
                    res["notes"].append(f"Downloaded {len(res['images'])}/{len(img_urls)} XHS carousel images.")

            # Video stream download + separate DASH audio + keyframes + ASR
            v_urls = ego_data.get("videoUrls") or []
            dl_vid = ego_data.get("downloadedVideoPath") or ""
            dl_aud = ego_data.get("downloadedAudioPath") or ""
            if (ego_data.get("noteType") == "video" or v_urls or dl_vid or dl_aud) and mode != "text-only":
                vid_dir = out_dir / "videos"
                aud_dir = out_dir / "audio"
                vid_dir.mkdir(parents=True, exist_ok=True)
                note_id = sanitize_slug(ego_data.get("noteId") or "xhs_video", 24)
                mp4_path = vid_dir / f"xhs_{note_id}.mp4"
                aud_path = aud_dir / f"xhs_{note_id}_audio.m4a"
                if dl_vid and Path(dl_vid).exists() and Path(dl_vid).stat().st_size > 10000:
                    if Path(dl_vid).resolve() != mp4_path.resolve():
                        shutil.move(str(Path(dl_vid)), str(mp4_path))
                    res["videos"].append(str(mp4_path))
                else:
                    ordered_v = [u for u in v_urls if not re.search(r"\.m4a(?:\?|$)|\.m4s(?:\?|$)", u, re.I)] + [u for u in v_urls if re.search(r"\.m4s(?:\?|$)", u, re.I)]
                    for vu in ordered_v:
                        if download_url_to_file(vu, mp4_path, referer="https://www.xiaohongshu.com/", proxy=None, min_bytes=10000):
                            res["videos"].append(str(mp4_path))
                            break
                if dl_aud and Path(dl_aud).exists() and Path(dl_aud).stat().st_size > 5000:
                    aud_dir.mkdir(parents=True, exist_ok=True)
                    if Path(dl_aud).resolve() != aud_path.resolve():
                        shutil.move(str(Path(dl_aud)), str(aud_path))
                    res["audio"].append(str(aud_path))
                    res["notes"].append(f"Captured separate XHS DASH audio track: {aud_path.name}")
                else:
                    a_urls = [u for u in v_urls if re.search(r"\.m4a(?:\?|$)", u, re.I)]
                    for au in a_urls:
                        aud_dir.mkdir(parents=True, exist_ok=True)
                        if download_url_to_file(au, aud_path, referer="https://www.xiaohongshu.com/", proxy=None, min_bytes=5000):
                            res["audio"].append(str(aud_path))
                            res["notes"].append(f"Downloaded separate XHS DASH audio track: {aud_path.name}")
                            break
                if res["videos"]:
                    res["keyframes"] = extract_keyframes(tools, Path(res["videos"][0]), out_dir, count=keyframes)
                asr_source = Path(res["audio"][0]) if res["audio"] else (Path(res["videos"][0]) if res["videos"] else None)
                if asr_source and transcribe in {"auto", "always"} and mode != "media-only":
                    tr = run_local_asr(
                        asr_source, out_dir, "zh", tools, res["blockers"], res["notes"], "xhs",
                        quality=quality, asr_engine=asr_engine, hotwords=hotwords, slice_minutes=slice_minutes, result_ref=res,
                    )
                    if tr:
                        res["transcript_file"] = str(tr)
                elif not res["videos"] and not res["audio"] and tools.get("social_video_hub"):
                    res["notes"].append("Direct stream download failed; optional SOCIAL_TOOL_LAB_VIDEO_HUB fallback is available.")

            # Merge DOM comments
            if not comments and ego_data.get("comments"):
                comments = ego_data["comments"]
    else:
        res["notes"].append(f"ego-browser XHS extraction unavailable: {ego_err[:200]}")
        if ar_need_login or ar_blocked:
            res["blockers"].append(
                make_blocker(
                    "xhs",
                    "PLATFORM_BLOCKED" if ar_blocked else "NEED_LOGIN",
                    "Xiaohongshu requires login or verification.",
                    "Run `agent-reach login xiaohongshu` or verify in ego-browser.",
                )
            )

    if comments:
        c_path = write_comments_files(out_dir, comments)
        if c_path:
            res["comments_file"] = str(c_path)
            res["notes"].append(f"Saved {len(comments)} XHS comments.")

    # Reject generic XHS shell titles when no actual post content was retrieved
    generic_xhs_titles = {"小红书 - 你的生活兴趣社区", "小红书"}
    has_real_title = bool(res["title"] and res["title"].strip() not in generic_xhs_titles)
    has_real_content = bool(has_real_title or res["author"] or res["images"] or res["videos"])
    if not has_real_content and not res["blockers"]:
        res["blockers"].append(
            make_blocker(
                "xhs",
                "EMPTY_OR_LOGIN_WALL",
                f"XHS page loaded without note content (title={res['title']!r}, url={res['resolved_url']}).",
                "Ensure ego-browser default profile is logged into xiaohongshu.com, then re-run.",
            )
        )
    res["ok"] = has_real_content
    return res


# ---------------------------------------------------------------------------
# Platform 5: douyin (抖音 — share link redirect + yt-dlp + ego-browser)
# ---------------------------------------------------------------------------

def extract_douyin_aweme_id(url: str) -> str:
    m = re.search(r"/(?:video|note)/(\d+)", url)
    if m:
        return m.group(1)
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    if q.get("modal_id"):
        return q["modal_id"][0]
    return ""


def build_douyin_ego_script(
    url: str,
    video_save_path: str | None = None,
    audio_save_path: str | None = None,
    shot_save_path: str | None = None,
) -> str:
    url_json = json.dumps(url, ensure_ascii=False)
    vid_json = json.dumps(video_save_path, ensure_ascii=False) if video_save_path else "null"
    aud_json = json.dumps(audio_save_path, ensure_ascii=False) if audio_save_path else "null"
    shot_json = json.dumps(shot_save_path, ensure_ascii=False) if shot_save_path else "null"
    return f"""import fs from "node:fs/promises";

const URL_TARGET = {url_json};
const OUT_JSON = __OUT_JSON__;
const VIDEO_SAVE_PATH = {vid_json};
const AUDIO_SAVE_PATH = {aud_json};
const SHOT_SAVE_PATH = {shot_json};

const task = await createTaskSpace("social-ingest-douyin-" + Date.now());
const page = task.page("p1");

await page.goto(URL_TARGET, {{ waitUntil: "domcontentloaded", timeout: 45000 }});
try {{
  await page.waitForFunction(() => {{
    const href = location.href || "";
    const txt = document.body?.innerText || "";
    const hasDesc = Boolean(document.querySelector('[data-e2e="detail-video-info"], [data-e2e="video-desc"], h1'));
    const hasVideo = Boolean(document.querySelector('video[src], video source[src], video'));
    const hasNoteImg = document.querySelectorAll('.swiper-slide img, [class*="slider"] img, [class*="note"] img').length > 0;
    const blocked = href.includes("verify_center") || href.includes("captcha") || /拖动滑块|安全验证/.test(txt);
    return hasDesc || hasVideo || hasNoteImg || blocked;
  }}, undefined, {{ timeout: 15000 }});
}} catch {{}}
await page.waitForTimeout(3500);

const data = await page.evaluate(() => {{
  const href = location.href || "";
  const bodyText = document.body?.innerText || "";
  const titleEl = document.querySelector('[data-e2e="detail-video-info"] h1, [data-e2e="video-desc"], h1');
  let desc = titleEl?.innerText?.trim() || document.querySelector('meta[name="description"]')?.content || "";
  let author = document.querySelector('[data-e2e="video-author-name"], [data-e2e="user-info"] a')?.innerText?.trim() || "";
  const images = [];
  const domVideos = [];
  const capturedVideos = [];

  const pushVideo = (u, arr) => {{
    if (!u || typeof u !== "string") return;
    const norm = u.startsWith("//") ? "https:" + u : u;
    if (!norm.startsWith("http") || norm.startsWith("blob:")) return;
    if (/\\.(?:jpg|jpeg|png|webp|gif|svg|js|css|wasm|ico)(?:\\?|$)/i.test(norm)) return;
    if (!arr.includes(norm)) arr.push(norm);
  }};

  // 1. Inspect DOM <video> and <source>
  for (const v of document.querySelectorAll("video")) {{
    pushVideo(v.currentSrc || v.src || "", domVideos);
    for (const srcEl of v.querySelectorAll("source")) {{
      pushVideo(srcEl.src || "", domVideos);
    }}
  }}

  // 2. Inspect PerformanceResourceTiming entries (ego-browser has no Playwright page.on)
  try {{
    for (const entry of performance.getEntriesByType("resource")) {{
      const ru = entry.name || "";
      if (
        ru.includes("douyinvod.com") ||
        ru.includes("video_mp4") ||
        ru.includes("/aweme/v1/play") ||
        (ru.includes("zjcdn.com") && (ru.includes("video") || ru.includes(".mp4"))) ||
        (ru.includes("bytevcloud") && ru.includes("mp4"))
      ) {{
        pushVideo(ru, capturedVideos);
      }}
    }}
  }} catch {{}}

  // 3. Inspect embedded RENDER_DATA if present
  try {{
    const rdEl = document.getElementById("RENDER_DATA");
    if (rdEl && rdEl.textContent) {{
      const decoded = decodeURIComponent(rdEl.textContent);
      const parsed = JSON.parse(decoded);
      const walk = (obj, depth) => {{
        if (!obj || typeof obj !== "object" || depth > 8) return;
        if (obj.awemeDetail || obj.aweme_detail) {{
          const d = obj.awemeDetail || obj.aweme_detail;
          if (!desc && d.desc) desc = String(d.desc);
          if (!author && d.authorInfo?.nickname) author = String(d.authorInfo.nickname);
          if (!author && d.author?.nickname) author = String(d.author.nickname);
          const playUrls = d.video?.playApi ? [d.video.playApi] : [];
          for (const u of (d.video?.playAddr || d.video?.play_addr?.url_list || [])) {{
            if (typeof u === "string") playUrls.push(u);
            else if (u?.src) playUrls.push(u.src);
          }}
          for (const u of playUrls) pushVideo(u, capturedVideos);
          for (const im of (d.images || [])) {{
            const iu = im?.urlList?.[0] || im?.url_list?.[0] || "";
            if (iu && iu.startsWith("http") && !images.includes(iu)) images.push(iu);
          }}
        }}
        for (const v of Object.values(obj)) {{
          if (v && typeof v === "object") walk(v, depth + 1);
        }}
      }};
      walk(parsed, 0);
    }}
  }} catch {{}}

  // 4. Inspect note/carousel images in DOM
  for (const img of document.querySelectorAll('.swiper-slide img, [class*="slider"] img, [class*="note"] img, [data-e2e*="note"] img')) {{
    const s = img.currentSrc || img.src || "";
    const w = img.naturalWidth || img.width || 0;
    if (s && s.startsWith("http") && !s.includes("avatar") && (w === 0 || w >= 200) && !images.includes(s)) {{
      images.push(s);
    }}
  }}

  const tags = Array.from(desc.matchAll(/#([^\\s#]+)/g)).map(m => m[1]);
  const comments = [];
  for (const el of Array.from(document.querySelectorAll('[data-e2e="comment-item"]')).slice(0, 25)) {{
    const cAuthor = el.querySelector('[data-e2e="comment-user-name"], a')?.innerText?.trim() || "";
    const cText = el.querySelector('[data-e2e="comment-text"], p')?.innerText?.trim() || el.innerText?.trim().slice(0, 300) || "";
    if (cText) comments.push({{ author: cAuthor, text: cText }});
  }}
  const blocked = (
    href.includes("verify_center") ||
    href.includes("captcha") ||
    Boolean(document.querySelector('#captcha_container, [class*="captcha-verify"]')) ||
    (/验证码|安全验证|拖动滑块|请先登录/.test(bodyText) && !desc && domVideos.length === 0 && capturedVideos.length === 0 && images.length === 0)
  );
  return {{
    finalUrl: href,
    docTitle: document.title || "",
    desc,
    author,
    tags,
    images,
    domVideos,
    capturedVideos,
    comments,
    isLoginOrCaptcha: blocked,
  }};
}});

let downloadedVideoPath = "";
let downloadedAudioPath = "";
if (!data.isLoginOrCaptcha && SHOT_SAVE_PATH) {{
  try {{
    await page.screenshot({{ path: SHOT_SAVE_PATH }});
  }} catch {{}}
}}
if (!data.isLoginOrCaptcha) {{
  const allMedia = [...(data.domVideos || []), ...(data.capturedVideos || [])];
  const isAudioTrack = (u) => /media-audio|audio-und|audio_mp4|\\.m4a(?:\\?|$)/i.test(u);
  const audioCandidates = allMedia.filter(isAudioTrack);
  const videoCandidates = allMedia.filter((u) => !isAudioTrack(u));
  if (VIDEO_SAVE_PATH) {{
    for (const vu of (videoCandidates.length ? videoCandidates : allMedia)) {{
      try {{
        const r = await page.fetch(vu, {{ saveAs: VIDEO_SAVE_PATH }});
        if (r && (r.ok || (r.status >= 200 && r.status < 300))) {{
          const st = await fs.stat(VIDEO_SAVE_PATH);
          if (st.size > 10000) {{
            downloadedVideoPath = VIDEO_SAVE_PATH;
            break;
          }}
        }}
      }} catch {{}}
    }}
  }}
  if (AUDIO_SAVE_PATH && audioCandidates.length > 0) {{
    for (const au of audioCandidates) {{
      try {{
        const r = await page.fetch(au, {{ saveAs: AUDIO_SAVE_PATH }});
        if (r && (r.ok || (r.status >= 200 && r.status < 300))) {{
          const st = await fs.stat(AUDIO_SAVE_PATH);
          if (st.size > 5000) {{
            downloadedAudioPath = AUDIO_SAVE_PATH;
            break;
          }}
        }}
      }} catch {{}}
    }}
  }}
}}

await fs.writeFile(OUT_JSON, JSON.stringify({{ taskSpaceId: task.spaceId, downloadedVideoPath, downloadedAudioPath, ...data }}, null, 2), "utf8");
if (!data.isLoginOrCaptcha) {{
  try {{ await task.finish({{ keep: [] }}); }} catch {{}}
}}
console.log(JSON.stringify({{ ok: true, taskSpaceId: task.spaceId, downloadedVideoPath, downloadedAudioPath }}));
"""


def ingest_douyin(
    raw_input: str,
    url: str,
    out_dir: Path,
    mode: str,
    keyframes: int,
    transcribe: str,
    tools: dict[str, Any],
    quality: str = "fast",
    asr_engine: str = "auto",
    hotwords: str = "",
    slice_minutes: int = 18,
) -> dict[str, Any]:
    res = new_result("douyin", raw_input, url)
    resolved = resolve_redirect_url(url, proxy=None, mobile=True)
    aweme_id = extract_douyin_aweme_id(resolved) or extract_douyin_aweme_id(url)
    if aweme_id and "douyin.com" in resolved and f"/{aweme_id}" not in resolved:
        resolved = f"https://www.douyin.com/video/{aweme_id}"
    res["resolved_url"] = resolved

    # Tier 1: yt-dlp (no cookies by default)
    ytdlp = tools.get("ytdlp")
    if ytdlp and mode != "text-only":
        vid_dir = out_dir / "videos"
        vid_dir.mkdir(parents=True, exist_ok=True)
        out_tmpl = str(vid_dir / f"douyin_{aweme_id or 'item'}.%(ext)s")
        code, out, err = run_cmd(
            [ytdlp, "--no-warnings", "--no-playlist", "--write-info-json", "-o", out_tmpl, resolved],
            timeout=90,
            proxy=None,
            extra_path=tools.get("ffmpeg_dir"),
        )
        vids = [p for p in sorted(vid_dir.glob("douyin_*")) if p.suffix.lower() in VIDEO_EXTS]
        if code == 0 and vids:
            vp = vids[0]
            res["videos"].append(str(vp))
            infos = sorted(vid_dir.glob("douyin_*.info.json"))
            if infos:
                try:
                    meta = json.loads(infos[0].read_text(encoding="utf-8", errors="replace"))
                    res["title"] = str(meta.get("title") or "")
                    res["author"] = str(meta.get("uploader") or "")
                    res["text_file"] = append_text_file(out_dir, "text.txt", str(meta.get("description") or res["title"]))
                except Exception:
                    pass
            res["keyframes"] = extract_keyframes(tools, vp, out_dir, count=keyframes)
            if transcribe in {"auto", "always"} and mode != "media-only":
                tr = run_local_asr(
                    vp, out_dir, "zh", tools, res["blockers"], res["notes"], "douyin",
                    quality=quality, asr_engine=asr_engine, hotwords=hotwords, slice_minutes=slice_minutes, result_ref=res,
                )
                if tr:
                    res["transcript_file"] = str(tr)
            res["ok"] = True
            res["notes"].append("Downloaded Douyin video via yt-dlp.")
            return res
        else:
            res["notes"].append(f"yt-dlp Douyin tier-1 skipped/failed (exit {code}): {(err or out).strip()[:220]}")

    # Tier 2: ego-browser logged-in session
    shot_dest = out_dir / "images" / "page_capture.png"
    vid_dir = out_dir / "videos"
    aud_dir = out_dir / "audio"
    mp4_path = vid_dir / f"douyin_{aweme_id or 'item'}.mp4"
    aud_path = aud_dir / f"douyin_{aweme_id or 'item'}_audio.m4a"
    if mode != "text-only":
        shot_dest.parent.mkdir(parents=True, exist_ok=True)
        vid_dir.mkdir(parents=True, exist_ok=True)
        aud_dir.mkdir(parents=True, exist_ok=True)
    ego_ok, ego_data, ego_err = run_ego_script(
        tools,
        "douyin",
        build_douyin_ego_script(
            resolved,
            video_save_path=mp4_path.as_posix() if mode != "text-only" else None,
            audio_save_path=aud_path.as_posix() if mode != "text-only" else None,
            shot_save_path=shot_dest.as_posix() if mode != "text-only" else None,
        ),
        timeout=180,
    )
    if not ego_ok:
        res["blockers"].append(
            make_blocker(
                "douyin",
                "EGO_FAILED",
                f"Douyin extraction failed via yt-dlp and ego-browser: {ego_err[:240]}",
                "Open the Douyin link manually in ego-browser and ensure session is valid.",
            )
        )
        return res

    space_id = ego_data.get("taskSpaceId")
    if ego_data.get("isLoginOrCaptcha"):
        res["blockers"].append(
            make_blocker(
                "douyin",
                "NEED_LOGIN_OR_CAPTCHA",
                f"Douyin showed a login or CAPTCHA verification wall (ego-browser taskSpaceId={space_id}).",
                "Complete verification manually in ego-browser without automation, then re-run.",
            )
        )
        return res

    if shot_dest.exists() and shot_dest.stat().st_size > 1000:
        res["images"].append(str(shot_dest))

    res["resolved_url"] = ego_data.get("finalUrl") or res["resolved_url"]
    res["title"] = (ego_data.get("desc") or ego_data.get("docTitle") or "").splitlines()[0][:100]
    res["author"] = ego_data.get("author") or ""
    tags = ego_data.get("tags") or []
    parts = [f"# {res['title']}", f"Author: {res['author']}"]
    if tags:
        parts.append("Hashtags: " + " ".join(f"#{t}" for t in tags))
    if ego_data.get("desc"):
        parts.append("\n" + ego_data["desc"])
    res["text_file"] = append_text_file(out_dir, "text.txt", "\n".join(parts))

    if ego_data.get("comments"):
        cp = write_comments_files(out_dir, ego_data["comments"])
        if cp:
            res["comments_file"] = str(cp)

    if mode != "text-only":
        img_urls = ego_data.get("images") or []
        if img_urls:
            img_dir = out_dir / "images"
            img_dir.mkdir(parents=True, exist_ok=True)
            for idx, iu in enumerate(img_urls, start=1):
                dest = img_dir / f"img_{idx:02d}{guess_image_ext(iu, '.jpg')}"
                if download_url_to_file(iu, dest, referer="https://www.douyin.com/", proxy=None):
                    res["images"].append(str(dest))

        dl_vid = ego_data.get("downloadedVideoPath") or ""
        if dl_vid and Path(dl_vid).exists() and Path(dl_vid).stat().st_size > 10000:
            res["videos"].append(str(Path(dl_vid)))
        else:
            v_urls = [u for u in ((ego_data.get("domVideos") or []) + (ego_data.get("capturedVideos") or [])) if "media-audio" not in u.lower()]
            if v_urls:
                for vu in v_urls:
                    if download_url_to_file(vu, mp4_path, referer="https://www.douyin.com/", proxy=None, min_bytes=10000):
                        res["videos"].append(str(mp4_path))
                        break

        dl_aud = ego_data.get("downloadedAudioPath") or ""
        if dl_aud and Path(dl_aud).exists() and Path(dl_aud).stat().st_size > 5000:
            res["audio"].append(str(Path(dl_aud)))
            res["notes"].append(f"Captured separate Douyin DASH audio track: {Path(dl_aud).name}")
        else:
            a_urls = [u for u in (ego_data.get("capturedVideos") or []) if "media-audio" in u.lower() or "audio-und" in u.lower()]
            for au in a_urls:
                if download_url_to_file(au, aud_path, referer="https://www.douyin.com/", proxy=None, min_bytes=5000):
                    res["audio"].append(str(aud_path))
                    res["notes"].append(f"Downloaded separate Douyin DASH audio track: {aud_path.name}")
                    break

        if res["videos"]:
            res["keyframes"] = extract_keyframes(tools, Path(res["videos"][0]), out_dir, count=keyframes)
        asr_source = Path(res["audio"][0]) if res["audio"] else (Path(res["videos"][0]) if res["videos"] else None)
        if asr_source and transcribe in {"auto", "always"} and mode != "media-only":
            tr = run_local_asr(
                asr_source, out_dir, "zh", tools, res["blockers"], res["notes"], "douyin",
                quality=quality, asr_engine=asr_engine, hotwords=hotwords, slice_minutes=slice_minutes, result_ref=res,
            )
            if tr:
                res["transcript_file"] = str(tr)

    generic_douyin_titles = {"抖音-记录美好生活", "抖音", "验证码中间页"}
    has_real_title = bool(res["title"] and res["title"].strip() not in generic_douyin_titles)
    res["ok"] = bool(has_real_title or res["author"] or res["images"] or res["videos"] or res["transcript_file"])
    return res


# ---------------------------------------------------------------------------
# Platform 6: x (X/Twitter)
# ---------------------------------------------------------------------------

def parse_tweet_url(url: str) -> tuple[str | None, str | None]:
    m = re.search(r"(?:x|twitter|fxtwitter|vxtwitter)\.com/([^/]+)/status/(\d+)", url, re.IGNORECASE)
    if m:
        return m.group(1), m.group(2)
    m2 = re.search(r"/status/(\d+)", url)
    if m2:
        return "i", m2.group(1)
    return None, None


def ingest_x(
    raw_input: str,
    url: str,
    out_dir: Path,
    mode: str,
    keyframes: int,
    transcribe: str,
    tools: dict[str, Any],
    quality: str = "fast",
    asr_engine: str = "auto",
    hotwords: str = "",
    slice_minutes: int = 18,
) -> dict[str, Any]:
    res = new_result("x", raw_input, url)
    proxy = tools.get("proxy")
    user, tweet_id = parse_tweet_url(url)

    # Tier 1: agent-reach twitter thread (if logged in)
    ar = call_agent_reach(tools, ["twitter", "thread", url], timeout=45, proxy=proxy)
    if ar.get("ok") and ar.get("items"):
        items = ar["items"]
        main_it = items[0]
        res["title"] = main_it.get("title") or (main_it.get("text") or "")[:80]
        res["author"] = main_it.get("author") or (user or "")
        res["text_file"] = append_text_file(out_dir, "text.txt", main_it.get("text") or "")
        if len(items) > 1:
            cmts = [{"author": x.get("author") or "", "text": x.get("text") or ""} for x in items[1:]]
            cp = write_comments_files(out_dir, cmts)
            if cp:
                res["comments_file"] = str(cp)
        res["ok"] = True
        res["notes"].append(f"Fetched X thread via agent-reach ({len(items)} items).")
        return res

    # Tier 2: Public fxtwitter / vxtwitter JSON API (zero-login public tweets)
    if tweet_id:
        for api_base in ("https://api.fxtwitter.com", "https://api.vxtwitter.com"):
            api_url = f"{api_base}/{user or 'i'}/status/{tweet_id}"
            try:
                raw, _ = http_get_text(api_url, headers={"User-Agent": "social-ingest/1.0"}, proxy=proxy, timeout=20)
                data = json.loads(raw)
            except Exception as exc:
                res["notes"].append(f"{api_base} failed: {str(exc)[:140]}")
                continue

            tw = data.get("tweet") if isinstance(data.get("tweet"), dict) else data
            text = str(tw.get("text") or "").strip()
            if not text and not tw.get("media"):
                continue

            author_obj = tw.get("author") if isinstance(tw.get("author"), dict) else {}
            author_handle = author_obj.get("screen_name") or tw.get("user_screen_name") or user or ""
            author_name = author_obj.get("name") or tw.get("user_name") or ""
            res["author"] = f"@{author_handle}" if author_handle else author_name
            res["title"] = f"{author_name or author_handle}: {text[:70]}".strip(": ")
            res["resolved_url"] = f"https://x.com/{author_handle or 'i'}/status/{tweet_id}"

            parts = [
                f"# {author_name} ({res['author']})",
                f"URL: {res['resolved_url']}",
                f"Created: {tw.get('created_at') or tw.get('date') or ''}",
                f"Stats: likes={tw.get('likes')}, retweets={tw.get('retweets')}, replies={tw.get('replies')}, views={tw.get('views')}",
                "",
                text,
            ]
            quote = tw.get("quote") if isinstance(tw.get("quote"), dict) else None
            if quote and quote.get("text"):
                q_author = (quote.get("author") or {}).get("screen_name", "")
                parts.append(f"\n> Quoted @{q_author}:\n> {quote['text']}")
            res["text_file"] = append_text_file(out_dir, "text.txt", "\n".join(parts))

            # Download attached photos/videos
            if mode != "text-only":
                img_urls: list[str] = []
                vid_urls: list[str] = []
                media = tw.get("media")
                if isinstance(media, dict):
                    for p in media.get("photos") or []:
                        if p.get("url"):
                            img_urls.append(p["url"])
                    for v in media.get("videos") or []:
                        if v.get("url"):
                            vid_urls.append(v["url"])
                elif isinstance(tw.get("media_extended"), list):
                    for m in tw["media_extended"]:
                        if m.get("type") == "image" and m.get("url"):
                            img_urls.append(m["url"])
                        elif m.get("type") in {"video", "gif"} and m.get("url"):
                            vid_urls.append(m["url"])

                if img_urls:
                    img_dir = out_dir / "images"
                    img_dir.mkdir(parents=True, exist_ok=True)
                    for idx, iu in enumerate(img_urls, start=1):
                        dest = img_dir / f"img_{idx:02d}{guess_image_ext(iu, '.jpg')}"
                        if download_url_to_file(iu, dest, proxy=proxy):
                            res["images"].append(str(dest))
                if vid_urls:
                    vid_dir = out_dir / "videos"
                    vid_dir.mkdir(parents=True, exist_ok=True)
                    vp = vid_dir / f"x_{tweet_id}.mp4"
                    if download_url_to_file(vid_urls[0], vp, proxy=proxy, min_bytes=5000):
                        res["videos"].append(str(vp))
                        res["keyframes"] = extract_keyframes(tools, vp, out_dir, count=keyframes)
                        if transcribe in {"auto", "always"} and mode != "media-only":
                            tr = run_local_asr(
                                vp, out_dir, "auto", tools, res["blockers"], res["notes"], "x",
                                quality=quality, asr_engine=asr_engine, hotwords=hotwords, slice_minutes=slice_minutes, result_ref=res,
                            )
                            if tr:
                                res["transcript_file"] = str(tr)

            res["ok"] = True
            res["notes"].append(f"Fetched public tweet via {api_base}.")
            return res

    # Tier 3: agent-reach web read fallback
    ar_web = call_agent_reach(tools, ["web", "read", url], timeout=45, proxy=proxy)
    if ar_web.get("ok") and ar_web.get("items"):
        it = ar_web["items"][0]
        body = (it.get("text") or "").strip()
        if body:
            res["title"] = it.get("title") or url
            res["text_file"] = append_text_file(out_dir, "text.txt", body)
            res["ok"] = True
            res["notes"].append("Fetched X page via agent-reach web read fallback.")
            return res

    res["blockers"].append(
        make_blocker(
            "x",
            "NEED_LOGIN",
            "Could not extract full X/Twitter content publicly.",
            "Run `agent-reach login twitter` to enable full thread & reply access.",
        )
    )
    return res


# ---------------------------------------------------------------------------
# Platform 7: reddit
# ---------------------------------------------------------------------------

def _is_reddit_block_page(text: str) -> bool:
    low = (text or "").lower()
    markers = (
        "blocked by network security",
        "log in to your reddit account",
        "whoa there, pardner",
        "you must be logged in to view",
        "file a ticket below and we'll look into it",
    )
    return any(m in low for m in markers)


def ingest_reddit(
    raw_input: str,
    url: str,
    out_dir: Path,
    mode: str,
    tools: dict[str, Any],
) -> dict[str, Any]:
    res = new_result("reddit", raw_input, url)
    proxy = tools.get("proxy")
    saw_block_page = False

    # Tier 1: agent-reach reddit read
    ar = call_agent_reach(tools, ["reddit", "read", url], timeout=45, proxy=proxy)
    if ar.get("ok") and ar.get("items"):
        it = ar["items"][0]
        txt = (it.get("text") or "").strip()
        if txt and _is_reddit_block_page(txt):
            saw_block_page = True
            res["notes"].append("agent-reach reddit read hit Reddit network-security/login wall (ignored as content).")
        elif txt:
            res["title"] = it.get("title") or ""
            res["author"] = it.get("author") or ""
            res["text_file"] = append_text_file(out_dir, "text.txt", txt)
            res["notes"].append(f"Fetched Reddit post via agent-reach (backend={ar.get('backend')}).")

    # Tier 2: Public Reddit .json endpoint (gives structured post + media + top comments)
    parts = urllib.parse.urlsplit(url)
    clean_base = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))
    if "redd.it" in parts.netloc.lower():
        clean_base = resolve_redirect_url(url, proxy=proxy).split("?")[0].rstrip("/")
    json_url = f"{clean_base}.json?limit=25&raw_json=1"
    try:
        raw, final_url = http_get_text(
            json_url,
            headers={"User-Agent": "social-ingest/1.0 (read-only research tool)"},
            proxy=proxy,
            timeout=25,
        )
        payload = json.loads(raw)
        if isinstance(payload, list) and payload:
            post = payload[0]["data"]["children"][0]["data"]
            res["resolved_url"] = f"https://www.reddit.com{post.get('permalink', '')}"
            res["title"] = post.get("title") or res["title"]
            res["author"] = f"u/{post.get('author')}" if post.get("author") else res["author"]
            body_parts = [
                f"# {res['title']}",
                f"Subreddit: r/{post.get('subreddit', '')} | Author: {res['author']}",
                f"Score: {post.get('score', 0)} | Comments: {post.get('num_comments', 0)} | Link: {post.get('url', '')}",
                "",
                str(post.get("selftext") or "").strip(),
            ]
            res["text_file"] = append_text_file(out_dir, "text.txt", "\n".join(body_parts))

            # Comments
            comments: list[dict[str, Any]] = []
            if len(payload) > 1:
                for ch in (payload[1].get("data") or {}).get("children") or []:
                    if ch.get("kind") != "t1":
                        continue
                    cd = ch.get("data") or {}
                    cbody = (cd.get("body") or "").strip()
                    if cbody and cbody not in {"[deleted]", "[removed]"}:
                        comments.append({
                            "author": cd.get("author") or "",
                            "likes": cd.get("score"),
                            "text": cbody,
                        })
            if comments:
                cp = write_comments_files(out_dir, comments[:25])
                if cp:
                    res["comments_file"] = str(cp)

            # Images
            if mode != "text-only":
                img_urls: list[str] = []
                purl = str(post.get("url") or "")
                if any(purl.lower().split("?")[0].endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif")):
                    img_urls.append(purl)
                meta_media = post.get("media_metadata") or {}
                for _, item_m in meta_media.items():
                    s_url = ((item_m or {}).get("s") or {}).get("u") or ""
                    if s_url and s_url not in img_urls:
                        img_urls.append(s_url)
                if not img_urls:
                    preview_imgs = ((post.get("preview") or {}).get("images") or [])
                    if preview_imgs:
                        src_u = ((preview_imgs[0].get("source") or {}).get("url") or "")
                        if src_u:
                            img_urls.append(src_u)
                if img_urls:
                    img_dir = out_dir / "images"
                    img_dir.mkdir(parents=True, exist_ok=True)
                    for idx, iu in enumerate(img_urls[:10], start=1):
                        dest = img_dir / f"img_{idx:02d}{guess_image_ext(iu, '.jpg')}"
                        if download_url_to_file(iu, dest, proxy=proxy):
                            res["images"].append(str(dest))

            res["ok"] = True
            res["notes"].append(f"Fetched Reddit JSON (comments={len(comments)}, images={len(res['images'])}).")
            return res
    except Exception as exc:
        res["notes"].append(f"Reddit .json fallback failed: {str(exc)[:180]}")

    # Tier 3: agent-reach web read fallback
    if not res["text_file"]:
        ar_web = call_agent_reach(tools, ["web", "read", url], timeout=45, proxy=proxy)
        if ar_web.get("ok") and ar_web.get("items"):
            it = ar_web["items"][0]
            txt = (it.get("text") or "").strip()
            if txt and _is_reddit_block_page(txt):
                saw_block_page = True
                res["notes"].append("agent-reach web read also hit Reddit network-security/login wall.")
            elif txt:
                res["title"] = res["title"] or it.get("title") or url
                res["text_file"] = append_text_file(out_dir, "text.txt", txt)
                res["notes"].append("Fetched Reddit post via agent-reach web read fallback.")

    res["ok"] = bool(res["text_file"])
    if not res["ok"]:
        res["blockers"].append(
            make_blocker(
                "reddit",
                "PLATFORM_BLOCKED" if saw_block_page else "ACCESS_BLOCKED",
                (
                    f"Reddit blocked unauthenticated access (network security / login wall) for {url}."
                    if saw_block_page
                    else f"Could not fetch Reddit post {url}."
                ),
                "Install OpenCLI Chrome extension in Agent Reach profile (`agent-reach add reddit`) and run `agent-reach login reddit`, or inspect manually in ego-browser.",
            )
        )
    return res


# ---------------------------------------------------------------------------
# Platform 8: ig (delegate to social_video_hub.py)
# ---------------------------------------------------------------------------

def ingest_ig(
    raw_input: str,
    url: str,
    out_dir: Path,
    mode: str,
    keyframes: int,
    transcribe: str,
    tools: dict[str, Any],
    quality: str = "fast",
    asr_engine: str = "auto",
    hotwords: str = "",
    slice_minutes: int = 18,
) -> dict[str, Any]:
    res = new_result("ig", raw_input, url)
    hub = tools.get("social_video_hub")
    if not hub:
        res["blockers"].append(
            make_blocker("ig", "MISSING_TOOL", "Optional social_video_hub.py (SOCIAL_TOOL_LAB_VIDEO_HUB) not configured.", "Configure SOCIAL_TOOL_LAB_VIDEO_HUB or use `agent-reach login instagram`.")
        )
        return res

    runner = tools.get("asr_python") or tools["python"]
    vid_dir = out_dir / "videos"
    vid_dir.mkdir(parents=True, exist_ok=True)
    cmd = [runner, hub, url, "--platform", "ig", "--mode", "download", "--out-media", str(vid_dir)]
    if tools.get("proxy"):
        cmd.extend(["--proxy", tools["proxy"]])
    code, out, err = run_cmd(cmd, timeout=240, proxy=tools.get("proxy"), extra_path=tools.get("ffmpeg_dir"))
    marker = "=== SUMMARY_JSON ==="
    if code == 0 and marker in out:
        try:
            payload = json.loads(out.split(marker, 1)[1].strip())
            row = (payload.get("results") or [{}])[0]
            res["title"] = str(row.get("title") or "")
            res["author"] = str(row.get("uploader") or "")
            for mf in row.get("media_files") or []:
                mp = Path(mf)
                if mp.exists():
                    if mp.suffix.lower() in IMAGE_EXTS:
                        img_dir = out_dir / "images"
                        img_dir.mkdir(parents=True, exist_ok=True)
                        dest = img_dir / mp.name
                        shutil.move(str(mp), str(dest))
                        res["images"].append(str(dest))
                    elif mp.suffix.lower() in VIDEO_EXTS:
                        res["videos"].append(str(mp))
            cap_path = row.get("caption")
            if cap_path and Path(cap_path).exists():
                cap_txt = Path(cap_path).read_text(encoding="utf-8", errors="replace")
                res["text_file"] = append_text_file(out_dir, "text.txt", cap_txt)
            if res["videos"] and mode != "text-only":
                res["keyframes"] = extract_keyframes(tools, Path(res["videos"][0]), out_dir, count=keyframes)
                if transcribe in {"auto", "always"} and mode != "media-only":
                    tr = run_local_asr(
                        Path(res["videos"][0]), out_dir, "auto", tools, res["blockers"], res["notes"], "ig",
                        quality=quality, asr_engine=asr_engine, hotwords=hotwords, slice_minutes=slice_minutes, result_ref=res,
                    )
                    if tr:
                        res["transcript_file"] = str(tr)
            res["ok"] = True
            res["notes"].append(f"Delegated IG download to social_video_hub.py (backend={row.get('backend')}).")
            return res
        except Exception as exc:
            res["notes"].append(f"Failed parsing social_video_hub output: {exc}")

    res["blockers"].append(
        make_blocker(
            "ig",
            "IG_FAILED",
            f"Instagram ingestion failed (exit {code}): {(err or out).strip()[:320]}",
            "Ensure Instagram session is logged in via ego-browser or run `agent-reach login instagram`.",
        )
    )
    return res


# ---------------------------------------------------------------------------
# Platform 9: web (generic / unknown platforms + self_evolution_hint)
# ---------------------------------------------------------------------------

def build_web_ego_script(url: str) -> str:
    url_json = json.dumps(url, ensure_ascii=False)
    return f"""import fs from "node:fs/promises";

const URL_TARGET = {url_json};
const OUT_JSON = __OUT_JSON__;

const task = await taskSpace("social-ingest-web");
const page = task.page("p1");
await page.goto(URL_TARGET, {{ timeout: 45000 }});
await page.waitForTimeout(2500);

const data = await page.evaluate(() => {{
  const title = document.title || "";
  const author = document.querySelector('meta[name="author"]')?.content || "";
  const text = (document.querySelector("article, main, .rich_media_content") || document.body)?.innerText || "";
  const images = [];
  for (const img of document.querySelectorAll("article img, main img, .rich_media_content img, img")) {{
    const r = img.getBoundingClientRect();
    const s = img.currentSrc || img.src || "";
    if (s && s.startsWith("http") && (r.width >= 250 || !r.width) && !images.includes(s)) {{
      images.push(s);
    }}
    if (images.length >= 12) break;
  }}
  return {{ finalUrl: location.href, title, author, text: text.slice(0, 30000), images }};
}});

await fs.writeFile(OUT_JSON, JSON.stringify({{ taskSpaceId: task.spaceId, ...data }}, null, 2), "utf8");
console.log(JSON.stringify({{ ok: true, taskSpaceId: task.spaceId }}));
"""


def ingest_web(
    raw_input: str,
    url: str,
    out_dir: Path,
    mode: str,
    tools: dict[str, Any],
) -> dict[str, Any]:
    res = new_result("web", raw_input, url)
    if not url.lower().startswith(("http://", "https://")):
        res["text_file"] = append_text_file(out_dir, "text.txt", raw_input)
        res["title"] = raw_input[:60]
        res["ok"] = True
        res["notes"].append("Stored raw non-URL input text.")
        return res

    host = urllib.parse.urlsplit(url).netloc.split(":")[0].lower()
    is_cn_host = host.endswith(".cn") or any(k in host for k in ("qq.com", "zhihu.com", "weibo.com", "kuaishou.com"))
    proxy = None if is_cn_host else tools.get("proxy")

    ar = call_agent_reach(tools, ["web", "read", url], timeout=45, proxy=proxy)
    body = ""
    if ar.get("ok") and ar.get("items"):
        it = ar["items"][0]
        res["title"] = it.get("title") or ""
        res["author"] = it.get("author") or ""
        body = (it.get("text") or "").strip()
        if body:
            res["text_file"] = append_text_file(out_dir, "text.txt", body)
            res["notes"].append(f"Fetched web page via agent-reach ({len(body)} chars).")

    # Fallback to ego-browser if body missing/too short
    if len(body) < 120:
        ego_ok, ego_data, ego_err = run_ego_script(tools, "web", build_web_ego_script(url), timeout=75)
        if ego_ok:
            space_id = ego_data.get("taskSpaceId")
            ego_text = (ego_data.get("text") or "").strip()
            res["resolved_url"] = ego_data.get("finalUrl") or url
            res["title"] = res["title"] or ego_data.get("title") or ""
            res["author"] = res["author"] or ego_data.get("author") or ""
            if ego_text and len(ego_text) > len(body):
                res["text_file"] = append_text_file(out_dir, "text.txt", ego_text)
                body = ego_text
            if mode != "text-only":
                img_dir = out_dir / "images"
                img_dir.mkdir(parents=True, exist_ok=True)
                for idx, iu in enumerate((ego_data.get("images") or [])[:8], start=1):
                    dest = img_dir / f"img_{idx:02d}{guess_image_ext(iu, '.jpg')}"
                    if download_url_to_file(iu, dest, referer=url, proxy=proxy):
                        res["images"].append(str(dest))
                shot_dest = img_dir / "page_capture.png"
                ego_bin = tools.get("ego_browser")
                if ego_bin and space_id is not None:
                    shot_js = (
                        f"const t = await taskSpace({int(space_id)}); "
                        f"await t.page('p1').screenshot({{ path: {json.dumps(shot_dest.as_posix())} }});"
                    )
                    sc_code, _, _ = run_cmd([ego_bin, "nodejs", "-e", shot_js], timeout=25)
                    if sc_code == 0 and shot_dest.exists() and shot_dest.stat().st_size > 1000:
                        res["images"].append(str(shot_dest))
            finish_ego_space(tools, space_id)
            res["notes"].append(f"Used ego-browser fallback for web page ({len(ego_text)} chars, {len(res['images'])} images).")
        else:
            res["notes"].append(f"ego-browser web fallback failed: {ego_err[:200]}")

    res["ok"] = bool(res["text_file"] or res["images"])
    for domain, label in KNOWN_UNSUPPORTED_SOCIAL_HOSTS.items():
        if host == domain or host.endswith("." + domain):
            if not res["ok"] or len(body) < 200:
                res["blockers"].append(
                    make_blocker(
                        label,
                        "PLATFORM_EXTRACTOR_GAP",
                        f"Partial/failed extraction for known platform '{label}' ({host}).",
                        f"Inspect manually in ego-browser or add a dedicated extractor in social_ingest.py.",
                        self_evolution_hint=f"Add dedicated ingest_{label}() extractor in scripts/social_ingest.py for {domain}.",
                    )
                )
            break
    if not res["ok"] and not res["blockers"]:
        res["blockers"].append(
            make_blocker(
                "web",
                "WEB_EXTRACT_FAILED",
                f"Failed to extract readable content from {url}.",
                "Verify page loads in browser or provide local screenshot/text.",
                self_evolution_hint=f"If {host} is a recurring platform, consider adding a dedicated extractor to social_ingest.py.",
            )
        )
    return res


# ---------------------------------------------------------------------------
# Summary & manifest writers
# ---------------------------------------------------------------------------

def write_summary_and_manifest(
    out_dir: Path,
    result: dict[str, Any],
    items: list[dict[str, Any]],
    quality: str = "fast",
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "source_summary.md"
    manifest_path = out_dir / "manifest.json"
    result["summary_file"] = str(summary_path)

    # Record SHA-256 for downloaded/copied media files
    sha_map: dict[str, str] = dict(result.get("media_sha256") or {})
    for bucket in ("videos", "audio", "images"):
        for fp_str in result.get(bucket) or []:
            fp = Path(fp_str)
            if fp.exists() and fp.is_file() and fp.name not in sha_map:
                try:
                    sha_map[fp.name] = compute_sha256(fp)
                except OSError:
                    pass
    result["media_sha256"] = sha_map

    # Archive original_post.md in high-quality mode when text content is present
    if quality == "high" and result.get("text_file") and Path(result["text_file"]).exists():
        orig_md = out_dir / "original_post.md"
        if not orig_md.exists():
            txt = Path(result["text_file"]).read_text(encoding="utf-8", errors="replace").strip()
            header = [
                f"# {result.get('title') or result.get('platform')}",
                f"- Platform: `{result.get('platform')}`",
                f"- Author: {result.get('author') or '(unknown)'}",
                f"- Resolved URL: {result.get('resolved_url')}",
                f"- Archived: {utc_now_iso()}",
                "",
                txt,
            ]
            orig_md.write_text("\n".join(header).strip() + "\n", encoding="utf-8")

    lines = [
        f"# Source Summary: {result.get('title') or result.get('platform')}",
        "",
        f"- **Platform**: `{result.get('platform')}`",
        f"- **Quality**: `{quality}`",
        f"- **OK**: `{result.get('ok')}`",
        f"- **Input**: {result.get('input')}",
        f"- **Resolved URL**: {result.get('resolved_url')}",
        f"- **Author**: {result.get('author') or '(unknown)'}",
        f"- **Generated**: {utc_now_iso()}",
        "",
        "## Artifacts",
        f"- Text: `{result.get('text_file') or '-'}`",
        f"- Official Subtitle (ref): `{result.get('official_subtitle_file') or '-'}`",
        f"- Transcript: `{result.get('transcript_file') or '-'}`",
        f"- Transcript SRT: `{result.get('transcript_srt_file') or '-'}`",
        f"- Transcript Meta: `{result.get('transcript_meta_file') or '-'}`",
        f"- AG Audio Slices: `{result.get('ag_audio_slices_dir') or '-'}`",
        f"- Comments: `{result.get('comments_file') or '-'}`",
        f"- Images: {len(result.get('images') or [])}",
        f"- Keyframes: {len(result.get('keyframes') or [])}",
        f"- Audio: {len(result.get('audio') or [])}",
        f"- Videos: {len(result.get('videos') or [])}",
        f"- Media SHA256 Recorded: {len(sha_map)}",
        f"- GDrive Pointers: {len(result.get('gdrive_pointers') or [])}",
    ]
    if result.get("notes"):
        lines.extend(["", "## Notes"])
        for n in result["notes"]:
            lines.append(f"- {n}")
    if result.get("blockers"):
        lines.extend(["", "## Blockers"])
        for b in result["blockers"]:
            lines.append(f"- **[{b.get('channel')}:{b.get('code')}]** {b.get('message')}")
            if b.get("remediation"):
                lines.append(f"  - Remediation: `{b['remediation']}`")
            if b.get("self_evolution_hint"):
                lines.append(f"  - Self-evolution hint: {b['self_evolution_hint']}")

    summary_path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")

    manifest = {
        "schema_version": 1,
        "generated_at": utc_now_iso(),
        **result,
        "items": items if len(items) > 1 else None,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Doctor mode
# ---------------------------------------------------------------------------

def run_doctor(explicit_proxy: str | None = None) -> int:
    tools = resolve_tools(explicit_proxy)
    ar_status: dict[str, dict[str, Any]] = {}
    ar_raw_lines: list[str] = []
    if tools.get("agent_reach"):
        code, out, _ = run_cmd([tools["agent_reach"], "doctor", "--text"], timeout=25)
        if code == 0:
            for ln in out.splitlines():
                s = ln.strip()
                if not s:
                    continue
                ar_raw_lines.append(s)
                parts = s.split()
                if len(parts) >= 3 and parts[0] in {"ready", "unverified", "not_added", "needs_login", "broken", "error", "added"}:
                    ar_status[parts[1]] = {
                        "state": parts[0],
                        "level": parts[2],
                        "hint": " ".join(parts[3:]) if len(parts) > 3 else "",
                    }

    has_ytdlp = bool(tools.get("ytdlp"))
    has_ffmpeg = bool(tools.get("ffmpeg"))
    has_asr = bool(tools.get("asr_python") and tools.get("xhs_transcribe"))
    has_ego = bool(tools.get("ego_browser"))
    has_ar = bool(tools.get("agent_reach"))
    has_gh = bool(tools.get("gh"))

    def ar_state(ch: str) -> str:
        return ar_status.get(ch, {}).get("state", "unknown")

    platforms = {
        "local": {"ready": True, "keyframes": has_ffmpeg, "asr": has_asr},
        "github": {"ready": True, "backends": [b for b, ok in [("gh", has_gh), ("public-http", True), ("agent-reach", has_ar)] if ok], "agent_reach_state": ar_state("github")},
        "youtube": {"ready": has_ytdlp or has_ar, "subtitles": has_ytdlp or has_ar, "keyframes": has_ytdlp and has_ffmpeg, "asr_fallback": has_asr, "agent_reach_state": ar_state("youtube")},
        "bilibili": {"ready": has_ytdlp or has_ar, "subtitles_note": "agent-reach subtitle may need `agent-reach login bilibili`", "keyframes": has_ytdlp and has_ffmpeg, "asr_fallback": has_asr, "agent_reach_state": ar_state("bilibili")},
        "xhs": {"ready": has_ego or has_ar, "ego_browser": has_ego, "asr": has_asr, "agent_reach_state": ar_state("xiaohongshu")},
        "douyin": {"ready": has_ego or has_ytdlp, "ytdlp": has_ytdlp, "ego_browser": has_ego, "asr": has_asr},
        "x": {"ready": True, "public_api": "fxtwitter/vxtwitter", "agent_reach_state": ar_state("twitter")},
        "reddit": {"ready": True, "public_json": True, "agent_reach_state": ar_state("reddit")},
        "ig": {"ready": bool(tools.get("social_video_hub")), "social_video_hub": bool(tools.get("social_video_hub")), "agent_reach_state": ar_state("instagram")},
        "web": {"ready": has_ar or has_ego, "agent_reach_state": ar_state("web"), "ego_browser": has_ego},
    }

    hq_asr_engines: dict[str, Any] = {}
    hq_asr_meta: dict[str, Any] = {}
    if tools.get("hq_transcribe"):
        hcode, hout, _ = run_cmd([tools["python"], tools["hq_transcribe"], "--doctor"], timeout=45)
        marker = "=== HQ_TRANSCRIBE_JSON ==="
        if hcode == 0 and marker in hout:
            try:
                hpayload = json.loads(hout.split(marker, 1)[1].strip())
                hq_asr_engines = hpayload.get("engines") or {}
                hq_asr_meta = {
                    "default_auto_engine": hpayload.get("default_auto_engine"),
                    "paid_cloud_apis": hpayload.get("paid_cloud_apis", False),
                }
            except Exception:
                pass

    report = {
        "ok": True,
        "generated_at": utc_now_iso(),
        "machine": os.environ.get("COMPUTERNAME") or socket.gethostname(),
        "python_version": sys.version.split()[0],
        "tools": tools,
        "hq_asr_engines": hq_asr_engines,
        "hq_asr_meta": hq_asr_meta,
        "agent_reach_channels": ar_status,
        "platforms": platforms,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# Main CLI
# ---------------------------------------------------------------------------

def dispatch_single(
    raw_input: str,
    forced_platform: str,
    out_dir: Path,
    mode: str,
    keyframes: int,
    transcribe: str,
    tools: dict[str, Any],
    quality: str = "fast",
    asr_engine: str = "auto",
    hotwords: str = "",
    slice_minutes: int = 18,
) -> dict[str, Any]:
    detected_plat, target = detect_platform(raw_input)
    plat = forced_platform if forced_platform != "auto" else detected_plat
    if plat == "local":
        return ingest_local(raw_input, target, out_dir, mode, keyframes, transcribe, tools, quality, asr_engine, hotwords, slice_minutes)
    if plat == "github":
        return ingest_github(raw_input, target, out_dir, tools)
    if plat == "youtube":
        return ingest_ytdlp_video("youtube", raw_input, target, out_dir, mode, keyframes, transcribe, tools, True, quality, asr_engine, hotwords, slice_minutes)
    if plat == "bilibili":
        return ingest_ytdlp_video("bilibili", raw_input, target, out_dir, mode, keyframes, transcribe, tools, False, quality, asr_engine, hotwords, slice_minutes)
    if plat == "xhs":
        return ingest_xhs(raw_input, target, out_dir, mode, keyframes, transcribe, tools, quality, asr_engine, hotwords, slice_minutes)
    if plat == "douyin":
        return ingest_douyin(raw_input, target, out_dir, mode, keyframes, transcribe, tools, quality, asr_engine, hotwords, slice_minutes)
    if plat == "x":
        return ingest_x(raw_input, target, out_dir, mode, keyframes, transcribe, tools, quality, asr_engine, hotwords, slice_minutes)
    if plat == "reddit":
        return ingest_reddit(raw_input, target, out_dir, mode, tools)
    if plat == "ig":
        return ingest_ig(raw_input, target, out_dir, mode, keyframes, transcribe, tools, quality, asr_engine, hotwords, slice_minutes)
    return ingest_web(raw_input, target, out_dir, mode, tools)


def main() -> int:
    parser = argparse.ArgumentParser(description="Unified multi-platform social media ingestion engine.")
    parser.add_argument("inputs", nargs="*", help="URL(s), share text containing URL, or local file path(s).")
    parser.add_argument("--out", default="./01_raw", help="Output 01_raw directory.")
    parser.add_argument("--platform", default="auto", choices=SUPPORTED_PLATFORMS)
    parser.add_argument("--mode", default="auto", choices=["auto", "full", "text-only", "media-only"])
    parser.add_argument("--quality", default="fast", choices=["fast", "high"], help="fast (default, SenseVoice/subs) or high (bestaudio + hq_transcribe.py, no auto-sub shortcut).")
    parser.add_argument("--asr-engine", default="auto", choices=["auto", "qwen3", "firered", "dual", "sensevoice", "whisper", "antigravity-slice"], help="ASR engine forwarded to hq_transcribe.py when --quality high.")
    parser.add_argument("--hotwords", default="", help="Optional comma-separated domain terminology forwarded to hq_transcribe.py.")
    parser.add_argument("--slice-minutes", type=int, default=18, help="Max MP3 slice minutes when falling back to antigravity-slice (<=29).")
    parser.add_argument("--keyframes", type=int, default=6, help="Number of evenly-spaced JPEG keyframes to extract from videos.")
    parser.add_argument("--transcribe", default="auto", choices=["auto", "always", "never"])
    parser.add_argument("--offload-mb", type=int, default=50, help="Offload any single file >= N MB via SOCIAL_TOOL_LAB_OFFLOAD_SCRIPT (0 disables).")
    parser.add_argument("--slug", default=None, help="Optional lab slug for cloud offload path.")
    parser.add_argument("--proxy", default="auto", help="HTTP/HTTPS proxy URL, 'auto' (read SOCIAL_TOOL_LAB_PROXY/HTTPS_PROXY/HTTP_PROXY), or 'none'.")
    parser.add_argument("--doctor", action="store_true", help="Probe every backend and platform readiness and print JSON report.")
    args = parser.parse_args()

    if args.doctor:
        return run_doctor(args.proxy)

    if not args.inputs:
        parser.error("Provide at least one URL, share text, or local file path (or use --doctor).")

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    tools = resolve_tools(args.proxy)

    items: list[dict[str, Any]] = []
    for idx, raw_in in enumerate(args.inputs, start=1):
        sub_out = out_dir if len(args.inputs) == 1 else (out_dir / f"item_{idx:02d}")
        sub_out.mkdir(parents=True, exist_ok=True)
        items.append(
            dispatch_single(
                raw_in, args.platform, sub_out, args.mode, args.keyframes, args.transcribe, tools,
                quality=args.quality, asr_engine=args.asr_engine, hotwords=args.hotwords, slice_minutes=args.slice_minutes,
            )
        )

    if len(items) == 1:
        combined = dict(items[0])
    else:
        combined = new_result("multi", " | ".join(args.inputs), items[0].get("resolved_url", ""))
        combined["ok"] = any(it.get("ok") for it in items)
        combined["title"] = items[0].get("title") or f"{len(items)} ingested items"
        combined["author"] = items[0].get("author") or ""
        combined["text_file"] = next((it.get("text_file") for it in items if it.get("text_file")), "")
        combined["official_subtitle_file"] = next((it.get("official_subtitle_file") for it in items if it.get("official_subtitle_file")), "")
        combined["transcript_file"] = next((it.get("transcript_file") for it in items if it.get("transcript_file")), "")
        combined["transcript_srt_file"] = next((it.get("transcript_srt_file") for it in items if it.get("transcript_srt_file")), "")
        combined["transcript_meta_file"] = next((it.get("transcript_meta_file") for it in items if it.get("transcript_meta_file")), "")
        combined["ag_audio_slices_dir"] = next((it.get("ag_audio_slices_dir") for it in items if it.get("ag_audio_slices_dir")), "")
        combined["comments_file"] = next((it.get("comments_file") for it in items if it.get("comments_file")), "")
        for it in items:
            combined["images"].extend(it.get("images") or [])
            combined["keyframes"].extend(it.get("keyframes") or [])
            combined["audio"].extend(it.get("audio") or [])
            combined["videos"].extend(it.get("videos") or [])
            combined["blockers"].extend(it.get("blockers") or [])
            combined["notes"].extend(it.get("notes") or [])

    # Offload large files if enabled
    combined["gdrive_pointers"] = maybe_offload_large_files(
        out_dir, args.offload_mb, args.slug, tools, combined["notes"], combined["blockers"]
    )
    write_summary_and_manifest(out_dir, combined, items, quality=args.quality)

    print("=== INGEST_RESULT_JSON ===")
    print(json.dumps(combined, ensure_ascii=False, indent=2))
    return 0 if combined.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

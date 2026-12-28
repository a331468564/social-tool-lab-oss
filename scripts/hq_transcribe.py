#!/usr/bin/env python3
"""High-quality local-only ASR router for social-tool-lab.

ZERO paid cloud APIs: strictly local GPU, optional remote worker handoff,
or compact MP3 slicing for native audio-capable agents (<= 18 min slices).

Portable across standard Python 3.10+ (stdlib-only at top level; GPU work
auto-dispatches to the venv configured via SOCIAL_TOOL_LAB_ASR_VENV).
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import wave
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

# Prevent OpenBLAS / MKL thread allocation crashes on Windows
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

# Unified local cache & venv paths (override via environment variables)
_LAB_ROOT = Path(os.environ.get("SOCIAL_TOOL_LAB_ROOT") or Path(__file__).resolve().parent.parent)
_ASR_VENV_ENV = os.environ.get("SOCIAL_TOOL_LAB_ASR_VENV", "").strip()
ASR_VENV_DIR = Path(_ASR_VENV_ENV) if _ASR_VENV_ENV else (_LAB_ROOT / ".venv-asr")
ASR_VENV_PYTHON = (
    (ASR_VENV_DIR / "Scripts" / "python.exe")
    if os.name == "nt"
    else (ASR_VENV_DIR / "bin" / "python")
)
_CACHE_ROOT_ENV = os.environ.get("SOCIAL_TOOL_LAB_MODEL_CACHE", "").strip()
_DEFAULT_CACHE = Path(_CACHE_ROOT_ENV) if _CACHE_ROOT_ENV else (Path.home() / ".cache" / "social-tool-lab")
HF_HOME_DEFAULT = Path(os.environ.get("HF_HOME") or (_DEFAULT_CACHE / "huggingface"))
HF_HUB_CACHE_DEFAULT = HF_HOME_DEFAULT / "hub"
MODELSCOPE_CACHE_DEFAULT = Path(os.environ.get("MODELSCOPE_CACHE") or (_DEFAULT_CACHE / "modelscope"))

# Local model directories
QWEN3_MODEL_DIR = Path(os.environ.get("SOCIAL_TOOL_LAB_QWEN3_DIR") or (HF_HOME_DEFAULT / "Qwen3-ASR-1.7B-hf"))
FIRERED_REPO_DIR = Path(os.environ.get("SOCIAL_TOOL_LAB_FIRERED_REPO") or (_DEFAULT_CACHE / "fireredasr2s"))
FIRERED_MODEL_DIR = (
    MODELSCOPE_CACHE_DEFAULT / "hub" / "models" / "FireRedTeam" / "FireRedASR2-AED"
)
SENSEVOICE_MODEL_DIR = (
    MODELSCOPE_CACHE_DEFAULT / "hub" / "models" / "iic" / "SenseVoiceSmall"
)
FSMN_VAD_MODEL_DIR = (
    MODELSCOPE_CACHE_DEFAULT
    / "hub"
    / "models"
    / "iic"
    / "speech_fsmn_vad_zh-cn-16k-common-pytorch"
)
WHISPER_CACHE_DIR = HF_HUB_CACHE_DEFAULT / "models--Systran--faster-whisper-large-v3"

# Auxiliary ffmpeg search paths (optional)
AGENT_REACH_FFMPEG_BIN = Path.home() / ".agent-reach" / "tools" / "ffmpeg" / "bin"
WINGET_PACKAGES_DIR = (
    Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
)
_CUSTOM_FFMPEG_ENV = os.environ.get("SOCIAL_TOOL_LAB_FFMPEG_DIR", "").strip()
LOSSLESSCUT_BIN = Path(_CUSTOM_FFMPEG_ENV) if _CUSTOM_FFMPEG_ENV else (Path.home() / ".local" / "bin")

SUPPORTED_ENGINES = [
    "auto",
    "qwen3",
    "firered",
    "dual",
    "sensevoice",
    "whisper",
    "antigravity-slice",
]
GPU_ENGINES = {"qwen3", "firered", "dual", "sensevoice", "whisper"}
SUPPORTED_LANGUAGES = ["auto", "zh", "en", "yue", "ja", "ko"]

# Default engine selected empirically by a 4-way local GPU A/B benchmark (e.g. 8GB VRAM)
DEFAULT_AUTO_ENGINE = "qwen3"
# Safer chunk ceiling for FireRed Conformer-AED attention & VRAM
FIRERED_MAX_CHUNK_SEC = 45
# Maximum allowed slice minutes (strictly under Antigravity's 30-min AudioOptions cap)
MAX_SLICE_MINUTES = 29

MODEL_IDS = {
    "qwen3": "Qwen/Qwen3-ASR-1.7B-hf",
    "firered": "FireRedTeam/FireRedASR2-AED",
    "sensevoice": "iic/SenseVoiceSmall",
    "whisper": "Systran/faster-whisper-large-v3",
    "antigravity-slice": "antigravity-native-audio-read-file",
}


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def set_cache_env() -> None:
    os.environ.setdefault("HF_HOME", str(HF_HOME_DEFAULT))
    os.environ.setdefault("HF_HUB_CACHE", str(HF_HUB_CACHE_DEFAULT))
    os.environ.setdefault("MODELSCOPE_CACHE", str(MODELSCOPE_CACHE_DEFAULT))
    os.environ["HF_HUB_OFFLINE"] = "1"


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            buf = f.read(1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def format_hms(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    return f"{hours:02d}:{mins:02d}:{secs:02d}"


def format_srt_ts(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000.0)))
    hours, ms = divmod(ms, 3_600_000)
    mins, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def emit_json(payload: dict[str, Any]) -> None:
    print("=== HQ_TRANSCRIBE_JSON ===")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def find_ffmpeg_pair() -> tuple[str | None, str | None, str | None]:
    candidate_dirs: list[Path] = []
    for tool in ("ffmpeg", "ffprobe"):
        hit = shutil.which(tool)
        if hit:
            d = Path(hit).parent
            if d not in candidate_dirs:
                candidate_dirs.append(d)
    if WINGET_PACKAGES_DIR.exists():
        for exe in sorted(
            WINGET_PACKAGES_DIR.glob("*FFmpeg*/**/bin/ffmpeg.exe"), reverse=True
        ):
            if exe.parent not in candidate_dirs:
                candidate_dirs.append(exe.parent)
    for extra in (LOSSLESSCUT_BIN, AGENT_REACH_FFMPEG_BIN):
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


def run_cmd(
    cmd: list[str],
    timeout: int = 1800,
    extra_path: str | None = None,
) -> tuple[int, str, str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if extra_path:
        env["PATH"] = f"{extra_path}{os.pathsep}{env.get('PATH', '')}"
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


def probe_media_duration(ffmpeg: str, ffprobe: str | None, path: Path) -> float:
    if ffprobe:
        code, out, _ = run_cmd(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            timeout=30,
        )
        if code == 0 and out.strip():
            try:
                return max(0.0, float(out.strip()))
            except ValueError:
                pass
    _, _, err = run_cmd([ffmpeg, "-i", str(path)], timeout=30)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 0.0


def wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        return w.getnframes() / float(sr) if sr > 0 else 0.0


def is_in_asr_venv() -> bool:
    if not ASR_VENV_PYTHON.exists():
        return False
    try:
        return Path(sys.executable).resolve() == ASR_VENV_PYTHON.resolve()
    except OSError:
        return False


def _is_complete_weight(path: Path, min_bytes: int) -> bool:
    aria_ctrl = Path(str(path) + ".aria2")
    part_file = Path(str(path) + ".part")
    if aria_ctrl.exists() or part_file.exists():
        return False
    try:
        return path.exists() and path.stat().st_size >= min_bytes
    except OSError:
        return False


def has_local_qwen3() -> bool:
    return (
        _is_complete_weight(QWEN3_MODEL_DIR / "model.safetensors", 3_000_000_000)
        and (QWEN3_MODEL_DIR / "config.json").exists()
        and (QWEN3_MODEL_DIR / "tokenizer.json").exists()
    )


def has_local_firered() -> bool:
    return (
        (FIRERED_REPO_DIR / "fireredasr2s" / "fireredasr2" / "asr.py").exists()
        and _is_complete_weight(FIRERED_MODEL_DIR / "model.pth.tar", 3_000_000_000)
        and (FIRERED_MODEL_DIR / "cmvn.ark").exists()
        and (FIRERED_MODEL_DIR / "dict.txt").exists()
        and (FIRERED_MODEL_DIR / "train_bpe1000.model").exists()
    )


def has_local_sensevoice() -> bool:
    return (SENSEVOICE_MODEL_DIR / "model.pt").exists() or (
        HF_HUB_CACHE_DEFAULT / "models--FunAudioLLM--SenseVoiceSmall"
    ).exists()


def has_local_whisper() -> bool:
    snaps = WHISPER_CACHE_DIR / "snapshots"
    if not snaps.exists():
        return False
    return any((p / "model.bin").exists() for p in snaps.iterdir() if p.is_dir())


class VramSampler:
    """Sample total GPU memory usage via nvidia-smi (covers both PyTorch & CTranslate2)."""

    def __init__(self, interval: float = 0.25) -> None:
        self.interval = interval
        self._stop_evt = threading.Event()
        self._samples: list[int] = []
        self._baseline = 0
        self._thread = threading.Thread(target=self._loop, daemon=True)

    @staticmethod
    def _read_mb() -> int:
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                text=True,
                timeout=5,
                stderr=subprocess.DEVNULL,
            ).strip()
            return int(out.splitlines()[0].strip()) if out else 0
        except Exception:
            return 0

    def _loop(self) -> None:
        while not self._stop_evt.is_set():
            val = self._read_mb()
            if val > 0:
                self._samples.append(val)
            self._stop_evt.wait(self.interval)

    def start(self) -> None:
        self._baseline = self._read_mb()
        if self._baseline > 0:
            self._samples.append(self._baseline)
        self._thread.start()

    def stop(self) -> dict[str, int]:
        self._stop_evt.set()
        self._thread.join(timeout=2.0)
        peak = max(self._samples) if self._samples else 0
        return {
            "baseline_mb": self._baseline,
            "peak_total_mb": peak,
            "delta_mb": max(0, peak - self._baseline),
        }


# ---------------------------------------------------------------------------
# Audio extraction, chunking, and Antigravity slicing
# ---------------------------------------------------------------------------

def extract_16k_wav(ffmpeg: str, media_path: Path, wav_path: Path) -> float:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    code, out, err = run_cmd(cmd, timeout=600)
    if code != 0 or not wav_path.exists() or wav_path.stat().st_size < 100:
        raise RuntimeError(f"ffmpeg 16k WAV extraction failed (exit {code}): {(err or out).strip()[:400]}")
    return wav_duration(wav_path)


def detect_silence_boundaries_ffmpeg(ffmpeg: str, wav_path: Path) -> list[float]:
    """Return sorted midpoint timestamps (seconds) of detected silences."""
    for noise_db, min_d in (("-35dB", "0.35"), ("-28dB", "0.30")):
        code, _, err = run_cmd(
            [
                ffmpeg,
                "-i",
                str(wav_path),
                "-af",
                f"silencedetect=noise={noise_db}:d={min_d}",
                "-f",
                "null",
                "-",
            ],
            timeout=180,
        )
        if code != 0:
            continue
        starts = [float(x) for x in re.findall(r"silence_start:\s*([0-9.]+)", err)]
        ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", err)]
        mids = []
        for s, e in zip(starts, ends):
            if e > s:
                mids.append(round((s + e) / 2.0, 3))
        if mids:
            return sorted(set(mids))
    return []


def detect_vad_boundaries_fsmn(wav_path: Path) -> list[float]:
    """Return silence midpoints between speech spans using local fsmn-vad on CPU (0 MB VRAM)."""
    if not (FSMN_VAD_MODEL_DIR / "model.pt").exists():
        return []
    try:
        from funasr import AutoModel

        vad = AutoModel(
            model=str(FSMN_VAD_MODEL_DIR),
            trust_remote_code=False,
            device="cpu",
            disable_update=True,
        )
        res = vad.generate(input=str(wav_path), disable_pbar=True)
        del vad
        if not res or not isinstance(res, list):
            return []
        raw_segs = res[0].get("value") if isinstance(res[0], dict) else None
        if not raw_segs or not isinstance(raw_segs, list):
            return []
        # raw_segs = [[start_ms, end_ms], ...]
        mids: list[float] = []
        for i in range(len(raw_segs) - 1):
            cur_end = float(raw_segs[i][1]) / 1000.0
            nxt_start = float(raw_segs[i + 1][0]) / 1000.0
            if nxt_start >= cur_end:
                mids.append(round((cur_end + nxt_start) / 2.0, 3))
            else:
                mids.append(round(cur_end, 3))
        return sorted(set(mids))
    except Exception:
        return []


def detect_vad_boundaries_via_venv(wav_path: Path) -> list[float]:
    """Run local fsmn-vad on CPU via .venv-asr subprocess (0 MB VRAM) when ffmpeg finds no silence."""
    if not ASR_VENV_PYTHON.exists() or not (FSMN_VAD_MODEL_DIR / "model.pt").exists():
        return []
    if is_in_asr_venv():
        return detect_vad_boundaries_fsmn(wav_path)
    code_str = (
        "import json; from funasr import AutoModel; "
        f"vad=AutoModel(model={json.dumps(str(FSMN_VAD_MODEL_DIR))}, trust_remote_code=False, device='cpu', disable_update=True); "
        f"res=vad.generate(input={json.dumps(str(wav_path))}, disable_pbar=True); "
        "segs=res[0].get('value',[]) if res and isinstance(res,list) else []; "
        "mids=[round((segs[i][1]+segs[i+1][0])/2000.0,3) if segs[i+1][0]>=segs[i][1] else round(segs[i][1]/1000.0,3) for i in range(max(0,len(segs)-1))]; "
        "print('===VAD_MIDS==='+json.dumps(sorted(set(mids))))"
    )
    code, out, _ = run_cmd([str(ASR_VENV_PYTHON), "-c", code_str], timeout=120)
    marker = "===VAD_MIDS==="
    if code == 0 and marker in out:
        try:
            line = next(ln for ln in reversed(out.splitlines()) if marker in ln)
            return json.loads(line.split(marker, 1)[1])
        except Exception:
            return []
    return []


def plan_chunks(
    wav_path: Path,
    ffmpeg: str,
    max_chunk_sec: float,
    use_fsmn_vad: bool = True,
) -> tuple[list[tuple[int, float, float]], str]:
    total_dur = wav_duration(wav_path)
    if total_dur <= 0.0:
        raise RuntimeError(f"Audio duration is zero or unreadable: {wav_path}")
    if total_dur <= max_chunk_sec:
        return [(0, 0.0, total_dur)], "single"

    # Try fast ffmpeg silencedetect first; fall back to CPU fsmn-vad (handles BGM!)
    boundaries = detect_silence_boundaries_ffmpeg(ffmpeg, wav_path)
    strategy = "ffmpeg-silencedetect" if boundaries else "fixed"
    if not boundaries and use_fsmn_vad:
        boundaries = detect_vad_boundaries_via_venv(wav_path)
        if boundaries:
            strategy = "fsmn-vad"

    chunks: list[tuple[int, float, float]] = []
    cur = 0.0
    idx = 0
    while cur < total_dur - 0.05:
        if total_dur - cur <= max_chunk_sec:
            chunks.append((idx, round(cur, 3), round(total_dur, 3)))
            break
        win_lo = cur + max_chunk_sec * 0.55
        win_hi = cur + max_chunk_sec
        cands = [b for b in boundaries if win_lo <= b <= win_hi]
        cut = max(cands) if cands else round(cur + max_chunk_sec, 3)
        chunks.append((idx, round(cur, 3), round(cut, 3)))
        cur = cut
        idx += 1

    # Guarantee exact tail coverage
    if chunks:
        last_idx, last_s, _ = chunks[-1]
        chunks[-1] = (last_idx, last_s, round(total_dur, 3))
    return chunks, strategy


def write_wav_chunks(
    wav_path: Path,
    plan: list[tuple[int, float, float]],
    chunk_dir: Path,
) -> list[dict[str, Any]]:
    chunk_dir.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        nch = w.getnchannels()
        sw = w.getsampwidth()
        total_frames = w.getnframes()
        for idx, s0, s1 in plan:
            f0 = max(0, min(total_frames, int(round(s0 * sr))))
            f1 = max(f0, min(total_frames, int(round(s1 * sr))))
            if idx == len(plan) - 1:
                f1 = total_frames
            w.setpos(f0)
            data = w.readframes(f1 - f0)
            cpath = chunk_dir / f"chunk_{idx:03d}.wav"
            with wave.open(str(cpath), "wb") as cw:
                cw.setnchannels(nch)
                cw.setsampwidth(sw)
                cw.setframerate(sr)
                cw.writeframes(data)
            items.append(
                {
                    "index": idx,
                    "start_sec": round(f0 / sr, 3),
                    "end_sec": round(f1 / sr, 3),
                    "duration_sec": round((f1 - f0) / sr, 3),
                    "wav_path": str(cpath),
                }
            )
    return items


def build_srt_from_cues(cues: list[tuple[float, float, str]]) -> str:
    lines: list[str] = []
    idx = 1
    for s0, s1, txt in cues:
        clean = (txt or "").strip()
        if not clean:
            continue
        if s1 <= s0:
            s1 = s0 + 0.5
        lines.extend(
            [
                str(idx),
                f"{format_srt_ts(s0)} --> {format_srt_ts(s1)}",
                clean,
                "",
            ]
        )
        idx += 1
    return "\n".join(lines).strip() + ("\n" if lines else "")


def group_word_timestamps_to_cues(
    word_ts: list[tuple[str, float, float]],
    offset_sec: float = 0.0,
    pause_split_sec: float = 0.55,
    max_cue_chars: int = 34,
    max_cue_sec: float = 5.5,
) -> list[tuple[float, float, str]]:
    """Group FireRed word/char timestamps into readable SRT cues."""
    cues: list[tuple[float, float, str]] = []
    buf_tokens: list[str] = []
    cue_start: float | None = None
    prev_end: float | None = None

    def flush() -> None:
        nonlocal buf_tokens, cue_start, prev_end
        if not buf_tokens or cue_start is None or prev_end is None:
            buf_tokens = []
            cue_start = None
            return
        # Join tokens cleanly: spaces between ASCII words, tight between CJK chars
        text = ""
        for tok in buf_tokens:
            if not text:
                text = tok
            elif (
                text[-1].isascii()
                and (text[-1].isalnum() or text[-1] == "'")
                and tok[0].isascii()
                and (tok[0].isalnum() or tok[0] == "'")
            ):
                text += " " + tok
            else:
                text += tok
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            cues.append((cue_start, prev_end, text))
        buf_tokens = []
        cue_start = None

    for raw_tok, s0, s1 in word_ts:
        tok = str(raw_tok or "").strip()
        if not tok:
            continue
        gs = offset_sec + float(s0)
        ge = offset_sec + float(s1)
        if prev_end is not None and cue_start is not None:
            cur_len = sum(len(t) for t in buf_tokens)
            if (
                (gs - prev_end) >= pause_split_sec
                or cur_len >= max_cue_chars
                or (ge - cue_start) >= max_cue_sec
            ):
                flush()
        if cue_start is None:
            cue_start = gs
        buf_tokens.append(tok)
        prev_end = max(ge, gs + 0.05)

    flush()
    return cues


def format_chunk_transcript(chunk_rows: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for row in chunk_rows:
        s0 = format_hms(row["start_sec"])
        s1 = format_hms(row["end_sec"])
        txt = (row.get("text") or "").strip()
        if txt:
            blocks.append(f"[{s0} - {s1}]\n{txt}")
        else:
            blocks.append(f"[{s0} - {s1}]\n(silence / no speech detected)")
    return "\n\n".join(blocks).strip() + "\n"


def run_antigravity_slice(
    media_path: Path,
    out_dir: Path,
    slice_minutes: int,
    ffmpeg: str,
    ffprobe: str | None,
    hotwords: str,
    reason: str = "requested",
) -> dict[str, Any]:
    if slice_minutes < 1 or slice_minutes > MAX_SLICE_MINUTES:
        raise ValueError(
            f"--slice-minutes must be between 1 and {MAX_SLICE_MINUTES} "
            f"(strictly under Antigravity's 30-min AudioOptions cap), got {slice_minutes}."
        )
    duration = probe_media_duration(ffmpeg, ffprobe, media_path)
    if duration <= 0.0:
        raise RuntimeError(f"Could not determine duration of media: {media_path}")

    slice_dir = out_dir / "ag_audio_slices"
    if slice_dir.exists():
        shutil.rmtree(slice_dir)
    slice_dir.mkdir(parents=True, exist_ok=True)

    slice_sec = float(slice_minutes * 60)
    slices: list[dict[str, Any]] = []
    idx = 1
    pos = 0.0
    while pos < duration - 0.05:
        seg_dur = min(slice_sec, duration - pos)
        end_pos = min(duration, pos + seg_dur)
        dest = slice_dir / f"slice_{idx:02d}.mp3"
        cmd = [
            ffmpeg,
            "-y",
            "-ss",
            f"{pos:.3f}",
            "-t",
            f"{seg_dur:.3f}",
            "-i",
            str(media_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "64k",
            str(dest),
        ]
        code, out, err = run_cmd(cmd, timeout=600)
        if code != 0 or not dest.exists() or dest.stat().st_size < 100:
            raise RuntimeError(
                f"Failed to encode slice {idx:02d} (exit {code}): {(err or out).strip()[:300]}"
            )
        actual_dur = probe_media_duration(ffmpeg, ffprobe, dest)
        slices.append(
            {
                "slice_index": idx,
                "file": str(dest),
                "start_sec": round(pos, 3),
                "end_sec": round(end_pos, 3),
                "duration_sec": round(actual_dur or seg_dur, 3),
                "duration_ms": int(round((actual_dur or seg_dur) * 1000)),
                "start_hms": format_hms(pos),
                "end_hms": format_hms(end_pos),
                "size_bytes": dest.stat().st_size,
                "sha256": compute_sha256(dest),
            }
        )
        pos += slice_sec
        idx += 1

    manifest_path = slice_dir / "slices_manifest.json"
    hotword_hint = (
        f"Domain terminology to spell accurately when actually spoken: {hotwords}\n"
        if hotwords
        else ""
    )
    verbatim_prompt = (
        "Transcribe EVERY audio slice sequentially using read_file(Path=slice_path, "
        "AudioOptions={'StartTime': 0, 'EndTime': duration_ms}).\n"
        "STRICT VERBATIM RULES: Preserve every spoken sentence, English acronym, number, "
        "brand name, and technical step faithfully in original language (no summarizing, "
        "no skipping sections). Prefix each section with [start_hms - end_hms].\n"
        f"{hotword_hint}"
        f"Write the combined faithful transcript to: {out_dir / 'transcript_raw.txt'}"
    )
    manifest = {
        "schema_version": 1,
        "generated_at": utc_now_iso(),
        "source_media": str(media_path),
        "source_sha256": compute_sha256(media_path),
        "total_duration_sec": round(duration, 3),
        "slice_minutes_cap": slice_minutes,
        "audio_spec": "mp3 64kbps mono 16kHz",
        "slice_count": len(slices),
        "slices": slices,
        "verbatim_prompt": verbatim_prompt,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    handoff = {
        "status": "awaiting_antigravity_read_file",
        "reason": reason,
        "slices_manifest": str(manifest_path),
        "slice_count": len(slices),
        "suggested_read_file_calls": [
            {
                "Path": s["file"],
                "AudioOptions": {"StartTime": 0, "EndTime": s["duration_ms"]},
            }
            for s in slices
        ],
        "verbatim_prompt": verbatim_prompt,
    }

    meta = {
        "ok": True,
        "engine_used": "antigravity-slice",
        "requested_engine": "antigravity-slice",
        "model_id": MODEL_IDS["antigravity-slice"],
        "source_media": str(media_path),
        "source_sha256": manifest["source_sha256"],
        "audio_wav": "",
        "duration_sec": round(duration, 3),
        "language": "",
        "hotwords": hotwords,
        "chunk_count": len(slices),
        "failed_chunks": [],
        "vram_peak_mb": 0,
        "torch_peak_mb": 0.0,
        "elapsed_sec": 0.0,
        "transcript_raw": "",
        "transcript_srt": "",
        "slices_dir": str(slice_dir),
        "slices_manifest": str(manifest_path),
        "antigravity_handoff": handoff,
        "warnings": [
            "No cloud API used. Local GPU ASR bypassed/unavailable; run read_file(AudioOptions) on every slice to produce transcript_raw.txt."
        ],
    }
    meta_path = out_dir / "transcript_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    meta["meta_file"] = str(meta_path)
    return meta


# ---------------------------------------------------------------------------
# Optional remote GPU worker Orca reachability check
# ---------------------------------------------------------------------------

def check_remote_worker_orca() -> dict[str, Any]:
    peer_env = os.environ.get("SOCIAL_TOOL_LAB_PEER_ORCA_ENV", "").strip()
    if not peer_env:
        return {"reachable": False, "reason": "SOCIAL_TOOL_LAB_PEER_ORCA_ENV is not configured"}
    orca_bin = shutil.which(os.environ.get("ORCA_CLI_COMMAND") or "orca")
    if not orca_bin:
        return {"reachable": False, "reason": "orca CLI not found on PATH"}
    code, out, err = run_cmd([orca_bin, "status", "--environment", peer_env, "--json"], timeout=15)
    if code != 0 or not out.strip():
        return {"reachable": False, "reason": (err or out or f"exit {code}").strip()[:240]}
    try:
        data = json.loads(out)
        rt = (data.get("result") or {}).get("runtime") or {}
        ready = bool(data.get("ok") and rt.get("state") == "ready" and rt.get("reachable") is True)
        return {
            "reachable": ready,
            "state": rt.get("state"),
            "connectionState": rt.get("connectionState"),
            "raw_ok": data.get("ok"),
        }
    except Exception as exc:
        return {"reachable": False, "reason": f"invalid JSON from orca status: {exc}"}


# ---------------------------------------------------------------------------
# Local GPU engines (run inside SOCIAL_TOOL_LAB_ASR_VENV)
# ---------------------------------------------------------------------------

def _run_qwen3_worker(
    chunks: list[dict[str, Any]],
    language: str,
    hotwords: str,
) -> dict[str, Any]:
    import soundfile as sf
    import torch
    from transformers import AutoProcessor, Qwen3ASRForConditionalGeneration

    set_cache_env()
    if not has_local_qwen3():
        raise RuntimeError(f"Qwen3-ASR-1.7B-hf weights not found at {QWEN3_MODEL_DIR}")

    t0 = time.perf_counter()
    processor = AutoProcessor.from_pretrained(str(QWEN3_MODEL_DIR), local_files_only=True)
    model = Qwen3ASRForConditionalGeneration.from_pretrained(
        str(QWEN3_MODEL_DIR),
        dtype=torch.bfloat16,
        attn_implementation="sdpa",
        local_files_only=True,
    ).to("cuda")
    model.eval()
    load_sec = round(time.perf_counter() - t0, 2)

    lang_arg = None if language == "auto" else language
    prompt_arg = hotwords.strip() if hotwords.strip() else None

    rows: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    t_inf0 = time.perf_counter()

    for ch in chunks:
        idx = ch["index"]
        try:
            audio_np, _ = sf.read(ch["wav_path"], dtype="float32")
            if audio_np.ndim > 1:
                audio_np = audio_np.mean(axis=1)
            inputs = processor.apply_transcription_request(
                audio=audio_np,
                language=lang_arg,
                prompt=prompt_arg,
                tokenize=True,
            )
            inputs = {
                k: (
                    v.to("cuda", dtype=torch.bfloat16)
                    if hasattr(v, "is_floating_point") and v.is_floating_point()
                    else v.to("cuda")
                )
                for k, v in inputs.items()
            }
            max_new = max(512, min(2048, int(round(ch["duration_sec"] * 18))))
            with torch.inference_mode():
                out_ids = model.generate(**inputs, max_new_tokens=max_new, do_sample=False)
            gen_ids = out_ids[:, inputs["input_ids"].shape[1] :]
            dec = processor.decode(gen_ids, return_format="transcription_only")
            piece = (dec[0] if isinstance(dec, list) else str(dec)).strip()
            rows.append(
                {
                    "index": idx,
                    "start_sec": ch["start_sec"],
                    "end_sec": ch["end_sec"],
                    "duration_sec": ch["duration_sec"],
                    "text": piece,
                    "ok": True,
                }
            )
            del inputs, out_ids, gen_ids
        except Exception as exc:
            failed.append({"index": idx, "start_sec": ch["start_sec"], "end_sec": ch["end_sec"], "error": str(exc)[:300]})
            rows.append(
                {
                    "index": idx,
                    "start_sec": ch["start_sec"],
                    "end_sec": ch["end_sec"],
                    "duration_sec": ch["duration_sec"],
                    "text": "",
                    "ok": False,
                    "error": str(exc)[:300],
                }
            )
        finally:
            torch.cuda.empty_cache()

    infer_sec = round(time.perf_counter() - t_inf0, 2)
    torch_peak_mb = round(torch.cuda.max_memory_allocated() / 1048576.0, 1)
    del model, processor
    gc.collect()
    torch.cuda.empty_cache()

    srt_cues = [(r["start_sec"], r["end_sec"], r["text"]) for r in rows if r["ok"] and r["text"]]
    return {
        "engine": "qwen3",
        "model_id": MODEL_IDS["qwen3"],
        "load_sec": load_sec,
        "infer_sec": infer_sec,
        "torch_peak_mb": torch_peak_mb,
        "timestamp_granularity": "chunk",
        "rows": rows,
        "failed_chunks": failed,
        "srt_cues": srt_cues,
    }


def _run_firered_worker(
    chunks: list[dict[str, Any]],
) -> dict[str, Any]:
    import torch

    set_cache_env()
    if not has_local_firered():
        raise RuntimeError(f"FireRedASR2-AED repo/weights missing at {FIRERED_REPO_DIR} / {FIRERED_MODEL_DIR}")
    if str(FIRERED_REPO_DIR) not in sys.path:
        sys.path.insert(0, str(FIRERED_REPO_DIR))
    from fireredasr2s.fireredasr2 import FireRedAsr2, FireRedAsr2Config

    t0 = time.perf_counter()
    # Initialize on CPU first, then cast explicitly to float16 on CUDA because
    # torchaudio.functional.forced_align rejects bfloat16 on Ada Lovelace GPUs
    # (FireRed's built-in use_half=True picks bfloat16 and silently emits fake uniform timestamps).
    cfg = FireRedAsr2Config(
        use_gpu=False,
        use_half=False,
        beam_size=3,
        nbest=1,
        decode_max_len=0,
        softmax_smoothing=1.25,
        aed_length_penalty=0.6,
        eos_penalty=1.0,
        return_timestamp=True,
    )
    model = FireRedAsr2.from_pretrained("aed", str(FIRERED_MODEL_DIR), cfg)
    model.model.half().cuda()
    model.config.use_gpu = True
    orig_model_transcribe = model.model.transcribe

    def _fp16_transcribe(padded_input, input_lengths, *args, **kwargs):
        return orig_model_transcribe(padded_input.half(), input_lengths, *args, **kwargs)

    model.model.transcribe = _fp16_transcribe
    load_sec = round(time.perf_counter() - t0, 2)

    rows: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    all_cues: list[tuple[float, float, str]] = []
    confs: list[float] = []
    t_inf0 = time.perf_counter()

    for ch in chunks:
        idx = ch["index"]
        try:
            res_list = model.transcribe([f"c{idx}"], [ch["wav_path"]])
            if not res_list:
                raise RuntimeError("FireRed transcribe returned empty list")
            r = res_list[0]
            piece = str(r.get("text") or "").strip()
            conf = r.get("confidence")
            if isinstance(conf, (int, float)):
                confs.append(float(conf))
            word_ts = r.get("timestamp") or []
            if word_ts:
                all_cues.extend(group_word_timestamps_to_cues(word_ts, offset_sec=ch["start_sec"]))
            elif piece:
                all_cues.append((ch["start_sec"], ch["end_sec"], piece))
            rows.append(
                {
                    "index": idx,
                    "start_sec": ch["start_sec"],
                    "end_sec": ch["end_sec"],
                    "duration_sec": ch["duration_sec"],
                    "text": piece,
                    "confidence": conf,
                    "ok": True,
                }
            )
        except Exception as exc:
            failed.append({"index": idx, "start_sec": ch["start_sec"], "end_sec": ch["end_sec"], "error": str(exc)[:300]})
            rows.append(
                {
                    "index": idx,
                    "start_sec": ch["start_sec"],
                    "end_sec": ch["end_sec"],
                    "duration_sec": ch["duration_sec"],
                    "text": "",
                    "ok": False,
                    "error": str(exc)[:300],
                }
            )
        finally:
            torch.cuda.empty_cache()

    infer_sec = round(time.perf_counter() - t_inf0, 2)
    torch_peak_mb = round(torch.cuda.max_memory_allocated() / 1048576.0, 1)
    del model
    gc.collect()
    torch.cuda.empty_cache()

    return {
        "engine": "firered",
        "model_id": MODEL_IDS["firered"],
        "load_sec": load_sec,
        "infer_sec": infer_sec,
        "torch_peak_mb": torch_peak_mb,
        "avg_confidence": round(sum(confs) / len(confs), 3) if confs else None,
        "timestamp_granularity": "word",
        "rows": rows,
        "failed_chunks": failed,
        "srt_cues": all_cues,
    }


def _run_sensevoice_worker(wav_path: Path, duration_sec: float, language: str) -> dict[str, Any]:
    import funasr.models.sense_voice.model  # noqa: F401
    import torch
    from funasr import AutoModel
    from funasr.utils.postprocess_utils import rich_transcription_postprocess

    set_cache_env()
    t0 = time.perf_counter()
    model = AutoModel(
        model=str(SENSEVOICE_MODEL_DIR) if (SENSEVOICE_MODEL_DIR / "model.pt").exists() else "iic/SenseVoiceSmall",
        trust_remote_code=True,
        vad_model=str(FSMN_VAD_MODEL_DIR) if (FSMN_VAD_MODEL_DIR / "model.pt").exists() else "fsmn-vad",
        vad_kwargs={"max_single_segment_time": 30000},
        device="cuda:0",
        disable_update=True,
    )
    load_sec = round(time.perf_counter() - t0, 2)
    lang_map = {"auto": "auto", "zh": "zh", "en": "en", "yue": "yue", "ja": "ja", "ko": "ko"}
    t_inf0 = time.perf_counter()
    res = model.generate(
        input=str(wav_path),
        cache={},
        language=lang_map.get(language, "auto"),
        use_itn=True,
        batch_size_s=60,
        merge_vad=True,
        merge_length_s=15,
    )
    infer_sec = round(time.perf_counter() - t_inf0, 2)
    text = "\n".join(
        rich_transcription_postprocess(x.get("text", "")).strip()
        for x in (res or [])
        if x.get("text")
    ).strip()
    torch_peak_mb = round(torch.cuda.max_memory_allocated() / 1048576.0, 1)
    del model
    gc.collect()
    torch.cuda.empty_cache()

    return {
        "engine": "sensevoice",
        "model_id": MODEL_IDS["sensevoice"],
        "load_sec": load_sec,
        "infer_sec": infer_sec,
        "torch_peak_mb": torch_peak_mb,
        "timestamp_granularity": "none",
        "rows": [{"index": 0, "start_sec": 0.0, "end_sec": duration_sec, "duration_sec": duration_sec, "text": text, "ok": True}],
        "failed_chunks": [],
        "srt_cues": [],
    }


def _run_whisper_worker(wav_path: Path, language: str, hotwords: str) -> dict[str, Any]:
    from faster_whisper import WhisperModel

    set_cache_env()
    t0 = time.perf_counter()
    model = WhisperModel("large-v3", device="cuda", compute_type="int8_float16", local_files_only=True)
    load_sec = round(time.perf_counter() - t0, 2)
    lang_arg = None if language == "auto" else language
    t_inf0 = time.perf_counter()
    segments, info = model.transcribe(
        str(wav_path),
        language=lang_arg,
        initial_prompt=hotwords.strip() if hotwords.strip() else None,
        vad_filter=True,
        beam_size=5,
        word_timestamps=False,
    )
    cues: list[tuple[float, float, str]] = []
    lines: list[str] = []
    for seg in segments:
        txt = seg.text.strip()
        if txt:
            cues.append((float(seg.start), float(seg.end), txt))
            lines.append(txt)
    infer_sec = round(time.perf_counter() - t_inf0, 2)
    del model
    gc.collect()

    dur = float(getattr(info, "duration", 0.0) or 0.0)
    return {
        "engine": "whisper",
        "model_id": MODEL_IDS["whisper"],
        "detected_language": getattr(info, "language", language),
        "load_sec": load_sec,
        "infer_sec": infer_sec,
        "torch_peak_mb": 0.0,
        "timestamp_granularity": "segment",
        "rows": [{"index": 0, "start_sec": 0.0, "end_sec": dur, "duration_sec": dur, "text": "\n".join(lines), "ok": True}],
        "failed_chunks": [],
        "srt_cues": cues,
    }


def _worker_main(args: argparse.Namespace) -> int:
    """Internal entry point executed strictly inside SOCIAL_TOOL_LAB_ASR_VENV."""
    out_dir = Path(args.out).resolve()
    wav_path = Path(args.worker_wav).resolve()
    chunks_path = Path(args.worker_chunks).resolve()
    out_json = Path(args.worker_out_json).resolve()
    chunks = json.loads(chunks_path.read_text(encoding="utf-8"))
    duration_sec = wav_duration(wav_path)

    sampler = VramSampler()
    sampler.start()
    try:
        if args.worker_engine == "qwen3":
            result = _run_qwen3_worker(chunks, args.language, args.hotwords or "")
        elif args.worker_engine == "firered":
            result = _run_firered_worker(chunks)
        elif args.worker_engine == "sensevoice":
            result = _run_sensevoice_worker(wav_path, duration_sec, args.language)
        elif args.worker_engine == "whisper":
            result = _run_whisper_worker(wav_path, args.language, args.hotwords or "")
        else:
            raise ValueError(f"Unknown worker engine: {args.worker_engine}")
    finally:
        vram = sampler.stop()

    result["vram_nvidia_smi"] = vram
    result["duration_sec"] = round(duration_sec, 3)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if not result.get("failed_chunks") else 2


# ---------------------------------------------------------------------------
# Dual-diff report generator
# ---------------------------------------------------------------------------

def write_dual_diff_md(
    dest: Path,
    qwen_res: dict[str, Any],
    fr_res: dict[str, Any],
    duration_sec: float,
    hotwords: str,
) -> None:
    lines = [
        "# Dual-Engine Transcript Comparison (Qwen3-ASR-1.7B vs FireRedASR2-AED)",
        "",
        f"- **Generated**: {utc_now_iso()}",
        f"- **Audio Duration**: {duration_sec:.2f}s ({format_hms(duration_sec)})",
        f"- **Hotwords Context (Qwen3)**: `{hotwords or '(none)'}`",
        f"- **Qwen3-ASR-1.7B**: load={qwen_res.get('load_sec')}s, infer={qwen_res.get('infer_sec')}s, peak_vram={qwen_res.get('vram_nvidia_smi', {}).get('peak_total_mb')} MiB, failed={len(qwen_res.get('failed_chunks') or [])}",
        f"- **FireRedASR2-AED**: load={fr_res.get('load_sec')}s, infer={fr_res.get('infer_sec')}s, avg_conf={fr_res.get('avg_confidence')}, peak_vram={fr_res.get('vram_nvidia_smi', {}).get('peak_total_mb')} MiB, failed={len(fr_res.get('failed_chunks') or [])}",
        "",
        "## Time-Aligned Side-by-Side Segments",
        "",
    ]
    q_rows = qwen_res.get("rows") or []
    f_rows = fr_res.get("rows") or []
    for qr in q_rows:
        qs, qe = float(qr["start_sec"]), float(qr["end_sec"])
        overlapping_fr = [
            fr for fr in f_rows
            if float(fr["end_sec"]) > qs + 0.05 and float(fr["start_sec"]) < qe - 0.05
        ]
        fr_text = " ".join((x.get("text") or "").strip() for x in overlapping_fr if (x.get("text") or "").strip())
        confs = [x.get("confidence") for x in overlapping_fr if isinstance(x.get("confidence"), (int, float))]
        conf_note = f" (avg conf {sum(confs)/len(confs):.3f})" if confs else ""
        lines.append(f"### [{format_hms(qs)} - {format_hms(qe)}]")
        lines.append("")
        lines.append("**Qwen3-ASR-1.7B**:")
        lines.append(f"> {(qr.get('text') or '(empty)').strip()}")
        lines.append("")
        lines.append(f"**FireRedASR2-AED**{conf_note}:")
        lines.append(f"> {fr_text or '(empty)'}")
        lines.append("")
    dest.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Doctor mode
# ---------------------------------------------------------------------------

def run_doctor() -> int:
    ffmpeg, ffprobe, ff_dir = find_ffmpeg_pair()
    has_venv = ASR_VENV_PYTHON.exists()
    cuda_info: dict[str, Any] = {"checked": False}
    if has_venv:
        probe_py = (
            "import json, torch; "
            "out = {'torch': torch.__version__, 'cuda': torch.cuda.is_available(), "
            "'gpu': torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}; "
            "exec('for m in [\"transformers\",\"faster_whisper\",\"funasr\",\"kaldi_native_fbank\",\"soundfile\"]:\\n"
            " try:\\n  mod=__import__(m); out[m]=getattr(mod,\"__version__\",\"ok\")\\n"
            " except Exception as e:\\n  out[m]=\"MISSING:\"+str(e)[:60]'); "
            "print(json.dumps(out))"
        )
        code, out, err = run_cmd([str(ASR_VENV_PYTHON), "-c", probe_py], timeout=30)
        if code == 0 and out.strip():
            try:
                cuda_info = json.loads(out.strip().splitlines()[-1])
                cuda_info["checked"] = True
            except Exception:
                cuda_info = {"checked": False, "error": (err or out)[:200]}
        else:
            cuda_info = {"checked": False, "error": (err or out)[:200]}

    cuda_ok = bool(cuda_info.get("cuda"))
    qwen_ok = has_venv and cuda_ok and has_local_qwen3() and not str(cuda_info.get("transformers", "")).startswith("MISSING")
    fr_ok = has_venv and cuda_ok and has_local_firered() and not str(cuda_info.get("kaldi_native_fbank", "")).startswith("MISSING")
    sv_ok = has_venv and has_local_sensevoice() and not str(cuda_info.get("funasr", "")).startswith("MISSING")
    wh_ok = has_venv and cuda_ok and has_local_whisper() and not str(cuda_info.get("faster_whisper", "")).startswith("MISSING")
    ag_slice_ok = bool(ffmpeg)

    engines = {
        "qwen3": {"ready": qwen_ok, "model_dir": str(QWEN3_MODEL_DIR), "model_present": has_local_qwen3()},
        "firered": {"ready": fr_ok, "repo_dir": str(FIRERED_REPO_DIR), "model_dir": str(FIRERED_MODEL_DIR), "model_present": has_local_firered()},
        "dual": {"ready": qwen_ok and fr_ok},
        "sensevoice": {"ready": sv_ok, "model_dir": str(SENSEVOICE_MODEL_DIR), "model_present": has_local_sensevoice()},
        "whisper": {"ready": wh_ok, "cache_dir": str(WHISPER_CACHE_DIR), "model_present": has_local_whisper()},
        "antigravity-slice": {"ready": ag_slice_ok, "max_slice_minutes": MAX_SLICE_MINUTES},
    }
    report = {
        "ok": True,
        "generated_at": utc_now_iso(),
        "machine": os.environ.get("COMPUTERNAME") or socket.gethostname(),
        "python": sys.executable,
        "asr_venv_python": str(ASR_VENV_PYTHON) if has_venv else None,
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "ffmpeg_dir": ff_dir,
        "default_auto_engine": DEFAULT_AUTO_ENGINE,
        "paid_cloud_apis": False,
        "cuda_env": cuda_info,
        "engines": engines,
    }
    emit_json(report)
    return 0


# ---------------------------------------------------------------------------
# Engine selection & orchestrator
# ---------------------------------------------------------------------------

def resolve_auto_engine() -> str:
    if ASR_VENV_PYTHON.exists():
        if DEFAULT_AUTO_ENGINE == "qwen3" and has_local_qwen3():
            return "qwen3"
        if DEFAULT_AUTO_ENGINE == "firered" and has_local_firered():
            return "firered"
        if has_local_qwen3():
            return "qwen3"
        if has_local_firered():
            return "firered"
        if has_local_whisper():
            return "whisper"
        if has_local_sensevoice():
            return "sensevoice"
    return "antigravity-slice"


def invoke_worker_subprocess(
    worker_engine: str,
    wav_path: Path,
    chunks_path: Path,
    out_dir: Path,
    out_json: Path,
    language: str,
    hotwords: str,
    ff_dir: str | None,
) -> dict[str, Any]:
    cmd = [
        str(ASR_VENV_PYTHON),
        str(Path(__file__).resolve()),
        "--worker-engine",
        worker_engine,
        "--worker-wav",
        str(wav_path),
        "--worker-chunks",
        str(chunks_path),
        "--worker-out-json",
        str(out_json),
        "--out",
        str(out_dir),
        "--language",
        language,
        "--hotwords",
        hotwords,
        str(wav_path),
    ]
    code, out, err = run_cmd(cmd, timeout=3600, extra_path=ff_dir)
    if not out_json.exists():
        raise RuntimeError(
            f"Worker '{worker_engine}' failed before writing output (exit {code}): {(err or out).strip()[-600:]}"
        )
    data = json.loads(out_json.read_text(encoding="utf-8"))
    if code != 0 and not data.get("failed_chunks"):
        raise RuntimeError(f"Worker '{worker_engine}' exited {code}: {(err or out).strip()[-400:]}")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(
        description="High-quality local-only ASR transcription (ZERO paid cloud APIs)."
    )
    parser.add_argument("media", nargs="?", help="Input audio or video file path.")
    parser.add_argument("--out", default="./transcript_out", help="Output directory.")
    parser.add_argument("--engine", default="auto", choices=SUPPORTED_ENGINES)
    parser.add_argument("--language", default="auto", choices=SUPPORTED_LANGUAGES)
    parser.add_argument("--hotwords", default="", help="Comma-separated domain jargon/terms for context bias.")
    parser.add_argument("--chunk-sec", type=int, default=90, help="Target max chunk length in seconds (local GPU engines).")
    parser.add_argument("--slice-minutes", type=int, default=18, help="Max MP3 slice duration in minutes for antigravity-slice (<=29).")
    parser.add_argument("--allow-remote-worker", "--allow-remote-pc2", dest="allow_remote_worker", action="store_true", help="When local ASR venv is absent, check SOCIAL_TOOL_LAB_PEER_ORCA_ENV reachability before falling back to antigravity-slice.")
    parser.add_argument("--doctor", action="store_true", help="Report engine readiness JSON and exit.")
    # Internal worker arguments
    parser.add_argument("--worker-engine", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--worker-wav", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--worker-chunks", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--worker-out-json", default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.worker_engine:
        return _worker_main(args)

    if args.doctor:
        return run_doctor()

    if not args.media:
        parser.error("Provide an input audio/video file path (or use --doctor).")
    if args.chunk_sec < 10 or args.chunk_sec > 300:
        parser.error("--chunk-sec must be between 10 and 300.")

    media_path = Path(args.media).resolve()
    if not media_path.exists() or not media_path.is_file():
        emit_json({"ok": False, "error": f"Media file not found: {media_path}"})
        return 1

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg, ffprobe, ff_dir = find_ffmpeg_pair()
    if not ffmpeg:
        emit_json({"ok": False, "error": "ffmpeg executable not found on PATH or known Windows locations."})
        return 1

    t_all0 = time.perf_counter()
    requested = args.engine
    resolved = resolve_auto_engine() if requested == "auto" else requested

    # Direct antigravity-slice request
    if resolved == "antigravity-slice":
        meta = run_antigravity_slice(
            media_path, out_dir, args.slice_minutes, ffmpeg, ffprobe, args.hotwords, reason="explicit_or_no_local_gpu"
        )
        meta["requested_engine"] = requested
        meta["elapsed_sec"] = round(time.perf_counter() - t_all0, 2)
        emit_json(meta)
        return 0

    # Optional remote GPU worker routing when local ASR venv is absent
    if resolved in GPU_ENGINES and not ASR_VENV_PYTHON.exists():
        if args.allow_remote_worker:
            peer_status = check_remote_worker_orca()
            if peer_status.get("reachable"):
                src_sha = compute_sha256(media_path)
                peer_ssh = os.environ.get("SOCIAL_TOOL_LAB_PEER_HOST", "<remote-gpu-host>").strip() or "<remote-gpu-host>"
                handoff = {
                    "ok": True,
                    "mode": "remote_worker_handoff",
                    "requested_engine": requested,
                    "target_engine": resolved,
                    "source_media": str(media_path),
                    "source_sha256": src_sha,
                    "remote_orca_status": peer_status,
                    "instructions": [
                        f"1. Copy {media_path} to your remote GPU worker staging dir (e.g. via scp to {peer_ssh} or your cloud offload script).",
                        f"2. Run on remote worker: python scripts/hq_transcribe.py <remote_media_path> --out <remote_out_dir> --engine {resolved} --language {args.language}" + (f' --hotwords "{args.hotwords}"' if args.hotwords else ""),
                        "3. Pull transcript_raw.txt, transcript_raw.srt, transcript_meta.json back to local --out.",
                    ],
                }
                emit_json(handoff)
                return 0
            fallback_reason = f"remote_worker_unreachable: {peer_status.get('reason') or peer_status.get('state')}"
        else:
            fallback_reason = "no_local_venv_asr"

        meta = run_antigravity_slice(
            media_path, out_dir, args.slice_minutes, ffmpeg, ffprobe, args.hotwords, reason=fallback_reason
        )
        meta["requested_engine"] = requested
        meta["warnings"].append(f"Fell back to antigravity-slice ({fallback_reason}).")
        meta["elapsed_sec"] = round(time.perf_counter() - t_all0, 2)
        emit_json(meta)
        return 0

    # Local GPU execution
    wav_path = out_dir / "_audio.16k.wav"
    duration_sec = extract_16k_wav(ffmpeg, media_path, wav_path)
    source_sha256 = compute_sha256(media_path)
    warnings: list[str] = []

    with tempfile.TemporaryDirectory(dir=out_dir, prefix="_hq_chunks_") as tmp:
        tmp_dir = Path(tmp)
        results_by_engine: dict[str, dict[str, Any]] = {}
        chunk_strategy = "single"
        chunk_count = 1
        engines_to_run = ["qwen3", "firered"] if resolved == "dual" else [resolved]

        for eng in engines_to_run:
            if eng in {"qwen3", "firered"}:
                eff_chunk_sec = (
                    min(args.chunk_sec, FIRERED_MAX_CHUNK_SEC)
                    if eng == "firered"
                    else args.chunk_sec
                )
                plan, strategy = plan_chunks(
                    wav_path,
                    ffmpeg,
                    float(eff_chunk_sec),
                    use_fsmn_vad=(FSMN_VAD_MODEL_DIR / "model.pt").exists(),
                )
                # Always keep chunk strategy descriptive; note ffmpeg silencedetect fallback when orchestrating from system Python
                chunk_strategy = strategy
                chunks = write_wav_chunks(wav_path, plan, tmp_dir / eng)
                if eng == "qwen3" or resolved != "dual":
                    chunk_count = len(chunks)
            else:
                chunks = [
                    {
                        "index": 0,
                        "start_sec": 0.0,
                        "end_sec": round(duration_sec, 3),
                        "duration_sec": round(duration_sec, 3),
                        "wav_path": str(wav_path),
                    }
                ]
                chunk_strategy = "internal-vad"
                chunk_count = 1

            cjson = tmp_dir / f"chunks_{eng}.json"
            rjson = tmp_dir / f"result_{eng}.json"
            cjson.write_text(json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8")

            worker_res = invoke_worker_subprocess(
                worker_engine=eng,
                wav_path=wav_path,
                chunks_path=cjson,
                out_dir=out_dir,
                out_json=rjson,
                language=args.language,
                hotwords=args.hotwords,
                ff_dir=ff_dir,
            )
            results_by_engine[eng] = worker_res

    failed_chunks: list[dict[str, Any]] = []
    for eng, r in results_by_engine.items():
        for fc in r.get("failed_chunks") or []:
            failed_chunks.append({"engine": eng, **fc})

    raw_txt_path = out_dir / "transcript_raw.txt"
    raw_srt_path = out_dir / "transcript_raw.srt"
    extra_files: dict[str, str] = {}

    if resolved == "dual":
        qr = results_by_engine["qwen3"]
        fr = results_by_engine["firered"]
        q_txt_path = out_dir / "transcript_qwen3.txt"
        f_txt_path = out_dir / "transcript_firered.txt"
        q_srt_path = out_dir / "transcript_qwen3.srt"
        f_srt_path = out_dir / "transcript_firered.srt"
        diff_path = out_dir / "transcript_dual_diff.md"

        q_txt_path.write_text(format_chunk_transcript(qr["rows"]), encoding="utf-8")
        f_txt_path.write_text(format_chunk_transcript(fr["rows"]), encoding="utf-8")
        if qr.get("srt_cues"):
            q_srt_path.write_text(build_srt_from_cues(qr["srt_cues"]), encoding="utf-8")
        if fr.get("srt_cues"):
            f_srt_path.write_text(build_srt_from_cues(fr["srt_cues"]), encoding="utf-8")
        write_dual_diff_md(diff_path, qr, fr, duration_sec, args.hotwords)

        # Primary transcript_raw uses Qwen3 (punctuated, cased, hotword-biased); SRT uses FireRed word-aligned cues
        shutil.copy2(q_txt_path, raw_txt_path)
        if f_srt_path.exists():
            shutil.copy2(f_srt_path, raw_srt_path)
        elif q_srt_path.exists():
            shutil.copy2(q_srt_path, raw_srt_path)

        extra_files = {
            "transcript_qwen3": str(q_txt_path),
            "transcript_firered": str(f_txt_path),
            "transcript_qwen3_srt": str(q_srt_path) if q_srt_path.exists() else "",
            "transcript_firered_srt": str(f_srt_path) if f_srt_path.exists() else "",
            "transcript_dual_diff": str(diff_path),
        }
        vram_peak = max(
            qr.get("vram_nvidia_smi", {}).get("peak_total_mb", 0),
            fr.get("vram_nvidia_smi", {}).get("peak_total_mb", 0),
        )
        torch_peak = max(float(qr.get("torch_peak_mb", 0.0)), float(fr.get("torch_peak_mb", 0.0)))
        model_id = f"{MODEL_IDS['qwen3']} + {MODEL_IDS['firered']}"
    else:
        r = results_by_engine[resolved]
        raw_txt_path.write_text(format_chunk_transcript(r["rows"]), encoding="utf-8")
        if r.get("srt_cues"):
            raw_srt_path.write_text(build_srt_from_cues(r["srt_cues"]), encoding="utf-8")
        vram_peak = int(r.get("vram_nvidia_smi", {}).get("peak_total_mb", 0))
        torch_peak = float(r.get("torch_peak_mb", 0.0))
        model_id = r.get("model_id", MODEL_IDS.get(resolved, resolved))

    elapsed = round(time.perf_counter() - t_all0, 2)
    rtf = round(elapsed / duration_sec, 4) if duration_sec > 0 else 0.0

    ok = len(failed_chunks) == 0 and raw_txt_path.exists() and raw_txt_path.stat().st_size > 0
    meta = {
        "ok": ok,
        "generated_at": utc_now_iso(),
        "engine_used": resolved,
        "requested_engine": requested,
        "model_id": model_id,
        "source_media": str(media_path),
        "source_sha256": source_sha256,
        "audio_wav": str(wav_path),
        "duration_sec": round(duration_sec, 3),
        "language": args.language,
        "hotwords": args.hotwords,
        "chunk_sec": args.chunk_sec,
        "chunk_strategy": chunk_strategy,
        "chunk_count": chunk_count,
        "failed_chunks": failed_chunks,
        "vram_peak_mb": vram_peak,
        "torch_peak_mb": torch_peak,
        "elapsed_sec": elapsed,
        "rtf": rtf,
        "transcript_raw": str(raw_txt_path) if raw_txt_path.exists() else "",
        "transcript_srt": str(raw_srt_path) if raw_srt_path.exists() else "",
        "extra_files": extra_files,
        "warnings": warnings,
    }
    meta_path = out_dir / "transcript_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    meta["meta_file"] = str(meta_path)

    emit_json(meta)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

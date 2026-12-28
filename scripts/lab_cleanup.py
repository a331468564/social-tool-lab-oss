#!/usr/bin/env python3
"""Grade-based cleanup utility for social-tool-lab workspaces."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HEAVY_SUBDIRS = {
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    "target",
    ".next",
}

MODES = ("auto", "tool", "playbook", "hybrid")

PRESERVED_RAW_FILES = {"manifest.json", "source_summary.md"}
PRESERVED_PLAYBOOK_RAW_FILES_C = {
    "transcript_raw.txt",
    "transcript_polished.md",
    "text.txt",
    "original_post.md",
    "manifest.json",
    "source_summary.md",
}
RAW_AV_MEDIA_EXTS = {
    ".mp4",
    ".mkv",
    ".webm",
    ".mov",
    ".wav",
    ".mp3",
    ".m4a",
    ".flac",
}
AUDIO_SLICE_DIRS = {"ag_audio_slices"}
IMAGE_EXTS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".bmp",
    ".tif",
    ".tiff",
    ".heic",
    ".avif",
    ".ico",
}

BINARY_MEDIA_EXTS = {
    ".mp4",
    ".mov",
    ".mkv",
    ".avi",
    ".webm",
    ".flv",
    ".wmv",
    ".m4v",
    ".wav",
    ".flac",
    ".m4a",
    ".mp3",
    ".ogg",
    ".aac",
    ".zip",
    ".tar",
    ".gz",
    ".bz2",
    ".xz",
    ".7z",
    ".rar",
    ".iso",
    ".bin",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".pyd",
    ".whl",
    ".safetensors",
    ".gguf",
    ".pt",
    ".pth",
    ".onnx",
    ".pkl",
    ".parquet",
    ".db",
    ".sqlite",
}


def validate_lab_dir(lab_dir: Path) -> tuple[bool, str]:
    if not lab_dir.exists():
        return False, f"Directory does not exist: {lab_dir}"
    if not lab_dir.is_dir():
        return False, f"Path is not a directory: {lab_dir}"

    resolved = lab_dir.resolve()
    if resolved == resolved.parent:
        return False, f"Refusing filesystem root: {resolved}"

    # Hard block against repository roots
    for repo_marker in ("INDEX.md", "BLOCKERS_TO_FIX.md", ".git"):
        if (resolved / repo_marker).exists():
            return False, f"Refusing path containing repo root marker '{repo_marker}': {resolved}"

    if resolved.name.lower() in ("labs", "playbooks"):
        return False, f"Refusing the '{resolved.name}' container directory itself: {resolved}"

    in_allowed_folder = any(parent.name.lower() in ("labs", "playbooks") for parent in resolved.parents)
    has_lab_markers = (
        (resolved / "01_raw").exists()
        or (resolved / "REPORT.md").exists()
        or (resolved / "PLAYBOOK.md").exists()
        or (resolved / "03_verify_mvp").exists()
    )
    if not (in_allowed_folder or has_lab_markers):
        return False, (
            f"Safety guard rejected '{resolved}': must be a subdirectory inside a 'labs' or 'playbooks' folder "
            "or contain '01_raw' / 'REPORT.md' / 'PLAYBOOK.md' / '03_verify_mvp' markers."
        )
    return True, "ok"


def detect_mode(lab_dir: Path, requested_mode: str) -> str:
    if requested_mode != "auto":
        return requested_mode

    brief_path = lab_dir / "00_ITEM_BRIEF.json"
    if brief_path.is_file():
        try:
            brief = json.loads(brief_path.read_text(encoding="utf-8-sig"))
            brief_mode = str(brief.get("mode") or "").strip().lower()
            if brief_mode in ("tool", "playbook", "hybrid"):
                return brief_mode
        except (OSError, json.JSONDecodeError):
            pass

    resolved = lab_dir.resolve()
    in_playbooks = any(parent.name.lower() == "playbooks" for parent in resolved.parents)
    has_playbook_markers = (resolved / "PLAYBOOK.md").exists() or (resolved / "03_verify_mvp").exists()
    if in_playbooks or has_playbook_markers:
        if (resolved / "02_candidates").exists():
            return "hybrid"
        return "playbook"
    return "tool"


def get_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file() or path.is_symlink():
        try:
            return path.lstat().st_size
        except OSError:
            return 0
    total = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        for fname in files:
            fp = os.path.join(root, fname)
            try:
                total += os.lstat(fp).st_size
            except OSError:
                pass
    return total


def bytes_to_mb(num_bytes: int) -> float:
    return round(num_bytes / (1024 * 1024), 4)


def snapshot_sizes(lab_dir: Path) -> dict[str, int]:
    return {
        "01_raw": get_size_bytes(lab_dir / "01_raw"),
        "02_candidates": get_size_bytes(lab_dir / "02_candidates"),
        "02_research": get_size_bytes(lab_dir / "02_research"),
        "03_mvp": get_size_bytes(lab_dir / "03_mvp"),
        "03_verify_mvp": get_size_bytes(lab_dir / "03_verify_mvp"),
        "total": get_size_bytes(lab_dir),
    }


def _handle_readonly(func: Any, path: str, exc: Any) -> None:
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    except OSError:
        raise exc


def remove_path(target: Path, dry_run: bool) -> int:
    size = get_size_bytes(target)
    if dry_run:
        return size
    if target.is_symlink() or target.is_file():
        try:
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        target.unlink()
    elif target.is_dir():
        if sys.version_info >= (3, 12):
            shutil.rmtree(target, onexc=_handle_readonly)
        else:
            def _onerror(func: Any, path: str, exc_info: Any) -> None:
                os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
                func(path)
            shutil.rmtree(target, onerror=_onerror)
    return size


def is_binary_or_video_file(fpath: Path, include_images: bool = False) -> bool:
    ext = fpath.suffix.lower()
    if ext in BINARY_MEDIA_EXTS or (include_images and ext in IMAGE_EXTS):
        return True
    try:
        with fpath.open("rb") as f:
            chunk = f.read(1024)
        return b"\x00" in chunk
    except OSError:
        return False


def remove_heavy_subdirs(base_dir: Path, dry_run: bool, deleted_paths: list[str]) -> int:
    reclaimed = 0
    if not base_dir.is_dir():
        return reclaimed
    for root, dirs, _files in os.walk(base_dir, topdown=True, followlinks=False):
        prune: list[str] = []
        for dname in list(dirs):
            if dname.lower() in HEAVY_SUBDIRS:
                target = Path(root) / dname
                reclaimed += remove_path(target, dry_run)
                deleted_paths.append(str(target))
                prune.append(dname)
        for p in prune:
            dirs.remove(p)
    return reclaimed


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean up a social-tool-lab workspace according to its grade.")
    parser.add_argument("--lab-dir", required=True, help="Path to lab or playbook directory.")
    parser.add_argument("--grade", required=True, choices=("A", "B", "C", "D"))
    parser.add_argument("--mode", default="auto", choices=MODES, help="Workspace mode (default: auto-detect).")
    parser.add_argument("--branch", default=None, help="Orca branch name for remove_worktree_cmd.")
    parser.add_argument("--dry-run", action="store_true", help="Simulate deletions without modifying disk.")
    args = parser.parse_args()

    lab_dir = Path(args.lab_dir).resolve()
    ok, reason = validate_lab_dir(lab_dir)
    if not ok:
        print(json.dumps({"ok": False, "error": reason}, ensure_ascii=False, indent=2))
        return 1

    mode = detect_mode(lab_dir, args.mode)
    is_playbook_like = mode in ("playbook", "hybrid")

    before = snapshot_sizes(lab_dir)
    deleted_paths: list[str] = []
    warnings: list[str] = []
    estimated_reclaimed = 0

    cand_dir = lab_dir / "02_candidates"
    research_dir = lab_dir / "02_research"
    mvp_dir = lab_dir / "03_mvp"
    verify_mvp_dir = lab_dir / "03_verify_mvp"
    raw_dir = lab_dir / "01_raw"

    if args.grade == "A":
        if is_playbook_like:
            cleanup_label = "保留完整 Worktree · 方法立用"
            if not (lab_dir / "PLAYBOOK.md").is_file():
                warnings.append("missing_required_doc: PLAYBOOK.md")
            if not (lab_dir / "ADOPTION_PLAN.md").is_file():
                warnings.append("missing_required_doc: ADOPTION_PLAN.md")
        else:
            cleanup_label = "保留完整 Worktree · 立用"
            if not (lab_dir / "ADOPTION_PLAN.md").is_file():
                warnings.append("missing_required_doc: ADOPTION_PLAN.md")
    elif args.grade == "B":
        if is_playbook_like:
            cleanup_label = "保留完整 Worktree · 方法待改造"
            if not (lab_dir / "PLAYBOOK.md").is_file():
                warnings.append("missing_required_doc: PLAYBOOK.md")
            if not (lab_dir / "REFACTOR_NOTES.md").is_file():
                warnings.append("missing_required_doc: REFACTOR_NOTES.md")
        else:
            cleanup_label = "保留完整 Worktree · 待改造"
            if not (lab_dir / "REFACTOR_NOTES.md").is_file():
                warnings.append("missing_required_doc: REFACTOR_NOTES.md")
    elif args.grade == "C":
        if is_playbook_like:
            cleanup_label = "已清理重依赖与原始音视频 · 保留转录稿与方法卡 · 可删分支"
            if cand_dir.exists():
                estimated_reclaimed += remove_path(cand_dir, args.dry_run)
                deleted_paths.append(str(cand_dir))
            estimated_reclaimed += remove_heavy_subdirs(verify_mvp_dir, args.dry_run, deleted_paths)
            estimated_reclaimed += remove_heavy_subdirs(mvp_dir, args.dry_run, deleted_paths)
            if raw_dir.is_dir():
                for root, dirs, files in os.walk(raw_dir, topdown=True, followlinks=False):
                    root_path = Path(root)
                    prune: list[str] = []
                    for dname in list(dirs):
                        if dname.lower() in AUDIO_SLICE_DIRS:
                            target = root_path / dname
                            estimated_reclaimed += remove_path(target, args.dry_run)
                            deleted_paths.append(str(target))
                            prune.append(dname)
                    for p in prune:
                        dirs.remove(p)
                    for fname in files:
                        fp = root_path / fname
                        if (
                            root_path.resolve() == raw_dir.resolve()
                            and fp.name.lower() in PRESERVED_PLAYBOOK_RAW_FILES_C
                        ):
                            continue
                        if fp.suffix.lower() in RAW_AV_MEDIA_EXTS:
                            estimated_reclaimed += remove_path(fp, args.dry_run)
                            deleted_paths.append(str(fp))
        else:
            cleanup_label = "已清理竞品源码与重依赖 · 可删分支"
            if cand_dir.exists():
                estimated_reclaimed += remove_path(cand_dir, args.dry_run)
                deleted_paths.append(str(cand_dir))
            estimated_reclaimed += remove_heavy_subdirs(mvp_dir, args.dry_run, deleted_paths)
    else:  # Grade D
        if is_playbook_like:
            cleanup_label = "已彻底清除源码、方法卡与媒体 · 仅留避坑简报与证伪账本 · 待删分支"
            for target_dir in (cand_dir, mvp_dir, verify_mvp_dir):
                if target_dir.exists():
                    estimated_reclaimed += remove_path(target_dir, args.dry_run)
                    deleted_paths.append(str(target_dir))
            for doc_name in ("PLAYBOOK.md", "ADOPTION_PLAN.md", "REFACTOR_NOTES.md"):
                doc_path = lab_dir / doc_name
                if doc_path.exists():
                    estimated_reclaimed += remove_path(doc_path, args.dry_run)
                    deleted_paths.append(str(doc_path))
            if raw_dir.is_dir():
                for entry in list(raw_dir.iterdir()):
                    if entry.is_file() and entry.name.lower() in PRESERVED_RAW_FILES:
                        continue
                    estimated_reclaimed += remove_path(entry, args.dry_run)
                    deleted_paths.append(str(entry))
            if research_dir.is_dir():
                for entry in list(research_dir.iterdir()):
                    if entry.is_file() and entry.name.lower() == "claims.jsonl":
                        continue
                    estimated_reclaimed += remove_path(entry, args.dry_run)
                    deleted_paths.append(str(entry))
                # If claims.jsonl is absent, remove empty 02_research dir after cleanup
                if not args.dry_run and not any(research_dir.iterdir()):
                    remove_path(research_dir, dry_run=False)
        else:
            cleanup_label = "已彻底清除源码与依赖 · 仅留避坑简报 · 待删分支"
            for target_dir in (cand_dir, mvp_dir):
                if target_dir.exists():
                    estimated_reclaimed += remove_path(target_dir, args.dry_run)
                    deleted_paths.append(str(target_dir))
            if raw_dir.is_dir():
                for root, _dirs, files in os.walk(raw_dir, followlinks=False):
                    for fname in files:
                        fp = Path(root) / fname
                        if fp.name.lower() in PRESERVED_RAW_FILES and Path(root).resolve() == raw_dir.resolve():
                            continue
                        if is_binary_or_video_file(fp):
                            estimated_reclaimed += remove_path(fp, args.dry_run)
                            deleted_paths.append(str(fp))

    if args.dry_run:
        after_total = max(0, before["total"] - estimated_reclaimed)
        reclaimed_bytes = estimated_reclaimed
        after = dict(before)
        after["total"] = after_total
    else:
        after = snapshot_sizes(lab_dir)
        reclaimed_bytes = max(0, before["total"] - after["total"])

    remove_cmd = (
        f"orca worktree rm --worktree branch:{args.branch} --delete-branch --json"
        if args.branch
        else None
    )

    payload = {
        "ok": True,
        "dry_run": args.dry_run,
        "lab_dir": str(lab_dir),
        "mode": mode,
        "grade": args.grade,
        "cleanup_state_label": cleanup_label,
        "warnings": warnings,
        "before_mb": {k: bytes_to_mb(v) for k, v in before.items()},
        "after_mb": {k: bytes_to_mb(v) for k, v in after.items()},
        "reclaimed_bytes": reclaimed_bytes,
        "reclaimed_mb": bytes_to_mb(reclaimed_bytes),
        "remaining_mb": bytes_to_mb(after["total"]),
        "deleted_paths": deleted_paths,
        "remove_worktree_cmd": remove_cmd,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

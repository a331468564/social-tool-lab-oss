#!/usr/bin/env python3
"""Apply Orca four-fold rating metadata and update INDEX.md + BLOCKERS_TO_FIX.md."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

GRADE_MAP: dict[str, dict[str, str]] = {
    "A": {
        "emoji": "🟢",
        "status": "in-review",
        "unread_flag": "--unread",
        "label": "立用",
    },
    "B": {
        "emoji": "🟡",
        "status": "in-review",
        "unread_flag": "--unread",
        "label": "改造",
    },
    "C": {
        "emoji": "⚪",
        "status": "completed",
        "unread_flag": "--read",
        "label": "暂不用·可删",
    },
    "D": {
        "emoji": "🔴",
        "status": "completed",
        "unread_flag": "--read",
        "label": "避坑·待删",
    },
}

MODES = ("tool", "playbook", "hybrid")
MODE_LABELS: dict[str, str] = {
    "tool": "工具",
    "playbook": "方法",
    "hybrid": "混合",
}

CATEGORIES = ("agent", "coding", "media", "growth", "ops", "ui", "data", "misc")


def get_orca_cmd() -> str:
    return os.environ.get("ORCA_CLI_COMMAND") or "orca"


def truncate_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def esc_cell(val: str) -> str:
    cleaned = str(val).replace("\r", " ").replace("\n", " ").strip()
    return cleaned.replace("|", r"\|")


def build_grade_meta(grade: str, mode: str) -> dict[str, str]:
    base = GRADE_MAP[grade]
    mode_label = MODE_LABELS[mode]
    return {
        **base,
        "mode": mode,
        "mode_label": mode_label,
        "card_tag": f"{base['emoji']}[{grade}·{mode_label}]",
        "chat_tag": f"{base['emoji']}[{grade}级·{mode_label}]",
    }


def build_display_name(meta: dict[str, str], date: str, category: str, title: str) -> str:
    prefix = f"{meta['card_tag']} {date} {category} · "
    if len(prefix) + len(title) <= 64:
        return prefix + title
    avail = 64 - len(prefix)
    if avail <= 1:
        return truncate_text(prefix + title, 64)
    return prefix + truncate_text(title, avail)


def build_comment(meta: dict[str, str], verdict: str, matched: str) -> str:
    raw = f"{meta['label']}｜{verdict}｜适配:{matched}"
    return truncate_text(raw, 120)


def build_chat_name(meta: dict[str, str], date: str, category: str, title: str) -> str:
    return f"{meta['chat_tag']} {date} {category} · {title}"


def run_cmd(cmd: list[str], timeout: int = 15) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        return {
            "ok": proc.returncode == 0,
            "exit_code": proc.returncode,
            "cmd": cmd,
            "stdout": proc.stdout.strip()[:1000],
            "stderr": proc.stderr.strip()[:1000],
        }
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return {
            "ok": False,
            "exit_code": -1,
            "cmd": cmd,
            "stdout": "",
            "stderr": str(exc),
        }


def detect_single_session(orca_cmd: str, worktree: str) -> tuple[str | None, dict[str, Any]]:
    res = run_cmd([orca_cmd, "agent", "list", "--worktree", worktree, "--json"])
    if not res["ok"]:
        return None, {"detected": False, "reason": res["stderr"] or "agent list failed"}

    try:
        payload = json.loads(res["stdout"])
    except json.JSONDecodeError as exc:
        return None, {"detected": False, "reason": f"invalid JSON: {exc}"}

    candidates: list[str] = []
    items: list[Any] = []
    if isinstance(payload, dict):
        result = payload.get("result")
        if isinstance(result, dict):
            for key in ("agents", "sessions", "items"):
                if isinstance(result.get(key), list):
                    items = result[key]
                    break
        elif isinstance(result, list):
            items = result
        elif isinstance(payload.get("agents"), list):
            items = payload["agents"]
    elif isinstance(payload, list):
        items = payload

    for item in items:
        if not isinstance(item, dict):
            continue
        state = str(item.get("state") or "").lower()
        if state in ("done", "exited", "closed"):
            continue
        sid = item.get("orcaSessionId") or item.get("sessionId") or item.get("id")
        if isinstance(sid, str) and sid.strip():
            sid = sid.strip()
            if sid.startswith("orca_session_id:") or item.get("kind") == "chat" or "chat" in str(item.get("type") or "").lower():
                candidates.append(sid)

    unique = list(dict.fromkeys(candidates))
    if len(unique) == 1:
        return unique[0], {"detected": True, "session": unique[0]}
    return None, {"detected": False, "reason": f"expected 1 active chat session, found {len(unique)}", "candidates": unique}


def replace_between_markers(text: str, start_marker: str, end_marker: str, new_body: str) -> str:
    s_idx = text.find(start_marker)
    e_idx = text.find(end_marker)
    if s_idx == -1 or e_idx == -1 or e_idx < s_idx:
        raise ValueError(f"Markers not found or inverted: {start_marker} .. {end_marker}")
    head = text[: s_idx + len(start_marker)]
    tail = text[e_idx:]
    if new_body:
        return f"{head}\n{new_body}\n{tail}"
    return f"{head}\n{tail}"


def update_index_md(index_path: Path, row: str, branch: str) -> dict[str, Any]:
    if not index_path.is_file():
        return {"ok": False, "error": f"INDEX.md not found: {index_path}"}
    text = index_path.read_text(encoding="utf-8")
    start_marker = "<!-- ROWS_START -->"
    end_marker = "<!-- ROWS_END -->"
    s_idx = text.find(start_marker)
    e_idx = text.find(end_marker)
    if s_idx == -1 or e_idx == -1 or e_idx < s_idx:
        return {"ok": False, "error": f"Markers missing in {index_path}"}

    inner = text[s_idx + len(start_marker) : e_idx].strip()
    lines = [ln for ln in inner.splitlines() if ln.strip()]
    needle = f"`{esc_cell(branch)}`"
    updated = False
    for idx, ln in enumerate(lines):
        if needle in ln:
            lines[idx] = row
            updated = True
            break
    if not updated:
        lines.insert(0, row)

    new_text = replace_between_markers(text, start_marker, end_marker, "\n".join(lines))
    index_path.write_text(new_text, encoding="utf-8")
    return {"ok": True, "path": str(index_path), "mode": "updated" if updated else "inserted", "row": row}


def parse_blockers_arg(raw: str) -> list[dict[str, str]]:
    p = Path(raw)
    if p.is_file():
        content = p.read_text(encoding="utf-8")
    else:
        content = raw
    data = json.loads(content)
    if not isinstance(data, list):
        raise ValueError("--blockers-json must be a JSON array of {platform, symptom, fix_cmd, impact}")
    out: list[dict[str, str]] = []
    for item in data:
        if not isinstance(item, dict):
            raise ValueError("Each blocker entry must be a JSON object")
        out.append(
            {
                "platform": str(item.get("platform") or "").strip(),
                "symptom": str(item.get("symptom") or "").strip(),
                "fix_cmd": str(item.get("fix_cmd") or "").strip(),
                "impact": str(item.get("impact") or "").strip(),
            }
        )
    return out


def norm_key(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace(r"\|", "|")).strip().lower()


def update_blockers_md(blockers_path: Path, blockers: list[dict[str, str]], date: str, slug: str) -> dict[str, Any]:
    if not blockers_path.is_file():
        return {"ok": False, "error": f"BLOCKERS_TO_FIX.md not found: {blockers_path}"}
    text = blockers_path.read_text(encoding="utf-8")
    start_marker = "<!-- OPEN_START -->"
    end_marker = "<!-- OPEN_END -->"
    s_idx = text.find(start_marker)
    e_idx = text.find(end_marker)
    if s_idx == -1 or e_idx == -1 or e_idx < s_idx:
        return {"ok": False, "error": f"OPEN markers missing in {blockers_path}"}

    existing_ids = [int(m) for m in re.findall(r"\bBLK-(\d+)\b", text)]
    next_num = max(existing_ids, default=0) + 1

    inner = text[s_idx + len(start_marker) : e_idx].strip()
    lines = [ln for ln in inner.splitlines() if ln.strip()]

    existing_keys: set[tuple[str, str]] = set()
    for ln in lines:
        # Split on unescaped pipes
        parts = [pt.strip() for pt in re.split(r"(?<!\\)\|", ln.strip().strip("|"))]
        if len(parts) >= 5:
            existing_keys.add((norm_key(parts[3]), norm_key(parts[4])))

    added: list[str] = []
    skipped: list[dict[str, str]] = []
    for b in blockers:
        key = (norm_key(b["platform"]), norm_key(b["symptom"]))
        if key in existing_keys:
            skipped.append(b)
            continue
        blk_id = f"BLK-{next_num:03d}"
        next_num += 1
        row = (
            f"| {blk_id} | {esc_cell(date)} | `{esc_cell(slug)}` | {esc_cell(b['platform'])} "
            f"| {esc_cell(b['symptom'])} | {esc_cell(b['fix_cmd'])} | {esc_cell(b['impact'])} | OPEN |"
        )
        lines.append(row)
        existing_keys.add(key)
        added.append(blk_id)

    if added:
        new_text = replace_between_markers(text, start_marker, end_marker, "\n".join(lines))
        blockers_path.write_text(new_text, encoding="utf-8")

    return {"ok": True, "path": str(blockers_path), "added_ids": added, "skipped_duplicates": len(skipped)}


def inspect_quality_guards(lab_dir: Path) -> dict[str, Any]:
    """Check final markdown headings for Draft leftovers and long-transcript polish retention."""
    warnings: list[dict[str, Any]] = []
    draft_hits: list[dict[str, Any]] = []
    final_docs = ("REPORT.md", "PLAYBOOK.md", "ADOPTION_PLAN.md", "REFACTOR_NOTES.md")
    for fname in final_docs:
        fpath = lab_dir / fname
        if not fpath.is_file():
            continue
        try:
            head_lines = fpath.read_text(encoding="utf-8-sig", errors="replace").splitlines()[:5]
        except OSError:
            continue
        for idx, line in enumerate(head_lines, start=1):
            if line.lstrip().startswith("#") and re.search(r"\bDraft\b|_DRAFT\b", line, re.IGNORECASE):
                hit = {"file": str(fpath), "line": idx, "text": line.strip()[:140]}
                draft_hits.append(hit)
                warnings.append({"code": "draft_heading_leftover", **hit})

    retention_info: dict[str, Any] | None = None
    raw_p = lab_dir / "01_raw" / "transcript_raw.txt"
    pol_p = lab_dir / "01_raw" / "transcript_polished.md"
    if raw_p.is_file() and pol_p.is_file():
        try:
            raw_non_ws = len(re.sub(r"\s+", "", raw_p.read_text(encoding="utf-8-sig", errors="replace")))
            pol_non_ws = len(re.sub(r"\s+", "", pol_p.read_text(encoding="utf-8-sig", errors="replace")))
            ratio = round(pol_non_ws / raw_non_ws, 4) if raw_non_ws > 0 else 1.0
            retention_info = {
                "raw_non_ws_chars": raw_non_ws,
                "polished_non_ws_chars": pol_non_ws,
                "retention_ratio": ratio,
                "threshold": 0.85,
                "passed": (raw_non_ws < 3000) or (ratio >= 0.85),
            }
            if raw_non_ws >= 3000 and ratio < 0.85:
                warnings.append(
                    {
                        "code": "transcript_polish_overcompressed",
                        "ratio": ratio,
                        "threshold": 0.85,
                        "detail": f"transcript_polished.md retained only {ratio*100:.1f}% of raw chars (<85%); re-polish in 10-15m chunks.",
                    }
                )
        except OSError:
            pass

    return {
        "checked_dir": str(lab_dir),
        "draft_hits": draft_hits,
        "transcript_retention": retention_info,
        "warnings": warnings,
    }


def open_worktree_doc_tabs(
    orca_cmd: str,
    worktree_selector: str,
    worktree_path: Path,
    report_rel_posix: str,
) -> list[dict[str, Any]]:
    """Open key markdown artifacts as tabs inside the worktree (REPORT.md last so it lands on top)."""
    rel_parent = Path(report_rel_posix).parent
    ordered_names = ("PLAYBOOK.md", "ADOPTION_PLAN.md", "REFACTOR_NOTES.md", "REPORT.md")
    opened: list[dict[str, Any]] = []
    for name in ordered_names:
        rel_path = (rel_parent / name).as_posix()
        full_path = worktree_path / rel_parent / name
        if not full_path.is_file():
            continue
        res = run_cmd([orca_cmd, "file", "open", rel_path, "--worktree", worktree_selector, "--json"], timeout=15)
        opened.append({"file": rel_path, "ok": res["ok"], "exit_code": res["exit_code"], "stderr": res["stderr"][:200]})
    return opened


def commit_worktree_local(worktree_path: Path, message: str) -> dict[str, Any]:
    """Commit non-ignored lightweight artifacts locally inside the test worktree branch (never pushes)."""
    if not worktree_path.is_dir():
        return {"ok": False, "skipped": True, "reason": f"worktree_path missing: {worktree_path}"}
    st = run_cmd(["git", "-C", str(worktree_path), "status", "--porcelain"], timeout=15)
    if not st["ok"]:
        return {"ok": False, "step": "status", "detail": st["stderr"] or st["stdout"]}
    if not st["stdout"].strip():
        return {"ok": True, "status": "clean_noop"}
    add_res = run_cmd(["git", "-C", str(worktree_path), "add", "-A"], timeout=20)
    if not add_res["ok"]:
        return {"ok": False, "step": "add", "detail": add_res["stderr"] or add_res["stdout"]}
    diff_res = run_cmd(["git", "-C", str(worktree_path), "diff", "--cached", "--name-only"], timeout=15)
    staged = [ln.strip() for ln in diff_res["stdout"].splitlines() if ln.strip()]
    if not staged:
        return {"ok": True, "status": "clean_noop"}
    cm_res = run_cmd(["git", "-C", str(worktree_path), "commit", "-m", message], timeout=25)
    return {
        "ok": cm_res["ok"],
        "status": "committed" if cm_res["ok"] else "commit_failed",
        "staged_count": len(staged),
        "stdout": cm_res["stdout"][:400],
        "stderr": cm_res["stderr"][:300],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Rate a lab in Orca and update INDEX/BLOCKERS ledgers.")
    parser.add_argument("--grade", required=True, choices=sorted(GRADE_MAP.keys()))
    parser.add_argument("--mode", default="tool", choices=MODES, help="Evaluation mode: tool, playbook, or hybrid.")
    parser.add_argument("--date", required=True)
    parser.add_argument("--category", required=True, choices=CATEGORIES)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--verdict", required=True)
    parser.add_argument("--source-platform", required=True)
    parser.add_argument("--winner", required=True)
    parser.add_argument("--matched", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--report-rel", required=True)
    parser.add_argument("--cleanup-state", required=True)
    parser.add_argument("--worktree", default="active")
    parser.add_argument("--worktree-path", default=None, help="Optional filesystem path of target worktree (auto-detected from orca worktree set JSON when omitted).")
    parser.add_argument("--session", default=None)
    parser.add_argument(
        "--repo-root",
        default=os.environ.get("SOCIAL_TOOL_LAB_ROOT") or str(Path(__file__).resolve().parent.parent),
    )
    parser.add_argument("--blockers-json", default=None)
    parser.add_argument("--commit-worktree", action="store_true", help="Commit lightweight artifacts locally inside the test worktree branch.")
    parser.add_argument("--no-open-tabs", action="store_true", help="Skip auto-opening REPORT/PLAYBOOK/REFACTOR tabs in Orca.")
    parser.add_argument("--strict-final", action="store_true", help="Fail if Draft H1 headings or <85%% transcript retention warnings are detected.")
    parser.add_argument("--skip-orca", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    meta = build_grade_meta(args.grade, args.mode)
    mode_label = meta["mode_label"]
    display_name = build_display_name(meta, args.date, args.category, args.title)
    comment = build_comment(meta, args.verdict, args.matched)
    chat_name = build_chat_name(meta, args.date, args.category, args.title)
    report_rel_posix = args.report_rel.replace("\\", "/")

    index_row = (
        f"| {esc_cell(args.date)} | {meta['emoji']} **{args.grade}级** | {mode_label} | {esc_cell(args.category)} "
        f"| {esc_cell(args.title)} | {esc_cell(args.source_platform)} | {esc_cell(args.winner)} "
        f"| {esc_cell(args.matched)} | `{esc_cell(args.branch)}` | [REPORT]({esc_cell(report_rel_posix)}) "
        f"| {esc_cell(args.cleanup_state)} |"
    )

    blockers: list[dict[str, str]] = []
    if args.blockers_json:
        try:
            blockers = parse_blockers_arg(args.blockers_json)
        except Exception as exc:
            print(json.dumps({"ok": False, "error": f"invalid --blockers-json: {exc}"}, ensure_ascii=False, indent=2))
            return 1

    orca_cmd = get_orca_cmd()
    planned_worktree_cmd = [
        orca_cmd,
        "worktree",
        "set",
        "--worktree",
        args.worktree,
        "--display-name",
        display_name,
        "--comment",
        comment,
        "--workspace-status",
        meta["status"],
        meta["unread_flag"],
        "--json",
    ]

    result: dict[str, Any] = {
        "ok": True,
        "dry_run": args.dry_run,
        "skip_orca": args.skip_orca,
        "grade": args.grade,
        "mode": args.mode,
        "mode_label": mode_label,
        "metadata": {
            "display_name": display_name,
            "display_name_len": len(display_name),
            "comment": comment,
            "comment_len": len(comment),
            "workspace_status": meta["status"],
            "unread_flag": meta["unread_flag"],
            "chat_name": chat_name,
            "card_tag": meta["card_tag"],
            "chat_tag": meta["chat_tag"],
        },
        "index_row": index_row,
        "orca_worktree_set": None,
        "orca_chat_rename": None,
        "orca_opened_tabs": None,
        "worktree_local_commit": None,
        "quality_guards": None,
        "index_update": None,
        "blockers_update": None,
    }

    if args.dry_run:
        result["planned_orca_worktree_cmd"] = planned_worktree_cmd
        if not args.no_open_tabs:
            result["planned_open_tabs_note"] = "Auto-open PLAYBOOK/ADOPTION_PLAN/REFACTOR_NOTES/REPORT.md in target worktree via orca file open"
        if args.commit_worktree:
            result["planned_commit_worktree"] = True
        if args.session:
            result["planned_orca_chat_rename_cmd"] = [
                orca_cmd,
                "chat",
                "rename",
                "--session",
                args.session,
                "--name",
                chat_name,
                "--json",
            ]
        else:
            result["planned_orca_chat_rename_note"] = "auto-detect single active session via orca agent list"
        if blockers:
            result["planned_blockers_count"] = len(blockers)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    resolved_wt_path: Path | None = Path(args.worktree_path) if args.worktree_path else None

    if not args.skip_orca:
        wt_res = run_cmd(planned_worktree_cmd)
        result["orca_worktree_set"] = wt_res
        if not wt_res["ok"]:
            result["ok"] = False
        elif not resolved_wt_path:
            try:
                wt_json = json.loads(wt_res["stdout"])
                raw_wt_p = ((wt_json.get("result") or {}).get("worktree") or {}).get("path")
                if raw_wt_p:
                    resolved_wt_path = Path(raw_wt_p)
            except Exception:
                pass

        target_session = args.session
        detect_info: dict[str, Any] | None = None
        if not target_session:
            target_session, detect_info = detect_single_session(orca_cmd, args.worktree)

        if target_session:
            chat_res = run_cmd([orca_cmd, "chat", "rename", "--session", target_session, "--name", chat_name, "--json"])
            chat_res["session"] = target_session
            result["orca_chat_rename"] = chat_res
        else:
            result["orca_chat_rename"] = {"ok": False, "skipped": True, "detail": detect_info}

    repo_root = Path(args.repo_root)

    # Quality guard check (prefer worktree lab dir if available, else repo_root lab dir)
    lab_rel_dir = Path(report_rel_posix).parent
    inspect_base = resolved_wt_path if (resolved_wt_path and (resolved_wt_path / lab_rel_dir).is_dir()) else repo_root
    if (inspect_base / lab_rel_dir).is_dir():
        qg = inspect_quality_guards(inspect_base / lab_rel_dir)
        result["quality_guards"] = qg
        if args.strict_final and qg["warnings"]:
            result["ok"] = False

    if args.commit_worktree and resolved_wt_path:
        commit_msg = f"lab({args.date}): [{args.grade}·{mode_label}] {args.category}/{args.slug} - {args.title}"
        cm_res = commit_worktree_local(resolved_wt_path, commit_msg)
        result["worktree_local_commit"] = cm_res

    if not args.skip_orca and not args.no_open_tabs and resolved_wt_path:
        result["orca_opened_tabs"] = open_worktree_doc_tabs(orca_cmd, args.worktree, resolved_wt_path, report_rel_posix)

    idx_res = update_index_md(repo_root / "INDEX.md", index_row, args.branch)
    result["index_update"] = idx_res
    if not idx_res["ok"]:
        result["ok"] = False

    if blockers:
        blk_res = update_blockers_md(repo_root / "BLOCKERS_TO_FIX.md", blockers, args.date, args.slug)
        result["blockers_update"] = blk_res
        if not blk_res["ok"]:
            result["ok"] = False

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

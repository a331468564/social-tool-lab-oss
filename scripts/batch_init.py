#!/usr/bin/env python3
"""Batch initializer for social-tool-lab: validates clustered items and creates isolated Orca worktrees."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CATEGORIES = ("agent", "coding", "media", "growth", "ops", "ui", "data", "misc")
MODES = ("tool", "playbook", "hybrid")
MODE_CONFIG: dict[str, dict[str, Any]] = {
    "tool": {
        "branch_prefix": "lab",
        "root_dir": "labs",
        "subdirs": ("01_raw", "02_candidates", "03_mvp"),
        "has_playbook": False,
    },
    "playbook": {
        "branch_prefix": "play",
        "root_dir": "playbooks",
        "subdirs": ("01_raw", "02_research", "03_verify_mvp"),
        "has_playbook": True,
    },
    "hybrid": {
        "branch_prefix": "mix",
        "root_dir": "playbooks",
        "subdirs": ("01_raw", "02_candidates", "02_research", "03_verify_mvp"),
        "has_playbook": True,
    },
}
DEFAULT_REPO_ROOT = os.environ.get("SOCIAL_TOOL_LAB_ROOT") or str(Path(__file__).resolve().parent.parent)


def get_orca_cmd() -> str:
    return os.environ.get("ORCA_CLI_COMMAND") or "orca"


def slugify(raw: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (raw or "").strip().lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    if not s:
        s = "item"
    return s[:40].rstrip("-") or "item"


def load_spec(spec_file: str | None, items_json: str | None) -> list[dict[str, Any]]:
    if spec_file:
        raw = Path(spec_file).read_text(encoding="utf-8-sig")
    elif items_json:
        raw = items_json
    else:
        raise ValueError("Provide either --spec-file <path> or --items-json <json>.")

    data = json.loads(raw)
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        items = data["items"]
    elif isinstance(data, list):
        items = data
    else:
        raise ValueError("Batch spec must be a JSON array or an object with an 'items' array.")

    if not items:
        raise ValueError("Batch spec contains zero items.")
    return items


def normalize_items(
    raw_items: list[dict[str, Any]],
    default_date: str,
    default_mode: str = "tool",
) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    seen_slugs: dict[str, int] = {}

    if default_mode not in MODES:
        raise ValueError(f"Invalid default mode '{default_mode}'. Allowed: {', '.join(MODES)}")

    for idx, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Item #{idx} must be a JSON object.")
        date = str(item.get("date") or default_date).strip()
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
            raise ValueError(f"Item #{idx} invalid date '{date}' (expected YYYY-MM-DD).")

        category = str(item.get("category") or "misc").strip().lower()
        if category not in CATEGORIES:
            raise ValueError(f"Item #{idx} invalid category '{category}'. Allowed: {', '.join(CATEGORIES)}")

        mode = str(item.get("mode") or default_mode).strip().lower()
        if mode not in MODES:
            raise ValueError(f"Item #{idx} invalid mode '{mode}'. Allowed: {', '.join(MODES)}")
        mcfg = MODE_CONFIG[mode]

        base_slug = slugify(str(item.get("slug") or item.get("title") or f"item-{idx}"))
        dedupe_key = f"{date}_{category}_{base_slug}"
        count = seen_slugs.get(dedupe_key, 0) + 1
        seen_slugs[dedupe_key] = count
        slug = base_slug if count == 1 else f"{base_slug[:36]}-{count}"

        title = str(item.get("title") or slug).strip()
        raw_inputs = item.get("inputs")
        if isinstance(raw_inputs, str):
            inputs = [raw_inputs]
        elif isinstance(raw_inputs, list):
            inputs = [str(x).strip() for x in raw_inputs if str(x).strip()]
        else:
            inputs = []

        needs_ego = bool(item.get("needs_ego", False))
        if not needs_ego:
            joined = " ".join(inputs).lower()
            if any(h in joined for h in ("xiaohongshu.com", "xhslink.com", "xhslink.cn", "douyin.com", "iesdouyin.com")):
                needs_ego = True

        needs_hq_asr = bool(item.get("needs_hq_asr", False)) or mode in ("playbook", "hybrid")
        rel_dir = f"{mcfg['root_dir']}/{date}_{category}_{slug}"
        report_rel = f"{rel_dir}/REPORT.md"
        playbook_rel = f"{rel_dir}/PLAYBOOK.md" if mcfg["has_playbook"] else None

        normalized.append(
            {
                "index": idx,
                "mode": mode,
                "date": date,
                "category": category,
                "slug": slug,
                "title": title,
                "inputs": inputs,
                "notes": str(item.get("notes") or "").strip(),
                "needs_ego": needs_ego,
                "needs_hq_asr": needs_hq_asr,
                "requested_name": f"{mcfg['branch_prefix']}/{date}-{category}-{slug}",
                "lab_rel_dir": rel_dir,
                "subdirs": list(mcfg["subdirs"]),
                "report_rel": report_rel,
                "playbook_rel": playbook_rel,
            }
        )
    return normalized


def create_orca_worktree(orca_cmd: str, repo_root: str, requested_name: str, timeout: int = 30) -> dict[str, Any]:
    cmd = [
        orca_cmd,
        "worktree",
        "create",
        "--repo",
        f"path:{repo_root}",
        "--name",
        requested_name,
        "--no-parent",
        "--json",
    ]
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
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return {"ok": False, "error": str(exc), "cmd": cmd}

    if proc.returncode != 0:
        return {
            "ok": False,
            "exit_code": proc.returncode,
            "cmd": cmd,
            "stdout": proc.stdout.strip()[:600],
            "stderr": proc.stderr.strip()[:600],
        }

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return {"ok": False, "error": f"invalid JSON from orca worktree create: {exc}", "stdout": proc.stdout[:400]}

    if not payload.get("ok"):
        return {"ok": False, "error": payload.get("error") or "orca returned ok=false", "raw": payload}

    wt = (payload.get("result") or {}).get("worktree") or {}
    wt_path = str(wt.get("path") or "").strip()
    raw_branch = str(wt.get("branch") or (wt.get("git") or {}).get("branch") or "").strip()
    actual_branch = raw_branch[len("refs/heads/") :] if raw_branch.startswith("refs/heads/") else raw_branch
    identity_key = str((wt.get("identity") or {}).get("key") or "").strip()
    wt_id = str(wt.get("id") or "").strip()

    selector = f"identity:{identity_key}" if identity_key else (f"branch:{actual_branch}" if actual_branch else f"path:{wt_path}")
    return {
        "ok": True,
        "worktree_path": wt_path,
        "actual_branch": actual_branch,
        "identity_key": identity_key,
        "worktree_id": wt_id,
        "worktree_selector": selector,
        "branch_selector": f"branch:{actual_branch}" if actual_branch else selector,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch-create isolated Orca lab worktrees for social-tool-lab.")
    parser.add_argument("--spec-file", default=None, help="Path to UTF-8 JSON batch spec file (recommended on Windows).")
    parser.add_argument("--items-json", default=None, help="Inline JSON array of items.")
    parser.add_argument("--repo-root", default=DEFAULT_REPO_ROOT, help="Path to social-tool-lab Git repo root.")
    parser.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"), help="Default YYYY-MM-DD date.")
    parser.add_argument(
        "--default-mode",
        default="tool",
        choices=MODES,
        help="Default item mode when omitted in spec ('tool', 'playbook', or 'hybrid').",
    )
    parser.add_argument(
        "--max-concurrency",
        type=int,
        default=6,
        help="Adaptive parallel worker cap (1..8; recommended 5-8 for light/medium, 3-5 for heavy builds).",
    )
    parser.add_argument("--manifest-out", default=None, help="Optional path to save resulting batch manifest JSON.")
    parser.add_argument("--dry-run", action="store_true", help="Validate items and preview planned worktrees without creating.")
    args = parser.parse_args()

    try:
        raw_items = load_spec(args.spec_file, args.items_json)
        items = normalize_items(raw_items, args.date, default_mode=args.default_mode)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1

    orca_cmd = get_orca_cmd()
    results: list[dict[str, Any]] = []
    created_ok = 0
    failed = 0

    for item in items:
        if args.dry_run:
            results.append(
                {
                    **item,
                    "status": "planned",
                    "planned_cmd": [
                        orca_cmd,
                        "worktree",
                        "create",
                        "--repo",
                        f"path:{args.repo_root}",
                        "--name",
                        item["requested_name"],
                        "--no-parent",
                        "--json",
                    ],
                }
            )
            continue

        wt_res = create_orca_worktree(orca_cmd, args.repo_root, item["requested_name"])
        if not wt_res.get("ok"):
            failed += 1
            results.append({**item, "status": "failed", "error": wt_res})
            continue

        wt_path = Path(wt_res["worktree_path"])
        lab_dir = wt_path / Path(item["lab_rel_dir"])
        for sub in item["subdirs"]:
            (lab_dir / sub).mkdir(parents=True, exist_ok=True)

        brief = {
            "mode": item["mode"],
            "date": item["date"],
            "category": item["category"],
            "slug": item["slug"],
            "title": item["title"],
            "inputs": item["inputs"],
            "notes": item["notes"],
            "needs_ego": item["needs_ego"],
            "needs_hq_asr": item["needs_hq_asr"],
            "actual_branch": wt_res["actual_branch"],
            "identity_key": wt_res["identity_key"],
            "worktree_selector": wt_res["worktree_selector"],
            "branch_selector": wt_res["branch_selector"],
            "worktree_path": str(wt_path),
            "lab_dir": str(lab_dir),
            "lab_rel_dir": item["lab_rel_dir"],
            "report_rel": item["report_rel"],
            "playbook_rel": item["playbook_rel"],
        }
        brief_path = lab_dir / "00_ITEM_BRIEF.json"
        brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        created_ok += 1
        results.append({**brief, "index": item["index"], "status": "created", "brief_file": str(brief_path)})

    # Group execution waves respecting adaptive 5-8 max_concurrency + GPU/Ego pipeline overlap
    ego_items = [r["slug"] for r in results if r.get("needs_ego") and r.get("status") in ("created", "planned")]
    hq_asr_items = [r["slug"] for r in results if r.get("needs_hq_asr") and r.get("status") in ("created", "planned")]
    parallel_ready_items = [
        r["slug"]
        for r in results
        if not r.get("needs_ego") and not r.get("needs_hq_asr") and r.get("status") in ("created", "planned")
    ]
    capped_concurrency = max(1, min(args.max_concurrency, 8))
    batch_payload: dict[str, Any] = {
        "ok": failed == 0,
        "dry_run": args.dry_run,
        "repo_root": args.repo_root,
        "default_mode": args.default_mode,
        "total_items": len(items),
        "created_count": created_ok,
        "failed_count": failed,
        "recommended_max_concurrency": capped_concurrency,
        "concurrency_guidance": "Adaptive 5-8 parallel workers for light/medium items (3-5 for heavy compile/clone); run parallel_ready_slugs simultaneously while serialize_ego_browser_slugs and hq_asr_slugs run in single-lane queues.",
        "serialize_ego_browser_slugs": ego_items,
        "hq_asr_slugs": hq_asr_items,
        "parallel_ready_slugs": parallel_ready_items,
        "items": results,
    }

    if args.manifest_out:
        out_p = Path(args.manifest_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(batch_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(batch_payload, ensure_ascii=False, indent=2))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

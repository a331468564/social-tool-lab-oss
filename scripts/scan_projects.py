#!/usr/bin/env python3
"""Scan local + peer Orca repos and active project directories into PROJECTS_INVENTORY.{md,json}."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Ensure UTF-8 stdout/stderr on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

_LAB_ROOT = Path(os.environ.get("SOCIAL_TOOL_LAB_ROOT") or Path(__file__).resolve().parent.parent)
DEFAULT_MD_OUT = str(_LAB_ROOT / "PROJECTS_INVENTORY.md")
DEFAULT_JSON_OUT = str(_LAB_ROOT / "PROJECTS_INVENTORY.json")
CLOUD_PROJECTS_DIR = os.environ.get("SOCIAL_TOOL_LAB_CLOUD_PROJECTS_DIR", "").strip()

EXCLUDED_DIRS = {
    "$recycle.bin",
    "system volume information",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "orca-workspaces",
    _LAB_ROOT.name.lower(),
}

TECH_MARKERS = [
    ("package.json", "Node.js"),
    ("tsconfig.json", "TypeScript"),
    ("pyproject.toml", "Python"),
    ("requirements.txt", "Python"),
    ("setup.py", "Python"),
    ("Cargo.toml", "Rust"),
    ("go.mod", "Go"),
    ("SKILL.md", "Skill"),
    ("docker-compose.yml", "Docker"),
    ("docker-compose.yaml", "Docker"),
    ("compose.yml", "Docker"),
    ("Dockerfile", "Docker"),
]


def get_orca_cmd() -> str:
    return os.environ.get("ORCA_CLI_COMMAND") or "orca"


def detect_machine_role() -> tuple[str, str | None, str | None]:
    local_name = os.environ.get("SOCIAL_TOOL_LAB_NODE_NAME", "").strip() or socket.gethostname().lower()
    peer_orca_env = os.environ.get("SOCIAL_TOOL_LAB_PEER_ORCA_ENV", "").strip() or None
    peer_ssh_host = os.environ.get("SOCIAL_TOOL_LAB_PEER_HOST", "").strip() or None
    return local_name, peer_orca_env, peer_ssh_host


def parse_scan_dirs(cli_dirs: list[str] | None) -> list[Path]:
    dirs: list[Path] = []
    if cli_dirs:
        for raw in cli_dirs:
            if raw.strip():
                dirs.append(Path(raw.strip()))
    env_dirs = os.environ.get("SOCIAL_TOOL_LAB_SCAN_DIRS", "").strip()
    if env_dirs and not dirs:
        for part in re.split(r"[;,]", env_dirs):
            if part.strip():
                dirs.append(Path(part.strip()))
    if not dirs:
        parent = _LAB_ROOT.parent
        if parent.exists() and parent != _LAB_ROOT:
            dirs.append(parent)
    return dirs


def norm_win_path(path: str) -> str:
    cleaned = path.strip().replace("/", "\\").rstrip("\\")
    if len(cleaned) == 2 and cleaned[1] == ":":
        cleaned += "\\"
    return cleaned.lower()


def clean_summary_text(text: str) -> str:
    text = text.lstrip("\ufeff")
    # Strip markdown links [label](url) -> label
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    # Strip inline code, emphasis, leading headings/quotes/bullets
    text = re.sub(r"^[#>\-*+\s]+", "", text)
    text = re.sub(r"[`*_~]+", "", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 100:
        return text[:99].rstrip() + "…"
    return text


def extract_readme_summary(dir_path: Path) -> str:
    for fname in ("README.md", "AGENTS.md", "readme.md", "agents.md"):
        fpath = dir_path / fname
        if not fpath.is_file():
            continue
        try:
            with fpath.open("r", encoding="utf-8-sig", errors="ignore") as f:
                raw = f.read(4096)
        except OSError:
            continue

        in_fence = False
        in_html_comment = False
        for raw_line in raw.splitlines():
            line = raw_line.strip()
            if in_html_comment:
                if "-->" in line:
                    in_html_comment = False
                continue
            if line.startswith("<!--"):
                if "-->" not in line:
                    in_html_comment = True
                continue
            if line.startswith("```") or line.startswith("~~~"):
                in_fence = not in_fence
                continue
            if in_fence or not line:
                continue
            if re.match(r"^(\-{3,}|\={3,}|\*{3,}|_{3,})$", line):
                continue
            if line.startswith(("![", "[![", "|---", "| :--", "|--", "---")):
                continue
            if re.match(r"^\[[^\]]+\]:\s*http", line):
                continue
            cleaned = clean_summary_text(line)
            if len(cleaned) >= 2:
                return cleaned
    return ""


def inspect_local_dir(path_str: str) -> dict[str, Any]:
    p = Path(path_str)
    exists = p.exists()
    info: dict[str, Any] = {
        "exists": exists,
        "kind": "folder",
        "tech_stack": [],
        "summary": "",
        "last_modified": "",
    }
    if not exists or not p.is_dir():
        return info

    try:
        entries = list(os.scandir(p))
    except OSError:
        return info

    names_lower = {e.name.lower(): e for e in entries}
    if ".git" in names_lower:
        info["kind"] = "git"

    tech: list[str] = []
    seen_tech: set[str] = set()
    for marker, label in TECH_MARKERS:
        if marker.lower() in names_lower and label not in seen_tech:
            tech.append(label)
            seen_tech.add(label)
    if any(n.endswith(".html") for n in names_lower) and "HTML" not in seen_tech:
        tech.append("HTML")
        seen_tech.add("HTML")
    if any(n.endswith(".ps1") for n in names_lower) and "PowerShell" not in seen_tech:
        tech.append("PowerShell")
        seen_tech.add("PowerShell")
    if any(n.endswith(".liquid") for n in names_lower) and "Shopify" not in seen_tech:
        tech.append("Shopify")
        seen_tech.add("Shopify")
    info["tech_stack"] = tech

    info["summary"] = extract_readme_summary(p)

    # Lightweight mtime: max of dir itself and key top-level metadata files
    latest_ts = 0.0
    try:
        latest_ts = p.stat().st_mtime
    except OSError:
        pass
    for key_name in ("readme.md", "agents.md", "package.json", "pyproject.toml", "skill.md", ".git"):
        entry = names_lower.get(key_name)
        if entry:
            try:
                latest_ts = max(latest_ts, entry.stat(follow_symlinks=False).st_mtime)
            except OSError:
                pass
    if latest_ts > 0:
        info["last_modified"] = datetime.fromtimestamp(latest_ts).strftime("%Y-%m-%d")
    return info


def run_orca_repo_list(environment: str | None, timeout: int) -> tuple[bool, list[dict[str, Any]], str]:
    cmd = [get_orca_cmd(), "repo", "list", "--json"]
    if environment:
        cmd.extend(["--environment", environment])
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
    except FileNotFoundError:
        return False, [], f"orca CLI not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return False, [], f"orca repo list timed out after {timeout}s"
    except OSError as exc:
        return False, [], str(exc)

    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        return False, [], msg[:300]

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return False, [], f"invalid JSON from orca repo list: {exc}"

    repos: list[dict[str, Any]] = []
    if isinstance(payload, dict):
        result = payload.get("result")
        if isinstance(result, dict) and isinstance(result.get("repos"), list):
            repos = result["repos"]
        elif isinstance(payload.get("repos"), list):
            repos = payload["repos"]
    elif isinstance(payload, list):
        repos = payload

    return True, repos, ""


def scan_local_node(node_name: str, timeout: int, scan_dirs: list[Path]) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    orca_ok, orca_repos, orca_err = run_orca_repo_list(None, timeout)

    records: dict[str, dict[str, Any]] = {}

    for repo in orca_repos:
        raw_path = str(repo.get("path") or "").strip()
        if not raw_path:
            continue
        key = norm_win_path(raw_path)
        display = str(repo.get("displayName") or Path(raw_path).name)
        hidden = bool(repo.get("hiddenAt"))
        rec = records.get(key)
        if not rec:
            inspected = inspect_local_dir(raw_path)
            kind = str(repo.get("kind") or inspected["kind"])
            if inspected["kind"] == "git":
                kind = "git"
            records[key] = {
                "name": display,
                "path": raw_path.replace("/", "\\") if os.name == "nt" else raw_path,
                "kind": kind,
                "tech_stack": inspected["tech_stack"],
                "summary": inspected["summary"],
                "last_modified": inspected["last_modified"],
                "source": "orca",
                "hidden": hidden,
                "exists": inspected["exists"],
            }

    for scan_root in scan_dirs:
        if not scan_root.exists() or not scan_root.is_dir():
            continue
        try:
            for entry in os.scandir(scan_root):
                if not entry.is_dir(follow_symlinks=False):
                    continue
                if entry.name.lower() in EXCLUDED_DIRS:
                    continue
                key = norm_win_path(entry.path)
                if key in records:
                    records[key]["source"] = "both"
                    continue
                inspected = inspect_local_dir(entry.path)
                records[key] = {
                    "name": entry.name,
                    "path": entry.path,
                    "kind": inspected["kind"],
                    "tech_stack": inspected["tech_stack"],
                    "summary": inspected["summary"],
                    "last_modified": inspected["last_modified"],
                    "source": "disk",
                    "hidden": False,
                    "exists": inspected["exists"],
                }
        except OSError:
            pass

    projects = sorted(records.values(), key=lambda x: (not (x["source"] in ("orca", "both")), x["hidden"], x["name"].lower()))
    return {
        "node": node_name,
        "status": "online",
        "orca_ok": orca_ok,
        "orca_error": orca_err,
        "ssh_ok": None,
        "last_seen": now_iso,
        "count": len(projects),
        "projects": projects,
    }


def scan_cloud_projects(cloud_dir: str) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    if not cloud_dir:
        return {
            "node": "cloud",
            "status": "unconfigured",
            "last_seen": now_iso,
            "count": 0,
            "projects": [],
        }
    root = Path(cloud_dir)
    if not root.exists():
        return {
            "node": "cloud",
            "status": "unavailable",
            "last_seen": now_iso,
            "count": 0,
            "projects": [],
        }

    projects: list[dict[str, Any]] = []
    try:
        for entry in os.scandir(root):
            if not entry.is_dir(follow_symlinks=False):
                continue
            inspected = inspect_local_dir(entry.path)
            projects.append(
                {
                    "name": entry.name,
                    "path": entry.path,
                    "kind": inspected["kind"],
                    "tech_stack": inspected["tech_stack"],
                    "summary": inspected["summary"],
                    "last_modified": inspected["last_modified"],
                    "source": "cloud",
                    "hidden": False,
                    "exists": True,
                }
            )
    except OSError:
        return {
            "node": "cloud",
            "status": "error",
            "last_seen": now_iso,
            "count": 0,
            "projects": [],
        }

    projects.sort(key=lambda x: x["name"].lower())
    return {
        "node": "cloud",
        "status": "online",
        "last_seen": now_iso,
        "count": len(projects),
        "projects": projects,
    }


def build_remote_ps_script(extra_paths: list[str]) -> str:
    # Compact PowerShell 5.1 script so UTF-16LE Base64 stays well under cmd.exe 8191-char limit
    excl = ",".join("'" + n.replace("'", "''") + "'" for n in sorted(EXCLUDED_DIRS))
    extra = ",".join("'" + p.replace("'", "''") + "'" for p in extra_paths)
    return (
        "$ErrorActionPreference='SilentlyContinue';"
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"
        f"$x=@({excl});$a=@({extra});$s=@{{}};$t=New-Object Collections.Generic.List[string];"
        "function A($p){if(!$p){return};$k=($p -replace '/','\\').TrimEnd('\\').ToLowerInvariant();if(!$s[$k]){$s[$k]=1;$t.Add($p)}}"
        "foreach($e in $a){A $e};"
        "$m=@(@('package.json','Node.js'),@('tsconfig.json','TS'),@('pyproject.toml','Python'),@('requirements.txt','Python'),@('cargo.toml','Rust'),@('go.mod','Go'),@('skill.md','Skill'),@('docker-compose.yml','Docker'),@('dockerfile','Docker'));"
        "$r=@(foreach($p in $t){"
        "$k='folder';$tk=@();$sm='';$lm='';$ex=Test-Path -LiteralPath $p -PathType Container;"
        "if($ex){"
        "$es=Get-ChildItem -LiteralPath $p -Force;$nm=@{};foreach($e in $es){$nm[$e.Name.ToLowerInvariant()]=$e};"
        "if($nm['.git']){$k='git'};"
        "$tk=@($(foreach($q in $m){if($nm[$q[0]]){$q[1]}})|Select-Object -Unique);"
        "if($nm.Keys|?{$_.EndsWith('.html')}){$tk+='HTML'};"
        "if($nm.Keys|?{$_.EndsWith('.ps1')}){$tk+='PowerShell'};"
        "if($nm.Keys|?{$_.EndsWith('.liquid')}){$tk+='Shopify'};"
        "foreach($rf in @('readme.md','agents.md')){if($nm[$rf] -and !$nm[$rf].PSIsContainer){"
        "$fc=0;foreach($rl in (Get-Content -LiteralPath $nm[$rf].FullName -TotalCount 40 -Encoding UTF8)){"
        "$l=if($rl){$rl.Trim()}else{''};"
        "if($l -match '^(```|~~~)'){$fc=!$fc;continue};"
        "if($fc -or !$l -or $l -match '^(-{3,}|={3,}|\\*{3,}|!\\[|\\[!\\[|\\|[-: ]+\\||<!--)'){continue};"
        "$c=(($l -replace '\\[([^\\]]+)\\]\\([^)]+\\)','$1') -replace '^[#>\\-*+\\s]+','' -replace '[`*_~]+','' -replace '\\s+',' ').Trim();"
        "if($c.Length -ge 2){$sm=if($c.Length -gt 100){$c.Substring(0,99)+[char]0x2026}else{$c};break}"
        "};if($sm){break}}};"
        "$lm=(Get-Item -LiteralPath $p -Force).LastWriteTime.ToString('yyyy-MM-dd')"
        "};"
        "[pscustomobject]@{path=$p;exists=$ex;kind=$k;tech_stack=@($tk);summary=$sm;last_modified=$lm}"
        "});"
        "ConvertTo-Json -InputObject $r -Depth 3 -Compress"
    )


def run_ssh_peer_inspect(peer_ssh_host: str, extra_paths: list[str], timeout: int) -> tuple[bool, dict[str, dict[str, Any]], str]:
    unique_extra: list[str] = []
    seen: set[str] = set()
    for p in extra_paths:
        np = norm_win_path(p)
        if np in seen:
            continue
        seen.add(np)
        unique_extra.append(p)

    # Keep encoded command safely under Windows cmd.exe 8191 char limit
    capped_paths: list[str] = []
    for p in unique_extra:
        candidate = capped_paths + [p]
        test_b64 = base64.b64encode(build_remote_ps_script(candidate).encode("utf-16-le")).decode("ascii")
        if len(test_b64) > 7400:
            break
        capped_paths = candidate

    ps_script = build_remote_ps_script(capped_paths)
    b64 = base64.b64encode(ps_script.encode("utf-16-le")).decode("ascii")
    cmd = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=12",
        peer_ssh_host,
        f"powershell -NoProfile -EncodedCommand {b64}",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=max(timeout, 25),
        )
    except subprocess.TimeoutExpired:
        return False, {}, f"ssh {peer_ssh_host} timed out"
    except OSError as exc:
        return False, {}, str(exc)

    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        return False, {}, f"ssh exit {proc.returncode}: {err[:250]}"

    raw = proc.stdout.decode("utf-8", errors="replace").strip()
    if not raw:
        return False, {}, "ssh returned empty stdout"

    # Extract JSON array line in case remote banner/noise appears
    start = raw.find("[")
    end = raw.rfind("]")
    if start == -1 or end == -1 or end < start:
        return False, {}, f"ssh output not JSON array: {raw[:200]}"

    try:
        items = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as exc:
        return False, {}, f"ssh invalid JSON: {exc}"

    by_key: dict[str, dict[str, Any]] = {}
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            p = str(item.get("path") or "")
            if p:
                by_key[norm_win_path(p)] = item
    return True, by_key, ""


def load_cached_peer(json_out_path: Path, peer_node: str) -> tuple[dict[str, Any] | None, str | None]:
    if not json_out_path.is_file():
        return None, None
    try:
        data = json.loads(json_out_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, None
    nodes = data.get("nodes") if isinstance(data, dict) else None
    if isinstance(nodes, dict) and isinstance(nodes.get(peer_node), dict):
        cached = nodes[peer_node]
        last_seen = cached.get("last_seen") or data.get("peer_last_seen") or data.get("generated_at")
        return cached, last_seen
    return None, None


def scan_peer_node(
    peer_orca_env: str,
    peer_ssh_host: str | None,
    timeout: int,
    skip_peer: bool,
    json_out_path: Path,
) -> dict[str, Any]:
    peer_node = peer_orca_env
    now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    if skip_peer:
        cached, last_seen = load_cached_peer(json_out_path, peer_node)
        if cached:
            return {
                **cached,
                "node": peer_node,
                "status": "offline_cached",
                "note": "skipped (--skip-peer), loaded cached peer inventory",
                "last_seen": last_seen,
            }
        return {
            "node": peer_node,
            "status": "offline_cached",
            "note": "skipped (--skip-peer), no prior cache found",
            "last_seen": None,
            "count": 0,
            "projects": [],
        }

    orca_ok, orca_repos, orca_err = run_orca_repo_list(peer_node, timeout)
    if not orca_ok:
        cached, last_seen = load_cached_peer(json_out_path, peer_node)
        if cached:
            return {
                **cached,
                "node": peer_node,
                "status": "offline_cached",
                "orca_ok": False,
                "orca_error": orca_err,
                "last_seen": last_seen,
            }
        return {
            "node": peer_node,
            "status": "offline_cached",
            "orca_ok": False,
            "orca_error": orca_err,
            "last_seen": None,
            "count": 0,
            "projects": [],
        }

    extra_paths = [str(r.get("path") or "").strip().replace("/", "\\") for r in orca_repos if r.get("path")]
    # Prioritize non-hidden Orca repos for SSH enrichment budget
    non_hidden = [str(r.get("path") or "").strip().replace("/", "\\") for r in orca_repos if r.get("path") and not r.get("hiddenAt")]
    if peer_ssh_host:
        ssh_ok, ssh_data, ssh_err = run_ssh_peer_inspect(peer_ssh_host, non_hidden or extra_paths, timeout)
    else:
        ssh_ok, ssh_data, ssh_err = False, {}, "SOCIAL_TOOL_LAB_PEER_HOST not configured"

    records: dict[str, dict[str, Any]] = {}
    for repo in orca_repos:
        raw_path = str(repo.get("path") or "").strip()
        if not raw_path:
            continue
        key = norm_win_path(raw_path)
        if key in records:
            continue
        display = str(repo.get("displayName") or Path(raw_path).name)
        hidden = bool(repo.get("hiddenAt"))
        enriched = ssh_data.get(key, {})
        kind = str(enriched.get("kind") or repo.get("kind") or "folder")
        if repo.get("kind") == "git":
            kind = "git"
        tech = enriched.get("tech_stack") if isinstance(enriched.get("tech_stack"), list) else []
        records[key] = {
            "name": display,
            "path": raw_path.replace("/", "\\"),
            "kind": kind,
            "tech_stack": tech,
            "summary": str(enriched.get("summary") or ""),
            "last_modified": str(enriched.get("last_modified") or ""),
            "source": "orca",
            "hidden": hidden,
            "exists": bool(enriched.get("exists", True)),
        }

    # Merge additional E:\ active folders discovered over SSH
    for key, enriched in ssh_data.items():
        if key in records:
            records[key]["source"] = "both"
            continue
        raw_path = str(enriched.get("path") or "")
        if not raw_path:
            continue
        name = Path(raw_path).name or raw_path
        tech = enriched.get("tech_stack") if isinstance(enriched.get("tech_stack"), list) else []
        records[key] = {
            "name": name,
            "path": raw_path,
            "kind": str(enriched.get("kind") or "folder"),
            "tech_stack": tech,
            "summary": str(enriched.get("summary") or ""),
            "last_modified": str(enriched.get("last_modified") or ""),
            "source": "disk",
            "hidden": False,
            "exists": bool(enriched.get("exists", True)),
        }

    projects = sorted(records.values(), key=lambda x: (not (x["source"] in ("orca", "both")), x["hidden"], x["name"].lower()))
    return {
        "node": peer_node,
        "status": "online" if ssh_ok else "online_orca_only",
        "orca_ok": True,
        "orca_error": "",
        "ssh_ok": ssh_ok,
        "ssh_error": ssh_err,
        "last_seen": now_iso,
        "count": len(projects),
        "projects": projects,
    }


def esc_md(val: Any) -> str:
    text = str(val or "").replace("\r", " ").replace("\n", " ").replace("|", r"\|")
    return text.strip()


def format_node_section(title: str, node_data: dict[str, Any]) -> list[str]:
    status = node_data.get("status", "unknown")
    last_seen = node_data.get("last_seen") or "N/A"
    projects = node_data.get("projects") or []
    lines = [
        f"## {title}",
        "",
        f"- 状态：`{status}`｜最近同步：`{last_seen}`｜项目数：`{len(projects)}`",
    ]
    if node_data.get("ssh_error"):
        lines.append(f"- 备注：SSH 详情抓取未成功（仅保留 Orca 仓库列表）：`{esc_md(node_data['ssh_error'])}`")
    if node_data.get("orca_error"):
        lines.append(f"- 备注：Orca 不可达，已使用离线缓存：`{esc_md(node_data['orca_error'])}`")
    lines.append("")

    if not projects:
        lines.append("_暂无记录_")
        lines.append("")
        return lines

    lines.append("| 项目 | 路径 | 类型 | 技术栈 | 来源 | 更新 | 简介 |")
    lines.append("| :--- | :--- | :---: | :--- | :---: | :---: | :--- |")
    for p in projects:
        name = esc_md(p.get("name"))
        if p.get("hidden"):
            name += " `[hidden]`"
        path = f"`{esc_md(p.get('path'))}`"
        kind = esc_md(p.get("kind") or "folder")
        tech = esc_md(", ".join(p.get("tech_stack") or [])) or "-"
        source = esc_md(p.get("source") or "-")
        updated = esc_md(p.get("last_modified") or "-")
        summary = esc_md(p.get("summary") or "-")
        lines.append(f"| {name} | {path} | {kind} | {tech} | {source} | {updated} | {summary} |")
    lines.append("")
    return lines


def render_markdown(payload: dict[str, Any]) -> str:
    nodes = payload.get("nodes", {})
    lines = [
        "# Local & Remote Project Inventory (PROJECTS_INVENTORY)",
        "",
        f"> Generated: `{payload['generated_at']}` | Scanner: `{payload['scanner_node']}` | Peer status: `{payload['peer_status']}` | Peer last seen: `{payload.get('peer_last_seen') or 'N/A'}`",
        "> Auto-generated by `scripts/scan_projects.py` for single-read project gap matching.",
        "",
    ]
    for key in sorted(nodes.keys()):
        if key == "cloud":
            continue
        lines.extend(format_node_section(f"Node: {key}", nodes[key]))
    if "cloud" in nodes and nodes["cloud"].get("status") != "unconfigured":
        lines.extend(format_node_section("Cloud Projects Directory", nodes["cloud"]))
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan local + optional peer Orca repos and active project dirs.")
    parser.add_argument("--out", default=DEFAULT_MD_OUT, help="Output Markdown path.")
    parser.add_argument("--json-out", default=DEFAULT_JSON_OUT, help="Output JSON cache path.")
    parser.add_argument("--scan-dir", action="append", default=None, help="Directory to scan for local projects (repeatable; overrides SOCIAL_TOOL_LAB_SCAN_DIRS).")
    parser.add_argument("--cloud-dir", default=CLOUD_PROJECTS_DIR, help="Optional mounted cloud projects dir (or SOCIAL_TOOL_LAB_CLOUD_PROJECTS_DIR).")
    parser.add_argument("--peer-orca-env", default=None, help="Optional peer Orca environment name (or SOCIAL_TOOL_LAB_PEER_ORCA_ENV).")
    parser.add_argument("--peer-ssh-host", default=None, help="Optional peer SSH host alias (or SOCIAL_TOOL_LAB_PEER_HOST).")
    parser.add_argument("--timeout", type=int, default=10, help="Orca/peer timeout in seconds.")
    parser.add_argument("--skip-peer", action="store_true", help="Skip probing peer node; use cached peer data.")
    args = parser.parse_args()

    local_role, env_peer_orca, env_peer_ssh = detect_machine_role()
    peer_orca = args.peer_orca_env if args.peer_orca_env is not None else env_peer_orca
    peer_ssh = args.peer_ssh_host if args.peer_ssh_host is not None else env_peer_ssh
    scan_dirs = parse_scan_dirs(args.scan_dir)
    json_out_path = Path(args.json_out)
    md_out_path = Path(args.out)

    local_data = scan_local_node(local_role, args.timeout, scan_dirs)
    nodes: dict[str, Any] = {local_role: local_data}

    peer_status = "none"
    peer_last_seen: str | None = None
    if peer_orca:
        peer_data = scan_peer_node(peer_orca, peer_ssh, args.timeout, args.skip_peer, json_out_path)
        nodes[peer_orca] = peer_data
        peer_status = peer_data.get("status", "unknown")
        peer_last_seen = peer_data.get("last_seen")

    nodes["cloud"] = scan_cloud_projects(args.cloud_dir)

    now_iso = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    payload = {
        "generated_at": now_iso,
        "scanner_node": local_role,
        "peer_node": peer_orca,
        "peer_status": peer_status,
        "peer_last_seen": peer_last_seen,
        "nodes": nodes,
    }

    json_out_path.parent.mkdir(parents=True, exist_ok=True)
    md_out_path.parent.mkdir(parents=True, exist_ok=True)
    json_out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_out_path.write_text(render_markdown(payload), encoding="utf-8")

    summary = {
        "ok": True,
        "generated_at": now_iso,
        "scanner_node": local_role,
        "peer_node": peer_role,
        "peer_status": peer_status,
        "peer_last_seen": peer_last_seen,
        "counts": {k: v.get("count", 0) for k, v in nodes.items()},
        "md_out": str(md_out_path),
        "json_out": str(json_out_path),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

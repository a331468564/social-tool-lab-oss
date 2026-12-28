#!/usr/bin/env python3
"""Read-only loading-state & motion-accessibility auditor (Stage 4 micro-MVP).

Maps directly to verified Playbook claims:
  - C1/C2: delayed loading threshold & minDuration anti-flicker guard
  - C3: skeleton / shimmer layout-preserving placeholder
  - C4: optimistic update / rollback / inline retry UX
  - C5/C6: determinate/indeterminate progress & ETA usage
  - C8: prefers-reduced-motion & ARIA (aria-busy / aria-live / role=status)
  - C9: button loading state & disabled double-submit lock
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_TARGETS: list[tuple[str, str, str]] = [
    ("example-app", ".", "analytics-workbench"),
]

EXTS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".css", ".astro", ".html"}
SKIP_DIRS = {
    "node_modules", ".git", "dist", ".astro", "_deps", "evidence",
    "output", ".superpowers", "demo-vaults", "artifacts", "__pycache__",
    ".pytest_cache", "scripts",
}
SKIP_FILES = {"main.js", "readonly-share-snapshot.html"}

CHECKS: dict[str, re.Pattern[str]] = {
    "delay_min_duration": re.compile(
        r"\bspin-?delay\b|\buseSpinDelay\b|\bminDuration\b|\bshowSpinner\b|\bshowSkeleton\b|\bDELAY_MS\b|\bMIN_DISPLAY",
        re.I,
    ),
    "skeleton_placeholder": re.compile(
        r"\bskeleton\b|\bshimmer\b|\banimate-pulse\b|\bskeleton-bar\b|\bskeleton-screen\b",
        re.I,
    ),
    "spinner_or_loading_class": re.compile(
        r"\bspinner\b|button-loading|status-loading|toast-loading|\bis-loading\b|aria-busy\s*=\s*['\"]true['\"]|setAttribute\(\s*['\"]aria-busy['\"]",
        re.I,
    ),
    "disabled_guard": re.compile(
        r"\.disabled\s*=|setAttr\(\s*['\"]disabled['\"]|aria-disabled\s*=\s*['\"]true['\"]",
        re.I,
    ),
    "toast_or_notice": re.compile(
        r"\bpushToast\b|\bshowToast\b|function\s+toast\b|\bnew\s+Notice\b|\$\(['\"]toast['\"]\)|id=['\"]toast['\"]",
        re.I,
    ),
    "optimistic_or_rollback": re.compile(
        r"\buseOptimistic\b|\bonMutate\b|\bcancelQueries\b|\boptimistic\b|\brollback\b|\bpreviousTodos\b",
        re.I,
    ),
    "retry_ux": re.compile(
        r"\bretry\b|重试|再次点击加载|重新加载",
        re.I,
    ),
    "progress_element": re.compile(
        r"<progress\b|role\s*=\s*['\"]progressbar['\"]|class=['\"][^'\"]*progress-?bar|\bETA\b|剩余时间|seconds?\s+remaining",
        re.I,
    ),
    "keyframes_or_animation": re.compile(
        r"@keyframes\b|\banimation\s*:",
        re.I,
    ),
    "shake_motion": re.compile(
        r"keyframes[^}]*shake|error-?shake|translateX\(\s*-?\d+px\s*\)",
        re.I,
    ),
    "reduced_motion_guard": re.compile(
        r"prefers-reduced-motion",
        re.I,
    ),
    "aria_busy": re.compile(
        r"\baria-busy\b",
        re.I,
    ),
    "aria_live_or_status": re.compile(
        r"aria-live\s*=|role\s*=\s*['\"]status['\"]",
        re.I,
    ),
    "async_fetch_or_save": re.compile(
        r"\bfetch\(|onSaveNote\(|onConvert\(|\basync\s+function\b|\basync\s+\w+\(",
        re.I,
    ),
    "inline_loading_text": re.compile(
        r"正在加载|正在载入|正在下载|正在读取|正在核对|正在向|Clearing\.\.\.|Converting to event\.\.\.|Loading\.\.\.",
        re.I,
    ),
}


def scan_project(name: str, root_str: str, kind: str) -> dict[str, Any]:
    root = Path(root_str)
    if not root.exists():
        return {"name": name, "path": root_str, "kind": kind, "error": "path_not_found"}

    files_scanned = 0
    counts: dict[str, int] = {k: 0 for k in CHECKS}
    samples: dict[str, list[str]] = {k: [] for k in CHECKS}

    for dp, dns, fns in os.walk(root):
        dns[:] = [
            d for d in dns
            if d not in SKIP_DIRS and not d.startswith("v2-download")
        ]
        for fn in sorted(fns):
            ext = Path(fn).suffix.lower()
            if ext not in EXTS:
                continue
            if fn in SKIP_FILES or fn.startswith("test_") or fn.startswith("test-"):
                continue
            fp = Path(dp) / fn
            try:
                text = fp.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            files_scanned += 1
            rel = fp.relative_to(root).as_posix()
            for lineno, line in enumerate(text.splitlines(), 1):
                for key, rx in CHECKS.items():
                    if rx.search(line):
                        counts[key] += 1
                        if len(samples[key]) < 3:
                            samples[key].append(f"{rel}:{lineno}: {line.strip()[:120]}")

    # Derive actionable verdicts aligned to claims & project type
    gaps: list[str] = []
    if counts["async_fetch_or_save"] > 0 and counts["delay_min_duration"] == 0:
        gaps.append("C1/C2 GAP: async operations present but zero delay/minDuration anti-flicker guard")
    if kind in ("analytics-workbench", "obsidian-plugin") and counts["skeleton_placeholder"] == 0:
        gaps.append("C3 GAP: zero skeleton/shimmer placeholders for known-layout data views")
    if counts["keyframes_or_animation"] > 0 and counts["reduced_motion_guard"] == 0:
        gaps.append("C8 GAP: CSS @keyframes/animation defined without any prefers-reduced-motion guard")
    if counts["async_fetch_or_save"] > 0 and counts["aria_busy"] == 0:
        gaps.append("C8 GAP: async operations present without aria-busy state on updating containers")
    if counts["async_fetch_or_save"] > 0 and counts["aria_live_or_status"] == 0:
        gaps.append("C8 GAP: zero aria-live/role='status' announcements for async feedback")
    if kind in ("analytics-workbench",) and counts["progress_element"] == 0 and counts["inline_loading_text"] > 0:
        gaps.append("C5/C6 GAP: long-running text-only download/import states with no structured progress indicator")
    if kind in ("obsidian-plugin",) and counts["optimistic_or_rollback"] == 0:
        gaps.append("C4 NOTE: no formal optimistic rollback/retry helper (uses synchronous await + toast/Notice)")

    return {
        "name": name,
        "path": root_str,
        "kind": kind,
        "files_scanned": files_scanned,
        "counts": counts,
        "samples": samples,
        "gaps": gaps,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only loading-state audit across frontend repos.")
    parser.add_argument("--target", action="append", default=[], help="Target spec name=path:kind (repeatable).")
    parser.add_argument("--json-out", help="Optional path to save full JSON report.")
    args = parser.parse_args()

    targets: list[tuple[str, str, str]] = []
    for spec in args.target:
        name, rest = spec.split("=", 1)
        if ":" in rest and not (len(rest) > 2 and rest[1] == ":" and rest.count(":") == 1):
            path_str, kind = rest.rsplit(":", 1)
        else:
            path_str, kind = rest, "analytics-workbench"
        targets.append((name.strip(), path_str.strip(), kind.strip()))
    results = [scan_project(n, p, k) for n, p, k in (targets or DEFAULT_TARGETS)]

    print("=== Loading States & Motion A11y Audit (Read-Only Micro-MVP) ===")
    header = f"{'Project':<24} {'Kind':<20} {'Files':>5} {'Delay':>5} {'Skel':>5} {'Spin/B':>6} {'Dis':>4} {'Toast':>5} {'Opt':>4} {'Retry':>5} {'Prog':>4} {'Anim':>5} {'PRM':>4} {'aBusy':>5} {'aLive':>5}"
    print(header)
    print("-" * len(header))
    for r in results:
        if "error" in r:
            print(f"{r['name']:<24} ERROR: {r['error']}")
            continue
        c = r["counts"]
        print(
            f"{r['name']:<24} {r['kind']:<20} {r['files_scanned']:>5} "
            f"{c['delay_min_duration']:>5} {c['skeleton_placeholder']:>5} "
            f"{c['spinner_or_loading_class']:>6} {c['disabled_guard']:>4} "
            f"{c['toast_or_notice']:>5} {c['optimistic_or_rollback']:>4} "
            f"{c['retry_ux']:>5} {c['progress_element']:>4} "
            f"{c['keyframes_or_animation']:>5} {c['reduced_motion_guard']:>4} "
            f"{c['aria_busy']:>5} {c['aria_live_or_status']:>5}"
        )

    print("\n--- Detected Gaps & Key Evidence ---")
    for r in results:
        print(f"\n[{r['name']}] ({r['kind']}, {r['path']})")
        for g in r.get("gaps", []):
            print(f"  - {g}")
        for key in ("spinner_or_loading_class", "reduced_motion_guard", "aria_busy", "aria_live_or_status", "inline_loading_text"):
            s = r.get("samples", {}).get(key, [])
            if s:
                print(f"  * {key}: {s[0]}")

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nSaved JSON report: {out_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

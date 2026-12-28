#!/usr/bin/env python3
"""Deterministic verifier for Mode 2 (playbook / hybrid) claims.jsonl ledgers."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

VALID_IMPORTANCE = ("load_bearing", "incidental")
VALID_STATUSES = ("confirmed", "plausible", "misleading", "false", "unverifiable")
URL_REQUIRED_STATUSES = ("confirmed", "misleading", "false")


def is_valid_http_url(raw: Any) -> bool:
    if not isinstance(raw, str):
        return False
    val = raw.strip()
    if not val or any(ch.isspace() for ch in val):
        return False
    parsed = urlparse(val)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def is_non_empty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


def make_issue(line: int, claim_id: str | None, code: str, message: str) -> dict[str, Any]:
    return {
        "line": line,
        "id": claim_id,
        "code": code,
        "message": message,
    }


def validate_claims_file(path: Path, strict: bool = False) -> dict[str, Any]:
    status_counts = {s: 0 for s in VALID_STATUSES}
    tier_counts = {str(t): 0 for t in range(1, 6)}
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    total_claims = 0
    load_bearing_count = 0
    load_bearing_confirmed = 0
    verdicts_requiring_url = 0
    url_backed_verdicts = 0

    if not path.is_file():
        errors.append(make_issue(0, None, "file_not_found", f"Claims file not found: {path}"))
        return {
            "ok": False,
            "strict": strict,
            "file": str(path),
            "total_claims": 0,
            "load_bearing_count": 0,
            "status_counts": status_counts,
            "tier_counts": tier_counts,
            "errors": errors,
            "warnings": warnings,
            "pass_rate_summary": {
                "confirmed_rate": 0.0,
                "falsified_or_misleading_rate": 0.0,
                "load_bearing_confirmed": 0,
                "load_bearing_total": 0,
                "load_bearing_confirmed_rate": 0.0,
                "verdicts_requiring_url": 0,
                "url_backed_verdicts": 0,
            },
        }

    raw_text = path.read_text(encoding="utf-8-sig")
    for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue

        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            errors.append(make_issue(line_no, None, "invalid_json", f"Invalid JSON: {exc}"))
            continue

        if not isinstance(obj, dict):
            errors.append(make_issue(line_no, None, "invalid_schema", "Each JSONL line must be a JSON object."))
            continue

        total_claims += 1

        # id validation & uniqueness
        cid_raw = obj.get("id")
        if not is_non_empty_str(cid_raw):
            cid: str | None = None
            errors.append(make_issue(line_no, None, "missing_id", "Claim field 'id' must be a non-empty string."))
        else:
            cid = cid_raw.strip()
            if cid in seen_ids:
                errors.append(make_issue(line_no, cid, "duplicate_id", f"Duplicate claim id '{cid}'."))
            seen_ids.add(cid)

        # claim text
        if not is_non_empty_str(obj.get("claim")):
            errors.append(make_issue(line_no, cid, "missing_claim", "Claim field 'claim' must be a non-empty string."))

        # importance enum
        importance = obj.get("importance")
        if importance not in VALID_IMPORTANCE:
            errors.append(
                make_issue(
                    line_no,
                    cid,
                    "invalid_importance",
                    f"Invalid importance '{importance}'. Allowed: {', '.join(VALID_IMPORTANCE)}.",
                )
            )
            importance = None
        elif importance == "load_bearing":
            load_bearing_count += 1

        # status enum
        status = obj.get("status")
        if status not in VALID_STATUSES:
            errors.append(
                make_issue(
                    line_no,
                    cid,
                    "invalid_status",
                    f"Invalid status '{status}'. Allowed: {', '.join(VALID_STATUSES)}.",
                )
            )
            status = None
        else:
            status_counts[status] += 1

        # source_tier validation (reject bool!)
        tier_raw = obj.get("source_tier")
        tier: int | None = None
        if isinstance(tier_raw, bool) or not isinstance(tier_raw, int) or tier_raw < 1 or tier_raw > 5:
            errors.append(
                make_issue(
                    line_no,
                    cid,
                    "invalid_source_tier",
                    f"Invalid source_tier '{tier_raw}'. Must be an integer in 1..5.",
                )
            )
        else:
            tier = tier_raw
            tier_counts[str(tier)] += 1

        # source_urls validation
        urls_raw = obj.get("source_urls")
        if urls_raw is None:
            source_urls: list[Any] = []
        elif not isinstance(urls_raw, list):
            source_urls = []
            errors.append(make_issue(line_no, cid, "invalid_source_urls", "'source_urls' must be a list of URLs."))
        else:
            source_urls = urls_raw

        valid_urls = [u.strip() for u in source_urls if is_valid_http_url(u)]
        for u in source_urls:
            if not is_valid_http_url(u):
                warnings.append(
                    make_issue(line_no, cid, "invalid_url_entry", f"Ignored non-http(s) URL entry: '{u}'.")
                )

        # Gate 2: Zero-memory-verdict rule
        if status in URL_REQUIRED_STATUSES:
            verdicts_requiring_url += 1
            if valid_urls:
                url_backed_verdicts += 1
            else:
                errors.append(
                    make_issue(
                        line_no,
                        cid,
                        "memory_verdict_no_url",
                        f"Status '{status}' requires at least 1 valid http(s):// URL in source_urls.",
                    )
                )

        # Gate 3: Tier-4 advertorial/self-report rule
        if importance == "load_bearing" and status == "confirmed":
            load_bearing_confirmed += 1
            if tier is not None and tier >= 4:
                errors.append(
                    make_issue(
                        line_no,
                        cid,
                        "tier4_only_confirmation",
                        f"Load-bearing claim cannot be marked 'confirmed' with source_tier={tier} (>= 4).",
                    )
                )
        elif importance == "incidental" and status == "confirmed" and tier is not None and tier >= 4:
            warnings.append(
                make_issue(
                    line_no,
                    cid,
                    "tier4_incidental_confirmation",
                    f"Incidental claim confirmed with source_tier={tier} (>= 4); prefer independent corroboration.",
                )
            )

        # Gate 4: Steelman rule for false claims
        if status == "false":
            if not is_non_empty_str(obj.get("steelman")):
                errors.append(
                    make_issue(
                        line_no,
                        cid,
                        "missing_steelman",
                        "Claim marked 'false' must include a non-empty 'steelman' field.",
                    )
                )
            if not is_non_empty_str(obj.get("refutation_evidence")):
                errors.append(
                    make_issue(
                        line_no,
                        cid,
                        "missing_refutation_evidence",
                        "Claim marked 'false' must include a non-empty 'refutation_evidence' field.",
                    )
                )

        # Helpful quality warnings (promoted to failure under --strict)
        if status == "confirmed" and not is_non_empty_str(obj.get("support_evidence")):
            warnings.append(
                make_issue(
                    line_no,
                    cid,
                    "missing_support_evidence",
                    "Claim marked 'confirmed' should include non-empty 'support_evidence'.",
                )
            )
        if status == "misleading" and not is_non_empty_str(obj.get("refutation_evidence")):
            warnings.append(
                make_issue(
                    line_no,
                    cid,
                    "missing_refutation_evidence_warning",
                    "Claim marked 'misleading' should include non-empty 'refutation_evidence'.",
                )
            )
        if importance == "load_bearing" and not is_non_empty_str(obj.get("source_quote")):
            warnings.append(
                make_issue(
                    line_no,
                    cid,
                    "missing_source_quote",
                    "Load-bearing claim should include 'source_quote'.",
                )
            )
        if status in URL_REQUIRED_STATUSES:
            dates_raw = obj.get("source_dates")
            if not isinstance(dates_raw, list) or not any(is_non_empty_str(d) for d in dates_raw):
                warnings.append(
                    make_issue(
                        line_no,
                        cid,
                        "missing_source_dates",
                        f"Claim marked '{status}' should include non-empty 'source_dates'.",
                    )
                )

    if total_claims == 0:
        errors.append(make_issue(0, None, "empty_claims_file", "Claims JSONL file contains zero claim records."))

    ok = len(errors) == 0 and (not strict or len(warnings) == 0)

    def ratio(num: int, den: int) -> float:
        return round(num / den, 4) if den > 0 else 0.0

    summary = {
        "confirmed_rate": ratio(status_counts["confirmed"], total_claims),
        "falsified_or_misleading_rate": ratio(
            status_counts["false"] + status_counts["misleading"], total_claims
        ),
        "load_bearing_confirmed": load_bearing_confirmed,
        "load_bearing_total": load_bearing_count,
        "load_bearing_confirmed_rate": ratio(load_bearing_confirmed, load_bearing_count),
        "verdicts_requiring_url": verdicts_requiring_url,
        "url_backed_verdicts": url_backed_verdicts,
    }

    return {
        "ok": ok,
        "strict": strict,
        "file": str(path),
        "total_claims": total_claims,
        "load_bearing_count": load_bearing_count,
        "status_counts": status_counts,
        "tier_counts": tier_counts,
        "errors": errors,
        "warnings": warnings,
        "pass_rate_summary": summary,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a claims.jsonl ledger for Mode 2/3 evaluations.")
    parser.add_argument("--file", required=True, help="Path to 02_research/claims.jsonl.")
    parser.add_argument("--strict", action="store_true", help="Fail gate on warnings as well as hard errors.")
    args = parser.parse_args()

    result = validate_claims_file(Path(args.file), strict=args.strict)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

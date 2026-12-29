"""Explicit combined report for simple Android strings and plural groups."""

import json
from typing import Sequence

from .android_plurals import compare_plurals, load_mixed_catalog
from .parser import CatalogError
from .plural_cli import _arguments, _ArgumentError, _diagnostic, _render_text as _plural_text
from .policy import compare_with_placeholder_coverage

_STRING_CODES = ("missing_key", "extra_key", "empty_translation", "placeholder_mismatch")


def compare_mixed(base, target, base_required=(), target_required=(),
                  placeholders="none", details=False) -> dict:
    """Keep resource types independent and reuse their established policies."""
    base_strings, base_plurals = base
    target_strings, target_plurals = target
    findings, coverage = compare_with_placeholder_coverage(
        base_strings, target_strings, placeholders)
    string_counts = dict.fromkeys(_STRING_CODES, 0)
    typed = []
    for finding in findings:
        string_counts[finding["code"]] += 1
        if details:
            # Do not include the original comparison's placeholder signatures.
            typed.append({"resource_type": "string", "name": finding["key"],
                          "quantity": None, "code": finding["code"]})
    string_report = {
        "base_keys": len(base_strings),
        "target_keys": len(target_strings),
        "finding_records": len(findings),
        "finding_counts": string_counts,
        "placeholder_coverage": {
            "shared_keys": coverage["shared_keys"],
            "checked": len(coverage["checked_keys"]),
            "skipped_unsupported": len(coverage["skipped_unsupported"]),
            "skipped_empty_translation": len(coverage["skipped_empty_translation_keys"]),
            "not_checked_disabled": len(coverage["not_checked_disabled_keys"]),
        },
    }
    plural_report = compare_plurals(base_plurals, target_plurals, base_required,
                                    target_required, placeholders, details)
    if details:
        for finding in plural_report.pop("findings"):
            typed.append({"resource_type": "plurals", "name": finding["group"],
                          "quantity": finding["quantity"], "code": finding["code"]})
    total = string_report["finding_records"] + plural_report["finding_records"]
    report = {
        "android_mixed_schema_version": 1,
        "status": "findings" if total else "clean",
        "placeholder_mode": placeholders,
        "finding_records": total,
        "strings": string_report,
        "plurals": plural_report,
    }
    if details:
        # Type order (string, plurals), then each original policy's order.
        report["findings"] = typed
    return report


def _render_text(report: dict) -> str:
    strings = report["strings"]
    lines = [
        "Toris L10n Doctor mixed Android check: " + report["status"],
        f"Total finding records: {report['finding_records']} (strings + plurals)",
        "String resources (independent from plural resource IDs):",
        f"Keys: {strings['base_keys']} base | {strings['target_keys']} target",
        f"String finding records: {strings['finding_records']}",
        "- " + ", ".join(f"{k} {v}" for k, v in strings["finding_counts"].items()),
        f"String placeholder coverage ({report['placeholder_mode']}):",
        "- " + ", ".join(f"{k} {v}" for k, v in strings["placeholder_coverage"].items()),
        "",
        "Plural resources (independent from string resource IDs):",
    ]
    # The nested plural report is precisely the existing count-only report.
    # Its final line advertises a plural-only details option; the combined
    # report has its own typed details below.
    lines.append(_plural_text(report["plurals"], show_details_hint=False))
    if "findings" in report:
        lines.append("Details (typed resource IDs):")
        for row in report["findings"]:
            quantity = " / " + row["quantity"] if row["quantity"] is not None else ""
            lines.append(f"- {row['resource_type']} {json.dumps(row['name'], ensure_ascii=True)}"
                         f"{quantity}: {row['code']}")
    else:
        lines.append("Resource IDs omitted; use --details for a private detailed report.")
    return "\n".join(lines)


def main(argv: Sequence[str]) -> int:
    try:
        base_path, target_path, base_required, target_required, placeholders, output, details = _arguments(
            argv, command="check-android-mixed",
            description="Check explicit Android XML files containing simple strings and plurals; no locale inference.",
            mixed=True)
    except _ArgumentError:
        return _diagnostic("error: invalid check-android-mixed arguments; see check-android-mixed --help")
    except (OSError, ValueError):
        from .cli import _discard_failed_stdout
        _discard_failed_stdout()
        return _diagnostic("error: unable to write report")

    try:
        base = load_mixed_catalog(base_path)
    except CatalogError as exc:
        return _diagnostic("error: base mixed catalog: " + json.dumps(str(exc), ensure_ascii=True))
    try:
        target = load_mixed_catalog(target_path)
    except CatalogError as exc:
        return _diagnostic("error: target mixed catalog: " + json.dumps(str(exc), ensure_ascii=True))
    report = compare_mixed(base, target, base_required, target_required, placeholders, details)
    payload = (json.dumps(report, ensure_ascii=True, indent=2)
               if output == "json" else _render_text(report))
    try:
        print(payload, flush=True)
    except (OSError, ValueError):
        from .cli import _discard_failed_stdout
        _discard_failed_stdout()
        return _diagnostic("error: unable to write report")
    return 1 if report["status"] == "findings" else 0

"""Compact, explicit multi-target summary over the existing pairwise policy."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Callable, Sequence

from .formats import format_choices
from .parser import CatalogError, load_json_catalog
from .policy import compare_with_placeholder_coverage

MAX_TARGETS = 64
_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_FINDING_CODES = ("missing_key", "extra_key", "empty_translation", "placeholder_mismatch")
_COVERAGE_COUNTS = (
    "shared_keys", "checked", "skipped_unsupported",
    "skipped_empty_translation", "not_checked_disabled",
)


class BatchInputError(ValueError):
    """An invalid explicit batch argument or catalog, with safe diagnostics."""


class _BatchParser(argparse.ArgumentParser):
    def error(self, _message: str) -> None:
        # argparse's original message can contain arbitrary argument values.
        # Batch diagnostics disclose neither paths nor malformed labels.
        # Keep the established machine-visible error usage unchanged. The
        # explicit --help output advertises the additional HTML format.
        _parser(include_html=False, formats=self.legacy_formats).print_usage(sys.stderr)
        self.exit(2, "error: invalid check-many arguments; see check-many --help\n")


def _html_requested(argv: Sequence[str]) -> bool:
    # The old compact help/error usage remains byte-exact except standalone
    # help and an explicitly selected HTML output. Do not mistake a literal
    # manifest filename (after "--") for an output selection.
    if tuple(argv) in (("-h",), ("--help",)):
        return True
    for index, token in enumerate(argv):
        if token == "--":
            break
        if token == "--output=html" or (
            token == "--output" and index + 1 < len(argv) and argv[index + 1] == "html"
        ):
            return True
    return False


def _parser(include_html: bool = False,
            formats: tuple = ("json", "android")) -> argparse.ArgumentParser:
    parser = _BatchParser(
        prog="l10n-doctor check-many",
        description="Summarize checks for explicit target catalogs; no resource keys or file paths in the report.",
        allow_abbrev=False,
    )
    # The pre-HTML Apple parser already showed the expanded input choices
    # for explicitly selected Apple requests. Preserve those error bytes too.
    parser.legacy_formats = formats
    # Collect the single-valued options too, so duplicates fail rather than
    # silently choose the last base, format or policy.
    parser.add_argument("--format", required=True, action="append", choices=formats)
    parser.add_argument("--base", required=True, action="append", metavar="PATH")
    parser.add_argument(
        "--target", required=True, action="append", nargs=2, metavar=("LABEL", "PATH"),
        help="One explicit target label and catalog; repeat 1-64 times.",
    )
    parser.add_argument("--placeholders", action="append", choices=("none", "named", "printf"))
    parser.add_argument("--output", action="append",
                        choices=("text", "json", "html") if include_html else ("text", "json"))
    return parser


def _one(values: list, default=None):
    if values is None:
        return default
    if len(values) != 1:
        raise BatchInputError("check-many single-value options must not be repeated")
    return values[0]


def _targets(raw: list[list[str]]) -> list[tuple[str, Path]]:
    if not 1 <= len(raw) <= MAX_TARGETS:
        raise BatchInputError("check-many requires 1 to 64 explicit targets")
    seen = set()
    result = []
    for label, path in raw:
        if _LABEL.fullmatch(label) is None:
            raise BatchInputError("target labels must be 1 to 64 ASCII letters, digits, hyphens or underscores, beginning with a letter or digit")
        folded = label.lower()
        if folded in seen:
            raise BatchInputError("target labels must be unique ignoring ASCII case")
        if not path:
            raise BatchInputError("target catalog path must not be empty")
        seen.add(folded)
        result.append((label, Path(path)))
    return sorted(result, key=lambda item: item[0])


def _pair_counts(base: dict[str, str], target: dict[str, str], placeholders: str) -> tuple[dict, dict]:
    # Keep a single pair's detailed findings/partition only long enough to
    # count them. The batch never retains or emits resource keys, values, or
    # placeholder labels. Reusing the pair policy prevents dialect drift.
    findings, coverage = compare_with_placeholder_coverage(base, target, placeholders)
    counts = dict.fromkeys(_FINDING_CODES, 0)
    for finding in findings:
        counts[finding["code"]] += 1
    return counts, {
        "shared_keys": coverage["shared_keys"],
        "checked": len(coverage["checked_keys"]),
        "skipped_unsupported": len(coverage["skipped_unsupported"]),
        "skipped_empty_translation": len(coverage["skipped_empty_translation_keys"]),
        "not_checked_disabled": len(coverage["not_checked_disabled_keys"]),
    }


def build_batch_report(
    *,
    format_name: str,
    base_path: Path,
    targets: list[tuple[str, Path]],
    placeholders: str,
    loader: Callable[[Path], dict[str, str]],
) -> dict:
    """Read the explicit reference once and each supplied target in order.

    The CLI validates the number, spelling and uniqueness of target labels
    before calling this function. No report is returned on a failed catalog.
    Counts across different labels describe comparison records, not unique
    resource keys. The caller is responsible for any output.
    """
    try:
        base = loader(base_path)
    except CatalogError as exc:
        raise BatchInputError("base catalog: " + json.dumps(str(exc), ensure_ascii=True)) from None

    rows = []
    all_findings = dict.fromkeys(_FINDING_CODES, 0)
    all_coverage = dict.fromkeys(_COVERAGE_COUNTS, 0)
    for label, path in targets:
        try:
            target = loader(path)
        except CatalogError as exc:
            # The label is restricted before I/O; the parser's CatalogError
            # carries only its fixed, safe diagnostic (never the path/value).
            raise BatchInputError(
                f"target {label} catalog: " + json.dumps(str(exc), ensure_ascii=True)
            ) from None
        findings, coverage = _pair_counts(base, target, placeholders)
        total = sum(findings.values())
        rows.append({
            "label": label,
            "status": "findings" if total else "clean",
            "target_keys": len(target),
            "finding_records": total,
            "finding_counts": findings,
            "placeholder_coverage": coverage,
        })
        for code in _FINDING_CODES:
            all_findings[code] += findings[code]
        for count in _COVERAGE_COUNTS:
            all_coverage[count] += coverage[count]
        del target

    finding_records = sum(all_findings.values())
    clean_targets = sum(row["status"] == "clean" for row in rows)
    return {
        "batch_schema_version": 1,
        "status": "findings" if finding_records else "clean",
        "format": format_name,
        "placeholder_mode": placeholders,
        "base_keys": len(base),
        "target_count": len(rows),
        "summary": {
            "clean_targets": clean_targets,
            "finding_targets": len(rows) - clean_targets,
            "target_keys": sum(row["target_keys"] for row in rows),
            "finding_records": finding_records,
            "finding_counts": all_findings,
            "placeholder_coverage": all_coverage,
        },
        "targets": rows,
    }


def _finding_text(counts: dict) -> str:
    return (
        f"{counts['missing_key']} missing, {counts['extra_key']} extra, "
        f"{counts['empty_translation']} blank, {counts['placeholder_mismatch']} placeholder mismatch"
    )


def _coverage_text(counts: dict) -> str:
    return (
        f"{counts['shared_keys']} shared, {counts['checked']} checked, "
        f"{counts['skipped_unsupported']} unsupported, "
        f"{counts['skipped_empty_translation']} empty translation, "
        f"{counts['not_checked_disabled']} disabled"
    )


def _render_text(report: dict) -> str:
    summary = report["summary"]
    lines = [
        "Toris L10n Doctor batch: " + report["status"],
        f"Format: {report['format']} | Base keys: {report['base_keys']} | Targets: {report['target_count']}",
        f"Placeholder mode: {report['placeholder_mode']}",
        (
            f"Targets: {summary['clean_targets']} clean | {summary['finding_targets']} with findings "
            f"| {summary['target_keys']} target-key records | {summary['finding_records']} finding records"
        ),
        "Finding totals: " + _finding_text(summary["finding_counts"]),
        "Placeholder coverage totals: " + _coverage_text(summary["placeholder_coverage"]),
        "Counts sum per target comparison, not unique resource keys. Checked is not a correctness verdict.",
        "Targets (resource keys, copy, placeholders and paths omitted):",
    ]
    for row in report["targets"]:
        lines.append(
            f"- {row['label']}: {row['status']} | {row['target_keys']} target keys | "
            f"{row['finding_records']} findings ({_finding_text(row['finding_counts'])}) | "
            f"coverage: {_coverage_text(row['placeholder_coverage'])}"
        )
    return "\n".join(lines)


def _diagnostic(message: str) -> int:
    try:
        print(message, file=sys.stderr)
    except (OSError, ValueError):
        pass
    return 2


def main(argv: Sequence[str]) -> int:
    args = _parser(include_html=_html_requested(argv),
                   formats=format_choices(argv)).parse_args(argv)
    try:
        format_name = _one(args.format)
        base_value = _one(args.base)
        if not base_value:
            raise BatchInputError("base catalog path must not be empty")
        base_path = Path(base_value)
        placeholders = _one(args.placeholders, "none")
        output = _one(args.output, "text")
        targets = _targets(args.target)
        loader = load_json_catalog
        if format_name == "android":
            from .android import load_android_catalog
            loader = load_android_catalog
        elif format_name == "apple":
            from .apple import load_apple_catalog
            loader = load_apple_catalog
        report = build_batch_report(
            format_name=format_name, base_path=base_path,
            targets=targets, placeholders=placeholders, loader=loader,
        )
    except BatchInputError as exc:
        return _diagnostic(f"error: {exc}")
    except Exception:
        # Do not accidentally disclose input or internal structures from an
        # unexpected preparation failure. Known catalog refusals stay specific.
        return _diagnostic("error: unable to prepare batch report")

    if output == "html":
        from .html_report import render_html
        payload = render_html(report)
    else:
        payload = (json.dumps(report, ensure_ascii=True, indent=2)
                   if output == "json" else _render_text(report))
    try:
        print(payload, flush=True)
    except (OSError, ValueError):
        from .cli import _discard_failed_stdout
        _discard_failed_stdout()
        return _diagnostic("error: unable to write report")
    return 1 if report["status"] == "findings" else 0

"""Private count-only change report for two explicit flat-catalog pairs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from .parser import CatalogError, load_json_catalog
from .policy import compare_with_placeholder_coverage


_CODES = ("missing_key", "extra_key", "empty_translation", "placeholder_mismatch")
_ROLES = ("before-base", "before-target", "after-base", "after-target")


class ReleaseError(ValueError):
    """Fixed safe error; no path, resource key or copy in the diagnostic."""


class _ReleaseParser(argparse.ArgumentParser):
    def error(self, _message: str) -> None:
        raise ReleaseError("invalid compare-release arguments; see compare-release --help")


def _arguments(argv: Sequence[str]):
    parser = _ReleaseParser(
        prog="l10n-doctor compare-release",
        description="Compare findings in two explicit flat-catalog pairs, without emitting keys or copy.",
        allow_abbrev=False,
    )
    parser.add_argument("--format", required=True, action="append",
                        choices=("json", "android", "apple"))
    for role in _ROLES:
        parser.add_argument("--" + role, required=True, action="append", metavar="PATH")
    parser.add_argument("--placeholders", action="append", choices=("none", "named", "printf"))
    parser.add_argument("--fail-on", action="append", choices=("after", "new-or-changed"),
                        help="Gate all after findings (default), or newly added/changed retained findings.")
    parser.add_argument("--output", action="append", choices=("text", "json", "html"))
    args = parser.parse_args(argv)
    # All single-value options must be present exactly once if supplied.
    for values in vars(args).values():
        if values is not None and (len(values) != 1 or not values[0]):
            raise ReleaseError("compare-release single-value options require exactly one nonempty value")
    return (args.format[0],
            [Path(getattr(args, role.replace("-", "_"))[0]) for role in _ROLES],
            (args.placeholders or ["none"])[0],
            (args.fail_on or ["after"])[0],
            (args.output or ["text"])[0])


def _counts(identities) -> dict:
    result = dict.fromkeys(_CODES, 0)
    for code, _key in identities:
        result[code] += 1
    return {"finding_records": sum(result.values()), "finding_counts": result}


def _load(loader, path: Path, role: str):
    try:
        return loader(path)
    except CatalogError as exc:
        # All selected loaders use fixed diagnostics or numeric parse
        # positions only. Do not expose original parser exception chains.
        raise ReleaseError(f"{role} catalog: " + json.dumps(str(exc), ensure_ascii=True)) from None


def _snapshot(loader, base_path: Path, target_path: Path, side: str, placeholders: str):
    base = _load(loader, base_path, side + "-base")
    target = _load(loader, target_path, side + "-target")
    findings, coverage = compare_with_placeholder_coverage(base, target, placeholders)
    # Retain only exact identity and normalized signature pair (for mismatch
    # records). Values are never included in the snapshot's public object.
    identities = {
        (finding["code"], finding["key"]): (
            (finding["base_placeholders"], finding["target_placeholders"])
            if finding["code"] == "placeholder_mismatch" else None
        )
        for finding in findings
    }
    checked = set(coverage["checked_keys"])
    unsupported = {item["key"] for item in coverage["skipped_unsupported"]}
    blank = set(coverage["skipped_empty_translation_keys"])
    disabled = set(coverage["not_checked_disabled_keys"])
    report = {
        "status": "findings" if identities else "clean",
        "base_keys": len(base),
        "target_keys": len(target),
        **_counts(identities),
        "placeholder_coverage": {
            "shared_keys": coverage["shared_keys"],
            "checked": len(checked),
            "skipped_unsupported": len(unsupported),
            "skipped_empty_translation": len(blank),
            "not_checked_disabled": len(disabled),
        },
    }
    # Sets are disjoint partitions of shared keys under the existing policy.
    return report, identities, checked, unsupported, blank, disabled


def build_report(format_name: str, paths: list[Path], placeholders: str, fail_on: str) -> dict:
    loader = load_json_catalog
    if format_name == "android":
        from .android import load_android_catalog
        loader = load_android_catalog
    elif format_name == "apple":
        from .apple import load_apple_catalog
        loader = load_apple_catalog

    before, old, old_checked, _, _, _ = _snapshot(loader, paths[0], paths[1], "before", placeholders)
    after, new, checked, unsupported, blank, disabled = _snapshot(
        loader, paths[2], paths[3], "after", placeholders
    )
    added = new.keys() - old.keys()
    resolved = old.keys() - new.keys()
    retained = old.keys() & new.keys()
    changed = {identity for identity in retained if old[identity] != new[identity]}
    # Same code + exact key is retained. For a retained mismatch, a changed
    # normalized signature pair is observable, not an ordering/severity claim.
    gate = new.keys() if fail_on == "after" else added | changed
    gate_counts = _counts(gate)
    return {
        "release_schema_version": 1,
        "format": format_name,
        "placeholder_mode": placeholders,
        "status": after["status"],
        "before": before,
        "after": after,
        "changes": {
            "new": _counts(added),
            "resolved": _counts(resolved),
            "retained": _counts(retained),
            "changed_retained_mismatch": len(changed),
            "unchanged_retained": len(retained - changed),
        },
        "previously_checked": {
            "total": len(old_checked),
            "still_checked": len(old_checked & checked),
            "now_skipped_unsupported": len(old_checked & unsupported),
            "now_skipped_empty_translation": len(old_checked & blank),
            # Mode is fixed across both snapshots. A previously checked key
            # cannot transition to disabled; include disabled in shared
            # membership anyway so the expression states the actual partition.
            "no_longer_shared": len(old_checked - (checked | unsupported | blank | disabled)),
        },
        "gate": {
            "fail_on": fail_on,
            "status": "findings" if gate_counts["finding_records"] else "clean",
            **gate_counts,
        },
    }


def _finding_text(section: dict) -> str:
    return f'{section["finding_records"]} (' + ", ".join(
        f"{section['finding_counts'][code]} {code}" for code in _CODES
    ) + ")"


def _render_text(report: dict) -> str:
    lines = [
        "Toris L10n Doctor release: after " + report["status"],
        f"Format: {report['format']} | Placeholder mode: {report['placeholder_mode']}",
    ]
    for side in ("before", "after"):
        snapshot = report[side]
        coverage = snapshot["placeholder_coverage"]
        lines.extend([
            f"{side.capitalize()}: {snapshot['status']} | Base keys: {snapshot['base_keys']} | Target keys: {snapshot['target_keys']}",
            "  Findings: " + _finding_text(snapshot),
            "  Placeholder coverage: " + ", ".join(f"{value} {name}" for name, value in coverage.items()),
        ])
    changes = report["changes"]
    for name in ("new", "resolved", "retained"):
        lines.append(f"{name.capitalize()} findings: " + _finding_text(changes[name]))
    lines.append(
        f"Retained: {changes['changed_retained_mismatch']} changed mismatch signatures, "
        f"{changes['unchanged_retained']} unchanged (within retained findings)"
    )
    lines.append("Previously checked: " + ", ".join(
        f"{value} {name}" for name, value in report["previously_checked"].items()
    ))
    gate = report["gate"]
    lines.extend([
        f"Gate ({gate['fail_on']}): {gate['status']} | " + _finding_text(gate),
        "Changed mismatch signatures do not establish worsening; coverage transitions are not gate findings.",
        "Checked is not a correctness verdict. A clean gate may still have after findings.",
        "Resource keys, copy, signatures and paths omitted.",
    ])
    return "\n".join(lines)


def _diagnostic(message: str) -> int:
    try:
        print("error: " + message, file=sys.stderr)
    except (OSError, ValueError):
        pass
    return 2


def main(argv: Sequence[str]) -> int:
    try:
        format_name, paths, placeholders, fail_on, output = _arguments(argv)
        report = build_report(format_name, paths, placeholders, fail_on)
        if output == "html":
            from .release_html import render_html
            payload = render_html(report)
        else:
            payload = (json.dumps(report, ensure_ascii=True, indent=2)
                       if output == "json" else _render_text(report))
    except ReleaseError as exc:
        return _diagnostic(str(exc))
    except Exception:
        # Any preparation failure is atomic; avoid exposing private input
        # through unintended tracebacks or argument/exception representation.
        return _diagnostic("unable to prepare release comparison")
    try:
        print(payload, flush=True)
    except (OSError, ValueError):
        from .cli import _discard_failed_stdout
        _discard_failed_stdout()
        return _diagnostic("unable to write report")
    return 1 if report["gate"]["status"] == "findings" else 0

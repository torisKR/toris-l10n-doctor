"""Explicit count-only plural check, with optional resource ID details."""

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from .android_plurals import QUANTITIES, compare_plurals, load_plural_catalog
from .parser import CatalogError


class _ArgumentError(ValueError):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, _message):
        # Never include arbitrary argument values or paths in diagnostics.
        raise _ArgumentError()


def _arguments(argv: Sequence[str], command="check-plurals",
               description="Check explicit simple Android plural groups; no locale inference.",
               mixed=False):
    p = _Parser(prog="l10n-doctor " + command, allow_abbrev=False,
                description=description)
    p.add_argument("--base", required=True, action="append", metavar="PATH")
    p.add_argument("--target", required=True, action="append", metavar="PATH")
    p.add_argument("--base-require", action="append", choices=QUANTITIES,
                   help="Locally required base category; repeat as needed (other always required).")
    p.add_argument("--target-require", action="append", choices=QUANTITIES,
                   help="Locally required target category; repeat as needed (other always required).")
    p.add_argument("--placeholders", action="append", choices=("none", "printf"),
                   help=("Optional narrow string and same-item comparison (default none)." if mixed
                         else "Optional narrow same-item comparison (default none)."))
    p.add_argument("--output", action="append", choices=("text", "json"),
                   help="Report format (default text).")
    p.add_argument("--details", action="count", default=0,
                   help=("Include typed resource IDs and quantities, never original text." if mixed
                         else "Include resource group IDs and quantities, never original text."))
    args = p.parse_args(argv)

    def one(values, default=None):
        if values is None:
            return default
        if len(values) != 1 or not values[0]:
            raise _ArgumentError()
        return values[0]

    def required(values):
        values = values or []
        if len(values) != len(set(values)):
            raise _ArgumentError()
        return values

    if args.details > 1:
        raise _ArgumentError()
    return (Path(one(args.base)), Path(one(args.target)), required(args.base_require),
            required(args.target_require), one(args.placeholders, "none"),
            one(args.output, "text"), bool(args.details))


def _render_text(report: dict, show_details_hint: bool = True) -> str:
    req = report["required_quantities"]
    groups = (report["base_groups"], report["target_groups"], report["shared_groups"])
    items = (report["base_items"], report["target_items"],
             report["base_only_items"], report["target_only_items"])
    lines = [
        "Toris L10n Doctor plural check: " + report["status"],
        f"Groups: {groups[0]} base | {groups[1]} target | {groups[2]} shared",
        f"Items: {items[0]} base | {items[1]} target | {items[2]} base only | {items[3]} target only",
        "Local required quantities: base " + ", ".join(req["base"]) + " | target " + ", ".join(req["target"]),
        "Explicit quantity counts (groups containing each category):",
    ]
    for side, values in report["quantity_counts"].items():
        lines.append(f"- {side}: " + ", ".join(f"{q} {values[q]}" for q in QUANTITIES))
    lines.extend((f"Finding records: {report['finding_records']}",
                  "- " + ", ".join(f"{k} {v}" for k,v in report["finding_counts"].items()),
                  f"Placeholder coverage ({report['placeholder_mode']}) of shared group+quantity items:"))
    lines.append("- " + ", ".join(f"{k} {v}" for k,v in report["placeholder_coverage"].items()))
    lines.extend((
        "Quantity sets may differ across languages; base-only/target-only items are not parity findings.",
        "Checked is not a correctness verdict. No locale rules, fallback simulation, AAPT or runtime validation.",
        "Resource values, placeholder signatures and paths omitted.",
    ))
    if "findings" in report:
        lines.append("Details (resource IDs):")
        for row in report["findings"]:
            quantity = " / " + row["quantity"] if row["quantity"] is not None else ""
            lines.append(f"- {row['code']} {json.dumps(row['group'], ensure_ascii=True)}{quantity}")
    elif show_details_hint:
        lines.append("Resource IDs omitted; use --details for a private detailed report.")
    return "\n".join(lines)


def _diagnostic(message: str) -> int:
    try:
        print(message, file=sys.stderr)
    except (OSError, ValueError):
        pass
    return 2


def main(argv: Sequence[str]) -> int:
    try:
        base_path, target_path, base_required, target_required, placeholders, output, details = _arguments(argv)
    except _ArgumentError:
        return _diagnostic("error: invalid check-plurals arguments; see check-plurals --help")
    except (OSError, ValueError):
        from .cli import _discard_failed_stdout
        _discard_failed_stdout()
        return _diagnostic("error: unable to write report")

    try:
        base = load_plural_catalog(base_path)
    except CatalogError as exc:
        return _diagnostic("error: base plural catalog: " + json.dumps(str(exc), ensure_ascii=True))
    try:
        target = load_plural_catalog(target_path)
    except CatalogError as exc:
        return _diagnostic("error: target plural catalog: " + json.dumps(str(exc), ensure_ascii=True))
    report = compare_plurals(base, target, base_required, target_required, placeholders, details)
    payload = (json.dumps(report, ensure_ascii=True, indent=2)
               if output == "json" else _render_text(report))
    try:
        print(payload, flush=True)
    except (OSError, ValueError):
        from .cli import _discard_failed_stdout
        _discard_failed_stdout()
        return _diagnostic("error: unable to write report")
    return 1 if report["status"] == "findings" else 0

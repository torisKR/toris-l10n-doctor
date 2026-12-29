"""Read-only preflight for an explicit simple Godot localization CSV table."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Iterator, Sequence

from .parser import CatalogError, _read_catalog
from .policy import _named, _printf


MAX_ROWS = 20_000
MAX_COLUMNS = 128
MAX_TARGETS = 64
MAX_DETAILS = 100_000
_LOCALE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)*\Z", re.ASCII)
_COMMENT = re.compile(r"_[A-Za-z0-9_-]{0,63}\Z", re.ASCII)
_STOP = re.compile('[,"\r\n]')
_BARE_CR = re.compile(r"\r(?!\n)")
_FINDINGS = ("blank_base_cell", "blank_target_cell", "placeholder_mismatch")
_COVERAGE = ("comparisons", "checked", "skipped_blank", "skipped_unsupported",
             "not_checked_disabled")


def _locale(label: str) -> bool:
    # A deliberately local lexical subset, not Godot's supported locale
    # list or an inference/normalization of language identifiers.
    return len(label) <= 64 and _LOCALE.fullmatch(label) is not None


def _records(text: str) -> Iterator[list[str]]:
    """Yield strict comma-delimited logical records.

    Quotes may only open a field, doubled quotes inside it are literal,
    and closing quotes must be followed by a delimiter, newline or EOF.
    LF and CRLF are accepted, including inside quoted text. No bare CR,
    unquoted quotes, whitespace after closing quotes or partial record.
    """
    if not text:
        raise CatalogError("Godot CSV must contain a header record")
    if "\x00" in text or _BARE_CR.search(text):
        raise CatalogError("Godot CSV must not contain NUL or bare CR characters")
    size = len(text)
    index = 0
    fields = []
    while True:
        if index < size and text[index] == '"':
            index += 1
            chunks = []
            while True:
                quote = text.find('"', index)
                if quote < 0:
                    raise CatalogError("Godot CSV contains an unclosed quoted field")
                chunks.append(text[index:quote])
                if quote + 1 < size and text[quote + 1] == '"':
                    chunks.append('"')
                    index = quote + 2
                else:
                    index = quote + 1
                    break
            value = "".join(chunks)
            if index < size and text[index] not in ",\r\n":
                raise CatalogError("Godot CSV has unexpected characters after a quoted field")
        else:
            stop = _STOP.search(text, index)
            end = stop.start() if stop else size
            if end < size and text[end] == '"':
                raise CatalogError("Godot CSV has an unquoted double quote")
            value = text[index:end]
            index = end
        fields.append(value)
        if len(fields) > MAX_COLUMNS:
            raise CatalogError("Godot CSV exceeds the 128 column limit")
        if index == size:
            yield fields
            return
        if text[index] == ",":
            index += 1
            # If the comma is the last byte, the next field is empty.
            continue
        # A bare CR has already been refused, so CR here is CRLF.
        index += 2 if text[index] == "\r" else 1
        yield fields
        fields = []
        if index == size:
            return


def _selection(base: str, targets: Sequence[str]) -> list[str]:
    if not _locale(base) or not 1 <= len(targets) <= MAX_TARGETS:
        raise ValueError("invalid Godot CSV locale selection")
    seen = {base.lower()}
    for label in targets:
        if not _locale(label) or label.lower() in seen:
            raise ValueError("invalid Godot CSV locale selection")
        seen.add(label.lower())
    return sorted(targets)


def _read_rows(path: Path) -> Iterator[list[str]]:
    raw = _read_catalog(Path(path))
    if raw.startswith(b"\xef\xbb\xbf"):
        raise CatalogError("Godot CSV must be UTF-8 without a BOM")
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise CatalogError("Godot CSV must be valid UTF-8") from None
    return _records(text)


def build_report(path: Path, base: str, targets: Sequence[str],
                 placeholders: str = "none", details: bool = False) -> dict:
    """Validate the entire explicit table; compare only selected columns."""
    chosen = _selection(base, targets)
    if placeholders not in ("none", "named", "printf"):
        raise ValueError("invalid Godot CSV placeholder mode")
    rows = _read_rows(path)
    header = next(rows)
    if len(header) < 3:
        raise CatalogError("Godot CSV must contain a key column and at least two locale columns")
    # Godot ignores the first header cell. Other headers are restricted to
    # the documented ordinary locale/comment layout; ?plural/?context
    # introduced in later releases and other metadata are not flattened.
    locale_columns = {}
    comment_columns = 0
    seen_headers = set()
    for index, label in enumerate(header[1:], 1):
        if _locale(label):
            locale_columns[label] = index
        elif _COMMENT.fullmatch(label) is not None:
            comment_columns += 1
        else:
            raise CatalogError("Godot CSV has an unsupported locale or comment header")
        folded = label.lower()
        if folded in seen_headers:
            raise CatalogError("Godot CSV has an ambiguous duplicate column header")
        seen_headers.add(folded)
    if base not in locale_columns or any(label not in locale_columns for label in chosen):
        raise CatalogError("a selected locale is absent from the Godot CSV header")

    totals = dict.fromkeys(_FINDINGS, 0)
    total_coverage = dict.fromkeys(_COVERAGE, 0)
    target_reports = [{
        "locale": label,
        "finding_records": 0,
        "finding_counts": dict.fromkeys(_FINDINGS[1:], 0),
        "placeholder_coverage": dict.fromkeys(_COVERAGE, 0),
    } for label in chosen]
    details_rows = []
    detail_overflow = False
    keys = set()
    data_rows = 0
    signature = _named if placeholders == "named" else _printf

    def finding(code, row, label, target_report=None):
        nonlocal detail_overflow
        totals[code] += 1
        if target_report is not None:
            target_report["finding_records"] += 1
            target_report["finding_counts"][code] += 1
        if details:
            if len(details_rows) < MAX_DETAILS:
                details_rows.append({"row": row, "locale": label, "code": code})
            else:
                # Keep validating all records; never emit a partial details
                # report or retain an unbounded number of findings.
                detail_overflow = True

    for row_number, row in enumerate(rows, 2):
        if data_rows >= MAX_ROWS:
            raise CatalogError("Godot CSV exceeds the 20000 data row limit")
        if len(row) != len(header):
            raise CatalogError(f"Godot CSV record {row_number} has the wrong number of fields")
        key = row[0]
        if not key.strip():
            raise CatalogError(f"Godot CSV record {row_number} must contain a nonblank key")
        if key == "?pluralrule":
            raise CatalogError("Godot CSV plural metadata is unsupported")
        if key in keys:
            raise CatalogError(f"Godot CSV record {row_number} has a duplicate key")
        keys.add(key)
        data_rows += 1
        base_value = row[locale_columns[base]]
        base_blank = not base_value.strip()
        if base_blank:
            finding("blank_base_cell", row_number, base)
        # Evaluate the base signature at most once per row, never unselected
        # values or comment cells. No placeholder labels are produced.
        base_sig = signature(base_value) if placeholders != "none" and not base_blank else None
        for target_report in target_reports:
            label = target_report["locale"]
            target_value = row[locale_columns[label]]
            target_blank = not target_value.strip()
            if target_blank:
                finding("blank_target_cell", row_number, label, target_report)
            coverage = target_report["placeholder_coverage"]
            coverage["comparisons"] += 1
            if base_blank or target_blank:
                category = "skipped_blank"
            elif placeholders == "none":
                category = "not_checked_disabled"
            elif base_sig is None:
                category = "skipped_unsupported"
            else:
                target_sig = signature(target_value)
                if target_sig is None:
                    category = "skipped_unsupported"
                else:
                    category = "checked"
                    if base_sig != target_sig:
                        finding("placeholder_mismatch", row_number, label, target_report)
            coverage[category] += 1

    if detail_overflow:
        raise CatalogError("Godot CSV details exceed 100000 finding records; use count-only output or fewer targets")
    for target_report in target_reports:
        for key in _COVERAGE:
            total_coverage[key] += target_report["placeholder_coverage"][key]
    total = sum(totals.values())
    result = {
        "godot_csv_schema_version": 1,
        "status": "findings" if total else "clean",
        "base_locale": base,
        "placeholder_mode": placeholders,
        "data_rows": data_rows,
        "locale_columns": len(locale_columns),
        "comment_columns": comment_columns,
        "target_count": len(chosen),
        "finding_records": total,
        "finding_counts": totals,
        "placeholder_coverage": total_coverage,
        "targets": target_reports,
    }
    if details:
        result["findings"] = details_rows
    return result


class _ArgumentError(ValueError):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, _message):
        # Invalid arbitrary path/locale arguments or copy never get echoed.
        raise _ArgumentError()


def _arguments(argv: Sequence[str]):
    p = _Parser(prog="l10n-doctor check-godot-csv", allow_abbrev=False,
                description="Check selected locale columns in one explicit simple Godot CSV table.")
    p.add_argument("--file", required=True, action="append", metavar="PATH")
    p.add_argument("--base-locale", required=True, action="append", metavar="LABEL")
    p.add_argument("--target-locale", required=True, action="append", metavar="LABEL",
                   help="One exact locale column label; repeat 1-64 times.")
    p.add_argument("--placeholders", action="append", choices=("none", "named", "printf"))
    p.add_argument("--output", action="append", choices=("text", "json"))
    p.add_argument("--details", action="count", default=0,
                   help="Include logical row, locale and code, never original key or copy.")
    args = p.parse_args(argv)

    def one(values, default=None):
        if values is None:
            return default
        if len(values) != 1 or not values[0]:
            raise _ArgumentError()
        return values[0]

    if args.details > 1:
        raise _ArgumentError()
    base = one(args.base_locale)
    try:
        chosen = _selection(base, args.target_locale)
    except ValueError:
        raise _ArgumentError() from None
    return (Path(one(args.file)), base, chosen, one(args.placeholders, "none"),
            one(args.output, "text"), bool(args.details))


def _render_text(report: dict) -> str:
    lines = [
        "Toris L10n Doctor Godot CSV: " + report["status"],
        f"Data rows: {report['data_rows']} | Locale columns: {report['locale_columns']} | Comment columns: {report['comment_columns']}",
        f"Base: {report['base_locale']} | Selected targets: {report['target_count']} | Placeholder mode: {report['placeholder_mode']}",
        f"Finding records: {report['finding_records']}",
        "- " + ", ".join(f"{k} {v}" for k, v in report["finding_counts"].items()),
        "Placeholder coverage totals (selected target-row comparisons):",
        "- " + ", ".join(f"{k} {v}" for k, v in report["placeholder_coverage"].items()),
        "Selected targets:",
    ]
    for target in report["targets"]:
        lines.append(f"- {target['locale']}: {target['finding_records']} target findings")
        lines.append("  " + ", ".join(f"{k} {v}" for k, v in target["finding_counts"].items()))
        lines.append("  " + ", ".join(f"{k} {v}" for k, v in target["placeholder_coverage"].items()))
    lines.extend((
        "Each blank base cell is counted once; each blank target cell separately.",
        "No missing/extra key verdict for cells in the shared table. Checked is not a correctness verdict.",
        "Only explicit selected columns compared; no Godot locale rules, import or runtime validation.",
        "Original keys, values, placeholder signatures and file paths omitted.",
    ))
    if "findings" in report:
        lines.append("Details (logical CSV record number; header is row 1):")
        for row in report["findings"]:
            lines.append(f"- row {row['row']} | locale {row['locale']} | {row['code']}")
    else:
        lines.append("Use --details for logical row numbers and locales.")
    return "\n".join(lines)


def _diagnostic(message: str) -> int:
    try:
        print(message, file=sys.stderr)
    except (OSError, ValueError):
        pass
    return 2


def main(argv: Sequence[str]) -> int:
    try:
        path, base, targets, placeholders, output, details = _arguments(argv)
    except _ArgumentError:
        return _diagnostic("error: invalid check-godot-csv arguments; see check-godot-csv --help")
    except (OSError, ValueError):
        from .cli import _discard_failed_stdout
        _discard_failed_stdout()
        return _diagnostic("error: unable to write report")
    try:
        report = build_report(path, base, targets, placeholders, details)
    except CatalogError as exc:
        return _diagnostic("error: Godot CSV catalog: " + json.dumps(str(exc), ensure_ascii=True))
    payload = json.dumps(report, ensure_ascii=True, indent=2) if output == "json" else _render_text(report)
    try:
        print(payload, flush=True)
    except (OSError, ValueError):
        from .cli import _discard_failed_stdout
        _discard_failed_stdout()
        return _diagnostic("error: unable to write report")
    return 1 if report["status"] == "findings" else 0

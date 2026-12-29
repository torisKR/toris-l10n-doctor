"""Read-only strict singular gettext POT to PO preflight."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from typing import Sequence

from .parser import CatalogError, _read_catalog
from .policy import _named, _printf


MAX_ENTRIES = 20_000
_DIRECTIVE = re.compile(r"(msgctxt|msgid|msgstr)[ \t]+(.+)\Z")
_FLAG = re.compile(r"(?:fuzzy|no-wrap|[a-z][a-z0-9-]{0,63}-format)\Z", re.ASCII)
_CONTENT_TYPE = re.compile(r"content-type(?:[ \t]*:|[ \t]+|\Z)", re.IGNORECASE | re.ASCII)
_CHARSET = re.compile(
    r'text/plain[ \t]*;[ \t]*charset[ \t]*=[ \t]*(?:"(UTF-8|CHARSET)"|(UTF-8|CHARSET))[ \t]*\Z',
    re.IGNORECASE | re.ASCII,
)
_ESCAPES = {'"': '"', "\\": "\\", "n": "\n", "r": "\r", "t": "\t"}
_FINDINGS = ("missing_entry", "extra_entry", "blank_translation", "fuzzy_translation", "placeholder_mismatch")
_COVERAGE = ("shared_entries", "checked", "skipped_fuzzy", "skipped_blank",
             "skipped_unsupported", "not_checked_disabled")


@dataclass(frozen=True)
class _Entry:
    ordinal: int
    translation: str
    fuzzy: bool


@dataclass(frozen=True)
class _Catalog:
    entries: dict[tuple[str | None, str], _Entry]
    header_present: bool


def _literal(raw: str, line: int) -> str:
    # Precisely one quoted fragment per directive or continuation line.
    # Decode only the documented narrow C-style escapes; no eval or
    # permissive replacement of unsupported escapes.
    if not raw.startswith('"'):
        raise CatalogError(f"gettext line {line} must contain one quoted string")
    parts = []
    i = 1
    while i < len(raw):
        c = raw[i]
        if c == '"':
            if i + 1 != len(raw):
                raise CatalogError(f"gettext line {line} has text after a quoted string")
            return "".join(parts)
        if c == "\\":
            i += 1
            if i == len(raw) or raw[i] not in _ESCAPES:
                raise CatalogError(f"gettext line {line} has an unsupported escape")
            parts.append(_ESCAPES[raw[i]])
        elif ord(c) < 32 or ord(c) == 127:
            raise CatalogError(f"gettext line {line} contains an unescaped ASCII control")
        else:
            parts.append(c)
        i += 1
    raise CatalogError(f"gettext line {line} has an unclosed quoted string")


def _header(value: str, template: bool) -> None:
    # Header metadata is excluded from comparisons. Honor only the
    # documented simple charset declaration if it is present; do not
    # derive a locale, plural rule, or render metadata into reports.
    seen = False
    for line in value.split("\n"):
        field = line.strip(" \t\r")
        if _CONTENT_TYPE.match(field) is None:
            continue
        name, delimiter, declared = field.partition(":")
        if seen or not delimiter or name.strip(" \t").lower() != "content-type":
            raise CatalogError("gettext header has a duplicate or malformed Content-Type field")
        seen = True
        match = _CHARSET.fullmatch(declared.strip(" \t"))
        if match is None:
            raise CatalogError("gettext header must use an ordinary UTF-8 Content-Type declaration if present")
        charset = (match.group(1) or match.group(2)).upper()
        if charset != "UTF-8" and not (template and charset == "CHARSET"):
            raise CatalogError("gettext translation header charset must be UTF-8")


def load_catalog(path: Path, *, template: bool) -> _Catalog:
    """Parse the explicit supported singular PO/POT subset or refuse all.

    A current identity is (context-or-None, exact msgid); explicit empty
    context is different from absent context. No obsolete/plural records
    are silently skipped. Comments are opaque except the workflow flag.
    """
    raw = _read_catalog(Path(path))
    if raw.startswith(b"\xef\xbb\xbf"):
        raise CatalogError("gettext catalog must be UTF-8 without a BOM")
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise CatalogError("gettext catalog must be valid UTF-8") from None
    if "\x00" in text:
        raise CatalogError("gettext catalog must not contain NUL characters")
    text = text.replace("\r\n", "\n")
    if "\r" in text:
        raise CatalogError("gettext catalog must use LF or CRLF record endings")

    entries: dict[tuple[str | None, str], _Entry] = {}
    fields: dict[str, list[str]] = {}
    current = None
    flags = set()
    header_present = False
    ordinal = 0

    def finish():
        nonlocal fields, current, flags, header_present, ordinal
        if not fields:
            return
        if tuple(fields) not in (("msgid", "msgstr"), ("msgctxt", "msgid", "msgstr")):
            raise CatalogError("gettext entry is incomplete or has unsupported field order")
        ordinal += 1
        ident = "".join(fields["msgid"])
        context = "".join(fields["msgctxt"]) if "msgctxt" in fields else None
        translation = "".join(fields["msgstr"])
        fuzzy = "fuzzy" in flags
        if ident == "":
            if ordinal != 1 or context is not None:
                raise CatalogError("gettext empty msgid is reserved for the optional first header")
            _header(translation, template)
            header_present = True
        else:
            if len(entries) >= MAX_ENTRIES:
                raise CatalogError("gettext catalog exceeds the 20000 current entry limit")
            key = context, ident
            if key in entries:
                raise CatalogError(f"gettext entry {ordinal} has a duplicate message identity")
            if template and (translation != "" or fuzzy):
                raise CatalogError("gettext template current entries must have empty msgstr and no fuzzy flag")
            entries[key] = _Entry(ordinal, translation, fuzzy)
        fields = {}
        current = None
        flags = set()

    for line_number, raw_line in enumerate(text.split("\n"), 1):
        line = raw_line.strip(" \t")
        if not line:
            if fields:
                finish()
            continue
        if line.startswith("#"):
            if line.startswith("#~"):
                raise CatalogError("gettext obsolete entries are outside the supported subset")
            if fields:
                finish()
            if line.startswith("#,"):
                for flag in line[2:].split(","):
                    flag = flag.strip(" \t")
                    if _FLAG.fullmatch(flag) is None or flag in flags:
                        raise CatalogError("gettext catalog has an unsupported or duplicate entry flag")
                    flags.add(flag)
            elif (line == "#" or line.startswith(("# ", "#\t", "#.", "#:", "#|"))):
                # Ordinary comments and previous-message comments are
                # metadata, not live directives; never report their content.
                pass
            else:
                raise CatalogError("gettext catalog has an unsupported comment marker")
            continue
        if line.startswith('"'):
            if current is None:
                raise CatalogError(f"gettext line {line_number} has an orphan quoted continuation")
            fields[current].append(_literal(line, line_number))
            continue
        if line.startswith(("msgid_plural", "msgstr[")):
            raise CatalogError("gettext plural entries are outside the supported subset")
        match = _DIRECTIVE.fullmatch(line)
        if match is None:
            raise CatalogError(f"gettext line {line_number} has an unsupported directive")
        name, fragment = match.groups()
        if name in ("msgctxt", "msgid") and "msgstr" in fields:
            # GNU entries need not be separated by a blank line. A new
            # message directive following a complete entry begins the
            # next entry without changing the current identity.
            finish()
        expected = (
            name == "msgctxt" and not fields
            or name == "msgid" and tuple(fields) in ((), ("msgctxt",))
            or name == "msgstr" and tuple(fields) in (("msgid",), ("msgctxt", "msgid"))
        )
        if not expected:
            raise CatalogError(f"gettext line {line_number} has a repeated or out-of-order directive")
        fields[name] = [_literal(fragment, line_number)]
        current = name
    finish()
    if flags:
        raise CatalogError("gettext catalog has entry flags without an entry")
    if ordinal == 0:
        raise CatalogError("gettext catalog must contain at least one entry")
    return _Catalog(entries, header_present)


def compare_catalogs(template: _Catalog, translation: _Catalog,
                     placeholders: str = "none", details: bool = False) -> dict:
    """Compare exact current identities with local blank/fuzzy policy."""
    if placeholders not in ("none", "named", "printf"):
        raise ValueError("invalid gettext placeholder mode")
    counts = dict.fromkeys(_FINDINGS, 0)
    coverage = dict.fromkeys(_COVERAGE, 0)
    findings = []
    signature = _named if placeholders == "named" else _printf

    def finding(code, base=None, target=None):
        counts[code] += 1
        if details:
            findings.append({
                "code": code,
                "template_entry": base.ordinal if base else None,
                "translation_entry": target.ordinal if target else None,
            })

    def target_findings(base, target):
        # Blank and fuzzy are separate observed local findings, even when
        # the entry is stale/extra or both conditions hold.
        blank = not target.translation.strip()
        if blank:
            finding("blank_translation", base, target)
        if target.fuzzy:
            finding("fuzzy_translation", base, target)
        return blank

    # Dictionary insertion order is the original logical entry order. No
    # message text or context is ever copied into the result, even details.
    for identity, base in template.entries.items():
        target = translation.entries.get(identity)
        if target is None:
            finding("missing_entry", base)
            continue
        coverage["shared_entries"] += 1
        blank = target_findings(base, target)
        if target.fuzzy:
            coverage["skipped_fuzzy"] += 1
        elif blank:
            coverage["skipped_blank"] += 1
        elif placeholders == "none":
            coverage["not_checked_disabled"] += 1
        else:
            a, b = signature(identity[1]), signature(target.translation)
            if a is None or b is None:
                coverage["skipped_unsupported"] += 1
            else:
                coverage["checked"] += 1
                if a != b:
                    finding("placeholder_mismatch", base, target)
    for identity, target in translation.entries.items():
        if identity not in template.entries:
            finding("extra_entry", target=target)
            target_findings(None, target)
    total = sum(counts.values())
    report = {
        "gettext_schema_version": 1,
        "status": "findings" if total else "clean",
        "placeholder_mode": placeholders,
        "template_entries": len(template.entries),
        "translation_entries": len(translation.entries),
        "context_entries": {
            "template": sum(context is not None for context, _ in template.entries),
            "translation": sum(context is not None for context, _ in translation.entries),
        },
        "header_present": {"template": template.header_present, "translation": translation.header_present},
        "finding_records": total,
        "finding_counts": counts,
        "placeholder_coverage": coverage,
    }
    if details:
        report["findings"] = findings
    return report


class _ArgumentError(ValueError):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, _message):
        raise _ArgumentError()


def _arguments(argv: Sequence[str]):
    p = _Parser(prog="l10n-doctor check-gettext", allow_abbrev=False,
                description="Check an explicit simple singular gettext template and translation.")
    p.add_argument("--template", required=True, action="append", metavar="PATH")
    p.add_argument("--translation", required=True, action="append", metavar="PATH")
    p.add_argument("--placeholders", action="append", choices=("none", "named", "printf"))
    p.add_argument("--output", action="append", choices=("text", "json"))
    p.add_argument("--details", action="count", default=0,
                   help="Include logical entry ordinals and codes, never original text or context.")
    args = p.parse_args(argv)

    def one(values, default=None):
        if values is None:
            return default
        if len(values) != 1 or not values[0]:
            raise _ArgumentError()
        return values[0]

    if args.details > 1:
        raise _ArgumentError()
    return (Path(one(args.template)), Path(one(args.translation)), one(args.placeholders, "none"),
            one(args.output, "text"), bool(args.details))


def _render_text(report: dict) -> str:
    lines = [
        "Toris L10n Doctor gettext: " + report["status"],
        f"Current entries: {report['template_entries']} template | {report['translation_entries']} translation",
        f"Explicit-context entries: {report['context_entries']['template']} template | {report['context_entries']['translation']} translation",
        "Optional headers: template " + ("present" if report["header_present"]["template"] else "absent")
        + " | translation " + ("present" if report["header_present"]["translation"] else "absent"),
        f"Finding records: {report['finding_records']}",
        "- " + ", ".join(f"{k} {v}" for k, v in report["finding_counts"].items()),
        f"Placeholder coverage ({report['placeholder_mode']}), shared current entries:",
        "- " + ", ".join(f"{k} {v}" for k, v in report["placeholder_coverage"].items()),
        "Blank and fuzzy entries are separate local findings, not compiler or runtime verdicts.",
        "No gettext/Godot import, language inference or locale rules checked.",
        "Original msgid, msgctxt, msgstr, comments, metadata, signatures and file paths omitted.",
    ]
    if "findings" in report:
        lines.append("Details (logical entry ordinal; optional first header counts as entry 1):")
        for item in report["findings"]:
            a = item["template_entry"] if item["template_entry"] is not None else "-"
            b = item["translation_entry"] if item["translation_entry"] is not None else "-"
            lines.append(f"- template {a} | translation {b} | {item['code']}")
    else:
        lines.append("Use --details for entry ordinals and codes.")
    return "\n".join(lines)


def _diagnostic(message: str) -> int:
    try:
        print(message, file=sys.stderr)
    except (OSError, ValueError):
        pass
    return 2


def main(argv: Sequence[str]) -> int:
    try:
        template_path, translation_path, placeholders, output, details = _arguments(argv)
    except _ArgumentError:
        return _diagnostic("error: invalid check-gettext arguments; see check-gettext --help")
    except (OSError, ValueError):
        from .cli import _discard_failed_stdout
        _discard_failed_stdout()
        return _diagnostic("error: unable to write report")
    try:
        template = load_catalog(template_path, template=True)
    except CatalogError as exc:
        return _diagnostic("error: template gettext catalog: " + json.dumps(str(exc), ensure_ascii=True))
    try:
        translation = load_catalog(translation_path, template=False)
    except CatalogError as exc:
        return _diagnostic("error: translation gettext catalog: " + json.dumps(str(exc), ensure_ascii=True))
    report = compare_catalogs(template, translation, placeholders, details)
    payload = json.dumps(report, ensure_ascii=True, indent=2) if output == "json" else _render_text(report)
    try:
        print(payload, flush=True)
    except (OSError, ValueError):
        from .cli import _discard_failed_stdout
        _discard_failed_stdout()
        return _diagnostic("error: unable to write report")
    return 1 if report["status"] == "findings" else 0

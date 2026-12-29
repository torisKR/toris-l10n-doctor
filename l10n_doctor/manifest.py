"""Read an explicit local batch manifest and reuse the compact check-many CLI."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import stat
import sys
import unicodedata
from typing import Sequence

from . import batch

MAX_MANIFEST_BYTES = 128 * 1024
MAX_PATH_CHARACTERS = 1024
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_DEVICES = {
    "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
    *(f"{prefix}{number}" for prefix in ("COM", "LPT") for number in "123456789¹²³"),
}


class ManifestError(ValueError):
    """A fixed diagnostic for a refused manifest or its declared paths."""


def _regular(info: os.stat_result) -> bool:
    return stat.S_ISREG(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & _REPARSE_POINT
    )


def _read_manifest(path: Path) -> bytes:
    fd = None
    try:
        info = path.lstat()
        if not _regular(info):
            raise ManifestError("manifest must be a regular file, not a link or reparse point")
        if info.st_size > MAX_MANIFEST_BYTES:
            raise ManifestError("manifest exceeds the 128 KiB input limit")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(path, flags)
        info = os.fstat(fd)
        if not _regular(info):
            raise ManifestError("manifest must be a regular file, not a link or reparse point")
        if info.st_size > MAX_MANIFEST_BYTES:
            raise ManifestError("manifest exceeds the 128 KiB input limit")
        with os.fdopen(fd, "rb") as stream:
            fd = None
            raw = stream.read(MAX_MANIFEST_BYTES + 1)
    except ManifestError:
        raise
    except (OSError, ValueError):
        raise ManifestError("cannot read manifest file") from None
    finally:
        if fd is not None:
            os.close(fd)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ManifestError("manifest exceeds the 128 KiB input limit")
    return raw


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ManifestError("manifest contains a duplicate JSON key")
        result[key] = value
    return result


def _version_number(token):
    # The only numeric member is schema_version: 1. Never convert arbitrary
    # sized integer tokens, even on older Python versions.
    if token == "1":
        return 1
    raise ManifestError("manifest supports only the integer schema version 1")


def _unsupported_number(_token):
    raise ManifestError("manifest contains an unsupported numeric value")


def _decode(raw: bytes) -> dict:
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise ManifestError("manifest must be valid UTF-8") from None
    if text.startswith("\ufeff"):
        raise ManifestError("manifest must be UTF-8 without a BOM")
    try:
        return json.loads(text, object_pairs_hook=_unique_object,
                          parse_int=_version_number, parse_float=_unsupported_number,
                          parse_constant=_unsupported_number)
    except ManifestError:
        raise
    except (ValueError, RecursionError):
        raise ManifestError("manifest must be valid JSON") from None


def _path_parts(value) -> list[str]:
    # Use forward-slash relative names on every OS. In particular, do not
    # silently interpret an absolute path, Windows drive/ADS, backslash,
    # or parent component as a relative catalog path on another platform.
    if type(value) is not str or not 1 <= len(value) <= MAX_PATH_CHARACTERS:
        raise ManifestError("catalog paths must be nonempty relative strings of at most 1024 characters")
    if any(char in '\\:*?"<>|' or unicodedata.category(char) in ("Cc", "Cf", "Cs")
           for char in value):
        raise ManifestError("catalog path contains unsupported characters")
    parts = value.split("/")
    if any(not part or part in (".", "..") or part.endswith((" ", "."))
           or part.split(".", 1)[0].rstrip(" .").upper() in _DEVICES for part in parts):
        raise ManifestError("catalog path must use ordinary relative components")
    return parts


def _explicit_catalog(root: Path, parts: list[str]) -> Path:
    # Check only the one selected pathname. Resolve links for a containment
    # check, not directory discovery. Trusted quiescent tree; this is not a
    # race-proof sandbox against a changing filesystem.
    try:
        path = root.joinpath(*parts).resolve(strict=True)
        path.relative_to(root)
    except (OSError, RuntimeError, ValueError):
        raise ManifestError("catalog path cannot be resolved inside the manifest directory") from None
    return path


def load_manifest(path: Path) -> tuple[str, str, Path, list[tuple[str, Path]]]:
    """Read strict manifest, then resolve its explicit catalogs under its parent."""
    try:
        root = path.parent.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise ManifestError("cannot access manifest directory") from None
    data = _decode(_read_manifest(root / path.name))
    required = {"schema_version", "format", "base", "targets"}
    if type(data) is not dict or not required <= data.keys() <= required | {"placeholders"}:
        raise ManifestError("manifest must contain schema_version, format, base, targets and optional placeholders")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ManifestError("manifest schema_version must be the integer 1")
    format_name = data["format"]
    placeholders = data.get("placeholders", "none")
    if type(format_name) is not str or format_name not in ("json", "android", "apple"):
        # Retain the existing fixed diagnostic for legacy invalid manifests.
        raise ManifestError("manifest format must be json or android")
    if type(placeholders) is not str or placeholders not in ("none", "named", "printf"):
        raise ManifestError("manifest placeholders must be none, named or printf")
    base_parts = _path_parts(data["base"])
    targets = data["targets"]
    if type(targets) is not list or not 1 <= len(targets) <= batch.MAX_TARGETS:
        raise ManifestError("manifest requires 1 to 64 explicit targets")
    raw_targets = []
    parts_by_label = {}
    for row in targets:
        if type(row) is not dict or row.keys() != {"label", "path"}:
            raise ManifestError("each target must contain exactly label and path")
        label = row["label"]
        if type(label) is not str:
            raise ManifestError("target labels must be strings")
        parts = _path_parts(row["path"])
        raw_targets.append([label, row["path"]])
        parts_by_label[label] = parts
    # Reuse all direct batch label restrictions, uniqueness and sort before
    # resolving even the first catalog path. This rejects duplicate labels
    # before parts_by_label is used.
    ordered = batch._targets(raw_targets)
    base = _explicit_catalog(root, base_parts)
    resolved = [(label, _explicit_catalog(root, parts_by_label[label])) for label, _ in ordered]
    return format_name, placeholders, base, resolved


class _ManifestArgumentParser(argparse.ArgumentParser):
    def error(self, _message):
        _parser(include_html=False).print_usage(sys.stderr)
        self.exit(2, "error: invalid check-manifest arguments; see check-manifest --help\n")


def _parser(include_html: bool = False, apple_help: bool = False) -> argparse.ArgumentParser:
    parser = _ManifestArgumentParser(
        prog="l10n-doctor check-manifest", allow_abbrev=False,
        description=("Run a compact batch check from one explicit local JSON manifest; "
                     "format: json, android or apple." if apple_help
                     else "Run a compact batch check from one explicit local JSON manifest."),
    )
    parser.add_argument("manifest", metavar="PATH")
    parser.add_argument("--output", action="append",
                        choices=("text", "json", "html") if include_html else ("text", "json"))
    return parser


def main(argv: Sequence[str]) -> int:
    args = _parser(include_html=batch._html_requested(argv),
                   apple_help=tuple(argv) in (("-h",), ("--help",))).parse_args(argv)
    try:
        if not args.manifest:
            raise ManifestError("manifest path must not be empty")
        if args.output is not None and len(args.output) != 1:
            raise ManifestError("check-manifest output option must not be repeated")
        output = args.output[0] if args.output else "text"
        format_name, placeholders, base, targets = load_manifest(Path(args.manifest))
    except (ManifestError, batch.BatchInputError) as exc:
        return batch._diagnostic(f"error: {exc}")
    except Exception:
        return batch._diagnostic("error: unable to prepare manifest check")
    # Pass known literal argument values to the existing entrypoint, not a
    # shell. Its result schema, ordering, all-or-nothing catalog handling,
    # one base read, rendering and exit statuses are unchanged.
    arguments = ["--format", format_name, "--base", str(base),
                 "--placeholders", placeholders, "--output", output]
    for label, path in targets:
        arguments.extend(("--target", label, str(path)))
    return batch.main(arguments)

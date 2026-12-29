"""Read one explicit, bounded, flat JSON localization catalog."""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat

MAX_INPUT_BYTES = 4 * 1024 * 1024


class CatalogError(ValueError):
    """The supplied catalog cannot be read or is outside the supported format."""


def _read_catalog(path: Path) -> bytes:
    # Check the explicit path before opening: a FIFO (or other non-regular
    # file) must not leave an ordinary invocation waiting for a producer.
    # Symlinks to regular files are accepted. This is not a race-proof path
    # sandbox; use explicit paths in a trusted, stationary directory.
    try:
        info = path.stat()
    except (OSError, ValueError) as exc:
        raise CatalogError("cannot access catalog file") from exc
    if not stat.S_ISREG(info.st_mode):
        raise CatalogError("catalog must be a regular file")
    if info.st_size > MAX_INPUT_BYTES:
        raise CatalogError("catalog exceeds the 4 MiB input limit")

    try:
        with path.open("rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise CatalogError("catalog must be a regular file")
            if info.st_size > MAX_INPUT_BYTES:
                raise CatalogError("catalog exceeds the 4 MiB input limit")
            # Bound the read separately from the size observations.
            data = stream.read(MAX_INPUT_BYTES + 1)
    except OSError as exc:
        raise CatalogError("cannot read catalog file") from exc
    if len(data) > MAX_INPUT_BYTES:
        raise CatalogError("catalog exceeds the 4 MiB input limit")
    return data


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            # Do not echo arbitrary input into terminal diagnostics.
            raise CatalogError("duplicate JSON object key")
        result[key] = value
    return result


def _reject_number(_token: str) -> object:
    # Numeric values cannot be members of a string map. Reject before
    # converting, including excessively long integers and NaN/Infinity.
    raise CatalogError("catalog values must be strings")


def _validate_unicode(value: str) -> None:
    # The decoder accepts escaped lone surrogates in otherwise valid JSON.
    # Reject them for consistent UTF-8 output across systems.
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise CatalogError("catalog contains an unpaired Unicode surrogate") from exc


def load_json_catalog(path: Path) -> dict[str, str]:
    """Return a flat string map, or raise CatalogError for invalid input.

    Files must be UTF-8 (without a BOM), at most 4 MiB, and JSON objects
    with unique nonempty keys and string values. Keys are compared exactly:
    no whitespace trimming, case folding, or Unicode normalization.
    """
    raw = _read_catalog(Path(path))
    try:
        data = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise CatalogError("catalog must be valid UTF-8") from exc
    if data.startswith("\ufeff"):
        raise CatalogError("catalog must be UTF-8 without a BOM")

    try:
        catalog = json.loads(
            data,
            object_pairs_hook=_unique_object,
            parse_int=_reject_number,
            parse_float=_reject_number,
            parse_constant=_reject_number,
        )
    except CatalogError:
        raise
    except json.JSONDecodeError as exc:
        raise CatalogError(
            f"invalid JSON at line {exc.lineno}, column {exc.colno}"
        ) from exc
    except RecursionError as exc:
        raise CatalogError("catalog JSON is too deeply nested") from exc

    if not isinstance(catalog, dict):
        raise CatalogError("catalog must be a JSON object")

    result: dict[str, str] = {}
    for key, value in catalog.items():
        if not key:
            raise CatalogError("catalog keys must not be empty")
        if not isinstance(value, str):
            raise CatalogError("catalog values must be strings")
        _validate_unicode(key)
        _validate_unicode(value)
        result[key] = value
    return result

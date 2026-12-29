"""Deterministic read-only comparison of flat localization catalogs.

Placeholder modes intentionally cover only a narrow grammar. If a value
contains unsupported syntax in the selected mode, do not infer semantics
from a partial token match. Skip the placeholder comparison for that key.
"""

from __future__ import annotations

from collections import Counter
import re


# An identifier has 1–64 ASCII characters. Dots, indexes, format
# specifications, ICU nesting, and any other brace directives are unsupported.
_NAMED = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]{0,63})\}")
# Only string and decimal integer substitutions. Explicit argument positions
# have no leading zero and at most four digits (1–9999).
_PRINTF = re.compile(r"%(?:([1-9][0-9]{0,3})\$)?([sd])")
_MODES = frozenset({"none", "named", "printf"})


def _named(value: str) -> Counter[str] | None:
    tokens: Counter[str] = Counter()
    index = 0
    while index < len(value):
        if value.startswith(("{{", "}}"), index):
            index += 2
            continue
        if value[index] == "{":
            match = _NAMED.match(value, index)
            if match is None:
                return None
            tokens[match.group(0)] += 1
            index = match.end()
        elif value[index] == "}":
            return None
        else:
            index += 1
    return tokens


def _printf(value: str) -> Counter[tuple[int, str]] | None:
    tokens: Counter[tuple[int, str]] = Counter()
    types: dict[int, str] = {}
    addressing: str | None = None
    next_position = 1
    index = 0
    while index < len(value):
        if value[index] != "%":
            index += 1
            continue
        if value.startswith("%%", index):
            index += 2
            continue
        match = _PRINTF.match(value, index)
        if match is None:
            return None
        explicit, kind = match.groups()
        mode = "explicit" if explicit is not None else "implicit"
        if addressing is not None and mode != addressing:
            return None
        addressing = mode
        if explicit is None:
            position = next_position
            if position > 9999:
                return None
            next_position += 1
        else:
            position = int(explicit)
        previous_kind = types.get(position)
        if previous_kind is not None and previous_kind != kind:
            return None
        types[position] = kind
        tokens[position, kind] += 1
        index = match.end()
    return tokens


def _named_labels(tokens: Counter[str]) -> list[str]:
    return [token for token in sorted(tokens) for _ in range(tokens[token])]


def _printf_labels(tokens: Counter[tuple[int, str]]) -> list[str]:
    return [
        f"%{position}${kind}"
        for (position, kind) in sorted(tokens)
        for _ in range(tokens[position, kind])
    ]


def _record_coverage(
    coverage: dict | None, key: str, base_supported: bool, target_supported: bool
) -> None:
    if coverage is None:
        return
    if base_supported and target_supported:
        coverage["checked_keys"].append(key)
    else:
        coverage["skipped_unsupported"].append({
            "key": key,
            "base_unsupported": not base_supported,
            "target_unsupported": not target_supported,
        })


def _placeholder_finding(
    key: str, base: str, target: str, mode: str, coverage: dict | None = None
) -> dict | None:
    if mode == "named":
        named_base = _named(base)
        named_target = _named(target)
        _record_coverage(coverage, key, named_base is not None, named_target is not None)
        if named_base is None or named_target is None or named_base == named_target:
            return None
        base_labels = _named_labels(named_base)
        target_labels = _named_labels(named_target)
    elif mode == "printf":
        printf_base = _printf(base)
        printf_target = _printf(target)
        _record_coverage(coverage, key, printf_base is not None, printf_target is not None)
        if printf_base is None or printf_target is None or printf_base == printf_target:
            return None
        base_labels = _printf_labels(printf_base)
        target_labels = _printf_labels(printf_target)
    else:
        return None
    return {
        "code": "placeholder_mismatch",
        "key": key,
        "detail": "Supported placeholder signatures differ.",
        "base_placeholders": base_labels,
        "target_placeholders": target_labels,
    }


def compare_catalogs(
    base: dict[str, str], target: dict[str, str], placeholders: str = "none"
) -> list[dict]:
    """Compare two already-parsed string maps; never mutate either input.

    A blank target is flagged only if the corresponding source is nonblank.
    Missing, extra, and keys with an empty_translation finding are not
    also checked for placeholders.
    Supported placeholder signatures compare multiplicities, not just sets.
    Printf implicit positions are normalized to 1-based explicit positions;
    explicit reordering is safe if position, type and count stay equal.
    """
    return _compare(base, target, placeholders, None)


def compare_with_placeholder_coverage(
    base: dict[str, str], target: dict[str, str], placeholders: str = "none"
) -> tuple[list[dict], dict]:
    """Return existing findings and an opt-in partition of all shared keys.

    Coverage describes whether the same supported signature comparison took
    place; it is not an additional validation rule or a runtime guarantee.
    A checked key can have an empty signature or a placeholder mismatch.
    """
    coverage = {
        "mode": placeholders,
        "shared_keys": 0,
        "checked_keys": [],
        "skipped_unsupported": [],
        "skipped_empty_translation_keys": [],
        "not_checked_disabled_keys": [],
    }
    findings = _compare(base, target, placeholders, coverage)
    return findings, coverage


def _compare(
    base: dict[str, str], target: dict[str, str], placeholders: str,
    coverage: dict | None,
) -> list[dict]:
    if placeholders not in _MODES:
        raise ValueError("Unknown placeholder mode")

    findings: list[dict] = []
    for key in sorted(base.keys() | target.keys()):
        if key not in target:
            findings.append(
                {
                    "code": "missing_key",
                    "key": key,
                    "detail": "Key is missing from target.",
                }
            )
        elif key not in base:
            findings.append(
                {
                    "code": "extra_key",
                    "key": key,
                    "detail": "Key is absent from base.",
                }
            )
        else:
            if coverage is not None:
                coverage["shared_keys"] += 1
            if base[key].strip() and not target[key].strip():
                findings.append(
                    {
                        "code": "empty_translation",
                        "key": key,
                        "detail": "Target is blank but base is nonblank.",
                    }
                )
                if coverage is not None:
                    coverage["skipped_empty_translation_keys"].append(key)
            elif placeholders != "none":
                finding = _placeholder_finding(
                    key, base[key], target[key], placeholders, coverage
                )
                if finding is not None:
                    findings.append(finding)
            elif coverage is not None:
                coverage["not_checked_disabled_keys"].append(key)
    return findings

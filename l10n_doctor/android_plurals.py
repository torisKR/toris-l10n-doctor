"""Strict, explicit plain-text Android plural groups and local comparison."""

from __future__ import annotations

from pathlib import Path
from xml.parsers import expat

from .android import _NAME, _XML_WHITESPACE
from .parser import CatalogError, _read_catalog
from .policy import _printf


QUANTITIES = ("zero", "one", "two", "few", "many", "other")
MAX_GROUPS = 20_000
MAX_STRINGS = 20_000
_FINDING_CODES = (
    "missing_group", "extra_group", "missing_required_base_quantity",
    "missing_required_target_quantity", "blank_base_item", "blank_target_item",
    "placeholder_mismatch",
)


def load_plural_catalog(path: Path) -> dict[str, dict[str, str]]:
    """Read supported direct plural groups without Android value interpretation.

    UTF-8 XML 1.0 only, no BOM, using the existing bounded regular-file
    reader. Unsupported XML/content refuses the whole file, never a subset.
    """
    return _load_resources(path, mixed=False)[1]


def load_mixed_catalog(path: Path) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """Read simple strings and plural groups from one explicit XML file.

    The shared strict event parser reads one bounded stream. Resource types
    retain separate identifier spaces; no unsupported resource is ignored.
    """
    return _load_resources(path, mixed=True)


def _load_resources(path: Path, mixed: bool) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    catalog_kind = "Android mixed catalog" if mixed else "Android plural catalog"
    raw = _read_catalog(Path(path))
    try:
        raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise CatalogError("catalog must be valid UTF-8") from None
    if raw.startswith(b"\xef\xbb\xbf"):
        raise CatalogError("catalog must be UTF-8 without a BOM")
    if b"\x00" in raw:
        raise CatalogError(f"{catalog_kind} must be UTF-8 XML without NUL bytes")

    result: dict[str, dict[str, str]] = {}
    strings: dict[str, str] = {}
    resource_type = None
    depth = 0
    root_seen = False
    key = quantity = None
    items: dict[str, str] = {}
    chunks: list[str] = []
    parser = expat.ParserCreate(encoding="UTF-8", namespace_separator=" ")
    parser.buffer_text = True

    def xml_declaration(version, encoding, _standalone):
        if version != "1.0" or (encoding is not None and encoding.lower() != "utf-8"):
            raise CatalogError(f"{catalog_kind} must declare XML 1.0 and UTF-8 if declared")

    def reject_declarations(*_args):
        raise CatalogError(f"{catalog_kind} must not contain a DTD or declared entities")

    def reject_namespaces(*_args):
        raise CatalogError(f"{catalog_kind} does not support XML namespaces")

    def reject_misc(*_args):
        raise CatalogError(f"{catalog_kind} does not support processing instructions or CDATA")

    def comment(_text):
        if depth == 2 and resource_type == "string":
            raise CatalogError("Android string must contain only plain character data")
        if depth == 3:
            raise CatalogError("Android plural item must contain only plain character data")

    def start(name, attrs):
        nonlocal depth, key, quantity, items, chunks, root_seen, resource_type
        if depth == 0:
            if root_seen or name != "resources" or attrs:
                raise CatalogError(f"{catalog_kind} must have one <resources> root without attributes")
            root_seen = True
        elif depth == 1:
            if mixed and name == "string" and set(attrs) == {"name"}:
                ident = attrs["name"]
                if _NAME.fullmatch(ident) is None:
                    raise CatalogError("Android string name must be a nonempty ASCII identifier (at most 256 characters)")
                if ident in strings:
                    raise CatalogError("duplicate Android string name")
                if len(strings) >= MAX_STRINGS:
                    raise CatalogError("Android mixed catalog exceeds the 20000 string limit")
                key = ident
                chunks = []
                resource_type = "string"
            else:
                if name != "plurals" or set(attrs) != {"name"}:
                    if mixed:
                        raise CatalogError("Android mixed catalog supports only direct <string name=...> or <plurals name=...> resources")
                    raise CatalogError("Android plural catalog supports only direct <plurals name=...> groups")
                ident = attrs["name"]
                if _NAME.fullmatch(ident) is None:
                    raise CatalogError("Android plural name must be a nonempty ASCII identifier (at most 256 characters)")
                if ident in result:
                    raise CatalogError("duplicate Android plural name")
                if len(result) >= MAX_GROUPS:
                    raise CatalogError("Android plural catalog exceeds the 20000 group limit")
                key = ident
                items = {}
                resource_type = "plurals"
        elif depth == 2:
            if resource_type == "string":
                raise CatalogError("Android string must contain only plain character data, not nested elements")
            if name != "item" or set(attrs) != {"quantity"}:
                raise CatalogError("Android plural group supports only direct <item quantity=...> entries")
            selected = attrs["quantity"]
            if selected not in QUANTITIES:
                raise CatalogError("Android plural item quantity must be zero, one, two, few, many or other")
            if selected in items:
                raise CatalogError("duplicate Android plural quantity in a group")
            quantity = selected
            chunks = []
        else:
            raise CatalogError("Android plural item must contain only plain character data, not nested elements")
        depth += 1

    def character_data(text):
        if depth == 3 or (depth == 2 and resource_type == "string"):
            chunks.append(text)
        elif text.strip(_XML_WHITESPACE):
            if mixed:
                raise CatalogError("Android mixed catalog must not contain text outside a string or plural item")
            raise CatalogError("Android plural catalog must not contain text outside an item")

    def end(_name):
        nonlocal depth, key, quantity, items, chunks, resource_type
        depth -= 1
        if resource_type == "string" and depth == 1:
            value = "".join(chunks)
            if any(ch in value for ch in ("\\", "'", '"')) or value.lstrip().startswith(("@", "?")):
                raise CatalogError("Android string escapes, quotes and resource references are unsupported")
            strings[key] = value
            key = None
            chunks = []
            resource_type = None
        elif depth == 2:
            value = "".join(chunks)
            # Use the same conservative decoded-text restriction as the
            # existing simple-string mode, not AAPT resource semantics.
            if any(ch in value for ch in ("\\", "'", '"')) or value.lstrip().startswith(("@", "?")):
                raise CatalogError("Android plural item escapes, quotes and resource references are unsupported")
            items[quantity] = value
            quantity = None
            chunks = []
        elif depth == 1:
            if not items:
                raise CatalogError("Android plural group must contain at least one item")
            result[key] = items
            key = None
            items = {}
            resource_type = None

    parser.XmlDeclHandler = xml_declaration
    parser.StartDoctypeDeclHandler = reject_declarations
    parser.EntityDeclHandler = reject_declarations
    parser.UnparsedEntityDeclHandler = reject_declarations
    parser.ExternalEntityRefHandler = reject_declarations
    parser.SkippedEntityHandler = reject_declarations
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.StartNamespaceDeclHandler = reject_namespaces
    parser.ProcessingInstructionHandler = reject_misc
    parser.StartCdataSectionHandler = reject_misc
    parser.CommentHandler = comment
    parser.StartElementHandler = start
    parser.CharacterDataHandler = character_data
    parser.EndElementHandler = end
    try:
        parser.Parse(raw, True)
    except expat.ExpatError as exc:
        kind = "mixed" if mixed else "plural"
        raise CatalogError(f"invalid Android {kind} XML at line {exc.lineno}, column {exc.offset}") from None
    if not root_seen or depth:
        raise CatalogError(f"{catalog_kind} must have a complete <resources> root")
    return strings, result


def _check_required(values) -> tuple[str, ...]:
    # This is a local policy, not a language/ICU rule table. Always require
    # the explicit fallback item in each present group.
    chosen = set(values) | {"other"}
    if not chosen <= set(QUANTITIES):
        raise ValueError("unsupported required quantity")
    return tuple(q for q in QUANTITIES if q in chosen)


def compare_plurals(base: dict[str, dict[str, str]], target: dict[str, dict[str, str]],
                    base_required=(), target_required=(), placeholders: str = "none",
                    details: bool = False) -> dict:
    """Compare explicit group IDs, side-specific policy, and optional signatures.

    Categories do not have to match across languages; no locale inference
    or quantity selection/fallback simulation. Only equal group+quantity
    identities with two nonblank values can reach placeholder comparison.
    """
    if placeholders not in ("none", "printf"):
        raise ValueError("unsupported plural placeholder mode")
    required = {"base": _check_required(base_required), "target": _check_required(target_required)}
    counts = dict.fromkeys(_FINDING_CODES, 0)
    coverage = dict.fromkeys(("shared_items", "checked", "skipped_unsupported",
                              "skipped_blank", "not_checked_disabled"), 0)
    quantities = {side: dict.fromkeys(QUANTITIES, 0) for side in ("base", "target")}
    recorded = []

    def finding(code, group, quantity=None):
        counts[code] += 1
        # Count-only by default: avoid retaining or exposing resource IDs
        # unnecessarily, and never include the source values/signatures.
        if details:
            recorded.append({"code": code, "group": group, "quantity": quantity})

    for group in sorted(base.keys() | target.keys()):
        if group not in target:
            finding("missing_group", group)
        elif group not in base:
            finding("extra_group", group)
        for side, catalog in (("base", base), ("target", target)):
            if group not in catalog:
                # An absent group is a single missing/extra group finding,
                # not six fabricated missing category findings.
                continue
            local = catalog[group]
            for quantity in QUANTITIES:
                if quantity in local:
                    quantities[side][quantity] += 1
                    if not local[quantity].strip():
                        finding(f"blank_{side}_item", group, quantity)
                elif quantity in required[side]:
                    finding(f"missing_required_{side}_quantity", group, quantity)

        if group not in base or group not in target:
            continue
        for quantity in QUANTITIES:
            if quantity not in base[group] or quantity not in target[group]:
                continue
            coverage["shared_items"] += 1
            old, new = base[group][quantity], target[group][quantity]
            if not old.strip() or not new.strip():
                coverage["skipped_blank"] += 1
            elif placeholders == "none":
                coverage["not_checked_disabled"] += 1
            else:
                # Reuse the established narrow grammar (exact position,
                # type, and multiplicity) without creating signature labels.
                old_signature, new_signature = _printf(old), _printf(new)
                if old_signature is None or new_signature is None:
                    coverage["skipped_unsupported"] += 1
                else:
                    coverage["checked"] += 1
                    if old_signature != new_signature:
                        finding("placeholder_mismatch", group, quantity)

    total = sum(counts.values())
    item_counts = {side: sum(values.values()) for side, values in quantities.items()}
    report = {
        "plural_schema_version": 1,
        "status": "findings" if total else "clean",
        "required_quantities": {side: list(values) for side, values in required.items()},
        "placeholder_mode": placeholders,
        "base_groups": len(base),
        "target_groups": len(target),
        "shared_groups": len(base.keys() & target.keys()),
        "base_items": item_counts["base"],
        "target_items": item_counts["target"],
        "base_only_items": item_counts["base"] - coverage["shared_items"],
        "target_only_items": item_counts["target"] - coverage["shared_items"],
        "quantity_counts": quantities,
        "finding_records": total,
        "finding_counts": counts,
        "placeholder_coverage": coverage,
    }
    if details:
        report["findings"] = recorded
    return report

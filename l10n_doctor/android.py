"""Read a deliberately small, plain-text Android strings.xml subset."""

from __future__ import annotations

from pathlib import Path
import re
from xml.parsers import expat

from .parser import CatalogError, _read_catalog


# Conservative resource identifiers, compared exactly. This is a supported
# subset, not a complete validator for every name accepted by AAPT.
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,255}\Z", re.ASCII)
_XML_WHITESPACE = " \t\r\n"


def load_android_catalog(path: Path) -> dict[str, str]:
    """Read simple direct <string name="..."> elements from <resources>.

    UTF-8 XML 1.0, no BOM, at most 4 MiB, regular files and the same trusted
    stationary path scope as JSON. Do not interpret Android resource
    references, escaping/quote regions, styled spans or other resource types.
    The comparison receives XML-decoded text; it is not an AAPT compiler.
    """
    raw = _read_catalog(Path(path))
    try:
        raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise CatalogError("catalog must be valid UTF-8") from exc
    if raw.startswith(b"\xef\xbb\xbf"):
        raise CatalogError("catalog must be UTF-8 without a BOM")
    # XML 1.0 never permits a literal NUL. Even an ASCII-only UTF-16 or
    # UTF-32 document without a BOM can pass UTF-8 decoding because NUL is
    # a valid Unicode code point. Refuse these bytes before Expat can infer
    # a different byte encoding from the XML prefix.
    if b"\x00" in raw:
        raise CatalogError("Android catalog must be UTF-8 XML without NUL bytes")

    result: dict[str, str] = {}
    depth = 0
    key = None
    chunks: list[str] = []
    root_seen = False
    # Event callbacks reject every unsupported structure rather than build an
    # arbitrary element tree or collect only the nodes we happen to support.
    parser = expat.ParserCreate(encoding="UTF-8", namespace_separator=" ")
    parser.buffer_text = True

    def xml_declaration(version, encoding, _standalone):
        if version != "1.0" or (encoding is not None and encoding.lower() != "utf-8"):
            raise CatalogError("Android catalog must declare XML 1.0 and UTF-8 if declared")

    def reject_declarations(*_args):
        # Stop at the beginning of the DOCTYPE, before any declared entity
        # may expand. Neither external nor internal DTDs are supported.
        raise CatalogError("Android catalog must not contain a DTD or declared entities")

    def reject_namespaces(*_args):
        raise CatalogError("Android catalog does not support XML namespaces")

    def reject_misc(*_args):
        raise CatalogError("Android catalog does not support processing instructions or CDATA")

    def comment(_text):
        if depth == 2:
            raise CatalogError("Android string must contain only plain character data")

    def start(name, attrs):
        nonlocal depth, key, chunks, root_seen
        if depth == 0:
            if root_seen or name != "resources" or attrs:
                raise CatalogError("Android catalog must have a single <resources> root without attributes")
            root_seen = True
        elif depth == 1:
            if name != "string" or set(attrs) != {"name"}:
                raise CatalogError("Android catalog supports only direct <string name=...> children without other attributes")
            ident = attrs["name"]
            if _NAME.fullmatch(ident) is None:
                raise CatalogError("Android string name must be a nonempty ASCII identifier (at most 256 characters)")
            if ident in result:
                raise CatalogError("duplicate Android string name")
            key = ident
            chunks = []
        else:
            raise CatalogError("Android string must contain only plain character data, not nested elements")
        depth += 1

    def character_data(text):
        if depth == 2:
            chunks.append(text)
        elif text.strip(_XML_WHITESPACE):
            raise CatalogError("Android catalog must not contain text outside a string")

    def end(_name):
        nonlocal depth, key, chunks
        depth -= 1
        if depth != 1:
            return
        value = "".join(chunks)
        # Backslash escapes, quote regions, and aliases can change the value
        # as seen by Android. Refuse those cases instead of pretending that
        # the XML-decoded text is the compiled Android string.
        if any(ch in value for ch in ("\\", "'", '"')) or value.lstrip().startswith(("@", "?")):
            raise CatalogError("Android string escapes, quotes and resource references are unsupported")
        result[key] = value
        key = None
        chunks = []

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
        # Do not echo the file's text, names or parser context in diagnostics.
        raise CatalogError(f"invalid Android XML at line {exc.lineno}, column {exc.offset}") from exc
    if not root_seen or depth != 0:
        raise CatalogError("Android catalog must have a complete <resources> root")
    return result

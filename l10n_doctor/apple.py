"""Read a bounded, explicitly selected subset of Apple plain-text .strings."""

from pathlib import Path
import re

from .parser import CatalogError, _read_catalog

_SPACE = " \t\r\n"
_ESCAPES = {'"': '"', "\\": "\\", "n": "\n", "r": "\r", "t": "\t"}
_HEX = re.compile(r"[0-9A-Fa-f]{4}")
# Raw quotes, escapes, and raw control/line separators end an ordinary run
# inside a quoted token. Matching runs avoids building one list item per
# ordinary character in a large value.
_SPECIAL = re.compile(r'["\\\x00-\x1f\x7f-\x9f\u2028\u2029]')
_BAD_SOURCE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


class _StringsReader:
    def __init__(self, text: str):
        self.text = text
        self.pos = 0

    def _trivia(self) -> None:
        # Only ASCII whitespace and non-nesting C-style block comments.
        # Comments may occur between any two tokens, never inside them.
        while self.pos < len(self.text):
            if self.text[self.pos] in _SPACE:
                self.pos += 1
            elif self.text.startswith("/*", self.pos):
                end = self.text.find("*/", self.pos + 2)
                if end < 0:
                    raise CatalogError("unterminated Apple strings block comment")
                self.pos = end + 2
            else:
                return

    def _expect(self, token: str, message: str) -> None:
        self._trivia()
        if not self.text.startswith(token, self.pos):
            raise CatalogError(message)
        self.pos += 1

    def _hex_unit(self) -> int:
        match = _HEX.match(self.text, self.pos)
        if match is None:
            raise CatalogError("Apple strings Unicode escape requires four hexadecimal digits")
        self.pos += 4
        return int(match.group(), 16)

    def _unicode_escape(self) -> str:
        unit = self._hex_unit()
        # The uppercase U escape describes a UTF-16 code unit. Adjacent
        # escaped high/low pairs are converted to one Unicode scalar.
        if 0xD800 <= unit <= 0xDBFF:
            if not self.text.startswith("\\U", self.pos):
                raise CatalogError("Apple strings contains an unpaired Unicode surrogate")
            self.pos += 2
            low = self._hex_unit()
            if not 0xDC00 <= low <= 0xDFFF:
                raise CatalogError("Apple strings contains an unpaired Unicode surrogate")
            unit = 0x10000 + ((unit - 0xD800) << 10) + (low - 0xDC00)
        elif 0xDC00 <= unit <= 0xDFFF:
            raise CatalogError("Apple strings contains an unpaired Unicode surrogate")
        char = chr(unit)
        if _BAD_SOURCE.fullmatch(char):
            raise CatalogError("Apple strings contains an unsupported control character")
        return char

    def _quoted(self) -> str:
        self._expect('"', "Apple strings requires double-quoted keys and values")
        parts = []
        while True:
            match = _SPECIAL.search(self.text, self.pos)
            if match is None:
                raise CatalogError("unterminated Apple strings quoted token")
            parts.append(self.text[self.pos:match.start()])
            self.pos = match.end()
            char = match.group()
            if char == '"':
                return "".join(parts)
            if char != "\\":
                raise CatalogError("Apple strings contains an unescaped control or line separator")
            if self.pos >= len(self.text):
                raise CatalogError("unterminated Apple strings escape")
            escaped = self.text[self.pos]
            self.pos += 1
            if escaped == "U":
                parts.append(self._unicode_escape())
            elif escaped in _ESCAPES:
                parts.append(_ESCAPES[escaped])
            else:
                raise CatalogError("unsupported Apple strings escape")

    def read(self) -> dict[str, str]:
        catalog: dict[str, str] = {}
        self._trivia()
        while self.pos < len(self.text):
            key = self._quoted()
            if not key:
                raise CatalogError("catalog keys must not be empty")
            if key in catalog:
                raise CatalogError("duplicate Apple strings key")
            self._expect("=", "Apple strings requires an equals sign after the key")
            value = self._quoted()
            self._expect(";", "Apple strings requires a semicolon after the value")
            catalog[key] = value
            self._trivia()
        return catalog


def load_apple_catalog(path: Path) -> dict[str, str]:
    """Read UTF-8 quoted key/value pairs, not a general property-list parser.

    BOM-free, bounded to 4 MiB, with nonempty unique decoded keys. Read
    the explicit regular file with the shared trusted-local-path reader.
    No guessing encodings, following includes or normalizing keys.
    """
    raw = _read_catalog(Path(path))
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise CatalogError("catalog must be valid UTF-8") from None
    if text.startswith("\ufeff"):
        raise CatalogError("catalog must be UTF-8 without a BOM")
    if _BAD_SOURCE.search(text):
        raise CatalogError("Apple strings contains an unsupported control character")
    return _StringsReader(text).read()

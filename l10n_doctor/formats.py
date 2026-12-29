"""Explicit format selection with unchanged legacy parser diagnostics."""

from typing import Sequence

def apple_requested(argv: Sequence[str], *, allow_abbrev: bool = False) -> bool:
    """Detect the explicit new option, not an arbitrary Apple-named path."""
    for index, arg in enumerate(argv):
        if arg == "--":
            break
        option, separator, attached = arg.partition("=")
        is_format = option == "--format"
        if allow_abbrev:
            is_format = is_format or (
                option.startswith("--") and len(option) > 2
                and "--format".startswith(option)
            )
        if is_format and (
            (separator and attached == "apple")
            or (not separator and index + 1 < len(argv) and argv[index + 1] == "apple")
        ):
            return True
    return False


# Keep legacy format-choice diagnostics byte-exact. The new choice is
# visible for standalone help and for an explicitly selected Apple format;
# normal old invocations (including invalid arguments) retain their parser.
def format_choices(argv: Sequence[str], *, allow_abbrev: bool = False) -> tuple[str, ...]:
    help_tokens = (("-h",), ("--help",))
    if allow_abbrev:
        help_tokens += (("--h",), ("--he",), ("--hel",))
    if tuple(argv) in help_tokens or apple_requested(argv, allow_abbrev=allow_abbrev):
        return ("json", "android", "apple")
    return ("json", "android")

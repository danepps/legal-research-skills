"""Distinguish likely Word list markers from unreadable private-use PDF text."""

import re

_PRIVATE = re.compile(r"[\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]")
# Poppler can extract Word's Symbol-font bullet as U+F0B7. Only exempt it
# before a separated list item, never in prose or on a line by itself.
_BULLET = re.compile(r"^[ \t]*\uf0b7[ \t]+(?=\S)", re.M)


def damaged_symbols(text: str) -> bool:
    """Check a page before joining its lines or normalizing whitespace."""
    private = len(_PRIVATE.findall(text))
    if not private:
        return False
    # Even one other glyph may encode a material sign (e.g. Symbol's ≤).
    # Retain the density guard for pages dominated by short symbol lines.
    return private != len(_BULLET.findall(text)) or private * 20 > len(re.findall(r"\S", text))

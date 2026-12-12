#!/usr/bin/env python3
"""Markdown as a reader sees it, for the cite-check scripts (seventh review, 2026-12-12).

One function for every reader of a Markdown draft, so extraction and the findings comparison
cannot read the same text two ways. The seventh review italicised `supra` ('Arbor, *supra* note
2'): the extractor matched the raw characters, found no cross-reference, and the comparison then
called the unchanged complaint resolved. `render_inline` removes inline markup the way Pandoc
renders it (tested against `pandoc -f markdown-smart -t html` in test_md_render.py):

  * emphasis, strong and strikeout marks (`*`, `_` at a word edge, `~~`) are dropped; an
    underscore inside a word ('snake_case') and an asterisk standing alone between spaces stay;
  * a code span shows its contents, untouched by any other rule;
  * a link or an image shows its words (the address, which may hold balanced parentheses, is
    not seen); a reference link `[words][ref]` shows its words; an autolink `<https://...>`
    shows the address;
  * an HTML tag or comment shows nothing; a character entity shows its character;
  * a backslash escape shows the character escaped.

`render_document` does the same for a whole draft and also drops reference definitions and
footnote markers (`[^1]`, and the `[^1]:` label of a definition, whose text stays).

Every pattern is bounded and each runs once over the text. Stdlib only.
"""
import html
import re

_ESC = re.compile(r"\\([!-/:-@\[-`{-~])")
_CODE = re.compile(r"(`{1,8})(?!`)(.{1,2000}?)(?<!`)\1(?!`)", re.S)
_COMMENT = re.compile(r"<!--.{0,4000}?-->", re.S)
# a link destination: an optional <...>, else characters other than space and parentheses, or one
# level of balanced parentheses ('https://court.example/A_(B)'); then an optional title
_DEST = (r"\(\s*(?:<[^<>\n]{0,2000}>|(?:[^()\s<>]|\([^()\s<>]{0,500}\)){0,2000})"
         r"(?:\s+(?:\"[^\"\n]{0,300}\"|'[^'\n]{0,300}'|\([^()\n]{0,300}\)))?\s*\)")
_IMAGE = re.compile(r"!\[([^\[\]\n]{0,500})\]" + _DEST)
_LINK = re.compile(r"\[(?!\^)([^\[\]\n]{0,500})\]" + _DEST)
_REFLINK = re.compile(r"\[(?!\^)([^\[\]\n]{1,500})\]\[[^\[\]\n]{0,200}\]")
_AUTOLINK = re.compile(r"<((?:https?|ftp|mailto):[^<>\s]{1,2000})>", re.I)
_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9-]{0,20}(?:\s[^<>\n]{0,500})?/?>")
_STRIKE = re.compile(r"~~")
# an asterisk run is emphasis unless it stands alone between spaces (or at an edge next to a space)
_STAR = re.compile(r"\*+")
# an underscore run at a word edge (not between two letters or digits) is emphasis
_UNDER = re.compile(r"(?<![^\W_])_+|_+(?![^\W_])")
_REFDEF = re.compile(r"^[ ]{0,3}\[(?!\^)[^\]\n]{1,200}\]:[ \t]*\S[^\n]{0,1000}$", re.M)
_FN_LABEL = re.compile(r"^([ ]{0,3})\[\^[^\]\s]{1,50}\]:", re.M)
_FN_MARK = re.compile(r"\[\^[^\]\s]{1,50}\]")

_PUA = 0xE000          # escaped characters are parked here (ASCII punctuation only)
_SLOT = "\uE200%d\uE201"
_SLOT_RE = re.compile("\uE200(\\d{1,7})\uE201")


def _star(m, s):
    a, b = m.start(), m.end()
    left = s[a - 1] if a > 0 else " "
    right = s[b] if b < len(s) else " "
    return m.group(0) if left.isspace() and right.isspace() else ""


def render_inline(text):
    """`text` with inline Markdown markup removed as Pandoc renders it (see the module docstring)."""
    s = str(text or "")
    s = _ESC.sub(lambda m: chr(_PUA + ord(m.group(1))), s)
    codes = []

    def park(m):
        codes.append(m.group(2).strip(" ") if m.group(2).strip(" ") else m.group(2))
        return _SLOT % (len(codes) - 1)
    s = _CODE.sub(park, s)
    s = _COMMENT.sub("", s)
    s = _IMAGE.sub(lambda m: m.group(1), s)
    s = _LINK.sub(lambda m: m.group(1), s)
    s = _REFLINK.sub(lambda m: m.group(1), s)
    s = _AUTOLINK.sub(lambda m: _SLOT % (codes.append(m.group(1)) or len(codes) - 1), s)
    s = _TAG.sub("", s)
    s = _STRIKE.sub("", s)
    s = _STAR.sub(lambda m: _star(m, s), s)
    s = _UNDER.sub("", s)
    s = html.unescape(s)
    s = _SLOT_RE.sub(lambda m: codes[int(m.group(1))], s)
    return "".join(chr(ord(ch) - _PUA) if _PUA <= ord(ch) < _PUA + 128 else ch for ch in s)


def render_document(text):
    """A whole Markdown draft as rendered: reference definitions and footnote markers dropped (a
    definition's text stays), then `render_inline`."""
    s = _COMMENT.sub("", str(text or ""))
    s = _REFDEF.sub(" ", s)
    s = _FN_LABEL.sub(lambda m: m.group(1), s)
    s = _FN_MARK.sub(" ", s)
    return render_inline(s)

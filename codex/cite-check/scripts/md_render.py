#!/usr/bin/env python3
"""Markdown as a reader sees it, for the cite-check scripts (seventh review, 2026-12-12).

One function for every reader of a Markdown draft, so extraction and the findings comparison
cannot read the same text two ways. The seventh review italicised `supra` ('Arbor, *supra* note
2'): the extractor matched the raw characters, found no cross-reference, and the comparison then
called the unchanged complaint resolved. `render_inline` removes inline markup the way Pandoc
renders it (tested against `pandoc -f markdown-smart -t html` in test_md_render.py):

  * emphasis, strong and strikeout marks (`*`, `_` at a word edge, `~~`) are dropped; an
    underscore inside a word ('snake_case') and standalone blanks such as a missing reporter page stay;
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
# Pair parentheses once, so nested destinations and many unclosed links stay linear.
_LABEL = re.compile(r"!?\[(?!\^)([^\[\]\n]{0,500})\]\(")
_DESTINATION = re.compile(r"""\s*(?:<[^<>\n]+>|[^\s<>]*)(?:\s+(?:"[^"\n]*"|'[^'\n]*'|\([^()\n]*\)))?\s*""")

def _show_links(text):
    pairs, stack = {}, []
    for i, char in enumerate(text):
        if char == "(":
            stack.append(i)
        elif char == ")" and stack:
            pairs[stack.pop()] = i
    chunks, start = [], 0
    for label in _LABEL.finditer(text):
        if label.start() < start:
            continue
        stop = pairs.get(label.end() - 1)
        if stop is not None and stop - label.end() <= 4096 and _DESTINATION.fullmatch(text, label.end(), stop):
            chunks.extend((text[start:label.start()], label[1]))
            start = stop + 1
    return "".join(chunks) + text[start:]

_REFLINK = re.compile(r"\[(?!\^)([^\[\]\n]{1,500})\]\[[^\[\]\n]{0,200}\]")
_AUTOLINK = re.compile(r"<((?:https?|ftp|mailto):[^<>\s]{1,2000})>", re.I)
_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9-]{0,20}(?:\s[^<>\n]{0,500})?/?>")
_STRIKE = re.compile(r"~~")
# an asterisk run is emphasis unless it stands alone between spaces (or at an edge next to a space)
_STAR = re.compile(r"\*+")
# an underscore run at a word edge (not between two letters or digits) is emphasis
_UNDER = re.compile(r"_+")


def _underscore(m, text):
    left = text[m.start() - 1] if m.start() else " "
    right = text[m.end()] if m.end() < len(text) else " "
    # Keep snake_case and punctuation-delimited blanks such as '601 U.S. ___,'.
    if (left.isalnum() and right.isalnum()) or (left.isspace() and (right.isspace() or right in ",.;:)]")):
        return m.group()
    return ""


_REFDEF = re.compile(r"^[ ]{0,3}\[(?!\^)[^\]\n]{1,200}\]:[ \t]*\S[^\n]{0,1000}$", re.M)
_FN_LABEL = re.compile(r"^([ ]{0,3})\[\^[^\]\s]{1,50}\]:", re.M)
_FN_MARK = re.compile(r"\[\^[^\]\s]{1,50}\]")

def _star(m, s):
    a, b = m.start(), m.end()
    left = s[a - 1] if a > 0 else " "
    right = s[b] if b < len(s) else " "
    return m.group(0) if left.isspace() and right.isspace() else ""


def render_inline(text):
    """`text` with inline Markdown markup removed as Pandoc renders it (see the module docstring)."""
    s = str(text or "")
    # Choose delimiters absent from the actual input, including decoded entities.
    marker = "\ue200"
    decoded = html.unescape(s)
    if marker in s or marker in decoded:
        used = set(re.findall(r"\ue200(\d*)\ue201", s + decoded))
        suffix = 0
        while str(suffix) in used:
            suffix += 1
        marker += str(suffix) + "\ue201"
    slots = []
    def park(value):
        slots.append(value)
        return f"{marker}{len(slots) - 1}{marker}"
    s = _CODE.sub(lambda m: park(m[2].strip(" ") or m[2]), s)
    s = _ESC.sub(lambda m: park(m[1]), s)
    s = _COMMENT.sub("", s)
    s = _show_links(s)
    s = _REFLINK.sub(lambda m: m.group(1), s)
    s = _AUTOLINK.sub(lambda m: park(m[1]), s)
    s = _TAG.sub("", s)
    s = _STRIKE.sub("", s)
    s = _STAR.sub(lambda m: _star(m, s), s)
    s = _UNDER.sub(lambda m: _underscore(m, s), s)
    s = html.unescape(s)
    return re.sub(marker + r"(\d+)" + marker, lambda m: slots[int(m[1])] if len(m[1]) < 10 and int(m[1]) < len(slots) else m[0], s)


def render_document(text):
    """A whole Markdown draft as rendered: reference definitions and footnote markers dropped (a
    definition's text stays), then `render_inline`."""
    s = _COMMENT.sub("", str(text or ""))
    s = _REFDEF.sub(" ", s)
    s = _FN_LABEL.sub(lambda m: m.group(1), s)
    s = _FN_MARK.sub(" ", s)
    return render_inline(s)

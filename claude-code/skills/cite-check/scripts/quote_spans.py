"""Quotation and marker spans in extracted paragraph text (end exclusive)."""
import re

from supra import sentence_spans

FN_MARKER = re.compile(r"\[\[FN:([^\]]+)\]\]")
# A typographic apostrophe in a contraction or possessive cannot open a quote.
_SINGLE = re.compile(r"""(?<![^\s(\[“"])‘(.+?)’(?=[\s.,;:!?)\]”"\[]|$)""")


def quotation_spans(text):
    """Yield outer quotations, preserving quotation marks nested inside them."""
    stack = []
    spans = []
    for index, ch in enumerate(text):
        if ch not in '“”"':
            continue
        opens = ch == '“' or (ch == '"' and (
            not stack or (index > 0 and text[index - 1].isspace()
                          and index + 1 < len(text) and text[index + 1].isalnum())))
        if opens:
            if not stack:
                start = index
            stack.append(ch)
        elif stack and ((ch == '”' and stack[-1] == '“') or (ch == '"' and stack[-1] == '"')):
            stack.pop()
            if not stack:
                spans.append((start, index + 1))
    spans.extend(m.span() for m in _SINGLE.finditer(text))
    previous_end = 0
    for start, end in sorted(spans):
        if start >= previous_end:
            yield start, end, text[start + 1:end - 1]
            previous_end = end


def block_text(paragraph):
    """A block may have a trailing marker outside its enclosing quotation marks."""
    text = FN_MARKER.sub("", paragraph).strip()
    if len(text) >= 2 and text[0] + text[-1] in ('“”', '""', '‘’'):
        return text[1:-1].strip()
    return text


def sentence_span(para, start, end):
    """Include every sentence overlapped by this quotation."""
    hit = [(s, e) for s, e in sentence_spans(para) if s < end and e > start]
    if not hit:
        return max(0, start - 240), min(len(para), end + 120)
    return hit[0][0], hit[-1][1]


def pair_markers(para, sentence, start, end, *, block=False, numbers=None):
    """Keep marker positions and select a candidate, never a verified source.

    Only a terminal inside marker can support the whole quotation. Prefer a
    following marker in the sentence. A marker borrowed from another sentence
    or competing possibilities require review before the source can be used.
    """
    left, right = sentence
    markers = []
    before, inside, after = [], [], []
    for match in FN_MARKER.finditer(para):
        key = match.group(1)
        label = numbers.get(key, key) if numbers is not None else key
        if isinstance(label, str) and label.isdecimal():
            label = int(label)
        if match.start() < start:
            group, position = before, "before"
        elif match.start() >= end:
            group, position = after, "after"
        else:
            group, position = inside, "inside"
        group.append(match)
        markers.append(dict(note=label, position=position, start=match.start(), end=match.end()))
    following = [m for m in after if m.start() < right]
    preceding = [m for m in before if m.start() >= left]
    primary = basis = None
    if following:
        primary, basis = following[0], "sentence-after"
    elif inside and not para[inside[-1].end():end].strip(' \t.,;:!?”’")'):
        primary = inside[-1]
        basis = "block-last-marker" if block else "quote-end"
    elif preceding:
        primary, basis = preceding[-1], "sentence-before"
    elif after:
        primary, basis = after[0], "paragraph-after"
    elif before:
        primary, basis = before[-1], "paragraph-before"
    review = (basis in ("paragraph-after", "paragraph-before", "quote-end")
              or len(following or preceding) > 1 or bool(inside and not primary))
    return (primary.group(1) if primary else None), {
        "quote_span": [start, end],
        "footnote_markers": markers,
        "footnote_basis": basis,
        "attribution_review_required": review,
    }

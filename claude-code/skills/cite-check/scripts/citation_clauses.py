"""Citation boundaries and introductory signals in a single extracted note.

Offsets are half-open Python character offsets into the unmodified note text.
Use the rendered text for parsing and the original slice for evidence.
"""
import re

from md_render import render_inline
from supra import SIGNAL_PREFIX, read_supras


# Include the introductory signal in the exact slice. In 'Compare X, with Y'
# the second slice begins with 'with', but its signal is 'compare with'.
_SIGNAL = (r"see,?\s+e\.g\.,?|see\s+also\s+generally|see\s+also|see\s+generally|"
           r"but\s+see|but\s+cf\.|cf\.|see|compare\s+with|compare|accord|contra|e\.g\.,?")
SIGNAL_RE = re.compile(r"^(" + _SIGNAL + r"|with)(?=[\s,])", re.I)
_INNER_SIGNAL = re.compile(r"\b(" + _SIGNAL + r")(?=[\s,])", re.I)
_AFTER_SIGNAL = re.compile(
    r"(?<!\bcf)(?<!\bCf)(?<!\be\.g)\.\s+(?=[*_\[]*(?:See|Cf\.|But\s+(?:see|cf\.)|"
    r"Compare|Accord|Contra|E\.g\.,|Id\.|Ibid\.)[\s,*_\]])")
_AFTER_CITE = re.compile(r"(?<=[)\d])\.\s+(?=[*_\[]*[A-Z])")
_WITH = re.compile(r"(?<!\S)[*_]*with[*_]*(?=\s)", re.I)
_ENTITY = re.compile(r"&(?:[A-Za-z]+|#\d+|#[xX][0-9a-fA-F]+);")


def _top_level(text):
    """Positions outside parentheses, nested double quotations and link labels."""
    depth, brackets, quotes = 0, 0, []
    for i, ch in enumerate(text):
        if not depth and not brackets and not quotes:
            yield i
        if ch == '“':
            quotes.append(ch)
        elif ch == '”' and quotes:
            quotes.pop()
        elif ch == '"':
            if quotes and quotes[-1] == '"':
                quotes.pop()
            else:
                quotes.append(ch)
        elif not quotes:
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth = max(0, depth - 1)
            elif ch == '[':
                brackets += 1
            elif ch == ']':
                brackets = max(0, brackets - 1)


def outside(text, index):
    return index in _top_level(text)


def signal_of(clause):
    text = render_inline(clause).strip()
    match = SIGNAL_RE.match(text)
    if not match:
        match = next((m for m in _INNER_SIGNAL.finditer(text)
                      if outside(text, m.start()) and not re.search(r"\d", text[:m.start()])), None)
    if not match:
        return ""
    signal = re.sub(r"\s+", " ", match.group(1).lower()).rstrip(",")
    if signal == "with":
        return "compare with"
    if signal == "see also generally":
        return "see generally"
    return "see, e.g." if signal.replace(",", "") == "see e.g." else signal


def _boundaries(text):
    """A separator within a quotation or explanatory parenthetical stays put."""
    stops = {m.start() for pat in (_AFTER_SIGNAL, _AFTER_CITE) for m in pat.finditer(text)}
    entities = {m.end() - 1 for m in _ENTITY.finditer(text)}
    start = re.match(r"\s*\.?\s*", text).end()
    for i in _top_level(text):
        if i in stops or (text[i] == ";" and i not in entities):
            yield start, i + 1 if i in stops else i
            start = i + 1
    yield start, len(text)


def _compare_spans(clause):
    if signal_of(clause) == "compare":
        for match in _WITH.finditer(clause):
            left = clause[:match.start()].rstrip(" ,")
            if left and outside(clause, match.start()):
                yield 0, len(left)
                yield match.start(), len(clause)
                return
    yield 0, len(clause)


def clause_spans(text, markdown=True):
    """Yield original text and offsets, displayed text and normalized signal."""
    text = text or ""
    for start, end in _boundaries(text):
        clause = text[start:end].strip()
        if not clause:
            continue
        offset = text.index(clause, start, end)
        for a, b in _compare_spans(clause):
            raw = clause[a:b]
            shown = render_inline(raw) if markdown else raw
            yield {"start": offset + a, "end": offset + b, "text": raw,
                   "rendered": shown, "signal": signal_of(raw)}


def split_clauses(text):
    return [span["text"] for span in clause_spans(text)]


def outer_supras(text):
    """Read the displayed clause, ignoring references in quoted/parenthetical matter."""
    return [r for r in read_supras(text) if r["read"] != "other" and outside(text, r["start"])]


_NOTE_POINTER = re.compile(
    r"^\s*" + SIGNAL_PREFIX + r"(?:infra|supra)\s+(?:text\s+accompanying\s+)?", re.I)
_INTERNAL = re.compile(
    r"^\s*" + SIGNAL_PREFIX + r"(?:infra|supra)\s+(?:_+|\(|§|sections?\b|parts?\b|text\b|"
    r"introduction\b|conclusion\b|appendix\b)", re.I)


def internal_notes(text):
    """Standalone navigation to the draft's notes. A named or pinned cite is external."""
    prefix = _NOTE_POINTER.match(text)
    if not prefix:
        return []
    # Parse both directions with the same note-list grammar. The entire
    # remainder must be a pointer, even if the reader found a valid number.
    pointer = "supra " + text[prefix.end():]
    ref = read_supras(pointer)[0]
    if ref["notes"] and re.fullmatch(r"\s*(?:and\s+accompanying\s+text)?\.?\s*",
                                     pointer[ref["end"]:], re.I):
        return ref["notes"]
    return []


def internal_reference(text):
    return bool(_INTERNAL.match(text) or internal_notes(text))


def supra_pin(text, refs, tail):
    """A bare comma and page after singular 'note N' is a pinpoint."""
    if len(refs) == 1 and len(refs[0]["notes"]) == 1:
        match = re.match(r"\s*,\s*(?:at\s+)?" + tail, text[refs[0]["end"]:])
        if match:
            return " ".join(match[1].split())
    return ""

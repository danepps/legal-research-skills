"""Source text views, page mapping and review evidence for both quote checkers."""
from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from difflib import SequenceMatcher
from typing import Any, NamedTuple


FOLD: dict[str, str] = {}
for character in "‘’‚‛′‵“”„‟″‶'\"":
    FOLD[character] = "'"
for character in "‐‑‒–—―−":
    FOLD[character] = "-"
FOLD[" "] = " "
LIGATURES = {
    "…": "...",
    "ﬀ": "ff",
    "ﬁ": "fi",
    "ﬂ": "fl",
    "ﬃ": "ffi",
    "ﬄ": "ffl",
    "ﬅ": "st",
    "ﬆ": "st",
}
PAGE_MARKER = re.compile(r"<<pg\.\s*(\d+)>>")
# Star pagination: a bare *516, or the bracketed [*516] of Lexis-style text. A
# bracketed marker is a page marker wherever it appears and is always treated as
# whitespace, parallel-reporter forms ([**12], [***3]) included. A bare *N counts
# only when the file holds a plausible page sequence.
STAR_MARKER = re.compile(r"\[\*(\d{1,4})\]|(?<!\*)\*(?!\*)(\d{1,4})(?!\d)")
BRACKET_STAR = re.compile(r"\[\*{1,3}\d{1,4}\]")
SOFT_HYPHEN = "\u00ad"


def joining_dash(raw: str, index: int) -> bool:
    """A hyphen or an en dash between adjacent letters, as in Sarbanes–Oxley."""
    if not 0 <= index < len(raw):
        return False
    if raw[index] in "-‐‑":
        return True
    return (raw[index] == "–" and 0 < index < len(raw) - 1
            and raw[index - 1].isalpha() and raw[index + 1].isalpha())


def page_spans(raw: str, marker_follows: bool = False) -> tuple[list[tuple[int, int, int | None]], str]:
    explicit = [
        (match.start(), match.end(), int(match.group(1)))
        for match in PAGE_MARKER.finditer(raw)
    ]
    if explicit:
        return explicit, "explicit_page_marker_footer" if marker_follows else "explicit_page_marker"
    form_feeds = [(match.start(), match.end(), None) for match in re.finditer("\f", raw)]
    if form_feeds:
        return form_feeds, "form_feed"
    stars = [
        (match.start(), match.end(), int(match.group(1) or match.group(2)))
        for match in STAR_MARKER.finditer(raw)
    ]
    numbers = [row[2] for row in stars]
    if len(stars) >= 3 and all(
        isinstance(left, int)
        and isinstance(right, int)
        and 0 < right - left <= 5
        for left, right in zip(numbers, numbers[1:])
    ):
        return stars, "star_marker_sequence_footer" if marker_follows else "star_marker_sequence"
    return [], "none"


def normalize(
    raw: str,
    *,
    fold: bool,
    spans: list[tuple[int, int, int | None]] | None = None,
    dehyphenate_line_breaks: bool = False,
    strip_format: bool = False,
) -> tuple[str, list[int], list[tuple[int, int | None]]]:
    """Return normalized text, normalized-to-raw offsets, and page boundaries."""
    output: list[str] = []
    offsets: list[int] = []
    boundaries: list[tuple[int, int | None]] = []
    pending_space = False
    page_rows = spans or []
    page_index = 0
    parallel_stars = bool(page_rows and raw[page_rows[0][0]:].startswith(("*", "[*")))

    def emit(character: str, source_index: int) -> None:
        nonlocal pending_space
        if pending_space and output:
            output.append(" ")
            offsets.append(source_index)
        pending_space = False
        output.append(character)
        offsets.append(source_index)

    index = 0
    while index < len(raw):
        if page_index < len(page_rows) and index == page_rows[page_index][0]:
            boundaries.append(
                (len(output) + (1 if pending_space and output else 0), page_rows[page_index][2])
            )
            index = page_rows[page_index][1]
            page_index += 1
            pending_space = True
            continue
        if parallel_stars:
            parallel = re.match(r"\*{2,3}\d{1,4}(?!\d)", raw[index:]) if raw.startswith("**", index) else None
            if parallel:
                index += parallel.end()
                pending_space = True
                continue
        character = raw[index]
        if character.isspace():
            pending_space = True
            index += 1
            continue
        if character == "[":
            # "[*516]" is a reporter's page marker, never text. Left in, its
            # brackets blocked every quotation that crossed a page.
            bracketed = BRACKET_STAR.match(raw, index)
            if bracketed:
                pending_space = True
                index = bracketed.end()
                continue
        if fold or strip_format:
            # Compose combining sequences without losing raw-file offsets.
            cursor = index + 1
            while cursor < len(raw) and unicodedata.combining(raw[cursor]):
                cursor += 1
            if cursor > index + 1:
                for composed in unicodedata.normalize("NFC", raw[index:cursor]):
                    emit(composed, index)
                index = cursor
                continue
            if unicodedata.category(character) == "Cf":
                if character == SOFT_HYPHEN and output and output[-1].isalpha() and not pending_space:
                    # A soft line break can straddle one or more page markers.
                    cursor, next_page = index + 1, page_index
                    while cursor < len(raw):
                        if next_page < len(page_rows) and cursor == page_rows[next_page][0]:
                            cursor = page_rows[next_page][1]
                            next_page += 1
                        elif raw[cursor].isspace() or unicodedata.category(raw[cursor]) == "Cf":
                            cursor += 1
                        elif raw[cursor] == "[" and (star := BRACKET_STAR.match(raw, cursor)):
                            cursor = star.end()
                        else:
                            break
                    if cursor < len(raw) and raw[cursor].isalpha():
                        boundaries.extend((len(output), p) for _, _, p in page_rows[page_index:next_page])
                        page_index, index = next_page, cursor
                        continue
                index += 1
                continue
        if fold:
            if character in "‒–—―−" and not joining_dash(raw, index):
                pending_space = True
                index += 1
                continue
            character = FOLD.get(character, character)
            if character in LIGATURES:
                for folded_character in LIGATURES[character]:
                    emit(folded_character, index)
                index += 1
                continue
            if ord(character) > 127:
                decomposed = unicodedata.normalize("NFKC", character)
                if decomposed != character and decomposed.isascii():
                    for folded_character in decomposed:
                        emit(folded_character, index)
                    index += 1
                    continue
            if character == "-":
                previous_is_letter = bool(output) and output[-1].isalpha() and not pending_space
                dash_count = 1
                cursor = index + 1
                while cursor < len(raw) and FOLD.get(raw[cursor], raw[cursor]) == "-":
                    dash_count += 1
                    cursor += 1
                whitespace_start = cursor
                crossed_line = False
                next_page = page_index
                while cursor < len(raw):
                    if next_page < len(page_rows) and cursor == page_rows[next_page][0]:
                        cursor = page_rows[next_page][1]
                        next_page += 1
                        crossed_line = True
                    elif raw[cursor].isspace():
                        crossed_line = crossed_line or raw[cursor] in "\n\r\f\v"
                        cursor += 1
                    elif raw[cursor] == "[" and BRACKET_STAR.match(raw, cursor):
                        # A bracketed page marker in the gap of a word broken at a line end.
                        cursor = BRACKET_STAR.match(raw, cursor).end()  # type: ignore[union-attr]
                        crossed_line = True
                    else:
                        break
                had_whitespace = cursor > whitespace_start
                if (
                    previous_is_letter
                    and cursor < len(raw)
                    and raw[cursor].isalpha()
                    and dash_count == 1
                    and (not had_whitespace or crossed_line)
                ):
                    # An inline hyphen can change meaning (re-signed/resigned).
                    # Preserve it. Only a separate line-break view may remove
                    # a hyphen whose following whitespace crosses a line.
                    if not (crossed_line and dehyphenate_line_breaks):
                        emit("-", index)
                    boundaries.extend((len(output), p) for _, _, p in page_rows[page_index:next_page])
                    page_index, index = next_page, cursor
                    continue
                pending_space = True
                index = whitespace_start
                continue
        emit(character, index)
        index += 1
    return "".join(output), offsets, boundaries


def printed_page(
    boundaries: list[tuple[int, int | None]],
    marker: str,
    first_page: int | None,
    position: int,
) -> int | None:
    if not boundaries:
        return None
    if marker.endswith("_footer"):
        return next((page for offset, page in boundaries if offset > position), None)
    boundary_index = bisect_right(boundaries, position, key=lambda row: row[0]) - 1
    if boundary_index < 0:
        explicit = boundaries[0][1]
        if explicit is not None:
            return explicit - 1
        return first_page
    explicit = boundaries[boundary_index][1]
    if explicit is not None:
        return explicit
    if marker != "form_feed" or first_page is None:
        return None
    first_boundary_starts_after_text = boundaries[0][0] > 0
    return first_page + boundary_index + (1 if first_boundary_starts_after_text else 0)


class PagePin(NamedTuple):
    ranges: tuple[tuple[int, int], ...]
    has_note: bool

    def overlaps(self, start: int, end: int) -> bool:
        return any(start <= hi and end >= lo for lo, hi in self.ranges)


def parse_pincite(value: object) -> PagePin | None:
    """Read every page component or decline the whole pin. Never fill gaps in a list."""
    if value in (None, ""):
        return None
    text = re.sub(r"^at\s+", "", str(value).strip(), flags=re.I)
    note = re.search(r"(?:&\s*)?nn?\.\s*\d+(?:\s*[-–]\s*\d+)?$", text, re.I)
    if note:
        text = text[:note.start()]
    ranges = []
    for part in re.split(r"[,&]", text):
        match = re.fullmatch(r"\*?(\d{1,9})(?:\s*[-–]\s*\*?(\d{1,9}))?", part.strip())
        if not match:
            return None
        first, last = match.groups()
        start = int(first)
        if last and len(last) < len(first):
            last = first[:-len(last)] + last  # 516–17
        end = int(last) if last else start
        if end < start:
            return None
        ranges.append((start, end))
    # A quotation can span consecutive listed pages. Merge only touching ranges.
    merged = []
    for lo, hi in sorted(ranges):
        if merged and lo <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return PagePin(tuple(merged), note is not None)


# An inline hyphen can be a real change of meaning, especially after a
# prefix ("re-signed" vs "resigned"). Never use these joins as verification.
HYPHEN_PREFIXES = frozenset(
    "re pre co non un de anti pro sub inter intra multi post semi self ex quasi over "
    "under counter cross bi tri mid mis dis trans super ultra pseudo neo vice "
    "extra pan uni".split())

_INLINE = re.compile(r"(?<![A-Za-z])([A-Za-z]+)-(?=[A-Za-z])")


def _join_candidates(text):
    """Keep a sparse map of the removed hyphens in joined-text coordinates."""
    removed = []

    def join(match):
        if match[1].lower() in HYPHEN_PREFIXES:
            return match[0]
        removed.append(match.end() - 1 - len(removed))
        return match[1]

    return _INLINE.sub(join, text), removed


def record_inline_candidate(result, raw, view, quote, edges):
    """Add review evidence to a failed check. Leave status and pin unverified."""
    text, offsets, _ = view
    if not quote or ("-" not in text and "-" not in quote):
        return
    needle, draft_joins = _join_candidates(quote)
    joined, removed = _join_candidates(text)
    if not draft_joins and not removed:
        return
    start = joined.find(needle)
    while start >= 0:
        last = start + len(needle) - 1
        left = start + bisect_right(removed, start)
        right = last + bisect_right(removed, last) + 1
        if (draft_joins or right - left > len(needle)) and edges(left, right) != "inside":
            a, b = offsets[left], offsets[right - 1] + 1
            while b < len(raw) and unicodedata.combining(raw[b]):
                b += 1
            result.update(
                inline_hyphen_candidate={"start": a, "end": b, "excerpt": raw[a:b]},
                requires_judgment=True,
                pincite_ok=None,
                pinJudgment="not_judged",
                reason="Possible inline hyphenation. Inspect the original before accepting this passage.",
            )
            result["warnings"].append("inline_hyphen_candidate")
            return
        start = joined.find(needle, start + 1)


# Preserve hyphens when comparing words. A change like "re-signed" to
# "resigned" must be visible as a changed word in the closest passage.
PUNCTUATION = re.compile(r"[^0-9A-Za-z-]+")


def word_diff(quote: str, source_window: str) -> dict[str, Any]:
    draft_words = quote.split()
    source_words = source_window.split()
    draft_keys = [PUNCTUATION.sub("", word).casefold() for word in draft_words]
    source_keys = [PUNCTUATION.sub("", word).casefold() for word in source_words]
    matcher = SequenceMatcher(None, draft_keys, source_keys, autojunk=False)
    result: dict[str, Any] = {}
    for operation, i1, i2, j1, j2 in matcher.get_opcodes():
        if operation == "equal":
            cosmetic = [
                f"{left} ~ {right}"
                for left, right in zip(draft_words[i1:i2], source_words[j1:j2])
                if left != right
            ]
            if cosmetic:
                result.setdefault("cosmetic", []).extend(cosmetic)
        elif operation == "delete":
            result.setdefault("draft_only", []).extend(draft_words[i1:i2])
        elif operation == "insert":
            if j1 != 0 and j2 != len(source_words):
                result.setdefault("source_only", []).extend(source_words[j1:j2])
        else:
            result.setdefault("changed", []).append(
                {
                    "draft": " ".join(draft_words[i1:i2]),
                    "source": " ".join(source_words[j1:j2]),
                }
            )
    return result


def next_occurrence(source: str, needle: str, cursor: int = 0, edge: Any = None) -> int:
    """Return the next occurrence on source-token boundaries, or -1."""
    while True:
        found = source.find(needle, cursor)
        if found < 0 or edge is None or edge(found, found + len(needle)) != "inside":
            return found
        cursor = found + 1


def occurrence_count(source: str, needle: str, edge: Any = None) -> int:
    count = 0
    cursor = 0
    while count < 5:
        found = next_occurrence(source, needle, cursor, edge)
        if found < 0:
            break
        count += 1
        cursor = found + max(1, len(needle))
    return count


def matching_offset(
    source: str,
    needle: str,
    boundaries: list[tuple[int, int | None]],
    marker: str,
    first_page: int | None,
    pincite: object,
    edge: Any = None,
) -> int:
    """Prefer an actual occurrence on the cited page when text is repeated.

    With edge, an occurrence that begins or ends inside a source token is not
    an occurrence at all."""
    first = next_occurrence(source, needle, 0, edge)
    pin = parse_pincite(pincite)
    if first < 0 or pin is None or not boundaries:
        return first
    position = first
    while position >= 0:
        page = printed_page(boundaries, marker, first_page, position)
        end_page = printed_page(boundaries, marker, first_page, position + len(needle) - 1)
        if page is not None and end_page is not None and pin.overlaps(page, end_page):
            return position
        position = next_occurrence(source, needle, position + max(1, len(needle)), edge)
    return first

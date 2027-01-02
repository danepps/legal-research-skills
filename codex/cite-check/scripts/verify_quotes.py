#!/usr/bin/env python3
"""Match draft quotations against a retrieved source-text file.

The script answers a narrow, deterministic question: whether the supplied
quotation occurs in this particular file. It does not establish source
identity, proposition support, honest framing, or authoritative pagination.

Statuses:
  verbatim    exact modulo whitespace
  normalized  exact after typographic folding
  altered     matches after honoring marked ellipses/brackets; review required
  not_found   no match in this file; a closest-passage hint may be included

Every status requires whole source tokens. A quotation that begins or ends
inside a source word or number is not_found, with partial_token_match showing
the source wording ("eligible" does not occur in "ineligible"; "$400," does not
occur in "$400,000").

Use --json with rows containing prepared_unit_id, unit_id, source_id, quote,
and optional pincite. Use --output to write validator-ready JSONL evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

# python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
_here = os.path.dirname(os.path.realpath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)


from quote_matching import (BRACKET_STAR, SOFT_HYPHEN, joining_dash, normalize, page_spans,
                            parse_pincite, printed_page, record_inline_candidate, word_diff,
                            matching_offset, next_occurrence, occurrence_count)

ELLIPSIS = re.compile(r"\.[ ]?\.[ ]?\.(?:[ ]?\.)?")
BRACKET = re.compile(r"\[([^\][]{0,80})\]")
MAX_CHAIN_RESTARTS = 50
BRACKET_SLACK = 20  # a bracket may stand for up to len(inner) + this many source characters
MAX_ELLIPSIS_GAP = 600


# Token boundaries. A match must begin and end on a source-token boundary. A cut
# is inside a token when it falls: between two letters, two digits, or a digit
# and a following letter (combining marks count as letters); beside an
# apostrophe with a letter on each side; at a thousands comma (a comma followed
# by exactly three digits) or a decimal point inside a number; or beside a
# single hyphen joining two word halves, closed up ("non-binding") or broken
# across a line or page ("in-\neligible"), a soft hyphen at a line end
# included. Spaces alone after a hyphen ("pre- and
# post-trial") and dash punctuation remain boundaries. Two shapes that flattened
# footnote calls produce are accepted with a warning instead: a word followed
# directly by digits, and a number, a period, then one to three digits before a
# new sentence.
APOSTROPHES = frozenset("'\u2019\u02bc")
SENTENCE_OPENERS = frozenset("'\"\u2018\u201c([")
EdgeCheck = Any


def character_class(character: str) -> str:
    """Return L for a letter or combining mark, D for a digit, otherwise empty.

    The empty string that character_at returns beyond either end of the text
    is not a token character."""
    if not character:
        return ""
    category = unicodedata.category(character)[0]
    if category in "LM":
        return "L"
    return "D" if category == "N" else ""


def character_at(text: str, index: int) -> str:
    return text[index] if 0 <= index < len(text) else ""


def separator_joins_number(text: str, index: int) -> bool:
    """Decide whether a comma or period between digits belongs to one number."""
    cursor = index + 1
    while cursor < len(text) and character_class(text[cursor]) == "D":
        cursor += 1
    digits = cursor - (index + 1)
    if text[index] == ",":
        return digits == 3
    if digits > 3:
        return True
    if cursor >= len(text):
        return False
    if text[cursor] != " ":
        return True
    following = character_at(text, cursor + 1)
    if following in SENTENCE_OPENERS:
        following = character_at(text, cursor + 2)
    return not following.isupper()


def is_format_character(character: str) -> bool:
    return unicodedata.category(character) == "Cf"


def classify_cut(text: str, index: int, *, at_end: bool) -> str | None:
    """Classify the cut before text[index]: inside, digits (accepted), or None.

    Format characters (a soft hyphen, a zero-width space) are never printed, so
    the neighbors are the nearest characters on each side that are."""

    def before(position: int) -> tuple[str, int]:
        position -= 1
        while position >= 0 and is_format_character(text[position]):
            position -= 1
        return character_at(text, position), position

    def after(position: int) -> tuple[str, int]:
        while position < len(text) and is_format_character(text[position]):
            position += 1
        return character_at(text, position), position

    previous, previous_index = before(index)
    current, current_index = after(index)
    if not previous or not current:
        return None
    left = character_class(previous)
    right = character_class(current)
    if left and right:
        return "digits" if at_end and left == "L" and right == "D" else "inside"
    if current in APOSTROPHES and left == "L" and character_class(after(current_index + 1)[0]) == "L":
        return "inside"
    if previous in APOSTROPHES and right == "L" and character_class(before(previous_index)[0]) == "L":
        return "inside"
    if current in ",." and left == "D" and character_class(after(current_index + 1)[0]) == "D":
        if separator_joins_number(text, current_index):
            return "inside"
        return "digits" if at_end else None
    if previous in ",." and right == "D" and character_class(before(previous_index)[0]) == "D":
        if separator_joins_number(text, previous_index):
            return "inside"
        return "digits" if at_end else None
    return None


def span_jumps(
    spans: list[tuple[int, int, int | None]],
    raw: str = "",
) -> tuple[dict[int, int], dict[int, int]]:
    """Map page-marker ends to starts and starts to ends for raw-text scans.

    Covers the page spans and every bracketed star marker in raw."""
    pairs = [(start, end) for start, end, _ in spans]
    pairs += [(match.start(), match.end()) for match in BRACKET_STAR.finditer(raw)]
    return ({end: start for start, end in pairs}, {start: end for start, end in pairs})


def letter_precedes(raw: str, index: int) -> bool:
    """Report whether the printed character before raw[index] is a letter."""
    while index > 0 and is_format_character(raw[index - 1]):
        index -= 1
    return character_class(character_at(raw, index - 1)) == "L"


def gap_after(raw: str, cursor: int, forward: dict[int, int]) -> tuple[int, bool, bool]:
    """Skip whitespace, page markers and format characters from raw[cursor].

    Return the next printed character's index, whether whitespace was seen,
    and whether a line or page break was seen."""
    whitespace = line_break = False
    while cursor < len(raw):
        character = raw[cursor]
        if cursor in forward:
            cursor = forward[cursor]
            whitespace = line_break = True
        elif character.isspace():
            whitespace = True
            line_break = line_break or character not in " \t\u00a0"
            cursor += 1
        elif is_format_character(character):
            cursor += 1
        else:
            break
    return cursor, whitespace, line_break


def is_joining_hyphen(raw: str, index: int, forward: dict[int, int]) -> bool:
    """Report whether raw[index] is one hyphen joining two word halves: a
    letter directly before it, and a letter directly after it or after a line
    or page break."""
    if not joining_dash(raw, index) or not letter_precedes(raw, index):
        return False
    cursor, whitespace, line_break = gap_after(raw, index + 1, forward)
    return character_class(character_at(raw, cursor)) == "L" and (not whitespace or line_break)


def hyphen_joins_before(
    raw: str, index: int, backward: dict[int, int], forward: dict[int, int] | None = None
) -> bool:
    """Report whether raw[index] begins the second half of a hyphenated word,
    or is the joining hyphen itself (a quotation that starts "-binding")."""
    if forward is not None and is_joining_hyphen(raw, index, forward):
        return True
    if character_class(character_at(raw, index)) != "L":
        return False
    cursor = index
    whitespace = line_break = False
    while cursor > 0:
        character = raw[cursor - 1]
        if cursor in backward:
            cursor = backward[cursor]
            whitespace = line_break = True
        elif character.isspace():
            whitespace = True
            line_break = line_break or character not in " \t\u00a0"
            cursor -= 1
        elif is_format_character(character) and character != SOFT_HYPHEN:
            cursor -= 1
        else:
            break
    if cursor < 1:
        return False
    if raw[cursor - 1] == SOFT_HYPHEN:
        if not whitespace:  # mid-line: the cut classifier sees the adjacent letters
            return False
    elif not joining_dash(raw, cursor - 1) or (whitespace and not line_break):
        return False
    cursor -= 1
    while cursor > 0 and is_format_character(raw[cursor - 1]):
        cursor -= 1
    return character_class(character_at(raw, cursor - 1)) == "L"


def hyphen_joins_after(raw: str, index: int, forward: dict[int, int]) -> bool:
    """Report whether raw[index - 1] ends the first half of a hyphenated word,
    or is the joining hyphen itself (a quotation that ends "non-")."""
    if is_joining_hyphen(raw, index - 1, forward):
        return True
    if character_class(character_at(raw, index - 1)) != "L":
        return False
    cursor = index
    soft = False
    while cursor < len(raw) and is_format_character(raw[cursor]):
        soft = soft or raw[cursor] == SOFT_HYPHEN
        cursor += 1
    if joining_dash(raw, cursor):
        cursor += 1
        soft = False
    elif not soft:
        return False
    whitespace = line_break = False
    while cursor < len(raw):
        character = raw[cursor]
        if cursor in forward:
            cursor = forward[cursor]
            whitespace = line_break = True
        elif character.isspace():
            whitespace = True
            line_break = line_break or character not in " \t\u00a0"
            cursor += 1
        elif is_format_character(character):
            cursor += 1
        else:
            break
    if soft:  # a soft hyphen joins only across whitespace
        return character_class(character_at(raw, cursor)) == "L" and whitespace
    return character_class(character_at(raw, cursor)) == "L" and (not whitespace or line_break)


def match_edges(
    text: str,
    offsets: list[int],
    raw: str,
    start: int,
    end: int,
    jumps: tuple[dict[int, int], dict[int, int]] = ({}, {}),
    check_start: bool = True,
    check_end: bool = True,
) -> str | None:
    """Return inside when text[start:end] cuts a source token, digits when the
    match is accepted but digits follow it directly, otherwise None. Hyphen
    tests read the raw file because normalized views alter hyphens."""
    if end <= start:
        return None
    verdict = None
    if check_start and (
        classify_cut(text, start, at_end=False) == "inside"
        or hyphen_joins_before(raw, offsets[start], jumps[0], jumps[1])
    ):
        return "inside"
    if check_end:
        verdict = classify_cut(text, end, at_end=True)
        if verdict == "inside" or hyphen_joins_after(raw, offsets[end - 1] + 1, jumps[1]):
            return "inside"
    return verdict


def token_context(text: str, offsets: list[int], raw: str, start: int, end: int) -> str:
    """Return the raw source around text[start:end], widened to whole words."""
    while start > 0 and text[start - 1] != " ":
        start -= 1
    while end < len(text) and text[end] != " ":
        end += 1
    return raw[offsets[start] : offsets[end - 1] + 1][:280]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def marked_segments(quote: str) -> list[str]:
    return [segment.strip() for segment in ELLIPSIS.split(quote) if segment.strip()]


def segment_pattern(segment: str) -> re.Pattern[str]:
    pieces: list[str] = []
    cursor = 0
    for number, match in enumerate(BRACKET.finditer(segment)):
        pieces.append(re.escape(segment[cursor : match.start()]))
        inner = match.group(1).strip()
        if inner.casefold() == "sic":
            wildcard = r"\s?"
        elif len(inner) <= 2:
            wildcard = r".{0,4}"
        else:
            wildcard = r".{0,%d}?" % (len(inner) + BRACKET_SLACK)
        pieces.append(f"(?P<b{number}>{wildcard})")
        cursor = match.end()
    pieces.append(re.escape(segment[cursor:]))
    return re.compile("".join(pieces))


def bracket_edges(segment: str) -> tuple[bool, bool, int | None]:
    """Report which segment edges a bracketed alteration occupies, and the
    longest source text the segment's pattern can match.

    A bracket replaces source text of unknown length, so that edge has no
    boundary test. The length is None for a segment without a bracket, which
    can match in only one way from a given start."""
    brackets = list(BRACKET.finditer(segment))
    if not brackets:
        return (False, False, None)
    return (
        brackets[0].start() == 0,
        brackets[-1].end() == len(segment),
        len(segment) + BRACKET_SLACK * len(brackets),
    )


def search_segment(
    pattern: re.Pattern[str],
    source: str,
    position: int,
    edge: EdgeCheck = None,
    free: tuple[bool, bool, int | None] = (False, False, None),
) -> re.Match[str] | None:
    """Find the first match whose unbracketed edges are source-token boundaries.

    A bracket wildcard can match more than one stretch of source from the same
    start. For "The [official] may" against "The old mayor may issue", the lazy
    wildcard first takes "old" and the segment ends inside "mayor"; taking
    "old mayor" ends it on the word "may". When a match ends inside a token,
    every other ending from that start is therefore tried before moving on."""
    while True:
        found = pattern.search(source, position)
        if found is None or edge is None or found.end() == found.start():
            return found
        check_start, check_end = not free[0], not free[1]
        if edge(found.start(), found.end(), check_start, check_end) != "inside":
            return found
        longest = free[2]
        if longest and edge(found.start(), found.end(), check_start, False) != "inside":
            for end in range(found.start() + 1, min(len(source), found.start() + longest) + 1):
                if end == found.end():
                    continue
                alternative = pattern.fullmatch(source, found.start(), end)
                if alternative and edge(alternative.start(), alternative.end(), check_start, check_end) != "inside":
                    return alternative
        position = found.start() + 1


def match_marked(
    source: str,
    patterns: list[re.Pattern[str]],
    edge: EdgeCheck = None,
    free: list[tuple[bool, bool, int | None]] | None = None,
) -> tuple[int, int, list[int], list[re.Match[str]]] | None:
    free = free or [(False, False, None)] * len(patterns)
    anchor = 0
    for _ in range(MAX_CHAIN_RESTARTS):
        first = search_segment(patterns[0], source, anchor, edge, free[0])
        if first is None:
            return None
        cursor = first.end()
        gaps: list[int] = []
        final = first
        matches = [first]
        for pattern, pattern_free in zip(patterns[1:], free[1:]):
            following = search_segment(pattern, source, cursor, edge, pattern_free)
            if following is None:
                break
            gaps.append(following.start() - cursor)
            cursor = following.end()
            final = following
            matches.append(following)
        else:
            return first.start(), final.end(), gaps, matches
        anchor = first.start() + 1
    return None


def closest_passage(
    source: str, offsets: list[int], raw: str, probe: str
) -> tuple[float, str, str]:
    if not source or not probe:
        return 0.0, "", ""
    length = len(probe)
    step = max(10, length // 4)
    matcher = SequenceMatcher(autojunk=False)
    matcher.set_seq2(probe)
    best_ratio = 0.0
    best_index = 0
    stop = max(1, len(source) - length + 1)
    for index in range(0, stop, step):
        matcher.set_seq1(source[index : index + length])
        if matcher.real_quick_ratio() <= best_ratio:
            continue
        ratio = matcher.ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_index = index
    lower = max(0, best_index - step)
    upper = min(max(0, len(source) - length), best_index + step)
    for index in range(lower, upper + 1, max(1, step // 8)):
        matcher.set_seq1(source[index : index + length])
        ratio = matcher.ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_index = index
    if best_ratio < 0.5:
        return best_ratio, "", ""
    start = max(0, best_index - 60)
    end = min(len(source), best_index + length + 60)
    while start > 0 and source[start - 1] != " ":
        start -= 1
    while end < len(source) and source[end] != " ":
        end += 1
    raw_start = offsets[start]
    raw_end = offsets[end - 1] + 1
    return best_ratio, raw[raw_start:raw_end].strip(), source[start:end]


def pin_evidence(result: dict[str, Any]) -> dict[str, str]:
    """Only judge a located quotation on usable printed pages."""
    pin = parse_pincite(result.get("pincite"))
    start = result.get("page")
    end = result.get("page_end", start)
    if (pin and start is not None and end is not None and not result.get("requires_judgment")
            and result.get("status") in {"verbatim", "normalized", "altered"}):
        if (result.get("pincite_ok") is True and not pin.has_note
                and any(lo <= start <= end <= hi for lo, hi in pin.ranges)):
            return {"pinJudgment": "confirmed"}
        if result.get("pincite_ok") is False:
            return {"pinJudgment": "elsewhere", "pinFoundAt": str(start) if start == end else f"{start}-{end}"}
    return {"pinJudgment": "not_judged"}


def check_quote(
    raw: str,
    views: dict[bool | str, tuple[str, list[int], list[tuple[int, int | None]]]],
    marker: str,
    first_page: int | None,
    item: dict[str, Any],
) -> dict[str, Any]:
    quote = str(item.get("quote", ""))
    result: dict[str, Any] = {"quote": quote, "warnings": [], "pinJudgment": "not_judged"}
    plain_quote = normalize(quote, fold=False)[0]
    folded_quote = normalize(quote, fold=True)[0]
    status: str | None = None
    span: tuple[int, int] | None = None
    selected_view: bool | str = False
    if "page_jumps" not in views:
        views["page_jumps"] = span_jumps(page_spans(raw)[0], raw)  # type: ignore[assignment]
    jumps = views["page_jumps"]

    def edges_in(view_key: bool | str) -> EdgeCheck:
        text, offsets = views[view_key][0], views[view_key][1]
        return lambda start, end, check_start=True, check_end=True: match_edges(
            text, offsets, raw, start, end, jumps, check_start, check_end  # type: ignore[arg-type]
        )

    # (view, offset, length) of the first rejected hit inside a longer token.
    partial: tuple[bool | str, int, int] | None = None

    plain_source = views[False][0]
    if plain_quote:
        found = matching_offset(
            plain_source, plain_quote, views[False][2], marker, first_page,
            item.get("pincite"), edges_in(False),
        )
        if found >= 0:
            status = "verbatim"
            span = (found, found + len(plain_quote))
            result["occurrences"] = occurrence_count(plain_source, plain_quote, edges_in(False))
        elif plain_source.find(plain_quote) >= 0:
            partial = (False, plain_source.find(plain_quote), len(plain_quote))

    folded_source, folded_offsets, _ = views[True]
    if status is None and folded_quote:
        found = matching_offset(
            folded_source, folded_quote, views[True][2], marker, first_page,
            item.get("pincite"), edges_in(True),
        )
        if found >= 0:
            status = "normalized"
            span = (found, found + len(folded_quote))
            result["occurrences"] = occurrence_count(folded_source, folded_quote, edges_in(True))
            result["note"] = "matched after typographic folding"
            selected_view = True
        elif partial is None and folded_source.find(folded_quote) >= 0:
            partial = (True, folded_source.find(folded_quote), len(folded_quote))

    if status is None and folded_quote and "dehyphenated" in views:
        dehyphenated_source = views["dehyphenated"][0]
        found = matching_offset(
            dehyphenated_source, folded_quote, views["dehyphenated"][2],
            marker, first_page, item.get("pincite"), edges_in("dehyphenated"),
        )
        if found >= 0:
            status = "normalized"
            span = (found, found + len(folded_quote))
            result["occurrences"] = occurrence_count(
                dehyphenated_source, folded_quote, edges_in("dehyphenated")
            )
            result["note"] = "matched after line-break dehyphenation"
            selected_view = "dehyphenated"
        elif partial is None and dehyphenated_source.find(folded_quote) >= 0:
            partial = ("dehyphenated", dehyphenated_source.find(folded_quote), len(folded_quote))

    if status is None:
        segments = marked_segments(folded_quote)
        marked = ELLIPSIS.search(folded_quote) or BRACKET.search(folded_quote)
        if marked and segments:
            patterns = [segment_pattern(segment) for segment in segments]
            free = [bracket_edges(segment) for segment in segments]
            for key in (True, "dehyphenated"):
                if key not in views:
                    continue
                marked_match = match_marked(views[key][0], patterns, edges_in(key), free)
                if not marked_match or marked_match[1] <= marked_match[0]:  # a bare "[T]" can match nothing
                    continue
                start, end, gaps, matched_segments = marked_match
                status = "altered"
                selected_view = key
                span = (start, end)
                result["alteration_reviewed"] = False
                result["requires_judgment"] = True
                result["note"] = "marked alteration matched; honesty and framing require review"
                result["bracket_map"] = [
                    {"draft": bracket.group(0), "source_normalized": matched.group(f"b{number}")}
                    for segment, matched in zip(segments, matched_segments)
                    for number, bracket in enumerate(BRACKET.finditer(segment))
                ]
                if any(gap > MAX_ELLIPSIS_GAP for gap in gaps):
                    result["warnings"].append("large_gap_between_ellipsis_segments")
                break

    if status is None:
        result["status"] = "not_found"
        result["requires_judgment"] = True
        probe = max(marked_segments(folded_quote) or [folded_quote], key=len)
        ratio, hint, window = closest_passage(folded_source, folded_offsets, raw, probe)
        result["best_ratio"] = round(ratio, 3)
        if hint:
            result["hint"] = hint
            differences = word_diff(probe, window)
            if differences:
                result["word_diff"] = differences
        result["reason"] = "no match in this retrieved source-text file"
        if partial is not None:
            view_key, offset, length = partial
            result["partial_token_match"] = token_context(
                views[view_key][0], views[view_key][1], raw, offset, offset + length
            )
            result["warnings"].append("partial_token_match")
            result["reason"] = (
                "the quotation occurs in this file only inside a longer source word or "
                "number; partial_token_match shows the source wording"
            )
        record_inline_candidate(result, raw, views[True], folded_quote, edges_in(True))
        return result

    result["status"] = status
    view = views[selected_view]
    _, offsets, boundaries = view
    assert span is not None
    start, end = span
    raw_start = offsets[start]
    raw_end = offsets[end - 1] + 1
    while raw_end < len(raw) and unicodedata.combining(raw[raw_end]):
        raw_end += 1
    result["match_excerpt"] = raw[raw_start:raw_end]
    result["match_start"] = raw_start
    result["match_end"] = raw_end
    if status != "altered" and match_edges(view[0], offsets, raw, start, end, jumps) == "digits":  # type: ignore[arg-type]
        # Usually a flattened footnote call; a reader must exclude a cut number.
        result["warnings"].append("match_abuts_digits")
        result["requires_judgment"] = True
    page = printed_page(boundaries, marker, first_page, start)
    if page is not None:
        result["page"] = page
        end_page = printed_page(boundaries, marker, first_page, end - 1)
        if end_page is not None and end_page != page:
            result["page_end"] = end_page
    if result.get("occurrences", 1) > 1:
        result["warnings"].append("multiple_matches")
        result["requires_judgment"] = True
    pincite = item.get("pincite")
    parsed_pin = parse_pincite(pincite)
    if pincite and parsed_pin is None:
        result["pincite"] = str(pincite)
        result["pincite_ok"] = None
        result["warnings"].append("non_page_pincite_requires_separate_verification")
    if parsed_pin:
        result["pincite"] = str(pincite)
        if parsed_pin.has_note:
            result["warnings"].append("footnote_requires_separate_verification")
        if page is None:
            result["pincite_ok"] = None
            result["warnings"].append("pincite_not_judged_without_page_mapping")
        else:
            page_end = int(result.get("page_end", page))
            result["pincite_ok"] = parsed_pin.overlaps(page, page_end)
            if marker == "form_feed":
                result["warnings"].append("printed_page_depends_on_asserted_first_page")
    result.update(pin_evidence(result))
    return result


def load_items(args: argparse.Namespace) -> list[dict[str, Any]]:
    items = [{"quote": quote} for quote in args.quotes]
    if args.json_path:
        loaded = json.loads(args.json_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, list) or any(not isinstance(row, dict) for row in loaded):
            raise ValueError("--json must contain an array of objects")
        items.extend(loaded)
    if not items:
        raise ValueError("provide quotation arguments or --json")
    if any(not str(item.get("quote", "")).strip() for item in items):
        raise ValueError("every quote item requires nonempty quote")
    return items


def artifact_rows(
    source: Path,
    source_hash: str,
    source_characters: int,
    marker: str,
    first_page: int | None,
    items: list[dict[str, Any]],
    results: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    checked_at = datetime.now(timezone.utc).isoformat()
    for item, result in zip(items, results):
        for field in ("prepared_unit_id", "unit_id", "source_id"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError(f"--output requires {field} on every --json row")
        row = {
            "quote_check_id": item.get("quote_check_id")
            or f"QC:{item['prepared_unit_id']}:{item['source_id']}",
            "prepared_unit_id": item["prepared_unit_id"],
            "unit_id": item["unit_id"],
            "source_id": item["source_id"],
            "quote": item["quote"],
            "status": result["status"],
            "source_path": str(source.resolve()),
            "source_sha256": source_hash,
            "source_characters": source_characters,
            "pagination_basis": marker,
            "first_page_asserted": first_page,
            "checked_at": checked_at,
            "warnings": result.get("warnings", []),
        }
        for field in (
            "match_excerpt",
            "match_start",
            "match_end",
            "bracket_map",
            "occurrences",
            "page",
            "page_end",
            "pincite",
            "pincite_ok",
            "best_ratio",
            "hint",
            "word_diff",
            "partial_token_match",
            "inline_hyphen_candidate",
            "reason",
            "requires_judgment",
            "alteration_reviewed",
            "note",
        ):
            if field in result:
                row[field] = result[field]
        # A receipt records the judgment at the quotation occurrence. The export also
        # checks assigned-source identity, local-copy eligibility and the final verdict.
        row.update(pin_evidence(result))
        rows.append(row)
    return rows


def write_jsonl(path: Path, rows: list[dict[str, Any]], append: bool, replace: bool) -> None:
    existing_ids: set[str] = set()
    if path.exists() and path.stat().st_size:
        if not append and not replace:
            raise ValueError(f"{path} is nonempty; use --append or --replace")
        if append:
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    existing_ids.add(str(json.loads(line).get("quote_check_id", "")))
    new_ids = [str(row["quote_check_id"]) for row in rows]
    if len(new_ids) != len(set(new_ids)):
        raise ValueError("duplicate quote_check_id values in output rows")
    duplicates = sorted(set(new_ids) & existing_ids)
    if duplicates:
        raise ValueError(f"quote_check_id already exists: {', '.join(duplicates)}")
    mode = "a" if append and path.exists() else "w"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open(mode, encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_pages(raw: str, request: str, first_page: int | None = None,
               marker_follows: bool = False, limit: int = 12000) -> str:
    """Read raw page text using exactly the matcher's boundary detection."""
    requested = parse_pincite(request)
    if requested is None or len(requested.ranges) != 1:
        raise ValueError("--page requires a printed page or range, for example 431-32")
    spans, marker = page_spans(raw, marker_follows)
    if not spans:
        raise ValueError("No page boundaries found; search the text for the proposition's key terms.")
    pages = []
    if marker == "form_feed":
        if marker_follows:
            raise ValueError("--marker-follows requires explicit or star page markers")
        if first_page is None:
            raise ValueError("Form feeds require --first-page for printed pagination; otherwise search the text.")
        chunks = raw.split("\f")
        if not chunks[0].strip(): chunks.pop(0)
        if chunks and not chunks[-1].strip(): chunks.pop()
        pages = [(first_page + n, text) for n, text in enumerate(chunks)]
    elif marker.endswith("_footer"):
        start = 0
        for left, right, number in spans:
            pages.append((number, raw[start:left]))
            start = right
    else:
        if raw[:spans[0][0]].strip():
            pages.append((spans[0][2] - 1, raw[:spans[0][0]]))
        for index, (_, right, number) in enumerate(spans):
            end = spans[index + 1][0] if index + 1 < len(spans) else len(raw)
            pages.append((number, raw[right:end]))
    available = {number for number, _ in pages}
    low, high = requested.ranges[0]
    if not available or high - low + 1 > len(available) or any(n not in available for n in range(low, high + 1)):
        extent = f"{min(available)}-{max(available)}" if available else "none"
        raise ValueError(f"Requested page(s) {request} unavailable; available page range: {extent} (gaps may exist).")
    text = "\n".join(f"[Page {n}]\n{body.strip()}" for n, body in pages if low <= n <= high)
    if len(text) > limit:
        text = text[:limit] + f"\n[TRUNCATED at {limit} characters; narrow --page or search the cached text.]"
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("quotes", nargs="*")
    parser.add_argument("--page", help="read a printed page or range from cached text")
    parser.add_argument("--json", dest="json_path", type=Path)
    parser.add_argument(
        "--first-page",
        type=int,
        help="asserted printed number of the first physical page for form-feed text",
    )
    parser.add_argument("--output", type=Path, help="write validator-ready quote-check JSONL")
    parser.add_argument("--marker-follows", action="store_true", help="explicit or star page markers describe the text before them (footers)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--append", action="store_true")
    mode.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    if not args.source.is_file():
        parser.error(f"source file not found: {args.source}")
    try:
        raw = args.source.read_text(encoding="utf-8", errors="replace")
        if args.page:
            if args.quotes or args.json_path or args.output or args.append or args.replace:
                raise ValueError("--page cannot be combined with quotation/output modes")
            print(read_pages(raw, args.page, args.first_page, args.marker_follows))
            return 0
        items = load_items(args)
        spans, marker = page_spans(raw, args.marker_follows)
        if args.marker_follows and not marker.endswith("_footer"):
            raise ValueError("--marker-follows requires explicit or star page markers")
        views = {
            fold: normalize(raw, fold=fold, spans=spans)
            for fold in (False, True)
        }
        views["dehyphenated"] = normalize(
            raw, fold=True, spans=spans, dehyphenate_line_breaks=True
        )
        views["page_jumps"] = span_jumps(spans, raw)  # type: ignore[assignment]
        results = [
            check_quote(raw, views, marker, args.first_page, item)
            for item in items
        ]
        source_hash = file_sha256(args.source)
        report = {
            "source_path": str(args.source.resolve()),
            "source_sha256": source_hash,
            "source_characters": len(raw),
            "pagination_basis": marker,
            "first_page_asserted": args.first_page,
            "results": results,
        }
        if args.output:
            if args.quotes:
                raise ValueError("--output requires identified rows supplied through --json")
            rows = artifact_rows(
                args.source,
                source_hash,
                len(raw),
                marker,
                args.first_page,
                items,
                results,
            )
            from quotation_coverage import usable_pages
            ledger = args.output.parent / "source-ledger.jsonl"
            if ledger.is_file():
                records = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
                sources = {s["source_id"]: s for s in records}
                for row in rows:
                    if row["source_id"] not in sources or not usable_pages(sources[row["source_id"]]):
                        row.update(pinJudgment="not_judged", pincite_ok=None)
                        row.pop("pinFoundAt", None)
            write_jsonl(args.output, rows, args.append, args.replace)
            print(json.dumps({"output": str(args.output), "rows": len(rows)}))
        else:
            print(json.dumps(report, ensure_ascii=False, indent=2))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"verify_quotes: {exc}", file=sys.stderr)
        return 2
    return 1 if any(result["status"] == "not_found" for result in results) else 0


if __name__ == "__main__":
    from utf8_stdio import use_utf8
    use_utf8()
    raise SystemExit(main())


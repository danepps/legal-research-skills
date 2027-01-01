"""Conservative, offset-preserving hints. Only a reader can identify the intended target."""

import re


# Never turn a long run of digits or an extreme range into an unbounded page list.
_MAX_PAGES = 256
_SPAN = r"\s+(?:through|thru|to)\s+"
_RANGE = re.compile(rf"([0-9]{{1,8}})(?:(?:\s*[-–—]\s*|{_SPAN})([0-9]{{1,8}}))?", re.I)


def expand_pages(text):
    """Expand an entire numeric pin or return no pages. Never salvage a valid prefix."""
    if not isinstance(text, str) or len(text) > 1024:
        return []
    # A compact thousands group could be one page or two.
    if re.search(r"\d,\d{3}\b", text):
        return []
    pages = []
    for piece in re.split(r"\s*(?:,\s*(?:and\b)?|;|\band\b|&)\s*", text, flags=re.I):
        match = _RANGE.fullmatch(piece.strip())
        if not match:
            return []
        left, right = match.groups()
        first = int(left)
        if right and len(right) < len(left):
            right = left[:-len(right)] + right
        last = int(right) if right else first
        if not first or last < first or len(pages) + last - first + 1 > _MAX_PAGES:
            return []
        pages.extend(range(first, last + 1))
    return list(dict.fromkeys(pages))


# Narrow outside a section label. An ordinary case pin, a reporter or a bare
# statutory section symbol does not tell us that this is a brief reference.
_PARTY = (r"(?:pet(?:itioner)?|resp(?:ondent)?|appellant|appellee|plaintiff|defendant|"
          r"gov(?:ernment|['’]t)?|state|amicus|amici|cross-appellant|cross-appellee)"
          r"s?\.?(?:['’]s?)?")
_BR = r"(?:br\.|brief\b)"
_BRIEF = (rf"(?:{_PARTY}\s+(?:(?:opening|answering|reply|response)\s+)?{_BR}|"
          rf"(?:opening|response|answering|reply|opposition|principal)\s+{_BR}|"
          rf"{_BR}\s+(?:for|of)\s+(?:the\s+)?{_PARTY}|{_BR})")
_APPENDIX = (r"(?:(?:pet(?:itioner)?['’]?s?\.?|resp\.?|joint)\s+)?app(?:\.|endix\b(?=\s+(?:at\s+)?[0-9]))"
             r"|j\.?\s*a\.?|e\.?\s*r\.?|r\.|record\s+at")
_LABEL = (r"(?:[0-9]+|(?-i:[IVXLCDM]+|[A-Z]))"
          r"(?:(?:\.(?:[0-9]+|(?-i:[A-Z]+)))|(?:\([A-Za-z0-9]+\))){0,6}(?!\w)")
_JOIN = r"(?:,\s*(?:and\s+)?|\band\s+|&\s*|[-–—]\s*)"
_LABELS = rf"{_LABEL}(?:\s*{_JOIN}{_LABEL}){{0,15}}"
_DIRECTION = r"(?:supra|infra)\b[, ]*"
_HEADING = rf"(?:parts?|(?:sub)?sections?|(?:sub)?headings?|tables?|figures?|appendi(?:x|ces))\s+{_LABELS}"
_ROADMAP = (r"(?:explains?|address(?:es)?|shows?|covers?|sets? out|describes?|demonstrates?|"
            r"examines?|discuss(?:es)?|considers?|turns? to|establish(?:es)?|will (?:show|explain|address))\b")
# Match the label before consuming a pin. An unmatched label should not
# swallow a later explicit reference in the same paragraph.
_HEAD = re.compile(
    rf"\b(?:(?P<brief>{_BRIEF})|(?P<appendix>{_APPENDIX})|"
    rf"(?P<label>(?:{_DIRECTION})?(?:{_HEADING}|(?:footnotes?|notes?)\s+{_LABELS})|"
    rf"{_DIRECTION}(?:nn?\.|§§?|¶¶?)\s*{_LABELS})|"
    rf"(?P<page>{_DIRECTION}(?:(?:pp?\.|pages?)\s*)?|(?:pp?\.|pages?)\s*)|"
    rf"(?P<roadmap>(?:as\s+)?(?:discussed|shown|explained|described|noted|set out)\s+(?:above|below)\b|"
    rf"(?:we|this brief)\s+(?:first|next|then|finally)\s+{_ROADMAP}))", re.I)
_LEAD = re.compile(r"\s*(?:,\s*)?(?:at\s+)?(?:(?:pp?\.|pages?)\s*)?[-–]?\s*", re.I)
# "JA 12; 28 U.S.C." and "compare JA 12 to 15 U.S.C." introduce separate
# authorities. A word after a number alone cannot establish that distinction.
_AUTHORITY = (r"\d+\s+(?:U\.?\s*S\.?(?:\s*C\.?(?:A\.?|S\.?)?)?|C\.?\s*F\.?\s*R\.?|"
              r"S\.\s*Ct\.|F\.\s*(?:2d|3d|4th|Supp\.))(?=\s|§|$)")
_CONTINUATION = rf"(?:{_SPAN}|\s*;\s*)(?!{_AUTHORITY})"
# Keep suffixes and transcript pins intact, even though they are not plain pages.
_PIN = re.compile(rf"[0-9][A-Za-z0-9]*(?:(?:\s*(?:{_JOIN}|[:./])|{_CONTINUATION})"
                  rf"[0-9][A-Za-z0-9]*){{0,128}}(?!\w)", re.I)
_UNPARSED = re.compile(rf"(?:\s*(?:[-–—/]|(?:{_JOIN}|:\s*|\.)\d)|{_CONTINUATION}\d)", re.I)
_NOTE = re.compile(r"\s+nn?\.\s*\d+\b", re.I)
_FOLLOW = re.compile(r"\s*,?\s*(?:supra|infra|above|below)\b", re.I)
_PREDICATE = re.compile(rf"\s+{_ROADMAP}", re.I)
_REPORTER = re.compile(r"(?:\d+\s+[A-Za-z.]+|Cal\.|Ill\.|Ct\.|Fed\.|Cir\.|F\.|S\.W\.)\s+$", re.I)
# "Fed. R. App. P. 32" and "Local R. 7.1" cite court rules, not an appendix or a record.
_RULE_APP = re.compile(r"\bR\.\s+$", re.I)
# Limit dotted forms to known rule and reporter prefixes (e.g. L.R. and
# C.M.R.). An arbitrary pair of initials can end the preceding sentence.
_RULE_R = re.compile(r"(?:\b(?:Local|Loc\.|Civ\.|Crim\.|App\.|Evid\.|Bankr\.|Sup\.|Super\.|Dist\.|N\.Y\.)\s+"
                     r"|\b(?:L|C\.M)\.)$", re.I)
_TOC = re.compile(r"[^\n]{2,240}?(?:\.{3,}|…{2,}|·{3,})\s*([1-9][0-9]{0,6})\s*$")
_SUPERSCRIPT = re.compile(r"(?<=[^\s\d¹²³⁰⁴⁵⁶⁷⁸⁹])([¹²³⁰⁴⁵⁶⁷⁸⁹]{1,4})(?![¹²³⁰⁴⁵⁶⁷⁸⁹])")


def continues_pin(text, end):
    """Is a numeric locator cut off at this offset in its source passage?"""
    return bool(_UNPARSED.match(text, end))


def _reference(text, match, first):
    kind, end = match.lastgroup, match.end()
    if kind == "roadmap":
        return kind, end, []
    if kind == "label":
        predicate = _PREDICATE.match(text, end)
        if predicate:
            return "roadmap", predicate.end(), []
        # Skip likely heading declarations, while retaining running prose.
        if (match.start() == first and not match[0].lower().startswith(("supra", "infra"))
                and re.match(r"(?:$|[.:]|\s+[-–—])", text[end:end+30])):
            return None
        follow = _FOLLOW.match(text, end)
        return "internal", follow.end() if follow else end, []

    prefix = match[0].lower()
    before = text[max(0, match.start()-30):match.start()]
    lead = _LEAD.match(text, end)
    if kind == "appendix" and prefix in ("app.", "r."):
        rule = _RULE_APP if prefix == "app." else _RULE_R
        if not re.search(r"\bat\b", lead[0], re.I) and (_REPORTER.search(before) or rule.search(before)):
            return None
    pin = _PIN.match(text, lead.end())
    if not pin:
        return None
    end = pin.end()
    if kind == "page":
        follow = _FOLLOW.match(text, end)
        if not follow and not prefix.startswith(("infra", "supra")):
            # Bare page labels in the body are often quotations or authority pins.
            if not re.search(r"\bsee(?: also)?\s+$", before, re.I):
                return None
        end = follow.end() if follow else end
        kind = "internal"
    # Retain every number in an ambiguous semicolon list so a first-page
    # override cannot be mistaken for the complete locator.
    if ";" in pin[0]:
        note = _NOTE.match(text, end)
        return kind, note.end() if note else end, []
    return kind, end, [] if continues_pin(text, end) else expand_pages(pin[0])


def scan(passages):
    """Return candidate IDs in source order. Offsets index the supplied Unicode text."""
    rows = []
    for passage in passages:
        text, cursor = passage["text"], 0
        first = len(text) - len(text.lstrip(" #*\t"))
        contents = _TOC.fullmatch(text)
        if contents:
            rows.append(dict(id=f"C{len(rows)+1}", at=passage["id"], start=0, end=len(text),
                             text=text, kind="internal", pages=[int(contents[1])]))
            continue
        matches = sorted([*_HEAD.finditer(text), *_SUPERSCRIPT.finditer(text)], key=lambda m: m.start())
        for match in matches:
            if match.start() < cursor:
                continue
            ref = ("internal", match.end(), []) if match.re is _SUPERSCRIPT else _reference(text, match, first)
            if not ref:
                continue
            kind, cursor, pages = ref
            start = match.start()
            rows.append(dict(id=f"C{len(rows)+1}", at=passage["id"], start=start,
                             end=cursor, text=text[start:cursor], kind=kind, pages=pages))
    return rows

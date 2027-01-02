"""Read rendered supra references and identify the author or work in their target note."""
import re
import unicodedata

# Shared by the note parser and the citation ledger, after rendering.
SIGNAL_PREFIX = (r"(?:(?:but\s+)?(?:see|cf\.|compare|accord|contra|e\.g\.)"
                 r"(?:\s+(?:also|generally))?,?(?:\s*e\.g\.,?)?\s+)?")
LEADING_ID = re.compile(r"^\s*\.?\s*" + SIGNAL_PREFIX + r"(?:id|ibid)\.", re.I)

SUPRA_WORD = re.compile(r"\bsupra\b", re.IGNORECASE)
_NUM_SEP = r"(?:\s*(?:[-‐‑‒–—―−]|,|&|\band\b)\s*)"
SUPRA_AFTER = re.compile(
    r"\s*,?\s*(?:notes?|nn?\.?|fns?\.?|footnotes?)\s*(\d{1,5}(?:" + _NUM_SEP + r"\d{1,5}){0,30})"
    r"(?![\w])(?![.,]\d)", re.IGNORECASE)
SUPRA_NEAR = re.compile(r"\s*,?\s*(?:\S+\s+){0,3}?(?:notes?\b|nn?\.|nn?\s*\d|fns?\b|footnotes?\b|\d)", re.IGNORECASE)
# the name before "supra": up to three words, the last of them capitalised, optionally joined
# by '&' / 'and', optionally followed by 'et al.', then an optional comma
_SUFFIX = r"(?i:jr|sr)\.?"
_NAME_TOK = r"[^\W\d_][\w'’\-.]*(?:,\s+" + _SUFFIX + r"(?=\s|,|$))?"
# The comma in "Hart, Jr. & Sacks" belongs to the author field. Preserve it
# in the displayed claim and ignore it only when splitting authors from title.
_SUFFIX_COMMA = re.compile(r",\s+(?=" + _SUFFIX + r"(?:\s+(?:&|and)\s+|\s*,|\s*$))")
SUPRA_BEFORE = re.compile(
    r"(" + _NAME_TOK + r"(?:\s+(?:&|and)\s+" + _NAME_TOK + r"|\s+" + _NAME_TOK + r"){0,3})"
    r"(?:\s+et\s+al\.?)?\s*,?\s*$")


def _clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


# ---- sentence segmentation (framing context for body quotes) ----------------
# Legal prose is dense with period-bearing abbreviations that must NOT end a
# sentence. Protect them, split, then restore.
_ABBR = [
    "U.S.", "U. S.", "S. Ct.", "L. Ed.", "F.2d", "F.3d", "F. Supp.", "e.g.", "i.e.",
    "cf.", "id.", "Id.", "No.", "Nos.", "art.", "arts.", "ch.", "pp.", "para.",
    "sec.", "Rev.", "L.J.", "L. Rev.", "J.L.", "Ass'n", "Corp.", "Co.", "Inc.",
    "Ltd.", "Bros.", "Mr.", "Mrs.", "Ms.", "Dr.", "Prof.", "Jr.", "Sr.", "St.",
    "Ct.", "Cir.", "Dist.", "Dep't", "Comm'n", "Vol.", "Nat'l", "Int'l", "Univ.",
    "ed.", "eds.", "vs.", "v.",
]
_INITIAL = re.compile(r"\b([A-Z])\.")  # single-letter initials, e.g. "A. Scalia"
# Each abbreviation is protected only as a whole token: a plain substring replace turned
# every sentence ending in "-ed." / "-id." / "-ch." / "-art." ("underprivileged. Daryl",
# "was paid. The", "such. Which") into "ed." / "id." / "ch." / "art." and glued the next
# sentence on (found in the 2026-10-26 sample run — n.23's anchor carried two sentences).
_ABBR_RE = re.compile(r"(?<![A-Za-z'])(?:" + "|".join(re.escape(a) for a in
                      sorted(_ABBR, key=len, reverse=True)) + r")")
# A sentence may end ".”[[FN:12]] " — the footnote marker(s) belong to the
# sentence they follow and must not block the split (they did: every quoted
# sentence came back with its neighbors attached).
_SENT_SPLIT = re.compile(r'(?<=[.!?])((?:[)"”’]|\[\[FN:[^\]]+\]\])*)\s+(?=["“‘\[A-Z0-9])')


def sentence_spans(text):
    """Return (start, end) spans of sentences in text, abbreviation-aware."""
    protected = _ABBR_RE.sub(lambda m: m.group(0).replace(".", "\x00"), text)
    protected = _INITIAL.sub(lambda m: m.group(1) + "\x00", protected)
    spans = []
    start = 0
    for m in _SENT_SPLIT.finditer(protected):
        spans.append((start, m.end(1)))   # closing quote + markers stay with the sentence
        start = m.end()
    spans.append((start, len(text)))
    return [(s, e) for (s, e) in spans if text[s:e].strip()]


def top_level(text):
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
    return index in top_level(text)


def _fold(s):
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(ch for ch in s if not unicodedata.combining(ch)).lower()


def _surname(s):
    return re.sub(r"[^a-z]", "", _fold(s))


_SIGNAL_WORDS = {"see", "cf", "but", "accord", "compare", "contra", "eg", "also", "generally", "id", "and", "with"}


def _claimed_head(prefix):
    """The name a supra reference claims, read from the text just before 'supra': the
    capitalised words ending there ('Mara Vale', 'Birch & Vale', 'Harbor Policy Institute', a
    short title 'Tide Law'), leading signals dropped; '' when none ('See supra note 3')."""
    m = SUPRA_BEFORE.search(prefix[-160:])
    if not m:
        return ""
    toks = m.group(1).split()
    if len(toks) >= 2 and toks[-2] == "et" and toks[-1].rstrip(".") == "al":
        toks = toks[:-2]
    keep = []
    for i in range(len(toks) - 1, -1, -1):
        t = toks[i]
        if t in ("&", "and"):
            if keep and i > 0 and toks[i - 1][:1].isupper():
                keep.append(t)
                continue
            break
        if not t[:1].isupper():
            break
        keep.append(t)
    keep.reverse()
    while keep and (_surname(keep[0]) in _SIGNAL_WORDS or keep[0] in ("&", "and")):
        keep.pop(0)
    return " ".join(keep)


def _claimed_name(prefix):
    """Preserve the whole 'Author, Short Title' claim, including words like 'of'."""
    before, comma, title = prefix[-240:].rstrip().rstrip(",").rpartition(",")
    if comma:
        author = _claimed_head(before)
        title = _clean(title)
        if (author and title[:1].isupper() and not _MID_SIGNAL.match(title)
                and not re.search(r"[;()\[\]]", title)):
            return f"{author}, {title}"
    return _claimed_head(prefix)


def read_supras(text):
    """Every supra cross-reference in one note's text (already as a reader sees it): a list of
    {name, notes, read, start} where `read` is 'read' (a name and its note numbers),
    'unnamed' (note numbers, no name before 'supra'), 'unread' (a supra followed by a note word
    or a number the reader could not read completely) or 'other' (no note named: 'supra Part
    II'). `context` holds the 60 characters before an unread one."""
    out = []
    for m in SUPRA_WORD.finditer(text):
        after = SUPRA_AFTER.match(text, m.end())
        clause = text[:m.start()]
        cut = max(clause.rfind(";"), clause.rfind("("))
        prefix = clause[cut + 1:] if cut >= 0 else clause
        if after and not re.match(r"\s*(?:$|[,;:.)\]]|at\s+\d+\b|and accompanying text\b)", text[after.end():], re.I):
            after = None
        if after and re.match(r"\s*(?:[-‐‑‒–—―−]|(?:and|&)\s+(?!accompanying\b)|,\s*(?:\d|\[))", text[after.end():], re.I):
            after = None
        if after:
            numbers = after.group(1)
            plural = re.search(r"(?:notes|nn|fns|footnotes)\.?\s*$", text[m.end():after.start(1)], re.I)
            # A comma and a page after singular "note 4" are a pin.
            if not plural:
                numbers = numbers.split(",")[0]
            notes = []
            for segment in re.split(r"\s*(?:,|&|\band\b)\s*", numbers, flags=re.I):
                bounds = [int(n) for n in re.findall(r"\d+", segment)]
                if len(bounds) > 2 or not bounds[0] <= bounds[-1] <= bounds[0] + 1000:
                    break
                notes.extend(range(bounds[0], bounds[-1] + 1))
            else:
                name = _claimed_name(prefix)
                out.append({"name": name, "notes": notes, "read": "read" if name else "unnamed", "start": m.start(),
                            "end": after.start(1) + len(numbers)})
                continue
            out.append({"name": "", "notes": [], "read": "unread", "start": m.start(), "context": text[m.start():after.end()]})
            continue
        elif SUPRA_NEAR.match(text, m.end()):
            out.append({"name": "", "notes": [], "read": "unread", "start": m.start(),
                        "context": _clean(text[max(0, m.start() - 60):m.end() + 20])})
        else:
            out.append({"name": _claimed_name(prefix), "notes": [], "read": "other", "start": m.start()})
    return out


_LEAD_SIGNAL = re.compile(r"^\s*(?:(?:but\s+)?(?:see|cf\.?|compare|accord|contra|e\.\s?g\.)(?:\s+(?:also|generally))?,?\s*"
                          r"(?:e\.\s?g\.,?\s*)?)+", re.IGNORECASE)
_MID_SIGNAL = re.compile(r"(?:^|[\s,])(?:but\s+)?(?:see|cf\.|compare|accord|contra)\b(?:\s+(?:also|generally))?,?", re.IGNORECASE)
_HEREINAFTER = re.compile(r"\[\s*hereinafter\s+([^\]]{1,200})\]", re.IGNORECASE)
# A new signal after a complete citation starts its own work even when the
# draft uses a comma instead of a semicolon. Both extractors use this boundary.
CITE_COMMA = re.compile(r"(?<=\)),\s+[*_\[]*(?:(?:but\s+)?(?:see|cf\.)|accord|contra)(?=[\s,*_\]])", re.I)
_ARTICLES = {"the", "a", "an"}


def _words(text):
    """Keep connectors and numbers. Rule 11 and Rule 37 are different titles."""
    return [w for part in _fold(text).replace("&", " and ").split()
            if (w := re.sub(r"[^a-z0-9]", "", part))]


def _title_words(text):
    words = _words(text)
    return words[1:] if words and words[0] in _ARTICLES else words


def _target_clauses(text):
    """Split only at outer boundaries, before examining names or signals."""
    if not text:
        return
    stops = {end for _, end in sentence_spans(text)}
    commas = {m.start() for m in CITE_COMMA.finditer(text)}
    start = 0
    for i in top_level(text):
        separator = text[i] == ";" or i in commas
        if separator or i in stops:
            if clause := text[start:i].strip():
                yield _LEAD_SIGNAL.sub("", clause).strip()
            start = i + 1 if separator else i
    if clause := text[start:].strip():
        yield _LEAD_SIGNAL.sub("", clause).strip()


def _target_pieces(text):
    for clause in _target_clauses(text):
        yield clause
        for signal in _MID_SIGNAL.finditer(clause):
            if outside(clause, signal.start()):
                yield clause[signal.end():].strip()


def _author_token(words, i):
    """Keep a suffix with the preceding name, even when coauthors follow."""
    token = _surname(words[i])
    if i and re.fullmatch(_SUFFIX, words[i]):
        return _surname(words[i - 1]) + " " + token
    return token


def _author_names(text):
    words = text.split()
    return {_author_token(words, i) for i in range(len(words))}


def _target_head(piece):
    """Author positions and title words in one citation, excluding parentheticals."""
    segs = _SUFFIX_COMMA.sub(" ", piece).split(",")
    head = segs[0].split()
    if not head:
        return set(), []
    starts_with_article = _surname(head[0]) in _ARTICLES
    followed_by_reporter = len(segs) > 1 and re.match(r"\s*\d+\s+[A-Za-z]", segs[1])
    if (starts_with_article or followed_by_reporter) and "v." not in head:
        authors = set()
        title = segs[0]
        attribution = re.match(r"^(?:As\s+)?(.+?)\s+(?:explains?|argues?|writes?|observes?|notes?)\s+in\s+(.+)$", title)
        if attribution:
            authors.update(_author_names(attribution[1]))
            title = attribution[2]
        editor = re.search(r"\(([^()]+?)\s+eds?\.$", segs[0])
        if editor:
            authors.update(_author_names(editor[1]))
    else:
        authors = _author_names(segs[0])
        title = segs[1] if len(segs) > 1 and not followed_by_reporter else ""
    return authors, _title_words(re.split(r"[\[(]", title)[0])


def _claim_matches(name, target_text):
    """Check author and short title together within each citation."""
    author, comma, short = _SUFFIX_COMMA.sub(" ", name).partition(",")
    required = set()
    for group in re.split(r"\s+(?:&|and)\s+", author.strip()):
        words = group.split()
        if not words or not (surname := _author_token(words, len(words) - 1)):
            return
        required.add(surname)
    wanted = _title_words(short)
    # A compound name cannot match a standalone title on its first word alone.
    compound = len(required) > 1 or any(" " in word for word in required)
    prefix = _title_words(author) if compound else [_surname(author.split()[0])]
    for piece in _target_pieces(target_text):
        authors, title = _target_head(piece)
        by_author = required <= authors
        if comma:
            # "Canons" in "Nondelegation Canons", but never "Delegation"
            # inside "Nondelegation". Keep every tie for manual review.
            by_title = bool(wanted) and any(title[i:i + len(wanted)] == wanted
                                            for i in range(len(title) - len(wanted) + 1))
            yield by_author, by_title
        else:
            # Without a named author, retain the stricter title-start rule.
            yield by_author or bool(prefix and title[:len(prefix)] == prefix), True


def supra_match(name, target_text):
    """Rank an explicit hereinafter above an author and title match."""
    if not name:
        return 0
    claimed = _words(name)
    if claimed and any(claimed == _words(m[1]) and outside(target_text, m.start())
                       for m in _HEREINAFTER.finditer(target_text or "")):
        return 2
    return int(any(author and title for author, title in _claim_matches(name, target_text)))


def title_mismatch(name, candidates):
    """Explain a failed match when the author is present in the named note."""
    if not name or "," not in _SUFFIX_COMMA.sub(" ", name):
        return None
    parts = [pair for text in candidates for pair in _claim_matches(name, text)]
    if any(author for author, _ in parts):
        return "different-work" if any(title for _, title in parts) else "title-unconfirmed"
    return None


def supra_names_target(name, target_text):
    return bool(supra_match(name, target_text))


def matching_works(name, candidates):
    """Retain ties for review, preferring an explicit hereinafter over a title phrase."""
    if not name:
        return list(candidates)
    scores = [(supra_match(name, text), text) for text in candidates]
    best = max((score for score, _ in scores), default=0)
    return [text for score, text in scores if score and score == best]


def check_supra(ref, targets):
    """Check every referenced note. A name in one cannot clear the others.

    targets maps printed numbers to rendered text. With several named authors
    and several notes, each note must name at least one of those authors.
    """
    if not ref["notes"]:
        return ref["read"], []
    names = [ref["name"]]
    if len(ref["notes"]) > 1 and "," not in _SUFFIX_COMMA.sub(" ", ref["name"]):
        names = re.split(r"\s+(?:&|and)\s+", ref["name"])
    if not ref["name"]:
        return "unnamed", [n for n in ref["notes"] if not targets.get(n)]
    failed, ambiguous, unconfirmed = [], False, False
    for n in ref["notes"]:
        pieces = {piece.rstrip(".") for piece in _target_clauses(targets.get(n))}
        matches = [matching_works(name, pieces) for name in names]
        if not any(matches):
            if title_mismatch(ref["name"], pieces) == "title-unconfirmed":
                unconfirmed = True
            else:
                failed.append(n)
        if any(len(hits) > 1 for hits in matches):
            ambiguous = True
    if unconfirmed:
        return "title-unconfirmed", failed
    if failed:
        return "broken", failed
    # Only a uniquely identified work can clear an earlier complaint.
    return ("ambiguous" if ambiguous else "right"), []

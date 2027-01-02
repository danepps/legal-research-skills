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
_NAME_TOK = r"[^\W\d_][\w'’\-.]*"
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


def _surname(s):
    s = unicodedata.normalize("NFKD", str(s or ""))
    return re.sub(r"[^a-z]", "", "".join(ch for ch in s if not unicodedata.combining(ch)).lower())


_SIGNAL_WORDS = {"see", "cf", "but", "accord", "compare", "contra", "eg", "also", "generally", "id", "and", "with"}


def _claimed_name(prefix):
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
_ARTICLES = {"the", "a", "an"}


def target_heads(text):
    """Where a 'Name, supra' may find its name in the target note: (author words, title first
    words, short titles). For each citation clause (sentences, then ';', then each signal starts
    a clause), signals dropped: every word of the part before the first comma (the author, an
    institution, or a case's parties); the first word, articles skipped, of the part after it
    (the title, for a short-title supra); and each '[hereinafter ...]' short title."""
    authors, firsts, shorts = set(), set(), []
    for s, e in sentence_spans(text or ""):
        for clause in text[s:e].split(";"):
            pieces = [clause]
            cuts = [mm.end() for mm in _MID_SIGNAL.finditer(clause)]
            pieces += [clause[c:] for c in cuts]
            for piece in pieces:
                piece = _LEAD_SIGNAL.sub("", piece)
                segs = [x for x in piece.split(",")]
                if not segs or not segs[0].strip():
                    continue
                head = segs[0].split()
                starts_with_article = _surname(head[0]) in _ARTICLES
                followed_by_reporter = len(segs) > 1 and re.match(r"\s*\d+\s+[A-Za-z]", segs[1])
                if (starts_with_article or followed_by_reporter) and "v." not in head:
                    title = head[1:] if starts_with_article else head
                    if title:
                        firsts.add(_surname(title[0]))
                    attribution = re.match(r"^(?:As\s+)?(.+?)\s+(?:explains?|argues?|writes?|observes?|notes?)\s+in\s+(.+)$", segs[0])
                    if attribution:
                        authors.update(_surname(w) for w in attribution[1].split())
                        firsts.add(_surname(attribution[2].split()[0]))
                    editor = re.search(r"\(([^()]+?)\s+eds?\.$", segs[0])
                    if editor:
                        authors.update(_surname(w) for w in editor[1].split())
                else:
                    authors.update(_surname(w) for w in head)
                if len(segs) > 1 and not followed_by_reporter:
                    words = [_surname(w) for w in segs[1].split() if _surname(w)]
                    words = [w for w in words if w not in _ARTICLES]
                    if words:
                        firsts.add(words[0])
    for m in _HEREINAFTER.finditer(text or ""):
        words = [_surname(w) for w in m.group(1).split() if _surname(w)]
        if words:
            shorts.append(words)
    return authors, firsts, shorts


def supra_names_target(name, target_text):
    """Does the target note name the work 'Name, supra' claims? Yes when the claimed name's
    surname (the last word of its first author) is a whole word of an author position, when its
    first word is the first word of a title (a short-title supra), or when it is a hereinafter
    short title. A surname found only inside the title ('The Legacy of Park'), in a longer word
    ('Parking', 'Parker') or in a parenthetical is not enough (seventh review)."""
    first_group = re.split(r"\s+(?:&|and)\s+", name.strip())[0].split()
    if not first_group:
        return False
    surname, first = _surname(first_group[-1]), _surname(first_group[0])
    if not surname:
        return False
    authors, firsts, shorts = target_heads(target_text)
    claimed = [_surname(w) for w in name.split() if _surname(w) and _surname(w) not in ("and",)]
    return (surname in authors or first in firsts
            or claimed in shorts)


def check_supra(ref, targets):
    """Check every referenced note. A name in one cannot clear the others.

    targets maps printed numbers to rendered text. With several named authors
    and several notes, each note must name at least one of those authors.
    """
    if not ref["notes"]:
        return ref["read"], []
    names = [ref["name"]]
    if len(ref["notes"]) > 1:
        names = re.split(r"\s+(?:&|and)\s+", ref["name"])
    failed = [n for n in ref["notes"] if not targets.get(n) or
              (ref["name"] and not any(supra_names_target(name, targets[n]) for name in names))]
    if not ref["name"]:
        return "unnamed", failed
    return ("broken" if failed else "right"), failed

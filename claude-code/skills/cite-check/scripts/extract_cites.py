#!/usr/bin/env python3
"""Extraction layer for the /cite-check skill (design: DESIGN.md).

Parses an article draft and emits, as JSON, everything the verification
pipeline needs to check citations and quotations against real sources:

  * every footnote, keyed by its RENDERED number (the number a reader sees),
    with its FULL text (never truncated — truncation caused the practice run's
    one false "fabricated" verdict), plus a deterministic pre-parse of its
    cross-references (leading "Id.", "supra note N" targets) and the reporter-
    style case citations it contains;
  * for EVERY numbered footnote, the body sentence its marker sits in (the
    `anchor`: sentence, preceding sentence, marker position) — the proposition
    an unquoted cite is asked to support (opt-in support pass, 2026-10-24);
  * every quotation >= MIN_QUOTE_WORDS words in the body, paired with the
    footnote that follows it AND its full surrounding body sentence (the
    framing context — its absence caused the practice run's false "dropped not"
    verdict);
  * every quotation inside a footnote (parentheticals quoting a source);
  * block quotations (paragraphs styled as quotes / indented both sides) and
    single-quote ‘…’ quotations, flagged so the verifier knows their shape.

Tracked changes are read as if ACCEPTED: w:del and w:moveFrom subtrees are
skipped (text and footnote references alike), w:ins is kept. Footnotes whose
reference was deleted are listed in deleted_footnote_ids, never numbered.
Author notes with a custom mark (*, †) are not auto-numbered by Word; they are
kept apart in custom_mark_footnotes with number None. Endnotes are NOT parsed —
a draft with real endnotes gets a loud warning (endnote_count).

The hard problem this solves correctly: in Word, footnote XML ids are NOT the
rendered footnote numbers (separators occupy low ids; real notes run offset).
Rendered numbers are assigned by the order footnote reference marks appear in
the body, so we build the id -> rendered-number map from body order.

Input: a .docx file (parsed in memory via zipfile), an already-unzipped .docx
directory, or a markdown / plain-text draft (pandoc-style [^n]: footnotes) as a
fallback. Stdlib only. JSON to stdout (or to an out path if given).

Usage:
    python3 extract_cites.py <draft.docx | unzipped_dir | draft.md> [out.json]
"""
import json
import os
import re
import sys
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import md_render  # noqa: E402  (Markdown as a reader sees it; shared with findings_diff.py)

# Shared citation-FORM library (Bluebook typeface + short forms + the .docx
# run-formatting reader), same module /proofread uses, so the two skills cannot
# drift apart on these rules. Added 2026-08-10 when the author lifted the format-linter
# scope lock for "obvious stuff". Sibling skill directory first (the plugin layout),
# then a plain ~/.claude/skills install.
# Inserted in REVERSE so the sibling directory ends up first on sys.path: both
# used to be inserted at index 0 in listed order, which made the ~/.claude
# copy win over the plugin's own citeform whenever both were installed.
for _p in reversed([os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "..", "..", "legal-research"),
                    os.path.expanduser("~/.claude/skills/legal-research")]):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import citeform
except ImportError:                                          # degrade, never die
    citeform = None

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MIN_QUOTE_WORDS = 8
# [[FN:<xml id>]] for a numbered footnote reference, [[FN:*]] for a custom-mark
# (author's note) reference, which Word does not number.
FN_PLACEHOLDER = re.compile(r"\[\[FN:(-?\d+|\*)\]\]")
QUOTE_PAT = re.compile(r"[“\"](.+?)[”\"]")  # curly or straight double quotes
# Single-quote quotations (British style, or a draft nesting the other way).
# The opener must follow start-of-text / whitespace / an opening bracket or
# quote, and the closer must precede punctuation, whitespace, a footnote marker
# or the end — so apostrophes ("plaintiff’s", "’90s") never open or close one.
SINGLE_QUOTE_PAT = re.compile(r"(?<![^\s(\[“\"])‘(.+?)’(?=[\s.,;:!?)\]”\"\[]|$)")
# A Bluebook signal that may sit in front of "id." ("See, e.g., id. at 5",
# "Cf. id.", "But see id."). citation_ledger.py imports this so the two scripts
# never disagree about what an Id. note is.
SIGNAL_PREFIX = (r"(?:(?:but\s+)?(?:see|cf\.|compare|accord|contra|e\.g\.)"
                 r"(?:\s+(?:also|generally))?,?(?:\s*e\.g\.,?)?\s+)?")
LEADING_ID = re.compile(SIGNAL_PREFIX + r"id\.", re.IGNORECASE)

# Reporter-citation regex — deliberately loose; the goal is to surface the raw
# cite strings for check_cite.py (CourtListener's lookup does the real parsing),
# not to be an authoritative Bluebook parser. Feed it raw footnote text.
REPORTER_OFFICIAL = (
    r"U\.\s?S\.|S\.\s?Ct\.|L\.\s?Ed\.(?:\s?2d)?|F\.\s?(?:2d|3d|4th|Supp\.(?:\s?[23]d)?|App'?x)?|"
    r"Cal\.(?:\s?(?:2d|3d|4th|5th|App\.))?|N\.\s?[EWY]\.\s?(?:2d|3d)?|S\.\s?[EW]\.\s?(?:2d|3d)?|"
    r"A\.\s?(?:2d|3d)|So\.\s?(?:2d|3d)|P\.\s?(?:2d|3d)|Fed\.\s?Appx\.|B\.\s?R\."
)
# Nominative U.S. Reports volumes cited on their own ("5 Wall. 100"). Kept out
# of the parallel-cite parenthetical pattern below, which must see the OFFICIAL
# reporter there ("4 Wheat. (17 U.S.) 316"), or "17 U.S. (4 Wheat.) 316" would
# read as a second cite "4 Wheat. 316".
REPORTER_NOMINATIVE = r"Dall\.|Cranch|Wheat\.|Pet\.|How\.|Black|Wall\."
REPORTER = REPORTER_OFFICIAL + "|" + REPORTER_NOMINATIVE
# First-series regional reporters are a bare letter ("150 A. 300", "12 P. 34");
# they only count as a cite when not preceded by "Vol."/"No."/"at" and when a
# citation-shaped tail follows, so "Vol. 3 A. 5 (1990)" is not a case.
REPORTER_BARE = r"A\.|P\.|So\."
# Every reporter form a SHORT cite ("Smith, 150 A. at 302") may use.
REPORTER_ANY = REPORTER + "|" + REPORTER_BARE
# Early-Republic cites carry a parallel NOMINATIVE reporter, in either order:
#   "3 U.S. (3 Dall.) 171"      — official first, nominative parenthetical
#   "4 Wheat. (17 U.S.) 316"    — nominative first, official parenthetical
# Neither matched the plain pattern (the parenthetical sits exactly where the
# page number is expected), so Marbury, Hylton and McCulloch were skipped by the
# existence check entirely — silently, since a cite that never matches is never
# reported as unverified. Found 2026-08-10 while building /proofread's
# short-form check, which had the same blind spot.
CASE_CITE = re.compile(
    r"\b\d{1,4}\s+(?:%s)\s+(?:\([^)]{1,24}\)\s+)?\d{1,4}\b" % REPORTER)
CASE_CITE_INVERTED = re.compile(
    r"\b\d{1,4}\s+[A-Z][\w.'’]{0,12}\.?\s+\((\d{1,4})\s+(%s)\)\s+(\d{1,4})\b" % REPORTER_OFFICIAL)
CASE_CITE_BARE = re.compile(
    r"(?<!Vol\.\s)(?<!vol\.\s)(?<!No\.\s)(?<!\bat\s)\b\d{1,4}\s+(?:%s)\s+\d{1,4}\b"
    r"(?=\s*[,(;.]|\s+at\b)" % REPORTER_BARE)
WL_CITE = re.compile(r"\b(?:18|19|20)\d{2}\s+WL\s+\d{3,}\b")
_PARALLEL_PAREN = re.compile(r"\s*\([^)]{1,24}\)\s*")


def normalize_case_cite(s):
    """Drop a parallel-reporter parenthetical so the cite is what CourtListener
    actually looks up: "3 U.S. (3 Dall.) 171" -> "3 U.S. 171"."""
    return _clean(_PARALLEL_PAREN.sub(" ", s))


def find_case_cites(text):
    """Reporter cites in `text`, normalized, both parallel-cite orders."""
    out = {normalize_case_cite(m.group(0)) for m in CASE_CITE.finditer(text)}
    out |= {"%s %s %s" % (m.group(1), m.group(2), m.group(3))
            for m in CASE_CITE_INVERTED.finditer(text)}
    out |= {_clean(m.group(0)) for m in CASE_CITE_BARE.finditer(text)}
    out |= {_clean(m.group(0)) for m in WL_CITE.finditer(text)}
    return sorted(out)
# ---- supra cross-references (seventh review, 2026-12-12) --------------------
# A DETECTOR and a READER, kept apart. The detector is crude on purpose: the word "supra" in any
# case. The reader takes "Name, supra note N" (and "n. N", "nn. N–M", "fn. N", "notes N, M",
# "supra, note N") with the name immediately before it, on the text as a reader sees it (a
# Markdown note through md_render.render_inline, so '*supra*', '*Arbor*' and a link around the
# name change nothing). A reading counts only when it is complete: the number list must end at
# a space, punctuation or the end ('note 2a', 'note 2.1' are not read). A detector hit followed
# within a few words by a note word or a digit that the reader cannot read is 'unread': the
# workflow then declares no whole-draft supra coverage, and the comparison resolves no supra
# complaint (findings_diff.py). "supra Part II", "supra text", "supra at 5" name no note and
# are not note references ('other').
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
# kept for callers that imported them; the reader above replaces them here
SUPRA = re.compile(r"supra\s+note[s]?\s+(\d+)", re.IGNORECASE)
SUPRA_WITH_NAME = re.compile(
    r"([A-Z][A-Za-z'\-]{1,}(?:\s+&\s+[A-Z][A-Za-z'\-]{1,}|\s+[A-Z][A-Za-z'\-]{1,}){0,2}),?\s+"
    r"supra\s+note[s]?\s+(\d+)"
)


_SKIP_SUBTREES = (W + "del", W + "moveFrom")


def iter_nodes(el, include_deleted=False):
    """Depth-first descendants of el in document order, skipping tracked-
    deletion (w:del) and move-source (w:moveFrom) subtrees unless asked: their
    text is gone from the accepted draft, and a moved passage would otherwise
    be read twice. Mirrored in legal-research/citeform.py — the two walkers
    must produce the same text stream or the form layer loses alignment."""
    for child in el:
        if child.tag in _SKIP_SUBTREES and not include_deleted:
            continue
        yield child
        for node in iter_nodes(child, include_deleted):
            yield node


def is_custom_mark(ref):
    """True for a footnote reference Word does NOT number (an author's note
    marked *, †): w:customMarkFollows="1"; the mark glyph is the run's text."""
    return (ref.get(W + "customMarkFollows") or "").lower() in ("1", "true", "on")


def custom_mark_label(run):
    return _clean("".join(t.text or "" for t in run.findall(W + "t"))) or "*"


def runs_text(el, include_deleted=False):
    """Concatenate w:t text under el, skipping tracked-deletion and move-source
    subtrees unless asked; footnote reference marks become [[FN:id]]
    placeholders ([[FN:*]] for a custom-mark author's note) so body order and
    quote->footnote pairing survive the flattening. Line/page breaks and tabs
    become a space, a non-breaking hyphen a hyphen, so words never fuse."""
    out = []
    consumed = set()
    for node in iter_nodes(el, include_deleted):
        if node.tag == W + "r":
            ref = node.find(W + "footnoteReference")
            if ref is not None and is_custom_mark(ref):
                for t in node.findall(W + "t"):   # the mark glyph, not text
                    consumed.add(id(t))
            continue
        if node.tag in (W + "t", W + "delText"):
            if id(node) not in consumed:
                out.append(node.text or "")
        elif node.tag == W + "footnoteReference":
            out.append("[[FN:*]]" if is_custom_mark(node)
                       else "[[FN:%s]]" % node.get(W + "id"))
        elif node.tag in (W + "tab", W + "br", W + "cr"):
            out.append(" ")
        elif node.tag == W + "noBreakHyphen":
            out.append("-")
    return "".join(out)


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
_SENT_SPLIT = re.compile(r"(?<=[.!?])([\)\"”]?(?:\[\[FN:[^\]]+\]\])*)\s+(?=[\"“\[A-Z0-9])")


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


def sentence_span(para, qstart, qend):
    """(start, end) of the sentence(s) of `para` overlapping [qstart, qend)."""
    spans = sentence_spans(para)
    hit = [(s, e) for (s, e) in spans if s < qend and e > qstart]
    if not hit:
        return max(0, qstart - 240), min(len(para), qend + 120)
    return hit[0][0], hit[-1][1]


def surrounding_sentence(para, qstart, qend):
    """The sentence(s) of `para` overlapping the quote span [qstart, qend),
    with [[FN:id]] placeholders stripped. Captures the draft's own framing verb
    (e.g. "has encouraged state courts to '...'") that lives in the same
    sentence as the quote."""
    s, e = sentence_span(para, qstart, qend)
    return _clean(FN_PLACEHOLDER.sub("", para[s:e]))


def pair_footnote(para, sent, qstart, qend):
    """(xml id, basis) of the footnote a quote hangs on: the first marker after
    the quote's END inside its sentence ("sentence-after"); else the last marker
    BEFORE the quote inside the sentence ("As Smith argued,[n] ‘…’",
    "sentence-before"); else the same two searches over the whole paragraph
    ("paragraph-after" / "paragraph-before" — a GUESS the downstream resolver
    must treat as such, since the note may support a different sentence); else
    (None, None). A marker inside the quote is reported separately
    (footnotes_in_quote), never as the supporting note — it usually supports
    the first half only."""
    s, e = sent
    m = FN_PLACEHOLDER.search(para, qend, e)
    if m:
        return m.group(1), "sentence-after"
    before = None
    for m in FN_PLACEHOLDER.finditer(para, s, qstart):
        before = m
    if before:
        return before.group(1), "sentence-before"
    m = FN_PLACEHOLDER.search(para, qend)
    if m:
        return m.group(1), "paragraph-after"
    before = None
    for m in FN_PLACEHOLDER.finditer(para, 0, qstart):
        before = m
    if before:
        return before.group(1), "paragraph-before"
    return None, None


# ---- footnote cross-reference pre-parse -------------------------------------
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
        if after:
            notes = [int(n) for n in re.findall(r"\d{1,5}", after.group(1))]
            name = _claimed_name(prefix)
            out.append({"name": name, "notes": notes, "read": "read" if name else "unnamed", "start": m.start()})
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
                authors |= {_surname(w) for w in re.split(r"[\s&]+", segs[0]) if _surname(w)}
                if len(segs) > 1:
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
            or any(sh[:len(claimed)] == claimed or sh[0] == first for sh in shorts))


# Bluebook introductory signals that can sit in front of an author name and must
# not be mistaken for it when checking a supra target.
_SIGNALS = {"see", "cf", "but", "accord", "compare", "contra", "eg", "also",
            "and", "e.g", "id", "in", "of"}


def _name_key(name):
    """Leading author surname of a 'supra' antecedent, signals stripped."""
    toks = re.split(r"\s+", name.split("&")[0].strip())
    while toks and _surname(toks[0]) in _SIGNALS:
        toks.pop(0)
    return _surname(toks[0]) if toks else ""


def parse_refs(text, shown=None):
    """Deterministic cross-reference pre-parse of one footnote's text: whether
    it opens with 'Id.', and each 'supra note N' with the name it claims. `shown` is
    the note as a reader sees it (a Markdown note without its inline markup, seventh
    review); the Id. and supra readers read that, the case-cite reader the text."""
    shown = text if shown is None else shown
    body = re.sub(r"^\s*\.?\s*", "", shown)  # strip Word's leading ". "
    leading_id = bool(LEADING_ID.match(body))
    refs = read_supras(shown)
    supra = [{"name": r["name"], "note": r["notes"][0]} for r in refs if r["read"] in ("read", "unnamed")]
    return {"leading_id": leading_id, "supra": supra, "supra_refs": refs,
            "cases": find_case_cites(text)}


# ---- .docx parsing ----------------------------------------------------------
def _load_xml(source, member):
    """Read an XML member from a .docx (zip) or an unzipped directory."""
    if isinstance(source, zipfile.ZipFile):
        with source.open(member) as f:
            return ET.parse(f).getroot()
    return ET.parse(source + "/" + member).getroot()


def _load_footnotes(source):
    """The footnotes part, or an empty one when the file has none.

    A document with no footnotes may carry no word/footnotes.xml at all (a
    brief that cites in its text, a file saved by a program other than Word).
    That is an ordinary draft, not a broken one; the body is still read. A
    part that is present and unreadable still raises.
    """
    try:
        return _load_xml(source, "word/footnotes.xml")
    except (KeyError, FileNotFoundError):
        return ET.Element(W + "footnotes")


def parse_footnotes_xml(root):
    """{xml_id: full_text} for every real footnote (separators skipped)."""
    notes = {}
    for fn in root.findall(W + "footnote"):
        if fn.get(W + "type") in ("separator", "continuationSeparator", "continuationNotice"):
            continue
        fid = fn.get(W + "id")
        # iter(), not findall(): a footnote wrapped in w:sdt (content control)
        # has no direct w:p children and read as empty.
        text = " ".join(runs_text(p) for p in fn.iter(W + "p"))
        notes[fid] = _clean(text)
    return notes


_BLOCK_STYLE = re.compile(r"quot|block|extract", re.IGNORECASE)


def is_block_quote(p):
    """A paragraph that prints as a block quotation: a quote-ish paragraph
    style, or direct indentation on BOTH sides (>= 0.5in left, >= 0.25in
    right) with no list numbering. Such paragraphs carry no quotation marks,
    so QUOTE_PAT never saw them and the longest quotes went unchecked."""
    ppr = p.find(W + "pPr")
    if ppr is None:
        return False
    st = ppr.find(W + "pStyle")
    if st is not None and _BLOCK_STYLE.search(st.get(W + "val") or ""):
        return True
    if ppr.find(W + "numPr") is not None:
        return False
    ind = ppr.find(W + "ind")
    if ind is None:
        return False

    def twips(*attrs):
        for a in attrs:
            try:
                return int(ind.get(W + a) or 0)
            except ValueError:
                continue
        return 0
    return twips("left", "start") >= 720 and twips("right", "end") >= 360


def parse_body_xml(root):
    """Body paragraphs (flattened, with [[FN:id]] marks) and the ORDER of
    footnote reference ids as they appear in the body — the source of truth for
    rendered footnote numbering."""
    paras = []
    order = []
    extra = {"deleted_footnote_ids": [], "custom_marks": {}, "block_paras": set()}
    has_ins = root.find(".//" + W + "ins") is not None
    has_del = root.find(".//" + W + "del") is not None
    seen_deleted = set()
    for d in list(root.iter(W + "del")) + list(root.iter(W + "moveFrom")):
        for ref in d.iter(W + "footnoteReference"):
            fid = ref.get(W + "id")
            if fid not in seen_deleted:
                seen_deleted.add(fid)
                extra["deleted_footnote_ids"].append(fid)
    for p in root.iter(W + "p"):
        t = _clean(runs_text(p))
        if t:
            if is_block_quote(p):
                extra["block_paras"].add(len(paras))
            paras.append(t)
        for node in iter_nodes(p):
            if node.tag != W + "r":
                continue
            ref = node.find(W + "footnoteReference")
            if ref is None:
                continue
            if is_custom_mark(ref):
                extra["custom_marks"][ref.get(W + "id")] = custom_mark_label(node)
            else:
                order.append(ref.get(W + "id"))
    return paras, order, has_ins, has_del, extra


def count_endnotes(source):
    """Real endnotes in word/endnotes.xml (separators excluded), or 0."""
    try:
        root = _load_xml(source, "word/endnotes.xml")
    except (KeyError, OSError, ET.ParseError):
        return 0
    return sum(1 for e in root.findall(W + "endnote") if e.get(W + "type") is None)


def build_number_map(order):
    """id -> rendered number (1-based), from first appearance in body order."""
    id2num, n = {}, 0
    for fid in order:
        if fid not in id2num:
            n += 1
            id2num[fid] = n
    return id2num


# ---- markdown / plain-text fallback -----------------------------------------
MD_FN_DEF = re.compile(r"^\s*\[\^([0-9A-Za-z]+)\]:\s*(.*)$")
MD_FN_REF = re.compile(r"\[\^([0-9A-Za-z]+)\]")


def parse_markdown(path):
    """Pandoc-style footnotes: [^id] inline refs, [^id]: definition lines.
    Rendered numbering follows inline-reference order in the body."""
    with open(path, encoding="utf-8") as f:
        lines = f.readlines()
    defs, body_lines = {}, []
    cur = None
    for ln in lines:
        m = MD_FN_DEF.match(ln)
        if m:
            cur = m.group(1)
            defs[cur] = m.group(2).strip()
        elif cur and (ln.startswith("    ") or ln.startswith("\t")):
            defs[cur] += " " + ln.strip()  # continuation line
        else:
            cur = None
            body_lines.append(ln.rstrip("\n"))
    body = "\n".join(body_lines)
    order = [m.group(1) for m in MD_FN_REF.finditer(body)]
    # rewrite refs to the [[FN:id]] placeholder convention, then paragraph-split
    body = MD_FN_REF.sub(lambda m: "[[FN:%s]]" % m.group(1), body)
    paras, block = [], set()
    for chunk in re.split(r"\n\s*\n", body):
        if chunk.lstrip().startswith(">"):        # markdown block quote
            chunk = re.sub(r"^\s*>\s?", "", chunk, flags=re.M)
            if _clean(chunk):
                block.add(len(paras))
        if _clean(chunk):
            paras.append(_clean(chunk))
    notes = {k: _clean(v) for k, v in defs.items()}
    return notes, paras, order, False, False, {"block_paras": block}


# ---- quote extraction -------------------------------------------------------
def _num(id2num, fid):
    return id2num.get(fid) if fid and fid != "*" else None


def quote_matches(text):
    """(start, end, inner_text, marks) for every double- or single-quoted
    span of >= MIN_QUOTE_WORDS words; a single-quote span nested inside a
    double-quoted one is the inner quotation, not a separate quote."""
    found = []
    for m in QUOTE_PAT.finditer(text):
        found.append((m.start(), m.end(), m.group(1), "double"))
    for m in SINGLE_QUOTE_PAT.finditer(text):
        if any(a <= m.start() and m.end() <= b for a, b, _, _ in found):
            continue
        found.append((m.start(), m.end(), m.group(1), "single"))
    found.sort()
    return [(a, b, q, k) for a, b, q, k in found
            if len(_clean(FN_PLACEHOLDER.sub("", q)).split()) >= MIN_QUOTE_WORDS]


def _strip_wrapping_quotes(q):
    if len(q) >= 2 and q[0] in "“\"‘" and q[-1] in "”\"’":
        return q[1:-1].strip()
    return q


def find_body_quotes(paras, id2num, block_paras=()):
    """Quotations >= MIN_QUOTE_WORDS words, each with the rendered number of the
    footnote it hangs on and the full surrounding body sentence. Block-quote
    paragraphs are one quotation each (block_quote: true), framed by the last
    sentence of the preceding paragraph and pinned to the block's last marker."""
    quotes = []
    for i, para in enumerate(paras):
        if i in block_paras:
            clean_q = _strip_wrapping_quotes(_clean(FN_PLACEHOLDER.sub("", para)))
            if len(clean_q.split()) < MIN_QUOTE_WORDS:
                continue
            marks = [m.group(1) for m in FN_PLACEHOLDER.finditer(para)]
            framing = ""
            if i > 0:
                s, e = sentence_spans(paras[i - 1])[-1]
                framing = _clean(FN_PLACEHOLDER.sub("", paras[i - 1][s:e]))
            fid = marks[-1] if marks else None
            quotes.append({
                "para": i,
                "quote": clean_q,
                "sentence": framing,
                "footnote": _num(id2num, fid),
                "footnote_basis": "block-last-marker" if fid else None,
                "footnote_xml_id": fid if fid != "*" else None,
                "footnotes_in_quote": [n for n in (_num(id2num, x) for x in marks[:-1]) if n],
                "block_quote": True,
                "quote_marks": "none",
            })
            continue
        for qs, qe, raw, marks_kind in quote_matches(para):
            clean_q = _clean(FN_PLACEHOLDER.sub("", raw))
            sent = sentence_span(para, qs, qe)
            fid, basis = pair_footnote(para, sent, qs, qe)
            inside = [m.group(1) for m in FN_PLACEHOLDER.finditer(raw)]
            quotes.append({
                "para": i,
                "quote": clean_q,
                "sentence": _clean(FN_PLACEHOLDER.sub("", para[sent[0]:sent[1]])),
                "footnote": _num(id2num, fid),
                "footnote_basis": basis,
                "footnote_xml_id": fid if fid != "*" else None,
                "footnotes_in_quote": [n for n in (_num(id2num, x) for x in inside) if n],
                "block_quote": False,
                "quote_marks": marks_kind,
            })
    return quotes


def find_footnote_quotes(notes_by_num):
    quotes = []
    for num, text in notes_by_num.items():
        for _, _, raw, marks_kind in quote_matches(text):
            quotes.append({"footnote": num, "quote": _clean(raw), "quote_marks": marks_kind})
    return quotes


# ---- footnote anchors (the proposition a footnote is asked to support) -----
# Added for the opt-in proposition-support pass (2026-10-24). A quotation
# already carries its body sentence; an UNQUOTED footnote carried nothing, so
# no agent could be asked whether the cite supports the sentence it hangs on.
# Unlike the quote -> footnote pairing, this is exact: the marker sits inside
# the sentence, so there is nothing to guess. The one open question — how much
# of the surrounding text the note supports — is recorded as `position`
# (a mid-sentence marker usually supports the clause before it, which is
# emitted separately as `clause`) and left to the reader.
def footnote_anchors(paras, id2num, block_paras=()):
    """{rendered number: anchor dict} for every numbered marker in the body."""
    out = {}
    for pi, para in enumerate(paras):
        spans = sentence_spans(para)
        for m in FN_PLACEHOLDER.finditer(para):
            num = _num(id2num, m.group(1))
            if num is None or num in out:
                continue
            idx = next((k for k, (s, e) in enumerate(spans) if s <= m.start() < e), None)
            if idx is None:
                s, e, prev = 0, len(para), ""
            else:
                s, e = spans[idx]
                prev = ""
                if idx > 0:
                    ps, pe = spans[idx - 1]
                    prev = _clean(FN_PLACEHOLDER.sub("", para[ps:pe]))
                elif pi > 0:
                    ls, le = sentence_spans(paras[pi - 1])[-1]
                    prev = _clean(FN_PLACEHOLDER.sub("", paras[pi - 1][ls:le]))
            tail = FN_PLACEHOLDER.sub("", para[m.end():e])
            mid = bool(re.search(r"\w", tail))
            out[num] = {
                "para": pi,
                "sentence": _clean(FN_PLACEHOLDER.sub("", para[s:e])),
                "previous": prev,
                "clause": _clean(FN_PLACEHOLDER.sub("", para[s:m.start()])) if mid else "",
                "position": "mid-sentence" if mid else "sentence-end",
                "paragraph_end": idx is None or idx == len(spans) - 1,
                "block_quote": pi in block_paras,
            }
    return out


# ---- Bluebook FORM layer (typeface + short forms) ---------------------------
# Scope-lock lifted by the user 2026-08-10 ("undo the lock insofar as it's stopping
# you from checking obvious stuff"). These run off the SAME shared module
# /proofread uses, so the two skills can never disagree about a rule.
#
# Deliberately additive: this does NOT touch the existing text-extraction path.
# Formatting spans are computed in a second pass and accepted only when the text
# they were built from matches the text the validated parser already produced —
# a footnote that fails that check simply gets no typeface analysis rather than
# risking misaligned offsets against a pipeline that took three runs to calibrate.
# Rules of the table-driven checks in citeform (court parentheticals, case names,
# months, statutes and constitutions, pages/notes/sections, history phrases,
# judges); the workflow reports them as one "citation form" group.
CITATION_FORM_RULES = ("cite-court-paren", "cite-case-abbrev", "cite-case-name",
                       "cite-month-abbrev", "cite-statute", "cite-constitution",
                       "cite-subdivision", "cite-history", "cite-judge")


def form_layer(src, notes_by_id, notes_by_num, paras, id2num, out_path):
    empty = {"available": False, "findings": [], "conventions": [],
             "case_name_candidates": [], "case_name_counts": {},
             "fulltext_fmt": None, "aligned": 0, "unaligned": 0,
             "short_form_truncated": False}
    if citeform is None:
        return empty
    # short forms need no formatting at all — they work on any input, including
    # the markdown fallback path. (seventh review) A Markdown note is linted as a
    # reader sees it, so emphasis or a link around a case name changes nothing.
    if src.lower().endswith((".md", ".markdown")):
        notes_by_num = {n: _clean(md_render.render_inline(t)) for n, t in notes_by_num.items()}
    stats = {}
    try:
        findings = list(citeform.short_form_lint(notes_by_num, stats=stats))
    except TypeError:                                  # older citeform
        findings = list(citeform.short_form_lint(notes_by_num))
    empty["short_form_truncated"] = bool(stats.get("truncated"))
    # Table-driven citation form (2026-12-18): court-and-date parentheticals, case
    # names in citation clauses, months in citation dates, from the Bluebook tables
    # in legal-research/bluebook_tables.json. Plain text, so every input gets it.
    table_conventions = []
    if hasattr(citeform, "citation_form_lint_doc"):          # older citeform
        table_findings, table_conventions = citeform.citation_form_lint_doc(notes_by_num)
        findings += table_findings
    empty["conventions"] = list(table_conventions)
    if src.lower().endswith((".md", ".markdown", ".txt")):
        empty["findings"] = findings
        return empty

    try:
        if src.lower().endswith(".docx"):
            zf = zipfile.ZipFile(src)
            fn_root, body_root, ssrc = (_load_footnotes(zf),
                                        _load_xml(zf, "word/document.xml"), zf)
        else:
            fn_root, body_root, ssrc = (_load_footnotes(src),
                                        _load_xml(src, "word/document.xml"), src)
        styles = citeform.parse_styles(_load_xml(ssrc, "word/styles.xml"))
    except (KeyError, OSError, ET.ParseError, zipfile.BadZipFile):
        empty["findings"] = findings
        return empty

    def pstyle(p):
        ppr = p.find(W + "pPr")
        st = ppr.find(W + "pStyle") if ppr is not None else None
        return st.get(W + "val") if st is not None else ""

    # (2026-12-29) a single roman character between two italic stretches stays roman, as in the
    # Codex packages; an older citeform without the function joins it as before
    clean_typeface = getattr(citeform, "clean_typeface_spans", citeform.clean_spans)
    aligned = unaligned = 0
    note_spans, note_marked = {}, {}
    for fn in fn_root.findall(W + "footnote"):
        if fn.get(W + "type") in ("separator", "continuationSeparator", "continuationNotice"):
            continue
        fid = fn.get(W + "id")
        spans = []
        for i, p in enumerate(fn.iter(W + "p")):   # iter: sdt-wrapped notes too
            if i:
                spans.append((" ", frozenset()))
            spans += citeform.runs_spans(p, styles, pstyle(p))
        text, sp = clean_typeface(spans)
        if text != notes_by_id.get(fid):
            unaligned += 1
            continue
        aligned += 1
        note_spans[fid] = sp
        note_marked[fid] = citeform.render_marked(text, sp)

    para_spans, para_marked, pdisplay = {}, {}, {}
    idx = 0
    unaligned_paras = 0
    for p in body_root.iter(W + "p"):
        text, sp = clean_typeface(citeform.runs_spans(p, styles, pstyle(p)))
        if not text:
            continue
        if idx < len(paras) and text == paras[idx]:
            para_spans[idx] = sp
            para_marked[idx] = citeform.render_marked(text, sp)
            if citeform.prop_ratio(sp, 0, len(text), "caps") >= 0.8:
                pdisplay[idx] = "ALL CAPS"
        else:
            # (seventh review) counted: a paragraph whose typeface was not read is not checked,
            # so the workflow cannot claim whole-draft form coverage
            unaligned_paras += 1
        idx += 1

    # re-key by RENDERED footnote number, using the authoritative body-order map
    num2id = {n: f for f, n in id2num.items()}
    nspans = {n: note_spans[f] for n, f in num2id.items() if f in note_spans}

    for num in sorted(nspans):
        findings += citeform.typeface_lint(
            notes_by_num[num], nspans[num], {"where": "footnote", "note": num}, True)
    for i in sorted(para_spans):
        if i in pdisplay:
            continue
        findings += citeform.typeface_lint(
            paras[i], para_spans[i], {"where": "body", "para": i}, False)

    pseudo = [{"id": i, "text": paras[i], "heading": None} for i in sorted(para_spans)]
    cands, conventions, counts = citeform.case_name_typeface(
        pseudo, {n: notes_by_num[n] for n in nspans}, para_spans, nspans)
    conventions += table_conventions

    # Space after § and ¶ (2026-11-26): a non-breaking space ties the symbol to its
    # number. Read from the runs, because every text view here turns U+00A0 into an
    # ordinary space; one convention row with counts, never a finding per symbol.
    symbol_spacing = None
    if hasattr(citeform, "symbol_space_hits"):               # older citeform
        body_fields, note_fields = (citeform.symbol_space_state() for _ in range(2))
        located = [("", h) for p in body_root.iter(W + "p")
                   for h in citeform.symbol_space_hits([p], body_fields)]
        by_note = {}
        for fn in fn_root.findall(W + "footnote"):           # every note: fields span them
            hits = citeform.symbol_space_hits(list(fn.iter(W + "p")), note_fields)
            if fn.get(W + "id") in id2num:
                by_note[id2num[fn.get(W + "id")]] = hits
        located += [("note %s" % n, h) for n in sorted(by_note) for h in by_note[n]]
        symbol_spacing, row = citeform.symbol_space_convention(located)
        if row:
            conventions.append(row)

    fmt_path = os.path.join(os.path.dirname(os.path.abspath(out_path or ".")),
                            "fulltext_fmt.txt")
    lines = []
    for i in sorted(para_marked):
        lines.append("[¶%d] %s%s" % (i, "(displays ALL CAPS) " if i in pdisplay else "",
                                     para_marked[i]))
    lines += ["", "===== FOOTNOTES ====="]
    for num in sorted(num2id):
        if num2id[num] in note_marked:
            lines.append("[n.%d] %s" % (num, note_marked[num2id[num]]))
    try:
        with open(fmt_path, "w", encoding="utf-8") as f:
            f.write("\n\n".join(lines))
    except OSError:
        fmt_path = None

    return {"available": True, "findings": findings, "conventions": conventions,
            "case_name_candidates": cands, "case_name_counts": counts,
            "fulltext_fmt": fmt_path, "aligned": aligned, "unaligned": unaligned,
            "unaligned_paras": unaligned_paras,
            "short_form_truncated": bool(stats.get("truncated")),
            "symbol_spacing": symbol_spacing,
            "markup": "<i>italic</i>, <sc>small caps</sc>, <caps>prints all caps</caps>",
            "all_caps_paragraphs": sorted(pdisplay)}


def main(argv):
    if not argv:
        print("usage: extract_cites.py <draft.docx|dir|draft.md> [out.json]",
              file=sys.stderr)
        return 2
    src = argv[0]
    out_path = argv[1] if len(argv) > 1 else None

    warnings = []
    endnote_count = 0
    if src.lower().endswith((".md", ".markdown", ".txt")):
        notes_by_id, paras, order, has_ins, has_del, extra = parse_markdown(src)
        # markdown ids ARE the rendered labels; number by body order
        id2num = build_number_map(order)
    else:
        zsrc = zipfile.ZipFile(src) if src.lower().endswith(".docx") else src
        fn_root = _load_footnotes(zsrc)
        body_root = _load_xml(zsrc, "word/document.xml")
        endnote_count = count_endnotes(zsrc)
        notes_by_id = parse_footnotes_xml(fn_root)
        paras, order, has_ins, has_del, extra = parse_body_xml(body_root)
        # tracked changes inside the footnotes count too
        has_ins = has_ins or fn_root.find(".//" + W + "ins") is not None
        has_del = has_del or fn_root.find(".//" + W + "del") is not None
        id2num = build_number_map(order)
        # a marker in the body whose note the file does not hold: it takes a
        # number, so say so, or the notes after it look misnumbered
        missing_ids = [fid for fid in id2num if fid not in notes_by_id]
        if missing_ids:
            warnings.append("%d footnote reference(s) in the body point to a note the "
                            "file does not hold (xml ids %s) -- each still takes a "
                            "number, and its citations were NOT read"
                            % (len(missing_ids), ", ".join(missing_ids)))
    deleted_ids = extra.get("deleted_footnote_ids", [])
    custom_marks = extra.get("custom_marks", {})
    if endnote_count:
        warnings.append("ENDNOTES NOT CHECKED: word/endnotes.xml holds %d real endnote(s); "
                        "this extractor reads footnotes only — convert endnotes to "
                        "footnotes (or check them by hand) before relying on this run"
                        % endnote_count)
    if deleted_ids:
        warnings.append("%d footnote reference(s) are tracked deletions and were NOT "
                        "numbered (ids %s); numbering follows the accepted draft"
                        % (len(deleted_ids), ", ".join(deleted_ids)))

    # Re-key footnotes by rendered number; keep the xml id for traceability.
    notes = {}
    custom_notes = []
    unreferenced = []
    empty_ids = []
    is_md = src.lower().endswith((".md", ".markdown"))
    # (seventh review) a Markdown note as a reader sees it: the Id. and supra readers and the
    # broken-supra check read this, so '*supra*' or a link around the name changes nothing; the
    # note's `text` stays as written (its links' addresses included) for everything else
    shown_by_id = {fid: (_clean(md_render.render_inline(t)) if is_md else t) for fid, t in notes_by_id.items()}
    refs_by_num = {}
    for fid, text in notes_by_id.items():
        num = id2num.get(fid)
        refs = parse_refs(text, shown_by_id[fid])
        if num is not None:
            refs_by_num[num] = refs
        if num is None:
            if fid in custom_marks:
                custom_notes.append({"number": None, "xml_id": fid,
                                     "custom_mark": custom_marks[fid], "text": text,
                                     "leading_id": refs["leading_id"],
                                     "supra": refs["supra"], "case_cites": refs["cases"]})
            elif fid not in deleted_ids:
                unreferenced.append(fid)   # defined but never referenced in the body
            continue
        if not text.strip(". "):
            empty_ids.append(fid)
        notes[str(num)] = {
            "number": num,
            "xml_id": fid,
            "text": text,
            "leading_id": refs["leading_id"],
            "supra": refs["supra"],
            "case_cites": refs["cases"],
        }
    if empty_ids:
        warnings.append("%d referenced footnote(s) extracted to EMPTY text (xml ids %s) — "
                        "check for unusual markup (fields, text boxes)"
                        % (len(empty_ids), ", ".join(empty_ids)))
    if unreferenced:
        warnings.append("%d footnote(s) defined in footnotes.xml but never referenced "
                        "in the body (xml ids %s) — not numbered, not checked"
                        % (len(unreferenced), ", ".join(unreferenced)))
    notes_by_num = {int(k): v["text"] for k, v in notes.items()}

    # The body sentence each footnote marker sits in — the proposition an
    # unquoted cite is asked to support (prepare_support_units.py reads it).
    anchors = footnote_anchors(paras, id2num, extra.get("block_paras", set()))
    for k, v in notes.items():
        v["anchor"] = anchors.get(int(k))
    no_anchor = [k for k, v in notes.items() if v["anchor"] is None]
    if no_anchor:
        warnings.append("%d numbered footnote(s) have no body anchor sentence (marker not "
                        "found in a body paragraph): n.%s" % (len(no_anchor), ", n.".join(no_anchor)))

    body_quotes = find_body_quotes(paras, id2num, extra.get("block_paras", set()))
    footnote_quotes = find_footnote_quotes(notes_by_num)

    # Deterministic broken-supra pass: a "Name, supra note N" whose target note
    # N does not name Name as its author or title (supra_names_target) is a
    # renumbering break (the classic post-edit error). Report candidates; the
    # report stage confirms. (seventh review) Every supra reference detected is
    # also listed in supra_refs with what was found: 'right' (read, and a listed
    # target names it), 'broken', 'unnamed' (no name to check), 'unread' (could
    # not be read: no coverage can be claimed for it) or 'other' (names no note).
    # The workflow exports the 'right' ones as the positive evidence that lets
    # the findings comparison resolve an earlier supra complaint.
    shown_by_num = {id2num[f]: t for f, t in shown_by_id.items() if f in id2num}
    supra_problems, supra_refs = [], []
    for num in sorted(refs_by_num):
        for r in refs_by_num[num]["supra_refs"]:
            entry = {"footnote": num, "name": r["name"], "notes": r["notes"], "status": r["read"]}
            if r["read"] == "read":
                right = any(supra_names_target(r["name"], shown_by_num.get(n, "")) for n in r["notes"])
                entry["status"] = "right" if right else "broken"
                if not right:
                    tgt = notes_by_num.get(r["notes"][0], "")
                    supra_problems.append({
                        "footnote": num,
                        "claims": r["name"],
                        "supra_note": r["notes"][0],
                        "target_has_name": False,
                        "target_excerpt": tgt[:160],
                        "target_text": tgt,
                    })
            if r.get("context"):
                entry["context"] = r["context"]
            supra_refs.append(entry)

    form = form_layer(src, notes_by_id, notes_by_num, paras, id2num, out_path)

    data = {
        "source": src,
        "form_checks": form,
        "footnote_count": len(notes),
        "body_quote_count": len(body_quotes),
        "footnote_quote_count": len(footnote_quotes),
        "unique_case_cites": sorted({c for v in notes.values() for c in v["case_cites"]}),
        "tracked_insertions": has_ins,
        "tracked_deletions": has_del,
        "deleted_footnote_ids": deleted_ids,
        "unreferenced_footnote_ids": unreferenced,
        "empty_footnote_ids": empty_ids,
        "custom_mark_footnotes": custom_notes,
        "endnote_count": endnote_count,
        "block_quote_count": sum(1 for q in body_quotes if q.get("block_quote")),
        "warnings": warnings,
        "supra_problem_candidates": supra_problems,
        "supra_refs": supra_refs,
        "footnotes": notes,
        "body_quotes": body_quotes,
        "footnote_quotes": footnote_quotes,
    }
    payload = json.dumps(data, ensure_ascii=False, indent=1)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(payload)
    summary = {k: data[k] for k in (
        "footnote_count", "body_quote_count", "footnote_quote_count",
        "block_quote_count", "tracked_insertions", "tracked_deletions",
        "deleted_footnote_ids", "unreferenced_footnote_ids", "empty_footnote_ids",
        "endnote_count", "warnings")}
    summary["custom_mark_footnotes"] = len(custom_notes)
    summary["footnotes_without_anchor"] = len(no_anchor)
    summary["unique_case_cite_count"] = len(data["unique_case_cites"])
    summary["supra_problem_candidates"] = len(supra_problems)
    summary["supra_refs"] = len(supra_refs)
    summary["supra_refs_unread"] = sum(1 for r in supra_refs if r["status"] == "unread")
    summary["form_findings"] = len(form["findings"])
    summary["form_short_form"] = sum(
        1 for f in form["findings"] if f["rule"] == "cite-short-form")
    summary["form_typeface"] = sum(
        1 for f in form["findings"] if f["rule"].startswith("fmt-"))
    summary["form_citation"] = sum(
        1 for f in form["findings"] if f["rule"] in CITATION_FORM_RULES)
    summary["formatting_available"] = form["available"]
    summary["case_name_candidates"] = len(form["case_name_candidates"])
    if form["available"] and form["unaligned"]:
        summary["formatting_unaligned_footnotes"] = form["unaligned"]
    if form.get("short_form_truncated"):
        summary["form_short_form_truncated"] = True
    if form.get("symbol_spacing"):
        summary["symbols_with_ordinary_space"] = form["symbol_spacing"]["ordinary"]
        summary["symbols_with_ordinary_space_in_fields"] = form["symbol_spacing"]["ordinary_in_fields"]
    for w in warnings:
        print("WARNING: " + w, file=sys.stderr)
    print(json.dumps(summary, indent=2))
    if not out_path:
        print(payload)
    return 0


if __name__ == "__main__":
    from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    use_utf8()
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Shared citation-FORM library for /proofread and /cite-check.

Everything here is decidable from the draft alone — no external source, no
network. That is the line it sits on: `/cite-check` verifies citations against
real sources, `/proofread` reads the prose, and both of them need these checks,
so the code lives once, here, next to the other shared machinery
(`check_cite.py`, `fetch_page.py`, `md2docx.py`).

Two layers:

  * a .docx RUN-FORMATTING reader — `w:i` / `w:smallCaps` / `w:caps` resolved
    through character styles AND paragraph styles, with `w:basedOn` inheritance,
    producing a tagged parallel text (<i>…</i>, <sc>…</sc>, <caps>…</caps>)
    whose span offsets survive whitespace collapse and footnote-marker rewriting;
  * the FORM checks built on it — Bluebook typeface (R. 2.1(a)) and short forms
    (R. 10.9 for cases, R. 4.2 for secondary sources).

The rules as applied, with worked examples, are in
`bluebook-typeface-and-short-forms.md` next to this file.

Calibrated 2026-08-10 against two real drafts; see /proofread's NOTES.md for the
false-positive classes that shaped each rule. Stdlib only, importable from any
sibling skill in the plugin:

    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "legal-research"))
    import citeform
"""
import json
import os
import re
import zipfile
from xml.etree import ElementTree as ET
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
FN_PLACEHOLDER = re.compile(r"\[\[FN:(-?\d+|\*)\]\]")

def _clean(s):
    return re.sub(r"\s+", " ", s or "").strip()

def _ctx(text, start, end, pad=45):
    s = max(0, start - pad)
    e = min(len(text), end + pad)
    frag = text[s:e]
    if s > 0:
        frag = "…" + frag
    if e < len(text):
        frag = frag + "…"
    return frag

# ---- .docx parsing (same approach as cite-check/extract_cites.py) ------------
# Text extraction goes through runs_spans() + clean_spans() below rather than a
# plain w:t walk, so the plain text and the formatted view are produced from one
# pass and share offsets by construction.
def _load_xml(source, member):
    if isinstance(source, zipfile.ZipFile):
        with source.open(member) as f:
            return ET.parse(f).getroot()
    return ET.parse(source + "/" + member).getroot()

# ---- run-level formatting (.docx only) ---------------------------------------
# Word carries italics / small caps / all-caps as run properties that may be set
# on the run itself (w:rPr), on a character style the run names (w:rStyle), or on
# the PARAGRAPH's style. Resolving all three is what makes typeface checkable —
# and it is the only way to know that a Part header stored as the mixed-case text
# "understanding temporalism" actually prints as ALL CAPS because the Heading1
# style carries <w:caps/>. Without it, proofers waste findings second-guessing
# the capitalization of words the reader never sees in that case.
FMT_PROPS = ("i", "smallCaps", "caps")
_FMT_TAG = {"i": "i", "smallCaps": "sc", "caps": "caps"}
TAG_RE = re.compile(r"</?(?:i|sc|caps)>")


def strip_tags(s):
    return TAG_RE.sub("", s or "")


def _toggle(rpr, name):
    """Word toggle property: <w:i/> = on, <w:i w:val="0"/> = off, absent = inherit."""
    if rpr is None:
        return None
    el = rpr.find(W + name)
    if el is None:
        return None
    v = el.get(W + "val")
    return True if v is None else v not in ("0", "false", "off")


def parse_styles(root):
    """{styleId: {prop: bool|None}} with w:basedOn inheritance resolved."""
    raw = {}
    for st in root.findall(W + "style"):
        sid = st.get(W + "styleId")
        if not sid:
            continue
        based = st.find(W + "basedOn")
        raw[sid] = (based.get(W + "val") if based is not None else None,
                    {p: _toggle(st.find(W + "rPr"), p) for p in FMT_PROPS})
    out = {}

    def resolve(sid, seen):
        if sid in out:
            return out[sid]
        if sid not in raw or sid in seen:
            return {p: None for p in FMT_PROPS}
        base_id, own = raw[sid]
        props = dict(resolve(base_id, seen | {sid})) if base_id else \
            {p: None for p in FMT_PROPS}
        for p, v in own.items():
            if v is not None:
                props[p] = v
        out[sid] = props
        return props

    for sid in list(raw):
        resolve(sid, set())
    return out


_SKIP_SUBTREES = (W + "del", W + "moveFrom")


def iter_nodes(el, include_deleted=False):
    """Depth-first descendants in document order, skipping tracked-deletion
    (w:del) and move-source (w:moveFrom) subtrees. MUST stay identical to
    cite-check/extract_cites.py's iter_nodes: the form layer accepts a passage
    only when both walkers produce the same text."""
    for child in el:
        if child.tag in _SKIP_SUBTREES and not include_deleted:
            continue
        yield child
        for node in iter_nodes(child, include_deleted):
            yield node


def _is_custom_mark(ref):
    return (ref.get(W + "customMarkFollows") or "").lower() in ("1", "true", "on")


def runs_spans(el, styles, para_style):
    """[(text, frozenset(active props))] in document order — same text stream as
    extract_cites.runs_text() (tracked deletions and move sources skipped,
    footnote refs as [[FN:id]] / [[FN:*]] for custom marks, line breaks and
    tabs as a space, non-breaking hyphens as "-")."""
    base = styles.get(para_style or "", {}) if styles else {}
    cur = frozenset(p for p in FMT_PROPS if base.get(p))
    spans = []
    consumed = set()
    for node in iter_nodes(el):
        if node.tag == W + "r":
            ref = node.find(W + "footnoteReference")
            if ref is not None and _is_custom_mark(ref):
                for t in node.findall(W + "t"):      # the mark glyph
                    consumed.add(id(t))
            props = {p: base.get(p) for p in FMT_PROPS}
            rpr = node.find(W + "rPr")
            if rpr is not None:
                rs = rpr.find(W + "rStyle")
                if rs is not None:
                    cs = styles.get(rs.get(W + "val"), {})
                    for p in FMT_PROPS:
                        if cs.get(p) is not None:
                            props[p] = cs[p]
                for p in FMT_PROPS:
                    v = _toggle(rpr, p)
                    if v is not None:
                        props[p] = v
            cur = frozenset(p for p in FMT_PROPS if props.get(p))
        elif node.tag == W + "delText":
            continue
        elif node.tag == W + "t":
            if id(node) not in consumed:
                spans.append((node.text or "", cur))
        elif node.tag == W + "footnoteReference":
            spans.append(("[[FN:*]]" if _is_custom_mark(node)
                          else "[[FN:%s]]" % node.get(W + "id"), frozenset()))
        elif node.tag in (W + "tab", W + "br", W + "cr"):
            spans.append((" ", frozenset()))
        elif node.tag == W + "noBreakHyphen":
            spans.append(("-", frozenset()))
    return spans


def clean_spans(spans):
    """Collapse whitespace exactly as _clean() does and return
    (clean_text, [(start, end, props)]) with offsets into clean_text. Offsets are
    computed through the collapse rather than by re-matching, so the formatted
    view and the plain view can never drift apart."""
    raw = "".join(t for t, _ in spans)
    keep, idx, prev_space = [], {}, True
    for i, ch in enumerate(raw):
        if ch.isspace():
            if not prev_space:
                keep.append(" ")
                prev_space = True
            idx[i] = max(0, len(keep) - 1)
        else:
            keep.append(ch)
            idx[i] = len(keep) - 1
            prev_space = False
    while keep and keep[-1] == " ":
        keep.pop()
    clean = "".join(keep)
    out, pos = [], 0
    for t, props in spans:
        s, e = pos, pos + len(t)
        pos = e
        if not props or not t.strip():
            continue
        first = next((j for j in range(s, e) if not raw[j].isspace()), None)
        last = next((j for j in range(e - 1, s - 1, -1) if not raw[j].isspace()), None)
        if first is None or last is None:
            continue
        a, b = min(idx[first], len(clean)), min(idx[last] + 1, len(clean))
        if b > a:
            out.append((a, b, props))
    merged = []
    for a, b, props in out:
        if merged and merged[-1][2] == props and a <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b), props)
        else:
            merged.append((a, b, props))
    return clean, merged


def clean_typeface_spans(spans):
    """clean_spans for the typeface view (the marked-up copy, 'as set' and the typeface checks),
    with a run that has no formatting kept roman (2026-12-29). clean_spans joins two stretches of
    the same formatting across a gap of one character: right for the space between two italic
    words, wrong for a roman character there, which came out italic ('<i>Alder,Vale</i>' for an
    italic 'Alder', a roman comma and an italic 'Vale'). Each run with no formatting goes in as
    its own 'roman' stretch, which breaks the join, and is left out again; a run of white space
    alone is skipped by clean_spans as before, so italic words a space apart still join. The same
    rule as the Codex packages' draft_typeface.clean. clean_spans itself is shared with the
    Codex copies (bluebook_form.py) and is unchanged."""
    roman = frozenset({"roman"})
    text, spans = clean_spans([(t, props or roman) for t, props in spans])
    return text, [(a, b, props) for a, b, props in spans if props != roman]


def shift_spans(text, spans, id2num):
    """Re-base span offsets after [[FN:id]] placeholders are rendered [FN#n].
    Placeholder runs never carry formatting, so no span straddles an edit."""
    edits = [(m.start(), m.end(), len("[FN#%s]" % id2num.get(m.group(1), "?")))
             for m in FN_PLACEHOLDER.finditer(text)]
    if not edits:
        return spans

    def mv(pos):
        d = 0
        for s, e, nl in edits:
            if e <= pos:
                d += nl - (e - s)
        return pos + d
    return [(mv(a), mv(b), p) for a, b, p in spans]


def render_marked(clean, spans):
    """The passage with <i>/<sc>/<caps> tags inserted at span boundaries."""
    if not spans:
        return clean
    pieces, pos = [], 0
    for a, b, props in spans:
        if a < pos:
            continue
        tags = [_FMT_TAG[p] for p in FMT_PROPS if p in props]
        pieces.append(clean[pos:a])
        pieces.append("".join("<%s>" % t for t in tags))
        pieces.append(clean[a:b])
        pieces.append("".join("</%s>" % t for t in reversed(tags)))
        pos = b
    pieces.append(clean[pos:])
    return "".join(pieces)


def prop_ratio(spans, start, end, prop):
    """Fraction of characters in [start, end) carrying `prop`."""
    if end <= start:
        return 0.0
    hit = 0
    for a, b, props in spans:
        if prop in props:
            hit += max(0, min(b, end) - max(a, start))
    return hit / float(end - start)

CAPTION_CITE = re.compile(
    r"([A-Z][\w.'’]*(?:\s(?:[A-Z&][\w.'’]*|of|the|ex|rel\.)){0,6}\sv\.\s"
    r"[A-Z][\w.'’]*(?:\s(?:[A-Z&][\w.'’]*|of|the)){0,5}),\s+"
    r"(\d{1,4})\s+(U\.\s?S\.|S\.\s?Ct\.|F\.(?:\s?(?:2d|3d|4th))?|F\.\s?Supp\.(?:\s?[23]d)?)\s+"
    # optional parallel nominative reporter — "3 U.S. (3 Dall.) 171". Without
    # this the whole cite went unparsed, so every later "Hylton, 3 U.S. at 174"
    # looked like a short form with no antecedent (2026-08-10 calibration).
    r"(?:\([^)]{1,24}\)\s+)?(\d{1,5})")

# Leading signal words the caption regex can swallow ("See Florida v. Jardines").
# They must be stripped before keying, or the same case cited once with a signal
# and once without gets two different keys and the inconsistency check goes
# blind — exactly how Jardines-as-509-vs-569 slipped through on 2026-07-14.
_CAPTION_SIGNALS = {"see", "but", "cf", "eg", "e", "g", "accord", "contra",
                    "compare", "also", "generally", "and", "in", "citing",
                    "quoting", "with"}


def _caption_key(raw):
    words = re.sub(r"[^a-z ]", "", raw.lower()).split()
    while words and words[0] in _CAPTION_SIGNALS:
        words.pop(0)
    return " ".join(words)

# ---- short forms (Bluebook R. 4.2 / R. 10.9 — internal, no source needed) ---------
# Added 2026-08-10 after reader feedback: a draft that cites the same case or
# article at FULL length twice in short order should use the short form, and a
# short form stranded far from its full cite should be re-expanded. Both are
# decidable from the draft alone, which is why they live here and not in
# /cite-check (whose scope is verification against real sources).
#
# The rules, written down because nobody remembers them:
#   * CASES (R. 10.9): a short form ("Marbury, 5 U.S. at 177") is proper if the
#     case was cited in full in the SAME footnote or one of the PRECEDING FIVE
#     footnotes. Inside that window a second full cite is the error. Outside it,
#     repeating the full citation is CORRECT — so a repeat >5 notes later is not
#     flagged, and a short form >5 notes after its full cite is.
#   * SECONDARY SOURCES (R. 4.2): after one full citation, every later reference
#     is "Author, supra note N, at X" — there is no five-footnote window, so any
#     second full cite of the same article/book is flagged wherever it appears.
#   * Cases and statutes do NOT take "supra"; secondary sources do.
_REPORTER_ALT = (r"U\.\s?S\.|S\.\s?Ct\.|L\.\s?Ed\.(?:\s?2d)?|"
                 r"F\.(?:\s?(?:2d|3d|4th))?|F\.\s?Supp\.(?:\s?[23]d)?")
SHORT_CASE = re.compile(
    r"\b([A-Z][\w.'’\-]+(?:\s+[A-Z][\w.'’\-]+){0,3}),\s+\d{1,4}\s+(?:%s)\s+at\s+\d"
    % _REPORTER_ALT)
# "Author, Title, 97 Harv. L. Rev. 1513" — a full secondary-source citation.
SECONDARY_FULL = re.compile(
    r"([A-Z][A-Za-z.'’\-]+(?:\s+[A-Z][A-Za-z.'’\-]+){0,3}),\s+"      # author(s)
    r"([A-Z][^,;()]{8,90}?),\s+"                                     # title
    # journal: "Harv. L. Rev.", "Wm. & Mary L. Rev." — the ampersand stands
    # alone, and "Mary" carries no period, so neither an all-[A-Z] nor a
    # period-required token pattern matches; a period is required of the whole
    # journal name instead (checked by the caller).
    r"(\d{1,4})\s+((?:(?:[A-Z][\w.'’]*\.?|&)\s+){1,8})(\d{1,5})\b")  # vol journal page
_CASE_WINDOW = 5   # Bluebook's "preceding five footnotes"


def _first_party_token(caption):
    """The word a Bluebook short form actually uses — the last word of the first
    party ("Knowlton v. Moore" -> knowlton, "Free Enter. Fund v. PCAOB" -> fund).
    Short forms are resolved against the FIRST token of the first party, which
    also lets a draft's own "Pollock II" style resolve to "Pollock v. Farmers'
    Loan": deliberately loose, so the check errs toward silence."""
    first = _caption_key(caption).split(" v ")[0].split()
    return first[0] if first else ""


def _secondary_key(author, title):
    a = re.sub(r"[^a-z]", "", author.split()[-1].lower()) if author.split() else ""
    t = " ".join(re.sub(r"[^a-z ]", "", title.lower()).split()[:5])
    return a + "|" + t


def short_form_lint(notes, cap=30, stats=None):
    """Repeated full citations that should be short forms, and short forms
    stranded past the five-footnote window. The walk stops once `cap`
    findings exist; when that happens `stats["truncated"]` is set to True so a
    caller can say the later footnotes were not checked."""
    out = []
    if stats is not None:
        stats["truncated"] = False
    # Pre-pass: the FIRST footnote in which each case appears in full, keyed by
    # first-party token. A short form is only an orphan if the document has no
    # full cite of that case at all, or has one only LATER (moved-footnote
    # residue) — that needs whole-document knowledge before the walk starts.
    first_full = {}
    for num in sorted(notes):
        for m in CAPTION_CITE.finditer(notes[num]):
            party = _first_party_token(m.group(1))
            if party and party not in first_full:
                first_full[party] = num
    last_full_case, last_full_sec, last_full_party = {}, {}, {}
    for num in sorted(notes):
        t = notes[num]
        for m in CAPTION_CITE.finditer(t):
            key = _caption_key(m.group(1))
            if not key:
                continue
            party = _first_party_token(m.group(1))
            if party:
                last_full_party[party] = num
            prev = last_full_case.get(key)
            if prev is not None and prev != num and num - prev <= _CASE_WINDOW:
                short = m.group(1).split(" v. ")[0].split()[-1]
                out.append({
                    "rule": "cite-short-form",
                    "location": {"where": "footnote", "note": num},
                    "find": _ctx(t, m.start(), m.end()), "exact": m.group(0),
                    "problem": "full citation repeated — this case was already cited in full at note %d, %d note%s earlier, so Bluebook R. 10.9 calls for the short form"
                               % (prev, num - prev, "" if num - prev == 1 else "s"),
                    "fix": "use the short form (e.g. \"%s, %s %s at <pin>\")"
                           % (short, m.group(2), re.sub(r"\s", "", m.group(3))),
                    "severity": "likely"})
            last_full_case[key] = num
        for m in SHORT_CASE.finditer(t):
            party = _first_party_token(m.group(1) + " v. x")
            if not party:
                continue
            first, prev = first_full.get(party), last_full_party.get(party)
            if first is None or first > num:
                # A short form before the case is ever cited in full — usually
                # renumbering residue from a moved footnote. (Real instance in
                # the 2026-08-10 calibration: n.9 short-cites Free Enter. Fund,
                # whose only full cite is n.11.)
                out.append({
                    "rule": "cite-short-form",
                    "location": {"where": "footnote", "note": num},
                    "find": _ctx(t, m.start(), m.end()), "exact": m.group(0),
                    "problem": "short-form cite %s — the reader has nothing to short-cite back to"
                               % ("whose full citation does not appear until note %d" % first
                                  if first else "with no full citation of this case anywhere in the footnotes"),
                    "fix": "give the full citation here (or check whether a footnote moved)",
                    "severity": "likely"})
                continue
            if prev is None or num - prev <= _CASE_WINDOW:
                continue
            out.append({
                "rule": "cite-short-form",
                "location": {"where": "footnote", "note": num},
                "find": _ctx(t, m.start(), m.end()), "exact": m.group(0),
                "problem": "short-form cite %d notes after the last full citation (note %d) — past Bluebook R. 10.9's five-footnote window, the reader can no longer find the full cite"
                           % (num - prev, prev),
                "fix": "repeat the full citation here (or add \"supra note %d\")" % prev,
                "severity": "likely"})
        for m in SECONDARY_FULL.finditer(t):
            author, title, journal = m.group(1), m.group(2), m.group(4)
            if " v. " in author or " v. " in title or len(title.split()) < 2:
                continue
            if not re.search(r"[a-z]", title) or "." not in journal:
                continue
            key = _secondary_key(author, title)
            prev = last_full_sec.get(key)
            if prev is not None and prev != num:
                out.append({
                    "rule": "cite-short-form",
                    "location": {"where": "footnote", "note": num},
                    "find": _ctx(t, m.start(), m.end()), "exact": m.group(0),
                    "problem": "full citation repeated — this source was already cited in full at note %d; secondary sources take the supra short form from their second appearance on (Bluebook R. 4.2)"
                               % prev,
                    "fix": "use \"%s, supra note %d, at <pin>\"" % (author.split()[-1], prev),
                    "severity": "likely"})
            else:
                last_full_sec[key] = num
        if len(out) >= cap:
            if stats is not None and num != max(notes):
                stats["truncated"] = True
            break
    return out[:cap]

# ---- typeface / italics (needs the .docx formatting layer) -----------------------
# Bluebook typeface for law review FOOTNOTES (R. 2.1(a), B2), the part everyone
# has to look up every time:
#   * italic: introductory signals (See, See also, Cf., Compare/with, But see,
#     See generally, Accord, Contra, E.g.), "Id.", "supra", "infra",
#     "hereinafter", explanatory phrases that introduce a parenthetical
#     ("quoting", "citing"), and subsequent-history phrases ("aff'd", "rev'd",
#     "cert. denied", "overruled by");
#   * italic: case names in TEXTUAL sentences (body text, and textual sentences
#     inside footnotes) and in SHORT-FORM citations;
#   * ROMAN: case names in FULL citations sitting in a citation clause/sentence
#     of a footnote — the rule most drafts get backwards;
#   * ROMAN: everything around the italicized bit — the "note 3" after an
#     italicized "supra", the "at" of a short form, and the comma or period that
#     follows an italicized case name.
_ITALIC_MIN = 0.6   # a span counts as italicized above this character fraction
_ROMAN_MAX = 0.4    # …and as roman below it

SIGNAL_ITALIC = re.compile(
    r"(?:^|(?<=[.;]\s)|(?<=\())\s*"
    r"(But see, e\.g\.,|But see also|But see|But cf\.|See, e\.g\.,|See also, e\.g\.,|"
    r"See also|See generally|See|Cf\.|Compare|Accord|Contra|E\.g\.,)(?=[\s,]|$)")
ID_ITALIC = re.compile(r"(?:^|(?<=[.;]\s)|(?<=\())\s*(Id\.)(?=[\s,]|$)")
# "hereinafter" is deliberately NOT here: in law review footnotes it is roman —
# "[hereinafter <i>Hearings</i>]" (Bluebook R. 4.2(b); Georgetown Writing Center,
# "Differences in Citation in Scholarly and Practitioner Legal Writing" (2026), § III.A).
# Likewise "(quoting …)"/"(citing …)" are roman in Whitepages style (R. 1.5(b), 10.6.3
# examples); italicizing them is the Bluepages/practitioner convention. Both rules fired
# 11 false positives on the 2026-10-07 HLR run and were removed — see proofread/NOTES.md.
LATIN_ITALIC = re.compile(r"\b(supra|infra)\b")
HIST_ITALIC = re.compile(
    r"\b(aff'd|aff’d|rev'd|rev’d|cert\. denied|cert\. granted|overruled by|"
    r"abrogated by|superseded by)")
NOTE_ROMAN = re.compile(r"\b(?:supra|infra)\s+(notes?\s+\d+(?:\s*[–—-]\s*\d+)?)")
AT_ROMAN = re.compile(r",\s+(at)\s+\d")
_PARTY_WORD = (r"(?:[A-Z&][\w.'’\-]*|,\s+(?:Inc|LLC|Co|Corp|Ltd|N\.A|L\.P)\.?|"
               r"of|for|ex|rel\.|"
               # "the" only inside a party name, never the prose "the Court"
               r"the(?!\s+(?:Court|Justices?|Constitution|Congress|Government|"
               r"Chief|Framers|Founders|majority|dissent)\b))")
CASE_NAME_FMT = re.compile(
    r"\b([A-Z][\w.'’\-]*(?:\s*%s){0,7}\s+v\.\s+[A-Z][\w.'’\-]*(?:\s*%s){0,7})"
    % (_PARTY_WORD, _PARTY_WORD))
FULL_CITE_TAIL = re.compile(r"^,\s+\d{1,4}\s+[A-Z]")
# Signals the case-name regex can swallow, and the clause openers that mark a
# name as starting a CITATION clause rather than sitting inside a sentence.
_LEAD_SIGNAL = re.compile(
    r"^(?:But\s+)?(?:See|Cf\.|Compare|Accord|Contra|E\.g\.|see|cf\.)"
    r"(?:\s+(?:also|generally|e\.g\.,))*[\s,]+")
# A citation clause opener sitting immediately before the name: a bare signal
# ("See, e.g.,"), an explanatory phrase ("(quoting"), or the ";/and" that strings
# one cite onto the next inside a citation sentence.
_PURE_SIGNAL_TAIL = re.compile(
    r"(?:^|[.;)]\s|\A)\s*(?:(?:But|but)\s+)?"
    r"(?:See|see|Cf\.|cf\.|Compare|compare|Accord|accord|Contra|contra|E\.g\.|"
    r"quoting|citing|with)"
    r"(?:\s+(?:also|generally))?(?:,\s*e\.g\.)?,?\s*(?:and\s+)?$")
_CITE_STRING_TAIL = re.compile(
    r"(?:(?:\)[;,]?|;)\s*(?:and|with|see\s+also)?|\b(?:quoting|citing))\s*$")
# More citation-clause openers (added 2026-12-02, after a report told an author to
# italicize full cites that these patterns had filed as textual sentences):
#   * a quotation the cite supports: “… destroy.” McCulloch v. Maryland, …
#   * a lowercase signal set off by a comma inside a sentence: "…, see X v. Y"
#   * an explanatory parenthetical's -ing verb: "(discussing X v. Y", "(relying on X v. Y"
#   * subsequent history: "aff'd, X v. Y", "rev'd sub nom. X v. Y"
_QUOTE_END_TAIL = re.compile(r"[.?!][”\"’']+\s*$")
_COMMA_SIGNAL_TAIL = re.compile(
    r",\s+(?:but\s+)?(?:see|cf\.|accord|contra|compare)"
    r"(?:\s+(?:also|generally))?(?:,\s*e\.g\.)?,?\s*$")
_PAREN_VERB_TAIL = re.compile(r"\(\s*[a-z]+ing(?:\s+(?:on|upon|to|in))?\s*$")
_HISTORY_TAIL = re.compile(
    r"\b(?:aff'd|aff’d|rev'd|rev’d|vacated|cert\.\s+(?:denied|granted|dismissed)|"
    r"overruled\s+by|abrogated\s+by|superseded\s+by|modified|remanded)"
    r"(?:\s+(?:in\s+part|on\s+other\s+grounds))*(?:\s+sub\s+nom\.)?,?\s*$")
# Prose words the case-name regex swallows because they are capitalized at the
# start of a sentence: "In Knowlton v. Moore, 178 U.S. 41 (1900), the Court held"
# is a TEXTUAL sentence, not a citation clause headed by a party named "In".
_PROSE_LEAD = re.compile(
    r"^(?:In|Under|After|Before|Like|Unlike|Since|Following|As|When|While|"
    r"Although|Though|Because|Both|Even|Until|Applying|Per)\s+(?=[A-Z])")
# Court-document citations ("Brief for the United States at 46, Moore v. …",
# "Transcript of Oral Argument, Moore v. …"): the typeface conventions there are
# their own tangle (R. 10.8.3), so this pass stays out of them entirely.
_COURT_DOC = re.compile(
    r"\b(Brief|Br\.|Petition|Pet\.|Transcript|Tr\.|Motion|Reply|Response|"
    r"Complaint|Record|Oral Argument|Amicus)\b")


def classify_case_name(text, start, end):
    """('full'|'short'|'textual'|None, name_start) for a case name at
    [start, end). A name inside a TEXTUAL sentence is italicized even when its
    full citation follows inline (R. 2.1(a)) — the distinction that made eight
    of nine first-pass findings on the calibration draft false positives."""
    lead = _LEAD_SIGNAL.match(text[start:end])
    ns = start + lead.end() if lead else start
    prose = _PROSE_LEAD.match(text[ns:end])
    if prose:
        return ("textual" if ns + prose.end() < end else None), ns + prose.end()
    if ns >= end:
        return None, start
    pre = text[:ns].rstrip()
    clause = re.split(r"(?<![A-Z])[.;]\s", text[max(0, ns - 240):ns])[-1]
    if _COURT_DOC.search(clause):
        return None, ns
    if (not pre or pre[-1] in ".;:("
            or _PURE_SIGNAL_TAIL.search(pre[-40:])
            or _CITE_STRING_TAIL.search(pre[-24:])
            or _QUOTE_END_TAIL.search(pre[-6:])
            or _COMMA_SIGNAL_TAIL.search(pre[-40:])
            or _PAREN_VERB_TAIL.search(pre[-24:])
            or _HISTORY_TAIL.search(pre[-60:])):
        # starts its own citation clause
        return ("full" if FULL_CITE_TAIL.match(text[end:end + 30]) else "short"), ns
    return "textual", ns
# A signal word only counts as a signal if a citation follows it soon after.
_CITE_FOLLOWS = re.compile(r"\d\s+[A-Z]|supra|infra|\bat\s+\d")


def _mark(text, m, group, rule, problem, fix, loc, severity="likely"):
    return {"rule": rule, "location": loc,
            "find": _ctx(text, m.start(group), m.end(group)),
            "exact": m.group(group), "problem": problem, "fix": fix,
            "severity": severity}


def typeface_lint(text, spans, loc, in_footnote):
    """Deterministic italicization checks over one passage. `spans` are the
    formatting spans for `text` (offsets already rendered)."""
    out = []
    ital = lambda a, b: prop_ratio(spans, a, b, "i")

    if in_footnote:
        for pat, label in ((SIGNAL_ITALIC, "introductory signal"),
                           (ID_ITALIC, '"Id."')):
            for m in pat.finditer(text):
                if pat is SIGNAL_ITALIC and not _CITE_FOLLOWS.search(
                        text[m.end(1):m.end(1) + 90]):
                    continue  # an ordinary English "See"/"Compare", not a signal
                if ital(m.start(1), m.end(1)) < _ITALIC_MIN:
                    out.append(_mark(text, m, 1, "fmt-signal-roman",
                                     "%s %r is not italicized (Bluebook R. 2.1(a) italicizes signals in footnotes)"
                                     % (label, m.group(1)),
                                     "italicize %r" % m.group(1), loc))
        for m in HIST_ITALIC.finditer(text):
            if ital(m.start(1), m.end(1)) < _ITALIC_MIN:
                out.append(_mark(text, m, 1, "fmt-signal-roman",
                                 "subsequent-history phrase %r is not italicized" % m.group(1),
                                 "italicize %r" % m.group(1), loc))
    for m in LATIN_ITALIC.finditer(text):
        if ital(m.start(1), m.end(1)) < _ITALIC_MIN:
            out.append(_mark(text, m, 1, "fmt-signal-roman",
                             "%r is not italicized (it always is, in text and in footnotes)"
                             % m.group(1),
                             "italicize %r" % m.group(1), loc))
    for m in NOTE_ROMAN.finditer(text):
        if ital(m.start(1), m.end(1)) > _ROMAN_MAX:
            out.append(_mark(text, m, 1, "fmt-over-italicized",
                             "%r is italicized — only the \"supra\"/\"infra\" is italic, the note reference is roman"
                             % m.group(1),
                             "un-italicize %r, keeping the supra/infra italic" % m.group(1),
                             loc))
    for m in AT_ROMAN.finditer(text):
        if ital(m.start(1), m.end(1)) > _ROMAN_MAX:
            out.append(_mark(text, m, 1, "fmt-over-italicized",
                             'the "at" of a short-form cite is italicized; it should be roman',
                             'un-italicize "at"', loc))
    # Italic spilling onto the comma that separates a name from its citation.
    # Narrow deliberately: only a trailing COMMA followed by a volume number.
    # A trailing period is usually the period of an abbreviation that genuinely
    # belongs inside the italics ("See, e.g.," / "Free Enter. Fund"), and the
    # first calibration run flagged five of those before this guard went in.
    for a, b, props in spans:
        if "i" not in props or b - a < 8 or text[b - 1] != ",":
            continue
        if not re.match(r"\s*\d{1,4}\s+[A-Z]", text[b:b + 12]):
            continue
        out.append({"rule": "fmt-over-italicized", "location": loc,
                    "find": _ctx(text, max(a, b - 40), b), "exact": text[a:b][-30:],
                    "problem": "the comma after the italicized name/title is inside the italics; punctuation separating a name or title from its citation is roman",
                    "fix": "move the comma outside the italics",
                    "severity": "likely"})
    # Small caps applied across a word boundary — "amend<sc>. XXII</sc>" and
    # "<sc>, §§ 2-3.</sc>" are drag-select accidents, invisible in plain text.
    for a, b, props in spans:
        if "smallCaps" not in props:
            continue
        for edge, pos in (("starts", a), ("ends", b)):
            nb = text[pos - 1] if edge == "starts" and pos > 0 else (
                text[pos] if edge == "ends" and pos < len(text) else "")
            inside = text[pos] if edge == "starts" else (text[pos - 1] if pos else "")
            if nb.isalnum() and inside.isalnum():
                out.append({"rule": "fmt-partial-small-caps", "location": loc,
                            "find": _ctx(text, max(0, a - 15), min(len(text), b + 15)),
                            "exact": text[a:b][:40],
                            "problem": "small caps %s mid-word (%r) — the run boundary falls inside a word, so the printed page shows a hybrid"
                                       % (edge, text[max(0, a - 6):b][:30]),
                            "fix": "extend or trim the small-caps run to whole words",
                            "severity": "likely"})
                break
    return out


def case_name_typeface(paras, notes, para_spans, note_spans, cap=40):
    """Case-name italicization: an INVENTORY plus counts, not findings.

    Whether a case name sits in a textual sentence (italic) or in a citation
    clause (roman, R. 2.1(a)) is a reading judgment — the 2026-08-10 calibration
    run showed a regex getting it wrong eight times out of nine on real
    footnotes, because "See, e.g., X v. Y", "(quoting X v. Y", "); and X v. Y"
    and "in the early case X v. Y" all look alike to a pattern. So the script
    classifies as best it can and hands every apparent deviation to the typeface
    agent, which reads the sentence. Only a UNIFORM contrary practice — nothing
    to adjudicate, one global find-and-replace — is asserted here, as a
    convention rather than as findings."""
    buckets = {"full": [], "short": [], "textual": [], "body": []}
    for p in paras:
        if p.get("toc") or p["heading"]:
            continue
        sp = para_spans.get(p["id"], [])
        for m in CASE_NAME_FMT.finditer(p["text"]):
            kind, ns = classify_case_name(p["text"], m.start(1), m.end(1))
            if kind is None:
                continue
            buckets["body"].append(
                (("body", p["id"]), p["text"][ns:m.end(1)],
                 prop_ratio(sp, ns, m.end(1), "i"),
                 _ctx(p["text"], ns, m.end(1))))
    for num in sorted(notes):
        t, sp = notes[num], note_spans.get(num, [])
        for m in CASE_NAME_FMT.finditer(t):
            kind, ns = classify_case_name(t, m.start(1), m.end(1))
            if kind is None:
                continue
            buckets[kind].append((("footnote", num), t[ns:m.end(1)],
                                  prop_ratio(sp, ns, m.end(1), "i"),
                                  _ctx(t, ns, m.end(1))))
    inventory, conventions, counts = [], [], {}
    # Rule 2.1(a) expectations: only full cites standing in a citation clause of
    # a footnote are roman; everything else — short forms, textual uses inside a
    # footnote, and body text — is italic.
    want_italic = {"full": False, "short": True, "textual": True, "body": True}
    label = {"full": "case names in full citations in footnotes",
             "short": "short-form case names in footnotes",
             "textual": "case names used in textual sentences of footnotes",
             "body": "case names in body text"}
    for kind, items in buckets.items():
        italic = [x for x in items if x[2] >= _ITALIC_MIN]
        roman = [x for x in items if x[2] <= _ROMAN_MAX]
        counts[kind] = {"total": len(items), "italicized": len(italic),
                        "roman": len(roman), "bluebook_wants":
                        "italic" if want_italic[kind] else "roman"}
        if len(items) < 3:
            continue
        deviant = roman if want_italic[kind] else italic
        if not deviant:
            continue
        if len(deviant) == len(items):
            # nothing to adjudicate — the draft is uniform, just uniformly the
            # other way; one global change, so state it once and make no findings
            conventions.append({
                "issue": "italicization of %s" % label[kind],
                "dominant": "%s, all %d instances"
                            % ("italicized" if not want_italic[kind] else "roman", len(items)),
                "minority": "none — the draft is internally consistent",
                "recommendation": "Bluebook R. 2.1(a) puts %s in %s. The draft is uniform the other way, so this is one global find-and-replace — or a deliberate house style, and the journal will impose its own."
                                  % (label[kind], "italics" if want_italic[kind] else "roman type")})
            continue
        conventions.append({
            "issue": "italicization of %s" % label[kind],
            "dominant": "%s (%d instances)"
                        % ("italicized" if want_italic[kind] else "roman",
                           len(items) - len(deviant)),
            "minority": "%s (%d instances)"
                        % ("roman" if want_italic[kind] else "italicized", len(deviant)),
            "recommendation": "the draft is inconsistent here; Bluebook R. 2.1(a) puts %s in %s"
                              % (label[kind], "italics" if want_italic[kind] else "roman type")})
        for (where, n), name, ratio, ctx in deviant[:cap]:
            inventory.append({
                "kind": kind, "location": "n.%d" % n if where == "footnote" else "¶%d" % n,
                "name": name, "observed": "roman" if ratio <= _ROMAN_MAX else "italic",
                "expected_if_%s" % kind: "italic" if want_italic[kind] else "roman",
                "context": ctx})
    return inventory, conventions, counts


# ---- space after § and ¶ ------------------------------------------------------
# Added 2026-11-26: a section or paragraph symbol should be tied to what
# follows it by a NON-BREAKING space, so a line never ends on the symbol. Every
# other view in these skills collapses whitespace (clean_spans, _clean), which
# turns U+00A0 into an ordinary space, so this check reads the Word runs itself.
# It is a typographic convention, not a Bluebook rule, and it is reported as ONE
# document-wide convention row with counts, never as a finding per symbol: the fix
# is a single find-and-replace, and no agent can re-verify it from fulltext.txt,
# where the two kinds of space look the same.
SYMBOL_SPACE = re.compile(r"([§¶]+)(\s+)(?=\S)")
_NONBREAKING = frozenset("\u00a0\u202f\u2007")   # no-break, narrow no-break, figure
_NOTE_CALL = "\x00"                                # a note reference in the stream


def _symbol_stream(el, state, out):
    """Append (char-run, in_field) pairs for one element. `state` carries the open
    complex fields across paragraphs: a Zotero bibliography spans several."""
    for child in el:
        tag = child.tag
        if tag in _SKIP_SUBTREES:
            continue
        if tag == W + "fldSimple":
            state["simple"] += 1
            _symbol_stream(child, state, out)
            state["simple"] -= 1
            continue
        if tag == W + "fldChar":
            kind = child.get(W + "fldCharType")
            if kind == "begin":
                state["stack"].append(False)         # False until the result starts
            elif kind == "separate" and state["stack"]:
                state["stack"][-1] = True
            elif kind == "end" and state["stack"]:
                state["stack"].pop()
            continue
        in_field = bool(state["simple"] or any(state["stack"]))
        if tag == W + "t":
            out.append((child.text or "", in_field))
        elif tag in (W + "tab", W + "br", W + "cr"):
            out.append((" ", in_field))
        elif tag == W + "noBreakHyphen":
            out.append(("-", in_field))
        elif tag in (W + "footnoteReference", W + "endnoteReference"):
            out.append((_NOTE_CALL, in_field))
        else:
            _symbol_stream(child, state, out)


def symbol_space_state():
    return {"stack": [], "simple": 0}


def symbol_space_hits(paragraphs, state=None):
    """Every § or ¶ (or run of them) that is followed by white space and then more
    text, in document order. `paragraphs` are the w:p elements of ONE passage (a
    body paragraph, or all the paragraphs of a note). Each hit is
      {"symbol", "nonbreaking": bool, "in_field": bool, "context"}
    where nonbreaking is True only when the whole gap is non-breaking characters,
    in_field means the text is a Word field's displayed result (a Zotero citation,
    a cross-reference, a table of contents) and context is a short excerpt with
    white space collapsed, as it appears in the plain-text views."""
    state = state if state is not None else symbol_space_state()
    pieces = []
    for i, p in enumerate(paragraphs):
        if i:
            pieces.append((" ", False))
        _symbol_stream(p, state, pieces)
    raw = "".join(t for t, _ in pieces)
    flags = []
    for t, f in pieces:
        flags.extend([f] * len(t))
    hits = []
    for m in SYMBOL_SPACE.finditer(raw):
        gap = m.group(2)
        s = max(raw.rfind(_NOTE_CALL, 0, m.start()) + 1, m.start() - 30)
        if s and raw[s - 1] != _NOTE_CALL:           # start the excerpt on a whole word
            while s < m.start() and not raw[s - 1].isspace():
                s += 1
        e = m.end()
        while e < len(raw) and not raw[e].isspace() and raw[e] != _NOTE_CALL and e - m.end() < 24:
            e += 1
        hits.append({"symbol": m.group(1),
                     "nonbreaking": all(c in _NONBREAKING for c in gap),
                     "in_field": any(flags[m.start(1):m.end(2)]),
                     # a note's text opens with ". " after its number: not part of the excerpt
                     "context": re.sub(r"^[.\s]+", "", _clean(raw[s:e]))})
    return hits


def symbol_space_convention(located, examples=3, listed=20):
    """Roll the hits up for a report. `located` is [(label, hit)], label being a
    reader-facing place ("note 12") or "" for body text. Returns (summary, row):
    the summary always, the convention row only when some symbol is followed by an
    ordinary space. `examples` in the summary are the first `listed` outside
    fields (the ones an author can change while the citations are still linked);
    the list is capped because the session retypes this block into workflow args."""
    located = list(located)
    bad = [(lab, h) for lab, h in located if not h["nonbreaking"]]
    loose = [(lab, h) for lab, h in bad if not h["in_field"]]
    summary = {"total": len(located),
               "nonbreaking": len(located) - len(bad),
               "ordinary": len(loose),
               "ordinary_in_fields": len(bad) - len(loose),
               "examples": [{"location": lab, "find": h["context"]}
                            for lab, h in loose[:listed]]}
    if not bad:
        return summary, None
    shown = (loose or bad)[:examples]
    eg = "; ".join("%s`%s`" % ((lab + " ") if lab else "", h["context"]) for lab, h in shown)
    good = len(located) - len(bad)
    parts = []
    if loose:
        parts.append("%d followed by an ordinary space, so a line can end on the symbol"
                     % len(loose))
    if len(bad) > len(loose):
        parts.append("%d%s inside Zotero citations or other Word fields"
                     % (len(bad) - len(loose), " more" if loose else " with an ordinary space,"))
    # The table's first column is the draft's commoner form, whichever that is.
    if len(bad) >= good:
        dominant = "ordinary space (%d of %d)" % (len(bad), len(located))
        parts.insert(0, "non-breaking space after %d" % good)
    else:
        dominant = "non-breaking space (%d of %d)" % (good, len(located))
    rec = ("Put a non-breaking space after every § and ¶. In Word that is one Replace All "
           "per symbol: find the symbol followed by a space, replace with the symbol "
           "followed by ^s (Word's code for a non-breaking space).")
    if len(bad) > len(loose):
        rec += (" Replace All also changes the text shown inside Zotero citations, where "
                "a typed fix is wiped on refresh or flagged as a hand-modified citation, "
                "so in a draft that is still linked to Zotero do it after the fields are "
                "unlinked (the editors' copy).")
    row = {"issue": "space after § and ¶",
           "dominant": dominant,
           "minority": "%s (for example: %s)" % ("; ".join(parts), eg),
           "recommendation": rec}
    return summary, row


# ---- Bluebook abbreviation tables (22nd ed.) ----------------------------------
# Added 2026-12-18. The tables are in bluebook_tables.json next to this file
# (T6, T7, T8, T9, T10.1, T11, T12, T13, T14, T16). Only
# scripts read them; no model is handed the lists. Three checks use them, all
# decidable from the draft alone:
#   * court-and-date parentheticals (R. 10.4, R. 6.1(a), R. 6.2(b), T7, T10);
#   * case names in citation clauses: T6/T10 words left in full (R. 10.2.2),
#     and the general case-name rules a pattern can decide (R. 10.2.1(a), (f));
#   * month names in citation dates (T12).
# abbreviate_periodical() builds a journal abbreviation (R. 6.1(a), T6, T10,
# T13) for the skills that write citations; `python3 citeform.py journal-abbr
# "<title>"` runs it from the command line.
_TABLES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bluebook_tables.json")
_TABLES = None


def bluebook_tables():
    global _TABLES
    if _TABLES is None:
        with open(_TABLES_FILE, encoding="utf-8") as f:
            _TABLES = json.load(f)
    return _TABLES


_ROW_NOTE = re.compile(r"\s*\(([^()]*)\)\s*$")
_ROW_BRACKET = re.compile(r"\[([^\]]*)\]")


def _bracket_forms(text):
    """'Administrat[or, rix]' -> ['Administrat', 'Administrator', 'Administratrix'];
    'Penn State [Dickinson]' -> ['Penn State', 'Penn State Dickinson']. The bare
    stem comes first; it is harmless when it is not a word."""
    m = _ROW_BRACKET.search(text)
    if not m:
        return [text]
    opts = [o.strip() for o in m.group(1).split(",")]
    head, tail = text[:m.start()], text[m.end():]
    return [" ".join((head + tail).split())] + [" ".join((head + o + tail).split()) for o in opts]


def expand_row(entry, abbr):
    """One table row -> [(word or phrase, abbreviation, note)]. Bracketed
    alternatives are expanded, and paired with the abbreviation's own brackets
    when it has as many ('Administrat[or, rix]' / 'Adm’[r, x]'); 'Review,
    Revista' gives two words; a trailing '(note)' is returned as the note, and
    '(or Year Book)' becomes an alternative spelling."""
    note = ""
    m = _ROW_NOTE.search(entry)
    if m:
        note, entry = m.group(1), entry[:m.start()]
    extra = []
    if note.startswith("or "):
        extra, note = [note[3:]], ""
    if "[" not in entry and ", " in entry and all(" " not in p for p in entry.split(", ")):
        words = entry.split(", ")
    else:
        words = [entry]
    out = []
    for w in words + extra:
        forms, aforms = _bracket_forms(w), _bracket_forms(abbr)
        if len(aforms) == len(forms):
            out += [(f, a, note) for f, a in zip(forms, aforms)]
        elif len(aforms) == 1:
            out += [(f, abbr, note) for f in forms]
        else:                              # unequal brackets: pair the bare forms only
            out.append((forms[0], aforms[0], note))
    return out


_MAPS = {}


def _maps():
    """Lookup maps, built once: lowercased word or phrase -> abbreviation."""
    if _MAPS:
        return _MAPS
    t = bluebook_tables()
    t6, t6_first_word = {}, {}
    for entry, abbr in t["T6"]["rows"]:
        for word, a, note in expand_row(entry, abbr):
            if note == "first word":
                t6_first_word[word.lower()] = a
            else:
                t6[word.lower()] = a
    # The table prints "Practi[cal, ce, titioner]"; the stem plus "titioner" is
    # not a word, and the entry plainly means "Practitioner".
    t6.setdefault("practitioner", "Prac.")
    geo = t["T10.1"]
    states = {n.lower(): a for n, a in geo["states"]}
    cities = {n.lower(): a for n, a in geo["cities"]}
    terr = {n.lower(): a for n, a in geo["territories"]}
    t10 = dict(cities)
    t10.update(terr)
    t10.update(states)                      # "New York" is the state (N.Y.), not the city
    t13, t13_only = {}, {}
    for entry, abbr in t["T13"]["rows"]:
        for word, a, note in expand_row(entry, abbr):
            if note:                         # "California (California Law Review only)"
                t13_only[note.replace(" only", "").lower()] = (word, a)
            else:
                t13[word.lower()] = a
    t7 = {}
    for entry, abbr in t["T7"]["rows"]:
        if "<" in abbr:
            continue
        for word, a, note in expand_row(entry, abbr):
            t7.setdefault(word.lower(), {})[note] = a
    months = {n.lower(): a for n, a in t["T12"]["rows"]}
    _MAPS.update(t6=t6, t6_first_word=t6_first_word, t10=t10, states=states,
                 state_abbrs={a for a in states.values()}, cities=cities, territories=terr,
                 t13=t13, t13_only=t13_only, t7=t7, months=months)
    return _MAPS


def _plural_abbr(abbr):
    """T6: plurals add "s" unless the table says otherwise. 'Ass’n' -> 'Ass’ns',
    'Bd.' -> 'Bds.'. None for a dotted initialism such as 'R.R.'."""
    if abbr.count(".") > 1 or not abbr[-1:].isalpha() and not abbr.endswith("."):
        return None
    return abbr[:-1] + "s." if abbr.endswith(".") else abbr + "s"


def _word_abbr(word, table):
    """Abbreviation for one bare word from `table`, trying the plural rule."""
    low = word.lower()
    if low in table:
        return table[low]
    if low.endswith("s") and low[:-1] in table:
        return _plural_abbr(table[low[:-1]])
    return None


# ---- R. 6.1(a) spacing ---------------------------------------------------------
_SINGLE_CAP = re.compile(r"^(?:[A-Z]\.|\d+(?:d|th|st|nd|rd)?)$")


def close_up(tokens, entity=()):
    """Join abbreviation tokens with R. 6.1(a) spacing: adjacent single capitals
    (and numerals/ordinals) are closed up, anything longer is set off by a space.
    Indexes in `entity` are institutional names (T13) in a periodical title, set
    off from neighbouring single capitals by a space ('B.C. L. Rev.')."""
    out = ""
    for i, tok in enumerate(tokens):
        if i and not (_SINGLE_CAP.match(tok) and _SINGLE_CAP.match(tokens[i - 1])
                      and i not in entity and i - 1 not in entity):
            out += " "
        out += tok
    return out


# ---- periodical titles (R. 16, T6, T10, T13) -----------------------------------
_PERIODICAL_DROP = {"a", "at", "in", "of", "the"}


def abbreviate_periodical(title):
    """The Bluebook abbreviation of an English-language periodical title.
    T13 institutional names first (longest match), then T10 places and T6 words,
    word by word; a word in none of the tables stays in full. 'a', 'at', 'in',
    'of' and 'the' are dropped ('on' is kept), commas are dropped, words after a
    colon are left out, 'University' is 'U.', and a title left with one word is
    not abbreviated. The journal's own preferred form may differ (T13)."""
    m = _maps()
    title = " ".join(title.split(":")[0].replace(",", "").split())
    special = m["t13_only"].get(title.lower())    # "California Law Review" -> "Calif. L. Rev."
    words = title.split()
    kept = [w for w in words if w.lower() not in _PERIODICAL_DROP]
    if len(kept) <= 1:
        return " ".join(kept)
    tokens, entity, i = [], set(), 0
    while i < len(words):
        w = words[i]
        hit = None
        for n in range(min(12, len(words) - i), 0, -1):
            phrase = " ".join(words[i:i + n]).lower()
            if phrase in m["t13"]:
                hit = (n, m["t13"][phrase], True)
                break
            if special and n == 1 and phrase == special[0].lower():
                hit = (1, special[1], True)
                break
            if phrase in m["t10"] and (n > 1 or w[:1].isupper()):
                hit = (n, m["t10"][phrase], True)
                break
            if n > 1 and phrase in m["t6"]:
                hit = (n, m["t6"][phrase], False)
                break
        if hit:
            n, abbr, is_entity = hit
            if is_entity:
                entity.add(len(tokens))
            tokens.append(abbr)
            i += n
            continue
        low = w.lower()
        if low in _PERIODICAL_DROP:
            i += 1
            continue
        if low == "university":                   # part of the institution's name
            entity.add(len(tokens))
            tokens.append("U.")
        elif low == "law" and not tokens:
            tokens.append("Law")
        else:
            tokens.append(_word_abbr(w, m["t6"]) or w)
        i += 1
    return close_up(tokens, entity)


# ---- court-and-date parentheticals (R. 10.4) -----------------------------------
_REPORTERS = {
    "scotus": {"U.S.", "S.Ct.", "L.Ed.", "L.Ed.2d"},
    "fed_app": {"F.", "F.2d", "F.3d", "F.4th", "F.App'x", "F.Appx", "Fed.Appx", "Fed.App'x"},
    "fed_trial": {"F.Supp.", "F.Supp.2d", "F.Supp.3d", "F.R.D.", "B.R."},
    "regional": {"A.", "A.2d", "A.3d", "N.E.", "N.E.2d", "N.E.3d", "N.W.", "N.W.2d",
                 "P.", "P.2d", "P.3d", "S.E.", "S.E.2d", "S.W.", "S.W.2d", "S.W.3d",
                 "So.", "So.2d", "So.3d", "Cal.Rptr.", "Cal.Rptr.2d", "Cal.Rptr.3d",
                 "N.Y.S.", "N.Y.S.2d", "N.Y.S.3d"},
}
_CP_CITE = re.compile(
    r"(?<![\w.§])(?P<vol>\d{1,4})\s+"
    r"(?P<rep>[A-Z][A-Za-z.’']*(?:\s?(?:[A-Z][A-Za-z.’']*|\d(?:d|th)))*?)\s+"
    r"(?P<page>\d{1,5}|_{2,})"
    r"(?P<pins>(?:,\s*(?:at\s+)?\d[\d–—\-]*(?:\s*(?:&\s*)?nn?\.\s*\d+(?:[–—\-]\d+)?)?)*)"
    r"\s*\((?P<paren>[^()]{1,90})\)")
_CP_DATE = re.compile(
    r"(?:(?P<md>(?:[A-Z][a-z]{2,8}\.?)\s+\d{1,2},\s+))?(?P<year>1[6-9]\d\d|20\d\d)\s*$")
_ORDINAL_WORDS = {"first": "1st", "second": "2d", "third": "3d", "fourth": "4th", "fifth": "5th",
                  "sixth": "6th", "seventh": "7th", "eighth": "8th", "ninth": "9th",
                  "tenth": "10th", "eleventh": "11th"}
_COURT_WORDS = re.compile(
    r"\b(Court|Courts|Circuit|District|Appeals|Appeal|Appellate|Superior|Supreme|Division|"
    r"Bankruptcy|Chancery|Criminal|Civil|Claims|Commonwealth|Municipal|Family|Probate|"
    r"Juvenile|Judicial|Southern|Northern|Eastern|Western|Central|Middle)\b")
# State abbreviations people write that T10 does not use.
_STATE_VARIANTS = {"Calif.": "Cal.", "Penn.": "Pa.", "Penna.": "Pa.", "Wisc.": "Wis.",
                   "Nebr.": "Neb.", "Ore.": "Or.", "Oreg.": "Or.", "Kans.": "Kan.",
                   "Fl.": "Fla.", "Tenn": "Tenn.", "N.Mex.": "N.M.", "N.Dak.": "N.D.",
                   "S.Dak.": "S.D.", "W.Va.": "W. Va.", "Mass": "Mass.",
                   "Conn": "Conn.", "Cal": "Cal.", "Tex": "Tex.", "Ill": "Ill.", "Mich": "Mich.",
                   "Minn": "Minn.", "Fla": "Fla.", "Ariz": "Ariz.", "Colo": "Colo.",
                   "Okla": "Okla.", "Wis": "Wis.", "Ind": "Ind.", "Wyo": "Wyo."}
_HIGHEST_SUP = re.compile(
    r"^(?P<st>.+?)\s+(?:Sup\.\s*(?:Jud\.\s*)?Ct\.(?:\s*(?:of\s+)?(?:App\.|Err\.))?|"
    r"Supreme\s+(?:Judicial\s+)?Court(?:\s+of\s+(?:Appeals|Errors))?)$")


def _rep_key(rep):
    return re.sub(r"\s+", "", rep).replace("’", "'")


def _rep_kind(rep):
    k = _rep_key(rep)
    for kind, names in _REPORTERS.items():
        if k in names:
            return kind
    m = re.match(r"^(.*?)(2d|3d|4th|5th)?$", k)
    states = {_rep_key(a) for a in _maps()["state_abbrs"]}
    if m.group(1) in states:
        return "state_official"
    if m.group(1).endswith("App.") and m.group(1)[:-4] in states:
        return "state_app"
    return None


def _respace_court(court):
    """R. 6.1(a) inside a court designation: close up runs of single capitals
    ('S.D. N.Y.' -> 'S.D.N.Y.'), but keep a two-part state abbreviation whole
    ('N.D. W. Va.'), and open a single capital that touches a longer
    abbreviation ('D.Mass.' -> 'D. Mass.')."""
    fixed = re.sub(r"(?<![A-Za-z.])((?:[A-Z]\.)+)\s+((?:[A-Z]\.)+)(?![A-Za-z])(?!\s+[A-Z][a-z]+\.)",
                   lambda x: x.group(0) if len(x.group(1)) >= 6 and len(x.group(2)) >= 6
                   else x.group(1) + x.group(2), court)
    fixed = re.sub(r"(?<![A-Za-z.])((?:[A-Z]\.)+)(?=[A-Z][a-z]+\.)", r"\1 ", fixed)
    return fixed


def _abbrev_court(court):
    """Best-effort T7/T10 abbreviation of a spelled-out court designation."""
    m = _maps()
    s = re.sub(r"\b(%s)\s+Circuit\b" % "|".join(_ORDINAL_WORDS),
               lambda x: _ORDINAL_WORDS[x.group(1).lower()] + " Cir.", court, flags=re.I)
    s = re.sub(r"\b(\d+(?:st|nd|rd|th|d))\s+Circuit\b", r"\1 Cir.", s)
    s = re.sub(r"(Cir\.)\s+Court\s+of\s+Appeals\b", r"\1", s)
    for name in sorted(m["states"], key=len, reverse=True):
        s = re.sub(r"\b%s\b" % re.escape(name), m["states"][name], s, flags=re.I)
    has_state = any(a in s for a in m["state_abbrs"])
    for phrase in sorted(m["t7"], key=len, reverse=True):
        variants = m["t7"][phrase]
        if len(phrase.split()) < 2 and phrase not in ("court", "division", "commission"):
            continue
        pat = re.compile(r"\b%s\b" % re.escape(phrase), re.I)
        if not pat.search(s):
            continue
        pick = (variants.get("state") or variants.get("other")) if has_state else \
            (variants.get("federal") or variants.get(""))
        pick = pick or variants.get("") or next(iter(variants.values()))
        s = pat.sub(pick, s)
    s = re.sub(r"\b((?:[A-Z]\.)?D\.)\s+of\s+", r"\1 ", s)   # "S.D. of N.Y." -> "S.D. N.Y."
    return " ".join(s.split())


def court_paren_issues(text, m, parallel):
    """Problems with one citation's court-and-date parenthetical. Returns
    (problems, corrected paren or None, fix advice)."""
    paren = m.group("paren")
    d = _CP_DATE.search(paren)
    if not d:
        return [], None, ""
    court = paren[:d.start()].strip().rstrip(",").strip()
    date = paren[d.start():].strip()
    if re.search(r"\b[a-z]{3,}\b", court):           # "decided", "table", "mem." ...
        return [], None, ""
    kind = _rep_kind(m.group("rep"))
    maps = _maps()
    problems, new = [], court
    advice = ""
    if kind == "scotus" and court:
        problems.append("a Supreme Court cite in %s takes only the year; the court is not named (R. 10.4(a))"
                        % m.group("rep"))
        new = ""
    if not court and not parallel:
        if kind == "fed_app":
            problems.append("no court: a court of appeals decision needs its circuit (R. 10.4(a))")
            advice = "add the circuit, e.g. (9th Cir. %s)" % d.group("year")
        elif kind == "fed_trial":
            problems.append("no court: a district or bankruptcy court decision needs its district (R. 10.4(a))")
            advice = "add the court, e.g. (S.D.N.Y. %s) or (Bankr. D. Del. %s)" % (d.group("year"), d.group("year"))
        elif kind == "regional":
            problems.append("no court: %s does not say which state or court decided the case (R. 10.4(b))"
                            % m.group("rep"))
            advice = "add the state, and the court unless it is the state's highest, e.g. (Mich. %s) or (Cal. Ct. App. %s)" % (
                d.group("year"), d.group("year"))
    if kind == "state_official" and court and _rep_key(court) == _rep_key(
            re.sub(r"\s?(?:2d|3d|4th|5th)$", "", m.group("rep"))):
        problems.append("the reporter %s already names the state and its highest court, so the parenthetical gives only the year (R. 10.4(b))"
                        % m.group("rep"))
        new = ""
    if kind == "state_app" and court and re.fullmatch(
            r"(?:%s\s+)?(?:App\.\s*Ct\.|Ct\.\s*App\.|App\.)" % re.escape(m.group("rep").split(" App")[0]),
            court):
        problems.append("the reporter %s already names the court, so the parenthetical gives only the year (R. 10.4(b))"
                        % m.group("rep"))
        new = ""
    if new:
        o = re.search(r"\b(\d*[23])(nd|rd)\b", new)
        if o:
            problems.append("ordinal %r: the Bluebook writes 2d and 3d (R. 6.2(b))" % (o.group(0)))
            new = re.sub(r"\b(\d*[23])(?:nd|rd)\b", r"\1d", new)
        ca = re.search(r"\bC\.?\s?A\.?\s?(\d{1,2})\b|\bCA(\d{1,2})\b", new)
        if ca:
            n = int(ca.group(1) or ca.group(2))
            ordn = {1: "1st", 2: "2d", 3: "3d"}.get(n, "%dth" % n)
            problems.append("%r: courts of appeals are cited as %s Cir. (R. 10.4(a))" % (ca.group(0), ordn))
            new = new.replace(ca.group(0), "%s Cir." % ordn)
        for bad, good in _STATE_VARIANTS.items():
            if re.search(r"(?<![\w.])%s(?![\w.])" % re.escape(bad), new):
                problems.append("%r is not the T10 abbreviation; use %s" % (bad, good))
                new = re.sub(r"(?<![\w.])%s(?![\w.])" % re.escape(bad), good, new)
        for name, abbr in sorted(maps["states"].items(), key=lambda x: -len(x[0])):
            if name.title() != abbr and re.search(r"\b%s\b" % re.escape(name.title()), new):
                problems.append("state name in full; T10 abbreviates %s as %s" % (name.title(), abbr))
                new = re.sub(r"\b%s\b" % re.escape(name.title()), abbr, new)
        if _COURT_WORDS.search(new):
            problems.append("court name spelled out; T7 abbreviates court names (Court -> Ct., Circuit -> Cir., District -> D. for a federal district)")
            new = _abbrev_court(new)
        hs = _HIGHEST_SUP.match(new)
        if hs and hs.group("st").strip() in maps["state_abbrs"] and hs.group("st").strip() != "N.Y.":
            problems.append("a state's highest court is not named in the parenthetical, only the state (R. 10.4(b)); in New York alone the Supreme Court is a trial court")
            new = hs.group("st").strip()
        spaced = _respace_court(new)
        if spaced != new:
            problems.append("spacing: adjacent single capitals are closed up and set off from longer abbreviations (R. 6.1(a))")
            new = spaced
    if not problems:
        return [], None, ""
    corrected = "(%s)" % " ".join(x for x in (new, date) if x)
    if _COURT_WORDS.search(new):
        corrected = None
    return problems, corrected, advice


def court_paren_lint(text, loc):
    out = []
    for m in _CP_CITE.finditer(text):
        pre = text[:m.start()]
        parallel = bool(re.search(r"\d[\d–—\-]*\)?,\s*$", pre))
        problems, corrected, advice = court_paren_issues(text, m, parallel)
        if not problems:
            continue
        fix = advice or ("write the parenthetical as %s" % corrected if corrected
                         else "abbreviate the court per T7 and T10")
        out.append({"rule": "cite-court-paren", "location": loc,
                    "find": _ctx(text, m.start(), m.end()), "exact": m.group(0),
                    "problem": "court/date parenthetical: " + "; ".join(problems),
                    "fix": fix, "severity": "likely"})
    return out


# ---- months in citation dates (T12) --------------------------------------------
_MONTH_DATE = re.compile(
    r"\b(January|February|March|April|August|September|October|November|December|Sept\.?)"
    r"\s+(\d{1,2}),\s+(\d{4})")


def month_lint(text, loc):
    """A month written out (or as 'Sept.') in a citation date: inside a
    parenthetical such as '(last visited …)' or a court-and-date parenthetical, or
    a periodical date followed by ', at <page>'. Dates in prose are left alone."""
    out = []
    months = _maps()["months"]
    for m in _MONTH_DATE.finditer(text):
        before = text[:m.start()]
        open_paren = before.rfind("(")
        in_paren = open_paren > before.rfind(")")
        if in_paren and re.search(r"[“\"]", text[open_paren:m.start()]):
            continue                                  # a quotation inside a parenthetical
        at_page = re.match(r",\s+at\s+[A-Z]?\d", text[m.end():])
        if not (in_paren or at_page):
            continue
        word = m.group(1)
        abbr = "Sep." if word.startswith("Sept") else months[word.lower()]
        out.append({"rule": "cite-month-abbrev", "location": loc,
                    "find": _ctx(text, m.start(), m.end()), "exact": m.group(0),
                    "problem": "month in a citation date: T12 (22nd ed.) abbreviates %s as %s"
                               % (word, abbr),
                    "fix": "write %s %s, %s" % (abbr, m.group(2), m.group(3)),
                    "severity": "likely"})
    return out


# ---- case names (R. 10.2) ------------------------------------------------------
_GEO_PARTY = re.compile(
    r"^(?:(?:City|County|Town|Township|Village|Borough|Parish|State|Commonwealth|People|"
    r"Territory|Government|Mayor)\s+(?:and\s+[A-Z]\w+\s+)?of\b|"
    r".*\b(?:County|City|Parish|Township|Borough|Republic|Kingdom|Emirates)\b|.*\bFederation$)")
_CONNECTORS = {"of", "for", "the", "ex", "rel.", "on", "in", "at", "de", "la", "du", "von", "van"}
_CITE_CLAUSE_END = re.compile(
    r"^\s*(?:$|[.;]|,\s*(?:aff|rev|cert\.|vacated|modified|overruled|abrogated|superseded|"
    r"reh|withdrawn|\d)|\s*\()")
_FULL_CITE_AFTER = re.compile(
    r"^,\s+\d{1,4}\s+[A-Z][^()]{0,40}?(?:\s*\([^()]{1,30}\))?\s+(?:\d{1,5}|_{2,})[^()]{0,40}?\([^()]*\b\d{4}\)")


def _skip_parens(s):
    """Drop leading parentheticals (one level of nesting) from s."""
    while True:
        m = re.match(r"^\s*\((?:[^()]|\([^()]*\))*\)", s)
        if not m:
            return s
        s = s[m.end():]


def _city_only(key):
    """A T10.1 city that is not also a state. R. 10.2.2 would abbreviate it, but
    the rules' own examples in R. 10.6.1 and R. 10.7.1 spell a listed city out in
    a party's name, so the check leaves cities alone."""
    m = _maps()
    return key in m["cities"] and key not in m["states"]


def _party_abbrevs(party):
    """[(original, abbreviation)] for the T6/T10 words left in full in one party
    name. Silent on a party that is a geographic unit as a whole (R. 10.2.2:
    'South Dakota v. Dole', 'Fritz v. County of Los Angeles', 'United States')
    and on a one-word party, which is almost always a surname ('West v. Atkins',
    'English v. Gen. Elec. Co.')."""
    m = _maps()
    bare = party.strip().strip(",")
    low = bare.lower()
    if low in m["t10"] or low in ("united states", "united states of america", "america") \
            or _GEO_PARTY.match(bare):
        return []
    words = bare.split()
    if len(words) < 2:
        return []
    out, i = [], 0
    while i < len(words):
        w = words[i]
        core = w.rstrip(",")
        if not core or core.endswith(".") or "’" in core or "'" in core or core.isupper() \
                or not core[0].isalpha() or "-" in core:
            i += 1
            continue
        if core.lower() in _CONNECTORS:
            i += 1
            continue
        hit = None
        for n in (4, 3, 2):
            if i + n > len(words):
                continue
            phrase = " ".join(x.rstrip(",") for x in words[i:i + n])
            key = phrase.lower()
            if key in m["t10"] and phrase[0].isupper() and not _city_only(key):
                hit = (n, phrase, m["t10"][key])
                break
            if key in m["t6"]:
                hit = (n, phrase, m["t6"][key])
                break
        if hit is None:
            if core == "and":
                hit = (1, core, "&")
            elif i == 0 and core.lower() in m["t6_first_word"]:
                hit = None
            elif core[0].isupper():
                a = (_word_abbr(core, m["t10"]) if core.lower() in m["t10"] and not _city_only(core.lower())
                     else _word_abbr(core, m["t6"]))
                if a and a != core:
                    hit = (1, core, a)
        if hit:
            n, phrase, abbr = hit
            if abbr != phrase:
                out.append((phrase, abbr))
            i += n
        else:
            i += 1
    return out


def _split_parties(name):
    name = re.sub(r"^(?:In re|Ex parte)\s+", "", name.strip())
    parties = []
    for side in re.split(r"\s+v\.\s+", name):
        parties += re.split(r"\s+ex rel\.\s+", side)
    return parties


def case_name_abbrev_lint(text, loc):
    """Case names in FULL citations standing in a citation clause of a footnote:
    words T6 or T10 abbreviate, left in full (R. 10.2.2). Deliberately narrow,
    because a textual sentence keeps its case names in full (R. 10.2.1(c)): the
    name must open a citation clause (classify_case_name says 'full'), and the
    citation must END its clause — a period, a semicolon, subsequent history, a
    parenthetical or another cite after it — so 'Brown v. Board of Education,
    347 U.S. 483 (1954), held …' (a textual sentence) is never flagged."""
    out = []
    for m in CASE_NAME_FMT.finditer(text):
        kind, ns = classify_case_name(text, m.start(1), m.end(1))
        if kind != "full":
            continue
        tail = text[m.end(1):]
        fc = _FULL_CITE_AFTER.match(tail)
        if not fc or not _CITE_CLAUSE_END.match(_skip_parens(tail[fc.end():])):
            continue
        name = text[ns:m.end(1)]
        hits = []
        for party in _split_parties(name):
            hits += _party_abbrevs(party)
        if not hits:
            continue
        fixed = name
        for phrase, abbr in hits:
            fixed = re.sub(r"(?<![\w.])%s(?![\w’'])" % re.escape(phrase), abbr, fixed, count=1)
        out.append({"rule": "cite-case-abbrev", "location": loc,
                    "find": _ctx(text, ns, m.end(1)), "exact": name,
                    "problem": "case name in a citation clause not abbreviated (R. 10.2.2; T6, T10): "
                               + ", ".join("%s → %s" % h for h in hits),
                    "fix": "cite as %s" % fixed, "severity": "likely"})
    return out


_STATE_NAME_ALT = None


def _state_name_alt():
    global _STATE_NAME_ALT
    if _STATE_NAME_ALT is None:
        names = sorted((n.title() for n in _maps()["states"]), key=len, reverse=True)
        _STATE_NAME_ALT = "|".join(re.escape(n) for n in names)
    return _STATE_NAME_ALT


def case_name_rules_lint(text, loc):
    """R. 10.2.1 rules a pattern can decide, in text and citations alike:
    'et al.' in a case name (10.2.1(a)); 'State of', 'Commonwealth of', 'People
    of' before a state's name (10.2.1(f)); 'of America' after 'United States'
    (10.2.1(f))."""
    out = []
    party = r"[A-Z][\w.&'’\-]*(?:\s+(?:[A-Z][\w.&'’\-]*|of|the|&))*"
    for m in re.finditer(r"(?<![\w.])(%s),?\s+et\s+al\.,?\s+v\.\s+[A-Z]" % party, text):
        out.append(_case_rule(text, loc, m.start(), m.end(), m.group(0),
                              "'et al.' in a case name: only the first party on each side is named (R. 10.2.1(a))",
                              "drop 'et al.'"))
    for m in re.finditer(r"\bv\.\s+(%s),?\s+et\s+al\.(?=,?\s+\d|,?\s+\(|[.;])" % party, text):
        out.append(_case_rule(text, loc, m.start(), m.end(), m.group(0),
                              "'et al.' in a case name: only the first party on each side is named (R. 10.2.1(a))",
                              "drop 'et al.'"))
    st = _state_name_alt()
    gov = r"(?:State|Commonwealth|People)\s+of\s+(?:the\s+State\s+of\s+)?(?:%s)" % st
    for m in re.finditer(r"\bv\.\s+(%s)\b|(?<![Oo]f the )(?<![Oo]f )\b(%s)(?=\s+v\.\s)" % (gov, gov), text):
        g = m.group(1) or m.group(2)
        start = m.start(1) if m.group(1) else m.start(2)
        state = re.sub(r"^.*\bof\s+", "", g)
        out.append(_case_rule(text, loc, start, start + len(g), g,
                              "%r in a case name: omit 'State of', 'Commonwealth of' and 'People of' (R. 10.2.1(f))" % g,
                              "write %s, or only %s when citing a decision of that state's own courts"
                              % (state, g.split()[0])))
    for m in re.finditer(r"\bv\.\s+(United States of America)\b|\b(United States of America)(?=\s+v\.\s)", text):
        g = m.group(1) or m.group(2)
        start = m.start(1) if m.group(1) else m.start(2)
        out.append(_case_rule(text, loc, start, start + len(g), g,
                              "'of America' after 'United States' is omitted in a case name (R. 10.2.1(f))",
                              "write United States"))
    return out


def _case_rule(text, loc, a, b, exact, problem, fix):
    return {"rule": "cite-case-name", "location": loc, "find": _ctx(text, a, b),
            "exact": exact, "problem": problem, "fix": fix, "severity": "likely"}


def citation_form_lint(text, loc, in_footnote=True):
    """Every table-driven check over one passage. Court parentheticals and the
    R. 10.2.1 case-name rules run everywhere; month and case-name abbreviation
    checks only in footnotes, where the citations are."""
    out = court_paren_lint(text, loc) + case_name_rules_lint(text, loc)
    out += (federal_statute_lint(text, loc) + constitution_lint(text, loc) + subdivision_lint(text, loc)
            + history_phrase_lint(text, loc) + judge_paren_lint(text, loc))
    if in_footnote:
        out += (month_lint(text, loc) + case_name_abbrev_lint(text, loc) + state_statute_lint(text, loc)
                + _restatement_subject(text, loc))
    return out


# ---- Table T1: jurisdictions (statutes, courts) ---------------------------------
# The statute check reads bluebook_t1_codes.json: for each T1 jurisdiction, its
# code-form templates ('Cal. <Subject> Code § x (West <year>)'), the code names
# and publishers they give, and the subject abbreviations that fill them. That
# file is built by build_t1_codes() from the T1 pages themselves
# (bluebook_t1.json), which only the private repository keeps; where that file
# is present, 'citeform.py t1' prints the whole page.
_HERE = os.path.dirname(os.path.abspath(__file__))
_T1_FILE = os.path.join(_HERE, "bluebook_t1.json")
_T1_CODES_FILE = os.path.join(_HERE, "bluebook_t1_codes.json")
_T1 = None
_T1_CODES = None
_T1_CACHE = {}


def bluebook_t1():
    """The T1 pages whole, or None where they are not installed."""
    global _T1
    if _T1 is None:
        if not os.path.exists(_T1_FILE):
            return None
        with open(_T1_FILE, encoding="utf-8") as f:
            _T1 = json.load(f)
    return _T1


def bluebook_t1_codes():
    global _T1_CODES
    if _T1_CODES is None:
        with open(_T1_CODES_FILE, encoding="utf-8") as f:
            _T1_CODES = json.load(f)
    return _T1_CODES


def t1_page(name):
    """The T1 jurisdiction for a name or abbreviation ('New York', 'N.Y.', 'ny',
    'federal', 'T1.2'). Returns (slug, entry) or (None, None): the whole page
    where bluebook_t1.json is installed, else the jurisdiction's entry in
    bluebook_t1_codes.json (title, url, forms)."""
    full = bluebook_t1()
    pages = full["pages"] if full else bluebook_t1_codes()["jurisdictions"]
    key = re.sub(r"[^a-z0-9]", "", name.lower())
    alias = {"federal": "t1-1", "us": "t1-1", "unitedstates": "t1-1", "t11": "t1-1",
             "agencies": "t1-2", "t12": "t1-2", "tribal": "t1-5", "t15": "t1-5"}
    if key in alias:
        key = alias[key]
    for slug, page in pages.items():
        title = page["title"]
        m = re.match(r"^(.*?)\s*\((.*?)\)$", title)
        names = {slug.split("/")[-1][:len(key)] if key.startswith("t1-") else ""}
        if m:
            names |= {re.sub(r"[^a-z0-9]", "", m.group(1).lower()),
                      re.sub(r"[^a-z0-9]", "", m.group(2).lower())}
        if key in names or slug.split("/")[-1].startswith(key + "-") or slug.startswith(key):
            return slug, page
    return None, None


def t1_section(text, which):
    """One part of a T1.3 page: 'statutes' (statutory compilations), 'session'
    (session laws), 'admin' (administrative compilation and register), or
    'courts' (everything before the statutes)."""
    heads = {"statutes": r"Statutory compilations?", "session": r"Session laws",
             "admin": r"Administrative compilation", "register": r"Administrative register"}
    starts = {k: re.search(r"(?m)^" + v, text) for k, v in heads.items()}
    order = sorted((m.start(), k) for k, m in starts.items() if m)
    if which == "courts":
        return text[:order[0][0]] if order else text
    if not starts.get(which):
        return ""
    a = starts[which].start()
    later = [s for s, _ in order if s > a]
    return text[a:later[0] if later else len(text)]


_TPL = re.compile(r"(?:^|\t)\s*((?:<[^>\n]+>\s*)?[A-Z][^\t]*?(?:§|¶|\bart\.|\bch\.|\btit\.|<rule|<act|<sec)"
                  r"[^\t]*?\((?:[^()]|\n)*?<year>[^()]*\))", re.M)
_SUBJ = re.compile(r"(?m)^([A-Z][^\t\n<]*?(?:\n[^\t\n<]+?)?)\t([^\t\n<]+)$")
_SLOT = re.compile(r"<(?:subject|Subject|law)>")
_PUBLISHERS = ("West", "LexisNexis", "Deering", "McKinney", "Consol.", "Vernon", "Michie", "Purdon")


def _tpl_name(tpl):
    """'Cal. <Subject> Code § x (West <year>)' -> ('Cal. <Subject> Code', 'West')."""
    t = re.sub(r"^(?:<[^>]+>\s*)+", "", tpl)
    name = re.split(r"\s(?=§|¶|tit\.|ch\.|art\.|<(?!subject|Subject|law)[^>]*>)", t, maxsplit=1)[0]
    name = re.sub(r"^PA\.", "Pa.", name.strip())
    pub = re.search(r"\(([^()]*)<year>[^()]*\)\s*$", tpl)
    return name, (pub.group(1).strip() if pub else "")


def _state_codes():
    """{state abbreviation: {code name: set of publishers}} from T1.3 (and the
    territories in T1.4). '' in the set means the form takes no publisher."""
    if "codes" not in _T1_CACHE:
        _T1_CACHE["codes"] = {st: {n: set(p) for n, p in names.items()}
                              for st, names in bluebook_t1_codes()["codes"].items()}
    return _T1_CACHE["codes"]


def _parse_state_codes(t1):
    codes = {}
    for slug, page in t1["pages"].items():
        if not slug.startswith(("t1-3-", "t1-4-")):
            continue
        m = re.match(r"^.*?\((.*?)\)$", page["title"])
        if not m:
            continue
        st = m.group(1)
        sec = t1_section(page["text"], "statutes")
        names, slotted = {}, []
        for para in re.split(r"\n\s*\n", sec):
            tpls = [re.sub(r"\s+", " ", x.group(1)).strip() for x in _TPL.finditer(para)]
            here = []
            for tpl in tpls:
                name, pub = _tpl_name(tpl)
                if _SLOT.search(name):
                    here.append((name, pub))
                else:
                    names.setdefault(name, set()).add(pub)
            if here:
                slotted = here
            for full, abbr in _SUBJ.findall(para):
                if "<year>" in abbr or len(abbr) > 45 or not slotted:
                    continue
                if abbr.startswith(st + " "):          # a row that is itself a template
                    continue
                for name, pub in slotted:
                    names.setdefault(" ".join(_SLOT.sub(abbr.strip(), name).split()), set()).add(pub)
        if names:
            codes[st] = names
    return codes


def _subject_names():
    """{state: {full subject name (lower case): abbreviation}} for the subject-code
    states, to turn 'Cal. Business and Professions Code' into 'Cal. Bus. & Prof. Code'."""
    return bluebook_t1_codes()["subjects"]


def _parse_subject_names(t1):
    out = {}
    for slug, page in t1["pages"].items():
        m = re.match(r"^.*?\((.*?)\)$", page["title"])
        if not (m and slug.startswith(("t1-3-", "t1-4-"))):
            continue
        sec = t1_section(page["text"], "statutes")
        for full, abbr in _SUBJ.findall(sec):
            full = re.sub(r"\s*\(.*?\)\s*", " ", " ".join(full.split())).strip()
            if "<" not in abbr and len(abbr) <= 45:
                out.setdefault(m.group(1), {})[full.lower()] = abbr.strip()
    return out


def _parse_forms(text):
    return [re.sub(r"\s+", " ", x.group(1)).strip() for x in _TPL.finditer(t1_section(text, "statutes"))]


def statute_forms(state):
    """Every T1.3 code form for a state, as printable lines."""
    slug, page = t1_page(state)
    if not page:
        return []
    return _parse_forms(page["text"]) if "text" in page else list(page["forms"])


def build_t1_codes(t1=None):
    """bluebook_t1_codes.json's contents, parsed from the T1 pages: the table
    data the statute check needs, without the pages' text."""
    t1 = t1 or bluebook_t1()
    return {
        "_about": ("The code forms of Table T1 of The Bluebook (22nd ed.): for each jurisdiction, the "
                   "statutory-compilation forms it gives, the code names and publishers those forms take, "
                   "and the subject abbreviations that fill a '<Subject>' slot. Built by "
                   "citeform.build_t1_codes() from the T1 pages; read by the statute check and by "
                   "'citeform.py t1'. Read by scripts only, never by a model."),
        "edition": t1.get("edition", "22nd"), "retrieved": t1.get("retrieved"),
        "jurisdictions": {slug: {"title": p["title"], "url": p["url"], "forms": _parse_forms(p["text"])}
                          for slug, p in t1["pages"].items()},
        "codes": {st: {n: sorted(ps) for n, ps in sorted(names.items())}
                  for st, names in sorted(_parse_state_codes(t1).items())},
        "subjects": {st: dict(sorted(v.items())) for st, v in sorted(_parse_subject_names(t1).items())},
    }


_STATE_CITE = None


def _statute_state_variants():
    """Misspelled state abbreviations a code citation may open with: the court
    check's list ('Calif.', 'Penn.', 'W.Va.') and every one-word abbreviation
    without its period ('Ky', 'Mo'). -> {variant: T10 form}."""
    out = {k: v for k, v in _STATE_VARIANTS.items() if v in _state_codes()}
    for st in _state_codes():
        if re.fullmatch(r"[A-Z][a-z]+\.", st):
            out.setdefault(st[:-1], st)
    return out


def _state_cite_re():
    global _STATE_CITE
    if _STATE_CITE is None:
        abbrs = sorted(list(_state_codes()) + list(_statute_state_variants()), key=len, reverse=True)
        _STATE_CITE = re.compile(
            r"(?<![\w.’'])(?P<st>" + "|".join(re.escape(a) for a in abbrs) + r")"
            r"(?P<rest>(?:,?\s+(?:[A-Z][\w’'.&/-]*|&|and|of|the))*?)"
            r",?\s+(?P<sym>§§?|¶|tit\.|ch\.|art\.|\d+/)")
    return _STATE_CITE


_NOT_A_CODE = re.compile(r"\b(?:Const|R|Regs?|Admin|Ct|Op|Att[’']y|Exec|Order|Acts?|Laws?\s+\d|Sess|Legis|"
                         r"Reg|Bd|Comm[’']n|Dep[’']t|Rptr|App|Super|Dist|Cnty|Mun|Gen\.\s+Assemb)\.?(?:\s|$)")


def _year_paren(text, pos):
    """The parenthetical after a code section ('§ 187(a) (West 2020)'), or None
    when the citation ends without one. Returns (publisher, start, end)."""
    m = re.match(r"(?:§§?\s*)?[\w.:/–—-]+(?:\([\w.]+\))*(?:,\s*[\w.:–—-]+(?:\([\w.]+\))*)*"
                 r"(?:\s+(?:&|and|to)\s+[\w.:–—-]+)?"
                 r"(?:\s+(?:note|app\.|at|§§?)(?:\s+[\w.:–—-]+)?)*\s*(\(([^()]*)\))?", text[pos:])
    if not m or not m.group(1):
        return None
    inner = m.group(2)
    if not re.search(r"\b1[6-9]\d\d|\b20\d\d|Supp\.", inner):
        return None
    pub = re.sub(r"\b(?:Supp\.?|Cum\.|Repl\.|Vol\.|\d{4}(?:[–-]\d{2,4})?|&|through|Westlaw|Lexis)\b.*$", "", inner)
    return pub.strip(" ,"), pos + m.start(1), pos + m.end(1)


def state_statute_lint(text, loc):
    """A state code cited in a form T1.3 does not give: a code name it does not
    list ('Cal. Pen. Code', 'N.Y. Penal Code', 'Tex. Penal Code' without Ann.),
    or a year parenthetical that leaves out a publisher every form of that code
    names, or names one when no form does (R. 12.3.1(d)). A missing year is
    reported too (R. 12.3.2)."""
    codes, subjects = _state_codes(), _subject_names()
    out = []
    variants = _statute_state_variants()
    for m in _state_cite_re().finditer(text):
        st = m.group("st")
        name = " ".join((st + " " + m.group("rest")).split()).rstrip(",")
        if st in variants and st not in codes:
            if name == st or not re.search(r"\b(?:Code|Stat|Laws?|C\.P\.L\.R|Codified)\b", name) \
                    or _NOT_A_CODE.search(name[len(st):] + " "):
                continue
            st2 = variants[st]
            fixed = st2 + name[len(st):]
            out.append({"rule": "cite-statute", "location": loc,
                        "find": _ctx(text, m.start(), m.end("rest")), "exact": name,
                        "problem": "the state is abbreviated %s in a code citation (T1.3, T10)" % st2,
                        "fix": "write %s" % (fixed if fixed in codes[st2] else
                                             (_suggest_code(st2, fixed, codes[st2], _subject_names().get(st2, {}))
                                              or fixed)),
                        "severity": "likely"})
            continue
        if name == st or not re.search(r"\b(?:Code|Stat|Laws?|C\.P\.L\.R|Codified)\b", name):
            continue
        if _NOT_A_CODE.search(name[len(st):] + " "):
            continue
        before = text[max(0, m.start() - 40):m.start()]
        # Not a code citation: session laws (a year before the state, 'Laws ch.'),
        # a city's code (the city before the state, R. 12.9.2), or a section named
        # inside '(to be codified at …)' (R. 12.4(f)).
        if re.search(r"\b(?:1[6-9]\d\d|20\d\d)\s+$", before) or re.search(r"codified\s+at\s+$", before) \
                or (before.endswith(", ") and text[m.end("st"):m.end("st") + 1] == ","):
            continue
        allowed = codes[st]
        if name not in allowed and name not in _ALSO_ACCEPTED:
            fix = _suggest_code(st, name, allowed, subjects.get(st, {}))
            forms = sorted(allowed)
            out.append({"rule": "cite-statute", "location": loc,
                        "find": _ctx(text, m.start(), m.end("rest")), "exact": name,
                        "problem": "'%s' is not a code name T1.3 gives for %s" % (name, st),
                        "fix": ("write %s" % fix) if fix else
                               ("T1.3 forms: " + "; ".join(forms[:6]) + ("; …" if len(forms) > 6 else "")),
                        "severity": "likely"})
            continue
        pubs = allowed.get(name) or _ALSO_ACCEPTED[name]
        pos = m.start("sym")
        lead = re.match(r"(?:(?:tit|ch|art)\.\s*[\w.:-]+(?:,\s*|\s+(?=app\.|§)))+", text[pos:])
        yp = _year_paren(text, pos + (lead.end() if lead else 0))
        if yp is None:
            if not re.search(r"\bnote\b|\bId\.|\bid\.", text[max(0, m.start() - 6):m.start()]):
                need = sorted(p for p in pubs if p)
                out.append({"rule": "cite-statute", "location": loc,
                            "find": _ctx(text, m.start(), m.end()), "exact": name,
                            "problem": "a state code citation gives the code's year (R. 12.3.2)"
                                       + ("" if "" in pubs else ", and for %s the publisher (R. 12.3.1(d))" % name),
                            "fix": "add (%s<year>) after the section" %
                                   ("" if "" in pubs else (" or ".join(need) + " ")),
                            "severity": "likely"})
            continue
        pub, a, b = yp
        if re.search(r"\bthrough\b", text[a:b]) and pub not in pubs:
            pass                             # a database's currency note (R. 12.5(a))
        elif pub and "" in pubs and len(pubs) == 1:
            out.append({"rule": "cite-statute", "location": loc, "find": _ctx(text, a, b),
                        "exact": text[a:b],
                        "problem": "%s is the official code; T1.3 gives it no publisher (R. 12.3.1(d))" % name,
                        "fix": "drop '%s' from the parenthetical (or, for the annotated code, use its T1.3 name)" % pub,
                        "severity": "likely"})
        elif not pub and "" not in pubs:
            out.append({"rule": "cite-statute", "location": loc, "find": _ctx(text, a, b),
                        "exact": text[a:b],
                        "problem": "%s is a privately published code: T1.3 puts the publisher in the year "
                                   "parenthetical (R. 12.3.1(d))" % name,
                        "fix": "write (%s <year>)" % " or ".join(sorted(pubs)),
                        "severity": "likely"})
    return out


# Forms the rules' own examples use though T1.3 now gives another (R. 12.1 cites a
# Pennsylvania statute as 'Pa. Stat. Ann.'; T1.3 gives 'Pa. Stat. and Cons. Stat. Ann.').
_ALSO_ACCEPTED = {"Pa. Stat. Ann.": {"West"}}


def _suggest_code(st, name, allowed, subjects):
    import difflib
    body = name[len(st):].strip()
    # 'Cal. Business and Professions Code' -> subject abbreviation
    for tail in (" Code Ann.", " Code", " Law"):
        if body.endswith(tail):
            full = body[:-len(tail)].strip(" ,").lower().replace("&", "and")
            if full in subjects:
                for cand in (st + " " + subjects[full] + tail, st + " " + subjects[full] + " Code",
                             st + " " + subjects[full] + " Code Ann.", st + " " + subjects[full] + " Law"):
                    if cand in allowed:
                        return cand
    for cand in (name.replace(" Ann.", ""), name + " Ann.", name.replace(" Code", " Law"),
                 name.replace(" Law", " Code"), name.replace(" Code", " Code Ann.")):
        if cand != name and cand in allowed:
            return cand
    close = difflib.get_close_matches(name, list(allowed), n=1, cutoff=0.82)
    return close[0] if close else None


# ---- federal statutes, rules, restatements (R. 12, T1.1) --------------------------
_FED_STATUTE = [
    (re.compile(r"\b\d+\s+(USC|U\.S\.C(?!\.)|U\.S\. Code)(?=\s|,|§)"),
     "the United States Code is abbreviated U.S.C. (T1.1)", lambda m: "write U.S.C."),
    (re.compile(r"\b\d+\s+U\.S\.C\.[AS]?\.?\s+(?=\d)"),
     "a U.S.C. citation needs the section symbol (R. 12.3, R. 6.2(c))", lambda m: "write § before the section number"),
    (re.compile(r"\bU\.S\.C\.[AS]?\.?\s+([Ss]ec(?:tion|s?\.)|[Ss]ections)\s+(?=\d)"),
     "in a citation the section is the symbol, not the word (R. 6.2(c))", lambda m: "write § (§§ for several)"),
    (re.compile(r"\bU\.S\.C\.A\.\s+§§?\s*[\w.()–-]+(?:,\s*[\w.()–-]+)*\s+\(((?:Supp\.\s+)?\d{4}[^()]*)\)"),
     "U.S.C.A. is West's code: the publisher goes in the parenthetical (R. 12.3.1(d))",
     lambda m: "write (West %s)" % m.group(1)),
    (re.compile(r"\bU\.S\.C\.S\.\s+§§?\s*[\w.()–-]+(?:,\s*[\w.()–-]+)*\s+\(((?:Supp\.\s+)?\d{4}[^()]*)\)"),
     "U.S.C.S. is LexisNexis's code: the publisher goes in the parenthetical (R. 12.3.1(d))",
     lambda m: "write (LexisNexis %s)" % m.group(1)),
    (re.compile(r"\bU\.S\.C\.\s+§§?\s*[\w.()–-]+(?:,\s*[\w.()–-]+)*\s+\((West|LexisNexis)\b"),
     "U.S.C. is the official code: a publisher belongs only with U.S.C.A. (West) or U.S.C.S. (LexisNexis)",
     lambda m: "cite U.S.C. with no publisher, or write U.S.C.A. / U.S.C.S."),
    (re.compile(r"\b(?:Pub\.\s?L\.|P\.\s?L\.|Public Law)\s+(?!No\.)(\d{2,3}-\d+)"),
     "a public law is cited 'Pub. L. No.' (R. 12.4, T1.1)", lambda m: "write Pub. L. No. %s" % m.group(1)),
    (re.compile(r"\bPub\.\s?L\.\s?No\.\s?(\d{2,3})\s?[–—]\s?(\d+)"),
     "public law numbers take a hyphen (Pub. L. No. 91-190)", lambda m: "write Pub. L. No. %s-%s" % m.groups()),
    (re.compile(r"\bIRC\s+§"), "the Internal Revenue Code is I.R.C. (R. 12.9.1)", lambda m: "write I.R.C. §"),
    (re.compile(r"\b(FRCP|F\.R\.C\.P\.|Fed\.\s?R\.\s?Civ\.\s?Proc\.|Fed\.R\.Civ\.P\.)(?=\s*\d)"),
     "the civil rules are Fed. R. Civ. P. (R. 12.9.3)", lambda m: "write Fed. R. Civ. P."),
    (re.compile(r"\b(FRCrP|F\.R\.Cr(?:im)?\.P\.|Fed\.\s?R\.\s?Crim\.\s?Proc\.|Fed\.R\.Crim\.P\.)(?=\s*\d)"),
     "the criminal rules are Fed. R. Crim. P. (R. 12.9.3)", lambda m: "write Fed. R. Crim. P."),
    (re.compile(r"\b(FRAP|F\.R\.A\.P\.|Fed\.\s?R\.\s?App\.\s?Proc\.|Fed\.R\.App\.P\.)(?=\s*\d)"),
     "the appellate rules are Fed. R. App. P. (R. 12.9.3)", lambda m: "write Fed. R. App. P."),
    (re.compile(r"\b(FRE|F\.R\.E\.|Fed\.\s?R\.\s?Evidence|Fed\.R\.Evid\.)(?=\s*\d)"),
     "the evidence rules are Fed. R. Evid. (R. 12.9.3)", lambda m: "write Fed. R. Evid."),
    (re.compile(r"\((Am\.\s?L(?:aw)?\.\s?Inst\.|American Law Institute|ALI)(?=[ ,]+(?:\d{4}|Tentative|Proposed|Council|Discussion|Preliminary))"),
     "the 22nd edition gives the American Law Institute as A.L.I. (R. 12.9.4)", lambda m: "write (A.L.I."),
    (re.compile(r"\bRestatement\s+(First|Second|Third|Fourth)\s+(?=of\b|\()"),
     "the series goes in parentheses: Restatement (Second) of … (R. 12.9.4)",
     lambda m: "write Restatement (%s)" % m.group(1)),
    (re.compile(r"\b((?:Restatement\s+\((?:First|Second|Third|Fourth)\)\s+of\s+[^§()]{2,60}?|Model Penal Code|"
                r"Model Rules of Pro(?:fessional|\.)\s+Conduct\s+r\.)\s*§?\s*[\w.-]+"
                r"(?:\s+(?:cmt\.|illus\.|note|reporter[’']s note)\s*[\w.]*)*\s+)\(((?:\d{4}))\)"),
     "a restatement or model code names its author in the year parenthetical (R. 12.9.4)",
     lambda m: "write (A.L.I. %s)" % m.group(2) if not m.group(1).startswith("Model Rules")
     else "write (A.B.A. %s)" % m.group(2)),
    (re.compile(r"\bU\.S\.S\.G\.\s+§"),
     "law review form for the Guidelines is U.S. Sent’g Guidelines Manual (R. 12.9.4)",
     lambda m: "write U.S. Sent’g Guidelines Manual § … (U.S. Sent’g Comm’n <year>)"),
]


def _restatement_subject(text, loc):
    """'Restatement (Second) of Contracts' -> 'Conts.': R. 12.9.4 abbreviates the
    title's words by T6."""
    out = []
    t6 = _maps()["t6"]
    for m in re.finditer(r"\bRestatement\s+\((?:First|Second|Third|Fourth)\)\s+of\s+([A-Z][A-Za-z ,&’']+?)(?=\s*(?:§|:|\(|$|,\s*§))", text):
        words = m.group(1).split()
        new = [(_word_abbr(w, t6) if w[0].isupper() and _word_abbr(w, t6) else w) for w in words]
        new = ["L." if w in ("Law", "Laws") else w for w in new]
        if new != words:
            out.append({"rule": "cite-statute", "location": loc,
                        "find": _ctx(text, m.start(1), m.end(1)), "exact": m.group(1),
                        "problem": "a restatement's title is abbreviated by T6 (R. 12.9.4)",
                        "fix": "write %s" % " ".join(new), "severity": "likely"})
    return out


def federal_statute_lint(text, loc):
    out = []
    for pat, problem, fix in _FED_STATUTE:
        for m in pat.finditer(text):
            out.append({"rule": "cite-statute", "location": loc,
                        "find": _ctx(text, m.start(), m.end()), "exact": m.group(0),
                        "problem": problem, "fix": fix(m), "severity": "likely"})
    return out


# ---- constitutions (R. 11, T16) -------------------------------------------------
_ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX",
          10: "X", 11: "XI", 12: "XII", 13: "XIII", 14: "XIV", 15: "XV", 16: "XVI", 17: "XVII",
          18: "XVIII", 19: "XIX", 20: "XX", 21: "XXI", 22: "XXII", 23: "XXIII", 24: "XXIV",
          25: "XXV", 26: "XXVI", 27: "XXVII"}
_CONST = re.compile(r"\b(?P<who>U\.S\.|US|[A-Z][a-z]+\.(?:\s[A-Z][a-z]*\.)?)\s?(?P<c>Const\.|Constitution)"
                    r"(?P<comma>,?)\s+(?P<part>[Aa]rts\.|[Aa]mends\.|Art(?:icle|\.)?|art(?:icle)?\.?|Amend(?:ment|\.)?|amend(?:ment)?\.?|"
                    r"[Pp]mbl\.|[Pp]reamble)\s*(?P<num>[IVXLC]+\b|\d+)?"
                    r"(?P<tail>(?:,?\s*(?:§|[Ss]ec(?:tion|\.)?|Sec)\s*\d+[a-z]?)?(?:,\s*(?:cl\.|Cl\.|[Cc]lause)\s*\d+)?)")


def constitution_lint(text, loc):
    """U.S. Const. art. I, § 8, cl. 3 / U.S. Const. amend. XIV, § 1: lower-case
    'art.', 'amend.' and 'cl.' (T16), the section symbol, no comma after
    'Const.', and Roman numerals for the federal articles and amendments."""
    out = []
    for m in _CONST.finditer(text):
        who, part, num, tail = m.group("who"), m.group("part"), m.group("num"), m.group("tail")
        federal = who in ("U.S.", "US")
        kind = "amend." if part.lower().startswith("amend") else (
            "pmbl." if part.lower().startswith(("pmbl", "pream")) else "art.")
        if part.lower() in ("arts.", "amends."):
            kind = part.lower()
        new_num = num
        if federal and num and num.isdigit() and int(num) in _ROMAN:
            new_num = _ROMAN[int(num)]
        new_tail = re.sub(r"^,?\s*(?:§|[Ss]ec(?:tion|\.)?|Sec)\s*(?=\d)", ", § ", tail)
        new_tail = re.sub(r"(?:Cl\.|[Cc]lause)\s*(?=\d)", "cl. ", new_tail)
        new = ("U.S." if federal else who) + " Const. " + kind + (" " + new_num if new_num else "") + new_tail
        if new != m.group(0) and not (m.group("c") == "Constitution" and not federal and m.group("comma")):
            if m.group("c") == "Constitution" and not re.search(r"(?:^|[;.]\s*|\b(?:See|see|Cf\.|cf\.|also|e\.g\.,|generally|compare|Compare))\s*$",
                                                                    text[max(0, m.start() - 25):m.start()]):
                continue                     # 'the U.S. Constitution, Article I' in prose
            out.append({"rule": "cite-constitution", "location": loc,
                        "find": _ctx(text, m.start(), m.end()), "exact": m.group(0),
                        "problem": "constitution citation form (R. 11; T16 'art.', 'amend.', 'cl.'; § in citations)",
                        "fix": "write %s" % new, "severity": "likely"})
    return out


# ---- pages, footnotes, sections (R. 3.2, R. 3.3, T16) ------------------------------
_SUBDIV = [
    (re.compile(r"(?<=\d)\s+(nn?)\.\s+(?=\d)"),
     "no space between 'n.' and the footnote number (R. 3.2(b))", lambda m: "write %s." % m.group(1) + "N"),
    (re.compile(r"(?<=\d)\s+(?:fn|FN|Fn)\.?\s*(\d+)"),
     "a footnote is cited 'n.' (R. 3.2(b), T16)", lambda m: "write n.%s" % m.group(1)),
    (re.compile(r"(?<=\d)\s+(?:footnote|note)\s+(\d+)(?=[\s,.;)])"),
     "in a citation a footnote is 'n.' (R. 3.2(b), T16)", lambda m: "write n.%s" % m.group(1)),
    (re.compile(r"(?:,|\bId\.|\bid\.)\s+at\s+pp?\.\s*(?=\d)"),
     "page numbers take no 'p.' or 'pp.' after 'at' (R. 3.2(a))", lambda m: "write at N"),
    (re.compile(r"(?:\b[Ii]d\.|,)\s+at\s+(?:§§?|¶¶?)"),
     "no 'at' before a section or paragraph symbol (R. 3.3)", lambda m: "drop 'at'"),
    (re.compile(r"§§?\s*[\w.:()-]+\s+et\s+seq(?:\.(?!,)|(?![.,]))"),
     "the 22nd edition gives inclusive sections, not 'et seq.' (R. 3.3(b))",
     lambda m: "cite the sections inclusively (§§ N–M)"),
    (re.compile(r"(?<!§)§\s+(\d+[a-z]?)\s?[–—]\s?(\d+[a-z]?)\b"),
     "several sections take two symbols (R. 3.3(b))", lambda m: "write §§ %s–%s" % m.groups()),
]
_DOUBLE_ONE = re.compile(r"§§\s+(?=([\w.:-]+(?:\([\w.]+\))*))\1(?=\s*(?:\(|\.\s|\.$|;|$))(?!\s*(?:–|—|-|,|to\b|and\b|&))")


def subdivision_lint(text, loc):
    out = []
    for pat, problem, fix in _SUBDIV:
        for m in pat.finditer(text):
            out.append({"rule": "cite-subdivision", "location": loc,
                        "find": _ctx(text, m.start(), m.end()), "exact": m.group(0).strip(),
                        "problem": problem, "fix": fix(m), "severity": "likely"})
    for m in _DOUBLE_ONE.finditer(text):
        if re.search(r"[–—,]|\bto\b", m.group(1)):
            continue
        out.append({"rule": "cite-subdivision", "location": loc,
                    "find": _ctx(text, m.start(), m.end()), "exact": m.group(0),
                    "problem": "one section takes one symbol (R. 3.3(b))",
                    "fix": "write § %s" % m.group(1), "severity": "likely"})
    return out


# ---- subsequent history phrases (T8, R. 10.7) --------------------------------------
_APOS = "[’']"
_T8_SPELLED = [
    (r"affirmed", "aff’d,"), (r"reversed", "rev’d,"), (r"affirming", "aff’g"), (r"reversing", "rev’g"),
    (r"certiorari denied", "cert. denied,"), (r"cert\.\s+den\.|cert\s+den(?:ied|\.)?", "cert. denied,"),
    (r"certiorari granted", "cert. granted,"), (r"cert granted", "cert. granted,"),
    (r"rehearing denied", "reh’g denied,"), (r"rehearing granted", "reh’g granted,"),
    (r"reh" + _APOS + r"g den\.", "reh’g denied,"),
    (r"aff" + _APOS + r"d in part,? rev" + _APOS + r"d in part", None),
]
_T8_TAKES_COMMA = None


def _t8():
    global _T8_TAKES_COMMA
    if _T8_TAKES_COMMA is None:
        rows = bluebook_tables()["T8"]["rows"]
        comma, bare = [], []
        for r in rows:
            body = r.rstrip(",")
            alt = re.match(r"^(.*?)(\S+) \[(\w+)\]$", body)   # 'reh’g granted [denied]'
            forms = ([alt.group(1) + alt.group(2), alt.group(1) + alt.group(3)] if alt
                     else _bracket_forms(body))
            for form in forms:
                (comma if r.endswith(",") else bare).append(form.strip())
        _T8_TAKES_COMMA = (comma, bare)
    return _T8_TAKES_COMMA


def _t8_re(phrase):
    return re.escape(phrase).replace("’", _APOS).replace(r"\ ", r"\s+")


def history_phrase_lint(text, loc):
    """Prior and subsequent history after a case citation, by T8: phrases spelled
    out ('affirmed,' for 'aff’d,'), a comma missing after a phrase that takes
    one ('cert. denied 510 U.S.'), or one added after a phrase that takes a
    direct object ('rev’g, 100 F.3d')."""
    out = []
    after_cite = r"(?<=\))\s*,\s+"
    for pat, form in _T8_SPELLED:
        if form is None:
            continue
        for m in re.finditer(after_cite + r"(" + pat + r")(?=,|\s+(?:\d|sub\s+nom\.|on\b|[A-Z]))", text):
            out.append({"rule": "cite-history", "location": loc,
                        "find": _ctx(text, m.start(1), m.end(1)), "exact": m.group(1),
                        "problem": "subsequent history uses T8's phrases (R. 10.7)",
                        "fix": "write %s" % form, "severity": "likely"})
    comma, bare = _t8()
    for phrase in sorted(comma, key=len, reverse=True):
        for m in re.finditer(r"(?<=[\s,])(" + _t8_re(phrase) + r")\s+(?=\d+\s+[A-Z])", text):
            longer = [p for p in comma + bare if len(p) > len(phrase) and
                      re.match(_t8_re(p), text[m.start(1):])]
            if longer:
                continue
            out.append({"rule": "cite-history", "location": loc,
                        "find": _ctx(text, m.start(1), m.end()), "exact": m.group(1),
                        "problem": "'%s' is followed by a comma (T8)" % phrase,
                        "fix": "write %s," % phrase, "severity": "likely"})
    for phrase in bare:
        for m in re.finditer(r"(?<=[\s,])(" + _t8_re(phrase) + r"),\s", text):
            out.append({"rule": "cite-history", "location": loc,
                        "find": _ctx(text, m.start(1), m.end()), "exact": m.group(0).strip(),
                        "problem": "'%s' takes a direct object, so no comma follows it (T8)" % phrase,
                        "fix": "write %s" % phrase, "severity": "likely"})
    return out


# ---- judges in parentheticals (R. 9, T11) ----------------------------------------
_OPINION = r"(dissenting|concurring|in\s+chambers|statement\s+respecting|respecting)"
_NAME = r"([A-Z][a-zA-Z’'-]+(?:\s+[A-Z][a-zA-Z’'-]+)?)"
_JUDGE_PAREN = [
    (re.compile(r"\((Chief\s+Justice|Chief\s+Judge|Justice|Judge|C\.J\.|J\.)\s+" + _NAME + r",?\s+" + _OPINION),
     lambda m: "(%s, %s, %s" % (m.group(2), "C.J." if m.group(1).startswith(("Chief", "C.J")) else "J.",
                               m.group(3))),
    (re.compile(r"\((Justices|Judges)\s+" + _NAME + r"\s+(?:and|&)\s+" + _NAME + r",?\s+" + _OPINION),
     lambda m: "(%s & %s, JJ., %s" % (m.group(2), m.group(3), m.group(4))),
    (re.compile(r"\(" + _NAME + r",?\s+(J|C\.\s?J|CJ|JJ)\.?,?\s+" + _OPINION),
     lambda m: "(%s, %s, %s" % (m.group(1), {"CJ": "C.J.", "C. J": "C.J.", "C.J": "C.J."}.get(m.group(2), m.group(2) + "."),
                               m.group(3))),
    (re.compile(r"\(" + _NAME + r"\s+and\s+" + _NAME + r",\s+JJ\.,\s+" + _OPINION),
     lambda m: "(%s & %s, JJ., %s" % (m.group(1), m.group(2), m.group(3))),
]


def judge_paren_lint(text, loc):
    out, seen = [], set()
    for pat, fix in _JUDGE_PAREN:
        for m in pat.finditer(text):
            want = fix(m)
            if m.group(0) == want or m.start() in seen:
                continue
            seen.add(m.start())
            out.append({"rule": "cite-judge", "location": loc,
                        "find": _ctx(text, m.start(), m.end()), "exact": m.group(0),
                        "problem": "a judge in a parenthetical is 'Name, J.,' (R. 9(a), T11)",
                        "fix": "write %s" % want, "severity": "likely"})
    return out


_ROLLUP_MIN = 8


def citation_form_rollup(findings, listed=12):
    """A draft that never abbreviates case names in citations would get one
    finding per citation. Past _ROLLUP_MIN of one kind, keep the first `listed`
    as findings and say the rest in ONE convention row: the fix is a pass over
    the citations, not a list to work through. Returns (findings, conventions)."""
    conventions, kept = [], []
    by_rule = {}
    for f in findings:
        by_rule.setdefault(f["rule"], []).append(f)
    labels = {"cite-case-abbrev": "case names in citation clauses left unabbreviated (R. 10.2.2; T6, T10)",
              "cite-court-paren": "court/date parentheticals (R. 10.4)",
              "cite-month-abbrev": "months written out in citation dates (T12)",
              "cite-case-name": "case-name form (R. 10.2.1)",
              "cite-statute": "statute, rule and restatement citations (R. 12; T1)",
              "cite-constitution": "constitution citations (R. 11; T16)",
              "cite-subdivision": "pages, notes and sections in citations (R. 3.2, R. 3.3; T16)",
              "cite-history": "subsequent-history phrases (R. 10.7; T8)",
              "cite-judge": "judges named in parentheticals (R. 9; T11)"}
    for f in findings:
        group = by_rule[f["rule"]]
        if len(group) < _ROLLUP_MIN or group.index(f) < listed:
            kept.append(f)
    for rule, group in by_rule.items():
        if len(group) >= _ROLLUP_MIN:
            conventions.append({
                "citation_form": True,
                "issue": labels.get(rule, rule),
                "dominant": "%d instances" % len(group),
                "minority": "the first %d are listed as findings; the rest follow the same pattern"
                            % min(listed, len(group)),
                "recommendation": "this looks like a draft-wide practice rather than a slip: fix it in one pass over the citations (or keep it, if the journal's house style differs)"})
    return kept, conventions


def citation_form_lint_doc(notes, paras=(), cap=200, stats=None):
    """citation_form_lint over a document. `notes` is {number: text}; `paras`
    is [(id, text)] of body paragraphs. Returns (findings, conventions)."""
    found = []
    for num in sorted(notes):
        found += citation_form_lint(notes[num], {"where": "footnote", "note": num}, True)
    for pid, text in paras:
        found += citation_form_lint(text, {"where": "body", "para": pid}, False)
    if stats is not None:
        stats["truncated"] = len(found) > cap
    return citation_form_rollup(found[:cap])


def _main(argv):
    if len(argv) >= 2 and argv[0] == "journal-abbr":
        titles = argv[1:]
        if "--title-file" in titles:
            # WIN9: the titles in a UTF-8 file, one per line, written with the Write tool so that
            # no shell changes them; not together with titles given as arguments.
            import sys
            from utf8_stdio import text_argument
            i = titles.index("--title-file")
            rest = titles[:i] + titles[i + 2:]
            if i + 1 >= len(titles):
                print("--title-file needs a file name", file=sys.stderr)
                return 2
            try:
                titles = text_argument(rest or None, titles[i + 1], "a title as an argument", "--title-file", lines=True)
            except (OSError, ValueError) as e:
                print(str(e), file=sys.stderr)
                return 2
            if not titles:
                print("--title-file holds no title (one title per line)", file=sys.stderr)
                return 2
        for title in titles:
            print(abbreviate_periodical(title))
        return 0
    if len(argv) >= 2 and argv[0] == "t1":
        slug, page = t1_page(argv[1])
        if not page:
            print("no T1 page for %r; try a state's name or abbreviation, 'federal' or 'agencies'" % argv[1])
            return 1
        part = argv[2] if len(argv) > 2 else ""
        print("Bluebook (22nd ed.) %s — %s\n" % (page["title"], page["url"]))
        if "text" in page:
            print(t1_section(page["text"], part) if part else page["text"])
        else:
            if part not in ("", "statutes"):
                print("(only the statute forms are installed here; see the Bluebook for the rest)\n")
            print("\n".join(page["forms"]) or "(no statutory-compilation forms)")
        return 0
    print('usage: citeform.py journal-abbr "<periodical title>" ...\n'
          '       citeform.py journal-abbr --title-file FILE   (one title per line, UTF-8)\n'
          '       citeform.py t1 "<state, territory, federal or agencies>" [statutes|courts|session|admin]')
    return 2


if __name__ == "__main__":
    # python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
    import os
    import sys
    _here = os.path.dirname(os.path.realpath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    use_utf8()
    sys.exit(_main(sys.argv[1:]))

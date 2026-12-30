#!/usr/bin/env python3
"""Extraction + deterministic-lint layer for the /proofread skill.

Parses an article draft and emits everything the proofreading pipeline needs:

  * body paragraphs with stable ids, heading detection (Word style first,
    numbered-label pattern fallback), and footnote positions rendered inline
    as [FN#n] using the RENDERED footnote number (id->number mapping built
    from body order, same technique as cite-check's extract_cites.py);
  * footnotes keyed by rendered number;
  * proof CHUNKS — self-contained JSON files (paragraphs + the footnotes they
    reference) sized for one proofreading agent each;
  * fulltext.txt — the whole draft flattened, for the whole-document
    consistency agents;
  * deterministic LINT findings (doubled words, punctuation-before-footnote-
    marker, mixed straight/curly quotes, unbalanced quotes/parens, high-
    confidence typo list, note cross-reference bound/direction violations,
    heading-sequence gaps and lone subdivisions);
  * CONSISTENCY DATA for the model agents to adjudicate (hyphenation variant
    counts, British/American spelling counts, defined terms and their usage,
    Part/Section cross-references + the heading list, serial-comma and
    em-dash and double-space stats);
  * a FORMATTING layer (.docx only, added 2026-08-10): run properties w:i /
    w:smallCaps / w:caps resolved through character styles AND paragraph styles,
    yielding a tagged parallel text (<i>…</i>, <sc>…</sc>, <caps>…</caps>), a
    typeface lint (signals/Id./supra not italicized, "note N" wrongly
    italicized, case-name italicization against Bluebook R. 2.1(a) and against
    the draft's own dominant practice), and an all-caps flag on headings so no
    downstream stage second-guesses the word-level capitalization of a header
    that Word renders in caps.

The chunk payloads the per-chunk proofers see remain PLAIN TEXT — typeface is
adjudicated by its own whole-document stage against fulltext_fmt.txt. Indentation
and block-quote layout are still lost, so no check may depend on them. Stdlib
only.

Usage:
    python3 extract_proof.py <draft.docx | dir | draft.md> <outdir> [--chunk-words N]

Writes <outdir>/proof.json, <outdir>/fulltext.txt, <outdir>/chunks/chunk-NN.json
and prints a summary JSON to stdout.
"""
import hashlib
import json
import os
import re
import sys
import zipfile
from xml.etree import ElementTree as ET
# Isolated (-I) hosts omit the script directory from the normal import path.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from header_footer import collect as collect_headers_footers
from endnotes import index as endnote_index, reference_copy, visible, references as endnote_references, targets as endnote_targets

# Shared citation-FORM library (typeface + short forms + the .docx run-formatting
# reader) lives with the other cross-skill machinery in legal-research/, so
# /cite-check runs the identical checks. Sibling skill directory first (the plugin
# layout), then a plain ~/.claude/skills install.
# Inserted in REVERSE so the sibling directory ends up first on sys.path, as in
# cite-check's extract_cites.py: inserting both at index 0 in listed order made a
# ~/.claude copy win over the plugin's own citeform whenever both were installed.
for _p in reversed([os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "..", "..", "legal-research"),
                    os.path.expanduser("~/.claude/skills/legal-research")]):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)
from citeform import (                                       # noqa: E402
    W, FN_PLACEHOLDER, _clean, _ctx, _load_xml,
    parse_styles, runs_spans, clean_spans, shift_spans, render_marked,
    prop_ratio, CAPTION_CITE, _caption_key,
    short_form_lint, typeface_lint, case_name_typeface,
    symbol_space_state, symbol_space_hits, symbol_space_convention,
)
try:                                                         # added 2026-12-18
    from citeform import citation_form_lint, citation_form_rollup   # noqa: E402
except ImportError:                                          # an older citeform
    citation_form_lint = citation_form_rollup = None
try:                                                         # added 2026-12-29
    # a single roman character between two italic stretches stays roman, as in the Codex
    # packages; the text is clean_spans' own, only the spans differ
    from citeform import clean_typeface_spans                # noqa: E402
except ImportError:                                          # an older citeform
    clean_typeface_spans = clean_spans
# Rules of citeform's table-driven checks (court parentheticals, case names, months,
# statutes and constitutions, pages/notes/sections, history phrases, judges).
CITATION_FORM_RULES = ("cite-court-paren", "cite-case-abbrev", "cite-case-name",
                       "cite-month-abbrev", "cite-statute", "cite-constitution",
                       "cite-subdivision", "cite-history", "cite-judge")

# Per-agent passage size. Proofreading recall degrades as the passage grows —
# a proofer skims what it should crawl. ~1800 words (body + attached footnotes)
# keeps each agent at a genuinely careful read; deep mode passes 1200.
DEFAULT_CHUNK_WORDS = 1800


def _para_style(p):
    ppr = p.find(W + "pPr")
    if ppr is None:
        return ""
    st = ppr.find(W + "pStyle")
    return st.get(W + "val") if st is not None else ""


# Heading label pattern fallback (used only when the document has NO HeadingN
# styles): "I.", "A.", "1." leading a short line. Word's own Heading styles are
# authoritative when present — their labels come from auto-numbering, so we
# compute them from order instead of parsing text.
HEAD_PAT = re.compile(r"^(?:[IVXLC]+|[A-Z]|\d+)\s*\.\s+\S")
TITLE_WORDS = {"introduction", "conclusion", "abstract", "appendix"}
# Unnumbered level-1 heading styles seen in the wild.
UNNUMBERED_H1 = {"introconclusion", "heading1nonumbering"}


def style_heading_level(style):
    m = re.match(r"heading\s?(\d)", (style or "").lower())
    if m:
        return int(m.group(1))
    if (style or "").lower() in UNNUMBERED_H1:
        return 1
    return None


def pattern_heading(text, last_l1, last_l2):
    """(level, val, label) or None — for documents without Heading styles.
    Single letters in IVXLC are ambiguous (roman I vs letter I); disambiguate
    by whichever reading CONTINUES the running sequence at its level."""
    words = text.split()
    if len(words) <= 4 and text.rstrip(".").lower() in TITLE_WORDS:
        return (1, None, None)
    if len(words) > 14 or not HEAD_PAT.match(text):
        return None
    lab = words[0].rstrip(".")
    if re.fullmatch(r"\d+", lab):
        return (3, int(lab), lab)
    is_roman = bool(re.fullmatch(r"[IVXLC]+", lab))
    is_letter = len(lab) == 1 and lab.isalpha() and lab.isupper()
    if is_roman and is_letter:  # I, V, X, L, C
        rv, lv = roman_val(lab), ord(lab) - 64
        if rv == last_l1 + 1:
            return (1, rv, lab)
        if lv == last_l2 + 1:
            return (2, lv, lab)
        return (1, rv, lab) if lab == "I" else (2, lv, lab)
    if is_roman:
        return (1, roman_val(lab), lab)
    if is_letter:
        return (2, ord(lab) - 64, lab)
    return None


ROMAN_NUM = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
             "XI", "XII", "XIII", "XIV", "XV"]


def to_roman(n):
    return ROMAN_NUM[n] if 0 < n < len(ROMAN_NUM) else str(n)


def parse_docx(src, headers_footers=None, endnotes=None, limitations=None):
    if src.lower().endswith(".docx"):
        zf = zipfile.ZipFile(src)
        body_root = _load_xml(zf, "word/document.xml")
        styles_src = zf
    else:
        body_root = _load_xml(src, "word/document.xml")
        styles_src = src
    try:
        fn_root = _load_xml(styles_src, 'word/footnotes.xml')
    except (KeyError, FileNotFoundError):
        fn_root = ET.Element(W + 'footnotes')
    try:
        styles = parse_styles(_load_xml(styles_src, "word/styles.xml"))
    except (KeyError, OSError, ET.ParseError):
        styles = {}

    def optional_xml(member):
        try:
            return _load_xml(styles_src, member)
        except (KeyError, FileNotFoundError):
            return None
    end_records, end_limits = endnote_index(optional_xml)
    end_numbers = {r['note_id']: r['number'] for r in end_records}

    def read_spans(paragraph, style):
        return runs_spans(reference_copy(paragraph, end_numbers), styles, style)

    if limitations is not None:
        limitations.extend(end_limits)
    if headers_footers is not None:
        headers_footers.extend(collect_headers_footers(
            optional_xml, lambda p: read_spans(p, _para_style(p)), clean_typeface_spans))

    # Space after § and ¶: read from the runs, because clean_spans() below turns a
    # non-breaking space into an ordinary one. One field state per part.
    notes_by_id, fn_fields = {}, symbol_space_state()
    for fn in fn_root.findall(W + "footnote"):
        if fn.get(W + "type") in ("separator", "continuationSeparator"):
            continue
        spans = []
        for i, p in enumerate(fn.findall(W + "p")):
            if i:
                spans.append((" ", frozenset()))
            spans += read_spans(p, _para_style(p))
        text, sp = clean_typeface_spans(spans)
        notes_by_id[fn.get(W + "id")] = {
            "text": text, "spans": sp,
            "symspace": symbol_space_hits(fn.findall(W + "p"), fn_fields)}

    if endnotes is not None and end_records:
        en_root = optional_xml('word/endnotes.xml')
        by_id = {n.get(W + 'id'): n for n in en_root.findall(W + 'endnote')}
        en_fields = symbol_space_state()
        for record in end_records:
            node = by_id[record['note_id']]
            spans = []
            for i, paragraph in enumerate(n for n in visible(node) if n.tag == W + 'p'):
                if i:
                    spans.append((' ', frozenset()))
                spans.extend(read_spans(paragraph, _para_style(paragraph)))
            text, sp = clean_typeface_spans(spans)
            endnotes.append(dict(record, text=text, spans=sp, words=len(text.split()),
                                 symspace=symbol_space_hits(
                                     [n for n in visible(node) if n.tag == W + 'p'], en_fields)))
    paras, order = [], []
    has_ins = has_del = False
    if end_records:
        en_root = optional_xml('word/endnotes.xml')
        has_ins = en_root.find('.//' + W + 'ins') is not None
        has_del = en_root.find('.//' + W + 'del') is not None

    body_paragraphs = (n for n in visible(body_root) if n.tag == W + "p") if end_records else body_root.iter(W + "p")
    body_fields = symbol_space_state()
    for p in body_paragraphs:
        symspace = symbol_space_hits([p], body_fields)   # every paragraph: fields span them
        if p.find(".//" + W + "ins") is not None:
            has_ins = True
        if p.find(".//" + W + "del") is not None:
            has_del = True
        style = _para_style(p)
        t, sp = clean_typeface_spans(read_spans(p, style))
        for ref in p.iter(W + "footnoteReference"):
            order.append(ref.get(W + "id"))
        if t:
            entry = {"text": t, "style": style, "spans": sp, "symspace": symspace}
            if end_records:
                entry['endnote_ids'] = [n.get(W + 'id') for n in visible(p) if n.tag == W + 'endnoteReference']
            paras.append(entry)
    if headers_footers:
        for record in headers_footers:
            for occurrence in record['location']['occurrences']:
                root = optional_xml(occurrence['part'])
                has_ins |= root.find('.//' + W + 'ins') is not None
                has_del |= root.find('.//' + W + 'del') is not None
    if isinstance(styles_src, zipfile.ZipFile):
        styles_src.close()
    return notes_by_id, paras, order, has_ins, has_del, True


# ---- markdown / plain-text fallback ------------------------------------------
MD_FN_DEF = re.compile(r"^\s*\[\^([0-9A-Za-z]+)\]:\s*(.*)$")
MD_FN_REF = re.compile(r"\[\^([0-9A-Za-z]+)\]")


def parse_markdown(path):
    with open(path, encoding="utf-8") as f:
        lines = f.readlines()
    defs, body_lines, cur = {}, [], None
    for ln in lines:
        m = MD_FN_DEF.match(ln)
        if m:
            cur = m.group(1)
            defs[cur] = m.group(2).strip()
        elif cur and (ln.startswith("    ") or ln.startswith("\t")):
            defs[cur] += " " + ln.strip()
        else:
            cur = None
            body_lines.append(ln.rstrip("\n"))
    body = "\n".join(body_lines)
    order = [m.group(1) for m in MD_FN_REF.finditer(body)]
    body = MD_FN_REF.sub(lambda m: "[[FN:%s]]" % m.group(1), body)
    paras = []
    for p in re.split(r"\n\s*\n", body):
        t = _clean(p)
        if not t:
            continue
        style = ""
        mh = re.match(r"^(#{1,4})\s+(.*)$", t)
        if mh:
            style = "Heading%d" % len(mh.group(1))
            t = mh.group(2)
        paras.append({"text": t, "style": style, "spans": []})
    # No formatting layer on the markdown path: `*emphasis*` markers are left in
    # the text verbatim (the author's Cmd+F string contains them), so typeface
    # checks are skipped rather than guessed at.
    notes = {k: {"text": _clean(v), "spans": []} for k, v in defs.items()}
    return notes, paras, order, False, False, False


def build_number_map(order):
    id2num, n = {}, 0
    for fid in order:
        if fid not in id2num:
            n += 1
            id2num[fid] = n
    return id2num


# ---- lint: deterministic near-certain checks ----------------------------------
DOUBLED = re.compile(r"\b([A-Za-z]{2,})\s+\1\b", re.IGNORECASE)
DOUBLED_OK = {"had", "that", "is"}  # "had had", "that that" are grammatical
FN_BEFORE_PUNCT = re.compile(r"(\[(?:FN#\d+|EN#[^\]\r\n]+)\])\s*([.,;:])")
NO_SPACE_AFTER_COMMA = re.compile(r"[A-Za-z],[A-Za-z]")
SPACE_BEFORE_PUNCT = re.compile(r"[A-Za-z]\s+[,;]")
ET_AL = re.compile(r"\bet\.\s?al\b")
TYPO_PATTERNS = [
    (re.compile(r"\bpubic\b", re.IGNORECASE), 'probably "public"'),
    (re.compile(r"\buntied states\b", re.IGNORECASE), 'probably "United States"'),
    (re.compile(r"\bstatue of limitations\b", re.IGNORECASE), 'probably "statute of limitations"'),
    (re.compile(r"\btrail court\b", re.IGNORECASE), 'probably "trial court"'),
    (re.compile(r"\bcasual (?:connection|link|chain|relationship|nexus)\b", re.IGNORECASE),
     'probably "causal"'),
    (re.compile(r"\bin tact\b", re.IGNORECASE), 'probably "intact"'),
]


def lint_text(text, loc):
    """Run the per-passage lint rules over one rendered passage. `loc` is a
    dict like {"where":"body","para":12} or {"where":"footnote","note":88}."""
    out = []

    def add(rule, m, problem, fix, severity="error"):
        out.append({
            "rule": rule, "location": loc,
            "find": _ctx(text, m.start(), m.end()),
            "exact": m.group(0),
            "problem": problem, "fix": fix, "severity": severity,
        })

    for m in DOUBLED.finditer(text):
        if m.group(1).lower() in DOUBLED_OK:
            continue
        add("doubled-word", m, "repeated word: %r" % m.group(0),
            "delete one %r" % m.group(1), "likely")
    for m in FN_BEFORE_PUNCT.finditer(text):
        kind = 'endnote' if m.group(1).startswith('[EN#') else 'footnote'
        add(kind + "-before-punctuation", m,
            "%s call %s precedes the punctuation mark" % (kind, m.group(1)),
            "move the %s call after the %r" % (kind, m.group(2)))
    for m in NO_SPACE_AFTER_COMMA.finditer(text):
        add("no-space-after-comma", m, "missing space after comma",
            "insert a space", "likely")
    for m in SPACE_BEFORE_PUNCT.finditer(text):
        add("space-before-punctuation", m,
            "stray space before %r" % m.group(0)[-1], "delete the space", "likely")
    for m in ET_AL.finditer(text):
        add("et-al", m, '"et." is wrong — "et" is a complete Latin word',
            'use "et al."')
    for pat, note in TYPO_PATTERNS:
        for m in pat.finditer(text):
            add("known-typo", m, "%r — %s" % (m.group(0), note),
                "fix the typo", "likely")
    # unfilled placeholder: a bare _ / __ where a number or reference belongs
    for m in re.finditer(r"(?<![\w])_{1,3}(?![\w])", text):
        add("placeholder", m,
            "unfilled placeholder ('%s') — a reference or page number was never supplied"
            % m.group(0), "fill in the intended reference", "error")
    # unbalanced curly quotes / parens within this passage
    if text.count("“") != text.count("”"):
        out.append({"rule": "unbalanced-quotes", "location": loc,
                    "find": _ctx(text, 0, min(len(text), 80)),
                    "exact": "", "severity": "likely",
                    "problem": "unbalanced curly quotation marks in this passage (%d open, %d close)"
                               % (text.count("“"), text.count("”")),
                    "fix": "find the unpaired mark"})
    if abs(text.count("(") - text.count(")")) > 0:
        out.append({"rule": "unbalanced-parens", "location": loc,
                    "find": _ctx(text, 0, min(len(text), 80)),
                    "exact": "", "severity": "likely",
                    "problem": "unbalanced parentheses in this passage (%d open, %d close)"
                               % (text.count("("), text.count(")")),
                    "fix": "find the unpaired parenthesis"})
    return out


# ---- cross-references ----------------------------------------------------------
NOTE_REF = re.compile(r"\b(supra|infra)\s+notes?\s+(\d+)(?:\s*[–—-]\s*(\d+))?",
                      re.IGNORECASE)
PART_REF = re.compile(
    r"\b(supra|infra)?\s*(Part|Section)s?\s+([IVXLC]+(?:\.[A-Z](?:\.\d+)?)?)\b")


def note_ref_findings(text, loc, current_note, footnote_count):
    """Bound/direction violations for 'supra/infra note N' — deterministic."""
    out = []
    for m in NOTE_REF.finditer(text):
        kind = m.group(1).lower()
        lo = int(m.group(2))
        hi = int(m.group(3)) if m.group(3) else lo
        problems = []
        if hi > footnote_count or lo < 1:
            problems.append("target note %d does not exist (draft has %d footnotes)"
                            % (max(lo, hi), footnote_count))
        if m.group(3) and lo >= hi:
            problems.append("range runs backwards")
        if current_note is not None:
            if kind == "supra" and lo >= current_note:
                problems.append("'supra' points forward (note %d, cited from note %d)"
                                % (lo, current_note))
            if kind == "infra" and hi <= current_note:
                problems.append("'infra' points backward (note %d, cited from note %d)"
                                % (hi, current_note))
        for p in problems:
            out.append({"rule": "note-cross-reference", "location": loc,
                        "find": _ctx(text, m.start(), m.end()),
                        "exact": m.group(0), "problem": p,
                        "fix": "re-check the note number (classic renumbering break)",
                        "severity": "error"})
    return out


def collect_part_refs(text, loc):
    out = []
    for m in PART_REF.finditer(text):
        out.append({"direction": (m.group(1) or "").lower() or None,
                    "label": m.group(3), "ref": _clean(m.group(0)),
                    "context": _ctx(text, m.start(), m.end()), "location": loc})
    return out


# ---- citation mechanics (footnote typography — NOT Bluebook substance) -----------
# Added 2026-07-14 after the Codex-memo comparison: mechanical typography inside
# citation strings (doubled periods, § spacing, signal commas, terminal
# punctuation, placeholders) is regexable and belongs to this skill's internal
# pass; signal ORDER, typefaces, and short-form correctness stay out of scope.
CITE_MECH_RULES = [
    (re.compile(r"\bId\.\."), "cite-id-doubled-period",
     '"Id.." has a doubled period', 'use "Id."', "likely"),
    (re.compile(r"§\s+§"), "cite-section-symbol",
     "doubled section symbol with a space (§ §)", "use §§ (or a single §)", "likely"),
    (re.compile(r"(?<!§)§(?=\d)"), "cite-section-spacing",
     "missing space between § and the section number", "§ N", "likely"),
    (re.compile(r"\bU\.\s+S\.(?=\s|\d)"), "cite-us-spacing",
     '"U. S." has an internal space (inconsistent with "U.S." elsewhere)',
     'use "U.S." (unless inside a quotation from an old reporter)', "likely"),
    (re.compile(r"\bSee e\.g\.,"), "cite-signal-comma",
     'signal missing the comma after "See"', 'use "See, e.g.,"', "likely"),
    (re.compile(r"\bBut see,\s+(?=[A-Z\d])"), "cite-signal-comma",
     '"But see" should not be followed by a comma', 'use "But see"', "likely"),
    (re.compile(r"\bsupra note\s+at\b"), "cite-supra-noref",
     '"supra note at" — the note number is missing', "supply the note number", "error"),
    (re.compile(r"\b[Ss]ee\s+also\s+generally\b"), "cite-signal-mix",
     '"see also generally" mixes two signals', 'use "see also" or "see generally"', "likely"),
    (re.compile(r"\((?:citing|quoting)\s+Id\."), "cite-id-capitalization",
     'capitalized "Id." mid-citation inside a parenthetical', 'use lowercase "id."', "likely"),
]


def cite_mechanics_lint(text, loc):
    out = []
    for pat, rule, problem, fix, sev in CITE_MECH_RULES:
        for m in pat.finditer(text):
            out.append({"rule": rule, "location": loc,
                        "find": _ctx(text, m.start(), m.end()),
                        "exact": m.group(0), "problem": problem,
                        "fix": fix, "severity": sev})
    return out


def terminal_punct_finding(text, loc):
    """A footnote should end with . ? or ! (a closing curly quote may follow)."""
    t = text.rstrip()
    while t and t[-1] in "”\"'’":
        t = t[:-1].rstrip()
    if t and t[-1] not in ".?!":
        return [{"rule": "cite-terminal-punct", "location": loc,
                 "find": "…" + text[-70:], "exact": t[-1],
                 "problem": "footnote does not end with terminal punctuation (ends %r)" % t[-12:],
                 "fix": "add the final period", "severity": "likely"}]
    return []


# ---- internal citation consistency (no external sources needed) ------------------
# Same-cite pincite arithmetic: "97 Harv. L. Rev. 1513, 517" — a pincite below
# the cite's own first page is impossible.
PIN_ARITH = re.compile(
    r"\b(\d{1,4})\s+((?:[A-Z][\w.'’&]*\.?\s+){1,6}?)(\d{2,5}),\s+(\d{1,5})\b")


def pincite_lint(text, loc):
    out = []
    for m in PIN_ARITH.finditer(text):
        reporter, first, pin = m.group(2), int(m.group(3)), int(m.group(4))
        if "." not in reporter:  # require a reporter/journal abbreviation
            continue
        # year-shaped pincite: "596 U.S. 845, 2017 (2022)" — a pin in the
        # calendar-year range sitting implausibly far past the first page is
        # almost always a pasted year, not a page (2026-07-14 Codex-2 lesson;
        # Stat. pages legitimately run huge, so skip Statutes at Large)
        if (1900 <= pin <= 2035 and pin - first > 150
                and "Stat" not in reporter):
            out.append({"rule": "pincite-arithmetic", "location": loc,
                        "find": _ctx(text, m.start(), m.end()), "exact": m.group(0),
                        "problem": "pincite %d is %d pages past the first page %d and looks like a pasted YEAR, not a page"
                                   % (pin, pin - first, first),
                        "fix": "re-check the pincite (a year may have been pasted in its place)",
                        "severity": "likely"})
            continue
        if pin >= first or pin == 0:
            continue
        # "at 350" forms and n.6 pins never match (digits only); ranges keep lo
        out.append({"rule": "pincite-arithmetic", "location": loc,
                    "find": _ctx(text, m.start(), m.end()), "exact": m.group(0),
                    "problem": "pincite %d is below the citation's own first page %d — impossible"
                               % (pin, first),
                    "fix": "re-check the pincite (transposition or missing digit)",
                    "severity": "likely"})
    return out


def caption_consistency(notes):
    """Same case caption + reporter cited with different volume/first-page in
    different footnotes (e.g., Jardines as both 509 U.S. 1 and 569 U.S. 1)."""
    seen = {}
    for num in sorted(notes):
        for m in CAPTION_CITE.finditer(notes[num]):
            cap = _caption_key(m.group(1))
            rep = re.sub(r"\s", "", m.group(3))
            seen.setdefault((cap, rep), {}).setdefault(
                (m.group(2), m.group(4)), []).append((num, m.group(0)))
    out = []
    for (cap, rep), variants in seen.items():
        if len(variants) < 2:
            continue
        detail = "; ".join("n.%d: %r" % (locs[0][0], vf)
                           for (v, f), locs in variants.items() for vf in [locs[0][1]])
        first_note, first_cite = min(l for locs in variants.values() for l in locs)
        out.append({"rule": "case-cite-inconsistency",
                    "location": {"where": "footnote", "note": first_note},
                    "find": first_cite, "exact": first_cite,
                    "problem": "the same case is cited with different volume/first-page across footnotes: %s"
                               % detail,
                    "fix": "reconcile to the correct citation", "severity": "likely"})
    return out


_YEAR_PAREN = re.compile(r"\([^)]*\b(1[6-9]\d\d|20[0-3]\d)\b[^)]*\)")

# U.S. Reports volume ↔ decision-year sanity. Publication pace varies, so
# interpolate between anchor volumes and allow ±3 years; volumes below 100
# (nominative-reporter era) are skipped. Catches "585 U.S. 296 (2013)" —
# Carpenter with Jardines's year left behind (2026-07-14 Codex-2 lesson) —
# with no external source.
_US_VOL_ANCHORS = [(100, 1879), (200, 1906), (300, 1937), (400, 1971),
                   (500, 1991), (550, 2007), (600, 2023), (620, 2030)]
_US_VOL_YEAR = re.compile(
    r"\b(\d{3})\s+U\.\s?S\.\s+(?:__|\d{1,4})(?:,\s+(?:__|\d{1,4})(?:[–—-]\d{1,4})?)?"
    r"(?:\s+&\s+nn?\.\s?\d+(?:[–—-]\d+)?)?\s*\((1[89]\d\d|20[0-3]\d)\)")


def _expected_us_year(vol):
    for (v1, y1), (v2, y2) in zip(_US_VOL_ANCHORS, _US_VOL_ANCHORS[1:]):
        if v1 <= vol <= v2:
            return y1 + (vol - v1) * (y2 - y1) / (v2 - v1)
    return None


def us_volume_year_lint(text, loc):
    out = []
    for m in _US_VOL_YEAR.finditer(text):
        vol, year = int(m.group(1)), int(m.group(2))
        exp = _expected_us_year(vol)
        if exp is None or abs(year - exp) <= 3:
            continue
        out.append({"rule": "us-volume-year", "location": loc,
                    "find": _ctx(text, m.start(), m.end()), "exact": m.group(0),
                    "problem": "volume %d of U.S. Reports and year (%d) don't fit (volume %d decisions are from roughly %d) — one of them is wrong"
                               % (vol, year, vol, round(exp)),
                    "fix": "re-check the volume and the year against the reporter",
                    "severity": "likely"})
    return out


def missing_year_lint(notes):
    """A FULL case citation (caption + reporter + first page) whose trailing
    parentheticals contain no decision year — "Markham v. Allen, 326 U.S. 490,
    493–94 (describing …)" (2026-07-14 Codex-2 lesson). Conservative: any
    4-digit year anywhere in the citation's tail (before the next cite at ';')
    counts, and slip-op/placeholder forms are skipped."""
    out = []
    for num in sorted(notes):
        t = notes[num]
        for m in CAPTION_CITE.finditer(t):
            tail = t[m.end():m.end() + 120].split(";")[0]
            if _YEAR_PAREN.search(tail):
                continue
            if "__" in tail or "slip op" in tail or "_ " in tail:
                continue
            out.append({"rule": "cite-missing-year",
                        "location": {"where": "footnote", "note": num},
                        "find": _ctx(t, m.start(), min(len(t), m.end() + 40)),
                        "exact": m.group(0),
                        "problem": "full case citation with no decision year in its parentheticals",
                        "fix": "add the year parenthetical (verify the year against the reporter)",
                        "severity": "likely"})
    return out


# "Author, supra note N" whose target note doesn't contain that author — the
# wrong-target / misspelled-name class (ported from cite-check's extractor).
_SIGNALS = {"see", "cf", "but", "accord", "compare", "contra", "eg", "also",
            "and", "e.g", "id", "in", "of", "generally"}
SUPRA_NAME = re.compile(
    r"([A-Z][A-Za-z'’\-]{2,}(?:\s+&\s+[A-Z][A-Za-z'’\-]{2,}|\s+[A-Z][A-Za-z'’\-]{2,}){0,2}),?\s+"
    r"supra\s+note[s]?\s+(\d+)")


def _surname(s):
    return re.sub(r"[^a-z]", "", (s or "").lower())


_WORD = re.compile(r"[a-z0-9]+")


def duplicate_passage_lint(paras, k=12, window=6, cap=8):
    """A ≥k-word passage repeated nearly verbatim in a nearby body paragraph —
    the duplicated-quotation / botched-move class of editing residue (the
    2026-07-14 draft quoted the same two-part Nelson passage in consecutive
    paragraphs; every reader missed it, a shingle scan can't). Window-limited:
    an intentional re-quote of the Introduction 100 paragraphs later is fine;
    the same block quote twice within a page is residue. Verify adjudicates."""
    plist = [p for p in paras if not p["heading"] and not p.get("toc")]
    seen, out = {}, []
    flagged = set()
    for idx, p in enumerate(plist):
        toks = [(mm.group(0), mm.start(), mm.end())
                for mm in _WORD.finditer(p["text"].lower())]
        for i in range(0, max(0, len(toks) - k + 1)):
            sh = " ".join(t[0] for t in toks[i:i + k])
            if sh in seen:
                pidx, ppid = seen[sh]
                pair = (ppid, p["id"])
                if idx != pidx and idx - pidx <= window and pair not in flagged:
                    flagged.add(pair)
                    excerpt = p["text"][toks[i][1]:toks[i + k - 1][2]]
                    out.append({"rule": "duplicated-passage",
                                "location": {"where": "body", "para": p["id"]},
                                "find": excerpt, "exact": excerpt,
                                "problem": "¶%s repeats a %d+-word passage from nearby ¶%s nearly verbatim — duplicated quotation or editing residue"
                                           % (p["id"], k, ppid),
                                "fix": "read both paragraphs and consolidate if unintended",
                                "severity": "likely"})
                    if len(out) >= cap:
                        return out
            else:
                seen[sh] = (idx, p["id"])
    return out


def supra_name_lint(notes):
    out = []
    for num in sorted(notes):
        for m in SUPRA_NAME.finditer(notes[num]):
            toks = re.split(r"\s+", m.group(1).split("&")[0].strip())
            while toks and _surname(toks[0]) in _SIGNALS:
                toks.pop(0)
            key = _surname(toks[0]) if toks else ""
            tgt_num = int(m.group(2))
            tgt = notes.get(tgt_num, "")
            if not key or len(key) < 4:
                continue
            loc = {"where": "footnote", "note": num}
            tgt_squash = _surname(tgt)
            # per-token squash so O'Brien/D'Onfro match themselves as one word
            tgt_words = {_surname(w) for w in tgt.split()}
            if key not in tgt_squash:
                out.append({"rule": "supra-target-name", "location": loc,
                            "find": _ctx(notes[num], m.start(), m.end()),
                            "exact": m.group(0),
                            "problem": "%r — note %d does not mention %s (wrong note number, classic renumbering break)"
                                       % (m.group(0), tgt_num, toks[0]),
                            "fix": "point the supra at the note that actually cites this author",
                            "severity": "error"})
            elif key not in tgt_words:
                out.append({"rule": "supra-name-spelling", "location": loc,
                            "find": _ctx(notes[num], m.start(), m.end()),
                            "exact": m.group(0),
                            "problem": "author spelled %r here but differently in target note %d — spelling variants of the same name"
                                       % (toks[0], tgt_num),
                            "fix": "make the spellings match (check which is right)",
                            "severity": "likely"})
    return out


def endnote_ref_findings(text, loc, current, records):
    out = []
    for match, targets in endnote_references(text, records):
        problems = []
        if any(target is None for target in targets):
            problems.append('target endnote does not exist in the extracted endnote series')
        else:
            lo, hi = targets[0]['order'], targets[-1]['order']
            if len(targets) > 1 and lo >= hi:
                problems.append('endnote range runs backwards')
            if current is not None and ((match[1].lower() == 'supra' and hi >= current)
                                        or (match[1].lower() == 'infra' and lo <= current)):
                problems.append('endnote reference points in the wrong direction')
        for problem in problems:
            out.append(dict(rule='note-cross-reference', location=loc,
                            find=_ctx(text, match.start(), match.end()), exact=match[0],
                            problem=problem, fix='re-check the endnote number', severity='error'))
    return out


def endnote_name_lint(records):
    lookup = endnote_targets(records)
    pattern = re.compile(SUPRA_NAME.pattern.replace(r"(\d+)", r"(\d+|[ivxlcdmIVXLCDM]+)\b"))
    out = []
    for record in records:
        text = record['text']
        for match in pattern.finditer(text):
            targets = lookup.get(match[2].casefold(), [])
            if len(targets) != 1:
                continue  # Missing targets have their own rule; ambiguous ones are suppressed.
            tokens = re.split(r'\s+', match[1].split('&')[0].strip())
            while tokens and _surname(tokens[0]) in _SIGNALS:
                tokens.pop(0)
            key = _surname(tokens[0]) if tokens else ''
            target = targets[0]['text']
            if len(key) < 4:
                continue
            rule = ('supra-target-name' if key not in _surname(target) else
                    'supra-name-spelling' if key not in {_surname(w) for w in target.split()} else None)
            if rule:
                out.append(dict(rule=rule, location=record['location'],
                    find=_ctx(text, match.start(), match.end()), exact=match[0],
                    problem='Author %s is absent or spelled differently in endnote %s.' % (tokens[0], targets[0]['number']),
                    fix='check the author name and the endnote target', severity='likely'))
    return out


def endnote_labels(rows, records):
    """Adapt legacy ordinal-keyed note rules without conflating display labels."""
    by_order = {r['order']: r for r in records}
    def prose(text):
        text = re.sub(r'\bn\.(\d+)', lambda m: by_order[int(m[1])]['location_label']
                      if int(m[1]) in by_order else m[0], text)
        text = re.sub(r'\bnote (\d+)', lambda m: 'endnote ' + by_order[int(m[1])]['number']
                      if int(m[1]) in by_order else m[0], text)
        return text.replace('footnotes', 'endnotes').replace('footnote', 'endnote')
    for row in rows:
        row = dict(row)
        loc = row.get('location')
        if isinstance(loc, dict) and loc.get('where') == 'footnote':
            row['location'] = by_order[loc['note']]['location']
        elif isinstance(loc, str) and loc.startswith('n.'):
            row['location'] = by_order[int(loc[2:])]['location_label']
        for key in ('problem', 'fix', 'issue', 'recommendation', 'minority', 'dominant'):
            if key in row:
                row[key] = prose(row[key])
        yield row


# ---- heading structure ----------------------------------------------------------
ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def roman_val(s):
    total, prev = 0, 0
    for ch in reversed(s):
        v = ROMAN.get(ch, 0)
        total += -v if v < prev else v
        prev = max(prev, v)
    return total


def heading_structure_findings(labeled):
    """Sequence gaps (pattern-labeled docs only — Word auto-numbering can't
    gap) + lone subdivisions (an 'A.' with no 'B.' — the law-review outline
    rule). `labeled`: [{para,text,level,val,label,word_numbered}]."""
    out = []
    seq = [h for h in labeled if h.get("val") is not None]
    for lvl in (1, 2, 3):
        groups, cur = [], []
        for h in seq:
            if h["level"] < lvl:
                if cur:
                    groups.append(cur)
                cur = []
            elif h["level"] == lvl:
                cur.append(h)
        if cur:
            groups.append(cur)
        for g in groups:
            if not any(h.get("word_numbered") for h in g):
                for i, h in enumerate(g):
                    if h["val"] != i + 1:
                        out.append({"rule": "heading-sequence",
                                    "location": {"where": "body", "para": h["para"]},
                                    "find": h["text"][:80], "exact": h["label"] or "",
                                    "problem": "heading %r breaks the sequence (expected label #%d at this level)"
                                               % (h["text"][:60], i + 1),
                                    "fix": "renumber the headings in this group",
                                    "severity": "likely"})
                        break  # one finding per group; the rest cascade
            if lvl > 1 and len(g) == 1:
                h = g[0]
                out.append({"rule": "lone-subdivision",
                            "location": {"where": "body", "para": h["para"]},
                            "find": h["text"][:80], "exact": h["label"] or "",
                            "problem": "subdivision %r has no sibling — an outline never has an A without a B"
                                       % (h["text"][:60]),
                            "fix": "fold the content into the parent or split it into two siblings",
                            "severity": "likely"})
    return out


# ---- consistency data ------------------------------------------------------------
BRIT_AM = [
    ("judgement", "judgment"), ("acknowledgement", "acknowledgment"),
    ("defence", "defense"), ("offence", "offense"), ("labour", "labor"),
    ("colour", "color"), ("favour", "favor"), ("behaviour", "behavior"),
    ("analyse", "analyze"), ("centre", "center"), ("travelled", "traveled"),
    ("modelled", "modeled"), ("focussed", "focused"), ("organise", "organize"),
]
HYPH_TOKEN = re.compile(r"\b([a-z]{3,})-([a-z]{3,})\b")
DEFINED_TERM = re.compile(
    r"\((?:hereinafter(?:\s+referred\s+to\s+as)?\s+)?[“\"']"
    r"((?:the\s+)?[A-Z][A-Za-z0-9 .&’']{1,45}?)[”\"']\)")


def word_count_ci(full, w):
    return len(re.findall(r"\b%s\b" % re.escape(w), full, re.IGNORECASE))


def consistency_data(full_lower, full, locate):
    """Variant counts + defined terms. `locate(word)` returns up to 6 locations."""
    hyph = {}
    for m in HYPH_TOKEN.finditer(full_lower):
        a, b = m.group(1), m.group(2)
        key = a + "-" + b
        if key in hyph:
            continue
        closed = len(re.findall(r"\b%s%s\b" % (a, b), full_lower))
        open_ = len(re.findall(r"\b%s %s\b" % (a, b), full_lower))
        hyphc = len(re.findall(r"\b%s-%s\b" % (a, b), full_lower))
        if closed:  # hyphen/closed conflict is the real inconsistency signal
            hyph[key] = {"hyphenated": hyphc, "closed": closed, "open": open_,
                         "closed_form": a + b,
                         "locations": {"hyphenated": locate(a + "-" + b),
                                       "closed": locate(a + b)}}
    spelling = []
    for br, am in BRIT_AM:
        nb = len(re.findall(r"\b%s" % br, full_lower))
        na = len(re.findall(r"\b%s" % am, full_lower))
        if nb:
            spelling.append({"british": br, "american": am,
                             "british_count": nb, "american_count": na,
                             "british_locations": locate(br)})
    terms = []
    seen = set()
    for m in DEFINED_TERM.finditer(full):
        t = _clean(m.group(1))
        if t.lower() in seen or len(t.split()) > 6:
            continue
        seen.add(t.lower())
        core = re.sub(r"^the\s+", "", t, flags=re.IGNORECASE)
        terms.append({"term": t, "defined_at": _ctx(full, m.start(), m.end(), 60),
                      "later_uses": max(0, word_count_ci(full, core) - 1)})
    stats = {
        "double_spaces": len(re.findall(r"[^\s]  [^\s]", full)),
        "straight_double_quotes": full.count('"'),
        "curly_double_quotes": full.count("“") + full.count("”"),
        "straight_apostrophes": len(re.findall(r"[A-Za-z]'[A-Za-z]", full)),
        "curly_apostrophes": len(re.findall(r"[A-Za-z]’[A-Za-z]", full)),
        "emdash_spaced": len(re.findall(r"\s—\s", full)),
        "emdash_closed": len(re.findall(r"[A-Za-z]—[A-Za-z]", full)),
        "serial_comma_with": len(re.findall(r"\b\w+, \w+(?: \w+){0,2}, (?:and|or)\b", full)),
        "serial_comma_without": len(re.findall(r"\b\w+, \w+(?: \w+){0,2} (?:and|or) \w", full)),
    }
    return {"hyphenation_variants": hyph, "spelling_variants": spelling,
            "defined_terms": terms, "stats": stats}


def range_lint(notes):
    lint = []
    all_notes = " ".join(notes.values())
    endash_ranges = len(re.findall(r"\d–\d", all_notes))
    hyphen_ranges = re.findall(r"\b\d{2,4}-\d{1,4}\b", all_notes)
    if endash_ranges >= 3 * max(1, len(hyphen_ranges)) and hyphen_ranges:
        flagged = 0
        for num in sorted(notes):
            for m in re.finditer(r"\b\d{2,4}-\d{1,4}\b", notes[num]):
                # skip docket/statute-section numbers and URLs, which legitimately hyphenate
                before = notes[num][:m.start()]
                if re.search(r"(?:Nos?\.|§|[Dd]ocket)\s*$", before) or before.endswith(("/", "=", "-")):
                    continue
                lint.append({"rule": "cite-range-hyphen",
                             "location": {"where": "footnote", "note": num},
                             "find": _ctx(notes[num], m.start(), m.end()),
                             "exact": m.group(0),
                             "problem": "page range uses a hyphen; the draft's convention is an en dash (%d en-dash ranges vs %d hyphens)"
                                        % (endash_ranges, len(hyphen_ranges)),
                             "fix": "use an en dash (–)", "severity": "likely"})
                flagged += 1
                if flagged >= 12:
                    break
            if flagged >= 12:
                break
    return lint


# ---- the workflow's arguments (WIN5) -----------------------------------------------
def workflow_args(outdir):
    """The proof.json fields the proofread workflow takes, as one compact JSON line (SKILL.md
    step 3). This replaces a `python3 -c` one-liner, whose quoting is shell-specific and whose
    bare open() read the UTF-8 proof.json in the Windows code page; the printed line is the same.
    """
    with open(os.path.join(outdir, "proof.json"), encoding="utf-8") as f:
        d = json.load(f)
    return json.dumps({'chunkFiles': d['chunk_files'], 'lintFindings': d['lint_findings'], 'headings': d['headings'],
                       'noteParas': d['note_para'], 'endnotes': d.get('endnotes', []),
                       'limitations': d.get('limitations', []), 'sha256': d['sha256'], 'formatting': d['formatting'],
                       'counts': {'paragraphs': d['paragraph_count'], 'footnotes': d['footnote_count'],
                                  'endnotes': d.get('endnote_count', 0), 'words': d['word_count']}})


# ---- main -----------------------------------------------------------------------
def main(argv):
    if len(argv) == 2 and argv[0] == "--workflow-args":
        print(workflow_args(argv[1]))
        return 0
    if len(argv) < 2:
        print("usage: extract_proof.py <draft.docx|dir|draft.md> <outdir> [--chunk-words N]\n"
              "       extract_proof.py --workflow-args <outdir>   (the workflow's arguments from proof.json)",
              file=sys.stderr)
        return 2
    src, outdir = argv[0], argv[1]
    chunk_words = DEFAULT_CHUNK_WORDS
    if "--chunk-words" in argv:
        chunk_words = int(argv[argv.index("--chunk-words") + 1])
    os.makedirs(os.path.join(outdir, "chunks"), exist_ok=True)

    headers_footers, endnotes, limitations = [], [], []
    if src.lower().endswith((".md", ".markdown", ".txt")):
        notes_by_id, raw_paras, order, has_ins, has_del, fmt_ok = parse_markdown(src)
    else:
        notes_by_id, raw_paras, order, has_ins, has_del, fmt_ok = parse_docx(src, headers_footers, endnotes, limitations)
    id2num = build_number_map(order)
    footnote_count = len(id2num)

    # rendered paragraphs: [[FN:id]] -> [FN#num]
    def render(t):
        return FN_PLACEHOLDER.sub(
            lambda m: "[FN#%s]" % id2num.get(m.group(1), "?"), t)

    has_style_headings = any(
        re.match(r"heading\s?\d", (p["style"] or "").lower()) for p in raw_paras)
    paras, labeled_headings, toc_entries = [], [], []
    para_spans = {}             # paragraph id -> formatting spans (rendered offsets)
    counters = [0, 0, 0, 0, 0]  # numbering counters, levels 1..4
    last_l1 = last_l2 = 0       # pattern-mode disambiguation state
    for i, p in enumerate(raw_paras):
        text = render(p["text"])
        style = (p["style"] or "").lower()
        spans = shift_spans(p["text"], p.get("spans") or [], id2num)
        para_spans[i] = spans
        entry = {"id": i, "text": text, "heading": None,
                 "words": len(text.split())}
        # Word renders these in caps/italics regardless of the stored letters —
        # the stored text of an all-caps header is often lowercase or randomly
        # cased, and nothing downstream may judge its capitalization.
        if prop_ratio(spans, 0, len(text), "caps") >= 0.8:
            entry["display"] = "ALL CAPS"
        elif prop_ratio(spans, 0, len(text), "smallCaps") >= 0.8:
            entry["display"] = "SMALL CAPS"
        if style.startswith("toc"):
            entry["toc"] = True
            toc_entries.append({"para": i, "text": text})
            paras.append(entry)
            continue
        lvl = val = lab = None
        word_numbered = False
        if has_style_headings:
            lvl = style_heading_level(p["style"])
            if lvl and re.match(r"heading\s?\d", style):  # auto-numbered
                counters[lvl] += 1
                for d in range(lvl + 1, 5):
                    counters[d] = 0
                val, word_numbered = counters[lvl], True
                parts = [to_roman(counters[1])]
                if lvl >= 2:
                    parts.append(chr(64 + counters[2]))
                if lvl >= 3:
                    parts.append(str(counters[3]))
                lab = ".".join(parts[:lvl])
        else:
            ph = pattern_heading(text, last_l1, last_l2)
            if ph:
                lvl, val, lab = ph
                if lvl == 1 and val is not None:
                    last_l1, last_l2 = val, 0
                elif lvl == 2 and val is not None:
                    last_l2 = val
        if lvl:
            entry["heading"] = lvl
            labeled_headings.append({"para": i, "level": lvl, "text": text,
                                     "label": lab, "val": val,
                                     "word_numbered": word_numbered,
                                     "display": entry.get("display")})
        paras.append(entry)

    notes, note_spans = {}, {}
    for fid, rec in notes_by_id.items():
        num = id2num.get(fid)
        if num is None:
            continue
        notes[num] = render(rec["text"])
        note_spans[num] = shift_spans(rec["text"], rec.get("spans") or [], id2num)

    for record in endnotes:
        record['spans'] = shift_spans(record['text'], record['spans'], id2num)
        record['text'] = render(record['text'])
    end_text = {r['order']: r['text'] for r in endnotes}
    end_spans = {r['order']: r['spans'] for r in endnotes}
    if endnotes and footnote_count:
        limitations.append('Body/header/footer note references are ambiguous in a draft with both series; those references are suppressed. References inside a note resolve only within its own series.')

    def non_note_refs(text, loc):
        if endnotes:
            return [] if footnote_count else endnote_ref_findings(text, loc, None, endnotes)
        return note_ref_findings(text, loc, None, footnote_count)

    # ---- lint + cross-refs ----
    lint, part_refs = [], []
    for p in paras:
        if p["heading"] or p.get("toc"):
            continue
        loc = {"where": "body", "para": p["id"]}
        lint += lint_text(p["text"], loc)
        lint += non_note_refs(p["text"], loc)
        part_refs += collect_part_refs(p["text"], loc)
        if citation_form_lint:
            lint += citation_form_lint(p["text"], loc, False)
    for num in sorted(notes):
        loc = {"where": "footnote", "note": num}
        lint += lint_text(notes[num], loc)
        lint += note_ref_findings(notes[num], loc, num, footnote_count)
        part_refs += collect_part_refs(notes[num], loc)
        lint += cite_mechanics_lint(notes[num], loc)
        lint += terminal_punct_finding(notes[num], loc)
        lint += pincite_lint(notes[num], loc)
        lint += us_volume_year_lint(notes[num], loc)
        if citation_form_lint:
            lint += citation_form_lint(notes[num], loc, True)
    lint += caption_consistency(notes)
    lint += supra_name_lint(notes)
    lint += missing_year_lint(notes)
    lint += duplicate_passage_lint(paras)
    lint += short_form_lint(notes)
    for record in headers_footers:
        text, loc = record['text'], record['location']
        lint += lint_text(text, loc)
        lint += non_note_refs(text, loc)
        part_refs += collect_part_refs(text, loc)
        # Local citation typography applies to author notes, but note sequencing,
        # short-form distance, terminal punctuation and footnote typeface do not.
        lint += cite_mechanics_lint(text, loc)
        lint += pincite_lint(text, loc)
        lint += us_volume_year_lint(text, loc)

    for record in endnotes:
        text, loc = record['text'], record['location']
        lint += lint_text(text, loc)
        lint += endnote_ref_findings(text, loc, record['order'], endnotes)
        part_refs += collect_part_refs(text, loc)
        checks = [cite_mechanics_lint, terminal_punct_finding, pincite_lint, us_volume_year_lint]
        if citation_form_lint:
            checks.append(citation_form_lint)
        for check in checks:
            rows = check(text, loc)
            for row in rows:
                row['problem'] = row['problem'].replace('footnote', 'endnote')
            lint += rows
    for check in (caption_consistency, missing_year_lint, short_form_lint):
        lint += list(endnote_labels(check(end_text), endnotes))
    lint += endnote_name_lint(endnotes)

    # ---- typeface (only when the formatting layer is real) ----
    fmt_conventions, case_inventory, case_counts = [], [], {}
    if fmt_ok:
        for p in paras:
            if p["heading"] or p.get("toc"):
                continue
            lint += typeface_lint(p["text"], para_spans.get(p["id"], []),
                                  {"where": "body", "para": p["id"]}, False)
        for num in sorted(notes):
            lint += typeface_lint(notes[num], note_spans.get(num, []),
                                  {"where": "footnote", "note": num}, True)
        case_inventory, fmt_conventions, case_counts = case_name_typeface(
            paras, notes, para_spans, note_spans)
        for record in endnotes:
            lint += typeface_lint(record['text'], record['spans'], record['location'], True)
        if endnotes:
            en_inventory, en_conventions, en_case_counts = case_name_typeface([], end_text, {}, end_spans)
            case_inventory += list(endnote_labels(en_inventory, endnotes))
            fmt_conventions += list(endnote_labels(en_conventions, endnotes))
    # Space after § and ¶ (.docx only: the markdown path never sees which kind of
    # space it was). One convention row, no findings; headers and footers are not read.
    symbol_spacing = None
    if fmt_ok:
        located = [("", h) for p in raw_paras for h in p.get("symspace") or []]
        located += [("note %d" % id2num[fid], h)
                    for fid, rec in sorted(notes_by_id.items(), key=lambda kv: id2num.get(kv[0], 0))
                    if fid in id2num for h in rec.get("symspace") or []]
        located += [("endnote %s" % r["number"], h) for r in endnotes for h in r.pop("symspace", [])]
        symbol_spacing, row = symbol_space_convention(located)
        if row:
            fmt_conventions.append(row)
    # A draft-wide practice (every case name in citations left in full, say) is one
    # convention row plus the first few findings, not a finding per citation.
    if citation_form_rollup:
        table_rows = [f for f in lint if f["rule"] in CITATION_FORM_RULES]
        kept, table_conventions = citation_form_rollup(table_rows)
        kept_ids = {id(f) for f in kept}
        lint = [f for f in lint if f["rule"] not in CITATION_FORM_RULES or id(f) in kept_ids]
        fmt_conventions += table_conventions
    # page-range dash style: flag hyphen ranges only when en-dash clearly
    # dominates the draft's own footnotes (a convention, not an absolute)
    lint += range_lint(notes)
    lint += list(endnote_labels(range_lint(end_text), endnotes))
    lint += heading_structure_findings(labeled_headings)

    # Part/Section refs pointing at labels the draft doesn't have. Only when we
    # trust the label map (Word auto-numbering); "likely" because a ref can
    # legitimately point into ANOTHER work ("Smith, supra, Part II").
    label_set = {h["label"] for h in labeled_headings if h.get("label")}
    if label_set and any(h.get("word_numbered") for h in labeled_headings):
        for r in part_refs:
            if r["label"] not in label_set:
                lint.append({"rule": "part-cross-reference", "location": r["location"],
                             "find": r["context"], "exact": r["ref"],
                             "problem": "%r — the draft's headings include no label %s (draft labels: %s)"
                                        % (r["ref"], r["label"],
                                           ", ".join(sorted(label_set))),
                             "fix": "re-check the Part/Section number (or it may cite another work's Part)",
                             "severity": "likely"})

    # ---- fulltext for the consistency agents ----
    lines = []
    for p in paras:
        if p.get("toc"):
            prefix = "[TOC] "
        elif p["heading"]:
            prefix = "#" * p["heading"] + " "
        else:
            prefix = "[¶%d] " % p["id"]
        lines.append(prefix + p["text"])
    lines.append("")
    lines.append("===== FOOTNOTES =====")
    for num in sorted(notes):
        lines.append("[n.%d] %s" % (num, notes[num]))
    if endnotes:
        lines += ['', '===== ENDNOTES =====']
        lines += ['[%s] %s' % (r['location_label'], r['text']) for r in endnotes]
    for record in headers_footers:
        lines.append('[%s] %s' % (record['location_label'], record['text']))
    fulltext = "\n\n".join(lines)
    with open(os.path.join(outdir, "fulltext.txt"), "w", encoding="utf-8") as f:
        f.write(fulltext)

    # ---- the same document with typeface markup, for the formatting stage ----
    # Identical line structure to fulltext.txt so the verify agents can Grep the
    # same "^\[n\.45\]" patterns; strip the tags and you get fulltext.txt back.
    if fmt_ok:
        flines = []
        for p in paras:
            marked = render_marked(p["text"], para_spans.get(p["id"], []))
            if p.get("toc"):
                prefix = "[TOC] "
            elif p["heading"]:
                prefix = "#" * p["heading"] + " "
            else:
                prefix = "[¶%d] " % p["id"]
            if p.get("display"):
                prefix += "(displays %s) " % p["display"]
            flines.append(prefix + marked)
        flines += ["", "===== FOOTNOTES ====="]
        for num in sorted(notes):
            flines.append("[n.%d] %s"
                          % (num, render_marked(notes[num], note_spans.get(num, []))))
        if endnotes:
            flines += ['', '===== ENDNOTES =====']
            flines += ['[%s] %s' % (r['location_label'], render_marked(r['text'], r['spans'])) for r in endnotes]
        for record in headers_footers:
            flines.append('[%s] %s' % (record['location_label'],
                          render_marked(record['text'], record['spans'])))
        with open(os.path.join(outdir, "fulltext_fmt.txt"), "w", encoding="utf-8") as f:
            f.write("\n\n".join(flines))

    # ---- consistency data ----
    def locate(word):
        pat = re.compile(r"\b%s\b" % re.escape(word), re.IGNORECASE)
        hits = []
        for p in paras:
            if pat.search(p["text"]):
                hits.append("¶%d" % p["id"])
            if len(hits) >= 6:
                return hits
        for num in sorted(notes):
            if pat.search(notes[num]):
                hits.append("n.%d" % num)
            if len(hits) >= 6:
                break
        for record in endnotes + headers_footers:
            if len(hits) >= 6:
                break
            if pat.search(record['text']):
                hits.append(record['location_label'])
        return hits
    cons = consistency_data(fulltext.lower(), fulltext, locate)

    # ---- chunks: contiguous paragraphs + the footnotes they reference ----
    chunks, cur, cur_words = [], [], 0
    fn_of_para = {}
    for i, p in enumerate(raw_paras):
        fn_of_para[i] = [id2num[fid] for fid in FN_PLACEHOLDER.findall(p["text"])
                         if fid in id2num]
    en_of_para = {p['id']: [] for p in paras}
    # Raw IDs disambiguate repeated/custom labels when attaching notes to callers.
    if endnotes:
        for i, raw in enumerate(raw_paras):
            en_of_para[i] = [r for r in endnotes if r['note_id'] in raw.get('endnote_ids', [])]
    for p in paras:
        if p.get("toc"):
            continue  # Word regenerates the TOC; don't proofread it
        note_words = sum(len(notes[n].split()) for n in fn_of_para[p["id"]] if n in notes) + sum(r["words"] for r in en_of_para[p["id"]])
        if cur and cur_words + p["words"] + note_words > chunk_words:
            chunks.append(cur)
            cur, cur_words = [], 0
        cur.append(p["id"])
        cur_words += p["words"] + note_words
    if cur:
        chunks.append(cur)

    chunk_files = []
    for ci, ids in enumerate(chunks):
        cnotes = sorted({n for pid in ids for n in fn_of_para[pid] if n in notes})
        payload = {
            "chunk_id": ci,
            "paragraphs": [paras[pid] for pid in ids],
            "footnotes": [{"number": n, "text": notes[n]} for n in cnotes],
            "word_count": sum(paras[pid]["words"] for pid in ids)
                          + sum(len(notes[n].split()) for n in cnotes),
        }
        cends = [r for r in endnotes if any(r in en_of_para[pid] for pid in ids)]
        if cends:
            payload['endnotes'] = [{k: v for k, v in r.items() if k != 'spans'} for r in cends]
            payload['word_count'] += sum(r['words'] for r in cends)
        path = os.path.join(outdir, "chunks", "chunk-%02d.json" % ci)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        chunk_files.append(path)

    # Append bounded story chunks; existing body/note chunks retain their bytes.
    groups, group, words = [], [], 0
    for record in headers_footers:
        if group and words + record['words'] > chunk_words:
            groups.append(group)
            group, words = [], 0
        group.append(record)
        words += record['words']
    if group:
        groups.append(group)
    for group in groups:
        ci = len(chunk_files)
        path = os.path.join(outdir, 'chunks', 'chunk-%02d.json' % ci)
        # Typeface spans hold sets and are not JSON; the endnote records drop them too.
        payload = {'chunk_id': ci, 'paragraphs': [], 'footnotes': [],
                   'headers_footers': [{k: v for k, v in r.items() if k != 'spans'} for r in group],
                   'word_count': sum(r['words'] for r in group)}
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        chunk_files.append(path)

    try:
        with open(src, "rb") as f:
            sha256 = hashlib.sha256(f.read()).hexdigest()
    except (IsADirectoryError, OSError):
        sha256 = None
    data = {
        "source": src,
        "sha256": sha256,
        "note_para": {str(n): min(p for p, ns in fn_of_para.items() if n in ns)
                      for n in notes if any(n in ns for ns in fn_of_para.values())},
        "paragraph_count": len(paras),
        "footnote_count": footnote_count,
        "word_count": sum(p["words"] for p in paras)
                      + sum(len(t.split()) for t in notes.values())
                      + sum(r['words'] for r in headers_footers) + sum(r['words'] for r in endnotes),
        "tracked_insertions": has_ins,
        "tracked_deletions": has_del,
        "headings": labeled_headings,
        "toc_entries": toc_entries,
        "chunk_files": chunk_files,
        "lint_findings": lint,
        "part_refs": part_refs,
        "consistency": cons,
        "formatting": {
            "available": bool(fmt_ok),
            "fulltext_fmt": os.path.join(outdir, "fulltext_fmt.txt") if fmt_ok else None,
            "markup": "<i>italic</i>, <sc>small caps</sc>, <caps>rendered all caps</caps>",
            "display_headings": [
                {"para": h["para"], "text": h["text"], "display": h["display"]}
                for h in labeled_headings if h.get("display")],
            "conventions": fmt_conventions,
            "symbol_spacing": symbol_spacing,
            "case_name_counts": case_counts,
            "case_name_candidates": case_inventory,
            "italic_runs": sum(1 for sp in list(para_spans.values()) + list(note_spans.values()) + list(end_spans.values())
                               for s in sp if "i" in s[2]),
            "small_caps_runs": sum(1 for sp in list(para_spans.values()) + list(note_spans.values()) + list(end_spans.values())
                                   for s in sp if "smallCaps" in s[2]),
        },
    }
    if endnotes:
        data['endnotes'] = [{k: v for k, v in r.items() if k != 'spans'} for r in endnotes]
        data['endnote_count'] = len(endnotes)
        data['formatting']['endnote_case_name_counts'] = en_case_counts if fmt_ok else {}
    if limitations:
        data['limitations'] = limitations
    if headers_footers:
        data['headers_footers'] = [{k: v for k, v in r.items() if k != 'spans'} for r in headers_footers]
    with open(os.path.join(outdir, "proof.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)

    cite_mech = sum(1 for f in lint if f["rule"].startswith(("cite-", "pincite", "case-cite", "supra-")))
    print(json.dumps({
        "sha256": (sha256 or "")[:16],
        "cite_mechanics_findings": cite_mech,
        "short_form_findings": sum(1 for f in lint if f["rule"] == "cite-short-form"),
        "formatting_available": bool(fmt_ok),
        "typeface_findings": sum(1 for f in lint if f["rule"].startswith("fmt-")),
        "citation_form_findings": sum(1 for f in lint if f["rule"] in CITATION_FORM_RULES),
        "typeface_conventions": sum(1 for c in fmt_conventions if c.get("issue") != "space after § and ¶"
                                    and not c.get("citation_form")),
        **({"symbols_with_ordinary_space": symbol_spacing["ordinary"],
            "symbols_with_ordinary_space_in_fields": symbol_spacing["ordinary_in_fields"]}
           if symbol_spacing else {}),
        "all_caps_headings": sum(1 for h in labeled_headings if h.get("display")),
        "paragraph_count": data["paragraph_count"],
        "footnote_count": footnote_count,
        **({"endnote_count": len(endnotes)} if endnotes else {}),
        "word_count": data["word_count"],
        "chunk_count": len(chunk_files),
        "lint_finding_count": len(lint),
        "part_ref_count": len(part_refs),
        "hyphenation_variant_count": len(cons["hyphenation_variants"]),
        "spelling_variant_count": len(cons["spelling_variants"]),
        "defined_term_count": len(cons["defined_terms"]),
        "tracked_insertions": has_ins,
        "tracked_deletions": has_del,
    }, indent=2))
    return 0


if __name__ == "__main__":
    from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    use_utf8()
    sys.exit(main(sys.argv[1:]))

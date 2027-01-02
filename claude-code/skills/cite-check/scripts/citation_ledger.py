#!/usr/bin/env python3
"""Citation-instance LEDGER for the /cite-check skill (added 2026-09-06).

Why: the verification pipeline builds its work units from QUOTATIONS (prepare_units.py)
plus a case-existence pass over reporter cites. An unquoted secondary source therefore
produced no unit at all, and "every citation checked" quietly meant "every quoted
passage and every case cite." This script closes the accounting gap: it inventories
detected citation instances in numbered footnotes — quoted or not, case or secondary, and the
Id. / supra / short-form cross-references between them — so the workflow can attach a
disposition to each one (verified / existence-only / finding / unverifiable /
unchecked / cross-reference) and the report can list what was NOT checked instead of
implying coverage it never had.

Deterministic, stdlib only, zero model tokens. Reads extract_cites.py's JSON.

What it does NOT do on its own: assess whether an unquoted cite actually SUPPORTS the
sentence it hangs on. That means reading the source, which the OPT-IN support pass
(prepare_support_units.py + the workflow's Support phase, 2026-10-24) does for the
instances in its scope; everything it did not read stays "existence-only (support not
assessed)" rather than pretending. For that pass each instance also records its
Bluebook signal, its pincite/locator and its proposition parenthetical.

Usage:
    python3 citation_ledger.py <extract.json> [ledger.json]      # full ledger
    python3 citation_ledger.py <extract.json> --compact           # workflow args form
    python3 citation_ledger.py <extract.json> --note 12           # one footnote, readable
    python3 citation_ledger.py --render <ledger_final.json> [--extract <extract.json>]
                                                                  # markdown companion table
                                                                  # (+ body sentence per note)
    Any form takes --out FILE (write the output to FILE, UTF-8) or --out-file PATHFILE (the same,
    FILE's path read from PATHFILE: for an output named after the draft, C5).

The workflow (cite-check.workflow.js) joins agent results back onto the ledger with
the same rules as assign_dispositions() below; that function is the reference
implementation and is what the test exercises.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_cites import (MIN_QUOTE_WORDS, QUOTE_PAT, REPORTER_ANY, SIGNAL_PREFIX,  # noqa: E402
                           SUPRA, _clean, iter_case_cites, BLANK_CASE)

# ---- clause splitting -------------------------------------------------------
# A footnote is split into citation clauses on ";" (outside parentheses/quotes) and
# on a sentence break followed by a Bluebook signal ("... . See ...", "... . Id. ...").
# The period must not be the one inside "cf." / "e.g." that precedes the next
# signal word ("But cf. Id." is one clause), and the signal may be followed by
# a comma ("See, e.g., X") as well as whitespace.
_SIGNAL_AFTER_PERIOD = re.compile(
    r"(?<!\bcf)(?<!\be\.g)\.\s+(?=(?:See|Cf\.|But\s+(?:see|cf\.)|Compare|Accord|Contra|"
    r"E\.g\.,|Id\.)[\s,])")
# A sentence break right after a citation (a closing parenthetical or a page number,
# then ". " and a capital) also ends the clause: "See A, 1 U.S. 2 (2000). For the contrary
# view, see B ..." used to stay one clause, which made B a nested cite and dropped it from
# the support units (Codex review, 2026-10-25).
_SENTENCE_AFTER_CITE = re.compile(r"(?<=[)\d])\.\s+(?=[A-Z])")

# SIGNAL_PREFIX (a Bluebook signal that may sit in front of "id.") is shared
# with extract_cites.py's leading_id so the two never disagree.

ID_RE = re.compile("^" + SIGNAL_PREFIX + r"id\.", re.IGNORECASE)
# Internal cross-references ("See infra Section I.D.1", "supra Part II", "infra notes 40–45
# and accompanying text") and unfilled placeholders ("infra _") are not citations to a
# source; they are inventoried so nothing is dropped, but never verified.
INTERNAL = re.compile(
    r"^(?:(?:see|cf\.|but\s+see|see\s+also|see\s+generally|accord)\s+(?:also\s+)?)?"
    r"(?:infra|supra)\s+(?:_+|\(|(?:section|sections|part|parts|§|notes?\s+\d|nn?\.\s?\d|text|introduction|conclusion|appendix))",
    re.IGNORECASE)
PLACEHOLDER = re.compile(r"(?:^|\s)_{1,3}(?:\s|\.|,|$)")
STATUTE = re.compile(r"U\.\s?S\.\s?C\.|C\.\s?F\.\s?R\.|\bStat\.\s+\d|§|U\.S\.\s+Const\.|Fed\.\s+R\.|\bR\.\s+\d")
URL = re.compile(r"https?://|www\.")
# "110 Harv. L. Rev. 815" — volume, abbreviated journal (must contain a period), page.
# A journal token may carry several periods with no space ("L.J.", "B.C.", "N.Y.U."); the
# one-period token used here before 2026-10-26 missed every Yale L.J. cite, which then fell
# through to the book rule and took its FIRST page as a pincite (Codex smoke test on a real draft).
JOURNAL = re.compile(r"\b(\d{1,4})\s+((?:[A-Z][A-Za-z'&]*(?:\.[A-Za-z'&]+)*\.?\s+){1,7}?)(\d{1,5})\b")
# An unabbreviated journal ("61 Parliamentary Affairs 681 (2008)") has no period at all; it
# is still an article when the volume follows a title comma and the name is two or more
# capitalized words — never a book page ("Finance 45 (2010)" has no volume before the name).
_BARE_JOURNAL_WORDS = 2
BOOK = re.compile(r"\([^()]*\b\d{4}\)")  # any parenthetical ending in a year (checked after article)
YEAR = re.compile(r"\(\d{4}\)")
_PAREN = re.compile(r"\([^()]*\)")


def _depth_split(text, sep=";"):
    """Split on `sep` outside parentheses and double quotes."""
    parts, buf, depth, inq = [], [], 0, False
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "“":
            inq = True
        elif ch == "”":
            inq = False
        elif ch == '"':
            inq = not inq
        if ch == sep and depth == 0 and not inq:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts


def _signal_split(clause):
    """Split at ". See ..." style breaks, and at a sentence break that follows a
    citation, when they sit outside parentheses."""
    out, start = [], 0
    breaks = sorted({(m.start(), m.end()) for pat in (_SIGNAL_AFTER_PERIOD, _SENTENCE_AFTER_CITE)
                     for m in pat.finditer(clause)})
    for b0, b1 in breaks:
        if b0 < start:
            continue
        if clause[:b0].count("(") > clause[:b0].count(")"):
            continue  # inside a parenthetical
        out.append(clause[start:b0 + 1])
        start = b1
    out.append(clause[start:])
    return out


def _split_compare_with(clause):
    """Keep both authorities in 'Compare A, with B' as support units.

    Without this split, classify() treats B as an incidental nested case and
    prepare_support_units.py silently drops it. The connection is recorded as
    'compare with' on the second authority, not as a direct-support citation.
    Do not split on 'with' inside a parenthetical.
    """
    if not re.match(r"^compare\s+", clause, re.IGNORECASE):
        return [clause]
    for m in re.finditer(r"\bwith\s+(?=[A-Z])", clause, re.IGNORECASE):
        before = clause[:m.start()]
        if before.count("(") != before.count(")"):
            continue
        if before.count('"') % 2:
            continue
        left = before.rstrip(" ,")
        right = clause[m.end():].strip()
        if left and right:
            return [left, "compare with " + right]
    return [clause]


def split_clauses(text):
    text = re.sub(r"^\s*\.?\s*", "", text or "")  # Word's leading ". "
    clauses = []
    for part in _depth_split(text):
        for c in _signal_split(part):
            c = c.strip()
            if c:
                clauses.extend(_split_compare_with(c))
    return clauses


def _strip_parens(s):
    prev = None
    while prev != s:
        prev, s = s, _PAREN.sub(" ", s)
    return s


def _surname(s):
    return re.sub(r"[^a-z]", "", (s or "").lower())


# Signals and connectors that can precede an author name in "Author, supra".
_NAME_SIGNALS = {"see", "cf", "but", "accord", "compare", "contra", "eg", "also",
                 "and", "id", "in", "of", "generally", "with", "quoting", "citing"}


def supra_name_keys(outer):
    """Surname keys a 'supra note N' claims, from the comma-separated chunks
    before "supra" (up to three, so "Merrill, Landscape, supra" yields both
    "merrill" and "landscape"; "Bradley & Goldsmith, supra" yields "bradley").
    A target note matches if ANY key appears in it."""
    sm = SUPRA.search(outer)
    if not sm:
        return []
    chunks = [c.strip() for c in outer[:sm.start()].split(",") if c.strip()][-3:]
    keys = []
    for c in chunks:
        toks = [t for t in re.split(r"\s+", c.split("&")[0]) if t]
        while toks and _surname(toks[0]) in _NAME_SIGNALS:
            toks.pop(0)
        if toks and toks[0][:1].isupper():
            k = _surname(toks[-1])
            if k:
                keys.append(k)
    return keys


# ---- signal / locator / parenthetical (support-pass inputs, 2026-10-24) -------
# The introductory signal decides WHAT the cite claims (R. 1.2): no signal or "see"
# = direct support; "see also" = additional support; "cf." = support by analogy;
# "see generally" = background; "compare ... with" = comparison; "but see"/"contra"
# = CONTRARY authority. A support checker that reads a "but see" cite as a support
# claim manufactures a false finding, so the signal is recorded per instance.
_SIGNAL_ALT = (r"see,?\s+e\.g\.,?|see\s+also\s+generally|see\s+also|see\s+generally|but\s+see|but\s+cf\.|cf\.|see|"
               r"compare\s+with|compare|accord|contra|e\.g\.,?")
SIGNAL_RE = re.compile(r"^(" + _SIGNAL_ALT + r")(?=[\s,])", re.IGNORECASE)
# A signal after introductory prose ("For a contrary view, cf. Smith"): the prefix must
# itself carry no citation (no digit), so a signal word inside a cite never counts.
_SIGNAL_INNER = re.compile(r"(?:^|[,;:.]\s+)(" + _SIGNAL_ALT + r")(?=[\s,])", re.IGNORECASE)


def signal_of(clause):
    c = (clause or "").strip()
    # markdown drafts italicize signals ("*See*", "_Cf._"); the marks are not text
    c = re.sub(r"[*_]", "", c[:40]) + c[40:]
    c = c.lstrip()
    m = SIGNAL_RE.match(c)
    if not m:
        for im in _SIGNAL_INNER.finditer(c):
            if not re.search(r"\d", c[:im.start(1)]):
                m = im
                break
    if not m:
        return ""
    sig = re.sub(r"\s+", " ", m.group(1).lower()).rstrip(",")
    if sig == "see also generally":  # the "generally" carries the meaning: background, not support
        return "see generally"
    return "see, e.g." if sig.replace(",", "") == "see e.g." else sig


# A number that opens a parallel cite ("347 U.S. 483, 74 S. Ct. 686") is the next
# reporter's volume, never a page of this one. (?!\d) keeps the match from backing up
# to part of that number ("7" of "74").
_PIN_NUM = r"\d{1,4}(?!\d|\s+(?:%s)\s+(?:at\s+)?[\d(_–—-])" % REPORTER_ANY
_PIN_TAIL = (r"(%s(?:\s*[–-]\s*\d{1,4})?(?:\s*(?:&|,)\s*%s(?:\s*[–-]\s*\d{1,4})?)*"
             r"(?:\s*(?:&\s*)?nn?\.\s*\d+(?:\s*[–-]\s*\d+)?)?)").replace("%s", _PIN_NUM)
# "at N" counts only after a comma or a period ("Id. at 5", "Doe, supra note 3, at 50",
# "17 U.S. at 400"), so a title such as "Brown at 50: The Legacy" is not a pincite.
AT_PIN = re.compile(r"(?:(?<=[,.])|^)\s*at\s+" + _PIN_TAIL)
SHORT_CASE = re.compile(r"\b(\d{1,4})\s+(%s)\s+at\s+" % REPORTER_ANY + _PIN_TAIL + r"\b")
CASE_PIN = re.compile(r"\b\d{1,4}\s+(?:%s)\s+(?:\([^)]{1,24}\)\s+)?\d{1,4},\s*" % REPORTER_ANY
                      + _PIN_TAIL)
SECTION_PIN = re.compile(r"§§?\s*[\w.\-–]+(?:\([\w]+\))*")
# a rule number ("Fed. R. Civ. P. 12(b)(6)", "Fed. R. Evid. 403", "Sup. Ct. R. 10(a)") and
# an unsectioned code cite ("42 U.S.C. 1983") are locators too
RULE_PIN = re.compile(r"\bR\.\s+(?:[A-Z][a-z]*\.\s+)*(\d+[A-Za-z]?(?:\([\w]+\))*)")
USC_PIN = re.compile(r"U\.\s?S\.\s?C\.\s+(\d+[A-Za-z]?(?:[\-–]\d+)?(?:\([\w]+\))*)")
PARA_PIN = re.compile(r"¶¶?\s*\d+(?:\s*[–-]\s*\d+)?")
# a page right before the year/edition parenthetical ("Finance 45 (2d ed. 2010)") — never a
# docket or volume number ("No. 19-123 (S.D.N.Y. 2020)", "Vol. 3 (1990)")
BOOK_PIN = re.compile(r"(?<!No\.)(?<!Vol\.)(?<!vol\.)\s" + _PIN_TAIL + r"\s*\((?=[^()]*\d{4}\))")


def locate(clause, kind):
    """The pincite / locator this instance points at, as printed ("431", "820–21",
    "§ 1983", "¶ 12"), or "" for a whole-work cite. A whole-work cite is the one the
    support pass cannot read at a page, so the distinction drives its scope."""
    # A pin inside "(citing ...)" belongs to the cited case, not the outer one.
    outer = _strip_parens(clause)
    m = AT_PIN.search(outer)
    if m:
        return _clean(m.group(1))
    if kind == "case-short":
        short = SHORT_CASE.search(outer)
        if short:
            return _clean(short.group(3))
    if kind == "case":
        for paren in parentheticals(clause):
            slip = re.match(r"\s*slip op\.,?\s+at\s+" + _PIN_TAIL, paren, re.I)
            if slip:
                return _clean(slip.group(1))
        m = CASE_PIN.search(outer)
        if m:
            return _clean(m.group(1))
    if kind == "statute":
        m = SECTION_PIN.search(clause)
        if m:
            return _clean(m.group(0))
        # on the clause itself: the subsection parentheticals "(b)(6)" are part of the locator
        m = RULE_PIN.search(clause) or USC_PIN.search(clause)
        return _clean(m.group(1)) if m else ""
    m = PARA_PIN.search(outer)
    if m:
        return _clean(m.group(0))
    if kind == "article":
        jm = JOURNAL.search(outer)
        if jm:
            m = re.compile(r",\s*" + _PIN_TAIL).match(outer, jm.end())
            if m:
                return _clean(m.group(1))
    if kind == "book":
        if JOURNAL.search(outer):  # a journal cite misclassified as a book: its first page is not a pin
            return ""
        m = BOOK_PIN.search(clause)
        if m:
            return _clean(m.group(1))
    return ""


def parentheticals(clause):
    """Top-level parenthetical contents, in order."""
    out, depth, start = [], 0, None
    for i, ch in enumerate(clause or ""):
        if ch == "(":
            if depth == 0:
                start = i
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
            if depth == 0 and start is not None:
                out.append(clause[start + 1:i])
                start = None
    return out


# Parentheticals that are not a proposition: quoting/citing, emphasis/alteration notes,
# edition/editor/translator, file and access notes, docket numbers, and anything that
# ENDS in a year (court/date "(S.D.N.Y. Mar. 3, 2020)", "(last visited Jan. 5, 2020)",
# "(Jacob E. Cooke ed., 1961)"). A proposition parenthetical starts with a verb.
_NON_PROP = re.compile(
    r"^(?:quoting|citing|cited|emphasis|alterations?|internal|footnotes?|citations?|en\s+banc|"
    r"per\s+curiam|plurality|hereinafter|on\s+file|available|archived|codified|as\s+amended|"
    r"repealed|superseded|reprinted|forthcoming|unpublished|manuscript|draft|"
    r"last\s+(?:visited|updated|modified)|accessed|testimony|No\.\s*\d|\d{4}\b|"
    r"\d+(?:st|d|th)?\s+ed\.|(?:[A-Z]\.\s*)*[A-Z][\w.'’\s]*(?:ed|eds|trans)\.?,?\s+\d{4})",
    re.IGNORECASE)
_YEAR_END = re.compile(r"\b(?:1[5-9]|20)\d{2}\.?$")
_PROP_START = re.compile(
    r"^(?:holding|noting|finding|concluding|explaining|arguing|observing|stating|describing|"
    r"rejecting|recognizing|applying|reasoning|suggesting|discussing|adopting|declining|"
    r"affirming|reversing|upholding|striking|interpreting|construing|reading|treating|assuming|"
    r"acknowledging|emphasizing|ruling|deciding|reaffirming|distinguishing|limiting|extending|"
    r"requiring|permitting|allowing|announcing|establishing|defining|listing|surveying|"
    r"reviewing|summarizing|tracing|questioning|criticizing|defending|proposing|contending|"
    r"asserting|claiming|concluding|invalidating|sustaining|remanding|dismissing|denying|"
    r"granting|overruling|abrogating|adopting|endorsing|characterizing|identifying)\b",
    re.IGNORECASE)
# The separate-opinion shapes the draft itself supplies: "(Thomas, J., concurring)",
# "(Roberts, C.J., dissenting)", "(Kagan & Sotomayor, JJ., dissenting)", "(opinion of
# Roberts, C.J.)", "(plurality opinion)", "(per curiam)", "(statement of Sotomayor, J.)".
# Anchored at the start, so "(rejecting the dissenting view ...)" is a proposition.
_OPINION_SHAPE = re.compile(
    r"^(?:opinion\s+of\b|statement\s+of\b|plurality\s+opinion|per\s+curiam|en\s+banc|"
    r"[A-Z][^()]{0,60}?,\s*(?:C\.?\s?J|J|JJ)\.,?\s*(?:concurring|dissenting))", re.IGNORECASE)


def proposition_parenthetical(clause):
    """The first parenthetical that states what the source is cited FOR
    ("holding that ...", "noting the ..."), or ""."""
    for p in parentheticals(clause):
        t = _clean(p)
        if _NON_PROP.match(t) or _OPINION_SHAPE.match(t):
            continue
        if _PROP_START.match(t):
            return t
        if _YEAR_END.search(t):
            continue
        if len(t.split()) >= 3:
            return t
    return ""


def opinion_note(clause):
    """A separate-opinion parenthetical ("Thomas, J., concurring") the draft itself
    supplies — posture the support checker must honor, not flag."""
    for p in parentheticals(clause):
        t = _clean(p)
        if _OPINION_SHAPE.match(t):
            return t
    return ""


# ---- classification ----------------------------------------------------------
_CITE_TOKEN = re.compile(r"\b(?:supra|infra|hereinafter|eds?\.|trans\.|rev\.\s+ed\.)", re.IGNORECASE)


def _bare_journal(outer, jm):
    """'61 Parliamentary Affairs 681 (2008)': a volume-name-page run with no period in
    the name counts as a journal only after a title comma and with a multi-word
    capitalized name (the caller also requires a year parenthetical on the clause)."""
    words = jm.group(2).split()
    return (len(words) >= _BARE_JOURNAL_WORDS
            and all(w[:1].isupper() for w in words)
            and re.search(r",\s*$", outer[:jm.start()]) is not None)


# A reporter inside "(citing ...)" belongs to that parenthetical. It cannot
# account for an unread outer caption, or vice versa. Keep the local text so a
# nested case can also be checked by name, docket and year.
_VERSUS = re.compile(r"\bv\.\s")
_CASE_YEAR = re.compile(r"\b(?:1[5-9]|20)\d{2}\b")


def _case_mentions(clause):
    """Yield (nested, reporter or None, context), in draft order.

    A caption followed by a year but no recognized reporter is a possible
    missed case. Never silently send it to the article/book existence pass.
    """
    hits = {a: cite for a, _, cite in iter_case_cites(clause)}
    hits.update((v.start(), None) for v in _VERSUS.finditer(clause))
    if not hits:
        return
    # Assign each hit to its own authority. A semicolon inside parentheses
    # separates cases there, but does not split the enclosing citation.
    starts, ends, scopes = [0], {}, {}
    delimiters = re.finditer(r"[();]|(?<=\)),?\s+(?:and|or)\s+", clause)
    events = [(m.start(), m) for m in delimiters]
    events.extend((pos, None) for pos in hits)
    for pos, boundary in sorted(events):
        if boundary is None:
            scopes.setdefault((len(starts) > 1, starts[-1]), []).append(pos)
        elif boundary.group() == "(":
            starts.append(boundary.end())
        elif boundary.group() == ")":
            if len(starts) > 1:
                ends[starts.pop()] = pos
        else:
            ends[starts[-1]] = pos
            starts[-1] = boundary.end()
    mentions = []
    for (inside, start), positions in scopes.items():
        end = ends.get(start, len(clause))
        context = clause[start:end].strip()
        for i, pos in enumerate(positions):
            if hits[pos] is None:
                following = positions[i + 1] if i + 1 < len(positions) else end
                if hits.get(following) or not _CASE_YEAR.search(clause, pos, following):
                    continue
            mentions.append((pos, inside, hits[pos], context))
    for _, inside, cite, context in sorted(mentions):
        yield inside, cite, context


def classify(clause, mentions=None):
    """-> (kind, primary_case_cite_or_None, nested_case_cites, supra_note_or_None,
           supra_name_or_None)"""
    outer = _strip_parens(clause)
    if mentions is None:
        mentions = list(_case_mentions(clause))
    cases_outer = [c for inside, c, _ in mentions if not inside and c]
    nested = [c for inside, c, _ in mentions if inside and c]
    if ID_RE.match(clause):
        return "id", None, cases_outer + nested, None, None
    if not cases_outer and any(not inside for inside, _, _ in mentions):
        # A case caption can be part of a law-review article's title. Keep
        # the journal lookup as well as the separate possible-case warning.
        journal = JOURNAL.search(outer)
        if journal and re.search(r"\b(?:L\.\s*J\.|Rev\.|J\.)", journal.group(2)):
            return "article", None, nested, None, None
        return "case-unparsed", None, nested, None, None
    if not outer.strip(" .,") and mentions:
        return "text", None, nested, None, None
    if not cases_outer and (INTERNAL.match(outer.strip()) or
                            (PLACEHOLDER.search(outer) and not SUPRA.search(outer))):
        return "internal", None, nested, None, None
    sm = SUPRA.search(outer)
    if sm and not cases_outer:
        name = None
        nm = re.search(r"([A-Z][A-Za-z'\-]{1,}(?:\s+&\s+[A-Z][A-Za-z'\-]{1,})?),?\s+supra", outer)
        if nm:
            name = nm.group(1)
        return "supra", None, nested, int(sm.group(1)), name
    if cases_outer:
        return "case", cases_outer[0], cases_outer[1:] + nested, None, None
    if SHORT_CASE.search(outer):
        return "case-short", None, nested, None, None
    if STATUTE.search(outer):
        return "statute", None, nested, None, None
    if URL.search(outer):
        return "internet", None, nested, None, None
    jm = JOURNAL.search(outer)
    # (the year parenthetical is checked on the clause: _strip_parens has removed it from outer)
    if jm and ("." in jm.group(2) or (_bare_journal(outer, jm) and BOOK.search(clause))):
        return "article", None, nested, None, None
    # The date of a nested case alone does not make the outer prose a book.
    if any(_YEAR_END.search(t) for t in parentheticals(clause)):
        return "book", None, nested, None, None
    words = outer.split()
    if re.search(r"\d", outer):
        return "other", None, nested, None, None
    # A short comma-bearing clause with NO digit is a citation only when it carries a
    # citation token (a signal, supra/infra, hereinafter, an editor/translator note);
    # otherwise it is footnote prose ("Levinson treats 'exit' as a distinct third
    # mechanism, separate from rights or votes." was inventoried as a cite and reported
    # as unverifiable in the 2026-10-26 sample run).
    if ("," in outer and len(words) <= 25
            and (signal_of(outer) or _CITE_TOKEN.search(outer))):
        return "other", None, nested, None, None
    return "text", None, nested, None, None


def _has_quote(clause):
    return any(len(_clean(m.group(1)).split()) >= MIN_QUOTE_WORDS
               for m in QUOTE_PAT.finditer(clause))


# ---- source key: MUST mirror sourceKey() in cite-check.workflow.js ------------
def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


# The key also covers journals and reporters the case extractor may not know.
# A series number belongs to the reporter, whether spaced (Ill. 2d) or closed
# up (N.Y.S.2d). Never accept just its digits as the first page.
_KEY_RE = re.compile(
    r"\b\d+\s+[a-z.'’]+(?:\s+[a-z.'’]+)*(?:\s*\d+(?:d|th|st|nd|rd))?\s+(\d+\b|_+|[-–—]+)")


def source_key(citation):
    s = (citation or "").lower()
    s = re.sub(r"\((?!\s*nos?\.\s*\d)[^)]*\)", " ", s)
    s = re.sub(r",?\s*\bat\s+[\d,\s–-]+", " ", s)
    s = re.sub(r"\bslip op[^,;]*", " ", s)
    m = _KEY_RE.search(s)
    if m:
        # A volume alone cannot identify a slip opinion. Keep the full name
        # and docket, even when they extend beyond the eight-word fallback.
        return norm(m.group(0)) if m.group(1).isdigit() else norm(s)
    return " ".join(norm(s).split(" ")[:8])


# ---- ledger construction -----------------------------------------------------
XREF_KINDS = ("id", "supra", "case-short")


def build_ledger(data):
    notes = data["footnotes"]
    body_quote_notes = {q.get("footnote") for q in data.get("body_quotes", [])
                        if q.get("footnote")}
    instances = []
    for num in sorted(int(k) for k in notes):
        text = notes[str(num)]["text"]
        order = 0
        for clause in split_clauses(text):
            mentions = list(_case_mentions(clause))
            kind, case, nested, sn, sname = classify(clause, mentions)
            # Use the detected reporter itself for paginated cases. An earlier
            # number in the clause (e.g. a docket) cannot supply its first page.
            if case and not BLANK_CASE.fullmatch(case):
                key = source_key(case)
            else:
                key = source_key(clause)
            inst = {
                "i": len(instances), "note": num, "order": order, "kind": kind,
                "text": clause, "key": key,
                "case_cite": case, "nested_cases": nested,
                "quoted": _has_quote(clause),
                "xref_note": sn, "xref_name": sname,
                "xref_target": None, "xref_status": None,
                # support-pass inputs (2026-10-24)
                "signal": signal_of(clause),
                "pincite": locate(clause, kind),
                "parenthetical": proposition_parenthetical(clause),
                "opinion_note": opinion_note(clause),
            }
            instances.append(inst)
            order += 1
            primary = kind in ("case", "case-unparsed")
            for inside, nc, context in mentions:
                if primary and not inside and nc == case:
                    primary = False
                    continue
                # Incidental cases are inventoried, but never support units.
                instances.append({
                    "i": len(instances), "note": num, "order": order,
                    "kind": "case" if nc else "case-unparsed",
                    "text": context, "key": source_key(context if not nc or BLANK_CASE.fullmatch(nc) else nc),
                    "case_cite": nc, "nested_cases": [], "quoted": False, "nested": True,
                    "xref_note": None, "xref_name": None,
                    "xref_target": None, "xref_status": None,
                    "signal": "", "pincite": "", "parenthetical": "", "opinion_note": "",
                })
                order += 1
    # a body quote pinned to a note with exactly one substantive instance is that
    # instance's quote (multi-cite notes are settled by the workflow's resolver)
    for num in body_quote_notes:
        subs = [x for x in instances if x["note"] == num and x["kind"] not in XREF_KINDS + ("text", "internal")]
        if len(subs) == 1:
            subs[0]["quoted"] = True
    _resolve_xrefs(instances)
    by_kind = {}
    for x in instances:
        by_kind[x["kind"]] = by_kind.get(x["kind"], 0) + 1
    secondary = {}
    for x in instances:
        if x["kind"] in ("article", "book", "statute", "internet", "other"):
            secondary.setdefault(x["key"], {"key": x["key"], "kind": x["kind"],
                                            "cite": x["text"], "notes": []})
            secondary[x["key"]]["notes"].append(x["note"])
    return {
        "draft": data.get("source"),
        "instance_count": len(instances),
        "by_kind": by_kind,
        "unresolved_xrefs": [x["i"] for x in instances
                             if x["xref_status"] in ("unresolved", "name-mismatch")],
        "secondary_cites": list(secondary.values()),
        "instances": instances,
    }


def _supra_by_name(instances, x, keys):
    """Fallback for a supra whose note number is stale (2026-11-12 run: 43 of 105 supras on the
    draft pointed two notes low after a renumbering, so an "Author, Short Title, supra note N"
    never reached the author's full cite and every quote on it lost its Zotero text). Look for
    the full cite by NAME instead: the earlier substantive instances whose text carries EVERY key
    the supra names (author surname plus any short-title word). Accepted only when all such
    instances are one source (one ledger key); two Merrill works with no title word to tell them
    apart stay unresolved. The status is left as it was, so the stale number is still reported."""
    if not keys:
        return None
    hits = [y for y in instances if y["i"] < x["i"] and not y.get("nested")
            and y["kind"] not in XREF_KINDS + ("text", "internal")
            and all(k in _surname(y["text"]) for k in keys)]
    if not hits or len({y["key"] for y in hits}) != 1:
        return None
    return hits[0]["i"]


def _resolve_xrefs(instances):
    # Returns (end index or None, whether the chain went through a by-name supra fallback).
    def follow(idx, hops=0, via=False):
        x = instances[idx]
        if x["kind"] not in XREF_KINDS or hops > 12:
            return idx, via
        t = x["xref_target"]
        if t is None and x.get("xref_by_name") is not None:
            t, via = x["xref_by_name"], True
        return follow(t, hops + 1, via) if t is not None else (None, via)

    # Index prior cases by the complete volume and reporter. "F." and
    # "F.3d" must not be treated as the same reporter.
    def volume_key(text):
        return re.sub(r"\s+", "", text).replace("’", "'")

    volumes = {}
    for x in instances:
        if x["kind"] == "case":
            volume = volume_key(x["case_cite"].rsplit(" ", 1)[0])
            volumes.setdefault(volume, []).append(x)
            continue
        status = None
        if x["kind"] == "id":
            # "Id." = the immediately preceding AUTHORITY; an internal "see infra
            # Part II" is not one and must be skipped, like prose.
            prev = [y for y in instances if y["i"] < x["i"]
                    and y["kind"] not in ("text", "internal") and not y.get("nested")]
            x["xref_target"] = prev[-1]["i"] if prev else None
        elif x["kind"] == "supra":
            cands = [y for y in instances if y["note"] == x["xref_note"]
                     and y["kind"] not in XREF_KINDS + ("text", "internal") and not y.get("nested")]
            # A target note holding only Id./short forms is left UNRESOLVED on purpose: a
            # "supra note N" must point at the note with the full citation, and on the real
            # test draft every such case was a renumbering break, not a chain to follow.
            pick = None
            keys = supra_name_keys(_strip_parens(x["text"]))
            if x["xref_name"]:
                keys.append(_surname(x["xref_name"].split("&")[0]))
            keys = [k for k in keys if k]
            if keys:
                for y in cands:
                    if any(k in _surname(y["text"]) for k in keys):
                        pick = y
                        break
                if pick is None and cands:
                    # The note exists and holds a full cite, but not of the author
                    # this supra names: the classic post-edit renumbering break.
                    # Never silently fall back to "whatever is in note N".
                    status = "name-mismatch"
            elif cands:
                pick = cands[0]
            x["xref_target"] = pick["i"] if pick else None
            if pick is None:
                x["xref_by_name"] = _supra_by_name(instances, x, keys)
        elif x["kind"] == "case-short":
            outer = _strip_parens(x["text"])
            m = SHORT_CASE.search(outer)
            earlier = volumes.get(volume_key(m.group(1) + m.group(2)), [])
            # Multiple first pages share this volume. Only a unique caption
            # match can distinguish them. Otherwise leave the short form open.
            if len({y["key"] for y in earlier}) > 1:
                name = norm(SIGNAL_RE.sub("", outer[:m.start()])).split()
                earlier = [y for y in earlier if name and name[-1] in
                           norm(_strip_parens(y["text"]).split(y["case_cite"])[0]).split()]
            x["xref_target"] = earlier[-1]["i"] if len({y["key"] for y in earlier}) == 1 else None
        else:
            continue
        x["xref_status"] = status or ("resolved" if x["xref_target"] is not None else "unresolved")
    for x in instances:
        if x["kind"] not in XREF_KINDS:
            continue
        if x["xref_target"] is None and x.get("xref_by_name") is None:
            continue
        end, via = follow(x["i"])
        if end is not None and via:
            # Reached the source only through a stale supra matched by name: the source is
            # known (the quote and support paths use it), the cross-reference is still broken.
            x["xref_name_final"] = end
            if x["xref_status"] == "resolved":
                x["xref_status"] = "unresolved"
        elif end is None:
            x["xref_status"] = "unresolved"
        else:
            x["xref_final"] = end


# ---- dispositions: reference implementation (mirrored in the workflow) -------
VERIFIED_VERDICTS = ("verbatim", "altered_marked", "fragment_framing")
FINDING_VERDICTS = ("mismatch", "not_found_in_sources", "syllabus_quote",
                    "superseded_source", "pincite_off")
# Opt-in support pass (2026-10-24). "overstated" is a CONFIRM item by design (the
# author's call, 2026-10-24): the source supports a narrower or weaker claim than
# the sentence makes, which is a judgment, never an error.
SUPPORT_FINDING_VERDICTS = ("contradicted", "not_supported")
SUPPORT_CONFIRM_VERDICTS = ("overstated",)
SUPPORTED_VERDICTS = ("supported", "supported_qualified")


def support_disposition(verdict):
    if verdict in SUPPORT_FINDING_VERDICTS:
        return "support-finding"
    if verdict in SUPPORT_CONFIRM_VERDICTS:
        return "support-confirm"
    if verdict in SUPPORTED_VERDICTS:
        return "supported"
    if verdict == "unverifiable":
        return "support-unverifiable"
    return None  # "unread" / unknown: the instance keeps its non-support disposition


def case_lookup(x):
    """A blank reporter has no unique page. Label each lookup separately,
    including its source key so a changed caption cannot clear an old finding."""
    cite = x["case_cite"]
    if cite and BLANK_CASE.fullmatch(cite):
        return "%s [n.%s #%s %s]" % (cite, x["note"], x["i"], x["key"])
    return cite


def assign_dispositions(ledger, case_existence=None, secondary_existence=None,
                        quote_verdicts=None, secondary_pass_ran=True,
                        case_pass_ran=True, support_verdicts=None, cite_mismatches=None):
    """case_existence: {case_lookup(instance): {"exists": bool|None}}
    secondary_existence: {source key: {"exists": bool|None}}
    quote_verdicts: {instance i: [verdict, ...]} (already joined to instances)
    support_verdicts: {instance i: verdict} from the opt-in support pass
    cite_mismatches: {instance i: reason} for full case citations whose case name or year
      differs from what the reporter cite resolved to (computed in the workflow, 2026-11-23)
    Mutates ledger instances in place, adding `disposition` (+ `reason`), and
    returns counts by disposition."""
    case_existence = case_existence or {}
    secondary_existence = secondary_existence or {}
    quote_verdicts = quote_verdicts or {}
    support_verdicts = support_verdicts or {}
    cite_mismatches = cite_mismatches or {}
    inst = ledger["instances"]
    for x in inst:
        k = x["kind"]
        sd = support_disposition(support_verdicts.get(x["i"]))
        if k == "text":
            x["disposition"] = "not-a-citation"
            continue
        if k == "case-unparsed":
            x["disposition"] = "unchecked"
            x["reason"] = "possible case citation with no recognized reporter; check manually"
            continue
        if k == "internal":
            x["disposition"] = "internal-ref"
            x["reason"] = "cross-reference within the draft (or an unfilled placeholder), not a source"
            continue
        if k in XREF_KINDS:
            if x["xref_status"] == "name-mismatch":
                x["disposition"] = "unresolved-xref"
                x["reason"] = ("supra names an author who is not cited in note %s — "
                               "likely a renumbered footnote" % x["xref_note"])
            elif x["xref_status"] != "resolved":
                x["disposition"] = "unresolved-xref"
                x["reason"] = "cross-reference target could not be resolved from the draft"
            else:
                x["disposition"] = "xref"
                x["reason"] = "resolves to instance %d (n.%d)" % (
                    x.get("xref_final", x["xref_target"]),
                    inst[x.get("xref_final", x["xref_target"])]["note"])
            if x["disposition"] == "unresolved-xref" and x.get("xref_name_final") is not None:
                x["reason"] += ("; the source itself was matched by author name to instance %d (n.%d)"
                                % (x["xref_name_final"], inst[x["xref_name_final"]]["note"]))
            # a quote hanging on an Id./supra still gets its own verdict record
            vs = quote_verdicts.get(x["i"], [])
            if any(v in FINDING_VERDICTS for v in vs):
                x["disposition"] = "finding"
            elif sd and x["xref_status"] == "resolved":
                # an "Id. at 512" read for support has its own status now
                x["disposition"] = sd
                x["reason"] = "support pass: %s" % support_verdicts[x["i"]]
            continue
        vs = quote_verdicts.get(x["i"], [])
        if k == "case":
            ex = case_existence.get(case_lookup(x) or "")
            ran = case_pass_ran
        else:
            ex = secondary_existence.get(x["key"])
            ran = secondary_pass_ran
        exists = None
        if ex:
            if ex.get("exists") is True:
                exists = True
            elif ex.get("exists") is False and ex.get("basis") != "unconfirmed":
                exists = False  # located a catalog/site and it is not there
            # exists False + basis "unconfirmed" = could not tell -> unverifiable below
        if any(v in FINDING_VERDICTS for v in vs) or exists is False or x["i"] in cite_mismatches:
            x["disposition"] = "finding"
            if x["i"] in cite_mismatches:
                x["reason"] = cite_mismatches[x["i"]]
        elif sd == "support-finding" or sd == "support-confirm":
            x["disposition"] = sd
            x["reason"] = "support pass: %s" % support_verdicts[x["i"]]
        elif any(v in VERIFIED_VERDICTS for v in vs):
            x["disposition"] = "verified"
        elif sd == "supported":
            x["disposition"] = "supported"
            x["reason"] = "support pass: %s" % support_verdicts[x["i"]]
        elif vs and all(v == "unverifiable" for v in vs):
            x["disposition"] = "unverifiable"
        elif sd == "support-unverifiable":
            x["disposition"] = "support-unverifiable"
            x["reason"] = "source exists; could not be read for support"
        elif exists is True:
            x["disposition"] = "existence-only"
            x["reason"] = "source exists; no quotation to verify; proposition support NOT assessed"
        elif ex is not None:  # ran, came back unconfirmed
            x["disposition"] = "unverifiable"
            x["reason"] = "existence could not be confirmed from free sources"
        else:
            x["disposition"] = "unchecked"
            x["reason"] = ("no existence pass ran for this kind" if not ran
                           else "not reached by any pass")
    counts = {}
    for x in inst:
        counts[x["disposition"]] = counts.get(x["disposition"], 0) + 1
    ledger["disposition_counts"] = counts
    return counts


def compact(ledger):
    """Small form for Workflow args: one short object per instance."""
    return [{"i": x["i"], "n": x["note"], "k": x["kind"], "c": x["text"],
             "key": x["key"], "case": case_lookup(x), "x": x.get("xref_final"),
             "xn": x.get("xref_name_final"),
             "xs": x["xref_status"], "q": x["quoted"],
             "s": x.get("signal", ""), "pin": x.get("pincite", ""),
             "par": bool(x.get("parenthetical"))} for x in ledger["instances"]]


def render(instances, anchors=None):
    """Markdown table for the companion '<draft> — Citation Ledger (Claude).md' file. Accepts the
    workflow's returned ledger (compact form with `d`) or the full form with `disposition`.
    `anchors` ({note number: anchor dict}, from extract.json's footnotes) adds the body
    sentence each note hangs on, so an existence-only row can be audited by eye."""
    anchors = anchors or {}
    cols = "| Note | # | Kind | Signal | Disposition | Citation (as in draft) |"
    sep = "|---|---|---|---|---|---|"
    if anchors:
        cols += " Supports (body sentence) |"
        sep += "---|"
    rows = [cols, sep]
    counts = {}
    for x in instances:
        d = x.get("d") or x.get("disposition") or "?"
        counts[d] = counts.get(d, 0) + 1
        text = (x.get("c") or x.get("text") or "").replace("|", "\\|")
        why = x.get("why") or x.get("reason") or ""
        note = x.get("n", x.get("note"))
        row = "| n.%s | %s | %s | %s | %s%s | %s |" % (
            note, x["i"], x.get("k", x.get("kind")), x.get("s", x.get("signal", "")) or "—", d,
            (" (%s)" % why) if why and d in ("unchecked", "unverifiable", "support-unverifiable", "finding") else "",
            text[:200])
        if anchors:
            a = anchors.get(str(note)) or anchors.get(note) or {}
            sent = (a.get("clause") or a.get("sentence") or "").replace("|", "\\|")
            row += " %s |" % sent[:220]
        rows.append(row)
    head = ["# Citation ledger", "",
            "Every citation instance the extractor found, with what the cite-check run did to it. "
            "`existence-only` = the source exists but was not read for whether it supports the "
            "proposition; `supported` / `support-confirm` / `support-finding` / "
            "`support-unverifiable` = the opt-in support pass read it (`support-confirm` is a "
            "possible overstatement to confirm, never an error); "
            "`xref` = an Id./supra/short form that inherits its antecedent's status; "
            "`unchecked` = no pass reached it; `internal-ref` = a cross-reference within the draft "
            "(infra/supra Section, or an unfilled placeholder), not a source. The Signal column "
            "is the Bluebook introductory signal (— = direct support, no signal).", "",
            "Totals: " + ", ".join("%s %d" % (k, v) for k, v in sorted(counts.items())), ""]
    return "\n".join(head + rows) + "\n"


def main(argv):
    if not argv:
        print(__doc__.split("Usage:")[1], file=sys.stderr)
        return 2
    if argv[0] == "--render":
        obj = json.load(open(argv[1], encoding="utf-8"))
        inst = obj["instances"] if isinstance(obj, dict) and "instances" in obj else \
            obj["ledger"] if isinstance(obj, dict) and "ledger" in obj else obj
        anchors = None
        if "--extract" in argv:  # join the body anchor sentence by footnote number
            ex = json.load(open(argv[argv.index("--extract") + 1], encoding="utf-8"))
            anchors = {k: v.get("anchor") or {} for k, v in ex.get("footnotes", {}).items()}
        sys.stdout.write(render(inst, anchors))
        return 0
    data = json.load(open(argv[0], encoding="utf-8"))
    ledger = build_ledger(data)
    if len(argv) > 1 and argv[1] == "--compact":
        print(json.dumps({"instances": compact(ledger),
                          "secondary": ledger["secondary_cites"]}, ensure_ascii=False))
        return 0
    if len(argv) > 1 and argv[1] == "--note":
        n = int(argv[2])
        for x in ledger["instances"]:
            if x["note"] == n:
                print("[%d] %-10s %s%s" % (x["i"], x["kind"], x["text"][:120],
                                          "  -> %s" % x["xref_target"] if x["xref_target"] is not None else ""))
        return 0
    payload = json.dumps(ledger, ensure_ascii=False, indent=1)
    if len(argv) > 1:
        with open(argv[1], "w", encoding="utf-8") as f:
            f.write(payload)
    print(json.dumps({"instance_count": ledger["instance_count"],
                      "by_kind": ledger["by_kind"],
                      "unique_secondary_cites": len(ledger["secondary_cites"]),
                      "unresolved_xrefs": len(ledger["unresolved_xrefs"])}, indent=2))
    if len(argv) == 1:
        print(payload)
    return 0


def run_with_out(run, argv):
    """--out FILE (WIN5): what would go to standard output is written to FILE instead, as UTF-8
    with \\n line ends, so a SKILL file need not redirect it with `>`. On Windows a redirect writes
    the console code page with Python 3.11-3.14 (UTF-16 in Windows PowerShell 5.1), which the
    readers of these files refuse. On a Mac the file is byte for byte what `>` wrote.

    --out-file PATHFILE (C5): the same, with FILE's path read from PATHFILE (utf8_stdio's
    read_text_file), for an output named after the draft: a shell changes a `$` or a backtick in
    a draft's file name even inside double quotation marks."""
    if "--out-file" in argv:
        from utf8_stdio import read_text_file
        i = argv.index("--out-file")
        if "--out" in argv:
            print("--out and --out-file were both given: give the path one way only, preferably in the file",
                  file=sys.stderr)
            return 2
        if i + 1 >= len(argv) or not argv[i + 1] or argv[i + 1].startswith("--"):
            print("--out-file needs the name of a file that holds the output path", file=sys.stderr)
            return 2
        try:
            path = read_text_file(argv[i + 1])
        except (OSError, ValueError) as e:
            print("cannot read the path file %s (%s)" % (argv[i + 1], e), file=sys.stderr)
            return 2
        if not path or "\n" in path:
            print("the path file %s must hold one path, on one line" % argv[i + 1], file=sys.stderr)
            return 2
        argv = argv[:i] + ["--out", path] + argv[i + 2:]
    if "--out" not in argv:
        return run(argv)
    i = argv.index("--out")
    if i + 1 >= len(argv) or not argv[i + 1] or argv[i + 1].startswith("--"):
        print("--out needs a file name", file=sys.stderr)
        return 2
    import contextlib
    with open(argv[i + 1], "w", encoding="utf-8", newline="\n") as out, contextlib.redirect_stdout(out):
        return run(argv[:i] + argv[i + 2:])


if __name__ == "__main__":
    from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    use_utf8()
    sys.exit(run_with_out(main, sys.argv[1:]))

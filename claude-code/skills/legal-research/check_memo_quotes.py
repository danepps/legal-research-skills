#!/usr/bin/env python3
"""Look for every quotation in a saved research memo in the sources the script can attach to it, by script.

The pipeline's cite-check confirms that each authority exists and is cited correctly. In lean
mode it does not re-open an opinion to confirm the words quoted from it or the page they are on,
so a memo's quotations rest on one reading agent's capture. This script narrows that gap after the
memo is saved, without a model reading anything: it pulls each quotation and, by pattern, the
citations in its footnote (or, with no footnote, its paragraph) out of the memo, finds a copy of
each source, and runs the cite-check skill's deterministic
verifier (verify_quotes.py) over it.

    check_memo_quotes.py <memo.md> [--sources DIR ...] [--fetch] [--append] [--workdir DIR]

--sources DIR  a folder searched recursively for local copies of the cases: .pdf or .txt files
               whose NAME carries the reporter cite ("Carter v. United States, 530 U.S. 255
               (2000).pdf"). Repeatable. A local copy is preferred to anything fetched.
--fetch        for a case with no local copy, try the public web: the Caselaw Access Project page
               built from a U.S. Reports cite, then a link the memo's footnote gives after that
               cite (Caselaw Access Project, Justia, LII, supremecourt.gov, govinfo.gov), then
               CourtListener's API text. Among a cite's own links, a page that prints the cite
               near its top is preferred; one that does not is still used if no other is found.
--append       write the results into the memo as an addendum, placed before the final
               "Production details" block. Refused (exit 2) if the memo already has one.
--compact      omit the redundant all-rows list from stdout. The addendum is unchanged.
--workdir DIR  where extracted source text is kept (default: a new temporary folder).

It prints a JSON summary: counts, every quotation's result, the pins that differ from the page
found, the quotations not found, and the citations no source could be found for. Its "checked" is
the number the addendum says were checked: every quotation compared with a copy of a source,
whatever the result, "needs_review" included; only "no_source" and "error" are not checked. It does not
change the memo's body; fix a differing pin by hand after looking at the page.

"needs_review" is a possible OCR or layout match only. Check the original before quoting. It is
given when the words match only with the letters a typeface joins (fi, fl, ffi) dropped, or only
across a page break or a blank line; either can hide a real difference ("fight" for "flight"),
so it is never reported as verbatim. For lost joined letters the row gives the page the words
were found on and the pin judged against it. For a passage across a page break it gives the page
of the passage's first half as a pointer, only when that half stands in one place in the text,
and does not judge the pin ("not judged: check it on the page found"); such a row is never in
pinDiffers.
What a result means. "verbatim" / "normalized" / "altered" are the verifier's tiers (exact;
typographic differences only; exact once the memo's marked ellipses and [brackets] are honored).
'Verbatim' means the quoted words appear, word for word, in the text named in the 'checked against'
column, which is one of the sources the script could attach by pattern to the quotation's footnote
(or, with no footnote, to its paragraph). It does not establish that this is the source the memo attributes the words to, or
whose words they are within it, so the named source should be read against the citation. (A note
that cites two sources, or a case quoting another, is confirmed against whichever of them holds the
words.) "found_elsewhere" means the words are not in any source attached to the quotation's
footnote but are in another source the memo cites (one the paragraph names, or one another
quotation's footnote cites), which usually signals a quotation inside a quotation or a wrong
footnote. "found_uncited" means the words are in one of
the memo's sources and the script could attach no source to the quotation (a table cell, or a
sentence whose footnote it could not resolve to a source it had a copy of, such as a brief or an
article the run kept no copy of), so nothing says which source they should be in.
"not_found" is a prompt to look at the page,
not proof of a misquotation: a quotation that runs across a page break under a footnote, or bad
OCR, can defeat the match. Pages come from the source's own page breaks: star pagination where the
text has it, otherwise counted from the first page of a local PDF, which is right only if the PDF
starts on the report's first page. The summary says which for every source.

Links (1.6.44). A memo's inline Markdown links are read with each link reduced to its words: the
address and any link title are never taken for a quotation, a citation, a pin or a short title, so
a memo gives the same results with links as without them. An address, bare or a link's, names the
source of the part of the note it stands in only when that part has no reporter or journal cite of
its own and is not a filed paper (a memorandum or a report cited by title), or, in a part whose
journal cite no kept copy gives, the copy whose whole title the part's words hold; with a journal
cite several copies give, it only chooses among those the words name. In a body paragraph or
inside a quotation it names none.

Refusals (second Codex review of the merge). Where the memo's text does not settle which source a
footnote means, the script attaches none, and the quotation is reported as having no source (or
as found_uncited), never checked against a guess: a shared journal cite whose copies the words do
not tell apart, or whose address names a copy the words exclude; a named short form that matches
no single full cite, or whose page falls outside that case; a filed paper whose title (with its
exhibit and docket entry), case cites, caption or date differs from every kept copy's; an Id.
whose antecedent note cites its case only in a parenthetical; a cite that stands only in a kept
copy's subsequent history, or after any words other than a parallel cite's pin; (fourth review) a
title, in roman type or italics, that is not the kept copy's whole title; an address two kept copies
share, unless the note names one's whole title; a paper filed in a case ('Appellee's Brief in
Fern v. Pines') that the run kept no copy of. Of two definitions of one footnote label the first,
the one a reader sees, is used, and the duplicate is reported (duplicateFootnotes). (fifth review) A
filed paper whose docket entry ('ECF No. 45', 'Dkt. 45', before or after the court's parenthetical)
differs from the copy's, or that states an entry the copy does not; an abbreviated party's paper
('Pet'r's Br. in Fern v. Pines') with no copy of its own, never the opinion; a title whose roman words
around an italic run ('After *Fern v. Pines*'), or whose document-word first part ('Final Rule, Harbor
Fees'), the copy's title does not share. An Id. follows the note shown before it, in the order of
first reference in the body; a note the body never references is nobody's antecedent. An address
inside a 'quoting' or 'citing' parenthetical is that work's, for a held copy and for a fetch alike.
(sixth review) A filed paper's identity is read as one structure: its title, case, docket number,
date, docket entries (any spelling: 'ECF Nos. 45 and 46', 'Dkt. #45', '45–2') and exhibits ('Ex.
B'), each element by one reader wherever it is stated, also after a citing parenthetical; an entry
or exhibit the reader sees but cannot read ('ECF No. forty-five', 'Ex. Two') matches no copy. A
paper named by any party's possessive ('Alder’s Reply Br. in ...', 'Petitioner’s brief in ...') is
a filed paper. An Id. follows the note rendered just before each of its uses (every use of a label
counts; a marker in code, an HTML comment or escaped does not), and stands for nothing when its uses
follow notes of different sources. An address after a subsequent-history phrase ('aff'd') is the
later decision's; a bare one there is given to neither decision. (seventh review) Only the first
authority of a citation, before any history phrase, is a source for its note's quotation: the later
decision is never tried for it. An Id. after a note whose own citation names more than one
authority (a string cite, 'Compare A, with B') stands for none, unless all but one are in 'quoting'
or 'citing' parentheticals. A filed paper's docket entries and exhibits are each found by a crude
detector in any case ('ex. B', 'ecf no. 21', 'Exhibit Thirteen') and read by a separate reader; an
element the reader cannot read whole ('Dkt. No. 21.2', 'ECF Nos. 21 and [22]', 'Exhibits A through
C') matches only the same words in a copy, and exhibits must agree on both sides (a copy kept as
an exhibit is not the declaration it is attached to). A party's paper is a filed paper whatever
the party's name ('O’Brien’s brief in ...', 'Harbor, Inc.’s brief in ...'). A marker in code inside
a block quote or a list item is no use.

Stdlib only; needs pdftotext for PDFs. Uses fetch_page.py and cl_case_tools.py from this folder
and ../cite-check/scripts/verify_quotes.py.
"""
from __future__ import annotations

import argparse
import bisect
import datetime
import html
import io
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import urllib.request
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUNDLED_VERIFIER = HERE.parent / "cite-check" / "scripts" / "verify_quotes.py"
VERIFIER = BUNDLED_VERIFIER
# The pin of a 'Check the original' row for a passage across a page break: not judged.
SPLIT_PIN = "not judged: check it on the page found"
FETCH_PAGE = HERE / "fetch_page.py"

REPORTER = r"(U\.\s?S\.|S\.\s?Ct\.|L\.\s?Ed\.(?:\s?2d)?|F\.(?:\s?(?:2d|3d|4th))?|F\.\s?Supp\.(?:\s?[23]d)?|Op\.\s?O\.\s?L\.\s?C\.|Op\.\s?Att'?y\s?Gen\.)"
CITE = re.compile(r"\b(\d{1,3})\s+" + REPORTER + r"\s+(?:\([^)]{1,20}\)\s+)?(\d{1,5})\b")
SHORT = re.compile(r"\b(\d{1,3})\s+" + REPORTER + r"\s+at\s+(\d{1,5})")
FOOTNOTE_DEF = re.compile(r"^\[\^([^\]]+)\]:\s*(.*)$")
MARKER_RUN = re.compile(r"(?:\[\^[^\]]+\])+")
MARKER = re.compile(r"\[\^([^\]]+)\]")
# A bare address. It stops at a link mark (below), which never occurs in a memo's own text.
URL = re.compile(r"https?://[^\s)>\]\U000F0000-\U000FFFFD]+", re.I)
# An inline Markdown link, [label](destination) or [label](destination "title"), and an image,
# ![alt](destination) (1.6.44, T22). A memo's citations are read with each link reduced to its
# label: the destination and the title are never read as a quotation, a citation, a pin or a short
# title, so a memo gives the same results with links as without them. delink() puts one mark
# character where the link was, and the mark stands for the address where addresses are collected
# (urls_in in parse_memo, which limits where a link's address may name a source). Only a
# destination with a scheme, or a path or anchor, is a link; "[sic](1990)" is text. A label may hold one level of brackets
# ("[hereinafter A]") but not another link, and may run onto a second line; a title may be in
# straight or curly quotation marks or in parentheses. A reference definition ("[a]: address
# "title"") is reduced to a mark alone, so its title is not read either.
# The destination may hold parentheses three deep ("file_(Part_(Two))"), as a balanced one may.
_DEST_PAREN = r"\((?:[^\s()<>]|\((?:[^\s()<>]|\([^\s()<>]*\))*\))*\)"
LINK = re.compile(r"!?\[(?!\^)((?:[^\[\]\n]|\n(?![ \t]*\n)|\[[^\[\]\n]*\](?!\())*)\]\(\s*(<[^<>\n]*>|(?:[^\s()<>]|" + _DEST_PAREN + r")+)"
                  r"(\s+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)|“[^”\n]*”|‘[^’\n]*’))?\s*\)")
# Its destination may stand on the line after the label, and its title on the line after that (as
# REF_DEF_G in legal-research.workflow.js reads it).
LINK_DEF = re.compile(r"^ {0,3}\[(?!\^)([^\]\n]+)\]:[ \t]*(?:\n[ \t]*)?(<[^<>\n]*>|\S+)"
                      r"(?:(?:[ \t]+|[ \t]*\n[ \t]*)(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*$", re.M)
# A full or collapsed reference link, "[clerk][role]" or "[clerk][]": reduced to its words when the
# label it names is defined in the memo (so "[t]he" and "[sic]" stay as they are).
REF_LINK = re.compile(r"!?\[(?!\^)([^\[\]\n]+)\]\[([^\[\]\n]*)\]")
# A shortcut reference: "[label]" not followed by a destination, another label or a colon.
SHORTCUT_REF = re.compile(r"!?(?<![\]\\])\[(?!\^)([^\[\]\n]+)\](?![\(\[:])()")
# Code a renderer reads as code: a fenced block, an inline code span (backtick runs of one length).
CODE_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}\1[`~]*[ \t]*$|\Z)", re.M | re.S)
CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)\1(?!`)", re.S)
CODE_HOLD = re.compile("[]")
LINK_DEST = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.\-]*:|/|#|\.\.?/)")
LINK_MARK0, LINK_MARKS = 0xF0000, 0xFFFD  # plane-15 private use: one character per link
MARK_RE = re.compile("[\U000F0000-\U000FFFFD]")
END_OF_BODY = re.compile(r"^## (Table of Authorities|Limits of this research|Addendum)", re.M)
ADDENDUM_TITLE = "## Addendum: quotation check against the sources"
FETCHABLE = ("static.case.law", "supreme.justia.com", "law.cornell.edu", "supremecourt.gov", "tile.loc.gov", "govinfo.gov")


THEMATIC_BREAK = re.compile(r" {0,3}(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})")
TABLE_DELIM = re.compile(r" {0,3}\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*")


def _table_lines(lines):
    """For each line, whether it is a table's line in Pandoc's GFM reader: the delimiter row under
    a header row, and each row after it, every one holding a '|', with or without outer pipes
    (fifth review: 'Issue | Result' / '--- | ---' / 'Motion | Denied' is a table). A line without
    a '|' ends the table (Pandoc 3.14 reads it as a new paragraph, so a definition after it is that
    paragraph's text). One pass over the lines. (sixth review) The header row and the delimiter row
    must have the same number of cells, as Pandoc requires (checked with pandoc -f gfm 3.14: 'One |
    Two | Three' over '--- | ---' is a paragraph, and a definition after it is its text); an
    escaped pipe ('\\|') divides no cells. Before, any pipe above a delimiter row made a table."""
    out, table = [False] * len(lines), False
    for i, line in enumerate(lines):
        if "|" not in line or not line.strip():
            table = False
        elif not table and i and "|" in _unescaped(lines[i - 1]) and lines[i - 1].strip() and TABLE_DELIM.fullmatch(line) \
                and _cells(lines[i - 1]) == _cells(line):
            table = True
        out[i] = table
    return out


def _unescaped(line):
    """A line with its escaped pipes ('\\|') removed."""
    return re.sub(r"\\\|", "", line)


def _cells(line):
    """How many cells a table row has: its unescaped pipes, less an opening and a closing one."""
    s = _unescaped(line).strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") else s
    return s.count("|") + 1


def _block_closed(lines, i, held, tables):
    """Whether line i - 1 closes its block, so that a reference definition may begin on line i (as
    Pandoc's GFM reader reads it): a thematic break, a setext heading's underline under a line of
    text, a closing code fence (held: the code set aside by delink), or a table's line (tables:
    _table_lines). (fifth review) Reads only the lines it names: before, every definition copied
    and split the whole memo before it, quadratic in the number of definitions."""
    if i < 1:
        return False
    prev = lines[i - 1]
    if THEMATIC_BREAK.fullmatch(prev):
        return True
    if re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", prev) and i > 1 and lines[i - 2].strip():
        return True
    fence = re.fullmatch(r" {0,3}(\d+)[ \t]*", prev)
    if fence and re.match(r" {0,3}(?:```|~~~)", held[int(fence.group(1))]):
        return True
    return tables[i - 1]


def delink(text):
    """The text with each inline link reduced to a mark character and its label, and the links'
    destinations in order (the mark for the i-th is chr(LINK_MARK0 + i)). plain() of the result is
    the text a reader sees, with no link syntax and no address. A private-use character the text
    already holds in the marks' range is dropped first (plain() would drop it anyway), so only the
    marks delink issues are ever read as links."""
    dests = []
    text = MARK_RE.sub("", text)
    # Code is set aside first, as a renderer does: a definition or a link inside a fenced block or
    # an inline code span is neither (second review of the merge: '[berth]: ...' in a fence had
    # made '[harbor][berth]' in a quotation read as a link). It is put back unchanged at the end.
    text = CODE_HOLD.sub("", text)
    held = []

    def hold(m):
        held.append(m.group(0))
        return "%d" % (len(held) - 1)

    text = CODE_SPAN.sub(hold, CODE_FENCE.sub(hold, text))
    # A reference definition counts only where a renderer reads one: where a block may begin (at
    # the start, after a blank line or a heading), or right after another definition. On a
    # paragraph's continuation line it is the paragraph's text (third review of the merge:
    # '[Minutes]: https://...' under a note's line had made '[Minutes]' in that note a link).
    # (fourth review) Checked against pandoc -f gfm 3.14: a definition also begins after a thematic
    # break, a setext heading's underline, a closing code fence and a table's last row; not on the
    # line after a list item's, a block quote's or a footnote's line (it continues that block).
    lead = len(text) - len(text.lstrip())
    defs, last = [], None
    # (fifth review) the memo's lines and where each starts, once: a definition looks only at the
    # lines before its own (_block_closed), never at a copy of the whole memo before it
    lines = text.split("\n")
    starts, at = [], 0
    for line in lines:
        starts.append(at)
        at += len(line) + 1
    tables = _table_lines(lines)
    for m in LINK_DEF.finditer(text):
        before = text[max(0, m.start() - 400): m.start()]
        if m.start() <= lead or re.search(r"\n[ \t]*\n$", before) or re.search(r"(?:^|\n) {0,3}#{1,6}(?:[ \t][^\n]*)?\n$", before) \
                or (last is not None and text[last:m.start()] == "\n") or _block_closed(lines, bisect.bisect_right(starts, m.start()) - 1, held, tables):
            defs.append(m)
            last = m.end()
    defined = {}
    for m in defs:
        defined.setdefault(" ".join(m.group(1).lower().split()), m.group(2).strip("<>").strip())

    def sub(m):
        dest = m.group(2).strip()
        if dest.startswith("<") and dest.endswith(">"):
            dest = dest[1:-1].strip()
        # a destination with a title is a link whatever its form, so the title is never read
        if (not LINK_DEST.match(dest) and not m.group(3)) or len(dests) >= LINK_MARKS:
            return m.group(0)
        dests.append(dest)
        return chr(LINK_MARK0 + len(dests) - 1) + m.group(1)

    def sub_def(m):
        dest = m.group(2).strip("<>").strip()
        if len(dests) >= LINK_MARKS:
            return m.group(0)
        dests.append(dest)
        return chr(LINK_MARK0 + len(dests) - 1)

    def sub_ref(m):
        label = " ".join((m.group(2) or m.group(1)).lower().split())
        if label not in defined or len(dests) >= LINK_MARKS:
            return m.group(0)
        dests.append(defined[label])
        return chr(LINK_MARK0 + len(dests) - 1) + m.group(1)

    # a shortcut reference, "[harbor]" alone, is a link when its label is defined (as a renderer
    # reads it), and stays as written when not ("[t]he", "[sic]")
    pieces, at = [], 0
    for m in defs:
        pieces += [text[at:m.start()], sub_def(m)]
        at = m.end()
    text = "".join(pieces) + text[at:]
    out = SHORTCUT_REF.sub(sub_ref, REF_LINK.sub(sub_ref, LINK.sub(sub, text)))
    return re.sub("(\\d+)", lambda m: held[int(m.group(1))], out), dests


def plain(s):
    """A delinked string without its link marks."""
    return MARK_RE.sub("", s)


def link_free(s):
    """A string (a citation from the run's own list) with any link reduced to its label."""
    return plain(delink(str(s or ""))[0])


def key_of(vol, rep, page):
    return "%s %s %s" % (vol, re.sub(r"[^a-z0-9]", "", rep.lower()), page)


def names_key(key, text):
    """Whether a fetched page prints the cite it was fetched for, near its top. Used only to prefer
    one of a cite's pages to another: a slip opinion or a page that prints only a parallel cite is
    the right page without it, so no page is discarded for failing this."""
    return any(key_of(*m.groups()) == key for m in CITE.finditer(text[:3000]))


# How a key's reporter is written out again. Only "us" and "sct" used to be mapped, so every
# other cite went to CourtListener's lookup as "951 f3d 510" and was not found (first live run,
# 2026-11-30: 8 of 39 quotations could be checked).
REPORTER_NAMES = {"us": "U.S.", "sct": "S. Ct.", "led": "L. Ed.", "led2d": "L. Ed. 2d", "f": "F.", "f2d": "F.2d", "f3d": "F.3d", "f4th": "F.4th",
                  "fsupp": "F. Supp.", "fsupp2d": "F. Supp. 2d", "fsupp3d": "F. Supp. 3d", "opolc": "Op. O.L.C.", "opattygen": "Op. Att'y Gen."}
DOC_NAMES = {}  # key of a source that has no reporter cite ("0 doc 3") -> how the run named it
DOC_CITES = {}  # (volume, publication, page) of such a source, from the run's citation -> its keys
DOC_FILED = {}  # key of a filed document (a brief, a transcript) -> what identifies it (filed_ident)
DOC_TITLES = {}  # key of such a source that is not a filed paper -> the words of its title (title_words)
RUN_CITES = {}  # key of a run copy -> the citation the run kept it under (what checkedAgainst names)
DOC_SEGS = {}  # key of a DOC_TITLES source -> (its whole-title readings, its author's words): title_reading
URL_SHARED = {}  # an address (norm_url) two run copies were kept under -> their keys; it names neither alone


# The signals before a cite, italic or not, each with the comma that may follow it ("See, e.g.,",
# "But see, e.g.,") and "See generally" (2026-12-11: "See, e.g., Br. for Resp't at 14, Gamma v.
# Delta" had been read as the case and checked against its opinion). "Generally" alone is a
# title's word.
SIGNALS = re.compile(r"^\W*(?:(?:see(?:\s+generally)?|also|cf\.?|but|accord|compare|contra|e\.g\.)(?:,\s*|\s+))*", re.I)
SIGNAL_RUN = re.compile(r"^\W*(?:(?:see(?:\s+generally|\s+also)?|also|cf\.?|but|accord|compare|contra|e\.g\.|with|and|id\.?)[,.]*\s*)+$", re.I)


def unsign(s):
    """A citation as read for identity: without italics, links, extra spaces or its signals."""
    return SIGNALS.sub("", " ".join(re.sub(r"[*_]", "", plain(s)).split()))


def title_seq(s):
    """The words of a title in order, lower case, without signals, italics, links or punctuation."""
    s = re.sub(r"^\W*(?:(?:see|also|cf\.?|but|accord|compare|contra|e\.g\.,?)\s+)*", "", re.sub(r"[*_]", "", plain(s)), flags=re.I)
    return tuple(w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in ("at",))


def title_words(s):
    """The words of a title, lower case, without signals, italics, links or punctuation."""
    return frozenset(title_seq(s))


# Where a title is in the words before a citation's cite (fourth review: every run of comma parts
# had been a possible whole title, so 'Bells' stood for 'Harbors, Bells, and Tides'; and a title
# in roman type was never compared). Bluebook order is author(s), then title, then the cite: the
# title ends at the cite and begins after the authors. An author is a person's name (two or more
# capitalised words or initials: "Avery Cole", "Avery B. Cole, Jr.", "Cole et al."), names joined by
# "&" or "and" ("Cole & Hart"), or a list whose last part is so joined ("Avery Cole, Robin Hart &
# Lee Park"); an agency named in the same way ("Harbor Comm'n") is one too. A first part that may be
# an author or the title's start gives two readings: with it and without it. A sub-run of the
# title is never a reading. An italic run that ends the words (save a pin) is the title alone.
_NAME_WORD = r"(?:[A-Z][\w'’\-]*\.?|(?:de|van|von|der|den|la|le|du|da|di|del|y|bin|ibn)(?=\s+[A-Z]))"
_PERSON = re.compile(r"\s*%s(?:\s+%s)+(?:,?\s+(?:Jr|Sr|II|III|IV)\.?)?(?:\s+et\s+al\.?)?\s*$" % (_NAME_WORD, _NAME_WORD))
_JOINED = re.compile(r"\s*%s(?:\s+%s)*(?:\s*,?\s+(?:&|and)\s+%s(?:\s+%s)*)+\s*$" % ((_NAME_WORD,) * 4))
_NAME_SUFFIX = re.compile(r"\s*(?:Jr|Sr|II|III|IV)\.?\s*$")
_ITALIC_RUN = re.compile(r"(?<![*\w])\*([^*]+)\*(?![*\w])|(?<![_\w])_([^_]+)_(?![_\w])")
# (fifth review) A first part that holds a document's word, or opens with an article, a preposition or
# a title's opening verb, is the title's start, not an author: 'Final Rule, Harbor Fees' is one
# title, so 'Harbor Fees' does not name it, nor does 'Interim Rule, Harbor Fees'. An initial ('A.')
# is a name's.
_NOT_NAME = re.compile(r"^\s*(?:The|A|An|On|In|Of|After|Before|Toward|Towards|Against|Beyond|Beneath|Why|How|What|When|Where|Rethinking|Reconsidering|Revisiting)\s"
                       r"|\b(?:Final|Proposed|Interim|Temporary|Rules?|Notices?|Orders?|Reports?|Correction|Amendments?|Guidance|Statement|Policy|Memorandum"
                       r"|Opinion|Letter|Bulletin|Manual|Comments?|Request|Regulations?|Act|Standards?|Determination|Decision|Announcement|Advisory|Circular"
                       r"|Handbook)\b")


# (sixth review) An institution named as author is an author whatever document word its name holds
# ("Harbor Policy Institute", "Harbor Standards Board", "Center for Policy Research"): a part of
# capitalised words (and "for", "of", "on", "and", "&", "the" between them) whose institution word
# ends it or is followed by "for", "of" or "on". The fifth round's _NOT_NAME had made 'Policy' and
# 'Standards' a title's words, and the copy kept under such an author was lost. A part that opens
# like a title (a gerund, or _NOT_NAME's openers other than "The") is still a title.
_INSTITUTION_WORD = (r"(?:Institute|Institution|Board|Commission|Comm['’]n|Council|Center|Centre|Foundation|Agency|Department|Dep['’]t|Office"
                     r"|Association|Ass['’]n|Society|Committee|Bureau|Authority|Administration|Academy|Conference|Coalition|League|Union|Forum"
                     r"|Project|Program|Trust|Fund|Panel|Service|Ministry|Secretariat|Caucus|Clinic)")
_INSTITUTION = re.compile(r"\s*(?:The\s+)?[A-Z][\w.'’&\-]*(?:\s+(?:(?:for|of|on|and|the)\s+)*(?:&\s+)?[A-Z][\w.'’&\-]*)*\s*$")
_INST_AT = re.compile(r"\b" + _INSTITUTION_WORD + r"(?:\s*$|\s+(?:for|of|on)\s)")


def _institution(part):
    """Whether a comma part may be an institution as author (_INSTITUTION, _INST_AT)."""
    first = (part.split() or [""])[0]
    return bool(_INSTITUTION.match(part) and _INST_AT.search(part)) and not first.endswith("ing") \
        and not re.match(r"\s*(?:A|An|On|In|Of|After|Before|Toward|Towards|Against|Beyond|Beneath|Why|How|What|When|Where)\s", part)


def _person(part):
    """Whether a comma part may be one author's name (_PERSON), not a title's start (_NOT_NAME), or
    an institution (_institution)."""
    return (bool(_PERSON.match(part)) and not _NOT_NAME.search(part)) or _institution(part)


def _joined(part):
    """Whether a comma part may be authors joined by '&' or 'and' (_JOINED), not a title's start."""
    return bool(_JOINED.match(part)) and not _NOT_NAME.search(part)


def title_reading(lead):
    """(readings, author words, single) for the words before a citation's cite: each reading of
    where the whole title is, as title_seq; the words of the author part (empty when none is read);
    and whether the words were one comma part in roman type, which may be the author alone or the
    title alone. ((), ..) when there are no words."""
    s = plain(lead)
    s = re.sub(r"\[hereinafter[^\]]*\]", " ", s)
    s = re.sub(r"<?https?://[^\s>]*>?", " ", s)
    s = SIGNALS.sub("", s.strip())
    runs = [m for m in _ITALIC_RUN.finditer(s) if not SIGNAL_RUN.match(m.group(1) or m.group(2))]
    if runs:
        last = runs[-1]
        # the italic run is the title when only a pin follows it ("*River Rights*, ", "*Records* 45")
        # and it opens its comma part (fifth review: in 'After *Alder v. Vale*' the roman 'After' is
        # the title's first word, so the title is 'After Alder v. Vale', not 'Alder v. Vale')
        opens = re.sub(r"[*_]", "", re.split(r",(?!\d{3}(?!\d))", s[: last.start()])[-1]).strip()
        if (not opens or SIGNAL_RUN.match(opens)) and re.fullmatch(r"[\s,.]*(?:\d[\d,\-–]*\s*)?(?:n\.\s*\d+\s*)?[\s,.]*", s[last.end():]):
            seq = title_seq(last.group(1) or last.group(2))
            if seq:
                return {seq}, title_words(s[: last.start()]), False
    s = re.sub(r"[*_]", "", s)
    parts = [p for p in re.split(r",(?!\d{3}(?!\d))", s) if re.search(r"[A-Za-z0-9]", p)]
    i = 1
    while i < len(parts):
        if _NAME_SUFFIX.match(parts[i]):
            parts[i - 1] += "," + parts.pop(i)
        else:
            i += 1
    if not parts:
        return set(), frozenset(), False
    if len(parts) == 1:
        return {title_seq(parts[0])} - {()}, frozenset(), True
    j = 0
    if _person(parts[0]) or _joined(parts[0]):
        j = 1
        if not _joined(parts[0]):
            # a list of authors: single names, then the last joined by "&" or "and"
            k = 1
            while k < len(parts) - 1 and _person(parts[k]) and not _joined(parts[k]):
                k += 1
            if k < len(parts) - 1 and _joined(parts[k]):
                j = k + 1
    readings = {title_seq(",".join(parts))}
    if j:
        readings.add(title_seq(",".join(parts[j:])))
    return readings - {()}, title_words(",".join(parts[:j])) if j else frozenset(), False


def title_agrees(k, lead, learned=frozenset()):
    """Whether the words before a note part's cite (`lead`) and run copy k's citation name one work:
    "title" when a reading of the note's title is a reading of the copy's whole title; "author"
    when the note's words are only the copy's author (its own, or one a note that reached the copy
    by its address or cite gave: `learned`), as in a short form ("Cole & Hart, 12 Example L. Rev.
    100, at 105"); "open" when either has no title words to compare (a copy whose citation is
    unknown or gives no words, a note that gives only the cite); "" when they differ. 'Correction to
    Harbor Tidal Notice' is not 'Harbor Tidal Notice', and 'Bells' is not 'Harbors, Bells, and
    Tides', in roman type as in italics."""
    held = DOC_SEGS.get(k)
    if not held or not held[0]:
        return "open"
    readings, author = held
    nread, _, _ = title_reading(lead)
    if not nread:
        return "open"
    if nread & readings:
        return "title"
    words = title_words(re.sub(r"<?https?://[^\s>]*>?|\[hereinafter[^\]]*\]", " ", plain(lead)))
    italic = any(not SIGNAL_RUN.match(m.group(1) or m.group(2)) for m in _ITALIC_RUN.finditer(plain(lead)))
    if words and not italic and words <= (author | frozenset(learned)):
        return "author"
    return ""


def title_fits(keys, words):
    """Of the run copies `keys`, those whose whole title stands in `words` (a note part's words),
    and of those only the fullest: a part that names "Correction to Harbor Tidal Notice" names the
    correction, not the notice whose title its words also hold. A copy with no recorded title
    never fits."""
    fit = [k for k in keys if DOC_TITLES.get(k) and DOC_TITLES[k] <= words]
    return [k for k in fit if not any(DOC_TITLES[k] < DOC_TITLES[o] for o in fit)]

# A source cited by volume, publication and first page: "12 Example L. Rev. 100", "2019 Sup. Ct.
# Rev. 1". A reporter cite matches too; it is told apart by its publication (REPORTER_NAMES below)
# and left to CITE. A docket number ("No. 23 Civ. 1234") is not one.
JOURNAL = re.compile(r"(?<!No\.\s)(?<!No\.)(?<!Nos\.\s)\b(\d{1,4})\s+((?:(?:[A-Z][\w.&'’]*|on|of|the|and|for|&)\s+){1,7}?)(\d{1,5})\b")

# A filed document cited by its title before the case it was filed in: "Brief for Respondent at
# 12, Gamma v. Delta, 603 U.S. 593", "Indictment ¶ 12, United States v. Rho, ...", "ECF No. 45, at
# 3, ...", "Hr'g Tr. 14:2, ...", "Brief for Respondent, Gamma v. Delta, ...". The test is on the
# text before the citation's first parenthesis (so a date's digit is not a pin), cut into parts at
# its commas (not the comma in "13,769"). By structure, whatever the paper is called: the first part
# is not a case name, it gives a pin (a page, a paragraph, "at", a docket-entry number), and a case
# name begins after a later comma. Or by name: the first part holds one of the words below, and
# gives a pin there, or is a paper known by its number ("Pretrial Order No. 5"), or a case name
# follows. A part that begins "Id." or holds "supra" is a pointer, not a document; a sentence
# before a case (PROSE_OPEN) is not a title.
# What stays a case or an ordinary source: a party name that runs past a comma ("Motion Picture
# Ass'n of Am., Inc. v. Rho", "Letter Carriers, Branch 496 v. Austin"), a case whose name holds one
# of the words and gives no pin ("Order of Railroad Telegraphers v. ...", "Petition of Kinsman
# Transit Co."), a reported advisory opinion ("Opinion of the Justices, 300 Mass. 500"), an author
# whose surname is one of the words ("Avery Brief, Alpha v. Beta Revisited, 12 Example L. Rev.
# 100": the word does not begin the title), and a numbered document ("Exec. Order No. 13,769, 82
# Fed. Reg. 8977": a number after "No." is not a pin).
FILED_WORD = re.compile(r"(?<![\w.])(?:Brief|Br\.|Petition|Pet\.|Reply|Motion|Mot\.|Memorandum|Mem\.|Letter|Transcript|Tr\.|Order|Opinion|Complaint|Compl\."
                        r"|Declaration|Decl\.|Affidavit|Aff\.|Answer|Response|Resp\.|Opposition|Opp['’]n|Notice|Stipulation|Appendix|J\.\s?A\.|Oral\s+Arg"
                        r"|Application|Appl\.|Amicus|Amici|Exhibit)(?!\w)")
# A sentence before a case is not a paper's title: a first part that opens like one and ends, its pin
# aside, in a lower-case word ("The Court's Opinion is plain on this", "As the Reply concedes",
# "The Order issued in 2020"). "The Government's Brief" and "Brief in opposition" are titles.
PROSE_OPEN = re.compile(r"\s*(?:The|A|An|As|In|On|At|This|That|When|Where|While|After|Before|Because|If|Although|But)\s")
CASE_START = re.compile(r"\s*[*_]*\s*(?:In\s+re\b|Ex\s+parte\b|Matter\s+of\b|[A-Z][^,]*?\sv\.?\s)")
# The rest of a party's name after a comma: "Inc. v. Rho", "Branch 496 v. Austin".
NAME_GOES_ON = re.compile(r"\s*(?:Inc|Co|Corp|Ltd|LLC|L\.\s?L\.\s?C|L\.\s?P|LLP|N\.\s?A|P\.\s?C|S\.\s?A|Jr|Sr|Branch|Local|Lodge|AFL-CIO)\b")
DOCKET_ENTRY = r"\b(?:Dkt\.?|Docket(?:\s+Entry)?(?:\s+No\.?)?|ECF(?:\s+(?:Doc\.?|No\.?))*|D\.\s?E\.|Doc(?:ument)?\.?(?:\s+No\.?)?)\s*(?:#\s*:?\s*)?\d+"
# (sixth review) A filed paper's docket entries and exhibits are each read by one reader, which
# also says when it saw such an element and could not read it. (seventh review) The detector and the
# reader are now separate, and the detector is crude on purpose: the reader's own pattern had been
# the detector too, so a spelling it missed ('ex. B', 'Exhibit Thirteen', 'ecf no. 21') was also
# unseen, and the paper matched a copy of another exhibit or entry.
#
# Detectors, in any case. A docket entry: 'ECF', 'Dkt', 'Doc', 'Docket', 'Document' (or their
# plurals), 'D.E.' or an attachment's 'Att.', 'Attach.' or 'Attachment' as a word, or '#' before a
# number. An exhibit: 'ex', 'exh', 'exs', 'exhs',
# 'exhibit' or 'exhibits' as a word ('ex parte', 'ex rel.', 'ex post', 'ex ante' and 'ex officio'
# are words of a caption or of the law, not exhibits). Either may be followed by anything.
ENTRY_DETECT = re.compile(r"(?<![\w'’])(?:ecf|dkts?|docs?|dockets?|documents?|d\.\s?e|att(?:ach(?:ment)?)?s?)(?![\w'’\-])\.?|(?<![\w&#])#(?=\s*(?::\s*)?\d)", re.I)
EXHIBIT_DETECT = re.compile(r"(?<![\w'’])(?:exhibits?|exhs?|exs?)(?![\w'’\-])(?!\.?\s+(?:parte|rel|post|ante|officio)\b)\.?", re.I)
# Readers, in any case, each one step at a time from the detector's word, so that no run of
# whitespace is tried two ways (seventh review: 'Dkt. #' then 3,200 spaces took 91 ms). A docket
# entry: an optional 'Doc.', 'Entry' or 'Entries', an optional 'No.' or 'Nos.', an optional '#' or
# '#:', then one entry or a list joined by commas, 'and' or '&', each its number and an attachment's
# after a hyphen or a dash ('45-2', '45–2'). An exhibit: an optional 'No.', then one designation or
# a list ('A', '5', 'A-1'; a single lower-case letter too). 'Docket No.' before a docket number's
# shape ('Docket No. 22-345') is the case's number (DOCKET_NO), and no element.
_E_SUB = re.compile(r"(?:doc(?:ument)?\.?|entry|entries)(?![\w'’])", re.I)
_E_NO = re.compile(r"(?:nos?|numbers?)(?![\w'’])\.?", re.I)
_E_HASH = re.compile(r"#(?:\s*:)?")
_ENTRY_ITEM = r"\d+(?:\s*[-–—]\s*\d+)?(?![\w\-–—:\[\]])"
_E_FIRST = re.compile(_ENTRY_ITEM)
_E_MORE = re.compile(r"(?:\s*,\s*(?:and\s+|&\s*)?|\s+and\s+|\s*&\s*)(" + _ENTRY_ITEM + r")(?!\s+(?!and\b|at\b)[A-Za-z])", re.I)
_EX_ITEM = r"(?:[A-Z]{1,3}|[a-z](?![A-Za-z])|\d{1,4})(?:[-–—.]?(?:\d{1,4}|[A-Z]))?(?![\w\-–—\[\]])"
_X_FIRST = re.compile(_EX_ITEM)
_X_MORE = re.compile(r"(?:\s*,\s*(?:and\s+|&\s*)?|\s+and\s+|\s*&\s*)(" + _EX_ITEM + r")")
_WS = re.compile(r"\s*")
# A docket number's shape after "Docket No.": a colon, a court's letters, or a hyphen.
_DOCKET_SHAPE = re.compile(r"\s*(?:Nos?|Numbers?)\.?\s*\d+(?:[-–:]\s*\w|\s+(?:Civ|Cv|CV|Cr|Crim|MC|Misc)\b)", re.I)
# A reading is complete when what follows it, up to the next comma, semicolon, parenthesis or
# sentence end (a period before a space that does not close an abbreviation of these elements), is
# nothing, a pin ('at 3', 'at 3 n.4'), a PageID, or another element's word; and, after an exhibit,
# the paper it is attached to ('Ex. B to Decl. of Reed'). Anything else ('21.2', '21 and [22]',
# 'A through C', 'Thirteen') leaves the element stated and unread.
_BOUND = re.compile(r"[,;()]|(?<!\bno)(?<!\bnos)(?<!\bdoc)(?<!\bex)(?<!\bexh)(?<!\bexs)(?<!\bdkt)(?<!\bexhs)(?<!\batt)(?<!\battach)(?<!\bn)(?<!\bnn)(?<!\bd\.e)(?<!\bd\. e)\.(?=\s|$)", re.I)
_QUICK_TAIL = re.compile(r"\s*(?:$|[,;()]|\.(?=\s|$)|(?:exhibits?|exhs?|exs?|ecf|dkts?|docs?|dockets?|documents?|d\.\s?e)(?![\w'’\-]))", re.I)
_EX_TO = re.compile(r"\s+(?:to|attached\s+to)\s", re.I)
_TAIL_OK = re.compile(r"\s*(?:at\s+\*?\d+(?:\s*[-–]\s*\d+)?(?:\s*nn?\.?\s*\d+)?\s*|page\s?id\S*\s*)?\.?\s*", re.I)


def _read_list(s, i, first, more):
    """(end, items) for a designation list read at i (first, then more joined), or None."""
    m = first.match(s, i)
    if not m:
        return None
    items, end = [m.group(0)], m.end()
    while True:
        m = more.match(s, end)
        if not m:
            return end, items
        items.append(m.group(1))
        end = m.end()


def _read_entry(s, w):
    """(end, items) for the docket entries read from detector match w, or None."""
    i = w.start() + 1 if w.group(0) == "#" else w.end()
    if w.group(0) != "#":
        j = _WS.match(s, i).end()
        m = _E_SUB.match(s, j)
        i = m.end() if m else i
        j = _WS.match(s, i).end()
        m = _E_NO.match(s, j)
        i = m.end() if m else i
        j = _WS.match(s, i).end()
        m = _E_HASH.match(s, j)
        i = m.end() if m else i
    else:
        j = _WS.match(s, i).end()
        i = j + 1 if s.startswith(":", j) else i
    return _read_list(s, _WS.match(s, i).end(), _E_FIRST, _E_MORE)


def _read_exhibit(s, w):
    """(end, items) for the exhibits read from detector match w, or None."""
    i = w.end()
    j = _WS.match(s, i).end()
    m = _E_NO.match(s, j)
    i = m.end() if m else i
    return _read_list(s, _WS.match(s, i).end(), _X_FIRST, _X_MORE)


def _complete(s, end, exhibit):
    """Whether a reading that ends at `end` accounts for everything up to the next comma,
    semicolon, parenthesis or sentence end (_BOUND): what is left is nothing, a pin, a PageID or
    another element; after an exhibit also the paper it is attached to ('to Decl. of Reed').
    Returns (complete, where the words checked end). A parenthesis right after the reading, with
    no space ('21(2)'), is part of the element, not the end of it."""
    if s.startswith("(", end):
        b = _BOUND.search(s, end + 1)
        return False, b.start() if b else len(s)
    if _QUICK_TAIL.match(s, end) or (exhibit and _EX_TO.match(s, end)):
        return True, end
    b = _BOUND.search(s, end)
    stop = b.start() if b else len(s)
    return bool(_TAIL_OK.fullmatch(s, end, stop)), stop


def _unread_words(span, exhibit):
    """An element stated and not read, as the words it was written in: the element's word made one
    ('ex' for every exhibit word, 'dkt' for every entry word), 'No.' dropped, and a pin or the paper
    it is attached to ('at 3', 'to Decl. of Reed') cut off. '?' marks it, so that it equals only the
    same words on the other side ('Exhibit Thirteen' and 'Ex. Thirteen'), never a read element."""
    words = re.findall(r"[a-z0-9]+", span.lower())
    out = ["ex" if exhibit else "dkt"]
    if not span.lstrip().startswith("#"):
        # the element's own word, made one ('d.e.' is two of these words)
        words = words[2:] if words[:2] == ["d", "e"] and not exhibit else words[1:]
    for k, w in enumerate(words):
        if w in ("to", "attached") or (w == "at" and k + 1 < len(words) and words[k + 1].isdigit()):
            break
        if w not in ("no", "nos", "number", "numbers"):
            out.append(w)
    return "?" + " ".join(out)


def _element_tokens(s, detect, exhibit):
    """The spans of s where an element (a docket entry, or an exhibit) is stated: [(start, end,
    items, words)]. items are the element's designations as written when its reading is complete;
    None when the detector saw the element and the reader could not read all of it, and then words
    are its normalised words (_unread_words) and the span runs to the next comma, semicolon,
    parenthesis or sentence end. One pass, linear: a detector match inside a span already taken is
    not read again ("Dkt. #45" is one entry; 'Document says Document says ...' is one unread span)."""
    out, upto = [], 0
    for w in detect.finditer(s):
        if w.start() < upto:
            continue
        word = w.group(0).lower()
        if word.startswith("docket") and not _E_SUB.match(s, _WS.match(s, w.end()).end()) and _DOCKET_SHAPE.match(s, w.end()):
            # the case's docket number ('Docket No. 22-345'), not an entry
            upto = w.end()
            continue
        # an attachment's word ('attach. 2', 'Att. 2') is detected and never read alone: the number
        # after it is an attachment of the entry before it, which the reader does not pair with it
        got = None if word.startswith("att") else (_read_exhibit if exhibit else _read_entry)(s, w)
        if got:
            done, stop = _complete(s, got[0], exhibit)
            if done:
                out.append((w.start(), got[0], got[1], None))
                upto = got[0]
                continue
        else:
            b = _BOUND.search(s, w.end())
            stop = b.start() if b else len(s)
        end = max(w.start() + len(s[w.start():stop].rstrip(" .")), w.end())
        out.append((w.start(), end, None, _unread_words(s[w.start():end], exhibit)))
        upto = max(end, stop)
    return out


def entry_tokens(s):
    """The docket entries s states (_element_tokens with ENTRY_DETECT)."""
    return _element_tokens(s, ENTRY_DETECT, False)


def exhibit_tokens(s):
    """The exhibits s states (_element_tokens with EXHIBIT_DETECT)."""
    return _element_tokens(s, EXHIBIT_DETECT, True)


def blank_elements(s, entries=True, exhibits=True):
    """s with each docket entry and exhibit it states blanked to spaces of its length."""
    out = list(s)
    for a, b, _, _ in (entry_tokens(s) if entries else []) + (exhibit_tokens(s) if exhibits else []):
        out[a:b] = " " * (b - a)
    return "".join(out)
PIN = re.compile(r"\bat\s+\*?\d|¶|(?<!No\.)(?<!Nos\.)\s\d+[a-z]?\s*$")
FILED_PIN = re.compile(r"\bat\s+\*?\d|¶|" + DOCKET_ENTRY + r"|(?<!No\.)(?<!Nos\.)(?<!§)(?<!Exhibit)(?<!Ex\.)\s\d+(?::\d+)?[a-z]?\s*$")


MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*$"
# The caption at the end of the words before a full cite: "Fern v. Pines, ", "In re Lark, ", with a
# party's corporate suffix after a comma.
_GOES_ON = r",\s*(?:Inc|Co|Corp|Ltd|LLC|L\.\s?L\.\s?C|L\.\s?P|LLP|N\.\s?A|P\.\s?C|S\.\s?A|Jr|Sr|Branch|Local|Lodge|AFL-CIO)\b"
CAPTION_END = re.compile(r"((?:In\s+re|Ex\s+parte|Matter\s+of)\s+(?:[^,]|" + _GOES_ON + r")+?|[A-Z](?:[^,]|" + _GOES_ON + r")*?\sv\.?\s(?:[^,]|" + _GOES_ON + r")+?)"
                         r"\.?\s*,?\s*$")
# Capitalised words before a short form that are not its name: signals and sentence openers.
SHORT_SKIP = {"see", "also", "cf", "but", "accord", "compare", "contra", "generally", "with", "at", "id", "e", "g", "the", "a", "an",
              "as", "in", "on", "this", "that", "when", "where", "while", "after", "before", "because", "if", "although", "unlike",
              "like", "under", "following", "and", "or", "here", "there", "thus", "so"}


def _fold(citation, dates=None):
    """The citation with a parenthetical inside a paper's title (before its first comma, with no
    case name or cite before it) opened into the title's words: "Declaration of Vale (Exhibit A),
    Fern v. Pines, 411 F.3d 40 (D. Mass. May 4, 2004)" reads "Declaration of Vale Exhibit A, Fern
    v. Pines, 411 F.3d 40 (D. Mass. May 4, 2004)". The exhibit is part of what the paper is, and
    the first parenthetical left is the court and date (second review of the merge: the title's
    parenthetical had been dropped from the title and read as the date)."""
    s = re.sub(r"[*_]", "", citation)
    while True:
        m = re.match(r"([^(),]*?)\s*\(([^()]*)\)(?=\s*,)", s)
        if not m or re.search(r"\sv\.?\s|\bIn\s+re\b|\bEx\s+parte\b|\bMatter\s+of\b|\d", m.group(1)) or not FILED_WORD.search(m.group(1)):
            break
        # a date there ("Memorandum Opinion (Jan. 5, 2001), 25 Op. O.L.C. 1") is not part of the
        # title and is set aside (into `dates`, which filed_ident counts as part of the paper's
        # date); other words ("Exhibit A") are the title's
        inner = m.group(2)
        dated = re.search(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s|\b(?:1[6-9]|20)\d\d\b", inner)
        if dated and dates is not None:
            dates.append(inner)
        s = m.group(1) + ("" if dated else " " + inner.replace(",", " ")) + s[m.end():]
    return s


# A date written out in a paper's title ("Letter dated May 19, 2023"): one word, d20230519, so
# that its day is not taken for a pin nor its comma for the end of the title (third review of the
# merge: the May 19 letter had taken the May 3 letter kept for the same case).
WRITTEN_DATE = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),?\s+((?:1[6-9]|20)\d\d)\b")
MONTHS3 = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def _filed_head(citation):
    """The text before a citation's first parenthesis, once a paper's title parenthetical is opened
    (_fold), with each date written there made one word (WRITTEN_DATE)."""
    return WRITTEN_DATE.sub(lambda m: " d%s%02d%02d " % (m.group(3), MONTHS3.index(m.group(1).lower()) + 1, int(m.group(2))),
                            _fold(citation).split("(", 1)[0])


# A paper's title that names the case it was filed in after "in", inside one comma part: "Brief of
# Appellee in Fern v. Pines", "Reply Brief in In re Lark" (third review of the merge: the brief had
# been read as the case and checked against the opinion). _IN_TITLE is the title, _IN_CASE the
# caption, each read whole by in_caption (fifth review: one pattern for both had split a title
# holding "in" at its first "in").
# (fourth review) The title may open with a party's possessive or a brief's kind ("Appellee's Brief
# in Fern v. Pines", "Opening Brief of Appellant in ...", "Appellant's Reply Brief in ..."), and the
# caption may run on past a party's corporate suffix ("in Fern, Inc. v. Pines").
_PARTY = r"(?:Appellee|Appellant|Petitioner|Respondent|Plaintiff|Defendant|Government|Intervenor|Movant|Debtor|Relator|Claimant|Cross-Appellant|Cross-Appellee|Amicus|Amici|State|United\s+States)"
_FILED_LEAD = (r"(?:(?:" + _PARTY + r"(?:['’]s|s['’]|['’]|s)?|Opening|Reply|Answering|Principal|Response|Responsive|Supplemental|Joint|Corrected"
               r"|Amended|Final|Initial|Merits|Combined|Consolidated|Second|Third)\s+){1,3}")
# (sixth review) A paper named by any party's possessive, before a party's paper word in either case
# ("Alder’s Reply Br.", "Petitioner’s brief", "Harbor Co.’s brief", "Alder and Moss’s Joint Mot."),
# is a filed paper too: the list of party designations above had let a named party's brief, or one
# written in lower case, be read as the case and checked against the opinion. The words are those a
# party files ('opinion' and 'order' are the court's: "Judge Moss's opinion in ..." is the case).
_PARTY_PAPER = (r"(?:[Bb]rief|[Bb]r\.|[Pp]etition|[Pp]et\.|[Rr]eply|[Mm]otion|[Mm]ot\.|[Mm]emorandum|[Mm]em\.|[Mm]emo\.|[Ll]etter|[Cc]omplaint|[Cc]ompl\."
                r"|[Dd]eclaration|[Dd]ecl\.|[Aa]ffidavit|[Aa]ff\.|[Aa]nswer|[Rr]esponse|[Rr]esp\.|[Oo]pposition|[Oo]pp['’]n|[Nn]otice|[Ss]tipulation"
                r"|[Aa]ppendix|[Aa]pplication|[Aa]ppl\.|[Ss]ubmission|[Ff]iling)(?![\w'’])")
# (seventh review) The party's name is any name: its last word may hold an apostrophe or a hyphen
# ("O’Brien’s", "D’Angelo’s", "Smith-Jones’s"), its words may be initials, lower-case particles ("de
# la Cruz’s"), joined by "and", "&", "d/b/a", "f/k/a" or "a/k/a", or run on past a corporate suffix
# after a comma ("Harbor, Inc.’s"). Before, the last word could hold no apostrophe, so "O’Brien’s
# brief in Alder v. Pine" was read as the case and checked against the opinion.
_POSS_WORD = r"(?:[A-Z][\w.&'’\-/]*|(?:de|van|von|der|den|la|le|du|da|di|del|y|bin|ibn|al|el)(?=\s+(?:[A-Z]|[a-z]{1,3}\s+[A-Z])))"
_POSSESSOR = (r"(?:" + _POSS_WORD + r"(?:,(?=\s*(?:Inc|LLC|L\.\s?L\.\s?C|Ltd|Co|Corp|L\.\s?P|LLP|N\.\s?A|P\.\s?C|S\.\s?A)\b))?\s+"
              r"(?:(?:and|&|d/b/a|f/k/a|a/k/a|n/k/a)\s+)?){0,5}[A-Z][\w.&'’\-]*?(?:['’]s|s['’]|['’])")
NAMED_PAPER = re.compile(r"\s*" + _POSSESSOR + r"\s+(?:[A-Za-z][\w.'’\-]*\s+){0,3}?" + _PARTY_PAPER)
_IN_TITLE = re.compile(r"\s*(?:" + _FILED_LEAD + r")?(?:" + FILED_WORD.pattern + r")[^,]*")
_IN_NAMED = re.compile(NAMED_PAPER.pattern + r"[^,]*")
_IN_CASE = re.compile(r"(?:In\s+re|Ex\s+parte|Matter\s+of)\b(?:[^,]|" + _GOES_ON + r")*|[A-Z](?:[^,]|" + _GOES_ON + r")*?\sv\.?\s(?:[^,]|" + _GOES_ON + r")*")
# A case's docket number: one with a hyphen or colon ("No. 22-8", "No. 1:20-cv-123") or a court's
# letters ("No. 23 Civ. 1234"); not a paper's own number ("Pretrial Order No. 5") nor a docket
# entry ("ECF No. 45", which DOCKET_TOKEN reads first).
DOCKET_NO = re.compile(r"\bNos?\.\s*(\d+(?:[-–:][\w\-–:]+|\s+(?:Civ|Cv|CV|Cr|Crim|MC|Misc)\.?\s*\d+))")


def _filed_parts(citation):
    """The title part of a citation's head and the parts after it. The title runs past a comma when
    the next part goes on with a party's name ("..., Inc. v. Rho"); went_on says that it did. A first
    part that gives a pin ends there: "Brief for Respondent at 12, Branch v. Rho" is a paper filed
    in Branch v. Rho."""
    segs = re.split(r",(?!\d{3}(?!\d))", _filed_head(citation))
    first, i = segs[0], 1
    while i < len(segs) and NAME_GOES_ON.match(segs[i]) and not (PIN.search(segs[0]) or FILED_PIN.search(segs[0])):
        first += "," + segs[i]
        i += 1
    return first, segs[i:], i > 1


def is_filed(citation):
    if re.match(r"\W*(?:see\W+(?:also\W+)?)?id\b", _filed_head(citation), re.I):
        return False
    # a signal before the title is not part of it (unsign), in a note or in the run's own list
    citation = unsign(citation)
    head = _filed_head(citation)
    if re.search(r"\bsupra\b", head, re.I):
        return False
    first, rest, went_on = _filed_parts(citation)
    # (fourth review) also when the caption runs on past a corporate suffix ("in Fern, Inc. v. Pines");
    # (fifth review) and when the party is abbreviated ("Pet'r's Br. in Fern v. Pines": in_caption)
    if in_caption(first):
        return True
    if went_on and re.search(r"\sv\.?\s", first):
        # A title that opens with a paper's word, before a party name that a union's branch or local
        # begins ("Brief for Respondent, Local 28 v. Rho", "Memorandum of Law, Branch v. Rho"), is
        # a paper: it is not checked against the case's opinion (second review of the merge). A
        # corporate suffix ("Motion Picture Ass'n of Am., Inc. v. Rho") still runs the name on.
        # (A title is a paper's word alone, or followed by "for", "of", "in", "to", "on", "by" or
        # another paper's word: "Letter Carriers, Branch 496 v. Austin" stays the case.)
        segs = re.split(r",(?!\d{3}(?!\d))", head)
        title = re.match(r"\s*(?:" + FILED_WORD.pattern + r")(?:\s*$|\s+(?:for|of|in|to|on|by)\b|\s+(?:" + FILED_WORD.pattern + "))", segs[0])
        return bool(title and re.match(r"\s*(?:Branch|Local|Lodge)\b", segs[1] if len(segs) > 1 else ""))
    bare = re.sub(r"\bat\s+\*?\d.*$|¶.*$|\s\d+(?::\d+)?[a-z]?\s*$", "", first).strip()
    case_after = any(CASE_START.match(seg) for seg in rest if seg.strip())
    # (one that ends "in opposition" or "in support" is a title: "The United States' Memorandum in
    # opposition at 5"). A sentence that holds a paper's word before a case ("The Government's
    # Memorandum of law at 5, Alpha v. Beta") cannot be told from a paper's title, so it is read as
    # a paper and the case's copy is not used (second review of the merge).
    if PROSE_OPEN.match(bare) and re.search(r"(?<![\w.'’])[a-z][\w'’]*$", bare) and not re.search(r"\bin\s+(?:opposition|support)$", bare) \
            and not (case_after and FILED_WORD.search(bare)):
        return False
    if case_after and FILED_PIN.search(first) and not CASE_START.match(first):
        return True
    # A paper known only by its number ("Pretrial Order No. 5") is one, unless the citation goes on
    # to publish it ("Exec. Order No. 13,769, 82 Fed. Reg. 8977").
    numbered = re.search(r"\bNos?\.\s*\d[\d,\-]*\s*$", first) and not JOURNAL.search(",".join(rest))
    if not (FILED_WORD.search(first) or NAMED_PAPER.match(first)):
        return False
    if PIN.search(first) or numbered:
        return True
    # A paper's word before a case name is a paper even when the cite looks like a periodical's:
    # "Respondent's Brief, State v. Pi, 100 N.J. 5" cannot be told from an article by an author
    # named Brief ("Avery Brief, Alpha v. Beta Revisited, 12 Example L. Rev. 100"), so both are read
    # as papers and neither is checked against the case (second review of the merge; before, the
    # word after another name made an article).
    return case_after


# The abbreviations of the document words and party designations in a filed paper's title (Bluebook
# table BT1, and a few of common practice: "Suppl.", "Memo.", "Opp.", the Tenth Circuit's "Aplt."
# and "Aplee."), read as the words they stand for, so that "Br. for Resp't" and "Brief for
# Respondent" are one title. An abbreviation that stands for two words a title can hold is read
# only where its neighbours settle which: "Br. for Pet." is a brief for the petitioner and "Pet.
# for" a petition; "Br. for Resp." a brief for the respondent and "Resp. to" or "Resp. in" a
# response; "in Supp. of" support; "Summ. J." summary judgment; "J.A." the joint appendix; "Pet.
# App." the petition appendix; "Mem. Op." a memorandum opinion; "Am. Compl." an amended complaint;
# "Cert." certiorari only in a petition's name ("Pet. for Cert.", "Pet. for Writ of Cert.", "Cert. Pet."),
# not in "Cert. of Service" or "Mot. for Class Cert.". Elsewhere it is left as written and so
# matches only itself: "Supp." (supplemental or support), "Op." (opinion or opening), "App."
# (appendix, appeal or appellant), "J." (judgment, judge or justice), "Am." (amended, American or
# amicus), "Rep." (report or representative), "Cert." (certiorari, certificate or certification).
# "for Pet." and "for Resp." after any other word ("Mot. for Extension of Time for Resp.") may be
# the petition or response as well as the party, and are left as written. An abbreviation lost is a
# check lost; one read wrongly could make two papers one. Every pattern but "&" begins on a word
# boundary and ends on its own period, an apostrophe form's last letter or a word boundary, so no
# abbreviation is read inside a longer word.
_PET_FOR = r"(?:Pet\.|Petition)\s+for\s+(?:an?\s+)?(?:Writ\s+of\s+)?"
FILED_ABBREV = [(re.compile(p, re.I), w) for p, w in (
    (r"\bSumm\.\s?J\.", "summary judgment"), (r"\bJ\.\s?A\.", "joint appendix"), (r"\bPet\.\s+App\.", "petition appendix"),
    (r"\bMem\.\s+Op\.", "memorandum opinion"), (r"\bAtt['’]y\s+Gen\.", "attorney general"),
    (r"\b(" + _PET_FOR + r")Cert\.", r"\1certiorari"),
    (r"\b(?:Cert\.|Certiorari)\s+(?:Pet\.|Petition\b)", "certiorari petition"), (r"\bAm\.(?=\s+(?:Compl\.|Complaint\b))", "amended"),
    (r"\b((?:Br\.|Brief)\s+for\s+(?:the\s+)?)Pet\.(?!\s+for\b)", r"\1petitioner"), (r"\bPet\.(?=\s+for\b)", "petition"),
    (r"\b((?:Br\.|Brief)\s+for\s+(?:the\s+)?)Resp\.", r"\1respondent"), (r"\bResp\.(?=\s+(?:to|in)\b)", "response"),
    (r"\bin\s+Supp\.(?=\s+of\b)", "in support"),
    (r"\bPet['’]r(s?)\b", r"petitioner\1"), (r"\bResp['’]t(s?)\b", r"respondent\1"), (r"\bPl(s?)\.", r"plaintiff\1"),
    (r"\bDef(s?)\.", r"defendant\1"), (r"\bAplt\.", "appellant"), (r"\bAplee\.", "appellee"), (r"\bGov['’]t\b", "government"),
    (r"\bAtt['’]y\b", "attorney"), (r"\bU\.\s?S\.", "united states"), (r"\bBr\.", "brief"), (r"\bMot\.", "motion"), (r"\bMemo?\.", "memorandum"),
    (r"\bDecl\.", "declaration"), (r"\bAff\.", "affidavit"), (r"\bCompl\.", "complaint"), (r"\bOpp(?:['’]n\b|\.)", "opposition"),
    (r"\bTr\.", "transcript"), (r"\bHr['’]g\b", "hearing"), (r"\bReh['’]g\b", "rehearing"), (r"\bArg\.", "argument"),
    (r"\bAppl\.", "application"), (r"\bSuppl\.", "supplemental"), (r"\bSumm\.", "summary"),
    (r"\bPrelim\.", "preliminary"), (r"\bInj\.", "injunction"), (r"\bEx\.", "exhibit"), (r"\bDep\.", "deposition"),
    (r"\bInterrog\.", "interrogatory"), (r"\bReq\.", "request"), (r"\bStip\.", "stipulation"), (r"&", " and "))]
# A petition for certiorari by any of its names, once read as words: "Petition for Certiorari",
# "Petition for Writ of Certiorari" and "Petition for a Writ of Certiorari" are one paper (a
# petition's "a" is dropped here only; elsewhere "a" and "an" are words of the title). (fifth
# review) "Cert. Pet." and "Certiorari Petition" are that name too: the table reads them as it.
CERT_PETITION = re.compile(r"\b(?:petition for (?:an? )?(?:writ of )?certiorari|certiorari petition)\b")

# (fifth review) What recognition reads: the abbreviations of a paper's words and its party's, read
# as their words with capitals, before a title that names its case after "in" is looked for
# ("Pet'r's Br. in Fern v. Pines" is "Petitioner's Brief in Fern v. Pines"; it had been read as the
# case, and checked against the opinion). Only the title is so read; the caption stays as written.
_SMALL = {"for", "of", "to", "in", "on", "a", "an", "the", "and", "or", "by", "with"}


def _expanded(s):
    """s with each FILED_ABBREV abbreviation read as its words, capitalised."""
    cap = lambda t: re.sub(r"\b[a-z][a-z'’]*", lambda w: w.group(0) if w.group(0) in _SMALL else w.group(0)[0].upper() + w.group(0)[1:], t)
    for p, w in FILED_ABBREV:
        s = p.sub(lambda m, w=w: cap(m.expand(w)), s)
    return s


def in_caption(first):
    """(title, caption) when a title part names the case it was filed in after "in" (_IN_TITLE, _IN_CASE),
    the title as written or with its own words' abbreviations read (_expanded: "Def.'s Br. in Fern
    v. Pines", "Pl.'s Mot. in ..."), the caption as written; else None. (fifth review) Of several
    "in"s the last that leaves a caption is the one: a title holds "in" far more often than a
    caption does ("Brief in Opposition in Fern v. Pines" is the brief in opposition, filed in Fern
    v. Pines; IN_CAPTION alone had made the title "Brief" and the caption "Opposition in Fern v.
    Pines"). Only the last eight "in"s are tried."""
    for sep in list(re.finditer(r"\s+in\s+", first))[::-1][:8]:
        head, tail = first[: sep.start()], first[sep.end():]
        if not _IN_CASE.fullmatch(tail):
            continue
        if _IN_TITLE.fullmatch(head):
            return head.strip(), tail
        if _IN_TITLE.fullmatch(_expanded(head)):
            return _expanded(head).strip(), tail
        # (sixth review) a paper named by any party's possessive, in either case (NAMED_PAPER)
        if _IN_NAMED.fullmatch(head):
            return head.strip(), tail
    return None


def _filed_title(first):
    """A filed document's title without its pin, digits kept: "exhibit 5 to declaration of rho",
    "dkt 45", "brief for respondent". A number after "No.", "Exhibit" or a docket-entry word ("Dkt.
    45", "ECF 45", "D.E. 45", "Doc. 45") names the paper, with a pin or without one. An abbreviation
    is read as its words (FILED_ABBREV), "the" is dropped, and a certiorari petition has one name
    (CERT_PETITION): "Br. for the Resp't" is "brief for respondent". (sixth review) A docket entry
    or an exhibit stated in the title is not one of its words: each is compared on its own
    (docket_entries, filed_exhibits), so "Motion to Dismiss (ECF No. 45)" and "Motion to Dismiss,
    ..., ECF No. 45" are one title, and "Ex. A to Decl. of Reed" is the declaration's title with its
    exhibit; a title that is nothing but an entry ("Dkt. 45, Alder v. Birch") is that entry."""
    bare = blank_elements(first)
    bare = re.sub(r"^\s*(?:to|of)\s+", "", bare) if bare.strip() != first.strip() else bare
    if re.search(r"[A-Za-z]", re.sub(r"\bat\s+\*?\d.*$|¶.*$", "", bare)):
        first = bare
    else:
        first = "".join(" dkt%s " % " dkt".join(docket_norm(i) for i in items) if items else " dkt " for _, _, items, _ in entry_tokens(first)) or first
    t = re.sub(r"\bat\s+\*?\d.*$|¶.*$|(?<!No\.)(?<!Nos\.)(?<!Exhibit)(?<!Ex\.)\s\d+(?::\d+)?[a-z]?\s*$", "", first)
    for pattern, words in FILED_ABBREV:
        t = pattern.sub(words, t)
    t = " ".join(w for w in re.findall(r"[a-z0-9]+", t.lower()) if w != "the")
    return CERT_PETITION.sub("petition for writ of certiorari", t)


def _caption(rest):
    """The case name a paper was filed in, as words: the text after the title up to the case's cite,
    docket number or date ("gamma v delta"); '' when there is none."""
    s = re.sub(r"[*_]", "", ",".join(rest))
    s = re.split(r"\bNos?\.\s*\d|\(|" + CITE.pattern + r"|\b\d{1,4}\s+(?:[A-Z][\w.&'’]*\s+){1,7}\d", s, maxsplit=1)[0]
    return " ".join(re.findall(r"[a-z0-9]+", s.lower())) if re.search(r"\sv\.?\s|\bIn\s+re\b|\bEx\s+parte\b|\bMatter\s+of\b", s) else ""


def filed_ident(citation):
    """What identifies a filed document, the same for the run's citation and a memo's note: the
    words of its title without the pin ("brief for respondent", "exhibit 5 to ...", a docket entry
    as "dkt45"), the case cites before the first parenthesis (or, with none, the rest of that text:
    the case name and docket number), the first parenthetical after the title (a court and date,
    or a docket number), and the case name (second review of the merge: 'Brief for Respondent, Rho
    v. Sigma, 603 U.S. 593' had taken the brief kept for Gamma v. Delta, 603 U.S. 593); and (third
    review) the docket numbers it gives anywhere (DOCKET_NO). A title naming its case after "in"
    ('Brief of Appellee in Fern v. Pines') is read as the title and that case. A signal before the
    title is not part of it ('*See* Br. for Resp't' is 'Brief for Respondent')."""
    citation = unsign(citation)
    dates = []
    folded = _fold(citation, dates)
    # (fifth review) a docket entry stated anywhere, in the title, after the caption or after the
    # court's parenthetical, is part of what the paper is (docket_entries): it is compared on its
    # own, and is never read as the court's date or the case's words
    entries = docket_entries(citation)
    # (sixth review) and so is an exhibit's designation (filed_exhibits), wherever it is stated
    exhibits = filed_exhibits(citation)
    paren = re.search(r"\(([^)]*)\)", re.sub(r"\(\s*[,;]?\s*\)", " ", blank_elements(folded)))
    # a month by its first three letters, so "June" and "Jun." agree. The paper's own date (in its
    # title's parenthetical: "Letter (Jan. 5, 2001), Alpha v. Beta, ...") and the court's (the first
    # parenthetical after the title) are kept apart and compared each with its own (fourth review:
    # pooled, a January 4 letter with a March 5 court date had matched the March 5 letter with a
    # January 4 court date).
    as_words = lambda t: " ".join(w[:3] if re.match(MONTH, w) else w for w in re.findall(r"[a-z0-9]+", t.lower()))
    when = (as_words(" ".join(dates)), as_words(paren.group(1) if paren else ""))
    head = _filed_head(citation)
    first, rest, _ = _filed_parts(citation)
    rest = [blank_elements(seg) for seg in rest]
    refs = {"%s %s %s" % triple_of(m) for m in JOURNAL.finditer(head)} | {key_of(*m.groups()) for m in CITE.finditer(head)}
    caption = _caption(rest)
    # "Brief of Appellee in Fern v. Pines": the title is the words before "in", the caption after;
    # also "Pet'r's Br. in Fern v. Pines" (in_caption reads the title's abbreviations)
    within = in_caption(first)
    if within:
        first = within[0]
        caption = caption or _caption([" " + within[1]])
        rest = [" " + within[1]] + rest
    if not refs:
        # (a docket number there read as docket_norm reads it: '1:22-CV-00008' is '1:22-cv-8')
        rest_text = DOCKET_NO.sub(lambda m: "No. " + docket_norm(m.group(1)), re.sub(r"\bat\s+\*?\d[\d,\s–-]*", " ", ",".join(rest)))
        refs = {" ".join(re.findall(r"[a-z0-9]+", rest_text.lower()))}
    # the docket numbers the citation gives anywhere (third review of the merge: two orders in
    # dockets 23-9 and 22-1 that both give the reporter cite are two papers)
    dockets = frozenset(docket_norm(d) for d in DOCKET_NO.findall(blank_elements(_fold(citation), exhibits=False)))
    return _filed_title(first), frozenset(refs), when, caption, dockets, entries, exhibits


def docket_entries(citation):
    """The docket-entry numbers a filed paper's citation states for itself, in any spelling and
    anywhere ("ECF No. 45", "Dkt. #45", "ECF Nos. 45 and 46", "Doc. 45", "D.E. 45", "Docket No. 45",
    before or after the court's parenthetical: entry_tokens), outside a "(quoting ...)" or "(citing
    ...)" parenthetical (another paper's), each as its digits without leading zeros, an
    attachment's after a hyphen or a dash ("45-2", "45–2"). (sixth review) An entry stated and not
    read whole (seventh review: 'Dkt. No. 21.2', 'ECF Nos. 21 and [22]', in any case) is its
    normalised words marked '?' ('?dkt 21 2'), which equal only the same words in a copy (filed_keys)."""
    out = set()
    for _, _, items, words in entry_tokens(drop_quoting(citation)):
        if items is None:
            out.add(words)
        else:
            out.update(docket_norm(i) for i in items)
    return frozenset(out)


def filed_exhibits(citation):
    """The exhibits a filed paper's citation states for itself, anywhere outside a "(quoting ...)"
    or "(citing ...)" parenthetical ("Ex. A", "Exhibit 5", "(Ex. B)", "Exs. A and B", "Ex. B to
    Decl. of Reed": exhibit_tokens), each in lower case without its dashes or periods ("a-1" is
    "a1"); an exhibit stated and not read whole ('Ex. Two', 'Exhibit Thirteen', 'Exhibits A through
    C') is its normalised words marked '?' ('?ex thirteen')."""
    out = set()
    for _, _, items, words in exhibit_tokens(drop_quoting(citation)):
        if items is None:
            out.add(words)
        else:
            out.update(re.sub(r"[-–—.\s]", "", i).lower() for i in items)
    return frozenset(out)


def docket_norm(d):
    """A docket number as compared, its structure kept (fourth review: stripped to digits, 'No.
    22-345' and 'No. 2:23-45' were both 22345): its numbers without leading zeros, its letters in
    lower case, and its hyphens and colons in place; an en dash is a hyphen, and spaces and periods
    do not count ('23 Civ. 1234' is '23 Civ 1234'; '1:22-CV-00008' is '1:22-cv-8'). (fifth review)
    The zeros are stripped as text, so a number of any length is read (int() refused one of more
    than 4,300 digits on Python 3.11 and later, and the memo's parse stopped)."""
    toks = re.findall(r"\d+|[a-z]+|[-:]", d.lower().replace("–", "-").replace("—", "-"))
    return "".join((t.lstrip("0") or "0") if t.isdigit() else t for t in toks)


def _same_when(a, b):
    """Two papers' dates agree when, for the paper's own date and for the court's parenthetical
    each, either is missing or one's words hold the other's: a note that gives only "(2024)" agrees
    with a copy's "(U.S. filed Mar. 3, 2024)"; "(S.D.N.Y. Jun. 1, 2024)" and "(S.D.N.Y. Mar. 1,
    2024)" do not, nor do "(No. 18-500)" and "(No. 23-939)"."""
    def one(x, y):
        x, y = set(x.split()), set(y.split())
        return not x or not y or x <= y or y <= x
    return all(one(x, y) for x, y in zip(a, b))


def filed_keys(citation):
    """The run's copies of the filed document a note part cites: those with the same title words
    and case cites, the same case name and docket numbers (each when both give one), and a first
    parenthetical that agrees
    (_same_when), even when there is only one such copy; when that is more than one, the one with
    the same first parenthetical; none when it is still more than one. (fifth review) A docket entry
    the note states must be the copy's: the same entries when both state them, and none taken when
    the note states one and the copy states none (the copy cannot be shown to be that entry). A
    copy that states an entry the note does not is taken, as a copy with a fuller date is.
    (seventh review) An entry or an exhibit stated and not read ('?...') equals only the same words
    on the other side. Exhibits must be the same on both sides: a copy kept as an exhibit is not the
    declaration it is attached to, nor is the declaration its exhibit (one side silent is no match
    when the other names a different object). A copy whose entry is an attachment ('45-1') or is
    unread is likewise taken only by a note that states it."""
    words, refs, when, caption, dockets, entries, exhibits = filed_ident(citation)
    own_entry = lambda v: not any(e.startswith("?") or "-" in e for e in v[5])
    hits = [k for k, v in DOC_FILED.items() if v[:2] == (words, refs) and _same_when(when, v[2])
            and (not caption or not v[3] or caption == v[3]) and (not dockets or not v[4] or dockets == v[4])
            and (entries == v[5] or (not entries and own_entry(v))) and exhibits == v[6]]
    if len(hits) > 1:
        hits = [k for k in hits if DOC_FILED[k][2] == when]
    return hits if len(hits) == 1 else []


# A subsequent-history phrase: what follows it is another decision's citation. Abbreviated, or
# (third review of the merge) spelled out after a comma or semicolon, as a run's citation may give
# it: "300 F. Supp. 3d 10, affirmed, 920 F.3d 5". A spelled-out word with no comma before it is a
# title's word ("Reversed Polarity"), not history.
# One table (fourth review): (the abbreviated or one-word form, which begins history wherever it
# stands; the spelled-out form, which begins it only after a comma or semicolon). Either may be "".
# A cite that follows words not in the table is still not keyed (parallel_run).
HISTORY_PHRASES = [
    (r"aff['’]?d", r"affirmed"), (r"aff['’]?g", r"affirming"), (r"rev['’]?d", r"reversed"), (r"rev['’]?g", r"reversing"),
    (r"cert\.?\s+(?:denied|granted|dismissed)", r"certiorari\s+(?:denied|granted|dismissed)"),
    (r"vacated", r"vacating"), (r"modified", r"modifying"), (r"cited\s+in", ""), (r"overruled", r"overruling"),
    (r"abrogated", r"abrogating"), (r"remanded", r"remanding"), (r"superseded", r"superseding"), (r"withdrawn", ""),
    (r"reh['’]?g(?:\s+en\s+banc)?\s+(?:denied|granted)", r"rehearing(?:\s+en\s+banc)?\s+(?:denied|granted)"),
    (r"on\s+reh['’]?g(?:\s+en\s+banc)?", r"on\s+rehearing(?:\s+en\s+banc)?"),
    (r"on\s+recons\.?|recons\.?\s+(?:denied|granted)", r"on\s+reconsideration|reconsideration\s+(?:denied|granted)"),
    ("", r"on\s+remand"), (r"appeal\s+dismissed", r"appeal\s+dismissed"), (r"dismissed", r"dismissing"),
    ("", r"(?:affirmed|reversed|vacated)\s+in\s+part"),
]
HISTORY = re.compile(r"[,;]?\s*\b(?:" + "|".join(a for a, _ in HISTORY_PHRASES if a) + r")\b"
                     r"|[,;]\s*(?:" + "|".join(f for _, f in HISTORY_PHRASES if f) + r")\b", re.I)


def triple_of(m):
    return (m.group(1), re.sub(r"[^a-z0-9]", "", m.group(2).lower()), m.group(3))


def own_cites(citation, pattern, fallback=True):
    """The matches of pattern that a citation gives for its own source: those before its first
    parenthesis. The words after the first parenthesis are another source's ("(quoting ...)",
    "(applying ...)", "denying reh'g of"). When there are none, a match that stands right after the
    first parenthetical, with only its closing parenthesis and a comma between ("Fisher v.
    University of Texas (Fisher II), 579 U.S. 365"; "Memorandum Opinion (Jan. 5, 2001), 25 Op.
    O.L.C. 1"), is taken alone; and, with fallback, a match that begins before the first
    parenthesis and runs through one ("5 U.S. (1 Cranch) 137"). A match inside a parenthetical, or
    after one with other words between, never is."""
    cut = citation.find("(")
    head = citation if cut < 0 else citation[:cut]
    found = list(pattern.finditer(head))
    if found or cut < 0:
        return found
    depth, close = 0, None
    for i in range(cut, len(citation)):
        if citation[i] == "(":
            depth += 1
        elif citation[i] == ")":
            depth -= 1
            if depth == 0:
                close = i
                break
    if close is not None:
        gap = re.match(r"\)[*_\s]*,\s*", citation[close:])
        m = gap and pattern.match(citation, close + gap.end())
        if m:
            return [m]
    if fallback:
        m = pattern.search(citation)
        if m and m.start() < cut:
            return [m]
    return []


def show_key(k):
    if k in DOC_NAMES:
        return DOC_NAMES[k]
    vol, rep, page = k.split(" ")
    return "%s %s %s" % (vol, REPORTER_NAMES.get(rep, rep), page)


def against(k, src):
    """What a row was checked against: the run copy's own citation when the run's copy was read
    (third review of the merge: a key alone had named a cite the file was not kept under), else the
    key, with where the text came from."""
    own = str(src.get("origin") or "").startswith("the run's own copy") and RUN_CITES.get(k)
    return "%s — %s" % (own or show_key(k), src["origin"])


def norm_url(u):
    """An address as compared: trailing punctuation and slash dropped, the scheme and host in lower
    case, the path and query as written (third review of the merge: '/surveys/n' had reached a copy
    kept from '/Surveys/N', and a server may tell the two apart). Only the path's own trailing slash
    goes: a slash inside or at the end of a query or fragment is part of it (fourth review:
    '?key=A' had reached a copy kept from '?key=A/')."""
    u = re.sub(r"[.,;:]+$", "", u.strip())
    m = re.match(r"((?:[A-Za-z][A-Za-z0-9+.-]*:)?//)?([^/?#]*)([^?#]*)(.*)$", u, re.S)
    return (m.group(1) or "").lower() + m.group(2).lower() + m.group(3).rstrip("/") + m.group(4)


def load_run_sources(entries):
    """Sources the run's own readers kept (the workflow result's sourceTexts, or a --manifest file):
    [{citation, url, file}]. Returns (files by key, keys by URL). A source with a reporter cite is
    keyed by its own cite: the cites before the citation's first parenthesis, one per reporter (so
    parallel cites of the case all reach the file and a second case in the same reporter does
    not), else a cite that begins before the first parenthesis and runs through it. A case named in
    another's citation ("(quoting ...)", "(applying ...)", "denying reh'g of ...") is not given
    this file. One without a reporter cite of its own (a memorandum, a report, an order, an article,
    or a filed document such as a brief, which names the case it was filed in: FILED) gets a key
    of its own and is reached through its URL in the memo's footnote, or through the volume,
    publication and page its citation gives before its first parenthesis (DOC_CITES; a triple two
    documents give reaches both). A filed document seeds no such cite: every cite in its citation is
    the case's. It is remembered by filed_ident (DOC_FILED), so that a note citing the same
    document takes this copy."""
    files, by_url = {}, {}
    # every load starts afresh, so a second manifest in one interpreter does not inherit the first's
    # document names, cites or filed papers
    DOC_FILED.clear()
    DOC_NAMES.clear()
    DOC_CITES.clear()
    DOC_TITLES.clear()
    RUN_CITES.clear()
    DOC_SEGS.clear()
    URL_SHARED.clear()
    at_url = {}
    for i, e in enumerate(entries or []):
        f = os.path.expanduser(str((e or {}).get("file") or ""))
        if not f or not os.path.isfile(f) or os.path.getsize(f) < 200:
            continue
        citation = link_free(e.get("citation"))
        keys, reporters = [], set()
        # A copy is keyed by its own first cite and its parallels, never by a later decision its
        # citation names in subsequent history ("A, 380 F.3d 50, aff'd, 503 U.S. 70": second review
        # of the merge, a note citing the affirmance alone was checked against the lower court's text).
        own = HISTORY.split(citation, maxsplit=1)[0]
        for m in ([] if is_filed(citation) else parallel_run(own, own_cites(own, CITE))):
            k = key_of(*m.groups())
            if k.split(" ")[1] not in reporters:
                reporters.add(k.split(" ")[1])
                keys.append(k)
        if not keys:
            k = "0 doc %d" % (i + 1)
            DOC_NAMES[k] = re.sub(r"\s+", " ", str(citation or e.get("url") or "source %d" % (i + 1)))[:70]
            keys = [k]
            if is_filed(citation):
                # every cite in a filed document's citation is the case's, never the document's
                DOC_FILED[k] = filed_ident(citation)
            else:
                # its title's words: what a note that cites it must name (title_fits)
                found = [m for m in own_cites(own, JOURNAL, fallback=False) if triple_of(m)[1] not in REPORTER_NAMES]
                lead = own[: found[0].start()] if found else own.split("(", 1)[0]
                DOC_TITLES[k] = title_words(lead)
                # where its whole title is (title_reading): at most two readings, never a sub-run
                # of the title (a title may hold a comma: "Harbors, Bells, and Tides")
                readings, author, _ = title_reading(lead)
                DOC_SEGS[k] = (readings, author)
                # A paper cited by its title alone, with no case and no cite ("Letter from Sen. Rho
                # to Att'y Gen. Sigma (Mar. 9, 2022)"), is read as a filed paper once a note gives
                # it a pin ("Letter ... at 2 (Mar. 9, 2022)": is_filed). It is remembered as one
                # too (filed_ident), so that such a note takes this copy by its title and date as
                # it would a brief; its address still names it for a note without a pin.
                if not found and FILED_WORD.match(unsign(citation)) and not CITE.search(own):
                    DOC_FILED[k] = filed_ident(citation)
                for m in own_cites(own, JOURNAL, fallback=False):
                    if triple_of(m)[1] in REPORTER_NAMES:
                        continue
                    have = DOC_CITES.setdefault(triple_of(m), [])
                    if k not in have:
                        have.append(k)
        for k in keys:
            if k not in files:
                files[k] = f
                RUN_CITES[k] = re.sub(r"\s+", " ", str(citation or e.get("url") or ""))[:160]
        if e.get("url"):
            have = at_url.setdefault(norm_url(str(e["url"])), [])
            # the same source listed twice (one file, or one citation) is one source
            if not any(f == hf or " ".join(citation.split()) == hc for _, hf, hc in have):
                have.append((keys[0], f, " ".join(citation.split())))
    # An address two copies were kept under names neither of them (fourth review: the first copy had
    # taken every note that gave it): a note at that address takes the one whose whole title its
    # words name (url_key), else none.
    for u, have in at_url.items():
        if len(have) == 1:
            by_url[u] = have[0][0]
        else:
            URL_SHARED[u] = [k for k, _, _ in have]
    return files, by_url


# Parallel cites stand side by side, with only commas and pins between ("502 U.S. 12, 15, 112 S.
# Ct. 300, 302"). A cite after any other words ("300 F. Supp. 3d 10, on appeal, 920 F.3d 5") is
# another decision's, whether or not HISTORY knows the words, and keys nothing (fourth review).
PARALLEL_GAP = re.compile(r"(?:\s*,\s*\d{1,5}(?:\s*[-–]\s*\d{1,5})?(?:\s*n\.\s*\d+)?)*\s*,\s*")


def parallel_run(text, found):
    """Of the cite matches `found` in `text`, the first and the parallels that follow it directly."""
    out = found[:1]
    for a, b in zip(found, found[1:]):
        if b.start() < a.end() or not PARALLEL_GAP.fullmatch(text[a.end(): b.start()]):
            break
        out.append(b)
    return out


# A line with a parenthesis in it is a citation that wrapped ("Ginsburg, J., concurring in the
# judgment)). That risk is ..."), not a heading: on the first live memo that line made an en banc
# majority's words look like a concurrence's.
# The heading a separate opinion starts under: "ROGERS, Circuit Judge, dissenting:",
# "Justice Thomas, concurring in the judgment.", "TATEL, Circuit Judge, concurring in the ...".
SEPARATE = re.compile(
    r"(?im)(?:^|(?<=\f))[ \t]*(?:(?:chief\s+)?justice\s+[A-Z][\w'’.\- ]{1,30},"
    r"|[A-Z][\w'’.\- ]{1,40},\s+(?:(?:chief|senior|circuit|district|associate)\s+)*(?:judge|justice|j\.|c\.\s?j\.),)"
    r"[^\n()]{0,120}?\b(dissenting|concurring)\b[^\n()]{0,80}$")


def opinion_section(text, quote):
    """Which opinion the quotation sits in, read off the last separate-opinion heading before it:
    None if the words cannot be placed or the text has no such heading at all; ("lead", "") if
    they come before every separate opinion; ("dissenting" | "concurring", the heading) otherwise."""
    heads = [(m.start(), m.group(1).lower(), " ".join(m.group(0).split())[:90]) for m in SEPARATE.finditer(text) if len(m.group(0)) <= 220]
    if not heads:
        return None
    words = re.findall(r"[A-Za-z0-9]+", quote)[:8]
    if len(words) < 3:
        return None
    found = set()
    for m in re.finditer(r"[^A-Za-z0-9]+".join(map(re.escape, words)), text, re.I):
        before = [h for h in heads if h[0] < m.start()]
        found.add(("lead", "") if not before else (before[-1][1], before[-1][2]))
    # The same words in two opinions (a headnote that repeats a concurrence, a dissent quoting
    # the majority): the text cannot say which the memo means, and the caller says only that.
    if len(found) > 1:
        return ("both", "; ".join(sorted(h for _, h in found if h))[:120])
    return found.pop() if found else None


_NEXT_PIN = re.compile(r",\s*(\d{1,5}(?!\d)(?:\s*[-–]\s*\d{1,5})?)")
_PARALLEL_VOLUME = re.compile(r"\d{1,4}\s+(?:" + REPORTER + r"|WL\b)(?=[\s\d,_–—-])")


def page_ranges(text):
    """Page ranges named in a footnote: the pin after a full cite and every "at N" or "at N-M"."""
    out = []
    spans = [m.group(1) for m in re.finditer(r"\bat\s+(\d{1,5}(?:\s*[-–]\s*\d{1,5})?)", text)]
    for cite in CITE.finditer(text):
        pos = cite.end()
        while pin := _NEXT_PIN.match(text, pos):
            # A parallel reporter starts its own list of pins.
            if _PARALLEL_VOLUME.match(text, pin.start(1)):
                break
            spans.append(pin[1])
            pos = pin.end()
    for s in spans:
        a, _, b = re.sub(r"\s", "", s).replace("–", "-").partition("-")
        lo = int(a)
        hi = lo
        if b:
            hi = int(a[: len(a) - len(b)] + b) if len(b) < len(a) else int(b)
        if hi >= lo:
            out.append((lo, hi))
    return out


DROPPED = object()  # the label of a footnote definition a reader never sees (a duplicate)
POINTER = re.compile(r"\b(?:supra|infra)\W+note\W+(\w+)", re.I)  # a 'supra' or 'infra' pointer to a note


def fold_label(label):
    """A footnote label as Pandoc matches it: in any case, its spaces run together."""
    return " ".join(str(label).lower().split())


def markers(s):
    """The footnote labels a run of markers names, folded (fold_label)."""
    return [fold_label(x) for x in MARKER.findall(s)]


LIST_ITEM = re.compile(r" {0,3}(?:[-*+]|\d{1,9}[.)])(?:[ \t]|$)")
_QUOTE_MARK = re.compile(r" {0,3}> ?")
_LIST_BEFORE_QUOTE = re.compile(r" {0,3}(?:[-*+]|\d{1,9}[.)]) {1,4}(?=>)")
HTML_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.S)


def rendered_refs(body):
    """(sixth review) The footnote labels the body references, folded, in the order a reader sees
    them and once for each use: Pandoc renders a note at every reference to it, so a label used
    twice is two notes, and an Id. follows the note rendered just before it (checked with pandoc
    -f gfm 3.14: 'Vale[^1] Moss[^2] Vale[^1] Id.[^i]' renders Vale, Moss, Vale, Id.). A marker no
    reader sees is none: in a fenced or indented code block, a code span, an HTML comment, or
    escaped ('\\[^2]'). A list item's indented paragraph is not code. Linear in the body's length."""
    keep_lines = lambda m: "\n" * m.group(0).count("\n") + " "
    t = CODE_FENCE.sub(keep_lines, body)
    t = HTML_COMMENT.sub(keep_lines, t)
    t = CODE_SPAN.sub(keep_lines, t)
    # (seventh review) A line's containers are taken off before its indentation is read: its block
    # quote markers ('>' and one space, tabs at four columns, as many as are nested) and a list
    # marker before a block quote ('- >'). Checked with pandoc -f gfm 3.14: '>     code[^2]' and '-
    # >     code[^2]' are code; '>\t code[^2]' (three columns) and a quoted paragraph's lazy line
    # ('> text' then '>     more[^2]') are text; a list item's first line with five spaces or more
    # after its marker ('-     code[^2]') is code; a fence inside a block quote is code. A block quote
    # deeper than the line before starts a new block, as a blank line does. Before, '>     code[^2]'
    # was read as text, and the marker displaced an Id.'s antecedent.
    out, blank, code, in_list, depth_before, fence = [], True, False, 0, 0, None
    for line in t.split("\n"):
        exp = line.expandtabs(4)
        depth, lead_list, pos = 0, False, 0
        while True:
            q = _QUOTE_MARK.match(exp, pos)
            if q:
                pos, depth = q.end(), depth + 1
                continue
            li = _LIST_BEFORE_QUOTE.match(exp, pos)
            if li:
                pos, lead_list = li.end(), True
                continue
            break
        exp = exp[pos:]
        if fence is not None:
            # inside a fence opened in a block quote: it ends at its closing fence, or where the
            # quote ends (the line is then read as any other)
            if depth >= fence[1]:
                if re.fullmatch(r" {0,3}%s+[ \t]*" % re.escape(fence[0][0]), exp) and len(exp.strip()) >= len(fence[0]):
                    fence, depth_before, blank = None, depth, True
                continue
            fence = None
        if depth:
            f = re.match(r" {0,3}(`{3,}|~{3,})", exp)
            if f:
                fence, depth_before, blank = (f.group(1), depth), depth, False
                continue
        if not exp.strip():
            blank, depth_before = True, depth
            continue
        if depth > depth_before or lead_list:
            blank = True
        # a line with fewer quote markers continues a quoted paragraph (lazily); after quoted code
        # it does not ('>     code' then '    more' is code at the top level)
        lazy = depth < depth_before and not blank and not code
        depth_before = depth if not lazy else depth_before
        indent = len(exp) - len(exp.lstrip(" "))
        # code begins four columns past the list item's content (in_list: its column), or past the
        # margin outside a list ('- item' then a blank line and six spaces is code in the item)
        base = in_list if depth == 0 and in_list and indent >= in_list else 0
        if not lazy and indent >= base + 4 and (code or blank):
            code, blank = True, False
            continue
        li = re.match(r" {0,3}(?:[-*+]|\d{1,9}[.)])( +)(?=\S)", exp) if depth == 0 else None
        if li and len(li.group(1)) >= 5:
            # a list item whose first line has five spaces or more after its marker opens with code
            code, blank, in_list = True, False, li.start(1) + 1
            continue
        code = False
        if li:
            in_list = li.end()
        elif depth == 0 and indent == 0 and blank:
            in_list = 0
        blank = False
        for m in MARKER.finditer(exp):
            j = m.start()
            while j > 0 and exp[j - 1] == "\\":
                j -= 1
            if (m.start() - j) % 2 == 0:
                out.append(fold_label(m.group(1)))
    return out


def drop_quoting(s):
    """s with each "(quoting ...)" and "(citing ...)" parenthetical, nested parentheses and all,
    blanked to spaces of its length (fourth review: an address there had been the note's own
    source; it is the quoted or cited work's, a second place to look like a cite there)."""
    out, i = list(s), 0
    for m in re.finditer(r"\((?:quoting|citing)\b", s, re.I):
        if m.start() < i:
            continue
        depth, j = 0, m.start()
        while j < len(s):
            depth += {"(": 1, ")": -1}.get(s[j], 0)
            j += 1
            if depth == 0:
                break
        out[m.start():j] = " " * (j - m.start())
        i = j
    return "".join(out)


def parse_memo(text, by_url=None, info=None):
    """Footnotes (id -> {text, keys, pins, urls, urlsFor}) and the quotations with their candidate
    notes. urlsFor maps a key to the links that follow its own cite in the note (the note is read
    in parts between semicolons outside parentheses and brackets), so that one source's page is
    never fetched for another. by_url maps a URL to the key of a source the run kept, so a footnote
    that gives the URL of a memorandum or an order with no reporter cite still finds its text.

    Inline links are reduced to their labels first (delink): every pattern below reads the text a
    reader sees (plain), and addresses are collected from the bare addresses and the links' marks
    (urls_in), each in the part of its note where it stands. A note's "text" is its plain text."""
    by_url = by_url or {}
    text, dests = delink(text)
    P = plain

    def urls_in(s, links=True, own_parts=False, bare=True):
        """The addresses in a delinked string, in order: each bare address (unless not bare), and (links) each http
        or https link destination at its mark, except a link inside a quotation; with own_parts,
        only an address (bare or a link's) in a part of s that may take its source from one
        (link_gives: no cite of its own, not a filed paper). Second review of the merge: a bare
        address after a part's own cite had added the run copy it named, whatever the cite. An
        address inside quoted words, bare or a link's, is never one (fourth review: a bare one in
        '(quoting "visit https://...")' had named the note's source)."""
        out = []
        quoted = [q.span() for q in re.finditer(r"“[^”]*”|\"[^\"]*\"", s)]
        spans = part_spans(s) if own_parts else None
        for m in re.finditer(r"[\U000F0000-\U000FFFFD]|https?://[^\s)>\]\U000F0000-\U000FFFFD]+", s, re.I):
            if any(a < m.start() < b for a, b in quoted):
                continue
            if len(m.group(0)) == 1:
                i = ord(m.group(0)) - LINK_MARK0
                if i >= len(dests) or not links:
                    continue
                d = dests[i]
            elif not bare:
                continue
            else:
                d = m.group(0)
            if spans is not None and not any(a <= m.start() < b and link_gives(s[a:b], d) for a, b in spans):
                continue
            if re.match(r"https?://", d, re.I):
                out.append(d)
        return out

    def addrs(part, links=True, gives=False, bare=True):
        """The one rule for which addresses in a note part belong to which authority (fifth review:
        the fetch path had given the primary case an address inside its "(quoting ...)", which the
        held-copy path already refused). The part's own authority owns the addresses outside quoted
        words and outside every "(quoting ...)" or "(citing ...)" parenthetical; an address inside
        one belongs to that parenthetical's work (paren_scopes), never to the part's. With gives,
        only an address in a part that may take its source from one (link_gives). Read by the
        held-copy path (part_addrs, the note's own addresses) and the fetch path (urls_for)."""
        return urls_in(drop_quoting(part), links, own_parts=gives, bare=bare)

    def paren_scopes(part):
        """The words inside each top-level "(quoting ...)" or "(citing ...)" parenthetical of a part,
        without the parenthesis and its first word: the scope whose addresses its own work owns."""
        out, i = [], 0
        for m in re.finditer(r"\((?:quoting|citing)\b", part, re.I):
            if m.start() < i:
                continue
            depth, j = 0, m.start()
            while j < len(part):
                depth += {"(": 1, ")": -1}.get(part[j], 0)
                j += 1
                if depth == 0:
                    break
            out.append(part[m.end(): j - 1 if depth == 0 else j])
            i = j
        return out

    def url_key(u, part):
        """The run copy an address in `part` names: the one kept under it; at an address two copies
        were kept under (URL_SHARED), the one whose whole title the part's words name (title_agrees
        gives "title"), else none."""
        nu = norm_url(u)
        if by_url.get(nu):
            return by_url[nu]
        lead = re.split(r"\(", P(drop_quoting(part)), maxsplit=1)[0]
        hits = [k for k in URL_SHARED.get(nu, ()) if title_agrees(k, lead) == "title"]
        return hits[0] if len(hits) == 1 else None

    def part_addrs(part):
        """The run copies the addresses of a part name (bare, or a link's outside a quotation and
        outside a 'quoting' or 'citing' parenthetical)."""
        out = []
        for u in addrs(part):
            k = url_key(u, part)
            if k and k not in out:
                out.append(k)
        return out

    def key_free(s):
        """A part with no reporter or journal cite of its own (before any "(quoting" or "(citing"):
        only there may a link's address give the part its source (1.6.44 review). A part that is
        all parenthetical is read whole."""
        head = re.split(r"\((?:quoting|citing)\b", s, maxsplit=1, flags=re.I)[0]
        t = P(head if head.strip(" .;,") else s)
        return not (CITE.search(t) or SHORT.search(t) or JOURNAL.search(t))

    def link_gives(part, dest):
        """Whether an address may give the part its source: only in a part with no cite of its own
        (key_free) that does not cite a filed paper. A filed paper is identified by its title, case
        and date alone (filed_keys): a link on the caption inside 'Brief for Respondent, Fern v.
        Pines, No. 04-1234' adds nothing, to an opinion or to any other copy (second review of the
        merge: a link to a reported opinion kept with no reporter cite of ours had passed)."""
        return key_free(part) and not is_filed(paper(part))

    end = END_OF_BODY.search(text)
    body = text[: end.start()] if end else text
    # A footnote label is matched in any case, and of two definitions of one label the first is
    # the one a reader sees: Pandoc's GFM reader shows it and drops the second with its continuation
    # lines (fourth review: the checker had used the second). The duplicate is reported.
    notes, order, body_lines, current, dups = {}, [], [], None, []
    for line in body.split("\n"):
        m = FOOTNOTE_DEF.match(line)
        if m:
            current = fold_label(m.group(1))
            if current in notes:
                notes[current]["duplicate"] = True
                dups.append(current)
                current = DROPPED
                continue
            notes[current] = {"raw": m.group(2)}
            order.append(current)
        elif current and line.startswith(("    ", "\t")) and line.strip():
            if current is not DROPPED:
                notes[current]["raw"] += " " + line.strip()
        else:
            current = None
            body_lines.append(line)
    if info is not None:
        info["duplicateFootnotes"] = sorted(set(dups))
    # (fifth review) The notes in the order a reader sees them: Pandoc's GFM reader numbers and shows
    # notes in the order of their first reference in the body, whatever the order of the definitions,
    # and does not show a definition the body never references (a reference inside another note, or
    # inside code, is none). An Id. follows the note shown before it, so the antecedent chain runs in
    # this order; a note not shown is read first, each alone, so that it can still be a supra
    # pointer's target, and it is nobody's antecedent. (Before, 'Id.' followed definition order, and
    # an unused definition between two notes became its antecedent.)
    # (sixth review) Every rendered use counts (rendered_refs): an Id. follows the note rendered
    # just before each of its uses ('antes'), not the note first referenced before it; a marker in
    # an HTML comment, in code or escaped is no use. An Id. note used after notes of different
    # sources stands for none of them. A set, not the growing list, says what is shown (the list's
    # search had been quadratic in the number of notes).
    refs = [lab for lab in rendered_refs("\n".join(body_lines)) if lab in notes]
    shown = list(dict.fromkeys(refs))
    shown_set = set(shown)
    unshown = set(order) - shown_set
    order = [f for f in order if f in unshown] + shown
    antes, before = {}, None
    for lab in refs:
        if before != lab:
            antes.setdefault(lab, set()).add(before)
        before = lab
    full, full_names = {}, {}
    # (sixth review, scaling) the memo's plain text once, not once per full cite
    plain_text = P(text)
    for m in CITE.finditer(plain_text):
        vr = (m.group(1), re.sub(r"[^a-z0-9]", "", m.group(2).lower()))
        full.setdefault(vr, set()).add(int(m.group(3)))
        # The case's name: the caption that stands right before the full cite ("Fern v. Pines, ",
        # "In re Lark, "), never the prose before it (second review of the merge: 'Unlike Rill,
        # Fern v. Pines, 411 F.3d 70' had taught "Rill" as a name of Fern).
        lead_in = re.split(r"[;:\n]|\[\^[^\]]+\]", plain_text[max(0, m.start() - 200): m.start()])[-1]
        cap = CAPTION_END.search(re.sub(r"[*_]", "", lead_in))
        full_names.setdefault(vr + (int(m.group(3)),), set()).update(w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'’\-]+", cap.group(1) if cap else ""))

    def short_pick(part, m, firsts):
        """The first page a short form ("Rill, 411 F.3d at 72") means, of the volume's full cites
        `firsts` (every first page the memo cites in that volume). A short form with no name ("411
        F.3d at 72") means the last of them at or before its page. A named one means the one full
        cite whose caption holds every word of the name, when its first page is at or before the
        pin and no other first page the memo cites falls between them; else none (second review of
        the merge: 'Fern, 411 F.3d at 43', with Fern at 70, had taken Rill at 40, and
        'Unknown, 411 F.3d at 44' the case at 40)."""
        pin = int(m.group(3))
        before = re.split(r"[;]", P(part)[: m.start()])[-1]
        segs = [g for g in re.sub(r"[*_]", "", before).split(",") if g.strip()]
        words = [w.lower() for w in re.findall(r"[A-Z][A-Za-z'’\-]*", segs[-1] if segs else "")
                 if w.lower() not in SHORT_SKIP]
        below = [p for p in firsts if p <= pin]
        if not words:
            return max(below) if below else None
        vr = (m.group(1), re.sub(r"[^a-z0-9]", "", m.group(2).lower()))
        named = [p for p in firsts if all(w in full_names.get(vr + (p,), ()) for w in words)]
        if len(named) != 1 or named[0] > pin or any(named[0] < q <= pin for q in firsts):
            return None
        return named[0]

    def keys_in(s, fallback, links=True):
        # A part that cites a filed document (a brief, a transcript) is not a cite to the case it
        # names: it takes the run's copy of that document, if the run kept one (DOC_FILED), and no
        # reporter key, so its quotation is never checked against the opinion. Every pattern reads
        # a part as a reader sees it (P); a link's address names a source only for a part with no
        # cite of its own (key_free), and not at all when links is False.
        # (seventh review) A reporter cite after a history phrase ('aff'd', 'rev'd', 'cert. denied')
        # is the later decision's, and is never a source for the note's quotation (primary).
        t = P(s)
        parts = parts_of(s)
        filed = [p for p in parts if is_filed(paper(p))]
        rest = [primary(p) for p in parts if p not in filed]
        keys = [key_of(*m.groups()) for p in rest for m in CITE.finditer(P(p))]
        for part, m in ((p, m) for p in rest for m in SHORT.finditer(P(p))):
            firsts = sorted(full.get((m.group(1), re.sub(r"[^a-z0-9]", "", m.group(2).lower())), ()))
            pick = short_pick(part, m, firsts) if firsts else None
            if pick is not None:
                keys.append(key_of(m.group(1), m.group(2), pick))
        for p in filed:
            keys += filed_keys(paper(p))
        for p in parts:
            for u in urls_in(p, links, own_parts=True):
                k = url_key(u, p)
                if k:
                    keys.append(k)
        if not keys and fallback and re.match(r"\W*(?:see\W+)?id\b", t, re.I):
            keys = [fallback]
        return list(dict.fromkeys(keys))

    # A source's short name, from "[hereinafter Simas Opinion]" or from its italic title, so that
    # a later note that gives only the name ("Simas Opinion at 7") finds the source. Each name
    # belongs to the part of its note, between semicolons, that it sits in.
    names = {}
    # A source's volume, publication and first page ("12 Example L. Rev. 100"), so that a later
    # note that cites it in short form ("Cole & Hart, 12 Example L. Rev. 100, at 105") finds it.
    # Seeded from the run's own copies; a part of a note that reaches a source with no reporter
    # cite (through its URL) teaches the first such cite before the part's first parenthesis. A
    # triple that two sources give maps to both.
    cites = dict((t, list(ks)) for t, ks in DOC_CITES.items())
    learned = {}  # key of a run copy -> author words a note that reached it gave

    def learn_names(s):
        for part in s.split(";"):
            # the sources the part itself resolves to, the same way its quotation is read: a copy a
            # link on its title picks (by_cite) teaches its name as a trailing address does. Only
            # the part's own source, read with its parentheticals set aside (third review of the
            # merge: '[hereinafter Fern Order] (quoting Rill v. Vane, 500 U.S. 80)' had taught
            # "Fern Order" as a name of Rill too); a filed paper keeps its own parenthetical, which
            # is part of what identifies it ("5 U.S. (1 Cranch) 137" still reads as 5 U.S. 137).
            filed_ks = [k for p in parts_of(part) if is_filed(paper(p)) for k in filed_keys(paper(p))]
            own = part
            while not filed_ks:
                bare = re.sub(r"\([^()]*\)", " ", own)
                if bare == own:
                    break
                own = bare
            ks = list(dict.fromkeys(filed_ks or (keys_in(own, None) + by_cite(own))))
            if not ks:
                continue
            t_part = P(part)
            # a name is learned only outside the part's parentheticals: an italic title inside
            # "(quoting *River Doctrine Handbook*)" names another source, not this one
            outside = t_part
            while True:
                bare = re.sub(r"\([^()]*\)", "", outside)
                if bare == outside:
                    break
                outside = bare
            found = re.findall(r"\[hereinafter\s+([^\]]{4,80})\]", outside) + [t for t in re.findall(r"(?<!\*)\*([^*]{12,160})\*(?!\*)", outside) if not re.search(r"\bv\.", t)]
            for name in found:
                names.setdefault(" ".join(name.split()).strip(" ,.").lower(), ks)
            # Only a source with no reporter cite is learned this way, and only from the part's
            # first such cite before its first parenthesis, so an article named inside a case's or
            # a document's parenthetical is not given that source's key.
            doc_ks = [k for k in ks if k.split(" ")[1] == "doc"]
            jms = [m for m in own_cites(t_part, JOURNAL, fallback=False) if triple_of(m)[1] not in REPORTER_NAMES]
            journal = [triple_of(m) for m in jms]
            if doc_ks and journal:
                have = cites.setdefault(journal[0], [])
                have += [k for k in doc_ks if k not in have]
            # the author a note gives for a copy it reached (by its address, cite or title), so that
            # a later short form by that author ("Cole & Hart, 12 Example L. Rev. 100, at 105") is
            # read as the author, not as another title (title_agrees)
            if len(doc_ks) == 1:
                a = title_reading(t_part[: jms[0].start()] if jms else t_part.split("(", 1)[0])[1]
                learned[doc_ks[0]] = learned.get(doc_ks[0], frozenset()) | a

    def by_cite(s, have=()):
        """The sources of the volume-publication-page cites in s, outside any part that cites a
        filed document (`have` is no longer read). A triple one source gives is that source. Of a
        triple several give, the words before it must name one (title_fits: the fullest title the
        words hold); an address in the part (bare, or a link's, as on the title of a correction
        that shares its notice's page) may choose among those the words admit, never one they
        exclude. When an address names a run copy outside them, or more than one is left, the
        triple gives no source (second review of the merge: the place of an address, and a name
        learned from another note, had chosen a document the part's words did not name)."""
        out = []
        for part in parts_of(s):
            if is_filed(paper(part)):
                continue
            named = part_addrs(part)
            t = P(primary(part))
            hit = False
            for m in JOURNAL.finditer(t):
                ks = list(cites.get(triple_of(m), ()))
                hit = hit or bool(ks)
                # The title the part names must be the whole title a copy was kept under, in italics
                # or roman type, whether one copy or several give the cite (third and fourth
                # reviews: 'Correction to Harbor Tidal Notice' had taken the notice kept alone at
                # its page, and 'Bells' the article 'Harbors, Bells, and Tides'); a part that names
                # only the author, or no words at all, is read by its cite (title_agrees)
                several = len(ks) > 1
                ks = [k for k in ks if title_agrees(k, t[: m.start()], learned.get(k, ()))]
                if several:
                    ks = title_fits(ks, title_words(t[: m.start()])) or ks
                    if named:
                        ks = [] if any(k not in ks for k in named) else [k for k in ks if k in named]
                    if len(ks) > 1:
                        ks = []
                out += [k for k in ks if k not in out]
            # A triple no run copy gives (the run kept the article under its title alone): an
            # address in the part names the copy only when the part names that copy's whole title
            # ('Cole & Hart, *Synthetic Title*, 12 Example L. Rev. 100, https://...'; title_agrees);
            # an address to a copy the words do not name adds nothing.
            first = JOURNAL.search(t)
            if first and not hit and named and not CITE.search(t) and not SHORT.search(t):
                out += [k for k in named if title_agrees(k, t[: first.start()]) == "title" and k not in out]
        return out

    def by_name(s):
        """The source a short name learned from an earlier note stands for ("Correction Order at
        3"), the longest name s holds; none when s's words hold the whole title of a run copy that
        is not that source (a learned "Harbor Tidal Notice" inside "Correction to Harbor Tidal
        Notice at 3": second review of the merge)."""
        flat = " ".join(re.sub(r"\*", "", P(s)).split()).lower()
        for name in sorted(names, key=len, reverse=True):
            if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(name), flat):
                ks = list(names[name])
                fits = title_fits(list(DOC_TITLES), title_words(s))
                return [] if fits and not set(ks) & set(fits) else ks
        return []

    is_id = lambda s: re.match(r"\W*(?:see\W+)?id\b", P(s), re.I)

    def part_spans(s):
        """Where the note's parts are: split at each semicolon outside every parenthesis and square
        bracket, so "(holding one thing; rejecting another)" and "[hereinafter A; B]" do not split."""
        out, depth, start = [], 0, 0
        for i, ch in enumerate(s):
            if ch in "([":
                depth += 1
            elif ch in ")]":
                depth = max(0, depth - 1)
            elif ch == ";" and depth == 0:
                out.append((start, i))
                start = i + 1
        out.append((start, len(s)))
        return out

    def parts_of(s):
        """The note's parts (part_spans)."""
        return [s[a:b] for a, b in part_spans(s)]

    def primary(part):
        """(seventh review) A note part with everything from its first subsequent-history phrase on
        ('aff'd', 'rev'd', 'cert. denied', spelled out after a comma: HISTORY), outside parentheses
        and outside a 'quoting' or 'citing' parenthetical, blanked to spaces of its length. Only the
        first authority of a citation, before any history, is a source for the note's quotation: the
        sentence or note may attribute the words to the later decision, but the script cannot know
        that, so a history decision is never a candidate. Before, the affirmance's copy verified words
        the memo attributed to the district court ('verbatim' against Moss)."""
        blank, depth = drop_quoting(part), 0
        cut, at = None, 0
        for m in HISTORY.finditer(blank):
            for ch in blank[at:m.start()]:
                depth = max(0, depth + {"(": 1, ")": -1}.get(ch, 0))
            at = m.start()
            if m.start() > 0 and not depth:
                cut = m.start()
                break
        return part if cut is None else part[:cut] + " " * (len(part) - cut)

    def authorities(s):
        """(seventh review) How many authorities the note's own citation (s: the whole note, every
        part, with its 'quoting' and 'citing' parentheticals blanked) names: in each part, before any history
        (primary), each run of a reporter cite and its parallels is one ('Compare A, with B' is two),
        and a part with no reporter cite that looks like a citation is one, whether or not the run
        kept a copy of it (a journal or short-form cite, a source the part resolves to, a pointer,
        an Id., an address or link, an italic title, or a year in parentheses: 'Harbor Manual 4
        (2001)'). A part of prose alone ('the court later relented') is none."""
        n = 0
        for p in parts_of(s):
            t = P(primary(p))
            found = list(CITE.finditer(t))
            runs, i = 0, 0
            while i < len(found):
                i += len(parallel_run(t, found[i:]))
                runs += 1
            if runs:
                n += runs
            elif (JOURNAL.search(t) or SHORT.search(t) or POINTER.search(t) or is_id(p) or MARK_RE.search(p) or URL.search(t)
                  or _ITALIC_RUN.search(t) or re.search(r"\((?:[^()]*\s)?(?:1[6-9]|20)\d\d\)", t) or keys_in(p, None) or by_cite(p) or by_name(p)):
                n += 1
        return n

    def urls_for(s, previous):
        """Which of the note's links belong to which key. A link belongs to the keys its part cites
        before any "(quoting" or "(citing": not to a case named only inside one, not to a case in
        another part, and not to either of two cases in one reporter in one part (the text does not
        say which the link follows). Keys in different reporters in one part are taken as parallel
        cites of one case and share it only when they stand side by side (parallel_run).
        (sixth review) A part is read in segments cut where a history phrase begins ('aff'd',
        'rev'd', 'cert. denied': HISTORY): the cites after the phrase are another decision's, and
        an address belongs to its own segment's decision only. In a part with history, only a link
        (an address on a label) is given, to the segment it stands in; a bare address there could be
        either decision's and is given to none. Cites joined by words that are neither a parallel's
        pin nor a history phrase ('on further review, 503 U.S. 70') share no address. Before, an
        affirmance's linked page was given to the lower court's cite too, and its text checked as
        the lower court's."""
        owned = {}

        def give(own, found):
            links = list(dict.fromkeys(re.sub(r"[.,;:]+$", "", u) for u in found))
            if not own or not links or len({k.split(" ")[1] for k in own}) < len(own):
                return
            for k in own:
                for u in links:
                    if u not in owned.setdefault(k, []):
                        owned[k].append(u)

        def side_by_side(text):
            found = list(CITE.finditer(P(text)))
            return len(parallel_run(P(text), found)) == len(found)

        for pi, part in enumerate(parts_of(s)):
            blank = drop_quoting(part)
            depth, depths = 0, []
            for ch in blank:
                depths.append(depth)
                depth = max(0, depth + {"(": 1, ")": -1}.get(ch, 0))
            cuts = [m.start() for m in HISTORY.finditer(blank) if m.start() > 0 and not depths[m.start()]]
            bounds = [0] + cuts + [len(part)]
            history = len(bounds) > 2
            for si in range(len(bounds) - 1):
                seg_raw, seg = part[bounds[si]: bounds[si + 1]], blank[bounds[si]: bounds[si + 1]]
                own = keys_in(seg, None)
                if not own and pi == 0 and si == 0:
                    if is_id(part):
                        own = [previous] if previous else []
                    else:
                        own = [k for k in (url_key(u, part) for u in addrs(part, gives=True)) if k] or by_name(seg)
                    own = list(dict.fromkeys(own))
                if not side_by_side(seg):
                    continue
                # the part's own addresses to its own keys (addrs); an address inside a "(quoting
                # ...)" or "(citing ...)" to the cite that parenthetical gives, by the same rule,
                # never to the part's (fifth review)
                give(own, addrs(seg_raw, bare=not history))
            for scope in paren_scopes(part):
                give(keys_in(re.split(r"\((?:quoting|citing)\b", scope, maxsplit=1, flags=re.I)[0], None), addrs(scope))
        return owned

    # The signals before a cite (SIGNALS, unsign)
    unsigned = unsign
    # A note part as a filed document's citation is read: unsigned, and without any address after
    # it (a bare one, or one in angle brackets), which is not part of the document's title or case
    # (1.6.44 merge: with the address, a document identified by the words after its title missed its
    # kept copy).
    paper = lambda s: unsigned(re.sub(r",?\s*<?https?://[^\s>]*>?", "", s, flags=re.I))

    def supra_keys(lead, m):
        """The sources a "Name, supra note N" pointer (match m in lead) stands for. With a name
        before "supra": those of the one part of note N whose text before its first parenthesis
        holds every word of the name, also when note N is one part (so "Hart, supra note 1" does
        not take the case of a note that names Hart only in the case's parenthetical); of a
        one-part note with one source, that source. With no name ("Supra note 1"): note N's own
        when it is one part with one source. No such part, several (a second party's name, a
        surname two authors share), or a part with no source of its own: [] — the pointer is
        ambiguous, and checking the quotation against another source of note N would let its
        words pass as the cited one's."""
        target = notes.get(fold_label(m.group(1))) or {}
        # the target's own sources, not one named only in its "(quoting ...)"
        tk = target.get("own") or []
        parts = [p for p in parts_of(target.get("raw") or "") if P(p).strip(" .")]
        single = len(tk) <= 1 and len(parts) <= 1
        # The name is what stands between the last semicolon or earlier pointer and this one.
        before = unsigned(re.split(r";|\b(?:supra|infra)\W+note\W+\w+", lead[: m.start()], flags=re.I)[-1])
        words = [w for w in re.findall(r"[A-Za-z][A-Za-z'’\-]+", before)
                 if w.lower() not in ("see", "also", "cf", "but", "accord", "compare", "contra", "generally", "with", "at")]
        if not words:
            return list(tk) if single else []
        def own(p):
            if single:
                return list(tk)
            ks = keys_in(re.split(r"\((?:quoting|citing)\b", p, maxsplit=1, flags=re.I)[0], None)
            return [k for k in dict.fromkeys(ks + by_cite(p.split("(", 1)[0], ks)) if k in tk]
        flat = lambda p: " ".join(re.sub(r"[*_]", "", P(p).split("(", 1)[0]).split())
        cand = [p for p in parts if all(re.search(r"\b%s\b" % re.escape(w), flat(p), re.I) for w in words)]
        return own(cand[0]) if len(cand) == 1 else []

    def part_has_own(lead, pos):
        """Whether the part of lead that holds position pos gives a source of its own."""
        for a, b in part_spans(lead):
            if a <= pos < b:
                part = lead[a:b]
                return bool(keys_in(part, None) or by_cite(part) or by_name(part))
        return False

    def lead_of(raw):
        """(lead, inner) of a note. What the note cites is outside every "(quoting ...)" and
        "(citing ...)": a source named only inside one is a second place to look, and its page is
        not this quotation's pin (on the second live memo "Id. at 192 (quoting Reno, 23 Op. O.L.C.
        at 5)" was read as a cite to Reno, and so was the Id. after it: 18 quotations paired with
        the wrong source). The lead is the note through the end of the part in which the first
        such parenthetical stands, each parenthetical blanked to spaces (drop_quoting); inner is
        what those parentheticals hold, then the note's later parts. (sixth review) Before, the
        note was cut at the first "(citing", so a docket entry or an exhibit stated after it
        ('..., (citing Moss v. Reed, ...), ECF No. 45') was never read and another entry's copy
        was taken."""
        m = re.search(r"\((?:quoting|citing)\b", raw, re.I)
        if not m:
            return raw, ""
        end = next(b for a, b in part_spans(raw) if a <= m.start() < b)
        head = drop_quoting(raw[:end])
        held = "".join(raw[i] if head[i] != raw[i] else " " for i in range(m.start(), end)).strip()
        return head, held + " " + raw[end:]

    carry = {}  # a note -> the source an Id. after it stands for
    for fid in order:
        n = notes[fid]
        # an Id. follows the note rendered just before it; a note no reader sees, or one used after
        # notes of different kinds, has no antecedent (antes)
        a = antes.get(fid, set())
        previous = carry.get(next(iter(a))) if len(a) == 1 and None not in a else None
        lead, inner = lead_of(n["raw"])
        keys = keys_in(lead, previous)
        # A source cited by volume, publication and page, in full or short form, wherever in the lead.
        keys = keys + [k for k in by_cite(lead) if k not in keys]
        if not keys and not is_id(lead):
            # An address is the note's own source wherever in the note it stands, in a part with no
            # cite of its own (urls_in), outside quoted words and outside a "(quoting ...)" or
            # "(citing ...)" parenthetical (there it is a second place to look, as a cite there is:
            # fourth review); else a name learned from an earlier note, in such a part.
            keys = [k for p in parts_of(n["raw"]) for k in (url_key(u, p) for u in addrs(p, gives=True)) if k]
            keys = keys or [k for p in parts_of(lead) if key_free(p) for k in by_name(p)]
        if is_id(lead) and previous and previous not in keys:
            keys = [previous] + keys
        # "Name, supra note 7." points at note 7's source wherever the pointer stands in the lead,
        # when the note has no source of its own; of a note with several, the one the name names
        # (supra_keys). An earlier note has its keys already. An ambiguous pointer gives none, and
        # the Id. after it then resolves to nothing.
        # Each part is read on its own: in "Fern, supra note 1; Lark, 421 F.3d 70" the pointer's
        # part has no source of its own, so it takes note 1's although the Lark part has one.
        lender = None
        if not is_id(lead):
            for m in re.finditer(r"\bsupra\W+note\W+(\w+)", lead, re.I):
                if keys and part_has_own(lead, m.start()):
                    continue
                got = [k for k in supra_keys(lead, m) if k not in keys]
                if got:
                    keys += got
                    lender = lender or notes[fold_label(m.group(1))]
        # own: what the note itself cites, which an Id. after it and a supra to it inherit; keys
        # adds the sources named only inside its "(quoting ...)", second places to look
        n["own"] = list(dict.fromkeys(keys))
        n["keys"] = list(dict.fromkeys(keys + keys_in(inner, None)))
        n["pins"] = page_ranges(P(lead))
        # A string cite gives each source its own pin ("Alpha, 500 U.S. 10, 12; see also Gamma,
        # 501 U.S. 40, 44"). pinsFor: the pins of each part that names exactly one of the note's
        # own sources. It is kept only when every pin of the note is placed that way; a part with
        # a pin and no source of its own, or with two, leaves the note's pins untied as before.
        placed, count = {}, 0
        for part in parts_of(lead):
            ranges = page_ranges(P(part))
            if not ranges:
                continue
            named = keys_in(part, None)
            named = [k for k in dict.fromkeys(named + [k for k in by_cite(part) if k not in named]) if k in keys]
            if len(named) != 1:
                placed = None
                break
            placed.setdefault(named[0], []).extend(ranges)
            count += len(ranges)
        n["pinsFor"] = placed if placed and count == len(n["pins"]) else None
        n["urls"] = urls_in(n["raw"])
        n["urlsFor"] = urls_for(n["raw"], previous)
        if lender:
            n["urls"] = n["urls"] or list(lender.get("urls") or [])
            n["urlsFor"] = n["urlsFor"] or {k: list(v) for k, v in (lender.get("urlsFor") or {}).items() if k in keys}
        learn_names(n["raw"])
        # A note that cites something with no key (a memorandum by short name) ends the run: an
        # Id. after it means that source, not the last one that had a reporter cite.
        # (seventh review) A note whose own citation names more than one authority (a string cite,
        # 'Compare A, with B') is no Id.'s antecedent: an Id. after it stands for none, unless all
        # but one are inside 'quoting' or 'citing' parentheticals (not in own), parallel cites of
        # one case, or later history (authorities). Before, both paths took the first authority.
        # The count is over the whole note, every 'quoting' and 'citing' parenthetical blanked,
        # not over the lead: the lead stops at the end of the part holding the first such
        # parenthetical, so an Id. after 'A (quoting X); see also B' had been checked against A
        # (documentation pass, 835bddb's known gap).
        n["single"] = keys[0] if keys and authorities(drop_quoting(n["raw"])) <= 1 else None
        carry[fid] = n["single"]
    # "Supra note 12, at 4" (the form a renumbered Id. note takes) points at note 12's source. The
    # loop above has resolved a supra to an earlier note; this one takes an infra, and a pointer to
    # a note that had no keys when the loop reached it. An Id. note that had none because the note
    # before it had none then follows what that note resolves to here ('Infra note 3' and the
    # 'Id. at 43' after it).
    # An Id. inherits the note before it's own source, never one named only in its "(quoting ...)"
    # (second review of the merge: 'Brief ... (quoting Fern v. Pines, ...)' then 'Id. at 72' had
    # been checked against Fern). A chain of pointers ('Infra note 3' to 'Infra note 4' to a case,
    # and the Id. after the first) resolves.
    # (sixth review) One walk in dependency order: a note with no source of its own waits for the
    # note its pointer names, or for the notes rendered before its Id.'s uses (antes), and each
    # note is finished once. Before, the whole pass repeated until nothing changed, and a forward
    # chain of N 'Infra note' pointers took N passes over every note (quadratic). An Id. whose uses
    # follow notes of different sources stands for none; a cycle of pointers resolves to nothing.

    def deps_of(fid):
        n = notes[fid]
        if n["own"]:
            return []
        lead = lead_of(n["raw"])[0]
        m = POINTER.search(lead)
        if m:
            t = fold_label(m.group(1))
            return [t] if t in notes and t != fid else []
        if is_id(lead):
            return [a for a in antes.get(fid, ()) if a is not None]
        return []

    def finish(fid):
        n = notes[fid]
        if n["own"]:
            return
        lead = lead_of(n["raw"])[0]
        m = POINTER.search(lead)
        got = supra_keys(lead, m) if m else []
        if got:
            n["own"] = list(got)
            # one part of the target note (supra_keys): one authority, its parallels aside
            n["single"] = got[0]
            n["keys"] = list(dict.fromkeys(got + n["keys"]))
            n["urls"] = n["urls"] or list(notes[fold_label(m.group(1))].get("urls") or [])
            n["urlsFor"] = n["urlsFor"] or {k: list(v) for k, v in (notes[fold_label(m.group(1))].get("urlsFor") or {}).items() if k in got}
        elif is_id(lead):
            a = antes.get(fid, set())
            # the single authority of each note rendered before a use (seventh review: not the first
            # of a string cite's)
            srcs = {notes[x].get("single") if x is not None else None for x in a}
            if len(srcs) != 1 or None in srcs:
                return
            src = srcs.pop()
            lender = notes[next(x for x in a if x is not None)]
            n["own"] = [src]
            n["single"] = src
            n["keys"] = list(dict.fromkeys([src] + n["keys"]))
            n["urls"] = n["urls"] or list(lender.get("urls") or [])
            n["urlsFor"] = n["urlsFor"] or {src: list((lender.get("urlsFor") or {}).get(src) or [])}

    state = {}  # a note -> 1 while its dependencies are walked, 2 once finished
    for root in order:
        stack = [root]
        while stack:
            fid = stack[-1]
            if state.get(fid) == 2:
                stack.pop()
                continue
            if fid not in state:
                state[fid] = 1
                pending = [d for d in deps_of(fid) if d not in state]
                if pending:
                    stack.extend(pending)
                    continue
            finish(fid)
            state[fid] = 2
            stack.pop()

    for n in notes.values():
        n["text"] = P(n["raw"])
    quotes = []

    def add(q, note_ids, inline_keys, where, inline_pins=()):
        q = re.sub(r"\[\^[^\]]+\]", "", q)
        q = re.sub(r"\*+|(?<!\w)_+|_+(?!\w)", "", q).strip()
        if len(q.split()) >= 2:
            quotes.append({"quote": q, "notes": note_ids, "inlineKeys": inline_keys, "inlinePins": inline_pins, "where": where, "context": context})

    context = ""

    def inline_quotes(par, where, own_note=None):
        nonlocal context
        seen = P(par)
        context = seen
        for m in re.finditer(r"“([^”]+)”|\"([^\"]+)\"", seen):
            q = m.group(1) or m.group(2)
            after = MARKER_RUN.search(seen, m.end())
            runs_before = list(MARKER_RUN.finditer(seen[: m.start()]))
            ids = markers(after.group(0)) if after else (markers(runs_before[-1].group(0)) if runs_before else [])
            if own_note:
                ids = [own_note]
            add(q, ids, keys_in(par, None, links=False), where, page_ranges(seen))

    paragraphs = re.split(r"\n\s*\n", "\n".join(body_lines))
    last_markers = []
    for par in paragraphs:
        lines = [l for l in par.split("\n") if l.strip()]
        if not lines:
            continue
        if all(l.lstrip().startswith(">") for l in lines):
            q = P(" ".join(re.sub(r"^\s*>\s?", "", l) for l in lines))
            context = q
            add(q, markers(q) or last_markers, [], "blockquote")
        elif all(l.lstrip().startswith("|") for l in lines):
            for row in lines:
                inline_quotes(row, "table")
        else:
            inline_quotes(par, "text")
        runs = list(MARKER_RUN.finditer(P(par)))
        if runs:
            last_markers = markers(runs[-1].group(0))
    for fid in order:
        inline_quotes(notes[fid]["raw"], "note %s" % fid, own_note=fid)
    return notes, quotes


class Sources:
    """Finds and caches one text file per reporter cite."""

    def __init__(self, dirs, fetch, workdir, run_files=None):
        self.fetch, self.workdir, self.cache, self.local = fetch, Path(workdir), {}, {}
        # What the run's own readers kept comes first: it is the text the memo was written from.
        self.run_files = dict(run_files or {})
        seen = 0
        for d in dirs:
            for root, subdirs, files in os.walk(os.path.expanduser(d)):
                subdirs[:] = [s for s in subdirs if not s.startswith(".")]
                for f in files:
                    seen += 1
                    if seen > 50000:
                        break
                    # a file named for a paper filed in a case ("Brief for Respondent, Alder v.
                    # Birch, 411 F.3d 40.txt") is not the opinion its name cites
                    if f.lower().endswith((".pdf", ".txt")) and not is_filed(os.path.splitext(f)[0]):
                        for m in CITE.finditer(f):
                            self.local.setdefault(key_of(*m.groups()), os.path.join(root, f))

    @staticmethod
    def _parts(f):
        """The text files a reader saved under the same prefix as f (its name up to the last
        hyphen) as the numbered pieces of one text, "-text.txt", "-text2.txt", "-text3.txt", in
        number order; [f] when f is not such a piece or nothing else shares its prefix. Only that
        name is read as pieces: a file of another name under the prefix ("-brief.txt" beside
        "-opinion.txt", "-dkt45.txt" beside "-dkt46.txt") is another source, and its numbers are
        part of what it is (second review of the merge: Dkt. 45's words passed as Dkt. 46's)."""
        d, base = os.path.dirname(f), os.path.basename(f)
        piece = re.compile(r"text\d*\.(?:txt|md)$", re.I)
        if "-" not in base or not piece.fullmatch(base[base.rindex("-") + 1:]):
            return [f]
        prefix = base[: base.rindex("-") + 1]
        try:
            sib = sorted(n for n in os.listdir(d) if n.startswith(prefix) and piece.fullmatch(n[len(prefix):]) and os.path.getsize(os.path.join(d, n)) > 200)
        except OSError:
            return [f]
        key = lambda n: (len(re.sub(r"\D", "", n[len(prefix):])) and int(re.sub(r"\D", "", n[len(prefix):])[:6]) or 0, n)
        return [os.path.join(d, n) for n in sorted(sib, key=key)][:12] or [f]

    def _out(self, key, tag):
        return self.workdir / ("%s-%s.txt" % (re.sub(r"\W+", "_", key), tag))

    def _pdf_text(self, pdf, out):
        if not shutil.which("pdftotext"):
            return "pdftotext is not installed"
        p = subprocess.run(["pdftotext", "-layout", str(pdf), str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        return None if p.returncode == 0 and out.exists() and out.stat().st_size > 200 else "pdftotext produced no text (%s)" % p.stderr.strip()[:80]

    def _cap(self, url, out):
        """A Caselaw Access Project page, with its page labels kept as <<pg. N>> marks (the form the
        verifier takes at face value: the labels restart in the footnote section, so they are not
        one ascending run) and its footnote reference numbers dropped. A plain text extraction glues both to the neighbouring word
        ("*222has made a crime", "*3483"), which hides the quotation and corrupts the page."""
        req = urllib.request.Request(url, headers={"User-Agent": "legal-research-skill quote check"})
        with urllib.request.urlopen(req, timeout=45) as resp:
            h = resp.read(8_000_000).decode("utf-8", "replace")
        h = re.sub(r'<a[^>]*class="page-label"[^>]*>\s*\*?(\d+)\s*</a>', r" <<pg. \1>> ", h)
        h = re.sub(r'<a[^>]*class="footnotemark"[^>]*>[^<]*</a>', "", h)
        h = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", h)
        h = h.replace("<<pg. ", "\x00pg. ").replace(">> ", "\x01 ")
        t = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"</(p|div|blockquote|h\d|li|aside|section)>|<br\s*/?>", "\n", h)))
        out.write_text(t.replace("\x00pg. ", "<<pg. ").replace("\x01 ", ">> "), encoding="utf-8")
        return out.stat().st_size > 2000

    def _fetch_url(self, url, out):
        if "static.case.law" in url:
            return self._cap(url, out)
        p = subprocess.run([sys.executable, str(FETCH_PAGE), url, "--out", str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        return out.exists() and out.stat().st_size > 2000

    def _courtlistener(self, key, out):
        sys.path.insert(0, str(HERE))
        import cl_case_tools as cl  # noqa: E402  (same folder)

        hit = cl.lookup_cite(show_key(key))
        if not hit.get("cluster_id"):
            return False
        got = cl.request("%s/api/rest/v4/opinions/?cluster=%s&fields=id,type,ordering_key,html_with_citations,plain_text" % (cl.BASE, hit["cluster_id"]))
        parts = []
        for o in sorted(got.get("results") or [], key=lambda o: (o.get("ordering_key") is None, o.get("ordering_key") or 0, o.get("type") or "")):
            h = o.get("html_with_citations") or ""
            h = re.sub(r'<(span|a)[^>]*class="[^"]*(?:star-pagination|page-label|page-number)[^"]*"[^>]*>\s*\*?(\d+)\s*</\1>', r" <<pg. \2>> ", h)
            h = h.replace("<<pg. ", "\x00pg. ").replace(">> ", "\x01 ")
            t = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"</(p|div|blockquote|h\d)>|<br\s*/?>", "\n", h))) if h else (o.get("plain_text") or "")
            t = t.replace("\x00pg. ", "<<pg. ").replace("\x01 ", ">> ")
            # This text is often a slip opinion, whose page breaks are not reporter pages: drop
            # them, so that a page is reported only where the text carries star pagination.
            t = t.replace("\f", "\n")
            if t.strip():
                parts.append(t)
        if not parts:
            return False
        out.write_text("\n\n".join(parts), encoding="utf-8")
        return out.stat().st_size > 2000

    def get(self, key, urls=()):
        if key in self.cache:
            return self.cache[key]
        is_doc = key.split(" ")[1] == "doc"
        first = 1 if is_doc else int(key.split(" ")[2])
        src = {"key": key, "path": None, "firstPage": first, "origin": None, "pages": None, "named": None, "why": "no local copy" + ("" if self.fetch else "; --fetch not given")}
        kept = self.run_files.get(key)
        if kept:
            out = self._out(key, "run")
            err = self._pdf_text(kept, out) if kept.lower().endswith(".pdf") else None
            # A reader that took a long text in several pages saves several files under its one
            # prefix (text.txt, text2.txt, text3.txt) and names one of them. All of them are the
            # source (second live run: three quotations from an opinion's first pages were 'not
            # found' in its third).
            parts = self._parts(kept) if not kept.lower().endswith(".pdf") else [kept]
            if len(parts) > 1:
                out.write_text("\n\f".join(Path(f).read_text(encoding="utf-8", errors="replace") for f in parts), encoding="utf-8")
                kept_path, label = str(out), "%s and %d more" % (os.path.basename(parts[0]), len(parts) - 1)
            else:
                kept_path, label = str(out if kept.lower().endswith(".pdf") else kept), os.path.basename(kept)
            if not err:
                src.update(path=kept_path, origin="the run's own copy: " + label,
                           pages="page marks in the text the run kept, where present")
        local = None if src["path"] else self.local.get(key)
        if local:
            out = self._out(key, "local")
            err = self._pdf_text(local, out) if local.lower().endswith(".pdf") else None
            if not err:
                src.update(path=str(out if local.lower().endswith(".pdf") else local), origin="local file: " + os.path.basename(local),
                           pages="counted from the first page of the file" if local.lower().endswith(".pdf") else "from the file's own page marks")
            else:
                src["why"] = err
        if not src["path"] and self.fetch and not is_doc:
            # The address built from a U.S. Reports cite comes first and is taken if it downloads:
            # it is that cite's page by construction, with the reporter's page labels. Then the
            # links the memo gives after this cite (urls holds only this key's own), where a page
            # that prints the cite near its top is preferred to one that does not; the first page
            # that downloads is kept aside and used if none of them prints it.
            built = "https://static.case.law/us/%s/html/%04d-01.html" % (key.split(" ")[0], first) if key.split(" ")[1] == "us" else None
            tries = ([built] if built else []) + [u for u in urls if any(h in u for h in FETCHABLE)]
            aside = None
            for i, u in enumerate(dict.fromkeys(tries)):
                out = self._out(key, "web%d" % i)
                try:
                    if not self._fetch_url(u, out):
                        continue
                    named = names_key(key, out.read_text(encoding="utf-8", errors="replace"))
                except (subprocess.SubprocessError, OSError, ValueError):
                    continue
                if u == built or named:
                    src.update(path=str(out), origin="fetched: " + u, pages="star pagination in the fetched text, where present", named=named)
                    break
                if aside is None:
                    aside = (str(out), u)
            if not src["path"] and aside:
                src.update(path=aside[0], origin="fetched: " + aside[1], pages="star pagination in the fetched text, where present", named=False)
            if not src["path"]:
                out = self._out(key, "cl")
                try:
                    if self._courtlistener(key, out):
                        src.update(path=str(out), origin="fetched: CourtListener API text", pages="star pagination in the fetched text, where present (slip-opinion text has none)")
                except Exception as e:  # network, token, or an unexpected response: reported, not fatal
                    src["why"] = "no local copy; fetch failed (%s)" % str(e)[:80]
            if not src["path"] and src["why"] == "no local copy":
                src["why"] = "no local copy; nothing fetchable"
        self.cache[key] = src
        return src


def run_verifier():
    """Reuse one source within this audit only. Custom verifiers keep the CLI contract."""
    if VERIFIER != BUNDLED_VERIFIER or not BUNDLED_VERIFIER.is_file():
        return verify_once
    spec = importlib.util.spec_from_file_location("memo_quote_verifier", BUNDLED_VERIFIER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "prepare_source"):  # Older sibling installation.
        return verify_once

    @lru_cache(maxsize=1)
    def prepare(data):
        # A changed file at the same path must never reuse an earlier match.
        raw = unicodedata.normalize("NFC", data.decode("utf-8", "replace"))
        _, marker, views, fold_view = module.prepare_source(raw)
        return raw, marker, views, fold_view

    def check_one(src, quote, workdir, pin):
        try:
            raw, marker, views, fold_view = prepare(Path(src["path"]).read_bytes())
        except OSError as exc:
            return {"status": "error", "error": str(exc)[:200]}
        try:
            result = module.check_quote(raw, views, src["firstPage"], quote, pin, fold_view=fold_view)
        except Exception as exc:  # noqa: BLE001 - one quotation's failure stays in its own row
            # The type only: an exception's message can carry the source's text into the addendum.
            return {"status": "error", "error": "the quote verifier failed on this quotation (%s)" % type(exc).__name__}
        return dict(result, pageMarks=marker)
    return check_one


def verify(src, quote, workdir, check_one=None, pin=None):
    """One quotation against one source. A closing period, comma, semicolon or colon is placed
    inside the quotation marks by convention whether or not the source has it there, so a
    quotation that fails only with that mark is tried again without it."""
    check_one = check_one or run_verifier()
    r = check_one(src, quote, workdir, pin)
    bare = quote.rstrip().rstrip(".,;:").rstrip()
    if r.get("status") == "not_found" and bare != quote.rstrip() and len(bare.split()) >= 2:
        r2 = check_one(src, bare, workdir, pin)
        if r2.get("status") in ("verbatim", "normalized", "altered"):
            r2["closingMark"] = "the memo's closing punctuation mark is not in the source at that point"
            return r2
    # A text copy of a PDF can lose the letters its typeface joined ("offcial", "frst", "confict").
    # Tried last, with those letters dropped from the quotation as well, and sent for manual
    # confirmation (second live run: Trump v. United States, 603 U.S. 593).
    dropped = re.sub(r"ff[il]", "ff", quote)
    dropped = re.sub(r"f[il]", "f", dropped)
    if r.get("status") == "not_found" and dropped != quote:
        r3 = check_one(src, dropped.rstrip().rstrip(".,;:").rstrip() or dropped, workdir, pin)
        if r3.get("status") in ("verbatim", "normalized"):
            r3["status"] = "needs_review"
            r3["ligatures"] = "possible loss of joined letters (fi, fl, ffi); inspect the page before quoting"
            return r3
    return r


def split_match(text, quote):
    """A quotation a text copy interrupts: its opening words run up to a page break or a blank
    line, a footnote or a page number stands in between, and the rest follows within a page. Found
    only when both halves are word for word and the gap holds a form feed or a blank line, so words
    the memo left out of a running sentence are still a mismatch. (Second live run: a sentence of
    Kupperman v. House, 436 F. Supp. 3d 186, split by the footnote at the foot of slip op. 12.)
    Returns (first half, several), or None. The first half is the quotation's own text up to the
    last word before the gap, taken from the split with the smallest gap, so the page it is on can
    be looked for; `several` is True when the first half of a qualifying split stands in more than
    one place in the text (a dissent using the same opening words two pages earlier), and then no
    page can be told (2027-01-01 review)."""
    words = re.findall(r"[A-Za-z0-9]+", quote)
    if len(words) < 8:
        return None
    ends = [m.end() for m in re.finditer(r"[A-Za-z0-9]+", quote)]
    pat = lambda ws: r"[^A-Za-z0-9]+".join(map(re.escape, ws))
    found = {}  # where the first half starts -> (gap length, cut)
    for cut in range(len(words) - 3, 3, -1):
        for m in re.finditer(pat(words[:cut]), text, re.I):
            for m2 in re.finditer(pat(words[cut:]), text[m.end(): m.end() + 2500], re.I):
                gap = text[m.end(): m.end() + m2.start()]
                if "\f" in gap or re.search(r"\n[ \t]*\n", gap):
                    found[m.start()] = min(found.get(m.start(), (len(gap), cut)), (len(gap), cut))
                    break
    if not found:
        return None
    _, cut = min(found.values())
    return quote[:ends[cut - 1]], len(found) > 1


def verify_once(src, quote, workdir, pin=None):
    qfile = Path(workdir) / "q.json"
    qfile.write_text(json.dumps([{"id": "q", "quote": quote, "pincite": pin}]), encoding="utf-8")
    p = subprocess.run([sys.executable, str(VERIFIER), src["path"], "--json", str(qfile), "--first-page", str(src["firstPage"])], capture_output=True, text=True, encoding="utf-8")
    try:
        doc = json.loads(p.stdout)
        r = doc["results"][0]
        if (not isinstance(r, dict) or r.get("status") not in ("verbatim", "normalized", "altered", "not_found")
                or p.returncode not in (0, 1) or (p.returncode and r["status"] != "not_found")):
            return {"status": "error", "error": "invalid result or exit code from the quote verifier"}
        r["pageMarks"] = (doc.get("page_boundaries") or {}).get("marker")
        return r
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return {"status": "error", "error": (p.stderr or p.stdout)[:200]}


def check(memo_text, sources, workdir, by_url=None, info=None):
    notes, quotes = parse_memo(memo_text, by_url, info)
    texts = {}
    check_one = run_verifier()

    def text_of(path):
        if path not in texts:
            try:
                texts[path] = Path(path).read_text(encoding="utf-8", errors="replace")
            except OSError:
                texts[path] = ""
        return texts[path]

    def could_hold(path, quote):
        """A cheap look before the verifier is asked: do four consecutive words of the quotation
        occur in this text at all? The verifier's search for a near miss takes half a minute on a
        whole bound volume, and the look in every other source ran it once per quotation per
        source (second live run, 2026-11-30: 96 quotations, 44 sources, no result after 25
        minutes). A quotation the source spells differently in every four-word run is not found
        this way; that is what 'not found' already means."""
        words = re.findall(r"[A-Za-z0-9]+", quote)
        if len(words) < 4:
            return True
        t = text_of(path)
        runs = [words[i:i + 4] for i in sorted({0, max(0, len(words) // 2 - 2), max(0, len(words) - 4)})]
        return any(re.search(r"[^A-Za-z0-9]+".join(map(re.escape, r)), t, re.I) for r in runs)
    # Each key's own links, from every note in the memo: a link is offered only to the cite it
    # follows, and on the key's first lookup, so a later note's link is not missed because the
    # key was first asked for (and cached) through a note that gave none.
    owned = {}
    for n in notes.values():
        for k, links in (n.get("urlsFor") or {}).items():
            have = owned.setdefault(k, [])
            have += [u for u in links if u not in have]
    rows = []
    for q in quotes:
        cand, pins, cited, pin_owners = [], [], [], set()
        pins_for = {}  # a source -> its own pins, when every footnote's pins could be placed
        for fid in q["notes"]:
            n = notes.get(fid)
            if n:
                cand += n["keys"]
                pins += n["pins"]
                if n["pins"]:
                    pin_owners.update(n["own"] or [None])
                    if pins_for is not None and n.get("pinsFor"):
                        for key, ranges in n["pinsFor"].items():
                            pins_for.setdefault(key, []).extend(ranges)
                    else:
                        pins_for = None
                cited.append("n.%s" % fid)
        # A cite written into the paragraph is a source only for a quotation with no footnote (a
        # table cell, a sentence with none): a paragraph names other cases as it goes ("In Alpha v.
        # Beta, 501 U.S. 11, the Court spoke. Later Beta v. Gamma said '...'"), and the words of a
        # quotation cited to Beta must not pass as verbatim because Alpha holds them. For a
        # quotation with a footnote, the paragraph's cites are looked in only in the last loop
        # below: words found there only are found_elsewhere when the footnote gave a source, and
        # found_uncited when it resolved to nothing (a brief or an article the run has no copy of).
        cand = list(dict.fromkeys(cand))
        footnoted = bool(q["notes"])
        later = [k for k in dict.fromkeys(q["inlineKeys"]) if k not in cand] if (cand or footnoted) else []
        if not cand and not footnoted:
            cand = list(dict.fromkeys(q["inlineKeys"]))
            # A pin elsewhere in the paragraph cannot rescue a wrong footnote.
            pins = list(q["inlinePins"])
            pin_owners.update(cand)
        row = {"quote": q["quote"], "opening": " ".join(q["quote"].split()[:9]), "citedTo": ", ".join(cited) or "(no footnote)",
               "sources": [show_key(k) for k in cand[:4]], "memoPins": ["%d" % a if a == b else "%d-%d" % (a, b) for a, b in pins],
               "status": "no_source", "page": None, "checkedAgainst": None, "pin": "not judged"}
        # Only an unambiguous pin may select among repeated occurrences.
        pin = row["memoPins"][0] if len(set(pins)) == 1 else None
        pending, pending_key, hit = None, None, None
        twice = [f for f in q["notes"] if (notes.get(f) or {}).get("duplicate")]
        if twice:
            row["footnoteWarning"] = "footnote %s is defined more than once; the first definition, the one a reader sees, was used" % ", ".join("[^%s]" % f for f in twice)
        missing = []
        for k in cand:
            src = sources.get(k, owned.get(k, ()))
            if not src["path"]:
                missing.append("%s (%s)" % (show_key(k), src["why"]))
                continue
            # A second or later candidate, or a very large text, is asked only if it could hold the words.
            if (k != cand[0] or os.path.getsize(src["path"]) > 400_000) and not could_hold(src["path"], q["quote"]):
                if row["status"] in ("no_source",):
                    row["status"] = "not_found"
                row["checkedAgainst"] = row.get("checkedAgainst") or against(k, src)
                continue
            own_pin = pin if pin_owners == {k} else None
            r = verify(src, q["quote"], workdir, check_one, own_pin)
            split = split_match(text_of(src["path"]), q["quote"]) if r.get("status") == "not_found" else None
            if split:
                # The page is the first half's, where the verifier finds it in one place only
                # (2027-01-01): a pointer to where to look, never a judgment of the pin, since the
                # match itself stays unproved. A first half that stands in more than one place
                # gives no page.
                first, several = split
                f = verify(src, first, workdir, check_one, own_pin)
                found = f.get("status") in ("verbatim", "normalized", "altered")
                once = found and not several and f.get("occurrences", 1) == 1
                r = {"status": "needs_review", "note": "a gap breaks the passage; check the original for omitted words",
                     "page": f.get("page") if once else None, "pageMarks": f.get("pageMarks") if once else None,
                     "warnings": [w if once or not w.startswith("multiple_matches") else w.split(" — ")[0]
                                  for w in (f.get("warnings") or [])] if found else [], "split": True}
            if r.get("status") in ("needs_review", "error"):
                # An OCR guess, a paragraph gap or a failed check cannot prove wording. Continue:
                # another cited source may supply a real match. A needs_review keeps the page the
                # verifier found and is judged against the memo's pin below (2027-01-01), and it
                # outranks an error from another source.
                this = dict(status=r["status"], checkedAgainst=against(k, src),
                            note=r.get("note") or r.get("ligatures") or r.get("error"))
                if r["status"] == "needs_review":
                    this.update(page=r.get("page"),
                                pageBasis=src["pages"] if r.get("pageMarks") != "none" else "no page marks in this text")
                    if str(src["origin"]).startswith("the run's own copy") and r.get("pageMarks") == "form-feed":
                        this.update(page=None, pageBasis="the run's copy has page breaks but no printed page numbers, so no page is reported")
                    if r.get("warnings"):
                        this["warnings"] = r["warnings"]
                    if r.get("split"):
                        this["_split"] = True
                if pending is None or (pending["status"] == "error" and this["status"] == "needs_review"):
                    pending, pending_key = this, k
                continue
            if row["status"] in ("no_source",):
                row["status"] = "not_found"
            if r.get("status") in ("verbatim", "normalized", "altered"):
                row.update(status=r["status"], page=r.get("page"), checkedAgainst=against(k, src),
                           pageBasis=src["pages"] if r.get("pageMarks") != "none" else "no page marks in this text")
                row.pop("hint", None)
                if r.get("warnings"):
                    row["warnings"] = r["warnings"]
                if r.get("note") or r.get("ligatures"):
                    row["note"] = r.get("note") or r.get("ligatures")
                # A copy the run kept that has page breaks but no printed page numbers may be a slip
                # opinion or a whole bound volume: counting its pages from the cite's first page
                # gave 392 for a passage on 192 (second live run). No page is better than that one.
                if str(src["origin"]).startswith("the run's own copy") and r.get("pageMarks") == "form-feed":
                    row.update(page=None, pageBasis="the run's copy has page breaks but no printed page numbers, so no page is reported")
                # Whose words: the opinion the quotation sits in, against what the memo says of it.
                sec = opinion_section(text_of(src["path"]), q["quote"])
                note_text = " ".join(notes[f]["text"] for f in q["notes"] if f in notes)
                says_separate = re.search(r"\([^()]*\b(dissenting|concurring)\b[^()]*\)", note_text, re.I)
                if sec and sec[0] == "both":
                    row["attribution"] = "check: the words appear both in the lead opinion and under %s" % sec[1]
                elif sec and sec[0] == "lead" and says_separate:
                    row["attribution"] = "differs: the footnote's parenthetical says '%s', and the words are in the lead opinion, before any separate opinion" % says_separate.group(0)[:60]
                elif sec and sec[0] != "lead" and not re.search(r"dissent|concurr", note_text + " " + (q.get("context") or ""), re.I):
                    row["attribution"] = "differs: the words are in a separate opinion (%s), and neither the sentence nor its footnote says so" % sec[1]
                elif sec:
                    row["attribution"] = "consistent"
                hit = k
                break
            row["hint"] = (r.get("hint") or {}).get("text") if isinstance(r.get("hint"), dict) else r.get("hint")
            row["checkedAgainst"] = against(k, src)
        # A possible match (needs_review) stands over NOT FOUND from another source; an error from
        # one source does not replace NOT FOUND from another (2027-01-01).
        if pending and (row["status"] == "no_source" or (row["status"] == "not_found" and pending["status"] == "needs_review")):
            row.update(pending)
            hit = pending_key if pending["status"] == "needs_review" else None
        row["missingSources"], row["_cand"], row["_later"] = missing, cand, later
        if row["status"] in ("verbatim", "normalized", "altered", "needs_review"):
            page, k = row["page"], hit
            if not isinstance(page, int):
                row["pin"] = "page unknown"
            elif not pins:
                row["pin"] = "no pin in the memo"
            elif row.get("_split"):
                # Only the first half of a passage across a page break was found: its page says
                # where to look, and the pin is not judged against it (2027-01-01 review).
                row["pin"] = SPLIT_PIN
            elif pin_owners != {k} and pins_for and pins_for.get(k):
                # Several sources, each with its own pin: judged against this source's pin alone.
                row["pin"] = "matches" if any(a <= page <= b for a, b in pins_for[k]) else "differs"
            elif pin_owners != {k}:
                row["pin"] = "pin not tied to this source"
            else:
                row["pin"] = "matches" if any(a <= page <= b for a, b in pins) else "differs"
        row.pop("_split", None)
        # A quotation's pin is a page. A range of five pages or more does not tell a reader where to look.
        if pins and min(b - a for a, b in pins) >= 4:
            row["pinWide"] = "%d-%d" % min(pins, key=lambda r: r[1] - r[0])
        rows.append(row)
    # A quotation not found in its own source, or with no citation attached (a table cell), is
    # looked for in the memo's other sources once all of them are in hand. Found there, the first
    # is found_elsewhere (cited to one source, in another); the second is found_uncited, since it
    # had no source of its own for the place found to differ from.
    # The paragraph's own cites (row "_later") are looked in first, fetched if need be, since they
    # may be in no other row's hands.
    for row in rows:
        cand, later = row.pop("_cand"), row.pop("_later")
        if row["status"] in ("not_found", "no_source") and not (row["status"] == "no_source" and cand):
            for k in later:
                if k not in sources.cache:
                    sources.get(k, owned.get(k, ()))
            for k, src in sorted(sources.cache.items(), key=lambda kv: kv[0] not in later):
                if src["path"] and k not in cand and could_hold(src["path"], row["quote"]):
                    r = verify(src, row["quote"], workdir, check_one)
                    if r.get("status") in ("verbatim", "normalized", "altered"):
                        row.update(status="found_elsewhere" if cand else "found_uncited", page=r.get("page"), tier=r["status"],
                                   checkedAgainst=against(k, src))
                        break
    return rows


# The quotations the addendum counts as checked: every one compared with a copy of a source,
# whatever the result ("needs_review" included). The summary's "checked" key is the same number.
NOT_CHECKED = ("no_source", "error")


def addendum(rows, today):
    def cell(s):
        return str(s if s not in (None, "", []) else "—").replace("|", "\\|").replace("\n", " ")

    names = {"needs_review": "Check the original", "verbatim": "Verbatim", "normalized": "Verbatim (typography only)", "altered": "Matches with the memo's marked changes",
             "found_elsewhere": "Found in a different source", "found_uncited": "Found in a source (no citation attached)", "not_found": "NOT FOUND", "no_source": "Not checked (no source)", "error": "Not checked (error)"}
    checked = [r for r in rows if r["status"] not in NOT_CHECKED]
    out = [ADDENDUM_TITLE + " (%s)" % today, "",
           "Done by script (`check_memo_quotes.py`) after the memo was saved; no model read the sources. Each quotation was "
           "searched for first in a copy of a source the script could attach by pattern to its footnote (or, with no footnote, to its paragraph), using the cite-check skill's deterministic verifier. "
           "'Verbatim' means the quoted words appear, word for word, in the text named in the 'Checked against' column; it does not establish "
           "that this is the source the memo attributes the words to, or whose words they are within it, so read the named source against the citation. "
           "Of %d quotations, %d were checked and %d could not be checked because a source or verification was unavailable." % (len(rows), len(checked), len(rows) - len(checked)),
           "", "A result of NOT FOUND is a prompt to look at the page, not proof of a misquotation. A page 'counted' from a local PDF "
           "is right only if the PDF begins on the report's first page. Paraphrases and the pins attached to them were not checked. "
           "Where a source's text has the headings of separate opinions, each quotation found in it was also placed in the opinion "
           "it sits in and compared with what the memo says of it.", "",
           "| Quotation (opening words) | Cited to | Result | Page found | Memo's pin | Pin | Checked against |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        result = [names.get(r["status"], r["status"])]
        if str(r.get("attribution", "")).startswith(("differs", "check")):
            result.append("WHOSE WORDS: " + r["attribution"].split(": ", 1)[-1])
        if r.get("note"):
            result.append(r["note"])
        result.extend(r.get("warnings") or [])
        out.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            cell(r["opening"]), cell("; ".join([r["citedTo"]] + r["sources"][:1])),
            cell("; ".join(result)), cell(r["page"]),
            cell(", ".join(r["memoPins"][:4])), cell(r["pin"]), cell(r["checkedAgainst"] or "; ".join(r["missingSources"][:2]))))
    return "\n".join(out) + "\n"


_PRODUCTION_MARK = re.compile(rb"\r?\n---\r?\n\r?\nProduction details")


def append_addendum(raw: bytes, block: str) -> bytes:
    """The memo's bytes with the addendum put in before its last Production details block, or at
    the end when it has none. Only the block's bytes are added: it is UTF-8 with LF line endings on
    every system, and every byte of the memo is kept as it was on disk. The insertion point is the
    line ending before '---'; a CRLF there counts as one line ending, so the block goes in before
    its CR. Trailing LF bytes before that point are trimmed and two put back, as before 1.6.54;
    a CR is never trimmed, so with CRLF endings the trim takes at most the LF of the last CRLF and
    puts it back. For an LF memo the result is byte for byte what earlier versions wrote on Linux."""
    data = block.encode("utf-8")
    found = list(_PRODUCTION_MARK.finditer(raw))
    if not found:
        return raw.rstrip(b"\n") + b"\n\n" + data
    at = found[-1].start()
    return raw[:at].rstrip(b"\n") + b"\n\n" + data + raw[at:]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("memo")
    ap.add_argument("--sources", action="append", default=[], help="folder of local case PDFs or text files (repeatable)")
    ap.add_argument("--fetch", action="store_true", help="fetch a public copy when there is no local one")
    ap.add_argument("--append", action="store_true", help="write the results into the memo as an addendum")
    ap.add_argument("--run-output", default="", help="the workflow's <output-file>: check against the text files the run's own readers kept (its sourceTexts)")
    ap.add_argument("--manifest", default="", help="a JSON file listing sources as [{citation, url, file}], checked like --run-output")
    ap.add_argument("--workdir", default="", help="folder for extracted source text")
    ap.add_argument("--compact", action="store_true", help="print counts and exceptions without repeating the full table")
    ap.add_argument("--verifier", default=str(VERIFIER), help="path to verify_quotes.py")
    a = ap.parse_args(argv)

    globals()["VERIFIER"] = Path(a.verifier)
    memo = Path(a.memo).expanduser()
    try:
        raw = memo.read_bytes()
    except OSError as e:
        print(json.dumps({"ok": False, "error": "cannot read the memo: %s" % e}))
        return 2
    # The check reads the memo as read_text did (universal newlines: CRLF and lone CR become LF);
    # --append below works on the raw bytes, so the memo's own line endings are never rewritten.
    text = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8").read()
    if not Path(a.verifier).exists():
        print(json.dumps({"ok": False, "error": "verify_quotes.py not found at %s (pass --verifier)" % a.verifier}))
        return 2
    if a.append and ADDENDUM_TITLE in text:
        print(json.dumps({"ok": False, "error": "the memo already has a quotation-check addendum; remove it first to run again with --append"}))
        return 2
    workdir = a.workdir or tempfile.mkdtemp(prefix="memo-quotes-")
    Path(workdir).mkdir(parents=True, exist_ok=True)
    entries, run_note = [], None
    if a.run_output:
        try:
            sys.path.insert(0, str(HERE))
            import save_memo  # noqa: E402  (same folder)

            result = save_memo.find_result(json.loads(Path(a.run_output).expanduser().read_text(encoding="utf-8")))
            entries += list((result or {}).get("sourceTexts") or [])
        except (OSError, ValueError) as e:
            run_note = "could not read --run-output (%s); checked without the run's own copies" % str(e)[:80]
    if a.manifest:
        try:
            entries += list(json.loads(Path(a.manifest).expanduser().read_text(encoding="utf-8")))
        except (OSError, ValueError) as e:
            run_note = "could not read --manifest (%s)" % str(e)[:80]
    run_files, by_url = load_run_sources(entries)
    sources = Sources(a.sources, a.fetch, workdir, run_files)
    info = {}
    rows = check(text, sources, workdir, by_url, info)

    appended = False
    if a.append:
        memo.write_bytes(append_addendum(raw, addendum(rows, datetime.date.today().isoformat())))
        appended = True

    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    brief = lambda r: {k: r.get(k) for k in ("opening", "citedTo", "sources", "status", "page", "memoPins", "pin", "pinWide", "attribution", "checkedAgainst", "note", "hint", "footnoteWarning", "warnings") if r.get(k) not in (None, [], "")}
    print(json.dumps({
        "ok": True, "memo": str(memo), "quotations": len(rows), "counts": counts,
        # The addendum's own "were checked" count (needs_review included; no_source and error not).
        "checked": sum(r["status"] not in NOT_CHECKED for r in rows),
        "appended": appended, "workdir": str(workdir),
        "pinDiffers": [brief(r) for r in rows if r["pin"] == "differs"],
        "notFound": [brief(r) for r in rows if r["status"] == "not_found"],
        "foundElsewhere": [brief(r) for r in rows if r["status"] == "found_elsewhere"],
        "foundUncited": [brief(r) for r in rows if r["status"] == "found_uncited"],
        "attributionDiffers": [brief(r) for r in rows if str(r.get("attribution", "")).startswith("differs")],
        "attributionCheck": [brief(r) for r in rows if str(r.get("attribution", "")).startswith("check")],
        "pinTooWide": [brief(r) for r in rows if r.get("pinWide")],
        "duplicateFootnotes": info.get("duplicateFootnotes") or [],
        "runSources": {"listed": len(entries), "usable": len(set(run_files.values())), "note": run_note},
        "noSource": sorted({m for r in rows if r["status"] == "no_source" for m in (r["missingSources"] or ["(no citation attached to the quotation)"])}),
        "sources": [{"cite": show_key(k), "origin": s["origin"], "pages": s["pages"], "named": s.get("named")} for k, s in sources.cache.items() if s["path"]],
        "needsReview": [brief(r) for r in rows if r["status"] in ("needs_review", "error", "no_source") or r.get("warnings")
                        or r.get("footnoteWarning") or r["pin"] in ("no pin in the memo", "page unknown", "pin not tied to this source")],
        **({} if a.compact else {"rows": [brief(r) for r in rows]}),
    }, ensure_ascii=False, indent=None if a.compact else 1))
    return 0


if __name__ == "__main__":
    # python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
    import os
    import sys
    _here = os.path.dirname(os.path.realpath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    use_utf8()
    sys.exit(main())

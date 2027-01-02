#!/usr/bin/env python3
"""Deterministic screening aids, not citation-form lint or final source resolution.

Adapted from the Claude implementation; the lead confirms each field on the
Codex citation unit. Unknown prose is retained rather than silently discarded.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

# python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
_here = os.path.dirname(os.path.realpath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)

from extract_cites import PAGE_LOCATORS, CASE_CITE, normalize as _clean

from citation_clauses import (clause_spans, internal_reference, outer_supras, outside,
                              signal_of, split_clauses, supra_pin)
from supra import LEADING_ID
from md_render import render_inline

_PAREN = re.compile(r"\([^()]*\)")
# A journal token may carry several periods ("L.J.", "B.C."); see the Claude-side
# citation_ledger.py note (2026-10-26) — the one-period token missed every Yale L.J. cite.
JOURNAL = re.compile(r"\b(\d{1,4})\s+((?:[A-Z][A-Za-z'&]*(?:\.[A-Za-z'&]+)*\.?\s+){1,7}?)(\d{1,5})\b")

def _strip_parens(s):
    prev = None
    while prev != s:
        prev, s = s, _PAREN.sub(" ", s)
    return s


_PIN_TAIL = PAGE_LOCATORS.tail
SHORT_CASE = PAGE_LOCATORS.short
SECTION_PIN = re.compile(r"§§?\s*[\w.\-–]+(?:\([\w]+\))*")
RULE_PIN = re.compile(r"\bR\.\s+(?:[A-Z][a-z]*\.\s+)*(\d+[A-Za-z]?(?:\([\w]+\))*)")
USC_PIN = re.compile(r"U\.\s?S\.\s?C\.\s+(\d+[A-Za-z]?(?:[\-–]\d+)?(?:\([\w]+\))*)")
STATUTE = re.compile(r"U\.\s?S\.\s?C\.|C\.\s?F\.\s?R\.|§|Fed\.\s+R\.|\bR\.\s+\d")
PARA_PIN = re.compile(r"¶¶?\s*\d+(?:\s*[–-]\s*\d+)?")
BOOK_PIN = re.compile(r"(?<!No\.)(?<!no\.)(?<!Vol\.)(?<!vol\.)\s" + _PIN_TAIL + r"\s*\((?=[^()]*\d{4}\))")


def _locator(clause, kind):
    """Return the printed locator and the parallel citation, if it supplies the page."""
    outer = _strip_parens(clause)
    page, reporter = PAGE_LOCATORS.find(outer, kind)
    if page:
        return page, reporter
    return _other_locator(clause, kind, outer), ""


def locate(clause, kind):
    """Return the printed locator, or an empty string for whole-work support."""
    return _locator(clause, kind)[0]


def _other_locator(clause, kind, outer):
    if kind == "supra":
        page = supra_pin(clause, outer_supras(clause), _PIN_TAIL)
        if page:
            return page
    if kind == "case":
        for paren in parentheticals(clause):
            slip = re.match(r"\s*slip op\.,?\s+at\s+" + _PIN_TAIL, paren, re.I)
            if slip:
                return _clean(slip.group(1))
    if kind in {"statute", "rule"} or "§" in outer:
        m = SECTION_PIN.search(clause)
        if m: return _clean(m.group(0)).rstrip(".")
        m = RULE_PIN.search(clause) or USC_PIN.search(clause)
        return _clean(m.group(1)) if m else ""
    m = PARA_PIN.search(outer)
    if m:
        return _clean(m.group(0))
    if kind in {"article", "book"}:
        jm = JOURNAL.search(outer)
        if jm:
            m = re.compile(r",\s*" + _PIN_TAIL).match(outer, jm.end())
            return _clean(m.group(1)) if m else ""
    if kind == "book":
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
        if _YEAR_END.search(t) or CASE_CITE.search(t):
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


def kind_of(text):
    return _kind(render_inline(text), text)


def _kind(text, raw):
    outer = _strip_parens(text)
    if LEADING_ID.match(text): return "id"
    if internal_reference(text): return "internal"
    if outer_supras(text): return "supra"
    if CASE_CITE.search(outer) or SHORT_CASE.search(outer): return "case"
    if STATUTE.search(outer): return "statute"
    if re.search(r"\bv\.\s+.*\bNo\.\s*\d", outer): return "case"
    if re.search(r"https?://|www\.", raw): return "internet"
    if JOURNAL.search(outer): return "article"
    if re.search(r"\([^()]*\b\d{4}\)", text): return "book"
    return "text"


def screen_clause(text, kind=None, rendered=None):
    shown = render_inline(text) if rendered is None else rendered
    kind = kind or _kind(shown, text)
    refs = outer_supras(shown)
    pin, pin_cite = _locator(shown, "supra" if refs else kind)
    row = {"draft_citation_text": text, "rendered": shown, "kind_hint": kind, "signal": signal_of(text),
           "pincite": pin, **({"pincite_citation": pin_cite} if pin_cite else {}), "parenthetical": proposition_parenthetical(shown),
           "opinion_note": opinion_note(shown)}
    if refs:
        row["xref_notes"] = [n for r in refs for n in r["notes"]]
        if len(refs) == 1 and refs[0]["name"]:
            row["xref_name"] = refs[0]["name"]
    return row


def reviewed_pin_citation(unit, units):
    """A reviewed bare Id. may already carry its antecedent's page."""
    if not unit.get("pincite"):
        return ""
    pin = str(unit["pincite"])
    seen = set()
    while unit.get("xref_status") == "resolved" and unit.get("antecedent_unit_id"):
        own = screen_clause(unit.get("draft_citation_text", ""))
        if own["kind_hint"] != "id" or own["pincite"]:
            break
        target = unit["antecedent_unit_id"]
        prior = units.get(target)
        if target in seen or not prior or prior.get("source_id") != unit.get("source_id"):
            return ""
        if prior.get("pincite") and str(prior["pincite"]) != pin:
            return ""
        seen.add(target)
        unit = prior
    hint = screen_clause(unit.get("draft_citation_text") or "")
    if hint["pincite"] == pin and str(unit.get("pincite")) == pin:
        return hint.get("pincite_citation", "")
    return ""


def prose_clauses(text):
    """Retain standalone prose and introductions such as 'For the contrary view'."""
    result = []
    for clause in split_clauses(text):
        if kind_of(clause) == 'text':
            result.append(clause)
            continue
        for match in re.finditer(r"\b(?:see(?:,?\s+e\.g\.,?|\s+also|\s+generally)?|but\s+(?:see|cf\.)|cf\.|compare|accord|contra)\s+", clause, re.I):
            prefix = clause[:match.start()].strip()
            if prefix and outside(clause, match.start()) and not CASE_CITE.search(prefix):
                result.append(prefix)
                break
    return result


def screen_extraction(data):
    rows = []
    for note in data.get("footnotes", []):
        for span in clause_spans(note["text"], markdown=data.get("input_format", "md") in {"md", "markdown"}):
            rows.append({"screen_id": f"C{len(rows)+1}", "footnote_number": note.get("number"),
                         "start": span["start"], "end": span["end"],
                         "note_id": note.get("note_id"), "anchor": note.get("anchor"),
                         **screen_clause(span["text"], rendered=span["rendered"])})
    return rows


if __name__ == "__main__":
    from utf8_stdio import use_utf8
    use_utf8()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extraction", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in screen_extraction(json.loads(args.extraction.read_text(encoding="utf-8"))))
    if args.output: args.output.write_text(text, encoding="utf-8")
    else: print(text, end="")

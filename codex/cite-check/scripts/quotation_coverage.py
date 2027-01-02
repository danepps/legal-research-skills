"""Build occurrence evidence from the prepared inventory and assigned-source receipts."""
from collections import defaultdict
import hashlib
import re

from quote_evidence import words
from support_screen import reviewed_pin_citation

WORD_VERDICTS = {"mismatch", "not_found_in_sources", "quote_mismatch", "not_found_in_sources_checked"}
MISSED_WORD_VERDICTS = WORD_VERDICTS | {"misattributed"}
PAGE_CONVENTIONS = {"printed_page", "star_or_header_precedes", "footer_follows"}
PAGINATION_CONVENTIONS = PAGE_CONVENTIONS | {"paragraph_number", "section_number", "unpaginated", "unknown"}


def confirmed_pin(verdict: dict, pin: object, reporter: str = "") -> bool:
    """Direct inspection must identify the reporter when the pin is on a parallel."""
    record = verdict.get("pincite_verification")
    if not isinstance(record, dict) or record.get("confirmed") is not True:
        return False
    if reporter and record.get("pincite_citation") != reporter:
        return False
    conventions = PAGE_CONVENTIONS if reporter else PAGINATION_CONVENTIONS - {"unknown", "unpaginated"}
    return (str(record.get("pincite", "")) == str(pin)
            and record.get("pagination_convention") in conventions
            and all(isinstance(record.get(k), str) and record[k].strip()
                    for k in ("evidence_location", "evidence")))


def text_hash(text):
    value = words(text)
    return hashlib.sha256(value.encode()).hexdigest() if value else ""


def place_of(row):
    note = row.get("footnote_number")
    if note is not None:
        return {"footnote": note}
    if row.get("note_id"):
        return {"footnote": None, "location": row["note_id"]}
    if row.get("paragraph_number"):
        return {"footnote": None, "location": f"¶{row['paragraph_number']}"}
    return {"footnote": None}


def usable_pages(source):
    local = source.get("source_origin") == "local_folder" or bool(source.get("local_copy"))
    return not local or ((source.get("local_copy") or {}).get("version", {}).get("pinciteEligible") is True
                         and source.get("pagination_convention") not in {None, "", "unknown", "unpaginated"})


def collect(prepared, checks, units, sources, verdicts):
    by_quote = defaultdict(list)
    for check in checks:
        by_quote[check.get("prepared_unit_id")].append(check)
    occurrences, verified, units_quotes = [], [], defaultdict(list)
    missed_quotes = defaultdict(set)
    known = {row.get("prepared_unit_id") for row in prepared or []}
    complete = prepared is not None and by_quote.keys() <= known and len(known) == len(prepared or [])
    for row in prepared or []:
        receipts = by_quote[row["prepared_unit_id"]]
        assigned_units = {c.get("unit_id") for c in receipts}
        unit = units.get(next(iter(assigned_units))) if len(assigned_units) == 1 else None
        source = sources.get(unit.get("source_id")) if unit else None
        assigned = [c for c in receipts if unit and c.get("source_id") == unit.get("source_id")]
        quote = row.get("quote") or ""
        if (not source or not source.get("canonical_citation") or unit.get("xref_status") == "unresolved"
                or not text_hash(quote) or len(assigned) != 1):
            complete = False
            continue
        check = assigned[0]
        if check.get("quote") != quote:
            complete = False
            continue
        verdict = verdicts.get(unit["unit_id"], {})
        pin = str(unit.get("pincite") or "")
        occ = dict(unit=row["prepared_unit_id"], source=source["canonical_citation"], pin=pin, quoteHash=text_hash(quote),
                   **place_of(row if any(row.get(k) for k in ("footnote_number", "paragraph_number", "note_id")) else unit))
        if occ["footnote"] is None and not occ.get("location"):
            complete = False
        occurrences.append(occ)
        matched = (source.get("status") == "retrieved" and check.get("status") in {"verbatim", "normalized", "altered"}
                   and (check["status"] != "altered" or check.get("alteration_reviewed") is True)
                   and not check.get("requires_judgment"))
        judgment = "not_judged"
        pages_ok = usable_pages(source)
        reporter = reviewed_pin_citation(unit, units)
        if reporter:
            # A match or miss in the primary reporter cannot settle this page.
            if (matched and pages_ok and verdict.get("status") == "verified"
                    and verdict.get("category") not in {"pincite_error", "pincite_off"}
                    and confirmed_pin(verdict, pin, reporter)):
                judgment = "confirmed"
        elif matched and pin and pages_ok and str(check.get("pincite") or "") == pin:
            if (check.get("pinJudgment") == "confirmed" and check.get("pincite_ok") is True
                    and verdict.get("status") == "verified"
                    and verdict.get("category") not in {"pincite_error", "pincite_off"}):
                judgment = "confirmed"
            elif (check.get("pinJudgment") == "elsewhere" and check.get("pincite_ok") is False
                  and check.get("pinFoundAt")):
                judgment = "elsewhere"
        verified.append(dict(occ, judgment=judgment,
                             **({"foundAt": check["pinFoundAt"]} if judgment == "elsewhere" and check.get("pinFoundAt") else {})))
        assessed = matched and verdict.get("status") in {"verified", "mismatch"}
        if (source.get("status") == "retrieved" and check.get("status") == "not_found"
                and verdict.get("status") == "mismatch" and verdict.get("category") in MISSED_WORD_VERDICTS):
            missed_quotes[unit["unit_id"]].add(occ["unit"])
        units_quotes[unit["unit_id"]].append(dict(occ, quote=quote, assessed=assessed,
                                                  matched=matched and verdict.get("status") == "verified",
                                                  judgment=judgment))
    # A search miss needs a judgment about these words. One unit verdict cannot
    # establish coverage for every missed quotation attached to that citation.
    for uid, missed in missed_quotes.items():
        judged = named_quote(verdicts[uid].get("evidence") or "", units_quotes[uid])
        if judged and judged["unit"] in missed:
            judged["assessed"] = True
    return occurrences if complete else None, verified, units_quotes


MARKS = [r'“([^“”\n]+)”', r'„([^„“”\n]+)[“”]', r'«([^«»\n]+)»', r'"([^"\n]+)"',
         r"(?<!\w)‘((?:[^‘’\n]|’(?=\w))+)’(?!\w)", r"(?<!\w)'((?:[^'\n]|(?<=\w)'(?=\w))+)'(?!\w)"]


def named_quote(line, candidates):
    """Quoted words restrict the choice before any stated page can break a tie."""
    spans = []
    def record(match):
        spans.append(words(match[1]))
        return " "
    rest = line
    for pattern in MARKS:
        rest = re.sub(pattern, record, rest)
    if re.search(r'''[“”„«»"‘]|(?<!\w)'|'(?!\w)|(?<!\w)’|’(?!\w)''', rest):
        return None
    pool = candidates
    for span in spans:
        pool = [r for r in pool if span and f" {span} " in f" {words(r['quote'])} "]
    if not spans and len(pool) > 1:
        line_words = words(rest).split()
        phrases = {" ".join(line_words[i:i+4]) for i in range(len(line_words)-3)}
        mentioned = [r for r in pool if any(f" {p} " in f" {words(r['quote'])} " for p in phrases)]
        if mentioned:
            pool = mentioned
    if not pool and len(spans) == 1 and spans[0]:
        # A correction may quote the source's spelling instead of the draft's.
        # Bind it only to a uniquely stated page, never to an unrelated number.
        pages = re.findall(r"\b(?:page|pincite|pin|at|p\.)\s*(\d+)\b", rest, re.I)
        on_page = [row for row in candidates if row["pin"] in pages]
        return on_page[0] if len(on_page) == 1 else None
    if len(pool) == 1:
        if not spans and re.search(r"\b(?:pin(?:cite)?|page|p\.)", rest, re.I):
            numbers = set(re.findall(r"\d+", rest))
            if not numbers or pool[0]["pin"] not in numbers:
                return None
        return pool[0]
    pins = set(re.findall(r"\d+", rest))
    pool = [r for r in pool if r["pin"] in pins]
    return pool[0] if len(pool) == 1 else None

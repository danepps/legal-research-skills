#!/usr/bin/env python3
"""Assemble quote-verification work units for the /cite-check pipeline.

Reads extract_cites.py's JSON and produces, for EVERY quotation (body and
footnote), a self-contained unit carrying the context a resolver needs to pair
the quote with the SPECIFIC source it hangs on — the practice run's five false
findings all traced to a resolver that lacked this context (DESIGN.md, lessons
4/4b/4c):

  * the quote's home footnote in FULL (never truncated);
  * for body quotes, the full surrounding body sentence (framing context);
  * the preceding non-empty footnotes (to walk a bare "Id." chain back to its
    antecedent — which may be a CASE two notes up);
  * the full text of every "supra note N" the home note redirects through;
  * a deterministic syllabus hint (a U.S. Reports pincite equal to the cite's
    first page is a syllabus page — CourtListener carries no syllabus text);
  * block_quote / quote_marks / footnotes_in_quote passed through from the
    extractor when present, so the verifier knows the quote's shape.

Duplicate (footnote, quote) pairs collapse to one unit (`also_in` names the
other location); unit ids are issued after the collapse.

This is all deterministic (zero model tokens). The workflow's segment/resolve
agents consume these units; grouping quotes onto their unique source (so a
source cited 30 times is fetched once) happens after resolution.

Usage:
    python3 prepare_units.py <extract.json> [units.json]
    python3 prepare_units.py <extract.json> --ids START END   # print a slice
    python3 prepare_units.py <extract.json> --footnotes 45-80 [3 7,12-20 ...]

--footnotes prints {"unit_ids": [...], "footnotes": [...], "missing": [...], "last_footnote": N}:
the quote units in
the chosen notes, the chosen notes the draft has (numbers), and the chosen numbers it does not
have (strings, "99" or "14-20"), which are never checked and never listed as checked; and the
draft's highest footnote number (0 with no notes), which is above its count of notes when a
Markdown draft refers to a note it never defines. It exits 0
when at least one chosen note exists (naming any missing ones on stderr), 1 with a plain message
(also in the printed object's "error") when none does, and 2 on a selection it cannot read.
"""
import json
import re
import sys

ANTECEDENT_DEPTH = 3  # preceding non-empty notes carried for Id.-chain walking
MAX_ID_WALK = 40      # ...and further back while those notes are themselves "Id."
US_PINCITE = re.compile(r"\b(\d+)\s+U\.\s?S\.\s+(\d+),\s*(\d+)")


def preceding_notes(notes, num, depth=ANTECEDENT_DEPTH, max_walk=MAX_ID_WALK):
    """Full text of the non-empty footnotes before `num`: at least `depth` of
    them, and further back while the last one carried is itself an "Id." note,
    until the first non-Id. note (the real antecedent) is included — a chain
    of four "Id. at N" notes used to come back with no antecedent at all.
    Bounded at `max_walk` notes."""
    out = {}
    n = num - 1
    walked = 0
    while n >= 1 and walked < max_walk:
        v = notes.get(str(n))
        n -= 1
        walked += 1
        if not (v and v.get("text", "").strip(". ").strip()):
            continue
        out[str(n + 1)] = v["text"]
        if len(out) >= depth and not v.get("leading_id"):
            break
    return out


def supra_targets(notes, home, antecedents):
    """{N: full text of note N} for every supra note referenced by the home note
    OR by any antecedent note in the Id.-chain. The second case is essential:
    an "Id. at 522" whose antecedent reads "Nelson, supra note 19" only resolves
    if note 19's text is on hand (DESIGN.md lesson 4c-ii). Antecedent notes
    already carried are not duplicated here."""
    out = {}
    sources = [home] + [notes.get(k, {}) for k in antecedents]
    for src in sources:
        for s in src.get("supra", []) if src else []:
            n = str(s["note"])
            if n in antecedents:
                continue
            tgt = notes.get(n)
            if tgt:
                out[n] = tgt["text"]
    return out


def syllabus_hint(text):
    """True if the note carries a U.S. Reports cite whose pincite equals its
    first page (i.e. the syllabus page, e.g. '536 U.S. 181, 181')."""
    for m in US_PINCITE.finditer(text):
        if m.group(2) == m.group(3):
            return True
    return False


def build_units(data):
    notes = data["footnotes"]
    units = []
    uid = 0
    def add(q, loc):
        nonlocal uid
        num = q.get("footnote")
        home = notes.get(str(num), {}) if num else {}
        ante = preceding_notes(notes, num) if num else {}
        units.append({
            "id": uid,
            "loc": loc,
            "footnote": num,
            # how the extractor paired a body quote with its note: sentence-after /
            # sentence-before are solid; paragraph-after / paragraph-before are a
            # guess (no marker in the quote's own sentence); None = no marker at all
            "footnote_basis": q.get("footnote_basis") if loc == "body" else "footnote-text",
            "quote": q["quote"],
            "sentence": q.get("sentence", "") if loc == "body" else "",
            "home_note": home.get("text", ""),
            "leading_id": home.get("leading_id", False),
            "antecedents": ante,
            "supra_targets": supra_targets(notes, home, ante) if home else {},
            "syllabus_hint": syllabus_hint(home.get("text", "")),
            "block_quote": bool(q.get("block_quote")),
            **{k: q[k] for k in ('quote_span', 'footnote_markers', 'attribution_review_required')
               if k in q},
            "quote_marks": q.get("quote_marks", "double"),
            "footnotes_in_quote": q.get("footnotes_in_quote", []),
        })
        uid += 1

    for q in data.get("body_quotes", []):
        add(q, "body")
    for q in data.get("footnote_quotes", []):
        add(q, "footnote")
    # Dedupe: the same quotation pinned to the same note (typically a body quote
    # repeated in its footnote's parenthetical) is ONE verification unit; the
    # first occurrence (body first) keeps `loc`, and `also_in` lists the rest.
    seen, deduped = {}, []
    for u in units:
        key = (u["footnote"], u["quote"])
        if key in seen:
            seen[key].setdefault("also_in", []).append(u["loc"])
            if u.get("attribution_review_required"):
                seen[key]["attribution_review_required"] = True
            continue
        seen[key] = u
        deduped.append(u)
    for i, u in enumerate(deduped):
        u["id"] = i
    return deduped


SELECTION_TOKEN = re.compile(r"^(\d+)(?:\s*[-–—]\s*(\d+))?$")


def parse_selection(tokens):
    """[(lo, hi), ...] from '45-80', '3', '7,12-20' or '45–80' (an en dash), in the order given.
    Ranges are kept as pairs and never expanded, so '1-9223372036854775807' costs nothing."""
    spans = []
    for tok in tokens:
        for part in str(tok).split(","):
            part = part.strip()
            if not part:
                continue
            m = SELECTION_TOKEN.match(part)
            if not m:
                raise ValueError("%r is not a footnote number or a range such as 45-80" % part)
            lo = int(m.group(1))
            hi = int(m.group(2)) if m.group(2) else lo
            if lo < 1 or hi < lo:
                raise ValueError("%r is not a footnote number or a range such as 45-80 (numbers start at 1, low to high)" % part)
            spans.append((lo, hi))
    if not spans:
        raise ValueError("no footnote numbers given (for example --footnotes 45-80 or --footnotes 3 7 12-20)")
    return spans


def compress(nums):
    """Sorted ints -> ['3', '7-12', '99'] (runs of consecutive numbers as ranges)."""
    out, run = [], []
    for n in sorted(set(nums)):
        if run and n == run[-1] + 1:
            run.append(n)
            continue
        if run:
            out.append(str(run[0]) if len(run) == 1 else "%d-%d" % (run[0], run[-1]))
        run = [n]
    if run:
        out.append(str(run[0]) if len(run) == 1 else "%d-%d" % (run[0], run[-1]))
    return out


def settle_selection(spans, have):
    """(chosen, missing): the requested notes the draft has, as a sorted list of numbers, and the
    requested numbers it does not have, as compact strings ('14-20', '99'). `have` is the draft's
    own footnote numbers, sorted. A range is intersected with them and never enumerated, so the
    part of a range past the last note is reported as one span."""
    chosen = set()
    gaps = []  # (lo, hi) spans of requested numbers the draft lacks
    for lo, hi in spans:
        inside = [n for n in have if lo <= n <= hi]
        chosen.update(inside)
        prev = lo - 1
        for n in inside:
            if n > prev + 1:
                gaps.append((prev + 1, n - 1))
            prev = n
        if prev < hi:
            gaps.append((prev + 1, hi))
    # Merge overlapping or touching gaps (from overlapping requests). No gap holds a note the
    # draft has, since each was cut against the whole list.
    gaps.sort()
    merged = []
    for lo, hi in gaps:
        if merged and lo <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    missing = [str(lo) if lo == hi else "%d-%d" % (lo, hi) for lo, hi in merged]
    return sorted(chosen), missing


def notes_phrase(missing):
    """'footnote 99', 'footnotes 14-20, 99'."""
    single = len(missing) == 1 and "-" not in missing[0]
    return "footnote%s %s" % ("" if single else "s", ", ".join(missing))


def count_phrase(n):
    return "%d footnote%s" % (n, "" if n == 1 else "s")


def no_note_message(missing, have_count):
    if not have_count:
        return ("This draft has no numbered footnotes, so the footnotes chosen cannot be checked. "
                "Run the cite-check on the whole draft instead.")
    return ("This draft has no %s; it has %s. None of the chosen footnotes is in the draft, so "
            "there is nothing to check: choose footnotes the draft has."
            % (notes_phrase(missing), count_phrase(have_count)))


def main(argv):
    if not argv:
        print("usage: prepare_units.py <extract.json> [units.json | --ids A B]",
              file=sys.stderr)
        return 2
    data = json.load(open(argv[0], encoding="utf-8"))
    units = build_units(data)
    out = {
        "draft": data.get("source"),
        "unit_count": len(units),
        "case_cites": data.get("unique_case_cites", []),
        "supra_problems": data.get("supra_problem_candidates", []),
        "units": units,
    }

    if len(argv) >= 2 and argv[1] == "--ids":
        a = int(argv[2]) if len(argv) > 2 else 0
        b = int(argv[3]) if len(argv) > 3 else len(units)
        slice_ = [u for u in units if a <= u["id"] < b]
        print(json.dumps(slice_, ensure_ascii=False, indent=1))
        return 0

    if len(argv) >= 2 and argv[1] == "--pick":
        want = {int(x) for x in argv[2:]}
        slice_ = [u for u in units if u["id"] in want]
        print(json.dumps(slice_, ensure_ascii=False, indent=1))
        return 0

    if len(argv) >= 2 and argv[1] == "--footnotes":
        # Ranges "lo-hi" and single numbers -> the unit ids of the chosen notes, settled against the
        # draft's own footnote numbers (1.6.48, ticket SK1). It used to print every requested
        # number back as `footnotes`, notes the draft does not have included, and the workflow
        # recorded that list as the notes checked: a 13-note draft asked for note 99 came back
        # "complete" with footnotesChecked [99]. Now `footnotes` holds only notes the draft has,
        # `missing` lists the rest (in the same range notation, so a range is never expanded past
        # the draft), and a request that names no note the draft has exits 1.
        try:
            wanted = parse_selection(argv[2:])
        except ValueError as e:
            print("prepare_units.py --footnotes: %s" % e, file=sys.stderr)
            return 2
        have = sorted(int(k) for k in data.get("footnotes", {}) if str(k).isdigit())
        chosen, missing = settle_selection(wanted, have)
        ids = [u["id"] for u in units if u.get("footnote") in set(chosen)]
        out = {"unit_ids": ids, "footnotes": chosen, "missing": missing,
               "last_footnote": have[-1] if have else 0}
        if not chosen:
            out["error"] = no_note_message(missing, len(have))
            print(json.dumps(out, indent=1))
            print(out["error"], file=sys.stderr)
            return 1
        print(json.dumps(out, indent=1))
        if missing:
            print("This draft has no %s; it has %s. Only the footnotes it has are selected."
                  % (notes_phrase(missing), count_phrase(len(have))), file=sys.stderr)
        return 0

    payload = json.dumps(out, ensure_ascii=False, indent=1)
    if len(argv) >= 2:
        with open(argv[1], "w", encoding="utf-8") as f:
            f.write(payload)
        print(json.dumps({"unit_count": len(units),
                          "case_cites": len(out["case_cites"]),
                          "supra_problems": len(out["supra_problems"]),
                          # id -> footnote for every unit, so the workflow can label
                          # findings deterministically (pass as `unitNotes`)
                          "unit_notes": [[u["id"], u.get("footnote")] for u in units]},
                         indent=2))
    else:
        print(payload)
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
    sys.exit(main(sys.argv[1:]))

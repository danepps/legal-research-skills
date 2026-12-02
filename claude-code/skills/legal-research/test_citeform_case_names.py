"""Where a footnote case name sits (citation clause or textual sentence), and the
typeface the checkers expect there. Added 2026-12-02: a cite-check report told an
author to italicize full cites that the classifier had filed as textual sentences
(a cite right after a quotation, "Compare … with", ", see", "(discussing", "aff'd,"),
which a draft-wide convention row then asked the author to italicize.

Run: python3 test_citeform_case_names.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from citeform import CASE_NAME_FMT, case_name_typeface, classify_case_name  # noqa: E402

FAILS = []


def check(cond, msg):
    print(("ok    " if cond else "FAIL  ") + msg)
    if not cond:
        FAILS.append(msg)


def kinds(text):
    out = []
    for m in CASE_NAME_FMT.finditer(text):
        kind, ns = classify_case_name(text, m.start(1), m.end(1))
        out.append((kind, text[ns:m.end(1)]))
    return out


CITATION_CLAUSES = [
    "See Knowlton v. Moore, 178 U.S. 41, 106 (1900).",
    "“The power to tax involves the power to destroy.” McCulloch v. Maryland, 17 U.S. (4 Wheat.) 316, 431 (1819).",
    "“Is that so?” McCulloch v. Maryland, 17 U.S. (4 Wheat.) 316 (1819).",
    "Compare Knowlton v. Moore, 178 U.S. 41 (1900), with Pollock v. Farmers’ Loan & Trust Co., 157 U.S. 429 (1895).",
    "For this reason, see Knowlton v. Moore, 178 U.S. 41 (1900).",
    "The tax stood, see, e.g., Knowlton v. Moore, 178 U.S. 41 (1900).",
    "Doe, supra note 2, at 5 (discussing Knowlton v. Moore, 178 U.S. 41 (1900)).",
    "Doe, supra note 2, at 5 (relying on Knowlton v. Moore, 178 U.S. 41 (1900)).",
    "Smith v. Jones, 1 F.3d 1 (2d Cir. 1990), aff'd, Smith v. Jones, 5 U.S. 1 (1991).",
    "Smith v. Jones, 1 F.3d 1 (2d Cir. 1990), rev’d sub nom. Smith v. Brown, 5 U.S. 1 (1991).",
    "See Knowlton v. Moore, 178 U.S. 41 (1900); see also Pollock v. Farmers’ Loan & Trust Co., 157 U.S. 429 (1895).",
    "See id. at 5 (citing Knowlton v. Moore, 178 U.S. 41 (1900)).",
]
for t in CITATION_CLAUSES:
    got = kinds(t)
    check(got and all(k in ("full", "short") for k, _ in got),
          "citation clause, roman: %s -> %s" % (t[:60], got))

TEXTUAL = [
    ("Flint relied on Veazie Bank v. Fenno, 75 U.S. 533 (1869).", "Veazie Bank v. Fenno"),
    ("In Knowlton v. Moore, 178 U.S. 41 (1900), the Court upheld the tax.", "Knowlton v. Moore"),
    ("Under Knowlton v. Moore, the tax stands.", "Knowlton v. Moore"),
    ("As the Court explained in Knowlton v. Moore, 178 U.S. 41 (1900), the tax stood.", "Knowlton v. Moore"),
]
for t, name in TEXTUAL:
    got = kinds(t)
    check(got == [("textual", name)], "textual sentence, italic: %s -> %s" % (t[:60], got))

# Full cites in a citation clause are roman: a draft that sets them roman draws
# no convention row and no candidate telling it to italicize them.
notes = {n: "Knowlton v. Moore, 178 U.S. at %d." % (100 + n) for n in range(1, 5)}
note_spans = {n: [] for n in notes}            # no italic runs: all roman
inv, conv, counts = case_name_typeface([], notes, {}, note_spans)
check(not inv, "roman citation-clause case names draw no candidates: %s" % inv)
check(not conv, "…and no convention row: %s" % conv)
check(counts["full"]["bluebook_wants"] == "roman" and counts["short"]["bluebook_wants"] == "italic",
      "full forms expected roman, short forms italic: %s" % counts)

print("\n%d failure(s)" % len(FAILS))
sys.exit(1 if FAILS else 0)

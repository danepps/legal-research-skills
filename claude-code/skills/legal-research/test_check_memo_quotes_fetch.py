#!/usr/bin/env python3
"""Checks for check_memo_quotes.py's --fetch branch (2026-12-10), offline: which links a footnote
gives to which cite, the order in which a cite's public copies are tried, and the preference for a
page that prints its cite. The network is stubbed: Sources._fetch_url and Sources._courtlistener
are replaced, and only the cite-check skill's verifier runs as a subprocess.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_memo_quotes as cmq  # noqa: E402  (same folder)

fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


class Stub(cmq.Sources):
    def __init__(self, workdir, pages, cl=None, down=()):
        super().__init__([], True, workdir)
        self.pages, self.cl, self.down, self.calls = pages, cl or {}, set(down), []

    def _fetch_url(self, url, out):
        self.calls.append((out.name.split("-web")[0], url))
        u = url.rstrip(".,;:")
        if u in self.down:
            raise OSError("down")
        if u not in self.pages:
            return False
        out.write_text(self.pages[u], encoding="utf-8")
        return True

    def _courtlistener(self, key, out):
        self.calls.append((key.replace(" ", "_"), "CL"))
        if key not in self.cl:
            return False
        out.write_text(self.cl[key], encoding="utf-8")
        return True


PAGE_A = "Alpha v. Beta, 500 F.3d 10 (2d Cir. 2007)\nThe statute is to be read as a whole, and its words taken in their ordinary sense.\n"
PAGE_C = "Gamma v. Delta, 510 F.3d 200 (2d Cir. 2007)\nA penal law is construed strictly, but not so as to defeat the plain intent.\n"
PAGE_SLIP = "SUPREME COURT. Syllabus.\nThe statute is to be read as a whole, and its words taken in their ordinary sense.\n"
PAGE_X = "Title 18. Whoever knowingly makes a false statement shall be fined.\n"
QA = "taken in their ordinary sense"
QC = "is construed strictly, but not so as to defeat the plain intent"
UA = "https://www.govinfo.gov/alpha"
UC = "https://www.govinfo.gov/gamma"
UX = "https://www.law.cornell.edu/uscode/text/18/1001"
UO = "https://www.govinfo.gov/other"
A = "*Alpha v. Beta*, 500 F.3d 10, 12 (2d Cir. 2007)"
C = "*Gamma v. Delta*, 510 F.3d 200, 205 (2d Cir. 2007)"
J = "https://supreme.justia.com/cases/federal/us/500/10/"
CAP = "https://static.case.law/us/500/html/0010-01.html"
PAGE_CAP = "Alpha v. Beta, 500 U.S. 10 (1991) <<pg. 11>> The statute is to be read as a whole, and its words taken in their ordinary sense.\n"
OK = ("verbatim", "normalized", "altered")


def memo(quotes, notes):
    """A title line, one paragraph that puts each quotation in double quotation marks followed by
    its marker, and the footnote lines."""
    par = " ".join('The court said "%s"[^%s].' % (q, n) for q, n in quotes)
    return "# Title\n\n" + par + "\n\n" + "\n".join(notes) + "\n"


def run(text, pages, cl=None, down=()):
    work = Path(tempfile.mkdtemp(prefix="cmq-fetch-"))
    stub = Stub(work, pages, cl, down)
    rows = cmq.check(text, stub, work)
    return rows, stub


def row_for(rows, marker):
    return [r for r in rows if r["citedTo"] == "n.%s" % marker][0]


def keys_called(stub, key):
    return [u for k, u in stub.calls if k == key]


print("1. the second source of a footnote")
rows, stub = run(memo([(QC, 1)], ["[^1]: %s, %s; %s." % (A, UA, C)]), {UA: PAGE_A}, {"510 f3d 200": PAGE_C})
r = row_for(rows, 1)
check(r["status"] in OK, "row 1 is ok (%s)" % r["status"])
check(r["checkedAgainst"] == "510 F.3d 200 — fetched: CourtListener API text", "row 1 checked against CourtListener (%s)" % r["checkedAgainst"])
check(not [u for u in keys_called(stub, "510_f3d_200") if u.startswith(UA)], "510 F.3d 200 is never offered A's link (%s)" % stub.calls)

print("2. a later footnote is not poisoned, and a later link reaches an earlier quotation")
rows, stub = run(memo([(QC, 1), ("not so as to defeat the plain intent", 2)], ["[^1]: %s, %s; %s." % (A, UA, C), "[^2]: %s, %s." % (C, UC)]),
                 {UA: PAGE_A, UC: PAGE_C})
for n in (1, 2):
    r = row_for(rows, n)
    check(r["status"] in OK, "row %d is ok (%s)" % (n, r["status"]))
    check(r["checkedAgainst"] == "510 F.3d 200 — fetched: https://www.govinfo.gov/gamma", "row %d checked against the gamma address, no full stop (%s)" % (n, r["checkedAgainst"]))
check(("510_f3d_200", "CL") not in stub.calls, "CourtListener is not asked for 510 F.3d 200")

print("3. the link belongs to the later cite")
rows, stub = run(memo([(QA, 1)], ["[^1]: %s; %s, %s." % (A, C, UC)]), {UC: PAGE_C}, {"500 f3d 10": PAGE_A})
r = row_for(rows, 1)
check(r["status"] in OK and r["checkedAgainst"] == "500 F.3d 10 — fetched: CourtListener API text", "row 1 ok against CourtListener (%s, %s)" % (r["status"], r["checkedAgainst"]))
check(not [u for u in keys_called(stub, "500_f3d_10") if u != "CL"], "500 F.3d 10 is offered no address (%s)" % stub.calls)

print("4. a mis-attributed quotation does not pass")
rows, stub = run(memo([(QC, 1), (QA, 2)], ["[^1]: %s, %s; %s." % (A, UA, C), "[^2]: *Gamma v. Delta*, 510 F.3d 200, 206."]),
                 {UA: PAGE_A}, {"510 f3d 200": PAGE_C})
r = row_for(rows, 2)
check(r["status"] == "found_elsewhere", "row 2 is found_elsewhere (%s)" % r["status"])
check(r["checkedAgainst"] == "500 F.3d 10 — fetched: https://www.govinfo.gov/alpha", "row 2 found in the alpha page (%s)" % r["checkedAgainst"])

print("5. a statute link after a semicolon is offered to no case")
rows, stub = run(memo([(QA, 1)], ["[^1]: %s; 18 U.S.C. § 1001, %s." % (A, UX)]), {UX: PAGE_X}, {"500 f3d 10": PAGE_A})
r = row_for(rows, 1)
check(r["status"] in OK and r["checkedAgainst"] == "500 F.3d 10 — fetched: CourtListener API text", "row 1 ok against CourtListener (%s, %s)" % (r["status"], r["checkedAgainst"]))
check(not [u for _, u in stub.calls if u.startswith(UX)], "the statute link is not fetched (%s)" % stub.calls)

print("6. a semicolon inside a parenthetical does not cut the link off")
rows, stub = run(memo([(QA, 1)], ["[^1]: %s (holding one thing; rejecting another), %s." % (A, UA)]), {UA: PAGE_A})
r = row_for(rows, 1)
check(r["status"] in OK and r["checkedAgainst"] == "500 F.3d 10 — fetched: https://www.govinfo.gov/alpha", "row 1 ok against the alpha address (%s, %s)" % (r["status"], r["checkedAgainst"]))

print("7. a case inside (quoting ...) does not take the note's link")
rows, stub = run(memo([(QC, 1)], ["[^1]: *Alpha v. Beta*, 500 F.3d 10, 12 (2d Cir. 2007) (quoting *Gamma v. Delta*, 510 F.3d 200, 205 (2d Cir. 2007)), %s." % UA]),
                 {UA: PAGE_A}, {"510 f3d 200": PAGE_C})
r = row_for(rows, 1)
check(r["status"] in OK and r["checkedAgainst"] == "510 F.3d 200 — fetched: CourtListener API text", "row 1 ok against CourtListener (%s, %s)" % (r["status"], r["checkedAgainst"]))

print("8. an Id. note's link belongs to the source the Id. stands for")
# (fifth review) note 2 is referenced in the body: a note the body never references is not shown,
# and its Id. stands for nothing
rows, stub = run(memo([(QA, 1), ("words of another kind", 2)], ["[^1]: %s." % A, "[^2]: *Id.* at 12, %s." % UA]), {UA: PAGE_A})
r = row_for(rows, 1)
check(r["status"] in OK and r["checkedAgainst"] == "500 F.3d 10 — fetched: https://www.govinfo.gov/alpha", "row 1 ok against the alpha address (%s, %s)" % (r["status"], r["checkedAgainst"]))

print("9. two cases in one reporter in one part: the link goes to neither")
rows, stub = run(memo([(QC, 1)], ["[^1]: %s, and %s, %s." % (A, C, UA)]), {UA: PAGE_A}, {"500 f3d 10": PAGE_A, "510 f3d 200": PAGE_C})
r = row_for(rows, 1)
check(r["status"] in OK and r["checkedAgainst"] == "510 F.3d 200 — fetched: CourtListener API text", "row 1 ok against CourtListener (%s, %s)" % (r["status"], r["checkedAgainst"]))
check(not [u for _, u in stub.calls if u.startswith(UA)], "the link is not fetched (%s)" % stub.calls)

print("10. parallel cites share the link")
notes, _ = cmq.parse_memo(memo([], ["[^1]: *Alpha v. Beta*, 500 U.S. 10, 12, 111 S. Ct. 100, 102 (1991), %s." % J]))
check(notes["1"].get("urlsFor") == {"500 us 10": [J], "111 sct 100": [J]}, "urlsFor gives J to both cites (%s)" % notes["1"].get("urlsFor"))

print("11. a U.S. Reports case: the built address first")
US_MEMO = memo([(QA, 1)], ["[^1]: *Alpha v. Beta*, 500 U.S. 10, 11 (1991), %s." % J])
rows, stub = run(US_MEMO, {CAP: PAGE_CAP, J: PAGE_SLIP})
r = row_for(rows, 1)
check(r["status"] in OK, "row 1 is ok (%s)" % r["status"])
check(r["page"] == 11 and r["pin"] == "matches", "page 11, pin matches (%s, %s)" % (r["page"], r["pin"]))
check(str(r["checkedAgainst"]).endswith(CAP), "checked against the Caselaw Access Project page (%s)" % r["checkedAgainst"])
check(stub.calls == [("500_us_10", CAP)], "one call, to the built address (%s)" % stub.calls)

print("12. the built address is down: the memo's own link, without its full stop")
rows, stub = run(US_MEMO, {CAP: PAGE_CAP, J: PAGE_SLIP}, down=[CAP])
r = row_for(rows, 1)
check(r["status"] in OK, "row 1 is ok (%s)" % r["status"])
check(r["checkedAgainst"] == "500 U.S. 10 — fetched: %s" % J, "checked against Justia, no full stop (%s)" % r["checkedAgainst"])
check(len(stub.calls) >= 2 and stub.calls[1] == ("500_us_10", J), "second call is the Justia link exactly (%s)" % stub.calls)

print("13. a named page is preferred")
rows, stub = run(memo([(QA, 1)], ["[^1]: %s, %s, %s." % (A, UO, UA)]), {UO: PAGE_X, UA: PAGE_A})
r = row_for(rows, 1)
check(r["status"] in OK and r["checkedAgainst"] == "500 F.3d 10 — fetched: https://www.govinfo.gov/alpha", "row 1 ok against the alpha address (%s, %s)" % (r["status"], r["checkedAgainst"]))
check(stub.cache["500 f3d 10"].get("named") is True, "named is True (%s)" % stub.cache["500 f3d 10"].get("named"))

print("14. a page that does not print the cite is still used")
rows, stub = run(memo([(QA, 1)], ["[^1]: %s, %s." % (A, UO)]), {UO: PAGE_SLIP})
r = row_for(rows, 1)
check(r["status"] in OK and r["checkedAgainst"] == "500 F.3d 10 — fetched: https://www.govinfo.gov/other", "row 1 ok against the other address (%s, %s)" % (r["status"], r["checkedAgainst"]))
check(stub.cache["500 f3d 10"].get("named") is False, "named is False (%s)" % stub.cache["500 f3d 10"].get("named"))
check(("500_f3d_10", "CL") not in stub.calls, "CourtListener is not asked")

print("15. an Id. first part does not take a later part's key")
notes, _ = cmq.parse_memo(memo([("words of one kind", 1), ("words of another kind", 2)], ["[^1]: %s." % A, "[^2]: *Id.* at 12, %s; %s." % (UA, C)]))
check(notes["2"].get("urlsFor") == {"500 f3d 10": [UA]}, "note 2's urlsFor gives UA to 500 F.3d 10 only (%s)" % notes["2"].get("urlsFor"))

print("16. a link on a host outside FETCHABLE is not fetched")
rows, stub = run(memo([(QA, 1)], ["[^1]: %s, https://example.org/alpha." % A]), {"https://example.org/alpha": PAGE_A}, {"500 f3d 10": PAGE_A})
r = row_for(rows, 1)
check(r["status"] in OK and r["checkedAgainst"] == "500 F.3d 10 — fetched: CourtListener API text", "row 1 ok against CourtListener (%s, %s)" % (r["status"], r["checkedAgainst"]))
check(not [u for _, u in stub.calls if u.startswith("https://example.org")], "example.org is not fetched (%s)" % stub.calls)

print("17. (fifth review) an address inside a quoting or citing parenthetical is that work's, never the primary case's")
UM = "https://www.law.cornell.edu/harbor-manual"
PAGE_M = "Harbor Manual. The statute is to be read as a whole, and its words taken in their ordinary sense.\n"
V = "*Vale v. Alder*, 411 F.3d 40, 42 (9th Cir. 2005)"
for label, note in (("the review's link", "%s (quoting [Harbor Manual](%s))" % (V, UM)),
                    ("a bare address, citing", "%s (citing Harbor Manual, %s)" % (V, UM)),
                    ("an autolink in a nested parenthetical", "%s (quoting Harbor Manual (2d ed.) <%s>)" % (V, UM)),
                    ("after another parenthetical", "%s (alteration in original) (quoting [Harbor Manual](%s))" % (V, UM)),
                    ("in a second part", "%s (quoting [Harbor Manual](%s)); *see also* *Gamma v. Delta*, 510 F.3d 200 (2d Cir. 2007)" % (V, UM))):
    rows, stub = run(memo([(QA, 1)], ["[^1]: %s." % note]), {UM: PAGE_M})
    notes, _ = cmq.parse_memo(memo([], ["[^1]: %s." % note]))
    r = row_for(rows, 1)
    check("411 f3d 40" not in (notes["1"].get("urlsFor") or {}), "%s: 411 F.3d 40 owns no address (%s)" % (label, notes["1"].get("urlsFor")))
    check(r["status"] not in OK and not [u for k, u in stub.calls if k == "411_f3d_40" and u == UM], "%s: the manual's text is not the case's (%s, %s)" % (label, r["status"], r["checkedAgainst"]))
rows, stub = run(memo([(QA, 1), ("words of another kind", 2)], ["[^1]: %s." % A, "[^2]: *Id.* at 12 (quoting [Harbor Manual](%s))." % UM]), {UM: PAGE_M})
check(row_for(rows, 1)["status"] not in OK and not [u for k, u in stub.calls if k == "500_f3d_10" and u == UM],
      "an Id. note's quoting parenthetical gives its address to no case (%s)" % stub.calls)
notes, _ = cmq.parse_memo(memo([], ["[^1]: %s (quoting %s, %s), %s." % (A, C, UC, UA)]))
check(notes["1"].get("urlsFor") == {"500 f3d 10": [UA], "510 f3d 200": [UC]}, "the parenthetical's cite owns the address inside it; the address after it is the case's (%s)" % notes["1"].get("urlsFor"))
rows, stub = run(memo([(QC, 1)], ["[^1]: %s (quoting %s, %s), %s." % (A, C, UC, UA)]), {UA: PAGE_A, UC: PAGE_C})
r = row_for(rows, 1)
check(r["status"] in OK and r["checkedAgainst"] == "510 F.3d 200 — fetched: %s" % UC, "the quoted case is fetched from its own address (%s, %s)" % (r["status"], r["checkedAgainst"]))

print("18. (sixth review) an address after a history phrase is the later decision's, never the cited case's")
UJ = "https://supreme.justia.com/cases/federal/us/503/70/"
PAGE_J = "Moss v. Reed, 503 U.S. 70 (2007). The statute is to be read as a whole, and its words taken in their ordinary sense.\n"
for label, note in (("the review's linked affirmance", "%s, *aff’d*, [Moss v. Reed, 503 U.S. 70](%s) (2007)" % (V, UJ)),
                    ("a bare address after the affirmance", "%s, aff'd, Moss v. Reed, 503 U.S. 70 (2007), %s" % (V, UJ)),
                    ("reversed", "%s, *rev'd*, [503 U.S. 70](%s) (2007)" % (V, UJ)),
                    ("cert. denied", "%s, *cert. denied*, [503 U.S. 70](%s) (2007)" % (V, UJ)),
                    ("words not in the history table", "%s, on further review, [503 U.S. 70](%s) (2007)" % (V, UJ))):
    rows, stub = run(memo([(QA, 1)], ["[^1]: %s." % note]), {UJ: PAGE_J})
    notes, _ = cmq.parse_memo(memo([], ["[^1]: %s." % note]))
    r = row_for(rows, 1)
    check("411 f3d 40" not in (notes["1"].get("urlsFor") or {}), "%s: 411 F.3d 40 owns no address (%s)" % (label, notes["1"].get("urlsFor")))
    check(not str(r.get("checkedAgainst") or "").startswith("411 F.3d 40") and not [u for k, u in stub.calls if k == "411_f3d_40" and u == UJ],
          "%s: the later decision's page is not the case's text (%s, %s)" % (label, r["status"], r["checkedAgainst"]))
notes, _ = cmq.parse_memo(memo([], ["[^1]: %s, *aff’d*, [Moss v. Reed, 503 U.S. 70](%s) (2007)." % (V, UJ)]))
check(notes["1"].get("urlsFor") == {"503 us 70": [UJ]}, "the address on the affirmance's cite is the affirmance's (%s)" % notes["1"].get("urlsFor"))
notes, _ = cmq.parse_memo(memo([], ["[^1]: %s, aff'd, Moss v. Reed, 503 U.S. 70 (2007), %s." % (V, UJ)]))
check(notes["1"].get("urlsFor") == {}, "a bare address in a citation with history is given to neither decision (%s)" % notes["1"].get("urlsFor"))
notes, _ = cmq.parse_memo(memo([], ["[^1]: %s (noting that the order was later vacated), %s." % (A, UA)]))
check(notes["1"].get("urlsFor") == {"500 f3d 10": [UA]}, "a history word inside an explanatory parenthetical is no history: the address is the case's (%s)" % notes["1"].get("urlsFor"))
notes, _ = cmq.parse_memo(memo([], ["[^1]: *Alpha v. Beta*, 500 U.S. 10, 12, 111 S. Ct. 100, 102 (1991), *aff'g* 400 F.3d 1 (2d Cir. 1990), %s." % J]))
check("500 us 10" not in (notes["1"].get("urlsFor") or {}) and "111 sct 100" not in (notes["1"].get("urlsFor") or {}),
      "an address after the history phrase is not given back to the parallel cites before it (%s)" % notes["1"].get("urlsFor"))

print("19. (seventh review) the later decision is never fetched as a source for the cited decision's quotation; an Id. after a string cite fetches nothing")
for label, note in (("the review's linked affirmance", "%s, *aff’d*, [Moss v. Reed, 503 U.S. 70](%s) (2007)" % (V, UJ)),
                    ("a spelled-out affirmance", "%s, affirmed, 503 U.S. 70 (2007)" % V),
                    ("certiorari denied", "%s, *cert. denied*, 503 U.S. 70 (2007)" % V)):
    rows, stub = run(memo([(QA, 1)], ["[^1]: %s." % note]), {UJ: PAGE_J, "https://static.case.law/us/503/html/0070-01.html": PAGE_J}, {"503 us 70": PAGE_J})
    r = row_for(rows, 1)
    check(r["status"] not in OK and not [c for c in stub.calls if c[0] == "503_us_70"],
          "%s: the later decision is not fetched, and the quotation is not verified (%s, %s, %s)" % (label, r["status"], r.get("checkedAgainst"), stub.calls))
rows, stub = run(memo([("words of one kind", 1), (QA, 2)], ["[^1]: %s; *see also* %s." % (A, C), "[^2]: *Id.* at 12."]), {}, {"500 f3d 10": PAGE_A, "510 f3d 200": PAGE_C})
r = row_for(rows, 2)
check(r["status"] not in OK and not r["sources"], "an Id. after a string cite stands for neither case (%s, %s)" % (r["status"], r["sources"]))

print()
print("%d failed" % fails if fails else "all passed")
sys.exit(1 if fails else 0)

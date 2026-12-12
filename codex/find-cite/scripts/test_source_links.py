"""Offline review inputs through the same filter the packet validator invokes."""
from build_packet import build_packet
from source_links import strip_addresses
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
ADDRESS = "https://archive.example/harbor"

def build(verified, citation, searched="", receipt=None, **additional):
    authority = dict(id="A", citation=citation, url="https://unheld.example/wrong",
                     verification={"opened": True}, fit="Source supports the claim.")
    authority.update(additional)
    data = {"packet": {"authorities": [authority]}, "evidence": {"A": {
        "verified": verified, "search": {"citation": searched, "url": ADDRESS} if searched else {}}}}
    if receipt is not None:
        data["evidence"]["A"]["quoteReceipt"] = receipt
    return build_packet(data["packet"], data["evidence"])["authorities"][0]


DASH_ROWS = (
    ("https://rules.example/bulletins/2020--17 now", "X now", "https://rules.example/bulletins/2020", "https://rules.example/bulletins/2020--17", True),
    ("https://rules.example/v10--a1b2 now", "X now", "https://rules.example/v10", "https://rules.example/v10--a1b2", True),
    ("https://rules.example/v10--draft now", "X--draft now", "https://rules.example/v10", "https://rules.example/v10--draft", True),
    ("https://rules.example/bulletins/draft--final now", "X--final now", "https://rules.example/bulletins/draft", "https://rules.example/bulletins/draft--final", True),
    ("https://court.example--only the dissent relied on it", "X--only the dissent relied on it", "https://court.example", "https://court.example--only", True),
    ("https://court.example/brief--especially the dissent", "X--especially the dissent", "https://court.example/brief", "https://court.example/brief--especially", True),
    ("https://court.example/brief-- the dissent", "X-- the dissent", "https://court.example/brief", "https://court.example/brief--", True),
    ("https://court.example/brief--, the dissent", "X--, the dissent", "https://court.example/brief", "https://court.example/brief--", True),
    ("https://court.example/brief--.", "X--.", "https://court.example/brief", "https://court.example/brief--", True),
    ("https://xn--bcher-kva.example/brief now", "X now", None, "https://xn--bcher-kva.example/brief", True),
    ("https://xn--bcher-kva.example--only the dissent", "X--only the dissent", "https://xn--bcher-kva.example", "https://xn--bcher-kva.example--only", True),
    ("https://--harbor.example/x now", "X now", None, "https://--harbor.example/x", False),
    ("https://court.example/brief---only the dissent", "X---only the dissent", "https://court.example/brief", "https://court.example/brief---only", True),
    ("https://rules.example/2020---17 now", "X now", "https://rules.example/2020", "https://rules.example/2020---17", True),
    ("https://court.example/brief--Especially the dissent", "X--Especially the dissent", "https://court.example/brief", "https://court.example/brief--Especially", True),
    ("(https://rules.example/v10--draft) here", "(X--draft) here", "https://rules.example/v10", "https://rules.example/v10--draft", True),
    ("(https://rules.example/v10--17) here", "(X) here", "https://rules.example/v10", "https://rules.example/v10--17", True),
    ("www.court.example--only the dissent", "X--only the dissent", "http://www.court.example", "http://www.court.example--only", True),
    ("www.rules.example/2020--17 now", "X now", "http://www.rules.example/2020", "http://www.rules.example/2020--17", True),
    ("https://court.example/brief--élan of the dissent", "X--élan of the dissent", "https://court.example/brief", "https://court.example/brief--élan", True),
    ("https://rules.example/2020--١٧ now", "X now", "https://rules.example/2020", "https://rules.example/2020--١٧", True),
    ("https://rules.example/2020--17--only the dissent", "X--only the dissent", "https://rules.example/2020", "https://rules.example/2020--17", False),
    ("https://rules.example/a--b/c now", "X now", "https://rules.example/a", "https://rules.example/a--b/c", True),
    ("https://court.example/brief--only—the dissent", "X--only—the dissent", "https://court.example/brief", "https://court.example/brief--only", True),
    ("https://court.example/brief.--only the dissent", "X.--only the dissent", "https://court.example/brief", "https://court.example/brief.--only", True),
    # Sixth review: letters may hold an internal apostrophe, straight or curly (an apostrophe straight
    # after the run is not internal; an address ending before '[^' is checked in (4.3) above).
    ("https://agency.example/tide--don't rely on the dissent", "X--don't rely on the dissent", "https://agency.example/tide", "https://agency.example/tide--don't", True),
    ("https://agency.example/tide--don’t rely on the dissent", "X--don’t rely on the dissent", "https://agency.example/tide", "https://agency.example/tide--don’t", True),
    ("https://agency.example/tide--o'clock now", "X--o'clock now", "https://agency.example/tide", "https://agency.example/tide--o'clock", True),
    ("https://agency.example/tide--don't.", "X--don't.", "https://agency.example/tide", "https://agency.example/tide--don't", True),
    ("https://agency.example/tide--'quoted' now", "X' now", "https://agency.example/tide", "https://agency.example/tide--'quoted'", True),
    ("https://agency.example/tide--isn't settled", "X--isn't settled", "https://agency.example/tide", "https://agency.example/tide--isn't", True),
    ("https://agency.example/tide--won’t settle", "X--won’t settle", "https://agency.example/tide", "https://agency.example/tide--won’t", True),
)
# Sixth review, with Find a Cite: an address never holds '[^' (a footnote marker's start); it ends
# before it, and the marker and the words after it stay. A '[' not followed by '^' is unchanged.
# Each row: what follows 'See ', the text left when the address is not held, the address.
MARK_ROWS = (
    ("https://agency.example/rule[^1] for the text", "X[^1] for the text", "https://agency.example/rule"),
    ("https://agency.example/rule/[^12] for the text", "X[^12] for the text", "https://agency.example/rule/"),
    ("https://agency.example/rule[^note-3].", "X[^note-3].", "https://agency.example/rule"),
    ("https://agency.example/a[1] here", "X here", "https://agency.example/a[1]"),
)

TERMINAL_CITATIONS = ('Alder v. Pine, 410 F.3d 10 (2005), https://court.example/alder.',
 'Alder v. Pine, 410 F.3d 10 (2005), <https://court.example/alder>',
 'Alder v. Pine, 410 F.3d 10 (2005), <https://court.example/alder>.',
 'Alder v. Pine, 410 F.3d 10 (2005), < https://court.example/alder >',
 'Alder v. Pine, 410 F.3d 10 (2005), https://court.example/alder,',
 'Alder v. Pine, 410 F.3d 10 (2005), https://court.example/alder;',
 'Alder v. Pine, 410 F.3d 10 (2005), https://court.example/alder:',
 'Alder v. Pine, 410 F.3d 10 (2005) (https://court.example/alder)',
 'Alder v. Pine, 410 F.3d 10 (2005) (https://court.example/alder).',
 'Alder v. Pine, 410 F.3d 10 (2005) (<https://court.example/alder>)',
 'Alder v. Pine, 410 F.3d 10 (2005), https://court.example/alder)',
 'Alder v. Pine, 410 F.3d 10 (2005), https://court.example/alder).',
 'Alder v. Pine, 410 F.3d 10 (2005), available at https://court.example/alder.',
 'Alder v. Pine, 410 F.3d 10 (2005), available at <https://court.example/alder>.',
 'Alder v. Pine, 410 F.3d 10 (2005), available at: https://court.example/alder',
 'Alder v. Pine, 410 F.3d 10 (2005), retrieved from https://court.example/alder.',
 'Alder v. Pine, 410 F.3d 10 (2005) (available at https://court.example/alder).',
 'Alder v. Pine, 410 F.3d 10 (2005) (available at https://court.example/alder.)',
 'Alder v. Pine, 410 F.3d 10 (2005), https://court.example/alder (last visited May 5, 2023)',
 'Alder v. Pine, 410 F.3d 10 (2005), https://court.example/alder (last visited May 5, 2023).',
 'Alder v. Pine, 410 F.3d 10 (2005), <https://court.example/alder> (last visited May 5, 2023).',
 'Alder v. Pine, 410 F.3d 10 (2005), https://court.example/alder. (last visited May 5, 2023)',
 'Alder v. Pine, 410 F.3d 10 (2005), [https://court.example/alder](https://court.example/alder).',
 'Alder v. Pine, 410 F.3d 10 (2005), [here](https://court.example/alder).',
 'Alder v. Pine, 410 F.3d 10 (2005), available at [link](https://court.example/alder)',
 'Alder v. Pine, 410 F.3d 10 (2005), https://court.example/alder. See also Harbor Act § 2.',
 'Alder v. Pine, 410 F.3d 10 (2005), https://court.example/alder; Harbor Act § 2, https://law.example/act',
 '[Alder v. Pine](https://court.example/alder), 410 F.3d 10 (2005).',
 '*[Alder v. Pine](https://court.example/alder)*, 410 F.3d 10 (2005)',
 'Alder v. Pine, [410 F.3d 10](https://court.example/alder) (2005)',
 'Alder v. Pine, https://court.example/alder.',
 'Alder v. Pine, <https://court.example/alder>.',
 'Alder v. Pine, available at https://court.example/alder;',
 'Alder v. Pine, [here](https://court.example/alder)')


class Links(unittest.TestCase):
    def test_address_boundaries(self):
        # All shared 5.2t inputs, including both apostrophes and the note marker.
        samples = [(r[0], r[1]) for r in DASH_ROWS + MARK_ROWS]
        self.assertEqual([strip_addresses(r[0],"X") for r in samples], [r[1] for r in samples])

    def test_search_identity(self):
        v = dict(kind="book", authors="Mira Alder", title="Tides and Time", year="2020", edition="2d ed.")
        citation = "Mira Alder, Tides and Time (2d ed. 2020)"
        for edition, yes in [("Second Edition", True), ("", True), ("Anniversary ed.", False), ("Thirteenth Edition", False)]:
            r = build(v, citation, f"M. Alder, Tides and Time ({edition} 2020)")
            self.assertEqual(bool(r["url"]), yes)
            if not yes: self.assertEqual(r["link"]["reason"], "other_citation")
        v = dict(kind="article", authors="Mira Alder", title="Tides", volume="7", journal="Harbor Journal of Law", firstPage="8", year="2020")
        cite = "Mira Alder, Tides, 7 Harbor Journal of Law 8 (2020)"
        for journal, yes in [("Harbor J. of Law", True), ("Harbor J. in Law", False)]:
            self.assertEqual(bool(build(v, cite, cite.replace(v["journal"], journal))["url"]), yes)
        cite = "Tide Code § 4(a)(1)(A), (B)"
        self.assertFalse(build(dict(kind="other", citationText=cite), cite, cite[:-2]+"b)")["url"])

    def test_source_address_terminal_forms(self):
        for citation in TERMINAL_CITATIONS:
            with self.subTest(citation=citation):
                authority = build(dict(kind="other", citationText=citation), citation, "Alder v. Pine")
                self.assertEqual(authority["url"], "https://court.example/alder")

    def test_other_authority_and_complete_editions(self):
        citation = "Harbor Guidance, implementing [Mooring Act](https://law.example/act)"
        found = build(dict(kind="other", citationText=citation), citation)
        self.assertEqual((found["url"], found["link"]["reason"]), ("", "other_authority"))
        v = dict(kind="book", authors="Lena Vale", title="Harbor Practice", year="2020", edition="2d ed.")
        own = "Lena Vale, Harbor Practice (2d ed. 2020)"
        for tail, allowed in (("Anniversary 2d ed.", False), ("Mira Reed ed.,", True), ("Second Edition", True),
                              ("2d ed. Student", False), ("First American ed.,", False)):
            with self.subTest(tail=tail):
                self.assertEqual(bool(build(v, own, own.replace("2d ed.", tail))["url"]), allowed)

    def test_receipt_never_supplies_a_range(self):
        v = dict(kind="case", caseName="Alder v. Quay", reporterCite="411 F.3d 40", courtYear="2005")
        receipt = dict(quote="The tide turns", match_excerpt="The tide turns", status="verbatim", page=42, page_end=98)
        r = build(v, "Alder v. Quay, 411 F.3d 40 (2005)", receipt=receipt, support=dict(mode="quote", text=receipt["quote"]))
        self.assertEqual(r["pinpoint"], "42")
        with self.assertRaises(ValueError):
            build(v, "Alder v. Quay, 411 F.3d 40 (2005)", receipt=receipt, support=dict(mode="quote", text="A different claim"))

    def test_citation_and_prose(self):
        title = "Alder v. Quay, 411 F.3d 40 (2005)"
        for tail, reason in [(" available at "+ADDRESS, ""), (", judgment aff'd, 501 U.S. 80 "+ADDRESS, "other_authority"),
                             (" "+ADDRESS+"--don't rely", "address_end_unclear")]:
            cite = title + tail
            r = build(dict(kind="other", citationText=cite), cite, fit="The panel at 501 U.S. 80 held otherwise.")
            self.assertEqual(r["link"]["reason"], reason)
            self.assertNotIn("501", r["fit"])
            if "don't" in tail: self.assertIn("--don't rely", r["citation"])
        cite = title + " "+ADDRESS+"[^1]"
        r = build(dict(kind="other", citationText=cite), cite)
        self.assertEqual(r["url"], ADDRESS)
        self.assertIn("[^1]", r["citation"])
        r = build(dict(kind="other", citationText=title, textUrl=ADDRESS, recordUrl=ADDRESS+"/record"), title)
        self.assertEqual((r["url"],r["record_url"]), (ADDRESS,ADDRESS+"/record"))

if __name__ == "__main__":
    unittest.main()

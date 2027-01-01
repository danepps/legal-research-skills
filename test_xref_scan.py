"""Location and pagination checks for both cross-reference scanners."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
CODEX = ROOT / "codex/internal-proofread/scripts"
CLAUDE = ROOT / "claude-code/skills/proofread/scripts"
sys.path.insert(0, str(CODEX))
from utf8_stdio import use_utf8
from xref_scan import continues_pin, expand_pages, scan


def refs(*texts):
    blocks = [dict(id=f"B{i}", text=t, location=f"Paragraph {i}") for i, t in enumerate(texts, 1)]
    return scan(blocks)


class CrossReferenceScan(unittest.TestCase):
    def test_parity(self):
        self.assertEqual((CODEX / "xref_scan.py").read_bytes(), (CLAUDE / "xref_scan.py").read_bytes())

    def test_lists_and_abbreviated_pages(self):
        self.assertEqual(expand_pages(" 78, 103–05, 105, 118-19, and 340 "), [78, 103, 104, 105, 118, 119, 340])
        self.assertEqual(expand_pages("8 — 9 & 12"), [8, 9, 12])
        self.assertEqual(expand_pages("0015–17"), [15, 16, 17])
        for raw in ("", None, "0", "00", "4–", "3.2", "99-09", "187–84", "103-105a",
                    "3,, 4", "1,200", "1-2000000", "1" * 10000, "3, " * 1000):
            with self.subTest(raw=str(raw)[:20]):
                self.assertEqual(expand_pages(raw), [])

    def test_repeated_and_unicode_references(self):
        blocks = ["“Notice.” 🖋 See JA 126–28. Compare JA 126–28.", "On timing, see App. 30."]
        rows = refs(*blocks)
        self.assertEqual([r["id"] for r in rows], ["C1", "C2", "C3"])
        self.assertEqual([r["at"] for r in rows], ["B1", "B1", "B2"])
        self.assertEqual([r["pages"] for r in rows], [[126, 127, 128], [126, 127, 128], [30]])
        self.assertLess(rows[0]["end"], rows[1]["start"])
        for row in rows:
            text = blocks[int(row["at"][1:]) - 1]
            self.assertEqual(text[row["start"]:row["end"]], row["text"])
            self.assertEqual(row["kind"], "appendix")

    def test_internal_structure_notes_and_direction(self):
        items = ["Parts II.A.1, II.B, and III", "Section 2(a) below", "Appendix A",
                 "supra note 5", "infra nn. 8–9", "supra § II", "Part IV, supra"]
        rows = refs("See " + "; see ".join(items) + ".")
        self.assertEqual([r["text"] for r in rows], items)
        self.assertTrue(all(r["kind"] == "internal" and not r["pages"] for r in rows))
        rows = refs("See pp. 10–11, infra. Compare supra at 5 with infra pages 15 and 19.")
        self.assertEqual([r["pages"] for r in rows], [[10, 11], [5], [15, 19]])

    def test_roadmaps_and_heading_declarations(self):
        rows = refs("## Part I. Background", "Part II — Standard",
                    "Part II.B explains notice. Part III addresses proof. As discussed above, receipt matters.",
                    "We first explain the record. We then discuss the alternative.")
        self.assertEqual([r["text"] for r in rows], ["Part II.B explains", "Part III addresses",
                         "As discussed above", "We first explain", "We then discuss"])
        self.assertEqual({r["kind"] for r in rows}, {"roadmap"})

    def test_party_labels_and_record_forms(self):
        brief = ["Resp. Br. 12", "Opening Br. at 9", "Appellees’ Br. 2", "Pet. Br. 4–5",
                 "Brief for Respondent 6", "Appellant’s Opening Br. at 7", "Gov’t Br. 8"]
        record = ["ER-0031", "R. at 14", "J.A. 101–03, 110", "App. 1", "Pet. App. 4a–6a", "JA 3:15"]
        rows = refs("; ".join(brief + record))
        self.assertEqual([r["text"] for r in rows], brief + record)
        self.assertEqual([r["kind"] for r in rows], ["brief"] * len(brief) + ["appendix"] * len(record))
        self.assertEqual([r["pages"] for r in rows[-6:]], [[31], [14], [101, 102, 103, 110], [1], [], []])

    def test_ordinary_authority_pins_and_bad_ranges(self):
        self.assertEqual(refs("Doe v. Roe, 42 Cal. App. 4th 18, 23 n.2 (2001). Id. at 24. "
                              "See 100 U.S. 202, 234; 5th Cir. R. 30; 28 U.S.C. § 1291."), [])
        rows = refs("JA 18–14; Resp. Br. 5–; App. 1–9999999; JA 42.7; JA 99–100.")
        self.assertEqual([r["pages"] for r in rows], [[], [], [], [], [99, 100]])

    def test_contents_and_superscripts(self):
        rows = refs("Part I. Timing ........ 7", "Timing matters.¹ See Section II.²", "¹ Earlier note text.")
        self.assertEqual([r["text"] for r in rows], ["Part I. Timing ........ 7", "¹", "Section II", "²"])
        self.assertEqual(rows[0]["pages"], [7])

    def test_spelled_ranges_and_pins_that_continue(self):
        self.assertEqual(expand_pages("12 through 15"), [12, 13, 14, 15])
        self.assertEqual(expand_pages("12 to 15, 20"), [12, 13, 14, 15, 20])
        self.assertEqual(expand_pages("103 thru 05"), [103, 104, 105])
        self.assertEqual(expand_pages("12 to"), [])
        rows = refs("See JA 12 through 15. Compare App. 3 to 4, 9.")
        self.assertEqual([r["text"] for r in rows], ["JA 12 through 15", "App. 3 to 4, 9"])
        self.assertEqual([r["pages"] for r in rows], [[12, 13, 14, 15], [3, 4, 9]])
        # Keep the entire ambiguous locator until a reader identifies the pages.
        rows = refs("JA 12; 14. JA 20; 22–24; Resp. Br. 3. JA 30; 28 U.S.C. § 1291. Pet. App. 4a through 6a.")
        self.assertEqual([r["text"] for r in rows], ["JA 12; 14", "JA 20; 22–24", "Resp. Br. 3", "JA 30",
                                                    "Pet. App. 4a through 6a"])
        self.assertEqual([r["pages"] for r in rows], [[], [], [3], [30], []])

    def test_semicolon_candidates_and_explicit_lists(self):
        for pin in ("100; 101 through 102", "100; 101 and 102", "100; 101 n.2", "100; 101a",
                    "100;101; 103–04", "100; 101, 102", "100; 101 to 102"):
            with self.subTest(pin=pin):
                text = f"See JA {pin}. Compare JA 200."
                first, second = refs(text)
                self.assertEqual(first["text"], "JA " + pin)
                self.assertEqual(text[first["start"]:first["end"]], first["text"])
                self.assertEqual(first["pages"], [])
                self.assertTrue(continues_pin(text, len("See JA 100")))
                self.assertEqual(second["pages"], [200])
        self.assertEqual(expand_pages("100; 101 through 102"), [100, 101, 102])
        self.assertEqual(expand_pages("100; 101 and 102"), [100, 101, 102])
        for pin in ("; 101", "100;", "100;;101", "100; 101 n.2", "100; 101a", "100; 28 U.S.C. § 1291"):
            with self.subTest(pin=pin):
                self.assertEqual(expand_pages(pin), [])
        for suffix in ("–14", " and 13", ", and 14", " to 15", " through 15", "; 14"):
            self.assertTrue(continues_pin("JA 12" + suffix, 5))

    def test_separate_authority_after_page(self):
        for suffix in (" to 15 U.S.C. § 1", "; 28 U.S.C. § 1291", "; 120 U.S. 250",
                       "; 23 F.3d 10", "; 8 C.F.R. § 1.2", " to 15 USC § 1"):
            with self.subTest(suffix=suffix):
                text = "Compare JA 12" + suffix
                self.assertFalse(continues_pin(text, len("Compare JA 12")))
                self.assertEqual([(r["text"], r["pages"]) for r in refs(text)], [("JA 12", [12])])

    def test_court_rules_are_not_record_references(self):
        for text in ("Fed. R. App. P. 32(a)(7)", "Tex. R. App. P. 9.4", "Local R. 7.1", "L.R. 7.1",
                     "Loc. R. 5", "N.Y. R. 7", "Fed. R. Civ. P. 56", "Sup. Ct. R. 10"):
            with self.subTest(text=text):
                self.assertEqual(refs("This brief complies with " + text + "."), [])
        rows = refs("The clerk stamped the facts. R. 14. See R. at 15; (R. 16); App. 32.")
        self.assertEqual([r["pages"] for r in rows], [[14], [15], [16], [32]])

    def test_record_citations_after_initials_and_abbreviations(self):
        rows = refs("The clerk called A.B. R. at 109–10. Counsel called J.M. R. 102.",
                    "The hearing was in Washington, D.C. R. 14. He entered the U.S. R. at 15.",
                    "The broker moved to N.Y. R. at 16. The court heard A.L. R. at 17.")
        self.assertEqual([r["pages"] for r in rows], [[109, 110], [102], [14], [15], [16], [17]])
        self.assertEqual(refs("LOCAL R. 7.1. N.Y. R. 7. L.R. 7.1."), [])
        self.assertEqual(refs("34 C.M.R. 328 (A.C.M.R. 1994)."), [])


if __name__ == "__main__":
    use_utf8()
    unittest.main()

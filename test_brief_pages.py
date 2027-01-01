"""Check a fresh TOC against the page labels in two PDF exports."""

from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
CODEX = ROOT / "codex/internal-proofread/scripts"
CLAUDE = ROOT / "claude-code/skills/proofread/scripts"
sys.path[:0] = [str(CODEX), str(ROOT)]
import brief_pages as pages
from test_reply_passages import pdf
from utf8_stdio import use_utf8


TITLES = ["Preface", "ARGUMENT", "I. The letter came too late.", "Conclusion"]
LABELS = ["iv", "12", "12", "13"]
ROWS = ["Preface ... iv", "ARGUMENT........12", "I. The letter", "came too late........12", "Conclusion . . . 13"]
BODY = [["Preface", "Page iv"], ["ARGUMENT", "I. The   letter came", "too late.", "— 12 —"],
        ["Page 13 of 25", "Conclusion", "The court should reverse.", "The witness said ..."]]


def snapshot(rows=ROWS, body=BODY, warning=False):
    return patch.object(pages, "read_pdf", return_value={
        "pages": [["Cover"], ["Table of Contents", *rows, "ii"], *body], "warning": warning,
    })


class BriefPages(unittest.TestCase):
    def test_provider_parity(self):
        self.assertEqual((CODEX / "brief_pages.py").read_bytes(), (CLAUDE / "brief_pages.py").read_bytes())

    def test_leaders_outside_the_contents_are_not_extra_rows(self):
        for other in (["Table of Authorities", "Roe v. Doe, 2 U.S. 2 (1901).....2", "iii"],
                      ["TABLE OF AUTHORITIES:", "Cases", "Roe v. Doe......2", "Conclusion.....3", "iii"]):
            with self.subTest(lines=other), snapshot(body=[other, *BODY]):
                pages.check_entries(b"", TITLES, LABELS)
        for suffix in ("did", "I", "706"):
            last = [*BODY[-1], "The statute says Congress . . . " + suffix]
            with self.subTest(suffix=suffix), snapshot(body=[*BODY[:-1], last]):
                pages.check_entries(b"", TITLES, LABELS)

    def test_contents_span_pages_and_stop_at_the_authorities_title(self):
        first = ["TABLE OF CONTENTS", *ROWS[:2], "ii"]
        second = [*ROWS[2:-1], "Conclusion", ". . . 13"]
        toa = ["Table of Authorities", "Roe v. Doe.....2", "iii"]
        for extra in ([], ["Unexpected ... 17"]):
            data = [["Cover ... 4"], first, [*second, *extra, *toa], *BODY]
            with self.subTest(extra=extra), patch.object(pages, "read_pdf", return_value=dict(pages=data, warning=False)):
                if extra:
                    with self.assertRaises(ValueError):
                        pages.check_entries(b"", TITLES, LABELS)
                else:
                    pages.check_entries(b"", TITLES, LABELS)
        with snapshot(body=[["Unexpected ... 17", "iii"], *BODY]), self.assertRaises(ValueError):
            pages.check_entries(b"", TITLES, LABELS)

    def test_rows_elsewhere_cannot_replace_missing_contents(self):
        for rows in ([*ROWS[:-1], "Table of Authorities", ROWS[-1]], [*ROWS[:-1], "Unexpected ... 13"]):
            with self.subTest(rows=rows), snapshot(rows), self.assertRaises(ValueError):
                pages.check_entries(b"", TITLES, LABELS)
        with snapshot(rows=ROWS[:-1], body=[*BODY, [ROWS[-1], "14"]]), self.assertRaises(ValueError):
            pages.check_entries(b"", TITLES, LABELS)

    def test_wrapped_authorities_entry_is_not_the_authorities_heading(self):
        title = "Table of Authorities"
        with snapshot(rows=[title, "........iii", *ROWS], body=[[title, "Roe v. Doe.....2", "iii"], *BODY]):
            pages.check_entries(b"", [title, *TITLES], ["iii", *LABELS])

    def test_printed_labels_not_pdf_positions(self):
        with snapshot(["Preface......", "ARGUMENT....", "I. The letter came too late....", "Conclusion..."]):
            self.assertEqual(pages.printed_pages(b"", TITLES), LABELS)
        with snapshot():
            self.assertIsNone(pages.check_entries(b"", TITLES, LABELS))

    def test_bad_headings(self):
        for titles in ([], [" "], TITLES[::-1], TITLES + ["Preface"], ["argument"],
                       ["I. The letter came too late"], ["The letter"], ["Conclusion", "Preface"]):
            with self.subTest(titles=titles), snapshot(), self.assertRaises(ValueError):
                pages.printed_pages(b"", titles)
        for extra in (["Conclusion", "14"], ["Another label", "IV"], ["15", "Conflict", "16"],
                      ["Bad \ufffd extraction"], []):
            with self.subTest(page=extra), snapshot(body=[*BODY, extra]), self.assertRaises(ValueError):
                pages.printed_pages(b"", TITLES)

    def test_no_fallback_to_physical_page(self):
        for label in ("No number", "0", "Page IIII", "p. 4"):
            with snapshot(body=[["Preface", label]]), self.assertRaises(ValueError):
                pages.printed_pages(b"", ["Preface"])
        with snapshot(warning=True), self.assertRaises(ValueError):
            pages.printed_pages(b"", TITLES)

    def test_reject_stale_extra_or_missing_rows_and_shifted_heading_pages(self):
        for rows in ([], ROWS[1:], ROWS + ROWS, ROWS + ["New.....17"], [ROWS[1], ROWS[0], *ROWS[2:]],
                     ["Preface... v", *ROWS[1:]], ["Preface", *ROWS[1:]], ["Preface...", *ROWS[1:]],
                     ["preface... iv", *ROWS[1:]], ["Preface  iv", *ROWS[1:]]):
            with self.subTest(rows=rows), snapshot(rows), self.assertRaises(ValueError):
                pages.check_entries(b"", TITLES, LABELS)
        with snapshot(body=[*BODY[:-1], ["Conclusion", "14"]]), self.assertRaises(ValueError):
            pages.check_entries(b"", TITLES, LABELS)
        with snapshot(), self.assertRaises(ValueError):
            pages.check_entries(b"", TITLES, ["iv", "12", "12", "14"])

    @unittest.skipUnless(shutil.which("pdftotext"), "Optional PDF reader unavailable.")
    def test_local_pdf(self):
        data = pdf("Cover", "Table of Contents) Tj 0 -26 Td (Relief.....8) Tj 0 -26 Td (ii",
                   "Relief) Tj 0 -26 Td (Reverse.) Tj 0 -26 Td (8")
        self.assertEqual(pages.printed_pages(data, ["Relief"]), ["8"])
        pages.check_entries(data, ["Relief"], ["8"])


if __name__ == "__main__":
    use_utf8()
    unittest.main()

"""Local, synthetic export checks shared by both Proofread packages."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
PROVIDERS = (ROOT / "codex/internal-proofread", ROOT / "claude-code/skills/proofread")
sys.path[:0] = [str(PROVIDERS[0] / "scripts"), str(ROOT)]
import filing_review as filing
import filing_html
from test_reply_passages import pdf
from utf8_stdio import use_utf8

HASH = "a" * 64
BASE = dict(name="Fictional filing", source="Counsel’s selected practice sheet § 2",
            date="2026-10-01", order=None)
CONTENT = [
    ["FICTIONAL COURSE EXERCISE", "Court of Northmere", "A small case about a delayed notice."],
    ["Contents", "Reasons ........ 2", "Relief ........ 3", "The parties have agreed on the procedural facts.", "i"],
    ["Reasons", "The notice shows that a timely request reached the clerk.", "1"],
    ["Second issue", "Error! Reference source not found.", "The clerk requested the original on [DATE].", "2"],
    ["Relief", "Reverse and remand to permit a hearing on the timeliness of notice.", "3"],
]
INFO = dict(hashes={"pdf": HASH}, pages=CONTENT, warning=False)


def synthetic():
    # The PDF generator emits a text stream. Each controlled instruction below
    # moves down to the next line without requiring a rendering dependency.
    return pdf(*[") Tj 0 -26 Td (".join(lines) for lines in CONTENT])


def messages(result):
    return " ".join(row["message"] for row in result["findings"])


class FilingReview(unittest.TestCase):
    def test_providers_match(self):
        for file in ("scripts/filing_review.py", "scripts/filing_html.py", "references/filing-review.md"):
            self.assertEqual(*[(p / file).read_bytes() for p in PROVIDERS])

    def test_contents_physical_pages_and_placeholders(self):
        result = filing.build(INFO, b"", {})
        self.assertEqual([row["printed"] for row in result["pages"]], [None, "i", "1", "2", "3"])
        self.assertIn("Entry points to 2. The matching heading appears on printed 1 (PDF page 3)", messages(result))
        self.assertNotIn("Entry points to 3", messages(result))
        self.assertEqual(messages(result).count("Possible placeholder"), 2)
        self.assertFalse(result["basis"])
        self.assertNotIn("words", messages(result))

    def test_restarts_uncertain_content_and_lost_text(self):
        extra = [["", "3"], ["4", "Which label belongs here?", "7"], []]
        result = filing.build(dict(INFO, pages=CONTENT + extra, warning=True), b"", {})
        self.assertIn("repeats", messages(result))
        self.assertIn("lacks a unique label", messages(result))
        self.assertIn("Conflicting", messages(result))
        self.assertIn("blank", messages(result))
        self.assertIn("reader reported a warning", messages(result))
        page = filing.build(dict(INFO, pages=[["Not a contents page."]]), b"", {})
        self.assertIn("No entries", messages(page))

    def test_profile_order_required_section_and_effective_limit(self):
        order = dict(date="2026-12-05", source="Scheduling order ¶ 3")
        profile = dict(BASE, order=order, word_limit=2020, max_pdf_pages=4,
                       required_sections=["Reasons", "Certificate"], manual=["Review signatures."])
        count = dict(words=2070, basis="Stated exclusions", role="pdf", sha256=HASH)
        result = filing.build(INFO, b"", dict(profile=profile, editor_count=count))
        text = messages(result)
        self.assertIn("50 over", text)
        self.assertIn("5 physical pages", text)
        self.assertIn("Review signatures.", text)
        self.assertIn("2026-12-05", " ".join(result["basis"]))
        self.assertEqual([r["excerpt"] for r in result["findings"] if r["where"] == "Sections"], ["Certificate"])
        result = filing.build(INFO, b"", dict(profile=profile, editor_count=dict(count, words=2020)))
        self.assertIn("0 remaining", messages(result))
        self.assertIn("No editor count", messages(filing.build(INFO, b"", dict(profile=profile))))

    def test_undated_profile_or_unselected_count_rejected(self):
        for data in [dict(profile=dict(BASE, date="2026-02-29")), dict(profile=dict(BASE, date="today")),
                     dict(profile=dict(BASE, order={})), dict(profile=dict(BASE, word_limit=True)),
                     dict(profile=dict(BASE, source=" ")), dict(profile=dict(BASE, page_points=[400])),
                     dict(editor_count=100), dict(profile=dict(BASE), editor_count=100),
                     dict(prior=[dict(name="Review", sha256="invalid", role="pdf")])]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                filing.build(INFO, b"", data)

    def test_mismatched_fingerprints_and_missing_draft(self):
        same = dict(name="PDF audit", sha256=HASH, role="pdf")
        draft = dict(name="Earlier draft", sha256=HASH, role="draft")
        stale = dict(name="Other file", sha256="b" * 64, role="pdf")
        count = dict(words=2121, role="draft", sha256=HASH, basis="All words")
        opts = dict(prior=[same, draft, stale], profile=dict(BASE, word_limit=1500), editor_count=count)
        text = messages(filing.build(INFO, b"", opts))
        self.assertIn("Same pdf", text)
        self.assertIn("Different pdf", text)
        self.assertIn("No originating draft", text)
        self.assertNotIn("621 over", text)
        self.assertIn("not compared", text)
        text = messages(filing.build(dict(INFO, hashes=dict(pdf=HASH, draft="b"*64)), b"", opts))
        self.assertIn("Different draft", text)
        self.assertNotIn("621 over", text)

    def test_dimension_comparison_and_unavailable_reader(self):
        info = dict(INFO, pages=CONTENT[:2])
        sizes = "Page    1 size: 612 x 792 pts\nPage    2 size: 610 x 780 pts\n"
        with patch.object(filing, "local", return_value=(sizes, False)) as reader:
            filing.build(info, b"", {})
            reader.assert_not_called()
            profile = dict(profile=dict(BASE, page_points=[612, 792]))
            result = filing.build(info, b"", profile)
            self.assertIn("610 × 780", messages(result))
            self.assertNotIn("All 2 pages", messages(result))
            reader.return_value = None
            self.assertIn("Could not measure", messages(filing.build(info, b"", profile)))
            reader.return_value = (sizes.replace("610 x 780", "612 x 792"), False)
            self.assertIn("All 2 pages", messages(filing.build(info, b"", profile)))

    def test_finished_text_is_not_a_placeholder(self):
        for line in ("The court held that “[citation omitted]” applies.", "[name redacted] testified.",
                     "[Page 12] The order followed.", "[page 4]", "What is the court looking at?", "On which page?",
                     "Is that in the JA?", "[date omitted]", "[Name of minor withheld]", "[emphasis added]"):
            with self.subTest(line=line):
                self.assertIsNone(filing.PLACEHOLDER.search(line))
        for line in ("[DATE]", "[cite]", "[citation needed]", "[name of witness]", "[page]", "[insert cite]",
                     "[add record cite]", "See JA ?", "Id. at ??", "at ?", "p. ??", "page ???", "App. ?", "TK", "____"):
            with self.subTest(line=line):
                self.assertTrue(filing.PLACEHOLDER.search(line))

    def test_unfinished_placeholders_survive_finished_labels(self):
        unfinished = ["[CITE 9th Cir. authority]", "[cite 12(b)(6) cases]", "[CITE sealed record]",
                      "[citation needed for sealed declaration]", "[page 4?]", "[cite redacted version]"]
        finished = ["[Page 12]", "[citation omitted]", "[Name of minor withheld]", "[date redacted]"]
        result = filing.build(dict(INFO, pages=[[*unfinished, *finished, "1"]]), b"", {})
        self.assertEqual([row["excerpt"] for row in result["findings"] if row["status"] == "Check"], unfinished)

    def test_broken_authorities_row_does_not_end_contents(self):
        for broken in (["Table of Authorities .........."], ["Table of Authorities", ".......... iv"],
                       ["Table of Authorities", "iv"], ["Table of Authorities . . . . . ."]):
            with self.subTest(broken=broken):
                pages = [["Contents", "Questions Presented ........ ii", *broken,
                          "Summary of the Argument ........ 9", "Argument ........ 12", "i"],
                         ["Questions Presented", "ii"], ["Summary of the Argument", "1"], ["Argument", "2"]]
                result = filing.build(dict(INFO, pages=pages), b"", {})
                self.assertIn("Entry points to 9. The matching heading appears on printed 1", messages(result))
                self.assertIn("Entry points to 12. The matching heading appears on printed 2", messages(result))
                self.assertIn("missing or wrapped", messages(result))

    def test_actual_authorities_heading_can_start_midpage(self):
        pages = [["Table of Contents", "Argument ........ 8", "Conclusion ........ 2",
                  "TABLE OF AUTHORITIES", "Cases", "Doe v. Poe, 12 F.4th 15 (2022) ........ 1", "i"],
                 ["Argument", "1"], ["Conclusion", "2"]]
        result = filing.build(dict(INFO, pages=pages), b"", {})
        self.assertEqual([r["excerpt"] for r in result["findings"] if "contents entry" in r["where"]],
                         ["Argument"])

    def test_table_of_authorities_entries_are_not_contents(self):
        body = "The parties have agreed on the procedural facts in this course exercise."
        pages = [["Table of Contents", "Table of Authorities ........ ii", "Reasons ........ 1", "Relief ........ 3", body, "i"],
                 ["TABLE OF AUTHORITIES", "Cases", "Doe v. Roe, 5 F.3d 1 (1993) .......... 3",
                  "Poe v. Moe, 7 F.3d 9 (1994) .......... 1, 2", body, "ii"],
                 ["Table of Authorities (continued)", "Statutes", "28 U.S.C. § 1291 .......... 2", body, "iii"],
                 ["Rules", "Northmere Rule 4 .......... passim", body, "iv"],
                 ["Reasons", body, "1"],
                 ["Argument", body, "A quoted table read: Fees ........ 2", "2"], ["Relief", body, "3"]]
        result = filing.build(dict(INFO, pages=pages), b"", {})
        found = [(row["where"], row["excerpt"]) for row in result["findings"]]
        # The table ends at the first page with no listing line. A later leader line is compared again.
        self.assertEqual(found, [("PDF page 6 · possible contents entry", "A quoted table read: Fees")])
        # Without a recognized heading the entries are reported as before.
        pages[1][0], pages[2][0] = "Cases and statutes", "Continued"
        result = filing.build(dict(INFO, pages=pages), b"", {})
        self.assertIn("Doe v. Roe, 5 F.3d 1 (1993)", [row["excerpt"] for row in result["findings"]])

    def test_list_bullet_is_distinct_from_unknown_symbols(self):
        body = "The notice shows that a timely request reached the clerk before the hearing."
        result = filing.build(dict(INFO, pages=[["\uf0b7 First point.", body, "1"]]), b"", {})
        self.assertNotIn("damaged", messages(result))
        for bad in ("\uf041\uf042\uf043 " * 8, "Lost \ufffd glyph.", "x \uf0a3 3", "x \uf0b7 3", "\U000f0001"):
            result = filing.build(dict(INFO, pages=[[bad, body, "1"]]), b"", {})
            self.assertIn("damaged", messages(result))

    def test_page_size_allows_fractional_exports(self):
        info = dict(INFO, pages=CONTENT[:2])
        letter = "Page    1 size: 611.976 x 791.968 pts (letter)\nPage    2 size: 612 x 792 pts (letter)\n"
        metric = "Page    1 size: 595.276 x 841.89 pts (A4)\nPage    2 size: 595.32 x 841.92 pts (A4)\n"
        with patch.object(filing, "local", return_value=(letter, False)) as reader:
            text = messages(filing.build(info, b"", dict(profile=dict(BASE, page_points=[612, 792]))))
            self.assertIn("All 2 pages measured 612 × 792 pt, within 0.5 pt.", text)
            self.assertNotIn("Observed", text)
            reader.return_value = (metric, False)
            for size in ([595, 842], [595.276, 841.89]):
                text = messages(filing.build(info, b"", dict(profile=dict(BASE, page_points=size))))
                self.assertIn("All 2 pages", text)
            text = messages(filing.build(info, b"", dict(profile=dict(BASE, page_points=[612, 792]))))
            self.assertEqual(text.count("Observed"), 2)
            self.assertIn("Observed 595.276 × 841.89 pt. Selected size 612 × 792 pt.", text)
            for bad in ([612, True], [0, 792], ["612", 792], [612.0, float("inf")], [612, float("nan")]):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    filing.build(info, b"", dict(profile=dict(BASE, page_points=bad)))

    def test_html_escapes_untrusted_text(self):
        danger = 'TODO <script>alert("unsafe")</script>'
        result = filing.build(dict(INFO, pages=[[danger]]), b"", dict(profile=dict(BASE, name=danger)))
        page = filing_html.render(result).decode("utf-8")
        self.assertNotIn("<script", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("https:", page)
        self.assertNotIn("href=", page)
        self.assertIn("does not certify", page)

    def test_pdf_missing_or_invalid(self):
        for raw in (b"this is not a PDF", b"%PDF-1.4"):
            with self.subTest(raw=raw), patch.object(filing.shutil, "which", return_value=None):
                with self.assertRaises(ValueError):
                    filing.read_pdf(raw)
        with patch.object(filing.shutil, "which", return_value="pdftotext"), patch.object(
                filing.subprocess, "run", side_effect=subprocess.TimeoutExpired("local", 90)):
            with self.assertRaises(ValueError):
                filing.read_pdf(b"%PDF-1.4")

    @unittest.skipUnless(shutil.which("pdftotext"), "Optional local PDF extraction requires pdftotext.")
    def test_cli_binds_export_settings_and_outputs(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            draft = base / "client copy § 3.txt"
            draft.write_bytes(b"Unchanged private draft.")
            export = base / "export #2.pdf"
            original = synthetic()
            export.write_bytes(original)
            reports = []
            for n, provider in enumerate(PROVIDERS):
                work = base / f"§ run {n}"
                work.mkdir()
                settings = work / "checks.json"
                script = provider / "scripts/filing_review.py"

                def call(action, error=None):
                    result = subprocess.run([sys.executable, "-I", "-B", str(script), action, str(work)],
                                            capture_output=True, encoding="utf-8", timeout=45)
                    if error:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn(error, result.stderr)
                        self.assertNotIn("Traceback", result.stderr)
                        self.assertNotIn(str(export), result.stderr)
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        return json.loads(result.stdout)

                inputs = dict(pdf=export.as_posix(), draft=draft.as_posix())
                (work / "inputs.json").write_bytes(filing.encoded(inputs))
                prep = call("prepare")
                self.assertEqual(prep["pages"], 5)
                count = dict(words=2200, role="draft", sha256=prep["hashes"]["draft"], basis="Editor")
                settings.write_bytes(filing.encoded(dict(profile=dict(BASE, word_limit=2000), editor_count=count)))
                reviewed = call("review")
                self.assertEqual(call("validate"), reviewed)
                call("review", "already exists")
                page = (work / "review.html").read_bytes()
                reports.append(page)
                self.assertIn(b"200 over", page)
                self.assertIn(b"Entry points to 2", page)
                self.assertNotIn(str(base).encode("utf-8"), page)
                self.assertEqual(export.read_bytes(), original)
                self.assertEqual(draft.read_bytes(), b"Unchanged private draft.")
                for path in (settings, draft, export, work / "review.html", work / "result.json", work / "packet.json"):
                    data = path.read_bytes()
                    path.write_bytes(b"{}" if path.suffix == ".json" else data + b" changed")
                    call("validate", "changed")
                    path.write_bytes(data)
            self.assertEqual(*reports)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

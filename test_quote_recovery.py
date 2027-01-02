"""Exercise quotation recovery through both independently installed CLIs."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
CLAUDE = ROOT / "claude-code/skills/cite-check/scripts"
CODEX = ROOT / "codex/cite-check/scripts"
sys.path.insert(0, str(CLAUDE))
from utf8_stdio import use_utf8


class QuotationRecovery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_completed_quotes_survive_mixed_and_missing_marks(self):
        paragraphs = [
            '“The first passage ends with a straight quotation mark."[^1] '
            'Then “The next passage must have its own separate source.”[^2]',
            'An opening “was never closed. “This complete quotation still needs to be checked.”[^3]',
            'It was 12" wide. “The court found this measurement essential to its holding.”[^4]',
            '"Straight opening marks may also precede a curly closing mark.”[^5]',
            '“A complete quotation with a “nested phrase” stays together.”[^6]',
            '"The same rule applies to "nested straight quotes" as well."[^7]',
            '“The court held a sign 12" wide satisfied the ordinance.”[^8]',
            '"Regulatory obligations began with a statute enacted in 1998"[^9]',
        ]
        expected = [
            "The first passage ends with a straight quotation mark.",
            "The next passage must have its own separate source.",
            "This complete quotation still needs to be checked.",
            "The court found this measurement essential to its holding.",
            "Straight opening marks may also precede a curly closing mark.",
            "A complete quotation with a “nested phrase” stays together.",
            'The same rule applies to "nested straight quotes" as well.',
            'The court held a sign 12" wide satisfied the ordinance.',
            'Regulatory obligations began with a statute enacted in 1998',
        ]
        notes = [f"[^{n}]: Source {n}." for n in range(1, len(expected) + 1)]
        draft = self.root / "draft.md"
        draft.write_bytes("\n\n".join(paragraphs + notes).encode("utf-8"))
        for package in (CLAUDE, CODEX):
            with self.subTest(package=package):
                output = self.root / "extract.json"
                args = ("--output", output) if package == CODEX else (output,)
                subprocess.run([sys.executable, "-I", package / "extract_cites.py", draft, *args],
                               check=True, capture_output=True, encoding="utf-8")
                quotes = json.loads(output.read_text(encoding="utf-8"))["body_quotes"]
                self.assertEqual([q["quote"] for q in quotes], expected)
                note = "primary_supporting_footnote" if package == CODEX else "footnote"
                self.assertEqual([q[note] for q in quotes], list(range(1, len(expected) + 1)))
                for quote, para in zip(quotes, [paragraphs[0], *paragraphs]):
                    marked = re.sub(r"\[\^(\d+)\]", r"[[FN:\1]]", para)
                    start, end = quote["quote_span"]
                    self.assertEqual(marked[start + 1:end - 1], quote["quote"])

    def verify(self, package, source, quotes):
        raw, batch = self.root / "source.txt", self.root / "items.json"
        raw.write_bytes(source.encode("utf-8"))
        batch.write_bytes(json.dumps([{"quote": q} for q in quotes]).encode("utf-8"))
        result = subprocess.run([sys.executable, "-I", package / "verify_quotes.py", raw, "--json", batch],
                                capture_output=True, encoding="utf-8")
        self.assertIn(result.returncode, (0, 1), result.stderr)
        return json.loads(result.stdout)["results"]

    def test_marked_alteration_across_line_and_page_breaks(self):
        draft = "the jurisdiction of the federal courts . . . [reaches] all cases arising under the laws"
        for gap in ("\n", "\n<<pg. 13>>"):
            passage = (f"the juris-{gap}diction of the federal courts extends to all cases arising under the laws")
            source = f"<<pg. 12>> {passage} of the United States."
            for package in (CLAUDE, CODEX):
                with self.subTest(package=package, gap=gap):
                    result, partial = self.verify(package, source, [draft, draft.replace("the juris", "")])
                    self.assertEqual(result["status"], "altered")
                    self.assertTrue(result["requires_judgment"])
                    self.assertEqual(result["match_excerpt"], passage)
                    self.assertEqual(source[result["match_start"]:result["match_end"]], passage)
                    self.assertEqual(result["page"], 12)
                    self.assertEqual(result.get("page_end"), 13 if "pg." in gap else None)
                    self.assertEqual(partial["status"], "not_found")
                    if package == CODEX:
                        self.assertFalse(result["alteration_reviewed"])
                        self.assertEqual(result["bracket_map"][0]["draft"], "[reaches]")

    def test_compounds_keep_their_word_boundaries(self):
        source = ("Sarbanes-Oxley Act. Dodd–Frank Act. The plaintiff knows—or should know. "
                  "They re-signed an agreement. They estab-lished a rule. "
                  "The work is in\u00ad\neligible for protection. Damages reached $400,000.")
        cases = [
            ("Sarbanes–Oxley Act", "normalized"),
            ("Dodd-Frank Act", "normalized"),
            ("Frank Act", "not_found"),
            ("Dodd", "not_found"),
            ("The plaintiff knows – or should know.", "normalized"),
            ("or should know.", "verbatim"),
            ("They resigned an agreement.", "not_found"),
            ("They established a rule.", "not_found"),
            ("eligible for protection.", "not_found"),
            ("Damages reached $400,", "not_found"),
        ]
        for package in (CLAUDE, CODEX):
            rows = self.verify(package, source, [q for q, _ in cases])
            self.assertEqual(len(rows), len(cases))
            for row, (quote, status) in zip(rows, cases):
                with self.subTest(package=package, quote=quote):
                    self.assertEqual(row["status"], status)
            self.assertNotIn("inline_hyphen_candidate", rows[6])
            self.assertEqual(rows[7]["inline_hyphen_candidate"]["excerpt"], "They estab-lished a rule.")


if __name__ == "__main__":
    use_utf8()
    unittest.main()

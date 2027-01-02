"""Exercise both independently installed Cite-check extractors on the same drafts."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parent
CLAUDE = ROOT / "claude-code/skills/cite-check/scripts"
CODEX = ROOT / "codex/cite-check/scripts"
sys.path.insert(0, str(CLAUDE))
from utf8_stdio import use_utf8
import extract_cites as extract

CITES = (
    "12 F. App’x 345", "13 F. App'x 345", "14 Fed. App’x 345", "15 Fed. App'x 345",
    "55 Mass. 10", "210 Va. 303", "12 Va. App. 303", "120 Tex. 30", "400 Pa. 20",
    "40 Fed. Cl. 9", "90 F.R.D. 20", "9 F. Cas. 20", "2019 U.S. Dist. LEXIS 12345",
    "10 Ill. 2d 5", "10 Ill. 2d 300", "50 Ohio St. 3d 20", "90 Cal. App. 4th 20",
    "90 Cal. Rptr. 2d 20", "90 N.Y.S.2d 20", "4 Wheat. 316", "150 A. 300", "88 B.R. 2",
    "601 U.S. ___", "3 F.4th ____", "144 S. Ct. —", "2025 WL 1234567",
)


class CaseReporters(unittest.TestCase):
    def test_shared_pattern(self):
        self.assertEqual((CLAUDE / "case_reporters.py").read_bytes(), (CODEX / "case_reporters.py").read_bytes())
        # Check the underlying table as well as the generated series.
        reporters = set().union(*extract.citeform._REPORTERS.values())
        reporters.update(extract.citeform._maps()["state_abbrs"])
        self.assertTrue(reporters <= extract.REPORTER_NAMES)
        for reporter in sorted(extract.REPORTER_NAMES):
            with self.subTest(reporter=reporter):
                cite = f"10 {reporter} 5"
                self.assertEqual(extract.find_case_cites(cite), [cite])

    def test_parallel_forms_and_offsets(self):
        text = "4 Wheat. (17 U.S.) 316 (citing Doe v. Roe, 17 U.S. (4 Wheat.) 316)"
        matches = list(extract.iter_case_cites(text))
        self.assertEqual([text[a:b] for a, b, _ in matches],
                         ["4 Wheat. (17 U.S.) 316", "17 U.S. (4 Wheat.) 316"])
        self.assertEqual([c for _, _, c in matches], ["17 U.S. 316"] * 2)
        self.assertEqual(extract.find_case_cites("Vol. 3 A. 5 (1990); 10 Ill. 2d at 6; infra ___"), [])

    def test_markdown_and_word(self):
        note = "(discussing " + "; ".join(f"Doe v. Roe, {cite} (2024)" for cite in CITES) + ")."
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "draft.md"
            md.write_bytes(f"Text.[^1]\n\n[^1]: {note}\n".encode("utf-8"))
            docx = Path(tmp) / "draft.docx"
            ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
            with zipfile.ZipFile(docx, "w") as doc:
                doc.writestr("word/document.xml", f'<w:document {ns}><w:body><w:p><w:r>'
                             '<w:footnoteReference w:id="1"/></w:r></w:p></w:body></w:document>')
                doc.writestr("word/footnotes.xml", f'<w:footnotes {ns}><w:footnote w:id="1">'
                             f'<w:p><w:r><w:t>{note}</w:t></w:r></w:p></w:footnote></w:footnotes>')
            for package in (CLAUDE, CODEX):
                for draft in (md, docx):
                    with self.subTest(package=package, draft=draft):
                        out = Path(tmp) / "out.json"
                        args = ["--output", out] if package == CODEX else [out]
                        result = subprocess.run([sys.executable, package / "extract_cites.py", draft, *args],
                                                capture_output=True, encoding="utf-8")
                        self.assertEqual(result.returncode, 0, result.stderr)
                        data = json.loads(out.read_text(encoding="utf-8"))
                        self.assertCountEqual(data["unique_case_cites"], CITES)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

"""Offline coverage checks for both providers' Reply review passage readers."""

import io
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parent
CODEX = ROOT / "codex/internal-proofread/scripts"
CLAUDE = ROOT / "claude-code/skills/proofread/scripts"
sys.path.insert(0, str(CODEX))
from utf8_stdio import use_utf8
import reply_passages as reader

PROSE = "The witness objected before the hearing and renewed the objection on appeal."


def word(extra="", footer=False):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as package:
        xml = f'''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
        <w:body><w:p><w:pPr><w:pStyle w:val="PrivateStyle"/></w:pPr>
        <w:r><w:t>Argument.</w:t></w:r></w:p>{extra}</w:body></w:document>'''
        package.writestr("word/document.xml", xml.encode("utf-8"))
        if footer:
            package.writestr("word/footer1.xml", b"<footer/>")
    return data.getvalue()


def pdf(*pages):
    """Tiny test PDF with a standard font. No external fixture generator."""
    refs = " ".join(f"{4 + 2*i} 0 R" for i in range(len(pages)))
    objects = ["<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{refs}] /Count {len(pages)} >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for text in pages:
        stream = f"BT /F1 10 Tf 50 750 Td ({text}) Tj ET"
        objects += ["<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    f"/Resources << /Font << /F1 3 0 R >> >> /Contents {len(objects)+2} 0 R >>",
                    f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"]
    body = "%PDF-1.4\n"
    offsets = "0000000000 65535 f \n"
    for number, obj in enumerate(objects, 1):
        offsets += f"{len(body):010} 00000 n \n"
        body += f"{number} 0 obj\n{obj}\nendobj\n"
    size = len(objects) + 1
    return (body + f"xref\n0 {size}\n{offsets}trailer\n<< /Size {size} /Root 1 0 R >>\n"
            f"startxref\n{len(body)}\n%%EOF\n").encode("ascii")


class ReplyPassages(unittest.TestCase):
    def test_parity_and_text(self):
        for name in ("reply_passages.py", "pdf_symbols.py"):
            self.assertEqual((CODEX / name).read_bytes(), (CLAUDE / name).read_bytes())
        for suffix in (".TXT", ".md"):
            result = reader.extract("Argument.\n\n§ 4\tcontrols.".encode("utf-8-sig"), suffix)
            self.assertFalse(result["partial"])
            self.assertEqual(result["passages"][1],
                             {"id": "B2", "location": "Paragraph 2", "text": "§ 4 controls."})

    def test_word_omissions_are_partial(self):
        self.assertFalse(reader.extract(word(), ".docx")["partial"])
        view = reader.extract(word('<w:p><w:r><w:br w:type="page"/></w:r></w:p>', footer=True), ".docx")
        self.assertFalse(view["partial"])
        self.assertIn("footers", " ".join(view["limitations"]))
        data = word("<w:tbl><w:tr><w:tc><w:p><w:r><w:t>PrivateTable</w:t></w:r></w:p></w:tc></w:tr></w:tbl>")
        result = reader.extract(data, ".docx")
        self.assertTrue(result["partial"])
        self.assertTrue(result["limitations"])
        self.assertNotIn("Private", str(result))

    def test_unusable_documents(self):
        for data, suffix in ((b"", ".txt"), (b" ", ".md"), (b"Private", ".docx"), (b"Private", ".rtf")):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError) as error:
                reader.extract(data, suffix)
            self.assertNotIn("Private", str(error.exception))

    def fake_pdf(self, output, stderr=b"", code=0):
        data = b"%PDF-1.4\nPrivate"
        process = subprocess.CompletedProcess([], code, output, stderr)
        with patch.object(shutil, "which", return_value="pdftotext"), patch.object(
                subprocess, "run", return_value=process) as run:
            result = reader.extract(data, ".pdf")
        self.assertEqual(run.call_args.kwargs["input"], data)
        self.assertEqual(run.call_args.args[0][-2:], ["-", "-"])
        self.assertNotIn("Private", str(result))
        return result

    def test_physical_pages_and_paragraphs(self):
        output = f"{PROSE}\r\n\r\n§ 4.\r\n\f\r\n\f{PROSE}\r\n\f9\r\n\f"
        result = self.fake_pdf(output.encode("utf-8"))
        self.assertTrue(result["partial"])
        by_id = {b["id"]: b for b in result["passages"]}
        self.assertEqual(by_id["P1.2"]["text"], "§ 4.")
        self.assertEqual(by_id["P3.1"]["location"], "PDF page 3, block 1")
        for page in (2, 4):
            self.assertIn(f"page {page}", " ".join(result["limitations"]))

    def test_pdf_warning_and_unreadable_text(self):
        output = (PROSE + "\n\f").encode("utf-8")
        self.assertFalse(self.fake_pdf(output)["partial"])
        self.assertTrue(self.fake_pdf(output, b"Private diagnostic")["partial"])
        self.assertTrue(self.fake_pdf(output + b"\xff\f")["partial"])
        for bad in (b"\f\f", b"1\f2\f", b"\xff\f"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.fake_pdf(bad)
        with self.assertRaises(ValueError) as error:
            self.fake_pdf(output, b"Private", 1)
        self.assertNotIn("Private", str(error.exception))

    @unittest.skipUnless(shutil.which("pdftotext"), "Optional pdftotext unavailable")
    def test_poppler_on_in_memory_pdf(self):
        result = reader.extract(pdf(PROSE, "", PROSE, ""), ".PDF")
        self.assertTrue(result["partial"])
        self.assertEqual([b["id"] for b in result["passages"]], ["P1.1", "P3.1"])
        self.assertIn("page 4", " ".join(result["limitations"]))
        with self.assertRaises(ValueError):
            reader.extract(pdf(""), ".pdf")

    def test_symbol_font_bullets_do_not_make_a_page_partial(self):
        listed = PROSE + "\n\n\uf0b7 First point about notice.\n\n\uf0b7 Second point about receipt.\n\f"
        result = self.fake_pdf((listed + PROSE + "\n\f" + listed).encode("utf-8"))
        self.assertFalse(result["partial"])
        self.assertIn("\uf0b7 First point", result["passages"][1]["text"])
        notes = [n for n in result["limitations"] if "Symbol-font" in n]
        self.assertEqual(len(notes), 1)
        self.assertIn("PDF pages 1, 3.", notes[0])
        self.assertNotIn("damaged", " ".join(result["limitations"]))
        # A page set mostly in an unmapped font is still damaged.
        result = self.fake_pdf((PROSE + "\n" + "\uf041\uf042\uf043 " * 12 + "\n\f").encode("utf-8"))
        self.assertTrue(result["partial"])
        self.assertIn("page 1 contains sparse or damaged", " ".join(result["limitations"]))

    def test_bullets_are_recognized_before_joining_lines(self):
        # Native Word List Bullet exported to PDF with LibreOffice, then
        # extracted by pdftotext. Adjacent items need no blank line.
        listed = ("The following dates appear on the face of the record.\r\n"
                  "\uf0b7 The county clerk mailed a letter on March 1. JA 34.\r\n"
                  "  \uf0b7\tThe owner received it on March 6. JA 35.\r\n"
                  "\uf0b7 The sale occurred on March 4. JA 36.\r\n\f")
        view = self.fake_pdf(listed.encode("utf-8"))
        self.assertFalse(view["partial"])
        self.assertIn("PDF page 1", " ".join(view["limitations"]))
        self.assertEqual(view["passages"][0]["text"].count("\uf0b7"), 3)

        dense = self.fake_pdf(("\uf0b7 Item\n" * 20).encode("utf-8"))
        self.assertTrue(dense["partial"])

    def test_unknown_symbols_require_inspection_even_on_dense_pages(self):
        # A Word Symbol-font ≤ can extract as U+F0A3. One lost operator
        # changes the assertion even if all the prose remains legible.
        for line in ("x \uf0a3 3 days", "x \uf0b7 3 days", "\uf0b7joined", "\uf0b7",
                     "\uf041 Unknown", "\uf0b7 The limit is \uf0a3 3", "x \U000f0000 3", "x \U00100000 3"):
            with self.subTest(line=line):
                data = (PROSE * 5 + "\n" + line + "\n\f").encode("utf-8")
                view = self.fake_pdf(data)
                self.assertTrue(view["partial"])
                self.assertIn("uncertain symbol-font text", " ".join(view["limitations"]))

    def test_pdf_tool_failure(self):
        with patch.object(shutil, "which", return_value=None), self.assertRaises(ValueError):
            reader.extract(b"%PDF-1.4", ".pdf")
        for error in (OSError("Private"), subprocess.TimeoutExpired(["Private"], 10)):
            with patch.object(shutil, "which", return_value="pdftotext"), patch.object(
                    subprocess, "run", side_effect=error), self.assertRaises(ValueError) as failure:
                reader.extract(b"%PDF-1.4\nPrivate", ".pdf")
            self.assertNotIn("Private", str(failure.exception))


if __name__ == "__main__":
    use_utf8()
    unittest.main()

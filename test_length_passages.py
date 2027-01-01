"""Synthetic fixtures for the shared read-only length review."""

import io
from pathlib import Path
import sys
import unittest
import zipfile

ROOT = Path(__file__).resolve().parent
CODEX = ROOT / "codex/internal-proofread/scripts"
CLAUDE = ROOT / "claude-code/skills/proofread/scripts"
sys.path.insert(0, str(CODEX))
from length_passages import extract, W
from utf8_stdio import use_utf8


def doc(body, **parts):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, contents in {"document": f"<w:body>{body}</w:body>", **parts}.items():
            xml = f'<w:{name} xmlns:w="{W[1:-1]}">{contents}</w:{name}>'
            z.writestr(f"word/{name}.xml", xml.encode("utf-8"))
    return stream.getvalue()


def p(text, style=""):
    props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{props}<w:r><w:t>{text}</w:t></w:r></w:p>"


class Passages(unittest.TestCase):
    def test_provider_parity(self):
        self.assertEqual((CODEX / "length_passages.py").read_bytes(),
                         (CLAUDE / "length_passages.py").read_bytes())

    def test_normalization_and_blocks(self):
        passages, issues = extract("\ufeffOne\r\n two.\r\n\r\n   § 4.  ".encode("utf-8"), ".TXT")
        self.assertEqual([b["text"] for b in passages], ["One two.", "§ 4."])
        self.assertFalse(issues)
        self.assertTrue(all(b["editable"] for b in passages))
        md = b"# A\n\n> quoted.\n\n~~~js\n\ncode\n~~~\n\nProse.\n\n| A | B |"
        passages, issues = extract(md, ".md")
        self.assertEqual([b["text"] for b in passages if b["editable"]], ["Prose."])
        self.assertTrue(issues)

    def test_notes_are_referenced_only_in_call_order(self):
        body = """<w:p><w:r><w:t>Hold.</w:t><w:footnoteReference w:id="19"/>
            <w:endnoteReference w:id="42"/><w:tab/><w:t>Reason.</w:t>
            <w:footnoteReference w:id="2"/></w:r></w:p>"""
        footnotes = ('<w:footnote w:id="2">' + p("Next.") + '</w:footnote>'
                     '<w:footnote w:id="3">' + p("Orphan.") + '</w:footnote>'
                     '<w:footnote w:id="19">' + p("First.") + p("Again.") + '</w:footnote>')
        endnotes = '<w:endnote w:id="42">' + p("Last.") + '</w:endnote>'
        source = doc(body, footnotes=footnotes, endnotes=endnotes)
        passages, issues = extract(source, ".docx")
        self.assertEqual([(b["id"], b["text"]) for b in passages],
                         [("B1", "Hold.⟦F1⟧⟦E1⟧ Reason.⟦F2⟧"), ("F1", "First."),
                          ("F1.2", "Again."), ("F2", "Next."), ("E1", "Last.")])
        self.assertTrue(all(b["editable"] for b in passages))
        self.assertTrue(any("Printed numbers" in s for s in issues))
        self.assertEqual(extract(source, ".docx"), (passages, issues))
        self.assertEqual(sum("Missing" in s for s in extract(doc(body), ".docx")[1]), 3)

    def test_multi_paragraph_fields_end_before_prose(self):
        body = """
        <w:p><w:r><w:fldChar w:fldCharType="begin"/><w:instrText>SECRET TOC</w:instrText>
          <w:fldChar w:fldCharType="separate"/><w:t>First</w:t></w:r></w:p>
        <w:p><w:r><w:fldChar w:fldCharType="begin"/><w:t>Private instruction</w:t>
          <w:fldChar w:fldCharType="separate"/><w:t>Second</w:t>
          <w:fldChar w:fldCharType="end"/></w:r></w:p>
        <w:p><w:r><w:t>Third</w:t></w:r></w:p>
        <w:p><w:r><w:t>Fourth</w:t><w:fldChar w:fldCharType="end"/></w:r></w:p>
        <w:p><w:fldSimple w:instr="SECRET"><w:r><w:t>Page</w:t></w:r></w:fldSimple></w:p>
        <w:p><w:r><w:t>Case </w:t></w:r>
          <w:hyperlink><w:r><w:t>one</w:t></w:r></w:hyperlink><w:r><w:t>.</w:t></w:r></w:p>
        """
        blocks, limits = extract(doc(body), ".docx")
        self.assertEqual([b["text"] for b in blocks], ["First", "Second", "Third", "Fourth", "Page", "Case one."])
        self.assertEqual([b["editable"] for b in blocks], [False] * 5 + [True])
        self.assertTrue(any("Field results" in s for s in limits))

    def test_unsafe_content_is_omitted_or_context_only(self):
        body = """
        <w:p><w:del><w:r><w:t>deleted</w:t></w:r></w:del>
        <w:ins><w:r><w:t>inserted</w:t></w:r></w:ins></w:p>
        <w:p><w:r><w:t>Visible.</w:t></w:r>
        <w:r><w:rPr><w:vanish/></w:rPr><w:t>private</w:t></w:r></w:p>
        <w:p><w:r><w:txbxContent><w:p><w:r><w:t>box</w:t></w:r></w:p></w:txbxContent></w:r></w:p>
        <w:tbl><w:tr><w:tc><w:p><w:r><w:t>cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
        """ + p("Quotation.", "C1") + p("Private.", "H") + p("Proceed.")
        styles = """
        <w:style w:styleId="C1"><w:basedOn w:val="Q"/></w:style>
        <w:style w:styleId="Q"><w:name w:val="Block Quotation"/></w:style>
        <w:style w:styleId="H"><w:rPr><w:vanish/></w:rPr></w:style>
        """
        blocks, limits = extract(doc(body, styles=styles, header1=p("Header.")), ".docx")
        self.assertEqual([b["text"] for b in blocks], ["inserted", "Visible.", "Quotation.", "Proceed."])
        self.assertEqual([b["editable"] for b in blocks], [False, False, False, True])
        for term in ("Revised", "Hidden", "Headers", "text boxes", "Tables"):
            self.assertTrue(any(term in s for s in limits), term)

    def test_hidden_field_boundaries_still_protect_results(self):
        begin = '<w:r><w:rPr><w:vanish/></w:rPr><w:fldChar w:fldCharType="begin"/></w:r>'
        end = '<w:r><w:rPr><w:vanish/></w:rPr><w:fldChar w:fldCharType="end"/></w:r>'
        field = '<w:p>' + begin + '<w:r><w:fldChar w:fldCharType="separate"/></w:r></w:p>'
        body = field + p("Field result.") + '<w:p>' + end + '</w:p>' + p("Argument.")
        blocks, limits = extract(doc(body), ".docx")
        self.assertEqual([(b["text"], b["editable"]) for b in blocks],
                         [("Field result.", False), ("Argument.", True)])
        self.assertFalse(any("unmatched" in s for s in limits))
        self.assertTrue(any("unmatched" in s for s in extract(doc(field), ".docx")[1]))

    def test_bad_input_does_not_echo_data(self):
        for data, suffix in [(b"private", ".pdf"), (b"private\xff", ".txt"),
                             (b"private", ".docx"), (doc("<private"), ".docx")]:
            with self.assertRaises(ValueError) as failure:
                extract(data, suffix)
            self.assertNotIn("private", str(failure.exception))

    def test_empty_markers_between_paragraphs_are_not_omitted_blocks(self):
        markers = ('<w:bookmarkStart w:id="0" w:name="_GoBack"/><w:bookmarkEnd w:id="0"/><w:proofErr w:type="gramEnd"/>'
                   '<w:commentRangeStart w:id="1"/><w:commentRangeEnd w:id="1"/><w:permStart w:id="2"/><w:permEnd w:id="2"/>')
        passages, issues = extract(doc(p("One.") + markers + p("Two.")), ".docx")
        self.assertEqual([b["text"] for b in passages], ["One.", "Two."])
        self.assertFalse(issues)
        for block in ("<w:tbl><w:tr><w:tc>" + p("Cell") + "</w:tc></w:tr></w:tbl>",
                      "<w:sdt><w:sdtContent>" + p("Control") + "</w:sdtContent></w:sdt>",
                      "<w:customXml>" + p("Custom") + "</w:customXml>",
                      "<w:bookmarkEnd>" + p("Nested") + "</w:bookmarkEnd>", '<w:altChunk/>'):
            with self.subTest(block=block[:12]):
                self.assertIn("non-paragraph blocks are omitted", " ".join(extract(doc(p("One.") + block), ".docx")[1]))


if __name__ == "__main__":
    use_utf8()
    unittest.main()

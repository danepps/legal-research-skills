"""Exercises for both providers, including genuine Word field structures."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
PROVIDERS = (ROOT / "codex/internal-proofread", ROOT / "claude-code/skills/proofread")
sys.path.insert(0, str(PROVIDERS[0] / "scripts"))
import format_brief as fmt
from utf8_stdio import use_utf8

W = "{" + fmt.W + "}"
BRIEF = """# Reply Brief of Quay
## Introduction
The notice came too late.
## Argument
### I. The auction had already ended
#### A. The clerk received the letter
A. Nguyen read *the entire letter* on July 3.
> The sale closed July 2.
## Conclusion
Reverse.
"""
ALL = {"accept_suggestions": True, "changes": {}, "toc_before": "P2"}
NONE = {"changes": {}, "toc_before": None}
STYLES = """
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
<w:style w:type="paragraph" w:styleId="House"><w:name w:val="Our Body"/></w:style>
<w:style w:type="paragraph" w:styleId="H"><w:name w:val="Firm Major"/>
<w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Firm"><w:name w:val="Major"/><w:basedOn w:val="H"/></w:style>
<w:style w:type="paragraph" w:styleId="N"><w:name w:val="List"/>
<w:pPr><w:numPr><w:numId w:val="1"/></w:numPr></w:pPr></w:style>
"""
P = "<w:p><w:r><w:t>Argument</w:t></w:r></w:p>"
RICH = """
<w:p><w:pPr><w:pStyle w:val="Firm"/></w:pPr><w:r><w:t>Introduction</w:t></w:r></w:p>
<w:p><w:hyperlink w:anchor="App"><w:r><w:rPr><w:i/></w:rPr><w:t>App. 7</w:t></w:r></w:hyperlink>
<w:r><w:footnoteReference w:id="7"/></w:r></w:p>
<w:p><w:ins w:id="2"><w:r><w:t>Inserted</w:t></w:r></w:ins></w:p>
<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> TA "A" </w:instrText></w:r>
<w:r><w:fldChar w:fldCharType="end"/></w:r><w:r><w:t>Case</w:t></w:r></w:p>
<w:p><w:pPr><w:pStyle w:val="N"/></w:pPr><w:r><w:t>List</w:t></w:r></w:p>
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Not a heading</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"""
TOC = """
<w:sdt><w:sdtContent><w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>
<w:r><w:instrText> T</w:instrText></w:r><w:r><w:instrText>OC </w:instrText></w:r>
<w:r><w:fldChar w:fldCharType="separate"/></w:r></w:p>
<w:p><w:r><w:t>Old</w:t></w:r></w:p>
<w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:sdtContent></w:sdt>"""


def package(blocks, extra=None):
    parts, _ = fmt.new_package("Argument", False)
    parts[fmt.MAIN] = parts[fmt.MAIN].replace(
        b'<w:p><w:r><w:t xml:space="preserve">Argument</w:t></w:r></w:p>', blocks.encode("utf-8"))
    parts[fmt.STYLES] = f'<w:styles xmlns:w="{fmt.W}">{STYLES}</w:styles>'.encode("utf-8")
    parts.update(extra or {})
    return fmt.pack(parts)


def save(path, data):
    path.write_bytes(fmt.encoded(data))


class Formatting(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def prepare(self, data, ext=".docx", name="one"):
        folder = self.work / name
        folder.mkdir()
        path = folder / ("Counsel’s draft $ § 3" + ext)
        path.write_bytes(data)
        save(folder / "inputs.json", dict(draft=path.as_posix()))
        fmt.run("prepare", folder)
        return folder, path

    def output(self, folder, choices):
        save(folder / "decisions.json", choices)
        result = fmt.run("format", folder)
        self.assertEqual(result, fmt.run("validate", folder))
        return (folder / "formatted.docx").read_bytes()

    def test_identical_if_already_formatted(self):
        data = package(TOC + RICH)
        f, _ = self.prepare(data)
        packet = fmt.read(f, "packet.json")
        self.assertEqual(packet["toc"], "field")
        self.assertEqual(packet["nested_paragraphs"], 4)
        self.assertTrue(packet["preserve_by_default"])
        self.assertTrue(all(r["suggested"] == "keep" for r in packet["paragraphs"].values()))
        self.assertEqual(self.output(f, dict(NONE, accept_suggestions=True)), data)

    def test_repair_preserves_rich_content_and_house_style(self):
        data = package(TOC + RICH, {"word/comments.xml": b"<untouched/>", "word/media/x.png": b"image"})
        f, original = self.prepare(data)
        out = self.output(f, dict(NONE, changes={"P2": "body"}, style_map={"body": "House"}))
        self.assertEqual(original.read_bytes(), data)
        a, b = fmt.unpack(data), fmt.unpack(out)
        for part in a:
            if part != fmt.MAIN:
                self.assertEqual(a[part], b[part])
        old, new = [ET.fromstring(parts[fmt.MAIN]) for parts in (a, b)]
        p = new.find(W + "body").findall(W + "p")[1]
        self.assertEqual(p.find(W + "pPr/" + W + "pStyle").get(W + "val"), "House")
        p.remove(p.find(W + "pPr"))
        self.assertEqual(ET.tostring(old), ET.tostring(new))

    def test_protected_content_and_invalid_roles(self):
        f, _ = self.prepare(package(RICH))
        for key in ("P3", "P4", "P5", "P6", "P99"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.output(f, dict(NONE, changes={key: "body"}))
        for item in (dict(NONE, changes={"P2": "something"}), dict(NONE, accept_suggestions=1),
                     dict(NONE, style_map={"h1": "Normal"}), dict(NONE, style_map={"body": "N"}),
                     dict(NONE, style_map={"body": "Missing"}), dict(NONE, unrequested=True)):
            with self.assertRaises(ValueError):
                self.output(f, item)
        self.assertFalse((f / "formatted.docx").exists())

    def test_existing_contents_are_never_duplicated(self):
        for i, block in enumerate([TOC, '<w:p><w:fldSimple w:instr=" TOC "/></w:p>',
                                   P.replace("Argument", " Table of Contents "),
                                   P.replace("Argument", "Background ....... xi")]):
            f, _ = self.prepare(package(RICH + block), name=str(i))
            with self.assertRaisesRegex(ValueError, "second table"):
                self.output(f, dict(NONE, toc_before="P1"))

    def test_indices_and_bookmark_collisions(self):
        blocks = RICH.replace("<w:hyperlink", '<w:bookmarkStart w:id="1" w:name="BriefPoint2"/>'
                              '<w:bookmarkEnd w:id="1"/><w:hyperlink')
        f, _ = self.prepare(package(blocks))
        output = self.output(f, dict(NONE, toc_before="P1"))
        doc = ET.fromstring(fmt.unpack(output)[fmt.MAIN])
        self.assertEqual([e.get(W + "name") for e in doc.iter(W + "bookmarkStart")],
                         ["BriefPoint3", "BriefPoint2"])
        self.assertEqual([e.get(W + "id") for e in doc.iter(W + "bookmarkEnd")], ["3", "1"])

    def test_plain_draft_preserves_literal_stars(self):
        f, path = self.prepare(b"Argument\r\nA. Nguyen at *12.\r\n", ".txt")
        out = self.output(f, dict(ALL, toc_before="P1"))
        self.assertIn(b"A. Nguyen at *12.", fmt.unpack(out)[fmt.MAIN])
        self.assertEqual(fmt.read(f, "result.json")["contents"], ["P1"])
        self.assertTrue(path.read_bytes().endswith(b"\r\n"))

    def test_new_contents_and_second_pass(self):
        f, _ = self.prepare(BRIEF.encode("utf-8"), ".md")
        out = self.output(f, ALL)
        parts = fmt.unpack(out)
        root = ET.fromstring(parts[fmt.MAIN])
        self.assertEqual(len(list(root.iter(W + "i"))), 1)
        self.assertEqual(fmt.read(f, "result.json")["contents"], ["P2", "P4", "P5", "P6", "P9"])
        fields = [n.text.strip() for n in root.iter(W + "instrText")]
        self.assertEqual(fields[0], r'TOC \o "1-3" \h \z \u')
        self.assertEqual(len(fields), 6)
        self.assertTrue(all(v.startswith("PAGEREF BriefPoint") for v in fields[1:]))
        self.assertEqual([p.get(W + "val") for p in root.iter(W + "pStyle")][:7],
                         ["Title", "TOCHeading", "TOC1", "TOC1", "TOC2", "TOC3", "TOC1"])
        f2, _ = self.prepare(out, name="two")
        self.assertEqual(self.output(f2, dict(NONE, accept_suggestions=True)), out)

    def test_no_overwrites_or_changed_inputs(self):
        f, path = self.prepare(BRIEF.encode("utf-8"), ".md")
        out = self.output(f, ALL)
        with self.assertRaises(ValueError):
            fmt.run("format", f)
        for file in (path, f / "packet.json", f / "formatted.docx", f / "result.json"):
            orig = file.read_bytes()
            file.write_bytes(orig + b" ")
            with self.assertRaises(ValueError):
                fmt.run("validate", f)
            file.write_bytes(orig)
        save(f / "decisions.json", NONE)
        with self.assertRaises(ValueError):
            fmt.run("validate", f)
        self.assertEqual((f / "formatted.docx").read_bytes(), out)

    def test_incompatible_inputs(self):
        for i, data in enumerate([package(P, {"word/vbaProject.bin": b"macro"}),
                                  package(P, {"_xmlsignatures/sig1.xml": b"signature"}),
                                  package(P, {"word/settings.xml":
                                              f'<w:settings xmlns:w="{fmt.W}"><w:trackRevisions/></w:settings>'.encode()}),
                                  package('<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r></w:p>' + P)]):
            with self.assertRaises(ValueError):
                self.prepare(data, name=str(i))

    def test_inherited_hidden_text_cannot_surface_in_contents(self):
        secret = P.replace("</w:p>", '<w:r><w:rPr><w:rStyle w:val="Priv"/></w:rPr>'
                           '<w:t>Internal note</w:t></w:r></w:p>')
        styles = STYLES + """
        <w:style w:type="character" w:styleId="Private"><w:name w:val="Notes"/>
          <w:rPr><w:vanish/></w:rPr></w:style>
        <w:style w:type="character" w:styleId="Priv"><w:basedOn w:val="Private"/></w:style>
        <w:style w:type="paragraph" w:styleId="Editorial"><w:rPr><w:webHidden/></w:rPr></w:style>"""
        f, _ = self.prepare(package(secret + P, {fmt.STYLES:
                             f'<w:styles xmlns:w="{fmt.W}">{styles}</w:styles>'.encode()}))
        self.assertNotIn(b"Internal note", (f / "packet.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "protected"):
            self.output(f, dict(ALL, changes={"P1": "h1"}, toc_before="P1"))
        with self.assertRaises(ValueError):
            self.output(f, dict(NONE, changes={"P2": "body"}, style_map={"body": "Editorial"}))

    def test_cache_needs_two_matching_renders(self):
        f, path = self.prepare(b"Argument\nThe sale closed.\nConclusion\nReverse.", ".txt")
        unpaged = self.output(f, dict(ALL, toc_before="P1"))
        (f / "formatted.pdf").write_bytes(b"original export")
        first = ["Table of Contents", "Argument........", "Conclusion........", "i"]
        last = ["Table of Contents", "Argument........5", "Conclusion........6", "i"]
        contents = [["Argument", "The sale closed.", "5"], ["Conclusion", "Reverse.", "6"]]
        def export(data):
            return {"warning": False, "pages": [first if data == b"original export" else last, *contents]}
        with patch("brief_pages.read_pdf", side_effect=export):
            self.assertFalse(fmt.run("paginate", f)["pages_checked"])
            self.assertEqual((f / "formatted.docx").read_bytes(), unpaged)
            new = (f / "paginated.docx").read_bytes()
            self.assertEqual(fmt.read(f, "pagination.json")["labels"], ["5", "6"])
            self.assertIn(b"<w:t>5</w:t>", fmt.unpack(new)[fmt.MAIN])
            (f / "paginated.pdf").write_bytes(b"new export")
            self.assertTrue(fmt.run("verify-pages", f)["pages_checked"])
            last[1] = "Argument........6"
            with self.assertRaises(ValueError):
                fmt.run("verify-pages", f)
            (f / "paginated.docx").write_bytes(unpaged)
            with self.assertRaisesRegex(ValueError, "Pagination inputs"):
                fmt.run("verify-pages", f)
            self.assertEqual(path.read_bytes(), b"Argument\nThe sale closed.\nConclusion\nReverse.")

    def test_first_heading_required(self):
        f, _ = self.prepare(BRIEF.encode("utf-8"), ".md")
        for where in ("P1", "P4", "P9", "not present"):
            with self.assertRaises(ValueError):
                self.output(f, dict(ALL, toc_before=where))

    def test_split_numbering_for_new_drafts_only(self):
        f, _ = self.prepare(BRIEF.encode("utf-8"), ".md")
        out = self.output(f, dict(ALL, split_numbering=True))
        doc = ET.fromstring(fmt.unpack(out)[fmt.MAIN])
        sections = list(doc.iter(W + "sectPr"))
        self.assertEqual(len(sections), 3)
        self.assertIsNone(sections[0].find(W + "footerReference"))
        for section, form in zip(sections[1:], ("lowerRoman", "decimal")):
            self.assertIsNotNone(section.find(W + "footerReference"))
            self.assertEqual(section.find(W + "pgNumType").attrib, {W + "fmt": form, W + "start": "1"})
        self.assertFalse(list(doc.iter(W + "pageBreakBefore")))
        existing, _ = self.prepare(package(P), name="existing")
        with self.assertRaisesRegex(ValueError, "Split numbering"):
            self.output(existing, dict(ALL, split_numbering=True, toc_before="P1"))
        with self.assertRaisesRegex(ValueError, "Split numbering"):
            self.output(existing, dict(NONE, split_numbering=True))

    def test_unstyled_docx_with_unused_word_defaults(self):
        dormant = STYLES + """
        <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>
        <w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:color w:val="0088FF"/></w:rPr></w:style>"""
        f, _ = self.prepare(package(P + P.replace("Argument", "The City mailed the letter."),
                            {fmt.STYLES: f'<w:styles xmlns:w="{fmt.W}">{dormant}</w:styles>'.encode()}))
        out = self.output(f, dict(ALL, toc_before="P1"))
        self.assertEqual(fmt.read(f, "result.json")["applied"], {"P1": "BriefHeading1", "P2": "BriefBody"})
        self.assertIn(b"0088FF", fmt.unpack(out)[fmt.STYLES])

    def test_builtin_heading_names_fill_only_unstated_levels(self):
        styles = STYLES + """
        <w:style w:type="paragraph" w:styleId="A"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/></w:style>
        <w:style w:type="paragraph" w:styleId="B"><w:name w:val="Heading 2"/></w:style>
        <w:style w:type="paragraph" w:styleId="C"><w:name w:val="HEADING 3"/></w:style>
        <w:style w:type="paragraph" w:styleId="D"><w:name w:val="Heading 4"/></w:style>
        <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="Other style"/></w:style>"""
        def heading(style, title, extra=""):
            props = f'<w:pPr><w:pStyle w:val="{style}"/>{extra}</w:pPr>'
            return P.replace("<w:p>", "<w:p>" + props).replace("Argument", title)
        paragraphs = (heading("A", "Argument") + heading("B", "First point") + heading("C", "Detail")
                      + heading("D", "Smaller") + heading("Heading1", "No level")
                      + heading("A", "Body", '<w:outlineLvl w:val="9"/>') + P.replace("Argument", "Conclusion"))
        def prepare(name, definitions):
            payload = f'<w:styles xmlns:w="{fmt.W}">{definitions}</w:styles>'.encode("utf-8")
            return self.prepare(package(paragraphs, {fmt.STYLES: payload}), name=name)[0]
        f = prepare("no outlines", styles)
        rows = fmt.read(f, "packet.json")["paragraphs"]
        self.assertEqual([rows[f"P{i}"]["outline"] for i in range(1, 7)], ["0", "1", "2", "", "", "9"])
        self.output(f, dict(NONE, changes={"P7": "h1"}, style_map={"h1": "A"}, toc_before="P1"))
        self.assertEqual(fmt.read(f, "result.json")["contents"], ["P1", "P2", "P3", "P7"])
        g = prepare("inherited", styles.replace('<w:basedOn w:val="Normal"/>', '<w:basedOn w:val="BodyLevel"/>')
                    + '<w:style w:type="paragraph" w:styleId="BodyLevel"><w:pPr><w:outlineLvl w:val="9"/></w:pPr></w:style>')
        self.assertEqual(fmt.read(g, "packet.json")["paragraphs"]["P1"]["outline"], "9")

    def test_capitals_follow_the_heading_runs_and_the_toc_style(self):
        for i, (style, runs, printed, entry) in enumerate((
                ("<w:caps/>", "<w:r><w:t>Argument</w:t></w:r>", "ARGUMENT", "Argument"),
                ("<w:smallCaps/>", "<w:r><w:t>Argument</w:t></w:r>", "ARGUMENT", "Argument"),
                ("", "<w:r><w:rPr><w:caps/></w:rPr><w:t>Arg</w:t></w:r><w:r><w:t>ument</w:t></w:r>",
                 "ARGument", "Argument"),
                ("<w:caps/>", '<w:r><w:rPr><w:caps w:val="0"/></w:rPr><w:t>Argument</w:t></w:r>',
                 "Argument", "ARGUMENT"))):
            with self.subTest(style=style, printed=printed, entry=entry):
                styles = STYLES.replace('<w:name w:val="Firm Major"/>',
                                       f'<w:name w:val="Firm Major"/><w:rPr>{style}</w:rPr>')
                if entry == "ARGUMENT":
                    styles += ('<w:style w:type="paragraph" w:styleId="TOC1"><w:name w:val="toc 1"/>'
                               '<w:rPr><w:caps/></w:rPr></w:style>')
                payload = f'<w:styles xmlns:w="{fmt.W}">{styles}</w:styles>'.encode("utf-8")
                para = f'<w:p><w:pPr><w:pStyle w:val="Firm"/></w:pPr>{runs}</w:p>'
                f, _ = self.prepare(package(para, {fmt.STYLES: payload}), name=str(i))
                self.output(f, dict(NONE, toc_before="P1"))
                (f / "formatted.pdf").write_bytes(b"first")
                (f / "paginated.pdf").write_bytes(b"second")
                table = ["TABLE OF CONTENTS", entry + " ... 5", "i"]
                body = [printed, "The sale closed.", "5"]
                with patch("brief_pages.read_pdf", return_value=dict(pages=[table, body], warning=False)):
                    fmt.run("paginate", f)
                    self.assertTrue(fmt.run("verify-pages", f)["pages_checked"])
                    table[1] = "argument ... 5"
                    with self.assertRaises(ValueError):
                        fmt.run("verify-pages", f)
                    table[1] = entry + " ... 5"
                    body[0] = "argument" if printed == "ARGUMENT" else "ARGUMENT"
                    with self.assertRaises(ValueError):
                        fmt.run("verify-pages", f)

    def test_word_special_characters_in_headings(self):
        p = P.replace("Argument", "Rule 2019</w:t><w:noBreakHyphen/><w:t>21 controls</w:t><w:cr/><w:t>here")
        f, _ = self.prepare(package(p))
        out = self.output(f, dict(NONE, changes={"P1": "h1"}, toc_before="P1"))
        main = fmt.unpack(out)[fmt.MAIN]
        self.assertIn("Rule 2019‑21 controls here".encode("utf-8"), main)
        self.assertIn(b"<w:noBreakHyphen/>", main)
        second, _ = self.prepare(package(p.replace("w:cr", "w:sym")), name="symbol")
        with self.assertRaises(ValueError):
            self.output(second, dict(NONE, changes={"P1": "h1"}, toc_before="P1"))

    def test_preserve_authorities_before_first_heading(self):
        toa = P.replace("Argument", "Table of Authorities") + """
        <w:p><w:r><w:fldChar w:fldCharType="begin"/><w:instrText> TO</w:instrText></w:r>
        <w:r><w:instrText>A </w:instrText><w:fldChar w:fldCharType="separate"/></w:r></w:p>
        <w:p><w:r><w:t>Quay v. Harbor</w:t><w:tab/><w:t>7</w:t></w:r></w:p>
        <w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>"""
        f, _ = self.prepare(package(toa + P))
        out = self.output(f, dict(NONE, changes={"P5": "h1"}, toc_before="P1"))
        main = fmt.unpack(out)[fmt.MAIN]
        self.assertLess(main.index(b"Table of Contents"), main.index(b"Table of Authorities"))
        self.assertIn(b"Quay v. Harbor", main)
        self.assertEqual(fmt.read(f, "result.json")["contents"], ["P5"])

    def test_cli_provider_parity(self):
        results = []
        for n, provider in enumerate(PROVIDERS):
            work = self.work / ("work " + str(n))
            work.mkdir()
            draft = self.work / "Quay’s brief $.md"
            draft.write_bytes(BRIEF.encode("utf-8"))
            save(work / "inputs.json", dict(draft=draft.as_posix()))
            save(work / "decisions.json", ALL)
            for step in ("prepare", "format", "validate"):
                p = subprocess.run([sys.executable, "-I", "-B", str(provider / "scripts/format_brief.py"),
                                    step, str(work)], cwd=work, capture_output=True, encoding="utf-8")
                self.assertEqual(p.returncode, 0, p.stderr)
            results.append([(work / n).read_bytes() for n in ("packet.json", "result.json", "formatted.docx")])
        self.assertEqual(*results)
        for name in ("scripts/format_brief.py", "references/format-brief.md"):
            self.assertEqual(*[(p / name).read_bytes() for p in PROVIDERS])


if __name__ == "__main__":
    use_utf8()
    unittest.main()

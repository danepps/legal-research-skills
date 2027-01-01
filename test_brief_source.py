"""Verify fresh Word packages, especially what must remain literal in a legal draft."""

from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
CODEX = ROOT / "codex/internal-proofread/scripts"
CLAUDE = ROOT / "claude-code/skills/proofread/scripts"
sys.path.insert(0, str(CODEX))
from utf8_stdio import use_utf8
from brief_source import new_package

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def contents(parts):
    doc = ET.fromstring(parts["word/document.xml"])
    return ["".join("\t" if el.tag == W + "tab" else el.text for el in p.iter()
                    if el.tag in (W + "tab", W + "t"))
            for p in doc.find(W + "body").findall(W + "p")]


class BriefSource(unittest.TestCase):
    def test_provider_parity(self):
        self.assertEqual((CODEX / "brief_source.py").read_bytes(), (CLAUDE / "brief_source.py").read_bytes())

    def test_plain_text_is_literal(self):
        lines = ["# *Complaint*\t& <w:t>\t ", "", " “§ 5” 🖋", "  ", "> hold", ""]
        parts, roles = new_package("\r\n".join(lines) + "\r\n", False)
        self.assertEqual(roles, ["auto", "keep", "auto", "keep", "auto", "keep"])
        self.assertEqual(contents(parts), lines)
        doc = ET.fromstring(parts["word/document.xml"])
        self.assertEqual(doc.findall(".//" + W + "rPr"), [])
        for element in doc.iter(W + "t"):
            self.assertEqual(element.get("{http://www.w3.org/XML/1998/namespace}space"), "preserve")

    def test_markdown_roles_and_inline_runs(self):
        parts, roles = new_package("# Title\n\n## ARGUMENT\n### I. Rule\n#### A. Evidence\n"
                                   "> “The order.”\n\nSee *Orr v. Dale*, **not** *id.* at *7.\n", True)
        self.assertEqual(roles, ["title", "h1", "h2", "h3", "quote", "auto"])
        self.assertEqual(contents(parts), ["Title", "ARGUMENT", "I. Rule", "A. Evidence",
                                           "“The order.”", "See Orr v. Dale, not id. at *7."])
        doc = ET.fromstring(parts["word/document.xml"])
        self.assertEqual([r.findtext(W + "t") for r in doc.iter(W + "r") if r.find(W + "rPr") is not None],
                         ["Orr v. Dale", "not", "id."])
        self.assertEqual(len(list(doc.iter(W + "i"))), 2)
        self.assertEqual(len(list(doc.iter(W + "b"))), 1)

    def test_markdown_ambiguities_and_gaps(self):
        lines = ["##### No role", "####", "1 * 2 * 3", "at *12–*14", "a*b*c", "*no close",
                 r"\*literal*", "`*x*`", "*****", "", "", "[text](https://example.invalid)",
                 "~~~md", "## Not a heading", "", "*literal*", "~~~", ">10", "   "]
        parts, roles = new_package("\r".join(lines), True)
        self.assertEqual(contents(parts), lines)
        self.assertEqual(roles, ["auto" if line.strip() else "keep" for line in lines])
        self.assertNotIn(b"example.invalid", parts["word/_rels/document.xml.rels"])

    def test_invalid_xml_is_never_silently_removed(self):
        for ch in ("\x00", "\x05", "\ud800", "\ufffe"):
            with self.assertRaisesRegex(ValueError, "Word XML"):
                new_package("Keep" + ch + "me.", False)

    def test_package_layout_and_field(self):
        parts, _ = new_package("Text", False)
        xml = {name: ET.fromstring(blob) for name, blob in parts.items()}
        main = xml["_rels/.rels"][0].get("Target")
        self.assertEqual(main, "word/document.xml")
        rels = {el.get("Id"): "word/" + el.get("Target") for el in xml["word/_rels/document.xml.rels"]}
        self.assertEqual(set(rels.values()), {"word/styles.xml", "word/footer1.xml"})
        overrides = {el.get("PartName") for el in xml["[Content_Types].xml"] if el.get("PartName")}
        self.assertEqual(overrides, {"/" + part for part in [main, *rels.values()]})
        self.assertEqual(len(xml["word/styles.xml"]), 0)
        self.assertIsNone(xml[main].find(".//" + W + "pStyle"))
        section = xml[main].find(".//" + W + "sectPr")
        self.assertEqual(section.find(W + "pgSz").attrib, {W + "w": "12240", W + "h": "15840"})
        for edge in ("top", "bottom", "left", "right"):
            self.assertEqual(section.find(W + "pgMar").get(W + edge), "1440")
        footer = xml[rels[section.find(W + "footerReference").get(R + "id")]]
        self.assertEqual(footer.find(".//" + W + "jc").get(W + "val"), "center")
        self.assertEqual(footer.findtext(".//" + W + "instrText").strip(), "PAGE")
        self.assertEqual([el.get(W + "fldCharType") for el in footer.iter(W + "fldChar")],
                         ["begin", "separate", "end"])
        self.assertFalse(any(el.text for el in footer.iter(W + "t")))


if __name__ == "__main__":
    use_utf8()
    unittest.main()

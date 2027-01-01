"""Structural and preservation checks for brief paragraph styles in both plugins."""
from pathlib import Path
import sys
import unittest
from xml.dom.minidom import parseString

ROOT = Path(__file__).resolve().parent
CODEX = ROOT / "codex/internal-proofread/scripts"
CLAUDE = ROOT / "claude-code/skills/proofread/scripts"
sys.path.insert(0, str(CODEX))
from brief_styles import ROLES, W, ensure_styles, existing_styles
from utf8_stdio import use_utf8


def part(styles=""):
    return parseString(f'<w:styles xmlns:w="{W}">{styles}</w:styles>')


def by_id(doc):
    return {s.getAttributeNS(W, "styleId"): s for s in doc.getElementsByTagNameNS(W, "style")}


def value(style, tag, attribute="val"):
    return style.getElementsByTagNameNS(W, tag)[0].getAttributeNS(W, attribute)


class BriefStyles(unittest.TestCase):
    def test_provider_parity(self):
        self.assertEqual((CLAUDE / "brief_styles.py").read_bytes(), (CODEX / "brief_styles.py").read_bytes())

    def test_native_roles_outline_and_body(self):
        doc = part()
        roles = ensure_styles(doc, reversed(ROLES))
        styles = by_id(parseString(doc.toxml()))
        self.assertEqual(len(styles), len(ROLES))
        self.assertEqual(roles, existing_styles(doc))
        self.assertEqual(styles["Normal"].getAttributeNS(W, "default"), "1")
        for role, ident in roles.items():
            style = styles[ident]
            self.assertEqual(value(style, "rFonts", "ascii"), "Times New Roman")
            self.assertEqual(value(style, "color"), "000000")
            if role in ("h1", "h2", "h3"):
                self.assertEqual(ident, "Heading" + role[1])
                self.assertEqual(int(value(style, "outlineLvl")), int(role[1]) - 1)
                self.assertTrue(style.getElementsByTagNameNS(W, "keepNext"))
                self.assertEqual(value(style, "next"), roles["body"])
            else:
                self.assertEqual(value(style, "outlineLvl"), "9")
        self.assertEqual(value(styles["BriefBody"], "sz"), "28")
        self.assertEqual(value(styles["BriefBody"], "spacing", "line"), "480")
        self.assertEqual(value(styles["BriefBody"], "ind", "firstLine"), "720")
        for style in ("Quote", "FootnoteText", "EndnoteText"):
            self.assertEqual(value(styles[style], "spacing", "line"), "240")
        self.assertEqual(value(styles["Quote"], "ind", "left"), "720")
        self.assertEqual(value(styles["Quote"], "ind", "right"), "720")
        self.assertEqual(value(styles["Footer"], "jc"), "center")

    def test_contents_and_authorities_use_text_measure(self):
        doc = part()
        ensure_styles(doc, ["toc1", "toc2", "toc3", "toa"], width=8200)
        styles = by_id(doc)
        self.assertEqual(set(styles), {"TOC1", "TOC2", "TOC3", "TableofAuthorities"})
        for style in styles.values():
            self.assertEqual(value(style, "tab"), "right")
            self.assertEqual(value(style, "tab", "leader"), "dot")
            self.assertEqual(value(style, "tab", "pos"), "8200")
        self.assertEqual([value(styles[f"TOC{i}"], "ind", "left") for i in (1, 2, 3)], ["0", "360", "720"])
        self.assertEqual(value(styles["TableofAuthorities"], "ind", "hanging"), "360")

    def test_custom_identifiers_preserved_and_only_missing_roles_added(self):
        doc = part('''<w:style w:type="paragraph" w:default="1" w:styleId="N">
            <w:name w:val="Normal"/></w:style>
            <w:style w:type="paragraph" w:styleId="X"><w:name w:val="Heading  1"/>
            <w:rPr><w:b/><w:color w:val="774433"/></w:rPr></w:style>
            <w:style w:type="paragraph" w:styleId="B"><w:name w:val="Body Text"/></w:style>''')
        old = {key: node.toxml() for key, node in by_id(doc).items()}
        roles = ensure_styles(doc, ["h1", "h2", "body"])
        self.assertEqual(roles, {"h1": "X", "h2": "Heading2", "body": "BriefBody"})
        current = by_id(doc)
        self.assertEqual(len(current), 5)
        self.assertEqual({key: current[key].toxml() for key in old}, old)
        self.assertEqual(value(current["Heading2"], "basedOn"), "N")
        self.assertEqual(value(current["Heading2"], "next"), roles["body"])

    def test_fresh_layout_owns_only_conflicting_roles_and_is_repeatable(self):
        doc = part('''<w:style w:type="paragraph" w:styleId="Dormant">
            <w:name w:val="Heading 1"/></w:style>
            <w:style w:type="paragraph" w:styleId="T"><w:name w:val="TOC 1"/></w:style>
            <w:style w:type="paragraph" w:styleId="F"><w:name w:val="Footnote Text"/></w:style>''')
        roles = ensure_styles(doc, ROLES, fresh=True)
        self.assertEqual(roles["h1"], "BriefHeading1")
        self.assertEqual(value(by_id(doc)["BriefHeading1"], "outlineLvl"), "0")
        self.assertEqual(roles["h2"], "Heading2")
        self.assertEqual(roles["toc1"], "T")
        self.assertEqual(roles["footnote"], "F")
        doc = parseString(doc.toxml())
        xml = doc.toxml()
        self.assertEqual(existing_styles(doc), roles)
        self.assertEqual(ensure_styles(doc, ROLES, fresh=True), roles)
        self.assertEqual(ensure_styles(doc, ROLES), roles)
        self.assertEqual(doc.toxml(), xml)

    def test_unrelated_id_does_not_authorize_reuse(self):
        doc = part('''<w:style w:styleId="Heading1" w:type="character"><w:name w:val="Emphasis"/></w:style>
            <w:style w:styleId="TOC1" w:type="paragraph"><w:name w:val="Counsel"/></w:style>''')
        self.assertEqual(existing_styles(doc), {})
        roles = ensure_styles(doc, ["h1", "toc1"])
        self.assertNotIn(roles["h1"], ("Heading1", "TOC1"))
        self.assertNotIn(roles["toc1"], ("Heading1", "TOC1"))
        self.assertEqual(existing_styles(doc), roles)
        self.assertEqual(len(by_id(doc)), 4)

    def test_prefix_and_default_namespace_survive_roundtrip(self):
        for root in (f'<x:styles xmlns:x="{W}" xmlns:w="urn:unrelated"/>',
                     f'<styles xmlns="{W}" xmlns:w="urn:unrelated"/>'):
            with self.subTest(root=root):
                doc = parseString(root)
                roles = ensure_styles(doc, ["title", "h1", "toc1"])
                new_doc = parseString(doc.toxml())
                self.assertEqual(existing_styles(new_doc), roles)
                self.assertEqual(new_doc.documentElement.getAttribute("xmlns:w"), "urn:unrelated")
                self.assertEqual(value(by_id(new_doc)["TOC1"], "tab", "leader"), "dot")

    def test_invalid_request_is_atomic(self):
        doc = part('<w:style w:styleId="Ch" w:type="character"><w:name w:val="TOC 1"/></w:style>')
        xml = doc.toxml()
        for roles, width in ((["h1", "toc1"], 9360), (["h1", "oops"], 9360), (["body"], 0)):
            with self.assertRaises(ValueError):
                ensure_styles(doc, roles, width)
            self.assertEqual(doc.toxml(), xml)
        with self.assertRaises(ValueError):
            ensure_styles(parseString("<styles/>"), ROLES)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

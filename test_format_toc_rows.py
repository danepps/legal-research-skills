"""Word contents rows in drafts with existing styles and empty headings."""

from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET

from test_format_brief import P, STYLES, W, fmt, package, save, use_utf8


HEADING = '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>{}</w:p>'
FIRST = HEADING.format("<w:r><w:t>Argument</w:t></w:r>")
LAST = HEADING.format("<w:r><w:t>Conclusion</w:t></w:r>")
STYLED = STYLES + """
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>
<w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>"""


class WordContentsRows(unittest.TestCase):
    def prepare(self, middle, styles=STYLED):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        draft = folder / "brief.docx"
        definitions = f'<w:styles xmlns:w="{fmt.W}">{styles}</w:styles>'.encode("utf-8")
        parts = fmt.unpack(package(FIRST + P.replace("Argument", "Body.") + middle + LAST,
                                   {fmt.STYLES: definitions}))
        parts[fmt.MAIN] = parts[fmt.MAIN].replace(b'w:gutter="0"', b'w:gutter="360"')
        draft.write_bytes(fmt.pack(parts))
        save(folder / "inputs.json", dict(draft=draft.as_posix()))
        save(folder / "decisions.json", dict(changes={}, toc_before="P1"))
        fmt.run("prepare", folder)
        return folder, parts

    def test_rows_get_local_dot_tabs_at_section_width_without_editing_styles(self):
        styles = STYLED + ''.join(f'<w:style w:styleId="TOC{i}"><w:name w:val="toc {i}"/></w:style>'
                                  for i in (1, 2, 3))
        middle = ''.join(f'<w:p><w:pPr><w:outlineLvl w:val="{i}"/></w:pPr>'
                        f'<w:r><w:t>Point {i}</w:t></w:r></w:p>' for i in (1, 2))
        folder, original = self.prepare(middle, styles)
        self.assertEqual(fmt.run("format", folder), fmt.run("validate", folder))
        parts = fmt.unpack((folder / "formatted.docx").read_bytes())
        before, after = [ET.fromstring(p[fmt.STYLES]) for p in (original, parts)]
        for i in (1, 2, 3):
            path = f'{W}style[@{W}styleId="TOC{i}"]'
            self.assertEqual(ET.tostring(before.find(path)), ET.tostring(after.find(path)))
        body = ET.fromstring(parts[fmt.MAIN]).find(W + "body")
        rows = [p for p in body.findall(W + "p") if p.find(W + "hyperlink") is not None]
        self.assertEqual(len(rows), 4)
        for row in rows:
            tabs = row.findall(f"{W}pPr/{W}tabs/{W}tab")
            self.assertEqual([t.attrib for t in tabs], [{W + "val": "right", W + "leader": "dot",
                                                        W + "pos": "9000"}])
            self.assertEqual(len(row.findall(f"{W}r/{W}tab")), 1)

    def test_only_the_cached_rows_clear_earlier_inherited_tab_stops(self):
        styles = STYLED + """
        <w:style w:type="paragraph" w:styleId="Base"><w:name w:val="House tabs"/>
        <w:pPr><w:tabs><w:tab w:val="left" w:pos="2200"/>
        <w:tab w:val="right" w:pos="9500"/></w:tabs></w:pPr></w:style>
        <w:style w:type="paragraph" w:styleId="TOC1"><w:name w:val="toc 1"/><w:basedOn w:val="Base"/>
        <w:pPr><w:tabs><w:tab w:val="left" w:pos="3600"/></w:tabs></w:pPr></w:style>"""
        folder, original = self.prepare("", styles)
        fmt.run("format", folder)
        parts = fmt.unpack((folder / "formatted.docx").read_bytes())
        for ident in ("Base", "TOC1"):
            path = f'{W}style[@{W}styleId="{ident}"]'
            self.assertEqual(*[ET.tostring(ET.fromstring(p[fmt.STYLES]).find(path)) for p in (original, parts)])
        body = ET.fromstring(parts[fmt.MAIN]).find(W + "body")
        tabs = body.findall(f"{W}p/{W}pPr/{W}tabs")
        self.assertEqual(len(tabs), 2)
        for stops in tabs:
            self.assertEqual([(t.get(W + "val"), t.get(W + "pos")) for t in stops],
                             [("clear", "2200"), ("clear", "3600"), ("right", "9000")])

    def test_empty_heading_stays_in_body_without_becoming_a_contents_entry(self):
        folder, original = self.prepare(HEADING.format(""))
        self.assertEqual(fmt.run("format", folder), fmt.run("validate", folder))
        self.assertEqual(fmt.read(folder, "result.json")["contents"], ["P1", "P4"])
        parts = fmt.unpack((folder / "formatted.docx").read_bytes())
        old, new = [ET.fromstring(p[fmt.MAIN]).find(W + "body").findall(W + "p") for p in (original, parts)]
        self.assertEqual(ET.tostring(old[2]), ET.tostring(new[-2]))
        self.assertEqual(len(new), len(old) + 3)

    def test_empty_does_not_override_other_protections_or_allow_restyling(self):
        for content in ('<w:r><w:rPr><w:vanish/></w:rPr><w:t>Hidden</w:t></w:r>',
                        '<w:fldSimple w:instr="PAGE"/>', '<w:r><w:drawing/></w:r>'):
            with self.subTest(content=content):
                folder, _ = self.prepare(HEADING.format(content))
                with self.assertRaisesRegex(ValueError, "P3 needs manual review"):
                    fmt.run("format", folder)
        folder, _ = self.prepare(HEADING.format(""))
        save(folder / "decisions.json", dict(changes={"P3": "body"}, toc_before="P1"))
        with self.assertRaisesRegex(ValueError, "P3 is protected"):
            fmt.run("format", folder)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

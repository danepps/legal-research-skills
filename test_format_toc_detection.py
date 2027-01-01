"""Distinguish typed contents from other tabbed material on a brief's first pages."""

from pathlib import Path
import tempfile
import unittest

from test_format_brief import ALL, P, STYLES, fmt, package, save, use_utf8


def paragraph(text):
    return P.replace("Argument", text.replace("\t", "</w:t><w:tab/><w:t>"))


class ContentsDetection(unittest.TestCase):
    def prepare(self, data, ext=".docx"):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        source = folder / ("Draft" + ext)
        source.write_bytes(data)
        save(folder / "inputs.json", dict(draft=source.as_posix()))
        fmt.run("prepare", folder)
        return folder, fmt.read(folder, "packet.json")

    def test_cover_and_typed_authorities_allow_new_contents(self):
        for first, ext in (("Case No.\t12345", ".txt"), ("Jane Roe\tDC", ".txt"),
                           ("Quay v. Harbor, 1 U.S. 1\t7", ".docx"),
                           ("Table of Authorities\nCases\nQuay v. Harbor, 1 U.S. 1.....7\n"
                            "Other authorities\nA Report\txii\nAnother Report\t11", ".docx")):
            with self.subTest(first=first):
                rows = first.splitlines() + ["Argument", "Text.", "Conclusion", "Reverse."]
                data = ("\n".join(rows).encode("utf-8") if ext == ".txt" else
                        package("".join(paragraph(row) for row in rows)))
                folder, packet = self.prepare(data, ext)
                self.assertEqual(packet["toc"], "none detected")
                self.assertFalse(packet["preserve_by_default"])
                start = "P1" if first.startswith("Table of Authorities") else "P2"
                save(folder / "decisions.json", dict(ALL, toc_before=start))
                result = fmt.run("format", folder)
                self.assertEqual(result["new_toc_entries"], 2)
                self.assertEqual(result, fmt.run("validate", folder))

    def test_typed_contents_are_still_protected(self):
        for rows in (["Argument .... 1"], ["Background .... xix"], ["Conclusion\t5"],
                     ["Hearing\t2", "History\t3"], ["Disposition\t2", "Disposition"],
                     ["Table of Authorities", "Cases", "Contents", "First point\t1"],
                     ["Table of Authorities", "Cases", "Argument ..... 5"]):
            with self.subTest(rows=rows):
                folder, packet = self.prepare(package("".join(paragraph(s) for s in rows) + P))
                self.assertEqual(packet["toc"], "possible existing contents")
                save(folder / "decisions.json", dict(ALL, toc_before=f"P{len(rows)+1}"))
                with self.assertRaisesRegex(ValueError, "second table"):
                    fmt.run("format", folder)

    def test_invalid_roman_suffix_and_explicit_style(self):
        block = paragraph("the statute says Congress ... did")
        _, packet = self.prepare(package(block + P))
        self.assertEqual(packet["toc"], "none detected")
        style = '<w:style w:type="paragraph" w:styleId="Custom"><w:name w:val="TOC 2"/></w:style>'
        styles = f'<w:styles xmlns:w="{fmt.W}">{STYLES}{style}</w:styles>'
        styled = block.replace("<w:p>", '<w:p><w:pPr><w:pStyle w:val="Custom"/></w:pPr>')
        _, packet = self.prepare(package(styled + P, {fmt.STYLES: styles.encode("utf-8")}))
        self.assertEqual(packet["toc"], "possible existing contents")


if __name__ == "__main__":
    use_utf8()
    unittest.main()

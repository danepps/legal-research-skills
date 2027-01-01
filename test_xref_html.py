"""Offline cross-reference report, including input escaping and script-free use."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
CODEX = ROOT / "codex/internal-proofread"
CLAUDE = ROOT / "claude-code/skills/proofread"
sys.path.insert(0, str(CODEX / "scripts"))
from utf8_stdio import use_utf8
from xref_html import render


def example():
    docs = [dict(id=key, label=label, role=role, sha256=str(i) * 64, partial=False,
                 reviewed=3, total=3, limitations=[], skips=[])
            for i, (key, label, role) in enumerate([("draft", "Reply", "draft"), ("D1", "Record", "appendix")])]
    context = "See JA 22 for the letter. JA 22 also shows the stamp."
    start = context.rindex("JA 22")
    call = dict(at="B1", location="Paragraph 1", context=context, text="JA 22", start=start, end=start+5)
    letter = dict(at="P3.2", location="JA 22 · PDF page 3", text="Unsigned letter.")
    stamp = dict(at="P4.1", location="JA 23 · PDF page 4", text="Filed today.")
    item = dict(id="X1", kind="appendix", status="wrong", call=call, target="Record",
                evidence=[letter], correction=[stamp], assessment="The stamp appears one page later.",
                action="Check the filing stamp on JA 23.")
    return dict(version=1, packet="a" * 64, limited=False, documents=docs, findings=[item], dismissed=2)


class CrossReferenceHTML(unittest.TestCase):
    def test_parity(self):
        for path in ("references/cross-reference-review.html", "scripts/xref_html.py"):
            self.assertEqual((CODEX / path).read_bytes(), (CLAUDE / path).read_bytes(), path)

    def test_static_report_and_repeat_occurrence(self):
        data = example()
        page = render(data).decode("utf-8")
        static = page.split("<script>")[0]
        for phrase in ('<div class="tag">Brief tools</div>', "Mismatch (1)",
                       'href="#ref-1"', '<article id="ref-1"', "Draft · Paragraph 1 · B1",
                       "See JA 22 for the letter. <mark>JA 22</mark> also shows the stamp.",
                       "JA 22 · PDF page 3 · P3.2", "Unsigned letter.", "JA 23 · PDF page 4",
                       "Filed today.", "Cited destination", "Possible correction", "Check the filing stamp",
                       "3 of 3 extracted blocks reviewed", "set aside during review · 2", "Counsel decision for X1",
                       "D1 · Appendix · Record", data["packet"], "@media print", "Print shown", "<noscript>"):
            self.assertIn(phrase, static)
        self.assertNotIn("Limited review", static)
        self.assertEqual(static.count("<mark>"), 1)
        self.assertLess(static.index("Unsigned letter."), static.index("Filed today."))

    def test_inconsistent_highlight_stops_render(self):
        for changes in (dict(start=-1), dict(end=999), dict(text="JA 23"), dict(context="")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                data = example()
                data["findings"][0]["call"].update(changes)
                render(data)

    def test_filters_and_statuses(self):
        data = example()
        for i, (status, kind) in enumerate([("correct", "brief"), ("missing", "internal"),
                                            ("uncertain", "roadmap"), ("unverified", "brief")], 2):
            data["findings"].append(dict(data["findings"][0], id=f"X{i}", kind=kind, status=status,
                                         evidence=[], correction=[]))
        page = render(data).decode("utf-8")
        self.assertEqual(page.count("<article "), 5)
        self.assertIn("Mismatch (1) · Missing target (1) · Ambiguous (1) · Not verified (1) · Verified (1)", page)
        self.assertIn("Limited review", page)
        self.assertIn("Other brief (2)", page)
        self.assertEqual(page.count("Possible correction"), 1)
        self.assertEqual(page.count("Cited destination"), 1)
        self.assertNotIn('href="#ref-2"', page)
        for name in ("status", "kind", "decision"):
            self.assertIn(f'<select id="{name}"', page)

    def test_empty_and_limited_scope(self):
        data = example()
        data["findings"] = []
        data["documents"][0].update(partial=True, limitations=["Image only."], skips=["B2 · Unread."], reviewed=2)
        page = render(data).decode("utf-8")
        for phrase in ("No cross-references were identified", "Limited review", "2 of 3", "B2 · Unread.",
                       "Image only."):
            self.assertIn(phrase, page)
        self.assertNotIn("<article ", page)
        self.assertNotIn("Verified (", page)
        self.assertNotIn('id="quick"', page)

    def test_escape_document_text_and_metadata(self):
        text = '§ $scope & "</script><script>alert(0)</script>'
        escaped = '§ $scope &amp; &quot;&lt;/script&gt;&lt;script&gt;alert(0)&lt;/script&gt;'
        data = example()
        row = data["findings"][0]
        row.update(id=text, target=text, assessment=text, action=text)
        row["call"].update(at=text, location=text, text=text, context=text*3, start=len(text), end=2*len(text))
        for key in ("evidence", "correction"):
            row[key][0].update(at=text, location=text, text=text)
        data["documents"][0].update(label=text, limitations=[text], skips=[text], sha256=text)
        data["packet"] = text
        page = render(data).decode("utf-8")
        self.assertIn(escaped + "<mark>" + escaped + "</mark>" + escaped, page)
        self.assertEqual(page.count("<script>"), 1)
        self.assertEqual(page.split("<script>")[1], render(example()).decode("utf-8").split("<script>")[1])
        self.assertIn("default-src 'none'", page)
        for token in (text, "localStorage", "sessionStorage", "fetch(", "http:", "https:", "innerHTML"):
            self.assertNotIn(token, page)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

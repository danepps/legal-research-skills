"""Check the offline opening-brief review, including the script-free presentation."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
CODEX = ROOT / "codex/internal-proofread"
CLAUDE = ROOT / "claude-code/skills/proofread"
sys.path.insert(0, str(CODEX / "scripts"))
from argument_html import render
from utf8_stdio import use_utf8


def example():
    opening = dict(at="B3", location="Body ¶3", text="The district court excluded the letter.")
    order = dict(at="P1.2", location="PDF page 1, block 2", text="The exhibit duplicates other evidence.")
    documents = [dict(role=role, sha256=str(i) * 64, partial=False, total=3,
                      reviewed=3, limitations=[], skips=[]) for i, role in enumerate(("opening", "order"))]
    route = dict(id="A1", theory="The letter should have come in.", relief="A new trial.",
                 opening=[opening], order=[order])
    finding = dict(id="F1", routes=["A1"], kind="alternative", priority="high", status="gap",
                   question="Does the other testimony supply the same evidence?",
                   assessment="The draft omits the court’s second ground.",
                   action="Compare the witness testimony with the letter.", opening=[opening], order=[order])
    return dict(version=1, packet="a" * 64, limited=False, documents=documents,
                routes=[route], findings=[finding])


class ArgumentHTML(unittest.TestCase):
    def test_parity(self):
        for name in ("references/argument-review.html", "scripts/argument_html.py"):
            self.assertEqual((CODEX / name).read_bytes(), (CLAUDE / name).read_bytes(), name)

    def test_static_report_and_printing(self):
        result = example()
        page = render(result).decode("utf-8")
        static = page.split("<script>")[0]
        self.assertIn("Questions are hypothetical", static)
        self.assertIn("No opposing brief was reviewed", static)
        self.assertIn("does not verify the law or the record", static)
        self.assertIn("Order under review", static)
        self.assertIn("Gap (1)", static)
        self.assertNotIn("Limited review", static)
        self.assertIn("PDF page 1, block 2 · P1.2", static)
        for role in ("order", "opening"):
            text = result["findings"][0][role][0]["text"]
            self.assertEqual(static.count("<blockquote>" + text + "</blockquote>"), 2)
        for item, keys in (("routes", ("theory", "relief")), ("findings", ("question", "assessment", "action"))):
            for key in keys:
                self.assertIn(result[item][0][key], static)
        self.assertIn("Counsel decision for F1", static)
        self.assertIn("@media print", static)
        self.assertIn(".ready .choice p{display:block}", static)
        self.assertIn(result["packet"], static)
        self.assertIn("No findings were listed", render(dict(result, findings=[])).decode("utf-8"))

    def test_limitations_and_opening_only(self):
        result = example()
        result["documents"].pop()
        result["documents"][0].update(reviewed=2, partial=True, limitations=["Hidden runs."],
                                      skips=["B2 · Appendix."])
        result["routes"][0]["order"] = []
        result["findings"][0].update(order=[], status="unassessed")
        result["limited"] = True
        page = render(result).decode("utf-8")
        self.assertLess(page.index("Limited review"), page.index("Not assessed (1)"))
        self.assertIn("Opening brief only. No order supplied.", page)
        self.assertIn("2 of 3 extracted blocks reviewed", page)
        self.assertIn("B2 · Appendix.", page)
        self.assertIn("Hidden runs.", page)
        self.assertNotIn("Order under review", page)

    def test_multi_argument_decision_controls_and_order(self):
        result = example()
        result["routes"].append(dict(result["routes"][0], id="A11"))
        result["findings"][0]["routes"] = ["A1", "A11"]
        for i, status in enumerate(("tension", "check", "covered", "unassessed"), 2):
            result["findings"].append(dict(result["findings"][0], id=f"F{i}", status=status, routes=["A11"]))
        page = render(result).decode("utf-8")
        self.assertEqual(page.count("<article "), 5)
        self.assertIn('href="#F1"', page)
        self.assertIn('href="#F2"', page)
        self.assertIn('href="#F4"', page)
        self.assertNotIn('href="#F3"', page)
        self.assertIn('data-routes="A1 A11"', page)
        self.assertLess(page.index("Counsel decision for F1"), page.index("Counsel decision for F2"))
        self.assertIn("Gap (1) · Tension (1) · Verify (1) · Addressed (1) · Not assessed (1)", page)
        for name in ("route", "status", "priority", "decision"):
            self.assertIn(f'<select id="{name}"', page)

    def test_escaped_text_and_no_external_dependencies(self):
        danger = '§ 4 $filters & "</script><script>void(0)</script>'
        escaped = '§ 4 $filters &amp; &quot;&lt;/script&gt;&lt;script&gt;void(0)&lt;/script&gt;'
        result = example()
        result["findings"][0].update(question=danger, action=danger, assessment=danger)
        result["routes"][0].update(theory=danger, relief=danger)
        result["routes"][0]["opening"][0].update(location=danger, text=danger)
        result["documents"][0].update(limitations=[danger], skips=[danger])
        result["packet"] = danger
        page = render(result).decode("utf-8")
        self.assertEqual(page.count(escaped), 13)
        self.assertEqual(page.count("<script>"), 1)
        self.assertEqual(page.split("<script>")[1], render(example()).decode("utf-8").split("<script>")[1])
        self.assertIn("default-src 'none'", page)
        for token in ("localStorage", "sessionStorage", "fetch(", "http:", "https:", "innerHTML"):
            self.assertNotIn(token, page)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

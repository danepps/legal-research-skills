"""Offline checks for the self-contained reply review delivered by both providers."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
CODEX = ROOT / "codex/internal-proofread"
CLAUDE = ROOT / "claude-code/skills/proofread"
sys.path.insert(0, str(CODEX / "scripts"))
from reply_html import render
from utf8_stdio import use_utf8


def example():
    anchor = dict(at="P1.2", text="Notice arrived on May 14.", location="PDF page 1, block 2")
    opening = dict(anchor, text="The clock runs from service.")
    reply = dict(anchor, text="The notice was timely.")
    documents = [
        dict(role=role, sha256=str(i) * 64, partial=False, total=3,
             reviewed=3, limitations=[], skips=[])
        for i, role in enumerate(("response", "reply", "opening"))
    ]
    issue = dict(id="I1", kind="merits", priority="high", status="partial",
                 point="The response disputes timely notice.",
                 response=[anchor], reply=[reply], opening=[opening],
                 assessment="The reply omits the date of service.",
                 action="Check the service record.")
    flag = dict(id="F1", concern="Check the triggering event.",
                action="Check the opening.", reply=[reply], opening=[opening])
    return dict(version=1, packet="a" * 64, limited=False, documents=documents,
                issues=[issue], flags=[flag])


class ReplyHTML(unittest.TestCase):
    def test_provider_parity(self):
        for name in ("references/reply-review.html", "scripts/reply_html.py"):
            self.assertEqual((CODEX / name).read_bytes(), (CLAUDE / name).read_bytes(), name)

    def test_readable_without_script(self):
        result = example()
        html = render(result).decode("utf-8")
        static = html.split("<script>")[0]
        self.assertEqual(static.count("<article "), 2)
        self.assertIn("Other issues in the reply", static)
        self.assertIn("Partly answered (1)", static)
        self.assertIn("Silence alone", static)
        self.assertNotIn("No opening brief supplied", static)
        self.assertIn("PDF page 1, block 2 · P1.2", static)
        issue = result["issues"][0]
        for role in ("response", "reply", "opening"):
            self.assertIn("<blockquote>" + issue[role][0]["text"] + "</blockquote>", static)
        for text in [issue["point"], issue["assessment"], issue["action"],
                     result["flags"][0]["concern"], result["flags"][0]["action"]]:
            self.assertIn(text, static)
        self.assertLess(static.index(issue["assessment"]), static.index("Counsel decision for I1"))
        self.assertIn("@media print", static)

    def test_literal_text_in_excerpts_scope_and_analysis(self):
        malicious = '§ 4 & $filters </script><script>alert("x")</script>'
        literal = "§ 4 &amp; $filters &lt;/script&gt;&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;"
        result = example()
        result["issues"][0]["response"][0].update(text=malicious, location=malicious)
        result["issues"][0]["point"] = malicious
        result["flags"][0]["action"] = malicious
        result["documents"][0].update(partial=True, limitations=[malicious], skips=[malicious])
        result["limited"] = True
        html = render(result).decode("utf-8")
        self.assertEqual(html.count(literal), 6)
        self.assertEqual(html.count("<script>"), 1)
        self.assertIn("default-src 'none'", html)
        self.assertEqual(html.split("<script>")[1], render(example()).decode("utf-8").split("<script>")[1])

    def test_filtered_review_without_opening(self):
        result = example()
        result["documents"].pop()
        result["flags"].clear()
        result["documents"][1].update(reviewed=2, skips=["B3 · Signature block"])
        result["limited"] = True
        result["issues"][0].update(status="missing", opening=[], reply=[])
        html = render(result).decode("utf-8")
        self.assertIn("Limited review", html)
        self.assertIn("B3 · Signature block", html.split("<details>")[0])
        self.assertNotIn("Opening brief", html)
        self.assertIn("No opening brief supplied", html)
        self.assertIn('data-status="missing" data-priority="high"', html)
        self.assertIn("Leave unanswered by choice", html)
        self.assertEqual(html.count("<blockquote>"), 1)
        self.assertIn("No issues were listed", render(dict(result, issues=[])).decode("utf-8"))


if __name__ == "__main__":
    use_utf8()
    unittest.main()

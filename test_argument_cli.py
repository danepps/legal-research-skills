"""Exercise both Argument review entry points, including a separate order."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
PROVIDERS = (ROOT / "codex/internal-proofread", ROOT / "claude-code/skills/proofread")
sys.path[:0] = [str(PROVIDERS[0] / "scripts"), str(ROOT)]
from utf8_stdio import use_utf8
from test_reply_passages import pdf, word


class ArgumentCLI(unittest.TestCase):
    def test_same_workflow(self):
        for name in ("scripts/brief_review.py", "scripts/argument_review.py", "references/argument-review.md"):
            self.assertEqual(*[(p / name).read_bytes() for p in PROVIDERS])
        for provider in PROVIDERS:
            skill = (provider / "SKILL.md").read_text(encoding="utf-8")
            for mode in ("reply-review", "argument-review", "edit-for-length"):
                self.assertIn(f"references/{mode}.md", skill)

    def call(self, action, error=None):
        result = subprocess.run([sys.executable, "-I", "-B", str(self.script), action, str(self.folder)],
                                capture_output=True, timeout=40, encoding="utf-8")
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def save(self, name, value):
        (self.folder / name).write_bytes(json.dumps(value, ensure_ascii=False).encode("utf-8-sig"))

    def exercise(self, root, order, block):
        draft = root / "Orr’s $1 & § 2.docx"
        original = word("<w:p><w:r><w:t>Notice was received.</w:t></w:r></w:p>"
                        "<w:p><w:r><w:t>Vacate and remand.</w:t></w:r></w:p>", footer=True)
        draft.write_bytes(original)
        adverse = order.read_bytes()
        outputs = []
        for number, provider in enumerate(PROVIDERS):
            self.folder = root / f"run § {number}"
            self.folder.mkdir()
            self.script = provider / "scripts/argument_review.py"
            self.save("inputs.json", dict(opening=draft.as_posix(), order=order.as_posix()))
            packet = self.call("prepare")["packet"]
            self.call("prepare", "already exists")
            route = dict(id="A1", theory="The witness established actual receipt.", relief="Vacate and remand.",
                         opening=[dict(at="B2", text="Notice was received.")])
            scope = dict(opening=[{"from": "B1", "through": "B3", "status": "read"}],
                         order=[{"from": block, "through": block, "status": "read"}])
            self.save("inventory.json", dict(packet=packet, routes=[route], scope=scope))
            index = self.call("index")["index"]
            finding = dict(id="F1", routes=["A1"], kind="alternative", status="gap", priority="high",
                           question="Would proof of receipt answer the timing point?",
                           assessment="The order also rests on timing. <script>danger</script>",
                           action="Check the dates before seeking remand. [Link](https://example.invalid)",
                           opening=route["opening"], order=[dict(at=block, text="the notice was too late")])
            screens = dict(threshold="No additional issue appears.", preservation="Receipt was in issue.",
                           standard="Even accepting receipt, timeliness remains.", record="The order accepts receipt.",
                           merits="Assume the notice was adequate.", alternative=["F1"],
                           prejudice="Timing controls the result.", remedy="The draft requests remand.")
            review = dict(index=index, screens={"A1": screens}, findings=[finding])
            self.save("review.json", review)
            challenge = self.call("check")
            self.assertEqual(challenge["recheck"], ["F1"])
            self.assertFalse(challenge["limited"])
            self.save("verification.json", dict(review=challenge["review"], checks=[]))
            self.call("render", "Second pass")
            self.assertFalse((self.folder / "review.html").exists())
            self.save("verification.json", dict(review=challenge["review"], checks=[
                dict(id="F1", finding="B2 does not state when the notice arrived.")]))
            self.call("render")
            self.assertEqual(self.call("validate"), challenge)
            self.call("render", "already exists")
            saved = [(self.folder / name).read_bytes() for name in ("result.json", "report.md", "review.html")]
            outputs.append(saved)
            for data in saved[1:]:
                self.assertNotIn(str(root).encode("utf-8"), data)
                self.assertNotIn(b"<script>danger", data)
                self.assertIn(b"the notice was too late", data)
            self.assertIn(b"**Assessment** The order", saved[1])
            self.assertNotIn(b"[Link](", saved[1])
            self.assertEqual(draft.read_bytes(), original)
            self.assertEqual(order.read_bytes(), adverse)
            for path in (draft, order, self.folder / "opening.snapshot", self.folder / "order.snapshot"):
                data = path.read_bytes()
                path.write_bytes(data + b" change")
                self.call("validate", "changed")
                path.write_bytes(data)
            (self.folder / "review.html").write_bytes(b"replaced")
            self.call("validate", "saved result has changed")
        self.assertEqual(*outputs)

    def test_word_and_text(self):
        with tempfile.TemporaryDirectory() as directory:
            order = Path(directory) / "order.txt"
            order.write_bytes(b"Even assuming receipt, the notice was too late to permit any relief.")
            self.exercise(order.parent, order, "B1")

    @unittest.skipUnless(shutil.which("pdftotext"), "Requires optional PDF reader.")
    def test_word_and_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            order = Path(directory) / "order.pdf"
            order.write_bytes(pdf("Even assuming receipt, the notice was too late to permit any relief."))
            self.exercise(order.parent, order, "P1.1")


if __name__ == "__main__":
    use_utf8()
    unittest.main()

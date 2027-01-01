"""Run both installed variants on private, synthetic drafts with no opening."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
PROVIDERS = [ROOT / "codex/internal-proofread", ROOT / "claude-code/skills/proofread"]
sys.path.insert(0, str(PROVIDERS[0] / "scripts"))
from utf8_stdio import use_utf8


class ReplyCLI(unittest.TestCase):
    def test_same_protocol(self):
        for name in ("references/reply-review.md", "scripts/reply_review.py"):
            self.assertEqual(*[(provider / name).read_bytes() for provider in PROVIDERS])
        for provider in PROVIDERS:
            self.assertIn("references/reply-review.md", (provider / "SKILL.md").read_text(encoding="utf-8"))

    def save(self, name, value):
        (self.folder / name).write_bytes(json.dumps(value, ensure_ascii=False).encode("utf-8-sig"))

    def invoke(self, action, error=None):
        result = subprocess.run([sys.executable, "-I", "-B", str(self.script), action, str(self.folder)],
                                capture_output=True, encoding="utf-8", timeout=30)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_two_briefs(self):
        for provider in PROVIDERS:
            with self.subTest(provider=provider.name), tempfile.TemporaryDirectory() as directory:
                self.script = provider / "scripts/reply_review.py"
                self.folder = Path(directory) / "§ 2 & notes"
                self.folder.mkdir()
                opposition = Path(directory) / "Appellee’s § 2.md"
                draft = Path(directory) / "draft reply.txt"
                original = b"Even if the rule applies, the agency filed on time."
                draft.write_bytes(original)
                point = "Alternatively, any error was harmless."
                opposition.write_bytes(("Argument\r\n\r\n" + point).encode("utf-8"))
                paths = dict(response=opposition.as_posix(), reply=draft.as_posix())
                self.save("inputs.json", dict(paths, excerpted=["opening"]))
                self.invoke("prepare", "excerpted")
                self.save("inputs.json", dict(paths, excerpted=["reply"]))
                packet = self.invoke("prepare")["packet"]
                self.assertNotIn(original, (self.folder / "response.json").read_bytes())
                issue = dict(id="I1", kind="prejudice", priority="high", point=point,
                             response=[dict(at="B2", text=point)])
                self.save("inventory.json", dict(packet=packet, issues=[issue],
                          other=[{"from":"B1", "through":"B1", "status":"context", "reason":"Heading."}]))
                index = self.invoke("index")["index"]
                answer = dict(id="I1", status="missing", reply=[],
                              assessment="Only the timing excerpt is available.", action="Obtain the remainder.")
                review = dict(index=index, scope={"reply":[{"from":"B1","through":"B1","status":"read"}]},
                              answers=[answer], flags=[])
                self.save("review.json", review)
                self.invoke("check", "unassessed")
                answer["status"] = "unassessed"
                self.save("review.json", review)
                request = self.invoke("check")
                self.assertTrue(request["limited"])
                self.assertEqual(request["recheck"], ["I1"])
                self.save("verification.json", dict(review=request["review"], checks=[]))
                self.invoke("render", "Second pass")
                self.assertFalse((self.folder / "review.html").exists())
                self.save("verification.json", dict(review=request["review"], checks=[
                    dict(id="I1", finding="B1 assumes applicability solely to address timeliness.")]))
                self.invoke("render")
                self.invoke("render", "already exists")
                self.assertEqual(self.invoke("validate"), request)
                report = self.folder / "review.html"
                for name in ("report.md", "review.html"):
                    text = (self.folder / name).read_text(encoding="utf-8")
                    self.assertIn("No opening brief supplied", text)
                    self.assertIn("Only an excerpt", text)
                    self.assertNotIn(str(draft), text)
                report.write_bytes(report.read_bytes() + b"changed")
                self.invoke("validate", "saved result has changed")
                self.assertEqual(draft.read_bytes(), original)


if __name__ == "__main__":
    use_utf8()
    unittest.main()

"""Check portable commands in Codex packages and exercise examples offline."""
import base64
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent / "codex"
sys.path.insert(0, str(ROOT / "cite-check/scripts"))
from utf8_stdio import use_utf8

UNIX = "date grep sed awk cp mv rm mkdir cat ls chmod export source cd echo find head tail wc tee touch".split()
START = re.compile(r"^(?:python3?|py|uvx?|curl(?:\.exe)?|codex|research|pandoc|node|git|"
                   + "|".join(UNIX) + r")\s")
BARE = re.compile(r"""[<>|;&,/'`\\]|\S+\.(?:py|md|jsonl?|txt|pdf|lua)\b|"""
                  r"\b(?:\w*DIR(?:ECTORY)?|DRAFT|DELIVERABLE|DOCX|MARKDOWN|RECORD|URL|PATH|PROJECT|"
                  r"AUDIENCE|REASON|GAIN|QUESTION|ID_OR_DESCRIPTION)\b")


def commands(path):
    text = path.read_text(encoding="utf-8")
    for index, block in enumerate(text.split("```")):
        if index % 2:
            lines = block.splitlines()
            shell = lines and lines[0] in {"sh", "bash", "powershell", "zsh"}
            for raw in lines[1:]:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if shell or START.match(line):
                    yield line
                elif line.startswith("--"):
                    # Option tables use two spaces before prose and | between choices.
                    example = re.split(r"\s{2,}", line)[0]
                    yield from example.split("|")
        else:
            for span in re.findall(r"`([^`]+)`", block):
                if span != "py -3" and (START.match(span) or re.match(r"--[\w-]+[ =]", span)):
                    yield span


def portable(line):
    outside = re.sub(r'"[^"]*"', '""', line)
    return not (
        line.split()[0] in UNIX or re.match(r"^(?:py|python)\s", line)
        or "\n" in line or "$" in line or "~/" in line or "~\\" in line
        or outside.count('"') % 2 or BARE.search(outside)
    )


class ShellCommands(unittest.TestCase):
    def test_markdown(self):
        total = 0
        for skill in sorted(ROOT.glob("*/SKILL.md")):
            note = skill.read_text(encoding="utf-8")
            for phrase in ("python3` does not start Python", "Bash, zsh and PowerShell",
                           "single quotes instead of double", "straight or curly single quotation mark typed twice"):
                self.assertIn(phrase, note[:1800], skill)
            for path in skill.parent.rglob("*.md"):
                for line in commands(path):
                    total += 1
                    with self.subTest(file=path.relative_to(ROOT), command=line):
                        self.assertTrue(portable(line))
                        if line.startswith("curl "):
                            self.assertIn("curl.exe", note)
        print(f"Checked {total} commands and option examples")
        self.assertGreaterEqual(total, 75)

    def test_reject_regressions(self):
        for bad in ("date +%F", "grep x", "sed -n", "cp a b", "mkdir -p x", "python3 x.py",
                    "python3 <skill-dir>/x.py", "python3 - \\", "python3 - <<EOF", "python3 - $(x)",
                    'python3 - > "file"', "python3 - && echo", "python3 - 'name'", 'python3 "~/x.py"',
                    "--keys K1,K2", "--url https://example.org", "--output RUN_DIR", "--file DRAFT"):
            self.assertFalse(portable(bad), bad)
        self.assertTrue(portable('curl "https://example.org/?a=1&b=2" -o "draft file.pdf"'))

    def test_powershell(self):
        shells = [path for name in ("pwsh", "powershell") if (path := shutil.which(name))]
        if not shells:
            self.skipTest("PowerShell unavailable")
        cli = ROOT / "deep-research/references/cli-interface.md"
        zotero = ROOT / "build-zotero-library/SKILL.md"
        for shell in shells:
            with self.subTest(shell=shell), tempfile.TemporaryDirectory(prefix="Codex — ") as tmp:
                folder = Path(tmp)

                def run(path, marker, replacements):
                    line, = [cmd for cmd in commands(path) if marker in cmd]
                    for key, value in replacements.items():
                        line = line.replace(key, value)
                    python = sys.executable.replace("'", "''")
                    script = f"& '{python}' " + line.removeprefix("python3 ") + "\nexit $LASTEXITCODE"
                    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
                    result = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                                            cwd=folder, capture_output=True, encoding="utf-8")
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return json.loads(result.stdout)

                (folder / "REQUEST.json").write_bytes(b'{"question":"Why?","depth":"focused","cutoff":"2026-08-04"}')
                (folder / "USAGE.json").write_bytes(b'{"tool_calls":1,"sources":1}')
                paths = {"<skill-dir>": cli.parents[1].as_posix(), "RUN_DIRECTORY": "run folder"}
                run(cli, " init ", paths)
                state = run(cli, " checkpoint ", paths)
                self.assertEqual(state["cumulative_usage"]["tool_calls"], 1)
                self.assertEqual(state["cumulative_usage"]["sources"], 1)

                # Capture argv in place of contacting Zotero.
                scripts = folder / "scripts"
                scripts.mkdir()
                for name in ("init_run.py", "verify_items.py", "attach_pdf.py"):
                    (scripts / name).write_bytes(b"import json, sys\nprint(json.dumps(sys.argv[1:]))\n")
                args = {"<skill-dir>": folder.as_posix(), "<run-dir>": "run folder"}
                keys = run(zotero, " --keys ", {**args, "<K1,K2,...>": "K1,K2,K3"})
                self.assertIn("K1,K2,K3", keys)
                self.assertIn("run folder/verification.json", keys)
                url = "https://example.org/p?a=1&b=2"
                self.assertIn(url, run(zotero, " --url ", {**args, "<pdf-url>": url}))
                words = "O’Brien's “fee” $1.50"
                literal = "'" + re.sub("['‘’]", lambda m: m[0] * 2, words) + "'"
                self.assertIn(words, run(zotero, " --request ", {**args, '"<user request>"': literal}))
                print(f"{shell}: init, checkpoint, keys, URL and free text passed")


if __name__ == "__main__":
    use_utf8()
    unittest.main()

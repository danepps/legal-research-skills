"""Check portable commands in Codex packages and exercise examples offline."""
import argparse
import base64
from contextlib import redirect_stdout, redirect_stderr
import hashlib
import io
import os
import shlex
import runpy
from unittest.mock import patch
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


WORDS = "O’Brien's ‘fee’ “quoted” \"hi\" $1.50 " + chr(96) + " 50% \\ & 東京\r\nمرحبا"
FREE = re.compile(
    r"--(?:collection-name|identity-locator|identity-reason|question|jurisdiction|producer|"
    r"model|subagents|reason|expected-gain|evidence-gain|audience|data|name|detail|next-action|"
    r"gate-note|assumption|(?:resolve-)?(?:blocker|unresolved)|usage)(?=[ =])"
    r'|--library[ =](?!"?(?:ID\b|(?:user|group):|\d+\b))'
    r'|--event[ =](?!source_added\b)'
    r'|--request[ =](?!"[^"]+\.json")'
    r'|(?:check_cite|case_history|courtlistener_treatment)\.py"?\s+(?!--|"cluster:)'
    r'|verify_quotes\.py"?\s+"[^"]+"\s+(?!--)'
    r'|(?:prepare_run_options|init_run)\.py"?\s+(?!--(?:draft-file|project-dir)\b)'
    r'|--[\w-]+-file[ =](?!"[^"]+/[^"]+")'
    r'|^research (?!--)|BOUNDED TASK AND RETURN SCHEMA'
)


def portable(line):
    outside = re.sub(r'"[^"]*"', '""', line)
    return not (
        FREE.search(line) or line.split()[0] in UNIX or re.match(r"^(?:py|python)\s", line)
        or "\n" in line or "$" in line or "~/" in line or "~\\" in line
        or outside.count('"') % 2 or BARE.search(outside)
    )


DRAFT = "Brief $5 `n O'Brien “fees” — 東京.md"


def write_path(path, draft):
    path.write_bytes(("\ufeff" + str(draft) + "\r\n").encode("utf-8"))


def shells():
    required = {name.strip() for name in os.getenv("SHELL_TEST_REQUIRE", "").split(",") if name.strip()}
    names = ["pwsh", "powershell"]
    if os.name != "nt":
        names.extend(["sh", "bash", "zsh"])
    found = {name: path for name in names if (path := shutil.which(name))}
    missing = required - found.keys()
    if missing:
        raise AssertionError(f"Required shells missing: {missing}")
    if not found:
        raise unittest.SkipTest("No supported shell installed")
    return found.values()


def is_powershell(shell):
    return Path(shell).stem.lower() in {"pwsh", "powershell"}


def execute(shell, line, folder, env=None):
    args = line.removeprefix("python3 ")
    if is_powershell(shell):
        python = sys.executable.replace("'", "''")
        script = "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)\n"
        script += f"& '{python}' " + args + "\nexit $LASTEXITCODE"
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        command = [shell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
    else:
        command = [shell, "-c", shlex.quote(sys.executable) + " " + args]
    result = subprocess.run(command, cwd=folder, env=env, capture_output=True, encoding="utf-8")
    if result.returncode:
        raise AssertionError(result.stderr)
    return result.stdout


class ShellCommands(unittest.TestCase):
    def test_markdown(self):
        total = 0
        for skill in sorted(ROOT.glob("*/SKILL.md")):
            note = skill.read_text(encoding="utf-8")
            for phrase in ("python3` does not start Python", "Bash, zsh and PowerShell",
                           "Keep free text", "file-writing tool", "UTF-8"):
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
        for bad in ('python3 "init_run.py" "DRAFT"', 'python3 "prepare_run_options.py" "<draft>"',
                    '--request-file "REQUEST.txt"', 'python3 <that file> status',
                    '--library "ID_OR_DESCRIPTION"', '--name="A v. B"', '--request "<user request>"',
                    'python3 "check_cite.py" "CITATION"', '--event "Some text"', '--reason "REASON"',
                    'python3 "verify_quotes.py" "source.txt" "QUOTATION"',
                    'research "QUESTION"', '--gate-note currentness="some note"', "date +%F", "grep x", "sed -n", "cp a b", "mkdir -p x", "python3 x.py",
                    "python3 <skill-dir>/x.py", "python3 - \\", "python3 - <<EOF", "python3 - $(x)",
                    'python3 - > "file"', "python3 - && echo", "python3 - 'name'", 'python3 "~/x.py"',
                    "--keys K1,K2", "--url https://example.org", "--output RUN_DIR", "--file DRAFT"):
            self.assertFalse(portable(bad), bad)
        self.assertTrue(portable('curl "https://example.org/?a=1&b=2" -o "draft file.pdf"'))

    def test_reader(self):
        from text_arguments import read_text_argument
        copies = list(ROOT.glob("*/scripts/text_arguments.py"))
        self.assertEqual(len(copies), 5)
        self.assertEqual(len({p.read_bytes() for p in copies}), 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "words.txt"
            for ending in ("", "\r\n", "\n", "\r"):
                value = "  " + WORDS + "\n  "
                path.write_bytes(("\ufeff" + value + ending).encode("utf-8"))
                self.assertEqual(read_text_argument(path), value)
            path.write_bytes(b"\xef\xbb\xbf\xef\xbb\xbf x\n\n")
            self.assertEqual(read_text_argument(path), "\ufeff x\n")
            path.write_bytes(b"\xff")
            with self.assertRaisesRegex(argparse.ArgumentTypeError, "UTF-8"):
                read_text_argument(path)

    def test_file_options(self):
        # Compare parser output before network calls, timestamps or side effects.
        cases = [
            ("build-zotero-library", "init_run", "--project-dir project", "request collection-name"),
            ("internal-proofread", "publish_report", "run --tokens 20", "model subagents"),
            ("cite-check", "prepare_run_options", "draft --output preview", "library"),
            ("cite-check", "local_lookup", "run", "identity-locator identity-reason"),
            ("legal-research-memo", "init_research_run", "--mode doctrinal --effort standard",
             "question jurisdiction producer"),
            ("legal-research-memo", "checkpoint_run", "run --phase frame",
             "event detail next-action assumption blocker unresolved resolve-blocker resolve-unresolved gate-note"),
            ("deep-research", "research_run", "lane-followup run id", "reason expected-gain"),
            ("deep-research", "research_run", "budget-expand run --new-lane-limit 4", "reason evidence-gain"),
            ("deep-research", "research_run", "checkpoint run", "event reason data"),
            ("deep-research", "research_run", "lane-finish run id --status completed", "reason"),
            ("cite-check", "check_cite", "", "citation name"),
            ("legal-research-memo", "check_cite", "", "citation name"),
            ("cite-check", "case_history", "", "citation"),
            ("legal-research-memo", "courtlistener_treatment", "", "citation"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "free text.txt"
            path.write_bytes(("\ufeff" + WORDS + "\r\n").encode("utf-8"))
            for skill, script, fixed, fields in cases:
                scripts = ROOT / skill / "scripts"
                with self.subTest(skill=skill, script=script, fixed=fixed), patch.object(
                        sys, "path", [str(scripts), *sys.path]), patch.dict(sys.modules):
                    main = runpy.run_path(str(scripts / (script + ".py")))["main"]
                    parse = argparse.ArgumentParser.parse_args

                    def capture(parser):
                        args = parse(parser)
                        if "citation" in fields:
                            return args
                        print(vars(args))
                        raise SystemExit(0)

                    def invoke(argv, expected=0):
                        out, err = io.StringIO(), io.StringIO()
                        with patch.object(sys, "argv", [script, *fixed.split(), *argv]), \
                                patch.object(argparse.ArgumentParser, "parse_args", capture), \
                                redirect_stdout(out), redirect_stderr(err):
                            try:
                                code = main()
                            except SystemExit as exc:
                                code = exc.code
                        self.assertEqual(code, expected, err.getvalue())
                        return err.getvalue() if expected else out.getvalue()

                    # Exercise positional normalization too, replacing only external lookups.
                    main.__globals__.update(token=lambda: True, screen=lambda *a: a,
                                            build_history=lambda *a: a, build_report=lambda *a: a)
                    direct, files = [], []
                    for field in fields.split():
                        if field != "citation":
                            direct.append("--" + field)
                        direct.append(WORDS)
                        files.extend(["--" + field + "-file", str(path)])
                    output = invoke(direct)
                    self.assertIn("東京", output)
                    self.assertEqual(output, invoke(files))
                    for field in fields.split():
                        extra = ([] if field == "citation" else ["--" + field]) + [WORDS]
                        self.assertRegex(invoke(extra + files, 2), "not allowed|cannot be combined")

    def test_draft_options(self):
        for skill, script in (("cite-check", "prepare_run_options"), ("cite-check", "init_run"),
                              ("internal-proofread", "init_run")):
            with self.subTest(skill=skill, script=script), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                draft = root / DRAFT
                draft.write_bytes(b"A brief on the merits.")
                path = root / "draft-path.txt"
                option = ["--draft-file", str(path)]

                def invoke(arguments, label, error=None):
                    out = root / label
                    flags = (["--output", str(out), "--defaults", "--no-zotero"]
                             if script == "prepare_run_options" else ["--run-dir", str(out)])
                    result = subprocess.run([sys.executable, str(ROOT / skill / "scripts" / (script + ".py")),
                                             *arguments, *flags], cwd=root, capture_output=True, encoding="utf-8")
                    self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
                    if error:
                        self.assertIn(error, result.stderr)
                        return
                    if out.is_dir():
                        out /= "run-manifest.json"
                    data = json.loads(out.read_text(encoding="utf-8"))
                    if script == "init_run":
                        self.assertEqual(Path(data["original_draft_path"]), draft)
                    return data["draft_sha256"]

                invoke([], "missing", "required")
                invoke(option, "missing", "cannot read UTF-8 file")
                for value in (b"", b"a\nb", b"a\r", b"  "):
                    path.write_bytes(value + b"\r\n")
                    invoke(option, "bad", "one path, on one line")
                write_path(path, draft)
                invoke([str(draft), *option], "both", "not allowed")
                self.assertEqual(invoke([str(draft)], "direct"), invoke(option, "file"))

    def test_install(self):
        page = (ROOT.parent / "INSTALL.md").read_text(encoding="utf-8")
        section = page.split("## 3. Codex\n")[1].split("## 4. Finish")[0]
        self.assertIn("## 4. Finish", page)
        examples = re.findall(r"python3 (?:-c |\"<setup file>\")[^\n`]+", section)
        self.assertEqual(len(examples), 4)
        for line in examples:
            self.assertTrue(portable(line), line)
        download, = [cmd for cmd in examples if "urlretrieve" in cmd]
        status, = [cmd for cmd in examples if cmd.endswith(" status")]
        source = ROOT.parent / "claude-code/skills/setup"
        url = "https://raw.githubusercontent.com/danepps/legal-research-skills/main/claude-code/skills/setup/"
        self.assertIn(url, download)
        download = download.replace(url, source.as_uri() + "/")
        configure, = [cmd for cmd in examples if " source-folder " in cmd]
        for shell in shells():
            with self.subTest(shell=shell), tempfile.TemporaryDirectory(prefix="home — user ") as tmp:
                home = Path(tmp).resolve()
                env = os.environ.copy()
                env.update(dict.fromkeys(("HOME", "USERPROFILE", "TMPDIR", "TEMP", "TMP"), str(home)))
                for key in ("COURTLISTENER_API_TOKEN", "COURTLISTENER_TOKEN"):
                    env.pop(key, None)
                setup = Path(execute(shell, download, home, env).strip())
                self.assertEqual(setup.parent.parent.resolve(), home)
                self.assertTrue(setup.parent.name.startswith("lrs-setup-"))
                self.assertEqual(setup.name, "setup.py")
                for name in ("setup.py", "utf8_stdio.py"):
                    self.assertEqual((setup.parent / name).read_bytes(), (source / name).read_bytes())
                result = json.loads(execute(shell, status.replace("<setup file>", setup.as_posix()), home, env))
                setting = Path(result["source_folder"]["setting_file"]).resolve()
                self.assertTrue(setting.is_relative_to(home))
                pdfs = home / "Research — PDFs"
                pdfs.mkdir()
                line = configure.replace("<setup file>", setup.as_posix()).replace("<existing folder>", pdfs.as_posix())
                execute(shell, line, home, env)
                self.assertEqual(Path(setting.read_text(encoding="utf-8").strip()), pdfs)

    def test_shell_examples(self):
        cli = ROOT / "deep-research/references/cli-interface.md"
        zotero = ROOT / "build-zotero-library/SKILL.md"
        for shell in shells():
            with self.subTest(shell=shell), tempfile.TemporaryDirectory(prefix="Codex — ") as tmp:
                folder = Path(tmp)

                def run(path, marker, replacements, *, expect_json=True):
                    line, = [cmd for cmd in commands(path) if marker in cmd]
                    for key, value in replacements.items():
                        line = line.replace(key, value)
                    output = execute(shell, line, folder)
                    if expect_json:
                        return json.loads(output)

                draft = folder / DRAFT
                draft.write_bytes(b"A brief on the merits.")
                for skill, hidden, marker in (
                    ("internal-proofread", ".codex-proofread", 'init_run.py" --draft-file "<preflight-dir>/draft-path.txt"'),
                    ("cite-check", ".codex-memo", "prepare_run_options.py"),
                ):
                    pre = folder / hidden / "preflight/test"
                    pre.mkdir(parents=True)
                    write_path(pre / "draft-path.txt", draft)
                    skill_dir = ROOT / skill
                    line = next(cmd for cmd in commands(skill_dir / "SKILL.md") if marker in cmd)
                    line = line.replace("<skill-dir>", skill_dir.as_posix()).replace("<preflight-dir>", pre.as_posix())
                    if skill == "cite-check":
                        line += " --no-zotero --defaults"
                    execute(shell, line, folder)
                    if skill == "internal-proofread":
                        record, = (folder / hidden / "runs").glob("*/run-manifest.json")
                    else:
                        record = pre / "PREVIEW.json"
                    result = json.loads(record.read_text(encoding="utf-8"))
                    self.assertEqual(result["draft_sha256"], hashlib.sha256(draft.read_bytes()).hexdigest())
                    if skill == "internal-proofread":
                        self.assertEqual(Path(result["original_draft_path"]), draft.resolve())
                if is_powershell(shell):
                    probe = 'python3 -c "import sys,json; print(json.dumps(sys.argv[1]))" "' + DRAFT + '"'
                    self.assertNotEqual(json.loads(execute(shell, probe, folder)), DRAFT)

                pre = folder / ".codex-memo/preflight/deep"
                pre.mkdir(parents=True)
                (pre / "REQUEST.json").write_bytes(b'{"question":"Why?","depth":"focused","cutoff":"2026-08-04"}')
                paths = {"<skill-dir>": cli.parents[1].as_posix(), "RUN_DIRECTORY": ".codex-memo/runs/deep",
                         "<preflight-dir>": pre.as_posix()}
                run(cli, " init ", paths)
                (folder / paths["RUN_DIRECTORY"] / "USAGE.json").write_bytes(b'{"tool_calls":1,"sources":1}')
                state = run(cli, " checkpoint ", paths)
                self.assertEqual(state["cumulative_usage"]["tool_calls"], 1)
                self.assertEqual(state["cumulative_usage"]["sources"], 1)

                # Capture argv in place of contacting Zotero.
                scripts = folder / "scripts"
                scripts.mkdir()
                for name in ("verify_items.py", "attach_pdf.py"):
                    (scripts / name).write_bytes(b"import json, sys\nprint(json.dumps(sys.argv[1:]))\n")
                args = {"<skill-dir>": folder.as_posix(), "<run-dir>": "run folder"}
                keys = run(zotero, " --keys ", {**args, "<K1,K2,...>": "K1,K2,K3"})
                self.assertIn("K1,K2,K3", keys)
                self.assertIn("run folder/verification.json", keys)
                url = "https://example.org/p?a=1&b=2"
                self.assertIn(url, run(zotero, " --url ", {**args, "<pdf-url>": url}))
                folder = folder / "zotero project"
                pre = folder / ".codex-zotero/preflight/test"
                pre.mkdir(parents=True)
                for name in ("REQUEST.txt", "COLLECTION-NAME.txt"):
                    (pre / name).write_bytes(("\ufeff" + WORDS + "\r\n").encode("utf-8"))
                run(zotero, " --request-file ", {"<skill-dir>": zotero.parent.as_posix(),
                          "<project-dir>": folder.as_posix(), "<preflight-dir>": pre.as_posix(), "<id>": "123"}, expect_json=False)
                self.assertEqual(list(folder.iterdir()), [folder / ".codex-zotero"])
                run_dir, = (folder / ".codex-zotero" / "runs").iterdir()
                saved = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["request"], WORDS)
                self.assertEqual(saved["collection"]["name"], WORDS)
                print(f"{shell}: init, checkpoint, keys, URL and free text passed")


if __name__ == "__main__":
    use_utf8()
    unittest.main()

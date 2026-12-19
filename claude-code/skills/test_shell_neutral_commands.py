#!/usr/bin/env python3
"""Self-test: the command lines the skills give Claude work in PowerShell as well as in bash and
zsh (WIN8, 2026-12-18). Run: python3 test_shell_neutral_commands.py

On Windows without Git Bash, Claude Code has no Bash tool and runs commands with its PowerShell
tool; with Git Bash it may still prefer PowerShell (tools reference, 'PowerShell tool'). So every
command line in the skill files and in the workflows' agent prompts is written to mean the same in
bash, zsh and PowerShell: one line; python3 (each skill says once to use the setup-reported command
where python3 does not start Python); arguments in double quotes; output written with a script's
own --out, not a redirect; no $(...), here-documents, && or ||, pipes, shell variables, inline
environment settings, line continuations or ~ paths; no shell tools such as date, cp, grep or sed.
In the agent prompts, a file search names the Grep tool (in the default tool set on Windows) and
keeps grep through Bash only as the fallback where there is no Grep tool (macOS and Linux leave it
out by default); excerpts are read with the Read tool, not sed.
Where PowerShell must be told something different, the skill says it once, beside the Python
note: type curl.exe for curl (Windows PowerShell 5.1 has a curl alias for Invoke-WebRequest), and
put an argument that carries words from a draft, a source or the user in single quotes with each
single quotation mark doubled (in double quotes PowerShell expands $ and the backtick and ends the
argument at a curly double quotation mark).

Two parts:
- a static check of every command line in claude-code/skills/**/*.md and of the command lines and
  tool instructions in the *.workflow.js agent prompts, so a later edit cannot bring a construct
  back (the check is itself tested on lines it must refuse and lines it must pass);
- representative command lines, copied from the skill files, run in each PowerShell found here
  (pwsh, powershell) in a folder whose name has a space and an em dash. A PowerShell that is not
  found is skipped with a message, unless SHELL_TEST_REQUIRE names it (comma-separated); the
  Windows CI job sets it.
No network, no credentials.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent          # claude-code/skills
PLUGIN = HERE.parent
REQUIRED = {s.strip() for s in os.environ.get("SHELL_TEST_REQUIRE", "").split(",") if s.strip()}

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok or not detail else "\n     " + str(detail)))
    if not ok:
        fails += 1


# ---- static: Markdown ----------------------------------------------------------------------
COMMAND_WORD = re.compile(
    r"^(python3?|py|uv|uvx|pip3?|node|curl|curl\.exe|winget|powershell|pwsh|irm|grep|sed|awk|cp|mv|rm|"
    r"mkdir|cat|ls|chmod|open|export|source|cd|date|shasum|echo|test|which|command|find|head|tail|wc|"
    r"xargs|tee|touch|git|brew)(?=\s|$)")
# Lines for one platform's own shell, and said so in the text beside them (setup, step 4).
ALLOWED = {
    "curl -LsSf https://astral.sh/uv/install.sh | sh",
    'powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"',
}
NOT_IN_POWERSHELL = {"grep", "sed", "awk", "cp", "mv", "rm", "mkdir", "cat", "ls", "chmod", "open", "export",
                     "source", "cd", "date", "shasum", "echo", "test", "which", "command", "find", "head", "tail",
                     "wc", "xargs", "tee", "touch"}
# Placeholders for words from a draft, a source or the user: in PowerShell these go in single quotes.
FREE_TEXT = ("<Title>", "<terms>", "<description>", "<Topic/Date/By block>", "<Production details block>",
             "<quote>", "<the quote>")
PYTHON_NOTE = re.compile(r"python3`?\s+does not start\s+Python", re.S)
SHELL_NOTE = re.compile(r"runs\s+unchanged\s+in\s+Bash,\s+zsh\s+and\s+PowerShell")
FREE_TEXT_NOTE = re.compile(r"single\s+quotes\s+instead\s+of\s+double.{0,200}?typed\s+twice", re.S)


def md_command_lines(path):
    """(line number, command) for each command line: fenced lines that start with a command word
    or follow a line ending in a backslash, and inline code spans that start with a command word
    and have an argument."""
    out = []
    lines = path.read_text(encoding="utf-8").splitlines()
    fence = False
    for n, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("```"):
            fence = not fence
            continue
        if fence:
            follows = n > 1 and lines[n - 2].rstrip().endswith("\\")
            if COMMAND_WORD.match(s) or follows:
                out.append((n, s))
        else:
            for m in re.finditer(r"`([^`]+)`", line):
                span = m.group(1).strip()
                if COMMAND_WORD.match(span) and " " in span:
                    out.append((n, span))
    return out


def strip_quoted(cmd):
    """The command with the text inside double quotes taken out (the quotes kept)."""
    return re.sub(r'"[^"]*"', '""', cmd)


def problems(cmd):
    """Constructs in one command line that PowerShell reads differently from bash and zsh."""
    found = []
    if cmd in ALLOWED:
        return found
    loose = [p for p in re.findall(r"<[^<>]*>", strip_quoted(cmd))
             if re.search(r"url|file|path|dir|folder|name|title|terms|quote|draft|scratch|pdf", p, re.I)]
    if loose:
        found.append("a path, URL or text placeholder outside double quotes: " + " ".join(loose))
    bare = re.sub(r"<[^<>]*>", "X", cmd)            # <placeholders> Claude fills in
    bare = re.sub(r"\s+#\s.*$", "", bare)            # a trailing comment (read alike by both)
    outside = strip_quoted(bare)
    if bare.rstrip().endswith("\\"):
        found.append("line continuation (\\)")
    if "$(" in bare:
        found.append("$(...)")
    if "<<" in outside:
        found.append("here-document")
    if "&&" in outside or "||" in outside:
        found.append("&& or ||")
    if "|" in outside:
        found.append("pipe")
    if re.search(r"(^|\s)\d?>>?|(^|\s)<(\s|$)", outside):
        found.append("redirection")
    if re.search(r"\$(?!\{CLAUDE_PLUGIN_ROOT\})[{A-Za-z_]", bare):
        found.append("shell variable")
    if re.match(r"[A-Za-z_][A-Za-z0-9_]*=\S*\s", bare):
        found.append("inline environment setting")
    if "'\\''" in bare or re.search(r"(^|\s)'", outside):
        found.append("single-quoted argument")
    if re.search(r"(^|\s)~[/\\]", outside):
        found.append("~ path")
    if re.search(r"(^|\s)[^\s\"-][^\s\"]*,[^\s\"]*(\s|$)", outside):
        found.append("unquoted comma list (PowerShell makes it an array)")
    word = COMMAND_WORD.match(cmd)
    if word and word.group(1) in NOT_IN_POWERSHELL:
        found.append("%s is not a PowerShell command" % word.group(1))
    return found


md_files = sorted(HERE.rglob("*.md"))
total = 0
for md in md_files:
    rel = md.relative_to(PLUGIN).as_posix()
    text = md.read_text(encoding="utf-8")
    cmds = md_command_lines(md)
    total += len(cmds)
    for n, cmd in cmds:
        bad = problems(cmd)
        if bad:
            check("%s:%d: %s" % (rel, n, cmd[:100]), False, "; ".join(bad))
    if md.name != "SKILL.md":
        continue
    # Commands that run Python (the note's own mention of `py -3` is a name, not a command).
    pys = [c for _, c in cmds if re.match(r"(python3?|py)\s", c) and c != "py -3"]
    if pys:
        check("%s: every Python command starts with python3" % rel, all(c.startswith("python3 ") for c in pys),
              [c for c in pys if not c.startswith("python3 ")])
        check("%s: says once to use the setup-reported command where python3 does not start Python" % rel,
              PYTHON_NOTE.search(text) is not None)
    if cmds:
        check("%s: says its commands run unchanged in Bash, zsh and PowerShell" % rel, SHELL_NOTE.search(text) is not None)
    if any(c.startswith("curl ") for _, c in cmds if c not in ALLOWED):
        check("%s: says once to type curl.exe in PowerShell" % rel, "`curl.exe`" in text)
    if any(p in c for _, c in cmds for p in FREE_TEXT):
        check("%s: says once how PowerShell takes an argument of free text (single quotes, quotation marks doubled)" % rel,
              FREE_TEXT_NOTE.search(text) is not None)
print("ok   %d command lines read in %d Markdown files" % (total, len(md_files)))
check("the static check finds command lines to read", total > 50, total)

# The check itself, on lines it must refuse and lines it must pass.
for bad_line in ('python3 "x.py" "a" \\', 'python3 "x.py" --at "$(date -u)"', "python3 x.py <<'EOF'",
                 'python3 "x.py" && python3 "y.py"', 'python3 "x.py" | head', 'python3 "x.py" > "out.json"',
                 'python3 "x.py" 2>/dev/null', 'python3 "$HOME/x.py"', "LANG=C python3 x.py",
                 "python3 x.py 'it'\\''s'", "python3 x.py ~/a.pdf", "python3 x.py --keys K1,K2",
                 'date "+%Y-%m-%d %H:%M %Z"', "cp -n a b", "grep -n x y", "sed -n 1,5p f",
                 'curl -sL -A "Mozilla/5.0" -o <file> <url>', "uv run <this skill's directory>/crop_pdf.py <file.pdf>"):
    check("the static check refuses: %s" % bad_line, bool(problems(bad_line)))
for good_line in ('python3 "${CLAUDE_PLUGIN_ROOT}/skills/x.py" "<scratch>/a b.json" --out "<scratch>/c.json"',
                  'python3 "x.py" --keys "K1,K2,K3"', 'python3 "x.py" --item <KEY> --url "<PDF URL>"',
                  'python3 "x.py" --group <ID>   # or --user', 'python3 "x.py" "a > b | c && d"',
                  'python3 "x.py" --first-page <N> [--folder "<f>" ...]'):
    check("the static check passes: %s" % good_line, not problems(good_line), problems(good_line))


# ---- static: workflow prompts -----------------------------------------------------------------
def without_js_substitutions(line):
    """The line with each ${...} (nested braces included) replaced by X."""
    out, i = [], 0
    while i < len(line):
        if line.startswith("${", i):
            depth, j = 1, i + 2
            while j < len(line) and depth:
                depth += {"{": 1, "}": -1}.get(line[j], 0)
                j += 1
            out.append("X")
            i = j
        else:
            out.append(line[i])
            i += 1
    return "".join(out)


workflows = sorted(HERE.rglob("*.workflow.js"))
check("the four workflows are read", len(workflows) == 4, [w.name for w in workflows])
for wf in workflows:
    rel = wf.relative_to(PLUGIN).as_posix()
    lines = wf.read_text(encoding="utf-8").splitlines()
    prompt_lines = [(n, ln) for n, ln in enumerate(lines, 1) if not ln.lstrip().startswith("//")]
    for n, ln in prompt_lines:
        for m in re.finditer(r"select:([A-Za-z,]+)", ln):
            names = m.group(1).split(",")
            if "Bash" in names:
                check("%s:%d: a ToolSearch that loads Bash also names PowerShell" % (rel, n),
                      "PowerShell" in names, ln.strip())
        if re.search(r"\bsed -", ln):
            check("%s:%d: no sed command in an agent prompt (the Read tool, with offset and limit, works in every shell)"
                  % (rel, n), False, ln.strip())
        if re.search(r"&&\s*'?\s*\+?\s*(PY\b|\$\{PY\})", ln):
            check("%s:%d: no && before a command in an agent prompt" % (rel, n), False, ln.strip())
        if "${PY}" in ln:
            cmd = without_js_substitutions(ln[ln.index("${PY}"):])
            cmd = re.sub(r"<[^<>]*>", "X", cmd)
            cmd = re.sub(r"\[[^\[\]]*\]", "", cmd)       # [--optional flags]
            outside = strip_quoted(cmd)
            bad = [what for what, rx in (("$(...)", r"\$\("), ("&& or ||", r"&&|\|\|"), ("pipe", r"\|"),
                                         ("redirection", r"(^|\s)\d?>>?\s"), ("here-document", r"<<"),
                                         ("line continuation", r"\\$")) if re.search(rx, outside)]
            if bad:
                check("%s:%d: %s" % (rel, n, ln.strip()[:100]), False, "; ".join(bad))
        if re.search(r'"<(the )?quote>"', ln):
            near = " ".join(l for _, l in prompt_lines[[k for k, (m, _) in enumerate(prompt_lines) if m == n][0]:][:2])
            check("%s:%d: a quotation passed as an argument comes with the PowerShell quoting note" % (rel, n),
                  "QUOTE_ARG" in near, ln.strip())
    text = "\n".join(ln for _, ln in prompt_lines)
    # A grep command is the fallback where there is no Grep tool (macOS and Linux leave it out by
    # default); Windows, where the shell may be PowerShell, has the Grep tool. So a grep command
    # in a prompt comes with the Grep tool beside it, and a Bash mention with PowerShell or Grep.
    bare_grep = [text[max(0, m.start() - 60):m.end() + 60] for m in re.finditer(r"\bgrep -", text)
                 if "Grep tool" not in text[max(0, m.start() - 300):m.end() + 300]]
    check("%s: a grep command in a prompt is only the fallback to the Grep tool" % rel, not bare_grep, bare_grep[:3])
    lonely = [text[max(0, m.start() - 60):m.end() + 60] for m in re.finditer(r"\bBash\b", text)
              if not re.search(r"PowerShell|Grep tool", text[max(0, m.start() - 300):m.end() + 300])]
    check("%s: where a prompt names Bash it also names PowerShell (or the Grep tool)" % rel, not lonely, lonely[:3])


# ---- runtime: representative command lines under PowerShell -------------------------------------
def skill_line(skill, pick):
    """The one command line in skills/<skill>/SKILL.md for which pick(line) is true."""
    found = [c for _, c in md_command_lines(HERE / skill / "SKILL.md") if pick(c)]
    check("skills/%s/SKILL.md: the command line to run is found, once" % skill, len(found) == 1, found)
    return found[0] if len(found) == 1 else None


LINES = {
    "snapshot": skill_line("cite-check", lambda c: '/file_tools.py" snapshot ' in c),
    "extract": skill_line("cite-check", lambda c: "/extract_cites.py" in c),
    "ledger": skill_line("cite-check", lambda c: "/citation_ledger.py" in c and "--compact --out" in c),
    "now": skill_line("proofread", lambda c: c.endswith('/file_tools.py" now')),
    "now_local": skill_line("cite-check", lambda c: c.endswith('/file_tools.py" now --local')),
    "copy_new": skill_line("proofread", lambda c: '/file_tools.py" copy-new ' in c),
    "keys": skill_line("build-library", lambda c: "--keys" in c),
}

SHELLS = []
for name in ("pwsh", "powershell"):
    exe = shutil.which(name)
    if exe:
        SHELLS.append((name, exe))
    elif name in REQUIRED:
        check("%s is found (SHELL_TEST_REQUIRE names it)" % name, False, "not on PATH")
    else:
        print("skip %s: not on PATH" % name)

# Python is named as a skill tells Claude to name it: python3 where that starts Python, else the
# setup-reported command; on Windows that is python. This Python's folder goes first on PATH.
PY_NAME = "python" if os.name == "nt" else "python3"
ARGV_SCRIPT = "import json, sys\nsys.stdout.write(json.dumps(sys.argv[1:]))\n"
# Words from a draft: an apostrophe and curly single and double quotation marks, $, a backtick,
# a section sign, an em dash.
FREE = "It's the \u201cclear statement\u201d rule \u2014 \u2018plain\u2019 \u00a7 1983, $1.50 a `tick`"


def ps_single(s):
    """s as a PowerShell single-quoted argument, per the skills' rule: each single quotation mark
    in it, straight or curly, typed twice."""
    return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", s) + "'"


for shell, exe in SHELLS:
    tmp = Path(tempfile.mkdtemp())
    try:
        work = tmp / "scratch \u2014 run 1"
        work.mkdir()
        scratch = work.as_posix()
        plugin_root = PLUGIN.as_posix()          # Claude Code substitutes forward slashes on Windows
        env = dict(os.environ, PATH=os.pathsep.join([os.path.dirname(sys.executable), os.environ.get("PATH", "")]))
        env.pop("PYTHONUTF8", None)
        tag = shell

        def run(cmd):
            cmd = cmd.replace("${CLAUDE_PLUGIN_ROOT}", plugin_root)
            if cmd.startswith("python3 "):
                cmd = PY_NAME + cmd[len("python3"):]
            p = subprocess.run([exe, "-NoProfile", "-Command", cmd], capture_output=True, env=env,
                               cwd=str(tmp), timeout=180)
            return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")

        argv_py = (work / "argv probe.py").as_posix()
        (work / "argv probe.py").write_text(ARGV_SCRIPT, encoding="utf-8")

        def argv_of(out):
            try:
                return json.loads(out)
            except ValueError:
                return None

        # 1. Double-quoted arguments as the skills write them: a comma list, a URL with & and ?,
        #    a path with a space and an em dash. Python prints its argv as ASCII JSON.
        rc, out, err = run('python3 "%s" --keys "K1,K2,K3" --url "https://example.test/a?b=1&c=2" "%s/x y.json"'
                           % (argv_py, scratch))
        check(tag + ": double-quoted arguments reach Python as written (comma list, & and ?, space and em dash)",
              rc == 0 and argv_of(out) == ["--keys", "K1,K2,K3", "--url", "https://example.test/a?b=1&c=2",
                                           scratch + "/x y.json"], (rc, out, err[-300:]))

        # 2. build-library's --keys line, with its script swapped for the probe: one argument, not three.
        if LINES["keys"]:
            line = re.sub(r'"\$\{CLAUDE_PLUGIN_ROOT\}/[^"]+"', '"%s"' % argv_py, LINES["keys"])
            rc, out, err = run(line)
            check(tag + ": build-library's --keys \"K1,K2,K3\" line passes one argument",
                  rc == 0 and argv_of(out) == ["--keys", "K1,K2,K3"], (line, rc, out, err[-300:]))

        # 3. Free text in single quotes, each single quotation mark doubled, as the skills say.
        rc, out, err = run('python3 "%s" %s' % (argv_py, ps_single(FREE)))
        check(tag + ": free text in single quotes (quotation marks doubled) reaches Python as written",
              rc == 0 and argv_of(out) == [FREE], (rc, out, err[-300:]))
        # And the reason for the rule: in double quotes the same text does not arrive intact.
        rc, out, err = run('python3 "%s" "%s"' % (argv_py, FREE))
        check(tag + ": the same text in double quotes does not (why the skills give the rule)",
              argv_of(out) != [FREE], (rc, out, err[-300:]))
        # Recorded, not checked: a straight double quotation mark inside a single-quoted argument.
        # Windows PowerShell 5.1 passes arguments to programs the legacy way and is expected to
        # lose it; the hand-back note covers what that means.
        rc, out, err = run('python3 "%s" %s' % (argv_py, ps_single('say "hi" now')))
        print("info %s: a straight double quotation mark inside single quotes arrives as %r" % (tag, argv_of(out)))

        # 4. The snapshot step (cite-check, proofread) into the folder with a space and an em dash.
        draft = tmp / "My Draft \u2014 v2.md"
        draft.write_text("The Court held so.[^1]\n\n[^1]: Brown v. Board of Educ., 347 U.S. 483, 495 (1954).\n",
                         encoding="utf-8")
        snap = work / "snapshot.md"
        if LINES["snapshot"]:
            rc, out, err = run(LINES["snapshot"].replace("<draftPath>", draft.as_posix())
                               .replace("<scratch>/snapshot.docx", snap.as_posix()))
            info = argv_of(out) or {}
            check(tag + ": cite-check's snapshot line copies the draft and write-protects the copy",
                  rc == 0 and snap.is_file() and snap.read_bytes() == draft.read_bytes()
                  and isinstance(info, dict) and info.get("read_only") is True, (rc, out, err[-300:]))

        # 5. Extraction, then the ledger written with the script's own --out (UTF-8), not a redirect.
        if LINES["extract"] and LINES["ledger"] and snap.is_file():
            rc, out, err = run(LINES["extract"].replace("<scratch>/snapshot.docx", snap.as_posix())
                               .replace("<scratch>", scratch))
            rc2, out2, err2 = run(LINES["ledger"].replace("<scratch>", scratch))
            data = None
            try:
                data = json.loads((work / "ledger_args.json").read_bytes().decode("utf-8"))
            except (OSError, ValueError):
                pass
            check(tag + ": extract_cites.py, then citation_ledger.py --compact --out, write UTF-8 JSON",
                  rc == 0 and rc2 == 0 and data is not None and data["instances"][0]["case"] == "347 U.S. 483",
                  (rc, rc2, err[-300:], err2[-300:]))

        # 6. The time lines: UTC for the redline (proofread), local time for a report's Date line.
        if LINES["now"]:
            rc, out, err = run(LINES["now"])
            check(tag + ": proofread's time line prints the UTC time",
                  rc == 0 and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\s*", out) is not None, (rc, out, err[-200:]))
        if LINES["now_local"]:
            rc, out, err = run(LINES["now_local"])
            check(tag + ": the Date line's command prints the local time and zone",
                  rc == 0 and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d \S+\s*", out) is not None, (rc, out, err[-200:]))

        # 7. copy-new to a name with an em dash, and its refusal to replace that file.
        if LINES["copy_new"]:
            (work / "redline.docx").write_bytes(b"PK stand-in")
            cmd = (LINES["copy_new"].replace("<scratch>", scratch).replace("<draft's directory>", tmp.as_posix())
                   .replace("<draftName>", "My Draft"))
            dest = tmp / "My Draft \u2014 Proofread redline.docx"
            rc, out, err = run(cmd)
            check(tag + ": proofread's copy-new line writes the redline under its em-dash name",
                  rc == 0 and dest.is_file() and dest.read_bytes() == b"PK stand-in", (rc, out, err[-200:]))
            rc, out, err = run(cmd)
            check(tag + ": run again, copy-new leaves the file and says exists", rc == 1 and '"exists"' in out,
                  (rc, out, err[-200:]))

        # 8. On Windows, curl.exe is the real curl (in Windows PowerShell 5.1, curl is Invoke-WebRequest).
        if os.name == "nt":
            rc, out, err = run("curl.exe --version")
            check(tag + ": curl.exe runs the real curl", rc == 0 and out.startswith("curl "), (rc, out[:80], err[-200:]))
    finally:
        for dirpath, _, names in os.walk(tmp):
            for n in names:
                try:
                    os.chmod(os.path.join(dirpath, n), 0o644)
                except OSError:
                    pass
        shutil.rmtree(tmp, ignore_errors=True)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

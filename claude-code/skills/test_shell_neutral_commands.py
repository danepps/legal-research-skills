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
note: type curl.exe for curl (Windows PowerShell 5.1 has a curl alias for Invoke-WebRequest).

Words from a draft, a source or the user (a quotation, a title, a case name, search terms, a
description, the memo's header and footer blocks) never go on a command line (WIN9, 2026-12-18).
In double quotes PowerShell expands $ and the backtick and ends the argument at a curly double
quotation mark; Windows PowerShell 5.1 also drops straight double quotation marks from any
argument (CI run 50428210042: 'say "hi" now' arrived as 'say hi now'), which no quoting fixes.
So the skill says once that such words are written to a file with the Write tool, and each
script that takes them has a file option: --title-file (md2docx.py; citeform.py journal-abbr),
--header-file and --footer-file (save_memo.py), --match-file (zotero_servers.py), --grep-file
(library_inventory.py), --name-file (cl_case_tools.py), and verify_quotes.py's existing --json.
WIN8's rule (single quotes, quotation marks doubled) is gone and must not come back.

A path that holds the draft's own name (the draft, and the redline and the citation ledger named
after it) goes in a file too (C5, 2026-12-19): a `$` or a backtick in a file name is changed in
double quotes as free text is, by PowerShell and (the `$`) by bash. file_tools.py snapshot takes
--src-file, copy-new --dst-file, citation_ledger.py --out-file; the static check refuses a
<draftPath>, <draftName> or <draft's directory> placeholder in a command line, and the PowerShell
part runs those three lines on a draft named with `$5` and a backtick.

Two parts:
- a static check of every command line in claude-code/skills/**/*.md and of the command lines and
  tool instructions in the *.workflow.js agent prompts, so a later edit cannot bring a construct
  back (the check is itself tested on lines it must refuse and lines it must pass). For the
  scripts above it refuses the command-line form of the free text: --header, --footer, --match,
  --grep, --name, find's NAME argument, md2docx's third argument, journal-abbr's titles, and a
  quotation after verify_quotes.py's source file. What it cannot see: a command written in prose
  outside a code span or fence; a script not in that list; free text inside a path (a file name
  made from a title); whether the agent really writes the file; and in a workflow, command text
  built by JavaScript other than ${PY} templates and ' + PY + ' concatenations.
- representative command lines, copied from the skill files, run in each PowerShell found here
  (pwsh, powershell) in a folder whose name has a space and an em dash. Among them, the three
  file options the skills use most (save_memo.py's header and footer, md2docx.py's title,
  citeform.py's journal title) are given a file written by Python holding straight and curly
  quotation marks, $, a backtick, %, a backslash, & and non-Latin text, and the script's output
  must hold that text exactly. A PowerShell that is not found is skipped with a message, unless
  SHELL_TEST_REQUIRE names it (comma-separated); the Windows CI job sets it.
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
    line = ("ok   " if ok else "FAIL ") + name + ("" if ok or not detail else "\n     " + str(detail))
    try:
        print(line)
    except UnicodeEncodeError:      # a console code page that cannot show a character in the detail
        print(line.encode("ascii", "backslashreplace").decode("ascii"))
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
# Placeholders for words from a draft, a source or the user: never a whole argument (WIN9).
FREE_TEXT = ("<Title>", "<title>", "<terms>", "<description>", "<Topic/Date/By block>",
             "<Production details block>", "<quote>", "<the quote>", "<case name>", "<case name as cited>",
             "<name>", "<full journal name>")
PYTHON_NOTE = re.compile(r"python3`?\s+does not start\s+Python", re.S)
SHELL_NOTE = re.compile(r"runs\s+unchanged\s+in\s+Bash,\s+zsh\s+and\s+PowerShell")
# WIN9's rule, said once in a SKILL.md whose commands use a file option; and WIN8's rule, which
# it replaces and which must not come back (it cannot help Windows PowerShell 5.1).
FILE_RULE = re.compile(r"never\s+go\s+on\s+a\s+command\s+line.{0,400}?Write\s+tool", re.S)
FREE_TEXT_NOTE = re.compile(r"single\s+quotes\s+instead\s+of\s+double.{0,200}?typed\s+twice", re.S)
FILE_OPTION = re.compile(r"(^|\s)--(title|header|footer|match|grep|name|src|dst|out)-file(\s|$)")
# Placeholders for a path that holds the draft's own name: never on a command line (C5).
DRAFT_PATH = ("<draftPath>", "<draftName>", "<draft's directory>")
# The scripts that take free text in a file, and the forms of it they refuse on the command line.
FILE_SCRIPTS = ("save_memo.py", "zotero_servers.py", "library_inventory.py", "cl_case_tools.py",
                "md2docx.py", "citeform.py", "verify_quotes.py")


def arg_tokens(cmd):
    """The words of a command line: a double- or single-quoted string, a <placeholder> (which may
    hold spaces) or a run of other characters; [ and ] around optional parts are dropped."""
    toks = re.findall(r'"[^"]*"|\'[^\']*\'|<[^<>]*>|[^\s"\'<]+', cmd)
    return [t.strip("[]") for t in toks if t.strip("[]")]


def free_text_args(cmd):
    """The free text a command line puts on the command line where its script takes it in a file
    (WIN9): a list of what is wrong, empty when nothing is."""
    found = []
    toks = arg_tokens(cmd)
    at = next((i for i, t in enumerate(toks) for s in FILE_SCRIPTS if t.strip('"\'').endswith("/" + s) or t == s), None)
    if at is None:
        return found
    script = next(s for s in FILE_SCRIPTS if toks[at].strip('"\'').endswith(s))
    rest = toks[at + 1:]
    bad_options = {"save_memo.py": ("--header", "--footer"), "zotero_servers.py": ("--match",),
                   "library_inventory.py": ("--grep",), "cl_case_tools.py": ("--name",)}.get(script, ())
    for opt in bad_options:
        if opt in rest:
            found.append("%s %s on the command line (use %s-file)" % (script, opt, opt))
    if script == "cl_case_tools.py" and rest[:1] == ["find"] and rest[1:2] != ["--name-file"]:
        found.append("cl_case_tools.py find with the case name as an argument (use --name-file)")
    if script == "citeform.py" and rest[:1] == ["journal-abbr"] and rest[1:2] != ["--title-file"]:
        found.append("citeform.py journal-abbr with the title as an argument (use --title-file)")
    if script == "md2docx.py":
        positional = 0
        for t in rest:
            if t.startswith("--"):
                break
            positional += 1
        if positional > 2:
            found.append("md2docx.py with the title as its third argument (use --title-file)")
    if script == "verify_quotes.py" and len(rest) > 1 and (rest[1][:1] in "\"'<" or rest[1] in FREE_TEXT):
        found.append("verify_quotes.py with a quotation as an argument (use --json)")
    return found


def md_command_lines(path, text=None):
    """(line number, command) for each command line: fenced lines that start with a command word
    or follow a line ending in a backslash, and inline code spans that start with a command word
    and have an argument. text: the Markdown to read in place of the file's (a part of it)."""
    out = []
    lines = (path.read_text(encoding="utf-8") if text is None else text).splitlines()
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
    found += free_text_args(cmd)
    whole = [t for t in arg_tokens(cmd) if t.strip('"\'') in FREE_TEXT]
    if whole:
        found.append("words from a draft, a source or the user as an argument (write them to a file): " + " ".join(whole))
    draft = [t for t in arg_tokens(cmd) if any(d in t for d in DRAFT_PATH)]
    if draft:
        found.append("a path holding the draft's own name on the command line (write it to a file: --src-file, "
                     "--dst-file, --out-file): " + " ".join(draft))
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
    skill_cmds = [c for p in md.parent.rglob("*.md") for _, c in md_command_lines(p)]
    if any(FILE_OPTION.search(c) for c in skill_cmds):
        check("%s: says once that words from a draft, a source or the user go in a file written with the Write tool"
              % rel, FILE_RULE.search(text) is not None)
    check("%s: does not bring back WIN8's single-quote rule for free text (Windows PowerShell 5.1 drops "
          "straight double quotation marks however it is quoted)" % rel, FREE_TEXT_NOTE.search(text) is None)
print("ok   %d command lines read in %d Markdown files" % (total, len(md_files)))
check("the static check finds command lines to read", total > 50, total)

# The root INSTALL.md, up to its Codex section, is what Claude Code follows to install and set up
# the plugin (N6, 2026-12-19): the same rules apply to its command lines. Its Codex section is for
# Codex and is not read here.
INSTALL_MD = PLUGIN.parent / "INSTALL.md"
install_text = INSTALL_MD.read_text(encoding="utf-8")
claude_part = install_text.split("\n## 3. Codex", 1)[0]
check("INSTALL.md: the part before '## 3. Codex' is found", len(claude_part) < len(install_text))
install_cmds = md_command_lines(INSTALL_MD, claude_part)
for n, cmd in install_cmds:
    bad = problems(cmd)
    if bad:
        check("INSTALL.md:%d: %s" % (n, cmd[:100]), False, "; ".join(bad))
FIND_SETUP = [c for _, c in install_cmds if c.startswith("python3 -c ") and "setup.py" in c]
check("INSTALL.md: one command line finds the installed setup.py, with python3", len(FIND_SETUP) == 1, FIND_SETUP)
FIND_SETUP = FIND_SETUP[0] if len(FIND_SETUP) == 1 else None
print("ok   %d command lines read in INSTALL.md before its Codex section" % len(install_cmds))

# The check itself, on lines it must refuse and lines it must pass.
for bad_line in ('python3 "x.py" "a" \\', 'python3 "x.py" --at "$(date -u)"', "python3 x.py <<'EOF'",
                 'python3 "x.py" && python3 "y.py"', 'python3 "x.py" | head', 'python3 "x.py" > "out.json"',
                 'python3 "x.py" 2>/dev/null', 'python3 "$HOME/x.py"', "LANG=C python3 x.py",
                 "python3 x.py 'it'\\''s'", "python3 x.py ~/a.pdf", "python3 x.py --keys K1,K2",
                 'date "+%Y-%m-%d %H:%M %Z"', "cp -n a b",
                 "find ~/.claude/plugins -path '*legal-research*/skills/setup/setup.py' 2>/dev/null", "grep -n x y", "sed -n 1,5p f",
                 'curl -sL -A "Mozilla/5.0" -o <file> <url>', "uv run <this skill's directory>/crop_pdf.py <file.pdf>",
                 # WIN9: free text on the command line where the script takes it in a file.
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/save_memo.py" "<o>" "<d>/<Title>.md" --header "<Topic/Date/By block>"',
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/save_memo.py" "<o>" "<d>.md" --header-file "<scratch>/h.txt" --footer "Production details"',
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/md2docx.py" "<report>.md" "<report>.docx" "<Title>"',
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/md2docx.py" memo.md memo.docx "Venue for Claims"',
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/zotero_servers.py" --match "<description>" --project "<p>"',
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/build-library/library_inventory.py" --group <ID> --grep "<terms>"',
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/citeform.py" journal-abbr "<full journal name>"',
                 'python3 citeform.py journal-abbr "Yale Law Journal"',
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/cl_case_tools.py" find "<case name>" --cite "<cite>"',
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/cl_case_tools.py" citing "<cite>" --name "<case name>"',
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/cite-check/scripts/verify_quotes.py" "<scratch>/src.txt" "<quote>"',
                 "python3 \"${CLAUDE_PLUGIN_ROOT}/skills/cite-check/scripts/verify_quotes.py\" \"<scratch>/src.txt\" '<the quote>'",
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/x.py" "<the quote>"',
                 # C5: a path holding the draft's own name on the command line.
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/file_tools.py" snapshot "<draftPath>" "<scratch>/snapshot.docx"',
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/file_tools.py" copy-new "<scratch>/redline.docx" "<draft\'s directory>/<draftName> \u2014 Proofread redline.docx"',
                 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/cite-check/scripts/citation_ledger.py" --render "<scratch>/l.json" --out "<draft\'s directory>/<draftName> \u2014 Citation Ledger (Claude).md"'):
    check("the static check refuses: %s" % bad_line, bool(problems(bad_line)))
for good_line in ('python3 "${CLAUDE_PLUGIN_ROOT}/skills/x.py" "<scratch>/a b.json" --out "<scratch>/c.json"',
                  'python3 "x.py" --keys "K1,K2,K3"', 'python3 "x.py" --item <KEY> --url "<PDF URL>"',
                  'python3 "x.py" --group <ID>   # or --user', 'python3 "x.py" "a > b | c && d"',
                  'python3 "x.py" --first-page <N> [--folder "<f>" ...]',
                  'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/save_memo.py" "<o>" "<d>/<Title>.md" --header-file "<scratch>/h.txt" --footer-file "<scratch>/f.txt"',
                  'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/md2docx.py" memo.md memo.docx --title-file "<scratch>/t.txt"',
                  'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/cl_case_tools.py" find --name-file "<scratch>/n.txt" --cite "<cite>"',
                  'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/cl_case_tools.py" citing "<cite>" --limit 15',
                  'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/citeform.py" t1 "<state>" statutes',
                  'python3 "${CLAUDE_PLUGIN_ROOT}/skills/cite-check/scripts/verify_quotes.py" "<scratch>/src.txt" --json "<scratch>/q.json"',
                  'python3 "${CLAUDE_PLUGIN_ROOT}/skills/cite-check/scripts/verify_quotes.py" "<scratch>/src.txt" --page <N>',
                  'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/file_tools.py" snapshot --src-file "<scratch>/draft-path.txt" "<scratch>/snapshot.docx"',
                  'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/file_tools.py" copy-new "<scratch>/redline.docx" --dst-file "<scratch>/redline-path.txt"',
                  'python3 "${CLAUDE_PLUGIN_ROOT}/skills/cite-check/scripts/citation_ledger.py" --render "<scratch>/l.json" --out-file "<scratch>/ledger-path.txt"'):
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


def script_constants(src):
    """A workflow's script-path constants, const NAME = `${SKILLS}/<path>`: {NAME: '/skills/<path>'}."""
    return {m.group(1): "/skills/" + m.group(2)
            for m in re.finditer(r"^const ([A-Z_]+) = `\$\{SKILLS\}/([^`]+)`", src, re.M)}


def workflow_free_text(line, consts):
    """free_text_args for each command in one line of a workflow prompt. A concatenation
    ' + NAME + ' is read as ${NAME}; each command runs from a ${PY} to the next; a script-path
    constant is replaced by its path and every other ${...} by X."""
    s = re.sub(r"'\s*\+\s*([A-Za-z_]\w*(?:\([^()]*\))?)\s*\+\s*'", r"${\1}", line)
    found = []
    for seg in s.split("${PY}")[1:]:
        for name, path in consts.items():
            seg = seg.replace("${%s}" % name, path)
        found += free_text_args("python3 " + without_js_substitutions(seg))
    return found


# The workflow check itself, on lines it must refuse and lines it must pass.
_C = {"CL_TOOLS": "/skills/legal-research/cl_case_tools.py", "VERIFY_QUOTES": "/skills/cite-check/scripts/verify_quotes.py"}
for bad_line in ('  ${PY} "${CL_TOOLS}" find "<case name>" --cite "<cite>" first:',
                 '     ${PY} "${CL_TOOLS}" history "<cite>" --name "<case name>" --year <decision year>',
                 '--out ${srcFile(ch, \'<index>\')}, then ${PY} "${VERIFY_QUOTES}" ${srcFile(ch, \'<index>\')} "<quote>"',
                 "' --out ' + srcFile(ch, '<index>') + ', then ' + PY + ' \"' + VERIFY_QUOTES + '\" ' + srcFile(ch, '<index>') + ' \"<quote>\" ' + QUOTE_ARG + ').'"):
    check("the workflow check refuses: %s" % bad_line.strip()[:90], bool(workflow_free_text(bad_line, _C)))
for good_line in ('  ${PY} "${CL_TOOLS}" find --name-file ${nameFile(ch, \'<index>\')} --cite "<cite>" first:',
                  '  ${PY} "${VERIFY_QUOTES}" ${refuteFile(c, k)} --json ${refuteQuoteFile(c, k)}',
                  "', and run ' + PY + ' \"' + VERIFY_QUOTES + '\" ' + srcFile(ch, '<index>') + ' --json ' + quoteFile(ch, '<index>') + ').'",
                  '  ${PY} "${VERIFY_QUOTES}" ${scratch(b.tag, \'-src-<slug>.txt\')} --page <pincite> [--first-page <N>]'):
    check("the workflow check passes: %s" % good_line.strip()[:90], not workflow_free_text(good_line, _C),
          workflow_free_text(good_line, _C))

workflows = sorted(HERE.rglob("*.workflow.js"))
free_text_hits = []
check("the four workflows are read", len(workflows) == 4, [w.name for w in workflows])
for wf in workflows:
    rel = wf.relative_to(PLUGIN).as_posix()
    wf_src = wf.read_text(encoding="utf-8")
    lines = wf_src.splitlines()
    consts = script_constants(wf_src)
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
        if re.search(r"[\"']<(the )?quote>[\"']", ln) or "QUOTE_ARG" in ln:
            check("%s:%d: no quotation passed as a command-line argument (WIN9: write it to a JSON file, "
                  "verify_quotes.py --json)" % (rel, n), False, ln.strip())
        for bad in workflow_free_text(ln, consts):
            check("%s:%d: %s" % (rel, n, bad), False, ln.strip()[:160])
            free_text_hits.append((rel, n))
        if "--name-file" in ln:
            at = [k for k, (m, _) in enumerate(prompt_lines) if m == n][0]
            near = " ".join(l for _, l in prompt_lines[max(0, at - 40):at + 1])
            check("%s:%d: a --name-file comes after the instruction to write the name with the Write tool" % (rel, n),
                  "NAME_FILE" in near or "Write tool" in near, ln.strip())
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
    "ledger_render": skill_line("cite-check", lambda c: "/citation_ledger.py" in c and "--render" in c),
    "now": skill_line("proofread", lambda c: c.endswith('/file_tools.py" now')),
    "now_local": skill_line("cite-check", lambda c: c.endswith('/file_tools.py" now --local')),
    "copy_new": skill_line("proofread", lambda c: '/file_tools.py" copy-new ' in c),
    "keys": skill_line("build-library", lambda c: "--keys" in c),
    "save_memo": skill_line("legal-research", lambda c: "/save_memo.py" in c),
    "md2docx": skill_line("proofread", lambda c: "/md2docx.py" in c),
    "journal_abbr": skill_line("build-library", lambda c: "journal-abbr" in c),
}

# WIN9: words written to a file by Python (as the Write tool writes them) and passed by path.
# Straight and curly double and single quotation marks, $ (with a digit, and as $env:), a backtick
# (also before n, PowerShell's line-break escape), %, backslashes, &, a line break where the
# script allows one, and Greek, Arabic and CJK text.
FILE_HEADER = ("Topic: The \"clear statement\" rule \u2014 \u201cplain\u201d \u2018text\u2019, it's $1.50 a `tick`, "
               "100% C:\\Users\\me & co\nDate: 2026-12-18\nBy: Claude \u2014 \u65e5\u672c\u8a9e "
               "\u0395\u03bb\u03bb\u03b7\u03bd\u03b9\u03ba\u03ac \u0627\u0644\u0639\u0631\u0628\u064a\u0629")
FILE_FOOTER = ("Production details: run \"a&b\" $env:PATH `n %PATH% \\\\server\\share \u201cdone\u201d "
               "\u2018it\u2019s\u2019 \u4e2d\u6587")
FILE_TITLE = ("Section 1983 and the \"Clear Statement\" Rule \u2014 \u201cplain\u201d $5 `x` 100% a\\b & "
              "it's \u2018so\u2019 \u4e2d\u6587 \u0395\u03bb\u03bb\u03ac\u03b4\u03b1")
FILE_JOURNAL = "The \"Green Bag\" Journal of Law & Public Policy \u2014 $1 `x` 100% a\\b \u2018q\u2019 \u0395\u03bb\u03bb\u03ac\u03b4\u03b1"
sys.path.insert(0, str(HERE / "legal-research"))
import citeform  # noqa: E402  (to compute what each script must print for that text)
import md2docx  # noqa: E402
import save_memo  # noqa: E402


def first_difference(want, got):
    """Where got first differs from want, for a log that must be read without the machine."""
    if got is None:
        return "nothing was read"
    i = next((k for k in range(min(len(want), len(got))) if want[k] != got[k]), min(len(want), len(got)))
    return "first difference at character %d: wanted %r, got %r" % (i, want[max(0, i - 30):i + 30], got[max(0, i - 30):i + 30])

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
# Where python3 is a command: at the start of the line or after ';', '&' or '|'. A line run after
# a statement of the test's own (the console encoding before journal-abbr) has it mid-line; left
# as it was, it reached a PC's python3, the Microsoft Store alias (a stub, not a Python) when
# Python came from python.org. CI's Windows runners did not show it: their Python folders hold a
# real python3.exe. The expression does not read quotation marks, so it would also rewrite a
# python3 inside quoted text after ';', '&' or '|'; no line the test runs has one (each of them
# holds python3 once, at its start or, for journal-abbr, after the unquoted '; ').
PY_AT_COMMAND = re.compile(r"(^|[;&|]\s*)python3(?=\s)")
ARGV_SCRIPT = "import json, sys\nsys.stdout.write(json.dumps(sys.argv[1:]))\n"
# Words from a draft: an apostrophe and curly single and double quotation marks, $, a backtick,
# a section sign, an em dash.
FREE = "It's the \u201cclear statement\u201d rule \u2014 \u2018plain\u2019 \u00a7 1983, $1.50 a `tick`"


def fake_plugins_home(root):
    """A home folder (with a space and an em dash in its name) holding two cached versions of this
    plugin, the newer one modified later, and a setup.py of another plugin and of the marketplace
    clone that the INSTALL.md line must not pick. Returns (home, the path the line must print)."""
    home = root / "home \u2014 user"
    cache = home / ".claude" / "plugins" / "cache"
    want = None
    for i, rel in enumerate(("danepps/legal-research/1.6.50", "other/other-plugin/2.0.0",
                             "danepps/legal-research/1.6.51")):
        d = cache / rel / "skills" / "setup"
        d.mkdir(parents=True)
        (d / "setup.py").write_bytes(b"# stand-in\n")
        os.utime(str(d / "setup.py"), (1700000000 + 1000 * i, 1700000000 + 1000 * i))
        want = d / "setup.py"
    clone = home / ".claude" / "plugins" / "marketplaces" / "danepps" / "claude-code" / "skills" / "setup"
    clone.mkdir(parents=True)
    (clone / "setup.py").write_bytes(b"# stand-in\n")
    return home, want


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
            cmd = PY_AT_COMMAND.sub(lambda m: m.group(1) + PY_NAME, cmd)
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

        # 3. Why the skills put free text in a file (WIN9), as facts about this PowerShell. WIN8's
        #    rule (single quotes, each single quotation mark doubled) carries text without a straight
        #    double quotation mark intact...
        rc, out, err = run('python3 "%s" %s' % (argv_py, ps_single(FREE)))
        check(tag + ": free text with no straight double quotation mark, in single quotes (quotation marks doubled), "
              "reaches Python as written", rc == 0 and argv_of(out) == [FREE], (rc, out, err[-300:]))
        # ... in double quotes the same text does not arrive intact ...
        rc, out, err = run('python3 "%s" "%s"' % (argv_py, FREE))
        check(tag + ": the same text in double quotes does not (one reason free text goes in a file)",
              argv_of(out) != [FREE], (rc, out, err[-300:]))
        # ... and a straight double quotation mark inside single quotes is recorded, not checked:
        # Windows PowerShell 5.1 drops it (CI run 50428210042: 'say "hi" now' arrived as 'say hi
        # now'); pwsh in the same run kept it. That is the case no quoting rule can fix.
        rc, out, err = run('python3 "%s" %s' % (argv_py, ps_single('say "hi" now')))
        print("info %s: a straight double quotation mark inside single quotes arrives as %r" % (tag, argv_of(out)))

        # 3a. WIN9: the same kind of words in a file, written by Python as the Write tool writes them,
        #     passed by path with the file options the skill lines use. Each script must have
        #     received the text exactly, straight double quotation marks included.
        #     The header file has a byte-order mark and a final \r\n, the title file a final \n,
        #     the footer and journal files none: all three are read the same way.
        (work / "memo-header.txt").write_bytes(b"\xef\xbb\xbf" + FILE_HEADER.encode("utf-8") + b"\r\n")
        (work / "memo-footer.txt").write_bytes(FILE_FOOTER.encode("utf-8"))
        (work / "report-title.txt").write_bytes(FILE_TITLE.encode("utf-8") + b"\n")
        (work / "journal.txt").write_bytes(FILE_JOURNAL.encode("utf-8"))
        if LINES["save_memo"]:
            memo = "# Venue\n\nBody with \u201ccurly\u201d text.\n"
            (work / "run output.json").write_bytes(json.dumps({"result": {"memo": memo}}).encode("utf-8"))
            dest = work / "Memo \u2014 saved.md"
            cmd = (LINES["save_memo"].replace("<output-file>", (work / "run output.json").as_posix())
                   .replace("<working dir>/<Title>.md", dest.as_posix()).replace("<scratch>", scratch))
            rc, out, err = run(cmd)
            want = save_memo.with_header_footer(memo, FILE_HEADER, FILE_FOOTER)[0]
            got = dest.read_text(encoding="utf-8") if dest.is_file() else None
            check(tag + ": save_memo.py --header-file/--footer-file: the saved memo holds both blocks exactly "
                  "(straight and curly quotation marks, $, backtick, %, backslash, &, line breaks, non-Latin)",
                  rc == 0 and got == want, (cmd, rc, out[-300:], err[-300:], first_difference(want, got)))
        if LINES["md2docx"]:
            report = work / "report.md"
            report.write_bytes("# Report\n\nOne line.\n".encode("utf-8"))
            docx = work / "report \u2014 copy.docx"
            cmd = (LINES["md2docx"].replace("<report>.md", report.as_posix())
                   .replace("<report>.docx", docx.as_posix()).replace("<scratch>", scratch))
            rc, out, err = run(cmd)
            want = md2docx.build("# Report\n\nOne line.\n", FILE_TITLE)
            got = None
            if docx.is_file():
                import zipfile
                with zipfile.ZipFile(str(docx)) as z:
                    got = z.read("word/document.xml").decode("utf-8")
            check(tag + ": md2docx.py --title-file: the document's title is the file's text exactly",
                  rc == 0 and got == want and '"Clear Statement"' in got,
                  (cmd, rc, out[-300:], err[-300:], first_difference(want, got)))
        if LINES["journal_abbr"]:
            # This one is read from standard output, which holds non-Latin text. In case PowerShell
            # passes a program's output through its console code page, the console is set to UTF-8
            # first: what is checked is what the script received, not the console's code page.
            cmd = LINES["journal_abbr"].replace("<scratch>", scratch)
            rc, out, err = run("[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); " + cmd)
            want = citeform.abbreviate_periodical(FILE_JOURNAL)
            got = out.rstrip("\r\n")
            check(tag + ": citeform.py journal-abbr --title-file: abbreviates the file's text exactly",
                  rc == 0 and got == want, (cmd, rc, out[-300:], err[-300:], first_difference(want, got)))
        # And a file option given with its command-line form is refused with a plain message.
        if LINES["md2docx"]:
            cmd = (LINES["md2docx"].replace("<report>.md", (work / "report.md").as_posix())
                   .replace("<report>.docx", (work / "both.docx").as_posix()).replace("<scratch>", scratch)
                   + ' "A title"')
            rc, out, err = run(cmd)
            said = re.sub(r"\s+", " ", out + " " + err)   # Windows PowerShell may wrap a program's error text
            check(tag + ": md2docx.py refuses the title given both ways, saying so",
                  rc != 0 and "were both given" in said and not (work / "both.docx").exists(),
                  (cmd, rc, out[-200:], err[-300:]))

        # 4. The snapshot step (cite-check, proofread) into the folder with a space and an em dash,
        #    from a draft whose own name holds $5 and a backtick before n (C5). Its path goes in a
        #    file written by Python (with a byte-order mark and a final \r\n, as an editor may).
        draft = tmp / "My Draft $5 `n \u2014 v2.md"
        draft.write_text("The Court held so.[^1]\n\n[^1]: Brown v. Board of Educ., 347 U.S. 483, 495 (1954).\n",
                         encoding="utf-8")
        (work / "draft-path.txt").write_bytes(b"\xef\xbb\xbf" + draft.as_posix().encode("utf-8") + b"\r\n")
        snap = work / "snapshot.md"
        if LINES["snapshot"]:
            rc, out, err = run(LINES["snapshot"].replace("<scratch>/snapshot.docx", snap.as_posix())
                               .replace("<scratch>", scratch))
            info = argv_of(out) or {}
            check(tag + ": cite-check's snapshot line copies a draft named with $5 and a backtick (path in a file) "
                  "and write-protects the copy",
                  rc == 0 and snap.is_file() and snap.read_bytes() == draft.read_bytes()
                  and isinstance(info, dict) and info.get("read_only") is True, (rc, out, err[-300:]))
            # Why the path goes in a file, as a fact about this PowerShell: the same path in double
            # quotation marks does not reach the script as written.
            rc, out, err = run('python3 "%s" "%s"' % (argv_py, draft.as_posix()))
            check(tag + ": that draft's path in double quotes does not arrive as written (why it goes in a file)",
                  argv_of(out) != [draft.as_posix()], (rc, out, err[-300:]))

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
            # The companion ledger, named after the draft ($5 and a backtick), its path in a file (C5).
            if LINES["ledger_render"] and data is not None:
                (work / "ledger_final.json").write_bytes((work / "ledger_args.json").read_bytes())
                ledger_md = tmp / "My Draft $5 `n \u2014 Citation Ledger (Claude).md"
                (work / "ledger-path.txt").write_bytes(ledger_md.as_posix().encode("utf-8") + b"\n")
                rc, out, err = run(LINES["ledger_render"].replace("<scratch>", scratch))
                want = subprocess.run([sys.executable, "-B", str(HERE / "cite-check" / "scripts" / "citation_ledger.py"),
                                       "--render", (work / "ledger_final.json").as_posix(), "--extract",
                                       (work / "extract.json").as_posix()], capture_output=True).stdout.replace(b"\r\n", b"\n")
                got = ledger_md.read_bytes() if ledger_md.is_file() else None
                check(tag + ": citation_ledger.py --render --out-file writes the ledger under the draft's name ($5, backtick)",
                      rc == 0 and got == want and b"347 U.S. 483" in want, (rc, out[-200:], err[-300:]))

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
            dest = tmp / "My Draft $5 `n \u2014 Proofread redline.docx"
            (work / "redline-path.txt").write_bytes(dest.as_posix().encode("utf-8"))
            cmd = LINES["copy_new"].replace("<scratch>", scratch)
            rc, out, err = run(cmd)
            check(tag + ": proofread's copy-new line writes the redline under its name ($5, backtick, em dash; path in a file)",
                  rc == 0 and dest.is_file() and dest.read_bytes() == b"PK stand-in", (rc, out, err[-200:]))
            rc, out, err = run(cmd)
            check(tag + ": run again, copy-new leaves the file and says exists", rc == 1 and '"exists"' in out,
                  (rc, out, err[-200:]))

        # 7a. INSTALL.md's line that finds the installed setup.py (N6), with a home folder whose
        #     name has a space and an em dash: it prints the newer cached copy of this plugin.
        if FIND_SETUP:
            home, want = fake_plugins_home(tmp)
            saved = dict(env)
            env.update(HOME=str(home), USERPROFILE=str(home))
            try:
                rc, out, err = run(FIND_SETUP)
            finally:
                env.clear()
                env.update(saved)
            check(tag + ": INSTALL.md's line finds the newest installed setup.py",
                  rc == 0 and Path(out.strip()) == want, (rc, out[-300:], err[-300:]))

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

# INSTALL.md's line in a POSIX shell too, where there is one (macOS, Linux, Git Bash).
sh = shutil.which("sh")
if FIND_SETUP and sh:
    tmp = Path(tempfile.mkdtemp())
    try:
        home, want = fake_plugins_home(tmp)
        cmd = FIND_SETUP if os.name != "nt" else "python" + FIND_SETUP[len("python3"):]
        env = dict(os.environ, HOME=str(home), USERPROFILE=str(home),
                   PATH=os.pathsep.join([os.path.dirname(sys.executable), os.environ.get("PATH", "")]))
        p = subprocess.run([sh, "-c", cmd], capture_output=True, env=env, cwd=str(tmp), timeout=60)
        out = p.stdout.decode("utf-8", "replace")
        check("sh: INSTALL.md's line finds the newest installed setup.py",
              p.returncode == 0 and Path(out.strip()) == want, (p.returncode, out[-300:], p.stderr[-300:]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

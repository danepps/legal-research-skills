#!/usr/bin/env python3
"""Self-test for how the hooks start: hooks.json and hooks/scripts/run_hook.sh (WIN3 and WIN7,
2026-12-18). Run: python3 tests/test_hook_launcher.py

Each hooks.json command is one line that sh and PowerShell both read (WIN7). Under sh (macOS,
Linux, Git Bash on Windows) it runs run_hook.sh, which picks the interpreter: python3 on macOS
and Linux as before, and on Windows the first of python3, python and py -3 that starts and
reports its version. Under PowerShell (Windows without Git Bash, where there is no sh) a
PowerShell part of the same line does the Windows probe itself. These tests check that the hook's
standard input, standard output and exit status pass through unchanged (exit 2 blocks and never
leads to a second interpreter), that the interpreter gets -I -B -X utf8, and that with no working
interpreter the hook exits 0.

Three kinds of test:
- the text of hooks.json;
- the real hooks.json command lines, run in every hook shell found here (sh; pwsh and
  powershell), against a copy of the hooks folder under a path with a space, with a stand-in
  hook script and with the real summary note;
- fake interpreters (small sh scripts) on a PATH that holds nothing else, to try each
  interpreter name on the Windows rules, through run_hook.sh and through the PowerShell part.
  The fakes need a POSIX system; on Windows a fake Microsoft Store alias (a .cmd file) is used
  instead, in front of the real Python.
A shell that is not found is skipped with a message, unless HOOK_TEST_REQUIRE names it
(comma-separated: sh, pwsh, powershell); the Windows CI job sets it so that a missing shell fails.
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

HERE = Path(__file__).resolve().parent
HOOKS = HERE.parent
PLUGIN = HOOKS.parent
LAUNCHER = HOOKS / "scripts" / "run_hook.sh"
SH = shutil.which("sh")
REQUIRED = {s.strip() for s in os.environ.get("HOOK_TEST_REQUIRE", "").split(",") if s.strip()}

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok or not detail else "\n     " + detail))
    if not ok:
        fails += 1


def skip(shell, why):
    if shell in REQUIRED:
        check("%s is required here (HOOK_TEST_REQUIRE) and found" % shell, False, why)
    else:
        print("skip %s: %s" % (shell, why))


# The developer's own machine loads a personal quote-guard mod through these variables.
CLEAN_ENV = {k: v for k, v in os.environ.items()
             if k not in {"CLAUDE_CODE_PLUGIN_DIRS", "LEGAL_RESEARCH_QUOTE_CHECK"}}

# ---- hooks.json --------------------------------------------------------------------------
with open(HOOKS / "hooks.json", encoding="utf-8") as f:
    hooks = json.load(f)["hooks"]
entries = [h for groups in hooks.values() for group in groups for h in group["hooks"]]
commands = {}
for h in entries:
    for name in ("summary_note.py", "quote_check.py"):
        if "/hooks/scripts/%s\"" % name in h["command"]:
            commands[name] = h["command"]
check("hooks.json has two command hooks, one per script", len(entries) == 2 and len(commands) == 2,
      repr([h["command"][:120] for h in entries]))
check("no hook sets shell or args: each runs in the default hook shell, which differs by machine",
      all("shell" not in h and "args" not in h for h in entries), repr(entries))

SH_PART = ('set hook "\\" <#"; exec sh "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/run_hook.sh" '
           '"${CLAUDE_PLUGIN_ROOT}/hooks/scripts/%s" #>; ')
for name, cmd in commands.items():
    check("%s: the sh part runs run_hook.sh, every path in double quotes, then a comment to the end" % name,
          cmd.startswith(SH_PART % name), cmd[:200])
    ps = cmd[len(SH_PART % name):]
    check("%s: the PowerShell part names the same script by $env:CLAUDE_PLUGIN_ROOT" % name,
          ps.startswith('$s="$env:CLAUDE_PLUGIN_ROOT/hooks/scripts/%s";' % name), ps[:120])
    check("%s: the PowerShell part has no newline and no ${...} placeholder" % name,
          "\n" not in ps and "${" not in ps, ps)
    for piece, what in (
            ("foreach($c in 'python3','python','py'){$r=@();if($c -eq 'py'){$r=@('-3')};",
             "tries python3, python, py -3 in that order"),
            ("-CommandType Application", "looks only for programs, not aliases or functions"),
            ("$(@()|& $x @r -I -S -c ", "asks each for its version with nothing on its standard input"),
            ("if([int]$v -ge 311){$u=$x;$ur=$r;break};if(!$o){$o=$x;$or=$r}", "prefers 3.11 or later, else the first Python 3"),
            ("no working Python 3 found (tried python3, python, py -3); %s skipped');exit 0" % name,
             "with no Python: one line on stderr, exit 0"),
            ("& $u @ur -I -B -X utf8 $s;exit $LASTEXITCODE", "runs the script with -I -B -X utf8 and returns its exit status")):
        check("%s: the PowerShell part %s" % (name, what), piece in ps, ps)
if len(commands) == 2:
    a, b = commands["summary_note.py"], commands["quote_check.py"]
    check("the two commands are the same line but for the script name",
          a.replace("summary_note.py", "X") == b.replace("quote_check.py", "X"))
check("the scripts hooks.json names exist",
      all((HOOKS / "scripts" / n).is_file() for n in ("run_hook.sh", "summary_note.py", "quote_check.py")))

# -I ignores PYTHONDONTWRITEBYTECODE, so each interpreter line must carry -B itself: a host that
# ships its own Python inside a signed bundle must not have bytecode written into it (1.6.30).
# -I also ignores PYTHONUTF8, so UTF-8 mode on Python 3.11-3.14 on Windows needs -X utf8.
launcher_text = LAUNCHER.read_text(encoding="utf-8")
exec_lines = [ln.strip() for ln in launcher_text.splitlines() if ln.strip().startswith("exec ")]
check("every interpreter the launcher starts gets -I -B -X utf8",
      len(exec_lines) == 3 and all(' -I -B -X utf8 "$script"' in ln for ln in exec_lines), repr(exec_lines))
check("macOS and Linux run python3 with no probe",
      'if [ "${OS:-}" != Windows_NT ]; then\n  exec python3 -I -B -X utf8 "$script"\nfi' in launcher_text)

# Input with a right double quotation mark and a section sign, as UTF-8 bytes.
HOOK_INPUT = json.dumps({"last_assistant_message": "The Court said \u201cevery \u00a7 counts.\u201d"},
                        ensure_ascii=False).encode("utf-8")


def launch(script, env, inp=HOOK_INPUT):
    p = subprocess.run([SH, str(LAUNCHER), script], input=inp, capture_output=True, env=env)
    return p.returncode, p.stdout, p.stderr.decode("utf-8", "replace")


# ---- the hook shells ---------------------------------------------------------------------
# How Claude Code hands a command to each shell (hooks reference, 'Exec form and shell form' and
# 'Reference scripts by path in PowerShell hooks'; plugins reference, 'Where each variable
# resolves'): under sh it substitutes ${CLAUDE_PLUGIN_ROOT} into the text (on Windows with
# forward slashes); under PowerShell it rewrites ${CLAUDE_PLUGIN_ROOT} to ${env:CLAUDE_PLUGIN_ROOT}.
# Both export CLAUDE_PLUGIN_ROOT. How Claude Code starts PowerShell (its flags) is not
# documented; -NoProfile -Command is used here, as in the reference's own PowerShell examples.
def shell_argv(shell, exe, command, root):
    if shell == "sh":
        return [exe, "-c", command.replace("${CLAUDE_PLUGIN_ROOT}", root.as_posix())]
    return [exe, "-NoProfile", "-Command", command.replace("${CLAUDE_PLUGIN_ROOT}", "${env:CLAUDE_PLUGIN_ROOT}")]


def run_hook(shell, exe, name, root, env, inp=HOOK_INPUT, cwd=None):
    env = dict(env, CLAUDE_PLUGIN_ROOT=str(root))
    p = subprocess.run(shell_argv(shell, exe, commands[name], root), input=inp, capture_output=True,
                       env=env, cwd=str(cwd or root), timeout=180)
    return p.returncode, p.stdout, p.stderr


SHELLS = []
if SH:
    SHELLS.append(("sh", SH))
else:
    skip("sh", "no sh on PATH (Windows without Git Bash)")
for ps_name in ("pwsh", "powershell"):
    exe = shutil.which(ps_name)
    if exe:
        SHELLS.append((ps_name, exe))
    else:
        skip(ps_name, "not on PATH")

# A stand-in hook script: echoes its input, then a line with curly quotes and a section sign,
# reports its flags and interpreter on stderr, and exits with HOOK_TEST_EXIT.
STAND_IN = r'''import os, sys
data = sys.stdin.buffer.read()
sys.stdout.buffer.write(data + "\n\u201cout\u201d \u00a7\n".encode("utf-8"))
sys.stdout.flush()
f = sys.flags
sys.stderr.write("flags isolated=%d dont_write_bytecode=%d utf8_mode=%d\n" % (f.isolated, f.dont_write_bytecode, f.utf8_mode))
sys.stderr.write("exe %s\n" % os.path.normcase(os.path.dirname(sys.executable)))
sys.stderr.flush()
sys.exit(int(os.environ.get("HOOK_TEST_EXIT", "0")))
'''
STAND_IN_OUT = HOOK_INPUT + "\n\u201cout\u201d \u00a7\n".encode("utf-8")


def stand_in_root(tmp):
    """A plugin folder under a path with a space, holding the real launcher and two stand-ins."""
    root = tmp / "plug in"
    scripts = root / "hooks" / "scripts"
    scripts.mkdir(parents=True)
    shutil.copyfile(LAUNCHER, scripts / "run_hook.sh")
    for name in ("summary_note.py", "quote_check.py"):
        (scripts / name).write_text(STAND_IN, encoding="utf-8")
    return root


def no_python_path(tmp):
    """A PATH with no Python on it; under sh it still needs sh itself."""
    d = tmp / "nopy"
    d.mkdir()
    if os.name == "nt":
        return os.pathsep.join([str(d)] + ([os.path.dirname(SH)] if SH else []))
    if SH:
        os.symlink(SH, d / "sh")
    return str(d)


if len(commands) == 2:
    for shell, exe in SHELLS:
        tmp = Path(tempfile.mkdtemp())
        try:
            root = stand_in_root(tmp)
            tag = "%s (%s)" % (shell, exe)

            rc, out, err = run_hook(shell, exe, "quote_check.py", root, dict(CLEAN_ENV, HOOK_TEST_EXIT="2"))
            e = err.decode("utf-8", "replace")
            check(tag + ": the Stop hook's exit 2 passes through", rc == 2, "exit %r, stderr %r" % (rc, e))
            check(tag + ": standard input reaches the script and its output comes back byte for byte"
                  " (path with a space)", out == STAND_IN_OUT, "stdout %r\n     stderr %r" % (out[:300], e))
            check(tag + ": the script ran with -I -B -X utf8",
                  "flags isolated=1 dont_write_bytecode=1 utf8_mode=1" in e, e)
            # Python writes \r\n on Windows; anything else (a shell's own error text) is a failure.
            check(tag + ": the script's standard error comes back unchanged",
                  re.fullmatch(r"flags isolated=1 dont_write_bytecode=1 utf8_mode=1\nexe [^\n]+\n",
                               e.replace("\r\n", "\n")) is not None, repr(e))
            check(tag + ": no bytecode written beside the script",
                  not (root / "hooks" / "scripts" / "__pycache__").exists())

            rc, out, err = run_hook(shell, exe, "summary_note.py", root, dict(CLEAN_ENV, HOOK_TEST_EXIT="0"))
            check(tag + ": the PostToolUse hook exits 0 with the script's output",
                  rc == 0 and out == STAND_IN_OUT, "exit %r, stdout %r, stderr %r" % (rc, out[:200], err[:300]))

            if shell == "sh" and os.name != "nt":
                print("skip %s: no-Python case (on macOS and Linux run_hook.sh runs python3 with no probe;"
                      " the fake-interpreter tests below cover the Windows rule)" % tag)
            else:
                env = dict(CLEAN_ENV, PATH=no_python_path(tmp))
                rc, out, err = run_hook(shell, exe, "quote_check.py", root, env)
                e = err.decode("utf-8", "replace")
                check(tag + ": no Python found: exit 0, nothing on standard output, one line on stderr",
                      rc == 0 and out == b"" and "no working Python 3 found (tried python3, python, py -3);"
                      " quote_check.py skipped" in e and len(e.strip().splitlines()) == 1,
                      "exit %r, stdout %r, stderr %r" % (rc, out, e))

            # The real summary note, from the real plugin folder: the same as run directly.
            transcript = tmp / "sess.jsonl"
            transcript.write_text(json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "sk1", "name": "Skill", "input": {"skill": "cite-check"}}]}}) + "\n",
                encoding="utf-8")
            inp = json.dumps({"transcript_path": str(transcript), "session_id": "t",
                              "tool_name": "WebFetch"}).encode("utf-8")
            rc, out, err = run_hook(shell, exe, "summary_note.py", PLUGIN, dict(CLEAN_ENV), inp)
            direct = subprocess.run([sys.executable, "-I", "-B", str(HOOKS / "scripts" / "summary_note.py")],
                                    input=inp, capture_output=True, env=dict(CLEAN_ENV))
            check(tag + ": the real summary note says the same through hooks.json as run directly",
                  rc == 0 and out == direct.stdout and b"additionalContext" in out,
                  "exit %r, %r vs %r, stderr %r" % (rc, out[:120], direct.stdout[:120], err[:300]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

# ---- with fake interpreters (POSIX only) ---------------------------------------------------
# Each fake answers the version probe (-I -S -c ...) with its configured version, or behaves as
# the Microsoft Store alias does (a message and a failing exit). Run as the hook, it logs its
# name and arguments, copies standard input to standard output and exits with FAKE_EXIT.
FAKE = r'''#!/bin/sh
name=__NAME__
if [ "$name" = py ]; then
  [ "$1" = -3 ] || { echo "py: expected -3" >&2; exit 3; }
  shift
fi
if [ "__MODE__" = store ]; then
  echo "Python was not found; run without arguments to install from the Microsoft Store" >&2
  exit 49
fi
if [ "$1 $2" = "-I -S" ]; then
  echo "probe $name" >> "$FAKE_LOG"
  printf '%s' __VERSION__
  exit 0
fi
echo "run $name $*" >> "$FAKE_LOG"
__CAT__
exit "${FAKE_EXIT:-0}"
'''

# The runners: run_hook.sh itself (Windows rule chosen with OS=Windows_NT), and the PowerShell
# part of hooks.json in each PowerShell found. Both must give the same log for the same fakes.
FAKE_RUNNERS = []
if SH is not None and os.name != "nt":
    FAKE_RUNNERS.append(("run_hook.sh", None))
    FAKE_RUNNERS += [(shell, exe) for shell, exe in SHELLS if shell != "sh"]

if not FAKE_RUNNERS:
    print("skip fake-interpreter tests: they need a POSIX system to run the fake interpreters"
          " (on Windows the real-interpreter tests above and the Store alias test below cover the Windows rule)")
else:
    cat = shutil.which("cat")

    def scenario(runner, fakes, os_value="Windows_NT", exit_code=0):
        """fakes: {name: version int (e.g. 313) or 'store'}. Returns (rc, stdout, stderr, log lines)."""
        shell, exe = runner
        tmp = Path(tempfile.mkdtemp())
        try:
            bin_dir = tmp / "bin"
            bin_dir.mkdir()
            for name, ver in fakes.items():
                p = bin_dir / name
                p.write_text(FAKE.replace("__NAME__", name)
                             .replace("__MODE__", "store" if ver == "store" else "ok")
                             .replace("__VERSION__", str(ver))
                             .replace("__CAT__", '"%s"' % cat), encoding="utf-8")
                p.chmod(0o755)
            log = tmp / "log"
            log.write_text("", encoding="utf-8")
            env = {"PATH": str(bin_dir), "FAKE_LOG": str(log), "FAKE_EXIT": str(exit_code)}
            if os_value is not None:
                env["OS"] = os_value
            if shell == "run_hook.sh":
                rc, out, err = launch("/plugin/hooks/scripts/quote_check.py", env)
            else:
                env["HOME"] = str(tmp)
                rc, out, err = run_hook(shell, exe, "quote_check.py", Path("/plugin"), env, cwd=tmp)
                err = err.decode("utf-8", "replace")
            return rc, out, err, log.read_text(encoding="utf-8").splitlines()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    RUN = "-I -B -X utf8 /plugin/hooks/scripts/quote_check.py"

    rc, out, err, log = scenario(FAKE_RUNNERS[0], {"python3": 309, "python": 313}, os_value=None, exit_code=2)
    check("macOS/Linux: python3 runs the hook with no probe, even when python is newer",
          log == ["run python3 " + RUN], repr(log))
    check("macOS/Linux: exit 2 and standard input pass through", rc == 2 and out == HOOK_INPUT, "exit %r" % rc)

    for runner in FAKE_RUNNERS:
        w = "Windows (%s): " % runner[0]
        rc, out, err, log = scenario(runner, {"python3": "store", "python": 313}, exit_code=2)
        check(w + "a python3 that does not start (the Store alias) is passed over for python",
              log == ["probe python", "run python " + RUN], repr(log) + " " + err)
        check(w + "exit 2 passes through and no second interpreter is tried",
              rc == 2 and sum(1 for ln in log if ln.startswith("run ")) == 1, "exit %r, log %r" % (rc, log))
        check(w + "standard input reaches the hook and its output comes back byte for byte",
              out == HOOK_INPUT, repr(out[:200]))

        rc, out, err, log = scenario(runner, {"python3": 312}, exit_code=0)
        check(w + "a python3 that works is used first", rc == 0 and log == ["probe python3", "run python3 " + RUN], repr(log))

        rc, out, err, log = scenario(runner, {"python": 309, "py": 313}, exit_code=1)
        check(w + "py -3 is used when it is the only 3.11 or later",
              log == ["probe python", "probe py", "run py " + RUN] and rc == 1, "exit %r, log %r" % (rc, log))

        rc, out, err, log = scenario(runner, {"python3": 310, "python": "store"}, exit_code=0)
        check(w + "with no 3.11 or later, the first Python 3 that starts is used",
              log == ["probe python3", "run python3 " + RUN], repr(log))

        rc, out, err, log = scenario(runner, {"python3": 207, "python": 313})
        check(w + "a Python 2 is passed over", log == ["probe python3", "probe python", "run python " + RUN], repr(log))

        rc, out, err, log = scenario(runner, {"python3": "store", "python": "store"})
        check(w + "no working interpreter: exit 0, nothing on standard output, one line on stderr",
              rc == 0 and out == b"" and log == [] and "no working Python 3 found" in err
              and "quote_check.py skipped" in err, "exit %r, out %r, err %r" % (rc, out, err))

        rc, out, err, log = scenario(runner, {})
        check(w + "no interpreter at all: exit 0", rc == 0 and out == b"" and log == [], "exit %r, err %r" % (rc, err))

# ---- Windows: a Microsoft Store alias in front of the real Python ---------------------------
# The alias is a program called python3 that prints a message and fails. A .cmd file stands in
# for it here; PowerShell finds it as a program as it finds the alias. The hook must run with the
# real Python, found as python, and the stand-in must only ever have been asked for its version.
STORE_CMD = ('@>>"%FAKE_LOG%" echo %1 %2\r\n'
             '@echo Python was not found; run without arguments to install from the Microsoft Store 1>&2\r\n'
             '@exit /b 9009\r\n')
if os.name == "nt" and len(commands) == 2:
    real_dir = os.path.dirname(sys.executable)
    if not os.path.isfile(os.path.join(real_dir, "python.exe")):
        print("skip Store alias test: no python.exe beside %s" % sys.executable)
    for shell, exe in SHELLS:
        if shell == "sh" or not os.path.isfile(os.path.join(real_dir, "python.exe")):
            continue
        tmp = Path(tempfile.mkdtemp())
        try:
            root = stand_in_root(tmp)
            fake_dir = tmp / "store"
            fake_dir.mkdir()
            (fake_dir / "python3.cmd").write_text(STORE_CMD, encoding="ascii", newline="")
            log = tmp / "store.log"
            log.write_text("", encoding="ascii")
            env = dict(CLEAN_ENV, PATH=os.pathsep.join([str(fake_dir), real_dir]), FAKE_LOG=str(log),
                       HOOK_TEST_EXIT="2")
            rc, out, err = run_hook(shell, exe, "quote_check.py", root, env)
            e = err.decode("utf-8", "replace")
            calls = [ln.strip() for ln in log.read_text(encoding="ascii", errors="replace").splitlines() if ln.strip()]
            tag = "%s (%s)" % (shell, exe)
            check(tag + ": a python3 that does not start Python (Store alias) is only probed, then passed over",
                  calls == ["-I -S"], repr(calls))
            check(tag + ": the hook ran with the real Python, found as python, and its exit 2 passed through",
                  rc == 2 and out == STAND_IN_OUT and ("exe " + os.path.normcase(real_dir)) in e,
                  "exit %r, stdout %r, stderr %r" % (rc, out[:200], e))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

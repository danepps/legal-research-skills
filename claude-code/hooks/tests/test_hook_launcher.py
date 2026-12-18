#!/usr/bin/env python3
"""Self-test for the hook launcher, hooks/scripts/run_hook.sh (WIN3, 2026-12-18).
Run: python3 tests/test_hook_launcher.py

hooks.json runs each hook script through run_hook.sh, which picks the interpreter: python3 on
macOS and Linux as before, and on Windows the first of python3, python and py -3 that starts and
reports its version. These tests check that the hook's standard input, standard output and exit
status pass through unchanged (exit 2 blocks and never leads to a second interpreter), that the
interpreter gets -I -B -X utf8, and that with no working interpreter the hook exits 0.

Two kinds of test:
- with the real Python on PATH, a stand-in hook script that echoes its input and exits 2
  (every platform where `sh` is found; on Windows that is Git Bash's sh);
- with fake interpreters (small sh scripts) on a PATH that holds nothing else, to try each
  interpreter name on the Windows branch (OS=Windows_NT). These need a POSIX system to run the
  fakes and are skipped on Windows, where the real-interpreter tests exercise that branch.
No network, no credentials.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOOKS = HERE.parent
LAUNCHER = HOOKS / "scripts" / "run_hook.sh"
SH = shutil.which("sh")

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok or not detail else "\n     " + detail))
    if not ok:
        fails += 1


# The developer's own machine loads a personal quote-guard mod through these variables.
CLEAN_ENV = {k: v for k, v in os.environ.items()
             if k not in {"CLAUDE_CODE_PLUGIN_DIRS", "LEGAL_RESEARCH_QUOTE_CHECK"}}

# ---- hooks.json --------------------------------------------------------------------------
with open(HOOKS / "hooks.json", encoding="utf-8") as f:
    commands = [h["command"] for groups in json.load(f)["hooks"].values()
                for group in groups for h in group["hooks"]]
want = {
    'sh "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/run_hook.sh" "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/summary_note.py"',
    'sh "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/run_hook.sh" "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/quote_check.py"',
}
check("hooks.json runs both hook scripts through run_hook.sh, every path in double quotes",
      len(commands) == 2 and set(commands) == want, repr(commands))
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


# ---- with the real interpreter -----------------------------------------------------------
STAND_IN = r'''import sys
data = sys.stdin.buffer.read()
sys.stdout.buffer.write(data)
sys.stdout.flush()
f = sys.flags
sys.stderr.write("flags isolated=%d dont_write_bytecode=%d utf8_mode=%d\n" % (f.isolated, f.dont_write_bytecode, f.utf8_mode))
sys.exit(2)
'''

if SH is None:
    print("skip real-interpreter tests: no sh on PATH (on Windows the hooks need Git Bash)")
else:
    tmp = Path(tempfile.mkdtemp())
    try:
        stand_in = tmp / "stand_in.py"
        stand_in.write_text(STAND_IN, encoding="utf-8")
        # Claude Code substitutes the plugin path with forward slashes under Git Bash.
        rc, out, err = launch(stand_in.as_posix(), dict(CLEAN_ENV))
        check("real Python: exit status 2 passes through", rc == 2, "exit %r, stderr %r" % (rc, err))
        check("real Python: standard input reaches the script and its output comes back byte for byte",
              out == HOOK_INPUT, repr(out[:200]))
        check("real Python: started with -I -B -X utf8",
              "flags isolated=1 dont_write_bytecode=1 utf8_mode=1" in err, err)
        check("real Python: no bytecode written beside the script", not (tmp / "__pycache__").exists())

        # The real summary note, through the launcher and directly: same output.
        note = (HOOKS / "scripts" / "summary_note.py").as_posix()
        transcript = tmp / "sess.jsonl"
        transcript.write_text(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "sk1", "name": "Skill", "input": {"skill": "cite-check"}}]}}) + "\n",
            encoding="utf-8")
        inp = json.dumps({"transcript_path": str(transcript), "session_id": "t",
                          "tool_name": "WebFetch"}).encode("utf-8")
        rc, out, err = launch(note, dict(CLEAN_ENV), inp)
        direct = subprocess.run([sys.executable, "-I", "-B", note], input=inp, capture_output=True, env=dict(CLEAN_ENV))
        check("real Python: the summary note says the same through the launcher as run directly",
              rc == 0 and out == direct.stdout and b"additionalContext" in out, "exit %r, %r vs %r" % (rc, out[:120], direct.stdout[:120]))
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

if SH is None or os.name == "nt":
    print("skip fake-interpreter tests: they need a POSIX system to run the fake interpreters"
          " (on Windows the real-interpreter tests above exercise the Windows branch)")
else:
    cat = shutil.which("cat")

    def scenario(fakes, os_value="Windows_NT", exit_code=0):
        """fakes: {name: version int (e.g. 313) or 'store'}. Returns (rc, stdout, stderr, log lines)."""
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
            rc, out, err = launch("/plugin/hooks/scripts/quote_check.py", env)
            return rc, out, err, log.read_text(encoding="utf-8").splitlines()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    RUN = "-I -B -X utf8 /plugin/hooks/scripts/quote_check.py"

    rc, out, err, log = scenario({"python3": 309, "python": 313}, os_value=None, exit_code=2)
    check("macOS/Linux: python3 runs the hook with no probe, even when python is newer",
          log == ["run python3 " + RUN], repr(log))
    check("macOS/Linux: exit 2 and standard input pass through", rc == 2 and out == HOOK_INPUT, "exit %r" % rc)

    rc, out, err, log = scenario({"python3": "store", "python": 313}, exit_code=2)
    check("Windows: a python3 that does not start (the Store alias) is passed over for python",
          log == ["probe python", "run python " + RUN], repr(log))
    check("Windows: exit 2 passes through and no second interpreter is tried",
          rc == 2 and sum(1 for ln in log if ln.startswith("run ")) == 1, "exit %r, log %r" % (rc, log))
    check("Windows: standard input reaches the hook and its output comes back byte for byte",
          out == HOOK_INPUT, repr(out[:200]))

    rc, out, err, log = scenario({"python3": 312}, exit_code=0)
    check("Windows: a python3 that works is used first", rc == 0 and log == ["probe python3", "run python3 " + RUN], repr(log))

    rc, out, err, log = scenario({"python": 309, "py": 313}, exit_code=1)
    check("Windows: py -3 is used when it is the only 3.11 or later",
          log == ["probe python", "probe py", "run py " + RUN] and rc == 1, "exit %r, log %r" % (rc, log))

    rc, out, err, log = scenario({"python3": 310, "python": "store"}, exit_code=0)
    check("Windows: with no 3.11 or later, the first Python 3 that starts is used",
          log == ["probe python3", "run python3 " + RUN], repr(log))

    rc, out, err, log = scenario({"python3": 207, "python": 313})
    check("Windows: a Python 2 is passed over", log == ["probe python3", "probe python", "run python " + RUN], repr(log))

    rc, out, err, log = scenario({"python3": "store", "python": "store"})
    check("Windows: no working interpreter: exit 0, nothing on standard output, one line on stderr",
          rc == 0 and out == b"" and log == [] and "no working Python 3 found" in err
          and "quote_check.py skipped" in err, "exit %r, out %r, err %r" % (rc, out, err))

    rc, out, err, log = scenario({})
    check("Windows: no interpreter at all: exit 0", rc == 0 and out == b"" and log == [], "exit %r, err %r" % (rc, err))

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

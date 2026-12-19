#!/usr/bin/env python3
"""Self-test for recount_links.py (C5): the link recount after a hand edit runs with Node.js where
there is one and is skipped, plainly, where there is none. Run: python3 test_recount_links_launcher.py

Both cases are tested on every machine, whether or not it has node:
- no node, through PATH: the launcher is run with PATH holding only an empty folder (and from an
  empty folder, which Windows may also search); and through the lookup, main(which=...);
- node, through the lookup: main() is given a which that returns this Python and a script that
  stands in for recount_links.mjs, which prints the arguments it got and exits with status 3; the
  launcher must pass on the arguments, the output and the exit status;
- where this machine has a real node, the real recount_links.mjs is started too (its usage error).
And legal-research/SKILL.md runs the recount through the launcher and says what exit status 4
means. No network.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LAUNCHER = os.path.join(HERE, "recount_links.py")

fails = 0


def check(name, cond, detail=""):
    global fails
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or not detail else "\n     " + repr(detail)[:400]))
    if not cond:
        fails += 1


TMP = tempfile.mkdtemp()
try:
    args = [os.path.join(TMP, "run output \u2014 1.json"), os.path.join(TMP, "Memo $5 \u00a7 1983.md"), "--edited"]

    # ---- no node, through PATH -------------------------------------------------------------
    empty = os.path.join(TMP, "empty folder")
    os.makedirs(empty)
    env = dict(os.environ, PATH=empty)
    p = subprocess.run([sys.executable, "-B", LAUNCHER, *args], capture_output=True, env=env, cwd=empty)
    out, err = p.stdout.decode("utf-8"), p.stderr.decode("utf-8", "replace")
    try:
        said = json.loads(out)
    except ValueError:
        said = None
    check("no node on PATH: exit status 4, nothing run", p.returncode == 4, (p.returncode, out, err))
    check("no node on PATH: one JSON line says the recount was skipped, why, and what to install",
          out.count("\n") == 1 and isinstance(said, dict) and said.get("skipped") == "recount"
          and "Node.js" in said.get("reason", "") and "https://nodejs.org" in said.get("install", ""), out)
    check("no node on PATH: standard error says the same in a sentence",
          "link recount did not run" in err and "https://nodejs.org" in err and "Traceback" not in err, err)

    # ---- no node, and node, through the lookup ------------------------------------------------
    sys.path.insert(0, HERE)
    import recount_links  # noqa: E402

    check("the launcher starts recount_links.mjs beside it",
          os.path.samefile(recount_links.SCRIPT, os.path.join(HERE, "recount_links.mjs")), recount_links.SCRIPT)
    stand_in = os.path.join(TMP, "stand-in.py")
    with open(stand_in, "w", encoding="utf-8") as f:
        f.write("import json, sys\nsys.stdout.write(json.dumps(sys.argv[1:]))\nsys.exit(3)\n")
    probe = ("import sys; sys.path.insert(0, %r); import recount_links as r; "
             "found = %s; sys.exit(r.main(sys.argv[1:], which=lambda name: found, script=%r))")
    p = subprocess.run([sys.executable, "-B", "-c", probe % (HERE, "None", stand_in), *args], capture_output=True)
    check("no node by the lookup: exit status 4 and the skipped line",
          p.returncode == 4 and json.loads(p.stdout.decode("utf-8")).get("skipped") == "recount", (p.returncode, p.stdout))
    p = subprocess.run([sys.executable, "-B", "-c", probe % (HERE, repr(sys.executable), stand_in), *args],
                       capture_output=True)
    check("node found by the lookup: the script gets the arguments as given, its output and exit status pass through",
          p.returncode == 3 and json.loads(p.stdout.decode("utf-8")) == args and p.stderr == b"",
          (p.returncode, p.stdout[:300], p.stderr[-300:]))
    asked = []
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = recount_links.main([], which=lambda name: asked.append(name), script=stand_in)
    check("the lookup asks for node", asked == ["node"] and rc == 4, asked)

    # ---- a real node, where this machine has one ----------------------------------------------
    if shutil.which("node"):
        p = subprocess.run([sys.executable, "-B", LAUNCHER], capture_output=True)
        check("with this machine's node: recount_links.mjs runs (a call without arguments is its usage error, exit 1)",
              p.returncode == 1 and b"usage: node recount_links.mjs" in p.stderr, (p.returncode, p.stderr[-300:]))
    else:
        print("info this machine has no node: the real recount_links.mjs was not started (both cases above ran)")

    # ---- the skill runs the recount through the launcher --------------------------------------
    with open(os.path.join(HERE, "SKILL.md"), encoding="utf-8") as f:
        skill = f.read()
    flat = re.sub(r"\s+", " ", skill)
    check("legal-research/SKILL.md: the recount runs through recount_links.py, never node directly",
          'python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/recount_links.py" "<output-file>"' in skill
          and not re.search(r"`node \"", skill), "recount line")
    check("legal-research/SKILL.md: says what exit status 4 means (skipped, tell the user, deliver anyway)",
          "Exit status 4" in flat and "Node.js" in flat and "nodejs.org" in flat, "exit status 4")
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

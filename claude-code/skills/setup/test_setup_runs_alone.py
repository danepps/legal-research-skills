#!/usr/bin/env python3
"""Self-test: setup.py starts when it is the only file in its folder.

INSTALL.md has Codex download setup.py by itself, so there is no utf8_stdio.py beside that copy.
From 1.6.50 the lone copy stopped with "ModuleNotFoundError: No module named 'utf8_stdio'" before
doing anything. Run: python3 test_setup_runs_alone.py

Runs the copy with no command, which prints the usage text and exits 2 without reading or writing
any settings. No network, no credentials.
"""
import inspect
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
import utf8_stdio  # noqa: E402

fails = 0


def check(name, cond, detail=""):
    global fails
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or not detail else "\n     " + repr(detail)))
    if not cond:
        fails += 1


if __name__ == "__main__":
    utf8_stdio.use_utf8()
    folder = tempfile.mkdtemp(prefix="lrs-setup-alone-")
    try:
        alone = os.path.join(folder, "lrs-setup.py")
        shutil.copyfile(os.path.join(HERE, "setup.py"), alone)
        check("the copy is the only file in its folder", os.listdir(folder) == ["lrs-setup.py"], os.listdir(folder))
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        env.pop("PYTHONPATH", None)
        done = subprocess.run([sys.executable, alone], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        err = done.stderr.decode("utf-8", "replace")
        check("alone, with no command, it exits 2 (usage), not 1 (a traceback)", done.returncode == 2,
              (done.returncode, err[-400:]))
        check("no import error", "ModuleNotFoundError" not in err and "ImportError" not in err, err[-400:])
        check("the usage text is printed", "courtlistener" in err, err[:200])

        with open(os.path.join(HERE, "setup.py"), encoding="utf-8") as f:
            source = f.read()
        body = inspect.getsource(utf8_stdio.use_utf8).split("\n", 1)[1]
        wanted = "\n".join(("        " + line) if line.strip() else line for line in body.rstrip("\n").split("\n"))
        check("the stand-in in setup.py is utf8_stdio.use_utf8, line for line", wanted in source, wanted)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print("%d failure(s)" % fails)
    sys.exit(1 if fails else 0)

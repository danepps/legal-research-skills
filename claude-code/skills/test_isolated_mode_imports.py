#!/usr/bin/env python3
"""Self-test: every script of the plugin that imports a helper module from its own folder starts
when Python is run in isolated mode. Run: python3 test_isolated_mode_imports.py

Python puts a script's own folder at the front of sys.path, except in isolated mode (python -I),
with -P, or with PYTHONSAFEPATH set (Python 3.11 and later). A program that starts the scripts
that way, as the Dubitante Mac app starts check_memo_quotes.py (python3 -I -B), then gets
'ModuleNotFoundError: No module named ...' for the helper beside the script: from 1.6.50 to
1.6.52 every script whose __main__ block imports utf8_stdio stopped there. Each script now puts
its own folder on sys.path itself before the first such import.

What is run: every .py file under claude-code/ whose name does not start with test_, that has an
`if __name__ == "__main__":` block, and that imports (anywhere in the file) a module whose .py
file sits in the same folder. Each is started as `sys.executable -I -B SCRIPT` with no arguments,
standard input closed and a fresh empty working folder. With no arguments the scripts print their
usage or do a harmless read; the test fails if the output shows a missing-module error for a
helper beside the script, or any traceback at all (a script that got past its imports and then
printed usage shows none). A module that imports a sibling but has no command line is listed as
left out, by name. A third-party package that is not installed here (pymupdf's fitz, for
crop_pdf.py) would stop a script before it reaches its own helpers; such a script is run a second
time, still isolated, through runpy with an empty stand-in for that package, and the line says so.
No network, no credentials.
"""
import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent          # claude-code/skills
PLUGIN = HERE.parent                            # claude-code
TIMEOUT = 120
MISSING = re.compile(r"No module named '([^']+)'")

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


def sibling_imports(path):
    """Names of modules beside PATH that PATH imports, at any depth; and whether it has a __main__ block."""
    siblings = {p.stem for p in path.parent.glob("*.py")} - {path.stem}
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found, has_main = set(), False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
        elif isinstance(node, ast.If) and isinstance(node.test, ast.Compare) \
                and isinstance(node.test.left, ast.Name) and node.test.left.id == "__name__" \
                and any(isinstance(c, ast.Constant) and c.value == "__main__" for c in node.test.comparators):
            has_main = True
    return sorted(found & siblings), has_main


def run(cmd, cwd):
    """(exit status, output) of CMD with standard input closed; output decoded as UTF-8."""
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, cwd=str(cwd), timeout=TIMEOUT)
    out = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
    return p.returncode, out


# Runs a script as __main__ through runpy, with empty stand-ins for the named packages. runpy.run_path
# does not add the script's folder to sys.path, and -I keeps it off as well, so the script's own
# path set-up is what is tested.
STAND_IN = (
    "import runpy, sys, types\n"
    "script, names = sys.argv[1], sys.argv[2].split(',')\n"
    "for n in names:\n"
    "    sys.modules[n] = types.ModuleType(n)\n"
    "sys.argv = [script]\n"
    "runpy.run_path(script, run_name='__main__')\n"
)


def problems(out, siblings_here):
    """What in OUT shows the script did not start: a missing helper beside it, or a traceback."""
    missing = [m for m in MISSING.findall(out) if m.split(".")[0] in siblings_here]
    lines = [l.strip() for l in out.splitlines()
             if "No module named" in l or l.startswith("Traceback") or "Error:" in l and l[:1] not in " \t"]
    if missing:
        return "missing helper module(s) %s: %s" % (", ".join(sorted(set(missing))), " | ".join(lines[-3:]))
    if "Traceback (most recent call last)" in out:
        return "traceback: " + " | ".join(lines[-3:])
    return ""


scripts, left_out = [], []
for path in sorted(PLUGIN.rglob("*.py")):
    if path.name.startswith("test_") or "__pycache__" in path.parts:
        continue
    imports, has_main = sibling_imports(path)
    if not imports:
        continue
    (scripts if has_main else left_out).append((path, imports))

print("Python %s at %s" % (sys.version.split()[0], sys.executable))
for path, imports in left_out:
    print("     left out (no command line): %s (imports %s)" % (path.relative_to(PLUGIN).as_posix(), ", ".join(imports)))
# 34 programs on 2026-12-19; a much smaller number means the search above has stopped finding them.
check("found the scripts that import a helper beside them (%d)" % len(scripts), len(scripts) >= 30,
      [p.relative_to(PLUGIN).as_posix() for p, _ in scripts])

work = Path(tempfile.mkdtemp(prefix="isolated-mode-"))
try:
    for path, imports in scripts:
        name = path.relative_to(PLUGIN).as_posix()
        siblings_here = {p.stem for p in path.parent.glob("*.py")}
        cwd = work / ("%03d" % len(list(work.iterdir())))
        cwd.mkdir()
        try:
            code, out = run([sys.executable, "-I", "-B", str(path)], cwd)
            # A package that is not installed here, and is not a helper beside the script: run again with
            # a stand-in for it (and for any further one that then shows), at most three.
            stand_ins = []
            while len(stand_ins) < 3:
                absent = [m.split(".")[0] for m in MISSING.findall(out)]
                absent = [m for m in absent if m not in siblings_here and m not in stand_ins]
                if not absent:
                    break
                stand_ins.append(absent[0])
                code, out = run([sys.executable, "-I", "-B", "-c", STAND_IN, str(path), ",".join(stand_ins)], cwd)
            note = " (with a stand-in for %s, not installed here)" % ", ".join(stand_ins) if stand_ins else ""
            bad = problems(out, siblings_here)
            check("%s starts under python -I -B (exit %d)%s" % (name, code, note), not bad, bad)
        except subprocess.TimeoutExpired:
            check("%s starts under python -I -B" % name, False, "no exit within %d seconds" % TIMEOUT)
finally:
    shutil.rmtree(work, ignore_errors=True)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

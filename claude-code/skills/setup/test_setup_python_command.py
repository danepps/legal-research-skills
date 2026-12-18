#!/usr/bin/env python3
"""Self-test for setup.py's python_command (WIN3, 2026-12-18): the Python command the skills
should run, reported by `setup.py status`. Run: python3 test_setup_python_command.py

The interpreter names are faked by replacing probe_python; one real probe checks that the
interpreter running this test reports its own version. No network, no credentials.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import setup  # noqa: E402

fails = 0


def check(name, cond, detail=""):
    global fails
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or not detail else "\n     " + repr(detail)))
    if not cond:
        fails += 1


def with_versions(versions):
    """versions: {command: (major, minor, micro) or None}; unnamed commands do not start."""
    real = setup.probe_python
    setup.probe_python = lambda c: versions.get(c)
    try:
        return setup.python_command()
    finally:
        setup.probe_python = real


check("the commands tried, in order", setup.PYTHON_COMMANDS == ("python3", "python", "py -3"))

out = with_versions({"python3": (3, 13, 1), "python": (3, 12, 0)})
check("python3 that works is reported first", out["command"] == "python3" and out["ok"] is True
      and out["version"] == "3.13.1", out)

out = with_versions({"python": (3, 13, 1), "py -3": (3, 13, 1)})
check("Windows, python.org install (python3 is the Store alias): python", out["command"] == "python"
      and out["ok"] is True and out["tried"]["python3"] is None, out)

out = with_versions({"py -3": (3, 12, 4)})
check("only the py launcher works: py -3", out["command"] == "py -3" and out["ok"] is True, out)

out = with_versions({"python3": (3, 9, 6), "python": (3, 12, 0)})
check("a newer python is preferred to an older python3", out["command"] == "python" and out["ok"] is True, out)

out = with_versions({"python3": (3, 9, 6)})
check("only an older Python 3: reported, with ok false", out["command"] == "python3" and out["ok"] is False
      and out["version"] == "3.9.6", out)

out = with_versions({"python": (2, 7, 18)})
check("Python 2 is not a Python command", out["command"] is None and out["ok"] is False, out)

out = with_versions({})
check("nothing starts: command null", out["command"] is None and out["version"] is None
      and set(out["tried"]) == set(setup.PYTHON_COMMANDS), out)

# One real probe: the interpreter running this test, by its full path.
v = setup.probe_python([sys.executable])
check("a real interpreter reports its own version", v == tuple(sys.version_info[:3]), v)
check("a command that does not exist reports nothing",
      setup.probe_python("no-such-python-command-for-this-test") is None)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

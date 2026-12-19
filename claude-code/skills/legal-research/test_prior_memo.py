#!/usr/bin/env python3
"""Offline check of prior_memo.py (1.6.48, ticket SK1): the script the workflow's first agent runs
on args.priorMemo before a follow-up run reads an earlier memo.

Asserts that a readable Markdown memo is reported with its SHA-256 (the same as hashlib's), size and
line count and is left byte for byte as it was; and that a missing file, a folder, an empty or
blank file, a file that is not UTF-8, a relative path and a file that is not Markdown are each
refused with exit status 1 and a reason, never skipped. Plain asserts; stdlib only.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "prior_memo.py"
fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


def run(*argv):
    p = subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True, text=True, encoding="utf-8", timeout=60)
    try:
        out = json.loads(p.stdout)
    except ValueError:
        out = None
    return p.returncode, out, p.stderr


with tempfile.TemporaryDirectory() as td:
    memo = Path(td) / "AI Memos" / "Earlier Memo on Remedies.md"
    memo.parent.mkdir()
    body = "# Earlier Memo on Remedies\n\nAlpha v. Beta, 500 U.S. 1 (1991), controls. — “quoted”\n"
    memo.write_text(body, encoding="utf-8")
    raw = memo.read_bytes()
    before = os.stat(memo)

    print("a readable memo")
    code, out, _ = run(str(memo))
    check(code == 0 and out and out["ok"] is True and out["path"] == str(memo), "exit 0 and ok, with the path as given (%s)" % out)
    check(out and out["sha256"] == hashlib.sha256(raw).hexdigest() and out["bytes"] == len(raw) and out["lines"] == 3,
          "its SHA-256 is hashlib's over the file's bytes, with the size and line count")
    after = os.stat(memo)
    check(memo.read_bytes() == raw and after.st_mtime_ns == before.st_mtime_ns, "the file is unchanged")

    print("what is refused (exit 1, with a reason)")
    (Path(td) / "folder.md").mkdir()
    (Path(td) / "empty.md").write_bytes(b"")
    (Path(td) / "blank.md").write_text(" \n\n", encoding="utf-8")
    (Path(td) / "latin.md").write_bytes("café".encode("latin-1"))
    (Path(td) / "notes.txt").write_text("text", encoding="utf-8")
    cases = [
        (str(Path(td) / "missing.md"), "no file at this path"),
        (str(Path(td) / "folder.md"), "not a regular file"),
        (str(Path(td) / "empty.md"), "the file is empty"),
        (str(Path(td) / "blank.md"), "only white space"),
        (str(Path(td) / "latin.md"), "not UTF-8 text"),
        ("AI Memos/Earlier Memo on Remedies.md", "not an absolute path"),
        (str(Path(td) / "notes.txt"), "not a Markdown file"),
    ]
    for path, why in cases:
        code, out, _ = run(path)
        check(code == 1 and out and out["ok"] is False and why in out["error"] and "sha256" not in out, "%s: %s" % (os.path.basename(path), why))

    code, out, err = run()
    check(code == 2 and "usage" in err, "no argument: usage, exit 2")

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

#!/usr/bin/env python3
"""Self-test for save_memo.py's Windows file names (WIN5, hazard B11).
Run: python3 test_save_memo_windows_names.py

A memo's file name comes from its title, and a title can hold ":" or "?", which Windows refuses
in a file name. On Windows save_memo.py replaces them in the last part of the destination; on
macOS and Linux the name is used as given. Both branches are run here by switching ON_WINDOWS.
No network, no credentials.
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
import save_memo  # noqa: E402

fails = 0


def check(name, cond, detail=""):
    global fails
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or not detail else "\n     " + repr(detail)))
    if not cond:
        fails += 1


n = save_memo.windows_safe_name
check("a colon reads as a dash", n("Entrapment: a jury question.md") == "Entrapment - a jury question.md", n("Entrapment: a jury question.md"))
check("a question mark is dropped", n("Does \u00a7 1983 reach private parties?.md") == "Does \u00a7 1983 reach private parties.md")
check("other refused characters become dashes", n('A/B <c> "d" | e*.md') == "A-B -c- -d- - e-.md", n('A/B <c> "d" | e*.md'))
check("a trailing dot or space before the extension is dropped", n("Memo. .md") == "Memo.md", n("Memo. .md"))
check("a name with nothing to change is kept", n("Remedies memo \u2014 2026.md") == "Remedies memo \u2014 2026.md")


def save(dest, windows):
    tmp_out = os.path.join(TMP, "output.json")
    with open(tmp_out, "w", encoding="utf-8") as f:
        json.dump({"result": {"memo": "# Title\n\nBody.\n", "exitState": "complete", "counts": {}}}, f)
    old = save_memo.ON_WINDOWS
    save_memo.ON_WINDOWS = windows
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = save_memo.main([tmp_out, dest])
    finally:
        save_memo.ON_WINDOWS = old
    return rc, json.loads(buf.getvalue())


TMP = tempfile.mkdtemp()
try:
    if os.name != "nt":
        # On a system that allows these characters, the given name is written unchanged.
        rc, out = save(os.path.join(TMP, "mac", "Is it a jury question?.md"), windows=False)
        check("macOS/Linux: the name is used as given, ? included",
              rc == 0 and out["path"] == os.path.join(TMP, "mac", "Is it a jury question?.md") and os.path.isfile(out["path"]), out)
    rc, out = save(os.path.join(TMP, "win", "Entrapment: is it a jury question?.md"), windows=True)
    want = os.path.join(TMP, "win", "Entrapment - is it a jury question.md")
    check("Windows: the file is written under the safe name, and path says so",
          rc == 0 and out["path"] == want and os.path.isfile(want), out)
    rc, out = save(os.path.join(TMP, "win", "Entrapment: is it a jury question?.md"), windows=True)
    check("Windows: the safe name is not overwritten either", rc == 2 and out["saved"] is False, out)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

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
from utf8_stdio import use_utf8  # noqa: E402

use_utf8()  # the names printed below include characters outside the Windows ANSI code page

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
check("a trailing space or dot after the extension is dropped", n("memo.md ") == "memo.md" and n("memo.md.") == "memo.md",
      (n("memo.md "), n("memo.md.")))

# Reserved device names (Microsoft, "Naming Files, Paths, and Namespaces"): CON, PRN, AUX, NUL,
# COM1-9, COM and a superscript 1-3, LPT likewise; in any case; alone or "followed immediately by
# an extension" (NUL.txt and NUL.tar.gz are both NUL). Each gets a "_" after the device name.
RESERVED = [
    ("CON.md", "CON_.md"), ("con.md", "con_.md"), ("Con", "Con_"), ("PRN.md", "PRN_.md"),
    ("aux.md", "aux_.md"), ("NUL.tar.md", "NUL_.tar.md"), ("nul.md", "nul_.md"),
    ("COM1.md", "COM1_.md"), ("com9.md", "com9_.md"), ("LPT1.md", "LPT1_.md"), ("lpt5.md", "lpt5_.md"),
    ("COM\u00b9.md", "COM\u00b9_.md"), ("COM\u00b2.md", "COM\u00b2_.md"), ("LPT\u00b3.md", "LPT\u00b3_.md"),
    ("CON .md", "CON_.md"), ("CON.md ", "CON_.md"),
    ("Aux?.md", "Aux_.md"),
    ("CONIN$.md", "CONIN$_.md"), ("conout$", "conout$_"),
]
for given, want in RESERVED:
    check("reserved name %r -> %r" % (given, want), n(given) == want, n(given))
NOT_RESERVED = ["COM0.md", "LPT0.md", "COM10.md", "CONSOLE.md", "Con law memo.md", "NULL.md",
                "AUXILIARY.md", "my CON.md", "CONIN.md", "CONOUT$S.md", "COM\u2074.md", ".con", "Contract: aux.md", "Aux: notes.md"]
for given in NOT_RESERVED:
    check("not a reserved name, kept apart from refused characters: %r" % given,
          n(given) == given.replace(": ", " - "), n(given))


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
    rc, out = save(os.path.join(TMP, "win", "Con.md"), windows=True)
    want = os.path.join(TMP, "win", "Con_.md")
    check("Windows: a memo titled with a reserved device name is written as Con_.md",
          rc == 0 and out["path"] == want and os.path.isfile(want), out)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

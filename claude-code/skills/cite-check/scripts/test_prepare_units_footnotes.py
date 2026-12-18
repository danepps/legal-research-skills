#!/usr/bin/env python3
"""prepare_units.py --footnotes names only footnotes the draft has (1.6.48, ticket SK1).

Finding 1 of the 2026-12-15 Codex review of Dubitante: on the 13-note DOCX that
test_extract_cites.py builds, asking for note 99 printed footnotes [99], and the workflow
recorded a 'complete' partial pass of a note that does not exist. Runs the real extractor on that
same draft (the builder is taken from test_extract_cites.py, so the two cannot drift) and asserts:

  * note 99 alone: exit 1, a plain message, footnotes [] and missing ["99"];
  * 2 and 99: footnotes [2] with note 2's units, missing ["99"], exit 0, the missing note named;
  * a range past the last note (10-20): footnotes 10-13, missing ["14-20"]; a range up to 2**63-1
    is answered at once, never expanded;
  * a real note with a citation and no quotation still selects it, with no unit ids;
  * commas and an en dash are read; a selection it cannot read exits 2;
  * a draft with no numbered footnotes has none to select.
Plain asserts; stdlib only.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
EXTRACT = os.path.join(HERE, "extract_cites.py")
PREPARE = os.path.join(HERE, "prepare_units.py")
fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


def builder():
    """build_docx from test_extract_cites.py, without running that file's checks."""
    src = open(os.path.join(HERE, "test_extract_cites.py"), encoding="utf-8").read()
    cut = src.index("# ---- run")
    ns = {"__file__": os.path.join(HERE, "test_extract_cites.py"), "__name__": "test_extract_cites_builder"}
    exec(compile(src[:cut], "test_extract_cites.py", "exec"), ns)
    return ns["build_docx"]


def prepare(extract, *sel, timeout=30):
    p = subprocess.run([sys.executable, PREPARE, extract, "--footnotes", *sel], capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    try:
        out = json.loads(p.stdout)
    except ValueError:
        out = None
    return p.returncode, out, p.stderr


with tempfile.TemporaryDirectory() as td:
    docx = os.path.join(td, "draft.docx")
    extract = os.path.join(td, "extract.json")
    builder()(docx)
    p = subprocess.run([sys.executable, EXTRACT, docx, extract], capture_output=True, text=True, encoding="utf-8", timeout=120)
    if p.returncode != 0:
        print(p.stderr[-2000:])
        raise SystemExit("extract_cites.py failed")
    data = json.load(open(extract, encoding="utf-8"))
    units_path = os.path.join(td, "units.json")
    subprocess.run([sys.executable, PREPARE, extract, units_path], capture_output=True, text=True, encoding="utf-8", timeout=60, check=True)
    units = json.load(open(units_path, encoding="utf-8"))["units"]
    ids_in = lambda notes: [u["id"] for u in units if u.get("footnote") in set(notes)]
    check(data["footnote_count"] == 13 and sorted(int(k) for k in data["footnotes"]) == list(range(1, 14)), "the draft has 13 numbered footnotes")

    print("note 99 alone")
    code, out, err = prepare(extract, "99")
    check(code == 1 and out and out["footnotes"] == [] and out["unit_ids"] == [] and out["missing"] == ["99"],
          "exit 1, footnotes [], unit_ids [], missing ['99'] (%s %s)" % (code, out))
    check(out and out.get("error") == "This draft has no footnote 99; it has 13 footnotes. None of the chosen footnotes is in the draft, so there is nothing to check: choose footnotes the draft has."
          and out["error"] in err, "with a plain message, printed and on stderr")

    print("2 and 99")
    code, out, err = prepare(extract, "2", "99")
    check(code == 0 and out and out["footnotes"] == [2] and out["missing"] == ["99"] and out["unit_ids"] == ids_in([2]) and "error" not in out,
          "footnotes [2] with note 2's units, missing ['99'] (%s)" % out)
    check("This draft has no footnote 99; it has 13 footnotes." in err, "the missing note is named on stderr")
    check(out and set(out) == {"unit_ids", "footnotes", "missing", "last_footnote"} and out["last_footnote"] == 13,
          "the printed object keeps unit_ids and footnotes as before and adds missing and last_footnote")

    print("a range past the last note")
    code, out, err = prepare(extract, "10-20")
    check(code == 0 and out and out["footnotes"] == [10, 11, 12, 13] and out["missing"] == ["14-20"] and out["unit_ids"] == ids_in([10, 11, 12, 13]),
          "10-20 selects 10-13 and reports 14-20 missing (%s)" % out)
    check("This draft has no footnotes 14-20; it has 13 footnotes." in err, "and says so")
    code, out, _ = prepare(extract, "1-9223372036854775807", timeout=20)
    check(code == 0 and out and out["footnotes"] == list(range(1, 14)) and out["missing"] == ["14-9223372036854775807"],
          "a range to 2**63-1 is answered at once, never expanded")

    print("a real note with a citation and no quotation")
    # In this draft such notes are short forms: n.5 is "Doe, supra note 2, at 821."
    quoted = {u.get("footnote") for u in units}
    plain = sorted(int(k) for k, v in data["footnotes"].items() if (v.get("case_cites") or v.get("supra")) and int(k) not in quoted)
    check(bool(plain), "the draft has such a note (%s)" % plain)
    if plain:
        code, out, err = prepare(extract, str(plain[0]))
        check(code == 0 and out and out["footnotes"] == [plain[0]] and out["unit_ids"] == [] and out["missing"] == [] and not err.strip(),
              "note %d is selected, with no unit ids, nothing missing and nothing on stderr (%s)" % (plain[0], out))

    print("how a selection is written")
    code, out, _ = prepare(extract, "7,12–13", "99,98")
    check(code == 0 and out and out["footnotes"] == [7, 12, 13] and out["missing"] == ["98-99"], "commas and an en dash are read; adjacent missing numbers are one range (%s)" % out)
    for bad in ("abc", "0", "5-3", "1-"):
        code, out, err = prepare(extract, bad)
        check(code == 2 and out is None and "prepare_units.py --footnotes:" in err, "%r is refused with exit 2" % bad)

    print("a Markdown draft with a marker whose note was never written")
    gap = os.path.join(td, "gap.md")
    open(gap, "w", encoding="utf-8").write("One.[^1] Two.[^2] Three.[^3]\n\n[^1]: Doe v. Roe, 1 U.S. 1 (1790).\n[^3]: Roe v. Doe, 2 U.S. 2 (1791).\n")
    exg = os.path.join(td, "gap.json")
    subprocess.run([sys.executable, EXTRACT, gap, exg], capture_output=True, text=True, encoding="utf-8", timeout=60, check=True)
    code, out, err = prepare(exg, "1-5")
    check(code == 0 and out and out["footnotes"] == [1, 3] and out["missing"] == ["2", "4-5"] and out["last_footnote"] == 3,
          "has notes 1 and 3, and last_footnote is 3 though it has two notes (%s)" % out)

    print("a draft with no numbered footnotes")
    md = os.path.join(td, "plain.md")
    open(md, "w", encoding="utf-8").write("A draft with no notes at all.\n")
    ex2 = os.path.join(td, "plain.json")
    subprocess.run([sys.executable, EXTRACT, md, ex2], capture_output=True, text=True, encoding="utf-8", timeout=60, check=True)
    code, out, err = prepare(ex2, "1-10")
    check(code == 1 and out and out["footnotes"] == [] and out["missing"] == ["1-10"] and "This draft has no numbered footnotes" in out.get("error", ""),
          "has none to select: exit 1 with a plain message (%s)" % out)

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

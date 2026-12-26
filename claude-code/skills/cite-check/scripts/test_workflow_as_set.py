#!/usr/bin/env python3
"""Offline check that cite-check.workflow.js shows each typeface item of the Citation form
section 'as set' (1.6.55). Drives the workflow through workflow_harness.mjs with stubbed agents;
the stand-in for the agent that runs legal-research/typeface_as_set.py runs the real script, with
this Python, on an invented marked-up copy of the draft. Asserts that:

  * a typeface item's report line keeps its plain find string as code and gains ' — as set: '
    with the italic words as emphasis and the italic comma labelled; the key is written once;
    formFindings carries asSet and asSetTagged; counts has formTypefaceAsSet; the report prompt
    carries no rendering and no mark (the workflow places the rendering itself);
  * short-form and citation items, and a typeface item whose passage is not in the marked-up
    copy, are unchanged;
  * a report that lists a find string under another item's location gets no rendering, and text
    that looks like a mark survives unchanged (review 2026-12-25);
  * a result the agent changed (a tag moved, the old checksum kept) is refused;
  * when the agent fails, the report has no marks and the run's state is what it was;
  * the agent's command line starts with the run's Python command and holds no words of the draft.
Needs node; skips, with exit 0, when node is absent.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
WORKFLOW = os.path.join(os.path.dirname(HERE), "cite-check.workflow.js")
HARNESS = os.path.join(HERE, "workflow_harness.mjs")

DRAFT = """Courts have long held that "the power to tax involves the power to destroy."[^1] Later cases agree.[^2]

[^1]: See McCulloch v. Maryland, 17 U.S. (4 Wheat.) 316, 431 (1819).
[^2]: See Marbury v. Madison, 5 U.S. (1 Cranch) 137, 177 (1803).
"""
FMT = "\n\n".join([
    "[¶0] Courts have long held that \u201cthe power to tax involves the power to destroy.\u201d",
    "",
    "===== FOOTNOTES =====",
    "[n.1] <i>See McCulloch v. Maryland,</i> 17 U.S. (4 Wheat.) 316, 431 (1819).",
    "[n.2] <i>See</i> Marbury v. Madison, 5 U.S. (1 Cranch) 137, 177 (1803).",
])
FORM_FINDINGS = [
    {"rule": "fmt-case-name-roman", "location": {"where": "footnote", "note": 1},
     "find": "See McCulloch v. Maryland, 17 U.S.", "problem": "the case name and the comma are italic in a citation clause",
     "fix": "set McCulloch v. Maryland, and the comma, in roman"},
    {"rule": "fmt-signal-roman", "location": {"where": "footnote", "note": 2},
     "find": "Not In The Copy", "problem": "stand-in", "fix": "stand-in"},
    {"rule": "cite-short-form", "location": {"where": "footnote", "note": 2},
     "find": "Marbury v. Madison", "problem": "short-form stand-in", "fix": "stand-in"},
]
AS_SET = "*See McCulloch v. Maryland*\u27e8italic: ,\u27e9 17 U.S."
KEY_START = "_As set:_ beside a typeface finding's find string"

fails = 0


def check(cond, msg, detail=""):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg + ("" if cond or not detail else " -- %s" % (detail,)))
    if not cond:
        fails += 1


node = shutil.which("node")
if not node:
    print("node not found: workflow harness test skipped")
    sys.exit(0)


def run_script(name, *argv):
    return subprocess.run([sys.executable, os.path.join(HERE, name), *argv], check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


with tempfile.TemporaryDirectory() as td:
    md = os.path.join(td, "draft.md")
    ex = os.path.join(td, "extract.json")
    with open(md, "w", encoding="utf-8") as f:
        f.write(DRAFT)
    fmt_path = os.path.join(td, "fulltext_fmt.txt")
    with open(fmt_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(FMT)
    run_script("extract_cites.py", md, ex)
    units = json.loads(run_script("prepare_units.py", ex, os.path.join(td, "units.json")))
    ledger = json.loads(run_script("citation_ledger.py", ex, "--compact"))
    with open(ex, encoding="utf-8") as f:
        data = json.load(f)
    form = dict(data["form_checks"], available=True, fulltext_fmt=Path(fmt_path).as_posix(),
                findings=FORM_FINDINGS, case_name_candidates=[], aligned=2, unaligned=0)
    args = {
        "skillsDir": Path(os.path.dirname(os.path.dirname(HERE))).as_posix(), "extractPath": ex, "draftName": "d",
        "footnoteCount": data["footnote_count"], "unitCount": units["unit_count"], "unitNotes": units["unit_notes"],
        "caseCites": data["unique_case_cites"], "supraProblems": data["supra_problem_candidates"],
        "formChecks": form, "ledger": ledger["instances"], "secondaryCites": ledger["secondary"],
        "unitIds": None, "deep": False, "history": False, "zotero": False, "support": False,
    }
    ap = os.path.join(td, "args.json")
    with open(ap, "w", encoding="utf-8") as f:
        json.dump(args, f)

    def run(scenario, path=ap):
        p = subprocess.run([node, HARNESS, WORKFLOW, path, scenario], capture_output=True, text=True, encoding="utf-8",
                           env=dict(os.environ, AS_SET_PYTHON=sys.executable))
        if p.returncode != 0:
            print(p.stderr[-2000:])
            raise SystemExit("harness failed for scenario %s" % scenario)
        return json.loads(p.stdout.strip().splitlines()[-1])

    print("a typeface item is shown as set")
    r = run("as-set")
    rep = r["report"]
    check("`See McCulloch v. Maryland, 17 U.S.` \u2014 as set: %s \u2014 the case name" % AS_SET in rep,
          "the find string stays as code, and the passage as set follows it", rep)
    check(rep.count(KEY_START) == 1 and rep.index("### Typeface") < rep.index(KEY_START) < rep.index("as set: *See"),
          "the key is written once, before the first rendering")
    check("\u27e6" not in rep and "`Not In The Copy` \u2014 stand-in" in rep and "`Marbury v. Madison` \u2014 short-form" in rep
          and rep.count("as set:") == 1, "the other items are unchanged and no mark is left")
    ff = {f["find"]: f for f in r["formFindings"]}
    check(ff["See McCulloch v. Maryland, 17 U.S."].get("asSet") == AS_SET
          and ff["See McCulloch v. Maryland, 17 U.S."].get("asSetTagged") == "<i>See McCulloch v. Maryland,</i> 17 U.S.",
          "formFindings carries asSet and asSetTagged for it")
    check(all("asSetMark" not in f for f in r["formFindings"]) and "asSet" not in ff["Not In The Copy"] and "asSet" not in ff["Marbury v. Madison"],
          "and nothing for the others, and never the internal mark")
    check(r["reportPromptAsSetFree"], "the report agent is given no mark and no rendering")
    check(r["formTypefaceAsSet"] == 1, "counts.formTypefaceAsSet is 1")
    check(len(r["asSetPrompts"]) == 1 and r["asSetPrompts"][0].count("python3 \"") == 1
          and all(f["find"] not in r["asSetPrompts"][0] for f in FORM_FINDINGS),
          "one agent, one python3 command line, no words of the draft in its prompt")
    check("typeface-as-set" in r["agents"] and r["spend"]["costModel"].get("asSet") == 40000, "the agent is costed as asSet")
    base_state = r["exitState"]

    print("a result the agent changed is refused")
    t = run("as-set-tampered")
    check("as set:" not in t["report"] and KEY_START not in t["report"] and "\u27e6" not in t["report"]
          and all("asSet" not in f for f in t["formFindings"]) and t["formTypefaceAsSet"] == 0,
          "a tag moved under the old checksum: no rendering, no key, no mark, nothing in the data", t["report"])

    print("the agent fails")
    a = run("as-set-fails")
    check("as set:" not in a["report"] and "\u27e6" not in a["report"] and a["exitState"] == base_state
          and not any("as set" in d for d in a["degradation"]), "no marks, and the run's state is unchanged")

    u = run("as-set-unplaced")
    check("as set:" not in u["report"] and u["formTypefaceAsSet"] == 0 and u.get("formTypefaceAsSetUnplaced") == 1,
          "a rendering the report has no place for: formTypefaceAsSet is 0, formTypefaceAsSetUnplaced 1 (second review)", [u["formTypefaceAsSet"], u.get("formTypefaceAsSetUnplaced")])

    print("binding: a rendering goes only beside its own item (review 2026-12-25)")
    w = run("as-set-swapped")
    check("as set:" not in w["report"] and KEY_START not in w["report"],
          "find strings listed under each other's locations: no rendering at all", w["report"])
    m = run("as-set-markish")
    check("- n.1 \u2014 `see \u27e6as set 1\u27e7 here` \u2014 stray \u2014 also \u27e6as set 2\u27e7\n" in m["report"]
          and m["report"].count("as set:") == 1, "mark-shaped text survives unchanged; the real item is still shown as set", m["report"])

    print("a path that a shell would expand (review 2026-12-25)")
    def run_with(key, value, tag):
        up = os.path.join(td, "args-%s.json" % tag)
        with open(up, "w", encoding="utf-8") as f:
            json.dump(dict(args, **{key: value}), f)
        return run("as-set", up)
    for tag, value, what in (("tick", args["skillsDir"] + "/`id`", "a skillsDir holding a backtick"),
                             ("curly", args["skillsDir"] + "/\u201cx\u201d", "a skillsDir holding curly quotation marks")):
        u = run_with("skillsDir", value, tag)
        check(not u["asSetPrompts"] and "as set:" not in u["report"] and "\u27e6" not in u["report"],
              "%s: the script is not run and nothing is rendered" % what)
    u = run_with("formChecks", dict(form, fulltext_fmt=Path(fmt_path).as_posix() + '"$(touch pwned)"'), "fmt")
    check(len(u["asSetPrompts"]) == 1 and "$(" not in u["asSetPrompts"][0] and "pwned" not in u["asSetPrompts"][0],
          "a marked-up copy's path holding a quotation mark and $(...) never reaches the command line (second review)", u["asSetPrompts"][:1])

    print("Windows paths (second review 2026-12-25)")
    w = run_with("skillsDir", "C:\\Users\\Dan\\.claude\\skills", "win")
    check(len(w["asSetPrompts"]) == 1 and '"C:/Users/Dan/.claude/skills/legal-research/typeface_as_set.py" --' in w["asSetPrompts"][0],
          "a skillsDir with backslashes runs, written with forward slashes inside double quotes", w["asSetPrompts"][:1])
    bs_dir = os.path.join(td, "win\\style")
    os.makedirs(bs_dir, exist_ok=True)
    shutil.copyfile(fmt_path, os.path.join(bs_dir, "fulltext_fmt.txt"))
    b = run_with("formChecks", dict(form, fulltext_fmt=os.path.join(bs_dir, "fulltext_fmt.txt")), "bs")
    check(rep.split("as set: ")[1].split(" \u2014")[0] in b["report"] and b["formTypefaceAsSet"] == 1 and "win\\style" not in b["asSetPrompts"][0],
          "a marked-up copy in a folder with backslashes: rendered, and its path is not on the command line", b["report"][-300:])

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

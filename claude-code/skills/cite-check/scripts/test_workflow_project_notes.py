#!/usr/bin/env python3
"""Offline checks of the cite-check workflow's project notes (ticket M2-P, 1.6.59), under the
stubbed harness (workflow_harness.mjs; no model, no network).

A host application may pass args.projectMemory, the path of a read-only copy of the user's own
notes about the project. The script never opens the file. Builds the Markdown fixture of
test_workflow_support.py, runs the deterministic prep scripts, and asserts that:

  * a good path is accepted (a Unix path with a space, a Windows path with forward slashes, one
    with white space around it); a number, an object, a relative path, a path that does not end in
    .md and a path holding any refused character stop the run before any agent starts, with a
    message that says not to change, drop or reword the value, not to launch the workflow again,
    and to tell the user, and that never repeats the value; it is refused before dataPath is
    loaded, so a bad dataPath beside it does not bring back the relaunch wording;
  * null, an empty string and white space are the same as no argument: every prompt is byte for
    byte the prompt of the same run without it, in four runs that between them start every kind
    of agent the harness stubs (segment, existence, secondary existence, verify, support,
    re-verify, support re-verify, history, form, report);
  * given, the path reaches the Report agent alone. Every other prompt is byte for byte the prompt
    without it, and the Report prompt differs only by one block right before its closing line: the
    PROJECT NOTES paragraph word for word, then the cite-check sentence (test_project_notes_text.json);
  * the path is on no command line;
  * the result has no projectMemory key when none was given, and {path: <trimmed argument>} when
    one was;
  * the script's header holds the line "// host-arg: projectMemory" once, at the start of a line.
Skipped without node.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKFLOW = HERE.parent / "cite-check.workflow.js"
HARNESS = HERE / "workflow_harness.mjs"
TEXT = json.loads((HERE.parent.parent / "test_project_notes_text.json").read_text(encoding="utf-8"))
if (sys.stdout.encoding or "").lower().replace("-", "") != "utf8":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

DRAFT = """Courts have long held that "the power to tax involves the power to destroy" when applied to federal instrumentalities.[^1] The Court reaffirmed the principle two decades later.[^2] Scholars have disagreed[^3] about its scope, and some have gone further.[^4] Finally, a point with no page.[^5]

[^1]: McCulloch v. Maryland, 17 U.S. (4 Wheat.) 316, 431 (1819).
[^2]: See id. at 436; see also Marbury v. Madison, 5 U.S. (1 Cranch) 137, 177 (1803) (holding that it is emphatically the province of the judiciary to say what the law is).
[^3]: Jane Doe, The Taxing Power Reconsidered, 110 Harv. L. Rev. 815, 820 (1997); but see John Roe, Federalism and Finance 45 (2d ed. 2010).
[^4]: Cf. 42 U.S.C. § 1983; see generally Doe, supra note 3, at 822.
[^5]: Roe, supra note 3.
"""

# A typeface layer for the draft above (as test_workflow_as_set.py builds one), with one case-name
# candidate and one typeface finding, so the Form agent and the typeface-as-set agent run too.
FMT = "\n\n".join([
    "[¶0] Courts have long held that \u201cthe power to tax involves the power to destroy\u201d when applied to federal instrumentalities.",
    "",
    "===== FOOTNOTES =====",
    "[n.1] <i>McCulloch v. Maryland,</i> 17 U.S. (4 Wheat.) 316, 431 (1819).",
    "[n.2] <i>See id.</i> at 436; <i>see also</i> Marbury v. Madison, 5 U.S. (1 Cranch) 137, 177 (1803).",
])
FORM_FINDINGS = [{"rule": "fmt-case-name-roman", "location": {"where": "footnote", "note": 1},
                  "find": "McCulloch v. Maryland, 17 U.S.", "problem": "the case name and the comma are italic in a citation clause",
                  "fix": "set McCulloch v. Maryland, and the comma, in roman"}]
FORM_CANDIDATES = [{"location": "n.1", "name": "McCulloch v. Maryland", "expected": "roman", "actual": "italic",
                    "context": "McCulloch v. Maryland, 17 U.S. (4 Wheat.) 316"}]

# Runs the workflow with agents that only count, for the refusals: prints {ok, agents, message}.
ARGS_DRIVER = r"""
const fs = require('fs');
const src = fs.readFileSync(process.env.CC_WORKFLOW, 'utf8').replace(/^export const meta/m, 'const meta');
const AF = Object.getPrototypeOf(async function () {}).constructor;
const run = new AF('args', 'budget', 'agent', 'parallel', 'phase', 'log', 'pipeline', 'workflow', src);
let agents = 0, loads = 0;
const agent = async () => { agents++; throw new Error('stop: an agent started'); };
const workflow = async () => { loads++; throw new Error('no such module'); };
const budget = { total: null, spent: () => 0, remaining: () => Infinity };
run(JSON.parse(fs.readFileSync(process.env.CC_ARGS, 'utf8')), budget, agent, async (fns) => Promise.all(fns.map((f) => f())), () => {}, () => {}, null, workflow).then(
  () => console.log(JSON.stringify({ ok: true, agents, loads })),
  (e) => console.log(JSON.stringify({ ok: false, agents, loads, message: String(e && e.message) })));
"""

fails = 0


def sentences(text):
    """The sentences of a fixture text, the {path} line taken out."""
    return [s for s in re.split(r"(?<=\.)\s+(?=[A-Z])|\n", text.replace("\n  {path}\n", "\n")) if s]


def check_sentences(run, pairs, owners):
    """Each sentence of the PROJECT NOTES paragraph and of each agent's sentence is in exactly the
    prompts of the agents it belongs to. pairs: [(label, prompt)]; owners: {fixture key: label test}."""
    for key, owns in owners.items():
        text = TEXT["paragraph"] if key == "paragraph" else TEXT["sentences"][key]
        wrong = []
        for s in sentences(text):
            have = [l for l, p in pairs if s in p]
            want = [l for l, _ in pairs if owns(l)]
            if have != want:
                wrong.append((s[:60], have, want))
        check(not wrong, "%s: every sentence of %s is in exactly the prompts it belongs to (%d sentences)" % (run, key, len(sentences(text))), wrong)


def check(cond, msg, detail=""):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg + ("" if cond or not detail else "\n     " + repr(detail)[:1500]))
    if not cond:
        fails += 1


print("the marker line")
src_lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
check(src_lines.count("// host-arg: projectMemory") == 1 and sum("host-arg" in l for l in src_lines) == 1,
      "the script holds '// host-arg: projectMemory' once, at the start of a line, and no other host-arg line")

node = shutil.which("node")
if not node:
    print("node not found: cite-check project notes test skipped")
    sys.exit(1 if fails else 0)


def run_script(name, *argv):
    return subprocess.run([sys.executable, str(HERE / name), *argv], check=True, capture_output=True, text=True,
                          encoding="utf-8").stdout


REFUSAL = TEXT["refusal"]
GOOD = "/Users/someone/Project X/.dubitante/runs/r1/work/project-memory/project-memory.md"
WIN = "C:/Users/me/Project X/.dubitante/runs/r1/work/project-memory/project-memory.md"
BLOCK = TEXT["paragraph"].replace("{path}", GOOD) + "\n" + TEXT["sentences"]["cite-check:Report"]

with tempfile.TemporaryDirectory() as td:
    md = os.path.join(td, "draft.md")
    ex = os.path.join(td, "extract.json")
    with open(md, "w", encoding="utf-8") as f:
        f.write(DRAFT)
    run_script("extract_cites.py", md, ex)
    units = json.loads(run_script("prepare_units.py", ex, os.path.join(td, "units.json")))
    ledger = json.loads(run_script("citation_ledger.py", ex, "--compact"))
    support = json.loads(run_script("prepare_support_units.py", ex, "--compact"))
    with open(ex, encoding="utf-8") as f:
        data = json.load(f)
    fmt_path = os.path.join(td, "fulltext_fmt.txt")
    with open(fmt_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(FMT)
    FORM = dict(data["form_checks"], available=True, fulltext_fmt=Path(fmt_path).as_posix(), findings=FORM_FINDINGS,
                case_name_candidates=FORM_CANDIDATES, aligned=2, unaligned=0)
    ARGS = {
        "skillsDir": str(HERE.parent.parent), "extractPath": ex, "draftName": "d", "scratchDir": "/tmp/cc scratch",
        "footnoteCount": data["footnote_count"], "unitCount": units["unit_count"], "unitNotes": units["unit_notes"],
        "caseCites": data["unique_case_cites"], "supraProblems": data["supra_problem_candidates"],
        "formChecks": data["form_checks"], "ledger": ledger["instances"], "secondaryCites": ledger["secondary"],
        "unitIds": None, "deep": False, "history": True, "zotero": False,
        "support": True, "supportUnits": support["units"], "supportScope": "pincited",
    }
    n = [0]

    def write(obj):
        n[0] += 1
        path = os.path.join(td, "args-%d.json" % n[0])
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return path

    # scenario "custom": the one quotation resolved to McCulloch and judged a mismatch, so the
    # re-verify agent runs
    CUSTOM = {"resolutions": {"0": {"footnote": 1, "quote": "the power to tax involves the power to destroy",
                                    "source": "McCulloch v. Maryland, 17 U.S. (4 Wheat.) 316, 431 (1819)", "pincite": "431"}},
              "verdicts": {"0": {"verdict": "mismatch", "severity": "high"}}}

    def harness(scenario, extra=None):
        env = dict(os.environ, HARNESS_ALL_PROMPTS="1", HARNESS_CUSTOM=json.dumps(CUSTOM), AS_SET_PYTHON=sys.executable)
        p = subprocess.run([node, str(HARNESS), str(WORKFLOW), write(dict(ARGS, **(extra or {}))), scenario],
                           capture_output=True, text=True, encoding="utf-8", env=env)
        if p.returncode != 0:
            print(p.stderr[-2000:])
            raise SystemExit("harness failed for scenario %s" % scenario)
        return json.loads(p.stdout.strip().splitlines()[-1])

    def refusal(extra):
        env = dict(os.environ, CC_WORKFLOW=str(WORKFLOW), CC_ARGS=write(dict(ARGS, **extra)))
        p = subprocess.run([node, "-e", ARGS_DRIVER], capture_output=True, text=True, encoding="utf-8", env=env)
        return json.loads(p.stdout.strip().splitlines()[-1])

    print("arguments")
    for value, why in ((5, "a number"), ({"path": GOOD}, "an object"), ("notes/project-memory.md", "a relative path"),
                       ("/Users/someone/notes.txt", "a .txt path"), ("/Users/someone/notes.MD", "a path ending .MD"),
                       ('/Users/some"one/notes.md', "a double quote"), ("/Users/some`one/notes.md", "a backtick"),
                       ("/Users/some$one/notes.md", "a dollar sign"), ("C:\\Users\\me\\notes.md", "backslashes"),
                       ("/Users/some\none/notes.md", "a line feed inside"), ("/Users/some\rone/notes.md", "a carriage return inside"),
                       ("/Users/some\u2028one/notes.md", "a line separator inside"), ("/Users/some\u0000one/notes.md", "a null inside"), ("/Users/some\tone/notes.md", "a tab inside"), ("/Users/some\u0085one/notes.md", "a next-line control inside"),
                   ("/Users/some\u009bone/notes.md", "another C1 control inside"), ("/Users/some\u202eone/notes.md", "a right-to-left override inside"),
                   ("/Users/some\u2066one/notes.md", "a direction isolate inside"), ("/Users/some\u200fone/notes.md", "a right-to-left mark inside"),
                   ("/Users/some\u061cone/notes.md", "an Arabic letter mark inside"), ("/Users/some\u200bone/notes.md", "a zero-width space inside"),
                   ("/Users/some\u2060one/notes.md", "a word joiner inside"), ("/Users/some\u00adone/notes.md", "a soft hyphen inside"),
                   ("/Users/some\u3164one/notes.md", "a Hangul filler inside"),
                   ("/Users/some\uffa0one/notes.md", "a halfwidth Hangul filler inside"), ("/Users/some\u115fone/notes.md", "a Hangul choseong filler inside"),
                   ("/Users/some\U000e0100one/notes.md", "a supplementary variation selector inside"),
                   ("/Users/some\U000e0041one/notes.md", "a tag character inside"), ("/Users/some\u2062one/notes.md", "an invisible times inside"), ("/Users/some\ufff9one/notes.md", "an interlinear annotation mark inside"), ("/Users/some\u1160one/notes.md", "a Hangul jungseong filler inside"), ("/Users/some\u2064one/notes.md", "an invisible plus inside"),
                    ("/Users/some\ufeffone/notes.md", "a zero-width no-break space inside")):
        r = refusal({"projectMemory": value})
        m = r.get("message", "")
        shown = value if isinstance(value, str) else json.dumps(value)
        check(not r["ok"] and r["agents"] == 0 and m.startswith("cite-check workflow: unusable arguments") and REFUSAL in m
              and "Launch the workflow again" not in m and "projectMemory" in m and shown not in m,
              "%s is refused before any agent starts, with the no-relaunch wording and without the value" % why, m[:400])
    r = refusal({"projectMemory": 5, "dataPath": "/nowhere/data.workflow.js", "dataCounts": {"ledger": 1},
                 "ledger": None, "secondaryCites": None, "supportUnits": None})
    check(not r["ok"] and r["agents"] == 0 and r["loads"] == 0 and REFUSAL in r.get("message", "") and "Launch" not in r.get("message", ""),
          "a refused projectMemory stops the run before dataPath is loaded, with no relaunch wording", r)
    r = refusal({"footnoteCount": "x"})
    check(not r["ok"] and "Launch the workflow again" in r.get("message", "") and REFUSAL not in r.get("message", ""),
          "another problem alone still says to launch again, as before", r.get("message", "")[:300])
    for value, why in ((GOOD, "a Unix path with a space"), (WIN, "a Windows path with forward slashes"),
                       ("/Users/someone/\u2764\ufe0f Project/project-memory.md", "a heart emoji with its variation selector"),
                       ("/Users/someone/\U0001f468\u200d\U0001f469\u200d\U0001f467 Family/project-memory.md", "a family emoji joined by zero-width joiners"),
                       ("/Users/someone/1\ufe0f\u20e3 first/project-memory.md", "a keycap"),
                       ("/Users/someone/\u067e\u0631\u0648\u0698\u0647\u200c\u0647\u0627/project-memory.md", "Persian with a zero-width non-joiner"),
                       ("/Users/someone/\u0915\u094d\u200d\u0937/project-memory.md", "Devanagari with a zero-width joiner"),
                       ("  \n" + GOOD + " \t\n", "a path with white space around it")):
        r = harness("baseline", {"projectMemory": value})
        check(r["hasProjectMemoryKey"] and r["projectMemory"] == {"path": value.strip()}, "%s is accepted and echoed trimmed" % why,
              r.get("projectMemory"))

    # Four runs that between them start every kind of agent the harness stubs.
    RUNS = (("baseline", {}), ("adverse", {}), ("metadata", {"support": False, "supportUnits": None}),
            ("segment-missing", {"deep": True}), ("custom", {"history": False}),
            ("as-set", {"formChecks": FORM, "support": False, "supportUnits": None, "pythonCommand": "py -3"}))
    print("absent: null, empty and white space leave every prompt byte for byte")
    BASE = {}
    for scenario, extra in RUNS:
        base = harness(scenario, extra)
        BASE[scenario] = base
        kinds = sorted(set(re.split(r"[:]", p["label"])[0] for p in base["allPrompts"]))
        for given, why in ((None, "null"), ("", "an empty string"), (" \n\t ", "white space")):
            got = harness(scenario, dict(extra, projectMemory=given))
            check(got["allPrompts"] == base["allPrompts"] and not got["hasProjectMemoryKey"],
                  "%s: projectMemory as %s leaves all %d prompts byte for byte, and no result key (%s)"
                  % (scenario, why, len(base["allPrompts"]), ", ".join(kinds)))
        check(not base["hasProjectMemoryKey"], "%s: no projectMemory in the result without the argument" % scenario)
    seen = set(p["label"].split(":")[0] for b in BASE.values() for p in b["allPrompts"])
    want = {"segment", "exist", "exist-secondary", "verify", "support", "re-verify", "re-verify-support", "history", "Form",
            "typeface-as-set", "Report"}
    check(want <= seen, "the runs start these kinds of agent: %s" % ", ".join(sorted(want)), sorted(want - seen))
    # The script itself shows that the path can reach no prompt but the Report agent's, whatever
    # the run: PROJECT_MEMORY is read only to build MEMORY_RULE
    # and the result's echo, MEMORY_RULE only to build MEMORY_REPORT, and MEMORY_REPORT is used once,
    # in the Report prompt.
    src = WORKFLOW.read_text(encoding="utf-8")
    uses = lambda name: len(re.findall(r"\b%s\b" % name, src))
    check(uses("PROJECT_MEMORY") == 5 and uses("MEMORY_RULE") == 3 and uses("MEMORY_REPORT") == 3
          and src.count("${MEMORY_REPORT}") == 1 and src.index("${MEMORY_REPORT}") > src.index("const report = await must('Report'"),
          "the script uses the path only in the Report prompt and the result (PROJECT_MEMORY %d, MEMORY_RULE %d, MEMORY_REPORT %d uses)"
          % (uses("PROJECT_MEMORY"), uses("MEMORY_RULE"), uses("MEMORY_REPORT")))

    print("given: the path reaches the Report agent alone")
    for scenario, extra in RUNS:
        base = BASE[scenario]
        got = harness(scenario, dict(extra, projectMemory=" " + GOOD + "\n"))
        labels = [p["label"] for p in got["allPrompts"]]
        check(labels == [p["label"] for p in base["allPrompts"]], "%s: the same agents start" % scenario)
        holders = [p["label"] for p in got["allPrompts"] if GOOD in p["prompt"]]
        check(holders == ["Report"], "%s: the path is in the Report prompt and no other" % scenario, holders)
        for b, g in zip(base["allPrompts"], got["allPrompts"]):
            if b["label"] != "Report":
                check(b["prompt"] == g["prompt"], "%s %s: byte for byte the prompt without it" % (scenario, b["label"]))
                continue
            new = g["prompt"]
            check(new.count(BLOCK) == 1 and new.replace("\n\n" + BLOCK, "", 1) == b["prompt"]
                  and new.endswith(BLOCK + "\n\nReturn ONLY the finished report in Markdown via the report field."),
                  "%s Report: the prompt differs only by the PROJECT NOTES paragraph, word for word, and its sentence, "
                  "right before its closing line" % scenario)
        check(not any(re.search(r"(?:python3?|py -3) [^\n]*" + re.escape(GOOD), p["prompt"]) for p in got["allPrompts"]),
              "%s: the path is on no command line" % scenario)
        check_sentences(scenario, [(p["label"], p["prompt"]) for p in got["allPrompts"]],
                        {"paragraph": lambda l: l == "Report", "cite-check:Report": lambda l: l == "Report"})
        check(got["projectMemory"] == {"path": GOOD}, "%s: the result echoes the trimmed path" % scenario, got.get("projectMemory"))

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

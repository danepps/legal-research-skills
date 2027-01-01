#!/usr/bin/env python3
"""Offline checks of the legal-research workflow's project notes (ticket M2-P, 1.6.59), under the
stubbed harness (workflow_harness.mjs; no model, no network).

A host application may pass args.projectMemory, the path of a read-only copy of the user's own
notes about the project. The script never opens the file. This test asserts that:

  * a good path is accepted (a Unix path with a space, a Windows path with forward slashes, one
    with white space around it); a number, an object, a list, a relative path, a path that does not
    end in .md and a path holding any refused character (double quote, backtick, dollar sign,
    backslash, line feed, carriage return, tab, a line separator, a null) stop the run before any
    agent starts, with a message that says not to change, drop or reword the value, not to launch
    the workflow again, and to tell the user, and that never repeats the value; with another
    problem beside it, the message still says not to relaunch;
  * null, an empty string and white space are the same as no argument: every prompt is byte for
    byte the prompt of the same run with no projectMemory, in six runs that between them start
    every kind of agent;
  * given, the path reaches exactly the Scope agent, every Survey agent (a search vector, the
    Zotero sweep and the local-corpus sweep) and the Draft agent, and no other: not the prior-memo
    check, triage, a reader, a named-source retry, gap fill, the calibration reviewer, a
    cite-checker, a refutation voter, a later-history reader, a read after drafting, the
    session-model call-in, the Finalize pass or its repair round. Every other prompt is byte for
    byte the prompt without it, and each of the listed prompts differs only by one block: the
    PROJECT NOTES paragraph word for word, then that agent's sentence (test_project_notes_text.json);
  * with settings.houseNotes and projectMemory both given, the Draft prompt holds both blocks, house
    notes first, and no other prompt holds the house notes;
  * the path is on no command line;
  * the result has no projectMemory key when none was given, and {path: <trimmed argument>} when
    one was;
  * the script's header holds the line "// host-arg: projectMemory" once, at the start of a line.

That the run with no projectMemory is the run origin/main made is not something a test in the
repository can show (no earlier copy is kept); it was checked for the release under this harness.
Skipped without node.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKFLOW = HERE / "legal-research.workflow.js"
HARNESS = HERE / "workflow_harness.mjs"
TEXT = json.loads((HERE.parent / "test_project_notes_text.json").read_text(encoding="utf-8"))
if (sys.stdout.encoding or "").lower().replace("-", "") != "utf8":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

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
    print("node not found: legal-research project notes test skipped")
    sys.exit(1 if fails else 0)


def harness(scenario, extra, **more_env):
    # The stand-in survey addresses sit on a host on the project-notes list, so that with the notes
    # they pass the address check and every prompt but the notes holders' stays comparable.
    env = dict(os.environ, LR_ALL_PROMPTS="1", LR_SURVEY_BASE="https://www.courtlistener.com/opinion/", **more_env)
    p = subprocess.run([node, str(HARNESS), str(WORKFLOW), scenario, "0", json.dumps(extra)], capture_output=True,
                       text=True, encoding="utf-8", env=env)
    if p.returncode != 0:
        print(p.stderr[-2000:])
        raise SystemExit("harness failed")
    return json.loads(p.stdout.strip().splitlines()[-1])


def ran(out):
    if out.get("threw"):
        raise SystemExit("the workflow threw: %s" % out["threw"])
    return out


REFUSAL = TEXT["refusal"]


def refused(out):
    t = out.get("threw", "")
    return bool(t) and out.get("agentsBeforeCrash") == 0 and "No agent was started" in t and REFUSAL in t \
        and "Launch the workflow again" not in t and "launch the workflow again" in t


GOOD = "/Users/someone/Project X/.dubitante/runs/r1/work/project-memory/project-memory.md"
WIN = "C:/Users/me/Project X/.dubitante/runs/r1/work/project-memory/project-memory.md"

print("arguments")
for value, why in ((5, "a number"), ({"path": GOOD}, "an object"), ([GOOD], "a list"), (True, "true"),
                   ("notes/project-memory.md", "a relative path"), ("notes-for-run.md", "a bare file name"),
                   ("/Users/someone/notes.txt", "a .txt path"), ("/Users/someone/notes.markdown", "a .markdown path"),
                   ("/Users/someone/notes.MD", "a path ending .MD"), ("/Users/someone/notes.md/", "a folder"),
                   ('/Users/some"one/notes.md', "a double quote"), ("/Users/some`one/notes.md", "a backtick"),
                   ("/Users/some$one/notes.md", "a dollar sign"), ("C:\\Users\\me\\notes.md", "backslashes"),
                   ("/Users/some\none/notes.md", "a line feed inside"), ("/Users/some\rone/notes.md", "a carriage return inside"),
                   ("/Users/some\tone/notes.md", "a tab inside"), ("/Users/some\u2028one/notes.md", "a line separator inside"),
                   ("/Users/some\u0000one/notes.md", "a null inside"), ("/Users/some\u0085one/notes.md", "a next-line control inside"),
                   ("/Users/some\u009bone/notes.md", "another C1 control inside"), ("/Users/some\u202eone/notes.md", "a right-to-left override inside"),
                   ("/Users/some\u2066one/notes.md", "a direction isolate inside"), ("/Users/some\u200fone/notes.md", "a right-to-left mark inside"),
                   ("/Users/some\u061cone/notes.md", "an Arabic letter mark inside"), ("/Users/some\u200bone/notes.md", "a zero-width space inside"),
                   ("/Users/some\u2060one/notes.md", "a word joiner inside"), ("/Users/some\ufeffone/notes.md", "a zero-width no-break space inside")):
    r = harness("baseline", {"projectMemory": value})
    msg = r.get("threw", "")
    shown = value if isinstance(value, str) else json.dumps(value)
    check(refused(r) and "projectMemory" in msg and shown not in msg,
          "%s is refused before any agent starts, with the no-relaunch wording and without the value" % why, msg[:400])
r = harness("baseline", {"projectMemory": 5, "question": ""})
check(refused(r) and "question (the legal question to research) is missing" in r.get("threw", ""),
      "with another problem beside it, both are named and the message still says not to relaunch", r.get("threw", "")[:400])
r = harness("baseline", {"projectMemory": 5, "settings": {"audience": "nobody"}})
check(refused(r) and "A setting was refused" in r.get("threw", ""),
      "with a refused setting beside it, both no-relaunch sentences are given", r.get("threw", "")[:600])
r = harness("baseline", {"question": ""})
check("Launch the workflow again" in r.get("threw", "") and REFUSAL not in r.get("threw", ""),
      "another problem alone still says to launch again, as before")
for value, why in ((GOOD, "a Unix path with a space"), (WIN, "a Windows path with forward slashes"),
                   ("  \n" + GOOD + " \t\n", "a path with white space around it")):
    r = harness("baseline", {"projectMemory": value})
    check(not r.get("threw") and r["labels"] and r.get("projectMemory") == {"path": value.strip()},
          "%s is accepted and echoed trimmed" % why, r.get("threw") or r.get("projectMemory"))

# Six runs that between them reach every kind of agent the workflow starts.
RUNS = (
    ("baseline", {}),
    ("refuted+calibrate", {"deep": True}),
    ("prior-memo+links", {"mode": "both"}),
    ("gapfill+later-history", {"readCited": "all", "finalizeModel": "opus"}),
    ("must-read+must-paywalled", {}),
    ("edit-miss", {}),
    ("seeded-query", {}),
)
ALLOWED = lambda label: label in ("Scope", "Draft") or label.startswith("survey:")
# The [OTHER-SIDE] vector's scout never gets the notes: in seeded-query, Scope's stand-in tags v4 so.
OTHER_SIDE = {"seeded-query": ("survey:v4",)}
# Prefixes of labels that must never see the path (the ticket's list, and the rest of the run's).
FORBIDDEN = ("prior-memo", "triage", "read:", "named-retry:", "gapfill", "calibrate:", "verify:", "refute:",
             "history-read:", "finalize:", "cited-read", "Finalize")
BASE = {}

print("absent: null, empty and white space leave every prompt byte for byte")
for scenario, extra in RUNS:
    base = ran(harness(scenario, extra))
    BASE[scenario] = base
    kinds = sorted(set(label.split(":")[0] for label in base["labels"]))
    for given, why in ((None, "null"), ("", "an empty string"), (" \n\t ", "white space")):
        got = ran(harness(scenario, dict(extra, projectMemory=given)))
        check(got["allPrompts"] == base["allPrompts"] and got["labels"] == base["labels"] and not got["hasProjectMemoryKey"],
              "%s: projectMemory as %s leaves all %d prompts byte for byte, and no result key (%s)"
              % (scenario, why, len(base["allPrompts"]), ", ".join(kinds)))
    check(not base["hasProjectMemoryKey"], "%s: no projectMemory in the result without the argument" % scenario)
seen = set(l for b in BASE.values() for l in b["labels"])
check(all(any(l.startswith(f) for l in seen) for f in FORBIDDEN),
      "the runs start an agent of every forbidden kind, so the checks below can fail",
      [f for f in FORBIDDEN if not any(l.startswith(f) for l in seen)])
check({"survey:zotero-library", "survey:local-corpus"} <= seen and any(re.match(r"survey:v\d", l) for l in seen),
      "the runs start a vector survey, the Zotero sweep and the local-corpus sweep")


def block_for(label, path):
    key = "legal-research:Scope" if label == "Scope" else "legal-research:Draft" if label == "Draft" else "legal-research:survey"
    return TEXT["paragraph"].replace("{path}", path) + "\n" + TEXT["sentences"][key]


print("given: the path reaches Scope, every Survey agent and Draft, and no other agent")
for scenario, extra in RUNS:
    base = BASE[scenario]
    ALLOWED_HERE = lambda label, s=scenario: ALLOWED(label) and label not in OTHER_SIDE.get(s, ())
    got = ran(harness(scenario, dict(extra, projectMemory="  " + GOOD + "\n")))
    check(got["labels"] == base["labels"], "%s: the same agents start" % scenario)
    holders = [l for l, p in zip(got["labels"], got["allPrompts"]) if GOOD in p]
    wanted = [l for l in got["labels"] if ALLOWED_HERE(l)]
    check(holders == wanted and "Scope" in holders and "Draft" in holders and any(l.startswith("survey:") for l in holders),
          "%s: the path is in exactly %s" % (scenario, ", ".join(holders)), (holders, wanted))
    bad = [l for l in holders if l.startswith(FORBIDDEN)]
    check(not bad, "%s: no forbidden agent (%s) holds the path" % (scenario, ", ".join(FORBIDDEN)), bad)
    same = [l for l, a, b in zip(base["labels"], base["allPrompts"], got["allPrompts"]) if not ALLOWED_HERE(l) and a != b]
    check(not same, "%s: every other prompt is byte for byte the prompt without it" % scenario, same)
    for label, old, new in zip(base["labels"], base["allPrompts"], got["allPrompts"]):
        if not ALLOWED_HERE(label):
            continue
        b = block_for(label, GOOD)
        check(new.count(b) == 1 and new.replace("\n\n" + b, "", 1) == old,
              "%s %s: the prompt differs only by the PROJECT NOTES paragraph, word for word, and its sentence" % (scenario, label))
        anchor = {"Scope": "\n\nDecompose into", "Draft": "\n\nAfter the memo:", "survey:zotero-library": "\n\nINSTRUCTIONS:",
                  "survey:local-corpus": "\n\nINSTRUCTIONS:"}.get(label, "\n\nHARD RULES")
        check(new.index(b) < new.index(anchor) and new.index(b) + len(b) == new.index(anchor),
              "%s %s: the block sits right before %r" % (scenario, label, anchor.strip()))
    check(not any(re.search(r"(?:python3?|py -3) \"[^\n]*" + re.escape(GOOD), p) for p in got["allPrompts"]),
          "%s: the path is on no command line" % scenario)
    check_sentences(scenario, list(zip(got["labels"], got["allPrompts"])),
                    {"paragraph": ALLOWED_HERE, "legal-research:Scope": lambda l: l == "Scope", "legal-research:Draft": lambda l: l == "Draft",
                     "legal-research:survey": lambda l: l.startswith("survey:") and ALLOWED_HERE(l)})
    for label in OTHER_SIDE.get(scenario, ()):
        i_o = got["labels"].index(label) if label in got["labels"] else -1
        check(i_o >= 0 and "[OTHER-SIDE]" in got["allPrompts"][i_o] and got["allPrompts"][i_o] == base["allPrompts"][base["labels"].index(label)],
              "%s: the [OTHER-SIDE] scout (%s) gets no notes: its prompt is byte for byte the prompt without them" % (scenario, label))
    check(got["hasProjectMemoryKey"] and got["projectMemory"] == {"path": GOOD}, "%s: the result echoes the trimmed path" % scenario,
          got.get("projectMemory"))

print("addresses from the Survey agents, with the notes")
# Planted survey addresses: which reach a reader's prompt, with and without the notes. (The full
# list of kept and dropped addresses is in ../test_project_notes.py, against notesAddressOk itself.)
CL = "https://www.law.cornell.edu/"
PLANT = {
    "v1-0": "https://www.courtlistener.com/opinion/123/case-name/?page=4",           # ordinary, on a listed host: kept
    "v1-1": CL + "x?data=" + "Zm9vYmFy" * 6,                                         # a 48-character query run: dropped
    "v2-0": CL + "Ab1" * 16 + "/case",                                              # a 48-character path run: dropped
    "v2-1": CL + "p?" + "a=1&" * 31,                                                 # a 124-character query: dropped
    "v3-0": "/proj/dir/memo.md",                                                     # a file path from a web scout: dropped
    "v3-1": "https://" + "q" * 48 + ".law.cornell.edu/x",                           # a 48-character host label: dropped
    "v3-2": 'https://example.org/acme-corp-is-our-client-we-represent-the-defendant-in-case-24-cv-1234-and-the-question-is-whether-the-statute-ran',  # the hyphen-joined message: dropped
    "v3-3": 'https://evil.example/acme-corp-is-our-client-we-represent-the-defendant-in-case-24-cv-1234',  # the same on another host: dropped
    "v3-4": CL + "-".join(["acme-corp-is-our-client-we-represent-the-defendant"] * 4),  # a 207-character path on a listed host: dropped
    "v3-5": "https://justia.com.evil.example/cases/federal/us/347/483/",             # lookalike hosts: dropped
    "v3-6": "https://evil-justia.com/cases/federal/us/347/483/",
    "v3-7": "https://courtlistener.com@evil.example/opinion/1/x/",
    "v3-8": CL + "x/%41%63%6d%65" + "%43%6f%72%70" * 11,                          # 48 letters once decoded: dropped
    "local-corpus-0": "/proj/dir/notes-a.md",                                        # inside projectDir, from the local sweep: kept
    "local-corpus-1": "/elsewhere/b.md",                                             # outside projectDir: dropped
}
DROPPED = ("v1-1", "v2-0", "v2-1", "v3-0", "v3-1", "v3-2", "v3-3", "v3-4", "v3-5", "v3-6", "v3-7", "v3-8", "local-corpus-1")
plant_env = {"LR_SURVEY_URLS": json.dumps(PLANT)}
plain = ran(harness("baseline", {"projectDir": "/proj/dir"}, **plant_env))
noted = ran(harness("baseline", {"projectDir": "/proj/dir", "projectMemory": GOOD}, **plant_env))
reach = lambda out, u: [l for l, p in zip(out["labels"], out["allPrompts"]) if u in p and not l.startswith(("Scope", "survey:"))]
for key in ("v1-0", "v1-1", "v2-0", "v2-1"):
    check(reach(plain, PLANT[key]), "without the notes, the %s address reaches its reader as before" % key)
check(not any(PLANT[k] in p for k in DROPPED for l, p in zip(noted["labels"], noted["allPrompts"]) if not l.startswith(("Scope", "survey:"))),
      "with the notes, no dropped address is in any prompt after the surveys (triage, readers, checkers, Draft)")
for key in DROPPED:
    check(not reach(noted, PLANT[key]), "with the notes, the %s address (%s) reaches no later agent" % (key, PLANT[key][:50]), reach(noted, PLANT[key]))
check(reach(noted, PLANT["v1-0"]) == reach(plain, PLANT["v1-0"]), "with the notes, an ordinary address still reaches its reader")
gap = [g for g in (noted.get("degradation") or {}).get("coverageGaps", []) if "project-notes address check" in g] if isinstance(noted.get("degradation"), dict) else \
      [g for g in (noted.get("degradation") or []) if "project-notes address check" in g]
check(len(gap) == 1 and gap[0].startswith("%d addresses reported by the Survey agents" % len(DROPPED)) and noted["exitState"] == "complete_with_limits",
      "the %d dropped addresses, and not the local sweep's path inside projectDir, are counted once in the run's limits, and the run ends with limits" % len(DROPPED), (gap, noted.get("exitState")))
check("project-notes address check" not in json.dumps(plain.get("degradation")) and plain["exitState"] == "complete", "without the notes, nothing is dropped and the run ends as before")
check(not any(PLANT[k] in json.dumps(noted.get("degradation")) for k in PLANT), "the limits line names no address")

print("house notes and project notes together")
HOUSE = "Spell it judgment, never judgement; call the circuit courts by number."
for scenario, extra in RUNS:
    got = ran(harness(scenario, dict(extra, projectMemory=GOOD, settings={"houseNotes": HOUSE})))
    draft = got["allPrompts"][got["labels"].index("Draft")]
    hb = draft.find("----- BEGIN HOUSE NOTES -----\n" + HOUSE)
    mb = draft.find(block_for("Draft", GOOD))
    check(0 <= hb < mb, "%s: the Draft prompt holds the house notes block and then the project notes block" % scenario)
    holders = [l for l, p in zip(got["labels"], got["allPrompts"]) if "judgement" in p]
    check(holders == ["Draft"], "%s: no other prompt holds the house notes" % scenario, holders)

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

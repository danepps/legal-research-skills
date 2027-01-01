#!/usr/bin/env python3
"""Checks across the four workflows that take projectMemory (ticket M2-P, 1.6.59).

Each workflow's own test_workflow_project_notes.py checks which of its agents receive the project
notes path and that nothing else changes. This test checks what the four must share, reading the
sources only (no node needed):

  * the PROJECT NOTES paragraph is written the same way in all four scripts, and is word for word
    the paragraph in test_project_notes_text.json (the text the per-workflow tests compare against);
  * the paragraph names no fixed marker line: it says the file's first paragraph gives the code,
    and gives no BEGIN or END line with a code of its own;
  * the path check (memoryProblem) and the refusal sentence are the same in all four, and the
    refusal sentence is the one in the fixture;
  * each script's header holds the line "// host-arg: projectMemory" exactly once, at the start of
    a line, and the script echoes projectMemory in its result;
  * each SKILL.md holds the sentence about projectMemory from the fixture once (line wrapping aside).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEXT = json.loads((HERE / "test_project_notes_text.json").read_text(encoding="utf-8"))
SKILLS = {
    "legal-research": HERE / "legal-research" / "legal-research.workflow.js",
    "find-cite": HERE / "find-cite" / "find-cite.workflow.js",
    "cite-check": HERE / "cite-check" / "cite-check.workflow.js",
    "proofread": HERE / "proofread" / "proofread.workflow.js",
}
if (sys.stdout.encoding or "").lower().replace("-", "") != "utf8":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

fails = 0


def check(cond, msg, detail=""):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg + ("" if cond or not detail else "\n     " + repr(detail)[:1500]))
    if not cond:
        fails += 1


def between(src, start, end):
    i = src.index(start)
    return src[i:src.index(end, i) + len(end)]


rules, checks, refusals = {}, {}, {}
for name, path in SKILLS.items():
    print(name)
    src = path.read_text(encoding="utf-8")
    lines = src.splitlines()
    check(lines.count("// host-arg: projectMemory") == 1 and sum("host-arg" in l for l in lines) == 1,
          "the header holds '// host-arg: projectMemory' once, at the start of a line")
    check(lines.index("// host-arg: projectMemory") < next(i for i, l in enumerate(lines) if l.startswith("const ")),
          "the marker line sits in the header, before the first statement")
    rule = between(src, "const MEMORY_RULE = PROJECT_MEMORY ? `", "` : ''\n")
    rules[name] = rule
    body = rule[len("const MEMORY_RULE = PROJECT_MEMORY ? `"):-len("` : ''\n")]
    check(body.replace("${PROJECT_MEMORY}", "{path}") == TEXT["paragraph"],
          "the PROJECT NOTES paragraph is word for word the fixture's")
    checks[name] = between(src, "const memoryProblem = (v) => {", "\n}\n")
    m = re.search(r"The project notes path \(projectMemory\) was refused:[^`']*", src)
    refusals[name] = m.group(0) if m else ""
    check(refusals[name] == TEXT["refusal"], "the refusal sentence is the fixture's", refusals[name])
    check("const PROJECT_MEMORY = typeof A.projectMemory === 'string' ? A.projectMemory.trim() : ''" in src,
          "projectMemory is read as a trimmed string")
    check("...(PROJECT_MEMORY ? { projectMemory: { path: PROJECT_MEMORY } } : {})," in src,
          "the result echoes projectMemory: {path} only when it was given")
    skill_md = (path.parent / "SKILL.md").read_text(encoding="utf-8")
    flat = re.sub(r"\s+", " ", skill_md)
    check(flat.count(TEXT["skillMd"]) == 1, "SKILL.md holds the projectMemory sentence once")

print("the four agree")
check(len(set(rules.values())) == 1, "the PROJECT NOTES paragraph is the same in all four scripts")
check(len(set(checks.values())) == 1, "the path check is the same in all four scripts")
para = TEXT["paragraph"]
check("first paragraph" in para and "exactly that code" in para and "-----" not in para
      and not re.search(r"BEGIN PROJECT NOTES \S+ -", para),
      "the paragraph names no fixed marker line and takes the code from the file's first paragraph")
check(TEXT["sentences"].keys() == {"legal-research:Scope", "legal-research:survey", "legal-research:Draft", "find-cite",
                                   "cite-check:Report", "proofread:consistency:usage"},
      "the fixture holds a sentence for each agent that receives the notes, and no other")

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

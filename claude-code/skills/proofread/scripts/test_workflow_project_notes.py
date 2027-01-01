#!/usr/bin/env python3
"""Offline checks of the proofread workflow's project notes (ticket M2-P, 1.6.59), under stubbed
agents (no model, no network).

A host application may pass args.projectMemory, the path of a read-only copy of the user's own
notes about the project. The script never opens the file. This test asserts that:

  * a good path is accepted (a Unix path with a space, a Windows path with forward slashes, one
    with white space around it); a number, an object, a relative path, a path that does not end in
    .md and a path holding any refused character stop the run before any agent starts, with a
    message that says not to change, drop or reword the value, not to launch the workflow again,
    and to tell the user, and that never repeats the value; with another problem beside it the
    message still says not to relaunch; another problem alone still says to launch again;
  * null, an empty string and white space are the same as no argument: every prompt is byte for
    byte the prompt of the same run without it, in three runs that between them start every kind
    of agent the stubs answer (the usage, structure and typeface consistency agents, the proof
    chunks, the verify batches, the revised-find check and the report);
  * given, the path reaches the consistency:usage agent alone. Every other prompt is byte for byte
    the prompt without it, and the usage prompt differs only by one block at its end: the PROJECT
    NOTES paragraph word for word, then the proofread sentence (test_project_notes_text.json);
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
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKFLOW = HERE.parent / "proofread.workflow.js"
TEXT = json.loads((HERE.parent.parent / "test_project_notes_text.json").read_text(encoding="utf-8"))
if (sys.stdout.encoding or "").lower().replace("-", "") != "utf8":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

# Stubbed agents: every consistency lane and chunk reports one finding; the verifier confirms each
# one, or (PR_REVISE) revises the first one's find string, so the revised-find check runs.
NODE_SCRIPT = r"""
const fs = require('fs');
const src = fs.readFileSync(process.env.PR_WORKFLOW, 'utf8').replace(/^export const meta/m, 'const meta');
const AF = Object.getPrototypeOf(async function () {}).constructor;
const run = new AF('args', 'budget', 'agent', 'parallel', 'phase', 'log', src);
const prompts = [];
const finding = (label, n) => ({ location: '\u00b6' + n, find: 'the ' + label + ' slip number ' + n, problem: 'p', fix: 'f', severity: 'error', category: label.startsWith('consistency:typeface') ? 'typeface' : 'typo' });
async function agent(prompt, opts) {
  const L = opts.label || '';
  prompts.push({ label: L, prompt });
  if (L.startsWith('consistency')) return { findings: [finding(L, 1)], conventions: [] };
  if (L.startsWith('proof:chunk-')) return { findings: [finding(L, 2)] };
  if (L.startsWith('verify:batch-')) {
    const start = prompt.lastIndexOf('FINDINGS (verify batch');
    const batch = JSON.parse(prompt.slice(prompt.indexOf('[', start), prompt.lastIndexOf(']') + 1));
    return { verdicts: batch.map((f, i) => (process.env.PR_REVISE === '1' && i === 0 ? { id: f.id, verdict: 'revised', revised_find: f.find + ' again', note: 'n' } : { id: f.id, verdict: 'confirmed', note: 'n' })) };
  }
  if (L === 'revised-find-check') {
    const items = JSON.parse(prompt.slice(prompt.indexOf('[', prompt.lastIndexOf('ITEMS:')), prompt.lastIndexOf(']') + 1));
    return { results: items.map((it) => ({ id: it.id, present: true })) };
  }
  if (L === 'typeface-as-set') return { results: [] };
  if (L === 'report') return '# Proofread';
  throw new Error('unstubbed ' + L);
}
const budget = { total: null, spent: () => 0, remaining: () => Infinity };
const parallel = async (fns) => Promise.all(fns.map((f) => f().catch(() => null)));
let agents = 0;
const counting = async (p, o) => { agents++; return agent(p, o); };
run(JSON.parse(process.env.PR_ARGS), budget, counting, parallel, () => {}, () => {}).then(
  (out) => console.log(JSON.stringify({ ok: true, agents, prompts, projectMemory: out.projectMemory, hasKey: Object.prototype.hasOwnProperty.call(out, 'projectMemory') })),
  (e) => console.log(JSON.stringify({ ok: false, agents, message: String(e && e.message) })));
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
src_text = WORKFLOW.read_text(encoding="utf-8")
src_lines = src_text.splitlines()
check(src_lines.count("// host-arg: projectMemory") == 1 and sum("host-arg" in l for l in src_lines) == 1,
      "the script holds '// host-arg: projectMemory' once, at the start of a line, and no other host-arg line")
# The script itself shows that the path can reach no prompt but the usage agent's, whatever the
# run: PROJECT_MEMORY is read only to build MEMORY_RULE and the result's echo, MEMORY_RULE only to
# build MEMORY_USAGE, and MEMORY_USAGE is used once, in the usage agent's prompt.
uses = lambda name: len(re.findall(r"\b%s\b" % name, src_text))
check(uses("PROJECT_MEMORY") == 5 and uses("MEMORY_RULE") == 3 and uses("MEMORY_USAGE") == 3
      and src_text.count("${MEMORY_USAGE}") == 1
      and src_text.index("const consUsageP") < src_text.index("${MEMORY_USAGE}") < src_text.index("const consStructP"),
      "the script uses the path only in the usage agent's prompt and the result (PROJECT_MEMORY %d, MEMORY_RULE %d, MEMORY_USAGE %d uses)"
      % (uses("PROJECT_MEMORY"), uses("MEMORY_RULE"), uses("MEMORY_USAGE")))

node = shutil.which("node")
if not node:
    print("node not found: proofread project notes test skipped")
    sys.exit(1 if fails else 0)

BASE_ARGS = {"outDir": "/x/proof dir", "draftName": "d", "chunkFiles": ["/x/c0.json"], "lintFindings": [],
             "counts": {"paragraphs": 30, "footnotes": 4, "words": 1000}, "headings": [], "noteParas": {"1": 1},
             "formatting": {"available": False}, "sha256": "0" * 64, "snapshotTime": "2026-12-31T10:00:00"}


def run(extra=None, revise=False):
    env = dict(os.environ, PR_WORKFLOW=str(WORKFLOW), PR_ARGS=json.dumps(dict(BASE_ARGS, **(extra or {}))), PR_REVISE="1" if revise else "0")
    p = subprocess.run([node, "-e", NODE_SCRIPT], capture_output=True, text=True, encoding="utf-8", env=env)
    if p.returncode != 0:
        print(p.stderr[-2000:])
        raise SystemExit("node failed")
    return json.loads(p.stdout.strip().splitlines()[-1])


REFUSAL = TEXT["refusal"]
GOOD = "/Users/someone/Project X/.dubitante/runs/r1/work/project-memory/project-memory.md"
WIN = "C:/Users/me/Project X/.dubitante/runs/r1/work/project-memory/project-memory.md"
BLOCK = TEXT["paragraph"].replace("{path}", GOOD) + "\n" + TEXT["sentences"]["proofread:consistency:usage"]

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
    r = run({"projectMemory": value})
    m = r.get("message", "")
    shown = value if isinstance(value, str) else json.dumps(value)
    check(not r["ok"] and r["agents"] == 0 and m.startswith("proofread workflow: unusable arguments") and REFUSAL in m
          and "Launch the workflow again" not in m and "projectMemory" in m and shown not in m,
          "%s is refused before any agent starts, with the no-relaunch wording and without the value" % why, m[:400])
r = run({"projectMemory": 5, "chunkFiles": []})
check(not r["ok"] and r["agents"] == 0 and "chunkFiles must be" in r.get("message", "") and REFUSAL in r.get("message", "")
      and "Launch the workflow again" not in r.get("message", ""),
      "with another problem beside it, both are named and the message still says not to relaunch", r.get("message", "")[:400])
r = run({"chunkFiles": []})
check(not r["ok"] and "Launch the workflow again" in r.get("message", "") and REFUSAL not in r.get("message", ""),
      "another problem alone still says to launch again, as before")
for value, why in ((GOOD, "a Unix path with a space"), (WIN, "a Windows path with forward slashes"),
                   ("/Users/someone/\u2764\ufe0f Project/project-memory.md", "a heart emoji with its variation selector"),
                   ("/Users/someone/\U0001f468\u200d\U0001f469\u200d\U0001f467 Family/project-memory.md", "a family emoji joined by zero-width joiners"),
                   ("/Users/someone/1\ufe0f\u20e3 first/project-memory.md", "a keycap"),
                   ("/Users/someone/\u067e\u0631\u0648\u0698\u0647\u200c\u0647\u0627/project-memory.md", "Persian with a zero-width non-joiner"),
                   ("/Users/someone/\u0915\u094d\u200d\u0937/project-memory.md", "Devanagari with a zero-width joiner"),
                   ("  \n" + GOOD + " \t\n", "a path with white space around it")):
    r = run({"projectMemory": value})
    check(r["ok"] and r["hasKey"] and r["projectMemory"] == {"path": value.strip()}, "%s is accepted and echoed trimmed" % why,
          r.get("message") or r.get("projectMemory"))

RUNS = (
    ("markdown", {}, False),
    ("docx+deep+style+replacements", {"formatting": {"available": True}, "deep": True, "style": True, "replacements": True,
                                      "chunkFiles": ["/x/c0.json", "/x/c1.json"], "pythonCommand": "py -3", "skillsDir": "/plugin/skills"}, False),
    ("revised-find", {"fable": True}, True),
)
print("absent: null, empty and white space leave every prompt byte for byte")
BASE = {}
for name, extra, revise in RUNS:
    base = run(extra, revise)
    check(base["ok"], "%s: the run completes (%s)" % (name, ", ".join(p["label"] for p in base.get("prompts", []))), base.get("message"))
    BASE[name] = base
    for given, why in ((None, "null"), ("", "an empty string"), (" \n\t ", "white space")):
        got = run(dict(extra, projectMemory=given), revise)
        check(got["ok"] and got["prompts"] == base["prompts"] and not got["hasKey"],
              "%s: projectMemory as %s leaves all %d prompts byte for byte, and no result key" % (name, why, len(base["prompts"])))
    check(not base["hasKey"], "%s: no projectMemory in the result without the argument" % name)
seen = set(p["label"].split(":")[0] + (":" + p["label"].split(":")[1].split("-")[0] if ":" in p["label"] else "")
           for b in BASE.values() for p in b["prompts"])
want = {"consistency:usage", "consistency:structure", "consistency:typeface", "proof:chunk", "verify:batch", "revised-find-check", "report"}
check(want <= seen, "the runs start every kind of agent the stubs answer: %s" % ", ".join(sorted(want)), sorted(want - seen))

print("given: the path reaches the consistency:usage agent alone")
for name, extra, revise in RUNS:
    base = BASE[name]
    got = run(dict(extra, projectMemory=" " + GOOD + "\n"), revise)
    labels = [p["label"] for p in got["prompts"]]
    check(got["ok"] and labels == [p["label"] for p in base["prompts"]], "%s: the same agents start" % name)
    holders = [p["label"] for p in got["prompts"] if GOOD in p["prompt"]]
    check(holders == ["consistency:usage"], "%s: the path is in the usage agent's prompt and no other" % name, holders)
    for b, g in zip(base["prompts"], got["prompts"]):
        if b["label"] != "consistency:usage":
            check(b["prompt"] == g["prompt"], "%s %s: byte for byte the prompt without it" % (name, b["label"]))
            continue
        check(g["prompt"] == b["prompt"] + "\n\n" + BLOCK,
              "%s consistency:usage: the prompt gains only the PROJECT NOTES paragraph, word for word, and its sentence, at its end" % name)
    check(not any(re.search(r"(?:python3?|py -3) [^\n]*" + re.escape(GOOD), p["prompt"]) for p in got["prompts"]),
          "%s: the path is on no command line" % name)
    check_sentences(name, [(p["label"], p["prompt"]) for p in got["prompts"]],
                    {"paragraph": lambda l: l == "consistency:usage", "proofread:consistency:usage": lambda l: l == "consistency:usage"})
    check(got["projectMemory"] == {"path": GOOD}, "%s: the result echoes the trimmed path" % name, got.get("projectMemory"))

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

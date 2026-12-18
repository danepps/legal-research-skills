#!/usr/bin/env python3
"""Offline check that cite-check.workflow.js refuses unusable arguments before any agent runs
(2026-11-23).

The lead session retypes the workflow's arguments from the extraction scripts' output. The
script used to begin `let A = args || {}` and replace a string that did not parse with {}, so a
garbled call ran with no extract, no ledger and no case cites (the proofread workflow failed live
that way and was fixed in 1.6.10). Runs the workflow under stubbed agents (no model, no network)
and asserts that:

  * a string that is not valid JSON, missing arguments, a missing extractPath, a missing count,
    and a list or object argument of the wrong shape each stop the script with a message that
    begins "cite-check workflow:", names every problem, and says no agent was started;
  * an object, and a string that does parse, both run;
  * a switch passed as the string 'false' stays off (deep, support) or turns off (history);
  * scratchDir and dataPath accept a Windows path written with forward slashes (C:/...) and
    refuse one with backslashes, a drive-relative path and a drive alone (1.6.47).
Skipped without node.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKFLOW = HERE.parent / "cite-check.workflow.js"

NODE_SCRIPT = r"""
const fs = require('fs');
const src = fs.readFileSync(process.env.CC_WORKFLOW, 'utf8').replace(/^export const meta/m, 'const meta');
const AF = Object.getPrototypeOf(async function () {}).constructor;
const run = new AF('args', 'budget', 'agent', 'parallel', 'phase', 'log', src);
let agents = 0;
const labels = [];
const prompts = [];
async function agent(prompt, opts) {
  agents++;
  const L = opts.label || opts.phase || '';
  labels.push(L);
  prompts.push(prompt);
  if (L.startsWith('exist')) return { results: [] };
  if (L.startsWith('history')) return { cases: [] };
  if (opts.phase === 'Form') return { findings: [], conventions: [] };
  if (opts.phase === 'Report') return { report: '# Cite check' };
  throw new Error('unstubbed ' + L);
}
const budget = { total: 0, spent: () => 0, remaining: () => 1e9 };
const parallel = async (fns) => Promise.all(fns.map((f) => f().catch(() => null)));
const spec = JSON.parse(process.env.CC_ARGS);
const args = spec.kind === 'undefined' ? undefined : spec.value;
run(args, budget, agent, parallel, () => {}, () => {}).then(
  (out) => console.log(JSON.stringify({ ok: true, agents, labels, exitState: out.exitState, support: out.counts.support.on, historyRan: out.counts.history.ran, softCap: out.spend.softCap, prompts })),
  (err) => console.log(JSON.stringify({ ok: false, agents, message: String(err && err.message) })));
"""

# The smallest usable call: a draft with no quotes and no citations still needs every
# required key (SKILL.md step 4), each with its empty value.
GOOD = {"skillsDir": "/x/skills", "extractPath": "/x/extract.json", "draftName": "d",
        "footnoteCount": 0, "unitCount": 0, "caseCites": [], "ledger": [], "secondaryCites": [],
        "supraProblems": [], "formChecks": {}, "unitNotes": [], "unitIds": None,
        "deep": False, "history": True, "support": False, "zotero": False}

fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


node = shutil.which("node")
if not node:
    print("node not found: cite-check arguments test skipped")
    sys.exit(0)


def run(value=None, kind="value"):
    env = dict(os.environ, CC_WORKFLOW=str(WORKFLOW), CC_ARGS=json.dumps({"kind": kind, "value": value}))
    p = subprocess.run([node, "-e", NODE_SCRIPT], capture_output=True, text=True, encoding="utf-8", env=env)
    if p.returncode != 0:
        print(p.stderr[-2000:])
        raise SystemExit("node failed")
    return json.loads(p.stdout.strip().splitlines()[-1])


def refused(r, needle):
    m = r.get("message", "")
    return (not r["ok"]) and r["agents"] == 0 and m.startswith("cite-check workflow:") and needle in m and "No agent was started" in m


def without(*keys):
    return {k: v for k, v in GOOD.items() if k not in keys}


print("usable arguments run")
r = run(GOOD)
check(r["ok"] and r["agents"] >= 1 and r["exitState"] == "complete", "an object runs (%s)" % r)
r = run(json.dumps(GOOD))
check(r["ok"] and r["agents"] >= 1, "a string that parses is accepted and runs")
r = run(dict(GOOD, footnoteCount="6", unitCount="0"))
check(r["ok"], "counts given as digit strings are accepted")
r = run(without("skillsDir", "draftName", "supraProblems", "formChecks", "unitNotes", "unitIds", "deep", "history", "support", "zotero"))
check(r["ok"], "only extractPath, footnoteCount, unitCount, caseCites, ledger and secondaryCites are required")

print("a switch passed as the string 'false'")
r = run(dict(GOOD, deep="false", support="false", history="false"))
check(r["ok"] and r["support"] is False and r["softCap"] == 4_000_000, "deep:'false' and support:'false' stay off (%s)" % r)
r = run(dict(GOOD, caseCites=["1 U.S. 1"], history="false"))
check(r["ok"] and r["historyRan"] is False and not any(l.startswith("history") for l in r["labels"]), "history:'false' turns the history pass off")
r = run(dict(GOOD, support="true", supportUnits=[]))
check(r["ok"] and r["support"] is True and r["softCap"] == 7_000_000, "support:'true' turns it on")

print("a string that is not valid JSON stops the script")
good = json.dumps(GOOD, separators=(",", ":"))
broken = good.replace('"ledger":[]', '"ledger":[]"ledger":[]', 1)  # a repeated fragment, the shape seen live in proofread
assert broken != good
check(refused(run(broken), "not valid JSON"), "a repeated fragment is refused with no agent started")
check(refused(run("not json at all"), "not valid JSON"), "free text is refused")

print("missing or misshapen arguments stop the script")
check(refused(run(kind="undefined"), "args is missing"), "no arguments")
check(refused(run(None), "args is missing"), "null arguments")
r = run({})
check(refused(r, "extractPath") and all(k in r["message"] for k in ("footnoteCount", "unitCount", "caseCites", "ledger", "secondaryCites")),
      "an empty object: every required argument named")
check(refused(run([GOOD]), "not an object"), "a list in place of the object")
check(refused(run("[1, 2]"), "not an object"), "a string that parses to a list")
check(refused(run(without("extractPath")), "extractPath"), "no extractPath")
check(refused(run(dict(GOOD, extractPath="  ")), "extractPath"), "a blank extractPath")
check(refused(run(without("unitCount")), "unitCount"), "no unitCount (no quote would be checked)")
check(refused(run(dict(GOOD, unitCount=-1)), "unitCount"), "a negative unitCount")
check(refused(run(dict(GOOD, footnoteCount="six")), "footnoteCount"), "a footnoteCount that is not a number")
check(refused(run(without("caseCites")), "caseCites"), "no caseCites (no case would be checked)")
check(refused(run(dict(GOOD, caseCites="287 U.S. 435")), "caseCites"), "caseCites as one string")
check(refused(run(dict(GOOD, caseCites=["287 U.S. 435", 3])), "caseCites"), "a case cite that is not a string")
check(refused(run(without("ledger")), "ledger"), "no ledger (section J would be empty)")
check(refused(run(dict(GOOD, ledger={"instances": []})), "ledger"), "the ledger_args object in place of its instances list")
check(refused(run(dict(GOOD, ledger=["n.1"])), "ledger"), "a ledger entry that is not an object")
check(refused(run(without("secondaryCites")), "secondaryCites"), "no secondaryCites")
check(refused(run(dict(GOOD, support=True)), "supportUnits"), "support on with no supportUnits")
check(refused(run(dict(GOOD, support=True, supportUnits="[]")), "supportUnits"), "supportUnits as a string")
check(refused(run(dict(GOOD, supraProblems={})), "supraProblems"), "supraProblems as an object")
check(refused(run(dict(GOOD, supraRefs={})), "supraRefs"), "supraRefs as an object (seventh review)")
check(refused(run(dict(GOOD, supraRefs=["Arbor, supra note 2"])), "supraRefs"), "supraRefs holding a string (seventh review)")
check(refused(run(dict(GOOD, unitIds="1-5")), "unitIds"), "unitIds as a string")
check(refused(run(dict(GOOD, unitNotes=[[0, 1, 2]])), "unitNotes"), "a unitNotes entry that is not a pair")
check(refused(run(dict(GOOD, formChecks=[])), "formChecks must be an object"), "formChecks as a list")
check(refused(run(dict(GOOD, zoteroHits="{}")), "zoteroHits must be an object"), "zoteroHits as a string")
check(refused(run(dict(GOOD, costModel=[1])), "costModel must be an object"), "costModel as a list")
r = run({"extractPath": "/x/e.json", "caseCites": "x", "ledger": 3})
check(refused(r, "caseCites") and "ledger" in r["message"] and "unitCount" in r["message"] and "secondaryCites" in r["message"],
      "every problem is named at once")

print("footnotes (a partial pass, 1.6.38)")
# (1.6.48) The draft must have the notes: GOOD's footnoteCount is 0, so this check gives it six.
check(run(dict(GOOD, footnoteCount=6, footnotes=[2, "3"], unitIds=[]))["ok"], "footnote numbers with an empty unitIds list run")
check(refused(run(dict(GOOD, footnotes="2-5", unitIds=[])), "footnotes must be null or a non-empty list"), "footnotes as a range string")
check(refused(run(dict(GOOD, footnotes=[], unitIds=[])), "footnotes must be null or a non-empty list"), "an empty footnotes list")
check(refused(run(dict(GOOD, footnotes=[0], unitIds=[])), "footnotes must be null or a non-empty list"), "footnote 0")
check(refused(run(dict(GOOD, footnotes=[2])), "unitIds must be the list prepare_units.py --footnotes printed"), "footnotes with unitIds null")
for ids in ([1], []):
    r = run(dict(GOOD, unitIds=ids))
    check(refused(r, "unitIds was given without footnotes") and "prepare_units.py --footnotes printed" in r["message"]
          and "footnotes list as footnotes" in r["message"], "unitIds %s without footnotes is refused, naming the footnotes list to pass" % ids)
check(run(dict(GOOD, unitIds=None, footnotes=None))["ok"], "unitIds and footnotes both null is the whole draft")

print("footnotes the draft does not have (1.6.48, ticket SK1)")
r = run(dict(GOOD, footnoteCount=13, footnotes=[99], unitIds=[]))
check(refused(r, "footnotes names footnote 99, which the draft does not have (it has 13 footnotes)") and "never list them as checked" in r["message"]
      and "missing" in r["message"], "note 99 of a 13-note draft is refused before any agent starts, naming it")
r = run(dict(GOOD, footnoteCount="13", footnotes=[2, 99, 14], unitIds=[]))
check(refused(r, "footnotes names footnotes 14, 99, which the draft does not have"), "a mixed list is refused, naming only the notes the draft lacks")
check(run(dict(GOOD, footnoteCount=13, footnotes=[13], unitIds=[]))["ok"], "the last note is accepted")
check(run(dict(GOOD, footnoteCount=2, lastFootnote=3, footnotes=[1, 3], unitIds=[]))["ok"],
      "notes 1 and 3 of a Markdown draft whose note 2 was never defined (count 2, last 3) are accepted")
check(refused(run(dict(GOOD, footnoteCount=2, lastFootnote=3, footnotes=[3, 4], unitIds=[])), "footnotes names footnote 4, which"), "a note above lastFootnote is refused")
check(run(dict(GOOD, footnoteCount=13, lastFootnote=0, footnotes=[13], unitIds=[]))["ok"], "lastFootnote never lowers the limit below footnoteCount")
check(refused(run(dict(GOOD, footnoteCount=13, lastFootnote="x", footnotes=[2], unitIds=[])), "lastFootnote must be the whole number"), "a lastFootnote that is not a number")
r = run(dict(GOOD, footnoteCount=0, footnotes=[1], unitIds=[]))
check(refused(r, "footnotes names footnote 1, which the draft does not have (it has 0 footnotes)"), "a draft with no numbered notes has none to select")

print("scratchDir (the folder for the agents' temporary files)")
check(run(dict(GOOD, scratchDir="/runs/r 1/work/.tmp"))["ok"], "an absolute path, spaces included, is accepted")
for bad, why in (("runs/r1", "a relative path"), ("/", "the root alone"), ("/a/$HOME/b", "a dollar sign"), ('/a/"b', "a double quote"),
                 ("/a/`b`", "a backtick"), ("/a\\b", "a backslash"), ("/a\nb", "a line break"), (7, "a number")):
    check(refused(run(dict(GOOD, scratchDir=bad)), "scratchDir must be the absolute path of a folder"), "refused: " + why)
# Windows (1.6.47): a drive letter with forward slashes is accepted; a backslash, a drive-relative
# path and a drive alone are not. A UNC-style //server/share was accepted before and still is.
check(run(dict(GOOD, scratchDir="C:/Users/me/scratch"))["ok"], "a Windows path with forward slashes is accepted")
check(run(dict(GOOD, scratchDir="//server/share"))["ok"], "//server/share is accepted, as before 1.6.47")
for bad, why in (("C:\\Users\\me\\scratch", "a Windows path with backslashes"), ("C:scratch", "a drive-relative path"),
                 ("C:/", "a drive alone"), ("C:/a/$HOME/b", "a Windows path with a dollar sign")):
    r = run(dict(GOOD, scratchDir=bad))
    check(refused(r, "scratchDir must be the absolute path of a folder") and "forward slashes, as in C:/Users/me/scratch" in r["message"],
          "refused, saying how to write a Windows path: " + why)

print("dataPath (the path workflow_data.py printed); this harness has no workflow() hook")
r = run(dict(without("ledger", "secondaryCites"), dataPath="C:/Users/me/x.workflow.js", dataCounts={"ledger": 0}))
check(refused(r, "no workflow() hook") and "dataPath must be" not in r["message"],
      "a Windows path with forward slashes passes the path check (%s)" % r.get("message", "")[:120])
for bad, why in (("C:\\Users\\me\\x.workflow.js", "backslashes"), ("C:x.workflow.js", "a drive-relative path"), ("C:/", "a drive alone"),
                 ("C:/a/$HOME/x.workflow.js", "a dollar sign"), ("x.workflow.js", "a relative path")):
    r = run(dict(without("ledger", "secondaryCites"), dataPath=bad, dataCounts={"ledger": 0}))
    check(refused(r, "dataPath must be the absolute path workflow_data.py printed") and "C:/Users/me/x.workflow.js" in r["message"],
          "refused, saying how to write a Windows path: " + why)

print("pythonCommand: python3 by default; python or py -3 where setup reports it (WIN3)")
import re  # noqa: E402
PY_LINE = re.compile(r'(py -3|python3|python) "[^"\n]*\.py"')
WF_SRC = WORKFLOW.read_text(encoding="utf-8")
check('python3 "' not in WF_SRC and WF_SRC.count('${PY} "${') == 23, "every script line in the prompts starts with the one constant")
WITH_CASES = dict(GOOD, caseCites=["287 U.S. 435"])
base = run(WITH_CASES)["prompts"]
found = [m for pr in base for m in PY_LINE.findall(pr)]
check(len(found) >= 3 and set(found) == {"python3"}, "with no pythonCommand every script line starts python3, as before (%d lines)" % len(found))
check(run(dict(WITH_CASES, pythonCommand="python3"))["prompts"] == base, "pythonCommand python3 gives the same prompts, byte for byte")
for cmd in ("python", "py -3"):
    got = run(dict(WITH_CASES, pythonCommand=cmd))["prompts"]
    check([m for pr in got for m in PY_LINE.findall(pr)] == [cmd] * len(found)
          and [pr.replace('%s "' % cmd, 'python3 "') for pr in got] == base,
          "pythonCommand %s replaces python3 on every script line and changes nothing else" % cmd)
for bad, why in (("python3.12", "a versioned name"), ("py", "py without -3"), ("PYTHON", "another case"), (" python", "a leading space"),
                 ("python; rm x", "a second command"), ("/usr/bin/python3", "a path"), ("", "an empty string"), (3, "a number")):
    check(refused(run(dict(GOOD, pythonCommand=bad)), "pythonCommand must be one of python3, python, py -3"),
          "refused before any agent starts: " + why)

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

#!/usr/bin/env python3
"""Offline checks of the legal-research workflow's settings (ticket ST1), under the stubbed
harness (workflow_harness.mjs; no model, no network).

Settings are the user's standing choices from the fixed list in skills/skill_settings.json:
audience, length, excludedSources and houseNotes. This test asserts that:

  * with settings absent, null, an empty object, or every setting at its default, every prompt
    the workflow sends is byte for byte the prompt of a run without settings, in four runs that
    between them reach every kind of agent: lean caselaw; deep with the refutation panel and the
    calibration pass; both modes with an earlier memo (the prior-memo check, the Zotero and
    local-corpus sweeps); and gap fill, later history, the reads after drafting and the
    session-model call-in.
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
WORKFLOW = HERE / "legal-research.workflow.js"
HARNESS = HERE / "workflow_harness.mjs"
if (sys.stdout.encoding or "").lower().replace("-", "") != "utf8":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

fails = 0


def check(cond, msg, detail=""):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg + ("" if cond or not detail else "\n     " + repr(detail)[:1500]))
    if not cond:
        fails += 1


node = shutil.which("node")
if not node:
    print("node not found: legal-research settings test skipped")
    sys.exit(0)


def harness(scenario, extra):
    env = dict(os.environ, LR_ALL_PROMPTS="1")
    p = subprocess.run([node, str(HARNESS), str(WORKFLOW), scenario, "0", json.dumps(extra)], capture_output=True,
                       text=True, encoding="utf-8", env=env)
    if p.returncode != 0:
        print(p.stderr[-2000:])
        raise SystemExit("harness failed")
    out = json.loads(p.stdout.strip().splitlines()[-1])
    if out.get("threw"):
        raise SystemExit("the workflow threw: %s" % out["threw"])
    return out


# Four runs that between them reach every kind of agent the workflow starts.
RUNS = (
    ("baseline", {}),
    ("refuted+calibrate", {"deep": True}),
    ("prior-memo+links", {"mode": "both"}),
    ("gapfill+later-history", {"readCited": "all", "finalizeModel": "opus"}),
)
DEFAULTS = {"audience": "lawProfessor", "length": "standard", "excludedSources": [], "houseNotes": ""}
BASE = {}

print("no settings, or settings at their defaults: every prompt as before")
for scenario, extra in RUNS:
    base = harness(scenario, extra)
    BASE[scenario] = base
    kinds = sorted(set(label.split(":")[0] for label in base["labels"]))
    for given, why in (({}, "an empty object"), (None, "null"), (dict(DEFAULTS), "every setting at its default"),
                       ({"excludedSources": None, "houseNotes": "  \n "}, "null and blank house notes")):
        got = harness(scenario, dict(extra, settings=given))
        check(got["allPrompts"] == base["allPrompts"] and got["labels"] == base["labels"],
              "%s %s: settings as %s leave all %d prompts byte for byte (%s)" % (scenario, extra, why, len(base["allPrompts"]), ", ".join(kinds)))

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

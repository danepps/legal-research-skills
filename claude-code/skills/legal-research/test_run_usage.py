#!/usr/bin/env python3
"""Offline test for legal-research's run_usage.py on a hand-built transcript dir."""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_usage as ru  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


def response(mid, model, out, inp, cw, cr, blocks=1):
    """One assistant response, logged on one line per content block, each repeating the usage."""
    usage = {"output_tokens": out, "input_tokens": inp, "cache_creation_input_tokens": cw, "cache_read_input_tokens": cr}
    return "".join(json.dumps({"message": {"id": mid, "role": "assistant", "model": model, "usage": usage,
                                           "content": [{"type": "text", "text": str(b)}]}}) + "\n" for b in range(blocks))


with tempfile.TemporaryDirectory() as td:
    with open(os.path.join(td, "journal.jsonl"), "w", encoding="utf-8") as j:
        for aid, label, phase in (("a1", "read:Alpha v. Beta", "Read"), ("a2", "", "Draft"), ("a3", "survey:v1", "Survey"),
                                  ("a4", "finalize:revise", "Finalize"), ("a5", "", "Finalize")):
            j.write(json.dumps({"type": "started", "agentId": aid, "label": label, "phase": phase}) + "\n")
    with open(os.path.join(td, "agent-a1.jsonl"), "w", encoding="utf-8") as f:
        # two responses; the first is logged on three lines (thinking, text, tool use)
        f.write(response("m1", "claude-sonnet", 1000, 100, 50_000, 0, blocks=3)
                + json.dumps({"message": {"role": "user", "content": []}}) + "\n"
                + response("m2", "claude-sonnet", 2000, 0, 5_000, 50_000))
    with open(os.path.join(td, "agent-a2.jsonl"), "w", encoding="utf-8") as f:
        f.write(response("m3", "claude-fable", 30_000, 0, 120_000, 0, blocks=2))
    with open(os.path.join(td, "agent-a3.jsonl"), "w", encoding="utf-8") as f:
        f.write(response("m4", "claude-haiku", 500, 0, 40_000, 0))
    with open(os.path.join(td, "agent-a4.jsonl"), "w", encoding="utf-8") as f:
        f.write(response("m5", "claude-fable", 8_000, 0, 60_000, 0))
    with open(os.path.join(td, "agent-a5.jsonl"), "w", encoding="utf-8") as f:
        f.write(response("m6", "claude-opus", 7_000, 0, 70_000, 0))

    run = ru.read_run(td)
    a = {x["id"]: x for x in run["agents"]}
    check(a["a1"]["turns"] == 2 and a["a1"]["output"] == 3000 and a["a1"]["cacheWrite"] == 55_000,
          "a response logged on three lines counts once (%d turns, %d output)" % (a["a1"]["turns"], a["a1"]["output"]))
    check(a["a1"]["iet"] == ru.iet(3000, 100, 55_000, 50_000) == 100 + 55_000 + 5_000 + 15_000,
          "input-equivalent tokens: input + cache writes + reads/10 + output x 5 (%d)" % a["a1"]["iet"])
    kinds = {x["id"]: x["kind"] for x in run["agents"]}
    check(kinds == {"a1": "read", "a2": "draft", "a3": "survey", "a4": "callIn", "a5": "finalize"},
          "agent kinds from the workflow's labels, and from the phase for Scope, Draft and Finalize (%s)" % kinds)
    check(run["byModel"]["claude-fable"]["output"] == 38_000 and run["byModel"]["claude-fable"]["agents"] == 2,
          "per-model totals: the Draft and the call-in on Fable (%s)" % run["byModel"]["claude-fable"])
    check(run["total"]["agents"] == 5 and run["total"]["turns"] == 6, "totals: agents and turns (%s)" % run["total"])
    check(run["byPhase"]["Finalize"]["agents"] == 2, "by phase")
    line = ru.footer_line(run)
    check(line.startswith("measured ") and "5 agents, 6 turns" in line and "claude-fable 38,000 out" in line,
          "a footer line names the measured total and each model's output (%s)" % line)
    p = subprocess.run([sys.executable, os.path.join(HERE, "run_usage.py"), td, "--json"], capture_output=True, text=True, encoding="utf-8")
    check(p.returncode == 0 and json.loads(p.stdout)["footer"] == line, "--json carries the footer line")
    p = subprocess.run([sys.executable, os.path.join(HERE, "run_usage.py"), td], capture_output=True, text=True, encoding="utf-8")
    check(p.returncode == 0 and "footer: measured" in p.stdout and "model" in p.stdout, "the table prints")

print("\n%s" % ("all tests passed" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)

#!/usr/bin/env python3
"""Offline test of the data module (T14, 1.6.41): the lists a cite-check workflow needs reach it
in a script file that workflow_data.py writes, loaded with workflow({ scriptPath }), instead of
being retyped by the lead session into the Workflow call.

On the fixture draft of test_workflow_support.py (support on), asserts that:

  1. the module round-trips: workflow_data.py writes an ASCII file which, evaluated as
     workflow_harness.mjs evaluates a child script, returns lists equal to its inputs, even for a
     cite holding a curly quotation mark, U+2028, a backslash and `</script>`; the printed
     dataCounts are right; a second run with the same OUT exits non-zero and leaves the file as
     it was;
  2. the same run either way: the harness result for scenario `baseline` with the lists inline,
     and with dataPath and dataCounts instead, is identical, for the whole draft and for a
     partial pass of note 2;
  3. refusals, each before any agent: dataPath together with an inline ledger; a dataCounts whose
     ledger is one more than the module's; a module that returns a list; a module with a key
     `extra`; and a harness with no workflow() hook (HARNESS_NO_WORKFLOW=1). Each exits non-zero
     with a message that names the problem and says no agent was started. (The refusals come
     from the argument block at the top of the workflow, which runs before any agent() call; the
     harness prints nothing when the workflow throws, so 'before any agent' is read from the
     message and from where the block sits, not counted.)
  4. Windows (1.6.47): printed_path() turns a Windows path's backslashes into forward slashes
     and leaves a POSIX path as it is; a drive-letter dataPath written with forward slashes
     passes the workflow's path check (and then fails to load, as the file does not exist),
     and one written with backslashes is refused at the check.

Needs node (the workflow is JavaScript). Skips, with exit 0, when node is absent.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WORKFLOW = os.path.join(os.path.dirname(HERE), "cite-check.workflow.js")
HARNESS = os.path.join(HERE, "workflow_harness.mjs")
WRITER = os.path.join(HERE, "workflow_data.py")

DRAFT = """Courts have long held that "the power to tax involves the power to destroy" when applied to federal instrumentalities.[^1] The Court reaffirmed the principle two decades later.[^2] Scholars have disagreed[^3] about its scope, and some have gone further.[^4] Finally, a point with no page.[^5]

[^1]: McCulloch v. Maryland, 17 U.S. (4 Wheat.) 316, 431 (1819).
[^2]: See id. at 436; see also Marbury v. Madison, 5 U.S. (1 Cranch) 137, 177 (1803) (holding that it is emphatically the province of the judiciary to say what the law is).
[^3]: Jane Doe, The Taxing Power Reconsidered, 110 Harv. L. Rev. 815, 820 (1997); but see John Roe, Federalism and Finance 45 (2d ed. 2010).
[^4]: Cf. 42 U.S.C. § 1983; see generally Doe, supra note 3, at 822.
[^5]: Roe, supra note 3.
"""

# A child script is evaluated as workflow_harness.mjs evaluates it: `export const meta` made a
# plain const, the body run as an async function with no hooks, its return value printed.
EVAL_JS = r"""
const fs = require('fs');
const body = fs.readFileSync(process.argv[1], 'utf8').replace(/^export const meta/m, 'const meta');
new Function(`return (async () => { ${body} })()`)().then((v) => process.stdout.write(JSON.stringify(v)));
"""

fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


node = shutil.which("node")
if not node:
    print("node not found: data module test skipped")
    sys.exit(0)


def run_script(name, *argv):
    return subprocess.run([sys.executable, os.path.join(HERE, name), *argv], check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


def write_data(out, *argv):
    """Run workflow_data.py; returns (exit code, stdout, stderr)."""
    p = subprocess.run([sys.executable, WRITER, out, *argv], capture_output=True, text=True, encoding="utf-8")
    return p.returncode, p.stdout, p.stderr


sys.path.insert(0, HERE)
from workflow_data import printed_path  # noqa: E402


def write_module(path, body):
    with open(path, "x", encoding="utf-8") as f:
        f.write("export const meta = { name: 'cite-check-data', description: 'test' }\n" + body + "\n")


with tempfile.TemporaryDirectory() as td:
    md = os.path.join(td, "draft.md")
    ex = os.path.join(td, "extract.json")
    with open(md, "w", encoding="utf-8") as f:
        f.write(DRAFT)
    run_script("extract_cites.py", md, ex)
    units = json.loads(run_script("prepare_units.py", ex, os.path.join(td, "units.json")))
    ledger_path = os.path.join(td, "ledger_args.json")
    support_path = os.path.join(td, "support_args.json")
    with open(ledger_path, "w", encoding="utf-8") as f:
        f.write(run_script("citation_ledger.py", ex, "--compact"))
    with open(support_path, "w", encoding="utf-8") as f:
        f.write(run_script("prepare_support_units.py", ex, "--compact"))
    ledger = json.load(open(ledger_path, encoding="utf-8"))
    support = json.load(open(support_path, encoding="utf-8"))
    data = json.load(open(ex, encoding="utf-8"))
    base = {
        "skillsDir": os.path.dirname(os.path.dirname(HERE)), "extractPath": ex, "draftName": "d",
        "footnoteCount": data["footnote_count"], "unitCount": units["unit_count"], "unitNotes": units["unit_notes"],
        "caseCites": data["unique_case_cites"], "supraProblems": data["supra_problem_candidates"],
        "formChecks": data["form_checks"], "unitIds": None, "deep": False, "history": True, "zotero": False,
        "support": True, "supportScope": "pincited",
    }
    inline = dict(base, ledger=ledger["instances"], secondaryCites=ledger["secondary"], supportUnits=support["units"])

    counter = [0]

    def error_line(err):
        """The thrown message from node's stderr (node also echoes the throwing source line)."""
        return next((ln for ln in err.splitlines() if ln.startswith("Error: ")), "")

    def harness(args, scenario="baseline", env_extra=None):
        """Run the harness; returns (exit code, parsed result or None, stderr)."""
        counter[0] += 1
        path = os.path.join(td, "args-%d.json" % counter[0])
        json.dump(args, open(path, "w", encoding="utf-8"))
        env = dict(os.environ, **(env_extra or {}))
        p = subprocess.run([node, HARNESS, WORKFLOW, path, scenario], capture_output=True, text=True,
                           encoding="utf-8", env=env)
        out = None
        if p.returncode == 0 and p.stdout.strip():
            out = json.loads(p.stdout.strip().splitlines()[-1])
        return p.returncode, out, p.stderr

    print("1. the module round-trips")
    odd = "“quoted”   back\\slash </script> end"
    ledger_odd = dict(ledger, instances=ledger["instances"] + [dict(ledger["instances"][0], c=odd, n=99, i=1)])
    ledger_odd_path = os.path.join(td, "ledger_odd.json")
    with open(ledger_odd_path, "w", encoding="utf-8") as f:
        json.dump(ledger_odd, f, ensure_ascii=False)
    mod = os.path.join(td, "data.workflow.js")
    code, out, err = write_data(mod, "--ledger", ledger_odd_path, "--support", support_path)
    check(code == 0 and os.path.exists(mod), "workflow_data.py writes the module (exit %d%s)" % (code, "; " + err.strip()[-300:] if err.strip() else ""))
    printed = {}
    if code == 0:
        try:
            printed = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            printed = {}
    expected_counts = {"ledger": len(ledger_odd["instances"]), "secondaryCites": len(ledger["secondary"]), "supportUnits": len(support["units"])}
    check(printed.get("dataPath") == printed_path(os.path.abspath(mod)) and printed.get("dataCounts") == expected_counts,
          "it prints the module's absolute path and the three counts (%s)" % printed)
    if os.path.exists(mod):
        raw = open(mod, "rb").read()
        check(all(b < 128 for b in raw), "the module is ASCII (U+2028 and the curly quotation marks are escaped)")
        check(raw.startswith(b"export const meta = { name: 'cite-check-data', description: 'Lists for one cite-check run, written by workflow_data.py' }\nreturn {")
              and raw.endswith(b"}\n"), "the module is the meta line, then `return` and one JSON object, then a newline")
        ev = subprocess.run([node, "-e", EVAL_JS, mod], capture_output=True, text=True, encoding="utf-8")
        got = json.loads(ev.stdout) if ev.returncode == 0 and ev.stdout else None
        check(isinstance(got, dict) and sorted(got) == ["ledger", "secondaryCites", "supportUnits"],
              "evaluated as the harness evaluates a child script, it returns the three lists (%s)" % (sorted(got) if isinstance(got, dict) else ev.stderr[-300:]))
        check(isinstance(got, dict) and got.get("ledger") == ledger_odd["instances"] and got.get("secondaryCites") == ledger["secondary"]
              and got.get("supportUnits") == support["units"], "each list equals its input, the odd cite included")
        before = (raw, os.stat(mod).st_mtime_ns)
        code2, _, err2 = write_data(mod, "--ledger", ledger_path, "--support", support_path)
        check(code2 != 0 and (open(mod, "rb").read(), os.stat(mod).st_mtime_ns) == before,
              "a second run with the same OUT exits non-zero and leaves the file unchanged (exit %d: %s)" % (code2, err2.strip()[-200:]))
    else:
        for m in ("the module is ASCII", "the module's form", "it evaluates to the three lists", "each list equals its input", "a second run is refused"):
            check(False, m + ": no module was written")
    no_support = os.path.join(td, "data-nosupport.workflow.js")
    code, out, _ = write_data(no_support, "--ledger", ledger_path)
    p = json.loads(out.strip().splitlines()[-1]) if code == 0 and out.strip() else {}
    check(code == 0 and p.get("dataCounts") == {"ledger": len(ledger["instances"]), "secondaryCites": len(ledger["secondary"])}
          and "supportUnits" not in open(no_support, encoding="ascii").read(),
          "without --support the module and dataCounts hold no supportUnits (%s)" % p.get("dataCounts"))

    # The module the harness runs below: the fixture's own lists.
    fixture_mod = os.path.join(td, "fixture.workflow.js")
    code, out, _ = write_data(fixture_mod, "--ledger", ledger_path, "--support", support_path)
    fixture = json.loads(out.strip().splitlines()[-1]) if code == 0 and out.strip() else {"dataPath": fixture_mod, "dataCounts": {}}
    by_module = dict(base, dataPath=fixture["dataPath"], dataCounts=fixture["dataCounts"])

    print("2. the same run either way")
    c1, r1, e1 = harness(inline)
    c2, r2, e2 = harness(by_module)
    check(c1 == 0 and r1 is not None, "the inline run completes (exit %d)" % c1)
    check(c2 == 0 and r2 is not None, "the run with dataPath and dataCounts completes (exit %d%s)" % (c2, "; " + error_line(e2)[:300] if c2 else ""))
    check(r1 is not None and r1 == r2, "the two harness results are identical (whole draft, baseline)")
    sel = json.loads(run_script("prepare_units.py", ex, "--footnotes", "2"))
    part = {"footnotes": sel["footnotes"], "unitIds": sel["unit_ids"]}
    c1, r1, e1 = harness(dict(inline, **part))
    c2, r2, e2 = harness(dict(by_module, **part))
    check(c1 == 0 and r1 is not None and {k.split(":")[0] for k in r1["ledger"]} == {"2"},
          "the inline partial pass of note 2 completes and its ledger lists note 2 alone (exit %d)" % c1)
    check(c2 == 0 and r1 is not None and r1 == r2, "the partial pass is identical with dataPath and dataCounts (exit %d)" % c2)

    print("3. refusals, each before any agent")
    list_mod = os.path.join(td, "list.workflow.js")
    write_module(list_mod, "return [1, 2]")
    extra_mod = os.path.join(td, "extra.workflow.js")
    write_module(extra_mod, "return " + json.dumps({"ledger": ledger["instances"], "secondaryCites": ledger["secondary"],
                                                    "supportUnits": support["units"], "extra": []}))
    counts_plus = dict(fixture["dataCounts"], ledger=fixture["dataCounts"].get("ledger", 0) + 1)
    cases = [
        ("dataPath with an inline ledger", dict(by_module, ledger=ledger["instances"]), None, ["ledger", "not both"]),
        ("dataCounts ledger one more than the module", dict(by_module, dataCounts=counts_plus), None, ["ledger", "dataCounts"]),
        # each dataPath as workflow_data.py would print it (forward slashes on Windows)
        ("a module that returns a list", dict(base, dataPath=printed_path(list_mod), dataCounts={"ledger": 2}), None, ["returned a list"]),
        ("a module with a key extra", dict(base, dataPath=printed_path(extra_mod), dataCounts=fixture["dataCounts"]), None, ["key extra"]),
        ("no workflow() hook", by_module, {"HARNESS_NO_WORKFLOW": "1"}, ["no workflow() hook", "inline"]),
    ]
    for name, args, env, words in cases:
        code, _, err = harness(args, env_extra=env)
        msg = error_line(err)
        check(code != 0 and msg.startswith("Error: cite-check workflow:") and "No agent was started" in msg and all(w in msg for w in words),
              "%s: refused, naming %s (%s)" % (name, " / ".join(repr(w) for w in words), msg.strip()[:260] or "exit %d, no refusal" % code))

    print("4. Windows paths (1.6.47)")
    check(printed_path("C:\\Users\\me\\scratch\\data.workflow.js", "\\") == "C:/Users/me/scratch/data.workflow.js",
          "printed_path writes a Windows path with forward slashes")
    check(printed_path("/home/me/scratch/data.workflow.js", "/") == "/home/me/scratch/data.workflow.js"
          and printed_path("/home/me/odd\\name.workflow.js", "/") == "/home/me/odd\\name.workflow.js",
          "printed_path leaves a POSIX path exactly as it was, a backslash in a name included")
    # where the separator is '/' the printed path is the path itself; where it is a backslash
    # (Windows) it has none left and still names the module
    here_printed = printed_path(os.path.abspath(mod))
    check(os.path.exists(mod) and os.path.samefile(here_printed, mod)
          and (here_printed == os.path.abspath(mod) if os.sep == "/" else "\\" not in here_printed),
          "on this platform (separator %r) the printed path is %s and names the module (%s)"
          % (os.sep, "the path itself" if os.sep == "/" else "written with forward slashes", here_printed))
    code, _, err = harness(dict(base, dataPath="C:/Users/me/missing.workflow.js", dataCounts=fixture["dataCounts"]))
    msg = error_line(err)
    check(code != 0 and "could not load dataPath" in msg and "dataPath must be" not in msg,
          "a drive-letter dataPath with forward slashes passes the path check (%s)" % msg.strip()[:200])
    code, _, err = harness(dict(base, dataPath="C:\\Users\\me\\missing.workflow.js", dataCounts=fixture["dataCounts"]))
    msg = error_line(err)
    check(code != 0 and "dataPath must be the absolute path workflow_data.py printed" in msg and "C:/Users/me/x.workflow.js" in msg and "No agent was started" in msg,
          "a drive-letter dataPath with backslashes is refused at the check, with the form to use (%s)" % msg.strip()[:200])

print("\n%s" % ("all tests passed" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)

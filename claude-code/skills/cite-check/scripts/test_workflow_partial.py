#!/usr/bin/env python3
"""Offline test of a PARTIAL cite-check pass and of the re-run diff after one (1.6.38).

A review of 1.6.36 found three things: an empty unitIds list (the chosen notes hold no
quotation) became the whole draft; only the quotations were narrowed, so existence, case name
and year, supra, form, secondary-source, ledger and history checks ran on, and reported, every
note; and findings_diff.py called every earlier finding the new run did not report "resolved",
whether or not the new run had looked at it. Builds a six-note markdown draft, runs the
deterministic prep scripts, drives cite-check.workflow.js through workflow_quote_harness.mjs with
stubbed agents, and checks that:

  * selecting note 2 checks and reports only note 2's quotation, case cites and form finding,
    and the report prompt, counts and ledger describe note 2 alone;
  * selecting note 5, which holds no quotation, checks no quotation at all;
  * an Id. in a selected note (6) whose antecedent sits in an unselected note (5) is resolved to
    that antecedent, and the antecedent's own citation is not checked;
  * a full run, then a partial re-run of note 2: the full run's findings outside note 2 are
    "not rechecked", the quotation fixed in note 2 is "resolved", note 2's form finding stays open;
  * a draft edited so that the note renumbers (a note inserted in front): the fixed finding
    still resolves;
  * a current findings file without the coverage export (written before 1.6.38): nothing resolves;
  * the whole-draft call is unchanged, apart from the coverage export, whether `footnotes` is
    left out or null; a unitIds list without footnotes is refused before any agent starts.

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
HARNESS = os.path.join(HERE, "workflow_quote_harness.mjs")

QUOTES = [
    "the power to tax involves the power to destroy the thing taxed",
    "it is emphatically the province and duty of the judicial department to say what the law is",
    "the question is whether the words used are used in such circumstances as to create a danger",
    "separate educational facilities are inherently unequal under the settled rule",
    "the right of the people to be secure in their houses shall not be violated by officers",
]
# note -> (its citations, the quotation it carries or None, the source that quotation hangs on)
NOTES = [
    ("Alpha v. Beta, 100 U.S. 200, 205 (1950).", 0, "Alpha v. Beta, 100 U.S. 200, 205 (1950)"),
    ("Gamma v. Delta, 101 U.S. 300, 305 (1951); Alpha v. Beta, 100 U.S. 200, 206 (1950).", 1, "Gamma v. Delta, 101 U.S. 300, 305 (1951)"),
    ("Epsilon v. Zeta, 102 U.S. 400, 405 (1952); John Doe, A Title About Things, 10 Harv. L. Rev. 100, 110 (1990).", 2, "Epsilon v. Zeta, 102 U.S. 400, 405 (1952)"),
    ("Alpha v. Beta, 100 U.S. 200, 207 (1950).", 3, "Alpha v. Beta, 100 U.S. 200, 207 (1950)"),
    ("See Eta v. Theta, 103 U.S. 500 (1953).", None, None),
    ("Id. at 501.", 4, "Id. at 501"),   # its antecedent is note 5
]
INSERTED = ("Omega v. Psi, 99 U.S. 100, 101 (1949).", None, None)


def draft(notes):
    body = []
    for i, (_, q, _) in enumerate(notes, 1):
        body.append(('A court said that "%s" here.[^%d]' % (QUOTES[q], i)) if q is not None else "The point recurs.[^%d]" % i)
    return " ".join(body) + "\n\n" + "\n".join("[^%d]: %s" % (i, c) for i, (c, _, _) in enumerate(notes, 1)) + "\n"


fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


node = shutil.which("node")
if not node:
    print("node not found: partial-pass workflow test skipped")
    sys.exit(0)


def run_script(name, *argv):
    return subprocess.run([sys.executable, os.path.join(HERE, name), *argv], check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


def prep(td, tag, notes):
    """Extract, prepare units and ledger for one draft; the base args and the segment answers."""
    md = os.path.join(td, "%s.md" % tag)
    ex = os.path.join(td, "%s-extract.json" % tag)
    with open(md, "w", encoding="utf-8") as f:
        f.write(draft(notes))
    run_script("extract_cites.py", md, ex)
    units = json.loads(run_script("prepare_units.py", ex, os.path.join(td, "%s-units.json" % tag)))
    full = json.load(open(os.path.join(td, "%s-units.json" % tag), encoding="utf-8"))["units"]
    ledger = json.loads(run_script("citation_ledger.py", ex, "--compact"))
    data = json.load(open(ex, encoding="utf-8"))
    # the segment agent's answer for every unit: the real quotation and the source its note gives
    by_quote = {QUOTES[q]: src for (_, q, src) in notes if q is not None}
    resolutions = [{"id": u["id"], "footnote": u["footnote"], "quote": u["quote"], "source": by_quote[u["quote"]],
                    "kind": "unknown" if by_quote[u["quote"]].startswith("Id.") else "case", "pincite": ""} for u in full]
    args = {
        "skillsDir": os.path.dirname(os.path.dirname(HERE)), "extractPath": ex, "draftName": tag,
        "footnoteCount": data["footnote_count"], "unitCount": units["unit_count"], "unitNotes": units["unit_notes"],
        "caseCites": data["unique_case_cites"], "supraProblems": data["supra_problem_candidates"], "supraRefs": data["supra_refs"],
        "formChecks": data["form_checks"], "ledger": ledger["instances"], "secondaryCites": ledger["secondary"],
        "unitIds": None, "deep": False, "history": False, "zotero": False, "support": False,
        "testResolutions": resolutions,
    }
    return ex, args


def footnotes_args(ex, *notes):
    """What SKILL.md passes for a partial pass: prepare_units.py --footnotes, copied as printed."""
    sel = json.loads(run_script("prepare_units.py", ex, "--footnotes", *[str(n) for n in notes]))
    return {"footnotes": sel["footnotes"], "unitIds": sel["unit_ids"]}


with tempfile.TemporaryDirectory() as td:
    def run(args, scenario="baseline", **extra):
        path = os.path.join(td, "args-%d.json" % len(os.listdir(td)))
        json.dump(dict(args, **extra), open(path, "w", encoding="utf-8"))
        p = subprocess.run([node, HARNESS, WORKFLOW, path, scenario], capture_output=True, text=True, encoding="utf-8")
        if p.returncode != 0:
            print(p.stderr[-2000:])
            raise SystemExit("harness failed for scenario %s" % scenario)
        return json.loads(p.stdout.strip().splitlines()[-1])

    def diff(prev, cur):
        pp, cp = os.path.join(td, "prev.json"), os.path.join(td, "cur.json")
        json.dump(dict(prev, date="1", snapshotSha256="a" * 64), open(pp, "w", encoding="utf-8"))
        json.dump(dict(cur, date="2", snapshotSha256="b" * 64), open(cp, "w", encoding="utf-8"))
        out = subprocess.run([sys.executable, os.path.join(HERE, "findings_diff.py"), pp, cp, "--json"],
                             check=True, capture_output=True, text=True, encoding="utf-8").stdout
        md = subprocess.run([sys.executable, os.path.join(HERE, "findings_diff.py"), pp, cp],
                            check=True, capture_output=True, text=True, encoding="utf-8").stdout
        return json.loads(out), md

    def kinds(items):
        # (sixth review) a form item now carries its note in footnote as well as location; it is
        # shown by its location, as before
        return sorted((i["kind"], i.get("location") or i.get("footnote")) for i in items)

    ex, args = prep(td, "draft", NOTES)
    check(args["unitCount"] == 5 and len(args["caseCites"]) == 4 and len(args["formChecks"]["findings"]) == 2,
          "fixture: 5 quotations, 4 case cites, 2 form findings (n.2 and n.4)")

    print("whole draft (no footnotes argument)")
    whole = run(args)
    whole_null = run(args, footnotes=None)
    check(whole["agents"] == whole_null["agents"] and whole["counts"] == whole_null["counts"]
          and whole["findingsExport"] == whole_null["findingsExport"], "footnotes:null is the whole draft, exactly as leaving it out")
    check(whole["counts"]["quotesChecked"] == 5 and sorted(whole["existCites"]) == sorted(args["caseCites"])
          and whole["footnotesChecked"] is None and whole["reportTitle"] == '"6 footnotes swept"' and not whole["reportScope"],
          "every quotation and case cite checked; title and counts are the whole draft's (%s)" % whole["reportTitle"])
    cov = whole["findingsExport"]["coverage"]
    check(cov["partial"] is False and cov["footnotes"] is None and all(cov[k]["all"] is True for k in
          ("quote", "existence", "case-metadata", "secondary", "supra", "form", "metadata")),
          "a complete whole-draft run exports all:true for every kind (%s)" % {k: v.get("all") for k, v in cov.items() if isinstance(v, dict)})
    check(len(cov["quote"]["checked"]) == 5 and sorted(cov["existence"]["checked"]) == sorted(args["caseCites"]),
          "and lists what it checked: 5 quotations, 4 case cites")
    # (seventh review) supra coverage rests on the extractor's list of supra references: without it
    # the run cannot claim to have read every one, and lists none it judged right
    nosr = run({k: v for k, v in args.items() if k != "supraRefs"})["findingsExport"]["coverage"]["supra"]
    check(nosr.get("all") is False and "checked" not in nosr, "without supraRefs (an older SKILL.md): supra all:false and no checked list (%s)" % nosr)
    unread = run(dict(args, supraRefs=list(args["supraRefs"]) + [{"footnote": 2, "name": "", "notes": [], "status": "unread", "context": "Arbor, supra note 2a"}]))
    ucov = unread["findingsExport"]["coverage"]["supra"]
    check(ucov.get("all") is False and ucov.get("unread") == 1, "a supra reference the extractor could not read: supra all:false, unread 1 (%s)" % ucov)
    tied = run(dict(args, supraRefs=[{"footnote": 3, "name": "Amar", "notes": [2], "status": "ambiguous"}]))
    scov = tied["findingsExport"]["coverage"]["supra"]
    check(not scov["all"] and not scov["checked"] and '"Amar" matches multiple works' in tied["reportSupra"],
          "an ambiguous short form stays visible and cannot clear an earlier finding")
    uncertain = run(dict(args, supraRefs=[{"footnote": 3, "name": "Sunstein, Cost of Rights",
                                           "notes": [2], "status": "title-unconfirmed"}]))
    tcov = uncertain["findingsExport"]["coverage"]["supra"]
    check(not tcov["all"] and not tcov["checked"] and tcov["unread"] == 1
          and "Confirm the short title" in uncertain["reportSupra"],
          "a cited author with an unconfirmed title needs review and supplies no positive evidence")
    # (seventh review) the form linter covered the whole draft only if it listed every finding and
    # read every note and paragraph's typeface
    for name, fc in (("the short-form list was cut off", dict(args["formChecks"], short_form_truncated=True)),
                     ("a note's typeface was not read", dict(args["formChecks"], available=True, unaligned=1)),
                     ("a paragraph's typeface was not read", dict(args["formChecks"], available=True, unaligned_paras=1))):
        fcov = run(dict(args, formChecks=fc))["findingsExport"]["coverage"]["form"]
        check(fcov.get("all") is False, "%s: form all:false (%s)" % (name, fcov))
    fcov = run(dict(args, formChecks=dict(args["formChecks"], available=True, unaligned=0, unaligned_paras=0, short_form_truncated=False)))["findingsExport"]["coverage"]["form"]
    check(fcov.get("all") is True, "control: every note and paragraph read, nothing cut off: form all:true (%s)" % fcov)
    for ids in ([], [0]):
        path = os.path.join(td, "args-%d.json" % len(os.listdir(td)))
        json.dump(dict(args, unitIds=ids), open(path, "w", encoding="utf-8"))
        p = subprocess.run([node, HARNESS, WORKFLOW, path, "baseline"], capture_output=True, text=True, encoding="utf-8")
        check(p.returncode != 0 and "unitIds was given without footnotes" in p.stderr and "No agent was started" in p.stderr
              and "footnotes list as footnotes" in p.stderr,
              "unitIds:%s with no footnotes is refused before any agent starts, naming the footnotes list to pass" % ids)

    print("partial pass: note 2")
    r = run(args, **footnotes_args(ex, 2))
    check([a for a in r["agents"] if a.startswith("segment")] == ["segment:pick-0"] and r["counts"]["quotesChecked"] == 1,
          "one quotation, note 2's, is resolved and checked (%s)" % r["agents"])
    check(len([a for a in r["agents"] if a.startswith("verify")]) == 1 and [q[0] for q in r["quoteSources"]] == [2],
          "one source verified, for note 2 (%s)" % r["quoteSources"])
    check(sorted(r["existCites"]) == ["100 U.S. 200", "101 U.S. 300"], "existence covers note 2's two case cites only (%s)" % r["existCites"])
    check(not any(a.startswith("exist-secondary") for a in r["agents"]) and r["secondaryExistence"] == [],
          "the secondary source in note 3 is not checked")
    check([f["location"] for f in r["formFindings"]] == ["n.2"], "form: note 2's finding only (%s)" % [f["location"] for f in r["formFindings"]])
    check(set(r["ledger"]) == {"2"} and r["counts"]["ledgerInstances"] == 2, "ledger (section J): note 2's two instances only (%s)" % r["ledger"])
    check(r["footnotesChecked"] == [2] and r["reportTitle"] == '"partial pass — footnotes 2 of 6"',
          "counts name the selection; the title is the partial pass's (%s)" % r["reportTitle"])
    check("Every pass kept to those notes" in r["reportPartial"] and "footnotes 2 only" in r["reportScope"]
          and "selected footnotes 2 (of 6" in r["reportLedgerHeader"], "the report prompt says every pass ran on note 2 only")
    items = r["findingsExport"]["items"]
    check(kinds(items) == [("form", "n.2")], "findings export: note 2's form finding only (%s)" % kinds(items))
    pc = r["findingsExport"]["coverage"]
    check(pc["partial"] is True and pc["footnotes"] == [2] and pc["quote"]["all"] is False and len(pc["quote"]["checked"]) == 1
          and sorted(pc["existence"]["checked"]) == ["100 U.S. 200", "101 U.S. 300"] and pc["existence"]["all"] is False
          and pc["supra"]["all"] is False and pc["form"]["all"] is False and pc["secondary"]["checked"] == [],
          "coverage: what note 2 checked, and no kind claims the whole draft")
    rh = run(dict(args, history=True), **footnotes_args(ex, 2))
    check(sorted(c["cite"] for c in rh["findingsExport"]["history"]["cases"]) == ["100 U.S. 200", "101 U.S. 300"],
          "history and treatment: note 2's cases only")

    print("partial pass: note 5, which holds no quotation")
    r = run(args, **footnotes_args(ex, 5))
    check(not any(a.startswith(("segment", "verify", "re-verify")) for a in r["agents"]) and r["counts"]["quotesChecked"] == 0,
          "no quotation is resolved or checked (%s)" % r["agents"])
    check(r["existCites"] == ["103 U.S. 500"] and r["formFindings"] == [] and set(r["ledger"]) == {"5"},
          "note 5's case cite only; no form finding; ledger note 5")
    check(r["reportTitle"] == '"partial pass — footnotes 5 of 6"' and r["findingsExport"]["coverage"]["quote"]["checked"] == [],
          "titled for note 5; no quotation in the coverage")

    print("partial pass: an Id. whose antecedent is outside the selection")
    r = run(args, **footnotes_args(ex, 6))
    check(r["quoteSources"] == [[6, "See Eta v. Theta, 103 U.S. 500 (1953).", "verbatim"]],
          "the Id. in note 6 is resolved to note 5's Eta v. Theta and its quotation checked (%s)" % r["quoteSources"])
    check(r["existCites"] == [] and not any(a.startswith("exist") for a in r["agents"]),
          "the antecedent's citation (103 U.S. 500) is read, not checked")
    check(r["ledger"] == {"6": "xref"} and r["findingsExport"]["coverage"]["existence"]["checked"] == [],
          "the ledger lists note 6 alone, and the coverage claims no existence check")

    print("full run, then a partial re-run of note 2")
    full = run(args, "all-high")
    fi = full["findingsExport"]
    check(kinds(fi["items"]) == [("form", "n.2"), ("form", "n.4"), ("quote", 1), ("quote", 2), ("quote", 3), ("quote", 4), ("quote", 6)],
          "the full run reports five quotation findings and two form findings (%s)" % kinds(fi["items"]))
    part = run(args, **footnotes_args(ex, 2))
    d, md = diff(fi, part["findingsExport"])
    check(kinds(d["resolved"]) == [("quote", 2)], "the quotation fixed in note 2 is resolved (%s)" % kinds(d["resolved"]))
    check(kinds(d["still_open"]) == [("form", "n.2")], "note 2's form finding is still open")
    check(kinds(d["not_rechecked"]) == [("form", "n.4"), ("quote", 1), ("quote", 3), ("quote", 4), ("quote", 6)],
          "every finding outside note 2 is not rechecked, none resolved (%s)" % kinds(d["not_rechecked"]))
    check("partial pass (footnotes 2)" in md and "### Not rechecked" in md, "the rendered block says so")

    print("a current findings file without coverage (written before 1.6.38)")
    old = {k: v for k, v in part["findingsExport"].items() if k != "coverage"}
    d, md = diff(fi, old)
    check(d["resolved"] == [] and len(d["not_rechecked"]) == 6, "nothing is resolved (%d not rechecked)" % len(d["not_rechecked"]))
    check("written before 1.6.38" in md, "and the block says why")

    print("a note inserted in front renumbers the draft")
    ex2, args2 = prep(td, "edited", [INSERTED] + NOTES)
    part2 = run(args2, **footnotes_args(ex2, 3))
    check(part2["quoteSources"] == [[3, "Gamma v. Delta, 101 U.S. 300, 305 (1951)", "verbatim"]], "the old note 2 is now note 3")
    d, _ = diff(fi, part2["findingsExport"])
    # (second review of the merge) one finding seen at note 2 before and note 3 now does not show
    # that the draft was renumbered (the draft may repeat it at both): the fixed quotation is not
    # rechecked, never resolved at a guessed note
    # (sixth review: changed) nor is the form complaint at old note 2 the one at note 3: a partial
    # run never pairs across notes, and the form export's note (in `location`) is now read, so the
    # old one is not rechecked and the note-3 one is new (this test had expected the pair)
    check(("quote", 2) in kinds(d["not_rechecked"]) and ("form", "n.2") in kinds(d["not_rechecked"]) and not d["resolved"]
          and not d["still_open"] and kinds(d["new"]) == [("form", "n.3")],
          "one shared finding moves nothing: the fixed quotation and the form complaint at old note 2 are not rechecked (%s / %s)" % (kinds(d["not_rechecked"]), kinds(d["new"])))
    # two findings at old notes 2 and 4 now at 3 and 5, both moved by one: still no renumbering is
    # inferred (third review of the merge: a draft that repeats two complaints need not repeat them
    # in either report), so the fixed quotations at old notes 2 and 4, which this run did not read
    # under those numbers, are not rechecked
    part35 = run(args2, **footnotes_args(ex2, 3, 5))
    d, _ = diff(fi, part35["findingsExport"])
    # (sixth review: changed, as above) the form complaints at old notes 2 and 4 are not rechecked,
    # and the ones at 3 and 5 are new
    check(not d["resolved"] and {("quote", 2), ("quote", 4), ("form", "n.2"), ("form", "n.4")} <= set(kinds(d["not_rechecked"]))
          and not d["still_open"] and kinds(d["new"]) == [("form", "n.3"), ("form", "n.5")],
          "two findings moved alike infer no renumbering: the fixed quotations and form complaints at old notes 2 and 4 are not rechecked (%s / %s)" % (kinds(d["not_rechecked"]), kinds(d["new"])))
    d, _ = diff(fi, run(args2)["findingsExport"])
    check(kinds(d["resolved"]) == [("quote", 1), ("quote", 2), ("quote", 3), ("quote", 4), ("quote", 6)] and not d["not_rechecked"],
          "a complete whole-draft re-run of the edited draft resolves every fixed quotation, as before")

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

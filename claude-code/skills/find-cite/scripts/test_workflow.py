#!/usr/bin/env python3
"""Offline checks of find-cite.workflow.js under stubbed agents (no model, no network).

Drives scripts/workflow_harness.mjs and asserts that:

  * unusable arguments stop the script with an error that begins "find-cite workflow:", names
    every problem and says no agent was started, and no agent starts;
  * authorityType "auto" is settled by the rule for clear propositions (no classifier agent) and
    by the stubbed classifier otherwise; a classifier that dies twice falls back to both, as a limit;
  * a candidate that fails verification is dropped, counted, and absent from the entry, and a
    top-up round verifies the next candidates when fewer than two survive;
  * a proposed quotation ships only on a valid receipt (hash of the exact text, verbatim or
    normalized status, contained in the matched passage); otherwise the paraphrase is used;
  * a pincite ships only when it was seen in an opened source, and a receipt's page fixes a wrong pin;
  * a student note is flagged and ranked last;
  * a dead agent is retried once, and a second death is recorded as a limit;
  * the agent cap (12 starts) holds, and what it cut is a limit; a budget cut is a limit;
  * the entry holds exactly the cites in `cites`, in order, and no other reporter citation;
  * exitState is complete_with_limits exactly when degradation is non-empty, in every run;
  * the Zotero instruction follows zoteroServer; models follow the legal-research constants,
    except that the scholarship sweep runs on Sonnet;
  * a lane whose sweep finds fewer than two usable candidates gets one wider second sweep, whose
    repeats are merged and whose failure is a limit; a "nothing found" note is never a candidate;
  * every cite has a Source line (T22 Part A): code picks the link (text read, record, DOI, search
    address) and checks it, refuses what is not a usable web address and says why, escapes it,
    adds a Record line when both addresses are held, keeps the citation line plain, takes
    addresses out of agents' own words, and counts linked and unlinked cites;
  * Codex review 4: the search address is compared with the citation as the checking agent wrote
    it, an address in that citation is offered as the link, emphasis is only at a word's edge,
    the exclusions read decoded escapes, a prose parenthesis keeps its words, a sentence giving
    the source's own citation stays, a journal spelled out or abbreviated still matches, and every
    address form is read for at most 2,048 characters after its marker;
  * Codex review 6: the source's own part ends where anything but a pin, a parallel cite, its own
    address or its own closing parenthetical begins, and an address past it gives no link; every
    subsection identifier keeps its case; an unread edition matches only the same words; an
    apostrophe between letters stays with the word after a double hyphen; an address ends before
    '[^'; a small word both journal names state must agree; and the ordinary results table holds.
  * PLUGIN-1 (2026-12-12): every run's result carries recordsVersion 1 and records, one authority
    per cite in the same order, agreeing with it on citation text, pincite, address and
    verification level; the records are plain text (no escape, emphasis mark or link the workflow
    added, no address replaced) and pass a mirror of the app's validator; an italic case name is
    its own part; a source with no address says why; a proposition and a quotation keep every
    character; and entry, proposition and cites are byte-identical to what 45071c6 (plugin 1.6.46)
    returned for every plan that version's suite ran (workflow_baseline_45071c6.json).
Skipped without node.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKFLOW = HERE.parent / "find-cite.workflow.js"
HARNESS = HERE / "workflow_harness.mjs"
sys.dont_write_bytecode = True  # leave no __pycache__ beside these scripts or the hooks
sys.path.insert(0, str(HERE))
from quote_receipt import quote_hash  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


node = shutil.which("node")
if not node:
    print("node not found: find-cite workflow test skipped")
    sys.exit(0)

SKILLS = "/plugin/skills"


def _canon(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def _short_hash(text):
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def plan_key(plan):
    """A plan's key in the PLUGIN-1 baseline: its canonical JSON, hashed."""
    return _short_hash(json.dumps(plan, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def plan_strings(x):
    """Every string in a plan (keys too): what the stubbed agents and the arguments supplied."""
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [s for k, v in x.items() for s in [k] + plan_strings(v)]
    if isinstance(x, list):
        return [s for v in x for s in plan_strings(v)]
    return []


def result_hash(out):
    """proposition, entry and cites exactly as returned (key order and every character), hashed."""
    return _short_hash(_canon([out["proposition"], out["entry"], out["cites"]]))
CITE_RX = re.compile(r"\b\d{1,4} (?:U\.S\.|S\. Ct\.|F\.(?: ?\dd)?|[A-Z][A-Za-z.]{1,20} L\. ?(?:Rev|J)\.) \d{1,5}\b")
all_runs = []


def run(plan):
    # The plan goes in a temporary file: Linux refuses a single argument over 128 KB
    # ('Argument list too long'), and some plans here are larger.
    import os
    import tempfile
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(plan, f)
    f.close()
    try:
        p = subprocess.run([node, str(HARNESS), str(WORKFLOW), "@" + f.name], capture_output=True, text=True)
    finally:
        os.unlink(f.name)
    if p.returncode != 0:
        print(p.stderr[-2000:])
        raise SystemExit("harness failed")
    r = json.loads(p.stdout.strip().splitlines()[-1])
    if r.get("ok"):
        # the plan's key, taken now: a test may change a plan after running it (PLUGIN-1 baseline)
        r["_plan_key"] = plan_key(plan)
        r["_plan_text"] = "\n".join(plan_strings(plan))   # every string the stubs supplied
        all_runs.append(r)
        if r["unstubbed"]:
            print("  unstubbed agent calls: %s" % r["unstubbed"])
    return r


def args(**kw):
    a = {"skillsDir": SKILLS, "proposition": "A defendant who denies the acts may still get an entrapment instruction.",
         "asOfDate": "2026-11-23"}
    a.update(kw)
    return a


def cand(citation, kind="case", **kw):
    c = {"kind": kind, "citation": citation, "url": "https://example.org/" + re.sub(r"\W+", "-", citation)[:40],
         "why": "on point", "fit": "direct", "role": "supporting", "supportingLanguage": "snippet text"}
    c.update(kw)
    return c


def receipt(quote, status="verbatim", excerpt=None, page=None, page_end=None, pincite_ok=None, h=None):
    q = quote.strip(" \t\r\n")
    return {"id": "x", "status": status, "quote_hash": h or quote_hash(q),
            "match_excerpt": q if excerpt is None else excerpt, "text_from": "file", "source": "https://example.org",
            "source_sha256": "0" * 64, "page": page, "page_end": page_end, "pincite_ok": pincite_ok}


def vcase(name, rep, year, pin="62", supports="squarely", opened=True, seen=True, quote="", rc=None, exists=True, **kw):
    v = {"exists": exists, "kind": "case", "caseName": name, "reporterCite": rep, "courtYear": year,
         "opened": opened, "url": "https://static.case.law/x", "pincite": pin, "pinciteSeen": seen,
         "opinionPart": "majority", "supports": supports, "paraphrase": "holding that the rule applies",
         "fit": "canonical cite", "basis": "opened at the pincite on CAP", "treatmentChecked": True,
         "treatment": "No negative treatment in the CourtListener citing probe.", "signal": "See"}
    if quote:
        v["quote"] = quote
    if rc is not None:
        v["quoteReceipt"] = rc
    v.update(kw)
    return v


def varticle(authors, title, vol, journal, first, year, pin="12", kind="article", supports="squarely", opened=True, seen=True, **kw):
    v = {"exists": True, "kind": kind, "authors": authors, "title": title, "volume": vol, "journal": journal,
         "firstPage": first, "year": year, "opened": opened, "url": "https://repo.example.edu/x", "pincite": pin,
         "pinciteSeen": seen, "opinionPart": "n/a", "supports": supports,
         "paraphrase": "arguing that the rule is incoherent", "fit": "leading article", "basis": "opened the repository PDF",
         "treatmentChecked": False, "studentNote": kind == "note", "venueTier": 1 if kind == "article" else 3, "signal": "See also"}
    v.update(kw)
    return v


A = ("Alpha v. Beta", "485 U.S. 58", "1988")
B = ("Gamma v. Delta", "500 U.S. 1", "1991")
C = ("Epsilon v. Zeta", "510 U.S. 7", "1994")
D = ("Eta v. Theta", "520 U.S. 9", "1997")
E = ("Iota v. Kappa", "530 U.S. 11", "2000")
cc = lambda t: "%s, %s (%s)" % t  # noqa: E731


def refused(r, *needles):
    m = r.get("message", "")
    return (not r["ok"]) and r["agents"] == 0 and m.startswith("find-cite workflow:") \
        and "No agent was started" in m and all(n in m for n in needles)


def entry_matches_cites(out):
    entry, cites = out["entry"], out["cites"]
    pos, ok = -1, True
    for c in cites:
        at = entry.find(c["citation"])
        if at <= pos:
            ok = False
        pos = at
    covered = " ".join(c["citation"] for c in cites)
    stray = [m for m in CITE_RX.findall(entry) if m not in covered]
    return ok and not stray, stray


# ---------------------------------------------------------------------------------------
print("arguments are checked before any agent starts")
check(refused(run({"args": "{not json"}), "not valid JSON"), "a string that is not JSON")
check(refused(run({"argsUndefined": True}), "args is missing"), "no arguments")
check(refused(run({"args": [1]}), "not an object"), "a list")
check(refused(run({"args": {}}), "skillsDir", "proposition"), "an empty object names both required arguments")
check(refused(run({"args": args(proposition="   ")}), "proposition is missing or empty"), "a blank proposition")
check(refused(run({"args": args(authorityType="cases-only")}), "authorityType must be one of"), "an unknown authority type")
check(refused(run({"args": args(zoteroServer="my server")}), "zoteroServer"), "a malformed Zotero server name")
check(refused(run({"args": args(constraints=["x"])}), "constraints must be a string"), "constraints as a list")
check(refused(run({"args": args(authority_type="cases")}), "unknown argument authority_type"), "a misspelled argument")
check(refused(run({"args": args(skillsDir='/a"b')}), "skillsDir contains"), "a skillsDir that would break a shell command")
r = run({"args": {"proposition": "", "authorityType": 3, "jurisdiction": 5}})
check(refused(r, "skillsDir", "proposition", "authorityType", "jurisdiction"), "every problem is named at once")
r = run({"args": json.dumps(args(authorityType="cases")), "search": {"cases": []}})
check(r["ok"] and r["out"]["authorityType"] == "cases", "a JSON string that parses is accepted")

# ---------------------------------------------------------------------------------------
print("baseline: cases only, all verified, one quotation confirmed")
QA = "even if the defendant denies one or more elements of the crime, he is entitled to an instruction"
plan = {"args": args(authorityType="cases"),
        "search": {"cases": [cand(cc(B)), cand(cc(A), role="canonical"), cand(cc(C), fit="close")]},
        "verify": {cc(A): vcase(*A, quote=QA, rc=receipt(QA, excerpt="even if the defendant denies one or more elements\nof the crime, he is entitled to an instruction")),
                   cc(B): vcase(*B, pin="5"), cc(C): vcase(*C, pin="9", supports="partially", shortfall="it concerns a different defense")}}
r = run(plan)
out = r["out"]
check(out["exitState"] == "complete" and out["degradation"] == [], "a clean run ends complete (%s)" % out["degradation"])
check("scope" not in r["labels"] and r["calls"].get("search:cases") == 1 and "search:scholarship" not in r["calls"], "no classifier; one sweep")
check(out["counts"]["agentStarts"] == 4 and out["counts"]["agentCap"] == 12, "1 sweep + 3 verifiers (%s)" % out["counts"]["agentStarts"])
check(r["opts"]["search:cases"]["model"] == "haiku" and all(r["opts"][k]["model"] == "sonnet" for k in r["opts"] if k.startswith("verify:")),
      "search on haiku, verification on sonnet")
check([c["citation"] for c in out["cites"]] == ["*Alpha v. Beta*, 485 U.S. 58, 62 (1988)", "*Gamma v. Delta*, 500 U.S. 1, 5 (1991)",
                                                "*Epsilon v. Zeta*, 510 U.S. 7, 9 (1994)"], "canonical first; partial support last (%s)" % [c["citation"] for c in out["cites"]])
check(out["cites"][0]["support"] == {"type": "quotation", "text": QA} and "(“%s”)" % QA in out["entry"], "the confirmed quotation ships in quotation marks")
check(out["cites"][1]["support"]["type"] == "paraphrase" and "(holding that the rule applies)." in out["entry"], "the others carry their paraphrase")
check(any("closest is *Epsilon v. Zeta* (no. 3)" in g for g in out["gaps"]) is False, "a lane with a square hit reports no gap")
ok, stray = entry_matches_cites(out)
check(ok, "the entry holds exactly the cites, in order (stray: %s)" % stray)
check("Treatment: No negative treatment" in out["entry"] and "Signal (tentative): *See*" in out["entry"], "treatment and tentative signal lines")
check(out["entry"].count('"') == 0 and out["entry"].count("“") == 1, "the only double quotation marks in the entry are the checked quotation's")
check("verify_quotes.py" in r["verifyPrompt"] and "quote_receipt.py" in r["verifyPrompt"] and "check_cite.py" in r["verifyPrompt"]
      and "cl_case_tools.py\" find" in r["verifyPrompt"] and "cl_case_tools.py\" citing" in r["verifyPrompt"]
      and r["verifyPrompt"].count(SKILLS + "/legal-research/") >= 4, "verifiers use the shared helper scripts through skillsDir")

# ---------------------------------------------------------------------------------------
print("auto: the rule settles clear propositions; the classifier settles the rest")
r = run({"args": args(proposition="Scholars have argued that the doctrine rests on a fiction."), "search": {"scholarship": []}})
check(r["out"]["authorityType"] == "scholarship" and "scope" not in r["labels"] and r["out"]["authorityTypeBasis"].startswith("rule:"), "literature claim -> scholarship by rule")
r = run({"args": args(proposition="The Supreme Court has held that entrapment is a jury question."), "search": {"cases": []}})
check(r["out"]["authorityType"] == "cases" and "scope" not in r["labels"], "doctrine -> cases by rule")
r = run({"args": args(proposition="The Court has grown skeptical of the doctrine."), "search": {"cases": [], "scholarship": []}})
check(r["out"]["authorityType"] == "both" and "scope" not in r["labels"], "characterization -> both by rule")
r = run({"args": args(), "scope": {"authorityType": "scholarship", "reason": "a framing claim about the \"field\""}, "search": {"scholarship": []}})
check(r["out"]["authorityType"] == "scholarship" and r["calls"].get("scope") == 1 and r["opts"]["scope"]["model"] == "haiku"
      and r["out"]["authorityTypeBasis"].startswith("classifier:") and '"' not in r["out"]["authorityTypeBasis"], "otherwise the stubbed classifier decides")
r = run({"args": args(), "scope": "die", "search": {"cases": [], "scholarship": []}})
check(r["out"]["authorityType"] == "both" and r["calls"].get("scope") == 2 and r["out"]["exitState"] == "complete_with_limits"
      and any("classifier failed twice" in d for d in r["out"]["degradation"]), "a classifier that dies twice: both, as a limit")
r = run({"args": args(authorityType="Scholarship"), "search": {"scholarship": []}})
check(r["out"]["authorityType"] == "scholarship" and r["out"]["authorityTypeBasis"] == "requested", "a requested type is used as given")

# ---------------------------------------------------------------------------------------
print("failed verification is dropped and counted; a top-up round follows")
F_ = ("Lambda v. Mu", "540 U.S. 13", "2003")
plan = {"args": args(authorityType="cases"),
        "search": {"cases": [cand(cc(A)), cand(cc(B)), cand(cc(C)), cand(cc(D)), cand(cc(E)), cand(cc(F_))]},
        "verify": {cc(A): vcase(*A), cc(B): vcase(*B, exists=False), cc(C): vcase(*C, supports="no"),
                   cc(D): vcase(*D, supports="no"), cc(E): vcase(*E, pin="12"), cc(F_): vcase(*F_, pin="14")}}
r = run(plan)
out = r["out"]
check(out["counts"]["dropped"] == 3 and len(out["dropped"]) == 3, "three dropped (%s)" % out["counts"])
check(all(x not in out["entry"] for x in ("500 U.S. 1", "510 U.S. 7", "520 U.S. 9", "Gamma", "Epsilon", "Eta v.")), "dropped cites are absent from the entry")
check(r["calls"].get("verify:c5") == 1 and r["calls"].get("verify:c6") == 1 and out["counts"]["delivered"] == 3, "the top-up verified the next two")
check(out["exitState"] == "complete", "drops alone are not a limit")
ok, stray = entry_matches_cites(out)
check(ok, "entry matches cites after a top-up")

# ---------------------------------------------------------------------------------------
print("a quotation without a valid receipt becomes a paraphrase")
Q = "the government may not originate a criminal design and implant it in an innocent mind"
plan = {"args": args(authorityType="cases"),
        "search": {"cases": [cand(cc(A)), cand(cc(B)), cand(cc(C)), cand(cc(D))]},
        "verify": {cc(A): vcase(*A, quote=Q, rc=receipt(Q, h="deadbeef")),
                   cc(B): vcase(*B, quote=Q, rc=receipt(Q, status="not_found", excerpt="")),
                   cc(C): vcase(*C, quote=Q, rc=receipt(Q, excerpt="an entirely different passage of the opinion")),
                   cc(D): vcase(*D, quote=Q)}}
r = run(plan)
out = r["out"]
check(all(c["support"]["type"] == "paraphrase" for c in out["cites"]) and Q not in out["entry"], "none of the four ships as a quotation")
why = [c["quotationCheck"] for c in out["cites"]]
check(any("different text" in w for w in why) and any("not_found" in w for w in why) and any("not inside" in w for w in why)
      and any("no receipt" in w for w in why), "each reason is recorded (%s)" % why)
check(out["entry"].count("could not be confirmed against the source text") == 4 and "“" not in out["entry"], "the entry says so, with no quotation marks")
QL = "x" * 260
r = run({"args": args(authorityType="cases"), "search": {"cases": [cand(cc(A))]}, "verify": {cc(A): vcase(*A, quote=QL, rc=receipt(QL))}})
check(r["out"]["cites"][0]["support"]["type"] == "paraphrase", "an over-long quotation is not shipped")
QU = "the § 1983 remedy isn’t limited to state actors in that narrow sense"
r = run({"args": args(authorityType="cases"), "search": {"cases": [cand(cc(A))]}, "verify": {cc(A): vcase(*A, quote=QU, rc=receipt(QU))}})
check(r["out"]["cites"][0]["support"]["type"] == "quotation", "the JS and Python hashes agree on non-ASCII text")

# ---------------------------------------------------------------------------------------
print("pincites ship only when seen")
plan = {"args": args(authorityType="cases"), "search": {"cases": [cand(cc(A)), cand(cc(B)), cand(cc(C))]},
        "verify": {cc(A): vcase(*A, opened=False), cc(B): vcase(*B, seen=False), cc(C): vcase(*C, pin="9", quote=Q, rc=receipt(Q, page=12, pincite_ok=False))}}
out = run(plan)["out"]
by = {c["citation"].split("*")[1]: c for c in out["cites"]}
check(by["Alpha v. Beta"]["citation"] == "*Alpha v. Beta*, 485 U.S. 58 (1988)" and by["Alpha v. Beta"]["verification"]["level"] == "partial", "an unopened source: partial, no pincite")
check(by["Gamma v. Delta"]["pincite"] == "" and by["Gamma v. Delta"]["verification"]["level"] == "partial", "a pin not seen is not given")
check(by["Epsilon v. Zeta"]["citation"] == "*Epsilon v. Zeta*, 510 U.S. 7, 12 (1994)", "the receipt's page replaces a wrong pin")
check(out["cites"][0]["citation"].startswith("*Epsilon"), "the fully verified cite ranks first")

# ---------------------------------------------------------------------------------------
print("student notes are flagged and ranked last")
NOTE = "Note, Entrapment Again, 101 Yale L.J. 5 (1990)"
S1 = "Jane Roe, Article One, 100 Harv. L. Rev. 1 (1987)"
plan = {"args": args(authorityType="both"),
        "search": {"cases": [cand(cc(A)), cand(cc(B))],
                   "scholarship": [cand(NOTE, kind="note", studentNote=True, venueTier=3), cand(S1, kind="article", venueTier=1)]},
        "verify": {cc(A): vcase(*A), cc(B): vcase(*B, pin="5"),
                   NOTE: varticle("", "Entrapment Again", "101", "Yale L.J.", "5", "1990", kind="note"),
                   S1: varticle("Jane Roe", "Article One", "100", "Harv. L. Rev.", "1", "1987", opened=False)}}
r = run(plan)
out = r["out"]
check(len(out["cites"]) == 4 and out["cites"][-1]["studentNote"] and not any(c["studentNote"] for c in out["cites"][:-1]), "the note is last, though verified in full")
check(out["cites"][-1]["citation"] == "Note, *Entrapment Again*, 101 Yale L.J. 5, 12 (1990)", "Bluebook note form (%s)" % out["cites"][-1]["citation"])
check("Student note: last resort" in out["entry"].split("4. ")[1] and any("student note" in g.lower() for g in out["gaps"]), "flagged in the entry and the gaps")
check(out["cites"][2]["citation"] == "Jane Roe, *Article One*, 100 Harv. L. Rev. 1 (1987)", "a partial article carries no pincite")
ok, stray = entry_matches_cites(out)
check(ok, "entry matches cites for a mixed result (stray: %s)" % stray)

# ---------------------------------------------------------------------------------------
print("dead agents: retried once, then a limit")
plan = {"args": args(authorityType="cases"), "search": {"cases": [cand(cc(A)), cand(cc(B)), cand(cc(C))]},
        "verify": {cc(A): vcase(*A), cc(B): "die", cc(C): dict(vcase(*C, pin="9"), dieOnce=True)}}
r = run(plan)
out = r["out"]
check(r["calls"]["verify:c2"] == 2 and r["calls"]["verify:c3"] == 2, "each dead verifier was retried once")
check(out["counts"]["notChecked"] == 1 and out["counts"]["delivered"] == 2 and "Gamma" not in out["entry"], "the twice-dead one is not delivered")
check(out["exitState"] == "complete_with_limits" and any("failed twice" in d for d in out["degradation"]) and "**Limits of this run:**" in out["entry"],
      "it is a limit, shown in the entry")
r = run({"args": args(authorityType="both"), "search": {"cases": "die", "scholarship": []}})
check(r["calls"]["search:cases"] == 2 and any("cases search did not run" in d for d in r["out"]["degradation"]), "a dead search lane is retried once, then a limit")
check(any("No case could be verified" in g for g in r["out"]["gaps"]), "and the gap is stated")

# ---------------------------------------------------------------------------------------
print("the agent cap and the budget")
many = [cand("Case%d v. Other, %d U.S. %d (1990)" % (i, 400 + i, i)) for i in range(6)]
arts = [cand("Author%d, Title %d, %d Harv. L. Rev. %d (1990)" % (i, i, 90 + i, i), kind="article") for i in range(3)]
plan = {"args": args(authorityType="both"), "search": {"cases": many, "scholarship": arts},
        "verify": {c["citation"]: "die" for c in many + arts}}
r = run(plan)
out = r["out"]
check(len(r["labels"]) == 12 and out["counts"]["agentStarts"] == 12, "no more than 12 agent starts (%d)" % len(r["labels"]))
check(any("agent cap" in d for d in out["degradation"]) and out["exitState"] == "complete_with_limits", "the cap's cut is a limit")
check(out["cites"] == [] and "No authority could be verified" in out["entry"], "nothing unverified ships")
plan = {"args": args(authorityType="cases"), "search": {"cases": [cand(cc(A)), cand(cc(B)), cand(cc(C))]},
        "verify": {cc(A): vcase(*A), cc(B): vcase(*B), cc(C): vcase(*C)}, "budgetTotal": 2000 + 40000}
r = run(plan)
check(r["calls"].get("verify:c3") is None and any("token budget stopped 1" in d for d in r["out"]["degradation"]), "a budget cut is a limit")

# ---------------------------------------------------------------------------------------
print("free text cannot smuggle in another authority or a double quotation mark")
plan = {"args": args(authorityType="cases"), "search": {"cases": [cand(cc(A)), cand(cc(B))]},
        "verify": {cc(A): vcase(*A, fit='Canonical cite. Followed in Omega v. Psi, 999 U.S. 1 (2020).', paraphrase='holding that "entrapment" is a defense'),
                   cc(B): vcase(*B)}}
out = run(plan)["out"]
check("999 U.S. 1" not in out["entry"] and "Canonical cite." in out["entry"], "a sentence citing another authority is removed")
check('"' not in out["entry"] and "‘entrapment’" not in out["entry"] and "'entrapment'" in out["entry"], "double quotation marks in a paraphrase become single")

# ---------------------------------------------------------------------------------------
print("Zotero follows zoteroServer")
r = run({"args": args(authorityType="scholarship", zoteroServer="zotero-fccl"), "search": {"scholarship": []}})
check("mcp__zotero-fccl__zotero_search_items" in r["searchPrompts"]["search:scholarship"], "named server: searched first")
r = run({"args": args(authorityType="scholarship"), "search": {"scholarship": []}})
check("Do not search Zotero" in r["searchPrompts"]["search:scholarship"] and "mcp__" not in r["searchPrompts"]["search:scholarship"], "no server: told not to search Zotero")

# ---------------------------------------------------------------------------------------
print("a thin sweep gets one wider second sweep; a 'nothing found' note is not a candidate")
ART1 = "Author One, Budgets and Courts, 100 Harv. L. Rev. 1 (1990)"
ART2 = "Author Two, The Court's Purse, 50 J. Legal Stud. 7 (1995)"
ART3 = "Author Three, Judicial Appropriations, 80 Yale L.J. 9 (2001)"
NOTE = "No law review or SSRN article found directly on the proposition"
va = lambda who, vol, j, first, yr: varticle(who, "T", vol, j, first, yr)  # noqa: E731
plan = {"args": args(authorityType="scholarship"),
        "search": {"scholarship": [cand(NOTE, kind="other"), cand(ART1, kind="article")]},
        "widen": {"scholarship": [cand(ART1, kind="article"), cand(ART2, kind="article"), cand(ART3, kind="article")]},
        "verify": {ART1: va("Author One", "100", "Harv. L. Rev.", "1", "1990"),
                   ART2: va("Author Two", "50", "J. Legal Stud.", "7", "1995"),
                   ART3: va("Author Three", "80", "Yale L.J.", "9", "2001")}}
r = run(plan)
out = r["out"]
check(r["opts"]["search:scholarship"]["model"] == "sonnet", "the scholarship sweep runs on sonnet")
check(r["calls"].get("widen:scholarship") == 1 and r["opts"]["widen:scholarship"]["model"] == "sonnet"
      and r["opts"]["widen:scholarship"]["effort"] == "medium" and r["opts"]["widen:scholarship"]["phase"] == "Search",
      "one usable candidate: one wider sweep, on sonnet at medium effort")
wp = r["searchPrompts"]["widen:scholarship"]
check("SECOND SEARCH" in wp and ART1 in wp and NOTE not in wp, "the second sweep is told what the first found, without the note")
check(not any(NOTE in p for p in [r["verifyPrompt"]]) and all(NOTE not in d["citation"] for d in out["dropped"]),
      "the 'nothing found' note is never verified or dropped")
check(out["counts"]["candidatesFound"] == 3 and out["counts"]["duplicatesMerged"] == 0, "found = 3 distinct articles; the repeat of the first find is not counted (%s)" % out["counts"]["candidatesFound"])
check(sum(1 for k in r["calls"] if k.startswith("verify:")) == 3 and len(out["cites"]) == 3, "all three are verified and delivered")
check(out["exitState"] == "complete" and any("searching again more widely" in m for m in r["logs"]), "a successful second sweep is not a limit, but is logged")

r = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(ART1, kind="article"), cand(ART2, kind="article")]},
         "verify": {ART1: va("Author One", "100", "Harv. L. Rev.", "1", "1990"), ART2: va("Author Two", "50", "J. Legal Stud.", "7", "1995")}})
check("widen:scholarship" not in r["calls"], "two usable candidates: no second sweep")

r = run({"args": args(authorityType="cases"), "search": {"cases": [cand(cc(A))]}, "widen": {"cases": [cand(cc(B))]},
         "verify": {cc(A): vcase(*A), cc(B): vcase(*B)}})
check(r["opts"]["search:cases"]["model"] == "haiku" and r["opts"]["widen:cases"]["model"] == "haiku"
      and len(r["out"]["cites"]) == 2, "the case lane widens too, on haiku")
check("lower-court decisions" in r["searchPrompts"]["widen:cases"] and "political science" not in r["searchPrompts"]["widen:cases"],
      "the case lane's second sweep gets case-law angles")

r = run({"args": args(authorityType="scholarship"), "search": {"scholarship": []}, "widen": {"scholarship": "die"}})
check(r["calls"].get("widen:scholarship") == 2 and r["out"]["exitState"] == "complete_with_limits"
      and any("wider second search did not run" in d for d in r["out"]["degradation"]), "a second sweep that dies twice is a limit")

r = run({"args": args(authorityType="both"), "search": {"cases": "die", "scholarship": []}})
check("widen:cases" not in r["calls"] and r["calls"].get("widen:scholarship") == 1, "a dead lane is not widened; an empty one is")

thin = [cand("Case%d v. Other, %d U.S. %d (1990)" % (i, 400 + i, i)) for i in range(6)]
tarts = [cand("Author%d, Title %d, %d Harv. L. Rev. %d (1990)" % (i, i, 90 + i, i), kind="article") for i in range(6)]
r = run({"args": args(authorityType="both"), "search": {"cases": [], "scholarship": []},
         "widen": {"cases": thin, "scholarship": tarts}, "verify": {c["citation"]: "die" for c in thin + tarts}})
check(len(r["labels"]) <= 12 and r["calls"].get("widen:cases") == 1 and r["calls"].get("widen:scholarship") == 1,
      "both lanes widened and every verifier dying still fits the cap (%d starts)" % len(r["labels"]))

# What a CommonMark or GFM reader would make a link (an unescaped '<' before a letter included).
LINKABLE = re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://|://|(?<![\w/:])//[a-z0-9-]+\.[a-z0-9]|\bwww\.|[a-z0-9._%+-]@[a-z0-9-]+\.[a-z]|"
                      r"\]\(|\]\[|(?<!\\)<[a-z/!?]|\b(?:mailto|xmpp|javascript):")
GONE = "(address removed)"


def linkable_outside_links(out):
    return [ln for ln in out["entry"].split("\n") if not ln.startswith(("   - Source: ", "   - Record: ")) and LINKABLE.search(ln)]


# ---------------------------------------------------------------------------------------
print("links: code chooses the address, checks it, and says what it is (T22 Part A)")
TXT = "https://static.case.law/us/485/html/0058-01.html"
REC = "https://www.courtlistener.com/opinion/111/alpha-v-beta/"
SRC = "   - Source: "
NOT_WEB = SRC + "no link. The address returned for this source was not a web address."
NONE_RET = SRC + "no link. The checking agent returned no web address for this source."
SEARCH_PAGE = SRC + "no link. The address returned for this source was a page of search results, not the source."


def lines_of(out, prefix):
    return [ln for ln in out["entry"].split("\n") if ln.startswith(prefix)]


def one_case(v, url="https://example.org/alpha"):
    c = cand(cc(A), url=url)
    return run({"args": args(authorityType="cases"), "search": {"cases": [c]}, "verify": {c["citation"]: v}})["out"]


ART = "Avery Cole & Robin Hart, Synthetic Title of the Article, 12 Example L. Rev. 100 (1990)"


def one_article(cand_url="", **kw):
    c = cand(ART, kind="article", url=cand_url)
    v = varticle("Avery Cole & Robin Hart", "Synthetic Title of the Article", "12", "Example L. Rev.", "100", "1990", **kw)
    return run({"args": args(authorityType="scholarship"), "search": {"scholarship": [c]}, "verify": {ART: v}})["out"]


# 1. text read, with a different record page kept as a second link
out = one_case(vcase(*A, url="", textUrl=TXT, recordUrl=REC))
ln = out["entry"].split("\n")
i = ln.index(SRC + "[static.case.law](%s) (the text this run read)" % TXT) if SRC + "[static.case.law](%s) (the text this run read)" % TXT in ln else -1
check(i > 0 and ln[i + 1] == "   - Record: [courtlistener.com](%s)" % REC, "text read: Source line with the host as its text, then the Record line")
lk = out["cites"][0]["link"]
check(lk["kind"] == "text" and out["cites"][0]["url"] == TXT and lk["url"] == TXT and lk["host"] == "static.case.law" and lk["recordUrl"] == REC,
      "cites[0].link is {kind text, url, host, recordUrl} and url is the text address (%s)" % lk)
check(ln[i - 1].startswith("1. *Alpha v. Beta*, 485 U.S. 58, 62 (1988)") and "http" not in ln[i - 1] and "](" not in ln[i - 1],
      "the citation line above it is plain")
out = one_case(vcase(*A, url="", textUrl=TXT, recordUrl=TXT.replace("static.case.law", "STATIC.case.law") + "/"))
check(not lines_of(out, "   - Record:") and out["cites"][0]["link"]["recordUrl"] == "", "a record address that is the text address (host case, final slash) is not repeated")

# 2. record only, DOI only, search address only; and the order of preference
out = one_case(vcase(*A, opened=False, url="", recordUrl=REC))
check(lines_of(out, SRC) == [SRC + "[courtlistener.com](%s) (the record that confirmed the citation; this run did not open the text)" % REC]
      and out["cites"][0]["link"]["kind"] == "record", "not opened, record only: kind record and its words")
out = one_case(vcase(*A, url="", recordUrl=REC), url="")
check(lines_of(out, SRC) == [SRC + "[courtlistener.com](%s) (the record that confirmed the citation; no usable address was returned for the text this run read)" % REC],
      "opened, but no text address: the record, without saying the text was not opened")
out = one_article(opened=False, url="", doi="10.1234/synthetic")
check(lines_of(out, SRC) == [SRC + "[doi.org](https://doi.org/10.1234/synthetic) (the article's DOI; this run did not open the text)"]
      and out["cites"][0]["link"]["kind"] == "doi" and out["cites"][0]["url"] == "https://doi.org/10.1234/synthetic", "DOI only: kind doi, https://doi.org/<DOI>")
for given in ("doi:10.1234/synthetic", "https://doi.org/10.1234/synthetic", "http://dx.doi.org/10.1234/synthetic"):
    check(one_article(opened=False, url="", doi=given)["cites"][0]["url"] == "https://doi.org/10.1234/synthetic", "a DOI given as %s is reduced to the DOI" % given)
out = one_case(vcase(*A, opened=False, url=""), url="https://example.org/alpha")
check(lines_of(out, SRC) == [SRC + "[example.org](https://example.org/alpha) (the address a search gave; this run did not open it)"]
      and out["cites"][0]["link"]["kind"] == "search", "nothing from the checking agent: the search candidate's address, kind search")
out = one_case(vcase(*A, url="https://example.org/u", textUrl=TXT, recordUrl=REC))
check(out["cites"][0]["link"]["kind"] == "text" and out["cites"][0]["url"] == TXT, "order: textUrl before url, recordUrl and the candidate")
out = one_case(vcase(*A, opened=False, url="https://example.org/u", recordUrl=REC))
check(out["cites"][0]["link"]["kind"] == "record" and out["cites"][0]["url"] == REC, "order: recordUrl before url when not opened")
out = one_article(cand_url="https://repo.example.edu/cand", opened=False, url="", doi="10.1234/synthetic")
check(out["cites"][0]["link"]["kind"] == "doi", "order: the DOI before the search candidate's address")
out = one_case(vcase(*A, opened=False, url="", doi="10.1234/case"), url="")
check(out["cites"][0]["link"]["kind"] == "none", "a DOI is not used for a case")
out = one_case(vcase("Alpha v. Beta", "486 U.S. 70", "1988", opened=False, url=""), url="https://example.org/alpha")
check(lines_of(out, SRC) == [SRC + "no link. The only address held is a search result for a citation that does not match the one verified."]
      and out["cites"][0]["link"]["reason"] == "other_citation" and "example.org/alpha" not in out["entry"],
      "a search address for a citation the checking agent corrected is not used")
out = one_case(vcase("Alpha v. Beta", "486 U.S. 70", "1988", opened=False, url="", recordUrl=REC), url="https://example.org/alpha")
check(out["cites"][0]["link"]["kind"] == "record", "the checking agent's own record address still is")

# 3. no address anywhere
out = one_case(vcase(*A, url=""), url="")
check(lines_of(out, SRC) == [NONE_RET] and out["cites"][0]["link"]["kind"] == "none" and out["cites"][0]["url"] == ""
      and out["counts"]["unlinked"] == 1 and out["counts"]["linked"] == 0, "no address: the 'no link' line, kind none, url empty, unlinked 1")
check(out["cites"][0]["link"]["reason"] == "none_returned" and one_case(vcase(*A))["cites"][0]["link"]["reason"] == ""
      and one_case(vcase(*A, url="", textUrl="file:///x"), url="")["cites"][0]["link"]["reason"] == "not_web_address"
      and one_case(vcase(*A, opened=False, url=""), url="https://www.google.com/search?q=a")["cites"][0]["link"]["reason"] == "search_page"
      and one_case(vcase(*A, opened=False, url="", textUrl=TXT), url="")["cites"][0]["link"]["reason"] == "unopened_text",
      "link.reason gives the code for each wording, and is empty for a linked cite")

# 4. an older answer with only url
out = one_case(vcase(*A))
check(out["cites"][0]["link"]["kind"] == "text" and out["cites"][0]["url"] == "https://static.case.law/x", "only url, opened: kind text")
out = one_case(vcase(*A, opened=False))
check(out["cites"][0]["link"]["kind"] == "record" and "(the record that confirmed the citation; this run did not open the text)" in out["entry"],
      "only url, not opened: kind record")

# 5. refused addresses
BAD = ["file:///x", "/Users/x/a.pdf", "C:\\x\\a.pdf", "zotero://select/items/ABC", "javascript:alert(1)", "ftp://example.org/a",
       "https://user:pw@example.org/a", "https://user@example.org/a", "https://www.courtlistener.com/api/rest/v4/clusters/1/",
       "https://example.org/a b", "https://example.org/a\u0007b", "https://example.org/a\u200bb", "https://example.org/a\tb",
       "https://example.org/<b>", 'https://example.org/a"b', "https://example.org/a\\b", "https://example.org/a`b`",
       "http://localhost/a", "http://127.0.0.1/a", "https://", "https:///a", "https://exa_mple.org/a", "example.org/a",
       "https://example.org/" + "a" * 2000]
for bad in BAD:
    out = one_case(vcase(*A, url="", textUrl=bad), url="")
    check(lines_of(out, SRC) == [NOT_WEB] and out["cites"][0]["link"]["kind"] == "none" and out["cites"][0]["url"] == ""
          and bad not in out["entry"] and bad not in json.dumps(out["cites"][0]["link"]), "refused, and not echoed: %r" % bad[:60])
out = one_article(opened=False, url="", doi="not-a-doi")
check(lines_of(out, SRC) == [NOT_WEB], "refused: a doi of not-a-doi")
for bad, why in (("https://user:pw@example.org/a", "a user name or password in the address"), ("/Users/x/a.pdf", "a local file path"),
                 ("https://example.org/a b", "white space or a control character"), ("zotero://select/items/ABC", "not an http or https address"),
                 ("https://example.org/<b>", "a character that would break a Markdown link"), ("http://localhost/a", "no valid host name")):
    got = one_case(vcase(*A, url="", textUrl=bad), url="")["cites"][0]["link"]["refused"]
    check(got == [{"field": "textUrl", "why": why}], "the refusal names the rule: %s (%s)" % (why, got))
for page in ("https://www.google.com/search?q=alpha", "https://scholar.google.com/scholar?q=alpha", "https://www.courtlistener.com/?q=alpha",
             "https://papers.ssrn.com/sol3/results.cfm?txtKey_Words=x", "https://www.bing.com/search?q=x", "https://duckduckgo.com/?q=x",
             "https://heinonline.org/HOL/LuceneSearch?terms=x"):
    out = one_case(vcase(*A, opened=False, url=""), url=page)
    check(lines_of(out, SRC) == [SEARCH_PAGE] and page not in out["entry"], "a search-results page is not presented as the source: %s" % page)
for fine in ("https://scholar.google.com/scholar_case?case=123", "https://books.google.com/books?id=x",
             "https://www.courtlistener.com/opinion/1/alpha/", "https://example.org/a?q=1", "http://example.gov:8080/a"):
    out = one_case(vcase(*A, opened=False, url=""), url=fine)
    check(out["cites"][0]["link"]["kind"] == "search" and out["cites"][0]["url"] == fine, "not refused: %s" % fine)
out = one_case(vcase(*A, url="", textUrl="file:///x", recordUrl=REC), url="")
lk = out["cites"][0]["link"]
check(lk["kind"] == "record" and lk["refused"] == [{"field": "textUrl", "why": "a local file path"}] and "file:" not in out["entry"],
      "a refused text address falls through to the record, and the refusal is recorded without the address (%s)" % lk["refused"])
out = one_case(vcase(*A, opened=False, url="", textUrl=TXT), url="")
check(lines_of(out, SRC) == [SRC + "no link. The only address returned was for a text the checking agent did not report opening."]
      and TXT not in out["entry"], "a text address for a text not opened is not shown as the text read")

# 6. escaping
P = "https://example.org/wiki/Alpha_(case)[1]"
out = one_case(vcase(*A, url="", textUrl=P), url="")
src = lines_of(out, SRC)[0]
check(src == SRC + "[example.org](https://example.org/wiki/Alpha_%28case%29%5B1%5D) (the text this run read)", "( ) [ ] in the address are percent-encoded (%s)" % src)
EVIL = "https://example.org/a)[click](https://evil.example/)"
out = one_case(vcase(*A, url="", textUrl=EVIL), url="")
src = lines_of(out, SRC)[0]
check(src.count("](") == 1 and re.fullmatch(r"   - Source: \[example\.org\]\([^()\[\]\s]+\) \(the text this run read\)", src) is not None,
      "a crafted address stays one link and cannot open another (%s)" % src)
out = one_case(vcase(*A, url="", textUrl="HTTPS://WWW.Example.ORG/A"), url="")
check(lines_of(out, SRC)[0] == SRC + "[example.org](https://www.example.org/A) (the text this run read)",
      "the link text is the host, lower-cased, without www.; the address is printed normalised (scheme and host lower-cased)")

# 7. addresses in an agent's free text and in citation fields do not reach the entry
v = vcase(*A, fit="Canonical cite; see https://evil.example/x for more.", treatment="No negative treatment (www.evil.example/y).",
          paraphrase="holding that [the rule](https://evil.example/z) applies", basis="opened <https://evil.example/w>",
          caseName="Alpha v. Beta https://evil.example/c")
out = one_case(v)
e = out["entry"]
check("evil.example" not in e and "](" not in e.replace(lines_of(out, SRC)[0], ""), "no address or Markdown link from fit, treatment, paraphrase, basis or caseName")
check("Fit: Canonical cite; see (address removed) for more." in e and "Treatment: No negative treatment ((address removed))." in e and "(holding that the rule applies)." in e,
      "the words around a removed address stay (%s)" % [ln for ln in e.split("\n") if "Fit:" in ln or "Treatment:" in ln])
check(out["cites"][0]["citation"] == "*Alpha v. Beta*, 485 U.S. 58, 62 (1988)", "an address in caseName is taken out of the citation")
QW = "the rule is stated at https://evil.example/q in full"
out = one_case(vcase(*A, quote=QW, rc=receipt(QW)))
check(out["cites"][0]["support"]["type"] == "paraphrase" and "web address" in out["cites"][0]["quotationCheck"] and "evil.example" not in out["entry"],
      "a quotation with an address in it is not shipped")
OTHER = "Example Agency, Synthetic Report"
r = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(OTHER, kind="other", url="")]},
         "verify": {OTHER: {"exists": True, "kind": "other", "citationText": "Example Agency, Synthetic Report 4 (2020), https://example.gov/report",
                            "opened": True, "textUrl": "https://example.gov/report", "pincite": "4", "pinciteSeen": True,
                            "supports": "squarely", "paraphrase": "reporting the rule", "fit": "agency report", "basis": "opened the report",
                            "opinionPart": "n/a"}}})
c0 = r["out"]["cites"][0]
check(c0["citation"] == "Example Agency, Synthetic Report 4 (2020)" and lines_of(r["out"], SRC) == [SRC + "[example.gov](https://example.gov/report) (the text this run read)"],
      "a web source's citationText loses its URL; the link is on the Source line (%s)" % c0["citation"])
r = run({"args": args(), "scope": {"authorityType": "cases", "reason": "doctrine, as at https://evil.example/s shows"}, "search": {"cases": []}})
check("evil.example" not in r["out"]["authorityTypeBasis"] and "evil.example" not in r["out"]["entry"], "an address in the classifier's reason is taken out")

# 8. counts and the Checked line
plan = {"args": args(authorityType="cases"), "search": {"cases": [cand(cc(A)), cand(cc(B), url="")]},
        "verify": {cc(A): vcase(*A), cc(B): vcase(*B, url="", pin="5")}}
out = run(plan)["out"]
check(out["counts"]["linked"] == 1 and out["counts"]["unlinked"] == 1 and out["counts"]["delivered"] == 2, "counts: linked 1, unlinked 1 (%s)" % out["counts"])
check("dropped. 1 of 2 cites carry a link to the source. Open-web sources only" in out["entry"], "the Checked line gives the same numbers")
check("0 dropped. 1 of 1 cite carries a link to the source." in one_case(vcase(*A))["entry"], "one cite: singular")
r = run({"args": args(authorityType="cases"), "search": {"cases": []}})
check("carry a link" not in r["out"]["entry"] and "carries a link" not in r["out"]["entry"] and r["out"]["counts"]["linked"] == 0
      and r["out"]["counts"]["unlinked"] == 0, "no cites: no link clause, counts 0")
check(all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in out["counts"].values()), "every count is a number (the app requires it)")

# ---------------------------------------------------------------------------------------
print("review of T22 Part A: every printed field, reassembled addresses, markup, hosts, the API (A1-A5)")
# The entry prints these agent fields (the audit is in the workflow beside CITATION_FIELDS).
# Each payload goes into all of them at once, in a case, an article, a book and an 'other'
# source; nothing from a payload may reach the entry as an address, a link or a line of its own.
PAYLOADS = ["https://evil.example/p1", "[x](https://evil.example/p2)", "see https www.a.example ://evil.example/p3",
            "www www.a.example .evil.example/p4", '<a href="https://evil.example/p5">here</a>', "write clerk@evil.example now",
            "see //evil.example/p7 now", "see [r][1] now\n[1]: https://evil.example/p8", "x\n\n# Heading\n[y](https://evil.example/p9)",
            "<img src=//evil.example/p10>", "HTTPS://EVIL.EXAMPLE/P11", "see https:\\/\\/evil.example/p12", "see \\[z\\](https://evil.example/p13)",
            "see [w] [w2][3]\r\n[3]: <https://evil.example/p14>", "hthttps://a.example/tps://evil.example/p15"]
ALLOWED = re.compile(r"^(?:$|\d+\. |   - (?:Source|Record|Student note|Fit|Verification|The parenthetical|Treatment|Signal)|\*\*Gaps:\*\* |"
                     r"\*\*Limits of this run:\*\* |\*Authority type: |\*Breadth: |\*Checked: |No authority could be verified)")


def fed(payload):
    p = " " + payload
    outs = []
    cv = vcase("Alpha v. Beta" + p, "485 U.S. 58" + p, "1988" + p, pin="62" + p, supports="partially", opinionPart="dissent",
               opinionAuthor="Smith" + p, subsequentHistory="aff'd" + p, paraphrase="holding that" + p, fit="canonical" + p,
               basis="opened" + p, treatment="none found" + p, shortfall="narrower" + p, quote="the rule" + p, rc=receipt("the rule" + p),
               url="", textUrl="https://good.example/t")
    r = run({"args": args(), "scope": {"authorityType": "cases", "reason": "doctrine" + p}, "search": {"cases": [cand(cc(A))]},
             "verify": {cc(A): cv}})
    outs.append(r["out"])
    sv = dict(varticle("Avery Cole" + p, "Synthetic Title" + p, "12" + p, "Example L. Rev." + p, "100" + p, "1990" + p, pin="104" + p,
                       paraphrase="arguing that" + p, fit="leading" + p, basis="opened" + p, url="", textUrl="https://good.example/a"))
    outs.append(run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(ART, kind="article")]}, "verify": {ART: sv}})["out"])
    BOOK = "Avery Cole, Synthetic Book (1990)"
    bv = {"exists": True, "kind": "book", "authors": "Avery Cole" + p, "title": "Synthetic Book" + p, "year": "1990" + p,
          "edition": "2d ed." + p, "opened": True, "textUrl": "https://good.example/b", "pincite": "7" + p, "pinciteSeen": True,
          "supports": "squarely", "paraphrase": "arguing" + p, "fit": "treatise" + p, "basis": "opened" + p, "opinionPart": "n/a"}
    outs.append(run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(BOOK, kind="book")]}, "verify": {BOOK: bv}})["out"])
    OTH = "Example Agency, Synthetic Report"
    ov = {"exists": True, "kind": "other", "citationText": "Example Agency, Synthetic Report (2020)" + p, "opened": True,
          "textUrl": "https://good.example/o", "pincite": "4", "pinciteSeen": True, "supports": "squarely", "paraphrase": "reporting" + p,
          "fit": "report" + p, "basis": "opened" + p, "opinionPart": "n/a"}
    outs.append(run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(OTH, kind="other")]}, "verify": {OTH: ov}})["out"])
    return outs


for pl in PAYLOADS:
    outs = fed(pl)
    bad = [(o["entry"]) for o in outs if len(o["cites"]) != 1 or linkable_outside_links(o) or "evil.example/p" in "\n".join(lines_of(o, SRC))
           or not all(ALLOWED.match(ln) for ln in o["entry"].split("\n"))]
    check(not bad, "every printed field, payload %r: no address, link or new line reaches the entry%s" % (pl[:40], ("\n" + bad[0]) if bad else ""))

# A1: the pincite is a page reference or nothing
for pin in ("62", "62-63", "62–63", "62, 65", "62 n.3", "62 & n.3", "62 nn.3-4", "¶ 12", "para. 12"):
    out = one_case(vcase(*A, pin=pin))
    check(out["cites"][0]["pincite"] == pin and out["cites"][0]["citation"] == "*Alpha v. Beta*, 485 U.S. 58, %s (1988)" % pin, "a page reference is kept: %s" % pin)
for pin in ("62 https://evil.example/pin", "62 [x](https://evil.example/pin)", "page 62", "62 (emphasis added)", "62\n# H", "*62*"):
    out = one_case(vcase(*A, pin=pin))
    c0 = out["cites"][0]
    check(c0["pincite"] == "" and c0["citation"] == "*Alpha v. Beta*, 485 U.S. 58 (1988)" and c0["verification"]["level"] == "partial"
          and "the pincite returned was not a page reference" in c0["verification"]["basis"], "anything else is dropped and said: %r" % pin)
out = one_case(vcase(*A, pin="62 https://evil.example/pin", quote=QA, rc=receipt(QA, page=60, pincite_ok=False)))
check(out["cites"][0]["pincite"] == "60", "a dropped pincite is replaced by the quotation receipt's page when it has one")

# A2: what a pass leaves cannot join into an address
for txt, want in (("Canonical; see www www.a.example .evil.example/x now", "Canonical; see www (address removed) .evil.example/x now"),
                  ("Canonical; see https www.a.example ://evil.example/x now", "Canonical; see https (address removed) (address removed) now"),
                  ("see https https://a.example ://evil.example/x", "see https (address removed) (address removed)")):
    out = one_case(vcase(*A, fit=txt))
    check(not linkable_outside_links(out) and "   - Fit: " + want in out["entry"].split("\n"), "reassembly in free text: %r -> %r" % (txt, want))
    out = one_case(vcase("Alpha v. Beta " + txt, "485 U.S. 58", "1988"))
    check(not linkable_outside_links(out) and not re.search(r"https?:|www\.", out["cites"][0]["citation"]), "reassembly in caseName: %r" % txt)

# A3: tags, reference links and definitions, protocol-relative addresses, email, line breaks
for txt, want in (('see <a href="https://evil.example/h">here</a> now', "Fit: see here now"), ("see <a href=//evil.example/h>here</a> now", "Fit: see here now"),
                  ("see <img src=https://evil.example/i.png> now", "Fit: see now"), ("see [the page][1] now\n[1]: https://evil.example/r", "Fit: see [the page] [1] now [1]: (address removed)"),
                  ("see [the page][1] now [1]: //evil.example/r", "Fit: see [the page] [1] now [1]: (address removed)"), ("see //evil.example/r now", "Fit: see (address removed) now"),
                  ("write to clerk@evil.example today", "Fit: write to (address removed) today"), ("see [the page][] now", "Fit: see [the page] [] now")):
    out = one_case(vcase(*A, fit=txt))
    check("evil" not in out["entry"] and ("   - " + want) in out["entry"].split("\n"), "%r -> %r" % (txt[:44], want))
out = one_case(vcase("Alpha v. Beta\n\n# Heading", "485 U.S. 58", "1988\n- item"))
check(out["cites"][0]["citation"] == "*Alpha v. Beta # Heading*, 485 U.S. 58, 62 (1988 - item)" and all(ALLOWED.match(ln) for ln in out["entry"].split("\n")),
      "a line break in a citation field is a space: no new line or heading (%r)" % out["cites"][0]["citation"])
r = run({"args": args(), "scope": {"authorityType": "cases", "reason": "doctrine\n\n# Heading"}, "search": {"cases": []}})
check("\n# Heading" not in r["out"]["entry"] and "(classifier: doctrine # Heading)" in r["out"]["entry"], "nor in the classifier's reason")
QR = "the rule\rapplies"
out = one_case(vcase(*A, quote=QR, rc=receipt(QR)))
check(out["cites"][0]["support"]["type"] == "paraphrase", "a quotation with a carriage return is not shipped")
for txt in ("see https&#58;//evil.example/x now", "see https&#x3a;&#x2f;&#x2f;evil.example/x now", "see &colon;//evil.example now"):
    out = one_case(vcase(*A, fit=txt))
    fit = next((ln for ln in out["entry"].split("\n") if ln.startswith("   - Fit:")), "")
    check(fit.startswith("   - Fit: see ") and not re.search(r"(?<!\\)&#?\w+;", fit) and "://evil" not in fit,
          "an entity the reader would decode into an address is made inert: %r -> %r" % (txt, fit))

# A4: the host in plain ASCII, tested before lower-casing; non-ASCII elsewhere percent-encoded
for host in ("https://Kernel.example/a", "https://exаmple.org/a", "https://bücher.example/a"):
    out = one_case(vcase(*A, url="", textUrl=host), url="")
    check(lines_of(out, SRC) == [NOT_WEB] and out["cites"][0]["link"]["refused"] == [{"field": "textUrl", "why": "a host name in characters outside plain ASCII"}],
          "a host outside plain ASCII is refused: %s" % ascii(host))
out = one_case(vcase(*A, url="", textUrl="https://xn--bcher-kva.example/a"), url="")
check(out["cites"][0]["link"]["kind"] == "text", "a punycode host is plain ASCII and is kept")
out = one_case(vcase(*A, url="", textUrl="https://example.org/аb c"), url="")
check(lines_of(out, SRC) == [NOT_WEB], "a space is still refused")
out = one_case(vcase(*A, url="", textUrl="https://example.org/café/а?q=ü#é"), url="")
check(lines_of(out, SRC) == [SRC + "[example.org](https://example.org/caf%C3%A9/%D0%B0?q=%C3%BC#%C3%A9) (the text this run read)"]
      and out["cites"][0]["url"] == "https://example.org/caf%C3%A9/%D0%B0?q=%C3%BC#%C3%A9", "non-ASCII outside the host is percent-encoded, in the link and in cites[].url")
out = one_case(vcase(*A, url="", textUrl="https://example.org/a{b}|c^d"), url="")
check(lines_of(out, SRC)[0] == SRC + "[example.org](https://example.org/a%7Bb%7D%7Cc%5Ed) (the text this run read)", "{ } | ^ are encoded, as the app does")

# A5: the API in every spelling; a fragment or final slash does not make a second page
for api in ("https://www.courtlistener.com/api", "https://www.courtlistener.com//api/rest/v4/x", "https://www.courtlistener.com/API/rest/",
            "https://courtlistener.com/api?x=1"):
    out = one_case(vcase(*A, url="", textUrl=api), url="")
    check(lines_of(out, SRC) == [NOT_WEB], "the CourtListener API is refused: %s" % api)
out = one_case(vcase(*A, url="", textUrl="https://www.courtlistener.com/apiary/1/"), url="")
check(out["cites"][0]["link"]["kind"] == "text", "a path that only begins with the letters api is not the API")
for rec in (TXT + "#p62", TXT + "/", TXT + "/#x"):
    out = one_case(vcase(*A, url="", textUrl=TXT, recordUrl=rec))
    check(not lines_of(out, "   - Record:") and out["cites"][0]["link"]["recordUrl"] == "", "no Record line for the text address plus a fragment or slash: %s" % rec)
for doi in ("10.1234/abc?x=1#y", "10.1234/../../other", "10.1234/./a"):
    check(lines_of(one_article(opened=False, url="", doi=doi), SRC) == [NOT_WEB], "a DOI with a query, fragment or dot segment is refused: %s" % doi)

# ---------------------------------------------------------------------------------------
print("Codex reviews of 62ca9cd and f66e28e: the search address only for the work verified in full, receipt pages, legal text kept, ports, linear time")
OTHER_CIT = SRC + "no link. The only address held is a search result for a citation that does not match the one verified."
SALT = "https://library.example/salt"


def one_book(cand_cit, authors, title, year, edition="", lane_kind="book", **kw):
    c = cand(cand_cit, kind=lane_kind, url=SALT)
    v = {"exists": True, "kind": "book", "authors": authors, "title": title, "year": year, "edition": edition, "opened": False,
         "pincite": "", "pinciteSeen": False, "supports": "partially", "paraphrase": "arguing that ledgers prove debts",
         "fit": "treatise", "basis": "catalogue record", "opinionPart": "n/a"}
    v.update(kw)
    return run({"args": args(authorityType="scholarship"), "search": {"scholarship": [c]}, "verify": {cand_cit: v}})["out"]


SEARCH_EXACT = SRC + "[library.example](%s) (the address a search gave; this run did not open it)" % SALT
SEARCH_BOOK = SRC + "[library.example](%s) (the address a search gave, matched by authors, title and year; this run did not open it)" % SALT

# A corrected book or article does not inherit another work's search address. A book's citation
# that is not the one searched letter for letter may still take it (2026-12-11) when the searched
# citation has every author in order, the whole title and the same year; edition, publisher,
# editors and translators in its date parenthetical are ignored. Anything else: no link.
out = one_book("Lena Arbor, The Salt Ledger (2001)", "Mira Vale", "The Freshwater Ledger", "2004")
check(lines_of(out, SRC) == [OTHER_CIT] and out["cites"][0]["link"]["reason"] == "other_citation" and "library.example" not in out["entry"],
      "8: Arbor's Salt Ledger searched, Vale's Freshwater Ledger verified: no link, other_citation (%s)" % lines_of(out, SRC))
for cit, au, ti, yr, ed, why in (
        ("Lena Arbor, The Salt Ledger (2001)", "Mira Vale", "The Salt Ledger", "2001", "", "same title, another author"),
        ("Lena Arbor, The Salt Ledger (2001)", "Lena Arbor", "The Freshwater Ledger", "2001", "", "same author, another title"),
        ("Lena Arbor, The Salt Ledger (2001)", "Lena Arbor", "The Salt Ledger", "2009", "", "same work, another year"),
        ("Lena Arbor & Tomas Reed, The Salt Ledger (2001)", "Lena Arbor & Mira Vale", "The Salt Ledger", "2001", "", "a co-author not in the search"),
        ("Lena Harbor, The Salt Ledgers (2001)", "Lena Arbor", "The Salt Ledger", "2001", "", "names only inside longer words"),
        ("Lena Arbor, River Rights: Fishing (2001)", "Lena Arbor", "River Rights: Navigation", "2001", "", "same main title, another subtitle"),
        ("Mira Vale, The Lena Arbor Guide to River Rights (2001)", "Lena Arbor", "River Rights", "2001", "", "the surname only inside another work's title"),
        ("Lena Arbor, River Rights: Fishing and Navigation (2001)", "Lena Arbor", "River Rights: Fishing", "2001", "", "the verified title is only the start of the searched one"),
        ("Lena Arbor, The Salt Ledger (2001)", "Lena Arbor", "The Salt Ledger: A Coastal History", "2001", "", "the verified title adds a subtitle"),
        ("Lena Arbor, Salt Ledger (2001)", "Lena Arbor", "The Salt Ledger", "2001", "", "the searched title lacks the leading article"),
        ("Mira Vale, River Rights, with a foreword by Lena Arbor (2001)", "Lena Arbor", "River Rights", "2001", "", "the surname only after the title"),
        ("Lena Harbor, River Rights (2001)", "Lena Arbor", "River Rights", "2001", "", "the surname only inside a longer name"),
        # Codex review 3: the same work written another way is refused too (accepted: no link is
        # better than a link the code cannot show is this work's)
        ("Lena Arbor, The Salt Ledger: A Coastal History", "Lena Arbor", "The Salt Ledger: A Coastal History", "2001", "", "no year searched"),
        ("Arbor, Lena, The Salt Ledger (2001)", "Lena Arbor", "The Salt Ledger", "2001", "", "surname first"),
        # Codex review 3's books: a co-author dropped, another given name, a volume, an edition
        ("Lena Arbor & Mira Reed, Harbor Rules (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a joint work verified as a sole author's"),
        ("Mira Arbor, Harbor Rules (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "same surname, another given name"),
        ("Lena Arbor, Harbor Rules, Volume I (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a volume on the searched side only"),
        ("Lena Arbor, Harbor Rules (1st ed.) (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "an edition in a parenthetical of its own"),
        # the book match by authors, title and year (2026-12-11): what still refuses
        ("Lena Arbor, Harbor Rules (Harbor Press 2011)", "Lena Arbor", "Harbor Rules", "2010", "", "another year beside a publisher"),
        ("Lena Arbor, Harbor Rules (1990, reprinted 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "two years in the date parenthetical"),
        ("Lena Arbor, Harbor Rules (2d ed.)", "Lena Arbor", "Harbor Rules", "2010", "", "no year in the date parenthetical"),
        ("Lena Arbor, Harbor Rules", "Lena Arbor", "Harbor Rules", "2010", "", "no date parenthetical"),
        ("Lena Arbor, Rules of the Harbor (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "another title with the same words"),
        ("Lena Arbor, Harbor Rules: Cases and Materials (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "the verified title is the searched one's main title only"),
        ("Lena Arbor, Harbor Rules (2010)", "Lena Arbor", "Harbor Rules: Cases and Materials", "2010", "", "the searched title is the verified one's main title only"),
        ("Lena Arbor, New Harbor Rules (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "the verified title is the end of a longer one"),
        ("Mira Vale, Harbor Rules (Harbor Press 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "another author"),
        ("Lena Arbor & Mira Vale, Harbor Rules (2d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "an extra author searched"),
        ("Lena Arbor, Harbor Rules (2d ed. 2010)", "Lena Arbor & Mira Vale", "Harbor Rules", "2010", "", "a verified co-author not searched"),
        ("Lena Arbor et al., Harbor Rules (2d ed. 2010)", "Lena Arbor & Mira Vale", "Harbor Rules", "2010", "", "et al. searched, the authors verified"),
        ("Lena Arbor & Mira Vale, Harbor Rules (2d ed. 2010)", "Lena Arbor et al.", "Harbor Rules", "2010", "", "et al. verified, two authors searched"),
        ("Mira Vale & Lena Arbor, Harbor Rules (2d ed. 2010)", "Lena Arbor & Mira Vale", "Harbor Rules", "2010", "", "the authors in another order"),
        ("M. Arbor, Harbor Rules (2d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "an initial that is not the given name's"),
        ("Lena Q. Arbor, Harbor Rules (2d ed. 2010)", "Lena M. Arbor", "Harbor Rules", "2010", "", "another middle initial"),
        ("Arbor, Harbor Rules (2d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a surname with no given name"),
        ("Lena Arbor, Harbor Rules (2d ed. 2010)", "Arbor", "Harbor Rules", "2010", "", "a verified surname with no given name"),
        ("Lena Arbor (1900-1980), Harbor Rules (2d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a parenthetical among the authors that is no role"),
        ("Mira Vale, Tides, in Lena Arbor, Harbor Rules (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a chapter in the book"),
        ("Lena Arbor, Introduction, in Lena Arbor, Harbor Rules (2d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "the author's own introduction to it"),
        ("Mira Vale, Tides, in Harbor Rules 45 (Lena Arbor ed., 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a chapter in an edited book"),
        ("Lena Arbor, Tides, in Harbor Rules (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a chapter by the same author"),
        ("Mira Vale, Tides (reviewing Lena Arbor, Harbor Rules (2010))", "Lena Arbor", "Harbor Rules", "2010", "", "a review of the book"),
        ("Lena Arbor, Harbor Rules 45 (2d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a pincite"),
        ("Lena Arbor, Harbor Rules § 3 (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a section"),
        ("Lena Arbor, Harbor Rules (2d ed. 2010), at 45", "Lena Arbor", "Harbor Rules", "2010", "", "a pincite after the date"),
        ("Lena Arbor, Harbor Rules (2d ed. 2010) (arguing that ports are public)", "Lena Arbor", "Harbor Rules", "2010", "", "an explanatory parenthetical"),
        ("Lena Arbor, Harbor Rules, 2d ed. (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "an edition between the title and the date"),
        ("Lena Arbor, Harbor Rules (Revised) (2d ed. 2010)", "Lena Arbor", "Harbor Rules (Revised)", "2010", "", "a verified title with a parenthesis"),
        ("Lena Arbor, Harbor Rules (2010, Harbor Press", "Lena Arbor", "Harbor Rules", "2010", "", "an unclosed date parenthetical"),
        ("Lena Arbor, Harbor Rules (2010) at 45)", "Lena Arbor", "Harbor Rules", "2010", "", "a stray closing parenthesis after the date"),
        ("Lena Arbor, On Harbor Rules (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "the verified title after a word, not a comma"),
        ("Lena Arbor et al., Harbor Rules (2d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "et al. searched, a sole author verified"),
        ("Lena (Vale) Arbor, Harbor Rules (2d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a parenthesis inside a name"),
        ("Eds., Harbor Rules (2d ed. 2010)", "Eds.", "Harbor Rules", "2010", "", "no named author on either side"),
        ("Lena Ærbor, Harbor Rules (2d ed. 2010)", "Lena Ørbor", "Harbor Rules", "2010", "", "surnames that differ only in a letter outside ASCII"),
        ("Lena Jones, Harbor Rules (2d ed. 2010)", "Lena Smith-Jones", "Harbor Rules", "2010", "", "half of a hyphenated surname"),
        ("Lena Arbor, Harbor Rules (2d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010, reprinting 1990", "", "two years in the verified year"),
        # Codex review 5: an edition stated on both sides, a different one (these two linked before)
        ("Lena Arbor, Harbor Rules (2d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "3d ed.", "another edition"),
        ("Lena Arbor, The Salt Ledger (2d ed. 2001)", "Lena Arbor", "The Salt Ledger", "2001", "3d ed.", "another edition, Salt Ledger")):
    out = one_book(cit, au, ti, yr, ed)
    check(lines_of(out, SRC) == [OTHER_CIT] and out["cites"][0]["link"]["reason"] == "other_citation",
          "8: not the citation searched, nor the same authors, title and year (%s): no link" % why)
# Volumes: when both state one they must agree; one stated only in the search refuses.
for cit, vol, kind, why in (
        ("2 Lena Arbor, Harbor Rules (2010)", "1", "none", "another volume before the author"),
        ("Lena Arbor, Harbor Rules (vol. 2, 2010)", "1", "none", "another volume in the date parenthetical"),
        ("2 Lena Arbor, Harbor Rules (2010)", "", "none", "a volume searched, none verified"),
        ("Lena Arbor, Harbor Rules (vol. 2, 2010)", "", "none", "a volume in the date parenthetical, none verified"),
        ("1 Lena Arbor, Harbor Rules (vol. 2, 2010)", "1", "none", "two volumes searched, one of them another"),
        ("1 Lena Arbor, Harbor Rules (2010)", "1", "search", "the same volume before the author"),
        ("Lena Arbor, Harbor Rules (Vol. 1, Harbor Press 2010)", "1", "search", "the same volume in the date parenthetical"),
        ("Lena Arbor, Harbor Rules (Harbor Press 2010)", "1", "search", "a volume verified, none searched")):
    out = one_book(cit, "Lena Arbor", "Harbor Rules", "2010", volume=vol)
    check(out["cites"][0]["link"]["kind"] == kind and (kind == "none" or lines_of(out, SRC) == [SEARCH_BOOK]),
          "book volume (%s) -> %s" % (why, kind))
# Only trivial differences: letter case, white space, emphasis marks, typographic quotation
# marks and dashes, one final period. Said as the plain search address.
for cit, au, ti, yr, ed, why in (
        ("Lena Arbor, The Salt Ledger (2001)", "Lena Arbor", "The Salt Ledger", "2001", "", "the same"),
        ("lena arbor,  *THE SALT LEDGER* (2001).", "Lena Arbor", "The Salt Ledger", "2001", "", "case, spaces, italics, final period"),
        ("Lena Arbor, Rules—‘Old’ and “New” (2001)", "Lena Arbor", "Rules-'Old' and \"New\"", "2001", "", "typographic dash and quotation marks"),
        ("Lena Arbor, Appeal and Error (2001)", "Lena Arbor", "Appeal and Error", "2001", "", "a title that begins with a history word")):
    out = one_book(cit, au, ti, yr, ed)
    check(out["cites"][0]["link"]["kind"] == "search" and out["cites"][0]["url"] == SALT and lines_of(out, SRC) == [SEARCH_EXACT],
          "8: the work searched (%s): the search address" % why)
# The book match (2026-12-11): a book whose citation differs from the one searched in edition, publisher, editors or
# translators, or in punctuation and accents, takes the search address when the authors (in order,
# given names alike or one an initial of the other), the whole title and the one year agree; the
# Source line says the match was by authors, title and year.
for cit, au, ti, yr, ed, why in (
        ("Lena Arbor, Harbor Rules (Harbor Press 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a publisher searched"),
        # (Codex review 5: another edition stated on both sides now refuses; see R5-3 below)
        ("Lena Arbor, Harbor Rules (Harbor Press, 2d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "2d ed.", "the same edition, a publisher searched"),
        ("Lena Arbor, The Salt Ledger (2001)", "Lena Arbor", "The Salt Ledger", "2001", "3d ed.", "an edition verified only"),
        ("Lena Arbor, Harbor Rules (1st ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "an edition searched only, Bluebook form"),
        ("Lena Arbor, Harbor Rules (Harbor Press, 2d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "publisher and edition"),
        ("Lena Arbor, Harbor Rules (Mira Vale trans., 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a translator in the date parenthetical"),
        ("Lena Arbor, Harbor Rules (Mira Vale ed., 3d ed. 2010)", "Lena Arbor", "Harbor Rules", "2010", "", "an editor in the date parenthetical"),
        ("Lena Arbor (ed.), Harbor Rules (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "the author marked as editor in the search"),
        ("Lena Arbor, ed., Harbor Rules (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "the author marked as editor, Bluebook commas"),
        ("Lena Arbor, Harbor Rules (2010)", "Lena Arbor (ed.)", "Harbor Rules", "2010", "", "the author marked as editor in the verification"),
        ("Léna Árbor and Tomas Reed, *THE SALT LEDGER* (3d ed. 2001)", "Lena Arbor & Tomas Reed", "The Salt Ledger", "2001", "3d ed.", "accents, and/&"),
        ("Lena Arbor, Tomas Reed, and Mira Vale, The Salt Ledger (2001)", "Lena Arbor, Tomas Reed & Mira Vale", "The Salt Ledger", "2001", "", "serial comma"),
        ("Lena Arbor, Ledgers and Debts (2001)", "Lena Arbor", "Ledgers & Debts", "2001", "", "'&' for 'and' in the title"),
        ("Lena Arbor, The Salt Ledger. A Coastal History (2001)", "Lena Arbor", "The Salt Ledger: A Coastal History", "2001", "", "the subtitle after a period"),
        ("L. Arbor, Harbor Rules (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "an initial for the given name"),
        ("Lena M. Arbor, Harbor Rules (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a middle initial searched only"),
        ("Lena Arbor, Jr., Harbor Rules (2010)", "Lena Arbor", "Harbor Rules", "2010", "", "a suffix"),
        ("Lena Arbor et al., Harbor Rules (2d ed. 2010)", "Lena Arbor et al.", "Harbor Rules", "2010", "", "et al. on both sides"),
        ("Lena Arbor et al., Harbor Rules (2d ed. 2010)", "Lena M. Arbor et al.", "Harbor Rules", "2010", "", "et al. on both sides, a middle initial verified only"),
        ("Lena Arbor; Mira Vale, Harbor Rules (2d ed. 2010)", "Lena Arbor & Mira Vale", "Harbor Rules", "2010", "", "authors parted by a semicolon"),
        ("Lena Smith–Jones, Harbor Rules (2d ed. 2010)", "Lena Smith-Jones", "Harbor Rules", "2010", "", "a hyphenated surname with an en dash"),
        ("Lena Ærbor, Harbor Rules (2d ed. 2010)", "Lena Ærbor", "Harbor Rules", "2010", "", "a letter outside ASCII on both sides")):
    out = one_book(cit, au, ti, yr, ed)
    check(out["cites"][0]["link"]["kind"] == "search" and out["cites"][0]["url"] == SALT and lines_of(out, SRC) == [SEARCH_BOOK],
          "book match: the same book by authors, title and year (%s): the search address, said so (%s)" % (why, lines_of(out, SRC)))
# Only a book: the other kinds keep the exact rule.
for searched, kind, verified in (
        ("Avery Cole, Budget Rules, 50 J. Legal Stud. 7 (Univ. Chi. 1995)", "article",
         varticle("Avery Cole", "Budget Rules", "50", "J. Legal Stud.", "7", "1995", opened=False, url="")),
        ("Avery Cole, Budget Rules (1995)", "article",
         varticle("Avery Cole", "Budget Rules", "50", "J. Legal Stud.", "7", "1995", opened=False, url="")),
        ("Avery Cole, Budget Rules (Harbor Press 1995)", "other",
         {"exists": True, "kind": "other", "citationText": "Avery Cole, Budget Rules (1995)", "authors": "Avery Cole", "title": "Budget Rules",
          "year": "1995", "opened": True, "pincite": "4", "pinciteSeen": True,
          "supports": "squarely", "paraphrase": "reporting the rule", "fit": "report", "basis": "opened", "opinionPart": "n/a"})):
    out = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(searched, kind=kind, url="https://repo.example.edu/cand")]},
               "verify": {searched: verified}})["out"]
    check(out["cites"][0]["link"]["kind"] == "none" and out["cites"][0]["link"]["reason"] == "other_citation",
          "book match only for a book: a %s with the same authors, title and year but another citation keeps the exact rule: no link" % kind)
# Bounded: a searched citation longer than 1,000 characters is not compared field by field.
LONG = "Harbor Rules " + "and Tides " * 110
out = one_book("Lena Arbor, %s(Harbor Press 2010)" % LONG, "Lena Arbor", LONG.strip(), "2010")
check(out["cites"][0]["link"]["kind"] == "none", "book match: a searched citation over 1,000 characters is refused, not compared")
out = one_book("Lena Arbor, %s(2010)" % LONG, "Lena Arbor", LONG.strip(), "2010")
check(out["cites"][0]["link"]["kind"] == "search", "book match: the same long title searched letter for letter still matches exactly")
JLS = "Avery Cole, Budget Rules, 50 J. Legal Stud. 7 (1995)"   # a journal the reporter pattern does not know
for title, kind in (("Budget Rules", "search"), ("Budget Limits", "none"), ("Budget Rules: A Reply", "none")):
    c = cand(JLS, kind="article", url="https://repo.example.edu/cand")
    v = varticle("Avery Cole", title, "50", "J. Legal Stud.", "7", "1995", opened=False, url="")
    out = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [c]}, "verify": {JLS: v}})["out"]
    check(out["cites"][0]["link"]["kind"] == kind, "8: an article without a recognised journal citation is compared by author and title (%s -> %s)" % (title, kind))
for title, vol, kind, why in (("Synthetic Title of the Article", "12", "search", "same journal cite, title and authors"),
                              ("Another Title Entirely", "12", "none", "same journal cite, another title"),
                              ("Synthetic Title of the Article", "13", "none", "same title, another journal cite")):
    c = cand(ART, kind="article", url="https://repo.example.edu/cand")
    v = varticle("Avery Cole & Robin Hart", title, vol, "Example L. Rev.", "100", "1990", opened=False, url="")
    out = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [c]}, "verify": {ART: v}})["out"]
    check(out["cites"][0]["link"]["kind"] == kind, "8: an article with a journal cite (%s) -> %s" % (why, kind))
NOTE_JLS = "Note, Budget Rules, 50 J. Legal Stud. 7 (1995)"
c = cand(NOTE_JLS, kind="note", url="https://repo.example.edu/cand")
v = varticle("", "Budget Rules", "50", "J. Legal Stud.", "7", "1995", kind="note", opened=False, url="")
out = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [c]}, "verify": {NOTE_JLS: v}})["out"]
check(out["cites"][0]["link"]["kind"] == "search",
      "8: a note with no author whose citation is the one searched, letter for letter, takes the search address")

# A case: its own cite (not one in subsequent history), or its docket number and court, and its name.
DKT = "Alder v. Birch, No. 22-66 (9th Cir. 2023)"
for cit, name, rep, yr, kind, why in (
        (DKT, "Alder v. Birch", "No. 22-66", "9th Cir. 2023", "search", "same docket, court, name and year"),
        (DKT, "Alder v. Cedar", "No. 22-66", "9th Cir. 2023", "none", "same docket, another name"),
        (DKT, "Alder v. Birch", "No. 22-66", "9th Cir. 2019", "none", "same docket, another year"),
        (DKT, "Alder v. Birch", "No. 22-99", "9th Cir. 2023", "none", "another docket, same court"),
        (DKT, "Alder v. Birch", "No. 22-66", "2d Cir. 2023", "none", "same docket, another court"),
        ("Birch v. Hazel, No. 22-66 (9th Cir. 2023)", "Birch v. Hazel", "No. 22-99", "2d Cir. 2023", "none", "another docket and court"),
        ("Alder v. Birch, No. 22-66 (2023)", "Alder v. Birch", "No. 22-66", "2023", "search", "no court on either side, the same string"),
        # Codex review 3: another order of the same court in the same docket and year
        ("Birch v. Hazel, No. 22-66 (D. Me. Jan. 4, 2023)", "Birch v. Hazel", "No. 22-66", "D. Me. Nov. 7, 2023", "none", "a January order verified as a November one"),
        ("Birch v. Hazel, No. 22-66 (D. Me. Jan. 4, 2023)", "Birch v. Hazel", "No. 22-66", "D. Me. Jan. 4, 2023", "search", "the same order"),
        (DKT, "Alder v. Birch", "485 U.S. 58", "1988", "none", "a reporter on one side only"),
        ("Alder v. Birch, 485 U.S. 58 (1988)", "Alder v. Birch", "No. 22-66", "1988", "none", "a reporter on the searched side only"),
        ("Birch v. Hazel, No. 3:20-cv-1 (D. Or. 2021), aff'd, 411 F.3d 40 (9th Cir. 2022)", "Birch v. Hazel", "411 F.3d 40", "9th Cir. 2022", "none",
         "the verified cite only in the searched citation's subsequent history"),
        ("Birch v. Hazel, No. 3:20-cv-1 (D. Or. 2021), aff’d, 411 F.3d 40 (9th Cir. 2022)", "Birch v. Hazel", "No. 3:20-cv-1", "D. Or. 2021", "none",
         "the searched decision, its history not verified"),
        ("Alpha v. Beta, 485 U.S. 58 (1988)", "Birch v. Vale", "485 U.S. 58", "1988", "none", "same cite, another caption"),
        ("*Alpha v. Beta*, 485 U.S. 58, 62 (1988), cert. denied, 490 U.S. 1 (1989)", "Alpha v. Beta", "485 U.S. 58", "1988", "none",
         "same cite and caption, a pincite and history searched only"),
        ("alpha v. beta, 485 U.S. 58 (1988).", "Alpha v. Beta", "485 U.S. 58", "1988", "search", "case, italics and a final period only"),
        ("485 U.S. 58 (1988)", "Alpha v. Beta", "485 U.S. 58", "1988", "none", "no caption searched")):
    c = cand(cit, url="https://example.org/dkt")
    out = run({"args": args(authorityType="cases"), "search": {"cases": [c]},
               "verify": {cit: vcase(name, rep, yr, opened=False, url="")}})["out"]
    check(out["cites"][0]["link"]["kind"] == kind, "8: a case (%s) -> %s" % (why, kind))
REP = "Example Agency, Synthetic Report"
for text, kind in (("Example Agency, Synthetic Report", "search"), ("Example Agency, Synthetic Report (2020)", "none"),
                   ("Example Agency, Another Report (2020)", "none"),
                   ("Example Agency, Synthetic Report Appendix (2020)", "none"), ("Example Agency, Synthetic (2020)", "none")):
    ov = {"exists": True, "kind": "other", "citationText": text, "opened": True, "pincite": "4", "pinciteSeen": True,
          "supports": "squarely", "paraphrase": "reporting the rule", "fit": "agency report", "basis": "opened", "opinionPart": "n/a"}
    out = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(REP, kind="other", url="https://agency.example/r")]},
               "verify": {REP: ov}})["out"]
    check(out["cites"][0]["link"]["kind"] == kind, "8: an 'other' source is compared by its citation text (%s -> %s)" % (text, kind))
# Codex review 3: a proposed rule verified as the final one, another subsection
for searched, verified in (("Harbor Commission, Mooring Rule (Proposed 2023)", "Harbor Commission, Mooring Rule (Final 2023)"),
                           ("Harbor Code § 9(a)", "Harbor Code § 9(b)"), ("Harbor Code § 9(a) (2020)", "Harbor Code § 9 (2020)")):
    ov = {"exists": True, "kind": "other", "citationText": verified, "opened": True, "pincite": "4", "pinciteSeen": True,
          "supports": "squarely", "paraphrase": "reporting the rule", "fit": "rule", "basis": "opened", "opinionPart": "n/a"}
    out = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(searched, kind="other", url="https://agency.example/proposal")]},
               "verify": {searched: ov}})["out"]
    check(out["cites"][0]["link"]["kind"] == "none" and out["cites"][0]["link"]["reason"] == "other_citation" and "proposal" not in out["entry"],
          "Codex review 3: %r searched, %r verified: no link" % (searched, verified))
# What the checking agent itself reports for the work still wins over the comparison.
ov = dict(ov, textUrl="https://agency.example/final", citationText="Harbor Commission, Mooring Rule (Final 2023)")
out = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand("Harbor Commission, Mooring Rule (Proposed 2023)", kind="other",
           url="https://agency.example/proposal")]}, "verify": {"Harbor Commission, Mooring Rule (Proposed 2023)": ov}})["out"]
check(out["cites"][0]["link"]["kind"] == "text" and out["cites"][0]["url"] == "https://agency.example/final",
      "the checking agent's own address for the work is used whatever the comparison")

# The receipt's page is used as a single page; page_end is not used, since the run holds no last
# page for the work to check it against. Nothing else from the receipt is printed.
for end in ("see https://archive.example/chart", 84, 82, 80, 83.5, "84", True, None, 450, 900):
    out = one_case(vcase(*A, pin="", seen=False, quote=QA, rc=receipt(QA, page=82, page_end=end, pincite_ok=False)))
    c0 = out["cites"][0]
    check(c0["pincite"] == "82" and c0["citation"] == "*Alpha v. Beta*, 485 U.S. 58, 82 (1988)" and "archive" not in out["entry"]
          and c0["verification"]["level"] == "verified", "receipt page 82, page_end %r -> pincite 82 (%s)" % (end, c0["citation"]))
out = one_case(vcase(*A, pin="", seen=False, quote=QA, rc=receipt(QA, page="82", pincite_ok=False)))
check(out["cites"][0]["pincite"] == "" and out["cites"][0]["verification"]["level"] == "partial", "9: a page that is not a whole number is not used")
out = one_case(vcase(*A, pin="", seen=False, quote=QA, rc=receipt(QA, page=458, pincite_ok=False)))
check(out["cites"][0]["pincite"] == "", "a receipt page 400 or more pages after the first page is not used")
for status, said in (("see https://evil.example/s", "a status it does not use"), ("not_found", "not_found"), ("", "no status")):
    out = one_case(vcase(*A, quote=QA, rc=receipt(QA, status=status)))
    qc = out["cites"][0]["quotationCheck"]
    check(("reported %s" % said) in qc and "evil" not in json.dumps(out), "9: a receipt status is named only when it is one plain word (%r -> %s)" % (status, qc))


def fit_of(out):
    return next((ln[len("   - Fit: "):] for ln in out["entry"].split("\n") if ln.startswith("   - Fit: ")), None)


# Ordinary words are never deleted. A bare host name, with or without a path, is not linked by a
# CommonMark or GFM reader or by the app's (it links http:// and https:// only), so it is left as
# written; so is legal text that looks like one.
LEGAL = ("Limited to N.D.Cal/D.Mass disputes.", "Compare trial.pdf/appeal.pdf before relying on either.")
for txt in LEGAL + ("Available at archive.example/folio.", "see archive.example:8080/folio now", "(copy at sub.archive.example/a/b?c=1)",
                    "see archive.example now", "see_archive.example/folio now"):
    out = one_case(vcase(*A, fit=txt))
    check(fit_of(out) == txt and ("   - Fit: " + txt) in out["entry"].split("\n"), "left byte for byte on the Fit line: %r (%r)" % (txt, fit_of(out)))
for txt in LEGAL:
    oth = {"exists": True, "kind": "other", "citationText": "Example Agency, Synthetic Report (2020). " + txt, "opened": True,
           "pincite": "4", "pinciteSeen": True, "supports": "squarely", "paraphrase": "reporting the rule", "fit": "agency report",
           "basis": "opened", "opinionPart": "n/a"}
    r = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(REP, kind="other", url="")]}, "verify": {REP: oth}})
    check(r["out"]["cites"][0]["citation"] == "Example Agency, Synthetic Report (2020). " + txt, "and in a citation field: %r" % txt)
    out = one_case(vcase(*A, quote=txt, rc=receipt(txt)))
    check(out["cites"][0]["support"] == {"type": "quotation", "text": txt}, "and a quotation holding it ships as written: %r" % txt)
PLAIN = "Cited by U.S. courts, e.g. No. 12 and Acme Inc.; see the F.3d and L. Rev. series; a 3.5 rate; and/or; i.e./e.g.; Ph.D./J.D.; 1990/1991; S.Ct./L.Ed.; the U.S/Canada line."
check(fit_of(one_case(vcase(*A, fit=PLAIN))) == PLAIN, "ordinary abbreviations, numbers and slashes are left alone (%r)" % fit_of(one_case(vcase(*A, fit=PLAIN))))
# Link syntax that holds no address is made inert with one space; its words and destination stay.
for txt, want in (("alteration [sic](emphasis added) here", "alteration [sic] (emphasis added) here"),
                  ("see [exhibit](appendices/record.pdf) now", "see [exhibit] (appendices/record.pdf) now"),
                  ("see [the Act][Pub. L. No. 111] now", "see [the Act] [Pub. L. No. 111] now"),
                  ("[Holding]: U.S. law applies", "[Holding]: U.S. law applies"),
                  ("holding that [the rule](https://evil.example/z) applies", "holding that the rule applies")):
    check(fit_of(one_case(vcase(*A, fit=txt))) == want, "link syntax: %r -> %r" % (txt, want))
oth = {"exists": True, "kind": "other", "citationText": "[x]: /record.pdf", "opened": True, "pincite": "4", "pinciteSeen": True,
       "supports": "squarely", "paraphrase": "", "fit": "f", "basis": "opened", "opinionPart": "n/a"}
r = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(REP, kind="other", url="")]}, "verify": {REP: oth}})
check(r["out"]["cites"][0]["citation"] == "[x] : /record.pdf" and "1. [x] : /record.pdf" in r["out"]["entry"],
      "a field that begins the citation line cannot begin a Markdown definition (%r)" % r["out"]["cites"][0]["citation"])
out = one_case(vcase(*A, quote="as e.g. the U.S. Inc. said", rc=receipt("as e.g. the U.S. Inc. said")))
check(out["cites"][0]["support"]["type"] == "quotation", "a quotation with ordinary abbreviations ships")

# 14: a port is 1 to 65535
for port in ("0", "65536", "70000", "99999"):
    out = one_case(vcase(*A, url="", textUrl="https://press.example:%s/folio" % port), url="")
    check(lines_of(out, SRC) == [NOT_WEB] and out["cites"][0]["link"]["refused"] == [{"field": "textUrl", "why": "a port outside 1 to 65535"}],
          "14: port %s is refused" % port)
for port in ("1", "443", "65535"):
    out = one_case(vcase(*A, url="", textUrl="https://press.example:%s/folio" % port), url="")
    check(out["cites"][0]["link"]["kind"] == "text", "14: port %s is kept" % port)

# Linear time, tested without a clock: each pattern that could rescan a long run looks a bounded
# distance ahead, so what lies beyond the bound is left as plain text.
check(fit_of(one_case(vcase(*A, fit="x" * 100 + "@evil.example"))) == "x" * 36 + GONE,
      "an email's local part is bounded at 64 characters: the 36 before them stay as text")
check(fit_of(one_case(vcase(*A, fit="a" * 40 + "https://evil.example/x"))) == "a" * 40 + "https" + GONE,
      "a scheme is bounded at 32 characters: a longer run keeps its letters and loses '://' and what follows")
check(fit_of(one_case(vcase(*A, fit="[" + "w" * 300 + "](https://evil.example/x)"))) == "[" + "w" * 300 + "] (" + GONE + ")",
      "link words are bounded at 256 characters: longer words keep their brackets, and the link is still broken")
check(fit_of(one_case(vcase(*A, fit="[w](https://evil.example/" + "a" * 2100 + ")"))) == "[w] (" + GONE + "a" * 65 + ")",
      "a link's destination is bounded at 2,048 characters: a longer one is not read as a link, and its address is still taken out")
check(fit_of(one_case(vcase(*A, fit="[w](https://evil.example/" + "a" * 2000 + ")"))) == "w",
      "within the bound, a link to an address keeps only its words")
check(fit_of(one_case(vcase(*A, fit="see https://evil.example/" + "a" * 2100 + " now"))) == "see " + GONE + "a" * 65 + " now",
      "an address is read for 2,048 characters after its scheme: the rest is plain text, which no reader links")
check(fit_of(one_case(vcase(*A, fit="see https://evil.example/" + "a" * 2000 + " now"))) == "see " + GONE + " now",
      "within the bound, the whole address is replaced")
check(fit_of(one_case(vcase(*A, fit="<a" + " x=1" * 32 + ">t"))) == "t", "an HTML tag is read for up to 32 attributes")
check(fit_of(one_case(vcase(*A, fit="<a" + " x=1" * 33 + ">t"))) == "\\<a" + " x=1" * 33 + "\\>t",
      "past 32 attributes it is not read as a tag: its angle brackets are escaped and every character stays")
check(fit_of(one_case(vcase(*A, fit="<a title='" + "v" * 2048 + "'>t"))) == "t", "an attribute value of 2,048 characters is read")
check(fit_of(one_case(vcase(*A, fit="<a title='" + "v" * 2049 + "'>t"))) == "\\<a title='" + "v" * 2049 + "'\\>t",
      "an attribute value is read for 2,048 characters: a longer one is not a tag, and stays as escaped text")

# ---------------------------------------------------------------------------------------
print("Codex review of 3fe1ad4: free text keeps its words, addresses checked as a browser resolves them, character references")
PANDOC = shutil.which("pandoc")


def pandoc_ast(md):
    p = subprocess.run([PANDOC, "-f", "gfm", "-t", "json"], input=md, capture_output=True, text=True)
    return json.loads(p.stdout)


def pandoc_text(md):
    return subprocess.run([PANDOC, "-f", "gfm", "-t", "plain", "--wrap=none"], input=md, capture_output=True, text=True).stdout.strip()


# 2: an address is replaced by the placeholder, and only the address; the words after it stay
for txt, want in (("See https://harbor.example/brief—especially the dissent.", "See (address removed)—especially the dissent."),
                  ("See https://harbor.example/brief–cf. the dissent.", "See (address removed)–cf. the dissent."),
                  ("See https://harbor.example/brief, then the dissent.", "See (address removed), then the dissent."),
                  ("(see https://harbor.example/a_(b)) and the dissent", "(see (address removed)) and the dissent"),
                  ("at https://harbor.example/brief“the dissent”", "at (address removed)‘the dissent’"),
                  ("write clerk@harbor.example—or the dissent", "write (address removed)—or the dissent"),
                  ("see <https://harbor.example/brief> and the dissent", "see (address removed) and the dissent")):
    out = one_case(vcase(*A, fit=txt))
    check(fit_of(out) == want and not linkable_outside_links(out), "2: %r -> %r (%r)" % (txt, want, fit_of(out)))
# 2: '<' and '>' that do not make an HTML tag are text: escaped, every character kept
for txt in ("Applies where x<y/2 and z>10.", "a<b and c>d", "if 3 < 4 and 5 > 2", "<<rule>>", "the <Erie doctrine> applies", "x<a"):
    out = one_case(vcase(*A, fit=txt))
    got = fit_of(out)
    check(got is not None and re.sub(r"\\([<>])", r"\1", got) == txt and not re.search(r"(?<!\\)[<>]", got),
          "2: %r keeps every character, angle brackets escaped (%r)" % (txt, got))
    if PANDOC:
        check(pandoc_text(got) == txt, "2: a Markdown reader shows %r as written (%r)" % (txt, pandoc_text(got)))
for txt, want in (('see <a href="https://evil.example/h">the dissent</a> now', "see the dissent now"), ("x <b>bold</b> <br/> y", "x bold y"),
                  ("<span class='c' id=n>kept</span>", "kept")):
    check(fit_of(one_case(vcase(*A, fit=txt))) == want, "2: a real HTML tag is taken out: %r -> %r" % (txt, want))
QLT = "the rule applies where x<y and z>w"
out = one_case(vcase(*A, quote=QLT, rc=receipt(QLT)))
check(out["cites"][0]["support"] == {"type": "quotation", "text": QLT} and "(“the rule applies where x\\<y and z\\>w”)" in out["entry"],
      "2: a quotation's angle brackets are escaped in the entry; the quotation itself is unchanged")

# 3: the address is checked, and printed, as the platform's URL parser resolves it
for raw, why in (("https://courtlistener.com/other/../api/rest/v3/", "the CourtListener API, not a page"),
                 ("https://www.courtlistener.com/x/%2e%2e/api/rest/v4/search/", "the CourtListener API, not a page"),
                 ("https://www.courtlistener.com/opinion/./../api/", "the CourtListener API, not a page"),
                 ("https://www.google.com/books/../search?q=alpha", "a page of search results")):
    out = one_case(vcase(*A, url="", textUrl=raw), url="")
    lk = out["cites"][0]["link"]
    check(lk["kind"] == "none" and lk["refused"] == [{"field": "textUrl", "why": why}] and "courtlistener.com/" not in out["entry"].replace("courtlistener.com/api", ""),
          "3: %r is refused: %s (%s)" % (raw, why, lk))
for raw, want in (("https://Archive.Example/a/./b/../c?x=1#f", "https://archive.example/a/c?x=1#f"),
                  ("https://archive.example:443/a/%2E%2E/b", "https://archive.example/b"),
                  ("https://www.courtlistener.com/api-docs/../opinion/1/x/", "https://www.courtlistener.com/opinion/1/x/")):
    out = one_case(vcase(*A, url="", textUrl=raw), url="")
    check(out["cites"][0]["link"]["kind"] == "text" and out["cites"][0]["url"] == want, "3: %r is printed normalised: %s (%s)" % (raw, want, out["cites"][0]["url"]))

# 4: character references are decoded once before the checks; the reader recovers the address
for raw, want in (("https://archive.example/doc?c=1&amp;tab=2", "https://archive.example/doc?c=1&tab=2"),
                  ("https://archive.example/doc?c=1&#38;tab=2&#x26;d=3", "https://archive.example/doc?c=1&tab=2&d=3"),
                  ("https://archive.example/doc?c=1&tab=2", "https://archive.example/doc?c=1&tab=2"),
                  ("https://archive.example/a&#47;b?q=(1)", "https://archive.example/a/b?q=%281%29")):
    out = one_case(vcase(*A, url="", textUrl=raw), url="")
    c0 = out["cites"][0]
    src = lines_of(out, SRC)[0]
    check(c0["link"]["kind"] == "text" and c0["link"]["url"] == want and "&amp;" not in src, "4: %r -> %s (%s)" % (raw, want, c0["link"]["url"]))
    check(src.count("\\&") == want.count("&") and src.count("&") == want.count("&"),
          "4: each '&' in the destination is written '\\&', so no reader can decode a reference there (%s)" % src)
    if PANDOC:
        ast = pandoc_ast(src[len(SRC):])
        dest = ast["blocks"][0]["c"][0]["c"][2][0]
        check(dest == c0["link"]["url"], "4: Pandoc's parsed destination equals cites[].link.url (%r)" % dest)
for raw, why in (("https://archive.example/doc?a=&lt;b&gt;", "a character that would break a Markdown link"),
                 ("https://archive.example/doc&#32;x", "white space or a control character"),
                 ("https://archive.example/doc?c=1&amp;amp;tab=2", "an HTML character reference left after decoding once"),
                 ("https://archive.example/doc?c=&copy;", "an HTML character reference left after decoding once"),
                 ("https://user&#64;archive.example/doc", "a user name or password in the address")):
    out = one_case(vcase(*A, url="", textUrl=raw), url="")
    check(out["cites"][0]["link"]["refused"] == [{"field": "textUrl", "why": why}], "4: %r is refused: %s (%s)" % (raw, why, out["cites"][0]["link"]["refused"]))
if not PANDOC:
    print("  (pandoc is not installed: the Markdown reader checks were skipped)")

# ---------------------------------------------------------------------------------------
print("Codex review 4 (2026-12-12): compare before cleaning, literal identifiers, decoded checks, words kept, the source's own cite, journal names, bounds")
BUL = "Harbor Commission, Guidance Bulletin"
CIT_ADDR = SRC + "[harbor.example](https://harbor.example/final) (the address given in the citation verified; no usable address was returned for the text this run read)"


def one_other(searched, cited, cand_url, **kw):
    ov = {"exists": True, "kind": "other", "citationText": cited, "opened": True, "pincite": "4", "pinciteSeen": True,
          "supports": "squarely", "paraphrase": "reporting the rule", "fit": "bulletin", "basis": "opened", "opinionPart": "n/a"}
    ov.update(kw)
    return run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(searched, kind="other", url=cand_url)]},
                "verify": {searched: ov}})["out"]


# 1. The citation verified is compared as the agent wrote it, before its address is taken out; an
# address in it is itself a candidate for the link, ahead of the search address.
out = one_other(BUL, BUL + ", https://harbor.example/final", "https://harbor.example/draft")
check(lines_of(out, SRC) == [CIT_ADDR] and out["cites"][0]["link"]["kind"] == "record" and "/draft" not in out["entry"],
      "R4-1: the bulletin verified at /final takes /final from its own citation, never the search's /draft (%s)" % lines_of(out, SRC))
check(out["cites"][0]["citation"] == BUL, "R4-1: the citation line still loses the address")
out = one_other(BUL, BUL + ", ftp://harbor.example/final", "https://harbor.example/draft")
lk = out["cites"][0]["link"]
check(lk["kind"] == "none" and "/draft" not in out["entry"] and {"field": "candidate url", "why": "a search result for a citation that does not match the one verified"} in lk["refused"],
      "R4-1: an address in the citation verified that is not a web address still keeps the search address out (%s)" % lk)
out = one_other(BUL, BUL + ", https://harbor.example/a, https://harbor.example/b", "https://harbor.example/a")
check(out["cites"][0]["link"]["kind"] == "none" and "harbor.example/" not in out["entry"] and out["cites"][0]["link"]["reason"] == "two_addresses"
      and lines_of(out, SRC) == [SRC + "no link. The citation verified holds more than one address, so none was chosen."],
      "R4-1: two different addresses in the citation verified: neither is taken, nor the search address, and the entry says why")
out = one_other(BUL, "<b>Harbor Commission</b>, Guidance Bulletin", "https://harbor.example/draft")
check(out["cites"][0]["link"]["kind"] == "none" and out["cites"][0]["link"]["reason"] == "other_citation",
      "R4-1: an HTML tag the cleaning took out of the citation verified also keeps the search address out")
out = one_other(BUL + " [2023]", BUL + " \\[2023\\]", "https://harbor.example/draft")
check(out["cites"][0]["link"]["kind"] == "none", "R4-1: so do backslashes the cleaning undid")
out = one_other(BUL + " x<y", BUL + " x<y", "https://harbor.example/draft")
check(out["cites"][0]["link"]["kind"] == "search", "R4-1: the citations as written, the same string: the search address")
out = one_other(BUL + ", https://harbor.example/draft", BUL + ", https://harbor.example/draft", "https://harbor.example/draft")
check(out["cites"][0]["link"]["kind"] == "record" and out["cites"][0]["url"] == "https://harbor.example/draft",
      "R4-1: an address in both citations, the same: taken from the citation verified")
out = one_other(BUL, BUL + ", https://harbor.example/final", "https://harbor.example/draft", textUrl="https://harbor.example/text")
check(out["cites"][0]["link"]["kind"] == "text" and out["cites"][0]["url"] == "https://harbor.example/text",
      "R4-1: the text read still comes before an address in the citation")
out = one_other(BUL, "[Harbor Commission, Guidance Bulletin](https://harbor.example/final)", "https://harbor.example/draft")
check(lines_of(out, SRC) == [CIT_ADDR], "R4-1: a Markdown link in the citation verified gives its address (%s)" % lines_of(out, SRC))
out = one_case(vcase("Alpha v. Beta https://harbor.example/final", "485 U.S. 58", "1988", opened=False, url=""), url="https://example.org/alpha")
check(out["cites"][0]["url"] == "https://harbor.example/final" and "example.org/alpha" not in out["entry"],
      "R4-1: in a case's fields too")

# 2. Only real emphasis is ignored: an underscore or asterisk inside a word is a literal character.
for searched, cited, kind in (("Arbor Code AB_12", "Arbor Code AB12", "none"), ("Arbor Code AB*12", "Arbor Code AB12", "none"),
                              ("Arbor Code AB12", "Arbor Code AB_12", "none"), ("Arbor Code AB_12", "Arbor Code AB_12", "search"),
                              ("Arbor Code AB**12", "Arbor Code AB*12", "none"), ("Arbor Code AB__12", "Arbor Code AB_12", "none"),
                              ("*Arbor Code AB12*", "Arbor Code AB12", "search"), ("_Arbor Code_ AB12", "Arbor Code AB12", "search"),
                              ("**Arbor Code** AB_12.", "arbor code ab_12", "search"), ("Arbor *Code AB_12*", "Arbor Code AB_12", "search")):
    out = one_other(searched, cited, "https://agency.example/ab")
    check(out["cites"][0]["link"]["kind"] == kind, "R4-2: %r searched, %r verified -> %s (%s)" % (searched, cited, kind, out["cites"][0]["link"]["kind"]))
for cit, ti, kind in (("Lena Arbor, Harbor Rules AB_12 (2d ed. 2010)", "Harbor Rules AB12", "none"),
                      ("Lena Arbor, Harbor Rules AB12 (2d ed. 2010)", "Harbor Rules AB_12", "none"),
                      ("Lena Arbor, Harbor Rules AB_12 (2d ed. 2010)", "Harbor Rules AB 12", "none"),
                      ("Lena Arbor, Harbor Rules AB_12 (2d ed. 2010)", "Harbor Rules AB_12", "search"),
                      ("Lena Arbor, _Harbor Rules_ (2d ed. 2010)", "Harbor Rules", "search"),
                      ("Lena Arbor, **Harbor Rules** (2d ed. 2010)", "Harbor Rules", "search")):
    out = one_book(cit, "Lena Arbor", ti, "2010")
    check(out["cites"][0]["link"]["kind"] == kind, "R4-2: book match, %r against title %r -> %s" % (cit, ti, kind))

# 3. The exclusions are applied after percent-escapes of unreserved characters are decoded.
for doi in ("10.1234/%2e%2e/other-record", "10.1234/%2E%2E/other-record", "10.1234/a/%2e%2e/%2e%2e/x", "10.1234/%2e/a", "10.1234/.%2e/x"):
    out = one_article(opened=False, url="", doi=doi)
    check(lines_of(out, SRC) == [NOT_WEB] and "doi.org" not in out["entry"], "R4-3: an encoded dot segment in a DOI is refused: %s" % doi)
for doi, want in (("10.1234/abc%2Fdef", "https://doi.org/10.1234/abc%2Fdef"), ("10.1234/a.b..c", "https://doi.org/10.1234/a.b..c")):
    out = one_article(opened=False, url="", doi=doi)
    check(out["cites"][0]["url"] == want, "R4-3: a DOI with no dot segment is kept: %s (%s)" % (doi, out["cites"][0]["url"]))
for page in ("https://www.courtlistener.com/?type=o&%71=Fern", "https://www.courtlistener.com/?%71=Fern",
             "https://www.google.com/%73earch?q=x", "https://www.google.com/%73%65arch?q=x", "https://papers.ssrn.com/sol3/%72esults.cfm?x=1",
             "https://scholar.google.com/%73cholar?q=x"):
    out = one_case(vcase(*A, opened=False, url=""), url=page)
    check(lines_of(out, SRC) == [SEARCH_PAGE], "R4-3: a search-results page with an encoded letter is refused: %s (%s)" % (page, lines_of(out, SRC)))
for api in ("https://www.courtlistener.com/%61pi/rest/v4/clusters/1/", "https://www.courtlistener.com/%41PI/rest/"):
    out = one_case(vcase(*A, url="", textUrl=api), url="")
    check(lines_of(out, SRC) == [NOT_WEB], "R4-3: the CourtListener API with an encoded letter is refused: %s" % api)
for fine in ("https://www.courtlistener.com/?type=o&qq=Fern", "https://www.courtlistener.com/opinion/1/%61lpha/", "https://example.org/a%2Fb?q=1"):
    out = one_case(vcase(*A, opened=False, url=""), url=fine)
    check(out["cites"][0]["link"]["kind"] == "search", "R4-3: not refused: %s" % fine)

# 4. Only the address goes: a parenthesis holding prose is not a link destination, and an ASCII
# double hyphen ends an address as the em dash does.
for txt, want in (("The holding [applies](even after the stay; see https://clerk.example/order) on appeal.",
                   "The holding [applies] (even after the stay; see (address removed)) on appeal."),
                  ('see [the order](https://clerk.example/order "the stay order") now', "see [the order] ((address removed) 'the stay order') now"),
                  ("see [the order]( https://clerk.example/order ) now", "see the order now"),
                  ("See https://harbor.example/brief--especially the dissent.", "See (address removed)--especially the dissent."),
                  ("See https://harbor.example/brief---especially the dissent.", "See (address removed)---especially the dissent."),
                  ("see https://xn--bcher-kva.example/a now", "see (address removed) now"),
                  ("see https://xn--bcher-kva.example now", "see (address removed) now"),
                  ("see //note here, and 1990//1991", "see //note here, and 1990//1991"),
                  ("see www.a--b.example/x--the note", "see (address removed)--the note"),
                  ("see //a--b.example/x--the note", "see (address removed)--the note"),
                  ("see https://harbor.example/a-b-c now", "see (address removed) now"),
                  ("write mailto:clerk@harbor.example--the clerk", "write (address removed)--the clerk")):
    out = one_case(vcase(*A, fit=txt))
    check(fit_of(out) == want and not linkable_outside_links(out), "R4-4: %r -> %r (%r)" % (txt, want, fit_of(out)))

# 5. A sentence giving the source's own citation is kept; one citing another authority still goes,
# and a bare restatement of the citation, saying nothing about the source, goes.
for txt, want in (("The panel at 485 U.S. 58 expressly reserved review of harbor permits. Its discussion concerns private claims.",
                   "The panel at 485 U.S. 58 expressly reserved review of harbor permits. Its discussion concerns private claims."),
                  ("Alpha v. Beta, 485 U.S. 58, 62, holds the rule narrowly.", "Alpha v. Beta, 485 U.S. 58, 62, holds the rule narrowly."),
                  ("The panel at 485 U.S. 58 followed Omega v. Psi, 999 U.S. 1 (2020). Its discussion concerns private claims.",
                   "Its discussion concerns private claims."),
                  ("Alpha v. Beta, 485 U.S. 58 (1988). Canonical cite.", "Canonical cite."),
                  ("Alpha v. Beta, 485 U.S. 58, 62 (1988). Canonical cite.", "Canonical cite."),
                  ("485 U.S. 58. Canonical cite.", "Canonical cite."),
                  ("Canonical cite. Followed in Omega v. Psi, 999 U.S. 1 (2020).", "Canonical cite.")):
    out = one_case(vcase(*A, fit=txt))
    check(fit_of(out) == want, "R4-5: %r -> %r (%r)" % (txt, want, fit_of(out)))
    ok, stray = entry_matches_cites(out)
    check(ok, "R4-5: and the entry holds no other reporter citation (%s)" % stray)
out = one_case(vcase(*A, paraphrase="holding, at 485 U.S. 58, that the rule applies", treatment="485 U.S. 58 has not been limited in the probe."))
check("(holding, at 485 U.S. 58, that the rule applies)." in out["entry"] and "Treatment: 485 U.S. 58 has not been limited in the probe." in out["entry"],
      "R4-5: the parenthetical and the treatment keep the source's own cite too")
out = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(ART, kind="article")]},
           "verify": {ART: varticle("Avery Cole & Robin Hart", "Synthetic Title of the Article", "12", "Example L. Rev.", "100", "1990",
                                    fit="At 12 Example L. Rev. 100 the authors concede the point. Compare 13 Other L. Rev. 5.")}})["out"]
check(fit_of(out) == "At 12 Example L. Rev. 100 the authors concede the point.", "R4-5: an article's own cite is kept, another journal's is not (%r)" % fit_of(out))

# 6. An article or note whose journal is spelled out on one side and abbreviated on the other.
SEARCH_JOURNAL = SRC + "[repo.example.edu](https://repo.example.edu/cand) (the address a search gave, matched with the journal name abbreviated on one side; this run did not open it)"


def one_journal(searched, journal, kind="article", authors="Lena Arbor", title="River Rights", vol="12", first="100", year="2001"):
    c = cand(searched, kind=kind, url="https://repo.example.edu/cand")
    v = varticle(authors, title, vol, journal, first, year, kind=kind, opened=False, url="")
    return run({"args": args(authorityType="scholarship"), "search": {"scholarship": [c]}, "verify": {searched: v}})["out"]


for searched, journal in (("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001)", "Harbor L. Rev."),
                          ("Lena Arbor, *River Rights*, 12 Harbor L. Rev. 100 (2001)", "Harbor Law Review"),
                          ("Lena Arbor, River Rights, 12 Yale Law Journal 100 (2001)", "Yale L.J."),
                          ("Lena Arbor, River Rights, 12 Journal of Legal Studies 100 (2001)", "J. Legal Stud."),
                          ("Lena Arbor, River Rights, 12 University of Chicago Law Review 100 (2001)", "U. Chi. L. Rev."),
                          ("Lena Arbor, River Rights, 12 Harvard Law Review 100 (2001)", "Harv. L. Rev."),
                          ("Lena Arbor, River Rights, 12 Journal of Law and Economics 100 (2001)", "J.L. & Econ."),
                          ("Lena Arbor, River Rights, 12 International Journal of Constitutional Law 100 (2001)", "Int’l J. Const. L."),
                          ("Lena Arbor, River Rights, 12 Criminal Law Quarterly 100 (2001)", "Crim. L.Q."),
                          ("Lena Arbor, River Rights, 12 Yale Law & Policy Review 100 (2001)", "Yale L. & Pol'y Rev."),
                          ("Lena Arbor, River Rights, 12 Southern California Law Review 100 (2001).", "S. Cal. L. Rev."),
                          ("Lena Arbor, River Rights, 12 New York University Law Review 100 (2001)", "N.Y.U. L. Rev."),
                          ("Lena Arbor, River Rights, 12 Harbor Univ. L. Rev. 100 (2001)", "Harbor University Law Review")):
    out = one_journal(searched, journal)
    check(out["cites"][0]["link"]["kind"] == "search" and lines_of(out, SRC) == [SEARCH_JOURNAL],
          "R4-6: %r searched, journal %r verified: the search address, said so (%s)" % (searched, journal, lines_of(out, SRC)))
out = one_journal("Note, River Rights, 12 Harbor Law Review 100 (2001)", "Harbor L. Rev.", kind="note", authors="")
check(out["cites"][0]["link"]["kind"] == "search" and lines_of(out, SRC) == [SEARCH_JOURNAL], "R4-6: a note too")
out = one_journal("Lena Arbor, River Rights, 12 Harbor L. Rev. 100 (2001)", "Harbor L. Rev.")
check(lines_of(out, SRC) == [SRC + "[repo.example.edu](https://repo.example.edu/cand) (the address a search gave; this run did not open it)"],
      "R4-6: the same journal spelled the same way is the plain exact match")
for searched, journal, kw, why in (
        ("Lena Arbor, River Rights, 12 Harbor Law Journal 100 (2001)", "Harbor L. Rev.", {}, "another journal"),
        ("Lena Arbor, River Rights, 12 Harbor Review 100 (2001)", "Harbor L. Rev.", {}, "a word missing"),
        ("Lena Arbor, River Rights, 12 Harbor Law Review Online 100 (2001)", "Harbor L. Rev.", {}, "a word added"),
        ("Lena Arbor, River Rights, 12 Harbour Law Review 100 (2001)", "Harbor L. Rev.", {}, "another word, not an abbreviation"),
        ("Lena Arbor, River Rights, 12 Harbor Lawyer Review 100 (2001)", "Harbor L. Rev.", {}, "L. is not Lawyer"),
        ("Lena Arbor, River Rights, 12 Harbor Legal Review 100 (2001)", "Harbor L. Rev.", {}, "L. is not Legal"),
        ("Lena Arbor, River Rights, 12 Law Harbor Review 100 (2001)", "Harbor L. Rev.", {}, "the words in another order"),
        ("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001)", "Harbor L. Rev.", {"vol": "13"}, "another volume"),
        ("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001)", "Harbor L. Rev.", {"first": "101"}, "another first page"),
        ("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001)", "Harbor L. Rev.", {"year": "2002"}, "another year"),
        ("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001)", "Harbor L. Rev.", {"title": "River Wrongs"}, "another title"),
        ("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001)", "Harbor L. Rev.", {"authors": "Mira Vale"}, "another author"),
        ("Lena Arbor, River Rights, 12 Harbor Law Review 100, 105 (2001)", "Harbor L. Rev.", {}, "a pincite searched"),
        ("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001) (arguing x)", "Harbor L. Rev.", {}, "a parenthetical after the date"),
        ("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001)", "Harbor L. Rev. 7", {}, "a number in the verified journal"),
        ("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001)", "", {}, "no journal verified"),
        ("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001)", "Harbor L.", {}, "the verified journal shorter"),
        ("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001)", "of the", {}, "a verified journal of dropped words only"),
        ("Lena Arbor, River Rights, 12 The 100 (2001)", "Of the", {}, "both journals of dropped words only"),
        ("Lena Arbor, River Rights, 12 Harbor Law 100 (2001)", "Harbor L. Rev.", {}, "the searched journal shorter"),
        ("Lena Arbor, River Rights, 12 L.J. 100 (2001)", "Lawyer's Journal", {}, "L. against a word it does not abbreviate"),
        ("Lena Arbor, River Rights, 12 " + "Harbor Law Review " * 60 + "100 (2001)", "Harbor L. Rev. " * 60, {}, "a searched citation over 1,000 characters")):
    out = one_journal(searched, journal, **kw)
    lk = out["cites"][0]["link"] if out["cites"] else {"kind": "dropped", "reason": "other_citation"}
    check(lk["kind"] in ("none", "dropped") and lk["reason"] == "other_citation", "R4-6: journal names, %s: no link (%s)" % (why, lk["kind"]))
out = one_book("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001)", "Lena Arbor", "River Rights", "2001")
check(out["cites"][0]["link"]["kind"] == "none", "R4-6: the journal rule is not used for a book")
out = one_other("Lena Arbor, River Rights, 12 Harbor Law Review 100 (2001)", "Lena Arbor, River Rights, 12 Harbor L. Rev. 100 (2001)", "https://repo.example.edu/cand")
check(out["cites"][0]["link"]["kind"] == "none", "R4-6: nor for an 'other' source")

# 7. Every address form is read for at most 2,048 characters after its marker (the scheme and
# '://', a bare '://', '//', 'www.', a named scheme's ':', an email's '@'); the rest stays as text.
LBL = "ab." * 1000 + "z"   # 3,001 characters of host labels
for kept, marker, why in (("", "https://", "a scheme address"), ("x ", "://", "a bare ://"), ("x ", "//", "a protocol-relative address"),
                          ("", "www.", "a www. address"), ("", "mailto:", "a named scheme")):
    out = one_case(vcase(*A, fit="see " + kept + marker + LBL + " now"))
    got = fit_of(out) or ""
    want = "see " + kept + GONE + LBL[2048:] + " now"
    check(got == want and not linkable_outside_links(out), "R4-7: %s is read for 2,048 characters after %r, the rest left as text (%d characters read)"
          % (why, marker, len(LBL) - (len(got) - len("see " + kept + GONE + " now"))))
DOM = ("a" * 63 + ".") * 40 + "z"    # 40 labels of 63 characters
out = one_case(vcase(*A, fit="write x@" + DOM + " now"))
check(fit_of(out) == "write " + GONE + DOM[2047:] + " now" and not linkable_outside_links(out),
      "R4-7: an email's domain is read for at most 32 labels, 2,047 characters after its '@' (%r)" % (fit_of(out) or "")[:40])
out = one_case(vcase(*A, fit="write x@" + "ab." * 600 + "z now"))
check(fit_of(out) == "write " + GONE + ("ab." * 600 + "z")[95:] + " now", "R4-7: so 600 short labels are read only to the 32nd")
txt = "see //" + "harbor." * 80 + "example/a now"
got = fit_of(one_case(vcase(*A, fit=txt))) or ""
check(got == "see " + GONE + " now", "R4-7: Codex's 80-label protocol-relative address (%d characters) is within the bound and removed" % len("harbor." * 80 + "example/a"))
txt = "see //" + "harbor." * 400 + "example/a now"
got = fit_of(one_case(vcase(*A, fit=txt))) or ""
check(got == "see " + GONE + ("harbor." * 400 + "example/a")[2048:] + " now",
      "R4-7: a 400-label one is read for 2,048 characters after '//' and no further (%r)" % got[:60])

# ---------------------------------------------------------------------------------------
print("Codex review 5 (2026-12-12): the source is the first citation, subsection case, editions, double hyphens, journal small words, breadth")


def cited_addr(url):
    host = re.match(r"https?://([^/]+)", url).group(1)
    return SRC + "[%s](%s) (the address given in the citation verified; no usable address was returned for the text this run read)" % (host, url)


# 1. The verified source is the first citation. Subsequent history (aff'd, rev'd, cert. denied ...)
# and a quoting or citing parenthetical name other authorities: an address there is not the
# source's, and a sentence citing them by reporter is not about the source's own citation.
HIST_CASE = ("Alder v. Reed", "411 F.3d 40", "9th Cir. 2005")
HIST_SEARCH = "Alder v. Reed, 411 F.3d 40 (9th Cir. 2005)"


def hist_case(history, cand_url="", **kw):
    v = vcase(*HIST_CASE, opened=False, url="", subsequentHistory=history)
    v.update(kw)
    return run({"args": args(authorityType="cases"), "search": {"cases": [cand(HIST_SEARCH, url=cand_url)]},
                "verify": {HIST_SEARCH: v}})["out"]


out = hist_case("aff'd, [503 U.S. 70](https://court.example/affirmance) (2007)")
check(out["cites"][0]["link"]["kind"] == "none" and "court.example" not in out["entry"],
      "R5-1: the affirmance's address is not the lower-court opinion's record (%s)" % lines_of(out, SRC))
check(out["cites"][0]["citation"] == "*Alder v. Reed*, 411 F.3d 40 (9th Cir. 2005), aff'd, 503 U.S. 70 (2007)",
      "R5-1: the history is still printed, without its address (%s)" % out["cites"][0]["citation"])
for hist, fit, want, why in (
        ("aff'd, 503 U.S. 70 (2007)", "The Court at 503 U.S. 70 held that harbor inspections need a warrant.", None, "Codex's sentence about the affirmance"),
        ("cert. denied, 503 U.S. 70 (2007)", "Certiorari was denied at 503 U.S. 70. The panel reserved the question.", "The panel reserved the question.", "cert. denied"),
        ("rev'd, 503 U.S. 70 (2007)", "As 503 U.S. 70 explains, the rule is narrow.", None, "rev'd"),
        ("reversed on other grounds, 503 U.S. 70 (2007)", "At 503 U.S. 70 the Court disagreed.", None, "spelled out"),
        ("aff'd, 503 U.S. 70 (2007)", "The panel at 411 F.3d 40 reserved the warrant question.", "The panel at 411 F.3d 40 reserved the warrant question.",
         "a sentence about the source's own cite stays"),
        ("503 U.S. 70 (2007)", "At 503 U.S. 70 the Court agreed.", None, "the history field without a phrase is still history")):
    out = hist_case(hist, fit=fit)
    check(fit_of(out) == want, "R5-1: Fit with history %r (%s): %r (%r)" % (hist, why, want, fit_of(out)))
    check(entry_matches_cites(out)[0], "R5-1: and the entry holds no unverified reporter citation (%s)" % why)
out = one_case(vcase("Cedar v. Elm", "485 U.S. 58, 108 S. Ct. 883", "1988", fit="The opinion at 108 S. Ct. 883 reserved the point."))
check(fit_of(out) == "The opinion at 108 S. Ct. 883 reserved the point.", "R5-1: a parallel cite is the source's own (%r)" % fit_of(out))
out = one_other("Harbor Bulletin 4 (2020)", "Harbor Bulletin 4 (2020) (quoting Alder v. Reed, 411 F.3d 40 (2005))", "",
                fit="At 411 F.3d 40 the court held otherwise. The bulletin is short.")
check(fit_of(out) == "The bulletin is short.", "R5-1: a cite inside a quoting parenthetical is not the source's own (%r)" % fit_of(out))
# addresses after a history phrase or inside a quoting/citing parenthetical, in an 'other' source's citation
for cited, want, why in (
        ("Tidal Rule, 85 Fed. Reg. 100 (2020), vacated, Alder v. Reed, https://court.example/vacatur", None, "vacated"),
        ("Alder v. Reed, No. 3:20-cv-1 (D. Or. 2021), aff’d, https://court.example/aff", None, "aff’d with a typographic apostrophe"),
        ("Alder v. Reed, No. 3:20-cv-1 (D. Or. 2021); Cert. Denied, https://court.example/cert", None, "Cert. Denied, capitalised, after a semicolon"),
        ("Alder v. Reed, No. 3:20-cv-1 (D. Or. 2021), overruled by https://court.example/later", None, "overruled by"),
        ("Harbor Act § 4 (2020), superseded by statute, https://code.example/new", None, "superseded by statute"),
        ("Harbor Act § 4 (2020), repealed by https://code.example/repeal", None, "repealed by"),
        ("Alder v. Reed, No. 3:20-cv-1 (D. Or. 2021), on reh’g, https://court.example/reh", None, "on reh’g"),
        ("Alder v. Reed, No. 3:20-cv-1 (D. Or. 2021) certiorari denied https://court.example/cert", None, "certiorari denied after the parenthesis"),
        ("Harbor Bulletin 4 (2020) (quoting https://court.example/other)", None, "a quoting parenthetical"),
        ("Harbor Bulletin 4 (2020) (citing [Alder](https://court.example/alder))", None, "a citing parenthetical with a link"),
        ("Harbor Bulletin 4 (2020) (cited in https://court.example/other (2021))", None, "a cited-in parenthetical with a nested date"),
        ("Harbor Bulletin 4 (2020) (quoting Alder v. Reed (2005), https://court.example/other)", None, "an address after a nested parenthesis"),
        ("Alder v. Reed, https://court.example/alder, aff'd, https://court.example/aff", "https://court.example/alder", "the source's address before the history"),
        ("Harbor Bulletin, https://harbor.example/b (quoting https://court.example/other)", "https://harbor.example/b", "the source's address before a quoting parenthetical"),
        ("Harbor Bulletin (available at https://harbor.example/b)", "https://harbor.example/b", "an 'available at' parenthetical is the source's")):
    out = one_other("Harbor Bulletin", cited, "")
    lk = out["cites"][0]["link"]
    ok = (lk["kind"] == "none" and "court.example" not in out["entry"] and "code.example" not in out["entry"]) if want is None \
        else (lk["kind"] == "record" and lk["url"] == want and lines_of(out, SRC) == [cited_addr(want)])
    check(ok, "R5-1: %s: %s (%s)" % (why, want or "no link", lk.get("url") or lk.get("reason")))
out = hist_case("[503 U.S. 70](https://court.example/affirmance) (2007)")
check(out["cites"][0]["link"]["kind"] == "none" and "court.example" not in out["entry"],
      "R5-1: an address in the history field is never the source's, phrase or none")
out = hist_case("rev'd, https://court.example/rev", recordUrl="https://www.courtlistener.com/opinion/9/alder-v-reed/")
check(out["cites"][0]["url"] == "https://www.courtlistener.com/opinion/9/alder-v-reed/", "R5-1: a record address still wins over the history")
# an article's title may hold such a word: the scholarship citation is not cut
out = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand("Lena Vale, Vacated Judgments, 12 Harbor L. Rev. 100 (2001)", kind="article",
           url="https://repo.example.edu/cand")]}, "verify": {"Lena Vale, Vacated Judgments, 12 Harbor L. Rev. 100 (2001)": varticle(
               "Lena Vale", "Vacated Judgments", "12", "Harbor L. Rev.", "100", "2001", opened=False, url="", fit="At 12 Harbor L. Rev. 100 the author concedes.")}})["out"]
check(out["cites"][0]["link"]["kind"] == "search" and fit_of(out) == "At 12 Harbor L. Rev. 100 the author concedes.",
      "R5-1: an article titled 'Vacated Judgments' keeps its own cite and its search address (%r)" % fit_of(out))

# 2. Subsection identifiers keep their letter case: (A) is not (a), (I) is not (i). Everything
# else folds: the code's name, a reporter abbreviation, the section number itself.
for searched, verified, kind in (
        ("Tidal Access Act § 4(A) (2020)", "Tidal Access Act § 4(a) (2020)", "none"),
        ("Tidal Access Act § 4(a)(1)(A) (2020)", "Tidal Access Act § 4(a)(1)(a) (2020)", "none"),
        ("26 U.S.C. § 1(a)(1)(A)(i)(I)", "26 U.S.C. § 1(a)(1)(A)(i)(i)", "none"),
        ("Tidal Access Act § 4(a)(ii) (2020)", "Tidal Access Act § 4(a)(II) (2020)", "none"),
        ("Fed. R. Civ. P. 12(B)(6)", "Fed. R. Civ. P. 12(b)(6)", "none"),
        ("Tidal Access Act sec. 4(A)", "Tidal Access Act sec. 4(a)", "none"),
        ("Tidal Access Act §§ 4(a)-(B)", "Tidal Access Act §§ 4(a)-(b)", "none"),
        ("Tidal Access Act § 4 (A)", "Tidal Access Act § 4 (a)", "none"),
        ("Tidal Access Act § 1395w-4(A)", "Tidal Access Act § 1395W-4(a)", "none"),
        ("TIDAL ACCESS ACT § 4(a) (2020)", "Tidal Access Act § 4(a) (2020)", "search"),
        ("42 U.S.C. § 1983 (2018)", "42 u.s.c. § 1983 (2018)", "search"),
        ("CAL. CIV. CODE § 1714(a) (WEST 2020)", "Cal. Civ. Code § 1714(a) (West 2020)", "search"),
        ("Tidal Access Act § 4A(a)", "Tidal Access Act § 4a(a)", "search"),
        ("Fed. R. Civ. P. 12(b)(6)", "fed. r. civ. p. 12(b)(6)", "search"),
        ("Tidal Access Act § 1395W-4(a)", "tidal access act § 1395w-4(a)", "search"),
        ("Harbor Code Ch. 12, Art. III (2020)", "harbor code ch. 12, art. iii (2020)", "search")):
    out = one_other(searched, verified, "https://code.example/s4")
    check(out["cites"][0]["link"]["kind"] == kind, "R5-2: %r searched, %r verified -> %s (%s)" % (searched, verified, kind, out["cites"][0]["link"]["kind"]))

# 3. A book whose two sides each state an edition, different ones, refuses; one side only is allowed.
for cit, ed, kind, why in (
        ("Lena Vale, Harbor Practice (1st ed. 2020)", "2d ed.", "none", "Codex's first edition searched, second verified"),
        ("Lena Vale, Harbor Practice (2d ed. 2020)", "3d ed.", "none", "2d against 3d"),
        ("Lena Vale, Harbor Practice (Harbor Press, 3d ed. 2020)", "2d ed.", "none", "with a publisher"),
        ("Lena Vale, Harbor Practice (2nd ed. 2020)", "Third Edition", "none", "2nd against Third Edition"),
        ("Lena Vale, Harbor Practice (rev. ed. 2020)", "2d ed.", "none", "rev. against 2d"),
        ("Lena Vale, Harbor Practice (second edition, 2020)", "3d ed.", "none", "spelled out against 3d"),
        ("Lena Vale, Harbor Practice (2d ed. 2020)", "2d rev. ed.", "none", "2d against 2d rev."),
        ("Lena Vale, Harbor Practice (Mira Reed ed., 4th ed. 2020)", "2d ed.", "none", "an editor and another edition"),
        ("Lena Vale, Harbor Practice (2d ed. 2020)", "Centennial ed.", "none", "a verified edition that cannot be read"),
        ("Lena Vale, Harbor Practice (2020 ed.)", "2d ed.", "none", "a year's edition against 2d"),
        ("Lena Vale, Harbor Practice (Harbor Press, 2020 ed.)", "2020 ed.", "search", "the same year's edition"),
        ("Lena Vale, Harbor Practice (2020 ed.)", "", "search", "a year's edition searched only"),
        ("Lena Vale, Harbor Practice (revised ed. 2020)", "rev. ed.", "search", "revised and rev."),
        ("Lena Vale, Harbor Practice (revised ed. 2020)", "2d ed.", "none", "revised against 2d"),
        ("Lena Vale, Harbor Practice (3e éd. 2020)", "2d ed.", "none", "a French ordinal against 2d"),
        ("Lena Vale, Harbor Practice (3e éd. 2020)", "3d ed.", "search", "a French ordinal and 3d"),
        ("Lena Vale, Harbor Practice (2nd ed. 2020)", "2d ed.", "search", "2nd and 2d"),
        ("Lena Vale, Harbor Practice (Second Edition 2020)", "2d ed.", "search", "Second Edition and 2d"),
        ("Lena Vale, Harbor Practice (3rd ed. 2020)", "Third edition", "search", "3rd and Third edition"),
        ("Lena Vale, Harbor Practice (Harbor Press 2020)", "2d ed.", "search", "an edition verified only"),
        ("Lena Vale, Harbor Practice (2d ed. 2020)", "", "search", "an edition searched only"),
        ("Lena Vale, Harbor Practice (Mira Reed ed., 2020)", "3d ed.", "search", "an editor, not an edition, searched")):
    out = one_book(cit, "Lena Vale", "Harbor Practice", "2020", ed)
    check(out["cites"][0]["link"]["kind"] == kind and (kind == "search" or out["cites"][0]["link"]["reason"] == "other_citation"),
          "R5-3: editions, %s -> %s (%s)" % (why, kind, out["cites"][0]["link"]["kind"]))

# 4. A double hyphen inside an address that goes on with address characters is part of it; one
# followed by a run of letters that ends the address is prose, and the words stay. An address
# whose end is a double hyphen of that kind is never linked shorter than written.
for txt, want in (
        ("See https://court.example--only the dissent relied on it", "See (address removed)--only the dissent relied on it"),
        ("See https://court.example--Only the dissent relied on it", "See (address removed)--Only the dissent relied on it"),
        ("see https://court.example/a--only the dissent", "see (address removed)--only the dissent"),
        ("see https://court.example--only.", "see (address removed)--only."),
        ("see https://court.example--only, said the clerk", "see (address removed)--only, said the clerk"),
        ("see www.court.example--only the dissent", "see (address removed)--only the dissent"),
        ("see //court.example--only the dissent", "see (address removed)--only the dissent"),
        ("write x@court.example--only the clerk", "write (address removed)--only the clerk"),
        ("write clerk@harbor.example---only the clerk", "write (address removed)---only the clerk"),
        ("see https://xn--bcher-kva.example--only the dissent", "see (address removed)--only the dissent"),
        ("see https://rules.example/bulletins/2020--17 now", "see (address removed) now"),
        ("see https://rules.example/a--b/c now", "see (address removed) now"),
        ("see https://rules.example/a--b2 now", "see (address removed) now"),
        ("see https://rules.example/2020--17--only the dissent", "see (address removed)--only the dissent"),
        ("see https://court.example--only—the dissent", "see (address removed)--only—the dissent"),
        ("see https://court.example--élan of the dissent", "see (address removed)--élan of the dissent"),
        ("see https://court.example/a-- the dissent", "see (address removed)-- the dissent"),
        ("see https://court.example/a--, the dissent", "see (address removed)--, the dissent")):
    out = one_case(vcase(*A, fit=txt))
    check(fit_of(out) == want and not linkable_outside_links(out), "R5-4: %r -> %r (%r)" % (txt, want, fit_of(out)))
UNCLEAR = SRC + "no link. The address in the citation verified runs into the words after it, so where it ends is not certain."
for cited, want, line in (
        ("Harbor Access Rules § 4, https://rules.example/bulletins/2020--17", "https://rules.example/bulletins/2020--17", None),
        ("Harbor Access Rules § 4, https://rules.example/a--b/c", "https://rules.example/a--b/c", None),
        ("[Harbor Access Rules § 4](https://rules.example/bulletins/2020--17)", "https://rules.example/bulletins/2020--17", None),
        ("Harbor Access Rules § 4, https://rules.example/bulletins/draft--final", None, UNCLEAR),
        ("Harbor Access Rules § 4, https://rules.example/bulletins/draft--final, 2020", None, UNCLEAR),
        ("Harbor Access Rules § 4, https://court.example--only", None, UNCLEAR),
        ("Harbor Access Rules § 4, https://rules.example/a--", None, UNCLEAR)):
    out = one_other("Harbor Access Rules", cited, "https://rules.example/search-result")
    lk = out["cites"][0]["link"]
    if want:
        ok = lk["kind"] == "record" and lk["url"] == want and out["cites"][0]["citation"] == "Harbor Access Rules § 4"
    else:
        ok = lk["kind"] == "none" and lk["reason"] == "address_end_unclear" and lines_of(out, SRC) == [line] and "rules.example/" not in out["entry"] \
            and "court.example" not in out["entry"]
    check(ok, "R5-4: citation %r -> %s (%s %s; %r)" % (cited, want or "no link", lk["kind"], lk.get("url") or lk.get("reason"), out["cites"][0]["citation"]))

# 4t. One double-hyphen rule with the research memo's address scanner (legal-research.workflow.js,
# addrPart): a run of two or more hyphens ends an address only when nothing but letters (or
# nothing) and closing punctuation follow it to the address's end, and that end is uncertain, so no
# address cut there is linked and the run and the words after it stay; any other run is part of
# the address. The same rows are in legal-research's test_workflow_pipeline.py. Each row: what
# follows 'See ' in an agent's words, what is left there (X for the placeholder), and the link the
# same address gives in the citation verified (the address, or the reason there is none).
NWA = "not_web_address"
UNC = "address_end_unclear"
for written, left, link in (
        ("https://rules.example/bulletins/2020--17 now", "X now", "https://rules.example/bulletins/2020--17"),
        ("https://rules.example/v10--a1b2 now", "X now", "https://rules.example/v10--a1b2"),
        ("https://rules.example/v10--draft now", "X--draft now", UNC),
        ("https://rules.example/bulletins/draft--final now", "X--final now", UNC),
        ("https://court.example--only the dissent relied on it", "X--only the dissent relied on it", UNC),
        ("https://court.example/brief--especially the dissent", "X--especially the dissent", UNC),
        ("https://court.example/brief-- the dissent", "X-- the dissent", UNC),
        ("https://court.example/brief--, the dissent", "X--, the dissent", UNC),
        ("https://court.example/brief--.", "X--.", UNC),
        ("https://xn--bcher-kva.example/brief now", "X now", "https://xn--bcher-kva.example/brief"),
        ("https://xn--bcher-kva.example--only the dissent", "X--only the dissent", UNC),
        ("https://--harbor.example/x now", "X now", NWA),
        ("https://court.example/brief---only the dissent", "X---only the dissent", UNC),
        ("https://rules.example/2020---17 now", "X now", "https://rules.example/2020---17"),
        ("https://court.example/brief--Especially the dissent", "X--Especially the dissent", UNC),
        ("(https://rules.example/v10--draft) here", "(X--draft) here", UNC),
        ("(https://rules.example/v10--17) here", "(X) here", "https://rules.example/v10--17"),
        ("www.court.example--only the dissent", "X--only the dissent", UNC),
        ("www.rules.example/2020--17 now", "X now", NWA),
        ("https://court.example/brief--élan of the dissent", "X--élan of the dissent", UNC),
        ("https://rules.example/2020--١٧ now", "X now", "https://rules.example/2020--%D9%A1%D9%A7"),
        ("https://rules.example/2020--17--only the dissent", "X--only the dissent", UNC),
        ("https://rules.example/a--b/c now", "X now", "https://rules.example/a--b/c"),
        ("https://court.example/brief--only—the dissent", "X--only—the dissent", UNC),
        ("https://court.example/brief.--only the dissent", "X.--only the dissent", UNC)):
    out = one_case(vcase(*A, fit="See " + written))
    check(fit_of(out) == "See " + left.replace("X", GONE) and not linkable_outside_links(out),
          "R5-4t: %r in the Fit line -> %r (%r)" % (written, left, fit_of(out)))
    out = one_other("Harbor Access Rules", "Harbor Access Rules § 4, " + written, "https://rules.example/search-result")
    lk = out["cites"][0]["link"]
    got = lk["url"] if lk["kind"] == "record" else lk["reason"] if lk["kind"] == "none" else lk["kind"]
    check(got == link, "R5-4t: %r in the citation verified -> %s (%s)" % (written, link, got))

# 5. The small words of two spelled-out journal names must agree; an abbreviation may drop only
# the words it conventionally drops (a, an, at, in, of, the).
for searched, journal, kind, why in (
        ("Lena Vale, Tidal Rights, 17 Journal of Law in Society 42 (2020)", "Journal of Law and Society", "none", "Codex's 'in' for 'and'"),
        ("Lena Vale, Tidal Rights, 17 Journal for Law and Society 42 (2020)", "Journal of Law and Society", "none", "'for' for 'of'"),
        ("Lena Vale, Tidal Rights, 17 Journal of the Law and Society 42 (2020)", "Journal of Law and Society", "none", "an added 'the'"),
        ("Lena Vale, Tidal Rights, 17 Journal on Law and Society 42 (2020)", "Journal of Law and Society", "none", "'on' for 'of'"),
        ("Lena Vale, Tidal Rights, 17 Journal of Law Society 42 (2020)", "Journal of Law and Society", "none", "'and' missing"),
        ("Lena Vale, Tidal Rights, 17 J.L. Soc'y 42 (2020)", "Journal of Law and Society", "none", "an abbreviation without the '&'"),
        ("Lena Vale, Tidal Rights, 17 Harv. J. Legis. 42 (2020)", "Harvard Journal on Legislation", "none", "an abbreviation without 'on'"),
        ("Lena Vale, Tidal Rights, 17 Journal of Law & Society 42 (2020)", "Journal of Law and Society", "search", "& for and"),
        ("Lena Vale, Tidal Rights, 17 J.L. & Soc'y 42 (2020)", "Journal of Law and Society", "search", "the abbreviation drops 'of'"),
        ("Lena Vale, Tidal Rights, 17 Harv. J. on Legis. 42 (2020)", "Harvard Journal on Legislation", "search", "the abbreviation keeps 'on'"),
        ("Lena Vale, Tidal Rights, 17 Journal of Legal Studies 42 (2020)", "J. Legal Stud.", "search", "the abbreviation drops 'of'"),
        ("Lena Vale, Tidal Rights, 17 Yale J Int'l L 42 (2020)", "Yale Journal of International Law", "search", "an abbreviation written without periods")):
    out = one_journal(searched, journal, authors="Lena Vale", title="Tidal Rights", vol="17", first="42", year="2020")
    check(out["cites"][0]["link"]["kind"] == kind, "R5-5: %s -> %s (%s)" % (why, kind, out["cites"][0]["link"]["kind"]))
# Breadth: the standard abbreviations of common words in journal names.
for full, abbr in (("Penn State Law Review", "Penn St. L. Rev."), ("Administrative Law Review", "Admin. L. Rev."),
                   ("Boston University Law Review", "B.U. L. Rev."), ("Harvard Environmental Law Review", "Harv. Env't L. Rev."),
                   ("Harvard Environmental Law Review", "Harv. Envtl. L. Rev."), ("Fordham International Law Journal", "Fordham Int'l L.J."),
                   ("William & Mary Law Review", "Wm. & Mary L. Rev."), ("George Washington Law Review", "Geo. Wash. L. Rev."),
                   ("Human Rights Quarterly", "Hum. Rts. Q."), ("American Journal of Comparative Law", "Am. J. Comp. L."),
                   ("American Journal of Comparative Law", "Am. J. Compar. L."), ("Public Administration Review", "Pub. Admin. Rev."),
                   ("National Tax Journal", "Nat'l Tax J."), ("Federal Communications Law Journal", "Fed. Commc'ns L.J."),
                   ("Business Law Review", "Bus. L. Rev."), ("Journal of Environmental Law and Litigation", "J. Env't L. & Litig."),
                   ("Saint Louis University Law Journal", "St. Louis U. L.J."), ("Indiana Law Journal", "Ind. L.J."),
                   ("Social Science Research", "Soc. Sci. Rsch."), ("Journal of Empirical Legal Studies", "J. Empirical Legal Stud."),
                   ("Yale Journal on Regulation", "Yale J. on Regul."), ("Ohio State Law Journal", "Ohio St. L.J."),
                   ("Columbia Human Rights Law Review", "Colum. Hum. Rts. L. Rev."), ("Journal of Criminal Law and Criminology", "J. Crim. L. & Criminology")):
    for searched_name, verified_name in ((full, abbr), (abbr, full)):
        out = one_journal("Lena Vale, Tidal Rights, 17 %s 42 (2020)" % searched_name, verified_name, authors="Lena Vale", title="Tidal Rights",
                          vol="17", first="42", year="2020")
        check(out["cites"][0]["link"]["kind"] == "search", "R5-breadth: %r searched, %r verified -> search (%s)" % (searched_name, verified_name, out["cites"][0]["link"]["kind"]))
for searched_name, verified_name, why in (("Penn State Law Review", "Penn L. Rev.", "a word missing"), ("Pennsylvania State Law Review", "Penn St. L. Rev.", "Pennsylvania is not Penn"),
                                          ("Harbor Univ. L. Rev.", "Harbor U. L. Rev.", "two abbreviations of one word"),
                                          ("Statute Law Review", "St. L. Rev.", "St. is not Statute"),
                                          ("A.B.A. J.", "B. J.", "an initial A is not a dropped word")):
    out = one_journal("Lena Vale, Tidal Rights, 17 %s 42 (2020)" % searched_name, verified_name, authors="Lena Vale", title="Tidal Rights",
                      vol="17", first="42", year="2020")
    check(out["cites"][0]["link"]["kind"] == "none", "R5-breadth: %s: no link (%s)" % (why, out["cites"][0]["link"]["kind"]))

# 6. Ordinary results, table-driven: the review's 15 (reconstructed from its description: 9
# correct links, 2 correct refusals, 3 wrong links and 1 missed link at 682f1d1, and a Fit line
# that lost 'only') and more of the same kinds. Each row: what was searched, what was verified,
# and the one right link (None: no link is right).
U = "https://search.example/hit"
TXT_O = "https://text.example/read"


def bookv(authors, title, year, edition=""):
    return {"exists": True, "kind": "book", "authors": authors, "title": title, "year": year, "edition": edition, "opened": False,
            "pincite": "", "pinciteSeen": False, "supports": "partially", "paraphrase": "arguing that ports are public",
            "fit": "treatise", "basis": "catalogue record", "opinionPart": "n/a"}


def otherv(text, **kw):
    v = {"exists": True, "kind": "other", "citationText": text, "opened": True, "pincite": "4", "pinciteSeen": True,
         "supports": "squarely", "paraphrase": "reporting the rule", "fit": "rule", "basis": "opened", "opinionPart": "n/a"}
    v.update(kw)
    return v


def artv(journal, **kw):
    return varticle("Lena Vale", "Tidal Rights", "17", journal, "42", "2020", opened=False, url="", **kw)


def art(journal):
    return "Lena Vale, Tidal Rights, 17 %s 42 (2020)" % journal


def casev(name, rep, year, **kw):
    v = vcase(name, rep, year, opened=False, url="")
    v.update(kw)
    return v


ONLY_IN = "See https://court.example--only the dissent relied on it"
ONLY_OUT = "See (address removed)--only the dissent relied on it"
ORDINARY = [
    # the review's fifteen
    ("case, exact", "cases", "Alder v. Reed, 411 F.3d 40 (9th Cir. 2005)", "case", casev("Alder v. Reed", "411 F.3d 40", "9th Cir. 2005"), U),
    ("case, text read", "cases", "Birch v. Hazel, 412 F.3d 50 (2d Cir. 2006)", "case",
     vcase("Birch v. Hazel", "412 F.3d 50", "2d Cir. 2006", url="", textUrl=TXT_O), TXT_O),
    ("case, parallel cites; Fit with a double hyphen", "cases", "Cedar v. Elm, 485 U.S. 58, 108 S. Ct. 883 (1988)", "case",
     casev("Cedar v. Elm", "485 U.S. 58, 108 S. Ct. 883", "1988", fit=ONLY_IN), U, ONLY_OUT),
    ("article, Harvard", "scholarship", art("Harvard Law Review"), "article", artv("Harv. L. Rev."), U),
    ("article, NYU", "scholarship", art("New York University Law Review"), "article", artv("N.Y.U. L. Rev."), U),
    ("article, Penn State", "scholarship", art("Penn State Law Review"), "article", artv("Penn St. L. Rev."), U),
    ("book, publisher", "scholarship", "Lena Vale, Harbor Practice (Harbor Press 2020)", "book", bookv("Lena Vale", "Harbor Practice", "2020"), U),
    ("statute, exact", "scholarship", "Tidal Access Act § 4(a) (2020)", "other", otherv("Tidal Access Act § 4(a) (2020)"), U),
    ("article, DOI", "scholarship", art("Tidal L. Rev."), "article", artv("Harbor L. Rev.", doi="10.1234/tidal.42"), "https://doi.org/10.1234/tidal.42"),
    ("book, another author", "scholarship", "Mira Reed, Harbor Practice (2020)", "book", bookv("Lena Vale", "Harbor Practice", "2020"), None),
    ("case, another docket", "cases", "Alder v. Birch, No. 22-66 (9th Cir. 2023)", "case", casev("Alder v. Birch", "No. 22-99", "9th Cir. 2023"), None),
    ("case, affirmance's address in its history", "cases", "Alder v. Reed, 411 F.3d 40 (9th Cir. 2005)", "case",
     casev("Alder v. Reed", "411 F.3d 40", "9th Cir. 2005", subsequentHistory="aff'd, [503 U.S. 70](https://court.example/affirmance) (2007)"), None),
    ("statute, (A) for (a)", "scholarship", "Tidal Access Act § 4(A) (2020)", "other", otherv("Tidal Access Act § 4(a) (2020)"), None),
    ("book, 1st ed. for 2d ed.", "scholarship", "Lena Vale, Harbor Practice (1st ed. 2020)", "book", bookv("Lena Vale", "Harbor Practice", "2020", "2d ed."), None),
    ("web source, text read", "scholarship", "Harbor Commission, Mooring Guidance (2021)", "other",
     otherv("Harbor Commission, Mooring Guidance (2021)", textUrl=TXT_O), TXT_O),
    # more of the same kinds
    ("case, parallel cites and cert. denied, the same", "cases", "Fir v. Oak, 411 F.3d 40 (9th Cir. 2005), cert. denied, 546 U.S. 1 (2006)", "case",
     casev("Fir v. Oak", "411 F.3d 40", "9th Cir. 2005", subsequentHistory="cert. denied, 546 U.S. 1 (2006)"), U),
    ("case, record and a history address", "cases", "Fir v. Ash, 413 F.3d 7 (9th Cir. 2005)", "case",
     casev("Fir v. Ash", "413 F.3d 7", "9th Cir. 2005", subsequentHistory="rev'd, https://court.example/rev", recordUrl="https://record.example/fir"),
     "https://record.example/fir"),
    ("unreported decision, its address then the affirmance's", "scholarship", "Alder v. Reed (D. Or. 2021)", "other",
     otherv("Alder v. Reed, No. 3:20-cv-1 (D. Or. 2021), https://court.example/alder, aff’d, https://court.example/aff"), "https://court.example/alder"),
    ("statute, nested subsections, the same", "scholarship", "Tidal Access Act § 4(a)(1)(A) (2020)", "other", otherv("Tidal Access Act § 4(a)(1)(A) (2020)"), U),
    ("statute, (i) for (I)", "scholarship", "Tidal Access Act § 4(a)(i) (2020)", "other", otherv("Tidal Access Act § 4(a)(I) (2020)"), None),
    ("statute, letter case of the code", "scholarship", "42 U.S.C. § 1983 (2018)", "other", otherv("42 u.s.c. § 1983 (2018)"), U),
    ("rule, (B) for (b)", "scholarship", "Fed. R. Civ. P. 12(B)(6)", "other", otherv("Fed. R. Civ. P. 12(b)(6)"), None),
    ("state code in small capitals", "scholarship", "CAL. CIV. CODE § 1714(a) (West 2020)", "other", otherv("Cal. Civ. Code § 1714(a) (West 2020)"), U),
    ("article, J.L. & Econ.", "scholarship", art("Journal of Law and Economics"), "article", artv("J.L. & Econ."), U),
    ("article, 'in' for 'and'", "scholarship", art("Journal of Law in Society"), "article", artv("Journal of Law and Society"), None),
    ("article, Am. J. Int'l L.", "scholarship", art("American Journal of International Law"), "article", artv("Am. J. Int'l L."), U),
    ("article, Admin. L. Rev.", "scholarship", art("Administrative Law Review"), "article", artv("Admin. L. Rev."), U),
    ("article, B.U. L. Rev.", "scholarship", art("Boston University Law Review"), "article", artv("B.U. L. Rev."), U),
    ("article, Harv. J. on Legis.", "scholarship", art("Harvard Journal on Legislation"), "article", artv("Harv. J. on Legis."), U),
    ("article, Wm. & Mary L. Rev.", "scholarship", art("William & Mary Law Review"), "article", artv("Wm. & Mary L. Rev."), U),
    ("article, Geo. Wash. L. Rev.", "scholarship", art("George Washington Law Review"), "article", artv("Geo. Wash. L. Rev."), U),
    ("book, 2nd ed. and 2d ed.", "scholarship", "Lena Vale, Harbor Practice (2nd ed. 2020)", "book", bookv("Lena Vale", "Harbor Practice", "2020", "2d ed."), U),
    ("book, rev. ed. for 2d ed.", "scholarship", "Lena Vale, Harbor Practice (rev. ed. 2020)", "book", bookv("Lena Vale", "Harbor Practice", "2020", "2d ed."), None),
    ("book, an edition verified only", "scholarship", "Lena Vale, Harbor Practice (2020)", "book", bookv("Lena Vale", "Harbor Practice", "2020", "3d ed."), U),
    ("web source, a double hyphen in its path", "scholarship", "Harbor Access Rules", "other",
     otherv("Harbor Access Rules § 4, https://rules.example/bulletins/2020--17"), "https://rules.example/bulletins/2020--17"),
    ("web source, an address running into a word", "scholarship", "Harbor Bulletin", "other",
     otherv("Harbor Bulletin, https://rules.example/bulletins/draft--final"), None),
    ("web source, its address and a quoting parenthetical's", "scholarship", "Harbor Bulletin (2021)", "other",
     otherv("Harbor Bulletin (2021), https://harbor.example/b (quoting https://court.example/other)"), "https://harbor.example/b"),
    # Codex review 6's rows (2026-12-12), and the ordinary neighbours of each that must still link
    ("unreported decision, 'judgment aff'd' and the appeal's link", "scholarship", "Reed v. Lark, 2022 WL 1024 (D. Me. 2022)", "other",
     otherv("Reed v. Lark, No. 22-71, 2022 WL 1024 (D. Me. Mar. 1, 2022), judgment aff’d, [418 F.3d 30](https://court.example/appeal) (2023)",
            fit="At 418 F.3d 30 the court of appeals affirmed. The district court ruled first."), None, "The district court ruled first."),
    ("rule, a (see ...) parenthetical's link", "scholarship", "Tide Rules § 7", "other",
     otherv("Tide Rules § 7 (see [Harbor Act](https://acts.example/harbor))"), None),
    ("statute, history inside a quoting parenthetical, then its own address", "scholarship", "Harbor Act § 4", "other",
     otherv("Harbor Act § 4 (quoting Tide Code, 40 F.3d 1, aff’d, 101 U.S. 5), https://law.example/harbor"), "https://law.example/harbor"),
    ("statute, (A) through (D) for (A) through (d)", "scholarship", "Tidal Access Act § 4(A) through (D)", "other",
     otherv("Tidal Access Act § 4(A) through (d)"), None),
    ("statute, (A), (B) for (A), (b)", "scholarship", "Tidal Access Act § 4(a)(1)(A), (B)", "other", otherv("Tidal Access Act § 4(a)(1)(A), (b)"), None),
    ("statute, a space between nested identifiers", "scholarship", "Tidal Access Act § 4(a) (1) (A)", "other", otherv("Tidal Access Act § 4(a) (1) (a)"), None),
    ("book, Thirteenth Edition for 2d ed.", "scholarship", "Lena Vale, Harbor Practice (Thirteenth Edition 2020)", "book",
     bookv("Lena Vale", "Harbor Practice", "2020", "2d ed."), None),
    ("book, Anniversary ed. for 2d ed.", "scholarship", "Lena Vale, Harbor Practice (Anniversary ed. 2020)", "book",
     bookv("Lena Vale", "Harbor Practice", "2020", "2d ed."), None),
    ("book, abr. ed. for 2d ed.", "scholarship", "Lena Vale, Harbor Practice (abr. ed. 2020)", "book", bookv("Lena Vale", "Harbor Practice", "2020", "2d ed."), None),
    ("web source, Fit with an apostrophe after a double hyphen", "scholarship", "Harbor Rules (2020)", "other",
     otherv("Harbor Rules (2020)", fit="Consult https://agency.example/tide--don't rely on the dissent."), U,
     "Consult (address removed)--don't rely on the dissent."),
    ("web source, a footnote marker glued to its address", "scholarship", "Harbor Rules", "other",
     otherv("Harbor Rules, https://agency.example/rule[^1]"), "https://agency.example/rule"),
    ("article, J. of Law for Journal in Law", "scholarship", art("Harbor J. of Law"), "article", artv("Harbor Journal in Law"), None),
    ("article, J Legal Stud without periods", "scholarship", art("J Legal Stud"), "article", artv("Journal of Legal Studies"), U),
    ("statute, the same range", "scholarship", "Tidal Access Act § 4(A) through (D)", "other", otherv("Tidal Access Act § 4(A) through (D)"), U),
    ("book, the same unread edition", "scholarship", "Lena Vale, Harbor Practice (Anniversary Edition 2020)", "book",
     bookv("Lena Vale", "Harbor Practice", "2020", "Anniversary ed."), U),
    ("article, J. of Law and Journal of Law", "scholarship", art("Harbor J. of Law"), "article", artv("Harbor Journal of Law"), U),
    ("web source, its address after its date, then history", "scholarship", "Harbor Commission, Mooring Guidance (2021)", "other",
     otherv("Harbor Commission, Mooring Guidance (2021), https://harbor.example/g, rev'd, https://court.example/x"), "https://harbor.example/g"),
]
KINDS = ("correct link", "correct refusal", "wrong link", "missed link")
PARTS = (("review", 0, 15, "the fifth review's"), ("more", 15, 37, "more of the same kinds"), ("review6", 37, len(ORDINARY), "the sixth review's and their neighbours"))
tally = {p[0]: dict.fromkeys(KINDS, 0) for p in PARTS}
words_lost = {p[0]: 0 for p in PARTS}
for n, row in enumerate(ORDINARY):
    part = next(p[0] for p in PARTS if p[1] <= n < p[2])
    label, lane, searched, kind, v, want = row[:6]
    fit_want = row[6] if len(row) > 6 else None
    out = run({"args": args(authorityType=lane), "search": {lane: [cand(searched, kind=kind, url=U)]}, "verify": {searched: v}})["out"]
    got = (out["cites"][0]["link"]["url"] or None) if out["cites"] else None
    cls = ("correct link" if got == want else "wrong link") if got else ("correct refusal" if want is None else "missed link")
    tally[part][cls] += 1
    if fit_want is not None and fit_of(out) != fit_want:
        words_lost[part] += 1
    check(cls in ("correct link", "correct refusal") and (fit_want is None or fit_of(out) == fit_want),
          "ordinary result, %s: %s (%s)" % (label, cls, got))
for part, lo, hi, name in PARTS:
    print("  ordinary results (%s, %d rows): %s; Fit lines that lost a word: %d"
          % (name, hi - lo, ", ".join("%d %s" % (tally[part][k], k) for k in KINDS), words_lost[part]))
check(len(ORDINARY) >= 54 and all(tally[p]["wrong link"] == 0 and tally[p]["missed link"] == 0 and words_lost[p] == 0 for p in tally),
      "ordinary results: no wrong link, no missed link, no word lost")

# 7. Emphasis is read in one pass over each run of * or _ (Codex review 5's scaling row).
import time  # noqa: E402
t0 = time.time()
out = one_other("Vale AB" + "*" * 100000 + "12 (2020)", "Vale AB" + "*" * 100000 + "12 (2020)", "https://agency.example/ab")
dt = time.time() - t0
check(out["cites"][0]["link"]["kind"] == "search" and dt < 5, "R5-scaling: 100,000 interior asterisks are compared in one pass (%.2f s)" % dt)
# and the new scans are single passes: double hyphens, subsection identifiers, history, parentheticals
t0 = time.time()
one_case(vcase(*A, fit="see https://a.example/" + "x--y" * 500 + " now"))
long_other = "Harbor Act § " + "1(a)" * 3000 + ", " + "(quoting " * 3000 + "x" + ")" * 3000 + ", aff'd" * 3000
one_other(long_other, long_other, "https://agency.example/ab")
one_other("Harbor Act", "Harbor Act " + "a--b" * 20000, "")
dt = time.time() - t0
check(dt < 5, "R5-scaling: long runs of double hyphens, identifiers, history phrases and parentheticals are read in one pass (%.2f s)" % dt)

# ---------------------------------------------------------------------------------------
print("Codex review 6 (2026-12-12): where the source's own citation ends, identifier sequences, unread editions, apostrophes and footnote markers, journal small words")
OTHER_AUTH = SRC + "no link. The address in the citation verified comes after the source's own citation, where another authority begins, so it is not used."
UNPLACED = SRC + ("no link. The citation verified names another authority, and where the source's own citation ends could not be placed, "
                  "so no address in it is used.")

# 1. The source's own part ends at the first point after its own date parenthetical (or, with no
# date parenthetical, after its first part) where anything but a pin, a parallel cite, the
# source's own address or a closing parenthetical of the source begins. An address is the source's
# only inside that part, or when the citation holds that one address and no sign of a second
# authority. Unknown: an address after the boundary gives no link (other_authority); a citation
# with no date parenthetical whose one address lies beyond its first part, with a sign of another
# authority, gives no link (source_part_unclear). Quoting and citing parentheticals are taken out
# first, so history inside one does not hide the address after it.
for cited, want, reason, why in (
        ("Reed v. Lark, No. 22-71, 2022 WL 1024 (D. Me. Mar. 1, 2022), judgment aff’d, [418 F.3d 30](https://court.example/appeal) (2023)",
         None, "other_authority", "Codex's 'judgment aff'd'"),
        ("Tide Rules § 7 (see [Harbor Act](https://acts.example/harbor))", None, "source_part_unclear", "Codex's '(see ...)'"),
        ("Reed v. Lark, No. 22-71 (D. Me. Mar. 1, 2022), order summarily affirmed, https://court.example/appeal", None, "other_authority",
         "'order summarily affirmed'"),
        ("Reed v. Lark, No. 22-71 (D. Me. 2022), affd mem., https://court.example/appeal", None, "other_authority", "an unlisted spelling, 'affd mem.'"),
        ("Reed v. Lark, No. 22-71 (D. Me. 2022) and https://court.example/appeal", None, "other_authority", "'and' after the date"),
        ("Reed v. Lark, 2022 WL 1024 (D. Me. 2022), 418 F.3d 30 (1st Cir. 2023), https://court.example/appeal", None, "other_authority",
         "a second citation with its own date"),
        ("Tide Rules § 7 (2020) (see https://acts.example/harbor)", None, "other_authority", "a (see ...) after the date"),
        ("Tide Rules § 7 (2020) (as construed in https://court.example/c)", None, "other_authority", "an unlisted parenthetical after the date"),
        ("Tide Rules § 7 (cf. https://acts.example/harbor)", None, "source_part_unclear", "'(cf. ...)', no date"),
        ("Tide Rules § 7 (as construed in https://court.example/c)", None, "source_part_unclear", "an unlisted parenthetical, no date"),
        ("Tide Rules § 7; Harbor Act § 2, https://acts.example/harbor", None, "source_part_unclear", "a string cite after a semicolon, no date"),
        ("Tide Rules § 7, judgment aff'd, https://court.example/x", None, "source_part_unclear", "history inside a part, no date"),
        ("Tide Rules § 7, see Harbor Act, https://acts.example/harbor", None, "source_part_unclear", "a signal, no date"),
        ("Reed v. Lark, judgment aff'd, 418 F.3d 30 (2023), https://court.example/appeal", None, "source_part_unclear",
         "history before the only date parenthetical"),
        ("Tide Rules § 7 (see Harbor Act) (2020), https://acts.example/harbor", None, "source_part_unclear", "a (see ...) before the date"),
        ("Reed v. Lark, No. 22-71 (D. Me. 2022), [418 F.3d 30](https://court.example/appeal)", None, "other_authority",
         "a link whose words are a citation, after the date"),
        ("Harbor Bulletin (Draft) (2020), https://harbor.example/b", "https://harbor.example/b", "", "a descriptor parenthetical before the date"),
        ("Harbor Bulletin (2020), at 4, https://harbor.example/b", "https://harbor.example/b", "", "a pin after the date"),
        ("Reed v. Lark, 2022 WL 1024 (D. Me. 2022), 2022 U.S. Dist. LEXIS 5, https://court.example/reed", "https://court.example/reed", "",
         "a parallel cite after the date"),
        ("Harbor Bulletin (2020), [https://harbor.example/b](https://harbor.example/b)", "https://harbor.example/b", "",
         "a link whose words are its address, after the date"),
        ("Harbor Act § 4 (repealed 2021), https://law.example/harbor", "https://law.example/harbor", "", "'(repealed 2021)'"),
        ("Harbor Bulletin (Draft) (2020), https://harbor.example/b, aff'd, https://court.example/x", "https://harbor.example/b", "",
         "a descriptor parenthetical before the date, then history"),
        ("Harbor Guidance (repealed 2021) (2020), https://harbor.example/b, aff'd, https://court.example/x", "https://harbor.example/b", "",
         "the source's own closing parenthetical before the date, then history"),
        ("Tide Code, Harbor note, 40 F.3d 1, 101 U.S. 5, https://court.example/x", None, "source_part_unclear",
         "no date, two reporter citations"),
        # ordinary forms that still link
        ("Harbor Commission, Mooring Guidance (2021), https://harbor.example/g", "https://harbor.example/g", "", "an address after the date"),
        ("Harbor Commission, Mooring Guidance (2021), available at https://harbor.example/g", "https://harbor.example/g", "", "'available at'"),
        ("Harbor Commission, Mooring Guidance (2021) (available at https://harbor.example/g)", "https://harbor.example/g", "", "'(available at ...)'"),
        ("Harbor Commission, Mooring Guidance (Mar. 3, 2021), https://harbor.example/g (last visited Apr. 1, 2021)", "https://harbor.example/g", "",
         "'(last visited ...)' after the address"),
        ("Harbor Commission, Mooring Guidance, https://harbor.example/g", "https://harbor.example/g", "", "no date, one address, nothing else"),
        ("Reed v. Lark, No. 22-71, 2022 WL 1024, at *3 (D. Me. Mar. 1, 2022), https://court.example/reed", "https://court.example/reed", "",
         "a WL cite and a pin before the date"),
        ("Reed v. Lark, No. 22-71 (D. Me. Mar. 1, 2022) (unpublished), https://court.example/reed", "https://court.example/reed", "",
         "'(unpublished)' after the date"),
        ("Reed v. Lark, No. 22-71 (D. Me. Mar. 1, 2022), https://court.example/reed, judgment aff’d, [418 F.3d 30](https://court.example/appeal) (2023)",
         "https://court.example/reed", "", "its own address, then the history's"),
        ("Harbor Bulletin 4 (2020), https://harbor.example/b, see also https://acts.example/act", "https://harbor.example/b", "",
         "its own address, then a see also"),
        ("Harbor Act § 4 (quoting Tide Code, 40 F.3d 1, aff’d, 101 U.S. 5), https://law.example/harbor", "https://law.example/harbor", "",
         "Codex's minor regression: history inside a quoting parenthetical"),
        ("Harbor Act § 4 (2020) (citing Tide Code, 40 F.3d 1 (1990), rev'd, 101 U.S. 5 (1991)), https://law.example/harbor", "https://law.example/harbor", "",
         "a citing parenthetical with dated history"),
        ("Harbor Act § 4 (quoting Tide Code (1990)) (2020), https://law.example/harbor", "https://law.example/harbor", "",
         "a quoting parenthetical before the date")):
    out = one_other("Harbor Bulletin", cited, "")
    lk = out["cites"][0]["link"]
    if want is None:
        ok = lk["kind"] == "none" and lk["reason"] == reason and lines_of(out, SRC) == [OTHER_AUTH if reason == "other_authority" else UNPLACED] \
            and not re.search(r"(?:court|acts)\.example", out["entry"])
    else:
        ok = lk["kind"] == "record" and lk["url"] == want and lines_of(out, SRC) == [cited_addr(want)]
    check(ok, "R6-1: %s: %s (%s %s)" % (why, want or reason, lk["kind"], lk.get("url") or lk.get("reason")))
# a citation after the source's date with a date of its own is another authority's, in the Fit line too
out = one_other("Harbor Bulletin", "Reed v. Lark, 2022 WL 1024 (D. Me. 2022), 418 F.3d 30 (1st Cir. 2023)", "",
                fit="At 418 F.3d 30 the court of appeals affirmed. The district court ruled first.")
check(fit_of(out) == "The district court ruled first.", "R6-1: a second dated citation is not the source's own (%r)" % fit_of(out))
# a case whose free-text fields carry the history; and its own address in the name's link
out = run({"args": args(authorityType="cases"), "search": {"cases": [cand(HIST_SEARCH, url="")]}, "verify": {HIST_SEARCH: vcase(
    "Reed v. Lark", "2022 WL 1024", "D. Me. Mar. 1, 2022), judgment aff'd, [418 F.3d 30](https://court.example/appeal) (2023", opened=False, url="",
    fit="At 418 F.3d 30 the court of appeals affirmed. The district court ruled first.")}})["out"]
check(out["cites"][0]["link"]["reason"] == "other_authority" and fit_of(out) == "The district court ruled first." and entry_matches_cites(out)[0],
      "R6-1: a case with the history in its court field: no link, and no sentence about the appeal (%s; %r)" % (out["cites"][0]["link"]["reason"], fit_of(out)))
out = run({"args": args(authorityType="cases"), "search": {"cases": [cand(HIST_SEARCH, url="")]}, "verify": {HIST_SEARCH: vcase(
    "[Reed v. Lark](https://court.example/reed)", "2022 WL 1024", "D. Me. 2022", opened=False, url="")}})["out"]
check(out["cites"][0]["link"]["url"] == "https://court.example/reed", "R6-1: a case's own address in its name is still its link (%s)" % out["cites"][0]["link"])
# a sentence ending in a word that ends in 'ed' ('affirmed.') is a sentence: the next one, citing
# another authority, goes alone
for fit, want in (("The panel affirmed. At 503 U.S. 70 the Court reversed.", "The panel affirmed."),
                  ("The bulletin was revised. 503 U.S. 70 disagreed.", "The bulletin was revised."),
                  ("Review was denied; 503 U.S. 70 had held otherwise.", "Review was denied;"),
                  ("Alder et al. at 503 U.S. 70 disagreed.", None)):
    out = one_case(vcase(*A, fit=fit))
    check(fit_of(out) == want, "R6-1: Fit %r -> %r (%r)" % (fit, want, fit_of(out)))
for opinion, author in (("plurality", ""), ("dissent", "Vale")):
    out = run({"args": args(authorityType="cases"), "search": {"cases": [cand(HIST_SEARCH, url="")]}, "verify": {HIST_SEARCH: vcase(
        "Reed v. Lark", "411 F.3d 40, [https://court.example/reed](https://court.example/reed)", "9th Cir. 2005", opened=False, url="",
        opinionPart=opinion, opinionAuthor=author, fit="The panel at 411 F.3d 40 reserved the point.")}})["out"]
    check(out["cites"][0]["link"]["url"] == "https://court.example/reed" and (fit_of(out) or "").startswith("The panel at 411 F.3d 40 reserved the point. "),
          "R6-1: a case with a %s parenthetical keeps its own address and its own cite (%s)" % (opinion, out["cites"][0]["link"].get("url") or out["cites"][0]["link"]["reason"]))

# 2. Every identifier after a section number keeps its case, however the identifiers are joined
# (a range, a list, 'through', a space between nested ones). Unknown: a difference in any of them
# gives no search link (other_citation).
for searched, verified, kind in (
        ("Tidal Access Act § 4(A) through (D)", "Tidal Access Act § 4(A) through (d)", "none"),
        ("Tidal Access Act § 4(a)(1)(A), (B)", "Tidal Access Act § 4(a)(1)(A), (b)", "none"),
        ("Tidal Access Act § 4(a) (1) (A)", "Tidal Access Act § 4(a) (1) (a)", "none"),
        ("Tidal Access Act § 4(a)-(c), (E)", "Tidal Access Act § 4(a)-(c), (e)", "none"),
        ("Tidal Access Act § 4(A) to (D)", "Tidal Access Act § 4(A) to (d)", "none"),
        ("Tidal Access Act § 4(A) and (D)", "Tidal Access Act § 4(A) and (d)", "none"),
        ("Tidal Access Act § 4(A) & (D)", "Tidal Access Act § 4(A) & (d)", "none"),
        ("Tidal Access Act § 4(A)–(D)", "Tidal Access Act § 4(A)-(d)", "none"),
        ("Tidal Access Act §§ 4(A), 5(B)", "Tidal Access Act §§ 4(A), 5(b)", "none"),
        ("Tidal Access Act § 4(A-1)", "Tidal Access Act § 4(a-1)", "none"),
        ("Fed. R. Civ. P. 12(b)(6), (h)(2)", "Fed. R. Civ. P. 12(b)(6), (H)(2)", "none"),
        ("Tidal Access Act § 4(A) through (D)", "TIDAL ACCESS ACT § 4(A) THROUGH (D)", "search"),
        ("Tidal Access Act § 4(a)(1)(A), (B)", "tidal access act § 4(a)(1)(A), (B)", "search"),
        ("Tidal Access Act § 4(a) (1) (A)", "Tidal Access Act § 4(a) (1) (A)", "search"),
        ("Tidal Access Act § 4(A)–(D)", "Tidal Access Act § 4(A)-(D)", "search"),
        ("CAL. CIV. CODE § 1714(a) (WEST 2020)", "Cal. Civ. Code § 1714(a) (West 2020)", "search")):
    out = one_other(searched, verified, "https://code.example/s4")
    lk = out["cites"][0]["link"]
    check(lk["kind"] == kind and (kind == "search" or lk["reason"] == "other_citation"),
          "R6-2: %r searched, %r verified -> %s (%s)" % (searched, verified, kind, lk["kind"]))

# 3. An 'ed.'/'edition' the reader cannot interpret is a stated edition that matches only the same
# words. Unknown: against any other edition it gives no search link (other_citation).
for cit, ed, kind, why in (
        ("Lena Vale, Harbor Practice (Thirteenth Edition 2020)", "2d ed.", "none", "Codex's Thirteenth Edition"),
        ("Lena Vale, Harbor Practice (Anniversary ed. 2020)", "2d ed.", "none", "Codex's Anniversary ed."),
        ("Lena Vale, Harbor Practice (abr. ed. 2020)", "2d ed.", "none", "Codex's abr. ed."),
        ("Lena Vale, Harbor Practice (Harbor Press, Thirteenth ed. 2020)", "2d ed.", "none", "with a publisher"),
        ("Lena Vale, Harbor Practice (2d Anniversary ed. 2020)", "2d ed.", "none", "a known ordinal and an unread word"),
        ("Lena Vale, Harbor Practice (Anniversary ed., 2020)", "2d ed.", "none", "an unread one-word edition before a comma"),
        ("Lena Vale, Harbor Practice (Golden Jubilee ed. 2020)", "Jubilee ed.", "none", "unread words that are not the same words"),
        ("Lena Vale, Harbor Practice (2d ed. 2020)", "Anniversary ed.", "none", "an unread verified edition"),
        ("Lena Vale, Harbor Practice (2d ed. 2020)", "Centennial", "none", "an unread verified edition field with no 'ed.'"),
        ("Lena Vale, Harbor Practice (Mira Reed ed., Thirteenth ed. 2020)", "2d ed.", "none", "an editor and another edition"),
        ("Lena Vale, Harbor Practice (Mira Reed ed., Anniversary ed. 2020)", "2d ed.", "none", "an editor and an unread edition"),
        ("Lena Vale, Harbor Practice (Thirteenth Edition 2020)", "13th ed.", "search", "Thirteenth and 13th agree"),
        ("Lena Vale, Harbor Practice (abr. ed. 2020)", "abridged ed.", "search", "abr. and abridged agree"),
        ("Lena Vale, Harbor Practice (Golden Jubilee Edition 2020)", "Golden Jubilee ed.", "search", "the same unread edition"),
        ("Lena Vale, Harbor Practice (Anniversary ed. 2020)", "Anniversary ed.", "search", "the same unread edition, abbreviated"),
        ("Lena Vale, Harbor Practice (Centennial ed. 2020)", "Centennial", "search", "the same unread words, verified without 'ed.'"),
        ("Lena Vale, Harbor Practice (Anniversary Edition 2020)", "", "search", "an unread edition searched only"),
        ("Lena Vale, Harbor Practice (Mira Reed ed., 2020)", "3d ed.", "search", "an editor, not an edition"),
        ("Lena Vale, Harbor Practice (Mira Reed & Lena Arbor eds., 2020)", "3d ed.", "search", "editors, not an edition"),
        ("Lena Vale, Harbor Practice (2nd ed. 2020)", "2d ed.", "search", "2nd and 2d still agree")):
    out = one_book(cit, "Lena Vale", "Harbor Practice", "2020", ed)
    check(out["cites"][0]["link"]["kind"] == kind and (kind == "search" or out["cites"][0]["link"]["reason"] == "other_citation"),
          "R6-3: editions, %s -> %s (%s)" % (why, kind, out["cites"][0]["link"]["kind"]))

# 4. After a double hyphen, an apostrophe between letters is part of the word ('don't'), so the
# words stay; and an address ends before a Markdown footnote marker '[^'. Each row: what follows
# 'See ' in an agent's words, what is left (X for the placeholder), and the link the same address
# gives in the citation verified (the address, or the reason there is none). The memo's address
# scanner (legal-research addrPart) is to follow the same rows.
for written, left, link in (
        ("https://agency.example/tide--don't rely on the dissent.", "X--don't rely on the dissent.", UNC),
        ("https://agency.example/tide--isn't the rule.", "X--isn't the rule.", UNC),
        ("https://agency.example/tide--o'clock rules apply", "X--o'clock rules apply", UNC),
        ("https://agency.example/tide--won’t apply", "X--won’t apply", UNC),
        # an apostrophe not between letters is not a word's: as before, the address holds it
        ("https://agency.example/tide--'quoted' text", "X' text", "https://agency.example/tide--'quoted"),
        ("https://agency.example/rule[^1] for the text", "X[^1] for the text", "https://agency.example/rule"),
        ("https://agency.example/rule/[^12] for the text", "X[^12] for the text", "https://agency.example/rule/"),
        ("https://agency.example/rule[^note-3].", "X[^note-3].", "https://agency.example/rule"),
        ("https://agency.example/a[1] here", "X here", "https://agency.example/a%5B1%5D")):
    out = one_case(vcase(*A, fit="See " + written))
    check(fit_of(out) == "See " + left.replace("X", GONE) and not linkable_outside_links(out),
          "R6-4: %r in the Fit line -> %r (%r)" % (written, left, fit_of(out)))
    out = one_other("Harbor Access Rules", "Harbor Access Rules § 4, " + written, "https://rules.example/search-result")
    lk = out["cites"][0]["link"]
    got = lk["url"] if lk["kind"] == "record" else lk["reason"] if lk["kind"] == "none" else lk["kind"]
    check(got == link, "R6-4: %r in the citation verified -> %s (%s)" % (written, link, got))

# 5. A small word stated on both sides must be the same word even when one name is an
# abbreviation; an abbreviation may only leave out 'of', 'the', 'in' or 'at'. And a word in the
# abbreviation table counts as an abbreviation with or without its period ('J Legal Stud').
for searched, journal, kind, why in (
        ("Lena Vale, Tidal Rights, 17 Harbor J. of Law 42 (2020)", "Harbor Journal in Law", "none", "Codex's 'of' against 'in'"),
        ("Lena Vale, Tidal Rights, 17 Harbor J. in Law 42 (2020)", "Harbor Journal of Law", "none", "'in' against 'of'"),
        ("Lena Vale, Tidal Rights, 17 Harbor J. of the Law 42 (2020)", "Harbor Journal in the Law", "none", "'of the' against 'in the'"),
        ("Lena Vale, Tidal Rights, 17 Harbor J at Law 42 (2020)", "Harbor Journal of Law", "none", "no periods, 'at' against 'of'"),
        ("Lena Vale, Tidal Rights, 17 J of Legal Stud 42 (2020)", "Journal in Legal Studies", "none", "no periods, 'of' against 'in'"),
        ("Lena Vale, Tidal Rights, 17 Harbor J. of Law 42 (2020)", "Harbor Journal of Law", "search", "the same 'of'"),
        ("Lena Vale, Tidal Rights, 17 Harbor J. Law 42 (2020)", "Harbor Journal of Law", "search", "the abbreviation leaves out 'of'"),
        ("Lena Vale, Tidal Rights, 17 Harbor Journal Law 42 (2020)", "Harbor J. of Law", "search", "the spelled-out side leaves out 'of'"),
        ("Lena Vale, Tidal Rights, 17 J Legal Stud 42 (2020)", "Journal of Legal Studies", "search", "Codex's 'J Legal Stud'"),
        ("Lena Vale, Tidal Rights, 17 Journal of Legal Studies 42 (2020)", "J Legal Stud", "search", "'J Legal Stud' verified"),
        ("Lena Vale, Tidal Rights, 17 Harv J on Legis 42 (2020)", "Harvard Journal on Legislation", "search", "no periods, 'on' kept"),
        ("Lena Vale, Tidal Rights, 17 Harv J Legis 42 (2020)", "Harvard Journal on Legislation", "none", "no periods, 'on' missing")):
    out = one_journal(searched, journal, authors="Lena Vale", title="Tidal Rights", vol="17", first="42", year="2020")
    check(out["cites"][0]["link"]["kind"] == kind, "R6-5: %s -> %s (%s)" % (why, kind, out["cites"][0]["link"]["kind"]))

# 6. addressCut counts the brackets once (Codex review 6's scaling row): an address ending in
# about 2,000 unmatched ')' is trimmed in linear time, 300 times over in one Fit line.
t0 = time.time()
out = one_case(vcase(*A, fit=" ".join(["see https://a.example/x" + ")" * 1990] * 300)))
dt = time.time() - t0
check(dt < 3 and GONE in (fit_of(out) or ""), "R6-scaling: 300 addresses each ending in 1,990 ')' are cut in linear time (%.2f s)" % dt)

# ---------------------------------------------------------------------------------------
print("Codex review 7 (2026-12-12): terminal forms of the source's own address, links on another authority's name, editions read whole")
OTHER_LINK = SRC + ("no link. The address in the citation verified is a link on words that are not the source's own title, "
                    "so it is taken for another authority's and not used.")
ALDER = "Alder v. Pine, 410 F.3d 10 (2005)"
ALDER_URL = "https://court.example/alder"

# 1. The source's own address, however its end is written, is the source's (Codex's two minor
# regressions: sentence punctuation after it, angle brackets around it). The address unit is
# '<', the address, '>' and an introduction ('available at', 'retrieved from'); punctuation after
# it that ends the citation or a sentence is not another authority.
for cited, why in (
        (ALDER + ", https://court.example/alder.", "Codex's period"),
        (ALDER + ", <https://court.example/alder>", "Codex's angle brackets"),
        (ALDER + ", <https://court.example/alder>.", "angle brackets, then a period"),
        (ALDER + ", < https://court.example/alder >", "angle brackets with spaces"),
        (ALDER + ", https://court.example/alder,", "a comma"),
        (ALDER + ", https://court.example/alder;", "a semicolon"),
        (ALDER + ", https://court.example/alder:", "a colon"),
        (ALDER + " (https://court.example/alder)", "a closing parenthetical holding the address"),
        (ALDER + " (https://court.example/alder).", "a closing parenthetical, then a period"),
        (ALDER + " (<https://court.example/alder>)", "angle brackets inside a parenthetical"),
        (ALDER + ", https://court.example/alder)", "a closing parenthesis the citation did not open"),
        (ALDER + ", https://court.example/alder).", "a closing parenthesis it did not open, then a period"),
        (ALDER + ", available at https://court.example/alder.", "'available at', then a period"),
        (ALDER + ", available at <https://court.example/alder>.", "'available at', angle brackets, a period"),
        (ALDER + ", available at: https://court.example/alder", "'available at:'"),
        (ALDER + ", retrieved from https://court.example/alder.", "'retrieved from'"),
        (ALDER + " (available at https://court.example/alder).", "'(available at ...)', then a period"),
        (ALDER + " (available at https://court.example/alder.)", "a period inside the parenthetical"),
        (ALDER + ", https://court.example/alder (last visited May 5, 2023)", "'(last visited ...)'"),
        (ALDER + ", https://court.example/alder (last visited May 5, 2023).", "'(last visited ...)', then a period"),
        (ALDER + ", <https://court.example/alder> (last visited May 5, 2023).", "angle brackets and '(last visited ...)'"),
        (ALDER + ", https://court.example/alder. (last visited May 5, 2023)", "a period before '(last visited ...)'"),
        (ALDER + ", [https://court.example/alder](https://court.example/alder).", "a link whose words are its address, then a period"),
        (ALDER + ", [here](https://court.example/alder).", "a link on 'here'"),
        (ALDER + ", available at [link](https://court.example/alder)", "'available at' a link on 'link'"),
        (ALDER + ", https://court.example/alder. See also Harbor Act § 2.", "a sentence after the address, naming another authority"),
        (ALDER + ", https://court.example/alder; Harbor Act § 2, https://law.example/act", "a string cite after the address"),
        ("[Alder v. Pine](https://court.example/alder), 410 F.3d 10 (2005).", "a link on the name, at the start"),
        ("*[Alder v. Pine](https://court.example/alder)*, 410 F.3d 10 (2005)", "an emphasised link on the name, at the start"),
        ("Alder v. Pine, [410 F.3d 10](https://court.example/alder) (2005)", "a link on its own reporter cite, before its date"),
        ("Alder v. Pine, https://court.example/alder.", "no date, a period"),
        ("Alder v. Pine, <https://court.example/alder>.", "no date, angle brackets and a period"),
        ("Alder v. Pine, available at https://court.example/alder;", "no date, 'available at' and a semicolon"),
        ("Alder v. Pine, [here](https://court.example/alder)", "no date, a link on 'here'")):
    out = one_other("Alder v. Pine", cited, "")
    lk = out["cites"][0]["link"]
    check(lk["kind"] == "record" and lk["url"] == ALDER_URL and lines_of(out, SRC) == [cited_addr(ALDER_URL)],
          "R7-1: terminal form, %s: links (%s %s)" % (why, lk["kind"], lk.get("url") or lk.get("reason")))
# and a sentence or a citation after the address that holds its own address is still not the source's
for cited, why in (
        (ALDER + ", https://court.example/alder. Harbor v. Ash, 500 U.S. 1 (2010), https://court.example/ash.",
         "a second citation after a full stop: the first address only"),):
    out = one_other("Alder v. Pine", cited, "")
    lk = out["cites"][0]["link"]
    check(lk["kind"] == "record" and lk["url"] == ALDER_URL, "R7-1: %s (%s %s)" % (why, lk["kind"], lk.get("url") or lk.get("reason")))

# 2. A Markdown link in the citation whose words are not the source's own title (the name a
# citation of an 'other' source begins with, or a whole part whose words the searched citation
# holds; a case's name or reporter cite; an article's or book's title) is another authority's
# link. In a citation with no date parenthetical the one address is used only when it is bare or
# its words are the source's title, generic ('here', 'link', 'available here') or the address.
# Unknown: such a link gives no link (other_authority).
for searched, cited, want, why in (
        ("Harbor Guidance", "Harbor Guidance, implementing [Mooring Act](https://law.example/act)", None, "Codex's Harbor Guidance"),
        ("Harbor Guidance", "Harbor Guidance, under [Mooring Act](https://law.example/act)", None, "'under' a linked Act"),
        ("Harbor Guidance", "Harbor Guidance implementing [Mooring Act](https://law.example/act)", None, "no comma before the linked Act"),
        ("Harbor Guidance", "Harbor Guidance, [Mooring Act](https://law.example/act)", None, "a linked Act as a part of its own, no date"),
        ("Harbor Guidance", "Harbor Guidance, implementing [*Mooring Act*](https://law.example/act) (2020)", None, "a linked Act before a date"),
        ("Harbor Guidance", "Harbor Guidance (2020), implementing [Mooring Act](https://law.example/act)", None, "a linked Act after the date"),
        ("Harbor Guidance", "Harbor Guidance § 3, [Mooring Act § 4](https://law.example/act)", None, "a linked section of another Act"),
        ("Harbor Guidance implementing Mooring Act", "Harbor Guidance, implementing [Mooring Act](https://law.example/act)", None,
         "the search names the Act too, but the link is not a whole part"),
        ("Alder v. Pine", "Alder v. Pine [410 F.3d 10](https://law.example/act)", None, "no date, a link on a reporter cite"),
        ("Harbor Guidance", "Harbor Guidance, implementing Mooring Act, https://harbor.example/g;", "https://harbor.example/g",
         "an unlinked Act and one bare address, no date, a final semicolon"),
        # the source's own links still link
        ("Harbor Guidance", "[Harbor Guidance](https://harbor.example/g)", "https://harbor.example/g", "a link on its name, the whole citation"),
        ("Harbor Guidance", "[*Harbor Guidance*](https://harbor.example/g), implementing Mooring Act", "https://harbor.example/g",
         "a link on its name at the start, then the Act unlinked"),
        ("Harbor Guidance", "Harbor Guidance, [here](https://harbor.example/g)", "https://harbor.example/g", "a link on 'here'"),
        ("Harbor Guidance", "Harbor Guidance, available at [link](https://harbor.example/g)", "https://harbor.example/g", "'available at' a link"),
        ("Harbor Guidance", "Harbor Guidance, [available here](https://harbor.example/g)", "https://harbor.example/g", "a link on 'available here'"),
        ("Harbor Guidance", "Harbor Guidance, [https://harbor.example/g](https://harbor.example/g)", "https://harbor.example/g",
         "a link whose words are its address"),
        ("Harbor Guidance", "Harbor Guidance, implementing Mooring Act, https://harbor.example/g", "https://harbor.example/g",
         "an unlinked Act and one bare address, no date"),
        ("Harbor Commission, Mooring Guidance (2021)", "Harbor Commission, [Mooring Guidance](https://harbor.example/g) (2021)", "https://harbor.example/g",
         "an institutional author, then a link on the title the search named"),
        ("Harbor Commission, Mooring Guidance", "Harbor Commission, [Mooring Guidance](https://harbor.example/g)", "https://harbor.example/g",
         "the same, no date"),
        ("Harbor Guidance (2020)", "Harbor Guidance (2020), [Harbor Guidance](https://harbor.example/g)", "https://harbor.example/g",
         "a link on its name after its date")):
    out = one_other(searched, cited, "")
    lk = out["cites"][0]["link"]
    if want is None:
        ok = lk["kind"] == "none" and lk["reason"] == "other_authority" and lines_of(out, SRC) in ([OTHER_LINK], [OTHER_AUTH]) \
            and "law.example" not in out["entry"]
    else:
        ok = lk["kind"] == "record" and lk["url"] == want
    check(ok, "R7-2: %s: %s (%s %s)" % (why, want or "other_authority", lk["kind"], lk.get("url") or lk.get("reason")))
# the link classes are read on the raw Markdown with its emphasis and escapes taken out; Pandoc's
# reading of each fixture finds the same one link, with the same destination and the same words
if PANDOC:
    def _inline_words(xs):
        out = []
        for x in xs:
            t = x.get("t")
            if t == "Str":
                out.append(x["c"])
            elif t == "Space":
                out.append(" ")
            elif t in ("Emph", "Strong", "Strikeout", "Underline"):
                out.append(_inline_words(x["c"]))
            elif t == "Code":
                out.append(x["c"][1])
        return "".join(out)

    def _pandoc_links(md):
        found = []

        def walk(x):
            if isinstance(x, dict):
                if x.get("t") == "Link":
                    found.append((x["c"][2][0], re.findall(r"[^\W_]+", _inline_words(x["c"][1]).lower())))
                for y in x.values():
                    walk(y)
            elif isinstance(x, list):
                for y in x:
                    walk(y)
        walk(pandoc_ast(md)["blocks"])
        return found

    for md in ("Harbor Guidance, implementing [Mooring Act](https://law.example/act)", "[*Harbor Guidance*](https://harbor.example/g), implementing Mooring Act",
               "*[Alder v. Pine](https://court.example/alder)*, 410 F.3d 10 (2005)", "Harbor Guidance, available at [link](https://harbor.example/g)",
               "Harbor Commission, [Mooring Guidance](https://harbor.example/g) (2021)", "Alder v. Pine, [410 F.3d 10](https://court.example/alder) (2005)",
               "Harbor Guidance, implementing [*Mooring Act*](https://law.example/act) (2020)", "Harbor Guidance § 3, [Mooring Act § 4](https://law.example/act)"):
        m = re.search(r"\[([^\]\n]*)\]\(([^)\n]*)\)", md)
        raw = (m.group(2), re.findall(r"[^\W_]+", re.sub(r"[*_\\]", "", m.group(1)).lower()))
        check(_pandoc_links(md) == [raw], "R7-2: Pandoc reads the same link and words in %r (%s)" % (md, _pandoc_links(md)))
# a linked Act and then a bare address, no date: the link is a sign of a second authority, so
# where the source's part ends cannot be placed
out = one_other("Harbor Guidance", "Harbor Guidance, implementing [Mooring Act](https://law.example/act), https://harbor.example/g", "")
lk = out["cites"][0]["link"]
check(lk["kind"] == "none" and lk["reason"] == "source_part_unclear" and lines_of(out, SRC) == [UNPLACED],
      "R7-2: a linked Act and then a bare address, no date: source_part_unclear (%s %s)" % (lk["kind"], lk.get("url") or lk.get("reason")))
# a case: its name or its reporter cite linked is its own; a link on another case's name is not
for name, rep, want, why in (
        ("[Reed v. Lark](https://court.example/reed)", "2022 WL 1024", "https://court.example/reed", "a link on the case's name"),
        ("Reed v. Lark", "[2022 WL 1024](https://court.example/reed)", "https://court.example/reed", "a link on its reporter cite"),
        ("Reed v. Lark", "485 U.S. 58, [108 S. Ct. 883](https://court.example/reed)", "https://court.example/reed", "a link on its parallel cite"),
        ("Reed v. Lark", "2022 WL 1024, [Moss v. Elm](https://court.example/moss)", None, "a link on another case's name")):
    out = run({"args": args(authorityType="cases"), "search": {"cases": [cand(HIST_SEARCH, url="")]}, "verify": {HIST_SEARCH: vcase(
        name, rep, "D. Me. 2022", opened=False, url="")}})["out"]
    lk = out["cites"][0]["link"]
    ok = (lk["kind"] == "record" and lk["url"] == want) if want else (lk["kind"] == "none" and "court.example/moss" not in out["entry"])
    check(ok, "R7-2: case, %s (%s %s)" % (why, lk["kind"], lk.get("url") or lk.get("reason")))
# a book: a link on its title is its own; a link on its author is not
for authors, title, want, why in (
        ("Lena Vale", "[Harbor Practice](https://library.example/hp)", "https://library.example/hp", "a link on the book's title"),
        ("[Lena Vale](https://vale.example/)", "Harbor Practice", None, "a link on the author's name")):
    v = bookv(authors, title, "2020")
    out = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand("Lena Vale, Harbor Practice (2020)", kind="book", url="")]},
               "verify": {"Lena Vale, Harbor Practice (2020)": v}})["out"]
    lk = out["cites"][0]["link"]
    ok = (lk["kind"] == "record" and lk["url"] == want) if want else (lk["kind"] == "none" and "vale.example" not in out["entry"])
    check(ok, "R7-2: book, %s (%s %s)" % (why, lk["kind"], lk.get("url") or lk.get("reason")))

# 3. Editions read whole. The detector is crude ('ed', 'eds', 'edn', 'edition' as a word anywhere
# in the date parenthetical); the reader must account for every word of that comma-separated
# segment: qualifiers (ordinals, a year, edition words) then the noun, then at most a year. An
# editor is only 'Name Name ed.,' / 'eds.,' with capitalised personal-name tokens, none an ordinal,
# a number or a descriptor in a short stop list. Anything else is a stated, unread edition that
# matches only the same words (qualifiers read as their values, so '2d' and 'Second' agree).
for cit, ed, kind, why in (
        ("Lena Vale, Harbor Practice (First American ed., 2020)", "2d ed.", "none", "Codex's First American ed."),
        ("Lena Vale, Harbor Practice (Anniversary 2d ed. 2020)", "2d ed.", "none", "Codex's Anniversary 2d ed."),
        ("Lena Vale, Harbor Practice (American ed., 2020)", "2d ed.", "none", "one descriptor and a comma"),
        ("Lena Vale, Harbor Practice (First Canadian ed., 2020)", "2d ed.", "none", "an ordinal and a nationality, a comma"),
        ("Lena Vale, Harbor Practice (Second Student ed. 2020)", "2d ed.", "none", "an ordinal and an edition word"),
        ("Lena Vale, Harbor Practice (Revised 2d ed., 2020)", "2d ed.", "none", "'Revised' before the ordinal"),
        ("Lena Vale, Harbor Practice (2d Lawyers ed. 2020)", "2d ed.", "none", "an unread word after the ordinal"),
        ("Lena Vale, Harbor Practice (Harbor Press, Anniversary 2d ed. 2020)", "2d ed.", "none", "a publisher, then a qualified ordinal"),
        ("Lena Vale, Harbor Practice (2d ed. reprint 2020)", "2d ed.", "none", "a word after the noun"),
        ("Lena Vale, Harbor Practice (2d ed. reprint, 2020)", "2d ed.", "none", "a word after the noun, then a comma"),
        ("Lena Vale, Harbor Practice (Mira 2 ed., 2020)", "2d ed.", "none", "a number among the 'names'"),
        ("Lena Vale, Harbor Practice (Mira Reed ed. 2020)", "3d ed.", "none", "an editor's names without the comma: unread"),
        ("Lena Vale, Harbor Practice (Golden Jubilee ed., 2020)", "2d ed.", "none", "descriptors in the editor's form"),
        ("Lena Vale, Harbor Practice (ED. 2, 2020)", "2d ed.", "none", "the noun first, in capitals"),
        ("Lena Vale, Harbor Practice (Second Edn 2020)", "3d ed.", "none", "'Edn', another ordinal"),
        ("Lena Vale, Harbor Practice (mira reed ed., 2020)", "3d ed.", "none", "lower-case 'names'"),
        ("Lena Vale, Harbor Practice (Third Harbor ed., 2020)", "2d ed.", "none", "an ordinal among capitalised words"),
        ("Lena Vale, Harbor Practice (Harbor ed., 2020)", "2d ed.", "none", "one capitalised word"),
        ("Lena Vale, Harbor Practice (2020, Mira Reed ed.)", "3d ed.", "none", "an editor's words with no comma after"),
        ("Lena Vale, Harbor Practice (Student Eds., 2020)", "2d ed.", "none", "'Eds.' after a descriptor"),
        ("Lena Vale, Harbor Practice (2d ed. 2020)", "Anniversary 2d ed.", "none", "a qualified verified edition against a plain one"),
        ("Lena Vale, Harbor Practice (Anniversary 2d ed. 2020)", "Anniversary 2d ed.", "search", "the same qualified ordinal"),
        ("Lena Vale, Harbor Practice (Anniversary Second Edition 2020)", "Anniversary 2d ed.", "search", "the same, the ordinal spelled out"),
        ("Lena Vale, Harbor Practice (First American ed., 2020)", "First American ed.", "search", "the same unread words"),
        ("Lena Vale, Harbor Practice (J. R. Reed ed., 2020)", "3d ed.", "search", "an editor with initials"),
        ("Lena Vale, Harbor Practice (Mira van der Reed ed., 2020)", "3d ed.", "search", "an editor with lower-case particles"),
        ("Lena Vale, Harbor Practice (Mira Reed ed., 2d ed. 2020)", "2d ed.", "search", "an editor, then the same edition"),
        ("Lena Vale, Harbor Practice (Mira Reed ed., 3d ed. 2020)", "2d ed.", "none", "an editor, then another edition"),
        ("Lena Vale, Harbor Practice (Second Edition 2020)", "2d ed.", "search", "'Second Edition' and '2d ed.'"),
        ("Lena Vale, Harbor Practice (2d rev. ed. 2020)", "2d rev. ed.", "search", "'2d rev. ed.' both sides"),
        ("Lena Vale, Harbor Practice (Harbor Press, 2d ed. 2020)", "2d ed.", "search", "a publisher, then the same edition"),
        ("Lena Vale, Harbor Practice (2020)", "First American ed.", "search", "an edition verified only")):
    out = one_book(cit, "Lena Vale", "Harbor Practice", "2020", ed)
    check(out["cites"][0]["link"]["kind"] == kind and (kind == "search" or out["cites"][0]["link"]["reason"] == "other_citation"),
          "R7-3: editions, %s -> %s (%s)" % (why, kind, out["cites"][0]["link"]["kind"]))

# 4. The review's five additional results (URL punctuation, a related act, an edition, a
# last-visited date), tallied as its breadth table counts them.
FIVE = [
    ("period after the address", "Alder v. Pine", "other", otherv(ALDER + ", https://court.example/alder."), ALDER_URL),
    ("angle brackets", "Alder v. Pine", "other", otherv(ALDER + ", <https://court.example/alder>"), ALDER_URL),
    ("a linked implementing Act", "Harbor Guidance", "other", otherv("Harbor Guidance, implementing [Mooring Act](https://law.example/act)"), None),
    ("First American ed.", "Lena Vale, Harbor Practice (First American ed., 2020)", "book", bookv("Lena Vale", "Harbor Practice", "2020", "2d ed."), None),
    ("last visited", "Alder v. Pine", "other", otherv(ALDER + ", https://court.example/alder (last visited May 5, 2023)"), ALDER_URL),
]
tally5 = dict.fromkeys(KINDS, 0)
for label, searched, kind, v, want in FIVE:
    out = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(searched, kind=kind, url=U)]}, "verify": {searched: v}})["out"]
    got = out["cites"][0]["link"]["url"] or None
    cls = ("correct link" if got == want else "wrong link") if got else ("correct refusal" if want is None else "missed link")
    tally5[cls] += 1
    check(cls in ("correct link", "correct refusal"), "R7-4: additional result, %s: %s (%s)" % (label, cls, got))
print("  additional results (Codex review 7's five): %s" % ", ".join("%d %s" % (tally5[k], k) for k in KINDS))

# 5. The new scans are single passes: a long run of closing marks inside a part, many links each
# compared with a long searched citation, a long edition parenthetical.
t0 = time.time()
one_other("Alder v. Pine", ALDER + ", https://court.example/alder" + " .)" * 50000 + " x", "")
one_other("Harbor Guidance " + "tide " * 2000, "Harbor Guidance (2020), " + ", ".join("[Act %d](https://law.example/a%d)" % (i, i) for i in range(1500)), "")
one_book("Lena Vale, Harbor Practice (" + "Mira Reed ed., " * 60 + "2d ed. 2020)", "Lena Vale", "Harbor Practice", "2020", "2d ed.")
dt = time.time() - t0
check(dt < 5, "R7-scaling: closing marks, many links and a long edition parenthetical are read in one pass (%.2f s)" % dt)

# ---------------------------------------------------------------------------------------
print("invariants over every run above")
check(all(x["out"]["counts"]["linked"] + x["out"]["counts"]["unlinked"] == x["out"]["counts"]["delivered"] for x in all_runs),
      "linked + unlinked == delivered in every run")
check(all(len(lines_of(x["out"], SRC)) == len(x["out"]["cites"]) for x in all_runs), "every cite has exactly one Source line")
NUMBERED = re.compile(r"^\d+\. ")
check(all(not LINKABLE.search(ln) for x in all_runs for ln in x["out"]["entry"].split("\n") if NUMBERED.match(ln)),
      "no citation line carries an address, a link or an unescaped angle bracket")
check(all(GONE not in c["citation"] for x in all_runs for c in x["out"]["cites"]),
      "an address in a citation field goes without a placeholder (the link is on the Source line)")


def links_ok(out):
    # Every address in the entry is on a Source or Record line, and is the cite's chosen address.
    srcs, recs = lines_of(out, SRC), lines_of(out, "   - Record: ")
    rest = [ln for ln in out["entry"].split("\n") if not ln.startswith((SRC, "   - Record: "))]
    if any(LINKABLE.search(ln) for ln in rest):
        return False
    # the destination as a reader takes it: backslash escapes undone (the '&' is written '\&')
    dest = lambda s: re.sub(r"\\(.)", r"\1", re.search(r"\]\(([^)]*)\)", s).group(1))  # noqa: E731
    want_src = [c["link"]["url"] for c in out["cites"] if c["link"]["kind"] != "none"]
    want_rec = [c["link"]["recordUrl"] for c in out["cites"] if c["link"]["recordUrl"]]
    got_src = [dest(s) for s in srcs if "](" in s]
    return got_src == want_src and [dest(s) for s in recs] == want_rec and all(c["url"] == c["link"]["url"] for c in out["cites"])


check(all(links_ok(x["out"]) for x in all_runs), "every address in every entry is a chosen link on a Source or Record line")
if PANDOC:
    # One Pandoc pass over every entry: the links a GFM reader finds are exactly the chosen
    # addresses, in order, and it finds no HTML.
    sep = "\n\n* * *\n\n"
    ast = pandoc_ast(sep.join(x["out"]["entry"] for x in all_runs))
    got, raw_html = [], []

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") == "Link":
                got.append(node["c"][2][0])
            if node.get("t") in ("RawInline", "RawBlock"):
                raw_html.append(node["c"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(ast["blocks"])
    want = [u for x in all_runs for c in x["out"]["cites"]
            for u in ([c["link"]["url"]] if c["link"]["kind"] != "none" else []) + ([c["link"]["recordUrl"]] if c["link"]["recordUrl"] else [])]
    check(got == want, "Pandoc finds exactly the chosen links in every entry, %d of them (%s)"
          % (len(want), next(((g, w) for g, w in zip(got + [None] * len(want), want + [None] * len(got)) if g != w), "")))
    check(not raw_html, "Pandoc finds no HTML in any entry (%s)" % raw_html[:2])
bad = [x["out"]["exitState"] for x in all_runs if bool(x["out"]["degradation"]) != (x["out"]["exitState"] == "complete_with_limits")]
check(not bad and all(x["out"]["exitState"] in ("complete", "complete_with_limits") for x in all_runs), "exitState matches degradation in %d runs" % len(all_runs))
check(all(entry_matches_cites(x["out"])[0] for x in all_runs), "every entry holds exactly its cites, in order")
check(all(len(x["labels"]) <= 12 for x in all_runs), "no run exceeded the agent cap")
check(all(not x["unstubbed"] for x in all_runs), "no unstubbed agent call")
check(all(list(x["out"].keys())[:6] ==["proposition", "authorityType", "authorityTypeBasis", "exitState", "degradation", "entry"] for x in all_runs),
      "entry comes before the long fields in the result")
check(all(not x["out"]["entry"].startswith("**Proposition") and "**Authority type" not in x["out"]["entry"] for x in all_runs),
      "an entry starts with its cites, not the proposition or the authority type")
check(all(x["out"]["entry"].rstrip("\n").split("\n")[-3].startswith("*Authority type: ") and
          x["out"]["entry"].rstrip("\n").split("\n")[-1].startswith("*Checked: ") for x in all_runs),
      "the authority type is a note at the end, before the checking counts")
for x in all_runs:
    for c in x["out"]["cites"]:
        if c["verification"]["level"] != "verified" and re.search(r", \d+(?:[–-]\d+)? \(", c["citation"]):
            check(False, "a partial cite carries a pincite: %s" % c["citation"])

print("a lane delivers its own kind of authority (first live run, 2026-11-23)")
manual = "U.S. Dep't of Justice, Criminal Resource Manual 646"
r = run({"args": args(authorityType="cases"),
         "search": {"cases": [cand("Mathews v. United States, 485 U.S. 58 (1988)"), cand(manual, kind="other")]},
         "verify": {"Mathews v. United States, 485 U.S. 58 (1988)": vcase("Mathews v. United States", "485 U.S. 58", "1988"),
                    manual: {"exists": True, "kind": "other", "citationText": manual, "opened": False, "url": "https://www.justice.gov/x",
                             "supports": "partially", "paraphrase": "summarizing Mathews", "fit": "secondary guidance, not authority",
                             "basis": "Existence only from search results.", "opinionPart": "n/a"}}})
out = r["out"]
check(r["ok"] and [c["kind"] for c in out["cites"]] == ["case"], "a cases lane delivers only the case (%s)" % [c["kind"] for c in out["cites"]])
check(any("not a case" in d["reason"] for d in out["dropped"]) and "Criminal Resource Manual" not in out["entry"], "the manual page is dropped, counted, and absent from the entry")
check(out["counts"]["dropped"] == 1 and out["counts"]["delivered"] == 1, "counts follow")
case_in_schol = "Jacobson v. United States, 503 U.S. 540 (1992)"
r = run({"args": args(authorityType="scholarship"),
         "search": {"scholarship": [cand(case_in_schol)]},
         "verify": {case_in_schol: vcase("Jacobson v. United States", "503 U.S. 540", "1992")}})
check(r["ok"] and not r["out"]["cites"] and any("not scholarship" in d["reason"] for d in r["out"]["dropped"]), "a scholarship lane delivers no case")
paper = "Working Paper on Entrapment"
r = run({"args": args(authorityType="scholarship"),
         "search": {"scholarship": [cand(paper, kind="other")]},
         "verify": {paper: {"exists": True, "kind": "other", "citationText": paper, "opened": False, "url": "https://example.org/p",
                            "supports": "partially", "paraphrase": "arguing the point", "fit": "adjacent", "basis": "search result only", "opinionPart": "n/a"}}})
check(r["ok"] and not r["out"]["cites"] and any("search results only" in d["reason"] for d in r["out"]["dropped"]), "an unopened 'other' source is dropped, not partially verified")
r = run({"args": args(authorityType="cases"),
         "search": {"cases": [cand("Mathews v. United States, 485 U.S. 58 (1988)")]},
         "verify": {"Mathews v. United States, 485 U.S. 58 (1988)": vcase("Mathews v. United States", "485 U.S. 58", "1988", basis="Opened on CAP.")}})
check(r["ok"] and ".;" not in r["out"]["entry"] and ". ;" not in r["out"]["entry"], "a basis ending in a period does not leave stray punctuation in the entry")

# ---------------------------------------------------------------------------------------
print("temporary files: /tmp by default, args.scratchDir when a host names a folder")
M = "Mathews v. United States, 485 U.S. 58 (1988)"


def scratch_run(**kw):
    return run({"args": args(authorityType="cases", runTag="t1", **kw), "search": {"cases": [cand(M)]},
                "verify": {M: vcase("Mathews v. United States", "485 U.S. 58", "1988")}})


p = scratch_run()["verifyPrompt"]
check("--out /tmp/fc-t1-c1-src.txt" in p and "cat > /tmp/fc-t1-c1-q.txt <<" in p and "--source /tmp/fc-t1-c1-src.txt" in p,
      "with no scratchDir the paths are the /tmp ones, unquoted, as before")
check("TEMPORARY FILES:" in p and "\n  /tmp/fc-t1-c1-\n" in p and "Do not cd to another folder." in p and "double quotes around it" not in p,
      "the verifier is told where any other file it saves must go")
p = scratch_run(scratchDir="/runs/r1/work/.tmp/")["verifyPrompt"]
check("--out /runs/r1/work/.tmp/fc-t1-c1-src.txt" in p and "/tmp/fc-" not in p.replace("/.tmp/fc-", "") and '"/runs' not in p,
      "a plain scratchDir replaces /tmp in every path, unquoted (a trailing slash is dropped)")
p = scratch_run(scratchDir="/Users/a b/Dan's Project/.dubitante/runs/r1/work/.tmp")["verifyPrompt"]
Q = '"/Users/a b/Dan\'s Project/.dubitante/runs/r1/work/.tmp/fc-t1-c1'
check('--out %s-src.txt"' % Q in p and 'cat > %s-q.txt" <<' % Q in p and '--quote-file %s-q.txt" --source %s-src.txt" --url' % (Q, Q) in p
      and '--page <N>' in p and '%s-src.txt" --page <N>' % Q in p, "a scratchDir with a space is double-quoted whole, suffix included")
check('\n  %s-"\n' % Q in p and "keep the double quotes around it" in p, "and the rule says to keep the quotes")
check(len(re.findall(r"(?<![\"\w.])/Users/a b", p)) == 0, "no unquoted copy of that path is left in the prompt")
for bad, why in (("runs/r1", "a relative path"), ("/", "the root alone"), ("/a/$HOME/b", "a dollar sign"), ('/a/"b', "a double quote"),
                 ("/a/`b`", "a backtick"), ("/a\\b", "a backslash"), ("/a\nb", "a line break"), (7, "a number")):
    check(refused(run({"args": args(scratchDir=bad)}), "scratchDir must be the absolute path of a folder"), "refused: " + why)

# ---------------------------------------------------------------------------------------
print("breadth: across prefers cases from another line over followers of the canonical one (1.6.34)")
F = ("Lambda v. Mu", "540 U.S. 13", "2003")
six = [cand(cc(A), role="canonical"), cand(cc(B), role="reaffirmation"), cand(cc(C), role="reaffirmation"),
       cand(cc(D), role="reaffirmation"), cand(cc(E), role="parallel"), cand(cc(F), role="parallel")]
ver = {cc(t): vcase(*t) for t in (A, B, C, D, E, F)}
names = lambda r: sorted(c["citation"].split("*")[1] for c in r["out"]["cites"])  # noqa: E731
lead = run({"args": args(authorityType="cases"), "search": {"cases": six}, "verify": ver})
check(names(lead) == sorted(t[0] for t in (A, B, C, D)), "the default still takes the canonical cite and its followers")
check("Breadth:" not in lead["out"]["entry"] and "MORE THAN ONE LINE" not in lead["searchPrompts"]["search:cases"],
      "and neither its entry nor its search prompt mentions breadth")
check(run({"args": args(authorityType="cases", breadth="leading"), "search": {"cases": six}, "verify": ver})["out"]["entry"] == lead["out"]["entry"],
      "breadth leading is the default, entry for entry")
wide = run({"args": args(authorityType="cases", breadth="Across"), "search": {"cases": six}, "verify": ver})
check(names(wide) == sorted(t[0] for t in (A, B, E, F)), "across takes the canonical cite, both parallel cases, and one follower")
check("MORE THAN ONE LINE OF CASES" in wide["searchPrompts"]["search:cases"] and "role=parallel" in wide["searchPrompts"]["search:cases"],
      "the case search is told to look in other settings")
check("*Breadth: cases from more than one line of authority" in wide["out"]["entry"], "the entry says which breadth was used")
r = run({"args": args(authorityType="scholarship", breadth="across"), "search": {"scholarship": []}})
check("Breadth:" not in r["out"]["entry"], "a scholarship-only run does not mention breadth")
check(refused(run({"args": args(breadth="wide")}), "breadth must be one of leading, across"), "an unknown breadth is refused")

# ---------------------------------------------------------------------------------------
# PLUGIN-1 (2026-12-12): the authority records beside entry and cites. Synthetic text only.
print("records: the authorities in plain text beside the entry (PLUGIN-1)")
REC_KINDS = {"case", "article", "note", "book", "statute", "regulation", "report", "dataset", "archive", "other"}
REC_SIGNALS = {"", "See", "See, e.g.,", "See also", "Cf.", "See generally", "Accord"}   # the ticket's list (no "none")
REC_PARTS = {"majority", "per curiam", "plurality", "concurrence", "dissent", "n/a"}
REC_SOURCE_KINDS = {"text", "record", "doi", "search", "none"}
REC_MATCHES = {"", "book", "journal"}
REC_REASONS = {"", "none_returned", "not_web_address", "search_page", "unopened_text", "other_citation", "two_addresses",
               "address_end_unclear", "other_authority", "source_part_unclear"}
REC_AUTH_KEYS = {"rank", "kind", "citation", "pin", "support", "fit", "treatment", "verification", "signal", "opinionPart",
                 "notes", "source", "record"}
CONTROL_RX = re.compile(r"[\x00-\x1f\x7f-\x9f]")
APP_HOST_RX = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.?", re.I)


def has_content(s):
    return isinstance(s, str) and CONTROL_RX.sub("", s).strip() != ""


def app_address_ok(a):
    """A mirror of the app's one address check (FindCiteLink.check): http or https, ASCII host,
    no credentials, no white space or control character, none of < > " \\ `, at most 2,000."""
    if not a or len(a) > 2000 or re.search(r"[\s\x00-\x1f\x7f-\x9f]", a):
        return False
    m = re.match(r"(?i)(https?)://([^/?#]*)", a)
    if not m:
        return False
    auth = m.group(2)
    if any(ord(c) > 127 for c in auth) or any(c in a for c in '<>"\\`') or "@" in auth:
        return False
    host, colon, port = auth.partition(":")
    return bool(APP_HOST_RX.fullmatch(host)) and (not colon or bool(re.fullmatch(r"[0-9]{1,5}", port)))


def records_problems(out):
    """The app validator's rules (AuthorityRecords.validate, rec3 branch), with the ticket's
    closed signal list: every field present and of its type, the closed lists closed, ranks
    positive and unique, text with content where the validator requires it, addresses that pass
    the app's check, and a source whose kind, address, reason and match agree."""
    bad = []
    is_int = lambda x: isinstance(x, int) and not isinstance(x, bool)  # noqa: E731
    is_bool = lambda x: isinstance(x, bool)  # noqa: E731
    if out.get("recordsVersion") != 1 or not is_int(out.get("recordsVersion")):
        return ["recordsVersion is %r" % out.get("recordsVersion")]
    rec = out.get("records")
    if not isinstance(rec, dict):
        return ["records missing"]
    if not has_content(rec.get("proposition")):
        bad.append("records.proposition")
    if "authorityTypeBasis" in rec and not isinstance(rec["authorityTypeBasis"], str):
        bad.append("records.authorityTypeBasis")
    if "breadth" in rec and rec["breadth"] not in ("leading", "across"):
        bad.append("records.breadth")
    for f in ("limits", "gaps"):
        if not isinstance(rec.get(f), list) or not all(has_content(x) for x in rec[f]):
            bad.append("records." + f)
    if "counts" in rec and not (isinstance(rec["counts"], dict) and all(has_content(k) and is_int(v) and v >= 0 for k, v in rec["counts"].items())):
        bad.append("records.counts")
    auths = rec.get("authorities")
    if not isinstance(auths, list):
        return bad + ["records.authorities"]
    ranks = set()
    for i, a in enumerate(auths):
        at = "records.authorities[%d]" % i
        if not isinstance(a, dict):
            bad.append(at)
            continue
        if set(a) - REC_AUTH_KEYS:
            bad.append(at + " has keys outside the schema: %s" % sorted(set(a) - REC_AUTH_KEYS))
        if not is_int(a.get("rank")) or a["rank"] < 1 or a["rank"] in ranks:
            bad.append(at + ".rank")
        else:
            ranks.add(a["rank"])
        if a.get("kind") not in REC_KINDS:
            bad.append(at + ".kind")
        cit = a.get("citation")
        if not isinstance(cit, list) or not cit or not all(isinstance(p, dict) and isinstance(p.get("text"), str) and is_bool(p.get("italic")) for p in cit) \
                or not any(has_content(p["text"]) for p in cit):
            bad.append(at + ".citation")
        for f in ("pin", "fit", "treatment"):
            if not isinstance(a.get(f), str):
                bad.append(at + "." + f)
        sup = a.get("support")
        if not isinstance(sup, dict) or sup.get("mode") not in ("quotation", "paraphrase") or not isinstance(sup.get("text"), str) \
                or (sup.get("mode") == "quotation" and not has_content(sup.get("text"))):
            bad.append(at + ".support")
        ver = a.get("verification")
        if not isinstance(ver, dict) or ver.get("level") not in ("verified", "partial") or not isinstance(ver.get("basis"), str) \
                or not is_bool(ver.get("opened")) or not is_bool(ver.get("quotationChecked")):
            bad.append(at + ".verification")
        if a.get("signal") not in REC_SIGNALS:
            bad.append(at + ".signal %r" % a.get("signal"))
        if a.get("opinionPart") not in REC_PARTS:
            bad.append(at + ".opinionPart %r" % a.get("opinionPart"))
        if not isinstance(a.get("notes"), list) or not all(has_content(x) for x in a["notes"]):
            bad.append(at + ".notes")
        src = a.get("source")
        if not isinstance(src, dict) or not isinstance(src.get("address"), str) or src.get("kind") not in REC_SOURCE_KINDS \
                or not is_bool(src.get("opened")) or src.get("match") not in REC_MATCHES or src.get("reason") not in REC_REASONS:
            bad.append(at + ".source")
        else:
            addr = src["address"]
            if addr and not app_address_ok(addr):
                bad.append(at + ".source.address refused: %s" % addr)
            if src["kind"] == "none" and addr:
                bad.append(at + ".source: an address with kind none")
            if src["kind"] != "none" and not addr and not src["reason"]:
                bad.append(at + ".source: no address and no reason")
            if addr and src["reason"]:
                bad.append(at + ".source: a reason beside an address")
            if src["match"] and src["kind"] != "search":
                bad.append(at + ".source: a match without a search address")
        if "record" in a:
            r_ = a["record"]
            if not isinstance(r_, dict) or not isinstance(r_.get("address"), str) or (r_["address"] and not app_address_ok(r_["address"])):
                bad.append(at + ".record")
    return bad


def plain_fields(rec):
    """Every P field of the records, with where it is."""
    out = [("proposition", rec["proposition"])]
    if "authorityTypeBasis" in rec:
        out.append(("authorityTypeBasis", rec["authorityTypeBasis"]))
    out += [("limits", x) for x in rec["limits"]] + [("gaps", x) for x in rec["gaps"]]
    for i, a in enumerate(rec["authorities"]):
        at = "authorities[%d]." % i
        out += [(at + "citation", p["text"]) for p in a["citation"]]
        out += [(at + f, a[f]) for f in ("pin", "fit", "treatment")]
        out += [(at + "support", a["support"]["text"]), (at + "basis", a["verification"]["basis"])]
        out += [(at + "notes", x) for x in a["notes"]]
    return out


MD_ADDRESS_LINK_RX = re.compile(r"\[[^\]\n]{0,256}\]\(\s*(?:[a-z][a-z0-9]{0,31}://|//|www\.|mailto:)", re.I)


def unmark(s):
    """A citation as the reader shows it, for comparing the cite's with the record's: the escapes
    the workflow writes for the entry undone, emphasis marks dropped, and the space the entry
    inserts to keep link syntax inert closed up."""
    s = s.replace("*", "")
    for a, b in (("\\<", "<"), ("\\>", ">"), ("\\&", "&"), ("] (", "]("), ("] [", "]["), ("] :", "]:")):
        s = s.replace(a, b)
    return s


# Fixtures for the records (all text synthetic).
PX = "Snake_case *terms* [sic] mean x < y & z \\ w."
QX = "the rule *applies* to snake_case [sic] where x < y & z \\ w"
rx = run({"args": args(authorityType="cases", proposition=PX),
          "search": {"cases": [cand(cc(A)), cand(cc(B), url="")]},
          "verify": {cc(A): vcase(*A, quote=QX, rc=receipt(QX)),
                     cc(B): vcase(*B, pin="5", url="", signal="none", opinionPart="dissent", opinionAuthor="Vale")}})
check(rx["ok"], "the records fixture runs")
ox = rx["out"]
rec = ox["records"]
check(ox["recordsVersion"] == 1 and rec["proposition"] == PX, "a proposition with * _ [ < & and a backslash is carried unchanged")
qa = rec["authorities"][0]
check(qa["support"] == {"mode": "quotation", "text": QX} and ox["cites"][0]["support"]["text"] == QX,
      "a quotation with the same characters is carried unchanged (%r)" % qa["support"])
check("x \\< y" in ox["entry"] and "x < y" not in ox["entry"], "while the entry escapes the quotation's '<' for its reader")
check(qa["citation"] == [{"text": "Alpha v. Beta", "italic": True}, {"text": ", 485 U.S. 58 (1988)", "italic": False}] and qa["pin"] == "62"
      and ox["cites"][0]["citation"] == "*Alpha v. Beta*, 485 U.S. 58, 62 (1988)",
      "an italic case name is its own part, italic, the rest is plain, and the pin is in pin only (%s)" % qa["citation"])
check(qa["verification"] == {"level": "verified", "basis": "opened at the pincite on CAP; quotation checked by script against the fetched text",
                             "opened": True, "quotationChecked": True}, "the verification record (%s)" % qa["verification"])
check(qa["source"] == {"address": "https://static.case.law/x", "kind": "text", "opened": True, "match": "", "reason": ""} and "record" not in qa,
      "a text address read is the source, opened (%s)" % qa["source"])
nb = rec["authorities"][1]
check(nb["source"] == {"address": "", "kind": "none", "opened": False, "match": "", "reason": "none_returned"}
      and ox["cites"][1]["link"]["kind"] == "none", "a cite with no address: kind none, empty address, a listed reason (%s)" % nb["source"])
check(nb["signal"] == "" and "Signal (tentative): none (direct support)." in nb["notes"] and ox["cites"][1]["signal"] == "none",
      "the signal 'none' is '' in the records, and its wording is a note")
check(nb["opinionPart"] == "dissent" and nb["citation"][1]["text"] == ", 500 U.S. 1 (1991) (Vale, J., dissenting)" and nb["pin"] == "5"
      and nb["fit"].endswith("The supporting passage is in a dissent, not the majority."), "an opinion part on the closed list is kept")
check(rec["counts"] == ox["counts"] and rec["limits"] == ox["degradation"] and rec["breadth"] == "leading"
      and rec["authorityTypeBasis"] == "requested", "counts, limits, breadth and the type's basis")

r = run({"args": args(authorityType="cases"), "search": {"cases": [cand(cc(A), url="")]},
         "verify": {cc(A): vcase(*A, url="file:///tmp/alpha.html")}})
src = r["out"]["records"]["authorities"][0]["source"]
check(src == {"address": "", "kind": "none", "opened": False, "match": "", "reason": "not_web_address"},
      "an address that is not a web address: kind none and its reason (%s)" % src)

HC = "Harbor Comm'n, Guidance <Draft> & Notes &amp; Rules § 4(a) (2021), https://harbor.example/g"
rh = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(HC, kind="other")]},
          "verify": {HC: {"exists": True, "kind": "other", "citationText": HC, "opened": True, "textUrl": "https://harbor.example/g",
                          "supports": "partially", "paraphrase": "explaining that [the rule](https://harbor.example/r) applies to x < y",
                          "fit": 'Shown at https://harbor.example/fit-page for the "rule".', "basis": "opened the page", "opinionPart": "n/a",
                          "signal": "Cf."}}})
hc, ha = rh["out"]["cites"][0], rh["out"]["records"]["authorities"][0]
check(hc["citation"] == "Harbor Comm'n, Guidance \\<Draft\\> & Notes \\&amp; Rules § 4(a) (2021)",
      "the cite's citation is escaped for the entry, its address taken out (%r)" % hc["citation"])
check(ha["citation"] == [{"text": "Harbor Comm'n, Guidance <Draft> & Notes &amp; Rules § 4(a) (2021)", "italic": False}],
      "the record's citation has the same words with nothing escaped (%r)" % ha["citation"])
check(ha["support"] == {"mode": "paraphrase", "text": "explaining that the rule applies to x < y"} and "\\<" in hc["paraphrase"],
      "a Markdown link to an address in free text is its words; '<' is not escaped (%r)" % ha["support"])
check(ha["fit"] == "Shown at https://harbor.example/fit-page for the 'rule'." and "(address removed)" in hc["fit"],
      "an address in free text stays as written; an unchecked double quotation mark is still a single one (%r)" % ha["fit"])
check(ha["source"]["address"] == "https://harbor.example/g" and ha["source"]["kind"] == "text" and ha["kind"] == "other"
      and ha["signal"] == "Cf." and ha["opinionPart"] == "n/a", "the source address is the one address field used")

RJ = "Ann Reed, The Harbor Doctrine, 12 Harvard Law Review 100 (2020)"
rj = run({"args": args(authorityType="scholarship"), "search": {"scholarship": [cand(RJ, kind="article", url="https://journal.example/reed")]},
          "verify": {RJ: varticle("Ann Reed", "The Harbor Doctrine", "12", "Harv. L. Rev.", "100", "2020", opened=False, url="")}})
ja = rj["out"]["records"]["authorities"][0]
check(ja["source"] == {"address": "https://journal.example/reed", "kind": "search", "opened": False, "match": "journal", "reason": ""}
      and rj["out"]["cites"][0]["link"]["kind"] == "search", "a search address matched with the journal abbreviated says so (%s)" % ja["source"])
check(ja["citation"] == [{"text": "Ann Reed, ", "italic": False}, {"text": "The Harbor Doctrine", "italic": True},
                         {"text": ", 12 Harv. L. Rev. 100 (2020)", "italic": False}] and ja["pin"] == ""
      and ja["verification"]["level"] == "partial" and ja["verification"]["opened"] is False,
      "an article's title is its italic part; an unopened source carries no pin (%s)" % ja["citation"])

# Every run of this suite: the records validate, agree with the cites and are plain text.
validity, agree, plain, pin_left, blank = [], [], [], [], []
for x in all_runs:
    o = x["out"]
    probs = records_problems(o)
    if probs:
        validity.append((x["_plan_key"], probs[:3]))
        continue
    rec = o["records"]
    if len(rec["authorities"]) != len(o["cites"]) or rec["proposition"] != o["proposition"]:
        agree.append((x["_plan_key"], "count or proposition"))
        continue
    for i, (c, a) in enumerate(zip(o["cites"], rec["authorities"])):
        joined = "".join(p["text"] for p in a["citation"])
        want_source = {"address": c["link"]["url"], "kind": c["link"]["kind"]}
        got_source = {"address": a["source"]["address"], "kind": a["source"]["kind"]}
        problems = []
        if a["rank"] != i + 1 or a["rank"] != c["rank"]:
            problems.append("rank")
        # PLUGIN-1.1: the record's citation is the cite's with the pin part renderCitation
        # inserted (', <pin>', or ' <pin>' after a book's title) taken out, compared after
        # unmark (the entry's escapes undone, emphasis marks dropped), not exactly.
        pin_part = ("" if not c["pincite"] else (" " if c["kind"] == "book" else ", ") + c["pincite"])
        uc, uj = unmark(c["citation"]), unmark(joined)
        if pin_part:
            spots = [i for i in range(len(uc)) if uc.startswith(pin_part, i) and uc[:i] + uc[i + len(pin_part):] == uj]
            if not spots:
                problems.append("citation without its pin %r / %r" % (c["citation"], joined))
            # the pin part as a whole number or range (', 5' is not inside ', 500 U.S. 1'); the same
            # words may occur in the citation itself (pin 12 in ', 12 Example L. Rev. 100'), so the
            # record must hold exactly one fewer of them than the cite: the one renderCitation added
            pin_rx = re.compile(re.escape(pin_part) + r"(?![0-9A-Za-z])")
            if len(pin_rx.findall(uj)) != len(pin_rx.findall(uc)) - 1:
                pin_left.append((x["_plan_key"], i, joined))
        elif uc != uj:
            problems.append("citation %r / %r" % (c["citation"], joined))
        if a["pin"] != c["pincite"]:
            problems.append("pin")
        if want_source != got_source or (c["link"]["kind"] == "none" and a["source"]["reason"] != c["link"]["reason"]):
            problems.append("source %s / %s" % (c["link"], a["source"]))
        if a.get("record", {}).get("address", "") != c["link"]["recordUrl"]:
            problems.append("record")
        if a["verification"]["level"] != c["verification"]["level"] or a["kind"] != c["kind"]:
            problems.append("level or kind")
        if a["support"]["mode"] != c["support"]["type"] or (c["support"]["type"] == "quotation" and a["support"]["text"] != c["support"]["text"]):
            problems.append("support")
        if (c["signal"] if c["signal"] != "none" else "") != a["signal"] or bool(c["studentNote"]) != any(n.startswith("Student note:") for n in a["notes"]):
            problems.append("signal or student note")
        if problems:
            agree.append((x["_plan_key"], i, problems))
    for f in ("limits", "gaps"):
        blank += [(x["_plan_key"], f) for e in rec[f] if not isinstance(e, str) or not e.strip()]
    blank += [(x["_plan_key"], "notes") for a in rec["authorities"] for e in a["notes"] if not isinstance(e, str) or not e.strip()]
    for where, text in plain_fields(rec):
        why = []
        if "(address removed)" in text:
            why.append("an address replaced by words")
        if MD_ADDRESS_LINK_RX.search(text):
            why.append("a Markdown link")
        for esc in ("\\<", "\\>", "\\&"):
            if esc in text and esc not in x["_plan_text"]:
                why.append("the escape " + esc)
        if "\\" in text and "\\" not in x["_plan_text"]:
            why.append("a backslash")
        if "*" in text and "*" not in x["_plan_text"]:
            why.append("an emphasis mark")
        if why:
            plain.append((x["_plan_key"], where, text[:80], why))
check(not validity, "every run's records pass the app validator's rules (%d runs; first failures: %s)" % (len(all_runs), validity[:3]))
check(not agree, "every record agrees with its cite: rank, citation text, pin, address, record, level, support (%s)" % agree[:3])
check(not pin_left and sum(1 for x in all_runs for c in x["out"]["cites"] if c["pincite"]) > 100,
      "no record's citation holds the pin part the cite's citation has (PLUGIN-1.1; %d cites with a pin; %s)"
      % (sum(1 for x in all_runs for c in x["out"]["cites"] if c["pincite"]), pin_left[:3]))
check(not blank, "no empty or white-space-only entry in limits, gaps or any notes list (%s)" % blank[:3])
check(not plain, "no plain field carries an escape, emphasis mark or link the workflow added, or a replaced address (%s)" % plain[:3])
check(sum(len(x["out"]["cites"]) for x in all_runs) > 1000, "and the runs hold many cites (%d)" % sum(len(x["out"]["cites"]) for x in all_runs))

# entry, proposition and cites are byte-identical to what the workflow returned before records
# were added: 45071c6 (plugin 1.6.46), for every plan that version's suite ran. The baseline was
# captured by running that commit's own test_workflow.py against its own workflow; regenerate it
# (FIND_CITE_WRITE_BASELINE=<new file>) or retire it when entry or cites change on purpose.
BASELINE = HERE / "workflow_baseline_45071c6.json"
import os  # noqa: E402
if os.environ.get("FIND_CITE_WRITE_BASELINE"):
    with open(os.environ["FIND_CITE_WRITE_BASELINE"], "x", encoding="utf-8") as fh:
        json.dump({"runs": {x["_plan_key"]: result_hash(x["out"]) for x in all_runs}}, fh, indent=0, sort_keys=True)
base = json.loads(BASELINE.read_text(encoding="utf-8"))["runs"]
seen_keys, differs = set(), []
for x in all_runs:
    k = x["_plan_key"]
    if k in base:
        seen_keys.add(k)
        if result_hash(x["out"]) != base[k]:
            differs.append(k)
check(not differs, "entry, proposition and cites are byte-identical to 45071c6's for every plan it ran (%d differ: %s)" % (len(differs), differs[:5]))
check(seen_keys == set(base), "and every one of its %d plans ran here (%d missing)" % (len(base), len(set(base) - seen_keys)))

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

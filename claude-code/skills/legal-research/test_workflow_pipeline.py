#!/usr/bin/env python3
"""Offline checks of legal-research.workflow.js's pipeline accounting (2026-11-15 review).

Runs the whole workflow under stubbed agents (workflow_harness.mjs; no model, no network) and
asserts what that review found and fixed:

  * a dead triage agent no longer crashes the run with a TypeError; repeated and out-of-range
    triage indices do not read a source twice;
  * a dead reader or survey vector is retried once, and a second death is a named coverage gap:
    the run ends complete_with_limits, Finalize is told, and a selected source nobody read stays
    in the draft's findings as an unread lead;
  * authorities harvested from the read sources reach the draft (they used to be cut by the
    lead cap every time the search leftovers filled it), spread across the read sources;
  * the soft cap is measured from the start of this run, not from the start of the turn;
  * a run's soft cap grows by the cite-check's estimated cost (2,500 per cited authority, at
    most 200k; deep 9,000, at most 720k, since 1.6.26), so a draft that cites many authorities
    gets them all checked; a run that overspent before the check still degrades;
  * read budget (1.6.26): 12 reads lean and 20 deep, three (deep four) per declared issue up to
    16 / 24; triage ranks backups, and a pick that does not open is replaced by the next backup,
    in at most two rounds and within the budget; a user budget no longer shrinks deep mode;
  * deep mode: a refuted authority is labelled refuted, not "verified (3-voter panel)"; one
    voter's negative treatment is not hidden by another's "none found"; a citation correction
    proposed by one voter of three is disclosed, not applied, while one proposed by two is;
  * a cite-check verdict returned under an index the checker was not given cannot overwrite the
    verdict of the checker that was;
  * a source read this run is not stamped direct-full-text on the reader's say-so;
  * readers are told to probe candidate URLs in one call (SKILL.md has said so since 1.6.0).

And the 2026-11-16 change, Finalize as edits:

  * no agent retypes the memo: the result is the draft with the returned edits applied and the
    two appendix sections placed after it, and text no edit names is byte-for-byte the draft's;
  * the Finalize model is whatever args.finalizeModel says and the session model when it is not
    passed (nothing is hard-coded), and Scope and Draft never take the override;
  * with finalizeModel set, a load-bearing authority that failed verification, negative treatment
    of one, and a gap-fill authority each call in the session model for one revision pass before
    Finalize, which is then told not to redo that work; with nothing of the kind there is no
    call-in; args.escalate:false and a dead call-in both leave the items to Finalize;
  * an edit that misquotes the memo gets one repair round; one that still cannot be placed is
    disclosed in the memo, returned in finalize.unappliedEdits, and keeps the run from ending
    "complete"; whitespace and quote-style differences are tolerated; an ambiguous find text is
    refused unless all:true; an edit that would gut the memo is discarded;
  * the deep calibration pass returns edits too.

And the memo link check (1.6.44, with Codex's two reviews): each finding has its own check, and
every links-spec run renders the finished memo with Pandoc's GFM reader (skipped where pandoc is
not installed) and fails if a rendered link is not on links.kept. recount_links.mjs is run on
saved memos.

And an earlier memo to follow up (args.priorMemo, 1.6.48): it is checked first and a file that
cannot be read stops the run; Scope and Draft get its path and the rule; the scouts get only its
authorities, which join the candidates tagged; the memo itself is in no ledger (candidates,
must-read, cited authorities, kept texts, links); the result records its path and hash; and a run
without it carries no trace of it.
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
WORKFLOW = HERE / "legal-research.workflow.js"
HARNESS = HERE / "workflow_harness.mjs"
# Some check messages carry characters outside the Windows ANSI code page (cp1252), which
# Python 3.11 to 3.14 uses for a pipe there: print this test's own lines as UTF-8.
if (sys.stdout.encoding or "").lower().replace("-", "") != "utf8":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


node = shutil.which("node")
if not node:
    print("node not found: legal-research pipeline test skipped")
    sys.exit(0)


# The rendering check (1.6.44, second review): Pandoc's GFM reader, where installed, renders each
# finished memo, and every link it renders must be one the workflow lists as kept (links.kept).
PANDOC = shutil.which("pandoc")
if not PANDOC:
    print("pandoc not found: the checks that render the memo with a GFM reader are skipped")


def rendered_links(md, images=False):
    """(href, words) of every link Pandoc's GFM reader renders from md, HTML anchors included;
    links to a place in the document (#...) left out. [] without pandoc. With images=True, the
    (src, alt) of every image instead."""
    if not PANDOC:
        return []
    from html.parser import HTMLParser
    p = subprocess.run([PANDOC, "-f", "gfm", "-t", "json"], input=md, capture_output=True, text=True, encoding="utf-8")
    ast = json.loads(p.stdout)
    out = []

    def text(x):
        if isinstance(x, list):
            return "".join(text(y) for y in x)
        if isinstance(x, dict):
            t = x.get("t")
            if t == "Str":
                return x["c"]
            if t in ("Space", "SoftBreak", "LineBreak"):
                return " "
            if t == "Code":
                return x["c"][1]
            c = x.get("c")
            return text(c) if isinstance(c, list) else ""
        return ""

    class Anchors(HTMLParser):
        def handle_starttag(self, tag, attrs):
            for k, v in attrs:
                if k == "href" and tag in ("a", "area"):
                    out.append((v or "", "(html)"))
                    break

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            t = x.get("t")
            if t == ("Image" if images else "Link"):
                out.append((x["c"][2][0], text(x["c"][1])))
            if not images and t in ("RawInline", "RawBlock") and x["c"][0] == "html":
                Anchors().feed(x["c"][1])
            for v in x.values():
                walk(v)
    walk(ast["blocks"])
    return [(h, w) for h, w in out if not h.startswith("#")]


def stray_rendered(r):
    """Links the rendered memo has that are not in links.kept (address and words)."""
    norm_h = lambda h: re.sub(r"%2[89]", lambda m: "(" if m.group(0) == "%28" else ")", h.strip(), flags=re.I)
    loose = lambda w: re.sub(r"[\s*_\\`]", "", w)
    kept = [(norm_h(k["url"]), loose(k["words"]), k["kind"]) for k in r["links"].get("kept", [])]
    return [(h, w) for h, w in rendered_links(r["memo"]) if not any(norm_h(h) == ku and (kk == "html" or loose(w) == kw) for ku, kw, kk in kept)]


def unrendered_kept(r):
    """Entries of links.kept that the rendered memo does not render (third review: the reverse of
    stray_rendered, so the kept list names nothing that is not a link)."""
    if not PANDOC:
        return []
    norm_h = lambda h: re.sub(r"%2[89]", lambda m: "(" if m.group(0) == "%28" else ")", h.strip(), flags=re.I)
    loose = lambda w: re.sub(r"[\s*_\\`]", "", w)
    links = [(norm_h(h), loose(w)) for h, w in rendered_links(r["memo"])]
    imgs = [(norm_h(h), loose(w)) for h, w in rendered_links(r["memo"], images=True)]
    out = []
    for k in r["links"].get("kept", []):
        if k["url"].startswith("#"):
            continue
        pool = imgs if k["kind"] == "image" else links
        if (norm_h(k["url"]), loose(k["words"])) not in pool:
            out.append(k)
    return out


def run(scenario, spent="0", extra=None):
    p = subprocess.run([node, str(HARNESS), str(WORKFLOW), scenario, spent, json.dumps(extra or {})], capture_output=True, text=True, encoding="utf-8")
    if p.returncode != 0:
        print(p.stderr[-2000:])
        raise SystemExit("harness failed for scenario %s" % scenario)
    return json.loads(p.stdout.strip().splitlines()[-1])


print("baseline")
r = run("baseline")
check(r.get("exitState") == "complete" and r["degradation"] == [], "a clean run ends complete with nothing to disclose")
check(r["readAgents"] == 12 and r["counts"]["read"] == 12 and r["counts"]["leads"] == 24, "12 reads, 24 unread leads (%s)" % r["counts"])
check(r["harvestedInDraft"] == 8 and r["harvestSources"] == 8,
      "8 of the 24 lead slots carry authorities harvested from the read sources, one per source (%d from %d sources)" % (r["harvestedInDraft"], r["harvestSources"]))
check(any("8 of 24 harvested" in l for l in r["logs"]), "the log reports the harvested leads actually carried")
check(r["readPromptProbes"], "the read prompt tells readers to probe candidate URLs with probe_sources.py")
check(not r["finalMentionsResearchGaps"], "no research-gap block in Finalize when nothing failed")

print("soft cap is baselined")
r = run("baseline", "200000")
check(r["exitState"] == "complete" and r["counts"]["read"] == 12,
      "200k of output tokens spent earlier in the turn does not trim this run's reads (%s, %s)" % (r["exitState"], r["degradation"]))

print("lean cite-check allowance")
verify_agents = lambda r: len([l for l in r["labels"] if l.startswith("verify")])
r = run("many-cites+costly-draft")
check(r["exitState"] == "complete" and r["degradation"] == [] and verify_agents(r) == 6,
      "a lean draft citing 44 authorities after a 150k draft gets all 44 checked (%s, %s, %d chunks)" % (r["exitState"], r["degradation"], verify_agents(r)))
check(any("Soft cap raised by 110000" in l for l in r["logs"]), "the log reports the allowance: 44 x 2,500")
r = run("many-cites+runaway-draft")
check(r["exitState"] == "budget_exhausted" and any("43 citations left unchecked" in d for d in r["degradation"]) and verify_agents(r) == 1,
      "a run that overspent before the check still degrades to the load-bearing cite (%s, %s)" % (r["exitState"], r["degradation"]))
r = run("many-cites+calibrate")
check(any("Soft cap raised by 396000" in l for l in r["logs"]), "deep mode's cap grows too: 44 x 9,000 (1.6.26)")
r = run("baseline")
check(any("Soft cap raised by 5000" in l for l in r["logs"]), "the allowance tracks the citation count: two citations add 5,000")

print("triage")
r = run("triage-null")
check("threw" not in r and r["exitState"] == "complete" and r["readAgents"] == 12, "a dead triage agent falls back to survey order instead of crashing (%s)" % r.get("threw"))
r = run("triage-dupes")
check(r["readAgents"] == 3 and r["distinctReads"] == 3, "repeated and out-of-range indices are dropped: three distinct reads (%d/%d)" % (r["readAgents"], r["distinctReads"]))

print("dead reader")
r = run("flaky-read")
check(r["readAgents"] == 13 and r["counts"]["read"] == 12 and r["exitState"] == "complete", "a reader that dies once is retried and its source is read")
r = run("dead-read")
check(r["exitState"] == "complete_with_limits" and any("never read" in d for d in r["degradation"]) and r["counts"]["readsFailed"] == 1,
      "a reader that dies twice is a coverage gap (%s)" % r["degradation"])
check(r["firstPickInDraft"] and "UNREAD" in r["firstPickLine"], "the source stays in the draft's findings as an unread lead (%s)" % r["firstPickLine"])
check(r["finalMentionsResearchGaps"] and "never read" in r["researchGaps"], "Finalize is told, for the Limits section")

r = run("dead-read")
check(r["counts"]["readsReplacement"] == 1 and r["counts"]["read"] == 12,
      "the dead reader's slot goes to triage's first backup, so 12 sources are still read (%s)" % r["counts"])

print("read budget (1.6.26)")
r = run("baseline")
check(r["triageAsks"] == [12, 12], "lean triage is asked for 12 picks and up to 12 backups (%s)" % r["triageAsks"])
check(r["counts"]["readTarget"] == 12 and r["counts"]["readsReplacement"] == 0 and r["vectorCap"] == 4,
      "lean: 12 planned reads, no replacements when every pick opens, 4 vectors (%s, %d)" % (r["counts"], r["vectorCap"]))
check(any("Read target: 12 sources in full (lean, 2 issues)" in l for l in r["logs"]), "the log states the read target")
r = run("many-issues")
check(r["counts"]["readTarget"] == 16, "six issues raise lean reads to the cap of 16, not 18 (%d)" % r["counts"]["readTarget"])
r = run("calibrate")
check(r["counts"]["readTarget"] == 20 and r["vectorCap"] == 6, "deep: 20 reads, 6 vectors (%d, %d)" % (r["counts"]["readTarget"], r["vectorCap"]))
r = run("calibrate+many-issues")
check(r["counts"]["readTarget"] == 24, "deep with six issues: 24 reads (%d)" % r["counts"]["readTarget"])
r = run("calibrate+budget-1m")
check(r["counts"]["readTarget"] == 20 and r["vectorCap"] == 6,
      "a 1,000k budget no longer shrinks deep mode to 4 vectors and 8 reads (%d, %d)" % (r["counts"]["readTarget"], r["vectorCap"]))
r = run("budget-1m")
check(r["counts"]["readTarget"] == 12 and r["vectorCap"] == 4, "nor lean mode below its own 12 reads (%d, %d)" % (r["counts"]["readTarget"], r["vectorCap"]))

r = run("paywalled")
check(r["counts"]["read"] == 12 and r["counts"]["readsReplacement"] == 10 and r["counts"]["readsAttempted"] == 22,
      "ten picks that do not open are replaced by ten backups, and 12 sources are read (%s)" % r["counts"])
backups = r["readCitations"][12:]
check(len(backups) == 10 and all(not c.startswith("Case v1-") for c in backups) and backups[0].startswith("Case v2-2,"),
      "the replacements are triage's backups, in its order (%s)" % backups[:2])
check(r["exitState"] == "complete_with_limits" and any("10 sources selected for a full read could not be opened; 10 backup reads were tried and 12 of 12 planned reads opened" in d for d in r["degradation"]),
      "the picks that did not open are still a disclosed gap (%s)" % r["degradation"])
check(any("10 of 12 planned reads did not open — reading 10 backup sources (round 1)" in l for l in r["logs"]), "the log reports the replacement round")
r = run("paywalled+paywalled-backup")
check(r["counts"]["readsReplacement"] == 12 and r["counts"]["readsAttempted"] == 24 and r["counts"]["read"] == 11
      and any("(round 2)" in l for l in r["logs"]),
      "a second round replaces backups that also failed, until the 12 replacements are used (%s)" % r["counts"])
r = run("all-paywalled")
check(r["counts"]["readsAttempted"] == 24 and r["counts"]["read"] == 0 and r["counts"]["readsReplacement"] == 12,
      "when nothing opens, replacements stop at the cap: 12 picks + 12 backups, two rounds at most (%s)" % r["counts"])
check(r["exitState"] == "complete_with_limits" and "threw" not in r, "and the run still finishes (%s)" % r["exitState"])
r = run("paywalled+costly-reads")
check(r["exitState"] == "budget_exhausted" and any("replacement reads not attempted (budget)" in d for d in r["degradation"])
      and 0 < r["counts"]["readsReplacement"] < 10,
      "replacements stay within the budget, and the cut is disclosed (%s, %s)" % (r["counts"]["readsReplacement"], r["degradation"]))
r = run("baseline")
check(r["spend"]["outputTokens"] > 0 and r["spend"]["softCap"] == 405000 and r["spend"]["hardCeiling"] is False,
      "the result carries what the budget guard saw: output tokens and the soft cap after raises (%s)" % r["spend"])

print("dead survey vector")
r = run("dead-survey")
check(r["surveyAgents"] == 5 and r["exitState"] == "complete_with_limits" and r["counts"]["surveyLanesFailed"] == 1,
      "a vector that dies twice (one retry) is a coverage gap (%s)" % r["degradation"])
check('search vector "v1" did not run' in r["researchGaps"], "Finalize is told which vector did not run")

print("deep: refuted authority")
r = run("refuted")
check("[unverified | direct-full-text | tier: refuted (3-voter refutation panel)]" in r["citeCheck"] and "tier: verified" not in r["citeCheck"].split("\n")[1],
      "a refuted authority is labelled refuted, not verified")

print("deep: voters differ on treatment")
r = run("treatment")
check("OVERRULED by Omega v. Psi" in r["citeCheck"] and "VOTERS REPORT DIFFERENT TREATMENT" in r["citeCheck"],
      "the adverse-reading voter's overruling reaches Finalize beside the other voter's 'none found'")
check(r["exitState"] == "complete_with_limits" and r["counts"]["panelTreatmentSplits"] == 1, "the split is counted and the run is not plain complete")

print("deep: citation correction")
r = run("correction")
check("[verified |" in r["citeCheck"].split("\n")[1] and "-> Alpha v. Beta, 505" not in r["citeCheck"] and "PROPOSED CORRECTION NOT ADOPTED (voter #2 of 3): Alpha v. Beta, 505 U.S. 100 (1992)" in r["citeCheck"],
      "one voter's correction is disclosed, not applied")
check(r["counts"]["corrected"] == 0 and r["counts"]["panelDisputedCorrections"] == 1 and r["exitState"] == "complete_with_limits", "counted as a disputed correction")
r = run("correction-majority")
check("[needs-correction | direct-full-text | tier: corrected (3-voter refutation panel)]" in r["citeCheck"] and "-> Alpha v. Beta, 500 U.S. 1 (1992)" in r["citeCheck"] and r["counts"]["corrected"] == 1,
      "two voters proposing the same correction (punctuation aside) carry it")

print("cite-check verdict under a foreign index")
r = run("foreign-index")
line9 = [l for l in r["citeCheck"].split("\n") if "Filler9 v. Other" in l]
check(len(line9) == 1 and line9[0].startswith("- [unverified"), "authority 9 keeps the verdict of the checker it was given to (%s)" % (line9[0][:60] if line9 else "missing"))
check(r["counts"]["unverified"] == 1 and r["counts"]["verified"] == 9, "counts follow (%s)" % {k: r["counts"][k] for k in ("verified", "unverified")})

print("source read this run")
r = run("was-read")
line = [l for l in r["citeCheck"].split("\n") if "Case v1-1" in l][0]
check("| authoritative-reproduction |" in line and "direct-full-text" not in line and "research read" in line,
      "basis is the reproduction floor with a note, not direct-full-text (%s)" % line[:70])
# Second live run, 2026-11-16: four of eight read opinions lost the tag because the reader's
# citation carried a pincite, a parallel cite or a parenthetical that the draft's did not.
r = run("was-read+read-pin")
line = [l for l in r["citeCheck"].split("\n") if "Case v1-1" in l][0]
check("| authoritative-reproduction |" in line and "research read" in line,
      "a reader's pincite, parallel cite and parenthetical do not lose the read tag (%s)" % line[:70])
r = run("was-read+read-other")
line = [l for l in r["citeCheck"].split("\n") if "Case v1-1" in l][0]
check("| citation-only |" in line and "research read" not in line, "a different case in the same volume does not gain it (%s)" % line[:70])

OPUS = {"finalizeModel": "opus"}
CAVEAT = "reportedly controls, but that could not be independently confirmed."

print("finalize as edits: the memo is the draft plus edits plus the appendices")
r = run("baseline")
draft, memo = r["draft"], r["memo"]
check("is to the same effect (checked)." in memo and "is to the same effect." not in memo, "the returned edit is applied")
untouched = [l for l in draft.split("\n") if "same effect" not in l]
check(all(l in memo.split("\n") for l in untouched), "every line no edit names is the draft's own, unchanged")
# 1.6.44 (T22): the Limits section now ends with the code-written 'Links to sources' block, so the
# Finalize stub's Limits text is followed by that block alone (it was the memo's last line before).
check(memo.index("## Conclusion") < memo.index("## Table of Authorities") < memo.index("## Limits of this research")
      and memo.split("\n\n**Links to sources.**")[0].endswith("Open-web sources only.") and memo.count("**Links to sources.**") == 1,
      "the Table of Authorities and Limits sections follow the memo's last line, in that order, and the links block ends Limits")
check(r["finalHasEditRules"] and "Return the final memo" not in r["finalMemoSection"], "Finalize is told to return edits, not the memo")
check(r["counts"]["editsApplied"] == 1 and r["counts"]["editsUnapplied"] == 0 and r["exitState"] == "complete", "counted; a clean run is still complete")

print("finalize model")
check(r["optsByLabel"]["Finalize"].get("model") is None and r["finalize"]["model"] == "session model" and r["finalize"]["callIn"].startswith("not applicable"),
      "with no finalizeModel, Finalize inherits the session model and there is no call-in")
r = run("baseline", extra=OPUS)
check(r["optsByLabel"]["Finalize"].get("model") == "opus" and r["finalize"]["model"] == "opus", "finalizeModel reaches the Finalize call")
check(r["optsByLabel"]["Scope"].get("model") is None and r["optsByLabel"]["Draft"].get("model") is None, "Scope and Draft never take the override")
check(r["finalize"]["callIn"] == "not needed" and "finalize:revise" not in r["labels"], "nothing substantive in the cite-check results: no call-in")
r = run("baseline", extra={"finalizeModel": "sonnet"})
check(r["optsByLabel"]["Finalize"].get("model") == "sonnet", "the model is whatever the skill passes; none is hard-coded")

print("call-in: a load-bearing authority fails verification")
r = run("refuted", extra=OPUS)
check(r["labels"].count("finalize:revise") == 1 and r["optsByLabel"]["finalize:revise"].get("model") is None and r["finalize"]["callIn"] == "ran",
      "one revision call, on the session model (no override)")
check("FAILED VERIFICATION" in r["revisePrompt"] and "Alpha v. Beta, 500 U.S. 1 (1991)" in r["revisePrompt"].split("=== ITEMS ===")[1].split("=== MEMO ===")[0]
      and "Gamma v. Delta" not in r["revisePrompt"].split("=== ITEMS ===")[1].split("=== MEMO ===")[0],
      "it is given the failed load-bearing authority and not the ordinary one")
check(CAVEAT in r["memo"] and CAVEAT in r["finalMemoSection"], "its edit is applied before Finalize, which reads the revised memo")
check(r["finalHasAlreadyRevised"] and r["labels"].index("finalize:revise") < r["labels"].index("Finalize"), "Finalize runs after it and is told not to redo that authority")
check(r["finalize"]["callInAuthorities"] == [{"citation": "Alpha v. Beta, 500 U.S. 1 (1991)", "reasons": ["load-bearing authority that FAILED VERIFICATION"]}], "the result names the authority and the reason")
r = run("refuted")
check("finalize:revise" not in r["labels"] and not r["finalHasAlreadyRevised"], "without finalizeModel the same run has no call-in: Finalize is already the session model")
r = run("refuted", extra={"finalizeModel": "opus", "escalate": False})
check("finalize:revise" not in r["labels"] and r["finalize"]["callIn"].startswith("off") and not r["finalHasAlreadyRevised"], "escalate:false leaves the item to Finalize")
r = run("refuted+revise-dead", extra=OPUS)
check(r["labels"].count("finalize:revise") == 2 and r["finalize"]["callIn"].startswith("failed") and not r["finalHasAlreadyRevised"] and CAVEAT not in r["memo"],
      "a call-in that dies twice is reported, and Finalize applies the items itself (%s)" % r["finalize"]["callIn"])

print("call-in: negative treatment, and its absence")
r = run("treatment", extra=OPUS)
check(r["finalize"]["callIn"] == "ran" and "NEGATIVE TREATMENT" in r["revisePrompt"], "one voter's overruling of a load-bearing authority calls in the session model")
r = run("correction-majority", extra=OPUS)
check(r["finalize"]["callIn"] == "not needed", "a corrected citation alone is clerical: no call-in")

print("call-in: gap-fill authorities")
r = run("gapfill", extra=OPUS)
check(r["finalize"]["callIn"] == "ran" and "POST-DRAFT ADDITION" in r["revisePrompt"] and "Needed v. Case, 502 U.S. 3 (1993)" in r["revisePrompt"],
      "an authority retrieved after drafting is woven in by the session model")
check(not r["finalHasPostDraftBullet"] and r["finalHasAlreadyRevised"], "Finalize is not asked to weave it in again")
r = run("gapfill")
check(r["finalHasPostDraftBullet"] and "finalize:revise" not in r["labels"], "without finalizeModel, Finalize weaves it in as before")
check(r["finalHasWeaveRule"], "... and is told to carry it through tables, counts and footnotes")
check("[read this run by a research agent | cite-check: verified]" in r["finalPostDraftSection"], "the addition is listed as a source the run read")

# First live run, 2026-11-16: two gap-fill opinions were added beside tables, counts and a title
# that still described the original eight, and a third, which the gap-fill agent had read in the
# official slip opinion, was called an unread candidate because the checker skipped it.
print("gap-fill: weaving rule, and an addition the cite-check did not confirm")
r = run("gapfill", extra=OPUS)
rp = r["revisePrompt"]
check("* TABLES:" in rp and "* COUNTS:" in rp and "* CITATION STYLE:" in rp and "* NOT CONFIRMED:" in rp, "the call-in is told to carry an addition through tables, counts and footnotes")
check("never describe one as unread" in rp and "Read this run: a research agent opened this source" in rp, "... and that the run read it")
check("The one exception is a" in rp, "... as the stated exception to the lightest-change rule")
r = run("gapfill+gapfill-unverified", extra=OPUS)
reasons = [x for a in r["finalize"]["callInAuthorities"] for x in a["reasons"]]
check(r["finalize"]["callIn"] == "ran" and "POST-DRAFT ADDITION that the cite-check did NOT confirm" in reasons, "an unconfirmed gap-fill authority still goes to the call-in")
check(r["counts"]["unverified"] == 1 and "checked — could not be confirmed (a research agent read the source this run)] Needed v. Case" in r["citeCheck"],
      "it stays unverified, and its label says the run read it")
check(r["finalHasAlreadyRevised"] and not r["finalHasPostDraftBullet"], "Finalize is told it was already handled")
r = run("gapfill+gapfill-unverified")
check("finalize:revise" not in r["labels"] and r["finalHasWeaveRule"] and "[read this run by a research agent | cite-check: unverified]" in r["finalPostDraftSection"],
      "without finalizeModel, Finalize gets the same rule and the same facts")
r = run("gapfill+gapfill-skipped", extra=OPUS)
reasons = [x for a in r["finalize"]["callInAuthorities"] for x in a["reasons"]]
line = next((l for l in r["citeCheck"].splitlines() if "Needed v. Case" in l), "")
check(r["counts"]["unverified"] == 0 and line.startswith("- [verified | authoritative-reproduction |"), "a check the checker skipped is not recorded as a check that failed")
check("the cite-checker reported running no check of its own" in line and "basis rests on this run's research read" in line, "... and the note says whose read the basis rests on")
check("POST-DRAFT ADDITION to weave in" in reasons, "... so it is woven in like any other addition")
r = run("unread-skipped")
line = next((l for l in r["citeCheck"].splitlines() if "Gamma v. Delta" in l), "")
check(r["counts"]["unverified"] == 1 and line.startswith("- [unverified |"), "examined=false does not rescue an authority the run never read")

print("edits that do not match")
r = run("edit-miss")
check(any(l.startswith("finalize:repair") for l in r["labels"]) and "is reportedly to the same effect." in r["memo"] and r["counts"]["editsUnapplied"] == 0 and r["exitState"] == "complete",
      "a misquoted find text gets one repair round and is then applied")
check("it failed because: the find text does not occur in the memo" in r["repairPrompt"], "the repair round is told why the edit failed")
r = run("edit-miss", extra=OPUS)
check([v.get("model") for k, v in r["optsByLabel"].items() if k.startswith("finalize:repair")] == ["opus"], "the repair round runs on the Finalize model")
r = run("edit-unfixable")
check(r["counts"]["editsUnapplied"] == 1 and r["exitState"] == "complete_with_limits" and any("could not be placed" in d for d in r["degradation"]),
      "an edit that still cannot be placed keeps the run from ending complete (%s)" % r["exitState"])
check("**Changes not made automatically.**" in r["memo"] and "- caveat Gamma" in r["memo"] and r["memo"].index("## Limits of this research") < r["memo"].index("Changes not made automatically"),
      "it is disclosed at the end of the memo's Limits section")
check(len(r["finalize"]["unappliedEdits"]) == 1 and r["finalize"]["unappliedEdits"][0]["pass"] == "finalize" and "is to the same effect." in r["memo"],
      "and returned in finalize.unappliedEdits; the sentence it targeted is unchanged")
r = run("edit-tolerant")
check("held that the rule applies." in r["memo"] and not any(l.startswith("finalize:repair") for l in r["labels"]),
      "a find text that differs only in whitespace and quote style is located without a repair round")
r = run("edit-ambiguous")
check("the find text occurs 2 times" in r["repairPrompt"], "a find text that occurs twice is refused")
check(r["memo"].count("The rule appears settled in the cases reviewed.") == 2 and "The rule is settled." not in r["memo"], "all:true replaces every occurrence")
r = run("edit-shrink")
check(r["memo"].startswith(r["draft"]) and r["exitState"] == "complete_with_limits" and any("discarded" in d for d in r["degradation"]),
      "an edit that would cut the memo by more than 40% is discarded and disclosed")
r = run("no-limits")
check("threw" not in r and len([l for l in r["labels"] if l == "Finalize"]) == 2,
      "a Finalize result with no Limits section is not accepted: the pass is tried twice, and the run does not abort")
check(r["memo"].startswith(r["draft"].rstrip()) and r["finalize"]["ran"] is False and r["counts"]["editsApplied"] == 0,
      "after two failed Finalize passes the memo is the draft as written")
check(r["exitState"] == "complete_with_limits" and any("Finalize pass did not run" in d for d in r["degradation"]),
      "... the run ends complete_with_limits and says the pass did not run (%s)" % r["exitState"])
m = r["memo"]
check("## Limits of this research" in m and "**This memo is an unrevised draft.**" in m and "## Table of Authorities" not in m,
      "... its Limits section says it is an unrevised draft, and no Table of Authorities is claimed")
check("Citation-check results, as the checkers returned them" in m and "Alpha v. Beta" in m.split("## Limits of this research")[1],
      "... and lists the cite-check results that were not applied")
check(run("baseline")["finalize"]["ran"] is True, "a run whose Finalize pass ran reports finalize.ran true")

print("deep: calibration returns edits")
r = run("calibrate")
check("The rule appears settled in the cases reviewed. Alpha v. Beta" in r["finalMemoSection"] and r["optsByLabel"]["calibrate:thesis"].get("model") is None,
      "the calibration edit is applied to the draft before Finalize reads it, on the session model")

print("negative-treatment detector (decides the call-in)")
NEG_JS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const block = src.slice(src.indexOf('const NEGATIVE_SIGNAL'), src.indexOf('// ---- Phase 1: scope'));
eval(block.replace(/const (NEGATIVE_SIGNAL|NEGATOR|hasNegativeTreatment)/g, 'var $1'));
console.log(JSON.stringify(JSON.parse(process.argv[2]).map((t) => hasNegativeTreatment(t))));
"""
FIXTURES = [
    ("OVERRULED by Omega v. Psi, 600 U.S. 9 (2023)", True),
    ("abrogated in part by Smith v. Jones, 599 U.S. 1 (2023); scope unconfirmed", True),
    ("citator: Caution — Doe v. Roe, 12 F.4th 3 (9th Cir. 2021) — distinguished", True),
    ("VOTERS REPORT DIFFERENT TREATMENT: voter 1: no negative treatment found | voter 3: overruled by Omega v. Psi", True),
    ("no negative treatment found. Overruled by Omega v. Psi, 600 U.S. 9 (2023).", True),
    ("overruled in part by Omega v. Psi, which did not reach the second holding", True),
    ("no longer good law after Omega v. Psi", True),
    ("no negative treatment found in the citing probe", False),
    ("citator: no Negative/Caution treatment", False),
    ("has not been overruled or questioned; most recent citing opinion in the CourtListener index: 2024-03-01", False),
    ("most recent citing opinion in the CourtListener index: 2019-06-12", False),
    ("", False),
]
p = subprocess.run([node, "-e", NEG_JS, str(WORKFLOW), json.dumps([f[0] for f in FIXTURES])], capture_output=True, text=True, encoding="utf-8")
got = json.loads(p.stdout) if p.returncode == 0 else []
if p.returncode != 0:
    print(p.stderr[-800:])
for (text, want), g in zip(FIXTURES, got or [None] * len(FIXTURES)):
    check(g == want, "%s: %r" % ("negative" if want else "not negative", text[:70]))

print("temporary files: every agent that can save one is told where, and args.scratchDir moves them all")
FILE_AGENTS = ("Scope", "survey:", "read:", "gapfill", "verify:", "refute:")


def temp_prefixes(r):
    return {t["label"]: t["prefix"] for t in r["tempFiles"] if t["label"].startswith(FILE_AGENTS)}


r = run("gapfill+refuted", extra={"runTag": "t1"})
px = temp_prefixes(r)
kinds = {k for k in FILE_AGENTS if any(l.startswith(k) for l in px)}
check(kinds == set(FILE_AGENTS), "scope, survey, read, gap-fill, verify and refute agents all ran (%s)" % sorted(kinds))
check(all(re.fullmatch(r"/tmp/lr-t1-[A-Za-z0-9-]+-", p) for p in px.values()),
      "with no scratchDir each one's prefix is /tmp/lr-<runTag>-<its own slot>- (%s)" % sorted(set(px.values()))[:3])
readers = [p for l, p in px.items() if l.startswith("read:")]
check(len(readers) == r["counts"]["readsAttempted"] == 20 and len(set(readers)) == 20, "the twenty readers of this deep run have twenty different prefixes")
check(len(set(px.values())) == len(px), "no two of these agents share a prefix")
check(r["tmpNamed"] > 0, "the /tmp paths are named in the prompts, as before")
DIR = "/Users/a b/Proj/.dubitante/runs/r1/work/.tmp"
r = run("gapfill+refuted", extra={"runTag": "t1", "scratchDir": DIR + "/"})
px2 = temp_prefixes(r)
check(set(px2) == set(px) and all(p == '"%s/%s"' % (DIR, q[len("/tmp/"):]) for (l, p), (l2, q) in zip(sorted(px2.items()), sorted(px.items()))),
      "with scratchDir the same names sit in that folder, double-quoted because the path has a space")
check(r["tmpNamed"] == 0, "and no prompt names a /tmp path of this workflow")
r = run("gapfill+refuted", extra={"runTag": "t1", "scratchDir": "/runs/r1/work/.tmp"})
check(all(p.startswith("/runs/r1/work/.tmp/lr-t1-") for p in temp_prefixes(r).values()) and r["tmpNamed"] == 0, "a plain path is not quoted")

print("main model (args.mainModel)")
r = run("calibrate")
check(r["optsByLabel"]["Scope"].get("model") is None and r["optsByLabel"]["Draft"].get("model") is None, "unset, Scope and Draft inherit the session model")
r = run("calibrate+refuted", extra={"mainModel": "opus"})
o = r["optsByLabel"]
check(all(o[k]["model"] == "opus" for k in ("Scope", "Draft", "calibrate:thesis", "Finalize")), "set, Scope, Draft, calibration and Finalize run on it (%s)" % {k: o[k]["model"] for k in ("Scope", "Draft", "calibrate:thesis", "Finalize")})
check(r["finalize"]["model"] == "opus" and all(v["model"] in ("opus", "sonnet", "haiku") for v in o.values()), "and no stage is left on the session model")
r = run("refuted", extra={"mainModel": "opus", "finalizeModel": "sonnet"})
check(r["optsByLabel"]["Finalize"]["model"] == "sonnet" and r["optsByLabel"]["finalize:revise"]["model"] == "opus", "finalizeModel still decides Finalize, and the call-in runs on the main model")

# 2026-11-30, private: a question built around a set of OLC opinions had three of them left unread
# by triage. Sources the question names are read whatever triage ranks, outside the read cap.
print("sources the question names")
V39 = "Case v3-9, 109 U.S. 39 (1990)"
r = run("baseline")
check(r["counts"]["mustRead"] == 0 and r["mustRead"] == [] and r["triageMust"] == 0 and not r["triageAsksInAddition"], "a question that names none changes nothing")
r = run("must-read")
check(r["readAgents"] == 14 and r["counts"]["read"] == 14 and r["counts"]["readTarget"] == 14, "the two named sources are read on top of the twelve (%d)" % r["readAgents"])
check(r["readCitations"][:2] == ["Named Opinion A (O.L.C. 1995)", V39], "first, including the one triage did not pick and the one the survey never found (%s)" % r["readCitations"][:2])
check(r["triageMust"] == 2 and r["triageAsksInAddition"] and r["triageAsks"] == [12, 12], "triage is shown them as already selected and still asked for twelve")
check(r["namedReadPrompts"] == 2, "their readers are told the source is named in the question")
check(len(r["draftNamedLines"]) == 2 and all("(read in full)" in l for l in r["draftNamedLines"]), "the draft is shown which findings they are (%s)" % r["draftNamedLines"])
check(r["counts"]["mustRead"] == 2 and r["counts"]["mustReadOpened"] == 2 and r["exitState"] == "complete", "counted, and the run is complete")
r = run("must-read+budget-1m", "930000")
check(r["counts"]["readTarget"] < 14 and r["readCitations"][:2] == ["Named Opinion A (O.L.C. 1995)", V39],
      "a budget that trims the reads does not trim them (%d reads planned)" % r["counts"]["readTarget"])
r = run("must-read+must-paywalled")
check(r["mustRead"][0]["opened"] is False and r["counts"]["mustReadOpened"] == 1 and r["exitState"] == "complete_with_limits", "a named source that will not open is reported as not read")
check(any(d.startswith("A SOURCE NAMED IN THE QUESTION WAS NOT READ: Named Opinion A") for d in r["degradation"]), "as a limit of its own (%s)" % r["degradation"][:1])
check("A SOURCE THE QUESTION NAMES WAS NOT READ: Named Opinion A" in r["researchGaps"] and "Put this FIRST in Limits" in r["researchGaps"], "Finalize is told to put it first in Limits")
check(any("could NOT be opened" in l for l in r["draftNamedLines"]), "and the draft is told to say so")
r = run("must-read+must-other")
check(r["mustRead"][0]["opened"] is False and "A Later Summary of Opinion A (1975)" in r["mustRead"][0]["note"] and r["counts"]["mustReadOpened"] == 1,
      "a reader that could open only a different document has not read the named source (%s)" % r["mustRead"][0]["note"][:70])
check(any(d.startswith("A SOURCE NAMED IN THE QUESTION WAS NOT READ: Named Opinion A") for d in r["degradation"]) and r["exitState"] == "complete_with_limits", "and that is the same limit")
check(r["counts"]["read"] == 14 and not any("Later Summary" in l for l in r["draftNamedLines"]), "what it did read is still a finding, but not marked as the named source")
check(len(r["draftInPlaceLines"]) == 1 and "A Later Summary of Opinion A (1975)" in r["draftInPlaceLines"][0] and "Named Opinion A (O.L.C. 1995)" in r["draftInPlaceLines"][0],
      "and the draft is told which named source it stands in for")
r = run("must-read+must-same")
check(r["readAgents"] == 14 and "Named Opinion A (O.L.C. 1995)" not in r["readCitations"] and r["readCitations"][0] == "Case v1-5, 105 U.S. 15 (1990)",
      "a named source the survey found under another description is read once, from the survey's copy (%s)" % r["readCitations"][:2])
check(len(set(r["readCitations"])) == 14 and not r["draftMentionsNamedA"], "nothing is read twice, and the dropped entry is not carried as an unread lead")

# After the first live run (2026-11-30): a named source the first reader could not read whole gets a
# second reader; a source known only through an analysis tool, or read in part, is not a full read;
# the research process stays out of the memo's body; footnotes are renumbered in order by script.
print("a second try for a source the question names")
r = run("must-read")
check(r["namedRetryPrompts"] == [] and r["counts"]["mustReadRetries"] == 0 and r["counts"]["mustReadInFull"] == 2, "none when every named source was read in full")
r = run("must-read+must-paywalled")
check(len(r["namedRetryPrompts"]) == 1 and "SECOND ATTEMPT AT A SOURCE NAMED IN THE QUESTION" in r["namedRetryPrompts"][0] and "could not open it (paywalled)" in r["namedRetryPrompts"][0],
      "one more reader, told what happened the first time")
check(r["optsByLabel"]["named-retry:Named Opinion A (O.L.C. 1995)"] == {"model": "sonnet", "effort": "medium"} and r["mustRead"][0]["opened"] is False, "and when it fails too the source is still reported as not read")
r = run("must-read+must-paywalled+named-retry-ok")
check(r["mustRead"][0]["opened"] is True and r["mustRead"][0]["basis"] == "full-text" and r["counts"]["mustReadInFull"] == 2 and r["exitState"] == "complete",
      "when it succeeds the named source is read and no limit is raised (%s, %s)" % (r["exitState"], r["degradation"]))
r = run("must-read+must-other+named-retry-ok")
check(r["mustRead"][0]["opened"] is True and r["counts"]["read"] == 15 and len(r["draftNamedLines"]) == 2 and not r["draftInPlaceLines"],
      "what the first reader did open is kept as an ordinary finding (%d read)" % r["counts"]["read"])
r = run("must-read+must-partial")
check(len(r["namedRetryPrompts"]) == 1 and "read it only in part (pp. 1, 4 and 5 of 9; the PDF is a scan)" in r["namedRetryPrompts"][0], "a named source read only in part gets the second reader too")
check(r["mustRead"][0]["opened"] is True and r["mustRead"][0]["basis"] == "partial" and r["counts"]["mustReadInFull"] == 1 and r["exitState"] == "complete_with_limits"
      and any(d.startswith("A SOURCE NAMED IN THE QUESTION WAS READ ONLY IN PART: Named Opinion A") for d in r["degradation"]),
      "and if that fails it is reported as read in part, a limit of its own (%s)" % [d for d in r["degradation"] if "NAMED" in d])
check("A SOURCE THE QUESTION NAMES WAS READ ONLY IN PART" in r["researchGaps"] and any("read IN PART only: pp. 1, 4 and 5 of 9" in l for l in r["draftBasisLines"]), "Finalize and the draft are both told")

print("how a source was read")
r = run("baseline")
check(r["readPromptScan"], "readers are told to read a scanned PDF as page images and to report how they read the source")
check(r["draftBasisLines"] == [] and r["counts"]["citedReadPartial"] == 0 and r["counts"]["citedReadAnalysisOnly"] == 0, "ordinary readers report full text")
r = run("was-read+analysis-read")
check(r["counts"]["citedReadInFull"] == 0 and r["counts"]["citedReadAnalysisOnly"] == 1, "a source known only through an analysis tool is not counted as read in full (%s)" % {k: v for k, v in r["counts"].items() if k.startswith("citedRead")})
check("0 were opened and read in full" in r["limitsCoverage"] and "1 is known only through an analysis tool's account, which is not a read (Case v1-1, 101 U.S. 11 (1990))" in r["limitsCoverage"] and "1 is cited from a search result" in r["limitsCoverage"],
      "and Limits says which (%s)" % r["limitsCoverage"][90:330])
check(len(r["draftBasisLines"]) == 12 and "Midpage analyzeCaseDocument" in r["draftBasisLines"][0], "the draft is told to treat each such finding like an unread source")
check("the research reader had only an analysis tool" in r["citeCheck"] and "basis rests on this run's research read" not in r["citeCheck"], "and the cite-check basis is not raised on the strength of it")

check("[1] [READ IN FULL THIS RUN]" not in r["verifyPrompts"][0] and "Quote: q" not in r["draftFindings"], "a tool summary cannot supply a quotation or exempt the source from checking")
for scenario in ("no-basis", "partial-read", "analysis-read", "embedded-cite",
                 "embedded-history", "read-year-conflict", "read-caption-conflict", "subsection-conflict"):
    r = run("was-read+" + scenario)
    check(r["counts"]["citedReadInFull"] == 0 and "[1] [READ IN FULL THIS RUN]" not in r["verifyPrompts"][0]
          and "basis rests on this run" not in r["citeCheck"], scenario + ": no full-text credit")
    check("unsubstantiated" not in r["draftFindings"], "missing read metadata cannot supply a quote")
r = run("must-read+no-identity")
check(r["counts"]["mustReadRetries"] == 1 and r["counts"]["mustReadInFull"] == 1 and r["exitState"] == "complete_with_limits",
      "a named document requires affirmative identity")
r = run("was-read+partial-read+unread-skipped")
check(r["counts"]["unverified"] == 1 and "not validated (checker skipped)" in r["citeCheck"], "a partial read never rescues a skipped check")
for scenario in ("duplicate-decision", "swapped-decision"):
    r = run(scenario)
    check(r["counts"]["notCheckedAgentFailure"] == 1 and r["exitState"] == "complete_with_limits", scenario + ": no ambiguous verdict wins")
r = run("repeated-gap")
check(r["counts"]["gapFilled"] == 1 and r["exitState"] == "complete" and len([x for x in r["labels"] if x.startswith("gapfill")]) == 1,
      "a repeated request uses one retrieval and one check")
r = run("cited-partial", extra={"readCited": "all"})
check(r["counts"]["citedReadPartial"] == 2 and "PARTIAL" in r["finalReadAfterSection"] and "of them after the draft" not in r["limitsCoverage"],
      "partial post-draft evidence retains its limit")
r = run("cited-wrong-book", extra={"readCited": "all"})
check(r["counts"]["citedReadInFull"] == 0 and r["exitState"] == "complete_with_limits" and "wrong book" not in r["finalReadAfterSection"],
      "a different source without a reporter cannot confirm the draft or supply a quotation")
# The same work written another way is still that work (review of 2027-01-01): a statute with its
# year and no space after the section sign, a verdict whose echoed citation names no other
# authority of its chunk.
r = run("was-read+subsection-respelled")
check("[1] [READ IN FULL THIS RUN]" in r["verifyPrompts"][0], "a statute a reader wrote with its year and other spacing is the statute the draft cites")
r = run("respelled-decision")
check(r["counts"]["notCheckedAgentFailure"] == 0, "a verdict keeps its index when its echoed citation is no other authority of the chunk")

print("the research process stays out of the body")
r = run("gapfill", extra=OPUS)
check(r["draftHasBodyRule"] and r["finalHasBodyRule"] and r["reviseHasBodyRule"], "the Draft, the call-in and Finalize all carry the rule")
check(r["draftHasTitleRule"], "T20: the Draft is told that the memo's first line is a level-one heading naming its subject")

print("footnotes renumbered in order")
r = run("baseline")
check(r["counts"]["footnotesRenumbered"] == 0 and r["memo"].startswith(r["draft"][:40]), "a memo without footnotes is untouched")
r = run("footnotes")
m = r["memo"]
check("controls.[^1]" in m and "(checked).[^2]" in m and "[^2a]" not in m and "[^7]" not in m, "markers are numbered by first appearance")
check(m.index("[^1]: Alpha, 500 U.S. at 4.\n  A second line of the same note.") < m.index("[^2]: Gamma, 501 U.S. at 3; see note 1."), "definitions follow in that order, continuation lines kept, and a cross-reference follows its note")
check(m.index("[^2]: Gamma") < m.index("## Table of Authorities") < m.index("## Limits of this research") and r["counts"]["footnotesRenumbered"] == 3, "the appendices stay after the notes (%d renumbered)" % r["counts"]["footnotesRenumbered"])
check("[^3]: *Supra* note 1, at 5 (same point)." in m, "a note that said Id. of the note before it names that note once another stands between them")

# Second round, 2026-11-30: the three gaps the first live run left open. Whose words a quotation is
# (a dissent parenthetical sat on two majority quotations), later history a checker reports and
# nobody reads (an order vacating a judgment the memo relied on), and a quote check that could
# test 8 of 39 quotations because it could not fetch the sources.
print("passages, with whose words they are")
r = run("must-read")
check(r["readAsksPassages"] == "3" and r["namedAsksPassages"] == "8" and r["draftHasQuoteRule"], "readers are asked for passages with speakers (three; eight for a named source), and the draft is told to quote only those")
check(r["draftPassageLines"] == [] and r["sourceTexts"] == [], "a reader that returns none changes nothing")
r = run("passages")
check(len(r["draftPassageLines"]) == 24 and '  Passage [dissent (Rogers, J.)] @ 31: "I would not reach it"' in r["draftPassageLines"], "each passage reaches the draft with its speaker and its own pinpoint (%d)" % len(r["draftPassageLines"]))
check(len(r["sourceTexts"]) == 12 and r["sourceTexts"][0]["file"].startswith("/tmp/lr-x-") and r["sourceTexts"][0]["citation"].startswith("Case v1-0"), "the result lists the text file each reader kept (%d)" % len(r["sourceTexts"]))
# Windows (1.6.47): a drive-letter path is kept with either separator (check_memo_quotes.py only
# opens it as a file name); a relative name and a drive-relative C:name are still dropped.
r = run("passages+windows-text")
files = [s["file"] for s in r["sourceTexts"]]
check(len(files) == 6 and sum(f.startswith("C:/Users/me/lr-x-") for f in files) == 3 and sum(f.startswith("C:\\Users\\me\\lr-x-") for f in files) == 3,
      "a Windows text file is kept, written C:/... or C:\\... (%s)" % files)

print("later history a checker reports and did not read")
r = run("baseline")
check(r["verifyAsksHistory"] and r["historyPrompts"] == [] and r["counts"]["historyReads"] == 0, "the cite-checker is asked to list it, and with none listed nothing runs")
r = run("refuted")
check(r["refuteAsksHistory"], "the panel's voters are asked too")
r = run("later-history")
check(len(r["historyPrompts"]) == 1 and "rehearing granted and judgment vacated" in r["historyPrompts"][0] and "Alpha v. Beta, 500 U.S. 1 (1991)" in r["historyPrompts"][0],
      "one agent is sent to read the order the checker had not read, and not the one it had (%d)" % len(r["historyPrompts"]))
check(r["optsByLabel"]["history-read:Alpha v. Beta, 500 U.S. 1 (1991)"] == {"model": "sonnet", "effort": "low"}, "on the read model")
check(r["finalHasHistoryBullet"] and "effect on the decision above: judgment-vacated" in r["finalHistorySection"] and 'Operative words: "the judgment be vacated"' in r["finalHistorySection"],
      "without a call-in, Finalize gets what the order did, with its operative words")
check(r["laterHistory"] == [{"authority": "Alpha v. Beta, 500 U.S. 1 (1991)", "order": "Alpha v. Beta, No. 90-1 (U.S. Oct. 15, 1991) (order)", "date": "1991-10-15", "effect": "judgment-vacated", "note": "The judgment was vacated on rehearing."}]
      and r["counts"]["historyReads"] == 1 and r["exitState"] == "complete", "the result reports it")
check({"citation": "Alpha v. Beta, No. 90-1 (U.S. Oct. 15, 1991) (order)", "url": "https://example.org/order", "file": "/tmp/lr-x-hist-order.txt"} in r["sourceTexts"], "and the order's text file is kept for the quote check")
r = run("later-history", extra=OPUS)
reasons = [x for a in r["finalize"]["callInAuthorities"] for x in a["reasons"]]
check(r["finalize"]["callIn"] == "ran" and "LATER HISTORY of this authority, read this run" in reasons and "state its present force accurately" in r["revisePrompt"] and "judgment-vacated" in r["revisePrompt"],
      "with finalizeModel set it goes to the session-model call-in")
check(not r["finalHasHistoryBullet"] and r["finalHasAlreadyRevised"], "and Finalize is not asked to redo it")
r = run("later-history+history-dup")
check(len(r["historyPrompts"]) == 1 and r["counts"]["historyReads"] == 1 and sorted(h["authority"][:5] for h in r["laterHistory"]) == ["Alpha", "Gamma"],
      "one order reported for two decisions in different words is read once and attached to both (%d read, %s)" % (len(r["historyPrompts"]), [h["authority"][:5] for h in r["laterHistory"]]))
r = run("later-history+history-dup+history-vague")
check(len(r["historyPrompts"]) == 1 and r["counts"]["historyReads"] == 1 and r["counts"]["historyReportedUnread"] == 0,
      "a report of the same order with no docket number, and one with only a year, add no reads (%d read, %d unread)" % (len(r["historyPrompts"]), r["counts"]["historyReportedUnread"]))
r = run("later-history+history-dead")
check(r["counts"]["historyReads"] == 0 and r["counts"]["historyReportedUnread"] == 1 and r["finalHasUnreadHistory"] and r["exitState"] == "complete_with_limits"
      and any("could not be read" in d and "later order" in d for d in r["degradation"]),
      "an order nobody could open is a named limit, and Finalize is told not to state it as fact (%s)" % r["degradation"])

# 2026-11-30, private: a lean run cited 44 authorities and had read 7. With args.readCited the
# authorities the draft cites unread are opened after the draft and the memo is corrected to them.
print("read what the draft cites (args.readCited)")
cited_reads = lambda r: [l for l in r["labels"] if l.startswith("cited-read")]
r = run("baseline")
check(r["readCited"] == "off" and not cited_reads(r) and r["counts"]["citedReadsAttempted"] == 0, "off unless asked for")
check(r["counts"]["citedTotal"] == 2 and r["counts"]["citedReadInFull"] == 0 and r["counts"]["citedUnreadAtDraft"] == 2,
      "the result still says how much of what the memo cites was read (%s)" % {k: v for k, v in r["counts"].items() if k.startswith("cited")})
check("of the 2 authorities the memo cites, 0 were opened and read in full" in r["limitsCoverage"] and "2 are cited from a search result" in r["limitsCoverage"],
      "and Finalize is told to open Limits with those numbers (%s)" % r["limitsCoverage"][:120])
r = run("baseline", extra={"readCited": "loadBearing"})
check(len(cited_reads(r)) == 1 and cited_reads(r)[0].startswith("cited-read:Alpha v. Beta"), "loadBearing reads the load-bearing authority only (%s)" % cited_reads(r))
check(r["optsByLabel"][cited_reads(r)[0]] == {"model": "sonnet", "effort": "low"}, "on the read model at low effort")
check(r["labels"].index(cited_reads(r)[0]) > r["labels"].index("Draft"), "after the draft")
cp = r["citedReadPrompts"][0]
check("THE MEMO ALREADY CITES THIS SOURCE, UNREAD" in cp and "WHAT THE MEMO SAYS IT ESTABLISHES: p" in cp and "probe_sources.py" in cp,
      "the reader gets the ordinary read instructions plus what the memo says the source establishes")
check(r["counts"]["citedReadsOpened"] == 1 and r["counts"]["citedReadInFull"] == 1 and r["counts"]["citedReadsNotSupporting"] == 0, "counted (%s)" % r["counts"]["citedReadInFull"])
check("[0] [READ IN FULL THIS RUN] Alpha v. Beta" in "\n".join(p_ for p_ in [r["citeCheck"]]) or "research read of the source" in r["citeCheck"],
      "the cite-check treats it as a source the run read")
check(r["finalHasReadAfterBullet"] and "the source SUPPORTS the memo's statement" in r["finalReadAfterSection"] and "the rule applies narrowly @ 7" in r["finalReadAfterSection"],
      "a source that supports the memo goes to Finalize, with the reader's quote and pin")
check("1 was opened and read in full by a research agent this run (1 of them after the draft was written)" in r["limitsCoverage"], "Limits coverage counts it")
check(r["exitState"] == "complete", "and the run is still complete (%s, %s)" % (r["exitState"], r["degradation"]))
check(any("Soft cap raised by 12000" in l for l in r["logs"]), "the soft cap grows by the pass's planned cost")
r = run("baseline", extra={"readCited": True})
check(r["readCited"] == "loadBearing", "true means loadBearing")
r = run("baseline", extra={"readCited": "all"})
check(len(cited_reads(r)) == 2 and cited_reads(r)[0].startswith("cited-read:Alpha"), "all reads every cited authority no reader opened, the load-bearing first (%s)" % cited_reads(r))
check(r["counts"]["citedReadInFull"] == 2, "both now count as read")
r = run("was-read", extra={"readCited": "all"})
check(len(cited_reads(r)) == 1, "an authority a reader already opened is not read again (%s)" % cited_reads(r))
r = run("gapfill+refuted", extra={"readCited": "all", "runTag": "t1"})
px = {t["label"]: t["prefix"] for t in r["tempFiles"] if t["label"].startswith(("read:", "cited-read:", "gapfill"))}
check(len(set(px.values())) == len(px) and all(p_ for p_ in px.values()), "each post-draft reader has a temporary-file prefix of its own")

print("read what the draft cites: a source that does not support the memo")
r = run("cited-nosupport", extra={"readCited": "all", **OPUS})
reasons = [x for a in r["finalize"]["callInAuthorities"] for x in a["reasons"]]
check(r["finalize"]["callIn"] == "ran" and "READ AFTER DRAFTING: the source DOES NOT SUPPORT the memo's statement" in reasons, "goes to the session-model call-in (%s)" % reasons)
check("The Court reserved the question at 7." in r["revisePrompt"] and "the memo may not cite it for that statement" in r["revisePrompt"], "with the reader's note and the rule for it")
check("Alpha v. Beta" not in r["finalReadAfterSection"] and "Gamma v. Delta" in r["finalReadAfterSection"] and r["finalHasAlreadyRevised"],
      "Finalize gets only the one that supports the memo, and is told the other is already revised")
check(r["counts"]["citedReadsNotSupporting"] == 1, "and it is counted")
r = run("cited-nosupport", extra={"readCited": "all"})
check("finalize:revise" not in r["labels"] and "the source DOES NOT SUPPORT the memo's statement" in r["finalReadAfterSection"], "without finalizeModel, Finalize handles it")

print("read what the draft cites: failures and limits")
r = run("cited-paywalled", extra={"readCited": "all"})
check(r["counts"]["citedReadsOpened"] == 0 and r["counts"]["citedReadInFull"] == 0 and r["exitState"] == "complete_with_limits"
      and any("2 cited authorities could not be opened for the read after drafting" in d for d in r["degradation"]),
      "a cited source that will not open stays unread and is a disclosed gap (%s)" % r["degradation"])
check(not r["finalHasReadAfterBullet"], "and nothing is handed to Finalize as read")
r = run("cited-other", extra={"readCited": "loadBearing"})
check(r["counts"]["citedReadInFull"] == 0 and "[READ IN FULL THIS RUN] Alpha" not in r["citeCheck"] and "DIFFERENT CITATION: Alpha v. Beta, 777 U.S. 9 (1991)" in r["finalReadAfterSection"],
      "a reader that comes back with a different reporter cite does not make the memo's citation a read one")
r = run("many-cites", extra={"readCited": "all"})
check(len(cited_reads(r)) == 40 and any("4 cited authorities beyond the 40-read limit" in d for d in r["degradation"]), "at most 40 in a run, and the rest are disclosed (%d)" % len(cited_reads(r)))
r = run("many-cites+budget-1m", "960000", extra={"readCited": "all"})
check(len(cited_reads(r)) < 40 and r["exitState"] == "budget_exhausted" and any("not read after drafting (budget)" in d for d in r["degradation"]),
      "under a user budget the pass is trimmed to what fits (%d read; %s)" % (len(cited_reads(r)), [d for d in r["degradation"] if "after drafting" in d]))

# ---- Links (1.6.44, T22) -------------------------------------------------------------------------
# Every source the memo cites is linked from an address an agent of the run reported; code takes out
# any address the run does not hold, counts the linked and unlinked authorities, and ends Limits
# with a block that says so. Scenarios in workflow_harness.mjs ('links-*').
# Every form of the block ends its account with this sentence (1.6.44 review).
# Second review: true of a block that lists untied links too.
CAVEAT = ("A link is counted as linking an authority only where its words and the citation after them name that authority alone and the run "
          "holds the link's address for it; the check does not establish that the page at an address is the right one for the source, or that "
          "the address still answers.")
VOUCH = "Each link kept in the text has an address that an agent of this run reported when it searched for, looked up or opened a source"
# Fourth review: the block's last line is the run's check reference, after its account.
REF_LINE = re.compile(r"\n\nLink check reference: [0-9a-f]{16}\.\s*$")


def noref(s):
    """s with the block's closing check-reference line taken off; s itself if it has none."""
    return REF_LINE.sub("", s)


print("links: who is told the rule")
r = run("gapfill", extra=OPUS)
check(r["draftHasLinkRule"] and r["finalHasLinkRule"] and r["reviseHasLinkRule"] and r["finalHasToaLinkRule"],
      "(1) the Draft, the call-in that weaves in a gap-fill find, and Finalize carry the LINKS rule; Finalize links the Table of Authorities")
check(not r["readHasLinkRule"] and not r["gapHasLinkRule"] and r["readAsksPlainCite"],
      "(1, changed) the reading and gap-fill agents are not: they return a plain citation and put the address in url")
check(r["verifyAsksUrl"] and r["draftHasTitleRule"], "the cite-checker copies the lookup script's url into the verdict")
r = run("refuted")
check(r["refuteAsksUrl"], "and so does each refutation voter")
r = run("baseline", extra={"mode": "scholarship"})
check(r["zoteroAsksDoi"], "the Zotero sweep returns the record's URL and DOI")

print("links: what the draft is shown")
r = run("links-bundle")
fl = r["draftFindings"]
line = lambda cid: next((l for l in fl.split("\n\n") if ("] Case %s," % cid) in l), "")
check("\n  URL: \n" in line("v1-5") and "/Users/someone" not in fl, "(2) a finding whose address is a local path has an empty URL line, and the path is nowhere in the Draft's findings")
check("\n  URL: https://doi.org/10.5555/Invented.6\n" in line("v1-6"), "(2) a finding with no address and a DOI shows the doi.org address")
check("\n  URL: https://example.org/read/v10\n" in line("v1-0"), "a finding with a web address shows it as before")

print("links: the check")
r = run("links")
m = r["memo"]
c = r["counts"]
check("The rule is settled in [*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990)." in m, "(3) a link to the address its reader reported is kept as written")
check("See also the commentary and [address removed: not from this run's sources]." in m and "invented.example.net/commentary)" not in m and "](https://example.gov" not in m,
      "(3) an invented inline link keeps its words; an invented bare address becomes the removed-address words")
block = m[m.index("**Links to sources.**"):]
check(block.startswith("**Links to sources.** Of the 3 authorities this memo cites, 1 is linked in its text.")
      and "- Case v1-1, 101 U.S. 11 (1990): not linked in the text; the run's address for it is [example.org](https://example.org/read/v11)." in block
      and "- Avery Cole, *A Book of Invented Things* (1990): the run holds no address for it." in block
      and "2 links were taken out of the memo because their addresses are not ones this run holds." in block
      and "- `https://invented.example.net/commentary` (after: " in block and "- `https://example.gov/made-up` (after: " in block,
      "(3) the block lists Beta with its link, the book with no address, and both removed addresses as code")
check((c["sourcesCited"], c["sourcesLinked"], c["sourcesUnlinked"], c["linksRemoved"]) == (3, 1, 2, 2) and len(r["links"]["removed"]) == 2
      and [u["reason"] for u in r["links"]["unlinked"]] == ["not-used", "no-address"] and r["links"]["unlinked"][0]["url"] == "https://example.org/read/v11",
      "(3) counts cited 3, linked 1, unlinked 2, removed 2; links lists the two (%s)" % {k: c[k] for k in ("sourcesCited", "sourcesLinked", "sourcesUnlinked", "linksRemoved")})
check(r["exitState"] == "complete_with_limits" and any(d.startswith("2 links in the memo had an address this run does not hold") for d in r["degradation"]),
      "(3) a removed link ends the run complete_with_limits, with the line in degradation")
check(m.index("## Limits of this research") < m.index("**Links to sources.**") and noref(m).rstrip().split("\n")[-1].startswith("- `https://example.gov/made-up` (after: ")
      and REF_LINE.search(m) and REF_LINE.search(m).group(0).strip()[-17:-1] == r["links"]["recheck"]["ref"],
      "the block is the last thing in the memo, after Limits, and ends with the run's check reference (the one links.recheck records)")
check("\n  URL: https://example.org/read/v10" in r["citeCheck"] and "Invented Things* (1990)\n  URL" not in r["citeCheck"],
      "Finalize's cite-check results carry the held address under each authority, and none under the book")
check(all(isinstance(v, (int, float)) for v in c.values()), "every count is a number, as the app requires")

r = run("links-keys")
c = r["counts"]
check(c["sourcesLinked"] == 4 and c["linksRemoved"] == 1 and r["links"]["removed"][0]["url"] == "https://example.org/read/v14x",
      "(4) http/https, www, case and a final slash; two CourtListener slugs on one cluster id; a DOI in another case; a fragment: all the same page. A different path is not (%s)" % r["links"])
check("[*Case v1-0*](http://Example.org/read/v10/)" in r["memo"] and "[*Case v1-3*](https://example.org/read/v13#p5)" in r["memo"], "a kept link is left exactly as written")

r = run("links-cap")
check(r["counts"]["sourcesLinked"] == 1 and "[*Case v1-4*](https://static.case.law/us/104/html/0014-01.html)" in r["memo"]
      and [x["url"] for x in r["links"]["removed"]] == ["https://static.case.law/us/999/html/0001-01.html"] and "So is *Omega v. Psi*." in r["memo"],
      "(5) a Caselaw Access Project address is kept when the memo cites that U.S. Reports page, and taken out when it does not")
check("or is the Caselaw Access Project page of a U.S. Reports citation a checker of this run confirmed" in r["memo"], "and the block says where that link's address came from")
check("**Links to sources.** Of the 1 authority this memo cites, 1 is linked in its text." in r["memo"] and "found none that the run does not hold" not in r["memo"],
      "every authority linked but a link taken out: the long block, never the one that says no unheld address was found")

r = run("links-code")
check("`https://invented.example.net/code`" in r["memo"] and "[*Case v1-1*](https://example.org/read/v11) https://invented.example.net/fenced" in r["memo"] and r["counts"]["linksRemoved"] == 0,
      "(6) an address in a code span or a fenced block is not touched")
check(r["counts"]["sourcesLinked"] == 1 and r["links"]["unlinked"] == [{"citation": "Case v1-1, 101 U.S. 11 (1990)", "reason": "not-used", "url": "https://example.org/read/v11"}],
      "(6) and a link there is not counted")

r = run("links-verdict")
check(r["counts"]["sourcesLinked"] == 1 and r["counts"]["linksRemoved"] == 0 and r["exitState"] == "complete",
      "(7) an authority whose only held address is its verdict's lookup url counts as linked")
r = run("links-drafturl")
check(r["counts"]["sourcesLinked"] == 0 and r["counts"]["linksRemoved"] == 1
      and r["links"]["unlinked"][0] == {"citation": "Alpha v. Beta, 500 U.S. 1 (1991)", "reason": "not-used", "url": "https://static.case.law/us/500/html/0001-01.html"},
      "the Draft's own citedAuthorities url is not an address the run holds: the same link is taken out, and the row gives the confirmed cite's CAP page (%s)" % r["links"]["unlinked"])

r = run("links-all")
check(noref(r["memo"]).rstrip().endswith("**Links to sources.** All 2 authorities this memo cites are linked in its text. " + VOUCH + "; a script compared every address in the memo with those and found none that the run does not hold. " + CAVEAT)
      and r["counts"]["sourcesUnlinked"] == 0 and {k: r["links"][k] for k in ("unlinked", "removed", "untied", "html")} == {"unlinked": [], "removed": [], "untied": [], "html": []},
      "(8) every authority linked: the short block, nothing unlinked")
d = run("links-toa-body")
check(d["counts"]["sourcesLinked"] == 0 and "| [*Case v1-1*](https://example.org/read/v11) | held |" in d["memo"],
      "a link in a Table of Authorities that stands in the memo's body is kept and not counted as linking the text")
d = run("links-dropped")
check(d["counts"]["sourcesCited"] == 2 and d["counts"]["sourcesLinked"] == 2 and "Omega" not in d["memo"],
      "an authority the Draft listed that the finished memo does not name is not counted")
plain = run("links-plain")
check(r["exitState"] == plain["exitState"] == "complete" and r["degradation"] == plain["degradation"] == [],
      "(8) and the exit state is what it is without links; unlinked sources alone do not change it")

r = run("links+no-limits")
check(r["finalize"]["ran"] is False and "**Links to sources.** Of the 3 authorities" in r["memo"] and r["counts"]["linksRemoved"] == 2,
      "(9) with Finalize dead twice, the block is still written")

r = run("links-structure")
m = r["memo"]
check("| *Case v1-1* | the rule |" in m and "\n| Authority | Point |\n|---|---|\n" in m, "a link in a table row loses its address and the table stays a table")
check("[^1]: [*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990)." in m and "[^2]: *Case v1-1*, 101 U.S. 11 (1990) ([address removed: not from this run's sources])." in m
      and "The rule is settled.[^1] It is to the same effect elsewhere.[^2]" in m, "footnote markers and definitions are untouched; a held link in a note stays")
check("See *Case v1-0*, a figure, the notes, the record and [above](#discussion)." in m,
      "nested links, an image, a file link and a Zotero link keep their words; a link inside the memo stays")
check("| [*Case v1-0*](https://example.org/read/v10) | checked |" in m and "| *Case v1-1* | checked |" in m and "| [*Case v1-1*](https://example.org/read/v11) | held |" in m
      and r["counts"]["sourcesLinked"] == 1 and r["links"]["unlinked"][0]["reason"] == "not-used",
      "the Table of Authorities keeps held links and loses others, and a link there does not count as linking the text")
check(r["counts"]["linksRemoved"] == 8 and "file:///Users/someone/notes.md" in [x["url"] for x in r["links"]["removed"]], "each address taken out is listed (%d)" % r["counts"]["linksRemoved"])
body = m[:m.index("**Links to sources.**")]
check(not any(h in body for h in ("invented.example.net", "file://", "zotero://")), "nothing unheld is left in the memo's text")

r = run("links-structure+links-twice")
first, second = (x.split("\n\n## Table of Authorities")[0] for x in (r["firstMemo"], r["memo"]))
check(first == second and [x["url"] for x in r["links"]["removed"]] == ["https://invented.example.net/toa"],
      "the check is idempotent: run again on its own output, it changes nothing in the text (only the stub's Table of Authorities link is taken out again)")

r = run("links-reasons")
block = r["memo"][r["memo"].index("**Links to sources.**"):]
check([(u["citation"][:12], u["reason"]) for u in r["links"]["unlinked"]][2:] == [("Robin Hart, ", "zotero-only"), ("Local memo: ", "local-file")]
      and "- Robin Hart, *An Invented Treatise on Remedies* (1991): known from the Zotero library's record only, which gives no address." in block
      and "- Local memo: *Notes on Invented Remedies*: a local file." in block and "/Users/someone" not in r["memo"],
      "a Zotero item with no address and a local file are listed with their reasons, and the path is not printed")

# ---- Links: the 1.6.44 review ---------------------------------------------------------------------
# Each case below is a 'links-spec' run: the draft memo, the authorities the Draft lists, the readers'
# addresses, the checkers' urls and Finalize's answer are given in LINKS_SPEC. Every name and address
# is invented. The standard, in order: no address reaches the memo unless the run holds it; the
# block's numbers and sentences are true; removing a link changes nothing else.
import os  # noqa: E402

HEAD = "# Invented Doctrine\n\n## Discussion\n"
EVIL = "https://evil.example"
C = lambda i: "Case v1-%d, %d U.S. 1%d (1990)" % (i, 100 + i, i)


def spec_env(d):
    """The environment for a links-spec run: the spec goes in a temporary file, because Linux
    refuses a single argument or environment string over 128 KB ('Argument list too long')."""
    import tempfile
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(d, f)
    f.close()
    return dict(os.environ, LINKS_SPEC_FILE=f.name)


def spec(text, cites, extra=None, **kw):
    d = {"memo": HEAD + text, "cites": cites}
    d.update(kw)
    env = spec_env(d)
    p = subprocess.run([node, str(HARNESS), str(WORKFLOW), "links-spec", "0", json.dumps(extra or {})], capture_output=True, text=True, encoding="utf-8",
                       env=env)
    os.unlink(env["LINKS_SPEC_FILE"])
    if p.returncode != 0:
        print(p.stderr[-2000:])
        raise SystemExit("harness failed for a links-spec run")
    r = json.loads(p.stdout.strip().splitlines()[-1])
    m = r["memo"]
    r["body"] = m[len(HEAD):m.index("\n\n## Table of Authorities")] if "\n\n## Table of Authorities" in m else m
    r["block"] = m[m.index("**Links to sources.**"):] if "**Links to sources.**" in m else ""
    # The property (second review), on every links-spec run: what a GFM renderer makes a link of is
    # on the kept list. Reported only when it fails, so the count of checks stays readable.
    stray = stray_rendered(r)
    if stray:
        check(False, "rendered links not on the kept list: %s, in %s" % (stray, ascii(text[:120])))
    # And the reverse (third review): everything on the kept list renders as a link.
    ghost = unrendered_kept(r)
    if ghost:
        check(False, "kept-list entries that do not render: %s, in %s" % (ghost, ascii(text[:120])))
    SPEC_RUNS[0] += 1
    return r


SPEC_RUNS = [0]


def nums(r):
    c = r["counts"]
    return (c["sourcesCited"], c["sourcesLinked"], c["sourcesUnlinked"], c["linksRemoved"])


print("links (review): B1, a kept link is tied to the source its words name")
r = spec("[*Case v1-0*](https://example.org/read/v11), 100 U.S. 10 (1990), holds it. *Case v1-1*, 101 U.S. 11 (1990), agrees.", [C(0), C(1)])
check("[*Case v1-0*]" not in r["body"] and "*Case v1-0*, 100 U.S. 10 (1990), holds it." in r["body"] and nums(r) == (2, 0, 2, 1)
      and r["links"]["removed"] == [{"url": "https://example.org/read/v11", "before": "*Case v1-0*", "reason": "other-source"}],
      "(B1) a link whose words name one authority, on the address held for another, is taken out and listed (%s, %s)" % (nums(r), r["links"]["removed"]))
check("1 link was taken out of the memo because its words name an authority listed for this run and the run does not hold its address for that authority: "
      "it holds it for a different source, or only because the question gave it:\n- `https://example.org/read/v11` (on: *Case v1-0*)" in r["block"],
      "(B1) the block gives the reason in those words")
r = spec("[*Case v1-0*](https://example.org/read/v11), 100 U.S. 10 (1990), holds it. [*Case v1-1*](https://example.org/read/v10), 101 U.S. 11 (1990), agrees.", [C(0), C(1)])
check(nums(r) == (2, 0, 2, 2) and "](" not in r["body"], "(B1) two links with their addresses swapped are both taken out (%s)" % (nums(r),))
r = spec("[the Court's own opinion](https://example.org/read/v10) says so. *Case v1-0*, 100 U.S. 10 (1990).", [C(0)])
check(nums(r) == (1, 0, 1, 0) and r["links"]["untied"] == [{"url": "https://example.org/read/v10", "words": "the Court's own opinion"}]
      and "1 link was kept that the check could not tie to a listed source" in r["block"] and "It is not counted as linking any authority:\n- `https://example.org/read/v10` (on: the Court's own opinion)" in r["block"],
      "(B1) a held address on words that name no listed authority is kept, listed as untied and not counted (%s, %s)" % (nums(r), r["links"]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. [*Id.*](https://example.org/read/v10) at 12.", [C(0)])
check(nums(r) == (1, 0, 1, 0) and len(r["links"]["untied"]) == 1, "(B1) a link on 'Id.' is not counted from the sentence before it (%s)" % (nums(r),))
r = spec("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it.", [C(0)])
check(CAVEAT in r["block"] and r["block"].startswith("**Links to sources.** The one authority this memo cites is linked in its text."), "(B1) the all-linked block says what the check does not establish")
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See [x](%s/a)." % EVIL, [C(0)])
check(CAVEAT in r["block"] and "Of the 1 authority this memo cites, 0 are linked in its text." in r["block"], "(B1) and so does the general block")

print("links (review): B2, address forms")
FORMS = [("escaped colon", "[x](https\\://evil.example/a)"), ("character reference", "[x](https&colon;//evil.example/a)"),
         ("numeric reference", "[y](&#x68;ttps://evil.example/b)"), ("ftp autolink", "<ftp://evil.example/c>"),
         ("mailto autolink", "<mailto:someone@evil.example>"), ("javascript autolink", "<javascript:alert(1)>"),
         ("bare ftp", "ftp://evil.example/d"), ("protocol-relative inline", "[x](//evil.example/e)"),
         ("html attribute", '<a href="//evil.example/g">x</a>'),
         ("image attribute", "<img src='https://evil.example/h.png'>"), ("upper-case scheme", "[x](HTTPS://EVIL.EXAMPLE/i)"),
         ("escaped backtick", "\\`[x](https://evil.example/j)\\`"), ("title", '[x](https://evil.example/k "t")'),
         ("label on two lines", "[x\ny](https://evil.example/l)"), ("javascript inline", "[x](javascript:alert(1))")]
for label, form in FORMS:
    r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See %s here." % form, [C(0)])
    no_tag = not any(t in r["body"] for t in ("<a ", "</a>", "<img", "address removed")) if "attribute" in label else True
    check("evil.example" not in r["body"] and "javascript:" not in r["body"].lower() and r["counts"]["linksRemoved"] >= 1 and no_tag,
          "(B2) %s: taken out of the memo and counted (%s)" % (label, ascii(r["body"][-90:])))
# An HTML tag with an unheld address goes whole (10 review): no tag is left with a placeholder in it.
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See <img alt=\"a chart\" src='https://evil.example/h.png'> and <a href=\"//evil.example/g\">the table</a> here.", [C(0)])
check(r["body"].endswith("holds it. See a chart and the table here.") and r["counts"]["linksRemoved"] == 2,
      "(B2, 10 review) an img with an unheld src becomes its alt text and an <a> with an unheld href its words, closing tag and all (%s)" % ascii(r["body"][-70:]))
# A schemeless destination is a relative path to a browser (second review): its words, counted apart.
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See [x](evil.example/f) and [y](www.evil.example/g) here.", [C(0)])
check(r["body"].endswith("See x and y here.") and r["counts"]["linksRelative"] == 2 and r["counts"]["linksRemoved"] == 0,
      "(B2, second review) a schemeless destination (host-like or www.) is relative: reduced to its words and counted apart (%s)" % ascii(r["body"][-40:]))
# Counted by rendered use (second review): [r] is used once and [s] by nothing, so one removal.
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See [x][r].\n\n[r]: https://evil.example/m \"title\"\n[s]: <//evil.example/n>", [C(0)])
check("evil.example" not in r["body"] and r["counts"]["linksRemoved"] == 1, "(B2) reference definitions, plain and protocol-relative, are taken out; the one use is counted (%s)" % ascii(r["body"][-120:]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n```py `x`\n[x](https://evil.example/o)\n\nand ~~~\n[y](https://evil.example/p)", [C(0)])
check("evil.example" not in r["body"], "(B2) a line that looks like a fence but is not (a backtick in its info string; ~~~ inside a line) is text (%s)" % ascii(r["body"][-160:]))
# An unclosed fence runs to the end of the document, as GFM reads it (second review): its contents
# are code, which no renderer makes a link of, and are left as written.
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n```\n[y](https://evil.example/p)", [C(0)])
check("[y](https://evil.example/p)" in r["memo"] and r["counts"]["linksRemoved"] == 0 and not [h for h, _ in rendered_links(r["memo"]) if "evil" in h],
      "(B2, second review) a link in an unclosed fence is code: left as written, and Pandoc renders no link from it")
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. Code: `https://evil.example/q`.\n\n````\n[x](https://evil.example/r)\n````", [C(0)])
check("`https://evil.example/q`" in r["body"] and "[x](https://evil.example/r)" in r["body"] and r["counts"]["linksRemoved"] == 0,
      "(B2) a code span and a real fenced block are left as written")
r = spec("[*Case v1-0*](https://example.org/read/v10 \"a title, 999 U.S. 1\"), 100 U.S. 10 (1990), holds it. See https://example.org/read/v10'.", [C(0)])
check("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990)" in r["body"] and "a title" not in r["body"] and nums(r)[1] == 1,
      "(B10) a kept link's title is dropped (%s)" % ascii(r["body"][:120]))

print("links (review): B3, no address in code-written text")
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.", ["Case v1-0, 100 U.S. 10 (1990), https://evil.example/s"])
check("evil.example" not in r["block"] and "evil.example" not in json.dumps(r["links"]), "(B3) an address in a listed citation reaches neither the block nor the result (%s)" % ascii(r["block"][-200:]))

print("links (review): B4, counting")
r = spec("[*Case v1-1*](https://example.org/read/v11), 101 U.S. 11 (1990), holds it. *Case v1-0*, 100 U.S. 10 (1990), quotes it.",
         [C(0) + " (quoting Case v1-1, 101 U.S. 11 (1990))", C(1)])
check(nums(r)[:2] == (2, 1), "(B4) a quoting parenthetical in a listed citation does not merge two authorities (%s)" % (nums(r),))
r = spec("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it. *Case v1-1*, 101 U.S. at 14, agrees.", [C(0), C(1)])
check(nums(r)[:2] == (2, 1), "(B4) an authority named only by a short form is counted (%s)" % (nums(r),))
r = spec("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it. *Omega v. Psi*, 999 U.S. 1 (1999), agrees.", [C(0)])
check(r["counts"]["citationsUnlisted"] == 1 and "All " not in r["block"] and "The one authority" not in r["block"]
      and "1 citation in the text matches no authority listed for this run's cite-check, so it is not in that count and was not checked for a link." in r["block"],
      "(B4) a citation that matches no listed authority is counted as unlisted, and the block never says 'All' (%s)" % ascii(r["block"][:300]))
r = spec("[*A Shared Invented Title*](https://example.org/read/v10) (1st ed. 1990) says so; Robin Hart, *A Shared Invented Title* (2d ed. 2001), differs.",
         ["Avery Cole, *A Shared Invented Title* (1st ed. 1990)", "Robin Hart, *A Shared Invented Title* (2d ed. 2001)"])
check(nums(r)[:2] == (2, 0), "(B4) two works sharing a title: a link held for neither links neither (%s)" % (nums(r),))
r = spec("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990). California Penal Code section 187 too.", [C(0), "Cal. Penal Code § 187"])
check(nums(r)[0] == 2, "(B4) a state statute worded differently in the text is counted (%s)" % (nums(r),))
r = spec("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it.", [C(0), C(1)],
         toa="## Table of Authorities\n| Authority | Validation |\n|---|---|\n| Case v1-0, 100 U.S. 10 (1990) | ok |\n| Case v1-1, 101 U.S. 11 (1990) | ok |")
check(nums(r)[0] == 1, "(B4) an authority named only in the Table of Authorities is not counted (%s)" % (nums(r),))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n**Table of Authorities**\n\n| [*Case v1-0*](https://example.org/read/v10) | ok |", [C(0)])
check(nums(r)[:2] == (1, 0), "(B10) a bold 'Table of Authorities' line in the body is read as the table (%s)" % (nums(r),))

print("links (review): B5, set-aside text and the marker guard")
r = spec("See [*Case v1-0* and [x](https://evil.example/t)](https://example.org/read/v10), 100 U.S. 10 (1990).", [C(0)])
check("evil.example" not in r["body"] and not any(0xE000 <= ord(ch) <= 0xE003 for ch in r["memo"])
      and r["links"]["removed"] == [{"url": "https://evil.example/t", "before": "Doctrine Discussion See Case v1-0 and x", "reason": "unheld"}],
      "(B5) an unheld link inside a held one is taken out, and no marker character is published (%s)" % ascii(r["body"][:120]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. Forged: \ue0020\ue003 and \ue000x\ue001.", [C(0)])
check(not any(0xE000 <= ord(ch) <= 0xE003 for ch in r["memo"]), "(B5) marker characters in the draft itself are not published")
r = spec("[*Case v1-0*](https://example.org/read/v1\ue0010), 100 U.S. 10 (1990), holds it.", [C(0)], readUrls={"v1-0": "https://example.org/read/v1\ue0010"})
check(not any(0xE000 <= ord(ch) <= 0xE003 for ch in r["memo"]), "(B5) the final guard: a held address holding a marker character publishes none")

print("links (review): B7, B8, B12")
r = spec("[*Case v1-0*](https://www.courtlistener.com/opinion/777/x/../../evil/), 100 U.S. 10 (1990). [b](https://www.courtlistener.com/opinion/777/case/?q=1)", [C(0)],
         readUrls={"v1-0": "https://www.courtlistener.com/opinion/777/case-v1-0/"})
check(nums(r)[1] == 0 and r["counts"]["linksRemoved"] == 2, "(B7) a CourtListener address with dot segments or a query is not the held page (%s)" % (nums(r),))
r = spec("[*Case v1-0*](https://www.courtlistener.com/opinion/777/case-v1-0/), 100 U.S. 10 (1990).", [C(0)],
         readUrls={"v1-0": "https://www.courtlistener.com/opinion/777/another-slug/"})
check(nums(r)[1] == 1, "(B7) the plain slug form on the same cluster is")
r = spec("[*Case v1-0*](https://draft.example/own), 100 U.S. 10 (1990).", [{"citation": C(0), "url": "https://draft.example/own"}],
         readUrls={"v1-0": ""}, verdictUrls={"Case v1-0": "https://draft.example/own"})
check(nums(r)[1] == 0 and r["counts"]["linksRemoved"] == 1 and all("draft.example" not in p for p in r["verifyPrompts"]),
      "(B8) a checker is not shown the Draft's url, and a verdict url equal to it is not held (%s)" % (nums(r),))
r = spec("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990).", [{"citation": C(0), "url": "https://example.org/read/v10"}])
check(nums(r)[1] == 1, "(B8) the same url reported by the reader is held")
r = spec("[*Case v1-0*](https://static.case.law/us/100/html/0010-01.html), 100 U.S. 10 (1990). [b](http://static.case.law/us/100/html/0010-01.html) "
         "[c](https://static.case.law/US/100/html/0010-01.html) [*Omega v. Psi*](https://static.case.law/us/999/html/0001-01.html), 999 U.S. 1 (1999).", [C(0)])
check(nums(r)[1] == 1 and r["counts"]["linksRemoved"] == 3, "(B12) a CAP page is kept only for a confirmed U.S. Reports cite of a listed authority, https, lower-case path (%s)" % (nums(r),))
r = spec("[*Case v1-0*](https://static.case.law/us/100/html/0010-01.html), 100 U.S. 10 (1990).", [C(0)], unverified=["Case v1-0"])
check(nums(r)[1] == 0 and r["counts"]["linksRemoved"] == 1, "(B12) and not for a listed authority no checker confirmed (%s)" % (nums(r),))

print("links (review): B10, B11, B15")
r = spec("[https://example.org/read/v10](https://example.org/read/v10), 100 U.S. 10 (1990), *Case v1-0*.", [C(0)])
check(r["body"].startswith("[example.org](https://example.org/read/v10)"), "(B10) a label that is itself an address becomes the host (%s)" % ascii(r["body"][:80]))
r = spec("## [*Case v1-0*](https://example.org/read/v10)\n\n*Case v1-0*, 100 U.S. 10 (1990), holds it.", [C(0)])
check("## *Case v1-0*\n" in r["body"] and nums(r)[1] == 0, "(B10) a link on a heading line is reduced to its words")
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds [he](/she) and [shall](a); see e.g.www.x and a/www.y.", [C(0)])
check("holds he and shall; see e.g.www\\.x and a/www\\.y." in r["body"] and r["counts"]["linksRemoved"] == 0 and r["counts"]["linksRelative"] == 2
      and "2 links were reduced to their words because their destinations are relative paths, which a published memo has no base address to resolve against. "
          "They are not in the lists above." in r["block"] and "/she" not in r["block"],
      "(B11, 10 review) a relative link becomes its words, counted apart and not listed as an address; 'www.' after a dot or slash is not an address (%s)" % ascii(r["body"][-80:]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See https://evil.example/o'brien here.", [C(0)])
check("evil.example" not in r["body"] and "brien" not in r["body"], "(B11) an address is taken whole, apostrophe and all")
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.[^1](https://evil.example/u)\n\n[^1]: Note.", [C(0)])
check("holds it.[^1]" in r["body"] and "evil.example" not in r["body"], "(B15) a footnote marker before a link destination stays a marker; the address goes")

print("links (review): B13, edits and links")
LINKED = "[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it."
r = spec(LINKED, [C(0)], edits=[{"find": "*Case v1-0*, 100 U.S. 10 (1990), holds it.", "replace": "*Case v1-0*, 100 U.S. 10 (1990), reportedly holds it.", "why": "w"}])
check("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), reportedly holds it." in r["body"] and not r["unapplied"],
      "(B13) a find given as a link's words applies, and the link is kept")
BEGINS_INSIDE = "the find text begins or ends inside a link: quote the whole link, or none of it"
DROPS_WORDS = "the replacement drops or changes the words of a link in the passage: keep each link's words as they are"
unap = lambda r: [(u["find"], u["reason"]) for u in r["unapplied"]]
r = spec(LINKED, [C(0)], edits=[{"find": "*Case v1-0*, 100 U.S. 10 (1990), holds it.", "replace": "A case, 100 U.S. 10 (1990), holds it.", "why": "w"}])
check(r["body"] == LINKED and unap(r) == [("*Case v1-0*, 100 U.S. 10 (1990), holds it.", DROPS_WORDS)],
      "(B13) an edit that drops a link's words is not applied, for that reason (%s)" % unap(r))
r = spec(LINKED, [C(0)], edits=[{"find": "Case v1-0*, 100", "replace": "X", "why": "w"}])
check(r["body"] == LINKED and unap(r) == [("Case v1-0*, 100", BEGINS_INSIDE)], "(B13) a find that begins inside a link is not applied, for that reason (%s)" % unap(r))
# The same boundary on the direct path (not blocking, review): a find copied as written that
# begins or ends inside a link, or lies wholly in its words, is refused too.
for find, rep in (("Case v1-0", "Case v1-9"), ("v1-0*](https://example.org/read/v10), 100", "v1-9*](https://example.org/read/v10), 100")):
    r = spec(LINKED, [C(0)], edits=[{"find": find, "replace": rep, "why": "w"}])
    check(r["body"] == LINKED and unap(r) == [(find, BEGINS_INSIDE)], "(B13) a find as written inside a link (%r) is refused (%s)" % (find, unap(r)))
r = spec(LINKED, [C(0)], edits=[{"find": "*Case v1-0*", "replace": "*Case v1-0* (as reported)", "why": "w"}])
check(r["body"] == "[*Case v1-0*](https://example.org/read/v10) (as reported), 100 U.S. 10 (1990), holds it." and not r["unapplied"],
      "(B13) a find that is a link's whole words applies, and the link stays on its words (%s)" % ascii(r["body"][:90]))
PAIRING = "the replacement puts a link's address on other words, or its words on another address: keep each link's words and address together"
r = spec(LINKED, [C(0)], edits=[{"find": "[*Case v1-0*](https://example.org/read/v10)", "replace": "[*Case v1-0*](https://evil.example/v)", "why": "w"}])
check("evil.example" not in r["body"] and r["body"] == LINKED and unap(r) == [("[*Case v1-0*](https://example.org/read/v10)", PAIRING)],
      "(B13, second review) an edit cannot put a link's words on another address: refused, for that reason (%s)" % unap(r))
DROPS = "the replacement drops a link the passage holds: keep each link, with its words and its address, as it is"
r = spec(LINKED, [C(0)], edits=[{"find": "[*Case v1-0*](https://example.org/read/v10)", "replace": "*Case v1-0*", "why": "w"}])
check(r["body"] == LINKED and unap(r) == [("[*Case v1-0*](https://example.org/read/v10)", DROPS)],
      "(B13, third review) an edit whose find covers a whole link may not drop the link: refused (%s)" % unap(r))

print("links (review): idempotency on a mixed memo")
MIXED = ("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it. See [x](%s/a), <ftp://evil.example/b>, [he](/she), `https://evil.example/c`, "
         "[*Case v1-0*](https://example.org/read/v11) and [y][r].\n\n[r]: https://evil.example/d\n\n| [*Case v1-1*](https://evil.example/e) | ok |" % EVIL)
first = spec(MIXED, [C(0), C(1)])
second = spec(first["body"], [C(0), C(1)])
check(second["body"] == first["body"] and second["counts"]["linksRemoved"] == 0, "the check run on its own output changes nothing (%s)" % ascii(first["body"][:200]))

print("links (Codex review of 62ca9cd): 7, a shared party or title never ties a link to another source")
FERN, LARK = "Fern v. Pines, 411 F.3d 40 (9th Cir. 2005)", "Lark v. Pines, 412 F.3d 50 (9th Cir. 2005)"
LARK_URL = {"Lark v. Pines": "https://archive.example/lark"}
r = spec("[*Fern v. Pines*](https://archive.example/lark), 411 F.3d 40 (9th Cir. 2005), holds it. *Lark v. Pines*, 412 F.3d 50 (9th Cir. 2005), agrees.", [FERN, LARK], verdictUrls=LARK_URL)
check(nums(r) == (2, 0, 2, 1) and r["links"]["removed"] == [{"url": "https://archive.example/lark", "before": "*Fern v. Pines*", "reason": "other-source"}],
      "(7) a full caption linked to the address held for another case sharing a party is taken out, and neither case counts as linked (%s, %s)" % (nums(r), r["links"]["removed"]))
r = spec("[*Lark v. Pines*](https://archive.example/lark), 412 F.3d 50 (9th Cir. 2005), holds it. *Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005), agrees.", [FERN, LARK], verdictUrls=LARK_URL)
check(nums(r) == (2, 1, 1, 0), "(7) the same address on its own caption is tied (%s)" % (nums(r),))
r = spec("*Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005), and *Lark v. Pines*, 412 F.3d 50 (9th Cir. 2005), differ. [*Pines*](https://archive.example/lark), 412 F.3d at 52, says so.", [FERN, LARK], verdictUrls=LARK_URL)
check(nums(r)[:2] == (2, 1), "(7) a shared party name is settled by the short form after it (%s)" % (nums(r),))
r = spec("*Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005), and *Lark v. Pines*, 412 F.3d 50 (9th Cir. 2005), differ. [*Pines*](https://archive.example/lark) says so.", [FERN, LARK], verdictUrls=LARK_URL)
check(nums(r)[:2] == (2, 0) and r["links"]["untied"] == [{"url": "https://archive.example/lark", "words": "*Pines*"}],
      "(7) a shared party name alone ties to neither: kept, untied, not counted (%s, %s)" % (nums(r), r["links"]))
ARBOR1, ARBOR2 = "Lena Arbor, *The Law of River Records* (1st ed. 1990)", "Lena Arbor, *The Law of River Records* (2d ed. 2001)"
ARBOR_URL = {"(2d ed. 2001)": "https://archive.example/arbor2"}
r = spec("[*The Law of River Records*](https://archive.example/arbor2) (1st ed. 1990) says so; Lena Arbor, *The Law of River Records* (2d ed. 2001), agrees.", [ARBOR1, ARBOR2], verdictUrls=ARBOR_URL)
check(nums(r) == (2, 0, 2, 1) and r["links"]["removed"][0]["reason"] == "other-source"
      and {"citation": ARBOR1, "reason": "no-address", "url": ""} in r["links"]["unlinked"],
      "(7) two editions of one title are two authorities, and the first edition does not keep the second's address (%s, %s)" % (nums(r), r["links"]))
r = spec("*The Law of River Records* (1st ed. 1990) says so; Lena Arbor, [*The Law of River Records*](https://archive.example/arbor2) (2d ed. 2001), agrees.", [ARBOR1, ARBOR2], verdictUrls=ARBOR_URL)
check(nums(r) == (2, 1, 1, 0), "(7) the second edition's address on the second edition is tied (%s)" % (nums(r),))
r = spec("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it. Lena Arbor, *The Law of River Records* (2d ed. 2001), agrees.", [C(0), ARBOR1, ARBOR2], verdictUrls=ARBOR_URL)
check(nums(r)[0] == 2, "(7) a title two listed editions share counts only for the edition the text gives (%s)" % (nums(r),))

print("links (Codex review): 10, every clickable destination is judged or made inert")
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See [map].\n\n[map]:\n    //archive.example/map\n    \"Map\"", [C(0)])
check("archive.example" not in r["body"] and "[map]" not in r["body"] and "See map." in r["body"] and r["counts"]["linksRemoved"] == 1,
      "(10) a reference definition with its destination (and title) on the following lines is taken out, and its use becomes its words (%s)" % ascii(r["body"][-60:]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See <a title=\"Threshold > 3\" href=\"//archive.example/tables\">Table</a>.", [C(0)])
check(r["body"].endswith("holds it. See Table.") and r["counts"]["linksRemoved"] == 1, "(10) an HTML tag whose quoted attribute holds '>' is read whole (%s)" % ascii(r["body"][-60:]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See [exhibit](appendices/record.pdf), [x][r] and <a href=\"appendix/a.html\">the appendix</a>.\n\n[r]: appendices/two.pdf", [C(0)])
check("See exhibit, x and the appendix." in r["body"] and "appendices" not in r["memo"] and r["counts"]["linksRelative"] == 3 and r["counts"]["linksRemoved"] == 0,
      "(10) relative destinations (inline, reference, HTML) become words, are counted apart, and are named nowhere (%s, %s)" % (ascii(r["body"][-80:]), r["counts"]["linksRelative"]))
r = spec("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it. See [exhibit](appendices/record.pdf).", [C(0)])
check(r["block"].startswith("**Links to sources.** Of the 1 authority this memo cites, 1 is linked in its text.") and "1 link was reduced to its words because its destination is a relative path" in r["block"],
      "(10) a relative link reduced keeps the block out of its all-linked form, and the block says so")

print("links (Codex review): 11, the final guard on the block and the result")


def stray_link_forms(r):
    """Link or address forms in the block, beyond the not-used rows' own links (held addresses)."""
    b = re.sub(r"`[^`]*`", "", r["block"])
    for u in r["links"]["unlinked"]:
        if u["url"]:
            b = b.replace("](%s)" % u["url"], "")
    return [f for f in ("](", "<a", "<img", "http", "//", "www.") if f in b] + (["bracket"] if re.search(r"(?<!\\)\[[^\]]*(?<!\\)\]", b.split("\n", 1)[-1]) else [])


r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.", [C(0) + ' <a href="//archive.example/appendix">appendix</a>'])
check("archive.example" not in r["block"] and "<a" not in r["block"] and "<a" not in json.dumps(r["links"]) and not stray_link_forms(r),
      "(11) an HTML anchor in a listed citation reaches neither the block nor links.unlinked (%s, %s)" % (stray_link_forms(r), r["links"]["unlinked"]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n[op]: https://example.org/read/v10", [C(0) + " [op]"])
check("\\[op\\]" in r["block"] and not stray_link_forms(r), "(11) a bracketed word in a listed citation is escaped, so a reference definition in the memo cannot make it a link (%s)" % stray_link_forms(r))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See [x](https://evil.example/a) and [the opinion](https://example.org/read/v10).", [C(0)])
check(not stray_link_forms(r), "(11) the block of a memo with removals and untied links holds no link form of its own (%s)" % stray_link_forms(r))

print("links (Codex review): 12, a bare address ends at a table-cell pipe")
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n|Case|Link|Result|\n|---|---|---|\n|Harbor|https://archive.example/harbor|Granted|", [C(0)])
check(r["body"].endswith("|Harbor|[address removed: not from this run's sources]|Granted|") and r["links"]["removed"][0]["url"] == "https://archive.example/harbor",
      "(12) removing an address in a compact table row keeps the rest of the row (%s)" % ascii(r["body"][-70:]))

print("links (Codex review): 13, reference-style links and addresses from the question")
r = spec("[*Case v1-0*][op], 100 U.S. 10 (1990), holds it. *Case v1-1*, 101 U.S. 11 (1990).\n\n[op]: https://example.org/read/v11", [C(0), C(1)])
check(nums(r) == (2, 0, 2, 1) and "[*Case v1-0*][op]" not in r["body"] and r["links"]["removed"] == [{"url": "https://example.org/read/v11", "before": "*Case v1-0*", "reason": "other-source"}]
      and not r["links"]["untied"],
      "(13) a reference-style link is judged by the words a reader clicks: on the address held for another case it goes (%s, %s)" % (nums(r), r["links"]))
r = spec("[*Case v1-1*][op], 101 U.S. 11 (1990), holds it. [*Case v1-0*][], 100 U.S. 10 (1990), agrees.\n\n[op]: https://example.org/read/v11\n[*case v1-0*]: https://example.org/read/v10", [C(0), C(1)])
check(nums(r) == (2, 2, 0, 0) and not r["links"]["untied"], "(13) a full and a collapsed reference-style link on their own cases are tied (%s, %s)" % (nums(r), r["links"]))
Q = {"question": "What is the rule? A reading list: https://reading.example/list"}
r = spec("[*Case v1-0*](https://reading.example/list), 100 U.S. 10 (1990), holds it.", [C(0)], extra=Q)
check(nums(r) == (1, 0, 1, 1) and r["links"]["removed"] == [{"url": "https://reading.example/list", "before": "*Case v1-0*", "reason": "other-source"}]
      and "or was given in the question" not in r["block"] and "or only because the question gave it" in r["block"],
      "(13) an address held only from the question, on a listed case's caption, is taken out (%s, %s)" % (nums(r), r["links"]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See [the reading list](https://reading.example/list).", [C(0)], extra=Q)
check(r["links"]["untied"] == [{"url": "https://reading.example/list", "words": "the reading list"}] and "or was given in the question" in r["block"],
      "(13) on words that name no listed authority it is kept untied, and the vouch sentence says where it came from (%s)" % r["links"])

print("links (Codex review): 14, only the scheme's own default port is dropped")
for u, linked in (("https://example.org:80/read/v10", 0), ("http://example.org:443/read/v10", 0), ("https://example.org:443/read/v10", 1), ("http://example.org:80/read/v10", 1)):
    r = spec("[*Case v1-0*](%s), 100 U.S. 10 (1990), holds it." % u, [C(0)])
    check(nums(r)[1] == linked and r["counts"]["linksRemoved"] == 1 - linked, "(14) %s is %s the held https://example.org/read/v10 (%s)" % (u, "the same page as" if linked else "not", nums(r)))

print("links (Codex review): 15, the counts")
r = spec("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it. *Fern v. Pines* agrees. Robin Hart, *An Invented Essay*, 12 Example L. Rev. 100 (1990), disagrees.", [C(0), FERN])
check(nums(r)[:3] == (2, 1, 1) and r["counts"]["citationsUnlisted"] == 1 and "1 citation in the text matches no authority listed" in r["block"],
      "(15) a listed case named by its full caption alone, and an unlisted article with a journal cite, are counted (%s, %s)" % (nums(r), r["counts"]["citationsUnlisted"]))
r = spec("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it. Robin Hart, *An Invented Essay*, 12 Example L. Rev. 100, 104 (1990), agrees. *Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005).",
         [C(0), "Robin Hart, *An Invented Essay*, 12 Example L. Rev. 100 (1990)", FERN, "Fern v. Pines, 501 U.S. 80 (2010)"])
check(nums(r)[0] == 3 and r["counts"]["citationsUnlisted"] == 0, "(15) a listed article's journal cite is not unlisted, and a caption two listed authorities share counts neither by itself (%s, %s)" % (nums(r), r["counts"]["citationsUnlisted"]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. Available at <https://example.org/read/v10>.", [C(0)])
check(r["counts"]["linksUntied"] == 1 and len(r["links"]["untied"]) == 1, "(15) one held autolink is recorded once, not by the autolink and bare passes both (%s)" % r["links"]["untied"])
r = spec("![*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it. <img alt=\"*Case v1-0*\" src=\"https://example.org/read/v10\">", [C(0)])
check(nums(r) == (1, 0, 1, 0) and r["body"].startswith("![*Case v1-0*](https://example.org/read/v10)") and "<img" not in r["body"] and r["body"].endswith("holds it. *Case v1-0*") and not r["links"]["untied"],
      "(15) a Markdown image whose source is held is kept as written and does not count as linking; an img tag becomes its alt text (%s)" % (ascii(r["body"]),))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.", [{"citation": C(0), "url": ""}], readUrls={"v1-0": ""}, surveyUrls={"v1-0": ""})
check(r["links"]["unlinked"] == [{"citation": "Case v1-0, 100 U.S. 10 (1990)", "reason": "not-used", "url": "https://static.case.law/us/100/html/0010-01.html"}]
      and "the tool made the address of its Caselaw Access Project page, [static.case.law](https://static.case.law/us/100/html/0010-01.html), from the U.S. Reports citation a checker of this run confirmed." in r["block"]
      and "holds no address" not in r["block"],
      "(15) a confirmed U.S. Reports cite with no reported address is listed with its CAP page, not as holding none (%s)" % r["links"]["unlinked"])

print("links (Codex review): HTML anchors with held addresses")
# Third review: every kept link is one canonical inline Markdown link, so an HTML anchor whose
# address the run holds is rewritten as one and judged like one (the Word export then makes it a
# hyperlink too); an unheld one loses its tags and keeps its words.
r = spec('<a href="https://example.org/read/v10">*Case v1-0*</a>, 100 U.S. 10 (1990), holds it.', [C(0)])
check(nums(r) == (1, 1, 0, 0) and r["body"].startswith('[*Case v1-0*](https://example.org/read/v10), 100') and r["counts"]["linksHtml"] == 1
      and r["links"]["html"] == [{"url": "https://example.org/read/v10", "words": "*Case v1-0*"}]
      and "1 link was written as an HTML anchor to an address the run holds and was rewritten as a Markdown link, judged like any other." in r["block"],
      "(6, third review) an <a> with a held href becomes a Markdown link, judged as one, and the block says so (%s)" % (nums(r),))
r = spec('<a href="https://example.org/read/v11">*Case v1-0*</a>, 100 U.S. 10 (1990), holds it. *Case v1-1*, 101 U.S. 11 (1990).', [C(0), C(1)])
check(nums(r) == (2, 0, 2, 1) and r["links"]["removed"][0]["reason"] == "other-source", "(6, third review) one on the address held for another case is taken out (%s)" % (nums(r),))

print("links (Codex review): idempotency on a mixed memo with the new forms")
MIXED2 = ("[*Fern v. Pines*](https://archive.example/lark), 411 F.3d 40 (9th Cir. 2005), holds it. *Lark v. Pines*, 412 F.3d 50 (9th Cir. 2005). "
          "See [map], [*Lark v. Pines*][lk], [exhibit](appendices/a.pdf), <a title=\"x > y\" href=\"//evil.example/t\">T</a>, <https://archive.example/lark>, "
          "![*Lark*](https://archive.example/lark) and `<a href=\"//evil.example/c\">c</a>`.\n\n|A|B|\n|---|---|\n|Harbor|https://evil.example/h|Granted|\n\n"
          "[map]:\n  //evil.example/m\n[lk]: https://archive.example/lark")
first = spec(MIXED2, [FERN, LARK], verdictUrls=LARK_URL)
second = spec(first["body"], [FERN, LARK], verdictUrls=LARK_URL)
check(second["body"].rstrip() == first["body"].rstrip() and second["counts"]["linksRemoved"] == 0 and second["counts"]["linksRelative"] == 0
      and "evil.example/c" in first["body"] and "evil.example/t" not in first["body"] and "evil.example/m" not in first["body"] and "|Granted|" in first["body"]
      and nums(first)[:2] == (2, 1),
      "the check run on its own output changes nothing, new forms included (%s; %s)" % (nums(first), ascii(first["body"][:400])))

# ---- Links: Codex's second review (f66e28e) ------------------------------------------------------
# One model of what renders: every decision comes from one scan that reads the memo as a GFM
# renderer does, and a last pass escapes whatever would still render as a link and is not kept.
# Every spec() run above and below also renders the finished memo with Pandoc (where installed) and
# fails if it renders a link that is not on links.kept.
FERN2, NORTH = "Fern v. Pines, 412 F.3d 50 (9th Cir. 2005)", "North Fern v. Pines, 411 F.3d 40 (9th Cir. 2005)"
FERN2_URL = {"412 F.3d 50": "https://archive.example/fern"}
print("links (second review): 1, a longer caption is not the listed case it contains")
r = spec("[*North Fern v. Pines*](https://archive.example/fern), 411 F.3d 40 (9th Cir. 2005), holds it.", [NORTH, FERN2], verdictUrls=FERN2_URL)
check(nums(r) == (1, 0, 1, 1) and r["links"]["removed"] == [{"url": "https://archive.example/fern", "before": "*North Fern v. Pines*", "reason": "other-source"}]
      and "](" not in r["body"],
      "(1) 'North Fern v. Pines, 411 F.3d 40' on Fern's address: Fern is not counted as cited, nothing is credited, and the link goes (%s, %s)" % (nums(r), r["links"]["removed"]))
r = spec("[*Fern v. Pines*](https://archive.example/fern), 412 F.3d 50 (9th Cir. 2005), holds it. *North Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005), differs.", [NORTH, FERN2], verdictUrls=FERN2_URL)
check(nums(r)[:3] == (2, 1, 1), "(1) the same address on Fern's own caption and cite is tied (%s)" % (nums(r),))
r = spec("[*Fern v. Pines*](https://archive.example/fern), 411 F.3d 40 (9th Cir. 2005), holds it.", [NORTH, FERN2], verdictUrls=FERN2_URL)
check(nums(r)[1] == 0 and len(r["links"]["untied"]) == 1 and r["counts"]["linksRemoved"] == 0,
      "(1) a caption and a cite that name different listed cases decide nothing: kept untied (%s)" % (nums(r),))
r = spec("[The opinion](https://archive.example/fern), 499 F.3d 9 (9th Cir. 2007), holds it. *Fern v. Pines*, 412 F.3d 50 (9th Cir. 2005), agrees.", [FERN2], verdictUrls=FERN2_URL)
check(r["links"]["removed"] == [{"url": "https://archive.example/fern", "before": "The opinion", "reason": "other-source"}] and nums(r)[1] == 0,
      "(1) words followed by a cite that the address's own source does not have: taken out as held for another source (%s)" % (r["links"]["removed"],))
r = spec("[*North Fern v. Pines*](https://archive.example/fern) holds it, and *Fern v. Pines*, 412 F.3d 50 (9th Cir. 2005), differs.", [FERN2], verdictUrls=FERN2_URL)
check(nums(r)[:2] == (1, 0) and len(r["links"]["untied"]) == 1,
      "(1) with no cite after it, a caption that contains a listed caption is not that case: kept untied, not credited (%s)" % (nums(r),))

print("links (second review): 2, an edition the text gives must agree")
A2 = "Lena Arbor, *The Law of River Records* (2d ed. 2001)"
A1b = "Lena Arbor, *The Law of River Records* (1st ed. 2001)"
A2_URL = {"(2d ed. 2001)": "https://archive.example/arbor2"}
r = spec("Lena Arbor, [*The Law of River Records*](https://archive.example/arbor2) (1st ed. 2001), says so.", [A2], verdictUrls=A2_URL)
check(nums(r)[:2] == (1, 0) and r["links"]["untied"] == [{"url": "https://archive.example/arbor2", "words": "*The Law of River Records*"}] and "The one authority" not in r["block"],
      "(2) the second edition's address on a title followed by '(1st ed. 2001)', the year the same, is kept untied, not credited (%s, %s)" % (nums(r), r["links"]["untied"]))
r = spec("Lena Arbor, [*The Law of River Records*](https://archive.example/arbor2) (2nd ed. 2001), says so.", [A2], verdictUrls=A2_URL)
check(nums(r) == (1, 1, 0, 0), "(2) '2nd ed.' is the '2d ed.' listed: tied (%s)" % (nums(r),))
r = spec("Lena Arbor, [*The Law of River Records*](https://archive.example/arbor2), 1st ed. (2d ed. 2001), says so.", [A1b, A2], verdictUrls=A2_URL)
check(nums(r)[1] == 0 and len(r["links"]["untied"]) == 1, "(2) two editions in the words after a title decide nothing (%s)" % (nums(r),))
r = spec("Lena Arbor, [*The Law of River Records*](https://archive.example/arbor2), 1st ed. (2d ed. 2001), says so.", [A2], verdictUrls=A2_URL)
check(nums(r)[1] == 0 and len(r["links"]["untied"]) == 1, "(2) so do two editions when only one of them is listed (%s)" % (nums(r),))

print("links (second review): 3, definitions: a block quote's is judged, prose that looks like one survives")
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See [m].\n\n> [m]: //archive.example/map", [C(0)])
check("archive.example" not in r["body"] and "See m." in r["body"] and r["links"]["removed"][0]["url"] == "//archive.example/map",
      "(3) a definition inside a block quote is a definition: its unheld address goes and its use becomes its words (%s)" % ascii(r["body"][-60:]))
MOTION = "The clerk entered the ruling:\n[Motion]:\nDenied."
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n" + MOTION, [C(0)])
# Third review: the last pass escapes a "]:" whose "[" starts a line, so the line reads the same
# and can be a definition to no reader; no character is taken out.
check(r["body"].endswith("\n\nThe clerk entered the ruling:\n[Motion\\]:\nDenied.") and r["counts"]["linksRelative"] == 0 and r["counts"]["linksRemoved"] == 0
      and (not PANDOC or "[Motion]:" in subprocess.run([PANDOC, "-f", "gfm", "-t", "plain"], input=r["memo"], capture_output=True, text=True, encoding="utf-8").stdout),
      "(3) '[Motion]:' then 'Denied.' inside a paragraph is prose: kept, escaped, and it reads as written (%s)" % ascii(r["body"][-60:]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n[Motion]:\nDenied.", [C(0)])
check(r["body"].endswith("\n\n\\[Motion]:\nDenied.") and r["counts"]["linksRelative"] == 0,
      "(3) the same two lines as a paragraph of their own (a definition no link uses, with no address) are escaped, never deleted (%s)" % ascii(r["body"][-40:]))

print("links (second review): 4, destinations as a browser reads them")
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See [the `exhibit`](appendices/record.pdf), [exhibit](records/Harbor_(May_(final)).pdf) and <a href=\"example.org/read/v10\">*Case v1-0*</a>.", [C(0)])
check(r["body"].endswith("See the `exhibit`, exhibit and *Case v1-0*.") and r["counts"]["linksRelative"] == 3 and nums(r)[1] == 0,
      "(4) a code label, nested parentheses and a schemeless href are relative: words, counted apart, never credited (%s)" % ascii(r["body"][-60:]))

print("links (second review): 5, counts are of rendered uses")
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See [a][r] and [b][r].\n\n[r]: appendices/two.pdf", [C(0)])
check(r["counts"]["linksRelative"] == 2 and "2 links were reduced to their words" in r["block"], "(5) two uses of one relative definition are two (%s)" % r["counts"]["linksRelative"])
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n[r]: https://evil.example/unused", [C(0)])
check(r["counts"]["linksRemoved"] == 0 and r["counts"]["linksRelative"] == 0 and "evil.example" not in r["body"] and "taken out" not in r["block"],
      "(5) a definition nothing uses renders nothing and is not counted; its unheld address is taken out of the text (%s)" % (nums(r),))

print("links (second review): 6, an HTML anchor's destination is its href")
r = spec('<a data="https://example.org/read/v10" href="https://example.org/read/v11">Case v1-0</a>, 100 U.S. 10 (1990), holds it. *Case v1-1*, 101 U.S. 11 (1990).', [C(0), C(1)])
check(nums(r)[:2] == (2, 0) and r["links"]["html"] == [{"url": "https://example.org/read/v11", "words": "Case v1-0"}],
      "(6) a data attribute before href does not make the anchor link case 0; the anchor earns nothing (%s, %s)" % (nums(r), r["links"]["html"]))
r = spec('<a data="https://evil.example/d" href="https://example.org/read/v10">*Case v1-0*</a>, 100 U.S. 10 (1990), holds it.', [C(0)])
check(r["counts"]["linksRemoved"] == 0 and r["links"]["html"] == [{"url": "https://example.org/read/v10", "words": "*Case v1-0*"}] and "evil.example" not in r["body"],
      "(6) an anchor is judged by its href alone: an address in a data attribute takes nothing out (%s)" % (r["links"],))
r = spec('<a title="example href=appendices/record" href="https://example.org/read/v10">*Case v1-0*</a>, 100 U.S. 10 (1990), holds it.', [C(0)])
check(r["body"].startswith('[*Case v1-0*](https://example.org/read/v10)') and r["counts"]["linksRelative"] == 0,
      "(6) 'href=' inside another attribute's value is not the destination: the held anchor becomes its Markdown link (%s)" % ascii(r["body"][:90]))

print("links (second review): 7, journal cites as the quotation check reads them")
r = spec("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it. Lena Arbor, *Tides*, 12 Harbor L.J. 100 (1990), agrees.", [C(0)])
check(r["counts"]["citationsUnlisted"] == 1 and "The one authority" not in r["block"], "(7) an unlisted '12 Harbor L.J. 100' is counted (%s)" % r["counts"]["citationsUnlisted"])
r = spec("[*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it. Lena Arbor, *Tides*, 12 Harbor L.J. 100 (1990), agrees.", [C(0), "Lena Arbor, *Tides*, 12 Harbor L.J. 100 (1990)"])
check(r["counts"]["citationsUnlisted"] == 0, "(7) and a listed one is not (%s)" % r["counts"]["citationsUnlisted"])

print("links (second review): 8, a bare email address renders nothing")
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. Write to clerk@archive.example for the record.", [C(0) + " (correspondence of harbor@archive.example)"])
check("harbor\\@archive.example" in r["block"] and "clerk\\@archive.example for the record." in r["body"] and not [h for h, _ in rendered_links(r["memo"]) if h.startswith("mailto:")],
      "(8) an email address in the body or in a listed citation is kept as words and made inert (%s)" % ascii(r["block"][-160:]))

print("links (second review): 9, the block's sentences are true of the block")
r = spec("*Reed v. Moss*, 503 U.S. 80 (1992), holds it.", ["Reed v. Moss, 503 U.S. 80 (1992)"], readUrls={"v1-0": ""}, surveyUrls={"v1-0": ""})
check("the tool made the address of its Caselaw Access Project page" in r["block"] and "reported" not in r["block"] and CAVEAT in r["block"],
      "(9) a generated Caselaw Access Project link is said to be made by the tool, and no sentence says an agent reported it (%s)" % ascii(r["block"][:400]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See [the opinion](https://example.org/read/v10).", [C(0)])
check(len(r["links"]["untied"]) == 1 and "ties each link" not in r["block"] and CAVEAT in r["block"],
      "(9) a block that lists an untied link does not say each link is tied")

print("links (second review): 10, an edit that covers a whole link keeps its words on its address")
LARK2 = "Lark v. Reed, 413 F.3d 60 (9th Cir. 2005)"
FERN2_LINKED = "[*Fern v. Pines*](https://archive.example/fern), 412 F.3d 50 (9th Cir. 2005), holds it."
r = spec(FERN2_LINKED, [FERN2, LARK2], verdictUrls=FERN2_URL, edits=[{"find": "[*Fern v. Pines*](https://archive.example/fern), 412 F.3d 50", "replace": "[*Lark v. Reed*](https://archive.example/fern), 413 F.3d 60", "why": "w"}])
check(r["body"] == FERN2_LINKED and unap(r) == [("[*Fern v. Pines*](https://archive.example/fern), 412 F.3d 50", PAIRING)],
      "(10) relabelling a link while keeping its address is refused (%s)" % unap(r))
r = spec(FERN2_LINKED, [FERN2, LARK2], verdictUrls=FERN2_URL, edits=[{"find": "[*Fern v. Pines*](https://archive.example/fern), 412 F.3d 50 (9th Cir. 2005), holds it.", "replace": "[*Fern v. Pines*](https://archive.example/fern), 412 F.3d 50 (9th Cir. 2005), may hold it.", "why": "w"}])
check("may hold it." in r["body"] and not r["unapplied"], "(10) an edit that keeps the link as it is applies")

print("links (second review): 11, credit only for links the Word export makes")
r = spec("[*Fern v. Pines*][f], 412 F.3d 50 (9th Cir. 2005), holds it.\n\n[f]: https://archive.example/fern", [FERN2], verdictUrls=FERN2_URL)
check(nums(r) == (1, 1, 0, 0), "(11) a held reference-style link on its case is credited (md2docx makes it a hyperlink; test_md2docx.py) (%s)" % (nums(r),))
r = spec("*Fern v. Pines*, 412 F.3d 50 (9th Cir. 2005), holds it. The form is `see\n[*Fern v. Pines*](https://archive.example/fern), 412 F.3d 50` here.", [FERN2], verdictUrls=FERN2_URL)
check(nums(r)[1] == 0 and "`see\n[*Fern v. Pines*](https://archive.example/fern), 412 F.3d 50`" in r["body"],
      "(11) a code span that begins on the line before is code: left as written, no credit (%s)" % (nums(r),))

print("links (second review): 12, recounting after a hand edit (recount_links.mjs)")
import tempfile
RECOUNT = HERE / "recount_links.mjs"


def recount(result, memo_text, edited=False):
    with tempfile.TemporaryDirectory() as d:
        out, md = Path(d) / "out.json", Path(d) / "memo.md"
        out.write_text(json.dumps({"result": result}), encoding="utf-8")
        md.write_text(memo_text, encoding="utf-8")
        p = subprocess.run([node, str(RECOUNT), str(out), str(md)] + (["--edited"] if edited else []), capture_output=True, text=True, encoding="utf-8")
        return p.returncode, (json.loads(p.stdout) if p.returncode == 0 else p.stderr)


LARK3 = "Lark v. Reed, 413 F.3d 60 (9th Cir. 2005)"
TWO = FERN2_LINKED + " *Lark v. Reed*, 413 F.3d 60 (9th Cir. 2005), agrees."
r = r1 = spec(TWO, [FERN2, LARK3], verdictUrls=FERN2_URL)
FOOT = "\n---\n\nProduction details\n\nSkill: legal-research @ test\n"
saved = r["memo"].rstrip("\n") + "\n" + FOOT
code, rc = recount(r, saved)
check(code == 0 and rc["counts"]["sourcesCited"] == 2 and rc["counts"]["sourcesLinked"] == 1 and rc["block"] == rc["oldBlock"] and not rc["bodyChanged"] and rc["memo"] == saved,
      "(12) on the memo as the workflow saved it, the recount gives the same block and the same memo, footer kept (%s)" % (rc["counts"] if code == 0 else rc,))
edited = saved.replace(" *Lark v. Reed*, 413 F.3d 60 (9th Cir. 2005), agrees.", "")
code, rc = recount(r, edited)
check(code == 3 and "--edited" in rc and "not the memo this run saved" in rc,
      "(third review) a memo whose text differs from the run's is refused (exit 3) without --edited, and the message names the flag (%s)" % (code,))
code, rc = recount(r, edited, edited=True)
check(code == 0 and rc["counts"]["sourcesCited"] == 1 and rc["counts"]["sourcesLinked"] == 1 and rc["block"].startswith("**Links to sources.** The one authority this memo cites is linked in its text.")
      and rc["memo"].endswith(FOOT) and "Lark" not in rc["block"] and not rc["bodyChanged"],
      "(12) after the Lark sentence is taken out by hand, the recount says 1 of 1 and drops Lark from the block (%s)" % ascii(rc["block"][:160] if code == 0 else rc))
added = saved.replace(" agrees.", " agrees; see [the brief](https://evil.example/brief).")
code, rc = recount(r, added, edited=True)
check(code == 0 and rc["bodyChanged"] and "evil.example/brief" not in rc["memo"].split("**Links to sources.**")[0] and rc["counts"]["linksRemoved"] == 1,
      "(12) a link added by hand to an address the run does not hold is taken out by the recount, which says the text changed (%s)" % (rc["counts"] if code == 0 else rc))
r = spec(TWO + " See [the brief](https://evil.example/brief) and [the map](maps/harbor.pdf).", [FERN2, LARK3], verdictUrls=FERN2_URL)
saved2 = r["memo"].rstrip("\n") + "\n" + FOOT
r2 = r
code, rc = recount(r, saved2)
check(code == 0 and rc["counts"]["linksRemoved"] == 1 and rc["counts"]["linksRelative"] == 1 and "evil.example/brief" in rc["block"] and "1 link was reduced to its words" in rc["block"]
      and rc["block"] == rc["oldBlock"],
      "(12) on the run's own memo, the run's removals stay listed in the recounted block (%s)" % (rc["counts"] if code == 0 else rc,))
code, rc = recount(r, saved2.replace(" *Lark v. Reed*, 413 F.3d 60 (9th Cir. 2005), agrees.", ""), edited=True)
check(code == 0 and rc["counts"]["linksRemoved"] == 0 and rc["counts"]["linksRelative"] == 0 and "evil.example/brief" not in rc["block"]
      and noref(rc["block"]).endswith("These counts were made again after the memo was changed by hand. Before that change the run's own check had taken 1 address out of the memo and "
                               "reduced 1 relative link to its words; they are not listed here, because the list described the memo before the change."),
      "(third review) after a hand edit the run's removal list is not imported as if it described the edited memo; the block gives its count and says so (%s)" % ascii(rc["block"][-300:] if code == 0 else rc))
# Third review, finding 12: another memo is refused, with --edited too.
code, rc = recount(r, "# Alder Counsel\n\nNo authority is available.\n")
check(code == 3, "(third review) another memo given to the recount is refused with exit 3 (%s)" % (code,))
code, rc = recount(r, "# Alder Counsel\n\nNo authority is available.\n", edited=True)
check(code == 3 and "block this run wrote" in rc, "(third review) with --edited too: a memo without the run's block is refused (%s)" % (rc if code else code,))
# Third review, finding 13: text after the block is memo text, checked and counted.
appended = saved.replace(FOOT, "\n## Supplemental analysis\n\n*Lark v. Reed*, 413 F.3d 60 (9th Cir. 2005), also holds; see [the brief](https://evil.example/supp).\n" + FOOT)
code, rc = recount(r1, appended, edited=True)
check(code == 0 and "## Supplemental analysis" in rc["memo"] and "Lark v. Reed*, 413 F.3d 60 (9th Cir. 2005), also holds; see the brief." in rc["memo"]
      and "evil.example/supp" not in rc["memo"].split("**Links to sources.**")[0] + rc["memo"].split("## Supplemental analysis")[1]
      and rc["counts"]["linksRemoved"] == 1 and rc["bodyChanged"] and rc["memo"].endswith(FOOT.lstrip("\n"))
      and rc["memo"].index("**Links to sources.**") < rc["memo"].index("## Supplemental analysis"),
      "(third review) text added after the block is kept as memo text, checked (its unheld link taken out) and counted, and the block takes the old one's place (%s)" % (rc["counts"] if code == 0 else rc,))
only_after = edited.replace(FOOT, "\n## Supplemental analysis\n\n*Lark v. Reed*, 413 F.3d 60 (9th Cir. 2005), agrees.\n" + FOOT)
code, rc = recount(r1, only_after, edited=True)
check(code == 0 and rc["counts"]["sourcesCited"] == 2, "(third review) a citation under a heading after the block counts as cited (%s)" % (rc["counts"] if code == 0 else rc,))
old = dict(r)
old["links"] = {k: v for k, v in r["links"].items() if k != "recheck"}
code, rc = recount(old, saved)
check(code == 2 and "predate" in rc, "(12) an output file from before this change: exit 2, and the message says to note that the counts predate the edit")

print("links (second review): every form at once, rendered and run twice")
MIXED3 = ("[*Fern v. Pines*](https://archive.example/fern), 412 F.3d 50 (9th Cir. 2005), holds it. See [m], [a][r], [b][r], [map][], "
          "<a data=\"https://archive.example/fern\" href=\"//evil.example/a\">A</a>, <a href=\"example.org/x\">B</a>, write to x@evil.example, "
          "www.evil.example/w and [*North Fern v. Pines*](https://archive.example/fern), 411 F.3d 40.\n\n> [m]: //evil.example/m\n\n"
          "[r]: rel/a.pdf\n[map]: https://evil.example/map\n\nA paragraph.\n\n    [indented](https://evil.example/code)\n\n"
          "- item [i](https://evil.example/i) and `[c](https://evil.example/c)`\n\nThe clerk entered the ruling:\n[Motion]:\nDenied.\n\n|A|B|\n|---|---|\n|[t](https://evil.example/t)|ok|")
first = spec(MIXED3, [FERN2, NORTH], verdictUrls=FERN2_URL)
second = spec(first["body"], [FERN2, NORTH], verdictUrls=FERN2_URL)
check(second["body"].rstrip() == first["body"].rstrip() and second["counts"]["linksRemoved"] == 0 and second["counts"]["linksRelative"] == 0 and nums(first)[:2] == (2, 1)
      and "[Motion\\]:\nDenied." in first["body"] and "[indented](https://evil.example/code)" in first["body"] and "`[c](https://evil.example/c)`" in first["body"],
      "every form at once: what renders is judged, code is left, prose survives, and a second run changes nothing (%s; %s)" % (nums(first), ascii(first["body"][:300])))
print("links (third review): Codex's inputs")
FERN1 = "Fern v. Pines, 411 F.3d 40 (9th Cir. 2005)"
F1U = "https://archive.example/fern"
F1V = {"411 F.3d 40": F1U}
A1, A2 = "Lena Arbor, The Law of River Records, 1st ed. (2000)", "Lena Arbor, The Law of River Records (2d ed. 2000)"
r = spec("Lena Arbor, [The Law of River Records](https://archive.example/arbor2), 1st ed. (2000), says so.", [A1, A2], verdictUrls={"2d ed.": "https://archive.example/arbor2"})
check(nums(r)[:2] == (1, 0) and r["links"]["removed"] == [{"url": "https://archive.example/arbor2", "before": "The Law of River Records", "reason": "other-source"}],
      "(1) two editions, the first written outside parentheses and without italics, are two works: the second's address on the first is taken out, 1 cited, 0 linked (%s)" % (nums(r),))
r = spec("[Lark v. Reed](%s), 411 F.3d 40 (9th Cir. 2005), holds it." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[1] == 0, "(2) words that name another case credit nothing, whatever citation follows (%s)" % (nums(r),))
r = spec("*Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005), holds it. [Fern Creek Water District](%s) agreed." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[1] == 0, "(2) words that contain a listed party name and more credit nothing (%s)" % (nums(r),))
r = spec("[Exhibit A](%s) (filed in 2004) was rejected under Fern v. Pines, 411 F.3d 40 (9th Cir. 2005)." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[1] == 0, "(2) a citation after a parenthetical is not read with the link: no credit (%s)" % (nums(r),))
r = spec("[Fern v. Pines](%s) (9th Cir.), 411 F.3d 40 (2005), holds it." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 1), "(2) the full caption alone, in full, still credits its case (%s)" % (nums(r),))
LARK1 = "Lark v. Pines, 412 F.3d 50 (9th Cir. 2005)"
r = spec("[Fern v. Pines](%s) (dissenting opinion), and Lark v. Pines, 412 F.3d 50 (9th Cir. 2005), differ. Fern v. Pines, 411 F.3d 40 (9th Cir. 2005)." % F1U, [FERN1, LARK1], verdictUrls=F1V)
check(nums(r)[:2] == (2, 1), "(2) a citation that does not start directly after the link is not read with it: a later cite of another case does not unsettle the caption (%s)" % (nums(r),))
r = spec("[*Pines*](%s), 411 F.3d at 42, holds it. *Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005)." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 1), "(2) a party name that is the case's short form, with the short cite directly after it, credits its case (%s)" % (nums(r),))
r = spec("Alder Code § 7(a) applies. [Alder Code § 7(b)](https://law.example/alder7a) differs.", ["Alder Code § 7(a)", "Alder Code § 7(b)"], verdictUrls={"§ 7(a)": "https://law.example/alder7a"})
check(nums(r)[:2] == (2, 0) and r["links"]["removed"] and r["links"]["removed"][0]["reason"] == "other-source",
      "(3) a section keys on its subsection: § 7(b)'s words on § 7(a)'s address are taken out (%s)" % (nums(r),))
r = spec("[Alder Code § 7(a)](https://law.example/alder7a) applies.", ["Alder Code § 7(a)", "Alder Code § 7(b)"], verdictUrls={"§ 7(a)": "https://law.example/alder7a"})
check(nums(r)[:2] == (1, 1), "(3) and § 7(a) on its own address is credited (%s)" % (nums(r),))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. Ivy Code § 52 agrees, as does 42 U.S.C. § 1983(a).", [C(0)])
check(r["counts"]["citationsUnlisted"] == 2, "(3) unlisted section cites are counted: a code's section and a U.S.C. section (%s)" % (nums(r),))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See [Ruling].\n\n## [Ruling]: Denied.", [C(0)])
check("See [Ruling]." in r["body"] and "## [Ruling\\]: Denied." in r["body"] and (not PANDOC or "Denied." in subprocess.run([PANDOC, "-f", "gfm", "-t", "plain"], input=r["memo"], capture_output=True, text=True, encoding="utf-8").stdout),
      "(4) an ATX heading is never read as a definition: its words stay and the prose use stays (%s)" % ascii(r["body"][-50:]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n|A|\n|---|\n|B|\n[Record\nfile](//harbor.example/brief)", [C(0)])
check("harbor.example" not in r["body"] and r["counts"]["linksRemoved"] == 1, "(5) a paragraph straight after a table is read as one: its unheld link is taken out (%s)" % ascii(r["body"][-40:]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n|A|\n|---|\n|B|\n[Record\nfile](appendices/doc.pdf)", [C(0)])
check("appendices" not in r["body"] and r["counts"]["linksRelative"] == 1, "(5) and its relative link reduced to its words (%s)" % ascii(r["body"][-40:]))
r = spec("*Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005), holds it.\n\n[^9]: [Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005)." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[1] == 0 and not any(w == "Fern v. Pines" for _, w in rendered_links(r["memo"])), "(6) a link in a footnote nothing refers to renders nothing and credits nothing (%s)" % (nums(r),))
r = spec("*Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005), holds it.[^1]\n\n[^1]: [Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005)." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 1), "(6) the same footnote, referred to, credits its link (%s)" % (nums(r),))
r = spec("*Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005), holds it.\n\n|A|\n|---|\n|x|[Fern v. Pines](%s), 411 F.3d 40|" % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[1] == 0 and not any(w == "Fern v. Pines" for _, w in rendered_links(r["memo"])), "(6) a cell beyond the header's width renders nothing and credits nothing (%s)" % (nums(r),))
r = spec("The cutoff applies.[^1]\n\n## Table of Authorities\n\n[^1]: [Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005)." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 1), "(6) a footnote the body refers to counts wherever its definition stands, below the Table of Authorities too (%s)" % (nums(r),))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. <!-- Fern v. Pines, 411 F.3d 40 (9th Cir. 2005) [x](https://evil.example/c) -->", [C(0), FERN1])
check(nums(r)[0] == 1 and "<!--" not in r["body"] and "evil.example" not in r["memo"], "(6) a citation in an HTML comment is not a citation; the comment, which renders nothing, is taken out (%s)" % (nums(r),))
U7 = "https://archive.example/f?x=1&y=2"
r = spec('<a href="https://archive.example/f?x=1&amp;amp;y=2">Fern v. Pines</a>, 411 F.3d 40 (9th Cir. 2005), holds it.', [FERN1], verdictUrls={"411 F.3d 40": U7})
check(not any("&amp;" in h for h, _ in rendered_links(r["memo"])) and all(h == U7 for h, _ in rendered_links(r["memo"]) if "archive.example/f" in h) and nums(r)[1] == 0,
      "(7) an anchor's address is decoded once: '&amp;amp;' is not the held '&', so it is no held address (%s)" % (rendered_links(r["memo"]),))
r = spec('<a href="https://archive.example/f?x=1&amp;y=2">Fern v. Pines</a>, 411 F.3d 40 (9th Cir. 2005), holds it.', [FERN1], verdictUrls={"411 F.3d 40": U7})
check(nums(r)[:2] == (1, 1) and r["body"].startswith("[Fern v. Pines](https://archive.example/f?x=1&y=2)"), "(7) decoded once, '&amp;' is the held '&': the anchor becomes its Markdown link (%s)" % ascii(r["body"][:60]))
r = spec('*Case v1-0*, 100 U.S. 10 (1990), holds it. <a href="https://port.example/letter">The letter</a> says so.', [C(0)], {"question": "Read https://port.example/letter please"})
check("or was given in the question" in r["block"] and "[The letter](https://port.example/letter)" in r["body"],
      "(8) an anchor to an address only the question gave: the block's provenance sentence says the question gave it (%s)" % ascii(r["block"][:300]))
T9 = "[Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005), holds it." % F1U
r = spec(T9, [FERN1], verdictUrls=F1V, edits=[{"find": "[Fern v. Pines](%s)" % F1U, "replace": "the court", "why": "w"}])
check(r["body"] == T9 and unap(r) == [("[Fern v. Pines](%s)" % F1U, DROPS)], "(9) an edit whose find covers a whole link and whose replacement drops it is refused (%s)" % unap(r))
r = spec(T9, [FERN1], verdictUrls=F1V, edits=[{"find": "[Fern v. Pines](%s), 411 F.3d 40" % F1U, "replace": "[Fern v. Pines](%s), 411 F.3d 40, 42" % F1U, "why": "w"}])
check(r["body"] == T9.replace("40 (9th", "40, 42 (9th") and unap(r) == [], "(9) an edit that keeps the link whole is applied (%s)" % unap(r))

print("links (third review): the last pass is conservative by construction")
PROSE = ("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n## [Heading]: text\n\n| a | [b]: c |\n|---|---|\n| <span>x</span> | smb://host.example |\n\n"
         "> [q]: //quoted.example/x and smb://quoted.example\n\n[^n]: note with mail at a@b.example and [r](s\n\nSee[^n] and <b>bold</b> and"
         " <!doctype> and <?php ?> and </x> and [x][y] and `<code>` and ``[k](https://evil.example/k)``.")
r = spec(PROSE, [C(0)])
strip = lambda t: re.sub(r"\\(?=[\]<:.@])", "", t)
check(PANDOC is None or rendered_links(r["memo"]) == [l for l in rendered_links(r["memo"]) if l[1] in ("example.org",)],
      "the last pass: headings, tables, quotes and footnotes are not special cases; nothing in them renders as a link (%s)" % (rendered_links(r["memo"]),))
check("``[k](https://evil.example/k)``" in r["body"] and "`<code>`" in r["body"], "the last pass leaves code spans as they are")
body_no_esc = strip(r["body"])
for piece in ("## [Heading]: text", "[b]: c", "<span>x</span>", "a@b.example", "<b>bold</b>", "</x>", "[x][y]"):
    if piece not in body_no_esc:
        check(False, "the last pass deletes nothing: %r is in the memo once its escapes are read (%s)" % (piece, ascii(r["body"][-300:])))
check(all(p in body_no_esc for p in ("## [Heading]: text", "<span>x</span>", "a@b.example", "[x][y]")), "the last pass only inserts backslashes: every character of the prose is kept")
check("## [Heading\\]: text" in r["body"] and "a\\@b.example" in r["body"] and "\\<span>" in r["body"] and "[x\\][y]" in r["body"],
      "the last pass escapes an email's @, a tag's <, a ']' before '[' and a ']:' in a heading (%s)" % ascii(r["body"][-300:]))
check(PANDOC is None or (SPEC_RUNS[0] > 100 and not stray_rendered(first) and not stray_rendered(second)),
      "the property, on %d links-spec runs: every link Pandoc renders from a finished memo is on links.kept, and every entry on links.kept renders" % SPEC_RUNS[0])

print("links (fourth review): what renders, as Pandoc's GFM reader reads it")
import time  # noqa: E402
# A tab after a list marker counts in columns (to the next multiple of four), so six spaces under
# '-<tab>Exhibits' are the item's paragraph, not code: Pandoc renders the link.
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n-\tExhibits\n\n      [Record](https://unheld.example/exhibit)", [C(0)])
check("unheld.example" not in r["body"] and r["counts"]["linksRemoved"] == 1 and "Record" in r["body"],
      "(4.1) a link under a tabbed list marker is read as the item's text: its unheld address is taken out and counted (%s)" % ascii(r["body"][-80:]))
r = spec("-\tExhibits\n\n      [*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990), holds it.", [C(0)])
check(nums(r)[:2] == (1, 1), "(4.1) and a held one there is credited (%s)" % (nums(r),))
# The tab after '-' at column 1 runs to column 4, so four spaces are the item's text too.
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n-\tExhibits\n\n    [Record](https://unheld.example/exhibit)", [C(0)])
check("unheld.example" not in r["body"] and r["counts"]["linksRemoved"] == 1,
      "(4.1) the tab is counted to the next multiple of four, not as four columns: four spaces under '-<tab>Exhibits' are its text (%s)" % ascii(r["body"][-60:]))
for label, text in (("list item", "- Exhibit\n\n      [Record](https://unheld.example/exhibit)"), ("block quote", ">     [Record](https://unheld.example/exhibit)")):
    r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n" + text, [C(0)])
    check("[Record](https://unheld.example/exhibit)" in r["body"] and r["counts"]["linksRemoved"] == 0 and not [h for h, _ in rendered_links(r["memo"]) if "unheld" in h],
          "(4.1) indented code nested in a %s is code: left as written, and Pandoc renders no link (%s)" % (label, ascii(r["body"][-60:])))
# Duplicate footnote labels: the first definition is the note; a later one renders nothing.
r = spec("Relief was sought.[^1]\n\n[^1]: Relief was denied.\n\n[^1]: [Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005)." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (0, 0) and not any(k["url"] == F1U for k in r["links"]["kept"]),
      "(4.1) a second definition of a footnote label renders nothing: it names nothing and credits nothing (%s, %s)" % (nums(r), r["links"]["kept"]))
r = spec("Relief was sought.[^1]\n\n[^1]: [Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005).\n\n[^1]: Relief was denied." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 1), "(4.1) the first definition of the label is the note: its link is credited (%s)" % (nums(r),))
# An unreferenced footnote renders nothing: an unheld link in it is no removal and no coverage gap.
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n[^9]: See [the brief](https://evil.example/n9).", [C(0)])
check(r["counts"]["linksRemoved"] == 0 and not any("does not hold" in d for d in r["degradation"]) and not [h for h, _ in rendered_links(r["memo"]) if "evil" in h],
      "(4.1) an unheld link in a footnote nothing refers to is not counted as a removal and adds no coverage gap (%s, %s)" % (r["counts"]["linksRemoved"], r["degradation"]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n|A|\n|---|\n|x|[b](https://evil.example/cell)|", [C(0)])
check(r["counts"]["linksRemoved"] == 0, "(4.1) nor is one in a table cell beyond the header's width (%s)" % (r["counts"]["linksRemoved"],))

print("links (fourth review): credit vetoed by what the words and the citation after them say")
r = spec("[Lark v. Reed, 411 F.3d 40](%s) holds it." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[1] == 0, "(4.2) a reporter cite inside the link words does not qualify it when the caption there names another case (%s)" % (nums(r),))
r = spec("[Lark v. Reed (quoting Fern v. Pines, 411 F.3d 40)](%s) holds it." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[1] == 0, "(4.2) nor when the cite is in a 'quoting' parenthetical of another case (%s)" % (nums(r),))
r = spec("[Fern v. Pines, 411 F.3d 40](%s) (9th Cir. 2005) holds it." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 1), "(4.2) control: Fern's own caption and cite inside the words are credited (%s)" % (nums(r),))
ARB01 = "Lena Arbor, *The Law of River Records* (2001)"
ARB_U = {"(2001)": "https://archive.example/arbor"}
r = spec("Lena Arbor, [The Law of River Records](https://archive.example/arbor) (2021), says so.", [ARB01], verdictUrls=ARB_U)
check(nums(r)[1] == 0, "(4.2) a different year in the parenthetical right after the link vetoes the credit (%s)" % (nums(r),))
r = spec("Lena Arbor, [The Law of River Records](https://archive.example/arbor) (2001), says so.", [ARB01], verdictUrls=ARB_U)
check(nums(r)[:2] == (1, 1), "(4.2) control: the listed year is credited (%s)" % (nums(r),))
r = spec("[Fern v. Pines](%s) (9th Cir. 2006) holds it." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[1] == 0 and r["counts"]["linksUntied"] == 1, "(4.2) so does a different year after a case's caption: the link is kept, not tied (%s)" % (r["counts"],))
r = spec("*Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005), holds it. [Fern v. Pines](%s) (9th Cir. 2006) agrees." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 0), "(4.2) and with Fern cited elsewhere in the body, still no credit (%s)" % (nums(r),))
r = spec("[the opinion below (quoting Fern v. Pines, 411 F.3d 40)](%s) holds it." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 0), "(4.2) a 'quoting' parenthetical inside the words vetoes the credit with no other caption there (%s)" % (nums(r),))
r = spec("[411 F.3d at 42; 413 F.3d 60](%s), 411 F.3d 40, holds it. Fern v. Pines, 411 F.3d 40 (9th Cir. 2005); Lark v. Reed, 413 F.3d 60 (9th Cir. 2005)." % F1U, [FERN1, LARK3], verdictUrls=F1V)
check(nums(r)[:2] == (2, 0), "(4.2) a full cite inside the words that another listed authority gives vetoes the credit (%s)" % (nums(r),))
r = spec("[Fern v. Pines, 411 F.3d 40, 999 F.3d at 60](%s) agrees." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 0), "(4.2) so does a short cite inside the words that no listed authority gives (%s)" % (nums(r),))
r = spec("*Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005), holds it. [Fern](%s), 999 F.3d at 60, agrees." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 0), "(4.2) a short cite after the link with a volume and reporter no listed authority has vetoes the credit (%s)" % (nums(r),))
r = spec("*Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005), holds it. [Fern](%s), 411 F.3d at 42, agrees." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 1), "(4.2) control: Fern's own short cite is credited (%s)" % (nums(r),))
for listed, written in (("42 U.S.C. § 7(a)(i)", "42 U.S.C. § 7(a)(I)"), ("Alder Code § 7(a)", "Alder Code § 7(A)")):
    u = {listed.split(" ", 1)[1] if listed[0].isdigit() else listed: "https://law.example/s7"}
    r = spec("[%s](https://law.example/s7) applies." % written, [listed], verdictUrls=u)
    check(nums(r)[1] == 0, "(4.2) subsection identifiers are case-sensitive: %s is not %s (%s)" % (written, listed, nums(r)))
    r = spec("[%s](https://law.example/s7) applies." % listed, [listed], verdictUrls=u)
    check(nums(r)[:2] == (1, 1), "(4.2) control: %s on its own address is credited (%s)" % (listed, nums(r)))

print("links (fourth review): address removal takes only the address")
GONE = "[address removed: not from this run's sources]"
for written, kept in (("Read https://port.example/brief—especially the dissent.", "Read %s—especially the dissent." % GONE),
                      ("Read https://port.example/brief--especially the dissent.", "Read %s--especially the dissent." % GONE)):
    r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. " + written, [C(0)])
    check(r["body"].endswith(kept) and r["links"]["removed"][0]["url"] == "https://port.example/brief",
          "(4.3) %r keeps the words after the address (%s; %s)" % (written[-30:], ascii(r["body"][-60:]), r["links"]["removed"]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See https://port.example/brief.[^1]\n\n[^1]: Only the dissent says so.", [C(0)])
check("See %s.[^1]" % GONE in r["body"] and r["links"]["removed"][0]["url"] == "https://port.example/brief"
      and (not PANDOC or "Only the dissent says so." in subprocess.run([PANDOC, "-f", "gfm", "-t", "plain"], input=r["memo"], capture_output=True, text=True, encoding="utf-8").stdout),
      "(4.3) the period and the footnote reference after an address stay, and the note is referred to again (%s)" % ascii(r["body"][-80:]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. Read https://example.org/read/v10—as the court did.", [C(0)])
check("—as the court did." in r["body"] and "](https://example.org/read/v10)" in r["body"] and r["counts"]["linksRemoved"] == 0,
      "(4.3) a held address followed by an em dash is kept as a link to the address alone, words after it kept (%s)" % ascii(r["body"][-80:]))

print("links (fourth review): Finalize may not drop a reference-style link")
for text, find in (("[Fern v. Pines][f], 411 F.3d 40 (9th Cir. 2005), holds it.\n\n[f]: %s" % F1U, "[Fern v. Pines][f]"),
                   ("[Fern v. Pines][], 411 F.3d 40 (9th Cir. 2005), holds it.\n\n[fern v. pines]: %s" % F1U, "[Fern v. Pines][]"),
                   ("[Fern v. Pines], 411 F.3d 40 (9th Cir. 2005), holds it.\n\n[fern v. pines]: %s" % F1U, "[Fern v. Pines]")):
    r = spec(text, [FERN1], verdictUrls=F1V, edits=[{"find": find, "replace": "the court", "why": "remove the hyperlink"}])
    check(unap(r) == [(find, DROPS)] and nums(r)[:2] == (1, 1) and "the court" not in r["body"],
          "(4.4) an edit replacing %s with words and no link is refused, and Fern stays linked (%s, %s)" % (find, unap(r), nums(r)))
r = spec("[Fern v. Pines][f], 411 F.3d 40 (9th Cir. 2005), holds it.\n\n[f]: %s" % F1U, [FERN1], verdictUrls=F1V, edits=[{"find": "Fern v. Pines", "replace": "the court", "why": "w"}])
check(unap(r) == [("Fern v. Pines", BEGINS_INSIDE)] and nums(r)[:2] == (1, 1), "(4.4) a find inside a reference-style link's words is refused (%s)" % unap(r))
r = spec("[Fern v. Pines][f], 411 F.3d 40 (9th Cir. 2005), holds it.\n\n[f]: %s" % F1U, [FERN1], verdictUrls=F1V,
         edits=[{"find": "[Fern v. Pines][f], 411 F.3d 40", "replace": "[Fern v. Pines][f], 411 F.3d 40, 42", "why": "w"}])
check(unap(r) == [] and "411 F.3d 40, 42" in r["body"] and nums(r)[:2] == (1, 1), "(4.4) control: an edit that keeps the reference-style link applies (%s)" % unap(r))
r = spec("[Fern v. Pines][f], 411 F.3d 40 (9th Cir. 2005), holds it.\n\n[f]: %s" % F1U, [FERN1], verdictUrls=F1V,
         edits=[{"find": "[Fern v. Pines][f]", "replace": "[Fern v. Pines](%s)" % F1U, "why": "w"}])
check(unap(r) == [] and nums(r)[:2] == (1, 1), "(4.4) control: rewriting it as the same link inline applies (%s)" % unap(r))

print("links (fourth review): the Table of Authorities is a heading")
r = spec("Table of Authorities lists the case below. [Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005), holds it." % F1U, [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 1), "(4.5) a sentence that begins 'Table of Authorities' does not end the body (%s)" % (nums(r),))
r = spec("[Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005), holds it.\n\nTable of Authorities\n--------------------\n\n| [Fern v. Pines](%s) | ok |" % (F1U, F1U), [FERN1], verdictUrls=F1V)
check(nums(r)[:2] == (1, 1), "(4.5) a setext 'Table of Authorities' heading still ends it (%s)" % (nums(r),))


def timed_spec(text, cites, limit=20, **kw):
    """(seconds, result or None) for a links-spec run, stopped after limit seconds."""
    d = {"memo": HEAD + text, "cites": cites}
    d.update(kw)
    env = spec_env(d)
    t0 = time.time()
    try:
        p = subprocess.run([node, str(HARNESS), str(WORKFLOW), "links-spec", "0", "{}"], capture_output=True, text=True, encoding="utf-8",
                           env=env, timeout=limit)
    except subprocess.TimeoutExpired:
        return time.time() - t0, None
    finally:
        os.unlink(env["LINKS_SPEC_FILE"])
    return time.time() - t0, (json.loads(p.stdout.strip().splitlines()[-1]) if p.returncode == 0 else None)


print("links (fourth review): every pattern touched is linear")
base_t, _ = timed_spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.", [C(0)])
for label, text in (("200 leading spaces before 'Counsel [Status]: denied.'", "*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n" + " " * 200 + "Counsel [Status]: denied."),
                    ("200 list and quote marks before '[Status]:'", "*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n" + "> - " * 100 + "[Status]: denied x"),
                    ("an address of 20,000 characters followed by an em dash", "*Case v1-0*, 100 U.S. 10 (1990), holds it. See https://port.example/" + "a" * 20000 + "—b."),
                    ("a link label of 400 captions", "[" + "Lark v. Reed, " * 400 + "](%s) holds it." % F1U),
                    ("400 parentheticals after a link", "[Fern v. Pines](%s) " % F1U + "(9th Cir. 2005) " * 400 + "holds it."),
                    ("4,000 lines that begin 'Table of'", "*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n" + "Table of Authority lists\n" * 4000)):
    t, rr = timed_spec(text, [C(0), FERN1], verdictUrls=F1V)
    check(rr is not None and t < base_t + 5, "(4.6) %s: the run finishes in %.2fs (a run with nothing in it: %.2fs)" % (label, t, base_t))

# The last pass reads a line's start in one pass: past quotation marks and a numbered marker too.
for label, text, want in (("a quotation", "> The clerk entered:\n> [Motion]:\n> Denied.", "> [Motion\\]:\n> Denied."),
                          ("a '2.' that continues a paragraph", "The clerk entered:\n2. [Motion]:\nDenied.", "\n2. [Motion\\]:\nDenied.")):
    r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n" + text, [C(0)])
    check(r["body"].endswith(want) and (not PANDOC or "[Motion]:" in subprocess.run([PANDOC, "-f", "gfm", "-t", "plain"], input=r["memo"], capture_output=True, text=True, encoding="utf-8").stdout),
          "(4.6) '[Motion]:' after %s is escaped by the last pass and reads as written (%s)" % (label, ascii(r["body"][-40:])))

print("links (fourth review): recount identity, indentation and history")
r_f = spec("[Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005), holds it." % F1U, [FERN1], verdictUrls=F1V)
r_l = spec("[Lark v. Pines](https://archive.example/lark), 412 F.3d 50 (9th Cir. 2005), holds it.", [LARK1], verdictUrls={"412 F.3d 50": "https://archive.example/lark"})
lark_saved = r_l["memo"].rstrip("\n") + "\n" + FOOT
code, rc = recount(r_f, lark_saved, edited=True)
check(r_f["block"] != r_l["block"] and code == 3, "(4.7) two runs' all-linked blocks differ, and one run's output with --edited refuses the other run's memo (%s, %s)" % (code, ascii(r_f["block"][-80:])))
code, rc = recount(r_l, lark_saved)
check(code == 0 and rc["block"] == rc["oldBlock"], "(4.7) the run's own output accepts its memo (%s)" % (code,))
r_n = spec("No authority is cited here.", [])
code, rc = recount(r_n, "# Alder Counsel\n\n## Discussion\n\nSomething else entirely.\n", edited=True)
check(r_n["block"] == "" and code == 3, "(4.7) a run that wrote no block cannot vouch for a changed memo with --edited (%s)" % (code,))
code, rc = recount(r_n, r_n["memo"].rstrip("\n") + "\n" + FOOT)
check(code == 0, "(4.7) its own unchanged memo still recounts (%s)" % (code,))
ind = saved.replace(FOOT, "\n    [Exhibit](https://unheld.example/record)\n" + FOOT)
code, rc = recount(r1, ind, edited=True)
check(code == 0 and "\n    [Exhibit](https://unheld.example/record)\n" in rc["memo"] and rc["counts"]["linksRemoved"] == 0,
      "(4.7) indented code after the block keeps its indentation and stays code: nothing taken out (%s)" % (rc["counts"] if code == 0 else rc,))
supp = saved2.replace(FOOT, "\n## Supplemental analysis\n\n*Omega v. Psi*, 999 U.S. 1 (1999), also holds.\n" + FOOT)
code, rc = recount(r2, supp, edited=True)
check(code == 0 and "evil.example/brief" not in rc["block"] and "Before that change the run's own check had taken 1 address out of the memo" in rc["block"]
      and rc["counts"]["citationsUnlisted"] == 1,
      "(4.7) an edit confined to text after the block does not list the run's old removals as current; it gives their count (%s)" % ascii(rc["block"][-260:] if code == 0 else rc))
code, rc = recount(r2, supp)
check(code == 3 and "--edited" in rc, "(4.7) without --edited, text after the block that changes the counts is refused (%s)" % (code,))
same_counts = saved2.replace(FOOT, "\n## Supplemental analysis\n\n*Lark v. Reed*, 413 F.3d 60 (9th Cir. 2005), also holds.\n" + FOOT)
code, rc = recount(r2, same_counts)
check(code == 0 and rc["block"] == rc["oldBlock"], "(4.7) without --edited, text after the block that the recount shows changes nothing is accepted, the run's block kept (%s)" % (code,))
inert = saved2.replace(FOOT, "\n## Contact\n\nWrite to clerk@court.example.\n" + FOOT)
code, rc = recount(r2, inert)
check(code == 3, "(4.7) without --edited, text after the block that the check changes (a bare email made inert) is refused even though the counts stand (%s)" % (code,))
code, rc = recount(r2, saved2, edited=True)
check(code == 0 and "evil.example/brief" not in rc["block"] and "Before that change" in rc["block"],
      "(4.7) with --edited the run's removal list is never given as current, even when the text is unchanged (%s)" % (code,))
emptied = saved2.replace(TWO, "The question is open.").replace(" See the brief and the map.", "")
code, rc = recount(r2, emptied, edited=True)
check(code == 0 and rc["block"].startswith("**Links to sources.**") and "Before that change the run's own check had taken 1 address out of the memo and reduced 1 relative link" in rc["block"]
      and rc["counts"]["sourcesCited"] == 0,
      "(4.7) an edit that leaves nothing to count still gives the run's historical count in a block (%s)" % ascii(rc["block"] if code == 0 else rc))

print("links (fifth review): Finalize may not change what a used reference definition resolves to")
# The fourth round's guard compared only definitions lying wholly inside the find text. The rule
# now: the links the memo resolves (inline, and reference-style read with its definitions), words
# and address in order, must all come out of an edit as they went in, whatever the find covers.
REF_F = "[Fern v. Pines][f], 411 F.3d 40 (9th Cir. 2005), holds it.\n\n[f]: %s" % F1U
for label, text, find, rep, why in (
        ("part of the destination", REF_F, "/fern", "/lark", PAIRING),
        ("the label", REF_F, "[f]:", "[unused]:", DROPS),
        ("the host and path", REF_F, "archive.example/fern", "archive.example/fern2", PAIRING),
        ("the label and part of the destination", REF_F, "[f]: https://archive", "[g]: https://archive", DROPS),
        ("a collapsed link's definition", "[Fern v. Pines][], 411 F.3d 40 (9th Cir. 2005), holds it.\n\n[fern v. pines]: %s" % F1U, "pines]:", "pine]:", DROPS),
        ("a shortcut link's definition", "[Fern v. Pines], 411 F.3d 40 (9th Cir. 2005), holds it.\n\n[fern v. pines]: %s" % F1U, "/fern", "/lark", PAIRING),
        ("an earlier definition of the same label, added elsewhere", REF_F, "holds it.", "holds it.\n\n[f]: https://archive.example/lark", PAIRING)):
    r = spec(text, [FERN1], verdictUrls=F1V, edits=[{"find": find, "replace": rep, "why": "w"}])
    check(unap(r) == [(find, why)] and nums(r)[:2] == (1, 1) and "archive.example/lark" not in r["memo"],
          "(5.1) an edit to %s of a used reference definition is refused, and Fern stays linked (%s, %s)" % (label, unap(r), nums(r)))
for label, text, find, rep in (
        ("an unused definition", REF_F + "\n[u]: https://archive.example/unused", "/unused", "/other"),
        ("a later duplicate definition, which no link uses", REF_F + "\n[f]: https://archive.example/second", "/second", "/third"),
        ("text outside any link", REF_F, "holds it.", "held it.")):
    r = spec(text, [FERN1], verdictUrls=F1V, edits=[{"find": find, "replace": rep, "why": "w"}])
    check(unap(r) == [] and nums(r)[:2] == (1, 1), "(5.1) control: an edit to %s applies (%s, %s)" % (label, unap(r), nums(r)))

print("links (fifth review): a double hyphen inside an address is part of it")
# A '--' with address characters after it (no white space) belongs to the address as written; no
# link is made to the shorter address before it, even when the run holds that one. The address
# is taken out instead. Changed in the fifth round's consistency pass (one rule with Find a Cite):
# a run that a digit, '/' or other non-letter follows is part of the address, so the whole address,
# '--17' included, is taken out (before, '--17' and '--a1b2' were left as words); only a run that
# letters alone follow to the address's end ('--draft') leaves its words.
for written, tail in (("See https://example.org/read/v10--17 for the text.", " for the text."),
                      ("See https://example.org/read/v10--a1b2.", "."),
                      ("See www.example.org/read/v10--17 here.", " here."),
                      ("See (https://example.org/read/v10--draft) here.", "--draft) here.")):
    r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. " + written, [C(0)])
    check("](https://example.org/read/v10)" not in r["body"] and "](http://www.example.org/read/v10)" not in r["body"] and r["body"].endswith(GONE + tail)
          and r["counts"]["linksRemoved"] == 1 and "--" in r["links"]["removed"][0]["url"] and nums(r)[1] == 0,
          "(5.2) %r: no link to the shorter held address; taken out, the words after '--' kept (%s; %s)" % (written, ascii(r["body"][-70:]), r["links"]["removed"]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See https://court.example--only the dissent relied on it.", [C(0)])
check(r["body"].endswith("See %s--only the dissent relied on it." % GONE) and r["links"]["removed"][0]["url"] == "https://court.example",
      "(5.2) an unheld address run into a word by '--' is taken out and the word stays (%s)" % ascii(r["body"][-70:]))
# Changed in the consistency pass: a '--' before white space may end the address or belong to it,
# so where it ends is uncertain and the held shorter address is not linked (Find a Cite gives
# address_end_unclear); before, it was linked. The dashes and the words stay.
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. Read https://example.org/read/v10-- as the court did.", [C(0)])
check(r["body"].endswith("Read %s-- as the court did." % GONE) and "](https://example.org/read/v10)" not in r["body"]
      and r["links"]["removed"][0]["url"] == "https://example.org/read/v10--",
      "(5.2) '--' before white space leaves the end uncertain: the held shorter address is not linked, the dashes and words stay (%s)" % ascii(r["body"][-70:]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See https://example.org/read/v10--17 here.", [C(0)], readUrls={"v1-0": "https://example.org/read/v10--17"})
check("[example.org](https://example.org/read/v10--17) here." in r["body"] and r["counts"]["linksRemoved"] == 0,
      "(5.2) control: a held address holding '--' is linked whole (%s)" % ascii(r["body"][-70:]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See https://xn--bcher-kva.example/brief here.", [C(0)])
check(r["body"].endswith("See %s here." % GONE) and r["links"]["removed"][0]["url"] == "https://xn--bcher-kva.example/brief",
      "(5.2) control: a punycode host's 'xn--' is not a cut; the unheld address goes whole (%s)" % ascii(r["body"][-70:]))
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See https://--harbor.example/x here.", [C(0)])
check(r["body"].endswith("See %s here." % GONE) and r["links"]["removed"][0]["url"] == "https://--harbor.example/x",
      "(5.2) control: a '--' straight after the scheme is no cut either; the address goes whole (%s)" % ascii(r["body"][-70:]))

print("links (fifth review): one double-hyphen rule with Find a Cite")
# The rule, the same in find-cite.workflow.js (dashCut): a run of two or more hyphens ends an
# address only when nothing but letters (or nothing) and closing punctuation follow it to the
# address's end, and that end is uncertain, so no address cut there is linked and the run and the
# words after it stay; any other run is part of the address. The same rows are in find-cite's
# test_workflow.py. Each row: what follows 'See ', the text left when the run holds no address
# (X for the placeholder), the shorter address before the first run (never linked when held), and
# the whole address as written (linked when held exactly, unless the rule ends it earlier).
DASH_ROWS = (
    ("https://rules.example/bulletins/2020--17 now", "X now", "https://rules.example/bulletins/2020", "https://rules.example/bulletins/2020--17", True),
    ("https://rules.example/v10--a1b2 now", "X now", "https://rules.example/v10", "https://rules.example/v10--a1b2", True),
    ("https://rules.example/v10--draft now", "X--draft now", "https://rules.example/v10", "https://rules.example/v10--draft", True),
    ("https://rules.example/bulletins/draft--final now", "X--final now", "https://rules.example/bulletins/draft", "https://rules.example/bulletins/draft--final", True),
    ("https://court.example--only the dissent relied on it", "X--only the dissent relied on it", "https://court.example", "https://court.example--only", True),
    ("https://court.example/brief--especially the dissent", "X--especially the dissent", "https://court.example/brief", "https://court.example/brief--especially", True),
    ("https://court.example/brief-- the dissent", "X-- the dissent", "https://court.example/brief", "https://court.example/brief--", True),
    ("https://court.example/brief--, the dissent", "X--, the dissent", "https://court.example/brief", "https://court.example/brief--", True),
    ("https://court.example/brief--.", "X--.", "https://court.example/brief", "https://court.example/brief--", True),
    ("https://xn--bcher-kva.example/brief now", "X now", None, "https://xn--bcher-kva.example/brief", True),
    ("https://xn--bcher-kva.example--only the dissent", "X--only the dissent", "https://xn--bcher-kva.example", "https://xn--bcher-kva.example--only", True),
    ("https://--harbor.example/x now", "X now", None, "https://--harbor.example/x", False),
    ("https://court.example/brief---only the dissent", "X---only the dissent", "https://court.example/brief", "https://court.example/brief---only", True),
    ("https://rules.example/2020---17 now", "X now", "https://rules.example/2020", "https://rules.example/2020---17", True),
    ("https://court.example/brief--Especially the dissent", "X--Especially the dissent", "https://court.example/brief", "https://court.example/brief--Especially", True),
    ("(https://rules.example/v10--draft) here", "(X--draft) here", "https://rules.example/v10", "https://rules.example/v10--draft", True),
    ("(https://rules.example/v10--17) here", "(X) here", "https://rules.example/v10", "https://rules.example/v10--17", True),
    ("www.court.example--only the dissent", "X--only the dissent", "http://www.court.example", "http://www.court.example--only", True),
    ("www.rules.example/2020--17 now", "X now", "http://www.rules.example/2020", "http://www.rules.example/2020--17", True),
    ("https://court.example/brief--élan of the dissent", "X--élan of the dissent", "https://court.example/brief", "https://court.example/brief--élan", True),
    ("https://rules.example/2020--١٧ now", "X now", "https://rules.example/2020", "https://rules.example/2020--١٧", True),
    ("https://rules.example/2020--17--only the dissent", "X--only the dissent", "https://rules.example/2020", "https://rules.example/2020--17", False),
    ("https://rules.example/a--b/c now", "X now", "https://rules.example/a", "https://rules.example/a--b/c", True),
    ("https://court.example/brief--only—the dissent", "X--only—the dissent", "https://court.example/brief", "https://court.example/brief--only", True),
    ("https://court.example/brief.--only the dissent", "X.--only the dissent", "https://court.example/brief", "https://court.example/brief.--only", True),
    # Sixth review: letters may hold an internal apostrophe, straight or curly (an apostrophe straight
    # after the run is not internal; an address ending before '[^' is checked in (4.3) above).
    ("https://agency.example/tide--don't rely on the dissent", "X--don't rely on the dissent", "https://agency.example/tide", "https://agency.example/tide--don't", True),
    ("https://agency.example/tide--don’t rely on the dissent", "X--don’t rely on the dissent", "https://agency.example/tide", "https://agency.example/tide--don’t", True),
    ("https://agency.example/tide--o'clock now", "X--o'clock now", "https://agency.example/tide", "https://agency.example/tide--o'clock", True),
    ("https://agency.example/tide--don't.", "X--don't.", "https://agency.example/tide", "https://agency.example/tide--don't", True),
    ("https://agency.example/tide--'quoted' now", "X' now", "https://agency.example/tide", "https://agency.example/tide--'quoted'", True),
    ("https://agency.example/tide--isn't settled", "X--isn't settled", "https://agency.example/tide", "https://agency.example/tide--isn't", True),
    ("https://agency.example/tide--won’t settle", "X--won’t settle", "https://agency.example/tide", "https://agency.example/tide--won’t", True),
)
# Sixth review, with Find a Cite: an address never holds '[^' (a footnote marker's start); it ends
# before it, and the marker and the words after it stay. A '[' not followed by '^' is unchanged.
# Each row: what follows 'See ', the text left when the address is not held, the address.
MARK_ROWS = (
    ("https://agency.example/rule[^1] for the text", "X[^1] for the text", "https://agency.example/rule"),
    ("https://agency.example/rule/[^12] for the text", "X[^12] for the text", "https://agency.example/rule/"),
    ("https://agency.example/rule[^note-3].", "X[^note-3].", "https://agency.example/rule"),
    ("https://agency.example/a[1] here", "X here", "https://agency.example/a[1]"),
)
LEAD = "*Case v1-0*, 100 U.S. 10 (1990), holds it. See "
for written, left, addr in MARK_ROWS:
    r = spec(LEAD + written, [C(0)])
    after = r["body"].split("holds it. See ", 1)[-1]
    # The last pass escapes the placeholder's ']' where a '[' follows it, as any ']' before '['.
    check(after == left.replace("X", GONE).replace("][", "\\][") and r["counts"]["linksRemoved"] == 1,
          "(5.2t) %r, no address held: %r left (%s)" % (written, left, ascii(after)))
    r = spec(LEAD + written, [C(0)], readUrls={"v1-0": addr})
    kept = [k["url"] for k in r["links"]["kept"] if k.get("kind") == "link"]
    rest = left[1:]
    check(kept == [addr] and r["body"].endswith(rest),
          "(5.2t) %r, %s held: linked, %r kept after it (%s, %s)" % (written, addr, rest, kept, ascii(r["body"][-50:])))
LEAD = "*Case v1-0*, 100 U.S. 10 (1990), holds it. See "
for written, left, shorter, whole, whole_links in DASH_ROWS:
    r = spec(LEAD + written, [C(0)])
    after = r["body"].split("holds it. See ", 1)[-1]
    check(after == left.replace("X", GONE) and r["counts"]["linksRemoved"] == 1,
          "(5.2t) %r, no address held: %r left (%s)" % (written, left, ascii(after)))
    if shorter:
        r = spec(LEAD + written, [C(0)], readUrls={"v1-0": shorter})
        check(nums(r)[1] == 0 and not any(k.get("kind") == "link" for k in r["links"]["kept"]),
              "(5.2t) %r, the shorter %s held: not linked (%s)" % (written, shorter, ascii(r["body"].split("holds it. See ", 1)[-1])))
    r = spec(LEAD + written, [C(0)], readUrls={"v1-0": whole})
    kept = [k["url"] for k in r["links"]["kept"] if k.get("kind") == "link"]
    check(kept == ([whole] if whole_links else []),
          "(5.2t) %r, %s held: %s (%s)" % (written, whole, "linked whole" if whole_links else "not linked", kept))

print("links (fifth review): the year that counts is the citation's own")
# A year in prose after the citation is no evidence of its date: the citation's date parenthetical
# decides, and a prose year can only withhold credit (where the citation gives no date), never earn it.
AV, AU = "Alder v. Vale, 411 F.3d 40 (2005)", "https://archive.example/alder"
AVU = {"411 F.3d 40": AU}
for text in ("[Alder v. Vale](%s), 411 F.3d 40 (2006), decided on reconsideration of the 2005 order." % AU,
             "[Alder v. Vale](%s), 411 F.3d 40, 42 (9th Cir. 2006), which revisited the 2005 order." % AU,
             "[Alder v. Vale](%s), 411 F.3d 40 (2006) (on reconsideration of the 2005 order), holds it." % AU):
    r = spec(text, [AV], verdictUrls=AVU)
    check(nums(r)[:2] == (1, 0), "(5.3) a later prose '2005' does not cancel the citation's own (2006): no credit (%s, in %r)" % (nums(r), text[38:]))
r = spec("Lena Arbor, [The Law of River Records](https://archive.example/arbor) (1st ed. 2021), revising the 2001 printing.", [ARB01], verdictUrls=ARB_U)
check(nums(r)[:2] == (1, 0), "(5.3) nor does a prose year after an edition parenthetical (%s)" % (nums(r),))
for text, want in (("[Alder v. Vale](%s), 411 F.3d 40 (2005), decided after the 2006 hearing." % AU, 1),
                   ("[Alder v. Vale](%s), 411 F.3d 40, decided in 2006." % AU, 0),
                   ("[Alder v. Vale](%s), 411 F.3d 40, decided in 2005." % AU, 1),
                   ("[Alder v. Vale](%s), 411 F.3d 40, a 2005 decision (amended 2006)." % AU, 1)):
    r = spec(text, [AV], verdictUrls=AVU)
    check(nums(r)[:2] == (1, want), "(5.3) control: %r is %s (%s)" % (text[38:], "credited" if want else "not credited", nums(r)))
TIDES_A, TIDES_B = "Lena Arbor, *The Law of Tides* (2001)", "Robin Hart, *The Law of Tides* (1999)"
TIDES_U = {"Lena Arbor": "https://archive.example/tides"}
r = spec("[*The Law of Tides*](https://archive.example/tides), as revised in 2001, says so. Robin Hart, *The Law of Tides* (1999), differs.", [TIDES_A, TIDES_B], verdictUrls=TIDES_U)
check(nums(r)[1] == 0, "(5.3) a prose year does not choose between two listed works sharing a title (%s)" % (nums(r),))
r = spec("[*The Law of Tides*](https://archive.example/tides) (2001) says so. Robin Hart, *The Law of Tides* (1999), differs.", [TIDES_A, TIDES_B], verdictUrls=TIDES_U)
check(nums(r)[:2] == (2, 1), "(5.3) control: the year parenthetical after the title does (%s)" % (nums(r),))

print("links (fifth review): recount of a 1.6.44 memo, run identity, and a second edited recount")
# Memos and outputs written by the published 1.6.44 workflow (45d81fb), which records no check
# reference: the memo and links.recheck as it wrote them, its held list cut to the address used.
OLD_BLOCK = ("**Links to sources.** The one authority this memo cites is linked in its text. " + VOUCH
             + "; a script compared every address in the memo with those and found none that the run does not hold. " + CAVEAT)
OLD_MEMO = ("# Invented Doctrine\n\n## Discussion\n[%s v. Pines](https://archive.example/%s), %s (9th Cir. 2005), holds it.\n\n## Table of Authorities\n"
            "| Authority | Validation |\n|---|---|\n| Alpha v. Beta | checked |\n\n## Limits of this research\nOpen-web sources only.\n\n" + OLD_BLOCK + "\n")
OLD_RECHECK = lambda name, cite, h: {"authorities": [{"citation": "%s v. Pines, %s (9th Cir. 2005)" % (name, cite), "url": "", "verdict": "verified", "examined": True, "urls": ["https://archive.example/" + name.lower()]}],
                                     "held": [{"url": "https://archive.example/" + name.lower(), "tier": "lookup", "citation": ""}], "known": [],
                                     "prior": {"removed": [], "other": [], "relative": [], "html": []}, "memoHash": h}
old_fern = {"memo": OLD_MEMO % ("Fern", "fern", "411 F.3d 40"), "links": {"recheck": OLD_RECHECK("Fern", "411 F.3d 40", "05ce43349784c1f5:240")}}
old_lark = {"memo": OLD_MEMO % ("Lark", "lark", "412 F.3d 50"), "links": {"recheck": OLD_RECHECK("Lark", "412 F.3d 50", "73291d66c2ddfe87:240")}}
fern_saved = old_fern["memo"].rstrip("\n") + "\n" + FOOT
code, rc = recount(old_fern, fern_saved)
check(code == 0 and rc["block"] == rc["oldBlock"] == OLD_BLOCK and rc["memo"] == fern_saved and rc["counts"]["sourcesLinked"] == 1,
      "(5.4) a 1.6.44 output and its untouched memo still recount, block and memo unchanged (%s)" % (code if code else rc["counts"],))
for label, memo in (("another 1.6.44 run's memo", old_lark["memo"].rstrip("\n") + "\n" + FOOT),
                    ("its own memo changed by hand", fern_saved.replace("holds it.", "holds it. *Lark v. Pines*, 412 F.3d 50 (9th Cir. 2005), agrees."))):
    code, rc = recount(old_fern, memo, edited=True)
    check(code == 2 and "1.6.44" in rc and "predate" in rc,
          "(5.4) with --edited, a 1.6.44 output does not vouch for %s: exit 2, the counts are said to predate the edit (%s)" % (label, (code, rc[:90]) if code else rc["counts"]))
code, rc = recount(old_fern, old_lark["memo"].rstrip("\n") + "\n" + FOOT)
check(code == 3, "(5.4) without --edited, another 1.6.44 run's memo is refused (%s)" % (code,))
# A 1.6.44 memo that this version judges differently (1.6.44 credited the link despite its 2006):
# untouched, it recounts, and the block is the one this version's check gives.
old_alder = {"memo": OLD_MEMO.replace("[%s v. Pines](https://archive.example/%s), %s (9th Cir. 2005), holds it.", "[Alder v. Vale](%s), 411 F.3d 40 (2006), decided on reconsideration of the 2005 order." % AU),
             "links": {"recheck": dict(OLD_RECHECK("Fern", "411 F.3d 40", "8de93ec7d202a0f8:268"),
                                       authorities=[{"citation": AV, "url": "", "verdict": "verified", "examined": True, "urls": [AU]}],
                                       held=[{"url": AU, "tier": "lookup", "citation": ""}])}}
code, rc = recount(old_alder, old_alder["memo"].rstrip("\n") + "\n" + FOOT)
check(code == 0 and rc["oldBlock"] == OLD_BLOCK and rc["block"].startswith("**Links to sources.** Of the 1 authority this memo cites, 0 are linked in its text.")
      and "Link check reference" not in rc["block"] and rc["counts"]["sourcesLinked"] == 0,
      "(5.4) an untouched 1.6.44 memo this version judges differently recounts to this version's block, with no reference line (%s)" % (code if code else ascii(rc["block"][:90]),))
# Two runs holding the same authorities and addresses, with different memos, have different references.
BODIES = ("[Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005), holds it." % F1U,
          "[Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005), rejects it entirely." % F1U,
          "[Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005), holds it. The question is open." % F1U)
runs5 = [spec(b, [FERN1], verdictUrls=F1V) for b in BODIES]
check(len({x["links"]["recheck"]["ref"] for x in runs5}) == 3, "(5.4) three memos with the same authorities and addresses get three references (%s)" % [x["links"]["recheck"]["ref"] for x in runs5])
for i, j in ((0, 1), (1, 0), (0, 2)):
    code, rc = recount(runs5[i], runs5[j]["memo"].rstrip("\n") + "\n" + FOOT, edited=True)
    check(code == 3, "(5.4) with --edited, run %d's output refuses run %d's memo (%s)" % (i, j, code))
# A second (and third) edited recount: the block is found by the run's reference line.
s5 = runs5[0]["memo"].rstrip("\n") + "\n" + FOOT
code, rc = recount(runs5[0], s5.replace("holds it.", "holds it. *Lark v. Pines*, 412 F.3d 50 (9th Cir. 2005), agrees."), edited=True)
ok1 = code == 0
code2, rc2 = recount(runs5[0], rc["memo"].replace("agrees.", "agrees. Ivy Code § 52 applies.") if ok1 else s5, edited=True)
check(ok1 and code2 == 0 and rc2["oldBlock"] == rc["block"] and rc2["counts"]["citationsUnlisted"] == 2 and rc2["memo"].endswith(FOOT.lstrip("\n")),
      "(5.4) a memo recounted once with --edited and edited again recounts again: its block is found by the reference (%s)" % ((code, code2, rc2 if code2 else rc2["counts"]),))
code3, rc3 = recount(runs5[0], rc2["memo"].replace(" Ivy Code § 52 applies.", "") if code2 == 0 else s5, edited=True)
check(code3 == 0 and rc3["counts"]["citationsUnlisted"] == 1, "(5.4) and a third time (%s)" % (code3,))
code, rc = recount(runs5[0], rc2["memo"] if code2 == 0 else s5)
check(code == 3, "(5.4) a recounted memo without --edited is not the run's memo as saved: refused (%s)" % (code,))
forged = (rc2["memo"] if code2 == 0 else s5).replace(runs5[0]["links"]["recheck"]["ref"], runs5[1]["links"]["recheck"]["ref"])
code, rc = recount(runs5[0], forged, edited=True)
check(code == 3, "(5.4) a block ending with another run's reference is refused with --edited (%s)" % (code,))
ref0 = runs5[0]["links"]["recheck"]["ref"]
midline = (rc2["memo"] if code2 == 0 else s5).replace("Link check reference: %s." % ref0, "Link check reference: %s. Words added after it." % ref0)
code, rc = recount(runs5[0], midline, edited=True)
check(code == 3, "(5.4) the reference counts only as the line that ends the block: with words after it on its line, refused (%s)" % (code,))

print("links (fifth review): the last pass's line starts are read once")
ts = {}
for n in (6000, 24000):
    ts[n], rr = timed_spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. " + "The clerk wrote [Order]: denied. " * n, [C(0)], limit=60)
    check(rr is not None, "(5.5) one line of %d '[Order]:' labels: the run finishes, in %.2fs" % (n, ts[n]))
grow = (ts[24000] - base_t) / max(ts[6000] - base_t, 0.05)
check(grow < 8, "(5.5) four times the labels take at most about four times as long, not sixteen (%.1fx; %.2fs and %.2fs, base %.2fs)" % (grow, ts[6000], ts[24000], base_t))

print("links (sixth review): Finalize's guard reads the links the memo renders, whole addresses included")
# One reading of what renders (gfmScan, the reading the crediting pass and the last pass use): every
# link that renders before an edit must render after it, in order, with the same words on the same
# whole address, fragment included. The expected results below were taken from Pandoc 3.14's GFM
# reader when the tests were written: in each refused case the link on "Fern v. Pines" renders
# before the edit and not after it (or renders on another address).
PDF5, SUB_A = "https://court.example/opinion.pdf#page=5", "https://law.example/code/7#subsection-a"
REF_ON = lambda u: "[Fern v. Pines][f], 411 F.3d 40 (9th Cir. 2005), holds it.\n\n[f]: %s" % u
INL_ON = lambda u: "[Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005), holds it." % u
for label, text, held, find, rep, why in (
        ("a definition's #page=5 changed to #page=22", REF_ON(PDF5), PDF5, "page=5", "page=22", PAIRING),
        ("a definition's #subsection-a changed to -b", REF_ON(SUB_A), SUB_A, "subsection-a", "subsection-b", PAIRING),
        ("a whole inline link rewritten with #page=22", INL_ON(PDF5), PDF5, "[Fern v. Pines](%s)" % PDF5, "[Fern v. Pines](%s)" % PDF5.replace("=5", "=22"), PAIRING),
        ("a fragment added to a definition", REF_ON(F1U), F1U, "[f]: %s" % F1U, "[f]: %s#p5" % F1U, PAIRING),
        ("a fragment taken off a definition", REF_ON(PDF5), PDF5, "[f]: %s" % PDF5, "[f]: https://court.example/opinion.pdf", PAIRING),
        ("a definition's address given a final slash", REF_ON(F1U), F1U, "[f]: %s" % F1U, "[f]: %s/" % F1U, PAIRING),
        # A definition inside a quotation, which only the rendered reading resolves.
        ("a quoted definition's #page=5 changed to #page=22", "> [Fern v. Pines][f], 411 F.3d 40 (9th Cir. 2005), holds it.\n>\n> [f]: %s" % PDF5, PDF5, "page=5", "page=22", PAIRING)):
    r = spec(text, [FERN1], verdictUrls={"411 F.3d 40": held}, edits=[{"find": find, "replace": rep, "why": "w"}])
    check(unap(r) == [(find, why)] and nums(r)[:2] == (1, 1) and held.split("#")[0] in r["body"] and rep not in r["memo"].replace(find, ""),
          "(6.1) %s is refused, and Fern stays linked to the address as written (%s, %s)" % (label, unap(r), nums(r)))
# Links only the rendered reading finds (Pandoc renders both as links; the raw-text pattern stops
# at the first ']' in the words): a fragment change is still refused.
for label, words in (("a code span holding ']'", "Fern `v]` Pines"), ("brackets nested twice", "Fern [v [x]] Pines")):
    text = "[%s](%s), 411 F.3d 40 (9th Cir. 2005), holds it." % (words, PDF5)
    r = spec(text, [FERN1], verdictUrls={"411 F.3d 40": PDF5}, edits=[{"find": "page=5", "replace": "page=22", "why": "w"}])
    check(unap(r) == [("page=5", PAIRING)] and "page=22" not in r["memo"],
          "(6.1) a link whose words hold %s: its fragment changed is refused (%s)" % (label, unap(r)))
for label, text, find, rep in (
        ("the blank line before a used definition removed (it becomes paragraph text)", REF_ON(F1U), "holds it.\n\n[f]:", "holds it.\n[f]:"),
        ("a used definition indented four spaces (indented code)", REF_ON(F1U), "[f]: https", "    [f]: https"),
        ("a used definition moved into the quotation above it, lazily", "> " + REF_ON(F1U), "holds it.\n\n[f]:", "holds it.\n> [f]:"),
        ("an inline link wrapped in backticks", INL_ON(F1U), "[Fern v. Pines](%s)" % F1U, "`[Fern v. Pines](%s)`" % F1U),
        ("an inline link put in an HTML comment", INL_ON(F1U), "[Fern v. Pines](%s)" % F1U, "<!-- [Fern v. Pines](%s) -->" % F1U),
        ("the link's paragraph indented four spaces", "Before.\n\n" + INL_ON(F1U), "Before.\n\n", "Before.\n\n    "),
        ("an unclosed fence opened above the link", "Before.\n\n" + INL_ON(F1U), "Before.\n\n", "Before.\n\n```\n"),
        # A footnote no text refers to renders nothing (Pandoc drops it), so the link in it goes.
        ("the only reference to the footnote holding the link taken out", "Fern holds it.[^1]\n\n[^1]: See " + INL_ON(F1U), "Fern holds it.[^1]", "Fern holds it.")):
    r = spec(text, [FERN1], verdictUrls=F1V, edits=[{"find": find, "replace": rep, "why": "w"}])
    check(unap(r) == [(find, DROPS)] and r["counts"]["sourcesLinked"] == 1,
          "(6.2) %s: the link no longer renders, so the edit is refused and Fern stays linked (%s, %s)" % (label, unap(r), nums(r)))
for label, text, held, find, rep in (
        ("a blank line added before the definition", REF_ON(F1U), F1U, "holds it.\n\n[f]:", "holds it.\n\n\n[f]:"),
        ("the definition moved above later text", REF_ON(F1U) .replace("\n\n[f]", "\n\nLater text.\n\n[f]"), F1U, "holds it.\n\nLater text.\n\n[f]: %s" % F1U, "holds it.\n\n[f]: %s\n\nLater text." % F1U),
        ("a reference link rewritten inline on the same whole address", REF_ON(PDF5), PDF5, "[Fern v. Pines][f]", "[Fern v. Pines](%s)" % PDF5),
        ("text outside the link", REF_ON(PDF5), PDF5, "holds it.", "held it."),
        ("a sentence added after the link's paragraph", INL_ON(F1U), F1U, "holds it.", "holds it.\n\nThe question is open.")):
    r = spec(text, [FERN1], verdictUrls={"411 F.3d 40": held}, edits=[{"find": find, "replace": rep, "why": "w"}])
    check(unap(r) == [] and nums(r)[:2] == (1, 1), "(6.2) control: %s applies, Fern linked (%s, %s)" % (label, unap(r), nums(r)))
# Where the rendered reading and the raw-text reading disagree about a link (here a link written
# inside a code span: no reader renders it, but it is link-shaped), an edit that changes it is
# refused rather than let through on the rendered reading alone.
r = spec(INL_ON(F1U) + " Compare `[Lark](https://archive.example/lark)` in the record.", [FERN1], verdictUrls=F1V,
         edits=[{"find": "`[Lark](https://archive.example/lark)`", "replace": "`[Lark](https://archive.example/other)`", "why": "w"}])
check(unap(r) == [("`[Lark](https://archive.example/lark)`", PAIRING)] and "archive.example/other" not in r["memo"],
      "(6.2) an edit to link-shaped text the rendered reading does not count as a link is refused (%s)" % (unap(r),))

print("links (sixth review): only the citation's own date parenthetical dates a work")
# A year in an explanatory parenthetical ('discussing', 'noting', or any lower-case word of four
# letters or more that is not a month or 'supp.') is prose: it can withhold credit, never earn it.
HART = "Robin Hart, [*The Law of Tides*](https://archive.example/tides) %s, says so."
for paren in ("(discussing the flood of 2001)", "(noting the 2001 flood)", "(Discussing the flood of 2001)", "(citing a 2001 survey)",
              "(as revised in 2001)", "(on the 2001 storms)", "(flood of 2001)",
              # an opener alone, with no other long lower-case word
              "(Discussing 2001)", "(see 2001)", "(noting 2001)"):
    r = spec(HART % paren, [TIDES_A, TIDES_B], verdictUrls=TIDES_U)
    check(nums(r)[1] == 0, "(6.3) %s does not choose Arbor's 2001 book for a link on the shared title: no credit (%s)" % (paren, nums(r)))
# Seventh review: these controls name Arbor, whose address the link has; with Robin Hart named
# before the link the author withholds credit (7.4), whatever the date says.
for paren in ("(2001)", "(Harbor Press 2001)", "(2d ed. 2001)", "(rev. ed. 2001)", "(Feb. 2001)", "(June 2001)", "(Supp. 2001)", "(Lena Arbor ed., 2001)",
              # a month or 'supp.' written in lower case is still date matter
              "(june 2001)", "(supp. 2001)"):
    r = spec(HART.replace("Robin Hart", "Lena Arbor") % paren, [TIDES_A, TIDES_B], verdictUrls=TIDES_U)
    check(nums(r)[1] == 1, "(6.3) control: %s is the citation's own date: credited to Arbor (%s)" % (paren, nums(r)))
for text, want in (("[Alder v. Vale](%s), 411 F.3d 40 (9th Cir. 2005), holds it." % AU, 1),
                   ("[Alder v. Vale](%s), 411 F.3d 40 (D. Me. Mar. 1, 2005), holds it." % AU, 1),
                   ("[Alder v. Vale](%s), 411 F.3d 40 (discussing the 2006 order), holds it." % AU, 0),
                   ("[Alder v. Vale](%s), 411 F.3d 40 (discussing the 2005 order), holds it." % AU, 1)):
    r = spec(text, [AV], verdictUrls=AVU)
    check(nums(r)[:2] == (1, want), "(6.3) %r: %s (%s)" % (text[38:], "credited" if want else "not credited", nums(r)))

print("links (sixth review): recount refuses what it did not write between the block's first and last lines")
s6 = runs5[0]["memo"].rstrip("\n") + "\n" + FOOT
code, rc6 = recount(runs5[0], s6.replace("holds it.", "holds it. *Lark v. Pines*, 412 F.3d 50 (9th Cir. 2005), agrees."), edited=True)
rec6 = rc6["memo"] if code == 0 else s6
REFL = "Link check reference: %s." % runs5[0]["links"]["recheck"]["ref"]
for label, memo, stray in (
        ("a section inserted before the reference line of a recounted block", rec6.replace(REFL, "## Supplement\n\nThe new injunction expires Friday.\n\n" + REFL), ["## Supplement", "The new injunction expires Friday."]),
        ("a line run onto the reference line's paragraph", rec6.replace(REFL, "The new injunction expires Friday.\n" + REFL), ["The new injunction expires Friday."]),
        ("a sentence added to the block's first paragraph", rec6.replace("still answers.", "still answers. The new injunction expires Friday.", 1), ["The new injunction expires Friday."]),
        ("a row added to its list", rec6.replace(": the run holds no address for it.", ": the run holds no address for it.\n- The new injunction expires Friday.", 1) if ": the run holds no address for it." in rec6 else rec6.replace(REFL, "- The new injunction expires Friday.\n\n" + REFL), ["- The new injunction expires Friday."]),
        ("a section inserted into the run's own block", s6.replace(REFL, "## Supplement\n\nThe new injunction expires Friday.\n\n" + REFL), ["## Supplement", "The new injunction expires Friday."]),
        # Lines of the block's own forms where the recount does not write them.
        ("a second reference line inside the block", rec6.replace("\n\nThese counts were made again", "\n\nLink check reference: 0123456789abcdef.\n\nThese counts were made again", 1), ["Link check reference: 0123456789abcdef."]),
        ("a part run onto the paragraph above it", rec6.replace("\n\nThese counts were made again", "\nThese counts were made again", 1), ["These counts were made again"])):
    code, rc = recount(runs5[0], memo, edited=True)
    check(code == 3 and all(x in rc for x in stray) and "not one the recount writes" in rc and REFL not in rc,
          "(6.4) %s: refused (exit 3), the stray lines named, nothing deleted (%s)" % (label, (code, rc[-160:]) if code else (code, rc["counts"])))
# Every block form the check writes is one it accepts back: a second edited recount of memos whose
# blocks carry each part (not linked, removed, other source, untied, relative, unlisted citations).
FORMS = (TWO + " See [the brief](https://evil.example/brief) and [the map](maps/harbor.pdf). Ivy Code § 52 applies."
         " [Lark v. Reed](https://archive.example/fern), 413 F.3d 60 (9th Cir. 2005), agrees. [The record](https://archive.example/fern) says so.")
r6f = spec(FORMS, [FERN2, LARK3], verdictUrls=FERN2_URL)
sf = r6f["memo"].rstrip("\n") + "\n" + FOOT
# The run's own removals are not listed after a hand edit, so the hand edit adds one of each.
ADD6 = (" See [the order](https://evil.example/order), [Lark v. Reed](https://archive.example/fern), 413 F.3d 60 (9th Cir. 2005),"
        " [the chart](maps/chart.pdf) and <a href=\"https://archive.example/fern\">the opinion</a>.")
code, rcf = recount(r6f, sf.replace("Ivy Code § 52 applies.", "Ivy Code § 52 applies." + ADD6), edited=True)
code2, rcf2 = recount(r6f, rcf["memo"].replace("## Discussion\n", "## Discussion\nThe question is open.\n", 1) if code == 0 else sf, edited=True)
PARTS6 = ("Not linked:", "taken out of the memo because its address is not", "taken out of the memo because its words name", "could not tie", "reduced to",
          "citation in the text", "written as an HTML anchor", "These counts were made again")
parts = [p for p in PARTS6 if code == 0 and p in rcf["block"]]
check(code == 0 and code2 == 0 and parts == list(PARTS6) and rcf2["oldBlock"] == rcf["block"],
      "(6.4) control: a block with every kind of part, recounted after one edit and again after another, is accepted (%s)" % ((code, code2, parts, rcf2 if code2 else ""),))
# Under each list, only rows of that list's own form: a line run on below a row is refused.
for label, row in (("an address row", "\n- `"), ("a not-linked row", "\n- Lark")):
    at = rcf["memo"].find(row) if code == 0 else -1
    end = rcf["memo"].find("\n", at + 1) if at >= 0 else -1
    memo = rcf["memo"][:end] + "\nThe new injunction expires Friday." + rcf["memo"][end:] if end >= 0 else rcf["memo"] if code == 0 else sf
    code3, rc = recount(r6f, memo, edited=True)
    check(at >= 0 and code3 == 3 and "The new injunction expires Friday." in rc and "not one the recount writes" in rc,
          "(6.4) a line run on below %s: refused (exit 3) and named (%s)" % (label, (at, code3, rc[-120:] if code3 else rc["counts"])))
r6a =spec(INL_ON(F1U), [FERN1], verdictUrls=F1V)
sa6 = r6a["memo"].rstrip("\n") + "\n" + FOOT
code, rca = recount(r6a, sa6.replace("holds it.", "holds it. The question is open."), edited=True)
code2, rca2 = recount(r6a, rca["memo"].replace("The question is open.", "The question stays open.") if code == 0 else sa6, edited=True)
check(code == 0 and "The one authority this memo cites is linked" in rca["block"] and code2 == 0 and rca2["oldBlock"] == rca["block"],
      "(6.4) control: so is the block of a memo whose one authority is linked (%s)" % ((code, code2, ascii(rca["block"][:80]) if code == 0 else rca),))
r6e = spec("No authority is cited here; see [Fern v. Pines](https://archive.example/fern), 412 F.3d 50 (9th Cir. 2005).", [FERN2], verdictUrls=FERN2_URL)
se6 = r6e["memo"].rstrip("\n") + "\n" + FOOT
code, rce = recount(r6e, se6.replace("; see [Fern v. Pines](https://archive.example/fern), 412 F.3d 50 (9th Cir. 2005).", ".").replace("No authority", "Still no authority"), edited=True)
code2, rce2 = recount(r6e, rce["memo"].replace("Still no", "Yet still no") if code == 0 else se6, edited=True)
check(code == 0 and "As changed by hand" in rce["block"] and code2 == 0 and rce2["oldBlock"] == rce["block"],
      "(6.4) control: so is the block of a memo left with nothing to count (%s)" % ((code, code2, ascii(rce["block"][:80]) if code == 0 else rce),))

print("links (sixth review): a 1.6.44 memo with text added after its block is refused without --edited")
for label, tail in (("an unheld address", "\nSee https://stray.example/order.\n"),
                    ("a citation no authority lists", "\n*Omega v. Psi*, 999 U.S. 1 (1999), also holds.\n"),
                    ("a bare email address the check makes inert", "\nWrite to clerk@court.example.\n")):
    code, rc = recount(old_fern, fern_saved.rstrip("\n") + "\n" + tail)
    check(code == 3 and "--edited" in rc, "(6.5) %s after a 1.6.44 memo's block, without --edited: refused (%s)" % (label, code if code else rc["counts"]))
code, rc = recount(old_fern, fern_saved)
check(code == 0, "(6.5) control: the untouched 1.6.44 memo with its footer still recounts (%s)" % (code,))
code, rc = recount(old_fern, fern_saved.rstrip("\n") + "\n\nSee [Fern v. Pines](https://archive.example/fern), 411 F.3d 40 (9th Cir. 2005), again.\n")
check(code == 0 and rc["block"] == OLD_BLOCK, "(6.5) control: as for a current memo, text after the block that changes nothing is accepted (%s)" % (code,))
code, rc = recount(old_alder, old_alder["memo"].rstrip("\n") + "\n" + FOOT)
check(code == 0 and rc["counts"]["sourcesLinked"] == 0, "(6.5) control: so does the 1.6.44 memo this version judges differently (%s)" % (code,))

print("links (sixth review): the last pass reads each line's leading indentation once")
ts = {}
for n in (6000, 24000):
    ts[n], rr = timed_spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.\n\n" + " " * n + "The clerk wrote [Order]: denied. " * n, [C(0)], limit=60)
    check(rr is not None, "(6.6) a line of %d spaces and %d '[Order]:' labels: the run finishes, in %.2fs" % (n, n, ts[n]))
grow = (ts[24000] - base_t) / max(ts[6000] - base_t, 0.05)
check(grow < 8, "(6.6) four times the indentation and labels take at most about four times as long, not sixteen (%.1fx; %.2fs and %.2fs, base %.2fs)" % (grow, ts[6000], ts[24000], base_t))
ts = {}
for n in (2000, 8000):
    # The other links are on the held address, so the link check keeps them as written and the
    # time measured is Finalize's (taking out thousands of unheld links is another path).
    body = INL_ON(F1U) + " " + " ".join("[Order %d](%s)" % (k, F1U) for k in range(n))
    ts[n], rr = timed_spec(body, [FERN1], limit=120, verdictUrls=F1V, edits=[{"find": "[Fern v. Pines](%s)" % F1U, "replace": "Fern v. Pines", "why": "w"}])
    check(rr is not None and [u["reason"] for u in rr["unapplied"]] == [DROPS], "(6.6) Finalize's message for an edit dropping the first of %d links: given, in %.2fs" % (n + 1, ts[n]))
grow = (ts[8000] - base_t) / max(ts[2000] - base_t, 0.05)
check(grow < 8, "(6.6) four times the links take at most about four times as long (%.1fx; %.2fs and %.2fs, base %.2fs)" % (grow, ts[2000], ts[8000], base_t))

print("links (seventh review): Finalize may not change which linked footnote a reference points to")
# The guard compares, before and after each edit, the rendered references to footnotes that hold a
# link, in order, each as its note's rendered links. An edit may not add or remove such a reference,
# nor change the note any reference points to. A reordering is allowed only where each reference
# went with its own sentence (the sentence before each marker after the edit is most like the one
# before the same note's marker in the passage, and like no other note's); where that cannot be
# told, the edit is refused.
FN_SWAP = "the replacement changes which footnote a passage cites: keep each footnote marker with the sentence it supports"
FN_COUNT = "the replacement adds or removes a reference to a footnote that holds a link: keep each footnote marker where it is"
MORA = "Mora v. Elm, 412 F.3d 50 (9th Cir. 2006)"
MU = "https://archive.example/mora"
FMV = {"411 F.3d 40": F1U, "412 F.3d 50": MU}
NOTES = "\n\n[^f]: [Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005).\n\n[^m]: [Mora v. Elm](%s), 412 F.3d 50 (9th Cir. 2006)." % (F1U, MU)
PM = "The port must close.[^f] The ferry may sail.[^m]"


def note_of(r, sentence):
    """The citation in the footnote the finished memo puts after sentence ('' if none)."""
    m = re.search(re.escape(sentence) + r"\[\^(\w+)\]", r["memo"])
    if not m:
        return ""
    d = re.search(r"^\[\^%s\]: (.*)$" % m.group(1), r["memo"], re.M)
    return d.group(1) if d else ""


for label, text, find, rep, why in (
        ("the two markers swapped (the review's edit)", PM, PM, "The port must close.[^m] The ferry may sail.[^f]", FN_SWAP),
        ("the markers swapped and the sentences reworded", PM, PM, "The port must close at once.[^m] The ferry may still sail.[^f]", FN_SWAP),
        ("the sentences swapped around markers left in place", PM, PM, "The ferry may sail.[^f] The port must close.[^m]", FN_SWAP),
        ("one marker swapped by an edit to its first half only", PM, "close.[^f] The ferry may sail.[^m]", "close.[^m] The ferry may sail.[^f]", FN_SWAP),
        ("the definitions' labels exchanged", PM, "[^f]: [Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005).\n\n[^m]: [Mora v. Elm](%s), 412 F.3d 50 (9th Cir. 2006)." % (F1U, MU),
         "[^m]: [Fern v. Pines](%s), 411 F.3d 40 (9th Cir. 2005).\n\n[^f]: [Mora v. Elm](%s), 412 F.3d 50 (9th Cir. 2006)." % (F1U, MU), FN_SWAP),
        # Mora's note is then referred to by nothing, so it renders nothing and its link is lost.
        ("both markers made the same note", PM, PM, "The port must close.[^f] The ferry may sail.[^f]", DROPS),
        ("one of two uses of a note re-pointed to the other note", "The port must close.[^f] The dock may open.[^m] The ferry may sail.[^m]",
         "The dock may open.[^m]", "The dock may open.[^f]", FN_COUNT),
        ("the second use of a linked note deleted (the review's edit)", "The port must close.[^f] The dock may open.[^f] The ferry may sail.[^m]", "The dock may open.[^f]", "The dock may open.", FN_COUNT),
        ("a reference to a linked note added", PM, "The ferry may sail.[^m]", "The ferry may sail.[^m] The dock may open.[^f]", FN_COUNT),
        ("a marker moved to the next sentence of a passage", "The port must close.[^f] The dock may open. The ferry may sail.[^m]",
         "The port must close.[^f] The dock may open.", "The port must close. The dock may open.[^f]", FN_SWAP)):
    r = spec(text + NOTES, [FERN1, MORA], verdictUrls=FMV, edits=[{"find": find, "replace": rep, "why": "w"}])
    check(unap(r) == [(find, why)] and "Fern" in note_of(r, "The port must close.") and nums(r)[:2] == (2, 2),
          "(7.1) %s: refused, Fern stays on the port's holding (%s, %s)" % (label, unap(r), nums(r)))
for label, text, find, rep, port in (
        ("a typo fixed in a sentence ending with a marker", PM, "The port must close.[^f]", "The port must shut.[^f]", "The port must shut."),
        ("a sentence moved with its marker", PM, PM, "The ferry may sail.[^m] The port must close.[^f]", "The port must close."),
        ("two paragraphs moved with their markers", "The port must close.[^f]\n\nThe ferry may sail.[^m]", "The port must close.[^f]\n\nThe ferry may sail.[^m]",
         "The ferry may sail.[^m]\n\nThe port must close.[^f]", "The port must close."),
        ("both sentences reworded, markers in place", PM, PM, "The port must close now.[^f] The ferry may sail later.[^m]", "The port must close now."),
        ("a sentence added between the two", PM, "close.[^f] The ferry", "close.[^f] The dock may open. The ferry", "The port must close."),
        ("a tense change in the find with no marker", PM, "The ferry may sail.", "The ferry might sail.", "The port must close."),
        ("a reference to a note with no link removed", PM + " The dock is old.[^n]", " The dock is old.[^n]", "", "The port must close."),
        # Rewording with no evidence of a swap: nothing more alike than the sentence's own, or only
        # as alike, or alike only below one half, is a reason to refuse.
        ("a marked sentence rewritten in new words", PM, "The port must close.[^f]", "Gates may shut now.[^f]", "Gates may shut now."),
        ("a typo fixed after an earlier sentence of the paragraph", "Rules apply. " + PM, "The port must close.[^f]", "The port must shut.[^f]", "The port must shut."),
        ("two clauses of one sentence reordered with their markers", "Fern holds the port must close[^f] and Mora holds the ferry may sail.[^m]",
         "Fern holds the port must close[^f] and Mora holds the ferry may sail.[^m]", "Mora holds the ferry may sail[^m] and Fern holds the port must close.[^f]", "Fern holds the port must close."),
        ("a reference in a table cell past the header's width (it renders nothing) removed", PM + "\n\n| a |\n|---|\n| b | c[^f] |", " c[^f] |", " c |", "The port must close.")):
    t = text + NOTES + ("\n\n[^n]: The harbor master's log." if "[^n]" in text else "")
    r = spec(t, [FERN1, MORA], verdictUrls=FMV, edits=[{"find": find, "replace": rep, "why": "w"}])
    check(unap(r) == [] and re.sub(r"\[\^\w+\]", "", rep)[:12] in re.sub(r"\[\^\w+\]", "", r["memo"]) and "Fern" in note_of(r, port) and nums(r)[:2] == (2, 2),
          "(7.1) control: %s applies, Fern still on the port's holding (%s, %s)" % (label, unap(r), nums(r)))
# Reorderings the guard cannot tell from a swap: refused.
W400 = " ".join("w%d" % i for i in range(400))
for label, text, find, rep in (
        ("a sentence moved and reworded past recognition", PM, PM, "Boats sail.[^m] Gates must close.[^f]"),
        ("a moved sentence as like the other note's sentence as its own", "The port must close.[^f] The port may open.[^m]",
         "The port must close.[^f] The port may open.[^m]", "The port may close.[^m] The port must close.[^f]"),
        ("a moved sentence more like a nearby unmarked sentence than its own", "Rules apply. The dock may open. " + PM, PM, "The ferry may sail.[^m] The dock must open.[^f]"),
        ("a long sentence copied before the other note's marker", W400 + " port must close.[^f] The ferry may sail.[^m]",
         "port must close.[^f] The ferry may sail.[^m]", "port must close.[^f] " + W400 + " again.[^m]")):
    r = spec(text + NOTES, [FERN1, MORA], verdictUrls=FMV, edits=[{"find": find, "replace": rep, "why": "w"}])
    check(unap(r) == [(find, FN_SWAP)] and "Fern" in note_of(r, "port must close.") and nums(r)[:2] == (2, 2),
          "(7.1) %s: refused, Fern stays on the port's holding (%s, %s)" % (label, unap(r), nums(r)))

print("links (seventh review): an HTML anchor's visible words are compared too")
for label, text, find, rep in (
        ("the anchor's words changed (the review's edit)", '<a href="%s">Fern v. Pines</a>, 411 F.3d 40 (9th Cir. 2005), holds it.' % F1U, ">Fern v. Pines</a>", ">Alder v. Moss</a>"),
        ("the words of an anchor in an HTML block changed", '<p><a href="%s">Fern v. Pines</a> holds it.</p>' % F1U, ">Fern v. Pines</a>", ">Alder v. Moss</a>"),
        ("the second line of an anchor's words changed", '<a href="%s">Fern v.\nPines</a>, 411 F.3d 40 (9th Cir. 2005), holds it.' % F1U, "Fern v.\nPines</a>", "Alder v.\nMoss</a>")):
    r = spec(text, [FERN1], verdictUrls=F1V, edits=[{"find": find, "replace": rep, "why": "w"}])
    check(unap(r) == [(find, PAIRING)] and "Alder v. Moss" not in r["memo"], "(7.2) %s: refused (%s)" % (label, unap(r)))
r = spec('<a href="%s">Fern v. Pines</a>, 411 F.3d 40 (9th Cir. 2005), holds it.' % F1U, [FERN1], verdictUrls=F1V, edits=[{"find": "holds it.", "replace": "held it.", "why": "w"}])
check(unap(r) == [] and "held it." in r["memo"], "(7.2) control: text after the anchor changes (%s)" % (unap(r),))
r = spec('<a href="%s">Fern v. Pines</a>, 411 F.3d 40 (9th Cir. 2005), holds it.' % F1U, [FERN1], verdictUrls=F1V, edits=[{"find": ">Fern v. Pines</a>", "replace": ">Fern v. Pines<!-- checked --></a>", "why": "w"}])
check(unap(r) == [] and nums(r)[:2] == (1, 1), "(7.2) control: a comment put inside the anchor leaves its visible words as they were: applied (%s, %s)" % (unap(r), nums(r)))

print("links (seventh review): a pin corrected inside a link's words, its address unchanged")
# Only a pin: the number after a reporter cite's first page (', 44') or after 'at'. The volume, the
# reporter and the first page are the authority, so a change to any of them is still refused.
for label, words, new in (("the review's pin", "411 F.3d 40, 44", "411 F.3d 40, 45"), ("a pin range", "411 F.3d 40, 44-45", "411 F.3d 40, 44-46"),
                          ("a short form's pin", "Fern, 411 F.3d at 44", "Fern, 411 F.3d at 45"), ("a pin added", "411 F.3d 40", "411 F.3d 40, 45")):
    link = "[%s](%s)" % (words, F1U)
    r = spec(link + " holds it.", [FERN1], verdictUrls=F1V, edits=[{"find": link, "replace": "[%s](%s)" % (new, F1U), "why": "w"}])
    check(unap(r) == [] and "[%s](%s)" % (new, F1U) in r["memo"] and nums(r)[:2] == (1, 1), "(7.3) %s corrected inside the link's words: applied, still linked (%s, %s)" % (label, unap(r), nums(r)))
for label, words, new, addr in (("the volume", "411 F.3d 40, 44", "412 F.3d 40, 44", F1U), ("the first page", "411 F.3d 40, 44", "411 F.3d 41, 44", F1U),
                                ("the reporter", "411 F.3d 40, 44", "411 F.4th 40, 44", F1U), ("the pin and the address", "411 F.3d 40, 44", "411 F.3d 40, 45", F1U + "#p45"),
                                ("the pin and the words around it", "411 F.3d 40, 44", "Mora, 411 F.3d 40, 45", F1U)):
    link = "[%s](%s)" % (words, F1U)
    r = spec(link + " holds it.", [FERN1], verdictUrls=F1V, edits=[{"find": link, "replace": "[%s](%s)" % (new, addr), "why": "w"}])
    check(unap(r) in ([(link, PAIRING)], [(link, DROPS)]), "(7.3) %s changed inside the link: refused (%s)" % (label, unap(r)))

print("links (seventh review): an author written before the link words must be the work's")
# The author slot (a name and a comma, or a possessive, before the link) is read; a stated author
# that does not match the identified work's author withholds credit. One that is there but cannot be
# read as names counts only if its words are the work's author's exactly.
AU_LINK = "%s[*The Law of Tides*](https://archive.example/tides) %s, says so."
for who in ("Robin Hart, ", "R. Hart, ", "Hart, ", "Robin Hart's ", "See Robin Hart, ", "*Robin Hart*, ", "As Robin Hart explains, "):
    for paren in ("(pre-2001 law)", "(2001)", "(Harbor Press 2001)"):
        r = spec(AU_LINK % (who, paren), [TIDES_A, TIDES_B], verdictUrls=TIDES_U)
        check(nums(r)[1] == 0, "(7.4) %r with Arbor's address and %s: no credit (%s)" % (who, paren, nums(r)))
r = spec(AU_LINK % ("Robin Hart, ", "(2001)"), [TIDES_A], verdictUrls=TIDES_U)
check(nums(r)[:2] == (1, 0), "(7.4) a named author who is none of the only candidate's authors: no credit (%s)" % (nums(r),))
for who in ("Lena Arbor, ", "L. Arbor, ", "Arbor, ", "Lena Arbor's ", "See Lena Arbor, ", "*Lena Arbor*, ", "See generally Arbor, ", "", "In her treatise, ", "For example, "):
    r = spec(AU_LINK % (who, "(2001)"), [TIDES_A, TIDES_B], verdictUrls=TIDES_U)
    check(nums(r)[1] == 1, "(7.4) control: %r, Arbor's address and (2001): credited to Arbor (%s)" % (who, nums(r)))
r = spec(AU_LINK % ("Robin Hart & Lena Arbor, ", "(2001)"), ["Lena Arbor & Robin Hart, *The Law of Tides* (2001)"], verdictUrls=TIDES_U)
check(nums(r)[1] == 1, "(7.4) control: two named authors, both the work's, in another order: credited (%s)" % (nums(r),))
r = spec(AU_LINK % ("The Harbor Policy Institute, ", "(2001)"), ["The Harbor Policy Institute, *The Law of Tides* (2001)"], verdictUrls={"Harbor Policy": "https://archive.example/tides"})
check(nums(r)[1] == 1, "(7.4) control: an institutional author as listed: credited (%s)" % (nums(r),))
# More of the family: the same surname with another first name or initial, a second named author who
# is not the work's, and a listed work that names no author at all.
for who in ("R. Arbor, ", "Robin Arbor, ", "Lena Arbor and Robin Hart, ", "Lena Arbor & Robin Hart, "):
    r = spec(AU_LINK % (who, "(2001)"), [TIDES_A], verdictUrls=TIDES_U)
    check(nums(r)[:2] == (1, 0), "(7.4) %r before Arbor's own work (listed alone): no credit (%s)" % (who, nums(r)))
r = spec(AU_LINK % ("Robin Hart, ", "(2001)"), ["*The Law of Tides* (2001)"], verdictUrls={"Law of Tides": "https://archive.example/tides"})
check(nums(r)[:2] == (1, 0), "(7.4) a named author before a work listed with no author: no credit (%s)" % (nums(r),))
# With no author before the link, a parenthetical with short lower-case words is not a date either.
for paren in ("(pre-2001 law)", "(law in 2001)", "(up to 2001)"):
    r = spec(AU_LINK % ("", paren), [TIDES_A, TIDES_B], verdictUrls=TIDES_U)
    check(nums(r)[:2] == (1, 0), "(7.4) %s after the title, no author before it: not the date, no credit (%s)" % (paren, nums(r)))
r = spec(AU_LINK % ("", "(2001)"), ["*The Law of Tides* (2001)"], verdictUrls={"Law of Tides": "https://archive.example/tides"})
check(nums(r)[:2] == (1, 1), "(7.4) control: no author before a work listed with no author: credited (%s)" % (nums(r),))

print("links (seventh review): editions read in full; a stated edition it cannot read matches only the same words")
HV = "Lena Vale, *Harbor Practice* (2d ed. 2020)"
HVU = {"Harbor Practice": "https://archive.example/harbor"}
HP = "Lena Vale, [*Harbor Practice*](https://archive.example/harbor) %s, says so."
for paren in ("(Third Edition 2020)", "(third edition 2020)", "(3rd edn. 2020)", "(3d ed. 2020)", "(Student ed. 2020)", "(Anniversary ed. 2020)",
              "(First American ed., 2020)", "(Thirteenth ed. 2020)", "(2d ed. rev. 2020)", "(ed. 2020)"):
    r = spec(HP % paren, [HV], verdictUrls=HVU)
    check(nums(r)[:2] == (1, 0), "(7.5) %s against the listed 2d ed. 2020: no credit (%s)" % (paren, nums(r)))
for paren in ("(2d ed. 2020)", "(2nd ed. 2020)", "(Second Edition 2020)", "(second edn 2020)", "(2020)", "(paperback ed. 2020)", "(Mara Reed ed., 2020)"):
    r = spec(HP % paren, [HV], verdictUrls=HVU)
    check(nums(r)[:2] == (1, 1), "(7.5) control: %s: credited (%s)" % (paren, nums(r)))
for listed, paren, want in (("Lena Vale, *Harbor Practice* (Student ed. 2020)", "(Student ed. 2020)", 1),
                            ("Lena Vale, *Harbor Practice* (Student ed. 2020)", "(student ed. 2020)", 1),
                            ("Lena Vale, *Harbor Practice* (Student ed. 2020)", "(Teacher ed. 2020)", 0),
                            ("Lena Vale, *Harbor Practice* (Student ed. 2020)", "(2d ed. 2020)", 0),
                            ("Lena Vale, *Harbor Practice* (2020)", "(Student ed. 2020)", 0),
                            ("Lena Vale, *Harbor Practice* (2020)", "(2d ed. 2020)", 1),
                            ("Lena Vale, *Harbor Practice* (2020)", "(rev. ed. 2020)", 1)):
    r = spec(HP % paren, [listed], verdictUrls=HVU)
    check(nums(r)[:2] == (1, want), "(7.5) %s against the listed %r: %s (%s)" % (paren, listed[29:], "credited" if want else "no credit", nums(r)))
# The paperback regression: a format word is not an edition.
for paren in ("(paperback ed. 2001)", "(Paperback ed. 2001)", "(reprint ed. 2001)", "(Kindle ed. 2001)", "(e-book ed. 2001)", "(hardcover ed. 2001)"):
    r = spec(AU_LINK % ("Lena Arbor, ", paren), [TIDES_A, TIDES_B], verdictUrls=TIDES_U)
    check(nums(r)[1] == 1, "(7.5) Lena Arbor, her address and %s: credited (%s)" % (paren, nums(r)))
r = spec(AU_LINK % ("Lena Arbor, ", "(paperback ed. 2001)"), ["Lena Arbor, *The Law of Tides* (paperback ed. 2001)", TIDES_B], verdictUrls=TIDES_U)
check(nums(r)[1] == 1, "(7.5) and against a listed paperback of the same year (%s)" % (nums(r),))

print("links (seventh review): a recounted block's rows are checked against what the block could list")
base7 = rcf["memo"] if isinstance(rcf, dict) else sf


def last_row_end(memo, row):
    at = memo.rfind(row)
    return memo.find("\n", at + 1) if at >= 0 else -1


for label, row, line in (
        ("a backticked sentence after the last untied row (the review's edit)", "\n- `https://archive.example/fern` (on:", "- `The new injunction expires Friday.`"),
        ("the same with an 'on' note", "\n- `https://archive.example/fern` (on:", "- `The new injunction expires Friday.` (on: the order)"),
        ("a backticked sentence after the last unheld-address row", "\n- `https://evil.example/order`", "- `The new injunction expires Friday.` (after: the order)"),
        ("a not-linked row naming no authority", "\n- Lark", "- The new injunction expires Friday: the run holds no address for it."),
        ("an untied row naming an address the run does not hold", "\n- `https://archive.example/fern` (on:", "- `https://evil.example/elsewhere` (on: The new injunction expires Friday)"),
        ("an unheld-address row naming an address the run holds", "\n- `https://evil.example/order`", "- `https://archive.example/fern` (after: The new injunction expires Friday)"),
        ("an unheld-address row holding no address", "\n- `https://evil.example/order`", "- `The-new-injunction-expires-Friday`"),
        ("an untied row whose note is an unheld row's", "\n- `https://archive.example/fern` (on:", "- `https://archive.example/fern` (after: x)` (on: The new injunction expires Friday)")):
    end = last_row_end(base7, row)
    memo = base7[:end] + "\n" + line + base7[end:] if end >= 0 else base7
    code7, rc = recount(r6f, memo, edited=True)
    check(end >= 0 and code7 == 3 and line in rc and "not one the recount writes" in rc,
          "(7.6) %s: refused (exit 3), the line named, nothing deleted (%s)" % (label, (end, code7, rc[-160:] if code7 else rc["counts"])))
# The same line put into the run's own block (no earlier recount) is refused too.
end = last_row_end(sf, "\n- Lark")
code7, rc = recount(r6f, sf[:end] + "\n- `The new injunction expires Friday.`" + sf[end:] if end >= 0 else sf, edited=True)
check(end >= 0 and code7 == 3 and "The new injunction expires Friday" in rc, "(7.6) a backticked sentence put into the run's own block: refused (%s)" % ((end, code7),))

print("links (seventh review): a run of closing parentheses after an address is read in linear time")
ts = {}
for n in (16000, 64000):
    ts[n], rr = timed_spec("*Case v1-0*, 100 U.S. 10 (1990), holds it. See https://court.example/a" + ")" * n + " for more.", [C(0)], limit=60)
    check(rr is not None, "(7.7) an address followed by %d ')': the run finishes, in %.2fs" % (n, ts[n]))
grow = (ts[64000] - base_t) / max(ts[16000] - base_t, 0.05)
check(grow < 8, "(7.7) four times the closers take at most about four times as long, not sixteen (%.1fx; %.2fs and %.2fs, base %.2fs)" % (grow, ts[16000], ts[64000], base_t))
# The counted cut still gives back an entity at an address's end, as GFM does.
for ent in ("&hl;", "&amp;", "&copy;"):
    r = spec("*Fern v. Pines*, 411 F.3d 40 (9th Cir. 2005), holds it. See https://archive.example/fern%s now." % ent, [FERN1], verdictUrls=F1V)
    check(nums(r)[3] == 0 and "[archive.example](https://archive.example/fern)%s now." % ent in r["memo"],
          "(7.7) an address followed by %s: the entity is not part of it, the held address is kept (%s)" % (ent, nums(r)))

print("links: memos without links")
r = run("baseline")
check(r["counts"]["sourcesCited"] == 2 and r["counts"]["sourcesLinked"] == 0 and r["exitState"] == "complete"
      and "- Alpha v. Beta, 500 U.S. 1 (1991): not linked in the text; the tool made the address of its Caselaw Access Project page, "
          "[static.case.law](https://static.case.law/us/500/html/0001-01.html), from the U.S. Reports citation a checker of this run confirmed." in r["memo"],
      "(10) a run whose agents reported no address: counted, listed with the confirmed cite's CAP page (15 review), and the run is still complete")
r = spec("*Case v1-0*, 100 U.S. 10 (1990), holds it.", [{"citation": C(0), "url": ""}], readUrls={"v1-0": ""}, surveyUrls={"v1-0": ""}, unverified=["Case v1-0"])
check(r["links"]["unlinked"] == [{"citation": "Case v1-0, 100 U.S. 10 (1990)", "reason": "no-address", "url": ""}]
      and "- Case v1-0, 100 U.S. 10 (1990): the run holds no address for it." in r["block"],
      "(15 review) with no confirmed cite and no reported address, the row says the run holds none (%s)" % r["links"]["unlinked"])

# Search queries: the wording rule, the other-side lane, and the queries returned for reading.
r = run("baseline")
sq = r["searchQueries"]
check(r["scopeHasQueryRule"] and r["surveysWithQueryRule"] == 4 and r["draftHasFigureRule"],
      "Scope and all four scouts get the query-wording rule; the draft gets the rule on figures built from search results")
check([q["vector"] for q in sq] == ["v1", "v2", "v3", "v4"] and all(q["planned"] == ["q"] and q["run"] == ["q " + q["vector"]] and q["reported"] and q["flagged"] == [] and not q["otherSide"] for q in sq),
      "the result lists each vector's planned queries and the ones its scout ran (%s)" % sq[:1])
check(r["counts"]["searchQueriesFlagged"] == 0 and not any("a figure the question does not give" in l for l in r["logs"]) and r["exitState"] == "complete",
      "a run with no figure in its queries flags none and says nothing")
r = run("seeded-query")
sq = {q["vector"]: q for q in r["searchQueries"]}
check(sq["v2"]["flagged"] == [{"query": 'therapist fees Seattle "$250" "$300"', "stage": "planned", "figures": ["$250", "$300"]}],
      "a planned query carrying prices the question does not give is flagged, with the figures (%s)" % sq["v2"]["flagged"])
check(sq["v3"]["flagged"] == [{"query": "damages reduced 40 percent typical award", "stage": "run", "figures": ["40%"]},
                              {"query": "award over $1,000 cap", "stage": "run", "figures": ["$1000"]}],
      "so is a query a scout ran: a percentage in words, and an amount with a comma (%s)" % sq["v3"]["flagged"])
check(sq["v4"]["otherSide"] and not sq["v1"]["otherSide"] and sq["v1"]["flagged"] == [], "the other-side lane is marked; a clean vector has no flags")
check(r["counts"]["searchQueriesFlagged"] == 3 and any("3 search queries carry a figure the question does not give" in l for l in r["logs"]),
      "the count and the log report three flagged queries (%s)" % r["counts"]["searchQueriesFlagged"])
check(r["exitState"] == "complete", "a flagged query is reported, not treated as a failed run (%s)" % r["exitState"])
r = run("seeded-query", extra={"question": "Is a $250 fee or a 40% reduction typical?"})
sq = {q["vector"]: q for q in r["searchQueries"]}
check(sq["v2"]["flagged"] == [{"query": 'therapist fees Seattle "$250" "$300"', "stage": "planned", "figures": ["$300"]}]
      and [f["figures"] for f in sq["v3"]["flagged"]] == [["$1000"]],
      "a figure the question itself gives is not a guess: only the others are flagged (%s)" % [q["flagged"] for q in sq.values()])
r = run("no-queries")
check(all(not q["reported"] and q["run"] == [] and q["planned"] == ["q"] for q in r["searchQueries"]) and r["exitState"] == "complete",
      "a scout that does not report its queries is shown as not reported, and the planned ones are still listed")
r = run("dead-survey")
check(r["searchQueries"][0]["vector"] == "v1" and not r["searchQueries"][0]["reported"] and r["searchQueries"][1]["reported"],
      "a vector whose scout died is listed with its planned queries and nothing run")
r = run("gapfill")
check(r["gapHasQueryRule"], "the gap-fill agent gets the query-wording rule")

# An earlier memo (args.priorMemo, 1.6.48, ticket SK1): one argument names it; a first agent checks
# and reads it; Scope and Draft are told to read it in full under one rule; the scouts get the list
# of its authorities; those authorities join the candidates; the memo itself never becomes a source.
print("an earlier memo (priorMemo)")
PRIOR = "/Users/someone/AI Memos/Earlier Memo on Remedies.md"


def flat(s):
    return " ".join(str(s).split())


PRIOR_RULE_BITS = [
    "EARLIER MEMO: this research follows up an earlier memo, at " + PRIOR,
    "It is earlier work on a related question, not authority.",
    "Read it first, in full, with the Read tool",
    "Build on it and do not redo what it already settles",
    "verify anything you rely on from it (each authority, quotation and proposition) as you would any other source",
    "cite the sources themselves, never the earlier memo",
    "The new memo must stand on its own: a reader who has not seen the earlier memo must be able to follow it",
    "the new memo says what it takes from the earlier one",
    "never write, edit, move, copy or rename it",
]
r = run("prior-memo")
pm = r["priorMemo"] or {}
check(r["exitState"] == "complete" and pm.get("path") == PRIOR and pm.get("sha256") == "3f" * 32 and pm.get("bytes") == 2048
      and pm.get("title") == "Earlier Memo on Remedies",
      "the result records the earlier memo: its path, its SHA-256 (lower case) and its size (%s)" % pm)
check(r["labels"][:2] == ["prior-memo", "Scope"] and r["optsByLabel"]["prior-memo"]["model"] == "sonnet",
      "a Sonnet agent checks the earlier memo first, before Scope (%s)" % r["labels"][:2])
check(('prior_memo.py" "%s"' % PRIOR) in r["priorCheckPrompt"] and "read the whole file" in flat(r["priorCheckPrompt"])
      and "never write, edit, move, copy or rename it" in r["priorCheckPrompt"],
      "the check agent runs prior_memo.py on the quoted path, reads the whole file and is told not to change it")
missing_scope = [b for b in PRIOR_RULE_BITS if b not in flat(r["scopePrompt"])]
check(not missing_scope and "Never list the earlier memo in mustRead or keyAuthorities" in flat(r["scopePrompt"]),
      "Scope is given the path and the whole rule, and told not to list the earlier memo (%s)" % missing_scope)
missing_draft = [b for b in PRIOR_RULE_BITS if b not in flat(r["draftPromptFull"])]
check(not missing_draft and 'Name the earlier memo there by its title ("Earlier Memo on Remedies") in plain text, with no link, no footnote and no citation' in flat(r["draftPromptFull"])
      and "Never list the earlier memo in citedAuthorities or missingAuthorities" in flat(r["draftPromptFull"]),
      "Draft is given the path and the whole rule, and told how the memo says what it takes from it (%s)" % missing_draft)
check(pm.get("authoritiesListed") == 2 and pm.get("authoritiesInCandidates") == 2 and pm.get("candidatesDropped") == 1,
      "two authorities are carried (the memo's own title and a repeat are left out); the earlier memo the local sweep reported is dropped (%s)" % pm)
scouts = [s for s in r["surveyPrompts"] if s["label"].startswith("survey:v")]
check(len(scouts) == 4 and all("ALREADY KNOWN" in s["prompt"] and "Prior Only v. Case, 600 U.S. 1 (2020)" in s["prompt"] and "Case v2-3, 102 U.S. 23 (1990)" in s["prompt"]
                               and PRIOR not in s["prompt"] for s in scouts),
      "each web scout gets the short form (the earlier memo's authorities), not the memo")
local = [s for s in r["surveyPrompts"] if s["label"] == "survey:local-corpus"]
check(local and ("EARLIER MEMO (another agent reads it; do not report it, and do not change it): " + PRIOR) in local[0]["prompt"],
      "the local sweep is told to leave the earlier memo alone")
tri = r["triagePromptFull"]
check(len(re.findall(r"^\[\d+\] \[IN THE EARLIER MEMO\] ", tri, re.M)) == 2 and PRIOR not in tri
      and "Local memo: Earlier Memo on Remedies" not in tri and "Local memo: Notes on remedies" in tri
      and "give a full read to the ones this question will rest on" in flat(tri),
      "triage sees the earlier memo's two authorities tagged, the other local file, and not the earlier memo")
lead_tags = re.findall(r"^\[\d+\] (.*?) \(from search extract — UNREAD\) \[IN THE EARLIER MEMO: an authority the earlier memo relied on\]", r["draftFindings"], re.M)
check(sorted(lead_tags) == ["Case v2-3, 102 U.S. 23 (1990)", "Prior Only v. Case, 600 U.S. 1 (2020)"],
      "the Draft sees both, unread and tagged, at the head of the leads (%s)" % lead_tags)
silent = [l for l in r["priorText"] if l.split(":")[0] in ("read", "verify", "refute", "cited-read", "history-read", "gapfill", "named-retry") or re.match(r"survey:v\d", l)]
check(not silent and set(r["priorText"]) == {"prior-memo", "Scope", "survey:local-corpus", "triage", "Draft", "Finalize"},
      "only the check, Scope, the local sweep, triage, Draft and Finalize hear of the earlier memo; no reader or checker does (%s)" % r["priorText"])
check("never cite or link the earlier memo, and never list it in the Table of Authorities" in flat(r["finalPromptHead"]),
      "Finalize is told to keep it out of the citations and the Table of Authorities")
check(PRIOR not in json.dumps(r["links"]) and PRIOR not in json.dumps(r["sourceTexts"]) and PRIOR not in r["memo"]
      and "Earlier Memo on Remedies" not in json.dumps(r["links"]) and r["counts"]["cited"] == 2,
      "the earlier memo is in no ledger: not in the links or the held addresses, not among the kept texts, not cited")
r = run("prior-memo+prior-memo-cited+prior-memo-must")
pm = r["priorMemo"] or {}
vtext = "\n".join(r["verifyPrompts"])
check(pm.get("citedEntriesDropped") == 2 and r["counts"]["cited"] == 3 and "Earlier Memo on Remedies" not in vtext and PRIOR not in vtext
      and "Prior Only v. Case, 600 U.S. 1 (2020)" in vtext,
      "the Draft's entries for the earlier memo (by title and by path) are dropped; the authority it took from the earlier memo is cite-checked (%s)" % pm)
check(r["mustRead"] == [] and not any(l.startswith("gapfill") for l in r["labels"]) and r["exitState"] == "complete",
      "Scope's must-read entry for the earlier memo and the Draft's missing-authority entry for it are dropped, and leave no gap (%s)" % r["exitState"])
r = run("prior-memo+prior-memo-read+passages+prior-memo-textfile")
pm = r["priorMemo"] or {}
read_tags = re.findall(r"^\[\d+\] (.*?) \(read in full\) \[IN THE EARLIER MEMO: an authority the earlier memo relied on\]", r["draftFindings"], re.M)
check(pm.get("authoritiesSelectedForReading") == 2 and pm.get("authoritiesReadOpened") == 2 and "Prior Only v. Case, 600 U.S. 1 (2020)" in r["readCitations"]
      and len(read_tags) == 2,
      "when triage picks them, both are read in full and reach the Draft tagged (%s; %s)" % (pm, read_tags))
check(r["sourceTexts"] and all(s["file"] != PRIOR for s in r["sourceTexts"]) and PRIOR not in json.dumps(r["sourceTexts"]),
      "a reader that says its kept text is the earlier memo does not put it among the kept texts the quotation check reads (%d kept)" % len(r["sourceTexts"]))
for scen, why, crashed in (("prior-memo-missing", "no file at this path", 1), ("prior-memo-dead", "the agent that checks it failed twice", 2), ("prior-memo-nohash", "its SHA-256 was not reported", 1)):
    r = run(scen)
    msg = r.get("threw", "")
    check(msg.startswith("Error: legal-research workflow: unusable arguments (priorMemo: the earlier memo " + PRIOR + " could not be used: " + why)
          and "no research agent was started" in msg and r.get("agentsBeforeCrash") == crashed,
          "%s stops the run as an argument problem after %d check agent call(s), before Scope (%s)" % (scen, crashed, msg[:120]))
r = run("baseline")
check(not r["hasPriorKey"] and r["priorText"] == [] and "prior-memo" not in r["labels"] and "[IN THE EARLIER MEMO" not in r["draftFindings"],
      "without priorMemo nothing of it appears: no check agent, no rule, no tag, no result key")

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

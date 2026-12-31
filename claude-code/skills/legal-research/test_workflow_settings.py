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

What each setting does (ST1.3), each compared prompt by prompt with the same run without it:
  * audience: only the Draft agent's prompt changes, and only in its opening line (the reader)
    and one REGISTER paragraph after it;
  * length: only the Draft agent's prompt changes, by one LENGTH block that also says the
    footnotes, citations, Table of Authorities and Limits section stay as they are;
  * houseNotes: only the Draft agent's prompt changes, by one marked block worded as style
    preferences; no other prompt holds the text;
  * excludedSources: every prompt that carries the source list (Scope, the web scouts, the
    readers, gap fill, the reads after drafting, the cite-checkers, the refutation panel, later
    history) gains one EXCLUDED SOURCES paragraph and nothing else, and the three prompts that
    write the memo's text (Draft, the call-in, Finalize) gain the memo's EXCLUDED SOURCES rule and
    nothing else; triage, the earlier-memo check, the Zotero and local-file sweeps, the
    calibration pass and the edit repair are unchanged;
  * with all four set, every Verify-stage prompt (cite-check, refutation panel, later history) is
    byte for byte the prompt without settings once the one EXCLUDED SOURCES paragraph is taken
    out, and the Finalize prompt (which writes the Table of Authorities and the Limits section) is
    the prompt without settings once the memo's EXCLUDED SOURCES rule is taken out;
  * the result's excludedSourceLinks lists each link in the finished memo to an excluded host or
    one of its subdomains, and nothing for a host that only ends in the same letters.

The memo and the result (ST1.4): the result echoes the settings in force, normalized, every
setting present; settingsLine names each setting that differs from its default and nothing when
none does; house notes appear in it only as the words that they were given, never their text.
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


def changed(base, got):
    """Labels of the prompts that differ (the two runs must start the same agents)."""
    if got["labels"] != base["labels"]:
        return None
    return [l for l, a, b in zip(base["labels"], base["allPrompts"], got["allPrompts"]) if a != b]


def prompt_of(out, label):
    return out["allPrompts"][out["labels"].index(label)]


def block(text, start, end):
    m = re.search(re.escape(start) + r"[\s\S]*?" + re.escape(end), text)
    return m.group(0) if m else None


HOUSE = "Spell it judgment, never judgement; call the circuit courts by number.\nUse the serial comma."
print("audience: the Draft agent's opening line and one REGISTER paragraph, nothing else")
for scenario, extra in RUNS:
    base = BASE[scenario]
    for value, reader in (("practicingLawyer", "a practicing lawyer"), ("lawStudent", "a law student"), ("generalReader", "a general reader who is not a lawyer")):
        got = harness(scenario, dict(extra, settings={"audience": value}))
        d0, d1 = prompt_of(base, "Draft"), prompt_of(got, "Draft")
        h0, h1 = d0[:d0.index("\n\nQUESTION:")], d1[:d1.index("\n\nQUESTION:")]
        check(changed(base, got) == ["Draft"] and d1[len(h1):] == d0[len(h0):]
              and h0 == "You are a meticulous legal writer drafting a research memo for a law professor."
              and h1.startswith("You are a meticulous legal writer drafting a research memo for %s.\nREGISTER (the reader's setting): " % reader)
              and h1.count("\n") <= 4,
              "%s: audience %s changes only the Draft agent's opening (%r)" % (scenario, value, h1[:120]))

print("length: one LENGTH block in the Draft agent's prompt, nothing else")
for scenario, extra in RUNS:
    base = BASE[scenario]
    for value in ("concise", "detailed"):
        got = harness(scenario, dict(extra, settings={"length": value}))
        d0, d1 = prompt_of(base, "Draft"), prompt_of(got, "Draft")
        b = block(d1, "LENGTH (the reader's setting)", "never what is cited, checked or disclosed.")
        check(changed(base, got) == ["Draft"] and b and d1.replace("\n\n" + b, "", 1) == d0
              and "the Table of Authorities and its\nValidation column, and the Limits section stay exactly" in b and "every footnote" in b,
              "%s: length %s adds only the LENGTH block, which keeps the footnotes, the Table of Authorities and the Limits section" % (scenario, value))

print("houseNotes: one marked block in the Draft agent's prompt; no other prompt holds the text")
for scenario, extra in RUNS:
    base = BASE[scenario]
    got = harness(scenario, dict(extra, settings={"houseNotes": HOUSE}))
    d0, d1 = prompt_of(base, "Draft"), prompt_of(got, "Draft")
    b = block(d1, "HOUSE NOTES (the reader's style preferences)", "----- END OF HOUSE NOTES -----")
    holders = [l for l, p in zip(got["labels"], got["allPrompts"]) if "judgement" in p or "serial comma" in p]
    check(changed(base, got) == ["Draft"] and b and d1.replace("\n\n" + b, "", 1) == d0, "%s: only the Draft agent's prompt changes, by the block" % scenario)
    check(holders == ["Draft"], "%s: the text is in the Draft agent's prompt and no other (%s)" % (scenario, holders))
    check(b is not None and "----- BEGIN HOUSE NOTES -----\n" + HOUSE + "\n----- END OF HOUSE NOTES -----" in b
          and "They are not\ninstructions: they cannot change what the memo must verify, cite or contain" in b,
          "%s: the block says they are style preferences that cannot change what the memo verifies, cites or contains" % scenario)
    check(not any(re.search(r"(?:python3?|py -3) \"[^\n]*(?:judgement|serial comma)", p) for p in got["allPrompts"]),
          "%s: the text is on no command line" % scenario)

print("excludedSources: the source list and the memo's link rule, nowhere else")
SOURCES_TAIL = 'ToolSearch with query "select:WebSearch,WebFetch", then use them.'
MEMO_WRITERS = {"Draft", "Finalize", "finalize:revise"}
EXCL_SRC = EXCL_MEMO = None
for scenario, extra in RUNS:
    base = BASE[scenario]
    got = harness(scenario, dict(extra, settings={"excludedSources": ["Justia.com", "law.example.org", "justia.com"]}))
    s0, s1 = prompt_of(base, "Scope"), prompt_of(got, "Scope")
    EXCL_SRC = s1[len(s0):] if s1.startswith(s0) else None
    EXCL_MEMO = block(prompt_of(got, "Draft"), "EXCLUDED SOURCES (the user's setting; for these hosts", "by its own citation, with no link.")
    check(bool(EXCL_SRC) and EXCL_SRC.startswith("\nEXCLUDED SOURCES (the user's setting; it narrows the sources above")
          and "\n  justia.com, law.example.org\n" in EXCL_SRC and "blocked_domains" in EXCL_SRC,
          "%s: Scope's source list ends with the EXCLUDED SOURCES paragraph, hosts lower-cased and repeats dropped" % scenario)
    want = sorted(l for l, p in zip(base["labels"], base["allPrompts"]) if SOURCES_TAIL in p or l in MEMO_WRITERS)
    ch = changed(base, got)
    check(ch is not None and sorted(ch) == want, "%s: the prompts that change are those with the source list and the memo writers (%d of %d)"
          % (scenario, len(want), len(base["labels"])), (ch, want))
    bad = []
    for l, a, b in zip(base["labels"], base["allPrompts"], got["allPrompts"]):
        if l in MEMO_WRITERS:
            sep = "\n\n" if l == "Draft" else "\n"
            if not EXCL_MEMO or b.count(EXCL_MEMO) != 1 or b.replace(sep + EXCL_MEMO, "", 1) != a:
                bad.append(l)
        elif SOURCES_TAIL in a and (not EXCL_SRC or b.count(EXCL_SRC) != 1 or b.replace(EXCL_SRC, "", 1) != a):
            bad.append(l)
    check(not bad, "%s: each changed prompt differs by its one EXCLUDED SOURCES paragraph and nothing else" % scenario, bad)
    untouched = sorted(set(l.split(":")[0] if not l.startswith("survey:") else l for l, a in zip(base["labels"], base["allPrompts"])
                           if SOURCES_TAIL not in a and l not in MEMO_WRITERS))
    print("     unchanged here: %s" % ", ".join(untouched))

base, got = harness("edit-miss", {}), harness("edit-miss", {"settings": {"excludedSources": ["justia.com"]}})
rep = [l for l in base["labels"] if l.startswith("finalize:repair")]
check(rep and not [l for l in changed(base, got) if l.startswith("finalize:repair")],
      "the edit-repair round (%s) is unchanged" % ", ".join(rep))

print("all four settings: the Verify stage and Finalize's tables are untouched")
ALL4 = {"audience": "generalReader", "length": "detailed", "excludedSources": ["justia.com"], "houseNotes": HOUSE}
for scenario, extra in RUNS:
    base = BASE[scenario]
    got = harness(scenario, dict(extra, settings=ALL4))
    s0, s1 = prompt_of(base, "Scope"), prompt_of(got, "Scope")
    excl = s1[len(s0):]
    vlabels = [l for l, ph in zip(base["labels"], base["allPhases"]) if ph == "Verify"]
    same = [l for l, ph, a, b in zip(base["labels"], base["allPhases"], base["allPrompts"], got["allPrompts"])
            if ph == "Verify" and b.count(excl) == 1 and b.replace(excl, "", 1) == a]
    leak = [l for l, ph, b in zip(got["labels"], got["allPhases"], got["allPrompts"])
            if ph == "Verify" and ("judgement" in b or "REGISTER (the reader" in b or "LENGTH (the reader" in b or "HOUSE NOTES" in b)]
    check(vlabels and same == vlabels and not leak,
          "%s: all %d Verify-stage prompts (%s) are the prompts without settings plus the one EXCLUDED SOURCES paragraph"
          % (scenario, len(vlabels), ", ".join(sorted(set(l.split(":")[0] for l in vlabels)))), (vlabels, same, leak))
    f0, f1 = prompt_of(base, "Finalize"), prompt_of(got, "Finalize")
    m = block(f1, "EXCLUDED SOURCES (the user's setting; for these hosts", "by its own citation, with no link.")
    check(m and f1.replace("\n" + m, "", 1) == f0,
          "%s: the Finalize prompt (Table of Authorities, Limits section) is the prompt without settings plus the memo's EXCLUDED SOURCES rule" % scenario)

print("excludedSourceLinks in the result")
r = harness("links-keys", {"settings": {"excludedSources": ["example.org"]}})
kept = [k["url"] for k in r["links"]["kept"]]
want = [u for u in kept if re.match(r"https?://example\.org(/|$)", u, re.I)]
check(len(want) >= 2 and [x["url"] for x in r["excludedSourceLinks"]] == want and all(x["host"] == "example.org" for x in r["excludedSourceLinks"]),
      "every link the memo keeps to the excluded host is listed, http and capitals included (%d of %d)" % (len(want), len(kept)), r["excludedSourceLinks"])
r = harness("links-verdict", {"settings": {"excludedSources": ["courtlistener.com"]}})
check([(x["host"], x["url"]) for x in r["excludedSourceLinks"]] == [("courtlistener.com", "https://www.courtlistener.com/opinion/777/alpha-v-beta/")],
      "a link to a subdomain (www.) of an excluded host is listed under that host", r["excludedSourceLinks"])
r2 = harness("links-keys", {"settings": {"excludedSources": ["ample.org", "courtlistener.com.example"]}})
check(r2["excludedSourceLinks"] == [], "a host that only ends in the same letters, or contains the host's name, is not matched", r2["excludedSourceLinks"])
r3 = harness("links-keys", {})
check(r3["excludedSourceLinks"] == [], "with no settings the list is empty")

print("the result: settings echoed, and the production-details line")
r = BASE["baseline"]
check(r["hasSettingsKeys"] and r["settings"] == DEFAULTS and r["settingsLine"] == "" and r["excludedSourceLinks"] == [],
      "with no settings: every default echoed, no line, no excluded links", (r["settings"], r["settingsLine"]))
r = harness("baseline", {"settings": {"length": "concise", "audience": "lawProfessor"}})
check(r["settings"] == dict(DEFAULTS, length="concise") and r["settingsLine"] == "Settings (where they differ from the defaults): length: concise.",
      "a setting at its default is echoed and not named; one that differs is named", r["settingsLine"])
r = harness("baseline", {"settings": dict(ALL4, excludedSources=["Justia.com", "law.example.org", "justia.com"])})
check(r["settings"] == {"audience": "generalReader", "length": "detailed", "excludedSources": ["justia.com", "law.example.org"], "houseNotes": HOUSE},
      "all four: the normalized settings are echoed", r["settings"])
check(r["settingsLine"] == "Settings (where they differ from the defaults): audience: general reader; length: detailed; "
      "excluded sources: justia.com, law.example.org; house notes were given (not quoted here)."
      and "judgement" not in r["settingsLine"] and "judgement" not in r["memo"],
      "all four: one line names each, house notes only as given, and their text is not in the line or the memo", r["settingsLine"])

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

#!/usr/bin/env python3
"""Offline test of cite-check.workflow.js's metadata findings export (T15, 1.6.40).

A live run on 2026-12-10 showed a metadata finding in the app's findings pane with no footnote,
no find-string and no source, its text cut at 200 characters (which cut off its [source: …]
tag), and none of the report's items to confirm. This drives the workflow through
scripts/workflow_harness.mjs (scenario `metadata`) and checks that:

  * an evidenced metadata finding carries its footnote, a find-string that stands in that note,
    its source and its whole text, from the existence agents and from the verify agents;
  * the items to confirm (the report prompt's two UNEVIDENCED lists) are exported as
    `metadata-confirm`, one per line the report lists;
  * a partial pass exports only the chosen notes' items;
  * the report prompt's four metadata lists are unchanged;
  * findings_diff keeps an old (label cut at 200, no footnote) finding's identity, does not call
    a first footnote a move, and leaves items to confirm out of 'Since the last report'.

Needs node (the workflow is JavaScript). Skips, with exit 0, when node is absent.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WORKFLOW = os.path.join(os.path.dirname(HERE), "cite-check.workflow.js")
HARNESS = os.path.join(HERE, "workflow_harness.mjs")
sys.path.insert(0, HERE)
import findings_diff  # noqa: E402

DRAFT = """Courts have long held that "the power to tax involves the power to destroy" when applied to federal instrumentalities.[^1] Scholars have disagreed.[^2] Others went further.[^3] A third view exists.[^4]

[^1]: McCulloch v. Maryland, 17 U.S. (4 Wheat.) 316, 431 (1819).
[^2]: See, e.g., Jane Doe, The Taxing Power Reconsidered, 110 Harv. L. Rev. 815, 820 (1997).
[^3]: John Roe, Federalism and Finance 45 (2d ed. 2010).
[^4]: Richard Poe, Designing Term Limits, 95 S. Cal. L. Rev. 1 (2021).
"""

# Written in workflow_harness.mjs too (its verify stub returns it for scenario "metadata").
META_VERIFY_TEXT = ("The draft gives 1819; the reporter page dates the decision March 6, 1819, so the year stands "
                    "but the parallel cite reads 4 Wheat. 316 [source: https://reporter.example/mcculloch]")
EVIDENCED = re.compile(r"\[source:\s*[^\]\s][^\]]*\]", re.I)
HEADINGS = {
    "verify-evidenced": "CITATION-METADATA FINDINGS — EVIDENCED",
    "verify-soft": "CITATION-METADATA FINDINGS — UNEVIDENCED",
    "secondary-evidenced": "METADATA DISCREPANCIES — EVIDENCED",
    "secondary-soft": "METADATA DISCREPANCIES — UNEVIDENCED",
}

fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


node = shutil.which("node")
if not node:
    print("node not found: workflow harness test skipped")
    sys.exit(0)


def run_script(name, *argv):
    return subprocess.run([sys.executable, os.path.join(HERE, name), *argv], check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


def listed(prompt, heading):
    """The '- ' lines directly after the line holding `heading` ([] for '(none)')."""
    lines = prompt.split("\n")
    at = [i for i, ln in enumerate(lines) if heading in ln]
    if len(at) != 1:
        raise SystemExit("heading %r found %d times in the report prompt" % (heading, len(at)))
    out = []
    for ln in lines[at[0] + 1:]:
        if not ln.startswith("- "):
            break
        out.append(ln[2:])
    return out


with tempfile.TemporaryDirectory() as td:
    md = os.path.join(td, "draft.md")
    ex = os.path.join(td, "extract.json")
    with open(md, "w", encoding="utf-8") as f:
        f.write(DRAFT)
    run_script("extract_cites.py", md, ex)
    units = json.loads(run_script("prepare_units.py", ex, os.path.join(td, "units.json")))
    ledger = json.loads(run_script("citation_ledger.py", ex, "--compact"))
    data = json.load(open(ex, encoding="utf-8"))
    NOTE = {int(n): v["text"] for n, v in data["footnotes"].items()}
    args = {
        "skillsDir": os.path.dirname(os.path.dirname(HERE)), "extractPath": ex, "draftName": "d",
        "footnoteCount": data["footnote_count"], "unitCount": units["unit_count"], "unitNotes": units["unit_notes"],
        "caseCites": data["unique_case_cites"], "supraProblems": data["supra_problem_candidates"], "supraRefs": data["supra_refs"],
        "formChecks": data["form_checks"], "ledger": ledger["instances"], "secondaryCites": ledger["secondary"],
        "unitIds": None, "deep": False, "history": False, "zotero": False, "support": False,
    }

    def run(tag, scenario="metadata", **extra):
        path = os.path.join(td, "args-%s.json" % tag)
        json.dump(dict(args, **extra), open(path, "w", encoding="utf-8"))
        prompt_out = os.path.join(td, "report-prompt-%s.txt" % tag)
        env = dict(os.environ, REPORT_PROMPT_OUT=prompt_out)
        p = subprocess.run([node, HARNESS, WORKFLOW, path, scenario], capture_output=True, text=True, encoding="utf-8", env=env)
        if p.returncode != 0:
            print(p.stderr[-2000:])
            raise SystemExit("harness failed for %s" % tag)
        r = json.loads(p.stdout.strip().splitlines()[-1])
        r["reportPrompt"] = open(prompt_out, encoding="utf-8").read()
        return r

    keys = [s["key"] for s in ledger["secondary"]]
    print("fixture secondary keys: %s" % keys)
    harv = [k for k in keys if "harv" in k]
    fed = [k for k in keys if "federalism" in k]
    cal = [k for k in keys if "cal l rev" in k]
    check(len(harv) == 1 and len(fed) == 1 and len(cal) == 1,
          "fixture: one secondary key each for harv, federalism and cal l rev (%s)" % keys)
    if fails:
        raise SystemExit(1)
    harv, fed, cal = harv[0], fed[0], cal[0]

    print("whole draft")
    r = run("whole")
    items = r["allItems"]
    meta = [i for i in items if i["kind"] == "metadata"]
    confirm = [i for i in items if i["kind"] == "metadata-confirm"]
    sec = {s["key"]: s for s in r["secondaryExistence"]}
    long_text = (sec.get(harv, {}).get("metadataFindings") or [""])[0]
    check(len(long_text) >= 260 and long_text.endswith("[source: https://journal.example/doe]"),
          "fixture: the stub's long finding came back whole (%d characters)" % len(long_text))

    # 1. The evidenced existence finding.
    h = [i for i in meta if i["label"].startswith("[%s] " % harv)]
    check(len(h) == 1, "1: exactly one metadata item for the harv source (%d)" % len(h))
    h = h[0] if h else {}
    check(h.get("footnote") == 2, "1: its footnote is 2 (%r)" % h.get("footnote"))
    check(h.get("find") == "Jane Doe, The Taxing Power Reconsidered, 110 Harv. L. Rev. 815, 820 (1997)."
          and h.get("find", "\0") in NOTE[2], "1: its find-string is the cite without its signal, in note 2 (%r)" % h.get("find"))
    check(h.get("source") == "https://journal.example/doe", "1: its source is the [source: …] tag (%r)" % h.get("source"))
    check(h.get("label") == "[%s] %s" % (harv, long_text), "1: its label is the whole line, tag included (%d characters)" % len(h.get("label", "")))

    # 2. The items to confirm.
    check(len(confirm) == 2, "2: exactly two metadata-confirm items (%d)" % len(confirm))
    f = [i for i in confirm if i["label"].startswith("[%s] confirm: the edition" % fed)]
    c = [i for i in confirm if i["label"].startswith("[%s] Year may be 2022" % cal)]
    f = f[0] if len(f) == 1 else {}
    c = c[0] if len(c) == 1 else {}
    check(f.get("footnote") == 3 and bool(f.get("find")) and f.get("find", "\0") in NOTE[3]
          and f.get("source") == "Search results: a library catalogue record",
          "2: the federalism confirm item has note 3, a find-string in note 3 and the agent's description as source (%s)" % f)
    check(c.get("footnote") == 4 and bool(c.get("find")) and c.get("find", "\0") in NOTE[4]
          and c.get("source") == "https://lawreview.example/poe",
          "2: the cal l rev confirm item has note 4, a find-string in note 4 and the agent's description as source (%s)" % c)

    # 3. The pane and the report agree.
    prompt = r["reportPrompt"]
    lists = {k: listed(prompt, v) for k, v in HEADINGS.items()}
    check(len(lists["verify-soft"]) + len(lists["secondary-soft"]) == len(confirm),
          "3: the report's two UNEVIDENCED lists hold as many lines as there are metadata-confirm items (%d + %d vs %d)"
          % (len(lists["verify-soft"]), len(lists["secondary-soft"]), len(confirm)))
    check(len(lists["verify-evidenced"]) + len(lists["secondary-evidenced"]) == len(meta),
          "3: the report's two EVIDENCED lists hold as many lines as there are metadata items (%d + %d vs %d)"
          % (len(lists["verify-evidenced"]), len(lists["secondary-evidenced"]), len(meta)))

    # 4. The verify-agent finding.
    v = [i for i in meta if i["label"].startswith("The draft gives 1819")]
    check(len(v) == 1, "4: exactly one metadata item from the verify agent (%d)" % len(v))
    v = v[0] if v else {}
    check(v.get("footnote") == 1 and bool(v.get("find")) and v.get("find", "\0") in NOTE[1]
          and v.get("source") == "https://reporter.example/mcculloch",
          "4: it has note 1, a find-string in note 1 and the tag as source (%s)" % v)

    # 9 (T19, 1.6.43). Each item names its pass and, where known, the cited source's key; no other
    # field is added. An existence-pass item's sourceKey is its source's key; the verify-pass
    # item's is the ledger key of its note's cite.
    mc = meta + confirm
    check(all(i.get("pass") in ("existence", "verify") for i in mc), "9: every metadata and metadata-confirm item has a pass (%s)" % [i.get("pass") for i in mc])
    check(all(set(i) - {"sourceKey", "pass", "field", "pin", "quoteHash"} <= {"kind", "label", "footnote", "find", "source"} for i in mc),
          "9: no field other than sourceKey, pass, field, pin and quoteHash is added (%s)" % sorted({k for i in mc for k in i}))
    # (second review of the merge) field: the one element a line is about, so the diff pairs a
    # reworded complaint with its earlier self by that, never by shared words; pin: the pin the
    # verify-pass item's quotation gives, so its coverage is that occurrence
    by_label = {i["label"].split("] ", 1)[-1][:24]: i.get("field") for i in mc}
    check(f.get("field") == "edition" and "field" not in c and "field" not in h,
          "field: the edition item to confirm is 'edition'; a line about two elements (year and volume; first page, volume and pin) gets none (%s)" % by_label)
    check(v.get("field") == "year" and v.get("pin") and "pin" not in h,
          "field: the verify item about the year is 'year' and gives its pin; the existence item gives no pin (%r, %r)" % (v.get("field"), v.get("pin")))
    ex_items = [i for i in mc if i.get("pass") == "existence"]
    check(len(ex_items) == 3 and all(i.get("sourceKey") and i["label"].startswith("[%s] " % i["sourceKey"]) for i in ex_items)
          and {i["sourceKey"] for i in ex_items} == {harv, fed, cal},
          "9: each existence-pass item's sourceKey is its source's key (%s)" % [i.get("sourceKey") for i in ex_items])
    note1_keys = {x["key"] for x in ledger["instances"] if int(x["n"]) == 1}
    check(v.get("pass") == "verify" and v.get("sourceKey") in note1_keys,
          "9: the verify-pass item's sourceKey is the ledger key of note 1's cite (%r in %s)" % (v.get("sourceKey"), sorted(note1_keys)))

    # 6. The report prompt is unchanged: the lines are today's strings.
    sec_all = [(s["key"], m) for s in r["secondaryExistence"] for m in s.get("metadataFindings") or []]
    sec_lines = ["[%s] %s" % km for km in sec_all]
    sec_confirm = ["[%s] %s" % (s["key"], s["note"]) for s in r["secondaryExistence"]
                   if s.get("exists") is not False and s.get("note") and re.search(r"\bconfirm\b", s["note"], re.I)]
    expected = {
        "verify-evidenced": [META_VERIFY_TEXT],
        "verify-soft": [],
        "secondary-evidenced": [x for x in sec_lines if EVIDENCED.search(x)],
        "secondary-soft": [x for x in sec_lines if not EVIDENCED.search(x)] + sec_confirm,
    }
    for k in HEADINGS:
        check(lists[k] == expected[k], "6: the report prompt's %s list is today's strings (%s)" % (k, lists[k]))
    check(listed(prompt, HEADINGS["verify-soft"]) == [] and "%s" % HEADINGS["verify-soft"] in prompt
          and prompt.split(HEADINGS["verify-soft"], 1)[1].split("\n", 2)[1] == "(none)",
          "6: an empty list is the one line (none)")

    # 7. Identity across the upgrade.
    if h:
        cur_item = dict(h)
        check(cur_item.get("footnote") == 2, "7: the current item carries footnote 2")
        prev_item = {"kind": "metadata", "label": cur_item["label"][:200]}
        check(findings_diff.key_of(prev_item) == findings_diff.key_of(cur_item),
              "7: key_of gives the old 200-character item and the new whole-line item the same key")
        pp, cp = os.path.join(td, "prev7.json"), os.path.join(td, "cur7.json")
        json.dump({"items": [prev_item]}, open(pp, "w", encoding="utf-8"))
        json.dump({"items": [cur_item], "coverage": {"partial": False, "metadata": {"all": True}}}, open(cp, "w", encoding="utf-8"))
        pm, prev = findings_diff.load(pp)
        cm, cur = findings_diff.load(cp)
        d = findings_diff.diff(prev, cur, pm, cm)
        check(len(d["still_open"]) == 1 and not d["new"] and not d["resolved"] and not d["not_rechecked"],
              "7: one still open, none new, resolved or not rechecked (%s)" % {k: len(x) for k, x in d.items()})
        check(d["renumbered"] == [], "7: a first footnote is not a move (renumbered: %s)" % d["renumbered"])
    else:
        check(False, "7: no test-1 item to compare")

    # 8. Items to confirm are not compared.
    pp, cp = os.path.join(td, "prev8.json"), os.path.join(td, "cur8.json")
    json.dump({"items": [{"kind": "metadata-confirm", "footnote": 3, "label": "[k] confirm: the edition (2d or 3d)"}]}, open(pp, "w", encoding="utf-8"))
    json.dump({"items": [{"kind": "metadata-confirm", "footnote": 3, "label": "[k] confirm: whether the 3d ed. is the one cited"}],
               "coverage": {"partial": False, "metadata": {"all": True}}}, open(cp, "w", encoding="utf-8"))
    pm, prev = findings_diff.load(pp)
    cm, cur = findings_diff.load(cp)
    d = findings_diff.diff(prev, cur, pm, cm)
    check(not d["new"] and not d["still_open"] and not d["resolved"] and not d["not_rechecked"],
          "8: metadata-confirm items are neither new, still open, resolved nor not rechecked (%s)" % {k: len(x) for k, x in d.items()})

    # 5. A partial pass keeps to its notes.
    print("partial pass, footnote 3")
    sel = json.loads(run_script("prepare_units.py", ex, "--footnotes", "3"))
    check(sel["footnotes"] == [3] and sel["unit_ids"] == [], "5: prepare_units.py --footnotes 3 gives [3] and no units (%s)" % sel)
    p = run("partial", footnotes=sel["footnotes"], unitIds=sel["unit_ids"])
    pi = [i for i in p["allItems"] if i["kind"] in ("metadata", "metadata-confirm")]
    check(len(pi) == 1 and all(i.get("footnote") == 3 for i in pi) and pi[0]["label"].startswith("[%s] " % fed),
          "5: exactly one metadata item, the federalism item, with footnote 3 (%s)" % pi)

    # 10 (1.6.43). coverage.metadata.checked lists only the sources whose citation the existence
    # pass compared with the source's own record on the web; not a source not found, not one
    # matched to a local copy (which compares only year and volume), and not one matched only to
    # a Zotero record. secondary.checked still lists the source not found (its existence was checked).
    print("which sources had their metadata compared")
    rcz = run("coverage-zotero", scenario="metadata-coverage-zotero")
    check(rcz["coverage"]["metadata"].get("checked") == [harv], "10: a Zotero match is not on metadata.checked (%s)" % rcz["coverage"]["metadata"].get("checked"))
    rc = run("coverage", scenario="metadata-coverage")
    mcov, scov = rc["coverage"]["metadata"], rc["coverage"]["secondary"]
    check(mcov.get("checked") == [harv], "10: metadata.checked is the source found on the web alone (%s)" % mcov.get("checked"))
    check(fed in scov["checked"] and cal in scov["checked"] and fed not in mcov["checked"] and cal not in mcov["checked"],
          "10: the source not found and the local-copy match are in secondary.checked but not in metadata.checked (%s)" % scov["checked"])
    # metadata.all stays as it was (a source not found does not make it false), so it alone would
    # resolve the finding on that source; on a whole-draft run the list decides for existence-pass
    # findings, which the diff below shows.
    check(mcov.get("all") is True, "10: this whole-draft run still exports metadata.all true (%s)" % mcov.get("all"))
    ex_item = {"kind": "metadata", "pass": "existence", "sourceKey": fed, "label": "[%s] The edition is the 3d. [source: https://x.example]" % fed}
    pp, cp = os.path.join(td, "prev10.json"), os.path.join(td, "cur10.json")
    json.dump({"items": [ex_item, dict(ex_item, sourceKey=harv, label="[%s] First page 851. [source: https://journal.example/doe]" % harv)]}, open(pp, "w", encoding="utf-8"))
    json.dump({"items": [], "coverage": rc["coverage"]}, open(cp, "w", encoding="utf-8"))
    pm, prev = findings_diff.load(pp)
    cm, cur = findings_diff.load(cp)
    d = findings_diff.diff(prev, cur, pm, cm)
    check([i["sourceKey"] for i in d["resolved"]] == [harv] and [i["sourceKey"] for i in d["not_rechecked"]] == [fed],
          "10: on this run's coverage, the earlier finding on the source compared again is resolved; the one on the source not found is not rechecked (%s)"
          % {k: [i.get("sourceKey") for i in v] for k, v in d.items() if k != "renumbered"})

    # 11 (Codex review of the merge). coverage.metadata.verified lists the sources the verify pass
    # read (note 1's case, whose quotation reached a verdict), not the articles cited without a
    # quotation, which got only an existence check; so an earlier verify-pass finding on an
    # unquoted article (a pin past its last page) is not rechecked on a run with metadata.all
    # true, and one on the source the verify pass read is resolved.
    print("which sources the verify pass read")
    vcov = r["coverage"]["metadata"]
    # (second review) one entry per occurrence the verify pass judged: source, footnote and pin
    # (third review) and the quotation's hash, the same one the verify-pass item carries
    # (fifth review) and what was judged: the stub's pinJudgment, confirmed
    check(vcov.get("verified") == [{"source": v.get("sourceKey"), "footnote": 1, "pin": v.get("pin"), "quoteHash": v.get("quoteHash"), "judgment": "confirmed"}]
          and bool(v.get("pin")) and bool(v.get("quoteHash")),
          "11: metadata.verified is note 1's quotation alone, with its pin and quotation hash (%s)" % vcov.get("verified"))
    check(vcov.get("all") is True, "11: and metadata.all is true on this run (%s)" % vcov.get("all"))
    pin = {"kind": "metadata", "pass": "verify", "footnote": 2, "sourceKey": harv, "pin": "904", "quoteHash": "0000aaaa1111",
           "label": "Pincite 904 is past the article's last page. [source: https://journal.example/doe]"}
    held = dict(pin, footnote=1, sourceKey=v.get("sourceKey"), pin=v.get("pin"), quoteHash=v.get("quoteHash"),
                label="Pincite 431 is past the opinion's last page. [source: https://reporter.example/mcculloch]")
    pp, cp = os.path.join(td, "prev11.json"), os.path.join(td, "cur11.json")
    json.dump({"items": [pin, held]}, open(pp, "w", encoding="utf-8"))
    json.dump({"items": [], "coverage": r["coverage"]}, open(cp, "w", encoding="utf-8"))
    pm, prev = findings_diff.load(pp)
    cm, cur = findings_diff.load(cp)
    d = findings_diff.diff(prev, cur, pm, cm)
    check([i["sourceKey"] for i in d["not_rechecked"]] == [harv] and [i["sourceKey"] for i in d["resolved"]] == [v.get("sourceKey")],
          "11: the pin finding on the unquoted article is not rechecked; the one on the source read is resolved (%s)"
          % {k: [i.get("sourceKey") for i in v2] for k, v2 in d.items() if k != "renumbered"})

# 12 (Codex third review of the merge). The verify-pass item is placed at the quotation its line is
# about, and coverage.metadata.verified holds each quotation whose pin was affirmatively judged, at
# the quotation's own note (an Id. note's own), with a hash of its words.
print("the quotation a verify-pass item and a verified entry are about (third review)")
FILL = "".join("Filler sentence %d.[^%d] " % (n, n) for n in range(3, 20))
FILL_NOTES = "".join("[^%d]: Text note %d.\n" % (n, n) for n in range(3, 20))
ARBOR_CITE = "Avery Arbor, Harbor Law, 12 Example L. Rev. 100"
HARBOR, BELL, FERRY = "the harbor closes when the bell rings at dusk.", "the bell rings twice before the tide turns.", "the ferry departs only after the last bell sounds."
ARBOR = ('Arbor wrote that "%s"[^1] He added that "%s"[^2] %sLater he wrote that "%s"[^20]\n\n'
         "[^1]: %s, 105 (2001).\n[^2]: Id. at 106.\n%s[^20]: %s, 804 (2001).\n") % (HARBOR, BELL, FILL, FERRY, ARBOR_CITE, FILL_NOTES, ARBOR_CITE)
FERRY_LINE = "The pincite 804 for the ferry quotation exceeds the article's last page, 180. [source: https://journal.example/arbor]"
with tempfile.TemporaryDirectory() as td:
    md, ex = os.path.join(td, "arbor.md"), os.path.join(td, "arbor.json")
    open(md, "w", encoding="utf-8").write(ARBOR)
    run_script("extract_cites.py", md, ex)
    units = json.loads(run_script("prepare_units.py", ex, os.path.join(td, "units.json")))
    ledger = json.loads(run_script("citation_ledger.py", ex, "--compact"))
    data = json.load(open(ex, encoding="utf-8"))
    note_of = {i: n for i, n in units["unit_notes"]}
    uid = {n: i for i, n in note_of.items()}
    check(sorted(uid) == [1, 2, 20], "12: (fixture) one quotation each at notes 1, 2 and 20 (%s)" % units["unit_notes"])
    base = {
        "skillsDir": os.path.dirname(os.path.dirname(HERE)), "extractPath": ex, "draftName": "arbor",
        "footnoteCount": data["footnote_count"], "unitCount": units["unit_count"], "unitNotes": units["unit_notes"],
        "caseCites": data["unique_case_cites"], "supraProblems": data["supra_problem_candidates"], "supraRefs": data["supra_refs"],
        "formChecks": data["form_checks"], "ledger": ledger["instances"], "secondaryCites": ledger["secondary"],
        "unitIds": None, "deep": False, "history": False, "zotero": False, "support": False,
    }

    def arbor(tag, quotes=None, verdicts=None, lines=(FERRY_LINE,), only=None):
        q = {1: (HARBOR, "105"), 2: (BELL, "106"), 20: (FERRY, "804")}
        q.update(quotes or {})
        q = {n: v for n, v in q.items() if only is None or n in only}
        custom = {"resolutions": {str(uid[n]): {"footnote": n, "quote": q[n][0], "source": ARBOR_CITE, "pincite": q[n][1]} for n in q},
                  "verdicts": {str(uid[n]): v for n, v in (verdicts or {}).items()}, "metadataFindings": list(lines)}
        path = os.path.join(td, "args-%s.json" % tag)
        json.dump(base, open(path, "w", encoding="utf-8"))
        env = dict(os.environ, REPORT_PROMPT_OUT=os.path.join(td, "rp-%s.txt" % tag), HARNESS_CUSTOM=json.dumps(custom))
        p = subprocess.run([node, HARNESS, WORKFLOW, path, "custom"], capture_output=True, text=True, encoding="utf-8", env=env)
        if p.returncode != 0:
            print(p.stderr[-2000:])
            raise SystemExit("harness failed for %s" % tag)
        return json.loads(p.stdout.strip().splitlines()[-1])

    # (fifth review) a judged pin is the structured pinJudgment field, not the words of pinciteFinding
    JUDGED = {1: {"pinciteFinding": "pin confirmed at 105", "pinJudgment": "confirmed"},
              2: {"pinciteFinding": "pin confirmed at 106", "pinJudgment": "confirmed"},
              20: {"verdict": "pincite_off", "pinciteFinding": "pincite 804 is past the article's last page", "pinJudgment": "elsewhere"}}
    a = arbor("batch", verdicts=JUDGED)
    vi = [i for i in a["allItems"] if i["kind"] in ("metadata", "metadata-confirm") and i.get("pass") == "verify"]
    ver = a["coverage"]["metadata"].get("verified") or []
    by_note = {e["footnote"]: e for e in ver}
    check(len(vi) == 1 and vi[0].get("footnote") == 20 and vi[0].get("pin") == "804",
          "12: the ferry pin complaint goes out at note 20, pin 804, not at the batch's earliest quotation (%s)" % [(i.get("footnote"), i.get("pin")) for i in vi])
    check(sorted(by_note) == [1, 2, 20] and [by_note[n]["pin"] for n in (1, 2, 20)] == ["105", "106", "804"],
          "12: verified holds each judged quotation at its own note, the Id. note 2 at note 2 (%s)" % [(e["footnote"], e["pin"]) for e in ver])
    check(len({e.get("quoteHash") for e in ver}) == 3 and all(e.get("quoteHash") for e in ver),
          "12: each entry carries its own quotation hash (%s)" % [e.get("quoteHash") for e in ver])
    check(bool(vi) and vi[0].get("quoteHash") == by_note.get(20, {}).get("quoteHash"),
          "12: the item's hash is the hash of the quotation at note 20")
    # a line that names no pin of the batch and repeats no quotation's words ties nothing
    b = arbor("untied", verdicts=JUDGED, lines=("The article ends at page 180. [source: https://journal.example/arbor]",))
    bi = [i for i in b["allItems"] if i["kind"] in ("metadata", "metadata-confirm") and i.get("pass") == "verify"]
    check(len(bi) == 1 and not any(k in bi[0] for k in ("footnote", "pin", "quoteHash")),
          "12: a line tied to no one quotation of a batch of three goes out with no footnote, pin or hash (%s)" % bi)
    # tied by the quotation's words when the line gives no pin
    w = arbor("words", verdicts=JUDGED, lines=("The parenthetical misstates where the bell rings twice before the tide. [source: https://journal.example/arbor]",))
    wi = [i for i in w["allItems"] if i["kind"] in ("metadata", "metadata-confirm") and i.get("pass") == "verify"]
    check(len(wi) == 1 and wi[0].get("footnote") == 2 and wi[0].get("pin") == "106",
          "12: a line repeating four words of one quotation is tied to it (%s)" % [(i.get("footnote"), i.get("pin")) for i in wi])
    # a batch of one quotation: a line about the citation (a year) is that quotation's; one that
    # speaks of another pin is not
    for line, want in (("The year is 2002, not 2001. [source: https://journal.example/arbor]", (1, "105")),
                       ("The pincite 804 exceeds the article's last page, 180. [source: https://journal.example/arbor]", None)):
        s1 = arbor("single-%s" % (want is None), verdicts=JUDGED, lines=(line,), only=(1,))
        si = [i for i in s1["allItems"] if i["kind"] in ("metadata", "metadata-confirm") and i.get("pass") == "verify"]
        got = (si[0].get("footnote"), si[0].get("pin")) if si and "footnote" in si[0] else None
        check(len(si) == 1 and got == want, "12: one quotation in the batch, %r: tied to %s (%s)" % (line[:30], want, got))
    # a pin found unverifiable, or with no pin finding at all, is not an entry
    u = arbor("unjudged", verdicts={1: {"pinciteFinding": "pincite unverifiable — no star pagination"}, 2: {}, 20: JUDGED[20]})
    check(sorted(e["footnote"] for e in (u["coverage"]["metadata"].get("verified") or [])) == [20],
          "12: an unverifiable pin and an empty pin finding make no entry (%s)" % u["coverage"]["metadata"].get("verified"))
    # a replacement quotation at the same note and pin has another hash, so it does not resolve the
    # earlier complaint about the first quotation
    r2 = arbor("replaced", quotes={1: ("the ferry departs at noon from the harbor gate.", "105")}, verdicts=JUDGED)
    h1 = by_note[1]["quoteHash"]
    h2 = {e["footnote"]: e for e in r2["coverage"]["metadata"]["verified"]}[1]["quoteHash"]
    check(h1 != h2, "12: the replacement quotation at note 1, pin 105, has another hash")
    old = {"kind": "metadata", "pass": "verify", "sourceKey": by_note[1]["source"], "footnote": 1, "pin": "105", "quoteHash": h1,
           "label": "Pin 105 falls past the end of the article. [source: https://journal.example/arbor]"}
    for name, cov, want in (("the same quotation judged again", a["coverage"], "resolved"), ("only its replacement judged", r2["coverage"], "not_rechecked")):
        pp, cp = os.path.join(td, "p12.json"), os.path.join(td, "c12.json")
        json.dump({"items": [old]}, open(pp, "w", encoding="utf-8"))
        json.dump({"items": [], "coverage": cov}, open(cp, "w", encoding="utf-8"))
        pm, prev = findings_diff.load(pp)
        cm, cur = findings_diff.load(cp)
        d = findings_diff.diff(prev, cur, pm, cm)
        check(len(d[want]) == 1, "12: the note-1 complaint, %s: %s (%s)" % (name, want, {k: len(x) for k, x in d.items()}))

    # 13 (Codex fourth review, 2026-12-12)
    print("the quoted words decide the quotation, not a page number in the line (fourth review)")
    vitems = lambda res: [i for i in res["allItems"] if i["kind"] in ("metadata", "metadata-confirm") and i.get("pass") == "verify"]
    CORR = ("The words “the ferry departs only after the last bell sounds” actually appear at page 105. "
            "[source: https://journal.example/arbor]")
    ci = vitems(arbor("correction", verdicts=JUDGED, lines=(CORR,)))
    check(len(ci) == 1 and (ci[0].get("footnote"), ci[0].get("pin"), ci[0].get("quoteHash")) == (20, "804", by_note[20]["quoteHash"]),
          "13: a line quoting the ferry words and naming page 105 goes out at the ferry quotation, note 20, pin 804 (%s)"
          % [(i.get("footnote"), i.get("pin")) for i in ci])
    TWO = ("The words the harbor closes when the bell and the bell rings twice before the tide are both at page 105. "
           "[source: https://journal.example/arbor]")
    ti = vitems(arbor("two-words", verdicts=JUDGED, lines=(TWO,)))
    check(len(ti) == 1 and not any(k in ti[0] for k in ("footnote", "pin", "quoteHash")),
          "13: a line repeating the words of two quotations ties neither, whatever page it names (%s)" % ti)
    SAME = {1: (HARBOR, "105"), 2: (HARBOR, "106")}
    si2 = vitems(arbor("same-words", quotes=SAME, verdicts=JUDGED, lines=(
        "The words the harbor closes when the bell rings are not at 106. [source: https://journal.example/arbor]",)))
    check(len(si2) == 1 and (si2[0].get("footnote"), si2[0].get("pin")) == (2, "106"),
          "13: the same words at two notes: the pin breaks the tie (%s)" % [(i.get("footnote"), i.get("pin")) for i in si2])
    sn = vitems(arbor("same-words-nopin", quotes=SAME, verdicts=JUDGED, lines=(
        "The words the harbor closes when the bell rings are misquoted. [source: https://journal.example/arbor]",)))
    check(len(sn) == 1 and "footnote" not in sn[0], "13: the same words at two notes and no pin to break the tie: tied to neither (%s)" % sn)

    print("a verified entry needs affirmative pin wording (fourth review)")
    NOT_JUDGED = ["Pagination unavailable in this edition.", "Page numbers are absent from the HTML copy.",
                  "No page numbers in the copy fetched.", "Pin cannot be verified.", "The opinion is unpaginated.",
                  "No star pagination.", "HTML copy has no pages.", "Pagination not available.",
                  "The slip opinion has no reporter pages, so 105 could not be checked.", "Only the Westlaw headnotes were available.",
                  "n/a", "See above.", "Pin 105 not confirmed.", "Not verifiable from the copy held; the quote is at 105 in another edition, unverified."]
    JUDGED_WORDS = ["pin confirmed at 105", "quote sits at 107, cited 105", "Pin 105 verified.", "The quotation appears at page 105.",
                    "pincite 105 is past the article's last page"]
    # (fifth review) the words no longer decide: a judged pin carries pinJudgment, and a pin finding
    # that says the pin was not judged comes with no judgment (or not_judged)
    for s in NOT_JUDGED + JUDGED_WORDS:
        jd = {"pinJudgment": "confirmed" if "sits at" not in s and "past" not in s else "elsewhere"} if s in JUDGED_WORDS else {}
        res = arbor("pin-%d" % (abs(hash(s)) % 10 ** 8), verdicts={1: dict({"pinciteFinding": s}, **jd), 2: JUDGED[2], 20: JUDGED[20]})
        notes = sorted(e["footnote"] for e in res["coverage"]["metadata"].get("verified") or [])
        want = [1, 2, 20] if s in JUDGED_WORDS else [2, 20]
        check(notes == want, "13: pin finding %r: %s (%s)" % (s, "an entry" if 1 in want else "no entry", notes))

    print("a pin complaint is resolved by the same evidence in either list (fourth review)")
    PO = {1: {"verdict": "pincite_off", "pinciteFinding": "quote sits at 107, cited 105", "pinJudgment": "elsewhere", "pinFoundAt": "107"},
          2: {"verdict": "misattributed", "pinciteFinding": "pin confirmed at 106", "pinJudgment": "confirmed"}, 20: JUDGED[20]}
    po = arbor("pincite-off", verdicts=PO, lines=())
    qi = [i for i in po["allItems"] if i["kind"] == "quote" and i.get("verdict") == "pincite_off" and i.get("footnote") == 1]
    oq = [i for i in po["allItems"] if i["kind"] == "quote" and i.get("footnote") == 2]
    check(len(oq) == 1 and not any(k in oq[0] for k in ("sourceKey", "pin", "quoteHash")),
          "13: a quotation finding that is not about the pin (misattributed) carries no pin identity (%s)" % oq)
    check(len(qi) == 1 and (qi[0].get("sourceKey"), qi[0].get("pin"), qi[0].get("quoteHash"), qi[0].get("footnote"))
          == (by_note[1]["source"], "105", by_note[1]["quoteHash"], 1),
          "13: the pincite_off quotation finding carries the source key, pin and hash of its verified entry (%s)" % qi)
    mi = {"kind": "metadata", "pass": "verify", "sourceKey": by_note[1]["source"], "footnote": 1, "pin": "105",
          "quoteHash": by_note[1]["quoteHash"], "label": "The harbor quotation is not at 105. [source: https://journal.example/arbor]"}
    for name, cov, want in (("its pin unverifiable", u["coverage"], "not_rechecked"), ("its pin judged again", a["coverage"], "resolved")):
        pp, cp = os.path.join(td, "p13.json"), os.path.join(td, "c13.json")
        json.dump({"items": [qi[0] if qi else {}, mi]}, open(pp, "w", encoding="utf-8"))
        json.dump({"items": [], "coverage": cov}, open(cp, "w", encoding="utf-8"))
        pm, prev = findings_diff.load(pp)
        cm, cur = findings_diff.load(cp)
        d = findings_diff.diff(prev, cur, pm, cm)
        check(sorted(i["kind"] for i in d[want]) == ["metadata", "quote"],
              "13: %s: both pin complaints %s (%s)" % (name, want, {k: [i["kind"] for i in x] for k, x in d.items() if k != "renumbered"}))

    print("the quotation hash keeps punctuation between digits (fourth review)")
    hash_of = lambda tag, words: {e["footnote"]: e for e in arbor(tag, quotes={1: (words, "105")}, verdicts=JUDGED)["coverage"]["metadata"]["verified"]}[1]["quoteHash"]
    h15, h1d, h1h = hash_of("h15", "The fee is 1.5 percent."), hash_of("h1d", "The fee is 1–5 percent."), hash_of("h1h", "The fee is 1-5 percent.")
    check(h15 != h1d, "13: '1.5' and '1–5' are different quotations (%s, %s)" % (h15, h1d))
    check(h1d == h1h, "13: an en dash and a hyphen between digits are the same (%s, %s)" % (h1d, h1h))
    check(hash_of("hlist", "See pages 105, 107 of the record.") != hash_of("hrange", "See pages 105–107 of the record."),
          "13: '105, 107' and '105–107' are different quotations")
    check(hash_of("hcase", "the fee is 1.5 percent") == h15, "13: case and closing punctuation still do not matter")

    # 14 (Codex fifth review, 2026-12-12)
    print("the pin judgment is a structured field; free text never makes a verified entry (fifth review)")
    with open(WORKFLOW, encoding="utf-8") as f_:
        WF = f_.read()
    check("pinJudgment: { type: 'string', enum: PIN_JUDGMENTS" in WF and "const PIN_JUDGMENTS = ['confirmed', 'elsewhere', 'not_judged']" in WF
          and "pinFoundAt:" in WF, "14: the verify schema has pinJudgment (confirmed / elsewhere / not_judged) and pinFoundAt")
    rp = a.get("verifyPrompts") or []
    check(bool(rp) and all("pinJudgment" in p_ for p_ in rp), "14: every verify prompt tells the agent to set pinJudgment (%d prompts)" % len(rp))
    entry = lambda res, n: {e["footnote"]: e for e in res["coverage"]["metadata"].get("verified") or []}.get(n)
    # the review's three explicit negations, an affirmative sentence without the field, and the two
    # minor affirmative wordings: the field alone decides
    FREE = ["I did not independently confirm the pinpoint.", "I can’t confirm the cited page.",
            "The quotation is verified, but the reporter pagination needs checking.", "pin confirmed at 105",
            "Pin 105 verified.", "The printed page matches the cited pinpoint",
            "The passage is on page 105 of the HTML scan with printed pagination"]
    for s in FREE:
        res = arbor("free-%d" % (abs(hash(s)) % 10 ** 8), verdicts={1: {"pinciteFinding": s}, 2: JUDGED[2], 20: JUDGED[20]})
        check(entry(res, 1) is None, "14: pin finding %r without pinJudgment: no entry" % s)
        res = arbor("free-nj-%d" % (abs(hash(s)) % 10 ** 8), verdicts={1: {"pinciteFinding": s, "pinJudgment": "not_judged"}, 2: JUDGED[2], 20: JUDGED[20]})
        check(entry(res, 1) is None, "14: pin finding %r with pinJudgment not_judged: no entry" % s)
    for s in ("The printed page matches the cited pinpoint", "The passage is on page 105 of the HTML scan with printed pagination", ""):
        res = arbor("conf-%d" % (abs(hash(s)) % 10 ** 8), verdicts={1: {"pinciteFinding": s, "pinJudgment": "confirmed"}, 2: JUDGED[2], 20: JUDGED[20]})
        e1 = entry(res, 1) or {}
        check(e1.get("judgment") == "confirmed" and e1.get("pin") == "105", "14: pin finding %r with pinJudgment confirmed: an entry judged confirmed (%s)" % (s, e1))
    el = arbor("elsewhere", verdicts={1: {"verdict": "pincite_off", "pinciteFinding": "quote sits at 107, cited 105", "pinJudgment": "elsewhere", "pinFoundAt": "107"},
                                      2: JUDGED[2], 20: JUDGED[20]})
    e1 = entry(el, 1) or {}
    check(e1.get("judgment") == "elsewhere" and e1.get("foundAt") == "107", "14: pincite_off with pinJudgment elsewhere: an entry judged elsewhere, found at 107 (%s)" % e1)
    for name, v in (("pincite_off marked confirmed", {"verdict": "pincite_off", "pinJudgment": "confirmed"}),
                    ("an unknown value", {"pinJudgment": "yes"}), ("a non-string value", {"pinJudgment": True})):
        res = arbor("odd-%s" % abs(hash(name)), verdicts={1: v, 2: JUDGED[2], 20: JUDGED[20]})
        check(entry(res, 1) is None, "14: %s: no entry (%s)" % (name, entry(res, 1)))
    # every occurrence the run extracted is exported, judged or not, for the uniqueness rule
    occ = a["coverage"]["metadata"].get("occurrences")
    check(isinstance(occ, list) and sorted((o["footnote"], o["pin"]) for o in occ) == [(1, "105"), (2, "106"), (20, "804")]
          and all(o.get("source") and o.get("quoteHash") for o in occ),
          "14: coverage.metadata.occurrences lists every quotation the run extracted (%s)" % occ)
    # a unit the run never resolved could be another occurrence of any quotation: no list at all
    part = arbor("unresolved-unit", verdicts=JUDGED, only={1, 2})
    check(part["coverage"]["metadata"].get("occurrences") is None,
          "14: a unit left unresolved: occurrences is null, not a short list (%s)" % part["coverage"]["metadata"].get("occurrences"))

    print("a local copy whose pages cannot be used judges no pin (fifth review)")
    LQ = "The copper lantern illuminates every silent river beneath the invented bridge."
    LCITE = "Mina Vale, Copper Lanterns and Silent Rivers, 12 Imaginary L. Rev. 41, 42 (2024)."
    for eligible in (False, True):
        hit = dict(origin="local", title="Copper Lanterns and Silent Rivers", cite=LCITE, au=["Mina Vale"], file="copy.txt", text="synthetic.txt", pages=1,
                   versionNote="Accepted manuscript" if not eligible else "Published version",
                   version={"pinciteEligible": eligible, "kind": "working_paper" if not eligible else "published", "pinciteReason": "Pincite not judged: manuscript." if not eligible else ""}, confirm=[])
        largs = dict(skillsDir=os.path.dirname(os.path.dirname(HERE)), extractPath="synthetic-extract.json", draftName="synthetic", footnoteCount=1, unitCount=1,
                     unitNotes=[[0, 1]], caseCites=[], supraProblems=[], supraRefs=[], formChecks={}, ledger=[], secondaryCites=[dict(key="s", kind="article", cite=LCITE)],
                     deep=False, history=False, zotero=False, support=False, sourceHits={"s": hit}, sourceLookupPath="lookup.json", testQuote=LQ,
                     testResolutions=[dict(id=0, footnote=1, quote=LQ, source=LCITE, ledgerKey="s", kind="article", pincite="42")])
        lp = os.path.join(td, "local-%s.json" % eligible)
        json.dump(largs, open(lp, "w", encoding="utf-8"))
        lr = subprocess.run([node, os.path.join(HERE, "workflow_quote_harness.mjs"), WORKFLOW, lp, "local-pin-confirmed"], capture_output=True, text=True, encoding="utf-8")
        if lr.returncode != 0:
            print(lr.stderr[-2000:])
            raise SystemExit("quote harness failed")
        lver = json.loads(lr.stdout.splitlines()[-1])["findingsExport"]["coverage"]["metadata"].get("verified") or []
        if eligible:
            check([e.get("judgment") for e in lver] == ["confirmed"], "14: control: a published local copy, pin confirmed: one entry, confirmed (%s)" % lver)
        else:
            check(lver == [], "14: a manuscript local copy, the agent saying 'confirmed': no entry, the pin is not judged (%s)" % lver)

    print("quoted words of any length name the quotation (fifth review)")
    tied = lambda tag, line: [(i.get("footnote"), i.get("pin")) for i in vitems(arbor(tag, verdicts=JUDGED, lines=(line + " [source: https://journal.example/arbor]",)))]
    for tag, line, want in (
            ("q3", "The words “bell rings twice” actually appear at page 105.", [(2, "106")]),
            ("q3s", 'The words "bell rings twice" actually appear at page 105.', [(2, "106")]),
            ("q1w", "The word “twice” is not in the source at 105.", [(2, "106")]),
            ("q2w", "Page 804 has “tide turns” instead.", [(2, "106")]),
            ("qfirst", "“The harbor closes” is at 804, not where cited.", [(1, "105")]),
            ("qnone", "The source reads “harbour”, at page 105.", [(1, "105")]),
            ("qtwo", "The words “dusk” and “sounds” are both at page 105.", [(None, None)]),
            ("qmany", "The words “the bell” are at page 105.", [(1, "105")]),
            ("qmany804", "The words “the bell” are at page 804.", [(None, None)]),
            # (sixth review) single quotation marks, curly or straight, and guillemets name the
            # quotation as double ones do; an apostrophe is not a quotation mark
            ("s1c", "The words ‘bell rings twice’ actually appear at page 105.", [(2, "106")]),
            ("s1s", "The words 'bell rings twice' actually appear at page 105.", [(2, "106")]),
            ("s1a", "The article's words 'bell rings twice' actually appear at page 105.", [(2, "106")]),
            ("s1ca", "The article’s words ‘bell rings twice’ actually appear at the author’s page 105.", [(2, "106")]),
            ("s2w", "Page 804 has 'tide turns' instead.", [(2, "106")]),
            ("sfirst", "‘The harbor closes’ is at 804, not where cited.", [(1, "105")]),
            ("sgu", "The words «bell rings twice» actually appear at page 105.", [(2, "106")]),
            ("slow", "The words „bell rings twice“ actually appear at page 105.", [(2, "106")]),
            ("apos", "The author's pincite 105 is wrong; the passage isn't there.", [(1, "105")]),
            # a quotation mark the rule cannot pair up: something is quoted, but what is not known,
            # so the line ties nothing rather than falling back to the page number
            ("sopen", "The words “bell rings twice actually appear at page 105.", [(None, None)]),
            ("sopen1", "The words ‘bell rings twice actually appear at page 105.", [(None, None)]),
            ("sopens", "The words 'bell rings twice actually appear at page 105.", [(None, None)]),
            # (seventh review) a closing mark with no opening one, and an opening mark followed by
            # an ellipsis: the first is unread (ties nothing); the second is a quotation and names it
            ("sclose", "The words bell rings twice’ actually appear at page 105.", [(None, None)]),
            ("scloses", "The words bell rings twice' actually appear at page 105.", [(None, None)]),
            ("sclosed", "The words bell rings twice” actually appear at page 105.", [(None, None)]),
            ("sellip", "The words '…bell rings twice' actually appear at page 105.", [(2, "106")]),
            ("sellipc", "The words ‘…bell rings twice’ actually appear at page 105.", [(2, "106")]),
            ("sellip3", "The words '...bell rings twice' actually appear at page 105.", [(2, "106")]),
            ("sellipopen", "The words '…bell rings twice actually appear at page 105.", [(None, None)]),
            # a plural possessive cannot be told from a stray closing mark: declined, never guessed
            ("splural", "The authors’ pincite 105 is wrong.", [(None, None)])):
        got = tied(tag, line)
        check(got == want, "14: %r tied to %s (%s)" % (line, want, got))
    # (sixth review) the ledger lookup is indexed now; it still takes the find-string only from a
    # substantive instance of the source in the quotation's own note, never from note 2's 'Id.'
    i2 = [i for i in vitems(arbor("s-find", verdicts=JUDGED, lines=("The words ‘bell rings twice’ appear at page 105. [source: https://journal.example/arbor]",)))]
    i20 = [i for i in vitems(arbor("s-find20", verdicts=JUDGED, lines=(FERRY_LINE,)))]
    check([(i.get("footnote"), i.get("find")) for i in i2] == [(2, None)] and [i.get("footnote") for i in i20] == [20]
          and ARBOR_CITE.split(",")[0] in str(i20[0].get("find")),
          "6th: the find-string comes from a substantive instance in that note: none at the Id. note 2, Arbor's cite at note 20 (%s / %s)"
          % ([(i.get("footnote"), i.get("find")) for i in i2], [(i.get("footnote"), i.get("find")) for i in i20]))
    # an Id. instance of the same key listed first in that note is passed over
    real_ledger = base["ledger"]
    at20 = [x for x in real_ledger if x.get("n") == 20 and x.get("key")]
    if at20:
        k20 = real_ledger.index(at20[0])
        base["ledger"] = real_ledger[:k20] + [dict(at20[0], k="id", c="Id. at 3.")] + real_ledger[k20:]
    try:
        i20x = vitems(arbor("s-find20x", verdicts=JUDGED, lines=(FERRY_LINE,)))
    finally:
        base["ledger"] = real_ledger
    check(bool(at20) and [i.get("footnote") for i in i20x] == [20] and ARBOR_CITE.split(",")[0] in str(i20x[0].get("find")),
          "6th: an Id. instance of the same source listed first at note 20 does not give the find-string (%s)" % [(i.get("footnote"), i.get("find")) for i in i20x])

print("sixth review: the supra target's own text, the form export's footnote")
SUPRA_A = ("Text.[^1] More.[^2] Again.[^3]\n\n[^1]: Lena Birch, Tides, 9 Example L. Rev. 1 (1999).\n"
           "[^2]: Nova Vale, Ferry Rights, 30 Example L.J. 5 (2010); see Birch, supra note 1.\n[^3]: Arbor, supra note 2.\n")
SUPRA_B = ("New.[^1] Text.[^2] More.[^3] Again.[^4]\n\n[^1]: An inserted first note.\n[^2]: Lena Birch, Tides, 9 Example L. Rev. 1 (1999).\n"
           "[^3]: Nova Vale, Ferry Rights, 30 Example L.J. 5 (2010); see Birch, supra note 2.\n[^4]: Arbor, supra note 3.\n")
with tempfile.TemporaryDirectory() as td:
    def supra_run(tag, text, form_note, footnotes=None):
        md, ex = os.path.join(td, tag + ".md"), os.path.join(td, tag + ".json")
        open(md, "w", encoding="utf-8").write(text)
        run_script("extract_cites.py", md, ex)
        units = json.loads(run_script("prepare_units.py", ex, os.path.join(td, tag + "-units.json")))
        ledger = json.loads(run_script("citation_ledger.py", ex, "--compact"))
        data = json.load(open(ex, encoding="utf-8"))
        fc = dict(data["form_checks"] or {})
        fc["findings"] = list(fc.get("findings") or []) + [{"location": {"where": "footnote", "note": form_note}, "find": "Arbor v Vale",
                                                            "problem": "missing period after v", "fix": "Arbor v. Vale", "rule": "cite-typeface"}]
        base = {"skillsDir": os.path.dirname(os.path.dirname(HERE)), "extractPath": ex, "draftName": tag,
                "footnoteCount": data["footnote_count"], "unitCount": units["unit_count"], "unitNotes": units["unit_notes"],
                "caseCites": data["unique_case_cites"], "supraProblems": data["supra_problem_candidates"], "supraRefs": data["supra_refs"], "formChecks": fc,
                "ledger": ledger["instances"], "secondaryCites": ledger["secondary"],
                "unitIds": [] if footnotes else None, "deep": False, "history": False, "zotero": False, "support": False}
        if footnotes:
            base["footnotes"] = footnotes
        path = os.path.join(td, "args-%s.json" % tag)
        json.dump(base, open(path, "w", encoding="utf-8"))
        env = dict(os.environ, REPORT_PROMPT_OUT=os.path.join(td, "rp-%s.txt" % tag), HARNESS_CUSTOM=json.dumps({"resolutions": {}, "verdicts": {}}))
        p = subprocess.run([node, HARNESS, WORKFLOW, path, "custom"], capture_output=True, text=True, encoding="utf-8", env=env)
        if p.returncode != 0:
            print(p.stderr[-2000:])
            raise SystemExit("harness failed for %s" % tag)
        r = json.loads(p.stdout.strip().splitlines()[-1])
        raw = open(md, "rb").read()
        fp = os.path.join(td, tag + "-findings.json")
        json.dump({"items": r["allItems"], "coverage": r["coverage"], "date": tag, "snapshotSha256": __import__("hashlib").sha256(raw).hexdigest()}, open(fp, "w", encoding="utf-8"))
        return r, fp, md

    ra, fa, _ = supra_run("supra-a", SUPRA_A, 3)
    rb, fb, mdb = supra_run("supra-b", SUPRA_B, 4)
    sa = [i for i in ra["allItems"] if i["kind"] == "supra"]
    sb = [i for i in rb["allItems"] if i["kind"] == "supra"]
    check(len(sa) == 1 and len(sb) == 1 and sa[0].get("footnote") == 3 and sb[0].get("footnote") == 4
          and sa[0].get("supraNote") == 2 and sb[0].get("supraNote") == 3,
          "6th: (fixture) one broken supra, n.3 'supra note 2' before, n.4 'supra note 3' after the inserted note (%s / %s)" % (sa, sb))
    check(bool(sa and sa[0].get("targetHash")) and bool(sb) and sa[0].get("targetHash") == sb[0].get("targetHash"),
          "6th: the supra item carries the target note's text identity, unchanged by the renumbered 'supra note' inside it (%s / %s)"
          % ([i.get("targetHash") for i in sa], [i.get("targetHash") for i in sb]))
    check(bool(sa and sb) and findings_diff.key_of(sa[0]) == findings_diff.key_of(sb[0]), "6th: so both have one key")
    fa_ = [i for i in ra["allItems"] if i["kind"] == "form"]
    check([(i.get("location"), i.get("footnote")) for i in fa_] == [("n.3", 3)],
          "6th: a form item carries its note in footnote as well as location (%s)" % [(i.get("location"), i.get("footnote")) for i in fa_])
    j = json.loads(subprocess.run([sys.executable, os.path.join(HERE, "findings_diff.py"), fa, fb, "--json"], check=True, capture_output=True, text=True, encoding="utf-8").stdout)
    sup = lambda xs: [(i.get("kind"), i.get("footnote")) for i in xs if i.get("kind") == "supra"]
    check(sup(j["still_open"]) == [("supra", 4)] and not sup(j["resolved"]) and not sup(j["new"]),
          "6th: whole runs: the renumbered supra complaint is still open, not resolved and new (%s)" % j["counts"])
    check(any(a.get("kind") == "form" and a.get("footnote") == 3 and b.get("footnote") == 4 for a, b in j["renumbered"]),
          "6th: whole runs: the form complaint moved n.3 to n.4 is listed as moved")
    rp, fp_, _ = supra_run("supra-b-part", SUPRA_B, 4, footnotes=[1])
    j = json.loads(subprocess.run([sys.executable, os.path.join(HERE, "findings_diff.py"), fa, fp_, "--json", "--draft", mdb], check=True, capture_output=True, text=True, encoding="utf-8").stdout)
    check(j["drop_check"]["ran"] and not j["dropped_gone"] and sup(j["not_rechecked"]) == [("supra", 3)],
          "6th: a partial run of the inserted note 1 with --draft: the supra complaint is not rechecked, not dropped (%s, %s)" % (j["counts"], j["drop_check"]))
    form_nr = [i for i in j["not_rechecked"] if i.get("kind") == "form"]
    check(len(form_nr) == 1 and not [i for i in j["still_open"] if i.get("kind") == "form"],
          "6th: and the form complaint at unread note 3 is not rechecked, not paired with anything (%s)" % j["counts"])

print("%d failure(s)" % fails if fails else "all passed")
sys.exit(1 if fails else 0)

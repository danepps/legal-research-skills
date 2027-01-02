#!/usr/bin/env python3
"""Seventh review (2026-12-12): 'resolved' rests on positive evidence, end to end.

Each case runs two Markdown drafts through extract_cites.py, prepare_units.py,
citation_ledger.py, cite-check.workflow.js (scripts/workflow_harness.mjs, scenario custom) and
findings_diff.py, as SKILL.md does, and checks the comparison:

  * italicising `supra` or the name, or writing 'supra n. 2', leaves an unchanged broken supra
    complaint still open; it is never resolved;
  * a supra complaint is resolved only when this run read a reference with that name, judged its
    target right, and every supra reference in the draft was read; a deleted or unreadable
    reference is not rechecked (or dropped, with --draft, when the name and 'supra' are gone);
  * a broken supra target stays broken when the claimed surname appears only inside a title
    ('The Legacy of Park', 'Parking Law') or inside a longer surname ('Parker');
  * two quotation units at one note whose words hash alike are two occurrence rows.

Needs node; skips with exit 0 without it.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WORKFLOW = os.path.join(os.path.dirname(HERE), "cite-check.workflow.js")
HARNESS = os.path.join(HERE, "workflow_harness.mjs")
node = shutil.which("node")
fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


if not node:
    print("node not found: skipped")
    sys.exit(0)


def run_script(name, *argv):
    return subprocess.run([sys.executable, os.path.join(HERE, name), *argv], check=True, capture_output=True, text=True, encoding="utf-8").stdout


def flow(td, tag, text, footnotes=None, custom=None):
    md, ex = os.path.join(td, tag + ".md"), os.path.join(td, tag + ".json")
    with open(md, "w", encoding="utf-8") as f:
        f.write(text)
    run_script("extract_cites.py", md, ex)
    units = json.loads(run_script("prepare_units.py", ex, os.path.join(td, tag + "-units.json")))
    ledger = json.loads(run_script("citation_ledger.py", ex, "--compact"))
    data = json.load(open(ex, encoding="utf-8"))
    base = {"skillsDir": os.path.dirname(os.path.dirname(HERE)), "extractPath": ex, "draftName": tag,
            "footnoteCount": data["footnote_count"], "unitCount": units["unit_count"], "unitNotes": units["unit_notes"],
            "caseCites": data["unique_case_cites"], "supraProblems": data["supra_problem_candidates"],
            "formChecks": data["form_checks"], "ledger": ledger["instances"], "secondaryCites": ledger["secondary"],
            "unitIds": None, "deep": False, "history": False, "zotero": False, "support": False}
    if "supra_refs" in data:
        base["supraRefs"] = data["supra_refs"]
    if footnotes:
        sel = json.loads(run_script("prepare_units.py", ex, "--footnotes", *[str(n) for n in footnotes]))
        base.update(footnotes=sel["footnotes"], unitIds=sel["unit_ids"])
    path = os.path.join(td, "args-%s.json" % tag)
    json.dump(base, open(path, "w", encoding="utf-8"))
    env = dict(os.environ, REPORT_PROMPT_OUT=os.path.join(td, "rp-%s.txt" % tag),
               HARNESS_CUSTOM=json.dumps(custom or {"resolutions": {}, "verdicts": {}}))
    p = subprocess.run([node, HARNESS, WORKFLOW, path, "custom"], capture_output=True, text=True, encoding="utf-8", env=env)
    if p.returncode != 0:
        print(p.stderr[-2000:])
        raise SystemExit("harness failed for %s" % tag)
    r = json.loads(p.stdout.strip().splitlines()[-1])
    out = os.path.join(td, tag + "-findings.json")
    sha = hashlib.sha256(open(md, "rb").read()).hexdigest()
    json.dump({"items": r["allItems"], "coverage": r["coverage"], "date": tag, "snapshotSha256": sha}, open(out, "w", encoding="utf-8"))
    return r, out, md, data


def diff(prev, cur, draft=None):
    argv = [sys.executable, os.path.join(HERE, "findings_diff.py"), prev, cur, "--json"] + (["--draft", draft] if draft else [])
    return json.loads(subprocess.run(argv, check=True, capture_output=True, text=True, encoding="utf-8").stdout)


sup = lambda xs: [(i.get("footnote"), i.get("claims")) for i in xs if i.get("kind") == "supra"]
NOTES = ("[^1]: Lena Birch, Tides, 9 Example L. Rev. 1 (1999).\n"
         "[^2]: Nova Vale, Ferry Rights, 30 Example L.J. 5 (2010).\n")
BODY = "Text.[^1] More.[^2] Again.[^3]\n\n"
PREV = BODY + NOTES + "[^3]: Arbor, supra note 2.\n"

with tempfile.TemporaryDirectory() as td:
    print("supra: ordinary Markdown formatting leaves an unchanged complaint open (seventh review)")
    ra, fa, _, da = flow(td, "prev", PREV)
    check(sup(ra["allItems"]) == [(3, "Arbor")], "(fixture) one broken supra complaint at n.3 (%s)" % sup(ra["allItems"]))
    for tag, ref in (("ital-supra", "Arbor, *supra* note 2."), ("under-supra", "Arbor, _supra_ note 2."),
                     ("ital-name", "*Arbor*, supra note 2."), ("bold-name", "**Arbor**, supra note 2."),
                     ("link-name", "[Arbor](https://court.example/A_(B)), supra note 2."),
                     ("n-dot", "Arbor, supra n. 2."), ("entity", "Arbor, supra note&nbsp;2.")):
        rb, fb, mdb, _ = flow(td, tag, BODY + NOTES + "[^3]: %s\n" % ref)
        j = diff(fa, fb, mdb)
        check(sup(rb["allItems"]) == [(3, "Arbor")] and sup(j["still_open"]) == [(3, "Arbor")] and not sup(j["resolved"]),
              "%r: the complaint is read again and still open, not resolved (%s)" % (ref, j["counts"]))

    print("supra: resolved only on positive evidence")
    rb, fb, mdb, db = flow(td, "fixed", BODY + NOTES.replace("Nova Vale", "Nova Arbor") + "[^3]: Arbor, supra note 2.\n")
    j = diff(fa, fb, mdb)
    check(sup(j["resolved"]) == [(3, "Arbor")], "the target now names Arbor: resolved (%s; coverage %s)" % (j["counts"], rb["coverage"].get("supra")))
    rb, fb, mdb, _ = flow(td, "deleted", BODY + NOTES + "[^3]: Another point.\n")
    j = diff(fa, fb)
    check(not sup(j["resolved"]) and sup(j["not_rechecked"]) == [(3, "Arbor")],
          "the reference deleted, no --draft: not rechecked, never resolved (%s)" % j["counts"])
    j = diff(fa, fb, mdb)
    check(not sup(j["resolved"]) and sup(j["dropped_gone"]) == [(3, "Arbor")],
          "the reference deleted, with --draft: dropped, its name and 'supra' are gone (%s)" % j["counts"])
    rb, fb, mdb, _ = flow(td, "unread", BODY + NOTES + "[^3]: Arbor, supra note 2a.\n")
    j = diff(fa, fb, mdb)
    check(not sup(j["resolved"]) and not sup(j["dropped_gone"]),
          "'Arbor, supra note 2a' cannot be read: not resolved, not dropped (%s; coverage %s)" % (j["counts"], rb["coverage"].get("supra")))
    rb, fb, mdb, _ = flow(td, "fixed-unread-elsewhere", BODY.replace("[^3]", "[^3] Four.[^4]") + NOTES.replace("Nova Vale", "Nova Arbor")
                          + "[^3]: Arbor, supra note 2.\n[^4]: Arbor, supra, note 2b.\n")
    j = diff(fa, fb, mdb)
    check(not sup(j["resolved"]), "a fixed reference while another supra reference cannot be read: not resolved (%s)" % j["counts"])
    rb, fb, mdb, _ = flow(td, "fixed-partial", BODY + NOTES.replace("Nova Vale", "Nova Arbor") + "[^3]: Arbor, supra note 2.\n", footnotes=[3])
    j = diff(fa, fb, mdb)
    check(not sup(j["resolved"]) and sup(j["not_rechecked"]) == [(3, "Arbor")],
          "the target fixed, partial run of note 3: not rechecked (the whole draft was not read) (%s)" % j["counts"])
    rb, fb, mdb, _ = flow(td, "fixed-plus-broken", BODY.replace("[^3]", "[^3] Four.[^4]") + NOTES.replace("Nova Vale", "Nova Arbor")
                          + "[^3]: Arbor, supra note 2.\n[^4]: Arbor, supra note 1.\n")
    j = diff(fa, fb, mdb)
    check(not sup(j["resolved"]), "one Arbor reference fixed, another broken: not resolved (%s)" % j["counts"])

    print("supra: the claimed name must stand as the target's author or first word, not anywhere in it (seventh review)")
    SP = "Text.[^1] More.[^2]\n\n[^1]: %s, 3 Example L. Rev. 7 (2001).\n[^2]: Park, supra note 1.\n"
    rp, fp, _, _ = flow(td, "park-prev", SP % "Mara Vale, Tide Law")
    check(sup(rp["allItems"]) == [(2, "Park")], "(fixture) 'Park, supra note 1' against Mara Vale's Tide Law is broken (%s)" % sup(rp["allItems"]))
    for target in ("Mara Vale, The Legacy of Park", "Mara Vale, Parking Law", "Mara Parker, Tide Law", "Mara Vale, Tide Law (Park ed.)"):
        rb, fb, mdb, _ = flow(td, "park-%d" % abs(hash(target)), SP % target)
        j = diff(fp, fb, mdb)
        check(sup(rb["allItems"]) == [(2, "Park")] and not sup(j["resolved"]),
              "target %r: still broken, never resolved (%s)" % (target, j["counts"]))
    for target in ("Lena Park, Tide Law", "Mara Vale & Lena Park, Tide Law", "See generally Lena Park, Tide Law", "Park Law"):
        rb, fb, mdb, _ = flow(td, "parkok-%d" % abs(hash(target)), SP % target)
        j = diff(fp, fb, mdb)
        check(not sup(rb["allItems"]) and sup(j["resolved"]) == [(2, "Park")],
              "control: target %r names Park: no complaint, resolved (%s)" % (target, j["counts"]))

    print("occurrence rows: one per quotation unit, even when two units' words hash alike (seventh review)")
    Q1 = "the agency shall regulate the harbor with care at all hours of the day and night, harbor."
    Q2 = "The agency shall regulate the harbor with care at all hours of the day and night, harbor!"
    TWO = ('Vale wrote that "%s" and later that "%s"[^1]\n\n[^1]: Vera Vale, River Law, 30 Example L. Rev. 100, 105 (2010).\n' % (Q1, Q2))
    md = os.path.join(td, "two.md")
    open(md, "w", encoding="utf-8").write(TWO)
    ex = os.path.join(td, "two.json")
    run_script("extract_cites.py", md, ex)
    units = json.loads(run_script("prepare_units.py", ex, os.path.join(td, "two-units.json")))
    ids = [i for i, n in units["unit_notes"]]
    cust = {"resolutions": {str(i): {"footnote": 1, "quote": q, "source": "Vera Vale, River Law, 30 Example L. Rev. 100", "pincite": "105"}
                            for i, q in zip(ids, (Q1, Q2))}, "verdicts": {}}
    r2, _, _, _ = flow(td, "two", TWO, custom=cust)
    occ = (r2["coverage"].get("metadata") or {}).get("occurrences")
    check(len(ids) == 2 and isinstance(occ, list) and len(occ) == 2 and len({o["quoteHash"] for o in occ}) == 1,
          "two units at note 1 with one hash: two occurrence rows (%d units, %s)" % (len(ids), occ))

    print("supra: a reference that names no note is no evidence (seventh review)")
    rb, fb, mdb, _ = flow(td, "no-note", BODY + NOTES.replace("Nova Vale", "Nova Arbor") + "[^3]: Arbor, supra.\n")
    j = diff(fa, fb, mdb)
    check(not sup(j["resolved"]) and rb["coverage"]["supra"].get("checked") == [],
          "'Arbor, supra.' with no note: nothing judged right, the complaint not resolved (%s; %s)" % (j["counts"], rb["coverage"].get("supra")))

    print("quotation findings export the source's words and the source's ledger key (seventh review)")
    MQ = "the river bends slowly toward the old mill before it reaches the sea"
    QD = 'Vale wrote that "%s."[^1]\n\n[^1]: Vera Vale, River Law, 30 Example L. Rev. 100, 104 (2010).\n' % MQ
    qmd = os.path.join(td, "q.md")
    open(qmd, "w", encoding="utf-8").write(QD)
    qex = os.path.join(td, "q.json")
    run_script("extract_cites.py", qmd, qex)
    qunits = json.loads(run_script("prepare_units.py", qex, os.path.join(td, "q-units.json")))
    qid = str(qunits["unit_notes"][0][0])
    for verdict, extra, want_text in (("mismatch", {"severity": "high"}, True),
                                      ("pincite_off", {"severity": "medium", "pinciteFinding": "at 106", "pinJudgment": "elsewhere", "pinFoundAt": "106"}, False)):
        cq = {"resolutions": {qid: {"footnote": 1, "quote": MQ + ".", "source": "Vera Vale, River Law, 30 Example L. Rev. 100", "pincite": "104"}},
              "verdicts": {qid: dict({"verdict": verdict, "sourceText": "the river turns slowly toward the old mill"}, **extra)}}
        rq, _, _, _ = flow(td, "q-" + verdict, QD, custom=cq)
        qi = [i for i in rq["allItems"] if i["kind"] == "quote"]
        check(len(qi) == 1 and ("sourceText" in qi[0]) == want_text and (qi[0].get("ledgerKey") or qi[0].get("sourceKey")),
              "%s: sourceText %s, and the ledger key carried (%s)" % (verdict, "exported" if want_text else "not exported (a pin complaint)", qi))

    print("complete quote identities survive export and comparison")
    prefix = "The river bends slowly toward the mill. " * 5
    work = "Vera Vale, " + "An annotated history of navigable waters and municipal authority " * 2
    def long_run(tag, words, source, complaint=False):
        custom = {"resolutions": {qid: dict(cq["resolutions"][qid], quote=words)},
                  "sourceIdentified": {"": source},
                  "verdicts": {qid: {"verdict": "mismatch", "severity": "high"}} if complaint else {}}
        r, path, _, _ = flow(td, tag, QD.replace(MQ + ".", words), custom=custom)
        check(r["coverage"]["quote"]["checked"] == [{"quote": words, "source": source}],
              tag + " keeps the entire checked quotation and source")
        return path

    prior = long_run("adverse", prefix + "No.", work + "I", True)
    for tag, ending, volume, complaint, outcome in (
            ("same", "No.", "I", False, "resolved"),
            ("other-quote", "Yes.", "I", False, "not_rechecked"),
            ("other-work", "No.", "II", False, "not_rechecked"),
            ("other-finding", "Yes.", "I", True, "not_rechecked")):
        current = long_run(tag, prefix + ending, work + volume, complaint)
        result = diff(prior, current)
        check(len(result[outcome]) == 1 and len(result["new"]) == int(complaint),
              "%s: %s (%s)" % (tag, outcome, result["counts"]))

print("%d failure(s)" % fails if fails else "all passed")
sys.exit(1 if fails else 0)

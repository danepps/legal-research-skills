#!/usr/bin/env python3
"""Tests for findings_diff.py: keys ignore footnote numbers, new/still/resolved sets, rendering."""
import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fd", os.path.join(HERE, "findings_diff.py"))
fd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fd)
fails = 0


def check(name, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails += 1


q1 = {"kind": "quote", "footnote": 12, "quote": "the limitations period does not begin to run", "source": "Smith v. Jones, 123 F.3d 456", "verdict": "mismatch", "label": "n.12 mismatch"}
q1_renum = dict(q1, footnote=14, label="n.14 mismatch")
q1_typo = dict(q1, quote="The limitations period does not begin to run.")   # case/punctuation only
q2 = {"kind": "quote", "footnote": 30, "quote": "another passage", "source": "Doe v. Roe", "verdict": "pincite_off"}
f1 = {"kind": "form", "footnote": 5, "find": "See Knowlton v. Moore", "problem": "case name italic in citation clause"}
e1 = {"kind": "existence", "footnote": 7, "cite": "03 U.S. 95"}
h1 = {"kind": "history", "footnote": 9, "cite": "397 F. Supp. 3d 126"}

check("key ignores footnote number", fd.key_of(q1) == fd.key_of(q1_renum))
check("key ignores case and punctuation", fd.key_of(q1) == fd.key_of(q1_typo))
check("different verdict -> different key", fd.key_of(q1) != fd.key_of(dict(q1, verdict="verbatim")))
check("form key from find + problem", fd.key_of(f1) == fd.key_of(dict(f1, footnote=99)) and fd.key_of(f1) != fd.key_of(dict(f1, problem="other")))
check("existence and history keys differ by kind", fd.key_of(e1) != fd.key_of(dict(e1, kind="history")))
check("explicit key wins", fd.key_of({"kind": "quote", "key": "abc"}) == "abc")
s1 = {"kind": "support", "footnote": 12, "verdict": "not_supported", "source": "Doe, 110 Harv. L. Rev. 815", "claim": "Courts have uniformly held X."}
check("support key ignores footnote number", fd.key_of(s1) == fd.key_of(dict(s1, footnote=40)))
check("support key changes with the verdict", fd.key_of(s1) != fd.key_of(dict(s1, verdict="contradicted")))
check("support-confirm (overstated) is a different kind from support", fd.key_of(s1) != fd.key_of(dict(s1, kind="support-confirm", verdict="overstated")))

tmp = tempfile.mkdtemp()
prev = os.path.join(tmp, "prev.json")
cur = os.path.join(tmp, "cur.json")
json.dump({"snapshotSha256": "a" * 64, "date": "2026-10-01", "items": [q1, q2, f1, e1]}, open(prev, "w"))
# 1.6.37: an absent finding resolves only with the current run's coverage; a whole-draft run
# that completed every pass exports all:true for each kind.
WHOLE = {k: {"all": True} for k in ("quote", "form", "existence", "case-metadata", "secondary", "supra", "metadata")}
json.dump({"snapshotSha256": "b" * 64, "date": "2026-10-19", "items": [q1_renum, f1, h1], "coverage": dict(WHOLE, partial=False, footnotes=None)}, open(cur, "w"))
pm, p = fd.load(prev)
cm, c = fd.load(cur)
d = fd.diff(p, c, pm, cm)
check("new = history item only", [i["kind"] for i in d["new"]] == ["history"])
check("still open = renumbered quote + form", sorted(i["kind"] for i in d["still_open"]) == ["form", "quote"])
check("resolved = q2 and existence", sorted(i["kind"] for i in d["resolved"]) == ["existence", "quote"])
check("renumbered detected", len(d["renumbered"]) == 1 and d["renumbered"][0][1]["footnote"] == 14)
md = fd.render(pm, cm, d)
check("render has the three sections", all(h in md for h in ("### New since last report", "### Still open", "### Resolved")))
check("render counts line", "1 new, 2 still open, 2 resolved" in md)
check("render uses the current footnote for a moved finding", "- n.14 [quote: mismatch]" in md)
check("empty section says none", "- none" in fd.render(pm, cm, {"new": [], "still_open": [], "resolved": [], "renumbered": []}))
print("support findings on re-runs (2026-10-25)")
sp = {"kind": "support", "footnote": 3, "verdict": "not_supported", "source": "Doe", "claim": "X", "label": "l"}
sc_ = {"kind": "support-confirm", "footnote": 4, "verdict": "overstated", "source": "Roe", "claim": "Y", "label": "m"}
P = {fd.key_of(i): dict(i, key=fd.key_of(i)) for i in (sp, sc_, q1)}
C = {fd.key_of(q1): dict(q1, key=fd.key_of(q1))}
d_off = fd.diff(P, C, {"support": {"ran": True, "scope": "pincited"}}, {"support": {"ran": False}})
check("support pass off this run -> support items not rechecked, not resolved", len(d_off["resolved"]) == 0 and len(d_off["not_rechecked"]) == 2)
d_on = fd.diff(P, C, {"support": {"ran": True, "scope": "pincited"}}, {"support": {"ran": True, "scope": "pincited"}})
check("support pass ran at the same scope -> absent support items resolved", len(d_on["resolved"]) == 2 and not d_on["not_rechecked"])
d_scope = fd.diff(P, C, {"support": {"ran": True, "scope": "all"}}, {"support": {"ran": True, "scope": "pincited"}})
check("scope narrowed -> not rechecked", len(d_scope["not_rechecked"]) == 2)
d_first = fd.diff(P, C, {}, {"support": {"ran": True, "scope": "pincited"}})
check("previous file without support meta -> resolved when this run ran the pass", len(d_first["resolved"]) == 2)
md2 = fd.render({"date": "a"}, {"date": "b"}, d_off)
check("render lists the not-rechecked section", "### Not rechecked" in md2 and "NOT rechecked" in md2)
check("quote item absent with pass off is still resolved", all(i["kind"] != "quote" for i in d_off["not_rechecked"]))

print("case name / year against the lookup (2026-11-23)")
cmn = {"kind": "case-metadata", "field": "name", "verdict": "name-mismatch", "footnote": 4, "cite": "356 U.S. 396", "draft": "Sherman v. United States", "resolved": "Thomas v. Arizona", "label": "l"}
cmy = {"kind": "case-metadata", "field": "year", "verdict": "year-mismatch", "footnote": 3, "cite": "287 U.S. 435", "draft": "1934", "resolved": "Sorrells v. United States", "label": "m"}
check("case-metadata key ignores footnote number and label", fd.key_of(cmn) == fd.key_of(dict(cmn, footnote=9, label="other")))
check("name and year items on one cite have different keys", fd.key_of(cmn) != fd.key_of(dict(cmn, field="year", draft="1958")))
check("a corrected reporter cite changes the key (the item resolves)", fd.key_of(cmn) != fd.key_of(dict(cmn, cite="356 U.S. 369")))
check("a corrected year changes the key (the item resolves)", fd.key_of(cmy) != fd.key_of(dict(cmy, draft="1932")))
check("a new lookup caption alone does not reset the item", fd.key_of(cmn) == fd.key_of(dict(cmn, resolved="Thomas v. State of Arizona")))
P2 = {fd.key_of(i): dict(i, key=fd.key_of(i)) for i in (cmn, cmy)}
C2 = {fd.key_of(cmy): dict(cmy, key=fd.key_of(cmy), footnote=5)}
d_cm = fd.diff(P2, C2, {}, {"coverage": {"case-metadata": {"all": True}}})
check("fixing the name resolves the name item and keeps the year item open", [i["field"] for i in d_cm["resolved"]] == ["name"] and [i["field"] for i in d_cm["still_open"]] == ["year"])
check("render labels the kind and verdict", "[case-metadata: year-mismatch]" in fd.render({}, {}, d_cm))


print("history and treatment coverage on reruns (1.6.24)")
t1 = dict(h1, kind="treatment", label="Gamma limits Alpha")
P3 = {fd.key_of(i): i for i in (h1, t1)}
for coverage in ({}, {"history": {"ran": False, "cases": []}},
                 {"history": {"ran": True, "cases": [{"cite": "other", "historyChecked": True, "treatmentChecked": True}]}}):
    d = fd.diff(P3, {}, {}, coverage)
    check("absent/off/different-citation coverage leaves both unassessed", len(d["not_rechecked"]) == 2 and not d["resolved"])
for history_checked, treatment_checked in ((True, False), (False, True), (True, True), (False, False)):
    coverage = {"history": {"ran": True, "cases": [{"cite": "397 F. Supp. 3d 126", "historyChecked": history_checked,
                                                   "treatmentChecked": treatment_checked, "limitations": ["synthetic limit"]}]}}
    d = fd.diff(P3, {}, {}, coverage)
    check("history and treatment are assessed separately: %s/%s" % (history_checked, treatment_checked),
          {i["kind"] for i in d["resolved"]} == ({"history"} if history_checked else set()) | ({"treatment"} if treatment_checked else set()))
    if d["not_rechecked"]:
        rendered = fd.render({}, coverage, d)
        check("render describes unchecked coverage without calling it proposition support",
              "NOT rechecked" in rendered and "proposition-support finding(s)" not in rendered and "support pass off" not in rendered)
    retained = fd.diff(P3, P3, {}, coverage)
    check("present flags stay open regardless of coverage", len(retained["still_open"]) == 2 and not retained["not_rechecked"])
coverage = {"history": {"cases": [{"cite": "397 F Supp 3d 126", "historyChecked": True, "treatmentChecked": True}]}}
check("coverage identity normalizes citation punctuation", len(fd.diff(P3, {}, {}, coverage)["resolved"]) == 2)
coverage = {"history": {"cases": [{"cite": h1["cite"], "historyChecked": "true", "treatmentChecked": "true"}]}}
check("coverage requires boolean true", len(fd.diff(P3, {}, {}, coverage)["not_rechecked"]) == 2)

print("coverage: resolved only what the current run checked (1.6.37)")
sec1 = {"kind": "secondary", "source": "doe a title 10 harv l rev 100", "label": "not found"}
sup1 = {"kind": "supra", "footnote": 8, "claims": "Smith", "supraNote": 3, "label": "s"}
meta1 = {"kind": "metadata", "label": "[k] volume should be 11 [source: x]"}
odd1 = {"kind": "some-new-kind", "label": "x"}
OLD = [q1, q2, f1, e1, cmn, cmy, sec1, sup1, meta1, odd1]
POLD = {fd.key_of(i): dict(i, key=fd.key_of(i)) for i in OLD}
d_old = fd.diff(POLD, {}, {}, {"support": {"ran": False}, "history": {"cases": []}})
check("a current file without coverage (written before 1.6.37) resolves nothing",
      not d_old["resolved"] and len(d_old["not_rechecked"]) == len(OLD))
d_whole = fd.diff(POLD, {}, {}, {"coverage": WHOLE})
check("a complete whole-draft run (all:true) resolves every named kind, as before 1.6.37",
      sorted(i["kind"] for i in d_whole["not_rechecked"]) == ["some-new-kind"] and len(d_whole["resolved"]) == len(OLD) - 1)
PART = {"partial": True, "footnotes": [12],
        "quote": {"all": False, "checked": [{"quote": fd.norm(q1["quote"])[:160], "source": fd.norm(q1["source"])[:80]}]},
        "existence": {"all": False, "checked": ["03 U.S. 95"]},
        "case-metadata": {"all": False, "checked": [{"cite": "356 U.S. 396", "name": "Sherman v. United States"}, {"cite": "287 U.S. 435"}]},
        "secondary": {"all": False, "checked": []},
        "supra": {"all": False}, "form": {"all": False}, "metadata": {"all": False}}
d_part = fd.diff(POLD, {}, {}, {"coverage": PART})
res = {(i["kind"], i.get("footnote")) for i in d_part["resolved"]}
check("partial: a quotation checked again (now verbatim) resolves; one not checked does not",
      ("quote", 12) in res and ("quote", 30) not in res)
check("partial: an existence item resolves only for a cite in checked", ("existence", 7) in res)
check("partial: the case-name item resolves (same cite and draft name compared); the year item, whose year was not compared, does not",
      ("case-metadata", 4) in res and ("case-metadata", 3) not in res)
check("partial: secondary, supra, form, metadata and an unknown kind are not rechecked",
      {i["kind"] for i in d_part["not_rechecked"]} == {"quote", "case-metadata", "secondary", "supra", "form", "metadata", "some-new-kind"})
d_ren = fd.diff({fd.key_of(q1): dict(q1, key=fd.key_of(q1))}, {}, {}, {"coverage": PART})
check("a renumbered note does not matter: the key and the coverage ignore the footnote number",
      len(d_ren["resolved"]) == 1 and fd.covered(PART, dict(q1, footnote=99, verdict="verbatim")))
check("coverage matches on the quote and the source together",
      not fd.covered(PART, dict(q1, source="Another v. Case, 1 U.S. 1")))
check("a year item resolves when its cite and draft year were compared",
      fd.covered({"case-metadata": {"checked": [{"cite": "287 U.S. 435", "year": "1934"}]}}, cmy))
md_p = fd.render({}, {"coverage": PART}, d_part)
check("render says the run was partial and names its footnotes", "partial pass (footnotes 12)" in md_p and "### Not rechecked" in md_p)
md_o = fd.render({}, {}, d_old)
check("render says an old current file records no coverage", "written before 1.6.37" in md_o)
check("support and history keep their own rules beside coverage",
      fd.diff({fd.key_of(sp): sp}, {}, {}, {"coverage": WHOLE, "support": {"ran": True, "read": []}})["not_rechecked"] == [sp])

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

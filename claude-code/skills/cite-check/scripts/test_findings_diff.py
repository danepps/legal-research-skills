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
fd.STRICT = True  # every diff below must account for every earlier item (conservation check)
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
json.dump({"snapshotSha256": "a" * 64, "date": "2026-10-01", "items": [q1, q2, f1, e1]}, open(prev, "w", encoding="utf-8"))
# 1.6.38: an absent finding resolves only with the current run's coverage; a whole-draft run
# that completed every pass exports all:true for each kind.
WHOLE = {k: {"all": True} for k in ("quote", "form", "existence", "case-metadata", "secondary", "supra", "metadata")}
# (seventh review: `all` alone resolves nothing; the existence pass lists the cite it checked)
json.dump({"snapshotSha256": "b" * 64, "date": "2026-10-19", "items": [q1_renum, f1, h1],
           "coverage": dict(WHOLE, existence={"all": True, "checked": ["03 U.S. 95"]}, partial=False, footnotes=None)}, open(cur, "w", encoding="utf-8"))
pm, p = fd.load(prev)
cm, c = fd.load(cur)
d = fd.diff(p, c, pm, cm)
check("new = history item only", [i["kind"] for i in d["new"]] == ["history"])
check("still open = renumbered quote + form", sorted(i["kind"] for i in d["still_open"]) == ["form", "quote"])
# (fourth review: q2 is a pincite_off finding with no pin or hash, a pin complaint that whole-draft
# quotation coverage no longer resolves)
check("resolved = existence; q2 (a pin complaint without pin) not rechecked",
      sorted(i["kind"] for i in d["resolved"]) == ["existence"] and [i.get("verdict") for i in d["not_rechecked"]] == ["pincite_off"])
check("renumbered detected", len(d["renumbered"]) == 1 and d["renumbered"][0][1]["footnote"] == 14)
md = fd.render(pm, cm, d)
check("render has the three sections", all(h in md for h in ("### New since last report", "### Still open", "### Resolved")))
check("render counts line", "1 new, 2 still open, 1 resolved" in md)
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
# (seventh review) the legacy fallback 'pass ran, same scope' rested on absence alone: without the
# list of units read, nothing shows these units were read again
check("support pass ran at the same scope, no list of units read -> not rechecked (seventh review)", not d_on["resolved"] and len(d_on["not_rechecked"]) == 2)
READ_SP = [{"source": "Doe", "claim": "X"}, {"source": "Roe", "claim": "Y"}]
d_on = fd.diff(P, C, {"support": {"ran": True, "scope": "pincited"}}, {"support": {"ran": True, "scope": "pincited", "read": READ_SP}})
check("support pass ran and read both units again -> absent support items resolved", len(d_on["resolved"]) == 2 and not d_on["not_rechecked"])
d_scope = fd.diff(P, C, {"support": {"ran": True, "scope": "all"}}, {"support": {"ran": True, "scope": "pincited"}})
check("scope narrowed -> not rechecked", len(d_scope["not_rechecked"]) == 2)
d_first = fd.diff(P, C, {}, {"support": {"ran": True, "scope": "pincited", "read": READ_SP}})
check("previous file without support meta -> resolved when this run read the units", len(d_first["resolved"]) == 2)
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
# (seventh review) the run compared the cite's name again, with the corrected draft name
d_cm = fd.diff(P2, C2, {}, {"coverage": {"case-metadata": {"all": True, "checked": [{"cite": "356 U.S. 396", "name": "Thomas v. Arizona"}]}}})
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

print("coverage: resolved only what the current run checked (1.6.38)")
sec1 = {"kind": "secondary", "source": "doe a title 10 harv l rev 100", "label": "not found"}
sup1 = {"kind": "supra", "footnote": 8, "claims": "Smith", "supraNote": 3, "label": "s"}
meta1 = {"kind": "metadata", "label": "[k] volume should be 11 [source: x]"}
odd1 = {"kind": "some-new-kind", "label": "x"}
OLD = [q1, q2, f1, e1, cmn, cmy, sec1, sup1, meta1, odd1]
POLD = {fd.key_of(i): dict(i, key=fd.key_of(i)) for i in OLD}
d_old = fd.diff(POLD, {}, {}, {"support": {"ran": False}, "history": {"cases": []}})
check("a current file without coverage (written before 1.6.38) resolves nothing",
      not d_old["resolved"] and len(d_old["not_rechecked"]) == len(OLD))
d_whole = fd.diff(POLD, {}, {}, {"coverage": WHOLE})
# (seventh review) `all` alone is no evidence that a complaint was looked at again: nothing resolves
check("a whole-draft run's all:true alone resolves nothing (seventh review)",
      not d_whole["resolved"] and len(d_whole["not_rechecked"]) == len(OLD))
WHOLE_EV = dict(WHOLE, partial=False, footnotes=None,
                quote={"all": True, "checked": [{"quote": fd.norm(q1["quote"])[:160], "source": fd.norm(q1["source"])[:80]}]},
                existence={"all": True, "checked": ["03 U.S. 95"]},
                **{"case-metadata": {"all": True, "checked": [{"cite": "356 U.S. 396", "name": "Sherman v. United States"}, {"cite": "287 U.S. 435", "year": "1934"}]}},
                secondary={"all": True, "checked": ["doe a title 10 harv l rev 100"]},
                supra={"all": True, "checked": [{"footnote": 8, "name": "Smith"}]},
                metadata={"all": True, "checked": ["k"]})
d_whole = fd.diff(POLD, {}, {}, {"coverage": WHOLE_EV})
# (fourth review: q2, a pincite_off finding, is a pin complaint, and with no source key, pin or
# hash it is never resolved by whole-draft quotation coverage; seventh review: a form finding needs
# the draft to show its text is still there)
check("a whole-draft run with each thing checked again resolves each, but a pin complaint and a form finding without the draft",
      sorted((i["kind"], i.get("verdict")) for i in d_whole["not_rechecked"]) == [("form", None), ("quote", "pincite_off"), ("some-new-kind", None)]
      and len(d_whole["resolved"]) == len(OLD) - 3)
# (the notes of the items it resolves are among the notes it read: on a partial pass a finding
# outside them is not rechecked, whatever the kind's list says; Codex review of the merge)
PART = {"partial": True, "footnotes": [3, 4, 7, 12],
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
check("render says the run was partial and names its footnotes", "partial pass (footnotes 3, 4, 7, 12)" in md_p and "### Not rechecked" in md_p)
md_o = fd.render({}, {}, d_old)
check("render says an old current file records no coverage", "written before 1.6.38" in md_o)
check("support and history keep their own rules beside coverage",
      fd.diff({fd.key_of(sp): sp}, {}, {}, {"coverage": WHOLE, "support": {"ran": True, "read": []}})["not_rechecked"] == [sp])

print("metadata identity by the cited source (1.6.43)")
SK = "avery cole a synthetic title"
M1 = {"kind": "metadata", "label": "[%s] Draft gives (1990); the first page consulted says 1991. [source: https://example.org/a]" % SK}
M2 = {"kind": "metadata", "label": "[%s] The draft's year (1990) differs from the year the journal's own page shows, 1991. [source: https://example.org/b]" % SK}
M3 = {"kind": "metadata", "label": "[robin hart another title] Draft gives (1990); the first page consulted says 1991. [source: https://example.org/a]"}
check("1: rewording after the same bracketed source key does not change the key", fd.key_of(M1) == fd.key_of(M2))
check("1: another source key gives another key", fd.key_of(M1) != fd.key_of(M3))
A = {"kind": "metadata", "sourceKey": SK, "label": "Volume given as 12; the record shows 13."}
B = {"kind": "metadata", "sourceKey": SK, "label": "The record lists volume 13, not 12."}
check("2: two items with the same sourceKey and unbracketed labels have the same key", fd.key_of(A) == fd.key_of(B))
check("2: an existence-pass sourceKey and the bracketed prefix give the same key", fd.key_of(dict(A, **{"pass": "existence"})) == fd.key_of(M1))
check("2: sourceKey wins over a bracketed prefix that names something else",
      fd.key_of(dict(A, label="[robin hart another title] Volume 13.", **{"pass": "verify"})) == fd.key_of(dict(A, **{"pass": "verify"}))
      and fd.key_of(dict(A, label="[robin hart another title] Volume 13.", **{"pass": "existence"})) == fd.key_of(M1))
check("2: the bracketed prefix wins over the find-string", fd.key_of(dict(M1, find="Robin Hart, Another Title")) == fd.key_of(M1))
FA = {"kind": "metadata", "find": "Cole & Hart, Synthetic Title, 12 Example L. Rev. 100", "label": A["label"]}
FB = {"kind": "metadata", "find": "Cole & Hart, Synthetic Title, 12 Example L. Rev. 100", "label": B["label"]}
check("2: without sourceKey, the same find gives the same key", fd.key_of(FA) == fd.key_of(FB))
NA, NB = {"kind": "metadata", "label": A["label"]}, {"kind": "metadata", "label": B["label"]}
check("2: with neither, different labels give different keys (the label rule)", fd.key_of(NA) != fd.key_of(NB)
      and fd.key_of(NA) == fd.key_of(dict(NA, label=NA["label"].upper())))
T1 = {"kind": "metadata", "label": "[source: https://example.org/a] Draft gives (1990); the record says 1991."}
T2 = {"kind": "metadata", "label": "[source: https://example.org/a] The year should be 1991."}
check("3: a label that opens with a [source: ...] tag is not a source key: keyed by the label",
      fd.label_prefix(T1) == "" and fd.key_of(T1) != fd.key_of(T2))
check("9: an explicit key still wins", fd.key_of(dict(M1, key="abc")) == "abc")
check("the key is the same for metadata-confirm on the same source", fd.key_of(dict(M2, kind="metadata-confirm")) == fd.key_of(M1))


def run_files(prev_items, cur_items, coverage=None):
    pp, cp = os.path.join(tmp, "prev_m.json"), os.path.join(tmp, "cur_m.json")
    json.dump({"date": "2026-12-10", "items": prev_items}, open(pp, "w", encoding="utf-8"))
    cur_obj = {"date": "2026-12-11", "items": cur_items}
    if coverage is not None:
        cur_obj["coverage"] = coverage
    json.dump(cur_obj, open(cp, "w", encoding="utf-8"))
    pm_, p_ = fd.load(pp)
    conf = {}
    cm_, c_ = fd.load(cp, conf)
    return pm_, cm_, fd.diff(p_, c_, pm_, cm_, conf)


PART_M = {"partial": True, "footnotes": [8, 10], "secondary": {"all": False, "checked": []}, "metadata": {"all": False}}
# (second review of the merge: a reworded item is the earlier finding only when both name the same
# field; with no field, the earlier one is not rechecked beside the current one, never resolved)
_, _, d4 = run_files([dict(M1, field="year")], [dict(M2, field="year")], PART_M)
check("4: the reworded finding with the same field on a partial pass is one finding, still open (%s)" % {k: len(v) for k, v in d4.items()},
      len(d4["still_open"]) == 1 and not d4["new"] and not d4["resolved"] and not d4["not_rechecked"])
_, _, d4n = run_files([M1], [M2], {"partial": False, "metadata": {"all": True, "checked": [SK]}})
# (fourth review: the current one pairs with no earlier item, so it is new, not still open)
check("4: reworded with no field, the source compared again: the current one new, the earlier one not rechecked, not resolved (%s)" % {k: len(v) for k, v in d4n.items()},
      len(d4n["new"]) == 1 and len(d4n["not_rechecked"]) == 1 and not d4n["resolved"] and not d4n["still_open"])
M1, M2 = dict(M1, field="year"), dict(M2, field="year")
pm5, cm5, d5 = run_files([M1], [dict(M2, kind="metadata-confirm")], PART_M)
check("5: the finding back as an item to confirm is still open, shown by the item to confirm (%s)" % {k: len(v) for k, v in d5.items()},
      [i["kind"] for i in d5["still_open"]] == ["metadata-confirm"] and d5["still_open"][0].get("key") == fd.key_of(M1)
      and not d5["new"] and not d5["resolved"] and not d5["not_rechecked"])
md5 = fd.render(pm5, cm5, d5)
still_block = md5.split("### Still open", 1)[1].split("###", 1)[0]
check("5: the rendered block lists it under Still open", "[metadata-confirm]" in still_block and "0 new, 1 still open, 0 resolved" in md5)
import subprocess  # noqa: E402
cli = subprocess.run([sys.executable, os.path.join(HERE, "findings_diff.py"), os.path.join(tmp, "prev_m.json"), os.path.join(tmp, "cur_m.json"), "--json"],
                     capture_output=True, text=True, encoding="utf-8")
check("5: main passes the current file's items to confirm to diff (%s)" % cli.stdout[:120],
      cli.returncode == 0 and json.loads(cli.stdout)["counts"] == {"new": 0, "still_open": 1, "resolved": 0, "not_rechecked": 0, "renumbered": 0})
_, _, d6 = run_files([], [dict(M2, kind="metadata-confirm")], PART_M)
check("6: an item to confirm alone is still not compared", not any(d6[k] for k in ("new", "still_open", "resolved", "not_rechecked")))
_, _, d6b = run_files([dict(M1, kind="metadata-confirm")], [M2], PART_M)
check("6: a finding whose source was only an item to confirm last time is new", len(d6b["new"]) == 1 and not d6b["still_open"])
PART_SEC = {"partial": True, "footnotes": [8], "secondary": {"all": False, "checked": ["Avery Cole, A Synthetic Title"]},
            "metadata": {"all": False, "checked": ["Avery Cole, A Synthetic Title"]}}
_, _, d7 = run_files([M1], [], PART_SEC)
check("7: fixed, and its source checked again on a partial pass: resolved (%s)" % {k: len(v) for k, v in d7.items()},
      len(d7["resolved"]) == 1 and not d7["not_rechecked"])
_, _, d7b = run_files([M1], [], PART_M)
check("7: with the secondary list empty: not rechecked", len(d7b["not_rechecked"]) == 1 and not d7b["resolved"])
check("7: an existence-pass item with pass and sourceKey and no prefix is resolved the same way",
      fd.covered(PART_SEC, {"kind": "metadata", "pass": "existence", "sourceKey": SK, "label": "Volume 13."}))
V8 = dict(M1, **{"pass": "verify", "sourceKey": SK})
_, _, d8 = run_files([V8], [], PART_SEC)
check("8: a verify-pass finding is not resolved by the secondary list", len(d8["not_rechecked"]) == 1 and not d8["resolved"])
check("8: an unbracketed label with no pass is not taken for an existence-pass item",
      not fd.covered(PART_SEC, {"kind": "metadata", "sourceKey": SK, "label": "Volume 13."}))

print("a finding from an older report, identified only by its label (1.6.43)")
VTXT = "The draft gives volume 12; the record shows volume 13 and first page 101. [source: https://example.org/record]"
LEG = {"kind": "metadata", "label": VTXT[:200]}                       # written before 1.6.43: no sourceKey, no prefix
NEW = {"kind": "metadata", "label": VTXT, "footnote": 4, "find": "Cole & Hart, 12 Example L. Rev. 100", "sourceKey": "12 example l rev 100", "pass": "verify"}
check("legacy: the older item and the new one have different keys", fd.key_of(LEG) != fd.key_of(NEW) and fd.is_legacy(LEG) and not fd.is_legacy(NEW))
# (seventh review) the older item gives no place; on a partial run the current item at note 4 is not
# taken to be at the place the older one was (no place is not a place shared with note 4); on a
# whole-draft run it may be, as before
WM = {"partial": False, "footnotes": None, "secondary": {"all": True, "checked": []}, "metadata": {"all": True}}
_, _, dl = run_files([LEG], [NEW], WM)
check("legacy: matched by its label on a whole-draft run, one finding still open (%s)" % {k: len(v) for k, v in dl.items()},
      dl["still_open"] == [dict(NEW, key=fd.key_of(NEW))] and not dl["new"] and not dl["resolved"] and not dl["not_rechecked"])
_, _, dl = run_files([LEG], [NEW], PART_M)
check("legacy: on a partial run the older item without a place is not paired: not rechecked, the current one new (%s)" % {k: len(v) for k, v in dl.items()},
      len(dl["new"]) == 1 and len(dl["not_rechecked"]) == 1 and not dl["still_open"] and not dl["resolved"])
_, _, dlw = run_files([LEG], [dict(NEW, label="The record lists volume 13, not 12. [source: https://example.org/record]")], PART_M)
check("legacy: different wording does not match, as before 1.6.43 (%s)" % {k: len(v) for k, v in dlw.items()},
      len(dlw["new"]) == 1 and len(dlw["not_rechecked"]) == 1 and not dlw["still_open"])
# the same label in two notes of a 1.6.40-1.6.42 file, keyed apart by their find-strings
LA, LB = dict(LEG, footnote=4, find="Cole & Hart, 12 Example L. Rev. 100"), dict(LEG, footnote=9, find="Cole & Hart, supra note 4")
_, _, dl2 = run_files([LA, LB], [NEW], PART_M)
check("legacy: two older items and one current item: only one claims it (%s)" % {k: len(v) for k, v in dl2.items()},
      len(dl2["still_open"]) == 1 and [i.get("footnote") for i in dl2["not_rechecked"]] == [9] and not dl2["new"])
PUNCT = "Volume " + ". " * 100 + "the record shows 13. [source: https://example.org/record]"  # the cut falls in the dots
_, _, dlp = run_files([{"kind": "metadata", "label": PUNCT[:200]}], [dict(NEW, label=PUNCT)], WM)
check("legacy: a label the older export cut at 200 characters still matches the whole label", len(dlp["still_open"]) == 1 and not dlp["new"])
_, _, dlk = run_files([LEG], [{"kind": "form", "label": VTXT, "find": "Cole & Hart", "problem": "volume"}], PART_M)
check("legacy: never matches across kinds (%s)" % {k: len(v) for k, v in dlk.items()},
      [i["kind"] for i in dlk["new"]] == ["form"] and [i["kind"] for i in dlk["not_rechecked"]] == ["metadata"] and not dlk["still_open"])
_, _, dlc = run_files([LEG], [dict(NEW, kind="metadata-confirm")], WM)
check("legacy: matched by an item to confirm with its label, still open", [i["kind"] for i in dlc["still_open"]] == ["metadata-confirm"] and not dlc["not_rechecked"])
MA = {"kind": "metadata", "label": VTXT, "sourceKey": "12 example l rev 100", "pass": "verify"}
MB = {"kind": "metadata", "label": VTXT, "sourceKey": "34 other l j 7", "pass": "verify"}
_, _, dmm = run_files([MA], [MB], PART_M)
check("legacy: no fallback between two modern items with different sourceKeys and the same label (%s)" % {k: len(v) for k, v in dmm.items()},
      len(dmm["new"]) == 1 and len(dmm["not_rechecked"]) == 1 and not dmm["still_open"])
MP = {"kind": "metadata", "label": "[avery cole a synthetic title] " + VTXT}
_, _, dmp = run_files([MP], [dict(MB, label=MP["label"])], PART_M)
check("legacy: no fallback for an earlier item with a bracketed prefix", len(dmp["new"]) == 1 and not dmp["still_open"])
_, _, dlr = run_files([LEG], [], {"partial": False, "metadata": {"all": True}})
_, _, dln = run_files([LEG], [], PART_SEC)
# (second review of the merge: metadata.all says nothing about a pin, and an item that names no
# source and no footnote cannot be placed in metadata.verified, so it is never resolved)
check("legacy: unmatched, it is not rechecked on a complete whole-draft run as on a partial one",
      len(dlr["not_rechecked"]) == 1 and not dlr["resolved"] and len(dln["not_rechecked"]) == 1)

print("the pass is part of a metadata finding's identity (1.6.43, after review)")
EX = {"kind": "metadata", "pass": "existence", "sourceKey": SK, "footnote": 8, "label": "[%s] Draft gives (1990); the journal's page says 1991. [source: https://example.org/a]" % SK}
EX2 = dict(EX, label="[%s] Draft gives author 'Avery Kole'; the journal's page says 'Avery Cole'. [source: https://example.org/a]" % SK)
VF = {"kind": "metadata", "pass": "verify", "sourceKey": SK, "footnote": 10, "pin": "205", "quoteHash": "0a1b2c3d4e5f",
      "label": "Pincite 205 is outside the article, which ends at 180. [source: https://example.org/a.pdf]"}
check("pass: a verify-pass finding and an existence-pass finding on one source have different keys", fd.key_of(VF) != fd.key_of(EX))
check("pass: the existence-pass key is the key an older bracketed-prefix finding had",
      fd.key_of(EX) == fd.key_of({"kind": "metadata", "label": EX["label"]}) == fd.key_of(dict(M1, find="anything")))
import hashlib  # noqa: E402
check("pass: the existence-pass key is metadata|<source>, as 1.6.43 first gave it",
      fd.key_of(EX) == hashlib.sha256(("metadata|" + SK).encode("utf-8")).hexdigest()[:16])
check("pass: an older item's pass is inferred: a bracketed prefix is the existence pass, a find-string alone the verify pass",
      fd.meta_pass({"kind": "metadata", "label": EX["label"]}) == "existence"
      and fd.meta_pass({"kind": "metadata", "label": VF["label"], "find": "Cole, 12 Example L. Rev. 100"}) == "verify")
PART_EX = {"partial": True, "footnotes": [8], "secondary": {"all": False, "checked": [SK]}, "metadata": {"all": False, "checked": [SK]}}
_, _, dp6 = run_files([VF, EX], [EX], PART_EX)
check("pass: the existence finding raised again does not stand for the verify finding (%s)" % {k: len(v) for k, v in dp6.items()},
      [i["pass"] for i in dp6["still_open"]] == ["existence"] and [i["pass"] for i in dp6["not_rechecked"]] == ["verify"] and not dp6["resolved"])
_, _, dp8 = run_files([VF, EX], [], PART_EX)
check("pass: the source compared again resolves the existence finding, never the verify one (%s)" % {k: len(v) for k, v in dp8.items()},
      [i["pass"] for i in dp8["resolved"]] == ["existence"] and [i["pass"] for i in dp8["not_rechecked"]] == ["verify"])
_, _, dpc = run_files([dict(VF, field="pin")], [dict(VF, kind="metadata-confirm", field="pin", label="Could not confirm the last page.")], PART_M)
check("pass: a verify finding back as a verify item to confirm on the same field is still open", [i["kind"] for i in dpc["still_open"]] == ["metadata-confirm"] and not dpc["not_rechecked"])
_, _, dpc0 = run_files([VF], [dict(VF, kind="metadata-confirm", label="Could not confirm the last page.")], PART_M)
check("pass: with no field, the item to confirm stands for nothing and the finding is not rechecked",
      not dpc0["still_open"] and len(dpc0["not_rechecked"]) == 1)
_, _, dpx = run_files([VF], [dict(EX, kind="metadata-confirm", label="[%s] confirm: the issue number." % SK)], PART_M)
check("pass: an existence item to confirm on the same source does not stand for a verify finding (%s)" % {k: len(v) for k, v in dpx.items()},
      not dpx["still_open"] and len(dpx["not_rechecked"]) == 1)
OLDV = {"kind": "metadata", "label": VF["label"], "footnote": 10, "find": "Cole, 12 Example L. Rev. 100"}
_, _, dpl = run_files([OLDV], [VF], PART_M)
check("pass: the legacy fallback still matches an older verify finding to the new one", len(dpl["still_open"]) == 1 and not dpl["new"] and not dpl["not_rechecked"])

print("several findings with one key are all kept (1.6.43, after review)")
_, _, dd1 = run_files([EX], [EX, EX2], PART_EX)
# (fourth review: the second problem pairs with no earlier item, so it is listed as new)
check("dup: a second problem on a source with one already is listed with its own text, as new (%s)" % [i["label"][len(SK) + 3:][:20] for i in dd1["still_open"]],
      [i["label"] for i in dd1["still_open"]] == [EX["label"]] and [i["label"] for i in dd1["new"]] == [EX2["label"]])
_, _, dd2 = run_files([EX, EX2], [], PART_M)
check("dup: neither of two earlier findings with one key is dropped when not rechecked", [i["label"] for i in dd2["not_rechecked"]] == [EX["label"], EX2["label"]])
_, _, dd3 = run_files([EX, EX2], [], PART_EX)
check("dup: both are resolved when the source was compared again", len(dd3["resolved"]) == 2 and not dd3["not_rechecked"])
# two existence-pass items with one key, one named by sourceKey and one only by its find-string:
# the list holds the source key, which the second does not carry, so the key is not rechecked
EXF = {"kind": "metadata", "pass": "existence", "find": "Avery Cole, A Synthetic Title", "label": "Volume given as 12; the record shows 13."}
check("dup: (fixture) the two share a key", fd.key_of(EXF) == fd.key_of(EX))
_, _, ddm = run_files([EX, EXF], [], PART_EX)
check("dup: resolved only if every finding with the key was rechecked (%s)" % {k: len(v) for k, v in ddm.items()},
      len(ddm["not_rechecked"]) == 2 and not ddm["resolved"])
_, _, dd4 = run_files([EX, EX2], [EX2], PART_EX)
check("dup: one fixed, one reported again, the source compared again: the reported one still open, the fixed one resolved",
      [i["label"] for i in dd4["still_open"]] == [EX2["label"]] and [i["label"] for i in dd4["resolved"]] == [EX["label"]] and not dd4["not_rechecked"])
cli2 = json.loads(subprocess.run([sys.executable, os.path.join(HERE, "findings_diff.py"), os.path.join(tmp, "prev_m.json"), os.path.join(tmp, "cur_m.json"), "--json"],
                                 capture_output=True, text=True, encoding="utf-8").stdout)
check("dup: --json lists and counts every item (%s)" % cli2["counts"], cli2["counts"]["still_open"] == 1 and len(cli2["still_open"]) == 1)
run_files([EX, EX2], [], PART_M)
cli3 = json.loads(subprocess.run([sys.executable, os.path.join(HERE, "findings_diff.py"), os.path.join(tmp, "prev_m.json"), os.path.join(tmp, "cur_m.json"), "--json"],
                                 capture_output=True, text=True, encoding="utf-8").stdout)
check("dup: --json counts both not-rechecked findings (%s)" % cli3["counts"], cli3["counts"]["not_rechecked"] == 2 and len(cli3["not_rechecked"]) == 2)
# what the app does: strip `key` from the not-rechecked items and carry them forward into the
# next file, here twice over; on re-load each is counted once
carried = [{k: v for k, v in i.items() if k != "key"} for i in cli3["not_rechecked"]]
_, _, dd5 = run_files(carried + carried, [], PART_M)
check("dup: items carried forward (twice) are each counted once on re-load (%s)" % {k: len(v) for k, v in dd5.items()},
      len(dd5["not_rechecked"]) == 2)
_, _, dd6 = run_files(carried, [EX], PART_EX)
check("dup: carried items are matched by key like any other (%s)" % {k: len(v) for k, v in dd6.items()},
      len(dd6["still_open"]) == 1 and not dd6["new"] and not dd6["not_rechecked"])

QD = {"kind": "quote", "quote": "the same words quoted twice", "source": "Alpha v. Beta", "verdict": "mismatch", "label": "mismatch: the same words", "footnote": 3}
_, _, dq = run_files([QD, dict(QD, footnote=9)], [QD, dict(QD, footnote=9)], WHOLE)
check("dup: a quotation finding with one key in two footnotes is two items (%s)" % {k: len(v) for k, v in dq.items()}, len(dq["still_open"]) == 2)
FD1 = {"kind": "form", "find": "Id. at 5", "problem": "Id. after a string cite", "label": "Id. follows a note citing two sources"}
_, _, dfm = run_files([dict(FD1, location="p. 3"), dict(FD1, location="p. 9")], [], WHOLE)
# (seventh review: without the draft a form finding is not resolved; the two are still two items)
check("dup: two form findings with one key at two locations are two items (%s)" % {k: len(v) for k, v in dfm.items()}, len(dfm["not_rechecked"]) == 2)

print("a partial re-run reports one of two findings with one key (1.6.43, third review)")
V10, V20 = dict(VF, footnote=10), dict(VF, footnote=20)
PQ = {"partial": True, "footnotes": [3, 10], "metadata": {"all": False, "checked": []}, "secondary": {"all": False, "checked": []},
      "quote": {"all": False, "checked": [{"quote": QD["quote"], "source": QD["source"]}]}, "form": {"all": False}}
_, _, dr1 = run_files([V10, V20], [V10], PQ)
check("partial: a verify finding in notes 10 and 20, the run reads note 10 and reports it again: note 20's is not rechecked (%s)" % {k: len(v) for k, v in dr1.items()},
      [i["footnote"] for i in dr1["still_open"]] == [10] and [i["footnote"] for i in dr1["not_rechecked"]] == [20] and not dr1["resolved"] and not dr1["new"])
_, _, dr2 = run_files([QD, dict(QD, footnote=9)], [QD], PQ)
check("partial: a quotation finding in notes 3 and 9, the run reads note 3 only: note 9's is not rechecked, though the words are on the quote list (%s)"
      % {k: len(v) for k, v in dr2.items()}, [i["footnote"] for i in dr2["still_open"]] == [3] and [i["footnote"] for i in dr2["not_rechecked"]] == [9])
_, _, dr3 = run_files([dict(FD1, location="p. 3", footnote=3), dict(FD1, location="p. 9", footnote=9)], [dict(FD1, location="p. 3", footnote=3)], PQ)
check("partial: two form findings at two places, the run reports one: the other is not rechecked (%s)" % {k: len(v) for k, v in dr3.items()},
      [i["location"] for i in dr3["still_open"]] == ["p. 3"] and [i["location"] for i in dr3["not_rechecked"]] == ["p. 9"])
_, _, dr3b = run_files([dict(FD1, location="p. 3", footnote=3), dict(FD1, location="p. 4", footnote=3)], [dict(FD1, location="p. 3", footnote=3)], PQ)
check("partial: two form findings in one note at two places, the run reports one: the place is the location too (%s)" % {k: len(v) for k, v in dr3b.items()},
      [i["location"] for i in dr3b["not_rechecked"]] == ["p. 4"])
PR = dict(PQ, footnotes=[11, 21])
_, _, dr4 = run_files([V10, V20], [dict(VF, footnote=11), dict(VF, footnote=21)], PR)
# (fifth review: a partial run never pairs complaints at different footnote numbers; the earlier
# notes 10 and 20 were not read, so their complaints are not rechecked and the current ones new)
check("renumbered: both findings reported again under new numbers on a partial run: no pair, both earlier not rechecked (%s)" % {k: len(v) for k, v in dr4.items()},
      len(dr4["new"]) == 2 and len(dr4["not_rechecked"]) == 2 and not dr4["resolved"] and not dr4["still_open"])
check("renumbered: and no move is listed (%s)" % [(a.get("footnote"), b.get("footnote")) for a, b in dr4["renumbered"]], dr4["renumbered"] == [])
_, _, dr5 = run_files([V10, V20], [dict(VF, footnote=11)], dict(PQ, footnotes=[11]))
check("renumbered: one reported again under a new number, the other not read: both earlier not rechecked, never resolved (%s)" % {k: len(v) for k, v in dr5.items()},
      len(dr5["new"]) == 1 and len(dr5["not_rechecked"]) == 2 and not dr5["resolved"])
# (fifth review) an entry says what was judged: 'confirmed' is the pin judged right
VER = lambda *notes, pin="205", qh="0a1b2c3d4e5f": [{"source": SK, "footnote": n, "pin": pin, "quoteHash": qh, "judgment": "confirmed"} for n in notes]
# (seventh review) a confirmed entry at the complaint's own note resolves it only with the current
# draft's occurrence list showing every occurrence of that quotation and pin judged right
OCCV = lambda es: [{k: e.get(k) for k in ("source", "footnote", "pin", "quoteHash")} for e in es]
MV = lambda es, **kw: {"metadata": dict(kw, verified=es, occurrences=OCCV(es))}
WHOLE_V = dict(WHOLE, metadata={"all": True, "verified": VER(10, 20, 30), "occurrences": OCCV(VER(10, 20, 30))})
_, _, dr6 = run_files([V10, V20], [V10], WHOLE_V)
check("whole draft: one of the two reported again, the other's pin checked again and not reported: resolved (%s)" % {k: len(v) for k, v in dr6.items()},
      [i["footnote"] for i in dr6["still_open"]] == [10] and [i["footnote"] for i in dr6["resolved"]] == [20] and not dr6["not_rechecked"] and not dr6["new"])
_, _, dr6w = run_files([V10, V20], [V10], WHOLE)
check("whole draft: without metadata.verified, the other is not rechecked (%s)" % {k: len(v) for k, v in dr6w.items()},
      [i["footnote"] for i in dr6w["not_rechecked"]] == [20] and not dr6w["resolved"])
_, _, dr7 = run_files([V10, V20], [V10], dict(PQ, footnotes=[10, 20], metadata={"all": True, "verified": VER(10, 20), "occurrences": OCCV(VER(10, 20))}))
# (seventh review) a partial run cannot show that every occurrence of the quotation and pin in the
# draft was judged (the notes it did not read may hold another), so the confirmed entry at note 20
# no longer resolves the note-20 complaint: not rechecked
check("partial: the other note read too and its finding not reported: not rechecked on a partial run (seventh review) (%s)" % {k: len(v) for k, v in dr7.items()},
      [i["footnote"] for i in dr7["not_rechecked"]] == [20] and not dr7["resolved"])
_, _, dr7b = run_files([QD, dict(QD, footnote=9)], [QD], dict(PQ, footnotes=[3, 9]))
check("partial: a quotation finding in notes 3 and 9, both read, note 9's words on the quote list and not reported: resolved (%s)" % {k: len(v) for k, v in dr7b.items()},
      [i["footnote"] for i in dr7b["resolved"]] == [9] and not dr7b["not_rechecked"])
V30 = dict(VF, footnote=30)
_, _, db1 = run_files([V10, V20, V30], [dict(VF, footnote=11)], WHOLE_V)
# (fifth review: the triple stands at three notes, so the note-11 complaint pairs with none of them
# (no renumbering is inferred); each earlier one was judged right at its own note and is resolved)
check("bound: three earlier, one reported again under a new number, whole draft, each judged right at its own note: three resolved, the current one new (%s)" % {k: len(v) for k, v in db1.items()},
      len(db1["resolved"]) == 3 and not db1["not_rechecked"] and len(db1["new"]) == 1 and not db1["still_open"])
_, _, db2 = run_files([V10, V20, V30], [dict(VF, footnote=11)], dict(PQ, footnotes=[11, 20], metadata={"all": True}))
check("bound: on a partial run nothing pairs across notes and nothing is resolved without an entry (%s)" % {k: len(v) for k, v in db2.items()},
      len(db2["not_rechecked"]) == 3 and not db2["resolved"] and len(db2["new"]) == 1)
_, _, db3 = run_files([V10, V20], [dict(VF, footnote=11), dict(VF, footnote=21)], WHOLE)
check("bound: both reported again under new numbers, whole draft, no occurrence list: nothing resolved, no pair (%s)" % {k: len(v) for k, v in db3.items()},
      not db3["resolved"] and len(db3["not_rechecked"]) == 2 and len(db3["new"]) == 2)
# one place (note 8), several earlier items: each current item there stands for one earlier item
FULLM = {"partial": False, "metadata": {"all": True, "checked": [SK]}}
for name, cov in (("whole draft", FULLM), ("partial, the source compared again", PART_EX)):
    _, _, ds5 = run_files([EX, EX2], [EX], cov)
    check("place (S5's shape, %s): A and B in one note, A reported again: A still open, B resolved (%s)" % (name, {k: len(v) for k, v in ds5.items()}),
          [i["label"] for i in ds5["still_open"]] == [EX["label"]] and [i["label"] for i in ds5["resolved"]] == [EX2["label"]] and not ds5["not_rechecked"])
_, _, dr9 = run_files([EX, EX2], [EX], PART_M)
check("place: A and B in one note, A reported again, the source not compared: B not rechecked (%s)" % {k: len(v) for k, v in dr9.items()},
      [i["label"] for i in dr9["still_open"]] == [EX["label"]] and [i["label"] for i in dr9["not_rechecked"]] == [EX2["label"]] and not dr9["resolved"])
_, _, db4 = run_files([EX, EX2], [EX, EX2], PART_EX)
check("place: two earlier and two current at one place: nothing extra (%s)" % {k: len(v) for k, v in db4.items()},
      len(db4["still_open"]) == 2 and not db4["resolved"] and not db4["not_rechecked"])
EX3 = dict(EX, label="[%s] Draft gives volume 12; the journal's page says 13. [source: https://example.org/a]" % SK)
_, _, db5 = run_files([EX, EX2, EX3], [EX2], FULLM)
check("place: three earlier and one current at one place: the same-label one paired, two resolved (%s)" % {k: len(v) for k, v in db5.items()},
      [i["label"] for i in db5["still_open"]] == [EX2["label"]] and [i["label"] for i in db5["resolved"]] == [EX["label"], EX3["label"]] and not db5["not_rechecked"])
_, _, db7 = run_files([dict(FD1, location="p. 3", footnote=3), dict(FD1, location="p. 4", footnote=3)], [dict(FD1, location="p. 4", footnote=3)], PQ)
check("place: the pair is at the current item's location, not only its footnote (%s)" % {k: len(v) for k, v in db7.items()},
      [i["location"] for i in db7["not_rechecked"]] == ["p. 3"])
_, _, db6 = run_files([dict(EX, field="year"), dict(EX2, field="author")], [dict(EX2, field="author", label="[%s] The author is 'Avery Cole', not 'Avery Kole'." % SK)], FULLM)
# (Codex reviews of the merge: the pair is the earlier item about the same thing, here the author,
# named by the field the workflow gives; shared words decide nothing)
check("place: no label match: the earlier item with the current one's field is the pair, the other judged on its own (%s)" % {k: len(v) for k, v in db6.items()},
      [i["label"] for i in db6["resolved"]] == [EX["label"]] and "Avery Cole" in db6["still_open"][0]["label"] and len(db6["still_open"]) == 1 and not db6["not_rechecked"])
_, _, db6w = run_files([EX, EX2], [dict(EX2, label="[%s] The author is 'Avery Cole', not 'Avery Kole'." % SK)], FULLM)
check("place: no label match and no field: words in common pair nothing; both earlier items not rechecked, neither resolved, the current one new (%s)" % {k: len(v) for k, v in db6w.items()},
      len(db6w["not_rechecked"]) == 2 and not db6w["resolved"] and len(db6w["new"]) == 1 and not db6w["still_open"])
_, _, db6n = run_files([EX, EX2], [dict(EX2, label="[%s] Wrong edition cited." % SK)], PART_M)
check("place: no label match and no word shared: no pair, both not rechecked (%s)" % {k: len(v) for k, v in db6n.items()},
      len(db6n["not_rechecked"]) == 2)
_, _, db6f = run_files([dict(EX, field="year"), dict(EX2, field="year")], [dict(EX2, field="year", label="[%s] Year again." % SK)], FULLM)
check("place: two earlier items with the current one's field: no pair, both not rechecked (%s)" % {k: len(v) for k, v in db6f.items()},
      len(db6f["not_rechecked"]) == 2 and not db6f["resolved"])
# a finding renumbered from note 10 to note 12, beside another complaint on the source at note 20:
# the current item stands for the earlier one with its label, so the note-20 item is the one left
V310 = dict(VF, footnote=20, pin="310", quoteHash="9f8e7d6c5b4a", label="Pincite 310 is outside the article, which ends at 180. [source: https://example.org/a.pdf]")
V12 = dict(VF, footnote=12)
P12 = {"partial": True, "footnotes": [12], "metadata": {"all": False, "checked": []}}
fnl = lambda items: [(i["footnote"], i["label"][:11]) for i in items]
mv = lambda d: [(x["footnote"], y["footnote"]) for x, y in d["renumbered"]]
# (fifth review: the label path at another footnote goes through may_cross too: never on a partial
# run, and for a pin complaint only when its triple is unique in both drafts' occurrence lists)
for name, prev_items in (("in file order", [V10, V310]), ("reversed", [V310, V10])):
    _, _, dl1 = run_files(prev_items, [V12], P12)
    check("label: 'renumbered' 10 to 12, %s, a partial run reading 12: no pair, both earlier items not rechecked (%s, %s)" % (name, fnl(dl1["not_rechecked"]), mv(dl1)),
          sorted(fnl(dl1["not_rechecked"])) == [(10, "Pincite 205"), (20, "Pincite 310")] and fnl(dl1["new"]) == [(12, "Pincite 205")]
          and not dl1["resolved"] and mv(dl1) == [])
    _, _, dl2 = run_files(prev_items, [V12], {"partial": False, "metadata": {"all": True, "checked": [], "verified": VER(12) + VER(20, pin="310", qh="9f8e7d6c5b4a")}})
    check("label: the same on a whole-draft run without occurrence lists: nothing resolved (seventh review) (%s)" % fnl(dl2["not_rechecked"]),
          not dl2["resolved"] and sorted(fnl(dl2["not_rechecked"])) == [(10, "Pincite 205"), (20, "Pincite 310")])
    _, _, dl2 = run_files(prev_items, [V12], {"partial": False, **MV(VER(12) + VER(20, pin="310", qh="9f8e7d6c5b4a"), all=True, checked=[])})
    check("label: the same with the current draft's occurrence list only: the note-20 item resolved, the note-10 one not rechecked (%s)" % fnl(dl2["resolved"]),
          fnl(dl2["resolved"]) == [(20, "Pincite 310")] and fnl(dl2["not_rechecked"]) == [(10, "Pincite 205")])
_, _, dl5 = run_files([V10, dict(VF, footnote=11), V310], [V12, dict(VF, footnote=14)], dict(P12, footnotes=[12, 14]))
check("label: two items at new numbers on a partial run stand for no earlier item (%s)" % fnl(dl5["not_rechecked"]),
      len(dl5["not_rechecked"]) == 3 and len(dl5["new"]) == 2 and not dl5["still_open"])
# with neither the place nor the label matching, nothing pairs (second review: file order had
# decided before); both earlier items are not rechecked, even on a whole-draft run
_, _, dl3 = run_files([V10, V310], [dict(V12, label="The pin falls outside the article. [source: https://example.org/a.pdf]")],
                      {"partial": False, **MV(VER(10, 12, 20), all=True)})
# (fifth review: the note-12 item cannot be the note-10 complaint (another footnote, and the triple
# stands at notes 10 and 12 of this draft), so it no longer holds it back; note 10's own quotation
# was judged right at note 10, which resolves it on its own evidence. Note 20's pin 310 was not judged.)
check("label: no place and no label match: no pair, no move; note 10 judged right at its own note resolved, note 20 not rechecked (%s, %s)" % (fnl(dl3["not_rechecked"]), mv(dl3)),
      fnl(dl3["not_rechecked"]) == [(20, "Pincite 310")] and fnl(dl3["resolved"]) == [(10, "Pincite 205")] and not mv(dl3) and len(dl3["new"]) == 1)
# the same label is the same complaint; a different complaint at the current item's place is not
_, _, dl4 = run_files([V10, dict(V310, footnote=12)], [V12], P12)
check("label: another complaint at the current item's place is not its pair, and on a partial run the same words at note 10 are not either (%s)" % fnl(dl4["not_rechecked"]),
      sorted(fnl(dl4["not_rechecked"])) == [(10, "Pincite 205"), (12, "Pincite 310")] and mv(dl4) == [] and len(dl4["new"]) == 1)
# the carry round trip: the app strips `key` from the not-rechecked items and writes them into the
# next file beside the run's own items; on re-load, and with the carried item there twice, each is once
carried19 = [{k: v for k, v in i.items() if k != "key"} for i in dr1["not_rechecked"]]
_, _, dr8 = run_files([V10] + carried19 + carried19, [V10], PQ)
check("carry: re-loaded with the carried item (twice), the note-20 finding is counted once and still not rechecked (%s)" % {k: len(v) for k, v in dr8.items()},
      [i["footnote"] for i in dr8["still_open"]] == [10] and [i["footnote"] for i in dr8["not_rechecked"]] == [20])

print("a finding whose sourceKey is missing from one run (1.6.43, after review)")
VNS = {k: v for k, v in VF.items() if k not in ("sourceKey",)}
VNF = {k: v for k, v in VF.items() if k not in ("sourceKey", "find")}
for name, cur_item in (("no sourceKey, a find-string", dict(VNS, find="Cole, 12 Example L. Rev. 100")), ("no sourceKey, no find-string", VNF)):
    _, _, ds = run_files([VF], [cur_item], PART_M)
    check("sk: sourceKey in the earlier run, absent now (%s), same wording: one finding, still open (%s)" % (name, {k: len(v) for k, v in ds.items()}),
          len(ds["still_open"]) == 1 and not ds["new"] and not ds["not_rechecked"])
_, _, dsr = run_files([VNF], [VF], PART_M)
check("sk: and the other way round", len(dsr["still_open"]) == 1 and not dsr["new"] and not dsr["not_rechecked"])

print("the legacy pool holds only items no earlier finding matched by key (1.6.43, after review)")
VA = {"kind": "metadata", "sourceKey": "12 example l rev 100", "pass": "verify", "footnote": 4, "field": "volume", "label": "Other words about volume 13. [source: https://example.org/record]"}
NEW = dict(NEW, field="volume")
_, _, dpool = run_files([VA, LEG], [NEW], PART_M)
check("pool: the current item matched by key to one earlier finding is not also claimed by a legacy one (%s)" % {k: len(v) for k, v in dpool.items()},
      dpool["still_open"] == [dict(NEW, key=fd.key_of(NEW))] and [i["label"] for i in dpool["not_rechecked"]] == [LEG["label"]] and not dpool["new"])
_, _, dpool2 = run_files([VA, LEG], [dict(NEW, kind="metadata-confirm")], PART_M)
check("pool: nor an item to confirm that already stands for an earlier finding (%s)" % {k: len(v) for k, v in dpool2.items()},
      len(dpool2["still_open"]) == 1 and [i["label"] for i in dpool2["not_rechecked"]] == [LEG["label"]])

print("coverage of a metadata finding (1.6.43, after review)")
OTHER = {"partial": True, "footnotes": [8], "secondary": {"all": False, "checked": [SK]}, "metadata": {"all": False, "checked": ["34 other l j 7"]}}
check("cov: a checked list holding another source's key does not resolve this one, even with this one in secondary.checked", not fd.covered(OTHER, EX))
OLDCOV = {"partial": True, "footnotes": [8], "secondary": {"all": False, "checked": [SK]}, "metadata": {"all": False}}
check("cov: an older export without metadata.checked: not rechecked on a partial pass, whatever secondary.checked holds", not fd.covered(OLDCOV, EX))
check("cov: an older whole-draft export without the list: not rechecked, whatever metadata.all says (seventh review)", not fd.covered({"metadata": {"all": True}}, EX))
check("cov: a whole-draft export with the list: the list decides for an existence-pass finding",
      not fd.covered({"metadata": {"all": True, "checked": ["34 other l j 7"]}}, EX) and fd.covered({"metadata": {"all": True, "checked": [SK]}}, EX))
check("cov: without metadata.verified (an older file), a verify-pass finding is never covered, metadata.all true or not (second review)",
      not fd.covered({"metadata": {"all": False, "checked": [SK]}}, VF) and not fd.covered({"metadata": {"all": True, "checked": [SK]}}, VF))

print("Codex review of the merge (T19)")
# 3b: a verify-pass finding (a pin) was checked again only if the verify pass read its source
check("3b: with metadata.verified, a verify-pass finding on a source the verify pass did not read is not covered, even with all true",
      not fd.covered({"metadata": {"all": True, "checked": [SK], "verified": [{"source": "robin hart another title", "footnote": 10}]}}, VF))
check("3b: and one on a source it read at the finding's own footnote is covered",
      fd.covered(MV(VER(10), all=False, checked=[]), VF))
check("3b: (seventh review) but not without the occurrence list to show that occurrence was the one judged",
      not fd.covered({"metadata": {"all": False, "checked": [], "verified": VER(10)}}, VF))
check("3b: metadata.verified does not touch an existence-pass finding",
      fd.covered({"metadata": {"all": False, "checked": [SK], "verified": []}}, EX))
# (c), second review: what was compared is one occurrence (footnote and pin), not the source
check("c: a quotation verified at note 1 of the same article does not cover the pin finding at note 10",
      not fd.covered({"metadata": {"verified": [{"source": SK, "footnote": 1, "pin": "105"}]}}, VF))
check("c: a pin finding that gives its pin is covered only by that pin at its note",
      not fd.covered(MV(VER(10, pin="105")), VF) and fd.covered(MV(VER(10)), VF))
check("c: the source-level list an earlier build wrote (bare ledger keys) covers nothing",
      not fd.covered({"metadata": {"verified": [SK]}}, VF))
check("c: a verify-pass finding with no footnote cannot be placed and is not covered",
      not fd.covered({"metadata": {"verified": [{"source": SK, "footnote": 10}]}}, {k: v for k, v in VF.items() if k != "footnote"}))
# 3a: on a partial pass the read-note guard holds when the key is absent from the current file too
QA = {"kind": "quote", "footnote": 20, "quote": "the tide turns at the bar", "source": "Aster v. Tides, 12 U.S. 40", "verdict": "mismatch", "label": "n.20 mismatch"}
P4 = {"partial": True, "footnotes": [4], "quote": {"all": False, "checked": [{"quote": fd.norm(QA["quote"])[:160], "source": fd.norm(QA["source"])[:80]}]}}
_, _, d3a = run_files([QA], [], P4)
check("3a: a quotation finding at note 20, a partial run of note 4 that checked the same words: not rechecked (%s)" % {k: len(v) for k, v in d3a.items()},
      len(d3a["not_rechecked"]) == 1 and not d3a["resolved"])
QF = {"kind": "form", "footnote": 19, "find": "Aster v. Tides", "problem": "case name not italic"}
_, _, d3r = run_files([QA, QF], [dict(QF, footnote=4)], dict(P4, form={"all": False}))
check("3a: the same, when another finding shows old note 19 (not 20) became note 4: still not rechecked (%s)" % {k: len(v) for k, v in d3r.items()},
      sorted(i["kind"] for i in d3r["not_rechecked"]) == ["form", "quote"] and not d3r["resolved"])
# (fifth review, in each test below: a partial run pairs nothing at different footnote numbers, so
# the 'moved' complaint's earlier note is not rechecked too, beside the quotation)
kinds_nr = lambda d: sorted(i["kind"] for i in d["not_rechecked"])
QF20 = dict(QF, footnote=20)
_, _, d3m = run_files([QA, QF20], [dict(QF20, footnote=4)], dict(P4, form={"all": False}))
# (b), second review: one complaint at note 20 before and note 4 now proves nothing about a move
# when the draft repeats it at both notes; it takes two findings at two notes moved alike
check("b: one shared finding from note 20 to note 4 moves nothing: the quotation at note 20 not rechecked (%s)" % {k: len(v) for k, v in d3m.items()},
      kinds_nr(d3m) == ["form", "quote"] and not d3m["resolved"] and not d3m["renumbered"])
QG = {"kind": "form", "footnote": 25, "find": "Birch v. Vale", "problem": "short form before the full cite"}
P49 = dict(P4, footnotes=[4, 9], form={"all": False})
_, _, d3s = run_files([QA, QF20, QG], [dict(QF20, footnote=4), dict(QG, footnote=9)], P49)
# (third review: no renumbering is inferred, however many findings moved alike; the draft may
# repeat them at both notes, and a finding is judged at its own number)
check("b: two findings at notes 20 and 25 now at 4 and 9: still no move inferred, the quotation at note 20 not rechecked (%s)" % {k: len(v) for k, v in d3s.items()},
      kinds_nr(d3s) == ["form", "form", "quote"] and not d3s["resolved"])
_, _, d3d = run_files([QA, QF20, QG], [dict(QF20, footnote=4), dict(QG, footnote=8)], dict(P49, footnotes=[4, 8]))
check("b: two findings that moved by different numbers move nothing (%s)" % {k: len(v) for k, v in d3d.items()},
      kinds_nr(d3d) == ["form", "form", "quote"] and not d3d["resolved"])
VMOVE = dict(VF, footnote=20)
_, _, d3v = run_files([QF20, QG, VMOVE], [dict(QF20, footnote=4), dict(QG, footnote=9)], dict(P49, metadata={"all": False, "verified": VER(4)}))
check("c: two findings moved by 16, a verify-pass finding at old note 20, its quotation verified at note 4: not rechecked (no move inferred) (%s)" % {k: len(v) for k, v in d3v.items()},
      kinds_nr(d3v) == ["form", "form", "metadata"] and not d3v["resolved"])
_, _, d3vn = run_files([QF20, QG, VMOVE], [dict(QF20, footnote=4), dict(QG, footnote=9)], dict(P49, footnotes=[4, 9, 20], metadata={"all": False, "verified": VER(20)}))
# (seventh review: a partial run cannot show every occurrence of the quotation and pin was judged)
check("c: the same with that quotation verified at note 20 of the new draft and note 20 read: judged at its own number, but a partial run: not rechecked (%s)" % {k: len(v) for k, v in d3vn.items()},
      not d3vn["resolved"] and kinds_nr(d3vn) == ["form", "form", "metadata"])
_, _, d3vw = run_files([QF20, QG, VMOVE], [dict(QF20, footnote=4), dict(QG, footnote=9)], {"partial": False, "footnotes": None, "form": {"all": True}, **MV(VER(20), all=False)})
check("c: the same on a whole-draft run with the occurrence list: judged at its own number, resolved (%s)" % {k: len(v) for k, v in d3vw.items()},
      [i["kind"] for i in d3vw["resolved"]] == ["metadata"])
VL = dict(VF, label="Year is 1990, the article says 1991.")
_, _, d3l = run_files([QA, dict(VL, footnote=20), dict(VL, footnote=25)], [dict(VL, footnote=4), dict(VL, footnote=9)], dict(P49, metadata={"all": False, "verified": []}))
check("b: one label at two notes before and two others now pairs only by guess, so it is no evidence of a move: the quotation at note 20 not rechecked (%s)" % {k: len(v) for k, v in d3l.items()},
      kinds_nr(d3l) == ["metadata", "metadata", "quote"] and not d3l["resolved"])
QF2 = dict(QF20, footnote=21)
_, _, d3r2 = run_files([QA, QF20, QF2], [dict(QF20, footnote=4), dict(QF2, footnote=5)], dict(P49, footnotes=[4, 5]))
check("b: the same complaint twice (one key at two notes) is no evidence of a move (%s)" % {k: len(v) for k, v in d3r2.items()},
      kinds_nr(d3r2) == ["form", "form", "quote"] and not d3r2["resolved"])
# 2: items to confirm stand for earlier findings one by one, paired as findings are
AK = "aster on tides"
YR = {"kind": "metadata", "pass": "existence", "sourceKey": AK, "footnote": 4, "field": "year", "label": "[%s] Wrong year: the draft gives 2017; the title page gives 2018. [source: https://x.example/a]" % AK}
AU = {"kind": "metadata", "pass": "existence", "sourceKey": AK, "footnote": 4, "field": "author", "label": "[%s] Wrong author: the draft gives 'Ivy Moss'; the title page gives 'Ivy Ross'. [source: https://x.example/a]" % AK}
AC = {"kind": "metadata-confirm", "pass": "existence", "sourceKey": AK, "footnote": 4, "field": "author", "label": "[%s] confirm: a catalogue lists the author as 'Ivy Ross'." % AK}
P4M = {"partial": True, "footnotes": [4], "metadata": {"all": False, "checked": []}}
W4M = {"partial": False, "metadata": {"all": True, "checked": [AK]}}
lab = lambda xs: [i["label"].split("] ", 1)[1][:12] for i in xs]
_, _, d2a = run_files([YR, AU], [AC], P4M)
check("2: year and author before, an author confirmation alone now, source not compared: the year finding is not rechecked (%s)" % {k: lab(v) for k, v in d2a.items() if k != "renumbered"},
      lab(d2a["not_rechecked"]) == ["Wrong year: "] and lab(d2a["still_open"]) == ["confirm: a c"] and not d2a["resolved"])
_, _, d2w = run_files([YR, AU], [AC], W4M)
check("2: the same with the source compared again: the year finding is resolved, the author one stands as the confirmation (%s)" % {k: lab(v) for k, v in d2w.items() if k != "renumbered"},
      lab(d2w["resolved"]) == ["Wrong year: "] and lab(d2w["still_open"]) == ["confirm: a c"] and not d2w["not_rechecked"])
_, _, d2b = run_files([YR, AU], [YR, AC], W4M)
check("2: year and author before, the year finding plus an author confirmation now: nothing resolved (%s)" % {k: lab(v) for k, v in d2b.items() if k != "renumbered"},
      not d2b["resolved"] and not d2b["not_rechecked"] and sorted(lab(d2b["still_open"])) == ["Wrong year: ", "confirm: a c"])
# 17: a file saved by 1.6.41 with explicit keys (key_of as it was at 356f4f0, a hash of the label)
old_key = lambda it: hashlib.sha256(("metadata|" + fd.norm(it.get("label"))[:160]).encode("utf-8")).hexdigest()[:16]
O17 = {"kind": "metadata", "footnote": 4, "label": "[Aster on Tides] The title page gives 2018."}
O17 = dict(O17, key=old_key(O17))
N17 = {"kind": "metadata", "pass": "existence", "sourceKey": "aster on tides", "footnote": 4, "label": O17["label"]}
_, _, d17 = run_files([O17], [N17], W4M)
check("17: an old explicit key and the identical finding now: one finding, still open (%s)" % {k: len(v) for k, v in d17.items()},
      len(d17["still_open"]) == 1 and not d17["new"] and not d17["resolved"])
check("17: an explicit key that is not the old label hash is kept as it is",
      fd.key_of(dict(O17, key="hand-chosen-key")) == "hand-chosen-key")

print("Codex second review of the merge (T19)")
# (a) the Harbor Press example: the year complaint mentions the press and the printing, the item to
# confirm is about authorship and uses the same words; shared words must not pair it with the year
HK = "harbor manual"
HY = {"kind": "metadata", "pass": "existence", "sourceKey": HK, "footnote": 4, "field": "year", "label": "[%s] Wrong year: the first printing by Harbor Press is 1998." % HK}
HA = {"kind": "metadata", "pass": "existence", "sourceKey": HK, "footnote": 4, "field": "author", "label": "[%s] Wrong author: Ivy Moss, not Ivy Ross." % HK}
HC = {"kind": "metadata-confirm", "pass": "existence", "sourceKey": HK, "footnote": 4, "field": "author", "label": "[%s] Confirm authorship with Harbor Press using the first printing." % HK}
HW = {"partial": False, "metadata": {"all": True, "checked": [HK]}}
_, _, dh = run_files([HY, HA], [HC], HW)
check("a: Harbor Press: the author confirmation stands for the author finding, never resolves it; the year finding is judged on its own (%s)" % {k: lab(v) for k, v in dh.items() if k != "renumbered"},
      lab(dh["still_open"]) == ["Confirm auth"] and lab(dh["resolved"]) == ["Wrong year: "] and not dh["not_rechecked"])
_, _, dh0 = run_files([dict(HY, field=None), dict(HA, field=None)], [dict(HC, field=None)], HW)
check("a: the same with no fields: nothing pairs, both findings not rechecked, none resolved (%s)" % {k: lab(v) for k, v in dh0.items() if k != "renumbered"},
      sorted(lab(dh0["not_rechecked"])) == ["Wrong author", "Wrong year: "] and not dh0["resolved"] and not dh0["still_open"])
_, _, dh1 = run_files([HY], [dict(HC, field="translator", label="[%s] Confirm translator." % HK)], HW)
check("a: a lone year finding is not taken up by an unrelated translator confirmation (%s)" % {k: lab(v) for k, v in dh1.items() if k != "renumbered"},
      lab(dh1["resolved"]) == ["Wrong year: "] and not dh1["still_open"])
_, _, dh2 = run_files([HY], [dict(HC, field=None, label="[%s] Confirm translator." % HK)], HW)
check("a: and with no field on the confirmation, the year finding is not rechecked rather than taken up (%s)" % {k: lab(v) for k, v in dh2.items() if k != "renumbered"},
      lab(dh2["not_rechecked"]) == ["Wrong year: "] and not dh2["still_open"] and not dh2["resolved"])
# (e) a long 1.6.41 label whose spaces compress: the key 1.6.41 wrote (kind and whole label) is
# recognised, so the identical finding is one finding
LONG = "[Aster on Tides] " + "The      title      page      gives      2018;      " * 8
O17L = {"kind": "metadata", "footnote": 4, "label": LONG}
O17L = dict(O17L, key=old_key(O17L))
check("e: (fixture) the long label's 1.6.41 key differs from the label key cut at 200", O17L["key"] != fd.legacy_key(O17L))
_, _, d17l = run_files([O17L], [dict(N17, label=LONG)], W4M)
check("e: a long 1.6.41 label and the identical finding now: one finding, still open, not new and resolved (%s)" % {k: len(v) for k, v in d17l.items()},
      len(d17l["still_open"]) == 1 and not d17l["new"] and not d17l["resolved"])

print("Codex third review of the merge (T19)")
AK3 = "arbor harbor article"
lp = lambda items: [(i.get("footnote"), i.get("pin")) for i in items]
# 8: a verify-pass finding resolves only on an entry for the same quotation (source, footnote, pin, hash)
A8 = {"kind": "metadata", "pass": "verify", "sourceKey": AK3, "footnote": 1, "pin": "105", "quoteHash": "aaaa1111", "label": "Pin 105 exceeds the last page."}
ENT = lambda **kw: dict({"source": AK3, "footnote": 1, "pin": "105", "quoteHash": "aaaa1111", "judgment": "confirmed"}, **kw)
W8 = lambda *es: {"partial": False, "metadata": {"all": True, "verified": list(es), "occurrences": OCCV(es)}}
_, _, d8 = run_files([A8], [], W8(ENT()))
check("8: the same quotation (source, note, pin, hash) judged again and not reported: resolved (%s)" % lp(d8["resolved"]), lp(d8["resolved"]) == [(1, "105")])
_, _, d8b = run_files([A8], [], W8(ENT(quoteHash="bbbb2222")))
check("8: a replacement quotation at the same note and pin (another hash): not rechecked (%s)" % lp(d8b["not_rechecked"]),
      lp(d8b["not_rechecked"]) == [(1, "105")] and not d8b["resolved"])
_, _, d8c = run_files([{k: v for k, v in A8.items() if k != "pin"}], [], W8(ENT()))
check("8: an earlier finding with no structured pin is never resolved (%s)" % d8c["resolved"], not d8c["resolved"] and len(d8c["not_rechecked"]) == 1)
_, _, d8d = run_files([{k: v for k, v in A8.items() if k != "quoteHash"}], [], W8(ENT()))
check("8: an earlier finding with no quotation hash is never resolved (%s)" % d8d["resolved"], not d8d["resolved"] and len(d8d["not_rechecked"]) == 1)
_, _, d8e = run_files([A8], [], W8({k: v for k, v in ENT().items() if k != "quoteHash"}))
check("8: an entry without a quotation hash resolves nothing", not d8e["resolved"])
_, _, d8f = run_files([A8], [], W8(ENT(pin="804")))
check("8: an entry for another pin at the note resolves nothing", not d8f["resolved"])
check("8: a finding with no pin is not resolved even by an entry with no pin",
      not fd.covered({"metadata": {"verified": [{k: v for k, v in ENT().items() if k != "pin"}]}}, {k: v for k, v in A8.items() if k != "pin"}))
check("8: nor one with no hash by an entry with no hash",
      not fd.covered({"metadata": {"verified": [{k: v for k, v in ENT().items() if k != "quoteHash"}]}}, {k: v for k, v in A8.items() if k != "quoteHash"}))
check("8: the hash compares case-blind (both written by the workflow)", fd.covered(MV([ENT(quoteHash="AAAA1111")]), A8))
# 9: two earlier items that differ only in their pin are both kept; pairing never crosses pins
A9 = {"kind": "metadata", "pass": "verify", "sourceKey": AK3, "footnote": 1, "label": "Pincite falls outside the article"}
P9 = {"partial": True, "footnotes": [1], "metadata": {"all": False, "verified": []}}
_, _, d9 = run_files([dict(A9, pin="105"), dict(A9, pin="804")], [], P9)
check("9: one label at one note, pins 105 and 804, nothing now: both not rechecked (%s)" % lp(d9["not_rechecked"]),
      sorted(lp(d9["not_rechecked"])) == [(1, "105"), (1, "804")])
_, _, d9s = run_files([dict(A9, pin="105"), dict(A9, pin="804")], [dict(A9, pin="804")], P9)
check("9: the 804 item reported again: it stands for the earlier 804, the 105 one is not rechecked (%s / %s)" % (lp(d9s["still_open"]), lp(d9s["not_rechecked"])),
      lp(d9s["still_open"]) == [(1, "804")] and lp(d9s["not_rechecked"]) == [(1, "105")])
B9 = dict(A9, field="pin")
_, _, d9f = run_files([dict(B9, pin="105", label="Pin 105 is past the end")], [dict(B9, pin="804", label="Pin 804 is past the end")], P9)
check("9: pairing by field needs the same pin: the current 804 complaint does not take up the earlier 105 one (%s)" % lp(d9f["not_rechecked"]),
      lp(d9f["not_rechecked"]) == [(1, "105")] and lp(d9f["new"]) == [(1, "804")] and not d9f["still_open"])
_, _, d9r = run_files([dict(B9, pin="105", quoteHash="aaaa1111", label="Pin 105 is past the end")], [dict(B9, pin="804", label="Pin 804 is past the end")],
                      {"partial": False, "footnotes": None, **MV([ENT()], all=False)})
# (seventh review: on a whole-draft run with the occurrence list; a partial run resolves no pin complaint)
check("9: nor does it hold the 105 complaint back: judged again at 105 and not reported, it resolves (%s)" % lp(d9r["resolved"]), lp(d9r["resolved"]) == [(1, "105")])
_, _, d9l = run_files([dict(A9, pin="105")], [dict(A9, pin="804", footnote=3)], dict(P9, footnotes=[1, 3]))
check("9: nor does the same label at another note with another pin (%s)" % lp(d9l["not_rechecked"]), lp(d9l["not_rechecked"]) == [(1, "105")])
_, _, d9q = run_files([dict(A9, pin="105", quoteHash="aaaa"), dict(A9, pin="105", quoteHash="bbbb")], [dict(A9, pin="105", quoteHash="bbbb")], P9)
check("9: two quotations at one pin: the hash decides which one is shown again (%s)" % [i.get("quoteHash") for i in d9q["not_rechecked"]],
      [i.get("quoteHash") for i in d9q["not_rechecked"]] == ["aaaa"])
FQ = {"kind": "form", "footnote": 4, "find": "Fern", "problem": "Italicize Fern", "label": "Italicize Fern"}
PF = {"partial": True, "footnotes": [4, 6], "form": {"all": False}}
_, _, d9p = run_files([dict(FQ, pin="105"), dict(FQ, pin="804")], [dict(FQ, pin="804")], PF)
check("9: any kind: at one place, the current item stands for the earlier one with its pin (%s)" % lp(d9p["not_rechecked"]), lp(d9p["not_rechecked"]) == [(4, "105")])
_, _, d9o = run_files([dict(FQ, pin="105")], [dict(FQ, pin="804", footnote=6)], PF)
check("9: any kind: in file order, never one with another pin (%s / %s)" % (lp(d9o["not_rechecked"]), lp(d9o["new"])),
      lp(d9o["not_rechecked"]) == [(4, "105")] and not d9o["renumbered"])
_, _, d9k = run_files([dict(FQ, severity="low"), dict(FQ, severity="high")], [],{"partial": True, "footnotes": [4], "form": {"all": False}})
check("9: two items alike but for one field are both kept (%s)" % len(d9k["not_rechecked"]), len(d9k["not_rechecked"]) == 2)
# conservation: an earlier item listed twice (one object under two keys) raises in the tests, and
# in use is kept once
dup = dict(FQ, key="k1")
try:
    fd.diff({"k1": [dup], "k2": [dup]}, {}, {}, {"coverage": {"form": {"all": True}}}, {})
    raised = False
except AssertionError:
    raised = True
check("conservation: an earlier item that would be listed twice raises under FINDINGS_DIFF_STRICT", raised)
fd.STRICT = False
try:
    dd = fd.diff({"k1": [dup], "k2": [dup]}, {}, {}, {"coverage": {"form": {"all": True}}}, {})
finally:
    fd.STRICT = True
check("conservation: in use it is listed once (%s)" % {k: len(v) for k, v in dd.items()}, len(dd["resolved"]) + len(dd["not_rechecked"]) == 1)
# 10: no renumbering is inferred: an unchanged draft repeating two complaints, reported at the
# later notes before and the earlier ones now, does not resolve the quotation at unread note 22
IT10 = lambda n: dict(FQ, footnote=n)
CA10 = lambda n: {"kind": "form", "footnote": n, "find": "Act", "problem": "Capitalize Act", "label": "Capitalize Act"}
Q10 = {"kind": "quote", "footnote": 22, "quote": "the harbor closes when the bell rings", "source": "Arbor", "verdict": "mismatch", "label": "n.22"}
C10 = {"partial": True, "footnotes": [4, 5, 6], "form": {"all": False}, "quote": {"all": False, "checked": [{"quote": fd.norm(Q10["quote"])[:160], "source": fd.norm("Arbor")[:80]}]}}
_, _, d10 = run_files([IT10(20), CA10(21), Q10], [IT10(4), CA10(5)], C10)
check("10: two complaints moved alike by -16 infer no renumbering: the quotation at unread note 22 not rechecked (%s)" % {k: len(v) for k, v in d10.items()},
      "quote" in [i["kind"] for i in d10["not_rechecked"]] and not d10["resolved"] and not d10["renumbered"])
# 11: an item to confirm with no field stands for an earlier finding only by the same words
C11 = {"kind": "metadata", "pass": "verify", "sourceKey": AK3, "footnote": 1, "label": "Confirm the last page."}
_, _, d11 = run_files([C11], [dict(C11, kind="metadata-confirm")], P9)
check("11: a fieldless confirmation with the finding's own words at its place shows it, still open", len(d11["still_open"]) == 1 and not d11["not_rechecked"])
_, _, d11b = run_files([C11], [dict(C11, kind="metadata-confirm", label="Could not see the back matter.")], P9)
check("11: one in other words stands for nothing: the finding is not rechecked", not d11b["still_open"] and len(d11b["not_rechecked"]) == 1)

print("an earlier finding whose text is gone from the draft is dropped (2026-12-11)")
import zipfile  # noqa: E402

DRAFT1 = """Body text opens here.[^1] The court said "the limitations period does not begin to run until the plaintiff discovers the injury."[^2] Courts have uniformly rejected the discovery rule in admiralty cases.[^3] Another sentence closes it.[^4] A last one.[^5]

[^1]: See Knowlton v. Moore, 178 U.S. 41, 45 (1900).
[^2]: Smith v. Jones, 123 F.3d 456, 460 (9th Cir. 1997).
[^3]: Avery Cole, A Synthetic Title, 12 Example L. Rev. 100 (1990); Robin Hart, Another Title, 34 Other L.J. 7 (1991) (passim).
[^4]: Ferris v. Tanager, 903 U.S. 95 (2001).
[^5]: Tanager, supra note 2.
"""
KN = {"kind": "form", "footnote": 1, "find": "See Knowlton v. Moore, 178 U.S. 41", "problem": "signal not italic", "label": "signal not italic"}
QS = {"kind": "quote", "footnote": 2, "quote": "the limitations period does not begin to run until the plaintiff discovers the injury",
      "source": "Smith v. Jones, 123 F.3d 456 (9th Cir. 1997)", "verdict": "mismatch", "label": "mismatch"}
EF = {"kind": "existence", "cite": "903 U.S. 95", "label": "unconfirmed: 903 U.S. 95"}
MC = {"kind": "metadata", "pass": "existence", "sourceKey": "12 example l rev 100", "footnote": 3, "field": "year",
      "find": "Avery Cole, A Synthetic Title, 12 Example L. Rev. 100", "label": "[12 example l rev 100] Year should be 1991."}
SU = {"kind": "support", "footnote": 3, "verdict": "not_supported", "source": "Robin Hart, Another Title, 34 Other L.J. 7",
      "claim": "Courts have uniformly rejected the discovery rule in admiralty cases.", "label": "not supported"}
GEN = {"kind": "form", "footnote": 4, "find": "Id. at 5", "problem": "Id. after a string cite", "label": "Id."}
SP = {"kind": "supra", "footnote": 4, "claims": "Tanager", "supraNote": 2, "label": "supra"}
PARTIAL_D = {"partial": True, "footnotes": [9], "form": {"all": False}, "supra": {"all": False}, "existence": {"all": False, "checked": []},
             "quote": {"all": False, "checked": []}, "metadata": {"all": False, "checked": []}, "secondary": {"all": False, "checked": []}}
sha = lambda b: hashlib.sha256(b).hexdigest()


def drop_files(prev_items, cur_items, draft, coverage=PARTIAL_D, name="draft.md", cur_sha=None, prev_sha="0" * 64, support=None):
    """Write the two findings files and the draft (text or bytes); give the current file the draft's
    own SHA-256 unless told otherwise (cur_sha "" leaves it out)."""
    dp = os.path.join(tmp, name)
    data = draft.encode("utf-8") if isinstance(draft, str) else draft
    with open(dp, "wb") as f:
        f.write(data)
    pp, cp = os.path.join(tmp, "prev_d.json"), os.path.join(tmp, "cur_d.json")
    pobj = {"date": "2026-12-01", "items": prev_items}
    if prev_sha:
        pobj["snapshotSha256"] = prev_sha
    json.dump(pobj, open(pp, "w", encoding="utf-8"))
    cobj = {"date": "2026-12-11", "items": cur_items, "coverage": coverage}
    if support is not None:
        cobj["support"] = support
    if cur_sha != "":
        cobj["snapshotSha256"] = sha(data) if cur_sha is None else cur_sha
    json.dump(cobj, open(cp, "w", encoding="utf-8"))
    return pp, cp, dp


def drop_run(prev_items, cur_items, draft, **kw):
    pp, cp, dp = drop_files(prev_items, cur_items, draft, **kw)
    pm_, p_ = fd.load(pp)
    conf = {}
    cm_, c_ = fd.load(cp, conf)
    return pm_, cm_, fd.diff(p_, c_, pm_, cm_, conf, draft=fd.read_draft(dp, cm_, pm_))


kinds_of = lambda xs: sorted(i["kind"] for i in xs)
ALL7 = [KN, QS, EF, MC, SU, GEN, SP]
_, _, d0 = drop_run(ALL7, [], DRAFT1)
check("gone: nothing is dropped from an unchanged text, every finding stays not rechecked (%s)" % d0.get("drop_check"),
      d0["dropped_gone"] == [] and len(d0["not_rechecked"]) == 7)

# 1. a deleted citation: footnote 1 loses the Knowlton cite; footnote 4's cite (and the supra) go too
DEL_CITE = DRAFT1.replace("See Knowlton v. Moore, 178 U.S. 41, 45 (1900).", "See generally the record below.").replace(
    "Ferris v. Tanager, 903 U.S. 95 (2001).", "Some later commentary agrees.")
_, _, d1 = drop_run(ALL7, [], DEL_CITE)
check("gone: a deleted citation is dropped, form and existence findings alike (%s)" % kinds_of(d1["dropped_gone"]),
      kinds_of(d1["dropped_gone"]) == ["existence", "form"] and KN["find"] in [i.get("find") for i in d1["dropped_gone"]])
check("gone: a dropped finding is not also not rechecked; the rest stay not rechecked",
      kinds_of(d1["not_rechecked"]) == ["form", "metadata", "quote", "support", "supra"] and not d1["resolved"])
# 2. a deleted footnote: footnote 2 (the quotation's cite) is removed with the quotation itself
DEL_NOTE = DRAFT1.replace(' The court said "the limitations period does not begin to run until the plaintiff discovers the injury."[^2]', "").replace(
    "[^2]: Smith v. Jones, 123 F.3d 456, 460 (9th Cir. 1997).\n", "")
_, _, d2 = drop_run(ALL7, [], DEL_NOTE)
check("gone: a deleted footnote with its quotation: the quotation finding is dropped (%s)" % kinds_of(d2["dropped_gone"]),
      kinds_of(d2["dropped_gone"]) == ["quote"])
DEL_NOTE4 = DRAFT1.replace(" Another sentence closes it.[^4]", "").replace("[^4]: Ferris v. Tanager, 903 U.S. 95 (2001).\n", "")
_, _, d2b = drop_run(ALL7, [], DEL_NOTE4)
check("gone: a deleted footnote holding a citation: its existence finding is dropped (%s)" % kinds_of(d2b["dropped_gone"]),
      kinds_of(d2b["dropped_gone"]) == ["existence"])
# 3. the sentence reworded, the citation still there: not dropped
REWORD = DRAFT1.replace("the limitations period does not begin to run until the plaintiff discovers the injury", "limitations start on discovery")
_, _, d3 = drop_run(ALL7, [], REWORD)
check("not gone: the quotation reworded but its citation still in the draft: not dropped (%s)" % kinds_of(d3["dropped_gone"]),
      d3["dropped_gone"] == [] and QS["quote"] in [i.get("quote") for i in d3["not_rechecked"]])
REWORD_SHORT = DRAFT1.replace("Smith v. Jones, 123 F.3d 456, 460 (9th Cir. 1997).", "Smith, 123 F.3d at 460.").replace(
    "the limitations period does not begin to run until the plaintiff discovers the injury", "limitations start on discovery")
_, _, d3s = drop_run(ALL7, [], REWORD_SHORT)
check("not gone: the quotation reworded and only a short form of its citation left: not dropped", d3s["dropped_gone"] == [])
REWORD_PART = DRAFT1.replace("Smith v. Jones, 123 F.3d 456, 460 (9th Cir. 1997).", "Something else entirely.").replace(
    "does not begin to run until the plaintiff", "does not start until the plaintiff")
_, _, d3p = drop_run(ALL7, [], REWORD_PART)
check("not gone: the citation removed but most of the quoted words still in the draft: not dropped", d3p["dropped_gone"] == [])
CLAIM_GONE = DRAFT1.replace("Courts have uniformly rejected the discovery rule in admiralty cases.", "The point is contested.")
_, _, d3c = drop_run(ALL7, [], CLAIM_GONE)
check("not gone: a support finding whose sentence was rewritten but whose source is still cited: not dropped", d3c["dropped_gone"] == [])
SUP_GONE = CLAIM_GONE.replace("; Robin Hart, Another Title, 34 Other L.J. 7 (1991) (passim)", "")
_, _, d3d = drop_run(ALL7, [], SUP_GONE)
check("gone: a support finding whose sentence and source are both gone: dropped (%s)" % kinds_of(d3d["dropped_gone"]),
      kinds_of(d3d["dropped_gone"]) == ["support"])
# 4. the citation moved to another footnote: not dropped
MOVED = DRAFT1.replace("See Knowlton v. Moore, 178 U.S. 41, 45 (1900).", "See generally the record below.").replace(
    "Ferris v. Tanager, 903 U.S. 95 (2001).", "Ferris v. Tanager, 903 U.S. 95 (2001); see Knowlton v. Moore, 178 U.S. 41, 45 (1900).")
_, _, d4 = drop_run(ALL7, [], MOVED)
check("not gone: a citation moved to another footnote is not dropped (%s)" % kinds_of(d4["dropped_gone"]), d4["dropped_gone"] == [])
MOVED_REWORD = MOVED.replace("see Knowlton v. Moore, 178 U.S. 41, 45 (1900)", "Knowlton, 178 U.S. at 45")
_, _, d4b = drop_run(ALL7, [], MOVED_REWORD)
check("not gone: moved and shortened to a short form ('Knowlton, 178 U.S. at 45'): not dropped", d4b["dropped_gone"] == [])
# metadata: the source is what must be gone
META_GONE = DRAFT1.replace("Avery Cole, A Synthetic Title, 12 Example L. Rev. 100 (1990); ", "")
_, _, d4m = drop_run(ALL7, [], META_GONE)
check("gone: a metadata finding whose source is no longer cited is dropped (%s)" % kinds_of(d4m["dropped_gone"]),
      kinds_of(d4m["dropped_gone"]) == ["metadata"])
META_SHORT = META_GONE.replace("Ferris v. Tanager, 903 U.S. 95 (2001).", "Ferris v. Tanager, 903 U.S. 95 (2001); Cole, supra note 3, at 12 Example L. Rev. at 104.")
_, _, d4n = drop_run(ALL7, [], META_SHORT)
check("not gone: the source's full cite deleted but a short form of it left: the metadata finding is not dropped", d4n["dropped_gone"] == [])
VER_GONE = {"kind": "metadata", "pass": "verify", "sourceKey": "12 example l rev 100", "footnote": 3, "pin": "205", "quoteHash": "aaaa",
            "find": "Cole, Synthetic Title at 205", "label": "Pin 205 is past the end."}
_, _, d4v = drop_run([VER_GONE], [], DRAFT1)
check("not gone: a verify-pass metadata finding whose find-string is gone but whose source is still cited: not dropped", d4v["dropped_gone"] == [])
LEG_META = {"kind": "metadata", "label": "The draft gives volume 12; the record shows volume 13 and first page 101."}
ODD = {"kind": "some-new-kind", "label": "[knowlton v moore 178 us 41] Knowlton v. Moore was misread entirely by this draft"}
_, _, d4l = drop_run([LEG_META, ODD], [], DEL_CITE)
check("refuse: a legacy metadata finding with no source and a kind the rule does not know are never dropped", d4l["dropped_gone"] == [] and len(d4l["not_rechecked"]) == 2)
QBOOK = dict(QS, source="Robin Hart, The Book of Tides (2d ed. 1990)", quote="nothing in the tides ever repeats the same way twice over")
_, _, d4q = drop_run([QBOOK], [], DRAFT1)
check("refuse: a quotation finding whose source gives no reporter citation to look for is not dropped", d4q["dropped_gone"] == [])
# the supra finding
_, _, d4s = drop_run([SP], [], DRAFT1)
check("not gone: a supra finding whose 'Tanager, supra note 2' is still there: not dropped", d4s["dropped_gone"] == [])
_, _, d4t = drop_run([SP], [], DRAFT1.replace(" A last one.[^5]", "").replace("[^5]: Tanager, supra note 2.\n", ""))
check("gone: a supra finding whose 'Tanager, supra note 2' is gone: dropped", len(d4t["dropped_gone"]) == 1)
# 5. short or generic locating text
SHORTS = [GEN, dict(KN, find="See id."), dict(KN, find="supra note 4"), dict(EF, cite=""), dict(KN, find=""),
          dict(KN, find="Roe v. Wade"), dict(KN, find="Id., supra note 1234"), dict(SP, claims="See also")]
_, _, d5 = drop_run(SHORTS, [], DEL_CITE)
check("refuse: short or generic locating text ('Id. at 5', 'See id.', 'supra note 4', empty, 'Roe v. Wade', 'Id., supra note 1234', 'See also, supra') drops nothing (%s)"
      % [i.get("find") or i.get("claims") for i in d5.get("dropped_gone", [])], d5["dropped_gone"] == [] and len(d5["not_rechecked"]) == len(SHORTS))
_, _, d5g = drop_run([dict(QS, quote="the waters of the bay are held in the trust of the state forever", source="Bay Co. v. Shore, 77 U.S. 12")], [],
                     DRAFT1 + "\nThe land lay in the trust of no one.\n")
check("gone: four words with one of substance ('in the trust of') elsewhere in the draft do not keep a finding", len(d5g["dropped_gone"]) == 1)
MKEY = {"kind": "metadata", "pass": "existence", "sourceKey": "12 example l rev 100", "footnote": 3, "label": "[12 example l rev 100] Year."}
_, _, d5k = drop_run([MKEY], [], META_GONE.replace("Ferris v. Tanager, 903 U.S. 95 (2001).", "Ferris v. Tanager, 903 U.S. 95 (2001); 12 Example L. Rev. at 104."))
check("not gone: a source key's short form ('12 Example L. Rev. at 104') keeps a metadata finding with no find-string", d5k["dropped_gone"] == [])
MKEY2 = dict(MKEY, sourceKey="34 yale lj 7", label="[34 yale lj 7] Year.")
_, _, d5y = drop_run([MKEY2], [], DRAFT1.replace("34 Other L.J. 7 (1991) (passim)", "34 Yale L.J. at 9"))
_, _, d5z = drop_run([MKEY2], [], DRAFT1)
check("short form of a lower-case source key ('34 yale lj 7' / '34 Yale L.J. at 9'): not dropped; with no trace of it, dropped",
      d5y["dropped_gone"] == [] and len(d5z["dropped_gone"]) == 1)
_, _, d5f = drop_run([MC], [], META_GONE.replace("Ferris v. Tanager, 903 U.S. 95 (2001).", "Ferris v. Tanager, 903 U.S. 95 (2001); Avery Cole, A Synthetic Title (forthcoming 2027)."))
check("not gone: the source key gone but the find-string's words still cited: the metadata finding is not dropped", d5f["dropped_gone"] == [])
# 6. the new run reports the finding again: still open, never dropped
_, _, d6 = drop_run([EF], [EF], DEL_CITE)
check("reported again: a finding the new run reports again is still open, not dropped, even with its cite gone",
      len(d6["still_open"]) == 1 and not d6["dropped_gone"] and not d6["not_rechecked"])
_, _, d6b = drop_run([dict(EF, severity="low"), dict(EF, severity="high")], [dict(EF, severity="low")], DEL_CITE)
check("reported again: an earlier item of a key the new run still reports is never dropped, even with its cite gone",
      len(d6b["still_open"]) == 1 and len(d6b["not_rechecked"]) == 1 and not d6b["dropped_gone"])
# 7. a draft that cannot be trusted drops nothing
_, _, d7 = drop_run(ALL7, [], DEL_CITE, cur_sha="f" * 64)
check("refuse: a draft that is not the one the run checked (SHA-256 differs) drops nothing (%s)" % d7["drop_check"],
      d7["dropped_gone"] == [] and len(d7["not_rechecked"]) == 7 and "SHA-256" in d7["drop_check"]["reason"])
_, _, d7b = drop_run(ALL7, [], DEL_CITE, cur_sha="")
check("refuse: a current file without the draft's SHA-256 drops nothing", d7b["dropped_gone"] == [] and "gives no draft SHA-256" in d7b["drop_check"]["reason"])
_, _, d7c = drop_run(ALL7, [], DEL_CITE, prev_sha=sha(DEL_CITE.encode("utf-8")))
check("refuse: a draft unchanged since the previous report drops nothing", d7c["dropped_gone"] == [] and "unchanged" in d7c["drop_check"]["reason"])
_, _, d7d = drop_run(ALL7, [], b"PK\x03\x04 not really a zip archive", name="draft.docx")
check("refuse: an unreadable .docx (with the matching hash) drops nothing (%s)" % d7d["drop_check"], d7d["dropped_gone"] == [] and d7d["drop_check"]["reason"])
pm7, cm7, _ = drop_run(ALL7, [], DEL_CITE)
dmissing = fd.diff(*[fd.load(p)[1] for p in (os.path.join(tmp, "prev_d.json"), os.path.join(tmp, "cur_d.json"))], pm7, cm7, {},
                   draft=fd.read_draft(os.path.join(tmp, "no such draft.md"), cm7, pm7))
check("refuse: a draft that cannot be opened drops nothing", dmissing["dropped_gone"] == [] and len(dmissing["not_rechecked"]) == 7)
_, _, d7e = drop_run(ALL7, [], "   \n", cur_sha=None)
check("refuse: an empty draft drops nothing", d7e["dropped_gone"] == [])
_, _, d7f = drop_run(ALL7, [], DEL_CITE.encode("utf-8"), name="draft.pdf")
check("refuse: a draft in a format the script does not read drops nothing", d7f["dropped_gone"] == [])
_, _, d7g = drop_run(ALL7, [dict(GEN, find="Brown v. Board of Education, 347 U.S. 483", footnote=12)], DEL_CITE)
check("refuse: the draft lacks text the current run itself reported (a truncated or other draft): nothing dropped (%s)" % d7g["drop_check"],
      d7g["dropped_gone"] == [] and "current run" in d7g["drop_check"]["reason"])
_, _, d7h = drop_run(ALL7, [dict(GEN, find="Ferris v. Tanager, 903 U.S. 95", footnote=4)], DEL_NOTE)
check("the current run's own text is in the draft: the check goes ahead (%s)" % kinds_of(d7h["dropped_gone"]), kinds_of(d7h["dropped_gone"]) == ["quote"])
# a partial run still reads the whole draft (the snapshot it hashed), so a gone finding is dropped
_, _, d7p = drop_run(ALL7, [], DEL_CITE, coverage=dict(PARTIAL_D, footnotes=[2]))
check("a partial run with the whole snapshot: gone findings are dropped as on a whole-draft run", kinds_of(d7p["dropped_gone"]) == ["existence", "form"])
# resolved stays resolved: a whole-draft run that checked the cite again resolves the deleted
# Ferris existence finding. (seventh review) A form finding whose text is gone is no longer
# resolved by a whole-draft form pass (the pass cannot have read text that is not there): dropped.
_, _, d7r = drop_run([EF], [], DEL_CITE, coverage={"partial": False, "existence": {"all": True, "checked": ["903 U.S. 95"]}})
check("a finding the run resolves is resolved, not dropped", len(d7r["resolved"]) == 1 and not d7r["dropped_gone"])
_, _, d7r = drop_run([KN], [], DEL_CITE, coverage={"partial": False, "form": {"all": True}})
check("a form finding whose text is gone, whole-draft form pass: dropped, not resolved (seventh review)", len(d7r["dropped_gone"]) == 1 and not d7r["resolved"])
# 8. a .docx draft: footnotes, a tracked deletion, a non-breaking hyphen
WNS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def docx_bytes(body_runs, notes):
    import io
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", '<w:document %s><w:body><w:p>%s</w:p></w:body></w:document>' % (WNS, body_runs))
        z.writestr("word/footnotes.xml", '<w:footnotes %s>%s</w:footnotes>' % (WNS, "".join(
            '<w:footnote w:id="%d"><w:p>%s</w:p></w:footnote>' % (i + 1, n) for i, n in enumerate(notes))))
    return buf.getvalue()


R = lambda t: '<w:r><w:t xml:space="preserve">%s</w:t></w:r>' % t
REF = lambda i: '<w:r><w:footnoteReference w:id="%d"/></w:r>' % i
BODY = R("Body text opens here.") + REF(1) + R(" Another sentence closes it.") + REF(2)
DX1 = docx_bytes(BODY, [R("See Knowlton v. Moore, 178 U.S. 41, 45 (1900)."), R("Ferris v. Tanager, 903 U.S. 95 (2001).")])
_, _, dx0 = drop_run([KN, EF], [], DX1, name="snapshot.docx")
check("docx: both citations in the footnotes: nothing dropped (%s)" % dx0["drop_check"], dx0["dropped_gone"] == [] and dx0["drop_check"]["ran"])
DX2 = docx_bytes(BODY, [R("See generally the record below."), R("Ferris v. Tanager, 903 U.S. 95 (2001).")])
_, _, dx1 = drop_run([KN, EF], [], DX2, name="snapshot.docx")
check("docx: the Knowlton cite deleted from its footnote: dropped (%s)" % kinds_of(dx1["dropped_gone"]), kinds_of(dx1["dropped_gone"]) == ["form"])
DX3 = docx_bytes(BODY, [R("See generally ") + '<w:del><w:r><w:delText>Knowlton v. Moore, 178 U.S. 41, 45 (1900)</w:delText></w:r></w:del>',
                        R("Ferris v. Tanager, 903 U.S. 95 (2001).")])
_, _, dx3 = drop_run([dict(KN, find="Knowlton v. Moore, 178 U.S. 41")], [], DX3, name="snapshot.docx")
check("docx: a citation only in a tracked deletion (not yet accepted) is not gone", dx3["dropped_gone"] == [])
DX4 = docx_bytes(BODY, [R("See Knowlton v. Moore, 178 U.S. 41, 45 (1900) (the non") + '<w:r><w:noBreakHyphen/></w:r>' + R("delegation point)."),
                        R("Ferris v. Tanager, 903 U.S. 95 (2001).")])
_, _, dx4 = drop_run([dict(KN, find="Knowlton v. Moore, 178 U.S. 41, 45 (1900) (the non-delegation point)")], [], DX4, name="snapshot.docx")
check("docx: a non-breaking hyphen does not hide the text", dx4["dropped_gone"] == [])
# 9. conservation: every earlier item in exactly one list, the dropped list included
for name_, dd_ in (("deleted cite", d1), ("deleted note", d2), ("metadata gone", d4m), ("docx", dx1)):
    total = sum(len(dd_[k]) for k in ("resolved", "not_rechecked", "dropped_gone")) + len(dd_["still_open"])
    check("conservation (%s): %d earlier items, %d placed" % (name_, 7 if name_ != "docx" else 2, total), total == (7 if name_ != "docx" else 2))
try:
    bad = dict(KN, key="k1")
    fd.diff({"k1": [bad], "k2": [bad]}, {}, {}, {"coverage": PARTIAL_D}, {}, draft={"text": "nothing here", "reason": None})
    raised = False
except AssertionError:
    raised = True
check("conservation: an earlier item listed twice still raises with the drop check on", raised)
# 10. the outputs
pp, cp, dp = drop_files(ALL7, [], DEL_CITE)
OLD_KEYS = ["counts", "new", "still_open", "resolved", "not_rechecked", "renumbered"]
OLD_COUNTS = ["new", "still_open", "resolved", "not_rechecked", "renumbered"]
run_cli = lambda *a: subprocess.run([sys.executable, os.path.join(HERE, "findings_diff.py"), *a], capture_output=True, text=True, encoding="utf-8")
j0 = run_cli(pp, cp, "--json")
check("cli: without --draft the JSON keys are exactly as before", j0.returncode == 0 and list(json.loads(j0.stdout)) == OLD_KEYS
      and list(json.loads(j0.stdout)["counts"]) == OLD_COUNTS and len(json.loads(j0.stdout)["not_rechecked"]) == 7)
m0 = run_cli(pp, cp)
check("cli: without --draft the Markdown says nothing about dropping", m0.returncode == 0 and "dropped" not in m0.stdout.lower())
j1 = run_cli(pp, cp, "--json", "--draft", dp)
o1 = json.loads(j1.stdout) if j1.returncode == 0 else {}
check("cli: with --draft every existing key is kept and dropped_gone and drop_check follow (%s)" % list(o1),
      list(o1) == OLD_KEYS + ["dropped_gone", "drop_check"] and list(o1["counts"]) == OLD_COUNTS + ["dropped_gone"])
check("cli: --json lists the dropped findings and leaves them out of not_rechecked (%s)" % o1.get("counts"),
      o1["counts"]["dropped_gone"] == 2 and kinds_of(o1["dropped_gone"]) == ["existence", "form"] and o1["counts"]["not_rechecked"] == 5
      and all(i.get("kind") for i in o1["not_rechecked"]))
j2 = run_cli(pp, cp, "--json", "--draft=" + dp)
check("cli: --draft=<path> works the same", j2.returncode == 0 and json.loads(j2.stdout)["counts"] == o1["counts"])
m1 = run_cli(pp, cp, "--draft", dp)
check("cli: the Markdown has one line giving the count and why, and lists them (%s)" % [l for l in m1.stdout.splitlines() if "dropped" in l.lower()],
      m1.returncode == 0 and m1.stdout.startswith("## Since the last report\n")
      and "2 earlier finding(s) were dropped because the text they were about is no longer in the draft" in m1.stdout
      and "### Dropped (text no longer in the draft)" in m1.stdout and "[existence]" in m1.stdout.split("### Dropped", 1)[1]
      and "5 finding(s) from the last report were NOT rechecked" in m1.stdout)
pp2, cp2, dp2 = drop_files(ALL7, [], DEL_CITE, cur_sha="f" * 64)
m2 = run_cli(pp2, cp2, "--draft", dp2)
check("cli: a refused check leaves the Markdown as without --draft and says why on stderr (%s)" % m2.stderr.strip()[:80],
      m2.returncode == 0 and m2.stdout == run_cli(pp2, cp2).stdout and "SHA-256" in m2.stderr)
pp, cp, dp = drop_files(ALL7, [], DEL_CITE)
m3 = run_cli(pp, cp, "--draft")
check("cli: --draft with no path still compares, and drops nothing", m3.returncode == 0 and m3.stdout == m0.stdout and "no draft path" in m3.stderr)
# the carry: the app carries only not_rechecked, so a dropped finding is not carried
carried_d = [{k: v for k, v in i.items() if k != "key"} for i in o1["not_rechecked"]]
check("carry: what the app would carry holds no dropped finding", not any(i.get("find") == KN["find"] or i.get("cite") == EF["cite"] for i in carried_d))

print("Codex fourth review of the plugin fixes (2026-12-12)")


def run_cov(prev_items, cur_items, cur_cov, prev_cov=None, draft=None):
    """run_files, with the earlier file's coverage too (the footnote-independent rule reads both)."""
    pp, cp = os.path.join(tmp, "prev_4.json"), os.path.join(tmp, "cur_4.json")
    pobj = {"date": "2026-12-11", "items": prev_items, "snapshotSha256": "0" * 64}
    if prev_cov is not None:
        pobj["coverage"] = prev_cov
    json.dump(pobj, open(pp, "w", encoding="utf-8"))
    cobj = {"date": "2026-12-12", "items": cur_items, "coverage": cur_cov}
    dr = None
    if draft is not None:
        dp = os.path.join(tmp, "draft_4.md")
        open(dp, "wb").write(draft.encode("utf-8"))
        cobj["snapshotSha256"] = sha(draft.encode("utf-8"))
    json.dump(cobj, open(cp, "w", encoding="utf-8"))
    pm_, p_ = fd.load(pp)
    conf = {}
    cm_, c_ = fd.load(cp, conf)
    if draft is not None:
        dr = fd.read_draft(dp, cm_, pm_)
    return fd.diff(p_, c_, pm_, cm_, conf, draft=dr)


AR = "arbor harbor article"
HH, HF = "1a2b3c4d5e6f", "9f8e7d6c5b4a"     # the harbor and ferry quotations' hashes
# (fifth review) an entry carries its judgment, and a file its occurrence list (here, by default,
# the entries' own places: each entry is the one occurrence of its quotation at its note)
ENT4 = lambda n, pin="105", qh=HH, src=AR: {"source": src, "footnote": n, "pin": pin, "quoteHash": qh, "judgment": "confirmed"}
OCC4 = lambda es: [{k: e[k] for k in ("source", "footnote", "pin", "quoteHash")} for e in es]
WV = lambda *es: {"partial": False, "quote": {"all": True, "checked": []}, "metadata": {"all": True, "checked": [], "verified": list(es), "occurrences": OCC4(es)}}
PV = lambda *es: {"partial": False, "metadata": {"all": True, "checked": [], "verified": list(es), "occurrences": OCC4(es)}}
PINM = {"kind": "metadata", "pass": "verify", "sourceKey": AR, "footnote": 1, "pin": "105", "quoteHash": HH, "field": "pin",
        "label": "The quotation is not at page 105. [source: https://journal.example/arbor]"}
PINQ = {"kind": "quote", "footnote": 1, "verdict": "pincite_off", "quote": "the harbor closes when the bell rings at dusk.",
        "source": "Avery Arbor, Harbor Law, 12 Example L. Rev. 100", "sourceKey": AR, "pin": "105", "quoteHash": HH,
        "label": "pincite_off: the harbor closes"}
cnt = lambda d: {k: len(v) for k, v in d.items() if k != "drop_check"}

# 3. one rule for a pin complaint, whichever list it is in: a pincite_off quotation finding is
# resolved by the same evidence as the verify-pass metadata finding on the same source and pin,
# never by whole-draft quotation coverage
d3n = run_cov([PINQ, PINM], [], WV())
check("4th/3: the pin judged unverifiable (no entry), quote.all true: both pin complaints not rechecked, neither resolved (%s)" % cnt(d3n),
      sorted(i["kind"] for i in d3n["not_rechecked"]) == ["metadata", "quote"] and not d3n["resolved"])
d3y = run_cov([PINQ, PINM], [], WV(ENT4(1)))
check("4th/3: the same quotation's pin judged again at its note: both resolved (%s)" % cnt(d3y),
      sorted(i["kind"] for i in d3y["resolved"]) == ["metadata", "quote"] and not d3y["not_rechecked"])
for name, cov in (("quote.checked holds its words", {"partial": False, "quote": {"all": False, "checked": [{"quote": fd.norm(PINQ["quote"])[:160], "source": fd.norm(PINQ["source"])[:80]}]}, "metadata": {"verified": []}}),
                  ("another pin judged", WV(ENT4(1, pin="107"))), ("another quotation judged", WV(ENT4(1, qh=HF))), ("another note judged", WV(ENT4(3)))):
    dx = run_cov([PINQ], [], cov)
    check("4th/3: a pincite_off quotation finding, %s: not rechecked (%s)" % (name, cnt(dx)), len(dx["not_rechecked"]) == 1 and not dx["resolved"])
OLDQ = {k: v for k, v in PINQ.items() if k not in ("sourceKey", "pin", "quoteHash")}
d3o = run_cov([OLDQ], [], WV(ENT4(1)))
check("4th/3: an older pincite_off finding without source key, pin or hash is never resolved, even on a complete run (%s)" % cnt(d3o),
      len(d3o["not_rechecked"]) == 1 and not d3o["resolved"])
MISQ = dict(OLDQ, verdict="mismatch")
# (seventh review: the quotation coverage's checked list, not `all`)
WVQ = dict(WV(), quote={"all": True, "checked": [{"quote": fd.norm(MISQ["quote"])[:160].strip(), "source": fd.norm(MISQ["source"])[:80].strip()}]})
check("4th/3: a mismatch quotation finding still follows the quotation coverage", len(run_cov([MISQ], [], WVQ)["resolved"]) == 1
      and len(run_cov([MISQ], [], WV())["not_rechecked"]) == 1)
check("4th/3: covered() says the same for both kinds", fd.covered(WV(ENT4(1)), PINQ) and fd.covered(WV(ENT4(1)), PINM)
      and not fd.covered(WV(), PINQ) and not fd.covered(WV(), PINM))

# 4. pins keep their punctuation: a list is not a range, a decimal is not a dash
R106 = dict(PINM, pin="105–107")
check("4th/4: a check of pages '105, 107' does not cover a complaint about '105–107'", not fd.covered(PV(ENT4(1, pin="105, 107")), R106))
check("4th/4: nor '105 107' / '105.107'", not fd.covered(PV(ENT4(1, pin="105 107")), R106) and not fd.covered(PV(ENT4(1, pin="105.107")), R106))
check("4th/4: the same range written with a hyphen or spaced dash is the same pin",
      fd.covered(PV(ENT4(1, pin="105-107")), R106) and fd.covered(PV(ENT4(1, pin="105 – 107")), R106) and fd.covered(PV(ENT4(1, pin="105–107")), R106))
d4p = run_cov([dict(PINM, pin="105–107")], [dict(PINM, pin="105, 107")], PV())
check("4th/4: an item at '105, 107' does not stand for the earlier '105–107' (%s)" % cnt(d4p), len(d4p["new"]) == 1 and len(d4p["not_rechecked"]) == 1)

# 5. the legacy-label fallback keeps pin and hash agreement; each earlier item its own outcome
LBL = "Pincite exceeds the final page."
LEG5 = {"kind": "metadata", "footnote": 1, "pin": "105", "quoteHash": "aaaa", "label": LBL}
CUR5 = {"kind": "metadata", "pass": "verify", "sourceKey": AR, "footnote": 20, "pin": "804", "quoteHash": "bbbb", "label": LBL}
d5l = run_cov([LEG5], [CUR5], PV())
check("4th/5: legacy item at 105/aaaa and current 804/bbbb with one label: earlier not rechecked, current new, no move (%s)" % cnt(d5l),
      [i.get("pin") for i in d5l["not_rechecked"]] == ["105"] and [i.get("pin") for i in d5l["new"]] == ["804"]
      and not d5l["still_open"] and not d5l["renumbered"])
d5s = run_cov([LEG5], [dict(CUR5, footnote=1, pin="105", quoteHash="aaaa")], PV())
check("4th/5: with the same pin and hash the legacy match still holds (%s)" % cnt(d5s), len(d5s["still_open"]) == 1 and not d5s["new"])
d5h = run_cov([LEG5], [dict(CUR5, footnote=1, pin="105")], PV())
check("4th/5: the same pin but another hash: no legacy match (%s)" % cnt(d5h), len(d5h["new"]) == 1 and len(d5h["not_rechecked"]) == 1)
d5c = run_cov([LEG5], [dict(CUR5, kind="metadata-confirm")], PV())
check("4th/5: nor with an item to confirm at another pin (%s)" % cnt(d5c), not d5c["still_open"] and len(d5c["not_rechecked"]) == 1)
# the conservation check is not satisfied by a wrong pairing: break the pairing rule and it raises
real_agree = fd.pins_agree
fd.pins_agree = lambda p, c: True
try:
    # (fifth review: at the same footnote, so the footnote rule does not refuse the pair first and
    # only the conservation check stands between a broken pins_agree and a wrong pair)
    try:
        run_cov([LEG5], [dict(CUR5, footnote=1)], PV())
        raised5 = False
    except AssertionError:
        raised5 = True
    fd.STRICT = False
    try:
        d5w = run_cov([LEG5], [dict(CUR5, footnote=1)], PV())
    finally:
        fd.STRICT = True
finally:
    fd.pins_agree = real_agree
fd.pins_agree = lambda p, c: True
try:
    try:
        run_cov([dict(LEG5, quoteHash="aaaa")], [dict(CUR5, footnote=1, pin="105", quoteHash="bbbb")], PV())
        raised5h = False
    except AssertionError:
        raised5h = True
finally:
    fd.pins_agree = real_agree
check("4th/5: so does a pairing of one pin with two different quotation hashes", raised5h)
check("4th/5: a pairing of two different pins fails the conservation check under STRICT", raised5)
check("4th/5: in use, the wrongly paired earlier item is not rechecked and the current one new (%s)" % cnt(d5w),
      [i.get("pin") for i in d5w["not_rechecked"]] == ["105"] and [i.get("pin") for i in d5w["new"]] == ["804"] and not d5w["still_open"] and not d5w["renumbered"])

# 6. a current complaint that pairs with no earlier one is new, though its key was there before
d6n = run_cov([dict(PINM, pin="105", field=None, label="Pin 105 past the end.")], [dict(PINM, pin="804", quoteHash=HF, field=None, label="Pin 804 past the end.")], PV())
check("4th/6: Arbor 105 before, Arbor 804 now: 804 is new, 105 not rechecked, nothing still open (%s)" % cnt(d6n),
      [i["pin"] for i in d6n["new"]] == ["804"] and [i["pin"] for i in d6n["not_rechecked"]] == ["105"] and not d6n["still_open"])
d6q = run_cov([QD], [QD, dict(QD, footnote=9)], WHOLE)
check("4th/6: any kind: a second occurrence of a reported quotation complaint is new (%s)" % cnt(d6q),
      [i["footnote"] for i in d6q["still_open"]] == [3] and [i["footnote"] for i in d6q["new"]] == [9])

# 7. an inserted footnote: the same source, words and pin at a new number, unique on both sides
P7 = PV(ENT4(1), ENT4(20, pin="804", qh=HF))
d7r = run_cov([PINM], [], PV(ENT4(2), ENT4(21, pin="804", qh=HF)), prev_cov=P7)
check("4th/7: footnote inserted before it: the same quotation's pin judged at note 2, unique both sides: resolved (%s)" % cnt(d7r),
      len(d7r["resolved"]) == 1 and not d7r["not_rechecked"])
d7q = run_cov([PINQ, PINM], [], dict(PV(ENT4(2)), quote={"all": True}), prev_cov=P7)
check("4th/7: the pincite_off quotation finding the same way (%s)" % cnt(d7q), len(d7q["resolved"]) == 2)
d7p = run_cov([PINM], [dict(PINM, footnote=2, label="Reworded: page 105 does not hold the words.")], PV(ENT4(2)), prev_cov=P7)
check("4th/7: the complaint repeated at note 2 in other words: one finding, still open, moved 1 to 2 (%s)" % cnt(d7p),
      len(d7p["still_open"]) == 1 and not d7p["new"] and not d7p["not_rechecked"] and [(a["footnote"], b["footnote"]) for a, b in d7p["renumbered"]] == [(1, 2)])
for name, cur_cov, prev_cov in (
        ("the triple twice in the current file", PV(ENT4(2), ENT4(6)), P7),
        ("the triple twice in the earlier file", PV(ENT4(2)), PV(ENT4(1), ENT4(5))),
        ("an earlier file without a verified list", PV(ENT4(2)), {"partial": False}),
        ("an earlier file without coverage", PV(ENT4(2)), None),
        ("a partial current run, old and new notes both read", dict(PV(ENT4(2)), partial=True, footnotes=[1, 2]), P7),
        ("another hash at note 2", PV(ENT4(2, qh=HF)), P7),
        # (fifth review: 'another pin at note 2', the same quotation once in each draft and its new
        # pin confirmed, is now the changed-pin case and resolves; see '5th/rerun'. Here the
        # complaint is not about the pin itself, so it still declines)
        ("another pin at note 2, a complaint not about the pin", PV(ENT4(2, pin="106")), P7),
        ("another source at note 2", PV(ENT4(2, src="other source")), P7)):
    dd7 = run_cov([dict(PINM, field="parenthetical") if "not about the pin" in name else PINM], [], cur_cov, prev_cov=prev_cov)
    check("4th/7: %s: declined, not rechecked (%s)" % (name, cnt(dd7)), len(dd7["not_rechecked"]) == 1 and not dd7["resolved"])
d7pin = run_cov([PINM], [], PV(ENT4(2, pin="106")), prev_cov=P7)
check("4th/7 (fifth review): another pin at note 2 for a complaint about the pin, the quotation once in each draft, 106 confirmed: resolved (%s)" % cnt(d7pin),
      len(d7pin["resolved"]) == 1)
d7i = run_cov([PINM, dict(PINM, footnote=5, label="Pin 105 again.")], [], PV(ENT4(2)), prev_cov=PV(ENT4(1)))
check("4th/7: two earlier complaints with the triple: neither is moved by it (%s)" % cnt(d7i), len(d7i["not_rechecked"]) == 2 and not d7i["resolved"])
d7c = run_cov([PINM], [dict(PINM, footnote=2, label="x"), dict(PINM, footnote=6, label="y")], PV(), prev_cov=P7)
check("4th/7: two current complaints with the triple: no pair, both new, the earlier not rechecked (%s)" % cnt(d7c),
      len(d7c["new"]) == 2 and len(d7c["not_rechecked"]) == 1 and not d7c["still_open"])
d7f = run_cov([dict(PINM, field="pin")], [dict(PINM, footnote=2, field="parenthetical", label="The parenthetical misreads it.")], PV(ENT4(2)), prev_cov=P7)
check("4th/7: a current complaint at the triple about another field is not the earlier one (%s)" % cnt(d7f),
      len(d7f["new"]) == 1 and not d7f["still_open"])
d7u = run_cov([dict(PINM, field="pin", label="A"), dict(PINM, field="parenthetical", label="B")], [dict(PINM, footnote=2, field=None, label="C")],
              PV(ENT4(2)), prev_cov=P7)
check("4th/7: two earlier complaints at one note with the triple, one fieldless current one at note 2: no pair (%s)" % cnt(d7u),
      not d7u["still_open"] and len(d7u["new"]) == 1 and len(d7u["not_rechecked"]) == 2)
NOH = {k: v for k, v in PINM.items() if k != "quoteHash"}
d7h = run_cov([NOH], [dict(NOH, footnote=2, label="Reworded, no hash.")], PV(), prev_cov=PV())
check("4th/7: items without a quotation hash never pair across footnotes by source and pin alone (%s)" % cnt(d7h),
      not d7h["still_open"] and len(d7h["new"]) == 1 and len(d7h["not_rechecked"]) == 1)
# the third report's findings-comparison inputs, replayed with the new rule in place
d7a = run_cov([dict(PINM, footnote=20, pin="804", quoteHash=HF)], [], PV(ENT4(1)), prev_cov=P7)
check("4th/7 replay: the ferry complaint at 20/804; only the harbor at 105 checked: not rechecked (%s)" % cnt(d7a), len(d7a["not_rechecked"]) == 1)
d7b = run_cov([PINM], [], PV(ENT4(2, qh=HF)), prev_cov=P7)
check("4th/7 replay: note 2 quotes other words under Id. at 105: note 1's complaint not rechecked (%s)" % cnt(d7b), len(d7b["not_rechecked"]) == 1)
d7e = run_cov([dict(PINM, footnote=1, pin="105", field="pin", label="A"), dict(PINM, footnote=1, pin="804", quoteHash=HF, field="pin", label="B")],
              [], PV(), prev_cov=P7)
check("4th/7 replay: two same-place findings at 105 and 804, nothing judged: both survive (%s)" % cnt(d7e), len(d7e["not_rechecked"]) == 2)
FR = lambda n: {"kind": "form", "footnote": n, "find": "Fern", "problem": "Italicize Fern", "label": "Italicize Fern"}
d7g = run_cov([FR(4), FR(20), dict(FR(22), find="Rill", problem="Italicize Rill", label="Italicize Rill")], [FR(4), FR(5)],
              {"partial": True, "footnotes": [4, 5, 6], "form": {"all": False}}, prev_cov=P7)
# (fifth review: and the note-20 complaint is not taken up by the one at note 5 on a partial run)
check("4th/7 replay: repeated form complaints, only 4-6 rechecked: the note-20 and note-22 complaints not rechecked (%s)" % cnt(d7g),
      sorted(i["footnote"] for i in d7g["not_rechecked"]) == [20, 22] and [i["footnote"] for i in d7g["new"]] == [5])

# 8. the dropped-text category: a finding resolved by the footnote-independent rule is not dropped
GONE_DRAFT = "A body sentence about tides.[^1]\n\n[^1]: Some other article entirely, 9 Other J. 1 (2001).\n"
PINF = dict(PINM, find="Avery Arbor, Harbor Law, 12 Example L. Rev. 100", sourceKey="12 example l rev 100")
ENTF = lambda n: ENT4(n, src="12 example l rev 100")
d8r = run_cov([PINF], [], PV(ENTF(2)), prev_cov=PV(ENTF(1)), draft=GONE_DRAFT)
check("4th/8: resolved by the footnote-independent rule: resolved, not dropped (%s)" % cnt(d8r), len(d8r["resolved"]) == 1 and not d8r["dropped_gone"])
d8g = run_cov([PINF], [], PV(), prev_cov=PV(ENTF(1)), draft=GONE_DRAFT)
check("4th/8: the control, nothing judged and its source gone from the draft: dropped (%s)" % cnt(d8g), len(d8g["dropped_gone"]) == 1 and d8g["drop_check"]["ran"])
d8p = run_cov([PINF], [dict(PINF, footnote=2, label="other words")], PV(ENTF(2)), prev_cov=PV(ENTF(1)), draft=GONE_DRAFT + "Avery Arbor, Harbor Law, 12 Example L. Rev. 100\n")
check("4th/8: paired by the rule: still open, not dropped (%s)" % cnt(d8p), len(d8p["still_open"]) == 1 and not d8p["dropped_gone"])

# quadratic loading: many complaints sharing one key load in linear time, duplicates still once
import time  # noqa: E402
many = [dict(PINM, pin=str(1000 + i), label="Pin %d past the end." % i) for i in range(4000)]
mp = os.path.join(tmp, "many.json")
json.dump({"items": many + many[:10]}, open(mp, "w", encoding="utf-8"))
t0 = time.time()
_, mg = fd.load(mp)
el = time.time() - t0
check("load: 4000 complaints under one key, 10 repeated, load once each (%d) in %.2fs (< 1.5s)" % (sum(len(v) for v in mg.values()), el),
      sum(len(v) for v in mg.values()) == 4000 and el < 1.5)

print("Codex fifth review of the plugin fixes (2026-12-12)")
E5 = lambda n, pin="105", qh=HH, src=AR, j="confirmed", **kw: dict({"source": src, "footnote": n, "pin": pin, "quoteHash": qh, "judgment": j}, **kw)
O5 = lambda n, pin="105", qh=HH, src=AR: {"source": src, "footnote": n, "pin": pin, "quoteHash": qh}
C5 = lambda entries=(), occ=None, partial=False, footnotes=None: {
    "partial": partial, "footnotes": footnotes, "quote": {"all": not partial, "checked": []},
    "metadata": {"all": not partial, "checked": [], "verified": list(entries), **({"occurrences": list(occ)} if occ is not None else {})}}

# 1. the dropped-text rule compares against the text a reader sees
FLD = lambda instr, result: ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve">%s</w:instrText></w:r>'
                             '<w:r><w:fldChar w:fldCharType="separate"/></w:r>%s<w:r><w:fldChar w:fldCharType="end"/></w:r>') % (instr, result)
SPA = {"kind": "supra", "footnote": 3, "claims": "Arbor", "supraNote": 2, "label": "supra"}
BODY5 = R("Body text opens here.") + REF(1) + R(" More.") + REF(2) + R(" Last.") + REF(3)
N1, N2 = R("Arbor, Harbor Law, 12 Example L. Rev. 100 (2001)."), R("Vale v. Alder, 411 F.3d 40 (2005).")
for name, note3 in (
        ("a REF field", R("Arbor, supra note ") + FLD(" REF _Ref7098 \\h ", R("2")) + R(".")),
        ("a NOTEREF field with switches", R("Arbor, supra note ") + FLD(" NOTEREF _Ref7098 \\f \\h \\* MERGEFORMAT ", R("2")) + R(".")),
        ("a simple field", R("Arbor, supra note ") + '<w:fldSimple w:instr=" REF _Ref7098 \\h "><w:r><w:t>2</w:t></w:r></w:fldSimple>' + R(".")),
        ("a field whose result is split over runs", R("Arbor, supra ") + FLD(" REF _Ref7098 \\h ", R("note ") + R("2")) + R(".")),
        ("a tracked change of the number", R("Arbor, supra note ") + '<w:del><w:r><w:delText>3</w:delText></w:r></w:del><w:ins><w:r><w:t>2</w:t></w:r></w:ins>' + R(".")),
        ("hidden text between the words", R("Arbor, supra") + '<w:r><w:rPr><w:vanish/></w:rPr><w:t>HIDDEN</w:t></w:r>' + R(" note 2."))):
    _, _, d5w = drop_run([SPA], [], docx_bytes(BODY5, [N1, N2, note3]), name="snapshot.docx")
    check("5th/1: Word note 3 shows 'Arbor, supra note 2' through %s: not dropped (%s)" % (name, cnt(d5w)),
          d5w["dropped_gone"] == [] and len(d5w["not_rechecked"]) == 1 and d5w["drop_check"]["ran"])
_, _, d5x = drop_run([SPA], [], docx_bytes(BODY5, [N1, N2, R("Vale, supra note ") + FLD(" REF _Ref7098 \\h ", R("2")) + R(".")]), name="snapshot.docx")
check("5th/1: control: note 3 now reads 'Vale, supra note 2' (Arbor gone): dropped (%s)" % cnt(d5x), len(d5x["dropped_gone"]) == 1)
_, _, d5y = drop_run([SPA], [], docx_bytes(BODY5, [N1, N2, R("Vale, supra note ") + FLD(" REF Arbor_supra_note_2 \\h ", R("2")) + R(".")]), name="snapshot.docx")
check("5th/1: control: words only in a field instruction are not shown, so they keep nothing (%s)" % cnt(d5y), len(d5y["dropped_gone"]) == 1)
_, _, d5z = drop_run([SPA], [], docx_bytes(BODY5, [N1, N2, R("Vale, supra note 2.") + '<w:del><w:r><w:delText>Arbor, supra note 2.</w:delText></w:r></w:del>']), name="snapshot.docx")
check("5th/1: text that survives only as a tracked deletion (not yet accepted) still counts as there (%s)" % cnt(d5z), d5z["dropped_gone"] == [])
MD5 = "Body.[^1] More.[^2] Last.[^3]\n\n[^1]: Arbor, Harbor Law, 12 Example L. Rev. 100 (2001).\n[^2]: Vale v. Alder, 411 F.3d 40 (2005).\n[^3]: %s\n"
for name, note3 in (("an inline link", "[Arbor](https://press.example/work), supra note 2."),
                    ("an inline link with a title", '[Arbor](https://press.example/work "Arbor\'s book"), supra note 2.'),
                    ("a reference link", "[Arbor][a], supra note 2.\n\n[a]: https://press.example/work"),
                    ("emphasis", "*Arbor*, supra note 2."), ("a strong link", "**[Arbor](https://press.example/work)**, _supra_ note 2."),
                    ("an HTML tag", "<span class=\"au\">Arbor</span>, supra note 2."),
                    ("a footnote marker inside", "Arbor,[^9] supra note 2.\n[^9]: x")):
    _, _, d5m = drop_run([SPA], [], MD5 % note3)
    check("5th/1: Markdown note 3 renders 'Arbor, supra note 2' through %s: not dropped (%s)" % (name, cnt(d5m)), d5m["dropped_gone"] == [] and d5m["drop_check"]["ran"])
_, _, d5n = drop_run([SPA], [], MD5 % "[Vale](https://press.example/arbor-supra-note-2), supra note 2.")
check("5th/1: control: Markdown link words changed to Vale (the old words left only in the address): dropped (%s)" % cnt(d5n), len(d5n["dropped_gone"]) == 1)
QL = dict(QS, quote="the harbor closes when the bell rings at dusk", source="Vale v. Alder, 411 F.3d 40 (2005)")
_, _, d5q = drop_run([QL], [], MD5 % 'Vale said "the harbor [closes](https://x.example/c) when the bell *rings* at dusk." Vale v. Alder, 411 F.3d 40.')
check("5th/1: a quotation with a link and emphasis inside it is present (%s)" % cnt(d5q), d5q["dropped_gone"] == [])

# 2/3. a verified entry resolves a pin complaint only when the pin was judged right
check("5th/3: an entry judged confirmed covers the complaint", fd.covered(C5([E5(1)], occ=[O5(1)]), PINM) and fd.covered(C5([E5(1)], occ=[O5(1)]), PINQ))
check("5th/3: an entry judged elsewhere (the pin wrong) covers nothing", not fd.covered(C5([E5(1, j="elsewhere", foundAt="107")]), PINM)
      and not fd.covered(C5([E5(1, j="elsewhere")]), PINQ))
OLDE = lambda n: {k: v for k, v in ENT4(n).items() if k != "judgment"}
check("5th/3: an entry without a judgment (an older file, free text) covers nothing", not fd.covered(C5([OLDE(1)]), PINM))
check("5th/3: an entry judged not_judged or anything else covers nothing",
      not fd.covered(C5([E5(1, j="not_judged")]), PINM) and not fd.covered(C5([E5(1, j="yes")]), PINM) and not fd.covered(C5([E5(1, j=True)]), PINM))
# the review's input: the earlier verify-pass complaint, now a pincite_off finding for the same
# source, footnote, pin and hash (the pin judged wrong, the words at 107); and the reverse
PINQ107 = dict(PINQ, label="pincite_off: the harbor closes — at 107")
for name, before, now in (("metadata then pincite_off", PINM, PINQ107), ("pincite_off then metadata", PINQ, dict(PINM, label="Not at 105; the words are at 107."))):
    for ename, cov in (("entry elsewhere", C5([E5(1, j="elsewhere", foundAt="107")])), ("no entry", C5([])), ("older entry, no judgment", C5([OLDE(1)]))):
        d53 = run_cov([before], [now], cov)
        check("5th/3: %s, %s: one complaint still open, nothing new or resolved (%s)" % (name, ename, cnt(d53)),
              len(d53["still_open"]) == 1 and not d53["new"] and not d53["resolved"] and not d53["not_rechecked"])
d53f = run_cov([dict(PINM, field="year", label="Year 2001 should be 2002.")], [PINQ107], C5([E5(1, j="elsewhere")]))
check("5th/3: a verify-pass complaint about the year does not pair with the pincite_off finding (%s)" % cnt(d53f),
      len(d53f["new"]) == 1 and len(d53f["not_rechecked"]) == 1 and not d53f["still_open"])
d53n = run_cov([dict(PINM, field=None, label="Not at 105.")], [PINQ107], C5([]))
check("5th/3: a fieldless verify-pass complaint pairs (%s)" % cnt(d53n), len(d53n["still_open"]) == 1 and not d53n["new"])
d53o = run_cov([PINM], [dict(PINQ107, pin="106", quoteHash=HH)], C5([]))
check("5th/3: another pin is another complaint: no pair (%s)" % cnt(d53o), not d53o["still_open"] and len(d53o["new"]) == 1)
d53d = run_cov([PINM, dict(PINM, field=None, label="Also not at 105.")], [PINQ107], C5([]))
check("5th/3: two earlier complaints at the quotation, one current: no guess (%s)" % cnt(d53d), not d53d["still_open"] and len(d53d["new"]) == 1 and len(d53d["not_rechecked"]) == 2)
d53p = run_cov([PINM], [dict(PINQ107, footnote=8)], C5([], partial=True, footnotes=[8]))
check("5th/3: at another footnote on a partial run: no pair (%s)" % cnt(d53p), not d53p["still_open"] and len(d53p["new"]) == 1 and len(d53p["not_rechecked"]) == 1)

# 5. uniqueness is judged over the occurrences in the draft, not over the verified list
OC2 = [O5(1), O5(2)]
d55 = run_cov([PINM], [], C5([E5(2)], occ=OC2), prev_cov=C5([E5(1, j="elsewhere")], occ=OC2))
check("5th/5: the same words at 105 in notes 1 and 2, note 1 judged before, only note 2 now: note 1 not rechecked (%s)" % cnt(d55),
      len(d55["not_rechecked"]) == 1 and not d55["resolved"])
for name, cur_cov, prev_cov in (
        ("the current file gives no occurrences", C5([E5(2)]), C5([E5(1, j="elsewhere")], occ=[O5(1)])),
        ("the earlier file gives no occurrences", C5([E5(2)], occ=[O5(2)]), C5([E5(1, j="elsewhere")])),
        ("two occurrences in the current draft", C5([E5(2)], occ=[O5(2), O5(5)]), C5([], occ=[O5(1)])),
        ("two occurrences in the earlier draft", C5([E5(2)], occ=[O5(2)]), C5([], occ=[O5(1), O5(4)])),
        ("an unkeyed occurrence of the same words and pin now", C5([E5(2)], occ=[O5(2), O5(6, src="")]), C5([], occ=[O5(1)])),
        ("the current run did not judge the one occurrence", C5([E5(3)], occ=[O5(2)]), C5([], occ=[O5(1)])),
        ("the earlier run was partial", C5([E5(2)], occ=[O5(2)]), C5([], occ=[O5(1)], partial=True, footnotes=[1])),
        ("the current occurrences list is null (incomplete)", dict(C5([E5(2)]), metadata=dict(C5([E5(2)])["metadata"], occurrences=None)), C5([], occ=[O5(1)]))):
    dd5 = run_cov([PINM], [], cur_cov, prev_cov=prev_cov)
    check("5th/5: %s: declined, not rechecked (%s)" % (name, cnt(dd5)), len(dd5["not_rechecked"]) == 1 and not dd5["resolved"])
d55r = run_cov([PINM], [], C5([E5(2)], occ=[O5(2), O5(9, pin="300", qh=HF)]), prev_cov=C5([], occ=[O5(1), O5(8, pin="300", qh=HF)]))
check("5th/5: control: an inserted footnote, the one occurrence judged right at note 2: resolved (%s)" % cnt(d55r), len(d55r["resolved"]) == 1)
d55e = run_cov([PINM], [], C5([E5(2, j="elsewhere")], occ=[O5(2)]), prev_cov=C5([], occ=[O5(1)]))
check("5th/5: the same, but judged wrong again: not resolved (%s)" % cnt(d55e), not d55e["resolved"] and len(d55e["not_rechecked"]) == 1)

# 6. every pairing path at different footnote numbers goes through one rule
for name, item in (("metadata", PINM), ("pincite_off", PINQ)):
    d56 = run_cov([item], [dict(item, footnote=8)], C5([], partial=True, footnotes=[8]))
    check("5th/6: %s at note 1, the identical complaint at note 8, a partial run reading 8: note 1 not rechecked, note 8 new, no move (%s)" % (name, cnt(d56)),
          len(d56["not_rechecked"]) == 1 and len(d56["new"]) == 1 and not d56["still_open"] and not d56["renumbered"])
    d56w = run_cov([item], [dict(item, footnote=8)], C5([E5(12)], occ=[O5(8), O5(12)]), prev_cov=C5([], occ=[O5(1)]))
    check("5th/6: %s: a whole run with the triple at notes 8 and 12 claims no move (%s)" % (name, cnt(d56w)),
          not d56w["renumbered"] and not d56w["still_open"] and len(d56w["new"]) == 1)
    d56u = run_cov([item], [dict(item, footnote=8)], C5([], occ=[O5(8)]), prev_cov=C5([], occ=[O5(1)]))
    check("5th/6: %s: a whole run with the triple at note 8 alone in each draft: the move holds (%s)" % (name, cnt(d56u)),
          len(d56u["still_open"]) == 1 and [(a["footnote"], b["footnote"]) for a, b in d56u["renumbered"]] == [(1, 8)])
LB5 = "Pincite exceeds the final page."
LEGB = {"kind": "metadata", "footnote": 3, "label": LB5}
CURB = {"kind": "metadata", "pass": "verify", "sourceKey": AR, "footnote": 8, "pin": "804", "quoteHash": HF, "label": LB5}
d56l = run_cov([LEGB], [CURB, dict(CURB, footnote=12, pin="300", quoteHash="cccc")], C5([]))
check("5th/6: a legacy note-3 item without pin or hash and a boilerplate label shared by two current items: not rechecked, no move (%s)" % cnt(d56l),
      len(d56l["not_rechecked"]) == 1 and len(d56l["new"]) == 2 and not d56l["still_open"] and not d56l["renumbered"])
d56m = run_cov([LEGB, dict(LEGB, footnote=7)], [CURB], C5([]))
check("5th/6: the same label on two earlier legacy items: neither pairs across notes (%s)" % cnt(d56m),
      len(d56m["not_rechecked"]) == 2 and len(d56m["new"]) == 1 and not d56m["still_open"])
d56k = run_cov([dict(LEGB, label="The draft's pincite 804 runs past page 180, the article's last.")],
               [dict(CURB, label="The draft's pincite 804 runs past page 180, the article's last.")], C5([]))
# (sixth review: changed) a legacy item names no source, pin or hash, so against a current item
# that gives them it cannot be compared: it no longer pairs across notes, even with a label no
# other item shares (a solitary boilerplate label cannot be told from a distinctive one); see 6th/4
check("5th/6: a legacy item with a label no other item shares, against a current item with source, pin and hash: declined (%s)" % cnt(d56k),
      not d56k["still_open"] and len(d56k["not_rechecked"]) == 1 and len(d56k["new"]) == 1)
d56q = run_cov([dict(LEGB, label="The draft's pincite 804 runs past page 180, the article's last.")],
               [dict(CURB, label="The draft's pincite 804 runs past page 180, the article's last.")], C5([], partial=True, footnotes=[8]))
check("5th/6: but not on a partial run that did not read its note (%s)" % cnt(d56q), not d56q["still_open"] and len(d56q["not_rechecked"]) == 1)
FM = {"kind": "form", "footnote": 4, "find": "Fern", "problem": "Italicize Fern", "label": "Italicize Fern"}
d56f = run_cov([FM], [dict(FM, footnote=6)], {"partial": True, "footnotes": [6], "form": {"all": False}})
check("5th/6: any kind: a partial run reading note 6 does not take up the complaint at unread note 4 (%s)" % cnt(d56f),
      len(d56f["not_rechecked"]) == 1 and len(d56f["new"]) == 1 and not d56f["renumbered"])
d56g = run_cov([FM], [dict(FM, footnote=6)], {"partial": False, "form": {"all": True}})
check("5th/6: any kind: a complete whole-draft pass of that kind may move it (%s)" % cnt(d56g), len(d56g["still_open"]) == 1 and len(d56g["renumbered"]) == 1)
d56h = run_cov([FM], [dict(FM, footnote=6)], {"partial": False, "form": {"all": False}})
check("5th/6: any kind: a whole-draft run whose pass of that kind was incomplete may not (%s)" % cnt(d56h), not d56h["still_open"] and len(d56h["new"]) == 1)
EXM = {"kind": "metadata", "pass": "existence", "sourceKey": "avery cole a synthetic title", "footnote": 3, "field": "year", "label": "[avery cole a synthetic title] Year should be 1991."}
d56x = run_cov([EXM], [dict(EXM, footnote=8)], {"partial": True, "footnotes": [8], "metadata": {"all": False, "checked": []}})
check("5th/6: an existence-pass complaint is about the source, not a note: it is the same complaint at the source's first selected note (%s)" % cnt(d56x),
      len(d56x["still_open"]) == 1 and not d56x["new"])
# the earlier complaint the rule keeps from a current one of its key at another note is never
# resolved by that current run's per-item list: on a whole-draft run whose pass of the kind was
# incomplete, the same complaint at another note may be it, so it is not rechecked
QM6 = {"kind": "quote", "footnote": 5, "verdict": "mismatch", "quote": "the lamp is lit at the turning of the tide", "source": "Fern v. Gale, 12 U.S. 40", "label": "mismatch"}
EX6 = {"kind": "existence", "footnote": 5, "cite": "12 U.S. 40", "verdict": "not_found", "label": "12 U.S. 40 not found"}
CM6 = {"kind": "case-metadata", "footnote": 5, "field": "year", "cite": "12 U.S. 40", "draft": "1990", "label": "year"}
for name, item, cov6 in (
        ("a quotation", QM6, {"quote": {"all": False, "checked": [{"quote": fd.norm(QM6["quote"])[:160], "source": fd.norm(QM6["source"])[:80]}]}}),
        ("an existence item", EX6, {"existence": {"all": False, "checked": ["12 U.S. 40"]}}),
        ("a case-metadata item", CM6, {"case-metadata": {"all": False, "checked": [{"cite": "12 U.S. 40", "year": "1990"}]}}),
        ("a quotation, the incomplete list without it", QM6, {"quote": {"all": False, "checked": []}})):
    d6b = run_cov([item], [dict(item, footnote=6)], dict({"partial": False}, **cov6))
    check("5th/6: %s at note 5 and the same complaint at note 6, an incomplete whole-draft pass: not rechecked, never resolved (%s)" % (name, cnt(d6b)),
          len(d6b["not_rechecked"]) == 1 and len(d6b["new"]) == 1 and not d6b["resolved"])

# the ordinary rerun: the author corrected the pin from 804 to 106 and the run confirmed 106
P804 = dict(PINM, pin="804", quoteHash=HF, footnote=2, label="The ferry quotation is not at 804. [source: x]")
for name, cur_cov, prev_cov, want in (
        ("same note, unique", C5([E5(2, pin="106", qh=HF)], occ=[O5(1), O5(2, pin="106", qh=HF)]), C5([], occ=[O5(1), O5(2, pin="804", qh=HF)]), "resolved"),
        ("note inserted before it, unique in both drafts", C5([E5(3, pin="106", qh=HF)], occ=[O5(2), O5(3, pin="106", qh=HF)]), C5([], occ=[O5(1), O5(2, pin="804", qh=HF)]), "resolved"),
        ("judged wrong again at 106", C5([E5(2, pin="106", qh=HF, j="elsewhere")], occ=[O5(2, pin="106", qh=HF)]), C5([], occ=[O5(2, pin="804", qh=HF)]), "not_rechecked"),
        ("the words quoted twice in note 2 now", C5([E5(2, pin="106", qh=HF)], occ=[O5(2, pin="106", qh=HF), O5(2, pin="804", qh=HF)]), C5([], occ=[O5(2, pin="804", qh=HF)]), "not_rechecked"),
        ("no occurrences in the earlier file", C5([E5(2, pin="106", qh=HF)], occ=[O5(2, pin="106", qh=HF)]), C5([]), "not_rechecked"),
        ("another source", C5([E5(2, pin="106", qh=HF, src="other")], occ=[O5(2, pin="106", qh=HF, src="other")]), C5([], occ=[O5(2, pin="804", qh=HF)]), "not_rechecked"),
        ("note inserted, words also elsewhere now", C5([E5(3, pin="106", qh=HF)], occ=[O5(3, pin="106", qh=HF), O5(9, pin="7", qh=HF)]), C5([], occ=[O5(2, pin="804", qh=HF)]), "not_rechecked")):
    dor = run_cov([P804], [], cur_cov, prev_cov=prev_cov)
    check("5th/rerun: pin 804 corrected to 106, %s: %s (%s)" % (name, want, cnt(dor)), len(dor[want]) == 1)
d5yr = run_cov([dict(P804, field="year", label="Year.")], [], C5([E5(2, pin="106", qh=HF)], occ=[O5(2, pin="106", qh=HF)]), prev_cov=C5([], occ=[O5(2, pin="804", qh=HF)]))
check("5th/rerun: a complaint about the year is not shown fixed by a changed pin (%s)" % cnt(d5yr), len(d5yr["not_rechecked"]) == 1)

# scaling: the verified list is indexed, the reporter expression is bounded, the drop check linear
def _t(fn):
    t0 = time.perf_counter()
    fn()
    return time.perf_counter() - t0


def _growth(build, sizes, repeats=3, least=0.25):
    """How the time grows with the size, read so that neither a busy machine nor a coarse clock can
    fake a blow-up or hide one (CI runs on main failed single-sample wall-clock ratios, and 24
    copies at once failed them in most runs). Each sample does the same work if the code is
    linear: size n is run reps * (sizes[-1] // n) times, each on inputs built outside the clock.
    reps is set once, so that the first size's sample takes at least `least` seconds, and used for
    every size: on Windows the process clock advances in ticks of about 15.6 ms, which would round
    a shorter sample to nothing or to a tick or two. The clock is this process's CPU time (time
    spent waiting for a processor does not count), with the cyclic garbage collector paused while
    it runs (as timeit does); the sizes are measured in turn, `repeats` times, each keeping its
    best. Returns (the best CPU seconds per sample by size, reps, last/first): the ratio is about 1
    for linear code and about sizes[-1] / sizes[0] for quadratic code, and None when the first
    sample read no time at all, which _growth_check reports as not measured."""
    import gc

    def sample(n, reps):
        fns = [build(n) for _ in range(reps * (sizes[-1] // n))]
        gc.collect()
        gc.disable()
        try:
            t0, w0 = time.process_time(), time.perf_counter()
            for fn in fns:
                fn()
            return time.process_time() - t0, time.perf_counter() - w0
        finally:
            gc.enable()

    reps, (t, wall) = 1, sample(sizes[0], 1)
    while t < least and reps < 4096:
        if t <= 0 and wall >= 1.0:          # a second went by and the clock read nothing
            return [0.0] * len(sizes), reps, None
        reps = min(4096, reps * 8 if t <= 0 else max(reps + 1, int(reps * least * 1.25 / t) + 1))
        t, wall = sample(sizes[0], reps)
    best = [float("inf")] * len(sizes)
    for _ in range(repeats):
        for k, n in enumerate(sizes):
            best[k] = min(best[k], sample(n, reps)[0])
    return best, reps, (best[-1] / best[0] if best[0] > 0 else None)


def _growth_check(name, sizes, what, got, per_call_limit=None, digits=3):
    """One check for a _growth result: the ratio under GROWTH_BOUND, and, if given, the largest
    size's time per call under per_call_limit seconds."""
    best, reps, ratio = got
    span = " / ".join("%d x %d" % (sizes[-1] // n, n) for n in sizes)
    said = "last/first %.2f" % ratio if ratio is not None else "not measured: the first sample read no CPU time"
    check("%s: %s %s, each sample run %d time(s), best of 3: %s s CPU, %s (about linear: under %.1f)"
          % (name, span, what, reps, " / ".join("%.*f" % (digits, x) for x in best), said, GROWTH_BOUND),
          ratio is not None and ratio < GROWTH_BOUND and (per_call_limit is None or best[-1] / reps < per_call_limit))


def _pins(n):
    # half the complaints name one source (one key, its verified entries indexed by pin), half a
    # source each (a key each), so a scan per complaint and a scan per key both show
    src = lambda i: AR if i < n // 2 else "https://journal.example/source-%d" % i
    items = [dict(PINM, sourceKey=src(i), footnote=i + 1, pin=str(100 + i), label="Pin %d." % i) for i in range(n)]
    ents = [E5(i + 1, pin=str(100 + i), src=src(i)) for i in range(n)]
    P_ = {}
    for it in items:
        P_.setdefault(fd.key_of(it), []).append(dict(it, key=fd.key_of(it)))
    return lambda: fd.diff(P_, {}, {}, {"coverage": C5(ents)}, {})


# The growth checks below (5th/scale pins, 6th/scale Moves and spaces, 7th/5 probes) each time a
# span of sizes 8 to 1 with _growth. Linear code gives a last/first ratio of about 1, or less when
# each call also has a fixed cost (the smaller sizes make more calls); quadratic code gives about
# 8. Code whose quadratic part equals its linear part at the largest size gives about 1.8 when
# calls have no fixed cost, and less when they do. GROWTH_BOUND sits between.
GROWTH_BOUND = 1.6
_growth_check("5th/scale", (250, 500, 1000, 2000), "earlier pin complaints with their entries",
              _growth(_pins, (250, 500, 1000, 2000)), per_call_limit=1.5)
tr = [_t(lambda k=k: fd.qualifies("2024 " + "a" * k)) for k in (22, 34, 48, 400)]
check("5th/scale: the reporter expression on '2024 ' and a 22 / 34 / 48 / 400-letter token: %s s (bounded)" % ["%.4f" % x for x in tr], max(tr) < 0.05)
tr2 = _t(lambda: list(fd.CORE_ANYCASE.finditer(("2024 " + "Ab" * 40 + " ") * 500)))
check("5th/scale: the reporter expression over 500 such tokens in a row: %.3f s" % tr2, tr2 < 0.5)
check("5th/scale: ordinary reporter citations still match", all(fd.qualifies(s) for s in ("123 F.3d 456", "178 U.S. 41", "12 Example L. Rev. 100", "34 Other L.J. 7",
                                                                                           "5 So. 2d 7", "1 Cal. App. 4th 22", "34 yale lj 7", "95 S. Cal. L. Rev. 1", "410 U.S.C.A. 113")))


def _drop(n, words):
    draft = " ".join("Sentence %d about tides and harbors." % i for i in range(words))
    items = [dict(QS, footnote=i, quote="the harbor closes when bell number %d rings at dusk over the bay" % i, source="Arbor v. Vale, %d F.3d %d" % (i + 1, i + 2)) for i in range(n)]
    P_ = {}
    for it in items:
        P_.setdefault(fd.key_of(it), []).append(dict(it, key=fd.key_of(it)))
    return lambda: fd.diff(P_, {}, {}, {"coverage": PARTIAL_D}, {}, draft={"text": draft, "reason": None})


td = [_t(_drop(n, 20000)) for n in (100, 200, 400)]
check("5th/scale: the drop check, 100 / 200 / 400 findings on a 20,000-sentence draft: %.3f / %.3f / %.3f s" % tuple(td), td[2] < 3.0)

print("Codex sixth review of the plugin fixes (2026-12-12)")
# 6th/1. A supra complaint whose target number changed only because a note was inserted: the
# workflow now exports the target note's text identity (targetHash, a hash of its words with
# 'note N' numbers blanked), and the key and the drop probe use it, not the number.
TH = "5a5a5a5a5a5a5a5a"
SUP3 = {"kind": "supra", "footnote": 3, "claims": "Arbor", "supraNote": 2, "targetHash": TH, "label": '"Arbor, supra note 2" — target does not name Arbor'}
SUP4 = dict(SUP3, footnote=4, supraNote=3, label='"Arbor, supra note 3" — target does not name Arbor')
NOH = lambda it: {k: v for k, v in it.items() if k != "targetHash"}
WS6 = {"partial": False, "supra": {"all": True}}
check("6th/1: the key of a supra complaint is its name and its target's text, not the target's number",
      fd.key_of(SUP3) == fd.key_of(SUP4) and fd.key_of(SUP3) != fd.key_of(dict(SUP3, targetHash="6b6b6b6b6b6b6b6b"))
      and fd.key_of(SUP3) != fd.key_of(dict(SUP3, claims="Vale")))
d61 = run_cov([SUP3], [SUP4], WS6)
check("6th/1: note inserted, the reference renumbered to the same wrong target: one complaint still open, moved, nothing resolved (%s)" % cnt(d61),
      len(d61["still_open"]) == 1 and len(d61["renumbered"]) == 1 and not d61["resolved"] and not d61["new"])
for name, prev, cur in (("the earlier file has no target identity (written before it)", NOH(SUP3), SUP4),
                        ("neither file has a target identity", NOH(SUP3), NOH(SUP4)),
                        ("the target note's text changed", SUP3, dict(SUP4, targetHash="6b6b6b6b6b6b6b6b")),
                        ("at the same note, a different target number, no identity", NOH(SUP3), dict(NOH(SUP3), supraNote=5))):
    d61b = run_cov([prev], [cur], WS6)
    check("6th/1: %s, a current complaint about the same name: declined, not rechecked, never resolved (%s)" % (name, cnt(d61b)),
          len(d61b["not_rechecked"]) == 1 and not d61b["resolved"])
# (seventh review: a resolution needs the run to have read an Arbor reference and judged it right)
WS6R = {"partial": False, "supra": {"all": True, "checked": [{"footnote": 4, "name": "Arbor"}]}}
d61c = run_cov([SUP3], [dict(SUP4, claims="Vale", label="vale")], WS6R)
check("6th/1: control: the only complaint now names another author, an Arbor reference read right: the Arbor complaint resolved (%s)" % cnt(d61c), len(d61c["resolved"]) == 1)
d61c = run_cov([SUP3], [dict(SUP4, claims="Vale", label="vale")], WS6)
check("6th/1: the same without an Arbor reference read right: not rechecked (seventh review) (%s)" % cnt(d61c), len(d61c["not_rechecked"]) == 1)
d61g = run_cov([SUP3, dict(SUP3, footnote=7, label="second")], [SUP4, dict(SUP4, footnote=8, targetHash="6b6b6b6b6b6b6b6b", label="other")], WS6)
check("6th/1: two earlier references to one target, one paired now, another current one about the name unpaired: the second earlier one not rechecked (%s)" % cnt(d61g),
      len(d61g["still_open"]) == 1 and len(d61g["not_rechecked"]) == 1 and not d61g["resolved"])
d61d = run_cov([SUP3], [], WS6R)
check("6th/1: control: no supra complaint now, whole run, the Arbor reference read right: resolved (%s)" % cnt(d61d), len(d61d["resolved"]) == 1)
MD61 = "Intro.[^1] Body.[^2] More.[^3] Last.[^4]\n\n[^1]: A new first note.\n[^2]: An older note.\n[^3]: Nova Vale, Ferry Rights, 12 Example L. Rev. 100 (2001).\n[^4]: %s\n"
PS61 = {"partial": True, "footnotes": [1], "supra": {"all": False}}
for name, note4 in (("'Arbor, supra note 3'", "Arbor, supra note 3."), ("emphasis", "Arbor, *supra* note 3."),
                    ("'supra notes 3-4'", "Arbor, supra notes 3–4."), ("a link", "[Arbor](https://x.example/a), supra note 3.")):
    for prev in (SUP3, NOH(SUP3)):
        d61e = run_cov([prev], [], PS61, draft=MD61 % note4)
        check("6th/1: partial run, the reference now reads %s (%s target identity): not dropped (%s)" % (name, "with" if prev is SUP3 else "without", cnt(d61e)),
              d61e["dropped_gone"] == [] and len(d61e["not_rechecked"]) == 1 and d61e["drop_check"]["ran"])
d61f = run_cov([SUP3], [], PS61, draft=MD61 % "Vale, supra note 3.")
check("6th/1: control: 'Arbor, supra note' is gone from the draft: dropped (%s)" % cnt(d61f), len(d61f["dropped_gone"]) == 1)

# 6th/2. A form complaint as the workflow exports it: the note in `location` ('n.1'), and since this
# round in `footnote` too. Both fields are read, so a partial run never pairs across notes.
FL6 = {"kind": "form", "location": "n.1", "find": "Arbor v Vale", "problem": "missing period after v", "label": 'missing period after v — "Arbor v Vale"'}
PF68 = {"partial": True, "footnotes": [8], "form": {"all": False}}
for name, prev, cur in (("location only (as 1.6.45 exported)", FL6, dict(FL6, location="n.8")),
                        ("location and footnote (as exported now)", dict(FL6, footnote=1), dict(FL6, location="n.8", footnote=8)),
                        ("the earlier file location only, the current both", FL6, dict(FL6, location="n.8", footnote=8)),
                        ("spaced locations", dict(FL6, location="n. 1"), dict(FL6, location="n. 8")),
                        ("body paragraphs", dict(FL6, location="¶3"), dict(FL6, location="¶4")),
                        ("locations the rule cannot read", dict(FL6, location="fn1"), dict(FL6, location="fn8"))):
    d62 = run_cov([prev], [cur], PF68)
    check("6th/2: %s, a partial run reading note 8: no pair across places, earlier not rechecked, current new (%s)" % (name, cnt(d62)),
          len(d62["not_rechecked"]) == 1 and len(d62["new"]) == 1 and not d62["still_open"] and not d62["renumbered"])
d62s = run_cov([FL6], [dict(FL6, footnote=1)], {"partial": True, "footnotes": [1], "form": {"all": False}})
check("6th/2: control: the same place, written 'n.1' before and footnote 1 now: still open, no move (%s)" % cnt(d62s),
      len(d62s["still_open"]) == 1 and not d62s["renumbered"])
d62w = run_cov([FL6], [dict(FL6, location="n.8", footnote=8)], {"partial": False, "form": {"all": True}})
check("6th/2: control: a complete whole-draft form pass may move it from n.1 to n.8 (%s)" % cnt(d62w),
      len(d62w["still_open"]) == 1 and len(d62w["renumbered"]) == 1)

# 6th/3. A different occurrence of the same words must not clear a still-wrong pin. The original
# moved intact from note 1 to note 2 at 804; an inserted note 1 quotes the same words at 106.
P61 = dict(PINM, pin="804", label="The quotation is not at 804. [source: x]")
Q61 = dict(PINQ, pin="804")
for item in (P61, Q61):
    for name, cur_cov in (("whole run", C5([E5(1, pin="106")], occ=[O5(1, pin="106"), O5(2, pin="804")])),
                          ("partial run of the new note 1", C5([E5(1, pin="106")], occ=[O5(1, pin="106")], partial=True, footnotes=[1])),
                          ("partial run, its occurrence list null", dict(C5([E5(1, pin="106")], partial=True, footnotes=[1]), metadata=dict(C5([E5(1, pin="106")])["metadata"], occurrences=None)))):
        d63 = run_cov([item], [], cur_cov, prev_cov=C5([], occ=[O5(1, pin="804")]))
        check("6th/3: %s, %s: the unjudged occurrence at 804 is not cleared by the confirmed one at 106 (%s)" % (item["kind"], name, cnt(d63)),
              len(d63["not_rechecked"]) == 1 and not d63["resolved"])
d63c = run_cov([P61], [], C5([E5(1, pin="106")], occ=[O5(1, pin="106")]), prev_cov=C5([], occ=[O5(1, pin="804")]))
check("6th/3: control: the pin corrected in place, the words once in each whole draft: resolved (%s)" % cnt(d63c), len(d63c["resolved"]) == 1)

# 6th/4. A legacy complaint (no source, pin or hash) never stands for a current one at another note
# that gives a pin and a hash: what it was about cannot be compared.
LB6 = {"kind": "metadata", "footnote": 3, "label": "Pincite exceeds the final page."}
CB6 = {"kind": "metadata", "pass": "verify", "sourceKey": AR, "footnote": 8, "pin": "804", "quoteHash": HF, "label": "Pincite exceeds the final page."}
for name, cur in (("the review's solitary boilerplate label", CB6),
                  ("a distinctive label", dict(CB6, label="Pincite 804 runs past page 180."))):
    d64 = run_cov([dict(LB6, label=cur["label"])], [cur], C5([]))
    check("6th/4: %s: not rechecked, the current item new, no move (%s)" % (name, cnt(d64)),
          len(d64["not_rechecked"]) == 1 and len(d64["new"]) == 1 and not d64["still_open"] and not d64["renumbered"])
d64s = run_cov([dict(LB6, label="Pincite 804 runs past page 180.")], [{"kind": "metadata", "pass": "verify", "sourceKey": AR, "footnote": 8, "label": "Pincite 804 runs past page 180."}], C5([]))
check("6th/4: against a current item that names its source (no pin or hash): declined too (%s)" % cnt(d64s),
      not d64s["still_open"] and len(d64s["not_rechecked"]) == 1 and len(d64s["new"]) == 1)
d64b = run_cov([dict(LB6, label="Pincite 804 runs past page 180.")], [{"kind": "metadata", "footnote": 8, "label": "Pincite 804 runs past page 180."}], C5([]))
check("6th/4: control: two legacy items (neither gives a pin or hash), one distinctive label, whole run: one complaint (%s)" % cnt(d64b),
      len(d64b["still_open"]) == 1)

# 6th/5. A tracked replacement in Word, or an entity in Markdown, never makes text look gone.
TRK = lambda old, new: '<w:del><w:r><w:delText>%s</w:delText></w:r></w:del><w:ins><w:r><w:t>%s</w:t></w:r></w:ins>' % (old, new)
for name, note3 in (("'Arbor' replaced by 'Birch' under Track Changes", TRK("Arbor", "Birch") + R(", supra note 2.")),
                    ("a replacement inside the name", R("Ar") + TRK("bor", "ch") + R(", supra note 2.")),
                    ("a moved-from range", '<w:moveFrom><w:r><w:t>Arbor</w:t></w:r></w:moveFrom>' + '<w:moveTo><w:r><w:t>Birch</w:t></w:r></w:moveTo>' + R(", supra note 2."))):
    _, _, d65 = drop_run([SPA], [], docx_bytes(BODY5, [N1, N2, note3]), name="snapshot.docx")
    check("6th/5: Word, %s, not yet accepted: not dropped (%s)" % (name, cnt(d65)), d65["dropped_gone"] == [] and d65["drop_check"]["ran"])
KNF = dict(KN, find="Knowlton v. Moore")
_, _, d65k = drop_run([KNF], [], docx_bytes(BODY, [R("See Knowl") + TRK("ton", "ten") + R(" v. Moore, 178 U.S. 41."), R("Ferris v. Tanager, 903 U.S. 95 (2001).")]), name="snapshot.docx")
check("6th/5: Word, a find-string with a tracked replacement inside it: not dropped (%s)" % cnt(d65k), d65k["dropped_gone"] == [])
for name, rep in (("&nbsp;", "Knowlton v.&nbsp;Moore"), ("&#160;", "Knowlton v.&#160;Moore"), ("&#xA0;", "Knowlton v.&#xA0;Moore"),
                  ("a non-breaking space", "Knowlton v. Moore"), ("a narrow no-break space", "Knowlton v. Moore"),
                  ("&amp; in a name", "Knowlton &amp; Moore")):
    kf = dict(KN, find="Knowlton & Moore" if "amp" in name else "Knowlton v. Moore")
    _, _, d65m = drop_run([kf], [], DRAFT1.replace("Knowlton v. Moore", rep))
    check("6th/5: Markdown, %s between the words: not dropped (%s)" % (name, cnt(d65m)), d65m["dropped_gone"] == [] and d65m["drop_check"]["ran"])
_, _, d65n = drop_run([KNF], [], DRAFT1.replace("Knowlton v. Moore", "Ferris v. Gale"))
check("6th/5: control: the words really gone: dropped (%s)" % cnt(d65n), len(d65n["dropped_gone"]) == 1)

# 6th/scale. Building the occurrence index for one quotation repeated at many pins is linear; the
# reporter expression does not backtrack over a run of spaces.
def _moves(n):
    occ = [O5(i + 1, pin=str(100 + i)) for i in range(n)]
    pm6 = {"coverage": C5([E5(i + 1, pin=str(100 + i)) for i in range(n)], occ=occ)}
    return lambda: fd.Moves([], [], pm6, pm6)


_growth_check("6th/scale", (250, 500, 1000, 2000), "pins of one quotation, through Moves",
              _growth(_moves, (250, 500, 1000, 2000)), per_call_limit=0.5)


def _spaces(k):
    text = "2024 Arbor" + " " * k + "!"
    return lambda: list(fd.CORE_ANYCASE.finditer(text))


_growth_check("6th/scale", (400, 800, 1600, 3200), "spaces between '2024 Arbor' and '!', through the reporter expression",
              _growth(_spaces, (400, 800, 1600, 3200)), per_call_limit=0.02)

print("Codex seventh review of the plugin fixes (2026-12-12)")
# 7th/1. 'Resolved' rests on positive evidence that this run examined the same thing and found it
# right, for every kind; a whole-draft pass that simply does not mention a complaint is not that.
W7 = lambda **kw: dict({"partial": False, "footnotes": None}, **kw)
P7 = lambda notes, **kw: dict({"partial": True, "footnotes": list(notes)}, **kw)
RIVER_BAD, RIVER = "the river bends slowly toward the old mill before it reaches the sea", "the river turns slowly toward the old mill before it reaches the sea"
VALE7 = "Vera Vale, River Law, 30 Example L. Rev. 100"
QM7 = {"kind": "quote", "footnote": 1, "verdict": "mismatch", "quote": RIVER_BAD, "source": VALE7, "label": "mismatch"}
QC = lambda q, src=VALE7: {"quote": fd.norm(q)[:160].strip(), "source": fd.norm(src)[:80].strip()}
for name, cov, want in (
        ("quote: whole-draft pass, the quotation not in checked", W7(quote={"all": True, "checked": []}), "not_rechecked"),
        ("quote: the same words and source judged again", W7(quote={"all": True, "checked": [QC(RIVER_BAD)]}), "resolved"),
        ("quote: the same words judged again on a partial run of its note", P7([1], quote={"all": False, "checked": [QC(RIVER_BAD)]}), "resolved"),
        ("quote: another source's quotation judged", W7(quote={"all": True, "checked": [QC(RIVER_BAD, "Mason Moss, Harbor Custom")]}), "not_rechecked")):
    d71 = run_cov([QM7], [], cov)
    check("7th/1: %s: %s (%s)" % (name, want, cnt(d71)), len(d71[want]) == 1)
# Legacy coverage truncated after normalization and could then trim one space.
for width in (159, 160):
    clipped = "x" * width
    prior = dict(QM7, quote=clipped, sourceText=clipped + " extra words")
    cov = W7(quote={"all": True, "checked": [QC(clipped)]})
    check("a legacy prefix cannot clear a complaint", run_cov([prior], [], cov)["not_rechecked"])
    cov["quote"]["identity"] = "full-v1"
    check("full evidence at the old boundary still counts", run_cov([prior], [], cov)["resolved"])
    check("old quotation keys are recomputed from saved text",
          fd.key_of(dict(prior, key="old")) != fd.key_of(dict(prior, key="old", quote=clipped + " changed")))
for suffix in ("o", "or"):
    source = "s" * 78 + suffix
    check("legacy 80-character source boundary", not fd.covered(
        W7(quote={"checked": [QC(RIVER_BAD, source)]}), dict(QM7, source=source)))
QM7S = dict(QM7, sourceText="As the survey shows, " + RIVER + ".")
for name, cov, want in (
        ("the corrected words (the source's own, as the finding gave them) judged on a whole-draft pass", W7(quote={"all": True, "checked": [QC(RIVER)]}), "resolved"),
        ("the corrected words judged, partial run", P7([1], quote={"all": False, "checked": [QC(RIVER)]}), "not_rechecked"),
        ("other words of the source judged", W7(quote={"all": True, "checked": [QC("the mill stood idle for many years before the flood came")]}), "not_rechecked"),
        ("the corrected words judged against another source", W7(quote={"all": True, "checked": [QC(RIVER, "Mason Moss, Harbor Custom")]}), "not_rechecked")):
    d71 = run_cov([QM7S], [], cov)
    check("7th/1: quote with the source's words: %s: %s (%s)" % (name, want, cnt(d71)), len(d71[want]) == 1)
d71 = run_cov([QM7S], [dict(QM7, quote=RIVER, verdict="pincite_off", label="pincite_off now")], W7(quote={"all": True, "checked": [QC(RIVER)]}))
check("7th/1: quote with the source's words: the corrected words judged, but a complaint about them now: not resolved (%s)" % cnt(d71),
      not d71["resolved"] and len(d71["not_rechecked"]) == 1)
d71 = run_cov([dict(QM7S, sourceText="As the survey shows, the river.")], [], W7(quote={"all": True, "checked": [QC("the river")]}))
check("7th/1: quote with the source's words: a checked quotation under 20 characters inside them is no evidence (%s)" % cnt(d71),
      not d71["resolved"])
EX7 = {"kind": "existence", "cite": "903 U.S. 95", "label": "unconfirmed: 903 U.S. 95"}
SC7 = {"kind": "secondary", "source": "vale river law 30 example", "label": "not found"}
for item, kind in ((EX7, "existence"), (SC7, "secondary")):
    ident = item.get("cite") or item.get("source")
    d71 = run_cov([item], [], W7(**{kind: {"all": True, "checked": []}}))
    check("7th/1: %s: whole-draft pass, not in checked: not rechecked (%s)" % (kind, cnt(d71)), len(d71["not_rechecked"]) == 1 and not d71["resolved"])
    d71 = run_cov([item], [], W7(**{kind: {"all": True, "checked": [ident]}}))
    check("7th/1: %s: checked again: resolved (%s)" % (kind, cnt(d71)), len(d71["resolved"]) == 1)
CMY7 = {"kind": "case-metadata", "field": "year", "cite": "178 U.S. 41", "draft": "1901", "footnote": 1, "label": "year 1901"}
for name, cov, cur, want in (
        ("whole-draft pass, nothing compared", W7(**{"case-metadata": {"all": True, "checked": []}}), [], "not_rechecked"),
        ("the same draft year compared", W7(**{"case-metadata": {"all": False, "checked": [{"cite": "178 U.S. 41", "year": "1901"}]}}), [], "resolved"),
        ("the cite's year compared, now 1900, whole draft, no complaint", W7(**{"case-metadata": {"all": True, "checked": [{"cite": "178 U.S. 41", "year": "1900"}]}}), [], "resolved"),
        ("the cite's year compared, now 1900, partial run", P7([1], **{"case-metadata": {"all": False, "checked": [{"cite": "178 U.S. 41", "year": "1900"}]}}), [], "not_rechecked"),
        ("the cite's year compared, but a year complaint about the cite now", W7(**{"case-metadata": {"all": True, "checked": [{"cite": "178 U.S. 41", "year": "1902"}]}}),
         [dict(CMY7, draft="1902", label="year 1902")], "not_rechecked"),
        ("only the name compared", W7(**{"case-metadata": {"all": True, "checked": [{"cite": "178 U.S. 41", "name": "Knowlton v. Moore"}]}}), [], "not_rechecked")):
    d71 = run_cov([CMY7], cur, cov)
    check("7th/1: case-metadata: %s: %s (%s)" % (name, want, cnt(d71)), len(d71[want]) == 1)
SU7 = {"kind": "supra", "footnote": 3, "claims": "Arbor", "supraNote": 2, "targetHash": "5a5a5a5a5a5a5a5a", "label": "supra"}
SCK = lambda *names: [{"footnote": 3, "name": n} for n in names]
for name, cov, cur, want in (
        ("whole-draft pass, no list of references read", W7(supra={"all": True}), [], "not_rechecked"),
        ("whole-draft pass, Arbor's reference not among those read right", W7(supra={"all": True, "checked": SCK("Vale")}), [], "not_rechecked"),
        ("an Arbor reference read and judged right, every reference read", W7(supra={"all": True, "checked": SCK("Arbor")}), [], "resolved"),
        ("an Arbor reference judged right, but a reference could not be read", W7(supra={"all": False, "checked": SCK("Arbor")}), [], "not_rechecked"),
        ("an Arbor reference judged right on a partial run", P7([3], supra={"all": False, "checked": SCK("Arbor")}), [], "not_rechecked"),
        ("an Arbor reference judged right, another Arbor reference broken now", W7(supra={"all": True, "checked": SCK("Arbor")}),
         [dict(SU7, footnote=5, targetHash="6b6b6b6b6b6b6b6b", label="other")], "not_rechecked")):
    d71 = run_cov([SU7], cur, cov)
    check("7th/1: supra: %s: %s (%s)" % (name, want, cnt(d71)), len(d71[want]) == 1)
FM7 = {"kind": "form", "footnote": 1, "find": "See Knowlton v. Moore, 178 U.S. 41", "problem": "signal not italic", "label": "signal not italic"}
d71 = run_cov([FM7], [], W7(form={"all": True}))
check("7th/1: form: whole-draft pass, no draft given: not rechecked (%s)" % cnt(d71), len(d71["not_rechecked"]) == 1 and not d71["resolved"])
d71 = run_cov([FM7], [], W7(form={"all": True}), draft=DRAFT1)
check("7th/1: form: whole-draft pass, the find-string still in the draft the linter read: resolved (%s)" % cnt(d71), len(d71["resolved"]) == 1)
d71 = run_cov([FM7], [], P7([1], form={"all": False}), draft=DRAFT1)
check("7th/1: form: partial run, the find-string in the draft: not rechecked (%s)" % cnt(d71), len(d71["not_rechecked"]) == 1)
d71 = run_cov([FM7], [], W7(form={"all": True}), draft=DRAFT1.replace("See Knowlton v. Moore, 178 U.S. 41, 45 (1900).", "The record below."))
check("7th/1: form: whole-draft pass, the find-string gone: dropped, not resolved (%s)" % cnt(d71), len(d71["dropped_gone"]) == 1 and not d71["resolved"])
MX7 = {"kind": "metadata", "pass": "existence", "sourceKey": "12 example l rev 100", "footnote": 3, "field": "year", "label": "[12 example l rev 100] Year should be 1991."}
d71 = run_cov([MX7], [], W7(metadata={"all": True}))
check("7th/1: existence-pass metadata: a file without the compared list: not rechecked, whatever `all` says (%s)" % cnt(d71), len(d71["not_rechecked"]) == 1)
d71 = run_cov([MX7], [], W7(metadata={"all": True, "checked": ["12 example l rev 100"]}))
check("7th/1: existence-pass metadata: its source compared again: resolved (%s)" % cnt(d71), len(d71["resolved"]) == 1)
SP7 = {fd.key_of(sp): dict(sp, key=fd.key_of(sp))}
d71 = fd.diff(SP7, {}, {"support": {"ran": True, "scope": "pincited"}}, {"support": {"ran": True, "scope": "pincited", "complete": True}})
check("7th/1: support: a current file without the list of units read: not rechecked (%s)" % cnt(d71), len(d71["not_rechecked"]) == 1 and not d71["resolved"])
d71 = fd.diff(SP7, {}, {}, {"support": {"ran": True, "scope": "pincited", "read": [{"source": "Doe", "claim": "X"}]}})
check("7th/1: support: the unit read again: resolved (%s)" % cnt(d71), len(d71["resolved"]) == 1)

# 7th/2. An absent location is not a place shared with a stated one; distinct unread locations are
# distinct (no lowercasing).
FA7 = {"kind": "form", "location": "appendix ?", "find": "Arbor v Vale", "problem": "missing period after v", "label": "missing period"}
FB7 = {k: v for k, v in FA7.items() if k != "location"}
PF7 = P7([2], form={"all": False})
for name, prev, cur in (("old 'appendix ?', current absent", FA7, FB7), ("old absent, current 'appendix ?'", FB7, FA7),
                        ("'fn. A' then 'fn. a'", dict(FA7, location="fn. A"), dict(FA7, location="fn. a"))):
    d72 = run_cov([prev], [cur], PF7)
    check("7th/2: partial run, %s: not paired; one new, one not rechecked (%s)" % (name, cnt(d72)),
          not d72["still_open"] and len(d72["new"]) == 1 and len(d72["not_rechecked"]) == 1)
d72 = run_cov([FA7], [dict(FA7)], PF7)
check("7th/2: control: the same location on both sides: still open (%s)" % cnt(d72), len(d72["still_open"]) == 1)

# 7th/3. The unchanged-pin branch needs the quotation once in each draft too: an inserted note 1
# repeating the words and pin, judged right, says nothing about the original moved to note 2.
P8047 = dict(PINQ, pin="804")
pc7 = C5([], occ=[O5(1, pin="804")])
d73 = run_cov([P8047], [], C5([E5(1, pin="804")], occ=[O5(1, pin="804"), O5(2, pin="804")]), prev_cov=pc7)
check("7th/3: the same words and pin at notes 1 and 2 now, only note 1 judged right: not resolved (%s)" % cnt(d73),
      not d73["resolved"] and len(d73["not_rechecked"]) == 1)
d73 = run_cov([P8047], [], C5([E5(1, pin="804")], occ=[O5(1, pin="804")]), prev_cov=pc7)
check("7th/3: control: the quotation once in each draft, judged right at its note: resolved (%s)" % cnt(d73), len(d73["resolved"]) == 1)
d73 = run_cov([P8047], [], C5([E5(1, pin="804")], occ=[O5(1, pin="804")], partial=True, footnotes=[1]), prev_cov=pc7)
check("7th/3: the same, on a partial run: not rechecked (%s)" % cnt(d73), len(d73["not_rechecked"]) == 1)
d73 = run_cov([P8047], [], C5([E5(1, pin="804")], occ=[O5(1, pin="804"), O5(1, pin="804")]), prev_cov=pc7)
check("7th/3: the same words and pin twice at note 1, one entry: not resolved (%s)" % cnt(d73), not d73["resolved"])
d73 = run_cov([P8047], [], C5([E5(1, pin="804"), E5(2, pin="804")], occ=[O5(1, pin="804"), O5(2, pin="804")]), prev_cov=pc7)
check("7th/3: at notes 1 and 2, both judged right: whichever is the complaint's, it was judged right: resolved (%s)" % cnt(d73), len(d73["resolved"]) == 1)

# 7th/4. The drop probe reads Markdown as rendered and any spelling of the note word.
MD7 = "Body.[^1] More.[^2] Last.[^3]\n\n[^1]: Lena Birch, Tides, 9 Example L. Rev. 1 (1999).\n[^2]: Nova Vale, Ferry Rights, 30 Example L.J. 5 (2010).\n[^3]: %s\n"
PS7 = P7([1], supra={"all": False})
for note3 in ("[Arbor](https://court.example/A_(B)), supra note 3.", "Arbor, supra n. 3.", "Arbor, supra nn. 3–4.", "Arbor, *supra*, note 3.",
              "Arbor, supra fn. 3.", "[Arbor](<https://court.example/a b>), supra note 3.", "Arbor, supra n.3."):
    d74 = run_cov([dict(SU7, supraNote=3)], [], PS7, draft=MD7 % note3)
    check("7th/4: partial run, note 3 reads %r: not dropped (%s)" % (note3, cnt(d74)), d74["dropped_gone"] == [] and len(d74["not_rechecked"]) == 1 and d74["drop_check"]["ran"])
d74 = run_cov([dict(SU7, supraNote=3)], [], PS7, draft=MD7 % "Vale, supra n. 3.")
check("7th/4: control: Arbor gone from the reference: dropped (%s)" % cnt(d74), len(d74["dropped_gone"]) == 1)
MOSSQ = "custom binds the harbor master more firmly than any written rule of the port"
QU7 = {"kind": "quote", "footnote": 3, "verdict": "mismatch", "quote": MOSSQ, "source": "https://journal.example/moss", "ledgerKey": "40 example l j 200", "label": "mismatch"}
MDQ = "Vale wrote that it matters.[^1]\n\n[^1]: Vera Vale, River Law, 30 Example L. Rev. 100, 104 (2010).\n"
d74 = run_cov([QU7], [], P7([1], quote={"all": False, "checked": []}), draft=MDQ)
check("7th/4: a quotation whose source is a URL, with its ledger key: words and key gone: dropped (%s)" % cnt(d74), len(d74["dropped_gone"]) == 1)
d74 = run_cov([QU7], [], P7([1], quote={"all": False, "checked": []}), draft=MDQ + "More.[^2]\n\n[^2]: Mason Moss, Harbor Custom, 40 Example L.J. 200 (2015).\n")
check("7th/4: the same, the source still cited: not dropped (%s)" % cnt(d74), d74["dropped_gone"] == [])
d74 = run_cov([{k: v for k, v in QU7.items() if k != "ledgerKey"}], [], P7([1], quote={"all": False, "checked": []}), draft=MDQ)
check("7th/4: a URL source and no ledger key: never dropped, as before (%s)" % cnt(d74), d74["dropped_gone"] == [])
d74 = run_cov([dict(QU7, ledgerKey="moss harbor custom")], [], P7([1], quote={"all": False, "checked": []}), draft=MDQ)
check("7th/4: a URL source and a ledger key that is not a reporter citation: never dropped (%s)" % cnt(d74), d74["dropped_gone"] == [])

# 7th/5. Scaling: the drop check and the draft's own-text check search the draft once for every
# probe together, so the time grows with the draft plus the probes, not with their product.
import random  # noqa: E402
rnd = random.Random(7)
VOC = ["harbor", "tide", "mill", "river", "court", "ferry", "bell", "dusk", "port", "rule", "custom", "survey"]


def _scale(n):
    words = " ".join(rnd.choice(VOC) for _ in range(n * 60))
    draft = "Body.[^1]\n\n[^1]: %s\n" % words
    prev = [{"kind": "supra", "footnote": 1, "claims": "Zq%05dx" % i, "supraNote": 2, "label": "s%d" % i} for i in range(n)]
    cur = [{"kind": "form", "footnote": 1, "find": " ".join(words.split()[i * 7:i * 7 + 6]), "problem": "p%d" % i, "label": "f%d" % i} for i in range(n)]
    return lambda: run_cov(prev, cur, P7([1], supra={"all": False}, form={"all": False}), draft=draft)


_growth_check("7th/5", (150, 300, 600, 1200), "distinct absent probes over a draft growing alike",
              _growth(_scale, (150, 300, 600, 1200)), digits=2)
check("7th/5: one search finds every probe: the batch answers as the probes one by one would",
      fd.find_all("abcdefgh|xyz", ["cde", "zz", "xyz", "h|x", "abcdefgh", ""]) == {"cde", "xyz", "h|x", "abcdefgh"})

# Quotation findings saved without what the comparison needs (2026-12-12, after the seventh review).
# The 1.6.44 export of a quotation finding (cite-check.workflow.js at 45d81fb) is exactly {kind,
# footnote, verdict, severity, quote (the DRAFT's words), source, label}: no sourceText, no pin
# identity, no field giving what the source says. So the rule stays as it is (a corrected
# misquotation cannot be shown to match the source), and the 'Not rechecked' line says why.
print("Quotation findings the comparison cannot resolve: the 'Not rechecked' line says why")
LEG_Q = {"kind": "quote", "footnote": 1, "verdict": "mismatch", "severity": "high", "quote": RIVER_BAD, "source": VALE7,
         "label": 'mismatch: "%s" — %s' % (RIVER_BAD[:100], VALE7[:60])}
LEG_P = {"kind": "quote", "footnote": 2, "verdict": "pincite_off", "severity": "medium", "quote": "the stones of the weir were laid in the spring",
         "source": VALE7, "label": "pincite_off: stones"}
WORDS_NOTE, PIN_NOTE = "saved without the source's words", "saved without its source key, pin and quotation hash"
WQ = W7(quote={"all": True, "checked": [QC(RIVER)]})


def nr_lines(md_):
    sec = md_.split("### Not rechecked", 1)
    return [ln for ln in sec[1].split("\n###", 1)[0].splitlines()[1:] if ln.startswith("- ")] if len(sec) == 2 else []


dl = run_cov([LEG_Q], [], WQ)
check("legacy: the corrected words judged on a whole run: still not rechecked, the rule unchanged (%s)" % cnt(dl),
      len(dl["not_rechecked"]) == 1 and not dl["resolved"])
mdl = fd.render({}, {"coverage": WQ}, dl)
check("legacy: its 'Not rechecked' line says it was saved without the source's words (%s)" % nr_lines(mdl),
      len(nr_lines(mdl)) == 1 and WORDS_NOTE in nr_lines(mdl)[0] and "1.6.44 or earlier" in nr_lines(mdl)[0])
# (2026-12-29) the label's straight quotation mark takes a backslash, so a smart-punctuation
# reader shows it straight, as the label has it
check("legacy: the line still opens with its place, kind and label", nr_lines(mdl)[0].startswith("- n.1 [quote: mismatch] mismatch: \\\"the river bends"))
check("legacy: the count paragraph says how many cannot be compared", "1 of them cannot be resolved by this comparison" in mdl)
check("legacy: the Markdown opens as the app requires", mdl.startswith("## Since the last report\n"))
check("legacy: the --json item is unchanged (no field added; the app carries it as it is)", dl["not_rechecked"][0] == dict(LEG_Q, key=fd.key_of(LEG_Q)))
dl = run_cov([LEG_P], [], WQ)
mdl = fd.render({}, {"coverage": WQ}, dl)
check("legacy pincite_off (no source key, pin or hash): not rechecked, and its line says why (%s)" % nr_lines(mdl),
      len(dl["not_rechecked"]) == 1 and len(nr_lines(mdl)) == 1 and PIN_NOTE in nr_lines(mdl)[0])
# what the comparison can resolve says nothing extra
dl = run_cov([dict(QM7S)], [], P7([1], quote={"all": False, "checked": [QC(RIVER)]}))
mdl = fd.render({}, {"coverage": P7([1])}, dl)
check("with sourceText, not rechecked on a partial run: no note (%s)" % nr_lines(mdl),
      len(nr_lines(mdl)) == 1 and WORDS_NOTE not in mdl and PIN_NOTE not in mdl and "cannot be resolved by this comparison" not in mdl)
PIN_T = dict(LEG_P, sourceKey="30 example l rev 100", pin="804", quoteHash="aa11bb22cc33")
dl = run_cov([PIN_T], [], WQ)
mdl = fd.render({}, {"coverage": WQ}, dl)
check("pincite_off with source key, pin and hash, not rechecked: no note (%s)" % nr_lines(mdl),
      len(nr_lines(mdl)) == 1 and PIN_NOTE not in mdl and WORDS_NOTE not in mdl)
for miss in ("sourceKey", "pin", "quoteHash"):
    dl = run_cov([{k: v for k, v in PIN_T.items() if k != miss}], [], WQ)
    check("pincite_off without %s: the line says why" % miss, PIN_NOTE in "".join(nr_lines(fd.render({}, {"coverage": WQ}, dl))))
dl = run_cov([dict(EX7)], [], W7(existence={"all": True, "checked": []}))
check("another kind, not rechecked: no note", WORDS_NOTE not in fd.render({}, {}, dl) and PIN_NOTE not in fd.render({}, {}, dl))
dl = run_cov([dict(LEG_Q, sourceText="   ")], [], WQ)
check("sourceText of spaces only: the line says why", WORDS_NOTE in "".join(nr_lines(fd.render({}, {"coverage": WQ}, dl))))
dl = run_cov([LEG_Q], [dict(LEG_Q, footnote=1)], WQ)
mdl = fd.render({}, {"coverage": WQ}, dl)
check("legacy finding reported again (still open): its line is unchanged, no note anywhere (%s)" % cnt(dl),
      len(dl["still_open"]) == 1 and WORDS_NOTE not in mdl)
dl = run_cov([LEG_Q, dict(LEG_P), dict(QM7S, footnote=3)], [], P7([9], quote={"all": False, "checked": []}))
mdl = fd.render({}, {"coverage": P7([9])}, dl)
check("three not rechecked, two not comparable: the count says 2 and only their lines carry a note (%s)" % nr_lines(mdl),
      "2 of them cannot be resolved by this comparison" in mdl and sum(1 for ln in nr_lines(mdl) if WORDS_NOTE in ln or PIN_NOTE in ln) == 2)

# The three generations through the command line, as the app runs it: gen 1 exported by 1.6.44;
# gen 2 the quotation corrected to the source's words (a whole 1.6.45 run judged it verbatim); gen 3
# unchanged. The app carries gen 2's --json not_rechecked list (key removed, carriedFrom added) into
# the previous file for the gen 3 comparison (CiteCheckFindings.withCarried).
FDP = os.path.join(HERE, "findings_diff.py")
G = lambda name, obj: (json.dump(obj, open(os.path.join(tmp, name), "w", encoding="utf-8")), os.path.join(tmp, name))[1]


def cli_runs(a, b, *extra):
    j = json.loads(subprocess.run([sys.executable, "-I", "-B", FDP, a, b, "--json", *extra], check=True, capture_output=True, text=True, encoding="utf-8").stdout)
    m = subprocess.run([sys.executable, "-I", "-B", FDP, a, b, *extra], check=True, capture_output=True, text=True, encoding="utf-8").stdout
    return j, m


COV3 = dict(W7(quote={"all": True, "checked": [QC(RIVER)]}), **{k: {"all": True, "checked": []} for k in ("existence", "case-metadata", "secondary", "supra")},
            form={"all": True}, metadata={"all": True, "checked": [], "verified": [], "occurrences": []})
DR1 = 'Vale wrote that "%s."[^1]\n\n[^1]: %s, 104 (2010).\n' % (RIVER_BAD, VALE7)
DR2 = 'Vale wrote that "%s."[^1]\n\n[^1]: %s, 104 (2010).\n' % (RIVER, VALE7)
DR3 = DR2 + "\n"
for n_, t_ in (("g1.md", DR1), ("g2.md", DR2), ("g3.md", DR3)):
    # bytes, so the file is the text snapshotSha256 is taken of (text mode writes CRLF on Windows)
    with open(os.path.join(tmp, n_), "wb") as f_:
        f_.write(t_.encode("utf-8"))
g1 = G("g1.json", {"snapshotSha256": sha(DR1.encode()), "date": "gen1", "items": [LEG_Q]})
g2 = G("g2.json", {"snapshotSha256": sha(DR2.encode()), "date": "gen2", "items": [], "coverage": COV3})
g3 = G("g3.json", {"snapshotSha256": sha(DR3.encode()), "date": "gen3", "items": [], "coverage": COV3})
j2, m2 = cli_runs(g1, g2)
check("3 gens: gen 2 (corrected): not rechecked, not resolved (%s)" % j2["counts"], j2["counts"]["not_rechecked"] == 1 and j2["counts"]["resolved"] == 0)
check("3 gens: gen 2 Markdown opens as the app requires and the line says why",
      m2.startswith("## Since the last report\n") and WORDS_NOTE in "".join(nr_lines(m2)))
check("3 gens: gen 2 --json: every not_rechecked item has kind; no dropped_gone or drop_check without --draft",
      all(i.get("kind") for i in j2["not_rechecked"]) and "dropped_gone" not in j2 and "drop_check" not in j2)
carried3 = [dict({k: v for k, v in i.items() if k != "key"}, carriedFrom="run-gen1") for i in j2["not_rechecked"]]
g2c = G("g2c.json", {"snapshotSha256": sha(DR2.encode()), "date": "gen2", "items": carried3, "coverage": COV3})
j3, m3 = cli_runs(g2c, g3)
check("3 gens: gen 3 with the carried list: not rechecked again, and the line still says why (%s)" % j3["counts"],
      j3["counts"]["not_rechecked"] == 1 and WORDS_NOTE in "".join(nr_lines(m3)) and m3.startswith("## Since the last report\n"))
j3n, m3n = cli_runs(g2, g3)
check("3 gens: gen 3 without the carried list: the finding is in no list (%s)" % j3n["counts"], not any(j3n["counts"].values()))
j3d, m3d = cli_runs(g2c, g3, "--draft", os.path.join(tmp, "g3.md"))
check("3 gens: gen 3 with --draft, a whole run that judged every quotation: the saved words are gone, so dropped (%s)" % j3d["counts"],
      j3d["counts"]["not_rechecked"] == 0 and len(j3d["dropped_gone"]) == 1 and j3d["drop_check"] == {"ran": True, "reason": None})

# Dropped when the quoted words are gone (follow-up, 2026-12-12). A complaint about the words
# (mismatch, not_found_in_sources) is dropped when the words it saved are no longer in the draft,
# whether or not the source's citation is: but only on a whole-draft run whose quotation pass
# judged every quotation (coverage.quote.all), because the saved `quote` is the resolve agent's
# echo ("the quoted text, echoed (short)"), not the extractor's text, and only a run that judged
# every quotation now in the draft would report the complaint again if that echo was not the
# draft's exact words.
print("A complaint about the words is dropped when those words are gone (whole run, every quotation judged)")
GONE_NOTE = "the quoted words, as saved, are no longer in the draft"
DRQ = lambda words, extra="": 'Vale wrote that "%s."[^1]%s\n\n[^1]: %s, 104 (2010).\n' % (words, extra, VALE7)


def dsec(md_, title="### Dropped"):
    sec = md_.split(title, 1)
    return [ln for ln in sec[1].split("\n###", 1)[0].splitlines()[1:] if ln.startswith("- ")] if len(sec) == 2 else []


WQ0 = W7(quote={"all": True, "checked": []})
for name, item in (("legacy shape", LEG_Q), ("new shape (ledger key, no sourceText)", dict(LEG_Q, ledgerKey="30 example l rev 100")),
                   ("new shape with sourceText, the corrected words not on checked", dict(QM7S, ledgerKey="30 example l rev 100"))):
    dw = run_cov([item], [], WQ0, draft=DRQ(RIVER))
    mdw = fd.render({}, {"coverage": WQ0}, dw)
    check("words: %s: corrected to the source's words, citation still there: dropped, not not rechecked (%s)" % (name, cnt(dw)),
          len(dw["dropped_gone"]) == 1 and not dw["not_rechecked"] and not dw["resolved"])
    check("words: %s: its Dropped line says the quoted words are gone, not that the source was rechecked (%s)" % (name, dsec(mdw)),
          len(dsec(mdw)) == 1 and GONE_NOTE in dsec(mdw)[0])
dw = run_cov([LEG_Q], [dict(LEG_Q, quote=RIVER, label="mismatch: new wording")], WQ0, draft=DRQ(RIVER))
check("words: the new wording still wrong: the current run's own finding is new, the old one dropped (%s)" % cnt(dw),
      len(dw["new"]) == 1 and len(dw["dropped_gone"]) == 1 and not dw["not_rechecked"])
dw = run_cov([LEG_Q], [], WQ0, draft=DRQ(RIVER_BAD))
check("words: still in the draft: not dropped, not rechecked (%s)" % cnt(dw), len(dw["not_rechecked"]) == 1 and not dw["dropped_gone"])
dw = run_cov([LEG_Q], [], WQ0, draft=DRQ(RIVER, ' Later: "%s."[^2]' % RIVER_BAD) + "[^2]: Id. at 105.\n")
check("words: moved to another note: not dropped (%s)" % cnt(dw), len(dw["not_rechecked"]) == 1 and not dw["dropped_gone"])
for name, words in (("one word changed", RIVER), ("one word deleted", RIVER.replace("slowly ", "")),
                    ("the last word changed", RIVER_BAD.replace("the sea", "the ocean"))):
    dw = run_cov([LEG_Q], [], WQ0, draft=DRQ(words))
    check("words: %s: dropped (%s)" % (name, cnt(dw)), len(dw["dropped_gone"]) == 1)
dw = run_cov([dict(LEG_Q, quote="river bends slowly")], [], WQ0, draft=DRQ(RIVER))
check("words: a quotation under 20 letters and digits: not dropped by this rule (%s)" % cnt(dw), not dw["dropped_gone"] and len(dw["not_rechecked"]) == 1)
dw = run_cov([dict(LEG_Q, quote="the river bends slowly toward...")], [], WQ0, draft=DRQ(RIVER_BAD))
check("words: a saved quotation cut with an ellipsis, the draft unchanged: not dropped (%s)" % cnt(dw), not dw["dropped_gone"])
dw = run_cov([dict(LEG_Q, quote="the river bends slowly toward the old")], [], WQ0, draft=DRQ(RIVER))
check("words: a saved quotation cut short without a mark, its words changed: dropped (%s)" % cnt(dw), len(dw["dropped_gone"]) == 1)
ELL = "the river bends slowly toward … before it reaches the sea"
dw = run_cov([dict(LEG_Q, quote=ELL)], [], WQ0, draft=DRQ(RIVER))
check("words: 'A … B' saved, A changed and B still there: not dropped (%s)" % cnt(dw), not dw["dropped_gone"])
dw = run_cov([dict(LEG_Q, quote=ELL.replace("…", ". . ."))], [], WQ0, draft=DRQ(RIVER))
check("words: 'A . . . B' saved, A changed and B still there: not dropped (%s)" % cnt(dw), not dw["dropped_gone"])
dw = run_cov([dict(LEG_Q, quote=ELL)], [], WQ0, draft=DRQ("the river turns slowly toward the old mill before it meets the ocean"))
check("words: 'A … B' saved, both changed: dropped (%s)" % cnt(dw), len(dw["dropped_gone"]) == 1)
dw = run_cov([dict(LEG_Q, quote="the river bends … the sea")], [], WQ0, draft=DRQ(RIVER))
check("words: 'A … B' saved with no part of 12 letters: not dropped (%s)" % cnt(dw), not dw["dropped_gone"])
dw = run_cov([dict(LEG_Q, quote="river bends … old mill … the sea")], [], WQ0, draft=DRQ(RIVER))
check("words: 'A … B … C' saved, 23 letters in all but no part of 12: not dropped (%s)" % cnt(dw), not dw["dropped_gone"])
dw = run_cov([dict(LEG_Q, quote="the river bends slowly toward the old mill … the sea")], [], WQ0, draft=DRQ(RIVER))
check("words: 'A … B' saved, A changed, B a short part still there (proves nothing): dropped (%s)" % cnt(dw), len(dw["dropped_gone"]) == 1)
dw = run_cov([LEG_Q], [], WQ0, draft="Vale wrote nothing quotable.[^1]\n\n[^1]: Another source, 9 Other L.J. 1 (2001).\n")
mdw = fd.render({}, {"coverage": WQ0}, dw)
check("words: words and citation both gone: dropped by the old rule, its line without the words note (%s)" % dsec(mdw),
      len(dsec(mdw)) == 1 and GONE_NOTE not in dsec(mdw)[0])
dw = run_cov([LEG_Q], [], P7([1], quote={"all": False, "checked": []}), draft=DRQ(RIVER))
mdw = fd.render({}, {"coverage": P7([1])}, dw)
check("words: a partial run: not dropped by this rule, and the line says a whole-draft run given the draft drops it (%s)" % nr_lines(mdw),
      not dw["dropped_gone"] and len(nr_lines(mdw)) == 1 and "whole-draft re-run" in nr_lines(mdw)[0])
dw = run_cov([LEG_Q], [], W7(quote={"all": False, "checked": []}), draft=DRQ(RIVER))
check("words: a whole run that did not judge every quotation: not dropped (%s)" % cnt(dw), not dw["dropped_gone"])
for verdict in ("pincite_off", "misattributed", "syllabus_quote", "superseded_source"):
    dw = run_cov([dict(LEG_Q, verdict=verdict)], [], WQ0, draft=DRQ(RIVER))
    check("words: %s (not about the words): not dropped by this rule (%s)" % (verdict, cnt(dw)), not dw["dropped_gone"])
dw = run_cov([{"kind": "treatment", "cite": "999 Zz. 1", "verdict": "mismatch", "quote": RIVER_BAD, "label": "t"}], [], WQ0, draft=DRQ(RIVER) + "999 Zz. 1\n")
check("words: another kind with a quote field and verdict 'mismatch': not dropped by this rule (%s)" % cnt(dw), not dw["dropped_gone"])
dw = run_cov([dict(LEG_Q, verdict="not_found_in_sources")], [], WQ0, draft=DRQ(RIVER))
check("words: not_found_in_sources, the words changed: dropped (%s)" % cnt(dw), len(dw["dropped_gone"]) == 1)
dw = run_cov([LEG_Q], [], WQ0)
check("words: no --draft: not dropped, not rechecked as before", len(dw["not_rechecked"]) == 1 and "dropped_gone" not in dw)
# the draft read at that place: words surviving only in a tracked deletion are not gone
DXQ = docx_bytes(R("Vale wrote that ") + '<w:del><w:r><w:delText>"%s."</w:delText></w:r></w:del>' % RIVER_BAD
                 + '<w:ins><w:r><w:t>"%s."</w:t></w:r></w:ins>' % RIVER + REF(1), [R("%s, 104 (2010)." % VALE7)])
_, _, dw = drop_run([LEG_Q], [], DXQ, coverage=WQ0, name="snapshot.docx")
check("words: the old words only in a pending tracked deletion: not dropped (%s)" % cnt(dw), dw["drop_check"]["ran"] and not dw["dropped_gone"])
dw = run_cov([LEG_Q], [dict(QM7, quote="the harbor master keeps the old ledger", verdict="mismatch", label="x")], WQ0, draft=DRQ(RIVER))
check("words: the draft lacks text the current run reported: the check does not run, nothing dropped (%s)" % cnt(dw),
      not dw["drop_check"]["ran"] and not dw["dropped_gone"] and len(dw["not_rechecked"]) == 1)
# three generations, the app's carry, with --draft at generation 2: generation 2 drops it, so
# nothing is carried and generation 3 does not list it
j2d, m2d = cli_runs(g1, g2, "--draft", os.path.join(tmp, "g2.md"))
check("3 gens --draft: gen 2 drops the corrected misquotation (%s)" % j2d["counts"],
      len(j2d["dropped_gone"]) == 1 and j2d["counts"]["not_rechecked"] == 0 and GONE_NOTE in "".join(dsec(m2d)))
check("3 gens --draft: the contract: Markdown opening, counts keys, drop_check",
      m2d.startswith("## Since the last report\n") and set(j2d["counts"]) == {"new", "still_open", "resolved", "not_rechecked", "renumbered", "dropped_gone"}
      and j2d["drop_check"] == {"ran": True, "reason": None} and all(i.get("kind") for i in j2d["dropped_gone"]))
carried3d = [dict({k: v for k, v in i.items() if k != "key"}, carriedFrom="run-gen1") for i in j2d["not_rechecked"]]
g2cd = G("g2cd.json", {"snapshotSha256": sha(DR2.encode()), "date": "gen2", "items": carried3d, "coverage": COV3})
j3dd, _ = cli_runs(g2cd, g3, "--draft", os.path.join(tmp, "g3.md"))
check("3 gens --draft: nothing carried, and gen 3 lists nothing (%s)" % j3dd["counts"], carried3d == [] and not any(j3dd["counts"].values()))

print("Text from the files is shown as text in the Markdown block (2026-12-29)")
import html as _html  # noqa: E402
import re as _re  # noqa: E402
import shutil  # noqa: E402

# What a reader merges into one run of text and then links or marks (cmark-gfm's autolinks, the
# app's own autolinker and footnote pass): it must never stand outside a code span.
LIVE = _re.compile(r"://|www\.|mailto:|xmpp:|\[\^|@\S", _re.I)


def read_md(md, first=True):
    """(text shown, problems) for Markdown that md_text wrote: a backslash escape shows its
    character, a code span its contents; anything a CommonMark/GFM reader would read as markup,
    smart punctuation or a link is a problem."""
    out, plain, problems, i = [], [], [], 0
    runs = {"-": 0, ".": 0}

    def flush():
        if LIVE.search("".join(plain)):
            problems.append("live text outside code: %r" % "".join(plain))
        plain.clear()

    if first and (md[:1] in ("-", "+") or _re.match(r"\d{1,9}[.)]", md)):
        problems.append("a block marker at the start")
    while i < len(md):
        c = md[i]
        if c in runs:
            runs[c] += 1
            if runs[c] >= fd.MD_RUNS[c]:
                problems.append("unescaped run of %r" % c)
        else:
            runs = {"-": 0, ".": 0}
        if c == "\\":
            if i + 1 >= len(md) or not (md[i + 1].isascii() and not md[i + 1].isalnum() and not md[i + 1].isspace()):
                problems.append("bare backslash at %d" % i)
                out.append(c)
                plain.append(c)
                i += 1
                continue
            out.append(md[i + 1])
            plain.append(md[i + 1])
            i += 2
            continue
        if c == "`":
            j = i
            while j < len(md) and md[j] == "`":
                j += 1
            fence, k = md[i:j], j
            while True:
                k = md.find(fence, k)
                if k == -1 or (md[k + len(fence):k + len(fence) + 1] != "`" and md[k - 1] != "`"):
                    break
                k += 1
            if k == -1:
                problems.append("unclosed code span at %d" % i)
                break
            body = md[j:k]
            if len(body) >= 2 and body[0] == " " and body[-1] == " " and body.strip(" "):
                body = body[1:-1]
            flush()
            out.append(body)
            i = k + len(fence)
            continue
        if c in fd.MD_ESCAPE or c in "\n\r":
            problems.append("unescaped %r at %d" % (c, i))
        out.append(c)
        plain.append(c)
        i += 1
    flush()
    return "".join(out), problems


def folded(s, limit=None):
    s = " ".join(str(s).split())
    return s[:limit].rstrip() if limit is not None else s


HOSTILE = {
    "an inline link": "see [the case](https://evil.example/x) at 5",
    "an image": "![seal](https://evil.example/seal.png)",
    "an autolink": "<https://evil.example/page>",
    "a bare address": "bare https://evil.example/a_b, www.evil.example, someone@evil.example and mailto:someone@evil.example",
    "a capitalised address": "HTTPS://EVIL.EXAMPLE and WWW.EVIL.EXAMPLE",
    "a line break, then a link reference definition": "a label\n[form]: https://evil.example",
    "a line break, then a heading and a list":
        "a label\n\n### Resolved (checked again, no longer reported)\n- n.3 [quote: mismatch] forged\n- n.4 [form] forged",
    "backticks": "use `code` and ``two`` and a lone ` here",
    "emphasis": "*star* _under_ **strong** __strong__ ~~struck~~ ~one~",
    "a footnote mark": "see [^1] and \\[^2\\]",
    "HTML and entities": "<b>bold</b> <!-- c --> &amp; &#64; &copy;",
    "a table row": "| a | b |\n| - | - |",
    "smart punctuation": "He said \"no\" -- twice... it's 'so' --- 1....",
    "carriage returns, tabs and Unicode line breaks": "one\r\ntwo\tthree\u2028four\u2029five\x0bsix\x0cseven",
    "an existing backslash": "a\\b \\* \\\\",
    "a block start": "# h",
}
for name, label in HOSTILE.items():
    md = fd.md_text(label, 160)
    shown, problems = read_md(md)
    check("label with %s: shows its text, folded (%r -> %r; %s)" % (name, label, md, problems or "clean"),
          shown == folded(label, 160) and not problems and "\n" not in md and "\r" not in md)
    ln = fd.line({"footnote": 7, "kind": "quote", "verdict": "mismatch", "label": label})
    check("label with %s: one list item, the label's Markdown after the kind" % name,
          ln == "- n.7 [quote: mismatch] " + md and len(ln.splitlines()) == 1)

# the first word of a value that begins a list item's text (a location) cannot start a block
STARTS = {"# heading": "\\# heading", "## two": "\\#\\# two", "> quoted": "\\> quoted", "- dash": "\\- dash",
          "-- two": "\\-\\- two", "+ plus": "\\+ plus", "* star": "\\* star", "1. one": "1\\. one",
          "12) twelve": "12\\) twelve", "1.5 not a list": "1\\.5 not a list", "=== x": "=== x", "  \n # indented": "\\# indented"}
for loc, want in STARTS.items():
    md = fd.md_text(loc)
    shown, problems = read_md(md)
    check("a value starting %r: %r, shown as written (%s)" % (loc, md, problems or "clean"),
          md == want and shown == folded(loc) and not problems)
check("only the first word's start is escaped: a later '- ', '+ ' or '1. ' is left alone",
      fd.md_text("x - y + z 1. w") == "x - y + z 1. w")
check("a location, footnote, kind and verdict are escaped too",
      fd.line({"location": "1. body\n# x", "kind": "form_x", "verdict": "*v*", "label": "l"}) == "- 1\\. body \\# x [form\\_x: \\*v\\*] l"
      and fd.line({"footnote": "5\n- n.6 [form] x", "kind": "quote", "label": "l"}) == "- n.5 - n.6 \\[form\\] x [quote] l")
check("a location of white space alone is '?'", fd.line({"location": " \n\t", "kind": "form", "label": "l"}) == "- ? [form] l")

# code spans: fenced longer than any backtick run in the word, padded when it starts or ends with one
for word, want in {"https://x.example": "`https://x.example`", "https://x.example/`a`": "`` https://x.example/`a` ``",
                   "``www.x.example": "``` ``www.x.example ```", "a`b@c.example": "``a`b@c.example``"}.items():
    shown, problems = read_md(fd.md_text(word))
    check("address word %r: %r, shown as written" % (word, fd.md_text(word)),
          fd.md_text(word) == want and shown == word and not problems)
# (review) an '@' with a character after it is a code span even at the word's start: line() writes
# 'n.' right before a footnote value, and 'n.@evil.example' is an e-mail address to a GFM reader
check("an '@' at a word's start is a code span; at its end, or alone, it is text",
      fd.md_text("@x y@ @") == "`@x` y@ @" and read_md(fd.md_text("@x y@ @")) == ("@x y@ @", []))
for fn_ in ("@evil.example", "@evil.example.com"):
    ln = fd.line({"footnote": fn_, "kind": "q", "label": "l"})
    check("a footnote %r: written as a code span after 'n.' (%r)" % (fn_, ln), ln == "- n.`%s` [q] l" % fn_)
    ln = fd.line({"footnote": 7, "kind": "q", "label": fn_})
    check("a label %r: a code span (%r)" % (fn_, ln), ln == "- n.7 [q] `%s`" % fn_)

# (review) a word starting with '^' is a code span: line() writes '[' right before a kind, and a
# kind of '^1' would otherwise give '[\^1]', a footnote mark to a reader that drops the backslash
for item, want in (({"footnote": 7, "kind": "^1", "label": "l"}, "- n.7 [`^1`] l"),
                   ({"footnote": 7, "kind": "^1", "verdict": "^2", "label": "^3 x^4"}, "- n.7 [`^1`: `^2`] `^3` x\\^4"),
                   ({"location": "^5", "kind": "form", "label": "^"}, "- `^5` [form] `^`")):
    ln = fd.line(item)
    check("a word starting with '^' in %r: a code span (%r)" % (item, ln), ln == want)
check("'^1', '^' and '^3 x^4' read back as written, nothing live",
      all(read_md(fd.md_text(v)) == (v, []) for v in ("^1", "^", "^3 x^4")))

# (review) explicit bidirectional controls are removed from every value: unseen, they reorder how
# the rest of the line displays, the script's own text included
BIDI = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
check("a label 'abc \\u202edlrow': the override is removed", fd.md_text("abc \u202edlrow") == "abc dlrow")
check("every explicit bidi control is removed, one at a time and all together",
      all(fd.md_text("a%sb" % c) == "ab" for c in BIDI) and fd.md_text("x" + BIDI + "y") == "xy")
check("a value of nothing but bidi controls and spaces is empty", fd.md_text(BIDI + " " + BIDI) == "")
check("a bidi control between two spaces leaves one space", fd.md_text("a \u202e b") == "a b")
check("the cut counts characters after the removal",
      fd.md_text("\u202e" * 10 + "abcdef", 3) == "abc")
ln = fd.line({"footnote": "1\u202e", "kind": "\u2066quote", "verdict": "mis\u202ematch",
              "location": "p\u200f.2", "label": "abc \u202edlrow"})
check("a line with bidi controls in footnote, kind, verdict and label: all removed (%r)" % ln,
      ln == "- n.1 [quote: mismatch] abc dlrow" and not any(c in ln for c in BIDI))
check("other format characters are kept (the zero-width joiner and no-break space)",
      fd.md_text("a\u200db") == "a\u200db")
bp = {"snapshotSha256": "\u202e" + "c" * 64, "date": "2026-12-01\u202e", "items": []}
bc = {"snapshotSha256": "d" * 64, "date": "\u20662026-12-29", "items": [
          {"kind": "form", "footnote": 5, "find": "x", "problem": "p", "label": "abc \u202edlrow"}],
      "coverage": {"partial": True, "footnotes": ["5\u202e"], "form": {"all": False}, "existence": {"all": False, "checked": []}}}
bpp, bcp = os.path.join(tmp, "bidi_prev.json"), os.path.join(tmp, "bidi_cur.json")
for path, obj in ((bpp, bp), (bcp, bc)):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh)
bj, bm = cli_runs(bpp, bcp)
check("bidi block: no control in the Markdown; date, SHA-256 and footnote list cleaned",
      not any(c in bm for c in BIDI) and "Previous report: 2026-12-01 (draft SHA-256 cccccccccccc)" in bm
      and "- n.5 [form] abc dlrow" in bm)
check("bidi block: --json keeps the label as the file has it", [i["label"] for i in bj["new"]] == ["abc \u202edlrow"])

# the cut: white space folded first, then 160 characters, then escaped (the Markdown may be longer)
long_label = ("word_with_underscores " * 4 + "\n") * 4
md = fd.md_text(long_label, 160)
check("a long label: folded, cut at 160 characters, then escaped",
      read_md(md)[0] == folded(long_label, 160) and len(folded(long_label, 160)) == 160 and len(md) > 160)
check("an address cut at 160 characters stays a code span",
      read_md(fd.md_text("x " * 75 + "https://evil.example/long/path", 160)) == (folded("x " * 75 + "https://evil.example/long/path", 160), []))

ORDINARY = ["Smith v. Jones, 123 F.3d 456, 460 (2d Cir. 1999) \u2014 pin 460 not found in the opinion",
            "n.12 mismatch", "case name not italicized in citation clause", "Id. at 5; see also 42 U.S.C. \u00a7 1983 (2018)",
            "Year 1998 should be 1999 (per the reporter)", "\u201ccurly\u201d quotes, an en dash \u2013 and an ellipsis \u2026 stay"]
check("an ordinary label is unchanged, byte for byte", all(fd.md_text(o, 160) == o for o in ORDINARY))
check("an ordinary label with a character to escape changes only there",
      fd.md_text("Smith's 1--2 at *5*") == "Smith\\'s 1\\-\\-2 at \\*5\\*")

# the whole block, through the command line: hostile labels, a hostile date and a hostile footnote
# list; the block keeps its own headings, one list item per finding, and --json is unchanged
HL = HOSTILE["a line break, then a heading and a list"]
hp = {"snapshotSha256": "a" * 64 + "\n## Since the last report", "date": "2026-12-01\n### New since last report\n- n.1 [form] forged",
      "items": [{"kind": "existence", "footnote": 2, "cite": "9 U.S. 9", "label": HL},
                {"kind": "form", "footnote": 3, "find": "x", "problem": "p", "label": HOSTILE["an inline link"]}]}
hc = {"snapshotSha256": "b" * 64, "date": "2026-12-29", "items": [
          {"kind": "form", "footnote": 3, "find": "x", "problem": "p", "label": HOSTILE["an inline link"]},
          {"kind": "form", "footnote": 4, "find": "y", "problem": "q", "label": HOSTILE["a line break, then a link reference definition"]}],
      "coverage": {"partial": True, "footnotes": [3, "4\n### Resolved (checked again, no longer reported)"],
                   "form": {"all": False}, "existence": {"all": False, "checked": []}}}
hpp, hcp = os.path.join(tmp, "hostile_prev.json"), os.path.join(tmp, "hostile_cur.json")
for path, obj in ((hpp, hp), (hcp, hc)):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh)
hj, hm = cli_runs(hpp, hcp)
heads = [ln for ln in hm.splitlines() if ln.startswith("#")]
items_ = [ln for ln in hm.splitlines() if ln.startswith("- ")]
check("hostile block: only the script's own headings (%s)" % heads,
      heads == ["## Since the last report", "### New since last report", "### Still open",
                "### Resolved (checked again, no longer reported)", "### Not rechecked (coverage not established)"])
check("hostile block: one list item per finding, and '- none' for the empty section (%s)" % items_,
      len(items_) == 4 and items_.count("- none") == 1)
check("hostile block: no line of the block begins a definition, a heading or a list but the script's own",
      all(ln.startswith(("- n.", "- none", "### ", "## ", "Previous report: ", "1 new", "1 finding", "This run was")) or not ln.strip()
          for ln in hm.splitlines()))
check("hostile block: the date, SHA-256 and footnote list are escaped and folded",
      "Previous report: 2026-12-01 \\#\\#\\# New since last report - n.1 \\[form\\] forged (draft SHA-256 aaaaaaaaaaaa)" in hm
      and "footnotes 3, 4 \\#\\#\\# Resolved (checked again, no longer reported))" in hm)
check("hostile block: --json keeps each label as the file has it, line breaks and all",
      [i["label"] for i in hj["new"]] == [HOSTILE["a line break, then a link reference definition"]]
      and [i["label"] for i in hj["not_rechecked"]] == [HL] and [i["label"] for i in hj["still_open"]] == [HOSTILE["an inline link"]])

# a real CommonMark/GFM reader, when there is one (pandoc, with smart punctuation as the app's reader)
PANDOC = shutil.which("pandoc")
if PANDOC:
    def gfm(md):
        return subprocess.run([PANDOC, "-f", "gfm+smart", "-t", "html", "--wrap=none"], input=md, check=True,
                              capture_output=True, text=True, encoding="utf-8").stdout

    def text_of(h):
        return _html.unescape(_re.sub(r"<[^>]*>", "", h)).strip()

    defs = "\n\n[form]: https://evil.example/def\n[the case]: https://evil.example/ref\n[^1]: a note\n[^2]: a note\n"
    for name, label in HOSTILE.items():
        ln = fd.line({"footnote": 7, "kind": "quote", "verdict": "mismatch", "label": label})
        h = gfm(ln + defs)
        body = h.split("<section", 1)[0]
        tags = set(_re.findall(r"<(/?[a-z0-9]+)", body))
        check("pandoc gfm+smart, label with %s: one list item showing 'n.7 [quote: mismatch] ' and the folded label (%s)"
              % (name, sorted(tags)),
              body.count("<li>") == 1 and tags <= {"ul", "/ul", "li", "/li", "code", "/code", "p", "/p"}
              and text_of(body.split("<li>")[1].split("</li>")[0]) == "n.7 [quote: mismatch] " + folded(label, 160))
    for loc in STARTS:
        h = gfm(fd.line({"location": loc, "kind": "form", "label": "l"}))
        check("pandoc gfm+smart, location %r: one plain list item" % loc,
              h.count("<li>") == 1 and set(_re.findall(r"<(/?[a-z0-9]+)", h)) <= {"ul", "/ul", "li", "/li"}
              and text_of(h) == folded(loc) + " [form] l")
    # (review) an address after the script's own 'n.', and as a label
    for fn_ in ("@evil.example", "@evil.example.com"):
        for item, want in (({"footnote": fn_, "kind": "q", "label": "l"}, "n.%s [q] l" % fn_),
                           ({"footnote": 7, "kind": "q", "label": fn_}, "n.7 [q] %s" % fn_)):
            h = gfm(fd.line(item))
            check("pandoc gfm+smart, %r: no link, shown as written (%r)" % (item, h.strip()),
                  "<a " not in h and h.count("<li>") == 1 and text_of(h) == want)
    # (review) a kind of '^1' right after the script's own '[', with the note defined below
    for item, want in (({"footnote": 7, "kind": "^1", "label": "l"}, "n.7 [^1] l"),
                       ({"footnote": 7, "kind": "^1", "verdict": "^2", "label": "^1 x^2"}, "n.7 [^1: ^2] ^1 x^2")):
        h = gfm(fd.line(item) + defs).split("<section", 1)[0]
        check("pandoc gfm+smart, %r: shown as text, no footnote mark or link (%r)" % (item, h.strip()),
              "<a " not in h and "<sup" not in h and h.count("<li>") == 1 and "<code>^1</code>" in h
              and set(_re.findall(r"<(/?[a-z0-9]+)", h)) <= {"ul", "/ul", "li", "/li", "code", "/code", "p", "/p"}
              and text_of(h.split("<li>")[1].split("</li>")[0]) == want)
    h = gfm(hm)
    check("pandoc gfm+smart, the hostile block: 1 h2, 4 h3, 4 list items, no link",
          h.count("<h2") == 1 and h.count("<h3") == 4 and h.count("<li>") == 4 and "<a " not in h)
else:
    print("(pandoc not found: the rendering checks with a real reader were not run)")

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

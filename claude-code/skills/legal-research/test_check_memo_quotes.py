#!/usr/bin/env python3
"""Checks for check_memo_quotes.py (2026-11-16), offline: a small memo, local source texts named by
reporter cite, and the cite-check skill's verifier. Covers which source each quotation is checked
against (footnote, Id., short form, blockquote, table cell), the pin comparison, a quotation that
is not in its source, a citation with no source, and the addendum.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "check_memo_quotes.py"
fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


ALPHA = ("Syllabus of the case.\n\f"
         "The statute is to be read as a whole, and its words taken in their ordinary sense.\n\f"
         "We hold that the rule applies only where the text is truly unclear after every\ntool of construction has been used.\n\f"
         "Justice Roe, dissenting. The Court today rewrites the statute.\n")
BETA = "Opening matter. <<pg. 41>> A penal law is construed strictly, but not so as to defeat the plain intent. <<pg. 42>> The remedy is for Congress.\n"

MEMO = """# Title

## 1. Analysis

The Court said the statute's words are "taken in their ordinary sense."[^1] It then held that the rule "applies only where the text is truly unclear."[^2] The dissent said the Court "rewrites the statute."[^3] An older case says a penal law "is construed strictly, but not so as to defeat the plain intent."[^4] One opinion reportedly says "lenity is dead and buried in this circuit."[^1] A third case says "nothing can be known of this."[^5]

In the Court's words:[^2]

> We hold that the rule applies only where the text is truly unclear after every tool of construction has been used.

| Case | Wording |
|---|---|
| *Beta* | "The remedy is for Congress" |

[^1]: *Alpha v. Beta*, 500 U.S. 10, 11 (1991), https://example.org/alpha.
[^2]: *Id.* at 13.
[^3]: *Alpha*, 500 U.S. at 13 (Roe, J., dissenting).
[^4]: *Beta v. Gamma*, 90 U.S. 40, 41 (1875).
[^5]: *Delta v. Epsilon*, 300 U.S. 5, 6 (1937).

## Table of Authorities

| *Alpha v. Beta*, 500 U.S. 10 (1991) | "not a quotation to check" |

---

Production details: test.
"""

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "cases").mkdir()
    (d / "cases" / "Alpha v. Beta, 500 U.S. 10 (1991).txt").write_text(ALPHA, encoding="utf-8")
    (d / "cases" / "Beta v. Gamma, 90 U.S. 40 (1875).txt").write_text(BETA, encoding="utf-8")
    memo = d / "memo.md"
    memo.write_text(MEMO, encoding="utf-8")

    def run(*extra):
        p = subprocess.run([sys.executable, str(SCRIPT), str(memo), "--sources", str(d / "cases"), "--workdir", str(d / "work"), *extra], capture_output=True, text=True)
        try:
            return p.returncode, json.loads(p.stdout)
        except ValueError:
            return p.returncode, {"raw": p.stdout + p.stderr}

    code, out = run()
    rows = {r["opening"]: r for r in out.get("rows", [])}
    row = lambda start: next((r for k, r in rows.items() if k.startswith(start)), {})

    print("which source, and which page")
    check(code == 0 and out.get("quotations") == 8, "eight quotations found; the Table of Authorities is not searched (%s)" % out.get("quotations"))
    r = row("taken in their ordinary")
    check(r.get("status") == "verbatim" and r.get("page") == 11 and r.get("pin") == "matches", "a footnoted quotation: found, page from the file's page breaks, pin matches")
    r = row("applies only where")
    check(r.get("status") == "verbatim" and r.get("page") == 12 and r.get("pin") == "differs",
      "an Id. note resolves to the case above it; a closing period the source lacks does not defeat the match; a wrong pin is reported (memo 13, found 12)")
    r = row("rewrites the statute")
    check(r.get("status") == "verbatim" and r.get("page") == 13 and r.get("pin") == "matches", "a short form (500 U.S. at 13) resolves to the full cite")
    r = row("is construed strictly")
    check(r.get("status") == "verbatim" and r.get("page") == 41 and r.get("pin") == "matches", "explicit page marks in a text source give the page")
    r = row("We hold that the rule")
    check(r.get("status") == "verbatim" and r.get("page") == 12 and r.get("citedTo") == "n.2", "a blockquote takes the footnote on the line that introduces it, and matches across a line break")

    print("what is not confirmed")
    r = row("lenity is dead")
    check(r.get("status") == "not_found" and [n["opening"][:14] for n in out["notFound"]] == ["lenity is dead"], "a quotation that is not in its source is reported as not found, and it is the only one")
    r = row("nothing can be known")
    check(r.get("status") == "no_source" and any("300 U.S. 5" in m for m in out["noSource"]), "a citation with no copy available is listed, not guessed at")
    r = row("The remedy is for Congress")
    check(r.get("status") == "found_elsewhere" and "90 U.S. 40" in (r.get("checkedAgainst") or "") and r.get("page") == 42,
          "a table cell with no citation is searched for in the memo's sources and reported with where it was found")
    check(sorted(p["opening"][:12] for p in out["pinDiffers"]) == ["We hold that", "applies only"], "pinDiffers lists exactly the two quotations on the wrongly pinned page")

    print("addendum")
    code, out = run("--append")
    text = memo.read_text(encoding="utf-8")
    at, prod = text.find("## Addendum: quotation check against the sources"), text.find("\n---\n\nProduction details")
    check(code == 0 and out.get("appended") and 0 < at < prod and text.endswith("Production details: test.\n"), "the addendum goes before the Production details block, which stays last")
    check("| NOT FOUND |" in text and "| Verbatim |" in text and text.count("\n| ") >= 10, "it tabulates every quotation with its result")
    body_before, body_after = MEMO[: MEMO.find("\n---\n\nProduction details")], text[:at]
    check(body_after.rstrip("\n") == body_before.rstrip("\n"), "nothing above it is changed")
    code, out = run("--append")
    check(code == 2 and text == memo.read_text(encoding="utf-8"), "a second --append is refused and leaves the memo alone")

# 2026-11-30, after the first live run: the run's own readers keep the text they read, and the
# check uses it (so a memorandum or an order with no reporter cite can be checked through the URL
# in its footnote); a quotation is placed in the opinion it sits in; a renumbered "Supra note N"
# finds its source; a pin that is a long range is flagged; Op. O.L.C. is a reporter.
GAMMA = ("GRIFFITH, Circuit Judge:\nSee Raines v. Byrd, 521 U.S. 811, 832 (1997) (Souter, J., joined by\nGinsburg, J., concurring in the judgment)). That risk is real.\nWe express no view on the merits of the claim.\n\f"
         "The committee lacks a cause of action here.\n\f"
         "ROGERS, Circuit Judge, dissenting:\nThe court today closes the courthouse door to the House.\n")
MEMOFILE = "Memorandum for the Deputy.\nCongress may not compel him to appear before it.\n\fClose advisers are an extension of the President.\n"
OLC = "Immunity of the Former Counsel.\n<<pg. 192>> The immunity is derivative of the President's own.\n"
MEMO2 = """# Title

## 1. Analysis

The panel said: "We express no view on the merits of the claim."[^1] The dissent said the court "closes the courthouse door to the House."[^2] A 1982 memorandum said "Congress may not compel him to appear before it."[^3] It called advisers "an extension of the President."[^4] The 2007 opinion calls the immunity "derivative of the President's own."[^5]

[^1]: *Gamma v. Delta*, 600 F.3d 100, 101 (9th Cir. 2010) (Rogers, J., dissenting).
[^2]: *Id.* at 102.
[^3]: Mem. for the Deputy from the Assistant, at 1 (July 29, 1982), https://example.org/memo/dl.
[^4]: *Supra* note 3, at 2.
[^5]: *Immunity of the Former Counsel*, 31 Op. O.L.C. 191, 191-99 (2007).

---

Production details: test.
"""

print("the run's own source texts, whose words, supra notes, wide pins")
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "kept").mkdir()
    # the opinion was saved in two pages under one prefix; the run named the second
    (d / "kept" / "lr-t-rd-abc-text.txt").write_text(GAMMA.split("\f")[0] + "padding to pass the size floor. " * 8, encoding="utf-8")
    for name, text in (("lr-t-rd-abc-text2.txt", "\f".join(GAMMA.split("\f")[1:])), ("memo.txt", MEMOFILE), ("olc.txt", OLC)):
        (d / "kept" / name).write_text(text + "padding to pass the size floor. " * 8, encoding="utf-8")
    entries = [{"citation": "Gamma v. Delta, 600 F.3d 100 (9th Cir. 2010)", "url": "https://example.org/gamma", "file": str(d / "kept" / "lr-t-rd-abc-text2.txt")},
               {"citation": "Mem. for the Deputy from the Assistant (July 29, 1982)", "url": "https://example.org/memo/dl/", "file": str(d / "kept" / "memo.txt")},
               {"citation": "Immunity of the Former Counsel, 31 Op. O.L.C. 191 (2007)", "url": "", "file": str(d / "kept" / "olc.txt")},
               {"citation": "A file that is gone", "url": "https://example.org/gone", "file": str(d / "kept" / "gone.txt")}]
    (d / "run.output").write_text(json.dumps({"result": json.dumps({"memo": "x", "sourceTexts": entries})}), encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps(entries), encoding="utf-8")
    memo = d / "memo.md"
    memo.write_text(MEMO2, encoding="utf-8")

    def run2(*extra):
        p = subprocess.run([sys.executable, str(SCRIPT), str(memo), "--workdir", str(d / "work"), *extra], capture_output=True, text=True)
        try:
            return p.returncode, json.loads(p.stdout)
        except ValueError:
            return p.returncode, {"raw": p.stdout + p.stderr}

    code, out = run2()
    check(code == 0 and out["counts"] == {"no_source": 5}, "with no copies, nothing can be checked (%s)" % out.get("counts"))
    code, out = run2("--run-output", str(d / "run.output"))
    rows = {r["opening"][:18]: r for r in out.get("rows", [])}
    ok = lambda r: r.get("status") in ("verbatim", "normalized", "altered")
    check(code == 0 and sum(ok(r) for r in out["rows"]) == 5 and out["runSources"] == {"listed": 4, "usable": 3, "note": None},
          "with the run's output, all five are checked against the texts its readers kept (%s, %s)" % (out.get("counts"), out.get("runSources")))
    r = rows["Congress may not c"]
    check(ok(r) and "the run's own copy: memo.txt" in r["checkedAgainst"] and r["checkedAgainst"].startswith("Mem. for the Deputy"), "a memorandum with no reporter cite is found through the URL in its footnote")
    check(ok(rows["an extension of th"]) and "memo.txt" in rows["an extension of th"]["checkedAgainst"], "a note that says Supra note 3 is checked against note 3's source")
    check(rows["an extension of th"].get("page") is None and rows["an extension of th"].get("pin") == "page unknown",
          "and no page is reported from a kept copy that has page breaks but no printed page numbers")
    r = rows["derivative of the "]
    check(ok(r) and r["sources"] == ["31 Op. O.L.C. 191"] and r.get("pinWide") == "191-199" and [x["opening"][:10] for x in out["pinTooWide"]] == ["derivative"],
          "an Op. O.L.C. cite is a key, and a quotation pinned to nine pages is flagged (%s)" % r.get("pinWide"))
    r = rows["We express no view"]
    check(ok(r) and r.get("attribution", "").startswith("differs: the footnote's parenthetical says '(Rogers, J., dissenting)'") and len(out["attributionDiffers"]) == 1,
          "words from the opinion of the court under a dissent parenthetical are flagged (%s)" % r.get("attribution", "")[:60])
    check(rows["closes the courtho"].get("attribution") == "consistent", "words from the dissent, in a sentence that says so, are not")
    memo.write_text(MEMO2.replace("The dissent said the court", "The court said it").replace(" (Rogers, J., dissenting).", "."), encoding="utf-8")
    code, out = run2("--manifest", str(d / "manifest.json"))
    flagged = [x for x in out["attributionDiffers"]]
    check(len(flagged) == 1 and flagged[0]["opening"].startswith("closes the courthouse") and "ROGERS, Circuit Judge, dissenting" in flagged[0]["attribution"],
          "words from a dissent that neither the sentence nor the footnote attributes to it are flagged (%s)" % [f["opening"][:20] for f in flagged])
    code, out = run2("--manifest", str(d / "manifest.json"), "--append")
    check("WHOSE WORDS: the words are in a separate opinion" in memo.read_text(encoding="utf-8"), "and the addendum says so in that quotation's row")

# Which source a note means when it also names another one (second live run, 2026-11-30: 18
# quotations paired with the source inside a "(quoting ...)", and two reported NOT FOUND for it).
GAMMA = ("Opinion of the offce.\n\fThe adviser acts in an offcial capacity and is the frst to confer with the President.\n\f"
         "As the older case put it, a penal law is construed strictly. The immunity is derivative of the President's own.\n"
         "The court must balance the power of Congress to investigate with the need of the President to have\n\n"
         "1 A footnote at the foot of the page.\n12\nadvisers who are immune from process. But the adviser shall appear, without fail, when summoned by the House.\n")
MEMO3 = """# Title

## 1. Analysis

The opinion says the adviser "acts in an official capacity and is the first to confer with the President."[^1] It borrowed the point that a penal law "is construed strictly."[^2] It added that the immunity "is derivative of the President's own."[^3] The older case says "The remedy is for Congress."[^4] By its short name, the opinion says the adviser "acts in an official capacity."[^5] And again that it "is derivative of the President's own."[^6] It spoke of the need to "balance the power of Congress to investigate with the need of the President to have advisers who are immune from process."[^7] It did not say "the adviser shall appear when summoned by the House."[^8]

[^1]: *Immunity of the Adviser to the Office*, 30 U.S. 20, 21 (1990) [hereinafter Adviser Opinion].
[^2]: *Id.* at 22 (quoting *Beta v. Gamma*, 90 U.S. 40, 41 (1875)).
[^3]: *Id.* at 22.
[^4]: *Beta v. Gamma*, 90 U.S. 40, 42 (1875).
[^5]: Adviser Opinion at 21.
[^6]: *Id.* at 22.
[^7]: *Id.*
[^8]: *Id.*

---

Production details: test.
"""

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "cases").mkdir()
    (d / "cases" / "Adviser, 30 U.S. 20 (1990).txt").write_text(GAMMA, encoding="utf-8")
    (d / "cases" / "Beta v. Gamma, 90 U.S. 40 (1875).txt").write_text(BETA, encoding="utf-8")
    memo = d / "memo.md"
    memo.write_text(MEMO3, encoding="utf-8")
    p = subprocess.run([sys.executable, str(SCRIPT), str(memo), "--sources", str(d / "cases"), "--workdir", str(d / "work")], capture_output=True, text=True)
    out = json.loads(p.stdout)
    by_note = {r["citedTo"]: r for r in out["rows"]}
    ok = lambda r: r.get("status") in ("verbatim", "normalized", "altered")

    print("which source a note means")
    r = by_note["n.2"]
    check(ok(r) and r["sources"][0] == "30 U.S. 20" and r["memoPins"] == ["22"] and r.get("pin") == "matches",
          "an Id. note with a (quoting ...) is checked against the Id. source first, and the quoted case's page is not its pin (%s, %s, %s)" % (r.get("status"), r.get("sources"), r.get("memoPins")))
    r = by_note["n.3"]
    check(ok(r) and r["sources"] == ["30 U.S. 20"] and r.get("page") == 22, "the Id. after it still means the same source, not the case quoted in between (%s, %s)" % (r.get("status"), r.get("sources")))
    r = by_note["n.5"]
    check(ok(r) and r["sources"] == ["30 U.S. 20"], "a note that gives only a hereinafter name finds that source (%s, %s)" % (r.get("status"), r.get("sources")))
    check(ok(by_note["n.6"]) and by_note["n.6"]["sources"] == ["30 U.S. 20"], "and the Id. after a short-name note follows it")
    r = by_note["n.1"]
    check(r.get("status") == "normalized" and r.get("page") == 21 and "joined letters" in r.get("note", ""), "a text copy that lost its fi and ffi letters still matches, as typography (%s)" % r.get("status"))
    r = by_note["n.7"]
    check(r.get("status") == "normalized" and "breaks the passage" in r.get("note", ""), "a passage the text copy splits around a footnote at a page break still matches (%s)" % r.get("status"))
    check(by_note["n.8"].get("status") == "not_found", "words left out of a running sentence are still not found (%s)" % by_note["n.8"].get("status"))
    check(out["counts"].get("found_elsewhere", 0) == 0 and out["counts"].get("not_found", 0) == 1, "nothing else is reported not found or found elsewhere (%s)" % out["counts"])

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

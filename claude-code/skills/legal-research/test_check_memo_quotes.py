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


# 1.6.44 (T22): a memo with links gives exactly the same result as the same memo without them.
# Every memo fixture below is run as it is and then in each of these forms, and the summaries are
# compared whole (rows in order, statuses, sources, pages, pins, counts and every list), less the
# memo's path and the work folder:
#   name        the rule's form: a link on the case name or title (the first italic span of each
#               part of a note, else the words before the part's first comma), whose address is
#               the part's own bare address when it has one and a new example.invalid one otherwise;
#               the body's italic names too, with new addresses
#   name+moved  the same, with the part's bare address moved onto the name (the plain text then
#               lacks the bare address; the result must still be the same)
#   name+title  the same, each link with a title that holds a reporter cite, a pin and a name
#   name+angle  the same, each destination in angle brackets with spaces and a cite in it
#   whole       a link around each part's whole citation (a form the rule forbids)
#   bare        a bare example.invalid address after each part that has none (a form the rule forbids)
#   autolink    the same in angle brackets
import re as _re  # noqa: E402

_SIGNAL = _re.compile(r"^(?:id\.|supra|infra|see(?: also| generally)?|cf\.|e\.g\.,?|but see|accord|compare|contra|hereinafter)$", _re.I)
_ITALIC = _re.compile(r"(?<![*\w])\*([^*\n]+?)\*(?![*\w])")
_BARE = _re.compile(r"https?://[^\s)>\]]+")


def _top_parts(s):
    out, depth, start = [], 0, 0
    for i, ch in enumerate(s):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif ch == ";" and depth == 0:
            out.append(s[start:i])
            start = i + 1
    out.append(s[start:])
    return out


def link_variant(memo_text, form):
    n = [0]

    def new(kind):
        n[0] += 1
        return "https://example.invalid/%s%d" % (kind, n[0])

    def dest(addr):
        if form == "name+title":
            return '%s "Alpha v. Beta, 999 U.S. 1, 2 (1999) [hereinafter Wrong Name] at 77"' % addr
        if form == "name+angle":
            return "<%s 12 U.S. 34, 36 Wrong v. Name at 5>" % addr
        return addr

    def wrap_name(part, addr):
        for m in _ITALIC.finditer(part):
            if not _SIGNAL.match(m.group(1).strip()):
                return part[: m.start()] + "[%s](%s)" % (m.group(0), dest(addr)) + part[m.end():]
        lead = _re.match(r"(\s*)([^,]*?[A-Za-z][^,]*?)(?=,|\.?\s*$)", part)
        if lead and lead.group(2).strip() and not lead.group(2).startswith(("http", "[")):
            return part[: lead.start(2)] + "[%s](%s)" % (lead.group(2), dest(addr)) + part[lead.end(2):]
        return part

    def do_part(part):
        if not _re.search(r"[A-Za-z0-9]", part):
            return part
        bare = _BARE.search(part)
        addr = _re.sub(r"[.,;:]+$", "", bare.group(0)) if bare else new("n")
        if form == "name+moved" and bare:
            # the part's bare address moves onto the name: the form a memo written to the rule has
            gone = part[: bare.start()].rstrip().rstrip(",") + part[bare.start() + len(addr):]
            return wrap_name(gone, addr)
        if form.startswith("name"):
            return wrap_name(part, addr)
        body = part
        tail_at = len(part)
        m = _re.search(r",\s*https?://\S+\s*$|\.?\s*$", part)
        if m:
            tail_at = m.start()
        lead_ws = len(body) - len(body.lstrip())
        cite = part[lead_ws:tail_at]
        if form == "whole":
            return part if not _re.search(r"[A-Za-z]", cite) else part[:lead_ws] + "[%s](%s)" % (cite, addr) + part[tail_at:]
        if bare:
            return part
        extra = (", " + new("u")) if form == "bare" else (" <%s>" % new("v"))
        return part[:tail_at] + extra + part[tail_at:]

    out = []
    for line in memo_text.split("\n"):
        m = _re.match(r"^(\[\^[^\]]+\]:\s*)(.*)$", line)
        if m:
            out.append(m.group(1) + ";".join(do_part(p) for p in _top_parts(m.group(2))))
        elif form.startswith("name") and line.strip() and not line.startswith(("#", "Production details", "---")):
            out.append(_ITALIC.sub(lambda mm: mm.group(0) if _SIGNAL.match(mm.group(1).strip()) else "[%s](%s)" % (mm.group(0), dest(new("b"))), line))
        else:
            out.append(line)
    return "\n".join(out)


LINK_FORMS = ("name", "name+moved", "name+title", "name+angle", "whole", "bare", "autolink")


def _comparable(out):
    return {k: v for k, v in out.items() if k not in ("memo", "workdir")}


def moved_reference(memo_text):
    """What name+moved is compared with (1.6.44 review): a link's address gives a note part its
    source only when the part has no reporter or journal cite of its own. So where name+moved moves
    a bare address onto a link in such a part, the result must be that of the memo with the address
    simply gone; in a part with no cite of its own, that of the memo as it is."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import check_memo_quotes as cmq

    def do_part(part):
        bare = _BARE.search(part)
        if not bare:
            return part
        addr = _re.sub(r"[.,;:]+$", "", bare.group(0))
        gone = part[: bare.start()].rstrip().rstrip(",") + part[bare.start() + len(addr):]
        head = _re.split(r"\((?:quoting|citing)\b", gone, maxsplit=1, flags=_re.I)[0]
        t = cmq.plain(cmq.delink(head if head.strip(" .;,") else gone)[0])
        return gone if (cmq.CITE.search(t) or cmq.SHORT.search(t) or cmq.JOURNAL.search(t)) else part

    out = []
    for line in memo_text.split("\n"):
        m = _re.match(r"^(\[\^[^\]]+\]:\s*)(.*)$", line)
        out.append(m.group(1) + ";".join(do_part(p) for p in _top_parts(m.group(2))) if m else line)
    return "\n".join(out)


def same_with_links(label, memo_text, runner):
    """Run memo_text and each linked form of it through runner (text -> summary) and compare."""
    base = _comparable(runner(memo_text))
    moved = None
    for form in LINK_FORMS:
        variant = link_variant(memo_text, form)
        if variant == memo_text:
            check(False, "T22 links: %s: the %s form added nothing; the comparison would be empty" % (label, form))
            continue
        ref = base
        if form == "name+moved":
            moved = moved if moved is not None else _comparable(runner(moved_reference(memo_text)))
            ref = moved
        got = _comparable(runner(variant))
        diff = sorted(k for k in set(ref) | set(got) if ref.get(k) != got.get(k))
        rows_diff = [i for i, (a, b) in enumerate(zip(ref.get("rows", []), got.get("rows", []))) if a != b]
        check(got.get("ok") and not diff,
              "T22 links: %s, %s form: same result row for row (%d rows%s)" % (label, form, len(ref.get("rows", [])),
                                                                              "; differs in %s, rows %s" % (diff, rows_diff[:3]) if diff else ""))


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
    check(r.get("status") == "found_uncited" and "90 U.S. 40" in (r.get("checkedAgainst") or "") and r.get("page") == 42
          and [x["opening"][:10] for x in out.get("foundUncited", [])] == ["The remedy"] and out.get("foundElsewhere") == [],
          "a table cell with no citation is searched for in the memo's sources and reported, as found with no citation attached, with where it was found")
    check(sorted(p["opening"][:12] for p in out["pinDiffers"]) == ["We hold that", "applies only"], "pinDiffers lists exactly the two quotations on the wrongly pinned page")

    def run_text(t):
        memo.write_text(t, encoding="utf-8")
        return run()[1]

    same_with_links("the first memo", MEMO, run_text)
    memo.write_text(MEMO, encoding="utf-8")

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

    def run2_text(t, *extra):
        memo.write_text(t, encoding="utf-8")
        return run2(*extra)[1]

    same_with_links("the memorandum and order memo (run output)", MEMO2, lambda t: run2_text(t, "--run-output", str(d / "run.output")))
    MEMO2B = MEMO2.replace("The dissent said the court", "The court said it").replace(" (Rogers, J., dissenting).", ".")
    same_with_links("the memorandum and order memo, no dissent parenthetical (manifest)", MEMO2B, lambda t: run2_text(t, "--manifest", str(d / "manifest.json")))
    memo.write_text(MEMO2B, encoding="utf-8")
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

    def run3_text(t):
        memo.write_text(t, encoding="utf-8")
        return json.loads(subprocess.run([sys.executable, str(SCRIPT), str(memo), "--sources", str(d / "cases"), "--workdir", str(d / "work")], capture_output=True, text=True).stdout)

    same_with_links("the quoting and hereinafter memo", MEMO3, run3_text)

# 2026-12-11 (T18): a run copy is keyed by its own citation, not by every case its citation names;
# a source cited by volume, publication and page (an article) is found from a short-form note and
# from the run's own citation; a supra pointer after a name is resolved; and a quotation with no
# citation attached is found_uncited, not found_elsewhere. Every text here is invented.
PAD = " Padding to pass the size floor." * 8
ALPHA5 = "Alpha opinion: the first invented holding binds the lower courts in every circuit." + PAD
BETA5 = "Beta opinion: an older invented principle limits the reach of the remedy at law." + PAD
ARTICLE = ("Synthetic Title of the Article. We say that the first invented proposition holds in every case, "
           "that the second invented proposition follows from the first, that the third invented proposition "
           "closes the argument, and that the fourth invented proposition is stated in full here." + PAD)

print("T18: which cites key a run copy")
sys.path.insert(0, str(HERE))
import check_memo_quotes as cmq  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    for name in ("a.txt", "b.txt", "c.txt", "e.txt", "f.txt"):
        (d / name).write_text(ALPHA5, encoding="utf-8")
    files, by_url = cmq.load_run_sources([
        {"citation": "Alpha v. Beta, 501 U.S. 11, 15 (1991) (quoting Gamma v. Delta, 401 U.S. 21, 25 (1971))", "url": "https://example.org/a", "file": str(d / "a.txt")},
        {"citation": "Epsilon v. Zeta, 170 F.4th 470 (5th Cir. 2026) (order denying rehearing en banc), denying reh'g of 160 F.4th 380 (5th Cir. 2026)", "url": "", "file": str(d / "b.txt")},
        {"citation": "Eta v. Theta, 502 U.S. 12, 112 S. Ct. 300 (1992)", "url": "https://example.org/c", "file": str(d / "c.txt")},
        {"citation": "Iota v. Kappa, 380 F.3d 50, aff'd, 503 U.S. 70, 390 F.3d 60 (2004)", "url": "", "file": str(d / "e.txt")},
        {"citation": "Nu v. Xi, 504 U.S. 80 (1992) (quoting Lambda v. Mu, 300 F.3d 9 (2002))", "url": "", "file": str(d / "f.txt")}])
    check(files.get("380 f3d 50") == str(d / "e.txt") and files.get("503 us 70") == str(d / "e.txt") and "390 f3d 60" not in files,
          "(d) before the parenthesis, only the first cite in each reporter keys the file")
    check("504 us 80" in files and "300 f3d 9" not in files, "(e) a case in another reporter inside '(quoting ...)' does not get the file")
    check("501 us 11" in files and "401 us 21" not in files, "(a) a case named in '(quoting ...)' does not get the quoting case's file (%s)" % sorted(files))
    check("170 f4th 470" in files and "160 f4th 380" not in files, "(b) the case a 'denying reh'g of' names, in the same reporter, does not get it")
    check(files.get("502 us 12") == str(d / "c.txt") and files.get("112 sct 300") == str(d / "c.txt"), "(c) a parallel cite in another reporter before the year still reaches the file")
    check(by_url.get("https://example.org/a") == "501 us 11" and len(files) == 7, "by_url takes the first key, and nothing else is keyed (%s)" % sorted(files))


def run_case(d, memo_text, manifest=None, sources_dir=None, *extra):
    """One fixture, run as it is and (T22) in every linked form, which must give the same summary."""
    out, memo = _run_case_once(d, memo_text, manifest, sources_dir, *extra)
    first = next((l for l in memo_text.split("\n") if l.strip() and not l.startswith("#")), "")[:40]
    same_with_links("fixture '%s...'" % first, memo_text, lambda t: _run_case_once(d, t, manifest, sources_dir, *extra)[0])
    _run_case_once(d, memo_text, manifest, sources_dir, *extra)
    return out, memo


def _run_case_once(d, memo_text, manifest=None, sources_dir=None, *extra):
    memo = d / "memo.md"
    memo.write_text(memo_text, encoding="utf-8")
    args = [sys.executable, str(SCRIPT), str(memo), "--workdir", str(d / "work")]
    if manifest is not None:
        (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        args += ["--manifest", str(d / "manifest.json")]
    if sources_dir is not None:
        args += ["--sources", str(sources_dir)]
    p = subprocess.run(args + list(extra), capture_output=True, text=True)
    try:
        return json.loads(p.stdout), memo
    except ValueError:
        return {"raw": p.stdout + p.stderr, "rows": []}, memo


print("T18: the quoted case is not checked against the quoting case's copy")
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "alpha.txt").write_text(ALPHA5, encoding="utf-8")
    out, _ = run_case(d, "# T\n\nThe rule \"governs only the remedy and nothing more.\"[^1]\n\n[^1]: *Gamma v. Delta*, 401 U.S. 21, 25 (1971).\n",
                      [{"citation": "Alpha v. Beta, 501 U.S. 11, 15 (1991) (quoting Gamma v. Delta, 401 U.S. 21, 25 (1971))", "url": "", "file": str(d / "alpha.txt")}])
    r = (out.get("rows") or [{}])[0]
    check(r.get("status") == "no_source" and any(m.startswith("401 U.S. 21") for m in out.get("noSource", [])),
          "a quotation footnoted to the quoted case alone has no source, not 'not found' in the quoting case's file (%s, %s)" % (r.get("status"), out.get("noSource")))

ARTICLE_MEMO = """# T

The article says that "the first invented proposition holds in every case."[^1] It adds that "the second invented proposition follows from the first."[^2] It concludes that "the third invented proposition closes the argument."[^3]

[^1]: Avery Cole & Robin Hart, *Synthetic Title of the Article*, 12 Example L. Rev. 100, 104 (1990), https://example.org/cole-hart.
[^2]: Cole & Hart, 12 Example L. Rev. 100, at 105.
[^3]: *Id.* at 106.
"""

print("T18: an article cited in short form")
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "article.txt").write_text(ARTICLE, encoding="utf-8")
    out, _ = run_case(d, ARTICLE_MEMO, [{"citation": "Synthetic Title of the Article", "url": "https://example.org/cole-hart", "file": str(d / "article.txt")}])
    by_note = {r["citedTo"]: r for r in out.get("rows", [])}
    ok5 = lambda r: r.get("status") in ("verbatim", "normalized", "altered")
    check(ok5(by_note.get("n.1", {})), "the full cite with its URL is checked against the run's copy (%s)" % by_note.get("n.1", {}).get("status"))
    r = by_note.get("n.2", {})
    check(ok5(r) and r.get("sources") == ["Synthetic Title of the Article"] and "article.txt" in (r.get("checkedAgainst") or ""),
          "a short-form note (volume, journal, page) is checked against the article (%s, %s)" % (r.get("status"), r.get("sources")))
    r = by_note.get("n.3", {})
    check(ok5(r) and r.get("sources") == ["Synthetic Title of the Article"], "and an Id. after it follows it (%s, %s)" % (r.get("status"), r.get("sources")))
    check(out.get("counts", {}).get("found_elsewhere", 0) == 0 and out.get("counts", {}).get("found_uncited", 0) == 0, "nothing is found elsewhere or uncited (%s)" % out.get("counts"))

print("T18: an article cited in full with no URL, through the run's citation")
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "article.txt").write_text(ARTICLE, encoding="utf-8")
    out, _ = run_case(d, "# T\n\nThe article states that \"the fourth invented proposition is stated in full here.\"[^1]\n\n"
                         "[^1]: Avery Cole & Robin Hart, *Synthetic Title of the Article*, 12 Example L. Rev. 100, 103 (1990).\n",
                      [{"citation": "Avery Cole & Robin Hart, Synthetic Title of the Article, 12 Example L. Rev. 100 (1990)", "url": "https://example.org/cole-hart", "file": str(d / "article.txt")}])
    r = (out.get("rows") or [{}])[0]
    check(r.get("status") in ("verbatim", "normalized", "altered") and "article.txt" in (r.get("checkedAgainst") or ""),
          "the note's volume, journal and page find the run's copy (%s, %s)" % (r.get("status"), r.get("checkedAgainst")))

SUPRA_MEMO = """# T

The court held that "the first invented holding binds the lower courts."[^1] Later it repeated that "the first invented holding binds the lower courts in every circuit."[^5] And again: "binds the lower courts in every circuit."[^9] Before that: "invented holding binds the lower courts."[^4] The older case says "an older invented principle limits the reach of the remedy."[^6] The court also said "an older invented principle limits the reach of the remedy at law."[^7]

| Case | Wording |
|---|---|
| *Beta* | "limits the reach of the remedy at law" |

[^1]: *Alpha v. Beta*, 501 U.S. 11, 12 (1991).
[^4]: *Alpha*, *infra* note 7.
[^5]: *Alpha*, *supra* note 1.
[^9]: *Id.*
[^6]: *Beta v. Gamma*, 90 U.S. 40, 41 (1875); *see also* *Alpha*, *supra* note 1.
[^7]: *Alpha v. Beta*, 501 U.S. 11, 13.

---

Production details: test.
"""

print("T18: a supra pointer after a name; the two statuses")
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "cases").mkdir()
    (d / "cases" / "Alpha v. Beta, 501 U.S. 11 (1991).txt").write_text(ALPHA5, encoding="utf-8")
    (d / "cases" / "Beta v. Gamma, 90 U.S. 40 (1875).txt").write_text(BETA5, encoding="utf-8")
    out, memo = run_case(d, SUPRA_MEMO, None, d / "cases", "--append")
    by_note = {r["citedTo"]: r for r in out.get("rows", [])}
    r = by_note.get("n.5", {})
    check(r.get("status") in ("verbatim", "normalized", "altered") and r.get("sources") == ["501 U.S. 11"],
          "'*Alpha*, *supra* note 1.' is checked against note 1's source (%s, %s)" % (r.get("status"), r.get("sources")))
    r = by_note.get("n.9", {})
    check(r.get("status") in ("verbatim", "normalized", "altered") and r.get("sources") == ["501 U.S. 11"],
          "and an Id. after that note follows it (%s, %s)" % (r.get("status"), r.get("sources")))
    r = by_note.get("n.4", {})
    check(r.get("status") in ("verbatim", "normalized", "altered") and r.get("sources") == ["501 U.S. 11"],
          "'*Alpha*, *infra* note 7.' is checked against note 7's source (%s, %s)" % (r.get("status"), r.get("sources")))
    r = by_note.get("n.6", {})
    check(r.get("status") in ("verbatim", "normalized", "altered") and (r.get("sources") or [None])[0] == "90 U.S. 40",
          "a note with its own source keeps it first despite a later supra (%s, %s)" % (r.get("status"), r.get("sources")))
    r = by_note.get("n.7", {})
    check(r.get("status") == "found_elsewhere" and "90 U.S. 40" in (r.get("checkedAgainst") or ""),
          "a footnoted quotation cited to Alpha whose words are only in Beta is found_elsewhere (%s)" % r.get("status"))
    r = by_note.get("(no footnote)", {})
    check(r.get("status") == "found_uncited" and "90 U.S. 40" in (r.get("checkedAgainst") or ""),
          "a table cell with no footnote whose words are in a source is found_uncited (%s)" % r.get("status"))
    counts = out.get("counts", {})
    check(len(out.get("foundElsewhere", [])) == counts.get("found_elsewhere") == 1 and len(out.get("foundUncited", [])) == counts.get("found_uncited") == 1,
          "the two lists' lengths equal the two counts (%s)" % counts)
    text = memo.read_text(encoding="utf-8")
    check("| Found in a source (no citation attached) |" in text and "| Found in a different source |" in text,
          "the addendum labels the two differently")
    check("Of 7 quotations, 7 were checked" in text, "a found_uncited row counts as checked in the addendum's sentence")

# 2026-12-11, after a second reading of T18: a quotation is never confirmed against a source other
# than the one it is cited to. Every name and text here is invented.
ok7 = lambda r: r.get("status") in ("verbatim", "normalized", "altered")
FILLER = " Filler words for the size floor." * 8
CASE_A = "Alpha opinion. We say the first invented holding binds the lower courts in every circuit of the land." + FILLER
CASE_B = "Beta opinion. We say the second invented holding limits the reach of the remedy at law in all cases." + FILLER


def keys_of(citations):
    """load_run_sources on the citations, each with a file of its own: {citation index: keys}."""
    cmq.DOC_NAMES.clear()
    cmq.DOC_CITES.clear()
    with tempfile.TemporaryDirectory() as td:
        ents = []
        for i, c in enumerate(citations):
            f = Path(td) / ("f%d.txt" % i)
            f.write_text(CASE_A, encoding="utf-8")
            ents.append({"citation": c, "file": str(f)})
        files, _ = cmq.load_run_sources(ents)
        out = {}
        for k, f in files.items():
            out.setdefault(int(Path(f).stem[1:]), []).append(k)
        return out


def run_manifest(memo_text, entries, texts):
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        man = []
        for e in entries:
            (d / e["file"]).write_text(texts[e["file"]], encoding="utf-8")
            man.append(dict(e, file=str(d / e["file"])))
        out, _ = run_case(d, memo_text, man)
        return out, {r["citedTo"]: r for r in out.get("rows", [])}


print("T18 review: a supra pointer to a note that cites two sources")
TWO_CASES = [{"citation": "Alpha v. Beta, 501 U.S. 11 (1991)", "file": "alpha.txt"}, {"citation": "Beta v. Gamma, 90 U.S. 40 (1875)", "file": "beta.txt"}]
out, rows = run_manifest(
    'First "the first invented holding binds the lower courts"[^1] Then "the second invented holding limits the reach of the remedy"[^2] '
    'Again "limits the reach of the remedy at law in all cases"[^3] Alpha\'s words pinned on Beta: "binds the lower courts in every circuit of the land"[^4]\n\n'
    "[^1]: *Alpha v. Beta*, 501 U.S. 11, 12 (1991); *Beta v. Gamma*, 90 U.S. 40, 41 (1875).\n[^2]: *Beta*, *supra* note 1, at 41.\n[^3]: *Id.* at 42.\n[^4]: *Beta*, *supra* note 1, at 43.\n",
    TWO_CASES, {"alpha.txt": CASE_A, "beta.txt": CASE_B})
check(ok7(rows.get("n.2", {})) and rows["n.2"].get("sources") == ["90 U.S. 40"], "'*Beta*, *supra* note 1' takes only the part that opens with Beta (%s)" % rows.get("n.2", {}).get("sources"))
check(ok7(rows.get("n.3", {})) and rows["n.3"].get("sources") == ["90 U.S. 40"], "and the Id. after it is Beta, not note 1's first case (%s)" % rows.get("n.3", {}).get("sources"))
check(rows.get("n.4", {}).get("status") == "found_elsewhere" and rows["n.4"].get("sources") == ["90 U.S. 40"],
      "Alpha's words under '*Beta*, *supra* note 1' are not confirmed: found in a different source (%s)" % rows.get("n.4", {}).get("status"))

TWO_ARTICLES = [{"citation": "Avery Cole, First Synthetic Title Here, 12 Example L. Rev. 100 (1990)", "url": "https://example.org/a1", "file": "a1.txt"},
                {"citation": "Robin Hart, Second Synthetic Title Here, 30 Sample L.J. 200 (1995)", "url": "https://example.org/a2", "file": "a2.txt"}]
ART1 = "Article one. It is said that the first invented article argues for a narrow reading of the clause." + FILLER
ART2 = "Article two. It is said that the second invented article argues for a broad reading of the clause." + FILLER
out, rows = run_manifest(
    'One "the second invented article argues for a broad reading"[^2] Two "argues for a broad reading of the clause"[^3] Article one\'s words pinned on Hart: "the first invented article argues for a narrow reading"[^4]\n\n'
    "[^1]: Avery Cole, *First Synthetic Title Here*, 12 Example L. Rev. 100 (1990), https://example.org/a1; Robin Hart, *Second Synthetic Title Here*, 30 Sample L.J. 200 (1995), https://example.org/a2.\n"
    "[^2]: Hart, *supra* note 1, at 205.\n[^3]: *Id.* at 206.\n[^4]: Hart, *supra* note 1, at 207.\n",
    TWO_ARTICLES, {"a1.txt": ART1, "a2.txt": ART2})
hart = "Robin Hart, Second Synthetic Title Here, 30 Sample L.J. 200 (1995)"
check(ok7(rows.get("n.2", {})) and rows["n.2"].get("sources") == [hart] and ok7(rows.get("n.3", {})) and rows["n.3"].get("sources") == [hart],
      "'Hart, supra note 1' and the Id. after it are Hart's article alone (%s, %s)" % (rows.get("n.2", {}).get("sources"), rows.get("n.3", {}).get("sources")))
check(not ok7(rows.get("n.4", {})) and rows["n.4"].get("sources") == [hart], "article one's words under 'Hart, supra note 1' are not confirmed (%s)" % rows.get("n.4", {}).get("status"))

out, rows = run_manifest(
    'First "the first invented holding binds the lower courts"[^1] Unclear "binds the lower courts in every circuit of the land"[^2] Then "the first invented holding binds"[^3]\n\n'
    "[^1]: *Alpha v. Beta*, 501 U.S. 11, 12 (1991); *Beta v. Gamma*, 90 U.S. 40, 41 (1875).\n[^2]: *Zeta*, *supra* note 1, at 13.\n[^3]: *Id.* at 13.\n",
    TWO_CASES, {"alpha.txt": CASE_A, "beta.txt": CASE_B})
check(not rows.get("n.2", {}).get("sources") and rows.get("n.2", {}).get("status") == "found_uncited",
      "a name that no part of the two-source note gives: no source, found with no citation attached, never verbatim (%s, %s)" % (rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))
check("n.3" in rows and not rows["n.3"].get("sources") and not ok7(rows["n.3"]), "and the Id. after it resolves to nothing (%s)" % rows.get("n.3", {}).get("sources"))

print("T18 review: an article named inside another source's citation is not that source")
MEMO_DOC = "Memorandum text. As Smith wrote, the invented power of removal is plenary and admits of no exception at all. Here the memo adds its own remark and stops." + FILLER
M_SMITH = ('The memorandum says "the memo adds its own remark and stops"[^1] Smith wrote that "the invented power of removal is plenary and admits of no exception"[^2]\n\n'
           "[^1]: Memorandum from Ann to Ben (Jan. 5, 2001) %s, https://example.org/memo.\n[^2]: Smith, 100 Example L.J. 5, 9.\n")
for label, note_paren, man_cite in (("from the note's parenthetical", "(citing Smith, 100 Example L.J. 5)", "Memorandum from Ann to Ben (Jan. 5, 2001)"),
                                    ("from the run's citation, after its parenthesis", "", "Memorandum from Ann to Ben (Jan. 5, 2001) (citing Smith, 100 Example L.J. 5)")):
    out, rows = run_manifest(M_SMITH % note_paren, [{"citation": man_cite, "url": "https://example.org/memo", "file": "memo.txt"}], {"memo.txt": MEMO_DOC})
    check(ok7(rows.get("n.1", {})) and rows.get("n.2", {}).get("status") == "found_uncited" and not rows["n.2"].get("sources"),
          "%s: the article is not learned as the memorandum (%s, %s)" % (label, rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))
for label, note1 in (("inside a case's parenthetical", "*Alpha v. Beta*, 501 U.S. 11, 12 (1991) (citing Cole, 12 Example L. Rev. 100), https://example.org/cole"),
                     ("beside a case, before any parenthesis", "*Alpha v. Beta*, 501 U.S. 11, 12, discussed in Cole, 12 Example L. Rev. 100 (1990), https://example.org/cole")):
    out, rows = run_manifest('The case says "the first invented holding binds the lower courts"[^1] Cole says "binds the lower courts in every circuit of the land"[^2]\n\n'
                             "[^1]: %s.\n[^2]: Cole, 12 Example L. Rev. 100, at 105.\n" % note1,
                             [{"citation": "Alpha v. Beta, 501 U.S. 11 (1991)", "file": "alpha.txt"}, {"citation": "Cole article", "url": "https://example.org/cole", "file": "cole.txt"}],
                             {"alpha.txt": CASE_A, "cole.txt": "The article's own text, which says nothing quoted here." + FILLER})
    check(not ok7(rows.get("n.2", {})) and "501 U.S. 11" not in rows.get("n.2", {}).get("sources", []),
          "an article %s is not learned as the case (%s, %s)" % (label, rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))

print("T18 review: one volume-publication-page triple, two documents; a docket number")
check([cmq.triple_of(m) for m in cmq.JOURNAL.finditer("Order at 3, Tau v. Upsilon, No. 23 Civ. 1234 (S.D.N.Y. 2024); Nos. 12 Civ. 34")] == [],
      "a docket number is not read as a volume, publication and page")
check([cmq.triple_of(m) for m in cmq.JOURNAL.finditer("Rho Sigma, Title, 2019 Sup. Ct. Rev. 1")] == [("2019", "supctrev", "1")], "a year volume is read (2019 Sup. Ct. Rev. 1)")
out, rows = run_manifest('The notice says "the first notice alone uses these invented words"[^1] and the correction "the second notice alone uses those invented words"[^2]\n\n'
                         "[^1]: 90 Fed. Reg. 8449, 8450.\n[^2]: 90 Fed. Reg. 8449, 8451.\n",
                         [{"citation": "Notice of Rule, 90 Fed. Reg. 8449 (Jan. 20, 2025)", "file": "n1.txt"}, {"citation": "Correction to Notice, 90 Fed. Reg. 8449 (Feb. 1, 2025)", "file": "n2.txt"}],
                         {"n1.txt": "Notice. Here the first notice alone uses these invented words." + FILLER, "n2.txt": "Correction. Here the second notice alone uses those invented words." + FILLER})
check(ok7(rows.get("n.1", {})) and "n1.txt" in (rows["n.1"].get("checkedAgainst") or "") and ok7(rows.get("n.2", {})) and "n2.txt" in (rows["n.2"].get("checkedAgainst") or ""),
      "two documents giving one triple are both reachable: each quotation is found in its own (%s | %s)" % (rows.get("n.1", {}).get("checkedAgainst"), rows.get("n.2", {}).get("checkedAgainst")))
out, rows = run_manifest('The opinion says "the second order alone uses these particular invented words"[^1] and, pinned on it, "the first order alone uses these other invented words"[^2]\n\n'
                         "[^1]: Opinion at 9, *Tau v. Upsilon*, No. 23 Civ. 1234 (S.D.N.Y. Jun. 1, 2024).\n[^2]: Opinion at 10, *Tau v. Upsilon*, No. 23 Civ. 1234 (S.D.N.Y. Jun. 1, 2024).\n",
                         [{"citation": "Order at 3, Tau v. Upsilon, No. 23 Civ. 1234 (S.D.N.Y. Mar. 1, 2024)", "file": "o1.txt"}, {"citation": "Opinion at 9, Tau v. Upsilon, No. 23 Civ. 1234 (S.D.N.Y. Jun. 1, 2024)", "file": "o2.txt"}],
                         {"o1.txt": "Order. Here the first order alone uses these other invented words." + FILLER, "o2.txt": "Opinion. Here the second order alone uses these particular invented words." + FILLER})
check(not ok7(rows.get("n.2", {})) and rows.get("n.1", {}).get("status") != "not_found",
      "two orders in one docket: neither a false verbatim nor a false not found (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.2", {}).get("status")))

print("T18 review: a filed document is not the case it names; a case is still a case")
K = keys_of(["Brief for Respondent at 12, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)",
             "Transcript of Oral Argument at 30, Eps v. Zeta, 601 U.S. 100 (2024) (No. 22-1)",
             "Brief for the United States as Amicus Curiae 12, Gamma v. Delta, 604 U.S. 7 (2024)",
             "Complaint ¶ 12, Gamma v. Delta, 300 F. Supp. 3d 5 (D.D.C. 2019)",
             "Memorandum Opinion for the Attorney General (Jan. 5, 2001) (applying Eta v. Theta, 400 U.S. 9 (1970))",
             "Motion Picture Co. v. Film Co., 243 U.S. 502 (1917)",
             "Petition of Kinsman Transit Co., 338 F.2d 708 (2d Cir. 1964)",
             "Order of Railroad Telegraphers v. Railway Express Agency, 321 U.S. 342 (1944)",
             "Marbury v. Madison, 5 U.S. (1 Cranch) 137 (1803)",
             "Letter Carriers v. Austin, 418 U.S. 264 (1974)",
             "Report of the Committee (2001) (discussing Eta v. Theta, 401 U.S. 19 (1971))"])
check(K.get(10, [""])[0].startswith("0 doc"), "a report whose only case cite is in a parenthetical gets a document key, not the case's (%s)" % K.get(10))
check(all(K.get(i, [""])[0].startswith("0 doc") for i in range(5)), "briefs, a transcript, a complaint and a memorandum naming a case in a parenthetical get document keys (%s)" % [K.get(i) for i in range(5)])
check([K.get(i) for i in range(5, 10)] == [["243 us 502"], ["338 f2d 708"], ["321 us 342"], ["5 us 137"], ["418 us 264"]],
      "case names that open with Motion, Petition, Order or Letter, and a cite that runs through a parenthesis, stay cases (%s)" % [K.get(i) for i in range(5, 10)])
BRIEF_TEXT = "Brief text. The respondent argues that the invented rule reaches every federal officer without exception." + FILLER
out, rows = run_manifest('The Court held that "the invented rule reaches every federal officer without exception."[^1]\n\n[^1]: *Gamma v. Delta*, 603 U.S. 593, 600 (2024).\n',
                         [{"citation": "Brief for Respondent at 12, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)", "file": "brief.txt"}], {"brief.txt": BRIEF_TEXT})
check(rows.get("n.1", {}).get("status") == "no_source", "a quotation cited to the case is not confirmed against a brief filed in it (%s)" % rows.get("n.1", {}).get("status"))
out, rows = run_manifest('The case said "the first invented holding binds the lower courts"[^1]\n\n[^1]: *Eta v. Theta*, 400 U.S. 9, 10 (1970).\n',
                         [{"citation": "Report of the Committee (2001) (applying Eta v. Theta, 400 U.S. 9 (1970))", "file": "olc.txt"}],
                         {"olc.txt": "OLC memo. As the case held, the first invented holding binds the lower courts." + FILLER})
check(rows.get("n.1", {}).get("status") == "no_source", "nor against a report that names the case in a parenthetical (%s)" % rows.get("n.1", {}).get("status"))

print("T18 review: a journal whose volume is a year")
SCR = "Article text. The yearly review says the invented doctrine has no settled core and never did." + FILLER
out, rows = run_manifest('One "the invented doctrine has no settled core"[^1] Two "has no settled core and never did"[^2]\n\n'
                         "[^1]: Rho Sigma, *The Year Book of Things*, 2019 Sup. Ct. Rev. 1, 3, https://example.org/scr.\n[^2]: Sigma, 2019 Sup. Ct. Rev. 1, at 4.\n",
                         [{"citation": "Rho Sigma, The Year Book of Things, 2019 Sup. Ct. Rev. 1", "url": "https://example.org/scr", "file": "scr.txt"}], {"scr.txt": SCR})
check(ok7(rows.get("n.2", {})) and "scr.txt" in (rows["n.2"].get("checkedAgainst") or ""), "a short-form note to '2019 Sup. Ct. Rev. 1' finds the article (%s)" % rows.get("n.2", {}).get("status"))

print("T22: links are read out of the way")
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    for name in ("art.txt", "case.txt"):
        (td / name).write_text(ARTICLE, encoding="utf-8")
    cmq.DOC_NAMES.clear()
    cmq.DOC_CITES.clear()
    files, by_url = cmq.load_run_sources([{"citation": "Synthetic Title of the Article", "url": "https://example.org/ch", "file": str(td / "art.txt")},
                                          {"citation": "Alpha v. Beta, 12 U.S. 34 (1990)", "url": "https://example.org/ab", "file": str(td / "case.txt")}])
    ART = "Avery Cole & Robin Hart, %s, 12 Example L. Rev. 100, 104 (1990)%s."
    art_forms = {"title": ART % ("[*Synthetic Title of the Article*](https://example.org/ch)", ""),
                 "cite": "Avery Cole & Robin Hart, *Synthetic Title of the Article*, [12 Example L. Rev. 100](https://example.org/ch), 104 (1990).",
                 "whole": "[%s](https://example.org/ch)." % (ART % ("*Synthetic Title of the Article*", ""))[:-1],
                 "bare": ART % ("*Synthetic Title of the Article*", ", https://example.org/ch"),
                 "none": ART % ("*Synthetic Title of the Article*", "")}
    got = {}
    for k, n1 in art_forms.items():
        notes, _ = cmq.parse_memo('A "first words here."[^1] B "second words here."[^2]\n\n[^1]: %s\n[^2]: Cole & Hart, 12 Example L. Rev. 100, at 105.\n' % n1, by_url)
        got[k] = (notes["1"]["keys"], notes["2"]["keys"], notes["1"]["pins"], notes["2"]["pins"])
    # Changed in review: the note's part has a journal cite of its own, so a link's address gives it
    # no source; the three link forms read exactly as the note with no address. A bare address
    # after the citation still does, as before 1.6.44.
    check(got["title"] == got["none"] and got["bare"][1] == ["0 doc 1"],
          "(11, changed) a link on an article's title in a part with a journal cite gives no key the note without it lacks; a bare address still does (%s)" % (got,))
    check(got["title"] == got["cite"] == got["whole"] == got["none"], "(14, changed) the article's three link forms read as the note with no address, note and short form (%s)" % got)
    notes, _ = cmq.parse_memo('A "first words here."[^1]\n\n[^1]: Avery Cole & Robin Hart, [*Synthetic Title of the Article*](https://example.org/ch) (1990).\n', by_url)
    check(notes["1"]["keys"] == ["0 doc 1"], "a link in a part with no reporter or journal cite of its own still gives it its source (%s)" % notes["1"]["keys"])
    notes, qs = cmq.parse_memo('The case said "the first [invented](https://example.org/ch) holding"[^1] and "[more](https://example.org/ch) words"[^1]\n\n'
                               '[^1]: *Alpha v. Beta*, 12 U.S. 34, 36 (1990).\n', by_url)
    check(all(q["inlineKeys"] == [] for q in qs) and notes["1"]["keys"] == ["12 us 34"],
          "a link in a body paragraph, or inside the quotation, gives no source (%s, %s)" % ([q["inlineKeys"] for q in qs], notes["1"]["keys"]))
    n3 = ('A "words here."[^1]\n\n[^1]: *Alpha v. Beta*, 12 U.S. 34, 36 (1990) (quoting *Gamma*, 1 U.S. 2, 3); see also Avery Cole & Robin Hart, '
          '*Synthetic %s of the Article*, 12 Example L. Rev. 100, 104 (1990).\n')
    got = [cmq.parse_memo(n3 % w, by_url)[0]["1"]["keys"] for w in ("Title", "[Title](https://example.org/ch)")]
    check(got[0] == got[1], "a link in the part after a quoting parenthetical, which has its own journal cite, gives no source (%s)" % got)
    n4 = 'A "words here."[^1]\n\n[^1]: *Alpha v. Beta*, 12 U.S. 34, 36 (1990) (quoting %s).\n'
    got = [cmq.parse_memo(n4 % w, by_url)[0]["1"]["keys"] for w in ("*Gamma*, 1 U.S. 2, 3", "[*Gamma*](https://example.org/ch), 1 U.S. 2, 3")]
    check(got[0] == got[1], "a link in a quoting parenthetical with a cite of its own gives no source (%s)" % got)
    n5 = 'A "words here."[^1]\n\n[^1]: *Alpha v. Beta*, 12 U.S. 34, 36 (1990) (quoting *Gamma*, 1 U.S. 2, 3); see also Order, *In re Invented Matter*, %s.\n'
    got = [cmq.parse_memo(n5 % w, by_url)[0]["1"]["keys"] for w in ("No. 1", "[No. 1](https://example.org/ch)")]
    check("0 doc 1" not in got[0] and "0 doc 1" in got[1], "after a quoting parenthetical, each part is judged alone: a link on an order with no cite of its own gives it its source (%s)" % got)
    _, qs = cmq.parse_memo('In the [order](https://example.org/ch) the court said "the words here."\n', by_url)
    check([q["inlineKeys"] for q in qs] == [[]], "a link in a body paragraph, outside the quotation, gives the quotation no source (%s)" % [q["inlineKeys"] for q in qs])
    notes, _ = cmq.parse_memo('A "words here."[^1]\n\n[^1]: Order, *In re Invented Matter*, No. 1 (D.D.C. 2020) ("the [order](https://example.org/ch) is entered").\n', by_url)
    check(notes["1"]["keys"] == [], "a link inside a quotation in a note with no cite of its own gives no source (%s)" % notes["1"]["keys"])
    notes, qs = cmq.parse_memo('A "words here."[^1]\n\n[^1]: [*Alpha v. Beta*][ab], 12 U.S. 34, 36 (1990).\n\n[ab]: https://example.org/ab "Alpha v. Beta, 999 U.S. 1, quoted words"\n', by_url)
    check([q["quote"] for q in qs] == ["words here."] and notes["1"]["keys"] == ["12 us 34"],
          "a reference definition's title is not a quotation or a cite (%s, %s)" % ([q["quote"] for q in qs], notes["1"]["keys"]))
    notes, qs = cmq.parse_memo('A "words here."[^1]\n\n[^1]: [*Alpha v. Beta*](https://example.org/ab “Alpha v. Beta, 999 U.S. 1”), 12 U.S. 34, 36 (1990).\n', by_url)
    check([q["quote"] for q in qs] == ["words here."] and notes["1"]["keys"] == ["12 us 34"], "a link title in curly quotation marks is neither (%s, %s)" % ([q["quote"] for q in qs], notes["1"]["keys"]))
    _, qs = cmq.parse_memo('In [*Alpha v.\nBeta*](https://example.org/ab "x 7 U.S. 8, 9"), 12 U.S. 34, 36 (1990), the Court said "the words here."\n', by_url)
    check([q["quote"] for q in qs] == ["the words here."] and all("7 us 8" not in q["inlineKeys"] for q in qs), "a label split across two lines is a link (%s)" % [(q["quote"], q["inlineKeys"]) for q in qs])
    notes, _ = cmq.parse_memo('A "words here."[^1]\n\n[^1]: Order, *In re Invented Matter*, No. 1 (D.D.C. 2020), <HTTPS://example.org/ch>.\n', by_url)
    check(notes["1"]["keys"] == ["0 doc 1"], "an autolink with an upper-case scheme is an address (%s)" % notes["1"]["keys"])
    CASE = {"name": "[*Alpha v. Beta*](https://example.org/ab), 12 U.S. 34, 36 (1990).",
            "cite": "*Alpha v. Beta*, [12 U.S. 34](https://example.org/ab), 36 (1990).",
            "whole": "[*Alpha v. Beta*, 12 U.S. 34, 36 (1990)](https://example.org/ab).",
            "bare": "*Alpha v. Beta*, 12 U.S. 34, 36 (1990), https://example.org/ab."}
    got = {}
    for k, n1 in CASE.items():
        notes, _ = cmq.parse_memo('A "quoted words here."[^1]\n\n[^1]: %s\n' % n1, by_url)
        got[k] = (notes["1"]["keys"], notes["1"]["pins"], notes["1"]["urlsFor"])
    check(got["cite"][1] == [(36, 36)], "(12) a link on the reporter cite alone keeps the pin after it (%s)" % (got["cite"][1],))
    check(len({repr(v) for v in got.values()}) == 1 and got["name"][2] == {"12 us 34": ["https://example.org/ab"]},
          "(14) the case's four link forms give the same keys, pins and links per key (%s)" % got)
    _, qs = cmq.parse_memo('In [*Alpha*](https://example.org/ab "Alpha title, 999 U.S. 1, 2") the Court said "the words here."[^1]\n\n'
                           '[^1]: [*Alpha v. Beta*](<https://example.org/a b "x" 7 U.S. 8>), 12 U.S. 34, 36 (1990) (quoting [*Gamma*](https://example.org/g "Gamma, 1 U.S. 2, 3")).\n', by_url)
    check([q["quote"] for q in qs] == ["the words here."] and all("999" not in str(q) and "Alpha title" not in str(q) for q in qs),
          "(13) a link's title is not a quotation, and neither its title nor its address is read as a cite or a pin (%s)" % [q["quote"] for q in qs])
    _, qs = cmq.parse_memo('The Court said "the [rule](https://example.org/r) applies here."[^1]\n\n[^1]: *Alpha v. Beta*, 12 U.S. 34, 36 (1990).\n', by_url)
    check([q["quote"] for q in qs] == ["the rule applies here."], "a quotation with a link inside it is the words the reader sees (%s)" % [q["quote"] for q in qs])
    notes, _ = cmq.parse_memo('X "the words here."[^1]\n\n[^1]: [*Alpha v. Beta*](<https://example.org/a b 7 U.S. 8>), 12 U.S. 34, 36 (1990) (quoting [*Gamma*](https://example.org/g "Gamma, 1 U.S. 2, 3")).\n', by_url)
    check(notes["1"]["keys"] == ["12 us 34"] and notes["1"]["pins"] == [(36, 36)] and notes["1"]["text"].startswith("*Alpha v. Beta*, 12 U.S. 34"),
          "a note's text is what the reader sees, and an address with spaces or a cite in it adds no key (%s, %s)" % (notes["1"]["keys"], notes["1"]["pins"]))
    notes, _ = cmq.parse_memo('X "the words here."[^1]\n\n[^1]: [*Some Memo*](file:///Users/x/memo.pdf), at 3; [*Other*](zotero://select/items/ABC); text [sic](1990).\n', by_url)
    check(notes["1"]["text"] == "*Some Memo*, at 3; *Other*; text [sic](1990)." and notes["1"]["urls"] == [],
          "a link to a file or a Zotero item is reduced to its words and gives no address; '[sic](1990)' is text (%s)" % notes["1"]["text"])
    cmq.DOC_NAMES.clear()
    cmq.DOC_CITES.clear()
    linked, _ = cmq.load_run_sources([{"citation": "[Alpha v. Beta](https://example.org/ab), 12 U.S. 34 (1990)", "url": "https://example.org/ab", "file": str(td / "case.txt")},
                                      {"citation": "Avery Cole, [*A Title*](https://example.org/t), 12 Example L. Rev. 100 (1990)", "url": "", "file": str(td / "art.txt")}])
    check("12 us 34" in linked and cmq.DOC_NAMES.get("0 doc 2", "").startswith("Avery Cole, *A Title*, 12 Example") and ("12", "examplelrev", "100") in cmq.DOC_CITES,
          "a run citation written with a link is keyed as if it had none (%s, %s)" % (sorted(linked), cmq.DOC_NAMES))

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

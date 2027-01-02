#!/usr/bin/env python3
"""Checks for check_memo_quotes.py (2026-11-16), offline: a small memo, local source texts named by
reporter cite, and the cite-check skill's verifier. Covers which source each quotation is checked
against (footnote, Id., short form, blockquote, table cell), the pin comparison, a quotation that
is not in its source, a citation with no source, and the addendum.
"""
from __future__ import annotations

import contextlib
import io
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
            # (merge) a part that has its address already: a second one after it (bare), or the
            # one it has in angle brackets (autolink), so the form is never empty
            if form == "bare":
                return part[: bare.start() + len(addr)] + ", " + new("u") + part[bare.start() + len(addr):]
            return part[: bare.start()] + "<%s>" % addr + part[bare.start() + len(addr):]
        extra = (", " + new("u")) if form == "bare" else (" <%s>" % new("v"))
        return part[:tail_at] + extra + part[tail_at:]

    def do_body(line):
        """(merge) A body line that names a case in roman type and cites it: 'Alpha v. Beta, 501
        U.S. 11, 12 (1991)'. The name, the whole citation, or an address after it, by form."""
        m = _BODY_CITE.search(line)
        if not m:
            return line
        if form.startswith("name"):
            return line[: m.start(1)] + "[%s](%s)" % (m.group(1), dest(new("b"))) + line[m.end(1):]
        if form == "whole":
            return line[: m.start()] + "[%s](%s)" % (m.group(0), new("w")) + line[m.end():]
        extra = (", " + new("u")) if form == "bare" else (" <%s>" % new("v"))
        return line[: m.end()] + extra + line[m.end():]

    out = []
    has_italic = bool(_ITALIC.search(memo_text))
    for line in memo_text.split("\n"):
        m = _re.match(r"^(\[\^[^\]]+\]:\s*)(.*)$", line)
        if m:
            out.append(m.group(1) + ";".join(do_part(p) for p in _top_parts(m.group(2))))
        elif form.startswith("name") and line.strip() and not line.startswith(("#", "Production details", "---")) and has_italic:
            out.append(_ITALIC.sub(lambda mm: mm.group(0) if _SIGNAL.match(mm.group(1).strip()) else "[%s](%s)" % (mm.group(0), dest(new("b"))), line))
        elif line.strip() and not line.startswith(("#", "Production details", "---", "|", ">")) and not _re.search(r"\[\^", memo_text):
            out.append(do_body(line))
        else:
            out.append(line)
    return "\n".join(out)


_BODY_CITE = _re.compile(r"\b([A-Z][\w.'’]*(?: [A-Z][\w.'’]*)* v\. [A-Z][\w.'’]*(?: [A-Z][\w.'’]*)*), \d{1,3} [A-Z][\w. ]{1,12}? \d{1,5}(?:, \d{1,5})? \(\d{4}\)")


LINK_FORMS = ("name", "name+moved", "name+title", "name+angle", "whole", "bare", "autolink")


def _comparable(out):
    return {k: v for k, v in out.items() if k not in ("memo", "workdir")}


def moved_reference(memo_text, held=None):
    """What name+moved is compared with. Since the second Codex review of the merge a bare address
    and a link's address are read alike wherever they stand (an address gives a part with no cite
    of its own its source, and in a part with a cite of its own only chooses among, or names, the
    copies the part's words admit), so moving a bare address onto the name changes nothing: the
    reference is the memo as it is (the earlier rule dropped a moved address in a part with a cite
    of its own unless the run's citation gave that cite)."""
    return memo_text


def same_with_links(label, memo_text, runner, held=None):
    """Run memo_text and each linked form of it through runner (text -> summary) and compare. held:
    the run's addresses and citations (address -> citation), for name+moved (moved_reference)."""
    base = _comparable(runner(memo_text))
    moved = None
    for form in LINK_FORMS:
        variant = link_variant(memo_text, form)
        if variant == memo_text:
            check(False, "T22 links: %s: the %s form added nothing; the comparison would be empty" % (label, form))
            continue
        ref = base
        if form == "name+moved":
            moved = moved if moved is not None else _comparable(runner(moved_reference(memo_text, held)))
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

The Court said the statute's words are "taken in their ordinary sense."[^1] It then held that the rule "applies only where the text is truly unclear."[^2] The dissent said the Court "rewrites the statute."[^3] An older case says a penal law "is construed strictly, but not so as to defeat the plain intent."[^4] A third case says "nothing can be known of this."[^5] One opinion reportedly says "lenity is dead and buried in this circuit."[^1]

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
        p = subprocess.run([sys.executable, str(SCRIPT), str(memo), "--sources", str(d / "cases"), "--workdir", str(d / "work"), *extra], capture_output=True, text=True, encoding="utf-8")
        try:
            return p.returncode, json.loads(p.stdout)
        except ValueError:
            return p.returncode, {"raw": p.stdout + p.stderr}

    code, out = run()
    rows = {r["opening"]: r for r in out.get("rows", [])}
    row = lambda start: next((r for k, r in rows.items() if k.startswith(start)), {})

    compact_code, compact = run("--compact")
    check(compact_code == 0 and compact == {k: v for k, v in out.items() if k != "rows"},
          "compact output drops only the full list of rows")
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

    # 1.6.54: --append adds its block and leaves every other byte of the memo as it was on disk, on
    # every system. The Dubitante app accepts the result only if it is the original with one block
    # inserted where the last b"\n---\n\nProduction details: " began, the block starting with
    # b"\n## Addendum: quotation check against the sources" and ending with b"\n". Fixtures are
    # written and read as bytes.
    print("addendum: the memo's own bytes and line endings")
    APP_MARK, BLOCK_START = b"\n---\n\nProduction details: ", b"\n## Addendum: quotation check against the sources"

    def app_accepts(orig, new):
        at, extra = orig.rfind(APP_MARK), len(new) - len(orig)
        if at < 0 or extra <= 0:
            return False
        block = new[at:at + extra]
        return new[:at] == orig[:at] and new[at + extra:] == orig[at:] and block.startswith(BLOCK_START) and block.endswith(b"\n")

    def rows_of(o):
        return o.get("rows", [])

    def append_bytes(orig):
        memo.write_bytes(orig)
        code_, out_ = run("--append")
        return code_, out_, memo.read_bytes()

    memo.write_bytes(MEMO.encode("utf-8"))
    lf_rows = rows_of(run()[1])

    orig = MEMO.encode("utf-8")
    code, out, new = append_bytes(orig)
    check(code == 0 and out.get("appended") and b"\r" not in new and app_accepts(orig, new),
          "an LF memo: the result has no carriage return, and is the original with one block inserted where the app looks for it")

    orig = MEMO.encode("utf-8").replace(b"## 1. Analysis\n", b"## 1. Analysis\r\n", 1)
    code, out, new = append_bytes(orig)
    check(code == 0 and out.get("appended") and app_accepts(orig, new) and new.count(b"\r\n") == 1 and b"## 1. Analysis\r\n" in new,
          "a memo with one CRLF line in its body: the CRLF stays, and the app's rule still holds")
    check(rows_of(out) == lf_rows, "the same memo with a CRLF line gets the same results as with LF")

    orig = MEMO.encode("utf-8").replace(b"\n", b"\r\n")
    at = orig.rfind(b"\r\n---\r\n\r\nProduction details: ")
    code, out, new = append_bytes(orig)
    tail = orig[at:]
    added = new[at:len(new) - len(tail)] if new.endswith(tail) else b""
    check(code == 0 and out.get("appended") and new[:at] == orig[:at] and new.endswith(tail) and added.startswith(BLOCK_START)
          and added.endswith(b"\n") and b"\r" not in added and new.count(b"\r\n") == orig.count(b"\r\n"),
          "a memo all in CRLF: the block goes in before the CRLF that ends the line above '---', every original byte is kept, and only the block is in LF")
    check(rows_of(out) == lf_rows, "the same memo in CRLF gets the same results as in LF")

    orig = MEMO.encode("utf-8")[: MEMO.encode("utf-8").rfind(b"\n---\n")].replace(b"\n", b"\r\n") + b"\r\n"
    code, out, new = append_bytes(orig)
    check(code == 0 and out.get("appended") and new.startswith(orig) and new[len(orig):].startswith(b"\n## Addendum")
          and b"\r" not in new[len(orig):] and new.endswith(b"\n"),
          "a CRLF memo with no Production details block: the block is added at the end and nothing before it changes")
    code, out = run("--append")
    check(code == 2 and memo.read_bytes() == new, "a second --append on it is refused and leaves its bytes alone")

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
        p = subprocess.run([sys.executable, str(SCRIPT), str(memo), "--workdir", str(d / "work"), *extra], capture_output=True, text=True, encoding="utf-8")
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
    p = subprocess.run([sys.executable, str(SCRIPT), str(memo), "--sources", str(d / "cases"), "--workdir", str(d / "work")], capture_output=True, text=True, encoding="utf-8")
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
    check(r.get("status") == "needs_review" and "joined letters" in r.get("note", "") and r["sources"] == ["30 U.S. 20"], "a hereinafter name finds the right source and still flags the missing OCR letter (%s, %s)" % (r.get("status"), r.get("sources")))
    check(ok(by_note["n.6"]) and by_note["n.6"]["sources"] == ["30 U.S. 20"], "and the Id. after a short-name note follows it")
    r = by_note["n.1"]
    check(r.get("status") == "needs_review" and "joined letters" in r.get("note", ""), "a possible lost ligature requires a page check (%s)" % r.get("status"))
    r = by_note["n.7"]
    check(r.get("status") == "needs_review" and "breaks the passage" in r.get("note", ""), "a gap may hide omitted words and needs review (%s)" % r.get("status"))
    # 2027-01-01: a needs_review row keeps the page the verifier found and its pin judgment, so the
    # reader is told which page to inspect (before, page none and pin 'not judged').
    for fid, want_pin in (("n.1", "matches"), ("n.5", "matches")):
        r = by_note[fid]
        check(r.get("page") == 21 and r.get("pin") == want_pin, "a possible lost ligature keeps the page found and the pin judged (%s: %s, %s)" % (fid, r.get("page"), r.get("pin")))
    r = by_note["n.7"]
    check(r.get("page") == 22 and r.get("pin") == "no pin in the memo", "a passage broken by a gap keeps the page of its first half (%s, %s)" % (r.get("page"), r.get("pin")))
    check(all(by_note[f]["status"] == "needs_review" for f in ("n.1", "n.5", "n.7")) and out["counts"].get("needs_review") == 3,
          "and none of them is counted verbatim or typographic (%s)" % out["counts"])
    check(by_note["n.8"].get("status") == "not_found", "words left out of a running sentence are still not found (%s)" % by_note["n.8"].get("status"))
    check(out["counts"].get("found_elsewhere", 0) == 0 and out["counts"].get("not_found", 0) == 1, "nothing else is reported not found or found elsewhere (%s)" % out["counts"])

    def run3_text(t):
        memo.write_text(t, encoding="utf-8")
        return json.loads(subprocess.run([sys.executable, str(SCRIPT), str(memo), "--sources", str(d / "cases"), "--workdir", str(d / "work")], capture_output=True, text=True, encoding="utf-8").stdout)

    same_with_links("the quoting and hereinafter memo", MEMO3, run3_text)

# 2027-01-01: a match found only with the joined letters dropped, or only across a page break, is
# 'Check the original', never verbatim or typographic, and keeps the page found and the pin judged.
# The source says "the right to fight"; the memo quotes it as "the right to flight". Invented text.
DELTA = ("Syllabus of the invented case.\n\f"
         "The citizen keeps the right to fight for a remedy in the courts of the State.\n"
         "The statute is to be read as a whole, and its words are given their ordinary\n\n"
         "3 See the earlier invented case.\n\f62\n"
         "sense in every case that comes before the court.\n")
MEMO_DELTA = """# Title

## 1. Analysis

The Court said the citizen keeps "the right to flight for a remedy in the courts."[^1] It added that the statute "is to be read as a whole, and its words are given their ordinary sense in every case that comes before the court."[^2]

[^1]: *Delta v. Epsilon*, 95 U.S. 60, 61 (1877).
[^2]: *Id.* at 63.

---

Production details: test.
"""

print("needs review keeps its page")
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "cases").mkdir()
    (d / "cases" / "Delta v. Epsilon, 95 U.S. 60 (1877).txt").write_text(DELTA, encoding="utf-8")
    memo = d / "memo.md"
    memo.write_text(MEMO_DELTA, encoding="utf-8")
    p = subprocess.run([sys.executable, str(SCRIPT), str(memo), "--sources", str(d / "cases"), "--workdir", str(d / "work"), "--append"],
                       capture_output=True, text=True, encoding="utf-8")
    out = json.loads(p.stdout)
    by_note = {r["citedTo"]: r for r in out["rows"]}
    r = by_note["n.1"]
    check(r.get("status") == "needs_review" and r.get("page") == 61 and r.get("pin") == "matches" and "joined letters" in r.get("note", ""),
          "'flight' quoted for the source's 'fight' is sent for review with the page found and the pin judged (%s, %s, %s)" % (r.get("status"), r.get("page"), r.get("pin")))
    r = by_note["n.2"]
    check(r.get("status") == "needs_review" and r.get("page") == 61 and r.get("pin") == "not judged: check it on the page found" and "breaks the passage" in r.get("note", ""),
          "a passage across a page break is sent for review with its first half's page as a pointer, the pin not judged (%s, %s, %s)" % (r.get("status"), r.get("page"), r.get("pin")))
    check(out["pinDiffers"] == [], "and it is not in pinDiffers (%s)" % out["pinDiffers"])
    check(set(out["counts"]) == {"needs_review"}, "neither is counted verbatim or typographic (%s)" % out["counts"])
    rows = [l for l in memo.read_text(encoding="utf-8").splitlines() if l.startswith("| the right to flight") or l.startswith("| is to be read")]
    check(len(rows) == 2 and all("| Check the original;" in l and "Verbatim" not in l for l in rows),
          "the addendum says 'Check the original' for both, and 'Verbatim' for neither (%s)" % rows)
    check(any("| 61 | 61 | matches |" in l for l in rows) and any("| 61 | 63 | not judged: check it on the page found |" in l for l in rows),
          "and gives the page found and the pin judgment in their rows")
    # A lost-letters row with a wrong pin is judged 'differs' and is in pinDiffers, with its status.
    memo.write_text(MEMO_DELTA.replace("95 U.S. 60, 61 (1877)", "95 U.S. 60, 62 (1877)"), encoding="utf-8")
    out = json.loads(subprocess.run([sys.executable, str(SCRIPT), str(memo), "--sources", str(d / "cases"), "--workdir", str(d / "work")],
                                    capture_output=True, text=True, encoding="utf-8").stdout)
    check([(r.get("citedTo"), r.get("status"), r.get("pin")) for r in out["pinDiffers"]] == [("n.1", "needs_review", "differs")],
          "a lost-letters row whose pin differs is in pinDiffers, marked needs_review (%s)" % out["pinDiffers"])

# 2027-01-01 review: a passage across a page break whose first half also stands elsewhere. A
# dissent on p. 20 uses the same opening words ('... the need of the Senate'); the passage itself
# runs from p. 22 to p. 23 across a footnote and a form feed. Before, the first half was found on
# p. 20, a right pin 22-23 was reported 'differs' and a wrong pin 20 'matches'. No page can be told
# now, whatever the pin, and the first half's places are given. Invented text.
HALF1 = "the Court must balance the power of Congress to investigate with the need of"
SPLIT_SRC = ("<<pg. 20>> Alpha begins. The dissent warned that " + HALF1 + " the Senate alone. More text. <<pg. 21>> Filler words here. "
             "<<pg. 22>> The majority held that " + HALF1 + "\n\n3 A footnote at the foot of the page.\f<<pg. 23>> the President to have advisers "
             "who are immune from process." + " Padding to pass the size floor." * 8)
SPLIT_Q = "balance the power of Congress to investigate with the need of the President to have advisers who are immune from process."

print("a passage across a page break whose first half stands twice")
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "split.txt").write_text(SPLIT_SRC, encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps([{"citation": "Alpha v. Beta, 500 U.S. 20 (1991)", "file": str(d / "split.txt")}]), encoding="utf-8")
    for label, pin in (("no pin", ""), ("the right pin 22-23", ", 22-23"), ("a wrong pin 20", ", 20")):
        memo = d / "memo.md"
        memo.write_text('# Memo\n\nIt spoke of the need to "%s"[^1]\n\n[^1]: Alpha v. Beta, 500 U.S. 20%s (1991).\n' % (SPLIT_Q, pin), encoding="utf-8")
        p = subprocess.run([sys.executable, str(SCRIPT), str(memo), "--manifest", str(d / "manifest.json"), "--workdir", str(d / "work")],
                           capture_output=True, text=True, encoding="utf-8")
        out = json.loads(p.stdout)
        r = out["rows"][0]
        check(r.get("status") == "needs_review" and r.get("page") is None and r.get("pin") == "page unknown" and out["pinDiffers"] == []
              and r.get("warnings") == ["multiple_matches(2) on pages [20, 22]"],
              "%s: no page, the pin not judged, not in pinDiffers, and both places named (%s, %s, %s, %s)" % (label, r.get("page"), r.get("pin"), r.get("warnings"), len(out["pinDiffers"])))

    # The same first half on p. 20, more than 2,500 characters before the split: only one split
    # qualifies, but the verifier finds the first half twice, so still no page.
    far = SPLIT_SRC.replace("More text.", "More text." + " Other words fill the page." * 120)
    (d / "split.txt").write_text(far, encoding="utf-8")
    memo.write_text('# Memo\n\nIt spoke of the need to "%s"[^1]\n\n[^1]: Alpha v. Beta, 500 U.S. 20, 22-23 (1991).\n' % SPLIT_Q, encoding="utf-8")
    out = json.loads(subprocess.run([sys.executable, str(SCRIPT), str(memo), "--manifest", str(d / "manifest.json"), "--workdir", str(d / "work")],
                                    capture_output=True, text=True, encoding="utf-8").stdout)
    r = out["rows"][0]
    check(r.get("status") == "needs_review" and r.get("page") is None and r.get("pin") == "page unknown" and "multiple_matches(2)" in " ".join(r.get("warnings") or []),
          "a repeated first half, one split: no page, and the verifier's warning is on the row (%s, %s, %s)" % (r.get("page"), r.get("pin"), r.get("warnings")))

    sys.path.insert(0, str(HERE))
    import check_memo_quotes as cmq_split  # noqa: E402
    # split_match itself: the smallest gap wins, and two qualifying places are reported as several.
    check(cmq_split.split_match(SPLIT_SRC, SPLIT_Q) == ("balance the power of Congress to investigate with the need of", True),
          "split_match takes the split with the smallest gap and says when more than one place qualifies (%s)" % (cmq_split.split_match(SPLIT_SRC, SPLIT_Q),))
    one = "<<pg. 22>> The majority held that " + HALF1 + "\n\n3 A footnote.\f<<pg. 23>> the President to have advisers who are immune from process."
    check(cmq_split.split_match(one, SPLIT_Q) == ("balance the power of Congress to investigate with the need of", False),
          "and one place is not several (%s)" % (cmq_split.split_match(one, SPLIT_Q),))
    check(cmq_split.split_match("no such words at all here in this text", SPLIT_Q) is None, "and no split gives None")
    check(cmq_split.split_match(far, SPLIT_Q) == ("balance the power of Congress to investigate with the need of", False),
          "and the far copy above was one split, so the verifier's count is what dropped the page (%s)" % (cmq_split.split_match(far, SPLIT_Q),))

# 2027-01-01: the summary's "checked" is the addendum's own count, and a needs_review quotation is
# in it (it was compared with a copy); a quotation with no source is not. Invented text.
MEMO_CHECKED = """# Title

## 1. Analysis

The Court said the citizen keeps "the right to flight for a remedy in the courts."[^1] It said the citizen keeps "the right to fight for a remedy."[^2] Another court said "nothing of the kind was ever held."[^3]

[^1]: *Delta v. Epsilon*, 95 U.S. 60, 61 (1877).
[^2]: *Id.*
[^3]: *Omicron v. Pi*, 97 U.S. 70, 71 (1878).

---

Production details: test.
"""

print("the summary's checked count")
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "cases").mkdir()
    (d / "cases" / "Delta v. Epsilon, 95 U.S. 60 (1877).txt").write_text(DELTA, encoding="utf-8")
    memo = d / "memo.md"
    memo.write_text(MEMO_CHECKED, encoding="utf-8")
    for extra in ([], ["--compact"]):
        memo.write_text(MEMO_CHECKED, encoding="utf-8")
        p = subprocess.run([sys.executable, str(SCRIPT), str(memo), "--sources", str(d / "cases"), "--workdir", str(d / "work"), "--append", *extra],
                           capture_output=True, text=True, encoding="utf-8")
        out = json.loads(p.stdout)
        check(out["counts"] == {"needs_review": 1, "verbatim": 1, "no_source": 1} and out.get("checked") == 2,
              "%s: 'checked' counts the needs_review and the verbatim quotation, not the one with no source (%s, %s)" % (extra or "full", out["counts"], out.get("checked")))
        check("Of 3 quotations, 2 were checked and 1 could not be checked" in memo.read_text(encoding="utf-8"),
              "%s: and it is the number the addendum gives" % (extra or "full"))

# 2027-01-01: a failed check stays in its own place. (a) A verifier error on one of a note's
# sources does not replace NOT FOUND, or a needs_review, from another: a stand-in verifier fails on
# the Broken source and runs the real one on the rest. (b) An exception inside the in-process check
# of one quotation is that quotation's error, and the audit goes on: a copy of the verifier whose
# check_quote raises on one quotation. Invented text.
REAL_VERIFIER = HERE.parent / "cite-check" / "scripts" / "verify_quotes.py"
BROKEN = "Syllabus.\n\fThe citizen keeps the right to everything said here in a sentence of its own.\n"
MEMO_ERRORS = """# Title

## 1. Analysis

The Court said "the citizen keeps a sentence that no source holds anywhere."[^1] It said the citizen keeps "the right to flight for a remedy in the courts."[^2]

[^1]: *Broken v. Case*, 96 U.S. 1, 2 (1877); *Delta v. Epsilon*, 95 U.S. 60, 61 (1877).
[^2]: *Broken v. Case*, 96 U.S. 1, 2 (1877); *Delta v. Epsilon*, 95 U.S. 60, 61 (1877).

---

Production details: test.
"""
FAKE_CLI = """import runpy, sys
if "Broken" in sys.argv[1]:
    print("not a result")
    sys.exit(3)
sys.argv[0] = %r
runpy.run_path(%r, run_name="__main__")
""" % (str(REAL_VERIFIER), str(REAL_VERIFIER))
RAISING = """

_real_check_quote = check_quote


def check_quote(raw, views, first_page, quote, pincite, fold_view=None):
    if "explode" in quote:
        raise RuntimeError("invented failure")
    return _real_check_quote(raw, views, first_page, quote, pincite, fold_view=fold_view)
"""
# The runner is an entry script like check_memo_quotes.py itself, so it does what that script's
# `if __name__ == "__main__":` does before main(): use_utf8(). Without it, Python 3.11 to 3.14 on
# Windows writes the summary to the pipe in the ANSI code page (an em dash as byte 0x97).
RUNNER = """import sys
from pathlib import Path
sys.path.insert(0, %r)
from utf8_stdio import use_utf8
use_utf8()
import check_memo_quotes as cmq
cmq.BUNDLED_VERIFIER = cmq.VERIFIER = Path(sys.argv.pop(1))
sys.exit(cmq.main(sys.argv[1:]))
""" % str(HERE)
MEMO_RAISE = """# Title

## 1. Analysis

The Court said the citizen keeps "the right to fight and explode for a remedy."[^1] It said the citizen keeps "the right to fight for a remedy in the courts."[^2]

[^1]: *Delta v. Epsilon*, 95 U.S. 60, 61 (1877).
[^2]: *Id.*

---

Production details: test.
"""

print("a failed check stays in its own place")
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "cases").mkdir()
    (d / "cases" / "Delta v. Epsilon, 95 U.S. 60 (1877).txt").write_text(DELTA, encoding="utf-8")
    (d / "cases" / "Broken v. Case, 96 U.S. 1 (1877).txt").write_text(BROKEN, encoding="utf-8")
    (d / "fake_cli.py").write_text(FAKE_CLI, encoding="utf-8")
    memo = d / "memo.md"
    memo.write_text(MEMO_ERRORS, encoding="utf-8")
    p = subprocess.run([sys.executable, str(SCRIPT), str(memo), "--sources", str(d / "cases"), "--workdir", str(d / "work"),
                        "--verifier", str(d / "fake_cli.py")], capture_output=True, text=True, encoding="utf-8")
    out = json.loads(p.stdout)
    by_note = {r["citedTo"]: r for r in out["rows"]}
    r = by_note["n.1"]
    check(r.get("status") == "not_found", "(a) an error from the first source does not replace NOT FOUND from the second (%s, %s)" % (r.get("status"), r.get("note")))
    r = by_note["n.2"]
    check(r.get("status") == "needs_review" and r.get("page") == 61 and "joined letters" in r.get("note", ""),
          "(a) nor a needs_review from the second, which keeps its page (%s, %s)" % (r.get("status"), r.get("page")))

    # (b): the real verifier's text with check_quote raising on one quotation, loaded in process.
    (d / "raising").mkdir()
    (d / "raising" / "quote_matching.py").write_bytes(REAL_VERIFIER.with_name("quote_matching.py").read_bytes())
    (d / "raising" / "verify_quotes.py").write_text(REAL_VERIFIER.read_text(encoding="utf-8") + RAISING, encoding="utf-8")
    (d / "runner.py").write_text(RUNNER, encoding="utf-8")
    memo.write_text(MEMO_RAISE, encoding="utf-8")
    p = subprocess.run([sys.executable, str(d / "runner.py"), str(d / "raising" / "verify_quotes.py"), str(memo), "--sources", str(d / "cases"),
                        "--workdir", str(d / "work2"), "--append"], capture_output=True)
    # Read as bytes and decoded here, so output that is not UTF-8 fails a check instead of the
    # decode raising inside subprocess (or leaving stdout None on Windows).
    try:
        stdout = p.stdout.decode("utf-8")
    except UnicodeDecodeError as e:
        stdout = ""
        check(False, "(b) the summary is UTF-8 (byte %d is not: %s)" % (e.start, e.reason))
    check(p.returncode == 0, "(b) an exception in one quotation's check does not end the audit (exit %s: %s)"
          % (p.returncode, p.stderr.decode("utf-8", "replace")[-300:]))
    out = json.loads(stdout or "{}")
    by_note = {r["citedTo"]: r for r in out.get("rows", [])}
    r = by_note.get("n.1", {})
    check(r.get("status") == "error" and r.get("note") == "the quote verifier failed on this quotation (RuntimeError)",
          "(b) that quotation is reported as an error, naming the exception's type only (%s, %s)" % (r.get("status"), r.get("note")))
    check(stdout and "invented failure" not in stdout + memo.read_text(encoding="utf-8"),
          "(b) and the exception's message, which could carry source text, is in neither the summary nor the addendum")
    r = by_note.get("n.2", {})
    check(r.get("status") == "verbatim" and r.get("page") == 61 and out.get("checked") == 1,
          "(b) and the next quotation is still checked (%s, %s, checked %s)" % (r.get("status"), r.get("page"), out.get("checked")))
    check("Not checked (error)" in memo.read_text(encoding="utf-8"), "(b) the addendum is written, with that row not checked")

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
    # (second review of the merge) a cite after a history phrase is another decision's, whether or
    # not a parenthetical stands before the phrase
    check(files.get("380 f3d 50") == str(d / "e.txt") and "503 us 70" not in files and "390 f3d 60" not in files,
          "(d) only the copy's own first cite keys the file, not the decision after 'aff'd' (%s)" % sorted(files))
    check("504 us 80" in files and "300 f3d 9" not in files, "(e) a case in another reporter inside '(quoting ...)' does not get the file")
    check("501 us 11" in files and "401 us 21" not in files, "(a) a case named in '(quoting ...)' does not get the quoting case's file (%s)" % sorted(files))
    check("170 f4th 470" in files and "160 f4th 380" not in files, "(b) the case a 'denying reh'g of' names, in the same reporter, does not get it")
    check(files.get("502 us 12") == str(d / "c.txt") and files.get("112 sct 300") == str(d / "c.txt"), "(c) a parallel cite in another reporter before the year still reaches the file")
    check(by_url.get("https://example.org/a") == "501 us 11" and len(files) == 6, "by_url takes the first key, and nothing else is keyed (%s)" % sorted(files))


def run_case(d, memo_text, manifest=None, sources_dir=None, *extra):
    """One fixture, run as it is and (T22) in every linked form, which must give the same summary."""
    out, memo = _run_case_once(d, memo_text, manifest, sources_dir, *extra)
    first = next((l for l in memo_text.split("\n") if l.strip() and not l.startswith("#")), "")[:40]
    same_with_links("fixture '%s...'" % first, memo_text, lambda t: _run_case_once(d, t, manifest, sources_dir, *extra)[0],
                    {e.get("url"): e.get("citation") for e in manifest or [] if e.get("url")})
    _run_case_once(d, memo_text, manifest, sources_dir, *extra)
    return out, memo


def _run_case_once(d, memo_text, manifest=None, sources_dir=None, *extra):
    memo = d / "memo.md"
    memo.write_text(memo_text, encoding="utf-8")
    args = [str(memo), "--workdir", str(d / "work")]
    if manifest is not None:
        (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        args += ["--manifest", str(d / "manifest.json")]
    if sources_dir is not None:
        args += ["--sources", str(sources_dir)]
    # The CLI and pipes are exercised above. Reuse the interpreter for the
    # thousands of linked variants, still parsing fresh arguments and files.
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        cmq.main(args + list(extra))
    try:
        return json.loads(stdout.getvalue()), memo
    except ValueError:
        return {"raw": stdout.getvalue() + stderr.getvalue(), "rows": []}, memo


with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    passage = "the agency disclosed its reasons in full"
    path = d / "opinion.txt"
    source = ("<<pg. 11>> " + passage + ". <<pg. 12>> " + passage + ". " + PAD)
    path.write_text(source, encoding="utf-8")
    check_one = cmq.run_verifier()
    src = {"path": str(path), "firstPage": 10}
    r = check_one(src, passage, d, "12")
    check(r.get("page") == 12 and r.get("warnings"), "a repeated quote selects the pinned occurrence and preserves the warning")
    manifest = [{"citation": "Alpha v. Beta, 500 U.S. 10 (1991)", "file": str(path)}]
    memo_text = 'See 90 U.S. 40, 11. The court said "' + passage + '."[^1]\n\n[^1]: Alpha v. Beta, 500 U.S. 10, 13 (1991).'
    out, _ = _run_case_once(d, memo_text, manifest, None, "--compact")
    r = (out.get("pinDiffers") or [{}])[0]
    check("rows" not in out and r.get("memoPins") == ["13"] and r.get("warnings") and out.get("needsReview"),
          "compact output preserves the pin mismatch and warning, excluding another case's inline page")
    path.write_text("The agency declined to disclose the report.", encoding="utf-8")
    check(check_one(src, passage, d, "12").get("status") == "not_found", "a change at the same path invalidates the source cache")
    bad = d / "bad.py"
    bad.write_text("""print('{"results":[{"status":"verbatim"}]}')
raise SystemExit(2)
""", encoding="utf-8")
    prev = cmq.VERIFIER
    try:
        cmq.VERIFIER = bad
        check(cmq.run_verifier()(src, passage, d, None).get("status") == "error", "a failed custom verifier cannot certify a quote")
    finally:
        cmq.VERIFIER = prev


print("A string cite: each source's own pin is the one its quotation is judged by")
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    passage = "the agency disclosed its reasons in full"
    alpha, gamma = d / "alpha.txt", d / "gamma.txt"
    alpha.write_text("<<pg. 10>> Alpha begins. <<pg. 12>> " + passage + ". " + PAD, encoding="utf-8")
    gamma.write_text("<<pg. 40>> Gamma begins. <<pg. 44>> nothing on the point is said here. " + PAD, encoding="utf-8")
    manifest = [{"citation": "Alpha v. Beta, 500 U.S. 10 (1991)", "file": str(alpha)},
                {"citation": "Gamma v. Delta, 501 U.S. 40 (1992)", "file": str(gamma)}]
    body = 'The court said "' + passage + '."[^1]\n\n[^1]: '
    for note, want, what in (
            ("Alpha v. Beta, 500 U.S. 10, 12 (1991); see also Gamma v. Delta, 501 U.S. 40, 44 (1992).", "matches",
             "the right pin beside another source's pin matches"),
            ("Alpha v. Beta, 500 U.S. 10, 19 (1991); see also Gamma v. Delta, 501 U.S. 40, 44 (1992).", "differs",
             "a wrong pin beside another source's pin is reported"),
            ("Alpha v. Beta, 500 U.S. 10, 19 (1991); see also Gamma v. Delta, 501 U.S. 40, 12 (1992).", "differs",
             "the other source's pin does not stand in for this one's"),
            ("Alpha v. Beta, 500 U.S. 10 (1991); see also Gamma v. Delta, 501 U.S. 40, 12 (1992).", "pin not tied to this source",
             "a source with no pin of its own is not judged by the other's"),
            ("Alpha v. Beta, 500 U.S. 10 (1991); Gamma v. Delta, 501 U.S. 40 (1992); id. at 12.", "pin not tied to this source",
             "a pin in a part that names no source stays untied")):
        out, _ = _run_case_once(d, body + note, manifest, None)
        r = (out.get("rows") or [{}])[0]
        check(r.get("page") == 12 and r.get("pin") == want and len(out.get("pinDiffers") or []) == (want == "differs"),
              "%s (%s)" % (what, r.get("pin")))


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
OTHER_CASES = [TWO_CASES[0], {"citation": "Delta v. Gamma, 90 U.S. 40 (1875)", "file": "beta.txt"}]
out, rows = run_manifest(
    'First "the first invented holding binds the lower courts"[^1] Then "the second invented holding limits the reach of the remedy"[^2] '
    'Again "limits the reach of the remedy at law in all cases"[^3] Alpha\'s words pinned on Delta: "binds the lower courts in every circuit of the land"[^4]\n\n'
    "[^1]: *Alpha v. Beta*, 501 U.S. 11, 12 (1991); *Delta v. Gamma*, 90 U.S. 40, 41 (1875).\n[^2]: *Delta*, *supra* note 1, at 41.\n[^3]: *Id.* at 42.\n[^4]: *Delta*, *supra* note 1, at 43.\n",
    OTHER_CASES, {"alpha.txt": CASE_A, "beta.txt": CASE_B})
check(ok7(rows.get("n.2", {})) and rows["n.2"].get("sources") == ["90 U.S. 40"], "'*Delta*, *supra* note 1' takes only the part that names Delta (%s)" % rows.get("n.2", {}).get("sources"))
check(ok7(rows.get("n.3", {})) and rows["n.3"].get("sources") == ["90 U.S. 40"], "and the Id. after it is Delta, not note 1's first case (%s)" % rows.get("n.3", {}).get("sources"))
check(rows.get("n.4", {}).get("status") == "found_elsewhere" and rows["n.4"].get("sources") == ["90 U.S. 40"],
      "Alpha's words under '*Delta*, *supra* note 1' are not confirmed: found in a different source (%s)" % rows.get("n.4", {}).get("status"))
# a name that two parts give (Beta is a party to both cases; the second-party short form of Alpha
# v. Beta is as likely as Beta v. Gamma): ambiguous, so no source and no Id. target
out, rows = run_manifest(
    'Said "the first invented holding binds the lower courts"[^2] Then "binds the lower courts in every circuit of the land"[^3]\n\n'
    "[^1]: *Alpha v. Beta*, 501 U.S. 11, 12 (1991); *Beta v. Gamma*, 90 U.S. 40, 41 (1875).\n[^2]: *Beta*, *supra* note 1, at 12.\n[^3]: *Id.* at 13.\n",
    TWO_CASES, {"alpha.txt": CASE_A, "beta.txt": CASE_B})
check(not rows.get("n.2", {}).get("sources") and rows.get("n.2", {}).get("status") in ("found_uncited", "no_source"),
      "'*Beta*, *supra* note 1' with Beta a party to both cases: no source, never verbatim (%s, %s)" % (rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))
check("n.3" in rows and not rows["n.3"].get("sources") and not ok7(rows["n.3"]), "and the Id. after it resolves to nothing (%s)" % rows.get("n.3", {}).get("sources"))
# note 1 cites a case with a run copy and an article with none: 'Hart' names the article
out, rows = run_manifest(
    'Hart wrote "the first invented holding binds the lower courts"[^2] and "binds the lower courts in every circuit of the land"[^3]\n\n'
    "[^1]: *Alpha v. Beta*, 501 U.S. 11, 12 (1991); Robin Hart, *Second Synthetic Title Here*, 30 Sample L.J. 200 (1995).\n[^2]: Hart, *supra* note 1, at 205.\n[^3]: *Id.* at 206.\n",
    TWO_CASES[:1], {"alpha.txt": CASE_A})
check(not rows.get("n.2", {}).get("sources") and not ok7(rows.get("n.2", {})) and "n.3" in rows and not rows["n.3"].get("sources") and not ok7(rows["n.3"]),
      "'Hart, supra note 1' to a note whose only keyed source is the case: not the case, and nor is the Id. after it (%s, %s)"
      % (rows.get("n.2", {}).get("status"), rows.get("n.3", {}).get("status")))
for label, cites in (("two authors with one surname", ("Avery Hart, *First Synthetic Title Here*", "Robin Hart, *Second Synthetic Title Here*")),
                     ("the name a word in the other part's title", ("Avery Cole, *A Reply to Hart on the Clause*", "Robin Hart, *Second Synthetic Title Here*"))):
    out, rows = run_manifest(
        'One "the second invented article argues for a broad reading"[^2]\n\n'
        "[^1]: %s, 12 Example L. Rev. 100 (1990), https://example.org/a1; %s, 30 Sample L.J. 200 (1995), https://example.org/a2.\n[^2]: Hart, *supra* note 1, at 205.\n" % cites,
        [{"citation": "First article, 12 Example L. Rev. 100 (1990)", "url": "https://example.org/a1", "file": "a1.txt"},
         {"citation": "Second article, 30 Sample L.J. 200 (1995)", "url": "https://example.org/a2", "file": "a2.txt"}],
        {"a1.txt": "Article one. It is said that the first invented article argues for a narrow reading of the clause." + FILLER,
         "a2.txt": "Article two. It is said that the second invented article argues for a broad reading of the clause." + FILLER})
    check(not rows.get("n.2", {}).get("sources") and not ok7(rows.get("n.2", {})),
          "'Hart, supra note 1', %s: ambiguous, no source (%s)" % (label, rows.get("n.2", {}).get("status")))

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
# (second review of the merge) a bare triple two documents give does not say which is meant: no
# source, rather than a verbatim against whichever holds the words; the title says which
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources") and not ok7(rows.get("n.2", {})) and not rows["n.2"].get("sources"),
      "two documents giving one triple, the notes giving the triple alone: no source for either (%s | %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.2", {}).get("status")))
out, rows = run_manifest('The notice says "the first notice alone uses these invented words"[^1] and the correction "the second notice alone uses those invented words"[^2]\n\n'
                         "[^1]: Notice of Rule, 90 Fed. Reg. 8449, 8450.\n[^2]: Correction to Notice, 90 Fed. Reg. 8449, 8451.\n",
                         [{"citation": "Notice of Rule, 90 Fed. Reg. 8449 (Jan. 20, 2025)", "file": "n1.txt"}, {"citation": "Correction to Notice, 90 Fed. Reg. 8449 (Feb. 1, 2025)", "file": "n2.txt"}],
                         {"n1.txt": "Notice. Here the first notice alone uses these invented words." + FILLER, "n2.txt": "Correction. Here the second notice alone uses those invented words." + FILLER})
check(ok7(rows.get("n.1", {})) and "n1.txt" in (rows["n.1"].get("checkedAgainst") or "") and ok7(rows.get("n.2", {})) and "n2.txt" in (rows["n.2"].get("checkedAgainst") or ""),
      "with their titles, each note reaches its own document (%s | %s)" % (rows.get("n.1", {}).get("checkedAgainst"), rows.get("n.2", {}).get("checkedAgainst")))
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

print("T18 second review: filed documents in every shape; cases that look like them")
FILED_SHAPES = ["Brief for Respondent, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)",
                "Transcript of Oral Argument, Gamma v. Delta, 604 U.S. 2 (2025) (No. 24-1)",
                "Petitioner's Brief at 12, Gamma v. Delta, 603 U.S. 595 (2024)",
                "Tr. of Oral Arg. 30, Gamma v. Delta, 603 U.S. 597 (2024)",
                "Compl. ¶ 12, Gamma v. Delta, 100 F. Supp. 3d 7 (D.D.C. 2015)",
                "First Amended Complaint ¶ 12, Gamma v. Delta, 100 F. Supp. 3d 8 (D.D.C. 2015)",
                "Amicus Brief of Rho at 5, Gamma v. Delta, 603 U.S. 599 (2024)",
                "Application for a Stay at 3, Gamma v. Delta, 604 U.S. 1 (2025)",
                "Brief of Smith, Jones & Co. as Amici Curiae at 4, Gamma v. Delta, 603 U.S. 598 (2024)",
                "Reply Brief for Petitioner 7, Gamma v. Delta, 603 U.S. 596 (2024)",
                "Brief for Appellant at 12, People v. Pi, 100 N.Y.2d 5 (2000)",
                "*See* Brief for Respondent at 12, *Gamma v. Delta*, 603 U.S. 593 (2024)"]
CASE_SHAPES = ["Brief v. Jones, 100 F.3d 5 (2d Cir. 1996)", "In re Complaint of Rho Shipping, 100 F.3d 6 (2d Cir. 1996)",
               "Order of Railroad Telegraphers v. Railway Express Agency, 321 U.S. 342 (1944)", "Petition of Kinsman Transit Co., 338 F.2d 708 (2d Cir. 1964)",
               "Letter Carriers v. Austin, 418 U.S. 264 (1974)", "Motion Picture Patents Co. v. Universal Film Mfg. Co., 243 U.S. 502 (1917)",
               "Opinion of the Justices, 300 Mass. 500 (1938)", "Memorandum Opinion for the Attorney General (Jan. 5, 2001), 25 Op. O.L.C. 1",
               "Fisher v. University of Iota (Iota II), 579 U.S. 365 (2016)"]
for c in FILED_SHAPES:
    check(cmq.is_filed(c), "a filed document: %s" % c)
for c in CASE_SHAPES:
    check(not cmq.is_filed(c), "not a filed document: %s" % c)
K2 = keys_of(FILED_SHAPES[:11] + CASE_SHAPES)
check(all(K2.get(i, [""])[0].startswith("0 doc") for i in range(11)), "every filed shape gets a document key (%s)" % [K2.get(i) for i in range(11)])
check([K2.get(i) for i in range(11, 11 + len(CASE_SHAPES))] == [["100 f3d 5"], ["100 f3d 6"], ["321 us 342"], ["338 f2d 708"], ["418 us 264"], ["243 us 502"], ["0 doc 18"], ["25 opolc 1"], ["579 us 365"]],
      "every case shape keeps its case key; the advisory opinion, in a reporter the script does not know, a document key (%s)" % [K2.get(i) for i in range(11, 11 + len(CASE_SHAPES))])
check(("300", "mass", "500") in cmq.DOC_CITES and not any(t[1] in ("ny2d", "us", "fsupp3d") for t in cmq.DOC_CITES),
      "the advisory opinion seeds its own cite; no filed document seeds any (%s)" % sorted(cmq.DOC_CITES))
print("T18 second review: a case or opinion with a parenthetical before its cite")
for cite, note in (("Fisher v. University of Iota (Iota II), 579 U.S. 365 (2016)", "*Fisher v. University of Iota*, 579 U.S. 365, 370 (2016)"),
                   ("Memorandum Opinion for the Attorney General (Jan. 5, 2001), 25 Op. O.L.C. 1", "Memorandum Opinion for the Attorney General (Jan. 5, 2001), 25 Op. O.L.C. 1, 3")):
    out, rows = run_manifest('The source said "the first invented holding binds the lower courts"[^1]\n\n[^1]: %s.\n' % note, [{"citation": cite, "file": "alpha.txt"}], {"alpha.txt": CASE_A})
    check(ok7(rows.get("n.1", {})) and "alpha.txt" in (rows["n.1"].get("checkedAgainst") or ""), "the run's copy keyed by the cite after the parenthetical: %s (%s)" % (cite[:40], rows.get("n.1", {}).get("status")))
K3 = keys_of(["Report of the Committee (2001) (applying Eta v. Theta, 400 U.S. 9 (1970))", "Report of the Board (2001), discussing Eta v. Theta, 400 U.S. 9 (1970)",
              "Avery Cole, First Title (Part II), 12 Example L. Rev. 100 (1990)"])
check(K3.get(0, [""])[0].startswith("0 doc") and K3.get(1, [""])[0].startswith("0 doc"),
      "a case named only inside a parenthetical, or after other words, still does not key the document (%s)" % [K3.get(0), K3.get(1)])
check(cmq.DOC_CITES.get(("12", "examplelrev", "100")) == K3.get(2), "an article whose title holds a parenthesis seeds its cite (%s)" % cmq.DOC_CITES)

print("T18 second review: a quotation from a brief, cited to the brief")
BRIEF_ENT = [{"citation": "Brief for Respondent at 12, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)", "url": "https://example.org/brief", "file": "brief.txt"}]
for label, tail in (("no URL in the note", ""), ("the brief's URL in the note", ", https://example.org/brief")):
    out, rows = run_manifest('The respondent argued "the invented rule reaches every federal officer without exception"[^1] Then "reaches every federal officer"[^2]\n\n'
                             "[^1]: Brief for Respondent at 14, *Gamma v. Delta*, 603 U.S. 593 (2024) (No. 23-939)%s.\n[^2]: *Id.* at 15.\n" % tail, BRIEF_ENT, {"brief.txt": BRIEF_TEXT})
    check(ok7(rows.get("n.1", {})) and "brief.txt" in (rows["n.1"].get("checkedAgainst") or "") and "603 U.S. 593" not in rows["n.1"].get("sources", []),
          "%s: checked against the run's copy of the brief, never the case (%s, %s)" % (label, rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))
    check(ok7(rows.get("n.2", {})) and "brief.txt" in (rows["n.2"].get("checkedAgainst") or ""), "%s: the Id. after it is the brief (%s)" % (label, rows.get("n.2", {}).get("status")))
out, rows = run_manifest('The petitioner argued "the invented rule reaches every federal officer without exception"[^1]\n\n'
                         "[^1]: Brief for Petitioner at 14, *Gamma v. Delta*, 603 U.S. 593 (2024).\n",
                         BRIEF_ENT + [{"citation": "Gamma v. Delta, 603 U.S. 593 (2024)", "file": "case.txt"}], {"brief.txt": BRIEF_TEXT, "case.txt": BRIEF_TEXT})
check(not rows.get("n.1", {}).get("sources") and not ok7(rows.get("n.1", {})) or rows.get("n.1", {}).get("status") == "found_uncited",
      "a brief the run did not keep: no reporter key, never checked against the opinion (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))
TWO_ORDERS = [{"citation": "Order at 3, Tau v. Upsilon, No. 23 Civ. 1234 (S.D.N.Y. Mar. 1, 2024)", "file": "o1.txt"},
              {"citation": "Order at 5, Tau v. Upsilon, No. 23 Civ. 1234 (S.D.N.Y. Jun. 1, 2024)", "file": "o2.txt"}]
out, rows = run_manifest('The June order says "the second order alone uses these particular invented words"[^1] and, pinned on it, "the first order alone uses these other invented words"[^2]\n\n'
                         "[^1]: Order at 6, *Tau v. Upsilon*, No. 23 Civ. 1234 (S.D.N.Y. Jun. 1, 2024).\n[^2]: Order at 7, *Tau v. Upsilon*, No. 23 Civ. 1234 (S.D.N.Y. Jun. 1, 2024).\n",
                         TWO_ORDERS, {"o1.txt": "Order. Here the first order alone uses these other invented words." + FILLER, "o2.txt": "Order. Here the second order alone uses these particular invented words." + FILLER})
check(ok7(rows.get("n.1", {})) and "o2.txt" in (rows["n.1"].get("checkedAgainst") or "") and rows.get("n.2", {}).get("status") in ("not_found", "found_elsewhere"),
      "two orders with one title in one docket are told apart by their date (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.2", {}).get("status")))

same_day = [dict(TWO_ORDERS[0], citation=TWO_ORDERS[0]["citation"].replace("Mar. 1", "Jun. 1")), TWO_ORDERS[1]]
out, rows = run_manifest('The order says "the second order alone uses these particular invented words"[^1]\n\n'
                         "[^1]: Order at 6, *Tau v. Upsilon*, No. 23 Civ. 1234 (S.D.N.Y. Jun. 1, 2024).\n",
                         same_day, {"o1.txt": "Order. Here the second order alone uses these particular invented words." + FILLER, "o2.txt": "Order. Nothing quoted here." + FILLER})
check(not rows.get("n.1", {}).get("sources") and not ok7(rows.get("n.1", {})),
      "two orders with one title, docket and date: the note cannot say which, so neither (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))
out, rows = run_manifest('The appellant argued "the brief alone contains these particular invented words"[^1]\n\n'
                         "[^1]: Brief for Appellant at 12, *People v. Pi*, 100 N.Y.2d 5 (2000).\n",
                         [{"citation": "People v. Pi, 100 N.Y.2d 5 (2000)", "file": "pi.txt"}],
                         {"pi.txt": "Opinion. The court repeats that the brief alone contains these particular invented words." + FILLER})
check(not rows.get("n.1", {}).get("sources") and not ok7(rows.get("n.1", {})),
      "a brief cited by its state-reporter case cite is not checked against the case's copy (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))
out, rows = run_manifest('Hart wrote "the first invented holding binds the lower courts"[^2]\n\n'
                         "[^1]: *Alpha v. Hart*, 501 U.S. 11, 12 (1991); Robin Hart, *Second Synthetic Title Here*, 30 Sample L.J. 200 (1995).\n[^2]: Hart, *supra* note 1, at 205.\n",
                         TWO_CASES[:1], {"alpha.txt": CASE_A})
check(not rows.get("n.2", {}).get("sources") and not ok7(rows.get("n.2", {})),
      "'Hart, supra note 1' to a note naming Hart in a keyed case and in an article with no copy: ambiguous (%s, %s)" % (rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))

print("T18 second review: a filed document's state-reporter cite; a shared cite and a URL")
out, rows = run_manifest('The court said "the brief alone contains these particular invented words"[^1]\n\n[^1]: *People v. Pi*, 100 N.Y.2d 5, 9 (2000).\n',
                         [{"citation": "Brief for Appellant at 12, People v. Pi, 100 N.Y.2d 5 (2000)", "file": "brief.txt"}],
                         {"brief.txt": "Brief. We argue that the brief alone contains these particular invented words." + FILLER})
check(not ok7(rows.get("n.1", {})), "a quotation cited to the case is not confirmed against a brief that gives a state-reporter cite (%s)" % rows.get("n.1", {}).get("status"))
out, rows = run_manifest('The correction says "the first notice alone uses these invented words"[^1]\n\n[^1]: Correction to Notice, 90 Fed. Reg. 8449, 8451 (Feb. 1, 2025), https://example.org/n2.\n',
                         [{"citation": "Notice of Rule, 90 Fed. Reg. 8449 (Jan. 20, 2025)", "url": "https://example.org/n1", "file": "n1.txt"},
                          {"citation": "Correction to Notice, 90 Fed. Reg. 8449 (Feb. 1, 2025)", "url": "https://example.org/n2", "file": "n2.txt"}],
                         {"n1.txt": "Notice. Here the first notice alone uses these invented words." + FILLER, "n2.txt": "Correction. Here the second notice alone uses those invented words." + FILLER})
check(not ok7(rows.get("n.1", {})) and rows.get("n.1", {}).get("sources") == ["Correction to Notice, 90 Fed. Reg. 8449 (Feb. 1, 2025)"],
      "a note whose URL reaches one of two documents sharing a cite does not also take the other (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))

print("T18 third review: the run's only copy of a filed document is not taken for another one")
SHARED = "Paper. Here the shared invented words appear in both of these papers, as stated." + FILLER
SHARED_Q = "the shared invented words appear in both of these papers"


def one_doc(note, kept):
    """The memo quotes words that are in the run's one kept document, citing note."""
    out, rows = run_manifest('Text "%s"[^1]\n\n[^1]: %s\n' % (SHARED_Q, note), [{"citation": kept, "file": "a.txt"}], {"a.txt": SHARED})
    return rows.get("n.1", {})


for label, note, kept in (
        ("a brief in another docket, the number only in the parenthetical", "Brief for Respondent at 5, *Gamma v. Delta* (No. 18-500).", "Brief for Respondent at 12, Gamma v. Delta (No. 23-939)"),
        ("a June order; the run kept the March order", "Order at 2, *Tau v. Upsilon*, No. 23 Civ. 1234 (S.D.N.Y. Jun. 1, 2024).", "Order at 3, Tau v. Upsilon, No. 23 Civ. 1234 (S.D.N.Y. Mar. 1, 2024)"),
        ("the same, docket without 'No.'", "Order at 2, *Tau v. Upsilon*, 23 Civ. 1234 (S.D.N.Y. Jun. 1, 2024).", "Order at 3, Tau v. Upsilon, 23 Civ. 1234 (S.D.N.Y. Mar. 1, 2024)"),
        ("the same, the run's citation without a pin", "Order at 2, *Tau v. Upsilon*, No. 23 Civ. 1234 (S.D.N.Y. Jun. 1, 2024).", "Order, Tau v. Upsilon, No. 23 Civ. 1234 (S.D.N.Y. Mar. 1, 2024)"),
        ("a letter of another date", "Letter from Sen. Rho to Att'y Gen. Sigma at 2 (Mar. 9, 2022).", "Letter from Sen. Rho to Att'y Gen. Sigma at 1 (Jan. 5, 2021)"),
        ("a memorandum of another date", "Memorandum for the Counsel to the Board at 4 (Mar. 9, 2002).", "Memorandum for the Counsel to the Board at 1 (Jan. 5, 2001)"),
        ("Exhibit 5; the run kept Exhibit 4", "Exhibit 5 to Declaration of Rho at 2, *Tau v. Upsilon*, No. 23 Civ. 1234 (S.D.N.Y. Mar. 1, 2024).", "Exhibit 4 to Declaration of Rho at 2, Tau v. Upsilon, No. 23 Civ. 1234 (S.D.N.Y. Mar. 1, 2024)"),
        ("Exhibit 5 with no pin; the run kept Exhibit 4", "Exhibit 5, *Tau v. Upsilon*, No. 23 Civ. 1234.", "Exhibit 4, Tau v. Upsilon, No. 23 Civ. 1234"),
        ("Dkt. 46; the run kept Dkt. 45", "Dkt. 46 at 3, *United States v. Rho*, No. 23 Cr. 1.", "Dkt. 45 at 3, United States v. Rho, No. 23 Cr. 1"),
        # no parenthetical on either side, so only the case cites tell the two briefs apart
        ("a brief in another case of the same parties (only the case cite differs)", "Brief for Respondent at 5, *Gamma v. Delta*, 590 U.S. 100.", "Brief for Respondent at 12, Gamma v. Delta, 603 U.S. 593")):
    r = one_doc(note, kept)
    check(not ok7(r) and not r.get("sources"), "%s: no match, never verbatim (%s, %s)" % (label, r.get("status"), r.get("sources")))
for label, note, kept in (
        ("the same brief, no parenthetical in the note", "Brief for Respondent 5, *Gamma v. Delta*, 603 U.S. 593.", "Brief for Respondent at 12, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)"),
        ("the same order, the note giving the year only", "Order at 2, *Tau v. Upsilon*, No. 23 Civ. 1234 (2024).", "Order at 3, Tau v. Upsilon, No. 23 Civ. 1234 (S.D.N.Y. Mar. 1, 2024)"),
        ("the same transcript", "Tr. of Oral Arg. 30, *Gamma v. Delta*, 603 U.S. 593 (2024).", "Tr. of Oral Arg. 12, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)"),
        ("the same order, its month spelled out", "Order at 2, *Tau v. Upsilon*, No. 23 Civ. 1234 (S.D.N.Y. March 1, 2024).", "Order at 3, Tau v. Upsilon, No. 23 Civ. 1234 (S.D.N.Y. Mar. 1, 2024)"),
        ("a paper known by its number", "Pretrial Order No. 5, at 2.", "Pretrial Order No. 5"),
        ("the same hearing transcript at another page and line", "Hr'g Tr. 14:2, *United States v. Rho*, No. 23 Cr. 1.", "Hr'g Tr. 3:1, United States v. Rho, No. 23 Cr. 1"),
        ("the same exhibit", "Exhibit 4 to Declaration of Rho at 7, *Tau v. Upsilon*, No. 23 Civ. 1234 (S.D.N.Y. Mar. 1, 2024).", "Exhibit 4 to Declaration of Rho at 2, Tau v. Upsilon, No. 23 Civ. 1234 (S.D.N.Y. Mar. 1, 2024)")):
    r = one_doc(note, kept)
    check(ok7(r) and "a.txt" in (r.get("checkedAgainst") or ""), "%s: matched (%s)" % (label, r.get("status")))

print("T18 third review: a filed paper by its structure, whatever it is called")
OPINION = [{"citation": "United States v. Rho, 600 U.S. 1 (2023)", "file": "a.txt"}]
PAPERS = ["Indictment ¶ 12", "Dkt. 45 at 3", "ECF No. 45, at 3", "Plea Agreement ¶ 4", "Joint Status Report at 2", "Judgment at 1", "Statement of Interest of the United States at 4",
          "Pl.'s Opp. 5", "Def.'s Mem. 5", "Cert. Pet. 12", "Pet. App. 12a", "Hr'g Tr. 14:2", "Report and Recommendation at 6", "Supp. Br. 3", "Jury Instructions at 9", "Stay Appl. 12", "U.S. Br. 14", "Sentencing Hr'g 14:2"]
for t in PAPERS:
    check(cmq.is_filed("%s, United States v. Rho, 600 U.S. 1 (2023)" % t), "a filed paper: %s, United States v. Rho, ..." % t)
for c in ("The Government's Brief, United States v. Rho, 600 U.S. 1 (2023)", "Brief in opposition, United States v. Rho, 600 U.S. 1 (2023)", "Protective Order, Tau v. Upsilon, No. 23 Civ. 1234"):
    check(cmq.is_filed(c), "a filed paper with no pin, its title not opening with the word: %s" % c)
check(cmq.is_filed("The Order issued in 2020, Alpha v. Beta, 501 U.S. 11 (1991)"), "(changed, second review of the merge) a sentence holding a paper's word before a case is read as a paper: it cannot be told from a title")
check(not cmq.is_filed("The Court held as much in 2020, Alpha v. Beta, 501 U.S. 11 (1991)"), "a sentence with no paper's word before a case is not a paper")
for t in ("Indictment ¶ 12", "ECF No. 45, at 3", "Hr'g Tr. 14:2"):
    out, rows = run_manifest('Text "%s"[^1]\n\n[^1]: %s, *United States v. Rho*, 600 U.S. 1 (2023).\n' % (SHARED_Q, t), OPINION, {"a.txt": SHARED})
    check(not ok7(rows.get("n.1", {})) and not rows.get("n.1", {}).get("sources"), "a quotation cited to '%s, ...' is not checked against the opinion (%s)" % (t, rows.get("n.1", {}).get("status")))
NOT_FILED = ["Motion Picture Ass'n of Am., Inc. v. Rho, 500 U.S. 5 (1991)", "Response Oncology, Inc. v. Rho, 100 F.3d 5 (2d Cir. 1996)", "Order of St. Rho, Inc. v. Sigma, 500 U.S. 6 (1991)",
             "Letter Carriers, Branch 496 v. Austin, 418 U.S. 264 (1974)", "Avery Cole, Alpha v. Beta Revisited, 12 Example L. Rev. 100 (1990)",
             "Exec. Order No. 13,769, 82 Fed. Reg. 8977 (Jan. 27, 2017)", "Exec. Order No. 13769, 82 Fed. Reg. 8977 (Jan. 27, 2017)", "The Federalist No. 78, at 465 (Avery Cole)",
             "Id. at 5, Alpha v. Beta", "Brief for Respondent, supra note 3, at 5, Gamma v. Delta",
             # a party name past a comma that ends in a number; a number with a comma in it; a case name with a pin
             "Letter Carriers, Branch 496 v. Lodge 12, 418 U.S. 264 (1974)", "Exec. Order 13,769, 82 Fed. Reg. 8977 (Jan. 27, 2017)",
             "Alpha v. Beta at 15, Gamma v. Delta, 90 U.S. 40 (1875)"]
for c in NOT_FILED:
    check(not cmq.is_filed(c), "not a filed document: %s" % c)
K4 = keys_of(NOT_FILED[:6])
check([K4.get(i) for i in range(4)] == [["500 us 5"], ["100 f3d 5"], ["500 us 6"], ["418 us 264"]], "the party names that run past a comma keep their case keys (%s)" % [K4.get(i) for i in range(4)])
check(cmq.DOC_CITES.get(("12", "examplelrev", "100")) == K4.get(4) and cmq.DOC_CITES.get(("82", "fedreg", "8977")) == K4.get(5),
      "an article whose title opens with a case name and the executive order seed their own cites (%s)" % sorted(cmq.DOC_CITES))
check(cmq.is_filed("Avery Brief, Alpha v. Beta Revisited, 12 Example L. Rev. 100 (1990)"),
      "(changed, second review of the merge) an article by an author named Brief cannot be told from 'Respondent's Brief, State v. Pi, 100 N.J. 5': a paper")
ALPHA_ONLY = [{"citation": "Alpha v. Beta, 501 U.S. 11 (1991)", "file": "a.txt"}]
for label, note in (("prose naming the Court's opinion before the case", "The Court's Opinion is plain on this, *Alpha v. Beta*, 501 U.S. 11, 15 (1991)."),
                    ("prose naming a paper before the case", "As the Reply concedes, *Alpha v. Beta*, 501 U.S. 11, 15 (1991), controls.")):
    r = one_doc(note, ALPHA_ONLY[0]["citation"])
    check(not ok7(r) and not r.get("sources"), "(changed, second review of the merge) %s: read as a paper, so not checked against the case (%s, %s)" % (label, r.get("status"), r.get("sources")))
for label, note in (("prose with no paper's word before the case", "As the Court explained, *Alpha v. Beta*, 501 U.S. 11, 15 (1991)."),
                    ("prose naming a paper, then a signal before the case", "The Order issued in 2020, see *Alpha v. Beta*, 501 U.S. 11, 15 (1991).")):
    r = one_doc(note, ALPHA_ONLY[0]["citation"])
    check(ok7(r) and r.get("sources") == ["501 U.S. 11"], "%s: the case's own source (%s, %s)" % (label, r.get("status"), r.get("sources")))
for note in ("The Government's Memorandum of law at 5, *Alpha v. Beta*, 501 U.S. 11 (1991).", "Respondent's Brief, *Alpha v. Beta*, 501 U.S. 11 (1991)."):
    r = one_doc(note, ALPHA_ONLY[0]["citation"])
    check(not ok7(r) and not r.get("sources"), "limit 555: '%s' is a paper, not checked against the opinion (%s, %s)" % (note[:40], r.get("status"), r.get("sources")))
NJ = [{"citation": "State v. Pi, 100 N.J. 5 (1985)", "file": "nj.txt"}]
out, rows = run_manifest('X "the first invented holding binds the lower courts"[^1]\n\n[^1]: Respondent\'s Brief, *State v. Pi*, 100 N.J. 5 (1985).\n', NJ, {"nj.txt": CASE_A})
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "limit 555: a pinless brief before an N.J. cite is not checked against the opinion (%s)" % rows.get("n.1", {}).get("status"))
out, rows = run_manifest('One "the shared invented words appear"[^1] Two "%s"[^2]\n\n[^1]: *Motion Picture Ass\'n of Am., Inc. v. Rho*, 500 U.S. 5, 6 (1991).\n[^2]: *Motion Picture Ass\'n*, 500 U.S. at 9.\n' % SHARED_Q,
                         [{"citation": "Motion Picture Ass'n of Am., Inc. v. Rho, 500 U.S. 5 (1991)", "file": "a.txt"}], {"a.txt": SHARED})
check(ok7(rows.get("n.2", {})) and rows["n.2"].get("sources") == ["500 U.S. 5"], "the short form of a case whose name runs past a comma finds it (%s)" % rows.get("n.2", {}).get("status"))

print("T18 third review: a name before supra must stand in the target part before its parenthesis")
HART_ENT = [{"citation": "Alpha v. Beta, 501 U.S. 11 (1991)", "file": "alpha.txt"}, {"citation": "Robin Hart, Commentary on the Invented Rule, 30 Sample L.J. 200 (1995)", "file": "hart.txt"}]
HART_TEXT = "Hart article. The author says that only Hart wrote these particular invented words in the piece." + FILLER
for label, paren, ents in (("discussing an article the run kept", "(discussing Robin Hart, *Commentary on the Invented Rule*, 30 Sample L.J. 200 (1995))", HART_ENT),
                           ("citing the article", "(citing Robin Hart, *Commentary on the Invented Rule*, 30 Sample L.J. 200, 205 (1995))", HART_ENT),
                           ("citing an article the run did not keep", "(citing Robin Hart, *Commentary on the Invented Rule*, 30 Sample L.J. 200, 205 (1995))", HART_ENT[:1])):
    out, rows = run_manifest('x "the first invented holding binds the lower courts"[^2] y "binds the lower courts in every circuit"[^3]\n\n'
                             "[^1]: *Alpha v. Beta*, 501 U.S. 11, 12 (1991) %s.\n[^2]: Hart, *supra* note 1, at 205.\n[^3]: *Id.* at 206.\n" % paren,
                             ents, {"alpha.txt": CASE_A, "hart.txt": HART_TEXT})
    check("501 U.S. 11" not in (rows.get("n.2", {}).get("sources") or []) and not ok7(rows.get("n.2", {})) and not ok7(rows.get("n.3", {})),
          "'Hart, supra note 1' to a one-part note naming Hart only in the case's parenthetical, %s: not the case, nor the Id. after it (%s, %s)"
          % (label, rows.get("n.2", {}).get("status"), rows.get("n.3", {}).get("status")))
for label, ptr in (("a bare 'Supra note 1'", "*Supra* note 1, at 13."), ("the case's own name", "*Alpha*, *supra* note 1, at 13.")):
    out, rows = run_manifest('x "binds the lower courts in every circuit"[^2]\n\n[^1]: *Alpha v. Beta*, 501 U.S. 11, 12 (1991).\n[^2]: %s\n' % ptr, HART_ENT[:1], {"alpha.txt": CASE_A})
    check(ok7(rows.get("n.2", {})) and rows["n.2"].get("sources") == ["501 U.S. 11"], "%s to a one-part, one-source note takes its source (%s)" % (label, rows.get("n.2", {}).get("status")))
out, rows = run_manifest('x "only Hart wrote these particular invented words"[^3]\n\n[^1]: *Alpha v. Beta*, 501 U.S. 11, 12 (1991).\n'
                         "[^2]: Robin Hart, *Commentary on the Invented Rule*, 30 Sample L.J. 200 (1995).\n[^3]: *Compare* *Alpha*, *supra* note 1, at 12, *with* Hart, *supra* note 2, at 205.\n",
                         HART_ENT, {"alpha.txt": CASE_A, "hart.txt": HART_TEXT})
check(ok7(rows.get("n.3", {})) and "hart.txt" in (rows["n.3"].get("checkedAgainst") or ""),
      "two pointers in one note: each name is read from its own pointer, so 'with Hart, supra note 2' takes the article (%s)" % rows.get("n.3", {}).get("status"))

print("T18 third review: a cite in the paragraph is a source only when the notes give none")
SRC2 = [{"citation": "Alpha v. Beta, 501 U.S. 11 (1991)", "file": "alpha.txt"}, {"citation": "Beta v. Gamma, 90 U.S. 40 (1875)", "file": "beta.txt"}]
out, rows = run_manifest('In Alpha v. Beta, 501 U.S. 11 (1991), the Court spoke. Later Beta v. Gamma said "the first invented holding binds the lower courts"[^1]\n\n'
                         "[^1]: *Beta v. Gamma*, 90 U.S. 40, 41 (1875).\n", SRC2, {"alpha.txt": CASE_A, "beta.txt": CASE_B})
check(rows.get("n.1", {}).get("status") == "found_elsewhere" and rows["n.1"].get("sources") == ["90 U.S. 40"] and "alpha.txt" in (rows["n.1"].get("checkedAgainst") or ""),
      "words cited to the note's case and found only in a case the paragraph names: found_elsewhere, not verbatim (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))
out, rows = run_manifest('In Alpha v. Beta, 501 U.S. 11, 12 (1991), the Court said "the first invented holding binds the lower courts" and moved on.\n', SRC2, {"alpha.txt": CASE_A, "beta.txt": CASE_B})
r = next(iter(rows.values()), {})
check(ok7(r) and r.get("sources") == ["501 U.S. 11"], "a quotation with no footnote is still checked against the cite in its paragraph (%s, %s)" % (r.get("status"), r.get("sources")))
out, rows = run_manifest('In Alpha v. Beta, 501 U.S. 11 (1991), the Court said "the first invented holding binds the lower courts"[^1]\n\n[^1]: *Alpha*, 501 U.S. at 12.\n',
                         SRC2, {"alpha.txt": CASE_A, "beta.txt": CASE_B})
check(ok7(rows.get("n.1", {})) and rows["n.1"].get("sources") == ["501 U.S. 11"], "the note and the paragraph citing one case: verbatim (%s)" % rows.get("n.1", {}).get("status"))

print("T18 final review: a paper with a pin before a case whose name opens like a party's; a footnote that resolves to nothing")
for note, kept in (("Brief for Respondent at 12, *Branch v. Rho*, 538 U.S. 254 (2003) (No. 01-1437).", "Branch v. Rho, 538 U.S. 254 (2003)"),
                   ("Brief for Petitioner at 5, *Local 28 of the Sheet Metal Workers v. Rho*, 478 U.S. 421 (1986).", "Local 28 of the Sheet Metal Workers v. Rho, 478 U.S. 421 (1986)"),
                   ("Tr. of Oral Arg. 30, *Lodge 76 v. Rho*, 427 U.S. 132 (1976).", "Lodge 76 v. Rho, 427 U.S. 132 (1976)"),
                   ("Indictment ¶ 12, *Co. of Rho v. Sigma*, 500 U.S. 9 (1991).", "Co. of Rho v. Sigma, 500 U.S. 9 (1991)")):
    check(cmq.is_filed(note.replace("*", "")), "a filed paper, its pin before a party name on the run-on list: %s" % note)
    r = one_doc(note, kept)
    check(not ok7(r) and not r.get("sources"), "a quotation cited to '%s' is not checked against the opinion (%s)" % (note[:40], r.get("status")))
for c in ("Exhibit 5, Local 28 of the Sheet Metal Workers v. Rho, 478 U.S. 421 (1986)", "ECF No. 45, Lodge 76 v. Rho, 427 U.S. 132 (1976)"):
    check(cmq.is_filed(c), "a filed paper, an exhibit number or a docket entry before a party name on the run-on list: %s" % c)
for c in ("Brief for Appellant, State v. Pi, 100 N.J. 5 (1985) (No. A-12).", "The United States' Memorandum in opposition at 5, United States v. Rho, 600 U.S. 1 (2023).",
          "The Government's Brief in support, Alpha v. Beta, 501 U.S. 11 (1991)"):
    check(cmq.is_filed(c), "a filed paper (a pinless brief in a reporter with J. in its name; a title ending 'in opposition' or 'in support'): %s" % c)
for c in ("The Court's Opinion is plain at 5, Alpha v. Beta, 501 U.S. 11 (1991)", "As the Reply concedes at 5, Alpha v. Beta, 501 U.S. 11 (1991)",
          "Avery Brief, Alpha v. Beta Revisited, 12 Example L.J. 100 (1990)"):
    check(cmq.is_filed(c), "(changed, second review of the merge) read as a filed paper (prose holding a paper's word; an article by an author named Brief): %s" % c)
check(not cmq.is_filed("As the Court held at 5, Alpha v. Beta, 501 U.S. 11 (1991)"), "prose with a pin and no paper's word is not a filed paper")
N2_SRC = [{"citation": "Alpha v. Beta, 501 U.S. 11 (1991)", "file": "alpha.txt"}]
for label, memo in (("a brief the run has no copy of", 'In Alpha v. Beta, 501 U.S. 11 (1991), the petitioner argued that "the first invented holding binds the lower courts"[^1]\n\n'
                     "[^1]: Brief for Petitioner at 5, *Alpha v. Beta*, 501 U.S. 11 (1991) (No. 90-1).\n"),
                    ("an article the run has no copy of", 'In Alpha v. Beta, 501 U.S. 11 (1991), the Court spoke. Hart wrote that "the first invented holding binds the lower courts"[^1]\n\n'
                     "[^1]: Robin Hart, *Commentary on the Invented Rule*, 30 Sample L.J. 200, 205 (1995).\n")):
    out, rows = run_manifest(memo, N2_SRC, {"alpha.txt": CASE_A})
    r = rows.get("n.1", {})
    check(r.get("status") == "found_uncited" and not r.get("sources") and "alpha.txt" in (r.get("checkedAgainst") or ""),
          "a footnote citing %s, the words in the case the paragraph names: found_uncited, never verbatim (%s, %s)" % (label, r.get("status"), r.get("sources")))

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
    # Changed in the second review: the part's journal cite keys no run copy, and its words hold the
    # whole title of the copy its address names, so the address names that copy, wherever it stands
    # (on the title, on the cite, around the citation, or bare after it); with no address, nothing.
    check(got["title"] == got["cite"] == got["whole"] == got["bare"] and got["bare"][:2] == (["0 doc 1"], ["0 doc 1"]) and got["none"][:2] == ([], []),
          "(11, changed again) an address in a part whose journal cite keys no copy names the copy whose whole title the part holds, in every place (%s)" % (got,))
    notes, _ = cmq.parse_memo('A "first words here."[^1]\n\n[^1]: Avery Cole & Robin Hart, *Another Title Altogether*, 12 Example L. Rev. 100, 104 (1990), https://example.org/ch.\n', by_url)
    check(notes["1"]["keys"] == [], "an address to a copy whose title the part does not hold adds nothing (%s)" % notes["1"]["keys"])
    check(got["title"] == got["cite"] == got["whole"] == got["bare"], "(14, changed again) the article's three link forms read as the note with its bare address, note and short form (%s)" % got)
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
    # (second review of the merge) an order is a filed paper, identified by its title, case and date
    # alone: a link on it adds no source (here the address is the article's, not the order's)
    check("0 doc 1" not in got[0] and "0 doc 1" not in got[1], "after a quoting parenthetical, each part is judged alone: a link on an order adds no source (%s)" % got)
    n6 = 'A "words here."[^1]\n\n[^1]: *Alpha v. Beta*, 12 U.S. 34, 36 (1990) (quoting *Gamma*, 1 U.S. 2, 3); see also *Synthetic Title of the Article*, %s.\n'
    got = [cmq.parse_memo(n6 % w, by_url)[0]["1"]["keys"] for w in ("2020", "[2020](https://example.org/ch)")]
    check("0 doc 1" not in got[0] and "0 doc 1" in got[1], "after a quoting parenthetical, each part is judged alone: a link in a part with no cite of its own gives it its source (%s)" % got)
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
    notes, _ = cmq.parse_memo('A "words here."[^1]\n\n[^1]: *Synthetic Title of the Article* (2020), <HTTPS://example.org/ch>.\n', by_url)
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

def run_linked(memo_text, entries, texts):
    """run_manifest for a memo already written with links: run once, as it is (the linked forms
    of link_variant are for a memo without links)."""
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        man = []
        for e in entries:
            (d / e["file"]).write_text(texts[e["file"]], encoding="utf-8")
            man.append(dict(e, file=str(d / e["file"])))
        out, _ = _run_case_once(d, memo_text, man)
        return out, {r["citedTo"]: r for r in out.get("rows", [])}


print("Codex review of the merge (1): a link's address on a title chooses among the documents its part's cite keys")
TIDAL = [{"citation": "Tidal Notice, 88 Fed. Reg. 7711 (Jan. 3, 2023)", "url": "https://example.org/tidal", "file": "n1.txt"},
         {"citation": "Correction to Tidal Notice, 88 Fed. Reg. 7711 (Feb. 9, 2023)", "url": "https://example.org/tidal-corr", "file": "n2.txt"}]
TIDAL_TX = {"n1.txt": "Notice. Here the original notice alone holds these invented words." + FILLER, "n2.txt": "Correction. Here the correction alone holds those invented words." + FILLER,
            "a.txt": "Alpha. Here the original notice alone holds these invented words." + FILLER}
TQ = 'The correction says "the original notice alone holds these invented words"[^1]\n\n'
CORR = "Correction to Tidal Notice, 88 Fed. Reg. 7711 (Feb. 9, 2023)"
for label, note in (("its address bare after the citation", "Correction to Tidal Notice, 88 Fed. Reg. 7711, 7712 (Feb. 9, 2023), https://example.org/tidal-corr."),
                    ("its address as a link on the title", "[Correction to Tidal Notice](https://example.org/tidal-corr), 88 Fed. Reg. 7711, 7712 (Feb. 9, 2023).")):
    # (the bare form also runs every linked form, name+moved among them, against the memo as it is)
    out, rows = (run_linked if "](" in note else run_manifest)(TQ + "[^1]: %s\n" % note, TIDAL, TIDAL_TX)
    r = rows.get("n.1", {})
    check(r.get("status") == "not_found" and r.get("sources") == [CORR], "a correction sharing its notice's page, %s: checked against the correction alone (%s, %s)" % (label, r.get("status"), r.get("sources")))
out, rows = run_linked(TQ + "[^1]: [Correction to Tidal Notice](https://example.org/alpha), 88 Fed. Reg. 7711, 7712 (Feb. 9, 2023).\n",
                         TIDAL + [{"citation": "Alpha v. Beta, 501 U.S. 11 (1991)", "url": "https://example.org/alpha", "file": "a.txt"}], TIDAL_TX)
check("501 U.S. 11" not in (rows.get("n.1", {}).get("sources") or []), "a link on the title to a source the part's cite does not key adds no source (%s)" % rows.get("n.1", {}).get("sources"))

print("Codex review of the merge (4): filed-paper identity")
D45 = [{"citation": "Dkt. 45, Alder v. Birch, No. 22-66 (D. Mass. 2023)", "file": "d45.txt"}]
D45_TX = {"d45.txt": "Docket entry. Here the docket paper alone holds these invented words." + FILLER}
DQ = 'The paper says "the docket paper alone holds these invented words"[^1]\n\n'
for note, want in (("Dkt. 46, *Alder v. Birch*, No. 22-66 (D. Mass. 2023).", False), ("Dkt. 45 at 3, *Alder v. Birch*, No. 22-66 (D. Mass. 2023).", True),
                   ("Dkt. 45, *Alder v. Birch*, No. 22-66 (D. Mass. 2023).", True), ("ECF No. 46, *Alder v. Birch*, No. 22-66 (D. Mass. 2023).", False)):
    out, rows = run_manifest(DQ + "[^1]: %s\n" % note, D45, D45_TX)
    check(ok7(rows.get("n.1", {})) == want, "an unpinned docket-entry number is the paper's identity: '%s' %s the kept Dkt. 45 (%s)" % (note[:22], "takes" if want else "does not take", rows.get("n.1", {}).get("status")))
FERN = [{"citation": "Fern v. Pines, 411 F.3d 40 (1st Cir. 2005)", "url": "https://example.org/fern", "file": "fern.txt"}]
FERN_TX = {"fern.txt": "Opinion. Here the docket paper alone holds these invented words." + FILLER}
for label, note in (("a parenthetical in the title", "Declaration of Vale (Exhibit A), *Fern v. Pines*, 411 F.3d 40 (1st Cir. 2005)."),
                    ("a link on the caption inside a docket-only brief cite", "Brief for Respondent at 4, [*Fern v. Pines*](https://example.org/fern), No. 04-1234 (1st Cir. 2004)."),
                    ("the same with no pin", "Brief for Respondent, [*Fern v. Pines*](https://example.org/fern), No. 04-1234 (1st Cir. 2004).")):
    out, rows = (run_linked if "](" in note else run_manifest)(DQ + "[^1]: %s\n" % note, FERN, FERN_TX)
    r = rows.get("n.1", {})
    check(not ok7(r) and not r.get("sources"), "a filed paper, %s: the opinion is no candidate (%s, %s)" % (label, r.get("status"), r.get("sources")))
check(cmq.is_filed("Declaration of Vale (Exhibit A), Fern v. Pines, 411 F.3d 40 (1st Cir. 2005)") and not cmq.is_filed("Fisher v. University of Texas (Fisher II), 579 U.S. 365 (2016)")
      and not cmq.is_filed("Memorandum Opinion for the Attorney General (Jan. 5, 2001), 25 Op. O.L.C. 1"),
      "a parenthetical inside a paper's title does not end it; a case or an opinion with a parenthetical before its cite stays one")

print("Codex review of the merge (5): --sources file names and a kept file's parts")
with tempfile.TemporaryDirectory() as sd:
    for name in ("Brief for Respondent, Alder v. Birch, 411 F.3d 40.txt", "Rill v. Vane, 412 F.3d 50.txt"):
        Path(sd, name).write_text("x" + FILLER, encoding="utf-8")
    s = cmq.Sources([sd], False, sd)
    check(sorted(s.local) == ["412 f3d 50"], "a file named for a brief is not indexed as the opinion its name cites (%s)" % sorted(s.local))
    for name in ("source-opinion.txt", "source-brief.txt", "lr-t-rd-abc-text.txt", "lr-t-rd-abc-text2.txt"):
        Path(sd, name).write_text("y" + FILLER, encoding="utf-8")
    check([Path(p).name for p in cmq.Sources._parts(str(Path(sd, "source-opinion.txt")))] == ["source-opinion.txt"],
          "the parts of source-opinion.txt do not include source-brief.txt")
    check([Path(p).name for p in cmq.Sources._parts(str(Path(sd, "lr-t-rd-abc-text2.txt")))] == ["lr-t-rd-abc-text.txt", "lr-t-rd-abc-text2.txt"],
          "a text saved in two numbered pieces is still read whole")

print("Codex review of the merge (6): an italic title inside a quoting parenthetical is not a name of the quoting case")
out, rows = run_manifest('A "first words here are"[^1] and "the handbook alone holds these invented words"[^2]\n\n'
                         "[^1]: *Fern v. Pines*, 411 F.3d 40, 41 (1st Cir. 2005) (quoting *River Doctrine Handbook*).\n[^2]: *River Doctrine Handbook* at 11.\n",
                         FERN, {"fern.txt": "Opinion. As the treatise puts it, the handbook alone holds these invented words." + FILLER})
check(not ok7(rows.get("n.2", {})) and not rows.get("n.2", {}).get("sources"), "'River Doctrine Handbook at 11' does not take Fern's copy (%s, %s)" % (rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))
out, rows = run_manifest('A "first words here are"[^1] and "the handbook alone holds these invented words"[^2]\n\n'
                         "[^1]: *Fern v. Pines*, 411 F.3d 40, 41 (1st Cir. 2005) [hereinafter *Fern Opinion Name*].\n[^2]: *Fern Opinion Name* at 41.\n",
                         FERN, {"fern.txt": "Opinion. As the treatise puts it, the handbook alone holds these invented words." + FILLER})
check(ok7(rows.get("n.2", {})), "a hereinafter name outside the parentheticals is still learned (%s)" % rows.get("n.2", {}).get("status"))

print("Codex review of the merge (16): short forms")
RFL = [{"citation": "Rill v. Vane, 411 F.3d 40 (1st Cir. 2005)", "file": "rill.txt"}, {"citation": "Fern v. Pines, 411 F.3d 70 (1st Cir. 2005)", "file": "fern.txt"},
       {"citation": "Lark v. Moss, 421 F.3d 70 (2d Cir. 2005)", "file": "lark.txt"}]
RFL_TX = {"rill.txt": "Rill opinion. Here the rill opinion alone holds these invented words." + FILLER, "fern.txt": "Fern opinion. Here the fern opinion alone holds those invented words." + FILLER,
          "lark.txt": "Lark opinion. Here the lark opinion alone holds other invented words." + FILLER}
TWO = '[^1]: *Rill v. Vane*, 411 F.3d 40, 41 (1st Cir. 2005).\n[^2]: *Fern v. Pines*, 411 F.3d 70, 71 (1st Cir. 2005).\n'
for short, words, want in (("*Rill*, 411 F.3d at 72", "the rill opinion alone holds these invented", None), ("*Fern*, 411 F.3d at 72", "the fern opinion alone holds those invented", ["411 F.3d 70"]),
                           ("*Rill*, 411 F.3d at 45", "the rill opinion alone holds these invented", ["411 F.3d 40"]), ("411 F.3d at 72", "the fern opinion alone holds those invented", ["411 F.3d 70"])):
    out, rows = run_manifest('A "the rill opinion alone holds these"[^1] B "the fern opinion alone holds those"[^2] C "%s"[^3]\n\n%s[^3]: %s.\n' % (words, TWO, short), RFL, RFL_TX)
    r = rows.get("n.3", {})
    check((r.get("sources") or None) == want and (want is None or ok7(r)), "'%s' (Rill at 40, Fern at 70): %s (%s, %s)" % (short, want or "no source, not Fern", r.get("status"), r.get("sources")))
out, rows = run_manifest('A "the fern opinion alone holds those"[^1] B "the fern opinion alone holds those invented"[^2]\n\n'
                         "[^1]: *Fern v. Pines*, 411 F.3d 70, 71 (1st Cir. 2005).\n[^2]: *Fern*, *supra* note 1, at 72; *Lark v. Moss*, 421 F.3d 70, 72 (2d Cir. 2005).\n", RFL, RFL_TX)
check(ok7(rows.get("n.2", {})) and "411 F.3d 70" in (rows["n.2"].get("sources") or []), "'Fern, supra note 1; Lark, 421 F.3d 70': the pointer's part resolves on its own (%s, %s)" % (rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))
out, rows = run_manifest('A "the fern opinion alone holds those"[^1] B "the fern opinion alone holds those invented"[^2] C "the rill opinion alone holds these"[^3]\n\n'
                         "[^1]: *Infra* note 3, at 71.\n[^2]: *Id.* at 72.\n[^3]: *Fern v. Pines*, 411 F.3d 70, 71 (1st Cir. 2005).\n", RFL, RFL_TX)
check(ok7(rows.get("n.2", {})) and rows["n.2"].get("sources") == ["411 F.3d 70"], "'Infra note 3' and the 'Id.' after it: the Id. follows note 3 (%s, %s)" % (rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))

print("Codex review of the merge (18, 20): link titles, reference links, private-use characters")
ALDER = [{"citation": "Alder v. Birch, 411 F.3d 40 (1st Cir. 2005)", "file": "a.txt"}]
ALDER_TX = {"a.txt": "Opinion. Here the clerk must file the record within ten days of the notice." + FILLER}
for label, note in (("parentheses two deep in the destination", '[*Alder v. Birch*](https://library.example/file_(Part_(Two)) "new false quotation"), 411 F.3d 40, 41 (1st Cir. 2005).'),
                    ("a relative destination", '[*Alder v. Birch*](appendices/record.pdf "another false quotation"), 411 F.3d 40, 41 (1st Cir. 2005).')):
    _, qs = cmq.parse_memo('The court said "the clerk must file the record"[^1]\n\n[^1]: %s\n' % note, {})
    check([q["quote"] for q in qs] == ["the clerk must file the record"], "a link's title is never a quotation: %s (%s)" % (label, [q["quote"] for q in qs]))
for label, memo in (("full", 'The court said "the [clerk][role] must file the record"[^1]\n\n[^1]: *Alder v. Birch*, 411 F.3d 40, 41 (1st Cir. 2005).\n\n[role]: https://example.org/clerk\n'),
                    ("collapsed", 'The court said "the [clerk][] must file the record"[^1]\n\n[^1]: *Alder v. Birch*, 411 F.3d 40, 41 (1st Cir. 2005).\n\n[clerk]: https://example.org/clerk\n')):
    _, qs = cmq.parse_memo(memo, {})
    check([q["quote"] for q in qs] == ["the clerk must file the record"], "a %s reference link inside a quotation is its words (%s)" % (label, [q["quote"] for q in qs]))
# (memo-links builder, the workflow's REF_DEF_G) a definition whose destination is on the line after
# its label, and its title on the line after that, is still a definition
for label, defn in (("the destination on the next line", '[role]:\n    https://example.org/clerk\n'),
                    ("the destination and the title on the next lines", '[role]:\n    https://example.org/clerk\n    "the title is no quotation either"\n'),
                    ("the title on the next line", '[role]: <https://example.org/clerk>\n  (the title is no quotation either)\n')):
    memo = 'The court said "the [clerk][role] must file the record"[^1]\n\n[^1]: *Alder v. Birch*, 411 F.3d 40, 41 (1st Cir. 2005).\n\n' + defn
    text, dests = cmq.delink(memo)
    _, qs = cmq.parse_memo(memo, {})
    check([q["quote"] for q in qs] == ["the clerk must file the record"] and "example.org" not in cmq.plain(text) and "title" not in cmq.plain(text)
          and dests.count("https://example.org/clerk") == 2,
          "a reference definition with %s is read as one, and the link using it is its words (%s, %s)" % (label, [q["quote"] for q in qs], dests))
_, qs = cmq.parse_memo('The court said "[t]he clerk [sic] must file"[^1]\n\n[^1]: *Alder v. Birch*, 411 F.3d 40, 41 (1st Cir. 2005).\n', {})
check([q["quote"] for q in qs] == ["[t]he clerk [sic] must file"], "brackets that name no defined reference stay (%s)" % [q["quote"] for q in qs])
notes, qs = cmq.parse_memo('The court said "the clerk must file the record"[^1]\n\n[^1]: *Alder v. Birch*, 411 F.3d 40, 41 (1st Cir. 2005) \U000F0300; \U000F0000 more.\n', {})
check(notes["1"]["keys"] == ["411 f3d 40"] and notes["1"]["urls"] == [], "a private-use character in a footnote is not read as a link mark and does not crash (%s)" % notes["1"])
notes, _ = cmq.parse_memo('X "the clerk must file"[^1]\n\n[^1]: \U000F0000 [*Alder*](https://example.org/a), 411 F.3d 40.\n', {})
check(notes["1"]["urls"] == ["https://example.org/a"], "only the marks delink issues are links (%s)" % notes["1"]["urls"])

print("Codex review of the merge (not blocking): each load of the run's sources starts afresh")
with tempfile.TemporaryDirectory() as sd:
    for name in ("n.txt", "g.txt"):
        Path(sd, name).write_text("z" + FILLER, encoding="utf-8")
    cmq.load_run_sources([{"citation": "Tidal Notice, 88 Fed. Reg. 7711 (Jan. 3, 2023)", "file": str(Path(sd, "n.txt"))}])
    cmq.load_run_sources([{"citation": "River Guide (2020)", "file": str(Path(sd, "g.txt"))}])
    notes, _ = cmq.parse_memo('X "words here now"[^1]\n\n[^1]: Tidal Notice, 88 Fed. Reg. 7711, 7712 (Jan. 3, 2023).\n', {})
    check(notes["1"]["keys"] == [] and list(cmq.DOC_NAMES) == ["0 doc 1"] and not cmq.DOC_CITES,
          "a note citing the first manifest's notice does not reach the second manifest's guide (%s, %s)" % (notes["1"]["keys"], cmq.DOC_NAMES))

print("Codex second review of the merge (T18): refusals where identity was a guess")
HT = [{"citation": "Harbor Tidal Notice, 88 Fed. Reg. 7711 (Jan. 3, 2023)", "url": "https://example.org/tidal", "file": "n1.txt"},
      {"citation": "Correction to Harbor Tidal Notice, 88 Fed. Reg. 7711 (Feb. 9, 2023)", "url": "https://example.org/tidal-corr", "file": "n2.txt"}]
HT_TX = {"n1.txt": "Notice. Here the original notice alone holds these invented words." + FILLER,
         "n2.txt": "Correction. Here the correction alone holds those invented words." + FILLER}
H1 = "[^1]: *Harbor Tidal Notice*, 88 Fed. Reg. 7711 (Jan. 3, 2023), https://example.org/tidal.\n"
HQ = 'A "first words of it"[^1] B "the original notice alone holds these invented words"[^2]\n\n'
CORR2 = "Correction to Harbor Tidal Notice, 88 Fed. Reg. 7711 (Feb. 9, 2023)"
# (f) a name learned from note 1 never overrides the copy note 2's words and address pick
for label, note in (("its address trailing", "*Correction to Harbor Tidal Notice*, 88 Fed. Reg. 7711, 7712 (Feb. 9, 2023), https://example.org/tidal-corr."),
                    ("its address on the title", "[*Correction to Harbor Tidal Notice*](https://example.org/tidal-corr), 88 Fed. Reg. 7711, 7712 (Feb. 9, 2023).")):
    out, rows = run_linked(HQ + H1 + "[^2]: %s\n" % note, HT, HT_TX)
    r = rows.get("n.2", {})
    check(not ok7(r) and r.get("sources") == [CORR2], "f: after note 1 taught 'Harbor Tidal Notice', the correction, %s, is checked against the correction alone (%s, %s)" % (label, r.get("status"), r.get("sources")))
# (f) with no address the words choose; an address the words exclude gives no source
HQ2 = 'B "the original notice alone holds these invented words"[^1]\n\n'
out, rows = run_linked(HQ2 + "[^1]: *Correction to Harbor Tidal Notice*, 88 Fed. Reg. 7711, 7712 (Feb. 9, 2023).\n", HT, HT_TX)
check(not ok7(rows.get("n.1", {})) and rows["n.1"].get("sources") == [CORR2], "f: the correction named at the shared page, no address: the correction alone, not both (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))
out, rows = run_linked(HQ2 + "[^1]: [*Correction to Harbor Tidal Notice*](https://example.org/tidal), 88 Fed. Reg. 7711, 7712 (Feb. 9, 2023).\n", HT, HT_TX)
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "f: the correction named, its title linked to the original: no source (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))
out, rows = run_linked(HQ2 + "[^1]: 88 Fed. Reg. 7711, 7712, https://example.org/tidal.\n", HT, HT_TX)
check(ok7(rows.get("n.1", {})) and rows["n.1"].get("sources") == ["Harbor Tidal Notice, 88 Fed. Reg. 7711 (Jan. 3, 2023)"],
      "f: the triple alone with the original's address: the address chooses between the two the words admit (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))
# (f) a hereinafter name is learned from the copy a link on the title picks, as from a trailing address
HQ3 = 'A "the correction alone holds those"[^1] B "the correction alone holds those invented words"[^2]\n\n'
for label, n1 in (("trailing", "*Correction to Harbor Tidal Notice*, 88 Fed. Reg. 7711 (Feb. 9, 2023) [hereinafter Correction Order], https://example.org/tidal-corr."),
                  ("on the title", "[*Correction to Harbor Tidal Notice*](https://example.org/tidal-corr), 88 Fed. Reg. 7711 (Feb. 9, 2023) [hereinafter Correction Order].")):
    out, rows = run_linked(HQ3 + "[^1]: %s\n[^2]: Correction Order at 3.\n" % n1, HT, HT_TX)
    check(ok7(rows.get("n.2", {})) and rows["n.2"].get("sources") == [CORR2], "f: 'Correction Order at 3' after a hereinafter with the address %s (%s, %s)" % (label, rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))
out, rows = run_linked('A "first words of it"[^1] B "the original notice alone holds these invented words"[^2]\n\n' + H1 + "[^2]: *Correction to Harbor Tidal Notice* at 7712.\n", HT, HT_TX)
check(not ok7(rows.get("n.2", {})) and rows["n.2"].get("sources") != ["Harbor Tidal Notice, 88 Fed. Reg. 7711 (Jan. 3, 2023)"],
      "f: 'Correction to Harbor Tidal Notice at 7712', with no cite, does not take the notice whose learned name it contains (%s, %s)" % (rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))
# (f) a caption link inside a brief cite adds no source, to a reported opinion kept under a document key or to a guide
MASS = [{"citation": "Opinion of the Justices, 300 Mass. 500 (1938)", "url": "https://example.org/mass", "file": "m.txt"},
        {"citation": "River Guide (2020)", "url": "https://example.org/guide", "file": "g.txt"},
        {"citation": "Brief for Respondent, Fern v. Pines, No. 04-1234 (1st Cir. 2004)", "file": "b.txt"}]
MASS_TX = {"m.txt": "Opinion. Here the brief alone holds these invented words." + FILLER, "g.txt": "Guide. Here the brief alone holds these invented words." + FILLER,
           "b.txt": "Brief. Here nothing of the kind." + FILLER}
for target in ("mass", "guide"):
    out, rows = run_linked('X "the brief alone holds these invented words"[^1]\n\n[^1]: Brief for Respondent, [*Fern v. Pines*](https://example.org/%s), No. 04-1234 (1st Cir. 2004).\n' % target, MASS, MASS_TX)
    r = rows.get("n.1", {})
    check(not ok7(r) and r.get("sources") == ["Brief for Respondent, Fern v. Pines, No. 04-1234 (1st Cir. 2004)"], "f: a brief's caption linked to the kept %s: the brief alone (%s, %s)" % (target, r.get("status"), r.get("sources")))
# (f, limit 587) a bare address after a part's own reporter cite adds no other source
out, rows = run_manifest('X "the brief alone holds these invented words"[^1]\n\n[^1]: *Alder v. Birch*, 411 F.3d 40, 41 (1st Cir. 2005), https://example.org/guide.\n',
                         MASS[1:2] + [{"citation": "Alder v. Birch, 411 F.3d 40 (1st Cir. 2005)", "file": "a.txt"}], dict(MASS_TX, **{"a.txt": "Opinion. Nothing of the kind." + FILLER}))
check(not ok7(rows.get("n.1", {})) and rows["n.1"].get("sources") == ["411 F.3d 40"], "f: an unrelated bare address after the case's cite adds nothing (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))
# (g) a filed paper's date and exhibit are identity
DV = [{"citation": "Declaration of Vale (Exhibit A), Fern v. Pines, No. 04-1234 (D. Mass. May 4, 2004)", "file": "dec.txt"}]
DV_TX = {"dec.txt": "Declaration. Here the declaration alone holds these invented words." + FILLER}
for note, want in (("Declaration of Vale (Exhibit A), *Fern v. Pines*, No. 04-1234 (D. Mass. July 6, 2004)", False),
                   ("Declaration of Vale (Exhibit A), *Fern v. Pines*, No. 04-1234 (D. Mass. May 4, 2004)", True),
                   ("Declaration of Vale (Exhibit B), *Fern v. Pines*, No. 04-1234 (D. Mass. May 4, 2004)", False)):
    out, rows = run_manifest('X "the declaration alone holds these invented words"[^1]\n\n[^1]: %s.\n' % note, DV, DV_TX)
    r = rows.get("n.1", {})
    check(ok7(r) == want and (want or not r.get("sources")), "g: '%s' %s the May declaration, Exhibit A (%s)" % (note[26:40] + note[-14:], "takes" if want else "does not take", r.get("status")))
# (g) a date in the title's own parenthetical is part of the paper's date
LV = [{"citation": "Letter (Jan. 5, 2001), Alpha v. Beta, No. 01-1 (D. Mass. 2001)", "file": "let.txt"}]
LV_TX = {"let.txt": "Letter. Here the letter alone holds these invented words." + FILLER}
for note, want in (("Letter (Mar. 3, 2001), *Alpha v. Beta*, No. 01-1 (D. Mass. 2001)", False), ("Letter (Jan. 5, 2001), *Alpha v. Beta*, No. 01-1 (D. Mass. 2001)", True),
                   ("Letter, *Alpha v. Beta*, No. 01-1 (D. Mass. 2001)", True)):
    out, rows = run_manifest('X "the letter alone holds these invented words"[^1]\n\n[^1]: %s.\n' % note, LV, LV_TX)
    check(ok7(rows.get("n.1", {})) == want, "g: '%s' %s the kept letter of Jan. 5 (%s)" % (note[:22], "takes" if want else "does not take", rows.get("n.1", {}).get("status")))
# (g) a docket entry in every spelling is the paper's number; Doc 46 is not Doc. 45
DK = [{"citation": "Doc. 45, Alder v. Birch, No. 22-66 (D. Mass. 2023)", "file": "d45.txt"}]
DK_TX = {"d45.txt": "Docket entry. Here the docket paper alone holds these invented words." + FILLER}
for note, want in (("Doc 46", False), ("Doc 45", True), ("ECF No. 45", True), ("Docket Entry 46", False)):
    out, rows = run_manifest('X "the docket paper alone holds these invented words"[^1]\n\n[^1]: %s, *Alder v. Birch*, No. 22-66 (D. Mass. 2023).\n' % note, DK, DK_TX)
    check(ok7(rows.get("n.1", {})) == want, "g: '%s' %s the kept Doc. 45 (%s)" % (note, "takes" if want else "does not take", rows.get("n.1", {}).get("status")))
check(cmq.filed_ident("Dkt. 45, Alder v. Birch, No. 22-66")[0] == cmq.filed_ident("ECF No. 45, Alder v. Birch, No. 22-66")[0] == "dkt45", "g: Dkt. 45 and ECF No. 45 are one title, dkt45")
# (g) two docket papers saved side by side are two sources, never one text
with tempfile.TemporaryDirectory() as sd:
    for name in ("Alder-dkt45.txt", "Alder-dkt46.txt"):
        Path(sd, name).write_text("y" + FILLER, encoding="utf-8")
    check([Path(p).name for p in cmq.Sources._parts(str(Path(sd, "Alder-dkt46.txt")))] == ["Alder-dkt46.txt"], "g: Alder-dkt46.txt is read alone, not with Alder-dkt45.txt")
    for name in ("Alder-text.txt", "Alder-text2.txt"):
        Path(sd, name).write_text("y" + FILLER, encoding="utf-8")
    check([Path(p).name for p in cmq.Sources._parts(str(Path(sd, "Alder-text.txt")))] == ["Alder-text.txt", "Alder-text2.txt"],
          "g: a text's numbered pieces are read together, without another paper saved under the prefix")
    check([Path(p).name for p in cmq.Sources._parts(str(Path(sd, "Alder-dkt46.txt")))] == ["Alder-dkt46.txt"],
          "g: Alder-dkt46.txt is read alone, not replaced by the text pieces saved under its prefix")
out, rows = run_manifest('X "the docket paper alone holds these invented words"[^1]\n\n[^1]: Dkt. 46, *Alder v. Birch*, No. 22-66 (D. Mass. 2023).\n',
                         [{"citation": "Dkt. 46, Alder v. Birch, No. 22-66 (D. Mass. 2023)", "file": "Alder-dkt46.txt"}],
                         {"Alder-dkt46.txt": "Docket 46. Nothing of that sort." + FILLER, "Alder-dkt45.txt": "Docket 45. Here the docket paper alone holds these invented words." + FILLER})
check(rows.get("n.1", {}).get("status") == "not_found", "g: Dkt. 46's quotation is not confirmed by words that only Dkt. 45, saved beside it, holds (%s)" % rows.get("n.1", {}).get("status"))
# (g, limit 544) the right reporter cite and the wrong caption: no source
out, rows = run_manifest('X "the gamma brief alone holds these invented words"[^1]\n\n[^1]: Brief for Respondent, *Rho v. Sigma*, 603 U.S. 593 (2024).\n',
                         [{"citation": "Brief for Respondent, Gamma v. Delta, 603 U.S. 593 (2024)", "file": "g.txt"}], {"g.txt": "Brief. Here the gamma brief alone holds these invented words." + FILLER})
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "g: a brief cited with the right reporter cite and another caption takes no copy (%s)" % rows.get("n.1", {}).get("status"))
# (limit 555) a paper's title before a party name that a union's branch begins is a paper
out, rows = run_manifest('X "the opinion alone holds these invented words"[^1]\n\n[^1]: Brief for Respondent, *Branch v. Rho*, 538 U.S. 254 (2003).\n',
                         [{"citation": "Branch v. Rho, 538 U.S. 254 (2003)", "file": "o.txt"}], {"o.txt": "Opinion. Here the opinion alone holds these invented words." + FILLER})
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "a brief in Branch v. Rho is not checked against the opinion (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))
# (h) named short forms: a pin outside the named case, a name learned from prose, an unknown name
TWO_RF = '[^1]: *Rill v. Vane*, 411 F.3d 40, 41 (1st Cir. 2005).\n[^2]: *Fern v. Pines*, 411 F.3d 70, 71 (1st Cir. 2005).\n'
for short, words in (("*Fern*, 411 F.3d at 43", "the rill opinion alone holds these invented"), ("*Unknown*, 411 F.3d at 44", "the rill opinion alone holds these invented")):
    out, rows = run_manifest('A "the rill opinion alone holds these"[^1] B "the fern opinion alone holds those"[^2] C "%s"[^3]\n\n%s[^3]: %s.\n' % (words, TWO_RF, short), RFL, RFL_TX)
    check(not ok7(rows.get("n.3", {})) and not rows["n.3"].get("sources"), "h: '%s' (Rill at 40, Fern at 70): no source (%s, %s)" % (short, rows.get("n.3", {}).get("status"), rows.get("n.3", {}).get("sources")))
out, rows = run_manifest('A "the rill opinion alone holds these"[^1] B "the fern opinion alone holds those"[^2] C "the fern opinion alone holds those invented"[^3]\n\n'
                         "[^1]: *Rill v. Vane*, 411 F.3d 40, 41 (1st Cir. 2005).\n[^2]: Unlike Rill, *Fern v. Pines*, 411 F.3d 70, 71 (1st Cir. 2005).\n[^3]: *Rill*, 411 F.3d at 72.\n", RFL, RFL_TX)
check(not ok7(rows.get("n.3", {})) and not rows["n.3"].get("sources"), "h: 'Unlike Rill, Fern v. Pines' does not teach 'Rill' as Fern's name (%s, %s)" % (rows.get("n.3", {}).get("status"), rows.get("n.3", {}).get("sources")))
out, rows = run_manifest('B "the fern opinion alone holds those"[^1] C "the fern opinion alone holds those invented"[^2]\n\n'
                         "[^1]: Unlike Rill, *Fern v. Pines*, 411 F.3d 70, 71 (1st Cir. 2005).\n[^2]: *Rill*, 411 F.3d at 72.\n", RFL, RFL_TX)
check(not ok7(rows.get("n.2", {})) and not rows["n.2"].get("sources"), "h: with no Rill cited in full, 'Rill, 411 F.3d at 72' after 'Unlike Rill, Fern v. Pines' is not Fern (%s, %s)" % (rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))
# (i) an Id. inherits the note's own source, not its parenthetical's
out, rows = run_manifest('A "words of the brief here"[^1] B "the fern opinion alone holds those invented"[^2]\n\n'
                         "[^1]: Brief for Appellant at 4, *Moss v. Lark*, No. 05-77 (1st Cir. 2006) (quoting *Fern v. Pines*, 411 F.3d 70, 71 (1st Cir. 2005)).\n[^2]: *Id.* at 72.\n", RFL, RFL_TX)
check(not ok7(rows.get("n.2", {})) and not rows["n.2"].get("sources"), "i: an Id. after a brief that quotes Fern is not Fern (%s, %s)" % (rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))
out, rows = run_manifest('A "words of the brief here"[^1] B "the fern opinion alone holds those invented"[^2]\n\n'
                         "[^1]: Brief for Appellant at 4, *Moss v. Lark*, No. 05-77 (1st Cir. 2006) (quoting *Fern v. Pines*, 411 F.3d 70, 71 (1st Cir. 2005)).\n[^2]: *Moss*, *supra* note 1, at 5.\n", RFL, RFL_TX)
check(not ok7(rows.get("n.2", {})) and not rows["n.2"].get("sources"), "i: 'Moss, supra note 1' to that note is not Fern either (%s, %s)" % (rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))
out, rows = run_manifest('A "the fern opinion alone holds those"[^1] B "the fern opinion alone holds those invented"[^2] C "fern opinion alone holds"[^3] D "the fern opinion alone"[^4]\n\n'
                         "[^1]: *Infra* note 3, at 71.\n[^2]: *Id.* at 72.\n[^3]: *Infra* note 4, at 71.\n[^4]: *Fern v. Pines*, 411 F.3d 70, 71 (1st Cir. 2005).\n", RFL, RFL_TX)
check(ok7(rows.get("n.2", {})) and rows["n.2"].get("sources") == ["411 F.3d 70"], "i: a chain Infra 3 -> Infra 4 -> Fern, and the Id. after the first, resolves (%s, %s)" % (rows.get("n.2", {}).get("status"), rows.get("n.2", {}).get("sources")))
# (j) a note citing only the decision in a copy's subsequent history does not reach the copy
out, rows = run_manifest('X "the district court alone holds these invented words"[^1]\n\n[^1]: *Pine v. Oak*, 920 F.3d 5, 7 (1st Cir. 2019).\n',
                         [{"citation": "Pine v. Oak, 300 F. Supp. 3d 10, aff'd, 920 F.3d 5 (1st Cir. 2019)", "file": "lower.txt"}],
                         {"lower.txt": "District court. Here the district court alone holds these invented words." + FILLER})
check(not ok7(rows.get("n.1", {})), "j: the affirmance alone is not checked against the lower court's copy (%s)" % rows.get("n.1", {}).get("status"))
# (k) reference links read with the renderer's scope
AB = [{"citation": "Alder v. Birch, 411 F.3d 40 (1st Cir. 2005)", "file": "a.txt"}]
AB_TX = {"a.txt": "Opinion. Here the harbor master must file the record within ten days." + FILLER}
out, rows = run_manifest('The court said "the [harbor] master must file the record"[^1]\n\n[^1]: *Alder v. Birch*, 411 F.3d 40, 41 (1st Cir. 2005).\n\n[harbor]: https://example.org/h\n', AB, AB_TX)
check(rows.get("n.1", {}).get("status") == "verbatim", "k: a defined shortcut reference in a quotation is its words (%s)" % rows.get("n.1", {}).get("status"))
_, qs = cmq.parse_memo('The court said "the [harbor][berth] master must file the record"[^1]\n\n[^1]: *Alder v. Birch*, 411 F.3d 40, 41 (1st Cir. 2005).\n\n```\n[berth]: https://example.org/b\n```\n', {})
check([q["quote"] for q in qs] == ["the [harbor][berth] master must file the record"], "k: a definition inside a code fence defines nothing (%s)" % [q["quote"] for q in qs])
_, qs = cmq.parse_memo('The court said "the [harbor][berth] master must file the record"[^1]\n\n[^1]: *Alder v. Birch*, 411 F.3d 40, 41 (1st Cir. 2005).\n\n```\nnote\n\n[berth]: https://example.org/b\n```\n', {})
check([q["quote"] for q in qs] == ["the [harbor][berth] master must file the record"], "k: a definition inside a code fence with a blank line in it defines nothing (%s)" % [q["quote"] for q in qs])
_, qs = cmq.parse_memo('The court said "the `[harbor](https://example.org/h)` master"[^1]\n\n[^1]: *Alder v. Birch*, 411 F.3d 40, 41 (1st Cir. 2005).\n', {})
check([q["quote"] for q in qs] == ["the `[harbor](https://example.org/h)` master"], "k: a link inside a code span is left as written (%s)" % [q["quote"] for q in qs])

print("Codex third review of the merge (T18): identity the files state, or no source")
HW = "the harbor closes when the bell rings"
HOLDS, HOLDS_NOT = "Here " + HW + " and more." + FILLER, "Here nothing of the kind." + FILLER
HQ1 = 'A "%s."[^1]\n\n' % HW
st = lambda rows, n="n.1": (rows.get(n, {}).get("status"), rows.get(n, {}).get("sources"))
# 1. a hereinafter name is the part's own source's, not a parenthetical's
FR = [{"citation": "Fern v. Pines, 411 F.3d 40 (2005)", "file": "fern.txt"}, {"citation": "Rill v. Vane, 500 U.S. 80 (2007)", "file": "rill.txt"}]
for label, texts, want in (("Rill holds the words", {"fern.txt": HOLDS_NOT, "rill.txt": HOLDS}, False), ("Fern holds them", {"fern.txt": HOLDS, "rill.txt": HOLDS_NOT}, True)):
    out, rows = run_linked('A "first words"[^1] B "%s."[^2]\n\n[^1]: Fern v. Pines, 411 F.3d 40 (2005) [hereinafter Fern Order] (quoting Rill v. Vane, 500 U.S. 80 (2007)).\n'
                           "[^2]: Fern Order at 12.\n" % HW, FR, texts)
    check(ok7(rows.get("n.2", {})) == want and rows.get("n.2", {}).get("sources") == ["411 F.3d 40"],
          "1: 'Fern Order' after '(quoting Rill ...)' is Fern alone, %s: %s (%s)" % (label, "verbatim" if want else "not verbatim", st(rows, "n.2")))
out, rows = run_linked('A "first words"[^1] B "%s."[^2]\n\n[^1]: Marbury v. Madison, 5 U.S. (1 Cranch) 137 (1803) [hereinafter Marbury Opinion].\n[^2]: Marbury Opinion at 170.\n' % HW,
                       [{"citation": "Marbury v. Madison, 5 U.S. (1 Cranch) 137 (1803)", "file": "m.txt"}], {"m.txt": HOLDS})
check(ok7(rows.get("n.2", {})), "1: a name after a nominative-reporter cite is still learned (%s)" % (st(rows, "n.2"),))
# a filed paper's own parenthetical (its date) stays part of what the name is learned for
BRS = [{"citation": "Brief for Respondent, Fern v. Pines, No. 04-1234 (1st Cir. May 2, 2004)", "file": "may.txt"},
       {"citation": "Brief for Respondent, Fern v. Pines, No. 04-1234 (1st Cir. July 9, 2004)", "file": "jul.txt"}]
out, rows = run_linked('A "first words"[^1] B "%s."[^2]\n\n[^1]: Brief for Respondent, Fern v. Pines, No. 04-1234 (1st Cir. May 2, 2004) [hereinafter Resp. Br.].\n'
                       "[^2]: Resp. Br. at 3.\n" % HW, BRS, {"may.txt": HOLDS, "jul.txt": HOLDS_NOT})
check(ok7(rows.get("n.2", {})), "1: a name given to the May brief is the May brief, its date read (%s)" % (st(rows, "n.2"),))
# 2. "Brief of Appellee in Fern v. Pines, 411 F.3d 40" is the brief, not the opinion
OPN = [{"citation": "Fern v. Pines, 411 F.3d 40 (1st Cir. 2005)", "file": "op.txt"}]
out, rows = run_manifest(HQ1 + "[^1]: Brief of Appellee in Fern v. Pines, 411 F.3d 40 (2005).\n", OPN, {"op.txt": HOLDS})
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "2: a brief named 'in' its case is not checked against the opinion (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Brief of Appellee in Fern v. Pines, 411 F.3d 40 (2005).\n",
                         [{"citation": "Brief of Appellee, Fern v. Pines, 411 F.3d 40 (2005)", "file": "br.txt"}], {"br.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "2: and it takes the brief kept as 'Brief of Appellee, Fern v. Pines' (%s)" % (st(rows),))
check(cmq.is_filed("Brief of Appellee in Fern v. Pines, 411 F.3d 40") and not cmq.is_filed("In re Lark, 411 F.3d 40") and not cmq.is_filed("Brief v. Jones, 411 F.3d 40"),
      "2: 'Brief ... in Fern v. Pines' is a paper; 'In re Lark' and 'Brief v. Jones' are cases")
# 3. a date in a paper's title is a date, not a pin; docket numbers must agree
LET = [{"citation": "Letter dated May 3, 2023, Fern v. Pines, No. 22-8 (D. Me. 2023)", "file": "l3.txt"}]
out, rows = run_manifest(HQ1 + "[^1]: Letter dated May 19, 2023, Fern v. Pines, No. 22-8 (D. Me. 2023).\n", LET, {"l3.txt": HOLDS})
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "3: the May 19 letter does not take the May 3 letter (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Letter dated May 3, 2023, Fern v. Pines, No. 22-8 (D. Me. 2023).\n", LET, {"l3.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "3: the May 3 letter takes it (%s)" % (st(rows),))
ORD = [{"citation": "Order, Fern v. Pines, No. 22-1, 411 F.3d 40 (2005)", "file": "o1.txt"}]
out, rows = run_manifest(HQ1 + "[^1]: Order, Fern v. Pines, No. 23-9, 411 F.3d 40 (2005).\n", ORD, {"o1.txt": HOLDS})
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "3: an order in docket 23-9 does not take the one in 22-1, both at 411 F.3d 40 (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Order, Fern v. Pines, No. 22-1, 411 F.3d 40 (2005).\n", ORD, {"o1.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "3: the order in docket 22-1 takes it (%s)" % (st(rows),))
check(cmq.filed_ident("Pretrial Order No. 5, Fern v. Pines")[4] == frozenset() and cmq.filed_ident("ECF No. 45, Fern v. Pines, No. 22-66")[4] == frozenset({"22-66"})
      and cmq.filed_ident("ECF No. 45-2, Fern v. Pines, No. 22-66")[4] == frozenset({"22-66"}),
      "3: a paper's own number and a docket entry are not docket numbers")
# 4. subsequent history spelled out; checkedAgainst names the copy's own citation
PO = [{"citation": "Pine v. Oak, 300 F. Supp. 3d 10, affirmed, 920 F.3d 5 (1st Cir. 2019)", "file": "po.txt"}]
out, rows = run_manifest(HQ1 + "[^1]: Oak v. Elm, 920 F.3d 5, 7 (1st Cir. 2019).\n", PO, {"po.txt": HOLDS})
check(not ok7(rows.get("n.1", {})), "4: 'affirmed, 920 F.3d 5' in a copy's citation does not make it the affirmance (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Pine v. Oak, 300 F. Supp. 3d 10, 12 (D. Me. 2018).\n", PO, {"po.txt": HOLDS})
check(ok7(rows.get("n.1", {})) and str(rows["n.1"].get("checkedAgainst")).startswith("Pine v. Oak, 300 F. Supp. 3d 10, affirmed"),
      "4: the lower court's own cite reaches it, and checkedAgainst names the copy's citation (%s)" % rows.get("n.1", {}).get("checkedAgainst"))
for phrase in ("affirmed", "reversed", "affirming", "reversing", "certiorari denied", "rehearing denied", "rehearing en banc denied", "vacated in part"):
    check(cmq.HISTORY.split("Pine v. Oak, 300 F. Supp. 3d 10, %s, 920 F.3d 5" % phrase, maxsplit=1)[0] == "Pine v. Oak, 300 F. Supp. 3d 10",
          "4: ', %s,' begins subsequent history" % phrase)
check(cmq.HISTORY.split("Reversed Polarity, 12 Example L. Rev. 100", maxsplit=1)[0] == "Reversed Polarity, 12 Example L. Rev. 100",
      "4: a title's own word with no comma before it is not history")
# 5. the title a note names at a shared cite must be the title the copy was kept under
TN = [{"citation": "Harbor Tidal Notice, 88 Fed. Reg. 7711 (Jan. 3, 2023)", "file": "n1.txt"}]
out, rows = run_manifest(HQ1 + "[^1]: *Correction to Harbor Tidal Notice*, 88 Fed. Reg. 7711, 7712 (Feb. 9, 2023).\n", TN, {"n1.txt": HOLDS})
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "5: the correction named, the notice kept alone at its page: no source (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: *Harbor Tidal Notice*, 88 Fed. Reg. 7711, 7712 (Jan. 3, 2023).\n",
                         [{"citation": "Correction to Harbor Tidal Notice, 88 Fed. Reg. 7711 (Feb. 9, 2023)", "file": "n2.txt"}], {"n2.txt": HOLDS})
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "5: the notice named, the correction kept alone: no source (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: *Harbor Tidal Notice*, 88 Fed. Reg. 7711, 7712 (Jan. 3, 2023).\n", TN, {"n1.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "5: the notice named and kept: verbatim (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Avery Cole, *Tides, Bells, and Harbors*, 12 Example L. Rev. 100, 104 (2001).\n",
                         [{"citation": "Avery Cole, Tides, Bells, and Harbors, 12 Example L. Rev. 100 (2001)", "file": "a.txt"}], {"a.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "5: a kept title with commas in it is still that title (%s)" % (st(rows),))
# 6. a reference definition only where a renderer reads one
SV = [{"citation": "North Survey, https://harbor.example/Surveys/N", "url": "https://harbor.example/Surveys/N", "file": "north.txt"},
      {"citation": "South Survey, https://harbor.example/Surveys/S", "url": "https://harbor.example/Surveys/S", "file": "south.txt"}]
SV_TX = {"north.txt": HOLDS, "south.txt": HOLDS_NOT}
out, rows = run_linked(HQ1 + "[^1]: [Minutes], https://harbor.example/Surveys/S.\nThe minutes record it.\n[Minutes]: https://harbor.example/Surveys/N\n", SV, SV_TX)
check(not ok7(rows.get("n.1", {})) and rows["n.1"].get("sources") == ["South Survey, https://harbor.example/Surveys/S"],
      "6: '[Minutes]: ...' on a paragraph's continuation line defines nothing (%s)" % (st(rows),))
out, rows = run_linked(HQ1 + "[^1]: [Minutes].\n\n[Minutes]: https://harbor.example/Surveys/N\n", SV, SV_TX)
check(ok7(rows.get("n.1", {})), "6: after a blank line it is a definition (%s)" % (st(rows),))
_, ds = cmq.delink("[a]: https://x.example/a\n[b]: https://x.example/b\ntext [b]\n")
check(ds[:2] == ["https://x.example/a", "https://x.example/b"], "6: a definition right after another is one (%s)" % ds)
_, ds = cmq.delink("## Sources\n[a]: https://x.example/a\ntext [a]\n")
check(ds[:1] == ["https://x.example/a"], "6: a definition right after a heading is one (%s)" % ds)
_, ds = cmq.delink("Some words.\n[a]: https://x.example/a\ntext [a]\n")
check(ds == [], "6: one right after a paragraph's line is not (%s)" % ds)
# 7. an address's path keeps its case
out, rows = run_linked(HQ1 + "[^1]: North Survey, https://harbor.example/surveys/n.\n", SV[:1], {"north.txt": HOLDS})
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "7: '/surveys/n' does not reach the copy kept from '/Surveys/N' (%s)" % (st(rows),))
out, rows = run_linked(HQ1 + "[^1]: North Survey, HTTPS://Harbor.Example/Surveys/N.\n", SV[:1], {"north.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "7: the scheme and host compare in any case (%s)" % (st(rows),))
check(cmq.norm_url("HTTPS://Harbor.Example/A/B?Q=1.") == "https://harbor.example/A/B?Q=1" and cmq.norm_url("www.Example.org/P/") == "www.example.org/P",
      "7: norm_url lowercases the scheme and host only")

print("Filed papers: an abbreviated title is its spelled-out words; 'the' does not count")
FT = lambda title, tail="at 3, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)": cmq.filed_ident("%s %s" % (title, tail))
for a, b in (("Br. for Resp't", "Brief for Respondent"), ("Brief for the Respondent", "Brief for Respondent"), ("Br. for the Resp't", "Brief for Respondent"),
             ("Br. for Resp.", "Brief for Respondent"), ("Br. for Pet.", "Brief for Petitioner"), ("Reply Br. for Pet'r", "Reply Brief for the Petitioner"),
             ("Br. for Resp'ts in Opp'n", "Brief for the Respondents in Opposition"), ("Pet. for Writ of Cert.", "Petition for Writ of Certiorari"),
             ("Pet. for Reh'g", "Petition for Rehearing"), ("Br. for U.S. as Amicus Curiae", "Brief for the United States as Amicus Curiae"),
             ("Gov't's Br.", "Government's Brief"), ("Tr. of Oral Arg.", "Transcript of Oral Argument"), ("Suppl. Br. for Pet'r", "Supplemental Brief for Petitioner"),
             ("Mem. in Supp. of Defs.' Mot. to Dismiss", "Memorandum in Support of Defendants' Motion to Dismiss"),
             ("Pl.'s Opp'n to Mot. for Summ. J.", "Plaintiff's Opposition to Motion for Summary Judgment"), ("Resp. to Mot. for Prelim. Inj.", "Response to Motion for Preliminary Injunction"),
             ("Aplt. Br.", "Appellant Brief"), ("Aplee. Br.", "Appellee Brief"), ("Decl. of Vale", "Declaration of Vale"), ("Ex. 5 to Aff. of Vale", "Exhibit 5 to Affidavit of Vale"),
             ("J.A.", "Joint Appendix"), ("Pet. App.", "Petition Appendix")):
    check(FT(a) == FT(b) and FT(b) == FT(a), "same paper: '%s' and '%s' (%s)" % (a, b, FT(a)[0]))
# the pairs that stay different: the other party, a reply, a memorandum in support of the motion,
# a supplemental brief, another amicus or party; and an abbreviation that stands for two words
# ("Supp.", "Op.", "Resp." alone, "App.", "Cert. of") is left as written and so matches neither
for a, b in (("Br. for Pet'r", "Brief for Respondent"), ("Br. for Pet.", "Br. for Resp."), ("Br. for Appellant", "Brief for Appellee"), ("Aplt. Br.", "Aplee. Br."),
             ("Br. for Resp't", "Reply Brief for Respondent"), ("Reply Br. for Resp't", "Brief for Respondent"),
             ("Mot. to Dismiss", "Mem. in Supp. of Mot. to Dismiss"), ("Mem. in Supp. of Mot. to Dismiss", "Memorandum in Opposition to Motion to Dismiss"),
             ("Br. for Resp't", "Supplemental Brief for Respondent"), ("Supp. Br. for Resp't", "Supplemental Brief for Respondent"), ("Supp. Br. for Resp't", "Support Brief for Respondent"),
             ("Op. Br.", "Opening Brief"), ("Op. Br.", "Opinion Brief"), ("Resp. Br.", "Response Brief"), ("Resp. Br.", "Respondent Brief"),
             ("App. Br.", "Appellant Brief"), ("App. Br.", "Appellee Brief"), ("Pet. for Reh'g", "Br. for Pet."), ("Cert. of Serv.", "Certiorari of Service"),
             ("Br. of Cato Inst. as Amicus Curiae", "Br. of Rho Found. as Amicus Curiae"), ("Br. for Def. Rho", "Brief for Defendant Sigma"),
             ("Ex. 5 to Decl. of Vale", "Exhibit 6 to Declaration of Vale"), ("Pl.'s Br.", "Defendant's Brief")):
    # (sixth review) the exhibit is its own element of the identity (filed_exhibits), not a title word
    check((FT(a)[0], FT(a)[6]) != (FT(b)[0], FT(b)[6]), "different papers: '%s' and '%s' (%s / %s)" % (a, b, FT(a)[0::6], FT(b)[0::6]))
# the rest of what identifies a paper is unchanged: the docket, the caption, the cites, the date
check(not cmq._same_when(FT("Br. for Resp't", "at 5, Gamma v. Delta (No. 18-500)")[2], FT("Brief for Respondent", "at 12, Gamma v. Delta (No. 23-939)")[2])
      and FT("Br. for Resp't")[1:] == FT("Brief for Respondent")[1:] and FT("Br. for Resp't", "at 3, Rho v. Sigma, 603 U.S. 593 (2024)")[3] == "rho v sigma",
      "the docket, cites and caption of an abbreviated title are read as before")
check(cmq.filed_ident("Doc. 45, Alder v. Birch, No. 22-66")[0] == "dkt45" and cmq.filed_ident("Dkt. 46, Alder v. Birch, No. 22-66")[0] == "dkt46", "docket entries are read as before")
# nothing but a filed paper's title is read this way: an article's title words are as written
check(cmq.title_words("Avery Cole, The Br. for the Resp't") == frozenset({"avery", "cole", "the", "br", "for", "resp", "t"}), "an ordinary source's title words are as before")
# whole memos: the abbreviated note takes the spelled-out copy, and the reverse
out, rows = run_manifest('The respondent argued "the invented rule reaches every federal officer without exception"[^1] Then "reaches every federal officer"[^2]\n\n'
                         "[^1]: Br. for Resp't at 14, *Gamma v. Delta*, 603 U.S. 593 (2024) (No. 23-939).\n"
                         "[^2]: Brief for the Respondent at 15, *Gamma v. Delta*, 603 U.S. 593 (2024) (No. 23-939).\n", BRIEF_ENT, {"brief.txt": BRIEF_TEXT})
for n in ("n.1", "n.2"):
    check(rows.get(n, {}).get("status") == "verbatim" and "Brief for Respondent" in (rows[n].get("checkedAgainst") or ""),
          "%s: 'Br. for Resp't' and 'Brief for the Respondent' take the run's 'Brief for Respondent' (%s, %s)" % (n, rows.get(n, {}).get("status"), rows.get(n, {}).get("sources")))
out, rows = run_manifest('The respondent argued "the invented rule reaches every federal officer without exception"[^1]\n\n'
                         "[^1]: Brief for Respondent at 14, *Gamma v. Delta*, 603 U.S. 593 (2024) (No. 23-939).\n",
                         [dict(BRIEF_ENT[0], citation="Br. for Resp't at 12, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)")], {"brief.txt": BRIEF_TEXT})
check(rows.get("n.1", {}).get("status") == "verbatim" and "Br. for Resp't" in (rows["n.1"].get("checkedAgainst") or ""),
      "'Brief for Respondent' takes the run's 'Br. for Resp't' (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))
# two kept briefs: the abbreviated petitioner's note takes the petitioner's; a reply, a 'Supp.' brief
# and the respondent's words under the petitioner's note are never verbatim against the respondent's
PR = [{"citation": "Brief for Petitioner, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)", "file": "pet.txt"},
      {"citation": "Brief for Respondent, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)", "file": "resp.txt"},
      {"citation": "Gamma v. Delta, 603 U.S. 593 (2024)", "file": "case.txt"}]
PR_TX = {"pet.txt": "Petitioner's brief. We say the petitioner alone wrote these invented words." + FILLER, "resp.txt": BRIEF_TEXT, "case.txt": BRIEF_TEXT}
out, rows = run_manifest('A "the petitioner alone wrote these invented words"[^1] B "reaches every federal officer without exception"[^2] '
                         'C "the invented rule reaches every federal officer"[^3] D "every federal officer without exception"[^4]\n\n'
                         "[^1]: Br. for Pet'r at 4, *Gamma v. Delta*, 603 U.S. 593 (2024) (No. 23-939).\n"
                         "[^2]: Reply Br. for Resp't at 3, *Gamma v. Delta*, 603 U.S. 593 (2024) (No. 23-939).\n"
                         "[^3]: Supp. Br. for Resp't at 3, *Gamma v. Delta*, 603 U.S. 593 (2024) (No. 23-939).\n"
                         "[^4]: Br. for Pet'r at 5, *Gamma v. Delta*, 603 U.S. 593 (2024) (No. 23-939).\n", PR, PR_TX)
check(rows.get("n.1", {}).get("status") == "verbatim" and "Brief for Petitioner" in (rows["n.1"].get("checkedAgainst") or ""),
      "'Br. for Pet'r' takes the petitioner's brief of the two (%s, %s)" % (rows.get("n.1", {}).get("status"), rows.get("n.1", {}).get("sources")))
for n, what in (("n.2", "a reply brief"), ("n.3", "a 'Supp.' brief")):
    check(not rows.get(n, {}).get("sources") and rows.get(n, {}).get("status") != "verbatim",
          "%s the run did not keep: no source, never the respondent's brief or the case (%s, %s)" % (what, rows.get(n, {}).get("status"), rows.get(n, {}).get("sources")))
check(rows.get("n.4", {}).get("status") != "verbatim" and "Brief for Respondent" not in (rows.get("n.4", {}).get("checkedAgainst") or ""),
      "the respondent's words under 'Br. for Pet'r' are not confirmed against the respondent's brief (%s, %s)" % (rows.get("n.4", {}).get("status"), rows.get("n.4", {}).get("sources")))

print("Filed papers: a certiorari petition's names, an amended complaint, a signal before the title")
# a certiorari petition by its short and long names is one paper; "Cert." is certiorari only there
for a, b in (("Pet. for Cert.", "Petition for a Writ of Certiorari"), ("Pet. for Writ of Cert.", "Petition for a Writ of Certiorari"),
             ("Pet. for Cert.", "Petition for Writ of Certiorari"), ("Petition for Certiorari", "Petition for a Writ of Certiorari"),
             ("Pet. for a Writ of Cert.", "Petition for Writ of Certiorari"), ("Cert. Pet.", "Certiorari Petition"),
             ("Br. in Opp'n to Pet. for Cert.", "Brief in Opposition to Petition for a Writ of Certiorari"),
             ("Am. Compl.", "Amended Complaint"), ("First Am. Compl.", "First Amended Complaint"), ("Pl.'s Am. Compl.", "Plaintiff's Amended Complaint"),
             ("Am. Complaint", "Amended Complaint"),
             # each other entry of the table, read where it stands alone
             ("Mem. Op.", "Memorandum Opinion"), ("Br. for Att'y Gen.", "Brief for the Attorney General"), ("Decl. of Att'y Rho", "Declaration of Attorney Rho"),
             ("Tr. of Hr'g", "Transcript of Hearing"), ("Appl. for Stay", "Application for Stay"), ("Mot. for Summ. Adjudication", "Motion for Summary Adjudication"),
             ("Dep. of Vale", "Deposition of Vale"), ("Answer to Interrog.", "Answer to Interrogatory"), ("Req. for Judicial Notice", "Request for Judicial Notice"),
             ("Stip. of Dismissal", "Stipulation of Dismissal"), ("Br. of Rho & Sigma", "Brief of Rho and Sigma")):
    check(FT(a) == FT(b) and FT(b) == FT(a), "same paper: '%s' and '%s' (%s)" % (a, b, FT(a)[0]))
# papers that differ in a word the table reads stay different; an ambiguous abbreviation is not read
for a, b in (("Mot. to Dismiss", "Mot. for Summ. J."), ("Motion to Dismiss", "Motion for Summary Judgment"), ("Mot. to Dismiss", "Motion for Summary Judgment"),
             ("Reply Br.", "Br."), ("Reply Brief for Petitioner", "Br. for Pet'r"), ("Opening Br.", "Reply Br."),
             ("Pl.'s Mot. for Summ. J.", "Def.'s Mot. for Summ. J."), ("Pl.'s Br.", "Pls.' Br."), ("Def.'s Br.", "Defs.' Br."),
             ("Am. Compl.", "Compl."), ("Am. Compl.", "Complaint"), ("Amended Complaint", "Compl."), ("Am. Compl.", "Second Am. Compl."), ("First Am. Compl.", "Second Amended Complaint"),
             ("Opp'n to Mot. to Dismiss", "Mot. to Dismiss"), ("Pl.'s Opp'n to Def.'s Mot. for Summ. J.", "Def.'s Mot. for Summ. J."),
             ("Pet. for Writ of Cert.", "Cross-Pet. for Writ of Cert."), ("Pet. for Cert.", "Br. in Opp'n to Pet. for Cert."), ("Pet. for Cert.", "Reply to Br. in Opp'n"),
             ("Pet. for Cert.", "Petition for Certification"), ("Pet. for Cert.", "Pet. for Writ of Mandamus"), ("Pet. for Writ of Cert.", "Pet. for Reh'g"),
             ("Pet. for Cert.", "Petition for Writ of Certiorari Before Judgment"),
             ("Mot. for Class Cert.", "Motion for Class Certiorari"), ("Mot. for Class Cert.", "Motion for Class Certification"), ("Cert. of Serv.", "Certificate of Service"),
             ("Am. Br.", "Amended Brief"), ("Am. Pet.", "Amended Petition"), ("Br. of Am. Ass'n", "Brief of Amended Ass'n"), ("Br. of Am. Ass'n", "Brief of Amicus Ass'n"),
             ("Petition for a Writ", "Petition for Writ"), ("Br. for Petitioner", "Br. for Petitioners"),
             # "for Pet." and "for Resp." after a word other than a brief's may be the paper, not the party
             ("Mot. for Extension of Time for Resp.", "Motion for Extension of Time for Respondent"),
             ("Mot. for Extension of Time for Pet.", "Motion for Extension of Time for Petitioner")):
    check(FT(a)[0] != FT(b)[0], "different papers: '%s' and '%s' (%s / %s)" % (a, b, FT(a)[0], FT(b)[0]))
# a pattern reads a whole abbreviation, never one inside a longer word
check(cmq._filed_title("Decl. of Debr. Camot. Str. Hopp. Dept. Kopet. Reamot. Plt.") == "declaration of debr camot str hopp dept kopet reamot plt",
      "no abbreviation is read inside a longer word (%s)" % cmq._filed_title("Decl. of Debr. Camot. Str. Hopp. Dept. Kopet. Reamot. Plt."))
check(cmq._filed_title("Plaintiff's Motion to Compel Discovery") == "plaintiff s motion to compel discovery" and cmq._filed_title("Amended Complaint") == "amended complaint",
      "a word already spelled out is as written")
# (sixth review) an exhibit stated in the title is read as the exhibit, not as the title's words
check(cmq._filed_title("Exhibit 5 to Plaintiff's Motion") == "plaintiff s motion" and cmq.filed_exhibits("Exhibit 5 to Plaintiff's Motion") == frozenset({"5"}),
      "an exhibit in the title is the paper's exhibit (%s)" % cmq._filed_title("Exhibit 5 to Plaintiff's Motion"))
# the a8d1b2a rules hold with abbreviations: a title naming its case after "in", a written date, docket numbers
check(FT("Br. of Aplee. in Fern v. Pines", ", 411 F.3d 40 (2005)")[0] == "brief of appellee" and FT("Br. of Aplee. in Fern v. Pines", ", 411 F.3d 40 (2005)")[3] == "fern v pines"
      and cmq.is_filed("Br. of Aplee. in Fern v. Pines, 411 F.3d 40 (2005)"), "'Br. of Aplee. in Fern v. Pines': title before 'in', caption after")
check(cmq.filed_ident("Letter dated May 19, 2023, Fern v. Pines, No. 22-8 (D. Me. 2023)")[0] != cmq.filed_ident("Letter dated May 3, 2023, Fern v. Pines, No. 22-8 (D. Me. 2023)")[0],
      "two letters on different written dates stay different")
check(cmq.filed_ident("Pet. for Cert., Fern v. Pines, No. 23-9")[4] != cmq.filed_ident("Petition for a Writ of Certiorari, Fern v. Pines, No. 22-1")[4],
      "a certiorari petition's docket number is still read")
CP = [{"citation": "Petition for a Writ of Certiorari, Fern v. Pines, No. 22-1 (U.S. filed Jan. 3, 2023)", "file": "cp.txt"}]
out, rows = run_manifest(HQ1 + "[^1]: Pet. for Cert. at 4, *Fern v. Pines*, No. 22-1 (U.S. filed Jan. 3, 2023).\n", CP, {"cp.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "'Pet. for Cert.' takes the run's 'Petition for a Writ of Certiorari' (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Pet. for Cert. at 4, *Fern v. Pines*, No. 23-9 (U.S. filed Jan. 3, 2023).\n", CP, {"cp.txt": HOLDS})
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "but not the petition in another docket (%s)" % (st(rows),))
AC = [{"citation": "Amended Complaint, Fern v. Pines, No. 1:22-cv-8 (D. Me. 2022)", "file": "ac.txt"}]
out, rows = run_manifest(HQ1 + "[^1]: Am. Compl. ¶ 12, *Fern v. Pines*, No. 1:22-cv-8 (D. Me. 2022).\n", AC, {"ac.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "'Am. Compl.' takes the run's 'Amended Complaint' (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Compl. ¶ 12, *Fern v. Pines*, No. 1:22-cv-8 (D. Me. 2022).\n", AC, {"ac.txt": HOLDS})
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "'Compl.' does not take the amended complaint (%s)" % (st(rows),))
# a signal before a filed paper's title, italic or not, with its comma, is not part of the title
for lead in ("*See* Br. for Resp't", "*See, e.g.*, Br. for Resp't", "*See generally* Br. for Resp't", "*See also* Brief for the Respondent",
             "*But see* Br. for Resp.", "*Cf.* Br. for Resp't", "*E.g.*, Brief for Respondent", "See, e.g., Brief for Respondent", "*But see, e.g.*, Br. for Resp't"):
    out, rows = run_manifest('A "reaches every federal officer without exception"[^1]\n\n[^1]: %s at 14, *Gamma v. Delta*, 603 U.S. 593 (2024) (No. 23-939).\n' % lead,
                             BRIEF_ENT, {"brief.txt": BRIEF_TEXT})
    check(ok7(rows.get("n.1", {})) and "Brief for Respondent" in (rows["n.1"].get("checkedAgainst") or ""), "'%s ...' takes the run's brief (%s)" % (lead, st(rows)))
# and with only the case's opinion kept, the brief cited after a signal is never checked against it
for lead in ("*See, e.g.*, Br. for Resp't", "*See generally* Brief for Respondent"):
    out, rows = run_manifest('A "reaches every federal officer without exception"[^1]\n\n[^1]: %s at 14, *Gamma v. Delta*, 603 U.S. 593 (2024) (No. 23-939).\n' % lead,
                             [{"citation": "Gamma v. Delta, 603 U.S. 593 (2024)", "file": "case.txt"}], {"case.txt": BRIEF_TEXT})
    check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "'%s ...' with only the opinion kept: no source (%s)" % (lead, st(rows)))
# a title whose first word merely looks like a signal keeps it: "Generally Applicable Order" is not "Applicable Order"
out, rows = run_manifest(HQ1 + "[^1]: Generally Applicable Order at 3, *Fern v. Pines*, No. 22-1 (D. Me. 2023).\n",
                         [{"citation": "Applicable Order, Fern v. Pines, No. 22-1 (D. Me. 2023)", "file": "ao.txt"}], {"ao.txt": HOLDS})
check(not ok7(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "a title's own first word 'Generally' is kept: no source (%s)" % (st(rows),))

print("Codex fourth review (45d81fb): whole titles, filed papers, dates and dockets, history, shared addresses, duplicate notes")
# 2026-12-12. Every name and text is invented. HW's words are only in the file the probe says should not be used.
nok = lambda r: not ok7(r)
# R1. A plain-text title conflict is a conflict: the correction is not the notice, in roman type as in italics
TN = [{"citation": "Harbor Tidal Notice, 88 Fed. Reg. 7711 (Jan. 3, 2023)", "file": "n1.txt"}]
TC = [{"citation": "Correction to Harbor Tidal Notice, 88 Fed. Reg. 7711 (Feb. 9, 2023)", "file": "n2.txt"}]
out, rows = run_manifest(HQ1 + "[^1]: Correction to Harbor Tidal Notice, 88 Fed. Reg. 7711, 7712 (Feb. 9, 2023).\n", TN, {"n1.txt": HOLDS})
check(nok(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "R1: the plain correction title does not take the notice kept alone at its page (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Harbor Tidal Notice, 88 Fed. Reg. 7711, 7712 (Jan. 3, 2023).\n", TC, {"n2.txt": HOLDS})
check(nok(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "R1: the plain notice title does not take the correction kept alone (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Harbor Tidal Notice, 88 Fed. Reg. 7711, 7712 (Jan. 3, 2023).\n", TN, {"n1.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "R1: the plain notice title takes the notice (%s)" % (st(rows),))
# W1. A sub-run of a title is not the title
BL = [{"citation": "Avery Cole, Harbors, Bells, and Tides, 12 Harbor L. Rev. 100 (2001)", "file": "a.txt"}]
for label, note in (("italic", "Avery Cole, *Bells*, 12 Harbor L. Rev. 100, 105 (2001)."), ("roman", "Avery Cole, Bells, 12 Harbor L. Rev. 100, 105 (2001)."),
                    ("italic, last part", "Avery Cole, *Tides*, 12 Harbor L. Rev. 100, 105 (2001)."), ("roman, last two parts", "Avery Cole, Bells, and Tides, 12 Harbor L. Rev. 100, 105 (2001).")):
    out, rows = run_manifest(HQ1 + "[^1]: %s\n" % note, BL, {"a.txt": HOLDS})
    check(nok(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "W1: '%s' (%s) is not 'Harbors, Bells, and Tides' (%s)" % (note[:40], label, st(rows)))
for note in ("Avery Cole, *Harbors, Bells, and Tides*, 12 Harbor L. Rev. 100, 105 (2001).", "Avery Cole, Harbors, Bells, and Tides, 12 Harbor L. Rev. 100, 105 (2001).",
             "*Harbors, Bells, and Tides*, 12 Harbor L. Rev. 100, 105 (2001).", "Cole, 12 Harbor L. Rev. 100, at 105."):
    out, rows = run_manifest(HQ1 + "[^1]: %s\n" % note, BL, {"a.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "W1: '%s' takes the article (%s)" % (note[:50], st(rows)))
# a journal cite no copy gives, with the address of a copy kept by title: the part must name that whole title
NT = [{"citation": "Harbor Tidal Notice", "url": "https://harbor.example/notice", "file": "n1.txt"}]
out, rows = run_linked(HQ1 + "[^1]: Correction to Harbor Tidal Notice, 88 Fed. Reg. 7711, 7712 (2023), https://harbor.example/notice.\n", NT, {"n1.txt": HOLDS})
check(nok(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "W1: the correction's words with the notice's address do not take the notice (%s)" % (st(rows),))
out, rows = run_linked(HQ1 + "[^1]: Harbor Tidal Notice, 88 Fed. Reg. 7711, 7712 (2023), https://harbor.example/notice.\n", NT, {"n1.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "W1: the notice's own title with its address takes it (%s)" % (st(rows),))
# an italic run is a title: the author's name in italics is not read as the author
out, rows = run_linked(HQ1 + "[^1]: *Cole*, 12 Harbor L. Rev. 100, at 105.\n", BL, {"a.txt": HOLDS})
check(nok(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "W1: '*Cole*' in italics names a title, not the author (%s)" % (st(rows),))
check(cmq.title_reading("Avery Cole, *Bells*, ")[0] == {("bells",)} and cmq.title_reading("Avery Cole, Harbors, Bells, and Tides, ")[0]
      == {("avery", "cole", "harbors", "bells", "and", "tides"), ("harbors", "bells", "and", "tides")}
      and cmq.title_reading("Lena Arbor, *Fern v. Pines* Revisited, ")[0] == {("lena", "arbor", "fern", "v", "pines", "revisited"), ("fern", "v", "pines", "revisited")},
      "W1: title_reading: an italic run that ends the words is the title; one inside the title is not")
# the title index holds the readings of where the title is, not every run of comma parts (quadratic before)
cmq.load_run_sources([])
with tempfile.TemporaryDirectory() as td:
    f = Path(td) / "a.txt"
    f.write_text(HOLDS, encoding="utf-8")
    long_cite = "Avery Cole, " + ", ".join("Part%d" % i for i in range(120)) + ", 12 Harbor L. Rev. 100 (2001)"
    files, _ = cmq.load_run_sources([{"citation": long_cite, "file": str(f)}])
    segs = cmq.DOC_SEGS.get(next(iter(files)))
    n_read = len(segs[0]) if isinstance(segs, tuple) else len(segs or ())
check(segs is not None and n_read <= 3, "W1: a 121-part title is indexed by at most 3 readings (%s)" % n_read)
# W2. Ordinary brief captions are filed papers: with only the opinion kept, no source
for t in ("Appellee's Brief in Fern v. Pines, 411 F.3d 40 (2005)", "Appellee’s Brief in Fern v. Pines, 411 F.3d 40 (2005)",
          "Opening Brief of Appellant in Fern v. Pines, 411 F.3d 40 (2005)", "Brief of Appellee in Fern, Inc. v. Pines, 411 F.3d 40 (2005)",
          "Reply Brief for Appellant in Fern v. Pines, 411 F.3d 40 (2005)", "Appellant's Opening Brief in Fern v. Pines, 411 F.3d 40 (2005)",
          "Brief for Appellee, Fern, Inc. v. Pines, 411 F.3d 40 (2005)", "Petitioner's Reply Brief in In re Lark, 411 F.3d 40 (2005)"):
    check(cmq.is_filed(t), "W2: a filed paper: %s" % t)
    out, rows = run_linked(HQ1 + "[^1]: %s.\n" % t, OPN, {"op.txt": HOLDS})
    check(nok(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "W2: '%s' with only the opinion kept: no source (%s)" % (t[:45], st(rows)))
check(cmq.is_filed("*See* Appellee's Brief in Fern v. Pines, 411 F.3d 40") and cmq.is_filed("See, e.g., Opening Brief of Appellant in Fern v. Pines, 411 F.3d 40"),
      "W2: and after a signal")
check(not cmq.is_filed("Fern, Inc. v. Pines, 411 F.3d 40 (2005)") and not cmq.is_filed("Opening Statement Co. v. Pines, 411 F.3d 40 (2005)"),
      "W2: a caption with a corporate suffix, or a party named with a paper's word, is still the case")
out, rows = run_manifest(HQ1 + "[^1]: Appellee's Brief in Fern v. Pines, 411 F.3d 40 (2005).\n",
                         [{"citation": "Appellee's Brief, Fern v. Pines, 411 F.3d 40 (2005)", "file": "br.txt"}], {"br.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "W2: 'Appellee's Brief in Fern v. Pines' takes the brief kept as 'Appellee's Brief, Fern v. Pines' (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Brief of Appellee in Fern, Inc. v. Pines, 411 F.3d 40 (2005).\n",
                         [{"citation": "Brief of Appellee, Fern, Inc. v. Pines, 411 F.3d 40 (2005)", "file": "br.txt"}], {"br.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "W2: 'Brief of Appellee in Fern, Inc. v. Pines' takes the brief kept for that caption (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Fern, Inc. v. Pines, 411 F.3d 40, 42 (2005).\n", [{"citation": "Fern, Inc. v. Pines, 411 F.3d 40 (1st Cir. 2005)", "file": "op.txt"}], {"op.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "W2: the case with a corporate suffix still takes its opinion (%s)" % (st(rows),))
# Coordinator's case: a signal before an abbreviated title is not part of the paper's identity, in filed_ident itself
for sig in ("*See* ", "See ", "*See, e.g.*, ", "*Cf.* ", "*See generally* "):
    check(cmq.filed_ident(sig + "Br. for Resp't at 12, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)")
          == cmq.filed_ident("Brief for Respondent at 12, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)"),
          "C1: '%sBr. for Resp't' is the same paper as 'Brief for Respondent'" % sig)
check(cmq.filed_ident("Pet'r's Br. at 12, Gamma v. Delta, 603 U.S. 593 (2024)") != cmq.filed_ident("Brief for Petitioner at 12, Gamma v. Delta, 603 U.S. 593 (2024)"),
      "C1: the possessive reordering 'Pet'r's Br.' stays a different title")
# W3. The paper's own date against the paper's own date, the court's against the court's; dockets keep their structure
out, rows = run_manifest(HQ1 + "[^1]: Letter (Jan. 4, 2023), Fern v. Pines, No. 22-8 (D. Me. Mar. 5, 2023).\n",
                         [{"citation": "Letter (Mar. 5, 2023), Fern v. Pines, No. 22-8 (D. Me. Jan. 4, 2023)", "file": "l.txt"}], {"l.txt": HOLDS})
check(nok(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "W3: a January 4 letter with a March 5 court date is not the March 5 letter with a January 4 court date (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Letter (Mar. 5, 2023), Fern v. Pines, No. 22-8 (D. Me. Jan. 4, 2023).\n",
                         [{"citation": "Letter (Mar. 5, 2023), Fern v. Pines, No. 22-8 (D. Me. Jan. 4, 2023)", "file": "l.txt"}], {"l.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "W3: the same letter with the same dates matches (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Order, Fern v. Pines, No. 22-345, 411 F.3d 40 (2005).\n",
                         [{"citation": "Order, Fern v. Pines, No. 2:23-45, 411 F.3d 40 (2005)", "file": "o.txt"}], {"o.txt": HOLDS})
check(nok(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "W3: an order in No. 22-345 is not the order in No. 2:23-45 (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Order at 2, Fern v. Pines, No. 1:22-CV-8 (D. Me. 2023).\n",
                         [{"citation": "Order, Fern v. Pines, No. 1:22-cv-00008 (D. Me. 2023)", "file": "o.txt"}], {"o.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "W3: '1:22-CV-8' and '1:22-cv-00008' are one docket (%s)" % (st(rows),))
check(cmq.filed_ident("Order, Fern v. Pines, No. 22-345")[4] != cmq.filed_ident("Order, Fern v. Pines, No. 2:23-45")[4]
      and cmq.filed_ident("Order, Fern v. Pines, No. 22–8")[4] == cmq.filed_ident("Order, Fern v. Pines, No. 22-8")[4]
      and cmq.filed_ident("Order, Fern v. Pines, No. 23 Civ. 1234")[4] == cmq.filed_ident("Order, Fern v. Pines, No. 23 Civ 1234")[4],
      "W3: dockets compare with their structure; an en dash is a hyphen, a period is not identity")
check(cmq.page_ranges("347 U.S. 483, 74 S. Ct. 686, 98 L. Ed. 873") == [],
      "Parallel reporter volumes alone supply no memo pins")
check(cmq.page_ranges("601 U.S. 5, 144 S. Ct. ___, 2024 WL 1234567") == [],
      "Blank reporter pages and Westlaw years supply no memo pins")
check(cmq.page_ranges("347 U.S. 483, 490–91, 495, 74 S. Ct. 686, 692") == [(490, 491), (495, 495), (692, 692)],
      "Memo pins retain page lists from both reporters and exclude the intervening volume")
check(cmq.page_ranges("347 U.S. 483, 74 S. Ct. at 692") == [(692, 692)],
      "A short parallel supplies only its stated page")
# W4. Every history phrase begins a later decision; two cites joined by an unknown phrase are not parallel
for ph in ("on reconsideration", "on reh'g", "on rehearing", "on remand", "modified", "vacated", "rev'd", "aff'd", "affirmed", "reversed",
           "vacated and remanded", "reconsideration denied", "on appeal", "and", "see also"):
    for form in ("Pine v. Oak, 300 F. Supp. 3d 10, %s, 920 F.3d 5 (1st Cir. 2019)", "Pine v. Oak, 300 F. Supp. 3d 10 (D. Me. 2018), %s, 920 F.3d 5 (1st Cir. 2019)"):
        k = keys_of([form % ph])
        check(k.get(0) == ["300 fsupp3d 10"], "W4: '%s' — only the first decision keys the file (%s)" % ((form % ph)[:70], k.get(0)))
k, k1 = keys_of(["Eta v. Theta, 502 U.S. 12, 15, 112 S. Ct. 300, 302 (1992)"]), keys_of(["Eta v. Theta, 502 U.S. 12, 112 S. Ct. 300, 116 L. Ed. 2d 1 (1992)"])
check(k.get(0) == ["502 us 12", "112 sct 300"] and k1.get(0) == ["502 us 12", "112 sct 300", "116 led2d 1"], "W4: parallel cites (with pins between them) still all key the file (%s, %s)" % (k, k1))
for ph in ("on reconsideration", "on reh'g"):
    out, rows = run_manifest(HQ1 + "[^1]: Pine v. Oak, 920 F.3d 5, 7 (1st Cir. 2019).\n",
                             [{"citation": "Pine v. Oak, 300 F. Supp. 3d 10, %s, 920 F.3d 5" % ph, "file": "po.txt"}], {"po.txt": HOLDS})
    check(nok(rows.get("n.1", {})) and rows["n.1"].get("status") == "no_source", "W4: a note citing only the decision '%s' does not get the earlier file (%s)" % (ph, st(rows)))
for ph in ("on reconsideration", "on reh'g", "on rehearing", "on rehearing en banc", "on remand", "reconsideration denied", "recons. denied", "on recons.",
           "modified", "vacated", "rev'd", "aff'd", "affirmed", "vacating", "reversing", "cert. denied"):
    check(cmq.HISTORY.split("Pine v. Oak, 300 F. Supp. 3d 10, %s, 920 F.3d 5" % ph, maxsplit=1)[0] == "Pine v. Oak, 300 F. Supp. 3d 10", "W4: ', %s,' is in the history table" % ph)
check(cmq.HISTORY.split("Justice on Remand, 12 Example L. Rev. 100", maxsplit=1)[0] == "Justice on Remand, 12 Example L. Rev. 100", "W4: 'on Remand' in a title with no comma before it is not history")
check(bool(getattr(cmq, "HISTORY_PHRASES", None)) and all(isinstance(p, tuple) and len(p) == 2 for p in cmq.HISTORY_PHRASES), "W4: the history phrases are one table")
# W5. A shared address identifies neither copy; the title must agree. A query keeps its slash.
SH = [{"citation": "North Harbor Survey, https://harbor.example/records", "url": "https://harbor.example/records", "file": "north.txt"},
      {"citation": "South Harbor Survey, https://harbor.example/records", "url": "https://harbor.example/records", "file": "south.txt"}]
SH_TX = {"north.txt": HOLDS, "south.txt": HOLDS_NOT}
for note in ("South Harbor Survey, https://harbor.example/records.", "[South Harbor Survey](https://harbor.example/records)."):
    out, rows = run_linked(HQ1 + "[^1]: %s\n" % note, SH, SH_TX)
    check(nok(rows.get("n.1", {})) and "north" not in str(rows["n.1"].get("checkedAgainst") or "").lower()[:40],
          "W5: '%s' at the address North shares is not checked against North (%s)" % (note[:30], st(rows)))
out, rows = run_linked(HQ1 + "[^1]: North Harbor Survey, https://harbor.example/records.\n", SH, SH_TX)
check(ok7(rows.get("n.1", {})), "W5: North's own title at the shared address takes North (%s)" % (st(rows),))
out, rows = run_linked(HQ1 + "[^1]: Harbor records, https://harbor.example/records.\n", SH, SH_TX)
check(nok(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "W5: a title neither copy has, at the shared address: no source (%s)" % (st(rows),))
out, rows = run_linked(HQ1 + "[^1]: https://harbor.example/records.\n", SH, SH_TX)
check(nok(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "W5: the shared address alone, with no title: no source (%s)" % (st(rows),))
out, rows = run_linked(HQ1 + "[^1]: North Harbor Survey, https://harbor.example/records.\n", SH + [dict(SH[0], file="north2.txt")], dict(SH_TX, **{"north2.txt": HOLDS}))
check(ok7(rows.get("n.1", {})), "W5: one source listed twice under its address is still one source (%s)" % (st(rows),))
out, rows = run_linked(HQ1 + "[^1]: North Harbor Survey, https://harbor.example/r?key=A.\n",
                       [{"citation": "North Harbor Survey", "url": "https://harbor.example/r?key=A/", "file": "north.txt"}], {"north.txt": HOLDS})
check(nok(rows.get("n.1", {})) and not rows["n.1"].get("sources"), "W5: '?key=A' does not reach the copy kept from '?key=A/' (%s)" % (st(rows),))
check(cmq.norm_url("https://h.example/r?key=A/") != cmq.norm_url("https://h.example/r?key=A") and cmq.norm_url("https://h.example/r/") == "https://h.example/r"
      and cmq.norm_url("https://h.example/a/b/?q=1") == "https://h.example/a/b?q=1" and cmq.norm_url("https://h.example/r/#top") == "https://h.example/r#top",
      "W5: norm_url drops only the path's trailing slash")
# W6. An address in quoted words, or in a 'quoting'/'citing' parenthetical, is not the note's own source
NS = [{"citation": "North Harbor Survey", "url": "https://harbor.example/n", "file": "north.txt"}]
by_open = lambda out, words: next((r for r in out.get("rows", []) if r.get("opening", "").startswith(words)), {})
for note in ("South Harbor Survey (quoting “visit https://harbor.example/n for news”).", 'South Harbor Survey (stating "visit https://harbor.example/n for news").',
             "South Harbor Survey (quoting “visit [here](https://harbor.example/n) for news”)."):
    out, rows = run_linked(HQ1 + "[^1]: %s\n" % note, NS, {"north.txt": HOLDS})
    r = by_open(out, "the harbor closes")
    check(nok(r) and not r.get("sources"), "W6: '%s' — the address in quoted words names no source (%s, %s)" % (note[:50], r.get("status"), r.get("sources")))
for note in ("South Harbor Survey (quoting North Harbor Survey, https://harbor.example/n).", "South Harbor Survey (citing [North Harbor Survey](https://harbor.example/n))."):
    out, rows = run_linked('A "first words here."[^1] B "%s."[^2]\n\n[^1]: %s\n[^2]: *Id.*\n' % (HW, note), NS, {"north.txt": HOLDS})
    r = rows.get("n.2", {})
    check(nok(r) and not r.get("sources"), "W6: the Id. after '%s' does not inherit the parenthetical's address (%s)" % (note[:45], st(rows, "n.2")))
    check(rows.get("n.1", {}).get("sources") == ["North Harbor Survey"], "W6: the parenthetical's address is a second place to look, as its cite would be (%s)" % (st(rows),))
# W7. Duplicate footnote labels: the first definition is the one a reader sees; the duplicate is flagged
FR2 = [{"citation": "Fern v. Pines, 411 F.3d 40 (2005)", "file": "fern.txt"}, {"citation": "Rill v. Vane, 500 U.S. 80 (2007)", "file": "rill.txt"}]
out, rows = run_linked(HQ1 + "[^1]: Fern v. Pines, 411 F.3d 40, 42 (2005).\n[^1]: Rill v. Vane, 500 U.S. 80, 82 (2007).\n", FR2, {"fern.txt": HOLDS_NOT, "rill.txt": HOLDS})
r = rows.get("n.1", {})
check(r.get("sources") == ["411 F.3d 40"] and r.get("status") == "not_found", "W7: the first definition (Fern) is used, as Pandoc shows it (%s)" % (st(rows),))
check(out.get("duplicateFootnotes") == ["1"] and "defined more than once" in str(r.get("footnoteWarning") or ""), "W7: the duplicate is flagged (%s, %s)" % (out.get("duplicateFootnotes"), r.get("footnoteWarning")))
out, rows = run_linked(HQ1 + "[^1]: Fern v. Pines, 411 F.3d 40, 42 (2005).\n\n[^1]: Rill v. Vane, 500 U.S. 80, 82 (2007).\n    More of the second.\n", FR2, {"fern.txt": HOLDS_NOT, "rill.txt": HOLDS})
check(rows.get("n.1", {}).get("sources") == ["411 F.3d 40"], "W7: also with a blank line and a continuation under the second (%s)" % (st(rows),))
_, qs = cmq.parse_memo('x "%s."[^1]\n\n[^1]: Fern v. Pines, 411 F.3d 40 (2005).\n[^1]: Rill v. Vane, 500 U.S. 80 (2007).\n    "words of the dropped note" here\n' % HW, {})
check([q["quote"] for q in qs] == [HW + "."], "W7: the dropped definition's continuation is dropped with it, not read as body text (%s)" % [q["quote"] for q in qs])
out, rows = run_linked('A "%s."[^A]\n\n[^a]: Rill v. Vane, 500 U.S. 80, 82 (2007).\n' % HW, FR2, {"fern.txt": HOLDS_NOT, "rill.txt": HOLDS})
check(ok7(rows.get("n.a", {})), "W7: a footnote label matches in any case, as Pandoc reads it (%s)" % (sorted(rows),))
# B1. The abbreviated brief form (fixed by 7f73e4a; kept here)
out, rows = run_manifest(HQ1 + "[^1]: Br. for Resp't at 12, Fern v. Pines, No. 04-1234 (1st Cir. 2004).\n",
                         [{"citation": "Brief for the Respondent, Fern v. Pines, No. 04-1234 (1st Cir. 2004)", "file": "b.txt"}], {"b.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "B1: 'Br. for Resp't' takes the copy kept as 'Brief for the Respondent' (%s)" % (st(rows),))
# B2. A reference definition where Pandoc (GFM) reads one, checked with pandoc -f gfm 3.14
DEF = "[a]: https://x.example/a\n"
for label, before, want in (("after a thematic break", "para\n\n---\n", True), ("after *** right under a paragraph", "para\n***\n", True),
                            ("after a setext heading (===)", "Title\n=====\n", True), ("after a setext heading (---)", "Title\n-----\n", True),
                            ("after a closing code fence", "```\ncode\n```\n", True), ("after a table", "| h |\n|---|\n| b |\n", True),
                            ("after a list item's line (its continuation)", "- item\n", False), ("after a block quote's line (its continuation)", "> quote\n", False),
                            ("after a footnote's line (its continuation)", "[^1]: note\n", False), ("after a paragraph's line", "Some words.\n", False),
                            ("after a list and a blank line", "- item\n\n", True), ("after a code span alone on a line", "`code`\n", False),
                            ("after '===' that follows a blank line (a paragraph)", "para\n\n===\n", False), ("after a pipe line that is not a table", "| not a table\n", False)):
    _, ds = cmq.delink(before + DEF + "\n[a]\n")
    check((ds[:1] == ["https://x.example/a"]) == want, "B2: a definition %s %s (%s)" % (label, "is one" if want else "is not", ds))
NS2 = [{"citation": "North Harbor Survey", "url": "https://harbor.example/n", "file": "north.txt"}]
out, rows = run_linked(HQ1 + "[^1]: [North].\n\n---\n[North]: https://harbor.example/n\n", NS2, {"north.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "B2: a definition right after a thematic break gives the note its source (%s)" % (st(rows),))

print("Codex fifth review (682f1d1): docket entries, abbreviated possessive briefs, Id. in reading order, partial titles, tables, scale")
# 2026-12-12. Every name and text is invented. HW's words are only in the file the probe says should not be used.
# R5-1. A docket entry the note states is part of the paper: a different entry is a different paper,
# in any spelling, before or after the court's parenthetical; an attachment is not its entry
MD = "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-00008 (D. Me. 2023), ECF No. 21"
for note in ("Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-00008 (D. Me. 2023), ECF No. 45",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), Dkt. 45",
             "Mot. to Dismiss at 7, *Alder v. Vale*, No. 1:22-cv-8, Docket No. 45 (D. Me. 2023)",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023) (ECF No. 45)",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), Doc. 21-2",
             "Mot. to Dismiss, ECF No. 45, at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023)"):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, [{"citation": MD, "file": "m.txt"}], {"m.txt": HOLDS})
    check(nok(rows.get("n.1", {})) and rows["n.1"].get("status") == "no_source", "R5-1: '...%s' is not the motion kept as ECF No. 21 (%s)" % (note[-40:], st(rows)))
for note in ("Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-00008 (D. Me. 2023), ECF No. 21",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), Dkt. 21",
             "Mot. to Dismiss at 7, *Alder v. Vale*, No. 1:22-cv-8, D.E. 21 (D. Me. 2023)",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023) (Doc. No. 021)",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023)"):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, [{"citation": MD, "file": "m.txt"}], {"m.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "R5-1: '...%s' takes the motion kept as ECF No. 21 (%s)" % (note[-40:], st(rows)))
# the one-sided choice: a note that states an entry the copy does not state takes no copy
out, rows = run_manifest(HQ1 + "[^1]: Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21.\n",
                         [{"citation": "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023)", "file": "m.txt"}], {"m.txt": HOLDS})
check(rows.get("n.1", {}).get("status") == "no_source", "R5-1: a note's ECF No. 21 against a copy that states no entry: no source (%s)" % (st(rows),))
check(cmq.docket_entries("Order, Alder v. Vale, No. 22-1 (D. Me. 2023) (quoting Mot. to Dismiss, ECF No. 45), ECF No. 30") == frozenset({"30"})
      and cmq.docket_entries("ECF No. 0045-02, Alder v. Vale") == frozenset({"45-2"}) and cmq.docket_entries("Order, Alder v. Vale, No. 22-1") == frozenset(),
      "R5-1: docket_entries: an entry in a quoting parenthetical is another paper's; zeros do not count; an attachment is kept")
check(cmq.filed_ident("Mot. at 7, Alder v. Vale, No. 22-1 (ECF No. 45) (D. Me. 2023)")[2] == cmq.filed_ident("Motion, Alder v. Vale, No. 22-1 (D. Me. 2023)")[2],
      "R5-1: an entry's parenthetical is not the court's date")
# docket numbers of any length are read, never refused (int() raised past 4,300 digits on Python 3.11+)
_lim = getattr(sys, "set_int_max_str_digits", None)
if _lim:
    _lim(640)
try:
    _ok = cmq.docket_norm("22-" + "0" * 3 + "7" * 4400).startswith("22-777") and cmq.docket_norm("1:22-CV-00008") == "1:22-cv-8"
    cmq.parse_memo('A "x y z."[^1]\n\n[^1]: Order, Vale v. Alder, No. 22-' + "7" * 4400 + ".\n")
    cmq.parse_memo('A "x y z."[^1]\n\n[^1]: Order, Vale v. Alder, ECF No. ' + "7" * 4400 + ".\n")
except ValueError as e:
    _ok = "ValueError: %s" % str(e)[:40]
finally:
    if _lim:
        _lim(4300)
check(_ok is True, "R5-1: a docket number of 4,400 digits is read, not refused (%s)" % (_ok,))
# R5-2. An abbreviated possessive is a party: the brief is a filed paper, never the opinion
for t in ("Pet’r’s Br. in Alder v. Vale, 411 F.3d 40 (2005)", "Pet'r's Br. in Alder v. Vale, 411 F.3d 40 (2005)", "Resp’t’s Br. in Alder v. Vale, 411 F.3d 40 (2005)",
          "Def.'s Br. in Alder v. Vale, 411 F.3d 40 (2005)", "Pl.'s Mot. in Alder v. Vale, 411 F.3d 40 (2005)", "Defs.' Reply Br. in Alder v. Vale, 411 F.3d 40 (2005)",
          "Gov't's Br. in Alder v. Vale, 411 F.3d 40 (2005)", "Pet'rs' Br. in Alder, Inc. v. Vale, 411 F.3d 40 (2005)", "Aplt. Br. in Alder v. Vale, 411 F.3d 40 (2005)",
          "*See* Pet'r's Br. in Alder v. Vale, 411 F.3d 40 (2005)", "Pet'r's Br. in U.S. v. Vale, 411 F.3d 40 (2005)"):
    check(cmq.is_filed(t), "R5-2: a filed paper: %s" % t)
    out, rows = run_linked(HQ1 + "[^1]: %s.\n" % t, [{"citation": "Alder v. Vale, 411 F.3d 40 (9th Cir. 2005)", "file": "op.txt"}], {"op.txt": HOLDS})
    check(rows.get("n.1", {}).get("status") == "no_source", "R5-2: '%s' with only the opinion kept: no source (%s)" % (t[:30], st(rows)))
check(not cmq.is_filed("Alder v. Vale, 411 F.3d 40 (2005)") and not cmq.is_filed("Def. Distributed v. Vale, 411 F.3d 40 (2005)"), "R5-2: a case is still a case")
for note, held in (("Pet'r's Br. in *Alder v. Vale*, 411 F.3d 40 (2005)", "Petitioner's Brief, Alder v. Vale, 411 F.3d 40 (2005)"),
                   ("Def.'s Br. in Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023)", "Defendant's Brief, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023)"),
                   ("Pl.'s Mot. for Summ. J. in Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023)", "Plaintiff's Motion for Summary Judgment, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023)")):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, [{"citation": held, "file": "b.txt"}], {"b.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "R5-2: '%s' takes the copy kept as '%s' (%s)" % (note[:30], held[:30], st(rows)))
# of several "in"s the last that leaves a caption names the case; the title keeps its own "in"
check(cmq.in_caption("Brief in Opposition in Alder v. Vale") == ("Brief in Opposition", "Alder v. Vale")
      and cmq.in_caption("Memorandum in Support in In re Lark") == ("Memorandum in Support", "In re Lark")
      and cmq.in_caption("Pl.'s Mot. in Supp. of Summ. J. in Alder, Inc. v. Vale")[1] == "Alder, Inc. v. Vale"
      and cmq.in_caption("Def.'s Br. in Alder v. Vale") == ("Defendant's Brief", "Alder v. Vale")
      and cmq.in_caption("Alder v. Vale") is None and cmq.in_caption("Notes in Alder v. Vale") is None,
      "R5-2: in_caption splits at the last 'in' that leaves a caption, reading the title's abbreviations")
for note, held in (("Brief in Opposition in *Alder v. Vale*, No. 22-45 (2024)", "Brief in Opposition, Alder v. Vale, No. 22-45 (2024)"),
                   ("Pl.'s Mot. in Supp. of Summ. J. in Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023)", "Plaintiff's Motion in Support of Summary Judgment, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023)")):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, [{"citation": held, "file": "b.txt"}], {"b.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "R5-2: '%s' takes the copy kept as '%s' (%s)" % (note[:34], held[:30], st(rows)))
out, rows = run_manifest(HQ1 + "[^1]: Brief in Opposition in Alder v. Vale, No. 22-45 (2024).\n", [{"citation": "Brief, Alder v. Vale, No. 22-45 (2024)", "file": "b.txt"}], {"b.txt": HOLDS})
check(rows.get("n.1", {}).get("status") == "no_source", "R5-2: the brief in opposition is not a brief kept as 'Brief' (%s)" % (st(rows),))
out, rows = run_manifest(HQ1 + "[^1]: Pet'r's Br. in Alder v. Vale, 411 F.3d 40 (2005).\n", [{"citation": "Brief for Petitioner, Alder v. Vale, 411 F.3d 40 (2005)", "file": "b.txt"}], {"b.txt": HOLDS})
check(rows.get("n.1", {}).get("status") == "no_source", "R5-2: 'Pet'r's Br.' and 'Brief for Petitioner' stay different titles (owner's decision) (%s)" % (st(rows),))
# R5-3. Id. follows the note a reader sees before it (first reference in the body), not definition order
VM = [{"citation": "Vale v. Alder, 411 F.3d 40 (2005)", "file": "v.txt"}, {"citation": "Moss v. Reed, 420 F.3d 11 (2005)", "file": "m.txt"}]
VM_TX = {"v.txt": HOLDS_NOT, "m.txt": HOLDS}
VALE, MOSS = "Vale v. Alder, 411 F.3d 40, 42 (2005).", "Moss v. Reed, 420 F.3d 11, 12 (2005)."
for label, memo in (("an unused definition between", 'A "first words here."[^1] B "%s."[^2]\n\n[^1]: %s\n[^unused]: %s\n[^2]: Id. at 44.\n' % (HW, VALE, MOSS)),
                    ("note 3, referenced later, defined between", 'A "first words here."[^1] B "%s."[^2] C "more words here."[^3]\n\n[^1]: %s\n[^3]: %s\n[^2]: Id. at 44.\n' % (HW, VALE, MOSS)),
                    ("the Id. defined first", 'A "first words here."[^v] B "%s."[^i]\n\n[^i]: Id. at 44.\n[^m]: %s\n[^v]: %s\n' % (HW, MOSS, VALE)),
                    ("a reference in code is none", 'A "first words here."[^v] code `[^m]` B "%s."[^i]\n\n[^v]: %s\n[^m]: %s\n[^i]: Id. at 44.\n' % (HW, VALE, MOSS)),
                    ("a reference inside a note is none", 'A "first words here."[^v] B "%s."[^i]\n\n[^v]: %s See also[^m].\n[^m]: %s\n[^i]: Id. at 44.\n' % (HW, VALE, MOSS))):
    out, rows = run_linked(memo, VM, VM_TX)
    r = next((v for k, v in rows.items() if k in ("n.2", "n.i")), {})
    check(nok(r) and r.get("sources") == ["411 F.3d 40"], "R5-3: %s: the Id. is Vale, the note shown before it (%s, %s)" % (label, r.get("status"), r.get("sources")))
out, rows = run_linked('A "first words here."[^1] B "%s."[^2]\n\n[^2]: Id. at 44.\n[^1]: %s\n' % (HW, MOSS), VM, VM_TX)
check(ok7(rows.get("n.2", {})) and rows["n.2"].get("sources") == ["420 F.3d 11"], "R5-3: an Id. defined before its antecedent still follows it (%s)" % (st(rows, "n.2"),))
notes_, _ = cmq.parse_memo('A "x y z."[^1]\n\n[^1]: %s\n[^u]: %s\n[^w]: Id. at 13.\n' % (VALE, MOSS))
check(notes_["w"]["own"] == [] and notes_["u"]["own"] == ["420 f3d 11"], "R5-3: an unreferenced Id. has no antecedent, and an unreferenced note is nobody's (%s, %s)" % (notes_["w"]["own"], notes_["u"]["own"]))
out, rows = run_linked('B "%s."[^i]\n\n[^u]: %s\n[^i]: Id. at 44.\n' % (HW, MOSS), VM, VM_TX)
check(rows.get("n.i", {}).get("status") == "no_source", "R5-3: the first note shown, an Id., does not take an unreferenced note's source (%s)" % (st(rows, "n.i"),))
notes_, _ = cmq.parse_memo('A "x y z."[^i] B "p q r."[^v]\n\n[^u]: %s\n[^i]: Infra note v.\n[^v]: %s\n' % (MOSS, VALE))
check(notes_["i"]["own"] == ["411 f3d 40"], "R5-3: a pointer resolved in the second pass is not displaced by an unreferenced note (%s)" % (notes_["i"]["own"],))
# W (other). A title is the whole title: roman words before an italic run are its words; a first part
# with a document's word is the title's start, not an author
ART = lambda c: [{"citation": c, "file": "a.txt"}]
for note, held in (("Lena Vale, After *Alder v. Vale*, 17 Harbor L. Rev. 42, 44 (2020)", "Lena Vale, Before *Alder v. Vale*, 17 Harbor L. Rev. 42 (2020)"),
                   ("Lena Vale, After *Alder v. Vale*, 17 Harbor L. Rev. 42, 44 (2020)", "Lena Vale, *Alder v. Vale*, 17 Harbor L. Rev. 42 (2020)"),
                   ("Lena Vale, *Alder v. Vale*, 17 Harbor L. Rev. 42, 44 (2020)", "Lena Vale, After Alder v. Vale, 17 Harbor L. Rev. 42 (2020)"),
                   ("Rethinking *Alder v. Vale*, 17 Harbor L. Rev. 42, 44 (2020)", "*Alder v. Vale*, 17 Harbor L. Rev. 42 (2020)"),
                   ("Harbor Fees, 88 Fed. Reg. 100, 102 (2023)", "Final Rule, Harbor Fees, 88 Fed. Reg. 100 (2023)"),
                   ("Interim Rule, Harbor Fees, 88 Fed. Reg. 100, 102 (2023)", "Final Rule, Harbor Fees, 88 Fed. Reg. 100 (2023)"),
                   ("Final Rule, Harbor Fees, 88 Fed. Reg. 100, 102 (2023)", "Harbor Fees, 88 Fed. Reg. 100 (2023)"),
                   ("Correction Notice, Harbor Fees, 88 Fed. Reg. 100, 102 (2023)", "Harbor Fees, 88 Fed. Reg. 100 (2023)")):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, ART(held), {"a.txt": HOLDS})
    check(rows.get("n.1", {}).get("status") == "no_source", "W: '%s' is not the whole title of '%s' (%s)" % (note[:32], held[:32], st(rows)))
for note, held in (("Lena Vale, After *Alder v. Vale*, 17 Harbor L. Rev. 42, 44 (2020)", "Lena Vale, After Alder v. Vale, 17 Harbor L. Rev. 42 (2020)"),
                   ("Lena Vale, After *Alder v. Vale*, 17 Harbor L. Rev. 42, 44 (2020)", "Lena Vale, After *Alder v. Vale*, 17 Harbor L. Rev. 42 (2020)"),
                   ("*See* Lena Vale, *Alder v. Vale*, 17 Harbor L. Rev. 42, 44 (2020)", "Lena Vale, Alder v. Vale, 17 Harbor L. Rev. 42 (2020)"),
                   ("Final Rule, Harbor Fees, 88 Fed. Reg. 100, 102 (2023)", "Final Rule, Harbor Fees, 88 Fed. Reg. 100 (2023)"),
                   ("Harbor Comm'n, Harbor Fees, 88 Fed. Reg. 100, 102 (2023)", "Harbor Commission, Harbor Fees, 88 Fed. Reg. 100 (2023)"),
                   ("Avery A. Cole, *Harbor Fees*, 88 Fed. Reg. 100, 102 (2023)", "Avery A. Cole, Harbor Fees, 88 Fed. Reg. 100 (2023)")):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, ART(held), {"a.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "W: '%s' names the whole title of '%s' (%s)" % (note[:32], held[:32], st(rows)))
check(cmq.title_reading("Final Rule, Harbor Fees, ")[0] == {("final", "rule", "harbor", "fees")}
      and cmq.title_reading("Lena Vale, After *Alder v. Vale*, ")[0] == {("lena", "vale", "after", "alder", "v", "vale"), ("after", "alder", "v", "vale")},
      "W: title_reading: 'Final Rule' is no author; 'After' is the title's word")
check(cmq.title_reading("*See* *Harbors, Bells, and Tides*, ")[0] == {("harbors", "bells", "and", "tides")}, "W: an italic signal before an italic title leaves the title whole")
out, rows = run_manifest(HQ1 + "[^1]: *See* *Harbors, Bells, and Tides*, 12 Harbor L. Rev. 100, 105 (2001).\n", ART("Bells, and Tides, 12 Harbor L. Rev. 100 (2001)"), {"a.txt": HOLDS})
check(rows.get("n.1", {}).get("status") == "no_source", "W: '*See* *Harbors, Bells, and Tides*' is not a copy titled 'Bells, and Tides' (%s)" % (st(rows),))
check(cmq.title_reading("On Harbor Tides, Fees and Tolls, ")[0] == {("on", "harbor", "tides", "fees", "and", "tolls")}
      and cmq.title_reading("Interim Guidance & Harbor Notes, Fees, ")[0] == {("interim", "guidance", "harbor", "notes", "fees")}
      and cmq.title_reading("Avery A. Cole, Harbor Fees, ")[0] == {("avery", "a", "cole", "harbor", "fees"), ("harbor", "fees")},
      "W: a first part that opens with a preposition, or joins document words with '&', is the title's start; an initial is a name's")
# Breadth: a certiorari petition by its short name 'Cert. Pet.' is the petition
for note in ("Cert. Pet. at 10, Alder v. Vale, No. 22-45 (9th Cir. 2024)", "Certiorari Petition at 10, Alder v. Vale, No. 22-45 (9th Cir. 2024)",
             "Cert. Petition at 10, Alder v. Vale, No. 22-45 (9th Cir. 2024)", "Pet. for Cert. at 10, Alder v. Vale, No. 22-45 (9th Cir. 2024)"):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, [{"citation": "Petition for a Writ of Certiorari, Alder v. Vale, No. 22-45 (9th Cir. 2024)", "file": "p.txt"}], {"p.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "B: '%s' takes the petition for a writ of certiorari (%s)" % (note[:22], st(rows)))
check(cmq.filed_ident("Cert. Pet. Reply at 3, Alder v. Vale, No. 22-45")[0] != cmq.filed_ident("Petition for Certiorari, Alder v. Vale, No. 22-45")[0]
      and cmq.filed_ident("Br. in Opp'n to Cert. Pet. at 3, Alder v. Vale, No. 22-45")[0] == cmq.filed_ident("Brief in Opposition to Petition for a Writ of Certiorari, Alder v. Vale, No. 22-45")[0],
      "B: a reply to the petition is not the petition; the opposition to it is named the same both ways")
# Breadth: a reference definition after a table without outer pipes (Pandoc 3.14, -f gfm)
for label, before, want in (("after a table without outer pipes", "Issue | Result\n--- | ---\nMotion | Denied\n", True),
                            ("after a header-only table without outer pipes", "a | b\n-|-\n", True),
                            ("after a line without a pipe that ends a table", "| a | b |\n|---|---|\n| c | d |\nplain line\n", False),
                            ("after a pipe line with no delimiter row", "Issue | Result\n", False),
                            ("after a delimiter row with no header above", "\n--- | ---\n", False)):
    _, ds = cmq.delink(before + DEF + "\n[a]\n")
    check((ds[:1] == ["https://x.example/a"]) == want, "B: a definition %s %s (%s)" % (label, "is one" if want else "is not", ds))
out, rows = run_linked(HQ1 + "[^1]: [Harbor Manual][guide].\n\nIssue | Result\n--- | ---\nMotion | Denied\n[guide]: https://harbor.example/manual\n",
                       [{"citation": "Harbor Manual", "url": "https://harbor.example/manual", "file": "a.txt"}], {"a.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "B: the review's table without outer pipes, then the definition: the note takes its source (%s)" % (st(rows),))
# Scale: reference definitions after headings are read in linear time (35 / 114 / 445 ms at 1,000 / 2,000 / 4,000 before)
import time as _time  # noqa: E402


def _best(n):
    t = "".join("Heading\n-------\n[a]: https://x.example/ord\n" for _ in range(n))
    best = None
    for _ in range(3):
        a = _time.perf_counter()
        cmq.delink(t)
        best = min(best or 9e9, _time.perf_counter() - a)
    return best


_t1, _t4 = _best(1000), _best(4000)
check(_t4 < 6 * _t1 + 0.02 and _t4 < 0.25, "C: 4,000 definitions after headings take %.0f ms, 1,000 take %.0f ms (linear)" % (_t4 * 1000, _t1 * 1000))

print("Codex sixth review (ce88f35): a filing's identity read whole, unread elements refused; Id. in rendered order; history owns no address")
# 2026-12-12. Every name and text is invented. HW's words are only in the file the probe says should not be used.
# R6-1. Docket entries: one reader for every spelling; an entry-like token it cannot read matches no copy
for note in ("Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-00008 (D. Me. 2023), ECF Nos. 45 and 46",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-00008 (D. Me. 2023), ECF Nos. 45, 46",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-00008 (D. Me. 2023), ECF Nos. 21 & 45",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-00008 (D. Me. 2023), Dkt. #45",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), Dkt. No. #45",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), Doc. #: 45",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), Document 45",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), Dkt. Entry 45",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF Doc. No. 45",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21–2",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. forty-five",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), Dkt. [21]",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21a"):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, [{"citation": MD, "file": "m.txt"}], {"m.txt": HOLDS})
    check(rows.get("n.1", {}).get("status") == "no_source", "R6-1: '...%s' is not the motion kept as ECF No. 21 (%s)" % (note[-28:], st(rows)))
for note in ("Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), Dkt. #21",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), Doc. #: 21",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), Document 21",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), Dkt. Entry 21",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF Doc. No. 21",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21, at 3"):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, [{"citation": MD, "file": "m.txt"}], {"m.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "R6-1: '...%s' takes the motion kept as ECF No. 21 (%s)" % (note[-24:], st(rows)))
M2 = "Motion to Dismiss, Alder v. Vale, No. 22-1 (D. Me. 2023), ECF No. %s"
for note_e, held_e, want in (("45–2", "45–1", False), ("45–2", "45-2", True), ("45—2", "45-2", True), ("45-2", "45", False)):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % (M2 % note_e), [{"citation": M2 % held_e, "file": "m.txt"}], {"m.txt": HOLDS})
    check(ok7(rows.get("n.1", {})) == want, "R6-1: attachment '%s' %s the copy kept as '%s' (%s)" % (note_e, "takes" if want else "does not take", held_e, st(rows)))
for note, want in (("Joint Motion, Alder v. Vale, No. 22-1 (D. Me. 2023), ECF Nos. 46, 45", True), ("Joint Motion, Alder v. Vale, No. 22-1 (D. Me. 2023), ECF No. 45", False)):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, [{"citation": "Joint Motion, Alder v. Vale, No. 22-1 (D. Me. 2023), ECF Nos. 45 and 46", "file": "m.txt"}], {"m.txt": HOLDS})
    check(ok7(rows.get("n.1", {})) == want, "R6-1: '%s' %s the copy kept as ECF Nos. 45 and 46 (%s)" % (note[-12:], "takes" if want else "does not take", st(rows)))
check(cmq.docket_entries("Motion, Alder v. Vale, No. 22-1, ECF Nos. 45 and 46") == frozenset({"45", "46"})
      and cmq.docket_entries("Motion, Alder v. Vale, Dkt. #45") == frozenset({"45"})
      and cmq.docket_entries("Motion, Alder v. Vale, ECF No. 45–2") == frozenset({"45-2"})
      and cmq.docket_entries("Motion, Alder v. Vale, ECF No. forty-five") == frozenset({"?dkt forty five"})
      and cmq.docket_entries("Motion, Alder v. Vale, Dkt. [45]") == frozenset({"?dkt 45"})
      and cmq.docket_entries("Motion, Alder v. Vale, Docket No. 22-345") == frozenset(),
      "R6-1: docket_entries reads lists, '#', en dashes; an unreadable entry is its words marked '?' (seventh review); 'Docket No. 22-345' is the case's number")
# (seventh review) 'Document' and 'Exhibit List' as a title's words are detected and not read: each is its
# words marked '?', the same on both sides, so the paper still takes its copy (the whole-memo checks below)
check(cmq.docket_entries("Order, Alder v. Vale, ECF No. 45, 2023 WL 1234 (D. Me. 2023)") == frozenset({"45"})
      and cmq.docket_entries("Motion to Seal Document, Alder v. Vale, No. 22-1") == frozenset({"?dkt"}) and cmq.filed_exhibits("Joint Exhibit List, Alder v. Vale") == frozenset({"?ex list"}),
      "R6-1: a reporter's year after an entry is not another entry; 'Document' and 'Exhibit List' as a title's words are unread words")
for title in ("Motion to Seal Document", "Joint Exhibit List"):
    out, rows = run_manifest(HQ1 + "[^1]: %s, Alder v. Vale, No. 22-1 (D. Me. 2023).\n" % title, [{"citation": "%s, Alder v. Vale, No. 22-1 (D. Me. 2023)" % title, "file": "m.txt"}], {"m.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "R6-1: '%s' is a title, and the paper takes its copy (%s)" % (title, st(rows)))
# a held copy whose entry cannot be read is taken by no note, not even one that states no entry
out, rows = run_manifest(HQ1 + "[^1]: Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023).\n",
                         [{"citation": "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. twenty-one", "file": "m.txt"}], {"m.txt": HOLDS})
check(rows.get("n.1", {}).get("status") == "no_source", "R6-1: a copy kept with an entry that cannot be read is taken by no note (%s)" % (st(rows),))
# R6-1b. An entry after a citing or quoting parenthetical is the paper's own: the note is not cut at '(citing' before it is read
for note in ("Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023) (citing Moss v. Reed, 420 F.3d 11 (2006)), ECF No. 45",
             "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023) (quoting Moss v. Reed, 420 F.3d 11 (2006)), Dkt. 45",
             "Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023) (citing Harbor Manual (2d ed. 2001)), ECF No. 21, Ex. B"):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, [{"citation": MD, "file": "m.txt"}], {"m.txt": HOLDS})
    r = rows.get("n.1", {})
    check(nok(r) and "m.txt" not in str(r.get("checkedAgainst")), "R6-1b: '...%s' is not the motion kept as ECF No. 21 (%s)" % (note[-30:], st(rows)))
out, rows = run_manifest(HQ1 + "[^1]: Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023) (citing Moss v. Reed, 420 F.3d 11 (2006)), ECF No. 21.\n",
                         [{"citation": MD, "file": "m.txt"}], {"m.txt": HOLDS})
check(ok7(rows.get("n.1", {})) and "m.txt" in str(rows["n.1"].get("checkedAgainst")), "R6-1b: the same entry after the parenthetical takes the motion (%s)" % (st(rows),))
# R6-2. An exhibit's designation is part of the paper, wherever it is stated; one that cannot be read matches no copy
DX = "Declaration of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, Ex. A"
for note in ("Declaration of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, Ex. B",
             "Declaration of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45 (Ex. B)",
             "Ex. B to Declaration of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45",
             "Declaration of Reed (Exhibit B), Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45",
             "Declaration of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, Exs. A and B",
             "Declaration of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, Ex. Two"):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, [{"citation": DX, "file": "d.txt"}], {"d.txt": HOLDS})
    check(rows.get("n.1", {}).get("status") == "no_source", "R6-2: '...%s' is not the declaration's Exhibit A (%s)" % (note[-26:], st(rows)))
for note in ("Declaration of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, Exhibit A",
             "Decl. of Reed (Ex. A), Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45",
             "Ex. A to Decl. of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45",
             "Declaration of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, Ex. A, at 3"):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, [{"citation": DX, "file": "d.txt"}], {"d.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "R6-2: '%s...' takes the declaration's Exhibit A (%s)" % (note[:30], st(rows)))
check(cmq.filed_exhibits("Declaration, Alder v. Vale, ECF No. 45, Exs. A and B") == frozenset({"a", "b"})
      and cmq.filed_exhibits("Ex. 5 to Declaration of Rho, Alder v. Vale") == frozenset({"5"})
      and cmq.filed_exhibits("Declaration, Alder v. Vale, Ex. Two") == frozenset({"?ex two"}) and cmq.filed_exhibits("Declaration, Ex parte Vale") == frozenset(),
      "R6-2: filed_exhibits reads letters, numbers and lists; an unreadable designation is its words marked '?'; 'Ex parte' is a caption")
# R6-3. A party's brief, by any party's name or in lower case, is a filed paper: never the opinion
for t in ("Alder’s Reply Br. in Alder v. Vale, 411 F.3d 40 (2005)", "Petitioner’s brief in Alder v. Vale, 411 F.3d 40 (2005)",
          "Vale's Opening Brief in Alder v. Vale, 411 F.3d 40 (2005)", "Harbor Co.’s brief in Alder v. Vale, 411 F.3d 40 (2005)",
          "Alder’s reply brief at 4, Alder v. Vale, 411 F.3d 40 (2005)", "Petitioner’s brief at 12, Alder v. Vale, 411 F.3d 40 (2005)",
          "Alder and Moss’s Joint Mot. in Alder v. Vale, 411 F.3d 40 (2005)", "*See* Respondent’s memorandum in Alder v. Vale, 411 F.3d 40 (2005)",
          "Petitioner’s brief, Alder v. Vale, 411 F.3d 40 (2005)", "Alder’s reply, Alder v. Vale, 411 F.3d 40 (2005)"):
    check(cmq.is_filed(t), "R6-3: a filed paper: %s" % t)
    out, rows = run_linked(HQ1 + "[^1]: %s.\n" % t, [{"citation": "Alder v. Vale, 411 F.3d 40 (9th Cir. 2005)", "file": "op.txt"}], {"op.txt": HOLDS})
    check(rows.get("n.1", {}).get("status") == "no_source", "R6-3: '%s' with only the opinion kept: no source (%s)" % (t[:34], st(rows)))
for t in ("*See* the court's brief discussion in Alder v. Vale, 411 F.3d 40, 42 (2005)", "Judge Moss's opinion in Alder v. Vale, 411 F.3d 40, 42 (2005)",
          "Alder v. Vale, 411 F.3d 40, 42 (2005)"):
    out, rows = run_linked(HQ1 + "[^1]: %s.\n" % t, [{"citation": "Alder v. Vale, 411 F.3d 40 (9th Cir. 2005)", "file": "op.txt"}], {"op.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "R6-3: '%s' is still the opinion (%s)" % (t[:40], st(rows)))
out, rows = run_manifest(HQ1 + "[^1]: Alder’s Reply Br. in Alder v. Vale, 411 F.3d 40 (2005).\n", [{"citation": "Alder's Reply Brief, Alder v. Vale, 411 F.3d 40 (2005)", "file": "b.txt"}], {"b.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "R6-3: 'Alder’s Reply Br. in ...' takes the copy kept as 'Alder's Reply Brief' (%s)" % (st(rows),))
# R6-4. Id. follows the note rendered just before it: every use of a note counts, and a marker no reader sees
# (in an HTML comment, an indented code block, escaped) counts for nothing
out, rows = run_linked('A "first words here."[^1] B "other words here."[^2] C "third words here."[^1] D "%s."[^i]\n\n[^1]: %s\n[^2]: %s\n[^i]: Id. at 42.\n' % (HW, VALE, MOSS), VM, VM_TX)
check(nok(rows.get("n.i", {})) and rows["n.i"].get("sources") == ["411 F.3d 40"], "R6-4: Vale, Moss, Vale again, then Id.: the Id. is Vale (%s)" % (st(rows, "n.i"),))
# (each memo quotes HW at every use of the Id. note, so the row kept for 'n.i' is HW's)
out, rows = run_linked('A "first words here."[^1] B "%s."[^i] C "other words here."[^2] D "%s."[^i]\n\n[^1]: %s\n[^2]: %s\n[^i]: Id. at 42.\n' % (HW, HW, VALE, MOSS), VM, VM_TX)
check(nok(rows.get("n.i", {})) and not rows["n.i"].get("sources"), "R6-4: one Id. note rendered after Vale and after Moss stands for neither (%s)" % (st(rows, "n.i"),))
out, rows = run_linked('A "first words here."[^2] B "%s."[^i] C "other words here."[^1] D "third words here."[^2] E "%s."[^i]\n\n[^1]: %s\n[^2]: %s\n[^i]: Id. at 12.\n' % (HW, HW, VALE, MOSS), VM, VM_TX)
check(ok7(rows.get("n.i", {})) and rows["n.i"].get("sources") == ["420 F.3d 11"], "R6-4: one Id. note rendered twice, each time after Moss, is Moss (%s)" % (st(rows, "n.i"),))
# the first memo's original order: the Id. note [^2] used after Alpha and again after Delta stands for neither
notes_, _ = cmq.parse_memo('A "x y z."[^1] B "p q r."[^2] C "s t u."[^5] D "v w x."[^2]\n\n[^1]: *Alpha v. Beta*, 500 U.S. 10, 11 (1991).\n[^2]: *Id.* at 13.\n[^5]: *Delta v. Epsilon*, 300 U.S. 5, 6 (1937).\n')
check(notes_["2"]["own"] == [], "R6-4: an Id. note used after Alpha and after Delta has no antecedent (%s)" % (notes_["2"]["own"],))
for label, hidden in (("an HTML comment", " <!-- see[^2] -->"), ("an indented code block", "\n\n    code[^2]\n"), ("escaped", " \\[^2]"),
                      ("an HTML comment over two lines", " <!-- see\nalso[^2] -->"), ("a fenced block", "\n\n```\n[^2]\n```\n")):
    out, rows = run_linked('A "first words here."[^1]%s\n\nD "%s."[^i]\n\n[^1]: %s\n[^2]: %s\n[^i]: Id. at 42.\n' % (hidden, HW, VALE, MOSS), VM, VM_TX)
    check(nok(rows.get("n.i", {})) and rows["n.i"].get("sources") == ["411 F.3d 40"], "R6-4: a marker in %s is not rendered; the Id. is Vale (%s)" % (label, st(rows, "n.i")))
out, rows = run_linked('- A "first words here."[^1]\n\n    B "other words here."[^2]\n\nD "%s."[^i]\n\n[^1]: %s\n[^2]: %s\n[^i]: Id. at 12.\n' % (HW, VALE, MOSS), VM, VM_TX)
check(ok7(rows.get("n.i", {})) and rows["n.i"].get("sources") == ["420 F.3d 11"], "R6-4: a list item's indented paragraph is not code: its marker counts, the Id. is Moss (%s)" % (st(rows, "n.i"),))
check(cmq.rendered_refs('A[^1] <!-- [^2] --> \\[^2] `[^2]` B[^1] C[^3]\n\n    [^2]\n\n- x\n\n    y[^4]\n') == ["1", "1", "3", "4"],
      "R6-4: rendered_refs lists every rendered use, in order, and no hidden one")
# R6-5 (unusual). A table whose header and delimiter rows differ in width is no table (Pandoc 3.14 -f gfm):
# a definition after it is that paragraph's text
for label, before, want in (("after a 3-cell header over a 2-cell delimiter", "One | Two | Three\n--- | ---\nMotion | Denied\n", False),
                            ("after a 2-cell header over a 1-cell delimiter", "| a | b |\n|---|\n", False),
                            ("after a 2-cell header over a 3-cell delimiter", "a | b\n---|---|---\n", False),
                            ("after a header with an escaped pipe (2 cells over 2)", "a \\| b | c\n---|---\nx | y\n", True),
                            ("after a body row wider than the header", "| a | b |\n|---|---|\n| c | d | e |\n", True)):
    _, ds = cmq.delink(before + DEF + "\n[a]\n")
    check((ds[:1] == ["https://x.example/a"]) == want, "R6-5: a definition %s %s (%s)" % (label, "is one" if want else "is not", ds))
out, rows = run_linked(HQ1 + "[^1]: [port circular][guide].\n\nOne | Two | Three\n--- | ---\nMotion | Denied\n[guide]: https://harbor.example/manual\n",
                       [{"citation": "River Safety Manual", "url": "https://harbor.example/manual", "file": "a.txt"}], {"a.txt": HOLDS})
check(nok(rows.get("n.1", {})), "R6-5: the review's malformed table: the definition is prose, the note takes no source (%s)" % (st(rows),))
# R6-6 (minor regression). An institution named as author is an author, whatever document word it holds
for held in ("Harbor Policy Institute, Tidal Rights, 17 Harbor L. Rev. 42 (2020)", "Harbor Standards Board, Tidal Rights, 17 Harbor L. Rev. 42 (2020)",
             "Harbor Rules Council, Tidal Rights, 17 Harbor L. Rev. 42 (2020)", "Center for Policy Research, Tidal Rights, 17 Harbor L. Rev. 42 (2020)"):
    out, rows = run_manifest(HQ1 + "[^1]: Tidal Rights, 17 Harbor L. Rev. 42, 44 (2020).\n", ART(held), {"a.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "R6-6: 'Tidal Rights' names the work kept as '%s' (%s)" % (held[:30], st(rows)))
out, rows = run_manifest(HQ1 + "[^1]: Harbor Policy Institute, Tidal Rights, 17 Harbor L. Rev. 42, 44 (2020).\n", ART("Tidal Rights, 17 Harbor L. Rev. 42 (2020)"), {"a.txt": HOLDS})
check(ok7(rows.get("n.1", {})), "R6-6: and the note naming the institution takes the copy kept by title (%s)" % (st(rows),))
check(cmq.title_reading("Harbor Policy Institute, Tidal Rights, ")[0] == {("harbor", "policy", "institute", "tidal", "rights"), ("tidal", "rights")}
      and cmq.title_reading("Final Rule, Harbor Fees, ")[0] == {("final", "rule", "harbor", "fees")},
      "R6-6: an institution is an author; 'Final Rule' is still the title's start")
# an institution's word inside a title's words, or after a title's opening gerund, makes no author
for held in ("Harbor Board Guidance, Harbor Fees, 88 Fed. Reg. 100 (2023)", "Reforming the Harbor Board, Harbor Fees, 88 Fed. Reg. 100 (2023)"):
    out, rows = run_manifest(HQ1 + "[^1]: Harbor Fees, 88 Fed. Reg. 100, 102 (2023).\n", ART(held), {"a.txt": HOLDS})
    check(rows.get("n.1", {}).get("status") == "no_source", "R6-6: 'Harbor Fees' is not the whole title of '%s' (%s)" % (held[:34], st(rows)))
# R6-7 (minor regression). The same entry in the title on one side and after the court on the other is one paper
for note, held, want in (("Motion to Dismiss (ECF No. 45), Alder v. Vale, No. 22-1 (D. Me. 2023)", "Motion to Dismiss, Alder v. Vale, No. 22-1 (D. Me. 2023), ECF No. 45", True),
                         ("Motion to Dismiss, Alder v. Vale, No. 22-1 (D. Me. 2023), ECF No. 45", "Motion to Dismiss (ECF No. 45), Alder v. Vale, No. 22-1 (D. Me. 2023)", True),
                         ("Motion to Dismiss (Dkt. 45), Alder v. Vale, No. 22-1 (D. Me. 2023)", "Motion to Dismiss, Alder v. Vale, No. 22-1 (D. Me. 2023), ECF No. 45", True),
                         ("Motion to Dismiss (ECF No. 46), Alder v. Vale, No. 22-1 (D. Me. 2023)", "Motion to Dismiss, Alder v. Vale, No. 22-1 (D. Me. 2023), ECF No. 45", False)):
    out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % note, [{"citation": held, "file": "m.txt"}], {"m.txt": HOLDS})
    check(ok7(rows.get("n.1", {})) == want, "R6-7: '%s' %s the copy kept as '%s' (%s)" % (note[:34], "takes" if want else "does not take", held[-14:], st(rows)))
# Scale: the rendered reading order and a forward chain of 'Infra note N' are linear


def _t_refs(n):
    t = " ".join("w[^%d]" % i for i in range(n)) + "\n\n" + "".join("[^%d]: Fern v. Pines, 411 F.3d 40 (2005).\n" % i for i in range(n))
    best = None
    for _ in range(2):
        a = _time.perf_counter()
        cmq.parse_memo(t)
        best = min(best or 9e9, _time.perf_counter() - a)
    return best


def _t_infra(n):
    t = " ".join("w[^%d]" % i for i in range(n + 1)) + "\n\n" + "".join("[^%d]: Infra note %d.\n" % (i, i + 1) for i in range(n)) + "[^%d]: Fern v. Pines, 411 F.3d 40 (2005).\n" % n
    best, notes_ = None, None
    for _ in range(2):
        a = _time.perf_counter()
        notes_, _q = cmq.parse_memo(t)
        best = min(best or 9e9, _time.perf_counter() - a)
    return best, notes_


_r1, _r4 = _t_refs(1000), _t_refs(4000)
check(_r4 < 6 * _r1 + 0.05, "C: 4,000 distinct markers take %.0f ms, 1,000 take %.0f ms (linear)" % (_r4 * 1000, _r1 * 1000))
(_i1, _), (_i4, _n4) = _t_infra(100), _t_infra(400)
check(_i4 < 6 * _i1 + 0.05 and _n4["0"]["own"] == ["411 f3d 40"], "C: a forward chain of 400 'Infra note N' takes %.0f ms, 100 take %.0f ms (linear), and resolves (%s)" % (_i4 * 1000, _i1 * 1000, _n4["0"]["own"]))

print("Codex seventh review (c943a98): history is no source; an Id. after a string cite stands for none; filing elements read whole or declined")
# 2026-12-12. Every name and text is invented. HW's words are only in the file the probe says should not be used.
# R7-1. Only the first authority of a citation, before any history phrase, is a source for the note's quotation:
# the later decision ('aff'd', 'rev'd', 'cert. denied', spelled out or linked) is never tried for it
VA7 = [{"citation": "Vale v. Alder, 411 F.3d 40 (2005)", "file": "v.txt"}, {"citation": "Moss v. Reed, 503 U.S. 70 (2007)", "file": "m.txt"}]
for note in ("Vale v. Alder, 411 F.3d 40, 42 (2005), aff’d, [Moss v. Reed, 503 U.S. 70](https://x.example/moss) (2007).",
             "Vale v. Alder, 411 F.3d 40, 42 (2005), aff’d, Moss v. Reed, 503 U.S. 70 (2007).",
             "*Vale v. Alder*, 411 F.3d 40, 42 (2005), *aff'd*, 503 U.S. 70 (2007).",
             "Vale v. Alder, 411 F.3d 40, 42 (2005), rev'd on other grounds, 503 U.S. 70 (2007).",
             "Vale v. Alder, 411 F.3d 40, 42 (2005), cert. denied, 503 U.S. 70 (2007).",
             "Vale v. Alder, 411 F.3d 40, 42 (2005), affirmed, 503 U.S. 70 (2007).",
             "*See* Vale v. Alder, 411 F.3d 40, 42 (2005), *aff'd in part*, 503 U.S. 70 (2007); *cf.* Harbor Manual 4 (2001)."):
    out, rows = run_linked(HQ1 + "[^1]: %s\n" % note, VA7, {"v.txt": HOLDS_NOT, "m.txt": HOLDS})
    r = rows.get("n.1", {})
    check(nok(r) and "503 U.S. 70" not in str(r.get("sources")) and "Moss" not in str(r.get("checkedAgainst")),
          "R7-1: '...%s' is not verified against the later decision (%s)" % (note[26:60], st(rows)))
out, rows = run_linked(HQ1 + "[^1]: Vale v. Alder, 411 F.3d 40, 42 (2005), aff'd, 503 U.S. 70 (2007).\n", VA7, {"v.txt": HOLDS, "m.txt": HOLDS_NOT})
check(ok7(rows.get("n.1", {})) and rows["n.1"].get("sources") == ["411 F.3d 40"], "R7-1: the cited decision holding the words is verified, alone (%s)" % (st(rows),))
out, rows = run_linked(HQ1 + 'B "other words of the kind."[^2]\n\n[^1]: Vale v. Alder, 411 F.3d 40, 42 (2005), aff\'d, 503 U.S. 70 (2007).\n[^2]: Moss v. Reed, 503 U.S. 70, 72 (2007).\n',
                       VA7, {"v.txt": HOLDS_NOT, "m.txt": HOLDS})
check(rows.get("n.1", {}).get("status") == "found_elsewhere", "R7-1: words only in the affirmance, cited on its own elsewhere, are found_elsewhere (%s)" % (st(rows),))
# the same for a publication's own history: a rule's later withdrawal, kept by its Federal Register cite, is not the rule
FR7 = [{"citation": "Harbor Fees Rule, 87 Fed. Reg. 100 (Jan. 3, 2022)", "file": "r.txt"}, {"citation": "Harbor Fees Rule Withdrawal, 88 Fed. Reg. 200 (Feb. 1, 2023)", "file": "w.txt"}]
out, rows = run_linked(HQ1 + "[^1]: Harbor Fees Rule, 87 Fed. Reg. 100, 102 (Jan. 3, 2022), withdrawn, Harbor Fees Rule Withdrawal, 88 Fed. Reg. 200 (Feb. 1, 2023).\n",
                       FR7, {"r.txt": HOLDS_NOT, "w.txt": HOLDS})
check(nok(rows.get("n.1", {})) and "Withdrawal" not in str(rows["n.1"].get("checkedAgainst")), "R7-1: a rule's later withdrawal is not tried for the rule's words (%s)" % (st(rows),))
# a history word inside an explanatory parenthetical begins no history: the cite after it is still an authority
out, rows = run_linked('A "x y z here."[^1] B "%s."[^2]\n\n[^1]: %s\n[^2]: Id. at 12.\n' % (HW, "*Compare* Alder v. Pine, 410 F.3d 10 (2005) (noting that the order was later vacated), *with* Mora v. Beech, 412 F.3d 50 (2006)."),
                       [{"citation": "Alder v. Pine, 410 F.3d 10 (2005)", "file": "a.txt"}, {"citation": "Mora v. Beech, 412 F.3d 50 (2006)", "file": "b.txt"}], {"a.txt": HOLDS, "b.txt": HOLDS_NOT})
check(nok(rows.get("n.2", {})) and not rows["n.2"].get("sources"), "R7-1: 'vacated' in a parenthetical cuts nothing: the Id. after 'Compare A (...), with B' stands for none (%s)" % (st(rows, "n.2"),))
# an Id. after a citation with history stands for the cited decision, not the later one
out, rows = run_linked('A "first words here."[^1] B "%s."[^2]\n\n[^1]: Vale v. Alder, 411 F.3d 40, 42 (2005), aff\'d, 503 U.S. 70 (2007).\n[^2]: Id. at 43.\n' % HW,
                       VA7, {"v.txt": HOLDS, "m.txt": HOLDS_NOT})
check(ok7(rows.get("n.2", {})) and rows["n.2"].get("sources") == ["411 F.3d 40"], "R7-1: an Id. after a cite with history is the cited decision (%s)" % (st(rows, "n.2"),))
# R7-2. An Id. whose rendered predecessor cites more than one authority stands for none, unless all but one are
# introduced by a 'quoting' or 'citing' parenthetical (or are parallel cites, or later history)
AM7 = [{"citation": "Alder v. Pine, 410 F.3d 10 (2005)", "file": "a.txt"}, {"citation": "Mora v. Beech, 412 F.3d 50 (2006)", "file": "b.txt"}]
IDM = 'A "x y z here."[^1] B "%s."[^2]\n\n[^1]: %s\n[^2]: Id. at 12.\n'
for n1 in ("Alder v. Pine, 410 F.3d 10 (2005); see also Mora v. Beech, 412 F.3d 50 (2006).",
           "Alder v. Pine, 410 F.3d 10 (2005); Mora v. Beech, 412 F.3d 50 (2006).",
           "*See* *Alder v. Pine*, 410 F.3d 10 (2005); *cf.* *Mora v. Beech*, 412 F.3d 50 (2006).",
           "*Compare* Alder v. Pine, 410 F.3d 10 (2005), *with* Mora v. Beech, 412 F.3d 50 (2006).",
           "Mora v. Beech, 412 F.3d 50 (2006); Alder v. Pine, 410 F.3d 10 (2005).",
           "Alder v. Pine, 410 F.3d 10 (2005); Lena Arbor, River Rights, 12 Harbor L. Rev. 100 (2001)."):
    out, rows = run_linked(IDM % (HW, n1), AM7, {"a.txt": HOLDS, "b.txt": HOLDS_NOT})
    r = rows.get("n.2", {})
    check(nok(r) and not r.get("sources"), "R7-2: an Id. after '%s' stands for none (%s)" % (n1[:44], st(rows, "n.2")))
for n1 in ("Alder v. Pine, 410 F.3d 10, 12 (2005) (quoting Mora v. Beech, 412 F.3d 50 (2006)).",
           "Alder v. Pine, 410 F.3d 10, 12 (2005) (citing Mora v. Beech, 412 F.3d 50 (2006)).",
           "*Alder v. Pine*, 410 F.3d 10, 12, 125 S. Ct. 5, 7 (2005).",
           "Alder v. Pine, 410 F.3d 10, 12 (2005), *aff'd*, Mora v. Beech, 412 F.3d 50 (2006)."):
    out, rows = run_linked(IDM % (HW, n1), AM7, {"a.txt": HOLDS, "b.txt": HOLDS_NOT})
    r = rows.get("n.2", {})
    check(ok7(r) and r.get("sources") == ["410 F.3d 10"], "R7-2: an Id. after '%s' is Alder (%s)" % (n1[:50], st(rows, "n.2")))
# the second pass (a pointer resolved late): 'Alder, infra note 3' names one part, so the Id. after it is Alder;
# a bare 'Infra note 3' to a string cite names none, nor does the Id. after it
for n1, want in (("Alder, infra note 3.", True), ("Infra note 3.", False)):
    memo7 = 'A "x y z here."[^1] B "%s."[^2] C "p q r s."[^3]\n\n[^1]: %s\n[^2]: Id. at 12.\n[^3]: Alder v. Pine, 410 F.3d 10 (2005); see also Mora v. Beech, 412 F.3d 50 (2006).\n' % (HW, n1)
    out, rows = run_linked(memo7, AM7, {"a.txt": HOLDS, "b.txt": HOLDS_NOT})
    check(ok7(rows.get("n.2", {})) == want, "R7-2: an Id. after '%s' %s (%s)" % (n1, "is Alder" if want else "stands for none", st(rows, "n.2")))
# R7-2b (documentation pass, 835bddb's known gap). The authorities a note names are counted over its whole citation,
# every part after its own history is cut, leaving out what stands only inside a 'quoting' or 'citing' parenthetical
# and parallel cites. Before, the count stopped at the end of the part holding the first such parenthetical, so an
# Id. after 'A (quoting X); see also B' was checked against A.
AMX = AM7 + [{"citation": "Moss v. Reed, 503 U.S. 70 (2007)", "file": "m.txt"}, {"citation": "Lark v. Fen, 420 F.3d 1 (2006)", "file": "l.txt"}]
AL, MO, MR, LK = "Alder v. Pine, 410 F.3d 10, 12 (2005)", "Moss v. Reed, 503 U.S. 70 (2007)", "Mora v. Beech, 412 F.3d 50 (2006)", "Lark v. Fen, 420 F.3d 1 (2006)"
for n1 in ("%s (quoting %s); see also %s." % (AL, MO, MR),
           "%s (citing %s); see also %s." % (AL, MO, MR),
           "%s; see also %s (quoting %s)." % (AL, MR, MO),
           "%s (quoting %s); see also %s (citing %s)." % (AL, MO, MR, LK),
           "%s (quoted in %s); see also %s." % (AL, MO, MR),
           "%s (quoting %s; %s); see also %s." % (AL, MO, LK, MR),
           "*Compare* %s (quoting %s), *with* %s." % (AL, MO, MR),
           "%s (citing %s); %s; %s." % (AL, MO, MR, LK),
           "%s (citing %s); Lena Arbor, River Rights, 12 Harbor L. Rev. 100 (2001)." % (AL, MO),
           "*See* *Alder v. Pine*, 410 F.3d 10, 12, 125 S. Ct. 5, 7 (2005) (QUOTING %s); *cf.* %s." % (MO, MR),
           "%s (quoting %s), aff'd, %s; see also %s." % (AL, MO, LK, MR)):
    out, rows = run_linked(IDM % (HW, n1), AMX, {"a.txt": HOLDS, "b.txt": HOLDS_NOT, "m.txt": HOLDS_NOT, "l.txt": HOLDS_NOT})
    r = rows.get("n.2", {})
    check(nok(r) and not r.get("sources"), "R7-2b: an Id. after '%s' stands for none (%s)" % (n1[38:90], st(rows, "n.2")))
for n1 in ("%s (quoting %s)." % (AL, MO),
           "*Alder v. Pine*, 410 F.3d 10, 12, 125 S. Ct. 5, 7 (2005) (quoting %s)." % MR,
           "%s (quoting %s; %s)." % (AL, MO, MR),
           "%s (citing %s) (quoting %s)." % (AL, MO, MR),
           "%s (quoting %s), aff'd, %s." % (AL, MO, MR),
           "%s (citing %s; see also %s)." % (AL, MO, MR)):
    out, rows = run_linked(IDM % (HW, n1), AMX, {"a.txt": HOLDS, "b.txt": HOLDS_NOT, "m.txt": HOLDS_NOT, "l.txt": HOLDS_NOT})
    r = rows.get("n.2", {})
    check(ok7(r) and r.get("sources") == ["410 F.3d 10"], "R7-2b: an Id. after '%s' is Alder (%s)" % (n1[38:90], st(rows, "n.2")))
# the same when the first part is itself an Id.: 'Id. (quoting X); see also B' names Alder and Mora, so the Id. after it names none
for n2, want in (("Id. at 11 (quoting %s); see also %s." % (MO, MR), False), ("Id. at 11 (quoting %s)." % MO, True)):
    memo7 = 'A "x y z here."[^1] B "p q r s."[^2] C "%s."[^3]\n\n[^1]: %s.\n[^2]: %s\n[^3]: Id. at 12.\n' % (HW, AL, n2)
    out, rows = run_linked(memo7, AMX, {"a.txt": HOLDS, "b.txt": HOLDS_NOT, "m.txt": HOLDS_NOT, "l.txt": HOLDS_NOT})
    r = rows.get("n.3", {})
    check(ok7(r) == want and (not want or r.get("sources") == ["410 F.3d 10"]), "R7-2b: an Id. after '%s' %s (%s)" % (n2[:40], "is Alder" if want else "stands for none", st(rows, "n.3")))
# the note's own quotation is unchanged by the count: it is looked for in every source the note names (Alder,
# Moss in the parenthetical, Mora in the later part), as before, and its pin is the lead's
for f, who in (("a.txt", "Alder"), ("b.txt", "Mora"), ("m.txt", "Moss")):
    tx = {k: (HOLDS if k == f else HOLDS_NOT) for k in ("a.txt", "b.txt", "m.txt", "l.txt")}
    out, rows = run_linked(HQ1 + "[^1]: %s (quoting %s); see also %s.\n" % (AL, MO, MR), AMX, tx)
    r = rows.get("n.1", {})
    check(ok7(r) and (r.get("checkedAgainst") or "").startswith(who), "R7-2b: the note's own quotation, in %s's copy, is found there (%s, %s)" % (who, st(rows), r.get("checkedAgainst")))
# R7-3. Exhibits. Detector: 'ex', 'exh', 'exs', 'exhibit(s)' as a word in any case (not 'ex parte', 'ex rel.');
# reader: one designation or a list, complete up to the next comma, parenthesis or sentence end. A held exhibit
# is not the declaration it is attached to, and an exhibit stated but not read matches only the same words.
DEC7 = "Declaration of Mara Reed, Alder v. Pine, No. 22-1 (D. Me. 2023), ECF No. 45"
EXA7 = [{"citation": DEC7 + ", Ex. A", "file": "d.txt"}]
out, rows = run_manifest(HQ1 + "[^1]: %s.\n" % DEC7, EXA7, {"d.txt": HOLDS})
check(rows.get("n.1", {}).get("status") == "no_source", "R7-3: the declaration is not its Exhibit A (%s)" % (st(rows),))
for tail in (", ex. B", ", Exhibit Thirteen", ", Exhibits A through C", ", exh. B", ", EX. B", ", Exh B", ", Ex B", ", Ex. A through C", ", Ex. A, B, and C",
             ", Ex. A–C", ", Exhibit A-1", " (ex. B)", ", Ex. Two"):
    out, rows = run_linked(HQ1 + "[^1]: %s%s.\n" % (DEC7, tail), EXA7, {"d.txt": HOLDS})
    check(rows.get("n.1", {}).get("status") == "no_source", "R7-3: '...%s' is not Exhibit A (%s)" % (tail, st(rows)))
for note in (DEC7 + ", Ex. A", DEC7 + ", Exhibit A", DEC7 + ", ex. A", DEC7 + ", EX. A", DEC7 + ", Ex. A, at 3", DEC7 + ", Ex. A at 3", "Ex. A to " + DEC7,
             "Exhibit A to the " + DEC7, DEC7 + " (Ex. A)"):
    out, rows = run_linked(HQ1 + "[^1]: %s.\n" % note, EXA7, {"d.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "R7-3: '%s' takes Exhibit A (%s)" % (note[-24:], st(rows)))
for note, want in ((DEC7 + ", Ex. A", False), (DEC7 + ", ex. B", False), (DEC7, True), (DEC7 + ", at 3", True)):
    out, rows = run_linked(HQ1 + "[^1]: %s.\n" % note, [{"citation": DEC7, "file": "d.txt"}], {"d.txt": HOLDS})
    check(ok7(rows.get("n.1", {})) == want, "R7-3: with only the declaration kept, '...%s' %s (%s)" % (note[-12:], "takes it" if want else "takes nothing", st(rows)))
# the same unread words on both sides are one element ('Exhibit Thirteen'; a title word 'Joint Exhibit List')
for note, held, want in ((DEC7 + ", Exhibit Thirteen", DEC7 + ", Exhibit Thirteen", True), (DEC7 + ", Exhibit Thirteen", DEC7 + ", Exhibit Fourteen", False),
                         (DEC7 + ", Ex. Thirteen", DEC7 + ", Exhibit Thirteen", True)):
    out, rows = run_linked(HQ1 + "[^1]: %s.\n" % note, [{"citation": held, "file": "d.txt"}], {"d.txt": HOLDS})
    check(ok7(rows.get("n.1", {})) == want, "R7-3: '%s' %s the copy kept as '%s' (%s)" % (note[-17:], "takes" if want else "does not take", held[-17:], st(rows)))
check(cmq.filed_exhibits(DEC7 + ", ex. B") == frozenset({"b"}) and cmq.filed_exhibits(DEC7 + ", Exs. A and B") == frozenset({"a", "b"})
      and cmq.filed_exhibits(DEC7) == frozenset() and cmq.filed_exhibits("Declaration, Ex parte Vale") == frozenset()
      and cmq.filed_exhibits("Declaration, United States ex rel. Vale v. Pine, No. 22-1") == frozenset(),
      "R7-3: exhibits read in any case and in lists; absent; 'ex parte' and 'ex rel.' are captions (%s)" % (cmq.filed_exhibits(DEC7 + ", ex. B"),))
for tail in (", Exhibit Thirteen", ", Exhibits A through C", ", Ex. A/B", ", Ex. A attached hereto"):
    got = cmq.filed_exhibits(DEC7 + tail)
    check(any(x.startswith("?") for x in got), "R7-3: '%s' is stated and unread (%s)" % (tail, sorted(got)))
check(cmq.filed_exhibits(DEC7 + ", Ex. A, B, and C") == frozenset({"a", "b", "c"}), "R7-3: 'Ex. A, B, and C' is read whole")
# R7-4. A party's paper by a name with an internal apostrophe, a hyphen, initials, 'd/b/a', or ', Inc.'
OP7 = [{"citation": "Alder v. Pine, 410 F.3d 10 (2005)", "file": "o.txt"}]
for t in ("O’Brien’s brief in Alder v. Pine, 410 F.3d 10 (2005)", "O'Brien's brief in Alder v. Pine, 410 F.3d 10 (2005)",
          "D’Angelo’s reply in Alder v. Pine, 410 F.3d 10 (2005)", "Smith-Jones’s brief in Alder v. Pine, 410 F.3d 10 (2005)",
          "J. R. O’Neil’s brief in Alder v. Pine, 410 F.3d 10 (2005)", "Harbor Co. d/b/a Tide’s brief in Alder v. Pine, 410 F.3d 10 (2005)",
          "Harbor, Inc.’s brief in Alder v. Pine, 410 F.3d 10 (2005)", "Maria de la Cruz’s brief in Alder v. Pine, 410 F.3d 10 (2005)",
          "O’Brien’s Reply Br. at 4, Alder v. Pine, 410 F.3d 10 (2005)"):
    check(cmq.is_filed(t), "R7-4: a filed paper: %s" % t)
    out, rows = run_linked(HQ1 + "[^1]: %s.\n" % t, OP7, {"o.txt": HOLDS})
    check(rows.get("n.1", {}).get("status") == "no_source", "R7-4: '%s' with only the opinion kept: no source (%s)" % (t[:34], st(rows)))
for t in ("Judge O’Brien’s opinion in Alder v. Pine, 410 F.3d 10, 12 (2005)", "O’Brien v. Pine, 410 F.3d 10, 12 (2005)"):
    out, rows = run_linked(HQ1 + "[^1]: %s.\n" % t, OP7 if "Alder" in t else [{"citation": "O'Brien v. Pine, 410 F.3d 10 (2005)", "file": "o.txt"}], {"o.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "R7-4: '%s' is still the opinion (%s)" % (t[:40], st(rows)))
# R7-5 (unusual). A marker is rendered only outside code once its containers (block quotes, list items) are
# taken off the line: checked with pandoc -f gfm 3.14
for label, hidden in (("code in a block quote", ">     code[^2]\n"), ("code in a nested block quote", "> >     code[^2]\n"),
                      ("code in a block quote in a list item", "- >     code[^2]\n"), ("code in a list item", "-     code[^2]\n"),
                      ("a fence in a block quote", "> ```\n> [^2]\n> ```\n")):
    memo7 = 'A "first words here."[^1]\n\n%s\nD "%s."[^i]\n\n[^1]: Alder v. Pine, 410 F.3d 10, 12 (2005).\n[^2]: Mora v. Beech, 412 F.3d 50, 52 (2006).\n[^i]: Id. at 12.\n' % (hidden, HW)
    out, rows = run_linked(memo7, AM7, {"a.txt": HOLDS_NOT, "b.txt": HOLDS})
    check(nok(rows.get("n.i", {})) and rows["n.i"].get("sources") == ["410 F.3d 10"], "R7-5: a marker in %s is not rendered; the Id. is Alder (%s)" % (label, st(rows, "n.i")))
for label, shown in (("a block quote's paragraph", "> quoted[^2]\n"), ("a tab after '>' (three columns: a paragraph)", ">\t code[^2]\n"),
                     ("a lazy continuation of a quoted paragraph", "> text\n>     code[^2]\n"), ("a lazy line after a quote", "> text\n    lazy[^2]\n")):
    memo7 = 'A "first words here."[^1]\n\n%s\nD "%s."[^i]\n\n[^1]: Alder v. Pine, 410 F.3d 10, 12 (2005).\n[^2]: Mora v. Beech, 412 F.3d 50, 52 (2006).\n[^i]: Id. at 12.\n' % (shown, HW)
    out, rows = run_linked(memo7, AM7, {"a.txt": HOLDS_NOT, "b.txt": HOLDS})
    check(ok7(rows.get("n.i", {})) and rows["n.i"].get("sources") == ["412 F.3d 50"], "R7-5: a marker in %s is rendered; the Id. is Mora (%s)" % (label, st(rows, "n.i")))
for case, want in (("A[^1]\n\n>     code[^2]\n\n> > text\n>\n> >     code[^3]\n\n> text\n>     lazy[^4]\n\n-     code[^5]\n\nB[^6]\n", ["1", "4", "6"]),
                   ("- item[^1]\n\n      code[^2]\n\n1. item[^3]\n\n      para[^4]\n\n- a\n\n  - sub\n\n        code[^5]\n\nB[^6]\n", ["1", "3", "4", "6"]),
                   ("A[^1]\n\n> ~~~\n> [^2]\n\n> text\n    lazy[^3]\n\n> quote\n>\n>     code[^4]\n", ["1", "3"]),
                   ("A[^1]\n\n> text\nlazy\n>     more[^2]\n\n>     code\n    more[^3]\n\n> text\n> >     code[^4]\n\nB[^5]\n", ["1", "2", "5"])):
    check(cmq.rendered_refs(case) == want, "R7-5: rendered_refs takes container prefixes off before reading indentation, as Pandoc does (%s)" % (cmq.rendered_refs(case),))
# R7-6 (unusual). Docket entries. Detector: 'ECF', 'Dkt', 'Doc', 'D.E.', 'Docket', 'Document' in any case, or '#'
# before a number; reader: the entry list, complete up to the next comma, parenthesis or sentence end
for e in ("Dkt. No. 21.2", "ECF Nos. 21 and [22]", "ECF No. 21.2", "ECF No. 21(2)", "ECF No. 21 through 23", "Dkt 21/2", "Doc. 21 att. 2",
          "ECF No. 21 et seq", "ecf no. 22", "DKT. 22"):
    out, rows = run_linked(HQ1 + "[^1]: Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), %s.\n" % e, [{"citation": MD, "file": "m.txt"}], {"m.txt": HOLDS})
    check(rows.get("n.1", {}).get("status") == "no_source", "R7-6: '%s' is not entry 21 (%s)" % (e, st(rows)))
for e in ("ECF No. 21", "ecf no. 21", "Dkt. 21", "DKT. No. 21", "ECF No. 21, at 3", "ECF No. 21 at 3", "ECF No. 21, PageID.345", "ECF No. 21. The motion was denied",
          "ECF No. 21 at 3. The court, however, denied it"):
    out, rows = run_linked(HQ1 + "[^1]: Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), %s.\n" % e, [{"citation": MD, "file": "m.txt"}], {"m.txt": HOLDS})
    check(ok7(rows.get("n.1", {})), "R7-6: '%s' is entry 21 (%s)" % (e, st(rows)))
# a held attachment ('ECF No. 21-1') is not the paper a note cites with no entry; the main entry still is
for held, want in (("Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21-1", False),
                   ("Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21", True)):
    out, rows = run_linked(HQ1 + "[^1]: Mot. to Dismiss at 7, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023).\n", [{"citation": held, "file": "m.txt"}], {"m.txt": HOLDS})
    check(ok7(rows.get("n.1", {})) == want, "R7-6: a note with no entry %s the copy kept as '%s' (%s)" % ("takes" if want else "does not take", held[-12:], st(rows)))
check(cmq.docket_entries(MD) == frozenset({"21"}) and cmq.docket_entries("Motion, Alder v. Vale, ecf no. 21") == frozenset({"21"})
      and cmq.docket_entries("Motion, Alder v. Vale, No. 22-1 (D. Me. 2023)") == frozenset(),
      "R7-6: entries read in any case; absent")
for e in ("Dkt. No. 21.2", "ECF Nos. 21 and [22]", "Doc. 21 att. 2", "ECF No. 21, attach. 2"):
    got = cmq.docket_entries("Motion, Alder v. Vale, " + e)
    check(any(x.startswith("?") for x in got), "R7-6: '%s' is stated and unread (%s)" % (e, sorted(got)))
# Scale: the readers are linear (backtracking whitespace, a suffix copied per title word, before)


def _t_tok(fn, s):
    best = None
    for _ in range(3):
        a = _time.perf_counter()
        fn(s)
        best = min(best or 9e9, _time.perf_counter() - a)
    return best


for label, fn, unit, n1, n4 in (("'Dkt. #' and spaces", cmq.entry_tokens, lambda n: "Dkt. #" + " " * n + "pending", 800, 3200),
                                ("'Document says' repeated", cmq.entry_tokens, lambda n: "Document says " * n, 8000, 32000),
                                ("'Exhibit Says' repeated", cmq.exhibit_tokens, lambda n: "Exhibit Says " * n, 8000, 32000),
                                ("'ECF No. 1 Ex. A' repeated", cmq.entry_tokens, lambda n: "ECF No. 1 Ex. A " * n, 2000, 8000),
                                ("'Ex. 1 to' repeated", cmq.exhibit_tokens, lambda n: "Ex. 1 to " * n, 2000, 8000),
                                ("a long possessive", lambda s: cmq.NAMED_PAPER.match(s), lambda n: "O’Brien " * n + "x", 2000, 8000)):
    _a, _b = _t_tok(fn, unit(n1)), _t_tok(fn, unit(n4))
    check(_b < 6 * _a + 0.02, "C: %s: %d take %.1f ms, %d take %.1f ms (linear)" % (label, n4, _b * 1000, n1, _a * 1000))

print("Ordinary footnote forms against their own held sources: every one still checked")
# The risk of a round of refusals is refusing too much. Each form here is one a model writes for a lawyer;
# the words quoted are only in the form's own source (t.txt), so each must be verbatim against it.
FERN_E = {"citation": "Fern v. Pines, 411 F.3d 40 (1st Cir. 2005)", "file": "t.txt"}
ARB_E = {"citation": "Lena Arbor, River Rights, 12 Harbor L. Rev. 100 (2001)", "file": "t.txt"}
GD_C = "Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)"
GB = {"citation": "Harbor Commission, Guidance Bulletin (Jan. 2, 2023)", "url": "https://harbor.example/bulletin", "file": "t.txt"}
CH = {"citation": "Avery Cole & Robin Hart, Synthetic Title of the Article, 12 Example L. Rev. 100 (1990)", "file": "t.txt"}
ORDINARY = [
    ("case, roman, pin", ["Fern v. Pines, 411 F.3d 40, 42 (1st Cir. 2005)."], 1, [FERN_E]),
    ("case, italic, pin", ["*Fern v. Pines*, 411 F.3d 40, 42 (1st Cir. 2005)."], 1, [FERN_E]),
    ("case after a signal", ["*See* *Fern v. Pines*, 411 F.3d 40, 42 (1st Cir. 2005)."], 1, [FERN_E]),
    ("case, parallel cites, held with both", ["*Alpha v. Beta*, 501 U.S. 11, 15, 111 S. Ct. 20, 24 (1991)."], 1, [{"citation": "Alpha v. Beta, 501 U.S. 11, 111 S. Ct. 20 (1991)", "file": "t.txt"}]),
    ("case, parallel cites, held with U.S. only", ["*Alpha v. Beta*, 501 U.S. 11, 15, 111 S. Ct. 20, 24 (1991)."], 1, [{"citation": "Alpha v. Beta, 501 U.S. 11 (1991)", "file": "t.txt"}]),
    ("case, S. Ct. cite only, held with both", ["*Alpha v. Beta*, 111 S. Ct. 20, 24 (1991)."], 1, [{"citation": "Alpha v. Beta, 501 U.S. 11, 111 S. Ct. 20 (1991)", "file": "t.txt"}]),
    ("short form after full", ["*Fern v. Pines*, 411 F.3d 40, 42 (1st Cir. 2005).", "*Fern*, 411 F.3d at 43."], 2, [FERN_E]),
    ("Id. at pin", ["*Fern v. Pines*, 411 F.3d 40, 42 (1st Cir. 2005).", "*Id.* at 44."], 2, [FERN_E]),
    ("Id. alone", ["*Fern v. Pines*, 411 F.3d 40, 42 (1st Cir. 2005).", "*Id.*"], 2, [FERN_E]),
    ("district court, held with later history", ["*Pine v. Oak*, 300 F. Supp. 3d 10, 12 (D. Me. 2018)."], 1,
     [{"citation": "Pine v. Oak, 300 F. Supp. 3d 10 (D. Me. 2018), aff'd, 920 F.3d 5 (1st Cir. 2019)", "file": "t.txt"}]),
    ("district court, note gives later history", ["*Pine v. Oak*, 300 F. Supp. 3d 10, 12 (D. Me. 2018), *aff'd*, 920 F.3d 5 (1st Cir. 2019)."], 1,
     [{"citation": "Pine v. Oak, 300 F. Supp. 3d 10 (D. Me. 2018)", "file": "t.txt"}]),
    ("case quoting another", ["*Fern v. Pines*, 411 F.3d 40, 42 (1st Cir. 2005) (quoting *Rill v. Vane*, 500 U.S. 80, 82 (2007))."], 1, [FERN_E]),
    ("caption with a corporate suffix", ["*Harbor Co., Inc. v. Tide Corp.*, 411 F.3d 70, 72 (1st Cir. 2005)."], 1, [{"citation": "Harbor Co., Inc. v. Tide Corp., 411 F.3d 70 (1st Cir. 2005)", "file": "t.txt"}]),
    ("In re caption", ["*In re Lark*, 411 F.3d 90, 92 (1st Cir. 2005)."], 1, [{"citation": "In re Lark, 411 F.3d 90 (1st Cir. 2005)", "file": "t.txt"}]),
    ("OLC opinion", ["*Constitutionality of Harbor Rules*, 25 Op. O.L.C. 1, 5 (2001)."], 1, [{"citation": "Constitutionality of Harbor Rules, 25 Op. O.L.C. 1 (2001)", "file": "t.txt"}]),
    ("statute with its address", ["42 U.S.C. § 1983 (2018), https://www.law.cornell.edu/uscode/text/42/1983."], 1,
     [{"citation": "42 U.S.C. § 1983", "url": "https://www.law.cornell.edu/uscode/text/42/1983", "file": "t.txt"}]),
    ("statute linked", ["[42 U.S.C. § 1983](https://www.law.cornell.edu/uscode/text/42/1983) (2018)."], 1,
     [{"citation": "42 U.S.C. § 1983", "url": "https://www.law.cornell.edu/uscode/text/42/1983", "file": "t.txt"}]),
    ("article, italic title", ["Lena Arbor, *River Rights*, 12 Harbor L. Rev. 100, 105 (2001)."], 1, [ARB_E]),
    ("article, roman title", ["Lena Arbor, River Rights, 12 Harbor L. Rev. 100, 105 (2001)."], 1, [ARB_E]),
    ("article, held with italics", ["Lena Arbor, *River Rights*, 12 Harbor L. Rev. 100, 105 (2001)."], 1, [{"citation": "Lena Arbor, *River Rights*, 12 Harbor L. Rev. 100 (2001)", "file": "t.txt"}]),
    ("article, two authors", ["Avery Cole & Robin Hart, *Synthetic Title of the Article*, 12 Example L. Rev. 100, 104 (1990)."], 1, [CH]),
    ("article, three authors", ["Avery Cole, Robin Hart & Lee Park, *Tidal Law*, 30 Sample L.J. 200, 205 (1995)."], 1,
     [{"citation": "Avery Cole, Robin Hart & Lee Park, Tidal Law, 30 Sample L.J. 200 (1995)", "file": "t.txt"}]),
    ("article, commas in the title", ["Avery Cole, *Harbors, Bells, and Tides*, 12 Harbor L. Rev. 100, 105 (2001)."], 1, [dict(BL[0], file="t.txt")]),
    ("article, roman title with commas", ["Avery Cole, Harbors, Bells, and Tides, 12 Harbor L. Rev. 100, 105 (2001)."], 1, [dict(BL[0], file="t.txt")]),
    ("article, a case name in italics inside the title", ["Lena Arbor, *Fern v. Pines* Revisited, 12 Harbor L. Rev. 100, 105 (2001)."], 1,
     [{"citation": "Lena Arbor, Fern v. Pines Revisited, 12 Harbor L. Rev. 100 (2001)", "file": "t.txt"}]),
    ("article, author with Jr.", ["Avery B. Cole, Jr., *Harbors, Bells, and Tides*, 12 Harbor L. Rev. 100, 105 (2001)."], 1,
     [{"citation": "Avery B. Cole, Jr., Harbors, Bells, and Tides, 12 Harbor L. Rev. 100 (2001)", "file": "t.txt"}]),
    ("article, subtitle", ["Lena Arbor, *River Rights: A Reply*, 12 Harbor L. Rev. 100, 105 (2001)."], 1, [{"citation": "Lena Arbor, River Rights: A Reply, 12 Harbor L. Rev. 100 (2001)", "file": "t.txt"}]),
    ("article, held by title only", ["Lena Arbor, *River Rights*, 12 Harbor L. Rev. 100, 105 (2001)."], 1, [{"citation": "River Rights, 12 Harbor L. Rev. 100 (2001)", "file": "t.txt"}]),
    ("article, address after it", ["Lena Arbor, *River Rights*, 12 Harbor L. Rev. 100, 105 (2001), https://harbor.example/arbor."], 1, [dict(ARB_E, url="https://harbor.example/arbor")]),
    ("article, short form by author", ["Lena Arbor, *River Rights*, 12 Harbor L. Rev. 100, 105 (2001).", "Arbor, 12 Harbor L. Rev. 100, at 106."], 2, [ARB_E]),
    ("article, short form by two authors", ["Avery Cole & Robin Hart, *Synthetic Title of the Article*, 12 Example L. Rev. 100, 104 (1990).", "Cole & Hart, 12 Example L. Rev. 100, at 105."], 2, [CH]),
    ("article, supra", ["Lena Arbor, *River Rights*, 12 Harbor L. Rev. 100, 105 (2001).", "Arbor, *supra* note 1, at 106."], 2, [ARB_E]),
    ("article in a second part after see also", ["*See* *Fern v. Pines*, 411 F.3d 40, 42 (1st Cir. 2005); *see also* Lena Arbor, *River Rights*, 12 Harbor L. Rev. 100, 105 (2001)."], 1,
     [dict(FERN_E, file="o1.txt"), ARB_E]),
    ("book with its address", ["Lena Arbor, *The Law of River Records* 45 (2d ed. 2001), https://books.example/arbor."], 1,
     [{"citation": "Lena Arbor, The Law of River Records (2d ed. 2001)", "url": "https://books.example/arbor", "file": "t.txt"}]),
    ("Federal Register notice", ["*Harbor Tidal Notice*, 88 Fed. Reg. 7711, 7712 (Jan. 3, 2023)."], 1, [dict(TN[0], file="t.txt")]),
    ("Federal Register notice, roman", ["Harbor Tidal Notice, 88 Fed. Reg. 7711, 7712 (Jan. 3, 2023)."], 1, [dict(TN[0], file="t.txt")]),
    ("Federal Register notice, agency first", ["Harbor Comm'n, *Harbor Tidal Notice*, 88 Fed. Reg. 7711, 7712 (Jan. 3, 2023)."], 1, [dict(TN[0], file="t.txt")]),
    ("Federal Register notice, agency first, roman", ["Harbor Comm'n, Harbor Tidal Notice, 88 Fed. Reg. 7711, 7712 (Jan. 3, 2023)."], 1,
     [{"citation": "Harbor Commission, Harbor Tidal Notice, 88 Fed. Reg. 7711 (Jan. 3, 2023)", "file": "t.txt"}]),
    ("brief, full", ["Brief for Respondent at 12, *Fern v. Pines*, No. 04-1234 (1st Cir. 2004)."], 1, [{"citation": "Brief for Respondent, Fern v. Pines, No. 04-1234 (1st Cir. 2004)", "file": "t.txt"}]),
    ("brief, abbreviated", ["Br. for Resp't at 12, *Fern v. Pines*, No. 04-1234 (1st Cir. 2004)."], 1, [{"citation": "Brief for the Respondent, Fern v. Pines, No. 04-1234 (1st Cir. 2004)", "file": "t.txt"}]),
    ("brief, Supreme Court", ["Brief for Petitioner at 20, *Gamma v. Delta*, 603 U.S. 593 (2024) (No. 23-939)."], 1, [{"citation": "Brief for Petitioner, " + GD_C, "file": "t.txt"}]),
    ("brief after an italic signal", ["*See* Br. for Resp't at 12, Gamma v. Delta, 603 U.S. 593 (2024) (No. 23-939)."], 1, [{"citation": "Brief for Respondent at 12, " + GD_C, "file": "t.txt"}]),
    ("brief named in its case", ["Brief of Appellee in *Fern v. Pines*, No. 04-1234 (1st Cir. 2004)."], 1, [{"citation": "Brief of Appellee, Fern v. Pines, No. 04-1234 (1st Cir. 2004)", "file": "t.txt"}]),
    ("possessive brief named in its case", ["Appellee's Brief in *Fern v. Pines*, No. 04-1234 (1st Cir. 2004)."], 1, [{"citation": "Appellee's Brief, Fern v. Pines, No. 04-1234 (1st Cir. 2004)", "file": "t.txt"}]),
    ("oral argument transcript", ["Tr. of Oral Arg. 30, *Gamma v. Delta*, 603 U.S. 593 (2024) (No. 23-939)."], 1, [{"citation": "Transcript of Oral Argument, " + GD_C, "file": "t.txt"}]),
    ("district court order", ["Order at 3, *Tau v. Upsilon*, No. 1:23-cv-1234 (S.D.N.Y. Mar. 1, 2024)."], 1, [{"citation": "Order, Tau v. Upsilon, No. 1:23-cv-1234 (S.D.N.Y. Mar. 1, 2024)", "file": "t.txt"}]),
    ("letter with its date", ["Letter from Sen. Rho to Att'y Gen. Sigma at 2 (Mar. 9, 2022)."], 1, [{"citation": "Letter from Sen. Rho to Att'y Gen. Sigma (Mar. 9, 2022)", "file": "t.txt"}]),
    ("web page, address after it", ["Harbor Commission, *Guidance Bulletin* (Jan. 2, 2023), https://harbor.example/bulletin."], 1, [GB]),
    ("web page, link on the title", ["Harbor Commission, [*Guidance Bulletin*](https://harbor.example/bulletin) (Jan. 2, 2023)."], 1, [GB]),
    ("web page, address with a trailing slash", ["Harbor Commission, *Guidance Bulletin* (Jan. 2, 2023), https://harbor.example/bulletin/."], 1, [GB]),
    ("web page, hereinafter short name", ["Harbor Commission, *Guidance Bulletin* (Jan. 2, 2023) [hereinafter Harbor Bulletin], https://harbor.example/bulletin.", "Harbor Bulletin at 3."], 2, [GB]),
    # (fifth review) the forms the review used, each against its own copy
    ("motion with its ECF entry after the court", ["Mot. to Dismiss at 7, *Alder v. Vale*, No. 1:22-cv-00008 (D. Me. 2023), ECF No. 21."], 1,
     [{"citation": "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-00008 (D. Me. 2023), ECF No. 21", "file": "t.txt"}]),
    ("motion with Dkt. for a copy kept with ECF No.", ["Mot. to Dismiss at 7, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023), Dkt. 21."], 1,
     [{"citation": "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-00008 (D. Me. 2023), ECF No. 21", "file": "t.txt"}]),
    ("order with no entry for a copy kept with one", ["Order at 3, *Tau v. Upsilon*, No. 1:23-cv-1234 (S.D.N.Y. Mar. 1, 2024)."], 1,
     [{"citation": "Order, Tau v. Upsilon, No. 1:23-cv-1234 (S.D.N.Y. Mar. 1, 2024), ECF No. 45", "file": "t.txt"}]),
    ("abbreviated possessive brief named in its case", ["Pet'r's Br. in *Alder v. Vale*, No. 04-1234 (1st Cir. 2004)."], 1,
     [{"citation": "Petitioner's Brief, Alder v. Vale, No. 04-1234 (1st Cir. 2004)", "file": "t.txt"}]),
    ("abbreviated possessive brief with a pin", ["Def.'s Br. at 5, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023)."], 1,
     [{"citation": "Defendant's Brief, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023)", "file": "t.txt"}]),
    ("abbreviated possessive motion", ["Pl.'s Mot. for Summ. J. at 4, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023)."], 1,
     [{"citation": "Plaintiff's Motion for Summary Judgment, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023)", "file": "t.txt"}]),
    ("certiorari petition, short name", ["Cert. Pet. at 10, *Alder v. Vale*, No. 22-45 (9th Cir. 2024)."], 1,
     [{"citation": "Petition for a Writ of Certiorari, Alder v. Vale, No. 22-45 (9th Cir. 2024)", "file": "t.txt"}]),
    ("article, roman word before an italic case name", ["Lena Vale, After *Alder v. Vale*, 17 Harbor L. Rev. 42, 44 (2020)."], 1,
     [{"citation": "Lena Vale, After Alder v. Vale, 17 Harbor L. Rev. 42 (2020)", "file": "t.txt"}]),
    ("Federal Register rule whose title opens with its kind", ["Final Rule, Harbor Fees, 88 Fed. Reg. 100, 102 (Jan. 3, 2023)."], 1,
     [{"citation": "Final Rule, Harbor Fees, 88 Fed. Reg. 100 (Jan. 3, 2023)", "file": "t.txt"}]),
    ("case quoting a linked manual", ["*Vale v. Alder*, 411 F.3d 40, 42 (9th Cir. 2005) (quoting [Harbor Manual](https://www.law.cornell.edu/harbor-manual))."], 1,
     [{"citation": "Vale v. Alder, 411 F.3d 40 (9th Cir. 2005)", "file": "t.txt"}, {"citation": "Harbor Manual", "url": "https://www.law.cornell.edu/harbor-manual", "file": "o1.txt"}]),
    # (sixth review) the forms the review used, each against its own copy
    ("motion at two entries", ["Mot. to Dismiss at 7, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023), ECF Nos. 45 and 46."], 1,
     [{"citation": "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF Nos. 45, 46", "file": "t.txt"}]),
    ("motion with 'Dkt. #'", ["Mot. to Dismiss at 7, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023), Dkt. #21."], 1,
     [{"citation": "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21", "file": "t.txt"}]),
    ("attachment with an en dash", ["Mot. to Dismiss at 7, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21–2."], 1,
     [{"citation": "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21-2", "file": "t.txt"}]),
    ("exhibit after the entry", ["Decl. of Reed, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, Ex. A."], 1,
     [{"citation": "Declaration of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, Ex. A", "file": "t.txt"}]),
    ("named party's reply brief", ["Alder’s Reply Br. in *Alder v. Vale*, No. 04-1234 (1st Cir. 2004)."], 1,
     [{"citation": "Alder's Reply Brief, Alder v. Vale, No. 04-1234 (1st Cir. 2004)", "file": "t.txt"}]),
    ("entry after a citing parenthetical", ["Mot. to Dismiss at 7, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023) (citing *Moss v. Reed*, 420 F.3d 11 (2006)), ECF No. 21."], 1,
     [{"citation": "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21", "file": "t.txt"}]),
    ("entry in the title for a copy kept with it after the court", ["Motion to Dismiss (ECF No. 45), *Alder v. Vale*, No. 22-1 (D. Me. 2023)."], 1,
     [{"citation": "Motion to Dismiss, Alder v. Vale, No. 22-1 (D. Me. 2023), ECF No. 45", "file": "t.txt"}]),
    ("article by an institution, cited by title", ["*Tidal Rights*, 17 Harbor L. Rev. 42, 44 (2020)."], 1,
     [{"citation": "Harbor Policy Institute, Tidal Rights, 17 Harbor L. Rev. 42 (2020)", "file": "t.txt"}]),
    ("Id. after a case cited a second time", ["*Fern v. Pines*, 411 F.3d 40, 42 (1st Cir. 2005).", "*Rill v. Vane*, 500 U.S. 80, 82 (2007).", "*Fern*, 411 F.3d at 43.", "*Id.* at 44."], 4,
     [FERN_E, {"citation": "Rill v. Vane, 500 U.S. 80 (2007)", "file": "o1.txt"}]),
    ("case with its affirmance linked", ["*Pine v. Oak*, 300 F. Supp. 3d 10, 12 (D. Me. 2018), *aff'd*, [920 F.3d 5](https://www.govinfo.gov/pine-appeal) (1st Cir. 2019)."], 1,
     [{"citation": "Pine v. Oak, 300 F. Supp. 3d 10 (D. Me. 2018)", "file": "t.txt"}]),
    # (seventh review) the forms the review used, each against its own copy
    ("case with its affirmance, both held", ["*Vale v. Alder*, 411 F.3d 40, 42 (2005), *aff’d*, [*Moss v. Reed*, 503 U.S. 70](https://www.govinfo.gov/moss) (2007)."], 1,
     [{"citation": "Vale v. Alder, 411 F.3d 40 (2005)", "file": "t.txt"}, {"citation": "Moss v. Reed, 503 U.S. 70 (2007)", "file": "o1.txt"}]),
    ("Id. after a case quoting another, both held", ["*Alder v. Pine*, 410 F.3d 10, 12 (2005) (quoting *Mora v. Beech*, 412 F.3d 50, 52 (2006)).", "*Id.* at 13."], 2,
     [{"citation": "Alder v. Pine, 410 F.3d 10 (2005)", "file": "t.txt"}, {"citation": "Mora v. Beech, 412 F.3d 50 (2006)", "file": "o1.txt"}]),
    ("Id. after parallel cites", ["*Alpha v. Beta*, 501 U.S. 11, 15, 111 S. Ct. 20, 24 (1991).", "*Id.* at 16."], 2,
     [{"citation": "Alpha v. Beta, 501 U.S. 11, 111 S. Ct. 20 (1991)", "file": "t.txt"}]),
    ("declaration with its entry", ["Decl. of Mara Reed ¶ 4, *Alder v. Pine*, No. 22-1 (D. Me. 2023), ECF No. 45."], 1,
     [{"citation": "Declaration of Mara Reed, Alder v. Pine, No. 22-1 (D. Me. 2023), ECF No. 45", "file": "t.txt"}]),
    ("exhibit in lower case", ["Decl. of Reed, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, ex. A."], 1,
     [{"citation": "Declaration of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, Ex. A", "file": "t.txt"}]),
    ("exhibit by number, spelled 'Exhibit'", ["Decl. of Reed, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, Exhibit 13, at 2."], 1,
     [{"citation": "Declaration of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, Ex. 13", "file": "t.txt"}]),
    ("exhibit to a declaration", ["Ex. B to Decl. of Reed, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45."], 1,
     [{"citation": "Declaration of Reed, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 45, Ex. B", "file": "t.txt"}]),
    ("entry in lower case", ["Mot. to Dismiss at 7, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023), ecf no. 21."], 1,
     [{"citation": "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21", "file": "t.txt"}]),
    ("entry with a PageID", ["Mot. to Dismiss at 7, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21, PageID.345."], 1,
     [{"citation": "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21", "file": "t.txt"}]),
    ("entry and a sentence after it", ["Mot. to Dismiss at 7, *Alder v. Vale*, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21. The motion was denied."], 1,
     [{"citation": "Motion to Dismiss, Alder v. Vale, No. 1:22-cv-8 (D. Me. 2023), ECF No. 21", "file": "t.txt"}]),
    ("brief by a party whose name holds an apostrophe", ["O’Brien’s Br. in *Alder v. Pine*, No. 04-1234 (1st Cir. 2004)."], 1,
     [{"citation": "O'Brien's Brief, Alder v. Pine, No. 04-1234 (1st Cir. 2004)", "file": "t.txt"}]),
    ("brief by a corporate party", ["Harbor, Inc.’s Br. at 4, *Alder v. Pine*, No. 04-1234 (1st Cir. 2004)."], 1,
     [{"citation": "Harbor, Inc.'s Brief, Alder v. Pine, No. 04-1234 (1st Cir. 2004)", "file": "t.txt"}]),
    ("title with 'Exhibit' as a word", ["Joint Exhibit List at 2, *Alder v. Vale*, No. 22-1 (D. Me. 2023)."], 1,
     [{"citation": "Joint Exhibit List, Alder v. Vale, No. 22-1 (D. Me. 2023)", "file": "t.txt"}]),
]


def ordinary_memo(notes, target):
    body = " ".join('S%d "%s."[^%d]' % (i, HW if i == target else "unrelated filler words here", i) for i in range(1, len(notes) + 1))
    return body + "\n\n" + "".join("[^%d]: %s\n" % (i + 1, n) for i, n in enumerate(notes))


checked = 0
for label, notes_, target, ents in ORDINARY:
    texts, ents2 = {}, []
    for i, e in enumerate(ents):
        e = dict(e, file=e["file"] if e["file"] == "t.txt" else "o%d.txt" % i)
        texts[e["file"]] = HOLDS if e["file"] == "t.txt" else HOLDS_NOT
        ents2.append(e)
    out, rows = run_linked(ordinary_memo(notes_, target), ents2, texts)
    r = rows.get("n.%d" % target, {})
    good = ok7(r) and "t.txt" in (r.get("checkedAgainst") or "")
    checked += good
    check(good, "ordinary: %s (%s)" % (label, st(rows, "n.%d" % target)))
check(checked == len(ORDINARY) and len(ORDINARY) >= 25, "ordinary: %d of %d forms checked against their own source" % (checked, len(ORDINARY)))

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

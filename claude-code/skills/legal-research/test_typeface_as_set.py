#!/usr/bin/env python3
"""Offline checks for typeface_as_set.py and the JavaScript block the proofread and cite-check
workflows share (1.6.55: typeface findings show the passage as the draft sets it).

  * the script finds a find string in the marked-up copy (fulltext_fmt.txt) on the line its
    location names, else anywhere, and gives the passage with its tags in one canonical form; a
    passage that is absent, set two ways, on a line whose tags do not balance, or holding a
    label bracket gets no as_set;
  * the Markdown follows the convention (italic letters as emphasis, italic punctuation and
    small caps and all caps as labels), and on a seeded corpus of random tagged text: reading
    the Markdown back gives the text exactly, no character of the text can start formatting
    (every one of \\ ` * _ [ ] < > & | ~ $ ^ # is escaped), nothing is left that smart
    punctuation would redraw (a straight quote, a run of two hyphens or of three full stops;
    1.6.56), and every emphasis delimiter opens before and closes after a letter or digit, so
    CommonMark renders it;
  * the command line: --items in hexadecimal and --items-file give the same output; bad input
    exits 2 with a JSON error; the script runs in Python's isolated mode;
  * the JavaScript block is the same in both workflows, renders and checks exactly as the
    script does on the same corpus, builds command lines that carry the items in hexadecimal
    only, accepts a result only when its checksum, tags and text all check, and puts the
    renderings and the key into a report.
The JavaScript part is skipped without node.
"""
from __future__ import annotations

import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import typeface_as_set as T  # noqa: E402

SCRIPT = HERE / "typeface_as_set.py"
WORKFLOWS = [HERE.parent / "proofread" / "proofread.workflow.js", HERE.parent / "cite-check" / "cite-check.workflow.js"]
BEGIN = "// ---- typeface as set: shared block (begin)"
END = "// ---- typeface as set: shared block (end)"

fails = 0


def check(cond, msg, detail=""):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg + ("" if cond or not detail else " -- %s" % (detail,)))
    if not cond:
        fails += 1


FMT = "\n\n".join([
    "[¶0] The Court in <i>Smith v. Jones</i> said so.[FN#1]",
    "## (displays ALL CAPS) <caps>Introduction</caps>",
    "[¶2] Plain words, then <i>Smith v. Jones</i> again.",
    "",
    "===== FOOTNOTES =====",
    "[n.1] <i>See</i> <i>Smith v. Jones,</i> 1 U.S. 1, 5 (1800); <i>Id</i>. at 6; Jane Roe, <sc>Harv. L. Rev.</sc> 3.",
    "[n.2] <i>Doe v. Roe</i><i>,</i> 2 U.S. 2; <i><sc>Mixed Caps</sc></i> and <i> spaced </i> x<i>,</i>y and <i>(Ann</i>",
    "[n.3] See Smith v. Jones, 1 U.S. 1 (roman here).",
    "[n.4] A broken <i>tag line",
    "[n.5] Odd \u27e8bracket\u27e9 text <i>here</i>.",
    "[First-page header, section 1, paragraph 1, segment 1] <i>Header Words</i>",
])
LINES = T.fmt_lines(FMT)


def loc(location, find):
    return T.locate(LINES, location, find)


print("finding the passage in the marked-up copy")
check(loc("n.1", "See Smith v. Jones, 1 U.S. 1") == ("ok", "<i>See</i> <i>Smith v. Jones,</i> 1 U.S. 1"),
      "a passage on its own line, tags clipped to the passage", loc("n.1", "See Smith v. Jones, 1 U.S. 1"))
check(loc("n.1", "Jones, 1") == ("ok", "<i>Jones,</i> 1"), "a passage that starts inside an italic run reopens its tag")
check(loc("n.3", "Smith v. Jones, 1 U.S. 1") == ("ok", "Smith v. Jones, 1 U.S. 1"),
      "the line the location names wins over the same words set otherwise elsewhere")
check(loc("n.9", "Smith v. Jones, 1 U.S. 1")[0] == "ambiguous",
      "with no such line, words set two ways in the draft are refused")
check(loc("¶7", "in Smith v. Jones") == ("ok", "in <i>Smith v. Jones</i>"),
      "with no such line, words set one way wherever they stand are accepted")
check(loc("¶7", "Smith v. Jones")[0] == "ambiguous",
      "the same words italic in the body and roman in a note are refused")
check(loc("n.3", "Header Words") == ("not-found", None),
      "a location that exists but does not hold the words: nothing, never another occurrence elsewhere (review 2026-12-25)")
check(loc("¶7", "Plain words") == ("ok", "Plain words"),
      "with no such line, words that stand exactly once in the draft are accepted")
TWICE = T.fmt_lines("[n.1] <i>Same words</i> here\n\n[n.2] and <i>Same words</i> there")
check(T.locate(TWICE, "n.9", "Same words")[0] == "ambiguous",
      "with no such line, words that stand more than once are refused, even when set alike")
check(T.locate(TWICE, "n.2", "Same words") == ("ok", "<i>Same words</i>"), "on the named line they are found")
check(loc("¶1", "Introduction") == ("ok", "<caps>Introduction</caps>"), "a heading line (no label) is found, its display note left out")
check(loc("First-page header, section 1, paragraph 1, segment 1", "Header Words") == ("ok", "<i>Header Words</i>"), "a header label")
check(loc("n.1", "absent words")[0] == "not-found", "absent words: not-found")
check(loc("n.4", "A broken tag line")[0] == "unreadable", "a line whose tags do not balance: unreadable")
check(loc("n.1", "")[0] == "not-found", "an empty find string: not-found")
check(T.strip_tags("<i>a</i>b<sc>c</sc>") == "abc", "strip_tags")
check(T.parse("<i>a</i><i>b</i>") == [("ab", frozenset({"i"}))], "adjacent stretches set alike are merged")
check(T.parse("<i>a") is None and T.parse("a</i>") is None and T.parse("<i><i>a</i></i>") is None, "unbalanced tags: None")
check(T.canonical(T.parse("<sc><i>x</i></sc>")) == "<i><sc>x</sc></i>", "canonical order i, sc, caps")

print("the Markdown convention")
R = lambda tagged: T.render_markdown(T.parse(tagged))  # noqa: E731
check(R("<i>See</i> <i>Smith v. Jones,</i> 1 U.S. 1") == "*See* *Smith v. Jones*\u27e8italic: ,\u27e9 1 U.S. 1",
      "italic words as emphasis, the italic comma labelled", R("<i>See</i> <i>Smith v. Jones,</i> 1 U.S. 1"))
check(R("<i>Id</i>. at 6") == "*Id*. at 6", "a roman period after italic words stays outside")
check(R("x<i>,</i>y") == "x\u27e8italic: ,\u27e9y", "italic punctuation alone: a label")
check(R("<i>(Ann</i>") == "\u27e8italic: (\u27e9*Ann*", "leading italic punctuation: a label")
check(R("a<i> spaced </i>b") == "a *spaced* b", "white space at the ends of a stretch goes outside the mark")
check(R("<i>   </i>") == "   ", "a stretch of white space only is shown plain")
check(R("<sc>Harv. L. Rev.</sc>") == "\u27e8small caps: Harv. L. Rev.\u27e9", "small caps: a label, letters as typed")
check(R("<caps>Intro</caps>") == "\u27e8all caps: Intro\u27e9", "all caps: a label, letters as typed")
check(R("<sc><caps>X</caps></sc>") == "\u27e8small caps, all caps: X\u27e9", "both: one label naming both")
check(R("<i><sc>Mixed Caps</sc></i>") == "\u27e8small caps: *Mixed Caps*\u27e9", "italic small caps: emphasis inside the label")
check(R("*a* _b_ [c](d) <e> &amp; |f| $g ^h #i ~j~ `k` \\l") ==
      "\\*a\\* \\_b\\_ \\[c\\](d) \\<e\\> \\&amp; \\|f\\| \\$g \\^h \\#i \\~j\\~ \\`k\\` \\\\l",
      "every Markdown and HTML character of the text is escaped")
check(R("<i>*x*</i>") == "\u27e8italic: \\*\u27e9*x*\u27e8italic: \\*\u27e9", "an asterisk inside italics is escaped, not a delimiter")
check(R("caf\u0065\u0301 <i>caf\u0065\u0301</i>") == "caf\u0065\u0301 *caf\u0065\u0301*", "a combining accent is part of the word")
check(R("odd \u27e8b\u27e9") is None and R("odd \u27e6b\u27e7") is None, "a label or mark bracket in the text: not rendered")
check("\n" not in (R("a\nb") or ""), "a line break never reaches the Markdown")

print("smart punctuation: what the reader would redraw is escaped (1.6.56)")
# The app's reader runs cmark with smart punctuation on: straight quotes become curly, -- an en
# dash, --- an em dash, ... an ellipsis, unless the character is backslash-escaped.
check(R('say "no"') == 'say \\"no\\"', "a straight double quotation mark takes a backslash", R('say "no"'))
check(R("it's 'so'") == "it\\'s \\'so\\'", "a straight single quotation mark (and apostrophe) takes a backslash", R("it's 'so'"))
check(R("a--b") == "a\\-\\-b", "every hyphen of -- takes a backslash", R("a--b"))
check(R("a---b") == "a\\-\\-\\-b", "every hyphen of --- takes a backslash", R("a---b"))
check(R("a----b") == "a" + "\\-" * 4 + "b", "every hyphen of a longer run takes a backslash")
check(R("a...b") == "a\\.\\.\\.b", "every full stop of ... takes a backslash", R("a...b"))
check(R("a....") == "a" + "\\." * 4, "every full stop of a longer run takes a backslash")
check(R("pre-trial, 1-2, Id.. at") == "pre-trial, 1-2, Id.. at", "a single hyphen and two full stops are left alone")
check(R("\u201ccurly\u201d \u2018s\u2019 \u2013 \u2014 \u2026") == "\u201ccurly\u201d \u2018s\u2019 \u2013 \u2014 \u2026",
      "curly quotes, real dashes and a real ellipsis in the draft are left alone")
check(R('<i>"Smith"</i>') == '\u27e8italic: \\"\u27e9*Smith*\u27e8italic: \\"\u27e9',
      "an italic quotation mark at the edge: escaped inside its label", R('<i>"Smith"</i>'))
check(R("<i>Smith--Jones's</i>") == "*Smith\\-\\-Jones\\'s*", "inside emphasis: escaped, and the emphasis still closes",
      R("<i>Smith--Jones's</i>"))
check(R("<i>...</i>") == "\u27e8italic: \\.\\.\\.\u27e9", "an italic ellipsis of full stops: escaped inside its label")
check(R("<sc>A--B \"C\" ...</sc>") == "\u27e8small caps: A\\-\\-B \\\"C\\\" \\.\\.\\.\u27e9",
      "inside a small caps label", R("<sc>A--B \"C\" ...</sc>"))
check(R("<caps>'x'</caps>") == "\u27e8all caps: \\'x\\'\u27e9", "inside an all caps label")
check(R('"--x...\'') == '\\"\\-\\-x\\.\\.\\.\\\'', "at the start and at the end of the passage", R('"--x...\''))
check(R('<i>See</i> "<i>Id.</i>"--<sc>Rev.</sc>...') ==
      '*See* \\"*Id*\u27e8italic: .\u27e9\\"\\-\\-\u27e8small caps: Rev.\u27e9\\.\\.\\.',
      "mixed with emphasis and labels", R('<i>See</i> "<i>Id.</i>"--<sc>Rev.</sc>...'))
check(R('back\\"slash \\-\\- \\...') == 'back\\\\\\"slash \\\\-\\\\- \\\\\\.\\.\\.',
      "already-escaped input: the draft's backslash is escaped too, so the reader shows the draft's text, backslash and all",
      R('back\\"slash \\-\\- \\...'))
PLAIN = "See Smith v. Jones, 1 U.S. 1, 5 (1800); Id. at 6; pre-trial \u2014 \u201cso\u201d \u00a7 2.."
check(R(PLAIN) == PLAIN and R(PLAIN).encode("utf-8") == PLAIN.encode("utf-8"),
      "a passage with none of them is unchanged, byte for byte")
check(T.locate(T.fmt_lines('[n.1] He said "<i>no</i>" -- twice...'), "n.1", 'He said "no" -- twice...')
      == ("ok", 'He said "<i>no</i>" -- twice...'), "the find string and the tagged passage keep the draft's characters; only the Markdown escapes them")

# A reader of the Markdown: backslash escapes give their character, our labels and emphasis
# delimiters are dropped. Also checks that nothing of the text is left unescaped where Markdown
# or HTML would read it, and that each delimiter can open or close (CommonMark flanking).
LABEL_RE = re.compile("\u27e8(?:italic|small caps|all caps|small caps, all caps): ")


def read_back(md):
    out, i, open_em, problems = [], 0, False, []
    run, run_len = None, 0      # the run of unescaped - or . just read (smart punctuation, 1.6.56)
    while i < len(md):
        c = md[i]
        if c in T.SMART_RUNS:
            run_len = run_len + 1 if run == c else 1
            run = c
            if run_len == T.SMART_RUNS[c]:
                problems.append("unescaped run of %r at %d" % (c, i))
            out.append(c)
            i += 1
            continue
        run, run_len = None, 0
        if c == "\\":
            if i + 1 >= len(md) or (md[i + 1] not in T.ESCAPE and md[i + 1] not in T.SMART_RUNS):
                problems.append("bare backslash at %d" % i)
                out.append(c)
                i += 1
                continue
            out.append(md[i + 1])
            i += 2
            continue
        if c == "*":
            if not open_em:
                if i + 1 >= len(md) or not T._is_word_char(md[i + 1]):
                    problems.append("emphasis cannot open at %d" % i)
            elif not T._is_word_char(md[i - 1]):
                problems.append("emphasis cannot close at %d" % i)
            open_em = not open_em
            i += 1
            continue
        m = LABEL_RE.match(md, i)
        if m:
            i = m.end()
            continue
        if c == "\u27e9":
            i += 1
            continue
        if c in T.ESCAPE:
            problems.append("unescaped %r at %d" % (c, i))
        out.append(c)
        i += 1
    if open_em:
        problems.append("emphasis left open")
    return "".join(out), problems


rng = random.Random(20261225)
ALPHABET = list("abcXYZ019 .,;:()'\"-") + list(T.ESCAPE) + ["\u00a0", "\u00a7", "\u2019", "\u00e9", "e\u0301"]


def random_tagged():
    parts = []
    for _ in range(rng.randint(1, 6)):
        text = "".join(rng.choice(ALPHABET) for _ in range(rng.randint(1, 8)))
        props = [t for t in T.ORDER if rng.random() < (0.5 if t == "i" else 0.2)]
        parts.append("".join("<%s>" % t for t in props) + text + "".join("</%s>" % t for t in reversed(props)))
    return "".join(parts)


CORPUS = [random_tagged() for _ in range(600)] + [
    "<i>See</i> <i>Smith v. Jones,</i> 1 U.S. 1", "<i>Id</i>. at 6", "x<i>,</i>y", "<i>(Ann</i>",
    "<sc>Harv. L. Rev.</sc>", "<i><sc>Mixed</sc></i>", "<caps>a</caps>", "plain", "<i>*</i>", "\\<i>_</i>",
    # smart punctuation (1.6.56): each character, in each typeface, at either end, already escaped
    'say "no"', "it's", "a--b", "a---b", "a....b", "--x--", "...", "..", "-", '<i>"Smith"</i>',
    "<i>Smith--Jones's</i>", "<i>...</i>", "<sc>A--B \"C\" ...</sc>", "<caps>'x'</caps>",
    '<i>See</i> "<i>Id.</i>"--<sc>Rev.</sc>...', 'back\\"slash \\-\\- \\...', "x-<i>-y</i>", "a.<sc>..</sc>.",
]
bad = []
for tagged in CORPUS:
    segs = T.parse(tagged)
    md = T.render_markdown(segs)
    back, problems = read_back(md)
    if back != T.strip_tags(tagged).replace("\n", " ") or problems:
        bad.append((tagged, md, back, problems))
check(not bad, "on %d tagged texts the Markdown reads back as the text, escaped and with emphasis that renders" % len(CORPUS), bad[:2])

print("the command line")
items = [{"id": "1", "location": "n.1", "find": "See Smith v. Jones, 1 U.S. 1"},
         {"id": "2", "location": "n.2", "find": "x,y"},
         {"id": "3", "location": "n.1", "find": "nowhere"},
         {"id": "4", "location": "n.5", "find": "Odd \u27e8bracket\u27e9 text here"}]
with tempfile.TemporaryDirectory() as td:
    fmt_path = os.path.join(td, "fulltext_fmt.txt")
    with open(fmt_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(FMT)
    items_path = os.path.join(td, "items.json")
    with open(items_path, "w", encoding="utf-8") as f:
        json.dump(items, f)

    def cli(*argv):
        p = subprocess.run([sys.executable, "-I", "-B", str(SCRIPT), *argv], capture_output=True, text=True, encoding="utf-8")
        return p.returncode, p.stdout, p.stderr

    hexed = json.dumps(items).encode("utf-8").hex()
    NONCE = "run-7f3a"
    rc, out, err = cli("--fmt", fmt_path, "--run-tag", NONCE, "--items", hexed)
    check(rc == 0, "runs in isolated mode with --items in hexadecimal", err[-300:])
    res = json.loads(out)["results"] if rc == 0 else []
    check(out.isascii(), "the output is ASCII (other characters as \\u escapes), so nothing invisible is lost in copying")
    by = {r["id"]: r for r in res}
    MD1 = "*See* *Smith v. Jones*\u27e8italic: ,\u27e9 1 U.S. 1"
    check(by.get("1", {}).get("as_set") == "<i>See</i> <i>Smith v. Jones,</i> 1 U.S. 1" and by["1"].get("markdown") == MD1
          and by["1"].get("check") == T.check_value("1", items[0]["find"], items[0]["location"], by["1"]["as_set"], MD1, NONCE),
          "an ok result carries as_set, the Markdown, and a check over id, find, location, both texts and the nonce (review 2026-12-25)")
    check(by.get("3", {}).get("status") == "not-found" and "as_set" not in by.get("3", {}), "a passage not found: status only")
    check(by.get("4", {}).get("status") == "unrenderable" and "as_set" not in by.get("4", {}), "a passage with a label bracket: unrenderable")
    rc2, out2, _ = cli("--fmt", fmt_path, "--run-tag", NONCE, "--items-file", items_path)
    check(rc2 == 0 and json.loads(out2) == json.loads(out), "--items-file gives the same results")
    rc3, out3, _ = cli("--fmt", fmt_path, "--run-tag", "other-run", "--items", hexed)
    check(rc3 == 0 and json.loads(out3)["results"][0]["check"] != by["1"]["check"], "another nonce gives another check")
    rc6, out6, _ = cli("--fmt", fmt_path, "--run-tag", "$(x)", "--items", hexed)
    check(rc6 == 2 and "error" in json.loads(out6), "a nonce outside letters, digits, - and _: exit 2 with a JSON error")
    obj = json.dumps({"fmt": fmt_path, "items": items}).encode("utf-8").hex()
    rc7, out7, _ = cli("--run-tag", NONCE, "--items", obj)
    check(rc7 == 0 and json.loads(out7) == json.loads(out),
          "the marked-up copy's path can come in the hexadecimal with the items, off the command line (second review)")
    rc8, out8, _ = cli("--fmt", fmt_path, "--items", obj)
    rc9, out9, _ = cli("--items", hexed)
    check(rc8 == 2 and rc9 == 2 and "error" in json.loads(out8) and "error" in json.loads(out9),
          "a path both ways, or none: exit 2 with a JSON error")
    rc4, out4, _ = cli("--fmt", fmt_path, "--items", "zz")
    check(rc4 == 2 and "error" in json.loads(out4), "bad hexadecimal: exit 2 with a JSON error")
    rc5, out5, _ = cli("--fmt", os.path.join(td, "missing.txt"), "--items", hexed)
    check(rc5 == 2 and "error" in json.loads(out5), "a missing marked-up copy: exit 2 with a JSON error")
    base = ("1", "a", "n.1", "<i>a</i>", "*a*", "n0")
    check(len({T.check_value(*base)} | {T.check_value(*(base[:k] + (base[k] + "x",) + base[k + 1:])) for k in range(6)}) == 7,
          "the check depends on every field: id, find, location, as_set, markdown, nonce")

    node = shutil.which("node")
    if not node:
        print("node not found: the JavaScript part is skipped")
    else:
        print("the JavaScript block the workflows share")
        blocks = []
        for wf in WORKFLOWS:
            src = wf.read_text(encoding="utf-8")
            a, b = src.find(BEGIN), src.find(END)
            blocks.append(src[a:src.index("\n", b)] if a >= 0 and b > a else "")
        check(all(blocks) and blocks[0] == blocks[1], "the block stands in both workflows, identical")
        harness = blocks[0] + r"""
const fs = require('fs');
const IN = JSON.parse(fs.readFileSync(process.env.AS_SET_IN, 'utf8'));
const out = {};
out.corpus = IN.corpus.map((t) => { const s = asSetParse(t); return [s ? asSetMarkdown(s) : null, asSetCheck('7', t, 'n.1', t, 'm', 'z'), asSetStrip(t)]; });
out.nonces = [asSetRunTag('run-1'), asSetRunTag('bad $(x) tag'), asSetRunTag('', 'a', 'b'), asSetRunTag('', 'a', 'c'), asSetRunTag(null, 'a', 'b')];
out.unbalanced = ['<i>a', 'a</i>', '<i><i>a</i></i>'].map((t) => asSetParse(t));
out.key = AS_SET_KEY;
out.cmds = asSetCommands(IN.items, IN.prefix);
out.bigCmds = asSetCommands(IN.big, IN.prefix);
out.homeBig = asSetCommands(IN.big, 'python3 "$HOME/.claude/skills/legal-research/typeface_as_set.py" --run-tag t');
out.homeOne = asSetCommands([{ id: '1', location: 'n.1', find: 'x'.repeat(3850) }], 'python3 "$HOME/.claude/skills/legal-research/typeface_as_set.py" --run-tag t');
out.plainOne = asSetCommands([{ id: '1', location: 'n.1', find: 'x'.repeat(3850) }], 'python3 "/x/typeface_as_set.py" --run-tag t');
out.fmtCmds = asSetCommands(IN.items, 'python3 "/x/typeface_as_set.py" --run-tag n1', 'C:\\Users\\Dan\\$x\\fulltext_fmt.txt');
out.safe = ['C:/Users/Dan/My Files/skills', "/home/o'neil/100%/skills", 'C:/Users/\u00c9mile/skills', '/a/$x', '/a/`x`', '/a/"x"', '/a/\u201cx\u201d', '/a/\u201ex', '/a/x\ny'].map(asSetSafePath);
out.oversized = asSetCommands([{ id: '1', location: 'n.1', find: 'x'.repeat(4200) }], IN.prefix);
out.withOversized = asSetCommands([IN.items[0], { id: '2', location: 'n.1', find: 'x'.repeat(4200) }, IN.items[1]], IN.prefix);
out.prompt = asSetPrompt(out.cmds);
out.accepted = Object.fromEntries([...asSetAccept(IN.items, IN.results, IN.nonce)].map(([k, v]) => [k, v]));
out.recomputed = Object.fromEntries([...asSetAccept(IN.items, IN.recomputed, IN.nonce)].map(([k, v]) => [k, v]));
out.cmdsNonce = asSetCommands(IN.items, IN.prefix + ' --run-tag ' + IN.nonce);
out.fill = IN.fills.map(([r, placed]) => asSetFill(r, placed));
console.log(JSON.stringify(out));
"""
        js_path = os.path.join(td, "as_set_block.js")
        with open(js_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(harness)
        good = by["1"]
        it1 = items[0]
        def chk(i, find, tagged, md, loc="n.1", nonce=NONCE):
            return T.check_value(i, find, loc, tagged, md, nonce)
        X2 = "x<i>,</i>y"
        results = [
            good,
            dict(good, id="2", as_set=X2, markdown=T.render_markdown(T.parse(X2)), check=chk("2", "x,y", X2, T.render_markdown(T.parse(X2)), loc=items[1]["location"])),
            dict(good, id="5", as_set="<i>See Smith</i> v. Jones, 1 U.S. 1", check=good["check"]),          # tags moved, old check
            dict(good, id="6", as_set="<i>See Smith</i> v. Jones, 1 U.S. 1", check=chk("6", "another passage", "<i>See Smith</i> v. Jones, 1 U.S. 1", good["markdown"])),  # text is not item 6's find
            dict(good, id="7", as_set="<i>See</i> Smith", check=chk("7", "See Smith v. Jones", "<i>See</i> Smith", good["markdown"])),     # its find string differs
            dict(good, id="8", as_set="<i>Unclosed", check=chk("8", "Unclosed", "<i>Unclosed", "x")),
            dict(good, id="9", status="not-found"),
            dict(good, id="1", as_set="<i>See Smith v. Jones, 1 U.S. 1</i>", check=chk("1", it1["find"], "<i>See Smith v. Jones, 1 U.S. 1</i>", "*See Smith v. Jones, 1 U.S. 1*", loc=it1["location"])),  # a second result for id 1
            dict(good, id="10", check=chk("10", it1["find"], good["as_set"], good["markdown"], nonce="other-run")),   # another run's nonce
            dict(good, id="11", check=chk("11", it1["find"], good["as_set"], good["markdown"], loc="n.4")),           # checked for another location
            dict(good, id="12", markdown="*See* Smith", check=chk("12", it1["find"], good["as_set"], "*See* Smith")),  # Markdown not the block's
        ]
        # The limit the review names (2026-12-25): an agent that alters the text and recomputes the
        # check with the nonce from its own command line. Nothing deterministic can tell this from
        # the script's output; the test pins the limit down rather than pretend otherwise.
        ALT = "<i>See Smith v. Jones, 1 U.S. 1</i>"
        ALT_MD = T.render_markdown(T.parse(ALT))
        recomputed = [dict(good, as_set=ALT, markdown=ALT_MD, check=chk("1", it1["find"], ALT, ALT_MD, loc=it1["location"]))]
        js_items = items[:2] + [{"id": "5", "location": "n.1", "find": "See Smith v. Jones, 1 U.S. 1"},
                                {"id": "6", "location": "n.1", "find": "another passage"},
                                {"id": "7", "location": "n.1", "find": "See Smith v. Jones"},
                                {"id": "8", "location": "n.1", "find": "Unclosed"},
                                {"id": "9", "location": "n.1", "find": "x"},
                                {"id": "10", "location": "n.1", "find": it1["find"]},
                                {"id": "11", "location": "n.1", "find": it1["find"]},
                                {"id": "12", "location": "n.1", "find": it1["find"]}]
        S1, S2 = "*See* \\$5 $& $1", "x\u27e8italic: ,\u27e9y"
        P1 = {"label": "note 1", "find": "See Smith v. Jones, 1 U.S. 1", "markdown": S1}
        P2 = {"label": "note 2", "find": "x,y", "markdown": S2}
        MARKISH = "- **note 3** \u2014 `see \u27e6as set 1\u27e7 here` \u2014 spelling \u2014 also \u27e6as set 2\u27e7 and \u27e6AS SET x\u27e7"
        fills = [
            # 0: two findings, each on its own line
            ["# R\n\n## Typeface\n- **note 1** \u2014 `See Smith v. Jones, 1 U.S. 1` \u2014 problem\n- **note 2** \u2014 `x,y` \u2014 p\n", [P1, P2]],
            # 1: a table
            ["# R\n\n| where | find |\n|---|---|\n| note 1 | `See Smith v. Jones, 1 U.S. 1` |\n", [P1]],
            # 2: nothing to place
            ["# R\n\n- nothing here\n", []],
            # 3: binding: the same find string under two locations; the label decides, and 'note 1' is not 'note 11'
            ["# R\n\n## Typeface\n- **note 11** \u2014 `x,y` \u2014 a\n- **note 1** \u2014 `x,y` \u2014 b\n- **note 2** \u2014 `x,y` \u2014 c\n",
             [dict(P2, label="note 1"), dict(P2, label="note 9")]],
            # 4: a finding whose find string is not on its location's line gets nothing (a 'swapped' report)
            ["# R\n\n## Typeface\n- **note 2** \u2014 `See Smith v. Jones, 1 U.S. 1` \u2014 p\n- **note 1** \u2014 `other` \u2014 q\n", [P1]],
            # 5: mark-shaped text from the draft or the agent is left exactly as it stands
            ["# R\n\n## Spelling\n" + MARKISH + "\n\n## Typeface\n- **note 2** \u2014 `x,y` \u2014 p\n", [P2, dict(P2, label="note 3", find="see \u27e6as set 1\u27e7 here")]],
            # 6: one finding listed twice: placed once; the same span in the summary and under Typeface: the Typeface one
            ["# R\n\nSummary: note 2 has `x,y`.\n\n## Typeface\n- **note 2** \u2014 `x,y` \u2014 p\n", [P2, P2]],
            # 7: two lines outside any Typeface heading: nothing; inside a fenced block: never
            ["# R\n\n- note 2 `x,y`\n- note 2 again `x,y`\n\n```\nnote 1 `See Smith v. Jones, 1 U.S. 1`\n```\n", [P2, P1]],
            # 8: a longer code span that only contains the find string is not it; the same string in double backticks is
            ["# R\n\n## Typeface\n- **note 2** \u2014 `x,y and more` \u2014 p\n- **note 2** \u2014 ``x,y`` \u2014 q\n", [P2]],
            # 9, 10: a fence closes only on its own character, at least as long (CommonMark; second review)
            ["# R\n\n````\n```\n- **note 2** \u2014 `x,y` \u2014 inside\n````\n", [P2]],
            ["# R\n\n~~~\n```\n- **note 2** \u2014 `x,y` \u2014 inside\n~~~~\n\n- **note 1** \u2014 `See Smith v. Jones, 1 U.S. 1` \u2014 after\n", [P2, P1]],
            # 11: the label must be the line's own location field, not a word in its problem text (second review)
            ["# R\n\n## Typeface\n- n.2 \u2014 `Target` \u2014 compare n.1\n", [{"label": "n.1", "find": "Target", "markdown": "*Target*"}]],
            # 12: a find string that stands as a code span inside another finding's longer span is not a hit there
            ["# R\n\n## Typeface\n- **n.1** \u2014 ``prefix `x` suffix`` \u2014 a\n- **n.1** \u2014 `x` \u2014 b\n",
             [{"label": "n.1", "find": "x", "markdown": "*x*"}, {"label": "n.1", "find": "prefix `x` suffix", "markdown": "MB"}]],
            # 13: the span must come right after the location field, not later on the line
            ["# R\n\n## Typeface\n- **note 2** \u2014 see `x,y` \u2014 p\n", [P2]],
            # 14: other valid spellings of the same span (second review): longer delimiters, one space of
            # padding each side, and in a table an escaped pipe
            ["# R\n\n## Typeface\n- **note 2** \u2014 ```x,y``` \u2014 p\n- **n.1** \u2014 `` a`b `` \u2014 q\n\n| where | find |\n|---|---|\n| n.5 | `A\\|B` | r |\n",
             [P2, {"label": "n.1", "find": "a`b", "markdown": "AB"}, {"label": "n.5", "find": "A|B", "markdown": "PIPE"}]],
            # 15: only one space of padding is taken off; a list line's \| is not a table's
            ["# R\n\n## Typeface\n- **note 2** \u2014 `  x,y  ` \u2014 p\n- **n.5** \u2014 `A\\|B` \u2014 q\n", [P2, {"label": "n.5", "find": "A|B", "markdown": "PIPE"}]],
            # 16: an entry with no list marker, as the report prompts allow (third pass)
            ["# R\n\n## Typeface\n\n**note 2** \u2014 `x,y` \u2014 p \u2014 f\n\nnote 1 \u2014 `See Smith v. Jones, 1 U.S. 1` \u2014 q \u2014 g\n", [P2, P1]],
            # 17: a fence inside a list item, indented four spaces or more, still fences (third pass)
            ["# R\n\n## Typeface\n- an example:\n\n    ````\n    - **note 2** \u2014 `x,y` \u2014 sample\n    ```\n    ````\n\n- **note 1** \u2014 `See Smith v. Jones, 1 U.S. 1` \u2014 after\n", [P2, P1]],
        ]
        with open(os.path.join(td, "in.json"), "w", encoding="utf-8") as f:
            json.dump({"corpus": CORPUS, "items": js_items, "prefix": 'python3 "/x/typeface_as_set.py" --fmt "/x/fulltext_fmt.txt"',
                       "big": [{"id": str(k), "location": "n.%d" % k, "find": "\u00a7 %d words " % k * 12} for k in range(60)],
                       "results": results, "recomputed": recomputed, "nonce": NONCE, "fills": fills}, f)
        p = subprocess.run([node, js_path], capture_output=True, text=True, encoding="utf-8",
                           env=dict(os.environ, AS_SET_IN=os.path.join(td, "in.json")))
        check(p.returncode == 0, "node runs the block", p.stderr[-500:])
        if p.returncode == 0:
            js = json.loads(p.stdout)
            mism = [(t, j) for t, j in zip(CORPUS, js["corpus"])
                    if j != [T.render_markdown(T.parse(t)), T.check_value("7", t, "n.1", t, "m", "z"), T.strip_tags(t)]]
            check(not mism, "on the same %d texts the block renders, checks and strips exactly as the script does" % len(CORPUS), mism[:2])
            check(js["unbalanced"] == [None, None, None], "the block refuses unbalanced tags")
            check(js["key"] == T.KEY, "the key is the script's key")
            # the command lines: the items only in hexadecimal, and they decode to the items
            decoded = []
            for c in js["cmds"] + js["bigCmds"]:
                argv = shlex.split(c)
                check(argv[:5] == ["python3", "/x/typeface_as_set.py", "--fmt", "/x/fulltext_fmt.txt", "--items"] and len(argv) == 6
                      and re.fullmatch(r"[0-9a-f]+", argv[5]) is not None, "a command line carries the items as hexadecimal only")
                decoded.append(json.loads(bytes.fromhex(argv[5]).decode("utf-8")))
            check(decoded[0] == js_items, "the hexadecimal decodes to the items, exactly")
            check(len(js["bigCmds"]) > 1 and all(len(c) <= 8000 for c in js["bigCmds"])
                  and [x for d in decoded[1:] for x in d] == [{"id": str(k), "location": "n.%d" % k, "find": "\u00a7 %d words " % k * 12} for k in range(60)],
                  "many items are split over command lines of at most 8,000 characters, none lost")
            check(len(js["homeBig"]) > 1 and all(len(c) <= 8000 - 512 for c in js["homeBig"]) and len(js["homeOne"]) == 0 and len(js["plainOne"]) == 1,
                  "a command whose script path starts with $HOME keeps 512 characters for its expansion (second review)",
                  [len(c) for c in js["homeBig"] + js["homeOne"] + js["plainOne"]])
            check(js["oversized"] == [], "one item whose command line would pass 8,000 characters gets no command (review 2026-12-25)")
            check(all(len(c) <= 8000 for c in js["cmds"] + js["bigCmds"] + js["withOversized"]),
                  "every command line is at most 8,000 characters, under cmd.exe's 8,191")
            check([x["id"] for c in js["withOversized"] for x in json.loads(bytes.fromhex(shlex.split(c)[5]).decode("utf-8"))] == ["1", "2"][:1] + [js_items[1]["id"]],
                  "the oversized item is left out and the others are kept")
            fa = shlex.split(js["fmtCmds"][0])
            check(fa[:4] == ["python3", "/x/typeface_as_set.py", "--run-tag", "n1"] and fa[4] == "--items" and len(fa) == 6
                  and json.loads(bytes.fromhex(fa[5]).decode("utf-8")) == {"fmt": "C:\\Users\\Dan\\$x\\fulltext_fmt.txt", "items": js_items}
                  and "Users" not in js["fmtCmds"][0], "the marked-up copy's path goes in the hexadecimal, exactly, not on the command line (second review)")
            check(js["safe"] == [True, True, True, False, False, False, False, False, False],
                  "a script path with spaces, an apostrophe, % or accents is safe in double quotes; $, a backtick, straight or curly double quotes, or a line break is not", js["safe"])
            check("PowerShell" in js["prompt"] and "Bash" in js["prompt"] and js_items[0]["find"] not in js["prompt"],
                  "the agent prompt names both shells and holds no text of the draft")
            # the real script, run on the command the block wrote, gives results the block accepts
            argv = shlex.split(js["cmdsNonce"][0])
            check(argv[4:6] == ["--run-tag", NONCE] and argv[6] == "--items", "the nonce goes on the command line", argv[:7])
            real = subprocess.run([sys.executable, str(SCRIPT), "--fmt", fmt_path, "--run-tag", NONCE, "--items", argv[7]], capture_output=True, text=True, encoding="utf-8")
            check(real.returncode == 0, "the script runs on the block's command", real.stderr[-300:])
            if real.returncode == 0:
                rr = {x["id"]: x for x in json.loads(real.stdout)["results"]}
                check(rr["1"] == good and rr["2"]["check"] == results[1]["check"], "and its results are the ones the block accepts")
            nn = js["nonces"]
            check(nn[0] == "run-1" and nn[1] == "badxtag" and nn[2] != nn[3] and nn[2] == nn[4]
                  and all(re.fullmatch(r"[A-Za-z0-9_-]{1,32}", n) for n in nn), "the nonce: the host's tag cleaned, else a hash of the run's items", nn)
            acc = js["accepted"]
            check(set(acc) == {"1", "2"}, "only results whose checksum, tags, text and Markdown all check are accepted: not another run's, "
                  "another location's, or a Markdown the block did not render (%s)" % sorted(acc))
            check(set(js["recomputed"]) == {"1"} and js["recomputed"]["1"]["tagged"] == ALT,
                  "KNOWN LIMIT (review 2026-12-25): altered text with a recomputed check is accepted; the rendering is trusted "
                  "only as far as the agent that runs the script copies its output faithfully")
            check(acc.get("1", {}).get("markdown") == "*See* *Smith v. Jones*\u27e8italic: ,\u27e9 1 U.S. 1"
                  and acc["1"].get("tagged") == good["as_set"], "the first result for an id stands; its Markdown is the block's own rendering")
            F = [x["report"] for x in js["fill"]]
            N = [x["shown"] for x in js["fill"]]
            f0 = F[0]
            check("`See Smith v. Jones, 1 U.S. 1` \u2014 as set: *See* \\$5 $& $1 \u2014 problem" in f0,
                  "the rendering goes right after its code span, with no replacement patterns applied", f0)
            check("`x,y` \u2014 as set: x\u27e8italic: ,\u27e9y \u2014 p" in f0 and N[0] == 2, "each finding on its own line; two placed")
            check(f0.split("\n")[3] == T.KEY and f0.split("\n")[2] == "## Typeface" and f0.split("\n")[4] == "",
                  "the key goes once, as its own paragraph, before the list that holds the first rendering", f0.split("\n")[:6])
            lines1 = F[1].split("\n")
            check(lines1[2] == T.KEY and lines1[4].startswith("| where") and "as set: *See*" in lines1[6],
                  "in a table, the key goes before the table, not inside it", lines1)
            check(F[2] == "# R\n\n- nothing here\n" and N[2] == 0, "nothing to place: the report is unchanged and no key is added")
            l3 = F[3].split("\n")
            check(N[3] == 1 and l3[5].endswith("`x,y` \u2014 a") and "as set:" in l3[6] and l3[7].endswith("`x,y` \u2014 c"),
                  "the rendering goes on the line naming the finding's own location, not 'note 11' or 'note 2' (review 2026-12-25)", l3)
            check(F[4] == fills[4][0] and N[4] == 0, "a find string not on its location's line: no rendering anywhere (review 2026-12-25)", F[4])
            check(MARKISH in F[5] and F[5].count("\u27e6") == 3 and N[5] == 1,
                  "mark-shaped text, in a find string or elsewhere, survives unchanged (review 2026-12-25)", F[5])
            check(N[6] == 1 and F[6].count("as set:") == 1 and "Summary: note 2 has `x,y`.\n" in F[6]
                  and "- **note 2** \u2014 `x,y` \u2014 as set:" in F[6], "placed once, under Typeface, not in the summary", F[6])
            check(N[7] == 0 and F[7] == fills[7][0], "two candidate lines outside Typeface, or a fenced block: nothing placed", F[7])
            check(N[8] == 1 and "`x,y and more` \u2014 p" in F[8] and "``x,y`` \u2014 as set:" in F[8],
                  "a code span that is not exactly the find string is not used; a double-backtick span of it is", F[8])
            check(N[9] == 0 and F[9] == fills[9][0], "a three-backtick line inside a four-backtick fence does not close it (second review)", F[9])
            check(N[11] == 0 and F[11] == fills[11][0], "a label named only in the problem text does not bind (second review)", F[11])
            l12 = F[12].split("\n")
            check(N[12] == 2 and l12[5] == "- **n.1** \u2014 ``prefix `x` suffix`` \u2014 as set: MB \u2014 a"
                  and l12[6] == "- **n.1** \u2014 `x` \u2014 as set: *x* \u2014 b",
                  "each finding goes to its own whole span; an inner span of another finding is not a hit (second review)", l12)
            check(N[13] == 0 and F[13] == fills[13][0], "a span not right after the location field is not used", F[13])
            check(N[14] == 3 and "```x,y``` \u2014 as set: x\u27e8italic: ,\u27e9y \u2014 p" in F[14] and "`` a`b `` \u2014 as set: AB" in F[14]
                  and "| n.5 | `A\\|B` \u2014 as set: PIPE | r |" in F[14], "longer delimiters, padding and a table's escaped pipe are the same span (second review)", F[14])
            check(N[15] == 0 and F[15] == fills[15][0], "two spaces of padding, or \\| outside a table, are not the find string", F[15])
            check(N[16] == 2 and "**note 2** \u2014 `x,y` \u2014 as set:" in F[16] and "note 1 \u2014 `See Smith v. Jones, 1 U.S. 1` \u2014 as set:" in F[16],
                  "an entry without a list marker, bold label or plain, is placed (third pass)", F[16])
            check(N[17] == 1 and "`x,y` \u2014 sample" in F[17] and "`See Smith v. Jones, 1 U.S. 1` \u2014 as set:" in F[17],
                  "a fence indented in a list item is a fence: nothing is put inside it; it closes on its own longer run (third pass)", F[17])
            check(N[10] == 1 and "`x,y` \u2014 inside" in F[10] and "after" in F[10] and "as set: *See*" in F[10],
                  "a backtick line does not close a tilde fence; a longer tilde line does", F[10])

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

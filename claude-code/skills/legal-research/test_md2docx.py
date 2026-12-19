#!/usr/bin/env python3
"""Checks for md2docx.py's links (1.6.44, T22), offline, with made-up addresses only.

  * an inline link to an http or https address becomes a Word hyperlink: a w:hyperlink in the body
    whose relationship in word/_rels/document.xml.rels is external and targets that address, with
    the link's words (and their italics) inside it;
  * a link to any other address (file:, zotero:, javascript:, a path, an address with a user name)
    is written as its words alone, with no relationship;
  * an address with an ampersand or parentheses stays well-formed XML; underscores in an address
    do not turn into italics;
  * a document with no link gives the same document.xml and relationships part as the converter
    gave before links existed (hashes taken from plugin 1.6.43's md2docx.py);
  * (second review) the forms the memo link check credits are hyperlinks in Word too: reference-
    style links, with their definitions not printed; autolinks and bare addresses; an HTML anchor
    is its words and an image its alt text, never a hyperlink; an escaped bracket starts nothing;
    a code span that begins on an earlier line is code.
  * (third review) indented code, and a code span across any number of lines, are code; an image's
    alt text is never read as an address; a destination's character references are decoded once,
    as Pandoc decodes them, inline and in a definition.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import md2docx  # noqa: E402

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
fails = 0


def check(cond, msg):
    global fails
    print(("  [ok] " if cond else "  [FAIL] ") + msg)
    if not cond:
        fails += 1


def convert(md, title=""):
    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d) / "in.md", Path(d) / "out.docx"
        src.write_text(md, encoding="utf-8")
        p = subprocess.run([sys.executable, str(HERE / "md2docx.py"), str(src), str(out), title], capture_output=True, text=True, encoding="utf-8")
        if p.returncode != 0:
            return None, None, p.stderr
        with zipfile.ZipFile(out) as z:
            return z.read("word/document.xml").decode("utf-8"), z.read("word/_rels/document.xml.rels").decode("utf-8"), ""


def links_of(doc, rels):
    """[(words, target, mode)] for each hyperlink, joined through the relationships part."""
    targets = {r.get("Id"): (r.get("Target"), r.get("TargetMode")) for r in ET.fromstring(rels).iter(PR + "Relationship")}
    out = []
    for h in ET.fromstring(doc).iter(W + "hyperlink"):
        words = "".join(t.text or "" for t in h.iter(W + "t"))
        out.append((words,) + targets.get(h.get(R + "id"), (None, None)))
    return out


def text_of(doc):
    return "".join(t.text or "" for t in ET.fromstring(doc).iter(W + "t"))


print("a link becomes a hyperlink")
doc, rels, err = convert("See [*Alpha v. Beta*](https://example.org/alpha), 500 U.S. 1 (1991).\n")
check(doc is not None, "the converter runs (%s)" % err[-200:])
got = links_of(doc, rels)
check(got == [("Alpha v. Beta", "https://example.org/alpha", "External")], "one hyperlink, its words, an external relationship to the address (%s)" % got)
h = ET.fromstring(doc).find(".//" + W + "hyperlink")
check(h is not None and h.find(".//" + W + "i") is not None and h.find(".//" + W + "u") is not None and h.find(".//" + W + "color") is not None,
      "the words keep their italics and are shown as a link (underlined, coloured)")
check(text_of(doc) == "See Alpha v. Beta, 500 U.S. 1 (1991).", "the paragraph reads as the Markdown reads, without the link syntax (%s)" % text_of(doc))
check("https://example.org/alpha" not in text_of(doc), "the address is not printed in the text")

print("addresses that are not links")
for addr in ("file:///Users/x/a.pdf", "zotero://select/items/ABC", "javascript:alert(1)", "/Users/x/a.pdf", "https://user:pw@example.org/a", "ftp://example.org/a", "https://"):
    doc, rels, err = convert("See [the words](%s) here.\n" % addr)
    check(doc is not None and links_of(doc, rels) == [] and text_of(doc) == "See the words here." and "rIdLink" not in rels,
          "%s: the words alone, no hyperlink and no relationship" % addr)
doc, rels, err = convert("A [footnote marker][^1] and [sic](1990) and a [bracket] (paren).\n")
check(doc is not None and links_of(doc, rels) == [] and "[sic](1990)" in text_of(doc) and "[bracket] (paren)" in text_of(doc),
      "brackets that are not a link are left as they are (%s)" % text_of(doc))

print("awkward addresses")
doc, rels, err = convert("See [Title](https://example.org/a_(b)_c?x=1&y=2) and [Two](https://example.org/snake_case_path).\n")
got = links_of(doc, rels) if doc else []
check(got == [("Title", "https://example.org/a_(b)_c?x=1&y=2", "External"), ("Two", "https://example.org/snake_case_path", "External")],
      "parentheses and an ampersand survive as well-formed XML; underscores in an address are not italics (%s)" % got)
check(doc is not None and ET.fromstring(doc).find(".//" + W + "i") is None, "no italic run was made from an address")
doc, rels, err = convert("# Heading with [a link](https://example.org/h)\n\n- item with [another](https://example.org/i \"a title\")\n")
check(doc is not None and [g[1] for g in links_of(doc, rels)] == ["https://example.org/h", "https://example.org/i"] and "a title" not in text_of(doc),
      "links in a heading and a list item, and a link title is not printed")

print("the 1.6.44 review: code, emphasis, hosts")
doc, rels, err = convert("In code: `[R](https://code.example/r)` and after.\n\n```\n[T](https://fenced.example/t)\n```\n\n~~~\n- [U](https://fenced.example/u)\n~~~\n\nThen [V](https://example.org/v).\n")
check(doc is not None and [g[1] for g in links_of(doc, rels)] == ["https://example.org/v"] and "[R](https://code.example/r)" in text_of(doc)
      and "[T](https://fenced.example/t)" in text_of(doc) and "[U](https://fenced.example/u)" in text_of(doc),
      "(B9) a link in a code span or a fenced block is printed as written, never a hyperlink (%s)" % links_of(doc, rels))
doc, rels, err = convert("See **[bold words](https://example.org/b)** and *[italic words](https://example.org/i)* and **x [mixed](https://example.org/m) y**.\n")
runs_ = ET.fromstring(doc).findall(".//" + W + "hyperlink") if doc else []
check(doc is not None and "*" not in text_of(doc) and len(runs_) == 3
      and runs_[0].find(".//" + W + "b") is not None and runs_[1].find(".//" + W + "i") is not None and runs_[2].find(".//" + W + "b") is not None,
      "(B9) bold or italic around a link prints no asterisks and carries into the link's words (%s)" % text_of(doc))
for addr in ("https://localhost/x", "https://nodot/y", "https://intranet:8080/z"):
    doc, rels, err = convert("See [words](%s) here.\n" % addr)
    check(doc is not None and links_of(doc, rels) == [] and text_of(doc) == "See words here.", "(B9) %s: a host with no dot is not linked" % addr)
doc, rels, err = convert("See [words](https://example.org/w “a curly title”) here.\n")
check(doc is not None and [g[1] for g in links_of(doc, rels)] == ["https://example.org/w"] and "curly" not in text_of(doc), "(B9) a title in curly quotation marks is a title")

print("the Codex review of 62ca9cd (18)")
doc, rels, err = convert("A ``code with a ` tick and [Index](https://archive.example/index)`` here, then [After](https://example.org/after).\n")
check(doc is not None and [g[1] for g in links_of(doc, rels)] == ["https://example.org/after"] and "[Index](https://archive.example/index)" in text_of(doc),
      "(18) a link in a code span opened by two backticks, holding one, is printed as written; a link after it is a hyperlink (%s)" % links_of(doc, rels))
doc, rels, err = convert("A \\`[Esc](https://example.org/esc)` x.\n")
check(doc is not None and [g[1] for g in links_of(doc, rels)] == ["https://example.org/esc"], "(18) an escaped backtick opens no code span (%s)" % links_of(doc, rels))
doc, rels, err = convert("See [the long\nlabel](https://archive.example/two) here.\nA next line.\n\n- an item [split\n  words](https://archive.example/three)\n")
check(doc is not None and links_of(doc, rels) == [("the long label", "https://archive.example/two", "External"), ("split words", "https://archive.example/three", "External")]
      and "A next line." in text_of(doc) and len(ET.fromstring(doc).findall(".//" + W + "p")) == 3,
      "(18) a link whose words wrap onto the next line is a hyperlink, and only those two lines are joined (%s)" % links_of(doc, rels))
doc, rels, err = convert("See [half\n\nlabel](https://archive.example/no) here.\n")
check(doc is not None and links_of(doc, rels) == [("https://archive.example/no", "https://archive.example/no", "External")],
      "(18) a blank line ends the paragraph: no link across it (the bare address left is a link, as GFM reads it) (%s)" % links_of(doc, rels))

print("the second review: credit and the Word export agree")
doc, rels, err = convert("See [*Fern v. Pines*][f], 412 F.3d 50, [the record][], and [Shortcut].\n\n[f]: https://archive.example/fern\n[the record]: <https://archive.example/rec> \"t\"\n[shortcut]:\n  https://archive.example/short\n")
check(doc is not None and links_of(doc, rels) == [("Fern v. Pines", "https://archive.example/fern", "External"), ("the record", "https://archive.example/rec", "External"),
      ("Shortcut", "https://archive.example/short", "External")] and "archive.example" not in text_of(doc) and text_of(doc) == "See Fern v. Pines, 412 F.3d 50, the record, and Shortcut.",
      "(11) reference-style links (full, collapsed, shortcut; a definition's address on the next line) are hyperlinks, and definitions print nothing (%s | %s)" % (links_of(doc, rels), text_of(doc)))
doc, rels, err = convert("The clerk entered the ruling:\n[Motion]:\nDenied. See [Motion].\n")
check(doc is not None and links_of(doc, rels) == [] and "[Motion]:" in text_of(doc) and "Denied." in text_of(doc),
      "(3) '[Motion]:' inside a paragraph is prose, not a definition: printed (%s)" % text_of(doc))
doc, rels, err = convert("The clerk wrote:\n[r]: https://archive.example/x\nSee [w][r].\n")
check(doc is not None and links_of(doc, rels) == [("https://archive.example/x", "https://archive.example/x", "External")] and "[w][r]" in text_of(doc),
      "(3) a definition-like line inside a paragraph is prose, as GFM reads it: printed, its bare address a link, and [w][r] not a link (%s)" % (links_of(doc, rels),))
doc, rels, err = convert("```\n[f]: https://archive.example/fenced\n```\n\nSee [x][f].\n")
check(doc is not None and links_of(doc, rels) == [] and "[f]: https://archive.example/fenced" in text_of(doc), "a definition-like line in a fenced block defines nothing")
doc, rels, err = convert('See <a href="https://archive.example/fern">*Fern v. Pines*</a> and <img src="https://archive.example/i.png" alt="a map"> here.\n')
check(doc is not None and links_of(doc, rels) == [] and text_of(doc) == "See Fern v. Pines and a map here.",
      "(6) an HTML anchor is its words alone and an img its alt text: no hyperlink, no tags printed (%s)" % text_of(doc))
doc, rels, err = convert("See ![a map](https://archive.example/map.png \"Harbor\") and [![badge](https://archive.example/b.png)](https://archive.example/target).\n")
got = links_of(doc, rels) if doc else None
check(doc is not None and got == [("badge", "https://archive.example/target", "External")] and "map.png" not in rels and "b.png" not in rels and "a map" in text_of(doc) and "!" not in text_of(doc) and "https" not in text_of(doc),
      "(11) an image is its alt text, never a hyperlink to the picture; a link around an image keeps its own address (%s | %s)" % (got, text_of(doc)))
doc, rels, err = convert("Mail <https://archive.example/auto> or see https://archive.example/bare. Also www.archive.example/w, and \\[not](https://archive.example/esc) a link.\n")
check(doc is not None and [g[1] for g in links_of(doc, rels)] == ["https://archive.example/auto", "https://archive.example/bare", "http://www.archive.example/w", "https://archive.example/esc"]
      and "[not](" in text_of(doc) and "\\" not in text_of(doc) and "bare." in text_of(doc),
      "an autolink and bare addresses are hyperlinks, as GFM renders them; an escaped bracket starts no link and its backslash is not printed (%s | %s)" % (links_of(doc, rels), text_of(doc)))
doc, rels, err = convert("The form is `see\n[*Fern v. Pines*](https://archive.example/fern), 412 F.3d 50` here.\n")
check(doc is not None and links_of(doc, rels) == [] and "[*Fern v. Pines*](https://archive.example/fern)" in text_of(doc),
      "(11) a code span that begins on the line before is code: printed as written, no hyperlink (%s)" % links_of(doc, rels))

print("third review: code, alt text and character references")
doc, rels, err = convert("Para.\n\n    [Record](https://archive.example/record)\n")
check(doc is not None and links_of(doc, rels) == [] and "[Record](https://archive.example/record)" in text_of(doc),
      "(10) a link in an indented code block is printed as written, no hyperlink (%s)" % (links_of(doc, rels) if doc else err))
doc, rels, err = convert("- item\n\n    [Record](https://archive.example/record) continues the item\n")
check(doc is not None and [g[1] for g in links_of(doc, rels)] == ["https://archive.example/record"],
      "(10) an indented line that continues a list item is not code: its link is a hyperlink (%s)" % (links_of(doc, rels) if doc else err))
doc, rels, err = convert("One `a\n[Record](https://archive.example/record)\nb` two.\n")
check(doc is not None and links_of(doc, rels) == [] and "[Record](https://archive.example/record)" in text_of(doc),
      "(10) a code span across three lines is code: the link on its middle line is no hyperlink (%s)" % (links_of(doc, rels) if doc else err))
doc, rels, err = convert("One `a\nb\nc\nd` and [Fern](https://archive.example/fern).\n")
check(doc is not None and [g[1] for g in links_of(doc, rels)] == ["https://archive.example/fern"],
      "(10) a link after a code span across four lines is still a hyperlink (%s)" % (links_of(doc, rels) if doc else err))
doc, rels, err = convert("See ![www.harbor.example](https://archive.example/i.png) and ![x https://harbor.example/y](https://archive.example/j.png) here.\n")
check(doc is not None and links_of(doc, rels) == [] and "www.harbor.example" in text_of(doc) and "\ue002" not in text_of(doc) and "\ue003" not in text_of(doc),
      "(10) an image's alt text is printed and never made a hyperlink, whatever it holds (%s | %s)" % ((links_of(doc, rels), ascii(text_of(doc))) if doc else err))
doc, rels, err = convert("See [Fern v. Pines][f].\n\n[f]: https://archive.example/f?a=1&amp;b=2\n")
check(doc is not None and links_of(doc, rels) == [("Fern v. Pines", "https://archive.example/f?a=1&b=2", "External")],
      "(11) a character reference in a definition's destination is decoded as Pandoc decodes it (%s)" % (links_of(doc, rels) if doc else err))
doc, rels, err = convert("See [F](https://archive.example/f?a=1\\&amp;b=2), [G](https://archive.example/g?a=1&amp;b=2) and [H](https://archive.example/h?a=1&ampx=2).\n")
check(doc is not None and [g[1] for g in links_of(doc, rels)] == ["https://archive.example/f?a=1&amp;b=2", "https://archive.example/g?a=1&b=2", "https://archive.example/h?a=1&ampx=2"],
      "(11) inline too, once: an escaped ampersand stays literal, a reference without its semicolon is left (%s)" % (links_of(doc, rels) if doc else err))

print("fourth review: code in containers, credited destinations, references, long paragraphs")
import shutil  # noqa: E402
import time  # noqa: E402
PANDOC = shutil.which("pandoc")


def pandoc_links(md):
    """The (href) of every link Pandoc's GFM reader renders from md; [] without pandoc."""
    if not PANDOC:
        return None
    import json
    out = []

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            if x.get("t") == "Link":
                out.append(x["c"][2][0])
            for v in x.values():
                walk(v)
    walk(json.loads(subprocess.run([PANDOC, "-f", "gfm", "-t", "json"], input=md, capture_output=True, text=True, encoding="utf-8").stdout)["blocks"])
    return out


for label, md in (("a list item", "- Exhibit\n\n      [Record](https://archive.example/record)\n"),
                  ("a numbered item", "1. Exhibit\n\n       [Record](https://archive.example/record)\n"),
                  ("a block quote", ">     [Record](https://archive.example/record)\n"),
                  ("a quoted list item", "> - Exhibit\n>\n>       [Record](https://archive.example/record)\n"),
                  ("an item opened with a tab", "-\tExhibit\n\n\t    [Record](https://archive.example/record)\n")):
    doc, rels, err = convert(md)
    check(doc is not None and links_of(doc, rels) == [] and "[Record](https://archive.example/record)" in text_of(doc) and pandoc_links(md) in (None, []),
          "(4.6) indented code nested in %s is code, as Pandoc shows it: printed as written, no hyperlink (%s)" % (label, (links_of(doc, rels), pandoc_links(md)) if doc else err))
for label, md in (("a tabbed list item's paragraph", "-\tExhibits\n\n      [Record](https://archive.example/record)\n"),
                  ("a list item's second paragraph", "- Exhibit\n\n  [Record](https://archive.example/record)\n"),
                  ("a quoted paragraph", "> See\n> [Record](https://archive.example/record)\n"),
                  ("a paragraph's indented continuation line", "Para line\n    [Record](https://archive.example/record)\n"),
                  ("a quoted paragraph's indented continuation line", "> Para\n>     [Record](https://archive.example/record)\n")):
    doc, rels, err = convert(md)
    check(doc is not None and [g[1] for g in links_of(doc, rels)] == ["https://archive.example/record"] and pandoc_links(md) in (None, ["https://archive.example/record"]),
          "(4.6) and %s is text, as Pandoc shows it: a hyperlink (%s)" % (label, (links_of(doc, rels), pandoc_links(md)) if doc else err))
md = "See [*Fern v. `Pines`*](https://archive.example/f?q=No.), 411 F.3d 40.\n"
doc, rels, err = convert(md)
check(doc is not None and links_of(doc, rels) == [("Fern v. Pines", "https://archive.example/f?q=No.", "External")] and pandoc_links(md) in (None, ["https://archive.example/f?q=No."]),
      "(4.6) a link whose words hold a code span keeps its Markdown destination exactly, as Pandoc does: no trimmed bare address (%s)" % (links_of(doc, rels) if doc else err))
md = "See [Fern v. `Pines`][f].\n\n[f]: https://archive.example/f?q=No.\n"
doc, rels, err = convert(md)
check(doc is not None and links_of(doc, rels) == [("Fern v. Pines", "https://archive.example/f?q=No.", "External")], "(4.6) so does a reference-style one (%s)" % (links_of(doc, rels) if doc else err))
md = "See [a](https://h.example/X&notarealentity;Y), [b](https://h.example/X&not;Y), [c](https://h.example/X&#0;Y) and [d](https://h.example/X&#x41;Y).\n"
doc, rels, err = convert(md)
want = ["https://h.example/X&notarealentity;Y", "https://h.example/X¬Y", "https://h.example/X�Y", "https://h.example/XAY"]
check(doc is not None and [g[1] for g in links_of(doc, rels)] == want and pandoc_links(md) in (None, want),
      "(4.6) character references decoded as Pandoc decodes them: an unknown name stays as written (%s)" % ([ascii(g[1]) for g in links_of(doc, rels)] if doc else err))


def timed_build(n):
    md = "The clerk entered the order.\n" * n
    t0 = time.time()
    md2docx.build(md, "")
    return time.time() - t0


t1, t4 = timed_build(1000), timed_build(4000)
check(t4 < 1.0 and t4 < 8 * max(t1, 0.01), "(4.6) a hard-wrapped paragraph of 4,000 lines converts in linear time (1,000 lines %.3fs, 4,000 lines %.3fs)" % (t1, t4))
md = "See [Fern](https://archive.example/f) and `a\nb` and [Lark\nv. Reed](https://archive.example/l).\nNext line.\n"
doc, rels, err = convert(md)
check(doc is not None and [g[1] for g in links_of(doc, rels)] == ["https://archive.example/f", "https://archive.example/l"] and len(ET.fromstring(doc).findall(".//" + W + "p")) == 2,
      "(4.6) the joins are the same as before: lines a span runs across are one paragraph, the next line its own (%s)" % (links_of(doc, rels) if doc else err))

print("fifth review: fenced code nested in a container; many links in one paragraph")
# A fenced block opened inside a block quote or a list item is code, as Pandoc reads it: a link in
# it is printed as written, never a hyperlink.
for label, md in (("a block quote", "> ```\n> [Alder](https://press.example/not-a-link)\n> ```\n"),
                  ("a list item", "- Example:\n\n  ```\n  [Alder](https://press.example/not-a-link)\n  ```\n"),
                  ("a numbered item, tilde fence", "1. Example:\n\n   ~~~\n   [Alder](https://press.example/not-a-link)\n   ~~~\n"),
                  ("a quoted list item, never closed", "> - Example:\n>\n>   ```\n>   <https://press.example/not-a-link> and https://press.example/bare\n"),
                  ("a block quote, the definition it holds", "> ```\n> [r]: https://press.example/not-a-link\n> ```\n\nSee [Alder][r].\n"),
                  ("a block quote, an address in the info string", "> ~~~ https://press.example/not-a-link\n> text\n> ~~~\n")):
    doc, rels, err = convert(md)
    check(doc is not None and links_of(doc, rels) == [] and "press.example/not-a-link" in text_of(doc) and pandoc_links(md) in (None, []),
          "(5.6) a fenced block in %s is code, as Pandoc shows it: printed as written, no hyperlink (%s)" % (label, (links_of(doc, rels), pandoc_links(md)) if doc else err))
md = "> ```\n> code\n> ```\n> See [Alder](https://press.example/a).\n\n- ```\n  x\n  ```\n- See [Lark](https://press.example/l).\n"
doc, rels, err = convert(md)
check(doc is not None and [g[1] for g in links_of(doc, rels)] == ["https://press.example/a", "https://press.example/l"] and pandoc_links(md) in (None, ["https://press.example/a", "https://press.example/l"]),
      "(5.6) control: a link after the nested fence closes is a hyperlink again, as Pandoc shows it (%s)" % (((links_of(doc, rels), pandoc_links(md)) if doc else err),))


def timed_links(n):
    md = " ".join("[Order %d](https://court.example/o%d)" % (k, k) for k in range(n)) + "\n"
    t0 = time.time()
    md2docx.build(md, "")
    return time.time() - t0


l4, l16 = timed_links(400), timed_links(1600)
check(l16 < 8 * max(l4, 0.005), "(5.6) one paragraph of 1,600 links builds in about four times the time of 400, not sixteen (400: %.3fs, 1,600: %.3fs)" % (l4, l16))
md2docx.build(" ".join("[Order %d](https://court.example/o%d) `c%d`" % (k, k, k) for k in range(50)) + "\n", "")
check(len(md2docx.LINKS) == 50 and md2docx.LINKS[49][1] == "https://court.example/o49", "(5.6) and every one of them is a hyperlink, code spans between them (%d)" % len(md2docx.LINKS))

print("sixth review: the lines of a code block are printed as written")
# Inside a fence (at the top level or in a list item or quotation) or an indented code block, a
# numbered line stays numbered, underscores and asterisks stay, and '---' is text, not a rule.
CODE_BODY = ["12. No permit is required.", "FORM_CODE_A and *not emphasis* and __x__", "---", "- not a bullet", "# not a heading"]
for label, md, lead in (("a list item's fence", "- Example:\n\n  ```\n%s\n  ```\n", "  "),
                        ("a quotation's fence", "> ```\n%s\n> ```\n", "> "),
                        ("a top-level fence", "```\n%s\n```\n", ""),
                        ("a top-level tilde fence", "~~~\n%s\n~~~\n", ""),
                        ("an indented code block", "Before.\n\n%s\n", "    ")):
    md = md % "\n".join(lead + x for x in CODE_BODY)
    doc, rels, err = convert(md)
    ok = doc is not None
    paras = ["".join(t.text or "" for t in p.iter(W + "t")) for p in ET.fromstring(doc).iter(W + "p")] if ok else []
    check(ok and all(x in paras for x in CODE_BODY) and "w:pBdr" not in doc and "•" not in text_of(doc)
          and 'w:val="ListNumber"' not in doc and doc.count('w:val="ListBullet"') == (1 if lead == "  " else 0) and 'w:val="Heading1"' not in doc and "<w:i/>" not in doc and "<w:b/>" not in doc,
          "(6.7) %s: each line printed as written, no list, rule, heading or emphasis made of it (%s)" % (label, [ascii(p) for p in paras] if ok else err))
doc, rels, err = convert("- Example:\n\n  ```\n  [Alder](https://press.example/x) and https://press.example/y\n  ```\n\nThen *after* the fence, 12 items.\n")
check(doc is not None and links_of(doc, rels) == [] and "[Alder](https://press.example/x) and https://press.example/y" in text_of(doc) and "<w:i/>" in doc,
      "(6.7) control: a link in such a block is still no hyperlink, and emphasis after the block is read again (%s)" % (links_of(doc, rels) if doc else err))

print("seventh review: a code block's fences, blank lines and trailing spaces")
# A closing fence is indented at most three spaces (CommonMark, Pandoc): one indented four or more is
# a line of the block, and the block runs on. Blank lines and trailing white space inside a code
# block are part of it and are kept. Pandoc's GFM reader was run on each input when the tests were
# written: every line listed is in one code block, in the order given.
def paras_of(doc):
    return ["".join(t.text or "" for t in p.iter(W + "t")) for p in ET.fromstring(doc).iter(W + "p")]


for label, md, want in (
        ("a tilde fence 'closed' by four spaces and '~~~'", "~~~\nfirst\n    ~~~\n12. The order is binding.\n~~~\n", ["~~~", "first", "    ~~~", "12. The order is binding.", "~~~"]),
        ("a backtick fence 'closed' by four spaces", "```\nfirst\n    ```\n12. The order is binding.\n```\n", ["```", "first", "    ```", "12. The order is binding.", "```"]),
        ("a fence 'closed' by six spaces and a longer run", "~~~\nfirst\n      ~~~~\n- not a bullet\n~~~\n", ["~~~", "first", "      ~~~~", "- not a bullet", "~~~"]),
        ("a fence 'closed' by a tab", "~~~\nfirst\n\t~~~\n# not a heading\n~~~\n", ["~~~", "first", "\t~~~", "# not a heading", "~~~"])):
    doc, rels, err = convert(md)
    paras = paras_of(doc) if doc else []
    check(doc is not None and paras == want and "•" not in text_of(doc) and 'w:val="Heading1"' not in doc and 'w:val="ListBullet"' not in doc,
          "(7.9) %s: the block runs on to the real closing fence, every line printed as written (%s)" % (label, [ascii(p) for p in paras] if doc else err))
doc, rels, err = convert("~~~\nfirst\n   ~~~\n12. The order is binding.\n")
paras = paras_of(doc) if doc else []
check(doc is not None and paras[:3] == ["~~~", "first", "~~~"] and any(p.startswith("•") for p in paras),
      "(7.9) control: a closing fence indented three spaces closes the block, and the next line is read again (%s)" % ([ascii(p) for p in paras],))
for label, md, want in (
        ("a blank line inside a fence", "```\nfirst\n\nthird\n```\n", ["```", "first", "", "third", "```"]),
        ("trailing spaces inside a fence", "```\nfirst  \nthird\t\n```\n", ["```", "first  ", "third\t", "```"]),
        ("two blank lines and a line of spaces inside a fence", "~~~\na\n\n   \n\nb\n~~~\n", ["~~~", "a", "", "   ", "", "b", "~~~"]),
        ("a blank line inside an indented code block", "Before.\n\n    first\n\n    third  \n\nAfter.\n", ["Before.", "first", "", "third  ", "After."]),
        ("a blank line inside a list item's fence", "- Example:\n\n  ```\n  first\n\n  third\n  ```\n", ["Example:", "```", "first", "", "third", "```"])):
    doc, rels, err = convert(md)
    paras = paras_of(doc) if doc else []
    check(doc is not None and paras == want, "(7.9) %s: kept (%s)" % (label, [ascii(p) for p in paras] if doc else err))
doc, rels, err = convert("Before.\n\n    code\n\n\n\nAfter.\n")
paras = paras_of(doc) if doc else []
check(paras == ["Before.", "code", "After."], "(7.9) control: blank lines after an indented code block are not part of it (%s)" % ([ascii(p) for p in paras],))
# The reading of reference definitions follows the same fences: a definition-shaped line after a
# fence 'closed' by four spaces is inside the block and defines nothing.
for close in ("    ```", "     ```", "\t```"):
    doc, rels, err = convert("See [Alder][a].\n\n```\nfirst\n%s\n\n[a]: https://press.example/alder\n```\n" % close)
    check(doc is not None and links_of(doc, rels) == [], "(7.9) a definition after a fence 'closed' by %r defines nothing: no hyperlink (%s)" % (close, links_of(doc, rels) if doc else err))
doc, rels, err = convert("See [Alder][a].\n\n```\nfirst\n   ```\n\n[a]: https://press.example/alder\n")
check(doc is not None and [l[:2] for l in links_of(doc, rels)] == [("Alder", "https://press.example/alder")], "(7.9) control: after a fence closed by three spaces the definition counts (%s)" % (links_of(doc, rels) if doc else err))


def pandoc_code(md):
    """The text of each code block Pandoc's GFM reader reads from md, or None without pandoc."""
    if not PANDOC:
        return None
    import json
    out = []

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            if x.get("t") == "CodeBlock":
                out.append(x["c"][1])
            for v in x.values():
                walk(v)
    walk(json.loads(subprocess.run([PANDOC, "-f", "gfm", "-t", "json"], input=md, capture_output=True, text=True, encoding="utf-8").stdout)["blocks"])
    return out


# The same inputs read by Pandoc, where installed: the lines between the fences (spaces for a tab
# aside, which Pandoc expands) are the block's text.
for md in ("~~~\nfirst\n    ~~~\n12. The order is binding.\n~~~\n", "```\nfirst\n\nthird\n```\n", "```\nfirst  \nthird \n```\n", "~~~\na\n\n   \n\nb\n~~~\n"):
    pc = pandoc_code(md)
    doc, rels, err = convert(md)
    mine = paras_of(doc)[1:-1] if doc else None
    check(pc is None or pc == ["\n".join(mine)], "(7.9) Pandoc reads the same block from %r (%s, %s)" % (md, pc, mine))

print("a document with no link is unchanged")
MD ="# Venue for Claims\n\nThe rule is **settled** in *Alpha v. Beta*, 500 U.S. 1 (1991).[^1]\n\n- a `code` item\n1. numbered\n\n> quoted\n\n---\n\n[^1]: *Id.* at 2; see snake_case_word and a [bracket] (paren) and [sic](1990).\n"
check(hashlib.sha256(md2docx.build(MD, "Title").encode()).hexdigest() == "4d37ce801fb37e26b0bc8a25819052cbbd3e9374675482026d3f18fae80b2365",
      "document.xml is byte for byte what plugin 1.6.43's converter wrote")
check(md2docx.document_rels() == md2docx.DOC_RELS and hashlib.sha256(md2docx.DOC_RELS.encode()).hexdigest() == "3c88d29deb60d83e15c90dc5517753df9d7f5784873aa28ffd5f8102940cb0e1",
      "and so is the relationships part")
check('xmlns:r=' not in md2docx.build(MD, "Title"), "the relationships namespace is declared only when there is a link")
md2docx.build("[x](https://example.org/x)", "")
md2docx.build(MD, "Title")
check(md2docx.document_rels() == md2docx.DOC_RELS, "a link in an earlier document does not carry over to the next")

print("\n%d FAILED" % fails if fails else "\nall passed")
sys.exit(1 if fails else 0)

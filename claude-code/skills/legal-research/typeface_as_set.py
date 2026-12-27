#!/usr/bin/env python3
"""Typeface findings shown as the draft sets them (1.6.55).

A typeface finding (proofread's Typeface section, cite-check's Citation form > Typeface) gives
its passage as a plain 'find' string: the text with the <i>/<sc>/<caps> markup taken out, so
the author can find it with Cmd+F in Word. The report shows that string as code, all in roman
type, so the reader cannot see WHICH letters or punctuation are italic. This module finds the
same passage in the extractor's marked-up copy of the draft (fulltext_fmt.txt, written by
proofread's extract_proof.py and cite-check's extract_cites.py) and gives it back 'as set':

  * as_set: the passage with its typeface tags, cut from the marked-up line and written in one
    canonical form (tags in the order i, sc, caps; a stretch's tags opened at its start and
    closed at its end);
  * markdown: the passage rendered for a Markdown report (render_markdown());
  * check: a checksum over the finding's id, find string and location, as_set, markdown and the
    run tag (--run-tag), so a workflow that has an agent run this script and copy its output
    back can tell that the output belongs to that finding in that run and was not retyped.

The check is unkeyed, and the run tag stands on the command line the agent runs, so an agent that
set out to alter a result could recompute it: the rendering is trusted only as far as the one
agent that runs the script copies its output faithfully (review, 2026-12-25). What the check does
catch is an agent that retypes, drops or reorders characters, or copies a result to another
finding or from another run.

Nothing is invented: a passage that is not on the line its location names (or, when no line
carries that label, that does not stand exactly once in the draft), that stands there more than
once with different typefaces, or whose line cannot be read, gets a status and no as_set. The
workflows then show no 'as set' text for that finding.

The Markdown convention (stated once in the report, KEY below):
  * italic letters and digits: Markdown emphasis, *Smith v. Jones*;
  * italic punctuation at either end of an italic stretch, or an italic stretch with no letter
    or digit in it, which italics cannot show: a label, ⟨italic: ,⟩;
  * small capitals: ⟨small caps: Harv. L. Rev.⟩; Word's All caps setting: ⟨all caps: …⟩
    (both, where both are set: ⟨small caps, all caps: …⟩), with the letters as typed;
  * white space at either end of a formatted stretch is shown outside the mark;
  * everything else is roman, escaped so that no character of the draft's text can start
    Markdown or HTML formatting: \\ ` * _ [ ] < > & | ~ $ ^ # each take a backslash;
  * and escaped so that a reader with smart punctuation shows it as the draft has it (1.6.56):
    every straight quotation mark (" and ') takes a backslash, and so does every hyphen in a run
    of two or more (--, ---) and every full stop in a run of three or more (...). A reader that
    turns straight quotes curly, -- and --- into dashes and ... into an ellipsis (CommonMark's
    smart option, which cmark applies to text but never to an escaped character) otherwise shows
    characters the draft does not hold. A single hyphen, two full stops and curly quotes or real
    dashes in the draft are left as they are.
A passage holding one of the label brackets (⟨ ⟩) or the reserved brackets (⟦ ⟧) is not
rendered (status 'unrenderable'), so a label can never be confused with the draft's own text.

The workflows carry a JavaScript copy of parse / render / check between the markers
'typeface as set: shared block'; test_typeface_as_set.py checks that the copies in
proofread.workflow.js and cite-check.workflow.js are identical and agree with this module.

Usage:
    python3 typeface_as_set.py [--run-tag <tag>] --items <hex>
    python3 typeface_as_set.py --fmt <fulltext_fmt.txt> [--run-tag <tag>] --items <hex>
    python3 typeface_as_set.py --fmt <fulltext_fmt.txt> [--run-tag <tag>] --items-file <items.json>

--items is the UTF-8 bytes of a JSON list, written in hexadecimal, so that no character of a
draft ever stands on a command line (WIN9): [{"id": "1", "location": "n.12", "find": "..."}], or
{"fmt": "<fulltext_fmt.txt>", "items": [...]} so that the marked-up copy's path is not on the
command line either (the workflows do this; second review, 2026-12-25: a Windows path's
backslashes, or a $ in a folder name, then need no quoting). --fmt and a path in the items are
not both given.
--run-tag is up to 32 letters, digits, '-' or '_' (default empty).
Prints {"results": [{"id", "status", "as_set", "markdown", "check"}]} as ASCII JSON (other
characters as \\u escapes, so nothing invisible, such as a no-break space, is lost when an agent
copies it); status is 'ok', 'not-found', 'ambiguous', 'unreadable' or 'unrenderable', and only
'ok' carries as_set, markdown and check. Exit status 2, with {"error": ...}, for unusable items or an unreadable file.
Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata

TAG_RE = re.compile(r"<(/?)(i|sc|caps)>")
ORDER = ("i", "sc", "caps")
LABEL = {"i": "italic", "sc": "small caps", "caps": "all caps"}
# White space that ends a formatted stretch (shown outside its mark). Listed, not str.isspace(),
# so the JavaScript copy uses exactly the same characters.
WS = frozenset(" \t\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008"
               "\u2009\u200a\u202f\u205f\u3000")
ESCAPE = frozenset("\\`*_[]<>&|~$^#\"'")
# Runs that smart punctuation redraws, and the length from which a run is escaped, every character
# of it: -- and --- become dashes, ... an ellipsis (1.6.56). A run never crosses from one formatted
# stretch to the next without a mark or white space between them, so each piece is escaped alone.
SMART_RUNS = {"-": 2, ".": 3}
RESERVED = frozenset("\u27e8\u27e9\u27e6\u27e7")    # ⟨ ⟩ (labels) and ⟦ ⟧ (reserved)
LINE_LABEL = re.compile(r"^\[([^\]\n]*)\] ")
HEADING = re.compile(r"^#{1,6} ")
DISPLAYS = re.compile(r"^\(displays (?:ALL CAPS|SMALL CAPS)\) ")

KEY = ("_As set:_ beside a typeface finding's find string (plain, for Cmd+F) is the same passage "
       "as the draft sets it. Italic letters are shown in italics; italic punctuation, which "
       "italics cannot show, is marked \u27e8italic: ,\u27e9; small capitals are marked "
       "\u27e8small caps: \u2026\u27e9 and Word's All caps setting \u27e8all caps: \u2026\u27e9. "
       "Everything else is roman.")


def strip_tags(tagged: str) -> str:
    return TAG_RE.sub("", tagged)


def parse(tagged: str):
    """[(text, frozenset(props))] for a tagged string, adjacent stretches with the same props
    merged; None if a tag is closed that is not open, opened twice, or left open."""
    segs: list[list] = []
    active: list[str] = []
    pos = 0

    def add(text):
        if not text:
            return
        props = frozenset(active)
        if segs and segs[-1][1] == props:
            segs[-1][0] += text
        else:
            segs.append([text, props])

    for m in TAG_RE.finditer(tagged):
        add(tagged[pos:m.start()])
        name = m.group(2)
        if m.group(1):
            if name not in active:
                return None
            active.remove(name)
        else:
            if name in active:
                return None
            active.append(name)
        pos = m.end()
    add(tagged[pos:])
    if active:
        return None
    return [(t, p) for t, p in segs]


def canonical(segs) -> str:
    out = []
    for text, props in segs:
        tags = [t for t in ORDER if t in props]
        out.append("".join("<%s>" % t for t in tags) + text + "".join("</%s>" % t for t in reversed(tags)))
    return "".join(out)


def _chars(tagged: str):
    """[(char, props)] for a tagged line, or None if the tags do not balance."""
    segs = parse(tagged)
    if segs is None:
        return None
    return [(ch, props) for text, props in segs for ch in text]


def _merge(chars):
    segs: list[list] = []
    for ch, props in chars:
        if segs and segs[-1][1] == props:
            segs[-1][0] += ch
        else:
            segs.append([ch, props])
    return [(t, p) for t, p in segs]


def fmt_lines(fmt_text: str):
    """[(label or None, tagged body)] for each line of a fulltext_fmt.txt."""
    out = []
    for line in fmt_text.split("\n"):
        line = line.rstrip("\r")
        if not line.strip() or line.startswith("====="):
            continue
        m = LINE_LABEL.match(line)
        if m:
            label, body = m.group(1).strip(), line[m.end():]
        else:
            h = HEADING.match(line)
            label, body = None, line[h.end():] if h else line
        d = DISPLAYS.match(body)
        if d:
            body = body[d.end():]
        out.append((label, body))
    return out


def locate(lines, location: str, find: str):
    """(status, as_set or None): the find string's stretch of the marked-up text.

    When a line carries the label `location`, only that line (or those lines) is searched, and
    every occurrence there must be set the same way; words that are not there get nothing, even
    if they stand elsewhere in the draft (review, 2026-12-25). Only when no line carries the label
    (a heading, or a label the extractor does not write) is the whole draft searched, and then
    the words must stand in it exactly once."""
    if not find:
        return "not-found", None
    loc = (location or "").strip()

    def occurrences(scope):
        found, unreadable = [], False
        for _, body in scope:
            chars = _chars(body)
            if chars is None:
                if find in strip_tags(body):
                    unreadable = True
                continue
            plain = "".join(c for c, _ in chars)
            i = plain.find(find)
            while i != -1:
                found.append(canonical(_merge(chars[i:i + len(find)])))
                i = plain.find(find, i + 1)
        return found, unreadable

    here = [ln for ln in lines if ln[0] is not None and ln[0] == loc]
    whole = not here
    found, unreadable = occurrences(lines if whole else here)
    if unreadable:
        return "unreadable", None
    if not found:
        return "not-found", None
    if len(set(found)) > 1 or (whole and len(found) > 1):
        return "ambiguous", None
    return "ok", found[0]


def _is_word_char(ch: str) -> bool:
    return unicodedata.category(ch)[0] in "LNM"


def _esc(text: str) -> str:
    out, i = [], 0
    while i < len(text):
        c = text[i]
        if c in SMART_RUNS:
            j = i
            while j < len(text) and text[j] == c:
                j += 1
            out.append(("\\" + c if j - i >= SMART_RUNS[c] else c) * (j - i))
            i = j
        else:
            out.append("\\" + c if c in ESCAPE else c)
            i += 1
    return "".join(out)


def _split_ws(text: str):
    a = 0
    while a < len(text) and text[a] in WS:
        a += 1
    b = len(text)
    while b > a and text[b - 1] in WS:
        b -= 1
    return text[:a], text[a:b], text[b:]


def _italic(core: str) -> str:
    a = 0
    while a < len(core) and not _is_word_char(core[a]):
        a += 1
    if a == len(core):
        return "\u27e8italic: " + _esc(core) + "\u27e9"
    b = len(core)
    while not _is_word_char(core[b - 1]):
        b -= 1
    lead, mid, trail = core[:a], core[a:b], core[b:]
    return (("\u27e8italic: " + _esc(lead) + "\u27e9") if lead else "") + "*" + _esc(mid) + "*" + \
        (("\u27e8italic: " + _esc(trail) + "\u27e9") if trail else "")


def render_markdown(segs):
    """The Markdown for parsed segments (parse()), or None when the text holds a reserved
    bracket."""
    out = []
    for text, props in segs:
        text = text.replace("\r", " ").replace("\n", " ")
        if any(c in RESERVED for c in text):
            return None
        if not props:
            out.append(_esc(text))
            continue
        lead, core, trail = _split_ws(text)
        if not core:
            out.append(_esc(text))
            continue
        body = _italic(core) if "i" in props else _esc(core)
        labels = [LABEL[t] for t in ("sc", "caps") if t in props]
        if labels:
            body = "\u27e8" + ", ".join(labels) + ": " + body + "\u27e9"
        out.append(_esc(lead) + body + _esc(trail))
    return "".join(out)


RUN_TAG_RE = re.compile(r"[A-Za-z0-9_-]{0,32}")


def check_value(*fields: str) -> str:
    """FNV-1a (32 bits) over the code points of the fields joined by U+0001, as 8 hex digits.
    A result's check is check_value(id, find, location, as_set, markdown, run_tag)."""
    h = 0x811C9DC5
    for ch in "\u0001".join(fields):
        h ^= ord(ch)
        h = (h * 0x01000193) & 0xFFFFFFFF
    return "%08x" % h


def run(fmt_text: str, items, run_tag: str = ""):
    lines = fmt_lines(fmt_text)
    results = []
    for it in items:
        item_id, location, find = (str(it.get(k, "")) for k in ("id", "location", "find"))
        status, as_set = locate(lines, location, find)
        res = {"id": item_id, "status": status}
        if as_set is not None:
            md = render_markdown(parse(as_set))
            if md is None:
                res["status"] = "unrenderable"
            else:
                res["as_set"] = as_set
                res["markdown"] = md
                res["check"] = check_value(item_id, find, location, as_set, md, run_tag)
        results.append(res)
    return {"results": results}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Typeface findings shown as the draft sets them.")
    ap.add_argument("--fmt", help="the extractor's fulltext_fmt.txt (or give it in the items)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--items", help="hex of the UTF-8 bytes of a JSON list of {id, location, find}")
    src.add_argument("--items-file", help="a JSON file holding that list")
    ap.add_argument("--run-tag", default="", help="the run's tag, folded into every check")
    a = ap.parse_args(argv)
    if not RUN_TAG_RE.fullmatch(a.run_tag):
        print(json.dumps({"error": "unusable run tag: up to 32 letters, digits, '-' or '_'"}))
        return 2
    try:
        if a.items is not None:
            items = json.loads(bytes.fromhex(a.items.strip()).decode("utf-8"))
        else:
            with open(a.items_file, encoding="utf-8") as f:
                items = json.load(f)
        fmt_path = a.fmt
        if isinstance(items, dict):
            if not isinstance(items.get("fmt"), str) or a.fmt is not None:
                raise ValueError("an object needs a 'fmt' path, and then no --fmt")
            fmt_path, items = items["fmt"], items.get("items")
        if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
            raise ValueError("the items must be a JSON list of objects")
        if not fmt_path:
            raise ValueError("no marked-up copy: give --fmt or a 'fmt' path in the items")
    except (ValueError, OSError, UnicodeDecodeError) as e:
        print(json.dumps({"error": "unusable items: %s" % e}))
        return 2
    try:
        with open(fmt_path, encoding="utf-8") as f:
            fmt_text = f.read()
    except OSError as e:
        print(json.dumps({"error": "cannot read the marked-up text: %s" % e}))
        return 2
    print(json.dumps(run(fmt_text, items, a.run_tag)))
    return 0


if __name__ == "__main__":
    # python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helper beside us needs it
    import os
    _here = os.path.dirname(os.path.realpath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    use_utf8()
    sys.exit(main())

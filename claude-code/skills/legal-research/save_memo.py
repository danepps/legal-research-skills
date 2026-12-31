#!/usr/bin/env python3
"""Save a finished legal-research run's memo to a Markdown file without retyping it.

The workflow assembles the final memo itself (the draft plus applied edits plus the appendix
sections) and returns it in its result. The run's completion notification names an
<output-file> holding that result as JSON. This script copies the memo out of that file into the
destination, so the orchestrating session never has to emit the memo's text a second time: on a
session model whose use is metered, retyping a finished memo is the largest avoidable cost of
delivering it, and a retyped memo can drift from the one that was cite-checked.

    save_memo.py <task output file> <destination.md> [--header TEXT] [--footer TEXT]

--header TEXT  inserted directly under the memo's first "# " title line (the Topic/Date/By block).
               A "Label: value" line the memo already carries there under a label the header
               also gives (the draft sometimes writes its own "By:" line) is replaced, not
               duplicated; the summary lists each line replaced.
--footer TEXT  appended at the very end after a "---" rule (the Production details block)
--header-file FILE, --footer-file FILE
               the same text read from a UTF-8 file (WIN9): the SKILL writes the block with the
               Write tool and passes its path, so no shell changes its quotation marks, `$` or
               backticks. A byte-order mark and one final line break are dropped, nothing else
               (utf8_stdio.read_text_file). Giving --header and --header-file together (or the
               footer pair) is an error, exit status 2.

It never overwrites: if the destination exists it stops with exit status 2. It prints a JSON
summary (path, size, exitState, counts, how Finalize ran, edits still to apply by hand) and
nothing of the memo itself. Exit status 1 means no memo could be found in the output file, in
which case fall back to writing the memo from the notification's inline result.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def find_result(data):
    """The workflow's return value: under "result" in the task output (as an object or as a JSON
    string), or the whole document when the file is the bare result."""
    seen = 0
    while isinstance(data, (dict, str)) and seen < 4:
        seen += 1
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                return None
            continue
        if isinstance(data.get("memo"), str):
            return data
        data = data.get("result")
    return None


LABEL = re.compile(r"^([A-Za-z][A-Za-z ]{0,30}):(\s|$)")


def code_hosts(text: str, hosts) -> str:
    """text with each mention of an excluded host (the settings' excludedSources), or a subdomain of
    one, with or without a scheme and path, put in inline code where it is not in inline code
    already. The settings line (settingsLine) names the hosts, and a GFM reader would make a bare
    'www.example.org' in the footer a link to the excluded site, added after the link check (ST1).
    With no hosts the text is returned as it is."""
    hosts = [h for h in (hosts or []) if isinstance(h, str) and re.fullmatch(r"[a-z0-9.-]+", h)]
    if not hosts or not text:
        return text
    alt = "|".join(re.escape(h) for h in sorted(hosts, key=len, reverse=True))
    pat = re.compile(r"(`+).*?\1|(?<![A-Za-z0-9.@/:-])((?:[A-Za-z][A-Za-z0-9+.-]*://)?(?:[A-Za-z0-9-]+\.)*(?:%s)(?!\.?[A-Za-z0-9-])"
                     r"(?:[/?#][^\s<>`]*[^\s<>`.,;:!?)\]'\"])?)" % alt, re.I | re.S)
    return pat.sub(lambda m: m.group(0) if m.group(1) else "`%s`" % m.group(2), text)


def with_header_footer(memo: str, header: str, footer: str):
    """Returns (text, the memo's own header lines that the header replaced)."""
    text = memo.rstrip("\n") + "\n"
    replaced = []
    if header.strip():
        lines = text.split("\n")
        at = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
        block = header.strip("\n").split("\n")
        if at is None:
            lines = block + [""] + lines
        else:
            rest = lines[at + 1:]
            while rest and not rest[0].strip():
                rest = rest[1:]
            # The memo's own "Label: value" lines directly under the title: one whose label the
            # header also gives is dropped (first live run, 2026-11-16: the draft wrote its own
            # "By:" line and the saved memo had two); the others stay, below the header.
            given = {m.group(1).strip().lower() for m in map(LABEL.match, block) if m}
            kept = []
            while rest and LABEL.match(rest[0]):
                line = rest.pop(0)
                (replaced if LABEL.match(line).group(1).strip().lower() in given else kept).append(line)
            while rest and not rest[0].strip():
                rest = rest[1:]
            lines = lines[: at + 1] + [""] + block + ([""] + kept if kept else []) + [""] + rest
        text = "\n".join(lines)
    if footer.strip():
        text = text.rstrip("\n") + "\n\n---\n\n" + footer.strip("\n") + "\n"
    return text, replaced


# A memo's file name comes from its title (SKILL.md step 5), and a title can hold a character
# Windows does not allow in a file name, such as ":" or "?" (WIN5, hazard B11). On Windows those are
# replaced in the last part of the destination; on macOS and Linux, where they are allowed, the name
# is used as given. The JSON summary's "path" is the file actually written.
ON_WINDOWS = sys.platform == "win32"
WINDOWS_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# Device names Windows reserves, in any case, alone or "followed immediately by an extension"
# ("NUL.txt and NUL.tar.gz are both equivalent to NUL"), per Microsoft's "Naming Files, Paths, and
# Namespaces". COM and LPT take a digit 1 to 9 or one of the superscript digits ¹ ² ³ (U+00B9,
# U+00B2, U+00B3), which that page says Windows also reads as digits. A space or dot before the
# first dot ("CON .md") is treated the same way, to be safe: that page does not say how Windows
# reads such a name, and renaming it costs nothing. CONIN$ and CONOUT$ are not on that page; they
# are added because Python 3.13's os.path.isreserved counts them as reserved on Windows.
WINDOWS_RESERVED = re.compile("(?:CON(?:IN\\$|OUT\\$)?|PRN|AUX|NUL|(?:COM|LPT)[1-9\u00b9\u00b2\u00b3])[ .]*", re.I)


def windows_safe_name(name: str) -> str:
    """name with the characters Windows refuses in a file name replaced: ": " reads as " - ", a "?"
    is dropped, any other is "-"; a trailing space or dot (also refused), before the extension or
    after it, is dropped; and a reserved device name ("CON", "nul", "COM1", "LPT\u00b9", with or
    without an extension) gets a "_" after it, so "CON.md" is saved as "CON_.md"."""
    name = name.rstrip(" .") or "memo"
    stem, dot, ext = name.rpartition(".") if "." in name.lstrip(".") else (name, "", "")
    stem = re.sub(r"\s*:\s*", " - ", stem).replace("?", "")
    stem = WINDOWS_FORBIDDEN.sub("-", stem).rstrip(" .") or "memo"
    first, sep, rest = stem.partition(".")
    if WINDOWS_RESERVED.fullmatch(first):
        stem = first.rstrip(" .") + "_" + sep + rest
    return stem + dot + WINDOWS_FORBIDDEN.sub("-", ext)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("output_file", help="the <output-file> path from the workflow's completion notification")
    ap.add_argument("destination", help="the .md file to create (must not exist)")
    ap.add_argument("--header", help="text to insert under the title line")
    ap.add_argument("--footer", help="text to append after a --- rule")
    ap.add_argument("--header-file", help="UTF-8 file holding the header text (in place of --header)")
    ap.add_argument("--footer-file", help="UTF-8 file holding the footer text (in place of --footer)")
    a = ap.parse_args(argv)
    from utf8_stdio import text_argument  # imported here so that importing this module needs no path set-up
    try:
        header = text_argument(a.header, a.header_file, "--header", "--header-file") or ""
        footer = text_argument(a.footer, a.footer_file, "--footer", "--footer-file") or ""
    except (OSError, ValueError) as e:
        ap.error(str(e))

    src = Path(a.output_file).expanduser()
    dest = Path(a.destination).expanduser()
    if ON_WINDOWS and windows_safe_name(dest.name) != dest.name:
        dest = dest.with_name(windows_safe_name(dest.name))
    try:
        raw = src.read_text(encoding="utf-8")
    except OSError as e:
        print(json.dumps({"saved": False, "error": "cannot read the output file: %s" % e}))
        return 1
    try:
        result = find_result(json.loads(raw))
    except ValueError:
        result = None
    if not result or not result["memo"].strip():
        print(json.dumps({"saved": False, "error": "no memo found in the output file; write it from the notification's inline result instead"}))
        return 1
    if dest.exists():
        print(json.dumps({"saved": False, "error": "destination already exists; choose another name: %s" % dest}))
        return 2

    # The hosts the settings excluded go in inline code in the header and footer (ST1); with no
    # settings, or none excluded, both are used as given.
    excluded = ((result.get("settings") or {}).get("excludedSources") or []) if isinstance(result.get("settings"), dict) else []
    text, replaced = with_header_footer(result["memo"], code_hosts(header, excluded), code_hosts(footer, excluded))
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "x", encoding="utf-8") as fh:
        fh.write(text)

    fin = result.get("finalize") or {}
    unapplied = fin.get("unappliedEdits") or []
    print(json.dumps({
        "saved": True,
        "path": str(dest),
        "characters": len(text),
        "lines": text.count("\n"),
        "replacedHeaderLines": replaced,
        "exitState": result.get("exitState"),
        "degradation": result.get("degradation") or [],
        "counts": result.get("counts") or {},
        "finalizeModel": fin.get("model"),
        "callIn": fin.get("callIn"),
        "callInAuthorities": fin.get("callInAuthorities") or [],
        "unappliedEdits": unapplied,
        "next": ("apply the %d unapplied edit(s) to the saved file by hand, then remove the "
                 "'Changes not made automatically' note from its Limits section" % len(unapplied)) if unapplied else "",
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    # python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
    import os
    import sys
    _here = os.path.dirname(os.path.realpath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    use_utf8()
    sys.exit(main())

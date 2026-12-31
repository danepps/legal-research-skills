#!/usr/bin/env python3
"""Check a skill's settings against skill_settings.json (ticket ST1).

A user adjusts how a skill works by choosing values for a short, fixed list of settings that
skill_settings.json defines: a choice from a list, a short list of web host names, or one short
text of style preferences. Nothing a user supplies is code, and no setting can turn off a check.
This module loads the definition and checks a settings object against it, returning the
normalized settings (every setting present, the default where none was given) or a list of
problems, each naming the setting.

    skill_settings.py check <skill> <settings.json>   check the JSON object in the file
    skill_settings.py show <skill>                     print the skill's entry of the definition

`check` prints one JSON object, {"ok": true, "settings": {...}, "line": "..."} or
{"ok": false, "problems": [...]}, and exits 1 when there are problems. `line` is the line the
memo's production details carry: the settings that differ from their defaults, with house notes
named and never quoted ('' when every setting is at its default).

The rules, which the legal-research workflow applies in the same words (its copy of the
definition is checked against the file by test_skill_settings.py):
- settings absent or null: every setting at its default. Anything else must be an object.
- an unknown setting name is refused; a setting given as null takes its default.
- a refusal never repeats any part of the value given: it names the setting, the rule broken and
  at most a position (an entry's number, a character's or a line's).
- choice: exactly one of the listed values.
- hostList: a list of host names, at most maxItems after lower-casing and dropping repeats.
  A host is letters, digits, hyphens and dots, with at least one dot, each part starting and
  ending with a letter or digit: no scheme, path, port, space or wildcard. It also excludes its
  subdomains. Refused too: an IP address, a public suffix such as co.uk, and a host in the
  definition's protectedHosts (the sites the bundled checks call), a subdomain of one or a
  domain one belongs to.
- text: line breaks become "\\n" and spaces and line breaks at either end are dropped. The length
  and the number of line breaks are checked first, and nothing else is looked at when either is
  over its limit. Then an allowlist: ASCII letters and digits, the Latin-1 letters (U+00C0 to
  U+00FF but for the multiplication and division signs), space, line break, . , ; : ' " ( ) ? ! &,
  the section sign, curly single and double quotation marks, and a hyphen only alone between two
  letters or digits. Any other character is refused. Then, on text that passed the allowlist:
  a name whose last dot is followed by one of the definition's webEndings (com, org, edu and the
  like) that ends the word, www and a dot, a tool's name in any case and with spaces inside (web fetch, web search, tool search,
  bash, powershell, the read, write, edit or agent tool, mcp, select:), a line that starts like a
  shell command, and a line in capitals that ends with a colon (like the prompts' headings). The
  text is placed in one prompt, inside a marked block, and never in a shell command.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

# python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it
_here = os.path.dirname(os.path.realpath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)

DEFINITION = Path(__file__).resolve().with_name("skill_settings.json")

HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+")
HOST_MAX = 253
# A name that is only a public suffix of the kind 'co.uk' or 'gov.au': excluding it would exclude a
# whole country's sites of that kind.
PUBLIC_SUFFIX = re.compile(r"(?:ac|co|com|edu|gob|gov|govt|ltd|mil|net|nic|nom|or|org|plc|sch)\.[a-z]{2}")
# The text checks (M1). Each pattern is written so that Python's re and JavaScript's RegExp read it
# the same way: classes spelled out, no flags, no \b, no \s. The patterns after the allowlist run
# on the lower-cased text (TEXT_HEADING on the text as given), and only once it has passed the
# allowlist, so they never see a character outside it.
TEXT_ALLOWED = re.compile("[A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff \n.,;:'\"()?!&\u00a7\u2018\u2019\u201c\u201d-]")
TEXT_HYPHEN = re.compile("-(?:[^A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff]|$)|(?:^|[^A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff])-")
# A web name: a letter or digit, a dot and a web ending from the definition's webEndings that ends
# the word (so 'S.Ct.', 'F.Supp.' and 'Cal.App.4th' are not one). An apostrophe and letters after
# the ending continue the word ('Gov't', 'Int'l'), but a possessive 's' does not ('example.com's').
# Built from the list by text_name.
WORD = "a-z0-9\u00df-\u00f6\u00f8-\u00ff"


def text_name(endings: list) -> "re.Pattern":
    return re.compile("[%s]\\.(?:%s)(?![%s]|['\u2019](?!s(?![%s]))[%s])|www *\\." % (WORD, "|".join(endings), WORD, WORD, WORD))
TEXT_TOOL = re.compile("w *e *b *f *e *t *c *h|w *e *b *s *e *a *r *c *h|t *o *o *l *s *e *a *r *c *h|p *o *w *e *r *s *h *e *l *l"
                       "|(?:^|[^a-z0-9\u00df-\u00f6\u00f8-\u00ff])(?:b *a *s *h|m *c *p)(?:[^a-z0-9\u00df-\u00f6\u00f8-\u00ff]|$)"
                       "|(?:^|[^a-z0-9\u00df-\u00f6\u00f8-\u00ff])(?:read|write|edit|agent|notebook *edit) *tool|s *e *l *e *c *t *:"
                       "|(?:^|\n) *(?:sudo|curl|wget|python3?|py|node|npm|npx|pip3?|git|rm|cd|cat|sh|zsh|cmd|powershell|pwsh)(?: |$|\n)")
TEXT_HEADING = re.compile("(?:^|\n)[^a-z\u00df-\u00f6\u00f8-\u00ff\n]*[A-Z\u00c0-\u00d6\u00d8-\u00de][^a-z\u00df-\u00f6\u00f8-\u00ff\n]*: *(?:\n|$)")


def load_definition(path: Path | str | None = None) -> dict:
    return json.loads(Path(path or DEFINITION).read_text(encoding="utf-8"))


def skill_entry(skill: str, definition: dict | None = None) -> dict:
    definition = definition if definition is not None else load_definition()
    skills = definition.get("skills") or {}
    if skill not in skills:
        raise KeyError("no settings are defined for %r (defined: %s)" % (skill, ", ".join(sorted(skills))))
    return skills[skill]


def _text(name: str, spec: dict, value, problems: list) -> str | None:
    if not isinstance(value, str):
        problems.append("settings.%s must be a string" % name)
        return None
    t = value.replace("\r\n", "\n").replace("\r", "\n").strip(" \n")
    # Length and line count first: no pattern runs on text over either limit.
    n = len(t)
    if n > spec["maxLength"]:
        problems.append("settings.%s is %d characters long; at most %d" % (name, n, spec["maxLength"]))
        return None
    breaks = t.count("\n")
    if breaks > spec["maxLineBreaks"]:
        problems.append("settings.%s has %d line breaks; at most %d" % (name, breaks, spec["maxLineBreaks"]))
        return None
    # The allowlist, one character (code point) at a time.
    for i, c in enumerate(t, 1):
        if not TEXT_ALLOWED.fullmatch(c):
            problems.append("settings.%s: character %d is not allowed (house notes hold only letters, digits, spaces, line "
                            "breaks, the punctuation . , ; : ' \" ( ) ? ! & and the section sign, curly quotation marks, and "
                            "a hyphen alone between two letters or digits)" % (name, i))
            return None
    m = TEXT_HYPHEN.search(t) or re.search("--", t)
    if m:
        problems.append("settings.%s: character %d is a hyphen that is not alone between two letters or digits" % (
            name, (m.start() if m.group(0)[0] == "-" else m.start() + 1) + 1))
        return None
    low, bad = t.lower(), False
    m = text_name(spec["webEndings"]).search(low)
    if m:
        problems.append("settings.%s: at character %d it reads as a web address (a name whose last dot is followed by a web "
                        "ending such as com or org, or www and a dot); it holds style preferences only" % (name, m.start() + 1))
        bad = True
    m = TEXT_TOOL.search(low)
    if m:
        problems.append("settings.%s: at character %d it names a tool or reads as a command; it holds style preferences only"
                        % (name, m.start() + 1))
        bad = True
    m = TEXT_HEADING.search(t)
    if m:
        problems.append("settings.%s: line %d is in capitals and ends with a colon, like a heading of the prompts" % (
            name, t[:m.start() + (1 if m.group(0)[0] == "\n" else 0)].count("\n") + 1))
        bad = True
    return None if bad else t


def _hosts(name: str, spec: dict, value, problems: list) -> list | None:
    if not isinstance(value, list):
        problems.append('settings.%s must be a list of web host names, such as ["example.com"]' % name)
        return None
    out, bad = [], False
    protected = spec["protectedHosts"]
    for n, h in enumerate(value, 1):
        if not isinstance(h, str):
            problems.append("settings.%s: entry %d is not a string" % (name, n))
            bad = True
            continue
        if len(h) > HOST_MAX or not HOST.fullmatch(h):
            problems.append("settings.%s: entry %d is not a host name (letters, digits, hyphens and dots, with at least one "
                            "dot; no scheme, path, port, space or wildcard)" % (name, n))
            bad = True
            continue
        h = h.lower()
        if h.rsplit(".", 1)[1].isdigit():
            problems.append("settings.%s: entry %d is an IP address; give a host name" % (name, n))
            bad = True
            continue
        if PUBLIC_SUFFIX.fullmatch(h):
            problems.append("settings.%s: entry %d is a public suffix (such as co.uk), which would exclude a whole country's "
                            "sites of that kind" % (name, n))
            bad = True
            continue
        if any(h == p or p.endswith("." + h) or h.endswith("." + p) for p in protected):
            problems.append("settings.%s: entry %d names a site the run's own checks need, so it cannot be excluded (the "
                            "protected hosts are %s; neither they, their subdomains nor the domains they belong to can be "
                            "excluded)" % (name, n, ", ".join(protected)))
            bad = True
            continue
        if h not in out:
            out.append(h)
    if len(out) > spec["maxItems"]:
        problems.append("settings.%s lists %d hosts; at most %d" % (name, len(out), spec["maxItems"]))
        bad = True
    return None if bad else out


def check(skill: str, settings, definition: dict | None = None) -> tuple[dict | None, list]:
    """(normalized settings, []) or (None, problems). Each problem names its setting."""
    specs = skill_entry(skill, definition)["settings"]
    names = [s["name"] for s in specs]
    out = {s["name"]: (list(s["default"]) if isinstance(s["default"], list) else s["default"]) for s in specs}
    if settings is None:
        return out, []
    if not isinstance(settings, dict):
        return None, ['settings must be an object of named settings, as in {"audience": "lawStudent"}']
    problems: list = []
    unknown = sum(1 for key in settings if key not in names)
    if unknown:
        problems.append("settings: %s (the settings are %s)" % (
            "1 name given is not a setting" if unknown == 1 else "%d names given are not settings" % unknown, ", ".join(names)))
    for spec in specs:
        name = spec["name"]
        if name not in settings or settings[name] is None:
            continue
        value = settings[name]
        if spec["type"] == "choice":
            allowed = [v["value"] for v in spec["values"]]
            if isinstance(value, str) and value in allowed:
                out[name] = value
            else:
                problems.append("settings.%s must be one of %s" % (name, ", ".join(allowed)))
        elif spec["type"] == "hostList":
            got = _hosts(name, spec, value, problems)
            if got is not None:
                out[name] = got
        elif spec["type"] == "text":
            got = _text(name, spec, value, problems)
            if got is not None:
                out[name] = got
        else:
            raise ValueError("skill_settings.json: setting %s has an unknown type %r" % (name, spec["type"]))
    return (None, problems) if problems else (out, [])


def settings_line(skill: str, normalized: dict, definition: dict | None = None) -> str:
    """The production-details line: each setting that differs from its default, by its label.
    House notes are named, never quoted. '' when every setting is at its default."""
    parts = []
    for spec in skill_entry(skill, definition)["settings"]:
        name, value = spec["name"], normalized.get(spec["name"], spec["default"])
        if value == spec["default"]:
            continue
        if spec["type"] == "choice":
            label = next(v["label"] for v in spec["values"] if v["value"] == value)
            parts.append("%s: %s" % (spec["label"].lower(), label.lower()))
        elif spec["type"] == "hostList":
            parts.append("%s: %s" % (spec["label"].lower(), ", ".join(value)))
        elif spec["type"] == "text":
            parts.append("%s were given (not quoted here)" % spec["label"].lower())
    return ("Settings (where they differ from the defaults): " + "; ".join(parts) + ".") if parts else ""


def _utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        enc = (getattr(stream, "encoding", None) or "").lower().replace("-", "").replace("_", "")
        if enc != "utf8" and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def main(argv: list) -> int:
    if len(argv) == 3 and argv[0] == "check":
        try:
            settings = json.loads(Path(argv[2]).read_text(encoding="utf-8-sig"))  # a byte-order mark is read past
            normalized, problems = check(argv[1], settings)
        except (OSError, ValueError, KeyError) as e:
            print(json.dumps({"ok": False, "problems": [str(e)]}, ensure_ascii=False))
            return 1
        if problems:
            print(json.dumps({"ok": False, "problems": problems}, ensure_ascii=False))
            return 1
        print(json.dumps({"ok": True, "settings": normalized, "line": settings_line(argv[1], normalized)}, ensure_ascii=False))
        return 0
    if len(argv) == 2 and argv[0] == "show":
        try:
            print(json.dumps(skill_entry(argv[1]), ensure_ascii=False, indent=2))
        except KeyError as e:
            print(str(e), file=sys.stderr)
            return 1
        return 0
    print(__doc__.split("\n\n")[2], file=sys.stderr)
    return 2


if __name__ == "__main__":
    from utf8_stdio import use_utf8
    use_utf8()
    sys.exit(main(sys.argv[1:]))

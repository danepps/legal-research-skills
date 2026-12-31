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
- choice: exactly one of the listed values.
- hostList: a list of host names, at most maxItems after lower-casing and dropping repeats.
  A host is letters, digits, hyphens and dots, with at least one dot, each part starting and
  ending with a letter or digit: no scheme, path, port, space or wildcard. It also excludes its
  subdomains.
- text: line breaks become "\\n" and spaces and line breaks at either end are dropped. Refused when
  longer than maxLength characters, with more than maxLineBreaks line breaks, or holding a web
  address, a file path, a control or invisible character, a backtick, a run of three = - < or >
  (the prompts' block markers), or something that reads as an instruction to a tool (a tool's
  name, or a line that starts like a shell command). It is placed in one prompt, inside a marked
  block, and never in a shell command.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

DEFINITION = Path(__file__).resolve().with_name("skill_settings.json")

HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+")
HOST_MAX = 253
# A name that is only a public suffix of the kind 'co.uk' or 'gov.au': excluding it would exclude a
# whole country's sites of that kind.
PUBLIC_SUFFIX = re.compile(r"(?:ac|co|com|edu|gob|gov|govt|ltd|mil|net|nic|nom|or|org|plc|sch)\.[a-z]{2}")
# The text checks. Each pattern is written so that Python's re and JavaScript's RegExp read it
# the same way: ASCII classes spelled out, no \b, no \s, no case folding.
TEXT_CHARS = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff`]|={3}|-{3}|<{3}|>{3}")
TEXT_WEB = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://|(?:^|[^A-Za-z0-9_])www\.")
TEXT_PATH = re.compile("(?:^|[ \n\u00a0\u2000-\u200a\u3000\"'(\\[<{])(?:[/\\\\][^ \n]|~[/\\\\])|(?:^|[^A-Za-z0-9_])[A-Za-z]:[/\\\\]")
TEXT_TOOL = re.compile(r"(?:^|[^A-Za-z0-9_])(?:ToolSearch|WebFetch|WebSearch|Bash|PowerShell)(?:[^A-Za-z0-9_]|$)|mcp__|select:"
                       r"|(?:^|\n) *(?:\$ |#!|sudo |curl |wget |python |python3 |py -3 |powershell |cmd /c )")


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
    bad = False
    n = len(t)
    if n > spec["maxLength"]:
        problems.append("settings.%s is %d characters long; at most %d" % (name, n, spec["maxLength"]))
        bad = True
    breaks = t.count("\n")
    if breaks > spec["maxLineBreaks"]:
        problems.append("settings.%s has %d line breaks; at most %d" % (name, breaks, spec["maxLineBreaks"]))
        bad = True
    if TEXT_WEB.search(t):
        problems.append("settings.%s contains a web address; it holds style preferences only and may not point to a page" % name)
        bad = True
    if TEXT_PATH.search(t):
        problems.append("settings.%s contains a file path; it holds style preferences only and may not point to a file" % name)
        bad = True
    if TEXT_CHARS.search(t):
        problems.append("settings.%s contains a character or sequence it may not hold (a control or invisible character, "
                        "a backtick, or a run of three =, -, < or >)" % name)
        bad = True
    if TEXT_TOOL.search(t):
        problems.append("settings.%s reads as an instruction to a tool (it names a tool, or a line starts like a shell "
                        "command); it holds style preferences only" % name)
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
    for key in settings:
        if key not in names:
            problems.append('settings: "%s" is not a setting (the settings are %s)' % (str(key)[:40], ", ".join(names)))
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
            settings = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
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
    _utf8()
    sys.exit(main(sys.argv[1:]))

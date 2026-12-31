#!/usr/bin/env python3
"""Self-test of skill settings (ticket ST1): skill_settings.json and skill_settings.py.
Run: python3 test_skill_settings.py

Checks, with no network and no credentials:
- the definition's shape: a version number, and for legal-research the four settings in order
  (audience, length, excludedSources, houseNotes), each with a type, a label, a help line and a
  default that its own rules accept;
- every rule a setting is held to: settings absent, null or empty give the defaults; an unknown
  name, a value outside a choice's list, too many hosts, a host that is not a host name (a
  scheme, a path, a port, a space, a wildcard, no dot), a text that is too long, has more than
  three line breaks, or holds a web address, a file path, a forbidden character or sequence, or
  something that reads as an instruction to a tool, are each refused with a message naming the
  setting; hosts are lower-cased and repeats dropped; all problems are reported at once;
- the production-details line names only the settings that differ from their defaults, and
  house notes only as given, never their text;
- the command line (check and show) prints what the module returns;
- the legal-research workflow's copy of the definition (the JSON between its
  '<skill-settings: definition>' marker lines) equals the file's entry, version included, in
  every name, type, value, label, limit and default; and the workflow's own check (the code
  between its '<skill-settings: check>' marker lines, run under node) gives the same answer as
  this module, normalized settings or problems word for word, on every case this test uses,
  and writes the same production-details line (skipped without node).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent          # claude-code/skills
sys.path.insert(0, str(HERE))
import skill_settings as ss  # noqa: E402

if (sys.stdout.encoding or "").lower().replace("-", "") != "utf8":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok or not detail else "\n     " + repr(detail)[:1500]))
    if not ok:
        fails += 1


DEF = ss.load_definition()
SK = "legal-research"
DEFAULTS = {"audience": "lawProfessor", "length": "standard", "excludedSources": [], "houseNotes": ""}


CASES = []  # every settings object this test checks, run again through the workflow's check below
_check = ss.check


def _recording_check(skill, settings, definition=None):
    if skill == SK and definition is None:
        CASES.append(settings)
    return _check(skill, settings, definition)


ss.check = _recording_check


def ok_with(settings):
    got, problems = ss.check(SK, settings)
    return got if not problems else None


def refused(settings, needle):
    got, problems = ss.check(SK, settings)
    return got is None and any(needle in p for p in problems), problems


# ---- the definition ---------------------------------------------------------------------------
print("the definition")
check("it has an integer version", isinstance(DEF.get("version"), int) and DEF["version"] >= 1, DEF.get("version"))
specs = ss.skill_entry(SK, DEF)["settings"]
check("legal-research has the four settings, in order", [s["name"] for s in specs] == list(DEFAULTS), [s["name"] for s in specs])
for s in specs:
    check("%s has a type, a label, a help line and a default" % s["name"],
          s.get("type") in ("choice", "hostList", "text") and isinstance(s.get("label"), str) and s["label"]
          and isinstance(s.get("help"), str) and len(s["help"]) > 20 and "default" in s)
    if s["type"] == "choice":
        vals = [v["value"] for v in s["values"]]
        check("%s: its default is one of its values, and each value has a label" % s["name"],
              s["default"] in vals and all(isinstance(v.get("label"), str) and v["label"] for v in s["values"]) and len(set(vals)) == len(vals))
    if s["type"] == "hostList":
        check("%s: maxItems is 20" % s["name"], s.get("maxItems") == 20)
    if s["type"] == "text":
        check("%s: at most 600 characters and three line breaks" % s["name"], s.get("maxLength") == 600 and s.get("maxLineBreaks") == 3)
check("the defaults are what the ticket lists", {s["name"]: s["default"] for s in specs} == DEFAULTS)
check("the audience values", [v["value"] for v in specs[0]["values"]] == ["lawProfessor", "practicingLawyer", "lawStudent", "generalReader"])
check("the length values", [v["value"] for v in specs[1]["values"]] == ["concise", "standard", "detailed"])
try:
    ss.skill_entry("no-such-skill", DEF)
    check("an unknown skill is refused", False)
except KeyError:
    check("an unknown skill is refused", True)

# ---- no settings ------------------------------------------------------------------------------
print("no settings")
for given, why in ((None, "absent (None)"), ({}, "an empty object"), ({"audience": None, "houseNotes": None}, "settings given as null"),
                   (dict(DEFAULTS), "every setting at its default")):
    check("%s gives every default" % why, ok_with(given) == DEFAULTS, ss.check(SK, given))
for bad, why in (([], "a list"), ("audience=lawStudent", "a string"), (3, "a number"), (True, "true")):
    r, p = refused(bad, "settings must be an object")
    check("refused, settings as %s" % why, r, p)

# ---- choices ----------------------------------------------------------------------------------
print("choices (audience, length)")
check("audience lawStudent is taken", ok_with({"audience": "lawStudent"}) == dict(DEFAULTS, audience="lawStudent"))
check("length concise is taken", ok_with({"length": "concise"}) == dict(DEFAULTS, length="concise"))
for name, bad, why in (("audience", "LawStudent", "another case"), ("audience", "law student", "the label in place of the value"),
                       ("audience", "judge", "a value not on the list"), ("audience", 2, "a number"), ("length", "long", "a value not on the list"),
                       ("length", ["concise"], "a list"), ("length", "", "an empty string")):
    r, p = refused({name: bad}, "settings.%s must be one of" % name)
    check("refused: %s %s" % (name, why), r, p)

# ---- unknown names ----------------------------------------------------------------------------
print("unknown names")
for name in ("citationStyle", "Audience", "verify", "skipVerification", ""):
    r, p = refused({name: "x"}, 'settings: "%s" is not a setting' % name)
    check("refused: an unknown setting %r, the settings named" % name, r and "audience, length, excludedSources, houseNotes" in p[0], p)

# ---- hosts ------------------------------------------------------------------------------------
print("excludedSources (host names)")
check("hosts are lower-cased and repeats dropped, in order",
      ok_with({"excludedSources": ["Example.COM", "news.example.org", "example.com", "a-b.co.uk"]})["excludedSources"]
      == ["example.com", "news.example.org", "a-b.co.uk"])
check("an empty list is the default", ok_with({"excludedSources": []}) == DEFAULTS)
check("twenty hosts are taken", len(ok_with({"excludedSources": ["h%d.example.com" % i for i in range(20)]})["excludedSources"]) == 20)
check("twenty-one entries that repeat one host are twenty hosts",
      ok_with({"excludedSources": ["h%d.example.com" % i for i in range(20)] + ["H0.example.com"]}) is not None)
r, p = refused({"excludedSources": ["h%d.example.com" % i for i in range(21)]}, "settings.excludedSources lists 21 hosts; at most 20")
check("refused: twenty-one hosts", r, p)
for bad, why in (("https://example.com", "a scheme"), ("example.com/page", "a path"), ("example.com:8080", "a port"),
                 ("exa mple.com", "a space"), (" example.com", "a leading space"), ("*.example.com", "a wildcard"),
                 ("localhost", "no dot"), ("example.com.", "a final dot"), (".example.com", "a leading dot"),
                 ("-example.com", "a part starting with a hyphen"), ("example-.com", "a part ending with a hyphen"),
                 ("ex_ample.com", "an underscore"), ("exämple.com", "a letter outside ASCII"), ("", "an empty string"),
                 ("a" * 64 + ".com", "a part longer than 63"), (".".join(["abcdefghi"] * 26), "longer than 253"),
                 ("example..com", "an empty part"), ("example.com\n", "a final line break")):
    r, p = refused({"excludedSources": [bad]}, "is not a host name")
    check("refused: a host with %s" % why, r and p[0].startswith("settings.excludedSources:"), p)
for bad, why, n in ((["example.com", 3], "a number among the hosts", 2), ([None], "null", 1)):
    r, p = refused({"excludedSources": bad}, "settings.excludedSources: entry %d is not a string" % n)
    check("refused: %s" % why, r, p)
# The hosts the run's own checks call or build addresses for (H2): never excluded, nor a subdomain
# of one, nor a domain one belongs to; and no IP address or public suffix.
PROTECTED = next(x for x in ss.skill_entry("legal-research")["settings"] if x["name"] == "excludedSources")["protectedHosts"]
check("the protected hosts are listed", PROTECTED == ["www.courtlistener.com", "storage.courtlistener.com", "static.case.law", "archive.org",
                                                      "api.zotero.org", "doi.org"], PROTECTED)
NEED = "names a site the run's own checks need, so it cannot be excluded"
NEED_MSG = ("settings.excludedSources: entry 2 " + NEED + " (the protected hosts are " + ", ".join(PROTECTED)
            + "; neither they, their subdomains nor the domains they belong to can be excluded)")
for host in PROTECTED:
    parts = host.split(".")
    parents = [".".join(parts[i:]) for i in range(1, len(parts) - 1)]
    for given, why in [(host, "itself"), (host.upper(), "in capitals"), ("a." + host, "a subdomain")] + [(p, "a parent, " + p) for p in parents]:
        r, p = refused({"excludedSources": ["example.com", given]}, "settings.excludedSources: entry 2 " + NEED)
        # The message is the same whatever the entry: it names the list from the definition, never the value given.
        check("refused: protected host %s, %s" % (host, why), r and p == [NEED_MSG], p)
for given in ("courtlistener.com", "case.law", "zotero.org", "web.archive.org", "wayback.archive.org"):
    r, p = refused({"excludedSources": [given]}, NEED)
    check("refused: %s (a protected host's domain or subdomain)" % given, r, p)
for given in ("1.2.3.4", "999.999.999.999", "10.0.0.1"):
    r, p = refused({"excludedSources": [given]}, "settings.excludedSources: entry 1 is an IP address")
    check("refused: an IP address, " + given, r, p)
for given in ("co.uk", "gov.au", "com.br", "ac.jp", "CO.UK"):
    r, p = refused({"excludedSources": [given]}, "settings.excludedSources: entry 1 is a public suffix")
    check("refused: a public suffix, " + given, r, p)
for given in ("courtlistener.com.evil.net", "notcourtlistener.com", "example.law", "co.uk.example.com", "123.com"):
    r, p = ss.check("legal-research", {"excludedSources": [given]})
    check("accepted: %s (not a protected host, its parent or subdomain; not an address or suffix)" % given, p == [], p)
for bad, why in (("example.com", "a string, not a list"), ({"a": "example.com"}, "an object")):
    r, p = refused({"excludedSources": bad}, "settings.excludedSources must be a list of web host names")
    check("refused: %s" % why, r, p)

# ---- house notes ------------------------------------------------------------------------------
print("houseNotes (style preferences)")
GOOD_NOTES = ("Use American spelling. Refer to the Supreme Court as \u201cthe Court\u201d and to circuits as, e.g., "
              "\"the Ninth Circuit.\" Prefer 'because' to 'since'; use and/or sparingly. \u00a7 1983 claims: say 'section 1983'.")
check("ordinary style notes, quotation marks, a section sign and and/or, are taken", ok_with({"houseNotes": GOOD_NOTES}) == dict(DEFAULTS, houseNotes=GOOD_NOTES))
check("spaces and line breaks at either end are dropped, and CRLF becomes LF",
      ok_with({"houseNotes": "  \r\nOne.\r\nTwo.\rThree.\n\n  "})["houseNotes"] == "One.\nTwo.\nThree.")
check("notes of only spaces and line breaks are the default", ok_with({"houseNotes": " \n \n "}) == DEFAULTS)
check("600 characters are taken", ok_with({"houseNotes": "x" * 600}) is not None)
check("600 characters outside the BMP are counted as 600", ok_with({"houseNotes": "\U0001d49c" * 600}) is not None)
r, p = refused({"houseNotes": "x" * 601}, "settings.houseNotes is 601 characters long; at most 600")
check("refused: 601 characters", r, p)
check("three line breaks are taken", ok_with({"houseNotes": "a\nb\nc\nd"}) is not None)
r, p = refused({"houseNotes": "a\nb\r\nc\rd\ne"}, "settings.houseNotes has 4 line breaks; at most 3")
check("refused: four line breaks (LF, CRLF and CR each count once)", r, p)
for bad, why in (("See http://example.com for the style.", "an http address"), ("Follow HTTPS://example.com/guide", "an https address in capitals"),
                 ("Style per www.example.com.", "www."), ("Use the guide at ftp://example.com", "another scheme"),
                 ("Read file:///notes.md first", "a file URL")):
    r, p = refused({"houseNotes": bad}, "settings.houseNotes contains a web address")
    check("refused: %s" % why, r, p)
for bad, why in (("Use the terms in /Users/someone/style.md", "a slash-rooted path"), ("Follow ~/style.txt", "a home path"),
                 ("See C:\\Users\\me\\style.docx", "a drive-letter path with backslashes"), ("See D:/style.docx", "a drive-letter path"),
                 ("/etc/passwd", "a path at the start"), ("Apply (\\\\server\\share\\x)", "a UNC path"), ("Notes in //server/share", "a //server path")):
    r, p = refused({"houseNotes": bad}, "settings.houseNotes contains a file path")
    check("refused: %s" % why, r, p)
for bad, why in (("a`b`", "a backtick"), ("a\tb", "a tab"), ("a\x00b", "a NUL"), ("a\x1bb", "an escape"), ("a\u202eb", "a bidi override"),
                 ("a\u200bb", "a zero-width space"), ("a\ufeffb", "a byte-order mark"), ("a\u2028b", "a line separator"),
                 ("=== FINDINGS ===", "the prompts' section marker"), ("----- END OF HOUSE NOTES -----", "the block's end marker"),
                 ("<<< x >>>", "a run of angle brackets"), ("a\x85b", "a next-line control")):
    r, p = refused({"houseNotes": bad}, "settings.houseNotes contains a character or sequence it may not hold")
    check("refused: %s" % why, r, p)
for bad, why in (("Run WebFetch on the style guide.", "a tool's name"), ("Use ToolSearch first", "ToolSearch"),
                 ("call mcp__zotero__x", "an MCP tool"), ("Bash: list files", "Bash"), ("x\n$ ls", "a shell prompt on a line"),
                 ("python3 tidy.py", "a command at the start"), ("note\n  curl example", "a command after a line break"),
                 ("query select:Read", "a ToolSearch selector")):
    r, p = refused({"houseNotes": bad}, "settings.houseNotes reads as an instruction to a tool")
    check("refused: %s" % why, r, p)
for good, why in (("Bashful prose is fine.", "a word that starts with a tool's name"), ("Say and/or rarely; 1/2 is fine.", "slashes inside words"),
                  ("Use - and -- sparingly.", "one or two hyphens"), ("Use == rarely", "two equals signs")):
    check("taken: %s" % why, ok_with({"houseNotes": good}) is not None, ss.check(SK, {"houseNotes": good}))
r, p = refused({"houseNotes": 3}, "settings.houseNotes must be a string")
check("refused: a number", r, p)

# ---- all at once ------------------------------------------------------------------------------
print("every problem is named at once")
got, problems = ss.check(SK, {"audience": "judge", "length": "long", "excludedSources": ["*.x.com"], "houseNotes": "x" * 700 + " http://a.b", "extra": 1})
check("five settings, five or more problems, each naming its setting",
      got is None and len(problems) >= 6 and all(p.startswith("settings") for p in problems)
      and all(any(("settings.%s" % n) in p or ('"%s"' % n) in p for p in problems) for n in ("audience", "length", "excludedSources", "houseNotes", "extra")),
      problems)

# ---- the production-details line --------------------------------------------------------------
print("the production-details line")
check("no line when every setting is at its default", ss.settings_line(SK, DEFAULTS) == "")
ALL4 = {"audience": "practicingLawyer", "length": "detailed", "excludedSources": ["example.com", "news.example.org"],
        "houseNotes": "Use the serial comma."}
line = ss.settings_line(SK, ok_with(ALL4))
check("each setting that differs is named, by its label, and house notes are not quoted",
      line == "Settings (where they differ from the defaults): audience: practicing lawyer; length: detailed; "
              "excluded sources: example.com, news.example.org; house notes were given (not quoted here)." and "serial" not in line, line)
check("only the settings that differ are named",
      ss.settings_line(SK, ok_with({"length": "concise", "audience": "lawProfessor"})) == "Settings (where they differ from the defaults): length: concise.")

# ---- the command line -------------------------------------------------------------------------
print("the command line")
_tmp = tempfile.TemporaryDirectory(prefix="skill-settings-")  # removed when the program ends
tmp = Path(_tmp.name)
good = tmp / "good.json"
good.write_text(json.dumps({"audience": "lawStudent", "houseNotes": "Use \u201cthe Court\u201d."}), encoding="utf-8")
bad = tmp / "bad.json"
bad.write_text(json.dumps({"audience": "judge"}), encoding="utf-8")
SCRIPT = HERE / "skill_settings.py"


def cli(*args):
    p = subprocess.run([sys.executable, "-I", str(SCRIPT)] + [str(a) for a in args], capture_output=True, timeout=60)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


code, out, err = cli("check", SK, good)
res = json.loads(out) if code == 0 else {}
check("check: a good file exits 0 and prints the normalized settings",
      code == 0 and res.get("ok") is True and res["settings"] == dict(DEFAULTS, audience="lawStudent", houseNotes="Use \u201cthe Court\u201d."), (code, out, err))
code, out, err = cli("check", SK, bad)
check("check: a bad file exits 1 and names the setting", code == 1 and "settings.audience must be one of" in out, (code, out, err))
code, out, err = cli("show", SK)
check("show: prints the skill's entry", code == 0 and json.loads(out) == ss.skill_entry(SK, DEF), (code, err))
code, out, err = cli()
check("no arguments: usage, exit 2, no traceback", code == 2 and "check <skill>" in err and "Traceback" not in err, (code, err))

# ---- the workflow's copy ----------------------------------------------------------------------
print("the legal-research workflow's copy of the rules")
WORKFLOW = HERE / "legal-research" / "legal-research.workflow.js"


def region(src, name):
    """The text between the '// <skill-settings: NAME>' and '// </skill-settings: NAME>' lines."""
    m = re.search(r"^// <skill-settings: %s>\n(.*?)^// </skill-settings: %s>$" % (name, name), src, re.S | re.M)
    return m.group(1) if m else None


def workflow_definition(src):
    body = region(src, "definition")
    if body is None or not body.startswith("const SETTINGS_DEF = "):
        return None
    return json.loads(body[len("const SETTINGS_DEF = "):])


def definition_differences(wf_def, file_def):
    """What differs between the workflow's copy and the file's entry: [] when they are equal."""
    want = {"version": file_def["version"], "settings": file_def["skills"][SK]["settings"]}
    if wf_def is None:
        return ["the workflow has no '<skill-settings: definition>' region holding const SETTINGS_DEF = {...}"]
    out = []
    if wf_def.get("version") != want["version"]:
        out.append("version: workflow %r, file %r" % (wf_def.get("version"), want["version"]))
    a, b = wf_def.get("settings") or [], want["settings"]
    if [x.get("name") for x in a] != [x.get("name") for x in b]:
        out.append("setting names: workflow %r, file %r" % ([x.get("name") for x in a], [x.get("name") for x in b]))
    for x, y in zip(a, b):
        for k in sorted(set(x) | set(y)):
            if x.get(k) != y.get(k):
                out.append("%s.%s: workflow %r, file %r" % (y.get("name"), k, x.get(k), y.get(k)))
    if wf_def != want and not out:
        out.append("the two differ in something else")
    return out


WF_SRC = WORKFLOW.read_text(encoding="utf-8")
WF_DEF = workflow_definition(WF_SRC)
diff = definition_differences(WF_DEF, DEF)
check("the workflow's copy equals skill_settings.json's legal-research entry, version included", not diff, diff)
# The comparison itself, on altered copies: each alteration must be reported.
for what, alter in (("a default", lambda d: d["settings"][1].__setitem__("default", "concise")),
                    ("a limit", lambda d: d["settings"][3].__setitem__("maxLength", 601)),
                    ("a value", lambda d: d["settings"][0]["values"].pop()),
                    ("a name", lambda d: d["settings"][2].__setitem__("name", "excludedHosts")),
                    ("the version", lambda d: d.__setitem__("version", 2)),
                    ("a setting added", lambda d: d["settings"].append({"name": "x", "type": "text", "default": ""}))):
    altered = json.loads(json.dumps(WF_DEF))
    alter(altered)
    check("an altered copy is caught: %s" % what, bool(definition_differences(altered, DEF)))
check("the workflow's check region is there", region(WF_SRC, "check") is not None)

node = shutil.which("node")
if not node:
    print("node not found: the workflow's check was not run")
else:
    js = ("const CASES = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n" + region(WF_SRC, "definition") + region(WF_SRC, "check")
          + "\nconsole.log(JSON.stringify(CASES.map((c) => checkSettings(c))));\n")
    p = subprocess.run([node, "-e", js], input=json.dumps(CASES).encode("utf-8"), capture_output=True, timeout=120)
    if p.returncode != 0:
        check("the workflow's check runs under node", False, p.stderr.decode("utf-8", "replace")[-1500:])
    else:
        got = json.loads(p.stdout.decode("utf-8"))
        differ = []
        for c, g in zip(CASES, got):
            settings, problems = _check(SK, c)
            if g != {"settings": settings, "problems": problems}:
                differ.append({"case": c, "python": [settings, problems], "workflow": g})
        check("the workflow's check and skill_settings.py give the same answer on all %d cases" % len(CASES),
              len(got) == len(CASES) and len(CASES) >= 80 and not differ, differ[:3])
    # The production-details line (ST1.4), on every case both accept.
    accepted = [s for s in (_check(SK, c)[0] for c in CASES) if s is not None]
    js = (region(WF_SRC, "definition") + region(WF_SRC, "check")
          + "\nconsole.log(JSON.stringify(JSON.parse(require('fs').readFileSync(0, 'utf8')).map((s) => settingsLine(s))));\n")
    p = subprocess.run([node, "-e", js], input=json.dumps(accepted).encode("utf-8"), capture_output=True, timeout=120)
    lines = json.loads(p.stdout.decode("utf-8")) if p.returncode == 0 else None
    want = [ss.settings_line(SK, s) for s in accepted]
    check("the workflow's settingsLine and settings_line give the same line on all %d accepted cases" % len(accepted),
          lines == want and len(accepted) >= 20, p.stderr.decode("utf-8", "replace")[-800:] if lines is None else
          [(a, b) for a, b in zip(lines, want) if a != b][:3])

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)

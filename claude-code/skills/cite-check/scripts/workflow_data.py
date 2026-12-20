#!/usr/bin/env python3
"""Write the cite-check workflow's whole-draft lists into a DATA MODULE (T14, 1.6.41).

Before this, the lead session copied `ledger`, `secondaryCites` and, with support on,
`supportUnits` from the step-3 files into the Workflow call. Writing a tool call is model output:
on 2026-12-10 a partial pass over four notes spent about twelve and a half minutes writing a
305,064-character call, with nothing on the run page, before the workflow began. This script
writes those lists into a workflow script file instead, as one JSON literal; the lead passes its
path (`dataPath`) and the counts printed here (`dataCounts`), and cite-check.workflow.js loads it
with `workflow({ scriptPath: dataPath })`. The lists reach the workflow byte for byte as the
scripts wrote them, whatever the draft's size.

Usage:
    python3 workflow_data.py OUT --ledger LEDGER_ARGS.json [--support SUPPORT_ARGS.json]

LEDGER_ARGS.json is `citation_ledger.py --compact` output (`instances`, `secondary`);
SUPPORT_ARGS.json is `prepare_support_units.py --compact` output (`units`), given only when
support is on. OUT is created, never overwritten: an existing OUT is refused. The file is the
line `export const meta = {...}`, then `return ` and the JSON object, then a newline, written
with ASCII escapes so no character in a cite (U+2028 included) can end a line or the string.

Prints one JSON line: {"dataPath": "<absolute OUT>", "dataCounts": {"ledger": N,
"secondaryCites": M[, "supportUnits": K]}}. On Windows the printed dataPath is written with
forward slashes (C:/Users/me/x.workflow.js; 1.6.47), the only form the workflow accepts: its path
rule refuses a backslash. The file itself is written at the native absolute path. Stdlib only.
"""
import json
import os
import sys

META = ("export const meta = { name: 'cite-check-data', "
        "description: 'Lists for one cite-check run, written by workflow_data.py' }")
USAGE = "usage: workflow_data.py OUT --ledger LEDGER_ARGS.json [--support SUPPORT_ARGS.json]"


def fail(msg):
    sys.stderr.write("workflow_data.py: %s\n" % msg)
    return 2


def read_lists(path, keys):
    with open(path, encoding="utf-8") as f:
        obj = json.load(f)
    if not isinstance(obj, dict):
        raise ValueError("%s is not a JSON object" % path)
    out = []
    for k in keys:
        v = obj.get(k)
        if not isinstance(v, list):
            raise ValueError("%s has no list %r" % (path, k))
        out.append(v)
    return out


def printed_path(path, sep=os.sep):
    """The path as printed for dataPath: with forward slashes where the platform's separator is a
    backslash (Windows), else unchanged. Pure, so it can be tested on any platform."""
    return path.replace("\\", "/") if sep == "\\" else path


def main(argv):
    out_path, ledger_path, support_path = None, None, None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--ledger", "--support"):
            if i + 1 >= len(argv):
                return fail("%s needs a file\n%s" % (a, USAGE))
            if a == "--ledger":
                ledger_path = argv[i + 1]
            else:
                support_path = argv[i + 1]
            i += 2
            continue
        if a.startswith("--") or out_path is not None:
            return fail("unexpected argument %r\n%s" % (a, USAGE))
        out_path = a
        i += 1
    if not out_path or not ledger_path:
        return fail(USAGE)
    try:
        instances, secondary = read_lists(ledger_path, ("instances", "secondary"))
        data = {"ledger": instances, "secondaryCites": secondary}
        if support_path:
            (units,) = read_lists(support_path, ("units",))
            data["supportUnits"] = units
    except (OSError, ValueError) as e:
        return fail(str(e))
    text = META + "\nreturn " + json.dumps(data, ensure_ascii=True, separators=(",", ":")) + "\n"
    out_abs = os.path.abspath(out_path)
    try:
        with open(out_abs, "x", encoding="ascii", newline="\n") as f:  # exclusive: never overwrite
            f.write(text)
    except FileExistsError:
        return fail("%s already exists; it was not changed. Give a new file name." % out_abs)
    except OSError as e:
        return fail(str(e))
    print(json.dumps({"dataPath": printed_path(out_abs), "dataCounts": {k: len(v) for k, v in data.items()}}, ensure_ascii=False))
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
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Check an earlier memo before a follow-up research run reads it (priorMemo, 1.6.48).

The workflow script cannot open files, so its first agent runs this on the path given as
args.priorMemo and copies what it prints. A memo that is missing, is not a regular file, is
empty, is too large or is not UTF-8 text stops the run as an argument problem; the workflow
never skips it silently.

    prior_memo.py <absolute path of the earlier memo>

Prints one JSON object: {"ok": true, "path", "sha256", "bytes", "lines"} when the file can be
read, or {"ok": false, "path", "error"} when it cannot (exit status 1). The file is only read:
nothing here writes, moves or changes it.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import sys

MAX_BYTES = 8 * 1024 * 1024  # the Dubitante app's limit for an attached earlier memo


def check(path: str) -> dict:
    if not path or not os.path.isabs(path):
        return {"ok": False, "path": path, "error": "not an absolute path"}
    if not path.lower().endswith((".md", ".markdown")):
        return {"ok": False, "path": path, "error": "not a Markdown file (.md or .markdown)"}
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return {"ok": False, "path": path, "error": "no file at this path"}
    except OSError as e:
        return {"ok": False, "path": path, "error": "cannot be opened (%s)" % (e.strerror or e)}
    if not stat.S_ISREG(st.st_mode):
        return {"ok": False, "path": path, "error": "not a regular file"}
    if st.st_size == 0:
        return {"ok": False, "path": path, "error": "the file is empty"}
    if st.st_size > MAX_BYTES:
        return {"ok": False, "path": path, "error": "the file is larger than 8 MiB"}
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError as e:
        return {"ok": False, "path": path, "error": "cannot be read (%s)" % (e.strerror or e)}
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return {"ok": False, "path": path, "error": "not UTF-8 text"}
    if not text.strip():
        return {"ok": False, "path": path, "error": "the file holds only white space"}
    return {"ok": True, "path": path, "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data), "lines": text.count("\n") + (0 if text.endswith("\n") else 1)}


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: prior_memo.py <absolute path of the earlier memo>", file=sys.stderr)
        return 2
    out = check(argv[0])
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["ok"] else 1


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

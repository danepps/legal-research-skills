#!/usr/bin/env python3
"""Small file steps for the cite-check and proofread SKILL files, the same in every shell (WIN5).

The SKILL files used to run `cp ... && chmod a-w ...`, `shasum -a 256`, `$(date -u ...)` and
`cp -n`. Those work in macOS and Linux shells and in Git Bash, but not in PowerShell, and Git Bash
may lack `shasum`. On a Mac each command below gives the same result as the commands it replaces.

Usage:
    python3 file_tools.py snapshot <draft> <snapshot>
        Copy the draft to <snapshot> and write-protect the copy (the `chmod a-w` of before: the
        write bits are cleared for everyone; on Windows this sets the read-only attribute). Prints
        one JSON line: {"snapshot", "sha256", "read_only", "utc"}. Refuses (exit 1) when
        <snapshot> already exists, and never touches the draft.
    python3 file_tools.py snapshot --src-file <file> <snapshot>
        The same, with the draft's path read from <file> (C5): a path holding the draft's own
        name goes in a file written with the Write tool, because a shell changes a `$` or a
        backtick in a draft's file name even inside double quotation marks.
    python3 file_tools.py now
        Print the current UTC time as 2026-12-18T15:04:05Z (what `date -u +%Y-%m-%dT%H:%M:%SZ`
        printed).
    python3 file_tools.py now --local
        Print the local time and time zone as 2026-12-18 09:04 CST (what `date "+%Y-%m-%d %H:%M %Z"`
        printed; WIN8). Where the system gives no one-word ASCII abbreviation (Windows names the
        zone in full), its UTC offset: 2026-12-18 09:04 UTC-06:00.
    python3 file_tools.py copy-new <source> <destination>
        Copy only if <destination> does not exist (what `cp -n` did). Prints one JSON line,
        {"copied": <destination>}; when the destination exists, copies nothing and exits 1 with
        {"exists": <destination>}, so the caller can choose another name.
    python3 file_tools.py copy-new <source> --dst-file <file>
        The same, with the destination's path read from <file> (C5), for a destination named
        after the draft.
    python3 file_tools.py scratch
        Make a new, empty folder in the system's temporary folder for a workflow's scratchDir and
        print one JSON line, {"scratch": <its path>}, written with forward slashes on every system
        (C:/Users/me/AppData/Local/Temp/legal-research-k2j4x1). The workflows fall back to /tmp
        when no scratchDir is passed, and on Windows /tmp is C:\\tmp, which usually does not exist.

A path file is read as utf8_stdio.read_text_file reads a file of words (UTF-8; a byte-order mark
at the start and one final line break are dropped, nothing else). Output is ASCII JSON (any other
character is escaped), so it reads the same in every console. Stdlib only.
"""
import datetime
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

USAGE = __doc__.split("Usage:")[1].split("A path file is")[0]


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def zone_label(name, offset):
    """The zone as one ASCII word: its abbreviation (CST), or its UTC offset (UTC-06:00) where the
    system gives no abbreviation. Windows names a zone in full ('Central Standard Time',
    'Coordinated Universal Time'), and some systems in another script."""
    if name and name.isascii() and " " not in name:
        return name
    return "UTC%s:%s" % (offset[:3], offset[3:5])


def local_now():
    now = datetime.datetime.now().astimezone()
    return now.strftime("%Y-%m-%d %H:%M ") + zone_label(now.strftime("%Z"), now.strftime("%z"))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def emit(obj):
    print(json.dumps(obj))


def copy_exclusive(src, dst):
    """Copy src to dst, creating dst; raises FileExistsError if dst exists (no overwrite race)."""
    with open(src, "rb") as fin:
        opener = None
        if os.name == "posix":
            # Apply both the source permissions and the caller's umask at
            # creation. A later copymode could make a private copy public.
            mode = os.fstat(fin.fileno()).st_mode & 0o777
            opener = lambda path, flags: os.open(path, flags, mode)
        with open(dst, "xb", opener=opener) as fout:
            shutil.copyfileobj(fin, fout)
    if os.name == "nt":
        shutil.copymode(src, dst)  # Preserve the Windows read-only attribute.


def cmd_snapshot(src, dst):
    try:
        copy_exclusive(src, dst)
    except FileExistsError:
        print("file_tools.py snapshot: %s already exists; nothing copied (use a new name or folder)" % dst,
              file=sys.stderr)
        return 1
    mode = stat.S_IMODE(os.stat(dst).st_mode)
    os.chmod(dst, mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    emit({"snapshot": dst, "sha256": sha256(dst), "read_only": not os.access(dst, os.W_OK), "utc": utc_now()})
    return 0


def cmd_copy_new(src, dst):
    try:
        copy_exclusive(src, dst)
    except FileExistsError:
        emit({"exists": dst})
        return 1
    emit({"copied": dst})
    return 0


def cmd_scratch():
    emit({"scratch": Path(tempfile.mkdtemp(prefix="legal-research-")).as_posix()})
    return 0


def path_from_file(path_file):
    """The path written in path_file (--src-file, --dst-file), or None after saying why not."""
    from utf8_stdio import read_text_file
    try:
        path = read_text_file(path_file)
    except (OSError, ValueError) as e:
        print("file_tools.py: cannot read the path file %s (%s)" % (path_file, e), file=sys.stderr)
        return None
    if not path or "\n" in path:
        print("file_tools.py: the path file %s must hold one path, on one line" % path_file, file=sys.stderr)
        return None
    return path


def main(argv):
    if argv[:2] == ["snapshot", "--src-file"] and len(argv) == 4:
        src = path_from_file(argv[2])
        return 2 if src is None else cmd_snapshot(src, argv[3])
    if argv[:1] == ["copy-new"] and len(argv) == 4 and argv[2] == "--dst-file":
        dst = path_from_file(argv[3])
        return 2 if dst is None else cmd_copy_new(argv[1], dst)
    if argv[:1] == ["snapshot"] and len(argv) == 3:
        return cmd_snapshot(argv[1], argv[2])
    if argv == ["now"]:
        print(utc_now())
        return 0
    if argv == ["now", "--local"]:
        print(local_now())
        return 0
    if argv[:1] == ["copy-new"] and len(argv) == 3:
        return cmd_copy_new(argv[1], argv[2])
    if argv == ["scratch"]:
        return cmd_scratch()
    print("usage:" + USAGE, file=sys.stderr)
    return 2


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

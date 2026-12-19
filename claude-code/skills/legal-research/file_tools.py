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
    python3 file_tools.py scratch
        Make a new, empty folder in the system's temporary folder for a workflow's scratchDir and
        print one JSON line, {"scratch": <its path>}, written with forward slashes on every system
        (C:/Users/me/AppData/Local/Temp/legal-research-k2j4x1). The workflows fall back to /tmp
        when no scratchDir is passed, and on Windows /tmp is C:\\tmp, which usually does not exist.

Output is ASCII JSON (any other character is escaped), so it reads the same in every console.
Stdlib only.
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

USAGE = __doc__.split("Usage:")[1].split("Output is")[0]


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
    with open(src, "rb") as fin, open(dst, "xb") as fout:
        shutil.copyfileobj(fin, fout)
    shutil.copymode(src, dst)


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


def main(argv):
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
    sys.exit(main(sys.argv[1:]))

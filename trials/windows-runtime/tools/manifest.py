"""Snapshot a folder (every file's path, size and SHA-256) and compare two snapshots; copy trees.

    python manifest.py snap <folder> <out.json>
    python manifest.py diff <before.json> <after.json> <out.json>
    python manifest.py copy <from> <to> [--skip .git --skip __pycache__]
    python manifest.py tee <log file> <program> [<argument> ...]

tee runs a program with its output (both streams) going to the log file as the program's own
bytes, prints the lines that report a failure or a skip and the log's last 60 lines,
decoded as UTF-8, and exits with the program's exit code.

Used to show whether running the suite wrote anything inside the carried folder. On Windows
the paths are opened with the \\\\?\\ prefix, so a tree deeper than 260 characters can be read
and copied whatever the system's long-path setting is.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path


def ext(p: str) -> str:
    """The extended-length form of an absolute Windows path; unchanged elsewhere."""
    if os.name != "nt" or p.startswith("\\\\?\\"):
        return p
    p = os.path.abspath(p)
    return "\\\\?\\UNC\\" + p[2:] if p.startswith("\\\\") else "\\\\?\\" + p


def snap(folder: str) -> dict:
    root = ext(folder)
    files = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace("\\", "/")
            h = hashlib.sha256()
            with open(full, "rb") as f:
                for block in iter(lambda: f.read(1 << 20), b""):
                    h.update(block)
            files[rel] = [os.path.getsize(full), h.hexdigest()]
    return {"folder": folder, "files": files}


def diff(a: dict, b: dict) -> dict:
    fa, fb = a["files"], b["files"]
    added = sorted(set(fb) - set(fa))
    removed = sorted(set(fa) - set(fb))
    changed = sorted(k for k in set(fa) & set(fb) if fa[k] != fb[k])
    by_folder: dict[str, int] = {}
    for f in added:
        key = "__pycache__ (bytecode)" if "__pycache__/" in f else "/".join(f.split("/")[:2])
        by_folder[key] = by_folder.get(key, 0) + 1
    return {"before": len(fa), "after": len(fb), "added": len(added), "removed": len(removed),
            "added_by_folder": dict(sorted(by_folder.items(), key=lambda kv: -kv[1])),
            "changed": len(changed), "added_files": added[:200], "removed_files": removed[:200],
            "changed_files": changed[:200]}


def copy(src: str, dst: str, skip: set[str]) -> int:
    n = 0
    s, d = ext(src), ext(dst)
    for dirpath, dirnames, filenames in os.walk(s):
        dirnames[:] = [x for x in dirnames if x not in skip]
        rel = os.path.relpath(dirpath, s)
        # With the \\?\ prefix Windows takes a path literally, so "." must not appear in it.
        target = d if rel == "." else os.path.join(d, rel)
        os.makedirs(target, exist_ok=True)
        for name in filenames:
            shutil.copy2(os.path.join(dirpath, name), os.path.join(target, name))
            n += 1
    return n


def main(argv: list[str]) -> int:
    cmd = argv[0]
    if cmd == "snap":
        res = snap(argv[1])
        Path(ext(argv[2])).write_text(json.dumps(res, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"{len(res['files'])} files in {argv[1]}")
    elif cmd == "diff":
        a, b = (json.loads(Path(ext(x)).read_text(encoding="utf-8")) for x in argv[1:3])
        res = diff(a, b)
        Path(ext(argv[3])).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"before {res['before']} files, after {res['after']}: {res['added']} added, "
              f"{res['removed']} removed, {res['changed']} changed")
        for f in res["added_files"][:20] + res["changed_files"][:20]:
            print("  " + f)
    elif cmd == "copy":
        skip = {argv[i + 1] for i, a in enumerate(argv) if a == "--skip"}
        n = copy(argv[1], argv[2], skip)
        print(f"copied {n} files to {argv[2]}")
    elif cmd == "tee":
        import subprocess
        with open(ext(argv[1]), "wb") as log:
            code = subprocess.run(argv[2:], stdout=log, stderr=subprocess.STDOUT).returncode
        text = Path(ext(argv[1])).read_bytes().decode("utf-8", errors="replace")
        lines = text.splitlines()
        flagged = [l for l in lines if "FAILED (exit" in l or l.startswith(("FAIL ", "skip "))]
        if flagged:
            print("flagged lines:\n" + "\n".join(flagged) + "\n--- last 60 lines:")
        print("\n".join(lines[-60:]))
        print(f"exit {code}")
        return code
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))

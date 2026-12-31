#!/usr/bin/env python3
"""Offline test: Codex scripts can import adjacent helpers in safe-path modes.

The test discovers every non-test Python file under ``codex/`` that both has a
``__main__`` block and imports a module whose Python file is in the same
directory. Each discovered program is run with ``--help`` (the shared settings
checker's read-only ``show legal-research`` instead) from a fresh empty
directory, with standard input closed and without inherited credentials. The
``-I`` pass runs on every supported Python; Python 3.11 and later also run a
``-P`` pass. No script work, network access, or credentials are needed.
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PACKAGE = ROOT / "codex"
TIMEOUT = 120


def sibling_imports(path: Path) -> tuple[list[str], bool]:
    """Return adjacent imported module names and whether PATH has a main block."""
    siblings = {candidate.stem for candidate in path.parent.glob("*.py")} - {path.stem}
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported: set[str] = set()
    has_main = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(name.name.split(".")[0] for name in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imported.add(node.module.split(".")[0])
        elif (
            isinstance(node, ast.If)
            and isinstance(node.test, ast.Compare)
            and isinstance(node.test.left, ast.Name)
            and node.test.left.id == "__name__"
            and any(
                isinstance(comparator, ast.Constant) and comparator.value == "__main__"
                for comparator in node.test.comparators
            )
        ):
            has_main = True
    return sorted(imported & siblings), has_main


def clean_environment(home: Path) -> dict[str, str]:
    """Build the minimum cross-platform environment needed to start Python."""
    environment = {
        "HOME": str(home),
        "USERPROFILE": str(home),
        "TMPDIR": str(home),
        "TEMP": str(home),
        "TMP": str(home),
    }
    for name in ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR"):
        if name in os.environ:
            environment[name] = os.environ[name]
    return environment


def run_script(path: Path, mode: str, cwd: Path) -> tuple[int, str]:
    args = ["show", "legal-research"] if path.name == "skill_settings.py" else ["--help"]
    process = subprocess.run(
        [sys.executable, mode, "-B", str(path), *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(cwd),
        env=clean_environment(cwd),
        timeout=TIMEOUT,
    )
    return process.returncode, process.stdout + process.stderr


def problem(path: Path, returncode: int, output: str) -> str:
    details = []
    if returncode != 0:
        details.append(f"exit {returncode}")
    if path.name == "skill_settings.py":
        try:
            if not json.loads(output)["settings"]:
                details.append("empty settings definition")
        except (ValueError, KeyError, TypeError):
            details.append("missing settings definition")
    elif not output.startswith("usage:"):
        details.append("output does not start with 'usage:'")
    if "No module named" in output:
        details.append("output contains 'No module named'")
    if "Traceback" in output:
        details.append("output contains 'Traceback'")
    if not details:
        return ""
    relevant = [
        line.strip()
        for line in output.splitlines()
        if "No module named" in line or "Traceback" in line or line.lower().startswith("usage:")
    ]
    tail = " | ".join(relevant[-3:])
    return ", ".join(details) + (f": {tail}" if tail else "")


def main() -> int:
    scripts: list[tuple[Path, list[str]]] = []
    left_out: list[tuple[Path, list[str]]] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        if path.name.startswith("test_") or "__pycache__" in path.parts:
            continue
        imports, has_main = sibling_imports(path)
        if not imports:
            continue
        (scripts if has_main else left_out).append((path, imports))

    print(f"Python {sys.version.split()[0]} at {sys.executable}")
    for path, imports in left_out:
        print(
            "     left out (no command line): "
            f"{path.relative_to(PACKAGE).as_posix()} (imports {', '.join(imports)})"
        )

    if len(scripts) < 40:
        print(f"FAIL found only {len(scripts)} scripts that import a helper beside them")
        return 1
    print(f"ok   found {len(scripts)} scripts that import a helper beside them")

    modes = ["-I"]
    if sys.version_info >= (3, 11):
        modes.append("-P")
    else:
        print("SKIP python -P pass (requires Python 3.11 or later)")

    failures = {mode: 0 for mode in modes}
    work = Path(tempfile.mkdtemp(prefix="codex-isolated-mode-"))
    try:
        run_number = 0
        for mode in modes:
            for path, _imports in scripts:
                cwd = work / f"{run_number:03d}"
                run_number += 1
                cwd.mkdir()
                name = path.relative_to(PACKAGE).as_posix()
                try:
                    returncode, output = run_script(path, mode, cwd)
                    detail = problem(path, returncode, output)
                except subprocess.TimeoutExpired:
                    detail = f"no exit within {TIMEOUT} seconds"
                if detail:
                    failures[mode] += 1
                    print(f"FAIL {name} starts under python {mode} -B: {detail}")
                else:
                    print(f"ok   {name} starts under python {mode} -B")
    finally:
        shutil.rmtree(work, ignore_errors=True)

    print()
    for mode in modes:
        print(f"python {mode}: {len(scripts)} scripts, {failures[mode]} failed")
    total = sum(failures.values())
    print(f"{total} failure(s)")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())

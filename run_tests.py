#!/usr/bin/env python3
"""Offline checks for legal-research-skills. No credentials or network needed.

Runs every test_*.py as its own process (some are unittest modules, some are
standalone assertion scripts), compiles every Python file, checks every
relative Markdown link, validates SKILL.md frontmatter and Codex UI
metadata, and checks the Claude Code plugin manifests. Exits non-zero if anything fails.

--skip-codex leaves out the test programs of the Codex packages (everything under
codex/ and the root test_codex_*.py files), for a quick local run. No CI job uses it:
the Windows job runs the Codex test programs too. The other checks, which read the
Codex files without running them, still run.

--sync-cite-check copies the shared Python modules into their standalone
packages and exits. The ordinary test run only checks the copies.
"""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKIP_DIRS = {".git", ".codex-memo", "AI Memos", "__pycache__", ".pytest_cache", "testdata", "node_modules"}
LINK_RE = re.compile(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def walk(suffixes: tuple[str, ...]) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name.endswith(suffixes):
                out.append(Path(dirpath) / name)
    return sorted(out)


def rel(p: Path) -> str:
    return str(p.relative_to(ROOT))


def is_codex_test(p: Path) -> bool:
    """A test of the Codex packages: under codex/, or a root test_codex_*.py."""
    parts = p.relative_to(ROOT).parts
    return parts[0] == "codex" or (len(parts) == 1 and p.name.startswith("test_codex_"))


# A failing program's lines that name what failed, shown before its tail: a long test program's
# tail can hold only PASS lines, and then a CI log cannot say which check failed. Standalone test
# scripts print 'FAIL ...'; unittest prints 'FAIL: test_x (...)' and 'ERROR: test_x (...)'.
FAIL_LINE = re.compile(r"^(?:FAIL\b|ERROR: )")
FAIL_LINES_SHOWN = 40


def failure_report(output: str, tail_lines: int) -> list[str]:
    """What to show of a failing program's output: the lines naming a failure (at most
    FAIL_LINES_SHOWN, in order), then its last tail_lines lines as before."""
    lines = output.strip().splitlines()
    named = [ln for ln in lines if FAIL_LINE.match(ln)]
    out: list[str] = []
    if named:
        more = f", the first {FAIL_LINES_SHOWN} shown" if len(named) > FAIL_LINES_SHOWN else ""
        out.append(f"[{len(named)} line(s) naming a failure{more}]")
        out += named[:FAIL_LINES_SHOWN]
        out.append(f"[the last {tail_lines} line(s) of its output]")
    return out + lines[-tail_lines:]


def run_test_programs(skip_codex: bool = False) -> list[str]:
    failures: list[str] = []
    tests = [p for p in walk((".py",)) if p.name.startswith("test_")]
    if skip_codex:
        left_out = [p for p in tests if is_codex_test(p)]
        tests = [p for p in tests if not is_codex_test(p)]
        print(f"  --skip-codex: {len(left_out)} Codex test programs left out")
    for test in tests:
        proc = subprocess.run(
            [sys.executable, str(test)],
            cwd=test.parent,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        status = "ok" if proc.returncode == 0 else f"FAILED (exit {proc.returncode})"
        print(f"  {status:22s} {rel(test)}")
        if proc.returncode != 0:
            # RUN_TESTS_TAIL_LINES: how much of a failing program's output to show (default 15;
            # the Windows CI job asks for more, as its logs are the only view of a Windows run)
            shown = failure_report(proc.stdout + proc.stderr, int(os.environ.get("RUN_TESTS_TAIL_LINES") or 15))
            failures.append(f"{rel(test)}:\n    " + "\n    ".join(shown))
    print(f"  {len(tests)} test programs, {len(tests) - len(failures)} passed")
    return failures


def compile_python() -> list[str]:
    failures: list[str] = []
    files = walk((".py",))
    for f in files:
        try:
            ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
        except SyntaxError as exc:
            failures.append(f"{rel(f)}:{exc.lineno}: {exc.msg}")
    print(f"  {len(files)} Python files compiled, {len(failures)} failed")
    return failures


def check_markdown_links() -> list[str]:
    failures: list[str] = []
    checked = 0
    for md in walk((".md",)):
        text = md.read_text(encoding="utf-8", errors="replace")
        for target in LINK_RE.findall(text):
            if re.match(r"^(https?:|mailto:|#)", target):
                continue
            path = target.split("#", 1)[0]
            if not path:
                continue
            checked += 1
            if not (md.parent / path).exists():
                failures.append(f"{rel(md)}: broken link {target}")
    print(f"  {checked} relative Markdown links checked, {len(failures)} broken")
    return failures


def check_frontmatter() -> list[str]:
    failures: list[str] = []
    skills = sorted(p for p in walk(("SKILL.md",)) if p.name == "SKILL.md")
    for skill in skills:
        lines = skill.read_text(encoding="utf-8").splitlines()
        if not lines or lines[0].strip() != "---":
            failures.append(f"{rel(skill)}: missing frontmatter")
            continue
        try:
            end = lines.index("---", 1)
        except ValueError:
            failures.append(f"{rel(skill)}: unterminated frontmatter")
            continue
        fields: dict[str, str] = {}
        for line in lines[1:end]:
            if ":" in line and not line.startswith((" ", "\t")):
                k, v = line.split(":", 1)
                fields[k.strip()] = v.strip()
        folder = skill.parent.name
        if fields.get("name") != folder:
            failures.append(f"{rel(skill)}: name {fields.get('name')!r} != folder {folder!r}")
        if len(fields.get("description", "")) < 20:
            failures.append(f"{rel(skill)}: description missing or too short")
        if len(lines) <= end + 1 or not any(l.strip() for l in lines[end + 1:]):
            failures.append(f"{rel(skill)}: no body after frontmatter")
    print(f"  {len(skills)} SKILL.md files checked, {len(failures)} problems")
    return failures


def check_plugin_manifests() -> list[str]:
    """The Claude Code side is a plugin: marketplace.json at the root, plugin.json in
    claude-code/, skills under claude-code/skills/, CHANGELOG's top entry matching
    the plugin version, and no stale ~/.claude/skills paths in skill text."""
    failures: list[str] = []
    try:
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        plugin = json.loads((ROOT / "claude-code" / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"plugin manifests: {exc}"]
    entries = {e.get("name"): e for e in market.get("plugins", [])}
    if plugin.get("name") not in entries:
        failures.append(f"marketplace.json lists {sorted(entries)} but plugin.json is {plugin.get('name')!r}")
    else:
        src = entries[plugin["name"]].get("source")
        if src != "./claude-code":
            failures.append(f"marketplace entry source is {src!r}, expected './claude-code'")
        if "version" in entries[plugin["name"]]:
            failures.append("set version in plugin.json only, not in the marketplace entry")
    for key in ("name", "version", "description", "author"):
        if not plugin.get(key):
            failures.append(f"plugin.json: missing {key}")
    skills_dir = ROOT / "claude-code" / "skills"
    skills = sorted(p.name for p in skills_dir.iterdir() if (p / "SKILL.md").exists()) if skills_dir.is_dir() else []
    if len(skills) < 6:
        failures.append(f"claude-code/skills has {len(skills)} skills, expected at least 6")
    changelog = ROOT / "CHANGELOG.md"
    if changelog.exists():
        m = re.search(r"^## \[?v?(\d[^\]\s]*)", changelog.read_text(encoding="utf-8"), re.M)
        if not m:
            failures.append("CHANGELOG.md: no '## <version>' heading")
        elif m.group(1) != plugin.get("version"):
            failures.append(f"CHANGELOG.md top entry {m.group(1)} != plugin.json version {plugin.get('version')}")
    else:
        failures.append("CHANGELOG.md missing")
    stale = 0
    for f in walk((".md", ".js")):
        if "claude-code" in f.parts and "~/.claude/skills/" in f.read_text(encoding="utf-8", errors="replace"):
            failures.append(f"{rel(f)}: hard-coded ~/.claude/skills/ path; use ${{CLAUDE_PLUGIN_ROOT}}/skills/")
            stale += 1
    print(f"  plugin {plugin.get('name')} v{plugin.get('version')}: {len(skills)} skills, {stale} stale paths, {len(failures)} problems")
    return failures


def check_codex_ui_metadata() -> list[str]:
    failures: list[str] = []
    files = sorted(ROOT.glob("codex/*/agents/openai.yaml"))
    for f in files:
        text = f.read_text(encoding="utf-8")
        if not re.search(r"^interface:\s*$", text, re.M):
            failures.append(f"{rel(f)}: missing top-level 'interface:' block")
        for key in ("display_name", "short_description", "default_prompt"):
            if not re.search(rf"^\s+{key}:\s*\S", text, re.M):
                failures.append(f"{rel(f)}: missing interface.{key}")
    print(f"  {len(files)} Codex UI metadata files checked, {len(failures)} problems")
    return failures


def check_local_source_parity(root: Path = ROOT) -> list[str]:
    failures = []
    for name in ("local_sources.py", "source_options.py"):
        paths = [root / base / name for base in ("claude-code/skills/cite-check/scripts", "codex/cite-check/scripts")]
        try:
            texts = [re.sub(r'^PROJECT_FILE = "(?:CLAUDE|AGENTS)\.md"$', 'PROJECT_FILE = "PROJECT.md"',
                            p.read_text(encoding="utf-8"), flags=re.M) for p in paths]
            if texts[0] != texts[1]:
                failures.append(f"{name}: public plugin copies diverge beyond PROJECT_FILE")
        except OSError as exc:
            failures.append(f"{name}: cannot compare public plugin copies: {exc}")
    print(f"  2 shared local-source helpers checked, {len(failures)} diverged")
    return failures


# Pure helpers ship in every package that needs them. Runtime imports never
# cross package boundaries. Keep one editable source per module on the Claude side.
CITE_CHECK_MODULES = (
    "bibliography.py", "brief_citations.py", "case_reporters.py", "citation_clauses.py",
    "local_sources.py", "md_render.py", "quote_evidence.py", "quote_matching.py",
    "quote_spans.py", "supra.py",
)


def cite_check_copies(root: Path):
    claude = root / "claude-code/skills"
    codex = root / "codex"
    for name in CITE_CHECK_MODULES:
        yield claude / "cite-check/scripts" / name, codex / "cite-check/scripts" / name
    for skill in ("cite-check", "legal-research-memo"):
        yield claude / "legal-research/case_identity.py", codex / skill / "scripts/case_identity.py"


def check_cite_check_parity(root: Path = ROOT, *, sync: bool = False) -> list[str]:
    failures = []
    copies = list(cite_check_copies(root))
    for source, destination in copies:
        try:
            expected = source.read_bytes()
            if sync and (not destination.exists() or destination.read_bytes() != expected):
                destination.write_bytes(expected)
                print(f"  Updated {destination.relative_to(root)}")
            if destination.read_bytes() != expected:
                failures.append(f"{destination.relative_to(root)} differs from {source.relative_to(root)}"
                                " (run run_tests.py --sync-cite-check)")
        except OSError as exc:
            failures.append(f"{destination.relative_to(root)}: {exc}")
    print(f"  {len(copies)} bundled Cite-check helpers checked, {len(failures)} diverged")
    return failures


def check_skill_settings_parity(root: Path = ROOT) -> list[str]:
    """The standalone memo package adds only its script path and UTF-8 startup."""
    failures = []
    for name in ("skill_settings.json", "skill_settings.py"):
        try:
            expected = (root / "claude-code/skills" / name).read_bytes()
            if name.endswith(".py"):
                nl = b"\r\n" if b"\r\n" in expected else b"\n"
                setup = nl.join((
                    b"# python -I, -P or PYTHONSAFEPATH leave this folder off sys.path; the helpers beside us need it",
                    b"_here = os.path.dirname(os.path.realpath(__file__))",
                    b"if _here not in sys.path:",
                    b"    sys.path.insert(0, _here)", b"", b"",
                ))
                expected = expected.replace(b"import json" + nl, b"import json" + nl + b"import os" + nl, 1)
                expected = expected.replace(b"DEFINITION = ", setup + b"DEFINITION = ", 1)
                expected = expected.replace(b"    _utf8()" + nl,
                                            b"    from utf8_stdio import use_utf8" + nl + b"    use_utf8()" + nl, 1)
            if (root / "codex/legal-research-memo/scripts" / name).read_bytes() != expected:
                failures.append(f"{name}: shared skill settings differ between the plugins")
        except OSError as exc:
            failures.append(f"{name}: cannot compare shared skill settings: {exc}")
    print(f"  2 shared skill settings files checked, {len(failures)} diverged")
    return failures


SYMBOL_SPACING_FUNCTIONS = ("_symbol_stream", "symbol_space_state", "symbol_space_hits", "symbol_space_convention")


def check_symbol_spacing_parity(root: Path = ROOT) -> list[str]:
    """The detector for the space after § and ¶ lives in three places: citeform.py for the
    Claude Code skills and an identical symbol_spacing.py in each of the two Codex skills
    (they install on their own). Same functions in all three; the two Codex files are one text."""
    def functions(path: Path) -> list:
        found = {}
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.FunctionDef) and node.name in SYMBOL_SPACING_FUNCTIONS:
                first = node.body[0] if node.body else None
                if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant) \
                        and isinstance(first.value.value, str):
                    node.body.pop(0)
                found[node.name] = ast.dump(node)
        return [found.get(name) for name in SYMBOL_SPACING_FUNCTIONS]

    failures = []
    shared = root / "claude-code/skills/legal-research/citeform.py"
    copies = [root / "codex" / skill / "scripts/symbol_spacing.py" for skill in ("internal-proofread", "cite-check")]
    try:
        if copies[0].read_text(encoding="utf-8") != copies[1].read_text(encoding="utf-8"):
            failures.append("symbol_spacing.py: the two Codex copies differ")
        wanted = functions(shared)
        if None in wanted:
            failures.append("citeform.py: a symbol-spacing function is missing")
        elif functions(copies[0]) != wanted:
            failures.append("symbol_spacing.py: the Codex detector differs from citeform.py")
    except (OSError, SyntaxError) as exc:
        failures.append(f"symbol spacing: cannot compare the copies: {exc}")
    print(f"  3 symbol-spacing detector copies checked, {len(failures)} problems")
    return failures


def check_bluebook_form_parity(root: Path = ROOT) -> list[str]:
    """The two independently installed Codex copies match citeform and its data."""
    typeface_constants = (
        "W", "FMT_PROPS", "_FMT_TAG", "_SKIP_SUBTREES", "_ITALIC_MIN", "_ROMAN_MAX",
        "SIGNAL_ITALIC", "ID_ITALIC", "LATIN_ITALIC", "HIST_ITALIC", "NOTE_ROMAN",
        "AT_ROMAN", "_CITE_FOLLOWS",
    )

    def functions(path: Path) -> dict[str, str]:
        found = {}
        source = path.read_text(encoding="utf-8")
        if path.name == "citeform.py":
            # Compare the entire resolver against the reference plus exactly
            # this guard before the recursive descent. No function exemption.
            anchor = "        base_id, own = raw[sid]\n"
            guard = ('        if len(seen) >= 256:\n'
                     '            raise ValueError("Word style basedOn chain reached the limit of 256 hops")\n')
            if source.count(anchor) != 1:
                failures.append("citeform.py: unexpected basedOn resolver")
            else:
                source = source.replace(anchor, guard + anchor)
        for node in ast.parse(source).body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                if name in typeface_constants:
                    found[name] = ast.dump(node)
            if not isinstance(node, ast.FunctionDef):
                continue
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant) \
                    and isinstance(first.value.value, str):
                node.body.pop(0)
            found[node.name] = ast.dump(node)
        return found

    failures = []
    shared_dir = root / "claude-code/skills/legal-research"
    copies = [root / "codex" / skill / "scripts/bluebook_form.py"
              for skill in ("internal-proofread", "cite-check")]
    try:
        if copies[0].read_text(encoding="utf-8") != copies[1].read_text(encoding="utf-8"):
            failures.append("bluebook_form.py: the two Codex copies differ")
        wanted = functions(shared_dir / "citeform.py")
        actual = functions(copies[0])
        for name, body in actual.items():
            if name not in wanted:
                failures.append(f"bluebook_form.py: {name} is absent from citeform.py")
            elif body != wanted[name]:
                failures.append(f"bluebook_form.py: {name} differs from citeform.py")
        for name in ("citation_form_lint", "citation_form_rollup", "citation_form_lint_doc",
                     "classify_case_name", "case_name_abbrev_lint", "_toggle", "parse_styles",
                     "iter_nodes", "_is_custom_mark", "runs_spans", "clean_spans", "render_marked",
                     "prop_ratio", "_mark", "typeface_lint", *typeface_constants):
            if name not in actual:
                failures.append(f"bluebook_form.py: missing {name}")
        if copies[0].with_name("draft_typeface.py").read_bytes() != copies[1].with_name("draft_typeface.py").read_bytes():
            failures.append("draft_typeface.py: the two Codex copies differ")
        # The Codex UTF-8 guard requires use_utf8() first in __main__.
        # Allow only the isolated-mode import setup to move above that guard.
        source = (shared_dir / "typeface_as_set.py").read_bytes()
        lf = b"\r\n" if b"\r\n" in source else b"\n"
        head, main_guard, body = source.partition(b'if __name__ == "__main__":' + lf)
        setup, helper, tail = body.partition(b"    from utf8_stdio import use_utf8")
        if not main_guard or not helper:
            failures.append("typeface_as_set.py: unexpected Claude import setup")
        expected = (head + lf.join(line.removeprefix(b"    ") for line in setup.split(lf))
                    + lf * 2 + main_guard + helper + tail)
        for copy in copies:
            if copy.with_name("typeface_as_set.py").read_bytes() != expected:
                failures.append(f"{copy.parent.parent.name}: typeface_as_set.py differs beyond import setup")
        for filename in ("bluebook_tables.json", "bluebook_t1_codes.json"):
            source = (shared_dir / filename).read_bytes()
            for skill in ("internal-proofread", "cite-check"):
                if (root / "codex" / skill / "scripts" / filename).read_bytes() != source:
                    failures.append(f"{filename}: {skill} copy differs from Claude original")
    except (OSError, SyntaxError) as exc:
        failures.append(f"Bluebook form: cannot compare the copies: {exc}")
    print(f"  Bluebook-form modules, tables and typeface helpers checked, {len(failures)} problems")
    return failures


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--sync-cite-check"]:
        errors = check_cite_check_parity(sync=True)
        for error in errors:
            print(error, file=sys.stderr)
        return int(bool(errors))
    unknown = [a for a in argv if a != "--skip-codex"]
    if unknown:
        print(f"usage: run_tests.py [--skip-codex | --sync-cite-check]  (unknown: {' '.join(unknown)})", file=sys.stderr)
        return 2
    skip_codex = "--skip-codex" in argv
    # Test output can carry any character; print it as UTF-8 wherever stdout is a pipe.
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    print(f"legal-research-skills checks (Python {sys.version.split()[0]})")
    all_failures: list[str] = []
    for title, fn in (
        ("Test programs", lambda: run_test_programs(skip_codex)),
        ("Python compile", compile_python),
        ("Local-source helper parity", check_local_source_parity),
        ("Cite-check package parity", check_cite_check_parity),
        ("Skill settings parity", check_skill_settings_parity),
        ("Symbol-spacing detector parity", check_symbol_spacing_parity),
        ("Bluebook-form parity", check_bluebook_form_parity),
        ("Markdown links", check_markdown_links),
        ("SKILL.md frontmatter", check_frontmatter),
        ("Codex UI metadata", check_codex_ui_metadata),
        ("Plugin manifests", check_plugin_manifests),
    ):
        print(f"\n{title}")
        all_failures.extend(fn())
    print()
    if all_failures:
        print(f"FAILED: {len(all_failures)} problem(s)")
        for item in all_failures:
            print(f"- {item}")
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

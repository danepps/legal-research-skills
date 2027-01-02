# Rules for anyone changing this repository

For every agent and person who edits the skills, the scripts or the tests. Read this before the first change.

## Who changes what

- `claude-code/` is the Claude Code plugin. `codex/` is the Codex skill packages. They are kept in step: a change to how a skill behaves is made on both sides in the same piece of work.
- Edit shared Cite-check helpers in `claude-code/skills/`. The `cite_check_copies` function in `run_tests.py` lists all 12 bundled copies. Codex Cite-check ships the ten modules in `CITE_CHECK_MODULES` from `cite-check/scripts/`. Both Codex Cite-check and Legal Research Memo ship `legal-research/case_identity.py`.
- After changing a shared helper, run `python3 run_tests.py --sync-cite-check` and include the updated Codex copies in the same commit. Each package installs independently. The normal test run checks the copies byte for byte without rewriting them.
- Update both sides by hand for the other parity checks in `run_tests.py`, including `source_options.py` (keep each host's `PROJECT_FILE`), skill settings, symbol spacing and the Bluebook form code shared with `claude-code/skills/legal-research/citeform.py`.

## Every change must work on macOS, Linux and Windows

There is one copy of each script and each skill file, and it runs on all three systems. Do not add a Windows copy of anything, and do not write a step that only one system can run. The Windows CI job (`windows-claude-code` in `.github/workflows/tests.yml`) runs the whole suite on Windows under Python 3.11, 3.13 and 3.15, and a change that fails there does not go in.

Each rule below comes from a fault that reached the tests or the Windows runs in December 2026.

### The Python command

- **Never write `python3` in a command line that a workflow prompt gives to an agent.** In the `*.workflow.js` files the interpreter is the constant `PY` (`${PY} "${SKILLS}/…"`), which is `python3` by default and `python` or `py -3` where setup found that name. On Windows `python3` is often the Microsoft Store alias, a file that exists and does not start Python. `test_workflow_args.py` and its siblings count these lines; when you add one, write it with `${PY}` and raise the count in the test.
- In `SKILL.md` and the other Markdown the skills load, follow the interpreter note at the top of that skill. Do not add a new bare `python3 …` line that ignores it.
- Hooks start through the launcher in `claude-code/hooks/scripts/`, never by naming an interpreter in `hooks.json`.

### Text encoding

- **Every script that can be run as a program calls `use_utf8()` first in its `if __name__ == "__main__":` block** (`from utf8_stdio import use_utf8`; there is one `utf8_stdio.py` in each skill folder). Without it, Python 3.11 to 3.14 on Windows reads and writes pipes in the ANSI code page, and a section sign or a curly quote stops the script or corrupts its output. This applies to a new script and to an old module that gains a command line.
- **Every `open()`, `read_text()`, `write_text()` and `subprocess` call that handles text names `encoding="utf-8"`.** Never rely on the default.
- Read standard input as bytes and decode it as UTF-8 where the input may come from another program.

### Files and line endings

- **A file whose bytes are hashed, compared or recorded is written as bytes, or in text mode with `newline="\n"`.** Text mode on Windows turns each line ending into two characters, and the hash then names a file that does not exist.
- A temporary file that another process will open is made with `tempfile.mkstemp` and closed before the other process starts, not with `NamedTemporaryFile` held open: Windows refuses the second open.
- Close every file and archive before removing or replacing it. Windows will not remove an open file.
- Do not wait on a pipe with `selectors` or `select`: on Windows they work only on sockets. Read a child's output on a thread, or with `communicate`.
- Do not test or set Unix permission bits as if they exist everywhere.

### Paths and file names

- Compare paths as `Path` objects, or after normalizing, never as text: Windows writes backslashes.
- Paths passed to a workflow are absolute with forward slashes, also on Windows (`C:/Users/me/scratch`).
- A file name made from a title or a citation goes through the existing safe-name helper (`windows_safe_name` in `save_memo.py`): Windows refuses colons, question marks, quotation marks and several reserved names.

### Commands in skill text

- **No step may need a Unix shell.** No `>` redirection to save output (give the script `--out FILE`; `run_with_out` is the helper), no `mkdir -p`, `cp`, `date`, `cat`, here-documents, `$(…)` or `&&` chains. For making a folder, taking a timestamp or copying a file without overwriting, use `file_tools.py` in `claude-code/skills/legal-research/`.
- Quote every path, and every use of `${CLAUDE_PLUGIN_ROOT}`, with double quotation marks: a user folder often has a space in its name.

### Tests

- A test must pass on Windows as written. The same rules apply to test code: name the encoding, write hashed fixtures as bytes, close what you open, compare paths as paths.
- Do not skip a test on Windows to make the job pass. If a thing cannot work on Windows, say so in the pull request and let the owner decide.
- Before you hand work over, run `python3 run_tests.py` on your own machine, and say which Python ran it. Say plainly that nothing was run on Windows unless you read a Windows CI run of your change.

## Before a release

`run_tests.py` passes, all six CI jobs pass on the pull request, the version in `claude-code/.claude-plugin/plugin.json` and the Codex manifests is raised, and `CHANGELOG.md` says what a user will notice.

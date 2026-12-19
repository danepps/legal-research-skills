# Claude cloud review of the Windows work (ticket C4)

Reviewed: merge commit `9b57b18` (PR #54, Claude plugin 1.6.50 and Codex packages 1.7.18), read as `git diff 306c880 9b57b18`. PR #57 (branch `win-quote-files-2026-12-18`, head `0a31d5e`) has its own section at the end, read as `git diff 9b57b18 0a31d5e`.

The review was done in a Linux cloud session. It only reads and writes: no code was changed. Line numbers are at `9b57b18` unless a finding says `0a31d5e`.

Conventions: text in double quotation marks is copied exactly from the file named. Paraphrases and labels are in single quotes. Each finding is marked **demonstrated** (a command was run, or two passages contradict each other in their own words) or **inferred** (reasoned from the text and not run).

## Summary

The work is careful. The hook line runs correctly under dash, bash, zsh and PowerShell 7 with every awkward root that Claude Code itself does not mangle. No test was weakened on macOS or Linux in a way that matters: one assertion became slightly looser through `Path` normalisation. The three parity-held files are in step. The findings worth acting on:

- The case names that workflow prompts and the Codex skill text put on command lines. The Codex side moved them from single to double quotes, which is a new fault in Bash too.
- One SKILL step that the 'one line' rule makes impossible to follow.
- Three statements in `AGENTS.md` that the code does not bear out.

PR #57 fixes the first two. It does not touch the third.

## Findings, most serious first

### 1. Case names from a draft passed in double quotes on a command line; the Codex skill text moved from single to double quotes (demonstrated)

- **Codex side, new in this merge:**
  - `codex/cite-check/SKILL.md:144`
  - `codex/cite-check/references/case-review.md:45`
  - `codex/legal-research-memo/SKILL.md:101`
  - `codex/legal-research-memo/references/source-protocol.md:104`

  Before the merge these read `check_cite.py 'CITATION' --name 'A v. B'` (single quotes). Now they read `python3 "<skill-dir>/scripts/check_cite.py" "CITATION" --name "A v. B"`. In Bash, zsh and dash, double quotes expand `$` and the backtick. A caption such as 'United States v. $8,850 in U.S. Currency' loses `$8`. Single quotes protected it there.

  The new interpreter note at the top of each Codex SKILL gives the single-quote rule for PowerShell only: "In PowerShell, for text from a draft, source or user, use single quotes instead of double quotes". It says nothing for Bash. So on macOS and Linux this is a change for the worse. The Codex changelog does not mention it: it says "On a Mac or Linux, nothing should look different."
- **Claude side, older and now also reached on Windows.** These workflow prompts put the case name in double quotes, and none of them gives the PowerShell note:
  - `claude-code/skills/cite-check/cite-check.workflow.js:1213`, `:2535`, `:2547` and `:2563`
  - `claude-code/skills/find-cite/find-cite.workflow.js:602`
  - `claude-code/skills/legal-research/legal-research.workflow.js:2519` and `:2742`

  The double quotes are not new for Bash; they were there at `306c880`. The check in `test_shell_neutral_commands.py:234` asks for the PowerShell note only beside `"<quote>"`, not beside a case name.
- **How I know.** The same argument was run in three shells, each printing its argv as JSON:

  ```
  bash: ["find", "United States v. ,850 in U.S. Currency", "--cite", "x"]
  dash: ["find", "United States v. ,850 in U.S. Currency"]
  pwsh: ["find", "United States v. ,850 in U.S. Currency", "--cite", "x"]
  ```

  The commands, as run:
  - `bash -c 'python3 -c "$0" find "United States v. $8,850 in U.S. Currency" --cite "x"' "$PY"`
  - the same line under `sh` (dash)
  - `pwsh -NoProfile -Command 'python3 argv.py find "United States v. $8,850 in U.S. Currency" --cite "x"'`
- **Status.** PR #57 replaces all of these with `--name-file` and `--citation-file` (see its section).

### 2. legal-research SKILL: a multi-line header and footer passed as one-line arguments (demonstrated, from the text)

- `claude-code/skills/legal-research/SKILL.md:20-21` says: "Each command is one line that runs unchanged in Bash, zsh and PowerShell (Claude's shell on Windows): run it as written, on one line."
- `:413` gives `--header "<Topic/Date/By block>" --footer "<Production details block>"`.
- The header block is several lines. `:676` calls it the "header block (`Topic:` / `Date:` / `By:`)", and `save_memo.py:61` splits it at `"\n"`. A multi-line argument cannot be written 'as written, on one line'. An agent that obeys the rule has to choose between breaking the line and squashing the block.
- Under Windows PowerShell 5.1, any straight double quotation mark in the block is also dropped, which the changelog states as a known limit.
- **Status.** PR #57 replaces this with `--header-file` and `--footer-file`.

### 3. `AGENTS.md:40` overstates `windows_safe_name` (demonstrated)

- `AGENTS.md:40` says: "A file name made from a title or a citation goes through the existing safe-name helper (`windows_safe_name` in `save_memo.py`): Windows refuses colons, question marks, quotation marks and several reserved names."
- `save_memo.py:93-99` handles the forbidden characters and a trailing dot or space before the extension. It does not handle reserved device names, and it does not handle a trailing space after the extension.
- Run on `9b57b18`'s `save_memo.py`:

  ```
  'CON.md' -> 'CON.md'
  'nul.md' -> 'nul.md'
  'COM1.md' -> 'COM1.md'
  'Aux: notes.md' -> 'Aux - notes.md'
  'memo.md ' -> 'memo.md '
  ```

- Either the rule should stop listing reserved names, or the helper should rename them. A memo titled 'Con' or 'Aux' is unlikely but possible. PR #57 does not change `windows_safe_name`.

### 4. `AGENTS.md:44` points to a folder command that does not exist (demonstrated)

- `AGENTS.md:44` says: "For making a folder, taking a timestamp or copying a file without overwriting, use `file_tools.py` in `claude-code/skills/legal-research/`."
- `file_tools.py` has `snapshot`, `now`, `now --local` and `copy-new`, and nothing that makes a folder (`main`, lines 100-111).
- `python3 -I -B file_tools.py mkdir <dir>` printed the usage text (four commands, no folder command) and exited with status 2.

### 5. The `--skip-codex` docstring in `run_tests.py` is out of date (demonstrated)

- `run_tests.py:9-11` says: "--skip-codex leaves out the test programs of the Codex packages ... Only the Windows CI job uses it".
- `.github/workflows/tests.yml:106` in the Windows job runs "python run_tests.py", with no flag. So nothing uses the flag now. This is minor, but a reader will believe the Windows job skips the Codex tests, and the CI log shows that it does not: `test_codex_shell_commands.py` is reported "ok" in all three `windows-claude-code` jobs of run 50433540725.

### 6. `AGENTS.md:8` names three parity-held files; `run_tests.py` holds four (demonstrated)

- `AGENTS.md:8` says: "Three files are held identical or part-identical between the two sides". It names `local_sources.py`, `source_options.py` and the Bluebook-form code in `citeform.py`.
- `run_tests.py:300` also runs "Symbol-spacing detector parity" (`check_symbol_spacing_parity`, line 210). Someone who follows `AGENTS.md` alone will not know that rule exists.

### 7. The two encoding rules in `AGENTS.md` (lines 24-25) are broken in places, and no test checks them (demonstrated; effect inferred to be harmless)

I scanned every script with a `__main__` block and every `open()`, `read_text()`, `write_text()` and `subprocess` text call (scratch scanner, not committed).

- **`__main__` without `use_utf8()`:**
  - `claude-code/skills/legal-research/file_tools.py:115`, a new script
  - `claude-code/hooks/scripts/quote_check.py:670`
  - `claude-code/hooks/scripts/summary_note.py:40`
  - `run_tests.py:319`

  Two more inline the same code instead of calling the helper: both copies of `source_options.py:317`, and `codex/setup/scripts/auto_update.py:456`.
- **No `encoding=`:**
  - `claude-code/skills/cite-check/scripts/zotero_lookup.py:394`, `:409`, `:449` and `:490`
  - `claude-code/hooks/scripts/quote_check.py:631` and `:645`
  - `claude-code/skills/legal-research/check_cite.py:37`
  - `claude-code/skills/legal-research/cl_case_tools.py:146`

  These are among the files changed in this merge. Test code also has POSIX-only `date` and `shasum` runs (`test_file_tools.py:84`, `:96` and `:118`) and `codex/internal-proofread/scripts/test_bluebook_form.py:56`. The scanner also flagged `quote_check.py:430`, which is a call to the module's own `read_text` helper; I count it as a false positive.
- **Why harmless (inferred):** `file_tools.py` prints ASCII-only JSON. The hooks always run with `-X utf8`. The other files are ASCII JSON caches and token files.
- **No test enforces either rule.** I found no check in `run_tests.py` or in any test that fails on a missing `use_utf8()` or a missing `encoding=` on the `claude-code/` side.

### 8. Windows-only loosening and skips against `AGENTS.md:50` (demonstrated; by design)

`AGENTS.md:50` says: "Do not skip a test on Windows to make the job pass. If a thing cannot work on Windows, say so in the pull request and let the owner decide." These depart from it:

- `test_codex_installer.py:14` skips the whole class on Windows (`@unittest.skipIf(os.name == "nt", "install.sh requires /bin/sh and POSIX executable scripts")`).
- `claude-code/hooks/tests/test_hook_launcher.py:274` skips the fake-interpreter tests on Windows. A Store-alias test at line 359 stands in for part of them.
- `claude-code/skills/setup/test_setup.py:40-43` (`check_mode`) checks only that the file exists on Windows.
- `test_file_tools.py:66-67` accepts any draft mode on Windows.

On macOS and Linux each still checks what it checked before. Each is a reasoned limit rather than a dodge, but the rule as worded forbids them. Either the rule needs an exception ('a test of a POSIX-only thing may be skipped on Windows when it says why'), or the pull request should have asked. I did not find where that decision was recorded.

### 9. The changelogs differ on what was tested under PowerShell (demonstrated)

- `CHANGELOG.md:10-12` says: "the hooks and sample skill commands run there under PowerShell 7 and Windows PowerShell 5.1 with no Unix shell available."
- `codex/CHANGELOG.md:13` says: "We tested sample command lines only in PowerShell 7 on a Mac."
- `test_codex_shell_commands.py:81-84` runs the Codex command lines under `pwsh` and `powershell` whenever they are on PATH. It is reported "ok" in all three Windows jobs of CI run 50433540725. That it ran there rather than skipping is an inference: `run_tests.py` prints "ok" for a skipped unittest too. But both shells are on the Windows runner, and the hook steps in the same jobs used them. The Codex changelog therefore probably understates the testing.

### 10. One assertion in `test_local_lookup.py` is a little looser (demonstrated)

- `claude-code/skills/cite-check/scripts/test_local_lookup.py:204-206`, changed in 37b2c79. The before and after assertions are in the 37b2c79 section below.
- Comparing as `Path` makes `/a//b/./c` equal `/a/b/c`: `python3 -c 'from pathlib import Path;print(Path("/a//b/./c")==Path("/a/b/c"))'` printed `True`. A malformed path in `sweepCommands` would now pass. Low risk.

### 11. The hook line and an awkward plugin root (demonstrated; pre-existing)

- `claude-code/hooks/hooks.json:10` and `:21`. Under `sh -c`, Claude Code substitutes `${CLAUDE_PLUGIN_ROOT}` into the command text, inside double quotes. A root that contains `$`, a backtick, `$(` or `"` breaks the path. The backtick and `$(…)` roots ran the embedded command: a canary file was created under dash, bash and zsh.
- The line before the merge, `python3 -I -B "${CLAUDE_PLUGIN_ROOT}/…"`, had the same exposure (checked under dash: exit 2 for a `$HOME` root and for an empty root). So this is not new.
- An empty or unset root gives exit 2 in every shell. On the Stop hook that means 'block', and it did before as well. The full table is in 'Hook command under four shells' below.

### 12. Changes in what the agent is told on macOS and Linux beyond the changelog (inferred)

The changelog says "On a Mac or Linux nothing should look different." For what the user sees, that is probably true. For what the agent is told, these changed on every system:

- `SCRATCH_Q` now quotes a scratch path that contains `@` or `,`: the character class lost `@` and `,`, in `cite-check.workflow.js:459`, `find-cite.workflow.js:94` and `legal-research.workflow.js:93`.
- find-cite writes its quotation file with the Write tool instead of a here-document (`find-cite.workflow.js:566-572`).
- The legal-research and cite-check prompts carry PowerShell quoting notes (`QUOTE_ARG`).
- proofread uses the Grep tool for the revised-find check where one is present.
- `/legal-research:setup` may now report `python` on a Mac whose `python3` is older than 3.11. `test_setup_python_command.py:47-48` asserts that preference: "a newer python is preferred to an older python3". On such a Mac the hooks still run `python3` (`run_hook.sh:35`), so the skills and the hooks would use different interpreters. The hooks ran on `python3` before this merge too.

None of these looks wrong. They are behaviour changes that the changelog does not list.

### 13. A small difference between the two packages in PR #57 (demonstrated)

See the PR #57 section.

### 14. `test_file_tools.py:64` fails when the suite runs as root (demonstrated)

- The check uses `os.access(snap, os.W_OK)`, which is always true for root. It fails as root even though the snapshot is mode `0o444`. Details are in 'Test run'.
- Checking the mode bits on POSIX (`stat.S_IMODE(...) & 0o222 == 0`) would not depend on the user. So would the `read_only` field alone, which the check already reads.
- This is new in this merge, because `test_file_tools.py` is new.

## The six questions of the ticket

1. **A test weakened, skipped, or made to pass on Windows by checking less.**
   - On macOS and Linux: one slight loosening (finding 10). Nothing else checks less there.
   - On Windows, by design: the skips and loosenings in finding 8, which conflict with the wording of `AGENTS.md:50`.
   - Not a weakening, but a new test that fails as root: finding 14.
   - `test_shell_neutral_commands.py:344-348` records the PowerShell 5.1 double-quote loss as an "info" line and does not check it. That matches the stated known limit.
2. **A change in what a skill does or tells the agent on macOS/Linux beyond the changelog.**
   - Finding 1, the Codex single-to-double quote change, which is a regression in Bash.
   - Finding 12, which lists the rest; none of those looks harmful.
3. **SKILL or workflow text that became wrong, ambiguous or contradictory.**
   - Finding 2 (one line against a multi-line block).
   - Finding 1 (draft text in double quotes, with no PowerShell note in the workflow prompts; with a PowerShell-only note in the Codex SKILLs).
4. **The hooks.json command line under each shell.** It works as designed in dash, bash, zsh and PowerShell 7.4.6 (run), and in Windows PowerShell 5.1 and Git Bash (Windows CI log). cmd is by inference only. The only failures are the pre-existing ones in finding 11.
5. **The two packages behaving differently where they should not.**
   - `local_sources.py`: identical at `9b57b18` and at `0a31d5e`.
   - `source_options.py`: differs only in `PROJECT_FILE` (`"CLAUDE.md"` against `"AGENTS.md"`), at both commits.
   - Bluebook-form and symbol-spacing parity: the `run_tests.py` checks pass, per the CI run. My local run's summary is in 'Test run'.
   - Different behaviour where there should not be: the case-name quoting in finding 1 (Codex in double quotes with a PowerShell-only note, Claude prompts in double quotes with no note), and the PR #57 differences below.
6. **AGENTS.md rules that are wrong, missing, or checked by no test.**
   - Wrong: line 40 (finding 3), line 44 (finding 4), line 8 (incomplete, finding 6).
   - Checked by no test: lines 24-25 (finding 7). The `selectors` rule (line 33) is followed: `local_sources.py` now reads on a thread. No test forbids `selectors`.
   - Contradicted by the merged tests: line 50 (finding 8).
   - Missing: nothing says that hook scripts may skip `use_utf8()` because the launcher passes `-X utf8`, which is what the code assumes.

## Commit 37b2c79, test by test

I read 37b2c79 line by line. For each test it changed, what the test asserted before and after:

- **`claude-code/hooks/tests/test_quote_check.py`**
  - Before: the fixture text replaced `@TMP@` with the temporary path as is.
  - After: with `json.dumps(tmp)[1:-1]`, the JSON-escaped path.
  - Same assertion. Identical on POSIX, where the path has no backslash. Not weakened.
- **`claude-code/skills/cite-check/scripts/test_extract_cites.py`**
  - Before: a `ZipFile` was left open.
  - After: it is closed with `with`.
  - The assertions are unchanged.
- **`claude-code/skills/cite-check/scripts/test_findings_diff.py`**
  - Before: drafts were written in text mode.
  - After: they are written as bytes.
  - Identical bytes on POSIX. Assertions unchanged.
- **`claude-code/skills/cite-check/scripts/test_local_lookup.py`**
  - Before: `assertEqual(result["sweepCommands"], [[str(HERE/"zotero_sweep.py"), str(extract), str(report_path), "--ids", "1"]])`.
  - After: `assertEqual(len(result["sweepCommands"]), 1)` and `assertEqual([Path(a) for a in sweep[:3]] + sweep[3:], [HERE/"zotero_sweep.py", extract, report_path, "--ids", "1"])`.
  - Slightly looser (finding 10).
- **`claude-code/skills/cite-check/scripts/test_workflow_data.py`**
  - Before: `dataPath == abspath(mod)`, and the platform check `printed_path(abspath(mod)) == abspath(mod)`.
  - After: `dataPath == printed_path(abspath(mod))`, where `printed_path` is the identity on POSIX. The platform check is now `samefile`, plus equality on POSIX or 'no backslash' on Windows.
  - The two harness cases pass `printed_path(...)`.
  - Not weaker on POSIX.
- **`claude-code/skills/legal-research/test_file_tools.py`**
  - Before: draft mode `== 0o644`.
  - After: `== draft_mode and (draft_mode == 0o644 or not POSIX)`.
  - Same on POSIX; looser on Windows by design.
- **`claude-code/skills/legal-research/test_workflow_args.py`**
  - Change: `encoding="utf-8"` added.
  - Not weakened.
- **`claude-code/skills/proofread/scripts/test_proofread_endnotes.py` and `test_proofread_headers_footers.py`**
  - Change: `golden_subs` adds JSON-escaped forms of the paths; `golden_text` rewrites `<OUT>\\x` to `/` on Windows only; keys use `as_posix`; the Markdown draft is written as bytes.
  - All of these are no-ops on POSIX. Not weakened.
- **`.github/workflows/tests.yml` and `run_tests.py`**
  - Change: `RUN_TESTS_TAIL_LINES` ("300" in CI) sets how much of a failing program's output is shown.
  - This changes output only, not what is checked.

The other test changes in the merge are mostly an added `encoding="utf-8"`, a `USERPROFILE` beside `HOME`, and `Path.as_uri()` in place of `file://` text. I read all of them (claude-code side) and skimmed the Codex test diff for changed assertions. Three behaviour-following changes, all looked at:

- the find-cite test asserting the Write tool instead of the here-document;
- `test_quote_check.py`'s hook-command assertion, which moved from `startswith("python3 -I -B ")` to the launcher form, and which `test_hook_launcher.py` covers in more depth;
- `codex/internal-proofread/scripts/test_replacements.py`, which normalises CRLF in the schema before hashing on Windows only.

## Hook command under four shells

The script and inputs are in the session scratchpad and are not committed. `hooks.json` and `run_hook.sh` were taken from `9b57b18`. The hook script was replaced by a stand-in that:

- echoes its stdin,
- prints curly quotes and `§`,
- reports `-I`, `-B` and `-X utf8`,
- exits 2.

Shells:

- dash, bash and zsh 5.9: each run twice, once with the command text substituted as Claude Code does for `sh -c` and once with only the environment variable set.
- pwsh 7.4.6: with `${CLAUDE_PLUGIN_ROOT}` rewritten to `${env:CLAUDE_PLUGIN_ROOT}`, as the Claude Code hooks reference describes for PowerShell.

Results:

- **Roots with a space, a single quote, a trailing backslash, or `x #> y`:** exit 2 passed through in every shell and mode, stdout came back byte for byte, and the stand-in reported `I=1 B=1 utf8=1`.
- **Roots with `$HOME`, a backtick, `$(touch CANARY)` or `"`:**
  - Substituted under dash, bash and zsh: exit 2 from `sh: 0: cannot open …/run_hook.sh: No such file`, and the canary file was created for the backtick and `$(…)` roots.
  - Environment-only, and under pwsh: correct.
  - This is pre-existing (finding 11).
- **Root unset or empty:**
  - Under dash, bash and zsh, "sh: 0: cannot open /hooks/scripts/run_hook.sh: No such file", exit 2.
  - Under pwsh, "can't open file '/hooks/scripts/quote_check.py'", exit 2.
- **Empty stdin:** exit 0 in all four shells, and the stand-in received empty input.
- **No `python3` on PATH:**
  - dash, bash and zsh: exit 127, "run_hook.sh: 35: exec: python3: not found". This is the documented 'no probe on macOS/Linux' path, and 127 does not block.
  - pwsh: exit 0 and "legal-research hook: no working Python 3 found (tried python3, python, py -3); quote_check.py skipped".
  - With `OS=Windows_NT` (the Git Bash branch), dash, bash and zsh print the same message and exit 0.

Not run here, by inference from the text and the Windows CI log of run 50433540725:

- **Windows PowerShell 5.1.** The PowerShell part passes only single-quoted arguments with no double quotation marks inside them, and a script path that 5.1 quotes itself. So the 5.1 quote-dropping limit does not reach the hook. The CI's PowerShell step ran the hook tests under `powershell` (5.1) with no `sh` on PATH, and they passed.
- **Git Bash.** It takes the `OS=Windows_NT` branch. The CI's Git Bash step passed.
- **cmd.** If a hook ever ran under cmd, the line would be a single `set` command: `;` does not separate commands there. Nothing would run, and the hook would be skipped silently with exit 0. The Claude Code hooks reference names only `sh` and PowerShell for the shell form, so this should not arise.

## Test run

Run in this session: `python3 /home/user/worktrees/c4-skills/run_tests.py` at `9b57b18`, Python 3.13.18 on Linux, with no `pwsh` on PATH. The PowerShell parts of the tests therefore skipped here; I ran pwsh 7.4.6 separately, for the hook experiments only. Summary lines, verbatim:

```
legal-research-skills checks (Python 3.13.18)
  FAILED (exit 1)        claude-code/skills/legal-research/test_file_tools.py
  112 test programs, 111 passed
  238 Python files compiled, 0 failed
  2 shared local-source helpers checked, 0 diverged
  3 symbol-spacing detector copies checked, 0 problems
  2 Bluebook-form modules and 4 data copies checked, 0 problems
  70 relative Markdown links checked, 0 broken
  14 SKILL.md files checked, 0 problems
  7 Codex UI metadata files checked, 0 problems
  plugin legal-research v1.6.50: 7 skills, 0 stale paths, 0 problems
FAILED: 1 problem(s)
- claude-code/skills/legal-research/test_file_tools.py:
```

The run took "real	16m35.598s". It was slow because another session's test run was going at the same time, and it ended with `exit=1`.

The one failure is "FAIL snapshot: the copy is write-protected". When I ran `test_file_tools.py` on its own, it printed that line and "1 failure(s)".

The cause comes from this session, not from the code: the session runs as root. The check at `test_file_tools.py:64` is `not os.access(snap, os.W_OK)`, and for root `os.access` reports a file writable whatever its mode. A probe showed this: a file with mode `0o444`, read as root (euid 0), gave `os.access(f, os.W_OK)` → `True`.

In the same check, `file_tools.py` reported `read_only` true. The same check passed on CI, which does not run as root. So `file_tools.py` behaves correctly, and the test fails only when the suite runs as root, for example in a container. That makes it a low finding (14 below). I could not repeat the run as an unprivileged user here: the scratch folder is not readable by `nobody`.

CI for `9b57b18` (run 50433540725): all six jobs succeeded, three Linux and three Windows. Its Windows PowerShell step printed "info powershell: a straight double quotation mark inside single quotes arrives as ['say hi now']": the known 5.1 limit, recorded and not checked.

## PR #57 (`0a31d5e`), reviewed separately

The PR moves free text from a draft, a source or the user off the command line and into UTF-8 files written with the Write tool, read through `--…-file` options. It covers both packages.

Fixed:

- Finding 1, on both sides:
  - `cl_case_tools.py --name-file`;
  - `verify_quotes.py --json` for quotations in the legal-research prompts (`QUOTE_ARG` is gone);
  - `--citation-file` and `--name-file` in the Codex text.
- Finding 2: `save_memo.py --header-file/--footer-file` (`legal-research/SKILL.md` at `0a31d5e`, around line 419).

After the PR, no `"<case name>"`, `"<quote>"`, `"<Title>"`, `"<terms>"`, `"<description>"` or header/footer placeholder is left on a command line in the claude-code SKILL files, references or workflow prompts. I grepped every `python3`/`${PY}` line for quoted placeholders at both commits. CI run 50438415492 on `0a31d5e` succeeded in all six jobs.

Findings on the PR:

- **The two packages now state different rules for citations (demonstrated, from the text).**
  - The Claude SKILLs say: "Paths, ids, URLs and citations stay on the command line, in double quotes" (`claude-code/skills/legal-research/SKILL.md`, interpreter note).
  - The Codex SKILLs say: "Keep paths, IDs, URLs and fixed choices on the command line". They move citations to `--citation-file` (for example `codex/cite-check/references/case-review.md`).
  - One rule should hold for both. A citation is draft text, but rarely holds `$` or a backtick.
- **The two file readers differ on a final lone CR (demonstrated).**
  - Claude: `utf8_stdio.read_text_file`.
  - Codex: `text_arguments.read_text_argument`.
  - For a file holding `A v. B\r`, the Claude reader returned `'A v. B\r'`. The Codex docstring and code drop "one final CRLF, LF or CR".
  - Edge case only.
- **The Codex file names are relative and do not say where they go (inferred).** The Codex note says to save the text "in hidden scratch space". The commands then name bare relative files such as `REQUEST.txt`, `EVENT.txt` and `MODEL.txt` (`codex/build-zotero-library/SKILL.md:15-18` at `0a31d5e`). These resolve against whatever the current folder is. Before `init_run.py` there is no run folder yet, so an agent may write them beside the user's work. A named place would remove the doubt: for example under `<project>/.codex-memo/`, which the skills already use.
- **`windows_safe_name` is unchanged (demonstrated by diff).** Finding 3 stands after the PR. The PR adds to the legal-research note that a file name made from a title "leaves out `$`, the backtick and double quotation marks". That is an instruction to the agent, not something the helper does.
- **No `CHANGELOG.md` entry and no version change in the PR.** The new `--…-file` options are user-visible to anyone who runs the scripts by hand. `AGENTS.md:53-55` asks for this only 'before a release', so this is a reminder, not a fault.

Read in PR #57:

- in full: the claude-code non-test diff, including `utf8_stdio.py`;
- changed lines only: the Codex Markdown diff, the Codex script diff and `text_arguments.py`.

Not read in PR #57: `claude-code/skills/test_text_file_options.py`, the PR's changes to `test_shell_neutral_commands.py`, and `test_codex_shell_commands.py`. I did not run `run_tests.py` at `0a31d5e`; I rely on CI run 50438415492 for it.

## Not confirmed

- Whether the Write tool can write to the system temporary folder (the WIN9 fallback 'with none, the system's temporary folder') without a permission prompt in a confined run.
- Whether `/legal-research:setup`'s probe of `python3` on a Mac without the Command Line Tools opens the macOS install dialog, as `/usr/bin/python3` can. I have no Mac here.
- Whether any user runs Claude Code with fish or another non-POSIX login shell, and whether that could reach the hook line. The hooks reference says the shell form uses `sh -c`, so probably not.
- Whether `test_codex_shell_commands.py`'s PowerShell test actually ran, rather than skipped, on the Windows runners (finding 9).

## What was read, and what was not

**Read line by line:**

- **Repository rules and CI:** `AGENTS.md` (new), `.github/workflows/tests.yml`, and the 1.6.50 and 1.7.18 changelog entries.
- **Hooks:** `hooks.json`, `run_hook.sh`, and `claude-code/hooks/tests/test_hook_launcher.py`.
- **Commit 37b2c79:** all of it.
- **New Claude-side files:**
  - `claude-code/skills/test_shell_neutral_commands.py`
  - `file_tools.py` and `test_file_tools.py`
  - `test_save_memo_windows_names.py`
  - `test_setup_python_command.py`
  - `windows_safe_name` and the header/footer code in `save_memo.py`
- **Claude-side diffs:**
  - the diffs of every claude-code SKILL file and `*.workflow.js`;
  - the script diffs for `fetch_page`, `check_memo_quotes`, `zotero_servers`, `citation_ledger`, `local_lookup`, `local_sources`, `prepare_support_units`, `source_options`, `zotero_sweep`, `check_source`, `library_inventory`, `quote_receipt`, `extract_proof`, `setup.py` and `zotero_lookup`;
  - the full claude-code test diff;
  - the diffs to `INSTALL.md`, `TECHNICAL.md`, `CLAUDE.md` and `codex/README.md`.
- **Codex side:** the whole Markdown diff (SKILL files and references), and the whole script diff apart from the added `use_utf8` lines, which I counted rather than read (90).

**Skimmed, not read line by line:**

- the Codex test diff (I read every hunk that touches an assertion, a skip or a platform branch);
- the remaining small claude-code script diffs (`attach_pdf`, `crop_pdf`, `extract_cites`, `findings_diff`, `prepare_units`, `run_usage`, `verify_quotes`, `workflow_data`, `citeform`, `cl_case_tools`, `md2docx`, `prior_memo`, `probe_sources`, `check_cite`, `redline_docx`), which I checked for anything beyond `use_utf8` and `encoding=`;
- the root `test_codex_*.py` and `test_local_source_parity.py` diffs.

**Not run:** anything on Windows or macOS. Windows PowerShell 5.1, Git Bash and cmd are covered only by inference and the CI log. Not run either: the plugin inside Claude Code, and `run_tests.py` at `0a31d5e`.

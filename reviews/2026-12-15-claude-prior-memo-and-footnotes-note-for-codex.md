# Note for Codex: an earlier memo in a follow-up run, and footnote selections the draft lacks (2026-12-15)

Written by Claude for ticket SK1 (Dubitante app repository, `Handoffs/2026-12-15 Claude SK1 ticket ...`). Plugin 1.6.48 changes only `claude-code/`. Nothing under `codex/` was changed. This note says what the Claude side now does, and what would match it on the Codex side if Dan wants that. It is not a request to change anything until Dan decides.

## 1. A research run that follows up an earlier memo (legal-research / legal-research-memo)

What the Claude plugin now does (`claude-code/skills/legal-research/legal-research.workflow.js`, new argument `priorMemo`; `prior_memo.py`; `SKILL.md`):

- One optional argument names one earlier memo: an absolute path to a `.md` or `.markdown` file. A path that is not of that form is refused before any agent runs.
- The first agent runs `prior_memo.py`, which checks that the file exists, is a regular non-empty UTF-8 file of at most 8 MiB, and prints its SHA-256. A file that fails this stops the run as an argument error, before Scope. It is never skipped silently.
- The agent then reads the memo and lists the authorities it relied on, at most 20.
- Scope and Draft are each told to read the memo in full first, under one rule: it is earlier work, not authority; build on it and do not redo what it settles; verify anything relied on from it as any other source; cite the sources, never the memo; the new memo stands alone and says what it takes from the earlier one; never write to it.
- The memo's authorities join the candidate pool tagged, so triage can choose to read them in full. Any of them the new memo cites is cite-checked like every other citation.
- The memo itself is kept out of everything that counts as a source: the candidates, must-read list, cited authorities, readers' kept texts (the quotation check) and held link addresses.
- The result gains `priorMemo: {path, sha256, bytes, title, ...counts}`. Without the argument, every prompt and the result are byte for byte as in 1.6.46. That was checked across the 58 harness scenarios that do not pass it.

What the Codex skill has today: `references/source-protocol.md` treats prior memos as leads, and SKILL.md mentions a prior-memorandum delta for deep scholarly work. The app's FU2 ticket puts a read-only copy in the run's work folder and appends an instruction paragraph to the Codex lead's prompt. That ticket's handoff judged that the Codex skill needs no change, because its lead reads the prompt and can open the copy. Claude has not tested that judgement.

What would match the Claude side, if Dan wants it:
- `init_research_run.py` takes an optional `--prior-memo <path>`. It checks the file as `prior_memo.py` does and records the path and SHA-256 in the run manifest.
- `validate_research_run.py` refuses a run whose source ledger, claim ledger or authorities table lists the earlier memo, or a path inside it, as a source.
- SKILL.md tells the lead the same rule in the same words.

Why: today the record says nothing about which memo a Codex follow-up built on, and nothing deterministic stops the earlier memo from being cited as an authority.

## 2. Footnote selections that name notes the draft does not have (cite-check)

What the Claude plugin now does:
- `claude-code/skills/cite-check/scripts/prepare_units.py --footnotes` settles the request against the draft's own footnote numbers.
  - It prints `unit_ids`, `footnotes` (only notes the draft has) and `missing` (requested numbers it lacks, as `"99"` or `"14-20"`; a range is never expanded past the draft), and `last_footnote`, the draft's highest footnote number.
  - It exits 1 with a plain message when no requested note exists.
- The workflow refuses a `footnotes` number above both `footnoteCount` and the optional `lastFootnote` before any agent starts. The two differ when a Markdown draft has a marker whose note was never written.

What the Codex side has: `codex/cite-check/scripts/prepare_run_options.py` `parse_footnotes` already refuses any selection containing a note the draft lacks, with the message 'selected footnotes must be nonempty and present in the draft'. The app's CR1 handoff confirmed that `init_run.py` turns this into an error before Codex starts. So Codex never records a missing note as checked, and no change is needed for correctness.

There are two differences, for Dan to decide whether they matter:
- Codex refuses a mixed selection (2 and 99) outright. Claude now checks note 2 and reports 99 as missing.
- The Codex message does not name the missing numbers.

If Dan wants the two to agree, Codex could either:
- name the missing numbers in that error, or
- adopt the drop-and-report behaviour, with `missing` in the printed options.

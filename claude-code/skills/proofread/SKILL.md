---
name: proofread
description: Proofread DOCX, Markdown or text drafts for typos, grammar, missing or doubled words, internal consistency, Part, TOC and note references. Return a location-ordered report with verbatim find-strings. Ordinary proofreading excludes substantive editing, source verification and Bluebook review. On explicit request use Format brief to style a Word copy or build a table of contents, Edit for length to shorten a brief or meet a word limit, Argument review to test an opening brief, Reply review to compare a reply with opposing arguments, Cross-reference review for contents, roadmaps and other brief or appendix references, Record review to check assertions against supplied volumes, or Filing copy review for the final PDF. Use Cite-check for authority checks and brief citation form.
---

# Proofread

An internal proofreading pass over an article draft — the prose itself, not the citations.
Deterministic scripts do extraction, chunking, and the mechanical lint (doubled words,
footnote-call-before-punctuation, unbalanced quotes/parens, supra/infra note-number
direction breaks, Part-label existence, heading-outline rules) for near-zero tokens; model
agents read every sentence chunk-by-chunk, two whole-document agents adjudicate consistency
(hyphenation, spelling, capitalization, terminology drift, TOC staleness, roadmap-vs-
structure), and a **mandatory skeptical re-verification of every candidate finding** keeps
false positives out of the report (the cite-check lesson: no finding ships unvetted).

**Python command.** The commands below start with `python3`. Where `python3` does not start
Python (usual on Windows, where it is often only a shortcut to the Microsoft Store), use the
command `/legal-research:setup` reports as `python_command` (`python` or `py -3`) in its place,
in every command. If that report is not at hand, try `python3`, then `python`, then `py -3`,
and keep the first that starts. Each command is one line that runs unchanged in Bash, zsh
and PowerShell (Claude's shell on Windows): run it as written, on one line. **Words from the
draft or the user never go on a command line** (a title): write them with the Write tool,
exactly and nothing else, to a file in the session scratchpad (`<scratch>` below), and pass that
file's path with the script's file option, as the commands below do (`--title-file`). On a
command line a shell changes such words: PowerShell expands `$` and the backtick inside double
quotes and ends an argument at a curly double quotation mark, and Windows PowerShell 5.1 drops
straight double quotation marks from an argument. Paths, ids and URLs stay on the command line,
in double quotes, except a path that holds the draft's own name (the draft, and files named after
it): a `$` or a backtick in a file name is changed there too, so write that path the same way to
a file and pass it with `--src-file` or `--dst-file`, as the commands below do.

**Format brief.** When the user wants a formatted Word brief, paragraph styles or a live table of contents, follow [Format brief](references/format-brief.md) and return after that task. Preserve a well-formatted document. Writing style suggestions and routine proofreading never trigger document formatting.

**Brief tools.** Run only the tasks requested. Use [Cross-reference review](references/cross-reference-review.md) for a focused reference audit, [Record review](references/record-review.md) to test factual support in expressly supplied record volumes, and [Filing copy review](references/filing-review.md) for a final PDF. Follow the chosen guide and return after that task. These are separate from normal Proofread. Never infer consent to open a record, start another check or submit a filing. If multiple tasks are requested, preserve separate scopes and results.

**Argument review.** To test an opening brief before the opposition files, follow [Argument review](references/argument-review.md). Use the decision under review if supplied. Return after this review unless counsel requested other work. Do not infer this mode from an ordinary proofreading request.

**Reply review.** To check a draft reply against an opposing brief and optional opening brief, follow [Reply review](references/reply-review.md) and return after that comparison. This separate mode needs an explicit request. A host asking for ordinary Proofread must still receive ordinary Proofread.

**Edit for length.** For an explicit request to shorten a brief, follow [Edit for length](references/edit-for-length.md) and return after that review. Use the folder containing this SKILL.md as the skill directory. Do not infer this mode from style suggestions or an ordinary host proofreading request. If both reviews were requested, run each separately. The instructions below govern ordinary proofreading.

DOCX headers and footers are now read, including first-page author notes; generated
page furniture is excluded. Repeated prose is reviewed once with every section/type
listed, in additional chunks that leave the body chunks unchanged.

Referenced DOCX endnotes are read in reference order, with their displayed numbers,
and receive the same note-level proofreading as footnotes in a separate series.
They travel with their body call sites and appear after footnotes in each report category.

Endnote records use `endnotes`, `where: endnote`, and `en.<label>` locations; inline
markers are `[EN#<label>]`. Copy the supplied location exactly. Numbering supports
decimal, lower/upper Roman and lower/upper letter formats, starts, section restarts,
and custom marks stored as text in the reference run; the absent-format default is
lower Roman. Unsupported formats fall back to that default with a limitation;
page restarts cannot be determined without pagination. Repeated labels get an `@N`
reference-order suffix for location identity only. Ambiguous restarted references,
and unqualified body/header/footer note references when both series exist, are
suppressed rather than guessed. All note comparisons stay within their own series.
Pass extraction `limitations` to the workflow and disclose them in the report.

Comment-body prose, image-only text, equation/embedded-object contents and imported
`altChunk` content have no dedicated reader. Unreferenced endnotes and separator
entries are excluded. Text-box coverage and final layout are not guaranteed.

Header/footer records in `proof.json` and chunks use `headers_footers`, with a
`location` object (`where` plus `occurrences`: part, type, section, paragraph `para`,
and segment) and an exact `location_label`. Copy the complete label into findings.
Sections, physical paragraphs and prose segments are one-based; segments on opposite
sides of an excluded field are separate, so never join them into a find string. The
full-text files use the same bracketed labels. First-page header/footer findings sort
before the body; other header/footer findings sort after footnotes and endnotes, within each
report category. A shared record with any first-page occurrence sorts with first-page
stories. Local citation typography and pincite checks apply to this prose; footnote
terminal punctuation, note-order and short-form-distance rules do not. Explicit
first/even references are reviewed even when their display switch is off; later
sections inherit references until replaced. No pagination is inferred.

**Scope of the citation side** (recalibrated 2026-07-14 after the Codex-memo comparisons):
the deterministic layer DOES check mechanical citation typography and internal citation
consistency — unfilled `_`/`__` placeholders, `Id..`, `§`-spacing, `U. S.`, signal commas,
mixed signals ("see also generally"), mid-cite `(citing Id.)` capitalization, missing
terminal punctuation, page-range dash style, pincites below a cite's own first page,
year-shaped pincites ("596 U.S. 845, 2017 (2022)"), full case cites missing their decision
year, U.S.-Reports volume↔year sanity (585 U.S. can't be 2013), the same case cited with
different volumes across footnotes (signal words stripped before keying — the Jardines
lesson), `Name, supra note N` targets that don't contain that name, and a ≥12-word passage
repeated nearly verbatim in a nearby paragraph (duplicated-quotation residue). None of that
needs an external source.

**SHORT FORMS** (added 2026-08-10 on reader feedback): a full citation repeated within
Bluebook R. 10.9's five-footnote window where the short form belongs; a case short form
stranded past that window, or with no full cite before it anywhere; a secondary source
cited in full twice when R. 4.2 calls for `Author, supra note N`. All decidable from the
draft alone — see `${CLAUDE_PLUGIN_ROOT}/skills/legal-research/bluebook-typeface-and-short-forms.md`
for the rules as applied.

**BLUEBOOK TABLES** (added 2026-12-18; every input type): the same checks `/cite-check`
runs, from the 22nd edition's tables in `legal-research/bluebook_tables.json` (read
by the script alone) — court-and-date parentheticals (R. 10.4, T7, T10), case names in
citation clauses with T6/T10 words left in full (R. 10.2.2; never a textual sentence),
`et al.` / `State of` / `United States of America` in a case name (R. 10.2.1), months in
citation dates (T12), statutes, rules and restatements against R. 12 and each state's code
forms in T1.3 (`legal-research/bluebook_t1_codes.json`), constitutions (R. 11), pages, notes and
sections (R. 3.2, R. 3.3, T16), history phrases (T8) and judges in parentheticals (R. 9, T11).
Categories `cite-court-paren`, `cite-case-abbrev`, `cite-case-name`, `cite-month-abbrev`,
`cite-statute`, `cite-constitution`, `cite-subdivision`, `cite-history`, `cite-judge`; they go through the verify pass like the other citation mechanics, and
past eight of one kind the rest become one conventions row. Rules as applied: section 4 of
`${CLAUDE_PLUGIN_ROOT}/skills/legal-research/bluebook-typeface-and-short-forms.md`.

**SPACE AFTER § AND ¶** (added 2026-11-26; `.docx` only): every section and
paragraph symbol should be followed by a non-breaking space, so a line never ends on the
symbol. The extractor reads this from the Word file's own characters (the text every agent
reads shows all spaces the same) and reports ONE row in the report's conventions table:
how many symbols have a non-breaking space, how many have an ordinary one, a few examples,
and the Word replacement that fixes them all (find the symbol and a space, replace with
the symbol and `^s`). Symbols inside Zotero citations or other Word fields are counted
separately, because a typed fix there does not last; the row says to make the replacement
after the fields are unlinked. It is never a finding per symbol and it does not go through
the verify pass. When the redline is on, the redline writer makes the change itself, as
tracked changes, for every plain case outside a field (step 5, `--symbol-spaces fix`).
Make sure the row reaches the report you save; if the workflow's report dropped it, add it
from `proof.json` → `formatting.symbol_spacing` and `formatting.conventions`. Headers and
footers are not read for this, and a markdown or plain-text draft is not checked at all
(say so in the coverage notes when the draft has § or ¶ in it). Typography, not a Bluebook rule.

**TYPEFACE** (added 2026-08-10, `.docx` only): the extractor now resolves run properties
(`w:i`, `w:smallCaps`, `w:caps`) through character *and* paragraph styles, so italics and
small caps ARE checked — signals/`Id.`/`supra` left roman, the `note N` after an italicized
`supra` wrongly italicized, italics spilling onto the comma before a citation, small caps
broken mid-word, and case-name italicization against R. 2.1(a) (roman in a full cite
standing in a citation clause, italic in a textual sentence or short form). This also
fixes the reverse problem: an ALL-CAPS Part header is stored as ordinary text with the caps
coming from the style, so proofers used to argue about the capitalization of words the
reader never sees that way. Those paragraphs now carry a `display` flag and are off-limits
for capitalization findings.

**Typeface findings show the passage as set** (1.6.55, on a beta tester's report that the
plain find string, shown as code, hides which letter or comma is in the wrong typeface).
The find string stays exactly as it was: tag-free, for Cmd+F, shown as code. Beside it the
report adds `— as set:` and the same passage as the draft sets it: italic letters in
italics, italic punctuation (which italics cannot show) as `⟨italic: ,⟩`, small capitals as
`⟨small caps: …⟩` and Word's All caps setting as `⟨all caps: …⟩`, with a one-line key before
the first one. No model writes it: one agent runs
`legal-research/typeface_as_set.py` on `fulltext_fmt.txt` and copies its output back, and the
workflow uses a result only when its checksum (over the finding's id, find string and location,
the tagged text, the script's Markdown and a run tag), its tags, its text (without tags it
must be the find string exactly) and its Markdown (it must be what the workflow itself renders)
all check. The workflow, not a model, puts each rendering right after the code span holding
that finding's find string on the line naming its location; if there is no such line, or more
than one, the finding gets none. A passage the script cannot find on the line its location
names, that the draft sets two ways, or whose result does not check gets no `as set` at all.
**Trust limit:** the checksum is unkeyed and the run tag stands on the agent's command line, so an
agent bent on altering a result could recompute both. The rendering is trusted only as far as
that one agent copies the script's output faithfully; the checks catch retyping and a result
moved to another finding, not deliberate forgery. The run tag is not a nonce: a workflow has no
run id, clock or randomness, so it is `runTag` when the caller passes one, else a hash of
`snapshotTime`, the snapshot's SHA-256, the marked-up copy's path and the items. Pass
`snapshotTime` (step 4 does) and it differs from run to run; without it, two runs on the same
items in the same folder get the same tag, and an earlier run's copied output would check.

**What it is NOT:** citation/quotation verification against real sources (that's
`/cite-check` — the two compose: proofread the prose, cite-check the authorities), a full
Bluebook linter (signal order, citation order, and the rest of full-cite composition stay
out of scope), or a substantive editor. Suspicious text INSIDE quotations is never asserted as a
draft error — it ships as an **author query** ("verify this quote against its source").
Indentation and block-quote layout remain invisible; on the markdown fallback path the
whole typeface layer is switched off rather than guessed at.

## How to run

### 1. Parse the request
- **draftPath** — the draft (required). `.docx` is canonical; `.md`/`.txt` with pandoc
  footnotes works.
- **deep** — TWO independent proof passes instead of one: extract twice (1800- and
  1200-word chunks — different boundaries, so different eyes on every passage) and pass the
  concatenated chunk lists as `chunkFiles`; fuzzy dedup + verify absorb the overlap.
  Calibration (2026-07-14, NOTES.md) showed single-pass proofreading is stochastic —
  ~75–80% overlap between two same-model passes, each catching real errors the other
  missed — so a second offset pass buys far more recall than smaller chunks alone. Also
  smaller verify batches and a higher soft cap. Turn on for a near-final draft.
- **style** — opt-in: also surface genuine style problems (confusing sentences, unintended
  repetition), clearly separated in the report. Default OFF — proofreading, not editing.
- **fable** — opt-in: run the per-chunk proofers on Fable instead of Opus ("call in
  fable", "use the big model", typically alongside deep for a final pre-submission read).
- **redline** — opt-in, `.docx` drafts only: besides the report, make a marked-up COPY of the
  draft with the clear corrections as tracked changes and everything else as comments
  (step 5). Default OFF. The draft itself is never edited.

Model map: proofers **Opus** (Fable with the flag); consistency, verify, and report always
inherit the session model — verify is the false-positive gate and the report is the
deliverable, so those never run on a smaller model.

### 1b. Ask up front — depth, style and redline — in ONE dialog (author's call 2026-08-09; style added 2026-10-27, `../DESIGN-upfront-dialog.md`)

**Unless the request already settles all of them, ASK before doing anything else** — one
`AskUserQuestion` carrying up to three questions, up front, so the choices are made before the
snapshot rather than surfaced as an offer after a standard run has already finished. Depth changes the
extraction (step 3 runs the extractor once or twice), so it cannot be changed later
without re-running.

**Skip a question the request already settles, by dropping it from the call** — never ask it
with a preselected default. "Deep", "thorough", "near-final", "pre-submission", "call in
fable", "use the big model", "quick pass", "standard" settle Depth; "style", "flag confusing
sentences", "editing too" settle Style on, and "just proofread" or "typos only" settle it off;
"redline", "tracked changes", "marked-up copy" settle Redline on, and "report only" settles it
off. Don't re-ask what they just told you. Also skip on an explicit re-run of a configuration
already chosen this session. When all are settled, make no call.

**Question 1 — Depth** (header `Depth`), three options in escalating order:

| Option | Args | What to say |
|---|---|---|
| **Standard — one pass** | `deep:false, fable:false` | One 1800-word-chunk pass, Opus proofers. Good for a working draft or a quick check. |
| **Deep — two offset passes** | `deep:true, fable:false` | Two independent passes (1800 + 1200 chunk boundaries). In one calibration run this surfaced roughly a quarter more confirmed findings at no wall-clock cost (the wider fan-out parallelizes) — one draft's numbers, not a guarantee. For a near-final draft. |
| **Deep + Fable** | `deep:true, fable:true` | Deep, plus the per-chunk proofers on Fable. The final pre-submission read. |

Give the real reason in the option descriptions, not just labels: single-pass
proofreading is stochastic (~75–80% overlap between two same-model passes — each misses
real errors the other catches), so **depth buys recall that a better per-pass model does
not**. Don't tag a default "(Recommended)" — the right tier depends on how near-final the
draft is, which the user knows and you don't. If they say, note it and move on.

**Question 2 — Style** (header `Style`), in the same call:

| Option | Args | Description shown |
|---|---|---|
| Off (default) | `style:false` | Proofreading only: typos, grammar, missing or doubled words, consistency. |
| On | `style:true` | Also flags confusing sentences and unintended repetition, in a clearly separated section. This is editing, not proofreading, and it is opinion; turn it on when you want a second reader's reactions. |

**Question 3 — Redline** (header `Redline`), in the same call, and only for a `.docx` draft
(drop it for markdown or plain text, where no redline can be made):

| Option | Args | Description shown |
|---|---|---|
| Off (default) | `replacements:false` | The report only. |
| On | `replacements:true` | Also saves a marked-up copy of the draft next to it: corrections and judgment calls that have an exact replacement as tracked changes you can accept or reject in Word, style suggestions, queries and anything that needs your wording as comments. In a citation generated by Zotero, a pincite, signal or parenthetical is corrected in the citation's stored data as well as on the page; anything that comes from the library item becomes a comment saying to fix it in Zotero. Your draft itself is not touched. |

An earlier version of this step kept `style` out of the dialog because a second decision
"taxes every run." That reasoning predated multi-question dialogs: one `AskUserQuestion` call
now holds up to four questions in a single interaction, so the tax is one more row in a dialog
that already appears, not a second interruption — and a user who does not know the option
exists never finds it otherwise. Fable stays inside the Depth ladder, not a question of its own.

**When `AskUserQuestion` is unavailable** (a headless or scheduled run), use the defaults —
Standard, style off, no redline — and state them in the deliver message and the report
footer. A host program that runs this skill states its own choices in its prompt; follow them.

### 2. Snapshot the draft (always)
Live OneDrive/Word co-authoring changes the file between reads — the smoke-test draft
gained/lost footnotes across three reads in one morning. Copy the draft to the session
scratchpad first and run everything off the snapshot; record the snapshot time for the
report's provenance line. Write the draft's path, exactly and nothing else, with the Write tool
to `<scratch>/draft-path.txt`, then run

```
python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/file_tools.py" snapshot --src-file "<scratch>/draft-path.txt" "<scratch>/snapshot.docx"
```
It copies the draft, write-protects the copy and prints one line of JSON. Record its `utc`
as the snapshot time; the extractor computes the snapshot's SHA-256 (in `proof.json`)
— both go into the workflow args, and the workflow writes them as the report's last line.

**The draft is read-only to this skill — structurally, not just by convention.** The
original draft's path goes into the snapshot step above (its path file and command) and NOWHERE else: never into Workflow args,
never into an agent prompt. Everything downstream reads only the write-protected snapshot's
extraction artifacts, and every workflow agent runs as the `Explore` type (no Edit/Write
tools). `Explore` agents do keep a shell, which the workflow uses to grep the snapshot, so
the guarantee rests on the path never reaching an agent and on the snapshot being
write-protected, not on the agent type alone. The ONLY files this skill ever creates outside the scratchpad are the
report (step 5) — a new `.md` next to the draft, written by you — and, when redline is on, a
new marked-up `.docx` copy beside it. Never the `.docx` draft itself.

### 3. Extract + lint (deterministic — run yourself, near-zero tokens)
```
python3 "${CLAUDE_PLUGIN_ROOT}/skills/proofread/scripts/extract_proof.py" "<scratch>/snapshot.docx" "<scratch>/proof"
```
Default chunking is 1800 words — sized so each proofer reads carefully rather than skims.
For **deep**, run the extractor a SECOND time into a separate outdir with
`--chunk-words 1200` and concatenate both runs' `chunk_files` into the workflow's
`chunkFiles` (use the 1800 run's `proof.json`/`fulltext.txt` as `outDir`; the snapshot is
identical so paragraph ids line up). Prints a summary (paragraph/footnote/endnote/
word counts, chunk_count, lint_finding_count, and for a `.docx`
`symbols_with_ordinary_space` / `symbols_with_ordinary_space_in_fields`, the § and ¶ counts
described above…). It writes `<scratch>/proof/proof.json`,
`fulltext.txt`, and `chunks/chunk-NN.json`.

- If the summary shows `tracked_insertions`/`tracked_deletions` true: the extractor reads
  the accepted text and skips tracked deletions — tell the user and ask whether to
  accept-all first if the draft is heavily marked.
- The summary also reports `formatting_available`, `typeface_findings`,
  `short_form_findings` and `all_caps_headings`. `formatting_available: false` means a
  markdown/plain-text draft — say so at deliver time, since the typeface section will be
  absent.
- Pull the workflow args from `proof.json` (compact, no indent):
  `python3 "${CLAUDE_PLUGIN_ROOT}/skills/proofread/scripts/extract_proof.py" --workflow-args "<scratch>/proof"`
  prints them as one line: `chunkFiles`, `lintFindings`, `headings`, `noteParas`, `endnotes`,
  `limitations`, `sha256`, `formatting` and `counts`.

### 4. Launch the workflow
```
Workflow({
  scriptPath: "${CLAUDE_PLUGIN_ROOT}/skills/proofread/proofread.workflow.js",
  args: {
    skillsDir: "${CLAUDE_PLUGIN_ROOT}/skills",      // where the bundled helper scripts live
    outDir:      "<scratch>/proof",         // agents read fulltext.txt + proof.json here
    draftName:   "<draft filename without extension>",
    chunkFiles:  <proof.json chunk_files>,
    lintFindings:<proof.json lint_findings>,
    counts:      { paragraphs, footnotes, endnotes, words },
    headings:    <proof.json headings>,     // [{para,label,text}] — report location paths
    noteParas:   <proof.json note_para>,    // note -> referencing ¶ (for paths on n.N)
    endnotes:    <proof.json endnotes or []>, // rendered labels, locations and reference order
    limitations: <proof.json limitations or []>,
    sha256:      <proof.json sha256>,
    formatting:  <proof.json formatting>,   // typeface layer; available:false on .md drafts
    snapshotTime:"<when the snapshot was taken>",
    deep:  false,
    style: false,
    fable: false,                           // true => proofers on Fable instead of Opus
    replacements: false,                    // true ONLY when redline is on (see step 5)
    pythonCommand: "python3"                // the command setup reports as python_command; leave out for python3
  }
})
```

Pass `args` as a JSON object, exactly as shown, never as a JSON-encoded string, and copy
the step-3 values into it without rewording or trimming them. The workflow checks its
arguments before it starts any agent: if they arrive as a string that does not parse, or
`outDir` or `chunkFiles` is missing, or a list or object has the wrong shape, it fails at
once with a message naming the problem and nothing has been spent. When that happens, fix
the call and launch the workflow once more; do not stop the task and do not proofread
without the workflow.

`projectMemory` (optional) is the path of a read-only copy of the user's own project notes,
passed only by a host application. Pass it through unchanged when the host's instructions give
it, and do not read it yourself. Unlike the other arguments, if the workflow refuses it, do not
fix the call and launch again, with it or without it: stop and tell the user. In an ordinary
session leave it out: do not look for a memory.md, and do not build one from the conversation.

**Pipeline:** the whole-document consistency agents launch first and run alongside the
per-chunk proof fan-out — usage, structure, and (on `.docx`) typeface, the one stage that
reads `fulltext_fmt.txt` and is allowed to reason about italics; every candidate finding
(proof + consistency + typeface + deterministic lint)
is deduped and then re-derived by a skeptical verify agent that Greps the flagged passage
out of `fulltext.txt` and re-reads it in context; only confirmed findings reach the report,
sorted into draft order. The duplicate filter runs twice: before verification, and again on
the confirmed findings, because a verifier's revision can turn two findings into the same
one. An author query and a correction with the same find string are one finding: the
correction is kept and its fix says a reader asked for a source check. Spend-guarded (soft cap ~250k lean / ~400k deep); runs in the
background and notifies on completion. No web access needed — the whole run is local.

### 5. Deliver
The workflow returns `{ report, counts, exitState, degradation, rejectedFindings, findings }`.
`findings` is the confirmed findings as data, in draft order (`location`, `find`, `problem`,
`fix`, `severity`, `category`); with `replacements: true` in the args a finding also carries
`replacement` (the find string with only the correction made) wherever the fix is a pure text
substitution. A typeface finding shown as set also carries `asSet` (the Markdown the report
shows) and `asSetTagged` (the passage with its `<i>`/`<sc>`/`<caps>` tags); both are optional,
and `counts.typefaceAsSet` says how many renderings the report shows (`counts.typefaceAsSetUnplaced`:
how many checked but found no line of their own in the report). Pass `replacements: true` only when redline is on; without it every agent prompt
is what it was before the option existed.
- Write **`report`** to `<draft's directory>/<draftName> — Proofread.md` (next to the draft).
- **Nothing between the title and the findings; date, author and production details end the
  file** (decided by the author on 2026-11-27: the `Topic:` / `Date:` / `By:` block and the snapshot
  line used to sit under the title, ahead of the first finding). The workflow's `report`
  already starts with its heading and its TL;DR and ends with the snapshot line; add nothing
  above the findings and write no `Topic:` line. After the report, as the last lines of the
  file, set off by a `---` rule, add `Production details:`, then `Date:` and `By:`. `Date` is
  local time (`python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/file_tools.py" now --local` when writing the file); `By` is
  `Claude-<orchestrating session model>` (exact id); `Production details` names the skill, the
  workflow-agent model(s) actually used (read them off the run's per-agent progress entries —
  don't assume the model map), the wall-clock duration, and the token count — from the workflow
  completion notification's `<usage>` block (`duration_ms`, `subagent_tokens`, `agent_count`),
  labeled subagent output tokens (orchestrator overhead not included).
  Example (last lines of the file; two spaces end the `Date` line so `By` stays on its own):
  ```
  ---
  Production details: Claude Code /proofread; 8m 25s; 664,041 subagent output
    tokens across 24 agents (workflow agents Claude Opus 4.8)

  Date: 2026-07-14 15:05 PDT
  By: Claude-fable-5
  ```
- **Redline (only when it was chosen, `.docx` only).** A deterministic script builds it from
  the workflow's own findings; you never edit the document yourself. Run it on the snapshot,
  pointing `--findings` at the output file named in the workflow's completion notification:
  ```
  python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/file_tools.py" now
  ```
  prints the current UTC time; pass it as `--date`:
  ```
  python3 "${CLAUDE_PLUGIN_ROOT}/skills/proofread/scripts/redline_docx.py" --draft "<scratch>/snapshot.docx" --findings "<workflow output file>" --output "<scratch>/redline.docx" --result "<scratch>/redline-result.json" --staging-dir "<scratch>" --author "Claude" --date "<the time it printed>" --symbol-spaces fix
  python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/file_tools.py" copy-new "<scratch>/redline.docx" --dst-file "<scratch>/redline-path.txt"
  ```
  where `<scratch>/redline-path.txt` holds, written with the Write tool before the second line,
  the redline's path: `<draft's directory>/<draftName> — Proofread redline.docx`.
  `copy-new` never replaces an existing file; if it prints `exists`, add ` 2`, ` 3` to the name in
  that file and run the line again. The
  script normally applies a tracked change for a confirmed finding of severity `error` or `likely`
  (a judgment call) that carries a `replacement` (judgment calls since 2026-12-05; before that,
  errors only); other findings become comments, and so does a change that
  would touch a footnote or endnote mark, an existing tracked deletion, or a Word field other than a
  Zotero citation. Inside a Zotero citation it follows the rule that a fix is never typed
  into the displayed text alone: when the changed characters belong to one item's pincite
  (`locator`), signal (`prefix`) or parenthetical (`suffix`), it corrects the field's stored
  data and the stored copies of the displayed text, and tracks the visible change; the
  comment warns that rejecting the change in Word does not undo it, because a Zotero refresh
  will show the new text. Anything from the library item or the citation style (author,
  title, volume, page, year) stays a comment that says to change it in Zotero.
  The one exception is `cite-terminal-punct` without a replacement: when the excerpt matches
  the footnote's or endnote's end and punctuation, revision, field-boundary and conflicting-edit checks
  pass, the writer appends a plain tracked period outside every field, preserving field bytes
  and outside trailing whitespace; otherwise it keeps a comment. This is `kind: append-period`
  in `--edits` input (omit `replacement`) and the result, counts in `applied`, and does not count
  in `applied_in_zotero_fields`.
  Header/footer corrections use the same tracked-change verification, including all
  physical copies represented by a repeated-text location; if one copy cannot be
  corrected safely, none is changed. Fields in these parts stay byte-identical.
  Header/footer comments are anchored at the start of the body and begin with the
  complete location and the affected words. This is a conservative fallback, not a
  claim that Word accepts comments anchored inside headers or footers. An unplaceable
  finding stays `unplaced` with a reason. The appended-period exception applies to
  footnotes and endnotes. Endnote comments anchor to the original body reference and
  name the endnote; rejected/accepted text and field verification include `word/endnotes.xml`.
  `--symbol-spaces fix` (added 2026-11-26; always pass it) makes the writer put a
  non-breaking space after every § and ¶ on its own, without a finding: where a symbol is
  followed by exactly one ordinary space in the body, a footnote or an endnote, the space
  becomes a tracked deletion and a non-breaking space a tracked insertion, with no comment.
  It leaves alone, and counts by reason in the result's `symbol_spaces` object (`applied`,
  `in_fields`, `skipped`), a space inside a Word field's displayed text or instructions, a
  gap that is not one ordinary space, a space another edit already touches, and one inside
  or beside existing tracked changes or a note mark; headers and footers are not read. These
  changes are not in the `applied` total. Its own check does not treat the two kinds of
  space as the same: the accepted text must differ from the expected text only at the
  recorded positions. With no findings at all, the flag still makes a redline when there is
  a space to fix. Tell the user the `symbol_spaces` counts along with the other totals.
  `--zotero-fields comment` turns field editing off. Tell the user how many changes went
  into Zotero fields (`applied_in_zotero_fields` in the result). Before writing anything it checks
  that the copy with its changes rejected equals the snapshot exactly, and with them accepted
  equals the snapshot plus only the intended replacements, that every Zotero field it did
  not edit is byte-for-byte unchanged, and that an edited one differs only in the intended
  values; if any check fails it writes no file. Tell the user the totals from `redline-result.json` (tracked changes, comments,
  findings it could not place) and add a `Redline:` line to the report just above the `---`
  rule: the file name and those totals, or `not made` and the reason. A redline that could
  not be made never holds up the report. Never open Word or any other program to make or
  check it.
- TL;DR the counts: errors / judgment calls / conventions, and note how many candidates the
  verify pass rejected (false-positive control working, not something to hide).
- If the source draft's mtime changed since the snapshot, say so — findings cite the
  snapshot, and paragraph numbers may have drifted.
- Surface `exitState` and any `degradation` (e.g. likely-severity findings shipped
  unvetted under budget pressure) and offer a targeted re-run.
- Offer a **.docx** copy via
  `python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/md2docx.py" "<report>.md" "<report>.docx" --title-file "<scratch>/report-title.txt"`,
  the report's title written to that file with the Write tool first.
- Note once what was and wasn't covered: on a `.docx`, italics/small caps WERE checked
  against the document's real run formatting (block-quote layout and indentation were not);
  on a markdown draft, no formatting was visible at all. Citation *substance* is never
  checked here — `/cite-check` covers the authorities.

## Guardrails (never relax)
- **The draft is never edited.** Read-only by construction: the original path is used once
  (the snapshot command) and never reaches the workflow; the snapshot is write-protected; all
  agents run as the `Explore` type, which has no file-editing tools (it does have a shell,
  so the first two protections are the ones that matter). This skill reports findings — it
  never applies them. If the user wants fixes applied, that is a separate, explicit request
  outside this skill, made against the live draft with their eyes on it.
- **Quoted language is never a draft error.** Archaic spelling and odd grammar in quotes
  stand, no [sic] suggestions. Transcription-smell inside a quote (garbled grammar, stray
  characters, duplicated clauses) ships only as an **author query** — "verify against the
  source" — never as a fix-the-draft finding.
- **Citation SUBSTANCE is out of scope; citation FORM is deterministic-or-typeface only.**
  Footnote prose (parenthetical wording, textual sentences) is proofread; mechanical
  typography, internal cite consistency, and short-form placement come from the lint layer;
  italics/small caps come from the typeface stage; signal order, citation order, and
  whether a cite is correctly *composed* belong to the journal and /cite-check. Model
  proofers still skip citation strings except obvious typos.
- **Formatting claims come from the formatting layer or not at all.** Only the typeface
  stage and the verify agents adjudicating its findings may reason about italics or small
  caps, and only against `fulltext_fmt.txt`. Every other stage sees plain text and must not
  guess. Indentation and block-quote layout are invisible to all of them. If
  `formatting.available` is false (markdown draft), no typeface claim may ship at all.
- **All-caps headings are never a capitalization finding.** Word applies caps via the style,
  so the stored text of a Part header is unreliable — its casing is not what prints.
- **Every finding is re-verified before it ships.** A verify agent re-reads the full passage
  and rejects what a careful editor wouldn't mark; unverifiable findings ship only under an
  explicit "Unvetted" label, never silently.
- **Verbatim find-strings.** Every reported finding carries text copied character-for-
  character from the draft so the author can Cmd+F straight to it; if the string can't be
  found verbatim, the finding doesn't ship.
- **No internal ¶ numbers in the report (author, 2026-08-23).** The extractor's paragraph ids
  exist only for the agents (grep anchors, dedup, sort keys) — the author editing in Word
  cannot see them, so they locate nothing. Reader-facing locations are the containing
  Part/Section, an approximate percent-through-the-document, and visible footnote numbers
  ("note N"); the verbatim find-string is the primary locator. The workflow's `locLabel()`
  renders these — keep any future report changes on that convention.
- **Proofread, don't edit.** No style/wordiness/clarity opinions unless `style` was
  requested, and then clearly separated as optional.

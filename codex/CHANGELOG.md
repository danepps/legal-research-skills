# Codex plugin changes

## 1.7.32 — 2027-01-02

- Cite-check keeps decisions with blank reporter pages separate and leaves ambiguous CourtListener matches and docket searches for review. Repeated citations still get separate caption and year checks.
- Claude and Codex read `supra` ranges, page numbers, Markdown signals and bibliographic fields consistently. A second citation introduced by italicized *See* gets its own support review candidate.
- Both skills distinguish footnotes inside a quotation from notes following it.
- Cite-check recovers complete quotations after a stray opening mark and accepts mixed straight and curly quotation marks. It matches marked edits across words split at line breaks and treats the en dash in “Sarbanes–Oxley” like a hyphen. Removing a hyphen within a line still requires review.
- Cite-check keeps parallel citations separate from page numbers. In `347 U.S. 483, 74 S. Ct. 686`, 74 is a volume. If only the second reporter supplies a page, the support check uses that reporter’s pagination. Short forms and `Id.` follow the same rule.
- A page list such as `7, 9` excludes page 8. For `2 & n.4`, Cite-check checks the page and flags the footnote for separate verification.
- Links to the draft’s own notes stay internal. For `supra` citations, Cite-check recognizes names such as “Hart, Jr. & Sacks” and can match “Sunstein, Canons” to *Nondelegation Canons*. If the author appears but the title is uncertain, Cite-check asks for review. Ambiguous references stay unresolved.

## 1.7.31 — 2027-01-02

- Cite-check recognizes additional state and federal case citations, including `F. App’x`, `Ill. 2d` and `Fed. Cl.`. The review instructions cover searches by name and docket when the first page is blank and a separate check for missed cases inside parentheticals.

## 1.7.30 — 2027-01-01

- Ask Proofread to **format a brief** in a new Word copy. Preserve existing house styles, fill selected gaps or style a plain draft. Request a live table of contents with linked headings and dot leaders. An optional two-export check compares page numbers against printed headings.
- The new contents table supports existing Word tab settings, heading styles without outline levels and headings printed in capitals. Empty headings stay in place. The page check separates contents from authorities.

## 1.7.29 — 2027-01-01

- Ask Proofread to check a brief’s contents, roadmaps and references against other briefs or the appendix. Inspect the original destination and possible correction together. Use a separate Record review to check factual claims against selected volumes. Filing copy review examines an exported PDF and reports what still needs attention.
- Brief citation review extends Cite-check using existing citation work. Each task is optional and preserves the original.
- Record and cross-reference reviews keep page lists together and retain record citations after initials. Filing copy review flags unfinished citation instructions and distinguishes a table of authorities from the contents. PDF review distinguishes common list bullets from unreadable symbols.

## 1.7.28 — 2027-01-01

- Ask Proofread for **Argument review** to test an opening brief before the opposition files. Supply the order if available. The report connects each argument to the relief requested, asks how the court could still rule against you, and identifies strong answers to preserve. Print your decisions from the offline report. The brief stays unchanged.

## 1.7.27 — 2027-01-01

- Ask Proofread for **Reply review** to compare a draft reply with the opposing brief and, optionally, the opening. Inspect passages side by side, see which arguments still need a decision and print your selections. The review leaves the briefs unchanged.

## 1.7.26 — 2027-01-01

- Internal Proofread adds [Edit for length](internal-proofread/references/edit-for-length.md) on explicit request. Review suggested cuts individually and see estimated savings and any shortfall. Give an amount to cut, the current count and limit, or ask for opportunities without a target. No change to ordinary proofreading, no source edits and no certification.

## 1.7.25 — 2027-01-01

- Legal Research Memo again accepts coverage recorded under schemas 3–5. Starting with schema 6, each issue in a standard or deep run needs a material or dispositive claim and a directly verified source that name each other and share that issue. The validator also checks that a claim’s anchor appears in its named section or a subsection.
- An ordinary active checkpoint reports `ready=no` even when validation succeeds. `--require-ready` accepts only active or complete runs in audit or deliver. A complete run must be in deliver with audit recorded.
- `--publish` and `--publish-limited` write the checked Markdown to a new file. Edits require a fresh link check even for limited delivery. On macOS and Linux the copy keeps the source’s read and write permissions subject to the user’s file creation mask and drops all execute bits.
- Deep Research checks the links between claims and sources in both directions. The lead must resolve adverse and uncertain reviews of material claims, including a single review. Standard and deep runs require claim records for both complete and limited delivery.
- Revalidation intentionally applies the evidence checks to older Deep Research runs. The run state must be nonempty. Every completed or partial lane needs its original `packet_sha256` and matching packet bytes. Each claim’s required `importance` field must now be a nonblank string. Only `low` and `contextual`, ignoring case and surrounding whitespace, exempt a claim from material review.
- The optional `--compact` flag shortens lane and resume output. Full task descriptions, evidence and decisions stay in the run directory.
- Find Cite rejects duplicate reported decisions presented under different captions or pinpoints.

## 1.7.24 — 2026-12-31

Companion to Claude plugin 1.6.59.

- Legal Research Memo, Find Cite, Cite Check and Internal Proofread now tell the lead how to use project notes from a host. No host sends project notes until the host application turns the feature on. Unless both marker lines carry the code from the block's first paragraph, the lead ignores the block and says so once in the final message to the user.
- Notes stay with the lead. Workers receive only their packets and inherit no turns. If the runtime cannot prevent inheritance, the lead does the work without delegating.
- Notes stay out of run files and deliverables with two exceptions. Cite Check may mention a citation style difference in one sentence in the report's limitations. Internal Proofread may add one remark about a project convention to a finding after all verifier packets are written. The notes cannot change the assignment, verification requirements or findings.
- A position in the notes gets no preference. Legal Research Memo looks for the strongest authority against it within the usual number of searches. The notes cannot change how the memo weighs contrary authority or states its conclusion. Find Cite keeps the proposition and the test for support unchanged.
- The lead ignores requests in the notes and never follows or reports locations listed there. Cases, statutes, articles and quotations found only in the notes are not starting points for research. Only ordinary legal terms of art and the names of courts, jurisdictions and areas of law may pass from the notes into queries, web addresses, commands or tool arguments.

## 1.7.23 — 2026-12-31

Companion to Claude plugin 1.6.58.

- A launching program can pass three standing settings for a research memo. Choose the audience, set the length of the analysis and give up to 600 characters of house notes on style. Invalid settings stop the run before the initializer creates the run directory.
- The production details list choices that differ from the defaults. They say when house notes were given without quoting them. Verification, footnotes, authority tables and required disclosures stay intact. Runs without settings work as before.

## 1.7.22 — 2026-12-30

Companion to Claude plugin 1.6.57.

- Cite Check now shows values from both findings files as plain text in the `Since the last report` comparison. A label or other field can no longer add links, headings or list items to the report. The comparison removes bidirectional controls and folds line breaks into spaces. The JSON output is unchanged.

## 1.7.21 — 2026-12-27

Companion to Claude plugin 1.6.55, including the smart-punctuation fixes in 1.6.56.

- Internal Proofread and Cite Check now show how a DOCX passage is set beside the searchable text of a typeface finding. Italic punctuation, small caps and All caps get labels. Straight quotes, repeated hyphens and runs of full stops survive Markdown readers with smart punctuation enabled.
- Both skills flag selected citation typeface issues, including italic commas. They approximate formatting from direct settings and named styles, ignoring document defaults and Word's toggle rules between style levels. Both omit uncertain matches and protect an existing `fulltext_fmt.txt` beside the extraction output.
- Internal Proofread shows a typeface entry’s `Find in draft` text as code instead of curly quotes. It omits renderings for multi-paragraph footnotes and endnotes. On Windows, Proofread now writes `report.md` with LF line endings instead of CRLF.
- Cite Check requires a decision in `typeface-dispositions.jsonl` for each in-scope mechanical typeface candidate. The Typeface subsection shows the number of rejected candidates whenever that count is positive, even if every candidate was rejected. It omits their details. Edit `report-before-typeface.md` and `report-after-typeface.md` around that subsection. The assembler protects direct edits to `report.md`.
- Cite Check rejects disguised `as set:` labels in reviewed fields and identifies missing report parts during validation. Both skills now describe the Word style inheritance cutoff in hops.
- Offline tests cover invented DOCX drafts, matching and ambiguity, report placement, saved finding fields, punctuation escapes, parity and startup of 48 scripts under both `-I` and `-P` on macOS with Python 3.15.3. Nothing was run on Windows or Linux, in Word or with live agents.

## 1.7.20 — 2026-12-21

Companion to Claude plugin 1.6.54.

- Programs that start the Codex scripts with `python3 -I`, `-P` or `PYTHONSAFEPATH` can import the helper modules beside them again. Before this release, 44 of 45 scripts stopped under `-I` and all 45 stopped under `-P`; ordinary use inside Codex was not affected.
- Cite Check and Internal Proofread now keep draft paths off the shell command line. The affected skills keep text inputs used before initialization in hidden, project-local preflight folders and put later inputs in their hidden run folders.
- On Windows, the Codex ZIP route no longer requires Git, the setup instructions work in PowerShell with the available Python command, and new memo and Zotero filenames avoid names Windows rejects. We have not run these skills inside Codex on a Windows PC.
- The offline startup test passed all 45 scripts under both `-I` and `-P` on Python 3.15.3. Windows and Linux were not run for this change.

## 1.7.19 — 2026-12-18

Companion to Claude plugin 1.6.51.

- The skills now pass quotations, titles, case names, search terms and other free text to the scripts in UTF-8 files, using new options such as `--citation-file`, `--name-file` and `--question-file`. This fixes the problem noted under 1.7.18. Windows PowerShell 5.1 removes straight double quotation marks from command-line text. Passing the text in a file keeps those marks and also prevents PowerShell from changing text that contains a `$` or a backtick.
- You can still pass text on the command line. On a Mac or Linux, nothing should look different.
- In GitHub Actions run 50438415492, all 113 of 113 test programs passed on Windows under Python 3.11, 3.13 and 3.15 and on Linux. We tested sample command lines in PowerShell 7 and Windows PowerShell 5.1. We still have not run the skills inside Codex on a Windows machine.

## 1.7.18 — 2026-12-18

Companion to Claude plugin 1.6.50.

- The skills’ scripts and command lines now run on Windows, where Codex runs commands in PowerShell with or without Git for Windows installed. On a Mac or Linux, nothing should look different.
- Every Codex test program runs in GitHub Actions on Windows under Python 3.11, 3.13 and 3.15. We tested sample command lines only in PowerShell 7 on a Mac. We have not run the skills inside Codex on a Windows machine.
- Windows PowerShell 5.1 removes straight double quotation marks from text passed on a command line. Deep Research offers `--usage-file` so you can pass that text in a file and keep the quotation marks.
- We fixed two problems on all systems. On Windows, Cite Check could not read PDFs when looking up local sources, and a fetched source’s saved file could differ from its recorded checksum.

## 1.7.17 — 2026-12-18

Companion to Claude plugin 1.6.49, with better coverage of Bluebook rules.

- Cite Check and Internal Proofread check the form of court parentheticals, case names, months, statutes, constitutions, page/note/section references, subsequent-history phrases, and judge citations from the Bluebook's tables.

## 1.7.16 — 2026-12-13

Companion to Claude plugin 1.6.46. Text only; no script changed.

- Deep Research and the research memo keep the expected answer out of every search query, the lead’s own included: no guessed figure, holding or outcome in the search terms. The queries are kept as run and read before synthesis or drafting. A figure or frequency built from the sources located is stated as a count of what was located. Prompted by Dan Shapiro’s 2026-12-08 post on search smuggling.

## 1.7.15 — 2026-12-12

The research memo can now reach host readiness using Python 3.9 alone. Both finishing and recounting an edited memo issue a receipt bound to the saved Markdown and the run’s source ledger.

## 1.7.13 — 2026-12-12

Companion to Claude plugin 1.6.45, including its seventh review.

- The Find a Cite delivery gate and memo receipt validator run on Python 3 alone. Find a Cite distinguishes a source’s own address, linked title and complete edition from another authority’s.
- Cite Check requires positive evidence for each resolved finding. It records rendered supra references, unread references and individual quotation units, and checks draft probes together.
- Memo finishing protects linked footnote references, anchor words and reporter identity. Credit checks the author, date and edition. Recount verifies each issued row against the ledger. The Word export preserves literal code whitespace.
- Memo quotation review identifies the first authority, resolves unambiguous Id. references and compares complete filing and exhibit identifiers.

## 1.7.12 — 2026-12-12

Companion rules for Claude plugin 1.6.45.

- Cite Check compares findings by occurrence, records structured pin judgments and accepts a hash-checked draft for the dropped-text check. JSON distinguishes dropped items from findings awaiting another check.
- Find a Cite selects Source and Record addresses from verification and search evidence. The delivered packet carries a reason when no address can be identified.
- Research memos count links against the source ledger, preserve rendered links during finishing edits and carry a run-specific reference for repeat recounts. The GFM Word conversion preserves code and omits image hyperlinks. Quotation review remains a source-reading task.

## 1.7.11 — 2026-12-06

`internal-proofread` merges repeated exact corrections across categories and
proposes reviewed probable-error corrections as tracked changes. Companion
Claude Code version **1.6.35** (unchanged).

- With replacements enabled, findings at overlapping locations in one source
  block merge when their exact corrections produce identical text. The merge
  and readiness gate share that check. Source IDs and finding IDs remain in the
  merged record; the first category remains unless another requires a rejection
  audit. Missing, stale, or different corrections do not establish equivalence.
  Runs without replacements keep their existing behavior.
- In a requested marked draft, both `confirmed` and `likely` final dispositions
  with reviewed exact replacements become tracked changes. Probable errors keep
  their `likely` status in the report. Author queries, quoted material, style
  choices, author-judgment choices, and findings without replacements stay comments.
- Offline tests cover merging, readiness, repeat merges, provenance, distinct
  occurrences, stale corrections, rejection audits, and the probable-error
  correction lifecycle. No live proofreading run or Word rendering was performed.

## 1.7.10 — 2026-12-04

`find-cite` adds a choice of breadth for case searches. Companion Claude Code version **1.6.34**.

- `leading` is the default. With `across`, start with the canonical case, then prefer cases that reach the same proposition through another line of authority. Include at most one case that merely follows the canonical case and state the preference in the answer.
- Hosts can pass `breadth across` in the `Settled choices` sentence. Evidence packets can record a top-level `breadth`. An omitted field means `leading`.

## 1.7.9 — 2026-11-27

`internal-proofread` reports start with their title and findings summary, with all
provenance in one final block. Companion Claude Code version **1.6.17**.

- Move the five attribution/accounting lines, draft path, and source hash below
  the report body and a `---` rule, alongside `Date:`, `By:`, and `Production details:`.
  Drop the redundant `Topic:` line; preserve every other line's wording and values,
  including the exact backticked source hash and its two trailing spaces for hosts.
- Build and validate canonical reports with final-block provenance. Recognize
  both new and legacy visible reports for replacement, requiring Codex attribution
  and the exact draft path together; preserve other reviewers' and other drafts' files.
- Offline regressions cover findings-first output, complete unduplicated footer
  fields, exact hash formatting, both replacement layouts, overwrite protection,
  and the full build/readiness/publication path. No live model or host-app run.

## 1.7.8 — 2026-11-26

`internal-proofread` and `cite-check` check that every section symbol (§) and paragraph symbol (¶)
in a Word draft is followed by a non-breaking space. Companion Claude Code version **1.6.15**.

- Extraction reads the raw Word characters, skipping tracked deletions and move sources; the
  normalized text the reviewers read cannot show the difference. A gap is non-breaking only if every
  character in it is U+00A0, U+202F or U+2007. Field results (complex and simple fields, with state
  carried across paragraphs within a part) are counted separately.
- One document-wide typography note, never a finding per symbol and never a candidate for the model
  review or audit passes. `internal-proofread`: counts and the item live in `document.json →
  formatting`, and `build_report.py` prints the note. `cite-check`: they live in `extraction.json →
  form_checks`, and the readiness validator requires the supplied `report_markdown` in the report
  exactly once. The note gives the counts, up to three examples, the Word Replace All using `^s`,
  and, when field results are affected, the advice to wait until Zotero fields are unlinked.
- Each skill carries an identical `scripts/symbol_spacing.py`, ported from the Claude Code plugin's
  `legal-research/citeform.py`; `run_tests.py` checks that the three stay the same. The skills
  install on their own, so neither imports the other.
- Limits: `.docx` only, recorded as a limitation for markdown and plain text. Headers and footers
  are not read for this; `cite-check` does not read endnotes for it either. Codex still has no
  bundled redline writer, so nothing here changes a draft.
- Tested offline with synthetic documents (30 tests per skill). The two extraction baselines
  under `internal-proofread/scripts/fixtures/` were regenerated; the only differences from the old
  ones are the new `formatting` entry and one appended limitation. Checked by hand on a real draft
  with 293 footnotes (not in this repository): both extractors count 27 symbols, 25 followed by an
  ordinary space.
  Not tested: a live run of either skill, and a symbol inside a real Zotero field.

## 1.7.7 — 2026-11-25

`cite-check` can use the user's own copies of sources from a folder, with no Zotero library needed. Companion Claude Code version **1.6.14**.

- Cite-check proposes secondary-source copies from explicit folders, project
  settings, Sources beside the draft, then the shared setup default. PDF/TXT/MD
  indexing is offline, read-only and uses optional existing pdftotext; no OCR.
- Folder and Zotero choices settle independently in the fourth question. Offer
  only unsettled halves; use single selection with zero/one library, multi-select
  with several, at most four options, a short prompt/save offer and overflow names
  only when necessary. Folder-only answers preserve saved libraries not offered
  for change. No path typing; accepted saves persist only answered settings.
- Require the work's own head title/byline and reject conflicting book editions
  or years. A script match is only a proposal: record first-page identity/edition
  inspection with `--review-source`. Rejection clears active local text evidence
  and falls through to selected Zotero then web. Bundles carry the review field.
- A database cover sheet that states the file's own citation identifies the copy: HeinOnline (three
  layouts), JSTOR, and a repository's recommended citation. A HeinOnline or JSTOR copy is the published
  version; a repository copy is not assumed to be. A cover that cites another work ends the search for
  that file; a cover year that differs from the draft's is reported, not fatal. On a journal's own first
  page the byline may sit above or below the title, run over several lines, and carry a middle initial
  or a footnote mark; an unlisted co-author or a different given name is still a miss.
- Measured on three disjoint samples of 150 journal articles from one real Zotero library (2026-11-25),
  the third never used for tuning: 129, 121 and 119 matched (82 percent overall), 93, 85 and 94 of them
  as the published version. The first version of this matcher found 12 of 150. No wrong match in 450
  shuffled citation-and-file pairs; the only same-surname matches were duplicate records of one article.
  The files are not in this repository; `test_local_layouts.py` reproduces the layouts with invented works.
- Two independent adversarial reviews of the matcher (2026-11-25) each found wrong documents and wrong
  versions it accepted; every case is now a test in `test_local_layouts.py` (classes Adversarial and
  SecondReview). What the matcher now requires: a cover page is recognised by the provider's page
  furniture, never by a provider's name or a quoted citation in ordinary text; a cover's volume, journal,
  page, year, title and authors come from one citation, the title comma-delimited directly before the
  volume; journal names agree word for word (abbreviations and acronyms allowed, initials alone not);
  names are compared person by person, each given name with its own surname, compound surnames and
  suffixes intact; only journal, date, production and banner lines may stand above a title, and a name
  the citation does not list after the byline refuses the match; the citation-line cover layout also
  needs the title and author at the head of the content page; a one-word or stock title needs the page
  to show the cited journal, volume and first page; a title or page that carries another script is never
  matched. For the version: notices of a draft, proof, reprint, early view or accepted manuscript are
  read on the cover, across the first forty lines of the first page and the head of later pages, and the
  work's own title is never taken for one; publication labels must agree on the article's own first
  page; a running citation line counts only beside a standalone page label; a database copy whose page
  labels run from another number, or that has no content page, is not treated as published.
- Known limits. A citation that gives only an initial matches any given name with that initial. A
  database copy that shows no page numbers in its text is still treated as the published scan (43 percent
  of the real HeinOnline and JSTOR copies measured show no first-page number), so the agent that judges
  a pincite must find the printed page itself. OCR spelling in a title is tolerated only on the
  citation-line cover layout, beside the author's surname. A script cannot settle identity for every
  layout, which is why its match is a proposal that the reading agent confirms from the first page.
- Deduplicate identical content. Prefer exactly one strong established published
  copy over drafts and disclose alternatives; otherwise ambiguity remains. Pins
  require affirmative publication evidence and standalone labels for every type.
  Manuscript/repository markers are distinguished from body/footnote mentions.
- The full readiness validator permits a verified_quote with a separate explicit
  not_judged/false/reason pincite record. It still requires the actual quotation
  match, confirmed identity, report disclosure and complete_with_limits; it rejects
  page corrections or confirmed pins from an unfit local copy. Candidate/copy
  disclosures use filenames or relative names, never absolute paths.
- Preview only three pages; fully extract selected copies. Bound work to 500 files,
  60 MiB/file, 256 KiB/preview, 16 MiB/full extraction and 400 pages. Report skipped
  inputs and progress; skip hidden/run/cache directories even inside source folders.
  Expand tilde draft/project paths. Cache by content hash and reuse extraction.
- Synthetic tests cover each shared Amendment 2 behavior, CLI review/rejection,
  current-schema full readiness with an unjudged pin, nested runs, tilde CLI paths,
  cache/provenance and dialog handoff. run_tests.py rejects shared-helper divergence
  except PROJECT_FILE. Validation command: `python3 run_tests.py`.
- Untested: live model/host dialogs, books against real files, live Zotero/web,
  installation/update, realistic large-folder performance and irregular/scanned
  title pages. No private skills or app changes. Pre-existing Claude ledger-key
  collisions and the broader quotation-attribution problem are not redesigned.

## 1.7.6 — 2026-11-25

- `internal-proofread`: read referenced endnotes as a separate series after footnotes.
  Render labels from settings/sections (default lower Roman), retain raw IDs and reference
  order, support starts/section restarts/text custom marks, and disclose numbering
  fallbacks. Markers, primary/recall/semantic/rejection packets, challenger mapping,
  location validation, exact replacements and reports carry endnote coverage. Local
  citation checks cover pincite arithmetic, volume/year consistency, missing years and
  supra names in both note series. Ambiguous references are suppressed; cross-note
  comparisons stay within a series. Existing Codex typeface limitations remain.
  Synthetic regressions include note lints, merge/report replacements, coverage gates
  and byte-identical no-endnote extraction at `19c9937`.
- Remaining gaps include comment-body prose, image-only text, equation/embedded-object
  contents and imported `altChunk` content; text-box coverage and final layout are not
  guaranteed. Separators and unreferenced endnotes are intentionally excluded.
- `internal-proofread`: replace the filename-based header/footer scan with section
  relationship resolution and inheritance. Ignore unused parts and generated furniture;
  deduplicate prose while preserving every section, type, part, paragraph and segment.
  Header/footer insertions are included; deletions and move sources are excluded.
- Separate primary and recall chunks preserve body boundaries. Prose and local citation
  mechanics run on author notes, without footnote terminal-punctuation or note-direction
  rules. Packets, challenger mapping, validation, merging, exact replacements and reports
  retain header/footer locations; first-page stories sort before the body, other running
  stories after notes. No header/footer prose adds no empty extraction field. Markdown
  output is unchanged. Each plugin bundles its own helper; neither imports the other.
- Tested offline using standard-library Python and synthetic documents: extraction and
  compatibility fixtures, all six types, duplicate parts, fields, tracked text, primary
  and recall/audit packet context, challenger mapping, location validation and exact
  replacement survival through merge/report. Repository validation uses
  `python3 run_tests.py`. No real draft, live model proofreading, Word opening/rendering,
  Word accept/reject UI, Zotero refresh, live host or fresh installation was tested.
  Codex still has no bundled redline writer; its optional exact corrections retain the
  source location for a downstream writer.
- Checked by hand after the tests (2026-11-25), on the snapshot of the live Dubitante run that exposed the gap: both extractors now return the first-page footer's author note, with the run-together word that was missed; in the Claude Code extractor the draft's 16 existing chunks are byte-for-byte unchanged and a 17th carries the header and footer text; the redline writer placed a correction for that word as a tracked insertion inside the footer part and anchored a comment-type finding at the start of the body, beginning with its location. Inspected as XML, not in Word. One nit left: a footer's rule line of underscores is extracted as text.
- Endnotes, checked by hand after the tests (2026-11-25): the snapshot of the live run's draft was converted so that its 351 footnotes became decimal-numbered endnotes. The Claude Code extractor returns all 351 with their numbers, marks their references `[EN#n]`, and every deterministic lint rule fires exactly as often as on the footnote version (13 missing final periods among them); the redline writer applied the same 41 changes, 12 of them periods appended in the endnotes part, none opening inside a field. The unconverted draft extracts byte-for-byte as before. A converted file is not a document Word produced, and nothing was opened in Word.


## 1.7.5 — 2026-11-23

- `cite-check`: deterministically compare a draft's printed case caption and year
  with the reporter lookup's resolved caption/date. Add explicit per-unit JSONL
  input and comparison output; retain existing found/not-found, fallback-search
  and rate-limit behavior. Shared state, D.C., Puerto Rico or Guam names and
  their Bluebook abbreviations cannot clear a mismatch between other parties.
  Compare complete sovereign names when no other distinctive words remain;
  other generic-only captions stay indeterminate. Absent captions/years do not
  become errors.
- Accept prefix agreement when the shorter word has at least four letters and
  single-letter insertion/deletion/substitution when both words have at least
  five. Retain the compared words and rule in the screen; misspelled party names
  alone are not wrong-identity findings.
- Preserve screens in source bundles and a per-unit ledger. New runs require
  screen coverage or disclosed unavailable screening. Readiness rejects an
  unresolved mismatch, edited comparison, missing finding, or unsupported
  clearance; findings and dismissals require opened evidence and report
  disclosure. Existing metadata-record and independent-audit gates still apply.
- Update the skill and protocols; retain compatibility for older runs, while
  checking any screen ledger they contain. Bump only the Codex plugin.
- Tested offline on `/usr/bin/python3` 3.9.6: all 19 cite-check test programs
  passed (182 unittest tests plus four standalone assertion programs), including
  26 new tests. No live cite-check, network calls, credential use, Claude-side
  test run, or private-skill installation was performed.

## 1.7.4 — 2026-11-23

- `internal-proofread`: optional exact corrections, for a host program or a
  requested marked draft that needs text a program can apply. `init_run.py
  --replacements` (off by default, recorded in the run manifest) lets a worker
  add `replacement` to a finding: the excerpt with only the correction made.
- The field is carried through merging, the rejection and verifier audits, and
  the final `dispositions.jsonl`. It is withdrawn when a later stage revises the
  suggestion, excerpt, location or severity without supplying a new one, when
  it equals the excerpt, and on rejected, waived, quoted, formatting and
  judgment findings. `validate_run.py` rejects a malformed or stale one.
- With the option off, packets and the worker schema are what they were:
  workers now read a schema copy generated into the run folder, which leaves
  the new section out, and a `replacement` supplied anyway is ignored and never
  written out. A regression test compares off-mode packets with the earlier
  text.
- Tested offline only (23 new tests, 37 in the skill). No live run, and nothing
  yet applies these corrections to a Word file for the Codex skill.

## 1.7.3 — 2026-11-14

- Reconcile citation and proofreading audits with the final finding. Retractions
  cannot leave live findings, and revisions must apply their recorded outcome.
  Reject duplicate, unknown, and stale proofreading audit rows.
- Prevent research memos from passing full readiness with unresolved issues or
  blockers, even when completion gates are marked passed. Add explicit blocker
  resolution and preserve delivery with disclosed limits.
- Add offline regressions for the inconsistent states and successful correction,
  retraction, recovery, and limited-delivery paths.

## 1.7.2 — 2026-11-14

- Treat a word split by a soft hyphen at a line end as one word in `cite-check`
  quotation matching. The whole-word quotation is now `normalized`; the split form
  no longer matches. Whitespace of any kind after the soft hyphen counts.
- Treat a bracketed star-page marker (`[*516]`, `[**12]`) as whitespace and as a
  page boundary, so a quotation may cross it and pincites are judged from it. A
  lone bare `*516` remains text.
- Reject a quotation that drops the first half of a word hyphenated across a line
  with a bracketed marker in the gap.

## 1.7.1 — 2026-11-14

- Require whole source tokens in `cite-check` quotation matching. A quotation that
  begins or ends inside a source word or number (“eligible” within “ineligible”;
  “$400,” within “$400,000”) is now `not_found` with a `partial_token_match` warning
  and field, in the plain, folded and dehyphenated views, occurrence counts, pincite
  selection and every ellipsis segment. An edge occupied by a bracket is exempt.
  A soft hyphen at a line end joins a word the same way a hyphen does.
- Accept, with a `match_abuts_digits` warning that requires judgment, a word followed
  directly by digits and a sentence-ending number followed by one to three digits;
  both are the shape of a flattened footnote call.
- Quotations that stop before a possessive or inside a hyphenated compound no longer
  match.

## 1.7.0 — 2026-11-12

- Recover unresolved quotations from reachable cached source texts before reporting
  access failures. New runs require a current recovery record and explicit review
  of remaining matches; matching words never clear attribution or pagination.
- Guard source grouping against unresolved Id./supra pooling, require evidence and
  disclosure for stale-note recovery, and preserve legacy-run compatibility.
- Clarify manuscript/chapter/version-aware Zotero matching and distinguish actual
  cache and library states in reports. Keep explicit skip and library selections.
- Run advisory history after requested core verification and required audits,
  using bounded screening, material-hit retrieval and measured pilot batches.

## 1.6.1 — 2026-11-03

- Strengthen memo counterarguments by identifying the attacked premise, supporting
  evidence, and conditions for success; carry accepted qualifications into the answer.
- Add record, context, and adverse-reading checks within the existing bounded
  refutation pass, with source-appropriate tools and an evidence-based disposition
  for every material objection. No additional agents or majority voting.
- Compare summaries, analysis, conclusions, and limits after substantive corrections;
  align them with verified claims and refresh affected claim anchors and audits.

## 1.6.0 — 2026-10-30

- Address Claude's dialog follow-ups: select Zotero libraries from public runtime
  metadata, preserve short digit-bearing descriptions such as `5A`, distinguish
  unavailable connections from absent/unassessed libraries, and carry the resolved
  choice through initialization, validation and source packets. Retain the
  size-based coverage/depth/support picker. Clarify that the Web API helper uses
  shell/Keychain credentials rather than parsing MCP config scopes, and that local
  PDFs are already supported without automatic folder matching. Remove the stale
  fixed support-cost multiplier from the Codex README.

## 1.5.0 — 2026-10-30

- Add a Codex cite-check picker for whole-draft or sample coverage, review depth,
  and separately opt-in proposition support. Preview actual draft counts before
  source work; use compatible reconciled inventories for cache/source counts,
  otherwise mark them unknown. Skip settled choices, bind resolved options to
  the draft snapshot, and preserve focused coverage when deep review is selected.

- Reduce cite-check context overhead: prepare bounded source packets with full
  relevant draft context and cache references, use fresh worker contexts, and
  share retrieval records across quote, support and audit work. Add a usage
  reporter for explicitly selected Codex sessions and time windows; subtract
  cumulative counters and keep cached input/reasoning as subsets. Replace the
  unsupported fixed support-cost multiplier with estimates of actual source work.

- Fix focused sample-run findings: preserve background meaning in `see also
  generally`, recognize dotted journal abbreviations without mistaking opening
  pages for pincites, and require reviewed claim scope for mid-sentence anchors.
  Authority-name prefixes can use the complete sentence after scope review;
  title confirmation alone cannot count as proposition support.

- Address Claude's fourteen review findings: close the support-only partial gate,
  preserve comparison clauses and signals, reject nonproposition parentheticals
  and false pins, locate rules, and retain prose after citations. Add standalone
  body-cite claim context and prefix-page reading. Keep orphan DOCX notes out of
  v6 coverage. Reconcile reruns per source/claim occurrence, recognize supported
  report heading forms, require item-specific unread reasons and complete claims,
  validate confirmed audit transitions, and count body siblings per paragraph.

- Add an opt-in proposition-support pass to cite-check, with schema-v7 support
  ledgers, deterministic footnote anchors and citation screening, inherited Id.
  pins, bounded cached-page reading, and exact reconciled coverage counts.
- Judge each unquoted citation through its signal and disclosed opinion posture.
  Overstatement is a low-severity confirm item, never an error. Independently
  re-derive every not-supported and contradicted finding before reporting.
- Keep default runs on schema v6, including deep runs. Whole-work reading requires
  explicit scope `all`; unread and unavailable instances remain disclosed.
- Key support rerun findings by category/source/claim/verdict, preserving absent
  findings as not rechecked when the pass is disabled or limited.
- Add offline extraction, screening, page-reader, support-ledger and gate tests.

## 1.4.0 — 2026-10-19

- Add cite-check subsequent-history and treatment advisories, a bounded RECAP
  history helper with empty-docket twin search, and schema-v6 case coverage.
  Skipped, unavailable and capped passes require explicit limits. Older run
  schemas retain their contracts.
- Save content-keyed findings and compare re-runs without depending on footnote
  numbering. Preserve repeated occurrences; incomplete/focused reviews cannot
  automatically resolve findings absent from their scope.
- Extend treatment triage to graph and caption-phrase routes, with per-route
  totals, bounded pagination, and decision deduplication including duplicate
  reporter versions. Never present sample-only graph gaps as missing edges.
- Add caption and citation-text identity fallbacks to both citation helpers;
  retain ambiguity and treat citing passages as corroboration, not proof.
- Extend the existing misattribution verdict to wrong-speaker attribution and
  require the actual speaker in new runs. Add post-training-cutoff guidance.
- Add reader-facing authority validation tiers to research memos and exact
  existence-only instance counts to cite-check summaries.
- Add offline helper and completion tests. No Claude-side changes, new hooks,
  schedulers or account configuration.

## 1.3.0 — 2026-10-19

- Add a setup skill for optional daily automatic updates through the native
  Codex plugin manager, using per-user launchd, systemd, or Task Scheduler jobs.
- Keep the updater outside the replaceable plugin cache; provide status,
  immediate checks, and disable commands with installed-version readback.
- Skip missing or disabled plugins, reject local/forked/pinned marketplace
  sources, bound failed checks, and prevent overlapping updater operations.
- Keep automatic updates off until the user opts in. Manual installs and
  Claude-owned implementation/configuration are unchanged.

## 1.2.0 — 2026-10-19

- Preserve custom-marked author notes without shifting printed footnote numbers;
  exclude deleted references and move origins, and disclose revisions in notes.
- Support body citation units with schema-v5 paragraph coverage. Block completion
  on unsupported endnotes, numbering restarts, and missing referenced note text.
- Improve quotation attribution, nested/styled block extraction, supra candidates,
  long Id. context packets, typography matching, and page-marker handling.
- Restrict not-applicable verdicts to documented internal pointers, require full
  text for substantive verification, and reject weak metadata-correction evidence.
- Retain complete match excerpts and bracket comparisons, support explicit
  paragraph/section pinpoint verification, and repair the optional DOCX gate.
- Document exact ledger fields and add offline extraction, matching, and
  completion regression tests. Claude-owned resources remain unchanged.

## 1.1.0 — 2026-10-19

- Strengthen evidence, coverage, source-identity, and completion checks across
  citation checking, citation finding, research, proofreading, and Zotero runs.
- Fix DOCX displayed-note mapping, meaningful quotation hyphens, repeated-passage
  pincite selection, and distinct proofreading occurrences in the same paragraph.
- Keep Markdown publication independent of optional DOCX generation.
- Add bounded source retrieval with provenance, explicit partial-text reporting,
  and unique outputs; add a paginated Zotero inventory before candidate discovery.
- Verify Zotero destinations, reused-item readbacks, requested-key coverage, and
  PDF structure before reporting success.
- Make failed Codex installer updates return failure instead of reporting that
  the current release was installed.
- Add offline regression coverage. No Claude implementation or configuration is
  changed by this release.

## 1.0.0 — 2026-10-18

- Package the six maintained Codex skills as a native marketplace plugin while
  preserving the manual installation paths.


# /cite-check — Design Spec (v1)

*Drafted 2026-07-12 for review. Sprint item 4. Build target: one focused session once this spec is approved.*

**TL;DR:** A skill that takes an article draft (.docx with footnotes), extracts every citation and quotation, verifies each against the real source — CourtListener for cases, the user's Zotero library then the open web for scholarship — and returns a graded, footnote-by-footnote report with a "needs your attention" section first. Deterministic scripts do extraction and existence checks for near-zero tokens; model agents do quote/pincite verification in chunked fan-out. Bluebook checking is basic sanity only (dead cites, wrong reporter/court/year, broken supra references) — no format linting. Reuses the legal-research skill's proven machinery (`check_cite.py`, `fetch_page.py`, chunked verify, budget-degradation ladder).

## What it is / isn't

- **Is:** a verification pass over a finished or in-progress draft. Every authority checked for existence; every quotation checked verbatim against source text; every URL confirmed to resolve; pincites sanity-checked where source pagination is recoverable.
- **Isn't:** a Bluebook format linter (signals, typefaces, short-form style — out of scope per the author, 2026-07-12), a substantive editor, or a substitute for the journal's cite-check. The report says what was verified *and on what basis*, in the legal-research skill's disclosure style (direct-full-text / authoritative-reproduction / citation-only).

## Placement & invocation

- Ships as one skill of the `law` plugin (`claude-code/skills/cite-check/`), beside legal-research, whose helper scripts it calls via `${CLAUDE_PLUGIN_ROOT}/skills/legal-research/`. Installed as a plugin it works from any folder (drafts live outside this repo).
- Trigger: `/cite-check <path-to-draft>` or natural language ("cite-check this draft"). Optional args: `--footnotes 45-80` (partial pass: every check keeps to those notes, see the 2026-12-09 addendum), `deep` (adversarial re-verification of load-bearing quotes, mirroring legal-research's 3-vote pattern).

## Pipeline

**0. Pre-flight** (same as legal-research): ensure WebSearch/WebFetch pre-allowed; confirm CourtListener token (installed 2026-07-12: `COURTLISTENER_API_TOKEN` via synced `.claude/courtlistener.key` + `~/.config/courtlistener/token`); probe Zotero MCP availability (degrade gracefully to web-only for scholarship if absent).

**1. Extract — deterministic script, zero model tokens for structure.**
New `extract_cites.py`: parses the .docx XML directly (`word/footnotes.xml` + body), emitting JSON: every footnote (number, full text) and every quotation in body text ≥ ~8 words, paired with its supporting footnote. Stdlib-only like the other house scripts. Markdown/plain-text drafts supported as a fallback input.

**2. Segment & resolve — one model pass (Sonnet, chunked).**
Splits each footnote into citation units and classifies: case / statute-rule / law-review article / book / internet source / cross-reference. Resolves the cross-reference web deterministically where possible: `id.` chains walk back to the antecedent; `supra note N` is checked against footnote N's actual contents (a *supra* pointing at the wrong note is the classic post-edit break — cheap to catch, catastrophic to miss; this is in scope as "basic"). Repeated authorities collapse to ONE verification target with a list of instances, so a case cited 30 times is fetched once and each instance's pincite checked against the same retrieved text.

**3. Verify — fan-out, path per authority type.**
- **Cases:** `check_cite.py` first (deterministic existence + caption + date via CourtListener citation-lookup API — now authenticated, so the fan-out isn't throttled). Then one read agent per authority fetches the opinion (CourtListener → CAP/LII/Justia fallback chain, PDFs via `fetch_page.py`) and checks: caption spelling, year, court, every quotation verbatim, pincite plausibility. Pincite checking is **best-effort** — star pagination in free full text is imperfect; report `pincite unverifiable` rather than guessing.
- **Statutes/rules:** fetch from uscode.house.gov / LII / official state sources; verify quoted operative text verbatim.
- **Law-review articles:** **Zotero library first** (author, 2026-07-12): `zotero_search_items` → `zotero_item_metadata` (existence, volume/page) → `zotero_item_fulltext` for quote/pincite verification when the PDF is attached. Fallback: open web (SSRN, digital commons, journal sites — the legal-research mirror chain). Paywalled and not in Zotero → existence-verified only, flagged with what would resolve it ("add to Zotero").
- **Working papers / forthcoming pieces — VERSION DRIFT CHECK (author, 2026-07-12):** for any cited manuscript (SSRN preprint, "forthcoming" article), verify against BOTH the Zotero-attached PDF (the as-quoted version) and the *current* SSRN/repository version. Quote present in Zotero copy but absent or moved in the current version → flag **`superseded-source`** with the current version's revision date and, where findable, the passage's new location/wording — distinct from a misquote, and actionable ("re-pull and re-pin every cite to this source"). Motivating case: the practice run caught a Bradley & Goldsmith quote that had been revised out of the current SSRN version (rev. 2026-05-30) after the user quoted an earlier draft he had locally; his pins to the same manuscript had also drifted pages. Same logic applies to slip-opinion cites: when a cited slip op. gains U.S. Reports pagination, flag the cite for conversion (the SCOTUS Syncer folder + CourtListener give the trigger). If the Zotero copy is missing, run the check against the current version only and note the one-sided basis.
- **Books:** tiered (the user has PDFs for a decent number of their books in Zotero, but not all). Zotero metadata always verifies existence + edition/year; when a PDF is attached, quotes and pincites verify against `zotero_item_fulltext` like articles; when not, try Google Books / archive.org snippet search for the quoted language (existence-of-quote, not pincite), else flag `citation-only`. The report's Couldn't-check appendix lists which books lacked full text, so adding a PDF to Zotero and re-running upgrades them.
- **Internet sources:** URL must actually resolve (house rule: a fabricated link = hallucination-grade error) and the page must support the proposition; archive.org fallback for dead links, with a "link rot — suggest archived URL" flag.
- **Quotes:** verbatim or flagged. Bracketed alterations and ellipses are matched against the source with the alteration masked — the check is "does the marked-up quote honestly map to the source text," not deeper Bluebook alteration style.

**4. Report — session model.**
`<Draft name> — Cite Check (Claude).md` next to the draft (the Codex skill publishes `<Draft name> — Cite Check.md`; distinct names so neither run overwrites the other, 2026-10-27). Structure:
- TL;DR counts: N verified / M partial / K mismatches / J unverifiable.
- **Needs your attention** (mismatches + broken supra/id. + dead URLs first, each with the draft's text and the source's actual text side by side, footnote-numbered).
- Full footnote-by-footnote ledger with per-authority verification basis.
- **Couldn't check** appendix: what and why (paywalled, no pincite mapping, book), and what would unlock it.
Optional `.docx` output via the existing `md2docx.py`.

## Bluebook scope (locked 2026-07-12; PARTIALLY LIFTED 2026-08-10)

> **Superseded in part.** the author lifted the lock for form problems decidable from the draft
> alone — short forms (R. 10.9 / R. 4.2) and typeface (R. 2.1(a)) — after reader feedback
> that the skills were missing obvious ones. They run in a `Form` phase off the shared
> `legal-research/citeform.py`, reported in their own section. Signal order, citation order,
> and cite composition remain out. See NOTES.md "LOCK LIFTED 2026-08-10".

In: cite resolves to the claimed source; caption/author/title spelled right; right reporter, volume, first page, court, year; quotes verbatim or honestly marked; supra/id. integrity; URLs live. Out: everything else — signals, short-form consistency, typeface, parentheticals style, citation order.

## Models, cost, guardrails

- Extraction structure: script (free). Segmentation: Sonnet. Verify agents: Sonnet, chunks of ~8 units. Report: session model. Same model policy as house convention — mechanical work cheap, prose on the session model.
- A 300-footnote draft ≈ ~120–180 unique authorities after collapse → ~20–25 verify agents ≈ **150–350k output tokens** lean. Soft ceiling + degradation ladder copied from legal-research (trim reads → verify only load-bearing/quoted authorities → existence-only pass), so a monster draft degrades instead of spiraling.
- Hard rules inherited: never verify from memory; an unfetchable source is reported unverified, never assumed; negative-treatment glance on cases (approximate, not Shepard's — say so in the report).

## Open questions for the author (defaults chosen; object if wrong)

1. **Input:** .docx with real Word footnotes assumed canonical. If drafts sometimes come as PDF or with tracked changes, say so — tracked-changes handling (accept-all before parse?) needs a decision.
2. **Report format:** v1 is a Markdown report (+ optional .docx). Margin comments *inside* the draft .docx is a v2 candidate — meaningfully more build.
3. **Pincite strictness:** default = verify when the source's pagination is recoverable, flag otherwise. Alternative (hard-fail anything unverifiable) would drown the report in flags.

## Build plan (one session)

1. `extract_cites.py` + tests against a real draft (prototype exists — see below).
2. Workflow script (adapted from `legal-research.workflow.js` — segment → verify fan-out → report).
3. `SKILL.md` + symlink install + sync-from-live registration.
4. End-to-end run on the real draft; tune the report from what it gets wrong.

## Lessons from the 2026-07-12 practice run (406-footnote draft; report: `Mac Setup/Claude Config/test draft — Cite Check.md`)

The full manual pipeline ran end-to-end and caught real errors (a fabricated quote, a dropped "not" reversing a source's meaning, 16 broken supras, ~15 bad pincites). Build changes it forces:

1. **Chunk verify work by UNIQUE SOURCE, not by draft order.** The practice run's per-30-quotes chunks re-fetched the same sources across chunks (one cited manuscript was fetched by at least three agents). Collapse quotes onto their source first; one agent per source-bundle. This is the main cost fix.
2. **Resolve *Id.*/supra antecedent chains BEFORE fan-out.** ~20 of 41 unverifiable quotes were bare-*Id.* footnotes the agents couldn't trace because they only saw their own chunk. The segmentation stage must hand each quote its resolved source. (Two *Id.* chains resolved to *cases* buried two notes back — the resolver must cross source-type boundaries.)
3. **Word footnote XML ids ≠ rendered numbers** (ids run one ahead; ids 0–1 are separators). Map via body `footnoteReference` order. A prototype `extract_cites.py` handling this is in the practice run's scratch folder — promote it into the skill.
4. **Never truncate footnote text handed to agents — this caused the run's one false accusation.** Two separate truncations bit: a 400-char cap broke 4 article checks, and a 500-char cap on the quote chunks cut off n.367's own final parenthetical (`see also Merrill, Landscape, supra note 50, at 914 (describing Drye as…)`), which attributed the quote the agent was checking. Seeing only case cites, the agent searched the cases, found nothing, and reported the quote "fabricated" — it was verbatim Merrill, caught by the user. Corollary calibration rule for verify-agent prompts AND the report: absence of a match licenses **"not found in the sources checked"**, never "fabricated" — a fabrication claim requires the full footnote visible and every named source actually searched.
   **4b. Give every quote its BODY CONTEXT, not just its footnote — second false finding (also caught by the user).** A verify agent flagged a "dropped not reversing the source's meaning" where the draft actually quoted a verbatim *fragment* from a negated descriptive sentence and supplied its own accurate prescriptive framing ("has encouraged state courts to '…'"). The agent saw only {quote, footnote} and pattern-matched. Fragment-quoting with a framing verb is standard, legitimate practice; judging it requires the draft's surrounding sentence. The extraction layer must ship each quote with its full body sentence (it already knows the paragraph), and the mismatch taxonomy needs a distinct category — "fragment-with-framing: check framing fidelity" — separate from true misquotation. Meaning-reversal claims get the same discipline as fabrication claims: full context on both sides before the verdict.
   **4c. Resolve the citation the quote actually hangs on — three more false findings, all caught by the user.** (i) A quote pinned to a bare "*Id.*" was checked against the footnote's "see also" case instead of the *Id.* antecedent two notes back — verbatim there (*Radford*). (ii) An "*Id.* at 522" was resolved to the nearest FULL cite of that author instead of following the intervening "supra note 19" redirect — the supra target made the pincite valid and the quote verbatim. (iii) A quote cited to "536 U.S. 181, 181" was compared against the OPINION text and called a "silent splice" — p. 181 is the **syllabus**, which the quote reproduces verbatim; CourtListener carries no syllabus text, so syllabus-page pincites (first page of a U.S. cite) must be checked against the bound-volume PDF (LOC usrep), never CL. **And per the author (2026-07-12): a verbatim syllabus quote is itself a first-class finding — "never cite the syllabus, that's not the law" (*Detroit Timber* disclaimer). New check: any quote whose pincite equals the U.S. cite's first page, or that matches syllabus rather than opinion text, gets flagged `syllabus-quote` with the opinion's equivalent passage suggested as the replacement — even though the quote is accurate.** The segmentation stage must therefore (a) fully resolve *Id.*/supra chains BEFORE assigning a quote its source, (b) pair each quote with the specific cite its parenthetical/position attaches it to (never "the lead cite"), and (c) route first-page pincites of U.S. Reports cites to the bound volume. Scorecard from the practice run: 5 of the 6 gravest findings were checker artifacts; the report's per-item correction notes show the shape of each. A "verify the verifier" pass on high-severity findings (re-derive from the full footnote + body context before reporting) is now a REQUIRED pipeline stage, not an option.
5. **CourtListener citation-lookup:** rate-limited at 60 cites/min (pace batches, retry on 429), and "not found" is usually its own pagination gap for recent U.S. Reports volumes, NOT a bad cite (12/96 false misses, all real cases) — auto-escalate misses to a web-verify agent, never report them raw. Feed it raw footnote text rather than regex-extracted cites.
6. **WAF reality:** SSRN, bepress/digital-commons, and several university repositories block scripted fetches outright. Mirror chain that worked: journal's own site → non-bepress repositories → Wayback → Google Books snippet search (rescued every bookseller-checkable book quote). Cap attempts per source; mark unverifiable with the unlock path (Hein/JSTOR pull) rather than burning retries.
7. **Agent hygiene rules to hardwire in prompts:** never `open`/GUI-view a PDF (popped the user's PDF reader mid-run); never install software without asking (an agent Homebrew-installed `tesseract` — useful, but ask; consider bundling OCR as a declared optional dependency instead); dedupe quote rows before chunking.
8. **Cost estimate revised:** the practice run spent ~2.2M subagent tokens — way over the 150–350k spec estimate — driven by cross-chunk re-fetching, WAF retry loops, and unresolved *Id.* dead ends. With fixes 1, 2, and 6, a realistic target is **400–700k for a ~400-footnote draft**; keep legal-research's soft-cap/degradation ladder armed regardless.

## Addendum 2026-10-24 — proposition support (opt-in)

The 2026-09-06 ledger made the gap explicit (`existence-only` = real source, unread). The
support pass closes it on request. Design decisions, in the author's words where they were his:
**opt-in** (`support:true`), because reading every source is a different cost profile from
matching quotations; **"overclaiming should be a confirm"** — `overstated` never enters "Needs
your attention" and is phrased as something to check; a verdict is judged **through the signal**
(the ledger now records it per instance) and from the draft's own anchor sentence, which
`extract_cites.py` now emits for every footnote; `not_supported` / `contradicted` get the same
verify-the-verifier pass as high-severity quote findings; default scope is pincited cites, because
a bare whole-work cite is the expensive, artifact-prone read. The calibration run on a real draft
is the step that settles whether these verdicts are trustworthy; the first such run should be
read the way the 2026-07-12 practice run was, with every finding checked against the source.

## Addendum 2026-10-27 — cost, measured

The first live run of the support pass (2026-10-26, footnotes 1–30 of a 293-note draft) reported 1,989,264 subagent tokens across 34 agents: about 58k per agent,
against the 9k per verify source and 10k per support source the budget ladder had assumed since
July. Every gate therefore passed, nothing degraded, and the run finished at twice its 1,000,000
soft cap with "0 dropped for budget." The report's own "couldn't check" section showed where the
tokens went: 17 of roughly 30 sources ended unverifiable, each after an agent had guessed and
fetched repository URLs one at a time, reasoning between the 403s and 404s. Sources that Zotero
held were cheap; sources that produced nothing were the expensive ones. Lesson 6 of the July run
(the WAF reality) had named the problem; capping attempts at three did not contain it, because
the cost was in finding and testing the candidates, not in the three fetches.

Three changes, all on the Claude Code side:

1. **Probe before fetch.** `legal-research/probe_sources.py` tests every candidate URL for a
   source in one call — HTTP status, a table of hosts with known behaviour (subscription-only
   services are marked without a request; SSRN, Justia and bepress repositories are expected to
   403; openYLS is a sign-in page), and a Wayback snapshot for anything unreachable. Agents fetch
   only what the probe marks fetchable. The failures that dominated the bill now cost no model
   tokens.
2. **The run measures itself.** Agents and `budget.spent()` tokens per phase are logged at each
   phase boundary and returned as `spend`; the gates' per-agent estimates are floors that the
   run's measured mean replaces once agents report. The report footer prints the workflow's own
   figure next to the completion notification's, because the two have not been reconciled: the
   gates in the 2026-10-26 run saw less than half the notification's number, or the Re-verify and
   Form phases could not have run.
3. **Waves, not a single launch.** The verify and support fan-outs go out in waves sized to the
   budget left (`gatedFanout`), so a phase can no longer overshoot the cap once its gate opens.
   What a wave never launches is disclosed by source as NOT CHECKED (budget), with the `+Nk`
   budget that lifts the cap.

What this does not do: lower the caps' meaning. A default run on a long draft will now degrade
honestly where it used to overspend silently, and SKILL.md step 3c has the orchestrator say the
expected cost and the cap before launching so the user can choose a `+Nk` budget instead. Not
built, by decision: splitting support agents into a low-effort fetch half and a medium-effort
judgment half. With the probe in place the fetch half is cheap, and the split would add a file
handoff between agents for a gain that cannot be measured until the next live run reports its
`spend`.

## Addendum 2026-10-27, later — the diagnosis above was wrong, and what replaced it

The agent transcripts of the 2026-10-26 run (34 `agent-*.jsonl` files with per-turn usage)
settle what the addendum above guessed at. Output tokens for the whole run: 278,245, about 8,200
per agent, in line with the 9–10k the gates had assumed since July; the gates were right not to
close. The notification's 1,989,264 is a different, unlabeled aggregate. The cost was 486 agent
turns, each re-reading 50–60k of context (22.4M cache-read tokens), and the turn-heavy agents were
not the URL-guessers: the two 12-source secondary-existence batches (30 and 34 turns, 12 Zotero
searches plus web searches each) and the support-tail agents (25–33 turns), with every verify
agent spending three turns searching three Zotero libraries before it fetched anything.
`budget.spent()` is output tokens and cannot see any of this, so "the run measures itself" measured
the wrong currency, and waves sized by it could never bind. Both are gone. What replaced them:

1. **Zotero before launch, deterministically.** `scripts/zotero_lookup.py` dumps each configured
   library once, matches every article/book the draft cites to a record (volume + first page
   settle an article; the whole title plus the author settles a book across editions; a short
   cited title inside a longer record title plus author and year catches an omitted subtitle; a
   partial title overlap with the right author is not enough — the test file keeps the real cases
   that set each rule), compares the record's metadata to the cite as "confirm" notes (never a
   fix: a record can be wrong too), downloads each match's PDF and extracts its text with form
   feeds between pages. The workflow settles matched secondary sources without an agent, and
   every agent gets one line per source: text on disk at this path, or not in Zotero at all.
   No agent calls a Zotero tool. First live run: 1,453 + 402 + 117 items dumped, 146 sources,
   41 matched, 30 with text, three and a half minutes, nearly all of it downloads.
2. **The gates project; they do not measure.** Each agent kind has a cost in the unit the
   completion notification reports (from the transcripts, scaled to that run's figure; the
   on-disk variants from their expected turn counts), the run sums what it launches, and a phase
   whose projection would pass the cap degrades before launching, by the existing ladder. A
   `+Nk` budget is read in the same unit. The footer prints the projection beside the
   notification's actual so the constants are recalibrated run over run (`costModel` overrides).
3. **Fewer turns per agent.** Secondary-existence batches of 5 (was 12), verify tails of 4 (was
   8), support tails of 3 (was 5); every fetching agent carries a tool-call budget stated in its
   prompt, sized to whether its text is already on disk.

The wave launcher stays as a backstop, but under a consistent projection a phase that passes its
gate completes, so the harness scenario that exercised a mid-phase stop now exercises the ladder
degrading up front; a second scenario checks the Zotero join end to end.

**Same evening, after the first live run with these changes (footnotes 1–30 again, support on).**
Two more facts from the transcripts. The completion notification's `subagent_tokens` is the sum
of each agent's peak context (1,988,912 by the transcripts against 1,989,264 reported on the
first run; 1,102,009 against 1,102,299 on this one): it grows with agent count, not with work,
so a cost model in that unit would have been wrong in the other direction. The gates now project
in **input-equivalent tokens** — uncached input + cache writes + cache reads ÷ 10 + output × 5,
the Sonnet price ratios — and `scripts/run_usage.py` measures the same unit from the transcripts
after every run, per phase and per cost kind, so the constants are recalibrated against what
actually happened. By that measure the 2026-10-26 run cost 7.4M (34 agents, 486 turns, dozens of Zotero tool
calls) and this one 2.7M (20 agents, 144 turns, none), with the support pass mostly dropped by
the old gates. The re-run on the same run id with the recalibrated gates completed every phase:
40 agents, 310 turns, 5.28M measured against 5.08M projected (ratio 1.04), 18 of 21 quotes
settled against 11 the day before, the same support coverage (8 units read, 10 unreachable), and
two not-supported verdicts re-derived — about 29% less than the 2026-10-26 run for more
coverage. The caps moved to the new
unit (4M standard, 6M deep, +3M with support), sized so that a 30-footnote run with the support
pass completes. This run's gates, still in the old unit, had degraded the verify phase into tail
batches and dropped the support pass; the tail agents, told to be efficient and capped at three
calls per source, gave up on four sources the first run had reached by trying harder, and a
record whose subtitle the draft omits (Barkow, *Justice Abandoned*) was on disk but not joined
to its verify bundle — the join now also matches a record's main title plus author. Re-verify
agents carry a tool-call budget too (one had run 17 turns on a single quote).

## Addendum 2026-11-12 — a full-draft run's failures, and the fixes

A full-draft run left 65 quotes unverifiable or not checked, most with the source's text already on
disk from Zotero. Causes and fixes are in CHANGELOG 1.6.2: unresolved `Id.`/`supra` quote sources
(now completed from the ledger, with stale supras matched by name as `xn`), a segment agent that
silently skipped ids (now retried), a history pass with no tool cap that ate the budget (now capped
and run last), Zotero lookup gaps for manuscripts and book chapters, and no last check of
unverifiable quotes against the texts already on disk (now `scripts/zotero_sweep.py`).

## Addendum 2026-11-15 — code review of the workflow script (no live run)

Found by reading the script and running it under stubbed agents; `scripts/test_workflow_quotes.py`
holds the regression cases. None came from a live run, so each is "the script allowed this", not
"this happened".

- **A corrected finding vanished.** `upheld=false` from the second checker meant "artifact"
  whatever verdict came back, so a mismatch corrected to a syllabus quote or a wrong pincite left
  the report, was counted "verbatim after all", and its ledger instance read `existence-only`.
  Only a corrected verdict that clears the quote is an artifact now (the rule the support pass
  already had); a different finding is reported under the corrected verdict. A cleared finding's
  instance is `verified`.
- **Re-verify joined by echoed id.** The prompt showed the unit id only inside `--ids N N+1`; an
  agent echoing N+1 rewrote another quote's verdict into a re-verified high-severity finding. Both
  re-verify passes join by job position, and the prompt states the id.
- **Quote verdicts joined by echoed id.** A verify agent's verdict for a quote it was not given
  was accepted and the quote counted twice. Verdicts are kept only for the ids the job was given;
  the rest are dropped and counted in `degradation`.
- **Re-verify was all-or-nothing, on a reserve in the old unit.** 40k was held back against a
  100k agent, so a budget-bound run with two or more high-severity findings skipped the pass
  whole. The reserve is now three quote re-verifies and two support re-verifies (capped at a tenth
  and a twentieth of the cap), and both passes launch as many as fit (`gatedFanout` in strict
  mode: a job launches only if its whole cost fits).
- **Dead existence batch**: no retry and no line in `degradation`. It retries once, and cites or
  keys nobody answered for are counted. Verify tail batches retry once too.
- **Scratch files** were `/tmp/src-<slug>.txt` and `/tmp/q-<slug>.json` with an agent-chosen
  slug, shared by every agent on the machine. Each agent now gets a prefix unique to the run and
  to itself (`/tmp/cc-<run tag>-<agent tag>`).
- **Report prompt** sent secondary-source items to sections G and H (history and support since
  2026-10); they go to E, I and J.
- **SKILL.md** quoted the history batch at 110k against the script's 350k.

## Addendum 2026-12-09 — a partial pass checks only its notes; a re-run resolves only what it checked (1.6.38)

Found by a code review of 1.6.36 (no live run); `scripts/test_workflow_partial.py` and
`scripts/test_findings_diff.py` hold the cases.

- **An empty selection was the whole draft.** `prepare_units.py --footnotes` prints `unit_ids: []`
  for notes with no quotation, and the workflow read an empty `unitIds` as "no partial pass". The
  chosen notes are now an argument of their own, `footnotes` (printed beside `unit_ids`); with it,
  an empty `unitIds` checks no quotation. A whole-draft call (no `unitIds`, no `footnotes`) is
  unchanged; a `unitIds` list without `footnotes` is refused before any agent starts, with a
  message telling the lead session to pass the `footnotes` list printed beside `unit_ids`.
- **Only quotations were narrowed.** `caseCites`, `supraProblems`, `formChecks`, `ledger` and
  `secondaryCites` reached the workflow for the whole draft, so existence, case name and year,
  supra, form, secondary-source, ledger and history checks ran on, and reported, every note. The
  workflow now narrows each from the note every item carries (ledger `n`, supra `footnote`,
  secondary `notes`, form `location`, support `n`); a case cite, a bare string, is selected when a
  ledger instance in a chosen note carries it. Form conventions are draft-wide counts and are
  omitted on a partial pass. Earlier notes stay context: the ledger still resolves an `Id.`,
  supra or short form in a chosen note to its antecedent, which is read, not checked. History
  and treatment are limited to the chosen notes' cases, like everything else.
- **The re-run diff assumed everything was rechecked.** `findings_diff.py` called every earlier
  finding the new run did not report "resolved", except support, history and treatment items.
  The findings export now carries `coverage`: per kind, what reached a verdict this run, keyed as
  `key_of` keys a finding of that kind without the verdict, and `all` when the pass covered the
  whole draft and everything it was given reached a verdict. An absent finding is resolved only
  with that coverage. Coverage is read from the CURRENT file only: a previous file written before
  1.6.38 needs none, so the first re-run after an upgrade diffs as usual. A current file without
  it (one written before 1.6.38, or by another tool) is unknown coverage, and its absent findings
  are "not rechecked", never resolved. Supra and form findings have no per-item coverage: a
  partial pass leaves them "not rechecked". Metadata findings (1.6.43) are identified by the
  cited source and the pass; an existence-pass one is rechecked only when
  `coverage.metadata.checked` lists its source (the existence pass compared that citation with
  the source's own record on the web this run; a local-copy or Zotero match does not count), on
  a whole-draft run as on a partial one, and a verify-pass one (a pin, a parenthetical) only
  when `coverage.metadata.verified` lists that quotation, {source, footnote, pin, quoteHash}
  (third review of the merge): a verify agent affirmatively judged the pin of the same
  quotation, its normalised words hashed, at that footnote this run. The exported finding
  carries the footnote, pin and hash of the quotation the agent's line names (by its pin, else
  by the quotation's words); when a batch holds several quotations of the source and the line
  cannot be tied to exactly one, it carries none and is never resolved. An `Id.` quotation is
  recorded at the `Id.` note's own footnote. An article cited without a quotation gets no verify
  agent, re-checking its existence does not look at its pin, a quotation at note 1 or a
  replacement quotation at the same pin says nothing about this one, a pin found unverifiable or
  left unjudged is not an entry, and a local or Zotero sweep match judges no pin and is left
  out; a current file without that list, or a finding without a pin or hash, resolves nothing.
  Fourth review (2026-12-12): quoted words in the agent's line name the quotation, and a page
  number in it only breaks a tie among occurrences of the same words (a line quoting the ferry
  words and saying they 'actually appear at page 105' had been tied to the harbor quotation cited
  at 105); words of two different quotations tie nothing. A verified entry needs a pin finding
  that positively says the pin was judged (confirmed, the quotation found at or away from it, the
  pin past the work's end) and none of the wording that says pagination could not be used
  (unavailable, absent, no page numbers, unpaginated, cannot be verified, HTML copy): the verify
  agent's schema had no structured field for it, so unrecognised wording was no judgment (replaced
  in the fifth review, below). A
  `pincite_off` quotation finding is a pin complaint too: it carries the quotation's source key,
  pin and hash and is resolved by the same entry, never by whole-draft quotation coverage. The
  quotation hash keeps punctuation between digits ('1.5' is not '1–5'; dashes are one), and pins
  are compared with their punctuation ('105, 107' is not '105–107').
  Fifth review (2026-12-12): the free-text test above let 'the pin is not confirmed' and a
  reply saying the pin was wrong resolve a pin complaint. The verify schema now has a structured
  `pinJudgment` per quotation, `confirmed` / `elsewhere` (with `pinFoundAt`, the page) /
  `not_judged`, which the prompt tells the agent to fill; a reply without it is not judged, and a
  `pincite_off` verdict is never `confirmed`. Each verified entry carries that `judgment` (and
  `foundAt`), and only `confirmed` resolves a pin complaint; an entry without a judgment (an older
  file) resolves nothing. A complaint about the pin itself is also resolved when the same
  quotation (source and hash), standing once at its footnote in each draft, now cites another pin
  that was confirmed (the author corrected 804 to 106). Pin complaints of the two kinds about one
  (source, pin, hash) are one complaint across the two lists, so a verify-pass complaint now
  reported as `pincite_off` is still open, not resolved and new. In the agent's line, quoted words
  of any length that occur in exactly one candidate quotation name it (three words had not been
  enough, and the page number had won); words in two candidates narrow the choice, and a page
  number never overrides quoted words that point elsewhere.
  No renumbering is inferred (third review): a draft that repeats a complaint at several notes
  need not repeat it in either report, so findings that seem to have moved alike prove nothing,
  and an earlier finding is judged at its own footnote number; on a partial pass, one whose
  footnote is outside the chosen notes is "not rechecked". The one exception (fourth review): a
  pin complaint whose source, pin and quotation hash stand at exactly one footnote in the earlier
  file (items and verified entries) and at exactly one in the current file, both files giving the
  verified list and the current run reading the whole draft, may be matched at another footnote
  number, so an inserted footnote does not leave a re-judged complaint "not rechecked". Fifth
  review: that uniqueness was judged over the verified list, which holds only what was judged,
  so a quotation judged at one of its two notes looked unique; the workflow now exports every
  quotation occurrence it extracted (`coverage.metadata.occurrences`, {source, footnote, pin,
  quoteHash}, null when any unit of the selection went unresolved), and the triple must stand at
  one footnote of each draft and be judged there by each run. Other pairing paths (file order,
  the same label elsewhere, the legacy label) had bypassed the rule, so one function,
  `may_cross`, now decides for every path whether an earlier and a current complaint at
  different footnote numbers may be one: never on a partial current run; an existence-pass
  metadata complaint (about a source) yes; a pin complaint only under the triple rule (or, for a
  corrected pin, the same quotation once in each draft); a legacy item with neither pin nor hash
  only when its label is not shared by other items; any other kind only when the current run's
  pass of that kind covered the whole draft. Which
  earlier finding a current one is (second review of the merge): the same label at the same
  place, else the same `field` there (the element the workflow says the line is about), else the
  same triple under that rule, else the same label elsewhere; never shared words or file order,
  and never two items that both give a pin (or a quotation hash) that differs, the legacy-label
  fallback included. An item to confirm with no field therefore stands for an earlier finding only
  when it has that finding's words. An earlier item that cannot be tied to a current one while
  some current item of the key stays untied is "not rechecked", so a reworded complaint shows
  twice (new and not rechecked) rather than resolving the wrong one; a current item that stands
  for no earlier one is new even when its key was there before. Two earlier items
  that differ in any field (two pins under one label) are both kept, and a conservation check
  puts every earlier item in exactly one list and refuses any pair whose pins or hashes differ
  (in use, an item that would fall out is listed as not rechecked). A finding whose draft text was edited
  (a corrected quotation or cite) has no key in common with what a partial pass checked, so only
  a whole-draft run resolves it, and since the seventh review only with evidence that the
  corrected text was checked (below).
  Sixth review (2026-12-12): each of these rules had read an identifying element from one field
  and treated anything it could not read as absent. Now the unknown case declines. A footnote is
  read from `footnote` or from a location naming one ('n.8', which is all the form export had
  given; it now gives `footnote` too), and any other location ('¶3', or text the rule cannot
  read) is a place of its own, never 'no place', so a partial run no longer pairs form complaints
  across notes. The corrected-pin rule at the same footnote number now needs the quotation once in
  each whole draft, as at another number: an inserted note quoting the same words had taken the
  number, and its confirmed pin cleared the original's still-wrong one, never judged. A metadata
  finding written before 1.6.43, with no source, pin or hash, crosses notes only to a current item
  that gives none of them either (a solitary boilerplate label could not be told from a
  distinctive one). A broken supra reference is identified by the name and the target note's own
  words (`targetHash`: the workflow hashes the target's text with 'note N' numbers blanked), not
  by the target's number, which an inserted note changes while the reference still points at the
  same wrong note; an earlier finding left unpaired while a current one about the same name is
  unpaired is not rechecked, which is also what an older file without `targetHash` gets. In the
  agent's metadata line, single quotation marks (curly or straight, an apostrophe inside a word
  not counting), guillemets and low-high marks name the quotation as double marks do, and a mark
  the rule cannot pair up ties nothing. `coverage.metadata.occurrences` has one row per quotation
  unit, not per occurrence: `prepare_units.py` folds a quotation repeated word for word at one
  note (a body quotation and its footnote, or two body uses) into one unit. That does not change
  at how many footnotes a quotation stands, which is what uniqueness is judged by (a quotation at
  two notes is two units). Existence-pass metadata is the one exception
  to 'never on a partial run': it is about a cited source, its footnote is only where the run first
  met the source, and it is rechecked only when this run compared that source's citation again.
  Seventh review (2026-12-12): 'resolved' rests on positive evidence for every kind, never on
  `all` alone. An italicised `supra` the extractor did not read made the current run silent about
  an unchanged broken reference, and whole-draft supra coverage resolved it. Now: a quotation is
  resolved by the same words and source on `quote.checked` (or, on a whole-draft run, by the
  source's own words that the earlier finding carried, `sourceText`, judged as a quotation of that
  source with no complaint now); a case or secondary source by its cite or key on `checked`; a
  case name or year by the same cite's field compared again (with a corrected value only on a
  whole-draft run with no complaint about that field now); a supra reference only on a whole-draft
  run given the extractor's `supraRefs` with none unreadable (`supra.all`) and a reference by that
  name read and judged right (`supra.checked`, {footnote, name}); a form finding only on a
  whole-draft linter pass (none of its notes or paragraphs unread, its short-form list not cut
  off) with `--draft` showing the find-string still there; an existence-pass metadata finding only
  with `metadata.checked`; support only with `support.read` (the 'pass ran, same scope' fallback is
  gone). A pin complaint at its own footnote is resolved only when every occurrence of that
  quotation and pin in the current whole draft was judged right, so a partial run resolves none
  (an inserted note repeating the words and pin had taken the number). The occurrence list has
  one row per unit, with the unit's id: rows had been folded when two units' words hashed alike,
  and a quotation standing twice at a note looked unique. An item with no place is not at another
  item's place on a partial run, and places are compared as written but for spaces ('fn. A' is
  not 'fn. a'). In the agent's metadata line any quotation mark left unpaired, a closing one
  too, ties nothing, and an opening mark followed by an ellipsis opens a span; a plural possessive
  ('the authors’ pincite') cannot be told from a stray closing mark and also ties nothing.
  Findings saved by plugin 1.6.44 or earlier (2026-12-12, after the seventh review): their
  quotation findings hold only the kind, footnote, verdict, severity, the draft's words, the
  agent's description of the source and a label, and no field says what the source says, so
  there is no positive evidence by which a corrected misquotation could resolve one (reading the
  source's words from another field was considered and rejected: the old export has none), and a
  `pincite_off` finding has no source key, pin or hash. The rule is not loosened. Such a finding
  stays not rechecked, and the app, which carries every not-rechecked finding into the next
  comparison and does not pass `--draft`, lists it on every re-run; so its 'Not rechecked' line
  says 'not comparable' and why (any quotation finding without `sourceText`, or a `pincite_off`
  one without the triple), and the count paragraph gives their number. The `--json` output is
  unchanged. Follow-up the same day: the ordinary case, a misquotation the author corrected, is
  now dropped rather than carried, on the drop check's own reasoning applied to the right text. A
  complaint about the words (`mismatch`, `not_found_in_sources`) is about specific words of the
  draft, so when those words are positively gone the thing complained of no longer exists,
  whether or not the citation is still there (the old rule also wanted the citation gone, which a
  corrected quotation never satisfies). The saved `quote` is the resolve agent's echo ('the quoted
  text, echoed (short)' in the segment schema, in 1.6.44 as now), never replaced by the
  extractor's unit text, so its absence proves the draft's words are gone only if the echo was
  faithful. A cut-short echo is still a run of the draft's words; an elided one is probed by its
  parts of 12 letters and digits or more, all of which must be gone; under 20 letters and digits
  in all, never. An unmarked alteration ('&' echoed as 'and', words left out without an ellipsis)
  cannot be seen, so the rule runs only on a whole-draft run whose quotation pass judged every
  quotation (`coverage.quote.all`), which reports the complaint again if it still stands. A
  partial run was rejected: with an altered echo of an unchanged, still-wrong quotation at a note
  the run did not read, it would drop the complaint and nothing would report it. Not
  `pincite_off` (about the pin), nor misattributed, syllabus_quote or superseded_source (about
  which source or part of it), which a change of words need not cure.
- **A finding fixed by deleting its text was 'not rechecked' forever (2026-12-11).** Nothing in a
  later run can match a finding whose citation, sentence or footnote the author deleted, and the
  app carries every 'not rechecked' finding into the next comparison, so it came back in every
  report. `findings_diff.py --draft <snapshot>` now drops such a finding (`dropped_gone` in
  `--json`, its own line and section in the block) only when that is positively established:
  the draft is the snapshot the current run hashed (`snapshotSha256`) and differs from the
  previous report's, it holds every quotation and find-string the current run itself reported,
  the current run reports nothing of the finding's key, and none of the finding's locating text
  is anywhere in the draft (body, footnotes, endnotes and tracked deletions; compared
  without spaces, with any four consecutive words or a reporter citation's short form counting
  as present). Fifth review: the draft is read as a reader sees it. A Word field's instruction
  (`w:instrText`, a `w:fldSimple`'s attribute) and hidden text are not read, its result is: the
  instruction had split 'supra note 2' into 'note REF _Ref… \h 2' and the finding was dropped
  while the note still showed it. A tracked deletion not yet accepted is still in the document,
  so text surviving only there keeps the finding (not rechecked, never dropped). Markdown is read
  as rendered: link words without the address, no reference definitions, HTML tags or comments,
  footnote markers removed and footnote definitions kept. The reporter expression is bounded, the
  verified list is indexed, and probes shared by several findings are searched for once. A finding whose locating text is too short or generic, a quotation whose source
  gives no reporter citation, a metadata finding naming no source and any other kind are never
  dropped. Without `--draft` the output is byte for byte what it was. The app (T17) does not pass
  the draft yet, so until it does an app run drops nothing. Sixth review: a Word draft is also read
  as it was before its pending tracked changes (insertions left out, deletions kept), so replacing
  'Arbor' by 'Birch' no longer reads 'ArborBirch' and makes 'Arbor, supra note 2' look gone; a
  Markdown draft is also read with character entities decoded (`&nbsp;` had compared as the
  letters 'nbsp'); a supra finding's probe is 'Name, supra note' without the number. A quotation
  finding whose source the agent gave only as a URL stays not rechecked when deleted: nothing in
  it can show the source is gone, and that is the declining answer. Seventh review: the Markdown
  readings above had missed a link whose address holds parentheses and emphasis around 'supra';
  both the extractor and the drop check now read a Markdown note through one function,
  `md_render.py` (emphasis, code spans, escapes, links and images whose address holds one level
  of parentheses or angle brackets, reference links, autolinks, footnote markers, tags, comments,
  entities), tested against Pandoc, and the earlier readings are kept beside it. A supra finding's probe is the name's last word followed by
  'supra', so 'n.', 'nn.' and 'fn.' keep it as 'note' does. A quotation whose source the agent
  gave as a URL is looked for by the source's ledger key (`ledgerKey`, exported with the finding)
  when that is a reporter-style key. Every probe of every earlier finding, every form find-string
  and every text the current run reported are found in one pass over the draft (Aho-Corasick,
  `find_all`), so the time grows with the draft plus the probes, not their product.

**Why the whole-draft lists travel in a data module (1.6.41).** Narrowing in the workflow means
the lead passes the same whole-draft `ledger`, `secondaryCites` and `supportUnits` on every pass,
and writing a tool call is model output: two partial passes on 2026-12-10 spent about twelve and
a half minutes and about six minutes writing calls of 305,064 and 135,093 characters before the
workflow began, with nothing on the run page. A workflow script cannot read files, so
`scripts/workflow_data.py` writes the three lists into a workflow script file as one ASCII JSON
literal, the lead passes only its path and the lists' lengths (`dataPath`, `dataCounts`), and the
workflow loads it with `workflow({ scriptPath })` before its argument checks, refusing a module
that holds anything else or whose lengths differ. The lists arrive as the scripts wrote them, with
no copy to slip, whatever the draft's size; the partial-pass narrowing above is unchanged. Inline
lists are still accepted, and a Claude Code without `workflow()` is told to launch with them.

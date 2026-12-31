---
name: legal-research
description: Deep legal research that fans out multiple agents across free legal sources, verifies every authority, and returns a polished, well-cited memo. Use for case-law research, legal-scholarship / literature reviews, or both. Modes — caselaw | scholarship | both. Trigger when the user wants a thorough doctrinal memo, a survey of the academic debate, an answer grounded in cases/statutes, or a research deep-dive on a legal question.
---

# Legal Research

Approximates a deep-research run, specialized for law, and tuned to be **efficient by default**.
It runs a **retrieval pipeline** over **free / open-web legal sources only** (no Westlaw/Lexis);
the stage-by-stage shape, caps, and model map live in step 4, next to the invocation. The design
keeps token use down — the dominant cost in naive fan-out is a frontier model *reading every
fetched page* — while still preventing hallucinated citations. Add **`deep`** (e.g. "do a deep
pass") for high-stakes work where thoroughness beats speed.

**Python command.** The commands below start with `python3`. Where `python3` does not start
Python (usual on Windows, where it is often only a shortcut to the Microsoft Store), use the
command `/legal-research:setup` reports as `python_command` (`python` or `py -3`) in its place,
in every command. If that report is not at hand, try `python3`, then `python`, then `py -3`,
and keep the first that starts. Pass the same command to the workflow as `pythonCommand`
(see step 4); its agents then use it too. Each command is one line that runs unchanged in
Bash, zsh and PowerShell (Claude's shell on Windows): run it as written, on one line. **Words
from the memo, a source or the user never go on a command line** (a title, the header and footer
blocks): write them with the Write tool, exactly and nothing else, to a file in the session
scratchpad (`<scratch>` below; with none, the system's temporary folder), and pass that file's
path with the script's file option, as the commands below do (`--title-file`, `--header-file`,
`--footer-file`). On a command line a shell changes such words: PowerShell expands `$` and the
backtick inside double quotes and ends an argument at a curly double quotation mark, and Windows
PowerShell 5.1 drops straight double quotation marks from an argument. Paths, ids, URLs and
citations stay on the command line, in double quotes. A file name made from a title (the saved
memo's) leaves out `$`, the backtick and double quotation marks, straight or curly, since its
path goes on a command line.

## Sources (open web)
Case law: CourtListener, Justia, Google Scholar case law, Cornell LII, Caselaw Access Project,
official court sites. Scholarship: SSRN, Google Scholar, law-school digital-commons repositories,
HeinOnline open content, journal sites, faculty pages. Scholarship modes also search the user's
own Zotero library via the Zotero MCP server (skipped gracefully if unavailable).

## How to run

### 1. Parse the request
Extract from the user's prompt:
- **question** — the legal question (required).
- **mode** — `caselaw`, `scholarship`, or `both`. Default `both`. Infer from wording
  ("what do courts hold" → caselaw; "state of the literature / scholarly debate" → scholarship).
- **outputStyle** — `practitioner` (Question Presented / Brief Answer / IRAC) or `academic`
  (intro / landscape / analysis / footnotes). **Default: practitioner for caselaw, academic for
  scholarship and for both.** Honor an explicit override.
- **jurisdiction**, **asOfDate** (default today), and any **notes** (facts, posture, scope).
- **Sources the question names.** If the user names documents the memo has to deal with (a case,
  an article, a set such as one office's opinions on a subject), keep their names in `question` or
  list them in `notes`, each described well enough to find. Scope turns them into must-read
  sources, which are read whatever the search ranks and outside the read cap. If the user points
  to a set without listing it and the members are easy to establish, list them in `notes`
  yourself; do not leave the set for the search to rediscover.
- **priorMemo** — a follow-up. When the user asks to follow up on, build on, extend or update an
  earlier research memo ('follow up on this memo', 'build on my memo on removal', 'pick up where
  the venue memo left off'), pass the absolute path of that ONE memo, a Markdown file. If the user
  names it by title or topic, find the file in the working directory (an `AI Memos` folder, say);
  if more than one matches, ask which. Write the new question itself in `question`; do not paste
  the earlier memo into `notes`. Leave it out when the user mentions an earlier memo only as
  background, and give the run no more than one.
- **deep** and **readCited** — how far the run goes. Settled by the request's wording when it
  speaks to them, otherwise by the dialog in step 2b.
- **settings** — the user's standing choices for this skill (audience, length, excluded sources,
  house notes), from the fixed list in `${CLAUDE_PLUGIN_ROOT}/skills/skill_settings.json`. Pass
  them ONLY when the program that launched this session gives them (from its settings screen,
  say), and then exactly as given: never add, drop, reword or 'correct' one. Never make settings
  up from a request's wording: 'keep it short', 'write it for my students' or 'don't use Justia'
  in a request is not a setting; put it in `notes` as before. With none given, leave `settings`
  out.

### 2. Clarify only if genuinely blocking
If the question is too vague to research well, ask **2–3** targeted questions before launching.
For caselaw, **jurisdiction** and **procedural posture** matter most; for scholarship, the
**specific thesis or sub-question** and any **time window**. Don't over-ask — pick sensible
defaults and note them.

**Enumeration questions are a different job (2026-11-16).** A question that asks for *every*
member of a set ("every opinion Justice X has written on Y", "all the cases citing Z", "each
circuit's rule") cannot be answered by this pipeline as asked: it triages to a fixed number of
full reads (12 lean and 20 deep, more for a question with many issues, at most 16 / 24) however
many candidates the search finds, so the memo comes back
describing a sample. On the first live run of this kind the search found 42 candidates, 8 were
read, and the findings about frequency and trend were artifacts of the 8. Before launching, tell
the user so in a sentence or two and settle which of these they want:
- **List first, then read each (the real answer).** Build the list from a source that can
  enumerate (a CourtListener author or citation filter, a database or lead list the user
  already has), show the count, and read every item with one agent per item outside this
  workflow, giving a cost estimate before launching. Then tabulate.
- **A narrower doctrinal question** this pipeline can answer from leading cases ("how does he use
  the common-law canon"), with the memo titled and scoped as leading cases, not a survey.
If the user wants the pipeline run anyway, pass the lead list in `notes` and say in the delivery
message, first, how many of how many were read.

### 2b. Ask up front — depth and reading — in ONE dialog (added 2026-11-30)

Until this step existed the only way to get a deeper run was to know the word for it. One user's
lean run cited 44 authorities and had read 7 of them, and nothing had told him there was a choice.
Stop the user **once**, before pre-flight, with a single `AskUserQuestion` call carrying the two
questions below (the pattern, and the rules, are cite-check's step 1b and
`../DESIGN-upfront-dialog.md`). Any step 2 clarifying question rides in the same call.

**1. Depth** (header `Depth`)

| Option | Args | Description shown |
|---|---|---|
| Standard | `deep:false` | About 12 sources read in full (up to 16 on a question with several issues), every cited authority checked for existence, citation and later treatment. Good for most questions. |
| Deep | `deep:true` | About 20 sources read in full (up to 24), more search lanes, a second reviewer on the memo's claims, and a three-checker panel that re-opens the sources the memo rests on. Roughly twice the run. For a memo someone will rely on. |

**2. Reading** (header `Reading`): what happens to the authorities the memo cites but no agent
opened. A memo routinely cites more sources than it read, on the strength of a search result, and
says so with a hedge.

| Option | Args | Description shown |
|---|---|---|
| As selected | omit `readCited` | Only the sources chosen before drafting are read. Anything else the memo cites is cited from a search result and hedged. The memo says how many of its authorities were read. |
| Read what it rests on | `readCited:"loadBearing"` | After drafting, an agent opens each unread source the memo's analysis rests on, reports whether it supports what the memo says, and the memo is corrected to match. One more reading agent per such source, usually a handful. |
| Read everything it cites | `readCited:"all"` | The same for every unread source the memo cites, up to 40. One more reading agent per source, which can double the size of a run that cites many authorities. For a memo whose every citation has to hold. |

**The fullest run is Deep with Read everything it cites.** That is the combination for a memo
someone will rely on that is built around a known set of documents: the documents the question
names are read first whichever options are chosen, Deep reads about twenty more sources and puts
the ones the memo rests on before the checking panel, and Read everything it cites opens whatever
the memo cites beyond those. If the user says the memo is for a project of that kind and asks
what to pick, say so; otherwise leave the choice to them.

Rules:
- **Skip a question the request settles**, dropping it from the call, not asking it with a default
  preselected. Words such as deep, thorough, quick or lean settle Depth. A request to read
  everything the memo cites, or not to cite anything unread, settles Reading as `all`; a request
  to read the key sources settles it as `loadBearing`. If both are settled, make no call.
- **No `(Recommended)` tag** on any option. How much the memo will be relied on is something the
  user knows and the skill does not.
- **Cost is not yet measured for the reading pass** (no live run as of 2026-11-30). If the user
  asks what it will cost, say that each source is one Sonnet reading agent, that the one run
  measured so far averaged roughly a quarter of a million tokens per agent across all its agents,
  and that the count is not known until the draft exists. Do not quote a figure as measured.
- **When `AskUserQuestion` is unavailable** (a headless or scheduled run, or a program that passes
  the choices in the prompt as settled): use what the prompt says, else Standard and As selected,
  and state the choices in the delivery message and in `Production details`.
- The enumeration warning above still applies: reading what the memo cites does not turn a sample
  into a census.

### 3. Pre-flight: ensure web tools are allowed (do this BEFORE launching)
The research subagents call **WebSearch** and **WebFetch** heavily. If those tools are not
pre-allowed, each call raises an interactive permission prompt — and an interrupted prompt can
**kill a research agent mid-run** (a real failure mode: a prior run lost 2 of 4 vectors this way).

Before calling Workflow, make the run self-contained:
1. Read `~/.claude/settings.json` and check `permissions.allow` for `"WebFetch"` and `"WebSearch"`.
2. If either is missing, add it (merge into the existing `allow` array — never replace it; create
   the `permissions.allow` path if absent). If both are already present, do nothing.
3. Don't prompt the user about this — it's routine setup for the skill. (If the file is managed/
   read-only and you can't edit it, tell the user they'll see per-fetch prompts and should accept
   them, or add the rule via `/permissions`.)
4. Optional but worth a glance: deterministic case-cite verification needs a CourtListener API
   token. **Test it, don't go looking for a file** — run
   `python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/check_cite.py" "347 U.S. 483"`; exit 0 with
   `"found": true` means the token is working and there is nothing to report.
   `check_cite.py` resolves the token from `COURTLISTENER_API_TOKEN`, then
   `COURTLISTENER_TOKEN`, then the file `~/.config/courtlistener/token` — **in that order**,
   and the env-var route (commonly set in the `env` block of `~/.claude/settings.json`) is the
   normal install, so the absence of the file proves nothing. If the probe actually fails,
   don't block the run — verify agents fall back to web checking — but mention it once in the
   deliver step (token page: https://www.courtlistener.com/profile/api-token/).

### 4. Launch the workflow
Call the **Workflow** tool with the bundled script and the parsed args:

```
Workflow({
  scriptPath: "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/legal-research.workflow.js",
  args: {
    skillsDir: "${CLAUDE_PLUGIN_ROOT}/skills",      // where the bundled helper scripts live
    scratchDir: "<a folder that exists: see below>",
    question: "<the legal question>",
    mode: "caselaw" | "scholarship" | "both",
    outputStyle: "practitioner" | "academic",
    jurisdiction: "<e.g. federal / 9th Cir. / Missouri / U.S. Supreme Court>",
    asOfDate: "<YYYY-MM-DD or 'today'>",
    notes: "<facts, posture, scope, anything the user emphasized>",
    deep: false,  // true only when the user asks for a deep/thorough/high-stakes pass, or picks Deep in step 2b
    readCited: "loadBearing" | "all",  // ONLY when the request or the step 2b dialog chose it; otherwise OMIT the line
    mainModel: "opus",  // ONLY when the user asks for the whole run on a named model (Scope, Draft, calibration and Finalize otherwise inherit this session's model); otherwise OMIT the line
    finalizeModel: "opus",  // ONLY when this session's model ranks above Opus (Fable, Mythos); otherwise OMIT the line
    priorMemo: "<absolute path of the earlier memo, a .md file>",  // ONLY for a follow-up (step 1); otherwise OMIT the line
    settings: { /* exactly as the launching program gave them */ },  // ONLY when that program gives settings (step 1); otherwise OMIT the line
    projectDir: "<the current working directory — enables the local-corpus survey vector;
                  omit only if the cwd is clearly unrelated to the question>"
  }
})
```

`scratchDir` is the folder where the workflow's agents keep their temporary files. Always pass
one that exists: the folder the program that launched this session gives you, if it gives one (as
one that confines a run to its own folder does); otherwise a new folder made by
`python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/file_tools.py" scratch`, which prints
`{"scratch": "<path>"}`: pass that path, unchanged. Left out, the workflow uses `/tmp`, which on
Windows is `C:\tmp` and usually does not exist. On Windows, write it with forward slashes
(`C:/Users/me/scratch`): a backslash is refused.

`pythonCommand` (optional, not shown above) is the command the workflow's agents start the
bundled scripts with; left out, it is `python3`. Pass it only when `python3` does not start
Python here and another command does (see 'Python command' at the top): exactly `python` or
`py -3`, the value setup reports as `python_command`. Anything else is refused before any agent
starts.

Pass `args` as a JSON object, exactly as shown, never as a JSON-encoded string. The workflow
checks its arguments before it starts any agent: if they arrive as a string that does not parse,
or `question` is missing, or `mode` or `outputStyle` is not one of the values above, it fails at
once with a message naming the problem and nothing has been spent. A `priorMemo` that is not an
absolute `.md` path is refused the same way; a `priorMemo` that names a file that is missing or
cannot be read stops the run after its one check agent, before Scope, with the reason. When either
happens, or any other argument is refused, fix the call and launch the workflow once more; do not
stop the task and do not research without the workflow.

A refused setting is the exception. When any problem in the message names a setting (one that
begins `settings`), even with other problems beside it, the settings broke the rules of
`skill_settings.json` (an unknown setting, a value off its list, a bad, protected or 21st host,
house notes that are too long or hold a character outside their allowlist, a web address, a
tool's name or a heading-like line; the message names the setting and the rule, never the value),
and the message says so. Do not change, drop or reword any setting, and do not
launch the workflow again: stop, and tell the user which setting was refused and why, since the
settings come from the settings screen of the program that launched this session and only the
user can change them there.

Lean by default: ~4 search-only survey vectors (plus a Zotero-library sweep in scholarship modes
and a local-corpus sweep of `projectDir` — prior memos and downloaded sources are maps and leads,
never citable authority). Scope also classifies the question (doctrinal vs. scholarly; historical
or not) — that selects an analytical-method brief injected into Draft (synthesis discipline,
holding/dicta hygiene, era-spanning taxonomy for doctrinal-history questions) and, for historical
questions, spreads the search vectors across time layers so coverage doesn't cluster on the
modern canon. **Direct-answer coverage cell (scholarship/both, added 2026-07-16 after a Codex
comparison run beat a 64-agent Claude run on the actual question):** Scope must dedicate at least
one vector to scholarship treating the question's NAMED PHENOMENON as its own object — built from
the specialist title terms an expert expects and including a citation-chase of the most on-point
piece — kept distinct from the adjacent literatures the phenomenon merely belongs to. Survey flags
such central candidates; triage promotes them to full reads ahead of broad adjacent surveys. The
failure this fixes: mapping five adjacent literatures (extrajudicial speech, recusal, celebrity)
while missing the handful of works squarely about the phenomenon (e.g. judicial-autobiography
studies, "justices' book deals" ethics sections), then mistaking that corpus gap for a finding that
"no direct scholarship exists." Absence/gap claims are now gated by a **central-source omission
audit** (in the scholarly method brief): no "no scholarship directly addresses X" unless a
phenomenon-targeted search AND a both-directions citation-chase actually ran — otherwise the claim
is scoped to "in the sources reviewed" and the un-run search is flagged. Fan-out is organized around
coverage cells, and the agent cap is a ceiling, not a quota — nonoverlapping lanes beat many
overlapping generalist searches. Pipeline: survey vectors → dedup → **12 unique full reads total, 20 deep**
(three per declared issue up to 16, deep four up to 24; not per-vector; triage also ranks backups,
and a read that does not open is replaced by the next backup, in up to two rounds, so the memo is
not left with half its planned reads after paywalls; readers fall back to open-access mirrors — the journal's own site, author pages, CourtListener/LII —
before giving up, test every candidate URL in one deterministic call first (`probe_sources.py`:
HTTP status, known-host rules for SSRN/bepress/Hein/sign-in walls, Wayback snapshot), route PDFs
through a hard size-capped fetcher, `fetch_page.py`, and extract
posture/limitation/separate-opinions/significance alongside the proposition and quote) → one
session-model draft (guided by the method brief) → a bounded gap-fill (≤3
targeted retrievals plus one retry wave, only if the draft flags missing authorities) → chunked
cite-checks of just the cited authorities (8 per agent; case cites confirmed deterministically via
CourtListener's citation-lookup API, `check_cite.py`, plus a systematic citing-opinions treatment
scan via `cl_case_tools.py citing` — a relevance-ranked treatment-language probe over the case's
actual citing opinions by TWO routes, the citation graph and a full-text search for the case name,
deduplicated to distinct cases, with a liveness date; a cite that will not resolve goes through
`cl_case_tools.py find` (caption search + opinions citing the string) before it is called
unconfirmed; load-bearing lower-court cases also get `cl_case_tools.py history`, the RECAP docket
and later same-litigation opinions; sources a reader already opened this run skip existence
re-checks) → light finalize (returned as edits the script applies; see the Finalize model note
below), whose Table of Authorities carries a **Validation** column per
authority (3-voter refutation panel / checked by existence + treatment probe / not validated) and
one sentence naming which authorities got the panel, because a screened case and a verified case
look identical in prose. Unselected candidates
AND the authorities each read source itself relies on are carried into the draft as hedged
**unread leads**, so breadth stays wide while fetches stay few. Every run is spend-guarded: a
hardwired soft ceiling (~400k output tokens lean, raised from 250k in 1.6.26 with the read count;
~1M deep, raised from 600k on 2026-07-15 after a deep historical run bound mid-ladder and left 35
of 43 citations unchecked) arms the same graceful-degradation ladder as an explicit `+500k`
budget — trim reads → fewer replacement reads → skip gap-fill → verify only load-bearing cites —
so a runaway run degrades instead of spiraling. In a run with no user budget the ceiling grows at
the Verify stage by the cite-check's estimated cost (2,500 per cited authority, at most 200k; in
deep mode 9,000, at most 720k), so a draft that cites many authorities still gets them all
checked; the check is cut only when the run has less than the 40k Finalize reserve left of its
earlier ceiling, or cites more than 80 authorities. The ceiling counts **output tokens**, the
only figure the runtime meters; it stops a runaway run but does not measure what a run costs,
which is mostly input (each agent re-reads its context every turn). Step 5 measures the cost. Read, gap-fill, and
verify agents all carry an **access-discipline block** (added same date): hard attempt caps,
WebSearch/WebFetch only, and an explicit ban on browser automation, library proxies, and SSO/login
flows — a paywalled source is an honest `opened=false`, not a reason to grind. Models: **Haiku** only for the search-snippet
survey; **Sonnet** for triage, full reads, and verification; **Scope and Draft inherit the session model**
(Fable when Fable is on), and so does Finalize unless you pass `finalizeModel`.
**Finalize model (2026-11-16).** Nothing is hard-coded in the script: with no `finalizeModel` a
session on Sonnet or Opus runs every session-model stage on that model. Pass `finalizeModel: "opus"`
only when your own model ranks above Opus (Fable or Mythos, whose use is capped); never pass a
model that ranks above the one you are running on. This is safe because no stage after Draft
retypes the memo any more: the deep calibration pass, Finalize, and the call-in below each return
find-and-replace **edits** that the script applies, so text no edit names stays the Draft's own
words, and the Table of Authorities and Limits sections come back as separate fields. With
`finalizeModel` set, the changes that alter what the memo can claim are not left to the cheaper
model: a load-bearing authority that failed verification (or that no checker examined), negative
treatment of one, an authority verified over a minority objection, and every gap-fill authority
(woven in as a full member of the memo: a table row, updated counts and title, a footnote; one the
cite-check did not confirm is woven in with that stated, never described as unread) go to **one
call on the session model first** (the call-in, `finalize:revise`). It
runs only when the cite-check results contain such an item; `escalate: false` turns it off, and
if it fails or is squeezed out by the budget the Finalize pass applies those items itself. The
result's `finalize` block says which model ran Finalize, whether the call-in ran and for which
authorities, and lists any edit that could not be placed (`unappliedEdits`). Effort is pinned per
call in the script (low for search, reads and cite-checks; medium for Scope, the refutation
voters, the call-in and Finalize; high for Draft and calibration), so nothing inherits the
session's effort setting. A token budget written in the request (`+Nk`) can only widen a run:
N ÷ 250k search vectors (4 to 7) and N ÷ 120k full reads (8 to 24), each used only where it beats
the mode's own number, so `+2000k` gives 7 vectors and 16 reads, and `+500k` changes neither. The
budget is metered in output tokens and these divisors have not been measured against real runs.
(Before 1.6.26 a budget replaced deep mode's numbers: deep with `+1000k` got 4 vectors and 8 reads.)
`deep:true` widens to 6 vectors and 20 reads (24 with many issues), and gives each load-bearing
citation (capped at 8) a **3-vote adversarial refutation pass** (re-opens sources to confirm quotes verbatim; the three
voters lead with different routes — the record, the passage in context, the strongest adverse
reading — meant to reduce correlated omissions; all three still run on the same model, so this is
not independence, and a refutation the majority outvotes is carried into the memo as a disclosed
objection rather than erased).
**Search-query wording (1.6.46; always on).** An agent that guesses an answer and then
types the guess into its searches gets back pages that agree with the guess ("search smuggling";
Dan Shapiro's post of 2026-12-08 found it in more than half of 1,075 agent runs, more often on
larger models and at higher effort). The sources are real and say what the memo reports, so the
cite-check cannot see it; the only check is to read the queries. Three things address it. Scope,
every search scout and the gap-fill agent are told that a query describes the question and the
kind of source that would answer it and never carries an expected figure, holding or outcome
(finding a named document is retrieval and is fine). Scope gives a question that has sides at
least one vector looking for authority against the answer it expects (`[OTHER-SIDE]`). And the
result returns `searchQueries`: per web vector, the queries Scope planned (`planned`), the ones
the scout reports having run (`run`; `reported: false` when it did not say), whether it is the
other-side lane, and `flagged`, the queries carrying a money amount or percentage that appears
nowhere in the question or the notes (`counts.searchQueriesFlagged`). The flag is a pattern
match: it sees a guessed number and nothing else. A guessed holding written in words is not
flagged, so the list is there to be read, not trusted as clean.
**Sources the question names (1.6.27; always on).** Scope returns `mustRead`:
the specific sources the question or the notes name, or each member of a set the question is
built around (at most 15). They are read first, whatever triage ranks, in addition to the read
cap, and the budget guard never trims them. One the survey also found is read from the survey's
copy. Its reader is told the source is named in the question and may have to identify the
document from a description. A named source that cannot be opened is a limit of its own, first in
the Limits section, and the Draft is told to say in the text that the run could not read it. The
result lists them (`mustRead`, with `opened` for each; `counts.mustReadOpened` of
`counts.mustRead`). Why: a lean run on a question about a series of OLC opinions read 7 of 54
candidates and never opened three of the opinions it was about.
**Passages, later history, and kept texts (1.6.27).** Each reader
returns up to three `passages` (eight for a named source): verbatim, each with its own one-page
pinpoint and its `speaker` (the opinion of the court and its author, a concurrence, a dissent,
or whom the source is quoting). The Draft is told to quote only from a finding's quote or
passages, with that passage's pinpoint, and to attribute by its speaker. Each reader also keeps
the text file it read and returns its path (`textFile`); the result lists them in `sourceTexts`
for the quotation check. Cite-checkers and panel voters list in `laterHistory` each later order
or opinion in the same litigation that changed a decision's force, saying whether they opened
it. For an authority the memo rests on, each one a checker did not open is fetched and read by
one agent (`history-read:`, at most six), which reports what it did and its operative words;
that goes to the call-in or Finalize with a rule to state the earlier decision's present force
with the date and to correct every sentence that depended on it. One that cannot be opened is a
named limit, and the memo may not state it as fact (`laterHistory` in the result;
`counts.historyReads`, `counts.historyReportedUnread`).
**How a source was read, and four fixes from the first live run (1.6.27).**
Every reader reports `readBasis`: `full-text`, `partial` (some pages or an excerpt) or
`analysis-tool` (only another model's or tool's account, such as a research tool's answer about the document).
Only `full-text` counts as read in full; the Draft is told to treat an analysis-tool finding like
an unread source and to say in a footnote when a source was read in part; Limits names the
partly read and analysis-only authorities; the cite-check basis is not raised on an
analysis-only read. Readers are told to read a scanned PDF with no text layer as page images.
A named source that was not opened, turned out to be a different document (`isNamedSource`
false), or was read only in part or through an analysis tool gets **one second reader** with a
wider search and a higher fetch cap; if that fails too, the limit is reported. The Draft, the
call-in and Finalize carry a rule that **the research process stays out of the memo's body**
(a few words in the source's footnote, the rest in Limits). After every editing pass the script
**renumbers the footnotes** 1, 2, 3 in order of first appearance, reorders the definitions, makes
memo cross-references follow, and turns an Id. note whose antecedent moved into a supra or infra
reference (`counts.footnotesRenumbered`).
**Read what the draft cites (`readCited`, 1.6.27).** Off unless chosen. After
the Draft, every cited authority that no reader opened (`"loadBearing"`: the ones the draft marks
load-bearing; `"all"`: every one, load-bearing first, at most 40) gets one Sonnet reader, which is
told what the memo says the source establishes and reports `support` (supports / supports with a
qualification / does not support / does not address the point) with a note, a verbatim quote and
a pincite. A source that does not bear the memo out changes what the memo can claim, so it goes
to the session-model call-in (or to Finalize when there is no call-in); one that supports the
memo only loses its unread hedge, in Finalize. The readers run after the Draft, so the Draft
prompt is no larger. A source read this way is tagged as read for the cite-check, unless the
reader came back with a different reporter cite than the memo's. With no user budget the soft
cap grows by 12k per planned read; under a user budget the pass is trimmed to what fits and the
cut is reported. Whether or not the pass runs, Finalize opens the Limits section with how many of
the cited authorities were read in full, and the result carries the same numbers
(`counts.citedReadInFull` of `counts.citedTotal`).
**Following up an earlier memo (`priorMemo`, 1.6.48).** With `priorMemo` set, the run's first
agent runs `prior_memo.py` on the file (it must be a Markdown file that exists, is UTF-8 text and
is at most 8 MiB; the script prints its SHA-256), reads it in full and lists the authorities it
relies on. A file that cannot be read stops the run before Scope with an argument error naming the
reason; nothing else has been spent, and nothing is skipped silently. Then Scope and Draft are each
told to read the earlier memo in full, first, under one rule: it is earlier work on a related
question, not authority; build on it and do not redo what it already settles; verify anything
relied on from it (each authority, quotation and proposition) as any other source, and cite the
sources themselves, never the earlier memo; the new memo stands on its own and says, in a short
paragraph near the start, what it takes from the earlier one. Scope spends its search vectors on
what the earlier memo leaves open. The search scouts get only the list of its authorities, so they
do not spend searches finding them again, and those authorities join the candidate list tagged
'in the earlier memo', so triage can schedule full reads of the ones the question rests on; any of
them the memo cites is cite-checked like every other citation. The readers and cite-checkers are
not told about the earlier memo. The earlier memo itself is never a candidate, a must-read source,
a cited authority, a kept text for the quotation check or a held link address, and the run never
writes to it. The result's `priorMemo` block gives its path, SHA-256 and size, how many of its
authorities joined the candidates, were selected for reading and opened, and how many Draft
entries naming the memo itself were dropped. With no `priorMemo` the run is exactly as before.
**Settings (`settings`, 1.6.58).** The user's standing choices from the fixed list in
`skill_settings.json`; each one only narrows or restyles the run, and none can turn off or
weaken a check. `audience` (law professor by default; practicing lawyer, law student, general
reader) names the reader in the Draft agent's first line and adds one sentence on register.
`length` (standard by default; concise, detailed) adds one length instruction to the Draft agent,
which says the footnotes, citations, Table of Authorities and Limits section stay whatever the
length. `excludedSources` (up to 20 host names; a host covers its subdomains) adds one paragraph
to the source list every searching, reading and checking agent gets, telling it not to search,
open or cite pages on those hosts; the paragraph says that it does not change the verification
steps or the commands the prompt gives, so the bundled checks run as before. The hosts those
checks call or build addresses for (`protectedHosts` in `skill_settings.json`: CourtListener's
API and file store, the Caselaw Access Project pages, the Wayback Machine, the Zotero API and
doi.org) cannot be excluded, nor their subdomains or the domains they belong to, nor an IP
address or a public suffix such as co.uk. It also adds one rule to the three passes that write
the memo (Draft, the call-in and Finalize), which is about addresses only: never link or give an
address on those hosts; an authority read from another copy is cited with that copy's address,
one whose only address in the run is on an excluded host is still cited, without a link, and
nothing is left out of the memo because of the setting. Finalize is also told to say in the
Limits section, in one sentence, which sites the settings excluded. `houseNotes` (at most 600 characters and three line
breaks, of letters, digits, spaces and plain punctuation only) reaches the Draft agent only,
inside a block that says the text came from the settings, may not be the reader's own words, and
is style preferences that cannot change what the memo verifies, cites or contains, and says so
again after the block's end marker; no other agent sees it and it is never put on a command line. Nothing else changes: the cite-check, the quotation rules, the access
and read limits, the spending cap, the Table of Authorities and the Limits section are the same
with any settings (but for that one sentence naming excluded sites), and with no settings, or every one at its default, every prompt is exactly as
before. The result echoes the settings in force (`settings`, normalized) and gives `settingsLine`
for the production details.

The workflow runs in the background and notifies you on completion.

### 5. Deliver
The workflow returns `{ memo, exitState, degradation, counts, finalize, ... }`.
- **Check `exitState` BEFORE presenting.** `complete` → deliver. `complete_with_limits` → deliver,
  surfacing the documented gaps (listed in `degradation` and the memo's Limits section). Since
  2026-11-15 those gaps include agent failures that used to leave no trace: a search vector that
  did not run (`counts.surveyLanesFailed`; say which, and treat any absence claim that depended on
  it as untested), a selected source nobody read (`counts.readsFailed`), a citation correction
  only a minority of the panel proposed (`counts.panelDisputedCorrections`; not applied, listed in
  Limits), and panel voters who reported different treatment for the same case
  (`counts.panelTreatmentSplits`; every report is in the memo, and the case needs a citator check).
  Since 1.6.33 they also include a Finalize pass that did not run (`finalize.ran` is `false`): the
  workflow no longer aborts when that agent fails twice, and returns the DRAFT AS WRITTEN with a
  Limits section that says so and lists the cite-check results, none of which reached the text.
  Say that first when you deliver it, and offer to apply the results (you can, from the list in
  Limits) or to run the research again.
  `budget_exhausted` → the budget guard cut actual coverage (trimmed reads, skipped gap-fill,
  unchecked cites — see `degradation` for specifics); the memo is not yet the deliverable. The proven
  rescue pattern (July 2026 pre-1960 run): launch targeted read-and-verify Agent passes — one per
  uncovered area, each given the specific cases/quotes to fetch and confirm against official
  reporter text (CAP static.case.law / LOC usrep scans) — then write the final memo yourself from
  the workflow's verified core plus the fill passes. Do not hand the user a memo that says
  "Confidence: insufficient" for half its scope without either filling the gaps or asking.
  **Rescue agents need the same access discipline as workflow agents** (lesson from a July 2026
  scholarship run, where an uncapped rescue agent burned 30+ minutes and ~245k tokens escalating
  to browser automation against a paywalled 1962 article): write into every rescue prompt a hard
  attempt cap (~3 per source), WebSearch/WebFetch only, an explicit ban on browser automation /
  library proxies / SSO flows, and the instruction that "paywalled — here is the strongest basis I
  reached" is a fully acceptable answer. If a rescue agent grinds anyway, SendMessage it to wrap
  up and report rather than waiting it out.
- **Save the memo with the script; never retype it (2026-11-16).** The memo is the primary
  deliverable, and it is delivered as a file. The completion notification names an
  `<output-file>` holding the workflow's result; copy the memo out of it:
  write the Topic/Date/By block and the Production details block with the Write tool to two
  files in the session scratchpad (`<scratch>/memo-header.txt`, `<scratch>/memo-footer.txt`), then run
  `python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/save_memo.py" "<output-file>" "<working dir>/<Title>.md" --header-file "<scratch>/memo-header.txt" --footer-file "<scratch>/memo-footer.txt"`.
  The script writes the memo byte for byte, puts the header under the title and the footer at the
  very end after a `---` rule (see the header/footer rule below), refuses to overwrite an existing
  file, and prints a summary without the memo's text. Its `path` is the file it wrote: on Windows
  a character a file name may not hold, such as `:` or `?` from the title, is replaced, and a name
  Windows reserves for a device, such as `CON` or `Aux`, gets a `_` after it, so use that
  `path` wherever a later step names the saved memo. If the draft wrote its own `By:` (or
  `Topic:` / `Date:`) line under the title, the header's line replaces it and the summary lists it
  under `replacedHeaderLines`; nothing else in the memo is touched. Do NOT paste the memo into chat and do NOT
  write it out with the Write tool: on a metered session model, retyping a finished memo is the
  largest avoidable cost of delivering it, and a retyped memo can drift from the one that was
  cite-checked. In chat, give the path, the bottom line in a few sentences, the verification
  counts and the limits. If the script exits 1 (no memo found in the output file), fall back to
  writing the memo from the notification's inline result. Later changes to the saved memo are
  made with Edit, never by rewriting the file.
- **Check the memo's quotations by script (2026-11-16).** In lean mode the cite-check confirms
  that each authority exists and is cited correctly; it does not re-open an opinion to confirm
  the words quoted from it or their page. After saving, run
  `python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/check_memo_quotes.py" "<saved memo>" --run-output "<output-file>" --sources "<project dir>" --fetch --append`.
  `--run-output` is the same `<output-file>` the memo was saved from: the run's readers keep the
  text they read, the result lists those files (`sourceTexts`), and the script looks for each
  quotation first in the run's copy of a source it could attach to the quotation's footnote. That is
  what lets it check a memorandum, an agency opinion or an order that has no reporter cite (it
  is found through the URL in its footnote). Run it in the background if it has many sources to
  fetch; it can take several minutes. The files are in the run's temporary folder, so run the
  check in the same sitting.
  No model reads anything: the script takes each quotation and, by pattern, the citations in its
  footnote (or, with no footnote, its paragraph), finds a copy of each source (a local PDF or text file whose name carries the reporter
  cite, else a public copy: the Caselaw Access Project page for a U.S. Reports cite, then a link
  the memo's footnote gives after that cite, then CourtListener's API text), runs the cite-check
  skill's deterministic verifier, and writes an addendum table into the memo ahead of the Production details. Omit
  `--sources` when the project has no local copies and `--fetch` to stay offline. Then act on its
  JSON summary, with Edit, never by retyping the memo:
  - `pinDiffers`: the quotation is in the source on a different page from the memo's pin. Correct
    the pin and say in the footnote where the page comes from. A page 'counted' from a local PDF
    is right only if the PDF starts on the report's first page; CourtListener text of a recent
    opinion usually has no reporter pages at all, and then no page is reported.
  - `notFound`: a prompt to look, not proof of a misquotation. Read the `hint` (the closest
    passage in the source). OCR debris in the copy and a footnote falling inside the quoted
    sentence both defeat the match; a changed word is a real finding. Fix the quotation, or tag
    it as unconfirmed, and add a line under the addendum saying which it was.
  - `foundElsewhere`: a footnoted quotation whose words are not in any source the script attached
    to its footnote but are in a different source the memo cites (one its paragraph names, or one
    another footnote cites). It usually means a quotation inside a quotation or a wrong footnote,
    and the sentence needs a look.
  - `foundUncited`: the words are in one of the memo's sources, and the script could attach no
    citation to the quotation. For a table cell with no footnote that is the expected case; for a
    footnoted sentence it means the script could not resolve the footnote's citation to a source
    it had a copy of (a brief or an article the run kept no copy of, or a citation it could not
    read), so check the words against the source the footnote names.
  - `attributionDiffers`: where a source's text has the headings of its separate opinions, the
    script places each quotation in the opinion it sits in. This lists a quotation from the
    opinion of the court whose footnote carries a dissent or concurrence parenthetical, and one
    from a separate opinion that neither the sentence nor its footnote attributes to it. Open
    the source at that passage and correct the parenthetical or the sentence. A heading inside a
    quoted block can mislead it, so look before changing anything.
  - `attributionCheck`: the same words appear in the lead opinion and in a separate one (a
    headnote, or one opinion quoting another) under a footnote with a separate-opinion
    parenthetical. Look once; most are fine.
  - `pinTooWide`: a quotation pinned to a range of five pages or more. Replace it with the page
    the script found, or find the page.
  - `noSource`: say in the delivery message which cases could not be checked.
  - `runSources`: how many source texts the run listed and how many were still on disk. If few
    were usable, say so; the check then covered less than it should have.
  'Verbatim' means the quoted words appear, word for word, in the text named in the 'checked
  against' column, which is one of the sources the script could attach to the quotation's footnote
  or sentence by pattern. It does not establish that this is the source the memo attributes the
  words to, or whose words they are within it, so the named source should be read against the
  citation. A footnote that cites two sources, or a case quoting another, is confirmed against
  whichever of them holds the words.
  Where the footnote does not settle which source it means, the script attaches none rather than
  guess, and the quotation is reported under `noSource` or `foundUncited`: a volume, publication
  and page that two kept documents share, unless the footnote's words name one of them; a short
  form whose name matches no single case cited in full, or whose page falls outside that case; a
  filed paper whose title, exhibit, docket entry, caption or date differs from the kept copy's;
  a filed paper whose docket entry or exhibit the script sees, in any spelling or letter case,
  but cannot read whole ('ECF No. forty-five', 'Dkt. No. 21.2', 'ECF Nos. 21 and [22]',
  'Exhibit Thirteen', 'Exhibits A through C'), unless the kept copy states it in the same words;
  a declaration cited without an exhibit when the kept copy is one of its exhibits, or the
  reverse; a note citing no docket entry when the kept copy is an attachment ('ECF No. 21-1');
  a paper filed by a named party ('Alder’s Reply Br. in ...', 'Petitioner’s brief in ...',
  'O’Brien’s brief in ...', 'Harbor, Inc.’s brief in ...') with no copy of its own, which is
  never checked against the opinion; an `Id.` whose uses follow notes of different sources; an
  `Id.` after a note whose own citation names more than one authority (a string cite, 'Compare
  A, with B', 'A (quoting B); see also C'), unless all but one are in 'quoting' or 'citing'
  parentheticals;
  an `Id.` after a note whose only case sits in a parenthetical; a note citing only the decision
  in a kept copy's subsequent history. The later decision in a citation's own subsequent history
  ('aff'd', 'rev'd', 'withdrawn') is never tried for the note's quotation; only the first
  authority, before the history phrase, is, so a quotation the memo gives to the lower court is
  not confirmed from the affirmance.
  An `Id.` follows the note rendered just before it, counting every use of a footnote and no
  marker a reader does not see (in code, including code inside a block quote or a list item, in
  an HTML comment, or escaped). In a part of a note
  that holds a subsequent-history phrase ('aff'd', 'rev'd'), a link belongs to the decision whose
  cite it stands with, so one after the phrase is the later decision's, never the cited case's,
  and a bare address in that part is given to neither.
  A link on a name, title or cite is read as its words, and a bare address the same as a link's,
  so a memo with links gets the same results as one without. An address names the footnote's
  source only in a part of the note with no reporter or journal cite of its own that is not a
  filed paper (a memorandum or a report cited by title), or, in a part with a journal cite no
  kept copy gives, the copy whose whole title the part's words hold; with a shared journal cite
  it only chooses among the copies the words name. Never in the body text, never inside a
  quotation.
  Paraphrases and their pins are not checked by this. Give the counts in the delivery message.
- **Apply any unapplied edits before delivering.** If the summary's `unappliedEdits` is not
  empty (`counts.editsUnapplied` > 0), the checking passes called for changes whose target text
  could not be located. Each entry has `find`, `replace`, `why` and the `reason` it failed. Open
  the saved file, make each change by hand with Edit, then remove the 'Changes not made
  automatically' note from the end of the Limits section. One of them may be the caveat on an
  authority that failed verification, so do not deliver with any outstanding. If any change you
  made adds or removes a citation or a link, recount the links (below) before delivering.
- **Say how many sources are linked (1.6.44).** Read `counts.sourcesLinked`, `counts.sourcesCited`,
  `counts.linksRemoved`, `counts.linksUntied`, `counts.citationsUnlisted`, `counts.linksRelative`
  and `counts.linksHtml` (from the recount's `counts` if you ran one), and give the first two in
  the delivery message ('L of N cited authorities linked'), with the unlisted count if it is not 0. If `links.removed` is not empty, say so first:
  each entry is an address code took out of the memo, with its `reason`: `unheld` (no agent of the
  run reported it) or `other-source` (the link's words name a listed source the run does not hold
  the address for: it holds it for another source, or only because the question gave it). An
  inline link or an HTML tag kept its words; any other form became '[address removed: not from this
  run's sources]'. An HTML comment renders nothing and was taken out. `links.untied` lists links that were kept but that code could not tie to a
  listed source: its words and the citation after them name no listed authority, or leave a doubt
  which one (a short form, Id., ordinary words, a party name two listed cases share, a caption or
  cite or edition that differs from the listed one, an author before it who is not the work's), or
  the run holds its address for no source.
  `links.html` lists links written as an HTML anchor to an address the run holds; each was
  rewritten as a Markdown link and judged like any other (third review of 1.6.44).
  `links.unlinked` entries with `reason` `not-used` give an address the run holds for that source
  that the text did not use (for a confirmed U.S. Reports cite with no other address, its Caselaw
  Access Project page).
  **Do not add, remove or change links in the saved memo by hand.** The 'Links to sources' block
  at the end of Limits is written by code and describes the memo as the workflow left it. Instead,
  in the delivery message, list the `not-used` addresses (and any page you found for a removed
  link with one bounded lookup) for the user to add if they want them, and name any untied link
  whose words it does not match. Unapplied edits (above) are applied as written.
  **Recount after a hand edit that adds or removes a citation or a link (second and third reviews
  of 1.6.44).** Run
  `python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/recount_links.py" "<output-file>" "<working dir>/<Title>.md" --edited`.
  It starts `recount_links.mjs` with Node.js. Exit status 4 means this machine has no `node`: the
  recount did not run, and nothing else in the run is affected. Deliver the memo as for exit status
  2 below (the line under the block), and tell the user once that the links were not recounted
  after the edit because Node.js is not installed, and that installing it from https://nodejs.org
  lets the recount run next time.
  `--edited` says the memo is this run's memo changed by hand; without it, a memo whose text
  before the block differs from the memo the run saved is refused, and so is one whose text after
  the block adds to the counts or holds a link the check takes out. It runs the workflow's own link check on the
  saved memo, with the authorities and addresses the run held (from the output file), and prints
  JSON; it writes nothing. Everything after the block (a section you added, the footer) is checked
  and counted as memo text. Replace the memo's `oldBlock` with `block` using Edit, and use its
  `counts` in the delivery message. `oldBlock` is the block the saved memo carries now (the run's,
  or one an earlier recount wrote). If `bodyChanged` is true, the check also changed the memo's
  text (a link the run does not hold was taken out, or a character that could start a link was
  escaped): save the JSON's `memo` field as the memo with Write instead, and say what changed.
  After a hand edit the new block does not list what the run's own check took out (that list
  described the memo before the edit); it says how many there were. The block ends with a line
  'Link check reference: …' that ties it to this run: leave that line in place, since a recount
  looks for the run's block word for word, that line included, or, with `--edited`, for a block
  that ends with that line. A memo already recounted with `--edited` can be recounted again with
  `--edited` after further edits. The block runs from '**Links to sources.**' to that line and
  holds only lines the recount writes itself (sixth review): put nothing of your own between them.
  A line there that the recount would not write (a section, a sentence added to the block's first
  paragraph, a row added to one of its lists) is refused with exit status 3 and named in the
  message, never deleted. A row is checked against this run, not only by its form (seventh
  review): a 'Not linked' row must be word for word the row one of the run's authorities would get,
  and an address row must hold, as the block writes it, an address the run holds (in the list of
  addresses taken out as not the run's, one it does not hold); the words after an address row are
  not compared; move it above '**Links to sources.**' or after the reference line and
  recount again. Without `--edited`, any change to the memo's text before the block or to the
  block is refused, and so is text after the block that adds a citation or link the block would
  count, or that the check would change, for a memo from plugin 1.6.44 too (sixth review); text
  after the block that adds neither (a footer) is accepted. Exit status 3 means the memo is not
  this run's (another memo, its block changed, a changed memo without `--edited`, or a changed
  memo from a run that wrote no block, with or without `--edited`), or that its block holds a line
  the recount does not write: find the right memo or move the line, never force it through. If it exits with status 2 (an output file from before
  this change), add a line under the block: 'The counts in this block predate a change made by
  hand after the workflow ran.' Exit status 2 also means the output file is from plugin 1.6.44 or
  earlier (it records no check reference) and `--edited` was given: deliver the memo with that
  same line. Never deliver a memo whose block describes text that is no longer there.
  What code checks: it reads the memo as a GitHub-flavored Markdown renderer does (Pandoc's GFM
  reader was used to test it), and every decision comes from that one reading: inline links;
  reference-style links, judged and counted by each use a reader clicks (a definition nothing uses
  renders nothing and is not counted, and lines that only look like a definition inside a
  paragraph are prose and kept as written), with definitions in block quotes and list items too;
  autolinks of any scheme; bare `http(s)://`, `www.` and `scheme://` addresses as GFM ends them,
  each then cut to what an address holds (a run of two or more hyphens ends it only when nothing
  but letters, or nothing, and closing punctuation follow, as in Find a Cite, an apostrophe
  between two letters counting as a letter ('don't'); such an end is uncertain, so nothing is
  linked there and the words after the run stay; and an address ends before '[^', a footnote
  marker's start);
  bare email addresses (made inert, never listed); and HTML tags, whose destination is the `href`
  attribute alone, decoded once. Code spans (including one that begins on an earlier line), fenced
  and indented code blocks, and an unclosed fence are code, left as written. An ATX heading holds
  no definition; a line with no '|' ends a table. A relative destination (a path, or a schemeless
  `example.org/page` or `www.` destination, which a browser reads as a path) becomes its words and
  is counted in `linksRelative`. An image is never counted as linking its source. What renders
  nothing earns nothing and counts nothing: a footnote no rendered text refers to, a table cell
  beyond the header's width, an HTML comment (taken out). A footnote the body refers to counts
  wherever its definition stands. Every kept link is rewritten in one form, an inline Markdown
  link: reference-style links, autolinks and bare addresses (on their host name) and HTML anchors
  to a held address all become one. A link is credited to an authority only when it is positively
  established (third review): its words, read without emphasis and signals, equal in full a listed
  authority's caption, a party name that is its short form, its title, or its citation (words that
  contain one or are contained in one name nothing), the citation counted with them starts
  directly after the link with nothing but a comma or space between, and the run holds the address
  for that authority. An author written before a link to a work cited by title ('Robin Hart,'
  then a link on '*The Law of Tides*'; 'Hart's'; 'See R. Hart,') must be one of that work's listed authors
  (same surname, and the same first initial when one is given); a named author who is not, or
  any author before a work listed with none, withholds credit whatever the date says, and words
  there that do not read as names ('As Robin Hart explains,') count only if they are the work's
  author's words exactly (seventh review). A year read from the citation dates the work only from
  the citation's own date parenthetical: a year alone, or a court, edition, month, supplement or
  publisher with a year (sixth review); a parenthetical that explains ('discussing the flood of
  2001', 'noting', 'citing', or any other lowercase word of two or more letters that is not date,
  edition or format matter, such as 'pre-2001 law', seventh review) does not date it, and its year
  can only withhold credit, never earn it. A statute keys on its whole section, subsections
  included. Editions are read inside or outside parentheses, each in full (seventh review): a
  number or ordinal before 'ed.', 'edn.' or 'edition' ('2nd ed.', 'Second Edition' are '2d ed.')
  is that edition, 'rev. ed.' the revised one; editors' names before 'ed.,' and format words
  (paperback, hardcover, reprint, Kindle, e-book) are not an edition, so '(paperback ed. 2001)'
  fits a work that states no edition; any other edition ('Student ed.', 'First American ed.',
  '2d ed. rev.') is stated but not read and fits only a listed work that gives it in the same
  words, never a numbered edition or a work that states none. Two records that differ only by
  edition are two works. Anything doubtful is kept untied. When the words give a cite the
  address's own source lacks, or name a listed source the address is not held for, the link is
  taken out (`other-source`). Last, a pass that does not depend on that reading: outside code, and
  outside the kept links' own brackets and addresses, every ']' before '(', '[' or ':' (a ']:' only
  where its '[' starts a line, and not a footnote's), '<' before a letter, '/', '!' or '?', the ':'
  of 'scheme://', the '.' of 'www.' and an '@' inside an email address is escaped with a
  backslash, in headings, tables and footnotes alike. Nothing is deleted. It does not establish
  that a kept page is the right one. The same reading of what renders as a link guards
  Finalize's edits (sixth review): an edit that would leave a rendered link off the page (a
  definition run into a paragraph or indented into code, a link put in backticks or a comment) or
  change any part of its address, a fragment such as `#page=5` or a final slash included, is
  refused and reported in `unappliedEdits`, as is one where that reading and a plain reading of
  the Markdown disagree. An HTML anchor's visible words are part of its link (seventh review). A
  pin inside a link's words may be corrected while its address stays the same ('411 F.3d 40, 44'
  to '45', 'at 44' to 'at 45'); a change to the volume, reporter or first page is still refused.
  The guard also compares the references to footnotes that hold a link (seventh review): an edit
  may not add or remove a reference to such a note, re-point one outside the passage it replaces,
  or leave a marker on a different sentence. A sentence moved together with its marker is
  allowed; the edit counts as a move only when each marker's sentence is at least half alike (in
  shared words) to the sentence the same note's marker stood after, more like it than like any
  other note's sentence, and no less like it than like any nearby sentence. When the guard cannot
  tell a move from a swap it refuses. Cutting trailing punctuation and unmatched ')' from an address takes time in
  proportion to the address, so a long run of closers does not slow the check (seventh review).
- **Say how Finalize ran** in `Production details`: the Finalize model, and whether the
  session-model call-in ran, was not needed, or failed (`finalize.callIn`). If it reads `failed`
  or `skipped (budget)` while `finalize.callInAuthorities` is not empty, the cheaper model made
  the changes for those authorities: re-read the memo's treatment of each one yourself before
  delivering, and say so.
- **Links (required, per the author; 2026-08-29 for web sources, every source since 1.6.44):**
  every source the memo cites is linked where it is first cited in full, with one inline Markdown
  link on the case name, or on the title of anything that is not a case, or on the section cite
  of a statute or rule: `[*Alpha v. Beta*](https://…), 12 U.S. 34, 36 (1990).` Short forms,
  `Id.` and `supra` are not linked; the Table of Authorities row is. No bare addresses, no
  addresses in angle brackets, no link in a heading or in the Topic/Date/By block, and never an
  outlet-name-only attribution like "(Politico)". The address comes from the run's data only (a
  finding's URL line, a checker's lookup, the address a rescue or fill agent reports), never from
  memory and never built, except the Caselaw Access Project page of a U.S. Reports cite. The
  workflow's LINKS rule enforces this in the prompts that write the memo, and code takes out any
  address the run does not hold; hold hand-written edits, rescue passes and any ad-hoc
  (non-workflow) research memos to the same rule, and instruct any rescue/fill agents to return
  the URL for every source they cite (a claim with no URL is unverified).
- **The title (1.6.44, T20).** The memo's first line is a level-one heading naming its subject
  in a few words ('# Venue for Claims Against Federal Officers'), never the bare word
  'Memorandum', and it carries no link; the Draft is told so. Use that heading for `<Title>` in
  the saved file's name.
- **Research memo header & production footer (required, per the author — global rule in
  ~/.claude/CLAUDE.md):** the memo opens directly under the title with the structured
  header block (`Topic:` / `Date:` / `By:`); the `Production details:` block goes at the
  **very end of the file** (after all appendices, incl. "Limits of this research", set
  off by a `---` rule) — never up top. `Date` is the local date/time the memo was
  delivered/written; `By` is `Claude-<orchestrating session model>` (exact id);
  `Production details` names the skill, the workflow-agent model(s) actually used (read
  from the run's per-agent progress entries — don't assume), the wall-clock duration, the
  reads (`counts.read` opened of `counts.readTarget` planned, with `counts.readsReplacement`
  replacements), and **the measured cost**: run
  `python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/run_usage.py" "<transcript dir>"`
  on the transcript directory the Workflow launch result named and copy its `footer:` line
  (input-equivalent tokens, agents, turns, and output and input by model), then
  `spend.outputTokens` against `spend.softCap` (what the budget guard saw). The script counts
  each response once (a response is logged on one line per content block, each repeating its
  usage; a per-line sum doubled the figures in the first memo that reported one, 2026-11-16).
  If you also give the completion notification's `subagent_tokens`, label it as the sum of the
  agents' peak contexts (cite-check checked this on two runs), not output tokens and not a
  cost. Orchestrator overhead is in none of these. If rescue/fill passes ran after the
  workflow, add their agent counts and note the duration covers the workflow run only. These
  figures are how the read budget gets calibrated, so do not skip them.
- **Say which settings were in force** (`settingsLine` in the result). When it is not empty, copy
  it as one line into `Production details`, exactly as given; with no settings, or all at their
  defaults, it is empty and there is no line. It names house notes only as given: never quote
  the house notes in the memo, the production details or the delivery message. If
  `excludedSourceLinks` is not empty, the memo's own text still links a host the settings
  exclude (the 'Links to sources' block never does: its rows give such an address in words).
  For each entry, by Edit in the body of the saved memo, never in the block: replace the link
  `[words](https://…)` with its words alone, keeping the citation after it, or with a link to
  another address the run holds for the same authority. Then run the link recount
  (`recount_links.py ... --edited`) as for any hand edit and save what it returns; it rewrites the
  block. The authority stays cited; nothing is left out because of the setting. An entry whose
  `kind` is `mention` (no `url`) is the host's name written bare in the text: put it in inline
  code (between backticks) by Edit, or take it out, then recount the same way. In the header and
  `Production details`, `save_memo.py` puts each excluded host in inline code itself.
- **Report the search queries when they matter** (`searchQueries` in the result). If
  `counts.searchQueriesFlagged` is above zero, quote each flagged query in the delivery message
  and say which figure in the memo, if any, rests on sources it returned; do not present that
  figure without the caveat. If the memo's answer turns on a number, a frequency or a "most
  courts" count, give the queries behind it (or offer them) even when none is flagged, and say if
  no vector was an other-side lane. Otherwise one line is enough: the queries are in the result
  and can be listed on request.
- **Say what the follow-up built on** (`priorMemo` in the result, present only when the run was
  given an earlier memo): in the delivery message, name the earlier memo and say that the new memo
  builds on it, how many of its authorities were read again in full this run
  (`priorMemo.authoritiesReadOpened` of `priorMemo.authoritiesListed`), and that the rest it cites
  were checked like any other citation. In `Production details`, one line: the earlier memo's path
  and the first 12 characters of `priorMemo.sha256`, read as earlier work and not changed. Check
  that the memo's paragraph saying what it takes from the earlier memo is there; add it by Edit if
  it is missing. Never edit, move or save over the earlier memo, never cite it as an authority, and
  never pass it to the quotation check as a source (`--sources` reads only PDF and text files, so a
  Markdown memo in that folder is not read). If `priorMemo.citedEntriesDropped` is not zero, the
  Draft listed the earlier memo as an authority and the entry was dropped: look for a citation of
  the earlier memo in the saved memo and change it to the sources themselves.
- **Say what happened to the sources the question named** (`mustRead` in the result), first in
  the delivery message when any was not opened: name each one that was not read and why. Do not
  deliver a memo about a document the run could not read without either reading it yourself (one
  bounded agent per document, same access discipline as a rescue pass) or asking.
- **Say what later history was read** (`laterHistory` in the result): for each entry, the
  authority, the later order and what it did. If `counts.historyReportedUnread` is not zero, a
  checker reported later history nobody could open: name it first among the limits, and open
  it yourself (one CourtListener or court-site lookup) before delivering if the memo's
  conclusion depends on that authority.
- **Say how the named and cited sources were read, not only whether.** `mustRead[].basis` and
  `counts.mustReadInFull` say which named sources were read in full; `counts.citedReadPartial`
  and `counts.citedReadAnalysisOnly` say how many cited authorities were read in part or known
  only through an analysis tool. Give those numbers beside the read-in-full count; never fold
  them into it.
- **Say how much of what the memo cites was read**, in the delivery message and in
  `Production details`: `counts.citedReadInFull` of `counts.citedTotal` cited authorities were
  opened by an agent this run. Keep this apart from two other numbers people run together with
  it: the reads planned before drafting (`counts.read` of `counts.readTarget`), and any budget
  cut (`degradation`). A run that read 7 sources and cited 44 did not run out of budget after
  seven reads; say which limit was which. If `readCited` ran, also give
  `counts.citedReadsOpened` of `counts.citedReadsAttempted`, and name every authority counted in
  `counts.citedReadsNotSupporting`: the memo was changed for each one, so re-read its treatment of
  them before delivering. If the pass was off and most of the memo's authorities are unread,
  offer it as the follow-up.
- Surface the **verification counts** ("N authorities verified, M unverified") so they know how
  much to trust it, and point to the memo's **"Limits of this research"** appendix (which now
  discloses each authority's verification basis: direct-full-text / authoritative-reproduction /
  secondary-corroboration / citation-only).
- The result also carries **`skeleton`** — the citation-tagged analytical outline the draft was
  written from (each load-bearing claim tagged to its finding, holes marked GAP). Don't present it
  by default; offer it if the user wants to audit the reasoning, and use it yourself when editing
  the memo by hand (a claim with no skeleton line needs an authority or a hedge before it grows).
- The Markdown file is always saved (step above). Offer the other formats: **Word** via the
  bundled converter —
  `python3 "${CLAUDE_PLUGIN_ROOT}/skills/legal-research/md2docx.py" memo.md memo.docx --title-file "<scratch>/memo-title.txt"`,
  the title written to that file with the Write tool first (since
  1.6.44 its links are real Word hyperlinks, reference-style links, autolinks and bare addresses
  included; a link to anything but an http or https address is written as its words, an HTML
  anchor as its words and an image as its alt text; each line of a fenced or indented code block,
  in a list item or quotation too, is printed as written in Consolas, nothing in it read as
  Markdown, its blank lines and trailing spaces kept, and a fence indented four spaces or more is
  a line of the block, not its end (seventh review)); or Google Drive via the connector. If the user asked for .docx up front, just produce it.
- Offer a follow-up pass on any weak/unverified point, or an output-style switch.

## Claim calibration (v7)
Cite-verification and claim-calibration catch disjoint error classes: verification catches false
statements about sources; calibration catches true findings assembled into unsupported
generalizations. The pipeline now enforces both — the Draft prompt carries a claim-strength gate
(frequency/priority/finality words like "first", "only", "overwhelmingly", "erased" require a
search designed to support them, else sample-scoped language), readers tag each source's posture
(including arguendo and nonprecedential dispositions) and bearing (process-only / assumes the
premise / adjacent doctrine), historical runs get selection-bias, boundary-date, and
harm/exclusion checks, and deep runs add a dedicated adversarial calibration pass on the draft.
A further rule (1.6.46): a figure, range, share or "most courts" count that no single source
states, built from whatever the searches returned, describes what was searched for, not what
exists; the draft says how the instances were found and how many there are, and does not call
it a rate, a percentile or a majority unless a source that did the counting says so.
Two further rules ride in the same brief (added 2026-11-03): repetitions of the same underlying
evidence are not independent corroboration and a head count is not a confidence level (confidence
is assessed from authority, verification basis, independent contributions, contrary evidence and
coverage); and for each material contested issue the counter-position is stated at full strength,
as its proponent would put it, never as the conclusion re-hedged. Finalize then runs a
**consistency audit** across sections — Brief Answer, Discussion, Conclusion and Limits must tell
one story, and the summary sections are fixed to match the Discussion and the cite-check results,
never the reverse.
A third error class sits between them: a **central-source omission** — a true "we didn't find it"
mistaken for "it isn't there." The direct-answer coverage cell and the omission audit (above) guard
this: an absence claim about a FIELD requires a search designed to find the thing (specialist title
terms + both-directions citation-chase), not the observation that adjacent abstracts stayed silent.
When editing or extending a memo BY HAND, hold your own prose to the same gate — and before writing
"no scholarship directly addresses X," run the phenomenon-named search yourself.

## Guardrails
- **No hallucinated law.** Every authority the memo cites goes to a cite-check, and the Table of
  Authorities says what each one got. That is not the same as "every cite was independently
  confirmed": an authority a checker could not confirm stays only with an explicit caveat, one
  the budget left unchecked is tagged as such, and a source a reader opened this run is checked
  for citation form and treatment but its quote is not re-read (its basis is reported as a
  reproduction resting on the research read). In deep mode the load-bearing authorities also face
  the refutation panel. Preserve that discipline; never add cites from memory when relaying or
  editing.
- **Open-web only.** Coverage is narrower than Westlaw/Lexis and treatment flags
  (KeyCite/Shepard's) are approximated, not authoritative. Always convey this caveat.
- **Opinions, articles and dockets that postdate the model's training data are real.** A 2025 or
  2026 decision nobody recognizes is not a hallucination signal; the fetched record is.
- **Say which tier each authority got.** When editing a memo by hand, keep the Validation labels
  in the Table of Authorities and never let an unlabeled list read as "all verified".
- **Not legal advice.** This is research support; final cite-checking and Bluebooking remain the
  user's responsibility. Recommend a paid-database pass before anything is filed or published.

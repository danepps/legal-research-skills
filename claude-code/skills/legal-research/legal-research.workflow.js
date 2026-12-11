export const meta = {
  name: 'legal-research',
  description: 'Retrieval-pipeline legal research: broad cheap search, dedup, read-once, draft, gap-fill, verify cited authorities, finalize',
  phases: [
    { title: 'Scope', detail: 'frame issues, jurisdiction, search vectors' },
    { title: 'Survey', detail: 'broad search-only sweep (+ Zotero library); collect candidates, fetch nothing' },
    { title: 'Read', detail: 'dedup, triage, then fully read each chosen source once' },
    { title: 'Draft', detail: 'synthesize a memo from the findings' },
    { title: 'Verify', detail: 'confirm only the authorities actually cited' },
    { title: 'Finalize', detail: 'apply corrections as edits, flag unverified, add appendices' },
  ],
}

// ---- args (passed from the skill) -------------------------------------------
// args = { skillsDir: '<plugin root>/skills', question, mode: 'caselaw'|'scholarship'|'both', outputStyle: 'academic'|'practitioner',
//          jurisdiction, asOfDate, notes, deep:boolean, projectDir:string,
//          finalizeModel:string (optional; unset = the session model), escalate:boolean (default true),
//          runTag:string (optional), scratchDir:string (optional; the folder for agents' temporary files, default /tmp),
//          mainModel:string (optional; the model for the stages that otherwise inherit the session model),
//          readCited:'loadBearing'|'all' (optional; unset or false = off. After the draft, open and read
//          the authorities it cites that no reader opened: the ones it rests on, or every one) }
// The arguments are checked before any agent starts (1.6.11, 2026-11-23). Arguments that
// arrived as a string that does not parse used to be replaced with none, and the whole pipeline
// then ran on the placeholder question below. The proofread workflow failed live that way on
// the same day. Now the script stops here and says what is wrong.
let A = args
if (typeof A === 'string') {
  try { A = JSON.parse(A) } catch (e) {
    throw new Error(`legal-research workflow: the arguments arrived as a string that is not valid JSON (${e.message}). No agent was started. Launch the workflow again with args as a JSON object, not a string.`)
  }
}
const argProblems = []
if (!A || typeof A !== 'object' || Array.isArray(A)) argProblems.push('args is missing or is not an object')
else {
  if (typeof A.question !== 'string' || !A.question.trim()) argProblems.push('question (the legal question to research) is missing')
  if (A.mode != null && !['caselaw', 'scholarship', 'both'].includes(String(A.mode).toLowerCase())) argProblems.push('mode must be caselaw, scholarship or both')
  if (A.outputStyle != null && !['academic', 'practitioner'].includes(String(A.outputStyle).toLowerCase())) argProblems.push('outputStyle must be academic or practitioner')
  for (const k of ['jurisdiction', 'asOfDate', 'notes', 'projectDir', 'skillsDir', 'finalizeModel', 'mainModel']) if (A[k] != null && typeof A[k] !== 'string') argProblems.push(`${k} must be a string`)
  if (A.readCited != null && ![false, true, 'false', 'true', 'off', 'loadBearing', 'all'].includes(A.readCited)) argProblems.push('readCited must be "loadBearing", "all" or false')
}
if (A && typeof A === 'object' && !Array.isArray(A) && A.scratchDir != null && (typeof A.scratchDir !== 'string' || !/^\/+[^/]/.test(A.scratchDir.trim()) || /["`$\\\n\r]/.test(A.scratchDir))) argProblems.push('scratchDir must be the absolute path of a folder, with no double quote, backtick, dollar sign, backslash or line break')
if (argProblems.length) throw new Error(`legal-research workflow: unusable arguments (${argProblems.join('; ')}). No agent was started. Launch the workflow again with args as a JSON object, as in SKILL.md step 4.`)
const QUESTION = A.question
const MODE = (A.mode || 'both').toLowerCase()
const OUTPUT = (A.outputStyle || (MODE === 'caselaw' ? 'practitioner' : 'academic')).toLowerCase()
const JURISDICTION = A.jurisdiction || 'not specified — infer the most relevant U.S. jurisdiction(s)'
const AS_OF = A.asOfDate || 'today'
const NOTES = A.notes || ''
// On only for true (or the string 'true'): the string 'false' is truthy and used to turn deep mode on (1.6.11).
const DEEP = A.deep === true || A.deep === 'true' // opt-in heavier mode: more vectors, more reads, adversarial verify
// Read what the draft cites (1.6.27). Off unless asked for. 'loadBearing' reads, after
// the draft, each authority the draft marks load-bearing that no reader opened; 'all' reads every
// cited authority no reader opened. true means 'loadBearing'. Why: a 2026-11 lean run cited 44
// authorities and had read 7, so most of its citations rested on a search result's description.
const READ_CITED = A.readCited === 'all' ? 'all' : (A.readCited === true || A.readCited === 'true' || A.readCited === 'loadBearing') ? 'loadBearing' : 'off'
const PROJECT_DIR = A.projectDir || '' // the user's working directory — enables the local-corpus sweep
// Run tag for scratch filenames (CLAUDE-07): cite-check chunks and refutation voters run
// concurrently and share /tmp, so every source dump needs a path unique to this run AND to the
// authority/voter writing it. Date.now()/Math.random() are unavailable in workflow scripts (they
// break resume), so the tag is a deterministic hash of the run's inputs; args.runTag overrides.
const RUN_TAG = (() => {
  const given = String(A.runTag || '').replace(/[^A-Za-z0-9_-]/g, '')
  if (given) return given.slice(0, 24)
  let h = 5381
  const s = `${QUESTION}|${MODE}|${AS_OF}|${NOTES}`
  for (let i = 0; i < s.length; i++) h = ((h * 33) ^ s.charCodeAt(i)) >>> 0
  return h.toString(36)
})()
// Where the agents' temporary files go (1.6.16). /tmp unless args.scratchDir names another folder:
// a host that confines a run to its own folder (the Dubitante app) passes one inside it, because
// such a run cannot write /tmp. The folder must exist. A path with a space or another character
// the shell would split on is written inside double quotes, so the same text works in a command
// and in the Read tool's file_path once the quotes are dropped.
const SCRATCH_DIR = String(A.scratchDir || '').trim().replace(/\/+$/, '') || '/tmp'
const SCRATCH_Q = /^[A-Za-z0-9_.\/@%+=:,-]+$/.test(SCRATCH_DIR) ? '' : '"'
const scratch = (slot, suffix = '') => `${SCRATCH_Q}${SCRATCH_DIR}/lr-${RUN_TAG}-${slot}${suffix}${SCRATCH_Q}`
// A short stable slot name for an agent that has no index of its own (a reader, a survey vector).
const slotOf = (kind, text) => {
  let h = 5381
  const t = String(text || '')
  for (let i = 0; i < t.length; i++) h = ((h * 33) ^ t.charCodeAt(i)) >>> 0
  return `${kind}-${h.toString(36)}`
}
// Every agent that can save a file gets this. Only the cite-checkers and the refutation voters
// used to be given a path; the readers, the scouts and the gap-fill agents were given none and
// made one up (/tmp/<case>.txt, /tmp/o.json), which two agents can collide on and which a
// confined run refuses: on 2026-11-26 such a run verified 11 authorities where an unconfined
// one verified 19.
const tempFiles = (slot) => `TEMPORARY FILES: every file you save (a downloaded page or PDF, extracted text, a script's
output) gets a name that starts with
  ${scratch(slot, '-')}
(for example ${scratch(slot, '-page.html')}), unless these instructions give its exact path. Write
nowhere else: not another name in /tmp, not the working directory, not the home folder. Other
agents are running at the same time, and some hosts refuse a write anywhere else. Do not cd to
another folder.${SCRATCH_Q ? '\nThe folder\'s path has a space or another special character in it: keep the double quotes around it in every shell command.' : ''}`

const DO_CASES = MODE === 'caselaw' || MODE === 'both'
const DO_SCHOLARSHIP = MODE === 'scholarship' || MODE === 'both'

// Lean by default; widens if the user opts into deep mode or sets a token budget. A budget only
// ever widens: until 1.6.26 it REPLACED deep mode's numbers, so deep:true with a "+1000k" budget
// got 4 vectors and 8 reads where deep alone got 6 and 16. The budget divisors are unchanged and
// are not calibrated: budget.total is metered in output tokens, and nothing has measured how many
// output tokens a vector or a read costs in this workflow.
const VECTOR_CAP = Math.max(DEEP ? 6 : 4,
  budget.total ? Math.min(7, Math.max(4, Math.floor(budget.total / 250_000))) : 0)
const CANDIDATES_PER_VECTOR = 10 // hits per survey agent — search-only is near-free, keep recall wide in lean mode too
// READ_CAP (how many sources to read in full), REFILL_CAP and LEADS_CAP are set after Scope,
// because the read count scales with the number of issues Scope declares.
const GAPFILL_CAP = 3 // targeted post-draft retrievals if the draft flags missing authorities
const VERIFY_CHUNK = 8 // authorities per cite-check agent — small chunks keep attention fresh
const REFUTE_CAP = 8 // deep mode: max load-bearing authorities that get the 3-vote refutation pass
const BASIS_RANK_EARLY = { 'full-text': 2, 'partial': 1, 'analysis-tool': 0 }
const MUST_READ_CAP = 15 // most sources named in the question that are read whatever triage ranks
const READ_CITED_CAP = 40 // args.readCited: most cited authorities read after the draft in one run

// Graceful degradation, ALWAYS armed. Two ceilings can bind: a user "+500k"-style budget (the
// harness makes agent() THROW once that pool is dry, which would kill the run mid-pipeline with
// the spend sunk) and, when no user budget is set, a hardwired SOFT_CAP so a runaway run degrades
// instead of spiraling (the v2 failure mode). Check remaining tokens at each phase boundary and
// drop luxuries in order — trim reads, skip gap-fill, shrink verify to load-bearing cites —
// always reserving enough for Draft + Finalize so a tight run still returns a complete (just
// more-flagged) memo.
const RESERVE_DRAFT = 60_000
const RESERVE_FINALIZE = 40_000
const PER_READ = 12_000 // rough output-token cost of one full read
// let, not const: historical multi-era questions get a bump after Scope classifies them — the
// July 2026 pre-1960 run showed the lean cap starving 3 of 5 declared eras of any full read.
// Deep cap raised 600k -> 1M (2026-07-15): a deep historical run bound mid-ladder and left 35 of
// 43 citations unchecked, forcing manual rescue passes. Cite-check is the stage that must finish.
// Lean cap raised 250k -> 400k (1.6.26) with the read count: 12 reads plus up to 12 replacements
// for reads that do not open, at the 12k planning figure, is 288k before the Draft and Finalize
// reserves. The one lean run whose output was totaled (2026-07-02, 8 reads) spent 74.5k, so this
// is a runaway guard, not a forecast. Neither cap measures what a run costs: input tokens dominate,
// and budget.spent() counts output only (run_usage.py measures the rest from the transcripts).
let SOFT_CAP = DEEP ? 1_000_000 : 400_000 // output tokens; governs only when no user budget is set
// budget.spent() is turn-global (the main loop and every workflow this turn), so the soft cap is
// measured from where THIS run started. Without the baseline, tokens spent earlier in the turn
// (pre-flight, an earlier attempt, another workflow) came out of this run's cap: with 200k already
// spent, a lean run trimmed its reads from 8 to 3 (2026-11-15 review). The proofread and
// cite-check workflows already baselined.
const SPENT0 = budget.spent()
const remainingTokens = () =>
  budget.total ? budget.remaining() : Math.max(0, SOFT_CAP - (budget.spent() - SPENT0))
const tight = (need) => remainingTokens() < need

// Lever 3 — model map:
// - Scope and Draft (and the deep calibration pass) carry NO model override: they inherit the
//   session model (Fable when Fable is on). Scope's leverage-per-token is the highest in the
//   pipeline (its vectors steer everything downstream) and Draft is the analytical synthesis.
// - Finalize inherits the session model too UNLESS the skill passes args.finalizeModel. Nothing
//   is hard-coded here, so a session run entirely on Sonnet or Opus stays on that model; the
//   skill passes a cheaper model only when the session model sits above it (2026-11-16: 'opus'
//   on a Fable session, where Fable use is capped). That became safe when Finalize stopped
//   re-emitting the memo: every post-Draft pass now returns find-and-replace edits and this
//   script applies them, so a cheaper model can no longer launder the Draft's prose (see
//   applyEdits below).
// - With finalizeModel set, the changes that alter what the memo can CLAIM are not left to the
//   cheaper model: a load-bearing authority that failed verification or drew negative treatment,
//   a minority objection, and the weaving-in of gap-fill authorities go to one call on the
//   session model first (the "call-in", label finalize:revise), which also returns edits. It
//   runs only when the cite-check results contain such an item; args.escalate:false turns it off.
// - Sonnet does the accuracy-critical mid-volume work: triage (decides what gets read), the full
//   reads (a misread here becomes a confident wrong proposition in the draft, and lean verify
//   won't re-open the source to catch it), and cite-verification.
// - Haiku is confined to the one stage where a weak read can't corrupt the memo: the search-only
//   survey, whose output is candidate lists that Sonnet triage re-judges anyway.
const SCOUT_MODEL = 'haiku'   // survey: search-snippet harvesting only
const READ_MODEL = 'sonnet'   // triage, full reads, gap-fill reads
const VERIFY_MODEL = 'sonnet' // cite-checking
// Finalize's clerical pass and the edit-repair round. '' = no override (the session model).
const FINALIZE_MODEL = String(A.finalizeModel || '').trim().replace(/[^A-Za-z0-9._-]/g, '')
// args.mainModel (1.6.27): run the stages that otherwise inherit the session model (Scope, Draft,
// deep calibration, the call-in, and Finalize when finalizeModel is not set) on a named model
// instead, for a session whose user wants the whole run on another model. Unset, nothing changes.
const MAIN_MODEL = String(A.mainModel || '').trim().replace(/[^A-Za-z0-9._-]/g, '')
const withMainModel = (opts) => (MAIN_MODEL ? { ...opts, model: MAIN_MODEL } : opts)
const withFinalizeModel = (opts) => (FINALIZE_MODEL ? { ...opts, model: FINALIZE_MODEL } : withMainModel(opts))
const ESCALATE = A.escalate !== false && A.escalate !== 'false'

const SOURCES = `Opinions, articles and dockets that POSTDATE your training data are real — a 2025 or 2026
decision you do not recognize is not a hallucination signal; the fetched record is, your recall is not.
FREE / OPEN-WEB LEGAL SOURCES ONLY (no Westlaw/Lexis):
- Case law: CourtListener, Justia, Google Scholar case law, Cornell LII, Caselaw Access Project,
  official court sites (supremecourt.gov, the U.S. Courts of Appeals, state high courts).
- Scholarship: SSRN, Google Scholar, law-school digital-commons repositories, HeinOnline open
  content, journal websites, authors' faculty pages.
- Prefer HTML versions over raw PDFs (CourtListener's HTML opinion view, LII, SSRN abstract
  pages) — PDFs are slow to fetch and bloat context.
- KNOWN FETCH BLOCKS + OFFICIAL-TEXT MIRRORS (field-tested): Justia returns HTTP 403 to WebFetch,
  and CourtListener opinion pages sometimes do too. For OFFICIAL reporter text with star
  pagination, go straight to:
  * Harvard Caselaw Access Project static HTML — https://static.case.law/us/<vol>/html/<first-page>-01.html
    (pad first page to 4 digits, e.g. us/3/html/0386-01.html; other reporters by slug, e.g. /ny/,
    /f2d/). Best single source for verbatim quotes and pincites.
  * Library of Congress U.S. Reports page scans — tile.loc.gov usrep PDFs (route through the
    capped fetcher script, never raw WebFetch). Authoritative for reading pincites off the page.
  * FindLaw (caselaw.findlaw.com/us-supreme-court/<vol>/<page>.html) and Cornell LII as HTML
    fallbacks (their star-pagination markers are occasionally off — prefer CAP/LOC for pincites).
- SSRN download pages and journal sites are often paywalled or fetch-blocked. Law-review articles
  usually also live on a school's digital-commons repository or the author's faculty page — prefer
  those copies.
TOOLS: use WebSearch and WebFetch. If not already callable, first run
ToolSearch with query "select:WebSearch,WebFetch", then use them.`

// Bundled helper scripts (run via the Bash tool). SKILL.md passes
// skillsDir = "${CLAUDE_PLUGIN_ROOT}/skills", which Claude Code expands to the plugin's
// install directory before the call. The fallback is the plain ~/.claude/skills layout;
// $HOME (not ~) because every use below lands inside shell double quotes in an agent
// prompt, where $HOME expands but ~ does not.
const SKILLS = A.skillsDir || '$HOME/.claude/skills'
const CHECK_CITE = `${SKILLS}/legal-research/check_cite.py`
const FETCH_PAGE = `${SKILLS}/legal-research/fetch_page.py`
const CL_TOOLS = `${SKILLS}/legal-research/cl_case_tools.py`
const PROBE = `${SKILLS}/legal-research/probe_sources.py`
// Deterministic quote verifier (lives in the sibling cite-check skill, shipped in the same plugin).
const VERIFY_QUOTES = `${SKILLS}/cite-check/scripts/verify_quotes.py`

const BLUEBOOK = `CITATION FORMAT (Bluebook, lightweight):
- Cases: *Brown v. Bd. of Educ.*, 347 U.S. 483, 495 (1954); add the deciding court for
  non-SCOTUS cases, e.g. (9th Cir. 2018), (S.D.N.Y. 2020).
- Articles: Author, *Title*, Vol. Journal Abbrev. FirstPage, Pincite (Year).
- Always give a pinpoint cite for any specific proposition or quotation.`
// The link rule (1.6.44, T22) goes only to the passes that write the memo's text: the Draft, the
// call-in when it weaves in gap-fill finds, and Finalize. A reading agent writes no memo text; it
// gets READ_CITE instead, so the citation it returns (which code matches, keys and hands to the
// quotation check) carries no link, and its address goes in its url field.
const LINKS = `- LINKS (required, per the author): link every source where you first cite it in full. The form
  is one inline Markdown link on the case name, or on the title of anything that is not a case,
  or on the section cite of a statute or rule:
    [*Brown v. Bd. of Educ.*](https://…), 347 U.S. 483, 495 (1954).
    Author, [*Title*](https://…), 12 Example L. Rev. 100, 104 (1990).
  The address is the one on that source's URL line in the material you were given, copied
  character for character. Never write an address from memory, never build one, never change
  one. A source with no URL line, or whose URL line is not an http or https address, is cited
  without a link: a script lists the unlinked sources afterward, so do not mention it yourself.
  Link a source once in the text: not Id., not supra, not a short form, not a later full cite.
  Put no bare address in the memo, no address in angle brackets, no title inside a link's
  parentheses, and no link in a heading or in a To/Date/Re block. Keep the citation's closing
  period outside the link. A news story, blog post, report or other web source is never cited by
  outlet name alone ("(Politico)"): it is linked on its title like any other source, and a
  paywalled story still gets its story-page address.`
const BLUEBOOK_LINKS = `${BLUEBOOK}\n${LINKS}`
const READ_CITE = `${BLUEBOOK}
- Give the citation as plain text, with no Markdown link and no web address in it. Put the
  address of the page you read in url, copied from the tool's output, and the DOI in doi when the
  source or its record gives one. A news story, blog post or report is cited by its title, never
  by outlet name alone.`

// ---- v6: analytical-method modules injected into Draft ---------------------------------------
// Condensed from a strong external methods handbook. Scope classifies the question; Draft gets
// only the relevant module(s) (~1-2k input tokens on a call that already inherits the session
// model — the cheapest depth lever in the pipeline).
const METHODS_DOCTRINAL = `ANALYTICAL METHOD (doctrinal):
- For each issue: short answer → governing rule with best authority → leading applications →
  adverse or limiting authority → application → calibrated confidence + what could change it.
- Introduce a case by why it matters; give only the facts and reasoning the proposition needs.
- Do not infer a broad rule from factual resemblance. Check the disposition, the issue actually
  decided, and whether the language was necessary to the judgment.
- When authorities conflict, explain the conflict (hierarchy, jurisdiction, date, posture, facts)
  instead of averaging the rules together.
- Do not convert contextual considerations into universal elements unless the court did so.
  Distinguish the COURT'S stated test from the MEMO'S synthesis of the cases — label your own
  synthesis as such ("the better reading", "this memo's synthesis").
- When the doctrine has multiple stages, elements, or alternative routes, map them separately
  before synthesizing; never use authority on one stage to establish another.
- Authority from an adjacent doctrine, clause, jurisdiction, or era is ANALOGICAL: label it, state
  the exact proposition transferred, and name the difference that limits the analogy.
- If the memo turns on several authorities or a split, include an authority table:
  | Authority | Court/date | What it actually establishes | Force | Limitation or adverse point |`

const METHODS_HISTORY = `ANALYTICAL METHOD (doctrinal history / general law) — the question asks how
doctrine developed or what a legal concept has meant over time:
- Combine chronology with CONCEPTUAL organization. First map the distinct models or conceptions
  the courts have used (a taxonomy table: conception → core inquiry → representative decisions →
  present significance), THEN give the chronological account. The taxonomy is the memo's spine.
- Cover the FULL arc, including the pre-modern ancestry in the findings: earlier cases often use
  different vocabulary for the same problem. Do not start the story at the modern canon.
- Never assume an older court used a modern-sounding word in its modern doctrinal sense. Quote the
  language and identify the legal problem that court was actually solving.
- For each era distinguish: the rule as stated; the reasons given; accepted exceptions; later
  restatement or displacement; the modern court's use of that history; and what inference the
  record can and cannot support.
- Treat absences carefully: a source's silence may mean assumed, irrelevant, not litigated, or not
  reported — say which inference the record supports, and never convert a search failure into a
  historical rule.
- SELECTION-BIAS CHECK (mandatory before any comparative or frequency claim about an era): the
  research sample is drawn from cases where classification was CONTESTED — routine cases applied
  the category silently and never generated definitional language, so the sample structurally
  oversamples explicit reasoning. Say so, and scope frequency claims to "the leading contested
  cases reviewed," never to the era as a whole. Famous cases are not representative cases.
- BOUNDARY-DATE POLICY: if the question declares a period, state whether each boundary is
  inclusive or exclusive, and label any boundary-adjacent source as an epilogue or boundary
  marker rather than counting it as in-period evidence.
- HARM/EXCLUSION CHECK: ask whether the inherited legal categories were used to entrench
  subordination or exclude disfavored groups (e.g., Dred Scott in any history of constitutional
  property). A historical narrative that celebrates a method without confronting its worst uses
  is incomplete and will be attacked; include the confrontation.
- End historical sections with an explicit confidence level: strong and broad / strong but limited
  to a period or tradition / mixed or contested / sparse but suggestive / insufficient.
- Close the memo with a synthesis section ("how the strands fit together") and, where the findings
  support it, a one-paragraph synthesized formulation of the doctrine — expressly labeled as this
  memo's synthesis rather than a test the court has announced.`

// v7: claim-strength calibration — injected into every Draft (and enforced again at Finalize).
// Ported from the cross-model post-mortem of the pre-1960 property memos: page-verified quotes
// under unsupported thesis-level quantifiers were the failure mode cite-checking cannot catch.
const CLAIM_CALIBRATION = `CLAIM-STRENGTH CALIBRATION (applies to every thesis-level sentence):
- Match the strength of your language to the strength of the search design. A purposive sample of
  canonical or contested cases supports "characteristically", "repeatedly in the leading cases
  reviewed", "the clearest statements found" — it does NOT support "overwhelmingly", "dominant",
  "almost never", "rare", or any implied denominator.
- Trigger-word gate: before using "first", "last", "only", "never", "always", "settled",
  "overwhelmingly", "uniformly", "erased", "dead", or an equivalent frequency/priority/finality
  word, ask what search could support it. A priority claim ("first case to...") requires a search
  DESIGNED to find earlier instances; if none was run, write "the earliest clean statement in the
  materials reviewed" instead.
- Distinguish what an authority HELD from what it conceded arguendo, assumed, or said in dictum —
  and never let a nonprecedential disposition (equally divided affirmance, cert. denial, plurality)
  carry weight as a holding. Say "left standing without creating precedent", not "affirmed".
- Do not let a source that resolved only PROCESS (or an adjacent clause or doctrine) silently carry
  a claim about a DEFINITIONAL or substantive threshold — use each finding's bearing/posture fields
  to police this.
- When prior local research memos appear in the findings: reconcile, don't duplicate. Note where
  this memo's conclusions agree with, extend, or contradict theirs, and do not re-assert a claim a
  prior memo already corrected or qualified without addressing that qualification.
- Trace each proposition to its origin. Repetitions of the same underlying evidence (a treatise's
  summary repeated down a chain of citations; several sources that all rest on one case) are not
  independent corroboration, and a head count of agreeing sources is not a confidence level.
  Assess confidence from the authority's weight, its verification basis, genuinely independent
  contributions (a distinct court applying the rule is one), contrary evidence, and coverage.
- Counter-position at full strength: for each material contested issue, in the Discussion, state
  the strongest contrary reading as its proponent would — the premise it attacks, the authority or
  evidence it rests on, and the facts or interpretation under which it wins — not the memo's
  conclusion restated with hedges. A valid point the answer needs belongs in the answer itself.
  Summary sections carry the material qualifications that result, without repeating the
  argument.`

const METHODS_SCHOLARLY = `ANALYTICAL METHOD (scholarly):
- Frame a research problem, not just a question: the received account, the live disagreement, the
  evidence that complicates it, and the claim the sources can responsibly support.
- Map the literature by argument, method, and debate — not author-by-author ("A says, B says") —
  unless the sequence itself demonstrates the field changing.
- Separate primary sources from secondary interpretation, and what the sources establish from what
  the memo infers ("the evidence is consistent with…", "this cannot establish…").
- Give rival interpretations substantive treatment; test the thesis against inconvenient sources,
  minority views, and work using different vocabulary.
- State the contribution no more broadly than the evidence supports, and say what further research
  would test it.
- DIRECT vs. ADJACENT (central-source discipline): the question names a PHENOMENON (e.g. "justices
  writing books"). Scholarship that puts THAT phenomenon at the center of its analysis is direct;
  scholarship on a broader category the phenomenon merely belongs to (extrajudicial speech,
  outside-income ethics, judicial celebrity) is adjacent. A large adjacent literature does NOT
  substitute for the direct one, and volume of adjacent hits is not evidence about the direct field.
- CENTRAL-SOURCE OMISSION AUDIT (gate on every absence/gap claim): before writing that no (or only
  thin) scholarship directly treats the named phenomenon, confirm the record contains (a) a search
  aimed squarely at the phenomenon as its own object — including the obvious title terms a
  specialist would use (here e.g. "judicial autobiography", "Supreme Court memoir", "justices' book
  deals") — and (b) a citation-chase of the most on-point source found, in both directions
  (its references and works citing it). If either is missing, do NOT assert the gap: scope the
  statement to "in the sources reviewed" and flag the un-run search as a limitation. An absence
  claim is a finding about the FIELD and needs a search designed to find the thing, not merely the
  observation that adjacent abstracts failed to mention it.`

// A dead critical agent (agent() → null after retries) must not surface as a TypeError deep in the
// pipeline: retry once, then abort with a real error.
async function must(label, fn) {
  let r = await fn()
  if (!r) { log(`${label} agent died — retrying once`); r = await fn() }
  if (!r) throw new Error(`${label} agent failed twice — aborting run`)
  return r
}

// A dead non-critical agent (survey vector, reader) is retried once; a second death returns null
// and the caller records the hole. It never surfaces as a clean, empty result.
async function retryOnce(label, fn) {
  let r = await fn()
  if (!r) { log(`${label} died — retrying once`); r = await fn() }
  return r || null
}

const norm = (s) => (s || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()

// ---- Addresses (1.6.44, T22) ------------------------------------------------------------------
// A memo links each source it cites to an address an agent of this run reported for it. These
// helpers decide what counts as a web address and when two addresses are the same page. Regular
// expressions only: the workflow's sandbox is not known to provide URL.
// webAddress: the address, trimmed, if it may be a link: http or https, a host name with a dot, no
// user name or password, no white space or control character, none of < > " \ and the backtick,
// at most 2,000 characters, and not CourtListener's API. '' otherwise.
const webAddress = (u) => {
  const s = String(u || '').trim()
  if (!s || s.length > 2000 || !/^https?:\/\//i.test(s) || /[\s<>"\\`\u0000-\u001f\u007f]/.test(s)) return ''
  const auth = s.match(/^https?:\/\/([^/?#]*)/i)[1]
  if (auth.includes('@') || !/^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.?(?::\d{1,5})?$/i.test(auth)) return ''
  if (/(^|\.)courtlistener\.com$/i.test(auth.replace(/:\d+$/, '').replace(/\.$/, '')) && /^https?:\/\/[^/?#]+\/api(?:[/?#]|$)/i.test(s)) return ''
  return s
}
// doiOf: the DOI in a doi field, a "doi:" string or a doi.org address, or ''.
const doiOf = (d) => {
  let s = String(d || '').trim().replace(/^doi:\s*/i, '').replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, '')
  try { s = decodeURIComponent(s) } catch (e) { /* keep it as written */ }
  return /^10\.\d{4,9}\/[^\s<>"\\`]+$/.test(s) ? s : ''
}
// addrKey: what makes two addresses the same page. Scheme and host lower-cased, a leading www.
// dropped, http and https alike, the scheme's own default port dropped (80 for http, 443 for
// https; https on port 80 is another page), the fragment dropped, a final slash and final .,;:
// dropped, %28 and %29 read as parentheses. A CourtListener opinion page in its plain form is its
// cluster id; a doi.org address is its DOI in lower case.
const addrKey = (u) => {
  const s = webAddress(u)
  if (!s) return ''
  const m = s.match(/^(https?):\/\/([^/?#]*)([^#]*)/i)
  const host = m[2].toLowerCase().replace(/\.$/, '').replace(/^www\./, '').replace(m[1].toLowerCase() === 'https' ? /:443$/ : /:80$/, '').replace(/\.$/, '')
  const rest = m[3].replace(/%28/gi, '(').replace(/%29/gi, ')')
  if (/^(?:dx\.)?doi\.org$/.test(host)) { const d = doiOf(rest.replace(/^\/+/, '')); if (d) return 'doi:' + d.toLowerCase() }
  // A CourtListener opinion page is its cluster id only in the plain form the lookup script prints,
  // /opinion/<id>/<slug>/: no dot segment, no query, nothing after the slug.
  if (host === 'courtlistener.com') { const c = rest.match(/^\/opinion\/(\d+)(?:\/[a-z0-9-]*)?\/?$/); if (c) return 'cl:opinion:' + c[1] }
  return host + rest.replace(/[/.,;:]+$/, '')
}
// An address as it is written into a Markdown link: parentheses escaped, so the link cannot end early.
const linkDest = (u) => String(u).replace(/\(/g, '%28').replace(/\)/g, '%29')
const hostOf = (u) => ((String(u).match(/^https?:\/\/([^/?#:]*)/i) || [])[1] || '').toLowerCase().replace(/^www\./, '')
// An inline Markdown link: [label](destination) or [label](destination "title"), not a footnote
// marker; the same shape check_memo_quotes.py and md2docx.py read. A label may run onto a second
// line and hold one level of brackets, and label and destination may hold backslash escapes; a
// title may be in straight or curly quotation marks or in parentheses.
const MD_LINK = /(!?)\[(?!\^)((?:\\.|[^\\[\]\n]|\n(?![ \t]*\n)|\[(?:\\.|[^\\[\]\n])*\](?!\())*)\]\(\s*(<(?:\\.|[^\\<>\n])*>|(?:\\.|[^\\\s()<>]|\((?:\\.|[^\\\s()<>])*\))+)(?:\s+(?:"(?:\\.|[^\\"\n])*"|'(?:\\.|[^\\'\n])*'|\((?:\\.|[^\\()\n])*\)|“[^”\n]*”|‘[^’\n]*’))?\s*\)/
const destOf = (raw) => { const d = raw.trim(); return d.startsWith('<') && d.endsWith('>') ? d.slice(1, -1).trim() : d }
// Backslash escapes and character references decoded, as a Markdown reader decodes a destination
// before following it: "https\://x" and "https&#58;//x" are the address https://x.
const ENTITY = { colon: ':', sol: '/', period: '.', lpar: '(', rpar: ')', amp: '&', quot: '"', apos: "'", lt: '<', gt: '>', num: '#', percnt: '%', commat: '@', lsqb: '[', rsqb: ']', lbrack: '[', rbrack: ']', excl: '!', quest: '?', equals: '=', plus: '+', hyphen: '-', dash: '-', bsol: '\\', comma: ',', semi: ';', ast: '*', lowbar: '_', grave: '`', tilde: '~', dollar: '$', verbar: '|', lcub: '{', rcub: '}', nbsp: ' ', Tab: '\t', NewLine: '\n' }
const decodeMd = (s) => String(s || '')
  .replace(/\\([!-/:-@[-`{-~])/g, '$1')
  .replace(/&(?:#(\d{1,7})|#[xX]([0-9a-fA-F]{1,6})|([A-Za-z][A-Za-z0-9]{1,31}));/g, (m, d, h, n) => {
    if (d || h) { const c = parseInt(d || h, d ? 10 : 16); return c > 0 && c <= 0x10ffff ? String.fromCodePoint(c) : '�' }
    return Object.prototype.hasOwnProperty.call(ENTITY, n) ? ENTITY[n] : m
  })
// What a link destination is. 'anchor': a place in the memo (#...). 'address': anything a reader
// would take for an address elsewhere: a scheme (https:, ftp:, mailto:, javascript:, file:, ...),
// a protocol-relative //host, a leading www., or a first segment that is a host name
// (example.org/page); url is the address to test, with a scheme. 'relative': a path with no host
// ("/she", "a", "x"). A renderer makes a relative link clickable, but a published memo has no
// base address it resolves against, so the check reduces it to its words and counts it apart.
const HOSTLIKE = /^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}\.?(?::\d{1,5})?(?:[/?#]|$)/i
const destKind = (raw) => {
  const d = decodeMd(destOf(raw)).trim()
  if (!d || d.startsWith('#')) return { kind: 'anchor', d }
  if (/^[a-z][a-z0-9+.-]*:/i.test(d)) return { kind: 'address', d, url: d }
  if (/^[\\/][\\/]/.test(d)) return { kind: 'address', d, url: 'https:' + d }
  if (/^www\./i.test(d) || HOSTLIKE.test(d)) return { kind: 'address', d, url: 'http://' + d }
  return { kind: 'relative', d }
}
// A citation with any Markdown link reduced to its words.
const delinkText = (s) => String(s || '').replace(new RegExp(MD_LINK.source, 'g'), (m, bang, label) => label)

// ---------------------------------------------------------------------------
const PLAN_SCHEMA = {
  type: 'object',
  required: ['issues', 'jurisdiction', 'searchVectors'],
  properties: {
    restatedQuestion: { type: 'string' },
    jurisdiction: { type: 'string' },
    methodClass: {
      type: 'string',
      enum: ['doctrinal', 'scholarly'],
      description: 'doctrinal = what the law is / how courts decide; scholarly = literature mapping, theory, intellectual history',
    },
    historical: {
      type: 'boolean',
      description: 'true if the question asks how doctrine DEVELOPED, what a term meant historically, or about general/common-law background — not just the current rule',
    },
    issues: { type: 'array', items: { type: 'string' } },
    doctrines: { type: 'array', items: { type: 'string' } },
    keyAuthorities: { type: 'array', items: { type: 'string' } },
    mustRead: {
      type: 'array',
      description: 'specific sources the QUESTION or the EXTRA CONTEXT names, or each member of a specific set of documents the question is built around; empty if it names none',
      items: {
        type: 'object',
        required: ['source'],
        properties: {
          source: { type: 'string', description: 'the one document, described precisely enough to find it: issuer or court, title or subject, date; a citation only if the question gives it or you are certain of it' },
          kind: { type: 'string', enum: ['case', 'statute', 'article', 'other'] },
          why: { type: 'string' },
        },
      },
    },
    searchVectors: {
      type: 'array',
      items: {
        type: 'object',
        required: ['label', 'goal', 'queries'],
        properties: {
          label: { type: 'string' },
          kind: { type: 'string', enum: ['caselaw', 'scholarship'] },
          goal: { type: 'string' },
          queries: { type: 'array', items: { type: 'string' } },
        },
      },
    },
  },
}

// Survey returns lightweight candidates from SEARCH EXTRACTS ONLY — no page was opened.
const CANDIDATES_SCHEMA = {
  type: 'object',
  required: ['candidates'],
  properties: {
    candidates: {
      type: 'array',
      items: {
        type: 'object',
        required: ['citation', 'why'],
        properties: {
          kind: { type: 'string', enum: ['case', 'statute', 'article', 'other'] },
          citation: { type: 'string' },
          url: { type: 'string' },
          doi: { type: 'string', description: 'the DOI, if the record or page gives one (10.xxxx/...); empty otherwise' },
          zoteroKey: { type: 'string', description: "Zotero item key — ONLY for items found in the user's Zotero library" },
          court: { type: 'string' },
          year: { type: 'string' },
          why: { type: 'string', description: 'one line on why this is on-point, from the search snippet/abstract' },
          authority: { type: 'string', enum: ['high', 'medium', 'low'], description: 'apparent authoritativeness from the snippet' },
        },
      },
    },
  },
}

// Triage picks which deduped candidates are worth a full read.
const TRIAGE_SCHEMA = {
  type: 'object',
  required: ['selected'],
  properties: {
    selected: { type: 'array', items: { type: 'integer' }, description: 'indices of candidates to fully read, best first, followed by the backups, best first' },
    sameAs: {
      type: 'array',
      description: 'only when the list has MUST READ entries: each pair where another candidate is the SAME document as a MUST READ entry',
      items: { type: 'object', required: ['mustRead', 'candidate'], properties: { mustRead: { type: 'integer' }, candidate: { type: 'integer' } } },
    },
    notes: { type: 'string' },
  },
}

// One fully-read source.
const READ_SCHEMA = {
  type: 'object',
  required: ['citation', 'proposition', 'opened'],
  properties: {
    kind: { type: 'string', enum: ['case', 'statute', 'article', 'other'] },
    citation: { type: 'string' },
    url: { type: 'string' },
    doi: { type: 'string', description: 'the DOI, if the source or its record gives one (10.xxxx/...); empty otherwise' },
    court: { type: 'string' },
    year: { type: 'string' },
    proposition: { type: 'string', description: 'what this authority establishes, in your words' },
    holding: { type: 'string' },
    quote: { type: 'string', description: 'short verbatim quote, only if you actually read the source text' },
    pincite: { type: 'string' },
    posture: {
      type: 'string',
      description: 'is the proposition a HOLDING, dicta, alternative reasoning, an arguendo concession or assumption, a concurrence, a dissent, a NONPRECEDENTIAL disposition (equally divided affirmance, cert. denial, plurality), or (for articles) the author\'s thesis vs. a reported view? one phrase',
    },
    bearing: {
      type: 'string',
      description: 'how the source bears on the QUESTION itself: "direct answer" / "assumes the premise" / "process-only" (resolves procedure, not the threshold/definitional issue) / "adjacent doctrine or clause" (analogy only) / "background" — one label, so the draft cannot let a process-only or adjacent source carry a threshold claim',
    },
    limitation: {
      type: 'string',
      description: 'the strongest limitation, qualification, adverse reading, or later negative treatment visible in the source — one line',
    },
    separateOpinions: {
      type: 'string',
      description: 'cases only: notable concurrences/dissents and their point, one line each — only what you actually read',
    },
    significance: {
      type: 'string',
      description: 'what this source ADDS to the doctrine/debate (new test, narrowing, era shift, key rival account) — one line',
    },
    keyCited: {
      type: 'array',
      items: { type: 'string' },
      description: 'up to 5 authorities THIS source itself most relies on, citations copied as printed — only if you actually read it',
    },
    opened: { type: 'boolean', description: 'true ONLY if you fetched and read the real source' },
    passages: {
      type: 'array',
      description: 'verbatim passages that carry the source\'s reasoning on the question, each with its own pinpoint and whose words they are',
      items: {
        type: 'object',
        required: ['quote', 'speaker'],
        properties: {
          quote: { type: 'string', description: 'verbatim, one to three sentences' },
          pincite: { type: 'string', description: 'the ONE page (or section, or paragraph) the passage is on; not a range' },
          speaker: { type: 'string', description: 'whose words: "opinion of the court (Griffith, J.)" / "per curiam" / "plurality (X, J.)" / "concurrence (X, J.)" / "dissent (X, J.)"; for anything else the author or issuing office; "quoting <whom>" when the source is itself quoting' },
          point: { type: 'string', description: 'what the passage establishes, in a few words' },
        },
      },
    },
    textFile: { type: 'string', description: 'absolute path of the file holding the text you read (the capped fetcher\'s --out file or a saved download), if you saved one' },
    readBasis: {
      type: 'string',
      enum: ['full-text', 'partial', 'analysis-tool'],
      description: 'HOW you read it: "full-text" = the whole document in its own words; "partial" = only some pages or an excerpt; "analysis-tool" = only another model\'s or tool\'s account of it (a research tool\'s answer about it, a search summary, an abstract)',
    },
    readBasisNote: { type: 'string', description: 'for "partial": which pages or parts you read and why not the rest; for "analysis-tool": which tool' },
    isNamedSource: { type: 'boolean', description: 'only for a source marked NAMED IN THE QUESTION: true if the document you read IS that document; false if you could only read something else (a summary of it, an excerpt, a different memorandum)' },
    fetchNote: { type: 'string', description: 'if the fetch failed or the page was not the source, say so here' },
  },
}

const DRAFT_SCHEMA = {
  type: 'object',
  required: ['memoDraft', 'citedAuthorities'],
  properties: {
    skeleton: { type: 'string', description: 'the citation-tagged analytical skeleton the memo was written FROM (compact bullets; every load-bearing line tagged to a finding index + citation; holes marked GAP)' },
    memoDraft: { type: 'string', description: 'the full memo in Markdown' },
    citedAuthorities: {
      type: 'array',
      description: 'every authority the draft actually cites',
      items: {
        type: 'object',
        required: ['citation'],
        properties: {
          citation: { type: 'string' },
          url: { type: 'string' },
          proposition: { type: 'string' },
          quote: { type: 'string' },
          pincite: { type: 'string' },
          kind: { type: 'string' },
          loadBearing: { type: 'boolean', description: 'true if the core analysis genuinely rests on this authority' },
        },
      },
    },
    missingAuthorities: {
      type: 'array',
      items: { type: 'string' },
      description: 'authorities the memo NEEDS but the findings lacked — each specific enough to retrieve (a case name, an article, a statute); most important first',
    },
  },
}

const VERDICT_SCHEMA = {
  type: 'object',
  required: ['verdicts'],
  properties: {
    verdicts: {
      type: 'array',
      items: {
        type: 'object',
        required: ['index', 'verdict'],
        properties: {
          index: { type: 'integer' },
          citation: { type: 'string' },
          verdict: { type: 'string', enum: ['verified', 'needs-correction', 'unverified'] },
          basis: {
            type: 'string',
            enum: ['direct-full-text', 'authoritative-reproduction', 'secondary-corroboration', 'citation-only'],
            description: 'strongest check actually performed: read the passage in the full source / in a reliable reproduction (LII, Justia, CourtListener) / confirmed only via secondary material / confirmed only that the citation exists (e.g. the CourtListener API hit)',
          },
          correctedCitation: { type: 'string' },
          url: { type: 'string', description: 'the url the lookup script printed for this authority, copied exactly; empty if it printed none' },
          quoteAccurate: { type: 'boolean' },
          examined: { type: 'boolean', description: 'false ONLY if you ran no check of your own on this authority (no lookup, no citator, nothing opened); otherwise true or omitted' },
          currentTreatment: { type: 'string' },
          laterHistory: {
            type: 'array',
            description: 'cases only: each later order or opinion IN THE SAME LITIGATION that changed this decision\'s force (vacated the judgment or the opinion, reversed, modified, granted rehearing or rehearing en banc, dismissed as moot)',
            items: {
              type: 'object',
              required: ['event'],
              properties: {
                event: { type: 'string', description: 'what it did, in a few words' },
                citation: { type: 'string', description: 'reporter cite, or docket number and court, as far as known' },
                date: { type: 'string' },
                readThisRun: { type: 'boolean', description: 'true only if YOU opened that later order or opinion and read the operative words' },
              },
            },
          },
          notes: { type: 'string' },
        },
      },
    },
  },
}

// Deep mode: one adversarial vote on one load-bearing authority. `basis` is REQUIRED: the
// aggregate verdict's evidence level is read off the votes that actually came back, never
// assumed from the instruction to open the source (a paywalled voter reports what it reached).
const BASIS_LEVELS = ['direct-full-text', 'authoritative-reproduction', 'secondary-corroboration', 'citation-only']
const REFUTE_SCHEMA = {
  type: 'object',
  required: ['refuted', 'basis'],
  properties: {
    refuted: { type: 'boolean' },
    basis: {
      type: 'string',
      enum: BASIS_LEVELS,
      description: 'strongest source access you ACTUALLY achieved: read the passage in the full source / in a reliable reproduction (CourtListener, LII, Justia) / confirmed only through secondary material / confirmed only that the citation exists (e.g. the CourtListener API hit). A paywall or bot wall means you did NOT reach full text — report the level you reached.',
    },
    reason: { type: 'string' },
    correctedCitation: { type: 'string' },
    url: { type: 'string', description: 'the url the lookup script printed for this authority, copied exactly; empty if it printed none' },
    quoteAccurate: { type: 'boolean' },
    currentTreatment: { type: 'string' },
    laterHistory: {
      type: 'array',
      description: 'cases only: each later order or opinion IN THE SAME LITIGATION that changed this decision\'s force (vacated the judgment or the opinion, reversed, modified, granted rehearing or rehearing en banc, dismissed as moot)',
      items: {
        type: 'object',
        required: ['event'],
        properties: {
          event: { type: 'string', description: 'what it did, in a few words' },
          citation: { type: 'string', description: 'reporter cite, or docket number and court, as far as known' },
          date: { type: 'string' },
          readThisRun: { type: 'boolean', description: 'true only if YOU opened that later order or opinion and read the operative words' },
        },
      },
    },
  },
}

// ---- Edits, not re-emission (2026-11-16) -----------------------------------------------------
// Every pass that changes the memo after Draft (deep calibration, the substantive call-in,
// Finalize) returns find-and-replace edits and this script applies them. Three reasons: the
// memo's prose cannot drift, because text no edit names is never retyped; the output is the
// edits alone instead of the whole memo a second and third time, which is most of what those
// passes used to cost; and it lets Finalize run on a cheaper model than the Draft.
const EDIT_ITEM = {
  type: 'object',
  required: ['find', 'replace'],
  properties: {
    find: { type: 'string', description: 'text copied CHARACTER FOR CHARACTER from the memo, long enough to occur exactly once (include neighbouring words); at most about 1,500 characters' },
    replace: { type: 'string', description: 'the full text that takes its place (an empty string deletes it). To INSERT, repeat the find text here with the addition beside it' },
    all: { type: 'boolean', description: 'true ONLY to replace every occurrence of a short recurring string, such as a citation being corrected' },
    why: { type: 'string', description: 'one short line: which instruction this edit carries out, and for which authority' },
  },
}
const EDITS_SCHEMA = {
  type: 'object',
  required: ['edits'],
  properties: { edits: { type: 'array', items: EDIT_ITEM, description: 'the changes to make; an empty array if nothing needs changing' } },
}
const FINAL_SCHEMA = {
  type: 'object',
  required: ['edits', 'tableOfAuthorities', 'limits'],
  properties: {
    edits: { type: 'array', items: EDIT_ITEM, description: 'the changes to the memo text; an empty array if none are needed' },
    tableOfAuthorities: { type: 'string', description: 'the complete Table of Authorities section in Markdown, starting with its heading' },
    limits: { type: 'string', description: 'the complete Limits of this research section in Markdown, starting with its heading' },
  },
}
// The memo's body is about the law (first live run, 2026-11-30: the analysis was full of "this run",
// "a research agent read" and "the cite-check could not extract", which is what the Limits section
// is for).
const BODY_RULE = `WHERE THE RESEARCH PROCESS GOES: the body of the memo states the law and what the sources say.
It does not narrate how the research was done: no "this run", "a research agent read", "the reader",
"the cite-check could not", "the checkers". A limit on a source goes in that source's footnote in a
few words ("read in part: pp. 1, 4-5"; "not read; described from the 2019 opinion's account") and,
in full, in the Limits section. The two exceptions: a source the question names that was not read
in full gets ONE plain sentence in the body where the memo discusses it, and a conclusion that
depends on an unread or partly read source says so in the sentence that states it.`
const EDIT_RULES = `HOW TO RETURN CHANGES — you do NOT return the memo. You return a list of edits, and a script applies
each one to the memo exactly as you wrote it. Text that no edit names stays as it is, so there is
nothing to preserve by retyping it.
- find: copy the passage CHARACTER FOR CHARACTER from the memo below (same punctuation, same
  Markdown marks), and quote enough of the sentence that it occurs exactly ONCE. Keep it short:
  the clause or sentence you are changing, not the paragraph around it, and never more than about
  1,500 characters. An edit whose find text is not in the memo, or is in it more than once, is
  not applied.
- replace: the full text that takes its place. To insert a sentence, quote the sentence it follows
  as find and give that sentence plus the new one as replace. To delete, give an empty replace.
- all: set true only for a short string that must change everywhere it appears (a citation being
  corrected). Otherwise leave it out.
- why: one short line naming the instruction and the authority.
- Edits are applied in the order given, each to the result of the one before, so do not write two
  edits whose find texts overlap. Make the fewest edits that do the job; return an empty list if
  nothing needs changing.`
const EDIT_MAX_FIND = 4000
const QUOTES_SINGLE = "'‘’‚′"
const QUOTES_DOUBLE = '"“”„″'
const DASHES = '-‐‑‒–—'
// The find text is matched exactly first. If that fails, runs of whitespace and the straight/curly
// quote and hyphen/dash variants are treated as equal: those are the characters a model changes
// without noticing when it copies a passage, and tolerating them only LOCATES the passage (the
// replacement is still whatever the model wrote).
const tolerantPattern = (find) => {
  const body = find.trim().split(/\s+/).map((tok) => [...tok].map((ch) => {
    if (QUOTES_SINGLE.includes(ch)) return `[${QUOTES_SINGLE}]`
    if (QUOTES_DOUBLE.includes(ch)) return `[${QUOTES_DOUBLE}]`
    if (DASHES.includes(ch)) return `[${DASHES}]`
    return ch.replace(/[.*+?^${}()|[\]\\\/]/g, '\\$&')
  }).join('')).join('\\s+')
  return (/^\s/.test(find) ? '\\s+' : '') + body + (/\s$/.test(find) ? '\\s+' : '')
}
// The memo read with each inline link as its words: the text, the links ({ start, end, words, md }
// in the memo), and span(a, b), which maps a passage of that text back to the memo, or null when
// the passage begins or ends inside a link's words.
function linkView(memo) {
  const links = []
  let text = ''
  let at = 0
  for (const m of memo.matchAll(new RegExp(MD_LINK.source, 'g'))) {
    if (m[1]) continue // an image is left as written
    text += memo.slice(at, m.index)
    const l = { start: m.index, end: m.index + m[0].length, words: m[2], md: m[0], vs: text.length }
    text += m[2]
    l.ve = text.length
    links.push(l)
    at = l.end
  }
  text += memo.slice(at)
  const toMemo = (v) => { // a view index outside any link's words
    let shift = 0
    for (const l of links) { if (l.ve <= v) shift += (l.end - l.start) - (l.ve - l.vs); else break }
    return v + shift
  }
  const span = (a, b) => {
    for (const l of links) if ((a > l.vs && a < l.ve) || (b > l.vs && b < l.ve)) return null
    const s = links.find((l) => l.vs === a && l.ve > a)
    const e = [...links].reverse().find((l) => l.ve === b && l.vs < b)
    return [s ? s.start : toMemo(a), e ? e.end : toMemo(b)]
  }
  return { text, links, span }
}
// The replacement with each link of the passage put back around its words, in order; null if a
// link's words are not in the replacement. A link the replacement already writes out with the same
// address is left as the replacement has it.
function withLinks(replace, links) {
  let out = replace
  let from = 0
  for (const l of links) {
    const dest = (l.md.match(new RegExp(MD_LINK.source)) || [])[3]
    if (dest && out.includes(`](${dest}`)) continue
    const i = out.indexOf(l.words, from)
    if (i < 0) return null
    out = out.slice(0, i) + l.md + out.slice(i + l.words.length)
    from = i + l.md.length
  }
  return out
}
// Apply edits in order. Returns the new text, how many applied, and every edit that did not
// (with the reason, which goes back to the repair round and, failing that, into the result).
function applyEdits(text, edits) {
  let out = String(text || '')
  const failed = []
  let applied = 0
  for (const raw of Array.isArray(edits) ? edits : []) {
    const e = raw || {}
    const find = typeof e.find === 'string' ? e.find : ''
    const replace = typeof e.replace === 'string' ? e.replace : ''
    const fail = (reason) => failed.push({ find, replace, all: !!e.all, why: String(e.why || ''), reason })
    if (!find.trim()) { fail('the find text was empty'); continue }
    if (find === replace) continue
    if (find.length > EDIT_MAX_FIND) {
      fail(`the find text is ${find.length} characters long (limit ${EDIT_MAX_FIND}): quote only the sentence being changed, and split a long change into several edits`)
      continue
    }
    let spans = []
    for (let i = out.indexOf(find); i >= 0; i = out.indexOf(find, i + find.length)) spans.push([i, i + find.length])
    if (!spans.length) {
      try {
        for (const m of out.matchAll(new RegExp(tolerantPattern(find), 'g'))) if (m[0].length) spans.push([m.index, m.index + m[0].length])
      } catch { spans = [] }
    }
    // A passage found as written that begins or ends inside a link (1.6.44 review) is not applied
    // as written: it is looked for again in the memo read as its links' words (below), which applies
    // a find that is a link's whole words, keeping the link, and refuses any other.
    let inside = false
    if (spans.length) {
      const inLinks = [...out.matchAll(new RegExp(MD_LINK.source, 'g'))].filter((m) => !m[1]).map((m) => [m.index, m.index + m[0].length])
      if (spans.some(([a, b]) => inLinks.some(([s0, e0]) => (a > s0 && a < e0) || (b > s0 && b < e0)))) { inside = true; spans = [] }
    }
    // A find that gives a link's words without its address (1.6.44 review): located in the memo
    // read with each link as its words. The links inside a passage found that way are kept: each
    // is put back around its words in the replacement, with its address as it was. An edit that
    // drops or changes a link's words, or begins or ends inside a link, is not applied.
    let relink = null
    if (!spans.length) {
      const view = linkView(out)
      try {
        for (const m of view.text.matchAll(new RegExp(tolerantPattern(find), 'g'))) if (m[0].length) spans.push(view.span(m.index, m.index + m[0].length))
      } catch { spans = [] }
      if (spans.some((x) => !x) || (inside && !spans.length)) { fail('the find text begins or ends inside a link: quote the whole link, or none of it'); continue }
      if (spans.length) relink = view.links
    }
    if (!spans.length) { fail('the find text does not occur in the memo (it must be copied character for character)'); continue }
    if (spans.length > 1 && !e.all) { fail(`the find text occurs ${spans.length} times in the memo: quote more of the sentence so it is unique, or set all:true if every occurrence should change`); continue }
    const reps = spans.map(([a, b]) => (relink ? withLinks(replace, relink.filter((l) => l.start >= a && l.end <= b)) : replace))
    if (reps.some((x) => x === null)) { fail("the replacement drops or changes the words of a link in the passage: keep each link's words as they are"); continue }
    for (let k = spans.length - 1; k >= 0; k--) out = out.slice(0, spans[k][0]) + reps[k] + out.slice(spans[k][1])
    applied++
  }
  return { text: out, applied, failed }
}
// Apply a pass's edits, with ONE repair round for those whose find text did not match. Restating
// a find string is clerical, so the repair runs on the Finalize model whatever model wrote the
// edits. Edits still unapplied after it are returned, never dropped: the caller discloses them.
async function applyWithRepair(memo, edits, what, phaseName) {
  const before = String(memo || '')
  const first = applyEdits(before, edits)
  let { text, applied, failed } = first
  if (failed.length && !tight(RESERVE_FINALIZE)) {
    log(`${what}: ${failed.length} of ${(edits || []).length} edits did not match the memo text — one repair round.`)
    const fix = await agent(
      `A script tried to apply edits to the legal memo below, and ${failed.length} of them did not match its
text. Restate each one so that it applies. Do NOT change what an edit does: keep its replace text,
changing it only where it must change to fit a corrected find text. For each failed edit, locate
the passage in the memo that it meant, and return the edit with find copied CHARACTER FOR CHARACTER
from the memo as it stands now. Return the edits in the same order, one per failed edit. If the
memo already reads the way an edit intended, return that edit with find and replace both set to
the passage as it stands.

${EDIT_RULES}

=== FAILED EDITS ===
${failed.map((f, i) => `[${i + 1}] why: ${f.why || '(not stated)'}
    it failed because: ${f.reason}
    find: <<<${f.find}>>>
    replace: <<<${f.replace}>>>${f.all ? '\n    all: true' : ''}`).join('\n')}

=== MEMO ===
${text}`,
      withFinalizeModel({ schema: EDITS_SCHEMA, label: `finalize:repair (${what})`, phase: phaseName, effort: 'low' })
    ).catch(() => null)
    if (fix && Array.isArray(fix.edits)) {
      const second = applyEdits(text, fix.edits)
      text = second.text
      applied += second.applied
      // An edit the repair round did not return is still unapplied.
      failed = [...second.failed, ...failed.slice(fix.edits.length)]
    }
  }
  // A pass that cut the memo by more than 40% did something other than edit it.
  if (text.length < before.length * 0.6) {
    log(`${what}: the edits would have cut the memo from ${before.length} to ${text.length} characters — discarded.`)
    return { text: before, applied: 0, failed: [], rejected: true }
  }
  return { text, applied, failed, rejected: false }
}
// Does a cite-checker's currentTreatment text report NEGATIVE treatment? It is free text that
// usually says there is none ("no negative treatment found", "citator: no Negative/Caution
// treatment"), so a signal word counts only if no negation precedes it in the same sentence.
// Errs toward yes: a false yes costs one call on the session model, a false no leaves a
// treatment note to the clerical pass.
const NEGATIVE_SIGNAL = /overrul|abrogat|supersed|revers|vacat|disapprov|repudiat|no longer good law|called into (?:doubt|question)|limited (?:by|to|in)|narrowed|questioned|criticiz|declined to follow|negative|caution/gi
const NEGATOR = /\b(?:no|not|none|never|without|nor|neither)\b|n't/i
const hasNegativeTreatment = (treatment) => {
  const s = String(treatment || '')
  for (const m of s.matchAll(NEGATIVE_SIGNAL)) {
    if (/^no longer/i.test(m[0])) return true
    const sentenceStart = Math.max(s.lastIndexOf('.', m.index), s.lastIndexOf(';', m.index), s.lastIndexOf('|', m.index), s.lastIndexOf('\n', m.index), s.lastIndexOf('—', m.index))
    const lead = s.slice(Math.max(sentenceStart + 1, m.index - 60), m.index)
    if (!NEGATOR.test(lead)) return true
  }
  return false
}

// ---- Phase 1: scope --------------------------------------------------------
phase('Scope')
const plan = await must('Scope', () => agent(
  `You are a senior legal-research librarian. Build a tight research plan.

QUESTION: ${QUESTION}
MODE: ${MODE}  (caselaw = judicial authority; scholarship = secondary/academic; both)
JURISDICTION: ${JURISDICTION}
RESEARCH AS OF: ${AS_OF}
EXTRA CONTEXT: ${NOTES || '(none)'}

Decompose into discrete legal issues; identify controlling jurisdiction(s), key doctrines, and
the authorities most likely central. Produce up to ${VECTOR_CAP} NON-OVERLAPPING search vectors. ${
    MODE === 'both'
      ? 'Cover BOTH case law and scholarship; tag each vector kind.'
      : `All vectors kind="${MODE === 'caselaw' ? 'caselaw' : 'scholarship'}".`
  }
Give each vector concrete queries tuned for free legal sources.
${DO_SCHOLARSHIP ? `DIRECT-ANSWER LANE (required for scholarship/both): the question names a specific
PHENOMENON. Dedicate at least ONE vector to scholarship that treats THAT phenomenon as its own
object of study — not the broader categories it belongs to. Build its queries from the specialist
title terms an expert would expect (e.g. for justices' books: "judicial autobiography", "Supreme
Court memoir", "justices' book deals", "judge as author"), and include a citation-chase step
(references and citing-works of the single most on-point piece). Keep the adjacent-literature
vectors too, but do not let them crowd out this direct lane — a run that maps five adjacent
literatures and misses the on-point one has failed the assignment. Tag this vector's goal with
"[DIRECT-ANSWER]".` : ''}

MUST-READ SOURCES (mustRead): list every specific source that the QUESTION or the EXTRA CONTEXT
names, or plainly points to as something the memo has to deal with: a named case, statute or
article, or EACH member of a specific set of documents the question is built around ("the OLC
opinions on X from 1995, 2007 and 2019" is three entries). Describe each one precisely enough for
a researcher to find that one document (issuer or court, title or subject, date; a citation only
if the question gives it or you are certain of it). These are read in full whatever the search
ranks them. ONE DOCUMENT PER ENTRY, always: an entry such as "the later D.C. Circuit proceedings:
the panel opinion, the en banc opinion, the order granting rehearing" is three entries, one for
each ruling, because each entry is handed to one reader who reads one document. If the question
points to a set without listing its members, list the members you can identify, each on its own.
Do NOT list sources you merely expect to be relevant: those go in keyAuthorities.
Leave it empty if the question names none. At most ${MUST_READ_CAP}.

Also CLASSIFY the question (methodClass + historical):
- methodClass: "doctrinal" (what the law is / how courts decide) or "scholarly" (literature
  mapping, theory, intellectual history). A doctrinal question researched for an academic audience
  is still "doctrinal".
- historical: true if the question asks how doctrine DEVELOPED, what a term meant in an earlier
  era, or about common-law / general-law background — not merely the current rule.
If historical=true, allocate vectors ACROSS TIME LAYERS, not just across sub-issues: at least one
vector for the doctrine's origins / pre-modern ancestry (older cases often use DIFFERENT
terminology — include period vocabulary and predecessor doctrines in those queries), the canonical
era, and the most recent developments. A question-worded search alone will cluster on the modern
canon and miss the early material.
${tempFiles('scope')}
${SOURCES}`,
  withMainModel({ schema: PLAN_SCHEMA, phase: 'Scope', effort: 'medium' })
))
const vectors = (plan.searchVectors || []).slice(0, VECTOR_CAP)
// Assemble the analytical-method brief for Draft/Finalize from Scope's classification.
const METHOD_BRIEF = [
  plan.methodClass !== 'scholarly' || DO_CASES ? METHODS_DOCTRINAL : '',
  plan.methodClass === 'scholarly' || DO_SCHOLARSHIP ? METHODS_SCHOLARLY : '',
  plan.historical ? METHODS_HISTORY : '',
  CLAIM_CALIBRATION,
].filter(Boolean).join('\n\n')
// Historical multi-era questions need coverage, not just depth: raise the soft cap modestly and
// floor the read count near one-read-per-declared-issue so budget trimming degrades depth before
// it silently zeroes out whole eras.
if (plan.historical && !budget.total) SOFT_CAP += 100_000
const READ_FLOOR = plan.historical
  ? Math.min(6, Math.max(3, (plan.issues || []).length))
  : 3
// How many sources to read in full (1.6.26). Lever 1+2: total number of UNIQUE sources fully read
// across the WHOLE run (not per vector). It was a fixed 8 lean / 16 deep whatever the question,
// and on the runs that recorded it about half of them opened (3 of 8 on 2026-07-02, 4 on
// 2026-11-21), so a memo rested on three or four sources read in full and the rest on search
// snippets; rebuilding the 2026-11-21 memo from nine more readers cost 11.6M tokens against the
// run's 7.4M. Now 12 lean / 20 deep, three (deep: four) per declared issue up to 16 / 24, and a
// user budget can only raise it (budget.total is in output tokens; the divisor is uncalibrated).
const ISSUE_COUNT = (plan.issues || []).length
const MODE_READS = DEEP ? Math.min(24, Math.max(20, 4 * ISSUE_COUNT)) : Math.min(16, Math.max(12, 3 * ISSUE_COUNT))
const READ_CAP = Math.max(MODE_READS, budget.total ? Math.min(24, Math.max(8, Math.floor(budget.total / 120_000))) : 0)
// A read that does not open (paywall, dead link, reader failure) is replaced by triage's next
// backup, in at most two rounds, up to this many replacements in all.
const REFILL_CAP = READ_CAP
const LEADS_CAP = READ_CAP * 2 // unread search-extract leads carried into the draft for breadth
log(`Read target: ${READ_CAP} sources in full (${DEEP ? 'deep' : 'lean'}, ${ISSUE_COUNT} issue${ISSUE_COUNT === 1 ? '' : 's'}), with up to ${REFILL_CAP} replacements for reads that do not open.`)
log(`Scoped ${vectors.length} vectors across ${plan.issues?.length || 0} issues (${plan.methodClass || 'doctrinal'}${plan.historical ? ', historical' : ''}).`)

// ---- Phase 2: SURVEY — broad search-only sweep (Lever 2/3: no fetches, cheap model) ----
// Each vector runs WebSearch only and reports candidate authorities from the result snippets.
// Nothing is opened here, so this stays cheap while casting a wide recall net.
const surveyPrompt = (v) => `You are a fast legal research scout pursuing ONE search vector.

OVERALL QUESTION: ${QUESTION}
JURISDICTION: ${plan.jurisdiction || JURISDICTION}
YOUR VECTOR: ${v.label} — ${v.goal}
SUGGESTED QUERIES: ${(v.queries || []).join(' | ')}
KIND: ${v.kind || (DO_CASES && !DO_SCHOLARSHIP ? 'caselaw' : 'scholarship')}

HARD RULES — this is a SEARCH-ONLY sweep:
- Use ONLY WebSearch. Do NOT WebFetch. Do NOT open or read full pages. Work from titles,
  result snippets, and abstracts.
- Run several focused searches; cast a WIDE net for the most relevant, authoritative sources.
- NO-PROGRESS RULE: if two consecutive searches surface nothing new (same hits, equivalent
  queries), stop and report what you have — diminishing returns is a valid stopping reason.
- Report up to ${CANDIDATES_PER_VECTOR} distinct candidate authorities. For each: the best
  citation you can read off the snippet, the URL, and ONE line on why it's on-point.
- Capture a citation only if the snippet actually supports it. NEVER invent a citation, a quote,
  a holding, a volume/page, or a pin cite. No quotes at all in this phase (you haven't read them).
- Judge apparent authoritativeness (high/medium/low) from the source and snippet.
- CENTRALITY FLAG: if a candidate's title/snippet shows it treats the QUESTION'S NAMED PHENOMENON
  as its own object (not just a broader category it belongs to), say so in its one-line why and
  lead with those — they are the ones the triage step should promote to a full read. A title that
  names the phenomenon directly (e.g. an article whose subject IS judicial memoirs / justices' book
  deals) outranks a broad survey that would only mention it in passing.
- Prefer candidates whose FULL TEXT looks fetchable (CourtListener/LII/Justia for cases;
  digital-commons repositories or author pages for articles). If results show both an SSRN page
  and a repository copy of the same paper, report the repository URL.

Quality over quantity — prefer foundational/landmark and directly on-point sources over noise.
${tempFiles(slotOf('sv', v.label))}
${SOURCES}`

// Scholarship modes also sweep the user's own Zotero library (via the Zotero MCP server).
const zoteroSurveyPrompt = `You are searching the USER'S OWN Zotero library for sources relevant
to a legal research question. This is a metadata sweep — do not read full texts here.

QUESTION: ${QUESTION}
ISSUES: ${(plan.issues || []).join(' | ')}

INSTRUCTIONS:
- First load the Zotero tools: run ToolSearch with query
  "select:mcp__zotero__zotero_search_items,mcp__zotero__zotero_item_metadata".
- If the Zotero tools are unavailable or a call errors, return {"candidates": []} immediately.
  Do NOT fall back to web search — other agents cover the web.
- Run a few keyword searches against the library (vary terms across the issues above).
- Report up to ${CANDIDATES_PER_VECTOR} relevant items. For each: the best citation you can build
  from the item's metadata, set zoteroKey to the Zotero item key, and ONE line on relevance.
  Give the record's URL in url and its DOI in doi when the record has them, and leave both empty
  otherwise. No quotes; you haven't read the texts.
${tempFiles('sv-zotero')}`

// v6: sweep the user's own project directory — prior memos, downloaded opinions, notes. Nearly
// free and compounds across runs (the Codex-side comparison memo drew real depth from this).
const localSurveyPrompt = `You are sweeping the USER'S LOCAL PROJECT FILES for material relevant to
a legal research question. Metadata/skim sweep only — do not read files end-to-end here.

QUESTION: ${QUESTION}
ISSUES: ${(plan.issues || []).join(' | ')}
PROJECT DIRECTORY: ${PROJECT_DIR}

INSTRUCTIONS:
- Use Glob/Grep/Read (load via ToolSearch "select:Glob,Grep,Read" if needed). Stay INSIDE the
  project directory. Look for research memos, downloaded opinions/articles (.md, .txt, .docx,
  .pdf), and notes; Grep for the key doctrines and case names from the issues above.
- Skim headers/openings only (Read with a small limit) to judge relevance — no full reads.
- Report up to ${CANDIDATES_PER_VECTOR} relevant items as candidates. For each: put the ABSOLUTE
  FILE PATH in url, a short descriptive title in citation (e.g. "Local memo: <title/filename>"),
  kind "other" (or "case"/"article" if the file IS one), and ONE line on why it's relevant.
- These are the user's own files: they may contain prior AI research memos. Those are valuable
  MAPS (what was already found) but are NOT citable authority — say so in the why line.
- If the directory is empty of relevant material, return {"candidates": []}. Never invent files.
${tempFiles('sv-local')}`

phase('Survey')
// Each survey job is retried once if its agent dies; a vector that still returns nothing is a
// coverage gap, named in the result and in the memo's Limits (2026-11-15 review: a dead vector,
// the direct-answer lane included, used to drop out with no trace and the run could end "complete").
const surveyOpts = (label) => ({ label, phase: 'Survey', schema: CANDIDATES_SCHEMA, model: SCOUT_MODEL, effort: 'low' })
const surveyPlan = vectors.map((v) => ({ label: `survey:${v.label}`.slice(0, 60), what: `search vector "${v.label}"${/\[DIRECT-ANSWER\]/.test(v.goal || '') ? ' (the DIRECT-ANSWER lane)' : ''}`, prompt: surveyPrompt(v) }))
if (DO_SCHOLARSHIP) surveyPlan.push({ label: 'survey:zotero-library', what: "the sweep of the user's Zotero library", prompt: zoteroSurveyPrompt })
if (PROJECT_DIR) surveyPlan.push({ label: 'survey:local-corpus', what: 'the sweep of the local project files', prompt: localSurveyPrompt })
const surveys = await parallel(surveyPlan.map((j) => () => retryOnce(j.label, () => agent(j.prompt, surveyOpts(j.label)))))
const deadSurveys = surveyPlan.filter((_, i) => !surveys[i])

// Lever 1: dedup the candidate pool in PLAIN CODE before any page is fetched, so the same source
// is never read twice across overlapping vectors.
const poolMap = new Map()
for (const s of surveys.filter(Boolean)) {
  for (const c of s.candidates || []) {
    const k = norm(c.citation) || norm(c.url)
    if (!k) continue
    if (!poolMap.has(k)) poolMap.set(k, c)
    else {
      // keep the richer record; prefer the higher apparent authority. Either way the merged
      // record keeps a URL and a Zotero key if EITHER copy had one (the Zotero copy of a source
      // the web survey also found used to lose its key, and with it the full-text route).
      const cur = poolMap.get(k)
      const rank = { high: 3, medium: 2, low: 1 }
      const [win, lose] = (rank[c.authority] || 0) > (rank[cur.authority] || 0) ? [c, cur] : [cur, c]
      poolMap.set(k, { ...lose, ...win, url: win.url || lose.url, doi: win.doi || lose.doi, zoteroKey: win.zoteroKey || lose.zoteroKey })
    }
  }
}
const pool = [...poolMap.values()]
log(`Survey collected ${pool.length} distinct candidates (search-only, nothing fetched yet).`)

// Must-read sources (1.6.27). A question built around a known set of documents used
// to have them ranked like any other candidate: a 2026-11 lean run on a question about a series
// of OLC opinions read 7 of 54 candidates and never opened three of the opinions the question was
// about. The sources Scope finds NAMED in the question or the notes are read whatever triage
// ranks, outside the read cap, and one that cannot be opened is a headline limit of the memo.
// A named source the survey also found (same string, or same reporter cite) is that candidate;
// otherwise it joins the pool as described, and its reader finds it.
const TRIPLE_KEYS = (x) => [...String(x || '').matchAll(/\b(\d{1,3})\s+([A-Z][A-Za-z.' ]{0,18}?)\s+(\d{1,5})\b/g)].map((m) => `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')} ${m[3]}`)
const mustAll = (plan.mustRead || []).filter((m) => m && typeof m.source === 'string' && m.source.trim())
const mustNamed = mustAll.slice(0, MUST_READ_CAP)
let mustIdx = []
for (const m of mustNamed) {
  const ks = TRIPLE_KEYS(m.source)
  let i = pool.findIndex((c) => norm(c.citation) === norm(m.source))
  if (i < 0 && ks.length) i = pool.findIndex((c) => TRIPLE_KEYS(c.citation).some((k) => ks.includes(k)))
  if (i < 0) {
    i = pool.length
    pool.push({ kind: m.kind || 'other', citation: m.source.trim(), why: m.why || 'named in the question', authority: 'high' })
    poolMap.set(norm(m.source), pool[i])
  }
  pool[i] = { ...pool[i], mustRead: true }
  if (!mustIdx.includes(i)) mustIdx.push(i)
}
if (mustIdx.length) log(`Scope found ${mustIdx.length} source${mustIdx.length === 1 ? '' : 's'} named in the question — read in full whatever triage ranks, outside the read cap.`)

// ---- Phase 3: READ — triage, then fully read each chosen source ONCE -------
// Triage (no tools): pick the READ_CAP candidates most worth a full read. What gets read is the
// memo's evidentiary base, so this judgment call runs on Sonnet, not the scout model. Since 1.6.26
// it also ranks up to REFILL_CAP backups after its picks; a backup is read only when a pick does
// not open.
let selectedIdx = []
let backupIdx = []
const mustDropped = new Set() // a named entry that turned out to be a candidate the survey found
if (pool.length - mustIdx.length > READ_CAP) {
  const triage = await agent(
    `You are triaging search results for a ${OUTPUT} legal memo. From the candidate list, choose the
${READ_CAP} sources MOST worth reading in full${mustIdx.length ? ` IN ADDITION to the entries marked MUST READ, which
are already selected: never return a MUST READ index in your list, and never spend a pick on a
candidate that is the same document as a MUST READ entry. Where another candidate IS the same
document as a MUST READ entry (the survey found it under its full citation), report the pair in
sameAs so that one copy is read` : ''}. Optimize for: directly on-point to the question,
authoritativeness (landmark cases / leading scholarship), and COVERAGE across the distinct issues —
avoid picking five sources that all make the same point. CENTRALITY FIRST: any candidate that
treats the question's NAMED PHENOMENON as its own object (flagged as central/direct-answer in the
survey, or whose title names the phenomenon) MUST be promoted to a full read before broad adjacent
surveys — those direct sources are the ones the memo most needs to read rather than cite from an
abstract; do not leave a plainly on-point title unread while spending reads on adjacent background.
Break ties toward sources whose full text is likely fetchable (SSRN/journal-only links are often
paywalled and fail to open). Return their
indices, best first — and ORDER BY INTERLEAVED COVERAGE: first the single best source for each
distinct issue/era, then each issue's second-best, and so on. If the budget later trims the list
from the end, this ordering loses depth instead of silently zeroing out whole issues or eras.
AFTER those ${READ_CAP}, continue the same list with up to ${REFILL_CAP} BACKUPS, best first. A backup
is read only when one of your picks cannot be opened (paywall, dead link), so among the backups
prefer sources whose full text is likely fetchable, and a backup for an issue whose picks look hard
to open. Never repeat an index.

QUESTION: ${QUESTION}
ISSUES: ${(plan.issues || []).join(' | ')}

CANDIDATES:
${pool.map((c, i) => `[${i}] ${c.mustRead ? '[MUST READ: named in the question] ' : ''}(${c.authority || '?'}) ${c.citation} — ${c.why || ''}`).join('\n')}`,
    { schema: TRIAGE_SCHEMA, label: 'triage', phase: 'Read', model: READ_MODEL, effort: 'low' }
  ).catch(() => null)
  // agent() returns null when the agent dies (it rejects only when the budget is spent), so the
  // .catch alone left `triage.selected` to throw a TypeError after the surveys were paid for.
  // Indices are de-duplicated: a repeated index read the same source twice.
  // A named source the survey also found under another description: read the survey's copy (it
  // has the URL), once. The named entry's own slot is dropped.
  const valid = (i) => Number.isInteger(i) && i >= 0 && i < pool.length
  for (const p of (triage?.sameAs || [])) {
    if (!p || !valid(p.mustRead) || !valid(p.candidate) || p.mustRead === p.candidate) continue
    const at = mustIdx.indexOf(p.mustRead)
    if (at < 0 || mustIdx.includes(p.candidate)) continue
    pool[p.candidate] = { ...pool[p.candidate], mustRead: true }
    mustIdx[at] = p.candidate
    mustDropped.add(p.mustRead)
  }
  const ranked = [...new Set((triage?.selected || []).filter((i) => valid(i) && !mustIdx.includes(i) && !mustDropped.has(i)))]
  selectedIdx = ranked.slice(0, READ_CAP)
  backupIdx = ranked.slice(READ_CAP, READ_CAP + REFILL_CAP)
  if (!triage) log('Triage agent returned nothing — falling back to survey order for the read list.')
}
// With no ranking from triage, survey order supplies the picks and the backups alike.
if (!selectedIdx.length) {
  const rest = pool.map((_, i) => i).filter((i) => !mustIdx.includes(i) && !mustDropped.has(i))
  selectedIdx = rest.slice(0, READ_CAP)
  backupIdx = rest.slice(READ_CAP, READ_CAP + REFILL_CAP)
}
// The named sources go first and are never trimmed.
selectedIdx = [...mustIdx, ...selectedIdx]
// Budget check: trim the read list (worst-ranked first) rather than die before Draft. The floor
// scales with declared issues on historical questions so trimming can't zero out whole eras.
// Degradation events are collected so the run can return an honest exit state (ported from the
// Codex deep-research-cli exit-state contract). `degradation` holds BUDGET cuts (→
// budget_exhausted); `coverageGaps` holds non-budget holes in the record — dead agents, failed
// opens, unrecovered authorities (→ complete_with_limits). Both are returned under `degradation`.
const degradation = []
const coverageGaps = []
const plannedReads = selectedIdx.length
while (selectedIdx.length > Math.max(READ_FLOOR, mustIdx.length) && tight(RESERVE_DRAFT + RESERVE_FINALIZE + selectedIdx.length * PER_READ)) selectedIdx.pop()
if (selectedIdx.length < plannedReads) {
  degradation.push(`reads trimmed ${plannedReads} → ${selectedIdx.length} (budget)`)
  log(`Budget tight — trimmed full reads ${plannedReads} → ${selectedIdx.length} (floor ${READ_FLOOR}).`)
}
const selectedSet = new Set([...selectedIdx, ...mustDropped])
const toRead = selectedIdx.map((i) => pool[i])
log(`Triaged to ${toRead.length} sources for full reads${mustIdx.length ? ` (${mustIdx.length} named in the question)` : ''} (of ${pool.length} candidates; ${backupIdx.length} backup${backupIdx.length === 1 ? '' : 's'} ranked).`)

// Read each selected source exactly once (Lever 1: fetch-once).
const readPrompt = (c, slotKind = 'rd') => `You are extracting from ONE legal source. Fetch and read it, then report.

OVERALL QUESTION: ${QUESTION}
SOURCE TO READ: ${c.citation}
${c.mustRead ? `NAMED IN THE QUESTION: the person asking named this source, and the memo has to deal with it. The
line above may be a description, not a citation: identify the one document it means first (one
WebSearch if needed), and report its precise citation as printed on the document itself.
Set isNamedSource=true only if what you read IS that document. If you could open only something
else (a summary or description of it, a later document quoting it, a different memorandum), report
what you did read in the ordinary fields, with ITS citation, set isNamedSource=false, and say in
fetchNote what you found and where the named document might be.
` : ''}URL: ${c.url || '(none — find it via a single WebSearch, then fetch)'}
${c.zoteroKey ? `ZOTERO KEY: ${c.zoteroKey} — this source is in the user's Zotero library. Load the
Zotero tools (ToolSearch query "select:mcp__zotero__zotero_item_fulltext") and read the full text
from there instead of the web. If that fails, fall back to the web instructions below.` : ''}
INSTRUCTIONS:
- Fetch and read this ONE source. Try the given URL first (or one WebSearch to locate it). If that
  fetch fails, is paywalled, or isn't actually the source, try up to TWO fallbacks, then stop:
  * cases — CourtListener's HTML opinion view, Cornell LII, or Justia;
  * articles — a digital-commons repository copy or the author's faculty page (one WebSearch like
    "<title>" digitalcommons OR site:.edu to locate a mirror).
  HARD CAP: 3 fetch attempts total. Do not browse beyond locating this one source.
- PROBE FIRST when you hold more than one candidate URL (the given one plus a mirror or two):
  test them ALL in ONE Bash call before fetching any —
    python3 "${PROBE}" "<url1>" "<url2>" ...
  It returns, per URL, fetchable true/false, the HTTP status, the host rule that applies (SSRN,
  bepress, HeinOnline and sign-in walls are known blocks) and a Wayback snapshot URL when one
  exists. Fetch only what it marks fetchable (or the snapshot). A URL it marks not fetchable
  counts as one of your attempts without a fetch; do not try variants of it.
- ACCESS DISCIPLINE: use only WebSearch, WebFetch, and the capped fetcher below. NEVER use
  browser-automation tools, library proxies, SSO/login flows, or PDF-download acrobatics to get
  past a paywall or bot wall (HeinOnline, WAF-protected repositories, publisher sites) —
  a paywalled source is a legitimate opened=false with the paywall named in fetchNote.
- PDF URLs: do NOT WebFetch them. Run the capped fetcher instead, via the Bash tool (if Bash isn't
  loaded, first run ToolSearch with query "select:Bash"):
    python3 "${FETCH_PAGE}" "<url>"
  It enforces a hard size cap and extracts the text; if it refuses (too big / unextractable),
  count that as a failed attempt and move to a fallback.
- LOCAL FILES: if the URL is an absolute file path (starts with "/"), do not use the web at all —
  read it with the Read tool (load via ToolSearch "select:Read" if needed) and set opened=true.
  A local AI-research memo is a MAP, not authority: extract which authorities it identifies as
  central (into keyCited) and, into proposition, a RECONCILIATION SUMMARY — its thesis in one
  sentence, any strong frequency/priority/universal claims it makes ("first", "overwhelmingly",
  "never"), and any corrections or caveats it has already established (into limitation). Say in
  fetchNote that this is a local research memo, not citable authority. This lets the draft build
  on prior work instead of silently re-asserting claims it already qualified.
- A PDF WITH NO TEXT LAYER (a scan; the capped fetcher says it has no extractable text): do not
  give up and do not sample a few pages. Save it to a temporary file and read it as page images
  with the Read tool and its pages parameter (load Read via ToolSearch "select:Read"): every page
  when the document is short, and for a long one every page that bears on the question.
- READ THE DOCUMENT ITSELF. For a court opinion, read its text (CourtListener, LII, Justia, or
  a court's own site). An analysis tool's answer about
  the opinion is a way to FIND a passage, not a read of the opinion.
- readBasis: report HOW you read it, honestly. "full-text" = you had the whole document in its own
  words. "partial" = only some pages or an excerpt (say which, and why, in readBasisNote).
  "analysis-tool" = you had only another model's or tool's account of it (name the tool in
  readBasisNote). opened=true with readBasis "partial" or "analysis-tool" is an honest answer and
  far better than calling it a full read.
- Extract: the precise citation, the key proposition it establishes, ONE short verbatim quote that
  supports it, and a pinpoint cite. Set opened=true.
- PASSAGES: besides the one quote, return up to ${c.mustRead ? 8 : 3} verbatim passages that carry the
  source's reasoning on the question (its rule, its reasons, its limits, what it says of the
  other authorities). Each gets ITS OWN pinpoint, one page and not a range, and its speaker:
  whose words they are. For a case that means which opinion the passage sits in (the opinion of
  the court and its author, a concurrence, a dissent), checked against the heading the passage
  falls under, not assumed. The memo will quote from these and attribute them by this field.
- KEEP THE TEXT: when you had the source's text in a file (the capped fetcher with --out, a saved
  download), keep the file, named as TEMPORARY FILES says, and return its path in textFile. A
  script checks the memo's quotations against it afterward. Do not write a file by hand to do
  this, and leave textFile empty when you read page images or a tool's output.
- Also extract (one line each, ONLY from text you actually read — leave empty otherwise):
  * posture — is the proposition a holding, dicta, alternative reasoning, an ARGUENDO concession
    or assumption ("conceding that..."), a concurrence, a dissent, or a NONPRECEDENTIAL
    disposition (equally divided affirmance, plurality)? Misattributing a dissent's language to
    the court, or an arguendo concession to a holding, is a classic error — check whose opinion
    the passage sits in before quoting.
  * bearing — how the source bears on the question itself: direct answer / assumes the premise /
    process-only / adjacent doctrine or clause / background.
  * limitation — the strongest limitation, qualification, or adverse reading visible in the source.
  * separateOpinions — for cases: notable concurrences/dissents and their point.
  * significance — what this source ADDS to the doctrine or debate (new test, narrowing, era
    shift, key rival account).
- Also report in keyCited up to 5 authorities THIS source itself most relies on — copy their
  citations as printed in the text; skip any you can't read directly off the page.
- If every attempt fails, set opened=false and explain in fetchNote — carry over the citation and
  one-line relevance from the search snippet ONLY. Do NOT supply a proposition, holding, quote, or
  pin cite from memory; leave them empty.
- Never invent anything. Verbatim means verbatim.
${tempFiles(slotOf(slotKind, `${c.citation || ''}|${c.url || ''}`))}
${READ_CITE}
${SOURCES}`

phase('Read')
const readAgent = (c) => agent(readPrompt(c), {
  label: `read:${(c.citation || c.url || '').slice(0, 50)}`,
  phase: 'Read',
  schema: READ_SCHEMA,
  model: READ_MODEL,
  effort: 'low',
})
const readOne = (c) => () => retryOnce(`read:${(c.citation || c.url || '').slice(0, 50)}`, () => readAgent(c))
const readResults = await parallel(toRead.map(readOne))
// Replacement reads (1.6.26). A pick that did not open (opened=false, or a reader that died twice)
// used to leave its slot empty: the memo got fewer full reads than planned, and nothing tried the
// next-best candidate. Each round reads as many of triage's backups as there are missing reads,
// within REFILL_CAP and the budget; a second round covers backups that also failed. A pick that
// did not open is still reported (it stays in the findings as unread, and as a coverage gap).
const READ_TARGET = toRead.length
let refilled = 0
for (let round = 1; round <= 2; round++) {
  const openedSoFar = readResults.filter((r) => r && r.opened).length
  const want = Math.min(READ_TARGET - openedSoFar, REFILL_CAP - refilled, backupIdx.length)
  if (want <= 0) break
  let n = want
  while (n > 0 && tight(RESERVE_DRAFT + RESERVE_FINALIZE + n * PER_READ)) n--
  if (n) log(`${READ_TARGET - openedSoFar} of ${READ_TARGET} planned reads did not open — reading ${n} backup source${n === 1 ? '' : 's'} (round ${round}).`)
  if (n < want) {
    degradation.push(`${want - n} replacement read${want - n === 1 ? '' : 's'} not attempted (budget)`)
    log(`Budget tight — ${want - n} replacement read${want - n === 1 ? '' : 's'} not attempted.`)
  }
  if (!n) break
  const batch = backupIdx.splice(0, n)
  for (const i of batch) selectedSet.add(i)
  toRead.push(...batch.map((i) => pool[i]))
  readResults.push(...(await parallel(batch.map((i) => readOne(pool[i])))))
  refilled += n
  if (n < want) break
}
// A second try for a source the question names (first live run, 2026-11-30: the reader for the 1971
// Rehnquist memorandum hit a scanned PDF with no text layer and came back with a summary held in
// another archive; a later agent read three of the memorandum's nine pages). A named source that
// was not opened, turned out to be a different document, or was read only in part or through an
// analysis tool gets ONE more reader with a wider search and a higher fetch cap. What the first
// reader did open is kept as an ordinary finding.
const namedScore = (r) => (!r || !r.opened ? -1 : r.isNamedSource === false ? 0 : 1 + (BASIS_RANK_EARLY[r.readBasis] !== undefined ? BASIS_RANK_EARLY[r.readBasis] : 2))
const extraReads = []
let namedRetries = 0
{
  const need = toRead.slice(0, mustIdx.length).map((c, i) => ({ c, i })).filter(({ i }) => namedScore(readResults[i]) < 3)
  let n = need.length
  while (n > 0 && tight(RESERVE_DRAFT + RESERVE_FINALIZE + n * PER_READ)) n--
  if (n < need.length) degradation.push(`${need.length - n} source${need.length - n === 1 ? '' : 's'} named in the question not given a second read attempt (budget)`)
  if (n) {
    log(`${need.length} source${need.length === 1 ? '' : 's'} named in the question not read in full — one more attempt at ${n === need.length ? 'each' : n} with a wider search.`)
    const why = (r) => !r ? 'died without reporting'
      : !r.opened ? `could not open it${r.fetchNote ? ` (${r.fetchNote})` : ''}`
        : r.isNamedSource === false ? `could open only a different document (${r.citation || 'not identified'})${r.fetchNote ? `; its note: ${r.fetchNote}` : ''}`
          : `read it only ${r.readBasis === 'analysis-tool' ? "through an analysis tool's account" : 'in part'}${r.readBasisNote ? ` (${r.readBasisNote})` : ''}${r.url ? `, at ${r.url}` : ''}`
    const retryPrompt = (c, old) => `${readPrompt(c, 'nr')}

SECOND ATTEMPT AT A SOURCE NAMED IN THE QUESTION. A first reader ${why(old)}. Try harder, still
bounded. This overrides the caps above for this one source: up to THREE WebSearches with varied
phrasings (the title in quotation marks, the author and date, the issuing office) and up to FIVE
fetch attempts. Look where such documents live: the issuing court's or agency's own site and
reading room, govinfo, CourtListener, a presidential library, a FOIA collection (the Knight First
Amendment Institute's OLC opinions, the Federation of American Scientists), HathiTrust, or a
congressional hearing record that reprints it. If the first reader named a copy it could not
fully read, start with that copy. A scanned PDF must be read as page images, every page (the
instruction above). Report readBasis and isNamedSource exactly as they are.`
    const rs = await parallel(need.slice(0, n).map(({ c, i }) => () => agent(retryPrompt(c, readResults[i]), {
      label: `named-retry:${(c.citation || '').slice(0, 50)}`,
      phase: 'Read',
      schema: READ_SCHEMA,
      model: READ_MODEL,
      effort: 'medium',
    })))
    namedRetries = n
    rs.forEach((r, j) => {
      const { i } = need[j]
      const old = readResults[i]
      if (r && namedScore(r) > namedScore(old)) {
        if (old && old.opened) extraReads.push(old)
        readResults[i] = r
      }
    })
  }
}
// Selected sources whose reader died twice. They used to vanish: dropped from the read results
// and, being "selected", excluded from the unread leads too, so triage's top pick could be
// missing from the draft's findings with the run still "complete" (2026-11-15 review). They are
// carried as unread leads and counted as a coverage gap.
const deadReads = toRead.filter((_, i) => !readResults[i])
// The named sources are the first mustIdx.length entries of toRead (never trimmed). Each one that
// was not opened is a headline limit: the memo is about a source nobody read.
const mustReport = toRead.slice(0, mustIdx.length).map((c, i) => {
  const r = readResults[i]
  if (r && !(r.opened && r.isNamedSource === false)) r.mustRead = true
  else if (r) r.readInPlaceOf = c.citation
  // A reader that could open only a different document (first live run, 2026-11-30: a Ford Library
  // summary in place of the 1971 Rehnquist memorandum, reported in the citation field as "NOT the
  // named source") read something, but not the source the question names.
  const other = !!(r && r.opened && r.isNamedSource === false)
  return {
    source: c.citation,
    citation: r && r.opened && !other ? r.citation : '',
    opened: !!(r && r.opened) && !other,
    basis: r && r.opened && !other ? (BASIS_RANK_EARLY[r.readBasis] !== undefined ? r.readBasis : 'full-text') : 'unread',
    basisNote: (r && r.readBasisNote) || '',
    note: !r ? 'the reading agent failed twice' : other ? `the reader could open only a different document: ${r.citation || '(not identified)'}${r.fetchNote ? ` — ${r.fetchNote}` : ''}` : (r.fetchNote || ''),
  }
})
const mustMissed = mustReport.filter((m) => !m.opened)
if (mustAll.length > mustNamed.length) coverageGaps.push(`the question names ${mustAll.length} sources; only the first ${MUST_READ_CAP} were guaranteed a read`)
for (const m of mustMissed) coverageGaps.push(`A SOURCE NAMED IN THE QUESTION WAS NOT READ: ${m.source}${m.note ? ` (${m.note})` : ''}`)
const mustWeak = mustReport.filter((m) => m.opened && m.basis !== 'full-text')
const weakWord = (m) => (m.basis === 'analysis-tool' ? "KNOWN ONLY THROUGH AN ANALYSIS TOOL'S ACCOUNT" : 'READ ONLY IN PART')
for (const m of mustWeak) coverageGaps.push(`A SOURCE NAMED IN THE QUESTION WAS ${weakWord(m)}: ${m.source}${m.basisNote ? ` (${m.basisNote})` : ''}`)
if (mustReport.length) log(`Sources named in the question: ${mustReport.length - mustMissed.length} of ${mustReport.length} read.`)

// Findings = the fully-read sources, PLUS the un-selected candidates carried as unread leads
// (Lever 2: breadth without paying to fetch them — the draft may mention, but must hedge, these).
const readFindings = [...readResults.filter(Boolean), ...extraReads]
// Citation-network harvest: authorities the fully-read sources themselves rely on. Nearly free —
// the reader already had the text in context — and approximates Westlaw's cited-reference
// expansion. These join the unread-leads pool (hedged in the draft, cite-checked if cited).
const citedWithin = []
for (const f of readFindings.filter((r) => r.opened)) {
  for (const kc of (f.keyCited || []).slice(0, 5)) {
    const k = norm(kc)
    if (!k || poolMap.has(k) || citedWithin.some((c) => norm(c.citation) === k)) continue
    citedWithin.push({
      kind: 'other',
      citation: kc,
      why: `relied on by ${f.citation}`,
      proposition: `relied on by ${f.citation} (not independently read)`,
      opened: false,
    })
  }
}
const poolLeads = pool
  .filter((_, i) => !selectedSet.has(i))
  .map((c) => ({ ...c, proposition: c.why || '', opened: false }))
const deadReadLeads = deadReads.map((c) => ({ ...c, proposition: c.why || '', opened: false, fetchNote: 'selected for a full read, but the reading agent failed twice — unread' }))
// The harvest gets its own share of the lead slots. It used to be appended after the pool's
// leftovers and then cut at LEADS_CAP, and the leftovers alone usually filled the cap (40
// candidates less 8 reads is 32 against a cap of 16), so the harvested authorities never reached
// the draft while the log said they were carried (2026-11-15 review). A third of the slots are
// kept for them, taken round-robin across the read sources so one source cannot fill the share.
const harvestBySource = new Map()
for (const h of citedWithin) { if (!harvestBySource.has(h.why)) harvestBySource.set(h.why, []); harvestBySource.get(h.why).push(h) }
const harvestOrdered = []
for (let r = 0; harvestOrdered.length < citedWithin.length; r++) for (const list of harvestBySource.values()) if (list[r]) harvestOrdered.push(list[r])
const HARVEST_SLOTS = Math.min(harvestOrdered.length, Math.ceil(LEADS_CAP / 3))
const harvestLeads = harvestOrdered.slice(0, HARVEST_SLOTS)
const leads = [...deadReadLeads, ...poolLeads.slice(0, Math.max(0, LEADS_CAP - HARVEST_SLOTS - deadReadLeads.length)), ...harvestLeads]
const findings = [...readFindings, ...leads]
// How each opened source was read (first live run, 2026-11-30: two named D.C. Circuit opinions were
// "read" only through a research tool's analysis of them, and three pages of a nine-page scanned memorandum,
// and all of it counted as read in full). A reader that says nothing is taken at its word as a
// full read, as before.
const BASIS_RANK = { 'full-text': 2, 'partial': 1, 'analysis-tool': 0 }
const basisOfFinding = (f) => (f && f.opened ? (BASIS_RANK[f.readBasis] !== undefined ? f.readBasis : 'full-text') : 'unread')
const BASIS_LABEL = (f) => {
  const b = basisOfFinding(f)
  const note = f.readBasisNote ? `: ${f.readBasisNote}` : ''
  if (b === 'partial') return `(read IN PART only${note}. Say so in its footnote, and rest nothing on a part that was not read)`
  if (b === 'analysis-tool') return `(NOT read: known only through an analysis tool's account${note}. Treat like an unread source, except that a verbatim quote the tool returned as a quote may be used; say so in its footnote)`
  return '(read in full)'
}
const openedCount = readFindings.filter((f) => f.opened).length
log(`Read ${openedCount} of ${READ_TARGET} planned sources in full${refilled ? ` (${refilled} replacement read${refilled === 1 ? '' : 's'} attempted)` : ''}; carrying ${leads.length} unread leads (${harvestLeads.length} of ${citedWithin.length} harvested from within read sources${deadReads.length ? `; ${deadReads.length} selected source(s) unread after a reader failure` : ''}).`)

// ---- Phase 4: draft the memo from findings --------------------------------
const memoFormat =
  OUTPUT === 'practitioner'
    ? `PRACTITIONER structure:
1. **Question Presented**  2. **Brief Answer** (bottom line + confidence)
3. **Facts / Assumptions**  4. **Discussion** (by issue; IRAC: rule from controlling authority,
   application, candid treatment of counterarguments and contrary authority)  5. **Conclusion**`
    : `ACADEMIC structure:
1. **Introduction & Question**  2. **Background / Doctrinal Landscape**
3. **Analysis** (synthesize the authorities and scholarly debate; who argues what; tensions and
   open questions; strongest positions on each side)  4. **Assessment**
5. **Conclusion & Avenues for Further Work** — use footnote-style numbered citations.`

// A finding's URL line (1.6.44): its address when that is a web address; otherwise the doi.org
// address of its DOI; otherwise nothing, so the Draft is never shown a local path to link.
const bundleUrl = (f) => webAddress(f.url) || (doiOf(f.doi) ? `https://doi.org/${doiOf(f.doi)}` : '')
const bundle = findings
  .map(
    (f, i) =>
      `[${i}] ${f.citation} ${f.opened ? BASIS_LABEL(f) : '(from search extract — UNREAD)'}${f.mustRead ? ` [NAMED IN THE QUESTION${f.opened ? '' : ': it could NOT be opened, so say so where the memo would have discussed it'}]` : ''}${f.readInPlaceOf ? ` [READ IN PLACE OF A SOURCE NAMED IN THE QUESTION, which could NOT be opened: ${f.readInPlaceOf}. Say in the memo that the named source itself was not read, and never cite this document as if it were that one]` : ''}\n  URL: ${bundleUrl(f)}\n  Kind: ${f.kind || '?'} ${f.court || ''} ${f.year || ''}\n  Proposition: ${f.proposition}\n  Holding: ${f.holding || '(n/a)'}\n  Quote: ${f.quote || '(none)'} ${f.pincite ? '@ ' + f.pincite : ''}${
        f.posture ? `\n  Posture: ${f.posture}` : ''
      }${f.bearing ? `\n  Bearing on the question: ${f.bearing}` : ''}${f.limitation ? `\n  Limitation/adverse: ${f.limitation}` : ''}${
        f.separateOpinions ? `\n  Separate opinions: ${f.separateOpinions}` : ''
      }${f.significance ? `\n  Adds: ${f.significance}` : ''}${
        (f.passages || []).filter((x) => x && x.quote).slice(0, 8).map((x) => `\n  Passage [${x.speaker || 'speaker not stated'}]${x.pincite ? ` @ ${x.pincite}` : ''}: "${x.quote}"${x.point ? ` (${x.point})` : ''}`).join('')}`
  )
  .join('\n\n')

phase('Draft')
const draft = await must('Draft', () => agent(
  `You are a meticulous legal writer drafting a research memo for a law professor.

QUESTION: ${QUESTION}
JURISDICTION: ${plan.jurisdiction || JURISDICTION}
RESEARCH AS OF: ${AS_OF}

RULES:
- Build the memo ONLY from the findings below. Do NOT add any case, statute, quote, or article
  from memory.
- Lean on the authorities marked "(read in full)". You MAY cite an "(UNREAD)" search-extract source
  for breadth, but hedge it ("reportedly" / "per its abstract") and NEVER attribute a verbatim quote
  or a pin cite to an unread source.
- Distinguish holdings from dicta; note binding vs. persuasive authority. Findings carry Posture /
  Bearing / Limitation / Separate-opinions / Adds fields where the reader captured them — USE
  them: they are what lets the memo label dicta as dicta, qualify a rule, and weigh rival strands.
  In particular, a finding whose bearing is "process-only", "assumes the premise", or "adjacent
  doctrine or clause" must not carry a threshold or definitional claim, and a posture of
  "arguendo" or "nonprecedential disposition" must be presented as exactly that.
- A finding whose fetchNote marks it a LOCAL RESEARCH MEMO is a map, not authority: you may use it
  to structure coverage, but cite the underlying authorities, never the memo itself.
- Candid about contrary authority and weaknesses; thoughtful analysis over advocacy.
- QUOTATIONS: quote only words that appear in a finding's Quote or one of its Passages, exactly as
  given, with that passage's own pinpoint. A Passage names its speaker. Words from a concurrence
  or a dissent are attributed to it in the sentence and in the citation's parenthetical; words
  from the opinion of the court never carry a separate-opinion parenthetical; words the source
  is itself quoting are attributed to whom it quotes. Where the findings give no passage for a
  point, state the point in your own words with the citation and no quotation marks.
- ${BODY_RULE}
- FOOTNOTES in a footnoted memo: number them 1, 2, 3 in the order they first appear, one number
  per note (no 3a, 3b), and give a pinpoint page for a quotation, never a range of ten pages.
- A finding marked [NAMED IN THE QUESTION] is a source the person asking pointed to. The memo
  must deal with each one by name. One that could not be opened is not skipped and not described
  from memory: say in the text that this run could not read it.

SKELETON BEFORE PROSE (do this FIRST; return it via the skeleton field):
Before writing any prose, build the analytical skeleton — for each issue: the conclusion, the
governing rule/synthesis, the support (which finding [indices] establish it), the application,
and the counter-authority — every load-bearing line tagged to the specific finding index +
citation it rests on, with "(UNREAD)" hedges carried onto the tag. Where a line has NO finding
to rest on, mark it "GAP: <what would support it>" — those become missingAuthorities and a
noted gap in the memo, never smoothed-over prose. Fluent prose is where unsupported analysis
hides; the skeleton forces every claim to name its authority BEFORE the writing starts. Then
write the memo FROM the skeleton: if a conclusion you're writing has no skeleton line, stop —
add the line (with its authority) or hedge the claim as unsupported. Return the skeleton as
compact bullets (not prose) in the skeleton field.
Calibrate depth like a budget: explanation in proportion to a skeptical reader's doubt on THAT
point. Spend it on the few outcome-determinative or contested points; compress the easy and
undisputed ones to a sentence. Equal depth on every point is mis-calibrated by definition.

${METHOD_BRIEF}

TITLE: the memo's first line is a level-one Markdown heading that names the memo's subject in
a few words (for example "# Venue for Claims Against Federal Officers"). It is never the bare
word "Memorandum" or "Research Memo", and no "MEMORANDUM" line stands above it. A To/Date/Re
block, if you write one, goes under that heading. The heading and that block carry no link.

${memoFormat}
${BLUEBOOK_LINKS}

After the memo:
- List EVERY authority you actually cited (citedAuthorities). Mark loadBearing=true on the
  authorities the core analysis genuinely rests on — those get the heaviest cite-check.
- If an authority the memo NEEDS is missing from the findings, do NOT invent or cite it — name it
  in missingAuthorities (at most ${GAPFILL_CAP}, most important first, each specific enough for one
  targeted retrieval: a case name, an article, a statute). Note the gap in the memo text itself.

=== FINDINGS ===
${bundle || '(none)'}

Return the memo draft (Markdown), the cited authorities, and any missing authorities.`,
  withMainModel({ schema: DRAFT_SCHEMA, phase: 'Draft', effort: 'high' })
))

const cited = (draft.citedAuthorities || []).filter((c) => c && c.citation)

// ---- Phase 4.25 (deep only): adversarial thesis calibration ----------------------------------
// Cite-checking catches false statements about sources; it cannot catch true findings assembled
// into unsupported generalizations. Deep runs get one bounded calibration pass on the draft —
// quantifiers, selection effects, source roles, boundary dates, rival readings — working from the
// draft alone (compact input; no re-reading of the corpus). Lean runs rely on the calibration
// rules already injected into the Draft prompt plus the Finalize audit. The reviewer returns
// edits (2026-11-16), not a second copy of the draft: same model as before, a fraction of the
// output, and no chance of the draft coming back shortened.
const calibrationUnapplied = []
if (DEEP && !tight(RESERVE_FINALIZE + 35_000)) {
  const cal = await agent(
    `You are an adversarial calibration reviewer for a legal research memo. Do NOT re-research, add,
or remove authorities. Your only job is to make the memo's CLAIMS match its EVIDENCE. Audit the
draft below and return edits (same structure, lightest touch) fixing:
1. QUANTIFIERS: every "first/last/only/never/always/settled/overwhelmingly/dominant/rare/erased/
   dead" — was the research designed to support that? If not, downgrade to sample-scoped language
   ("in the leading cases reviewed", "the earliest clean statement found in this research").
2. SELECTION EFFECTS: does any era-level or frequency claim rest on a sample of contested/famous
   cases? Add the caveat or narrow the claim.
3. SOURCE ROLES: is any process-only, arguendo, assumed, adjacent-doctrine, concurrence/dissent,
   or nonprecedential authority silently carrying a holding-weight or threshold claim? Fix the
   characterization in place.
4. BOUNDARY DATES: is out-of-period material counted as in-period evidence? Label it epilogue.
5. RIVAL READINGS: for the memo's central thesis, is there a plausible rival synthesis of the SAME
   findings the memo doesn't address? If so, add a short acknowledgment — do not rewrite the thesis.
Preserve every citation, quote, and pincite exactly as written. If nothing needs fixing in a
section, leave it untouched.

${EDIT_RULES}

QUESTION: ${QUESTION}

=== DRAFT ===
${draft.memoDraft || ''}`,
    withMainModel({ schema: EDITS_SCHEMA, label: 'calibrate:thesis', phase: 'Draft', effort: 'high' })
  ).catch(() => null)
  if (cal && Array.isArray(cal.edits) && cal.edits.length) {
    const r = await applyWithRepair(draft.memoDraft, cal.edits, 'calibration', 'Draft')
    draft.memoDraft = r.text
    if (r.failed.length) calibrationUnapplied.push(...r.failed)
    log(r.rejected
      ? 'Deep calibration edits discarded — keeping the draft as written.'
      : `Deep calibration: ${r.applied} edit${r.applied === 1 ? '' : 's'} applied to the draft${r.failed.length ? `, ${r.failed.length} could not be located` : ''}.`)
  } else if (cal) {
    log('Deep calibration found nothing to change.')
  }
}

// ---- Phase 4.5: bounded gap-fill — only when the draft itself says the record is thin ---------
let missing = (draft.missingAuthorities || []).filter(Boolean).slice(0, GAPFILL_CAP)
if (missing.length && tight(RESERVE_FINALIZE + missing.length * PER_READ)) {
  degradation.push(`gap-fill skipped for ${missing.length} flagged authorities (budget)`)
  log(`Budget tight — skipping gap-fill for ${missing.length} flagged authorities (draft already notes the gaps).`)
  missing = []
}
let gapFindings = []
if (missing.length) {
  log(`Draft flagged ${missing.length} missing authorities — one targeted retrieval each.`)
  const gapPrompt = (m, retry) => `A legal memo draft needs an authority the research did not capture:

NEEDED: ${m}
OVERALL QUESTION: ${QUESTION}

- ${retry
    ? `A first retrieval attempt FAILED. Try harder but stay bounded: up to THREE WebSearches with
  varied phrasings (author name, title fragment, reporter/docket guess), checking digital-commons
  repositories and author faculty pages for article mirrors. Then fetch the best hit ONCE`
    : 'ONE WebSearch to locate it, then WebFetch it ONCE'} and extract per the schema (precise
  citation, key proposition, one short verbatim quote, pinpoint cite; opened=true).
- If you cannot find or confirm it, set opened=false and say so in fetchNote. NEVER invent a
  citation, quote, or pin cite — an honest miss is fine; the draft already notes the gap.
${tempFiles(slotOf(retry ? 'gapr' : 'gap', m))}
${READ_CITE}
${SOURCES}`
  const gapJob = (m, retry) => () =>
    agent(gapPrompt(m, retry), {
      label: `gapfill${retry ? '-retry' : ''}:${m.slice(0, 40)}`,
      phase: 'Read',
      schema: READ_SCHEMA,
      model: READ_MODEL,
      effort: 'low',
    })
  const round1 = await parallel(missing.map((m) => gapJob(m, false)))
  const misses = []
  round1.forEach((f, i) => {
    if (f && f.opened && f.citation) gapFindings.push(f)
    else misses.push(missing[i])
  })
  // One bounded retry wave for the misses — wider search strategy, same per-agent caps.
  if (misses.length && !tight(RESERVE_FINALIZE + misses.length * PER_READ)) {
    log(`Gap-fill round 1 recovered ${gapFindings.length}/${missing.length}; retrying ${misses.length} with a wider search.`)
    const round2 = await parallel(misses.map((m) => gapJob(m, true)))
    gapFindings.push(...round2.filter((f) => f && f.opened && f.citation))
  }
  log(`Gap-fill recovered ${gapFindings.length} of ${missing.length}.`)
}

// ---- Which cited authorities did a reader open? ------------------------------------------------
// Matched on the reporter cite, not the whole string (second live run, 2026-11-16): a reader
// returns its citation with pincites, a parallel cite or an opinion parenthetical
// ("364 U.S. 587, 596-97", "595 U.S. 360 (2022) (Kavanaugh, J., concurring…)"), the Draft cites
// the bare case, and on whole-string equality four of eight read opinions lost the tag and were
// reported as load-bearing authorities checked at citation level only. A citation with no
// reporter cite (an article, a statute) still matches on the normalized string.
const CITE_TRIPLE = /\b(\d{1,3})\s+(U\.\s?S\.|S\.\s?Ct\.|L\.\s?Ed\.(?:\s?2d)?|F\.(?:\s?(?:2d|3d|4th))?|F\.\s?Supp\.(?:\s?[23]d)?|F\.\s?App'?x|B\.R\.|So\.(?:\s?[23]d)?|P\.(?:\s?[23]d)?|A\.(?:\s?[23]d)?|N\.[EW]\.(?:\s?[23]d)?|S\.[EW]\.(?:\s?[23]d)?|N\.Y\.S\.(?:\s?[23]d)?|Cal\.\s?(?:App\.\s?)?[2-5]th)\s+(?:\([^)]{1,20}\)\s+)?(\d{1,5})\b/g
const citeKeys = (s) => [...String(s || '').matchAll(CITE_TRIPLE)].map((m) => `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')} ${m[3]}`)
const readKeys = new Set()
for (const f of readFindings.filter((f) => f.opened)) {
  readKeys.add(norm(f.citation))
  for (const k of citeKeys(f.citation)) readKeys.add(k)
}
const wasReadThisRun = (citation) => readKeys.has(norm(citation)) || citeKeys(citation).some((k) => readKeys.has(k))
// The best basis on which any reader opened this citation (the same matching as wasReadThisRun).
const readBasisFor = (citation) => {
  const ks = citeKeys(citation)
  const hits = readFindings.filter((f) => f.opened && (norm(f.citation) === norm(citation) || citeKeys(f.citation).some((k) => ks.includes(k))))
  if (!hits.length) return 'full-text'
  return hits.map(basisOfFinding).sort((a, b) => BASIS_RANK[b] - BASIS_RANK[a])[0]
}

// ---- Phase 4.6 (opt-in, args.readCited): read what the draft cites --------------------------
// The draft may cite a source no reader opened, hedged, on the strength of a search result. A lean
// run in 2026-11 cited 44 authorities and had read 7. With readCited set, each such authority (the
// load-bearing ones, or all of them) gets one reader AFTER the draft, which is told what the memo
// says the source establishes and reports whether the source supports it. The results go to the
// passes that already change the memo after the draft: one that does not support the memo's
// statement, or supports it only with a qualification, changes what the memo can claim and goes to
// the session-model call-in; one that supports it only loses its hedge, in Finalize.
// The readers come after the draft, so the Draft prompt is no larger than before.
const CITED_READ_SCHEMA = {
  ...READ_SCHEMA,
  properties: {
    ...READ_SCHEMA.properties,
    support: {
      type: 'string',
      enum: ['supports', 'supports-with-qualification', 'does-not-support', 'not-addressed'],
      description: 'does the source, as you read it, support what the memo says it establishes? leave empty if you could not open it',
    },
    supportNote: {
      type: 'string',
      description: 'one or two sentences: what the source actually says on the point, with the pincite; for anything other than "supports", what the memo should say instead',
    },
  },
}
// Same source? A reader may come back with a different reporter cite than the draft's (the search
// result had the volume wrong, or the reader opened another case). Then the draft's citation was
// not read, and the cite-check must do its full existence check on it.
const sameSource = (a, b) => {
  const ka = citeKeys(a), kb = citeKeys(b)
  return !ka.length || !kb.length || ka.some((k) => kb.includes(k))
}
const citedReads = new Map() // index in `cited` -> what the reader returned (opened sources only)
const citedUnread = cited.map((c, i) => ({ c, i })).filter(({ c }) => !wasReadThisRun(c.citation))
let citedReadsAttempted = 0
let citedReadsFailed = 0
if (READ_CITED !== 'off' && citedUnread.length) {
  const seen = new Set()
  const inScope = citedUnread
    .filter(({ c }) => READ_CITED === 'all' || c.loadBearing)
    .filter(({ c }) => { const k = citeKeys(c.citation)[0] || norm(c.citation); if (seen.has(k)) return false; seen.add(k); return true })
    .sort((a, b) => (b.c.loadBearing ? 1 : 0) - (a.c.loadBearing ? 1 : 0)) // the ones the memo rests on first
  const want = Math.min(inScope.length, READ_CITED_CAP)
  if (inScope.length > want) coverageGaps.push(`${inScope.length - want} cited authorit${inScope.length - want === 1 ? 'y' : 'ies'} beyond the ${READ_CITED_CAP}-read limit of the read-what-you-cite pass were not read`)
  // Asked for by the user, so with no user budget the soft cap grows to cover it, as it does for
  // the cite-check. With a user budget the pass is trimmed to what fits.
  if (!budget.total && want) {
    SOFT_CAP += want * PER_READ
    log(`Soft cap raised by ${want * PER_READ} output tokens to cover reading ${want} cited authorit${want === 1 ? 'y' : 'ies'} (now ${SOFT_CAP}).`)
  }
  let n = want
  while (n > 0 && tight(RESERVE_FINALIZE + n * PER_READ)) n--
  if (n < want) {
    degradation.push(`${want - n} cited authorit${want - n === 1 ? 'y' : 'ies'} not read after drafting (budget)`)
    log(`Budget tight — ${want - n} of the ${want} cited authorities to be read after drafting were not attempted.`)
  }
  const batch = inScope.slice(0, n)
  if (batch.length) {
    log(`Reading ${batch.length} cited authorit${batch.length === 1 ? 'y' : 'ies'} the draft cites unread (${READ_CITED === 'all' ? 'every cited authority' : 'the load-bearing ones'}; ${citedUnread.length} of ${cited.length} cited were unread).`)
    // The search pool may hold the URL or the Zotero key the draft's own entry lacks.
    const poolFor = (c) => {
      const ks = citeKeys(c.citation)
      return pool.find((p) => norm(p.citation) === norm(c.citation)) || (ks.length ? pool.find((p) => citeKeys(p.citation).some((k) => ks.includes(k))) : undefined)
    }
    const citedReadPrompt = (c) => {
      const p = poolFor(c) || {}
      return `${readPrompt({ kind: c.kind || p.kind, citation: c.citation, url: c.url || p.url, zoteroKey: p.zoteroKey }, 'rc')}

THE MEMO ALREADY CITES THIS SOURCE, UNREAD. A draft memo cites it on the strength of a search
result or another source's description; nobody has opened it. Besides the fields above, report:
- support: does the source, as you read it, support what the memo says it establishes?
  "supports" — it says that, in the opinion or section the memo attributes it to.
  "supports-with-qualification" — true only with a limit, condition or narrower scope that the
  memo's statement leaves out, or the passage is dicta, a concurrence or a dissent.
  "does-not-support" — the source says something else or the opposite.
  "not-addressed" — the source is real but does not speak to the point.
- supportNote: one or two sentences on what the source actually says on the point, with the
  pincite; for anything other than "supports", what the memo should say instead.
Leave both empty if you could not open the source.
WHAT THE MEMO SAYS IT ESTABLISHES: ${c.proposition || '(the draft gave no proposition; judge against the overall question)'}`
    }
    const citedLabel = (c) => `cited-read:${(c.citation || '').slice(0, 50)}`
    const results = await parallel(batch.map(({ c }) => () => retryOnce(citedLabel(c), () => agent(citedReadPrompt(c), {
      label: citedLabel(c),
      phase: 'Read',
      schema: CITED_READ_SCHEMA,
      model: READ_MODEL,
      effort: 'low',
    }))))
    citedReadsAttempted = batch.length
    results.forEach((r, j) => { if (r && r.opened) citedReads.set(batch[j].i, r) })
    citedReadsFailed = batch.length - citedReads.size
    if (citedReadsFailed) coverageGaps.push(`${citedReadsFailed} cited authorit${citedReadsFailed === 1 ? 'y' : 'ies'} could not be opened for the read after drafting — still cited from a search result, and hedged`)
    log(`Read after drafting: ${citedReads.size} of ${batch.length} opened.`)
  }
}

// ---- Phase 5: verify ONLY the cited authorities (+ gap-fill finds) ---------
phase('Verify')
// gi = stable global index used to join verdicts back to authorities. wasRead marks authorities a
// research agent already opened and quoted THIS run — cite-checkers skip existence re-confirmation
// for those and spend their effort on citation format + negative treatment.
const toVerify = [
  ...cited.map((c, i) => (citedReads.has(i) ? { ...c, citedRead: citedReads.get(i) } : c)),
  ...gapFindings.map((f) => ({
    citation: f.citation, url: f.url, proposition: f.proposition,
    quote: f.quote, pincite: f.pincite, kind: f.kind, gapFill: true, readBasis: basisOfFinding(f),
  })),
].map((c, i) => ({ ...c, gi: i, wasRead: !!c.gapFill || wasReadThisRun(c.citation) || (!!c.citedRead && sameSource(c.citation, c.citedRead.citation)) }))
  .map((c) => ({ ...c, readBasis: !c.wasRead ? 'unread' : c.gapFill ? (c.readBasis || 'full-text') : (c.citedRead && sameSource(c.citation, c.citedRead.citation)) ? basisOfFinding(c.citedRead) : readBasisFor(c.citation) }))

// Per-run, per-chunk, per-authority scratch path for source dumps (CLAUDE-07). `idx` is the
// authority's global index, or the literal "<index>" placeholder the agent substitutes.
// The address a checker is shown (1.6.44, T22): one a research agent of this run reported (the
// gap-fill reader's, the post-draft reader's, or an opened reader finding on the same reporter
// cite), never the Draft's own citedAuthorities url. Shown the Draft's url, a checker could copy it
// into its verdict's url field, and the workflow would then hold an address only the Draft gave.
const checkerUrl = (c) => {
  if (c.gapFill) return webAddress(c.url)
  if (c.citedRead && webAddress(c.citedRead.url) && sameSource(c.citation, c.citedRead.citation)) return webAddress(c.citedRead.url)
  const ks = citeKeys(c.citation)
  const f = readFindings.find((r) => r && r.opened && webAddress(r.url) && (norm(r.citation) === norm(c.citation) || (ks.length && citeKeys(r.citation).some((k) => ks.includes(k)))))
  return f ? webAddress(f.url) : ''
}
const srcFile = (ch, idx) => scratch(`c${ch[0].gi}`, `-src-${idx}.txt`)
const refuteFile = (c, k) => scratch(`refute-${c.gi}-v${k}`, '.txt')

const chunkPrompt = (ch) => `You are a cite-checker confirming authorities a legal memo relies on.

STEP 0 — deterministic case lookup, FIRST, for all the CASE citations below in one shot. Run via
the Bash tool (if Bash isn't loaded, first run ToolSearch with query "select:Bash"):
  python3 "${CHECK_CITE}" "<case cite 1>" "<case cite 2>" ...
It queries CourtListener's free citation-lookup API. A found result whose case name matches the
cited caption settles existence and the reporter cite — no web search needed for those checks. If
the script errors (offline / rate-limited), fall back to web checking.
For each case the script found, copy the url it printed into that verdict's url field, character
for character; leave url empty when it printed none.

Then, for EACH authority below, do a QUICK confirmation on the free legal web:
(1) does it genuinely exist; (2) is the citation accurate; (3) if a quote/proposition is given,
does it match the source; (4) for CASES, a systematic treatment check via the citing-opinions tool
(one Bash call per case):
  python3 "${CL_TOOLS}" citing "<reporter cite>" --limit 15
Read treatment_probe.most_relevant AND name_search_treatment_probe, prioritizing rows with
mentions_target=true (the snippet actually names this case's parties). The tool runs TWO routes —
the citation graph and a full-text search for the case name filed after the decision — because
they miss different cases; routes says what each returned and distinct_cases_returned is the
deduplicated count (the index is one row per opinion, so a case with a dissent is two rows —
never report row counts as case counts). A signal row about THIS case (e.g. "overruled by <X>")
goes in currentTreatment — name the treating case and, if the snippet shows it, the scope (full
overruling / partial abrogation / narrowing); if scope isn't visible, report the signal with
"scope unconfirmed". Rows about OTHER cases are noise — ignore them; the tool's caveats explain.
If the cite will not resolve, run python3 "${CL_TOOLS}" find "<case name>" --cite "<cite>" first:
an unresolved citation is a search problem, never evidence of fabrication, and opinions whose
text cite the string confirm it is real. Opinions that postdate your training data are real.
Also report most_recent_citing_date as a plain fact in currentTreatment — "most recent citing
opinion in the CourtListener index: <date>" — and, if that date is old, add that the index covers
only the opinions CourtListener holds and the probe read only the top rows. That field shows
recency WITHIN THE RETRIEVED INDEX, nothing more: do NOT describe the case as "dormant", "in
disuse", "moribund", or the like on that basis alone — such a characterization needs separate
support (a treatise, a court saying so, a citing-opinion count across a complete citator), and
without it you report only the date and the limitation. If the script errors, fall back
to the quick web search ("<case name> overruled" / "abrogated"). No hits is NOT proof of good
law — this approximates, not replaces, Shepard's/KeyCite.
Authorities tagged [READ IN FULL THIS RUN] were already opened and quoted by a research agent this
run — skip existence re-confirmation for those; check only citation format and negative treatment.
${DEEP
    ? `Be adversarial — try to disprove each; open the source to confirm quotes. When you open a
source to check a quote, settle verbatim-ness deterministically: python3 "${FETCH_PAGE}" "<url>"
--out ${srcFile(ch, '<index>')}, then python3 "${VERIFY_QUOTES}" ${srcFile(ch, '<index>')} "<quote>" — its
verbatim/normalized/altered/not_found status (and word_diff on misses) is the answer; save your
judgment for whether the passage supports the proposition.`
    : 'Be efficient — a reliable search/catalog/API hit confirming the case name, reporter, and year is enough for existence; only open the source if something looks off. You are confirming, not re-researching (but if you DO open a source to check a quote, run it through the deterministic verifier: python3 "' + FETCH_PAGE + '" "<url>" --out ' + srcFile(ch, '<index>') + ' && python3 "' + VERIFY_QUOTES + '" ' + srcFile(ch, '<index>') + ' "<quote>").'}
SCRATCH FILES: other cite-check agents are running at the same time and share the folder, so write
source dumps ONLY to the path pattern above, substituting the authority's [bracketed] index for
<index> (one file per authority); never reuse a file for a different authority and never write to
a generic name like src.txt.
${tempFiles(`c${ch[0].gi}`)}
ACCESS DISCIPLINE: at most 2 access attempts per authority, via WebSearch/WebFetch only — never
browser automation, library proxies, or SSO/login flows. If a source sits behind a paywall or bot
wall, stop and report the strongest basis you actually reached (secondary-corroboration or
citation-only are honest answers); do not grind on access.
LATER HISTORY (cases): if anything you saw (the history tool, a citator, a citing opinion, the
docket) shows a later order or opinion in the SAME litigation that changed this decision's force
(judgment or opinion vacated, reversed, modified, rehearing or rehearing en banc granted, dismissed
as moot), list each one in laterHistory with what it did, its citation or docket number, its date,
and readThisRun=true only if you opened it and read the operative words. List it even if you
could not open it: another agent will go and read it. Do not list ordinary citing cases.
Return one verdict per authority: "verified", "needs-correction" (give correctedCitation), or
"unverified" (could not confirm). Echo each authority's index EXACTLY as given in [brackets].
"unverified" is a FINDING: you looked and could not confirm it, or found evidence against it. If
you ran no check of your own on an authority (no lookup, no citator call, nothing opened), set
examined=false and say so in notes; do not let a check you skipped read as a check that failed.
For each verdict also report basis — the STRONGEST check you actually performed, honestly:
"direct-full-text" (read the passage in the full source), "authoritative-reproduction" (read it in
a reliable reproduction such as CourtListener/LII/Justia), "secondary-corroboration" (confirmed
only through secondary material), or "citation-only" (confirmed the cite exists — e.g. the
CourtListener API hit — without checking the proposition). Do not report a stronger basis than the
check you ran.

AUTHORITIES:
${ch
  .map((c) => `[${c.gi}]${c.wasRead ? ' [READ IN FULL THIS RUN]' : ''} ${c.citation}\n    URL: ${checkerUrl(c) || '(none given: find the source yourself)'}\n    Proposition: ${c.proposition || ''}\n    Quote: ${c.quote || '(none)'}`)
  .join('\n')}
${SOURCES}`

const chunkAgent = (ch) => agent(chunkPrompt(ch), {
  label: `verify:${ch[0].gi}-${ch[ch.length - 1].gi} (${ch.length})`,
  phase: 'Verify',
  schema: VERDICT_SCHEMA,
  model: VERIFY_MODEL,
  effort: 'low',
})
// A dead chunk agent would leave up to VERIFY_CHUNK authorities with no verdict (and Finalize
// would then caveat every one of them in the memo): retry once, then account below.
const chunkJob = (ch) => async () => {
  let o = await chunkAgent(ch)
  if (!o) { log(`verify:${ch[0].gi}-${ch[ch.length - 1].gi} died — retrying once`); o = await chunkAgent(ch) }
  // Verdicts are joined to authorities by the echoed index. An index that is not in THIS chunk
  // would stamp this checker's verdict on an authority another checker was given (first one
  // wins), the same harm as the positional fallback removed in v4. Such a verdict loses its
  // index and can only be joined by its citation (2026-11-15 review).
  const mine = new Set(ch.map((c) => c.gi))
  return ((o && o.verdicts) || []).map((v) => (mine.has(v.index) ? v : { ...v, index: undefined }))
}

// Deep mode: each load-bearing authority gets 3 independent refutation votes; ≥2 refutes kill it.
// Three voters given one identical prompt make three correlated reads of the same source, so a
// 3-vote panel is weaker than it looks. Each voter LEADS with a different route — the record, the
// passage in context, or the strongest adverse reading — so their errors decorrelate; all four
// checks stay mandatory for every voter. (Idea from the wise-men-flash skill's per-member
// reasoning procedures, 2026-11-03; no text copied. Prompt-only: no extra calls.)
// The routes are source-aware: the refute set in a scholarship or mixed run holds articles,
// books and statutes too, and the CourtListener tools resolve opinions only. `kind` is a free
// string from the Draft; "other" (what citedWithin stamps on every harvested cite) and an empty
// kind are UNKNOWN, not non-case: they fall back to the caption (markup stripped) and then to a
// reporter-cite pattern, and an authority that matches neither gets the unknown route, which keeps
// the case tools and tells the voter to establish the type first (Codex reviews, 2026-11-03).
const REPORTER_CITE = /\b\d+\s+(?:U\.S\.|S\.\s?Ct\.|L\.\s?Ed\.(?:\s?2d)?|F\.(?:\s?(?:2d|3d|4th))?|F\.\s?Supp\.(?:\s?[23]d)?|F\.\s?App'?x|B\.R\.|So\.(?:\s?[23]d)?|P\.(?:\s?[23]d)?|A\.(?:\s?[23]d)?|N\.[EW]\.(?:\s?[23]d)?|S\.[EW]\.(?:\s?[23]d)?|N\.Y\.S\.(?:\s?[23]d)?|Cal\.\s?(?:App\.\s?)?[2-5]th|(?!Stat\.|Reg\.|Cong\.)[A-Z][a-z]+\.(?:\s?[23]d)?|WL|U\.S\.\s?LEXIS)(?:\s?\([^)]{1,20}\))?\s+\d+/
const KIND_CASE = /^(case|cases|caselaw|case law|opinion|judicial opinion|decision|judgment)$/
const KIND_STATUTE = /^(statute|statutes|statutory|regulation|regulations|rule|rules|constitution|constitutional provision|code|ordinance|treaty|legislation)$/
const KIND_SECONDARY = /^(article|articles|book|books|treatise|note|student note|essay|chapter|book chapter|report|secondary|secondary source|scholarship|law review article|casebook|monograph)$/
const authorityType = (c) => {
  // Explicit kinds count only as whole labels: "casebook" or "case note" is not a case and
  // "constitutional treatise" is not a statute (Codex review, 2026-11-03). Anything else is read
  // off the citation, and conflicting signals (a reporter cite plus a statutory signature in an
  // explanatory parenthetical) go to the unknown route instead of a guess.
  const kind = (c.kind || '').trim().toLowerCase().replace(/[_-]+/g, ' ')
  if (KIND_CASE.test(kind)) return 'case'
  if (KIND_STATUTE.test(kind)) return 'statute'
  if (KIND_SECONDARY.test(kind)) return 'secondary'
  const cite = (c.citation || '').replace(/[*_`]/g, '').trim()
  const statuteSig = /\b(U\.S\.C\.(?:A\.|S\.)?|C\.F\.R\.|Stat\.|Pub\. L\.|Fed\. R\. (?:Civ|Crim|App|Evid)\. P\.|Fed\. R\.|Const\.|Reg\.)\s/.test(cite)
  const captionSig = /\bv\.\s|^(In re|Ex parte|Matter of)\b/.test(cite)
  // Journal markers block BOTH the statute and the case branch: a note titled "Interpreting 42
  // U.S.C. § 1983" in a law review is neither (Codex review, 2026-11-03).
  const journalSig = /\b(L\. ?Rev\.|L\.J\.|J\. ?L\.|L\. ?Q\.|Rev\.\s|J\.\s|Const\. Comment\.|Comment\.\s|Stud\.\s|Pol'y\s)/.test(cite)
  const reporterRaw = REPORTER_CITE.test(cite)
  const reporterSig = reporterRaw && !journalSig
  if (statuteSig && !journalSig && !captionSig && !reporterRaw) return 'statute'
  // A caption alone ("v.", "In re") is not enough: article titles name cases ("A Critical Guide to
  // Marbury v. Madison, 1969 Duke L.J. 1"). Only a reporter cite with no journal marker and no
  // statutory signature is a case; everything else keeps the case tools behind a type check.
  if (reporterSig && !statuteSig) return 'case'
  return 'unknown'
}
const REFUTE_ROUTES_BY_TYPE = {
  case: {
    1: `YOUR ROUTE (voter #1 — the record first): settle (1) and (2) deterministically before anything
else — the CourtListener lookup, then the quote verifier on the saved source — and only then read
for substance. Your adversarial effort goes to the mechanics: a wrong volume, page, year, court or
pincite; a quote that is not verbatim; a parenthetical or bracket that changes the words.`,
    2: `YOUR ROUTE (voter #2 — the passage first): open the source and read the quoted passage IN
CONTEXT — the paragraph before and after it, and whose opinion it sits in — before running any
tool. Your adversarial effort goes to substance: does the passage, read fairly, support the
proposition AS STATED at the pincite, or only a narrower one; is it a holding, a dictum, an arguendo
assumption, a party's argument as recited by the court, a dissent or a concurrence. Then run the
deterministic quote check, and the case tools last.`,
    3: `YOUR ROUTE (voter #3 — the strongest adverse reading first): start from what would make this
citation wrong and look for it — negative or limiting treatment (the citing-opinions probe and, for
a lower court, the history tool, before anything else), a later same-litigation disposition, a
holding narrower than the proposition, a limiting fact the memo omits, a competing line of
authority the source itself acknowledges. Then confirm existence, the cite and the quote.`,
  },
  statute: {
    1: `YOUR ROUTE (voter #1 — the record first): this is a statute, regulation, rule or constitutional
provision, so the case tools do not apply. Settle (1) and (2) against the OFFICIAL text before
anything else — the code or register (uscode.house.gov, govinfo, eCFR, the state legislature's
site, or LII as a reproduction) at the cited title, section and subsection, in the version in force
on the date the memo's use requires (see RESEARCH AS OF below and the proposition's own date) —
then run the quote verifier on the saved text. Your
adversarial effort goes to the mechanics: a wrong section or subsection, a quote that is not
verbatim, words quoted from a different version.`,
    2: `YOUR ROUTE (voter #2 — the text first): this is a statute, regulation, rule or constitutional
provision, so the case tools do not apply. Read the cited provision IN CONTEXT — the definitions
section, the neighbouring subsections, any exception or savings clause — before running any check.
Your adversarial effort goes to substance: does the text, read with its definitions, support the
proposition AS STATED, or only a narrower one; is the memo quoting operative text or a heading,
note or preamble. Then run the deterministic quote check.`,
    3: `YOUR ROUTE (voter #3 — the strongest adverse reading first): this is a statute, regulation, rule
or constitutional provision, so the citing-opinions probe does not apply. Start from what would
make this citation wrong and look for it — an amendment, repeal or renumbering between the version
quoted and the date the memo's use requires (see RESEARCH AS OF below; a change after that date is
a disclosure for currentTreatment, not a refutation), a sunset or effective-date clause, a
provision held unconstitutional or preempted, a definition elsewhere in the title that narrows the
quoted words, a controlling construction by the courts that the memo's reading ignores. Then
confirm the section, the version and the quote.`,
  },
  secondary: {
    1: `YOUR ROUTE (voter #1 — the record first): this is a secondary source, so the case tools do not
apply. Settle (1) and (2) against the catalog record or the source's own front matter before
anything else — author, title, journal or publisher, volume, first page, year, edition — then run
the quote verifier on the saved text, and only then read for substance. Your adversarial effort
goes to the mechanics: a wrong volume, page or year; a quote that is not verbatim; a parenthetical
or bracket that changes the words.`,
    2: `YOUR ROUTE (voter #2 — the passage first): this is a secondary source, so the case tools do not
apply. Open it and read the quoted passage IN CONTEXT — the paragraph before and after it — before
running any check. Your adversarial effort goes to substance: is the author asserting this, or
reporting another's view, or describing a position in order to reject it; does the passage support
the proposition AS STATED at the pincite, or only a narrower claim. Then run the deterministic
quote check.`,
    3: `YOUR ROUTE (voter #3 — the strongest adverse reading first): this is a secondary source, so the
case tools do not apply. Start from what would make this citation wrong and look for it — a later
edition or version that changed the passage, a published reply, correction or retraction, the
author qualifying the claim elsewhere in the same piece, the passage being a description of an
opponent's view, a claim narrower than the proposition. Then confirm existence, the cite and the
quote.`,
  },
}
const UNKNOWN_PREFACE = `SOURCE TYPE UNKNOWN: the citation does not show whether this is a judicial opinion. Establish
that first from the citation and the source itself. If it is an opinion, the route below applies as
written, case tools included. If it is a statute, regulation or constitutional provision, apply the
same route to the OFFICIAL text at the cited section in the version in force, and skip the case
tools. If it is an article, book or other secondary source, apply the same route to the catalog
record and the text, and skip the case tools.
`
const refuteRoute = (k, type) => {
  const routes = REFUTE_ROUTES_BY_TYPE[type] || REFUTE_ROUTES_BY_TYPE.case
  return (type === 'unknown' ? UNKNOWN_PREFACE : '') + (routes[k] || '')
}
const refutePrompt = (c, k) => `You are independent cite-checker #${k} of 3. Your job is to try to
REFUTE a load-bearing authority in a legal memo. Check adversarially:
(1) does this authority actually exist; (2) is the citation (reporter, volume, page, year, court)
accurate; (3) OPEN the source — does the quote appear VERBATIM, and does it support the stated
proposition at the given pincite; (4) for cases: overruled, abrogated, or superseded; for a
statute, regulation or rule: amended, repealed, renumbered, held invalid or preempted; for a
secondary source: a later edition, reply, correction or retraction that changes the passage?
${refuteRoute(k, authorityType(c))}
You do not see the other voters and they do not see you: vote on what you found, not on what a
cautious checker usually concludes.
For (3), settle verbatim-ness DETERMINISTICALLY, not by eye: save the source text to a file and
run the quote verifier —
  python3 "${FETCH_PAGE}" "<url>" --out ${refuteFile(c, k)}
  python3 "${VERIFY_QUOTES}" ${refuteFile(c, k)} "<the quote>"
(text obtained any other way — Zotero fulltext, a saved page — goes into that same scratch file).
Use EXACTLY that path — other voters and cite-checkers are running concurrently in the same folder,
and a shared filename would let you verify the quote against someone else's source.
Its status is the verbatim-ness answer: verbatim/normalized -> the quote is good;
altered -> check the marked alterations are honest; not_found -> read the word_diff — draft_only/
source_only/changed words are substantive (grounds to refute), "cosmetic" entries on an OCR'd
scan are scan noise, not a refutation. It also reports the printed page of the match — use that
for the pincite instead of eyeballing page markers. Your own judgment goes to SUBSTANCE: does the
passage actually support the proposition.
If you cannot confirm a claimed quote or pincite, or you are genuinely uncertain the authority is
real, set refuted=true and say why. A wrong-but-fixable citation is NOT a refutation — set
refuted=false and give correctedCitation.
CASE TOOLS (cases only; run them at the point YOUR ROUTE puts them, not before): existence and
the reporter cite settle deterministically via the Bash tool (load with ToolSearch "select:Bash"
if needed): python3 "${CHECK_CITE}" "<cite>" (if it finds the case, copy the url it printed into url,
character for character; otherwise leave url empty); treatment is checked systematically with: python3 "${CL_TOOLS}" citing "<cite>" --limit 15 (read
treatment_probe.most_relevant and name_search_treatment_probe, mentions_target=true rows first; a
signal about THIS case → currentTreatment with the treating case named; rows about other cases
are noise; distinct_cases_returned, not row counts, is the number of citing cases). A cite that
will not resolve is a search problem (python3 "${CL_TOOLS}" find "<name>" --cite "<cite>"), not a
refutation. For a LOWER-COURT case cited for current law, also run python3 "${CL_TOOLS}" history
"<cite>" and report in currentTreatment any reversal, vacatur or cert. disposition the docket or a
later same-litigation opinion shows, and list each such event in laterHistory (what it did, its
citation or docket number, its date; readThisRun=true only if you opened it and read the
operative words; list it even if you could not open it, because another agent will go and read
it). Opinions that postdate your training data are real. For a
STATUTE, REGULATION, RULE or CONSTITUTION, none of these tools apply: existence and text are the
official code or register (uscode.house.gov, govinfo, eCFR, the state legislature's site; LII as a
reproduction) at the version in force on the relevant date. For an ARTICLE or BOOK, none apply
either: existence is the catalog record (Zotero, the journal's site, a repository, WorldCat), and
the quote is settled by the verifier above.
ACCESS DISCIPLINE: at most 3 access attempts, via WebSearch/WebFetch only — never browser
automation, library proxies, or SSO/login flows. "I could not open the source" is NOT a refutation
by itself: if the source is paywalled, judge on what you could reach and say so in your reasoning.
BASIS (required): report the strongest source access you ACTUALLY achieved — "direct-full-text"
only if you read the passage in the full source; "authoritative-reproduction" if you read it in
CourtListener/LII/Justia or a comparable reproduction; "secondary-corroboration" if you confirmed
it only through secondary material; "citation-only" if you confirmed no more than that the cite
exists (e.g. the CourtListener API hit). Being INSTRUCTED to open the source does not make your
basis full-text — a paywall or bot wall means you report the level you reached.

MEMO QUESTION: ${QUESTION}
RESEARCH AS OF: ${AS_OF}${plan.historical ? `${NOTES ? `
QUESTION NOTES: ${NOTES}` : ''}
HISTORICAL QUESTION: the memo asks how the law stood at an earlier time, so the version that matters
is the one in force on the date the proposition concerns (read the proposition, the memo question
and its notes above for that date), not today's. An amendment, repeal, overruling or later treatment AFTER
that date is reported in currentTreatment as a disclosure — it is a refutation only if the memo
presents the earlier text or holding as current law.` : ''}
AUTHORITY: ${c.citation}
URL: ${checkerUrl(c) || '(locate it yourself)'}
Proposition: ${c.proposition || ''}
Quote: ${c.quote || '(none)'} ${c.pincite ? '@ ' + c.pincite : ''}
${tempFiles(`refute-${c.gi}-v${k}`)}
${SOURCES}`

const refuteVoter = (c, k) => agent(refutePrompt(c, k), {
  label: `refute:${(c.citation || '').slice(0, 40)}#${k}`,
  phase: 'Verify',
  schema: REFUTE_SCHEMA,
  model: VERIFY_MODEL,
  effort: 'medium',
})
// Strongest evidence level any RETURNED vote actually reported. Never assumed: a panel whose
// voters all hit a paywall reports citation-only even though each was told to open the source.
const strongestBasis = (vs) => {
  let best
  for (const v of vs) {
    const i = BASIS_LEVELS.indexOf(v.basis)
    if (i >= 0 && (best == null || i < best)) best = i
  }
  return best == null ? undefined : BASIS_LEVELS[best]
}
// Authorities whose refutation panel came back short (CLAUDE-01): {gi, citation, votes}.
const refuteGaps = []
// Authorities the panel verified over a minority refutation: {gi, citation, objections[]}.
const panelObjections = []
// Authorities where a minority of voters proposed a citation correction: {gi, citation, disputed[]}.
const panelDisputes = []
// Authorities whose voters reported different current treatment: {gi, citation}.
const panelTreatmentSplits = []
const REFUTE_ROUTE_NAMES = { 1: 'record', 2: 'passage in context', 3: 'adverse reading' }
const refuteJob = (c) => () =>
  parallel(
    [1, 2, 3].map((k) => async () => {
      // A dead voter is NOT a non-refuting vote: retry once, then count only what came back.
      let v = await refuteVoter(c, k)
      if (!v) { log(`refute:${(c.citation || '').slice(0, 40)}#${k} died — retrying once`); v = await refuteVoter(c, k) }
      return v
    })
  ).then((votes) => {
    // Keep each vote's seat (k) so a reason can be attributed to its route. Every reason is kept:
    // the old slice(0, 2) silently dropped the third voter's, and after the routes were
    // differentiated that was the adverse-reading voter's (Codex review, 2026-11-03).
    const vs = votes.map((v, i) => (v ? { ...v, k: i + 1 } : null)).filter(Boolean)
    const refutes = vs.filter((v) => v.refuted).length
    // Majority of the votes that actually came back: 3 votes → 2 refutes kill; 2 votes → 1;
    // 1 vote → that vote decides and is flagged single-voter. A short panel never verifies more
    // easily than a full one.
    const killAt = Math.ceil(vs.length / 2)
    // CORRECTIONS (2026-11-15 review). The first voter to offer a correctedCitation used to win:
    // one voter's proposal (on a citation-only basis, in the test) replaced a citation the other
    // two had found accurate, and Finalize was told to apply it. A correction is adopted only
    // when a majority of the returned voters propose the same one; otherwise it is carried as a
    // disputed proposal for Finalize to disclose, and the citation stands.
    const proposals = new Map()
    for (const v of vs) {
      const cc = (v.correctedCitation || '').trim()
      if (!cc || norm(cc) === norm(c.citation)) continue
      const key = norm(cc)
      if (!proposals.has(key)) proposals.set(key, { text: cc, voters: [] })
      proposals.get(key).voters.push(v.k)
    }
    const adopted = [...proposals.values()].find((p) => p.voters.length > vs.length / 2) // a strict majority: 2 of 3, 2 of 2, 1 of 1
    const corrected = adopted ? adopted.text : undefined
    const disputed = [...proposals.values()].filter((p) => p !== adopted)
      .map((p) => `PROPOSED CORRECTION NOT ADOPTED (voter${p.voters.length === 1 ? '' : 's'} #${p.voters.join(', #')} of ${vs.length}): ${p.text}`)
    // TREATMENT (2026-11-15 review). The first non-empty currentTreatment used to win, so voter
    // #1's "no negative treatment found" hid voter #3's "overruled by ..." (the voter whose route
    // leads with adverse treatment). Every distinct report is kept, attributed to its voter.
    const treatments = []
    for (const v of vs) {
      const t = (v.currentTreatment || '').trim()
      if (t && !treatments.some((x) => norm(x.t) === norm(t))) treatments.push({ k: v.k, t })
    }
    const treatment = treatments.length <= 1
      ? treatments[0]?.t
      : `VOTERS REPORT DIFFERENT TREATMENT — ${treatments.map((x) => `voter #${x.k} (${REFUTE_ROUTE_NAMES[x.k] || 'route'}): ${x.t}`).join(' || ')}`
    const basis = strongestBasis(vs)
    const reasons = vs
      .filter((v) => v.reason)
      .map((v) => `#${v.k} ${REFUTE_ROUTE_NAMES[v.k] || ''}${v.refuted ? ' REFUTES' : ''}: ${v.reason}`)
      .join(' | ')
    if (vs.length < 3) refuteGaps.push({ gi: c.gi, citation: c.citation, votes: vs.length })
    if (!vs.length) {
      // Nothing was checked. "Verified" here would be the absence of evidence dressed as evidence.
      return [{
        index: c.gi,
        citation: c.citation,
        verdict: 'unverified',
        notes: 'NOT CHECKED — all 3 refutation voters failed (after one retry each); no evidence either way',
      }]
    }
    const verdict = refutes >= killAt ? 'unverified' : corrected ? 'needs-correction' : 'verified'
    const panelNote = vs.length < 3 ? `${vs.length === 1 ? 'SINGLE-VOTER' : 'SHORT PANEL'} — ${3 - vs.length} of 3 refutation voters returned nothing` : ''
    // A refutation the majority outvoted is not resolved by the majority: it is carried to
    // Finalize as an objection (with its evidence) and disclosed, and the authority's tier label
    // says so. Finalize qualifies the memo's use of the authority or lists it in Limits.
    const objections = refutes && refutes < killAt
      ? vs.filter((v) => v.refuted).map((v) => `MINORITY OBJECTION (voter #${v.k}, ${REFUTE_ROUTE_NAMES[v.k] || 'route'}): ${v.reason || '(no reason given)'}`)
      : []
    if (objections.length) panelObjections.push({ gi: c.gi, citation: c.citation, objections })
    if (disputed.length) panelDisputes.push({ gi: c.gi, citation: c.citation, disputed })
    if (treatments.length > 1) panelTreatmentSplits.push({ gi: c.gi, citation: c.citation })
    return [{
      index: c.gi,
      citation: c.citation,
      verdict,
      basis, // what the voters reported; undefined if none reported one
      correctedCitation: corrected,
      currentTreatment: treatment,
      laterHistory: vs.flatMap((v) => (Array.isArray(v.laterHistory) ? v.laterHistory : [])),
      urls: vs.map((v) => v.url).filter(Boolean), // each voter's lookup url (1.6.44): addresses the run holds
      objections,
      notes: [...objections, ...disputed, panelNote, basis ? '' : 'basis not reported by any voter', reasons || `${refutes}/${vs.length} refute votes`].filter(Boolean).join(' | '),
    }]
  })

// Budget check: if a full cite-check won't fit, verify only the load-bearing and gap-fill
// authorities; the rest are marked "unchecked" (kept in the memo, flagged, never removed).
const PER_CHECK = DEEP ? 9_000 : 2_500
// Runs with no user budget: the cite-check's own estimated cost is added to the soft cap, so the
// check is not cut merely because the draft cites many authorities. On the planning figures
// (8 reads x 12k + a 60k draft = 156k) the fixed 250k cap could fund a full check of about 21
// citations; a 2026-11 lean run cited 41 (44 with gap-fill), checked 10 and left 34 unchecked.
// The run still degrades when it has overspent BEFORE this stage (the cap less the Finalize
// reserve), and the allowance is bounded so a draft cannot raise the ceiling without limit.
// Deep mode too since 1.6.26 (it had a fixed 1M): its reads went from 16 to 20-24 plus
// replacements, and a 2026-07-15 deep run had already left 35 of 43 citations unchecked.
const CHECK_ALLOWANCE_MAX = 80 * PER_CHECK // 80 citations: 200k lean, 720k deep
if (!budget.total && toVerify.length) {
  const allowance = Math.min(CHECK_ALLOWANCE_MAX, toVerify.length * PER_CHECK)
  SOFT_CAP += allowance
  log(`Soft cap raised by ${allowance} output tokens to cover the cite-check of ${toVerify.length} authorities (now ${SOFT_CAP}).`)
}
let verifyList = toVerify
let skippedSet = new Set()
if (toVerify.length && tight(RESERVE_FINALIZE + toVerify.length * PER_CHECK)) {
  verifyList = toVerify.filter((c) => c.loadBearing || c.gapFill)
  skippedSet = new Set(toVerify.filter((c) => !(c.loadBearing || c.gapFill)).map((c) => c.gi))
  degradation.push(`${skippedSet.size} citations left unchecked (budget)`)
  log(`Budget tight — cite-checking only ${verifyList.length} load-bearing/gap-fill authorities; ${skippedSet.size} left unchecked.`)
}

// Which authorities got the 3-voter adversarial panel (deep mode): the memo must label each
// authority's validation tier, since a screened case and a panel-verified case look identical
// on the page (2026-10-19).
const panelSet = new Set()
let verdicts = []
if (verifyList.length) {
  const jobs = []
  const chunkable = []
  // Deep refutes cost 3 medium-effort agents EACH, and the draft decides how many cites are
  // load-bearing — cap the refute set so a generous draft can't fan out unboundedly.
  const loadBearing = DEEP ? verifyList.filter((c) => c.loadBearing) : []
  const refuteSet = new Set(loadBearing.slice(0, REFUTE_CAP).map((c) => c.gi))
  for (const gi of refuteSet) panelSet.add(gi)
  if (loadBearing.length > REFUTE_CAP)
    log(`Deep refutation capped at ${REFUTE_CAP} of ${loadBearing.length} load-bearing authorities; the rest get the standard chunk check.`)
  for (const c of verifyList) {
    if (refuteSet.has(c.gi)) jobs.push(refuteJob(c))
    else chunkable.push(c)
  }
  for (let i = 0; i < chunkable.length; i += VERIFY_CHUNK) jobs.push(chunkJob(chunkable.slice(i, i + VERIFY_CHUNK)))
  const outs = await parallel(jobs)
  verdicts = outs.filter(Boolean).flat()
}

// Join verdicts to authorities by echoed index; fall back to citation match, NEVER to position —
// a positional fallback can stamp "verified" on the wrong authority.
const vmap = new Map()
for (const v of verdicts) if (Number.isInteger(v.index) && !vmap.has(v.index)) vmap.set(v.index, v)
// Authorities no checker returned anything for (dead chunk agent after retry, or an agent that
// skipped an index). They are "unverified" in the memo and disclosed as NOT CHECKED — distinct
// from an authority a checker examined and could not confirm.
const noVerdict = []
const vFor = (c) => {
  if (skippedSet.has(c.gi)) return { verdict: 'unchecked', notes: 'cite-check skipped — token budget' }
  let v = vmap.get(c.gi) || verdicts.find((v) => v.citation && norm(v.citation) === norm(c.citation))
  if (!v) {
    noVerdict.push({ gi: c.gi, citation: c.citation })
    v = { verdict: 'unverified', notes: 'NOT CHECKED — no verdict returned (cite-check agent failed after one retry, or skipped this index)' }
  }
  // A source the run read, which the checker says it did not examine at all: "unverified" would
  // record a failed check that never happened. On the first live run (2026-11-16) a gap-fill agent
  // read a concurrence in the official slip opinion, the checker skipped it and returned
  // "unverified", and the memo called the opinion unread. It is treated like every other source
  // the run read and the checker did not re-open: verified on the strength of the run's own read,
  // and the note says the checker ran nothing.
  if (c.wasRead && v.verdict === 'unverified' && v.examined === false) {
    v = {
      ...v,
      verdict: 'verified',
      basis: undefined,
      notes: [v.notes, 'the cite-checker reported running no check of its own on this authority'].filter(Boolean).join(' — '),
    }
  }
  // A source a research agent opened and quoted this run was read, so the cite-checker (told to
  // skip existence re-checks for it) may have reported a weaker basis than the run achieved.
  // It used to be stamped "direct-full-text" outright. But readers are told to prefer
  // CourtListener / LII HTML, which this vocabulary calls a reproduction, and the checker did not
  // re-open the source: the floor is "authoritative-reproduction", a checker's own stronger
  // report stands, and the note says whose read the basis rests on (2026-11-15 review).
  if (c.wasRead && v.verdict === 'verified' && c.readBasis === 'analysis-tool') {
    // Known to the run only through an analysis tool: no floor, and the note says so.
    v = { ...v, notes: [v.notes, "this run knew the source only through an analysis tool's account of it; nobody read its text"].filter(Boolean).join(' — ') }
  } else if (c.wasRead && v.verdict === 'verified') {
    const lvl = BASIS_LEVELS.indexOf(v.basis)
    const floor = BASIS_LEVELS.indexOf('authoritative-reproduction')
    v = {
      ...v,
      basis: lvl >= 0 && lvl <= floor ? v.basis : 'authoritative-reproduction',
      notes: [v.notes, "basis rests on this run's research read of the source; the cite-checker did not re-open it"].filter(Boolean).join(' — '),
    }
  }
  return v
}
const checkKind = (c, v) => {
  if (v.verdict === 'unchecked') return 'not validated (budget)'
  if (/NOT CHECKED/.test(v.notes || '')) return 'not validated (checker failure)'
  // The label follows the verdict (2026-11-15 review): an authority the panel REFUTED used to be
  // labelled "verified (3-voter refutation panel)" beside an "unverified" verdict.
  if (panelSet.has(c.gi)) {
    const short = /SHORT PANEL|SINGLE-VOTER/.test(v.notes || '')
    const obj = (v.objections || []).length
    const panel = `${short ? 'short' : '3-voter'} refutation panel`
    if (v.verdict === 'unverified') return `refuted (${panel})`
    return `${v.verdict === 'needs-correction' ? 'corrected' : 'verified'} (${panel}${obj ? `, ${obj} objection${obj === 1 ? '' : 's'} unresolved` : ''})`
  }
  if (v.verdict === 'unverified') return c.wasRead ? 'checked — could not be confirmed (a research agent read the source this run)' : 'checked — could not be confirmed'
  // The citing-opinion probe resolves judicial opinions only; a statute or an article got the
  // existence and citation check and nothing else.
  const t = authorityType(c)
  return t === 'statute' || t === 'secondary' ? 'checked (existence + citation; no treatment probe for this source type)' : 'checked (existence + citing-opinion treatment probe)'
}
const tagged = toVerify.map((c) => { const v = vFor(c); return { ...c, v, check: checkKind(c, v) } })
const okCount = tagged.filter((t) => t.v.verdict === 'verified').length
const fixCount = tagged.filter((t) => t.v.verdict === 'needs-correction').length
const badCount = tagged.filter((t) => t.v.verdict === 'unverified').length
const skipCount = tagged.filter((t) => t.v.verdict === 'unchecked').length
// Coverage gaps from dead checkers (CLAUDE-01): disclosed, counted, and they keep the run from
// ending "complete" — a cite nobody checked is not a verified cite.
const refuteNoVotes = refuteGaps.filter((g) => g.votes === 0)
const refuteShort = refuteGaps.filter((g) => g.votes > 0)
if (refuteNoVotes.length) coverageGaps.push(`${refuteNoVotes.length} load-bearing authorit${refuteNoVotes.length === 1 ? 'y' : 'ies'} got NO refutation votes (all 3 voters failed after one retry each) — marked unverified / NOT CHECKED`)
if (refuteShort.length) coverageGaps.push(`${refuteShort.length} load-bearing authorit${refuteShort.length === 1 ? 'y' : 'ies'} decided on a short refutation panel (1–2 of 3 voters returned) — flagged in the cite-check results`)
if (panelDisputes.length) coverageGaps.push(`${panelDisputes.length} load-bearing authorit${panelDisputes.length === 1 ? 'y has' : 'ies have'} a citation correction proposed by a minority of the panel — not applied; listed in Limits for the author to confirm`)
if (panelTreatmentSplits.length) coverageGaps.push(`${panelTreatmentSplits.length} load-bearing authorit${panelTreatmentSplits.length === 1 ? 'y' : 'ies'} drew different treatment reports from the panel's voters — every report is carried into the memo`)
if (panelObjections.length) coverageGaps.push(`${panelObjections.length} load-bearing authorit${panelObjections.length === 1 ? 'y' : 'ies'} verified over a minority refutation — the objection is carried into the memo's text or its Limits section, not resolved by the majority`)
if (noVerdict.length) coverageGaps.push(`${noVerdict.length} cited authorit${noVerdict.length === 1 ? 'y' : 'ies'} got no cite-check verdict at all (agent failure after one retry, or skipped index) — marked unverified / NOT CHECKED`)
const checkGapReport = [
  ...refuteNoVotes.map((g) => `- ${g.citation} — no refutation votes returned (0/3 voters)`),
  ...refuteShort.map((g) => `- ${g.citation} — short refutation panel (${g.votes}/3 voters returned)`),
  ...noVerdict.map((g) => `- ${g.citation} — no cite-check verdict returned`),
].join('\n')
log(`Authorities checked: ${okCount} verified, ${fixCount} need correction, ${badCount} unverified${skipCount ? `, ${skipCount} unchecked (budget)` : ''}${refuteGaps.length || noVerdict.length ? `; ${refuteNoVotes.length + noVerdict.length} NOT CHECKED (dead checkers), ${refuteShort.length} on a short panel` : ''}.`)

// ---- Phase 5.5: read the later history the checkers reported --------------------------------
// First live run, 2026-11-30: the checkers reported, from recall, that the D.C. Circuit had granted
// rehearing en banc in October 2020. Nobody read the order, the memo said only that it had not
// been read, and its assessment rested on a panel ruling whose judgment that order had vacated.
// A later order or opinion a checker lists and did not open, for an authority the memo rests on,
// is now fetched and read by one agent, and what it did goes to the passes that revise the memo.
const HISTORY_READ_CAP = 6
const HISTORY_SCHEMA = {
  type: 'object',
  required: ['opened'],
  properties: {
    opened: { type: 'boolean', description: 'true ONLY if you fetched and read the later order or opinion itself' },
    citation: { type: 'string', description: 'the later order or opinion, cited as it is printed (docket number, court, date, and a reporter cite if it has one)' },
    date: { type: 'string' },
    url: { type: 'string' },
    effect: {
      type: 'string',
      enum: ['judgment-vacated', 'opinion-vacated', 'reversed', 'modified', 'rehearing-granted', 'dismissed', 'affirmed', 'no-change', 'other'],
      description: 'what it did to the earlier decision',
    },
    effectNote: { type: 'string', description: 'one or two sentences: what it ordered, and what force the earlier decision has after it' },
    quote: { type: 'string', description: 'the operative sentence, verbatim' },
    textFile: { type: 'string' },
    fetchNote: { type: 'string' },
  },
}
const historyByGi = new Map() // gi -> [{ reported, read }]
const historyUnread = [] // reported, not read by a checker, and not read here either
{
  const strong = /vacat|revers|rehear|overrul|abrogat|supersed|moot|modif|dismiss|settl/i
  // One later order is reported many times: by each of three voters, for each decision in the
  // same litigation, in different words (second live run, 2026-11-30: 30 reports, of which the
  // six reads allowed went to four copies of one clerk's order). An event is identified by its
  // docket number and its month, or by its reporter cite; one agent reads it, and what it finds
  // is attached to every authority it was reported for. A report somebody already opened this
  // run (readThisRun, or a citation a reader opened) settles the event for everyone.
  const MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 }
  const yearMonth = (d) => {
    const s = String(d || '').toLowerCase()
    const y = (s.match(/\b(19|20)\d\d\b/) || [])[0]
    if (!y) return ''
    const iso = s.match(/\b(?:19|20)\d\d-(\d{1,2})\b/)
    const word = s.match(/\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?/)
    const m = iso ? Number(iso[1]) : word ? MONTHS[word[1]] : 0
    return m >= 1 && m <= 12 ? `${y}-${String(m).padStart(2, '0')}` : y
  }
  // A docket number: "19-5331", "19-cv-2379", or a short one when "No." comes before it ("No. 90-1").
  const docketIn = (c) => {
    const s = String(c || '')
    const m = s.match(/\bNo\.?\s*(\d{2}-(?:[a-z]{2}-)?\d{1,5})\b/i) || s.match(/\b(\d{2}-(?:[a-z]{2}-)?\d{2,5})\b/i)
    return m ? m[1].toLowerCase() : ''
  }
  const eventKey = (h) => {
    const cite = citeKeys(h.citation)[0]
    if (cite) return `cite:${cite}`
    const docket = docketIn(h.citation)
    const ym = yearMonth(h.date)
    return docket || ym ? `docket:${docket}|${ym}` : `event:${norm(h.event)}`
  }
  const groups = new Map() // event key -> { h (the fullest report), ts (authorities), settled }
  for (const t of tagged) {
    for (const h of (Array.isArray(t.v.laterHistory) ? t.v.laterHistory : [])) {
      if (!h || !h.event) continue
      const k = eventKey(h)
      const g = groups.get(k) || { h, ts: [], settled: false, wantedBy: false }
      if (h.readThisRun === true || (h.citation && wasReadThisRun(h.citation))) g.settled = true
      if (t.loadBearing || strong.test(h.event)) g.wantedBy = true
      if (!g.ts.includes(t)) g.ts.push(t)
      if (`${h.citation || ''}${h.date || ''}`.length > `${g.h.citation || ''}${g.h.date || ''}`.length) g.h = h
      groups.set(k, g)
    }
  }
  // Vaguer reports of an event that a fuller report already names. Replaying the second live
  // run's 33 reports through the grouping above still left 16 events to read, because a report
  // with no docket number ("settled, May 2021") or with only a year ("No. 19-5331, 2021") made a
  // group of its own. Such a report is folded into a group for the same authority and the same
  // month (or, for a year alone, the same year), and one that names a docket and a year into a
  // group for that docket with a month in that year. Folded into a settled group when every
  // candidate is settled: somebody opened it this run.
  {
    const docketOf = (g) => docketIn(g.h.citation)
    const fold = (k, g, into) => {
      for (const t of g.ts) if (!into.ts.includes(t)) into.ts.push(t)
      into.wantedBy = into.wantedBy || g.wantedBy
      groups.delete(k)
    }
    for (const [k, g] of [...groups]) {
      const vague = k.match(/^docket:([^|]*)\|(\d{4})(-\d\d)?$/)
      if (!vague || (vague[1] && vague[3])) continue
      const [, docket, year, month] = vague
      const cands = [...groups].filter(([k2, g2]) => {
        if (k2 === k || !groups.has(k)) return false
        const ym2 = yearMonth(g2.h.date)
        if (!ym2.startsWith(year)) return false
        if (docket) return docketOf(g2) === docket && /-\d\d$/.test(ym2)
        // no docket number: the same authority reported it, and it is no vaguer than this one
        const specific = k2.startsWith('cite:') || docketOf(g2)
        return specific && g2.ts.some((t) => g.ts.includes(t)) && (month ? ym2 === year + month : true)
      }).map(([, g2]) => g2)
      if (cands.length) fold(k, g, cands.find((c) => !c.settled) || cands[0])
    }
  }
  // A report with a month is preferred to one with only a year, which may be the same event again.
  const wanted = [...groups.values()].filter((g) => !g.settled && g.wantedBy)
    .map((g) => ({ t: g.ts.find((t) => t.loadBearing) || g.ts[0], ts: g.ts, h: g.h }))
    .sort((a, b) => (b.ts.some((t) => t.loadBearing) ? 1 : 0) - (a.ts.some((t) => t.loadBearing) ? 1 : 0)
      || (/-\d\d$/.test(yearMonth(b.h.date)) ? 1 : 0) - (/-\d\d$/.test(yearMonth(a.h.date)) ? 1 : 0))
  let n = Math.min(wanted.length, HISTORY_READ_CAP)
  if (!budget.total && n) SOFT_CAP += n * PER_READ
  while (n > 0 && tight(RESERVE_FINALIZE + n * PER_READ)) n--
  const batch = wanted.slice(0, n)
  for (const w of wanted.slice(n)) historyUnread.push(w)
  if (wanted.length > n) (wanted.length > HISTORY_READ_CAP && n === HISTORY_READ_CAP ? coverageGaps : degradation).push(`${wanted.length - n} reported later-history event${wanted.length - n === 1 ? '' : 's'} not read (${n === HISTORY_READ_CAP ? `limit of ${HISTORY_READ_CAP}` : 'budget'})`)
  if (batch.length) {
    log(`The checkers reported ${wanted.length} later order${wanted.length === 1 ? '' : 's'} or opinion${wanted.length === 1 ? '' : 's'} they did not read — reading ${batch.length}.`)
    const histPrompt = ({ t, h }) => `A cite-checker reports that a later order or opinion changed the force of a decision a legal memo
relies on, but did not read it. Find it and read it.

THE DECISION THE MEMO RELIES ON: ${t.citation}
WHAT THE CHECKER REPORTED: ${h.event}${h.citation ? `\nWHERE: ${h.citation}` : ''}${h.date ? `\nDATE: ${h.date}` : ''}

- Locate the later order or opinion itself: python3 "${CL_TOOLS}" history "<the decision's cite>"
  lists the docket entries after the decision and later same-litigation opinions; CourtListener
  holds many orders as opinions or RECAP documents; the court's own site posts orders and
  judgments. Up to THREE searches and FOUR fetch attempts, then stop.
- Read its operative words and report: its citation as printed, its date, what it did to the
  earlier decision (effect), and what force the earlier decision has after it (effectNote). Give
  the operative sentence verbatim in quote. Distinguish an order that vacates the JUDGMENT from
  one that vacates the OPINION, and a grant of rehearing from a decision on rehearing.
- A docket entry whose own text states the disposition counts when the order itself is not
  posted: opened=true, quote the entry, and say in effectNote that this is the docket entry and
  not the order.
- If it does not exist, or does something other than what was reported, say so: effect
  "no-change" or "other" with the facts in effectNote. If you cannot open it, opened=false and
  say in fetchNote what you tried. Never report from memory what an order says.
${tempFiles(slotOf('hist', `${t.gi}|${h.citation || ''}|${h.date || ''}|${h.event}`))}
${SOURCES}`
    const rs = await parallel(batch.map((w) => () => retryOnce(`history-read:${(w.t.citation || '').slice(0, 40)}`, () => agent(histPrompt(w), {
      label: `history-read:${(w.t.citation || '').slice(0, 40)}`,
      phase: 'Verify',
      schema: HISTORY_SCHEMA,
      model: READ_MODEL,
      effort: 'low',
    }))))
    rs.forEach((r, j) => {
      const w = batch[j]
      if (r && r.opened) {
        for (const t of w.ts) {
          if (!historyByGi.has(t.gi)) historyByGi.set(t.gi, [])
          historyByGi.get(t.gi).push({ reported: w.h, read: r })
        }
      } else historyUnread.push(w)
    })
    log(`Later history: ${batch.length - historyUnread.filter((w) => batch.includes(w)).length} of ${batch.length} read.`)
  }
  if (historyUnread.length) coverageGaps.push(`${historyUnread.length} later order${historyUnread.length === 1 ? '' : 's'} or opinion${historyUnread.length === 1 ? '' : 's'} reported by a checker could not be read — named in Limits; the memo must not state the earlier decision's present force as settled`)
}
const historyReads = [...new Map([...historyByGi.values()].flat().map((x) => [x.read, x])).values()] // one per order read

// ---- The run's addresses (1.6.44, T22) ---------------------------------------------------------
// `held` is every address an agent of this run reported for a source: what the survey's searches
// gave (tier search), what a reader opened (opened) or reported without opening (search), the url
// the lookup script printed for a checked case (lookup), a DOI's doi.org address (doi), and any
// address in the question or its notes (question: the person asking gave it). The Draft's own
// citedAuthorities[].url is not a source: the model that writes the memo cannot add an address.
// Built here, before Finalize, so the passes that write the memo are shown these addresses only.
const TIER_RANK = { opened: 5, lookup: 4, doi: 3, search: 2, question: 1 }
const held = new Map() // key -> { url, key, tier, citation }: the best entry for each address
const heldList = [] // every entry, for matching an authority to the addresses held for it
const hold = (url, tier, citation) => {
  const u = webAddress(url)
  if (!u) return
  const e = { url: u, key: addrKey(u), tier, citation: delinkText(citation) }
  heldList.push(e)
  const cur = held.get(e.key)
  if (!cur || TIER_RANK[tier] > TIER_RANK[cur.tier]) held.set(e.key, e)
}
const holdDoi = (doi, citation) => { const d = doiOf(doi); if (d) hold(`https://doi.org/${d}`, 'doi', citation) }
const surveyed = surveys.filter(Boolean).flatMap((s) => s.candidates || [])
for (const c of [...surveyed, ...pool]) { hold(c.url, 'search', c.citation); holdDoi(c.doi, c.citation) }
for (const f of [...readFindings, ...gapFindings, ...citedReads.values()]) {
  if (!f) continue
  hold(f.url, f.opened ? 'opened' : 'search', f.citation)
  holdDoi(f.doi, f.citation)
}
for (const h of historyReads) hold(h.read.url, h.read.opened ? 'opened' : 'search', h.read.citation)
// A checker's url that is the Draft's own url for that authority is held only if another agent of
// the run reported it too, or it is in the form the lookup script prints (a CourtListener opinion
// page, /opinion/<id>/<slug>/): otherwise the checker may only have copied the Draft.
const heldBeforeVerdicts = new Set(held.keys())
for (const v of verdicts) {
  const c = toVerify.find((x) => x.gi === v.index) || toVerify.find((x) => v.citation && norm(x.citation) === norm(v.citation))
  const draftKey = c && !c.gapFill ? addrKey(c.url) : ''
  for (const u of [v.url, ...(Array.isArray(v.urls) ? v.urls : [])]) {
    const k = addrKey(u)
    if (k && k === draftKey && !heldBeforeVerdicts.has(k) && !k.startsWith('cl:opinion:')) continue
    hold(u, 'lookup', v.citation)
  }
}
for (const m of `${QUESTION || ''}\n${NOTES || ''}`.matchAll(/https?:\/\/[^\s<>()"'`[\]]+/gi)) hold(m[0].replace(/[.,;:!?]+$/, ''), 'question', '')
// Which source a citation names, for matching an authority to the addresses held for it: its
// reporter cites, its volume-journal-page triples and its U.S.C. or C.F.R. sections. With none of
// those, the whole citation and the italic title of anything that is not a case. Matching on these
// and not on sameSource, which treats a citation with no reporter cite as matching everything.
// A citation's own part (1.6.44 review): the text before a "(quoting ...)" or "(citing ...)"
// parenthetical, before subsequent history ("aff'd", "rev'd", ...) and before a second citation
// after a semicolon. "Alpha, 1 U.S. 2 (quoting Beta, 3 U.S. 4)" is Alpha alone.
const OWN_CUT = /\s*[([]\s*(?:quoting|citing|quoted in|cited in|in turn quoting|internal quotation)\b|,?\s*\b(?:aff'?d|rev'?d|vacated|cert\.\s*(?:denied|granted|dismissed)|overruled|abrogated|superseded|aff'?g|rev'?g)\b|;/i
const ownCite = (c) => { const s = delinkText(c); const m = s.search(OWN_CUT); return m > 0 ? s.slice(0, m) : s }
// A statute's code and section, for a citation worded another way: "Cal. Penal Code § 187(a)" and
// "California Penal Code section 187" are both "cal penal code 187". The last three words of the
// code's name before the section sign (or "section"), state names shortened as in citations,
// "Annotated" dropped; the section without its subsections. Not for U.S.C. and C.F.R., which have
// their own key with the title number.
const STATE_ABBR = { 'new hampshire': 'nh', 'new jersey': 'nj', 'new mexico': 'nm', 'new york': 'ny', 'north carolina': 'nc', 'north dakota': 'nd', 'rhode island': 'ri', 'south carolina': 'sc', 'south dakota': 'sd', 'west virginia': 'wva', 'district of columbia': 'dc', alabama: 'ala', arizona: 'ariz', arkansas: 'ark', california: 'cal', colorado: 'colo', connecticut: 'conn', delaware: 'del', florida: 'fla', georgia: 'ga', hawaii: 'haw', illinois: 'ill', indiana: 'ind', kansas: 'kan', kentucky: 'ky', louisiana: 'la', maine: 'me', maryland: 'md', massachusetts: 'mass', michigan: 'mich', minnesota: 'minn', mississippi: 'miss', missouri: 'mo', montana: 'mont', nebraska: 'neb', nevada: 'nev', oklahoma: 'okla', oregon: 'or', pennsylvania: 'pa', tennessee: 'tenn', texas: 'tex', vermont: 'vt', virginia: 'va', washington: 'wash', wisconsin: 'wis', wyoming: 'wyo' }
const CODE_WORD = { statutes: 'stat', statute: 'stat', revised: 'rev', general: 'gen', consolidated: 'consol', compiled: 'comp', annotated: '', ann: '' }
const statKeys = (s) => {
  const out = []
  for (const m of String(s || '').matchAll(/(?:§+|\bsec(?:tion|s?\.)\s)\s*(\d[\w.:-]*)/gi)) {
    const words = []
    for (const tok of String(s).slice(Math.max(0, m.index - 80), m.index).trim().split(/\s+/).reverse()) {
      if (!tok || words.length >= 6 || /[,;:]$/.test(tok) || !/^[A-Z&]/.test(tok)) break
      words.unshift(tok)
    }
    let name = words.join(' ').toLowerCase().replace(/[.'’]/g, '')
    for (const [full, ab] of Object.entries(STATE_ABBR)) name = name.replace(new RegExp(`\\b${full}\\b`, 'g'), ab)
    const code = name.split(/\s+/).map((w) => (w in CODE_WORD ? CODE_WORD[w] : w)).filter(Boolean).slice(-3)
    if (!code.length || code.some((w) => /^(?:usc|usca|uscs|cfr)$/.test(w))) continue
    out.push(`stat ${code.join(' ')} ${m[1].replace(/\(.*$/, '').replace(/[.:-]+$/, '').toLowerCase()}`)
  }
  return out
}
// Every key a text gives: reporter cites, volume-publication-page triples, U.S.C. and C.F.R.
// sections and other codes' sections.
const textKeys = (s) => {
  const t = delinkText(s)
  const ks = new Set([...citeKeys(t), ...TRIPLE_KEYS(t), ...statKeys(t)])
  for (const m of t.matchAll(/\b(\d{1,3})\s+(U\.?\s?S\.?\s?C|C\.?\s?F\.?\s?R)\.?\s*(?:A\.?\s*)?§+\s*([0-9][\w.-]*)/g)) ks.add(`${m[2].replace(/[^A-Za-z]/g, '').toLowerCase()} ${m[1]} ${m[3].replace(/[.-]+$/, '')}`)
  return [...ks]
}
// The keys of a citation: those of its own part only.
const srcKeys = (c) => textKeys(ownCite(c))
const titleKey = (c) => {
  const s = ownCite(c)
  const t = (s.match(/\*([^*\n]{12,200})\*/) || [])[1] || ''
  return t && !/\bv\.\s/.test(t) ? norm(t) : ''
}
// The author of a work cited by title: what stands before the italic title.
const authorOf = (c) => { const s = ownCite(c); const i = s.indexOf('*'); return i > 0 ? norm(s.slice(0, i)) : '' }
// The names of a source, for words that name it without its cite: what its citation gives before
// the first comma, if two words or more, and for a case each party with at least four letters that
// is not a word every caption shares.
const GENERIC_PARTY = new Set(['united states', 'state', 'people', 'commonwealth', 'the state', 'united states of america', 'in re', 'ex parte', 'unknown', 'doe', 'john doe', 'jane doe'])
const nameKeys = (c) => {
  const lead = ownCite(c).split(/,\s*(?=\d|No\.)|\s+\(/)[0].replace(/[*_]/g, '')
  const first = norm(lead.split(',')[0])
  const whole = first.includes(' ') && first.replace(/\s/g, '').length >= 6 && !GENERIC_PARTY.has(first) ? [first] : []
  if (!/\sv\.?\s/.test(lead)) return whole
  const out = [norm(lead), ...whole]
  for (const p of lead.split(/\s+v\.?\s+/)) { const n = norm(p); if (n.replace(/\s/g, '').length >= 4 && !GENERIC_PARTY.has(n)) out.push(n) }
  return [...new Set(out)].filter(Boolean)
}
// The edition and years a work's citation gives after its title (1.6.44 review): the edition
// ("2d ed.") and the four-digit years inside its parentheses. Two editions of one title, or one
// title in two years, are two authorities.
const editionOf = (c) => {
  const s = ownCite(c)
  const tail = s.slice(s.lastIndexOf('*') + 1)
  const parens = [...tail.matchAll(/\(([^()]*)\)/g)].map((m) => m[1]).join(' ')
  return { ed: ((parens.match(/\b(\d+(?:st|nd|rd|th|d))\s+ed\b/i) || [])[1] || '').toLowerCase(), years: parens.match(/\b(?:1[5-9]|20)\d\d\b/g) || [] }
}
const sameEdition = (a, b) => {
  const ea = editionOf(a), eb = editionOf(b)
  if (ea.ed && eb.ed && ea.ed !== eb.ed) return false
  return !(ea.years.length && eb.years.length && !ea.years.some((y) => eb.years.includes(y)))
}
const sameAuthority = (a, b) => {
  const ka = srcKeys(a), kb = srcKeys(b)
  if (ka.length && kb.length) return ka.some((k) => kb.includes(k))
  const na = norm(ownCite(a)), nb = norm(ownCite(b))
  if (na && na === nb) return true
  // Two works with one title are one only if neither names a different author, edition or year.
  const ta = titleKey(a), tb = titleKey(b)
  const aa = authorOf(a), ab = authorOf(b)
  return !!ta && ta === tb && (!aa || !ab || aa === ab) && sameEdition(a, b)
}
// The entries held for one authority of `tagged`: those whose citation names the same source, and
// the url its own verdict reported.
const heldFor = (t) => {
  const out = heldList.filter((e) => e.citation && sameAuthority(e.citation, t.citation))
  for (const u of [t.v && t.v.url, ...((t.v && Array.isArray(t.v.urls)) ? t.v.urls : [])]) {
    const k = addrKey(u)
    if (k && held.has(k) && !out.some((e) => e.key === k)) out.push(held.get(k))
  }
  return out
}
const heldUrlFor = (t) => {
  const es = heldFor(t).sort((a, b) => TIER_RANK[b.tier] - TIER_RANK[a.tier])
  return es.length ? es[0].url : ''
}
log(`Addresses held for linking: ${held.size} distinct (${heldList.length} reported).`)

const historyBlock = (t) => (historyByGi.get(t.gi) || []).map(({ read: r }) =>
  `  LATER HISTORY, read this run: ${r.citation || '(not identified)'}${r.date ? ` (${r.date})` : ''} — effect on the decision above: ${r.effect || 'not stated'}. ${r.effectNote || ''}${r.quote ? `\n  Operative words: "${r.quote}"` : ''}${webAddress(r.url) ? `\n  URL: ${webAddress(r.url)}` : ''}`).join('\n')
const HISTORY_WEAVE = `A research agent opened and read the later order or opinion listed for it. Where the memo
  relies on the earlier decision, state its present force accurately and with the date: what was
  vacated (the judgment, the opinion, or both), reversed, or set for rehearing, and when. Add the
  later history to the citation ("vacated, No. … (D.C. Cir. Oct. 15, 2020) (en banc)") and cite
  the later order where the memo relies on it. Then check every sentence that depends on the
  earlier decision having been in force: how long it stood, what it settled, what followed from
  it. Correct each one, and narrow any conclusion that leaned on it.`
const historyUnreadReport = historyUnread.map(({ t, h }) => `- ${t.citation}: a checker reports "${h.event}"${h.citation ? ` (${h.citation})` : ''}${h.date ? `, ${h.date}` : ''} — NOT READ by anyone this run`).join('\n')

// ---- Phase 6: finalize -----------------------------------------------------
phase('Finalize')
// How a post-draft addition is woven in; shared by the call-in and the Finalize pass. Written
// after the first live run (2026-11-16): told only to make the lightest change, the call-in added
// two gap-fill opinions beside tables, counts and a title that still described the original set,
// and cited them inline in a footnoted memo.
const GAP_WEAVE = `Weave each one into the memo where the draft noted the gap, with its cite, subject to its
  cite-check verdict, and remove the corresponding gap note. A research agent opened and read each
  one this run, so it is part of what the memo read: never describe one as unread, as a candidate,
  or as something the memo only heard about. Carry it all the way through, so that the memo reads
  as if the authority had been in it from the start:
  * TABLES: where the memo has a table listing or classifying the authorities it read, add a row.
  * COUNTS: where the memo counts or tallies its sources (the title, a scope note, the Brief
    Answer or short answers, a table, the Assessment, the Conclusion), update every count, so
    that each number means one thing throughout. Never leave an old count standing beside a note
    that the addition is outside it.
  * CITATION STYLE: cite it the way the memo cites its other authorities. In a memo that uses
    footnotes, give it a footnote: a new marker with the next unused number, and its definition
    added directly after the memo's last existing footnote definition. No inline citation there.
  * NOT CONFIRMED: an addition whose cite-check verdict is "unverified" is still woven in as a
    source this run read, with a plain statement of what the cite-check did and did not confirm
    in place of the generic "reportedly" caveat. No conclusion may rest on it alone.`
const verifyLine = (t) =>
  `- [${t.v.verdict}${t.v.basis ? ` | ${t.v.basis}` : ''} | tier: ${t.check}] ${t.citation}${t.v.correctedCitation ? ` -> ${t.v.correctedCitation}` : ''}${
    t.v.currentTreatment ? ` (${t.v.currentTreatment})` : ''
  }${t.v.notes ? ` — ${t.v.notes}` : ''}`
const verifyReport = tagged.map(verifyLine).join('\n')
// The same results for the Finalize prompt, each with the address the run holds for it (1.6.44):
// the Table of Authorities links each row from this line. The Finalize-dead Limits section prints
// verifyReport as it was, with no addresses.
const verifyReportLinked = tagged
  .map((t) => { const u = heldUrlFor(t); return verifyLine(t) + (u ? `\n  URL: ${u}` : '') })
  .join('\n')

const gapReport = tagged
  .filter((t) => t.gapFill)
  .map(
    (t) =>
      `- ${t.citation} [read this run by a research agent | cite-check: ${t.v.verdict}]\n  Proposition: ${t.proposition || ''}\n  Quote: ${t.quote || '(none)'} ${t.pincite ? '@ ' + t.pincite : ''}\n  URL: ${heldUrlFor(t)}`
  )
  .join('\n')

// Read what the draft cites (args.readCited): what each post-draft reader found, and how the memo
// takes it in. Shared by the call-in and the Finalize pass, like GAP_WEAVE.
const SUPPORT_LABEL = {
  'supports': 'SUPPORTS the memo\'s statement',
  'supports-with-qualification': 'supports it only WITH A QUALIFICATION',
  'does-not-support': 'DOES NOT SUPPORT the memo\'s statement',
  'not-addressed': 'DOES NOT ADDRESS the point',
}
const supportOf = (t) => SUPPORT_LABEL[t.citedRead && t.citedRead.support] || 'support not reported by the reader'
const citedReadBlock = (t) => {
  const r = t.citedRead
  return `- ${t.citation} [read after drafting by a research agent | the source ${supportOf(t)} | cite-check: ${t.v.verdict}]${
    r.citation && !sameSource(t.citation, r.citation) ? `\n  THE READER OPENED A SOURCE WITH A DIFFERENT CITATION: ${r.citation}. Treat the memo's citation as unconfirmed unless the cite-check corrected it to this.` : ''}
  The memo cites it for: ${t.proposition || '(not stated)'}
  What the source says: ${r.supportNote || r.proposition || '(the reader gave no note)'}
  Quote: ${r.quote || '(none)'} ${r.pincite ? '@ ' + r.pincite : ''}${r.posture ? `\n  Posture: ${r.posture}` : ''}${r.limitation ? `\n  Limitation/adverse: ${r.limitation}` : ''}${r.separateOpinions ? `\n  Separate opinions: ${r.separateOpinions}` : ''}
  URL: ${heldUrlFor(t)}`
}
const CITED_WEAVE = `The draft cited each of these from a search result or another source's description, hedged
  as unread. A research agent has since opened and read it, so it is now part of what the memo
  read: never describe one as unread. What to do depends on what the reader found:
  * SUPPORTS: remove the unread hedge ("reportedly", "per its abstract", "according to a
    summary") from the memo's use of it. Where it strengthens the sentence, you may add the
    reader's verbatim quote with its pincite, copied exactly as given.
  * WITH A QUALIFICATION: remove the hedge and restate the sentence so that it carries the limit,
    condition or posture (dicta, concurrence, dissent) the reader reports.
  * DOES NOT SUPPORT, or DOES NOT ADDRESS the point: the memo may not cite it for that statement.
    Say what the source does say, per the reader's note, or remove the cite, and narrow any
    conclusion that leaned on it to what the remaining authorities support.
  * SUPPORT NOT REPORTED: remove the hedge only; change nothing else on the reader's account.
  * COUNTS: where the memo counts the sources it read (the title, a scope note, a table, the
    Conclusion), update every count.
  * All of this is subject to the cite-check verdict: for an "unverified" one, state plainly what
    the cite-check did not confirm, and let no conclusion rest on it alone.`

const researchGapReport = [
  ...deadSurveys.map((j) => `- ${j.what} did not run (the search agent failed twice)`),
  ...mustMissed.map((m) => `- A SOURCE THE QUESTION NAMES WAS NOT READ: ${m.source}${m.note ? ` (${m.note})` : ''}. Put this FIRST in Limits, in plain words, and make sure nothing in the memo describes that source as if it had been read`),
  ...mustWeak.map((m) => `- A SOURCE THE QUESTION NAMES WAS ${weakWord(m)}: ${m.source}${m.basisNote ? ` (${m.basisNote})` : ''}. Put this near the top of Limits, and make sure the memo rests nothing on a part of it nobody read`),
  ...deadReads.map((c) => `- ${c.citation || c.url} — selected for a full read, never read (the reading agent failed twice); it appears in the findings only as an unread lead`),
].join('\n')

// The memo from here on is the draft plus applied edits; no agent retypes it (see applyEdits).
let memo = draft.memoDraft || ''
let editsApplied = 0
const unapplied = calibrationUnapplied.map((f) => ({ ...f, pass: 'calibration' }))

// Which cite-check results change what the memo can CLAIM, as opposed to how it cites? Decided
// here from the verdicts, not by a model: a load-bearing authority that failed verification (or
// that no checker examined), negative treatment of a load-bearing authority, an authority the
// panel verified over a minority objection, and every gap-fill authority to be woven in. That
// includes a gap-fill authority the cite-check could not confirm: left to the clerical pass, the
// first live run's memo described one as an unread candidate although the run had read it.
const substantiveByGi = new Map()
const addSubstantive = (t, reason) => {
  const e = substantiveByGi.get(t.gi) || { t, reasons: [] }
  if (!e.reasons.includes(reason)) e.reasons.push(reason)
  substantiveByGi.set(t.gi, e)
}
for (const t of tagged) {
  if (t.gapFill) {
    addSubstantive(t, t.v.verdict === 'unverified' ? 'POST-DRAFT ADDITION that the cite-check did NOT confirm' : 'POST-DRAFT ADDITION to weave in')
    continue
  }
  // A source read after drafting that does not bear out what the memo says of it changes what
  // the memo can claim. One that supports it only loses its hedge, which Finalize does.
  if ((historyByGi.get(t.gi) || []).some(({ read: r }) => !['affirmed', 'no-change'].includes(r.effect))) {
    addSubstantive(t, 'LATER HISTORY of this authority, read this run')
  }
  if (t.citedRead && t.citedRead.support !== 'supports') {
    addSubstantive(t, `READ AFTER DRAFTING: the source ${supportOf(t)}`)
  }
  if (!t.loadBearing) continue
  if (t.v.verdict === 'unverified') addSubstantive(t, /NOT CHECKED/.test(t.v.notes || '') ? 'load-bearing authority that NO CHECKER EXAMINED' : 'load-bearing authority that FAILED VERIFICATION')
  else if (hasNegativeTreatment(t.v.currentTreatment)) addSubstantive(t, 'NEGATIVE TREATMENT of a load-bearing authority')
}
for (const p of panelObjections) {
  const t = tagged.find((x) => x.gi === p.gi)
  if (t) addSubstantive(t, 'VERIFIED OVER A MINORITY OBJECTION')
}
const substantive = [...substantiveByGi.values()]

// The call-in: with Finalize on a cheaper model, those items go to ONE call on the session model
// first (no model override), which returns edits like every other pass. If it is switched off,
// squeezed out by the budget, or dies twice, the Finalize pass applies the items itself, as it
// always did, and the result says so.
let callIn = !FINALIZE_MODEL ? 'not applicable (Finalize ran on the session model)'
  : !substantive.length ? 'not needed'
    : !ESCALATE ? 'off (args.escalate:false)'
      : tight(RESERVE_FINALIZE) ? 'skipped (budget)' : 'wanted'
let handled = []
if (callIn === 'wanted') {
  log(`Cite-check results change what the memo can claim for ${substantive.length} authorit${substantive.length === 1 ? 'y' : 'ies'} — calling in the session model for those before the ${FINALIZE_MODEL} Finalize pass.`)
  const itemBlock = ({ t, reasons }) =>
    `- ${t.citation}\n  Why it is here: ${reasons.join('; ')}\n  Cite-check: [${t.v.verdict}${t.v.basis ? ` | ${t.v.basis}` : ''} | tier: ${t.check}]${t.v.correctedCitation ? ` -> ${t.v.correctedCitation}` : ''}${t.v.currentTreatment ? ` (${t.v.currentTreatment})` : ''}${t.v.notes ? ` — ${t.v.notes}` : ''}${
      t.gapFill ? `\n  Read this run: a research agent opened this source and reported what follows.\n  Proposition: ${t.proposition || ''}\n  Quote: ${t.quote || '(none)'} ${t.pincite ? '@ ' + t.pincite : ''}\n  URL: ${heldUrlFor(t)}` : ''}${
      t.citedRead ? `\n  Read after drafting:\n  ${citedReadBlock(t).replace(/\n/g, '\n  ')}` : ''}${
      historyByGi.has(t.gi) ? `\n${historyBlock(t)}` : ''}`
  const revise = await retryOnce('finalize:revise', () => agent(
    `You are revising a legal research memo after its citations were checked. A separate clerical pass
runs after you: it corrects citation forms, tags unchecked authorities, runs the quantifier and
consistency scans, and writes the Table of Authorities and the Limits section. Leave all of that
to it. Your job is ONLY the authorities listed under ITEMS, because each one changes what the memo
can claim. Make the LIGHTEST change that leaves the memo saying no more than its checked
authorities support. Do not rewrite, restyle, or compress anything else. The one exception is a
POST-DRAFT ADDITION, which is carried all the way through the memo as described under it.

What each kind of item calls for:
- A load-bearing authority that FAILED VERIFICATION, or that NO CHECKER EXAMINED: the analysis
  rests on it. Remove the memo's reliance on it, or downgrade it to an explicit caveat
  ("reportedly / could not be independently confirmed"; for one nobody examined, say that it was
  not independently checked), and narrow any conclusion that depended on it to what the remaining
  authorities support. Never present it as settled law.
- NEGATIVE TREATMENT of a load-bearing authority: reflect it in the text where the memo relies on
  the authority (e.g. "overruled by…") and narrow the reliance to what survives. A treatment that
  begins "VOTERS REPORT DIFFERENT TREATMENT" lists what each checker found: if ANY of them reports
  negative treatment, reflect that one and say that the checkers differed. One checker's "no
  negative treatment found" does not cancel another's overruling.
- VERIFIED OVER A MINORITY OBJECTION (quoted in the item as "MINORITY OBJECTION"): a majority does
  not resolve an objection. Where it names a narrower holding, an omitted limiting fact, a
  mischaracterized posture (dictum, dissent, arguendo) or a narrower claim than the proposition,
  qualify the memo's use of that authority in the sentence that cites it. Never present such an
  authority as settled support.
- POST-DRAFT ADDITION (one to weave in, or one the cite-check did NOT confirm): an authority
  retrieved after drafting to fill a gap the draft itself flagged.
  ${GAP_WEAVE}
- READ AFTER DRAFTING: an authority the draft cited unread, which a research agent has now read.
  ${CITED_WEAVE}
- LATER HISTORY of this authority, read this run:
  ${HISTORY_WEAVE}
- FOLLOW-THROUGH: if a change above leaves the title, the Brief Answer, the Introduction or the
  Conclusion saying more or less than the Discussion now supports, edit those lines too.

${BODY_RULE}

${EDIT_RULES}
${substantive.some((s) => s.t.gapFill) ? BLUEBOOK_LINKS : ''}

QUESTION: ${QUESTION}

=== ITEMS ===
${substantive.map(itemBlock).join('\n')}

=== MEMO ===
${memo || '(empty draft)'}`,
    withMainModel({ schema: EDITS_SCHEMA, label: 'finalize:revise', phase: 'Finalize', effort: 'medium' })
  ))
  if (revise && Array.isArray(revise.edits)) {
    const r = await applyWithRepair(memo, revise.edits, 'revision call-in', 'Finalize')
    if (r.rejected) {
      callIn = 'failed (its edits were discarded)'
    } else {
      memo = r.text
      editsApplied += r.applied
      unapplied.push(...r.failed.map((f) => ({ ...f, pass: 'revision call-in' })))
      handled = substantive
      callIn = 'ran'
      log(`Revision call-in: ${r.applied} edit${r.applied === 1 ? '' : 's'} applied${r.failed.length ? `, ${r.failed.length} could not be located` : ''}.`)
    }
  } else {
    callIn = 'failed (the agent died twice)'
  }
  if (callIn !== 'ran') log(`Revision call-in ${callIn} — the ${FINALIZE_MODEL} Finalize pass applies those items itself.`)
}
const gapHandled = handled.some((h) => h.t.gapFill)
const historyLeft = tagged.filter((t) => historyByGi.has(t.gi) && !handled.some((h) => h.t.gi === t.gi))
// Post-draft reads the call-in did not take: the ones that support the memo's statement, and all
// of them when there was no call-in.
const citedReadLeft = tagged.filter((t) => t.citedRead && !handled.some((h) => h.t.gi === t.gi))
const readInFull = tagged.filter((t) => t.wasRead && t.readBasis === 'full-text').length
const readPartial = tagged.filter((t) => t.wasRead && t.readBasis === 'partial')
const readAnalysis = tagged.filter((t) => t.wasRead && t.readBasis === 'analysis-tool')
const citedUnreadEnd = tagged.length - readInFull - readPartial.length - readAnalysis.length

const finalizePrompt = `You are finalizing a legal research memo. Apply the cite-check results to the draft with the
LIGHTEST touch needed. Do not rewrite, restyle, or compress.

${BODY_RULE} This binds your edits: what a checker or a reader did or could not do belongs in the
Limits section you write, in a footnote in a few words, or nowhere. In Limits, give each proposed
but unconfirmed citation correction ONE line (the authority and what needs confirming); do not
reproduce the checkers' proposals.

${EDIT_RULES}

Make these changes:
- Replace any "needs-correction" citation with its corrected form.
- Where a currentTreatment notes negative treatment, reflect it in the text (e.g. "overruled by…").
  A treatment that begins "VOTERS REPORT DIFFERENT TREATMENT" lists what each checker found: if
  ANY of them reports negative treatment, reflect that one in the text, say that the checkers
  differed, and name the authority in Limits as needing a citator check. One checker's "no
  negative treatment found" does not cancel another's overruling.
- A note reading "PROPOSED CORRECTION NOT ADOPTED" is one checker's proposed citation that the
  other checkers did not share. Do NOT apply it. Keep the citation as written and list it in
  Limits under "Citation corrections proposed but not confirmed", with the proposal quoted.
- For any "unverified" authority: either remove the sentence's reliance on it or downgrade it to an
  explicit caveat ("reportedly / could not be independently confirmed"). Never present an unverified
  authority as settled law.
- QUANTIFIER AUDIT (one scan, edit in place): find any "first / only / never / always / settled /
  overwhelmingly / dominant / rare / erased / dead" or equivalent frequency/priority/finality claim
  that the memo's own disclosed research design cannot support, and downgrade it to sample-scoped
  language ("in the leading cases reviewed", "the earliest clean statement found in this
  research"). Cite-checks confirm sources; they do not license generalizations.
- CONSISTENCY AUDIT (one scan, edit in place — read the memo as a whole, not section by section):
  the Brief Answer or Introduction, the Discussion, the Conclusion and the Limits section must tell
  one story. Fix the summary sections to match the Discussion and the cite-check results, never the
  reverse: a confidence stated up top that the weakest load-bearing authority's verification basis
  or the Limits section cannot support; a bottom line stated as settled while the Discussion names
  contrary or limiting authority it does not resolve; a qualification the Discussion adds that the
  Conclusion drops; an absolute ("no court has", "uniformly") that a later section undercuts; a
  date, count or number that differs between sections.
${skipCount ? `- Authorities marked "unchecked" were NOT cite-checked (the token budget ran out) —
  this is different from unverified. KEEP them as cited, but tag each one's first citation with
  "[not independently cite-checked]" and list them separately in the Limits section.` : ''}
${checkGapReport ? `- CITE-CHECK COVERAGE GAPS: the checking agents for the authorities below FAILED (not
  "could not confirm" — nothing was checked). Those marked "no ... returned" carry an
  "unverified" verdict above because no evidence came back; treat them like unverified in the
  text, but in the Limits section list them under their own heading, "Not independently
  checked (checker failure)", distinct from authorities a checker examined and rejected. A
  "short refutation panel" authority was decided by fewer than 3 adversarial voters — keep it as
  cited, but name it in the Limits section as single- or two-checker verified.
${checkGapReport}` : ''}
${panelObjections.length ? `- MINORITY OBJECTIONS: the authorities below were verified by their refutation panel over
  one voter's evidenced objection (quoted in their cite-check results as "MINORITY OBJECTION").
  A majority does not resolve an objection. Where it names a narrower holding, an omitted
  limiting fact, a mischaracterized posture (dictum, dissent, arguendo) or a narrower claim than
  the proposition, qualify the memo's use of that authority in the sentence that cites it. Where
  the memo's own record cannot resolve it, keep the cite, state the qualification, and list the
  authority under its own heading in Limits, "Verified over an objection", with the objection
  quoted. Never present such an authority as settled support.
${panelObjections.map((p) => `  - ${p.citation}: ${p.objections.join(' | ')}`).join('\n')}` : ''}
${researchGapReport ? `- RESEARCH COVERAGE GAPS: the parts of the research below did NOT run or did not return (agent
  failures, not judgments about the sources). State each in the Limits section in plain words. If
  a search vector did not run, do not let the memo make an absence claim ("no court has", "the
  literature does not address") that depends on what that vector would have searched.
${researchGapReport}` : ''}
${gapReport && !gapHandled ? `- POST-DRAFT ADDITIONS: the authorities below were retrieved after drafting to fill
  gaps the draft itself flagged.
  ${GAP_WEAVE}` : ''}
${historyLeft.length ? `- LATER HISTORY: for the authorities listed under that heading below.
  ${HISTORY_WEAVE}` : ''}
${historyUnreadReport ? `- LATER HISTORY REPORTED BUT NOT READ: a checker reported the events below and nobody opened
  them. Do not state them as fact in the body. Where the memo relies on the earlier decision's
  present force, say that its later history was not confirmed, and list each one in Limits under
  "Later history to confirm".
${historyUnreadReport}` : ''}
${citedReadLeft.length ? `- READ AFTER DRAFTING: the authorities listed under that heading below.
  ${CITED_WEAVE}` : ''}
${handled.length ? `- ALREADY REVISED: an earlier pass has changed the memo's text for the authorities below (a
  failed verification, negative treatment, a minority objection, a post-draft addition woven
  in, a source read after drafting, or later history read this run). For these authorities this overrides the text instructions above: do NOT edit the memo's
  reliance on them again. Correct a citation's form if the results call for it, and report them
  in the Table of Authorities and the Limits section exactly as their verdicts require.
${handled.map((h) => `  - ${h.t.citation} (${h.reasons.join('; ')})`).join('\n')}` : ''}
- Append two sections. Return each one complete, heading included, in its own field
  (tableOfAuthorities, limits), NOT as edits: the script places them after the memo's last line.
  * **Table of Authorities** (only verified/corrected authorities, grouped by type), with a
    **Validation** column copied from each authority's "tier:" label in the cite-check results:
    "verified (3-voter refutation panel)" / "verified (short refutation panel)" / "corrected
    (... refutation panel)" / "checked (existence + citing-opinion treatment probe)" / "checked
    (existence + citation; no treatment probe for this source type)" / "not validated (...)". An
    authority labelled "refuted (...)" or "checked — could not be confirmed" is unverified and
    does not belong in the table. A checked case and a
    panel-verified case look identical in prose, so the label is the only place the reader can
    tell them apart. Under the table, ONE sentence naming which authorities got the refutation
    panel and why (load-bearing), and which were only checked; if NO authority got the panel
    (lean mode), say so in as many words — never let an unlabeled table read as "all verified".
  * **Limits of this research** — open it with the read coverage, in these numbers: of the
    ${tagged.length} authorit${tagged.length === 1 ? 'y' : 'ies'} the memo cites, ${readInFull} ${readInFull === 1 ? 'was' : 'were'} opened and read in full by a research agent this run${citedReads.size ? ` (${citedReads.size} of them after the draft was written)` : ''},${readPartial.length ? ` ${readPartial.length} ${readPartial.length === 1 ? 'was' : 'were'} read only in part (${readPartial.map((t) => t.citation).join('; ')}),` : ''}${readAnalysis.length ? ` ${readAnalysis.length} ${readAnalysis.length === 1 ? 'is' : 'are'} known only through an analysis tool's account, which is not a read (${readAnalysis.map((t) => t.citation).join('; ')}),` : ''} and
    ${citedUnreadEnd} ${citedUnreadEnd === 1 ? 'is' : 'are'} cited from a search result, an abstract or another source's description. Then: what could not be verified, gaps, that ONLY free/open-web sources
    were used, and that a Westlaw/Lexis pass plus a manual Bluebook check is recommended before
    publication or filing. Disclose the VERIFICATION BASIS mix using the labels in the cite-check
    results (direct-full-text / authoritative-reproduction / secondary-corroboration /
    citation-only): say how many authorities sit at each level and name any LOAD-BEARING authority
    verified only at "secondary-corroboration" or "citation-only". A global claim like "all
    authorities verified" must match the WEAKEST material authority — if the levels are mixed,
    say they are mixed.
  * In the Table of Authorities, each row links its authority in the same form as the memo (the
    LINKS item below), from the URL line under that authority in the cite-check results; a row
    whose authority has no URL line has no link.
${BLUEBOOK_LINKS}

=== CITE-CHECK RESULTS ===
${verifyReportLinked || '(none)'}
${gapReport ? `\n=== POST-DRAFT ADDITIONS ===\n${gapReport}\n` : ''}${historyLeft.length ? `\n=== LATER HISTORY ===\n${historyLeft.map((t) => `- ${t.citation}\n${historyBlock(t)}`).join('\n')}\n` : ''}${citedReadLeft.length ? `\n=== READ AFTER DRAFTING ===\n${citedReadLeft.map(citedReadBlock).join('\n')}\n` : ''}
=== DRAFT MEMO ===
${memo || '(empty draft)'}

Return the edits, the Table of Authorities section and the Limits section.`
// A result with no Limits section is treated as a dead agent: the section is not optional.
// A Finalize pass that dies twice does NOT abort the run. Until 1.6.33 it did, which threw away a
// finished draft and every read and check behind it at the last step (a usage limit or a dropped
// connection late in a run is enough to kill the agent twice). The run now returns the draft as
// it stands, with a Limits section written here in code: it says the pass did not run and gives
// the cite-check results as the checkers returned them, since none of them reached the text.
let final = await retryOnce('Finalize', async () => {
  const r = await agent(finalizePrompt, withFinalizeModel({ schema: FINAL_SCHEMA, phase: 'Finalize', effort: 'medium' }))
  return r && String(r.limits || '').trim() ? r : null
})
const finalizeRan = !!final
if (!finalizeRan) {
  log('Finalize failed twice — returning the draft as written, with the cite-check results listed under it.')
  coverageGaps.push('the Finalize pass did not run (its agent failed twice) — the memo is the DRAFT AS WRITTEN: the cite-check results were NOT applied to its text and it has no Table of Authorities; the results are listed in its Limits section')
  const n = (k, one, many) => `${k} ${k === 1 ? one : many}`
  final = {
    edits: [],
    tableOfAuthorities: '',
    limits: [
      '## Limits of this research',
      '**This memo is an unrevised draft.** The last step of the research, which corrects the text against the citation check and writes the Table of Authorities, did not run: its agent failed twice. Nothing in the citation-check results below has been applied to the memo above. Before relying on an authority, read its result here.',
      `Read coverage: of the ${n(tagged.length, 'authority', 'authorities')} the memo cites, ${n(readInFull, 'was', 'were')} opened and read in full by a research agent this run${readPartial.length ? `, ${n(readPartial.length, 'was', 'were')} read in part` : ''}${readAnalysis.length ? `, ${n(readAnalysis.length, 'is', 'are')} known only through an analysis tool` : ''}, and ${n(citedUnreadEnd, 'is', 'are')} cited from a search result, an abstract or another source's description.`,
      `Citation-check results, as the checkers returned them (not applied to the text):\n\n${verifyReport || '(none)'}`,
      gapReport ? `Authorities retrieved after drafting, not worked into the text:\n\n${gapReport}` : '',
      'Only free and open-web sources were used. A Westlaw or Lexis pass and a manual Bluebook check are recommended before publication or filing.',
    ].filter(Boolean).join('\n\n'),
  }
}
const finalPass = await applyWithRepair(memo, final.edits, 'finalize', 'Finalize')
memo = finalPass.text
editsApplied += finalPass.applied
unapplied.push(...finalPass.failed.map((f) => ({ ...f, pass: 'finalize' })))
log(`Finalize: ${finalPass.applied} edit${finalPass.applied === 1 ? '' : 's'} applied${finalPass.failed.length ? `, ${finalPass.failed.length} could not be located` : ''}.`)
if (finalPass.rejected) coverageGaps.push('the Finalize edits were discarded (they would have cut the memo by more than 40%) — the cite-check results were NOT applied to the memo text; rely on the Table of Authorities and the Limits section, and apply the corrections by hand')
// An edit nobody could place is disclosed in the memo and returned for the skill to apply by
// hand. It is never dropped: it may be the caveat on an authority that failed verification.
const oneLine = (s, n) => { const t = String(s || '').replace(/\s+/g, ' ').trim(); return t.length > n ? t.slice(0, n) + '…' : t }
const unappliedNotice = unapplied.length
  ? `**Changes not made automatically.** ${unapplied.length} change${unapplied.length === 1 ? '' : 's'} that the checking passes called for could not be placed in the memo text and ${unapplied.length === 1 ? 'was' : 'were'} NOT made:\n${unapplied.map((u) => `- ${oneLine(u.why, 200) || 'change to the passage beginning: ' + oneLine(u.find, 80)}`).join('\n')}`
  : ''
if (unapplied.length) coverageGaps.push(`${unapplied.length} edit${unapplied.length === 1 ? '' : 's'} could not be placed in the memo text — listed at the end of its Limits section and returned in finalize.unappliedEdits to be applied by hand`)

// ---- Links (1.6.44, T22) ------------------------------------------------------------------------
// Three steps over the memo's text, then a count, then a block that ends the Limits section.
//  1. Every address in the memo is compared with `held` (scrubAddresses). One the run does not hold
//     is taken out: an inline link or an image keeps its words; a bare address, an autolink, or
//     the address of a reference definition or an HTML attribute becomes REMOVED_WORDS. Each is
//     listed. A destination is decoded first (backslash escapes, character references). Any scheme
//     is an address (https:, ftp:, mailto:, javascript:, file:, ...), and so are //host, a leading
//     www. and a destination whose first segment is a host name (example.org/page); a path with no
//     host ("/she", "a") and an anchor in the memo ("#x") are left as written. The Caselaw Access
//     Project page of a U.S. Reports cite (https://static.case.law/us/V/html/PPPP-01.html, lower
//     case) counts as held for that authority only, and only if a checker of this run confirmed it.
//     A link on a heading line is reduced to its words; a kept link loses its title, and a label
//     that is itself an address becomes the destination's host.
//  2. Every link left is tied to a source (tieLinks): its words (the label, else the citation after
//     it up to the next semicolon or sentence end, else the citation before it) are matched with the
//     listed authorities. A link whose words name a source other than any the run holds its
//     address for is taken out and listed. One whose words name no listed authority is kept and
//     listed. Only a link tied to an authority counts as linking it.
//  3. Each authority the memo's text names is counted linked or not; citations in the text that
//     match no listed authority are counted too, and the block never then says all are linked.
// Code spans and fenced code blocks are left alone, as CommonMark reads them; an unclosed fence, an
// indented block and a code span that runs over a line end are read as text, so the check errs
// toward reading an address.
const REMOVED_WORDS = "[address removed: not from this run's sources]"
const PUA = /[-]/g // the marks scrubAddresses and tieLinks use; never left in the memo
const LINK_G = new RegExp(MD_LINK.source, 'g')
// Caselaw Access Project pages, by address key: for each authority a checker confirmed (verdict
// verified after a check of its own), the page of each U.S. Reports cite of its own.
const CAP_US = /^https:\/\/static\.case\.law\/us\/([1-9]\d{0,2})\/html\/(\d{4})-01\.html$/
const capHeld = new Map()
const capUrlOf = new Map() // authority -> its first Caselaw Access Project page
for (const t of tagged) {
  if (!t.v || t.v.verdict !== 'verified' || t.v.examined === false) continue
  for (const k of citeKeys(ownCite(t.citation))) {
    const m = k.match(/^(\d+) us (\d+)$/)
    if (!m || Number(m[2]) > 9999) continue
    const url = `https://static.case.law/us/${Number(m[1])}/html/${String(Number(m[2])).padStart(4, '0')}-01.html`
    const key = addrKey(url)
    if (!capHeld.has(key)) capHeld.set(key, [])
    capHeld.get(key).push(t)
    if (!capUrlOf.has(t)) capUrlOf.set(t, url)
  }
}
const capAddress = (u) => { const m = String(u).match(/^([A-Za-z]+:\/\/[^/?#]+)(.*)$/); return !!m && CAP_US.test(m[1].toLowerCase() + m[2]) }
// The run's entry for an address: { url, key, how } (how: its tier, or 'cap'), or null.
const heldAddress = (u) => {
  const w = webAddress(u)
  if (!w) return null
  const k = addrKey(w)
  if (held.has(k)) return { url: w, key: k, how: held.get(k).tier }
  if (capHeld.has(k) && capAddress(w)) return { url: w, key: k, how: 'cap' }
  return null
}
// Bare addresses in text: a scheme with //, a leading www. (not after a dot, slash or letter), or a
// mailto:, javascript:, data:, file:, tel: or sms: address, ending at a table-cell pipe. Autolinks:
// <scheme:...> and <email>. A reference definition's destination may stand on the line after its
// label, and its title on the line after that. An HTML tag's quoted attribute values may hold '>'.
const ADDR_SRC = String.raw`(^|[^A-Za-z0-9+.\-/@\\])((?:[A-Za-z][A-Za-z0-9+.\-]{0,31}:\/\/|www\.)[^\s<>"\x60|\]-]+|(?:mailto|javascript|vbscript|data|file|tel|sms):[^\s<>"\x60|\]-]+)`
const AUTOLINK_G = /<([A-Za-z][A-Za-z0-9+.-]{1,31}:[^<>\s]*)>|<([A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+)>/g
const REF_DEF_G = /^( {0,3})\[(?!\^)((?:\\.|[^\\\]\n])+)\]:[ \t]*(?:\n[ \t]*)?(<(?:\\.|[^\\<>\n])*>|\S+)((?:[ \t]+|[ \t]*\n[ \t]*)(?:"[^"\n]*"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*$/gm
const HTML_TAG_G = /<[A-Za-z][A-Za-z0-9:-]*\s(?:"[^"]*"|'[^']*'|[^<>"'])*>|<[A-Za-z][A-Za-z0-9:-]*\s[^<>]*>/g
// A reference-style link's use: [words][label], [words][] or [words] (a shortcut), not a footnote
// marker, not an inline link and not a definition. Judged only when the label has a definition.
const REF_USE_G = /(!?)\[(?!\^)((?:\\.|[^\\[\]\n]|\n(?![ \t]*\n)|\[(?:\\.|[^\\[\]\n])*\])*)\](?:\[((?:\\.|[^\\[\]\n])*)\])?(?![(:[])/g
const refLabel = (l) => decodeMd(String(l || '')).trim().replace(/\s+/g, ' ').toLowerCase()
// A tag's name, and the value of one of its attributes.
const tagName = (tag) => (tag.match(/^<([A-Za-z][A-Za-z0-9:-]*)/) || [])[1].toLowerCase()
const attrOf = (tag, name) => { const m = tag.match(new RegExp(`\\s${name}\\s*=\\s*(?:"([^"]*)"|'([^']*)'|([^\\s"'=<>\`]+))`, 'i')); return m ? decodeMd(m[1] !== undefined ? m[1] : m[2] !== undefined ? m[2] : m[3]) : '' }
// The destinations of a tag's address attributes, each as destKind reads it.
const tagDests = (tag) => {
  const out = []
  tag.replace(URL_ATTR_G, (m0, pre, whole, dq, sq, uq) => {
    const v = decodeMd(dq !== undefined ? dq : sq !== undefined ? sq : uq).trim()
    for (const p of (/srcset/i.test(pre) ? v.split(',').map((x) => x.trim().split(/\s+/)[0]).filter(Boolean) : [v])) out.push(destKind(p))
    return m0
  })
  return out
}
const URL_ATTR_G = /(\s(?:href|src|srcset|action|formaction|poster|cite|background|longdesc|data|xlink:href|ping|manifest|codebase|lowsrc|dynsrc|icon|usemap)\s*=\s*)("([^"]*)"|'([^']*)'|([^\s"'=<>`]+))/gi
// A label that is itself an address.
const ADDRESS_LABEL = (label) => { const s = delinkText(label).replace(/[*_<>]/g, '').trim(); return !/\s/.test(s) && (/^(?:[a-z][a-z0-9+.-]*:\S+|\/\/\S+|www\.\S+)$/i.test(s) || /^(?:[a-z0-9-]+\.)+[a-z]{2,63}(?:\/\S*)?$/i.test(s)) }
// Text with every address in it taken out, for what code writes into the block and the result: a
// link becomes its words (an image its alt text), a reference-style link its words, an HTML tag
// goes (an img leaves its alt text), an autolink or bare address goes, and the punctuation left is
// tidied.
const noAddr = (s) => delinkText(String(s || ''))
  .replace(/<\/?[A-Za-z][A-Za-z0-9:-]*(?:\s(?:"[^"]*"|'[^']*'|[^<>"'])*)?\/?>/g, (tag) => (/^<img\s/i.test(tag) ? attrOf(tag, 'alt') : ''))
  .replace(/\[(?!\^)((?:\\.|[^\\[\]\n])*)\]\[(?:\\.|[^\\[\]\n])*\]/g, '$1')
  .replace(AUTOLINK_G, '')
  .replace(new RegExp(ADDR_SRC, 'gi'), '$1')
  .replace(PUA, '')
  .replace(/\(\s*\)/g, '')
  .replace(/\s+([,.;:)])/g, '$1')
  .replace(/(?:,\s*)+(?=[,.;)]|$)/g, '')
  .replace(/\s{2,}/g, ' ')
  .trim()
const escapedAt = (s, i) => { let n = 0; for (let k = i - 1; k >= 0 && s[k] === '\\'; k--) n++; return n % 2 === 1 }
const onHeading = (s, i) => { const ls = s.lastIndexOf('\n', i - 1) + 1; return /^ {0,3}#{1,6}(?:[ \t]|$)/.test(s.slice(ls, ls + 12)) }
// Code regions (see above): [start, end) pairs.
const codeRanges = (text) => {
  const out = []
  let pos = 0
  let open = null
  for (const line of text.split('\n')) {
    const end = pos + line.length
    if (!open) {
      const m = line.match(/^ {0,3}(`{3,}|~{3,})(.*)$/)
      if (m && !(m[1][0] === '`' && m[2].includes('`'))) open = { ch: m[1][0], n: m[1].length, start: pos }
    } else {
      const m = line.match(/^ {0,3}(`{3,}|~{3,})[ \t]*$/)
      if (m && m[1][0] === open.ch && m[1].length >= open.n) { out.push([open.start, end]); open = null }
    }
    pos = end + 1
  }
  const inFence = (i) => out.some(([a, b]) => i >= a && i < b)
  const runs = [...text.matchAll(/`+/g)].map((m) => ({ i: m.index, n: m[0].length })).filter((r) => !inFence(r.i))
  for (let a = 0; a < runs.length; a++) {
    let { i, n } = runs[a]
    if (escapedAt(text, i)) { i++; n-- } // an escaped backtick is text; the rest of its run may open a span
    if (!n) continue
    const nl = text.indexOf('\n', i)
    const le = nl < 0 ? text.length : nl
    let b = a + 1
    while (b < runs.length && runs[b].i < le && runs[b].n !== n) b++
    if (b < runs.length && runs[b].i < le) { out.push([i, runs[b].i + n]); a = b }
  }
  return out.sort((x, y) => x[0] - y[0])
}
// Run fn over each piece of text outside code; join the text and the lists fn returns.
const outsideCode = (text, fn) => {
  const acc = { text: '', removed: [], tied: [], untied: [], relative: [] }
  let at = 0
  const take = (seg) => { const r = fn(seg); acc.text += r.text; for (const k of ['removed', 'tied', 'untied', 'relative']) acc[k].push(...(r[k] || [])) }
  for (const [a, b] of codeRanges(text)) { if (a < at) continue; take(text.slice(at, a)); acc.text += text.slice(a, b); at = b }
  take(text.slice(at))
  return acc
}
// The words before a removed address, for the list: footnote markers and Markdown marks taken out,
// at most 40 characters, starting at a word.
const cleanBefore = (s) => {
  const c = String(s).replace(/\[\^[^\]]*\]/g, '').replace(/-{3,}|#{1,6}|\|/g, ' ').replace(/[*_`[\]<>]/g, '').replace(/\s+/g, ' ').trim()
  if (c.length <= 40) return c
  const t = c.slice(-40)
  return /\S/.test(c[c.length - 41]) && /^\S/.test(t) ? t.replace(/^\S*\s*/, '') : t.trim()
}
// Step 1, on one piece of text outside code: returns its new text and the addresses taken out.
// Marks (private-use characters) stand in for what is set aside and for each removal while the
// piece is worked on: links innermost first, so a link inside a kept link's words is checked too;
// then everything set aside is restored, and only then are the removals listed and their marks
// stripped, so no mark can be left behind and every removal is listed, at any depth.
const scrubAddresses = (seg) => {
  const aside = [] // { md, words } by mark number
  const out = [] // { url } by mark number
  const setAside = (md, words) => { aside.push({ md, words }); return `\uE000${aside.length - 1}\uE001` }
  // A removal: url, and rel (a relative destination, reduced to words and counted apart, never
  // listed as an address) and a (an <a> tag, whose closing </a> goes too).
  const markOut = (url, how) => { out.push({ url, ...(how || {}) }); return `\uE002${out.length - 1}\uE003` }
  const wordsOf = (s) => s.replace(/\uE000(\d+)\uE001/g, (m, i) => wordsOf(aside[i] ? aside[i].words : ''))
  // An address hidden by a character reference or an escape ("&#104;ttps://", "https\://") is
  // decoded where it stands, so the steps below see it.
  const ADDR_1 = new RegExp(ADDR_SRC, 'i')
  let s = String(seg).replace(PUA, '').replace(/[^\s<>]+/g, (tok) => {
    if (!/[&\\]/.test(tok)) return tok
    const dec = decodeMd(tok)
    const was = (tok.match(ADDR_1) || [])[2]
    const is = (dec.match(ADDR_1) || [])[2]
    return is && is !== was ? dec : tok
  })
  // Autolinks, HTML tags and bare addresses, in that order (also run on a kept link's words). A tag
  // with an unheld or relative address in it goes whole, so nothing clickable is left (1.6.44
  // review): an img leaves its alt text, an <a> its words (its </a> is taken out below).
  const loose = (t) => t
    .replace(AUTOLINK_G, (m0, uri, email) => (uri && heldAddress(uri) ? setAside(m0, m0) : `${markOut(uri || email)}${REMOVED_WORDS}`))
    .replace(HTML_TAG_G, (tag) => {
      const ds = tagDests(tag)
      const bad = ds.find((k) => k.kind === 'address' && !heldAddress(k.url))
      const rel = ds.find((k) => k.kind === 'relative')
      if (!bad && !rel) return tag
      const name = tagName(tag)
      return `${markOut((bad || rel).d, { rel: !bad, a: name === 'a' })}${name === 'img' ? attrOf(tag, 'alt') : ''}`
    })
    .replace(new RegExp(ADDR_SRC, 'gi'), (m0, pre, u0) => {
      let u = u0
      let tail = ''
      // Trailing punctuation, quotation marks, emphasis marks and an unmatched ) belong to the sentence.
      while (u && (/[.,;:!?'"*_~\u201D\u2019]$/.test(u) || (u.endsWith(')') && (u.match(/\(/g) || []).length < (u.match(/\)/g) || []).length))) { tail = u.slice(-1) + tail; u = u.slice(0, -1) }
      if (!u || heldAddress(/^www\./i.test(u) ? `http://${u}` : u)) return m0
      return `${pre}${markOut(u)}${REMOVED_WORDS}${tail}`
    })
  // Reference definitions: each is a destination. A held one is kept (its title dropped); an
  // unheld or relative one goes, and the links that use it become their words (below).
  s = s.replace(REF_DEF_G, (m0, lead, label, rawDest) => {
    const k = destKind(rawDest)
    if (k.kind === 'anchor') return m0
    if (k.kind === 'relative') return markOut(k.d, { rel: true })
    const a = heldAddress(k.url)
    return a ? setAside(`${lead}[${label}]: ${rawDest.trim()}`, '') : markOut(k.d)
  })
  // Inline links and images, innermost first.
  for (let guard = 0; guard < 50; guard++) {
    let changed = false
    s = s.replace(LINK_G, (m0, bang, label, rawDest, offset, str) => {
      if (escapedAt(str, offset + bang.length)) return m0 // "\[x](y)" is text
      changed = true
      const k = destKind(rawDest)
      const heading = onHeading(str, offset)
      if (k.kind === 'relative') return `${label}${markOut(k.d, { rel: true })}`
      if (k.kind !== 'address') return heading ? label : setAside(`${bang}[${loose(label)}${loose(m0.slice(bang.length + 1 + label.length))}`, label)
      const a = heldAddress(k.url)
      if (!a) return `${label}${markOut(k.d)}`
      if (heading) return label // the app takes the memo's title from its first heading
      // Kept: no title, a label that is an address becomes the host, and a link inside the label
      // becomes its words (links do not nest).
      const lab = ADDRESS_LABEL(wordsOf(label)) ? hostOf(a.url) : loose(label.replace(/\uE000(\d+)\uE001/g, (m, i) => wordsOf(aside[i] ? aside[i].words : '')))
      const d0 = destOf(rawDest)
      return setAside(`${bang}[${lab}](${decodeMd(d0) === d0 && !/\s/.test(d0) ? rawDest.trim() : linkDest(k.d)})`, lab)
    })
    if (!changed) break
  }
  // Reference-style links whose definition goes (unheld or relative, anywhere in the memo) become
  // their words; an image, its alt text.
  s = s.replace(REF_USE_G, (m0, bang, words, lab, offset, str) => {
    if (escapedAt(str, offset + bang.length)) return m0
    const fate = REF_FATE.get(refLabel(lab ? lab : words))
    return fate === 'unheld' || fate === 'relative' ? words : m0
  })
  s = loose(s)
  for (let guard = 0; guard < 50 && /\uE000\d+\uE001/.test(s); guard++) s = s.replace(/\uE000(\d+)\uE001/g, (m, i) => (aside[i] ? aside[i].md : ''))
  // The </a> after each <a> tag taken out.
  out.forEach((o, n) => {
    if (!o.a) return
    const at = s.indexOf(`\uE002${n}\uE003`)
    const m = at < 0 ? null : /<\/a\s*>/i.exec(s.slice(at))
    if (m) s = s.slice(0, at + m.index) + s.slice(at + m.index + m[0].length)
  })
  const removed = []
  const relative = []
  const unmark = (t) => t.replace(/\uE002\d+\uE003/g, '').replace(PUA, '')
  for (const m of s.matchAll(/\uE002(\d+)\uE003/g)) {
    if (out[m[1]].rel) relative.push({ d: out[m[1]].url })
    else removed.push({ url: out[m[1]].url, before: cleanBefore(noAddr(unmark(s.slice(0, m.index)))) })
  }
  return { text: unmark(s), removed, relative }
}
// What each reference definition in the memo comes to, by label (the first definition of a label
// is the one that counts): 'held' (with its entry and destination), 'unheld', 'relative' or
// 'anchor'. Set before the check runs, from the whole memo outside code.
let REF_FATE = new Map()
const REF_HELD = new Map()
const readRefDefs = (parts) => {
  REF_FATE = new Map()
  REF_HELD.clear()
  for (const p of parts) outsideCode(p, (seg) => {
    for (const m of String(seg).matchAll(REF_DEF_G)) {
      const label = refLabel(m[2])
      if (REF_FATE.has(label)) continue
      const k = destKind(m[3])
      const a = k.kind === 'address' ? heldAddress(k.url) : null
      REF_FATE.set(label, a ? 'held' : k.kind === 'address' ? 'unheld' : k.kind)
      if (a) REF_HELD.set(label, { a, d: k.d })
    }
    return { text: seg }
  })
}
// Step 2. Which listed authorities words name: by a reporter cite, a volume-publication-page
// triple, a code section, a short form ("501 U.S. at 14": the authority in that volume whose
// first page is the nearest at or before the pin), a work's title, or a case's caption or party.
// A cite, a short form, a full caption or a title decides; a party name or title that several
// listed authorities share does not (1.6.44 review): 'Pines' is in both Fern v. Pines and Lark v.
// Pines, and two editions of one book share its title until the edition or year is given.
const authIdx = tagged.map((t, i) => ({ i, keys: new Set(srcKeys(t.citation)), names: nameKeys(t.citation), title: titleKey(t.citation), ed: editionOf(t.citation) }))
// How many distinct listed authorities (duplicates of one source counted once) give each key.
const sharedBy = (pick) => {
  const m = new Map()
  for (const a of authIdx) for (const n of pick(a)) {
    if (!m.has(n)) m.set(n, [])
    const l = m.get(n)
    if (!l.some((b) => sameAuthority(tagged[b].citation, tagged[a.i].citation))) l.push(a.i)
  }
  return (n) => (m.get(n) || []).length
}
const NAME_N = sharedBy((a) => a.names)
const TITLE_N = sharedBy((a) => (a.title ? [a.title] : []))
// Whether a text's edition and years fit a work: true, false, or null (the text gives neither).
const edFits = (a, text) => {
  const ed = ((String(text).match(/\b(\d+(?:st|nd|rd|th|d))\s+ed\b/i) || [])[1] || '').toLowerCase()
  const years = String(text).match(/\b(?:1[5-9]|20)\d\d\b/g) || []
  if (!ed && !years.length) return null
  if (ed && a.ed.ed && ed !== a.ed.ed) return false
  return !(years.length && a.ed.years.length && !years.some((y) => a.ed.years.includes(y)))
}
const SHORT_LOOSE = /\b(\d{1,3})\s+([A-Z][A-Za-z0-9.' ]{0,18}?)\s*,?\s+at\s+(\d{1,5})\b/g // "411 F.3d at 52" too
const shortAuth = (vol, rep, page) => {
  let best = null
  let bestF = -1
  for (const a of authIdx) for (const k of a.keys) {
    const m = k.match(/^(\d+) (\S+) (\d+)$/)
    if (m && m[1] === vol && m[2] === rep && Number(m[3]) <= page && Number(m[3]) > bestF) { best = a.i; bestF = Number(m[3]) }
  }
  return best
}
// The authorities words name: sure (a cite, short form, title or name no other listed authority
// shares; a shared title narrowed to one work by the edition or year in the words or in ext) and
// amb (a shared name, or a shared title the words do not narrow to one work).
const matchAuths = (words, ext) => {
  const sure = new Set()
  const amb = new Set()
  const w = delinkText(words || '').replace(PUA, '')
  if (!w.trim()) return { sure, amb }
  const ks = textKeys(w)
  const nw = ` ${norm(w)} `
  const shared = []
  for (const a of authIdx) {
    if (ks.some((k) => a.keys.has(k))) sure.add(a.i)
    if (a.title && nw.includes(` ${a.title} `)) { if (TITLE_N(a.title) > 1) shared.push(a); else sure.add(a.i) }
    for (const n of a.names) if (nw.includes(` ${n} `)) (NAME_N(n) > 1 ? amb : sure).add(a.i)
  }
  if (shared.length) {
    const fit = shared.filter((a) => edFits(a, `${w} ${ext || ''}`) === true)
    if (fit.length === 1) sure.add(fit[0].i)
    else for (const a of shared) amb.add(a.i)
  }
  for (const m of w.matchAll(SHORT_LOOSE)) { const b = shortAuth(m[1], m[2].toLowerCase().replace(/[^a-z0-9]/g, ''), Number(m[3])); if (b !== null) sure.add(b) }
  for (const i of sure) amb.delete(i)
  return { sure, amb }
}
// The address keys the run holds for each listed authority, the Caselaw Access Project page included.
const heldKeysOf = tagged.map((t) => {
  const ks = new Set(heldFor(t).map((e) => e.key))
  for (const [k, ts] of capHeld) if (ts.includes(t)) ks.add(k)
  return ks
})
// Sentence ends for the words around a link: a period, question or exclamation mark after a word of
// two or more lower-case letters, a digit or a closing parenthesis, then space and a capital.
const sentenceEnds = (s) => [...s.matchAll(/[.!?]["\u201D\u2019)\]*_]*\s+(?=[[*_\u201C"\u2018'(]*[A-Z])/g)]
  .filter((m) => /(?:[a-z]{2}|[)\d"\u201D\u2019])$/.test(s.slice(Math.max(0, m.index - 3), m.index)) && !/\b(?:al|ed|eds|cf|ch|no|op|pt|at|ct|cir)$/i.test(s.slice(Math.max(0, m.index - 4), m.index)))
  .map((m) => [m.index, m.index + m[0].length])
const ctxAfter = (str, end) => {
  let s = str.slice(end)
  const nl = s.indexOf('\n')
  if (nl >= 0) s = s.slice(0, nl)
  const cuts = [s.search(/[;|[]/), s.search(/[([]\s*(?:quoting|citing)\b/i)].filter((i) => i >= 0)
  const se = sentenceEnds(s)[0]
  if (se) cuts.push(se[0] + 1)
  return s.slice(0, Math.min(s.length, ...cuts))
}
const ctxBefore = (str, start) => {
  let s = str.slice(0, start)
  s = s.slice(s.lastIndexOf('\n') + 1)
  let from = Math.max(s.lastIndexOf(';'), s.lastIndexOf('|')) + 1
  const fd = s.match(/^\s*\[\^[^\]]*\]:\s*/)
  if (fd) from = Math.max(from, fd[0].length)
  for (const m of s.matchAll(/[([]\s*(?:quoting|citing)\s/gi)) from = Math.max(from, m.index + m[0].length)
  // A sentence end just before the link is seen with the link's first characters after it.
  const ses = sentenceEnds(s + str.slice(start, start + 12)).filter(([a]) => a < s.length)
  if (ses.length) from = Math.max(from, Math.min(s.length, ses[ses.length - 1][1]))
  return s.slice(from)
}
// How one kept address stands: tied to authorities, 'other' (its words name a listed source the
// run does not hold it for: it holds it for another source, or only because the question gave it),
// or untied (its words name no listed authority, or name several and the address is held for one
// of them, or the run holds it for no source). The words are read in order: the link's own words,
// then the citation after it, then the words before it; the first that surely names an authority
// decides, and words that name several leave only those for the later ones to choose among.
const tieAddress = (key, label, after, before, how) => {
  const heldAuths = new Set(authIdx.filter((a) => heldKeysOf[a.i].has(key)).map((a) => a.i))
  let ctx = null
  let amb = null
  for (const [t, ext] of [[label, after], [after, ''], [before, '']]) {
    const m = matchAuths(t, ext)
    if (m.sure.size) {
      const both = amb ? [...m.sure].filter((i) => amb.has(i)) : [...m.sure]
      if (both.length) { ctx = new Set(both); break }
    } else if (m.amb.size && !amb) amb = m.amb
  }
  const sure = !!ctx
  ctx = ctx || amb || new Set()
  const tie = [...ctx].filter((i) => heldAuths.has(i))
  if (tie.length) return sure ? { tie } : { untied: true }
  const entries = heldList.filter((e) => e.key === key && e.citation)
  const heldForSome = entries.length > 0 || heldAuths.size > 0
  if (ctx.size) return heldForSome || how === 'question' ? { other: true } : { untied: true }
  const ks = [label, after, before].map((x) => textKeys(delinkText(x || '').replace(PUA, ''))).find((x) => x.length) || []
  if (ks.length && heldForSome) {
    const own = new Set([...entries.flatMap((e) => srcKeys(e.citation)), ...[...heldAuths].flatMap((i) => [...authIdx[i].keys])])
    if (!ks.some((k) => own.has(k))) return { other: true }
  }
  return { untied: true }
}
const tieLinks = (seg) => {
  const removed = [], tied = [], untied = []
  const aside = [] // { md, words } of each kept link, by mark number
  const words = (t) => delinkText(t.replace(/\uE000(\d+)\uE001/g, (m, i) => (aside[i] ? aside[i].words : ''))).replace(PUA, '')
  const record = (a, d, url, said, beforeText) => {
    if (d.other) { removed.push({ url, words: oneLine(noAddr(said), 80) || cleanBefore(noAddr(beforeText)), reason: 'other-source' }); return false }
    if (d.tie) tied.push({ key: a.key, how: a.how, auths: d.tie })
    else untied.push({ url: a.url, how: a.how, words: oneLine(noAddr(said), 80) || cleanBefore(noAddr(beforeText)) })
    return true
  }
  const keep = (md, w) => { aside.push({ md, words: w }); return `\uE000${aside.length - 1}\uE001` }
  // An image is not a link to its source: kept as written and not counted (1.6.44 review).
  let s = seg.replace(LINK_G, (m0, bang, label, rawDest, offset, str) => {
    if (escapedAt(str, offset + bang.length)) return m0
    const k = destKind(rawDest)
    const a = k.kind === 'address' ? heldAddress(k.url) : null
    if (!a) return m0
    if (bang) return keep(m0, delinkText(label))
    const before = ctxBefore(str, offset)
    if (!record(a, tieAddress(a.key, label, ctxAfter(str, offset + m0.length), before, a.how), k.d, delinkText(label), before)) return label
    return keep(m0, delinkText(label))
  })
  // An HTML <a> element with a held href is judged by its words, as a link is; any other tag with a
  // held address in it (an img) is kept and not counted.
  s = s.replace(/(<a\s(?:"[^"]*"|'[^']*'|[^<>"'])*>)([^]*?)<\/a\s*>/gi, (m0, open, inner, offset, str) => {
    const k = tagDests(open).find((x) => x.kind === 'address')
    const a = k ? heldAddress(k.url) : null
    if (!a) return m0
    const w = words(inner)
    const before = words(ctxBefore(str, offset))
    if (!record(a, tieAddress(a.key, w, words(ctxAfter(str, offset + m0.length)), before, a.how), k.d, w, before)) return inner
    return keep(m0, w)
  })
  s = s.replace(HTML_TAG_G, (tag) => (tagDests(tag).some((k) => k.kind === 'address' && heldAddress(k.url)) ? keep(tag, '') : tag))
  // A reference-style link is judged by the words a reader clicks and the citation around them, not
  // by its definition line, which is set aside (1.6.44 review).
  s = s.replace(REF_DEF_G, (m0) => keep(m0, ''))
  s = s.replace(REF_USE_G, (m0, bang, wmd, lab, offset, str) => {
    if (escapedAt(str, offset + bang.length)) return m0
    const r = REF_HELD.get(refLabel(lab ? lab : wmd))
    if (!r) return m0
    const w = words(wmd)
    if (bang) return keep(m0, w)
    const before = words(ctxBefore(str, offset))
    if (!record(r.a, tieAddress(r.a.key, w, words(ctxAfter(str, offset + m0.length)), before, r.a.how), r.d, w, before)) return wmd
    return keep(m0, w)
  })
  // A kept link stands as a mark while autolinks and bare addresses (all held, after step 1) are
  // tied; a kept autolink becomes a mark too, so the bare-address pass does not record it again.
  const loose = (t) => t.replace(AUTOLINK_G, (m0, uri, email, offset, str) => {
    const a = uri ? heldAddress(uri) : null
    if (!a) return m0
    const before = words(ctxBefore(str, offset))
    return record(a, tieAddress(a.key, '', words(ctxAfter(str, offset + m0.length)), before, a.how), uri, '', before) ? keep(m0, '') : REMOVED_WORDS
  }).replace(new RegExp(ADDR_SRC, 'gi'), (m0, pre, u0, offset, str) => {
    let u = u0
    let tail = ''
    while (u && (/[.,;:!?'"*_~\u201D\u2019]$/.test(u) || (u.endsWith(')') && (u.match(/\(/g) || []).length < (u.match(/\)/g) || []).length))) { tail = u.slice(-1) + tail; u = u.slice(0, -1) }
    const a = u ? heldAddress(/^www\./i.test(u) ? `http://${u}` : u) : null
    if (!a) return m0
    const at = offset + pre.length
    const before = words(ctxBefore(str, at))
    return record(a, tieAddress(a.key, '', words(ctxAfter(str, at + u.length)), before, a.how), u, '', before) ? m0 : `${pre}${REMOVED_WORDS}${tail}`
  })
  s = loose(s)
  for (let guard = 0; guard < 50 && /\uE000\d+\uE001/.test(s); guard++) s = s.replace(/\uE000(\d+)\uE001/g, (m, i) => (aside[i] ? aside[i].md : ''))
  return { text: s.replace(PUA, ''), removed, tied, untied }
}
// The memo's own text is read in two parts, its body and from a Table of Authorities heading
// (a Markdown heading or a line in bold) on; then the Table of Authorities, Limits and the notice.
const memoText = memo.replace(/\s+$/, '')
const TOA_HEAD = /^[ \t]*(?:#{1,6}[ \t]*)?(?:\*\*|__)?[ \t]*Table of Authorities\b/im
const toaAt = memoText.search(TOA_HEAD)
const linkParts = [toaAt >= 0 ? memoText.slice(0, toaAt) : memoText, toaAt >= 0 ? memoText.slice(toaAt) : '', String(final.tableOfAuthorities || '').trim(), String(final.limits || '').trim(), unappliedNotice]
const linksRemoved = [] // step 1: unheld addresses
const linksOther = [] // step 2: held for a different source
const linksUntied = [] // step 2: kept, tied to no listed authority
const linksRelative = [] // step 1: relative destinations, reduced to their words
let linksTied = [] // step 2: in the memo's body only
const keptHow = new Set()
readRefDefs(linkParts)
linkParts.forEach((part, i) => {
  let cur = part
  let last = { tied: [], untied: [] }
  for (let pass = 0; pass < 5; pass++) { // until nothing changes, so a second run of the check is a no-op
    const a = outsideCode(cur, scrubAddresses)
    const b = outsideCode(a.text, tieLinks)
    linksRemoved.push(...a.removed)
    linksRelative.push(...a.relative)
    linksOther.push(...b.removed)
    last = b
    if (b.text === cur) break
    cur = b.text
  }
  linkParts[i] = cur
  linksUntied.push(...last.untied)
  for (const x of [...last.tied, ...last.untied]) keptHow.add(x.how)
  if (i === 0) linksTied = last.tied
})
// Count. The authorities are `tagged` (the cited authorities and the gap-fill finds), less any
// the finished memo's body no longer names, one entry per source.
const bodyPlain = delinkText(linkParts[0])
const bodyKeys = new Set(textKeys(bodyPlain))
const bodyNorm = ` ${norm(bodyPlain)} `
const bodyShortAuths = new Set([...bodyPlain.matchAll(SHORT_LOOSE)].map((m) => shortAuth(m[1], m[2].toLowerCase().replace(/[^a-z0-9]/g, ''), Number(m[3]))).filter((x) => x !== null))
// A case named by its full caption alone ("Fern v. Pines", "In re Quill") counts, when no other
// listed authority shares that caption (1.6.44 review). A title several listed works share counts
// for a work only where the text gives its edition or year after the title, or its author before.
const named = (t, i) => {
  const ks = srcKeys(t.citation)
  if (ks.some((k) => bodyKeys.has(k)) || bodyShortAuths.has(i)) return true
  const cap = authIdx[i].names[0] || ''
  if (/\sv\s|^(?:in re|ex parte|in the matter of|matter of)\s/.test(cap) && NAME_N(cap) === 1 && bodyNorm.includes(` ${cap} `)) return true
  if (ks.length) return false
  const tk = titleKey(t.citation)
  if (tk && bodyNorm.includes(` ${tk} `)) {
    if (TITLE_N(tk) <= 1) return true
    const au = authorOf(t.citation)
    for (let at = bodyNorm.indexOf(` ${tk} `); at >= 0; at = bodyNorm.indexOf(` ${tk} `, at + 1)) {
      const fit = edFits(authIdx[i], bodyNorm.slice(at + tk.length + 1, at + tk.length + 31))
      if (fit === true || (fit === null && au && bodyNorm.slice(Math.max(0, at - 60), at + 1).includes(` ${au} `))) return true
    }
    return false
  }
  const lead = norm(ownCite(t.citation).split(',')[0])
  return lead.includes(' ') && bodyNorm.includes(` ${lead} `)
}
const linkAuthorities = []
tagged.forEach((t, i) => { if (named(t, i) && !linkAuthorities.some((x) => sameAuthority(x.citation, t.citation))) linkAuthorities.push(t) })
// Citations in the body that match no listed authority: reporter cites (parallel cites of one
// case taken together) none of whose cites is a listed authority's own, and short forms in a
// volume no listed authority or full cite in the body is in.
const listedKeys = new Set(tagged.flatMap((t) => srcKeys(t.citation)))
const SHORT_STRICT = new RegExp(CITE_TRIPLE.source.replace(String.raw`\s+(?:\([^)]{1,20}\)\s+)?(\d{1,5})\b`, String.raw`\s*,?\s+at\s+(\d{1,5})\b`), 'g')
const unlisted = new Set()
{
  const clusters = []
  let cur = null
  let prevEnd = -1
  for (const m of bodyPlain.matchAll(CITE_TRIPLE)) {
    const k = `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')} ${m[3]}`
    if (cur && /^,\s*(?:\d{1,5}(?:[-\u2013]\d{1,5})?,\s*)?$/.test(bodyPlain.slice(prevEnd, m.index))) cur.push(k)
    else { cur = [k]; clusters.push(cur) }
    prevEnd = m.index + m[0].length
  }
  for (const c of clusters) if (!c.some((k) => listedKeys.has(k))) unlisted.add(c[0])
  const vols = new Set([...listedKeys, ...clusters.flat()].map((k) => k.split(' ').slice(0, 2).join(' ')))
  for (const m of bodyPlain.matchAll(SHORT_STRICT)) { const v = `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')}`; if (!vols.has(v)) unlisted.add(`${v} at`) }
  // Journal cites (1.6.44 review): volume, a journal name with "L.", "Rev.", "J.", "Q.", "Law",
  // "Journal" or "Review" in it, and first page; not a reporter cite.
  const JOURNAL_G = /\b(\d{1,4})\s+((?:[A-Z][A-Za-z.'&-]*|&|of|on|the|and)(?:\s+(?:[A-Z][A-Za-z.'&-]*|&|of|on|the|and)){0,8}?)\s+(\d{1,5})\b/g
  const isJournal = (name) => /(?:^|\s)(?:L\.|Rev\.|J\.|Q\.|Law|Journal|Review)(?=\s|$)/.test(name)
  const jKey = (m) => `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')} ${m[3]}`
  const listedJ = new Set(tagged.flatMap((t) => [...ownCite(t.citation).matchAll(JOURNAL_G)].filter((m) => isJournal(m[2])).map(jKey)))
  const reporters = [...bodyPlain.matchAll(CITE_TRIPLE)].map((m) => [m.index, m.index + m[0].length])
  for (const m of bodyPlain.matchAll(JOURNAL_G)) {
    if (!isJournal(m[2]) || reporters.some(([a, b]) => m.index < b && m.index + m[0].length > a)) continue
    const k = jKey(m)
    if (!listedJ.has(k) && !listedKeys.has(k)) unlisted.add(k)
  }
}
const nUnlisted = unlisted.size
const localPath = (u) => /^(?:\/|~\/|file:|[A-Za-z]:[\\/])/.test(String(u || '').trim())
const linkRows = linkAuthorities.map((t) => {
  const hs = heldFor(t)
  const linked = linksTied.some((l) => l.auths.some((i) => tagged[i] === t || sameAuthority(tagged[i].citation, t.citation)))
  if (linked) return { t, linked: true }
  const citation = noAddr(oneLine(delinkText(t.citation), 300))
  if (hs.length) return { t, linked: false, citation, reason: 'not-used', url: hs.sort((a, b) => TIER_RANK[b.tier] - TIER_RANK[a.tier])[0].url }
  // A confirmed U.S. Reports cite: the run holds its Caselaw Access Project page (1.6.44 review).
  if (capUrlOf.has(t)) return { t, linked: false, citation, reason: 'not-used', url: capUrlOf.get(t), cap: true }
  const known = [...surveyed, ...pool, ...readFindings, ...gapFindings].filter((c) => c && c.citation && sameAuthority(c.citation, t.citation))
  if (known.some((c) => localPath(c.url)) || localPath(t.url)) return { t, linked: false, citation, reason: 'local-file', url: '' }
  if (known.some((c) => c.zoteroKey)) return { t, linked: false, citation, reason: 'zotero-only', url: '' }
  return { t, linked: false, citation, reason: 'no-address', url: '' }
})
const nCited = linkRows.length
const nLinked = linkRows.filter((r) => r.linked).length
const unlinkedRows = linkRows.filter((r) => !r.linked)
const REASON_WORDS = {
  'no-address': () => 'the run holds no address for it.',
  'zotero-only': () => "known from the Zotero library's record only, which gives no address.",
  'local-file': () => 'a local file.',
  'not-used': (r) => (r.cap
    ? `not linked in the text; a checker of this run confirmed its U.S. Reports citation, whose Caselaw Access Project page is [${hostOf(r.url)}](${linkDest(r.url)}).`
    : `not linked in the text; the run's address for it is [${hostOf(r.url)}](${linkDest(r.url)}).`),
}
// Text from the memo or an agent, as the block writes it: no address or link form (noAddr), and
// its brackets and angle brackets escaped, so no reference definition in the memo can make a
// bracketed word in it a link.
const blockText = (s) => noAddr(s).replace(/([[\]<>])/g, '\\$1')
const codeOf = (u) => { const s = String(u).replace(/[\s\u0000-\u001f\u007f]+/g, '').slice(0, 300); const run = Math.max(0, ...(s.match(/`+/g) || []).map((x) => x.length)); const f = '`'.repeat(run + 1); return run ? `${f} ${s} ${f}` : `${f}${s}${f}` }
const vouch = `Each link's address was reported by an agent of this run that searched for, looked up or opened the source${keptHow.has('cap') ? ", or is the Caselaw Access Project page of a U.S. Reports citation a checker of this run confirmed" : ''}${keptHow.has('question') ? ', or was given in the question' : ''}`
// What the check does not establish; in every form of the block.
const LINK_CAVEAT = 'The check ties each link to an address the run holds for the source its words name; it does not establish that the page at that address is the right one for the source, or that the address still answers.'
const linkBlock = (() => {
  const K = linksRemoved.length
  const J = linksOther.length
  const U = linksUntied.length
  const M = nUnlisted
  const R = linksRelative.length
  const one = (n, a, b) => (n === 1 ? a : b)
  const unheldPart = K ? `${K} ${one(K, 'link was', 'links were')} taken out of the memo because ${one(K, 'its address is not one', 'their addresses are not ones')} this run holds. ${one(K, 'It', 'They')} may be right; nothing in the run's record vouches for ${one(K, 'it', 'them')}:\n${linksRemoved.map((r) => `- ${codeOf(r.url)}${r.before ? ` (after: ${blockText(r.before)})` : ''}`).join('\n')}` : ''
  const otherPart = J ? `${J} ${one(J, 'link was', 'links were')} taken out of the memo because ${one(J, 'its words name', 'their words name')} an authority listed for this run and the run does not hold ${one(J, 'its address', 'their addresses')} for that authority: it holds ${one(J, 'it', 'them')} for a different source, or only because the question gave ${one(J, 'it', 'them')}:\n${linksOther.map((r) => `- ${codeOf(r.url)}${r.words ? ` (on: ${blockText(r.words)})` : ''}`).join('\n')}` : ''
  const untiedPart = U ? `${U} ${one(U, 'link was', 'links were')} kept that the check could not tie to a listed source: ${one(U, 'its words name', 'their words name')} no authority listed for this run, or could name more than one, or the run holds ${one(U, 'its address', 'their addresses')} for no source. ${one(U, 'It is', 'They are')} not counted as linking any authority:\n${linksUntied.map((r) => `- ${codeOf(r.url)}${r.words ? ` (on: ${blockText(r.words)})` : ''}`).join('\n')}` : ''
  const relativePart = R ? `${R} ${one(R, 'link was', 'links were')} reduced to ${one(R, 'its', 'their')} words because ${one(R, 'its destination is a relative path', 'their destinations are relative paths')}, which a published memo has no base address to resolve against. ${one(R, 'It is', 'They are')} not in the lists above.` : ''
  const unlistedWords = M ? `${M} ${one(M, 'citation', 'citations')} in the text ${one(M, 'matches', 'match')} no authority listed for this run's cite-check, so ${one(M, 'it is', 'they are')} not in that count and ${one(M, 'was', 'were')} not checked for a link.` : ''
  if (!nCited && !K && !J && !U && !M && !R) return ''
  if (nCited && nLinked === nCited && !K && !J && !U && !M && !R) {
    return `**Links to sources.** ${nCited === 1 ? 'The one authority this memo cites is' : `All ${nCited} authorities this memo cites are`} linked in its text. ${vouch}; a script compared every address in the memo with those and found none that the run does not hold. ${LINK_CAVEAT}`
  }
  const count = nCited ? `Of the ${nCited} ${one(nCited, 'authority', 'authorities')} this memo cites, ${nLinked} ${one(nLinked, 'is', 'are')} linked in its text.` : (M ? 'This memo cites no authority listed for this run\'s cite-check.' : '')
  const head = `**Links to sources.** ${[count, unlistedWords, nCited ? `${vouch}.` : '', LINK_CAVEAT].filter(Boolean).join(' ')}${unlinkedRows.length ? ` Not linked:\n${unlinkedRows.map((r) => `- ${blockText(r.citation)}: ${REASON_WORDS[r.reason](r)}`).join('\n')}` : ''}`
  return [head, otherPart, unheldPart, untiedPart, relativePart].filter(Boolean).join('\n\n')
})()
// The final guard (1.6.44 review): the assembled block is run through the same scan as the memo.
// Its own links are addresses the run holds and pass unchanged; anything else that scan would take
// out is taken out here, and logged.
const blockGuard = (() => {
  if (!linkBlock) return { text: '', n: 0 }
  const g = outsideCode(linkBlock, scrubAddresses)
  return { text: g.text, n: g.removed.length + g.relative.length + (g.text === linkBlock ? 0 : 1) }
})()
if (blockGuard.n) log(`Links block: the final guard changed the block (${blockGuard.n}); the scan's version is published.`)
if (linksRemoved.length) coverageGaps.push(`${linksRemoved.length} link${linksRemoved.length === 1 ? '' : 's'} in the memo had an address this run does not hold and ${linksRemoved.length === 1 ? 'was' : 'were'} taken out — listed at the end of its Limits section`)
if (linksOther.length) coverageGaps.push(`${linksOther.length} link${linksOther.length === 1 ? '' : 's'} in the memo had an address this run holds for a different source than the one ${linksOther.length === 1 ? 'its words name, and was' : 'their words name, and were'} taken out — listed at the end of its Limits section`)
if (nUnlisted) coverageGaps.push(`${nUnlisted} citation${nUnlisted === 1 ? '' : 's'} in the memo's text ${nUnlisted === 1 ? 'matches' : 'match'} no authority listed for the cite-check — not checked, and not counted in the links block`)
log(`Links: ${nLinked} of ${nCited} cited authorities linked${linksRemoved.length ? `; ${linksRemoved.length} unheld address${linksRemoved.length === 1 ? '' : 'es'} taken out` : ''}${linksOther.length ? `; ${linksOther.length} held for another source taken out` : ''}${linksUntied.length ? `; ${linksUntied.length} kept untied` : ''}${nUnlisted ? `; ${nUnlisted} unlisted citation${nUnlisted === 1 ? '' : 's'}` : ''}${linksRelative.length ? `; ${linksRelative.length} relative link${linksRelative.length === 1 ? '' : 's'} reduced to words` : ''}.`)
memo = [linkParts[0] + linkParts[1], ...linkParts.slice(2), blockGuard.text].filter(Boolean).join('\n\n') + '\n'
// No mark character can be published: whatever made one, it is taken out here and logged.
const leakedMarks = (memo.match(PUA) || []).length
if (leakedMarks) { memo = memo.replace(PUA, ''); log(`Links: ${leakedMarks} internal mark character${leakedMarks === 1 ? '' : 's'} removed from the memo.`) }

// Footnotes in order (first live run, 2026-11-30: the memo's notes ran 0, 41, 18, 9, 13, ..., with
// 3a-3e and 4b-4c beside them, because the Draft labels notes by finding and later passes add
// more). Done here in code, after every pass that edits the memo: markers are numbered 1, 2, 3 by
// first appearance, the definitions are put in that order where the first one stood, and a
// cross-reference in the memo's own words ("see note 42") follows its note. A note that begins
// "Id." points at the note before it, so when the reordering puts a different note there it is
// rewritten as "Supra note N" for the note it meant.
function renumberFootnotes(text) {
  const DEF = /^\[\^([^\]\s]+)\]:[ \t]?/
  const lines = text.split('\n')
  const keep = []
  const defs = new Map()
  const order = []
  let firstAt = -1
  for (let i = 0; i < lines.length; i++) {
    const m = lines[i].match(DEF)
    if (!m) { keep.push(lines[i]); continue }
    if (defs.has(m[1])) return { text, renumbered: 0 } // two notes with one label: leave it alone
    const block = [lines[i]]
    while (i + 1 < lines.length && /^(?: {2,}|\t)\S/.test(lines[i + 1])) block.push(lines[++i])
    if (firstAt < 0) firstAt = keep.length
    defs.set(m[1], block.join('\n'))
    order.push(m[1])
    if (i + 1 < lines.length && lines[i + 1].trim() === '') i++
  }
  if (!defs.size) return { text, renumbered: 0 }
  const REF = /\[\^([^\]\s]+)\](?!:)/g
  const seen = []
  for (const m of keep.join('\n').matchAll(REF)) if (defs.has(m[1]) && !seen.includes(m[1])) seen.push(m[1])
  const finalOrder = [...seen, ...order.filter((l) => !seen.includes(l))]
  const num = new Map(finalOrder.map((l, i) => [l, String(i + 1)]))
  const remap = (t) => t
    .replace(REF, (m, l) => (num.has(l) ? `[^${num.get(l)}]` : m))
    .replace(/\b(notes?)[ \u00a0](\d+[a-z]?)\b/g, (m, w, l) => (num.has(l) ? `${w} ${num.get(l)}` : m))
  const body = remap(keep.slice(0, firstAt).join('\n')).replace(/\s+$/, '')
  const rest = remap(keep.slice(firstAt).join('\n')).replace(/^\s+/, '')
  const bodyOf = (l) => defs.get(l).replace(DEF, '')
  const ID = /^(\*?)(?:see )?id\.(\*?)/i
  const isId = (l) => ID.test(bodyOf(l))
  const antecedent = (list, l) => { for (let i = list.indexOf(l) - 1; i >= 0; i--) if (!isId(list[i])) return list[i]; return null }
  const noteText = (l) => {
    const t = remap(bodyOf(l))
    if (!isId(l)) return t
    const was = antecedent(order, l)
    if (!was || was === antecedent(finalOrder, l)) return t
    const dir = Number(num.get(was)) < Number(num.get(l)) ? 'Supra' : 'Infra'
    return t.replace(ID, `*${dir}* note ${num.get(was)}`).replace(/^(\*(?:Supra|Infra)\* note \d+) at /, '$1, at ')
  }
  const block = finalOrder.map((l) => `[^${num.get(l)}]: ${noteText(l)}`).join('\n\n')
  const out = [body, block, rest].filter(Boolean).join('\n\n').replace(/\s+$/, '') + '\n'
  const moved = finalOrder.filter((l, i) => l !== String(i + 1) || order[i] !== l).length
  return { text: moved ? out : text, renumbered: moved }
}
const footnotes = renumberFootnotes(memo)
memo = footnotes.text
if (footnotes.renumbered) log(`Footnotes renumbered in order of appearance (${footnotes.renumbered} of ${[...memo.matchAll(/^\[\^[^\]]+\]:/gm)].length} changed).`)

// Exit state (ported from the Codex deep-research-cli contract): make degradation machine-visible
// so the orchestrator's deliver step can react deterministically instead of parsing logs.
// - budget_exhausted: the budget guard cut coverage (trimmed reads, skipped gap-fill, unchecked
//   cites) — the memo is honest but the RESEARCH is incomplete; consider targeted fill passes.
// - complete_with_limits: full budget ran, but the record has documented gaps (failed fetches,
//   unverified or unrecovered authorities) — disclosed in the memo's Limits section.
// - complete: planned coverage met and every cited authority checked.
const failedOpens = readFindings.filter((f) => !f.opened).length
const unrecoveredGaps = Math.max(0, (draft.missingAuthorities || []).length - gapFindings.length)
if (failedOpens) coverageGaps.push(`${failedOpens} source${failedOpens === 1 ? '' : 's'} selected for a full read could not be opened${refilled ? `; ${refilled} backup read${refilled === 1 ? ' was' : 's were'} tried and ${openedCount} of ${READ_TARGET} planned reads opened` : ''}`)
if (deadReads.length) coverageGaps.push(`${deadReads.length} selected source${deadReads.length === 1 ? '' : 's'} never read — the reading agent failed twice (carried as unread leads)`)
if (deadSurveys.length) coverageGaps.push(`${deadSurveys.length} survey lane${deadSurveys.length === 1 ? '' : 's'} did not run (agent failure after one retry): ${deadSurveys.map((j) => j.what).join('; ')}`)
if (unrecoveredGaps) coverageGaps.push(`${unrecoveredGaps} draft-flagged authorities never retrieved`)
// Dead-checker gaps (refuteGaps / noVerdict) are already in coverageGaps, so a run in which every
// voter died can never end "complete".
const exitState = degradation.length
  ? 'budget_exhausted'
  : (badCount || coverageGaps.length) ? 'complete_with_limits' : 'complete'
degradation.push(...coverageGaps)

return {
  question: QUESTION,
  mode: MODE,
  outputStyle: OUTPUT,
  deep: DEEP,
  readCited: READ_CITED,
  // The text files the readers kept, for check_memo_quotes.py --run-output: one entry per source
  // an agent opened and saved, so the memo's quotations can be checked against what was read.
  sourceTexts: [...readFindings, ...gapFindings, ...citedReads.values(), ...historyReads.map((h) => h.read)]
    .filter((f) => f && f.opened && typeof f.textFile === 'string' && f.textFile.trim().startsWith('/'))
    .map((f) => ({ citation: f.citation || '', url: f.url || '', file: f.textFile.trim() })),
  laterHistory: tagged.filter((t) => historyByGi.has(t.gi)).flatMap((t) => historyByGi.get(t.gi).map(({ read: r }) => ({ authority: t.citation, order: r.citation || '', date: r.date || '', effect: r.effect || '', note: r.effectNote || '' }))),
  mustRead: mustReport, // the sources the question names, and whether each was opened
  skeleton: draft.skeleton || '',
  exitState,
  degradation,
  counts: {
    candidates: pool.length,
    read: openedCount,
    readTarget: READ_TARGET, // full reads planned after triage and any budget trim
    readsAttempted: toRead.length, // including replacements
    readsReplacement: refilled,
    mustRead: mustReport.length,
    mustReadOpened: mustReport.length - mustMissed.length,
    mustReadInFull: mustReport.filter((m) => m.opened && m.basis === 'full-text').length,
    mustReadRetries: namedRetries,
    leads: leads.length,
    cited: cited.length,
    gapFilled: gapFindings.length,
    // How much of what the memo cites a research agent opened (reads, gap-fill, and the reads
    // after drafting). citedUnreadAtDraft is the same gap before the read-what-you-cite pass.
    citedReadInFull: readInFull,
    citedReadPartial: readPartial.length,
    citedReadAnalysisOnly: readAnalysis.length,
    citedTotal: tagged.length,
    citedUnreadAtDraft: citedUnread.length,
    citedReadsAttempted,
    citedReadsOpened: citedReads.size,
    citedReadsNotSupporting: [...citedReads.values()].filter((r) => r.support && r.support !== 'supports').length,
    verified: okCount,
    corrected: fixCount,
    unverified: badCount,
    uncheckedForBudget: skipCount,
    notCheckedAgentFailure: refuteNoVotes.length + noVerdict.length, // counted inside `unverified`
    shortRefutationPanel: refuteShort.length,
    panelObjections: panelObjections.length,
    panelDisputedCorrections: panelDisputes.length,
    panelTreatmentSplits: panelTreatmentSplits.length,
    surveyLanesFailed: deadSurveys.length,
    readsFailed: deadReads.length,
    editsApplied,
    editsUnapplied: unapplied.length,
    footnotesRenumbered: footnotes.renumbered,
    historyReads: historyReads.length,
    historyReportedUnread: historyUnread.length,
    // Links (1.6.44): of the authorities the finished memo cites (one per source), how many carry a
    // link in its text tied to an address the run holds for it; how many links were taken out
    // (unheld, or held for a different source or only from the question); how many were kept
    // untied to any listed source; how many citations in the text match no listed authority; and
    // how many relative links were reduced to their words.
    sourcesCited: nCited,
    sourcesLinked: nLinked,
    sourcesUnlinked: nCited - nLinked,
    linksRemoved: linksRemoved.length + linksOther.length,
    linksUntied: linksUntied.length,
    citationsUnlisted: nUnlisted,
    linksRelative: linksRelative.length,
  },
  // Links (1.6.44): each cited authority with no link and why (no-address, zotero-only,
  // local-file, not-used: the run holds an address the text did not use, given in url, which may
  // be the Caselaw Access Project page of a confirmed U.S. Reports cite); each address taken out of
  // the memo, why (unheld; other-source: its words name a listed source the run does not hold it
  // for) and the words before it or on it; each link kept but tied to no listed source.
  links: {
    unlinked: unlinkedRows.map((r) => ({ citation: r.citation, reason: r.reason, url: r.url })),
    removed: [...linksRemoved.map((r) => ({ url: r.url, before: r.before, reason: 'unheld' })), ...linksOther.map((r) => ({ url: r.url, before: r.words, reason: 'other-source' }))],
    untied: linksUntied.map((r) => ({ url: r.url, words: r.words })),
  },
  // What the budget guard saw (1.6.26). Output tokens only: the runtime meters nothing else, and
  // input tokens (each agent re-reading its context every turn) are most of what a run costs.
  // The skill runs run_usage.py on the run's transcripts for the measured cost.
  spend: {
    outputTokens: budget.spent() - SPENT0,
    softCap: budget.total || SOFT_CAP, // after the historical and cite-check raises
    hardCeiling: !!budget.total,
    note: 'output tokens only; run run_usage.py on the transcript directory for input, cache and output by phase, kind and model',
  },
  // How the memo was finalized: which model ran the Finalize pass, whether the session model was
  // called in for the changes that alter the memo's claims (and for which authorities), and any
  // edit that could not be placed — the skill applies those by hand before delivering.
  finalize: {
    model: FINALIZE_MODEL || MAIN_MODEL || 'session model',
    callIn,
    callInAuthorities: substantive.map((s) => ({ citation: s.t.citation, reasons: s.reasons })),
    unappliedEdits: unapplied,
    ran: finalizeRan, // false: the pass failed twice and the memo is the draft as written (1.6.33)
  },
  memo,
}

export const meta = {
  name: 'find-cite',
  description: 'Fill one footnote: find two to four verified authorities (cases and/or scholarship) for a single proposition, verify each at the source, and return structured cites plus a footnote-ready Markdown entry',
  phases: [
    { title: 'Scope', detail: 'resolve the authority type (a rule, else one small classifier agent)' },
    { title: 'Search', detail: 'one search-only sweep per lane (cases, scholarship); a second, wider sweep for a lane that found fewer than two' },
    { title: 'Verify', detail: 'one agent per chosen candidate: lookup, open the source, pincite, quotation receipt, treatment' },
    { title: 'Assemble', detail: 'rank, render the citations and the entry in code; no model writes the deliverable' },
  ],
}

// ---- Why this is a workflow (2026-11-23) -------------------------------------------------
// find-cite used to run inline in the lead session and told the lead to fetch pages. In Claude
// CLI 2.1.330 the lead is not offered WebFetch (E0 record, Find a cite); workflow agents are. A
// workflow also returns fields, not prose: the host appends `entry` to a running document and
// lists `cites`. Every string in `entry` is rendered here from the verified fields: no model
// writes it, and no authority appears in it that is not in `cites`.
//
// ---- args ------------------------------------------------------------------------------
// { skillsDir (required), proposition (required), authorityType: cases|scholarship|both|auto
//   (default auto), breadth: leading|across (default leading), constraints, jurisdiction, asOfDate,
//   zoteroServer, runTag, scratchDir }
// breadth (1.6.34) is for the cases lane. leading: the canonical cite, then cases that reinforce it.
// across: the canonical cite, then cases that reach the proposition by a different route (another
// statute, another area of law, another court's line), ahead of cases that only follow the canonical one.
// Unusable arguments throw before any agent starts.
let A = args
if (typeof A === 'string') {
  try { A = JSON.parse(A) } catch (e) {
    throw new Error(`find-cite workflow: the arguments arrived as a string that is not valid JSON (${e.message}). No agent was started. Launch the workflow again with args as a JSON object, not a string.`)
  }
}
const isObj = (v) => !!v && typeof v === 'object' && !Array.isArray(v)
const KNOWN_ARGS = ['skillsDir', 'proposition', 'authorityType', 'breadth', 'constraints', 'jurisdiction', 'asOfDate', 'zoteroServer', 'runTag', 'scratchDir']
const TYPES = ['cases', 'scholarship', 'both', 'auto']
const BREADTHS = ['leading', 'across']
const argProblems = []
if (!isObj(A)) argProblems.push('args is missing or is not an object')
else {
  if (typeof A.skillsDir !== 'string' || !A.skillsDir.trim()) argProblems.push('skillsDir (the plugin\'s skills folder) is missing')
  else if (/["`\n]|\$\(/.test(A.skillsDir)) argProblems.push('skillsDir contains a quote, backtick, line break or $( and cannot be used in a shell command')
  if (typeof A.proposition !== 'string' || !A.proposition.trim()) argProblems.push('proposition is missing or empty')
  else if (A.proposition.length > 3000) argProblems.push('proposition is longer than 3,000 characters; pass the one sentence the footnote hangs on')
  if (A.authorityType != null && !TYPES.includes(String(A.authorityType).trim().toLowerCase())) argProblems.push(`authorityType must be one of ${TYPES.join(', ')} (got ${JSON.stringify(A.authorityType)})`)
  if (A.breadth != null && !BREADTHS.includes(String(A.breadth).trim().toLowerCase())) argProblems.push(`breadth must be one of ${BREADTHS.join(', ')} (got ${JSON.stringify(A.breadth)})`)
  for (const k of ['constraints', 'jurisdiction', 'asOfDate', 'runTag']) if (A[k] != null && typeof A[k] !== 'string') argProblems.push(`${k} must be a string`)
  if (A.zoteroServer != null && (typeof A.zoteroServer !== 'string' || !/^[A-Za-z0-9_.-]+$/.test(A.zoteroServer))) argProblems.push('zoteroServer must be an MCP server name (letters, digits, dot, dash, underscore)')
  if (A.scratchDir != null && (typeof A.scratchDir !== 'string' || !/^\/+[^/]/.test(A.scratchDir.trim()) || /["`$\\\n\r]/.test(A.scratchDir))) argProblems.push('scratchDir must be the absolute path of a folder, with no double quote, backtick, dollar sign, backslash or line break')
  const unknown = Object.keys(A).filter((k) => !KNOWN_ARGS.includes(k))
  if (unknown.length) argProblems.push(`unknown argument${unknown.length === 1 ? '' : 's'} ${unknown.join(', ')} (known: ${KNOWN_ARGS.join(', ')})`)
}
if (argProblems.length) throw new Error(`find-cite workflow: unusable arguments (${argProblems.join('; ')}). No agent was started. Launch the workflow again with args as a JSON object.`)

const SKILLS = A.skillsDir.trim().replace(/\/+$/, '')
const PROPOSITION = A.proposition.trim()
const REQUESTED_TYPE = String(A.authorityType || 'auto').trim().toLowerCase()
const ACROSS = String(A.breadth || 'leading').trim().toLowerCase() === 'across'
const CONSTRAINTS = (A.constraints || '').trim()
const JURISDICTION = (A.jurisdiction || '').trim()
const AS_OF = (A.asOfDate || '').trim() || 'today'
const ZOTERO = (A.zoteroServer || '').trim()

const CHECK_CITE = `${SKILLS}/legal-research/check_cite.py`
const CL_TOOLS = `${SKILLS}/legal-research/cl_case_tools.py`
const PROBE = `${SKILLS}/legal-research/probe_sources.py`
const FETCH_PAGE = `${SKILLS}/legal-research/fetch_page.py`
const VERIFY_QUOTES = `${SKILLS}/cite-check/scripts/verify_quotes.py`
const RECEIPT = `${SKILLS}/find-cite/scripts/quote_receipt.py`

// Scratch-file tag: deterministic (Date.now/Math.random are unavailable), unique per input.
const fnv = (s) => {
  let h = 0x811c9dc5
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0 }
  return h >>> 0
}
const RUN_TAG = String(A.runTag || '').replace(/[^A-Za-z0-9_-]/g, '').slice(0, 24) ||
  fnv(`${PROPOSITION}|${REQUESTED_TYPE}|${CONSTRAINTS}|${JURISDICTION}|${AS_OF}${ACROSS ? '|across' : ''}`).toString(36)
// Where the agents' temporary files go (1.6.16). /tmp unless args.scratchDir names another folder:
// a host that confines a run to its own folder (the Dubitante app) passes one inside it, because
// such a run cannot write /tmp. The folder must exist. A path with a space or another character
// the shell would split on is written inside double quotes, so the same text works in a command
// and in the Read tool's file_path once the quotes are dropped.
const SCRATCH_DIR = String(A.scratchDir || '').trim().replace(/\/+$/, '') || '/tmp'
const SCRATCH_Q = /^[A-Za-z0-9_.\/@%+=:,-]+$/.test(SCRATCH_DIR) ? '' : '"'
const scratch = (slot, suffix = '') => `${SCRATCH_Q}${SCRATCH_DIR}/fc-${RUN_TAG}-${slot}${suffix}${SCRATCH_Q}`
// Every agent that can save a file gets this. Agents given no path made one up (/tmp/<case>.txt),
// which two agents can collide on and which a confined run refuses (2026-11-26 trial).
const tempFiles = (slot) => `TEMPORARY FILES: every file you save (a page, a PDF, extracted text, a script's output, a
quotation) gets one of the paths named above or, for anything else, a name that starts with
  ${scratch(slot, '-')}
(for example ${scratch(slot, '-page.html')}). Write nowhere else: not another name in /tmp, not the
working directory, not the home folder. Other agents are running at the same time, and some hosts
refuse a write anywhere else. Do not cd to another folder.${SCRATCH_Q ? '\nThe folder\'s path has a space or another special character in it: keep the double quotes around it in every shell command.' : ''}`

// ---- models, caps, budget -------------------------------------------------------------
// Model constants follow legal-research.workflow.js: Haiku only where a weak read cannot
// corrupt the result (the case sweep, whose candidates are re-judged by a verifier, and the
// no-tool authority-type classifier); Sonnet for every agent that reads a source and decides
// what ships. No stage inherits the session model.
// The scholarship sweep runs on Sonnet (1.6.32). A verifier catches a bad candidate but cannot
// supply a missing one, and a Haiku sweep on a narrow scholarly proposition stopped after a few
// searches with one weak hit and a "nothing found" note, so the run delivered nothing.
const SCOUT_MODEL = 'haiku'
const SEARCH_MODEL = { cases: SCOUT_MODEL, scholarship: 'sonnet' }
const VERIFY_MODEL = 'sonnet'
// Agent cap: at most 12 agent starts per run, retries included. A normal run uses at most
// 1 classifier + 2 sweeps + 5 verifiers + 2 top-up verifiers = 10; the rest is retry room. A
// second sweep runs only for a lane whose first sweep found fewer than MIN_CITES, which leaves
// that lane few candidates to verify, so the two together still fit in the cap.
const MAX_AGENT_STARTS = 12
const VERIFY_CAP = 5        // first verification round, all lanes together
const TOPUP_CAP = 2         // one top-up round when fewer than MIN_CITES survive
const MIN_CITES = 2
const MAX_DELIVER = 4
const CANDIDATES_PER_LANE = 6
const QUOTE_MAX = 250       // characters; a footnote quotation, and within the verifier's excerpt
const SOFT_CAP = 200_000    // output tokens for this run when the user set no budget
const PER_VERIFY = 20_000
const SPENT0 = budget.spent()
const remainingTokens = () => (budget.total ? budget.remaining() : Math.max(0, SOFT_CAP - (budget.spent() - SPENT0)))

const degradation = []      // plain sentences; non-empty exactly when exitState has limits
let starts = 0
const capCut = []           // labels the agent cap stopped
let budgetStopped = 0
// One agent start, counted against the cap. Returns {value, failure}: failure is null,
// 'died' (agent() returned null), 'cap' or 'budget' (agent() threw: the budget is spent).
async function spawn(label, prompt, opts) {
  if (starts >= MAX_AGENT_STARTS) { capCut.push(label); return { value: null, failure: 'cap' } }
  starts++
  try {
    const value = await agent(prompt, { label, ...opts })
    return { value: value || null, failure: value ? null : 'died' }
  } catch (e) {
    budgetStopped++
    return { value: null, failure: 'budget' }
  }
}
// A dead agent is retried once; a second death is returned for the caller to record.
async function retryOnce(label, prompt, opts) {
  let r = await spawn(label, prompt, opts)
  if (r.failure === 'died') { log(`${label} died — retrying once`); r = await spawn(label, prompt, opts) }
  return r
}

// ---- shared text ----------------------------------------------------------------------
const norm = (s) => String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()
const CITE_TRIPLE = /\b(\d{1,4})\s+(U\.\s?S\.|S\.\s?Ct\.|L\.\s?Ed\.(?:\s?2d)?|F\.(?:\s?(?:2d|3d|4th))?|F\.\s?Supp\.(?:\s?[23]d)?|F\.\s?App'?x|So\.(?:\s?[23]d)?|P\.(?:\s?[23]d)?|A\.(?:\s?[23]d)?|N\.[EW]\.(?:\s?[23]d)?|S\.[EW]\.(?:\s?[23]d)?|Cal\.\s?(?:App\.\s?)?[2-5]th|[A-Z][A-Za-z.]{1,20}\s?L\.\s?(?:Rev|J)\.)\s+(\d{1,5})\b/g
const citeKey = (s) => {
  const m = [...String(s || '').matchAll(CITE_TRIPLE)][0]
  return m ? `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')} ${m[3]}` : norm(s).slice(0, 60)
}
// T22 (2026-12-11): text an agent wrote (free text, citation fields, the classifier's reason)
// is printed as text, so the only risk is a reader turning part of it into a link. What a
// CommonMark or GitHub (GFM) reader links is taken out: an address with a scheme ('https://',
// and any 'name://'), 'www.', an email address, 'mailto:' and the other named schemes, a
// protocol-relative '//host', HTML, and Markdown link syntax whose destination is one of those
// (the words stay). Nothing else is deleted (Codex review 2, 2026-12-11): a bare host name with
// a path ('archive.example/folio') or without one is not linked by those readers, nor by the
// app's ('MarkdownAutolinks.swift' links bare http:// and https:// only), and removing it
// deleted legal text ('N.D.Cal/D.Mass', 'trial.pdf/appeal.pdf'). Link syntax around anything
// else is made inert by one inserted space ('] (' and '] ['), so its words and its destination
// stay as text. (A definition, '[label]: dest', can only begin a line: see LINE_START_FIELDS.)
// Each pattern below is also in HAS_ADDRESS_RX. A pass repeats until nothing matches, because
// what a pass leaves can join into a new address ('https www.a.example ://x' loses its middle
// and closes up). What still matches after the limit is dropped whole.
// Every scan is bounded so that no input costs more than linear time: a link's words 256
// characters, its destination 2,048, an email's local part 64, a scheme 32.
const MD_LINK_RX = /!?\[([^\]\n]{0,256})\]\(([^)\n]{0,2048})\)/g          // [text](dest), ![alt](src)
const HTML_TAG_RX = /<\/?[A-Za-z][^<>]*>|<[A-Za-z][^<>]*\b(?:href|src)\b[^<>]*$/g
const EMAIL_RX = /[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+/g
const ENTITY_RX = /(?<!\\)&(?=#?[A-Za-z0-9]{1,32};)/g                      // the reader would decode &#58; and the like
// Addresses: scheme:// (a longer scheme run is still caught by '://' on its own), protocol-
// relative //host, www., and the named schemes without //.
const ADDRESS_RX = /\b[a-z][a-z0-9+.-]{0,31}:\/\/\S*|:\/\/\S+|(?<![\w/:])\/\/[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\S*|\bwww\.\S+|\b(?:mailto|xmpp|javascript|vbscript|data|file|zotero|tel|sms):\S+/gi
const LINKED_DEST_RX = new RegExp([ADDRESS_RX, EMAIL_RX].map((r) => r.source).join('|'), 'i')
// A backslash before ASCII punctuation, which the reader drops ('https:\/\/x' is shown as an
// address). Not before '&': '\&' is how ENTITY_RX's matches are made inert.
const ESCAPE_RX = /\\([!-%'-/:-@[-`{-~])/g
const HAS_ADDRESS_RX = new RegExp([ADDRESS_RX, HTML_TAG_RX, EMAIL_RX, ENTITY_RX, ESCAPE_RX].map((r) => r.source)
  .concat(['\\]\\(', '\\]\\[']).join('|'), 'i')
const stripOnce = (t) => t
  .replace(ESCAPE_RX, '$1')
  .replace(ENTITY_RX, '\\&')
  // a link to an address keeps its words; any other link is made inert just below
  .replace(MD_LINK_RX, (m, words, dest) => (LINKED_DEST_RX.test(dest) ? words : m))
  .replace(/\]\(/g, '] (').replace(/\]\[/g, '] [')
  .replace(HTML_TAG_RX, '')
  .replace(EMAIL_RX, '')
  // keep the sentence punctuation that followed the address
  .replace(ADDRESS_RX, (m) => (m.match(/[.,;!?'"’”)\]}>]+$/) || [''])[0])
  .replace(/<\s*>|\(\s*\)|\[\s*\]/g, '')
  .replace(/\s+([.,;)\]])/g, '$1')
  .replace(/\s{2,}/g, ' ')
  .trim()
const stripAddresses = (s) => {
  let t = String(s || '')
  for (let i = 0; i < 8 && HAS_ADDRESS_RX.test(t); i++) t = stripOnce(t)
  return HAS_ADDRESS_RX.test(t) ? '' : t
}
// Text from an agent that goes into one line of the entry: one line, no address.
const oneLine = (s) => stripAddresses(String(s || '').replace(/\s+/g, ' ').trim())

const ACCESS = `ACCESS DISCIPLINE: at most 3 fetch attempts per source, through WebSearch, WebFetch and the
capped fetcher only. Never browser automation, library proxies, SSO or login flows. A paywalled or
bot-walled source is an honest opened=false; say which wall in notes. WebFetch returns a model's
summary, not the page: never copy a quotation or a page number out of a WebFetch result.`

const SOURCES = `FREE / OPEN-WEB SOURCES ONLY (no Westlaw or Lexis). Opinions and articles that postdate your
training data are real; verify them like any other and never discount them as unfamiliar.
- Cases: CourtListener, Caselaw Access Project static HTML (https://static.case.law/us/<vol>/html/<first
  page padded to 4 digits>-01.html carries official U.S. Reports star pagination; other reporters by slug,
  e.g. /f2d/), Library of Congress U.S. Reports scans (tile.loc.gov; PDFs only through the capped fetcher),
  supremecourt.gov slip opinions, Cornell LII, FindLaw, Google Scholar. Justia and some CourtListener
  pages refuse automated fetches.
- Scholarship: law-school digital-commons repositories, authors' faculty pages, journal websites, SSRN
  abstract pages, Google Scholar, HeinOnline citation pages (no login).
TOOLS: if WebSearch, WebFetch or Bash is not callable, first run ToolSearch with query
"select:WebSearch,WebFetch,Bash".`

const ZOTERO_SEARCH = ZOTERO
  ? `ZOTERO: search the user's Zotero library FIRST (server "${ZOTERO}"): run ToolSearch with query
"select:mcp__${ZOTERO}__zotero_search_items,mcp__${ZOTERO}__zotero_item_metadata", then run a few keyword
searches. A library item is a candidate with reliable metadata, nothing more: put its item key in
zoteroKey. If the tools are unavailable or error, go on with the web.`
  : 'ZOTERO: no Zotero library was named for this run. Do not search Zotero or call any Zotero tool.'

const CONTEXT = `PROPOSITION (the sentence the footnote hangs on): ${PROPOSITION}
${CONSTRAINTS ? `CONSTRAINTS FROM THE AUTHOR (honor them): ${CONSTRAINTS}\n` : ''}JURISDICTION: ${JURISDICTION || 'not stated — infer it from the proposition (federal constitutional and SCOTUS-focused work usually means the Supreme Court)'}
AS OF: ${AS_OF}`

// ---- schemas ---------------------------------------------------------------------------
const SCOPE_SCHEMA = {
  type: 'object', required: ['authorityType', 'reason'],
  properties: {
    authorityType: { type: 'string', enum: ['cases', 'scholarship', 'both'] },
    reason: { type: 'string', description: 'one sentence: which kind of proposition this is' },
  },
}
const CANDIDATES_SCHEMA = {
  type: 'object', required: ['candidates'],
  properties: {
    candidates: {
      type: 'array',
      items: {
        type: 'object', required: ['citation', 'why'],
        properties: {
          kind: { type: 'string', enum: ['case', 'article', 'note', 'book', 'other'] },
          citation: { type: 'string', description: 'best citation readable off the search result or library record' },
          url: { type: 'string' },
          zoteroKey: { type: 'string' },
          supportingLanguage: { type: 'string', description: 'the snippet or abstract language that suggests support (NOT a quotation)' },
          why: { type: 'string', description: 'one line on why it fits' },
          fit: { type: 'string', enum: ['direct', 'close', 'adjacent'] },
          role: { type: 'string', enum: ['canonical', 'reaffirmation', 'recent', 'leading', 'supporting', 'parallel'] },
          venueTier: { type: 'integer', description: 'scholarship: 1 flagship general law review or top peer-edited journal; 2 strong secondary or specialty; 3 other' },
          studentNote: { type: 'boolean' },
        },
      },
    },
  },
}
const SIGNALS = ['none', 'See', 'See, e.g.,', 'See also', 'Cf.', 'See generally', 'Accord']
const VERIFY_SCHEMA = {
  type: 'object',
  required: ['exists', 'kind', 'opened', 'supports', 'paraphrase', 'fit', 'basis'],
  properties: {
    exists: { type: 'boolean', description: 'the authority exists as cited (after any correction below)' },
    existenceBasis: { type: 'string' },
    kind: { type: 'string', enum: ['case', 'article', 'note', 'book', 'other'] },
    caseName: { type: 'string', description: 'case: Bluebook short-form-ready case name, e.g. Mathews v. United States' },
    reporterCite: { type: 'string', description: 'case: volume, reporter, first page, e.g. 485 U.S. 58' },
    courtYear: { type: 'string', description: 'case: the parenthetical contents, e.g. 1988 or 9th Cir. 2018' },
    subsequentHistory: { type: 'string', description: "case: e.g. aff'd, 500 U.S. 1 (1991); empty if none" },
    authors: { type: 'string' },
    title: { type: 'string' },
    volume: { type: 'string' },
    journal: { type: 'string', description: 'Bluebook abbreviation, e.g. Harv. L. Rev.' },
    firstPage: { type: 'string' },
    year: { type: 'string' },
    edition: { type: 'string', description: 'book: e.g. 3d ed.; empty if none' },
    citationText: { type: 'string', description: 'kind other: the full citation, without a pincite' },
    opened: { type: 'boolean', description: 'you read the text of the source itself' },
    url: { type: 'string', description: 'the URL you consulted (the text you read, else the record that confirmed existence)' },
    // T22 Part A (2026-12-11): the addresses apart, so code can say which one a link is. `url`
    // stays for an older answer and an agent that fills only it.
    textUrl: { type: 'string', description: 'the address the saved text came from (the one passed to fetch_page.py or quote_receipt.py); empty when you did not open the text' },
    recordUrl: { type: 'string', description: 'the page of the record that confirmed the citation: for a case the url check_cite.py or cl_case_tools.py printed, copied exactly; for scholarship the journal page, repository record, SSRN abstract page or HeinOnline citation page' },
    doi: { type: 'string', description: 'scholarship only: the DOI exactly as the record prints it; empty when the record shows none. Never from memory' },
    pincite: { type: 'string', description: 'page(s) where the supporting passage sits, e.g. 62 or 62-63' },
    pinciteSeen: { type: 'boolean', description: 'true ONLY if you saw that page number for the passage in the source text' },
    opinionPart: { type: 'string', enum: ['majority', 'per curiam', 'plurality', 'concurrence', 'dissent', 'n/a'] },
    opinionAuthor: { type: 'string', description: 'surname of the justice/judge for a plurality, concurrence or dissent' },
    supports: { type: 'string', enum: ['squarely', 'partially', 'no', 'unknown'] },
    paraphrase: { type: 'string', description: 'Bluebook explanatory parenthetical, starting with a participle (holding that ...); no quotation marks' },
    quote: { type: 'string', description: 'optional: the exact text you put in the quote file; empty when none' },
    quoteReceipt: {
      type: 'object',
      properties: {
        id: { type: 'string' }, status: { type: 'string' }, quote_hash: { type: 'string' },
        match_excerpt: { type: 'string' }, text_from: { type: 'string' }, source: { type: 'string' },
        // Copied as printed: an integer, a boolean or null. Left untyped so a null never fails
        // validation; the script checks the values itself (Number.isInteger, === false).
        source_sha256: { type: 'string' }, page: { description: 'integer or null' }, page_end: { description: 'integer or null' },
        pincite_ok: { description: 'true, false or null' },
      },
    },
    fit: { type: 'string', description: 'one line: canonical cite / recent reaffirmation / leading article / ...' },
    shortfall: { type: 'string', description: 'if support is partial: how it falls short of the proposition' },
    basis: { type: 'string', description: 'a few words on what you actually did, e.g. opened at the pincite on CAP' },
    treatmentChecked: { type: 'boolean' },
    treatment: { type: 'string' },
    studentNote: { type: 'boolean' },
    venueTier: { type: 'integer' },
    signal: { type: 'string', enum: SIGNALS },
    notes: { type: 'string' },
  },
}

// ---- 1. authority type -----------------------------------------------------------------
// The old skill's rule: read the type off the KIND of proposition. Clear signals are settled
// here in code; anything else goes to one small classifier agent.
const RX_SCHOLARSHIP = /\b(scholars?|commentators?|academics?|(?:the|this|a) literature|theorists?|(?:have|has been) argued|conventional (?:account|wisdom|view)|standard (?:account|view)|empirical(?:ly)?|studies (?:show|find|suggest)|critics)\b/i
const RX_DOCTRINE = /\b(?:the (?:supreme )?court (?:has )?(?:held|holds|ruled|recognized)|(?:is|are) (?:well[- ])?(?:settled|established) (?:law|that)|black[- ]letter)\b/i
const RX_CHARACTERIZATION = /\b(skeptic(?:al|ism)|incoheren(?:t|ce)|famously|has grown|increasingly|retreat(?:ed)?|erod(?:ed|ing)|in recent (?:years|decades))\b/i
function typeByRule(p) {
  const s = RX_SCHOLARSHIP.test(p), d = RX_DOCTRINE.test(p), c = RX_CHARACTERIZATION.test(p)
  if (c && !s) return { type: 'both', basis: 'rule: a characterization of doctrine or the Court; cases as the evidence, plus a scholar making the same observation' }
  if (s && !d && !c) return { type: 'scholarship', basis: 'rule: a claim about the literature or the scholarly debate' }
  if (d && !s && !c) return { type: 'cases', basis: 'rule: a statement of doctrine' }
  return null
}

let authorityType = REQUESTED_TYPE
let authorityTypeBasis = 'requested'
if (REQUESTED_TYPE === 'auto') {
  phase('Scope')
  const ruled = typeByRule(PROPOSITION)
  if (ruled) { authorityType = ruled.type; authorityTypeBasis = ruled.basis }
  else {
    const r = await retryOnce('scope', `Classify ONE proposition for a law-review footnote by the kind of authority it needs. Use no tools.

${CONTEXT}

Read the type off the KIND of proposition, not off a default:
- Pure doctrine ("the Court has held...", black-letter statements, vote lineups) -> cases.
- Claims about the literature, theory or empirics ("scholars have argued...", "the conventional account is...") -> scholarship.
- Characterizations of doctrine or the Court ("the Court has grown skeptical of...", "this doctrine is famously incoherent") -> both.
- Framing or background claims -> both.
If the constraints above say which they want, that controls. Return the type and one sentence on why.`, { phase: 'Scope', schema: SCOPE_SCHEMA, model: SCOUT_MODEL, effort: 'low' })
    if (r.value && ['cases', 'scholarship', 'both'].includes(r.value.authorityType)) {
      authorityType = r.value.authorityType
      authorityTypeBasis = `classifier: ${oneLine(r.value.reason).replace(/["“”]/g, "'").trim()}`
    } else {
      authorityType = 'both'
      authorityTypeBasis = 'default: the classifier did not return, so both cases and scholarship were searched'
      degradation.push(r.failure === 'cap' ? 'The agent cap stopped the authority-type classifier; both cases and scholarship were searched.' : 'The authority-type classifier failed twice; both cases and scholarship were searched by default.')
    }
  }
}
const LANES = authorityType === 'both' ? ['cases', 'scholarship'] : [authorityType]
const LANE_WORD = { cases: 'case', scholarship: 'scholarly source' }
log(`Authority type: ${authorityType} (${authorityTypeBasis}).`)

// ---- 2. search (one sweep per lane) ----------------------------------------------------
const sweepPrompt = (lane) => lane === 'cases'
  ? `You are a fast case-law scout for ONE footnote. SEARCH ONLY: use WebSearch (and nothing that opens a page).

${CONTEXT}

- Prefer the authority that controls in the proposition's jurisdiction and supports it directly. A
  state-law or circuit-specific proposition gets its own controlling authority first, not a looser
  Supreme Court analogy.
${ACROSS ? `- For a well-worn proposition there is usually a CANONICAL cite (the case everyone cites): find that one
  first (queries like "<proposition keywords>" Supreme Court held, or the proposition's signature
  phrase) and mark it role=canonical.
- BREADTH: the author wants authority from MORE THAN ONE LINE OF CASES. After the canonical cite, look
  for cases that reach the same proposition by a different route: under another statute, in another
  area of law, or in another court's own line of authority. Search for the rule in those other
  settings by name, not only for cases citing the canonical one. Mark each such case role=parallel
  and say in why which setting it comes from. A case that states the rule only by citing or applying
  the canonical case is role=reaffirmation: report at most one of those, after the parallel ones.
` : `- For a well-worn proposition there is usually a CANONICAL cite (the case everyone cites): find that one
  first (queries like "<proposition keywords>" Supreme Court held, or the proposition's signature
  phrase), then one or two reinforcing or more recent cases. Mark the canonical one role=canonical.
`}- Fit over fame: a case squarely on the proposition outranks a famous adjacent one.
- Report up to ${CANDIDATES_PER_LANE} candidates, best first, each with the best citation the result shows,
  its URL, the snippet language that suggests support (it is NOT a quotation), one line on fit.
- Never invent a citation, volume, page, holding or quotation. Stop when two searches in a row add nothing.
- If nothing fits, return an empty list. Never put a note such as "nothing found" in the citation field.
${SOURCES}`
  : `You are a fast scholarship scout for ONE footnote. SEARCH ONLY: search results, abstracts and library
records; open no full texts.

${CONTEXT}

${ZOTERO_SEARCH}
Then search the web (Google Scholar, SSRN, digital-commons repositories, journal sites). Ranking:
1. Recognized scholars in flagship general law reviews (Harvard, Yale, Stanford, Columbia, Chicago, NYU,
   Michigan, Penn, Virginia, California, Georgetown, Duke, Northwestern, Cornell, Texas, Vanderbilt) and top
   peer-edited journals (Supreme Court Review, Journal of Legal Studies, Journal of Legal Analysis): venueTier 1.
2. Well-cited work in strong secondary or specialty journals: venueTier 2. Anything else: venueTier 3.
3. Student notes and comments are a last resort: set studentNote=true; report one only if nothing better fits.
Fit comes first: a piece squarely on the proposition outranks a famous one that is merely adjacent. Among
pieces that genuinely fit, prefer the more influential author and venue (citation counts are a fair proxy).
Report up to ${CANDIDATES_PER_LANE} candidates, best first: citation (author, title, volume, journal, first
page, year as the record shows them), URL (prefer a repository or faculty-page copy over SSRN), the
abstract language that suggests support (NOT a quotation), one line on fit. Never invent anything.
If nothing fits, return an empty list. Never put a note such as "nothing found" in the citation field.
${SOURCES}`

// The second, wider sweep for a lane whose first sweep came back with fewer than MIN_CITES usable
// candidates. Same rules, new angles, and the first sweep's finds are named so they are not repeated.
const widenPrompt = (lane, found) => `${sweepPrompt(lane)}

THIS IS A SECOND SEARCH. A first search for this footnote found ${found.length ? `only:\n${found.map((c) => `- ${c.citation}`).join('\n')}` : 'nothing usable'}.
Do not report those again. Search from different angles before giving up: synonyms and the terms
the relevant literature actually uses for the idea; the broader phenomenon the proposition is an
instance of; neighbouring fields that study it (${lane === 'cases'
  ? 'lower-court decisions applying the rule, separate opinions, and older cases the modern ones rely on'
  : 'political science, history, judicial administration, empirical legal studies, and books as well as articles'});
and the leading authors on the topic, then their other work. Run at least four distinct searches.`

// A sweep sometimes reports that it found nothing as if it were a candidate ("No law review
// article found ..."). That is not a citation: it is discarded before ranking, never verified
// or counted as found.
const NOT_A_FIND = /^\s*(?:no|none|nothing|not found|n\/a)\b/i
const usable = (cands) => (cands || []).filter((c) => c && c.citation && !NOT_A_FIND.test(c.citation))
// Deterministic ranking of a lane's candidates: student notes last, then fit, role, venue, order.
const FIT_RANK = { direct: 0, close: 1, adjacent: 2 }
// across: a case from another line outranks one that only follows the canonical cite.
const ROLE_RANK = ACROSS
  ? { canonical: 0, leading: 1, parallel: 2, reaffirmation: 3, recent: 3, supporting: 4 }
  : { canonical: 0, leading: 1, reaffirmation: 2, recent: 3, supporting: 4 }
const rankCandidates = (cands) => cands
  .map((c, i) => ({ c, i }))
  .sort((a, b) =>
    (a.c.studentNote ? 1 : 0) - (b.c.studentNote ? 1 : 0) ||
    (FIT_RANK[a.c.fit] ?? 1) - (FIT_RANK[b.c.fit] ?? 1) ||
    (ROLE_RANK[a.c.role] ?? 4) - (ROLE_RANK[b.c.role] ?? 4) ||
    (a.c.venueTier || 2) - (b.c.venueTier || 2) ||
    a.i - b.i)
  .map((x) => x.c)

const QUOTAS = LANES.length === 2 ? { cases: 3, scholarship: 2 } : { [LANES[0]]: 4 }

// ---- 3. verification -------------------------------------------------------------------
const quoteSteps = (slot) => `QUOTATION (optional; checked by script, never by you). If one continuous sentence or phrase of
at most 40 words, with no double quotation marks inside and no omissions, states the proposition well,
you may propose it. Copy it from the text you saved, never from memory or a WebFetch summary:
  cat > ${scratch(slot, '-q.txt')} <<'FC_QUOTE_END'
  <the quotation exactly as it appears in the text>
  FC_QUOTE_END
  python3 "${RECEIPT}" --id ${slot} --quote-file ${scratch(slot, '-q.txt')} --source ${scratch(slot, '-src.txt')} --url "<the URL the text came from>" [--pincite <page>] [--first-page <printed number of a PDF's first page>]
It prints the matched source passage and a final line RECEIPT {json}. Copy that JSON into quoteReceipt
field for field, and set quote to exactly the text in the quote file. If the status is not_found, fix
the copy from the text at most twice; if it still fails, leave quote empty and drop quoteReceipt: the
paraphrase will be used. The script's status is the answer; do not argue with it.`

// T22 Part A: which address goes in which field. Code picks the link from these and checks it;
// an address the agent did not see in a tool's output must not reach the document.
const ADDRESS_FIELDS = `ADDRESSES (copy each from a tool's output; an address you did not see there is left empty,
   never written from memory or built; never a search-results page, a local file path or a zotero: address):
   textUrl: the address the saved text came from, the one you passed to fetch_page.py or quote_receipt.py
   (empty if you did not open the text).`

const verifyPrompt = (lane, c, slot) => lane === 'cases'
  ? `You are verifying ONE candidate case for a law-review footnote. An unverified citation must never ship,
so report exactly what you confirmed and nothing more.

${CONTEXT}

CANDIDATE: ${c.citation}
URL FROM THE SEARCH: ${c.url || '(none)'}
SEARCH SNIPPET (not a quotation; never copy it as one): ${c.supportingLanguage || c.why || ''}

Use the Bash tool for the scripts below (ToolSearch "select:Bash" if it is not loaded).
1. EXISTENCE, deterministically: python3 "${CHECK_CITE}" "<volume> <reporter> <first page>"
   A found result whose case name matches settles existence and the reporter cite. A cite that does not
   resolve is a search problem, not a bad cite: run python3 "${CL_TOOLS}" find "<case name>" --cite "<cite>"
   before concluding anything. exists=false only if both fail and a web search for the name finds nothing.
   If the record shows a different case at that cite, or a different year, correct the fields from the
   record and say so in notes; never keep a citation the record contradicts.
2. OPEN THE OPINION and save its text: python3 "${FETCH_PAGE}" "<url>" --out ${scratch(slot, '-src.txt')}
   Prefer the Caselaw Access Project page (official U.S. Reports star pagination), then CourtListener, LII,
   FindLaw. With more than one candidate URL, test them all in one call first: python3 "${PROBE}" "<url1>" "<url2>".
   Never print the whole file: grep -n -i the saved file for the passage, read small excerpts, or print one
   printed page with python3 "${VERIFY_QUOTES}" ${scratch(slot, '-src.txt')} --page <N>.
   Confirm (a) whether the passage supports the proposition: squarely, partially, or not at all; (b) whether it
   is in the MAJORITY opinion (otherwise give opinionPart and opinionAuthor); (c) the printed page it sits on,
   in official U.S. Reports pagination where the text carries it. pinciteSeen=true only if you saw that page
   number for that passage in the text; a page you did not see is not given. If the opinion cannot be opened
   in 3 attempts, set opened=false: the cite can then only be partially verified, without a pincite.
3. ${quoteSteps(slot)}
4. TREATMENT: python3 "${CL_TOOLS}" citing "<reporter cite>" --limit 10. Read the rows with mentions_target=true.
   Negative treatment of THIS case (overruled, abrogated, limited) goes in treatment, naming the treating case
   by name and year only. No hits is not proof of good law; say what the probe covered. For a lower-court case
   also run python3 "${CL_TOOLS}" history "<reporter cite>" and put any aff'd / rev'd / cert. denied line in
   subsequentHistory. If a tool errors (rate limit), set treatmentChecked=false and say so.
5. Fill the fields. paraphrase: a Bluebook explanatory parenthetical starting with a participle (holding that ...,
   explaining that ...), no quotation marks. fit: one line (canonical cite / recent reaffirmation / ...). Do not
   cite any other authority with a reporter citation in paraphrase, fit, shortfall, treatment or notes.
   signal: a tentative suggestion only. basis: a few honest words (opened at the pincite on CAP; lookup only).
   ${ADDRESS_FIELDS} recordUrl: the url check_cite.py or cl_case_tools.py printed for
   this case, copied exactly. Leave doi empty for a case.
${tempFiles(slot)}
${ACCESS}
${SOURCES}`
  : `You are verifying ONE candidate piece of scholarship for a law-review footnote. An unverified citation must
never ship, so report exactly what you confirmed and nothing more.

${CONTEXT}

CANDIDATE: ${c.citation}
URL FROM THE SEARCH: ${c.url || '(none)'}${c.zoteroKey && ZOTERO ? `\nZOTERO ITEM: ${c.zoteroKey} in library server "${ZOTERO}" (ToolSearch "select:mcp__${ZOTERO}__zotero_item_metadata,mcp__${ZOTERO}__zotero_item_fulltext").` : ''}
ABSTRACT OR SNIPPET (not a quotation; never copy it as one): ${c.supportingLanguage || c.why || ''}
${ZOTERO ? '' : 'Do not call any Zotero tool: no library was named for this run.\n'}
1. EXISTENCE AND BIBLIOGRAPHIC DATA from the source itself (the Zotero record, the journal's page, SSRN, a
   digital-commons record, a HeinOnline citation page): authors, title, volume, journal (Bluebook abbreviation),
   first page, year. Correct the candidate's data from the record and say so in notes. Never fill a field from memory.
   Set studentNote=true for a student Note or Comment, and venueTier (1 flagship general law review or top
   peer-edited journal, 2 strong secondary or specialty, 3 other).
2. OPEN THE TEXT if you can and save it: python3 "${FETCH_PAGE}" "<url>" --out ${scratch(slot, '-src.txt')}
   (repository and faculty-page PDFs work; SSRN downloads and HeinOnline usually do not). With more than one
   candidate URL, test them all first: python3 "${PROBE}" "<url1>" "<url2>". Never print the whole file: grep
   it, read excerpts, or print one page with python3 "${VERIFY_QUOTES}" ${scratch(slot, '-src.txt')} --page <N> --first-page <first printed page>.
   Confirm whether the piece supports the proposition (squarely, partially, not at all) and the printed page of
   the supporting passage. pinciteSeen=true only if you saw that page in the text. If only the piece's
   existence and general thesis can be confirmed, set opened=false and give no pincite.
3. ${quoteSteps(slot)}
4. Fill the fields. paraphrase: a Bluebook explanatory parenthetical starting with a participle (arguing that ...,
   explaining that ...), no quotation marks. fit: one line (leading article / standard synthesis / student note,
   only authority found / ...). Do not cite any other authority in paraphrase, fit, shortfall or notes.
   treatmentChecked=false. signal: a tentative suggestion only. basis: a few honest words.
   ${ADDRESS_FIELDS} recordUrl: the journal's page, the repository record, the SSRN
   abstract page or the HeinOnline citation page that confirmed the citation. doi: the DOI exactly as the
   record prints it, or empty.
${tempFiles(slot)}
${ACCESS}
${SOURCES}`

const verifyOne = (lane, c, slot) => retryOnce(`verify:${slot}`, verifyPrompt(lane, c, slot),
  { phase: 'Verify', schema: VERIFY_SCHEMA, model: VERIFY_MODEL, effort: 'low' })

// Budget: how many verification agents the remaining tokens allow.
const verifySlotsLeft = () => Math.max(0, Math.floor(remainingTokens() / PER_VERIFY))

phase('Search')
const laneState = {}
const verifications = [] // {lane, cand, slot, result}
let budgetCutVerify = 0
let reservedVerify = 0 // verification agents already granted (the lanes run concurrently)
await parallel(LANES.map((lane) => async () => {
  const r = await retryOnce(`search:${lane}`, sweepPrompt(lane),
    { phase: 'Search', schema: CANDIDATES_SCHEMA, model: SEARCH_MODEL[lane], effort: 'low' })
  const st = { lane, failure: r.failure, candidates: [], picked: 0, widened: null }
  laneState[lane] = st
  if (!r.value) return st
  const seen = new Set()
  const fresh = (list) => rankCandidates(usable(list))
    .filter((c) => { const k = citeKey(c.citation); if (seen.has(k)) return false; seen.add(k); return true })
  let cands = fresh(r.value.candidates)
  // A thin first sweep gets one wider second sweep before anything is verified.
  if (cands.length < MIN_CITES) {
    log(`The ${lane} search found ${cands.length} usable candidate(s); searching again more widely.`)
    const w = await retryOnce(`widen:${lane}`, widenPrompt(lane, cands),
      { phase: 'Search', schema: CANDIDATES_SCHEMA, model: SEARCH_MODEL[lane], effort: 'medium' })
    st.widened = w.failure || 'ok'
    if (w.value) {
      const more = fresh(w.value.candidates)
      log(`The second ${lane} search added ${more.length} candidate(s).`)
      cands = rankCandidates([...cands, ...more])
    }
  }
  st.candidates = cands
  let quota = Math.min(QUOTAS[lane] || 0, cands.length)
  const allowed = Math.max(0, verifySlotsLeft() - reservedVerify)
  if (quota > allowed) { budgetCutVerify += quota - allowed; quota = allowed }
  reservedVerify += quota
  const picks = cands.slice(0, quota)
  st.picked = picks.length
  await parallel(picks.map((c, i) => async () => {
    const slot = `${lane[0]}${i + 1}`
    const res = await verifyOne(lane, c, slot)
    verifications.push({ lane, cand: c, slot, order: i, res })
  }))
  return st
}))

for (const lane of LANES) {
  const st = laneState[lane]
  if (!st || st.failure === 'died') degradation.push(`The ${lane} search did not run (its agent failed twice), so no ${LANE_WORD[lane]} candidates were considered.`)
  else if (st.failure === 'cap') degradation.push(`The agent cap stopped the ${lane} search, so no ${LANE_WORD[lane]} candidates were considered.`)
  else if (st.failure === 'budget') degradation.push(`The token budget ran out before the ${lane} search, so no ${LANE_WORD[lane]} candidates were considered.`)
  else if (st.widened === 'died') degradation.push(`The first ${lane} search found fewer than ${MIN_CITES} candidates, and the wider second search did not run (its agent failed twice).`)
  else if (st.widened === 'cap') degradation.push(`The first ${lane} search found fewer than ${MIN_CITES} candidates, and the agent cap stopped the wider second search.`)
  else if (st.widened === 'budget') degradation.push(`The first ${lane} search found fewer than ${MIN_CITES} candidates, and the token budget ran out before the wider second search.`)
}

// ---- 4. judge each verification in code -------------------------------------------------
// Sentence split that does not break after a citation abbreviation ("v.", "U.S.", "L. Rev.").
const ABBR_END = /(?:\bv|U\.S|S\.\s?Ct|L|Rev|J|Ct|Cir|F|Supp|App|e\.g|i\.e|cf|Inc|Co|No|Nos|ed|eds|al|Jr|St|Dist|\b[A-Z])\.$/
const sentences = (t) => {
  const out = []
  let cur = ''
  for (const piece of t.split(/(?<=[.;])\s+/)) {
    cur = cur ? `${cur} ${piece}` : piece
    if (!ABBR_END.test(cur)) { out.push(cur); cur = '' }
  }
  if (cur) out.push(cur)
  return out
}
// ---- addresses (T22 Part A, 2026-12-11) ---------------------------------------------------
// The only addresses in the entry are the ones code chooses below, from the checking agent's
// address fields or the search candidate's, each checked by webAddress. stripAddresses (with
// the shared text above) takes the rest out of what agents wrote.
const scrub = (s) => {
  // Free text from an agent: no double quotation marks (only checked quotations carry them),
  // no web address or Markdown link (T22), and no sentence that cites another authority with a
  // reporter citation.
  let t = oneLine(s)
  t = t.replace(/“/g, '‘').replace(/”/g, '’').replace(/"/g, "'")
  // once more after the sentence filter, in case what it joined forms an address
  return oneLine(sentences(t).filter((p) => !new RegExp(CITE_TRIPLE.source).test(p)).join(' '))
}

// webAddress: an address may become a link only if it is an http or https address with a real
// host name, no user name or password, no white space or control character, none of the
// characters that would break a Markdown link destination (< > " \ `), a port, if any, from 1 to
// 65535, at most 2,000 characters,
// not CourtListener's API and not a page of search results. Returns { ok, url, host } or
// { ok: false, reason, why }: reason is the code the entry's wording follows, why says which rule.
const MAX_ADDRESS = 2000
const HOST_RX = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$/
const SEARCH_ENGINE_RX = /^(?:www\.)?(?:google\.[a-z.]+|bing\.com|duckduckgo\.com|html\.duckduckgo\.com|search\.yahoo\.com|search\.brave\.com|yandex\.[a-z]+|baidu\.com|ecosia\.org|startpage\.com)$/
function isSearchPage(host, path, query) {
  const p = path.toLowerCase()
  if (/^scholar\.google\.[a-z.]+$/.test(host)) return p === '/scholar' || ((p === '/' || p === '') && !!query)
  if (SEARCH_ENGINE_RX.test(host)) return /^\/(?:search|url|webhp|html)\/?$/.test(p) || ((p === '/' || p === '') && !!query) || /^search\./.test(host) || /duckduckgo/.test(host)
  if (/(?:^|\.)courtlistener\.com$/.test(host) && (p === '/' || p === '') && /(?:^|&)q=/.test(query)) return true
  const last = p.replace(/\/+$/, '').split('/').pop()
  return !!query && /^(?:search|searchresults?|results?|lucenesearch)(?:\.[a-z]+)?$/.test(last)
}
function webAddress(raw) {
  const s = typeof raw === 'string' ? raw.trim() : ''
  const no = (why, reason = 'not_web_address') => ({ ok: false, reason, why })
  if (!s) return no('empty', 'empty')
  if (s.length > MAX_ADDRESS) return no(`longer than ${MAX_ADDRESS} characters`)
  if (/[\s\p{C}]/u.test(s)) return no('white space or a control character')
  if (/[<>"\\`]/.test(s)) return no('a character that would break a Markdown link')
  const m = s.match(/^(https?):\/\/([^/?#]*)(.*)$/i)
  if (!m) return no(/^(?:\/|~\/|\.{1,2}\/|[A-Za-z]:[\\/])/.test(s) || /^file:/i.test(s) ? 'a local file path' : 'not an http or https address')
  // Tested before any lower-casing: the Kelvin sign lower-cases to a plain 'k'. Same rule as the
  // app's check of a ChatGPT packet's address (CodexFindCiteLink.check).
  if (/[^\x00-\x7f]/.test(m[2])) return no('a host name in characters outside plain ASCII')
  if (m[2].includes('@')) return no('a user name or password in the address')
  const hp = m[2].match(/^([^:]+)(?::(\d{1,5}))?$/)
  const host = hp ? hp[1].toLowerCase().replace(/\.$/, '') : ''
  if (!HOST_RX.test(host)) return no('no valid host name')
  // A port is 1 to 65535 (Codex review, finding 14); five digits alone would allow 70000.
  if (hp[2] !== undefined && !(Number(hp[2]) >= 1 && Number(hp[2]) <= 65535)) return no('a port outside 1 to 65535')
  const path = m[3].split(/[?#]/)[0]
  const query = (m[3].match(/\?([^#]*)/) || ['', ''])[1]
  if (/(?:^|\.)courtlistener\.com$/.test(host) && /^\/+api(?:\/|$)/i.test(path)) return no('the CourtListener API, not a page')
  if (isSearchPage(host, path, query)) return no('a page of search results', 'search_page')
  // Outside the host, a character that is not ASCII is written as its UTF-8 percent escapes.
  const rest = m[3].replace(/[^\x00-\x7f]/gu, (ch) => encodeURIComponent(ch))
  return { ok: true, url: `${m[1]}://${m[2]}${rest}`, host: host.replace(/^www\./, '') }
}
// A DOI becomes https://doi.org/<DOI>, the one built address allowed, and only from a DOI the
// checking agent returned.
function doiAddress(raw) {
  const d = String(raw || '').trim().replace(/^(?:doi:\s*|https?:\/\/(?:dx\.)?doi\.org\/)/i, '')
  // No query, fragment or dot segment: each would make the doi.org address something else.
  if (!/^10\.\d{4,9}\/\S+$/.test(d) || /[?#]|(?:^|\/)\.\.?(?:\/|$)/.test(d)) return { ok: false, reason: 'not_web_address', why: 'not a DOI' }
  return webAddress(`https://doi.org/${d}`)
}
// Markdown escaping. The destination has ( ) [ ] percent-encoded, so it cannot close the link or
// open another; webAddress has already refused < > " \ ` and white space. The text is the host,
// which HOST_RX limits to letters, digits, dots and hyphens; it is escaped anyway.
const DEST_ESCAPES = { '(': '%28', ')': '%29', '[': '%5B', ']': '%5D', '{': '%7B', '}': '%7D', '|': '%7C', '^': '%5E' }
const mdDest = (u) => u.replace(/[()[\]{}|^]/g, (ch) => DEST_ESCAPES[ch])
const mdText = (t) => String(t).replace(/[\\`*_[\]<>()!#|~]/g, (ch) => `\\${ch}`)
const mdLink = (host, url) => `[${mdText(host)}](${mdDest(url)})`
const addressKey = (u) => {
  const m = u.match(/^(https?:\/\/)([^/?#]*)(.*)$/i)
  // the fragment and one final slash do not make another page
  return m ? `${m[1].toLowerCase()}${m[2].toLowerCase()}${m[3].replace(/#.*$/, '').replace(/\/$/, '')}` : u
}
const DOI_NOUN = { article: "the article's DOI", note: "the article's DOI", book: "the book's DOI", other: "the source's DOI" }
const NOT_OPENED_TEXT = 'this run did not open the text'
const NO_TEXT_ADDRESS = 'no usable address was returned for the text this run read'
const NO_LINK = {
  none_returned: 'The checking agent returned no web address for this source.',
  not_web_address: 'The address returned for this source was not a web address.',
  search_page: 'The address returned for this source was a page of search results, not the source.',
  unopened_text: 'The only address returned was for a text the checking agent did not report opening.',
  other_citation: 'The only address held is a search result for a citation that does not match the one verified.',
}
// The search candidate's address belongs to the citation the search returned. The checking agent
// may have corrected that citation (its step 1 says to), so the address is used only when the
// searched work is shown to be the verified work in full (Codex reviews 1 and 2). Anything not
// positively equal gives no link:
//   - a case: the searched citation's own cite (the part before any subsequent history, such as
//     aff'd or cert. denied) has the same volume, reporter and first page as the verified
//     reporter citation, or, when neither has them, the same docket number and court; and the
//     case name before that cite is the verified case name;
//   - an article or note: the same volume, journal and first page when both have them (when only
//     one has them, no); a book has none;
//   - an article, note or book: the verified title, subtitle included, is the searched citation's
//     whole title (after a comma, and followed by a comma, a parenthesis or the end); every
//     author's surname appears before it; the editions are the same (none on both counts);
//   - an 'other' source: the same citation text;
//   - where both show a year, the same year.
// Names and titles are compared after normalising accents, case, '&' for 'and', and punctuation
// other than commas and parentheses (so '*' and '_' of italics are ignored).
const idTokens = (s) => ` ${String(s || '').normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase()
  .replace(/&/g, ' and ').replace(/([,()])/g, ' $1 ').replace(/[^a-z0-9,()]+/g, ' ').replace(/\s+/g, ' ').trim()} `
const nameOf = (s) => idTokens(s).replace(/[,()]/g, ' ').replace(/\s+/g, ' ').trim()
const yearsIn = (s) => [...String(s || '').matchAll(/\b(1[5-9]\d\d|20\d\d)\b/g)].map((m) => m[1])
const sameWhenBoth = (a, b) => !a.length || !b.length || a.some((y) => b.includes(y))
const EDITION_RX = /\b(\d{1,2})(?:st|nd|rd|th|d)\s*ed\b/i
const NAME_SUFFIX_RX = /^(?:jr|sr|ii|iii|iv|et al|eds?|editors?)$/
const surnames = (authors) => String(authors || '').split(/\s*(?:,|;|&|\band\b)\s*/i)
  .map(nameOf).filter((p) => p && !NAME_SUFFIX_RX.test(p)).map((p) => p.split(' ').pop())
const SUBSEQUENT_RX = /[,;]\s*(?:aff[’']?d|affirmed|rev[’']?d|reversed|vacated|cert\.|reh[’']?g|modified|overruled|abrogated|superseded|remanded|dismissed|appeal|on remand|withdrawn|amended|enforced|petition|mandamus|stay)(?![a-z])/i
const ownPart = (s) => { const t = String(s || ''); const m = t.match(SUBSEQUENT_RX); return m ? t.slice(0, m.index) : t }
const firstTriple = (s) => [...String(s || '').matchAll(CITE_TRIPLE)][0]
const tripleKey = (m) => `${m[1]} ${m[2].toLowerCase().replace(/[^a-z0-9]/g, '')} ${m[3]}`
const lastParen = (s) => (String(s || '').match(/\(([^()]*)\)\s*$/) || ['', ''])[1]
const DOCKET_RX = /\bNos?\.\s*([A-Za-z0-9][A-Za-z0-9:.\-–]*[A-Za-z0-9])/
const docketKey = (s) => (String(s || '').match(DOCKET_RX) || ['', ''])[1].toLowerCase().replace(/[^a-z0-9]/g, '')
const courtKey = (s) => nameOf(String(s || '').replace(/\b(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*\.?\s*\d{1,2},?/gi, ' ')
  .replace(/\b(?:1[5-9]\d\d|20\d\d)\b/g, ' '))
function candidateMatches(cand, v) {
  // Subsequent history is a case's; a book or article title may well say 'Appeal' after a comma.
  const cited = v.kind === 'case' ? ownPart(cand.citation) : String(cand.citation || '')
  const citedYears = yearsIn(lastParen(cited))
  if (v.kind === 'case') {
    const a = firstTriple(cited), b = firstTriple(v.reporterCite)
    let at
    if (a && b) {
      if (tripleKey(a) !== tripleKey(b)) return false
      at = a.index
    } else if (a || b) return false
    else {
      const dc = docketKey(cited), cc = courtKey(lastParen(cited))
      if (!dc || dc !== docketKey(v.reporterCite) || !cc || cc !== courtKey(v.courtYear)) return false
      at = cited.search(DOCKET_RX)
    }
    const name = nameOf(v.caseName)
    return !!name && nameOf(cited.slice(0, at)) === name && sameWhenBoth(citedYears, yearsIn(v.courtYear))
  }
  if (v.kind === 'other') {
    const core = (s) => nameOf(String(s || '').replace(/\([^()]*\)\s*$/, ''))
    return !!core(v.citationText) && core(cited) === core(v.citationText) && sameWhenBoth(citedYears, yearsIn(lastParen(v.citationText)))
  }
  const a = firstTriple(cited)
  const b = v.kind === 'book' ? null : firstTriple(`${v.volume || ''} ${v.journal || ''} ${v.firstPage || ''}`)
  if (a && b ? tripleKey(a) !== tripleKey(b) : (a || b)) return false
  const people = surnames(v.authors)
  const title = idTokens(v.title).trim()
  if (!people.length || !title) return false
  const hay = idTokens(cited)
  const at = hay.indexOf(` , ${title} `)
  if (at < 0) return false
  const after = hay.slice(at + title.length + 4)
  if (after && !/^[,(]/.test(after)) return false
  const before = hay.slice(0, at + 1)
  if (!people.every((p) => before.includes(` ${p} `))) return false
  if ((lastParen(cited).match(EDITION_RX) || [])[1] !== (String(v.edition || '').match(EDITION_RX) || [])[1]) return false
  return sameWhenBoth(citedYears, yearsIn(v.year))
}
// Code chooses the link, in this order, taking the first address webAddress accepts:
//   1. textUrl, or url when textUrl is empty and the cite counts as opened: kind text;
//   2. recordUrl, or url when the cite is not opened: kind record;
//   3. the DOI, as https://doi.org/<DOI> (not for a case): kind doi;
//   4. the search candidate's url, if the citation verified is the one the search returned: kind search;
//   5. none, with the reason.
// With kind text, a different acceptable recordUrl is kept as a second link (the Record line).
function chooseLink(v, cand, opened) {
  const str = (x) => (typeof x === 'string' ? x.trim() : '')
  const textUrl = str(v.textUrl), url = str(v.url), recordUrl = str(v.recordUrl)
  const doi = v.kind === 'case' ? '' : str(v.doi)
  const tries = []
  const refused = []
  if (opened) { if (textUrl) tries.push(['textUrl', 'text', textUrl]); else if (url) tries.push(['url', 'text', url]) }
  else if (textUrl) refused.push({ field: 'textUrl', why: 'given for a text the checking agent did not report opening', reason: 'unopened_text' })
  if (recordUrl) tries.push(['recordUrl', 'record', recordUrl])
  if (!opened && url) tries.push(['url', 'record', url])
  if (doi) tries.push(['doi', 'doi', doi])
  if (str(cand.url)) tries.push(['candidate url', 'search', str(cand.url)])
  let chosen = null
  for (const [field, kind, raw] of tries) {
    if (kind === 'search' && !candidateMatches(cand, v)) {
      refused.push({ field, why: 'a search result for a citation that does not match the one verified', reason: 'other_citation' })
      continue
    }
    const w = kind === 'doi' ? doiAddress(raw) : webAddress(raw)
    if (w.ok) { chosen = { kind, url: w.url, host: w.host }; break }
    refused.push({ field, why: w.why, reason: w.reason })
  }
  if (!chosen) {
    const reason = refused.length ? refused[0].reason : 'none_returned'
    return {
      link: { kind: 'none', url: '', host: '', recordUrl: '', recordHost: '', reason, refused: refused.map(({ field, why }) => ({ field, why })) },
      line: `no link. ${NO_LINK[reason] || NO_LINK.not_web_address}`,
    }
  }
  let record = null
  if (chosen.kind === 'text' && recordUrl) {
    const w = webAddress(recordUrl)
    if (w.ok && addressKey(w.url) !== addressKey(chosen.url)) record = w
  }
  const tail = opened ? NO_TEXT_ADDRESS : null
  const words = chosen.kind === 'text' ? 'the text this run read'
    : chosen.kind === 'record' ? `the record that confirmed the citation; ${tail || NOT_OPENED_TEXT}`
      : chosen.kind === 'doi' ? `${DOI_NOUN[v.kind] || DOI_NOUN.other}; ${tail || NOT_OPENED_TEXT}`
        : `the address a search gave; ${tail || 'this run did not open it'}`
  return {
    link: { kind: chosen.kind, url: chosen.url, host: chosen.host, recordUrl: record ? record.url : '', recordHost: record ? record.host : '',
      reason: '', refused: refused.map(({ field, why }) => ({ field, why })) },
    line: `${mdLink(chosen.host, chosen.url)} (${words})`,
  }
}
const fold = (s) => String(s || '')
  .normalize('NFKC')
  .replace(/\[\*{1,3}\d{1,4}\]/g, ' ')
  .replace(/(^|\s)\*{1,3}\d{1,4}(?=\s|$)/g, ' ')
  .replace(/­/g, '')
  .replace(/([A-Za-z])-\s*\n\s*([A-Za-z])/g, '$1$2')
  .replace(/[‘’‚‛′`]/g, "'")
  .replace(/[‐‑‒–—―−]/g, '-')
  .replace(/\s+/g, ' ')
  .trim()
  .toLowerCase()
const TRIM_RX = /^[ \t\r\n]+|[ \t\r\n]+$/g
const quoteHash = (s) => fnv(String(s).replace(TRIM_RX, '')).toString(16).padStart(8, '0')

// Returns {ok, why}. The script, not the agent, decides whether a quotation ships.
function checkQuote(q, rc) {
  const quote = String(q || '').replace(TRIM_RX, '')
  if (!quote) return { ok: false, why: '' }
  if (quote.length > QUOTE_MAX) return { ok: false, why: `longer than ${QUOTE_MAX} characters` }
  // \r and the Unicode line and paragraph separators too: the reader may start a new line at any of them
  if (/[\n\r\u0085\u{2028}\u{2029}"“”]|\p{Cc}/u.test(quote)) return { ok: false, why: 'contains a line break or a double quotation mark' }
  // T22: the reader would make an address inside a quotation clickable, unchecked.
  if (HAS_ADDRESS_RX.test(quote)) return { ok: false, why: 'contains a web address or a Markdown link' }
  if (!rc || typeof rc !== 'object') return { ok: false, why: 'no receipt from the quotation check' }
  if (rc.quote_hash !== quoteHash(quote)) return { ok: false, why: 'the receipt is for different text than the quotation returned' }
  // The status is named only when it is one plain word (it goes into cites[].quotationCheck).
  if (!['verbatim', 'normalized'].includes(rc.status)) return { ok: false, why: `the quotation check reported ${!rc.status ? 'no status' : /^[a-z_]{1,24}$/.test(rc.status) ? rc.status : 'a status it does not use'}` }
  if (!fold(rc.match_excerpt).includes(fold(quote))) return { ok: false, why: 'the quotation is not inside the matched source passage' }
  return { ok: true, why: `confirmed by verify_quotes.py (${rc.status})` }
}

const firstPageOf = (v) => {
  const m = String(v.kind === 'case' ? v.reporterCite || '' : v.firstPage || '').match(/(\d+)\s*$/)
  return m ? Number(m[1]) : null
}

function renderCitation(v, pin) {
  const k = v.kind
  const pinPart = pin ? `, ${pin}` : ''
  if (k === 'case') {
    let s = `*${v.caseName.trim()}*, ${v.reporterCite.trim()}${pinPart} (${v.courtYear.trim()})`
    const part = v.opinionPart
    if (part === 'plurality') s += ' (plurality opinion)'
    else if ((part === 'concurrence' || part === 'dissent') && (v.opinionAuthor || '').trim())
      s += ` (${v.opinionAuthor.trim()}, J., ${part === 'dissent' ? 'dissenting' : 'concurring'})`
    if ((v.subsequentHistory || '').trim()) s += `, ${v.subsequentHistory.trim().replace(/[.,;]+$/, '')}`
    return s
  }
  if (k === 'article' || k === 'note') {
    const au = (v.authors || '').trim()
    const lead = k === 'note' && !/\bNote\b|\bComment\b/.test(au) ? `${au ? au + ', ' : ''}Note` : au
    return `${lead}, *${v.title.trim()}*, ${v.volume.trim()} ${v.journal.trim()} ${v.firstPage.trim()}${pinPart} (${v.year.trim()})`
  }
  if (k === 'book') return `${v.authors.trim()}, *${v.title.trim()}*${pin ? ' ' + pin : ''} (${(v.edition || '').trim() ? v.edition.trim() + ' ' : ''}${v.year.trim()})`
  return (v.citationText || '').trim()
}
const missingFields = (v) => {
  const need = v.kind === 'case' ? ['caseName', 'reporterCite', 'courtYear']
    : (v.kind === 'article' || v.kind === 'note') ? ['title', 'volume', 'journal', 'firstPage', 'year'].concat(v.kind === 'article' ? ['authors'] : [])
      : v.kind === 'book' ? ['authors', 'title', 'year'] : ['citationText']
  return need.filter((f) => !String(v[f] || '').trim())
}

// Every agent field the entry prints, and how each is made safe (audited 2026-12-11, T22 review):
//   rendered into the citation line, cleaned here: CITATION_FIELDS below;
//   pincite: kept only when it is a page reference (PIN_RX), else dropped;
//   paraphrase, fit, shortfall, basis, treatment: scrub (one line, no address, no other reporter cite);
//   quote: checkQuote (no line break, control character, double quotation mark or address);
//   signal: one of SIGNALS; opinionPart: compared with fixed values only, never printed as given;
//   the classifier's reason: oneLine.
//   The quotation receipt (audited 2026-12-11, Codex reviews 1 and 2): page is printed only as a
//   whole number from the work's first page to 399 pages after it, and only as a single page;
//   page_end is not read, because the run holds no last page to check it against. pincite_ok is only compared with
//   false; quote_hash only compared with the hash of the quotation; match_excerpt only searched
//   for the quotation; status only compared with verbatim and normalized, and named in
//   cites[].quotationCheck only when it is one plain word. id, text_from, source and
//   source_sha256 are not read.
//   The search candidate's citation goes only into `dropped`, which the entry does not print.
const CITATION_FIELDS = ['caseName', 'reporterCite', 'courtYear', 'subsequentHistory', 'authors', 'title', 'volume', 'journal',
  'firstPage', 'year', 'edition', 'citationText', 'opinionAuthor']
const LINE_START_FIELDS = ['authors', 'citationText']
// A pincite is pages: numbers, ranges and commas, then optionally a note ('n.3', '& nn.3-4');
// or paragraphs ('¶ 12', 'para. 12'). Anything else is not printed.
const PIN_PAGES = '\\d{1,5}(?:\\s?[-–—]\\s?\\d{1,5})?(?:,\\s?\\d{1,5}(?:\\s?[-–—]\\s?\\d{1,5})?)*'
const PIN_RX = new RegExp(`^(?:${PIN_PAGES}(?:\\s?(?:&\\s?)?nn?\\.\\s?\\d{1,4}(?:\\s?[-–—]\\s?\\d{1,4})?)?|(?:¶¶?|paras?\\.)\\s?${PIN_PAGES})$`)
const SUPPORT_RANK = { squarely: 0, partially: 1, unknown: 2 }
const judged = []   // delivered-eligible cites
const dropped = []  // {citation, lane, reason}
let notChecked = 0
function judge(x) {
  const { lane, cand, slot, res } = x
  if (!res.value) {
    notChecked++
    if (res.failure === 'died') degradation.push('One candidate could not be checked: its verification agent failed twice. It is not delivered.')
    else if (res.failure === 'cap') degradation.push(`The agent cap (${MAX_AGENT_STARTS} agent starts per run) stopped the verification of one candidate, or its retry. It is not delivered.`)
    else degradation.push('The token budget ran out before one candidate was verified. It is not delivered.')
    return
  }
  const v = { ...res.value }
  // T22: the citation line stays plain text. An address or a Markdown link in a field the
  // citation is rendered from is taken out (a web source's citationText often ends in its URL;
  // the link goes on the Source line instead).
  // A line break in any of them is a space, so a field cannot add a line or a heading (A3).
  for (const f of CITATION_FIELDS) {
    if (typeof v[f] === 'string') {
      const before = v[f].replace(/\s+/g, ' ')
      v[f] = oneLine(before)
      if (v[f] !== before.trim()) v[f] = v[f].replace(/[\s,;:]+$/, '')
    }
  }
  // These fields begin a citation line, where '[label]: dest' would be a Markdown definition
  // (it would vanish, and make every '[label]' a link). One space makes it ordinary text.
  for (const f of LINE_START_FIELDS) {
    if (typeof v[f] === 'string') v[f] = v[f].replace(/^(\[[^\]\n]{1,256}\]):/, '$1 :')
  }
  if (v.kind === 'note') v.studentNote = true
  if (v.studentNote && v.kind === 'article') v.kind = 'note'
  if (v.exists !== true) { dropped.push({ citation: cand.citation, lane, reason: 'existence could not be confirmed (lookup and name search)' }); return }
  if (v.supports === 'no') { dropped.push({ citation: cand.citation, lane, reason: 'the source does not support the proposition' }); return }
  // A lane delivers its own kind of authority (2026-11-23). The first live run, asked for cases
  // only, delivered a Department of Justice manual page it had not opened, with a fit line saying
  // it was not authority. A cases lane ships cases; a scholarship lane ships no cases; and an
  // 'other' source that was never opened rests on search results alone, which is not existence
  // confirmed from the source.
  if (lane === 'cases' && v.kind !== 'case') { dropped.push({ citation: cand.citation, lane, reason: 'not a case (this lane delivers cases only)' }); return }
  if (lane === 'scholarship' && v.kind === 'case') { dropped.push({ citation: cand.citation, lane, reason: 'a case, not scholarship (this lane delivers scholarship only)' }); return }
  if (v.kind === 'other' && v.opened !== true) { dropped.push({ citation: cand.citation, lane, reason: 'the source could not be opened, so its existence rests on search results only' }); return }
  const miss = missingFields(v)
  if (miss.length) { dropped.push({ citation: cand.citation, lane, reason: `the citation could not be assembled (missing ${miss.join(', ')})` }); return }

  // Quotation: shipped only on a valid receipt; otherwise the paraphrase.
  const qc = checkQuote(v.quote, v.quoteReceipt)
  let pin = String(v.pincite || '').replace(/\s+/g, ' ').trim()
  const pinRefused = !!pin && !PIN_RX.test(pin)
  if (pinRefused) pin = ''
  let pinSeen = v.pinciteSeen === true && !!pin
  let opened = v.opened === true
  let pinNote = ''
  if (qc.ok) {
    opened = true
    const rc = v.quoteReceipt
    const fp = firstPageOf(v)
    // The verifier reads printed pages off the text's own page markers. Use the page where the
    // quotation starts when it falls within 400 pages of the work's first page (a parallel
    // reporter's star pages would not) and the agent's pin is missing or outside it. Only that
    // single page: the run holds no last page for the work, so a receipt's page_end cannot be
    // checked against one and is not used (Codex review 2).
    if (Number.isInteger(rc.page) && fp != null && rc.page >= fp && rc.page < fp + 400 && (!pinSeen || rc.pincite_ok === false)) {
      pin = String(rc.page); pinSeen = true; pinNote = 'pincite read from the source text\'s page markers'
    }
  }
  const supportsOk = v.supports === 'squarely' || v.supports === 'partially'
  const full = v.kind !== 'other' && opened && supportsOk && pinSeen
  const level = full ? 'verified' : 'partial'
  const deliveredPin = full ? pin : ''
  const paraphrase = scrub(v.paraphrase)
  const support = qc.ok ? { type: 'quotation', text: String(v.quote).replace(TRIM_RX, '') } : { type: 'paraphrase', text: paraphrase }
  const quotationCheck = !String(v.quote || '').trim() ? 'no quotation proposed'
    : qc.ok ? qc.why : `proposed quotation not confirmed (${qc.why}); paraphrase given instead`
  const basisBits = [scrub(v.basis).replace(/[.;,\s]+$/, '') || (opened ? 'source opened' : 'existence confirmed only')]
  if (!full) basisBits.push(opened ? (supportsOk ? (pinRefused ? 'the pincite returned was not a page reference, so none is given' : 'no pincite seen, so none is given') : 'support not established') : 'source not opened, so no pincite')
  if (pinNote && full) basisBits.push(pinNote)
  if (qc.ok) basisBits.push('quotation checked by script against the fetched text')
  const isCase = v.kind === 'case'
  const treatment = isCase
    ? (v.treatmentChecked === true && scrub(v.treatment) ? scrub(v.treatment) : 'Treatment not checked.')
    : 'Treatment not checked (scholarship).'
  let fit = scrub(v.fit)
  if (isCase && ['concurrence', 'dissent', 'plurality'].includes(v.opinionPart)) fit = `${fit ? fit + ' ' : ''}The supporting passage is in a ${v.opinionPart === 'plurality' ? 'plurality opinion' : v.opinionPart}, not the majority.`.trim()
  const chosenLink = chooseLink(v, cand, opened)
  judged.push({
    lane, slot, order: x.order,
    kind: v.kind,
    citation: renderCitation(v, deliveredPin),
    shortName: isCase ? `*${v.caseName.trim()}*` : v.kind === 'other' ? (v.citationText || '').trim().slice(0, 60) : `*${v.title.trim()}*`,
    pincite: deliveredPin,
    url: chosenLink.link.url,
    link: chosenLink.link,
    sourceLine: chosenLink.line,
    support,
    paraphrase,
    quotationCheck,
    fit,
    supports: supportsOk ? v.supports : 'unknown',
    shortfall: scrub(v.shortfall),
    verification: { level, basis: basisBits.filter(Boolean).join('; ') },
    treatment,
    treatmentChecked: isCase && v.treatmentChecked === true,
    studentNote: !!v.studentNote,
    venueTier: Number.isInteger(v.venueTier) ? v.venueTier : (Number.isInteger(cand.venueTier) ? cand.venueTier : 2),
    signal: SIGNALS.includes(v.signal) ? v.signal : '',
    opinionPart: v.opinionPart || (isCase ? 'majority' : 'n/a'),
    key: citeKey(renderCitation(v, '')),
  })
}

phase('Verify')
verifications.sort((a, b) => LANES.indexOf(a.lane) - LANES.indexOf(b.lane) || a.order - b.order)
for (const x of verifications) judge(x)

// One top-up round when drops leave fewer than MIN_CITES. Required lanes with nothing yet go first.
// Two candidates that turn out to be the same authority (a corrected cite, say) count once.
let duplicatesMerged = 0
const dedupe = () => {
  const seen = new Set()
  const out = []
  for (const j of judged) { if (seen.has(j.key)) { duplicatesMerged++; continue } seen.add(j.key); out.push(j) }
  judged.length = 0; judged.push(...out)
}
dedupe()
let leftovers = []
for (const lane of LANES) {
  const st = laneState[lane]
  if (st) leftovers.push(...st.candidates.slice(st.picked).map((c, i) => ({ lane, c, i: st.picked + i })))
}
if (judged.length < MIN_CITES && leftovers.length) {
  const hasLane = (l) => judged.some((j) => j.lane === l)
  leftovers.sort((a, b) => (hasLane(a.lane) ? 1 : 0) - (hasLane(b.lane) ? 1 : 0) || LANES.indexOf(a.lane) - LANES.indexOf(b.lane) || a.i - b.i)
  let n = Math.min(TOPUP_CAP, leftovers.length, MIN_CITES - judged.length + 1)
  const allowed = verifySlotsLeft()
  if (n > allowed) { budgetCutVerify += n - allowed; n = allowed }
  const picks = leftovers.slice(0, n)
  leftovers = leftovers.slice(n)
  log(`Only ${judged.length} candidate(s) survived verification; verifying ${picks.length} more.`)
  const before = verifications.length
  await parallel(picks.map((p) => async () => {
    const slot = `${p.lane[0]}${p.i + 1}`
    const res = await verifyOne(p.lane, p.c, slot)
    verifications.push({ lane: p.lane, cand: p.c, slot, order: p.i, res })
  }))
  const fresh = verifications.slice(before).sort((a, b) => LANES.indexOf(a.lane) - LANES.indexOf(b.lane) || a.order - b.order)
  for (const x of fresh) judge(x)
  dedupe()
}
if (judged.length < MIN_CITES && leftovers.length) {
  degradation.push(`Fewer than ${MIN_CITES} authorities survived verification, and ${leftovers.length} further candidate${leftovers.length === 1 ? ' was' : 's were'} not checked because of the verification cap (${VERIFY_CAP} plus ${TOPUP_CAP} in one top-up round).`)
}
if (budgetCutVerify) degradation.push(`The token budget stopped ${budgetCutVerify} planned verification${budgetCutVerify === 1 ? '' : 's'}.`)
// Each agent the cap stopped is reported where it was stopped (classifier, search, verification).
if (capCut.length) log(`Agent cap reached: ${capCut.join(', ')} did not start.`)

// ---- 5. assemble -------------------------------------------------------------------------
phase('Assemble')
const LANE_PRIORITY = (lane) => LANES.indexOf(lane)
const ranked = judged.slice().sort((a, b) =>
  (a.studentNote ? 1 : 0) - (b.studentNote ? 1 : 0) ||
  (a.verification.level === 'verified' ? 0 : 1) - (b.verification.level === 'verified' ? 0 : 1) ||
  SUPPORT_RANK[a.supports] - SUPPORT_RANK[b.supports] ||
  LANE_PRIORITY(a.lane) - LANE_PRIORITY(b.lane) ||
  (a.lane === 'scholarship' ? a.venueTier - b.venueTier : 0) ||
  a.order - b.order)
const delivered = ranked.slice(0, MAX_DELIVER)
const surplus = ranked.length - delivered.length

const cites = delivered.map((j, i) => ({
  rank: i + 1,
  kind: j.kind,
  lane: j.lane,
  citation: j.citation,
  pincite: j.pincite,
  url: j.url,
  link: j.link,
  support: j.support,
  paraphrase: j.paraphrase,
  quotationCheck: j.quotationCheck,
  fit: j.fit,
  supports: j.supports,
  verification: j.verification,
  treatment: j.treatment,
  studentNote: j.studentNote,
  signal: j.signal,
  opinionPart: j.opinionPart,
}))

// Gaps: honest statements built from the fields. They name only authorities in `cites`.
const gaps = []
for (const lane of LANES) {
  const mine = cites.filter((c) => c.lane === lane)
  const dropN = dropped.filter((d) => d.lane === lane).length
  if (!mine.length) {
    gaps.push(`No ${LANE_WORD[lane]} could be verified for this proposition${dropN ? ` (${dropN} candidate${dropN === 1 ? '' : 's'} failed verification)` : ''}.`)
  } else if (!mine.some((c) => c.supports === 'squarely')) {
    const closest = delivered.find((j) => j.lane === lane)
    const rank = cites.find((c) => c.lane === lane).rank
    gaps.push(`No ${LANE_WORD[lane]} found squarely supports the proposition as stated. The closest is ${closest.shortName} (no. ${rank})${closest.shortfall ? `: ${closest.shortfall.replace(/[.\s]+$/, '')}` : ''}.`)
  }
}
if (cites.length && !cites.some((c) => c.verification.level === 'verified')) gaps.push('None of the authorities below was confirmed at a pincite; each is partially verified and carries no pincite.')
if (cites.some((c) => c.studentNote)) gaps.push('A student note is included only because nothing better was found; it is marked below.')

const counts = {
  candidatesFound: LANES.reduce((n, l) => n + ((laneState[l] && laneState[l].candidates.length) || 0), 0),
  checked: verifications.length - notChecked,
  verifiedInFull: cites.filter((c) => c.verification.level === 'verified').length,
  partiallyVerified: cites.filter((c) => c.verification.level === 'partial').length,
  dropped: dropped.length,
  notChecked,
  delivered: cites.length,
  verifiedNotDelivered: surplus,
  duplicatesMerged,
  quotationsConfirmed: cites.filter((c) => c.support.type === 'quotation').length,
  linked: cites.filter((c) => c.link.kind !== 'none').length,
  unlinked: cites.filter((c) => c.link.kind === 'none').length,
  agentStarts: starts,
  agentCap: MAX_AGENT_STARTS,
}

// The footnote-ready entry, rendered here from the fields above (no model writes it).
const TYPE_LABEL = { cases: 'cases', scholarship: 'scholarship', both: 'cases and scholarship' }
const entryLines = []
// The entry starts with the cites. The proposition is the heading (or the user's own message),
// and how the authority type was chosen is a note at the end, beside the checking counts.
if (cites.length) {
  for (const [i, c] of cites.entries()) {
    const paren = c.support.type === 'quotation' ? ` (“${c.support.text}”)` : (c.support.text ? ` (${c.support.text.replace(/[.\s]+$/, '')})` : '')
    // The citation line stays plain, so it pastes cleanly into a draft; the link is on the
    // Source line under it, always present, saying what it is or why there is none (T22).
    entryLines.push(`${c.rank}. ${c.citation}${paren}.`)
    entryLines.push(`   - Source: ${delivered[i].sourceLine}`)
    if (c.link.recordUrl) entryLines.push(`   - Record: ${mdLink(c.link.recordHost, c.link.recordUrl)}`)
    if (c.studentNote) entryLines.push('   - Student note: last resort; cited only because nothing better was found.')
    if (c.fit) entryLines.push(`   - Fit: ${c.fit}`)
    entryLines.push(`   - Verification: ${c.verification.level === 'verified' ? 'verified in full' : 'partially verified'}; ${c.verification.basis}.`)
    if (c.support.type === 'paraphrase' && c.quotationCheck.startsWith('proposed quotation not confirmed')) entryLines.push('   - The parenthetical is a paraphrase: a proposed quotation could not be confirmed against the source text.')
    entryLines.push(`   - Treatment: ${c.treatment}`)
    if (c.signal) entryLines.push(`   - Signal (tentative): ${c.signal === 'none' ? 'none (direct support)' : `*${c.signal}*`}`)
  }
  entryLines.push('')
} else {
  entryLines.push('No authority could be verified for this proposition.', '')
}
if (gaps.length) entryLines.push(`**Gaps:** ${gaps.join(' ')}`, '')
if (degradation.length) entryLines.push(`**Limits of this run:** ${degradation.join(' ')}`, '')
entryLines.push(`*Authority type: ${TYPE_LABEL[authorityType]} (${authorityTypeBasis.replace(/["“”*]/g, "'")}).*`, '')
if (ACROSS && LANES.includes('cases')) entryLines.push('*Breadth: cases from more than one line of authority were preferred over cases that only follow the leading one.*', '')
entryLines.push(`*Checked: ${counts.candidatesFound} candidates found; ${counts.verifiedInFull} verified in full, ${counts.partiallyVerified} partially verified, ${counts.dropped} dropped${counts.notChecked ? `, ${counts.notChecked} not checked` : ''}.${cites.length ? ` ${counts.linked} of ${cites.length} ${cites.length === 1 ? 'cite carries' : 'cites carry'} a link to the source.` : ''} Open-web sources only; no Westlaw, Lexis, KeyCite or Shepard's.*`)
const entry = entryLines.join('\n') + '\n'

const exitState = degradation.length ? 'complete_with_limits' : 'complete'
log(`Done: ${cites.length} cite(s) delivered, ${dropped.length} dropped, exit ${exitState}.`)

// `entry` comes early so a completion notice that cuts a long result still carries it whole.
return {
  proposition: PROPOSITION,
  authorityType,
  authorityTypeBasis,
  exitState,
  degradation,
  entry,
  gaps,
  counts,
  cites,
  dropped,
}

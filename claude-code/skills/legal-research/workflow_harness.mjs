// Offline harness for legal-research.workflow.js (2026-11-15 review): runs the whole pipeline
// with STUBBED agents and prints what reached the Draft and Finalize prompts and the result.
// test_workflow_pipeline.py drives it. Nothing here touches the network or a model.
//
//   node workflow_harness.mjs <workflow.js> <scenario> [output tokens already spent this turn] [extra args as JSON]
//
// A scenario may join several of the names below with "+", e.g. "refuted+revise-dead". The extra
// args are merged into the workflow's args: {"finalizeModel":"opus"}, {"escalate":false}.
//
// Baseline: 4 survey vectors x 10 candidates, triage picks as many as it is asked for (12 lean) and
// ranks as many backups, every reader opens its source and
// reports two authorities it relies on, the draft cites one load-bearing and one ordinary case.
// Scenarios (what the stubbed agents do differently):
//   seeded-query   Scope plans a query for v2 that carries two prices, the v3 scout reports two
//                  queries with figures in them, and v4 is the other-side lane
//   no-queries     no scout reports the queries it ran
//   triage-null    the triage agent dies (agent() returns null)
//   triage-dupes   the triage agent returns repeated and out-of-range indices
//   dead-read      the reader for triage's first pick dies twice
//   flaky-read     that reader dies once, then answers
//   dead-survey    the first survey vector dies twice
//   refuted        (deep) all three panel voters refute the load-bearing authority
//   treatment      (deep) voters 1-2 report no negative treatment, voter 3 reports an overruling
//   correction     (deep) one voter proposes a different citation; two find it accurate
//   correction-majority  (deep) two voters propose the same corrected citation
//   foreign-index  ten cited authorities (two cite-check chunks); the first chunk's agent also returns
//                  "verified" under index 9, which the second chunk was given and could not confirm
//   many-cites     the draft cites 44 authorities (six cite-check chunks)
//   costly-draft   the Draft agent spends 150k output tokens
//   runaway-draft  the Draft agent spends 360k output tokens
// Read budget (1.6.26):
//   paywalled      readers cannot open any source from vector v1 (opened=false), which is ten of
//                  triage's twelve picks
//   paywalled-backup  (with paywalled) three of the backups read in the first replacement round
//                  cannot be opened either
//   all-paywalled  no reader can open anything
//   costly-reads   every reader spends 20k output tokens
//   many-issues    Scope declares six issues
//   budget-1m      the user set a 1,000k budget (budget.total)
//   was-read       the draft cites a source a reader opened; the checker reports citation-only
//   read-pin       (with was-read) the reader returns its citation with a pincite, a parallel cite and
//                  an opinion parenthetical, which the draft's citation does not carry
//   read-other     (with was-read) the reader returns a different case in the same volume
// Finalize as edits (2026-11-16). The stub draft is a short memo with real sentences, and the
// Finalize stub returns edits plus the two appendix sections instead of a retyped memo:
//   gapfill        the draft flags a missing authority and the gap-fill agent retrieves it
//   gapfill-unverified  (with gapfill) the cite-checker examines the gap-fill authority and cannot confirm it
//   gapfill-skipped     (with gapfill) the cite-checker runs no check on it and returns "unverified", examined=false
//   unread-skipped      the cite-checker runs no check on a cited authority the run did NOT read
//   calibrate      (deep) the calibration reviewer returns one edit
//   revise-dead    the session-model call-in dies twice
//   edit-miss      Finalize's edit misquotes the memo; the repair round restates it correctly
//   edit-unfixable ... and the repair round misquotes it again
//   edit-tolerant  the find text differs from the memo only in whitespace and quote style
//   edit-ambiguous the find text occurs twice; the repair round sets all:true
//   edit-shrink    the edit deletes most of the memo
//   no-limits      Finalize returns an empty Limits section, twice (treated as a dead pass: the run
//                  returns the draft with a Limits section written in code)
// Sources the question names (2026-11-30):
//   must-read      Scope names two sources: one the survey did not find (an OLC opinion) and one
//                  it did (Case v3-9, which triage does not pick)
//   must-paywalled (with must-read) the reader cannot open the OLC opinion
//   must-other     (with must-read) the reader of the OLC opinion opens a different document and says so
//   must-same      (with must-read) triage reports that candidate 5 is the OLC opinion
//   named-retry-ok (with must-paywalled or must-other) the second reader of the OLC opinion reads it in full
//   must-partial   (with must-read) the first reader of the OLC opinion reads three of its nine pages
// How a source was read, and footnotes (2026-11-30, after the first live run):
//   analysis-read  every reader reports that it knew its source only through an analysis tool
//   footnotes      the draft's notes are labelled 7 and 2a, out of order, with a cross-reference
// Reliability (2026-11-30, second round):
//   passages       every reader returns two passages with speakers, and keeps a text file
//   windows-text   (with passages) the text files are Windows paths, in turn C:/..., C:\..., a relative
//                  name and a drive-relative C:name (1.6.47)
//   later-history  the cite-checker reports a later order vacating Alpha's judgment, unread
//   history-dup    (with later-history) the checker reports the same order, in other words, for Gamma too
//   history-vague (with later-history) the checker reports that order twice more, without a docket number and with only a year
//   history-dead   (with later-history) the agent sent to read that order cannot open it
// Read what the draft cites (args.readCited, 2026-11-30). The baseline draft cites two cases no
// reader opened (Alpha, load-bearing, and Gamma); with readCited set a reader opens each one in
// scope after the draft and reports that the source supports the memo's statement:
//   cited-nosupport   the reader of Alpha reports that the source does not support it
//   cited-paywalled   the post-draft readers cannot open anything
//   cited-other       the reader of Alpha comes back with a different reporter cite
// Links (1.6.44, T22). In every links-* scenario each reader reports the address it read,
// https://example.org/read/<v1-N>, and the draft is one of the memos in LINK_DRAFTS below:
//   links          Case v1-0 linked on its name to its reader's address; Case v1-1 cited with no link
//                  though the run holds its address; a book the run holds no address for; an
//                  invented inline link and an invented bare address
//   links-all      every authority linked to an address the run holds
//   links-plain    the links-all memo with no links
//   links-keys     four links whose addresses differ from the readers' in form only (http, www,
//                  case, final slash; another CourtListener slug; a DOI's case; a fragment), and one
//                  that is a different page
//   links-cap      a Caselaw Access Project link for a U.S. Reports cite the memo gives, and one for
//                  a cite it does not
//   links-code     addresses in a code span and in a fenced block, one of them held
//   links-verdict  Alpha linked to a CourtListener page that only its cite-check verdict reported
//   links-drafturl the same link, given only in the Draft's own citedAuthorities url
//   links-structure  links in a footnote, a table row and the Table of Authorities, nested links,
//                  an image, a local file link and a Zotero link
//   links-bundle   readers of v1-5 and v1-6 report a local path, and a DOI with no url
//   links-reasons  the draft also cites a Zotero item with no address and a local file, both found
//                  by the survey and not read
//   links-toa-body the links-plain memo with its own Table of Authorities in the body, linking Case v1-1
//   links-dropped  the links-all memo, with a third authority in citedAuthorities that the memo does not name
//   links-twice    (with links-structure) the workflow runs a second time on the memo the first run
//                  returned: the check must change nothing more
//   links-spec     the draft, citedAuthorities and Finalize's answer come from the JSON in the
//                  LINKS_SPEC environment variable (1.6.44 review): memo, cites (a citation, or an
//                  object merged into the entry), readUrls ({ 'v1-0': url }), verdictUrls
//                  ({ text in the checker's line: url }), unverified ([text in the checker's line]:
//                  that verdict is 'unverified'), surveyUrls ({ 'v1-0': url }: what the survey
//                  agent reports), toa, edits, limits
// An earlier memo (args.priorMemo, 1.6.48). Every prior-memo* scenario passes PRIOR as priorMemo and
// its folder as projectDir, so the local-corpus sweep runs too:
//   prior-memo          the check agent reports the file readable, its hash, its title and three
//                       authorities: one the survey also finds (Case v2-3), one it does not, and the
//                       memo's own title (which must be left out); the local-corpus sweep reports the
//                       earlier memo itself and one other local file
//   prior-memo-missing  the check agent reports that prior_memo.py found no file
//   prior-memo-dead     the check agent dies twice
//   prior-memo-nohash   the check agent says it read the file but gives no SHA-256
//   prior-memo-must     (with prior-memo) Scope lists the earlier memo in mustRead
//   prior-memo-cited    (with prior-memo) the Draft lists the earlier memo in citedAuthorities (by
//                       title, and by path) and in missingAuthorities, and cites the authority only
//                       the earlier memo had
//   prior-memo-textfile (with prior-memo) the reader of Case v1-0 says the text it kept is the
//                       earlier memo
//   prior-memo-read     (with prior-memo) triage picks the earlier memo's authorities first
import fs from 'node:fs'
const [,, wfPath, scenario = 'baseline', spent0 = '0', extra = '{}'] = process.argv
const has = (name) => scenario.split('+').includes(name)
// windows-text: the prefixes the readers' text files take in turn (1.6.47).
const WINDOWS_TEXT = ['C:/Users/me/lr-x-', 'C:\\Users\\me\\lr-x-', 'lr-x-', 'C:lr-x-']
let windowsTextN = 0
const src = fs.readFileSync(wfPath, 'utf8').replace(/^export const meta/m, 'const meta')
const fn = new Function('args', 'budget', 'agent', 'parallel', 'phase', 'log', 'pipeline', `return (async () => { ${src} })()`)
const deep = ['refuted', 'treatment', 'correction', 'correction-majority', 'calibrate'].some(has)
const PRIOR = '/Users/someone/AI Memos/Earlier Memo on Remedies.md'
const PRIOR_MODE = scenario.split('+').some((x) => x.startsWith('prior-memo'))
const args = { question: 'Q', mode: 'caselaw', deep, asOfDate: '2026-11-15', ...(PRIOR_MODE ? { priorMemo: PRIOR, projectDir: '/Users/someone/AI Memos' } : {}), ...JSON.parse(extra) }
let spent = Number(spent0)
const budget = has('budget-1m')
  ? { spent: () => spent, total: 1_000_000, remaining: () => Math.max(0, 1_000_000 - spent) }
  : { spent: () => spent, total: null, remaining: () => Infinity }
const labels = []
const logs = []
const calls = {}
let finalPrompt = ''
let draftPrompt = ''
let readPrompt = ''
const readPrompts = []
const citedReadPrompts = []
const namedRetryPrompts = []
const verifyPrompts = []
const historyPrompts = []
let triagePrompt = ''
let revisePrompt = ''
let repairPrompt = ''
const optsByLabel = {}
const prompts = []
// A memo with real sentences, so edits have something to find. "The rule is settled." occurs twice.
const DRAFT = [
  '# Memo', '',
  '## Brief Answer', 'The rule is settled. Alpha v. Beta, 500 U.S. 1 (1991), controls.', '',
  '## Discussion',
  'Alpha v. Beta, 500 U.S. 1 (1991), held that \u201cthe rule applies.\u201d',
  'Gamma v. Delta, 501 U.S. 2 (1992), is to the same effect.',
  'The record is thin on remedies. [GAP: Needed v. Case]', '',
  '## Conclusion', 'The rule is settled.',
].join('\n')
const TOA = '## Table of Authorities\n| Authority | Validation |\n|---|---|\n| Alpha v. Beta | checked |'
const LIMITS = '## Limits of this research\nOpen-web sources only.'
const parallel = async (fns) => Promise.all(fns.map((f) => f().catch(() => null)))
const candidate = (v, i) => `Case ${v}-${i}, ${100 + i} U.S. ${v.slice(1)}${i} (1990)`
const LINKS_MODE = scenario.split('+').some((x) => x.startsWith('links'))
const BOOK = 'Avery Cole, *A Book of Invented Things* (1990)'
const ZOTERO_ITEM = 'Robin Hart, *An Invented Treatise on Remedies* (1991)'
const LOCAL_ITEM = 'Local memo: *Notes on Invented Remedies*'
let SECOND_DRAFT = null // links-twice: the first run's memo, given back as the draft
// The spec arrives in a file named by LINKS_SPEC_FILE: Linux refuses to start a program with a
// single argument or environment string over 128 KB, and one links test is larger than that.
const SPEC = has('links-spec') ? JSON.parse(process.env.LINKS_SPEC_FILE ? fs.readFileSync(process.env.LINKS_SPEC_FILE, 'utf8') : (process.env.LINKS_SPEC || '{}')) : null
// What each reader reports as the address it read, in a links-* scenario.
const readUrl = (cit) => {
  const id = (cit.match(/^Case (v\d-\d+),/) || [])[1]
  if (!id) return {}
  if (SPEC && SPEC.readUrls && id in SPEC.readUrls) return { url: SPEC.readUrls[id] }
  if (has('links-keys')) {
    if (id === 'v1-0') return { url: 'https://www.example.org/read/v10' }
    if (id === 'v1-1') return { url: 'https://www.courtlistener.com/opinion/12345/case-v1-1/' }
    if (id === 'v1-2') return { url: '', doi: '10.1234/Synthetic.ABC' }
    if (id === 'v1-3') return { url: 'https://example.org/read/v13' }
  }
  if (has('links-bundle')) {
    if (id === 'v1-5') return { url: '/Users/someone/Research/case-v1-5.pdf' }
    if (id === 'v1-6') return { url: '', doi: '10.5555/Invented.6' }
  }
  return { url: 'https://example.org/read/' + id.replace('-', '') }
}
const LINK_DRAFTS = {
  links: {
    memo: ['# Invented Doctrine of Remedies', '', '## Brief Answer',
      'The rule is settled in [*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990).', '',
      '## Discussion',
      '*Case v1-1*, 101 U.S. 11 (1990), is to the same effect. Avery Cole, *A Book of Invented Things* 12 (1990), agrees. See also [the commentary](https://invented.example.net/commentary) and https://example.gov/made-up.', '',
      '## Conclusion', 'The rule is settled.'].join('\n'),
    cites: [candidate('v1', 0), candidate('v1', 1), BOOK],
  },
  'links-all': {
    memo: ['# Invented Doctrine of Remedies', '', '## Brief Answer',
      'The rule is settled in [*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990).', '',
      '## Discussion', '[*Case v1-1*](https://example.org/v11), 101 U.S. 11 (1990), is to the same effect.', '',
      '## Conclusion', 'The rule is settled.'].join('\n'),
    cites: [candidate('v1', 0), candidate('v1', 1)],
  },
  'links-keys': {
    memo: ['# Invented Doctrine of Remedies', '', '## Discussion',
      '[*Case v1-0*](http://Example.org/read/v10/), 100 U.S. 10 (1990); [*Case v1-1*](https://courtlistener.com/opinion/12345/other-words/), 101 U.S. 11 (1990); [*Case v1-2*](https://doi.org/10.1234/synthetic.abc), 102 U.S. 12 (1990); [*Case v1-3*](https://example.org/read/v13#p5), 103 U.S. 13 (1990); [*Case v1-4*](https://example.org/read/v14x), 104 U.S. 14 (1990). The point is to the same effect.'].join('\n'),
    cites: [0, 1, 2, 3, 4].map((i) => candidate('v1', i)),
  },
  'links-cap': {
    memo: ['# Invented Doctrine of Remedies', '', '## Discussion',
      '[*Case v1-4*](https://static.case.law/us/104/html/0014-01.html), 104 U.S. 14 (1990), is to the same effect. So is [*Omega v. Psi*](https://static.case.law/us/999/html/0001-01.html).'].join('\n'),
    cites: [candidate('v1', 4)],
  },
  'links-code': {
    memo: ['# Invented Doctrine of Remedies', '', '## Discussion',
      'The rule is settled in [*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990). The docket page is `https://invented.example.net/code`. Case v1-1, 101 U.S. 11 (1990), is to the same effect.', '',
      '```text', '[*Case v1-1*](https://example.org/read/v11) https://invented.example.net/fenced', '```'].join('\n'),
    cites: [candidate('v1', 0), candidate('v1', 1)],
  },
  'links-verdict': {
    memo: ['# Invented Doctrine of Remedies', '', '## Discussion',
      '[*Alpha v. Beta*](https://www.courtlistener.com/opinion/777/alpha-v-beta/), 500 U.S. 1 (1991), is to the same effect.'].join('\n'),
    cites: ['Alpha v. Beta, 500 U.S. 1 (1991)'],
  },
  'links-structure': {
    memo: ['# Invented Doctrine of Remedies', '', '## Discussion',
      'The rule is settled.[^1] It is to the same effect elsewhere.[^2]', '',
      '| Authority | Point |', '|---|---|', '| [*Case v1-1*](https://invented.example.net/table) | the rule |', '',
      'See [[*Case v1-0*](https://invented.example.net/inner)](https://invented.example.net/outer), ![a figure](https://invented.example.net/fig.png), [the notes](file:///Users/someone/notes.md), [the record](zotero://select/items/ABC) and [above](#discussion).', '',
      '[^1]: [*Case v1-0*](https://example.org/read/v10), 100 U.S. 10 (1990).', '',
      '[^2]: *Case v1-1*, 101 U.S. 11 (1990) (<https://invented.example.net/angle>).'].join('\n'),
    cites: [candidate('v1', 0), candidate('v1', 1)],
  },
}
LINK_DRAFTS['links-plain'] = { memo: LINK_DRAFTS['links-all'].memo.replace(/\[(\*Case v1-\d\*)\]\([^)]*\)/g, '$1'), cites: LINK_DRAFTS['links-all'].cites }
LINK_DRAFTS['links-drafturl'] = { ...LINK_DRAFTS['links-verdict'], draftUrl: 'https://www.courtlistener.com/opinion/777/alpha-v-beta/' }
LINK_DRAFTS['links-bundle'] = LINK_DRAFTS.links
LINK_DRAFTS['links-toa-body'] = { memo: LINK_DRAFTS['links-plain'].memo + '\n\n## Table of Authorities\n| Authority | Validation |\n|---|---|\n| [*Case v1-1*](https://example.org/read/v11) | held |', cites: LINK_DRAFTS['links-all'].cites }
LINK_DRAFTS['links-dropped'] = { memo: LINK_DRAFTS['links-all'].memo, cites: [...LINK_DRAFTS['links-all'].cites, 'Omega v. Psi, 999 U.S. 1 (1999)'] }
if (SPEC) LINK_DRAFTS['links-spec'] = SPEC
LINK_DRAFTS['links-reasons'] = {
  memo: LINK_DRAFTS.links.memo.replace('agrees.', 'agrees, as do Robin Hart, *An Invented Treatise on Remedies* 4 (1991), and the *Notes on Invented Remedies*.'),
  cites: [...LINK_DRAFTS.links.cites, ZOTERO_ITEM, LOCAL_ITEM],
}
// LR_OTHER_SIDE_V4 (M2-P): '1' tags v4's goal [OTHER-SIDE] in every scenario; 'plant' also gives v4,
// and Scope's jurisdiction, text that the [OTHER-SIDE] scout must not be shown. Unset: unchanged.
// LR_SCOPE_PLANT (M2-P): a JSON object merged into Scope's plan (issues, mustRead).
function scopeWith(p) {
  if (process.env.LR_SCOPE_PLANT) p = { ...p, ...JSON.parse(process.env.LR_SCOPE_PLANT) }
  const OS4 = process.env.LR_OTHER_SIDE_V4 || ''
  if (!OS4) return p
  return { ...p, jurisdiction: OS4 === 'plant' ? 'SCOPE-JURIS-PLANT' : p.jurisdiction, searchVectors: p.searchVectors.map((v) => v.label !== 'v4' ? v
    : { ...v, goal: 'g [OTHER-SIDE]', ...(OS4 === 'plant' ? { label: 'v4 SCOPE-LABEL-PLANT', queries: ['SCOPE-QUERY-PLANT one', 'SCOPE-QUERY-PLANT two'] } : {}) }) }
}
async function agent(prompt, opts) {
  const L = opts.label || opts.phase
  prompts.push({ label: L, prompt, phase: opts.phase })
  labels.push(L)
  calls[L] = (calls[L] || 0) + 1
  optsByLabel[L] = { model: opts.model, effort: opts.effort }
  spent += 2000
  if (L === 'prior-memo') {
    if (has('prior-memo-dead')) return null
    if (has('prior-memo-missing')) return { opened: false, error: 'no file at this path' }
    if (has('prior-memo-nohash')) return { opened: true, sha256: '', title: 'Earlier Memo on Remedies' }
    return { opened: true, sha256: '3F'.repeat(32), bytes: 2048, title: 'Earlier Memo on Remedies', question: 'Is the remedy available?',
      authorities: ['Case v2-3, 102 U.S. 23 (1990)', 'Prior Only v. Case, 600 U.S. 1 (2020)', 'Earlier Memo on Remedies', 'Prior Only v. Case, 600 U.S. 1 (2020)'] }
  }
  if (opts.phase === 'Scope') return scopeWith({ mustRead: has('must-read') ? [{ source: 'Named Opinion A (O.L.C. 1995)', kind: 'other' }, { source: candidate('v3', 9) }] : has('prior-memo-must') ? [{ source: PRIOR, kind: 'other' }] : [], issues: has('many-issues') ? ['i1', 'i2', 'i3', 'i4', 'i5', 'i6'] : ['i1', 'i2'], jurisdiction: 'federal', methodClass: 'doctrinal', historical: false,
    searchVectors: [1, 2, 3, 4].map((n) => ({ label: 'v' + n, kind: 'caselaw', goal: has('seeded-query') && n === 4 ? 'g [OTHER-SIDE]' : 'g', queries: has('seeded-query') && n === 2 ? ['therapist fees Seattle "$250" "$300"', 'fee survey'] : ['q'] })) })
  if (L.startsWith('survey')) {
    const v = L.split(':')[1]
    // LR_SURVEY_FAIL_ONCE (M2-P): the survey with this label dies on its first call, so it is retried.
    if (process.env.LR_SURVEY_FAIL_ONCE === L && calls[L] === 1) return null
    if (has('dead-survey') && v === 'v1') return null
    if (v === 'local-corpus' && PRIOR_MODE) return { candidates: [
      { kind: 'other', citation: 'Local memo: Earlier Memo on Remedies', url: PRIOR, why: 'a prior AI memo: a map, not authority', authority: 'low' },
      { kind: 'other', citation: 'Local memo: Notes on remedies', url: '/Users/someone/AI Memos/notes.md', why: 'notes', authority: 'low' }] }
    const extra = has('links-reasons') && v === 'v4' ? [{ kind: 'article', citation: ZOTERO_ITEM, zoteroKey: 'ABCD1234', url: '', why: 'w', authority: 'low' }, { kind: 'other', citation: LOCAL_ITEM, url: '/Users/someone/Research/remedies-notes.md', why: 'w', authority: 'low' }] : []
    // LR_SURVEY_URLS (M2-P): a JSON object { 'v1-0': url } that plants a survey address without the
    // links-spec scenario's stand-in memo. LR_SURVEY_BASE replaces https://example.org/ in the
    // addresses of the rest (the project-notes test uses a host on the project-notes list).
    const PLANTED = process.env.LR_SURVEY_URLS ? JSON.parse(process.env.LR_SURVEY_URLS) : {}
    // LR_SURVEY_FIELDS (M2-P): { 'v1-0': { why: ..., citationSuffix: ... } } sets a candidate's fields.
    const FIELDS = process.env.LR_SURVEY_FIELDS ? JSON.parse(process.env.LR_SURVEY_FIELDS) : {}
    const surveyFields = (k) => {
      if (!(k in FIELDS)) return {}
      const { citationSuffix, ...rest } = FIELDS[k]
      return { ...rest, ...(citationSuffix ? { citation: candidate(v, +k.split('-').pop()) + citationSuffix } : {}) }
    }
    const surveyUrl = (i) => (`${v}-${i}` in PLANTED ? PLANTED[`${v}-${i}`] : SPEC && SPEC.surveyUrls && `${v}-${i}` in SPEC.surveyUrls ? SPEC.surveyUrls[`${v}-${i}`] : (process.env.LR_SURVEY_BASE || 'https://example.org/') + v + i)
    return { ...(has('no-queries') ? {} : { queriesRun: ['q ' + v, ...(has('seeded-query') && v === 'v3' ? ['damages reduced 40 percent  typical award', 'award over $1,000 cap'] : [])] }), candidates: [...Array.from({ length: 10 }, (_, i) => ({ kind: 'case', citation: candidate(v, i), url: surveyUrl(i), why: 'w', authority: 'high', ...surveyFields(`${v}-${i}`) })), ...extra] }
  }
  if (L === 'triage') {
    triagePrompt = prompt
    if (has('triage-null')) return null
    if (has('triage-dupes')) return { selected: [3, 3, 5, 5, 999, -1, 7] }
    // prior-memo-read: triage picks the candidates tagged as the earlier memo's authorities first
    if (has('prior-memo-read')) {
      const tagged = [...prompt.matchAll(/^\[(\d+)\] \[IN THE EARLIER MEMO\]/gm)].map((m) => Number(m[1]))
      return { selected: [...tagged, ...Array.from({ length: 12 }, (_, i) => i)] }
    }
    // as many picks as asked for, then as many backups as asked for
    const picks = Number((prompt.match(/choose the\s+(\d+) sources/) || [])[1] || 8)
    const backups = Number((prompt.match(/up to (\d+) BACKUPS/) || [])[1] || 0)
    return { selected: Array.from({ length: picks + backups }, (_, i) => i), sameAs: has('must-same') ? [{ mustRead: 40, candidate: 5 }] : [] }
  }
  if (L.startsWith('cited-read')) {
    citedReadPrompts.push(prompt)
    const cit = prompt.match(/SOURCE TO READ: (.+)/)[1]
    if (has('cited-paywalled')) return { kind: 'case', citation: cit, proposition: '', opened: false, fetchNote: 'paywalled' }
    const alpha = /^Alpha/.test(cit)
    if (has('cited-wrong-book')) return { citation: 'Different Author, A Different Book (1999)', proposition: 'p', quote: 'wrong book', opened: true, readBasis: 'full-text', support: 'supports' }
    return { kind: 'case', citation: has('cited-other') && alpha ? 'Alpha v. Beta, 777 U.S. 9 (1991)' : cit, proposition: 'p', quote: 'the rule applies narrowly', pincite: '7', opened: true,
      readBasis: has('cited-partial') ? 'partial' : 'full-text',
      support: has('cited-nosupport') && alpha ? 'does-not-support' : 'supports',
      supportNote: has('cited-nosupport') && alpha ? 'The Court reserved the question at 7.' : 'So held at 7.' }
  }
  if (L.startsWith('history-read')) {
    historyPrompts.push(prompt)
    if (has('history-dead')) return { opened: false, fetchNote: 'order not found' }
    return { opened: true, citation: 'Alpha v. Beta, No. 90-1 (U.S. Oct. 15, 1991) (order)', date: '1991-10-15', effect: 'judgment-vacated', effectNote: 'The judgment was vacated on rehearing.', quote: 'the judgment be vacated', url: 'https://example.org/order', textFile: '/tmp/lr-x-hist-order.txt' }
  }
  if (L.startsWith('named-retry')) {
    namedRetryPrompts.push(prompt)
    const cit = prompt.match(/SOURCE TO READ: (.+)/)[1]
    if (has('named-retry-ok')) return { kind: 'other', citation: 'Named Opinion A, 19 Op. O.L.C. 1 (1995)', proposition: 'p', quote: 'q', pincite: '7', opened: true, isNamedSource: true, readBasis: 'full-text' }
    return { kind: 'other', citation: cit, proposition: '', opened: false, fetchNote: 'still paywalled' }
  }
  if (L.startsWith('read')) {
    readPrompt = prompt
    readPrompts.push(prompt)
    const cit = prompt.match(/SOURCE TO READ: (.+)/)[1]
    if (/Case v1-0,/.test(cit) && (has('dead-read') || (has('flaky-read') && calls[L] === 1))) return null
    if (has('costly-reads')) spent += 20_000
    if (has('must-paywalled') && /Named Opinion A/.test(cit)) return { kind: 'other', citation: cit, proposition: '', opened: false, fetchNote: 'paywalled' }
    if (has('all-paywalled') || (has('paywalled') && /Case v1-/.test(cit)) || (has('paywalled-backup') && /Case v2-[234],/.test(cit)))
      return { kind: 'case', citation: cit, proposition: '', opened: false, fetchNote: 'paywalled' }
    if (has('no-basis')) return { citation: cit, proposition: 'lead', opened: true, quote: 'unsubstantiated' }
    if (has('no-identity') && /Named Opinion A/.test(cit)) return { citation: cit, proposition: 'p', opened: true, readBasis: 'full-text' }
    if (has('partial-read')) return { citation: cit, proposition: 'p', opened: true, readBasis: 'partial' }
    let readCit = has('embedded-cite') ? 'Other v. Jones, 303 U.S. 44 (quoting ' + cit + ')' : cit
    if (has('subsection-conflict')) readCit = '42 U.S.C. § 101(a)'
    if (has('subsection-respelled')) readCit = '42 U.S.C. §101(A) (2018)'
    if (has('embedded-history')) readCit = 'Other v. Jones, 303 U.S. 44, aff’d, ' + cit
    if (has('read-year-conflict')) readCit = cit.replace('(1990)', '(2001)')
    if (has('read-caption-conflict')) readCit = cit.replace('Case v1-1', 'Other v. State')
    if (has('read-pin')) readCit = cit.replace(/ \((\d{4})\)$/, ', 15-16, 99 S. Ct. 1234 ($1) (Kavanaugh, J., concurring, id. at 15-20)')
    if (has('read-other')) readCit = cit.replace(/U\.S\. (\d+)/, (m, p) => 'U.S. ' + (Number(p) + 500))
    if (has('must-partial') && /Named Opinion A/.test(cit)) return { kind: 'other', citation: cit, proposition: 'p', quote: 'q', pincite: '4', opened: true, isNamedSource: true, readBasis: 'partial', readBasisNote: 'pp. 1, 4 and 5 of 9; the PDF is a scan' }
    if (has('analysis-read')) return { kind: 'case', citation: cit, proposition: 'p', quote: 'q', pincite: '1', opened: true, readBasis: 'analysis-tool', readBasisNote: 'Midpage analyzeCaseDocument' }
    if (has('must-other') && /Named Opinion A/.test(cit)) return { kind: 'other', citation: 'A Later Summary of Opinion A (1975)', proposition: 'p', quote: 'q', pincite: '4', opened: true, readBasis: 'full-text', isNamedSource: false, fetchNote: 'summary only' }
    if (has('prior-memo-textfile') && /Case v1-0,/.test(cit)) return { kind: 'case', citation: cit, proposition: 'p', quote: 'q', pincite: '1', opened: true, readBasis: 'full-text', isNamedSource: true, textFile: PRIOR, url: 'file://' + encodeURI(PRIOR) }
    if (has('passages')) return { kind: 'case', citation: readCit, proposition: 'p', quote: 'q', pincite: '1', opened: true, readBasis: 'full-text', isNamedSource: true, textFile: (has('windows-text') ? WINDOWS_TEXT[windowsTextN++ % 4] : '/tmp/lr-x-') + cit.slice(5, 9) + '.txt', url: 'https://example.org/x',
      passages: [{ quote: 'the rule applies', pincite: '12', speaker: 'opinion of the court (Griffith, J.)', point: 'the rule' }, { quote: 'I would not reach it', pincite: '31', speaker: 'dissent (Rogers, J.)' }] }
    return { kind: 'case', citation: readCit, proposition: 'p', quote: 'q', pincite: '1', opened: true, readBasis: 'full-text', isNamedSource: true,
      keyCited: [`Harvested by ${cit.slice(5, 9)} A, 1 U.S. 1`, `Harvested by ${cit.slice(5, 9)} B, 2 U.S. 2`], ...(LINKS_MODE ? readUrl(cit) : {}) }
  }
  if (opts.phase === 'Draft' && L === 'Draft') {
    draftPrompt = prompt
    const second = has('subsection-conflict') || has('subsection-respelled') ? '42 U.S.C. § 101(A)'
      : has('read-caption-conflict') ? 'Dale v. State, 101 U.S. 11 (1990)' : has('was-read') ? candidate('v1', 1) : 'Gamma v. Delta, 501 U.S. 2 (1992)'
    const citedAuthorities = [{ citation: 'Alpha v. Beta, 500 U.S. 1 (1991)', kind: 'case', proposition: 'p', quote: 'q', loadBearing: true }, { citation: second, kind: 'case', proposition: 'p', loadBearing: false }]
    // ten authorities make two cite-check chunks (8 + 2)
    if (has('foreign-index')) for (let i = 2; i < 10; i++) citedAuthorities.push({ citation: `Filler${i} v. Other, ${510 + i} U.S. ${i} (1993)`, kind: 'case', proposition: 'p', loadBearing: false })
    // 44 authorities, as in the 2026-11 lean run that left 34 unchecked
    if (has('many-cites')) for (let i = 2; i < 44; i++) citedAuthorities.push({ citation: `Filler${i} v. Other, ${510 + i} U.S. ${i} (1993)`, kind: 'case', proposition: 'p', loadBearing: false })
    if (has('prior-memo-cited')) citedAuthorities.push(
      { citation: 'Earlier Memo on Remedies', kind: 'other', proposition: 'p', loadBearing: false },
      { citation: 'Local memo: Earlier Memo on Remedies', kind: 'other', proposition: 'p', loadBearing: false, url: PRIOR },
      { citation: 'Prior Only v. Case, 600 U.S. 1 (2020)', kind: 'case', proposition: 'p', loadBearing: false })
    // LR_DRAFT_PLANT (M2-P): a JSON object merged into each of the Draft's citedAuthorities.
    // citationSuffix is added to each citation instead of replacing it.
    if (process.env.LR_DRAFT_PLANT) citedAuthorities.forEach((c) => { const { citationSuffix, ...rest } = JSON.parse(process.env.LR_DRAFT_PLANT); Object.assign(c, rest); if (citationSuffix) c.citation += citationSuffix })
    if (has('prior-memo-cited')) return { memoDraft: DRAFT, skeleton: 's', missingAuthorities: ['Earlier Memo on Remedies'], citedAuthorities }
    if (has('costly-draft')) spent += 150_000
    if (has('runaway-draft')) spent += 360_000
    const memoDraft = has('footnotes')
      ? DRAFT.replace('(1991), controls.', '(1991), controls.[^2a]').replace('is to the same effect.', 'is to the same effect.[^7]') + '[^9x]\n\n## Notes\n\n[^7]: Gamma, 501 U.S. at 3; see note 2a.\n\n[^2a]: Alpha, 500 U.S. at 4.\n  A second line of the same note.\n\n[^9x]: *Id.* at 5 (same point).'
      : DRAFT
    if (has('footnotes')) return { memoDraft, skeleton: 's', missingAuthorities: [], citedAuthorities }
    const ld = LINK_DRAFTS[scenario.split('+').find((x) => LINK_DRAFTS[x])]
    if (ld) return { memoDraft: SECOND_DRAFT || ld.memo, skeleton: 's', missingAuthorities: [], citedAuthorities: ld.cites.map((c, i) => (typeof c === 'object' ? { kind: 'case', proposition: 'p', loadBearing: i === 0, ...c } : { citation: c, kind: c === BOOK ? 'book' : 'case', proposition: 'p', loadBearing: i === 0, ...(ld.draftUrl ? { url: ld.draftUrl } : {}) })) }
    return { memoDraft: DRAFT, skeleton: 's', missingAuthorities: has('repeated-gap') ? ['Needed v. Case', ' Needed  v. Case '] : has('gapfill') ? ['Needed v. Case'] : [], citedAuthorities }
  }
  if (L === 'calibrate:thesis') return has('calibrate')
    ? { edits: [{ find: 'The rule is settled. Alpha', replace: 'The rule appears settled in the cases reviewed. Alpha', why: 'quantifier' }] }
    : null
  if (L.startsWith('gapfill')) return { kind: 'case', citation: 'Needed v. Case, 502 U.S. 3 (1993)', url: 'https://example.org/needed', proposition: 'the remedy is available', quote: 'q', pincite: '5', opened: true, readBasis: 'full-text' }
  if (L === 'finalize:revise') {
    revisePrompt = prompt
    if (has('revise-dead')) return null
    return { edits: [{ find: 'Alpha v. Beta, 500 U.S. 1 (1991), controls.', replace: 'Alpha v. Beta, 500 U.S. 1 (1991), reportedly controls, but that could not be independently confirmed.', why: 'caveat Alpha (session-model call-in)' }] }
  }
  if (L.startsWith('finalize:repair')) {
    repairPrompt = prompt
    if (has('edit-unfixable')) return { edits: [{ find: 'is to the same affect, again.', replace: 'X', why: 'caveat Gamma' }] }
    if (has('edit-ambiguous')) return { edits: [{ find: 'The rule is settled.', replace: 'The rule appears settled in the cases reviewed.', all: true, why: 'quantifier' }] }
    // links-spec: the repair restates the spec's own edits unchanged, so an edit refused by the
    // first round is refused again for the same reason and reaches unappliedEdits as written.
    if (SPEC) return { edits: (SPEC.edits || []).filter((e) => prompt.includes(e.find)) }
    return { edits: [{ find: 'is to the same effect.', replace: 'is reportedly to the same effect.', why: 'caveat Gamma' }] }
  }
  if (L.startsWith('refute')) {
    const k = Number(L.split('#')[1])
    if (has('refuted')) return { refuted: true, basis: 'direct-full-text', reason: 'the quote is not in the opinion' }
    if (has('treatment')) return k === 3
      ? { refuted: false, basis: 'direct-full-text', reason: 'ok', currentTreatment: 'OVERRULED by Omega v. Psi, 600 U.S. 9 (2023)' }
      : { refuted: false, basis: 'authoritative-reproduction', reason: 'ok', currentTreatment: 'no negative treatment found in the citing probe' }
    if (has('correction')) return k === 2
      ? { refuted: false, basis: 'citation-only', reason: 'ok', correctedCitation: 'Alpha v. Beta, 505 U.S. 100 (1992)' }
      : { refuted: false, basis: 'direct-full-text', reason: 'cite accurate as written' }
    if (has('correction-majority')) return k === 1
      ? { refuted: false, basis: 'direct-full-text', reason: 'cite accurate as written' }
      : { refuted: false, basis: 'direct-full-text', reason: 'year is wrong', correctedCitation: k === 2 ? 'Alpha v. Beta, 500 U.S. 1 (1992)' : 'Alpha v. Beta, 500 U.S. 1 (1992).' }
  }
  if (L.startsWith('verify')) {
    const given = [...prompt.matchAll(/^\[(\d+)\]/gm)].map((m) => Number(m[1]))
    const verdicts = given.map((index) => ({ index, verdict: 'verified', basis: 'citation-only' }))
    // links-verdict: the lookup script printed Alpha's CourtListener page, and the checker copied it
    if (has('links-verdict')) for (const v of verdicts) if (new RegExp(`^\\[${v.index}\\][^\\n]* Alpha v\\. Beta`, 'm').test(prompt)) v.url = 'https://www.courtlistener.com/opinion/777/alpha-v-beta/'
    if (SPEC && SPEC.verdictUrls) for (const v of verdicts) for (const [needle, u] of Object.entries(SPEC.verdictUrls)) if (new RegExp(`^\\[${v.index}\\][^\\n]*` + needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'm').test(prompt)) v.url = u
    if (SPEC && SPEC.unverified) for (const v of verdicts) for (const needle of SPEC.unverified) if (new RegExp(`^\\[${v.index}\\][^\\n]*` + needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'm').test(prompt)) v.verdict = 'unverified'
    if (has('duplicate-decision')) verdicts.push({ index: 0, verdict: 'unverified' })
    if (has('swapped-decision')) verdicts[0].citation = 'Gamma v. Delta, 501 U.S. 2 (1992)'
    if (has('respelled-decision')) verdicts[0].citation = 'Alpha v. Beta, 500 U.S. 11 (1991)'
    verifyPrompts.push(prompt)
    if (has('later-history') && given.includes(0)) verdicts[0].laterHistory = [
      { event: 'rehearing granted and judgment vacated', citation: 'No. 90-1 (U.S.)', date: 'Oct. 15, 1991', readThisRun: false },
      { event: 'cert. denied', citation: '502 U.S. 900', readThisRun: true }]
    if (has('history-dup') && given.includes(1)) verdicts.find((v) => v.index === 1).laterHistory = [
      { event: 'panel decision vacated pending rehearing', citation: 'U.S. No. 90-1 (order)', date: '1991-10 (approx.)', readThisRun: false }]
    // the same order again, vaguer: once with no docket number and once with only a year
    if (has('history-vague') && given.includes(0)) verdicts[0].laterHistory.push(
      { event: 'judgment vacated on rehearing (from recall)', date: 'October 1991', readThisRun: false },
      { event: 'vacated; later proceedings not read', citation: 'No. 90-1', date: '1991', readThisRun: false })
    if (has('foreign-index')) {
      // the first chunk (0-7) also answers for index 9, which the second chunk was given and could not confirm
      if (given.includes(0)) verdicts.push({ index: 9, citation: 'Somebody Else v. Nobody', verdict: 'verified', basis: 'citation-only', notes: 'returned under an index this checker was not given' })
      if (given.includes(9)) verdicts.find((v) => v.index === 9).verdict = 'unverified'
    }
    if (has('unread-skipped') && given.includes(1)) Object.assign(verdicts.find((x) => x.index === 1), { verdict: 'unverified', examined: false, notes: 'I did not check it.' })
    // the gap-fill authority, which the run read: not confirmed, or never examined
    const gapIdx = (prompt.match(/^\[(\d+)\] \[READ IN FULL THIS RUN\] Needed v\. Case/m) || [])[1]
    if (gapIdx !== undefined && (has('gapfill-unverified') || has('gapfill-skipped'))) {
      const v = verdicts.find((x) => x.index === Number(gapIdx))
      v.verdict = 'unverified'
      v.notes = has('gapfill-skipped') ? 'Marked read in full this run; I did not check it.' : 'the quoted sentence is not in the opinion'
      if (has('gapfill-skipped')) v.examined = false
    }
    return { verdicts }
  }
  if (opts.phase === 'Finalize') {
    finalPrompt = prompt
    let edits = [{ find: 'is to the same effect.', replace: 'is to the same effect (checked).', why: 'tag Gamma' }]
    if (has('edit-miss') || has('edit-unfixable')) edits = [{ find: 'is to the same affect.', replace: 'is reportedly to the same effect.', why: 'caveat Gamma' }]
    if (has('edit-tolerant')) edits = [{ find: 'held  that\n"the rule applies."', replace: 'held that the rule applies.', why: 'unquote' }]
    if (has('edit-ambiguous')) edits = [{ find: 'The rule is settled.', replace: 'The rule appears settled in the cases reviewed.', why: 'quantifier' }]
    if (has('edit-shrink')) edits = [{ find: DRAFT.slice(DRAFT.indexOf('## Discussion')), replace: '', why: 'oops' }]
    const toa = SPEC && SPEC.toa !== undefined ? SPEC.toa : has('links-structure') ? TOA + '\n| [*Case v1-0*](https://example.org/read/v10) | checked |\n| [*Case v1-1*](https://invented.example.net/toa) | checked |\n| [*Case v1-1*](https://example.org/read/v11) | held |' : TOA
    return { edits: SPEC ? (SPEC.edits || []) : edits, tableOfAuthorities: toa, limits: SPEC && SPEC.limits !== undefined ? SPEC.limits : has('no-limits') ? '  ' : LIMITS }
  }
  throw new Error('unstubbed ' + L)
}
try {
  let out = await fn(args, budget, agent, parallel, () => {}, (m) => logs.push(m), null)
  let firstMemo = ''
  if (has('links-twice')) {
    firstMemo = out.memo
    SECOND_DRAFT = firstMemo.slice(0, firstMemo.indexOf('\n\n## Table of Authorities'))
    out = await fn(args, budget, agent, parallel, () => {}, (m) => logs.push(m), null)
  }
  const cut = (a, b) => { const i = finalPrompt.indexOf(a); return i < 0 ? '' : finalPrompt.slice(i, finalPrompt.indexOf(b, i + 1)).trim() }
  console.log(JSON.stringify({
    scenario, exitState: out.exitState, degradation: out.degradation, counts: out.counts,
    readAgents: labels.filter((l) => l.startsWith('read')).length,
    distinctReads: new Set(labels.filter((l) => l.startsWith('read'))).size,
    surveyAgents: labels.filter((l) => l.startsWith('survey')).length,
    findingsInDraft: (draftPrompt.match(/^\[\d+\] /gm) || []).length,
    harvestedInDraft: (draftPrompt.match(/^\[\d+\] Harvested by/gm) || []).length,
    harvestSources: new Set((draftPrompt.match(/^\[\d+\] Harvested by \S+/gm) || []).map((x) => x.split(' ').pop())).size,
    firstPickInDraft: /Case v1-0,/.test(draftPrompt),
    firstPickLine: (draftPrompt.match(/^\[\d+\] Case v1-0,.*$/m) || [''])[0],
    readPromptProbes: /probe_sources\.py/.test(readPrompt),
    // the command that starts each bundled script in every prompt (WIN3: python3 unless args.pythonCommand)
    scriptCommands: prompts.flatMap((x) => [...x.prompt.matchAll(/(py -3|python3|python) "[^"\n]*\.py"/g)].map((m) => m[1])),
    // every prompt in order, only when LR_ALL_PROMPTS is set (the output is large)
    allPrompts: process.env.LR_ALL_PROMPTS ? prompts.map((x) => x.prompt) : undefined,
    // and each one's phase (ST1), in the same order
    allPhases: process.env.LR_ALL_PROMPTS ? prompts.map((x) => x.phase) : undefined,
    vectorCap: Number(((prompts.find((x) => x.label === 'Scope') || {}).prompt || '').match(/Produce up to (\d+)/)?.[1] || 0),
    triageAsks: ((prompts.find((x) => x.label === 'triage') || {}).prompt || '').match(/choose the\s+(\d+) sources[\s\S]*up to (\d+) BACKUPS/)?.slice(1).map(Number) || null,
    readCitations: prompts.filter((x) => x.label.startsWith('read')).map((x) => x.prompt.match(/SOURCE TO READ: (.+)/)[1]),
    spend: out.spend,
    logs,
    citeCheck: cut('=== CITE-CHECK RESULTS ===', '=== DRAFT MEMO ==='),
    finalMentionsResearchGaps: /RESEARCH COVERAGE GAPS/.test(finalPrompt),
    researchGaps: cut('- RESEARCH COVERAGE GAPS', '- Append two sections'),
    memo: out.memo,
    searchQueries: out.searchQueries,
    scopeHasQueryRule: prompts.some((x) => x.label === 'Scope' && /QUERY WORDING: a search query describes the QUESTION/.test(x.prompt) && /OTHER-SIDE LANE/.test(x.prompt)),
    surveysWithQueryRule: prompts.filter((x) => /^survey:v\d/.test(x.label) && /QUERY WORDING: a search query describes the QUESTION/.test(x.prompt) && /In queriesRun, list every query you ran/.test(x.prompt)).length,
    gapHasQueryRule: prompts.some((x) => x.label.startsWith('gapfill') && /QUERY WORDING: a search query describes the QUESTION/.test(x.prompt)),
    draftHasFigureRule: prompts.some((x) => /Figures and frequencies assembled from search results/.test(x.prompt)),
    draft: DRAFT,
    finalize: out.finalize,
    labels,
    optsByLabel,
    revisePrompt,
    repairPrompt,
    finalHasEditRules: /HOW TO RETURN CHANGES/.test(finalPrompt),
    finalHasAlreadyRevised: /- ALREADY REVISED/.test(finalPrompt),
    finalHasPostDraftBullet: /- POST-DRAFT ADDITIONS/.test(finalPrompt),
    finalHasWeaveRule: /\* TABLES:/.test(finalPrompt) && /\* COUNTS:/.test(finalPrompt) && /\* CITATION STYLE:/.test(finalPrompt),
    finalPostDraftSection: cut('=== POST-DRAFT ADDITIONS ===', '=== DRAFT MEMO ==='),
    // where each agent was told to put a file it saves: the prefix of the TEMPORARY FILES rule, and
    // how many prompts still name a /tmp path of this workflow (none when args.scratchDir is set)
    tempFiles: prompts.map((p) => ({ label: p.label, prefix: (p.prompt.match(/gets a name that starts with\n  (.+)\n/) || [])[1] || '' })),
    tmpNamed: prompts.filter((p) => /(^|[^.\w])\/tmp\/lr-/.test(p.prompt)).length,
    citedReadPrompts,
    historyPrompts,
    sourceTexts: out.sourceTexts,
    laterHistory: out.laterHistory,
    draftPassageLines: draftPrompt.match(/^  Passage \[.*$/gm) || [],
    draftHasQuoteRule: /QUOTATIONS: quote only words that appear in a finding's Quote or one of its Passages/.test(draftPrompt),
    readAsksPassages: (readPrompts[readPrompts.length - 1] || '').match(/return up to (\d) verbatim passages/)?.[1] || '',
    namedAsksPassages: (readPrompts.find((x) => /NAMED IN THE QUESTION: the person asking/.test(x)) || '').match(/return up to (\d) verbatim passages/)?.[1] || '',
    verifyAsksHistory: prompts.some((x) => x.label.startsWith('verify') && /LATER HISTORY \(cases\)/.test(x.prompt)),
    refuteAsksHistory: prompts.some((x) => x.label.startsWith('refute') && /list each such event in laterHistory/.test(x.prompt)),
    finalHistorySection: cut('=== LATER HISTORY ===', '=== DRAFT MEMO ==='),
    finalHasHistoryBullet: /- LATER HISTORY: for the authorities listed/.test(finalPrompt),
    finalHasUnreadHistory: /- LATER HISTORY REPORTED BUT NOT READ/.test(finalPrompt),
    namedRetryPrompts,
    draftBasisLines: draftPrompt.match(/^\[\d+\] .*\((?:read IN PART only|NOT read: known only through an analysis tool).*$/gm) || [],
    draftHasBodyRule: /WHERE THE RESEARCH PROCESS GOES/.test(draftPrompt),
    draftHasTitleRule: /TITLE: the memo's first line is a level-one Markdown heading/.test(draftPrompt),
    draftHasLinkRule: /LINKS \(required, per the author\)/.test(draftPrompt),
    finalHasLinkRule: /LINKS \(required, per the author\)/.test(finalPrompt),
    finalHasToaLinkRule: /each row links its authority in the same form as the memo/.test(finalPrompt),
    reviseHasLinkRule: /LINKS \(required, per the author\)/.test(revisePrompt),
    readHasLinkRule: readPrompts.some((x) => /LINKS \(required, per the author\)/.test(x)),
    readAsksPlainCite: readPrompts.length > 0 && readPrompts.every((x) => /Give the citation as plain text, with no Markdown link/.test(x)),
    gapHasLinkRule: prompts.some((x) => x.label.startsWith('gapfill') && /LINKS \(required, per the author\)/.test(x.prompt)),
    verifyAsksUrl: prompts.some((x) => x.label.startsWith('verify') && /copy the url it printed into that verdict's url field/.test(x.prompt)),
    refuteAsksUrl: prompts.some((x) => x.label.startsWith('refute') && /copy the url it printed into url/.test(x.prompt)),
    zoteroAsksDoi: /Give the record's URL in url and its DOI in doi/.test((prompts.find((x) => x.label === 'survey:zotero-library') || {}).prompt || ''),
    draftFindings: draftPrompt.slice(draftPrompt.indexOf('=== FINDINGS ===')),
    links: out.links,
    verifyPrompts,
    unapplied: out.finalize && out.finalize.unappliedEdits,
    firstMemo,
    finalHasBodyRule: /WHERE THE RESEARCH PROCESS GOES/.test(finalPrompt),
    reviseHasBodyRule: /WHERE THE RESEARCH PROCESS GOES/.test(revisePrompt),
    readPromptScan: /A PDF WITH NO TEXT LAYER/.test(readPrompt) && /readBasis: report HOW you read it/.test(readPrompt),
    mustRead: out.mustRead,
    triageMust: (triagePrompt.match(/\[MUST READ: named in the question\]/g) || []).length,
    triageAsksInAddition: /IN ADDITION to the entries marked MUST READ/.test(triagePrompt),
    namedReadPrompts: readPrompts.filter((x) => /NAMED IN THE QUESTION: the person asking/.test(x)).length,
    draftNamedLines: draftPrompt.match(/^\[\d+\] .*\[NAMED IN THE QUESTION.*$/gm) || [],
    draftInPlaceLines: draftPrompt.match(/^\[\d+\] .*\[READ IN PLACE OF A SOURCE NAMED.*$/gm) || [],
    draftMentionsNamedA: /Named Opinion A/.test(draftPrompt),
    readCited: out.readCited,
    finalHasReadAfterBullet: /- READ AFTER DRAFTING: the authorities listed/.test(finalPrompt),
    finalReadAfterSection: cut('=== READ AFTER DRAFTING ===', '=== DRAFT MEMO ==='),
    // An earlier memo (1.6.48): what the result records, and the prompts that should and should not
    // carry it (each agent's label and whether its prompt names the earlier memo's path or a tag).
    priorMemo: out.priorMemo,
    hasPriorKey: Object.prototype.hasOwnProperty.call(out, 'priorMemo'),
    priorText: prompts.filter((p) => p.prompt.includes(PRIOR) || /EARLIER MEMO/.test(p.prompt)).map((p) => p.label),
    scopePrompt: (prompts.find((x) => x.label === 'Scope') || {}).prompt || '',
    priorCheckPrompt: (prompts.find((x) => x.label === 'prior-memo') || {}).prompt || '',
    draftPromptFull: draftPrompt,
    triagePromptFull: triagePrompt,
    finalPromptHead: finalPrompt.slice(0, finalPrompt.indexOf('=== CITE-CHECK RESULTS ===')),
    surveyPrompts: prompts.filter((x) => x.label.startsWith('survey')).map((x) => ({ label: x.label, prompt: x.prompt })),
    limitsCoverage: (finalPrompt.match(/open it with the read coverage[\s\S]*?another source's description\./) || [''])[0].replace(/\s+/g, ' '),
    finalMemoSection: finalPrompt.slice(finalPrompt.indexOf('=== DRAFT MEMO ===')),
    // Settings (ST1): the settings in force and the production-details line.
    settings: out.settings,
    settingsLine: out.settingsLine,
    hasSettingsKeys: ['settings', 'settingsLine'].every((k) => Object.prototype.hasOwnProperty.call(out, k)),
    // Project notes (M2-P): the echo of args.projectMemory, and whether the key is there at all.
    projectMemory: out.projectMemory,
    hasProjectMemoryKey: Object.prototype.hasOwnProperty.call(out, 'projectMemory'),
  }))
} catch (e) {
  console.log(JSON.stringify({ scenario, threw: String(e), agentsBeforeCrash: labels.length }))
}

// Offline harness for the QUOTE side of cite-check.workflow.js (2026-11-15 review): the verify
// join, the re-verify gate and join, the artifact rule and the ledger, under
// stubbed agents. test_workflow_quotes.py drives it. Nothing here touches the network or a model.
//
//   node workflow_quote_harness.mjs <workflow.js> <args.json> <scenario>
//
// Baseline: every quote verbatim. Scenarios (what the stubbed agents do differently):
//   corrected     verify calls quote 0 a mismatch; the second checker says the first verdict was
//                 wrong (upheld=false) and the real finding is a syllabus quote
//   withdrawn     verify calls quote 0 a mismatch; the second checker finds it verbatim
//   wrong-echo    verify calls quote 0 a mismatch; the second checker upholds it but echoes id 1
//   foreign-id    the agent for quote 0's source also returns a verdict for quote 1, which
//                 belongs to another source; quote 1's own agent reports a mismatch
//   all-high      every quote a high-severity mismatch, upheld (the test sets the cost model so
//                 the budget fits only some of the second derivations)
//   exist-flaky   the case-existence agent dies once, then answers
//   exist-dead    the case-existence agent dies twice
// A partial pass (args.footnotes, 1.6.38) runs any scenario; its segment agents load --pick ids.
import fs from 'node:fs'
import { execFileSync } from 'node:child_process'
const [,, wfPath, argsPath, scenario = 'baseline'] = process.argv
const src = fs.readFileSync(wfPath, 'utf8').replace(/^export const meta/m, 'const meta')
const fn = new Function('args', 'budget', 'agent', 'parallel', 'phase', 'log', 'pipeline', `return (async () => { ${src} })()`)
const args = JSON.parse(fs.readFileSync(argsPath, 'utf8'))
const budget = { spent: () => 0, total: 0, remaining: () => 1e9 }
const labels = []
const sweepCommands = []
const prompts = []
const logs = []
let reportPrompt = ''
let existCalls = 0
const parallel = async (fns) => Promise.all(fns.map((f) => f().catch(() => null)))
const ids = (prompt, re) => [...prompt.matchAll(new RegExp(re.source, 'g'))].map((m) => Number(m[1]))
const mismatch = (id) => ({ id, verdict: 'mismatch', severity: 'high', sourceText: 'what the source says', basis: 'authoritative-reproduction' })
const verbatim = (id) => ({ id, verdict: 'verbatim', severity: 'low', basis: 'authoritative-reproduction' })
async function agent(prompt, opts) {
  const L = opts.label || ''
  labels.push(L || opts.phase)
  prompts.push({ label: L, prompt })
  if (L.startsWith('local-identity:')) return { status: scenario === 'local-rejected' ? 'rejected' : 'confirmed', locator: 'first content page', reason: 'Synthetic identity inspection.' }
  if (L.startsWith('segment')) {
    if (args.testResolutions) return { resolutions: args.testResolutions }
    if (scenario === 'local-only') return { resolutions: [{ id: args.testId ?? 0, footnote: (args.testId ?? 0) + 1, quote: args.testQuote, source: args.secondaryCites[0].cite, ledgerKey: args.secondaryCites[0].key, kind: 'article', pincite: '42' }] }
    const m = prompt.match(/--ids (\d+) (\d+)/)
    // a partial pass (1.6.38) loads its units with --pick <ids>
    const units = m ? Array.from({ length: +m[2] - +m[1] }, (_, i) => +m[1] + i) : (prompt.match(/--pick ([\d ]+)/) || [, ''])[1].trim().split(/\s+/).filter(Boolean).map(Number)
    return { resolutions: units.map((id) => ({ id, footnote: id + 1, quote: `quote ${id}`, source: `Case${id} v. Other, ${100 + id} U.S. ${200 + id}, ${205 + id} (19${50 + id})`, kind: 'case', pincite: String(205 + id) })) }
  }
  if (L.startsWith('exist-secondary')) return { sources: [...prompt.matchAll(/- key (.+?) \| /g)].map((m) => ({ key: m[1], exists: true, basis: 'web' })) }
  if (L.startsWith('exist')) {
    existCalls++
    if (scenario === 'exist-dead' || (scenario === 'exist-flaky' && existCalls === 1)) return null
    // the cites are the quoted arguments on the check_cite.py command line
    const cmd = prompt.split('\n').find((l) => l.includes('check_cite.py')) || ''
    return { results: [...cmd.matchAll(/"(\d+ [A-Za-z. ]+ \d+)"/g)].map((m) => ({ citation: m[1], exists: true, basis: 'courtlistener-api' })) }
  }
  // history (1.6.38 partial-pass test): every case it is given is checked, nothing found
  if (L.startsWith('history')) return { cases: [...prompt.matchAll(/- cite: ([^|]+?) \|/g)].map((m) => ({ cite: m[1].trim(), status: 'checked', historyBasis: 'none-found', treatmentReadInFull: true, treatmentFlag: false, treatment: '', historyFindingIsMetadata: false, confidence: 'moderate' })) }
  if (L.startsWith('zotero-sweep')) {
    const line = prompt.split('\n').find((line) => line.trim().startsWith('python3 ') && line.includes('zotero_sweep.py'))
    const command = line && line.match(/^\s*python3 "([^"]+)" "([^"]+)" "([^"]+)" --ids ([0-9 ]+)$/)
    if (!command) throw new Error('Malformed emitted sweep command')
    const argv = [...command.slice(1, 4), '--ids', ...command[4].trim().split(/\s+/)]
    sweepCommands.push(argv)
    const result = execFileSync(args.python, argv, { encoding: 'utf8' })
    return JSON.parse(result)
  }
  if (L.startsWith('verify')) {
    const key = prompt.match(/SOURCE-BUNDLE KEY \(echo it back exactly\): (.+)/)[1].trim()
    const qids = ids(prompt, /\[id (\d+)\]/)
    const verdicts = qids.flatMap((id) => {
      if (scenario === 'local-pin') return [{ id, verdict: 'pincite_off', sourceText: args.testQuote, severity: 'medium', pinciteFinding: 'WRONG_PAGE_CORRECTION', note: 'WRONG_PAGE_CORRECTION', versionDrift: 'WRONG_PAGE_CORRECTION' }]
      // (fifth review) the agent says it confirmed the pin of a local copy; whether that counts
      // depends on whether the copy's pages can be used
      if (scenario === 'local-pin-confirmed') return [{ id, verdict: 'verbatim', sourceText: args.testQuote, severity: 'low', pinciteFinding: 'pin confirmed at 42', pinJudgment: 'confirmed', basis: 'direct-full-text' }]
      if (scenario === 'local-only') return [{ id, verdict: 'unverifiable', severity: 'low', note: 'stub miss for sweep regression' }]
      if (['corrected', 'withdrawn', 'wrong-echo'].includes(scenario) && id === 0) return [mismatch(id)]
      if (scenario === 'all-high') return [mismatch(id)]
      if (scenario === 'foreign-id' && id === 0) return [verbatim(0), { ...verbatim(1), note: 'returned by the agent for another source' }]
      if (scenario === 'foreign-id' && id === 1) return [{ id, verdict: 'mismatch', severity: 'medium', sourceText: 'a real difference', basis: 'authoritative-reproduction' }]
      return [verbatim(id)]
    })
    return { sourceKey: key, sourceIdentified: 'PUBLISHED_SOURCE_LABEL', fetchBasis: 'authoritative-reproduction', metadataFindings: scenario === 'local-pin' ? ['WRONG_PAGE_CORRECTION'] : [], verdicts, supportVerdicts: scenario === 'local-pin' ? [{id:2, verdict:'supported', sourceText:args.testQuote, locator:'WRONG_PAGE_CORRECTION', reason:'WRONG_PAGE_CORRECTION', posture:'WRONG_PAGE_CORRECTION', searched:'WRONG_PAGE_CORRECTION', basis:'authoritative-reproduction'}] : [] }
  }
  if (L.startsWith('re-verify')) {
    const id = Number(L.split('#')[1])
    if (scenario === 'corrected') return { id, upheld: false, verdict: 'syllabus_quote', severity: 'high', sourceText: 'the syllabus text', reason: 'verbatim in the syllabus, not the opinion' }
    if (scenario === 'withdrawn') return { id, upheld: false, verdict: 'verbatim', sourceText: 'the same words', reason: 'truncation: the footnote names a second source' }
    if (scenario === 'wrong-echo') return { id: id + 1, upheld: true, verdict: 'mismatch', severity: 'high', sourceText: 'what the source says', reason: 'stands' }
    return { id, upheld: true, verdict: 'mismatch', severity: 'high', sourceText: 'what the source says', reason: 'stands' }
  }
  if (opts.phase === 'Form') return { findings: [], conventions: [] }
  if (opts.phase === 'Report') { reportPrompt = prompt; return { report: '# report' } }
  throw new Error('unstubbed agent ' + L)
}
const out = await fn(args, budget, agent, parallel, () => {}, (m) => logs.push(m), null)
const section = (from, to) => { const i = reportPrompt.indexOf(from); return i < 0 ? '' : reportPrompt.slice(i, reportPrompt.indexOf(to, i + 1)).trim() }
console.log(JSON.stringify({
  scenario,
  prompts: scenario.startsWith('local-') ? prompts : [],
  reportPrompt: scenario.startsWith('local-') ? reportPrompt : '',
  localIdentityChecks: out.localIdentityChecks,
  secondaryExistence: out.secondaryExistence,
  support: out.support,
  agents: labels,
  sweepCommands,
  exitState: out.exitState,
  degradation: out.degradation,
  counts: {
    quotesChecked: out.counts.quotesChecked, verbatim: out.counts.verbatim, mismatch: out.counts.mismatch, syllabus: out.counts.syllabus,
    artifactsCaught: out.counts.artifactsCaught, singleChecker: out.counts.highSeveritySingleChecker,
    casesChecked: out.counts.casesChecked, ledgerInstances: out.counts.ledgerInstances,
  },
  artifactsCaught: out.artifactsCaught,
  items: out.findings.items.filter((i) => i.kind === 'quote').map((i) => [i.footnote, i.verdict]),
  // partial-pass checks (1.6.38): the whole findings export (coverage included), what each
  // existence agent was asked to check, the form findings and the report prompt's scope lines
  findingsExport: out.findings,
  quoteSources: out.quoteResults.map((f) => [f.footnote, f.source, f.verdict]),
  existCites: prompts.filter((p) => /^exist:/.test(p.label)).flatMap((p) => [...((p.prompt.split('\n').find((l) => l.includes('check_cite.py')) || '').matchAll(/"(\d+ [A-Za-z. ]+ \d+)"/g))].map((m) => m[1])),
  formFindings: out.formFindings,
  formConventions: out.formConventions,
  footnotesChecked: out.counts.footnotesChecked || null,
  reportTitle: (reportPrompt.match(/- Title \+ TL;DR: (".*?")/) || [])[1] || '',
  reportPartial: (reportPrompt.match(/PARTIAL PASS\.[^\n]*/) || [])[0] || '',
  reportScope: section('=== SCOPE OF THIS PARTIAL PASS', '=== RUN LIMITS'),
  reportSupra: section('SUPRA REFERENCES NEEDING REVIEW', '=== CASE EXISTENCE'),
  reportLedgerHeader: (reportPrompt.match(/\d+ citation instances inventoried across [^\n]*/) || [])[0] || '',
  ledger: Object.fromEntries(out.ledger.map((x) => [x.n, x.d])),
  spend: { projected: out.spend.projected, cap: out.spend.softCap },
  reportHigh: section('=== HIGH-SEVERITY FINDINGS', '=== MEDIUM/LOW'),
  reportMedium: section('=== MEDIUM/LOW FINDINGS', '=== CITATION-METADATA'),
  reportSecondaryHeader: section('=== SECONDARY-SOURCE EXISTENCE', 'NOT FOUND'),
  // the scratch-file prefix each source-reading agent was given (one per agent, never shared)
  scratchPrefixes: prompts.filter((p) => /^(verify|re-verify)/.test(p.label)).map((p) => (p.prompt.match(/--out (\/tmp\/cc-[A-Za-z0-9_-]+)-src-/) || [])[1] || ''),
  // where each agent was told to put a file it saves: the prefix of the TEMPORARY FILES rule, and
  // how many prompts still name a /tmp path of this workflow (none when args.scratchDir is set)
  tempFiles: prompts.map((p) => ({ label: p.label, prefix: (p.prompt.match(/gets a name that starts with\n  (.+)\n/) || [])[1] || '' })),
  tmpNamed: prompts.filter((p) => /(^|[^.\w])\/tmp\/cc-/.test(p.prompt)).length,
  genericScratch: prompts.some((p) => /\/tmp\/(src|q|sup|resup)-/.test(p.prompt)),
  reverifyNamesId: prompts.filter((p) => p.label.startsWith('re-verify')).every((p) => p.prompt.includes(`THE UNIT ID IS ${p.label.split('#')[1]} `)),
}))

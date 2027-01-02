// Offline harness for cite-check.workflow.js: runs the workflow with STUBBED agents so the
// accounting that no Python test can see (verdict acceptance, the re-verify gate, ledger
// join, counts, the findings export) is covered by the offline suite. test_workflow_support.py
// drives it. Nothing here touches the network or a model.
//
//   node workflow_harness.mjs <workflow.js> <args.json> <scenario>
//
// Scenarios (what the stubbed agents do; everything else is the same deterministic baseline):
//   baseline          every support unit supported, with full evidence
//   adverse           units 0 and 1 not_supported/contradicted; reviewer upholds both with evidence
//   budget-tight      as "adverse", but the budget runs out before the support re-verify (the test
//                     passes args.costModel.reverify above the cap)
//   lost-reviewer     as "adverse", but the reviewer returns nothing
//   bad-results       the verify agent returns a verdict under a wrong source key; a dedicated
//                     agent returns one without a passage, one with a citation-only basis, one
//                     for an out-of-scope id, and one with an invented claim
//   downgrade         unit 0 contradicted; the reviewer corrects it to supported_qualified
//   retracted         unit 0 contradicted; the reviewer retracts it (supported) with evidence
//   budget-wave       the test passes args.costModel with support agents projected near the cap
//                     and args.maxWave = 1: the first support wave reaches the cap and the second
//                     job is never launched (2026-10-27: gates project by cost model, not spent())
//   zotero            as "baseline" with args.zoteroHits / zoteroLookupPath set: the matched
//                     secondary source never reaches an existence agent, the verify and support
//                     prompts carry its text path, and no agent prompt tells anyone to search Zotero
//   metadata          (T15) existence agents return an evidenced metadata finding longer than 200
//                     characters (key with "harv"), a "confirm:" note (key with "federalism") and an
//                     untagged finding (key with "cal l rev"); the verify agent returns one evidenced
//                     metadata finding (META_VERIFY_TEXT, also written in test_workflow_metadata_items.py)
//   as-set            (1.6.55) the agent that runs legal-research/typeface_as_set.py runs the real
//                     script, with the Python in AS_SET_PYTHON, on the command lines the workflow
//                     wrote; the report agent puts each typeface item's mark after its find string
//   as-set-tampered   as "as-set", but the agent moves a tag in each result and keeps its checksum
//   as-set-fails      as "as-set", but the agent returns nothing
//   custom            (third review of the merge) the segment and verify agents return what the
//                     JSON in HARNESS_CUSTOM says: {resolutions: {id: {footnote, quote, source,
//                     pincite}}, verdicts: {id: {...verdict fields}}, metadataFindings: [text],
//                     sourceIdentified: {bundle-key substring: text} (optional)}
import fs from 'node:fs'
import cp from 'node:child_process'
const [,, wfPath, argsPath, scenario = 'baseline'] = process.argv
const CUSTOM = scenario === 'custom' ? JSON.parse(process.env.HARNESS_CUSTOM || '{}') : {}
const src = fs.readFileSync(wfPath, 'utf8').replace(/^export const meta/m, 'const meta')
const fn = new Function('args', 'budget', 'agent', 'parallel', 'phase', 'log', 'pipeline', 'workflow', `return (async () => { ${src} })()`)
// (T14) workflow({ scriptPath }): runs a child script (a data module from workflow_data.py) the
// way the main script is run, with no hooks, and returns its value. HARNESS_NO_WORKFLOW=1 passes
// no hook, as a Claude Code without workflow() would.
const workflow = process.env.HARNESS_NO_WORKFLOW === '1' ? undefined : async ({ scriptPath }) => {
  const body = fs.readFileSync(scriptPath, 'utf8').replace(/^export const meta/m, 'const meta')
  return new Function(`return (async () => { ${body} })()`)()
}
const args = JSON.parse(fs.readFileSync(argsPath, 'utf8'))
let spent = 0
let currentPhase = ''
// budget.spent() is output tokens (what the runtime exposes); the workflow's gates no longer
// read it, they project by cost model, so every scenario leaves it uncapped here.
const budget = {
  spent: () => spent,
  total: 0,
  remaining: () => 1e9,
}
const prompts = []
const phases = []
const phase = (t) => { phases.push(t); currentPhase = t }
const logs = []
const log = (m) => logs.push(m)
const parallel = async (fns) => Promise.all(fns.map((f) => f()))
const ids = (prompt, re) => [...prompt.matchAll(new RegExp(re.source, 'g'))].map((m) => Number(m[1]))
const labels = []
// scenario "metadata" (T15): the stub texts. The test reads LONG back from the printed
// secondaryExistence; META_VERIFY_TEXT is written in both files.
const META_LONG = 'The draft gives the first page as 815, but the table of contents the journal itself publishes for volume 110 lists The Taxing Power Reconsidered as beginning at page 851 of the March 1997 issue, so the first page appears transposed and the pincite 820 would fall before the article begins; check the printed first page [source: https://journal.example/doe]'
const META_VERIFY_TEXT = 'The draft gives 1819; the reporter page dates the decision March 6, 1819, so the year stands but the parallel cite reads 4 Wheat. 316 [source: https://reporter.example/mcculloch]'
const metadataSecondary = (key) => {
  if (key.includes('harv')) return { identified: 'https://journal.example/doe (table of contents)', metadataFindings: [{ text: META_LONG, differs: true }] }
  if (key.includes('federalism')) return { identified: 'Search results: a library catalogue record', note: 'confirm: the edition; a catalogue lists a 3d ed. (2014).' }
  if (key.includes('cal l rev')) return { identified: 'https://lawreview.example/poe', metadataFindings: [{ text: 'Year may be 2022: a search snippet lists vol. 95, issue 2, as May 2022.', differs: true }] }
  return {}
}
const evidence = (extra = {}) => ({ posture: 'holding', locator: 'p. 436', sourceText: 'the power to tax involves the power to destroy', reason: 'stub', basis: 'authoritative-reproduction', claimBasis: 'anchor.sentence', ...extra })
const adverseFor = (id) => (id === 0 ? 'not_supported' : id === 1 ? 'contradicted' : 'supported')
const supportVerdict = (id) => {
  if (CUSTOM.supportVerdicts?.[id]) return { id, ...evidence(), ...CUSTOM.supportVerdicts[id] }
  if (scenario === 'baseline') return { id, verdict: 'supported', ...evidence() }
  if (scenario === 'bad-results') {
    if (id === 0) return { id, verdict: 'supported', ...evidence({ sourceText: '' }) }          // no passage
    if (id === 1) return { id, verdict: 'supported', ...evidence({ basis: 'citation-only' }) }  // not full text
    if (id === 2) return { id, verdict: 'supported', ...evidence({ claim: 'An invented stronger claim.' }) }
    if (id === 3) return { id, verdict: 'not_supported', ...evidence() }                       // adverse, no search
    return { id, verdict: 'supported', ...evidence() }
  }
  const v = ['adverse', 'budget-tight', 'lost-reviewer'].includes(scenario) ? adverseFor(id) : (scenario === 'downgrade' || scenario === 'retracted') && id === 0 ? 'contradicted' : 'supported'
  return { id, verdict: v, ...evidence(v === 'supported' ? {} : { searched: 'searched "tax", "destroy": only the general rule appears' }) }
}
async function agent(prompt, opts) {
  spent += 3000
  labels.push(opts.label || opts.phase)
  prompts.push({ label: opts.label || opts.phase, prompt, opts })
  const L = opts.label || ''
  if (L.startsWith('segment')) {
    const m = prompt.match(/--ids (\d+) (\d+)/)
    const units = m ? Array.from({ length: +m[2] - +m[1] }, (_, i) => +m[1] + i) : (prompt.match(/--pick ([\d ]+)/) || [, ''])[1].trim().split(/\s+/).filter(Boolean).map(Number)
    const retry = prompt.startsWith('RETRY')
    // 2026-11-12 scenarios: a first pass that drops every id, or that leaves a bare "Id." the
    // ledger can resolve (n.2's "See id. at 436" -> McCulloch), or one it cannot (n.5 has no Id.)
    if (scenario === 'custom') return { resolutions: units.filter((id) => CUSTOM.resolutions[id]).map((id) => ({ id, kind: 'secondary', ...CUSTOM.resolutions[id] })) }
    if (scenario === 'segment-missing' && !retry) return { resolutions: [] }
    if (scenario === 'segment-id') return { resolutions: units.map((id) => ({ id, footnote: 2, quote: 'q', source: 'Id. at 436', kind: 'unknown', pincite: '436' })) }
    if (scenario === 'segment-id-stuck') return { resolutions: units.map((id) => ({ id, footnote: 5, quote: 'q', source: 'Id.', kind: 'unknown', pincite: '' })) }
    return { resolutions: units.map((id) => ({ id, footnote: 1, quote: 'q', source: 'McCulloch v. Maryland, 17 U.S. (4 Wheat.) 316, 431 (1819)', kind: 'case', pincite: '431' })) }
  }
  // scenario "metadata-coverage" (1.6.43): one source found on the web, one not found, one found
  // as a local copy (scenario "metadata-coverage-zotero": as a Zotero record); only the first had
  // its whole citation compared with its own record.
  if (L.startsWith('exist-secondary') && scenario.startsWith('metadata-coverage')) return { sources: [...prompt.matchAll(/- key (.+?) \| /g)].map((m) => (
    m[1].includes('harv') ? { key: m[1], exists: true, basis: 'web' }
      : m[1].includes('federalism') ? { key: m[1], exists: false, basis: 'web', note: 'no catalogue record for this title' }
        : { key: m[1], exists: true, basis: scenario === 'metadata-coverage-zotero' ? 'zotero' : 'local' })) }
  if (L.startsWith('exist-secondary')) return { sources: [...prompt.matchAll(/- key (.+?) \| /g)].map((m) => ({ key: m[1], exists: true, basis: 'web', ...(scenario === 'metadata' ? metadataSecondary(m[1]) : {}) })) }
  // The fixture's real captions and dates (2026-11-23): the workflow now compares the draft's case
  // name and year with what the lookup returns, so a placeholder "X v. Y" would be a finding.
  if (L.startsWith('exist')) {
    const known = { '17 U.S. 316': ['McCulloch v. Maryland', '1819-03-06'], '5 U.S. 137': ['Marbury v. Madison', '1803-02-24'] }
    return { results: [...prompt.matchAll(/"(\d+ [A-Za-z. ]+ \d+)"/g)].map((m) => ({ citation: m[1], exists: true, caseName: (known[m[1]] || ['X v. Y'])[0], dateFiled: (known[m[1]] || [, '1819-03-06'])[1], basis: 'courtlistener-api' })) }
  }
  if (L.startsWith('history')) return { cases: [...prompt.matchAll(/- cite: ([^|]+?) \|/g)].map((m) => ({ cite: m[1].trim(), status: 'checked', historyBasis: 'none-found', confidence: 'moderate' })) }
  if (L.startsWith('verify-tail')) return { sources: [] }
  if (L.startsWith('zotero-sweep')) {
    const sw = (prompt.match(/--ids ([\d ]+)/) || [, ''])[1].trim().split(/\s+/).filter(Boolean).map(Number)
    if (scenario === 'sweep-hyphen') return { results: sw.map((id) => ({ id, found: false, needsReview: true,
      inlineHyphenCandidates: [{ key: '17 u s 316', candidate: 'estab-lished' }] })) }
    return { results: sw.map((id) => ({ id, found: true, status: 'verbatim', key: '17 u s 316', item: 'Z1', library: 'zotero-group', title: 'McCulloch text', page_in_file: 3, matched: 'the power to tax involves the power to destroy' })) }
  }
  if (L.startsWith('verify')) {
    const key = prompt.match(/SOURCE-BUNDLE KEY \(echo it back exactly\): (.+)/)[1].trim()
    const qids = ids(prompt, /\[id (\d+)\]/)
    const sids = ids(prompt, /\[support id (\d+)\]/)
    // (sixth review) CUSTOM.sourceIdentified: {substring of the bundle key: what the agent says it
    // read}, so a scenario can give a source a reporter-style citation; else the URL, as before
    const sid = Object.entries(CUSTOM.sourceIdentified || {}).find(([k]) => key.toLowerCase().includes(k.toLowerCase()))
    if (scenario === 'custom') return { sourceKey: key, sourceIdentified: sid ? sid[1] : 'https://journal.example/arbor', fetchBasis: 'direct-full-text',
      metadataFindings: (CUSTOM.metadataFindings || []).map((text) => ({ text, differs: true })),
      verdicts: qids.map((id) => ({ id, verdict: 'verbatim', severity: 'low', basis: 'direct-full-text', ...((CUSTOM.verdicts || {})[id] || {}) })),
      supportVerdicts: CUSTOM.supportVerdicts ? sids.map(supportVerdict) : [] }
    return { sourceKey: key, sourceIdentified: 'CourtListener', fetchBasis: 'authoritative-reproduction',
      ...(scenario === 'metadata' ? { metadataFindings: [{ text: META_VERIFY_TEXT, differs: true }] } : {}),
      verdicts: qids.map((id) => ({ id, verdict: ['sweep', 'sweep-hyphen'].includes(scenario) ? 'unverifiable' : 'verbatim', severity: 'low', basis: 'authoritative-reproduction', ...(scenario === 'metadata' ? { pinciteFinding: 'pin confirmed at 431', pinJudgment: 'confirmed' } : {}) })),
      supportVerdicts: sids.map((id) => ({ ...supportVerdict(id), sourceKey: scenario === 'bad-results' ? 'wrong-source' : key })) }
  }
  if (L.startsWith('support-tail') || L.startsWith('support')) {
    const keys = [...prompt.matchAll(/SOURCE-BUNDLE KEY \(echo exactly\): (.+)/g)].map((m) => m[1].trim())
    const sids = ids(prompt, /\[support id (\d+)\]/)
    const perKey = keys.map((k) => ({ sourceKey: k, supportVerdicts: [] }))
    // assign each id to the bundle whose block lists it
    const blocks = prompt.split(/SOURCE \(resolved/).slice(1)
    blocks.forEach((b, i) => { for (const id of ids(b, /\[support id (\d+)\]/)) perKey[i].supportVerdicts.push(supportVerdict(id)) })
    if (scenario === 'bad-results') perKey[0].supportVerdicts.push({ id: 999, verdict: 'supported', ...evidence() })
    if (!sids.length) return L.startsWith('support-tail') ? { sources: perKey } : perKey[0]
    return L.startsWith('support-tail') ? { sources: perKey } : perKey[0]
  }
  if (L.startsWith('re-verify-support')) {
    const id = Number(L.split('#')[1])
    if (CUSTOM.supportReviews?.[id]) return { id, ...CUSTOM.supportReviews[id] }
    if (scenario === 'lost-reviewer') return null
    if (scenario === 'downgrade') return { id, upheld: false, verdict: 'supported_qualified', posture: 'dissent', sourceText: 'the dissent says so', locator: 'p. 440', reason: 'posture' }
    if (scenario === 'retracted') return { id, upheld: false, verdict: 'supported', sourceText: 'the court held exactly this', locator: 'p. 431', reason: 'paraphrased-claim' }
    return { id, upheld: true, verdict: adverseFor(id), sourceText: 'reviewer passage', locator: 'p. 436', searched: 'reviewer searched "tax", "destroy"', reason: 'stands' }
  }
  if (L.startsWith('re-verify')) { const id = Number(L.split('#')[1]); return { id, upheld: true, verdict: 'mismatch', severity: 'high', reason: 'stands' } }
  if (L === 'typeface-as-set') {
    if (scenario === 'as-set-fails') return null
    const results = []
    for (const line of prompt.split('\n')) {
      const m = line.match(/^(\S+) "([^"]+)"(?: --fmt "([^"]+)")? --(nonce|run-tag) ([A-Za-z0-9_-]+) --items ([0-9a-f]+)$/)
      if (!m) continue
      const run = cp.spawnSync(process.env.AS_SET_PYTHON, [m[2], ...(m[3] != null ? ['--fmt', m[3]] : []), `--${m[4]}`, m[5], '--items', m[6]], { encoding: 'utf8' })
      try { results.push(...(JSON.parse(run.stdout).results || [])) } catch (e) { /* the script refused: no results */ }
    }
    if (scenario === 'as-set-tampered') for (const r of results) if (r.as_set) r.as_set = r.as_set.replace(/<\/i>(.)/, '$1</i>')
    return { results }
  }
  if (opts.phase === 'Form') return { findings: [], conventions: [] }
  if (opts.phase === 'Report' && scenario.startsWith('as-set')) {
    const head = prompt.indexOf('=== CITATION FORM (own section')
    const tail = prompt.indexOf('\n=== CITATION-FORM CONVENTIONS')
    const items = JSON.parse(prompt.slice(prompt.indexOf('\n[', head) + 1, prompt.lastIndexOf(']', tail) + 1))
    // 'as-set-swapped' lists each find string under the next item's location; 'as-set-markish'
    // adds a line of text that looks like a mark (review, 2026-12-25)
    const at = (k) => (scenario === 'as-set-swapped' ? items[(k + 1) % items.length].location : items[k].location)
    const entry = (f, k) => scenario === 'as-set-unplaced' ? `- ${f.find} (${at(k)}) — ${f.problem}` : `- ${at(k)} — \`${f.find}\` — ${f.problem} — ${f.fix}`
    return { report: ['# report', '', '## Citation form',
      ...(scenario === 'as-set-markish' ? ['', '### Short forms', '- n.1 — `see \u27e6as set 1\u27e7 here` — stray — also \u27e6as set 2\u27e7'] : []), '', '### Typeface',
      ...items.map(entry)].join('\n') }
  }
  if (opts.phase === 'Report') { if (process.env.REPORT_PROMPT_OUT) fs.writeFileSync(process.env.REPORT_PROMPT_OUT, prompt); return { report: '# report' } }
  throw new Error('unstubbed agent ' + L)
}
const out = await fn(args, budget, agent, parallel, phase, log, null, workflow)
const result = {
  scenario,
  phases,
  agents: labels,
  exitState: out.exitState,
  degradation: out.degradation,
  support: out.counts.support,
  ledger: Object.fromEntries(out.ledger.map((x) => [`${x.n}:${x.i}`, x.d])),
  findings: out.support.map((f) => ({ id: f.id, verdict: f.verdict, first: f.firstVerdict, artifact: !!f.artifact, unaudited: !!f.unaudited, rejected: !!f.rejected, reverified: !!f.reverified, claim: f.claim, claimBasis: f.claimBasis, claimNote: f.claimNote || '' })),
  items: out.findings.items.filter((i) => i.kind.startsWith('support')).map((i) => [i.kind, i.verdict, i.footnote]),
  allItems: out.findings.items,
  exported: out.findings.support,
  spend: out.spend,
  counts: { verbatim: out.counts.verbatim, unverifiable: out.counts.unverifiable, quotesNotChecked: out.counts.quotesNotChecked },
  logs,
  // (fifth review) the verify prompts' text, so a test can see what the agent is told about pinJudgment
  verifyPrompts: prompts.filter((p) => /^verify/.test(p.label)).map((p) => p.prompt),
  verifyKeys: prompts.filter((p) => /^verify/.test(p.label)).map((p) => ((p.prompt.match(/SOURCE-BUNDLE KEY \(echo it back exactly\): (.+)/) || [])[1] || '').trim()),
  secondaryExistence: out.secondaryExistence,
  coverage: out.findings.coverage,
  // (1.6.55) the report, the form findings, the as-set count and the as-set agent's prompts
  report: out.report,
  formFindings: out.formFindings,
  formTypefaceAsSet: out.counts.formTypefaceAsSet,
  formTypefaceAsSetUnplaced: out.counts.formTypefaceAsSetUnplaced,
  asSetPrompts: prompts.filter((p) => p.label === 'typeface-as-set').map((p) => p.prompt),
  reportPromptAsSetFree: prompts.filter((p) => p.opts && p.opts.phase === 'Report').every((p) => !p.prompt.includes('\u27e6') && !p.prompt.includes('asSet')),
  // prompt facts the Zotero scenario checks (no prompt text leaves the harness)
  prompts: prompts.map((p) => ({
    label: p.label,
    hasCostOpt: 'cost' in p.opts,
    mentionsZoteroTool: /zotero_search_items|zotero_item_fulltext|zotero_item_metadata/.test(p.prompt),
    saysNotInZotero: /ZOTERO: no match in the libraries selected for this run/.test(p.prompt),
    textOnDisk: (p.prompt.match(/FULL TEXT is already on disk at (\S+)/) || [])[1] || '',
    toolCap: Number((p.prompt.match(/at most (\d+) tool calls/) || [])[1] || 0),
  })),
  // (M2-P) every prompt in order with its label, only when HARNESS_ALL_PROMPTS is set (the output
  // is large), and the echo of args.projectMemory
  allPrompts: process.env.HARNESS_ALL_PROMPTS ? prompts.map((p) => ({ label: p.label, prompt: p.prompt })) : undefined,
  projectMemory: out.projectMemory,
  hasProjectMemoryKey: Object.prototype.hasOwnProperty.call(out, 'projectMemory'),
}
console.log(JSON.stringify(result))

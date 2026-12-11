#!/usr/bin/env node
// recount_links.mjs: the memo link check, run again on a saved memo (1.6.44, second review).
//
//   node recount_links.mjs <workflow output file> <saved memo.md>
//
// For a memo changed by hand after the workflow ran (an outstanding edit applied by the session
// that adds or removes a citation or a link), so that its "Links to sources" block is true of the
// memo as delivered. It runs the same code the workflow ran, read from legal-research.workflow.js
// beside this file (the regions marked "recount-links"), on the saved memo, with the authorities
// and the addresses the run held taken from the output file's links.recheck. Nothing is fetched
// and nothing is written: it prints one JSON object.
//
//   block       the new "Links to sources" block, to put in place of oldBlock
//   oldBlock    the block the saved memo carries now ('' if none)
//   memo        the whole memo with the new block (and any change the check made to the text)
//   bodyChanged true when the check changed the memo's text as well as the block: a link the run
//               does not hold, or a link form that renders and is not kept, was taken out or made
//               inert; then the whole memo field is the version to save
//   counts      the block's counts (sourcesCited, sourcesLinked, sourcesUnlinked, linksRemoved,
//               linksOther, linksUntied, linksRelative, linksHtml, citationsUnlisted)
//
// Exit status 2 when the output file has no links.recheck (a run before 1.6.44's second review):
// then the memo is delivered with a line saying its link counts predate the hand edit.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const [outFile, memoFile] = process.argv.slice(2)
if (!outFile || !memoFile) {
  console.error('usage: node recount_links.mjs <workflow output file> <saved memo.md>')
  process.exit(1)
}

// The workflow's return value: under "result" in the task output (as an object or as a JSON
// string), or the whole document when the file is the bare result (save_memo.py's find_result).
function findResult(data) {
  for (let seen = 0; (typeof data === 'object' && data) || typeof data === 'string'; seen++) {
    if (seen >= 4) return null
    if (typeof data === 'string') { try { data = JSON.parse(data) } catch { return null } continue }
    if (typeof data.memo === 'string') return data
    data = data.result
  }
  return null
}
const result = findResult(fs.readFileSync(outFile, 'utf8'))
const recheck = result && result.links && result.links.recheck
if (!recheck) {
  console.error('the output file has no links.recheck (a run before plugin 1.6.44): the link counts cannot be recomputed; say in the memo that they predate the hand edit')
  process.exit(2)
}

// The saved memo, split at its "Links to sources" block: what is before it is checked; the block
// runs to the next rule (---), heading, or the end; what follows (a footer, the quotation check's
// addendum) is kept as it is.
const saved = fs.readFileSync(memoFile, 'utf8')
const at = saved.lastIndexOf('\n**Links to sources.**') >= 0 ? saved.lastIndexOf('\n**Links to sources.**') + 1 : (saved.startsWith('**Links to sources.**') ? 0 : -1)
let before = saved, oldBlock = '', after = ''
if (at >= 0) {
  const rest = saved.slice(at)
  const end = rest.search(/\n(?:[ \t]*(?:---+|\*\*\*+|___+)[ \t]*\n|#{1,6}[ \t])/)
  oldBlock = (end >= 0 ? rest.slice(0, end) : rest).replace(/\s+$/, '')
  before = saved.slice(0, at)
  after = end >= 0 ? rest.slice(end).replace(/^\n+/, '') : ''
}

// The workflow's own code, in the order it stands in the file.
const wf = fs.readFileSync(path.join(HERE, 'legal-research.workflow.js'), 'utf8')
const regions = (name) => {
  const out = []
  const open = `// <recount-links: ${name}>`, close = `// </recount-links: ${name}>`
  for (let i = wf.indexOf(open); i >= 0; i = wf.indexOf(open, i + 1)) {
    const j = wf.indexOf(close, i)
    if (j < 0) throw new Error(`unclosed recount-links region ${name}`)
    out.push(wf.slice(wf.indexOf('\n', i) + 1, j))
  }
  if (!out.length) throw new Error(`no recount-links region ${name} in the workflow`)
  return out.join('\n')
}

// What the check reads from the rest of the workflow, rebuilt from links.recheck. A source known
// only as a local file or a Zotero record keeps that standing (knownOf); everything else the run
// held is given back to hold() with its tier and citation; what the run's own check took out of
// the memo (LINKS_PRIOR) stays disclosed in the new block.
const prelude = `
const log = () => {}
const coverageGaps = []
const final = { tableOfAuthorities: '', limits: '' }
const unappliedNotice = ''
let memo = RECHECK_MEMO
const tagged = RECHECK.authorities.map((a, i) => ({ citation: a.citation, url: a.url || '', gi: i, v: { verdict: a.verdict || '', examined: a.examined !== false, url: (a.urls || [])[0] || '', urls: a.urls || [] } }))
const surveyed = RECHECK.known.map((k) => ({ citation: k.citation, url: k.local ? '/local-file' : '', zoteroKey: k.zotero ? 'z' : '' }))
const pool = [], readFindings = [], gapFindings = []
const LINKS_PRIOR = { removed: [], other: [], relative: [], ...(RECHECK.prior || {}) }
`
const body = `${prelude}
${regions('helpers')}
for (const e of RECHECK.held) hold(e.url, e.tier, e.citation)
${regions('check')}
const lastPass = neutralise(memo, true)
return { memo: lastPass.text, linkBlock, counts: { sourcesCited: nCited, sourcesLinked: nLinked, sourcesUnlinked: unlinkedRows.length, linksRemoved: linksRemoved.length, linksOther: linksOther.length, linksUntied: linksUntied.length, linksRelative: linksRelative.length, linksHtml: htmlKept.length, citationsUnlisted: nUnlisted } }
`
// eslint-disable-next-line no-new-func
const run = new Function('RECHECK', 'RECHECK_MEMO', body)
const r = run(recheck, before.replace(/\s+$/, ''))
const blockAt = r.memo.lastIndexOf('\n**Links to sources.**')
const newBody = blockAt >= 0 ? r.memo.slice(0, blockAt) : r.memo
const block = blockAt >= 0 ? r.memo.slice(blockAt + 1).replace(/\s+$/, '') : ''
const memoOut = r.memo.replace(/\s+$/, '') + '\n' + (after ? '\n' + after : '')
console.log(JSON.stringify({
  block,
  oldBlock,
  memo: memoOut.endsWith('\n') ? memoOut : memoOut + '\n',
  bodyChanged: newBody.replace(/\s+$/, '') !== before.replace(/\s+$/, ''),
  counts: r.counts,
}, null, 1))

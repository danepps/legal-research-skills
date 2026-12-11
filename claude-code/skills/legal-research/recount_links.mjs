#!/usr/bin/env node
// recount_links.mjs: the memo link check, run again on a saved memo (1.6.44, second and third
// reviews).
//
//   node recount_links.mjs <workflow output file> <saved memo.md> [--edited]
//
// For a memo changed by hand after the workflow ran (an outstanding edit applied by the session
// that adds or removes a citation or a link), so that its "Links to sources" block is true of the
// memo as delivered. It runs the same code the workflow ran, read from legal-research.workflow.js
// beside this file (the regions marked "recount-links"), on the saved memo, with the authorities
// and the addresses the run held taken from the output file's links.recheck. Nothing is fetched
// and nothing is written: it prints one JSON object.
//
// The memo must be this run's (third review). Its text is compared with the hash of the memo the
// run returned (links.recheck.memoHash): from its first "## " heading to its "Links to sources"
// block. A memo whose text differs is refused (exit 3) unless --edited says it is this run's memo
// changed by hand; even then the block the run wrote must stand in it word for word. With
// --edited, what the run's own check took out is not listed as if it described the edited memo:
// the block says how many addresses that check took out before the edit, and that they are not
// listed.
//
// Everything after the block (a section added by the session, the footer save_memo.py writes, the
// quotation check's addendum) is memo text: it is checked and counted like the rest, and the new
// block takes the old one's place.
//
//   block       the new "Links to sources" block, to put in place of oldBlock
//   oldBlock    the block the saved memo carries now
//   memo        the whole memo with the new block (and any change the check made to the text)
//   bodyChanged true when the check changed the memo's text as well as the block: a link the run
//               does not hold, or a character that could start a link, was taken out or escaped;
//               then the whole memo field is the version to save
//   edited      whether --edited was given
//   counts      the block's counts (sourcesCited, sourcesLinked, sourcesUnlinked, linksRemoved,
//               linksOther, linksUntied, linksRelative, linksHtml, citationsUnlisted)
//
// Exit status: 0 on success; 1 on a usage error; 2 when the output file has no links.recheck (a
// run before 1.6.44's second review: the memo is delivered with a line saying its link counts
// predate the hand edit); 3 when the memo is not this run's memo as saved (another memo, or one
// edited by hand without --edited, or one whose block is not the run's).
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const args = process.argv.slice(2)
const edited = args.includes('--edited')
const [outFile, memoFile, ...extra] = args.filter((a) => a !== '--edited')
if (!outFile || !memoFile || extra.length) {
  console.error('usage: node recount_links.mjs <workflow output file> <saved memo.md> [--edited]')
  process.exit(1)
}
const refuse = (why) => { console.error(why); process.exit(3) }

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
// eslint-disable-next-line no-new-func
const { memoBodyOf, memoHashOf } = new Function(`${regions('hash')}\nreturn { memoBodyOf, memoHashOf }`)()

// The saved memo, split at the block the run wrote, found word for word: what is before it and
// what is after it are both memo text.
const saved = fs.readFileSync(memoFile, 'utf8').replace(/\r\n?/g, '\n')
const runMemo = String(result.memo).replace(/\r\n?/g, '\n')
const runAt = runMemo.lastIndexOf('\n**Links to sources.**')
const oldBlock = runAt >= 0 ? runMemo.slice(runAt + 1).replace(/\s+$/, '') : ''
const at = oldBlock ? saved.lastIndexOf(oldBlock) : -1
if (oldBlock && at < 0) refuse("the memo given does not carry the \"Links to sources\" block this run wrote: it is not this run's memo, or its block was changed by hand; give the run's saved memo")
const before = at >= 0 ? saved.slice(0, at).replace(/\s+$/, '') : saved.replace(/\s+$/, '')
const after = at >= 0 ? saved.slice(at + oldBlock.length).replace(/^\s+/, '').replace(/\s+$/, '') : ''

// Is it the memo the run saved? Its text up to the block, hashed as the workflow hashed it (a
// memo with no block: as many characters as the run's had, and then nothing but a footer).
const want = String(recheck.memoHash || '')
const len = Number(want.split(':')[1])
const same = Boolean(want) && Number.isFinite(len) && memoHashOf(at >= 0 ? before : saved, len) === want
  && (at >= 0 ? memoBodyOf(before).length === len : /^\s*(?:(?:---+|\*\*\*+|___+)[ \t]*\n[\s\S]*)?$/.test(memoBodyOf(saved).slice(len)))
if (!same && !edited) refuse(`the memo given is not the memo this run saved: its text differs from the run's (${want ? 'a different memo, or this one changed by hand' : 'the output file records no hash of the memo'}). If it is this run's memo edited by hand, run again with --edited; the run's own removals will then be counted but not listed.`)

// What the check reads from the rest of the workflow, rebuilt from links.recheck. A source known
// only as a local file or a Zotero record keeps that standing (knownOf); everything else the run
// held is given back to hold() with its tier and citation. What the run's own check took out of
// the memo (LINKS_PRIOR) stays listed in the new block only when the memo is the run's as saved;
// after a hand edit the block gives its count and says it is not listed.
const prior = RECHECK_PRIOR_OF(recheck.prior)
function RECHECK_PRIOR_OF(p) {
  const q = { removed: [], other: [], relative: [], html: [], ...(p || {}) }
  return { removed: q.removed || [], other: q.other || [], relative: q.relative || [], html: q.html || [] }
}
const prelude = `
const log = () => {}
const coverageGaps = []
const final = { tableOfAuthorities: '', limits: '' }
const unappliedNotice = ''
let memo = RECHECK_MEMO
const tagged = RECHECK.authorities.map((a, i) => ({ citation: a.citation, url: a.url || '', gi: i, v: { verdict: a.verdict || '', examined: a.examined !== false, url: (a.urls || [])[0] || '', urls: a.urls || [] } }))
const surveyed = RECHECK.known.map((k) => ({ citation: k.citation, url: k.local ? '/local-file' : '', zoteroKey: k.zotero ? 'z' : '' }))
const pool = [], readFindings = [], gapFindings = []
const LINKS_PRIOR = PRIOR
`
const body = `${prelude}
${regions('helpers')}
for (const e of RECHECK.held) hold(e.url, e.tier, e.citation)
${regions('check')}
const lastPass = neutralise(memo, true)
return { memo: lastPass.text, linkBlock, marker: RECOUNT_AFTER, counts: { sourcesCited: nCited, sourcesLinked: nLinked, sourcesUnlinked: unlinkedRows.length, linksRemoved: linksRemoved.length, linksOther: linksOther.length, linksUntied: linksUntied.length, linksRelative: linksRelative.length, linksHtml: htmlKept.length, citationsUnlisted: nUnlisted } }
`
// eslint-disable-next-line no-new-func
const run = new Function('RECHECK', 'RECHECK_MEMO', 'PRIOR', body)
const MARK = 'Recount-text-after-the-block-7f3a2c'
if (saved.includes(MARK)) refuse('the memo contains the recount marker text; it cannot be recounted')
const r = run(recheck, after ? `${before}\n\n${MARK}\n\n${after}` : before, same ? prior : { removed: [], other: [], relative: [], html: [] })
if (r.marker !== MARK) throw new Error('the workflow and recount_links.mjs disagree on the marker for text after the block')
let blockAt = r.memo.lastIndexOf('\n**Links to sources.**')
let block = blockAt >= 0 ? r.memo.slice(blockAt + 1).replace(/\s+$/, '') : ''
if (block && !same) {
  const n = prior.removed.length + prior.other.length, m = prior.relative.length
  const one = (k, a, b) => (k === 1 ? a : b)
  block += ` These counts were made again after the memo was changed by hand.${n || m ? ` Before that change the run's own check had ${[n ? `taken ${n} ${one(n, 'address', 'addresses')} out of the memo` : '', m ? `reduced ${m} relative ${one(m, 'link', 'links')} to ${one(m, 'its', 'their')} words` : ''].filter(Boolean).join(' and ')}; ${one(n + m, 'it is', 'they are')} not listed here, because the list described the memo before the change.` : ''}`
}
let text = blockAt >= 0 ? r.memo.slice(0, blockAt) : r.memo
let tail = ''
const mk = text.indexOf(MARK)
if (mk >= 0) { tail = text.slice(mk + MARK.length).replace(/^\s+/, '').replace(/\s+$/, ''); text = text.slice(0, mk) }
text = text.replace(/\s+$/, '')
const memoOut = [text, block, tail].filter(Boolean).join('\n\n') + '\n'
const savedOut = [before, oldBlock, after].filter(Boolean).join('\n\n') + '\n'
console.log(JSON.stringify({
  block,
  oldBlock,
  memo: memoOut,
  bodyChanged: text !== before || tail !== after,
  edited,
  counts: r.counts,
}, null, 1))
void savedOut

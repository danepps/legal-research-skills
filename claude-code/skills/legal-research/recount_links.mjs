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
// The memo must be this run's (third and fourth reviews). What is required:
//
//   without --edited  the memo is the run's as saved: its text from its first "## " heading to its
//                     "Links to sources" block hashes to links.recheck.memoHash, it carries the
//                     run's block word for word, and the recount of it gives back that same block
//                     and changes no text (so text after the block, such as the footer save_memo.py
//                     writes, adds nothing the block does not already say). The run's removals are
//                     then listed as the run listed them.
//   with --edited     the memo is the run's changed by hand. Its text may differ anywhere except
//                     the block, which must stand in it word for word, or be a block an earlier
//                     recount wrote (fifth review): one ending with the run's check reference line.
//                     The reference is a hash of the authorities and addresses the run held, of
//                     the counts of what its check took out and of the memo's text as the check
//                     left it, so another run's memo, whose block would otherwise read the same,
//                     is not taken for this one (fifth review: the text, since two memos holding
//                     the same authorities shared one). A run that wrote no block cannot vouch for
//                     a changed memo: refused. What the run's own check took out is never listed
//                     (the list described the memo before the change); the new block says how many
//                     addresses it took out and how many relative links it reduced, even when the
//                     edited memo leaves nothing else to count.
//
// Anything else is refused (exit 3). The check is of identity, not of authorship: a memo copied
// with this run's block in it would pass, as it would carry this run's authorities and addresses.
//
// An output file from plugin 1.6.44 or earlier records no check reference (fifth review). Its
// memo, untouched, is recounted as 1.6.44 recounted it: the text must hash as saved, and the block
// is the one the check gives now, with no reference line. With --edited it exits 2, as for an
// output with no links.recheck: such a block cannot tell its run's memo from another.
//
// Everything after the block (a section added by the session, the footer save_memo.py writes, the
// quotation check's addendum) is memo text: it is checked and counted like the rest, its
// indentation kept, and the new block takes the old one's place.
//
//   block       the new "Links to sources" block, to put in place of oldBlock
//   oldBlock    the block the saved memo carries now (the run's, or an earlier recount's)
//   memo        the whole memo with the new block (and any change the check made to the text)
//   bodyChanged true when the check changed the memo's text as well as the block: a link the run
//               does not hold, or a character that could start a link, was taken out or escaped;
//               then the whole memo field is the version to save
//   edited      whether --edited was given
//   counts      the block's counts (sourcesCited, sourcesLinked, sourcesUnlinked, linksRemoved,
//               linksOther, linksUntied, linksRelative, linksHtml, citationsUnlisted)
//
// Exit status: 0 on success; 1 on a usage error; 2 when the output file has no links.recheck (a
// run before 1.6.44's second review), or has no check reference and --edited is given (a 1.6.44
// run): the memo is delivered with a line saying its link counts predate the hand edit; 3 when
// the memo is not this run's memo as saved (another memo, or one edited by hand without
// --edited, or one whose block is not the run's).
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

// The lines of a "Links to sources" block that are not the block's own (sixth review). A block is
// what the workflow's linkBlockCore and linkBlock write, and the note this script adds after a
// hand edit: a first paragraph ("**Links to sources.** ..."), with its "Not linked:" rows; then,
// each after a blank line, the parts for links taken out (other source, unheld), links kept
// untied (each with its rows), HTML anchors and relative links; the hand-edit note; the
// reference line. The forms below are those sentences with their numbers and words left open;
// test_workflow_pipeline.py recounts blocks holding every part to keep the two in step. Returns
// the lines that fit no form where they stand ([] when every line does).
// A row whose address is on a host the run's settings excluded (ST1) gives it in words, 'an address
// on a site the settings exclude', and a 'Not linked' row then says that the run's only address
// for the authority is on such a site; the hosts come from links.recheck.excluded.
// A row must also be one the block could write for this run (seventh review: the row forms take
// any backticked text, so a bullet typed under a list was taken for a row and lost): rowOk(kind,
// line), the workflow's blockRowOk, checks a 'Not linked' row against the rows the run's
// authorities would get, and an address row's address against the addresses the run holds.
function blockStray(block, rowOk) {
  const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const CAVEAT = esc("A link is counted as linking an authority only where its words and the citation after them name that authority alone and the run holds the link's address for it; the check does not establish that the page at an address is the right one for the source, or that the address still answers.")
  const VOUCH = esc('Each link kept in the text has an address that an agent of this run reported when it searched for, looked up or opened a source')
    + `(?:${esc(', or is the Caselaw Access Project page of a U.S. Reports citation a checker of this run confirmed')})?(?:${esc(', or was given in the question')})?`
  const N = String.raw`\d+ links? (?:was|were)`
  const whole = (s) => new RegExp(`^(?:${s})$`)
  const HEAD = [
    String.raw`\*\*Links to sources\.\*\* (?:The one authority this memo cites is|All \d+ authorities this memo cites are) linked in its text\. ${VOUCH}; a script compared every address in the memo with those and found none that the run does not hold\. ${CAVEAT}`,
    String.raw`\*\*Links to sources\.\*\* (?:(?:Of the \d+ (?:authority|authorities) this memo cites, \d+ (?:is|are) linked in its text\.|This memo cites no authority listed for this run's cite-check\.) )?(?:\d+ citations? in the text match(?:es)? no authority listed for this run's cite-check, so (?:it is|they are) not in that count and (?:was|were) not checked for a link\. )?(?:${VOUCH}\. )?${CAVEAT}`,
    String.raw`\*\*Links to sources\.\*\* As changed by hand, the memo cites no authority listed for this run's cite-check, and the check found no link to count\.`,
  ].map(whole)
  const HEAD_ROWS = whole(String.raw`\*\*Links to sources\.\*\* (?:(?:Of the \d+ (?:authority|authorities) this memo cites, \d+ (?:is|are) linked in its text\.|This memo cites no authority listed for this run's cite-check\.) )?(?:\d+ citations? in the text match(?:es)? no authority listed for this run's cite-check, so (?:it is|they are) not in that count and (?:was|were) not checked for a link\. )?(?:${VOUCH}\. )?${CAVEAT} Not linked:`)
  const NOT_LINKED_ROW = whole(String.raw`- .+: (?:the run holds no address for it\.|known from the Zotero library's record only, which gives no address\.|a local file\.|not linked in the text; the tool made the address of its Caselaw Access Project page, \[[^\]\n]*\]\([^\s()]*\), from the U\.S\. Reports citation a checker of this run confirmed\.|not linked in the text; the run's address for it is \[[^\]\n]*\]\([^\s()]*\)\.|not linked in the text; the run's only address for it is on a site the settings exclude\.)`)
  const CODE_ROW = (word) => whole(String.raw`- (?:\x60.*\x60|an address on a site the settings exclude)(?: \(${word}: .*\))?`)
  const LIST_PARTS = [
    [whole(String.raw`${N} taken out of the memo because (?:its words name|their words name) an authority listed for this run and the run does not hold (?:its address|their addresses) for that authority: it holds (?:it|them) for a different source, or only because the question gave (?:it|them):`), CODE_ROW('on'), 'on'],
    [whole(String.raw`${N} taken out of the memo because (?:its address is not one|their addresses are not ones) this run holds\. (?:It|They) may be right; nothing in the run's record vouches for (?:it|them):`), CODE_ROW('after'), 'after'],
    [whole(String.raw`${N} kept that the check could not tie to a listed source: (?:its words and the citation after them name|their words and the citations after them name) no authority listed for this run, or leave a doubt which one, or the run holds (?:its address|their addresses) for no source\. (?:It is|They are) not counted as linking any authority:`), CODE_ROW('on'), 'on'],
  ]
  const LINE_PARTS = [
    whole(String.raw`${N} written as an HTML anchor to an address the run holds and (?:was|were) rewritten as a Markdown link, judged like any other\.`),
    whole(String.raw`${N} reduced to (?:its|their) words because (?:its destination is a relative path|their destinations are relative paths), which a published memo has no base address to resolve against\. (?:It is|They are) not in the lists above\.`),
    whole(String.raw`These counts were made again after the memo was changed by hand\.(?: Before that change the run's own check had (?:taken \d+ (?:address|addresses) out of the memo(?: and reduced \d+ relative links? to (?:its|their) words)?|reduced \d+ relative links? to (?:its|their) words); (?:it is|they are) not listed here, because the list described the memo before the change\.)?`),
  ]
  const REF = whole(String.raw`Link check reference: [0-9a-f]{16}\.`)
  const lines = block.split('\n')
  const last = lines.length - 1
  const stray = []
  let rows = null // the form of the rows the line before opened, if any, and their kind
  let fresh = false // the line before was blank
  lines.forEach((line, k) => {
    if (!line.trim()) { rows = null; fresh = true; return }
    const was = fresh
    fresh = false
    if (k === 0) {
      if (HEAD_ROWS.test(line)) rows = [NOT_LINKED_ROW, 'not-linked']
      else if (!HEAD.some((re) => re.test(line))) stray.push(line)
      return
    }
    if (rows && rows[0].test(line)) { if (rowOk && !rowOk(rows[1], line)) stray.push(line); return }
    if (k === last && REF.test(line)) return // the line that ends the block, named only if it is not one
    if (was) {
      const lp = LIST_PARTS.find(([re]) => re.test(line))
      if (lp) { rows = [lp[1], lp[2]]; return }
      if (LINE_PARTS.some((re) => re.test(line))) return
    }
    stray.push(line)
  })
  return stray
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

// The run's check reference (fourth review). An output file written by plugin 1.6.44 has none
// (fifth review): its untouched memo is recounted as 1.6.44 recounted it, and a memo changed by
// hand cannot be identified as its run's, so its counts are said to predate the change (exit 2).
const ref = String(recheck.ref || '')
if (!ref && edited) {
  console.error("the output file is from plugin 1.6.44 or earlier, whose block carries no check reference: a memo changed by hand cannot be identified as this run's, so its link counts cannot be recomputed; say in the memo that they predate the hand edit")
  process.exit(2)
}
const refLine = ref ? `Link check reference: ${ref}.` : ''

// The saved memo, split at the block: what is before it and what is after it are both memo text.
// The block is the one the run wrote, found word for word; with --edited, a block a recount wrote
// after an earlier hand edit is found by the run's reference line, which every recount keeps
// (fifth review: a second edited recount looked for the run's first block and refused).
const saved = fs.readFileSync(memoFile, 'utf8').replace(/\r\n?/g, '\n')
const runMemo = String(result.memo).replace(/\r\n?/g, '\n')
const runAt = runMemo.lastIndexOf('\n**Links to sources.**')
const runBlock = runAt >= 0 ? runMemo.slice(runAt + 1).replace(/\s+$/, '') : ''
let at = runBlock ? saved.lastIndexOf(runBlock) : -1
let oldBlock = at >= 0 ? runBlock : ''
if (runBlock && at < 0 && edited && refLine) {
  const r = saved.lastIndexOf(`\n${refLine}`)
  const s0 = r >= 0 && /^[ \t]*(?:\n|$)/.test(saved.slice(r + 1 + refLine.length)) ? saved.lastIndexOf('\n**Links to sources.**', r) : -1
  if (s0 >= 0) { at = s0 + 1; oldBlock = saved.slice(at, r + 1 + refLine.length) }
}
// A block found by its reference line is claimed whole, so it must hold nothing the recount does
// not write itself (sixth review: a section typed between "**Links to sources.**" and the
// reference line was taken for block and silently left out of the new memo). Every line of it
// must be one of the block's own forms (blockStray, below), and each row one the block could
// write for this run (seventh review; checked once the run's data is loaded, below); otherwise the
// recount refuses and names the lines, and nothing is deleted.
const strayCheck = (rowOk) => {
  if (!(runBlock && at >= 0 && oldBlock !== runBlock)) return
  const stray = blockStray(oldBlock, rowOk)
  if (stray.length) refuse(`between "**Links to sources.**" and the block's reference line stands text that is not one the recount writes, so replacing the block would lose it: ${stray.map((l) => JSON.stringify(l)).join(', ')}. Move that text out of the block (above "**Links to sources.**", or after the reference line) and run the recount again.`)
}
strayCheck(null)
if (runBlock && at < 0) refuse(`the memo given does not carry the "Links to sources" block this run wrote${edited && refLine ? ', or a block ending with its check reference' : ''}: it is not this run's memo, or its block was changed by hand; give the run's saved memo`)
const before = at >= 0 ? saved.slice(0, at).replace(/\s+$/, '') : saved.replace(/\s+$/, '')
// Text after the block, its first line's indentation kept (fourth review: four spaces there make
// code, which no reader links): only the blank lines before it and the white space after it go.
const after = at >= 0 ? saved.slice(at + oldBlock.length).replace(/^(?:[ \t]*\n)+/, '').replace(/^[ \t]+$/, '').replace(/\s+$/, '') : ''

// Is it the memo the run saved? Its text up to the block, hashed as the workflow hashed it (a
// memo with no block: as many characters as the run's had, and then nothing but a footer).
const want = String(recheck.memoHash || '')
const len = Number(want.split(':')[1])
const same = Boolean(want) && Number.isFinite(len) && memoHashOf(at >= 0 ? before : saved, len) === want
  && (at >= 0 ? memoBodyOf(before).length === len : /^\s*(?:(?:---+|\*\*\*+|___+)[ \t]*\n[\s\S]*)?$/.test(memoBodyOf(saved).slice(len)))
if (!same && !edited) refuse(`the memo given is not the memo this run saved: its text differs from the run's (${want ? 'a different memo, or this one changed by hand' : 'the output file records no hash of the memo'}). If it is this run's memo edited by hand, run again with --edited; the run's own removals will then be counted but not listed.`)
// With --edited the memo is this run's only if it carries the run's block, which ends with the
// run's check reference (fourth review). A run that wrote no block left nothing to identify a
// changed memo by.
if (edited && !runBlock && !same) refuse("this run wrote no \"Links to sources\" block, so a memo changed by hand cannot be identified as this run's; the counts cannot be recomputed")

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
const LINKS_REF = String(RECHECK.ref || '')
const LINKS_NOTE = NOTE
const LINKS_EXCLUDED = (Array.isArray(RECHECK.excluded) ? RECHECK.excluded : []).filter((h) => typeof h === 'string' && /^[a-z0-9-]+(?:\.[a-z0-9-]+)+$/.test(h))
`
const body = `${prelude}
${regions('helpers')}
for (const e of RECHECK.held) hold(e.url, e.tier, e.citation)
${regions('check')}
const lastPass = neutralise(memo, true)
return { memo: lastPass.text, linkBlock, marker: RECOUNT_AFTER, rowOk: blockRowOk, counts: { sourcesCited: nCited, sourcesLinked: nLinked, sourcesUnlinked: unlinkedRows.length, linksRemoved: linksRemoved.length, linksOther: linksOther.length, linksUntied: linksUntied.length, linksRelative: linksRelative.length, linksHtml: htmlKept.length, citationsUnlisted: nUnlisted } }
`
// eslint-disable-next-line no-new-func
const run = new Function('RECHECK', 'RECHECK_MEMO', 'PRIOR', 'NOTE', body)
const MARK = 'Recount-text-after-the-block-7f3a2c'
if (saved.includes(MARK)) refuse('the memo contains the recount marker text; it cannot be recounted')
// One recount: the new block, the memo's text before it and the text after it (its indentation
// kept: only the blank lines between the marker and it go).
const recount = (pri, note, withAfter = true) => {
  const r = run(recheck, after && withAfter ? `${before}\n\n${MARK}\n\n${after}` : before, pri, note)
  if (r.marker !== MARK) throw new Error('the workflow and recount_links.mjs disagree on the marker for text after the block')
  const blockAt = r.memo.lastIndexOf('\n**Links to sources.**')
  let block = blockAt >= 0 ? r.memo.slice(blockAt + 1).replace(/\s+$/, '') : ''
  // A 1.6.44 run recorded no reference, so its recounted block gets none (the check would make one).
  if (!ref) block = block.replace(/\n\nLink check reference: [0-9a-f]{16}\.$/, '')
  let text = blockAt >= 0 ? r.memo.slice(0, blockAt) : r.memo
  let tail = ''
  const mk = text.indexOf(MARK)
  if (mk >= 0) { tail = text.slice(mk + MARK.length).replace(/^(?:[ \t]*\n)+/, '').replace(/\s+$/, ''); text = text.slice(0, mk) }
  text = text.replace(/\s+$/, '')
  return { block, text, tail, counts: r.counts, rowOk: r.rowOk, changed: text !== before || tail !== after }
}
// Without --edited (fourth review) the memo must be the run's as saved: its text up to the block
// as the run hashed it, and the recount must give back the run's own block and change no text, so
// that text after the block (the footer, an addendum) adds nothing the block does not already say.
// Then the run's removals are listed as they were. With --edited they never are: the block gives
// their count (LINKS_NOTE), since the list described the memo before the change.
let res
if (!edited) {
  res = recount(prior, '')
  // A 1.6.44 run's memo (no reference; its hash already matched above) is recounted as 1.6.44 did
  // it: the block the check gives now, which may word things as this version does. The text after
  // its block is held to the same standard as a current memo's (sixth review: it was not checked
  // at all): it must add nothing, so the check must leave it as it is and the block must be the
  // one the memo gives without it.
  const legacyTail = !ref && after && (res.tail !== after || recount(prior, '', false).block !== res.block)
  if (legacyTail || (ref && (res.block !== oldBlock || res.changed))) refuse("the memo given is not the memo this run saved: the text after its \"Links to sources\" block changes the counts or holds a link the check takes out. If that text was added by hand, run again with --edited; the run's own removals will then be counted but not listed.")
} else {
  const n = prior.removed.length + prior.other.length, m = prior.relative.length
  const one = (k, a, b) => (k === 1 ? a : b)
  const note = `These counts were made again after the memo was changed by hand.${n || m ? ` Before that change the run's own check had ${[n ? `taken ${n} ${one(n, 'address', 'addresses')} out of the memo` : '', m ? `reduced ${m} relative ${one(m, 'link', 'links')} to ${one(m, 'its', 'their')} words` : ''].filter(Boolean).join(' and ')}; ${one(n + m, 'it is', 'they are')} not listed here, because the list described the memo before the change.` : ''}`
  res = recount({ removed: [], other: [], relative: [], html: [] }, note)
}
strayCheck(res.rowOk)
const memoOut = [res.text, res.block, res.tail].filter(Boolean).join('\n\n') + '\n'
console.log(JSON.stringify({
  block: res.block,
  oldBlock,
  memo: memoOut,
  bodyChanged: res.changed,
  edited,
  counts: res.counts,
}, null, 1))

// finish RUN BEFORE CANDIDATE, recount RUN MEMO [--edited], or check RUN MEMO.
// A successful finish/recount writes Markdown to stdout. The inputs stay intact.
import fs from 'node:fs'
import path from 'node:path'
import { checkMemo, digest } from './memo_link_check.mjs'

const read = file => fs.readFileSync(file, 'utf8')
const header = '**Links to sources.**'
const marker = 'Recount-text-after-the-block-7f3a2c'

function validateRows(block, rowOk) {
  let kind
  for (const line of block.split('\n')) {
    if (!line.startsWith('- ')) {
      kind = line.endsWith(' Not linked:') ? 'not-linked'
        : line.endsWith('vouches for it:') || line.endsWith('vouches for them:') ? 'after'
        : line.endsWith('for a different source:') || line.endsWith('as linking any authority:') ? 'on' : null
    } else if (!kind || !rowOk(kind, line)) throw Error(`link-check row does not belong to this run: ${line}`)
  }
}

function main([action, run, input, option, ...extra]) {
  if (!run || !input || extra.length || !['finish', 'check', 'recount'].includes(action) ||
      (action === 'finish' ? !option : option && !(action === 'recount' && option === '--edited'))) {
    throw Error('usage: memo_links.mjs finish RUN BEFORE CANDIDATE | recount RUN MEMO [--edited] | check RUN MEMO')
  }
  const manifest = JSON.parse(read(path.join(run, 'manifest.json')))
  if (!manifest.run_id) throw Error('missing run identity')
  if ('settings' in manifest || 'settings_version' in manifest || 'settings_line' in manifest) {
    throw Error('Use memo_links.py for a run with skill settings.')
  }
  const ledger = read(path.resolve(run, manifest.artifacts?.source_ledger || 'source-ledger.jsonl'))
  const sources = ledger.split('\n').filter(line => line.trim()).map(line => JSON.parse(line))
  const runKey = digest(JSON.stringify([manifest.run_id, ledger]))
  const dir = path.join(run, 'link-checks')
  const saved = read(input).replace(/\r\n?/g, '\n')
  let result, memo, original, originalRemovals
  if (action === 'finish') {
    const candidate = read(option).replace(/\r\n?/g, '\n')
    if (candidate.includes(marker) || candidate.includes(header)) throw Error('candidate already contains a link check or its reserved marker')
    original = digest(candidate)
    result = checkMemo(candidate, sources, runKey + original, '', true)
    result.preserveLinks(saved, candidate)
    memo = result.memo
    originalRemovals = result.removed.length
  } else {
    const heads = [...saved.matchAll(/^\*\*Links to sources\.\*\*/gm)]
    const refs = [...saved.matchAll(/^Link check reference: ([a-f0-9]{64})\.$/gm)]
    if (heads.length !== 1 || refs.length !== 1 || refs[0].index < heads[0].index) throw Error('missing or ambiguous link-check block')
    const end = refs[0].index + refs[0][0].length
    const block = saved.slice(heads[0].index, end)
    const file = path.join(dir, refs[0][1] + '.json')
    if (!fs.existsSync(file)) throw Error('no receipt for this memo in this run')
    const receipt = JSON.parse(read(file))
    if (receipt.runKey !== runKey) throw Error('source ledger or issued link-check block differs')
    if (action === 'recount') validateRows(block, checkMemo('', sources, runKey).blockRowOk)
    if (receipt.block !== block) throw Error('issued link-check block differs')
    if (!option) {
      if (receipt.memoHash !== digest(saved)) throw Error('memo changed since its link check; recount with --edited')
      if (action === 'recount') process.stdout.write(saved)
      return
    }
    if (saved.includes(marker)) throw Error('memo contains the reserved recount marker')
    const before = saved.slice(0, heads[0].index).replace(/\n+$/, '')
    const tail = saved.slice(end).replace(/^(?:[ \t]*\n)+/, '').replace(/\n+$/, '')
    original = receipt.original
    originalRemovals = receipt.originalRemovals
    const note = 'These counts were made again after the memo was edited.' + (originalRemovals ? ' The initial link check removed '+originalRemovals+' address(es).' : '')
    result = checkMemo(before + (tail ? '\n\n'+marker+'\n\n'+tail : ''), sources, runKey+original, note)
    memo = result.memo
    if (tail) {
      const at = memo.indexOf(marker)
      const stop = memo.lastIndexOf('\n'+header)
      if (at < 0 || stop < at) throw Error('could not locate the recounted sections')
      memo = [memo.slice(0,at).replace(/\n+$/, ''), result.block, memo.slice(at+marker.length,stop).replace(/^(?:[ \t]*\n)+/,'').replace(/\n+$/, '')]
        .filter(Boolean).join('\n\n') + '\n'
    }
  }
  const receipt = JSON.stringify({runKey, original, originalRemovals, memoHash: digest(memo), block: result.block,
    counts: result.counts, unlinked: result.unlinked, removed: result.removed})
  fs.mkdirSync(dir, {recursive:true})
  const file = path.join(dir, result.ref+'.json')
  try { fs.writeFileSync(file, receipt, {flag:'wx', mode:0o600}) }
  catch (err) { if (err.code !== 'EEXIST' || read(file) !== receipt) throw err }
  process.stdout.write(memo)
}

try { main(process.argv.slice(2)) }
catch (err) { console.error(err.message); process.exitCode = 1 }

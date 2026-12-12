// Bind every delivered link to the search/verification records for its authority.
// Compatibility entry point for callers of the 1.7.12 stdin filter. The app uses build_packet.py.
import fs from 'node:fs'
import { chooseLink, firstPageOf, checkQuote, citationString, renderCitation, missingFields,
  CITATION_FIELDS, ownCitation, scrub, oneLine } from './source_links.mjs'

function cleanFields(value) {
  if (typeof value === 'string') return oneLine(value)
  if (Array.isArray(value)) return value.map(cleanFields)
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([key, v]) => [key, cleanFields(v)]))
  }
  return value
}

function prepareAuthority(authority, record) {
  if (typeof authority.citation !== 'string' || (record !== undefined && !record?.verified)) {
    throw Error('missing verified citation record')
  }
  // Older packets still carry their citation and source-reading checks. Without
  // a separate address record, deliver the citation with an explicit empty URL.
  const v = record ? { ...record.verified } : {kind: 'other', citationText: authority.citation}
  if (!['case', 'book', 'article', 'note', 'other'].includes(v.kind) || missingFields(v).length) {
    throw Error('incomplete verified citation fields')
  }
  const rendered = renderCitation(v, '')
  if (citationString(rendered) !== citationString(authority.citation)) throw Error('verified citation differs from packet citation')
  const cited = { raw: {}, cleaned: false }
  for (const field of CITATION_FIELDS) {
    if (typeof v[field] !== 'string') continue
    const raw = v[field].replace(/\s+/g, ' ')
    cited.raw[field] = raw
    v[field] = oneLine(raw, '')
    if (v[field] !== raw.trim()) {
      cited.cleaned = true
      v[field] = v[field].replace(/[\s,;:]+$/, '')
    }
  }
  const opened = authority.verification?.opened === true
  const link = record ? chooseLink(v, record.search || {}, opened, cited).link
    : {kind: 'none', url: '', recordUrl: '', reason: 'none_returned'}
  const own = ownCitation(v)
  const result = cleanFields(authority)
  result.citation = renderCitation(v, '').replace(/^(\[[^\]\n]{1,256}\]):/, '$1 :')
  result.url = link.url
  result.record_url = link.recordUrl
  result.link = { kind: link.kind, reason: link.reason }
  result.fit = scrub(authority.fit, own)
  if (!result.fit && authority.fit?.trim()) result.fit = 'Fit not established.'
  if (authority.support?.mode === 'quote' && result.support.text !== authority.support.text) {
    throw Error('quotation contains link syntax or would change in delivery; supply a verified paraphrase')
  }
  if (record?.quoteReceipt) {
    const rc = record.quoteReceipt
    const first = firstPageOf(v)
    // Codex receipts carry the full quotation; compact receipts carry its hash.
    const native = rc.quote === authority.support?.text && ['verbatim','normalized'].includes(rc.status) &&
      typeof rc.match_excerpt === 'string' && rc.match_excerpt.includes(rc.quote) && !rc.requires_judgment
    if (authority.support?.mode !== 'quote' || !(native || checkQuote(authority.support.text, rc).ok) ||
        !Number.isInteger(rc.page) || first === null || rc.page < first || rc.page >= first + 400) {
      throw Error('receipt does not establish a page for this quotation')
    }
    result.pinpoint = String(rc.page)
  }
  return result
}

try {
  const { packet, evidence } = JSON.parse(fs.readFileSync(0, 'utf8'))
  const output = cleanFields(packet)
  output.authorities = packet.authorities.map(a => prepareAuthority(a, evidence[a.id]))
  process.stdout.write(JSON.stringify(output))
} catch (err) {
  console.error(err.message)
  process.exitCode = 1
}
